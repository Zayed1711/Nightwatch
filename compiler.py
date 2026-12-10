# turns the english rule texts into JSON using Gemini, then checks the result
import asyncio
import json
import logging
import os
import re
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import backup_parser
from features import FEATURES, LAST, SINCE

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE_FILE = os.environ.get("CACHE_FILE", os.path.join(HERE, "cache.json"))
BUDGET = 6.5  # seconds, the grader allows 8

try:
    with open(CACHE_FILE, encoding="utf-8") as f:
        cache = json.load(f)
except (OSError, ValueError):
    cache = {}
backup = {}  # parser answers, not saved so Gemini gets another chance later

with open(os.path.join(HERE, "prompt.txt"), encoding="utf-8") as f:
    PROMPT = f.read()

THREADS = ThreadPoolExecutor(max_workers=64)
busy = {}  # sentence -> task translating it right now

OPS = {"eq", "neq", "gt", "gte", "lt", "lte", "in", "not_in", "contains_any", "is_missing"}
REASONS = {
    "account takeover": "ACCOUNT_TAKEOVER",
    "mule activity": "MULE_ACTIVITY",
    "social engineering scam": "SOCIAL_ENGINEERING_SCAM",
    "card testing": "CARD_TESTING",
    "dormant reactivation": "DORMANT_REACTIVATION",
    "no fraud reason": "NONE",
}
QUOTED = re.compile(r'["“]([^"“”]*)["”]')


def models():
    names = os.environ.get("GEMINI_MODELS", "gemini-3.5-flash-lite,gemini-flash-lite-latest,gemini-3.6-flash,gemini-3-flash-preview,gemini-3.1-flash-lite")
    return names.split(",")


def outcome(text):
    # the outcome words are fixed, so plain code can read them without AI
    plain = QUOTED.sub(" ", text).lower().replace("’", "'")
    found = {}
    decisions = set(re.findall(r"\b(approve|hold|decline) it\b", plain))
    if len(decisions) == 1:
        found["decision"] = decisions.pop().upper()
        found["freeze"] = found["decision"] == "DECLINE" and bool(re.search(r"(freez\w*|frozen) the account|account (is |to be )?frozen", plain))
    reasons = [code for words, code in REASONS.items() if words in plain]
    if len(reasons) == 1:
        found["reason"] = reasons[0]
    if "keep checking the rest" in plain:
        found["stop"] = False
    elif "check any further rules" in plain:
        found["stop"] = True
    return found


def leaves(cond, depth=0):
    # returns the simple comparisons, raises if the shape is wrong
    assert depth <= 6, "too deep"
    if "all" in cond or "any" in cond:
        children = cond.get("all", cond.get("any"))
        assert len(cond) == 1 and isinstance(children, list), "bad group"
        return [leaf for c in children for leaf in leaves(c, depth + 1)]
    if "not" in cond:
        assert len(cond) == 1, "bad not"
        return leaves(cond["not"], depth + 1)
    assert cond["op"] in OPS and isinstance(cond["fact"], str), "bad leaf"
    assert cond["op"] == "is_missing" or "value" in cond, "no value"
    return [cond]


FACTS = {"f." + name for name in [*FEATURES, *LAST, *SINCE]}
FACTS |= {"account.balance", "txn.hour", "txn.geo_is_home", "txn.amount_pct_of_monthly_avg", "counterparty.is_new",
          "counterparty.first_seen_days", "counterparty.confirmed_fraud", "counterparty.mins_since_beneficiary_add"}
FACTS |= set(re.findall(r"event\.[a-z_]+(?:\.[a-z_]+)?", PROMPT))


def check(text, rule):
    rule = {**rule, **outcome(text)}
    assert rule["decision"] in ("APPROVE", "HOLD", "DECLINE"), "bad decision"
    assert rule["reason"] in REASONS.values(), "bad reason"
    assert isinstance(rule["stop"], bool), "bad stop"
    rule["freeze"] = rule.get("freeze") is True
    for leaf in leaves(rule["when"]):
        if "event." + leaf["fact"] in FACTS:
            leaf["fact"] = "event." + leaf["fact"]
        # a misspelled name would silently never match, so ask again instead
        assert leaf["fact"] in FACTS or leaf["fact"].startswith("unknown."), "unknown fact " + leaf["fact"]
    used = json.dumps(leaves(rule["when"]), ensure_ascii=False)
    # every number and quoted word in the sentence must show up in the JSON
    known = set(re.findall(r"\d+", used))
    # these two limits are already inside the feature, not in the JSON
    if "f.small_card_10m" in used:
        known.add("100")
    if "f.dev_big_60m" in used:
        known.add("10000")
    missing = set(re.findall(r"\d+", QUOTED.sub(" ", text))) - known
    assert not missing or "unknown." in used, f"numbers missing: {missing}"
    for word in QUOTED.findall(text):
        assert json.dumps(word, ensure_ascii=False)[1:-1] in used, f"quoted text missing: {word}"
    return {k: rule[k] for k in ("when", "decision", "reason", "freeze", "stop")}


def ask(model, texts, timeout):
    body = {
        "contents": [{"parts": [{"text": PROMPT + json.dumps(texts, ensure_ascii=False)}]}],
        "generationConfig": {"temperature": 0, "responseMimeType": "application/json"},
    }
    request = urllib.request.Request(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        data=json.dumps(body).encode(),
        headers={"content-type": "application/json", "x-goog-api-key": os.environ.get("GEMINI_API_KEY", "")},
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        data = json.load(response)
    return json.loads(data["candidates"][0]["content"]["parts"][0]["text"])


async def translate(texts):
    # asks one model, and starts the next one if there is no good answer after 2 seconds
    start = time.monotonic()
    todo = {str(i): t for i, t in enumerate(texts)}
    names = models() * 2
    running = {}  # task -> model name
    while todo:
        left = BUDGET - (time.monotonic() - start)
        if left < 0.5:
            break
        if names:
            model = names.pop(0)
            running[asyncio.get_running_loop().run_in_executor(THREADS, ask, model, dict(todo), left)] = model
        if not running:
            break
        done, _ = await asyncio.wait(running, timeout=min(2, left), return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            model = running.pop(task)
            try:
                result = task.result()
            except Exception as error:
                logging.warning("%s failed: %r", model, error)
                await asyncio.sleep(0.2)
                continue
            for number, text in list(todo.items()):
                try:
                    cache[text] = check(text, result[number])
                    del todo[number]
                except Exception as error:
                    logging.warning("%s gave a bad rule: %r for %s", model, error, text)
    for task in running:
        task.cancel()
    for text in todo.values():
        try:
            when = backup_parser.parse(text)
            if when:
                backup[text] = check(text, {"when": when})
                logging.warning("used the backup parser for %s", text)
        except Exception as error:
            logging.warning("backup parser failed: %r", error)
    try:
        with open(CACHE_FILE, "w", encoding="utf-8") as f:
            json.dump(cache, f, ensure_ascii=False)
    except OSError:
        logging.warning("could not save the cache")


async def compile_rules(ruleset):
    # returns the list of compiled rules, or None if any rule failed
    try:
        enabled = [r for r in ruleset["rules"] if r["enabled"]]
        new = list({r["text"] for r in enabled if r["text"] not in cache})
        if new:
            # if another night is already translating a sentence, wait for it
            fresh = [text for text in new if text not in busy]
            if fresh:
                task = asyncio.create_task(translate(fresh))
                for text in fresh:
                    busy[text] = task
                task.add_done_callback(lambda _: [busy.pop(text, None) for text in fresh])
            await asyncio.gather(*{busy[text] for text in new if text in busy})
        return [{**(cache.get(r["text"]) or backup[r["text"]]), "id": r["id"], "priority": r["priority"]} for r in enabled]
    except Exception:
        logging.exception("could not compile")
        return None
