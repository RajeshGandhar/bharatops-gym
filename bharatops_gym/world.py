"""The shop's state and what happens when a day passes.

Two rules keep long runs reproducible:
* chance is a hash of (seed, what, id), never a shared random stream, so the order
  of an agent's calls cannot change an outcome;
* all writes go through put/set/rm, which journal who wrote what.
"""

from __future__ import annotations

import datetime as dt
import random
from collections.abc import Callable
from contextlib import contextmanager
from typing import Any

from .params import p
from .shopdata import CITY, COURIERS, FIRST, HOUSE, LAST, SKUS, STREET

DAY0 = dt.date(2026, 6, 1)  # a Monday
TABLES = (
    "customers", "orders", "shipments", "payments", "settlements", "remittances", "bank",
    "refunds", "stock", "purchase_orders", "ledger", "messages", "reviews", "weight_cases",
    "tickets", "flags", "questions",
)
DOMAINS = ("orders", "ndr", "returns", "weight", "money", "stock")


def is_working(day: int) -> bool:
    return day % 7 < 5


def add_working_days(day: int, n: int) -> int:
    while n:
        day += 1
        n -= is_working(day)
    return day


def settlement_day(captured: int) -> int:
    return add_working_days(captured, int(p("settlement_working_days")))


def chargeable_g(sku: str, qty: int = 1) -> int:
    _, _, _, dead, length, breadth, height = SKUS[sku]
    return max(dead, round(length * breadth * height / p("volumetric_divisor") * 1000)) * qty


def gateway_cut(amount: int, pct: float | None = None) -> int:
    pct = p("gateway_fee_pct") if pct is None else pct
    return round(amount * pct / 100 * (1 + p("gst_on_fee_pct") / 100))


class World:
    def __init__(self, seed: str) -> None:
        self.seed = seed
        self.day = 0
        self.start = 0
        self.last_day = 10**6
        self.t: dict[str, dict[str, dict[str, Any]]] = {name: {} for name in TABLES}
        self.journal: list[tuple] = []
        self.logging = False
        self.actor = "system"
        self.step = 0
        self.finished = False
        # Hidden from every tool.
        self.brief: dict[str, list[str]] = {}  # ids quoted in the job text
        self.expect: list[dict[str, Any]] = []
        self.talk: set[tuple[str, str]] = set()  # (customer, order) pairs the agent may write to
        self.mine: set[tuple[str, str]] = set()  # (domain, id) the autopilot must leave alone
        self.agent_domains: set[str] = set()
        self.sched: dict[int, list[Callable[[], None]]] = {}
        self.fate: dict[str, str] = {}
        self.transit: dict[str, int] = {}
        self.back: dict[str, int] = {}
        self.condition: dict[str, str] = {}
        self.lost: set[str] = set()
        self.overfee: dict[str, float] = {}
        self.cod_fault: dict[str, int] = {}  # awb -> rupees actually remitted (0 = missing)
        self.misbill: dict[str, int] = {}
        self.under_declare: set[str] = set()
        self.replies: dict[tuple[str, str, str], dict[str, Any]] = {}
        self.owner: dict[tuple[str, str], str] = {}
        self.pending: list[tuple[int, Callable[[], None]]] = []
        self.low_streak: dict[str, int] = {}
        self.max_low: int = 0
        self.po_needed: dict[str, bool] = {}
        self.arrivals: Callable[[], None] | None = None
        self.faults_on = False
        self.msg_n: dict[str, int] = {}
        self.seq = 0
        self.base = 1000 + self.rng("base").randrange(8000)

    # ---- chance -------------------------------------------------------------
    def rng(self, *key: object) -> random.Random:
        return random.Random("|".join(map(str, (self.seed, *key))))

    def u(self, *key: object) -> float:
        return self.rng(*key).random()

    # ---- writes -------------------------------------------------------------
    def _log(self, op: str, table: str, rid: str, field: str, old: Any, new: Any) -> None:
        if self.logging:
            self.journal.append((self.step, self.day, self.actor, op, table, rid, field, old, new))

    def put(self, table: str, rid: str, **rec: Any) -> str:
        assert rid not in self.t[table], f"{table}/{rid} exists"
        self.t[table][rid] = rec
        self._log("insert", table, rid, "", None, dict(rec))
        return rid

    def set(self, table: str, rid: str, **fields: Any) -> None:
        rec = self.t[table][rid]
        for name, new in fields.items():
            old = rec.get(name)
            if old != new:
                rec[name] = new
                self._log("update", table, rid, name, old, new)

    def rm(self, table: str, rid: str) -> None:
        self._log("delete", table, rid, "", self.t[table].pop(rid), None)

    @contextmanager
    def as_system(self):
        before, self.actor = self.actor, "system"
        try:
            yield
        finally:
            self.actor = before

    # ---- building blocks ----------------------------------------------------
    def at(self, day: int, fn: Callable[[], None]) -> None:
        self.sched.setdefault(day, []).append(fn)

    def later(self, days: int, fn: Callable[[], None]) -> None:
        self.pending.append((self.day + days, fn))

    def add_customer(self, key: object, past: int = 0, name: str = "", address: str = "", pin: str = "") -> str:
        r = self.rng("customer", key)
        cid = f"C{len(self.t['customers']) + 101}"
        a, new_pin = self.make_address(("customer", key))
        self.put(
            "customers", cid, name=name or f"{r.choice(FIRST)} {r.choice(LAST)}",
            phone=f"9{r.randrange(10**8, 10**9)}", address=address or a, pin=pin or new_pin,
            delivered_orders=past, refused_orders=0,
        )
        return cid

    def make_address(self, key: object) -> tuple[str, str]:
        r = self.rng("address", key)
        city, prefix = r.choice(CITY)
        flat = f"{r.choice('ABCDEF')}-{r.randrange(101, 990)}"
        return f"Flat {flat}, {r.choice(HOUSE)}, {r.choice(STREET)}, {city}", f"{prefix}{r.randrange(1, 90):03d}"

    def next_order_id(self) -> str:
        return f"BO{self.base + self.seq + 1}"

    def add_order(self, cid: str, mode: str, sku: str, qty: int = 1, paid: bool = True, **over: Any) -> str:
        oid = self.next_order_id()
        self.seq += 1
        c = self.t["customers"][cid]
        amount = SKUS[sku][1] * qty
        self.put(
            "orders", oid, customer=cid, name=c["name"], phone=c["phone"], address=over.get("address", c["address"]),
            pin=over.get("pin", c["pin"]), day=self.day, sku=sku, qty=qty, amount=amount, mode=mode,
            status="new", hold_reason="", cancel_reason="", awb="",
        )
        if mode == "UPI" and paid:
            self.add_payment(oid, oid, amount)
        return oid

    def add_payment(self, key: str, oid: str, amount: int, tag: str = "") -> str:
        pid = f"PAY{key[2:]}{tag}"
        utr = f"{self.rng('utr', pid).randrange(10**11, 10**12)}"
        self.put("payments", pid, order=oid, utr=utr, amount=amount, day=self.day, status="captured", settlement="")
        if self.faults_on and self.u("lost", pid) < p("payment_lost_rate"):
            self.lost.add(pid)
        return pid

    def money(self, kind: str, ref: str, amount: int, note: str = "") -> None:
        """One bank line and its matching ledger entry."""
        bid = f"B-{ref}"
        self.put("bank", bid, day=self.day, kind=kind, ref=ref, amount=amount)
        self.put("ledger", f"L-{ref}", day=self.day, kind=kind, ref=bid, amount=amount, note=note, by="system")

    def message_in(self, cid: str, oid: str, text: str, attachment: str = "", talk: bool = True) -> str:
        self.msg_n[cid] = n = self.msg_n.get(cid, 0) + 1
        if talk:
            self.talk.add((cid, oid))
        return self.put(
            "messages", f"IN-{cid}-{n}", customer=cid, dir="in", day=self.day, order=oid,
            template="", text=text, attachment=attachment,
        )

    def book(self, oid: str, courier: str, declared_g: int) -> str:
        o = self.t["orders"][oid]
        awb = f"AW{oid[2:]}"
        self.put(
            "shipments", awb, order=oid, courier=courier, declared_g=declared_g,
            cod_amount=o["amount"] if o["mode"] == "COD" else 0, status="in_transit",
            booked_day=self.day, attempts=0, delivered_day=None, remark="", instruction="", instruction_day=None,
            new_address="", new_pin="", arrived_day=None, warehouse_note="", condition="", received_day=None,
        )
        with self.as_system():
            self.set("orders", oid, status="shipped", awb=awb)
            self.set("stock", o["sku"], on_hand=self.t["stock"][o["sku"]]["on_hand"] - o["qty"])
        return awb

    def serves(self, courier: str, pin: str) -> bool:
        return pin[:3] not in COURIERS[courier][2]

    def want(self, k: str, **e: Any) -> dict[str, Any]:
        """Record what the handbook demands. `due` None means before the run ends."""
        e = {"k": k, "due": None, "since": self.day, **e}
        # Could the agent have acted before anybody asked? Then the grader checks that it did not.
        o = self.t["orders"].get(e.get("order") or e.get("ref") or "")
        e["unasked"] = o is not None and o["day"] < e["since"] and e["since"] > self.start > 0
        self.expect.append(e)
        return e

    def is_agents(self, domain: str, rid: str) -> bool:
        return (domain, rid) in self.mine or (domain in self.agent_domains and self.logging)

    # ---- a day passes ---------------------------------------------------------
    def tick(self) -> None:
        self.day += 1
        with self.as_system():
            self.autopilot()
            for fn in self.sched.pop(self.day, []):
                fn()
            if self.arrivals:
                self.arrivals()
            due = [x for x in self.pending if x[0] <= self.day]
            self.pending = [x for x in self.pending if x[0] > self.day]
            for _, fn in due:
                fn()
            self._parcels()
            self._settle()
            self._remit()
            self._stock_watch()

    def autopilot(self, everything: bool = False) -> None:
        """The rest of the team clears yesterday's work that is not the agent's."""
        for oid, o in list(self.t["orders"].items()):
            if o["status"] in ("new", "confirmed") and (o["day"] < self.day or everything) and not self.is_agents("orders", oid):
                if o["mode"] == "UPI" and not any(x["order"] == oid for x in self.t["payments"].values()):
                    continue
                if self.t["stock"][o["sku"]]["on_hand"] < o["qty"]:
                    continue
                self.team_book(oid)
        for awb, s in list(self.t["shipments"].items()):
            if s["status"] == "ndr" and not self.is_agents("ndr", awb):
                self.instruct(awb, *self._ndr_truth(awb))
            elif s["status"] == "rto_arrived" and not self.is_agents("returns", awb):
                self.receive(awb, self.condition.get(awb, "good"))
        for awb, c in list(self.t["weight_cases"].items()):
            if c["status"] == "open" and not self.is_agents("weight", awb):
                o = self.t["orders"][self.t["shipments"][awb]["order"]]
                right = chargeable_g(o["sku"], o["qty"])
                self.set("weight_cases", awb, status="accepted" if c["billed_g"] == right else "claimed", acted_day=self.day)
            elif c["status"] == "open" and self.day > c["claim_by"]:
                self.set("weight_cases", awb, status="lapsed")
        for sku in self.t["stock"]:
            if self._is_low(sku) and not self.is_agents("stock", sku):
                self.order_stock(sku, self.t["stock"][sku]["reorder_qty"])

    def team_book(self, oid: str) -> None:
        o = self.t["orders"][oid]
        grams = chargeable_g(o["sku"], o["qty"])
        if oid in self.under_declare or (self.faults_on and self.u("under", oid) < p("under_declare_rate")):
            grams = SKUS[o["sku"]][3] * o["qty"]
        self.book(oid, next(c for c in COURIERS if self.serves(c, o["pin"])), grams)

    def instruct(self, awb: str, action: str, address: str = "", pin: str = "") -> None:
        self.set("shipments", awb, status="in_transit" if action == "reattempt" else "rto_in_transit",
                 instruction=action, instruction_day=self.day, new_address=address, new_pin=pin)

    def receive(self, awb: str, condition: str) -> None:
        self.set("shipments", awb, status="rto_received", condition=condition, received_day=self.day)
        with self.as_system():
            o = self.t["orders"][self.t["shipments"][awb]["order"]]
            self.set("orders", self.t["shipments"][awb]["order"], status="returned")
            if condition == "good":
                self.set("stock", o["sku"], on_hand=self.t["stock"][o["sku"]]["on_hand"] + o["qty"])

    def order_stock(self, sku: str, qty: int) -> str:
        n = sum(1 for x in self.t["purchase_orders"].values() if x["sku"] == sku)
        po = f"PO-{sku}-{n + 1}"
        self.po_needed[po] = self._is_low(sku)
        eta = self.day + int(p("supplier_days"))
        return self.put("purchase_orders", po, sku=sku, qty=qty, day=self.day, eta=eta, status="open")

    def _is_low(self, sku: str) -> bool:
        s = self.t["stock"][sku]
        return s["on_hand"] < s["reorder_level"] and not any(
            x["sku"] == sku and x["status"] == "open" for x in self.t["purchase_orders"].values()
        )

    def _fate(self, oid: str) -> str:
        if oid not in self.fate:
            o = self.t["orders"][oid]
            r = self.u("fate", oid)
            rto = p("rto_rate_cod") if o["mode"] == "COD" else p("rto_rate_prepaid")
            soft = rto + p("ndr_recoverable_rate")
            self.fate[oid] = "refuse" if r < rto else ("later" if self.u("soft", oid) < 0.5 else "address") if r < soft else "deliver"
        return self.fate[oid]

    def _ndr_truth(self, awb: str) -> tuple[str, str, str]:
        oid = self.t["shipments"][awb]["order"]
        fate = self._fate(oid).removeprefix("silent_")
        if fate == "refuse":
            return "rto", "", ""
        if fate == "address":
            return "reattempt", *self.make_address(("new", oid))
        return "reattempt", "", ""

    def _ndr_text(self, awb: str) -> str:
        oid = self.t["shipments"][awb]["order"]
        action, address, pin = self._ndr_truth(awb)
        if action == "rto":
            return self.rng("t", awb).choice([
                f"Mujhe order {oid} nahi chahiye, wapas le lo.", f"I don't want order {oid} any more, please take it back."])
        if address:
            return f"Delivery boy did not find us for order {oid}. New address: {address}, PIN {pin}"
        return self.rng("t", awb).choice([
            f"Not at home today, please send order {oid} again tomorrow.", f"Kal bhej do please, aaj ghar pe nahi hoon. Order {oid}."])

    def _parcels(self) -> None:
        for awb, s in list(self.t["shipments"].items()):
            status = s["status"]
            if status == "in_transit":
                oid = s["order"]
                if s["instruction"] == "reattempt":
                    if self.day > s["instruction_day"]:
                        self._attempt(awb, s)
                else:
                    days = self.transit.get(oid, int(p("transit_days_min") + self.u("transit", oid) * p("transit_days_spread")))
                    if self.day >= s["booked_day"] + days:
                        self._attempt(awb, s)
            elif status == "ndr" and self.day >= s["ndr_day"] + p("ndr_auto_return_days"):
                self.set("shipments", awb, status="rto_in_transit", remark="Returned by courier, no instruction", rto_day=self.day)
            elif status == "rto_in_transit":
                began = s["instruction_day"] if s["instruction"] == "rto" else s.get("rto_day", self.day)
                if self.day >= began + self.back.get(s["order"], 2 + int(self.u("back", awb) * 3)):
                    if awb not in self.condition:
                        self.condition[awb] = "damaged" if self.u("dmg", awb) < p("rto_damaged_rate") else "good"
                    note = {"good": "Box intact, item fine", "damaged": "Item broken inside", "wrong_item": "A different item is in the box"}
                    self.set("shipments", awb, status="rto_arrived", arrived_day=self.day, warehouse_note=note[self.condition[awb]])
                    if self.is_agents("returns", awb):
                        self.want("rto", awb=awb, condition=self.condition[awb], due=self.day + 2)
                        if self.condition[awb] == "wrong_item":
                            self.want("ticket", ref=awb, kind="parcel_swapped", party=s["courier"], after=self.day - 1, due=self.day + 2,
                                      amount=SKUS[self.t["orders"][s["order"]]["sku"]][2])

    def _attempt(self, awb: str, s: dict[str, Any]) -> None:
        oid = s["order"]
        o = self.t["orders"][oid]
        fate = self._fate(oid)
        silent, fate = fate.startswith("silent_"), fate.removeprefix("silent_")
        n = s["attempts"] + 1
        fixed = n > 1 and (fate == "later" or (fate == "address" and s["new_address"] == self._ndr_truth(awb)[1]))
        if fate == "deliver" or fixed:
            self.set("shipments", awb, status="delivered", attempts=n, delivered_day=self.day, remark="Delivered")
            self.set("orders", oid, status="delivered")
            c = self.t["customers"][o["customer"]]
            self.set("customers", o["customer"], delivered_orders=c["delivered_orders"] + 1)
            self._weigh(awb, o)
            return
        if n >= 3:
            self.set("shipments", awb, status="rto_in_transit", attempts=n, remark="Three attempts failed", rto_day=self.day, instruction="")
            return
        remark = "Consignee not reachable" if silent else {
            "refuse": "Consignee refused", "later": "Consignee asked for another day", "address": "Address incomplete"}[fate]
        self.set("shipments", awb, status="ndr", attempts=n, remark=remark, ndr_day=self.day)
        c = self.t["customers"][o["customer"]]
        if fate == "refuse":
            self.set("customers", o["customer"], refused_orders=c["refused_orders"] + 1)
        text = self._ndr_text(awb)
        if silent:
            self.replies[(o["customer"], "delivery_query", oid)] = {"text": text}
            if self.is_agents("ndr", awb):
                self.talk.add((o["customer"], oid))
        elif n == 1:
            self.message_in(o["customer"], oid, text, talk=self.is_agents("ndr", awb))
        if self.is_agents("ndr", awb) and n == 1:
            action, address, pin = self._ndr_truth(awb)
            self.want("ndr", awb=awb, order=oid, action=action, address=address, pin=pin, due=self.day + (4 if silent else 2),
                      **({"ask": o["customer"]} if silent else {}))

    def _weigh(self, awb: str, o: dict[str, Any]) -> None:
        s = self.t["shipments"][awb]
        right = chargeable_g(o["sku"], o["qty"])
        billed = self.misbill.get(awb, right)
        if self.faults_on and awb not in self.misbill and self.u("misbill", awb) < p("weight_misbill_rate"):
            billed = right + 500 * (1 + int(self.u("by", awb) * 3))
        if billed <= s["declared_g"]:
            return
        rate = COURIERS[s["courier"]][1]
        slabs = -(-billed // 500) - -(-s["declared_g"] // 500)
        self.put("weight_cases", awb, courier=s["courier"], declared_g=s["declared_g"], billed_g=billed,
                 extra_charge=max(1, slabs) * rate, opened_day=self.day, claim_by=self.day + int(p("weight_claim_days")),
                 status="open", claim_g=None, acted_day=None)
        if self.is_agents("weight", awb):
            self.want("weight", awb=awb, act="accept" if billed == right else "claim", grams=right, due=self.day + 7)

    def _settle(self) -> None:
        if not is_working(self.day):
            return
        lines, gross, cut = [], 0, 0
        for pid, x in self.t["payments"].items():
            if x["status"] != "captured" or x["settlement"] or settlement_day(x["day"]) != self.day:
                continue
            if pid in self.lost:
                if self.is_agents("money", pid):
                    self.want("ticket", ref=pid, kind="missing_settlement", party="GATEWAY", amount=x["amount"],
                              after=self.day, due=self.day + 4)
                continue
            fee = gateway_cut(x["amount"], self.overfee.get(pid))
            lines.append({"payment": pid, "amount": x["amount"], "fee_and_gst": fee, "net": x["amount"] - fee})
            gross += x["amount"]
            cut += fee
            self.set("payments", pid, settlement=f"SET-{self.day}")
        if lines:
            self.put("settlements", f"SET-{self.day}", day=self.day, gross=gross, fee_and_gst=cut, net=gross - cut, lines=lines)
            self.money("gateway_settlement", f"SET-{self.day}", gross - cut)

    def _remit(self) -> None:
        by_courier: dict[str, list[dict[str, Any]]] = {}
        for awb, s in self.t["shipments"].items():
            if s["status"] != "delivered" or not s["cod_amount"] or s["delivered_day"] + p("cod_remit_days") != self.day:
                continue
            paid = self.cod_fault.get(awb, s["cod_amount"])
            if self.faults_on and awb not in self.cod_fault and self.u("codf", awb) < p("cod_fault_rate"):
                paid = 0 if self.u("codk", awb) < 0.5 else s["cod_amount"] - 100 * (1 + int(self.u("codn", awb) * 3))
            if paid:
                by_courier.setdefault(s["courier"], []).append({"awb": awb, "amount": paid})
            if paid != s["cod_amount"] and self.is_agents("money", awb):
                self.want("ticket", ref=awb, kind="short_cod" if paid else "missing_cod", party=s["courier"],
                          amount=s["cod_amount"] - paid, after=self.day, due=self.day + 4)
        for courier, lines in by_courier.items():
            rid = f"REM-{courier}-{self.day}"
            total = sum(x["amount"] for x in lines)
            self.put("remittances", rid, courier=courier, day=self.day, amount=total, lines=lines)
            self.money("cod_remittance", rid, total)

    def _stock_watch(self) -> None:
        for po, x in self.t["purchase_orders"].items():
            if x["status"] == "open" and x["eta"] <= self.day:
                self.set("purchase_orders", po, status="received")
                self.set("stock", x["sku"], on_hand=self.t["stock"][x["sku"]]["on_hand"] + x["qty"])
        for sku in self.t["stock"]:
            low = self._is_low(sku) and self.is_agents("stock", sku)
            self.low_streak[sku] = self.low_streak.get(sku, 0) + 1 if low else 0
            self.max_low = max(self.max_low, self.low_streak[sku])
