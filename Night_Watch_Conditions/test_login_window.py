import json
from datetime import datetime, timedelta
from pathlib import Path

from server import decide


def test_window(oldest_minutes, expected_count, expected_decision):
    sample = Path(__file__).with_name("Night_Watch_Night_0.json")
    events = [row["event"] for row in json.loads(sample.read_text())["deliveries"]]
    transfer = next(event for event in events if event["type"] == "TRANSFER")
    when = datetime.fromisoformat(transfer["ts"]) - timedelta(minutes=oldest_minutes)
    login = next(event for event in events if event["type"] == "LOGIN")
    events.insert(1, dict(login, ts=when.isoformat(), received_at=when.isoformat()))

    for seq, event in enumerate(events, 1):
        event["seq"] = seq
        event["session_id"] = f"window-{oldest_minutes}"
        if event["type"] == "RULES_UPDATE":
            rule = next(r for r in event["rules"]["rules"] if r["id"] == "R-ATO-03")
            assert "2 or more times" in rule["text"]
            rule["text"] = rule["text"].replace("2 or more times", "at least 3 times")
        status, body = decide(event)
        assert status == 200, body
        if event is transfer:
            assert body["facts"]["f.failed_logins_45m"] == expected_count, body
            assert body["facts"]["f.mins_since_sim_swap"] == 15, body
            assert body["decision"] == expected_decision, body
            assert body["matched_rules"] == (["R-ATO-03"] if expected_decision == "HOLD" else []), body
    print(f"{oldest_minutes} min: {expected_count} failed logins -> {expected_decision} PASS")


if __name__ == "__main__":
    test_window(45, 3, "HOLD")
    test_window(46, 2, "APPROVE")
