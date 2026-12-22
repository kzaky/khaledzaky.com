#!/usr/bin/env bash
# Detect the latest Claude inference profiles available in Bedrock and update the
# blog-agent Lambda env vars + SSM model parameters if anything changed.
#
# Usage: ./scripts/update-models.sh [--dry-run] [--preset 5.6|5.6-fable|5.5|5.5-fable|4.6]
#
# Run this whenever you want to check for newer model versions. No stack deploy
# required — updates Lambda env vars directly. Safe to run at any time.
#
# --preset pins an exact, known-good model set instead of discovering the newest one:
#   5.6        Sonnet 5.6 / Opus 5.6 / Haiku 5.5             (the current tiers; there
#              is no Haiku 5.6)
#   5.6-fable  as 5.6, but Fable 5.2 takes the top-tier slot (research synthesis and
#              draft generation) and Opus 5.6 moves to the fact-check seat in evaluate
#   5.5        us.anthropic.claude-{sonnet,opus,haiku}-5-5   (the previous tiers)
#   5.5-fable  as 5.5, but Fable 5.2 takes the top-tier slot (research synthesis and
#              draft generation) and Opus 5.5 moves to the fact-check seat in evaluate
#   4.6        Sonnet 4.6 / Opus 4.6 / Haiku 4.5             (rollback)
# The fact-check seat (evaluate's FACT_CHECK_MODEL_ID) follows the Sonnet model in every
# other mode, which is what it ran on before it had its own variable.
# Each pinned id is still probed; if one isn't invokable the script stops without
# writing anything. The Lambdas must already run the 5.5-aware common/llm.py (every
# function whose .common-deps lists llm.py) before rolling forward: older packages
# send a temperature the 5.5 models reject.
#
# What it does:
#   1. Lists all active US cross-region inference profiles from Bedrock
#   2. Finds the highest sonnet and opus version numbers
#   3. Compares to what's currently deployed
#   4. Updates SSM params + Lambda env vars if newer models are available
#   5. Prints a summary of what changed (or what's already current)

set -euo pipefail

REGION="${AWS_DEFAULT_REGION:-us-east-1}"
STACK="${STACK_NAME:-blog-agent}"
DRY_RUN=false
PRESET=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --dry-run) DRY_RUN=true ;;
    --preset) PRESET="${2:?--preset needs 5.6, 5.6-fable, 5.5, 5.5-fable or 4.6}"; shift ;;
    *) echo "Unknown argument: $1" >&2; exit 2 ;;
  esac
  shift
done

# Known-good pinned sets (us. cross-region profiles; global.* variants also exist).
case "$PRESET" in
  "") ;;
  5.6)
    PRESET_SONNET="us.anthropic.claude-sonnet-5-6"
    PRESET_OPUS="us.anthropic.claude-opus-5-6"
    PRESET_HAIKU="us.anthropic.claude-haiku-5-5"
    PRESET_FACT_CHECK="$PRESET_SONNET" ;;
  5.6-fable)
    # As 5.5-fable below: PRESET_OPUS is the top-tier slot, not literally Opus.
    PRESET_SONNET="us.anthropic.claude-sonnet-5-6"
    PRESET_OPUS="us.anthropic.claude-fable-5-2"
    PRESET_HAIKU="us.anthropic.claude-haiku-5-5"
    PRESET_FACT_CHECK="us.anthropic.claude-opus-5-6" ;;
  5.5)
    PRESET_SONNET="us.anthropic.claude-sonnet-5-5"
    PRESET_OPUS="us.anthropic.claude-opus-5-5"
    PRESET_HAIKU="us.anthropic.claude-haiku-5-5"
    PRESET_FACT_CHECK="$PRESET_SONNET" ;;
  5.5-fable)
    # PRESET_OPUS is the top-tier slot (DRAFT_MODEL_ID / SYNTHESIS_MODEL_ID), not
    # literally Opus here. common/llm.py already treats fable as top tier.
    PRESET_SONNET="us.anthropic.claude-sonnet-5-5"
    PRESET_OPUS="us.anthropic.claude-fable-5-2"
    PRESET_HAIKU="us.anthropic.claude-haiku-5-5"
    PRESET_FACT_CHECK="us.anthropic.claude-opus-5-5" ;;
  4.6)
    PRESET_SONNET="us.anthropic.claude-sonnet-4-6"
    PRESET_OPUS="us.anthropic.claude-opus-4-6-v1"
    PRESET_HAIKU="us.anthropic.claude-haiku-4-5-20251001-v1:0"
    PRESET_FACT_CHECK="$PRESET_SONNET" ;;
  *) echo "Unknown preset: $PRESET (expected 5.6, 5.6-fable, 5.5, 5.5-fable or 4.6)" >&2; exit 2 ;;
esac

echo "=== Blog Agent Model Update Check ==="
echo "Region: $REGION  Stack: $STACK  Dry-run: $DRY_RUN  Preset: ${PRESET:-none (discover latest)}"
echo ""

# ---------------------------------------------------------------------------
# 1. Discover latest available inference profiles for each model family
# ---------------------------------------------------------------------------
ALL_PROFILES=$(aws bedrock list-inference-profiles --region "$REGION" \
  --query 'inferenceProfileSummaries[?status==`ACTIVE`].inferenceProfileId' \
  --output text 2>&1)

# Anthropic model IDs have inconsistent naming:
#   claude-sonnet-4-20250514-v1:0   (v4.0 — date where minor version would be)
#   claude-sonnet-4-5-20250929-v1:0 (v4.5 — minor version then date)
#   claude-sonnet-4-6               (v4.6 — no date at all)
# Python parses major.minor from each ID and picks the highest.
printf '%s\n' $ALL_PROFILES > /tmp/bedrock_profiles.txt

cat > /tmp/find_latest_models.py << 'PYEOF'
import re, sys

with open('/tmp/bedrock_profiles.txt') as f:
    profiles = [l.strip() for l in f if l.strip()]

def best(family):
    # claude-{family}-{major}-{minor}[-...]  minor is 1-3 digits (not a YYYYMMDD date)
    # e.g. opus-4-8, sonnet-4-6, haiku-4-5-20251001-v1:0
    pat  = re.compile(r'^us\.anthropic\.claude-' + family + r'-(\d+)-(\d{1,3})(?:[-:]|$)')
    # claude-{family}-{major}-{YYYYMMDD}     minor=0 — the original base release
    # e.g. sonnet-4-20250514-v1:0
    pat0 = re.compile(r'^us\.anthropic\.claude-' + family + r'-(\d+)-(\d{8})')
    # claude-{family}-{major}, no minor at all — the naming Bedrock uses for the newest
    # generation (us.anthropic.claude-sonnet-5, us.anthropic.claude-opus-5 — listed as
    # ACTIVE in the target account, though NOT currently entitled there: every model
    # newer than the 4-6 line returns AccessDeniedException on invoke, which is why the
    # accessibility probe below exists and why this script still selects 4-6 today.
    # Listed is not entitled; only the probe decides). Without this pattern the two
    # above never match a bare "-5" and the script silently caps upgrades at 4.x
    # forever, even once 5-generation models exist and are enabled.
    pat_bare = re.compile(r'^us\.anthropic\.claude-' + family + r'-(\d+)$')
    best_key, best_id = (-1, -1), None
    for p in profiles:
        m = pat.match(p)
        if m:
            key = (int(m.group(1)), int(m.group(2)))
            if key > best_key:
                best_key, best_id = key, p
            continue
        m0 = pat0.match(p)
        if m0:
            key = (int(m0.group(1)), 0)
            if key > best_key:
                best_key, best_id = key, p
            continue
        mb = pat_bare.match(p)
        if mb:
            key = (int(mb.group(1)), 0)
            if key > best_key:
                best_key, best_id = key, p
    return best_id or ''

print(best('sonnet'), best('opus'), best('haiku'))
PYEOF

# First pass: find highest-versioned IDs by parsing the profile list
read CANDIDATE_SONNET CANDIDATE_OPUS CANDIDATE_HAIKU < <(python3 /tmp/find_latest_models.py)

# Second pass: confirm each candidate is actually accessible in this account.
# A model can be listed as an inference profile but still require separate model-access
# approval in the Bedrock console. Test by running a minimal invocation; if it returns
# AccessDeniedException, walk down to the next-highest version.
echo '{"anthropic_version":"bedrock-2023-05-31","max_tokens":10,"messages":[{"role":"user","content":"hi"}]}' \
  > /tmp/probe_body.json

_probe_accessible() {
  local model="$1"
  [ -z "$model" ] && return 1
  aws bedrock-runtime invoke-model \
    --model-id "$model" --region "$REGION" \
    --body fileb:///tmp/probe_body.json \
    --content-type application/json --accept application/json \
    /tmp/probe_out.json > /dev/null 2>&1
}

# For each family, walk the profile list from highest to lowest version until one is accessible
_best_accessible() {
  local family="$1"
  python3 - "$family" <<'PYEOF'
import re, sys
family = sys.argv[1]
with open('/tmp/bedrock_profiles.txt') as f:
    profiles = [l.strip() for l in f if l.strip()]
pat  = re.compile(r'^us\.anthropic\.claude-' + family + r'-(\d+)-(\d{1,3})(?:[-:]|$)')
pat0 = re.compile(r'^us\.anthropic\.claude-' + family + r'-(\d+)-(\d{8})')
pat_bare = re.compile(r'^us\.anthropic\.claude-' + family + r'-(\d+)$')
scored = []
for p in profiles:
    m = pat.match(p)
    if m:
        scored.append(((int(m.group(1)), int(m.group(2))), p)); continue
    m0 = pat0.match(p)
    if m0:
        scored.append(((int(m0.group(1)), 0), p)); continue
    mb = pat_bare.match(p)
    if mb:
        scored.append(((int(mb.group(1)), 0), p))
for _, p in sorted(scored, reverse=True):
    print(p)
PYEOF
}

_find_accessible() {
  local family="$1"
  while IFS= read -r candidate; do
    if _probe_accessible "$candidate"; then
      echo "$candidate"
      return
    fi
  done < <(_best_accessible "$family")
  echo ""
}

echo ">> Probing model accessibility..."
if [[ -n "$PRESET" ]]; then
  for pinned in "$PRESET_SONNET" "$PRESET_OPUS" "$PRESET_HAIKU" "$PRESET_FACT_CHECK"; do
    if ! _probe_accessible "$pinned"; then
      echo "!! Preset $PRESET: $pinned is not invokable in $REGION (not entitled, or wrong id). Nothing written." >&2
      exit 1
    fi
  done
  LATEST_SONNET="$PRESET_SONNET"
  LATEST_OPUS="$PRESET_OPUS"
  LATEST_HAIKU="$PRESET_HAIKU"
  LATEST_FACT_CHECK="$PRESET_FACT_CHECK"
else
  LATEST_SONNET=$(_find_accessible sonnet)
  LATEST_OPUS=$(_find_accessible opus)
  LATEST_HAIKU=$(_find_accessible haiku)
  LATEST_FACT_CHECK="$LATEST_SONNET"
fi

echo "Latest available (accessible):"
echo "  Sonnet : $LATEST_SONNET"
echo "  Top tier (Opus slot) : $LATEST_OPUS"
echo "  Haiku  : $LATEST_HAIKU"
echo "  Fact check seat : $LATEST_FACT_CHECK"
echo ""

# ---------------------------------------------------------------------------
# 2. Read what's currently deployed on the key Lambdas
# ---------------------------------------------------------------------------
CURRENT_SONNET=$(aws lambda get-function-configuration \
  --function-name "${STACK}-draft" --region "$REGION" \
  --query 'Environment.Variables.BEDROCK_MODEL_ID' --output text 2>/dev/null || echo "unknown")

CURRENT_OPUS=$(aws lambda get-function-configuration \
  --function-name "${STACK}-draft" --region "$REGION" \
  --query 'Environment.Variables.DRAFT_MODEL_ID' --output text 2>/dev/null || echo "unknown")

CURRENT_HAIKU=$(aws lambda get-function-configuration \
  --function-name "${STACK}-draft" --region "$REGION" \
  --query 'Environment.Variables.HAIKU_MODEL_ID' --output text 2>/dev/null || echo "unknown")

# Unset on a stack deployed before the variable existed: evaluate then uses its Sonnet
# model, so report that as the current value.
CURRENT_FACT_CHECK=$(aws lambda get-function-configuration \
  --function-name "${STACK}-evaluate" --region "$REGION" \
  --query 'Environment.Variables.FACT_CHECK_MODEL_ID' --output text 2>/dev/null || echo "unknown")
if [[ -z "$CURRENT_FACT_CHECK" || "$CURRENT_FACT_CHECK" == "None" ]]; then CURRENT_FACT_CHECK="$CURRENT_SONNET"; fi

echo "Currently deployed:"
echo "  Sonnet : $CURRENT_SONNET"
echo "  Top tier (Opus slot) : $CURRENT_OPUS"
echo "  Haiku  : $CURRENT_HAIKU"
echo "  Fact check seat : $CURRENT_FACT_CHECK"
echo ""

# ---------------------------------------------------------------------------
# 3. Determine what needs updating
# ---------------------------------------------------------------------------
# NOTE: `for path val in ...; do` is not valid bash (a for-loop takes one variable) —
# the pair-iterating loop this used to be written as had never been syntactically
# valid since the day it was committed, so this step had never actually run. Three
# explicit calls, one per model, instead of a loop construct that has to get pairing
# exactly right.
_put_model_param() {
  aws ssm put-parameter \
    --name "$1" --value "$2" \
    --type String --overwrite \
    --region "$REGION" --no-cli-pager > /dev/null
  echo "   $1 = $2"
}

_write_ssm_params() {
  echo ">> Writing SSM parameters (source of truth for deploy.sh)..."
  _put_model_param "/blog-agent/models/sonnet" "$LATEST_SONNET"
  _put_model_param "/blog-agent/models/opus"   "$LATEST_OPUS"
  _put_model_param "/blog-agent/models/haiku"  "$LATEST_HAIKU"
  _put_model_param "/blog-agent/models/fact_check" "$LATEST_FACT_CHECK"
  echo ""
}

# Which function reads which Claude model variable. Every Lambda whose template.yaml
# environment has one of these variables must be listed with it (a test checks this
# against the template), or a model bump misses that seat and it keeps running the old
# model. That happened to verify: it was listed with HAIKU_MODEL_ID only, so its
# BEDROCK_MODEL_ID stayed on Sonnet 4.6 after the 2026-12-22 roll to 5.6 until the next
# stack deploy. Only the legacy batched path (VERIFY_PER_LINK=0) reads that variable, so
# no run was affected, but the seat was wrong and nothing reported it.
#
# Usage: _model_env check   prints one line per function whose live value differs
#        _model_env apply   patches those functions and prints what it did
_model_env() {
  MODE="$1" REGION="$REGION" STACK="$STACK" SONNET="$LATEST_SONNET" OPUS="$LATEST_OPUS" \
  HAIKU="$LATEST_HAIKU" FACT_CHECK="$LATEST_FACT_CHECK" python3 - <<'PYEOF'
import json, os, subprocess, sys, tempfile

mode, region, stack = os.environ["MODE"], os.environ["REGION"], os.environ["STACK"]
sonnet, opus, haiku, fact_check = (os.environ[k] for k in ("SONNET", "OPUS", "HAIKU", "FACT_CHECK"))

# model env var name -> wanted value, per function
updates = {
    f"{stack}-draft":    {"BEDROCK_MODEL_ID": sonnet, "DRAFT_MODEL_ID": opus, "HAIKU_MODEL_ID": haiku},
    f"{stack}-research": {"BEDROCK_MODEL_ID": sonnet, "SYNTHESIS_MODEL_ID": opus, "HAIKU_MODEL_ID": haiku},
    f"{stack}-chart":    {"BEDROCK_MODEL_ID": sonnet, "HAIKU_MODEL_ID": haiku},
    f"{stack}-verify":   {"BEDROCK_MODEL_ID": sonnet, "HAIKU_MODEL_ID": haiku},
    f"{stack}-evaluate": {"BEDROCK_MODEL_ID": sonnet, "FACT_CHECK_MODEL_ID": fact_check},
    f"{stack}-notify":   {"HAIKU_MODEL_ID": haiku},
}
# chart's code reads no model variable and template.yaml gives it none; earlier
# versions of this script set two on it anyway. Keep those in step where they exist,
# but never add them: on a function without them that would be drift that can never
# clear, and the "up to date" exit would be unreachable.
only_if_present = {f"{stack}-chart"}


def _live_env(name):
    """The function's environment, or None when it is not deployed (evaluate and
    notify may not exist on an account that has not deployed the current template).
    Any other failure (throttling, a missing permission, a wrong stack name) stops the
    script: skipping the function would report it as up to date without having looked."""
    proc = subprocess.run(
        ["aws", "lambda", "get-function-configuration", "--function-name", name,
         "--region", region, "--query", "Environment.Variables", "--output", "json"],
        capture_output=True, text=True,
    )
    if proc.returncode != 0:
        if "ResourceNotFoundException" in proc.stderr:
            print(f"   {name}: not deployed, skipped", file=sys.stderr)
            return None
        sys.exit(f"!! could not read {name}: {proc.stderr.strip()[:300]}")
    return json.loads(proc.stdout or "null") or {}


for fn, wanted in updates.items():
    env = _live_env(fn)
    if env is None:
        continue
    if fn in only_if_present:
        wanted = {k: v for k, v in wanted.items() if k in env}
    stale = {k: v for k, v in wanted.items() if env.get(k) != v}
    if not stale:
        continue
    if mode == "check":
        for k, v in stale.items():
            print(f"  {fn} {k}: {env.get(k) or '(unset)'}  ->  {v}")
        continue
    env.update(wanted)
    # The whole environment goes through a private temp file that is removed afterwards:
    # it can hold more than model ids, and /tmp is shared.
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        json.dump({"Variables": env}, f)
        path = f.name
    try:
        subprocess.check_call([
            "aws", "lambda", "update-function-configuration",
            "--function-name", fn,
            "--environment", f"file://{path}",
            "--region", region, "--no-cli-pager",
            "--query", "LastUpdateStatus", "--output", "text"
        ])
    finally:
        os.unlink(path)
    print(f"   {fn}: updated")
PYEOF
}

SONNET_CHANGED=false; OPUS_CHANGED=false; HAIKU_CHANGED=false; FACT_CHECK_CHANGED=false
[[ "$LATEST_SONNET" != "$CURRENT_SONNET" ]] && SONNET_CHANGED=true
[[ "$LATEST_OPUS"   != "$CURRENT_OPUS"   ]] && OPUS_CHANGED=true
[[ "$LATEST_HAIKU"  != "$CURRENT_HAIKU"  ]] && HAIKU_CHANGED=true
[[ "$LATEST_FACT_CHECK" != "$CURRENT_FACT_CHECK" ]] && FACT_CHECK_CHANGED=true

# The "currently deployed" values above are read from draft (and evaluate) only, so they
# cannot show a seat on another function that was left behind. Check every seat.
SEAT_DRIFT="$(_model_env check)"

# SSM is written BEFORE the up-to-date early-exit below, not after. deploy.sh reads
# these parameters as the source of truth for its --parameter-overrides; if they only
# ever got written on a change, the common case (models already current) left SSM empty
# and deploy.sh silently fell through to its hardcoded defaults every time — making the
# whole SSM-first mechanism inert and untested. Writing unconditionally is idempotent
# and costs one put-parameter per model.
if ! $DRY_RUN; then
  _write_ssm_params
fi

if ! $SONNET_CHANGED && ! $OPUS_CHANGED && ! $HAIKU_CHANGED && ! $FACT_CHECK_CHANGED && [[ -z "$SEAT_DRIFT" ]]; then
  if $DRY_RUN; then
    echo "✓ All models are already up to date on every function. (dry-run: nothing written)"
  else
    echo "✓ All models are already up to date (SSM parameters refreshed). Nothing else to do."
  fi
  exit 0
fi

echo "Updates needed:"
$SONNET_CHANGED && echo "  Sonnet : $CURRENT_SONNET  ->  $LATEST_SONNET"
$OPUS_CHANGED   && echo "  Top tier (Opus slot) : $CURRENT_OPUS  ->  $LATEST_OPUS"
$HAIKU_CHANGED  && echo "  Haiku  : $CURRENT_HAIKU   ->  $LATEST_HAIKU"
$FACT_CHECK_CHANGED && echo "  Fact check seat : $CURRENT_FACT_CHECK  ->  $LATEST_FACT_CHECK"
if [[ -n "$SEAT_DRIFT" ]]; then
  echo "Per function:"
  echo "$SEAT_DRIFT"
fi
echo ""

if $DRY_RUN; then
  echo "(dry-run) No changes applied."
  exit 0
fi


# ---------------------------------------------------------------------------
# 5. Update Lambda env vars directly on affected functions (no stack deploy)
# ---------------------------------------------------------------------------
echo ""
echo ">> Updating Lambda environment variables..."

# The function-to-variable map is in _model_env above.
_model_env apply

echo ""
echo "=== Done. All models updated to latest. ==="
echo "Tip: re-run with --dry-run to check for newer versions without applying changes."
