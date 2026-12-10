# one Session = one night. keeps balances, holds, freezes and history
from features import OUT
from rules import evaluate

MONEY_IN = ("SALARY_CREDIT", "REMITTANCE_IN")


class Session:
    def __init__(self, config):
        self.balances = {a["account_id"]: a["balance"] for a in config["accounts"]}
        self.capacity = config["hold_capacity_per_hour"]
        self.gap = config["gap_timeout_ms"] / 1000
        self.default = config["rules"]["default"]
        self.rules = []
        self.history = []
        self.by_seq = {}        # seq -> (event, decision)
        self.open_holds = {}    # seq -> event
        self.holds_used = {}    # hour -> number of holds
        self.frozen = set()
        self.fraud_payees = set()

    def process(self, ev):
        kind = ev["type"]
        if kind in MONEY_IN:
            self.balances[ev["account_id"]] += ev["amount"]
            answer = self.money_answer(ev, "APPROVE", ["NONE"], [], "Money coming in is always credited.")
        elif kind in OUT:
            answer = self.money_out(ev)
        else:
            if kind == "ANALYST_VERDICT":
                self.verdict(ev)
            answer = {"decision": "ACK", "reason_codes": ["NONE"], "matched_rules": [], "actions": []}
        self.history.append(ev)
        self.by_seq[ev["seq"]] = (ev, answer["decision"])
        return answer

    def money_answer(self, ev, decision, reasons, matched, why):
        return {"decision": decision, "reason_codes": reasons, "matched_rules": matched, "actions": [],
                "balance_after": self.balances[ev["account_id"]], "explanation": why}

    def money_out(self, ev):
        account, amount = ev["account_id"], ev["amount"]
        if account in self.frozen:
            return self.money_answer(ev, "DECLINE", ["ACCOUNT_FROZEN"], [], "The account is frozen.")
        if self.balances[account] < amount:
            return self.money_answer(ev, "DECLINE", ["INSUFFICIENT_FUNDS"], [],
                                     "The available balance is lower than the amount.")

        decision, reasons, matched, freeze, facts = evaluate(self.rules, self.default, ev, self)
        why = f"Rules {matched} matched, so {decision}." if matched else f"No rule matched, default {decision}."
        if facts:
            why += " Facts: " + ", ".join(f"{k}={v}" for k, v in sorted(facts.items())) + "."

        if decision == "HOLD":
            hour = ev["ts"][:13]
            if self.holds_used.get(hour, 0) >= self.capacity:
                decision, reasons = "APPROVE", ["HOLD_CAPACITY_EXCEEDED"]
                why += " Analysts have no holds left this hour."
            else:
                self.holds_used[hour] = self.holds_used.get(hour, 0) + 1
                self.open_holds[ev["seq"]] = ev

        if decision != "DECLINE":
            self.balances[account] -= amount
        if decision == "APPROVE":
            self.credit_internal(ev)

        answer = self.money_answer(ev, decision, reasons, matched, why)
        answer["facts"] = facts
        if freeze:
            self.frozen.add(account)
            answer["actions"] = [{"type": "FREEZE", "account_id": account}]
        return answer

    def credit_internal(self, ev):
        if ev["type"] == "TRANSFER" and ev["rail"] == "INTERNAL":
            self.balances[ev["counterparty"]["account_id"]] += ev["amount"]

    def verdict(self, ev):
        seq = ev["ref_seq"]
        if seq not in self.by_seq:
            return
        old = self.by_seq[seq][0]
        if ev["verdict"] == "FRAUD" and old["type"] == "TRANSFER":
            self.fraud_payees.add(old["counterparty"]["account_id"])
        held = self.open_holds.pop(seq, None)
        if held is None:
            return
        if ev["verdict"] == "FRAUD":
            self.balances[held["account_id"]] += held["amount"]
        else:
            self.credit_internal(held)
