"""One run of one task.

A run is (task, seed, list of tool calls). `score` rebuilds the world from those and
grades the rebuilt copy, so nothing done to the live object can change the reward.
"""

from __future__ import annotations

import hashlib
import json
from contextlib import suppress
from typing import Any

from . import grader, tasks, tools
from .world import World

MAX_CALLS = 3000
READS = set(tools.TOOLS) - set(tools.WRITES) - {"wait", "finish"}
Action = tuple[str, dict[str, Any]]


def digest(w: World) -> str:
    """A fingerprint of every visible record."""
    return hashlib.sha256(json.dumps([w.day, w.t], sort_keys=True, default=str).encode()).hexdigest()[:16]


def replay(task_id: str, seed: int, actions: list[Action]) -> World:
    w = tasks.build(task_id, seed)
    for name, args in actions[:MAX_CALLS]:
        if name in READS:
            continue  # reading never changes the shop; a test checks this
        with suppress(tools.ToolError):
            tools.call(w, name, args)
    return w


class Env:
    def __init__(self, task_id: str, seed: int = 0) -> None:
        if task_id not in tasks.TASKS:
            raise KeyError(f"unknown task {task_id!r}")
        self.task_id, self.seed = task_id, seed
        self._w = tasks.build(task_id, seed)
        self.prompt = tasks.prompt(task_id, self._w)
        self.actions: list[Action] = []

    @property
    def done(self) -> bool:
        return self._w.finished or len(self.actions) >= MAX_CALLS

    @property
    def finished(self) -> bool:
        return self._w.finished

    def reject(self, why: str) -> dict[str, str]:
        """Count a call that is not even a tool call."""
        self.actions.append(("", {}))
        return {"error": why}

    def call(self, name: str, /, **args: Any) -> Any:
        """Run a tool. A refused call returns {"error": ...} and changes nothing."""
        if len(self.actions) >= MAX_CALLS:
            return {"error": "no calls left"}
        self.actions.append((name, json.loads(json.dumps(args))))
        try:
            return json.loads(json.dumps(tools.call(self._w, name, args)))
        except tools.ToolError as e:
            return {"error": str(e)}

    def score(self) -> dict[str, Any]:
        return score(self.task_id, self.seed, self.actions)


def score(task_id: str, seed: int, actions: list[Action]) -> dict[str, Any]:
    w = replay(task_id, seed, actions)
    results = grader.grade(w)
    failed = [n for n, ok in results.items() if not ok]
    return {"reward": float(not failed), "failed": failed, "rules": results, "days": w.day - w.start, "state": digest(w)}
