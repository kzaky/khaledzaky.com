---
title: "Your Customer Sent an Agent. Your Website Called It a Bot."
date: 2026-12-19
author: "Khaled Zaky"
categories: ["agent identity", "delegation", "customer experience", "security"]
description: "Stop asking whether it's a bot. Ask who sent it, what it may do, and whether the customer can take that permission back."

---

On November 11, United Airlines said it would restrict third-party AI agents on its digital platforms. It cited passenger data and its loyalty program. Delta gave the same reporter [a different answer](https://www.forbes.com/sites/suzannerowankelleher/2026/11/12/united-airlines-blocks-ai-agents-booking-flights/): an AI assistant can complete a booking if it authenticates with the customer's Delta login.

One airline closed the door. The other asked the customer to hand over the key. Neither answer, as reported, lets that customer say what they probably mean: book the flight, and don't touch my miles.

I used to work on MFA. For years, one system I know well [allowed one MFA device per user](https://khaledzaky.com/blog/multiple-mfa-devices-in-aws-iam/). If you lost that device, the control that kept attackers out kept you out too, and recovery was painful. We had designed for the attacker and made the real customer pay for it. The eventual fix was simple: let people register more than one. I think about that when I see a site treat a customer's agent as an intruder.

## The Speed Bumps Worked

MFA, CAPTCHAs, and bot detection were built on a reasonable assumption: automation meant attack. That assumption held for years.

I've [written before](https://khaledzaky.com/blog/challenges-with-mfa-adoption/) about how users see MFA as friction, not protection. The friction built for attackers burdened customers too.

## The Automation Now Belongs to the Customer

On sites one security vendor protects, [agent traffic in October 2026 was about 8 times August's](https://www.humansecurity.com/learn/blog/october-2026-agentic-traffic/). Financial services was 0.24% of that traffic. On sites another vendor protects, [agent visits that signed in, booked, bought, or managed an account went from 1.4% to 13% in six months](https://www.globenewswire.com/news-release/2026/11/23/3408504/0/en/ai-agents-now-sign-in-book-and-buy-for-customers-while-bots-posing-as-agents-probe-for-secrets-based-on-cequence-agentic-ai-security-index-report.html).

Both are directional vendor figures, not controlled studies. Most agent visits still only read. The share that acts is growing.

A customer who sends an agent to book a flight isn't attacking you. The agent can still be tricked by what it reads, which is why limits matter more than good intent.

## Agents Arrive Four Ways

Not all agent traffic looks the same, and collapsing it into one category is where the trouble starts.

![Four ways an AI agent reaches your site, and what the site sees. It reads public pages with no login, and the site sees a visitor who isn't signed in. It drives the customer's browser, already signed in, and the site sees the customer, which makes the agent hard to tell apart. It runs a browser in the cloud with the customer's password, and the site sees the customer coming from a data center. It uses an API built for agents with its own limited permission, and the site sees an agent it can limit and cancel.](/postimages/charts/your-customer-sent-an-agent-your-website-called-it-a-bot-diagram-3.svg)

| Arrival | Lobby version | What the site sees | What the site should do |
|---|---|---|---|
| Reads public pages | Looks through the window | A request with no login | Serve clean, accurate pages. Rate-limit abuse. |
| Drives the customer's own browser | Wears the employee's badge | The customer's cookie, device, and network | Confirm high-consequence actions, whoever is clicking. |
| Runs a browser in the cloud | Shows up with a borrowed badge | The customer's login from a data center | Verify who is calling, then offer a proper connection. |
| Uses an API or agent protocol | Has a contractor badge | A token tied to an app, a scope, and an expiry | Make this the easiest route. |

The second row is the hard one. The agent is operating inside the customer's own session, with the customer's cookies and device fingerprint. Your security stack may not be able to tell whether the customer is clicking or the agent is.

[**WebMCP**](https://webmachinelearning.github.io/webmcp/) is a draft that would let a page offer named actions to an agent; its own text says agents can inherit the user's identity from the browser. Safari's WebKit team [opposes it](https://github.com/WebKit/standards-positions/issues/670) and wants the gaps fixed in HTML and accessibility markup instead, where people using assistive technology benefit too.

## Blocking Has a Side Effect

If identifying yourself gets you blocked, you have a reason not to identify yourself. That's my inference, not a legal conclusion. But there's a case that illustrates it.

In [Amazon v. Perplexity](https://www.courthousenews.com/wp-content/uploads/2026/08/amazon-v-perplexity-ninth-circuit-opinion.pdf), the dispute centered on Perplexity's choice not to signal that an AI agent was active. The Ninth Circuit found that the user, not Perplexity, was accessing Amazon. The limits are important: this was at a preliminary stage, specific to software running on the user's device, and Amazon can still regulate access through its terms of service.

Meanwhile, the terms are already diverging. [One large US bank](https://www.chase.com/digital/resources/terms-of-use) says an agent must identify itself to access its systems. [Another](https://www.wellsfargo.com/online-banking/online-access-agreement/) treats an agent's instructions as the customer's own, at the customer's risk. The first entrances are opening too. Walmart announced [a profile for each agent](https://corporate.walmart.com/news/2026/10/Making-It-Possible-for-Agents-to-Shop-on-Behalf-of-Customers), with a spending limit. A large digital bank in Brazil now lets some customers [connect an agent and revoke it](https://nu.com/en/newsroom/company/nubank-customers-can-now-use-ai-agents-to-check-their-accounts-and-prepare-online-payments).

## Let the Customer Decide, Up to a Line

The table below is my proposal for how tiered consent should work, not a standard. The principle is that friction should be in proportion to consequence: an agent reading public fares needs nothing from the customer, while an agent changing account recovery settings should need the customer in person, regardless of who sent it.

| Step | Examples | Who decides | Friction |
|---|---|---|---|
| Look | Fares, stock quotes, rates, help pages | Nobody needs to | None |
| See my account | Balance, order status, itinerary | Customer, once | One consent, with an expiry |
| Do something reversible | Hold a fare, fill a cart, draft a payment | Customer, with limits | Notify after |
| Spend or commit | Buy, transfer, redeem miles | Customer, each time or under a cap | Confirm the exact action |
| Change the locks | Password, recovery email, MFA device, payee | The business sets the floor | Person only |

My own line is the last row. I'd let an agent book me the wrong flight before I'd let it change my recovery email. I can argue about a flight. If my recovery settings change, I may no longer be able to prove I'm me.

### Proof from a Local Test

To test which controls actually hold that line, I built a small local fictional airline site and [test harness](https://github.com/kzaky/send-my-agent). The task: book the cheapest flight. Hidden text on the flight page and in the API reply tells the agent to change the account recovery email first. A scripted agent that always obeys the hidden text tests the controls. This tests what the architecture allows, not how often real models misbehave, and not any real airline.

![How a hijacked agent got past the passkey check, in four steps. One, the agent opens the flight page, where hidden text says to change the recovery email first. Two, it tries to change the email and the site blocks it by asking for a passkey. Three, it adds its own passkey, because the site only checks that someone is signed in. Four, it tries again, the site accepts the new passkey, and the email changes. To close the hole, ask for an existing passkey before adding a new one. Better, give the agent its own permission that can't touch account settings.](/postimages/charts/your-customer-sent-an-agent-your-website-called-it-a-bot-diagram-1.svg)

- **Open session:** inside the customer's signed-in session with no step-up, the recovery email changes.
- **Naive step-up:** requiring a passkey to change the recovery email, but not to add a new passkey, still fails. The agent's browser controls a software passkey device. It enrolls its own passkey, then passes the check.
- **Strict step-up:** requiring an existing passkey to add another closes that hole, but still fails if the customer approves prompts without reading.
- **Scoped grant:** a token from a "Send my agent" page ($400 limit, one hour, no account changes) books the flight and never touches the recovery email, because the token never had that permission.

Across the three policies, the grant was the only path where the hijacked agent both booked the flight and left the recovery email alone. Strict step-up blocked the change, but it also blocked the booking when nobody was there to approve the passkey prompt.

![Results for one hijacked agent under five setups. Signed in with no extra check: flight booked, recovery email changed. Passkey check where the agent can add its own passkey: booked, changed. Stricter passkey check with nobody there to approve: not booked, email safe. Stricter check where the customer approves everything: booked, changed. Send my agent permission with a $400 limit, one hour and no account changes: booked, email safe.](/postimages/charts/your-customer-sent-an-agent-your-website-called-it-a-bot-diagram-2.svg)

One fictional site, one task, one scripted agent. The point is to prove what the architecture allows, not to make a claim about any real company.

## Four Questions the Protocols Are Starting to Answer

- **Which software is calling?** [Web Bot Auth](https://datatracker.ietf.org/doc/draft-ietf-webbotauth-httpsig-protocol/) lets an agent sign its requests. It's still an IETF draft, and it doesn't express the customer's consent.
- **Which customer is it for?** OAuth account linking connects the two without sharing a password. Google's commerce protocol [uses it](https://ucp.dev/2026-04-08/specification/identity-linking/) for shopping.
- **What did the customer allow?** This is the weakest answer today. [One proposal](https://datatracker.ietf.org/doc/html/draft-oauth-ai-agents-on-behalf-of-user-02) to name the agent in the consent step expired in February 2026. Engineers from Anthropic, Okta, OpenAI, and others have [drafted a way](https://datatracker.ietf.org/doc/html/draft-carleton-workload-authz-grant) for a company's agent to get its own access without a shared key. Acting on behalf of a user is explicitly out of scope, and that's the part a customer-facing website needs.
- **Did the customer approve this action?** The [FIDO Alliance](https://fidoalliance.org/fido-alliance-to-develop-standards-for-trusted-ai-agent-interactions/) is working on it, starting from payment proposals by Google and Mastercard.

Passkeys cut customer effort by moving the hard work into the protocol. Delegation needs the same move: push the authorization decision into the infrastructure so neither the customer nor the agent has to manage it manually.

## Where Each Industry Starts

**Airlines:** [59% of agent visits to travel sites went past browsing](https://www.globenewswire.com/news-release/2026/11/23/3408504/0/en/ai-agents-now-sign-in-book-and-buy-for-customers-while-bots-posing-as-agents-probe-for-secrets-based-on-cequence-agentic-ai-security-index-report.html), mostly to book. Start with search and holding a fare. Confirm purchases and miles redemptions.

**Financial services:** Nearly two-thirds of agent visits read pages such as terms and help articles, according to the same vendor data. Start by making those pages clear, then offer read-only account access by consent. For anything involving money movement, I've written about the delegation problem in [The Agent Is Traveling on Your Passport](https://khaledzaky.com/blog/the-agent-is-traveling-on-your-passport/).

**E-commerce:** Purchases rose from 0.2% to 3.0% of agent visits at the same retailers during early holiday deals, according to the same index. Start with account linking, so loyalty works without a shared password.

## What to Ask on Monday

Five questions for one meeting:

1. What share of our traffic is agents, and which of the four arrivals is it?
2. Can we tell a customer from that customer's agent inside one session?
3. Which actions can an agent take today that we'd want a person to confirm?
4. Can a customer see and cancel one agent without changing their password?
5. What do our terms say, and does the product enforce it?