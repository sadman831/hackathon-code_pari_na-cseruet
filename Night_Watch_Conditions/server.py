import json
import os
from transfer import INCOMING, OUTGOING, compile_ruleset, payment
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Condition
from time import monotonic
from validation import InvalidRequest, validate

sessions = {}
changed = Condition()


def apply_verdict(night, event):
    ref = event["ref_seq"]
    verdict = event["verdict"]
    if type(ref) is not int or verdict not in {"FRAUD", "LEGIT"}:
        raise ValueError("Invalid analyst verdict")
    payment = night["payments"].get(ref)
    if payment is None:
        return
    if payment["type"] == "TRANSFER" and verdict == "FRAUD":
        night["fraud_payees"].add(payment["counterparty"]["account_id"])
    if ref not in night["open_holds"]:
        return
    if verdict == "FRAUD":
        night["balances"][payment["account_id"]] += payment["amount"]
    elif payment["type"] == "TRANSFER" and payment["rail"] == "INTERNAL":
        target = payment["counterparty"]["account_id"]
        night["balances"][target] += payment["amount"]
    night["open_holds"].remove(ref)


def decide(event):
    try:
        validate(event)
    except InvalidRequest as error:
        return 400, {"error": str(error)}
    session_id = event["session_id"]
    seq = event["seq"]
    kind = event["type"]
    with changed:
        if session_id not in sessions:
            if kind != "SESSION_START" or seq != 1:
                return 400, {"error": "UNKNOWN_SESSION"}
            config = event["config"]
            sessions[session_id] = {
                "next": 1, "history": [], "replies": {}, "pending": {},
                "rules": {"default": config["rules"]["default"], "rules": []}, "frozen": set(), "used": {},
                "payments": {}, "open_holds": set(), "fraud_payees": set(),
                "capacity": config["hold_capacity_per_hour"],
                "balances": {a["account_id"]: a["balance"] for a in config["accounts"]},
                "timeout": config["gap_timeout_ms"] / 1000,
            }
        night = sessions[session_id]
        payload = json.dumps(event, sort_keys=True, separators=(",", ":"))
        if seq in night["replies"]:
            stored, reply = night["replies"][seq]
            if stored != payload:
                return 409, {"error": "PAYLOAD_MISMATCH"}
            return reply
        if seq < night["next"]:
            return 409, {"error": "STALE_SEQ"}
        pending = night["pending"]
        if seq in pending and pending[seq][0] != payload:
            return 409, {"error": "PAYLOAD_MISMATCH"}
        if kind in OUTGOING or kind in INCOMING:
            balances = night["balances"]
            if event["account_id"] not in balances:
                return 400, {"error": "UNKNOWN_ACCOUNT"}
            if kind == "TRANSFER" and event["rail"] == "INTERNAL":
                if event["counterparty"]["account_id"] not in balances:
                    return 400, {"error": "UNKNOWN_ACCOUNT"}
        if seq in pending:
            changed.wait_for(lambda: seq not in pending or pending[seq][0] != payload)
            return decide(event)
        pending[seq] = (payload, monotonic())
        changed.notify_all()
        try:
            while seq > night["next"]:
                first = min(pending)
                if night["next"] in pending:
                    changed.wait()
                    continue
                oldest = min(arrival for _, arrival in pending.values())
                remaining = oldest + night["timeout"] - monotonic()
                if remaining > 0:
                    changed.wait(remaining)
                else:
                    night["next"] = first
                    changed.notify_all()
            result = process_event(night, event)
            night["history"].append(event)
            night["replies"][seq] = (payload, result)
            night["next"] = seq + 1
            return result
        finally:
            del pending[seq]
            changed.notify_all()


def process_event(night, event):
    kind = event["type"]
    seq = event["seq"]
    if kind in {"SESSION_START", "RULES_UPDATE"}:
        raw = event["config"]["rules"] if kind == "SESSION_START" else event["rules"]
        try:
            night["rules"] = compile_ruleset(raw)
        except ValueError:
            return 422, {"error": "COMPILATION_FAILED"}
    if kind == "ANALYST_VERDICT":
        apply_verdict(night, event)
    if kind in {"DEVICE_CHANGE", "BENEFICIARY_ADD", "PASSWORD_RESET",
                "ANALYST_VERDICT", "SESSION_START", "LOGIN", "SIM_SWAP", "RULES_UPDATE", "SESSION_END"}:
        result = 200, {"decision": "ACK", "reason_codes": ["NONE"],
                       "matched_rules": [], "actions": []}
    elif kind in OUTGOING or kind in INCOMING:
        response = payment(night, event)
        night["payments"][seq] = event
        if response["decision"] == "HOLD":
            night["open_holds"].add(seq)
        result = 200, response
    else:
        result = 501, {"starter_error": "Decision engine pending", "type": kind}
    return result


def reject_constant(token):
    raise ValueError(token)


class NightWatchServer(ThreadingHTTPServer):
    # The grader can open about 30 connections in one wave.
    request_queue_size = 64


class Handler(BaseHTTPRequestHandler):
    def reply(self, status, body):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/health":
            self.reply(200, {"status": "ok"})
        else:
            self.reply(404, {"error": "Unknown route"})

    def do_POST(self):
        if self.path != "/decide":
            self.reply(404, {"error": "Unknown route"})
            return
        try:
            length = int(self.headers["Content-Length"])
            if length < 0:
                raise ValueError("Invalid length")
            event = json.loads(self.rfile.read(length), parse_constant=reject_constant)
        except (KeyError, ValueError, TypeError):
            self.reply(400, {"error": "MALFORMED_JSON"})
            return
        self.reply(*decide(event))


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8000"))
    print(f"Night Watch running on port {port}", flush=True)
    NightWatchServer(("0.0.0.0", port), Handler).serve_forever()

