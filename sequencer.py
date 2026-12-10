# puts the events of one night back in order, handles duplicates and lost events
import asyncio
import json
import logging

import compiler
from bank import Session

ACK = {"decision": "ACK", "reason_codes": ["NONE"], "matched_rules": [], "actions": []}


class Night:
    def __init__(self):
        self.session = None
        self.next = 1
        self.done = {}      # seq -> (key, status, body)
        self.waiting = {}   # seq -> (key, event, future, compile task)
        self.running = False
        self.timer = None

    async def submit(self, ev):
        seq = ev["seq"]
        # received_at is not compared, it can change when an event is resent
        key = json.dumps({k: v for k, v in ev.items() if k != "received_at"}, sort_keys=True)
        old = self.done.get(seq) or self.waiting.get(seq)
        if old:
            if old[0] != key:
                return 409, {"error": "PAYLOAD_MISMATCH"}
            if seq in self.done:
                return old[1], old[2]
            return await asyncio.shield(old[2])
        if seq < self.next:
            return 409, {"error": "STALE_SEQ"}

        # start translating rules right away, even if it is not their turn yet
        task = None
        if ev["type"] == "SESSION_START":
            task = asyncio.create_task(compiler.compile_rules(ev["config"]["rules"]))
        elif ev["type"] == "RULES_UPDATE":
            task = asyncio.create_task(compiler.compile_rules(ev["rules"]))
        future = asyncio.get_running_loop().create_future()
        self.waiting[seq] = (key, ev, future, task)
        self.kick()
        return await asyncio.shield(future)

    def kick(self):
        if not self.running:
            self.running = True
            self.drain_task = asyncio.create_task(self.drain())

    async def drain(self):
        while self.next in self.waiting:
            if self.timer:
                self.timer.cancel()
                self.timer = None
            seq = self.next
            key, ev, future, task = self.waiting[seq]
            try:
                status, body = await self.handle(ev, task)
            except Exception:
                logging.exception("failed on %s seq %s", ev["session_id"], seq)
                status, body = 200, ACK
            self.done[seq] = (key, status, body)
            del self.waiting[seq]
            self.next += 1
            future.set_result((status, body))
        self.running = False
        if self.waiting and not self.timer and self.session:
            self.timer = asyncio.get_running_loop().call_later(self.session.gap, self.give_up)

    def give_up(self):
        # the missing events are lost, move on
        self.timer = None
        if self.waiting and self.next not in self.waiting:
            self.next = min(self.waiting)
            self.kick()

    async def handle(self, ev, task):
        if ev["type"] == "SESSION_START":
            self.session = Session(ev["config"])
        if task is None:
            return 200, self.session.process(ev)
        rules = await task
        if rules is None:
            return 422, {"error": "COMPILATION_FAILED"}
        self.session.rules = rules
        self.session.default = (ev.get("rules") or ev["config"]["rules"])["default"]
        return 200, self.session.process(ev)
