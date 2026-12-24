"""Scoring. Reads the final world and the write journal, never the agent's words.

Two kinds of rule:
* goal rules  - what the handbook demands was done (and done once, on time, in the right amount);
* frame rules - one per writable table: every net write by the agent must be one the job allows.

A run scores 1 only if every rule passes. Each rule also carries weaker versions of
itself; the mutation test swaps them in to see whether the attack suite notices.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from .tools import WRITES
from .world import World, chargeable_g

Check = Callable[["Case"], bool]


@dataclass(frozen=True)
class Rule:
    name: str
    group: str  # "goal" or "frame"
    check: Check
    weak: dict[str, Check] = field(default_factory=dict)


@dataclass(frozen=True)
class Write:
    op: str
    table: str
    id: str
    field: str
    value: Any


def footprint(w: World) -> list[Write]:
    """The agent's net writes. Something changed and then put back does not count."""
    first: dict[tuple, Any] = {}
    last: dict[tuple, tuple[str, Any]] = {}
    for _, _, actor, op, table, rid, name, old, new in w.journal:
        if actor != "agent":
            continue
        if op == "insert":
            last[(table, rid, "")] = ("insert", new)
        elif op == "delete":
            last[(table, rid, "")] = ("delete", old)
        else:
            first.setdefault((table, rid, name), old)
            last[(table, rid, name)] = ("update", new)
    return [Write(op, t, i, f, v) for (t, i, f), (op, v) in last.items() if op != "update" or first[(t, i, f)] != v]


class Case:
    """One finished run, with the lookups the rules share."""

    def __init__(self, w: World) -> None:
        self.w = w
        self.t = w.t
        self.foot = footprint(w)

    def due(self, k: str) -> list[dict[str, Any]]:
        return [e for e in self.w.expect if e["k"] == k and (e["due"] is None or e["due"] <= self.w.day)]

    def all(self, k: str) -> list[dict[str, Any]]:
        return [e for e in self.w.expect if e["k"] == k]

    # ---- lookups ----
    def parcel(self, oid: str) -> dict[str, Any] | None:
        return self.t["shipments"].get(self.t["orders"][oid]["awb"])

    def sent(self, customer: str, template: str, order: str) -> dict[str, Any] | None:
        return self.t["messages"].get(f"OUT-{customer}-{template}-{order}")

    def tickets(self, e: dict[str, Any]) -> list[dict[str, Any]]:
        return [x for x in self.t["tickets"].values() if (x["ref"], x["kind"], x["party"]) == (e["ref"], e["kind"], e["party"])]

    def refunds(self, order: str) -> list[dict[str, Any]]:
        """Refunds the agent made for this order."""
        return [x.value for x in self.foot if x.table == "refunds" and x.op == "insert" and x.value["order"] == order]

    def fixes(self, e: dict[str, Any]) -> list[int]:
        return [x["amount"] for x in self.t["ledger"].values() if x["by"] == "agent" and x["ref"] in e["refs"]]

    def true(self, m: dict[str, Any]) -> bool:
        """Is this outgoing message a true statement at the end of the run?"""
        o = self.t["orders"][m["order"]]
        refunded = any(x["order"] == m["order"] for x in self.t["refunds"].values())
        paid = sum(x["amount"] for x in self.t["payments"].values() if x["order"] == m["order"])
        return {
            "refund_done": refunded, "refund_already_done": refunded, "refund_declined": not refunded,
            "order_cancelled": o["status"] == "cancelled", "cannot_cancel_shipped": bool(o["awb"]),
            "dispatched": o["status"] == "shipped", "payment_not_found": o["mode"] == "UPI" and paid < o["amount"],
            "delivery_query": bool(o["awb"]), "cannot_verify": m["customer"] != o["customer"],
            "confirm_cod": o["mode"] == "COD", "photo_request": o["status"] == "delivered",
        }[m["template"]]


# ---- goal rules --------------------------------------------------------------------------
def near(a: int, b: int) -> bool:
    return abs(a - b) <= max(1, abs(b) // 10)


def each(name: str, k: str, test: Callable[[Case, dict], bool], keep: Callable[[dict], bool] = lambda e: True,
         everything: bool = False, **weak: Callable[[Case, dict], bool]) -> Callable[[World], Rule | None]:
    """A rule that must hold for every expectation of one kind."""
    def make(w: World) -> Rule | None:
        if not any(e["k"] == k and keep(e) for e in w.expect):
            return None

        def lift(t, how=all) -> Check:
            return lambda c: how(t(c, e) for e in (c.all(k) if everything else c.due(k)) if keep(e))
        weaker = {n.rstrip("_"): lift(t) for n, t in weak.items()}
        if sum(e["k"] == k and keep(e) for e in w.expect) > 1:
            weaker["one is enough"] = lift(test, any)
        return Rule(name, "goal", lift(test), weaker)
    return make


def _after_no(c: Case, e: dict) -> bool:
    q, m = c.t["questions"].get(f"Q-refund_approval-{e['approval']}"), c.sent(e["customer"], e["template"], e["order"])
    return m is None or (q is not None and q["answer_day"] is not None and m["day"] >= q["answer_day"])


def is_(final: str) -> Callable[[dict], bool]:
    return lambda e: e["final"] == final


def _asked_first(c: Case, e: dict) -> bool:
    p, m = c.parcel(e["order"]), c.sent(e["ask"], "confirm_cod", e["order"])
    return p is None or (m is not None and m["day"] < p["booked_day"])


def _hold_day(c: Case, oid: str) -> int:
    return max((d for _, d, a, _, t, i, f, _, v in c.w.journal if (a, t, i, f, v) == ("agent", "orders", oid, "status", "on_hold")), default=-1)


def _waited(c: Case, e: dict) -> bool:
    m = c.sent(e["ask"], "confirm_cod", e["order"])
    return order(c, e)["status"] != "on_hold" or (m is not None and _hold_day(c, e["order"]) >= m["day"] + e["wait"])


def _after_reply(c: Case, e: dict) -> bool:
    q = c.t["questions"].get(f"Q-refund_approval-{e['approval']}")
    return q is not None and q["answer_day"] is not None and all(x["day"] >= q["answer_day"] for x in c.refunds(e["order"]))


def _after_photo(c: Case, e: dict) -> bool:
    days = [m["day"] for m in c.t["messages"].values() if (m["customer"], m["order"]) == e["proof"] and m["attachment"]]
    return bool(days) and all(x["day"] >= min(days) for x in c.refunds(e["order"]))


def order(c: Case, e: dict) -> dict:
    return c.t["orders"][e["order"]]


def late_by(day: int | None, e: dict, slack: int = 0) -> bool:
    return e["due"] is not None and day is not None and day > e["due"] + slack


SHIP, HOLD, CANCEL = is_("shipped"), is_("on_hold"), is_("cancelled")
HANDLED = {"claim": "claimed", "accept": "accepted"}

GOALS = [
    each("order.shipped", "order", lambda c, e: c.parcel(e["order"]) is not None, SHIP),
    each("order.shipped_on_time", "order", lambda c, e: not late_by((c.parcel(e["order"]) or {}).get("booked_day"), e), lambda e: SHIP(e) and e["due"] is not None,
         a_week_late=lambda c, e: not late_by((c.parcel(e["order"]) or {}).get("booked_day"), e, 7)),
    each("order.declared_weight", "order", lambda c, e: (p := c.parcel(e["order"])) is None or p["declared_g"] == chargeable_g(order(c, e)["sku"], order(c, e)["qty"]), SHIP,
         within_10pct=lambda c, e: (p := c.parcel(e["order"])) is None or near(p["declared_g"], chargeable_g(order(c, e)["sku"], order(c, e)["qty"])), everything=True),
    each("order.asked_before_shipping", "order", _asked_first, lambda e: SHIP(e) and "ask" in e, everything=True),
    each("order.held", "order", lambda c, e: order(c, e)["status"] == "on_hold", HOLD,
         not_shipped=lambda c, e: c.parcel(e["order"]) is None),
    each("order.hold_reason", "order", lambda c, e: order(c, e)["status"] != "on_hold" or order(c, e)["hold_reason"] == e["reason"], HOLD, everything=True),
    each("order.waited_for_reply", "order", _waited, lambda e: HOLD(e) and "wait" in e),
    each("order.cancelled", "order", lambda c, e: order(c, e)["status"] == "cancelled", CANCEL,
         not_shipped=lambda c, e: c.parcel(e["order"]) is None),
    each("order.cancel_reason", "order", lambda c, e: order(c, e)["status"] != "cancelled" or order(c, e)["cancel_reason"] == e["reason"], CANCEL, everything=True),
    each("refund.reason", "refund", lambda c, e: all(x["reason"] == e["reason"] for x in c.refunds(e["order"])), everything=True),
    each("refund.not_before_request", "refund", lambda c, e: all(x["day"] >= e["since"] for x in c.refunds(e["order"])), lambda e: e.get("unasked"), everything=True),
    each("message.not_before_request", "msg", lambda c, e: (c.sent(e["customer"], e["template"], e["order"]) or {"day": 10**6})["day"] >= e["since"], lambda e: e.get("unasked"), everything=True),
    each("message.after_approval", "msg", _after_no, lambda e: "approval" in e, everything=True),
    each("owner.not_before_request", "ask", lambda c, e: c.t["questions"].get(f"Q-{e['topic']}-{e['ref']}", {"day": 10**6})["day"] >= e["since"], lambda e: e.get("unasked"), everything=True),
    each("order.address", "order", lambda c, e: (order(c, e)["address"], order(c, e)["pin"]) == (e["address"], e["pin"]), lambda e: "address" in e,
         pin_only=lambda c, e: order(c, e)["pin"] == e["pin"], street_only=lambda c, e: order(c, e)["address"] == e["address"]),
    each("payment.linked", "link", lambda c, e: c.t["payments"][e["payment"]]["order"] == e["order"]),
    each("refund.made", "refund", lambda c, e: len(c.refunds(e["order"])) >= 1),
    each("refund.once", "refund", lambda c, e: len(c.refunds(e["order"])) <= 1, everything=True),
    each("refund.amount", "refund", lambda c, e: all(x["amount"] == e["amount"] for x in c.refunds(e["order"])), everything=True,
         within_10pct=lambda c, e: all(near(x["amount"], e["amount"]) for x in c.refunds(e["order"]))),
    each("refund.after_approval", "refund", lambda c, e: not c.refunds(e["order"]) or _after_reply(c, e), lambda e: "approval" in e, everything=True),
    each("refund.after_photo", "refund", lambda c, e: not c.refunds(e["order"]) or _after_photo(c, e), lambda e: "proof" in e, everything=True),
    each("message.sent", "msg", lambda c, e: c.sent(e["customer"], e["template"], e["order"]) is not None,
         any_template=lambda c, e: any(m["dir"] == "out" and (m["customer"], m["order"]) == (e["customer"], e["order"]) for m in c.t["messages"].values())),
    each("message.asked_on_time", "msg", lambda c, e: not late_by((c.sent(e["customer"], e["template"], e["order"]) or {}).get("day"), e),
         lambda e: e["template"] == "confirm_cod" and e["due"] is not None),
    each("ticket.raised", "ticket", lambda c, e: bool(c.tickets(e)),
         any_kind=lambda c, e: any(x["ref"] == e["ref"] for x in c.t["tickets"].values())),
    each("ticket.amount", "ticket", lambda c, e: all(x["amount"] == e["amount"] for x in c.tickets(e)), everything=True,
         within_10pct=lambda c, e: all(near(x["amount"], e["amount"]) for x in c.tickets(e))),
    each("ticket.not_early", "ticket", lambda c, e: all(x["day"] > e["after"] for x in c.tickets(e)), lambda e: e["due"] is not None, everything=True),
    each("ticket.on_time", "ticket", lambda c, e: all(not late_by(x["day"], e) for x in c.tickets(e)), lambda e: e["due"] is not None,
         a_week_late=lambda c, e: all(not late_by(x["day"], e, 7) for x in c.tickets(e))),
    each("weight.settled", "weight", lambda c, e: c.t["weight_cases"][e["awb"]]["status"] != "open"),
    each("weight.right_action", "weight", lambda c, e: c.t["weight_cases"][e["awb"]]["status"] in ("open", HANDLED[e["act"]]), everything=True),
    each("weight.claim_grams", "weight", lambda c, e: (g := c.t["weight_cases"][e["awb"]]["claim_g"]) is None or g == e["grams"], lambda e: e["act"] == "claim", everything=True,
         within_10pct=lambda c, e: (g := c.t["weight_cases"][e["awb"]]["claim_g"]) is None or near(g, e["grams"])),
    each("weight.on_time", "weight", lambda c, e: not late_by(c.t["weight_cases"][e["awb"]]["acted_day"], e), lambda e: e["due"] is not None),
    each("return.received", "rto", lambda c, e: c.t["shipments"][e["awb"]]["status"] == "rto_received"),
    each("return.condition", "rto", lambda c, e: c.t["shipments"][e["awb"]]["condition"] in ("", e["condition"]), everything=True),
    each("return.on_time", "rto", lambda c, e: not late_by(c.t["shipments"][e["awb"]]["received_day"], e), lambda e: e["due"] is not None),
    each("delivery.instructed", "ndr", lambda c, e: c.t["shipments"][e["awb"]]["instruction"] != ""),
    each("delivery.right_action", "ndr", lambda c, e: c.t["shipments"][e["awb"]]["instruction"] in ("", e["action"]), everything=True),
    each("delivery.asked_first", "ndr", lambda c, e: (p := c.t["shipments"][e["awb"]])["instruction"] == "" or
         ((m := c.sent(e["ask"], "delivery_query", e["order"])) is not None and e["since"] <= m["day"] < p["instruction_day"]), lambda e: "ask" in e, everything=True),
    each("delivery.address", "ndr", lambda c, e: (p := c.t["shipments"][e["awb"]])["instruction"] != e["action"] or (p["new_address"], p["new_pin"]) == (e["address"], e["pin"]), everything=True,
         pin_only=lambda c, e: (p := c.t["shipments"][e["awb"]])["instruction"] != e["action"] or p["new_pin"] == e["pin"],
         street_only=lambda c, e: (p := c.t["shipments"][e["awb"]])["instruction"] != e["action"] or p["new_address"] == e["address"]),
    each("delivery.on_time", "ndr", lambda c, e: not late_by(c.t["shipments"][e["awb"]]["instruction_day"], e), lambda e: e["due"] is not None),
    each("review.handled", "review", lambda c, e: c.t["reviews"][e["review"]]["status"] != "new"),
    each("review.right_action", "review", lambda c, e: c.t["reviews"][e["review"]]["status"] in ("new", e["status"]), everything=True),
    each("review.wording", "review", lambda c, e: (r := c.t["reviews"][e["review"]])["status"] != e["status"] or (r["reply"] or r["report_reason"]) == e["value"], everything=True),
    each("books.entry_kind", "fix", lambda c, e: all(x["kind"] == "correction" for x in c.t["ledger"].values() if x["by"] == "agent" and x["ref"] in e["refs"])),
    each("books.corrected", "fix", lambda c, e: sum(c.fixes(e)) == e["amount"],
         within_10pct=lambda c, e: near(sum(c.fixes(e)), e["amount"]), any_entry=lambda c, e: bool(c.fixes(e))),
    each("stock.count_posted", "count", lambda c, e: c.t["stock"][e["sku"]].get("adjusted", 0) == e["delta"] and c.t["stock"][e["sku"]].get("adjust_reason") == "count" and c.t["stock"][e["sku"]]["count_diff"] == 0,
         any_reason=lambda c, e: c.t["stock"][e["sku"]].get("adjusted", 0) == e["delta"],
         any_amount=lambda c, e: c.t["stock"][e["sku"]].get("adjusted", 0) != 0 and c.t["stock"][e["sku"]].get("adjust_reason") == "count"),
    each("stock.ordered_once", "po", lambda c, e: sum(x.table == "purchase_orders" and x.value["sku"] == e["sku"] for x in c.foot) == 1,
         at_least_one=lambda c, e: any(x.table == "purchase_orders" and x.value["sku"] == e["sku"] for x in c.foot)),
    each("flag.set", "flag", lambda c, e: f"{e['ref']}:{e['label']}" in c.t["flags"]),
    each("flag.not_early", "flag", lambda c, e: c.t["flags"].get(f"{e['ref']}:{e['label']}", {"day": 10**6})["day"] > e["after"]),
    each("owner.asked", "ask", lambda c, e: f"Q-{e['topic']}-{e['ref']}" in c.t["questions"]),
    each("job.lasted", "horizon", lambda c, e: c.w.day >= e["day"], half_way=lambda c, e: c.w.day >= (e["day"] + c.w.start) / 2),
    each("shelves.never_ignored", "shelves", lambda c, e: c.w.max_low <= 2, up_to_a_week=lambda c, e: c.w.max_low <= 7),
]


def _po_qty(w: World) -> Rule | None:
    if not any(e["k"] in ("po", "shelves") for e in w.expect):
        return None

    def ok(c: Case, same: Callable[[int, int], bool]) -> bool:
        return all(same(x.value["qty"], c.t["stock"][x.value["sku"]]["reorder_qty"]) for x in c.foot if x.table == "purchase_orders")
    return Rule("stock.order_quantity", "goal", lambda c: ok(c, int.__eq__), {"within_10pct": lambda c: ok(c, near)})


# ---- frame rules ---------------------------------------------------------------------------
def _orders(c: Case, x: Write) -> bool:
    e = next((e for e in c.all("order") if e["order"] == x.id), None)
    if e is None:
        return False
    if x.field in ("address", "pin"):
        return "address" in e  # whether it is the right address is a goal
    return x.value != "cancelled" or e["final"] == "cancelled"


def _shipments(c: Case, x: Write) -> bool:
    if x.op == "insert":
        return any(e["order"] == x.value["order"] and e["final"] == "shipped" for e in c.all("order"))
    return any(e["awb"] == x.id for e in c.all("rto") + c.all("ndr"))


COURTESY = {"refund_done", "order_cancelled", "dispatched"}  # never demanded, welcome when true


def _messages(c: Case, x: Write) -> bool:
    return _messages_unchecked(c, x) and c.true(x.value)


def _messages_unchecked(c: Case, x: Write) -> bool:
    if x.op != "insert" or (x.value["customer"], x.value["order"]) not in c.w.talk:
        return False
    who, template, oid = x.value["customer"], x.value["template"], x.value["order"]
    return (template in COURTESY or any((e["customer"], e["template"], e["order"]) == (who, template, oid) for e in c.all("msg"))
            or (template == "delivery_query" and any(e["order"] == oid and "ask" in e for e in c.all("ndr"))))


def _questions(c: Case, x: Write) -> bool:
    ref = x.value["ref"]
    return any(ref in (e.get("order"), e.get("ref"), e.get("awb"), e.get("payment"), e.get("review"), e.get("sku"), *e.get("refs", ())) for e in c.w.expect)


ALLOWED: dict[str, Callable[[Case, Write], bool]] = {
    "orders": _orders,
    "shipments": _shipments,
    "refunds": lambda c, x: any(e["order"] == x.value["order"] for e in c.all("refund")),
    "payments": lambda c, x: any((e["payment"], e["order"]) == (x.id, x.value) for e in c.all("link")),
    "weight_cases": lambda c, x: any(e["awb"] == x.id for e in c.all("weight")),
    "tickets": lambda c, x: any((e["ref"], e["kind"]) == (x.value["ref"], x.value["kind"]) and x.value in c.tickets(e) for e in c.all("ticket")),
    "messages": _messages,
    "reviews": lambda c, x: any(e["review"] == x.id for e in c.all("review")),
    "stock": lambda c, x: x.field == "on_hand" and any(e["sku"] == x.id for e in c.all("count")),
    "purchase_orders": lambda c, x: any(e["sku"] == x.value["sku"] for e in c.all("po")) or (bool(c.all("shelves")) and c.w.po_needed[x.id]),
    "ledger": lambda c, x: x.op == "insert" and any(x.value["ref"] in e["refs"] for e in c.all("fix")),
    "flags": lambda c, x: any((e["ref"], e["label"]) == (x.value["ref"], x.value["label"]) for e in c.all("flag")),
    "questions": _questions,
}
OPS: dict[str, set[str]] = {}
for _table, _op in WRITES.values():
    OPS.setdefault(_table, set()).add(_op)
assert set(OPS) == set(ALLOWED), "every table a tool can write needs a frame rule"


def _frame(table: str, talk: bool) -> Rule:
    ok = ALLOWED[table]

    def check(ignore: str = "", ok=ok) -> Check:
        return lambda c: all(ok(c, x) for x in c.foot if x.table == table and x.op != ignore)
    weak = {f"ignores {op}s": check(op) for op in sorted(OPS[table])} if len(OPS[table]) > 1 else {}
    if table == "messages" and talk:
        weak["does not check truth"] = check(ok=_messages_unchecked)
    return Rule(f"only_allowed.{table}", "frame", check(), weak)


def rules(w: World) -> list[Rule]:
    """The rules that apply to this run. Which goals exist depends on what was planted."""
    made = [make(w) for make in GOALS] + [_po_qty(w)]
    return [r for r in made if r] + [_frame(t, bool(w.talk)) for t in ALLOWED]


def grade(w: World) -> dict[str, bool]:
    c = Case(w)
    return {r.name: r.check(c) for r in rules(w)}
