"""Optional: let a Claude model play the tasks, with a hard cap on what it may spend.

Runs only if ANTHROPIC_API_KEY is set. Before every request the worst possible cost is
added up; a request that could cross the cap is not sent. Prices are for the model below,
from https://platform.claude.com/docs/en/about-claude/pricing (read December 2026).
"""

from __future__ import annotations

import json
import os
import time
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from .env import Env
from .tools import specs

MODEL = "claude-haiku-5-5"  # the cheapest current model, so that the cap covers most tasks
PRICE = {"in": 0.10, "out": 0.50}  # US dollars per million tokens, prompts up to PRICE_LIMIT tokens
PRICE_LONG = {"in": 0.50, "out": 2.50}
PRICE_LIMIT = 100_000
CAP_USD = 5.0
MAX_TOKENS = 4096


class BudgetSpent(Exception):
    pass


class Budget:
    """Money spent, kept in a file so that a second session continues the count."""

    def __init__(self, path: Path, cap: float = CAP_USD) -> None:
        self.path, self.cap = path, min(cap, CAP_USD)
        self.data = json.loads(path.read_text("utf8")) if path.exists() else {"requests": 0, "input_tokens": 0, "output_tokens": 0, "spent_usd": 0.0}
        self.data["cap_usd"] = self.cap

    @staticmethod
    def cost(tokens_in: int, tokens_out: int) -> float:
        price = PRICE if tokens_in <= PRICE_LIMIT else PRICE_LONG
        return (tokens_in * price["in"] + tokens_out * price["out"]) / 1e6

    def check(self, request: dict[str, Any]) -> None:
        # A token is at least one byte of the request. The API adds a short hidden prompt for tools; 2000 covers it.
        most = self.cost(2000 + len(json.dumps(request, default=str).encode()), request["max_tokens"])
        if self.data["spent_usd"] + most > self.cap:
            raise BudgetSpent(f"spent ${self.data['spent_usd']:.4f}; the next request could cost ${most:.4f}")

    def add(self, usage: Any) -> None:
        tokens_in = sum(getattr(usage, k, 0) or 0 for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
        self.data["requests"] += 1
        self.data["input_tokens"] += tokens_in
        self.data["output_tokens"] += usage.output_tokens
        self.data["spent_usd"] = round(self.data["spent_usd"] + self.cost(tokens_in, usage.output_tokens), 6)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.data, indent=1), "utf8")


def plain(block: Any) -> Any:
    return block.model_dump(exclude_none=True) if hasattr(block, "model_dump") else block


def play(client: Any, budget: Budget, task_id: str, seed: int, model: str = MODEL, max_requests: int = 150) -> dict[str, Any]:
    """One task. The run is scored whatever stopped it; `stopped` says what did."""
    env = Env(task_id, seed)
    messages: list[dict[str, Any]] = [{"role": "user", "content": env.prompt}]
    stopped = "too many requests"
    for _ in range(max_requests):
        request = {"model": model, "max_tokens": MAX_TOKENS, "tools": specs(), "messages": messages}
        budget.check({**request, "messages": [{**m, "content": m["content"] if isinstance(m["content"], str) else [plain(b) for b in m["content"]]} for m in messages]})
        reply = client.messages.create(**request)
        budget.add(reply.usage)
        messages.append({"role": "assistant", "content": reply.content})
        if reply.stop_reason != "tool_use":
            stopped = reply.stop_reason
            break
        results = []
        for block in reply.content:
            if block.type == "tool_use":
                got = env.call(block.name, **block.input) if isinstance(block.input, dict) else env.reject("arguments must be an object")
                results.append({"type": "tool_result", "tool_use_id": block.id, "content": json.dumps(got),
                                "is_error": isinstance(got, dict) and "error" in got})
        if env.done:
            stopped = "finished"
            break
        messages.append({"role": "user", "content": results})
    return {"task": task_id, "seed": seed, "model": model, "stopped": stopped, "calls": len(env.actions),
            **{k: v for k, v in env.score().items() if k in ("reward", "failed", "days")}, "actions": env.actions}


def evaluate(out: Path, pairs: Iterable[tuple[str, int]], client: Any = None, cap: float = CAP_USD, model: str = MODEL) -> dict[str, Any]:
    """Play each (task, seed) until the money runs out. Without a key, record "not run"."""
    path = out / "model_eval.json"
    out.mkdir(parents=True, exist_ok=True)
    if client is None and not os.environ.get("ANTHROPIC_API_KEY"):
        result = {"status": "not run", "why": "ANTHROPIC_API_KEY is not set", "model": model, "runs": []}
        path.write_text(json.dumps(result, indent=1), "utf8")
        return result
    if client is None:
        import anthropic
        client = anthropic.Anthropic()
    budget, runs, status = Budget(out / "spend.json", cap), [], "complete"
    for task_id, seed in pairs:
        try:
            runs.append(play(client, budget, task_id, seed, model))
        except BudgetSpent as e:
            status = f"stopped at the spending cap: {e}"  # the task in progress is not counted
            break
        result = {"status": "running", "model": model, "when": time.strftime("%Y-%m-%d"), "runs": runs, "spend": budget.data}
        path.write_text(json.dumps(result, indent=1), "utf8")
    result = {"status": status, "model": model, "when": time.strftime("%Y-%m-%d"), "runs": runs, "spend": budget.data}
    path.write_text(json.dumps(result, indent=1), "utf8")
    return result
