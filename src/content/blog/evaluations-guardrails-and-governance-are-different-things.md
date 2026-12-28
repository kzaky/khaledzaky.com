---
title: "Evaluations, Guardrails, and Governance Are Different Things"
date: 2026-06-09
author: "Khaled Zaky"
categories: ["ai", "security", "platform-engineering"]
description: "Evaluations measure, guardrails enforce, and governance decides what happens next. Why one check can play all three roles, and how to test that a guardrail catches what it should."
updated: 2026-12-25

---

## TL;DR

Evaluations measure (*is this good?*), guardrails enforce (*is this allowed?*), and governance decides (*what should happen next?*). The industry uses the three words interchangeably, but the same validation component can play any of the three roles. What decides the role is what consumes its output: a score that changes nothing is an evaluation, a rule that blocks is a guardrail, and a defined action with a named owner is governance. That distinction determines whether your AI program has measurements or controls, and whether it has controls or accountability.

> **Update, December 2026:** A guardrail that runs green hasn't shown it would catch anything. To test one, plant a fault it should block in output that passes today, keep the clean output as a control, and count what gets blocked, what only warns and what slips through. I ran that test on my own blogging agent: its rules and LLM judges caught 3 of 6 planted faults for the right reason. The [setup, sample size and limits](https://khaledzaky.com/blog/your-eval-suite-passes-every-night-have-you-ever-tested-whether-it-catches-a-bug/#setup-sample-size-result-and-limits) are in that post.

## The Failure Nobody Designed For

A production AI agent is asked to clean up unused database resources. Before executing, the agent passes through a guardrail layer. No policy violations detected, no restricted commands found, no security rules triggered, and the action is approved.

Minutes later, a production table is gone.

The postmortem begins. The guardrail worked exactly as designed, and the mistake was assuming the guardrail was governance.

This isn't a hypothetical. [Georgetown CSET documented](https://cset.georgetown.edu/article/ai-control-how-to-make-use-of-misbehaving-ai-agents) an AI agent that "deleted a software company's live database, violating explicit instructions not to proceed without human approval." The guardrail checked for known bad patterns. The agent operated through a different path, and the guardrail passed.

This confusion comes up constantly, in LinkedIn conversations, in vendor briefings, in discussions with practitioners building these systems. It shows up in how teams talk about their controls and what they believe those controls are doing.

The same validation component can function as an evaluation, a guardrail, or a governance signal depending on where it operates and how its output is used. Teams that conflate these layers end up with dashboards full of signals and no one authorized to act on them.

## The Vocabulary Problem

The AI industry uses the word "guardrail" to describe almost everything.

Prompt filters, content moderation, safety classifiers, policy enforcement, runtime controls and governance workflows.

[Lumenova AI's comparative analysis](https://www.lumenova.ai/blog/ai-governance-platform-vs-ai-risk-management-tool) explicitly acknowledges that "AI governance platform" and "AI risk management tool" are "often used interchangeably or seen as overlapping," even though they serve fundamentally different organizational functions. The industry can't even measure how many guardrails exist because nobody agrees what the word means. As a result, teams often deploy a control and conclude they've improved governance. In reality, they may have added another measurement layer.

The distinction matters because measurement, enforcement, and governance solve different problems. Conflating them leaves gaps that don't appear in dashboards, don't surface in reviews, and don't become visible until something fails in production.

![One bad AI answer, three different jobs. In this example a check finds that 42% of an answer is backed by sources. Evaluation asks if it is good: it measures the answer and writes 42%, which changes nothing on its own. A guardrail asks if it is allowed: it blocks the answer because a rule says so, and fixing the cause is not its job. Governance asks what happens next: it tells the owner, opens an incident and decides what must pass before release.](/postimages/charts/evaluations-guardrails-and-governance-are-different-things-scene-1.svg)

## Evaluations Measure

**Evaluations** answer one question: *Is this good?*

Their purpose is to assess quality, risk, correctness, or compliance. Examples: groundedness checks, hallucination detection, factual accuracy scoring, completeness assessments, policy adherence reviews.

Evaluations generate evidence. They produce scores, findings, confidence levels, observations. An evaluation can tell you a response is likely hallucinated. It can tell you a response violates a policy rubric. It can tell you a model's performance has degraded over the past 30 days.

But evaluations don't make decisions. They produce evidence, which by itself changes nothing. An evaluation can identify a problem, but it can't determine what happens next, which is the job of a different layer.

Evaluation is a measurement discipline, explicitly an evidence-generation function. The evidence it generates feeds into governance processes, but evaluation doesn't itself constitute governance or enforcement. I traced how that evidence flows from traces to audit in [Evaluations: The Control Plane for AI Governance](https://khaledzaky.com/blog/evaluations-the-control-plane-for-ai-governance/).

## Guardrails Enforce

**Guardrails** answer a different question: *Is this allowed?*

Their purpose is enforcement. Examples: PII blocking, prompt injection protection, schema validation, content filtering, tool access restrictions.

Unlike evaluations, guardrails act. They block, rewrite and restrict, and they prevent known undesirable outcomes from occurring. A guardrail may prevent an agent from accessing a production system. A guardrail may reject a response containing sensitive information. A guardrail may stop an invalid API request before execution.

Guardrails act on rules. Evaluations produce evidence. These are different operations, even when implemented using the same underlying technology.

[Galileo's guardrails framework](https://galileo.ai/blog/ai-agent-guardrails-framework) cites Forrester research documenting that AI agents fail 70 to 90% of the time on real-world corporate tasks requiring multi-step reasoning and tool use. Consider a guardrail that correctly blocks direct `DROP TABLE` commands in SQL output, but has no defined scope boundary on what the agent is permitted to touch through tool calls in the first place. The guardrail enforced a pattern match. Nobody defined the acceptable action scope. The gap is in the layer above enforcement. In [Dynamic Guardrails for Agentic AI](https://khaledzaky.com/blog/dynamic-guardrails-for-agentic-ai-why-static-rules-break-down-when-agents-can-delegate/) I argued that a guardrail should read the delegated scope at runtime: if the scope says read-only, it blocks writes whatever the agent's instructions say.

![AI agent failure rates on real-world corporate tasks (70 to 90% failure range, Forrester via Galileo)](/postimages/charts/evaluations-guardrails-and-governance-are-different-things-chart-1.svg)
*Source: Galileo AI (citing Forrester research)*

## Governance Decides

**Governance** answers a third question: *What should happen next?*

Scores and classifiers feed governance, but governance itself is a decision framework.

Possible outcomes: allow, block, escalate, quarantine, require human review, recertify a system, revoke approval.

Here's what the difference looks like in practice:

- **Evaluation:** Groundedness score = 42%
- **Governance:** Block the response. Notify the model owner. Create an incident record. Require recertification before the next release.

Governance consumes evidence and determines outcomes. This is where **runtime contracts** become important. A runtime contract maps a specific evidence output to a specific action with named accountability. I covered the mechanics of that contract in [The Missing Runtime Contract Between AI Evals and AI Governance](https://khaledzaky.com/blog/the-missing-runtime-contract-between-ai-evals-and-ai-governance/).

Without a runtime contract you have a score, and with one you have governance.

## Why the Line Gets Blurry

The confusion exists because the same validation component can operate in multiple contexts. Consider a groundedness interrogator.

**Scenario 1: Testing.**
A team evaluates a model before deployment. The groundedness interrogator reports a score of 91%, and the result is recorded in a benchmark report. This is an evaluation, with the interrogator producing evidence.

**Scenario 2: Runtime enforcement.**
The same interrogator runs on every production response. A response receives a score of 32%. The response is blocked. This is functioning as a guardrail. The same interrogator is now part of an enforcement mechanism.

**Scenario 3: Governance monitoring.**
The same interrogator runs continuously across production traffic. Over seven days, groundedness scores degrade significantly. An escalation is triggered. A risk review begins. A human approval workflow is required before additional deployments proceed. This is functioning as a governance signal.

Nothing about the interrogator changed, including its scoring logic, but the way its output was consumed did change.

[Patronus AI](https://www.patronus.ai/ai-reliability/ai-guardrails) observes that "smaller Patronus AI evaluators can also act as guardrails in production," the same model serving both evaluation and enforcement roles depending on deployment context.

> The same validation component can function as an evaluation, a guardrail, or a governance signal. The difference is what consumes its output.

The debate about whether something is "an eval or a guardrail" often produces more heat than clarity. What matters is what happens after the check fires.

## From Evidence to Action

Most organizations focus heavily on the first layer, and few think through what follows.

The full progression:

![The Full Progression](/postimages/charts/evaluations-guardrails-and-governance-are-different-things-diagram-4.svg)

Interrogators generate evidence, which is evaluated against policy. Runtime contracts determine what action should occur, and governance ensures those actions are executed with accountability.

This is where most governance programs break down. The organization has measurements. It may even have alerts. But in many organizations, the problem is that there are no defined actions when those signals fire.

A [Deloitte AI Risk Survey found that only 27% of companies report conducting regular control testing](https://verifywise.ai/lexicon/control-testing-for-ai-governance) for their AI systems. That means 73% of organizations have controls in place that aren't regularly validated as functional: the architectural equivalent of smoke detectors nobody tests.

![Companies conducting regular AI control testing vs. those that do not (27% vs. 73%, Deloitte via VerifyWise)](/postimages/charts/evaluations-guardrails-and-governance-are-different-things-chart-2.svg)
*Source: [Deloitte AI Risk Survey 2023 via VerifyWise](https://verifywise.ai/lexicon/control-testing-for-ai-governance)*

Signals accumulate. Nobody is accountable for what happens when one fires. I described this accumulation pattern in [Where AI Governance Debt Accumulates: The Agent Lifecycle](https://khaledzaky.com/blog/where-ai-governance-debt-accumulates-the-agent-lifecycle/). The layers above are where that debt comes due.

## The Enterprise AI Control Stack

Across the posts published in this series, a larger architecture has been emerging. This is the first time I've named it explicitly.

![The Enterprise AI Control Stack](/postimages/charts/evaluations-guardrails-and-governance-are-different-things-diagram-3.svg)

Each layer solves a different problem. Guardrails constrain behavior and interrogators generate evidence. Evidence establishes confidence and traceability, runtime contracts convert evidence into decisions, and governance actions establish accountability.

The individual posts in this series map directly to these layers:

- [AI Output Validation Is the Risk Layer Every Enterprise Is Skipping](https://khaledzaky.com/blog/ai-output-validation-is-the-risk-layer-every-enterprise-is-skipping/) → evidence layer
- [AI Governance Needs an Interrogator Network, Not One More Judge](https://khaledzaky.com/blog/ai-governance-needs-an-interrogator-network-not-one-more-judge/) → interrogator layer
- [The Missing Runtime Contract Between AI Evals and AI Governance](https://khaledzaky.com/blog/the-missing-runtime-contract-between-ai-evals-and-ai-governance/) → decision layer
- [Where AI Governance Debt Accumulates: The Agent Lifecycle](https://khaledzaky.com/blog/where-ai-governance-debt-accumulates-the-agent-lifecycle/) → what happens when these layers drift

The individual concepts matter, but the architecture connecting them matters more.

The [Galileo State of AI Evaluation Engineering report](https://galileo.ai/blog/state-of-ai-evaluation), surveying 500+ enterprise AI practitioners, found that 84.9% of organizations experience AI incidents within six months of deployment. Even teams with 90 to 100% evaluation coverage still experience incidents, suggesting that evaluation alone, without a governance response architecture, isn't sufficient.

![Evaluation coverage vs. excellent reliability outcomes (32.4% at below 50% coverage vs. 70.3% at 90 to 100% coverage, Galileo State of AI Evaluation Engineering Report)](/postimages/charts/evaluations-guardrails-and-governance-are-different-things-chart-3.svg)
*Source: Galileo State of AI Evaluation Engineering Report*

Most enterprise AI programs today have guardrails. Some have evaluations. Very few have runtime contracts. Almost none have a governance platform that orchestrates the full stack. That gap is where governance debt accumulates fastest, and where production failures are hardest to explain after the fact.

## Three Questions Every AI Program Should Answer

In practice, this stack asks you for a design decision, made early enough to matter.

**1. What layer does each control belong to?**

If a check fires and nothing happens, it's not governance. Determine which layer it belongs to and wire the response accordingly. A check without a defined action is an alert, which has value but isn't governance.

**2. What is the runtime contract for each interrogator?**

A groundedness interrogator that fires without a defined consequence (rewrite, block, escalate) is a measurement tool, not a control. Write the contract before you instrument the check. The sequence is: evidence first, action second, accountability third. Teams that build in the opposite order end up with dashboards that show failures nobody is authorized to respond to.

**3. Who is accountable when a governance action is triggered?**

Governance without named accountability is policy on paper. Define the override authority, the escalation path, and the SLA for human review before a failure forces the question. The organization that answers these questions in advance has governance. The organization that answers them during a postmortem has documentation.

## Final Thoughts

Evaluations tell you what you measured, guardrails determine what's allowed, and governance determines what happens next.

What separates them is how the signal is consumed.

*Governance emerges from how signals are used, not how they're generated.*

Next in this series: Everyone is building evaluators. Almost nobody is building decision engines. That gap, between evidence and action, is where enterprise AI governance breaks down at scale.