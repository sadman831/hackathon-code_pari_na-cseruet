import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Thread
from time import monotonic
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from server import Handler, ThreadingHTTPServer, changed, sessions


class QuietHandler(Handler):
    def log_message(self, *args):
        pass


def post(event):
    request = Request(url, json.dumps(event).encode(), {"Content-Type": "application/json"})
    try:
        response = urlopen(request, timeout=5)
    except HTTPError as error:
        response = error
    with response:
        return response.status, json.load(response)


def cash(seq, amount):
    return dict(base, seq=seq, amount=amount)


sample = json.loads(Path(__file__).with_name("Night_Watch_Night_0.json").read_text())
start = sample["deliveries"][0]["event"]
sid = start["session_id"]
base = dict(sample["deliveries"][5]["event"], type="MFS_CASHOUT", agent_id="AG-1")
for field in ("rail", "counterparty"):
    del base[field]
server = ThreadingHTTPServer(("127.0.0.1", 0), QuietHandler)
url = f"http://127.0.0.1:{server.server_port}/decide"
Thread(target=server.serve_forever, daemon=True).start()
try:
    assert post(start)[0] == 200
    with ThreadPoolExecutor(4) as pool:
        future = pool.submit(post, cash(3, 1000))
        with changed:
            assert changed.wait_for(lambda: 3 in sessions[sid]["pending"], timeout=1)
        duplicate = pool.submit(post, cash(3, 1000))
        assert post(cash(3, 2000)) == (409, {"error": "PAYLOAD_MISMATCH"})
        assert post(cash(2, 500))[1]["balance_after"] == 79500
        original = future.result()
        assert original[1]["balance_after"] == 78500 and duplicate.result() == original
    assert post(cash(3, 1000)) == original
    assert post(cash(3, 2000)) == (409, {"error": "PAYLOAD_MISMATCH"})
    print("Out-of-order, duplicate and conflicting payload: PASS")

    started = monotonic()
    with ThreadPoolExecutor(2) as pool:
        higher = pool.submit(post, cash(7, 250))
        with changed:
            assert changed.wait_for(lambda: 7 in sessions[sid]["pending"], timeout=1)
        lower = pool.submit(post, cash(5, 100))
        assert lower.result()[1]["balance_after"] == 78400
        assert higher.result()[1]["balance_after"] == 78150
    assert monotonic() - started >= start["config"]["gap_timeout_ms"] / 1000
    for skipped in (4, 6):
        assert post(cash(skipped, 2000)) == (409, {"error": "STALE_SEQ"})
    assert post(cash(8, 50))[1]["balance_after"] == 78100
    print("Gap timeout, ordered continuation and late events: PASS")
finally:
    server.shutdown()
    server.server_close()
