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
this account ... contact AWS Sales`. AWS gates these models per account. Ask AWS
(Support case under Bedrock, or the sales contact in the error) to enable
`anthropic.claude-{opus,sonnet,haiku}-5-5` for account 243130581301 in us-east-1. Once a
`converse` call succeeds: `agent/scripts/update-models.sh --preset 5.5`, `check-models.sh`,
`agent/deploy.sh`, then one end-to-end test. Rollback: `update-models.sh --preset 4.6`.

## 4. Deploy the mail-text fixes to the Lambdas

None of this reaches the pipeline until deployed. Run `agent/scripts/deploy-lambda.sh` for
`ingest`, `draft`, `chart`, `evaluate` and `notify` (draft, evaluate and notify bundle
`agent/common/gate.py`).

- Ingest normalizes the plain-text body before drafting: CRLF line endings, hard wraps
  (rejoined only when the text is detected as wrapped), links split from their URL, and
  mail-client redirect links (Gmail `google.com/url?q=`, Outlook safelinks).
- The gate errors on what ingest should have removed if it arrives another way:
  `redirect_link`, `link_wrapped`, `table_row_split`.
- Draft never places a figure after the closing paragraph, and Chart draws titles and
  diagram labels without em or en dashes.

After the deploy, the first emailed post is the end-to-end test: the review email should
list its links under citation checks and should not say "no external links".
