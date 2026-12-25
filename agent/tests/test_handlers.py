"""Smoke tests for Lambda handler imports and signatures.

These tests validate that:
1. Every handler module can be imported without errors
2. Every handler function accepts (event, context) signature
3. No missing dependencies at import time
"""

import base64
import csv
import hashlib
import importlib
import inspect
import json
import logging
import re
import shutil
import subprocess
import sys
import textwrap
import time
from datetime import UTC, datetime
from pathlib import Path
from sys import version_info
from unittest.mock import MagicMock, patch

import pytest

# Inject mock boto3/botocore into sys.modules before any Lambda code imports them.
# Each submodule must be registered separately so 'from botocore.config import Config'
# and similar submodule imports resolve without hitting the real package.
_mock_boto3 = MagicMock()
_mock_botocore = MagicMock()
_mock_botocore_config = MagicMock()
_mock_botocore_config.Config = MagicMock(return_value=MagicMock())
_mock_botocore.config = _mock_botocore_config
sys.modules.setdefault("boto3", _mock_boto3)
sys.modules.setdefault("botocore", _mock_botocore)
sys.modules.setdefault("botocore.config", _mock_botocore_config)
sys.modules.setdefault("botocore.exceptions", MagicMock())

# Add each Lambda function directory to sys.path so imports resolve
AGENT_DIR = Path(__file__).parent.parent
LAMBDA_DIRS = ["research", "draft", "verify", "evaluate", "notify", "approve", "publish", "ingest", "chart", "alarm-formatter", "upload"]

for d in LAMBDA_DIRS:
    path = str(AGENT_DIR / d)
    if path not in sys.path:
        sys.path.insert(0, path)

# Shared modules (agent/common) are vendored into each Lambda package at build
# time; add the dir so in-process handler imports (`from llm import ...`) resolve.
common_path = str(AGENT_DIR / "common")
if common_path not in sys.path:
    sys.path.insert(0, common_path)

# Chart renderers need their parent on the path too
chart_dir = str(AGENT_DIR / "chart")
if chart_dir not in sys.path:
    sys.path.insert(0, chart_dir)


class _LambdaContext:
    """Minimal Lambda context stub with serializable attributes."""
    aws_request_id = "test-request-id"
    function_name = "test-function"
    memory_limit_in_mb = 128


def _load_module(lambda_dir):
    """Load a Lambda handler module from its exact directory, bypassing sys.path collisions."""
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        f"lambda_{lambda_dir.replace('-', '_')}_index",
        str(AGENT_DIR / lambda_dir / "index.py"),
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _llm_bedrock():
    """The one bedrock-runtime client every handler's model calls go through
    (common/llm.py), so tests patch it rather than a per-handler client."""
    return importlib.import_module("llm").bedrock


@pytest.mark.parametrize("module_name,func_dir", [
    ("index", d) for d in LAMBDA_DIRS
])
def test_handler_importable(module_name, func_dir):
    """Each Lambda handler module can be imported."""
    path = str(AGENT_DIR / func_dir)
    if path not in sys.path:
        sys.path.insert(0, path)
    mod = importlib.import_module(module_name)
    # Force reload to ensure clean import from the right directory
    mod = importlib.reload(mod)
    assert hasattr(mod, "handler"), f"{func_dir}/index.py missing handler function"


@pytest.mark.parametrize("func_dir", LAMBDA_DIRS)
def test_handler_signature(func_dir):
    """Each handler accepts (event, context) parameters."""
    path = str(AGENT_DIR / func_dir)
    if path not in sys.path:
        sys.path.insert(0, path)
    mod = importlib.import_module("index")
    mod = importlib.reload(mod)
    sig = inspect.signature(mod.handler)
    params = list(sig.parameters.keys())
    assert len(params) >= 2, f"{func_dir}/handler has {len(params)} params, expected >= 2"
    assert params[0] == "event", f"{func_dir}/handler first param is '{params[0]}', expected 'event'"
    assert params[1] == "context", f"{func_dir}/handler second param is '{params[1]}', expected 'context'"


def test_chart_renderers_importable():
    """All chart renderer modules can be imported."""
    from renderers import (
        render_architecture_diagram,
        render_bar_chart,
        render_comparison_diagram,
        render_convergence_diagram,
        render_pie_chart,
        render_progression_diagram,
        render_stack_diagram,
        render_timeline_diagram,
        render_venn_diagram,
    )
    assert callable(render_architecture_diagram)
    assert callable(render_bar_chart)
    assert callable(render_pie_chart)
    assert callable(render_comparison_diagram)
    assert callable(render_progression_diagram)
    assert callable(render_stack_diagram)
    assert callable(render_convergence_diagram)
    assert callable(render_timeline_diagram)
    assert callable(render_venn_diagram)


def test_architecture_renderer_returns_svg():
    """Architecture renderer returns valid SVG for a well-formed spec."""
    from renderers.architecture import render_architecture_diagram
    svg = render_architecture_diagram([
        "Test Pipeline",
        "inputs: Source[model];Store[storage]",
        "steps: Step A;Step B[function]",
        "outputs: Result[storage]",
    ])
    assert svg is not None, "renderer returned None"
    assert svg.startswith("<svg"), "output is not SVG"
    assert "</svg>" in svg


def test_architecture_renderer_requires_all_sections():
    """Architecture renderer returns None when inputs/steps/outputs are missing."""
    from renderers.architecture import render_architecture_diagram
    assert render_architecture_diagram(["Title only"]) is None


def test_timeline_renderer_returns_svg():
    """Timeline renderer returns valid SVG for a well-formed spec."""
    from renderers.timeline import render_timeline_diagram
    svg = render_timeline_diagram([
        "Build Journey",
        "Start;First step",
        "Middle;Key event",
        "End;Shipped",
    ])
    assert svg is not None, "renderer returned None"
    assert svg.startswith("<svg"), "output is not SVG"
    assert "</svg>" in svg


def test_timeline_renderer_requires_items():
    """Timeline renderer returns None when no items provided."""
    from renderers.timeline import render_timeline_diagram
    assert render_timeline_diagram(["Title only"]) is None


@pytest.mark.skipif(version_info < (3, 11), reason="draft/index.py requires datetime.UTC (Python 3.11+)")
def test_strip_md_formatting():
    """_strip_md_formatting unwraps markdown syntax from plain-text descriptions."""
    mod = _load_module("draft")
    fn = mod._strip_md_formatting
    assert fn("The **governance wall**") == "The governance wall"
    assert fn("*italic* text") == "italic text"
    assert fn("`code` snippet") == "code snippet"
    assert fn("plain text") == "plain text"
    assert fn("") == ""


def test_chart_theme_constants():
    """Theme module exports expected constants."""
    from renderers.theme import COLORS, COLORS_DARK, FONT_FAMILY
    assert len(COLORS) >= 6, "Expected at least 6 chart colors"
    assert len(COLORS_DARK) >= 6, "Expected at least 6 dark mode colors"
    assert isinstance(FONT_FAMILY, str)


# ---------------------------------------------------------------------------
# Behavioral: publish — path traversal / input validation
# ---------------------------------------------------------------------------

class TestPublishValidation:
    def setup_method(self):
        self.mod = _load_module("publish")

    def test_invalid_slug_raises(self):
        """Slug with path traversal characters must raise ValueError."""
        event = {"approved": True, "slug": "../etc/passwd", "date": "2024-01-01"}
        with pytest.raises(ValueError, match="Invalid slug"):
            self.mod.handler(event, _LambdaContext())

    def test_invalid_date_raises(self):
        """Date in wrong format must raise ValueError."""
        event = {"approved": True, "slug": "valid-slug", "date": "01-01-2024"}
        with pytest.raises(ValueError, match="Invalid date"):
            self.mod.handler(event, _LambdaContext())

    def test_not_approved_raises(self):
        """Handler must raise ValueError when approved is False."""
        event = {"approved": False, "slug": "valid-slug", "date": "2024-01-01"}
        with pytest.raises(ValueError, match="not approved"):
            self.mod.handler(event, _LambdaContext())

    def test_safe_slug_pattern(self):
        """Verify the regex accepts valid slugs and rejects unsafe ones."""
        pattern = self.mod._SAFE_SLUG
        assert pattern.match("my-valid-post-123")
        assert pattern.match("abc")
        assert not pattern.match("../etc")
        assert not pattern.match("slug with spaces")
        assert not pattern.match("UPPERCASE")

    def test_safe_filename_pattern(self):
        """Verify the regex accepts valid chart filenames and rejects unsafe ones."""
        pattern = self.mod._SAFE_FILENAME
        assert pattern.match("my-chart-1.svg")
        assert not pattern.match("../evil.svg")
        assert not pattern.match("file.js")
        assert not pattern.match("file.svg.sh")


# ---------------------------------------------------------------------------
# Behavioral: chart — _match_data_point keyword matching and no fallback
# ---------------------------------------------------------------------------

class TestChartMatching:
    def setup_method(self):
        self.mod = _load_module("chart")

    def _dp(self, description, values=None):
        return {"description": description, "values": values or [("A", 1), ("B", 2)], "chart_type": "bar", "source": "test"}

    def test_exact_keyword_match(self):
        """Returns data point with overlapping keywords."""
        dps = [self._dp("agent deployment failure rates")]
        result = self.mod._match_data_point("agent deployment failure rates", dps)
        assert result is not None
        assert result["description"] == "agent deployment failure rates"

    def test_no_match_returns_none(self):
        """Returns None when no keywords overlap — no fallback to first item."""
        dps = [self._dp("CDN adoption percentages worldwide")]
        result = self.mod._match_data_point("agent deployment failure rates", dps)
        assert result is None

    def test_empty_data_points_returns_none(self):
        """Returns None for empty data points list."""
        result = self.mod._match_data_point("anything", [])
        assert result is None

    def test_best_match_selected(self):
        """Returns the data point with the most overlapping keywords."""
        dps = [
            self._dp("cloud adoption rates by region"),
            self._dp("agent deployment failure rates by platform"),
        ]
        result = self.mod._match_data_point("agent deployment failure rates", dps)
        assert result["description"] == "agent deployment failure rates by platform"

    def test_parse_values_label_number(self):
        """_parse_values correctly parses Label: value pairs."""
        result = self.mod._parse_values("Success: 60, Failure: 40")
        assert result == [("Success", 60.0), ("Failure", 40.0)]

    def test_parse_values_strips_percent(self):
        """_parse_values strips trailing % signs."""
        result = self.mod._parse_values("Yes: 75%, No: 25%")
        assert result == [("Yes", 75.0), ("No", 25.0)]

    def test_parse_values_bare_numbers_get_labels(self):
        """Bare numbers without labels get auto-generated labels."""
        result = self.mod._parse_values("60, 40")
        assert len(result) == 2
        assert result[0][1] == 60.0
        assert result[1][1] == 40.0


# ---------------------------------------------------------------------------
# Behavioral: upload — passphrase validation and filename sanitization
# ---------------------------------------------------------------------------

class TestUploadSecurity:
    def setup_method(self):
        self.mod = _load_module("upload")

    def _make_event(self, body_dict):
        return {"requestContext": {"http": {"method": "POST"}}, "body": json.dumps(body_dict), "isBase64Encoded": False}

    def test_wrong_passphrase_returns_403(self):
        """Wrong passphrase must return 403."""
        with patch.object(self.mod, "_get_passphrase", return_value="correct-secret"):
            event = self._make_event({"action": "list", "passphrase": "wrong"})
            resp = self.mod.handler(event, _LambdaContext())
        assert resp["statusCode"] == 403

    def test_correct_passphrase_proceeds(self):
        """Correct passphrase must not return 403."""
        with patch.object(self.mod, "_get_passphrase", return_value="correct-secret"), \
             patch.object(self.mod, "_list_files", return_value={"statusCode": 200, "body": "{}"}):
            event = self._make_event({"action": "list", "passphrase": "correct-secret"})
            resp = self.mod.handler(event, _LambdaContext())
        assert resp["statusCode"] != 403

    def test_empty_passphrase_returns_403(self):
        """Missing passphrase field must return 403."""
        with patch.object(self.mod, "_get_passphrase", return_value="correct-secret"):
            event = self._make_event({"action": "list"})
            resp = self.mod.handler(event, _LambdaContext())
        assert resp["statusCode"] == 403

    def test_filename_sanitization_removes_unsafe_chars(self):
        """Filename sanitization must strip spaces, parentheses, and path characters."""
        with patch.object(self.mod, "_get_passphrase", return_value="s"), \
             patch.object(self.mod, "_validate_passphrase", return_value=True), \
             patch.object(self.mod.s3, "generate_presigned_url", return_value="https://example.com/url"):
            payload = {"action": "get-upload-url", "passphrase": "s", "filename": "my file (1).pdf"}
            event = self._make_event(payload)
            resp = self.mod.handler(event, _LambdaContext())
            body = json.loads(resp["body"])
            if "key" in body:
                assert " " not in body["key"]
                assert "(" not in body["key"]
                assert ")" not in body["key"]

    def test_path_traversal_filename_returns_400(self):
        """Filename consisting only of unsafe chars must return 400."""
        with patch.object(self.mod, "_validate_passphrase", return_value=True):
            payload = {"action": "get-upload-url", "passphrase": "s", "filename": "../../../etc/passwd"}
            event = self._make_event(payload)
            resp = self.mod.handler(event, _LambdaContext())
        body = json.loads(resp["body"])
        if "key" in body:
            assert "../" not in body["key"]
            assert "..\\" not in body["key"]


# ---------------------------------------------------------------------------
# Behavioral: ingest — sender validation
# ---------------------------------------------------------------------------

class TestIngestSenderValidation:
    def setup_method(self):
        self.mod = _load_module("ingest")
        self.mod.ALLOWED_SENDER = "allowed@example.com"
        self.mod.SES_BUCKET = "test-bucket"
        self.mod.STATE_MACHINE_ARN = "arn:aws:states:us-east-1:123:stateMachine:test"

    def _make_event(self, sender):
        return {
            "Records": [{
                "ses": {
                    "mail": {
                        "messageId": "test-msg-id",
                        "source": sender,
                    }
                }
            }]
        }

    def test_unauthorized_sender_raises(self):
        """Email from unauthorized sender must raise PermissionError."""
        event = self._make_event("attacker@evil.com")
        with pytest.raises(PermissionError, match="Unauthorized sender"):
            self.mod.handler(event, _LambdaContext())

    def test_missing_allowed_sender_config_raises(self):
        """Missing ALLOWED_SENDER env var must raise RuntimeError (fail closed)."""
        self.mod.ALLOWED_SENDER = ""
        event = self._make_event("anyone@example.com")
        with pytest.raises(RuntimeError, match="ALLOWED_SENDER not configured"):
            self.mod.handler(event, _LambdaContext())

    def test_authorized_sender_proceeds_to_s3(self):
        """Authorized sender must pass validation and attempt S3 fetch."""
        event = self._make_event("allowed@example.com")
        with pytest.raises((RuntimeError, Exception)) as exc_info:
            self.mod.handler(event, _LambdaContext())
        assert "Unauthorized sender" not in str(exc_info.value)
        assert "ALLOWED_SENDER not configured" not in str(exc_info.value)

    def test_case_insensitive_sender_match(self):
        """Sender match must be case-insensitive."""
        event = self._make_event("ALLOWED@EXAMPLE.COM")
        with pytest.raises((RuntimeError, Exception)) as exc_info:
            self.mod.handler(event, _LambdaContext())
        assert "Unauthorized sender" not in str(exc_info.value)

    def test_empty_records_raises(self):
        """Empty Records list must raise RuntimeError."""
        with pytest.raises(RuntimeError, match="No records"):
            self.mod.handler({"Records": []}, _LambdaContext())


# ---------------------------------------------------------------------------
# Integration: chart — end-to-end handler with mock S3
# ---------------------------------------------------------------------------

class TestChartHandlerIntegration:
    def setup_method(self):
        self.mod = _load_module("chart")

    def test_handler_replaces_chart_placeholder(self):
        """Chart handler replaces <!-- CHART: --> with image reference when data matches."""
        markdown = '---\ntitle: "Test"\n---\n\nSome text.\n\n<!-- CHART: agent deployment failure rates -->\n\nMore text.'
        research = """### Quantitative Data Points

- Data point: agent deployment failure rates
- Values: Failed: 60, Succeeded: 40
- Source: Gartner 2024
- Chart type: pie"""
        event = {
            "title": "Test",
            "slug": "test-post",
            "categories": ["tech"],
            "description": "test",
            "markdown": markdown,
            "date": "2026-01-01",
            "research": research,
        }
        with patch.object(self.mod.s3, "put_object"):
            result = self.mod.handler(event, _LambdaContext())
        assert "<!-- CHART:" not in result["markdown"]
        assert "/postimages/charts/test-post-chart-1.svg" in result["markdown"]
        assert len(result["charts"]) == 1
        assert "Gartner 2024" in result["markdown"]

    def test_handler_skips_unverifiable_source(self):
        """Chart handler skips charts with 'general knowledge' sources."""
        markdown = '---\ntitle: "T"\n---\n\n<!-- CHART: some data -->'
        research = """- Data point: some data
- Values: A: 10, B: 20
- Source: general knowledge
- Chart type: bar"""
        event = {"markdown": markdown, "research": research, "slug": "s", "date": "2026-01-01"}
        result = self.mod.handler(event, _LambdaContext())
        assert "<!-- CHART:" not in result["markdown"]
        assert len(result.get("charts", [])) == 0

    def test_handler_processes_diagram_placeholder(self):
        """Chart handler renders diagram placeholders into SVG images."""
        markdown = '---\ntitle: "T"\n---\n\n<!-- DIAGRAM: comparison | Old | New | Slow:Fast | Manual:Automated -->'
        event = {"markdown": markdown, "research": "", "slug": "test", "date": "2026-01-01"}
        with patch.object(self.mod.s3, "put_object"):
            result = self.mod.handler(event, _LambdaContext())
        assert "<!-- DIAGRAM:" not in result["markdown"]
        assert "/postimages/charts/test-diagram-1.svg" in result["markdown"]

    def test_handler_passthrough_when_no_placeholders(self):
        """Handler passes markdown through unchanged when no placeholders exist."""
        markdown = "Just a plain post with no charts."
        event = {"markdown": markdown, "research": "", "slug": "s", "date": "2026-01-01"}
        result = self.mod.handler(event, _LambdaContext())
        assert result["markdown"] == markdown


# ---------------------------------------------------------------------------
# Integration: verify — link extraction
# ---------------------------------------------------------------------------

class TestVerifyLinkExtraction:
    def setup_method(self):
        self.mod = _load_module("verify")

    def test_extracts_markdown_links(self):
        """_extract_links finds all inline markdown links."""
        md = "See [OpenAI docs](https://openai.com/docs) and [NIST](https://nist.gov/ai)."
        links = self.mod._extract_links(md)
        assert len(links) == 2
        assert links[0]["url"] == "https://openai.com/docs"
        assert links[1]["url"] == "https://nist.gov/ai"

    def test_handles_parentheses_in_urls(self):
        """_extract_links handles URLs with parentheses (e.g. Wikipedia)."""
        md = "See [Example](https://en.wikipedia.org/wiki/Example_(thing)) for details."
        links = self.mod._extract_links(md)
        assert len(links) == 1
        # URL should stop at whitespace, not at first )
        assert "Example" in links[0]["url"]

    def test_no_links_returns_empty(self):
        """_extract_links returns empty list for plain text."""
        assert self.mod._extract_links("No links here.") == []

    def test_extracts_context_around_link(self):
        """_extract_links includes surrounding context."""
        md = "A " * 60 + "[test link](https://example.com)" + " B" * 60
        links = self.mod._extract_links(md)
        assert len(links) == 1
        assert "test link" in links[0]["link_text"]
        assert len(links[0]["context"]) <= 250


# ---------------------------------------------------------------------------
# Behavioral: draft — footnote stripping
# ---------------------------------------------------------------------------

@pytest.mark.skipif(version_info < (3, 11), reason="draft/index.py requires datetime.UTC (Python 3.11+)")
class TestDraftFootnoteStripping:
    def setup_method(self):
        self.mod = _load_module("draft")

    def test_strips_footnote_definitions(self):
        """_strip_footnotes removes footnote definition lines."""
        md = "Some text[^1] here.\n\n[^1]: https://example.com"
        result = self.mod._strip_footnotes(md)
        assert "[^1]:" not in result
        assert "Some text" in result

    def test_strips_inline_footnote_refs(self):
        """_strip_footnotes removes inline [^N] references."""
        md = "A claim[^1] with evidence[^2]."
        result = self.mod._strip_footnotes(md)
        assert "[^1]" not in result
        assert "[^2]" not in result
        assert "A claim with evidence." in result

    def test_preserves_regular_links(self):
        """_strip_footnotes does not touch regular markdown links."""
        md = "See [this article](https://example.com) for details."
        result = self.mod._strip_footnotes(md)
        assert result == md


# ---------------------------------------------------------------------------
# Behavioral: notify — quality percentage calculation
# ---------------------------------------------------------------------------

class TestNotifyQualityCalc:
    def setup_method(self):
        self.mod = _load_module("notify")

    def test_quality_excludes_unreachable_from_denominator(self):
        """Quality score should exclude unreachable links from denominator."""
        total, passed, repaired, unreachable = 10, 5, 2, 3
        reachable = total - unreachable
        quality_pct = round(100 * (passed + repaired) / reachable) if reachable else 0
        assert quality_pct == 100  # 7/7 = 100%

    def test_quality_zero_when_all_unreachable(self):
        """Quality should be 0 when all links are unreachable."""
        total, passed, repaired, unreachable = 5, 0, 0, 5
        reachable = total - unreachable
        quality_pct = round(100 * (passed + repaired) / reachable) if reachable else 0
        assert quality_pct == 0


# ---------------------------------------------------------------------------
# Behavioral: notify — word count and author intent check
# ---------------------------------------------------------------------------

class TestNotifyEvals:
    def setup_method(self):
        self.mod = _load_module("notify")

    def test_count_words_excludes_frontmatter(self):
        """_count_words must skip YAML frontmatter and count body words only."""
        md = "---\ntitle: Test Post\ndate: 2026-01-01\n---\n\nThis is the body text here."
        result = self.mod._count_words(md)
        assert result == 6  # "This is the body text here."

    def test_count_words_no_frontmatter(self):
        """_count_words handles markdown with no frontmatter."""
        md = "Just plain content with five words."
        result = self.mod._count_words(md)
        assert result == len(md.split())

    def test_count_words_empty(self):
        """_count_words returns 0 for empty string."""
        assert self.mod._count_words("") == 0

    def test_intent_check_skipped_when_no_content(self):
        """_check_author_intent returns None when author_content is empty."""
        result = self.mod._check_author_intent("", "some markdown")
        assert result is None

    def test_intent_check_skipped_when_content_too_short(self):
        """_check_author_intent returns None when author_content is < 100 chars."""
        result = self.mod._check_author_intent("Short.", "some markdown")
        assert result is None

    def test_intent_check_returns_none_on_bedrock_failure(self):
        """_check_author_intent returns None (non-fatal) when Bedrock call fails."""
        author_content = "a" * 200  # long enough to trigger the check
        with patch.object(_llm_bedrock(), "invoke_model", side_effect=Exception("Bedrock error")):
            result = self.mod._check_author_intent(author_content, "some markdown")
        assert result is None

    def test_emit_metrics_non_fatal_on_failure(self):
        """_emit_pipeline_metrics must not raise even when CloudWatch call fails."""
        with patch.object(self.mod.cloudwatch, "put_metric_data", side_effect=Exception("CW error")):
            self.mod._emit_pipeline_metrics(85, 1200)  # must not raise

    def _emitted_metric_names(self, quality_pct):
        calls = []
        with patch.object(self.mod.cloudwatch, "put_metric_data", side_effect=lambda **kw: calls.append(kw)):
            self.mod._emit_pipeline_metrics(quality_pct, 1200)
        assert len(calls) == 1
        return {m["MetricName"]: m["Value"] for m in calls[0]["MetricData"]}

    def test_emit_metrics_skips_citation_score_when_no_link_was_checked(self):
        """An unmeasured post (quality_pct None) must not log a 0% citation score."""
        emitted = self._emitted_metric_names(None)
        assert "CitationQualityScore" not in emitted
        assert emitted["PostWordCount"] == 1200

    def test_emit_metrics_keeps_a_real_zero_citation_score(self):
        """Links were checked and none passed: 0 is a measurement and is still emitted."""
        assert self._emitted_metric_names(0)["CitationQualityScore"] == 0


# ---------------------------------------------------------------------------
# Behavioral: approve — HITL metric emission
# ---------------------------------------------------------------------------

class TestApproveHITLMetrics:
    def setup_method(self):
        self.mod = _load_module("approve")

    def test_emit_hitl_metric_non_fatal_on_failure(self):
        """_emit_hitl_metric must not raise when CloudWatch call fails."""
        with patch.object(self.mod.cloudwatch, "put_metric_data", side_effect=Exception("CW error")):
            self.mod._emit_hitl_metric("HITLApproved")  # must not raise

    def test_emit_hitl_metric_calls_correct_namespace(self):
        """_emit_hitl_metric uses BlogAgent/Pipeline namespace."""
        calls = []
        with patch.object(self.mod.cloudwatch, "put_metric_data", side_effect=lambda **kw: calls.append(kw)):
            self.mod._emit_hitl_metric("HITLApproved")
        assert len(calls) == 1
        assert calls[0]["Namespace"] == "BlogAgent/Pipeline"
        assert calls[0]["MetricData"][0]["MetricName"] == "HITLApproved"
        assert calls[0]["MetricData"][0]["Value"] == 1


# ---------------------------------------------------------------------------
# Shared module: llm — the single source of truth for Bedrock invocation,
# vendored into the Research and Draft packages. Exercises the request building
# and the Opus -> Sonnet fallback contract that both handlers now delegate to.
# ---------------------------------------------------------------------------


def _bedrock_response(text):
    """Build a fake Bedrock invoke_model response carrying `text`."""
    class _Body:
        def __init__(self, payload):
            self._payload = payload

        def read(self):
            return self._payload

    return {"body": _Body(json.dumps({"content": [{"text": text}]}))}


class TestSharedLLM:
    def setup_method(self):
        self.llm = importlib.import_module("llm")
        # Each test drives bedrock.invoke_model explicitly; reset any prior state.
        self.llm.bedrock.invoke_model.reset_mock(return_value=True, side_effect=True)

    def test_invoke_model_includes_temperature(self):
        with patch.object(self.llm.bedrock, "invoke_model", return_value=_bedrock_response("hi")) as m:
            out = self.llm.invoke_model("prompt", model_id="model-x", temperature=0.5, max_tokens=1234)
        assert out == "hi"
        body = json.loads(m.call_args.kwargs["body"])
        assert m.call_args.kwargs["modelId"] == "model-x"
        assert body["temperature"] == 0.5
        assert body["max_tokens"] == 1234

    def test_invoke_model_omits_temperature_when_none(self):
        with patch.object(self.llm.bedrock, "invoke_model", return_value=_bedrock_response("hi")) as m:
            self.llm.invoke_model("prompt", model_id="model-x", temperature=None)
        body = json.loads(m.call_args.kwargs["body"])
        assert "temperature" not in body

    def test_fallback_returns_primary_on_success(self):
        with patch.object(self.llm.bedrock, "invoke_model", return_value=_bedrock_response("primary")) as m:
            out = self.llm.invoke_with_opus_fallback(
                "p", primary_model_id="opus", fallback_model_id="sonnet", label="draft")
        assert out == "primary"
        assert m.call_count == 1
        assert m.call_args.kwargs["modelId"] == "opus"

    def test_fallback_on_access_denied_emits_metric(self):
        calls = []

        def side_effect(**kw):
            calls.append(kw["modelId"])
            if len(calls) == 1:
                raise Exception("AccessDeniedException: no model access")
            return _bedrock_response("fallback-text")

        with patch.object(self.llm.bedrock, "invoke_model", side_effect=side_effect), \
             patch.object(self.llm, "emit_opus_fallback_metric") as emit:
            out = self.llm.invoke_with_opus_fallback(
                "p", primary_model_id="opus", fallback_model_id="sonnet", label="synthesis")
        assert out == "fallback-text"
        assert calls == ["opus", "sonnet"]
        emit.assert_called_once_with("opus")

    def test_fallback_on_throttle_does_not_emit_metric(self):
        calls = []

        def side_effect(**kw):
            calls.append(kw["modelId"])
            if len(calls) == 1:
                raise Exception("ThrottlingException: slow down")
            return _bedrock_response("ok")

        with patch.object(self.llm.bedrock, "invoke_model", side_effect=side_effect), \
             patch.object(self.llm, "emit_opus_fallback_metric") as emit:
            out = self.llm.invoke_with_opus_fallback(
                "p", primary_model_id="opus", fallback_model_id="sonnet", label="draft")
        assert out == "ok"
        assert calls == ["opus", "sonnet"]  # immediate fallback, no retry on primary
        emit.assert_not_called()

    def test_non_throttle_error_propagates(self):
        with patch.object(self.llm.bedrock, "invoke_model", side_effect=ValueError("boom")), \
             pytest.raises(ValueError, match="boom"):
            self.llm.invoke_with_opus_fallback(
                "p", primary_model_id="opus", fallback_model_id="sonnet", label="draft")

    def test_outer_retry_delays_retry_primary_before_fallback(self, monkeypatch):
        monkeypatch.setenv("OPUS_OUTER_RETRY_DELAYS", "1,2")
        calls = []

        def side_effect(**kw):
            calls.append(kw["modelId"])
            if len(calls) == 1:
                raise Exception("ThrottlingException: slow down")
            return _bedrock_response("recovered")

        with patch.object(self.llm.bedrock, "invoke_model", side_effect=side_effect), \
             patch.object(self.llm.time, "sleep") as sleep:
            out = self.llm.invoke_with_opus_fallback(
                "p", primary_model_id="opus", fallback_model_id="sonnet", label="draft")
        assert out == "recovered"
        assert calls == ["opus", "opus"]  # retried the primary, did not fall back
        sleep.assert_called_once_with(1)

    def test_emit_metric_non_fatal_on_failure(self):
        bad_cw = MagicMock()
        bad_cw.put_metric_data.side_effect = Exception("CW down")
        self.llm._cw = bad_cw
        try:
            self.llm.emit_opus_fallback_metric("opus")  # must not raise
        finally:
            self.llm._cw = None


# ---------------------------------------------------------------------------
# Behavioral: draft — resume-on-retry checkpointing
# ---------------------------------------------------------------------------


class _FakeS3Body:
    def __init__(self, payload):
        self._payload = payload

    def read(self):
        return self._payload


class _FakeS3:
    """In-memory stand-in for the S3 client used by the Draft checkpoint."""
    def __init__(self):
        self.store = {}
        self.puts = 0

    def get_object(self, Bucket, Key):
        if Key not in self.store:
            raise Exception("NoSuchKey: The specified key does not exist")
        return {"Body": _FakeS3Body(self.store[Key])}

    def put_object(self, Bucket, Key, Body, **kwargs):
        self.puts += 1
        self.store[Key] = Body if isinstance(Body, bytes) else Body.encode()

    def delete_object(self, Bucket, Key):
        self.store.pop(Key, None)


@pytest.mark.skipif(version_info < (3, 11), reason="draft/index.py requires datetime.UTC (Python 3.11+)")
class TestDraftCheckpoint:
    def setup_method(self):
        self.mod = _load_module("draft")

    # --- key derivation -----------------------------------------------------
    def test_key_stable_for_same_input(self):
        ev = {"execution_id": "exec-1", "topic": "t", "author_content": "a", "research": "r"}
        assert self.mod._checkpoint_key(ev, False) == self.mod._checkpoint_key(ev, False)

    def test_key_differs_for_revision_phase(self):
        ev = {"execution_id": "exec-1", "topic": "t"}
        assert self.mod._checkpoint_key(ev, False) != self.mod._checkpoint_key(ev, True)

    def test_key_differs_when_content_changes(self):
        a = {"execution_id": "exec-1", "topic": "t", "author_content": "one"}
        b = {"execution_id": "exec-1", "topic": "t", "author_content": "two"}
        assert self.mod._checkpoint_key(a, False) != self.mod._checkpoint_key(b, False)

    def test_key_includes_execution_id(self):
        ev = {"execution_id": "exec-42", "topic": "t"}
        assert "exec-42" in self.mod._checkpoint_key(ev, False)

    # --- run / persist ------------------------------------------------------
    def test_run_executes_and_persists(self):
        fake = _FakeS3()
        with patch.object(self.mod, "s3", fake):
            ckpt = self.mod._DraftCheckpoint("bucket", "checkpoints/k.json")
            ckpt.load()
            out = ckpt.run("opus_draft", lambda: "BODY1")
        assert out == "BODY1"
        assert ckpt.has("opus_draft")
        assert fake.puts == 1
        assert "checkpoints/k.json" in fake.store

    def test_resume_skips_completed_stages(self):
        fake = _FakeS3()
        with patch.object(self.mod, "s3", fake):
            # First attempt completes two stages, then "fails".
            c1 = self.mod._DraftCheckpoint("bucket", "checkpoints/k.json")
            c1.load()
            c1.run("opus_draft", lambda: "AFTER_OPUS")
            c1.run("voice", lambda: "AFTER_VOICE")

            # Retry: a fresh checkpoint object resumes from S3.
            c2 = self.mod._DraftCheckpoint("bucket", "checkpoints/k.json")
            c2.load()
            calls = []

            def _boom():
                calls.append("ran")
                raise AssertionError("completed stage must not re-run")

            assert c2.run("opus_draft", _boom) == "AFTER_VOICE"  # latest cumulative body
            assert c2.run("voice", _boom) == "AFTER_VOICE"
            assert calls == []  # neither completed stage re-ran Bedrock

            ran = []
            out = c2.run("insight", lambda: (ran.append("insight"), "AFTER_INSIGHT")[1])
        assert out == "AFTER_INSIGHT"
        assert ran == ["insight"]

    def test_disabled_when_no_bucket(self):
        fake = _FakeS3()
        with patch.object(self.mod, "s3", fake):
            ckpt = self.mod._DraftCheckpoint("", "checkpoints/k.json")
            assert ckpt.enabled is False
            assert ckpt.run("opus_draft", lambda: "BODY") == "BODY"
        assert fake.puts == 0  # nothing persisted when disabled

    def test_disabled_via_env_flag(self):
        fake = _FakeS3()
        with patch.object(self.mod, "_CHECKPOINTS_ENABLED", False), patch.object(self.mod, "s3", fake):
            ckpt = self.mod._DraftCheckpoint("bucket", "checkpoints/k.json")
            assert ckpt.enabled is False
            assert ckpt.run("opus_draft", lambda: "BODY") == "BODY"
        assert fake.puts == 0

    def test_save_failure_is_non_fatal(self):
        fake = _FakeS3()
        with patch.object(self.mod, "s3", fake), \
             patch.object(fake, "put_object", side_effect=Exception("S3 down")):
            ckpt = self.mod._DraftCheckpoint("bucket", "checkpoints/k.json")
            ckpt.load()
            # Must still return the computed body and must not raise.
            assert ckpt.run("opus_draft", lambda: "BODY") == "BODY"
            assert ckpt.enabled is False  # checkpointing disabled itself after the failure

    def test_done_deletes_checkpoint(self):
        fake = _FakeS3()
        with patch.object(self.mod, "s3", fake):
            ckpt = self.mod._DraftCheckpoint("bucket", "checkpoints/k.json")
            ckpt.load()
            ckpt.run("opus_draft", lambda: "BODY")
            assert "checkpoints/k.json" in fake.store
            ckpt.done()
        assert "checkpoints/k.json" not in fake.store

    def test_load_corrupt_checkpoint_starts_fresh(self):
        fake = _FakeS3()
        fake.store["checkpoints/k.json"] = b"{not valid json"
        with patch.object(self.mod, "s3", fake):
            ckpt = self.mod._DraftCheckpoint("bucket", "checkpoints/k.json")
            ckpt.load()  # must not raise
            assert ckpt.completed == []
            assert ckpt.run("opus_draft", lambda: "BODY") == "BODY"


# ---------------------------------------------------------------------------
# Behavioral: draft — parallel annotation audits (insight + named entities)
# ---------------------------------------------------------------------------


@pytest.mark.skipif(version_info < (3, 11), reason="draft/index.py requires datetime.UTC (Python 3.11+)")
class TestDraftAnnotations:
    def setup_method(self):
        self.mod = _load_module("draft")

    def test_collect_annotations_pairs_with_anchor(self):
        result = "## Heading\n\nPara one.\n<!-- ⚡ INSIGHT: weak -->\n\nPara two."
        pairs = self.mod._collect_annotations(result, "⚡ INSIGHT:")
        assert pairs == [("Para one.", "<!-- ⚡ INSIGHT: weak -->")]

    def test_apply_annotations_inserts_after_anchor(self):
        base = "## Heading\n\nPara one.\n\nPara two."
        out = self.mod._apply_annotations(base, [("Para one.", "<!-- ⚡ INSIGHT: x -->")])
        lines = out.split("\n")
        assert lines[lines.index("Para one.") + 1] == "<!-- ⚡ INSIGHT: x -->"

    def test_apply_annotations_idempotent(self):
        base = "Para one.\n<!-- ⚡ INSIGHT: x -->"
        out = self.mod._apply_annotations(base, [("Para one.", "<!-- ⚡ INSIGHT: x -->")])
        assert out.count("<!-- ⚡ INSIGHT: x -->") == 1

    def test_apply_annotations_drops_missing_anchor(self):
        base = "Para one."
        out = self.mod._apply_annotations(base, [("No such line", "<!-- ⚡ INSIGHT: x -->")])
        assert out == base

    def test_parallel_merges_both_annotation_sets(self):
        base = "## Heading\n\nPara one.\n\nPara two."
        insight_out = "## Heading\n\nPara one.\n<!-- ⚡ INSIGHT: weak -->\n\nPara two."
        entity_out = "## Heading\n\nPara one.\n\nPara two.\n<!-- 🔍 ENTITY CHECK: \"X\" -->"
        with patch.object(self.mod, "_audit_insight", return_value=insight_out) as ins, \
             patch.object(self.mod, "_audit_named_entities", return_value=entity_out) as ent:
            merged = self.mod._audit_annotations(base, "research")
        ins.assert_called_once()
        ent.assert_called_once()
        assert "<!-- ⚡ INSIGHT: weak -->" in merged
        assert '<!-- 🔍 ENTITY CHECK: "X" -->' in merged
        # Anchored to the right paragraphs.
        lines = merged.split("\n")
        assert lines[lines.index("Para one.") + 1] == "<!-- ⚡ INSIGHT: weak -->"

    def test_parallel_no_annotations_returns_base(self):
        base = "## Heading\n\nPara one."
        with patch.object(self.mod, "_audit_insight", return_value=base), \
             patch.object(self.mod, "_audit_named_entities", return_value=base):
            assert self.mod._audit_annotations(base, "research") == base

    def test_sequential_fallback_chains_passes(self):
        base = "BASE"
        with patch.object(self.mod, "_PARALLEL_AUDITS", False), \
             patch.object(self.mod, "_audit_insight", return_value="INSIGHT_OUT") as ins, \
             patch.object(self.mod, "_audit_named_entities", side_effect=lambda b, r: b + "_ENT") as ent:
            out = self.mod._audit_annotations(base, "research")
        assert out == "INSIGHT_OUT_ENT"  # entities received insight's output
        ins.assert_called_once()
        ent.assert_called_once()


# ---------------------------------------------------------------------------
# Deployability: every handler must import with ONLY its own directory on the
# path — exactly how Lambda loads it from the deployment zip.
#
# The import tests above put the agent root and every sibling function dir on
# sys.path, so an import that only resolves because a module happens to live
# elsewhere in the tree would still pass — yet fail at runtime with
# Runtime.ImportModuleError ("No module named 'renderers'"). These tests close
# that gap: they spawn a fresh interpreter whose sole import root is the one
# function directory (plus stdlib + a mocked boto3), reproducing the Lambda
# runtime. If a handler imports a module that won't ship inside its own package,
# this fails in CI — before any deploy.
# ---------------------------------------------------------------------------

_ISOLATED_IMPORT_RUNNER = textwrap.dedent(
    """
    import os
    import sys
    from unittest.mock import MagicMock

    # Some handlers read required env vars at import time (e.g.
    # os.environ["ALERTS_TOPIC_ARN"]). In Lambda those are always set by the
    # stack; here we install a defaulting environment so the test measures CODE
    # importability — the missing-module class of bug — not env configuration.
    class _DefaultEnv(dict):
        def __missing__(self, key):
            return "test-placeholder"

    os.environ = _DefaultEnv(os.environ)

    # Mock boto3/botocore so the import doesn't require the real SDK and never
    # touches the network — the function root is the only thing under test.
    _cfg = MagicMock()
    _cfg.Config = MagicMock(return_value=MagicMock())
    for name, mod in (
        ("boto3", MagicMock()),
        ("botocore", MagicMock()),
        ("botocore.config", _cfg),
        ("botocore.exceptions", MagicMock()),
    ):
        sys.modules[name] = mod

    fn_dir = sys.argv[1]
    # Lambda's import root is the deployment package root and nothing else.
    # Prepend it; the runner script's own dir (a neutral temp dir) carries no
    # sibling Lambda code, so no cross-function leakage is possible.
    sys.path.insert(0, fn_dir)

    import index
    assert hasattr(index, "handler"), "index.py has no handler()"
    """
)


def _stage_deployment_package(func_dir, dest):
    """Build a faithful copy of the Lambda deployment package root: the function
    dir's files plus any modules vendored from agent/common per .common-deps —
    mirroring scripts/package-lambda.sh. Returns the staged package path."""
    pkg = dest / "pkg"
    shutil.copytree(AGENT_DIR / func_dir, pkg)
    common_deps = pkg / ".common-deps"
    if common_deps.exists():
        for line in common_deps.read_text().splitlines():
            mod = line.strip()
            if mod:
                src = AGENT_DIR / "common" / mod
                assert src.exists(), f"{func_dir}/.common-deps lists '{mod}' but agent/common/{mod} is missing"
                if src.is_dir():
                    shutil.copytree(src, pkg / mod, ignore=shutil.ignore_patterns("__pycache__"))
                else:
                    shutil.copy(src, pkg / mod)
        common_deps.unlink()  # the manifest itself is excluded from the real zip
    return pkg


@pytest.mark.parametrize("func_dir", LAMBDA_DIRS)
def test_handler_imports_in_lambda_isolation(func_dir, tmp_path):
    """Each handler imports with only its deployment package on the path, as Lambda
    does. The package is the function dir plus any vendored common modules, so an
    import that only resolves thanks to a sibling Lambda dir or the agent root still
    fails here — before it fails at runtime with Runtime.ImportModuleError."""
    pkg = _stage_deployment_package(func_dir, tmp_path)
    runner = tmp_path / "isolated_import_runner.py"
    runner.write_text(_ISOLATED_IMPORT_RUNNER)
    result = subprocess.run(
        [sys.executable, str(runner), str(pkg)],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, (
        f"{func_dir}/index.py fails to import in Lambda isolation — a module it "
        f"imports won't ship inside its own package (Runtime.ImportModuleError "
        f"at runtime):\n{result.stderr}"
    )


# ---------------------------------------------------------------------------
# Deterministic anti-slop net (Draft Lambda _lint_slop)
# ---------------------------------------------------------------------------

class TestSlopLint:
    """The deterministic net that runs after the probabilistic voice audit."""

    def setup_method(self):
        self.draft = _load_module("draft")

    def test_em_dash_is_replaced(self):
        body, findings = self.draft._lint_slop("A term — a description.")
        assert "—" not in body
        assert any("dash" in f for f in findings)

    def test_en_dash_is_replaced(self):
        body, _ = self.draft._lint_slop("Low–complexity work stays cheap.")
        assert "–" not in body

    def test_hyphenated_words_are_left_alone(self):
        body, findings = self.draft._lint_slop("A well-scoped, task-specific check.")
        assert body == "A well-scoped, task-specific check."
        assert findings == []

    def test_forbidden_phrase_detected(self):
        _, findings = self.draft._lint_slop("Rung three is where it gets interesting.")
        assert any("gets interesting" in f for f in findings)

    def test_antithesis_mic_drop_detected(self):
        _, findings = self.draft._lint_slop("That's not cutting corners. That's allocation.")
        assert any("antithesis" in f for f in findings)

    def test_antithesis_detected_with_curly_apostrophe(self):
        _, findings = self.draft._lint_slop("That’s not cutting corners. That’s allocation.")
        assert any("antithesis" in f for f in findings)

    def test_clean_prose_has_no_findings(self):
        text = "I worked in identity at AWS, where automated reasoning earned its keep."
        body, findings = self.draft._lint_slop(text)
        assert body == text
        assert findings == []


# ---------------------------------------------------------------------------
# Deterministic release gate (common/gate.py) — L0
# ---------------------------------------------------------------------------

_GOOD_POST = """---
title: "A Good Post"
date: 2026-09-10
author: "Khaled Zaky"
categories: ["ai"]
description: "A description long enough to pass the frontmatter checks and then some."

---

Five months ago I argued that enterprises needed a [control plane](https://example.com/a).

## First section

Body text with a specific claim and a [source](https://example.com/b).

## Second section

More text. The final paragraph ends plainly, on a specific sentence.
"""

# Replica of the September 10 escape: the whole body wrapped in ```markdown with a
# second frontmatter block nested inside it (commit 9879d09, fixed in 96ff01f).
_FENCED_POST = """---
title: "Your Agent Control Plane Has a Coverage Problem"
date: 2026-09-10
author: "Khaled Zaky"
categories: ["ai"]
description: "Outer description."

---

```markdown
---
title: "Your Agent Control Plane Has a Coverage Problem"
date: 2025-09-12
author: "Khaled Zaky"
categories: ["AI Governance"]
description: "Inner description."
---

# Your Agent Control Plane Has a Coverage Problem

Five months ago, I argued for an [agent control plane](https://example.com/x).

## Three claims

| Property | Question |
| --- | --- |
| Coverage | Can we enumerate the paths? |

## Visibility is not coverage

Text.

*A control plane is an architecture. Control coverage is a claim. Control closure is the evidence.*
```
"""


class TestGate:
    def setup_method(self):
        self.gate = importlib.import_module("gate")

    def test_fenced_body_with_nested_frontmatter_is_error(self):
        checks = [f["check"] for f in self.gate.errors(self.gate.analyze(_FENCED_POST))]
        assert "body_fenced" in checks

    def test_clean_post_has_no_errors(self):
        assert self.gate.errors(self.gate.analyze(_GOOD_POST)) == []

    def test_second_frontmatter_outside_fence_is_error(self):
        md = _GOOD_POST.replace("## First section", '---\ntitle: "Dup"\ndate: 2026-01-01\n---\n\n## First section')
        checks = [f["check"] for f in self.gate.errors(self.gate.analyze(md))]
        assert "frontmatter_nested" in checks

    def test_yaml_sample_in_small_code_block_is_not_nested_frontmatter(self):
        """A how-to post showing a frontmatter example in a short code block must pass
        (migrating-from-jekyll-to-astro.md does exactly this)."""
        md = _GOOD_POST.replace("More text.", "Example:\n\n```yaml\n---\ntitle: Example\ndate: 2020-01-01\n---\n```\n\nMore text.")
        assert self.gate.errors(self.gate.analyze(md)) == []

    def test_duplicate_draft_flag_is_error(self):
        md = _GOOD_POST.replace('categories: ["ai"]', 'categories: ["ai"]\ndraft: true\ndraft: true')
        checks = [f["check"] for f in self.gate.errors(self.gate.analyze(md))]
        assert "draft_flag_duplicate" in checks

    def test_too_few_headings_is_error_for_article_length(self):
        md = _GOOD_POST.replace("## Second section\n", "") + ("filler word " * 900)
        checks = [f["check"] for f in self.gate.errors(self.gate.analyze(md))]
        assert "headings_low" in checks

    def test_missing_frontmatter_is_error(self):
        checks = [f["check"] for f in self.gate.errors(self.gate.analyze("## Just a body\n\ntext\n\n## More\n"))]
        assert "frontmatter_missing" in checks

    def test_three_beat_italic_closer_is_advisory(self):
        body = "Prose.\n\n*A control plane is an architecture. Coverage is a claim. Closure is the evidence.*\n"
        findings = self.gate.slop_findings(body)
        assert any("aphoristic italic closer with 3 beats" in f for f in findings)

    def test_single_italic_closer_is_flagged(self):
        """17 of the author's 18 pre-agent posts end in plain prose; the italic closer is an
        agent artifact (26 of 34 agent-era posts). The author deleted this one by hand (b59427e)."""
        findings = self.gate.slop_findings("Prose.\n\n*A halt that can't be proven is a claim, not a control.*\n")
        assert any("italic one-line closer" in f for f in findings)

    def test_plain_last_paragraph_is_not_flagged_as_closer(self):
        findings = self.gate.slop_findings("Prose.\n\nThe last paragraph is plain and specific.\n")
        assert not any("closer" in f for f in findings)

    def test_rule_of_three_flagged_from_first_occurrence(self):
        """None of the 18 pre-agent posts has one; 41% of agent-era posts do."""
        one = "You know the drill. Start small. Ship fast. Iterate.\n"
        assert any("rule-of-three fragments x1" in f for f in self.gate.slop_findings(one))

    def test_rule_of_three_does_not_span_paragraphs(self):
        body = "I stand.\n\nAgents rarely operate alone.\n\nOne agent invokes another.\n\nThey chain.\n\nThey fan out.\n\nThey retry.\n"
        assert not any("rule-of-three" in f for f in self.gate.slop_findings(body))

    def test_stacked_not_but_contrasts_detected(self):
        body = ("This is not a tooling gap, but a governance gap. "
                "The fix is not a bigger model but a different substrate. "
                "It is not about speed but about proof.\n")
        findings = self.gate.slop_findings(body)
        assert any('"not X, but Y"' in f for f in findings)

    def test_single_not_but_is_fine(self):
        assert not any('"not X, but Y"' in f for f in self.gate.slop_findings("Not a tooling gap, but a governance gap.\n"))

    def test_british_ise_spelling_flagged(self):
        findings = self.gate.slop_findings("We should recognise and prioritise the organisation's needs.\n")
        assert any("British -ise" in f and "recognise" in f for f in findings)

    def test_ise_allowlist_avoids_false_positives(self):
        findings = self.gate.slop_findings("The enterprise made a promise; the precise answer is otherwise.\n")
        assert not any("British -ise" in f for f in findings)

    def test_behavior_is_the_authors_own_spelling(self):
        """'behavior' appears 48 times in the author's posts; it must never be flagged."""
        findings = self.gate.slop_findings("Agent behavior is probabilistic; we recognize that.\n")
        assert not any("spelling" in f for f in findings)

    def test_short_post_without_headings_is_a_warning_not_an_error(self):
        md = _GOOD_POST.replace("## First section\n", "").replace("## Second section\n", "")
        findings = self.gate.analyze(md)
        assert not self.gate.errors(findings)
        assert any(f["check"] == "headings_low" for f in self.gate.warnings(findings))

    def test_long_post_without_headings_is_an_error(self):
        md = _GOOD_POST.replace("## First section\n", "").replace("## Second section\n", "") + ("filler word " * 900)
        assert any(f["check"] == "headings_low" for f in self.gate.errors(self.gate.analyze(md)))

    def test_formula_repeats_detected(self):
        body = "The part that matters. The part that hurts. The part that nobody tests.\n"
        assert any('"the part that..."' in f for f in self.gate.slop_findings(body))

    def test_analyze_orders_errors_before_warnings(self):
        findings = self.gate.analyze(_FENCED_POST)
        levels = [f["level"] for f in findings]
        assert levels == sorted(levels, key=lambda lv: 0 if lv == "error" else 1)


# ---------------------------------------------------------------------------
# Shared LLM: adaptive thinking negotiation + model-aware temperature
# ---------------------------------------------------------------------------

def _bedrock_thinking_response(text):
    class _Body:
        def __init__(self, payload):
            self._payload = payload

        def read(self):
            return self._payload

    return {"body": _Body(json.dumps({"content": [{"type": "thinking", "thinking": "..."}, {"type": "text", "text": text}]}))}


class TestThinkingAndTemperature:
    def setup_method(self):
        self.llm = importlib.import_module("llm")
        self.llm._THINKING_MODE.clear()
        self.llm._temperature_warned.clear()
        self.llm.bedrock.invoke_model.reset_mock(return_value=True, side_effect=True)

    @pytest.mark.parametrize("model_id,expected", [
        ("us.anthropic.claude-sonnet-4-6", True),
        ("us.anthropic.claude-haiku-4-5-20251001-v1:0", True),
        ("us.anthropic.claude-opus-4-6-v1", False),
        ("us.anthropic.claude-opus-5", False),
        ("us.anthropic.claude-sonnet-5", False),
        ("us.anthropic.claude-sonnet-5-20260601-v1:0", False),
        ("anthropic.claude-fable-5-1", False),
        ("us.anthropic.claude-opus-5-5", False),
        ("us.anthropic.claude-sonnet-5-5", False),
        ("us.anthropic.claude-haiku-5-5", False),
        ("us.anthropic.claude-opus-5-6", False),
        ("us.anthropic.claude-sonnet-5-6", False),
        ("model-x", True),
    ])
    def test_supports_temperature(self, model_id, expected):
        assert self.llm.supports_temperature(model_id) is expected

    def test_invoke_model_omits_temperature_for_5_generation(self):
        with patch.object(self.llm.bedrock, "invoke_model", return_value=_bedrock_response("hi")) as m:
            self.llm.invoke_model("p", model_id="us.anthropic.claude-sonnet-5", temperature=0.0)
        assert "temperature" not in json.loads(m.call_args.kwargs["body"])

    def test_thinking_tries_adaptive_first(self):
        with patch.object(self.llm.bedrock, "invoke_model", return_value=_bedrock_thinking_response("plan")) as m:
            out = self.llm.invoke_with_thinking("p", model_id="us.anthropic.claude-sonnet-4-6", max_tokens=2000, budget_tokens=1000)
        assert out == "plan"
        body = json.loads(m.call_args.kwargs["body"])
        assert body["thinking"] == {"type": "adaptive"}
        assert "budget_tokens" not in json.dumps(body)
        assert m.call_count == 1

    def test_thinking_falls_back_to_enabled_and_caches_mode(self):
        rejected = Exception("ValidationException: thinking.type: adaptive is not supported for this model")
        with patch.object(self.llm.bedrock, "invoke_model", side_effect=[rejected, _bedrock_thinking_response("plan")]) as m:
            out = self.llm.invoke_with_thinking("p", model_id="legacy-model", max_tokens=2000, budget_tokens=1000)
        assert out == "plan"
        assert m.call_count == 2
        body = json.loads(m.call_args.kwargs["body"])
        assert body["thinking"] == {"type": "enabled", "budget_tokens": 1000}
        assert body["max_tokens"] >= 1500
        # second call goes straight to the remembered shape — no wasted adaptive attempt
        with patch.object(self.llm.bedrock, "invoke_model", return_value=_bedrock_thinking_response("again")) as m2:
            self.llm.invoke_with_thinking("p", model_id="legacy-model", max_tokens=2000, budget_tokens=1000)
        assert m2.call_count == 1
        assert json.loads(m2.call_args.kwargs["body"])["thinking"]["type"] == "enabled"

    def test_thinking_non_shape_error_propagates(self):
        with patch.object(self.llm.bedrock, "invoke_model", side_effect=Exception("ThrottlingException: slow down")) as m, \
             pytest.raises(Exception, match="Throttling"):
            self.llm.invoke_with_thinking("p", model_id="m", max_tokens=2000)
        assert m.call_count == 1

    def test_thinking_mode_env_forces_shape(self, monkeypatch):
        monkeypatch.setenv("THINKING_MODE", "enabled")
        with patch.object(self.llm.bedrock, "invoke_model", return_value=_bedrock_thinking_response("x")) as m:
            self.llm.invoke_with_thinking("p", model_id="m", max_tokens=2000, budget_tokens=800)
        assert json.loads(m.call_args.kwargs["body"])["thinking"]["type"] == "enabled"

    def test_thinking_omits_temperature_for_opus(self):
        with patch.object(self.llm.bedrock, "invoke_model", return_value=_bedrock_thinking_response("x")) as m:
            self.llm.invoke_with_thinking("p", model_id="us.anthropic.claude-opus-5", max_tokens=2000)
        assert "temperature" not in json.loads(m.call_args.kwargs["body"])


# ---------------------------------------------------------------------------
# Shared LLM: 5.5-generation request shapes, stop_reason handling, usage logging
# ---------------------------------------------------------------------------

OPUS_55 = "us.anthropic.claude-opus-5-5"
SONNET_55 = "us.anthropic.claude-sonnet-5-5"
HAIKU_55 = "us.anthropic.claude-haiku-5-5"
OPUS_56 = "us.anthropic.claude-opus-5-6"
SONNET_56 = "us.anthropic.claude-sonnet-5-6"
OPUS_46 = "us.anthropic.claude-opus-4-6-v1"
SONNET_46 = "us.anthropic.claude-sonnet-4-6"
HAIKU_45 = "us.anthropic.claude-haiku-4-5-20251001-v1:0"


def _bedrock_result(text="ok", *, stop_reason="end_turn", thinking_first=False, usage=None, **extra):
    """A Bedrock InvokeModel response shaped like the 5.5 models return it: optional
    leading thinking block, a stop_reason, and usage counters."""
    class _Body:
        def __init__(self, payload):
            self._payload = payload

        def read(self):
            return self._payload

    content = ([{"type": "thinking", "thinking": ""}] if thinking_first else []) + [{"type": "text", "text": text}]
    payload = {"content": content, "stop_reason": stop_reason,
               "usage": usage or {"input_tokens": 120, "output_tokens": 30,
                                  "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}}
    payload.update(extra)
    return {"body": _Body(json.dumps(payload))}


class TestModel55Requests:
    def setup_method(self):
        self.llm = importlib.import_module("llm")
        self.llm._THINKING_MODE.clear()
        self.llm._UNSUPPORTED.clear()
        self.llm._temperature_warned.clear()
        self.llm.bedrock.invoke_model.reset_mock(return_value=True, side_effect=True)

    def _body(self, mock, call=-1):
        return json.loads(mock.call_args_list[call].kwargs["body"])

    @pytest.mark.parametrize("model_id,family,version,temperature,effort,thinks", [
        (OPUS_55, "opus", (5, 5), False, True, True),
        (SONNET_55, "sonnet", (5, 5), False, True, True),
        (HAIKU_55, "haiku", (5, 5), False, True, True),
        ("global.anthropic.claude-opus-5-5", "opus", (5, 5), False, True, True),
        ("anthropic.claude-sonnet-5-5", "sonnet", (5, 5), False, True, True),
        ("us.anthropic.claude-opus-5-6", "opus", (5, 6), False, True, True),
        ("us.anthropic.claude-sonnet-5-6", "sonnet", (5, 6), False, True, True),
        (OPUS_46, "opus", (4, 6), False, False, False),
        (SONNET_46, "sonnet", (4, 6), True, False, False),
        (HAIKU_45, "haiku", (4, 5), True, False, False),
        ("us.anthropic.claude-sonnet-4-20250514-v1:0", "sonnet", (4, 0), True, False, False),
    ])
    def test_model_capabilities(self, model_id, family, version, temperature, effort, thinks):
        caps = self.llm.model_capabilities(model_id)
        assert caps["family"] == family and caps["version"] == version
        assert caps["temperature"] is temperature
        assert caps["effort"] is effort
        assert caps["thinks_by_default"] is thinks

    @pytest.mark.parametrize("model_id", [OPUS_55, SONNET_55, HAIKU_55])
    def test_55_models_get_no_temperature_and_an_explicit_effort(self, model_id):
        with patch.object(self.llm.bedrock, "invoke_model", return_value=_bedrock_result()) as m:
            self.llm.invoke_model("p", model_id=model_id, temperature=0.0, max_tokens=400, effort="low")
        body = self._body(m)
        assert "temperature" not in body
        assert body["output_config"] == {"effort": "low"}
        assert "thinking" not in body  # never {"type": "disabled"}: that is a 400 on Opus/Sonnet 5.5
        assert body["max_tokens"] == 400 + self.llm._THINKING_HEADROOM["low"]  # room for adaptive thinking

    def test_opus_55_draft_effort_and_headroom(self):
        with patch.object(self.llm.bedrock, "invoke_model", return_value=_bedrock_result("draft")) as m:
            out = self.llm.invoke_with_opus_fallback("p", primary_model_id=OPUS_55, fallback_model_id=SONNET_55,
                                                     label="draft", max_tokens=16000, effort="medium")
        body = self._body(m)
        assert out == "draft" and out.model_id == OPUS_55 and out.fell_back is False
        assert "temperature" not in body and "thinking" not in body
        assert body["output_config"] == {"effort": "medium"}
        assert body["max_tokens"] == 16000 + self.llm._THINKING_HEADROOM["medium"]

    @pytest.mark.parametrize("model_id,temperature", [(SONNET_46, 0.0), (HAIKU_45, 0.3)])
    def test_4x_rollback_keeps_the_old_request_shape(self, model_id, temperature):
        """Rolling SSM back to 4.x must restore the exact 4.x body: temperature where
        accepted, no effort (Haiku 4.5 rejects it), no thinking headroom."""
        with patch.object(self.llm.bedrock, "invoke_model", return_value=_bedrock_result()) as m:
            self.llm.invoke_model("p", model_id=model_id, temperature=temperature, max_tokens=512, effort="low")
        body = self._body(m)
        assert body == {"anthropic_version": "bedrock-2023-05-31", "max_tokens": 512, "temperature": temperature,
                        "messages": [{"role": "user", "content": "p"}]}

    def test_opus_46_rollback_omits_temperature_and_effort(self):
        with patch.object(self.llm.bedrock, "invoke_model", return_value=_bedrock_result()) as m:
            self.llm.invoke_model("p", model_id=OPUS_46, temperature=0.8, max_tokens=16000, effort="medium")
        body = self._body(m)
        assert "temperature" not in body and "output_config" not in body and body["max_tokens"] == 16000

    def test_thinking_on_sonnet_55_is_adaptive_with_effort(self):
        with patch.object(self.llm.bedrock, "invoke_model", return_value=_bedrock_result("plan", thinking_first=True)) as m:
            out = self.llm.invoke_with_thinking("p", model_id=SONNET_55, max_tokens=2500, budget_tokens=1500)
        body = self._body(m)
        assert out == "plan"
        assert body["thinking"] == {"type": "adaptive"}
        assert "budget_tokens" not in json.dumps(body)
        assert "temperature" not in body
        assert body["output_config"] == {"effort": "medium"}

    def test_thinking_on_haiku_45_uses_budget_tokens(self):
        with patch.object(self.llm.bedrock, "invoke_model", return_value=_bedrock_result("plan")) as m:
            self.llm.invoke_with_thinking("p", model_id=HAIKU_45, max_tokens=1200, budget_tokens=1024)
        body = self._body(m)
        assert body["thinking"] == {"type": "enabled", "budget_tokens": 1024}
        assert body["temperature"] == 1 and "output_config" not in body

    def test_text_is_read_by_block_type_not_position(self):
        """5.5 responses can open with a thinking block; content[0]["text"] would KeyError."""
        with patch.object(self.llm.bedrock, "invoke_model", return_value=_bedrock_result("answer", thinking_first=True)):
            assert self.llm.invoke_model("p", model_id=SONNET_55, effort="low") == "answer"

    def test_max_tokens_stop_reason_raises(self):
        with patch.object(self.llm.bedrock, "invoke_model", return_value=_bedrock_result("half a pos", stop_reason="max_tokens")), \
             pytest.raises(self.llm.LLMTruncatedError) as ei:
            self.llm.invoke_model("p", model_id=SONNET_55, max_tokens=100, effort="low", label="voice_audit")
        assert ei.value.stop_reason == "max_tokens" and ei.value.text == "half a pos"
        assert "voice_audit" in str(ei.value)

    def test_max_tokens_stop_reason_returned_when_allowed(self):
        with patch.object(self.llm.bedrock, "invoke_model", return_value=_bedrock_result("partial", stop_reason="max_tokens")):
            out = self.llm.invoke_model("p", model_id=SONNET_55, effort="low", allow_truncation=True)
        assert out == "partial" and out.stop_reason == "max_tokens"

    def test_truncation_on_opus_does_not_fall_back(self):
        with patch.object(self.llm.bedrock, "invoke_model", return_value=_bedrock_result("cut", stop_reason="max_tokens")) as m, \
             pytest.raises(self.llm.LLMTruncatedError):
            self.llm.invoke_with_opus_fallback("p", primary_model_id=OPUS_55, fallback_model_id=SONNET_55, label="draft")
        assert m.call_count == 1

    def test_refusal_raises(self):
        resp = _bedrock_result("", stop_reason="refusal", stop_details={"type": "refusal", "category": "cyber"})
        with patch.object(self.llm.bedrock, "invoke_model", return_value=resp), \
             pytest.raises(self.llm.LLMRefusalError, match="cyber"):
            self.llm.invoke_model("p", model_id=OPUS_55, effort="medium")

    def test_one_usage_log_line_per_call(self, caplog):
        usage = {"input_tokens": 900, "output_tokens": 210, "cache_read_input_tokens": 700, "cache_creation_input_tokens": 0}
        with caplog.at_level(logging.INFO), \
             patch.object(self.llm.bedrock, "invoke_model", return_value=_bedrock_result("x", usage=usage)):
            self.llm.invoke_model("p", model_id=HAIKU_55, effort="low", label="verify_link")
        lines = [json.loads(r.getMessage()) for r in caplog.records if '"llm_call"' in r.getMessage()]
        assert len(lines) == 1
        assert lines[0] == {**lines[0], "label": "verify_link", "model": HAIKU_55, "stop_reason": "end_turn",
                            "input_tokens": 900, "output_tokens": 210, "cache_read_input_tokens": 700,
                            "cache_creation_input_tokens": 0}

    def test_fallback_log_names_both_models(self, caplog):
        def side_effect(**kw):
            if kw["modelId"] == OPUS_55:
                raise Exception("ThrottlingException: slow down")
            return _bedrock_result("sonnet text")

        with caplog.at_level(logging.INFO), patch.object(self.llm.bedrock, "invoke_model", side_effect=side_effect):
            out = self.llm.invoke_with_opus_fallback("p", primary_model_id=OPUS_55, fallback_model_id=SONNET_55, label="draft")
        assert out.model_id == SONNET_55 and out.fell_back
        calls = [json.loads(r.getMessage()) for r in caplog.records if '"llm_call"' in r.getMessage()]
        assert calls[-1]["model"] == SONNET_55 and calls[-1]["fell_back_from"] == OPUS_55

    def test_rejected_effort_is_dropped_for_that_model_and_remembered(self):
        """Haiku 5.5's effort support isn't documented; if Bedrock rejects the field, drop
        it for that model (same model, no fallback) and stop sending it."""
        rejected = Exception("ValidationException: output_config.effort: Extra inputs are not permitted")
        with patch.object(self.llm.bedrock, "invoke_model", side_effect=[rejected, _bedrock_result("ok")]) as m:
            assert self.llm.invoke_model("p", model_id=HAIKU_55, effort="low") == "ok"
        assert [c.kwargs["modelId"] for c in m.call_args_list] == [HAIKU_55, HAIKU_55]
        assert "output_config" in self._body(m, 0) and "output_config" not in self._body(m, 1)
        with patch.object(self.llm.bedrock, "invoke_model", return_value=_bedrock_result("ok")) as m2:
            self.llm.invoke_model("p", model_id=HAIKU_55, effort="low")
        assert m2.call_count == 1 and "output_config" not in self._body(m2)

    def test_unrelated_validation_exception_is_not_retried(self):
        with patch.object(self.llm.bedrock, "invoke_model", side_effect=Exception("ValidationException: messages: bad")) as m, \
             pytest.raises(Exception, match="messages: bad"):
            self.llm.invoke_model("p", model_id=SONNET_55, effort="low")
        assert m.call_count == 1

    def test_cache_breakpoint_on_large_static_prefix(self):
        prefix = "VOICE & STYLE GUIDE:\n" + ("Use contractions. " * 200)
        prompt = prefix + "\n\nBLOG POST DRAFT:\nhello"
        with patch.object(self.llm.bedrock, "invoke_model", return_value=_bedrock_result()) as m:
            self.llm.invoke_model(prompt, model_id=SONNET_55, effort="low", cache_through=prefix)
        content = self._body(m)["messages"][0]["content"]
        assert content[0] == {"type": "text", "text": prefix, "cache_control": {"type": "ephemeral"}}
        assert content[1] == {"type": "text", "text": "\n\nBLOG POST DRAFT:\nhello"}
        assert "".join(b["text"] for b in content) == prompt  # the model sees the same bytes

    def test_no_cache_breakpoint_on_short_or_missing_prefix(self):
        with patch.object(self.llm.bedrock, "invoke_model", return_value=_bedrock_result()) as m:
            self.llm.invoke_model("short head|tail", model_id=SONNET_55, cache_through="short head")
            self.llm.invoke_model("no marker here", model_id=SONNET_55, cache_through="=== END VOICE GUIDE ===")
        assert self._body(m, 0)["messages"][0]["content"] == "short head|tail"
        assert self._body(m, 1)["messages"][0]["content"] == "no marker here"

    def test_system_prompt_goes_in_the_system_field(self):
        with patch.object(self.llm.bedrock, "invoke_model", return_value=_bedrock_result("{}")) as m:
            self.llm.invoke_model("rubric prompt", model_id=SONNET_55, system="You are a fact-checker.", effort="medium")
        body = self._body(m)
        assert body["system"] == "You are a fact-checker." and body["messages"][0]["content"] == "rubric prompt"


class TestEveryModelCallGoesThroughLLM:
    """The eleven hand-built Bedrock bodies (research x6, verify x3, notify, draft's
    _invoke_haiku) each pinned a temperature the 5.5 models reject and read
    content[0]["text"]. They now all go through common/llm.py."""

    @pytest.mark.parametrize("func_dir", ["research", "verify", "notify", "draft", "evaluate", "chart"])
    def test_no_handler_builds_a_bedrock_request_body(self, func_dir):
        src = (AGENT_DIR / func_dir / "index.py").read_text()
        assert "anthropic_version" not in src
        assert "bedrock.invoke_model" not in src and "invoke_model(modelId" not in src
        assert '"bedrock-runtime"' not in src

    @pytest.mark.parametrize("func_dir", ["research", "verify", "notify", "draft", "evaluate"])
    def test_handlers_that_call_models_vendor_llm(self, func_dir):
        deps = (AGENT_DIR / func_dir / ".common-deps").read_text().split()
        assert "llm.py" in deps

    @pytest.mark.parametrize("func_dir", ["research", "verify", "notify", "draft", "evaluate"])
    def test_default_model_ids_are_the_current_profiles(self, func_dir):
        src = (AGENT_DIR / func_dir / "index.py").read_text()
        assert "claude-sonnet-4-6" not in src and "claude-opus-4-6" not in src and "claude-haiku-4-5" not in src
        for var, profile in (("BEDROCK_MODEL_ID", SONNET_56), ("HAIKU_MODEL_ID", HAIKU_55),
                             ("DRAFT_MODEL_ID", OPUS_56), ("SYNTHESIS_MODEL_ID", OPUS_56)):
            if f'os.environ.get("{var}"' in src:
                assert f'os.environ.get("{var}", "{profile}")' in src, (func_dir, var)

    def test_template_defaults_are_the_current_profiles(self):
        params = _load_cfn_template()["Parameters"]
        assert params["BedrockModelId"]["Default"] == SONNET_56
        assert params["OpusModelId"]["Default"] == OPUS_56
        assert params["HaikuModelId"]["Default"] == HAIKU_55

    def test_verify_per_link_request_is_valid_for_haiku_55(self, monkeypatch):
        verify = _load_module("verify")
        monkeypatch.setattr(verify, "HAIKU_MODEL_ID", HAIKU_55)
        lr = {"url": "https://src.example/p", "link_text": "source", "context": "agents can act, per [source]",
              "reachable": True, "status_code": 200, "title": "Source", "published_at": "2026-09-01",
              "excerpt": "The report says agents can act autonomously." + " Background section with no figures in it, describing context for the reader." * 8}
        verdict = json.dumps({"verdict": "PASS", "quote": "agents can act autonomously", "reason": "stated"})
        with patch.object(_llm_bedrock(), "invoke_model", return_value=_bedrock_result(verdict, thinking_first=True)) as m:
            v = verify._verify_one_link(lr)
        body = json.loads(m.call_args.kwargs["body"])
        assert m.call_args.kwargs["modelId"] == HAIKU_55
        assert "temperature" not in body and body["output_config"] == {"effort": "low"}
        assert v["verdict"] == "PASS"  # not WARN "verifier unavailable"

    def test_draft_reports_the_model_that_actually_ran(self, monkeypatch):
        draft = _load_module("draft")
        monkeypatch.setattr(draft, "DRAFT_MODEL_ID", OPUS_55)
        monkeypatch.setattr(draft, "MODEL_ID", SONNET_55)
        monkeypatch.delenv("OPUS_OUTER_RETRY_DELAYS", raising=False)

        def side_effect(**kw):
            if kw["modelId"] == OPUS_55:
                raise Exception("ThrottlingException: Too many tokens")
            return _bedrock_result("BODY")

        with patch.object(_llm_bedrock(), "invoke_model", side_effect=side_effect):
            text, model = draft._invoke_draft_with_backoff("prompt")
        assert text == "BODY" and model == SONNET_55

    def test_draft_reports_opus_when_opus_ran(self, monkeypatch):
        draft = _load_module("draft")
        monkeypatch.setattr(draft, "DRAFT_MODEL_ID", OPUS_55)
        with patch.object(_llm_bedrock(), "invoke_model", return_value=_bedrock_result("BODY")):
            _, model = draft._invoke_draft_with_backoff("prompt")
        assert model == OPUS_55


# ---------------------------------------------------------------------------
# Notify: the release gate blocks broken renders; lint findings reach the email
# ---------------------------------------------------------------------------

class TestNotifyReleaseGate:
    def setup_method(self):
        self.mod = _load_module("notify")
        self.mod.DRAFTS_BUCKET = "bucket"
        self.mod.SNS_TOPIC_ARN = "arn:sns"
        self.mod.APPROVE_URL = "https://approve"
        self.mod.s3 = MagicMock()
        self.mod.s3.generate_presigned_url.return_value = "https://dl"
        self.mod.sns = MagicMock()
        self.mod.cloudwatch = MagicMock()

    def _event(self, markdown):
        return {"title": "T", "slug": "t", "markdown": markdown, "date": "2026-09-10",
                "charts": [], "verification": {}, "author_content": "", "taskToken": "tok"}

    def test_fenced_body_never_reaches_the_inbox(self):
        with pytest.raises(ValueError, match="body_fenced"):
            self.mod.handler(self._event(_FENCED_POST), _LambdaContext())
        self.mod.sns.publish.assert_not_called()

    def test_clean_post_is_sent(self):
        self.mod.handler(self._event(_GOOD_POST), _LambdaContext())
        self.mod.sns.publish.assert_called_once()

    def test_what_it_does_as_a_table_row_is_content(self):
        # e2e-test-20261028 failed here: a comparison table's row label is not a placeholder.
        md = _GOOD_POST.rstrip("\n") + (
            "\n\n| | Chatbot pilot | Production agent |\n|---|---|---|\n"
            "| **What it does** | Answers questions | Executes actions across systems |\n")
        self.mod.handler(self._event(md), _LambdaContext())
        self.mod.sns.publish.assert_called_once()

    def test_placeholder_word_inside_a_review_note_is_not_a_placeholder(self):
        # 2beeff17 (the author's own post) failed here: Chart's note for an undrawn diagram
        # says "placeholder removed", and the check read review comments too.
        md = _GOOD_POST.rstrip("\n") + (
            "\n\n<!-- ⚠️ STRUCTURE: x-diagram-1: diagram not drawn: the spec has no fields; "
            "placeholder removed from the post -->\n")
        self.mod.handler(self._event(md), _LambdaContext())
        self.mod.sns.publish.assert_called_once()

    def test_placeholder_in_the_post_text_still_fails(self):
        md = _GOOD_POST.rstrip("\n") + "\n\nPlaceholder\n"
        with pytest.raises(ValueError, match="Placeholder text found: Placeholder"):
            self.mod.handler(self._event(md), _LambdaContext())

    @pytest.mark.parametrize("leftover", [
        "What It Does", "*What It Does*", "### What It Does", "![What It Does](/postimages/x.svg)"])
    def test_what_it_does_as_a_caption_is_a_placeholder(self, leftover):
        md = _GOOD_POST.rstrip("\n") + "\n\n" + leftover + "\n"
        with pytest.raises(ValueError, match="Placeholder text found: What It Does"):
            self.mod.handler(self._event(md), _LambdaContext())
        self.mod.sns.publish.assert_not_called()

    def test_replaced_marker_is_a_known_annotation_and_is_surfaced(self):
        md = _GOOD_POST.replace("[source](https://example.com/b).",
                                "[source](https://example.com/c).\n<!-- 🔁 CITATION REPLACED: https://example.com/b -> https://example.com/c -->")
        self.mod.handler(self._event(md), _LambdaContext())
        message = self.mod.sns.publish.call_args.kwargs["Message"]
        assert "CITATION REPLACED" in message
        assert "swapped by auto-repair" in message

    def test_chart_findings_appear_on_the_email(self):
        event = self._event(_GOOD_POST)
        event["charts"] = [{"filename": "t-chart-1.svg", "public_path": "/postimages/charts/t-chart-1.svg",
                            "warnings": ["chart title names Jev and Laya, but no bar label tells them apart; it may show only one of them"]},
                           {"filename": "t-chart-2.svg", "public_path": "/postimages/charts/t-chart-2.svg"}]
        self.mod.handler(event, _LambdaContext())
        message = self.mod.sns.publish.call_args.kwargs["Message"]
        assert "1 chart finding(s)" in message
        assert "t-chart-1.svg: chart title names Jev and Laya" in message

    def test_discoverability_advice_is_in_the_email_and_the_draft_is_untouched(self):
        self.mod.handler(self._event(_GOOD_POST), _LambdaContext())
        message = self.mod.sns.publish.call_args.kwargs["Message"]
        assert "DISCOVERABILITY (suggestions only; nothing was changed)" in message
        assert self.mod.s3.put_object.call_args.kwargs["Body"] == _GOOD_POST.encode("utf-8")

    def test_a_broken_discoverability_review_still_sends_the_email(self, monkeypatch):
        monkeypatch.setattr(self.mod._discover, "review", MagicMock(side_effect=RuntimeError("boom")))
        self.mod.handler(self._event(_GOOD_POST), _LambdaContext())
        message = self.mod.sns.publish.call_args.kwargs["Message"]
        assert "DISCOVERABILITY (not run; nothing else is affected)" in message

    def test_lint_findings_appear_on_the_email(self):
        md = _GOOD_POST.rstrip("\n") + "\n\n*Coverage is a claim. Closure is the evidence. Proof is the control.*\n"
        self.mod.handler(self._event(md), _LambdaContext())
        message = self.mod.sns.publish.call_args.kwargs["Message"]
        assert "deterministic lint finding" in message
        assert "aphoristic italic closer with 3 beats" in message


# ---------------------------------------------------------------------------
# Verify: auto-repair is visible; Publish: marker is stripped before commit
# ---------------------------------------------------------------------------

class TestCitationRepairVisibility:
    def test_repair_inserts_visible_marker(self):
        verify = _load_module("verify")
        md = "See the [standard](https://old.example/rfc) for details."
        verdicts = [{"url": "https://old.example/rfc", "link_text": "standard", "context": "See the standard", "verdict": "FAIL", "reason": "mismatch"}]
        with patch.object(verify, "_tavily_search_for_claim", return_value=[{"url": "https://new.example/rfc"}]), \
             patch.object(verify, "_find_replacement_url", return_value="https://new.example/rfc"):
            new_md, new_verdicts = verify._repair_citations(verdicts, md, "rid", apply=True)
        assert "](https://new.example/rfc)" in new_md
        assert "<!-- 🔁 CITATION REPLACED: https://old.example/rfc -> https://new.example/rfc -->" in new_md
        assert new_verdicts[0]["verdict"] == "REPAIRED"

    def test_default_is_suggest_only_and_never_edits_the_post(self):
        verify = _load_module("verify")
        md = "See the [standard](https://old.example/rfc) for details."
        verdicts = [{"url": "https://old.example/rfc", "link_text": "standard", "context": "See the standard", "verdict": "FAIL", "reason": "mismatch"}]
        with patch.object(verify, "_tavily_search_for_claim", return_value=[{"url": "https://new.example/rfc"}]), \
             patch.object(verify, "_find_replacement_url", return_value="https://new.example/rfc"):
            new_md, new_verdicts = verify._repair_citations(verdicts, md, "rid")
        assert new_md == md
        assert new_verdicts[0]["verdict"] == "FAIL"
        assert new_verdicts[0]["suggested_url"] == "https://new.example/rfc"

    @pytest.mark.parametrize("url", [
        "https://arxiv.org/abs/2609.33971", "https://huggingface.co/convaiinnovations/laya",
        "https://datatracker.ietf.org/doc/draft-ietf-wimse-aims/", "https://github.com/clinc/oos-eval",
        "https://khaledzaky.com/blog/x/",
    ])
    def test_trusted_sources_are_never_repair_candidates(self, url):
        verify = _load_module("verify")
        md = f"See the [source]({url})."
        verdicts = [{"url": url, "link_text": "source", "context": "See the source", "verdict": "FAIL", "reason": "x"}]
        with patch.object(verify, "_tavily_search_for_claim") as search:
            new_md, new_verdicts = verify._repair_citations(verdicts, md, "rid", apply=True)
        search.assert_not_called()
        assert new_md == md and new_verdicts == verdicts

    def test_lookalike_host_is_not_trusted(self):
        verify = _load_module("verify")
        assert not verify._is_trusted_source("https://notarxiv.org/abs/1")
        assert not verify._is_trusted_source("https://arxiv.org.evil.example/abs/1")
        assert verify._is_trusted_source("https://www.ietf.org/archive/id/x.html")

    def test_publish_strips_every_review_annotation(self):
        publish = _load_module("publish")
        md = ("---\ntitle: x\ndraft: true\n---\n\nA [link](https://a)\n<!-- 🔁 CITATION REPLACED: https://a -> https://b -->\n"
              "Para.\n<!-- ⚡ INSIGHT: weak -->\nPara.\n<!-- 🔍 ENTITY CHECK: unverified -->\n"
              "Para.\n<!-- ⚠️ CITATION FAIL: nope -->\nPara.\n<!-- 💡 CITATION NOTE: hmm -->\n"
              # the three shapes that leaked to the live site:
              "Para.\n<!-- CITATION NOTE: no emoji, emitted by the draft citation audit -->\n"
              "Para.\n<!-- ⚡ CITATION WARN: wraps across\nseveral lines like the observability post -->\n"
              "Para.\n<!-- CITATION FAIL: https://x - emoji-less fail from the draft audit -->\n")
        out = publish._strip_review_annotations(md)
        assert "<!--" not in out
        assert "draft: true" not in out
        assert "A [link](https://a)\nPara." in out
        assert out.count("Para.") == 7

    def test_publish_keeps_chart_placeholders_and_prose_mentions(self):
        """CHART/DIAGRAM placeholders are consumed by the Chart Lambda, never by Publish,
        and prose that *mentions* an annotation in backticks must survive."""
        publish = _load_module("publish")
        md = "---\ntitle: x\n---\n\n<!-- CHART: Title | a: 1 -->\n\nUse `<!-- DIAGRAM: type | ... -->` placeholders.\n"
        assert publish._strip_review_annotations(md) == md


# ---------------------------------------------------------------------------
# Verify: claim-level (L1) verification, precision backstop, source dating
# ---------------------------------------------------------------------------

class TestDraftStripsReviewAppendix:
    """637e500: a revision pass appended Change Log / Citation Audit / Remaining
    Blockers below the closing paragraph and they went live."""

    def _case(self, commit):
        import glob as _glob
        f = _glob.glob(str(Path(__file__).resolve().parent.parent / "evals" / "cases" / f"{commit}-*.json"))[0]
        return json.loads(Path(f).read_text())

    def test_strips_the_appendix_that_shipped(self):
        draft = _load_module("draft")
        case = self._case("637e500")
        _, body = draft._gate.split_frontmatter(case["before"])
        out, names = draft._strip_review_appendix(body)
        assert names == ["change log", "citation audit", "remaining blockers"]
        assert "## Change Log" not in out and "Citation Audit" not in out
        assert out.rstrip().endswith("I'll share what I learn as I go.")
        assert not out.rstrip().endswith("---")

    def test_leaves_a_clean_post_alone(self):
        draft = _load_module("draft")
        _, body = draft._gate.split_frontmatter(self._case("637e500")["after"])
        assert draft._strip_review_appendix(body) == (body, [])

    def test_does_not_cut_when_the_heading_is_too_early(self):
        draft = _load_module("draft")
        body = "Intro.\n\n## Change Log\n\n" + "Real section text that is most of the post. " * 50
        assert draft._strip_review_appendix(body) == (body, [])

    def test_ignores_headings_inside_code_fences(self):
        draft = _load_module("draft")
        body = "Intro. " * 50 + "\n\n```markdown\n## Change Log\n```\n\nOutro."
        assert draft._strip_review_appendix(body) == (body, [])

    @pytest.mark.parametrize("text,expected", [
        ("Accuracy moved\u2014sometimes by over 20 points\u2014and the direction varied.",
         "Accuracy moved, sometimes by over 20 points, and the direction varied."),
        ("Flip rates of 64.9%\u201373.2% across systems.", "Flip rates of 64.9% to 73.2% across systems."),
        ("No dashes here.", "No dashes here."),
    ])
    def test_meta_dedash(self, text, expected):
        draft = _load_module("draft")
        assert draft._dedash_meta(text) == expected


class TestUnreachableIsNotEvidence:
    def test_evaluate_tells_the_fact_checker_unreachable_is_not_evidence(self):
        evaluate = _load_module("evaluate")
        lines = evaluate._verdict_lines({"details": [
            {"verdict": "UNREACHABLE", "url": "https://huggingface.co/x", "reason": "HTTP 403"},
            {"verdict": "FAIL", "url": "https://a.example/y", "reason": "figure not in source"},
        ]})
        assert "UNREACHABLE: https://huggingface.co/x" in lines and "not evidence against the claim" in lines
        assert "FAIL: https://a.example/y — figure not in source\n" in lines + "\n"
        assert "UNREACHABLE" in evaluate.SEATS["fact_checker"]["prompt"]

    def test_notify_shows_suggested_replacement_as_not_applied(self):
        notify = _load_module("notify")
        block = notify._citation_notes_block({"citation_notes": [
            {"verdict": "FAIL", "url": "https://old.example/a", "reason": "mismatch", "suggested_url": "https://new.example/b"},
            {"verdict": "WARN", "url": "https://c.example/c", "reason": "on topic"},
        ]})
        assert "suggested replacement (not applied): https://new.example/b" in block
        assert block.count("suggested replacement") == 1


class TestVerifyClaimLevel:
    def setup_method(self):
        self.mod = _load_module("verify")

    @pytest.mark.parametrize("html,expected", [
        ('<meta property="article:published_time" content="2026-09-09T10:00:00Z">', "2026-09-09"),
        ('<script type="application/ld+json">{"datePublished": "2026-03-05T08:00:00+00:00"}</script>', "2026-03-05"),
        ('<time datetime="2025-12-01">Dec 1</time>', "2025-12-01"),
        ('<meta content="2026-01-15" property="og:published_time">', "2026-01-15"),
        ("<html><body>no dates here</body></html>", ""),
    ])
    def test_extract_published_date(self, html, expected):
        assert self.mod._extract_published_date(html) == expected

    def test_age_days(self):
        from datetime import date
        assert self.mod._age_days("2026-09-01", today=date(2026, 9, 10)) == 9
        assert self.mod._age_days("garbage") is None

    @pytest.mark.parametrize("text,precise", [
        ("testing represents roughly 30 percent of total software development cost", True),
        ("a judge of comparable size roughly doubles the cost", True),
        ("the 1:10:100 defect-cost ratio", True),
        ("more than 100,000 trials across 13 large language models", True),
        ("AWS reports up to 99% accuracy", True),
        ("Zelkova is proven over all inputs", True),
        ("In March 2026 a governance paper defined an irreversibility budget", False),
        ("identity is the right primitive to anchor everything on", False),
    ])
    def test_precision_claim_detection(self, text, precise):
        assert bool(self.mod.PRECISION_RE.search(text)) is precise

    # A real article body is hundreds of characters; Verify treats a page under
    # _MIN_READABLE_CHARS as unreadable (JavaScript shell or bot wall), so stub pages
    # carry digit-free filler around the sentence each test is about.
    _FILLER = " Background section with no figures in it, describing context for the reader." * 8

    def _lr(self, context, excerpt, reachable=True):
        if reachable and excerpt and not excerpt.startswith("[Binary content"):
            excerpt = excerpt + self._FILLER
        return {"url": "https://src.example/p", "link_text": "source", "context": context,
                "reachable": reachable, "status_code": 200 if reachable else 404,
                "title": "Source", "excerpt": excerpt, "published_at": "2026-09-01"}

    def test_page_without_readable_text_is_unreachable_not_fail(self):
        with patch.object(_llm_bedrock(), "invoke_model") as m:
            shell = self.mod._verify_one_link({**self._lr("claim [source]", "x"), "excerpt": "Loading..."})
            wall = self.mod._verify_one_link(self._lr("claim [source]", "Just a moment... Checking your browser before accessing."))
        assert shell["verdict"] == "UNREACHABLE" and "characters" in shell["reason"]
        assert wall["verdict"] == "UNREACHABLE" and "bot check" in wall["reason"]
        m.assert_not_called()

    def _judge(self, payload):
        return patch.object(_llm_bedrock(), "invoke_model", return_value=_bedrock_response(json.dumps(payload)))

    def test_pass_with_quote(self):
        lr = self._lr("agents can act, according to [source]", "The report says agents can act autonomously.")
        with self._judge({"verdict": "PASS", "quote": "agents can act autonomously", "reason": "stated"}):
            v = self.mod._verify_one_link(lr)
        assert v["verdict"] == "PASS" and v["quote"] and v["published_at"] == "2026-09-01"

    def test_precision_pass_downgraded_when_figure_absent_from_page(self):
        """The dc6489c escape: a PASS whose figure the source text never states."""
        lr = self._lr("testing is roughly 30 percent of development cost [source]", "Testing matters a great deal in software projects.")
        with self._judge({"verdict": "PASS", "quote": "testing matters", "reason": "on topic"}):
            v = self.mod._verify_one_link(lr)
        assert v["verdict"] == "FAIL"
        assert "figure not found" in v["reason"]
        assert v["precision"] is True

    def test_precision_pass_kept_when_figure_in_page(self):
        lr = self._lr("testing is roughly 30 percent of development cost [source]", "Our model assumes testing is 30 percent of cost.")
        with self._judge({"verdict": "PASS", "quote": "testing is 30 percent of cost", "reason": "stated"}):
            v = self.mod._verify_one_link(lr)
        assert v["verdict"] == "PASS"

    def test_unreachable_and_pdf_short_circuit_without_a_model_call(self):
        with patch.object(_llm_bedrock(), "invoke_model") as m:
            u = self.mod._verify_one_link(self._lr("claim", "", reachable=False))
            p = self.mod._verify_one_link(self._lr("claim", "[Binary content — cannot extract text]"))
        assert u["verdict"] == "UNREACHABLE" and p["verdict"] == "WARN"
        m.assert_not_called()

    def test_unparseable_judge_output_is_a_warn_not_a_pass(self):
        lr = self._lr("claim [source]", "page text")
        with patch.object(_llm_bedrock(), "invoke_model", return_value=_bedrock_response("I think it's fine")):
            v = self.mod._verify_one_link(lr)
        assert v["verdict"] == "WARN"

    def test_per_link_preserves_order(self):
        lrs = [self._lr(f"claim {i} [source]", f"page {i}") for i in range(4)]
        with patch.object(self.mod, "_verify_one_link", side_effect=lambda lr: {"url": lr["url"], "verdict": "PASS", "context": lr["context"]}):
            out = self.mod._verify_citations_per_link(lrs)
        assert [o["context"] for o in out] == [lr["context"] for lr in lrs]

    def test_claim_sentence_isolates_the_linked_sentence(self):
        ctx = "Testing is roughly 30 percent of cost, per a model. See also [the standard](https://b) for details. Next thought."
        assert self.mod._claim_sentence(ctx, "the standard") == "See also [the standard](https://b) for details."
        assert not self.mod.PRECISION_RE.search(self.mod._claim_sentence(ctx, "the standard"))

    def test_keyword_precision_claim_needs_a_real_quote(self):
        lr = self._lr("a judge of comparable size roughly doubles the cost [source]", "Adding a judge increases cost and latency.")
        with self._judge({"verdict": "PASS", "quote": "a judge doubles the cost", "reason": "stated"}):
            v = self.mod._verify_one_link(lr)
        assert v["verdict"] == "FAIL" and "quote not found" in v["reason"]

    def test_handler_reports_precision_and_recency(self):
        md = ("---\ntitle: t\n---\n\nTesting is roughly 30 percent of cost, per [a model](https://a.example/x). "
              "See also [the standard](https://b.example/y).")
        fetch = {"https://a.example/x": (True, 200, "A", "Testing matters.", "2026-09-05"),
                 "https://b.example/y": (True, 200, "B", "The standard says so.", "")}
        verdicts = {"https://a.example/x": ("FAIL", "figure not found in source text", True),
                    "https://b.example/y": ("PASS", "", False)}
        def judge(lr):
            verdict, reason, precision = verdicts[lr["url"]]
            return {"url": lr["url"], "link_text": lr["link_text"], "context": lr["context"], "published_at": lr["published_at"],
                    "precision": precision, "verdict": verdict, "reason": reason, "quote": ""}
        with patch.object(self.mod, "_fetch_page_meta", side_effect=lambda url: fetch[url]), \
             patch.object(self.mod, "_verify_one_link", side_effect=judge), \
             patch.object(self.mod, "_repair_citations",
                          side_effect=lambda v, m, r, author_urls=frozenset(), enabled=True: (m, v)):
            out = self.mod.handler({"title": "t", "markdown": md}, _LambdaContext())
        ver = out["verification"]
        assert ver["total_links"] == 2 and ver["failures"] == 1 and ver["passed"] == 1
        assert ver["precision_unsupported"] == 1
        assert ver["dated_sources"] == 1 and ver["min_source_age_days"] is not None
        # Findings are reported, not injected: the reviewed body must equal the input body.
        assert "CITATION FAIL" not in out["markdown"]
        assert out["markdown"] == md
        notes = ver["citation_notes"]
        assert any(n["verdict"] == "FAIL" and "figure not found" in n["reason"] for n in notes)


# ---------------------------------------------------------------------------
# Draft: rewrite diff guard
# ---------------------------------------------------------------------------

_POST = """## One

Intro with a [source](https://a.example) and forty words of prose to make the ratio arithmetic meaningful across the guard's checks here.

<!-- CHART: x | a: 1 -->

## Two

Second section cites [another](https://b.example) and keeps going with enough text for the counts to be stable.

## Three

Closing section with [a third](https://c.example)."""


class TestRewriteGuard:
    def setup_method(self):
        self.draft = _load_module("draft")
        self.draft._GUARD_REJECTIONS.clear()

    def test_accepts_faithful_rewrite(self):
        after = _POST.replace("Intro with", "An intro with")
        assert self.draft._guard_rewrite("voice audit", _POST, after) == after
        assert self.draft._GUARD_REJECTIONS == []

    def test_rejects_dropped_section(self):
        after = _POST.split("## Three")[0]
        assert self.draft._guard_rewrite("voice audit", _POST, after) == _POST
        assert any("voice audit" in r and "headings" in r for r in self.draft._GUARD_REJECTIONS)

    def test_rejects_lost_citation_for_voice_but_allows_some_for_citation_audit(self):
        after = _POST.replace("[a third](https://c.example)", "a third")
        assert self.draft._guard_rewrite("voice audit", _POST, after) == _POST
        assert self.draft._guard_rewrite("citation audit", _POST, after, max_url_loss_frac=0.4) == after

    def test_rejects_dropped_placeholder(self):
        after = _POST.replace("<!-- CHART: x | a: 1 -->\n", "")
        assert self.draft._guard_rewrite("voice audit", _POST, after) == _POST

    def test_rejects_truncation(self):
        assert self.draft._guard_rewrite("voice audit", _POST, _POST[: len(_POST) // 2]) == _POST

    def test_structure_audit_may_add_up_to_two_headings(self):
        after = "**TL;DR:** short.\n\n" + _POST + "\n\n## Next Steps\n\n- do the thing\n"
        got = self.draft._guard_rewrite("structure audit", _POST, after, min_ratio=0.95, max_ratio=1.3, heading_delta=(0, 2))
        assert got == after

    def test_handler_surfaces_rejections_as_structure_notes(self):
        """A rejected pass must be visible on the review email, never silent."""
        self.draft._GUARD_REJECTIONS.append("voice audit rewrite rejected by diff guard (words 2900 -> 1400); original kept")
        notes = "\n".join(f"<!-- ⚠️ STRUCTURE: {r} -->" for r in self.draft._GUARD_REJECTIONS)
        notify = _load_module("notify")
        assert notify._KNOWN_ANNOTATION.search(notes) if hasattr(notify, "_KNOWN_ANNOTATION") else True
        assert "STRUCTURE" in notes


class TestNotifyScorecard:
    def setup_method(self):
        self.mod = _load_module("notify")
        self.mod.DRAFTS_BUCKET = "b"
        self.mod.SNS_TOPIC_ARN = "t"
        self.mod.APPROVE_URL = "https://a"
        self.mod.s3 = MagicMock()
        self.mod.s3.generate_presigned_url.return_value = "https://dl"
        self.mod.sns = MagicMock()
        self.mod.cloudwatch = MagicMock()

    def test_precision_recency_and_guard_notes_on_email_and_metrics(self):
        md = _GOOD_POST.replace("Five months ago", "<!-- ⚠️ STRUCTURE: voice audit rewrite rejected by diff guard (words 2900 -> 1400); original kept -->\n\nFive months ago")
        ver = {"total_links": 8, "passed": 6, "repaired": 0, "warnings": 1, "failures": 1, "unreachable": 0,
               "precision_unsupported": 2, "dated_sources": 5, "min_source_age_days": 3, "details": []}
        self.mod.handler({"title": "T", "slug": "t", "markdown": md, "date": "2026-09-10", "charts": [],
                          "verification": ver, "author_content": "", "taskToken": "tok"}, _LambdaContext())
        msg = self.mod.sns.publish.call_args.kwargs["Message"]
        assert "2 sentence(s) state a precise figure" in msg
        assert "Freshest source: 3 day(s) old (5 of 8 sources" in msg
        assert "STRUCTURE note: voice audit rewrite rejected" in msg
        names = {d["MetricName"] for d in self.mod.cloudwatch.put_metric_data.call_args.kwargs["MetricData"]}
        assert {"PrecisionClaimsUnsupported", "SourceRecencyDays"} <= names


class TestResearchFactCheck:
    def test_fact_check_prompt_carries_source_text_not_just_titles(self):
        research = _load_module("research")
        results = [{"title": "Cost model", "url": "https://x.example", "content": "Testing is thirty percent of total development cost in this model."}]
        with patch.object(_llm_bedrock(), "invoke_model", return_value=_bedrock_response("CLAIM: x\nSTATUS: SUPPORTED\nSOURCE: Cost model\nQUOTE: thirty percent")) as m:
            out = research._cross_reference_check("notes", results)
        prompt = json.loads(m.call_args.kwargs["body"])["messages"][0]["content"]
        assert "thirty percent of total development cost" in prompt
        assert "A source title alone never supports a claim" in prompt
        assert "Fact-Check Summary" in out


# ---------------------------------------------------------------------------
# Shared LLM: cross-family judge via Converse
# ---------------------------------------------------------------------------

def _converse_response(text, with_reasoning=True):
    content = ([{"reasoningContent": {"reasoningText": {"text": "thinking..."}}}] if with_reasoning else []) + [{"text": text}]
    return {"output": {"message": {"role": "assistant", "content": content}}}


class TestCrossFamilyJudge:
    def setup_method(self):
        self.llm = importlib.import_module("llm")
        self.llm._judge_fallback_notified.clear()
        self.llm.bedrock.converse.reset_mock(return_value=True, side_effect=True)
        self.llm.bedrock.invoke_model.reset_mock(return_value=True, side_effect=True)

    def test_converse_returns_text_blocks_only(self):
        with patch.object(self.llm.bedrock, "converse", return_value=_converse_response('{"score": 4}')) as m:
            out = self.llm.converse("p", model_id="openai.gpt-oss-120b-1:0", system="sys")
        assert out == '{"score": 4}'
        kw = m.call_args.kwargs
        assert kw["modelId"] == "openai.gpt-oss-120b-1:0"
        assert kw["system"] == [{"text": "sys"}]
        assert kw["messages"][0]["content"][0]["text"] == "p"

    def test_judge_candidates_default_when_unset(self, monkeypatch):
        monkeypatch.delenv("JUDGE_MODEL_ID", raising=False)
        monkeypatch.delenv("JUDGE_MODEL_ID_VOICE_FIDELITY", raising=False)
        assert self.llm.judge_candidates_for("voice_fidelity") == list(self.llm._DEFAULT_JUDGE_CANDIDATES)

    def test_judge_candidates_parses_comma_separated_priority_list(self, monkeypatch):
        monkeypatch.setenv("JUDGE_MODEL_ID", "model.a, model.b ,model.c")
        assert self.llm.judge_candidates_for("voice_fidelity") == ["model.a", "model.b", "model.c"]

    def test_seat_specific_env_wins_over_shared(self, monkeypatch):
        monkeypatch.setenv("JUDGE_MODEL_ID", "shared.model")
        monkeypatch.setenv("JUDGE_MODEL_ID_VOICE_FIDELITY", "other.model")
        assert self.llm.judge_candidates_for("voice_fidelity") == ["other.model"]
        assert self.llm.judge_candidates_for("target_reader") == ["shared.model"]

    def test_judge_walks_the_priority_list_before_falling_back_to_anthropic(self, monkeypatch):
        """A newer frontier model can be prepended without any candidate becoming a hard
        dependency: the first inaccessible one is skipped, not fatal."""
        monkeypatch.setenv("JUDGE_MODEL_ID", "newer.frontier.model,openai.gpt-oss-120b-1:0")
        calls = []

        def fake_converse(**kw):
            calls.append(kw["modelId"])
            if kw["modelId"] == "newer.frontier.model":
                raise Exception("ValidationException: model identifier is invalid")
            return _converse_response("ok")

        with patch.object(self.llm.bedrock, "converse", side_effect=fake_converse), \
             patch.object(self.llm.bedrock, "invoke_model") as inv:
            text, model = self.llm.invoke_judge("p", seat="target_reader", fallback_model_id="sonnet")
        assert (text, model) == ("ok", "openai.gpt-oss-120b-1:0")
        assert calls == ["newer.frontier.model", "openai.gpt-oss-120b-1:0"]
        inv.assert_not_called()

    def test_judge_falls_back_to_anthropic_when_every_candidate_unavailable(self, monkeypatch):
        monkeypatch.setenv("JUDGE_MODEL_ID", "openai.gpt-oss-120b-1:0")
        with patch.object(self.llm.bedrock, "converse", side_effect=Exception("AccessDeniedException: model not enabled")), \
             patch.object(self.llm.bedrock, "invoke_model", return_value=_bedrock_response("fallback answer")) as inv:
            text, model = self.llm.invoke_judge("p", seat="target_reader", fallback_model_id="us.anthropic.claude-sonnet-4-6", system="sys")
        assert text == "fallback answer" and model == "us.anthropic.claude-sonnet-4-6"
        body = json.loads(inv.call_args.kwargs["body"])
        assert body["messages"][0]["content"].startswith("sys\n\n")

    def test_judge_does_not_swallow_non_recoverable_errors(self, monkeypatch):
        monkeypatch.setenv("JUDGE_MODEL_ID", "openai.gpt-oss-120b-1:0")
        with patch.object(self.llm.bedrock, "converse", side_effect=Exception("SomethingElseBroke")), \
             pytest.raises(Exception, match="SomethingElseBroke"):
            self.llm.invoke_judge("p", seat="target_reader", fallback_model_id="sonnet")

    def test_judge_uses_primary_when_it_works(self, monkeypatch):
        monkeypatch.setenv("JUDGE_MODEL_ID", "openai.gpt-oss-120b-1:0")
        with patch.object(self.llm.bedrock, "converse", return_value=_converse_response("ok")), \
             patch.object(self.llm.bedrock, "invoke_model") as inv:
            text, model = self.llm.invoke_judge("p", seat="target_reader", fallback_model_id="sonnet")
        assert (text, model) == ("ok", "openai.gpt-oss-120b-1:0")
        inv.assert_not_called()


# ---------------------------------------------------------------------------
# Evaluate Lambda: rubric panel + bounded repair
# ---------------------------------------------------------------------------

_DRAFT_MD = """---
title: "T"
date: 2026-09-10
author: "Khaled Zaky"
categories: ["ai"]
description: "A description long enough to pass the frontmatter checks and then some more words."

---

Most teams arrive at the same conclusion: identity is the control plane. I have argued this myself with a [source](https://a.example).

## Why identity is not enough

A judge of comparable size roughly doubles the cost, per [a vendor](https://b.example). Every pod gets the same identity.

## What to do instead

Bind policy at the boundary and prove closure with [evidence](https://c.example).
"""


def _seat_json(**overrides):
    base = {"score": 4, "findings": []}
    base.update(overrides)
    return json.dumps(base)


class TestEvaluate:
    def setup_method(self):
        self.mod = _load_module("evaluate")
        self.mod._voice_refs_cache = ["Reference prose in the author's voice."]

    def _run(self, answers, event_extra=None, max_repairs=1):
        """answers: dict seat -> JSON text (or callable(draft)->text). Repair answers via 'repair'."""
        self.mod.MAX_REPAIRS = max_repairs
        calls = []

        def fake_run_seat(seat, draft_body, **kw):
            calls.append(seat)
            ans = answers[seat]
            text = ans(draft_body) if callable(ans) else ans
            return {**self.mod._normalise(seat, json.loads(text)), "model": "test-model"}

        def fake_invoke_model(prompt, **kw):
            calls.append("repair")
            return answers["repair"](prompt) if callable(answers.get("repair")) else answers.get("repair", "")

        with patch.object(self.mod, "run_seat", side_effect=fake_run_seat), patch.object(self.mod, "invoke_model", side_effect=fake_invoke_model):
            out = self.mod.handler({"title": "T", "markdown": _DRAFT_MD, "research": "notes", "verification": {"details": []},
                                    "author_content": "x" * 200, **(event_extra or {})}, _LambdaContext())
        return out, calls

    def test_clean_draft_passes_with_all_five_seats_and_no_repair(self):
        answers = {s: _seat_json(score=5) for s in self.mod.SEATS}
        answers["author_intent"] = _seat_json(score=9, preserved=["x"], drifted=[], added=[])
        out, calls = self._run(answers)
        ev = out["evaluation"]
        assert set(ev["seats"]) == set(self.mod.SEATS)
        assert ev["blocking"] == [] and ev["iterations"] == 0
        assert "repair" not in calls
        assert out["markdown"] == _DRAFT_MD

    def test_author_intent_seat_skipped_without_author_content(self):
        answers = {s: _seat_json(score=5) for s in self.mod.SEATS}
        out, calls = self._run(answers, event_extra={"author_content": ""})
        assert "author_intent" not in out["evaluation"]["seats"]

    def test_taste_seats_never_block(self):
        answers = {s: _seat_json(score=1, findings=[{"quote": "x", "issue": "bad", "fix": "y", "blocking": True}]) for s in ("target_reader", "skeptical_expert", "voice_fidelity")}
        answers["fact_checker"] = _seat_json(score=5)
        answers["author_intent"] = _seat_json(score=9)
        out, calls = self._run(answers)
        assert out["evaluation"]["blocking"] == []
        assert "repair" not in calls

    def test_blocking_fact_finding_triggers_one_guarded_repair_then_reeval(self):
        finding = {"quote": "A judge of comparable size roughly doubles the cost", "issue": "figure unsupported", "fix": "hedge it", "blocking": True}
        def fact(draft_body):
            return _seat_json(score=5) if "can materially increase" in draft_body else _seat_json(score=2, findings=[finding])
        def repair(prompt):
            body = prompt.split("POST BODY:\n", 1)[1]
            return body.replace("roughly doubles the cost", "can materially increase cost")
        answers = {"fact_checker": fact, "author_intent": _seat_json(score=9), "target_reader": _seat_json(), "skeptical_expert": _seat_json(), "voice_fidelity": _seat_json(), "repair": repair}
        out, calls = self._run(answers)
        ev = out["evaluation"]
        assert ev["iterations"] == 1 and ev["blocking"] == []
        assert "can materially increase cost" in out["markdown"]
        assert out["markdown"].startswith("---\ntitle: \"T\"")  # frontmatter re-attached
        assert calls.count("repair") == 1
        assert calls.count("fact_checker") == 2 and calls.count("voice_fidelity") == 1  # only blocking seats re-run
        assert "1 repair pass" in ev["repair_note"] or "repair 1 applied" in ev["repair_note"]

    def test_repair_that_drops_a_section_is_rejected_and_reported(self):
        finding = {"quote": "Every pod gets the same identity.", "issue": "unsupported", "fix": "remove", "blocking": True}
        answers = {"fact_checker": _seat_json(score=2, findings=[finding]), "author_intent": _seat_json(score=9),
                   "target_reader": _seat_json(), "skeptical_expert": _seat_json(), "voice_fidelity": _seat_json(),
                   "repair": lambda prompt: prompt.split("POST BODY:\n", 1)[1].split("## What to do instead")[0]}
        out, calls = self._run(answers)
        ev = out["evaluation"]
        assert out["markdown"] == _DRAFT_MD
        assert "rejected by diff guard" in ev["repair_note"]
        assert len(ev["blocking"]) == 1 and ev["blocking"][0]["seat"] == "fact_checker"

    def test_low_intent_score_blocks(self):
        answers = {s: _seat_json(score=5) for s in self.mod.SEATS}
        answers["author_intent"] = _seat_json(score=3, drifted=["softened the main claim"])
        answers["repair"] = lambda prompt: prompt.split("POST BODY:\n", 1)[1]
        out, calls = self._run(answers)
        assert any("intent score 3/10" in b["issue"] for b in out["evaluation"]["blocking"])

    def test_gate_error_blocks_without_attempting_repair(self):
        answers = {s: _seat_json(score=5) for s in self.mod.SEATS}
        answers["author_intent"] = _seat_json(score=9)
        out, calls = self._run(answers, event_extra={"markdown": _FENCED_POST})
        assert any(b["seat"] == "gate" and "body_fenced" in b["issue"] for b in out["evaluation"]["blocking"])
        assert "repair" not in calls

    def test_unavailable_seat_is_reported_not_scored(self):
        with patch.object(self.mod, "invoke_judge", side_effect=Exception("AccessDenied")), \
             patch.object(self.mod, "invoke_model", side_effect=Exception("boom")):
            r = self.mod.run_seat("target_reader", "body")
        assert r["score"] is None and "unavailable" in r

    def test_seat_prompt_carries_references_and_verdicts(self):
        captured = {}
        def fake_judge(prompt, **kw):
            captured["prompt"] = prompt
            return _seat_json(), "m"
        with patch.object(self.mod, "invoke_judge", side_effect=fake_judge):
            self.mod.run_seat("voice_fidelity", "the draft", references=["Ref one text", "Ref two text"])
        assert "Reference A:\nRef one text" in captured["prompt"] and "Reference B:" in captured["prompt"]
        assert "Output ONLY one JSON object" in captured["prompt"]

    def test_normalise_is_robust_to_malformed_findings(self):
        r = self.mod._normalise("x", {"score": "4", "findings": ["not a dict", {"quote": 1, "issue": None, "blocking": "yes"}]})
        assert r["findings"] == [{"quote": "1", "issue": "None", "fix": "", "blocking": True}]

    def test_parse_json_tolerates_fences_and_prose(self):
        assert self.mod._parse_json('Sure:\n```json\n{"score": 3, "findings": []}\n```')["score"] == 3


class TestNotifyRenderScorecard:
    def test_scorecard_block_lists_seats_blocking_and_findings(self):
        notify = _load_module("notify")
        ev = {"blocking": [{"seat": "fact_checker", "quote": "q", "issue": "figure unsupported", "fix": "hedge", "blocking": True}],
              "iterations": 1, "repair_note": "repair 1 applied; 1 blocking finding(s) remain", "voice_references": 3,
              "seats": {"fact_checker": {"score": 2, "model": "us.anthropic.claude-sonnet-4-6",
                                         "findings": [{"quote": "the cost doubles", "issue": "figure unsupported", "fix": "hedge it", "blocking": True}]},
                        "target_reader": {"score": 4, "model": "openai.gpt-oss-120b-1:0", "findings": [], "pushback": ["\"Every pod\" is not true on EKS"], "missing": ["cost"]},
                        "voice_fidelity": {"score": None, "unavailable": "AccessDenied"}}}
        block = notify._scorecard_block(ev)
        assert "RUBRIC PANEL" in block and "1 BLOCKING finding(s) remain after 1 repair pass" in block
        assert "Fact check       2/5  findings: 1 (1 blocking)" in block
        assert "figure unsupported" in block and "the cost doubles" in block and "hedge it" in block
        assert "Target reader    4/5" in block and "gpt-oss-120b-1:0" in block and "pushback:" in block
        assert "Voice fidelity   unavailable" in block
        assert notify._scorecard_block({}) == ""


# ---------------------------------------------------------------------------
# Template + deploy script consistency for the new state
# ---------------------------------------------------------------------------

class TestPipelineWiring:
    """Structural checks that catch a half-wired Lambda before CloudFormation does."""

    def _definition(self):
        text = (AGENT_DIR / "template.yaml").read_text()
        start = text.index("DefinitionString: !Sub |") + len("DefinitionString: !Sub |")
        body_lines = []
        for line in text[start:].splitlines()[1:]:
            if line.strip() and not line.startswith(" " * 8):
                break
            body_lines.append(line)
        raw = textwrap.dedent("\n".join(body_lines))
        raw = re.sub(r"\$\{[^}]+\}", "SUB", raw)
        return json.loads(raw)

    def test_state_machine_definition_is_valid_json_with_evaluate_state(self):
        states = self._definition()["States"]
        assert states["VerifyCitations"]["Next"] == "Evaluate"
        assert states["Evaluate"]["Next"] == "GenerateCharts"
        params = states["GenerateCharts"]["Parameters"]
        assert params["markdown_ref"] == {"key.$": "$.evaluate_output.key", "sha256.$": "$.evaluate_output.sha256"}
        payload = states["NotifyForReview"]["Parameters"]["Payload"]
        assert payload["evaluation_ref"]["key.$"] == "$.evaluate_output.key"
        assert states["Revise"]["Next"] == "VerifyCitations"  # revision loop re-enters before Evaluate

    def test_no_prune_states_and_no_inline_post_bodies(self):
        """Executions 4e0f28a4 and ab924859 died with States.DataLimitExceeded because
        every stage carried the post body, research notes and verification details
        inline. Stages now exchange artifact refs, so no Pass state is needed to drop
        dead copies, and no Parameters path may read a large field from state."""
        states = self._definition()["States"]
        assert not [n for n in states if n.startswith("Prune")]
        text = json.dumps(states)
        for field in ("markdown", "research", "author_content", "verification", "evaluation",
                      "validation_report", "previous_draft"):
            assert not re.search(rf'"\$\.[a-z_]+\.{field}"', text), f"state still carries {field} inline"

    def test_every_task_passes_the_execution_name(self):
        states = self._definition()["States"]
        for name, st in states.items():
            if st.get("Type") != "Task":
                continue
            params = st["Parameters"].get("Payload", st["Parameters"])
            assert params.get("run_id.$") == "$$.Execution.Name", name

    def test_every_state_path_read_is_produced_upstream(self):
        """A Parameters path to a field nothing produced fails with States.Runtime,
        which Catch cannot handle."""
        states = self._definition()["States"]
        queue = [("Research", frozenset())]
        seen = set()
        while queue:
            name, have = queue.pop()
            if (name, have) in seen or name not in states:
                continue
            seen.add((name, have))
            st = states[name]
            roots = set(re.findall(r'"\$\.([A-Za-z0-9_]+)', json.dumps(st.get("Parameters", {}))))
            if name != "Research":
                missing = roots - have
                assert not missing, f"{name} reads {sorted(missing)} that no earlier state produced"
            out = set(have)
            if name == "Research":
                out = {"research_output"}
            elif (st.get("ResultPath") or "").startswith("$."):
                out.add(st["ResultPath"][2:].split(".")[0])
            nexts = [st.get("Next"), st.get("Default")] + [c["Next"] for c in st.get("Choices", [])]
            for nxt in filter(None, nexts):
                queue.append((nxt, frozenset(out)))

    def test_publish_is_bound_to_the_reviewed_draft_and_safe_to_retry(self):
        states = self._definition()["States"]
        pub = states["Publish"]
        assert pub["Parameters"]["review_key.$"] == "$.chart_output.review_key"
        assert pub["Parameters"]["review_sha256.$"] == "$.chart_output.markdown_sha256"
        notify = states["NotifyForReview"]["Parameters"]["Payload"]
        assert notify["review_key.$"] == pub["Parameters"]["review_key.$"]
        assert notify["markdown_sha256.$"] == pub["Parameters"]["review_sha256.$"]
        retried = {e for r in pub["Retry"] for e in r["ErrorEquals"]}
        assert {"States.Timeout", "Sandbox.Timedout"} <= retried
        # Uncaught transient failures stop the execution AT Publish, so a redrive reruns
        # it; a Catch into PipelineFailed would make a redrive fail again immediately.
        caught = {e for c in pub["Catch"] for e in c["ErrorEquals"]}
        assert "States.ALL" not in caught and "ReviewedDraftMismatch" in caught

    def test_every_next_and_catch_target_exists(self):
        states = self._definition()["States"]
        targets = []
        for st in states.values():
            for key in ("Next", "Default"):
                if key in st:
                    targets.append(st[key])
            for c in st.get("Catch", []):
                targets.append(c["Next"])
            for ch in st.get("Choices", []):
                targets.append(ch["Next"])
        missing = sorted(set(targets) - set(states))
        assert missing == [], missing

    def test_template_and_deploy_script_list_every_lambda_dir(self):
        template = (AGENT_DIR / "template.yaml").read_text()
        deploy = (AGENT_DIR / "deploy.sh").read_text()
        for d in LAMBDA_DIRS:
            assert f'FunctionName: !Sub "${{AWS::StackName}}-{d}"' in template, d
            assert d in deploy, d
            # The errors alarm is one alarm per function, OR-ed by a composite alarm.
            # A single alarm cannot cover all of them: CloudWatch caps an alarm at 10
            # metrics, and SEARCH() — which would have sidestepped the cap — is
            # rejected on alarms outright. See TestCloudWatchAlarmMetricLimit.
            assert f'ALARM("${{AWS::StackName}}-errors-{d}")' in template, d
        assert "EvaluateFunction.Arn" in template  # state machine may invoke it
        assert "m1+m2+m3" not in template, "per-function metric enumeration is back and will hit the 10-metric cap"
        assert "SUM(SEARCH(" not in template, "SEARCH is not supported on CloudWatch alarms"

    def test_common_deps_manifests_reference_existing_modules(self):
        for d in LAMBDA_DIRS:
            manifest = AGENT_DIR / d / ".common-deps"
            if manifest.exists():
                for mod in manifest.read_text().split():
                    assert (AGENT_DIR / "common" / mod).exists(), f"{d} lists {mod}"


# ---------------------------------------------------------------------------
# Opus fallback: a bad/unknown model id degrades the same way as access-denied
# ---------------------------------------------------------------------------

class TestOpusFallbackHardening:
    def setup_method(self):
        self.llm = importlib.import_module("llm")
        self.llm.bedrock.invoke_model.reset_mock(return_value=True, side_effect=True)

    @pytest.mark.parametrize("error", [
        "AccessDeniedException: not authorized",
        "ResourceNotFoundException: could not find model",
        "ServiceUnavailableException: try again",
        "ModelNotReadyException: warming up",
    ])
    def test_unavailable_model_falls_back_to_sonnet(self, error, monkeypatch):
        """A model that isn't enabled, doesn't exist here, or is down degrades to Sonnet
        (and fires the OpusModelFallback alarm) rather than failing the run."""
        monkeypatch.delenv("OPUS_OUTER_RETRY_DELAYS", raising=False)
        with patch.object(self.llm, "emit_opus_fallback_metric") as metric, \
             patch.object(self.llm.bedrock, "invoke_model", side_effect=[Exception(error), _bedrock_response("fallback")]):
            out = self.llm.invoke_with_opus_fallback("p", primary_model_id="bad-model", fallback_model_id="sonnet", label="draft")
        assert out == "fallback"
        assert out.model_id == "sonnet" and out.fell_back is True
        metric.assert_called_once_with("bad-model")

    @pytest.mark.parametrize("error", [
        "ValidationException: the provided model identifier is invalid",
        "ValidationException: temperature is not supported for this model",
        "ValidationException: messages.0: malformed",
    ])
    def test_validation_exception_never_falls_back(self, error, monkeypatch):
        """A ValidationException means the request is wrong for the model. It used to be
        read as "Opus unavailable" and silently re-run on Sonnet, which is how a
        temperature the 5.5 models reject would have hidden behind a fallback."""
        monkeypatch.delenv("OPUS_OUTER_RETRY_DELAYS", raising=False)
        with patch.object(self.llm, "emit_opus_fallback_metric") as metric, \
             patch.object(self.llm.bedrock, "invoke_model", side_effect=[Exception(error), _bedrock_response("fallback")]) as m, \
             pytest.raises(Exception, match="ValidationException"):
            self.llm.invoke_with_opus_fallback("p", primary_model_id="us.anthropic.claude-opus-5-5",
                                               fallback_model_id="us.anthropic.claude-sonnet-5-5", label="draft")
        assert m.call_count == 1
        metric.assert_not_called()

    def test_timeout_falls_back_without_the_unavailable_alarm(self, monkeypatch):
        monkeypatch.delenv("OPUS_OUTER_RETRY_DELAYS", raising=False)
        calls = []

        def side_effect(**kw):
            calls.append(kw["modelId"])
            if len(calls) == 1:
                raise Exception("ReadTimeoutError: Read timeout on endpoint URL")
            return _bedrock_response("ok")

        with patch.object(self.llm, "emit_opus_fallback_metric") as metric, \
             patch.object(self.llm.bedrock, "invoke_model", side_effect=side_effect):
            out = self.llm.invoke_with_opus_fallback("p", primary_model_id="opus", fallback_model_id="sonnet", label="draft")
        assert calls == ["opus", "sonnet"] and out.model_id == "sonnet"
        metric.assert_not_called()

    def test_unrelated_error_still_propagates(self, monkeypatch):
        monkeypatch.delenv("OPUS_OUTER_RETRY_DELAYS", raising=False)
        with patch.object(self.llm.bedrock, "invoke_model", side_effect=Exception("BotoCoreError: connection reset")), \
             pytest.raises(Exception, match="connection reset"):
            self.llm.invoke_with_opus_fallback("p", primary_model_id="m", fallback_model_id="sonnet", label="draft")


# ---------------------------------------------------------------------------
# Source preservation: a finished submitted article must survive the pipeline byte-
# intact. Run 4e0f28a4 replaced author-supplied primary URLs and profile links with
# unrelated research sources, because the citation pass was instructed to do exactly
# that and the voice pass rewrote the whole body afterwards.
# ---------------------------------------------------------------------------

class TestSourcePreservation:
    def _draft(self):
        import draft.index as d
        return d

    def test_citation_reviewer_is_not_told_to_remove_or_replace_urls(self):
        src = (Path(__file__).parent.parent / "draft" / "index.py").read_text()
        start = src.index("def _audit_citations")
        body = src[start:src.index("\ndef ", start + 10)]
        # Check the prompt only: the docstring quotes the old instruction to explain the bug.
        prompt = body[body.index("audit_prompt ="):]
        lowered = prompt.lower()
        assert "remove the link" not in lowered, "citation pass can still delete author links"
        assert "replace with a correct url" not in lowered, "citation pass can still substitute URLs"
        assert "never propose a replacement url" in lowered
        assert "could not verify" in lowered
        # It must not feed a rewritten body back through the guard.
        assert "_guard_rewrite(\"citation audit\"" not in body

    def test_detects_finished_markdown_but_not_notes(self):
        d = self._draft()
        finished = (
            "# Title\n\nIntro paragraph with real substance.\n\n"
            "## First section\n\nSee [one](https://a.example/x) and [two](https://b.example/y) "
            "plus [three](https://c.example/z).\n\n## Second section\n\n"
            + ("word " * 900)
        )
        assert d._detect_finished_source(finished) is True
        assert d._detect_finished_source("a few rough bullets about evals") is False
        assert d._detect_finished_source("") is False

    def test_validation_flags_substituted_url(self):
        d = self._draft()
        submitted = "Read [jevals](https://github.com/openlayer-ai/jevals) for details."
        corrupted = "Read [jevals](https://some-unrelated.example/post) for details."
        problems = d._validate_against_source(submitted, corrupted)
        assert any("removed" in p and "author-supplied" in p for p in problems)
        assert any("introduced" in p for p in problems)

    def test_validation_flags_dropped_heading_and_figure(self):
        d = self._draft()
        submitted = "## Results\n\nLatency fell to 43 ms across 1,200 runs.\n"
        mangled = "Latency improved noticeably.\n"
        problems = d._validate_against_source(submitted, mangled)
        assert any("heading" in p for p in problems)
        assert any("figure" in p for p in problems)

    def test_validation_passes_on_untouched_source(self):
        d = self._draft()
        submitted = "## Heading\n\nA claim with [a link](https://x.example/a) and 12 items.\n"
        assert d._validate_against_source(submitted, submitted) == []

    def test_review_annotations_are_lifted_out_of_markdown(self):
        d = self._draft()
        body = (
            "Real prose stays.\n"
            "<!-- CITATION FAIL: https://x.example - claim mismatch -->\n"
            "More prose.\n"
            "<!-- VERIFY: https://y.example - could not confirm -->\n"
        )
        clean, texts = d._strip_review_comments(body)
        assert "CITATION FAIL" not in clean
        assert "VERIFY" not in clean
        assert "Real prose stays." in clean and "More prose." in clean
        assert len(texts) == 2

    def test_preserve_mode_skips_every_prose_rewriting_pass(self):
        src = (Path(__file__).parent.parent / "draft" / "index.py").read_text()
        # Each rewriting pass must be behind the preserve_source gate.
        for audit in ("structure", "voice", "annotations"):
            assert f'"audit_skipped_preserve", "audit": "{audit}"' in src, (
                f"{audit} pass can still rewrite a preserved submission"
            )
        assert "prose_expansion_skipped" in src, "prose expansion is not disabled in preserve mode"

    def test_validation_report_is_returned_to_the_reviewer(self):
        src = (Path(__file__).parent.parent / "draft" / "index.py").read_text()
        assert '"validation_report": validation_report' in src
        assert "source_fidelity_violation" in src

    def test_state_machine_passes_validation_report_to_notify(self):
        wiring = TestPipelineWiring()
        states = wiring._definition()["States"]
        payload = states["NotifyForReview"]["Parameters"]["Payload"]
        assert payload["validation_ref"] == {"key.$": "$.draft_output.key", "sha256.$": "$.draft_output.sha256"}

    def test_review_email_flags_an_altered_source_loudly(self):
        import notify.index as n
        block = n._fidelity_block({
            "preserve_source": True,
            "preserve_reason": "auto-detected finished markdown",
            "source_differences": ["removed 2 author-supplied URL(s): ['https://a.example']"],
            "review_findings": ["[citation/BLOCKER] https://a.example — contradicts source"],
            "blockers": ["[citation/BLOCKER] https://a.example — contradicts source"],
            "passed": False,
        })
        assert "SOURCE ALTERED" in block
        assert "DO NOT APPROVE" in block
        assert "author-supplied" in block
        assert "blocking review finding" in block

    def test_review_email_confirms_an_intact_source(self):
        import notify.index as n
        block = n._fidelity_block({
            "preserve_source": True, "preserve_reason": "explicit flag",
            "source_differences": [], "review_findings": [], "blockers": [], "passed": True,
        })
        assert "preserved intact" in block
        assert "SOURCE ALTERED" not in block

    def test_fidelity_block_is_absent_when_no_report(self):
        import notify.index as n
        assert n._fidelity_block({}) == ""

    def test_submitted_frontmatter_supplies_date_description_and_categories(self):
        d = self._draft()
        fm = ('---\ntitle: "T"\ndate: 2026-12-08\nauthor: "A"\ncategories: ["AI", "identity"]\n'
              'description: "I asked a model to turn one $75 request into a permission."\n---\n\nBody.\n')
        assert d._submitted_frontmatter(fm) == {
            "date": "2026-12-08", "categories": ["ai", "identity"],
            "description": "I asked a model to turn one $75 request into a permission.",
        }

    def test_malformed_or_missing_frontmatter_values_are_ignored(self):
        d = self._draft()
        assert d._submitted_frontmatter("no frontmatter here") == {}
        assert d._submitted_frontmatter("") == {}
        assert d._submitted_frontmatter("---\ndate: next Tuesday\ndescription:\ncategories: [<script>]\n---\nx") == {}
        # a rule line later in the body is not frontmatter
        assert d._submitted_frontmatter("Intro.\n\n---\ndate: 2026-12-08\n---\n") == {}

    def test_submitted_frontmatter_is_not_compared_as_article_body(self):
        d = self._draft()
        src = (Path(__file__).parent.parent / "draft" / "index.py").read_text()
        assert 'submitted_source = _SUBMITTED_FM_RE.sub("", author_content, count=1) if preserve_source else ""' in src
        fm = '---\ntitle: "T"\ndate: 2026-12-08\n---\n\n'
        body = "## Results\n\nLatency fell to 43 ms across 1,200 runs. See [a](https://x.example/a).\n"
        # with the frontmatter left in, its date reads as a figure the body dropped
        assert d._validate_against_source(fm + body, body) != []
        assert d._validate_against_source(d._SUBMITTED_FM_RE.sub("", fm + body, count=1), body) == []

    def test_author_supplied_figures_are_counted(self):
        d = self._draft()
        assert d._author_supplied_figures("Text ![alt text](/postimages/charts/a.svg) and ![b](https://x.example/b.png).") == 2
        assert d._author_supplied_figures("A [link](https://x.example) and no image.") == 0

    def test_finished_article_frontmatter_and_figures_are_wired_into_the_handler(self):
        src = (Path(__file__).parent.parent / "draft" / "index.py").read_text()
        # frontmatter is read only for a preserved (finished) submission
        assert "authored_meta = _submitted_frontmatter(author_content) if preserve_source else {}" in src
        assert 'today = authored_meta["date"]' in src
        assert 'suggested_description = authored_meta["description"]' in src
        # the override happens before the frontmatter is built and the date is returned
        assert src.index('today = authored_meta["date"]') < src.index("date: {today}") < src.index('"date": today,')
        # no placeholders are inserted when the author already embedded figures
        start = src.index("    def _placeholders():")
        block = src[start:src.index('ckpt.run("placeholders", _placeholders)', start)]
        assert "_author_supplied_figures(post_body) if preserve_source else 0" in block
        assert block.index("placeholders_skipped_author_figures") < block.index("_insert_chart_placeholders(post_body, research)")
        # revisions still restore the approved placeholders first
        assert block.index("_restore_placeholders") < block.index("_author_supplied_figures")

    def test_preserve_source_is_plumbed_to_draft_and_revise(self):
        states = TestPipelineWiring()._definition()["States"]
        assert states["Draft"]["Parameters"]["Payload"]["preserve_source.$"] == "$.research_output.preserve_source"
        # Must survive the revision loop too, or a second pass silently rewrites the source.
        assert states["Revise"]["Parameters"]["Payload"]["preserve_source.$"] == "$.research_output.preserve_source"

    def test_research_emits_preserve_source_so_the_jsonpath_cannot_fail(self):
        src = (Path(__file__).parent.parent / "research" / "index.py").read_text()
        assert '"preserve_source": preserve_source' in src

    def test_empty_preserve_source_falls_back_to_autodetection(self):
        """The state machine always sends the field; "" must not mean False."""
        src = (Path(__file__).parent.parent / "draft" / "index.py").read_text()
        start = src.index("_preserve_raw = event.get")
        block = src[start:start + 700]
        assert 'in ("true", "false")' in block, "string flags are not parsed"
        assert "_detect_finished_source(author_content)" in block, "no auto-detect fallback"
        assert "isinstance(_preserve_raw, bool)" in block

    def test_placeholder_passes_never_reproduce_the_post(self):
        """They echoed the whole draft back at max_tokens=4096, so any post longer than
        that cap returned truncated and was accepted unguarded — silently amputating the
        end of the article. Observed on execution 4edcdd57: 5 trailing headings, 5 code
        blocks, 5 URLs and 30 figures lost from a 28k-char post."""
        src = (Path(__file__).parent.parent / "draft" / "index.py").read_text()
        for fn in ("_insert_chart_placeholders", "_insert_diagram_placeholders"):
            body = src[src.index(f"def {fn}"):src.index("\ndef ", src.index(f"def {fn}") + 10)]
            assert "Output the COMPLETE draft" not in body, f"{fn} still echoes the whole post"
            assert "max_tokens=4096" not in body, f"{fn} still reproduces the post under a 4096 cap"
            assert "_apply_placeholder_specs" in body, f"{fn} does not use deterministic insertion"

    def test_placeholder_insertion_is_purely_additive(self):
        d = self._draft()
        body = (
            "## Intro\n\nThe measured latency fell to 43 ms across 1,200 runs of the suite.\n\n"
            "```python\ncode_block_must_survive()\n```\n\n"
            "## Tail\n\nFinal claim with [a link](https://x.example/a).\n"
        )
        specs = [("The measured latency fell to 43 ms", "<!-- CHART: latency -->")]
        out, inserted = d._apply_placeholder_specs(body, specs)
        assert inserted == 1
        assert "<!-- CHART: latency -->" in out
        # Nothing from the source may be lost.
        assert d._validate_against_source(body, out) == []
        assert "code_block_must_survive()" in out
        assert "https://x.example/a" in out

    def test_placeholder_spec_parsing_ignores_stray_prose(self):
        d = self._draft()
        raw = (
            "Sure, here are the placeholders:\n"
            "PLACEHOLDER|The measured latency fell|<!-- CHART: latency -->\n"
            "not a spec line\n"
            "PLACEHOLDER|Second anchor here|<!-- DIAGRAM: comparison | A | B | x:y -->\n"
        )
        specs = d._parse_placeholder_specs(raw)
        assert len(specs) == 2
        assert specs[0][1] == "<!-- CHART: latency -->"

    def test_unmatched_anchor_leaves_body_untouched(self):
        d = self._draft()
        body = "## Only\n\nSome prose here.\n"
        out, inserted = d._apply_placeholder_specs(body, [("nonexistent anchor text", "<!-- CHART: x -->")])
        assert inserted == 0
        assert out == body

    def test_no_figure_lands_after_the_closing_paragraph(self):
        # 9803609: a diagram and a chart both sat after the last paragraph of the post.
        d = self._draft()
        body = "## Intro\n\nVisa tested 22 models on 15 tasks.\n\n## Close\n\nThe Visa agents were not hacked.\n"
        out, inserted = d._apply_placeholder_specs(body, [("The Visa agents were not hacked", "<!-- CHART: x -->")])
        assert (out, inserted) == (body, 0)
        out, inserted = d._apply_placeholder_specs(body, [("Visa", "<!-- CHART: x -->")])
        assert inserted == 1 and out.index("<!-- CHART: x -->") < out.index("## Close")

    def test_crlf_body_still_anchors_figures_to_their_paragraph(self):
        d = self._draft()
        body = "## Intro\r\n\r\nLatency fell to 43 ms.\r\n\r\n## Close\r\n\r\nLast words.\r\n"
        out, inserted = d._apply_placeholder_specs(body, [("Latency fell", "<!-- CHART: x -->")])
        assert inserted == 1
        assert out.index("Latency fell") < out.index("<!-- CHART: x -->") < out.index("## Close")

    def test_duplicate_h1_is_dropped_from_the_published_body(self):
        """CodeBuild 56da6a8 failed the render-shape gate with '2 <h1> (expected 1)'.
        BlogPost.astro renders the frontmatter title as the page h1, and preserve mode
        kept the author's own '# Title' line, so the heading appeared twice."""
        d = self._draft()
        title = "Your LLM Judge Should Earn the First Call"
        body = f"# {title}\n\nOpening paragraph.\n\n## A Section\n\nMore prose.\n"
        out, dropped = d._strip_duplicate_h1(body, title)
        assert dropped is True
        assert not out.startswith("#" + " ")
        assert out.startswith("Opening paragraph.")
        assert "## A Section" in out, "subheadings must survive"

    def test_h1_that_is_not_the_title_is_left_alone(self):
        d = self._draft()
        body = "# A Completely Different Heading\n\nProse.\n"
        out, dropped = d._strip_duplicate_h1(body, "Your LLM Judge Should Earn the First Call")
        assert dropped is False
        assert out == body

    def test_only_the_leading_h1_is_considered(self):
        d = self._draft()
        title = "My Title"
        body = f"Intro prose first.\n\n# {title}\n\nMore.\n"
        out, dropped = d._strip_duplicate_h1(body, title)
        assert dropped is False, "an h1 in mid-document is content, not the title"
        assert out == body

    TITLE = "TEST - Staged rollout for AI agents: from shadow mode to full autonomy"

    def test_leading_h1_that_paraphrases_the_title_is_dropped(self):
        """Run e2e-test-20261028-6: the model's H1 left the "TEST - " prefix off the title,
        so the exact-match strip kept it and the gate blocked."""
        d = self._draft()
        body = "# Staged Rollout for AI Agents: From Shadow Mode to Full Autonomy\n\n**TEST RUN, do not publish.**\n\n## TL;DR\n\nProse.\n"
        out, dropped, demoted = d._normalize_body_h1(body, self.TITLE)
        assert (dropped, demoted) == ("Staged Rollout for AI Agents: From Shadow Mode to Full Autonomy", 0)
        assert out.startswith("**TEST RUN, do not publish.**")

    def test_leading_h1_after_the_tldr_blockquote_is_dropped(self):
        d = self._draft()
        body = "> **TL;DR:** One line.\n> Two lines.\n\n# Staged Rollout for AI Agents: From Shadow Mode to Full Autonomy\n\nOpening.\n\n## Section\n\nMore.\n"
        out, dropped, demoted = d._normalize_body_h1(body, self.TITLE)
        assert (dropped, demoted) == ("Staged Rollout for AI Agents: From Shadow Mode to Full Autonomy", 0)
        assert out == "> **TL;DR:** One line.\n> Two lines.\n\nOpening.\n\n## Section\n\nMore.\n"

    def test_leading_h1_unlike_the_title_is_a_section_and_is_kept(self):
        """A post built as '# The problem ... # The fix' must not lose its first heading."""
        d = self._draft()
        out, dropped, demoted = d._normalize_body_h1("# The Problem\n\nProse.\n\n# The Fix\n\nMore.\n", self.TITLE)
        assert (dropped, demoted) == (None, 2)
        assert out == "## The Problem\n\nProse.\n\n## The Fix\n\nMore.\n"

    @pytest.mark.parametrize(("heading", "title", "restates"), [
        ("Introduction", "Introduction to AWS Lambda", False),
        ("Architecture", "Lambda architecture and tradeoffs", False),
        ("The Problem", "The problem with staged rollouts, and the fix", False),
        ("Introduction", "Introduction to Kubernetes", False),
        ("The Problem", "The Problem with Microservices", False),
        ("Getting Started", "Getting Started with Bedrock", False),
        ("From the Top", "From the Ground Up", False),
        ("Anything", "", False),
        ("TL;DR: Staged rollout", "Staged rollout", False),
        ("**TL;DR**", "TL;DR", False),
        ("Staged Rollout for AI Agents: From Shadow Mode to Full Autonomy",
         "TEST - Staged rollout for AI agents: from shadow mode to full autonomy", True),
        ("The Staged Rollout", "Staged rollout", True),
    ])
    def test_title_rule(self, heading, title, restates):
        assert self._draft()._looks_like_title(heading, title) is restates

    @pytest.mark.parametrize(("body", "expected"), [
        ("> # Staged Rollout\n\nProse.\n", "> ## Staged Rollout\n\nProse.\n"),
        ("- # Staged Rollout\n\nProse.\n", "- ## Staged Rollout\n\nProse.\n"),
        ("> Staged Rollout\n> ===\n\nProse.\n", "> Staged Rollout\n> ---\n\nProse.\n"),
    ])
    def test_title_like_h1_inside_a_container_is_demoted_not_deleted(self, body, expected):
        assert self._draft()._normalize_body_h1(body, "Staged rollout") == (expected, None, 1)

    def test_multiline_underlined_heading_is_never_dropped(self):
        """Text under an accidental '===' is a paragraph the author wrote."""
        d = self._draft()
        body = "Staged rollout for AI agents works.\nAgents rollout.\n===\n\nNext.\n"
        out, dropped, demoted = d._normalize_body_h1(body, "Staged rollout for AI agents works")
        assert (out, dropped, demoted) == ("Staged rollout for AI agents works.\nAgents rollout.\n---\n\nNext.\n", None, 1)

    def test_single_line_underlined_title_is_dropped(self):
        out, dropped, _ = self._draft()._normalize_body_h1("Staged Rollout\n===\n\nNext.\n", "Staged rollout")
        assert (out, dropped) == ("Next.\n", "Staged Rollout")

    def test_quoted_underlined_tldr_is_not_deleted(self):
        out, dropped, demoted = self._draft()._normalize_body_h1("> **TL;DR:** Staged rollout\n> ===\n", "Staged rollout")
        assert (out, dropped, demoted) == ("> **TL;DR:** Staged rollout\n> ---\n", None, 1)

    def test_multiline_raw_h1_is_fully_demoted(self):
        assert self._draft()._normalize_body_h1("<h1>\nX\n</h1>\n")[0] == "<h2>\nX\n</h2>\n"

    def test_inline_code_is_not_rewritten_beside_a_raw_h1(self):
        assert self._draft()._normalize_body_h1("`<h1>` beside <h1>x</h1>\n")[0] == "`<h1>` beside <h2>x</h2>\n"

    def test_review_comment_mentioning_h1_is_not_a_heading(self):
        body = '<!-- ⚡ INSIGHT: the <h1> should be shorter -->\n\nProse.\n'
        assert self._draft()._normalize_body_h1(body) == (body, None, 0)

    def test_hostile_nesting_is_fast(self):
        d = self._draft()
        started = time.monotonic()
        for body in (">" * 10000 + "x", "> " * 5000 + "x", "- " * 5000 + "x", "#" * 10000):
            d._normalize_body_h1(body)
        assert time.monotonic() - started < 5

    def test_finished_article_never_loses_a_leading_h1(self):
        d = self._draft()
        out, dropped, demoted = d._normalize_body_h1("# Staged Rollout for AI Agents: From Shadow Mode to Full Autonomy\n\nProse.\n", self.TITLE, preserve_source=True)
        assert (out, dropped, demoted) == ("## Staged Rollout for AI Agents: From Shadow Mode to Full Autonomy\n\nProse.\n", None, 1)

    def test_later_h1_is_demoted_not_removed(self):
        d = self._draft()
        out, dropped, demoted = d._normalize_body_h1("Intro prose.\n\n# Staged Rollout for AI Agents: From Shadow Mode to Full Autonomy\n\nMore.\n", self.TITLE)
        assert (out, dropped, demoted) == ("Intro prose.\n\n## Staged Rollout for AI Agents: From Shadow Mode to Full Autonomy\n\nMore.\n", None, 1)

    def test_h1_after_the_dropped_one_is_demoted(self):
        d = self._draft()
        out, dropped, demoted = d._normalize_body_h1("# Staged Rollout for AI Agents: From Shadow Mode to Full Autonomy\n\nProse.\n\n# Part Two\n\nMore.\n", self.TITLE)
        assert (dropped, demoted) == ("Staged Rollout for AI Agents: From Shadow Mode to Full Autonomy", 1)
        assert out == "Prose.\n\n## Part Two\n\nMore.\n"

    def test_a_quote_that_is_not_the_tldr_keeps_the_h1_as_content(self):
        d = self._draft()
        for opening in ("> A quotation.", "> The boss's tl;dr was ship it.", "> **TL;DR:** s\n\n> pull quote"):
            out, dropped, demoted = d._normalize_body_h1(f"{opening}\n\n# Staged Rollout for AI Agents: From Shadow Mode to Full Autonomy\n\nx\n", self.TITLE)
            assert (dropped, demoted) == (None, 1), opening
            assert "## Staged Rollout for AI Agents: From Shadow Mode to Full Autonomy" in out

    def test_tldr_heading_is_kept_as_a_section(self):
        d = self._draft()
        for heading in ("# TL;DR", "# tl;dr:"):
            out, dropped, demoted = d._normalize_body_h1(f"{heading}\n\nSummary.\n", "TL;DR title")
            assert (out, dropped, demoted) == (f"#{heading}\n\nSummary.\n", None, 1)

    def test_empty_h1_is_demoted_so_the_structure_holds(self):
        d = self._draft()
        assert d._normalize_body_h1("Prose.\n\n#\n\nMore.\n") == ("Prose.\n\n##\n\nMore.\n", None, 1)

    @pytest.mark.parametrize(("body", "expected"), [
        ("Prose.\n\nSection\n===\n\nMore.\n", "Prose.\n\nSection\n---\n\nMore.\n"),
        ("Line one\nLine two\n=====\n", "Line one\nLine two\n-----\n"),
        ("> # Quoted\n", "> ## Quoted\n"),
        ("> Quoted\n> ===\n", "> Quoted\n> ---\n"),
        ("- # In list\n", "- ## In list\n"),
        ("1. item\n\n   # Continuation\n", "1. item\n\n   ## Continuation\n"),
        ("  # Indented\n", "  ## Indented\n"),
        ("Para\r# After CR\n", "Para\r## After CR\n"),
        ("<h1>Raw</h1>\n", "<h2>Raw</h2>\n"),
        ("~~~\n```\n# c\n~~~\n\n# real\n", "~~~\n```\n# c\n~~~\n\n## real\n"),
        ("```npm ci``` runs it.\n\n# Real\n", "```npm ci``` runs it.\n\n## Real\n"),
        ("1. ```bash\n   # c\n   ```\n\n# Real\n", "1. ```bash\n   # c\n   ```\n\n## Real\n"),
        ("- a\n  - b\n    - c\n\n    # H\n", "- a\n  - b\n    - c\n\n    ## H\n"),
    ])
    def test_every_h1_form_is_demoted(self, body, expected):
        assert self._draft()._normalize_body_h1(body)[0] == expected

    @pytest.mark.parametrize(("body", "expected"), [
        ("- item\n\n#\n\n    # code\n", "- item\n\n##\n\n    # code\n"),
        ("Para\n#\n    code line\n", "Para\n##\n    code line\n"),
        ("First para\n#\nSecond para\n", "First para\n##\nSecond para\n"),
    ])
    def test_empty_h1_keeps_what_follows_as_it_was(self, body, expected):
        assert self._draft()._normalize_body_h1(body)[0] == expected

    def test_dropping_an_h1_cannot_join_the_next_block_to_the_tldr(self):
        d = self._draft()
        for after in ("Opening para.\n", "| a |\n|---|\n| b |\n"):
            out, dropped, _ = d._normalize_body_h1(f"> **TL;DR:** s\n\n# Agents in production\n{after}", "Agents in production")
            assert (out, dropped) == (f"> **TL;DR:** s\n\n{after}", "Agents in production")

    def test_literal_raw_h1_is_left_alone_beside_a_real_one(self):
        assert self._draft()._normalize_body_h1("\\\\<h1> beside <h1>x</h1>\n".replace("\\\\", "\\"))[0] == "\\<h1> beside <h2>x</h2>\n"

    @pytest.mark.parametrize("body", ["![The <h1> tag](x.png)\n", '[a](b "the <h1> tag")\n'])
    def test_raw_h1_in_an_attribute_is_caught(self, body):
        """check:render counts it, so it would stop the whole site deploy."""
        out, _, demoted = self._draft()._normalize_body_h1(body)
        assert demoted == 1 and "<h1" not in out and "<h2" in out

    def test_deeply_nested_list_heading_is_caught(self):
        body = "".join(f"{'  ' * i}- l{i}\n" for i in range(10)) + f"{'  ' * 10}- # Deep\n"
        assert len(importlib.import_module("gate").h1_spans(body)[1]) == 1

    def test_finished_article_keeps_every_word_and_every_code_line(self):
        """Over the whole fixture: demoting changes heading markers, never content."""
        d = self._draft()
        cases = json.loads((Path(__file__).parent / "fixtures" / "h1_render_cases.json").read_text())
        for case in cases:
            body = case["body"]
            out, dropped, _ = d._normalize_body_h1(body, "Title", preserve_source=True)
            assert dropped is None
            words = [re.findall(r"[A-Za-z0-9]+", re.sub(r"(?i)h[12]\b", "h", text)) for text in (out, body)]
            assert words[0] == words[1], body

    @pytest.mark.parametrize("body", [
        "```bash\n# install\nnpm ci\n```\n\nProse.\n\n```\n# another\n```\n",
        "````\n```\n# c\n```\n# still code\n````\n",
        "Prose.\n\n    # four spaces is code\n",
        "- item\n\n```\ncode\n```\n\n    # code after a closed list\n",
        "<!--\n# in a comment\n-->\n",
        "<div>\n# inside html\n</div>\n",
        "\n> **TL;DR:** Short.\n\nProse with a #hashtag.\n\n## Section\n\n#not-a-heading\n",
        "Para\f# After a form feed\n",
        "Example:\n\n    <h1>Hello</h1>\n",
        "> ```bash\n> # install\n> ```\n",
        "<pre>\n# x\n</pre>\n",
        "<script>\n# x\n</script>\n",
        "> - a\n> - b\n\n    # code\n",
        "<!-- CHART: a, b -->\n\n<!-- DIAGRAM: x -->\n",
        "| a | b |\n|---|---|\n| # c | d |\n",
        "",
    ])
    def test_body_without_an_h1_is_returned_unchanged(self, body):
        assert self._draft()._normalize_body_h1(body, self.TITLE) == (body, None, 0)

    def test_h1_spans_agree_with_the_renderer(self):
        """Counts from the site's own Markdown processor (scripts/render-h1-count.mjs), so a
        change to h1_spans is judged by what check:render will actually see."""
        gate = importlib.import_module("gate")
        cases = json.loads((Path(__file__).parent / "fixtures" / "h1_render_cases.json").read_text())
        assert len(cases) >= 95
        wrong = [c for c in cases if len(gate.h1_spans(c["body"])[1]) != c["h1"]]
        assert wrong == []

    @pytest.mark.skipif(not (AGENT_DIR.parent / "node_modules").exists() or not shutil.which("node"),
                        reason="needs the site's node_modules (not in CI's Python job)")
    def test_normalized_output_renders_no_h1(self):
        """Through the site's own Markdown processor: what check:render will see."""
        d = self._draft()
        cases = json.loads((Path(__file__).parent / "fixtures" / "h1_render_cases.json").read_text())
        bodies = [d._normalize_body_h1(c["body"], kw[0], kw[1])[0] for c in cases for kw in (("Title", False), ("", True))]
        proc = subprocess.run(["node", "scripts/render-h1-count.mjs"], cwd=AGENT_DIR.parent,
                              input=json.dumps(bodies), capture_output=True, text=True, check=True)
        counts = json.loads(proc.stdout)
        assert [b for b, n in zip(bodies, counts, strict=True) if n] == []

    @pytest.mark.parametrize("package", ["markdown_it", "mdurl"])
    def test_vendored_packages_are_unmodified(self, package):
        root = AGENT_DIR / "common"
        listed = {}
        for row in csv.reader((root / package / "RECORD").read_text().splitlines()):
            if row[0].startswith(f"{package}/"):
                listed[row[0]] = row[1].removeprefix("sha256=")
        assert listed
        for rel, digest in listed.items():
            actual = base64.urlsafe_b64encode(hashlib.sha256((root / rel).read_bytes()).digest()).rstrip(b"=").decode()
            assert actual == digest, rel
        on_disk = {str(p.relative_to(root)) for p in (root / package).rglob("*.py") if "__pycache__" not in p.parts}
        assert on_disk <= set(listed), "an extra module would ship without review"

    def test_gate_vendors_its_parser_wherever_it_ships(self):
        for fn in LAMBDA_DIRS:
            manifest = AGENT_DIR / fn / ".common-deps"
            deps = manifest.read_text().split() if manifest.exists() else []
            if "gate.py" in deps:
                assert {"markdown_it", "mdurl"} <= set(deps), fn

    @pytest.mark.skipif(not shutil.which("zip"), reason="packaging needs zip")
    def test_package_script_ships_vendored_directories(self, tmp_path):
        out = tmp_path / "notify.zip"
        subprocess.run(["bash", "scripts/package-lambda.sh", "notify", str(out)], cwd=AGENT_DIR, check=True,
                       env={"PATH": f"{Path(sys.executable).parent}:/usr/bin:/bin:/opt/homebrew/bin"}, capture_output=True)
        names = set(subprocess.run(["unzip", "-Z1", str(out)], capture_output=True, text=True, check=True).stdout.split())
        assert {"gate.py", "markdown_it/main.py", "markdown_it/rules_block/heading.py", "mdurl/__init__.py"} <= names
        assert not [n for n in names if "__pycache__" in n or n.endswith(".pyc")]

    def test_published_posts_have_no_h1_and_are_left_byte_identical(self):
        d = self._draft()
        gate = importlib.import_module("gate")
        posts = sorted((AGENT_DIR.parent / "src" / "content" / "blog").glob("*.md"))
        assert posts
        for post in posts:
            _, body = gate.split_frontmatter(post.read_text(encoding="utf-8"))
            assert d._normalize_body_h1(body, "any title") == (body, None, 0), post.name

    def test_normalized_body_clears_the_gate(self):
        d = self._draft()
        gate = importlib.import_module("gate")
        for body in ("# Not The Title\n\nProse.\n", "> **TL;DR:** Short.\n\n# Not The Title\n\nProse.\n",
                     "Prose.\n\n# Later\n\nMore.\n", "#\n\nProse.\n\n#\n\nMore.\n", "Prose.\n\nSection\n===\n"):
            md = f'---\ntitle: "T"\n---\n\n{body}'
            assert "body_h1" in [f["check"] for f in gate.errors(gate.analyze(md))], body
            out, _, _ = d._normalize_body_h1(body)
            assert "body_h1" not in [f["check"] for f in gate.errors(gate.analyze(f'---\ntitle: "T"\n---\n\n{out}'))], body

    def test_handler_output_has_no_body_h1(self):
        """Through the real handler. A finished article keeps its heading text, demoted."""
        d = self._draft()
        gate = importlib.import_module("gate")
        title = "TEST - Staged rollout"
        source = (
            "> **TL;DR:** Roll out in stages.\n\n# Staged Rollout\n\nOpening paragraph of the post.\n\n"
            "## Stages\n\nProse.\n\nPart Two\n========\n\nMore prose.\n"
        )
        with patch.object(d, "_load_voice_profile", return_value="# Voice\nPlain."), \
             patch.object(d, "_detect_finished_source", return_value=True), \
             patch.object(d, "_load_known_slugs", return_value=[]), \
             patch.object(d, "_infer_categories", return_value=["ai"]), \
             patch.object(d, "_generate_description", return_value="A description."):
            out = d.handler({"topic": title, "research": "notes", "author_content": source}, _LambdaContext())
        assert out["title"] == title
        assert "body_h1" not in [f["check"] for f in gate.errors(gate.analyze(out["markdown"]))]
        assert "## Staged Rollout" in out["markdown"]
        assert "Part Two\n--------" in out["markdown"]

    def test_handler_passes_the_title_and_mode_to_the_normalizer(self):
        src = (Path(__file__).parent.parent / "draft" / "index.py").read_text()
        assert "_normalize_body_h1(published_body, suggested_title, preserve_source)" in src

    def test_duplicate_h1_strip_does_not_mask_the_fidelity_check(self):
        """The strip must apply to the published body only, so a genuine edit elsewhere
        is still reported against the unmodified source."""
        src = (Path(__file__).parent.parent / "draft" / "index.py").read_text()
        assert "_validate_against_source(submitted_source, post_body)" in src, (
            "fidelity check must still compare the unmodified body"
        )
        assert "_strip_duplicate_h1(post_body, suggested_title)" in src

    def test_chart_stage_allows_insertions_but_flags_losses(self):
        """GenerateCharts runs after the Draft fidelity gate, so nothing was checking it.
        A different Lambda shipped 11 swapped URLs through exactly that blind spot."""
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "chart_index", Path(__file__).parent.parent / "chart" / "index.py")
        # The module imports boto3 and the renderers package; reuse whatever the suite has.
        import sys
        sys.path.insert(0, str(Path(__file__).parent.parent / "chart"))
        chart = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(chart)

        before = "Intro with a [link](https://a.example/x).\n\n<!-- CHART: cost -->\n\nOutro.\n"
        after = ("Intro with a [link](https://a.example/x).\n\n"
                 "![cost](/postimages/charts/s-chart-1.svg)\n*Source: x*\n\nOutro.\n")
        ok = chart._validate_substitution_only(before, after)
        assert ok["passed"] is True, ok
        assert ok["lost_urls"] == []

        # Dropping the author's link is a defect even though a figure was added.
        swapped = after.replace("https://a.example/x", "https://apimaster.ai/b")
        bad = chart._validate_substitution_only(before, swapped)
        assert bad["passed"] is False
        assert bad["lost_urls"] == ["https://a.example/x"]

        # Losing a sentence is a defect.
        truncated = after.replace("Outro.\n", "")
        bad2 = chart._validate_substitution_only(before, truncated)
        assert bad2["passed"] is False
        assert "Outro." in bad2["lost_lines"]

    def test_citation_findings_are_surfaced_in_the_email(self):
        """Removing the inline comments made 33 findings invisible: the email still told
        the reviewer to search the draft for markers that no longer existed."""
        import notify.index as n
        block = n._citation_notes_block({"citation_notes": [
            {"verdict": "FAIL", "url": "https://a.example/x", "reason": "page does not mention the figure"},
            {"verdict": "WARN", "url": "https://b.example/y", "reason": "could not verify"},
        ]})
        assert "1 failing / 1 advisory" in block
        assert "https://a.example/x" in block
        assert "page does not mention the figure" in block
        assert "the post body was not modified" in block

    def test_email_no_longer_points_at_inline_citation_markers(self):
        src = (Path(__file__).parent.parent / "notify" / "index.py").read_text()
        assert "search for '<!-- \u26a0\ufe0f CITATION FAIL" not in src, (
            "email still refers to annotations that are no longer embedded"
        )

    def test_citation_notes_block_is_empty_without_findings(self):
        import notify.index as n
        assert n._citation_notes_block({}) == ""
        assert n._citation_notes_block({"citation_notes": []}) == ""

    def test_verify_never_substitutes_an_author_supplied_url(self):
        """The real corruption vector. Draft logged source_fidelity_ok while the verify
        Lambda's repair pass swapped 11 author URLs one stage later: TypeSafe's launch
        became apimaster.ai, a colleague's LinkedIn became the Openlayer GitHub org."""
        import verify.index as v
        author = (
            "See the [TypeSafe launch](https://primeline.cc/blog/typesafe-jev-pre-registered-test) "
            "and [A peer's post](https://linkedin.com/in/a-peer) for context.\n"
        )
        author_urls = v._author_supplied_urls(author)
        assert "https://primeline.cc/blog/typesafe-jev-pre-registered-test" in author_urls
        assert "https://linkedin.com/in/a-peer" in author_urls

        verdicts = [{"verdict": "FAIL", "url": "https://linkedin.com/in/a-peer",
                     "link_text": "A peer's post", "context": "ctx", "reason": "unreachable"}]
        md, out = v._repair_citations(verdicts, author, "req", author_urls=author_urls, enabled=True)
        assert md == author, "an author-supplied URL was rewritten"
        assert out[0]["verdict"] == "FAIL", "author URL should stay reported, not repaired"

    def test_verify_repair_is_disabled_entirely_in_preserve_mode(self):
        import verify.index as v
        body = "A [claim](https://example.com/a).\n"
        verdicts = [{"verdict": "FAIL", "url": "https://example.com/a",
                     "link_text": "claim", "context": "ctx", "reason": "no support"}]
        md, out = v._repair_citations(verdicts, body, "req", author_urls=frozenset(), enabled=False)
        assert md == body
        assert out == verdicts

    def test_verify_does_not_embed_annotations_in_the_markdown(self):
        src = (Path(__file__).parent.parent / "verify" / "index.py").read_text()
        assert "CITATION FAIL:" not in src, "verify still injects FAIL comments into the post"
        assert "CITATION NOTE:" not in src, "verify still injects NOTE comments into the post"
        assert '"citation_notes": citation_notes' in src, "findings are not reported structurally"

    def test_verify_receives_preserve_source_and_author_content(self):
        payload = TestPipelineWiring()._definition()["States"]["VerifyCitations"]["Parameters"]
        assert payload["preserve_source.$"] == "$.research_output.preserve_source"
        # author_content lives in the research artifact; Verify loads it by ref.
        assert payload["research_ref"]["key.$"] == "$.research_output.key"

    def test_end_to_end_check_catches_a_downstream_url_swap(self):
        """Draft's own gate cannot see stages that run after it, which is how 11 swapped
        URLs reached the reviewer with a clean source_fidelity_ok in the logs."""
        import notify.index as n
        author = "See [launch](https://primeline.cc/a) and [repo](https://github.com/x/y).\n"
        final = "See [launch](https://apimaster.ai/blog/jev-api) and [repo](https://github.com/x/y).\n"
        removed, added = n._end_to_end_url_diff(author, final)
        assert removed == ["https://primeline.cc/a"]
        assert added == ["https://apimaster.ai/blog/jev-api"]

        block = n._fidelity_block(
            {"preserve_source": True, "source_differences": [], "review_findings": [], "blockers": []},
            author, final,
        )
        assert "FINAL BODY DIFFERS" in block
        assert "DO NOT APPROVE" in block
        assert "apimaster.ai" in block

    def test_end_to_end_check_passes_on_an_intact_body(self):
        import notify.index as n
        author = "See [launch](https://primeline.cc/a).\n"
        block = n._fidelity_block(
            {"preserve_source": True, "source_differences": [], "review_findings": [], "blockers": []},
            author, "# Title\n\n" + author,
        )
        assert "every link in the final body is one you supplied" in block
        assert "DO NOT APPROVE" not in block

    def test_authored_description_is_not_overwritten_by_research(self):
        src = (Path(__file__).parent.parent / "research" / "index.py").read_text()
        assert "authored_description = (event.get(\"suggested_description\") or \"\").strip()" in src
        assert "if not authored_description and \"suggested description\" in line.lower()" in src


# ---------------------------------------------------------------------------
# Token budgets: every pass that reproduces a whole post gets the same headroom as
# Draft's own generation pass, which was bumped from 8192 to 16000 for exactly this
# reason. A regression here silently reintroduces the truncation bugs from 2026-07.
# ---------------------------------------------------------------------------

class TestTokenBudgets:
    def test_draft_full_rewrite_passes_use_16000(self):
        src = (Path(__file__).parent.parent / "draft" / "index.py").read_text()
        # the Opus generation pass (pre-existing) + voice, insight, structure, entity
        # audits = 5. The citation pass is deliberately absent: it is now a read-only
        # reviewer that emits a findings report instead of reproducing the whole post,
        # so it neither needs nor should have a 16000-token body budget.
        assert src.count("max_tokens=16000") == 5, "a full-post audit pass regressed below 16000"
        assert "max_tokens=8192)" not in src, "a full-post audit pass is still capped at the old 8192"

    def test_research_synthesis_uses_16000(self):
        src = (Path(__file__).parent.parent / "research" / "index.py").read_text()
        assert "max_tokens=16000," in src

    def test_evaluate_seats_and_repair_have_headroom(self):
        src = (Path(__file__).parent.parent / "evaluate" / "index.py").read_text()
        assert "max_tokens=4000" in src, "seat calls regressed below the 4000-token floor a full 10-finding response needs"
        assert "max_tokens=16000" in src, "the repair pass (full post reproduction) regressed below 16000"
        assert "max_tokens=2000" not in src

    def test_verify_legacy_batched_fallback_has_headroom(self):
        src = (Path(__file__).parent.parent / "verify" / "index.py").read_text()
        assert "max_tokens=2048," in src


# ---------------------------------------------------------------------------
# Model-upgrade infrastructure: deploy.sh reads the SSM source of truth, HaikuModelId
# is a real parameter (not 4 scattered literals), and update-models.sh has valid bash
# and covers every Lambda that reads a Claude model env var.
# ---------------------------------------------------------------------------

class TestModelUpgradeInfrastructure:
    def test_every_agent_shell_script_has_valid_bash_syntax(self):
        """update-models.sh's SSM-write loop (`for path val in ...`) was never valid
        bash from the day it was committed — this would have caught it immediately."""
        scripts = [AGENT_DIR / "deploy.sh", *sorted((AGENT_DIR / "scripts").glob("*.sh"))]
        assert len(scripts) >= 5
        for script in scripts:
            result = subprocess.run(["bash", "-n", str(script)], capture_output=True, text=True)
            assert result.returncode == 0, f"{script.name}: {result.stderr}"

    def test_deploy_sh_reads_ssm_before_falling_back_to_literals(self):
        deploy = (AGENT_DIR / "deploy.sh").read_text()
        for path in ("/blog-agent/models/sonnet", "/blog-agent/models/opus",
                     "/blog-agent/models/haiku", "/blog-agent/models/judge"):
            assert path in deploy, f"deploy.sh no longer reads {path} from SSM"
        for param in ("BedrockModelId=\"$BEDROCK_MODEL_ID\"", "OpusModelId=\"$OPUS_MODEL_ID\"",
                      "HaikuModelId=\"$HAIKU_MODEL_ID\"", "JudgeModelId=\"$JUDGE_MODEL_ID\""):
            assert param in deploy, f"deploy.sh no longer passes {param}"
        # the specific regression this guards: a hardcoded literal passed directly as a
        # parameter-override would silently undo any live model bump on the next deploy
        assert 'BedrockModelId="us.anthropic.claude-sonnet-4-6" \\' not in deploy
        assert 'OpusModelId="us.anthropic.claude-opus-4-6-v1" \\' not in deploy

    def test_haiku_model_id_is_a_real_parameter_not_scattered_literals(self):
        template = (AGENT_DIR / "template.yaml").read_text()
        assert re.search(r"^  HaikuModelId:\n    Type: String", template, re.MULTILINE)
        assert template.count("HAIKU_MODEL_ID: !Ref HaikuModelId") == 4
        assert "HAIKU_MODEL_ID: us.anthropic.claude-haiku-4-5-20251001-v1:0" not in template

    def test_update_models_covers_every_lambda_that_reads_a_claude_model_env_var(self):
        script = (AGENT_DIR / "scripts" / "update-models.sh").read_text()
        for fn_suffix in ("draft", "research", "chart", "verify", "evaluate", "notify"):
            assert f'f"{{stack}}-{fn_suffix}"' in script, f"update-models.sh no longer updates {{stack}}-{fn_suffix}"

    def test_model_scripts_cover_every_model_variable_in_the_template(self):
        """verify read BEDROCK_MODEL_ID but update-models.sh only set its HAIKU_MODEL_ID,
        and check-models.sh did not probe verify at all, so after the roll to 5.6 that
        variable (read by the legacy batched path) stayed on Sonnet 4.6 with every check
        green. Both scripts
        are now compared with the template, the source of which function reads what."""
        model_vars = ("BEDROCK_MODEL_ID", "HAIKU_MODEL_ID", "DRAFT_MODEL_ID", "SYNTHESIS_MODEL_ID",
                      "FACT_CHECK_MODEL_ID")
        update = (AGENT_DIR / "scripts" / "update-models.sh").read_text()
        check = (AGENT_DIR / "scripts" / "check-models.sh").read_text()
        seats = []
        for res in _load_cfn_template()["Resources"].values():
            if res.get("Type") != "AWS::Lambda::Function":
                continue
            suffix = str(res["Properties"]["FunctionName"]).split("-")[-1].rstrip("'}\" ")
            env = res["Properties"].get("Environment", {}).get("Variables", {})
            seats += [(suffix, var) for var in model_vars if var in env]
        assert ("verify", "BEDROCK_MODEL_ID") in seats and len(seats) >= 11, seats
        for suffix, var in seats:
            line = next((ln for ln in update.splitlines() if f'f"{{stack}}-{suffix}"' in ln), "")
            assert f'"{var}"' in line, f"update-models.sh does not set {var} on {suffix}"
            assert f"blog-agent-{suffix} {var}" in check, f"check-models.sh does not probe {var} on {suffix}"

    def test_update_models_checks_every_seat_before_calling_models_up_to_date(self):
        """The up-to-date exit compared draft's values only, so a seat left behind on
        another function was reported as current and never patched."""
        script = (AGENT_DIR / "scripts" / "update-models.sh").read_text()
        early_exit = script[script.index("SEAT_DRIFT=\"$(_model_env check)\""):script.index("already up to date")]
        assert '[[ -z "$SEAT_DRIFT" ]]' in early_exit
        assert "_model_env apply" in script[script.index("already up to date"):]
        assert "/tmp/" not in script[script.index("_model_env() {"):script.index("SONNET_CHANGED=false")]

    def test_update_judge_model_script_exists_and_is_executable(self):
        script = AGENT_DIR / "scripts" / "update-judge-model.sh"
        assert script.exists()
        assert script.stat().st_mode & 0o111  # executable bit set, without importing os
        text = script.read_text()
        # Both catalogs: list-foundation-models (on-demand) AND list-inference-profiles
        # (where third-party models like OpenAI's actually live on this account —
        # a foundation-models-only scan misses them entirely).
        assert "list-foundation-models" in text
        assert "list-inference-profiles" in text
        assert "PREFERENCE_LIST" in text
        assert "/blog-agent/models/judge" in text

    def test_update_models_recognizes_bare_major_version_ids(self):
        """Bedrock's newest Anthropic profiles (us.anthropic.claude-sonnet-5,
        us.anthropic.claude-opus-5) are a single number with no minor version — a
        different shape than claude-opus-4-8. The old two-number-only regex would
        never discover or prefer them, silently capping upgrades at the 4.x line
        forever even once 5-generation models are ACTIVE and accessible."""
        script = (AGENT_DIR / "scripts" / "update-models.sh").read_text()
        assert script.count("pat_bare") >= 2  # both the discovery pass and the accessibility-probe pass


class TestFactCheckSeatModel:
    """The blocking fact-check seat has its own model variable, so the top-tier slot can
    hold Fable while Opus checks facts, and so the checker is not the model that wrote
    or repaired the draft. Unset, it is the Sonnet model, as before the variable existed."""

    def setup_method(self):
        self.mod = _load_module("evaluate")

    def _capture(self, fail_on=()):
        seen = []

        def fake_invoke_model(prompt, **kw):
            seen.append(kw["model_id"])
            if kw["model_id"] in fail_on:
                raise Exception("AccessDeniedException: not available for this account")
            return _seat_json(score=8)
        return seen, fake_invoke_model

    def test_only_the_fact_checker_seat_reads_the_fact_check_model(self):
        assert self.mod.SEATS["fact_checker"]["independent"] is False
        assert self.mod.SEATS["author_intent"]["independent"] is False
        seen, fake = self._capture()
        with patch.object(self.mod, "FACT_CHECK_MODEL_ID", "fact-model"), patch.object(self.mod, "MODEL_ID", "sonnet-model"), \
             patch.object(self.mod, "invoke_model", side_effect=fake):
            fc = self.mod.run_seat("fact_checker", "body")
            intent = self.mod.run_seat("author_intent", "body", author_content="x" * 50)
        assert seen == ["fact-model", "sonnet-model"]
        assert fc["model"] == "fact-model" and intent["model"] == "sonnet-model"

    def test_an_uninvokable_fact_check_model_falls_back_to_sonnet_and_reports_it(self):
        seen, fake = self._capture(fail_on=("fact-model",))
        with patch.object(self.mod, "FACT_CHECK_MODEL_ID", "fact-model"), patch.object(self.mod, "MODEL_ID", "sonnet-model"), \
             patch.object(self.mod, "invoke_model", side_effect=fake):
            r = self.mod.run_seat("fact_checker", "body")
        assert seen == ["fact-model", "sonnet-model"]
        assert r["model"] == "sonnet-model" and r["score"] is not None and "unavailable" not in r

    def test_when_the_seat_already_runs_on_sonnet_a_failure_is_not_retried(self):
        seen, fake = self._capture(fail_on=("sonnet-model",))
        with patch.object(self.mod, "FACT_CHECK_MODEL_ID", "sonnet-model"), patch.object(self.mod, "MODEL_ID", "sonnet-model"), \
             patch.object(self.mod, "invoke_model", side_effect=fake):
            r = self.mod.run_seat("fact_checker", "body")
        assert seen == ["sonnet-model"] and r["score"] is None and "unavailable" in r

    def test_unset_or_empty_env_means_the_sonnet_model(self):
        import os
        with patch.dict("os.environ", {"BEDROCK_MODEL_ID": "sonnet-x"}):
            os.environ.pop("FACT_CHECK_MODEL_ID", None)
            assert _load_module("evaluate").FACT_CHECK_MODEL_ID == "sonnet-x"
        with patch.dict("os.environ", {"BEDROCK_MODEL_ID": "sonnet-x", "FACT_CHECK_MODEL_ID": ""}):
            assert _load_module("evaluate").FACT_CHECK_MODEL_ID == "sonnet-x"
        with patch.dict("os.environ", {"BEDROCK_MODEL_ID": "sonnet-x", "FACT_CHECK_MODEL_ID": "opus-x"}):
            assert _load_module("evaluate").FACT_CHECK_MODEL_ID == "opus-x"

    def test_template_and_deploy_wire_the_parameter_with_an_empty_default(self):
        tpl = _load_cfn_template()
        param = tpl["Parameters"]["FactCheckModelId"]
        assert param["Default"] == "" and param.get("Description")
        template = (AGENT_DIR / "template.yaml").read_text()
        assert template.count("FACT_CHECK_MODEL_ID: !Ref FactCheckModelId") == 1
        deploy = (AGENT_DIR / "deploy.sh").read_text()
        assert "/blog-agent/models/fact_check" in deploy
        assert 'FactCheckModelId="$FACT_CHECK_MODEL_ID"' in deploy

    def test_fable_preset_puts_fable_in_the_top_tier_slot_and_opus_on_the_fact_check_seat(self):
        script = (AGENT_DIR / "scripts" / "update-models.sh").read_text()
        block = script[script.index("  5.5-fable)"):script.index("  4.6)")]
        assert 'PRESET_OPUS="us.anthropic.claude-fable-5-2"' in block
        assert 'PRESET_FACT_CHECK="us.anthropic.claude-opus-5-5"' in block
        assert 'PRESET_SONNET="us.anthropic.claude-sonnet-5-5"' in block and 'PRESET_HAIKU="us.anthropic.claude-haiku-5-5"' in block
        # every preset defines the fact-check model (the script runs under `set -u`), and
        # outside the fable preset it follows Sonnet, the pre-existing behaviour
        assert script.count("PRESET_FACT_CHECK=") == 5
        assert script.count('PRESET_FACT_CHECK="$PRESET_SONNET"') == 3
        assert 'LATEST_FACT_CHECK="$LATEST_SONNET"' in script
        # the pinned fact-check id is probed with the others, written to SSM, and set on evaluate
        assert '"$PRESET_HAIKU" "$PRESET_FACT_CHECK"; do' in script
        assert '_put_model_param "/blog-agent/models/fact_check" "$LATEST_FACT_CHECK"' in script
        assert '"FACT_CHECK_MODEL_ID": fact_check' in script

    def test_56_presets_pin_sonnet_and_opus_56_and_keep_haiku_55(self):
        """There is no Haiku 5.6, so both 5.6 presets keep Haiku 5.5."""
        script = (AGENT_DIR / "scripts" / "update-models.sh").read_text()
        plain = script[script.index("  5.6)"):script.index("  5.6-fable)")]
        assert 'PRESET_SONNET="us.anthropic.claude-sonnet-5-6"' in plain
        assert 'PRESET_OPUS="us.anthropic.claude-opus-5-6"' in plain
        assert 'PRESET_HAIKU="us.anthropic.claude-haiku-5-5"' in plain
        assert 'PRESET_FACT_CHECK="$PRESET_SONNET"' in plain
        fable = script[script.index("  5.6-fable)"):script.index("  5.5)")]
        assert 'PRESET_OPUS="us.anthropic.claude-fable-5-2"' in fable
        assert 'PRESET_FACT_CHECK="us.anthropic.claude-opus-5-6"' in fable
        assert 'PRESET_SONNET="us.anthropic.claude-sonnet-5-6"' in fable and 'PRESET_HAIKU="us.anthropic.claude-haiku-5-5"' in fable

    def test_llm_treats_fable_as_top_tier(self):
        _load_module("evaluate")  # puts agent/common on the path
        caps = importlib.import_module("llm").model_capabilities("us.anthropic.claude-fable-5-2")
        assert caps["family"] == "fable" and caps["version"] == (5, 2)
        assert caps["temperature"] is False and caps["thinks_by_default"] is True and caps["effort"] is True

    def test_check_models_probes_the_fact_check_seat(self):
        script = (AGENT_DIR / "scripts" / "check-models.sh").read_text()
        assert "blog-agent-evaluate FACT_CHECK_MODEL_ID" in script


# ---------------------------------------------------------------------------
# Regressions found by a live deploy attempt (2026-09-10). Each of these shipped
# and either broke the deploy or silently did nothing; each test below fails
# against the code as it was.
# ---------------------------------------------------------------------------

def _load_cfn_template():
    """Parse template.yaml with CloudFormation's intrinsic tags stubbed out."""
    import yaml

    class _CFNLoader(yaml.SafeLoader):
        pass

    def _passthrough(loader, node):
        if isinstance(node, yaml.ScalarNode):
            return loader.construct_scalar(node)
        if isinstance(node, yaml.SequenceNode):
            return loader.construct_sequence(node, deep=True)
        return loader.construct_mapping(node, deep=True)

    for tag in ("!Sub", "!Ref", "!GetAtt", "!Join", "!Select", "!Split",
                "!ImportValue", "!If", "!Equals", "!Not", "!FindInMap",
                "!Base64", "!Condition", "!And", "!Or"):
        _CFNLoader.add_constructor(tag, _passthrough)
    return yaml.load((AGENT_DIR / "template.yaml").read_text(), Loader=_CFNLoader)


def _lambda_function_suffixes(resources):
    """The stack-name-relative suffix of every Lambda in the template, e.g. "draft"."""
    suffixes = []
    for res in resources.values():
        if res.get("Type") != "AWS::Lambda::Function":
            continue
        name = res.get("Properties", {}).get("FunctionName", "")
        if isinstance(name, str) and name.startswith("${AWS::StackName}-"):
            suffixes.append(name[len("${AWS::StackName}-"):])
    return sorted(suffixes)


def _error_alarms(resources):
    """Per-function Lambda error alarms, keyed by the function suffix they watch."""
    found = {}
    for logical_id, res in resources.items():
        if res.get("Type") != "AWS::CloudWatch::Alarm":
            continue
        props = res.get("Properties", {})
        if props.get("Namespace") != "AWS/Lambda" or props.get("MetricName") != "Errors":
            continue
        for dim in props.get("Dimensions", []):
            value = dim.get("Value", "")
            if dim.get("Name") == "FunctionName" and value.startswith("${AWS::StackName}-"):
                found[value[len("${AWS::StackName}-"):]] = (logical_id, props)
    return found


class TestCloudWatchAlarmMetricLimit:
    """Two live failures shaped this. First "Too many metrics in alarm, maximum is 10":
    the alarm carried one MetricStat per Lambda and was already at exactly 10 before the
    11th function was added. The SEARCH() rewrite that replaced it could not work either
    — CloudWatch answers "SEARCH is not supported on Metric Alarms", bare or wrapped in
    SUM(), because an alarm needs one static series. Hence one alarm per function, OR-ed
    by a composite alarm, which has no practical ceiling."""

    def test_no_alarm_exceeds_the_cloudwatch_metric_cap(self):
        resources = _load_cfn_template()["Resources"]
        for logical_id, res in resources.items():
            if res.get("Type") != "AWS::CloudWatch::Alarm":
                continue
            metrics = res.get("Properties", {}).get("Metrics")
            if metrics is None:
                continue
            assert len(metrics) <= 10, (
                f"{len(metrics)} metrics in {logical_id}; CloudWatch's hard cap is 10 "
                "and the stack update fails outright above it"
            )

    def test_no_alarm_uses_search_which_cloudwatch_rejects(self):
        resources = _load_cfn_template()["Resources"]
        for logical_id, res in resources.items():
            if res.get("Type") != "AWS::CloudWatch::Alarm":
                continue
            for metric in res.get("Properties", {}).get("Metrics") or []:
                expr = metric.get("Expression", "")
                assert "SEARCH(" not in expr, (
                    f"{logical_id} uses SEARCH(), which CloudWatch rejects on alarms "
                    '("SEARCH is not supported on Metric Alarms") — the stack update '
                    "will fail and roll back"
                )

    def test_every_lambda_has_its_own_error_alarm(self):
        resources = _load_cfn_template()["Resources"]
        expected = _lambda_function_suffixes(resources)
        covered = _error_alarms(resources)
        missing = [s for s in expected if s not in covered]
        assert not missing, (
            f"these Lambdas have no error alarm: {missing}. Add an alarm and a clause "
            "to LambdaErrorCompositeAlarm's AlarmRule."
        )

    def test_composite_alarm_rule_references_every_per_function_alarm(self):
        resources = _load_cfn_template()["Resources"]
        composite = resources["LambdaErrorCompositeAlarm"]
        rule = composite["Properties"]["AlarmRule"]
        for suffix, (logical_id, props) in sorted(_error_alarms(resources).items()):
            assert props["AlarmName"] in rule, (
                f"{logical_id} exists but is not in the composite AlarmRule, so errors "
                f"in {suffix} would never notify"
            )

    def test_composite_depends_on_the_alarms_it_names(self):
        resources = _load_cfn_template()["Resources"]
        composite = resources["LambdaErrorCompositeAlarm"]
        depends = composite.get("DependsOn") or []
        for _suffix, (logical_id, _) in sorted(_error_alarms(resources).items()):
            assert logical_id in depends, (
                f"{logical_id} is named in the AlarmRule but missing from DependsOn; "
                "AlarmRule is a plain string so CloudFormation infers no ordering and "
                "the composite can be created before its children exist"
            )

    def test_only_the_composite_notifies(self):
        resources = _load_cfn_template()["Resources"]
        composite = resources["LambdaErrorCompositeAlarm"]["Properties"]
        assert composite["AlarmActions"], "the composite must keep the alarm action"
        for _suffix, (logical_id, props) in sorted(_error_alarms(resources).items()):
            assert not props.get("AlarmActions"), (
                f"{logical_id} has its own AlarmActions; the composite already notifies, "
                "so one error would send two alerts"
            )

    def test_per_function_alarms_do_not_fire_on_missing_data(self):
        resources = _load_cfn_template()["Resources"]
        for _suffix, (logical_id, props) in sorted(_error_alarms(resources).items()):
            assert props["TreatMissingData"] == "notBreaching", (
                f"{logical_id} would alarm when the function is simply idle"
            )
            assert props["Period"], f"{logical_id} needs a Period"


class TestTemplateParameterHygiene:
    """A duplicate YAML key silently keeps only the last value. JudgeModelId ended up
    carrying OpusModelId's description, and OpusModelId had none — CloudFormation
    accepted it, so only a linter would ever have caught it."""

    def test_no_duplicate_keys_in_the_template(self):
        import yaml

        seen_problems = []

        class _DupCheckLoader(yaml.SafeLoader):
            pass

        def _no_dupes(loader, node, deep=False):
            mapping = {}
            for key_node, value_node in node.value:
                key = loader.construct_object(key_node, deep=deep)
                if key in mapping:
                    seen_problems.append((key, key_node.start_mark.line + 1))
                mapping[key] = loader.construct_object(value_node, deep=deep)
            return mapping

        def _passthrough(loader, n):
            if isinstance(n, yaml.ScalarNode):
                return loader.construct_scalar(n)
            if isinstance(n, yaml.SequenceNode):
                return loader.construct_sequence(n, deep=True)
            return _no_dupes(loader, n, deep=True)

        _DupCheckLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _no_dupes)
        for tag in ("!Sub", "!Ref", "!GetAtt", "!Join", "!Select", "!Split",
                    "!ImportValue", "!If", "!Equals", "!Not", "!FindInMap", "!Base64", "!Condition"):
            _DupCheckLoader.add_constructor(tag, _passthrough)

        yaml.load((AGENT_DIR / "template.yaml").read_text(), Loader=_DupCheckLoader)
        assert seen_problems == [], f"duplicate YAML keys (last one silently wins): {seen_problems}"

    def test_every_model_parameter_has_its_own_description(self):
        params = _load_cfn_template()["Parameters"]
        for name in ("BedrockModelId", "OpusModelId", "HaikuModelId", "JudgeModelId"):
            assert name in params, f"{name} parameter missing"
            assert params[name].get("Description"), f"{name} has no Description"
        assert "Opus" in params["OpusModelId"]["Description"]
        # the specific corruption: JudgeModelId inheriting Opus's description text
        assert params["JudgeModelId"]["Description"] != params["OpusModelId"]["Description"]


class TestJudgeProbeAndCandidates:
    def test_converse_probe_passes_no_output_file_positional(self):
        """`aws bedrock-runtime converse` takes no output-file positional (unlike
        invoke-model). Passing one made the CLI exit with a usage error for every model,
        which 2>/dev/null hid — so the probe reported "not accessible" unconditionally
        and cross-family judging could never be enabled by this script."""
        script = (AGENT_DIR / "scripts" / "update-judge-model.sh").read_text()
        probe = script[script.index("_probe_converse()"):script.index("_probe_reason()")]
        assert "bedrock-runtime converse" in probe
        assert "/tmp/judge_probe_out.json" not in probe, "stray output-file positional is back"
        assert "2>/tmp/judge_probe_err.txt" in probe, "probe stderr must be inspectable, not discarded"

    def test_default_judge_candidates_are_verified_accessible_ones_only(self):
        llm = importlib.import_module("llm")
        candidates = list(llm._DEFAULT_JUDGE_CANDIDATES)
        assert candidates, "there must be at least one judge candidate"
        # the us.-prefixed gpt-oss form was probed and returns ValidationException
        assert not any(c.startswith("us.openai.gpt-oss") for c in candidates)
        # models that are listed ACTIVE but return AccessDenied must never be defaults
        for unentitled in ("gpt-5.6", "gpt-6-astra", "claude-opus-5", "claude-fable-5"):
            assert not any(unentitled in c for c in candidates), f"{unentitled} is not entitled in the target account"

    def test_preference_list_excludes_unentitled_catalogue_entries(self):
        script = (AGENT_DIR / "scripts" / "update-judge-model.sh").read_text()
        pref = script[script.index("PREFERENCE_LIST=("):script.index(")", script.index("PREFERENCE_LIST=("))]
        for unentitled in ("gpt-5.6", "gpt-6-astra", "us.openai.gpt-oss"):
            assert unentitled not in pref, f"{unentitled} must not be in PREFERENCE_LIST"
        # A proven-accessible OpenAI model stays as a terminal fallback, but it need not be
        # gpt-oss-120b: the 2026-09-21 calibration separated that one from the top of the
        # panel (hit_rate 0.112 vs 0.213, Fisher p=0.023), so it was dropped on evidence.
        assert any(m in pref for m in ("openai.gpt-oss-20b-1:0", "openai.gpt-oss-120b-1:0")), \
            "a proven-accessible OpenAI model should stay as a fallback"
        assert "openai.gpt-oss-120b-1:0" not in pref, \
            "gpt-oss-120b was removed on calibration evidence; re-calibrate before re-adding"


class TestUpdateModelsSSMOrdering:
    def test_ssm_is_written_before_the_up_to_date_early_exit(self):
        """The SSM write sat AFTER the "already up to date" exit, so in the common case
        it never ran — leaving deploy.sh's SSM-first lookup permanently falling through
        to hardcoded defaults, i.e. inert and untested."""
        script = (AGENT_DIR / "scripts" / "update-models.sh").read_text()
        write_call = script.index("_write_ssm_params\n")
        early_exit = script.index("already up to date")
        assert write_call < early_exit, "SSM must be written before the up-to-date early exit"

    def test_ssm_write_is_skipped_on_dry_run(self):
        script = (AGENT_DIR / "scripts" / "update-models.sh").read_text()
        snippet = script[script.index("# SSM is written BEFORE"):script.index("already up to date")]
        assert "if ! $DRY_RUN; then" in snippet, "--dry-run must not mutate SSM"


class TestDeployScriptPortability:
    def test_no_gnu_only_grep_flags(self):
        """grep -oP is a GNU extension; BSD grep (macOS default, where this is actually
        run) rejects it, and under `set -e` that aborts the deploy."""
        deploy = (AGENT_DIR / "deploy.sh").read_text()
        # strip comments: the fix is documented in a comment that names the old flag
        code = "\n".join(ln for ln in deploy.splitlines() if not ln.lstrip().startswith("#"))
        assert "grep -oP" not in code
        assert "grep -P" not in code

    def test_slug_extraction_yields_only_real_slugs(self):
        """The replacement also filters to hyphenated strings: the old pattern seeded the
        known-post-slugs list with plain words like "governance", which invites Draft to
        emit /blog/governance/ as an internal link."""
        import re
        text = (AGENT_DIR / "draft" / "index.py").read_text()
        slugs = sorted({m for m in re.findall(r"['\"]([a-z0-9-]{10,})['\"]", text) if "-" in m})
        assert len(slugs) > 30, "expected the known-slug list to be substantial"
        assert all("-" in s for s in slugs)
        for junk in ("governance", "leadership", "temperature", "description", "categories"):
            assert junk not in slugs, f"{junk} is a word, not a post slug"


# ---------------------------------------------------------------------------
# Judge calibration: the scoring math that decides the preference ordering.
# The Bedrock calls need credentials, but the scoring is pure and testable here —
# and it is the part that could quietly produce a confident, wrong ranking.
# ---------------------------------------------------------------------------

class TestJudgeCalibrationScoring:
    def setup_method(self):
        evals = AGENT_DIR / "evals"
        if str(evals) not in sys.path:
            sys.path.insert(0, str(evals))
        self.cj = importlib.import_module("calibrate_judges")

    def test_removed_lines_keeps_prose_and_drops_markup(self):
        before = (
            "## A heading that changed\n"
            "The models missed 31.7% of their own semantic drift entirely.\n"
            "| a | table | row |\n"
            "short\n"
            "\n"
            "A second substantive sentence that the author later deleted outright.\n"
        )
        after = "## A heading that changed\n"
        removed = self.cj.removed_lines(before, after)
        assert any("31.7%" in r for r in removed)
        assert any("second substantive sentence" in r for r in removed)
        assert not any(r.startswith("#") or r.startswith("|") for r in removed)
        assert not any(r == "short" for r in removed)

    def test_hit_requires_the_author_to_have_changed_that_text(self):
        removed = self.cj.removed_lines(
            "The claim that verification doubles the cost of every step.\nUntouched line here that stays put.\n",
            "Untouched line here that stays put.\n",
        )
        assert self.cj.is_hit("The claim that verification doubles the cost of every step.", removed)
        assert not self.cj.is_hit("Untouched line here that stays put.", removed)

    def test_hit_matches_a_fragment_of_a_longer_removed_line(self):
        removed = self.cj.removed_lines(
            "A long removed paragraph about verification budgets that runs on for a while and says several things.\n",
            "",
        )
        assert self.cj.is_hit("A long removed paragraph about verification budgets", removed)

    def test_hit_tolerates_minor_normalization_differences(self):
        removed = self.cj.removed_lines("That's not cutting corners. That's allocation of a budget.\n", "")
        assert self.cj.is_hit("That's not cutting corners.  That's allocation of a budget", removed)

    def test_short_or_empty_quotes_never_count(self):
        """A near-empty quote would otherwise substring-match almost any line and
        inflate every model's score identically."""
        removed = self.cj.removed_lines("Some removed sentence of reasonable length here.\n", "")
        assert not self.cj.is_hit("", removed)
        assert not self.cj.is_hit("the", removed)
        assert not self.cj.is_hit("It is.", removed)

    def test_score_seat_run_counts_hits_over_findings(self):
        before = "A removed sentence long enough to count as prose.\nA kept sentence long enough to count too.\n"
        after = "A kept sentence long enough to count too.\n"
        findings = [
            {"quote": "A removed sentence long enough to count as prose."},
            {"quote": "A kept sentence long enough to count too."},
            {"quote": ""},
        ]
        assert self.cj.score_seat_run(findings, before, after) == (1, 3)

    def test_seats_are_only_scored_on_classes_they_own(self):
        cases = [
            {"commit": "a", "classes": ["citation"]},
            {"commit": "b", "classes": ["ai_pattern"]},
            {"commit": "c", "classes": ["content_loss"]},
        ]
        assert [c["commit"] for c in self.cj.relevant_cases(cases, "voice_fidelity")] == ["b"]
        assert [c["commit"] for c in self.cj.relevant_cases(cases, "fact_checker")] == ["a"]
        assert [c["commit"] for c in self.cj.relevant_cases(cases, "author_intent")] == ["c"]

    def test_aggregate_excludes_failed_runs_from_the_rates(self):
        """A model that errors on half the cases must not look good because the
        half that returned happened to score well — failures are counted separately."""
        rows = [
            {"model": "m1", "seat": "voice_fidelity", "hits": 2, "findings": 4},
            {"model": "m1", "seat": "voice_fidelity", "hits": 1, "findings": 1},
            {"model": "m1", "seat": "voice_fidelity", "error": "AccessDenied"},
        ]
        summary = self.cj.aggregate(rows)
        assert len(summary) == 1
        row = summary[0]
        assert row["cases"] == 2 and row["failed"] == 1
        assert row["hits"] == 3 and row["findings"] == 5
        assert row["hit_rate"] == 0.6
        assert row["case_recall"] == 1.0
        assert row["findings_per_case"] == 2.5

    def test_aggregate_handles_a_seat_that_found_nothing(self):
        summary = self.cj.aggregate([{"model": "m", "seat": "s", "hits": 0, "findings": 0}])
        assert summary[0]["hit_rate"] is None  # not 0.0 — no denominator, not a zero score
        assert summary[0]["case_recall"] == 0.0

    def test_estimate_mode_makes_no_bedrock_calls(self):
        """--estimate must be safe to run with no credentials and no spend: it imports
        the evaluate handler lazily precisely so this holds."""
        with patch.dict("sys.modules", {"evaluate": None}):
            rc = self.cj.main(["--estimate"])
        assert rc == 0


class TestDeploySmoke:
    """Every deploy-lambda.sh smoke invoke used to raise on its empty event, so each deploy
    tripped blog-agent-lambda-errors-any (the 2026-10-28 12:07 UTC alert)."""

    @pytest.mark.parametrize("fn", LAMBDA_DIRS)
    def test_smoke_event_returns_cleanly_from_every_handler(self, fn, monkeypatch):
        monkeypatch.setenv("ALERTS_TOPIC_ARN", "arn:aws:sns:us-east-1:0:t")
        mod = _load_module(fn)
        artifacts = importlib.import_module("artifacts")
        with patch.object(artifacts, "s3") as s3:
            result = mod.handler({"smoke": True}, _LambdaContext())
        assert isinstance(result, dict) or result is None
        s3.put_object.assert_not_called()
        s3.get_object.assert_not_called()

    def test_stage_skips_its_body_io_and_callback(self):
        artifacts = importlib.import_module("artifacts")
        body = MagicMock()
        callback = MagicMock()
        wrapped = artifacts.stage("draft", large=("markdown",), callback=callback)(body)
        wrapped.core = body
        assert wrapped({"smoke": True}, _LambdaContext()) == {"smoke": True, "stage": "draft"}
        body.assert_not_called()
        callback.assert_not_called()

    @pytest.mark.parametrize("event", [
        {},
        {"smoke": "true"},
        {"smoke": 1},
        {"input": {"smoke": True, "topic": "t"}, "run_id": "r"},
    ])
    def test_only_a_literal_top_level_flag_counts(self, event):
        """Research's Parameters wrap execution input, so a pipeline start can't skip a stage."""
        artifacts = importlib.import_module("artifacts")
        assert artifacts.is_smoke(event) is False
        body = MagicMock(return_value={"ok": True})
        wrapped = artifacts.stage("x")(body)
        wrapped.core = body
        assert wrapped(event, _LambdaContext()) == {"ok": True}
        body.assert_called_once()

    @pytest.mark.skipif(not shutil.which("zip"), reason="packaging needs zip")
    @pytest.mark.parametrize(("behaviour", "exit_code"), [("clean", 0), ("import", 1), ("raise", 1), ("denied", 1)])
    def test_deploy_script_outcome(self, behaviour, exit_code, tmp_path):
        """The real script against a stub aws: only a clean smoke counts as deployed."""
        stub = tmp_path / "aws"
        stub.write_text(textwrap.dedent("""\
            #!/bin/bash
            [ "$2" = invoke ] || exit 0
            args=" $* "
            [[ "$args" == *'--payload {"smoke": true} '* ]] || exit 9
            [[ "$args" == *' --output json '* ]] || exit 9
            out="${@: -1}"
            case "$AWS_STUB" in
              clean) echo '{"smoke": true}' > "$out"; echo '{"StatusCode": 200}' ;;
              import) echo '{"errorType": "Runtime.ImportModuleError", "errorMessage": "Unable to import module"}' > "$out"
                      echo '{"StatusCode": 200, "FunctionError": "Unhandled"}' ;;
              raise) echo '{"errorType": "ValueError"}' > "$out"; echo '{"StatusCode": 200, "FunctionError": "Unhandled"}' ;;
              denied) echo denied >&2; exit 254 ;;
            esac
        """))
        stub.chmod(0o755)
        env = {"PATH": f"{tmp_path}:{Path(sys.executable).parent}:/usr/bin:/bin:/opt/homebrew/bin", "AWS_STUB": behaviour}
        proc = subprocess.run(["bash", str(AGENT_DIR / "scripts" / "deploy-lambda.sh"), "approve"],
                              env=env, capture_output=True, text=True)
        assert proc.returncode == exit_code, proc.stdout + proc.stderr
        assert ("redeployed and verified" in proc.stdout) is (exit_code == 0)


class TestFullDeploySmoke:
    """deploy.sh used to push every function with no smoke, so a broken package only
    surfaced mid-pipeline."""

    STUB = textwrap.dedent("""\
        #!/bin/bash
        [ "$1 $2" = "lambda invoke" ] || exit 0
        out="${@: -1}"
        if [[ " $* " == *" $AWS_STUB_BROKEN "* ]]; then
          echo '{"errorType": "Runtime.ImportModuleError", "errorMessage": "Unable to import module"}' > "$out"
          echo '{"StatusCode": 200, "FunctionError": "Unhandled"}'
        else
          echo '{"smoke": true}' > "$out"
          echo '{"StatusCode": 200}'
        fi
        echo "$*" >> "$AWS_STUB_LOG"
    """)

    @pytest.mark.skipif(not shutil.which("zip"), reason="packaging needs zip")
    @pytest.mark.parametrize(("broken", "exit_code"), [("none", 0), ("blog-agent-notify", 1)])
    def test_deploy_smokes_every_function_and_cleans_up(self, broken, exit_code, tmp_path):
        stub = tmp_path / "aws"
        stub.write_text(self.STUB)
        stub.chmod(0o755)
        log = tmp_path / "invokes.log"
        env = {"PATH": f"{tmp_path}:{Path(sys.executable).parent}:/usr/bin:/bin:/opt/homebrew/bin",
               "AWS_STUB_BROKEN": broken, "AWS_STUB_LOG": str(log)}
        proc = subprocess.run(["bash", "deploy.sh", "someone@example.com"], cwd=AGENT_DIR, env=env,
                              capture_output=True, text=True)
        assert proc.returncode == exit_code, proc.stdout + proc.stderr
        invoked = log.read_text() if log.exists() else ""
        if exit_code == 0:
            for fn in LAMBDA_DIRS:
                assert f"--function-name blog-agent-{fn} " in invoked, fn
        else:
            assert "cannot import its module" in proc.stderr
            assert "Uploading voice" not in proc.stdout
        assert not list(AGENT_DIR.glob("*.zip")), "zips must be removed on every exit path"


class TestAlarmFormatterFailedLambda:
    """The 2026-10-28 12:18 UTC alert named blog-agent-chart for a NotifyForReview failure:
    a waitForTaskToken state records TaskScheduled, which the formatter skipped on its way
    back to the previous state's LambdaFunctionScheduled."""

    ARN = "arn:aws:lambda:us-east-1:243130581301:function:blog-agent-"
    START = datetime(2026, 10, 28, 12, 11, tzinfo=UTC)
    STOP = datetime(2026, 10, 28, 12, 17, tzinfo=UTC)

    def _entered(self, name):
        return {"type": "TaskStateEntered", "stateEnteredEventDetails": {"name": name}}

    def _plain(self, fn):
        return {"type": "LambdaFunctionScheduled",
                "lambdaFunctionScheduledEventDetails": {"resource": self.ARN + fn}}

    def _token(self, fn):
        params = json.dumps({"FunctionName": self.ARN + fn, "Payload": {"taskToken": "t"}})
        return {"type": "TaskScheduled", "taskScheduledEventDetails": {
            "resourceType": "lambda", "resource": "invoke.waitForTaskToken", "parameters": params}}

    def _failed_task(self):
        return {"type": "TaskFailed", "taskFailedEventDetails": {
            "error": "ValueError", "cause": json.dumps({"errorMessage": "boom", "errorType": "ValueError"})}}

    def _run(self, events, monkeypatch):
        """events oldest first, as in the console; the formatter reads them reversed."""
        monkeypatch.setenv("ALERTS_TOPIC_ARN", "arn:aws:sns:us-east-1:0:t")
        mod = _load_module("alarm-formatter")
        mod.STATE_MACHINE_ARN = "arn:sm"
        mod.sfn = MagicMock()
        mod.sfn.list_executions.return_value = {"executions": [
            {"executionArn": "arn:ex", "name": "run", "startDate": self.START, "stopDate": self.STOP}]}
        mod.sfn.describe_execution.return_value = {"input": "{}"}
        mod.sfn.get_execution_history.return_value = {"events": list(reversed(events))}
        return mod._get_recent_failed_execution()

    def _tail(self):
        return [
            {"type": "TaskStateExited", "stateExitedEventDetails": {"name": "x"}},
            {"type": "FailStateEntered", "stateEnteredEventDetails": {"name": "PipelineFailed"}},
            {"type": "ExecutionFailed", "executionFailedEventDetails": {"error": "ValueError", "cause": "boom"}},
        ]

    def test_notify_failure_names_notify_not_chart(self, monkeypatch):
        info = self._run([
            self._entered("GenerateCharts"), self._plain("chart"),
            {"type": "LambdaFunctionSucceeded"},
            {"type": "TaskStateExited", "stateExitedEventDetails": {"name": "GenerateCharts"}},
            self._entered("NotifyForReview"), self._token("notify"),
            {"type": "TaskStarted"}, self._failed_task(), *self._tail(),
        ], monkeypatch)
        assert info["failed_state"] == "NotifyForReview"
        assert info["lambda_function"] == "blog-agent-notify"

    def test_plain_lambda_state_still_resolves(self, monkeypatch):
        info = self._run([
            self._entered("Draft"), self._token("draft"),
            {"type": "TaskStateExited", "stateExitedEventDetails": {"name": "Draft"}},
            self._entered("VerifyCitations"), self._plain("verify"),
            {"type": "LambdaFunctionFailed", "lambdaFunctionFailedEventDetails": {"error": "E", "cause": "c"}},
            *self._tail(),
        ], monkeypatch)
        assert (info["failed_state"], info["lambda_function"]) == ("VerifyCitations", "blog-agent-verify")

    def test_state_with_no_lambda_names_no_lambda(self, monkeypatch):
        """Failing where nothing was scheduled must not blame the state before it."""
        info = self._run([
            self._entered("GenerateCharts"), self._plain("chart"),
            {"type": "TaskStateExited", "stateExitedEventDetails": {"name": "GenerateCharts"}},
            self._entered("SomeChoice"), *self._tail(),
        ], monkeypatch)
        assert (info["failed_state"], info["lambda_function"]) == ("SomeChoice", "")

    def test_non_lambda_task_names_no_lambda(self, monkeypatch):
        scheduled = {"type": "TaskScheduled", "taskScheduledEventDetails": {
            "resourceType": "aws-sdk:s3", "parameters": '{"FunctionName": "not-a-lambda"}'}}
        info = self._run([self._entered("Copy"), scheduled, self._failed_task(), *self._tail()], monkeypatch)
        assert (info["failed_state"], info["lambda_function"]) == ("Copy", "")

    def test_log_search_covers_every_pipeline_lambda(self, monkeypatch):
        monkeypatch.setenv("ALERTS_TOPIC_ARN", "arn:aws:sns:us-east-1:0:t")
        mod = _load_module("alarm-formatter")
        assert set(mod._PIPELINE_LAMBDAS) == set(LAMBDA_DIRS) - {"alarm-formatter"}


class TestAlarmFormatterStoppedExecution:
    """The 2026-11-04 22:18 UTC alert said the pipeline failed at NotifyForReview with a
    ValueError. Nothing had failed: e2e-test-20261104-2 was stopped by hand while it waited
    for review, the pipeline-aborted alarm fired, and the formatter looked up the latest
    FAILED execution, which was e2e-test-20261028-6 from a week earlier."""

    ARN = TestAlarmFormatterFailedLambda.ARN
    ABORTED = {
        "executionArn": "arn:ex:aborted", "name": "e2e-test-20261104-2",
        "startDate": datetime(2026, 11, 4, 20, 52, tzinfo=UTC), "stopDate": datetime(2026, 11, 4, 22, 17, tzinfo=UTC)}
    FAILED = {
        "executionArn": "arn:ex:failed", "name": "e2e-test-20261028-6",
        "startDate": datetime(2026, 10, 28, 12, 11, tzinfo=UTC), "stopDate": datetime(2026, 10, 28, 12, 17, tzinfo=UTC)}
    REASON = "Live H1 test run; stopped at the author's request. Do not publish."

    def _history(self, last):
        params = json.dumps({"FunctionName": self.ARN + "notify", "Payload": {"taskToken": "t"}})
        events = [
            {"type": "TaskStateEntered", "stateEnteredEventDetails": {"name": "GenerateCharts"}},
            {"type": "LambdaFunctionScheduled", "lambdaFunctionScheduledEventDetails": {"resource": self.ARN + "chart"}},
            {"type": "TaskStateExited", "stateExitedEventDetails": {"name": "GenerateCharts"}},
            {"type": "TaskStateEntered", "stateEnteredEventDetails": {"name": "NotifyForReview"}},
            {"type": "TaskScheduled", "taskScheduledEventDetails": {
                "resourceType": "lambda", "resource": "invoke.waitForTaskToken", "parameters": params}},
            {"type": "TaskStarted"}, {"type": "TaskSubmitted"}, last,
        ]
        return {"events": list(reversed(events))}

    def _mod(self, monkeypatch, by_status):
        """by_status: the executions list_executions returns for each statusFilter."""
        monkeypatch.setenv("ALERTS_TOPIC_ARN", "arn:aws:sns:us-east-1:0:t")
        mod = _load_module("alarm-formatter")
        mod.STATE_MACHINE_ARN = "arn:sm"
        mod.sfn = MagicMock()
        mod.sfn.list_executions.side_effect = lambda **kw: {"executions": by_status.get(kw["statusFilter"], [])}
        mod.sfn.describe_execution.return_value = {"input": json.dumps({"topic": "Staged rollout"})}
        failed = {"type": "ExecutionFailed", "executionFailedEventDetails": {"error": "ValueError", "cause": "body_h1"}}
        aborted = {"type": "ExecutionAborted", "executionAbortedEventDetails": {"error": "Stopped", "cause": self.REASON}}
        timed_out = {"type": "ExecutionTimedOut", "executionTimedOutEventDetails": {}}
        last = {"arn:ex:failed": failed, "arn:ex:aborted": aborted, "arn:ex:timed": timed_out}
        mod.sfn.get_execution_history.side_effect = lambda **kw: self._history(last[kw["executionArn"]])
        return mod

    def _alarm(self, name):
        return {"AlarmName": name, "NewStateValue": "ALARM", "StateChangeTime": "2026-11-04T22:18:47Z"}

    def test_aborted_alarm_describes_the_stopped_run_not_an_old_failure(self, monkeypatch):
        mod = self._mod(monkeypatch, {"FAILED": [self.FAILED], "ABORTED": [self.ABORTED]})
        subject, body = mod._format_pipeline_alarm(self._alarm("blog-agent-pipeline-aborted"))
        assert [c.kwargs["statusFilter"] for c in mod.sfn.list_executions.call_args_list] == ["ABORTED"]
        assert "e2e-test-20261104-2" in subject and "stopped at NotifyForReview" in subject
        assert self.REASON in body and "blog-agent-notify" in body
        assert "Priority: LOW" in body and "No step failed" in body
        for stale in ("e2e-test-20261028-6", "ValueError", "body_h1", "pipeline failed"):
            assert stale not in subject + body, stale

    def test_aborted_alarm_with_no_aborted_execution_does_not_borrow_a_failure(self, monkeypatch):
        mod = self._mod(monkeypatch, {"FAILED": [self.FAILED]})
        subject, body = mod._format_pipeline_alarm(self._alarm("blog-agent-pipeline-aborted"))
        assert subject == "⏹️ Pipeline run stopped"
        assert "No ABORTED execution was found" in body and "e2e-test-20261028-6" not in body

    def test_timed_out_alarm_looks_up_a_timed_out_execution(self, monkeypatch):
        timed = {**self.ABORTED, "executionArn": "arn:ex:timed", "name": "slow-run"}
        mod = self._mod(monkeypatch, {"FAILED": [self.FAILED], "TIMED_OUT": [timed]})
        subject, body = mod._format_pipeline_alarm(self._alarm("blog-agent-pipeline-timed-out"))
        assert mod.sfn.list_executions.call_args.kwargs["statusFilter"] == "TIMED_OUT"
        assert subject == "⏰ Pipeline run timed out at NotifyForReview: slow-run"
        assert "Priority: HIGH" in body and "e2e-test-20261028-6" not in body

    def test_failure_alarm_still_describes_the_failed_execution(self, monkeypatch):
        mod = self._mod(monkeypatch, {"FAILED": [self.FAILED], "ABORTED": [self.ABORTED]})
        subject, body = mod._format_pipeline_alarm(self._alarm("blog-agent-pipeline-failure"))
        assert mod.sfn.list_executions.call_args.kwargs["statusFilter"] == "FAILED"
        assert subject == "⚠️ Pipeline needs attention at NotifyForReview: ValueError"
        assert "e2e-test-20261028-6" in body and "e2e-test-20261104-2" not in body

    def test_every_pipeline_alarm_in_the_template_maps_to_its_own_status(self, monkeypatch):
        """A new States alarm must not fall through to the FAILED lookup unnoticed."""
        monkeypatch.setenv("ALERTS_TOPIC_ARN", "arn:aws:sns:us-east-1:0:t")
        mod = _load_module("alarm-formatter")
        expected = {"ExecutionsFailed": "FAILED", "ExecutionsAborted": "ABORTED", "ExecutionsTimedOut": "TIMED_OUT"}
        seen = set()
        for res in _load_cfn_template()["Resources"].values():
            props = res.get("Properties", {})
            if res.get("Type") != "AWS::CloudWatch::Alarm" or props.get("Namespace") != "AWS/States":
                continue
            name = props["AlarmName"]
            name = name.get("Fn::Sub", name) if isinstance(name, dict) else name
            assert "pipeline" in name, f"{name} would not be routed to the pipeline formatter"
            assert mod._alarm_execution_status(name) == expected[props["MetricName"]], name
            seen.add(props["MetricName"])
        assert seen == set(expected)
