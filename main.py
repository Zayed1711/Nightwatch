# the web server: GET /health and POST /decide
import json
import os

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse

import validate
from sequencer import Night

# load the API key from .env when running on a laptop
ENV = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
if os.access(ENV, os.R_OK):  # on the server systemd gives us the key
    with open(ENV, encoding="utf-8-sig") as f:
        for line in f:
            if "=" in line and not line.startswith("#"):
                name, value = line.strip().split("=", 1)
                os.environ.setdefault(name, value.strip("\"' "))

app = FastAPI()
nights = {}  # session_id -> Night. kept in memory, so run only ONE worker


def error(code):
    return JSONResponse({"error": code}, status_code=400)


def bad_number(x):
    raise ValueError(x)  # NaN and Infinity are not real JSON


@app.get("/")
async def demo():
    # a small page to try the API by hand
    return FileResponse(os.path.join(os.path.dirname(os.path.abspath(__file__)), "index.html"))


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.post("/decide")
async def decide(request: Request):
    try:
        ev = json.loads(await request.body(), parse_constant=bad_number)
    except (ValueError, RecursionError):
        return error("MALFORMED_JSON")
    if not isinstance(ev, dict):
        return error("MALFORMED_JSON")
    problem = validate.check_envelope(ev)
    if problem:
        return error(problem)

    night = nights.get(ev["session_id"])
    if night is None and ev["type"] != "SESSION_START":
        return error("UNKNOWN_SESSION")
    problem = validate.check_fields(ev)
    if problem:
        return error(problem)

    if ev["type"] == "SESSION_START":
        if ev["seq"] != 1:
            return error("INVALID_FIELD")
        night = nights.setdefault(ev["session_id"], Night())
    elif night.session and "account_id" in validate.FIELDS[ev["type"]]:
        accounts = night.session.balances
        internal = ev["type"] == "TRANSFER" and ev["rail"] == "INTERNAL"
        if ev["account_id"] not in accounts or (internal and ev["counterparty"]["account_id"] not in accounts):
            return error("UNKNOWN_ACCOUNT")

    status, body = await night.submit(ev)
    return JSONResponse(body, status_code=status)
