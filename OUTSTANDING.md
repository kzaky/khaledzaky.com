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

Apart from that case, nothing more can be done on the Bedrock side for now. Either re-probe now and then
(`agent/scripts/update-models.sh --dry-run --preset 5.5`; access may open on its own), or
call the Anthropic API directly instead of Bedrock (a change to `agent/common/llm.py`, a
stored API key, and a redeploy).

Once a `converse` call succeeds for all four models, the chosen setup is Fable 5.2 in the
top-tier slot (research synthesis, draft generation), Opus 5.5 on the blocking fact-check
seat, Sonnet 5.5 and Haiku 5.5 elsewhere. The code for it is on master but not deployed:

1. `agent/scripts/deploy-lambda.sh evaluate` (ships the code that reads `FACT_CHECK_MODEL_ID`;
   until then the seat stays on Sonnet whatever the variable says).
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

## 4. Deploy the finished-article fixes (ingest and draft)

Found by the end-to-end test on 2026-12-01 (run `afd9331b`, "Both Grants Passed..."). The
review email listed the post's 10 links under citation checks, so the mail-text deploy
works. The same run showed four problems with a finished article, all fixed on master and
not yet deployed:

- The post was dated the day the pipeline ran, so approving it a week later would publish
  it with the old date. A submitted frontmatter `date` is now kept.
- The description was machine-written. A submitted frontmatter `description` is now kept.
- Two charts and two diagrams were added to an article that already had its own figure,
  one titled with a rate the article never states, and the repair pass could not remove
  them. An article that embeds an image now gets no placeholders.
- A wrapped line that began "24. " kept its line break because it looked like a list
  item. Reflow now follows CommonMark: only "1." can interrupt a paragraph.

To deploy: `agent/scripts/deploy-lambda.sh ingest` and `agent/scripts/deploy-lambda.sh draft`.
To test: email a finished article that starts with a frontmatter block and embeds an
image. The review email should show the submitted date and description, a note that no
figures were added, and "submitted article preserved intact".

Do not approve run `afd9331b`: it carries the old date, the machine description and the
four added figures. Its review link expires on 2026-12-08 at 17:05 Toronto time. The post
itself is in PR #101 as a manual post, to merge on 2026-12-08.

## 5. Deploy the citation-score fix (notify)

Notify logged `CitationQualityScore` as 0 whenever Verify checked no links, so an
unmeasured post looked the same on the dashboard as one where every citation failed.
It now sends no citation datapoint for those runs; a real 0 (links checked, none
passed) is still emitted, and `PostWordCount` is unchanged.

To deploy: `agent/scripts/deploy-lambda.sh notify`.

## 6. Deploy the revision-intent and Avoid-directive fixes

Found across three runs of the 2026-12-19 customer-agent post. Revision ignored an
explicit frontmatter `description` change; revision feedback was not treated as
author intent (requested links were stripped, and the rubric flagged those edits as
drift); a multiline `Avoid:` list never reached Draft, so charts, diagrams and a
TL;DR were added anyway. The code is on the pull request and is not deployed.

To deploy: `agent/scripts/deploy-lambda.sh ingest`, `draft`, `evaluate`, `notify`,
and `verify`. Then send a brief whose `Avoid:` is a bullet list forbidding charts
and new citations, request a frontmatter description change on revision, and ask
for a new inline link. The revised draft should keep the new description and the
link, and Author intent should not call that link "added (not from author)".

## 7. Deploy the explainer figures (chart first, then draft)

The diagram pass now writes a takeaway and quotes the post before it picks a layout, and can
draw step sequences, scorecards and who-arrives-how figures. Feedback such as "do not add any
charts" no longer lifts the author's no-charts rule. Deploy `chart` before `draft`: an old
chart function cannot draw the new layouts a new draft function asks for.

To deploy: `agent/scripts/deploy-lambda.sh chart`, then `draft`, `evaluate`, `notify` and
`verify` (all four load `common/intent.py`). The planner prompt has not been run against a real
model yet, so look closely at the figures in the first draft after the deploy.
