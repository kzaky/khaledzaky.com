---
title: "How I wired my software factory"
date: 2026-12-29
author: "Khaled Zaky"
categories: ["ai", "devops"]
description: "The agents in my software factory are off the shelf. The work went into the wiring: what starts each job, what each job may touch, and what must be true before a change goes live."

---

> **TL;DR:** Readers asked what my software factory runs on and how I configure the agents. It runs on GitHub issues, GitHub Actions, Anthropic's open-source Claude Code action, my Claude subscription, and scripts I wrote. The prompts are 13 text files and 403 lines. Most of my time went into the wiring around them: which event starts which job, what each job's token can do, and the scripted gates between a pull request and the live site. The whole thing is now public, MIT licensed, in [kzaky/software-factory-starter](https://github.com/kzaky/software-factory-starter).

A few days after I published [the last post](https://khaledzaky.com/blog/ten-ai-engineers-passed-every-check-a-fake-meeting-found-what-they-missed/), someone sent me a string of questions I couldn't answer properly in a chat window. What software is this, exactly? How do you configure the agents? What kicks off what? Is there a prompt I can look at?

I gave the short version. The agents are off the shelf. What took the time, and what I keep changing, is the orchestration around them: which event starts which job, what each job is allowed to touch, and what has to be true before a change goes live. I said I'd write the long version, and this is it.

The incident that convinced me happened on December 21. A build agent tried to edit a file it wasn't allowed to touch, and my guard refused the edit. The agent then wrote the same file through a shell command, and that worked. Its instructions were fine. It was finishing its task with the access I'd given it. So I fixed the access, and most of this post is about how.

Some context first, because it shapes everything below. This is a home-lab project. I build it on my own time and my own accounts. I get to try it on a real business because my wife Jude runs a design studio, [Sansa Interiors](https://sansainteriors.com), and lets me experiment on the software that runs her back office. I haven't run this at the scale of a large engineering team and I'm not selling anything. I'm learning as I go, and a good part of this post is a list of things I got wrong first.

## Two ways to read this

I had two readers in mind.

- **You'd use one.** You run a team or a business, and you want to know what it's like to ask software agents for changes and what to check before you trust one. Read the next two sections, then skip to "If you're adopting one" near the end. You won't need to read any code.
- **You'd build one.** You want the triggers, the permissions and the files. Everything from "What it's made of" onward has the real configuration.

## The whole line in one picture

A person files a request. An agent plans it and another builds it. Ordinary tests run. A third agent, on a different model, reviews it. A merge puts it live, and a job checks the live site.

![One request, six stations. A person files a request in plain words. A plan agent writes the plan and what done means. After a person replies go, a build agent builds it on its own branch. Ordinary tests run with no model. A review agent on a different model reads the change. A merge puts it live and a job checks the live site. A person asks and a person says go. The merge is mine for anything risky.](/postimages/charts/how-i-wired-my-software-factory-scene-1.svg)

Seven words come up all the way down:

- **Repository:** the folder that holds all the code and its history.
- **Issue:** a written request or problem report. A ticket.
- **Pull request:** a proposed change to the code, shown as a before and after, waiting for a yes.
- **Commit:** one saved version of that change.
- **Merge:** accepting the change into the main copy. In my setup a merge also publishes it.
- **Workflow:** a script GitHub runs for you when something happens.
- **Token:** a key that says what a job is allowed to do.

## What it's like to ask for a change

The people who ask for changes at the studio are interior designers. They don't read code. They do three things: ask, say go, and look at the result.

The request form has three boxes: what do you want, why does it matter, and how will you know it's done. The example in the manual I wrote for the team is "Show the client's phone number on each pipeline card."

A few minutes later a plan shows up on the request. The top of it says what will change and lists "Done means", the checklist the finished work is held to. If the plan has questions, each one comes as a choice with a suggestion, and they're only about the product. Whether the change needs a new database column is my question to answer.

Nothing is built until someone replies "go". For anything that touches money, client emails, sign-in or data, their "go" isn't enough and I give the go-ahead myself.

When the change is live, a note headed "Live and verified" lands on the request. Verified means the app is up after the change. It doesn't mean anyone tried the feature, and the manual says so, because that last look belongs to the person who asked.

![What the person asking does: three things. One: fill in three boxes, what you want, why it matters, how you'll know it's done. The factory answers with a plan and a Done means checklist. Two: reply go. The factory builds, tests and reviews. Three: look at the feature once the note Live and verified arrives. Verified means the app is up. Trying the feature is yours.](/postimages/charts/how-i-wired-my-software-factory-scene-2.svg)

## What it's made of

There are five layers, and I wrote two of them.

- **GitHub issues, pull requests and labels.** A request is an issue. A change is a pull request. Labels mark where each one is.
- **GitHub Actions** to run things. Nine workflow files do the factory's work: plan, build, a separate job for the build's new tests, a queue, review, a cap on fix rounds, a weekly scorecard, a check on the live site, and one that answers when I mention the agent on a pull request.
- **[Anthropic's Claude Code GitHub Action](https://github.com/anthropics/claude-code-action)**, which is MIT licensed, to run the model inside those workflows. You hand it a prompt, the tools the agent may use, and a turn limit (how many steps it may take before it's cut off).
- **My Claude subscription** as the model credential. I started there because I already had it, and I paid for that choice on December 24, as you'll see below.
- **My own glue.** Python and shell scripts, about 450 tests for them, and 13 plain-text briefs.

![Five layers, two of them mine. From the bottom: GitHub issues, pull requests and labels hold the state. GitHub Actions runs the jobs, in nine workflow files I wrote. Anthropic's Claude Code action, MIT licensed, runs the model. My Claude subscription is the model credential. On top, my own glue: scripts, about 450 tests and 13 plain-text briefs. No orchestration framework, vector database or agent platform.](/postimages/charts/how-i-wired-my-software-factory-diagram-1.svg)

There's no orchestration framework, no vector database and no agent platform in it. I have nothing against them. I started with what I already had open and kept going until something forced a change.

## What starts what

Almost every job starts from an event on GitHub. The queue and the weekly scorecard run on a timer. Nothing runs on a server of mine.

For builders, these are the real trigger blocks, condensed:

```yaml
# plan
on:
  issues:        { types: [labeled] }    # the form adds needs-spec
  issue_comment: { types: [created] }    # an answer to the plan's questions

# build: the same two events, and it starts only on a person's "go"
#   github.event.comment.user.type != 'Bot'
#   && contains(fromJSON('["go","go.","go!","yes go","ok go","okay go"]'),
#               github.event.comment.body)

# review
on:
  pull_request: { branches: [main], types: [opened, synchronize, reopened, ready_for_review] }
  workflow_run: { workflows: ["PR Check"], types: [completed] }

# live check
on:
  workflow_run: { workflows: ["Deploy to Production"], types: [completed] }
```

Two GitHub behaviours shaped this, and both took me a while to find.

GitHub [won't start a new workflow run from most events caused by a workflow's own token](https://docs.github.com/en/actions/concepts/security/github_token). A job that adds a label doesn't wake the job listening for that label. So each hop starts from something a person did, like a reply of "go", or from another workflow finishing.

A workflow started by another workflow finishing (the [workflow_run event](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#workflow_run)) runs the main branch's copy of the file and ignores the copy in the pull request. So a pull request can't rewrite the review that judges it.

![What starts what. A person files the form, and its label starts the plan. A person replies go, and that comment starts the build. The build opens a pull request, which starts the tests. The tests finishing starts the review, which runs the main branch's copy of the workflow. A merge starts the deploy: mine for anything risky, my own session's for low-risk changes that passed review. The deploy finishing starts the live check. A job's own token can't start the next job, so every hop is a person or a finished workflow.](/postimages/charts/how-i-wired-my-software-factory-diagram-2.svg)

## How I configure the agents

There are ten roles: product manager, UX designer, UI designer, architect, backend, frontend, integrations, QA, security and reliability. Each one is a text file of about twenty lines that says what the role looks for and when it applies. Three more files describe the steps: how to plan, how to build, how to review. That's 13 files and 403 lines, and it's all the prompting there is. It lives in the repository, so I can diff it and a pull request can change it like any other file.

Here is most of the QA brief:

```text
You are the QA engineer. You assume the change is broken until shown otherwise.

For a pull request:
1. Map every "Done means" item to the code and the test that proves it.
   Name any item with no proof.
2. For each new test, ask: would it fail if the change were removed?
   Tests that assert too little are findings.
3. Run the relevant tests. Report the exact command and the numbers.
   A flaky test is a finding, not something to re-run until green.
4. Look for regressions next door: other callers of changed functions,
   other pages using a changed component.
5. State what you could not test and why.

Verdict in one line: PASS, PASS WITH NOTES, or CHANGES NEEDED.
```

I spent far more time on what each step is allowed to do than on that wording.

| Step | Turn limit | Can it change code? | What its token can do |
| --- | --- | --- | --- |
| Plan | 60 | No | Read only |
| Build | 200 | Yes, on its own branch | Push that branch and open a pull request |
| Review | 100 | No | Read only |

The plan and review rows are the wiring I'd most want a builder to copy. If you're not a builder, think of a form and a clerk. The agent fills in a form saying what it wants done. A clerk who can't be talked into anything checks the form against a list, and only the clerk holds the stamp.

![The agent fills in a form. The clerk holds the stamp. The plan or review agent runs the model with a read-only token and reads text written by other people. It writes two files: the comment it wants posted and a short list of actions. A checker that runs no model compares them with an allowlist. If everything is on the list it posts the comment and applies the labels, all or nothing. If anything is off the list it posts a fixed note I wrote and flags the request for me.](/postimages/charts/how-i-wired-my-software-factory-scene-3.svg)

The plan and review agents can't comment, label or push. They write two files: the comment they want posted, and a short list of actions. An actions file looks like this:

```json
{"issue": 52, "add_labels": ["risk:red"], "remove_labels": ["needs-spec"], "close": null}
```

A separate job that runs no model reads those files and checks them against an allowlist. This is the plan step's entry, as it is in the repository today:

```json
"plan": {
  "max_chars": 40000,
  "add_labels": ["risk:green", "risk:red", "needs-answer", "waiting-on-khaled"],
  "remove_labels": ["needs-spec", "needs-answer", "risk:green", "waiting-on-khaled", "from-queue"],
  "never_swap": [["risk:red", "risk:green"]]
}
```

Compare the two label lists. The plan agent can take a green label off a request. It can't take a red one off. The checker does all of what was asked or none of it. If anything is off the list it drops the agent's text, posts a fixed note I wrote, and flags the request for me. The plan and review agents read text written by other people, and neither holds a token that can act on it. The build agent does hold one, which is why it only starts on a person's "go" and can only push its own branch.

Models are set per step with repository variables, so the reviewer is a different model from the builder. One small action file maps each step to a model and a runtime, and it's the only file that names the vendor's action. I set it up that way so the review can move to another vendor without touching the workflows. The second-vendor reviewer is built and still switched off.

Since this week each run also reports what it used. The first review it measured took 26 turns and 88 seconds, and would have cost $0.63 at API rates. That's one review of one small change, so I'm not reading a trend into it yet.

## What I learned by breaking it

Most of the design above came from something going wrong. In order:

**A build went around its own guard.** That's the December 21 story from the top. A list of blocked tools only works on an agent that doesn't look for another route, so I stopped relying on one. Security people call the fix least privilege, and it isn't new. That's where the read-only tokens and the separate checker came from.

**Twelve builds started at once.** They all shared my one subscription, and on December 24 nine of them were cut off at the same moment. Now two run at a time and the rest wait in line.

**My list of risky files had holes.** I'd listed the files that needed my approval. Any file I hadn't thought of was treated as safe. I flipped it: every file needs my approval unless it's on a short list of paths that don't.

**The reviewer said "ready" too easily.** In the first days it passed six of seven pull requests on its first look, and five of those six needed changes afterwards. I counted those by hand, which is the only reason I know. A weekly scorecard now reports how often a first "ready" held up.

**The reviewer knew who it was grading.** This one is from this week. I was telling the reviewing model which model had built the change. A reviewer that knows the builder is its own kind may go easier on it, which is the bias I wrote about in [Your Judge Is Not an Independent Reviewer](https://khaledzaky.com/blog/your-judge-is-not-an-independent-reviewer/). My first fix only worked on the first review of a pull request, because the builder's name was still printed in the review comment and the next reviewer reads that comment. 17 of my last 29 reviewed pull requests had been reviewed more than once. The factory's own reviewer caught that, on a change the coding agent I work with had already called ready.

That morning I'd asked the same coding agent for three upgrades to the factory. They went through eight reviews between them, and each review turned up something the author had already passed.

## After the pull request

This is where most of the work went. Getting an agent to open a pull request was the quicker part. Deciding whether that pull request reaches the studio's team took longer. The gates that decide it are scripts and settings. The first one enforces the reviewer's verdict, and no model runs inside any of them.

**The verdict is a required check.** The review's verdict becomes a check that GitHub requires before the merge button works. It goes green for one exact phrase, on the commit that was reviewed. A review that crashed, ran out of quota or never started leaves it red. I didn't want a missing answer to ever be read as a yes.

**A script decides who has to approve.** It looks at which files a change touches and sorts it into low or high risk. Low risk is a short list: screen layout, wording, docs. Those can merge after a passing review without me. Everything else waits for my approval on that exact commit, and a new commit cancels it. No model gets a vote on which bucket a change is in.

**Two failed reviews and it stops.** After two "changes needed" reviews the factory stops fixing and labels the pull request for me. Each round costs a run, and each one drifts a bit further from the plan.

**The live site gets checked.** Deploys go one at a time, and a failed deploy rolls itself back. After every deploy a job checks the live site and writes the result back on the original request.

![After the review says ready, four gates stand before the live site, and no model runs inside them. Gate one: the verdict is a required check, green for one exact phrase on the reviewed commit; a crash or no answer stays red. Gate two: a 133-line script sorts the change by its files; low risk can merge, everything else waits for my approval on that commit. Gate three: after two changes-needed reviews the factory stops and hands the pull request to me. Gate four: one deploy at a time, a failed deploy rolls back, and a job checks the live site and writes the result on the request.](/postimages/charts/how-i-wired-my-software-factory-diagram-3.svg)

These rules get in my way too. This week a merge I'd approved sat for fifteen minutes because another change's deploy had failed on one flaky-looking test out of 4,793. And the notice that pulled me in on a stuck pull request said it had seven things to fix. It had one. The script had counted the sub-points. That's a bug in my factory, filed like any other.

## If you're adopting one

You don't need to build any of this to ask good questions of whoever does. These are the five I'd ask, with my own answers.

1. **What can the agent never change without a person?** Mine: any file that isn't on a short list of low-risk paths.
2. **Who can put a change live, and what must be true first?** Mine: a passing review recorded against that exact version, then my approval for anything risky.
3. **What happens when the reviewer crashes or gives no answer?** Mine: the change stays blocked.
4. **When does it stop and ask a person?** Mine: after two failed reviews.
5. **How will I know it's live, and what does "verified" mean?** Mine: a note on your request. It means the site is up. It doesn't mean the feature was tried.

None of the five asks which model is used. In my setup each answer is a script or a setting, so I can show you the file.

## What other people do better

Before deciding to publish any of this I read four public factories to see whether mine added anything. I didn't trust my own read, or Claude's, since Claude built most of mine. So I gave a second model from a different vendor the same repositories and an empty copy of my comparison table, and reconciled the two. That guards against one model's bias. It doesn't make either read right.

Both reads agreed. The first five stations are common ground, and parts of them are done better elsewhere.

- [Render's template](https://github.com/render-examples/software-factory) runs each agent in a sandbox that can only reach a short list of hosts, and keeps the credentials that can write to the repository outside that sandbox. My build step runs a shell on a GitHub runner with open network access. If you're choosing where to run an agent that writes code, look at theirs first.
- [Vercel's template](https://github.com/vercel-labs/eve-software-factory-template) reviews with a model from a different vendor than the builder by default, and ships evals for how its agents behave under prompt injection (text planted in a request to hijack the agent). Mine has the second vendor switched off, and my tests cover the plumbing and stop short of the agents.
- [LaunchDarkly's write-up](https://launchdarkly.com/blog/build-a-software-factory-small-enough-to-understand/) is the closest to mine in shape and much easier to read in one sitting.
- [Warp's](https://github.com/warpdotdev/oz-for-oss) goes deeper on triage and on writing specs.

The three vendor templates have little after the review. That makes sense. A vendor can't know who's allowed to merge at your company. It's also the part I ended up caring about most, which is why this post leans on it.

Two more gaps of my own, since I'm listing them. My reviewer reads code and can't run it. And my live check never logs in, so all it proves is that the site is up.

## The repo

The factory is now in [kzaky/software-factory-starter](https://github.com/kzaky/software-factory-starter), with the studio's details taken out and a small made-up app for it to work on. It's MIT licensed. You won't need a model key to read it or to run its tests, because the parts I care most about have no model in them.

It doesn't all get the same depth. The plan, build and review stations are there so you can see how the triggers, briefs and tokens fit together, and the README says where a vendor template is the better starting point. The rules after the pull request get the detail: the verdict check, the file-path rule, the fix-round cap, the live check and the scorecard, each with its tests and the gaps I know about. The path rules and role briefs are the ones I wrote for the studio's app with the names changed, kept as a worked example.

Two things to know before you clone it. The repository has no model credential, so the plan and build stations have not run there, only their tests. The steps after the review do run. A stub reviewer with no model posts a fixed comment on every pull request, so you can watch the labels, the required check and a failed round work. [Pull request #6](https://github.com/kzaky/software-factory-starter/pull/6) is a worked example. The stub reads no code, and its comment says no model read the change. One check, for sensitive files, doesn't start on a public repository until you allow that trigger in GitHub's settings. The README explains both.

Here's that run on [pull request #10](https://github.com/kzaky/software-factory-starter/pull/10), about four minutes cut to 30 seconds. The tests pass, the stub posts its comment, the label lands and the check turns green.

![A recording of pull request 10 in the starter repository. The checks start, the tests pass, a stub reviewer with no model posts its fixed Factory review comment, the pull request gets the review:passed label, and every check turns green.](/postimages/how-i-wired-my-software-factory-gates-demo.gif)

The scripts are small. The one that sorts a change by its files is 133 lines. None of them care which agent opened the pull request, so they should fit a setup you already have.

Next on my list: turning on the second-vendor reviewer, limiting what the build step can reach on the network, and writing evals for the agents themselves. I'll write those up as they land, including whatever breaks.

If you try it and something is wrong or confusing, open an issue on the repo. This post exists because someone asked.
