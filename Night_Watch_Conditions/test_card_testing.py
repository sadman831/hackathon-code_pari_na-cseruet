import json
from datetime import datetime, timedelta
from pathlib import Path
from server import decide

rows = json.loads(Path(__file__).with_name("Night_Watch_Night_0.json").read_text())["deliveries"]
start = rows[0]["event"]
customer = rows[5]["event"]["customer"]
anchor = datetime.fromisoformat(rows[5]["event"]["ts"])
text = ("If this is a card payment of at least 5000 Taka and there were at least 2 earlier card payments "
        "of at most 100 Taka on the same card in the last 10 minutes, hold it as card testing, "
        "and don't check any further rules.")
rules = {"version": "C1", "default": {"decision": "APPROVE", "reason": "NONE"},
         "rules": [{"id": "card-rule", "priority": 2, "enabled": True, "text": text}]}
cases = [
    ("inclusive limits", 600, 100, "C1", 5000, 2, "HOLD"),
    ("expired payment", 601, 100, "C1", 5000, 1, "APPROVE"),
    ("previous amount too large", 600, 101, "C1", 5000, 1, "APPROVE"),
    ("different card", 600, 100, "C2", 5000, 1, "APPROVE"),
    ("current amount too small", 600, 100, "C1", 4999, 2, "APPROVE"),
]
for sid, age, first, card, amount, count, decision in cases:
    assert decide(dict(start, session_id=sid))[0] == 200
    for seq, seconds, value, card_id in [(2, age, first, card), (3, 60, 50, "C1"), (5, 0, amount, "C1")]:
        ts = (anchor - timedelta(seconds=seconds)).isoformat()
        if seq == 5:
            updated = (anchor - timedelta(seconds=10)).isoformat()
            assert decide(dict(session_id=sid, seq=4, type="RULES_UPDATE", ts=updated,
                               received_at=updated, rules=rules))[0] == 200
        status, body = decide(dict(session_id=sid, type="CARD_TXN", seq=seq, ts=ts, received_at=ts,
                                   customer=customer, account_id="A-113", amount=value, card_id=card_id,
                                   merchant={"id":"M1","category":"GROCERY","country":"BD"}, entry_mode="POS"))
        assert status == 200
    assert body["facts"] == {"f.small_card_10m": count}
    assert body["decision"] == decision
    assert body["reason_codes"] == (["CARD_TESTING"] if decision == "HOLD" else ["NONE"])
    print(sid, decision, "PASS")
