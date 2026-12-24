"""The shop's tools as one shared `verifiers` tool server.

A rollout's whole state is its list of tool calls. The server rebuilds the shop from that
list, so any number of rollouts can share one process without seeing each other. A shop
that was just used is kept under the exact list that produced it, which saves the rebuild.
"""

from __future__ import annotations

import inspect
import json
import typing
from collections import OrderedDict
from collections.abc import Callable
from typing import Any

import verifiers.v1 as vf

from . import tools
from .env import Env


class ShopState(vf.State):
    task_id: str = ""
    seed: int = 0
    actions: list[tuple[str, dict[str, Any]]] = []  # noqa: RUF012 - pydantic copies it
    finished: bool = False


class Shops:
    """Live shops by history. A shop is taken out while in use, so it has one user at a time."""

    def __init__(self, keep: int = 64) -> None:
        self.keep = keep
        self.live: OrderedDict[str, Env] = OrderedDict()

    @staticmethod
    def key(task_id: str, seed: int, actions: list) -> str:
        return json.dumps([task_id, seed, actions], sort_keys=True)

    def call(self, state: ShopState, name: str, args: dict[str, Any]) -> Any:
        history = [(n, a) for n, a in state.actions]
        env = self.live.pop(self.key(state.task_id, state.seed, history), None)
        if env is None:
            env = Env(state.task_id, state.seed)
            for n, a in history:
                env.call(n, **a)
        got = env.call(name, **args)
        state.actions = list(env.actions)
        state.finished = env.finished
        self.live[self.key(state.task_id, state.seed, state.actions)] = env
        while len(self.live) > self.keep:
            self.live.popitem(last=False)
        return got


class ShopToolset(vf.Toolset[vf.SharedToolsetConfig, ShopState]):
    TOOL_PREFIX = "shop"

    async def setup(self) -> None:
        self.shops = Shops()

    def bound(self, name: str) -> Callable[..., str]:
        """One tool with the simulator's own signature, minus the world argument."""
        def fn(**args: Any) -> str:
            return json.dumps(self.shops.call(self.state, name, args))
        source = tools.TOOLS[name]
        hints = typing.get_type_hints(source)
        params = [p.replace(annotation=hints[p.name], kind=p.KEYWORD_ONLY) for p in list(inspect.signature(source).parameters.values())[1:]]
        fn.__name__ = fn.__qualname__ = name
        fn.__signature__ = inspect.Signature(params, return_annotation=str)  # type: ignore[attr-defined]
        return fn

    def register(self, mcp: Any) -> None:
        for name in tools.TOOLS:
            mcp.add_tool(self._with_state(self.bound(name)), name=name, description=tools.spec(name)["description"])


if __name__ == "__main__":
    ShopToolset.run()
