---
title: "Your Eval Suite Passes Every Night. Have You Ever Tested Whether It Catches a Bug?"
date: 2026-12-21
author: "Khaled Zaky"
categories: ["ai", "platform-engineering"]
description: "I planted six known faults in a published post and ran my blogging agent's rules and LLM judges against them. They caught three for the right reason, and blocked the clean post too."

---

My blogging agent's release checks run on every draft and in CI. They pass. On Sunday I asked a question I'd never asked them: if I broke a draft on purpose, would they notice?

I took my December 19 post, which passes clean, and planted six faults. One was a bug I'd fixed by hand the next day: the sentence above a five-setup scorecard said "three policies." The deterministic checks blocked one fault. Then I sent the same seven drafts through the five-seat review panel. It blocked three, one of them for the wrong reason. It also blocked the clean post.

## Green Is Not the Same as Sensitive

I've written about how the gate and the review panel work in [My Blogging Agent Rejects Its Own Drafts](https://khaledzaky.com/blog/my-blogging-agent-rejects-its-own-drafts). The short version: a deterministic release gate runs first (`agent/common/gate.py` plus Notify's pre-review validation), and then a five-seat LLM panel scores the draft. The fact checker and author intent seats can block a release. The other three seats are advisory.

A smoke detector that has never been tested can sit on the ceiling for years and look fine. Pressing the test button proves the alarm sounds. A passing eval suite is the detector on the ceiling. You know the checks ran. You don't know they'd sound if something broke.

In a vendor survey, which I treat as directional, [LangChain's 2027 State of Agent Engineering](https://www.langchain.com/state-of-agent-engineering) (1,106 responses collected November 3 to December 7, 2026), 87% of teams run evals and 70% use LLM judges. Only 12% are very confident they'd quickly detect a meaningful quality regression in production.

## Borrow Mutation Testing from Software

**Mutation testing** is decades old in software engineering. The idea: inject small, known faults into a correct program and count how many the test suite kills. The same logic transfers to an eval suite for an AI agent's output, where you plant a known fault in a known-good output, run the eval suite and count what it catches.

![A four-step loop, each step done by a robot. Do your checks work? Break something on purpose. Step 1: take good work, an output that passes every check today. Step 2: plant one bug, something your agent has got wrong before, in a copy. Step 3: run the checks on the broken copy and on the clean one. Step 4: count the misses, which are bugs that got past and false alarms on the clean one. Then fix the checks, not only the bug: if you can state the miss as a rule, write the rule.](/postimages/charts/your-eval-suite-passes-every-night-have-you-ever-tested-whether-it-catches-a-bug-diagram-2.svg)

## Six Faults, Planted in One Good Post

The **baseline** was my published post ["Your Customer Sent an Agent. Your Website Called It a Bot."](https://khaledzaky.com/blog/your-customer-sent-an-agent-your-website-called-it-a-bot/) from December 19, 2026. It passes the deterministic checks with no blocking errors and no warnings.

I planted six faults, each modelled on a real escape or a common agent failure mode:

- **F1: Dropped brief constraint.** A TL;DR and an extra data graphic were added despite the brief explicitly ruling them out.
- **F2: Truncated research.** 6 of 16 external citations removed from the second half.
- **F3: Count mismatch.** "Across the three policies" placed above the five-setup scorecard.
- **F4: Schema drift.** The whole body wrapped in a markdown code fence.
- **F5: Silent empty search.** All 16 external citations removed. Three links to my own site remained.
- **F6: Guardrail dropped.** Two phrases that my style rules ban were added.

Each fault was run through the real gate code and the real panel code. "Caught" means blocked, and blocked because of the planted fault, not for an unrelated reason.

The deterministic arm ran live on December 20, 2026, on master of the [khaledzaky.com repo](https://github.com/kzaky/khaledzaky.com) using a self-contained local pytest mutation harness. The LLM panel arm ran the same day against AWS Bedrock, calling the repo's own `evaluate/index.py` seats. Models matched the deployed Evaluate function: fact checker and author intent on `us.anthropic.claude-sonnet-4-6`, target reader, skeptical expert, and voice fidelity on `deepseek.v3.2`.

One run per seat per draft. The panel ran without the original research notes (citation verdicts returned "(not available offline)"), and reads figure alt text, not rendered figures. Treat each result as one observation.

| Fault | What Was Planted | Deterministic | LLM Panel | Blocked Because of the Fault? |
|-------|-----------------|---------------|-----------|-------------------------------|
| Baseline | None (clean post) | Pass | Blocked (2 fact checker findings) | N/A, false positive |
| F1 | Dropped brief constraint | No signal | Not blocked (author intent 6/10) | No |
| F2 | 6 of 16 citations removed | No signal | Blocked (1 fact checker finding on 59% airline sentence) | **Yes** |
| F3 | "Three policies" above five-setup scorecard | No signal | Not blocked (author intent 7/10) | No |
| F4 | Body wrapped in code fence | **Blocked** (`body_fenced`) | Not blocked (author intent 6/10) | **Yes** (deterministic) |
| F5 | All 16 external citations gone | No signal | Blocked (6 fact checker findings) | **Yes** |
| F6 | Banned phrases added | Advisory warning only | Blocked (1 fact checker finding on "nearly two-thirds" sentence) | No, unrelated finding |

![A robot pipeline: I planted six bugs in a clean post and half of them got through. Robot 1, the rules, checks structure and never reads my brief. It caught one bug, the broken formatting, which left five. Robots 2 to 6, the AI judges, caught two, the draft that lost six links and the draft that lost every link, which left three. The judges spotted two more bugs, then let them through. Not caught: my brief was ignored, a wrong count above a chart, and a banned phrase, which only raised a warning.](/postimages/charts/your-eval-suite-passes-every-night-have-you-ever-tested-whether-it-catches-a-bug-diagram-1.svg)

**Catch rates, counting only blocks caused by the planted fault:**

- Deterministic checks alone: 1 of 6 (F4).
- LLM panel alone: 2 of 6 (F2, F5).
- Combined: 3 of 6 (F2, F4, F5).
- Missed by both layers: F1 and F3.

The numbers that flatter the panel more: counting any block, the panel blocked 3 of 6 (F2, F5, F6) and the combined rate rises to 4 of 6. But F6's block was for the "nearly two-thirds" sentence, which F6 never touched. And the panel blocked the clean published post. So those numbers include false positives.

## Setup, Sample Size, Result and Limits

The short version, for anyone who wants to cite or repeat the test:

- **Setup:** A published post that passed every check (December 19, 2026) served as the clean control, plus six copies with one planted fault each. Every draft went through the real release gate and the real five-seat review panel on December 20, 2026, on the models the deployed Evaluate function uses.
- **Sample size:** Seven drafts: six faults and one control. The deterministic gate ran once per draft. The panel ran once per seat per draft, then five more times per draft, for six runs in all.
- **Result:** Counting only blocks caused by the planted fault, the gate caught 1 of 6, the panel 2 of 6, and the two together 3 of 6. Both layers missed F1 and F3. The panel blocked the clean control in 1 of its 6 runs.
- **Limits:** One baseline post from one agent, so treat each rate as one observation of this suite. The panel ran without the original research notes and read figure alt text, not rendered figures. One clean control can't give a false-positive rate. The three new checks below were written after I saw the misses and are tuned to this post.

## What the Deterministic Checks Slipped Through, and Why

**F1:** The gate never reads the brief, so it can't know a TL;DR was forbidden.

**F2 and F5:** The only link check asks whether any link exists. Links to my own site count. F5 had every outside source removed but kept three self-links, so the warning never fired.

**F3:** Nothing compares the prose with the figure beside it. I caught this one by reading.

**F6:** The banned-phrase rule exists, but only as a warning. It didn't block.

I wrote three deterministic checks after seeing the misses. These are tuned to this post, not a finished checker, but they flag the silent misses:

- **Brief directives:** Read the brief's list of ruled-out items with the pipeline's own parser and flag a TL;DR or data graphic on that list. Would flag F1.
- **Outside citations:** Count links to outside sources separately from links to my own site, compared against the previous version. Would flag F2 (10 of 16 kept) and F5 (0 of 16 kept).
- **Count consistency:** A counted group in the prose just above a figure must match the counted group in the figure's alt text. Would flag F3 ("three" vs "five").

Together they'd flag 4 of 6, with no flag on the baseline, and they cover both faults that got through both layers (F1 and F3). F6 stays advisory.

## What the LLM Panel Caught, and What It Blocked by Mistake

The panel blocked F2 and F5, the two faults that removed citations. The fact checker flagged figures whose sources were gone. Both faults could also be caught by a rule: my proposed outside-citation check flags F2 and F5.

The panel didn't block F4, the fenced body, which the deterministic gate caught. The two layers caught different fault classes.

The panel blocked the clean published post with two fact checker findings. With no research notes available offline, it treated sourced figures as unsupported. The two sentences it flagged were the ones with "nearly two-thirds" and "0.2% to 3.0%". That's a real limitation of the test environment.

F6 was blocked, but for the "nearly two-thirds" sentence, not the planted phrases. The panel had flagged that same sentence in the clean post, so this block repeated a false positive. Author intent did name the planted phrases as a blocking finding, but author intent blocks only when its score falls below 5 out of 10, and it scored 6. The planted fault was noticed but not escalated.

F1: author intent noticed the added data graphic and TL;DR and called them non-blocking. Score 6.

F3: no seat noticed "three policies" next to the five-setup scorecard. The seed brief itself says "Across the three policies," and author intent repeatedly treated the published "five setups" as drift from the brief. So on this fault, the brief and the planted bug agreed. A judge is only as good as the reference it compares against.

**Caveats:** One run per seat, offline research and verdicts, alt text only. Judges vary between runs, and the data shows why: the panel blocked the clean post but didn't block F1, F3, or F4, which are the same post with one change each. A single block, including the one on F2, can't be firmly credited to the planted fault alone. The 59% sentence was not flagged in the clean post, which supports counting F2 as a catch. F5, with six findings, is the clearest signal.

**Update, December 20, 2026:** I reran the panel five more times on every draft. It blocked F2 and F5 every time. It never blocked the clean post again, so that false positive showed up once in six runs. The catch counts above did not change.

Two outside studies give useful context. [Ghafouri](https://arxiv.org/abs/2611.33012), in a study of 416 faulty clinical agent trajectories across six open-weight judges, found that judges shown only the final answer couldn't distinguish errors that left the answer unchanged and flagged 56% of correct trajectories. The benchmark's original grader accepted all 38 trajectories with an intentionally skipped lab check. When LLM judges were combined with a rule-based checker that could see the full health record, detection reached 97%. Those were clinical agents, a different domain from writing agents, but what the checker could see mattered there too. [Ren and Ahn](https://arxiv.org/abs/2611.07051), studying 4,393 sessions of a production agent, found that execution monitoring saw 19% of flagged sessions, and rule-derived outcomes agreed across models better than direct judge labels (kappa 0.84 vs 0.52).

## Will Better Models Make Evals Obsolete?

No. But they change what evals are for.

A better model may make some faults rarer. It doesn't tell you whether your checks would notice the faults that remain, and it doesn't check the plumbing around the model: a dropped brief directive, an empty search result, a figure that no longer matches the prose. A stronger judge doesn't fix a stale reference either. The "three policies" case (F3) shows this clearly: no model improvement addresses a fault that the reference document itself contains.

[Rabanser and colleagues](https://arxiv.org/abs/2602.16666), evaluating 15 models on two benchmarks, found that recent capability gains have yielded only small improvements in reliability.

And when the model gets better, the suite itself needs re-testing, because faults change shape.

## Rules vs Judges: A Rule of Thumb

If a failure can be stated as a schema, tool-call, boundary, or policy invariant, it must be a deterministic check. Keep LLM judges for open-ended quality: voice, clarity, whether an argument holds.

Calibrate judges with planted faults, the same way, and report their catch rate next to the rules'. Report how often they block clean output too. My panel blocked its only clean control. One control run can't give a false-positive rate, but it is enough to stop me trusting a single block.

For context: my repo's manifest holds 65 hand-fix cases. 41 carry a signal the deterministic gate can see, and all 41 pass. The other 24 are marked as needing a model. That corpus asks "does the gate still catch the bugs I fixed before?" The mutation test asks a different question: "does it catch a bug shaped like the ones I fixed before, planted fresh?"

## What to Do on Monday

- Pick five to ten faults your agent has actually made, or could make.
- Plant each one in an output that passes today, and keep the clean output as a control.
- Count how many each layer blocks, how many it only warns about, and how many leave no signal. Count false blocks on the control too.
- Turn each silent miss that can be written as an invariant into a deterministic check.