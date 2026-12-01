#!/bin/bash
# Deploy the Blog Agent infrastructure to AWS
# Usage: ./deploy.sh <your-email@example.com> [stack-name]
#
# Prerequisites:
#   1. AWS CLI configured with appropriate credentials
#   2. Secrets stored in SSM Parameter Store:
#      aws ssm put-parameter --name "/blog-agent/github-token" \
#        --type SecureString --value "ghp_YOUR_TOKEN_HERE"
#      aws ssm put-parameter --name "/blog-agent/tavily-api-key" \
#        --type SecureString --value "tvly-YOUR_KEY_HERE"
#      aws ssm put-parameter --name "/blog-agent/perplexity-api-key" \
#        --type SecureString --value "pplx-YOUR_KEY_HERE"  # optional — degrades gracefully
#   3. Amazon Bedrock model access enabled for Claude in your region

set -euo pipefail

# --review builds the change set and stops without executing it, so the resource-level
# diff can be read before anything mutates. Two of the three deploy attempts against
# this stack failed at the CloudFormation step and rolled back; the one that succeeded
# was reviewed first. cfn-lint was clean for all three, so a linter is not a substitute.
REVIEW_ONLY=""
if [ "${1:-}" = "--review" ]; then
  REVIEW_ONLY=1
  shift
fi

EMAIL="${1:?Usage: ./deploy.sh <notification-email> [stack-name]}"
STACK_NAME="${2:-blog-agent}"
REGION="${AWS_DEFAULT_REGION:-us-east-1}"

echo "=== Deploying Blog Agent ==="
echo "Stack:  $STACK_NAME"
echo "Region: $REGION"
echo "Email:  $EMAIL"
echo ""

# Voice profile will be uploaded to S3 after stack deployment
VOICE_PROFILE_FILE="voice-profile.md"
if [ ! -f "$VOICE_PROFILE_FILE" ]; then
  echo "!! WARNING: voice-profile.md not found — Draft Lambda will run without voice guidance"
fi

# Package Lambda functions via the single canonical packaging path. Each call
# syntax-checks the function's modules, builds the zip from inside the dir (so
# index.py is at the root), and verifies every source module — including
# subpackages like chart/renderers — made it into the artifact. A failure here
# aborts the deploy before any bad code reaches Lambda.
# (scripts/deploy-lambda.sh uses this same script for single-function redeploys.)
trap 'rm -f research.zip draft.zip verify.zip evaluate.zip notify.zip publish.zip approve.zip ingest.zip chart.zip upload.zip alarm-formatter.zip' EXIT
echo ">> Packaging Lambda functions..."
for fn in research draft verify evaluate notify publish approve ingest chart upload alarm-formatter; do
  if [ -d "$fn" ]; then
    scripts/package-lambda.sh "$fn" "${fn}.zip"
  fi
done

# Model IDs: prefer whatever scripts/update-models.sh (Anthropic) and
# scripts/update-judge-model.sh (non-Anthropic) have most recently stored in SSM —
# that is their documented "source of truth for future deploys" — and fall back to
# the literals below only on a first-ever deploy, before either script has run.
#
# Without this lookup, a `./deploy.sh` run for an unrelated code change would silently
# UNDO every model bump those scripts made: they patch the live Lambda env vars
# directly, but this script used to hardcode its own parameter-overrides regardless,
# so the next stack update reverted every model back to these defaults.
_ssm_model_or_default() {
  aws ssm get-parameter --name "$1" --region "$REGION" --query 'Parameter.Value'     --output text 2>/dev/null || echo "$2"
}
BEDROCK_MODEL_ID=$(_ssm_model_or_default "/blog-agent/models/sonnet" "us.anthropic.claude-sonnet-5-5")
OPUS_MODEL_ID=$(_ssm_model_or_default "/blog-agent/models/opus" "us.anthropic.claude-opus-5-5")
HAIKU_MODEL_ID=$(_ssm_model_or_default "/blog-agent/models/haiku" "us.anthropic.claude-haiku-5-5")
# Empty until update-models.sh has written it: evaluate then runs the fact-check seat on
# the Sonnet model, exactly as before the parameter existed.
FACT_CHECK_MODEL_ID=$(_ssm_model_or_default "/blog-agent/models/fact_check" "")
# Must stay in step with template.yaml's JudgeModelId Default. When these drifted,
# re-running deploy.sh narrowed the live judge list from three models to one —
# silently, since a narrower list still "works" (it just falls back sooner).
JUDGE_MODEL_ID=$(_ssm_model_or_default "/blog-agent/models/judge" \
  "mistral.mistral-large-3-675b-instruct,us.meta.llama4-maverick-17b-instruct-v1:0,openai.gpt-oss-120b-1:0")
echo ">> Model IDs for this deploy (from SSM if update-models.sh/update-judge-model.sh have run, else defaults):"
echo "   Sonnet: $BEDROCK_MODEL_ID"
echo "   Opus:   $OPUS_MODEL_ID"
echo "   Haiku:  $HAIKU_MODEL_ID"
echo "   Fact check: ${FACT_CHECK_MODEL_ID:-(unset: uses Sonnet)}"
echo "   Judge:  $JUDGE_MODEL_ID"

# Artifacts bucket for the packaged template. template.yaml is over CloudFormation's
# 51,200-byte inline limit, so `deploy` must upload it to S3 first. It used to go to
# ${STACK_NAME}-drafts, which is a bucket this stack itself creates, so a first deploy
# on a fresh account could never start. This bucket lives outside every stack; it is
# created here on first use (private, encrypted, objects expire after 30 days, since
# CloudFormation only reads the template while the change set is built).
# Override with ARTIFACTS_BUCKET=<name> to use an existing bucket.
ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text)
ARTIFACTS_BUCKET="${ARTIFACTS_BUCKET:-${STACK_NAME}-artifacts-${ACCOUNT_ID}}"
if ! aws s3api head-bucket --bucket "$ARTIFACTS_BUCKET" --region "$REGION" 2>/dev/null; then
  echo ">> Creating artifacts bucket s3://${ARTIFACTS_BUCKET} (one-off)..."
  if [ "$REGION" = "us-east-1" ]; then
    aws s3api create-bucket --bucket "$ARTIFACTS_BUCKET" --region "$REGION" --no-cli-pager > /dev/null
  else
    aws s3api create-bucket --bucket "$ARTIFACTS_BUCKET" --region "$REGION" \
      --create-bucket-configuration "LocationConstraint=$REGION" --no-cli-pager > /dev/null
  fi
  aws s3api wait bucket-exists --bucket "$ARTIFACTS_BUCKET" --region "$REGION"
  aws s3api put-public-access-block --bucket "$ARTIFACTS_BUCKET" --region "$REGION" \
    --public-access-block-configuration \
    BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
  aws s3api put-bucket-encryption --bucket "$ARTIFACTS_BUCKET" --region "$REGION" \
    --server-side-encryption-configuration \
    '{"Rules":[{"ApplyServerSideEncryptionByDefault":{"SSEAlgorithm":"AES256"}}]}'
  aws s3api put-bucket-lifecycle-configuration --bucket "$ARTIFACTS_BUCKET" --region "$REGION" \
    --lifecycle-configuration \
    '{"Rules":[{"ID":"ExpireTemplates","Status":"Enabled","Filter":{"Prefix":""},"Expiration":{"Days":30},"AbortIncompleteMultipartUpload":{"DaysAfterInitiation":1}}]}'
fi

# On a brand-new stack the evaluate log group does not exist yet, so the stack can
# create it. On an existing stack it was auto-created by Lambda and must be imported
# (see EvaluateLogGroup in template.yaml); `deploy` keeps the previous value there.
NEW_STACK=""
if ! aws cloudformation describe-stacks --stack-name "$STACK_NAME" --region "$REGION" > /dev/null 2>&1; then
  NEW_STACK=1
fi

# Deploy CloudFormation stack
echo ">> Deploying CloudFormation stack (template staged in s3://${ARTIFACTS_BUCKET}/cfn-templates/)..."
aws cloudformation deploy \
  --template-file template.yaml \
  --stack-name "$STACK_NAME" \
  --s3-bucket "$ARTIFACTS_BUCKET" \
  --s3-prefix "cfn-templates" \
  --parameter-overrides \
    NotificationEmail="$EMAIL" \
    BedrockModelId="$BEDROCK_MODEL_ID" \
    OpusModelId="$OPUS_MODEL_ID" \
    HaikuModelId="$HAIKU_MODEL_ID" \
    FactCheckModelId="$FACT_CHECK_MODEL_ID" \
    JudgeModelId="$JUDGE_MODEL_ID" \
    ${NEW_STACK:+ManageEvaluateLogGroup=true} \
  --capabilities CAPABILITY_NAMED_IAM \
  --tags project=khaledzaky.com \
  --no-fail-on-empty-changeset \
  ${REVIEW_ONLY:+--no-execute-changeset} \
  --region "$REGION"

if [ -n "$REVIEW_ONLY" ]; then
  echo ""
  echo "=== Review mode: change set created, NOT executed. No stack resource has been mutated"
  echo "    (only the template upload to s3://${ARTIFACTS_BUCKET}, and that bucket's creation on first use). ==="
  echo "Inspect the resource-level diff before proceeding:"
  echo "  aws cloudformation describe-change-set --stack-name $STACK_NAME \\"
  echo "    --change-set-name <name printed above> --region $REGION \\"
  echo "    --query 'Changes[].ResourceChange.{Action:Action,Type:ResourceType,Id:LogicalResourceId,Replace:Replacement}' --output table"
  echo ""
  echo "Stop and reconcile if you see an unexpected Add/Remove pair for the same physical"
  echo "resource name — that is a logical-ID mismatch and will fail on a name collision."
  echo "Re-run without --review to deploy for real."
  exit 0
fi

# Update Lambda function code from zips
echo ">> Updating Lambda function code..."
for fn in research draft verify evaluate notify publish approve ingest chart upload alarm-formatter; do
  if [ -f "${fn}.zip" ]; then
    echo "   Updating ${STACK_NAME}-${fn}..."
    aws lambda update-function-code \
      --function-name "${STACK_NAME}-${fn}" \
      --zip-file "fileb://${fn}.zip" \
      --region "$REGION" \
      --no-cli-pager > /dev/null
  fi
done

# Smoke every function only after all are updated. A failure here stops the deploy before
# the config uploads, with the broken function named.
echo ">> Smoke-checking Lambda functions..."
for fn in research draft verify evaluate notify publish approve ingest chart upload alarm-formatter; do
  if [ -f "${fn}.zip" ]; then
    aws lambda wait function-updated --function-name "${STACK_NAME}-${fn}" --region "$REGION"
    scripts/smoke-lambda.sh "${STACK_NAME}-${fn}" "$REGION"
  fi
done

# Upload voice profile to S3 for Draft Lambda to load at runtime
DRAFTS_BUCKET=$(aws cloudformation describe-stacks \
  --stack-name "$STACK_NAME" \
  --query 'Stacks[0].Outputs[?OutputKey==`DraftsBucketName`].OutputValue' \
  --output text \
  --region "$REGION")

if [ -f "$VOICE_PROFILE_FILE" ] && [ -n "$DRAFTS_BUCKET" ]; then
  echo ">> Uploading voice profile to s3://${DRAFTS_BUCKET}/config/voice-profile.md..."
  aws s3 cp "$VOICE_PROFILE_FILE" "s3://${DRAFTS_BUCKET}/config/voice-profile.md" \
    --region "$REGION" --quiet
  echo "   Voice profile uploaded."
fi

# Upload the voice references (posts that read most like the author) for the Evaluate
# Lambda's voice_fidelity seat. Slugs listed in voice-references.txt, one per line; the
# bucket's set is made to match the list (stale references are removed; versioning keeps them).
if [ -f voice-references.txt ] && [ -n "$DRAFTS_BUCKET" ]; then
  echo ">> Uploading voice references to s3://${DRAFTS_BUCKET}/config/voice-references/..."
  wanted=$(grep -v '^#' voice-references.txt | grep -v '^$' | sed 's/$/.md/')
  for key in $(aws s3api list-objects-v2 --bucket "$DRAFTS_BUCKET" --prefix config/voice-references/ \
      --region "$REGION" --query 'Contents[].Key' --output text 2>/dev/null | tr '\t' '\n' | grep -v '^None$'); do
    if ! echo "$wanted" | grep -qx "$(basename "$key")"; then
      aws s3 rm "s3://${DRAFTS_BUCKET}/${key}" --region "$REGION" --quiet && echo "   removed stale $(basename "$key")"
    fi
  done
  grep -v '^#' voice-references.txt | grep -v '^$' | while read -r slug; do
    src="../src/content/blog/${slug}.md"
    if [ -f "$src" ]; then
      aws s3 cp "$src" "s3://${DRAFTS_BUCKET}/config/voice-references/${slug}.md" --region "$REGION" --quiet
      echo "   ${slug}.md"
    else
      echo "!! WARNING: voice reference not found: $src"
    fi
  done
fi

# Seed known-post-slugs SSM parameter if it doesn't already exist
# Draft Lambda reads this to avoid fabricating internal links; Publish Lambda keeps it current.
echo ">> Checking known-post-slugs SSM parameter..."
if ! aws ssm get-parameter --name "/blog-agent/known-post-slugs" --region "$REGION" --no-cli-pager > /dev/null 2>&1; then
  echo "   Parameter not found — seeding from hardcoded slug list in draft/index.py..."
  # python3, not `grep -oP`: PCRE lookbehind is a GNU grep extension that BSD grep
  # (the default on macOS, where this script is actually run) does not support — under
  # `set -e` that aborts the whole deploy. Latent until now only because the parameter
  # already existed on the target account, so this branch was never reached.
  # The hyphen requirement is also a fix: the old pattern matched any 10+ char lowercase
  # string, seeding the known-slug list with 13 plain words ("governance", "leadership",
  # "temperature", ...). Draft reads that list to decide which internal links are real,
  # so junk entries invite it to link /blog/governance/, which does not exist.
  SEED_SLUGS=$(python3 -c "
import re, sys
text = open('draft/index.py').read()
slugs = sorted({m for m in re.findall(r'[\'\"]([a-z0-9-]{10,})[\'\"]', text) if '-' in m})
print(','.join(slugs))
")
  if [ -n "$SEED_SLUGS" ]; then
    aws ssm put-parameter \
      --name "/blog-agent/known-post-slugs" \
      --value "$SEED_SLUGS" \
      --type String \
      --region "$REGION" \
      --no-cli-pager
    echo "   Seeded $(echo "$SEED_SLUGS" | tr ',' '\n' | wc -l | tr -d ' ') slugs."
  else
    echo "   WARNING: Could not extract slugs from draft/index.py — skipping seed."
  fi
else
  echo "   Parameter already exists — skipping seed (Publish Lambda keeps it current)."
fi

echo ""
echo "=== Deployment Complete ==="
echo ""
echo "IMPORTANT: Check your email ($EMAIL) and confirm the SNS subscription!"
echo ""
echo "To trigger the agent:"
echo "  aws stepfunctions start-execution \\"
echo "    --state-machine-arn \$(aws cloudformation describe-stacks --stack-name $STACK_NAME --query 'Stacks[0].Outputs[?OutputKey==\`StateMachineArn\`].OutputValue' --output text) \\"
echo "    --input '{\"topic\": \"Your blog topic here\", \"categories\": [\"cloud\", \"aws\"]}'"
echo ""
echo "Or send an email to $EMAIL with:"
echo "  Subject: Your blog topic"
echo "  Body: Your draft, bullets, or ideas (the agent polishes YOUR content)"
echo ""
echo "Prerequisites reminder:"
echo "  1. Store GitHub token:    aws ssm put-parameter --name '/blog-agent/github-token' --type SecureString --value 'ghp_...'"
echo "  2. Store Tavily key:      aws ssm put-parameter --name '/blog-agent/tavily-api-key' --type SecureString --value 'tvly-...'"
echo "  3. Store Perplexity key:  aws ssm put-parameter --name '/blog-agent/perplexity-api-key' --type SecureString --value 'pplx-...' (optional)"
echo "  4. Enable Bedrock model access for Claude in the AWS console"
