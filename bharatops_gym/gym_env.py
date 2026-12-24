"""Gymnasium wrapper. Observations and actions are ASCII JSON text.

    env = gymnasium.make("bharatops_gym.gym_env:BharatOps-v0", task_id="L2-03")
    obs, info = env.reset(seed=0)            # info["tools"] lists the tools
    obs, reward, done, cut, info = env.step('{"tool": "today", "args": {}}')

The reward is 0 until the run ends, then 1 if every rule passes and 0 otherwise.
"""

from __future__ import annotations

import json
import string
from typing import Any

import gymnasium as gym

from .env import MAX_CALLS, Env
from .tasks import TASKS
from .tools import specs


class BharatOpsEnv(gym.Env[str, str]):
    metadata = {"render_modes": ["ansi"], "render_fps": 1}  # noqa: RUF012

    def __init__(self, task_id: str | None = None, max_calls: int = MAX_CALLS, render_mode: str | None = None) -> None:
        if task_id is not None and task_id not in TASKS:
            raise ValueError(f"unknown task {task_id!r}")
        self.task_id, self.max_calls, self.render_mode = task_id, min(max_calls, MAX_CALLS), render_mode
        self.observation_space = gym.spaces.Text(max_length=10**7, min_length=0, charset=string.printable)
        self.action_space = gym.spaces.Text(max_length=4096, min_length=0, charset=string.printable)
        self._run: Env | None = None
        self._last = ""

    def reset(self, *, seed: int | None = None, options: dict[str, Any] | None = None) -> tuple[str, dict[str, Any]]:
        """`seed` picks the shop. `options={"task_id": ...}` picks the task for this run."""
        super().reset(seed=seed)
        shop = seed if seed is not None else int(self.np_random.integers(2**31))
        task_id = (options or {}).get("task_id") or self.task_id or str(self.np_random.choice(sorted(TASKS)))
        self._run = Env(task_id, shop)
        self._last = json.dumps({"job": self._run.prompt})
        return self._last, {"task_id": task_id, "shop_seed": shop, "tools": specs()}

    def step(self, action: str) -> tuple[str, float, bool, bool, dict[str, Any]]:
        if self._run is None:
            raise gym.error.ResetNeeded("call reset() first")
        try:
            call = json.loads(action)
            name, args = call["tool"], call.get("args", {})
            if not isinstance(name, str) or not isinstance(args, dict):
                raise TypeError
        except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
            name, args = "", {}  # still uses up a call, so that nonsense ends some day
        got = self._run.call(name, **args) if name else self._run.reject('send {"tool": name, "args": {...}}')
        self._last = json.dumps(got)
        done = self._run.finished
        cut = not done and len(self._run.actions) >= self.max_calls
        info: dict[str, Any] = {}
        reward = 0.0
        if done or cut:
            info = self._run.score()
            reward = info["reward"]
        return self._last, reward, done, cut, info

    def render(self) -> str | None:
        return self._last if self.render_mode == "ansi" else None


gym.register(id="BharatOps-v0", entry_point="bharatops_gym.gym_env:BharatOpsEnv", disable_env_checker=False)
