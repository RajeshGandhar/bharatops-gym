"""The paid path, tested with a scripted stand-in for the API client."""

import json
from types import SimpleNamespace as NS

from bharatops_gym import model_eval as M
from bharatops_gym.env import Env
from bharatops_gym.operator import solve


class Scripted:
    """Answers like the Messages API and plays back a fixed list of tool calls."""

    def __init__(self, tokens_in=1000, tokens_out=100, stop=None):
        self.messages, self.tokens, self.stop, self.sent, self.todo = self, (tokens_in, tokens_out), stop, [], None

    def create(self, **request):
        self.sent.append(json.loads(json.dumps(request, default=vars)))
        first = request["messages"][0]["content"]
        if len(request["messages"]) == 1:
            self.todo = next(e for e in self.runs if e.prompt == first).actions[:]
        usage = NS(input_tokens=self.tokens[0], output_tokens=self.tokens[1])
        if self.stop:
            return NS(content=[NS(type="text", text="Sorry.")], stop_reason=self.stop, usage=usage)
        batch, self.todo = self.todo[:2], self.todo[2:]
        n = len(self.sent)
        return NS(content=[NS(type="tool_use", id=f"t{n}-{i}", name=a, input=b) for i, (a, b) in enumerate(batch)], stop_reason="tool_use", usage=usage)

    def load(self, *pairs):
        self.runs = [Env(*p) for p in pairs]
        for e in self.runs:
            solve(e)
        return self


def test_plays_tasks_and_counts_money(tmp_path):
    pairs = [("L1-01", 0), ("L2-03", 0)]
    got = M.evaluate(tmp_path, pairs, client=(c := Scripted().load(*pairs)))
    assert got["status"] == "complete" and [r["reward"] for r in got["runs"]] == [1.0, 1.0]
    spend = json.loads((tmp_path / "spend.json").read_text("utf8"))
    assert spend["requests"] == len(c.sent) and spend["cap_usd"] == 5.0
    assert abs(spend["spent_usd"] - len(c.sent) * (1000 * 0.10 + 100 * 0.50) / 1e6) < 1e-5
    # Every tool call is answered, in the next user message, under its own id.
    last = c.sent[-1]["messages"]
    for ask, answer in zip(last[1::2], last[2::2], strict=False):
        assert [b["id"] for b in ask["content"]] == [b["tool_use_id"] for b in answer["content"]]


def test_never_crosses_the_cap(tmp_path):
    pairs = [("L1-01", s) for s in range(30)]
    client = Scripted(tokens_in=20_000, tokens_out=4096).load(*pairs)
    got = M.evaluate(tmp_path, pairs, client=client, cap=0.05)
    assert got["status"].startswith("stopped at the spending cap") and got["spend"]["spent_usd"] <= 0.05
    sent = len(client.sent)
    M.evaluate(tmp_path, pairs, client=client, cap=0.05)  # the count carries over
    assert len(client.sent) == sent


def test_cap_cannot_be_raised(tmp_path):
    assert M.Budget(tmp_path / "s.json", cap=100).cap == 5.0


def test_long_prompts_cost_more():
    assert M.Budget.cost(100_001, 0) > 4 * M.Budget.cost(100_000, 0)


def test_a_model_that_stops_scores_zero(tmp_path):
    got = M.evaluate(tmp_path, [("L1-01", 0)], client=Scripted(stop="refusal").load(("L1-01", 0)))
    assert got["runs"][0]["reward"] == 0.0 and got["runs"][0]["stopped"] == "refusal"


def test_without_a_key_nothing_runs(tmp_path, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert M.evaluate(tmp_path, [("L1-01", 0)])["status"] == "not run" and not (tmp_path / "spend.json").exists()
