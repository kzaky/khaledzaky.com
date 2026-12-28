"""
Chart Lambda — Extracts data points from the draft blog post and renders
SVG charts and conceptual diagrams. Charts are saved to S3 and their paths
are embedded back into the markdown.

Renderers are in the `renderers/` package — each chart/diagram type has its
own module for readability and testability.

Charts are deterministic: same data = same chart every time.
"""

import json
import logging
import os
import re

import artifacts
import boto3
from renderers import _escape_xml
from renderers.architecture import render_architecture_diagram
from renderers.bar import render_bar_chart
from renderers.bar import title_warnings as bar_title_warnings
from renderers.comparison import render_comparison_diagram
from renderers.convergence import render_convergence_diagram
from renderers.explainer import (
    explainer_alt_text,
    render_paths_diagram,
    render_scorecard_diagram,
    render_steps_diagram,
)
from renderers.flow import render_flow_diagram
from renderers.framework import render_framework_diagram
from renderers.pie import render_pie_chart
from renderers.pie import title_warnings as pie_title_warnings
from renderers.progression import render_progression_diagram
from renderers.scenes import (
    render_cases_diagram,
    render_contrast_diagram,
    render_share_diagram,
    scene_alt_text,
)
from renderers.stack import render_stack_diagram
from renderers.timeline import render_timeline_diagram
from renderers.venn import render_venn_diagram

logger = logging.getLogger()
logger.setLevel(logging.INFO)

_URL_RE = re.compile(r'\]\((https?://[^)\s]+)\)')
_PLACEHOLDER_RE = re.compile(r"<!--\s*(?:CHART|DIAGRAM):.*?-->", re.DOTALL)

s3 = boto3.client("s3")
DRAFTS_BUCKET = os.environ.get("DRAFTS_BUCKET", "")


def _dedash(text):
    """The author never uses em or en dashes and the gate rejects them in prose, so a
    caption or alt text built from research data ("Fiddler AI — Failure Rate", "70–90%")
    swaps them: a range becomes "to", any other dash a comma."""
    text = re.sub(r"(\d)\s*[–—]\s*(\d)", r"\1 to \2", text or "")
    return re.sub(r"\s*[–—]\s*", ", ", text)


def _review_fields(rid, result):
    """The reviewed draft's hash and key travel in state to Notify (which stores it there)
    and to Publish (which refuses anything else); Notify's own output is replaced by the
    approval callback, so it cannot carry them."""
    digest = artifacts.sha256_hex(result.get("markdown", ""))
    return {"markdown_sha256": digest, "review_key": artifacts.review_key(rid, digest)}


@artifacts.stage(
    "chart",
    inputs={"markdown_ref": {"markdown": "markdown"}, "research_ref": {"research": "research"}},
    large=("markdown",),
    extra=_review_fields,
)
def handler(event, context):
    """
    Input event:
    {
        "title": "...",
        "slug": "...",
        "categories": [...],
        "description": "...",
        "markdown": "complete markdown with <!-- CHART: ... --> placeholders",
        "date": "YYYY-MM-DD",
        "research": "research notes containing data_points section"
    }

    Output: same as input but with chart placeholders replaced by image references,
    plus a "charts" array listing generated chart paths.
    """
    markdown = event.get("markdown", "")
    research = event.get("research", "")
    slug = event.get("slug", "untitled")
    date = event.get("date", "")

    # Find all chart placeholders in the markdown
    # Keep each placeholder's exact text so it is replaced or removed verbatim:
    # rebuilding it as f"<!-- CHART: {desc} -->" missed comments with other spacing,
    # which then stayed in the post and failed check:render.
    chart_pattern = re.compile(r"<!--\s*CHART:\s*(.+?)\s*-->", re.DOTALL)
    chart_found = list(chart_pattern.finditer(markdown))
    chart_matches = [m.group(1) for m in chart_found]
    chart_matches_raw = [m.group(0) for m in chart_found]

    # Find all diagram placeholders in the markdown
    diagram_pattern = re.compile(r"<!--\s*DIAGRAM:\s*(.+?)\s*-->", re.DOTALL)
    diagram_found = list(diagram_pattern.finditer(markdown))
    diagram_matches = [m.group(1) for m in diagram_found]
    diagram_matches_raw = [m.group(0) for m in diagram_found]

    logger.info("Found %d chart placeholder(s) and %d diagram placeholder(s) in markdown", len(chart_matches), len(diagram_matches))

    # Also extract structured data points from research
    data_points = _extract_data_points(research)
    logger.info("Extracted %d data point(s) from research", len(data_points))
    for dp in data_points:
        logger.info("  Data point: %s — values: %s — type: %s", dp.get('description', '?'), dp.get('values', []), dp.get('chart_type', '?'))

    charts_generated = []
    unrendered = []  # placeholders swapped for a reviewer note instead of a figure
    updated_markdown = markdown

    # --- Process chart placeholders (numeric data) ---
    for i, chart_desc in enumerate(chart_matches):
        matched_data = _match_data_point(chart_desc, data_points)
        logger.info("Chart %d: desc='%s...' — matched=%s", i+1, chart_desc[:80], 'yes' if matched_data else 'no')

        if matched_data:
            # Hard guard: skip charts with no verifiable source.
            # "General knowledge" / "training data" sources mean the data was hallucinated.
            source = matched_data.get("source", "").strip()
            _source_lower = source.lower()
            _unverified_sources = ("general knowledge", "training data", "model knowledge", "llm", "ai generated", "unknown")
            if not source or any(_source_lower.startswith(s) for s in _unverified_sources):
                logger.warning("Chart %d skipped — source is unverifiable ('%s'): %s", i+1, source, chart_desc[:80])
                updated_markdown = _note_unrendered(updated_markdown, chart_matches_raw[i], f"{slug}-chart-{i + 1}", chart_desc,
                                                    f"chart not drawn: its data source is unverifiable ({source or 'none'}); placeholder removed from the post", unrendered)
                continue

            chart_filename = f"{slug}-chart-{i + 1}.svg"
            chart_s3_key = f"charts/{date}-{chart_filename}"
            chart_public_path = f"/postimages/charts/{chart_filename}"

            try:
                svg_content = _render_chart(matched_data, chart_desc)
                if not svg_content:
                    raise ValueError("renderer returned no SVG")

                if DRAFTS_BUCKET:
                    s3.put_object(
                        Bucket=DRAFTS_BUCKET,
                        Key=chart_s3_key,
                        Body=svg_content.encode("utf-8"),
                        ContentType="image/svg+xml",
                    )

                caption = f"*Source: {_dedash(source)}*"
                replacement = f"![{_dedash(chart_desc)}]({chart_public_path})\n{caption}"

                if chart_public_path in updated_markdown:
                    logger.info("Chart %d: image already in markdown — skipping duplicate insertion", i+1)
                    updated_markdown = _drop_placeholder(updated_markdown, chart_matches_raw[i])
                else:
                    updated_markdown = updated_markdown.replace(chart_matches_raw[i], replacement, 1)

                chart_entry = {
                    "filename": chart_filename,
                    "s3_key": chart_s3_key,
                    "public_path": chart_public_path,
                    "description": chart_desc,
                    "source": source,
                }
                _warns = _chart_warnings(matched_data, chart_desc)
                if _warns:
                    chart_entry["warnings"] = _warns
                    logger.warning(json.dumps({"event": "chart_warnings", "filename": chart_filename, "warnings": _warns}))
                charts_generated.append(chart_entry)

            except Exception as e:
                logger.error("Failed to generate chart %d: %s", i + 1, e)
                updated_markdown = _note_unrendered(updated_markdown, chart_matches_raw[i], f"{slug}-chart-{i + 1}", chart_desc,
                                                    f"chart not drawn: rendering failed ({str(e)[:120]}); placeholder removed from the post", unrendered)
        else:
            # A leftover <!-- CHART: --> comment fails check:render and with it the whole
            # site deploy, so an unmatched placeholder is removed and the reviewer told.
            logger.info("Chart %d: no matching data point found — placeholder removed from the post", i+1)
            updated_markdown = _note_unrendered(updated_markdown, chart_matches_raw[i], f"{slug}-chart-{i + 1}", chart_desc,
                                                "chart not drawn: no matching data point in the research; placeholder removed from the post", unrendered)

    # --- Process diagram placeholders (conceptual visuals) ---
    for i, diagram_spec in enumerate(diagram_matches):
        diagram_filename = f"{slug}-diagram-{i + 1}.svg"
        diagram_s3_key = f"charts/{date}-{diagram_filename}"
        diagram_public_path = f"/postimages/charts/{diagram_filename}"

        try:
            reasons = []
            svg_content = _render_diagram(diagram_spec, reasons)
            if not svg_content:
                logger.info("Diagram %d: could not parse spec — placeholder removed from the post", i+1)
                why = reasons[0] if reasons else "the spec could not be parsed"
                updated_markdown = _note_unrendered(updated_markdown, diagram_matches_raw[i], f"{slug}-diagram-{i + 1}", diagram_spec,
                                                    f"diagram not drawn: {why}; placeholder removed from the post", unrendered)
                continue

            if DRAFTS_BUCKET:
                s3.put_object(
                    Bucket=DRAFTS_BUCKET,
                    Key=diagram_s3_key,
                    Body=svg_content.encode("utf-8"),
                    ContentType="image/svg+xml",
                )

            # Build alt text from the spec's first field (type) and second field (title/header)
            parts, _ = _spec_fields(diagram_spec)
            alt_text = _diagram_alt(diagram_spec)
            replacement = f"![{alt_text}]({diagram_public_path})"

            if diagram_public_path in updated_markdown:
                logger.info("Diagram %d: image already in markdown — skipping duplicate insertion", i+1)
                updated_markdown = _drop_placeholder(updated_markdown, diagram_matches_raw[i])
            else:
                updated_markdown = updated_markdown.replace(diagram_matches_raw[i], replacement, 1)

            charts_generated.append({
                "filename": diagram_filename,
                "s3_key": diagram_s3_key,
                "public_path": diagram_public_path,
                "description": alt_text,
                "type": "diagram",
            })
            logger.info("Diagram %d: rendered %s diagram — %s", i+1, parts[0] if parts else '?', diagram_filename)

        except Exception as e:
            logger.error("Failed to generate diagram %d: %s", i + 1, e)
            updated_markdown = _note_unrendered(updated_markdown, diagram_matches_raw[i], f"{slug}-diagram-{i + 1}", diagram_spec,
                                                f"diagram not drawn: rendering failed ({str(e)[:120]}); placeholder removed from the post", unrendered)

    # Self-healing: if 0 placeholders were found but the markdown already has
    # chart/diagram image references (e.g. after a Revise loop where the first
    # GenerateCharts run already replaced placeholders with image tags),
    # reconstruct the charts list so Publish can still commit the SVGs.
    # The template doesn't pass $.chart_output.charts to the second chart run,
    # so we can't rely on prior_charts from the event — scan the markdown instead.
    if not charts_generated:
        _img_re = re.compile(
            r'!\[[^\]]*\]\(/postimages/charts/(' + re.escape(slug) + r'-(?:chart|diagram)-\d+\.svg)\)'
        )
        found = _img_re.findall(updated_markdown)
        # A revision that changed the title changes the slug, but the figures keep the
        # names they were rendered under. Take those too when their SVG is in S3.
        for other in re.findall(r'!\[[^\]]*\]\(/postimages/charts/([a-z0-9][a-z0-9-]*-(?:chart|diagram)-\d+\.svg)\)',
                                updated_markdown):
            if other not in found and _rendered_svg_exists(f"charts/{date}-{other}"):
                found.append(other)
        for existing_filename in found:
            charts_generated.append({
                "filename": existing_filename,
                "s3_key": f"charts/{date}-{existing_filename}",
                "public_path": f"/postimages/charts/{existing_filename}",
                "description": "",
                "source": "reconstructed",
            })
        if charts_generated:
            logger.info(
                "Reconstructed %d chart(s) from existing markdown image references (post-revision pass)",
                len(charts_generated),
            )

    # Pass through all original fields plus updates
    # Merge with any charts already in the event (e.g. from a prior Chart run before VerifyCitations)
    # to avoid losing charts generated in the first pass when re-running post-revision.
    prior_charts = event.get("charts", [])
    prior_filenames = {c.get("filename") for c in prior_charts}
    merged_charts = prior_charts + [c for c in charts_generated if c.get("filename") not in prior_filenames]

    # Only the fields downstream states read. Echoing the whole event carried the ~49 KB
    # research notes through every later state.
    result = {k: event.get(k, "") for k in ("title", "slug", "description", "date")}
    result["categories"] = event.get("categories", [])
    result["markdown"] = updated_markdown
    result["charts"] = merged_charts
    result["chart_validation"] = _validate_substitution_only(markdown, updated_markdown)
    result["chart_warnings"] = [f"{u['name']}: {u['warning']}" for u in unrendered]

    return result


def _rendered_svg_exists(key):
    """True when a figure rendered by an earlier run is stored under this key."""
    if not DRAFTS_BUCKET:
        return False
    try:
        s3.head_object(Bucket=DRAFTS_BUCKET, Key=key)
        return True
    except Exception:
        return False


def _drop_placeholder(markdown, placeholder):
    """Remove one placeholder comment, and the blank line it would leave behind."""
    for candidate in (f"{placeholder}\n\n", f"{placeholder}\n", placeholder):
        if candidate in markdown:
            return markdown.replace(candidate, "", 1)
    return markdown


def _note_unrendered(markdown, placeholder, name, spec, warning, unrendered):
    """Swap a placeholder this run could not draw for a reviewer note.

    A leftover <!-- CHART: --> or <!-- DIAGRAM: --> comment passes review (the gate only
    errors on placeholders in published posts), survives Publish, and then fails
    check:render, which stops the deploy of every page on the site. The placeholder is
    replaced by a `<!-- ⚠️ STRUCTURE: ... -->` note instead: Notify lists STRUCTURE notes
    in the review email, and Publish strips them, so the reviewer sees the figure is gone
    and the post ships clean. The warning is also returned in `chart_warnings`.
    """
    unrendered.append({"name": name, "spec": spec[:200], "warning": warning})
    logger.warning(json.dumps({"event": "chart_not_rendered", "name": name, "warning": warning, "spec": spec[:200]}))
    label = re.sub(r"\s+", " ", spec).strip()[:80].replace("--", "-")
    note = f"<!-- \u26a0\ufe0f STRUCTURE: {name}: {warning.replace('--', '-')} (spec: {label}) -->"
    if placeholder in markdown:
        return markdown.replace(placeholder, note, 1)
    return markdown


def _validate_substitution_only(before, after):
    """Confirm this stage only substituted placeholders and inserted image references.

    This stage runs after the Draft Lambda's source-fidelity gate, so nothing downstream
    was checking it. That is exactly how the citation-repair pass in another Lambda shipped
    11 replaced author URLs while Draft had already logged source_fidelity_ok.

    Inserting lines is allowed. Losing a line of prose or a link is not: every line that
    survives placeholder removal must still be present afterwards.
    """
    lost_urls = sorted(set(_URL_RE.findall(before)) - set(_URL_RE.findall(after)))

    kept = [ln.strip() for ln in _PLACEHOLDER_RE.sub("", before).split("\n") if ln.strip()]
    present = {ln.strip() for ln in after.split("\n") if ln.strip()}
    lost_lines = [ln for ln in kept if ln not in present]

    report = {
        "lost_urls": lost_urls,
        "lost_lines": lost_lines[:10],
        "lost_line_count": len(lost_lines),
        "passed": not lost_urls and not lost_lines,
    }
    if report["passed"]:
        logger.info(json.dumps({"event": "chart_substitution_ok", "urls": len(set(_URL_RE.findall(after)))}))
    else:
        logger.warning(json.dumps({"event": "chart_altered_body", **report}))
    return report


def _extract_data_points(research):
    """
    Extract structured data points from research notes.
    Looks for the format:
      - Data point: [description]
      - Values: [label: value, label: value, ...]
      - Source: [citation]
      - Chart type: [bar|line|pie|comparison]
    """
    data_points = []
    current = {}

    for line in research.split("\n"):
        line = line.strip()
        line_lower = line.lower()

        # Support ### headings as data point section markers
        if line_lower.startswith("###") and current.get("description"):
            # A new ### heading after we already have a data point means new section
            if current:
                data_points.append(current)
            current = {}

        if line_lower.startswith("- data point:") or line_lower.startswith("data point:"):
            if current and current.get("description"):
                data_points.append(current)
            current = {"description": line.split(":", 1)[1].strip()}
        elif line_lower.startswith("- values:") or line_lower.startswith("values:"):
            # Values line may have multiple colons (e.g., "Values: 2021: 45%, 2022: 75%")
            # Split only on the FIRST colon after "Values"
            values_str = line.split(":", 1)[1].strip()
            current["values"] = _parse_values(values_str)
        elif line_lower.startswith("- source:") or line_lower.startswith("source:"):
            current["source"] = line.split(":", 1)[1].strip()
        elif line_lower.startswith("- chart type:") or line_lower.startswith("chart type:"):
            current["chart_type"] = line.split(":", 1)[1].strip().lower()

    if current and current.get("description"):
        data_points.append(current)

    # Two bars with one label cannot be told apart, so a chart of them misstates the data
    # (a Dec 25 run extracted "retry from scratch: 6, checkpointed: 4, retry from
    # scratch: 18"). Drop such a point; a placeholder that would have used it becomes a
    # reviewer note like any other unmatched chart.
    kept = []
    for dp in data_points:
        labels = [re.sub(r"\s+", " ", str(label)).strip().lower() for label, _ in dp.get("values") or []]
        if len(labels) != len(set(labels)):
            logger.warning(json.dumps({"event": "chart_data_point_dropped", "reason": "repeated_labels",
                                       "description": str(dp.get("description", ""))[:120]}))
            continue
        kept.append(dp)
    return kept


def _parse_values(values_str):
    """Parse 'label: value, label: value' into list of (label, value) tuples.
    Handles formats like:
      - "Label1: 45%, Label2: 30%"
      - "2021: 45%, 2022: 75%, 2023: 82%"
      - "Manual: 6.5hrs, Automated: 1.8hrs"
      - "60, 40" (bare numbers — labels generated as Item 1, Item 2)
    """
    pairs = []
    # Split on comma followed by optional space — handles both alpha and numeric labels
    for pair in re.split(r",\s*", values_str):
        if ":" in pair:
            label, val = pair.split(":", 1)
            label = label.strip()
            # Strip common suffixes: %, hrs, h, ms, s, x
            val = val.strip()
            val = re.sub(r'(hrs|hr|h|ms|s|x|%|\$)$', '', val, flags=re.IGNORECASE).strip()
            try:
                pairs.append((label, float(val)))
            except ValueError:
                continue
        else:
            # Bare number without a label — try to parse it
            val = pair.strip()
            val = re.sub(r'(hrs|hr|h|ms|s|x|%|\$)$', '', val, flags=re.IGNORECASE).strip()
            try:
                pairs.append((f"Item {len(pairs) + 1}", float(val)))
            except ValueError:
                continue
    return pairs


def _match_data_point(chart_desc, data_points):
    """Find the best matching data point for a chart description.
    Uses keyword overlap + substring matching for better recall."""
    if not data_points:
        return None

    chart_desc_lower = chart_desc.lower()

    best_match = None
    best_score = 0

    for dp in data_points:
        desc_lower = dp.get("description", "").lower()
        if not dp.get("values"):
            continue

        # Score 1: overlapping significant words (>3 chars)
        desc_words = set(w for w in chart_desc_lower.split() if len(w) > 3)
        dp_words = set(w for w in desc_lower.split() if len(w) > 3)
        word_score = len(desc_words & dp_words)

        # Score 2: substring containment bonus (handles multi-word phrases)
        substring_bonus = 0
        if desc_lower in chart_desc_lower or chart_desc_lower in desc_lower:
            substring_bonus = 3

        score = word_score + substring_bonus
        if score > best_score:
            best_score = score
            best_match = dp

    # Require at least 1 overlapping word or a substring match
    return best_match if best_score >= 1 else None


# "Jev and Laya accuracy ..." over bars labelled Direct / Reconstructed / Hard routing
# published one model's numbers under a two-model title (9df1876).
_TITLE_PAIR_RE = re.compile(r"\b([A-Z][\w.+-]*[A-Za-z0-9])\s+(?:and|vs\.?|versus|&)\s+([A-Z][\w.+-]*[A-Za-z0-9])\b")


def _chart_warnings(data_point, title):
    """Review-email warnings for a rendered chart: a title naming two entities the
    bars do not distinguish, and (bar charts) a title too long for its band."""
    warnings = []
    labels = [str(v[0]).lower() for v in data_point.get("values", []) if v]
    for a, b in _TITLE_PAIR_RE.findall(title):
        if not (any(a.lower() in lab for lab in labels) and any(b.lower() in lab for lab in labels)):
            warnings.append(f"chart title names {a} and {b}, but no bar label tells them apart; it may show only one of them")
    if data_point.get("chart_type", "bar") == "pie":
        warnings.extend(pie_title_warnings(title))
    else:
        warnings.extend(bar_title_warnings(title))
    return warnings


def _render_chart(data_point, title):
    """Dispatch to the correct chart renderer based on chart_type."""
    values = data_point.get("values", [])
    chart_type = data_point.get("chart_type", "bar")
    # The title is drawn into the SVG, which the gate never reads (9803609 removed a chart
    # titled "... pass rates — overall 57.2%"; only its alt text had been de-dashed).
    title = _dedash(title)

    if not values:
        return ""

    if chart_type == "pie":
        return render_pie_chart(values, title)
    else:
        return render_bar_chart(values, title)


_EXPLAINERS = ("steps", "scorecard", "paths")
_SCENES = ("contrast", "cases", "share")


def _spec_fields(spec_str):
    """Split a spec into its drawn fields and its planning fields.

    The draft stage makes the model state a takeaway and quote its evidence before it
    picks a figure. Those two fields are for checking and alt text; they are never drawn.
    """
    fields, meta = [], {}
    for part in (p.strip() for p in _dedash(spec_str).split("|")):
        m = re.match(r"(?i)(takeaway|evidence)\s*:\s*(.*)$", part, re.S)
        if m:
            meta[m.group(1).lower()] = m.group(2).strip()
        else:
            fields.append(part)
    return fields, meta


def _diagram_alt(spec_str):
    """Alt text: every row for an explainer, else the title and the takeaway."""
    fields, meta = _spec_fields(spec_str)
    kind = fields[0].lower() if fields else ""
    if kind in _EXPLAINERS and len(fields) > 1:
        return explainer_alt_text(kind, fields[1:], meta.get("takeaway", ""))
    if kind in _SCENES and len(fields) > 1:
        return scene_alt_text(kind, fields[1:], meta.get("takeaway", ""))
    title = _escape_xml(fields[1]) if len(fields) > 1 else "Diagram"
    if not meta.get("takeaway"):
        return title
    return f"{title.rstrip('.')}. {_escape_xml(meta['takeaway'])}".replace("[", "(").replace("]", ")")


def _render_diagram(spec_str, reasons=None):
    """Parse a diagram spec string and dispatch to the correct renderer.
    Spec format: 'type | field1 | field2 | ...'
    When the diagram cannot be drawn, returns None and appends why to `reasons`.
    """
    reasons = reasons if reasons is not None else []
    parts, _ = _spec_fields(spec_str)
    if len(parts) < 2:
        reasons.append("the spec has no fields")
        return None

    diagram_type = parts[0].lower()
    fields = parts[1:]

    diagram_renderers = {
        "contrast": render_contrast_diagram,
        "cases": render_cases_diagram,
        "share": render_share_diagram,
        "steps": render_steps_diagram,
        "scorecard": render_scorecard_diagram,
        "paths": render_paths_diagram,
        "architecture": render_architecture_diagram,
        "comparison": render_comparison_diagram,
        "progression": render_progression_diagram,
        "stack": render_stack_diagram,
        "convergence": render_convergence_diagram,
        "flow": render_flow_diagram,
        "framework": render_framework_diagram,
        "timeline": render_timeline_diagram,
        "venn": render_venn_diagram,
    }

    renderer = diagram_renderers.get(diagram_type)
    if not renderer:
        logger.warning("Unknown diagram type: %s — available types: %s", diagram_type, list(diagram_renderers.keys()))
        reasons.append(f"unknown diagram type '{diagram_type}'")
        return None

    try:
        svg = renderer(fields)
        if svg and "<svg" in svg:
            return svg
        logger.warning("Diagram renderer for '%s' returned invalid SVG", diagram_type)
        reasons.append(f"the {diagram_type} spec has no drawable rows or items")
        return None
    except Exception as e:
        # A ValueError (e.g. ComparisonSpecError) carries a reviewer-facing reason.
        logger.error("Diagram renderer '%s' failed: %s — spec: %s", diagram_type, e, spec_str[:200])
        reasons.append(str(e)[:240] if isinstance(e, ValueError) else f"{diagram_type} renderer failed ({str(e)[:120]})")
        return None
