# Prior art

Read on 24 December 2026. "Read" means the abstract plus the parts named below, fetched from the source. Anything known only from a search snippet is marked so.

## The works named in the brief

| Work | What it is | What it does well | What it leaves open for us |
|---|---|---|---|
| [MerchantBench](https://arxiv.org/abs/2607.28956) (Jul 2026) | 365-day order-level shop simulation, 98,843 real product records, 26 tools, 48 runs over eight LLMs | Delayed, order-level outcomes (settlement, returns, late shipment); compares with human operators | Prepaid orders on a Chinese-style platform, in RMB. Scored on final net assets, so a run can earn well and still harm customers on the way |
| [E-Commerce Bench](https://arxiv.org/abs/2608.30730), [code](https://github.com/QwenLM/E-CommerceBench) (Aug 2026) | Year-long multi-store business with supplier negotiation and a fixed demand model | Deterministic market on both sides; seven dimensions, including fraud avoidance | Same market gap. Its own abstract shows why money alone is a poor grader: the top earner ranks 16th of 18 on fraud avoidance |
| [An FAQ on RL environments](https://epochai.substack.com/p/an-faq-on-reinforcement-learning), Epoch AI (Jan 2026) | Interviews with 18 people who build or buy environments | Says what buyers want: resistance to reward hacking is a top concern, enterprise workflows are a growth area | It is a survey, not an environment |
| [Hack-Verifiable Environments](https://arxiv.org/abs/2605.20744) (May 2026) | Plants detectable reward-hacking chances inside TextArena games | Detection is deterministic, no LLM judge | Games, not business work. It measures agents that hack; it does not measure whether the grader itself is tight |
| [envaudit](https://github.com/aryanpatel-ctrl/envaudit) | Audits Harbor and `verifiers` tasks: do-nothing control, exploit replay, output mutation, attacker models | The most complete audit tool found. Mutates the *outputs* of a gold run | Black-box by design. It does not weaken each *rule* of a grader to see whether the audit would notice |

## Newer or closer work found by searching

| Work | Overlap with this project |
|---|---|
| [KiranaBench](https://arxiv.org/abs/2610.22980) (Oct 2026) | **Closest on setting.** An Indian neighbourhood shop run by four LLM roles, in English, Hindi and Hinglish. It is an offline shop: no couriers, return to origin, weight disputes or gateway settlement |
| [Agent-Diff](https://arxiv.org/abs/2602.11224) (Feb 2026) | **Has our grading idea already.** Success is a state-diff contract over enterprise API replicas, not a trace match |
| [Finding Side-Effect Loopholes in AppWorld and WorkArena Verifiers](https://arxiv.org/abs/2610.09142) (Oct 2026) | **Shows the hole we must avoid.** Hand-edited correct runs that also change something nobody asked for pass both verifiers |
| [Signed RL Environments](https://arxiv.org/abs/2611.39532) (Nov 2026) | **Has our release gate already.** Honest solutions must score 1 and scripted cheats 0: three tasks, 4 honest solutions, 40 cheats |
| [Auditing Reward Hackability in Code RL](https://arxiv.org/abs/2606.16062) (Jun 2026) | Measures how often code tasks accept wrong patches |
| [Weak-to-Strong Verifier Hardening](https://arxiv.org/abs/2610.15924) (Oct 2026) | Hacker-fixer loop using models to repair verifiers |
| [Reward Hacking Benchmark](https://arxiv.org/abs/2605.02964) (May 2026) | Exploit rates of 13 models on multi-step tool tasks |
| [Can Agent Benchmarks Support Their Scores?](https://arxiv.org/abs/2605.10448) (May 2026) | Argues for stored evidence behind each outcome label |
| [AutoVend](https://arxiv.org/abs/2610.36980), [FDE-Gym](https://arxiv.org/abs/2610.22350) (Oct 2026) | Other business simulators: vending machines, customer delivery projects |

## Has someone already done the main idea?

In parts, yes. Long-running shop simulators exist. State-diff graders exist. An "honest runs pass, cheats fail" gate exists. An Indian shop exists. None of those is claimed as new here.

## The gap this project moves to

1. **Indian online-selling operations.** Cash on delivery, refusal at the door, return to origin, weight disputes, T+2 gateway settlement, COD remittance and WhatsApp screenshots, in one stateful world. The searches on 24 December 2026 found no benchmark with these. A search is not proof that none exists.
2. **Every grader rule is itself tested.** For all 40 tasks each rule is weakened in turn, and the scripted attack suite must notice. The work above tests graders from outside, or hand-edits a few runs; none found publishes a kill rate for every rule of its own graders.
3. **A closed-world damage check on every task.** Every table a tool can write has a rule. An agent write that the task did not call for fails the run, even when the goal is met.

## What we took from them

- From 2610.09142: attacks that solve the task *and then* damage one more thing, applied to each writable table.
- From Signed RL Environments: the reward is recomputed from a record, not read from the live environment. Here the grader replays the action log.
- From Hack-Verifiable Environments: the cheating tools (edit the ledger, delete a message) really exist, so using them is visible.
- From E-Commerce Bench: a fixed demand model, so outcomes do not depend on the order of the agent's calls.
