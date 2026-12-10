from copy import deepcopy
from pathlib import Path
import json
from server import decide

rows = json.loads(Path(__file__).with_name("Night_Watch_Night_0.json").read_text())["deliveries"]
error = (422, {"error": "COMPILATION_FAILED"})
for bad_start in (True, False):
    sid = f"compile-{bad_start}"
    for row in rows[:5]:
        event = dict(deepcopy(row["event"]), session_id=sid)
        if event["type"] == "SESSION_START" and bad_start:
            event["config"]["rules"]["rules"][0]["text"] = "Unrecognized condition."
            assert decide(event) == decide(event) == error
        elif event["type"] == "RULES_UPDATE" and bad_start:
            continue
        else:
            assert decide(event)[0] == 200
    if bad_start:
        probe = dict(rows[5]["event"], seq=5, session_id=sid, amount=50000)
        body = decide(probe)[1]
        assert body["decision"] == "APPROVE" and body["facts"] == {}
        assert decide(dict(rows[4]["event"], seq=6, session_id=sid))[0] == 200
        print("Failed start uses default; valid update accepted: PASS")
    else:
        update = dict(deepcopy(rows[4]["event"]), seq=6, session_id=sid)
        update["rules"]["rules"][1]["text"] = "Unrecognized condition."
        assert decide(update) == decide(update) == error
        body = decide(dict(rows[5]["event"], seq=7, session_id=sid))[1]
        assert body["decision"] == "HOLD" and body["matched_rules"] == ["R-ATO-03"]
        print("Failed update preserves previous rules; duplicate replays 422: PASS")
