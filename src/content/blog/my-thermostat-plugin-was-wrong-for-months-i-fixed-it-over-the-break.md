---
title: "My thermostat plugin was wrong for months. I fixed it over the break."
date: 2027-01-01
author: "Khaled Zaky"
categories: ["ai", "devops"]
description: "A Homebridge Carrier plugin sent Celsius readings against Fahrenheit limits, so the thermostat tile disagreed with the Carrier app. Fixes sat unmerged for months; the author shipped one on Dec 31."

---

A couple of months ago I noticed the temperature in Apple Home was very different from the one in the Carrier app. Fahrenheit and Celsius were being mixed somewhere, and the limits were off.

I stopped trusting the tile. Out of habit I changed the temperature only in the Carrier app, an app I don't enjoy using.

The tile comes from **Homebridge**, which lets Apple Home control devices Apple doesn't support. The old plugin's own log on my system showed the cause: values of 21 and 23 rejected against a minimum of 50. Those are Celsius readings checked against a Fahrenheit limit.

I wasn't the only one. Another user's log shows Fahrenheit values of 66, 61 and 63.5 rejected against a maximum of 32.2 ([issue 645](https://github.com/grivkees/homebridge-carrier-infinity/issues/645)). Other users had written fixes, and the first had been waiting as a pull request since June.

My furnace has also shown a code 13, last winter and again this winter. It tends to appear when I change the temperature. I don't know why. It has made me treat the thermostat as set it and forget it.

On Dec 31 I shipped the fix.

## A plugin stuck on a 2025 release

I use [`homebridge-carrier-infinity`](https://github.com/grivkees/homebridge-carrier-infinity) at home. My system was up to date. I was running 1.7.1, published June 9, 2025, which npm still serves as the latest release.

The maintainer published 1.8.1 through 1.11.4 in January and February 2026 on a pre-release channel and never promoted them. When I checked on Dec 31, the default channel (`latest`) served 1.7.1 and the pre-release channel (`next`) served 1.11.4 from Feb 13, 2026. A normal Homebridge install gets 1.7.1, so Homebridge kept telling me there was nothing to update.

The public record for 2026, from the plugin's commit history:

| Date | What happened |
| --- | --- |
| Jan 30 | Plugin moves to Carrier's newer API, on the pre-release channel |
| Feb 21 | Maintainer's last commits |
| June 18 | Klaus Fechner proposes the Fahrenheit and Celsius limits fix and the token-log fix |
| Sept 15 | epaul6 proposes the temperature unit fix |
| Dec 3 | Zack Katz fixes token refresh in his own copy |

None of it was merged. The maintainer has gone quiet for long stretches before and come back, so "quiet" is the word I'd use.

![Bar chart of days from each fix to Dec 31: Fechner (proposed Jun 18) 196, epaul6 (proposed Sept 15) 107, Katz (fixed in his own copy Dec 3) 28](/postimages/charts/my-thermostat-plugin-was-wrong-for-months-i-fixed-it-over-the-break-chart-1.svg)
*Source: original repo history, my arithmetic*

My part of the story is smaller. I noticed the mismatch a couple of months ago and fell back to the Carrier app. Homebridge is something I can only work on from my home Wi-Fi, never from my phone on the go, and I hadn't made the time to dig in.

The pre-release line wouldn't have settled it either. It has its own unit bugs, which is what the open pull requests fix.

What pushed me to act was the furnace. I wanted the wall thermostat, the Carrier app and Apple Home to agree, and I wanted to rule out my own setup as a source of trouble.

## Why this week

It's the quiet part of winter. Evenings and weekends open up, and that's when the list of projects I'd like to pick up gets loud in my head.

This year I had tools that changed what one evening can hold. The thermostat fixes I needed had been written by other people months earlier and never reached a normal install.

With coding agents doing the typing and me doing the deciding and the testing, one quiet week was enough to deliver them, get them certified, and test them on my own one-zone, Celsius, heating-only system.

![The thermostat fixes I needed had been written by other people months earlier. The thermostat fixes I needed had been written by other people months earlier and never reached a normal install. Months earlier: The thermostat fixes I needed. Written by other people. Never reached a normal install. One quiet week: Deliver them. Get them certified. Test them on my own one-zone, Celsius, heating-only system. One quiet week was enough to deliver them.](/postimages/charts/my-thermostat-plugin-was-wrong-for-months-i-fixed-it-over-the-break-diagram-1.svg)

Across the public repositories, the week came to about 175 commits. That count includes merge commits and commits authored by coding agents. Two private projects are left out of every number in this post.

## The pool plugin I wrote for myself

I'm big on Siri and Apple Home, and I use Homebridge to bring in what Apple doesn't support. I also care about clean interfaces. Fair is fair, the Hayward and Carrier apps work, and we can do better.

In May I looked for a plugin for my Hayward OmniLogic pool controller and found none. So I wrote [one](https://github.com/kzaky/OmniLogic), gave it away for free, and became its first user. Version 1.0.0 went out on May 11, and then it sat at 1.0.4 from July.

Between Dec 29 and 31 it went to 1.3.0. That's 31 commits on `main`, 121 files changed and about 22,300 lines added, with 16 pull requests opened on Dec 30. Test cases went from 36 to 605.

The release adds control over the home network when Hayward's cloud is down, alerts, and a settings page. Two product calls are worth showing. Everything new ships off by default. Fire features can no longer be turned on from Apple Home, "because nobody may be watching".

1.3.0 is installed on my own Homebridge, and its settings page and pool page work against my real controller.

When I powered the controller on to test, freeze protection started the pump on a winterized pool and I had to shut the system down. With the controller off, the pool page kept showing an air temperature of 62 degrees as current, while the panel had read 33 °F. That's a known problem in my own plugin, now reproduced on my own equipment.

My pool is closed for the winter, so I can't run a pump or a heater until spring. The [changelog](https://github.com/kzaky/OmniLogic/blob/main/CHANGELOG.md) says so in plain words: the new controls were tested on a simulated controller.

## Fixing the thermostat

On Dec 31 I offered to help maintain the original plugin ([issue 648](https://github.com/grivkees/homebridge-carrier-infinity/issues/648)) and reviewed four open pull requests. The same day I published a fork I now maintain, [`homebridge-carrier-infinity-plus`](https://github.com/kzaky/homebridge-carrier-infinity-plus), so I could run the fixes at home. It's based on 1.11.4 and installs from [npm](https://www.npmjs.com/package/homebridge-carrier-infinity-plus).

The fork merges other people's work with credit. It carries Klaus Fechner's Celsius limits and token-log fixes, epaul6's unit fix, and Zack Katz's token refresh fix.

Those are [PR 640](https://github.com/grivkees/homebridge-carrier-infinity/pull/640), [PR 643](https://github.com/grivkees/homebridge-carrier-infinity/pull/643), [PR 644](https://github.com/grivkees/homebridge-carrier-infinity/pull/644) and Zack's [PR 649](https://github.com/grivkees/homebridge-carrier-infinity/pull/649). His fix addresses the recurring [sign-in failures](https://github.com/grivkees/homebridge-carrier-infinity/issues/641) reported in issue 641.

I still want those merged upstream and said so publicly. That evening I followed up on issue 648 to say the fork exists, why I needed it, and that the offer stands.

The fork adds four things of its own:

- View-only until you allow changes.
- No guessing the temperature unit.
- Setpoints outside 50 to 90 °F are refused.
- "No Response" when Carrier stops answering, in place of a stale temperature.

From first commit to a stable 1.12.0 took one afternoon. That was two betas and the stable release, all on Dec 31, about 2.5 hours by commit timestamps. The fork has 483 test cases.

I also sent small fixes elsewhere: a clearer sign-in error for Ring ([PR 1963](https://github.com/dgreif/ring/pull/1963)), keeping an API key out of the Rachio plugin's log ([PR 113](https://github.com/valiquette/homebridge-rachio-irrigation/pull/113)), and a feature request with code ready for MLflow ([issue 29694](https://github.com/mlflow/mlflow/issues/29694)).

An earlier Ring contribution, which keeps the 2FA code out of the log, [merged in May](https://github.com/dgreif/ring/pull/1746).

For the rest of the week, I kept building software for my wife's studio (the setup I described in [How I wired my software factory](https://khaledzaky.com/blog/how-i-wired-my-software-factory/)) and a household finance app.

## One review, one fix, certified

Certification took one review round, all on Dec 31. Homebridge's automatic checks passed, 48 of them. A human reviewer then asked for one change before certifying: during startup the plugin accepted a change from Apple Home and never sent it ([certification request](https://github.com/homebridge/plugins/issues/1580)).

A person reading the code found what 483 tests didn't. I shipped the fix he asked for the same afternoon as 1.12.1, with a test for that path, and the plugin was certified that day.

![483 tests passed. A person reading the code found the bug. A human reviewer caught a dropped change that 483 tests and 48 automatic checks missed. Step 1: Submitted for certification. The fork had 483 test cases. Step 2: Automatic checks passed. All 48 of Homebridge's checks. Step 3: Reviewer asked for one change. During startup the plugin accepted a change from Apple Home and never sent it. Step 4: 1.12.1 merged. The fix shipped the same afternoon. Step 5: Certified. 67 minutes from request to certified. Fix: 1.12.1 fixes the dropped change and adds a test for that path.](/postimages/charts/my-thermostat-plugin-was-wrong-for-months-i-fixed-it-over-the-break-diagram-2.svg)

| Time (Toronto) | Step |
| --- | --- |
| 3:07 PM | Submitted |
| 3:12 PM | Automatic checks passed |
| 3:17 PM | Reviewer asked for one change |
| 3:51 PM | 1.12.1 merged |
| 4:11 PM | Checks passed again |
| 4:14 PM | Certified |

That's 67 minutes from request to certified. The reviewer needed five minutes after the checks passed to find the dropped change, and the fix merged 34 minutes later.

As for how the work went, I directed coding agents and they did most of the typing. My part was the ideas, the limits ("don't touch my thermostat"), deciding what ships off by default, and reading everything before it went out under my name.

## At the thermostat

The part I couldn't hand off was the test on my own equipment. On the evening of Dec 31 I swapped the original plugin for 1.12.1 on my own Homebridge and restarted at about 5:34 PM.

Sign-in succeeded, and the existing tile, room and name survived. The setpoint, temperature, humidity and mode in Apple Home matched the Carrier app.

The plugin started view-only, as designed. Around 6:35 PM I turned on "Allow changes from HomeKit" and made three changes. They went both ways between Apple Home and the thermostat in 2 to 3 seconds.

My system is one zone, in Celsius, heating only, so that's what this proves. Fahrenheit systems, multiple zones, cooling and heat pumps haven't run on real equipment. See also: [InfinitESP](https://github.com/nebulous/infinitesp).

One warning showed up three times at the first start after the switch: a value of 32.2 against a minimum of 50. It's a candidate fix for 1.12.2.

## What is still open

The maintainer of the original plugin hasn't replied on issue 648: no reply so far. The offer to help stands.

The pool waits for spring. Until I can run a pump, a heater and the lights on real equipment, the OmniLogic controls are tested on a simulated controller only.

Code 13 is still open too. A contractor's table citing Carrier's 58SC0A instructions defines 13 as a limit, rollout or vent switch open over 3 minutes; for your own furnace, defer to your manual. It showed up last winter and this winter, around temperature changes, and I don't know the cause. It needs a technician more than a plugin.

These are personal projects on my own equipment, and the views are my own.

The next post covers the controls themselves and why I think about a thermostat the way I think about an agent with a tool call.