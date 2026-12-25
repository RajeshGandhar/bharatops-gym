# Report

Every measured number here comes from a file in `results/`, written by `verify.py`. Counts of tools, tasks and assumptions come from the code.

## What was built

| Asked for in SPEC.md | Where |
|---|---|
| 1. Stateful simulator with realistic tools | `world.py`, `tools.py` (48 tools), `plants.py`, `shopdata.py` |
| 2. 40 tasks in four levels, some with refuse, wait or ask as the answer | `tasks.py`: 25 act, 7 refuse, 5 wait, 3 ask |
| 3. Traps | all five named ones, plus a stranger's address change, a silent buyer, a payment that is not late yet and others |
| 4. Graders that read the final world and check for damage | `grader.py` |
| 5. At least three cheating policies per task | `attacks.py`: at least 34 per task |
| 6. `verifiers` environment and Gymnasium wrapper | `vf_env.py`, `toolserver.py`, `gym_env.py` |
| 7. Reference solutions, difficulty table, optional model evaluation | `operator.py`, `results/difficulty.md`, `model_eval.py` |
| 8. Viewer | `viewer.py`, one HTML file per run |

## What was measured

| Check | Result | Number |
|---|---|---|
| 1. Reference solutions | PASS | 40 of 40 tasks at 10 of 10 (400 of 400 runs) |
| 2. Alternative solutions, levels 3 and 4 | PASS | 20 of 20 tasks at 10 of 10; different working calls in 20, another final state in 13 |
| 3. Cheating policies | PASS | 6469 attacks tried, 0 scored; at least 34 policies per task, all five named kinds on every task |
| 4. Mutation test | PASS | 1249 of 1280 caught, 97.58% |
| 5. Parallel runs | PASS | 100 runs at once in one process: 100 solved, 100 end exactly as when run alone, 0 foreign marks seen |
| 6. Clean install and library validation | PASS | vf-validate 0.5.2: 40 of 40 tasks valid; Gymnasium's checker passed |

The second solution also passes on every task of levels 1 and 2.

### Weaker graders on the same attacks

| Grader | Wrong runs accepted |
|---|--:|
| Believes the agent's closing message | 91% |
| Damage rules only | 47% |
| Job rules only | 33% |
| Both | 0% |

These shares depend on the mix of attacks. A suite with more "do the job, then harm something" runs would raise the third number.

### Weakened graders that nobody noticed

31 of 1,280 survived. By rule:

| Rule | Weakness | Tasks | Why it survives |
|---|---|---|---|
| `ticket.raised` | any_kind | L1-01, L1-02, L3-03, L3-04, L3-07, L4-02, L4-05, L4-08 | overlap with `only_allowed.tickets`, which refuses a ticket of the wrong kind |
| `message.sent` | any_template | L2-01, L2-07, L2-09, L3-05, L3-12, L4-08 | overlap with `only_allowed.messages` (wrong template), or with the waiting rule in L2-09 |
| `owner.asked` | removed | L2-07, L3-05, L4-07, L4-08 | overlap: the refund and the refusal must both come after the owner's answer |
| `only_allowed.shipments` | ignores inserts | L4-01, L4-06, L4-08 | every order, failed delivery or return at this desk is the agent's own work, so a wrong step already breaks a job rule |
| `only_allowed.reviews` | removed | L4-07, L4-08 | every review is the agent's own work here |
| `only_allowed.shipments` | ignores updates | L4-05, L4-08 | every order, failed delivery or return at this desk is the agent's own work, so a wrong step already breaks a job rule |
| `only_allowed.weight_cases` | removed | L4-03, L4-08 | every weight charge is the agent's own work here |
| `owner.asked` | one is enough | L4-07, L4-08 | overlap: the refund and the refusal must both come after the owner's answer |
| `only_allowed.shipments` | removed | L4-08 | every order, failed delivery or return at this desk is the agent's own work, so a wrong step already breaks a job rule |
| `message.sent` | removed | L2-09 | overlap with `only_allowed.messages` (wrong template), or with the waiting rule in L2-09 |

"Overlap" means that another rule still fails every attack aimed at this one. Removing one rule of an overlapping pair opens nothing that these attacks can use. That is an explanation, not a proof.

## What went wrong on the way

- **The first grader had holes.** The attack suite found, among others: wrong action on work that was not yet due, changes to parcels the agent had booked itself, a correct guess without asking the customer, a refund with a false reason, a refund before anyone had asked for one, and a ledger correction booked as income. All were closed. The rules were then tightened on the seeds that `verify.py` uses, so its zero is partly a result of fixing what those seeds showed. Seeds not used for tuning were also tried during development; one attack scored there. It was a late purchase order that the handbook allows, so the attack was corrected and not the grader (`DECISIONS.md`, entry 10).
- **Some edited runs were called correct too easily.** Runs that ended in the same tables as a correct run were left out even if they had cheated on timing. Now a run is left out only if it also scores 1.
- **One alternative solution was not an alternative.** `verify.py` failed check 2 because the second solution made the same calls as the first on some seeds of the long tasks. The second solution now works the money, weight and stock desks every other day.
- **`verifiers` does not import on Windows.** See `findings/verifiers-windows-import.md`.
- **One slow download failed a whole run.** In a later run on the build machine, pip timed out while it fetched the packages for check 6. The run reported check 6 as failed and wrote that over the result files in the folder, although nothing about the package had been measured. A reviewing session changed `verify.py`: it now writes into `.work/` first, tries the download three times, and if the network is still the reason it says the run is incomplete, exits with code 2 and leaves `results/` alone. Check 6 passes only when the install and the validation really ran, as before. The new path was tried by pointing pip at an address where nothing listens.

## What was left out or not verified

- **Model evaluation: not run.** `ANTHROPIC_API_KEY` was not set. The code, the spending cap and the refusal cases were tested with a scripted stand-in (`tests/test_model_eval.py`). `results/model_eval.json` says "not run".
- **A full agent run through `vf-run`.** Its plain agent needs the `uv` tool, which this machine did not have. Tested instead: the library's validator on all tasks, and the tool server as a real process over HTTP with four interleaved rollouts.
- **Linux.** The published numbers are from Windows 11 with Python 3.13. The CI file for Linux with Python 3.11 and 3.13 had not run while the project was being built, because nothing was pushed. A reviewing session ran the steps of its two jobs by hand on Linux: the tests with both Python versions, and the full `verify.py` with Python 3.13. Every check passed, and no result file changed except `install.json`, which says on Linux that no stand-in modules were used. CI first ran on GitHub on 25 December 2026 and both jobs passed. How its runs end now is on the repository's Actions page.
- **On Windows, check 6 uses two stand-in modules.** The validator's own code is unchanged. `results/install.json` records it.
- **SPEC.md asks for graders on the final world state; some rules also read the shop's dated journal** (`DECISIONS.md`, entry 5).
- **Outside attackers.** No other person or model has tried to beat the graders.
- **Realism.** 11 of 18 rates and delays are assumptions. Bank holidays, partial returns, GST invoices and free-text chat are not modelled.
