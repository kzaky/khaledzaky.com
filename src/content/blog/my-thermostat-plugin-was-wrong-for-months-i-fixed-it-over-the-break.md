---
title: "How I fixed my Carrier Infinity Homebridge plugin over the winter break"
date: 2027-01-01
author: "Khaled Zaky"
categories: ["ai", "devops"]
description: "My Carrier Infinity thermostat showed wrong temperatures in Apple Home. I shipped the unmerged fixes in a Homebridge fork and got it certified on Dec 31."

---

> **TL;DR:** `homebridge-carrier-infinity`, the Homebridge plugin behind my Carrier Infinity thermostat, showed temperatures in Apple Home that didn't match the Carrier app. Other users had written fixes, some of them months earlier, and a normal install never got them. Over one quiet week I shipped them in a fork, `homebridge-carrier-infinity-plus`, got it certified by Homebridge, and tested it on my own furnace. I also took `homebridge-omnilogic-pool`, the pool plugin I wrote, from 1.0.4 to 1.3.0.

A couple of months ago I noticed the temperature in [Apple Home](https://www.apple.com/ios/home/) was very different from the one in the Carrier app. Fahrenheit and Celsius were being mixed somewhere, and the limits were off.

After that I didn't trust the tile in Apple Home. Out of habit I only changed the temperature in the Carrier app, which I don't enjoy using.

The tile comes from [**Homebridge**](https://homebridge.io/), which lets Apple Home control devices Apple doesn't support. The old plugin's own log on my system showed the cause: values of 21 and 23 rejected against a minimum of 50. Those are Celsius readings checked against a Fahrenheit limit.

Other people had the same problem. Another user's log shows Fahrenheit values of 66, 61 and 63.5 rejected against a maximum of 32.2 ([issue 645](https://github.com/grivkees/homebridge-carrier-infinity/issues/645)). Other users had written fixes, and the first had been waiting as a pull request since June.

My furnace has also shown a code 13, last winter and again this winter. It tends to appear when I change the temperature. I don't know why. It has made me treat the thermostat as set it and forget it.

I shipped a fix for the plugin on Dec 31. This post covers what I did that week and what I still haven't tested.

## The plugin was stuck on a 2025 release

I use [`homebridge-carrier-infinity`](https://github.com/grivkees/homebridge-carrier-infinity) at home. My system was up to date. I was running 1.7.1, published June 9, 2025, which npm still serves as the latest release.

The maintainer published 1.8.1 through 1.11.4 in January and February 2026 on a pre-release channel and never promoted them. When I checked on Dec 31, the default channel (`latest`) served 1.7.1 and the pre-release channel (`next`) served 1.11.4 from Feb 13, 2026. A normal Homebridge install gets 1.7.1, so Homebridge kept telling me there was nothing to update.

![Where the fixes got stuck. Until Dec 31: fixes written by other users, dated Jun 18, Sep 15 and Dec 3, were never merged. The maintainer's newer versions, 1.8.1 to 1.11.4, sat on npm's pre-release channel and were never promoted. npm's default release was still 1.7.1 from June 2025, so Homebridge installed it and said it was up to date, and my thermostat tile showed temperatures that didn't match the Carrier app. From Dec 31: the fork, 1.11.4 plus those fixes, is a default release. Homebridge installs it and certified it the same day, and my thermostat tile matches the Carrier app.](/postimages/charts/my-thermostat-plugin-was-wrong-for-months-i-fixed-it-over-the-break-scene-1.svg)

The public record for 2026, from the plugin's commit history:

![2026 for the Carrier plugin, from the original repository's commit history and npm. Jan 30: the plugin moves to Carrier's newer API, pre-release only. Feb 21: the maintainer's last commits. No merges or releases from then until Dec 31. Jun 18: Klaus Fechner proposes two fixes, for unit limits and the token log. Sep 15: epaul6 proposes the temperature unit fix. Dec 3: Zack Katz fixes token refresh in his own copy. Dec 31: the fork is published with these fixes, and certified.](/postimages/charts/my-thermostat-plugin-was-wrong-for-months-i-fixed-it-over-the-break-scene-2.svg)

None of it was merged. The maintainer has gone quiet for long stretches before and come back.

I noticed the mismatch a couple of months ago and fell back to the Carrier app. Homebridge is something I can only work on from my home Wi-Fi, never from my phone on the go, and I hadn't made the time to dig in.

The pre-release line wouldn't have settled it either. It has its own unit bugs, which some of the open pull requests fix.

I finally acted because of the furnace. I wanted the wall thermostat, the Carrier app and Apple Home to agree, and I wanted to rule out my own setup as a source of trouble.

## Why now

It's the quiet part of winter. Evenings and weekends open up, and that's when I start thinking about which projects I'd like to pick up.

This year I also had coding agents, and they changed how much I can get done in an evening. The thermostat fixes I needed had been written by other people, some of them months earlier, and never reached a normal install.

The agents did most of the typing. I made the decisions and did the testing. In one week I shipped those fixes in a fork, got it certified, and tested it on my own system, which is one zone, in Celsius, heating only.

Across the public repositories, the week came to about 175 commits. That count includes merge commits and commits authored by coding agents.

## My pool plugin

I'm big on [Siri](https://www.apple.com/siri/) and Apple Home, and I use Homebridge to bring in what Apple doesn't support. I also care about clean interfaces. Fair is fair, the Hayward and Carrier apps work, and we can do better.

In May I looked for a plugin for my [Hayward OmniLogic](https://ca.hayward.com/omnilogic-pool-spa-and-backyard-automation-system-hlbase.html) pool controller and found none. So I wrote [`homebridge-omnilogic-pool`](https://github.com/homebridge-plugins/homebridge-omnilogic-pool) ([npm](https://www.npmjs.com/package/@homebridge-plugins/homebridge-omnilogic-pool)), gave it away for free, and became its first user. Version 1.0.0 went out on May 11, and then it sat at 1.0.4 from July.

Between Dec 29 and 31 it went to 1.3.0. That's 31 commits on `main`, 121 files changed and about 22,300 lines added, with 16 pull requests opened on Dec 30. Test cases went from 36 to 605.

The release adds control over the home network when Hayward's cloud is down, alerts, and a settings page. I made two decisions I want to point out. Everything new ships off by default. Fire features can no longer be turned on from Apple Home, "because nobody may be watching".

1.3.0 is installed on my own Homebridge, and its settings page and pool page work against my real controller.

When I powered the controller on to test, freeze protection started the pump on a winterized pool and I had to shut the system down. With the controller off, the pool page kept showing an air temperature of 62 degrees as current, while the panel had read 33 °F. That's a known problem in my plugin, and now I've seen it on my own equipment.

My pool is closed for the winter, so I can't run a pump or a heater until spring. The [changelog](https://github.com/homebridge-plugins/homebridge-omnilogic-pool/blob/main/CHANGELOG.md) says so in plain words: the new controls were tested on a simulated controller.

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

For the rest of the week, I kept building software for my wife's studio (the setup I described in [Ten AI Engineers Passed Every Check. A Fake Meeting Found What They Missed.](https://khaledzaky.com/blog/ten-ai-engineers-passed-every-check-a-fake-meeting-found-what-they-missed/) and [How I wired my software factory](https://khaledzaky.com/blog/how-i-wired-my-software-factory/)) and a household finance app.

## Getting it certified by Homebridge

Certification took one review round, all on Dec 31. Homebridge's automatic checks passed, 48 of them. A human reviewer then asked for one change before certifying: during startup the plugin accepted a change from Apple Home and never sent it ([certification request](https://github.com/homebridge/plugins/issues/1580)).

The reviewer found this by reading the code. My 483 tests hadn't caught it. I shipped the fix he asked for the same afternoon as 1.12.1, with a test for that path, and the plugin was certified that day.

![Certified in 67 minutes. A reviewer found one bug on the way. A human reviewer caught a dropped change that 483 tests and 48 automatic checks missed. Step 1: Submitted for certification. The fork had 483 test cases. Step 2: Automatic checks passed. All 48 of Homebridge's checks. Step 3: Reviewer asked for one change. During startup the plugin accepted a change from Apple Home and never sent it. Step 4: 1.12.1 merged. The fix shipped the same afternoon. Step 5: Certified. 67 minutes from request to certified. Fix: 1.12.1 fixes the dropped change and adds a test for that path.](/postimages/charts/my-thermostat-plugin-was-wrong-for-months-i-fixed-it-over-the-break-diagram-2.svg)

I submitted the request at 3:07 PM Toronto time and the automatic checks passed at 3:12. The reviewer asked for his change at 3:17, five minutes later. 1.12.1 merged at 3:51, the checks passed again at 4:11, and the plugin was certified at 4:14. That's 67 minutes from request to certified.

As for how the work went, I directed coding agents and they did most of the typing. My part was the ideas, the limits ("don't touch my thermostat"), deciding what ships off by default, and reading everything before it went out under my name.

## Testing it on my own thermostat

At 12:25 PM that day, still on the original plugin, the tile in Apple Home said "Heat to 50.0°". The Carrier app said 19.0°.

![Before the switch. The Apple Home tile reads 20.5° with Heat to 50.0°. The Carrier app reads 20.5° in the room with a 19.0° setpoint, in Heat mode.](/postimages/my-thermostat-plugin-was-wrong-for-months-i-fixed-it-over-the-break-before.png)
*Apple Home on the left, the Carrier app on the right, on the original plugin.*

I had to do the test on my own equipment myself. On the evening of Dec 31 I swapped the original plugin for 1.12.1 on my own Homebridge and restarted at about 5:34 PM.

Sign-in succeeded, and the existing tile, room and name survived. The setpoint, temperature, humidity and mode in Apple Home matched the Carrier app.

![After the switch. The Apple Home tile reads 21.0° with Heat to 21.0°. The Carrier app reads a 21.0° setpoint and 20.5° in the room, and is heating.](/postimages/my-thermostat-plugin-was-wrong-for-months-i-fixed-it-over-the-break-after.png)
*The same pair at 6:13 PM on the fork. The room temperature was 0.5° apart here and matched at 20.5° a few minutes later, once Home refreshed.*

The plugin started view-only, as designed. Around 6:35 PM I turned on "Allow changes from HomeKit" and made three changes. They went both ways between Apple Home and the thermostat in 2 to 3 seconds.

My system is one zone, in Celsius, heating only, so that's all this test covers. Fahrenheit systems, multiple zones, cooling and heat pumps haven't run on real equipment.

One warning showed up three times at the first start after the switch: a value of 32.2 against a minimum of 50. The log said `characteristic was supplied illegal value: number 32.2 exceeded minimum of 50`. Version 1.12.2, out later that evening, explains it on the troubleshooting page. It only happens on the first start after switching from the original plugin.

## What's left

The maintainer of the original plugin hasn't replied on issue 648. The offer to help stands.

Why the fork starts view-only, and what that has to do with AI agents, is in [the second post](https://khaledzaky.com/blog/why-my-homebridge-plugins-start-in-view-only-mode/).

The pool has to wait until spring. Until I can run a pump, a heater and the lights on real equipment, the OmniLogic controls are tested on a simulated controller only.

Code 13 is still open too. [Carrier's troubleshooting guide](https://www.shareddocs.com/hvac/docs/1009/Public/03/58-5T.pdf) lists it as a limit circuit lockout, a safety switch inside the furnace that trips on overheating or restricted airflow. It showed up last winter and this winter, around temperature changes, and I don't know the cause. A technician has to look at that.

These are personal projects on my own equipment, and the views are my own.

The next post covers the controls themselves and why I think about a thermostat the way I think about an agent with a tool call.