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

## 3. Finish the 2026-12-22 model upgrade

AWS opened the newer Claude models on 2026-12-22 (requested through AWS Startup Advisor), and the
live pipeline was switched the same day: Fable 5.2 on research synthesis and drafting, Opus 5.6 on
the fact-check seat, Sonnet 5.6 and Haiku 5.5 elsewhere. Two account settings must stay as they are:

- Bedrock data retention in us-east-1 is `aws_review`. Fable 5.2 and Opus 5.6 reject every call without it.
- The default payment method must be a valid card. AWS allows the first call to a new model and
  refuses the rest with `INVALID_PAYMENT_INSTRUMENT` if its Marketplace subscription can't complete,
  so probe a new model several times before switching to it.

Still to do: run `agent/deploy.sh` at a convenient point, so the stack gains the `FactCheckModelId`
parameter and a later deploy does not drop the variable.

Rollback: `update-models.sh --preset 4.6`.
