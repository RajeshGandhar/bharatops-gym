"""BharatOps Gym: forty shop-keeping tasks with graders that were attacked on purpose.

The simulator, the tasks and the graders use only the standard library. The two wrappers
load their libraries when first used.
"""

from importlib import import_module

__version__ = "0.1.0"
__all__ = ["BharatOpsTaskset"]  # `verifiers` looks here for the taskset

_LAZY = {"BharatOpsTaskset": "vf_env", "BharatOpsEnv": "gym_env", "Env": "env"}


def __getattr__(name: str):
    if name in _LAZY:
        return getattr(import_module(f".{_LAZY[name]}", __name__), name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
