from copy import deepcopy
import json
from pathlib import Path
from server import decide

rows = json.loads(Path(__file__).with_name("Night_Watch_Night_0.json").read_text())["deliveries"]
start = deepcopy(rows[0]["event"])
start["config"]["rules"]["rules"] = [{
    "id": "CHECK-PAYEE", "priority": 1, "enabled": True,
    "text": ("If both the available balance is at least 65000 Taka and either the payee is a confirmed fraudster "
             "or the hour in Dhaka is less than 6, decline it as a social engineering scam, "
             "and don't check any further rules.")}]
assert decide(start)[0] == 200
def send(seq, **changes):
    event = dict(rows[5]["event"], seq=seq)
    event.update(changes)
    status, body = decide(event)
    assert status == 200, body
    return body

first = send(2)
assert first["decision"] == "APPROVE" and first["balance_after"] == 65000
assert first["facts"] == {"account.balance": 80000, "counterparty.confirmed_fraud": False, "txn.hour": 23}
assert send(3, type="ANALYST_VERDICT", ref_seq=2, verdict="FRAUD")["decision"] == "ACK"
second = send(4)
assert second["decision"] == "DECLINE" and second["balance_after"] == 65000
assert second["facts"] == {"account.balance": 65000, "counterparty.confirmed_fraud": True, "txn.hour": 23}
third = send(5, type="BILL_PAY", biller_category="ELECTRICITY")
assert third["decision"] == "APPROVE" and third["facts"]["counterparty.confirmed_fraud"] is None
fourth = send(6, ts="2026-12-11T02:00:00+06:00", received_at="2026-12-11T02:00:00+06:00")
assert fourth["decision"] == "APPROVE" and fourth["facts"]["txn.hour"] == 2
assert fourth["facts"]["counterparty.confirmed_fraud"] is True and fourth["facts"]["account.balance"] == 50000
print("Pre-payment balance, confirmed payee, Dhaka hour and missing facts: PASS")
