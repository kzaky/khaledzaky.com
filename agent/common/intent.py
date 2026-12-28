"""Author intent across a run: Avoid directives, revision feedback, frontmatter edits.

The original seed brief is not the last word. A multiline ``Avoid:`` list is a real
constraint, and later reviewer feedback overrides that brief where the two conflict.
Evaluate and Notify judge the draft against the brief plus every accepted revision
note, not the brief alone.
"""

from __future__ import annotations

import json
import logging
import os
import re

logger = logging.getLogger()

_URL_RE = re.compile(r"\[[^\]]*\]\((https?://[^)\s]+)\)")
_BARE_URL_RE = re.compile(r"(?<![(<])\bhttps?://[^\s)\]<>]+")
_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\((https?://[^)\s]+)\)")
_FM_RE = re.compile(r"\A\s*---[ \t]*\n(.*?)\n---[ \t]*(?:\n|\Z)", re.S)
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

FEEDBACK_KEY_SUFFIX = "revision-feedback.json"


def extract_urls(text):
    """Markdown-link and bare URLs, stripped of trailing punctuation."""
    found = []
    for url in _URL_RE.findall(text or "") + _BARE_URL_RE.findall(text or ""):
        cleaned = url.rstrip(".,;:)")
        if cleaned not in found:
            found.append(cleaned)
    return found


def parse_frontmatter_fields(markdown):
    """title, date, description and categories from a draft's YAML frontmatter."""
    m = _FM_RE.match(markdown or "")
    if not m:
        return {}
    out = {}
    for line in m.group(1).split("\n"):
        key, sep, val = line.partition(":")
        if not sep:
            continue
        key, val = key.strip().lower(), val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in "\"'":
            val = val[1:-1].replace('\\"', '"').strip()
        if key == "title" and val:
            out["title"] = val
        elif key == "date" and _DATE_RE.match(val):
            out["date"] = val
        elif key == "description" and val:
            out["description"] = val
        elif key == "categories":
            cats = [c.strip().strip("\"'") for c in val.strip("[]").split(",")]
            cats = [c for c in cats if c]
            if cats:
                out["categories"] = cats
    return out


def parse_frontmatter_edits(feedback):
    """Explicit YAML field edits requested in revision feedback.

    Matches the shapes reviewers actually write, including
    ``Replace the description in the front matter with: "..."``.
    """
    text = feedback or ""
    edits = {}

    desc = _quoted_after(
        text,
        r"(?:replace|change|update|set)\s+(?:the\s+)?(?:front[\s-]*matter\s+)?"
        r"description(?:\s+in\s+the\s+front[\s-]*matter)?\s+(?:with|to)\s*:?\s*",
    ) or _quoted_after(text, r"(?:^|\n)\s*description\s*:\s*")
    if desc:
        edits["description"] = desc

    title = _quoted_after(
        text,
        r"(?:replace|change|update|set)\s+(?:the\s+)?(?:front[\s-]*matter\s+)?"
        r"title(?:\s+in\s+the\s+front[\s-]*matter)?\s+(?:with|to)\s*:?\s*",
    ) or _quoted_after(text, r"(?:^|\n)\s*title\s*:\s*")
    if title:
        edits["title"] = title

    date_m = re.search(
        r"(?:replace|change|update|set)\s+(?:the\s+)?(?:front[\s-]*matter\s+)?"
        r"date(?:\s+in\s+the\s+front[\s-]*matter)?\s+(?:with|to)\s*:?\s*"
        r"[\"']?(\d{4}-\d{2}-\d{2})",
        text,
        re.I,
    ) or re.search(r"(?:^|\n)\s*date\s*:\s*[\"']?(\d{4}-\d{2}-\d{2})", text, re.I)
    if date_m:
        edits["date"] = date_m.group(1)

    cat_m = re.search(
        r"(?:replace|change|update|set)\s+(?:the\s+)?(?:front[\s-]*matter\s+)?"
        r"categor(?:y|ies)(?:\s+in\s+the\s+front[\s-]*matter)?\s+(?:with|to)\s*:?\s*"
        r"(\[[^\]]+\]|[^\n]+)",
        text,
        re.I,
    ) or re.search(r"(?:^|\n)\s*categories\s*:\s*(\[[^\]]+\]|[^\n]+)", text, re.I)
    if cat_m:
        raw = cat_m.group(1).strip().strip("\"'")
        cats = [c.strip().strip("\"'") for c in raw.strip("[]").split(",")]
        cats = [c for c in cats if c]
        if cats:
            edits["categories"] = cats
    return edits


def _quoted_after(text, prefix_re):
    m = re.search(prefix_re + r"[\"“](.+?)[\"”]", text, re.I | re.S)
    if m:
        return m.group(1).strip()
    m = re.search(prefix_re + r"(.+?)(?:\n|$)", text, re.I)
    if not m:
        return ""
    val = m.group(1).strip().strip("\"'")
    return val if val and not val.lower().startswith(("http://", "https://")) else ""


# Headings that plan a post rather than belong to one, as "## Section plan" or a bare
# "SECTION PLAN" line. A trailing parenthetical is allowed: "Cold open (draft, edit freely)".
_PLANNING_HEADING_RE = re.compile(
    r"(?im)^[ \t]*(?:#{1,6}[ \t]+)?(?:\*\*|__)?"
    r"(section plan|cold open|visual concept|thesis|status of the evidence|evidence status(?: and caveats)?"
    r"|sources to link inline|sources verified[^\n(]{0,20})"
    r"[ \t]*(?:\([^\n)]*\))?[ \t]*:?(?:\*\*|__)?[ \t]*$"
)


def is_brief(text):
    """True when the text plans a post: two or more different planning headings."""
    return len({m.group(1).lower() for m in _PLANNING_HEADING_RE.finditer(text or "")}) >= 2


# Notes mode (Draft develops the submission into a post) versus copy-edit mode (Draft keeps
# the author's length within 15%). Draft routes with this and Evaluate tells the author-intent
# seat which one ran, so both read the same rule rather than the seat guessing.
NOTES_MAX_WORDS = 400
# Between NOTES_MAX_WORDS and this, a submission that is mostly bullets or fragments is still
# notes: a 600-word outline copy-edited to within 15% comes back as an outline.
OUTLINE_MAX_WORDS = 800

_BULLET_LINE_RE = re.compile(r"^\s*(?:[-*+\u2022]|\d{1,3}[.)])\s+")
_SENTENCE_END_RE = re.compile(r"[.!?][\"'\u201d\u2019)\]]*(?=\s|$)")
# Wording that addresses the writer rather than the reader: a request, not a finished piece.
_REQUEST_RE = re.compile(
    r"(?i)\b(?:write|draft) (?:me )?(?:a|an|the|this) (?:blog )?(?:post|article|piece)\b"
    r"|\b(?:the|this|my) (?:blog )?(?:post|article|piece|draft) (?:should|must|needs? to)\b"
    r"|\bI want (?:you|the post|this post|it) to\b|\b(?:TODO|TBD)\b|\[\s*\.\.\.\s*\]"
)


def _prose_shape(text):
    """(words, note_line_share, prose_paragraphs, prose_sentences, prose_word_share) of the body."""
    body = _FM_RE.sub("", text or "", count=1)
    body = re.sub(r"```.*?```", "", body, flags=re.S)
    body = re.sub(r"<!--.*?-->", "", body, flags=re.S)
    words = len(body.split())
    lines = [ln for ln in body.splitlines() if ln.strip() and not ln.lstrip().startswith(("#", "|", ">"))]
    # A bullet, or a short line that does not end a sentence, is a note rather than prose.
    note_lines = sum(1 for ln in lines if _BULLET_LINE_RE.match(ln)
                     or (len(ln.split()) < 12 and not _SENTENCE_END_RE.search(ln.rstrip())))
    paragraphs = sentences = prose_words = 0
    for block in re.split(r"\n\s*\n", body):
        block_lines = [ln for ln in block.splitlines() if ln.strip()]
        if not block_lines or block_lines[0].lstrip().startswith(("#", "|", ">")) or _BULLET_LINE_RE.match(block_lines[0]):
            continue
        count = len(_SENTENCE_END_RE.findall(block))
        if count >= 2 and len(block.split()) >= 25:
            paragraphs += 1
            sentences += count
            prose_words += len(block.split())
    return words, (note_lines / len(lines)) if lines else 0.0, paragraphs, sentences, prose_words / max(words, 1)


def reads_as_finished_prose(text):
    """True for a complete piece in continuous paragraphs: copy-edit it, never expand it.

    Two or more real paragraphs, most of the words in them, few bullets or fragments, and no
    wording addressed to the writer ("the post should", "write a post", TODO)."""
    if is_brief(text) or _REQUEST_RE.search(text or ""):
        return False
    _, note_share, paragraphs, sentences, prose_share = _prose_shape(text)
    return paragraphs >= 2 and sentences >= 6 and prose_share >= 0.75 and note_share <= 0.25


def is_notes(author_content):
    """True when Draft should develop the submission into a post rather than copy-edit it.

    Under NOTES_MAX_WORDS anything but finished prose is notes. Up to OUTLINE_MAX_WORDS a
    submission that is mostly bullets or fragments, or plans a post, still is."""
    text = author_content or ""
    words = len(text.split())
    if words == 0 or words >= OUTLINE_MAX_WORDS or reads_as_finished_prose(text):
        return False
    if words < NOTES_MAX_WORDS:
        return True
    return is_brief(text) or _prose_shape(text)[1] >= 0.5


def _requests_figure(brief):
    """True when the brief itself specifies a figure to draw."""
    return bool(
        any(m.group(1).lower() == "visual concept" for m in _PLANNING_HEADING_RE.finditer(brief or ""))
        or re.search(r"\(\s*FIGURE\s*:", brief or "")
    )


def author_constraints(avoid="", author_content="", feedback=""):
    """Scaffolding the author ruled out, unless later revision feedback overrides it.

    ``Avoid:`` may arrive as the ingest field or still sit in the brief (CLI starts,
    or a multiline list ingest used to drop). Closing lines such as
    ``No summary and no closing aphorism`` count too.
    """
    brief = "\n".join(part for part in (avoid, author_content) if part)
    flags = {
        "no_charts": _denied(avoid, r"\bcharts?\b") or _forbids(brief, r"\bcharts?\b"),
        "no_diagrams": _denied(avoid, r"\bdiagrams?\b") or _forbids(brief, r"\bdiagrams?\b")
        or _denied(avoid, r"\bcharts?\b") or _forbids(brief, r"\bcharts?\b"),
        "no_tldr": _denied(avoid, r"\b(?:tl;?dr|summar(?:y|ies))\b")
        or _forbids(brief, r"\b(?:tl;?dr|summar(?:y|ies))\b")
        or bool(re.search(r"\bno summary\b", brief, re.I)),
        "no_new_citations": _denied(avoid, r"\b(?:new citations?|citations?)\b")
        or _forbids(brief, r"\b(?:new citations?|citations?)\b"),
        "no_internal_links": _denied(avoid, r"\binternal links?\b")
        or _forbids(brief, r"\binternal links?\b"),
        "end_plain": bool(re.search(
            r"\b(?:no closing aphorism|end on the last question|no summary)\b", brief, re.I
        )),
    }
    # "No charts that are not in this brief" is not a ban on the figure the brief specifies.
    # Naming diagrams in the Avoid list still is.
    if flags["no_diagrams"] and _requests_figure(author_content) and not _denied(avoid, r"\bdiagrams?\b"):
        flags["no_diagrams"] = False
    # Closing instruction is often outside the Avoid list.
    if re.search(r"\bno summary\b", author_content or "", re.I):
        flags["no_tldr"] = True
        flags["end_plain"] = True

    fb = feedback or ""
    if fb:
        if _asks_for(fb, r"\b(?:chart|figure)s?\b"):
            flags["no_charts"] = False
        if _asks_for(fb, r"\bdiagrams?\b"):
            flags["no_diagrams"] = False
        if _asks_for(fb, r"\btl;?\s?dr\b|\bsummary\b"):
            flags["no_tldr"] = False
        if extract_urls(fb) or re.search(
            r"\b(?:add|keep|approves?).{0,80}\b(?:links?|citations?|urls?)\b", fb, re.I
        ):
            flags["no_new_citations"] = False
            flags["no_internal_links"] = False
    return flags


_ASK_RE = r"\b(?:add|keep|include|insert)\b"
_NEGATION_RE = r"\b(?:no|not|never|without|neither|nor)\b|n[\'\u2019]t\b"


def _asks_for(feedback, item_re):
    """True when one sentence of the feedback asks for the item, and does not refuse it.

    "Do not add any charts" used to match "add ... charts" and lift the author's own
    no-charts rule. Each sentence is read alone, and a negation in the asking clause before
    the item (not after it: "keep the chart, but do not add links") means it is refused.
    """
    for sentence in re.split(r"(?<=[.!?])\s+|[;\n]+", re.sub(r"(?i)tl;dr", "tldr", feedback or "")):
        for m in re.finditer(item_re, sentence, re.I):
            before = sentence[:m.start()]
            asks = [a for a in re.finditer(_ASK_RE, before, re.I) if m.start() - a.end() <= 41]
            if not asks:
                continue
            # From the start of the asking clause: "I do not like the intro, add a chart" asks.
            clause = before[before.rfind(",", 0, asks[-1].start()) + 1:]
            if not re.search(_NEGATION_RE, clause, re.I):
                return True
    return False


def _denied(avoid, item_re):
    """The ingest Avoid field is a deny list, with or without the 'Avoid:' prefix."""
    return bool(avoid and re.search(item_re, avoid, re.I))


def _forbids(text, item_re):
    """True when Avoid / no / without language names this item."""
    if not text:
        return False
    # Stay inside one sentence, list item or table cell: "| No. The seat noted the chart"
    # and "No summary.\n\n## Visual concept (one diagram)" forbid nothing.
    for m in re.finditer(r"\b(?:no|without|avoid)\b", text, re.I):
        clause = re.split(r"[.!?](?=\s|$)|\||\n[ \t]*(?:\n|[-*#]|\d+[.)])", text[m.end():m.end() + 100], maxsplit=1)[0]
        if re.search(rf"^.{{0,80}}{item_re}", clause, re.I | re.S):
            return True
    # "Avoid: ... charts ..." as a list, including a multiline block already joined.
    avoid_m = re.search(r"(?:^|\n)\s*avoid\s*:(.*?)(?:\n\s*\n|\Z)", text, re.I | re.S)
    return bool(avoid_m and re.search(item_re, avoid_m.group(1), re.I))


def combine_author_intent(author_content, revision_feedback=""):
    """Original brief plus accumulated revision notes, for intent grading."""
    brief = (author_content or "").strip()
    notes = (revision_feedback or "").strip()
    if not notes:
        return brief
    header = (
        "AUTHOR REVISION INSTRUCTIONS (authoritative; they override the original "
        "brief where the two conflict, including requests to add links, examples, "
        "or sentences the brief did not contain):"
    )
    if not brief:
        return f"{header}\n{notes}"
    return f"{brief}\n\n{header}\n{notes}"


def restore_feedback_links(body, feedback):
    """Put back markdown links the reviewer supplied that the draft dropped.

    Matches on the link text: if the sentence survived without its hyperlink,
    the reviewer's URL is restored.
    """
    if not body or not feedback:
        return body
    out = body
    for text, url in _MD_LINK_RE.findall(feedback):
        if url in out:
            continue
        # Already linked with this text to a different URL: leave it.
        if re.search(rf"\[{re.escape(text)}\]\(https?://", out):
            continue
        pattern = re.compile(rf"(?<!\[){re.escape(text)}(?!\]\()")
        if pattern.search(out):
            out = pattern.sub(f"[{text}]({url})", out, count=1)
    return out


def strip_unsolicited_links(body, allowed_urls):
    """Unwrap markdown links whose URL the author did not supply."""
    allowed = {u.rstrip(".,;:)") for u in (allowed_urls or [])}

    def repl(m):
        url = m.group(2).rstrip(".,;:)")
        return m.group(0) if url in allowed else m.group(1)

    return _MD_LINK_RE.sub(repl, body or "")


def strip_forbidden_scaffolding(body, constraints):
    """Remove TL;DR / chart / diagram scaffolding the author ruled out."""
    out = body or ""
    if constraints.get("no_tldr"):
        out = re.sub(
            r"(?im)^(?:>\s*)?(?:\*\*|__)?TL;DR(?:\*\*|__)?\s*:?.*(?:\n>.*)*\n*",
            "",
            out,
            count=1,
        )
        out = re.sub(
            r"(?im)^##\s*TL;DR[^\n]*\n+(?:[^\n#].*\n+)?",
            "",
            out,
            count=1,
        )
    if constraints.get("no_charts"):
        out = re.sub(r"\n*<!--\s*CHART:.*?-->\n*", "\n\n", out, flags=re.S)
    if constraints.get("no_diagrams"):
        out = re.sub(r"\n*<!--\s*DIAGRAM:.*?-->\n*", "\n\n", out, flags=re.S)
    return re.sub(r"\n{3,}", "\n\n", out).strip() + ("\n" if out.endswith("\n") else "")


def requested_phrases(feedback, min_len=24):
    """Quoted or otherwise distinctive strings the reviewer asked to keep."""
    phrases = []
    for m in re.finditer(r"[\"“](.{12,}?)[\"”]", feedback or ""):
        phrases.append(m.group(1).strip())
    for text, _url in _MD_LINK_RE.findall(feedback or ""):
        if len(text) >= 8:
            phrases.append(text)
    return [p for p in phrases if len(p) >= min_len or p in (feedback or "")]


def repair_undoes_feedback(before, after, feedback):
    """True when a repair dropped a URL or quoted phrase the reviewer required."""
    if not feedback:
        return False
    before_urls, after_urls = set(extract_urls(before)), set(extract_urls(after))
    requested = set(extract_urls(feedback))
    if requested & before_urls - after_urls:
        return True
    return any(phrase in (before or "") and phrase not in (after or "") for phrase in requested_phrases(feedback))


def feedback_s3_key(run_id):
    return f"runs/{run_id}/{FEEDBACK_KEY_SUFFIX}"


def load_revision_feedback(event):
    """Accumulated revision notes from the event, else from the run's S3 sidecar."""
    inline = (event or {}).get("revision_feedback") or ""
    latest = (event or {}).get("feedback") or ""
    if inline:
        return inline if not latest or latest in inline else f"{inline}\n\n{latest}"
    rid = (event or {}).get("run_id")
    stored = _read_feedback_history(rid) if rid else []
    parts = list(stored)
    if latest and (not parts or parts[-1] != latest):
        parts.append(latest)
    return "\n\n".join(parts)


def record_revision_feedback(event, feedback):
    """Append this round's feedback to the run sidecar. Best-effort; never raises."""
    rid = (event or {}).get("run_id")
    text = (feedback or "").strip()
    if not rid or not text:
        return load_revision_feedback({**(event or {}), "feedback": text})
    history = _read_feedback_history(rid)
    if not history or history[-1] != text:
        history.append(text)
        _write_feedback_history(rid, history)
    return "\n\n".join(history)


def _bucket():
    return os.environ.get("DRAFTS_BUCKET", "")


def _read_feedback_history(run_id):
    bucket = _bucket()
    if not bucket or not run_id:
        return []
    try:
        import boto3
        s3 = boto3.client("s3")
        key = feedback_s3_key(run_id)
        # A first draft has no sidecar yet. Without s3:ListBucket, S3 answers a missing
        # key with AccessDenied rather than NoSuchKey, which logged a false failure on
        # every run. List the exact key first (the roles may list runs/*), so a missing
        # sidecar is an ordinary empty history and a real denial still warns.
        listed = s3.list_objects_v2(Bucket=bucket, Prefix=key, MaxKeys=1)
        if not any(o.get("Key") == key for o in listed.get("Contents") or []):
            return []
        obj = s3.get_object(Bucket=bucket, Key=key)
        data = json.loads(obj["Body"].read().decode("utf-8"))
        items = data.get("feedback") if isinstance(data, dict) else data
        return [str(x) for x in (items or []) if str(x).strip()]
    except Exception as e:
        if "NoSuchKey" not in str(e) and "NoSuchKey" not in type(e).__name__:
            logger.warning(json.dumps({"event": "revision_feedback_load_failed", "error": str(e)[:160]}))
        return []


def _write_feedback_history(run_id, history):
    bucket = _bucket()
    if not bucket or not run_id:
        return
    try:
        import boto3
        body = json.dumps({"feedback": history}, ensure_ascii=False).encode("utf-8")
        boto3.client("s3").put_object(
            Bucket=bucket, Key=feedback_s3_key(run_id), Body=body, ContentType="application/json"
        )
    except Exception as e:
        logger.warning(json.dumps({"event": "revision_feedback_store_failed", "error": str(e)[:160]}))
