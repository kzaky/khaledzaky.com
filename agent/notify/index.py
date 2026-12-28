"""
Notify Lambda — Sends an SNS email notification with the draft blog post
for human-in-the-loop review. Stores the draft in S3 for retrieval.
"""

import json
import logging
import os
import re
import urllib.parse

import artifacts
import boto3
import discover as _discover
import gate as _gate
import intent as _intent
from llm import invoke_model

logger = logging.getLogger()
logger.setLevel(logging.INFO)

sns = boto3.client("sns")
s3 = boto3.client("s3")
cloudwatch = boto3.client("cloudwatch", region_name=os.environ.get("AWS_REGION", "us-east-1"))

SNS_TOPIC_ARN = os.environ.get("SNS_TOPIC_ARN", "")
DRAFTS_BUCKET = os.environ.get("DRAFTS_BUCKET", "")
APPROVE_URL = os.environ.get("APPROVE_URL", "")
HAIKU_MODEL_ID = os.environ.get("HAIKU_MODEL_ID", "us.anthropic.claude-haiku-5-5")


def _count_words(markdown):
    """Count words in markdown body, excluding YAML frontmatter."""
    body = markdown
    if markdown.startswith("---"):
        end = markdown.find("---", 3)
        if end != -1:
            body = markdown[end + 3:]
    return len(body.split())


def _check_author_intent(author_content, markdown, revision_feedback=""):
    """Use Haiku to check whether the final draft preserved the author's original intent.

    Returns dict: {"score": 0-10, "preserved": [...], "drifted": [...]}
    or None if skipped (author_content < 100 chars — e.g. topic-only CLI runs)
    or failed (non-fatal — Bedrock errors are caught and logged).
    Revision feedback is part of author intent: edits the reviewer asked for are
    not drift from the original brief.
    """
    # Same rule as Draft's routing and Evaluate's author-intent seat, so the email never
    # calls developed notes "drift" while the seats passed them, or the reverse.
    notes_mode = _intent.is_notes(author_content)
    author_content = _intent.combine_author_intent(author_content, revision_feedback)
    if not author_content or len(author_content.strip()) < 100:
        return None
    if notes_mode:
        mode_rule = (
            "The author's content is short notes and the draft was meant to develop them: explaining one "
            "of his points, giving general checkable background, or answering something he asked for is "
            "not drift. A recommendation, judgement, prediction or stance the notes don't state or clearly "
            "imply IS drift, however impersonally worded, unless it is an inline-cited fact; list it under drifted. "
        )
    else:
        mode_rule = (
            "The author's content is his own draft: explanation, recommendations or stances he did not write "
            "are drift unless they are an inline-cited fact. "
        )

    body = markdown
    if markdown.startswith("---"):
        end = markdown.find("---", 3)
        if end != -1:
            body = markdown[end + 3:]

    prompt = (
        "You are reviewing whether an AI-polished blog post preserved the author's original "
        "intent and key claims.\n\n"
        "AUTHOR'S ORIGINAL CONTENT (their draft/bullets/ideas):\n"
        f"{author_content[:4000]}\n\n"
        "FINAL POLISHED DRAFT:\n"
        f"{body[:24000]}\n\n"
        "Check whether the final draft preserves the author's key claims, opinions, and "
        "framing — or whether the agent drifted into generic commentary. "
        f"{mode_rule}"
        "If AUTHOR REVISION INSTRUCTIONS are present, they override the original brief: "
        "requested additions are not drift.\n\n"
        'Output ONLY valid JSON: {"score": <int 0-10>, "preserved": ["...", ...], "drifted": ["...", ...]}\n\n'
        "Score: 10 = all key claims and framing preserved, 0 = completely generic/unrecognizable.\n"
        "Cap each list at 3 concise items. Output ONLY the JSON object, nothing else."
    )

    try:
        raw = invoke_model(prompt, model_id=HAIKU_MODEL_ID, temperature=0.0, max_tokens=1000,
                           effort="low", label="intent_check").strip()
        raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.MULTILINE).strip()
        result = json.loads(raw)
        score = max(0, min(10, int(result.get("score", 0))))
        preserved = [str(p) for p in result.get("preserved", [])][:3]
        drifted = [str(d) for d in result.get("drifted", [])][:3]
        logger.info(json.dumps({
            "event": "intent_check_complete",
            "score": score,
            "preserved_count": len(preserved),
            "drifted_count": len(drifted),
        }))
        return {"score": score, "preserved": preserved, "drifted": drifted}
    except Exception as e:
        logger.warning(json.dumps({"event": "intent_check_failed", "error": str(e)[:200]}))
        return None


_URL_RE = re.compile(r'\[[^\]]*\]\((https?://[^)\s]+)\)')


def _end_to_end_url_diff(author_content, markdown, revision_feedback=""):
    '''Compare the final body against the original submission.

    The Draft Lambda validates its own output, which is necessary but not sufficient:
    the citation-repair stage runs afterwards and swapped 11 author URLs while Draft had
    already logged source_fidelity_ok. This is the last point before the reviewer sees
    the post, so it is the only check that covers every stage.
    '''
    if not author_content or not markdown:
        return [], []
    # Draft removes AI tracking tags from the author's links; that is not a changed link.
    author_content, _ = _gate.strip_chat_residue(author_content)
    src = {u.rstrip('.,;:') for u in _URL_RE.findall(author_content)}
    src |= {u.rstrip(".,;:)") for u in _intent.extract_urls(revision_feedback)}
    out = {u.rstrip('.,;:') for u in _URL_RE.findall(markdown)}
    return sorted(src - out), sorted(out - src)


def _citation_notes_block(verification, limit=12):
    '''Render FAIL/WARN citation findings in the email.

    These were previously written into the post as HTML comments, so the review email
    only had to say "search the draft". The comments are no longer injected, so the
    findings have to be reported here or they are invisible to the reviewer.
    '''
    notes = (verification or {}).get("citation_notes") or []
    if not notes:
        return ""
    fails = [n for n in notes if n.get("verdict") == "FAIL"]
    warns = [n for n in notes if n.get("verdict") == "WARN"]
    lines = [f"\n{len(fails)} failing / {len(warns)} advisory citation finding(s) — the post body was not modified:"]
    for n in (fails + warns)[:limit]:
        icon = "\u2717" if n.get("verdict") == "FAIL" else "\u2022"
        lines.append(f"  {icon} {n.get('url', '')[:100]}\n      {str(n.get('reason', ''))[:180]}")
        if n.get("suggested_url"):
            lines.append(f"      suggested replacement (not applied): {n['suggested_url'][:100]}")
    if len(notes) > limit:
        lines.append(f"  ... and {len(notes) - limit} more (full list in the verification payload)")
    return "\n".join(lines)


def _fidelity_block(report, author_content="", markdown="", revision_feedback=""):
    """Render the draft's source-fidelity report.

    When the submitted article is treated as immutable, any difference between what was
    sent and what came back is a defect, not a suggestion. Surfacing it here is what makes
    an unresolved issue hold publication instead of shipping silently.
    """
    if not report:
        return ""

    diffs = report.get("source_differences") or []
    blockers = report.get("blockers") or []
    findings = report.get("review_findings") or []
    preserved = report.get("preserve_source")

    # The repair pass runs after Draft; show only the rewordings still in the final post.
    edits = [e for e in report.get("style_edits") or [] if not markdown or e.get("after", "") in markdown]
    if preserved and not diffs and edits:
        headline = f"\u2705 submitted article kept; {len(edits)} paragraph(s) reworded to remove AI writing patterns (below)"
    elif preserved and not diffs:
        headline = "\u2705 submitted article preserved intact"
    elif preserved:
        headline = f"\U0001f6a8 SOURCE ALTERED \u2014 {len(diffs)} difference(s) from the submitted article; DO NOT APPROVE as-is"
    else:
        headline = f"mode: generated from notes ({report.get('preserve_reason', 'n/a')})"

    lines = [f"\n--- SOURCE FIDELITY ---\n{headline}"]
    for d in diffs:
        lines.append(f"  \u2717 {d}")

    if preserved:
        removed, added = _end_to_end_url_diff(author_content, markdown, revision_feedback)
        if removed or added:
            lines.append(
                f"  \U0001f6a8 FINAL BODY DIFFERS FROM YOUR SUBMISSION — "
                f"{len(removed)} of your link(s) gone, {len(added)} not yours. DO NOT APPROVE."
            )
            for u in removed[:8]:
                lines.append(f"    - missing: {u}")
            for u in added[:8]:
                lines.append(f"    + inserted: {u}")
        else:
            lines.append("  \u2705 every link in the final body is one you supplied")
    if blockers:
        lines.append(f"  {len(blockers)} blocking review finding(s):")
        for b in blockers[:10]:
            lines.append(f"    \u2717 {b}")
    unresolved = [f for f in findings if f not in blockers]
    if unresolved:
        lines.append(f"  {len(unresolved)} advisory finding(s) (could not verify / notes):")
        for f in unresolved[:10]:
            lines.append(f"    \u2022 {f}")
        if len(unresolved) > 10:
            lines.append(f"    \u2026 and {len(unresolved) - 10} more")
    if edits:
        lines.append(f"  {len(edits)} style fix(es), before and after:")
        for e in edits[:15]:
            lines += [f"    \u2022 {e.get('why', '')}", f"      was: {e.get('before', '')}", f"      now: {e.get('after', '')}"]
        if len(edits) > 15:
            lines.append(f"    \u2026 and {len(edits) - 15} more")
    lines.append("---\n")
    return "\n".join(lines)


def _scorecard_block(evaluation):
    """Render the Evaluate Lambda's rubric panel as a review-email block."""
    if not evaluation:
        return ""
    seats = evaluation.get("seats") or {}
    lines = []
    order = ("fact_checker", "author_intent", "target_reader", "skeptical_expert", "voice_fidelity")
    labels = {"fact_checker": "Fact check", "author_intent": "Author intent", "target_reader": "Target reader",
              "skeptical_expert": "Skeptical expert", "voice_fidelity": "Voice fidelity"}
    for name in order:
        r = seats.get(name)
        if not r:
            continue
        if r.get("unavailable"):
            lines.append(f"  {labels[name]:16s} unavailable ({r['unavailable'][:60]})")
            continue
        scale = "/10" if name == "author_intent" else "/5"
        model = (r.get("model") or "").split(".")[-1][:28]
        n_block = sum(1 for f in r.get("findings", []) if f.get("blocking"))
        lines.append(f"  {labels[name]:16s} {r.get('score')}{scale}  findings: {len(r.get('findings', []))}"
                     + (f" ({n_block} blocking)" if n_block else "") + (f"  [{model}]" if model else ""))
        for f in r.get("findings", [])[:3]:
            q = f.get("quote", "").strip()
            lines.append(f"      \u2022 {f.get('issue', '')[:110]}" + (f'\n        "{q[:120]}"' if q else ""))
            if f.get("fix"):
                lines.append(f"        \u2192 {f['fix'][:110]}")
        for key, label in (("pushback", "pushback"), ("missing", "missing"), ("drifted", "drifted"), ("added", "added (not from author)")):
            for item in (r.get(key) or [])[:2]:
                lines.append(f"      {label}: {str(item)[:130]}")
    blocks = evaluation.get("blocking") or []
    # A blocking seat that did not run is not a pass. Older Evaluate payloads lack the
    # key, so fall back to the seats themselves.
    missing = evaluation.get("missing_blocking_seats")
    if missing is None:
        missing = [s for s in ("fact_checker", "author_intent")
                   if s in seats and (seats[s].get("unavailable") or seats[s].get("score") is None)]
        if seats and "fact_checker" not in seats:
            missing.insert(0, "fact_checker")
    if blocks:
        header = "\U0001f6d1"
        summary = f"{len(blocks)} BLOCKING finding(s) remain after {evaluation.get('iterations', 0)} repair pass(es) \u2014 do not approve as-is."
        if missing:
            summary += f" Blocking seat did not run: {', '.join(labels.get(s, s) for s in missing)}."
    elif missing:
        header = "\u26a0\ufe0f"
        summary = (f"blocking seat did not run: {', '.join(labels.get(s, s) for s in missing)} \u2014 "
                   "review those checks by hand before approving")
    else:
        header = "\u2705"
        summary = f"no blocking findings ({evaluation.get('iterations', 0)} repair pass(es))"
    note = evaluation.get("repair_note")
    return (f"\n--- RUBRIC PANEL ({header} {summary}) ---\n"
            + (f"  {note}\n" if note else "")
            + (f"  voice references loaded: {evaluation.get('voice_references', 0)}\n")
            + "\n".join(lines) + "\n---\n")


def _emit_pipeline_metrics(quality_pct, word_count, precision_unsupported=None, min_source_age_days=None):
    """Emit PostWordCount, CitationQualityScore when at least one link was checked
    (quality_pct is None otherwise) and, when Verify reports them,
    PrecisionClaimsUnsupported and SourceRecencyDays to CloudWatch. Non-fatal on failure."""
    try:
        data = [{"MetricName": "PostWordCount", "Value": word_count, "Unit": "Count"}]
        # None means no link was checked. Emitting 0 there reads as "every citation
        # failed" on the dashboard, so an unmeasured post sends no datapoint at all.
        if quality_pct is not None:
            data.append({"MetricName": "CitationQualityScore", "Value": quality_pct, "Unit": "Percent"})
        if precision_unsupported is not None:
            data.append({"MetricName": "PrecisionClaimsUnsupported", "Value": precision_unsupported, "Unit": "Count"})
        if min_source_age_days is not None:
            data.append({"MetricName": "SourceRecencyDays", "Value": min_source_age_days, "Unit": "Count"})
        cloudwatch.put_metric_data(Namespace="BlogAgent/Pipeline", MetricData=data)
        logger.info(json.dumps({
            "event": "pipeline_metrics_emitted",
            "citation_quality_pct": quality_pct,
            "word_count": word_count,
        }))
    except Exception as e:
        logger.warning(json.dumps({"event": "pipeline_metrics_failed", "error": str(e)[:200]}))


def _review_draft_key(event, markdown, date, slug):
    """Where the reviewed draft is stored, and its sha256.

    On the artifact-based definition the key (runs/<execution>/review-<sha256>.md) and
    the hash come from the Chart stage through state, and Publish reads exactly that
    object and checks the hash, so what is published is what the reviewer saw. A run on
    the previous definition keeps the old drafts/<date>-<slug>.md key."""
    digest = artifacts.sha256_hex(markdown)
    key = event.get("review_key")
    if not key:
        return f"drafts/{date}-{slug}.md", digest
    expected = event.get("markdown_sha256")
    if expected and expected != digest:
        raise ValueError(f"Reviewed draft does not match the Chart stage output (sha256 {digest[:12]} != {expected[:12]})")
    rid = artifacts.run_id(event)
    if not rid or not key.startswith(artifacts.run_prefix(rid)):
        raise ValueError(f"review_key {key!r} is not under this run's prefix")
    return key, digest


@artifacts.stage(
    "notify",
    inputs={"markdown_ref": {"markdown": "markdown"},
            "verification_ref": {"verification": "verification"},
            "evaluation_ref": {"evaluation": "evaluation"},
            "validation_ref": {"validation_report": "validation_report"},
            "research_ref": {"author_content": "author_content"}},
)
def handler(event, context):
    """
    Input event:
    {
        "title": "...",
        "slug": "...",
        "categories": [...],
        "description": "...",
        "markdown": "complete markdown content",
        "date": "YYYY-MM-DD",
        "charts": [{"filename": "...", "s3_key": "...", "public_path": "..."}],
        "author_content": "author's original draft/bullets (may be empty string)",
        "taskToken": "Step Functions task token for callback"
    }

    Stores draft in S3 and sends SNS notification with citation quality summary,
    author intent check, and one-click approval/revision/rejection links.
    """
    title = event.get("title", "Untitled")
    slug = event.get("slug", "untitled")
    markdown = event.get("markdown", "")
    date = event.get("date", "")
    task_token = event.get("taskToken", "")
    verification = event.get("verification", {})
    evaluation = event.get("evaluation") or {}
    validation_report = event.get("validation_report") or {}
    author_content = event.get("author_content", "")
    revision_feedback = _intent.load_revision_feedback(event)

    charts = event.get("charts", [])

    if not DRAFTS_BUCKET:
        raise RuntimeError("DRAFTS_BUCKET not configured — cannot store draft")
    if not SNS_TOPIC_ARN:
        raise RuntimeError("SNS_TOPIC_ARN not configured — cannot send review notification")

    # --- Pre-HITL validation: catch deterministic issues before the draft reaches the inbox ---
    validation_errors = []

    # Check 1: unexpected HTML comments — known review annotations (INSIGHT, ENTITY CHECK, etc.)
    # are expected and surfaced in the email summary below; only truly unexpected ones fail hard.
    # COUPLING: This regex must stay in sync with the annotation types produced by
    # agent/draft/index.py (_audit_citations, _audit_voice_profile, _audit_structure,
    # _audit_insight, _audit_named_entities). Any new annotation type added to draft/index.py
    # MUST be registered here — otherwise pre-HITL validation will raise a hard error on
    # any draft containing that annotation, silently blocking it from reaching the reviewer.
    # Match by keyword — avoids fragile emoji surrogate-pair encoding issues.
    # Supplementary-plane emojis (🔍 U+1F50D, 💡 U+1F4A1, 🎙 U+1F399) cannot be
    # reliably expressed as \uXXXX pairs in Python 3 re patterns.
    _KNOWN_ANNOTATION = re.compile(
        r'INSIGHT|ENTITY\s+CHECK|STRUCTURE|CITATION_AUDIT|VOICE_AUDIT|'
        r'CITATION\s*(?:FAIL|WARN|NOTE|REPLACED)|CHART|DIAGRAM',
        re.IGNORECASE
    )
    annotations = re.findall(r'<!--.*?-->', markdown, re.DOTALL)
    unexpected_annotations = [a for a in annotations if not _KNOWN_ANNOTATION.search(a)]
    if unexpected_annotations:
        validation_errors.append(f"{len(unexpected_annotations)} unexpected annotation(s): {'; '.join(a[:60] for a in unexpected_annotations[:3])}")

    # Check 2: duplicate image paths
    image_paths = re.findall(r'!\[.*?\]\(([^)]+)\)', markdown)
    seen_images = set()
    duplicate_images = []
    for p in image_paths:
        if p in seen_images:
            duplicate_images.append(p)
        seen_images.add(p)
    if duplicate_images:
        validation_errors.append(f"{len(duplicate_images)} duplicate image(s): {'; '.join(duplicate_images[:5])}")

    # Check 3: placeholder captions/text that should have been replaced.
    # TODO/TBD require a standalone line to avoid matching quoted IETF draft text
    # (e.g. author content that says "Security considerations: TODO").
    # "What It Does" is a placeholder only as a caption, heading, alt text or a line of
    # its own; as a table row label ("| **What it does** | ...") it is real content.
    _PLACEHOLDER_CHECKS = [
        (r'(?m)^[ \t]*(?:#{1,6}[ \t]+)?[*_]*What It Does[*_.:]*[ \t]*$|!\[What It Does\]', "What It Does"),
        (r'(?m)^[ \t]*TODO[ \t]*$', "TODO"),
        (r'(?m)^[ \t]*TBD[ \t]*$', "TBD"),
        (r'\bPlaceholder\b', "Placeholder"),
        (r'\bInsert diagram\b', "Insert diagram"),
        (r'\bChart title\b', "Chart title"),
        (r'\bInsert chart\b', "Insert chart"),
    ]
    # Review annotations never reach the site (Publish strips them), and Chart's note for a
    # diagram it could not draw says "placeholder removed": checking them failed a real post.
    reader_text = re.sub(r'<!--.*?-->', '', markdown, flags=re.DOTALL)
    found_placeholders = [label for pattern, label in _PLACEHOLDER_CHECKS
                          if re.search(pattern, reader_text, re.IGNORECASE)]
    if found_placeholders:
        validation_errors.append(f"Placeholder text found: {', '.join(found_placeholders)}")

    # Check 4: every /postimages/charts/ image reference in the markdown must have
    # a corresponding entry in the charts list — catches the revision-loop chart-loss
    # bug (second GenerateCharts run returns charts=[] when placeholders are already gone)
    # before the draft reaches the reviewer's inbox rather than 3 days later at Publish.
    chart_filenames = {c.get("filename", "") for c in charts if c.get("filename")}
    referenced_chart_images = re.findall(r'!\[.*?\]\(/postimages/charts/([^)]+)\)', markdown)
    missing_from_charts = [img for img in referenced_chart_images if img not in chart_filenames]
    if missing_from_charts:
        validation_errors.append(
            f"{len(missing_from_charts)} chart image(s) in markdown not in charts list: "
            f"{', '.join(missing_from_charts[:3])}"
        )

    # Check 5: deterministic release gate (common/gate.py) — rendering integrity.
    # Exactly one frontmatter block, no nested frontmatter, body not wrapped in a code
    # fence, enough headings. These are the two September escapes (96ff01f, 54b8f79):
    # a fenced body is valid Markdown, so CI built it green and it rendered as one
    # <pre><code> block on the live site.
    _gate_findings = _gate.analyze(markdown)
    for f in _gate.errors(_gate_findings):
        validation_errors.append(f"{f['check']}: {f['detail']}")

    if validation_errors:
        error_detail = " | ".join(validation_errors)
        logger.error(json.dumps({"event": "pre_hitl_validation_failed", "errors": validation_errors, "slug": slug}))
        raise ValueError(f"Pre-HITL validation failed for '{title}': {error_detail}")

    # Store draft in S3
    draft_key, draft_sha256 = _review_draft_key(event, markdown, date, slug)
    s3.put_object(
        Bucket=DRAFTS_BUCKET,
        Key=draft_key,
        Body=markdown.encode("utf-8"),
        ContentType="text/markdown",
        Metadata={"sha256": draft_sha256},
    )

    # Build one-click approval/rejection URLs
    encoded_token = urllib.parse.quote(task_token, safe="")
    approve_link = f"{APPROVE_URL}?action=approve&token={encoded_token}"
    reject_link = f"{APPROVE_URL}?action=reject&token={encoded_token}"

    # Generate presigned download URL (valid 7 days, matching HITL timeout)
    download_url = s3.generate_presigned_url(
        "get_object",
        Params={"Bucket": DRAFTS_BUCKET, "Key": draft_key},
        ExpiresIn=604800,  # 7 days
    )

    # Build verification quality summary if available
    verification_block = ""
    quality_pct = None  # stays None when Verify checked no links
    if verification:
        total = verification.get("total_links", 0)
        passed = verification.get("passed", 0)
        repaired = verification.get("repaired", 0)
        warnings = verification.get("warnings", 0)
        failures = verification.get("failures", 0)
        unreachable = verification.get("unreachable", 0)
        precision_unsupported = verification.get("precision_unsupported", 0)
        dated_sources = verification.get("dated_sources", 0)
        min_age = verification.get("min_source_age_days")
        if total > 0:
            reachable = total - unreachable
            quality_pct = round(100 * (passed + repaired) / reachable) if reachable else 0
            status_icon = "✅" if failures == 0 else "⚠️"
            verification_block = (
                f"\n--- CITATION QUALITY ({status_icon}) ---\n"
                f"Links checked: {total}  |  "
                f"Passed: {passed}  |  "
                f"Auto-repaired: {repaired}  |  "
                f"Warnings: {warnings}  |  "
                f"Failures: {failures}  |  "
                f"Unreachable: {unreachable}\n"
                f"Quality score: {quality_pct}%"
                + _citation_notes_block(verification)
                + (f"\n\U0001f501  {repaired} citation(s) were auto-repaired (URL swapped, marked inline with CITATION REPLACED)." if repaired > 0 else "")
                + (f"\n\U0001f522  {precision_unsupported} sentence(s) state a precise figure the source text does not contain \u2014 fix or hedge before approving." if precision_unsupported > 0 else "")
                + (f"\nFreshest source: {min_age} day(s) old ({dated_sources} of {total} sources carry a publish date)." if min_age is not None else "\nSource recency: no cited page exposes a publish date.")
                + "\n---\n"
            )

    # --- Pipeline warnings: zero citations, annotation summary ---
    pipeline_warnings = []

    # Warn if the post has no external citation links at all
    _body_for_check = markdown
    if markdown.startswith("---"):
        _fm_end = markdown.find("---", 3)
        if _fm_end != -1:
            _body_for_check = markdown[_fm_end + 3:]
    _external_links = re.findall(r'\[.+?\]\(https?://', _body_for_check)
    if not _external_links:
        pipeline_warnings.append(
            "\u26a0\ufe0f ZERO external citations \u2014 all claims appear to rely on model knowledge, not verified research. "
            "Manually verify key statistics and sources before approving."
        )

    # Surface annotation counts from quality audit passes
    _insight_count = len(re.findall(r'<!--\s*\u26a1\s*INSIGHT:', markdown))
    _entity_count = len(re.findall(r'<!--\s*\ud83d\udd0d\s*ENTITY CHECK:', markdown))
    _structure_issues = re.findall(r'<!--\s*\u26a0\ufe0f\s*STRUCTURE:(.*?)-->', markdown, re.DOTALL)
    _citation_fails = len(re.findall(r'<!--\s*(\u26a0\ufe0f|\u26a1)\s*CITATION (?:FAIL|WARN):', markdown))
    if _insight_count > 0:
        pipeline_warnings.append(f"\u26a1 {_insight_count} INSIGHT annotation(s) in draft \u2014 weak paragraphs flagged for improvement (search '<!-- \u26a1 INSIGHT')")
    if _entity_count > 0:
        pipeline_warnings.append(f"\ud83d\udd0d {_entity_count} ENTITY CHECK annotation(s) \u2014 unverified named entities (search '<!-- \ud83d\udd0d ENTITY')")
    for _issue in _structure_issues[:3]:
        pipeline_warnings.append(f"\u26a0\ufe0f STRUCTURE note: {_issue.strip()[:160]}")
    if _citation_fails > 0:
        pipeline_warnings.append(f"\u26a0\ufe0f {_citation_fails} citation FAIL/WARN annotation(s) in draft")
    _replaced = len(re.findall(r'<!--\s*\U0001f501\s*CITATION REPLACED:', markdown))
    if _replaced > 0:
        pipeline_warnings.append(f"\U0001f501 {_replaced} citation URL(s) were swapped by auto-repair \u2014 each is marked inline (search '<!-- \U0001f501 CITATION REPLACED'); confirm the new source actually says what the sentence claims")

    # Deterministic prose findings from the shared gate: forbidden phrases, antithesis and
    # three-beat closers, stacked contrasts, spelling convention. Advisory, never blocking.
    # Chart Lambda findings (title/series mismatch, over-long titles): the figure is
    # already rendered, so the reviewer is the only one who can still fix it.
    _chart_warns = [(c.get("filename", ""), w) for c in charts for w in (c.get("warnings") or [])]
    if _chart_warns:
        pipeline_warnings.append(f"\U0001f4ca {len(_chart_warns)} chart finding(s):")
        pipeline_warnings.extend(f"    \u2022 {name}: {w}" for name, w in _chart_warns[:8])

    _gate_warns = _gate.warnings(_gate_findings)
    if _gate_warns:
        pipeline_warnings.append(f"\U0001f9f9 {len(_gate_warns)} deterministic lint finding(s):")
        pipeline_warnings.extend(f"    \u2022 {w['detail']}" for w in _gate_warns[:12])

    warnings_block = ""
    if pipeline_warnings:
        warnings_block = (
            "\n--- PIPELINE WARNINGS ---\n"
            + "\n".join(f"  {w}" for w in pipeline_warnings)
            + "\n---\n"
        )

    scorecard_block = _scorecard_block(evaluation)
    fidelity_block = _fidelity_block(validation_report, author_content, markdown, revision_feedback)

    # Author intent preservation check (Haiku, first 3,000 chars — kept as a cheap second
    # opinion; the Evaluate Lambda's author_intent seat reads the full text).
    intent_check = _check_author_intent(author_content, markdown, revision_feedback)
    intent_block = ""
    if intent_check is not None:
        score = intent_check["score"]
        preserved = intent_check["preserved"]
        drifted = intent_check["drifted"]
        score_icon = "✅" if score >= 8 else ("⚠️" if score >= 5 else "🚨")
        preserved_lines = "\n".join(f"  ✓ {p}" for p in preserved) if preserved else "  (none noted)"
        drifted_lines = "\n".join(f"  ✗ {d}" for d in drifted) if drifted else "  (none noted)"
        intent_block = (
            f"\n--- INTENT CHECK ({score_icon} {score}/10) ---\n"
            f"Preserved:\n{preserved_lines}\n"
            f"Drifted:\n{drifted_lines}\n"
            "---\n"
        )

    # Discoverability: advice only. It runs after every validation above, so it cannot
    # add an error, and review_block returns text whatever happens inside it.
    _constraints = _intent.author_constraints(author_content=author_content, feedback=revision_feedback)
    remaining = getattr(context, "get_remaining_time_in_millis", None)
    discover_block = _discover.review_block(
        markdown,
        slug=slug,
        preserve_source=bool(validation_report.get("preserve_source")),
        ruled_out=[area for area, flag in (("tldr", "no_tldr"), ("links", "no_internal_links")) if _constraints.get(flag)],
        seconds_left=remaining() / 1000 if callable(remaining) else None,
    )

    # Emit CloudWatch quality metrics (always — word count regardless of citation data)
    _emit_pipeline_metrics(
        quality_pct, _count_words(markdown),
        precision_unsupported=verification.get("precision_unsupported") if verification else None,
        min_source_age_days=verification.get("min_source_age_days") if verification else None,
    )

    # Send SNS notification with full post if small enough, summary + download link otherwise.
    # SNS email limit is 256KB. Overhead for action links is ~2KB; guard at 200KB for markdown.
    _SNS_MARKDOWN_LIMIT = 200 * 1024
    subject = f"[Blog Draft] {title}"
    markdown_bytes = markdown.encode("utf-8")

    if len(markdown_bytes) > _SNS_MARKDOWN_LIMIT:
        logger.warning(json.dumps({"event": "notify_draft_truncated", "size_bytes": len(markdown_bytes), "limit_bytes": _SNS_MARKDOWN_LIMIT, "slug": slug}))
        draft_body = f"Draft is too large to include inline ({len(markdown_bytes) // 1024}KB). Download the full draft using the link below."
    else:
        draft_body = f"--- FULL DRAFT ---\n\n{markdown}\n\n--- END DRAFT ---"

    message = f"""A new blog post draft is ready for your review!

Title: {title}
Date: {date}
Draft sha256: {draft_sha256}
{fidelity_block}{warnings_block}{verification_block}{scorecard_block}{intent_block}{discover_block}
{draft_body}

Download as .md file:
{download_url}

--- ACTIONS ---

APPROVE and publish:
{approve_link}

REQUEST REVISIONS (provide feedback):
{APPROVE_URL}?action=revise&token={encoded_token}

REJECT this draft:
{reject_link}

---
This is an automated message from your blog agent.
"""

    sns.publish(
        TopicArn=SNS_TOPIC_ARN,
        Subject=subject[:100],  # SNS subject limit
        Message=message,
    )

    return {
        "notified": True,
        "draft_key": draft_key,
        "draft_sha256": draft_sha256,
        "title": title,
        "slug": slug,
    }
