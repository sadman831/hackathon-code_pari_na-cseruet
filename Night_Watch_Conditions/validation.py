import re
from datetime import datetime, date


class InvalidRequest(ValueError):
    pass


def check(value, spec):
    if isinstance(spec, dict):
        if type(value) is not dict:
            raise InvalidRequest("INVALID_FIELD")
        for key, expected in spec.items():
            if key not in value or (value[key] is None and expected != "nullable_date"):
                raise InvalidRequest("MISSING_FIELD")
            check(value[key], expected)
    elif isinstance(spec, list):
        if type(value) is not list:
            raise InvalidRequest("INVALID_FIELD")
        for item in value:
            check(item, spec[0])
    elif isinstance(spec, tuple):
        if value not in spec:
            raise InvalidRequest("INVALID_FIELD")
    elif spec in ("positive", "nonnegative"):
        if type(value) is not int or value < (1 if spec == "positive" else 0):
            raise InvalidRequest("INVALID_FIELD")
    elif spec in ("timestamp", "nullable_date"):
        if spec == "nullable_date" and value is None:
            return
        pattern = r"[0-9]{4}-[0-9]{2}-[0-9]{2}"
        if spec == "timestamp":
            pattern += r"T[0-9]{2}:[0-9]{2}:[0-9]{2}\+06:00"
        if type(value) is not str or not re.fullmatch(pattern, value):
            raise InvalidRequest("INVALID_FIELD")
        try:
            (datetime if spec == "timestamp" else date).fromisoformat(value)
        except ValueError:
            raise InvalidRequest("INVALID_FIELD") from None
    elif type(value) is not spec:
        raise InvalidRequest("INVALID_FIELD")


CUSTOMER = {"id": str, "segment": ("STUDENT", "SALARIED", "BUSINESS", "ELDERLY", "EXPAT_FAMILY", "GENERAL"),
            "age_band": ("18-25", "26-35", "36-45", "46-59", "60+"), "home_geo": str,
            "account_age_days": "nonnegative", "last_active_days": "nonnegative",
            "avg_monthly_out": "nonnegative"}
PAYEE = {"account_id": str, "bank": str, "name": str}
MONEY = {"customer": CUSTOMER, "account_id": str, "amount": "positive"}
RULESET = {"version": str, "default": {"decision": ("APPROVE", "HOLD", "DECLINE"), "reason": str},
           "rules": [{"id": str, "priority": int, "enabled": bool, "text": str}]}
CONFIG = {"accounts": [{"account_id": str, "customer_id": str, "balance": "nonnegative"}],
          "rules": RULESET, "night_start": "timestamp", "night_end": "timestamp",
          "hold_capacity_per_hour": "nonnegative", "gap_timeout_ms": "nonnegative"}
ENVELOPE = {"seq": "positive", "session_id": str, "type": str, "ts": "timestamp", "received_at": "timestamp"}
EVENTS = {
    "SESSION_START": {"config": CONFIG}, "SESSION_END": {}, "RULES_UPDATE": {"rules": RULESET},
    "LOGIN": {"customer": CUSTOMER, "device_id": str, "geo": str, "success": bool},
    "SIM_SWAP": {"customer": CUSTOMER},
    "DEVICE_CHANGE": {"customer": CUSTOMER, "old_device_id": str, "new_device_id": str},
    "PASSWORD_RESET": {"customer": CUSTOMER, "method": str},
    "BENEFICIARY_ADD": {"customer": CUSTOMER, "beneficiary": PAYEE},
    "ANALYST_VERDICT": {"ref_seq": "positive", "verdict": ("FRAUD", "LEGIT")},
    "TRANSFER": {**MONEY, "rail": ("INTERNAL", "NPSB", "BEFTN", "RTGS"), "device_id": str,
                 "geo": str, "counterparty": {**PAYEE, "first_seen": "nullable_date"}},
    "MFS_CASHOUT": {**MONEY, "agent_id": str, "geo": str},
    "CARD_TXN": {**MONEY, "card_id": str, "entry_mode": ("POS", "ONLINE"),
                 "merchant": {"id": str, "category": str, "country": str}},
    "BILL_PAY": {**MONEY, "biller_category": str}, "SALARY_CREDIT": {**MONEY, "source": str},
    "REMITTANCE_IN": {**MONEY, "source_country": str},
}


def validate(event):
    if type(event) is not dict:
        raise InvalidRequest("MALFORMED_JSON")
    check(event, ENVELOPE)
    kind = event["type"]
    if kind not in EVENTS:
        raise InvalidRequest("UNKNOWN_TYPE")
    check(event, EVENTS[kind])
    if event["received_at"] < event["ts"]:
        raise InvalidRequest("INVALID_FIELD")
    if kind in {"TRANSFER", "MFS_CASHOUT"} and event.get("memo") is not None:
        check(event["memo"], str)
    if kind == "SESSION_START" and event["seq"] != 1:
        raise InvalidRequest("INVALID_FIELD")
