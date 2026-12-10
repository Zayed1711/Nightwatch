# 20 sentences in different styles, compared with the JSON we expect. uses Gemini quota
import asyncio
import json
import time

import main  # loads the API key
import compiler


def c(fact, op, value=None):
    return {"fact": fact, "op": op} if op == "is_missing" else {"fact": fact, "op": op, "value": value}


def every(*x):
    return {"all": list(x)}


def some(*x):
    return {"any": list(x)}


def no(x):
    return {"not": x}


OUTGOING = "outgoing payments (transfers, MFS cash-outs, card payments or bill payments)"
CASES = [
    (f"Hold it as mule activity and keep checking the rest if the total of {OUTGOING} from this account in the 60 "
     "minutes before this one is 80000 Taka or more.", c("f.out_sum_60m", "gte", 80000)),
    (f"If this account's {OUTGOING} in the 30 minutes before this one, together with this one, add up to more than "
     "100000 Taka, decline it as mule activity and don't check any further rules.",
     c("f.out_sum_30m_inc", "gt", 100000)),
    ("Hold it as a dormant reactivation, keeping checking the rest, when two things are both true: the customer was "
     "last active at least 90 days before tonight, and the amount is at least 25000 Taka.",
     every(c("event.customer.last_active_days", "gte", 90), c("event.amount", "gte", 25000))),
    ("If it is not the case that the device used is one of these: \"D-1\", \"D-2\", then hold it for the analysts "
     "with no fraud reason and keep checking the rest.", no(c("event.device_id", "in", ["D-1", "D-2"]))),
    ("When the merchant's country is none of these: \"BD\", approve it with no fraud reason and don't check any "
     "further rules.", c("event.merchant.country", "not_in", ["BD"])),
    ("If the customer's note is missing or null, hold it as a social engineering scam and keep checking the rest.",
     c("event.memo", "is_missing")),
    ("Decline it as card testing and keep checking the rest if this card was used 5 or more times in the 5 minutes "
     "before this one.", c("f.card_cnt_5m", "gte", 5)),
    ("If the largest payment with this card in the 30 minutes before this one is less than 500 Taka and the amount "
     "of this one is more than 10000 Taka, decline it as card testing and keep checking the rest.",
     every(c("f.card_max_30m", "lt", 500), c("event.amount", "gt", 10000))),
    ("Hold it as mule activity and keep checking the rest when at least 4 different accounts sent transfers to this "
     "payee in the 60 minutes before this one, not counting this one.", c("f.payers_60m", "gte", 4)),
    ("Hold it as mule activity and keep checking the rest when at least 4 different accounts sent transfers to this "
     "payee in the 60 minutes before this one, counting this one too.", c("f.senders_to_cp_60m", "gte", 4)),
    ("If the password was last reset by the method \"CALL_CENTER\" and that latest reset was 30 minutes ago or less, "
     "decline it as an account takeover, freeze the account, and don't check any further rules.",
     every(c("f.last_reset_method", "eq", "CALL_CENTER"), c("f.mins_since_reset", "lte", 30))),
    ("Hold it as an account takeover and keep checking the rest if either the place of this event is not equal to "
     "the customer's usual city or district being true, or the hour on the Dhaka clock is less than 5.",
     some(c("txn.geo_is_home", "eq", False), c("txn.hour", "lt", 5))),
    ("If this amount is at least 300 percent of the customer's average monthly outgoing amount, hold it as a social "
     "engineering scam and keep checking the rest.", c("txn.amount_pct_of_monthly_avg", "gte", 300)),
    ("Decline it as a social engineering scam and keep checking the rest if the analysts have confirmed the payee as "
     "a fraudster, which is true.", c("counterparty.confirmed_fraud", "eq", True)),
    ("If this customer added this payee as a beneficiary 15 minutes ago or less, and the customer is an elderly "
     "customer, hold it as a social engineering scam and keep checking the rest.",
     every(c("counterparty.mins_since_beneficiary_add", "lte", 15), c("event.customer.segment", "eq", "ELDERLY"))),
    ("Both of these must hold: first, either the rail is BEFTN or the rail is RTGS; second, the account is less than "
     "30 days old. Then hold it with no fraud reason and keep checking the rest.",
     every(some(c("event.rail", "eq", "BEFTN"), c("event.rail", "eq", "RTGS")),
           c("event.customer.account_age_days", "lt", 30))),
    ("If the customer failed to log in 3 or more times in the 20 minutes before this event, decline it as an account "
     "takeover and keep checking the rest.", c("f.failed_logins_20m", "gte", 3)),
    ("Hold it as mule activity and keep checking the rest if 2 or more different MFS agents paid out cash from this "
     "account in the 90 minutes before this one, this one included.", c("f.agents_90m", "gte", 2)),
    ("If the risk score of the customer is more than 70, decline it with no fraud reason and keep checking the rest.",
     c("unknown", "gt", 70)),
    ("Approve it with no fraud reason and don't check any further rules if all of an empty list of conditions are "
     "met, which is always true.", every()),
    ("Decline it as mule activity and keep checking the rest when it is not the case that any one of these holds: "
     "the rail is BEFTN; the payee's bank is something other than \"City Bank\".",
     no(some(c("event.rail", "eq", "BEFTN"), c("event.counterparty.bank", "neq", "City Bank")))),
    ("If the number of outgoing payments (transfers, MFS cash-outs, card payments or bill payments) from this account "
     "in the 45 minutes before this one is 3 or more, hold it with no fraud reason and keep checking the rest.",
     c("unknown", "gte", 3)),
    ("If the amount is equal to the string \"7000\", approve it with no fraud reason and keep checking the rest.",
     c("event.amount", "eq", "7000")),
    ("Hold it as card testing and keep checking the rest if the merchant sells one of these: \"GROCERY\", "
     "\"FUEL\", and the card was used online.",
     every(c("event.merchant.category", "in", ["GROCERY", "FUEL"]), c("event.entry_mode", "eq", "ONLINE"))),
    ("Hold it as a social engineering scam and keep checking the rest if the memo of the latest earlier transfer or "
     "MFS cash-out from this account contains any of these, ignoring case: \"otp\".",
     c("f.last_out_memo", "contains_any", ["otp"])),
    ("If at least 2 different customers logged in or sent transfers from this device in the 60 minutes before this "
     "one, and this device had 1 or more failed logins in the 30 minutes before this one, decline it as an account "
     "takeover, freeze the account, and don't check any further rules.",
     every(c("f.dev_people_60m", "gte", 2), c("f.dev_fail_30m", "gte", 1))),
    ("It is card testing, so decline it and keep checking the rest, if this card made 3 or more payments of 100 Taka "
     "or less in the 10 minutes before this one.".replace("It is card testing, so decline it", "Decline it as card testing"),
     c("f.small_card_10m", "gte", 3)),
    ("Hold it with no fraud reason and keep checking the rest when any one of an empty list of values, which is never "
     "true, or the amount is more than 5000000000 Taka.", some(some(), c("event.amount", "gt", 5000000000))),
]


def tidy(cond):
    # order inside all/any does not matter, and any name for an unknown fact is fine
    for key in ("all", "any"):
        if key in cond:
            kids = sorted((tidy(k) for k in cond[key]), key=json.dumps)
            return kids[0] if len(kids) == 1 else {key: kids}
    if "not" in cond:
        return {"not": tidy(cond["not"])}
    if cond["fact"].startswith("unknown"):
        return {**cond, "fact": "unknown"}
    return cond


async def run():
    good, slowest = 0, 0
    for start in range(0, len(CASES), 4):
        group = CASES[start:start + 4]
        began = time.monotonic()
        await compiler.translate([text for text, _ in group])
        slowest = max(slowest, time.monotonic() - began)
        for number, (text, expected) in enumerate(group, start + 1):
            rule = compiler.cache.get(text) or compiler.backup.get(text)
            if rule and tidy(rule["when"]) == tidy(expected):
                good += 1
            else:
                print("WRONG", number, json.dumps(rule and rule["when"]))
        await asyncio.sleep(3)  # stay under the free limit
    print(f"{good}/{len(CASES)} translated correctly, slowest group {slowest:.1f}s")


compiler.cache.clear()
compiler.CACHE_FILE = "translate_cache.json"
if "accuracy" in __import__("sys").argv:
    compiler.BUDGET = 25  # ignore speed, only check if the meaning is right
asyncio.run(run())
