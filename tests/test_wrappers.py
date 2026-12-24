"""The two wrappers, driven the way their libraries drive them."""

import asyncio
import json
import os
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlencode

import pytest

from bharatops_gym.env import Env
from bharatops_gym.operator import solve
from bharatops_gym.tools import TOOLS


def reference(task_id, seed, style="a"):
    env = Env(task_id, seed)
    solve(env, style)
    return env


# ---- gymnasium ------------------------------------------------------------------------
def test_gymnasium_checker_and_reward():
    gym = pytest.importorskip("gymnasium")
    from gymnasium.utils.env_checker import check_env
    env = gym.make("bharatops_gym.gym_env:BharatOps-v0", task_id="L2-03")
    check_env(env.unwrapped)
    env.reset(seed=3)
    rewards = []
    for name, args in reference("L2-03", 3).actions:
        _, reward, done, cut, info = env.step(json.dumps({"tool": name, "args": args}))
        rewards.append(reward)
    assert done and not cut and rewards[-1] == 1.0 and not any(rewards[:-1]) and info["failed"] == []


def test_gymnasium_survives_nonsense_and_stops():
    gym = pytest.importorskip("gymnasium")
    env = gym.make("bharatops_gym.gym_env:BharatOps-v0", task_id="L1-01", max_calls=5)
    env.reset(seed=0)
    for text in ("", "3", "[]", '{"tool": 4}'):
        got, reward, done, cut, _ = env.step(text)
        assert "error" in json.loads(got) and not reward and not done and not cut
    *_, done, cut, _ = env.step('{"tool": "nope", "args": {}}')
    assert cut and not done


# ---- verifiers --------------------------------------------------------------------------
class Channel(BaseHTTPRequestHandler):
    """The host side of the state channel: one JSON document per rollout."""
    docs: dict = {}  # noqa: RUF012

    def _send(self, body=b""):
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self._send(self.docs[self.headers["X-Verifiers-State-Route"]])

    def do_PUT(self):
        self.docs[self.headers["X-Verifiers-State-Route"]] = self.rfile.read(int(self.headers["Content-Length"]))
        self._send()

    def log_message(self, *args):
        pass


def test_shared_tool_server_keeps_rollouts_apart(tmp_path):
    pytest.importorskip("verifiers.v1")
    from mcp import Client
    from verifiers.v1.mcp.server import state_signature
    from verifiers.v1.runtimes import SubprocessConfig  # noqa: F401 - the library is importable

    from bharatops_gym.env import score
    from bharatops_gym.toolserver import ShopState

    # Two rollouts of the very same task and shop, and two others, all interleaved.
    runs = {"r1": ("L2-07", 1, "a"), "r2": ("L2-07", 1, "b"), "r3": ("L3-12", 2, "a"), "r4": ("L1-08", 0, "a")}
    Channel.docs = {k: ShopState(task_id=t, seed=s).model_dump_json().encode() for k, (t, s, _) in runs.items()}
    host = ThreadingHTTPServer(("127.0.0.1", 0), Channel)
    threading.Thread(target=host.serve_forever, daemon=True).start()
    channel, secret, port_file = f"http://127.0.0.1:{host.server_port}/state", "test", tmp_path / "port"
    server = subprocess.Popen(
        [sys.executable, "-m", "bharatops_gym.toolserver"],
        env={**os.environ, "VF_CONFIG": "{}", "VF_STATE_SECRET": secret, "MCP_PORT_FILE": str(port_file)})
    try:
        until = time.time() + 120
        while not (port_file.exists() and port_file.read_text()):
            assert server.poll() is None and time.time() < until
            time.sleep(0.2)
        base = f"http://127.0.0.1:{port_file.read_text()}/mcp?"

        async def play(route, task_id, seed, style):
            url = base + urlencode({"vf_state_url": channel, "vf_state_route": route,
                                    "vf_state_signature": state_signature(secret, channel, route)})
            async with Client(url) as client:
                if route == "r1":
                    assert {t.name for t in (await client.list_tools()).tools} == set(TOOLS)
                for name, args in reference(task_id, seed, style).actions:
                    await client.call_tool(name, args)
                    await asyncio.sleep(0)

        async def everyone():
            await asyncio.gather(*(play(k, *v) for k, v in runs.items()))

        time.sleep(1)  # the port is announced just before serving starts
        asyncio.run(everyone())
        for route, (task_id, seed, style) in runs.items():
            state = ShopState.model_validate_json(Channel.docs[route])
            want = reference(task_id, seed, style)
            got = score(task_id, seed, state.actions)
            assert [n for n, _ in state.actions] == [n for n, _ in want.actions]
            assert state.finished and got["reward"] == 1.0 and got["state"] == want.score()["state"]
    finally:
        server.kill()
        server.wait()
        host.shutdown()


def test_taskset_loads_through_the_library():
    vf = pytest.importorskip("verifiers.v1")
    import bharatops_gym
    from bharatops_gym.vf_env import BharatOpsTaskset, ShopConfig
    assert bharatops_gym.BharatOpsTaskset is BharatOpsTaskset and issubclass(BharatOpsTaskset, vf.Taskset)
    rows = list(BharatOpsTaskset(ShopConfig(levels=(1, 3), seeds=2)).load())
    assert len(rows) == 44 and {r.data.level for r in rows} == {1, 3}
    assert all("Job:" in r.data.prompt for r in rows)
