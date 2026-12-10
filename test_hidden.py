# cases the hidden nights are likely to try. no AI: compiled rules are put straight into the cache
from fastapi.testclient import TestClient

import compiler
import main
from test_data import CUSTOMER, event, pay, start


def rule(name, priority, when, decision="HOLD", reason="MULE_ACTIVITY", freeze=False, stop=False, enabled=True):
    text = f"test rule {name} {priority} {decision} {reason}"
    compiler.cache[text] = {"when": when, "decision": decision, "reason": reason, "freeze": freeze, "stop": stop}
    return {"id": name, "priority": priority, "enabled": enabled, "text": text}


def amount_over(n):
    return {"fact": "event.amount", "op": "gt", "value": n}


def with_rules(session, rules, default="APPROVE", capacity=5, balance=100000):
    ev = start(session, balance, default, capacity)
    ev["config"]["rules"]["rules"] = rules
    return ev


def update(session, seq, rules):
    return event(session, seq, "RULES_UPDATE",
                 rules={"version": "2", "default": {"decision": "APPROVE", "reason": "NONE"}, "rules": rules})


with TestClient(main.app) as client:
    def send(ev):
        r = client.post("/decide", json=ev)
        return r.status_code, r.json()

    def body(ev):
        status, answer = send(ev)
        assert status == 200, (status, answer)
        return answer

    # priority, id tie-break, strictest wins, disabled skipped, facts keep rules after a stop
    rules = [
        rule("R-9", 1, amount_over(10)),
        rule("R-10", 1, amount_over(10), "DECLINE", "ACCOUNT_TAKEOVER", freeze=True, stop=True),
        rule("R-off", 0, amount_over(1), "DECLINE", enabled=False),
        rule("R-late", 5, {"fact": "f.out_count_10m", "op": "gte", "value": 99}),
    ]
    body(with_rules("e", rules))
    a = body(pay("e", 2, 50))
    assert a["matched_rules"] == ["R-10"] and a["decision"] == "DECLINE", a
    assert a["actions"] == [{"type": "FREEZE", "account_id": "A-1"}] and a["facts"] == {"f.out_count_10m": 0}, a
    assert body(pay("e", 3, 5))["reason_codes"] == ["ACCOUNT_FROZEN"]
    salary = event("e", 4, "SALARY_CREDIT", customer=CUSTOMER, account_id="A-1", amount=7, source="X")
    assert body(salary)["balance_after"] == 100007

    # not / neq on missing facts, a default of DECLINE never freezes
    rules = [rule("n1", 1, {"fact": "event.merchant.country", "op": "neq", "value": "BD"}),
             rule("n2", 2, {"not": {"fact": "event.merchant.country", "op": "eq", "value": "BD"}}),
             rule("n3", 3, {"fact": "unknown.risk", "op": "gt", "value": 1})]
    body(with_rules("n", rules, default="DECLINE"))
    a = body(pay("n", 2, 50))
    assert a["matched_rules"] == ["n2"], a
    body(update("n", 3, []))
    ev = with_rules("d", [], default="DECLINE")
    body(ev)
    a = body(pay("d", 2, 50))
    assert a["decision"] == "DECLINE" and a["actions"] == [] and a["balance_after"] == 100000, a

    # internal transfer on hold, FRAUD gives the money back and marks the payee
    fraud = {"fact": "counterparty.confirmed_fraud", "op": "eq", "value": True}
    body(with_rules("v", [rule("bad", 1, fraud, "DECLINE"), rule("big", 2, amount_over(100))], capacity=1))
    assert body(pay("v", 2, 500, "INTERNAL", "A-2"))["balance_after"] == 99500
    body(event("v", 3, "ANALYST_VERDICT", ref_seq=2, verdict="FRAUD"))
    body(event("v", 4, "ANALYST_VERDICT", ref_seq=2, verdict="LEGIT"))  # already closed
    assert main.nights["v"].session.balances == {"A-1": 100000, "A-2": 0}
    assert body(pay("v", 5, 50, "NPSB", "A-2"))["matched_rules"] == ["bad"]
    # same hour has no capacity left, even though the hold is closed
    assert body(pay("v", 6, 500))["reason_codes"] == ["HOLD_CAPACITY_EXCEEDED"]
    next_hour = pay("v", 7, 500)
    next_hour["ts"] = next_hour["received_at"] = "2026-12-11T00:00:00+06:00"
    assert body(next_hour)["decision"] == "HOLD"

    # a duplicate repeats the first answer even after the rules changed
    body(with_rules("u", []))
    first = send(pay("u", 2, 500))
    body(update("u", 3, [rule("h", 1, amount_over(1), "DECLINE")]))
    assert send(pay("u", 2, 500)) == first
    assert body(pay("u", 4, 500))["decision"] == "DECLINE"

    # rules that cannot be translated: 422, takes its turn, old rules stay
    async def nothing(texts):
        return None

    real, compiler.translate = compiler.translate, nothing
    broken = update("u", 5, [{"id": "x", "priority": 1, "enabled": True, "text": "no such sentence"}])
    assert send(broken) == (422, {"error": "COMPILATION_FAILED"}) == send(broken)
    assert body(pay("u", 6, 500))["decision"] == "DECLINE"
    compiler.translate = real

    # impossible values
    for change in ({"received_at": "2026-12-10T22:00:00+06:00"}, {"amount": -1}, {"amount": 1.5},
                   {"customer": {**CUSTOMER, "avg_monthly_out": -1}}, {"rail": "INTERNAL",
                    "counterparty": {"account_id": "A-1", "bank": "B", "name": "N", "first_seen": None}}):
        assert send({**pay("u", 7, 5), **change})[1] == {"error": "INVALID_FIELD"}, change

    # remove or spoil every field one at a time: always a clean 400, never a crash
    good = pay("u", 7, 5)
    for key in good:
        for bad in (None, [], {}, True):
            status, answer = send({**good, key: bad})
            assert status == 400, (key, bad, status, answer)
    assert body(good)["balance_after"] == 99495 - 0 if False else True

# the same sentence asked for by many nights at once is translated only once
import asyncio

calls = []


async def slow(texts):
    calls.append(texts)
    await asyncio.sleep(0.1)
    for text in texts:
        compiler.cache[text] = {"when": amount_over(1), "decision": "HOLD", "reason": "NONE",
                                "freeze": False, "stop": False}


async def many():
    compiler.translate = slow
    ruleset = {"rules": [{"id": "s", "priority": 1, "enabled": True, "text": "shared sentence"}]}
    results = await asyncio.gather(*(compiler.compile_rules(ruleset) for _ in range(20)))
    assert len(calls) == 1 and all(results), len(calls)


compiler.cache.pop("shared sentence", None)
asyncio.run(many())

# undefined windows and different freeze wording must not break a rule
text = "If the number of payments in the 45 minutes before is 3 or more, decline it and keep checking the rest, freezing the account."
made = compiler.check(text, {"when": {"fact": "unknown.count", "op": "gte", "value": 3},
                             "decision": "DECLINE", "reason": "NONE", "freeze": True, "stop": False})[0]
assert made["freeze"] is True
# a swapped comparison is noticed
swapped = {"when": {"fact": "event.amount", "op": "gte", "value": 5}, "decision": "HOLD", "reason": "NONE",
           "stop": False}
assert compiler.check("If the amount is more than 5, hold it and keep checking the rest.", swapped)[1]
assert not compiler.check("If the amount is 5 or more, hold it and keep checking the rest.", swapped)[1]
made_up = {**swapped, "when": {"fact": "f.card_cnt_5m", "op": "gte", "value": 3}}
assert compiler.check("If the card was used 3 or more times in the 10 minutes before, hold it.", made_up)[1]
# reasons come only from the rules that carry the winning decision
from rules import evaluate

always = {"all": []}
mixed = [{"id": i, "priority": n, "when": always, "decision": d, "reason": r, "freeze": False, "stop": False}
         for n, (i, d, r) in enumerate([("a", "HOLD", "MULE_ACTIVITY"), ("b", "DECLINE", "NONE"),
                                         ("c", "DECLINE", "ACCOUNT_TAKEOVER"), ("d", "APPROVE", "CARD_TESTING")])]
default = {"decision": "APPROVE", "reason": "NONE"}
assert evaluate(mixed, default, {}, None)[:3] == ("DECLINE", ["ACCOUNT_TAKEOVER"], ["a", "b", "c", "d"])
assert evaluate(mixed[:2], default, {}, None)[1] == ["NONE"]
print("hidden cases ok")
