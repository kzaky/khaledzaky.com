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

## 3. Run one post through the pipeline on the new models

Bedrock access is open. A request for all models including frontier ones, made through
AWS Startup Advisor on 2026-12-21, was approved on 2026-12-22, and the applied quotas for
Sonnet 5.6, Opus 5.6, Sonnet 5.5, Opus 5.5 and Haiku 5.5 went from 0 to the AWS defaults
(6M, 30M, 6M, 30M and 10M tokens per minute, regional and global). Fable 5.2's
quota was not read, but it answers calls. The quota increase
requests and the support case from early December are superseded; nothing is pending
with AWS.

Live since 2026-12-22. The model ids were switched that day and `deploy.sh` was run
afterwards, so the stack parameters, SSM and every Lambda agree (this layout is
`update-models.sh --preset 5.6-fable`):

| Seat | Model |
|---|---|
| Research synthesis, draft generation | Fable 5.2 |
| Blocking fact-check (evaluate) | Opus 5.6 |
| Everything else on the Sonnet seat | Sonnet 5.6 |
| Mechanical passes | Haiku 5.5 (there is no Haiku 5.6) |
| Independent judges | deepseek.v3.2, Mistral Large 3, gpt-oss-20b |

`agent/scripts/check-models.sh` passed for all eleven seats that day.

A notes run on these models finished on 2026-12-22 (`e2e-test-20261222-1`): every `llm_call`
ended `end_turn` with no read timeout. That was before notes mode, which writes longer drafts, so
repeat it once notes mode is deployed.

Still to do, and it needs the author's inbox:

1. Email a post in as notes or bullets (a finished article skips draft generation, so it
   would not exercise Fable). The review email should list its links under citation
   checks and should not say "no external links".
2. Watch the draft Lambda for the 240 second Bedrock read timeout
   (`BEDROCK_READ_TIMEOUT`) on the first Fable draft, and the `llm_call` log lines for
   `stop_reason: end_turn` on the new ids.

Keep in mind:

- Bedrock data retention in us-east-1 must stay `aws_review`. Fable 5.2 and Opus 5.6 reject
  every call without it.
- The default payment method must be a valid card. AWS allows the first call to a new model and
  refuses the rest with `INVALID_PAYMENT_INSTRUMENT` if its Marketplace subscription can't
  complete, so probe a new model several times before switching to it.
- Always pass `--preset 5.6-fable` to `update-models.sh`. Without a preset it discovers
  the newest Sonnet, Opus and Haiku, which would put Opus back in the top-tier slot and
  the fact-check seat back on Sonnet.
- Newer OpenAI models (GPT 6.x, GPT 5.6) became invokable with the approval. None is in
  the judge list: calibrate one with `agent/evals/calibrate_judges.py` before adding it.
  Llama 4 Maverick was retired by its provider and removed from the list.

Rollback: `update-models.sh --preset 5.5-fable`, or `--preset 4.6` for the previous
generation.

## 4. Deploy the chart and draft Lambdas (revision keeps figure paths)

The fix that stops a revision from renaming figure files is merged but not live. From the
repo on the Mac: `agent/scripts/deploy-lambda.sh chart`, then
`agent/scripts/deploy-lambda.sh draft`. Until then, a revision that changes the title can
still fail at NotifyForReview with "chart image(s) in markdown not in charts list".
