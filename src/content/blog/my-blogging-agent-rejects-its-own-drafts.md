---
title: "My Blogging Agent Rejects Its Own Drafts. Here's What 10 Months of Logs Show."
date: 2026-12-08
author: "Khaled Zaky"
categories: ["ai", "platform-engineering"]
description: "In February I wrote that my blog agent cost three cents a post. The bill says $2.57. I went back through 10 months of logs, billing and commits to correct what I published about it."

---

> **TL;DR:** In February I described the agent that helps me publish this blog and said it cost about three cents a post. My Bedrock bill for February to November is $100.24 across 39 posts, about $2.57 each. More than half of all runs failed, and most of the recent failures are a release gate stopping a bad draft before it reaches me. My citation quality score fell from 98% to 29%, largely because it had been counting links the agent swapped as passes. I've added corrections to the two older posts.

## The Night My Agent Refused to Send Me My Own Post

At 11:18 PM on October 27, my blogging agent failed a run. The error read: `Pre-HITL validation failed for 'The Agent Is Traveling on Your Passport': Placeholder text found`. HITL means human in the loop, the step where a draft lands in my inbox for approval. The agent had left a placeholder in the draft, and a rule I wrote stopped the pipeline before the draft reached me.

A retry started 25 seconds later. That run passed, I approved it the next morning, and [the post](https://khaledzaky.com/blog/the-agent-is-traveling-on-your-passport) went live on October 28.

That failure sent me back to what I'd published about this system. In February I wrote [a post describing the agent](https://khaledzaky.com/blog/i-built-an-ai-agent-that-writes-for-my-blog). Most of the numbers in it are now wrong. This post corrects the record from the logs, billing data and commit history of my own AWS account and [repo](https://github.com/kzaky/khaledzaky.com), read on December 2.

## What I Told You in February, and What Runs Today

The system I described in February has been replaced piece by piece. Here's the difference.

| | February post | Deployed today |
| --- | --- | --- |
| Functions | 7 | 11 |
| Pipeline | Research, Draft, Chart, Notify | Research, Draft, Verify, Evaluate, Chart, Review, Publish |
| Drafting model | Claude 3.5 Sonnet v2 | Claude Opus 4.6 |
| Other models | None | Sonnet 4.6, Haiku 4.5, and judge models from other vendors |
| Web research | None, citations came from model memory | Tavily search plus Perplexity, run in parallel |
| Checks before I see a draft | None | Citation verification, a five-seat review panel and a release gate |
| Automated tests | None | About 890 |
| Stated cost per post | $0.03 | $2.57 |

The pipeline now has three places where a draft can be stopped or sent back before I spend time on it.

![Flow diagram of the pipeline from top to bottom: research, draft, verify citations, evaluate with five review seats, charts, release gate, my review, publish. Three side branches show where a draft is stopped. A blocking finding in evaluation triggers one repair pass, then the findings go to me. A release gate failure for placeholders, dashes or an extra top-level heading stops the run with no review email. In my review I can send the draft back to the draft step or reject it.](/postimages/charts/my-blogging-agent-rejects-its-own-drafts-diagram-1.svg)

## The Three-Cent Claim Was Wrong

In February I wrote that a post cost about $0.03 in model spend. From February through November, my Amazon Bedrock bill for Claude and the judge models came to $100.24.

![Bar chart comparing model cost per published post. The February post said $0.03. The Bedrock bill for February to November works out to $2.57.](/postimages/charts/my-blogging-agent-rejects-its-own-drafts-chart-1.svg)

I started 116 pipeline runs in that period and published 39 posts through the agent. That's $0.86 a run and $2.57 a published post.

The $0.03 figure assumed two model calls per post. A run today makes many more, across three Claude tiers and a review panel. The bigger gap comes from runs that never became posts: rejected drafts, failed runs, and end-to-end tests I run against production.

Two caveats. This is account-level billing, so treat $2.57 as a ceiling. And August supports the attribution: I published nothing that month and the Bedrock line was zero.

$2.57 is still cheap for a researched, cited draft. My mistake was publishing a unit cost from a design estimate and never checking it against the bill.

## More Than Half My Runs Failed, and Most of That Is by Design

Since February, 63 of 116 runs ended in failure. That's 54%. Read alone, that number says the pipeline is broken.

AWS Step Functions is the service that sequences the pipeline. My account holds run history back to September 4. In that window I had 23 runs and 6 failures, and all six have a recorded cause.

| Cause | Failures | What happened |
| --- | --- | --- |
| Release gate blocked the draft | 4 | Placeholder text left in (2), dashes my style rules forbid (1), a duplicate top-level heading (1) |
| Payload size limit | 2 | A stage returned more data than Step Functions passes between steps |

Four of the six are the gate doing its job. A draft with a known defect is stopped before it costs me review time. Engineers call this failing closed: when a check can't pass, the system stops and doesn't carry on with bad output.

The two payload failures were a real bug, both on September 21. I fixed it by [moving stage outputs into storage and passing only references](https://github.com/kzaky/khaledzaky.com/commit/9d1c273). It hasn't come back.

Nine of those 23 runs were tests, and tests produced three of the six failures. So the 54% figure mixes real drafts with me deliberately trying to break things. I can't diagnose the 57 older failures, because the history is gone.

## Two Positions I Reversed

**Opus.** In February I rejected Opus as overkill and Haiku as too terse, and ran everything on one Sonnet model. On April 25 I moved the two heaviest writing passes, research synthesis and the full draft, to Opus 4.7. A month later that model returned access denied and I fell back to an older Opus. Today Opus 4.6 writes both passes, Sonnet 4.6 handles verification and evaluation, and Haiku 4.5 runs the cheap checks.

I also got my own configuration wrong twice. Five days after the February post, I found [two functions were running Claude 3 Haiku](https://khaledzaky.com/blog/upgrading-the-blog-agent-sonnet-4-6-and-real-citations) because of a manual override I'd forgotten. It happened again in April. The research function was back on Claude 3 Haiku, and its planning step had failed silently on every run.

**Claude grading Claude.** In July I argued that [a judge from the same model family isn't an independent reviewer](https://khaledzaky.com/blog/your-judge-is-not-an-independent-reviewer). My own agent was doing exactly that. In September I added [a five-seat review panel](https://github.com/kzaky/khaledzaky.com/commit/c99dcce) between verification and charts.

| Seat | What it checks | Can it block? |
| --- | --- | --- |
| Fact checker | Claims that go beyond the research and citation results | Yes |
| Author intent | My full submission against the full draft | Yes, below a score of 5 out of 10 |
| Target reader | Whether a platform or security engineer can follow it | Advisory |
| Skeptical expert | Overreach, missing counter-cases, vendor framing | Advisory |
| Voice fidelity | The draft against three posts I wrote before the agent existed | Advisory |

The three advisory seats run on a model from another vendor, so the family that wrote the draft doesn't grade its own voice. The setting is a priority list tried in order: DeepSeek v3.2, Llama 4 Maverick, Mistral Large 3, then GPT-OSS 20B. The two blocking seats still run on Claude, so the fix is partial.

Building the voice seat produced a number about my own writing. Of the 18 posts I wrote before the agent, 17 end in plain prose. Of 34 agent-era posts, 26 end on an italic one-liner, and 41% contain a rule-of-three list. Those are machine habits, and they went out under my name for months.

## What I Do With the Drafts That Reach Me

About one review decision in three is an approval. Since April the pipeline has logged every decision I make on a draft.

![Bar chart of 58 review decisions since April 2026: 21 approved, 24 sent back for revision, 13 rejected.](/postimages/charts/my-blogging-agent-rejects-its-own-drafts-chart-2.svg)

The 21 approvals match the 21 posts the agent published since April, which is how I know the counter is right.

Approval doesn't end the work. I approved [my November 28 post](https://khaledzaky.com/blog/the-agent-stayed-in-scope-my-definition-of-scope-didnt) and then made four rounds of fixes to the published file. I restored links and repaired tables. I removed phrasing that didn't sound like me. I corrected a claim about a vendor benchmark that overstated what it covered, and I tightened claims about my own experiment.

Each fix is now a regression case in the repo, a saved before-and-after pair that future changes are tested against. I labelled three of the four as not detectable by the gate. A rule can catch a dash or a placeholder. It can't catch a sentence that claims slightly more than the source supports. I still do that part by hand.

## The Quality Score That Flattered Me

My citation quality score fell from 98% in April to 29% in November, and the drop is the most useful result in this post.

In April I [added a metric](https://khaledzaky.com/blog/practicing-what-i-preach-what-i-added-and-skipped-when-auditing-my-own-blogging-agent) to track whether cited links support the claims attached to them.

![Bar chart of the average citation score per 30-day window in 2026. From April 1: 98%. From May 1: 88%. From May 31: 81%. From June 30: 91%. From August 29: 84%. From September 28: 69%. From October 28: 34%. From November 27: 29%. The window from July 30 has no runs.](/postimages/charts/my-blogging-agent-rejects-its-own-drafts-chart-3.svg)

The last two windows hold only five runs, so read them as a direction and not a rate.

The largest cause is a change in what the score counts. The formula counted a link as good if it passed or if the agent had auto-repaired it by swapping in a different URL. On October 24 I [turned off the swapping](https://github.com/kzaky/khaledzaky.com/commit/34461ed). The agent now suggests a replacement and leaves my post alone.

I made that change after finding a bad swap. The agent had replaced a link to a model's documentation with an unrelated page, then removed the claims the original link supported. That swap counted as a repaired citation and raised the score.

So for six months the number partly measured how often the agent edited my sources, and I read it as how good my sources were. My fixed test draft averaged 69% on October 27 and 29% on November 4, after the new version was deployed. I haven't attributed the rest of the decline, including the smaller dip in September.

The score did catch one real failure, and I published through it. My November 28 draft reached the pipeline with every link wrapped in a Gmail redirect. The metric logged 0%, and the post went out with 20 redirect links that I restored by hand the same day. I've since changed the intake step to unwrap those links, and the gate now rejects any that remain. The metric had one more flaw: it also logged 0% when no link was checked, so the number couldn't separate the two cases. I've fixed that in the code alongside this post.

## What's Still Not Done

Five items remain open.

- **Revision memory.** In February I said revisions would carry all prior feedback. A revision still sees only the previous draft and my latest note.
- **Chart parsing.** The chart step is still rule-based. I planned to add a model pass for ambiguous data and haven't.
- **Run history.** My account holds execution detail back to early September only. The 57 failures before that can't be explained.
- **Partial independence.** The fact checker and the intent check still run on the same model family that writes the draft.
- **Model upgrade.** The code is ready for the next Claude generation. My AWS account's quota for those models is zero. AWS declined my increase requests, and I have a billing case open.

## What I'd Tell a Team Building the Same Thing

I write a lot about how organizations evaluate and govern AI agents, and this small system still repeated mistakes I warn about.

1. **Check published numbers against the bill.** My cost claim came from a design estimate and stayed wrong for 10 months.
2. **Read the deployed configuration, not the template.** Twice the model in production was not the model I believed was running.
3. **Know what a quality metric counts.** Mine rewarded the agent for changing my citations.
4. **Count gate failures separately from system failures.** A blocked draft and a crashed run are different events, and one failure rate hides both.

The February and April posts now carry dated corrections that link here. If you run an agent with a human review step, I'd like to know what your first-pass approval rate is, and whether you measure it at all.
