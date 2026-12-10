"""Compile grouped comparisons on current-event fields."""
import operator
import re


COMPARISONS = {
    "at least": operator.ge, "more than": operator.gt, "less than": operator.lt,
    "at most": operator.le, "no more than": operator.le, "equal to": operator.eq,
}
OUTCOME = re.compile(
    r"(approve|hold|decline) it(?: for the analysts)? (?:as (?:an? )?|with )"
    r"(account takeover|card testing|social engineering scam|dormant reactivation|mule activity|no fraud reason)"
    r"( and freeze the account)?[,.]\s*(?:and )?(don't check any further rules|keep checking the rest)\.?",
    re.I,
)
TYPES = {"transfer": "TRANSFER", "card payment": "CARD_TXN", "bill payment": "BILL_PAY",
         "mfs cash-out": "MFS_CASHOUT"}


class Conditions:
    def __init__(self, text):
        self.text = text.strip()

    def take(self, pattern):
        match = re.match(pattern, self.text, re.I)
        if match:
            self.text = self.text[match.end():].lstrip()
        return match

    def group(self):
        node = self.term()
        while True:
            join = self.take(r"(and|or)\b")
            if not join:
                return node
            node = (join[1].lower(), node, self.term())

    def term(self):
        if self.take(r"\("):
            child = self.group()
            if not self.take(r"\)"):
                raise ValueError("Missing closing parenthesis")
            return child
        if self.take(r"it is not the case that\b"):
            return ("not", self.term())
        prefix = self.take(r"(both|either)\b")
        if prefix:
            join = "and" if prefix[1].lower() == "both" else "or"
            left = self.term()
            if not self.take(join + r"\b"):
                raise ValueError("Missing group connector")
            return (join, left, self.term())
        match = self.take(
            r"(?:the )?(amount|available balance|account balance|hour in dhaka) is "
            r"(at least|no more than|at most|more than|less than|equal to) (-?\d+)\b(?: taka\b)?")
        if match:
            keys = {"amount": "amount", "available balance": "account.balance",
                    "account balance": "account.balance", "hour in dhaka": "txn.hour"}
            return ("compare", keys[match[1].lower()], match[2].lower(), int(match[3]))
        if self.take(r"(?:the|this) payee (?:is a confirmed fraudster|has been confirmed as a fraudster)\b"):
            return ("confirmed_payee",)
        match = self.take(r"(?:it is |this is )?a (transfer|card payment|bill payment|mfs cash-out)\b")
        if match:
            return ("type", TYPES[match[1].lower()])
        match = self.take(r"(?:it is )?sent by (RTGS|NPSB|BEFTN|INTERNAL)\b")
        if match:
            return ("rail", match[1].upper())
        raise ValueError("Unsupported condition")


def compile_condition_rule(text):
    match = re.fullmatch(r"if (.+?),\s*(?:then )?((?:approve|hold|decline) it\b.+)", text.strip(), re.I)
    if not match:
        return None
    outcome = OUTCOME.fullmatch(match[2])
    if not outcome:
        return None
    parser = Conditions(match[1])
    try:
        node = parser.group()
    except ValueError:
        return None
    if parser.text:
        return None
    reason = outcome[2].upper().replace(" ", "_")
    return dict(condition=node, outcome=outcome[1].upper(),
                reason="NONE" if reason == "NO_FRAUD_REASON" else reason,
                freeze=bool(outcome[3]), stop=outcome[4].lower().startswith("don't"))


def matches(node, event, night, facts):
    kind = node[0]
    if kind in {"and", "or"}:
        # Evaluate both branches so the response includes every referenced fact.
        left = matches(node[1], event, night, facts)
        right = matches(node[2], event, night, facts)
        return (left and right) if kind == "and" else (left or right)
    if kind == "not":
        return not matches(node[1], event, night, facts)
    if kind == "confirmed_payee":
        confirmed = None
        if event["type"] == "TRANSFER":
            confirmed = event["counterparty"]["account_id"] in night["fraud_payees"]
        facts["counterparty.confirmed_fraud"] = confirmed
        return confirmed is True
    if kind == "compare":
        key, comparison, threshold = node[1:]
        if key == "amount":
            value = event["amount"]
        elif key == "account.balance":
            value = facts[key] = night["balances"][event["account_id"]]
        else:
            value = facts[key] = int(event["ts"][11:13])
        return COMPARISONS[comparison](value, threshold)
    return event.get(kind) == node[1]
