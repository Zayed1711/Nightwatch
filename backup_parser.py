# used only if Gemini is down or over its limit
# it only knows simple sentences. if it is not sure it returns None, never a guess
import re

OPERATORS = [
    (r"(\d+) (?:taka |minutes ago |minutes |times )?or more", "gte"),
    (r"(\d+) (?:taka |minutes ago |minutes |times )?or less", "lte"),
    (r"at least (\d+)", "gte"),
    (r"no more than (\d+)", "lte"),
    (r"more than (\d+)", "gt"),
    (r"less than (\d+)", "lt"),
]
# words that change the meaning in ways this parser does not understand
TOO_HARD = r"\b(not|unless|either|none|neither|counting|missing|number|string|times the)\b|[\"“]"


def compare(clause, fact):
    found = [(m.group(1), op) for pattern, op in OPERATORS for m in re.finditer(pattern, clause)]
    if "no more than" in clause:
        found = [(n, op) for n, op in found if op != "gt"]
    if len(found) != 1:
        return None
    number, op = found[0]
    return {"fact": fact, "op": op, "value": int(number)}


def read_clause(clause):
    window = re.search(r"in the (\d+) minutes before", clause)
    rest = clause.replace(window.group(0), "") if window else clause

    if window and re.search(r"failed (to log ?in|logins?)", clause):
        n = int(window.group(1))
        names = {20: "20m", 30: "30m", 45: "45m", 60: "60m"}
        fact = "f.failed_25m" if n == 25 else f"f.failed_logins_{names[n]}" if n in names else None
        return compare(rest, fact) if fact else None
    if window and "outgoing payment" in clause and not re.search(r"\b(sum|total)\b", clause):
        n = int(window.group(1))
        fact = f"f.out_count_{n}m" if n in (10, 15, 20, 25, 30) else "f.out_cnt_60m" if n == 60 else None
        return compare(rest, fact) if fact else None
    if window:
        return None
    if re.search(r"sim( card)? (was )?(swap|replaced)", clause):
        return compare(clause, "f.mins_since_sim_swap")
    if re.search(r"payee .*never paid( before)?", clause):
        return {"fact": "counterparty.is_new", "op": "eq", "value": True}
    if re.search(r"\bthe amount is\b|\ban amount of\b", clause) and "average" not in clause:
        return compare(clause, "event.amount")
    rail = re.search(r"sent by (rtgs|npsb|beftn)", clause)
    if rail:
        return {"fact": "event.rail", "op": "eq", "value": rail.group(1).upper()}
    if re.search(r"aged 60 or more", clause):
        return {"fact": "event.customer.age_band", "op": "eq", "value": "60+"}
    return None


def parse(text):
    plain = text.lower().replace("’", "'")
    # brackets only list the four kinds of outgoing payment
    plain = re.sub(r"\([^)]*\)", "", plain)
    # only the "If <condition>, (then) decline it ..." shape
    match = re.match(r"\s*if (.+?),?\s+(?:then )?(?:approve|hold|decline) it\b", plain)
    if not match:
        return None
    condition = match.group(1)
    if re.search(TOO_HARD, condition):
        return None
    protected = re.sub(r"or (more|less)", r"or_\1", condition)
    has_and = re.search(r"\band\b", protected) is not None
    has_or = re.search(r"\bor\b", protected) is not None
    if has_and and has_or:
        return None  # grouping is unclear, leave it
    parts = re.split(r",?\s+\bor\b\s+" if has_or else r",?\s+\band\b\s+", protected)
    leaves = [read_clause(p.replace("or_", "or ").strip(" ,")) for p in parts]
    if any(leaf is None for leaf in leaves):
        return None
    if len(leaves) == 1:
        return leaves[0]
    return {"any" if has_or else "all": leaves}


if __name__ == "__main__":
    simple = ("If the customer has failed to log in 2 or more times in the 45 minutes before this event, and "
              "their SIM was swapped 60 minutes ago or less, hold it for the analysts as an account takeover, "
              "and keep checking the rest.")
    assert parse(simple) == {"all": [{"fact": "f.failed_logins_45m", "op": "gte", "value": 2},
                                     {"fact": "f.mins_since_sim_swap", "op": "lte", "value": 60}]}
    big = "If the amount is more than 20000 Taka and it is sent by RTGS, decline it with no fraud reason."
    assert parse(big)["all"][0] == {"fact": "event.amount", "op": "gt", "value": 20000}
    assert parse("If the amount is more than 5 or it is not sent by RTGS, hold it.") is None
    assert parse("If the amount is more than 5 and sent by RTGS or aged 60 or more, hold it.") is None
    print("parser ok")
