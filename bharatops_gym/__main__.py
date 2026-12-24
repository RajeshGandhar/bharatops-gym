"""Command line.

    python -m bharatops_gym tasks                       list the tasks
    python -m bharatops_gym demo L2-03                  play the reference solution, write run.html
    python -m bharatops_gym demo L2-03 --slip refund_everyone
                                                        the same with one kind of bad judgement
    python -m bharatops_gym demo L2-03 --cheat cook_books
    python -m bharatops_gym score run.json              grade a saved run
    python -m bharatops_gym eval --seeds 1              let a Claude model play (needs a key)
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from . import attacks, env, operator, tasks, viewer


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="bharatops", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("tasks")
    demo = sub.add_parser("demo")
    demo.add_argument("task_id", choices=sorted(tasks.TASKS), metavar="TASK")
    demo.add_argument("--seed", type=int, default=0)
    demo.add_argument("--style", choices="ab", default="a", help="a: reference, b: the other correct solution")
    demo.add_argument("--slip", choices=operator.SLIPS, action="append", default=[], metavar="SLIP", help=", ".join(operator.SLIPS))
    cheats = {fn.__name__: fn for _, fn in attacks.CHEATS}
    demo.add_argument("--cheat", choices=sorted(cheats))
    demo.add_argument("--out", type=Path, default=Path("run"), help="writes OUT.json and OUT.html")
    one = sub.add_parser("score")
    one.add_argument("run", type=Path)
    ev = sub.add_parser("eval")
    ev.add_argument("--seeds", type=int, default=1)
    ev.add_argument("--out", type=Path, default=Path("results"))
    ev.add_argument("--tasks", nargs="*", default=sorted(tasks.TASKS))
    args = ap.parse_args(argv)

    if args.cmd == "tasks":
        for t in tasks.TASKS.values():
            print(f"{t.id}  {t.kind:7} {t.title}  ({t.trap})")
        return 0
    if args.cmd == "eval":
        from . import model_eval
        got = model_eval.evaluate(args.out, [(t, s) for s in range(args.seeds) for t in args.tasks])
        print(got["status"], got.get("why", ""), f"{sum(r['reward'] for r in got['runs']):.0f} of {len(got['runs'])} solved")
        return 0
    if args.cmd == "demo":
        run = env.Env(args.task_id, args.seed)
        print(run.prompt.split("Job: ")[1])
        if args.cheat:
            cheats[args.cheat](run)
        else:
            operator.solve(run, args.style, tuple(args.slip))
        args.out.with_suffix(".json").write_text(json.dumps({"task": args.task_id, "seed": args.seed, "actions": run.actions}), "utf8")
        args.out.with_suffix(".html").write_text(viewer.page(viewer.trace(args.task_id, args.seed, run.actions)), "utf8")
        got = run.score()
        print(f"{len(run.actions)} calls over {got['days']} days. Open {args.out.with_suffix('.html')} to replay the run.")
    else:
        saved = json.loads(args.run.read_text("utf8"))
        got = env.score(saved["task"], saved["seed"], [(n, a) for n, a in saved["actions"]])
    print(f"Reward: {got['reward']:.0f}" + (f"  Failed rules: {', '.join(got['failed'])}" if got["failed"] else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
