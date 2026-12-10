import json
from pathlib import Path
from server import decide, sessions

sample = Path(__file__).with_name("Night_Watch_Night_0.json")
rows = json.loads(sample.read_text())["deliveries"]
fields = {
    "MFS_CASHOUT": {"agent_id": "AG-1", "geo": "Dhaka"},
    "CARD_TXN": {"card_id": "CARD-1", "merchant": {"id": "M-1", "category": "GROCERY", "country": "BD"}, "entry_mode": "POS"},
    "BILL_PAY": {"biller_category": "UTILITY"},
    "SALARY_CREDIT": {"source": "Employer"},
    "REMITTANCE_IN": {"source_country": "GB"},
}


def setup(sid, history):
    for row in rows[:5 if history else 1]:
        event = dict(row["event"], session_id=sid)
        assert decide(event)[0] == 200
    return sessions[sid]["next"]


def make_event(sid, seq, kind, amount):
    template = rows[5]["event"]
    event = {key: template[key] for key in ("ts", "received_at", "customer", "account_id")}
    return dict(event, session_id=sid, seq=seq, type=kind, amount=amount, **fields[kind])


for kind in ("MFS_CASHOUT", "CARD_TXN", "BILL_PAY"):
    for mode in ("APPROVE", "DECLINE", "FRAUD", "LEGIT"):
        sid = f"{kind}-{mode}"
        seq = setup(sid, mode in {"FRAUD", "LEGIT"})
        amount = 80001 if mode == "DECLINE" else 15000
        event = make_event(sid, seq, kind, amount)
        status, body = decide(event)
        assert status == 200 and decide(event) == (status, body)
        expected = "HOLD" if mode in {"FRAUD", "LEGIT"} else mode
        assert body["decision"] == expected, body
        assert body["balance_after"] == (80000 if mode == "DECLINE" else 65000)
        if expected == "DECLINE":
            assert body["reason_codes"] == ["INSUFFICIENT_FUNDS"]
        else:
            assert body["facts"]["counterparty.is_new"] is None
        if expected == "HOLD":
            verdict = dict(event, seq=seq + 1, type="ANALYST_VERDICT", ref_seq=seq, verdict=mode)
            assert decide(verdict)[1]["decision"] == "ACK"
            assert decide(dict(verdict, seq=seq + 2))[1]["decision"] == "ACK"
            assert sessions[sid]["balances"]["A-113"] == (80000 if mode == "FRAUD" else 65000)
    print(kind, "approve / decline / hold / verdict PASS")

for kind in ("SALARY_CREDIT", "REMITTANCE_IN"):
    seq = setup(kind, True)
    sessions[kind]["frozen"].add("A-113")
    event = make_event(kind, seq, kind, 5000)
    status, body = decide(event)
    assert status == 200 and decide(event) == (status, body)
    assert body["decision"] == "APPROVE" and body["facts"] == {}
    assert body["balance_after"] == sessions[kind]["balances"]["A-113"] == 85000
    print(kind, "credit to frozen account / duplicate PASS")
