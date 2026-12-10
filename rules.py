# runs the compiled rules. no AI here, so the same input always gives the same answer
import unicodedata

from features import MISSING, fact

STRENGTH = {"APPROVE": 0, "HOLD": 1, "DECLINE": 2}


def is_num(x):
    return isinstance(x, int) and not isinstance(x, bool)


def same(a, b):
    return type(a) is type(b) and a == b


def clean(text):
    return unicodedata.normalize("NFC", text).lower()


def compare(value, op, target):
    if op == "is_missing":
        return value is MISSING or value is None
    if value is MISSING or value is None:
        return False
    if op in ("eq", "neq"):
        if type(value) is not type(target):
            return False
        return (value == target) == (op == "eq")
    if op in ("gt", "gte", "lt", "lte"):
        if not is_num(value) or not is_num(target):
            return False
        if op == "gt":
            return value > target
        if op == "gte":
            return value >= target
        if op == "lt":
            return value < target
        return value <= target
    if op in ("in", "not_in"):
        if not isinstance(target, list) or isinstance(value, (dict, list)):
            return False
        found = any(same(value, item) for item in target)
        return found == (op == "in")
    if op == "contains_any":
        if not isinstance(value, str) or not isinstance(target, list):
            return False
        return any(isinstance(item, str) and clean(item) in clean(value) for item in target)
    return False


def is_true(cond, values):
    if "all" in cond:
        return all(is_true(c, values) for c in cond["all"])
    if "any" in cond:
        return any(is_true(c, values) for c in cond["any"])
    if "not" in cond:
        return not is_true(cond["not"], values)
    return compare(values[cond["fact"]], cond["op"], cond.get("value"))


def facts_in(cond, names):
    if "all" in cond or "any" in cond:
        for child in cond.get("all", cond.get("any")):
            facts_in(child, names)
    elif "not" in cond:
        facts_in(cond["not"], names)
    else:
        names.add(cond["fact"])


def evaluate(rules, default, ev, session):
    # rules = compiled rules, disabled ones already removed
    ordered = sorted(rules, key=lambda r: (r["priority"], r["id"]))
    names = set()
    for rule in ordered:
        facts_in(rule["when"], names)
    values = {name: fact(name, ev, session) for name in names}

    matched = []
    for rule in ordered:
        if is_true(rule["when"], values):
            matched.append(rule)
            if rule["stop"]:
                break

    if matched:
        # strictest decision wins, and only the rules with that decision give reasons
        # (organisers' clarification)
        decision = max((r["decision"] for r in matched), key=STRENGTH.get)
        reasons = []
        for r in matched:
            if r["decision"] == decision and r["reason"] != "NONE" and r["reason"] not in reasons:
                reasons.append(r["reason"])
    else:
        decision = default["decision"]
        reasons = [default["reason"]] if default["reason"] != "NONE" else []

    shown = {k: (None if v is MISSING else v) for k, v in values.items() if not k.startswith("event.")}
    freeze = decision == "DECLINE" and any(r["decision"] == "DECLINE" and r["freeze"] for r in matched)
    return decision, reasons or ["NONE"], [r["id"] for r in matched], freeze, shown
