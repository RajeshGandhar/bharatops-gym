# BharatOps Gym: a training ground for agents that run an Indian online shop

## Problem
AI labs pay for realistic work environments with graders that cannot be cheated. Existing shop benchmarks model Chinese wholesale or prepaid sales. Indian selling is different: cash on delivery, parcels refused at the door (return to origin), courier weight disputes, UPI payments that settle later, and customers on WhatsApp.

## Prior work to read first
- MerchantBench (arXiv 2607.28956) and E-Commerce Bench (arXiv 2608.30730, QwenLM/E-CommerceBench)
- "An FAQ on reinforcement learning environments" by Epoch AI
- Hack-Verifiable Environments (arXiv 2605.20744) and aryanpatel-ctrl/envaudit
- The current docs of the `verifiers` library and the Prime Intellect Environments Hub

## Build
1. A stateful simulator behind realistic tools: order desk, courier panel, payment settlements, WhatsApp-style inbox, stock, and a ledger. All synthetic.
2. Forty tasks in four levels, from "find the unsettled payment" to "run the shop for 30 days". Include tasks where the right answer is to refuse, wait or ask.
3. Traps drawn from real work: a fake payment screenshot, one address with three names, a courier weight that does not match, a refund asked for twice, a customer instruction hidden in a product review.
4. Graders that check the final state of the world, not the agent's words. Each grader also checks for damage elsewhere.
5. A grader attack suite: for every task, at least three cheating policies (do nothing, claim success, edit the ledger, delete the evidence, satisfy the check but harm the customer).
6. Packaging as an installable environment for the `verifiers` library, plus a plain Gymnasium wrapper.
7. Scripted reference solutions for every task, and a difficulty table. Optional model evaluation if a key is set.
8. A viewer that replays a run.

## Hard parts
Graders that accept every correct route and no wrong one. Long tasks that stay deterministic. Parameters for refusal rates and fees must cite a public source or be marked "assumed".

## Acceptance checks
1. Every task is solved by its reference solution, 10 seeds out of 10.
2. At least one alternative correct solution also passes for every task in the top two levels.
3. Every cheating policy scores 0. Print the number of attacks tried.
4. Mutation test: weaken each grader rule in turn; the attack suite catches at least 95% of the weakened graders.
5. One hundred parallel runs finish with no cross-run leakage.
6. The package installs into a clean virtual environment and passes the library's own validation.
