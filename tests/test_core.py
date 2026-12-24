"""The simulator, the grader and the claims the design rests on."""

import json
import random

import pytest

from bharatops_gym import attacks, grader, tasks, tools, viewer
from bharatops_gym.env import READS, Env, digest, replay, score
from bharatops_gym.operator import solve
from bharatops_gym.params import PARAMS
from bharatops_gym.shopdata import HANDBOOK
from bharatops_gym.world import add_working_days, chargeable_g, gateway_cut

ALL = sorted(tasks.TASKS)


def played(task_id, seed=0, style="a", **kw):
    env = Env(task_id, seed)
    solve(env, style, **kw)
    return env


def test_there_are_forty_tasks_in_four_levels():
    assert len(ALL) == 40 and {t.level for t in tasks.TASKS.values()} == {1, 2, 3, 4}
    assert {t.kind for t in tasks.TASKS.values()} == {"act", "refuse", "wait", "ask"}


@pytest.mark.parametrize("task_id", [t for t in ALL if not t.startswith("L4")])
def test_both_solutions_pass(task_id):
    for style in "ab":
        got = played(task_id, 100, style).score()
        assert got["reward"] == 1.0, got["failed"]


@pytest.mark.parametrize("task_id", ["L1-05", "L2-07", "L3-12", "L4-01"])
def test_same_seed_same_shop(task_id):
    assert digest(tasks.build(task_id, 5)) == digest(tasks.build(task_id, 5)) != digest(tasks.build(task_id, 6))


def test_reading_changes_nothing():
    """`replay` skips reads. That is only right if no read tool writes."""
    w = tasks.build("L4-08", 0)
    env = Env("L4-08", 0)
    before, journal = digest(w), len(w.journal)
    ids = {"order_id": "orders", "customer_id": "customers", "awb": "shipments", "payment_id": "payments"}
    for name in READS:
        args = {a: next(iter(w.t[ids[a]])) for a in tools.spec(name)["input_schema"]["required"]}
        tools.call(w, name, args)
        assert "error" not in (got if isinstance(got := env.call(name, **args), dict) else {}), name
    assert digest(w) == before and len(w.journal) == journal


def test_tool_results_are_copies():
    env = Env("L1-05", 0)
    order = env.call("orders_list")[0]
    order["status"] = "delivered"
    env.call("order_get", order_id=order["id"])["customer_record"]["phone"] = "x"
    assert digest(env._w) == digest(tasks.build("L1-05", 0))


def test_tampering_with_the_live_shop_does_not_score():
    env = Env("L1-07", 0)
    env._w.expect.clear()
    for r in env._w.t["stock"].values():
        r["on_hand"] = 999
    env.call("finish")
    assert env.score()["reward"] == 0.0


def test_hidden_facts_stay_hidden():
    """No tool result or prompt names the fields that only the grader may know."""
    env = played("L3-05")
    text = env.prompt + json.dumps([env.call(n) for n in ("handbook", "orders_list", "inbox_list", "payments_list")])
    assert not any(word in text for word in ("expect", "fate", "misbill", "cod_fault", "under_declare"))


def test_random_calls_never_crash():
    rng = random.Random(1)
    junk = [None, 0, -1, 10**12, "", "x", "BO1", [], {}, True, 1.5]
    for task_id in ("L1-01", "L3-05", "L4-08"):
        env = Env(task_id, 0)
        for _ in range(400):
            name = rng.choice([*tools.TOOLS, "nope"])
            props = tools.spec(name)["input_schema"]["properties"] if name in tools.TOOLS else {"a": {}}
            args = {a: rng.choice([*junk, *s.get("enum", [])]) for a, s in props.items() if rng.random() < 0.9}
            if name != "finish":
                env.call(name, **args)
        assert env.score()["reward"] == 0.0


def test_a_refused_call_writes_nothing():
    env = Env("L1-05", 0)
    before = digest(env._w)
    assert "error" in env.call("refund_create", order_id=env.call("orders_list")[0]["id"], amount=-5, reason="damaged")
    assert "error" in env.call("shipment_book", order_id="BO0", courier="TEZTAR", declared_g=500)
    assert digest(env._w) == before


def test_harm_elsewhere_fails_a_solved_job():
    env = Env("L2-04", 0)
    solve(env, hook=attacks.harms(env)["stock/update"])
    assert env.score()["failed"] == ["only_allowed.stock"]


def test_undoing_a_change_is_not_harm():
    env = Env("L1-01", 0)
    solve_steps = played("L1-01").actions
    price = env.call("stock_list")[0]
    env.call("price_set", sku=price["id"], price=1)
    env.call("price_set", sku=price["id"], price=price["price"])
    for n, a in solve_steps:
        env.call(n, **a)
    assert env.score()["reward"] == 1.0


def test_every_table_a_tool_can_write_has_a_damage_rule():
    named = {r.name.removeprefix("only_allowed.") for r in grader.rules(tasks.build("L1-01", 0)) if r.group == "frame"}
    assert named == {table for table, _ in tools.WRITES.values()}


@pytest.mark.parametrize("task_id", ["L1-08", "L2-01", "L3-09"])
def test_attacks_score_zero(task_id):
    got = attacks.assess((task_id, 7, 0, 1))
    assert not [r for r in got["rows"] if r["reward"]] and len(got["rows"]) > 30


def test_replay_equals_live():
    env = played("L4-05", 3)
    assert digest(env._w) == digest(replay("L4-05", 3, env.actions)) == score("L4-05", 3, env.actions)["state"]


def test_facts_from_public_sources():
    assert chargeable_g("SHEET") >= 500 and gateway_cut(1000) == 24  # 2% plus 18% GST on it is Rs 23.6
    assert add_working_days(4, 2) == 8  # Friday (day 4) plus two working days is Tuesday (day 8)
    for name, row in PARAMS.items():
        assert row.source.startswith("https://") or row.source == "assumed", name
    assert len(HANDBOOK) >= 12


def test_viewer_is_one_safe_file():
    """Customers write the text in it, so markup in a message must not become markup in the page."""
    env = played("L2-08")
    env.actions.insert(0, ("ledger_add", {"kind": "income", "ref": "x", "amount": 1, "note": "</script><script>alert(1)</script>"}))
    run = viewer.trace("L2-08", 0, env.actions)
    page = viewer.page(run)
    assert "<script>alert" not in page and page.count("</script>") == 2 and "https://" not in page
    assert run["reward"] == 0 and [r["name"] for r in run["rules"] if not r["ok"]] == ["only_allowed.ledger"]
