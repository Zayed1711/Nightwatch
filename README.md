# Night Watch (Byte City AI Hackathon, Mission 01)

A bank fraud rule engine as an HTTP API. It receives the events of a "night", keeps every balance right, and applies fraud rules that arrive as spoken English.

Live: `https://nightwatch.antonymstudios.com` (`GET /health`, `POST /decide`)

Open the address in a browser for a small demo page.

## For examiners: check it in one minute

A detailed Bangla + English guide is in [EVALUATOR_GUIDE.md](EVALUATOR_GUIDE.md).

```
python quick_check.py
```

It needs only Python (no installs) and runs against the live service: health, a plain English rule, a hold, out-of-order and repeated events, an analyst verdict, and bad input. Pass a base URL to test a local copy.

By hand: open [`/health`](https://nightwatch.antonymstudios.com/health), or the [demo page](https://nightwatch.antonymstudios.com) and pick a story.

| What is required | Where | Test |
|---|---|---|
| Endpoints, status and error codes | `main.py`, `validate.py` | `test_edge.py`, `test_hidden.py` |
| Late, repeated and lost events | `sequencer.py` | `test_edge.py` |
| Balances, holds, capacity, freezes, verdicts | `bank.py` | `test_hidden.py` |
| 49 features and the built-in facts | `features.py` | `test_features.py` |
| Rule evaluation | `rules.py` | `test_hidden.py` |
| Plain English rules, also changed mid-night | `compiler.py`, `prompt.txt` | `test_translate.py`, `test_translate_features.py` |
| Many nights at once | one async worker | `test_load.py` |

## How it works

```
request -> validate -> put in order -> bank checks -> rules -> ledger -> reply
```

**The AI only translates rules. Plain code makes every decision**, so the same input always gives the same answer and every decision can be explained.

| File | What it does |
|---|---|
| `main.py` | the two endpoints |
| `validate.py` | error codes for bad input |
| `sequencer.py` | out-of-order, duplicate and lost events |
| `bank.py` | balances, holds, freezes, analyst verdicts |
| `rules.py` | strict rule evaluator |
| `features.py` | every fact and feature a rule can read |
| `compiler.py` | English to JSON with Gemini, checked by code and cached on disk |
| `backup_parser.py` | handles simple sentences if Gemini is unavailable |

### Checking the AI
- Decision, reason, freeze and stop are read from the fixed outcome words by code.
- Numbers, quoted words and comparison words ("or more", "less than" ...) in the sentence are compared with the JSON.
- A doubtful translation is retried. If no better one arrives, the best valid one is used.
- If a rule cannot be translated at all, we answer `422` and keep the old rules.
- The backup parser only answers when it is sure, otherwise it gives up.

## Writing rules
- Give exact numbers, like `3 or more` and `10 minutes`. Words like "short" or "small" cannot be measured, so such a condition is never true.
- Only certain time windows exist (listed in `features.py`). Something like "every 2-3 hours" is not supported.
- Say `approve it`, `hold it` or `decline it`, not "block the account". To freeze, add `freeze the account`.
- End with `keep checking the rest` or `don't check any further rules`.

Example:

> If this account sent 3 or more outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in the 10 minutes before this one, and the amount is 500 Taka or less, decline it as card testing, freeze the account, and don't check any further rules.

On the demo page, press **Test my rule** four times with 49 Taka: three payments pass and the fourth is blocked.

## Run it

Needs Python 3.10+ and a Gemini API key.

```
pip install -r requirements.txt
echo GEMINI_API_KEY=your_key > .env
uvicorn main:app --port 8000 --workers 1
```

Use **one worker only**, because all state is in memory.

## Test

```
python test_edge.py
python test_hidden.py
python test_features.py
python test_translate.py accuracy      # uses Gemini
python test_translate_features.py      # uses Gemini
python backup_parser.py
python test_night0.py http://127.0.0.1:8000 path/to/Night_Watch_Night_0.json
```

## Tech stack
Python, FastAPI, Uvicorn, nginx, systemd, Ubuntu VPS.

## AI tools and models used
- **Claude Code (Claude Sonnet 5.5)**: planning, writing and testing the code.
- **Google Gemini** (`gemini-3.5-flash-lite`, `gemini-flash-lite-latest`, `gemini-3.6-flash`, `gemini-3-flash-preview`, `gemini-3.1-flash-lite`): translates rule sentences while the service runs.

## Open-source libraries
FastAPI, Uvicorn (and their dependencies). `httpx` is used by the local test client.

## Several matching rules
As the organisers clarified: the strictest decision wins (DECLINE > HOLD > APPROVE), and `reason_codes` lists only the reasons of the matched rules with that decision, in rule order.

## Limits
- State is lost if the process restarts.
- Free Gemini keys have rate limits. The cache and backup parser reduce, but do not remove, this risk.

## Future work: a local small language model
A bank should not send its fraud rules to an outside company. We plan to replace Gemini with a small language model running on the bank's own server, so rules and data never leave it. It would sit behind the same code checks, so a weak translation is still rejected.
