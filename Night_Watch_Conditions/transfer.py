from conditions import compile_condition_rule, matches
import json
import re
from datetime import datetime

OUTGOING = {"TRANSFER", "MFS_CASHOUT", "CARD_TXN", "BILL_PAY"}


def number(pattern, text):
    match = re.search(pattern, text)
    if match is None:
        raise ValueError("Unrecognized practice rule")
    return int(match.group(1))


INCOMING = {"SALARY_CREDIT", "REMITTANCE_IN"}


CARD_PATTERN = re.compile(
    r"if (?:this is |it is )?a card payment (?:of |for )(?:at least )?(?P<amount>\d+) taka"
    r"(?P<suffix> or more)? and (?:there were |there have been )?at least (?P<count>\d+) earlier card payments "
    r"of (?:at most 100|100 or less) taka on (?:this|the same) card in the "
    r"(?:last|previous) 10 minutes, (?P<outcome>hold|decline) it as card testing"
    r"(?P<freeze> and freeze the account)?[,.] (?:and )?(?P<stop>don't check any further rules|keep checking the rest)\.?"
)


def compile_ruleset(raw):
    compiled = []
    for item in sorted(raw["rules"], key=lambda row: (row["priority"], row["id"])):
        if not item["enabled"]:
            continue
        text = " ".join(item["text"].lower().split())
        rule = {"id": item["id"], "freeze": "freeze the account" in text,
                "stop": "don't check any further rules" in text}
        condition_rule = compile_condition_rule(text)
        if condition_rule is not None:
            compiled.append({"id": item["id"], **condition_rule})
            continue
        card = CARD_PATTERN.fullmatch(text)
        if card:
            if "at least " + card["amount"] + " taka" not in text and not card["suffix"]:
                raise ValueError("Unsupported amount comparison")
            rule.update(reason="CARD_TESTING", outcome=card["outcome"].upper(),
                        amount=int(card["amount"]), count=int(card["count"]))
            compiled.append(rule)
            continue
        rule["reason"] = "ACCOUNT_TAKEOVER"
        if "account takeover" not in text or "sim" not in text:
            raise ValueError("Unsupported rule family")
        rule["sim_minutes"] = number(r"(\d+) minutes ago or less", text)
        if "outgoing payment" in text and "decline" in text:
            rule.update(outcome="DECLINE", amount=number(r"(\d+) taka", text),
                        count=number(r"(\d+) (?:or more )?outgoing payment", text),
                        window=number(r"(\d+) minutes before this one", text))
        elif "failed to log in" in text and "hold" in text:
            rule.update(outcome="HOLD",
                        count=number(r"failed to log in (?:at least )?(\d+)(?: or more)? times\b", text),
                        window=number(r"(\d+) minutes before this event", text))
        else:
            raise ValueError("Unsupported rule family")
        compiled.append(rule)
    return {"default": raw["default"], "rules": compiled}


def payment(night, event):
    account = event["account_id"]
    amount = event["amount"]
    if event["type"] in INCOMING:
        night["balances"][account] += amount
        return {"decision": "APPROVE", "reason_codes": ["NONE"], "matched_rules": [],
                "actions": [], "balance_after": night["balances"][account], "facts": {},
                "explanation": f'{event["type"]} credited {amount} to {account}.'}
    now = datetime.fromisoformat(event["ts"])
    customer = event["customer"]["id"]
    history = [(old, (now - datetime.fromisoformat(old["ts"])).total_seconds())
               for old in night["history"]]
    swaps = [seconds for old, seconds in history if seconds >= 0
             and old["type"] == "SIM_SWAP" and old["customer"]["id"] == customer]
    minutes = int(min(swaps) // 60) if swaps else None
    ruleset = night["rules"]
    decision = ruleset["default"]["decision"]
    reason = ruleset["default"]["reason"]
    facts, matched, actions = {}, [], []
    reasons = []
    severity = {"APPROVE": 0, "HOLD": 1, "DECLINE": 2}
    freeze = False
    if account in night["frozen"]:
        decision, reason = "DECLINE", "ACCOUNT_FROZEN"
    elif night["balances"][account] < amount:
        decision, reason = "DECLINE", "INSUFFICIENT_FUNDS"
    else:
        stopped = False
        for rule in ruleset["rules"]:
            outcome = rule["outcome"]
            if "condition" in rule:
                applies = matches(rule["condition"], event, night, facts)
            elif rule["reason"] == "CARD_TESTING":
                count = sum(old["type"] == "CARD_TXN" and old["card_id"] == event.get("card_id")
                            and old["amount"] <= 100 and 0 <= seconds <= 600 for old, seconds in history)
                facts["f.small_card_10m"] = count
                applies = event["type"] == "CARD_TXN" and count >= rule["count"] and amount >= rule["amount"]
            else:
                facts["f.mins_since_sim_swap"] = minutes
                recent_swap = minutes is not None and minutes <= rule["sim_minutes"]
                count = rule["count"]
                window = rule["window"]
                if outcome == "DECLINE":
                    threshold = rule["amount"]
                    is_new = None
                    if event["type"] == "TRANSFER":
                        is_new = event["counterparty"].get("first_seen") is None
                    outgoing = sum(old["type"] in OUTGOING and old.get("account_id") == account
                                   and 0 <= seconds <= 60 * window for old, seconds in history)
                    facts["counterparty.is_new"] = is_new
                    facts[f"f.out_count_{window}m"] = outgoing
                    applies = recent_swap and is_new and (amount >= threshold or outgoing >= count)
                else:
                    failed = sum(old["type"] == "LOGIN" and old["success"] is False
                                 and old["customer"]["id"] == customer and 0 <= seconds <= window * 60
                                 for old, seconds in history)
                    facts[f"f.failed_logins_{window}m"] = failed
                    applies = recent_swap and failed >= count
            if applies and not stopped:
                matched.append(rule["id"])
                reason = rule["reason"]
                if reason not in reasons:
                    reasons.append(reason)
                if len(matched) == 1 or severity[outcome] > severity[decision]:
                    decision = outcome
                freeze |= outcome == "DECLINE" and rule["freeze"]
                stopped = rule["stop"]
    hour = now.replace(minute=0, second=0, microsecond=0)
    if decision == "HOLD":
        used = night["used"].get(hour, 0)
        if used >= night["capacity"]:
            decision, reason = "APPROVE", "HOLD_CAPACITY_EXCEEDED"
            reasons = [reason]
        else:
            night["used"][hour] = used + 1
    if decision != "DECLINE":
        night["balances"][account] -= amount
        if decision == "APPROVE" and event["type"] == "TRANSFER" and event["rail"] == "INTERNAL":
            target = event["counterparty"]["account_id"]
            night["balances"][target] += amount
    elif freeze:
        night["frozen"].add(account)
        actions.append({"type": "FREEZE", "account_id": account})
    evidence = ", ".join(f"{name}={json.dumps(value)}" for name, value in facts.items())
    source = ", ".join(matched) or "default"
    return {"decision": decision, "reason_codes": reasons or [reason], "matched_rules": matched,
            "actions": actions, "balance_after": night["balances"][account], "facts": facts,
            "explanation": f"{decision} by {source} ({reason}); facts: {evidence}."}

