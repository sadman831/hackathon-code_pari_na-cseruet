import json
from pathlib import Path
from server import decide, sessions

sample = Path(__file__).with_name("Night_Watch_Night_0.json")
for verdict in ["FRAUD", "LEGIT"]:
    for rail in ["NPSB", "INTERNAL"]:
        sid = f"verdict-{verdict}-{rail}"
        for row in json.loads(sample.read_text())["deliveries"]:
            event = row["event"]
            event["session_id"] = sid
            if event["type"] == "SESSION_END":
                break
            if event["type"] == "SESSION_START":
                event["config"]["accounts"].append(
                    {"account_id": "A-200", "customer_id": "C-200", "balance": 1000})
            if event["type"] == "TRANSFER":
                event["rail"] = rail
                if rail == "INTERNAL":
                    event["counterparty"]["account_id"] = "A-200"
                payment = event
            status, body = decide(event)
            assert status == 200
        assert body["decision"] == "HOLD" and body["balance_after"] == 65000
        sender = 80000 if verdict == "FRAUD" else 65000
        recipient = 16000 if verdict == "LEGIT" and rail == "INTERNAL" else 1000
        for seq in [7, 7, 8, 9]:
            ref = 99 if seq == 9 else payment["seq"]
            reply = decide(dict(event, seq=seq, type="ANALYST_VERDICT", ref_seq=ref, verdict=verdict))
            assert reply == (200, {"decision": "ACK", "reason_codes": ["NONE"],
                                   "matched_rules": [], "actions": []})
            night = sessions[sid]
            assert night["balances"] == {"A-113": sender, "A-200": recipient}
            assert not night["open_holds"]
            assert sum(night["used"].values()) == 1
            target = payment["counterparty"]["account_id"]
            assert (target in night["fraud_payees"]) == (verdict == "FRAUD")
        print(f"{verdict} {rail}: sender={sender}, duplicate verdict PASS")
