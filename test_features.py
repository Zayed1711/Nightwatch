# every feature at the edges of its window. the table below was typed again from the keyword table,
# so a typing mistake in features.py shows up as a difference
from datetime import datetime, timedelta, timezone

from features import FEATURES, LAST, MISSING, SINCE, fact

OUT = "TRANSFER MFS_CASHOUT CARD_TXN BILL_PAY"
NOW = datetime(2026, 12, 10, 23, 0, tzinfo=timezone(timedelta(hours=6)))

# name: types, key, window, kind, counts current, extra (distinct field or filter)
SPEC = """
agents_90m MFS_CASHOUT account 90 distinct yes agent_id
bills_20m BILL_PAY account 20 count no -
card_30m CARD_TXN card 30 count no -
card_cnt_5m CARD_TXN card 5 count no -
card_count_10m CARD_TXN card 10 count no -
card_max_120m CARD_TXN card 120 max yes -
card_max_30m CARD_TXN card 30 max no -
card_txn_15m CARD_TXN card 15 count no -
cash_count_60m MFS_CASHOUT customer 60 count no -
cash_max_45m MFS_CASHOUT account 45 max no -
cashouts_10m MFS_CASHOUT account 10 count no -
cp_senders_30m TRANSFER payee 30 distinct yes account_id
cust_amt_60m TRANSFER,LOGIN customer 60 sum no -
dev_big_60m TRANSFER,MFS_CASHOUT device 60 count no big
dev_fail_30m LOGIN device 30 count no failed
dev_people_60m LOGIN,TRANSFER device 60 distinct no customer
devices_60m LOGIN customer 60 distinct no device_id
failed_25m LOGIN customer 25 count no failed
failed_logins_20m LOGIN customer 20 count no failed
failed_logins_30m LOGIN customer 30 count no failed
failed_logins_45m LOGIN customer 45 count no failed
failed_logins_60m LOGIN customer 60 count no failed
out_cnt_60m OUT account 60 count no -
out_count_10m OUT account 10 count no -
out_count_15m OUT account 15 count no -
out_count_20m OUT account 20 count no -
out_count_25m OUT account 25 count no -
out_count_30m OUT account 30 count no -
out_new_sum_90m TRANSFER account 90 sum no new
out_sum_15m OUT account 15 sum no -
out_sum_30m OUT account 30 sum no -
out_sum_30m_inc OUT account 30 sum yes -
out_sum_60m OUT account 60 sum no -
out_sum_90m OUT account 90 sum no -
payers_60m TRANSFER payee 60 distinct no account_id
senders_15m TRANSFER payee 15 distinct yes account_id
senders_to_cp_60m TRANSFER payee 60 distinct yes account_id
small_card_10m CARD_TXN card 10 count no small
tr_max_60m TRANSFER account 60 max no -
"""


def event(kind, ago, amount=500, who="x"):
    return {"type": kind, "ts": (NOW - timedelta(seconds=ago)).isoformat(), "amount": amount,
            "account_id": "A", "customer": {"id": "C", "home_geo": "Dhaka", "avg_monthly_out": 1000},
            "card_id": "K", "device_id": "D", "agent_id": who, "success": False,
            "counterparty": {"account_id": "P", "first_seen": None}}


def set_who(e, extra, who):
    if extra == "customer":
        e["customer"] = {**e["customer"], "id": who}
    elif extra in ("account_id", "device_id", "agent_id"):
        e[extra] = who


def set_key(e, key, value):
    if key == "customer":
        e["customer"] = {**e["customer"], "id": value}
    elif key == "payee":
        e["counterparty"] = {**e["counterparty"], "account_id": value}
    else:
        e[{"account": "account_id", "card": "card_id", "device": "device_id"}[key]] = value


class Night:
    def __init__(self, history=()):
        self.history = list(history)


names = set()
for line in SPEC.strip().splitlines():
    name, types, key, window, kind, incl, extra = line.split()
    names.add(name)
    types = (OUT if types == "OUT" else types.replace(",", " ")).split()
    window, incl = int(window) * 60, incl == "yes"
    amounts = [10000, 12000, 15000] if extra == "big" else [100, 60, 50] if extra == "small" else [900, 700, 200]

    # three events that count: exactly on the edge, one minute ago, and a repeat of the second sender
    inside = []
    for i, (ago, who) in enumerate([(window, "u1"), (60, "u2"), (30, "u2")]):
        e = event(types[i % len(types)], ago, amounts[i], who)
        set_who(e, extra, who)
        inside.append(e)

    # events that must not count
    outside = [event(types[0], window + 1, 99999, "late")]
    set_who(outside[0], extra, "late")
    wrong_key = event(types[0], 10, 99999 if extra != "small" else 1, "other")
    set_who(wrong_key, extra, "other")
    set_key(wrong_key, key, "OTHER")
    outside.append(wrong_key)
    wrong_type = event("SIM_SWAP", 10, 77777, "type")
    set_who(wrong_type, extra, "type")
    outside.append(wrong_type)
    if extra in ("failed", "big", "small", "new"):
        decoy = event(types[0], 20, {"big": 9999, "small": 101}.get(extra, 88888))
        if extra == "failed":
            decoy["success"] = True
        if extra == "new":
            decoy["counterparty"] = {"account_id": "P", "first_seen": "2026-01-01"}
        outside.append(decoy)

    now = event(types[0], 0, 100 if extra == "small" else 10000, "u3")
    set_who(now, extra, "u3")
    history = sorted(outside + inside, key=lambda e: e["ts"])
    counted = inside + ([now] if incl else [])
    values = [e["amount"] for e in counted]
    expected = {"count": len(counted), "sum": sum(values), "max": max(values),
                "distinct": 3 if incl else 2}[kind]
    got = fact("f." + name, now, Night(history))
    assert got == expected, f"{name}: got {got}, expected {expected}"

    empty = fact("f." + name, now, Night())
    if not incl:
        assert empty == (MISSING if kind == "max" else 0), f"{name} with no history gave {empty}"
    no_key = dict(now)
    no_key.pop({"account": "account_id", "card": "card_id", "device": "device_id",
                "customer": "customer", "payee": "counterparty"}[key])
    assert fact("f." + name, no_key, Night(history)) is MISSING, f"{name} without its key"

assert names == set(FEATURES), names ^ set(FEATURES)

# minutes since: rounded down, latest matching one wins
for name, kind, success in [("device_change", "DEVICE_CHANGE", False), ("fail", "LOGIN", False),
                            ("login", "LOGIN", True), ("out", "BILL_PAY", False),
                            ("reset", "PASSWORD_RESET", False), ("sim_swap", "SIM_SWAP", False)]:
    old, new = event(kind, 900), event(kind, 179)
    old["success"] = new["success"] = success
    assert fact(f"f.mins_since_{name}", event("TRANSFER", 0), Night([old, new])) == 2, name
    assert fact(f"f.mins_since_{name}", event("TRANSFER", 0), Night()) is MISSING, name
assert len(SINCE) == 6

# latest value: missing if the latest event does not have the field
for name, kind, field in [("last_memo", "TRANSFER", "memo"), ("last_out_memo", "MFS_CASHOUT", "memo"),
                          ("last_reset_method", "PASSWORD_RESET", "method"),
                          ("new_device", "DEVICE_CHANGE", "new_device_id")]:
    old, new = event(kind, 900), event(kind, 60)
    old[field], new[field] = "old", "new"
    assert fact("f." + name, event("TRANSFER", 0), Night([old, new])) == "new", name
    del new[field]
    assert fact("f." + name, event("TRANSFER", 0), Night([old, new])) is MISSING, name
assert len(LAST) == 4

# built-in facts
night = Night([{**event("BENEFICIARY_ADD", 125), "beneficiary": {"account_id": "P"}}])
night.balances, night.fraud_payees = {"A": 4000}, set()
pay = {**event("TRANSFER", 0, 2509), "geo": "Dhaka"}
for name, expected in [("account.balance", 4000), ("txn.hour", 23), ("txn.geo_is_home", True),
                       ("txn.amount_pct_of_monthly_avg", 250), ("counterparty.is_new", True),
                       ("counterparty.first_seen_days", MISSING), ("counterparty.confirmed_fraud", False),
                       ("counterparty.mins_since_beneficiary_add", 2), ("unknown.risk", MISSING),
                       ("f.out_count_45m", MISSING), ("event.merchant.country", MISSING)]:
    assert fact(name, pay, night) == expected, name
for name in ("counterparty.is_new", "counterparty.confirmed_fraud", "txn.geo_is_home"):
    assert fact(name, event("CARD_TXN", 0), night) is MISSING, name
print(f"all {len(FEATURES) + len(SINCE) + len(LAST)} features ok")
