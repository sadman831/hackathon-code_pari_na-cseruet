import json
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from server import Handler, ThreadingHTTPServer

night = json.loads(Path(__file__).with_name("Night_Watch_Night_0.json").read_text())
server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
threading.Thread(target=server.serve_forever, daemon=True).start()
url = f"http://127.0.0.1:{server.server_port}"


def check(row):
    event = row["event"]
    req = Request(url + "/decide", data=json.dumps(event).encode(),
                  headers={"Content-Type": "application/json"})
    try:
        response = urlopen(req, timeout=8)
    except HTTPError as error:
        response = error
    with response:
        body = json.load(response)
        passed = response.status == row["status"] and body == row["body"]
    return event["seq"], event["type"], passed, body


try:
    with urlopen(url + "/health") as health:
        assert health.status == 200 and json.load(health) == {"status": "ok"}
    rows = {row["event"]["seq"]: row for row in night["deliveries"]}
    wave = night["waves"][0]["order"]
    results = []
    for seq, row in rows.items():
        if seq == min(wave):
            with ThreadPoolExecutor(len(wave)) as pool:
                results.extend(pool.map(check, [rows[n] for n in wave]))
        elif seq not in wave:
            results.append(check(row))
    for seq, kind, passed, body in sorted(results):
        print(seq, kind, "PASS" if passed else f"FAIL {body}")
    print(f"{sum(r[2] for r in results)}/{len(results)} sample responses match")
finally:
    server.shutdown()
    server.server_close()
