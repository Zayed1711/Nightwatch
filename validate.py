# checks the incoming event. returns an error code, or None if it is fine
import re
from datetime import datetime

TIME = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+06:00")
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")

# fields needed by each event type (apart from the common ones)
MONEY = ["customer", "account_id", "amount"]
FIELDS = {
    "ANALYST_VERDICT": ["ref_seq", "verdict"],
    "BENEFICIARY_ADD": ["customer", "beneficiary"],
    "BILL_PAY": MONEY + ["biller_category"],
    "CARD_TXN": MONEY + ["card_id", "merchant", "entry_mode"],
    "DEVICE_CHANGE": ["customer", "old_device_id", "new_device_id"],
    "LOGIN": ["customer", "device_id", "geo", "success"],
    "MFS_CASHOUT": MONEY + ["agent_id", "geo"],
    "PASSWORD_RESET": ["customer", "device_id", "method"],
    "REMITTANCE_IN": MONEY + ["source_country"],
    "RULES_UPDATE": ["rules"],
    "SALARY_CREDIT": MONEY + ["source"],
    "SESSION_END": [],
    "SESSION_START": ["config"],
    "SIM_SWAP": ["customer"],
    "TRANSFER": MONEY + ["rail", "device_id", "geo", "counterparty"],
}


def is_int(x):
    # True is also an int in python, so we have to exclude bool
    return isinstance(x, int) and not isinstance(x, bool)


def is_count(x):
    return is_int(x) and x >= 0


def is_str(x):
    return isinstance(x, str)


def matches(x, pattern):
    if not is_str(x) or not pattern.fullmatch(x):
        return False
    try:
        datetime.fromisoformat(x)  # rejects things like month 13
        return True
    except ValueError:
        return False


def is_time(x):
    return matches(x, TIME)


def one_of(*values):
    return lambda x: is_str(x) and x in values


def is_rules(x):
    return isinstance(x, dict)


PAYEE = {"account_id": is_str, "bank": is_str, "name": is_str}
BLOCKS = {
    "customer": {
        "id": is_str,
        "segment": one_of("STUDENT", "SALARIED", "BUSINESS", "ELDERLY", "EXPAT_FAMILY", "GENERAL"),
        "age_band": one_of("18-25", "26-35", "36-45", "46-59", "60+"),
        "account_age_days": is_count,
        "last_active_days": is_count,
        "avg_monthly_out": is_count,
        "home_geo": is_str,
    },
    "beneficiary": PAYEE,
    "counterparty": PAYEE,
    "merchant": {"id": is_str, "category": is_str, "country": is_str},
    "config": {
        "night_start": is_time,
        "night_end": is_time,
        "hold_capacity_per_hour": is_count,
        "gap_timeout_ms": is_count,
        "accounts": lambda x: isinstance(x, list),
        "rules": is_rules,
    },
}
SIMPLE = {
    "account_id": is_str,
    "amount": lambda x: is_int(x) and x > 0,
    "ref_seq": is_int,
    "verdict": one_of("FRAUD", "LEGIT"),
    "biller_category": is_str,
    "card_id": is_str,
    "entry_mode": one_of("ONLINE", "POS"),
    "old_device_id": is_str,
    "new_device_id": is_str,
    "device_id": is_str,
    "geo": is_str,
    "success": lambda x: isinstance(x, bool),
    "agent_id": is_str,
    "method": is_str,
    "source_country": is_str,
    "source": is_str,
    "rules": is_rules,
    "rail": one_of("NPSB", "BEFTN", "RTGS", "INTERNAL"),
}


def check_block(block, spec):
    if not isinstance(block, dict):
        return "INVALID_FIELD"
    for key, ok in spec.items():
        if block.get(key) is None:
            return "MISSING_FIELD"
        if not ok(block[key]):
            return "INVALID_FIELD"
    return None


def check_envelope(ev):
    for key in ("session_id", "seq", "type", "ts", "received_at"):
        if ev.get(key) is None:
            return "MISSING_FIELD"
    if not is_str(ev["session_id"]) or not is_int(ev["seq"]) or ev["seq"] < 1 or not is_str(ev["type"]):
        return "INVALID_FIELD"
    if not is_time(ev["ts"]) or not is_time(ev["received_at"]):
        return "INVALID_FIELD"
    if ev["received_at"] < ev["ts"]:  # same format, so text compare works
        return "INVALID_FIELD"
    if ev["type"] not in FIELDS:
        return "UNKNOWN_TYPE"
    return None


def check_fields(ev):
    for key in FIELDS[ev["type"]]:
        value = ev.get(key)
        if value is None:
            return "MISSING_FIELD"
        if key in BLOCKS:
            error = check_block(value, BLOCKS[key])
            if error:
                return error
        elif not SIMPLE[key](value):
            return "INVALID_FIELD"

    if ev["type"] == "TRANSFER":
        counterparty = ev["counterparty"]
        if "first_seen" not in counterparty:
            return "MISSING_FIELD"
        if counterparty["first_seen"] is not None and not matches(counterparty["first_seen"], DATE):
            return "INVALID_FIELD"
        if ev["rail"] == "INTERNAL" and counterparty["account_id"] == ev["account_id"]:
            return "INVALID_FIELD"
    if ev["type"] in ("TRANSFER", "MFS_CASHOUT") and ev.get("memo") is not None and not is_str(ev["memo"]):
        return "INVALID_FIELD"
    if ev["type"] == "SESSION_START":
        for account in ev["config"]["accounts"]:
            error = check_block(account, {"account_id": is_str, "customer_id": is_str, "balance": is_int})
            if error:
                return error
    return None
