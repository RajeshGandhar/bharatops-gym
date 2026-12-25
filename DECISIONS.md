# Decisions

Each entry: what was chosen, what it was chosen over, and why.

## 1. A run is a list of tool calls, and the score comes from a rebuilt shop
**Over:** grading the live object. The score takes (task, seed, calls), builds the shop again, repeats the calls and grades the copy. Nothing done to the live object can change the reward. It also makes the `verifiers` state small, and lets one tool server hold many runs. **Cost:** every score plays the run twice.

## 2. Chance depends on the record, not on the order of calls
**Over:** one random stream. Whether a buyer refuses a parcel is a hash of the seed and the order number. If an agent ships orders in another order, the same buyer still refuses. Two agents therefore face the same shop.

## 3. What is right is written down when a situation is planted
**Over:** comparing with the reference solution's final state. That would fail every correct run that picked another courier or worked a day later. Each planted case records what the handbook asks for ("this order must be on hold as payment_unverified by day 38"), and rules compare the final shop with that record. **Cost:** a mistake in the record is a mistake in the grader. The second solution and the attacks are there to find such mistakes.

## 4. One damage rule for every table a tool can write
**Over:** a list of known bad side effects. Every net change by the agent must be one that the job allows; anything else fails. A test checks that no writable table lacks a rule. A change that is put back does not count.

## 5. The grader also reads the write journal
SPEC.md says graders check the final state. Some duties are about order: ask first, then ship; wait two days, then hold. The final tables cannot show that, so the grader also reads the shop's own journal of dated writes. It never reads the agent's text.

## 6. Reward is 0 or 1
**Over:** partial credit. Half a refund queue plus one wrong refund is not half right. Partial credit would also pay for some cheating. The failed rules are returned for diagnosis.

## 7. The rules of the shop are in a handbook tool, not in the prompt
Every demand can be derived from the handbook and the records. The prompt says which job to do. This tests whether an agent looks up the rule.

## 8. Messages are templates
**Over:** free text to customers. Judging free text needs a language model as judge, and a judge can be talked into things. **Cost:** the environment does not test writing.

## 9. Machine-made attacks beside hand-written ones
The same author wrote the graders and the cheats, which is a weakness. So a program also takes a correct run and leaves out, changes, repeats, hastens or delays its steps one at a time, and random play is added. Most holes in the first grader were found this way, not by the hand-written cheats.

## 10. When an edited run is left out of the count
Some edits change nothing that matters, such as naming another courier. An edited run is left out only if it scores 1 **and** its final tables are identical to those of one of the two correct solutions. The number left out is printed in `results/attacks.json`.

One more exclusion is built into the attack generator. A purchase order left out or sent late is not an attack if a returned parcel lifts the item over its reorder level in the meantime. This was added after such a run scored 1 on a seed that had not been used before. By the handbook that run was correct, so the attack was wrong and not the grader.

## 11. How a weakened grader counts as caught
Each rule is weakened in turn: removed, or replaced with a looser version (within 10%, any reason, one is enough, inserts ignored). A weakened grader is caught if some attack that scored 0 now scores 1. Survivors stay in the count and are listed in `results/mutants.json`. Many of them are rules that overlap with another rule, so removing one alone opens nothing.

## 12. Two correct solutions for every task, not only for the top two levels
SPEC.md asks for alternatives in levels 3 and 4. The second scripted solution covers all four, because a too strict grader is as wrong in level 1.

## 13. The core has no dependencies
The simulator, graders and attacks use only the standard library. `python verify.py` runs with a bare Python and installs the wrappers' libraries only inside its own virtual environment.

## 14. Stand-ins for two Unix modules on Windows
`verifiers` 0.5.2 imports `fcntl` and `termios`, which Windows lacks. Options were: leave check 6 failing on Windows, patch the library, or provide empty stand-ins. Stand-ins leave the library's code untouched and are used only on Windows. `verify.py` prints a note when they are in use. See `findings/verifiers-windows-import.md`.

## 15. Rates come from public pages or are marked "assumed"
`params.py` holds every rate with a URL or the word "assumed". For returned cash orders two public figures differ a lot (ClickPost's network and Meesho's prospectus). The higher one is used and the note says so.

## 16. The model evaluation refuses early
Before each request the highest possible cost is added up, counting one token per byte. A request that could cross 5 dollars is not sent, and the cap cannot be raised by an argument. **Cost:** it may stop a little before the money is used up. The cheapest current Claude model is the default so that the cap covers more tasks.

## 17. Results are the same on every run
Files in `results/` hold no times or dates, so running `verify.py` again leaves the git tree clean, and any change in a number shows up in the diff.

## 18. INTERVIEW.md is not kept in this repository
CLAUDE.md asks for it. It holds the owner's own notes for explaining the project, and nothing the project needs, so it stays with the owner. **Cost:** the link test no longer reads it.
