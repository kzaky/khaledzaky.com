---
title: "Why my Homebridge plugins start in view-only mode"
date: 2027-01-01
author: "Khaled Zaky"
categories: ["ai", "security"]
description: "Why my two Homebridge plugins start view-only and refuse some actions, and why AI agents that act inside a company need the same rules."

---

> **TL;DR:** I maintain two [Homebridge](https://homebridge.io/) plugins, one for a gas furnace and one for a pool. The thermostat plugin installs in view-only mode. Both are designed to enforce hard limits and refuse some actions outright, though the pool plugin's limits are untested on a real pool. I'd want the same rules in place before an AI agent is allowed to act inside a company.

On December 31 I powered on the Hayward OmniLogic controller so I could test [my pool plugin](https://github.com/kzaky/OmniLogic). The pool is closed and winterized, and there's no water in the lines. The controller's freeze protection started the filter pump, and it wouldn't let me turn the pump off.

I shut the whole system down. A pump running dry can damage itself. This one didn't fail, and nothing was damaged.

I've bought this part before. When I first moved into the house I replaced a pool pump for $700, and the choice was $700 or no pool that season.

Opening a pool should be about using the pool, and nobody gets excited about replacing parts of it. I don't want to replace another pump next season.

While the controller was on, it never reached Hayward's cloud. My plugin's pool page kept showing an air temperature of 62 as current while the panel itself read 33 °F.

My own log from December 31 shows the plugin polled 59 times, got an answer every time, and every answer was old. I'm tracking that as [issue 67](https://github.com/kzaky/OmniLogic/issues/67).

![Plugin showed 62 °F. The panel read 33 °F.](/postimages/charts/why-my-homebridge-plugins-start-in-view-only-mode-chart-1.svg)
*Source: my own log from Dec 31, tracked in [kzaky/OmniLogic issue 67](https://github.com/kzaky/OmniLogic/issues/67)*

## What sits behind the tile

The thermostat tile in [Apple Home](https://www.apple.com/ios/home/) looks like a comfort setting. Behind it is a gas furnace. My thermostat plugin sets a mode and a temperature, which amounts to asking for heat. The furnace decides when to burn, and it has its own safety switches.

My worry is about what sits behind the setting. My furnace has shown code 13 last winter and this winter, around temperature changes. [Carrier's troubleshooting guide](https://www.shareddocs.com/hvac/docs/1009/Public/03/58-5T.pdf) lists code 13 as a **limit circuit lockout**. I don't know the cause, and a technician has to look at it.

The pool has a gas heater too. Its gas line is shut off while the pool is winterized. The furnace's gas line stays on all winter, and I have a toddler at home. With a toddler in the house, I start from safety.

As Jarvis-like as it is, and as in control as I feel from my phone, talking to these robots, the robots are operating real equipment through code paths that have bugs, and that could be dangerous.

The equipment behind this tile burns gas, so I treat a bug there as a different kind of bug. The background on the thermostat plugin is in [my first post about it](https://khaledzaky.com/blog/my-thermostat-plugin-was-wrong-for-months-i-fixed-it-over-the-break/).

## Why the thermostat plugin starts in view-only mode

I worked on MFA at AWS. Protections that could change what customers experienced started in **shadow mode**: observe, gather the numbers, and try to disprove yourself first.

Only then did the rollout widen, to more users over time. It was never a big bang, and it never went straight to 100%.

I apply the same thinking to the small systems I run at home. It's my house and my equipment, so I can take bigger risks there than I'd take with anyone else's. Even then I look first and see how it works before I let anything change.

By **view-only mode** I mean a plugin policy: the plugin reads and displays, and changes from Apple Home stay off until a switch is turned on. [homebridge-carrier-infinity-plus](https://github.com/kzaky/homebridge-carrier-infinity-plus) is view-only after install. Its setup steps say to compare Apple Home with your thermostat, and to turn on `Allow changes from HomeKit` only if the readings match.

I followed those steps on my own furnace on December 31. I installed the fork and restarted at about 5:34 PM in view-only mode, then compared the readings with the Carrier app.

I turned changes on at 6:24 PM, 50 minutes later, and made my first change after that.

Other people install this plugin too. My guess is a few hundred homes will install it. An engineer has a moral and ethical responsibility for the work and the design. This is a hobby, and I'm still putting it out there for people to use on their own equipment.

## The rules in the two plugins

These are the rules as the two READMEs state them. Only the thermostat plugin starts in view-only mode. The pool plugin's heaters and pumps are controllable from install.

The pool is closed, so I've only tested reads on the pool plugin. Its pump, heater and light controls haven't been tested on a real pool.

| Rule | Plugin | What it prevents |
|---|---|---|
| View-only until `Allow changes from HomeKit` is on | Carrier | Any change before the readings have been compared |
| No guessing between °F and °C | Carrier | A temperature handled in the wrong unit |
| Setpoints outside 50 to 90 °F (10 to 32.5 °C) are refused | Carrier | An out-of-range request reaching the thermostat |
| Tile shows "No Response" when Carrier stops answering | Carrier | An old temperature displayed as current |
| A change shows as done only once Carrier accepts it, and as failed if Carrier rejects it or doesn't answer within 8 seconds | Carrier | Apple Home reporting a change that never landed |
| Heaters stay within the controller's limits and never go above 104 °F | Pool | A heater setpoint past the controller's limit |
| Pump speed stays within the controller's limits, and the slider can't go below the slowest speed the heater needs while the heater is on | Pool | The pump running slower than the heater requires |
| Fire features can't be turned on from Apple Home or Siri, and are left out unless you enable `Fire Features, Off Only` | Pool | A fire feature lit when nobody may be watching |
| Nothing is turned on during service mode | Pool | The plugin starting equipment during service |

The READMEs also state what the plugins shouldn't be relied on for. The Carrier README says not to use the plugin as your only freeze protection, and to set that on the thermostat so it works without the internet.

The pool README says Apple Home isn't an emergency stop, and to use the controls at the equipment. It calls the service mode rule a courtesy and says it isn't a safety lock.

The pool plugin has three optional alerts, all off by default: Pump Stopped, Heater Left On and Pool Offline. There's one known gap, which is the stale reading of 62 from December 31. The Pool Offline alert wouldn't have caught it, because Hayward kept answering.

## What a reviewer caught that my tests didn't

Coding agents wrote most of the code in both plugins. I set the limits, decided what ships off by default, and read what went out.

The Carrier fork had 483 tests when I [asked Homebridge to certify it](https://github.com/homebridge/plugins/issues/1580). A human reviewer read the code and found that during startup the plugin accepted a change from Apple Home and never sent it. I fixed it the same afternoon and added a test for that path. The fix is the [1.12.1 entry in the changelog](https://github.com/kzaky/homebridge-carrier-infinity-plus/blob/main/CHANGELOG.md).

My own system showed me a second problem. On first start the fork logged a warning three times: a value of 32.2 against a minimum of 50. I saw it only because I was watching the log in view-only mode.

![A reviewer finding and a logged warning. One finding came from a code review and the other from a watched log. Code review: plugin accepted a change and never sent it. Watched log: 32.2 rejected against a minimum of 50.](/postimages/charts/why-my-homebridge-plugins-start-in-view-only-mode-diagram-1.svg)

I think about agents the same way. You build an agent for the failure modes you know of. Over time you observe the ones you didn't know of, and that's when you add the guards, guardrails, tests and evals that protect against them.

## The same rules for AI agents

Each rule in the house has an equivalent for an AI agent that acts inside a company.

- View-only first. Run the agent in shadow mode and compare what it would have done with what people did.
- The "Allow changes" switch. The agent gets the right to act only after a person grants it, one system at a time.
- Setpoint and speed limits. A hard range on what the agent can do, enforced outside the agent.
- "No Response" in place of an old reading. The agent has to know when its data is old, and stop.
- Done only when Carrier accepts. Before it reports success, the agent confirms the action landed.
- Fire features, off only. Some actions are never delegated.
- Apple Home isn't an emergency stop. The off switch lives at the system being changed, outside the agent.

When I change the furnace from Apple Home, I tap the change myself. It isn't an automation, a script or a schedule. Imagine a badly built agent that starts taking bad actions consistently and on its own. These rules have to be in place before it's allowed to act.

![My thermostat plugin watches first. An AI agent should too. The rules that guard a gas furnace plugin should be in place before an AI agent is allowed to act. Thermostat plugin: A plugin that can change a gas furnace. View-only until a switch is turned on. Refuses setpoints outside 50 to 90 °F. Off switch is at the furnace. AI agent: An agent that acts inside a company. Shadow mode before it may act. Hard limits enforced outside the agent. Off switch lives outside the agent. Watch first. Then allow changes. Some actions are never delegated.](/postimages/charts/why-my-homebridge-plugins-start-in-view-only-mode-diagram-2.svg)

## Where the comparison stops

A house and a company differ in three ways that matter for these rules. In my house a person taps each change, and an agent acts many times with nobody watching each action. At home a mistake stays in one house. My guess is a few hundred homes will install the Carrier plugin, while a company agent can repeat one wrong action across every customer it touches.

The third difference is the off switch. At home I can walk to the furnace. Many company systems have no wall unit to walk to.

## What I'd check before turning changes on

This is the list I'd run through before letting any plugin change equipment:

1. If the plugin has a view-only mode, run it that way first, and leave it there until you've watched it work.
2. Compare what Apple Home shows with the manufacturer's app and the wall unit. Turn changes on only if they match.
3. Read the log on first start. I only saw that warning because I was watching the log.
4. Keep freeze protection and schedules on the equipment. The thermostat's own freeze setting works without the internet.
5. Know where the physical off switch is, because Apple Home isn't an emergency stop.

Three things are still untested or open on my side. The pool plugin's pump, heater and light controls won't be tested on a real pool until it opens in the spring. The fix for the stale reading is still open as [issue 67](https://github.com/kzaky/OmniLogic/issues/67). Code 13 on the furnace needs a technician, and I still don't know its cause.