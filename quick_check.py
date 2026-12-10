# a 10 second tour of the API for examiners. no libraries needed
# usage: python quick_check.py [base url]
import json
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid

URL = (sys.argv[1] if len(sys.argv) > 1 else "https://nightwatch.antonymstudios.com").rstrip("/")
NIGHT = "CHECK-" + uuid.uuid4().hex[:8]
RULE = "If the amount is more than 5000 Taka, hold it as mule activity and keep checking the rest."
CUSTOMER = {"id": "C-1", "segment": "SALARIED", "age_band": "26-35", "account_age_days": 900,
            "last_active_days": 1, "avg_monthly_out": 30000, "home_geo": "Rajshahi"}


def event(seq, kind, **fields):
    at = f"2026-12-10T22:{seq:02d}:00+06:00"
    return {"session_id": NIGHT, "seq": seq, "type": kind, "ts": at, "received_at": at, **fields}


def pay(seq, amount):
    return event(seq, "TRANSFER", customer=CUSTOMER, account_id="A-1", amount=amount, rail="NPSB",
                 device_id="D-1", geo="Rajshahi",
                 counterparty={"account_id": "X-1", "bank": "City Bank", "name": "Payee", "first_seen": None})


def call(path, body=None):
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(URL + path, data, {"content-type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=10) as reply:
            return reply.status, json.load(reply)
    except urllib.error.HTTPError as error:
        return error.code, json.load(error)


def check(title, answer, status, key, value):
    ok = answer[0] == status and answer[1].get(key) == value
    print("OK   " if ok else "WRONG", title, "->", answer[0], json.dumps(answer[1]))
    assert ok


check("health", call("/health"), 200, "status", "ok")

config = {"night_start": "2026-12-10T22:00:00+06:00", "night_end": "2026-12-11T04:00:00+06:00",
          "hold_capacity_per_hour": 5, "gap_timeout_ms": 5000,
          "accounts": [{"account_id": "A-1", "customer_id": "C-1", "balance": 80000}],
          "rules": {"version": "1", "default": {"decision": "APPROVE", "reason": "NONE"},
                    "rules": [{"id": "R-1", "priority": 1, "enabled": True, "text": RULE}]}}
check("night starts, rule in plain English", call("/decide", event(1, "SESSION_START", config=config)),
      200, "decision", "ACK")

# event 3 is sent before event 2: the service must wait and handle them in order
late = {}
thread = threading.Thread(target=lambda: late.update(answer=call("/decide", pay(3, 1000))))
thread.start()
time.sleep(0.5)
held = call("/decide", pay(2, 20000))
thread.join()
check("big payment is held", held, 200, "decision", "HOLD")
check("early event waited its turn", late["answer"], 200, "balance_after", 59000)

check("same event again gets the same answer", call("/decide", pay(2, 20000)), 200, "balance_after", held[1]["balance_after"])
check("analyst says fraud", call("/decide", event(4, "ANALYST_VERDICT", ref_seq=2, verdict="FRAUD")),
      200, "decision", "ACK")
check("held money came back", call("/decide", pay(5, 100)), 200, "balance_after", 78900)
check("bad input is refused", call("/decide", pay(6, -1)), 400, "error", "INVALID_FIELD")
print("all checks passed")
