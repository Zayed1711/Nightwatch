# replays the practice night against a running server
# usage: python test_night0.py http://127.0.0.1:8000 path/to/Night_Watch_Night_0.json
import json
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid

url, path = sys.argv[1], sys.argv[2]
with open(path, encoding="utf-8") as f:
    night = json.load(f)
session = "T-" + uuid.uuid4().hex[:8]
results = {}


def send(i, delivery):
    event = {**delivery["event"], "session_id": session}
    request = urllib.request.Request(url + "/decide", json.dumps(event).encode(),
                                     {"content-type": "application/json"})
    start = time.monotonic()
    try:
        with urllib.request.urlopen(request, timeout=9) as r:
            results[i] = (r.status, json.load(r), time.monotonic() - start)
    except urllib.error.HTTPError as e:
        results[i] = (e.code, json.load(e), time.monotonic() - start)


threads = []
for i, d in enumerate(night["deliveries"]):
    t = threading.Thread(target=send, args=(i, d))
    t.start()
    threads.append(t)
    if d["wave"] == "seq":
        t.join()
    else:
        time.sleep(0.05)
for t in threads:
    t.join()

bad = 0
for i, d in enumerate(night["deliveries"]):
    status, body, took = results.get(i, (None, {}, 0))
    want = {k: v for k, v in d["body"].items() if k != "explanation"}
    got = {k: body.get(k) for k in want}
    if status != d["status"] or got != want:
        bad += 1
        print("WRONG seq", d["event"]["seq"], status, got, "\n   expected", want)
slowest = max(r[2] for r in results.values())
print(f"{len(night['deliveries']) - bad}/{len(night['deliveries'])} correct, slowest {slowest:.1f}s")
