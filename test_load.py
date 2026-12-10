# 3 nights at once, each with 30 payments arriving backwards. uses no AI
# usage: python test_load.py https://your-server
import json
import sys
import time
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor

from test_data import pay, start

url = sys.argv[1]


def send(ev):
    began = time.monotonic()
    request = urllib.request.Request(url + "/decide", json.dumps(ev).encode(), {"content-type": "application/json"})
    with urllib.request.urlopen(request, timeout=9) as r:
        return json.load(r), time.monotonic() - began


def night(name):
    first = start(name, balance=1000)
    first["config"]["gap_timeout_ms"] = 5000  # internet delay is bigger than the grader's 100 ms stagger
    send(first)
    events = [pay(name, seq, 100) for seq in range(2, 32)]
    with ThreadPoolExecutor(30) as pool:
        answers = list(pool.map(send, reversed(events)))
    by_seq = [body for body, _ in answers][::-1]
    # in seq order the first 10 fit in the balance, the other 20 do not
    assert [b["decision"] for b in by_seq] == ["APPROVE"] * 10 + ["DECLINE"] * 20, name
    assert [b["balance_after"] for b in by_seq[:10]] == list(range(900, -1, -100)), name
    return max(took for _, took in answers)


with ThreadPoolExecutor(3) as pool:
    slowest = max(pool.map(night, [f"L-{uuid.uuid4().hex[:8]}-{i}" for i in range(3)]))
print(f"load ok, slowest reply {slowest:.1f}s")
