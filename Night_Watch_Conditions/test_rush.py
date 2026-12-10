"""Exercise a 30-request wave through the deployment HTTP server."""
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from threading import Barrier, Thread
from urllib.request import Request, urlopen

from server import Handler, NightWatchServer


class QuietHandler(Handler):
    def log_message(self, *args):
        pass


def post(event):
    req = Request(url, data=json.dumps(event).encode(), headers={"Content-Type": "application/json"})
    with urlopen(req, timeout=8) as reply:
        assert reply.status == 200
        return json.load(reply)


def send_together(event):
    gate.wait(timeout=8)
    return post(event)


rows = json.loads(Path(__file__).with_name("Night_Watch_Night_0.json").read_text())["deliveries"]
server = NightWatchServer(("127.0.0.1", 0), QuietHandler)
url = f"http://127.0.0.1:{server.server_port}/decide"
Thread(target=server.serve_forever, daemon=True).start()
try:
    amounts = {"rush-a": 100, "rush-b": 10000}
    events = []
    for sid, amount in amounts.items():
        start = dict(rows[0]["event"], session_id=sid)
        assert post(start)["decision"] == "ACK"
        payments = []
        for seq in range(2, 16):
            ts = (datetime.fromisoformat(start["ts"]) + timedelta(seconds=seq)).isoformat()
            payments.append(dict(session_id=sid, type="BILL_PAY", seq=seq, ts=ts, received_at=ts,
                                 amount=amount, customer=rows[5]["event"]["customer"],
                                 account_id="A-113", biller_category="ELECTRICITY"))
        events.extend(reversed(payments))
        events.append(payments[-1])
    gate = Barrier(len(events))
    with ThreadPoolExecutor(max_workers=len(events)) as pool:
        results = list(pool.map(send_together, events))
    for event, result in zip(events, results):
        amount = event["amount"]
        approved = min(event["seq"] - 1, 80000 // amount)
        assert result["balance_after"] == 80000 - approved * amount, result
        expected = "APPROVE" if (event["seq"] - 1) * amount <= 80000 else "DECLINE"
        assert result["decision"] == expected, result
    assert results[0] == results[14] and results[15] == results[29]
    print("30 concurrent HTTP requests, two sessions, duplicates and insufficient funds: PASS")
finally:
    server.shutdown()
    server.server_close()
