# edge cases: ordering, duplicates, lost events, bursts, holds, bad input
# usage: python test_edge.py   (needs no AI key, it uses an empty ruleset)
import asyncio

from fastapi.testclient import TestClient

import compiler
import main

from test_data import event, pay, start

with TestClient(main.app) as client:
    def send(ev):
        r = client.post("/decide", json=ev)
        return r.status_code, r.json()

    # bad input
    assert client.post("/decide", content=b"{oops").json() == {"error": "MALFORMED_JSON"}
    assert client.post("/decide", content=b"[1]").json() == {"error": "MALFORMED_JSON"}
    assert send(pay("none", 2, 5))[1] == {"error": "UNKNOWN_SESSION"}
    assert send(start("a"))[0] == 200
    assert send({**pay("a", 2, 5), "amount": True})[1] == {"error": "INVALID_FIELD"}
    assert send({**pay("a", 2, 5), "amount": None})[1] == {"error": "MISSING_FIELD"}
    assert send({**pay("a", 2, 5), "account_id": "A-9"})[1] == {"error": "UNKNOWN_ACCOUNT"}
    assert send({**pay("a", 2, 5), "type": "NOPE"})[1] == {"error": "UNKNOWN_TYPE"}

    # duplicates and mismatch
    first = send(pay("a", 2, 100))
    assert first[1]["balance_after"] == 900
    assert send(pay("a", 2, 100)) == first
    assert send(pay("a", 2, 101)) == (409, {"error": "PAYLOAD_MISMATCH"})

    # seq 3 is lost: seq 4 waits for the timeout, then 3 is stale
    assert send(pay("a", 4, 100))[1]["balance_after"] == 800
    assert send(pay("a", 3, 100)) == (409, {"error": "STALE_SEQ"})

    # hold, capacity, verdicts and internal transfer
    assert send(start("h", default="HOLD"))[0] == 200
    assert send(pay("h", 2, 400, "INTERNAL", "A-2"))[1]["balance_after"] == 600
    full = send(pay("h", 3, 100))[1]
    assert full["decision"] == "APPROVE" and full["reason_codes"] == ["HOLD_CAPACITY_EXCEEDED"]
    send(event("h", 4, "ANALYST_VERDICT", ref_seq=2, verdict="LEGIT"))
    assert main.nights["h"].session.balances == {"A-1": 500, "A-2": 400}
    assert send(pay("h", 5, 501))[1]["reason_codes"] == ["INSUFFICIENT_FUNDS"]


# 30 payments at once, arriving backwards: money must not be spent twice
async def burst():
    night = main.Night()
    events = [start("b", balance=1000)] + [pay("b", seq, 100) for seq in range(2, 32)]
    await night.submit(events[0])
    answers = await asyncio.gather(*(night.submit(e) for e in reversed(events[1:])))
    approved = [body for status, body in answers if body["decision"] == "APPROVE"]
    assert len(approved) == 10 and night.session.balances["A-1"] == 0


asyncio.run(burst())
print("edge cases ok")

# translation check: harder sentences, prints what Gemini made
TEXTS = [
    "Hold it for the analysts as mule activity, and keep checking the rest, when both of these are true: "
    "at least 3 different accounts sent transfers to this payee in the 15 minutes before this one, counting "
    "this one, and it is not the case that the payee's bank is one of these: \"Byte City Bank\".",
    "If the card was used for 100 Taka or less 3 or more times in the 10 minutes before this one, or the "
    "memo contains any of these, ignoring case: \"lottery\", \"পুরস্কার\", decline it as card testing and keep "
    "checking the rest.",
    "Decline it as a social engineering scam, freeze the account and don't check any further rules if the "
    "customer is aged 60 or more, the transfer is sent by RTGS and the amount is more than 20000 Taka.",
    "If whether the payee is new equals the number 1, approve it with no fraud reason and keep checking the rest.",
]
if main.os.environ.get("GEMINI_API_KEY"):
    ruleset = {"rules": [{"id": str(i), "priority": i, "enabled": True, "text": t} for i, t in enumerate(TEXTS)]}
    for rule in asyncio.run(compiler.compile_rules(ruleset)) or ["COMPILE FAILED"]:
        print(rule if isinstance(rule, str) else (rule["id"], rule["decision"], rule["freeze"],
                                                  rule["stop"], rule["when"]))
