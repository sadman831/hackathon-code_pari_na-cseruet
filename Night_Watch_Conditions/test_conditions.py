import json
from copy import deepcopy
from pathlib import Path
from server import decide

rows = json.loads(Path(__file__).with_name("Night_Watch_Night_0.json").read_text())["deliveries"]
a = "the amount is at least 5000 Taka"
b = "it is a card payment"
c = "sent by RTGS"
cases = [
    (f"both {a} and either {b} or {c}", 4999, "RTGS", "APPROVE"),
    (f"either both {a} and {b} or {c}", 4999, "RTGS", "HOLD"),
    (f"{a} and ({b} or {c})", 5000, "RTGS", "HOLD"),
    (f"{a} and ({b} or {c})", 5000, "NPSB", "APPROVE"),
    (f"it is not the case that (either {b} or {c})", 5000, "NPSB", "HOLD"),
    (f"it is not the case that (either {b} or {c})", 5000, "RTGS", "APPROVE"),
]
for index, (condition, amount, rail, expected) in enumerate(cases, 1):
    start = deepcopy(rows[0]["event"])
    sid = start["session_id"] = f"group-{index}"
    start["config"]["rules"]["rules"] = [
        {"id": "group", "priority": 1, "enabled": True,
         "text": f"If {condition}, hold it as a social engineering scam, and keep checking the rest."}]
    assert decide(start)[0] == 200
    status, body = decide(dict(rows[5]["event"], session_id=sid, seq=2, rail=rail, amount=amount))
    assert status == 200 and body["decision"] == expected, body
    assert body["matched_rules"] == (["group"] if expected == "HOLD" else [])
    assert body["reason_codes"] == (["SOCIAL_ENGINEERING_SCAM"] if expected == "HOLD" else ["NONE"])
    print(f"Grouped rule {index}: {expected} PASS")
