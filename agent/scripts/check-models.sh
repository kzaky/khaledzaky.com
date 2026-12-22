#!/usr/bin/env bash
# check-models.sh — validate all Bedrock model IDs used by the pipeline
# Run this before AND after any model ID change. Never change a model ID without running this.
#
# Usage: ./agent/scripts/check-models.sh
# Exit code: 0 if all pass, 1 if any fail

set -euo pipefail

REGION="${AWS_REGION:-us-east-1}"
PAYLOAD='{"anthropic_version":"bedrock-2023-05-31","max_tokens":5,"messages":[{"role":"user","content":"hi"}]}'
PAYLOAD_FILE=$(mktemp)
echo "$PAYLOAD" > "$PAYLOAD_FILE"

PASS=0
FAIL=0

check_model() {
    local label="$1"
    local model_id="$2"
    local out err
    if [ "$model_id" = "$UNREADABLE" ]; then
        echo "  FAIL  $label (could not read the function's configuration)"
        FAIL=$((FAIL + 1))
        return
    fi
    out=$(mktemp)
    err=$(mktemp)
    # The exit status decides, not the text of the output: with no credentials the CLI
    # prints a message that contains neither "Exception" nor "Error", and a grep for
    # those words used to report every model as OK.
    if aws bedrock-runtime invoke-model \
        --region "$REGION" \
        --model-id "$model_id" \
        --body "fileb://$PAYLOAD_FILE" \
        --content-type application/json \
        "$out" > "$err" 2>&1; then
        echo "  OK    $label ($model_id)"
        PASS=$((PASS + 1))
    else
        echo "  FAIL  $label ($model_id): $(tr '\n' ' ' < "$err" | cut -c1-160)"
        FAIL=$((FAIL + 1))
    fi
    rm -f "$out" "$err"
}

# The model id a deployed Lambda actually uses. A variable that is not set on the
# function gives the third argument (the code default, or for the fact-check seat the
# Sonnet model). A function that cannot be read at all gives $UNREADABLE, which
# check_model reports as a failure: probing the code default instead would print OK for
# a seat whose real value was never seen.
UNREADABLE="__unreadable__"
_env() {
    local v
    if ! v=$(aws lambda get-function-configuration --region "$REGION" --function-name "$1" \
        --query "Environment.Variables.$2" --output text 2>/dev/null); then
        echo "$UNREADABLE"
        return
    fi
    if [ -z "$v" ] || [ "$v" = "None" ]; then v="$3"; fi
    echo "$v"
}

echo ""
echo "Checking Bedrock model access (region: $REGION)"
echo "------------------------------------------------"

# Models used by blog-agent-research
echo "blog-agent-research:"
check_model "BEDROCK_MODEL_ID (Sonnet)"  "$(_env blog-agent-research BEDROCK_MODEL_ID us.anthropic.claude-sonnet-5-6)"
check_model "SYNTHESIS_MODEL_ID (top tier)"  "$(_env blog-agent-research SYNTHESIS_MODEL_ID us.anthropic.claude-opus-5-6)"
check_model "HAIKU_MODEL_ID"             "$(_env blog-agent-research HAIKU_MODEL_ID us.anthropic.claude-haiku-5-5)"

echo ""
echo "blog-agent-draft:"
check_model "BEDROCK_MODEL_ID (Sonnet)"  "$(_env blog-agent-draft BEDROCK_MODEL_ID us.anthropic.claude-sonnet-5-6)"
check_model "DRAFT_MODEL_ID (top tier)"      "$(_env blog-agent-draft DRAFT_MODEL_ID us.anthropic.claude-opus-5-6)"
check_model "HAIKU_MODEL_ID"             "$(_env blog-agent-draft HAIKU_MODEL_ID us.anthropic.claude-haiku-5-5)"

echo ""
echo "blog-agent-evaluate:"
# Unset on the Lambda means the seat runs on evaluate's Sonnet model.
EVAL_SONNET="$(_env blog-agent-evaluate BEDROCK_MODEL_ID us.anthropic.claude-sonnet-5-6)"
check_model "BEDROCK_MODEL_ID (Sonnet)"  "$EVAL_SONNET"
check_model "FACT_CHECK_MODEL_ID (fact-check seat)" "$(_env blog-agent-evaluate FACT_CHECK_MODEL_ID "$EVAL_SONNET")"

# verify and notify were not probed before 2026-12-22, which is how verify's Sonnet
# variable (read by its legacy batched path) sat on an older model unnoticed after a
# model roll. Every function that reads a model variable
# is checked here from its own environment (a test compares this list with template.yaml).
echo ""
echo "blog-agent-verify:"
check_model "BEDROCK_MODEL_ID (Sonnet)"  "$(_env blog-agent-verify BEDROCK_MODEL_ID us.anthropic.claude-sonnet-5-6)"
check_model "HAIKU_MODEL_ID"             "$(_env blog-agent-verify HAIKU_MODEL_ID us.anthropic.claude-haiku-5-5)"

echo ""
echo "blog-agent-notify:"
check_model "HAIKU_MODEL_ID"             "$(_env blog-agent-notify HAIKU_MODEL_ID us.anthropic.claude-haiku-5-5)"

echo ""
echo "------------------------------------------------"
echo "  $PASS passed, $FAIL failed"
echo ""

rm -f "$PAYLOAD_FILE"

if [ "$FAIL" -gt 0 ]; then
    echo "ACTION REQUIRED: fix failing models before triggering the pipeline."
    exit 1
fi

echo "All models accessible. Safe to run the pipeline."
exit 0
