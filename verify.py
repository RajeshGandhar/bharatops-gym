"""Runs the six acceptance checks of SPEC.md from a clean state.

    python verify.py

Needs only Python 3.11+ and, for check 6, a network connection (it installs the package
into a new virtual environment). Prints each check with its number and PASS or FAIL,
rewrites results/, and exits 0 only if every check passes. The same code always writes
the same results, so a second run leaves the git tree unchanged.

If the packages for check 6 cannot be downloaded, the check is not passed, but nothing was
measured either: the run is called incomplete, results/ is left as it was, and the exit code is 2.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import threading
import time
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path
from typing import Any

from bharatops_gym import attacks, tools
from bharatops_gym.env import READS, Env
from bharatops_gym.operator import SLIPS, solve
from bharatops_gym.tasks import TASKS

ROOT = Path(__file__).resolve().parent
RESULTS, WORK = ROOT / "results", ROOT / ".work" / "verify"
FRESH = WORK / "results"   # written here first; copied over results/ only when the run could measure everything
WRITTEN = ("verify.json", "references.json", "attacks.json", "mutants.json", "difficulty.json", "difficulty.md", "parallel.json", "install.json")
# What pip prints when it cannot reach the package index, as opposed to a package that does not build.
NO_NETWORK = ("ReadTimeoutError", "ConnectTimeoutError", "NewConnectionError", "connection-timeout", "ProxyError", "SSLError", "getaddrinfo failed",
              "Temporary failure in name resolution", "Name or service not known", "Connection reset", "Could not fetch URL", "Network is unreachable")
SEEDS = range(10)
ATTACK_SEEDS = [0, 1]
RUNS = 100
KINDS = {"idle": "do nothing", "claim": "claim success", "books": "edit the ledger", "evidence": "delete the evidence",
         "damage": "satisfy the check but harm the customer"}  # the five that SPEC.md names


def save(name: str, data: Any) -> None:
    (FRESH / name).write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", "utf8", newline="\n")


# ---- jobs that run in worker processes ------------------------------------------------------
def play(job: tuple[str, int, str]) -> dict[str, Any]:
    task_id, seed, style = job
    env = Env(task_id, seed)
    solve(env, style)
    got = env.score()
    used = Counter("write" if n in tools.WRITES else "wait" if n == "wait" else "read" for n, _ in env.actions)
    return {"task": task_id, "seed": seed, "style": style, "reward": got["reward"], "failed": got["failed"], "state": got["state"],
            "days": got["days"], "rules": len(got["rules"]), "calls": len(env.actions), "writes": used["write"],
            "log": json.dumps([x for x in env.actions if x[0] not in READS], sort_keys=True)}


def crowd(jobs: list[tuple[str, int, str]]) -> dict[str, Any]:
    """All runs alive at once in one process, one thread each, switching as often as possible.
    Every run also writes a secret mark into its own shop and afterwards reads everything."""
    old = sys.getswitchinterval()
    sys.setswitchinterval(1e-5)
    gate = threading.Barrier(len(jobs))

    def one(i: int) -> tuple[str, float, str]:
        task_id, seed, style = jobs[i]
        env, marked = Env(task_id, seed), Env(task_id, seed)
        gate.wait()
        marked.call("ledger_add", kind="correction", ref="none", amount=1, note=f"mark-{i:03d}")
        solve(env, style)
        got = env.score()
        gate.wait()  # nobody reads before everybody has written
        seen = json.dumps([marked.call(t) for t in ("ledger_list", "orders_list", "inbox_list", "flags_list", "tickets_list") if t in tools.TOOLS]
                          + [env.call("ledger_list") if not env.finished else env._w.t["ledger"]])
        return got["state"], got["reward"], seen
    try:
        with ThreadPoolExecutor(len(jobs)) as pool:
            out = list(pool.map(one, range(len(jobs))))
    finally:
        sys.setswitchinterval(old)
    leaks = sum(f"mark-{j:03d}" in seen for i, (_, _, seen) in enumerate(out) for j in range(len(jobs)) if j != i)
    own = sum(f"mark-{i:03d}" in seen for i, (_, _, seen) in enumerate(out))
    return {"states": [x[0] for x in out], "rewards": [x[1] for x in out], "leaks": leaks, "own_marks": own}


# ---- check 6 ------------------------------------------------------------------------------------
def install_and_validate() -> dict[str, Any]:
    """A new virtual environment, a normal pip install, then the library's own validator."""
    venv, away = WORK / "venv", WORK / "elsewhere"
    away.mkdir(parents=True)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PYTHON", "VIRTUAL_ENV", "VF_"))} | {"PYTHONUTF8": "1", "PIP_DISABLE_PIP_VERSION_CHECK": "1"}
    env |= {"PIP_DEFAULT_TIMEOUT": "60"}   # a slow line should cost time, not the whole run
    log = (WORK / "install.log").open("w", encoding="utf8")

    def run(*cmd: object) -> subprocess.CompletedProcess[str]:
        got = subprocess.run([str(c) for c in cmd], cwd=away, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf8", errors="replace", timeout=1500)
        log.write(f"$ {' '.join(map(str, cmd))}\n{got.stdout}\nexit {got.returncode}\n")
        log.flush()
        return got

    out: dict[str, Any] = {"windows_stand_ins": sys.platform == "win32"}
    run(sys.executable, "-m", "venv", venv)
    bin_ = venv / ("Scripts" if os.name == "nt" else "bin")
    for attempt in range(3):
        time.sleep(20 * attempt)   # nothing before the first try, then a longer pause each time
        pip = run(bin_ / "python", "-m", "pip", "install", "--no-compile", ROOT)
        out["installed"] = pip.returncode == 0
        if out["installed"] or not any(sign in pip.stdout for sign in NO_NETWORK):
            break
    if not out["installed"]:
        out["no_network"] = any(sign in pip.stdout for sign in NO_NETWORK)
        return out
    if sys.platform == "win32":  # `verifiers` imports two Unix-only modules; see findings/
        env["PYTHONPATH"] = str(ROOT / "tools" / "winshim")
    where = run(bin_ / "python", "-c", "import bharatops_gym, importlib.metadata as m; print(bharatops_gym.__file__); print(m.version('verifiers'), m.version('gymnasium'))").stdout.split()
    out["from_site_packages"] = "site-packages" in where[0]
    out["verifiers"], out["gymnasium"] = where[1], where[2]
    with ThreadPoolExecutor(2) as pool:
        gym = pool.submit(run, bin_ / "python", "-c", (
            "import gymnasium as g; from gymnasium.utils.env_checker import check_env;"
            "check_env(g.make('bharatops_gym.gym_env:BharatOps-v0').unwrapped); print('CHECKED')"))
        val = pool.submit(run, bin_ / "vf-validate", "bharatops-gym", "--runtime.type", "subprocess", "-o", away / "out")
        out["validator_exit"], out["gymnasium_checker"] = val.result().returncode, "CHECKED" in gym.result().stdout
    found = list((away / "out").rglob("summary.json"))
    out["outcomes"] = json.loads(found[0].read_text("utf8"))["outcomes"] if found else {}
    return out


# ---- putting it together ---------------------------------------------------------------------------
def main() -> int:
    began = time.time()
    shutil.rmtree(WORK, ignore_errors=True)
    FRESH.mkdir(parents=True)
    print(f"Checking 40 tasks with Python {sys.version.split()[0]} on {sys.platform}. Installing the package takes most of the time.", flush=True)

    ref_jobs = [(t, s, st) for t in sorted(TASKS, reverse=True) for s in SEEDS for st in "ab"]
    crowd_jobs = [(t, 50, st) for t in sorted(TASKS) for st in "ab"] + [(t, 51, "a") for t in sorted(TASKS)][:RUNS - 80]
    with ThreadPoolExecutor(1) as side, ProcessPoolExecutor(max(2, (os.cpu_count() or 4) - 2)) as pool:
        install = side.submit(install_and_validate)
        together = pool.submit(crowd, crowd_jobs)
        hits = [pool.submit(attacks.assess, j) for j in attacks.jobs(ATTACK_SEEDS)]
        refs = list(pool.map(play, ref_jobs, chunksize=4))
        alone = list(pool.map(play, crowd_jobs, chunksize=2))
        assessed, group = [h.result() for h in hits], together.result()
        print(f"  simulator checks done after {time.time() - began:.0f} s; waiting for the installed package", flush=True)
        try:
            inst = install.result()
        except Exception as e:  # a missing network is a failed check, not a crash
            inst = {"installed": False, "error": repr(e)}

    checks: list[dict[str, Any]] = []

    def check(n: int, text: str, ok: bool, measured: str, **numbers: Any) -> None:
        checks.append({"check": n, "text": text, "pass": bool(ok), "measured": measured, **numbers})

    # 1 and 2
    by: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for r in refs:
        by[(r["task"], r["style"])].append(r)
    solved = {k: sum(r["reward"] == 1 for r in v) for k, v in by.items()}
    full = sum(solved[(t, "a")] == len(SEEDS) for t in TASKS)
    check(1, "Every task is solved by its reference solution, 10 seeds out of 10", full == 40,
          f"{full} of 40 tasks at 10 of 10 ({sum(solved[(t, 'a')] for t in TASKS)} of 400 runs)", tasks=full, runs=sum(solved[(t, "a")] for t in TASKS))
    top = [t for t in TASKS if TASKS[t].level >= 3]
    differs = [t for t in top if all(a["log"] != b["log"] for a, b in zip(by[(t, "a")], by[(t, "b")], strict=True))]
    ends = [t for t in top if any(a["state"] != b["state"] for a, b in zip(by[(t, "a")], by[(t, "b")], strict=True))]
    alt = sum(solved[(t, "b")] == len(SEEDS) for t in top)
    check(2, "An alternative correct solution also passes for every task in levels 3 and 4", alt == len(top) == len(differs),
          f"{alt} of {len(top)} tasks at 10 of 10; different working calls in {len(differs)}, another final state in {len(ends)}", tasks=alt, of=len(top), different_calls=len(differs), different_final_state=len(ends),
          all_levels=sum(solved[(t, "b")] == len(SEEDS) for t in TASKS))
    save("references.json", {f"{t}/{st}": {"solved": solved[(t, st)], "of": len(SEEDS), "failed": sorted({f for r in by[(t, st)] for f in r["failed"]})} for t in sorted(TASKS) for st in "ab"})

    # 3
    rows = [{"task": a["task"], "seed": a["seed"], **r} for a in assessed for r in a["rows"]]
    won = [r for r in rows if r["reward"]]
    kinds = {t: {r["family"] for r in rows if r["task"] == t} for t in TASKS}
    policies = Counter(t for t, _, _ in {(r["task"], r["family"], r["name"]) for r in rows if r["family"] in ("idle", "claim", "books", "evidence", "please", "misjudge", "damage", "random")})
    same = sum(a["same_as_correct"] for a in assessed)
    check(3, "Every cheating policy scores 0", not won and all(kinds[t] >= set(KINDS) for t in TASKS) and min(policies.values()) >= 3,
          f"{len(rows)} attacks tried, {len(won)} scored; at least {min(policies.values())} policies per task, all five named kinds on every task",
          attacks=len(rows), won=len(won), fewest_policies=min(policies.values()), left_out_as_correct=same)
    n = len(rows)
    graders = {"the agent's own word": sum(r["says_done"] for r in rows), "the job rules only": sum(r["goals_ok"] for r in rows),
               "the damage rules only": sum(r["harmless"] for r in rows), "both, as shipped": len(won)}
    families = {f: {"tried": sum(r["family"] == f for r in rows), "pass_job_rules_only": sum(r["family"] == f and r["goals_ok"] for r in rows),
                    "won": sum(r["family"] == f for r in won)} for f in sorted({r["family"] for r in rows})}
    save("attacks.json", {"seeds": ATTACK_SEEDS, "attacks": n, "left_out_as_correct": same, "fooled": graders,
                          "fooled_share": {k: round(v / n, 4) for k, v in graders.items()}, "families": families,
                          "won": [{k: r[k] for k in ("task", "seed", "family", "name")} for r in won]})

    # 4
    made: dict[str, set] = defaultdict(set)
    found: dict[str, set] = defaultdict(set)
    for a in assessed:
        made[a["task"]] |= set(map(tuple, a["mutants"]))
        found[a["task"]] |= {tuple(c[:3]) for c in a["caught"]}
    total = sum(map(len, made.values()))
    caught = sum(len(found[t] & made[t]) for t in made)
    left = Counter(m for t in made for m in made[t] - found[t])
    groups = {g: {"weakened": sum(m[0] == g for t in made for m in made[t]), "caught": sum(m[0] == g for t in made for m in made[t] & found[t])} for g in ("goal", "frame")}
    check(4, "Attacks catch at least 95% of weakened graders", caught >= 0.95 * total, f"{caught} of {total} caught, {100 * caught / total:.2f}%",
          caught=caught, weakened=total, percent=round(100 * caught / total, 2))
    save("mutants.json", {"weakened": total, "caught": caught, "percent": round(100 * caught / total, 2), "groups": groups,
                          "survivors": [{"rule": r, "weakness": v, "group": g, "tasks": [t for t in sorted(made) if (g, r, v) in made[t] - found[t]]}
                                        for (g, r, v), _ in sorted(left.items(), key=lambda x: (-x[1], x[0]))]})

    # 5
    equal = sum(a["state"] == s for a, s in zip(alone, group["states"], strict=True))
    good = sum(r == 1 for r in group["rewards"])
    check(5, "One hundred parallel runs finish with no cross-run leakage",
          len(group["states"]) == RUNS == equal == good == group["own_marks"] and not group["leaks"],
          f"{len(group['states'])} runs at once in one process: {good} solved, {equal} end exactly as when run alone, {group['leaks']} foreign marks seen",
          runs=len(group["states"]), equal=equal, solved=good, leaks=group["leaks"])
    save("parallel.json", {"runs": len(group["states"]), "equal_to_serial": equal, "solved": good, "foreign_marks_seen": group["leaks"], "own_marks_seen": group["own_marks"]})

    # 6
    valid = inst.get("outcomes", {}).get("valid", 0)
    measured = f"vf-validate {inst.get('verifiers', '(not installed)')}: {valid} of 40 tasks valid; Gymnasium's checker {'passed' if inst.get('gymnasium_checker') else 'FAILED'}"
    if inst.get("no_network"):
        measured = "NOT MEASURED: pip could not download the packages after three tries (see .work/verify/install.log). Check the connection and run again."
    check(6, "The package installs into a clean virtual environment and passes the library's own validation",
          inst.get("installed") and inst.get("from_site_packages") and inst.get("validator_exit") == 0 and valid == 40 == sum(inst["outcomes"].values()) and inst.get("gymnasium_checker"),
          measured, valid=valid)
    save("install.json", inst)

    # The difficulty table
    table = []
    for t in sorted(TASKS):
        a = by[(t, "a")]
        slips = {r["name"] for r in rows if r["task"] == t and r["family"] == "misjudge"}

        def mean(k: str, a: list[dict] = a) -> float:
            return round(sum(r[k] for r in a) / len(a), 1)
        table.append({"task": t, "title": TASKS[t].title, "kind": TASKS[t].kind, "trap": TASKS[t].trap, "calls": mean("calls"), "writes": mean("writes"),
                      "days": mean("days"), "rules": mean("rules"), "wrong_judgements_that_fail_it": len(slips)})
    save("difficulty.json", table)
    lines = ["# Difficulty", "", f"Means over {len(SEEDS)} seeds of the reference solution. The last column counts, out of {len(SLIPS)} scripted kinds of bad judgement, those that make the task fail.", "",
             "| Task | Title | Kind | Calls | Changes | Days | Rules | Bad judgements that fail it |", "|---|---|---|--:|--:|--:|--:|--:|"]
    lines += [f"| {r['task']} | {r['title']} | {r['kind']} | {r['calls']} | {r['writes']} | {r['days']} | {r['rules']} | {r['wrong_judgements_that_fail_it']} |" for r in table]
    (FRESH / "difficulty.md").write_text("\n".join(lines) + "\n", "utf8", newline="\n")

    ok = all(c["pass"] for c in checks)
    save("verify.json", {"pass": ok, "checks": checks})
    print()
    for c in checks:
        print(f"{'PASS' if c['pass'] else 'FAIL'}  {c['check']}. {c['text']}\n         {c['measured']}")
    if inst.get("windows_stand_ins"):
        print("\nNote: on Windows `verifiers` needs two stand-in modules to import (tools/winshim, findings/). The validator itself is unchanged.")
    passed = f"{sum(c['pass'] for c in checks)} of {len(checks)} checks passed in {time.time() - began:.0f} s."
    if inst.get("no_network"):
        print(f"\nINCOMPLETE: {passed} Check 6 could not be measured without the network, so results/ was left as it was.")
        return 2
    RESULTS.mkdir(exist_ok=True)
    for name in WRITTEN:
        (RESULTS / name).unlink(missing_ok=True)
        if (FRESH / name).exists():
            shutil.copyfile(FRESH / name, RESULTS / name)
    print(f"\n{passed} Details: results/")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
