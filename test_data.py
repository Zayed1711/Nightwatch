# small helpers that build events for the tests
TS = "2026-12-10T23:{:02d}:00+06:00"
CUSTOMER = {"id": "C-1", "segment": "SALARIED", "age_band": "26-35", "account_age_days": 10,
            "last_active_days": 1, "avg_monthly_out": 1000, "home_geo": "Dhaka"}


def event(session, seq, kind, **fields):
    ts = TS.format(seq % 60)
    return {"session_id": session, "seq": seq, "type": kind, "ts": ts, "received_at": ts, **fields}


def start(session, balance=1000, default="APPROVE", capacity=1):
    rules = {"version": "1", "default": {"decision": default, "reason": "NONE"}, "rules": []}
    config = {"night_start": TS.format(0), "night_end": TS.format(59), "hold_capacity_per_hour": capacity,
              "gap_timeout_ms": 300, "rules": rules,
              "accounts": [{"account_id": "A-1", "customer_id": "C-1", "balance": balance},
                           {"account_id": "A-2", "customer_id": "C-2", "balance": 0}]}
    return event(session, 1, "SESSION_START", config=config)


def pay(session, seq, amount, rail="NPSB", payee="X-9"):
    return event(session, seq, "TRANSFER", customer=CUSTOMER, account_id="A-1", amount=amount, rail=rail,
                 device_id="D-1", geo="Dhaka",
                 counterparty={"account_id": payee, "bank": "B", "name": "N", "first_seen": None})
