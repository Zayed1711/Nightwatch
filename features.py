# all the facts a rule can read. history = earlier events of the same night
from datetime import datetime

MISSING = object()

OUT = ("TRANSFER", "MFS_CASHOUT", "CARD_TXN", "BILL_PAY")
TR = ("TRANSFER",)
CARD = ("CARD_TXN",)
CASH = ("MFS_CASHOUT",)
LOGIN = ("LOGIN",)

# where the grouping key lives inside an event
KEYS = {
    "account": "account_id",
    "customer": "customer.id",
    "card": "card_id",
    "device": "device_id",
    "payee": "counterparty.account_id",
}


def get(ev, path):
    value = ev
    for part in path.split("."):
        if not isinstance(value, dict) or value.get(part) is None:
            return MISSING
        value = value[part]
    return value


def seconds(ev):
    return int(datetime.fromisoformat(ev["ts"]).timestamp())


def failed(e):
    return e.get("success") is False


def succeeded(e):
    return e.get("success") is True


def big(e):
    return get(e, "amount") is not MISSING and e["amount"] >= 10000


def small(e):
    return get(e, "amount") is not MISSING and e["amount"] <= 100


def new_payee(e):
    return get(e, "counterparty.first_seen") is MISSING


# name: (event types, key, window in minutes, kind, count current event?, filter, field)
FEATURES = {
    "agents_90m": (CASH, "account", 90, "distinct", True, None, "agent_id"),
    "bills_20m": (("BILL_PAY",), "account", 20, "count", False, None, None),
    "card_30m": (CARD, "card", 30, "count", False, None, None),
    "card_cnt_5m": (CARD, "card", 5, "count", False, None, None),
    "card_count_10m": (CARD, "card", 10, "count", False, None, None),
    "card_max_120m": (CARD, "card", 120, "max", True, None, "amount"),
    "card_max_30m": (CARD, "card", 30, "max", False, None, "amount"),
    "card_txn_15m": (CARD, "card", 15, "count", False, None, None),
    "cash_count_60m": (CASH, "customer", 60, "count", False, None, None),
    "cash_max_45m": (CASH, "account", 45, "max", False, None, "amount"),
    "cashouts_10m": (CASH, "account", 10, "count", False, None, None),
    "cp_senders_30m": (TR, "payee", 30, "distinct", True, None, "account_id"),
    "cust_amt_60m": (("TRANSFER", "LOGIN"), "customer", 60, "sum", False, None, "amount"),
    "dev_big_60m": (("TRANSFER", "MFS_CASHOUT"), "device", 60, "count", False, big, None),
    "dev_fail_30m": (LOGIN, "device", 30, "count", False, failed, None),
    "dev_people_60m": (("LOGIN", "TRANSFER"), "device", 60, "distinct", False, None, "customer.id"),
    "devices_60m": (LOGIN, "customer", 60, "distinct", False, None, "device_id"),
    "failed_25m": (LOGIN, "customer", 25, "count", False, failed, None),
    "out_cnt_60m": (OUT, "account", 60, "count", False, None, None),
    "out_new_sum_90m": (TR, "account", 90, "sum", False, new_payee, "amount"),
    "out_sum_30m_inc": (OUT, "account", 30, "sum", True, None, "amount"),
    "payers_60m": (TR, "payee", 60, "distinct", False, None, "account_id"),
    "senders_15m": (TR, "payee", 15, "distinct", True, None, "account_id"),
    "senders_to_cp_60m": (TR, "payee", 60, "distinct", True, None, "account_id"),
    "small_card_10m": (CARD, "card", 10, "count", False, small, None),
    "tr_max_60m": (TR, "account", 60, "max", False, None, "amount"),
}
for n in (20, 30, 45, 60):
    FEATURES[f"failed_logins_{n}m"] = (LOGIN, "customer", n, "count", False, failed, None)
for n in (10, 15, 20, 25, 30):
    FEATURES[f"out_count_{n}m"] = (OUT, "account", n, "count", False, None, None)
for n in (15, 30, 60, 90):
    FEATURES[f"out_sum_{n}m"] = (OUT, "account", n, "sum", False, None, "amount")

# value taken from the latest matching event: (types, key, field)
LAST = {
    "last_memo": (TR, "account", "memo"),
    "last_out_memo": (("TRANSFER", "MFS_CASHOUT"), "account", "memo"),
    "last_reset_method": (("PASSWORD_RESET",), "customer", "method"),
    "new_device": (("DEVICE_CHANGE",), "customer", "new_device_id"),
}

# minutes since the latest matching event: (types, key, filter)
SINCE = {
    "mins_since_device_change": (("DEVICE_CHANGE",), "customer", None),
    "mins_since_fail": (LOGIN, "customer", failed),
    "mins_since_login": (LOGIN, "customer", succeeded),
    "mins_since_out": (OUT, "account", None),
    "mins_since_reset": (("PASSWORD_RESET",), "customer", None),
    "mins_since_sim_swap": (("SIM_SWAP",), "customer", None),
}


def same(a, b):
    return type(a) is type(b) and a == b


def matching(events, ev, types, key, keep):
    wanted = get(ev, KEYS[key])
    return [e for e in events
            if e["type"] in types and same(get(e, KEYS[key]), wanted) and (keep is None or keep(e))]


def feature(name, ev, history):
    now = seconds(ev)
    if name in LAST:
        types, key, field = LAST[name]
        if get(ev, KEYS[key]) is MISSING:
            return MISSING
        found = matching(history, ev, types, key, None)
        return get(found[-1], field) if found else MISSING
    if name in SINCE:
        types, key, keep = SINCE[name]
        if get(ev, KEYS[key]) is MISSING:
            return MISSING
        found = matching(history, ev, types, key, keep)
        return (now - seconds(found[-1])) // 60 if found else MISSING
    if name not in FEATURES:
        return MISSING

    types, key, window, kind, with_current, keep, field = FEATURES[name]
    if get(ev, KEYS[key]) is MISSING:
        return MISSING
    events = history + [ev] if with_current else history
    found = [e for e in matching(events, ev, types, key, keep) if now - window * 60 <= seconds(e) <= now]
    if kind == "count":
        return len(found)
    values = [get(e, field) for e in found]
    values = [v for v in values if v is not MISSING]
    if kind == "distinct":
        return len({(type(v).__name__, v) for v in values})
    if kind == "sum":
        return sum(values)
    return max(values) if values else MISSING


def fact(name, ev, session):
    if name.startswith("event."):
        return get(ev, name[6:])
    if name.startswith("f."):
        return feature(name[2:], ev, session.history)

    # built-in facts
    if name == "account.balance":
        return session.balances[ev["account_id"]]
    if name == "txn.hour":
        return int(ev["ts"][11:13])
    if name == "txn.geo_is_home":
        geo = get(ev, "geo")
        return MISSING if geo is MISSING else geo == ev["customer"]["home_geo"]
    if name == "txn.amount_pct_of_monthly_avg":
        return ev["amount"] * 100 // max(1, ev["customer"]["avg_monthly_out"])

    # the rest are about the payee, so only transfers have them
    if ev["type"] != "TRANSFER":
        return MISSING
    payee = ev["counterparty"]["account_id"]
    first = ev["counterparty"]["first_seen"]
    if name == "counterparty.is_new":
        return first is None
    if name == "counterparty.first_seen_days":
        if first is None:
            return MISSING
        today = datetime.fromisoformat(ev["ts"]).date()
        return (today - datetime.fromisoformat(first).date()).days
    if name == "counterparty.confirmed_fraud":
        return payee in session.fraud_payees
    if name == "counterparty.mins_since_beneficiary_add":
        for e in reversed(session.history):
            if (e["type"] == "BENEFICIARY_ADD" and e["customer"]["id"] == ev["customer"]["id"]
                    and e["beneficiary"]["account_id"] == payee):
                return (seconds(ev) - seconds(e)) // 60
    return MISSING
