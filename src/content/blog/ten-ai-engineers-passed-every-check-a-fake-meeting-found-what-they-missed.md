---
title: "Ten AI Engineers Passed Every Check. A Fake Meeting Found What They Missed."
date: 2026-12-23
author: "Khaled Zaky"
categories: ["ai"]
description: "A booking fix passed every check and was never switched on. What a software factory is, why the line is the same at every company size, and the check most factories skip."

---

> **TL;DR:** My wife Jude runs [Sansa Interiors](https://www.sansainteriors.com), a Toronto interior design studio. I test what I learn about AI agents on its workflows, and I built it a software factory: ten AI engineers that plan, build and review every change to its internal software. The line they run is the same one a regulated enterprise runs; only the gates scale. Agents handle built and reviewed. The third kind of done, true in production, took a fake meeting on a Monday night.

At 7:25 on a Monday night, Jude asked me why her calendar was filling up with bookings and cancellations. I told her the agents were at work, which was only part of the story.

Earlier that day, a fix to the way clients book their first call with her studio had gone live. Agents built and tested it, a separate agent reviewed it, and I approved it. Every check passed.

It wasn't on. The fix needed one real booking to finish switching itself on, and nobody had made one.

So I had a separate assistant, outside the factory, book a fake meeting with Jude through the same page her clients use, then cancel it.

The booking switched the protection on. The cancellation found a bug no reviewer caught: nine follow-up tasks from real client calls sitting open, with no owner and no due date.

I asked her if she'd have noticed. "Not really."

## A software factory for a design studio

Jude Kamal founded [Sansa Interiors](https://www.sansainteriors.com) in 2020. It's a Toronto interior design studio with a team of designers, working on restaurants, cafes and other hospitality spaces alongside residential projects. Jude, who isn't a developer, runs the business.

I learn by building, and Jude's studio is where I get to test what I learn on real workflows. This year that led me to build the system the studio now runs on: leads, projects, tasks, proposals, invoices and follow-ups in one place. It replaced a stack of off-the-shelf tools stitched together with automations.

Every change Jude wanted went through me, and I became the bottleneck.

So I built a software factory for the studio: ten AI engineers, each with a written brief, who plan, build and review every change to that system.

The ten roles are product manager, UX designer, UI designer, architect, backend engineer, frontend engineer, integrations engineer, QA engineer, security engineer and reliability engineer. They're written briefs that one agent works through in turn, not ten machines. The builder and the reviewer always run separately.

![A design studio now has a software factory behind it. Jude asks for a change in plain words. Three stations of agents plan, build and check it, each holding a request in flight: Plan (product, UX, UI, architect), Build (backend, frontend, integrations on a copy with fake data), Check (QA, security, reliability). Khaled sits at the merge: anything touching money, clients, logins or data waits for a person to say yes. Then a check on the live site about 20 minutes later. Agents propose; a plain script with no AI does the writing.](/postimages/charts/ten-ai-engineers-passed-every-check-a-fake-meeting-found-what-they-missed-scene-1.svg)

One rule comes before anything else: the factory's agents never touch the real business. They build and test on fake data, never see a client name, fee or invoice, and have no access to the live system.

Inside the factory, they can't post a comment or move a ticket on their own. They propose. A plain script with no AI checks each proposal against a short list of allowed actions and does the writing.

## What a software factory is (she already runs one)

A **software factory** is a set of AI agents that plan, build and review every change. Think of a production line where requests go in, move through stations, clear gates and leave a written record at each one.

The agents are the workers, and the factory is the set of rules they follow.

PostHog's piece on software factories makes the case that [agents write code faster than humans can review it](https://newsletter.posthog.com/p/software-factories). LaunchDarkly argues that [full autonomy is a trap](https://launchdarkly.com/blog/entering-the-ai-software-factory-era/): a broad mandate doesn't know what you meant.

Two terms come up from here on. A **pull request** is a proposed change waiting for a yes. A **merge** is the yes: the change is accepted into the real system.

Jude already runs a line like this. Her design delivery line maps to the software line, station by station.

![She already runs a factory. Jude's design line and the software line, station by station: client brief is the request, concept is the plan, trades build is agents building on a copy, inspector is the reviewer, sign-off is the merge, and the walk-through at handover is the live check. Software needs the walk-through too.](/postimages/charts/ten-ai-engineers-passed-every-check-a-fake-meeting-found-what-they-missed-scene-4.svg)

A client brief becomes a concept. Trades build it, an inspector checks it, the client signs off, and there's a walk-through at handover. None of those stations is new to her, and the software line asks for the same things in the same order.

## How a request becomes a live change

The line runs on an ordinary issue tracker. Each request is a ticket. A few coloured labels are the switchboard: where the ticket is, who it's waiting on, and which agents may pick it up.

The ticket moves through three stations. One agent writes the plan, a builder turns it into a pull request on its own copy, and a separate reviewer returns a verdict. A "changes needed" verdict sends the work back to the builder on the same ticket.

The **risk zone** decides who may say go. Jude can start a change to how a page looks. Anything touching money, clients, logins or data waits for me.

The factory also works its own backlog. Bugs and safety fixes a designer shouldn't have to think about sit in a queue I fill, three at a time, each with its own team.

## The line is the same at every size; the gates scale

Sansa's agents run the same line a regulated enterprise runs. Ask, plan, build, check, ship. A regulated company adds legal gates on top, and the line underneath doesn't change. The honest gap: one agent reviewing another isn't separation of duties. On my line, the separation is me, at the merge.

What changes as the stakes rise is how many gates a change must pass, and how much evidence each gate leaves.

![The line stays the same. The gates scale. Four steps, each keeping every gate below it. Small business: a request in plain words, one owner decides what ships. Startup team: independent review, tests on every change. Scale-up, where Sansa is today: risk zones, automatic rollback. Regulated company: separation of duties, evidence an auditor can follow. Under every step runs the same line: ask, plan, build, check, ship.](/postimages/charts/ten-ai-engineers-passed-every-check-a-fake-meeting-found-what-they-missed-scene-2.svg)

Each step keeps every gate below it. A scale-up still needs the plain-words request. A regulated company still needs the reviewer and the tests.

The paperwork is a by-product. Request, plan, verdict, approval and release are all written down because that's how agents hand work to each other. Each record answers a question an auditor will ask.

| Record | Question it answers |
|---|---|
| Request | Who asked? |
| Plan | What was agreed? |
| Verdict | Who checked? |
| Approval | Who approved? |
| Release | What went live? |

If you work in a regulated industry, look at where those records come from. They exist because the work can't move from one agent to the next without them, so nobody has to write them up after the fact.

## Light, dim and dark factories

Factories differ in how much a human sees, from a **light** factory, where a person looks at every change, through **dim** to a **dark** one, where nobody does.

StrongDM is at the dark end. Its charter says [code must not be written or reviewed by humans](https://law.stanford.edu/2026/02/08/built-by-agents-tested-by-agents-trusted-by-whom/), and StrongDM has published [its own account of its software factory](https://discover.strongdm.com/blog/the-strongdm-software-factory-building-software-with-ai).

Stripe is at the light end. Its agents write [over a thousand changes a week, and a human reviews every one](https://stripe.dev/blog/minions-stripes-one-shot-end-to-end-coding-agents).

Augment sits between them. It [lets an agent approve low-risk changes and keeps people on the final merge for the rest](https://augmentcode.com/blog/beyond-ai-coding-agents-how-we-built-augments-software-factory).

Sansa started at the light end on purpose. The system holds client names, fees and invoices, and one person reviews the risky changes. It has since moved one notch toward dim.

## The catch: three kinds of done

A contractor installs an alarm. The inspector signs it off. It's still not armed until someone sets it.

Software has the same three states.

1. **Built.** The code exists and the tests pass. My builders usually get this far.
2. **Reviewed.** A separate agent, then a human, agree it's right. It catches real bugs. The reviewer caught one the same day. It also called work ready on first look that still needed fixes, 15 times out of 21.
3. **True in production.** No station checked this. Every gate passed and the protection still wasn't on.

![The alarm passed inspection. Nobody armed it. A change can pass every gate and still not be on; only a check after shipping proves it. Alarm signed off: A fix that is built and reviewed. Installed and inspected. Every check passed. Still not switched on. Alarm armed: A fix that is true in production. Someone set it. Needed one real booking to switch on. Proved by a check after shipping. Check after shipping, at every size. Every gate checks before shipping.](/postimages/charts/ten-ai-engineers-passed-every-check-a-fake-meeting-found-what-they-missed-diagram-1.svg)

Agents handle the first two. Their review is a first pass, and a human completes it on risky changes. The third took a fake meeting on a Monday night.

The reviewer used to be the same model as the builder. Since this week it runs a different, newer model, and every verdict names both. It's still the same family, so these are fresh eyes, not truly independent ones. I covered why that matters in [Your Judge Is Not an Independent Reviewer](https://khaledzaky.com/blog/your-judge-is-not-an-independent-reviewer/).

Two moments showed me how thin "reviewed" can be.

First, the change that made the reviewer independent couldn't be reviewed by the old reviewer, by design. Its check came back green anyway, with nothing checked. Now the factory says "the review did not run" in plain words.

Second, the agent I use to run the factory told me it missed two must-fix items "because I was relying on my own reviewer's verdict instead of reading the factory's." The verdict was on the record, which is the only reason anyone caught it.

Because every gate checks before shipping, adding more of them won't fix the third kind of done, which needs a check after shipping at every size.

The factory now posts "Live and verified" about 20 minutes after each merge. On the day the booking fix went live, it ran 19 live checks after deploys and 18 passed.

The one failure was a release the pre-release tests had stopped: one timing test failed out of 4,258. Nothing broken went live, and the check said "Not live: the deploy failed" in plain words. I count that as a gate doing its job.

The live check is honest about its limit. It never logs in, so it proves the site is up and nothing public broke, not that the change itself works.

Proving that automatically, every time, would need a safe copy of the system. I decided against one for now. It adds a monthly bill, and a copy wired to the real integrations would start syncing real email and invoices on its own.

At a studio this size, a check after release and a careful look are the cheaper gate. A regulated enterprise should make the opposite call.

## The new bottleneck is me

I used to be the bottleneck because I built every change myself. Now I'm the bottleneck because I review them. These numbers come from the factory's own scorecard, week ending Dec 22, 2026.

| Measure | Result |
|---|---|
| Changes merged in week one | 42 |
| Plan to pull request, median | 21 minutes |
| Pull request to merge (mostly my review), median | 55 minutes |
| Merge to "Live and verified", median | 20 minutes |
| Reviewer said ready on first look and no further fix was needed | 6 of 21 (29%) |
| Changes reverted so far | 0 of 51 |
| Requests Jude filed herself | 0 (her asks came through me) |

A plan becomes a pull request in 21 minutes. The live check takes 20. The 55 minutes in the middle is mostly my review.

![The agents take 21 minutes. The human takes 55. Once agents build the changes, the slowest step on the line is the human reviewing them. Step 1: Plan to pull request. 21 minutes, median. Step 2: Pull request to merge. 55 minutes, median. Mostly my review. Step 3: Merge to "Live and verified". 20 minutes, median. Fix: Low-risk changes ship on their own once every gate passes.](/postimages/charts/ten-ai-engineers-passed-every-check-a-fake-meeting-found-what-they-missed-diagram-2.svg)

The 29% line keeps me honest. The reviewer said "ready" 21 times, and 6 of those needed no further fix.

![The reviewer said ready 21 times. 6 held up. The reviewer's "ready" needed no further fix only 6 times in 21, so risky changes still wait for a human. Reviewer said "ready": 6 of 21 needed no further fix. Risky changes still wait for a human. Money, clients, logins or data.](/postimages/charts/ten-ai-engineers-passed-every-check-a-fake-meeting-found-what-they-missed-diagram-3.svg)

The last line is the uncomfortable one. Much of the backlog started as Jude's asks, from her tools and the way her studio works, but every one reached the factory through me. An issue tracker is a new interface for her. The app now has a one-click "Request a change" link, and an email-to-request flow is the next thing I want to test. The factory is ready for her to file directly, and she hasn't got into the habit yet.

## Moving up the staircase, on evidence

In week one, every change waited for my click. In week two, low-risk changes started shipping on their own once every gate passes: how a page looks, what a label says, docs and tests.

Risky ones still wait for me to merge them, because 15 of 21 "ready" verdicts still needed a fix. Risky means anything touching money, clients, logins or data.

The step up is calculated, and calculated means written down. The rule I set, and am wiring into the factory: one revert, one failed live check or one incident on a green change, and everything waits for me again until I've read why.

The numbers allowed it: 0 reverts in 51 changes, and 18 of 19 live checks passed; the one failure was a blocked deploy. One number I don't lean on alone: a revert count would never have caught nine follow-ups sitting with no owner. Neither would the automated live check; it never logs in. A real booking caught them.

The gates didn't get weaker. They got good enough that I could stop standing at one of them.

## Build your own: the minimum viable factory

The minimum viable factory has six pieces.

1. A request in plain words.
2. A plan before any work, with a "done means" list the asker agrees to.
3. A builder working on its own copy. Never live, never real data.
4. A separate reviewer, told to assume the work is broken.
5. One human who decides what ships, and which kinds of change have earned the right to ship without them.
6. A check on the live system after every release.

Add gates as the stakes rise. A solo founder with bank-grade gates ships nothing.

Here's the reference architecture, in six vendor-neutral layers, for you to take, relabel and make your own.

![A software factory in six layers, vendor-neutral. 1 Intake: requests in plain words, with what done means. 2 Orchestration: labels on each ticket, a queue of three. 3 Agent roles: written briefs to plan, build and check. 4 Guardrails: allowed-actions script, risk zones, separate reviewer. 5 Release: a person merges risky work, low-risk ships, rollback. 6 Verification and evidence: live check after release, scorecard, written record. The sixth layer is the one that caught my bug.](/postimages/charts/ten-ai-engineers-passed-every-check-a-fake-meeting-found-what-they-missed-scene-3.svg)

## What I changed

I gave the factory its first gaps as requests to itself: a check after every release, a reviewer on a different model, a cap on fix rounds, and the scorecard. All four shipped within a day.

The bug from the fake meeting went into the factory that night as a normal request. The plan came back in minutes with a suggested owner for the follow-ups: whoever the client booked the call with. I asked Jude. "For sure." It shipped the same night.