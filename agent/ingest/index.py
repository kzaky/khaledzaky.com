"""
Ingest Lambda — Receives inbound emails via SES, parses the topic and notes,
and triggers the blog agent Step Functions pipeline.

Expected email format:
  Subject: The blog topic or title idea
  Body: Your draft, bullets, ideas, or stream of consciousness.
         The agent will use this as the skeleton and polish it in your voice.

Optional directives in the body (parsed and removed from content):
  Categories: tech, cloud, leadership
  Tone: more technical | conversational | opinionated
  Hero: yes  (triggers hero image generation)
  Goal: what the reader should walk away understanding
  Avoid: vendor comparisons, hype language  (comma-separated, or a following bullet list)
  Analogies: distributed tracing, microservices  (optional seed analogies)

A finished article may start with its own frontmatter block (--- ... ---). Directives
are then read only from the text after it; the block goes to the draft step, which uses
its date, description and categories.

Only emails from the allowed sender are processed, and only when SES's receipt
verdicts show the message really came from that sender's domain: DMARC PASS, or both
SPF and DKIM PASS. gmail.com publishes DMARC p=none, so the envelope sender alone is
spoofable, and a spoofed "finished article" would pass through preserve mode verbatim.
Missing verdicts fail closed.
"""

import email
import json
import logging
import os
import re
from email import policy
from urllib.parse import unquote

import boto3

logger = logging.getLogger()
logger.setLevel(logging.INFO)

s3 = boto3.client("s3")
sfn = boto3.client("stepfunctions")

STATE_MACHINE_ARN = os.environ.get("STATE_MACHINE_ARN", "")
ALLOWED_SENDER = os.environ.get("ALLOWED_SENDER", "")
SES_BUCKET = os.environ.get("SES_BUCKET", "")


def handler(event, context):
    """
    Triggered by SES inbound email rule.
    SES stores the raw email in S3, then invokes this Lambda.
    """
    # deploy-lambda.sh's import check; an SES event has no top-level "smoke".
    if event.get("smoke") is True:
        return {"smoke": True, "stage": "ingest"}

    for record in event.get("Records", []):
        ses_event = record.get("ses", {})
        mail = ses_event.get("mail", {})
        message_id = mail.get("messageId", "")

        # Verify sender — fail closed if ALLOWED_SENDER is not configured
        sender = mail.get("source", "")
        if not ALLOWED_SENDER:
            logger.error("ALLOWED_SENDER not configured — rejecting all inbound email")
            raise RuntimeError("ALLOWED_SENDER not configured — rejecting all inbound email")
        if sender.lower() != ALLOWED_SENDER.lower():
            logger.warning("Ignoring email from unauthorized sender: %s", sender)
            raise PermissionError(f"Unauthorized sender: {sender}")

        # Verify authentication — the sender string is attacker-controlled.
        receipt = ses_event.get("receipt") or {}
        ok, verdicts = _authenticated(receipt)
        if not ok:
            # Never log the body or subject of a rejected message: it is untrusted input.
            logger.warning(json.dumps({"event": "ingest_rejected_unauthenticated", "messageId": message_id,
                                       "sender": sender, "verdicts": verdicts}))
            raise PermissionError(f"Unauthenticated message from {sender}: {verdicts}")

        # Fetch raw email from S3
        if not SES_BUCKET or not message_id:
            raise RuntimeError(f"Missing SES_BUCKET ({SES_BUCKET!r}) or messageId ({message_id!r})")

        obj = s3.get_object(Bucket=SES_BUCKET, Key=f"inbound/{message_id}")
        raw_email = obj["Body"].read().decode("utf-8", errors="replace")

        # Parse email
        msg = email.message_from_string(raw_email, policy=policy.default)
        subject = msg.get("subject", "").strip()
        body = _get_text_body(msg).strip()

        if not subject:
            raise ValueError("Empty subject line — cannot determine blog topic")

        # Parse directives from body
        d, author_content = _split_directives(body)
        categories, tone, hero = d["categories"], d["tone"], d["hero"]
        goal, avoid, analogies = d["goal"], d["avoid"], d["analogies"]

        # Trigger Step Functions
        sfn_input = {
            "topic": subject,
            "categories": categories,
            "author_content": author_content,
        }
        if tone:
            sfn_input["tone"] = tone
        if hero:
            sfn_input["generate_hero"] = True
        if goal:
            sfn_input["goal"] = goal
        if avoid:
            sfn_input["avoid"] = avoid
        if analogies:
            sfn_input["analogies"] = analogies

        execution = sfn.start_execution(
            stateMachineArn=STATE_MACHINE_ARN,
            input=json.dumps(sfn_input),
        )

        logger.info(json.dumps({"event": "ingest_success", "topic": subject[:100], "executionArn": execution['executionArn']}))
        return {
            "processed": True,
            "topic": subject,
            "executionArn": execution["executionArn"],
        }

    raise RuntimeError("No records in event")


def _verdict(receipt, key):
    v = receipt.get(key)
    status = v.get("status") if isinstance(v, dict) else None
    return status.upper() if isinstance(status, str) else "MISSING"


def _authenticated(receipt):
    """(ok, verdicts) from an SES receipt. Pass on DMARC PASS, or on SPF PASS and DKIM
    PASS together; anything else, including absent verdicts, fails closed."""
    verdicts = {k: _verdict(receipt, k) for k in ("dmarcVerdict", "spfVerdict", "dkimVerdict")}
    ok = verdicts["dmarcVerdict"] == "PASS" or (verdicts["spfVerdict"] == "PASS" and verdicts["dkimVerdict"] == "PASS")
    return ok, verdicts


# Mail clients can rewrite links in the plain-text part into tracking redirects:
# Gmail as https://www.google.com/url?q=<encoded target>&source=gmail&ust=...&sa=E,
# Outlook as https://<region>.safelinks.protection.outlook.com/?url=<encoded target>&...
# A post that keeps them sends every reader through the redirect (fixed by hand in 9803609).
_REDIRECT_RE = re.compile(
    r"https?://(?:www\.)?google\.com/url\?q=([^&\s)]+)[^\s)]*"
    r"|https?://[\w.-]*safelinks\.protection\.outlook\.com/\?url=([^&\s)]+)[^\s)]*"
)


def _unwrap_redirects(text):
    """Replace mail-client redirect links with the URL they point to."""
    return _REDIRECT_RE.sub(lambda m: unquote(m.group(1) or m.group(2)), text)


# Mail clients hard-wrap the plain-text part at 72 to 78 columns. Markdown reads most of
# those breaks as spaces, but not all: a wrapped table row stops being a row, and a link
# whose "](" and URL land on different lines is invisible to every stage that looks for
# "](http" (Verify checked none of the 21 links in the post 9803609 repaired, and the gate
# reported "no external links").
_WRAP_MAX_WIDTH = 80
_WRAP_MIN_LINES = 20
_FENCE_RE = re.compile(r"^\s*(?:```|~~~)")
_BLOCK_START_RE = re.compile(r"^\s*(?:#{1,6}\s|>|[-*+]\s|\d+[.)]\s|\||!\[|<!--|(?:-{3,}|\*{3,}|_{3,}|={3,})\s*$)")
# CommonMark: an ordered list can interrupt a paragraph only when it starts at 1. A wrapped
# line that happens to begin "24. Haiku ..." is the rest of a sentence, not item 24.
_ORDERED_START_RE = re.compile(r"^\s*(\d+)[.)]\s")
_LIST_ITEM_RE = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s")
_FRONTMATTER_RE = re.compile(r"\A---[ \t]*\n.*?\n---[ \t]*(?:\n|\Z)", re.S)
_SPLIT_LINK_RE = re.compile(r"\]\(\s+(https?://[^\s)]+)\s*\)|\]\((https?://[^\s)]+)\s+\)")


_BOLD_DIRECTIVE_RE = re.compile(
    r"^\s*(\*\*|__)(categories|tone|hero|goal|avoid|analogies)\s*(?::\s*\1|\1\s*:)[ \t]*(.*)$", re.I)


def _plain_header_directives(text):
    """Rewrite ``**Goal:** ...`` as ``Goal: ...`` in the header of a Markdown brief.

    A brief written in Markdown bolds its directives, and none were read (2026-12-20: the
    Goal, Tone and Avoid blocks came back printed in the post). Only the header counts, up
    to the first line that is not blank, the H1 title, a directive or a directive's list,
    so a bold "Goal:" inside the prose of a finished article stays prose.
    """
    lines = text.split("\n")
    in_directive = False
    for i, line in enumerate(lines):
        stripped = line.strip()
        m = _BOLD_DIRECTIVE_RE.match(line)
        if m:
            lines[i] = f"{m.group(2)}: {m.group(3)}".rstrip()
            in_directive = True
        elif not stripped or re.match(r"#\s", stripped):
            continue
        elif re.match(r"(?i)(categories|tone|hero|goal|avoid|analogies):", stripped):
            in_directive = True
        elif not (in_directive and re.match(r"[-*]\s", stripped)):
            break
    return "\n".join(lines)


def _split_directives(body):
    """Return (directives, author_content): the optional directive lines parsed out of the
    body, and the body without them.

    A finished article can arrive with its own frontmatter block. Its `categories:` (or
    any other key that looks like a directive) is frontmatter, not a directive: directives
    are parsed only from the text after the block, and the block is passed through whole
    for the draft step to read."""
    d = {"categories": [], "tone": "", "hero": False, "goal": "", "avoid": "", "analogies": ""}
    fm = _FRONTMATTER_RE.match(body)
    head, rest = (fm.group(0), body[fm.end():]) if fm else ("", body)
    if not fm:
        rest = _plain_header_directives(rest)

    directive_lines = []
    lines = rest.split("\n")
    i = 0
    while i < len(lines):
        line = lines[i]
        line_lower = line.lower().strip()
        key = None
        if line_lower.startswith("categories:"):
            key = "categories"
        elif line_lower.startswith("tone:"):
            key = "tone"
        elif line_lower.startswith("hero:"):
            key = "hero"
        elif line_lower.startswith("goal:"):
            key = "goal"
        elif line_lower.startswith("avoid:"):
            key = "avoid"
        elif line_lower.startswith("analogies:"):
            key = "analogies"
        if not key:
            i += 1
            continue
        value = line.split(":", 1)[1].strip()
        consumed = [line]
        # A directive whose value is empty continues onto the following list
        # items: "Avoid:" then "- New citations, charts" was previously dropped.
        if not value and key in ("avoid", "goal", "analogies", "categories"):
            j = i + 1
            extras = []
            while j < len(lines):
                nxt = lines[j]
                nxt_stripped = nxt.strip()
                nxt_lower = nxt_stripped.lower()
                if not nxt_stripped:
                    if extras:
                        break
                    j += 1
                    continue
                if nxt_lower.startswith(("categories:", "tone:", "hero:", "goal:", "avoid:", "analogies:")):
                    break
                if nxt_stripped.startswith("#"):
                    break
                if nxt_stripped.startswith(("-", "*")) or nxt.startswith((" ", "\t")):
                    extras.append(nxt_stripped.lstrip("-* ").strip())
                    consumed.append(nxt)
                    j += 1
                    continue
                if not extras:
                    extras.append(nxt_stripped)
                    consumed.append(nxt)
                    j += 1
                    continue
                break
            value = ", ".join(x for x in extras if x)
            i = j - 1
        if key == "categories":
            d["categories"] = [c.strip().lower() for c in value.split(",") if c.strip()]
        elif key == "tone":
            d["tone"] = value
        elif key == "hero":
            d["hero"] = value.lower() in ("yes", "true", "1")
        else:
            d[key] = value
        directive_lines.extend(consumed)
        i += 1

    # Remove directive lines from author content (never from the frontmatter block)
    for dl in directive_lines:
        rest = rest.replace(dl, "", 1)
    return d, (head + rest).strip()


def _starts_block(line, block_first):
    """True when `line` opens a new Markdown block after the block that began with
    `block_first`. A numbered marker other than 1 only starts an item inside a list."""
    if not _BLOCK_START_RE.match(line):
        return False
    m = _ORDERED_START_RE.match(line)
    return not (m and int(m.group(1)) != 1 and not _LIST_ITEM_RE.match(block_first))


def _wrap_width(lines):
    """The column the text was hard-wrapped at, or 0 when it was not hard-wrapped.

    Wrapped text has many lines and nearly all of them stop at the same column. Lines with
    no space in them (a bare URL) cannot be wrapped, so they do not count either way."""
    lengths = [len(ln) for ln in lines if " " in ln.strip()]
    if len(lengths) < _WRAP_MIN_LINES:
        return 0
    fitting = [n for n in lengths if n <= _WRAP_MAX_WIDTH]
    if len(fitting) < 0.9 * len(lengths):
        return 0
    # The 95th percentile, not the longest line: a few lines overshoot the client's limit
    # by a character (3 of 233 did in the post 9803609 repaired).
    width = sorted(fitting)[int(0.95 * (len(fitting) - 1))]
    near = sum(1 for n in fitting if n >= width - 12)
    return width if near >= 0.3 * len(fitting) else 0


def _reflow_hard_wraps(text):
    """Rejoin lines a mail client wrapped; text that was not hard-wrapped is returned as is.

    A break is a wrap when the next word would not have fit on the line. A break before a
    new block (heading, list item, quote, table row, rule) is kept, and so is everything
    inside a code fence. Table rows are rejoined until they close with a pipe."""
    lines = text.split("\n")
    outside, fenced = [], False
    for ln in lines:
        if _FENCE_RE.match(ln):
            fenced = not fenced
        elif not fenced:
            outside.append(ln)
    width = _wrap_width(outside)
    if not width:
        return text

    out, fenced, i = [], False, 0
    table_pipes = 0  # pipes in the current table's first row; 0 outside a table
    while i < len(lines):
        cur = lines[i]
        i += 1
        if _FENCE_RE.match(cur):
            fenced = not fenced
            out.append(cur)
            continue
        if fenced or not cur.strip():
            table_pipes = 0
            out.append(cur)
            continue
        in_table = cur.lstrip().startswith("|")
        first = cur  # the block's first physical line
        last = cur  # the physical line the next break follows
        while i < len(lines):
            nxt = lines[i]
            if not nxt.strip() or _FENCE_RE.match(nxt):
                break
            if in_table:
                # A row is whole when it closes with a pipe and has as many cells as the
                # first row (which is whole when the line after it starts a row).
                closed = cur.rstrip().endswith("|")
                if closed and (cur.count("|") >= table_pipes if table_pipes else nxt.lstrip().startswith("|")):
                    break
            elif (_starts_block(nxt, first) or last.endswith(("  ", "\\"))
                  or len(last) + 1 + len(nxt.split()[0]) <= width):
                break  # a new block, a deliberate hard break, or the next word would have fit
            cur = cur.rstrip() + " " + nxt.strip()
            last = nxt
            i += 1
        table_pipes = (table_pipes or cur.count("|")) if in_table else 0
        out.append(cur)
    return "\n".join(out)


def _normalize_text(text):
    """Undo what mail transport did to the author's Markdown: CRLF line endings, hard
    wraps, links split from their URL, and tracking redirects."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _reflow_hard_wraps(text)
    text = _SPLIT_LINK_RE.sub(lambda m: f"]({m.group(1) or m.group(2)})", text)
    return _unwrap_redirects(text)


def _get_text_body(msg):
    """Extract plain text body from email message, normalized for the pipeline."""
    return _normalize_text(_get_raw_text_body(msg))


def _get_raw_text_body(msg):
    """Extract plain text body from email message."""
    if msg.is_multipart():
        for part in msg.walk():
            content_type = part.get_content_type()
            if content_type == "text/plain":
                payload = part.get_payload(decode=True)
                if payload:
                    return payload.decode("utf-8", errors="replace")
        return ""
    else:
        payload = msg.get_payload(decode=True)
        if payload:
            return payload.decode("utf-8", errors="replace")
        return ""
