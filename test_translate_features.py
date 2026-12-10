# one sentence for every feature, to find the ones Gemini mixes up. uses Gemini quota
import asyncio
import json

import main  # loads the API key
import compiler
from features import FEATURES, LAST, SINCE

OUT = "outgoing payments (transfers, MFS cash-outs, card payments or bill payments)"
ACC = "from the same account"
BEFORE = "in the {} minutes before this one"
NOT_ME = ", not counting this one"
ME = ", counting this one too"


def count(what, n, extra=""):
    return f"the number of {what} {BEFORE.format(n)}{extra} is 3 or more"


PHRASES = {
    "agents_90m": count(f"different MFS agents used for cash-outs {ACC}", 90, ME),
    "bills_20m": count(f"bill payments {ACC}", 20),
    "card_30m": count("payments with this card", 30),
    "card_cnt_5m": count("payments with this card", 5),
    "card_count_10m": count("payments with this card", 10),
    "card_txn_15m": count("payments with this card", 15),
    "card_max_30m": f"the largest payment with this card {BEFORE.format(30)}{NOT_ME} is 3 or more Taka",
    "card_max_120m": f"the largest payment with this card {BEFORE.format(120)}{ME} is 3 or more Taka",
    "cash_count_60m": count("MFS cash-outs by the same customer", 60),
    "cash_max_45m": f"the largest MFS cash-out {ACC} {BEFORE.format(45)} is 3 or more Taka",
    "cashouts_10m": count(f"MFS cash-outs {ACC}", 10),
    "cp_senders_30m": count("different accounts that sent transfers to this payee", 30, ME),
    "senders_15m": count("different accounts that sent transfers to this payee", 15, ME),
    "senders_to_cp_60m": count("different accounts that sent transfers to this payee", 60, ME),
    "payers_60m": count("different accounts that sent transfers to this payee", 60, NOT_ME),
    "cust_amt_60m": f"the total amount of the same customer's transfers and logins {BEFORE.format(60)} is 3 or more Taka",
    "dev_big_60m": count("transfers or MFS cash-outs of at least 10000 Taka from this device", 60),
    "dev_fail_30m": count("failed logins on this device", 30),
    "dev_people_60m": count("different customers who logged in or sent transfers on this device", 60),
    "devices_60m": count("different devices this customer logged in from", 60),
    "failed_25m": count("failed logins by this customer", 25),
    "out_cnt_60m": count(f"{OUT} {ACC}", 60),
    "out_new_sum_90m": f"the total of transfers {ACC} to payees never paid before, {BEFORE.format(90)}, is 3 or more Taka",
    "out_sum_30m_inc": f"the total of {OUT} {ACC} {BEFORE.format(30)}{ME} is 3 or more Taka",
    "small_card_10m": count("payments of 100 Taka or less with this card", 10),
    "tr_max_60m": f"the largest transfer {ACC} {BEFORE.format(60)} is 3 or more Taka",
}
for n in (20, 30, 45, 60):
    PHRASES[f"failed_logins_{n}m"] = count("failed logins by this customer", n)
for n in (10, 15, 20, 25, 30):
    PHRASES[f"out_count_{n}m"] = count(f"{OUT} {ACC}", n)
for n in (15, 30, 60, 90):
    PHRASES[f"out_sum_{n}m"] = f"the total of {OUT} {ACC} {BEFORE.format(n)}{NOT_ME} is 3 or more Taka"
PHRASES.update({
    "last_memo": 'the memo of the latest earlier transfer from this account contains any of these, ignoring case: "3"',
    "last_out_memo": 'the memo of the latest earlier transfer or MFS cash-out from this account contains any of these, ignoring case: "3"',
    "last_reset_method": 'the method of the customer\'s latest password reset is equal to "3"',
    "new_device": 'the new device of the customer\'s latest device change is equal to "3"',
    "mins_since_device_change": "the customer's latest device change was 3 minutes ago or less",
    "mins_since_fail": "the customer's latest failed login was 3 minutes ago or less",
    "mins_since_login": "the customer's latest successful login was 3 minutes ago or less",
    "mins_since_out": f"the latest earlier one of the {OUT} {ACC} was 3 minutes ago or less",
    "mins_since_reset": "the customer's latest password reset was 3 minutes ago or less",
    "mins_since_sim_swap": "the customer's latest SIM swap was 3 minutes ago or less",
})
assert set(PHRASES) == set(FEATURES) | set(LAST) | set(SINCE)


def facts(cond):
    return sorted(leaf["fact"] for leaf in compiler.leaves(cond))


async def run():
    names = list(PHRASES)
    texts = {n: f"If {PHRASES[n]}, hold it as mule activity and keep checking the rest." for n in names}
    wrong = []
    for start in range(0, len(names), 7):
        group = names[start:start + 7]
        await compiler.translate([texts[n] for n in group])
        for name in group:
            rule = compiler.cache.get(texts[name]) or compiler.backup.get(texts[name])
            if not rule or facts(rule["when"]) != ["f." + name]:
                wrong.append(name)
                print("WRONG", name, json.dumps(rule and rule["when"]))
        await asyncio.sleep(3)
    print(f"{len(names) - len(wrong)}/{len(names)} features translated correctly")


compiler.cache.clear()
compiler.CACHE_FILE = "translate_cache.json"
compiler.BUDGET = 25  # only meaning is checked here
asyncio.run(run())
