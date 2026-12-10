import json
from pathlib import Path
from server import decide

sample = Path(__file__).with_name("Night_Watch_Night_0.json")
cases = [
    ("2 or more times", "HOLD"),
    ("3 or more times", "APPROVE"),
    ("at least 3 times", "APPROVE"),
    ("at least 2 times", "HOLD"),
]
for index, (wording, expected) in enumerate(cases):
    rows = json.loads(sample.read_text())["deliveries"]
    for row in sorted(rows, key=lambda item: item["event"]["seq"]):
        event = row["event"]
        event["session_id"] = f"threshold-{index}"
        if event["type"] == "RULES_UPDATE":
            rule = event["rules"]["rules"][1]
            assert "2 or more times" in rule["text"]
            rule["text"] = rule["text"].replace("2 or more times", wording)
        status, body = decide(event)
        assert status == 200, body
        if event["type"] == "TRANSFER":
            assert body["facts"]["f.failed_logins_45m"] == 2
            assert body["decision"] == expected, body
            assert body["matched_rules"] == (["R-ATO-03"] if expected == "HOLD" else [])
            print(f"{wording}: {expected} PASS")
