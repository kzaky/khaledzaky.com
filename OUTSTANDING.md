# Outstanding: needs the author

Work that is done in the repo but cannot be finished from a cloud session, or needs a
device or decision only the author has. Keep each item until it is done, then delete it.

## 1. Check stacked tables with VoiceOver on an iPhone

On phones, tables of three or more columns stack into labelled rows, and the HTML
carries explicit ARIA table roles so Safari keeps announcing them as tables. Chromium's
accessibility tree confirms the roles; Safari itself cannot be run in the cloud session.
Open a post with a table (e.g. /blog/the-agent-has-an-identity-who-gave-it-authority/)
on an iPhone with VoiceOver and confirm it reads "table, N rows, N columns".

## 2. Ask GitHub to purge the old voice-profile commits

History was rewritten on 2026-10-28 to remove `agent/voice-profile.md`, but GitHub keeps
the old commits reachable by SHA (for example via `refs/pull/*` and cached views) until
support runs a garbage collection. Open a request at https://support.github.com/request
(category: "Removing sensitive data") for `kzaky/khaledzaky.com`: say history was rewritten
with git-filter-repo to remove `agent/voice-profile.md`, and ask them to remove cached views
and dereference the orphaned commits, including old commit 1c1a15c. Then confirm
`https://raw.githubusercontent.com/kzaky/khaledzaky.com/1c1a15c/agent/voice-profile.md` 404s.

## 3. Get Claude 5.5 opened for this AWS account

The code is 5.5-ready and the Bedrock Marketplace agreements for Opus, Sonnet and Haiku
5.5 were accepted on 2026-10-28 (status AVAILABLE, account AUTHORIZED, entitlement
AVAILABLE), but every call still returns `AccessDeniedException: ... not available for
this account ... contact AWS Sales`.

Cause, found 2026-12-01: the account's applied Service Quotas for these models are 0
tokens per minute (AWS defaults are 6M, 30M and 10M). The model ids are correct. The same
is true of Opus 4.8, Sonnet 5, Opus 5 and Fable 5.2, in us-west-2 and through `global.*`.
The account is on the Basic support plan, so a technical Support case cannot be opened;
a quota increase request is the available route, and the API only accepts a value above
the default.

Filed 2026-12-01 and all four DECLINED the same day (us-east-1, service `bedrock`):

| Quota | Code | Requested | Request id |
|---|---|---|---|
| Cross-region TPM, Claude Sonnet 5.5 | L-94A31E46 | 6,000,001 | 84a5269372014c24bc58a6b481834978jzrHjiMj |
| Cross-region TPM, Claude Opus 5.5 | L-A4430697 | 30,000,001 | c2f06f92b33448c380497257cdcc1ef3LkjdU79F |
| Cross-region TPM, Claude Haiku 5.5 | L-47520EB7 | 10,000,001 | bfeed017e2c2447fa4739703694ae629YF6xPLNL |
| Cross-region TPM, Claude Fable 5.2 | L-7358FD01 | 10,000,001 | 5a8ef281581c4cfb99691e95aba8f17bJhz2DJEi |

Fable 5.2 is requested for future use. `update-models.sh` only selects the sonnet, opus
and haiku families, so the pipeline needs a code change before it can run on Fable.

Outcome: answers to AWS's usual 15 intake questions were posted on each case (personal
account, hobbyist, real 90-day usage). About 15 minutes later AWS closed all four with an
automated reply: model access "may depend on factors such as regional availability,
account history, and usage patterns. We are unable to approve your request at this time.
Accessibility is subject to change automatically as time passes." It points to an Account
Manager or Solutions Architect, which this account does not have. The two Opus 4.7
requests from 2026-05-04 were different: they closed because nobody answered the intake
questions.

Last attempt on the AWS side, filed 2026-12-01: support case 179616193600089 (Account and
billing > Service Quotas > General, free on the Basic plan), asking a human agent to set
any non-zero quota for the three 5.5 models or say what the account needs to qualify. AWS
replies by email and in Support Center; community reports say this rarely works for
low-usage accounts.

AWS replied on that case on 2026-12-14: "the request has been approved" for "Claude 5.5
models" in us-east-1, and resolved it. The approval was never applied. Re-probed
2026-12-20: every `us.*` and `global.*` profile newer than the 4.6 line still returns the
same `AccessDeniedException`, and the applied quotas are still 0 (regional codes above;
global codes L-31AB82D0, L-A103A344, L-F26CA8D1, L-0B3FA11F). The case was reopened on
2026-12-20 with those values, asking AWS to apply the approved quotas and to include
Fable 5.2. Until then the pipeline runs on Sonnet 4.6, Opus 4.6 and Haiku 4.5, the newest
set this account can call.

Apart from that case, nothing more can be done on the Bedrock side for now. Either re-probe now and then
(`agent/scripts/update-models.sh --dry-run --preset 5.5`; access may open on its own), or
call the Anthropic API directly instead of Bedrock (a change to `agent/common/llm.py`, a
stored API key, and a redeploy).

Once a `converse` call succeeds for all four models, the chosen setup is Fable 5.2 in the
top-tier slot (research synthesis, draft generation), Opus 5.5 on the blocking fact-check
seat, Sonnet 5.5 and Haiku 5.5 elsewhere. The code for it is on master; the model switch
is not applied:

1. Done 2026-12-20: `evaluate` is deployed, so the fact-check seat now follows
   `FACT_CHECK_MODEL_ID` once it is set (unset, it stays on Sonnet).
2. `agent/scripts/update-models.sh --preset 5.5-fable --dry-run`, then without `--dry-run`.
   If only the three 5.5 requests were approved, use `--preset 5.5` instead.
3. `agent/scripts/check-models.sh` (now also probes the fact-check seat).
4. `agent/deploy.sh` at the next convenient point, so the stack gains the
   `FactCheckModelId` parameter and a later deploy does not drop the variable.
5. One end-to-end test (email a post in; the review email should list its links under
   citation checks and should not say "no external links"). To exercise Fable, send notes
   or bullets: a finished article skips draft generation. Watch the draft Lambda for the
   240 second Bedrock read timeout (`BEDROCK_READ_TIMEOUT`) on the first Fable draft.

Rollback: `update-models.sh --preset 4.6`.
