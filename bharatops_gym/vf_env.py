"""`verifiers` taskset: forty tasks per seed, one shared tool server, one binary reward."""

from __future__ import annotations

from collections.abc import Iterator

import verifiers.v1 as vf

from .env import Env, score
from .operator import solve
from .tasks import TASKS
from .toolserver import ShopState, ShopToolset


class ShopTaskData(vf.TaskData):
    task_id: str
    seed: int
    level: int
    kind: str


class ShopTask(vf.Task[ShopTaskData, ShopState]):
    async def setup(self, trace: vf.Trace, runtime: vf.Runtime) -> None:
        trace.state = ShopState(task_id=self.data.task_id, seed=self.data.seed)

    @vf.stop
    async def finished(self, trace: vf.Trace) -> bool:
        return trace.state.finished

    @vf.reward
    async def solved(self, trace: vf.Trace) -> float:
        """Rebuild the shop from the recorded calls and grade the rebuilt copy."""
        return score(self.data.task_id, self.data.seed, trace.state.actions)["reward"]

    @vf.metric
    async def tool_calls(self, trace: vf.Trace) -> float:
        return float(len(trace.state.actions))

    def passed(self, trace: vf.Trace) -> bool:
        got = trace.rewards.get("solved")
        return got is not None and got.score == 1.0

    async def validate(self, runtime: vf.Runtime) -> bool:
        """The gold check: both scripted solutions must score 1."""
        for style in "ab":
            env = Env(self.data.task_id, self.data.seed)
            solve(env, style)
            if env.score()["reward"] != 1.0:
                return False
        return True


class ShopConfig(vf.TasksetConfig):
    tools: vf.SharedToolsetConfig = vf.SharedToolsetConfig()
    seeds: int = 1
    """Shops per task."""
    first_seed: int = 0
    levels: tuple[int, ...] = (1, 2, 3, 4)


class BharatOpsTaskset(vf.Taskset[ShopTask, ShopConfig]):
    @classmethod
    def toolsets(cls, config: ShopConfig) -> list[vf.Toolset]:
        return [ShopToolset(config.tools)]

    def load(self) -> Iterator[ShopTask]:
        for seed in range(self.config.first_seed, self.config.first_seed + self.config.seeds):
            for t in TASKS.values():
                if t.level in self.config.levels:
                    yield ShopTask(
                        ShopTaskData(prompt=Env(t.id, seed).prompt, name=f"{t.id}/{seed}", description=t.title,
                                     task_id=t.id, seed=seed, level=t.level, kind=t.kind),
                        self.config.task)
