# Plan

## Goal
Forty tasks in a synthetic Indian online shop, with graders that accept every correct route and no cheating one, packaged for `verifiers` and Gymnasium.

## Architecture

```
params.py    rates and fees, each with a source or marked "assumed"
world.py     tables, write journal, day tick, autopilot for work that is not the agent's
tools.py     the tools an agent can call; each makes at most one primary write
plants.py    puts situations and traps into a world, with a hidden expectation for each
tasks.py     40 task specs: prompt, plants, scope
grader.py    rules built from the expectations, plus one damage rule per writable table
operator.py  scripted shopkeeper; uses tools only, never hidden data
attacks.py   cheating policies, generic and task-specific
env.py       Env(task, seed): call tools, then score by replaying the action log
gym_env.py / vf_env.py / toolserver.py   wrappers
viewer.py    one HTML file that replays a run
model_eval.py  optional Claude run with a spending cap
verify.py    the six acceptance checks
```

## Ideas that carry the design
- **Event sourcing.** A run is (task, seed, action log). The grader rebuilds the world from these and never looks at the live object, so tampering with memory changes nothing.
- **Randomness by entity, not by sequence.** Whether a buyer refuses a parcel depends on hash(seed, order id). Calling tools in another order cannot change it.
- **Expectations.** Each planted situation records what the handbook demands. Rules compare the final world with these.
- **Closed-world damage check.** Every net agent write must be one the task allows, table by table.
- **Mutation test.** Drop or loosen each rule; some attack must then score 1.

## Risks
| Risk | Plan |
|---|---|
| Graders reject a correct route | Two scripted solutions with different choices on every task; free choices are named in the tool schema |
| Attacks written by the same author as the graders | Add machine-made attacks: omit, nudge and swap each step of a correct run, plus random play. State the limit in the README |
| A changed run is really still correct | Exclude only if its final state equals the reference's, and print the count |
| `verifiers` assumes Linux | Test on Windows early; pin the version |
| Long tasks drift | Hash every run twice; compare parallel with serial |

## Order of work
1. World, tools, parameters. 2. Plants, tasks, operator. 3. Grader. 4. Attacks and mutation. 5. Wrappers. 6. verify.py. 7. Viewer, chart, documents, CI. 8. Clean run.
