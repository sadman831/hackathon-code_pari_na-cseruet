import json
from pathlib import Path
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from server import Handler, ThreadingHTTPServer


class QuietHandler(Handler):
    def log_message(self, *args):
        pass


def post(body):
    data = body if isinstance(body, bytes) else json.dumps(body).encode()
    request = Request(url, data, {"Content-Type": "application/json"})
    try:
        response = urlopen(request, timeout=5)
    except HTTPError as error:
        response = error
    with response:
        return response.status, json.load(response)


rows = json.loads(Path(__file__).with_name("Night_Watch_Night_0.json").read_text())["deliveries"]
server = ThreadingHTTPServer(("127.0.0.1", 0), QuietHandler)
url = f"http://127.0.0.1:{server.server_port}/decide"
Thread(target=server.serve_forever, daemon=True).start()
try:
    for row in rows[:6]:
        assert post(row["event"]) == (row["status"], row["body"])
    template = rows[5]["event"]
    assert post(dict(template, seq=7, type="SIM_SWAP"))[0] == 200
    event = dict(template, seq=8, type="SALARY_CREDIT", amount=1000, source="Employer")
    no_amount = event.copy()
    del no_amount["amount"]
    cases = [
        (b"{", "MALFORMED_JSON"), ([], "MALFORMED_JSON"), (b'{"extra": NaN}', "MALFORMED_JSON"),
        (no_amount, "MISSING_FIELD"), (dict(event, amount=None), "MISSING_FIELD"),
        (dict(event, amount=True), "INVALID_FIELD"), (dict(event, amount=0), "INVALID_FIELD"),
        (dict(event, ts="2026-02-30T21:00:00+06:00"), "INVALID_FIELD"),
        (dict(event, type="FAKE"), "UNKNOWN_TYPE"), (dict(event, session_id="absent"), "UNKNOWN_SESSION"),
        (dict(event, account_id="A-absent"), "UNKNOWN_ACCOUNT"),
        (dict(event, customer={}), "MISSING_FIELD"),
        (dict(event, type="TRANSFER", rail="WRONG"), "INVALID_FIELD"),
    ]
    for request, code in cases:
        assert post(request) == (400, {"error": code}), code
    print(f"{len(cases)} invalid requests: correct HTTP status and error PASS")
    result = post(event)
    assert result[0] == 200 and result[1]["balance_after"] == 66000
    assert post(event) == result
    check_balance = post(dict(event, seq=9, amount=1))
    assert check_balance[1]["balance_after"] == 66001
    print("Corrected seq 8 accepted; credit applied exactly once: PASS")
finally:
    server.shutdown()
    server.server_close()
