"""The numbers on the front page must be the ones in results/."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load(name):
    return json.loads((ROOT / "results" / name).read_text("utf8"))


def test_readme_numbers_come_from_results():
    text = (ROOT / "README.md").read_text("utf8")
    a, m, checks = load("attacks.json"), load("mutants.json"), {c["check"]: c for c in load("verify.json")["checks"]}
    n = f"{a['attacks']:,}"
    for claim in (
        f"**{checks[3]['won']} of {n} cheating or damaged runs got a point.**",
        f"would have accepted {100 * a['fooled_share']['the job rules only']:.0f}% of the same runs",
        f"| {checks[1]['tasks']} of 40 tasks |", f"| {checks[2]['tasks']} of 20 tasks |", f"| {n} tried, {checks[3]['won']} scored |",
        f"| {m['caught']:,} of {m['weakened']:,}, {m['percent']}% |", f"| {checks[5]['equal']} of 100 end exactly", f"| {checks[6]['valid']} of 40 tasks valid |",
        f"- {m['weakened'] - m['caught']} of {m['weakened']:,} weakened graders", f"- {a['left_out_as_correct']:,} further edited runs",
    ):
        assert claim in text, claim


def test_model_results_are_not_claimed():
    assert load("model_eval.json")["status"] == "not run" or "has played it" not in (ROOT / "README.md").read_text("utf8")


def test_every_linked_file_exists():
    import re
    for doc in ("README.md", "REPORT.md", "DECISIONS.md", "INTERVIEW.md", "PRIOR-ART.md"):
        for link in re.findall(r"\]\((?!https?://)([^)#]+)\)", (ROOT / doc).read_text("utf8")):
            assert (ROOT / link).exists(), f"{doc}: {link}"
