"""Regression tests for the Dec 18-19 customer-agent pipeline failures.

1. Revision feedback that names a YAML frontmatter field must change that field.
2. Revision feedback is authoritative author intent: requested links stay, and
   the rubric grades against the brief plus those instructions.
3. A multiline Avoid list (charts, new citations, no summary) is honoured.
"""

import importlib.util
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

# Match the rest of the suite: handlers construct boto3 clients at import time,
# and CI does not configure a region.
_mock_boto3 = MagicMock()
sys.modules.setdefault("boto3", _mock_boto3)
sys.modules.setdefault("botocore", MagicMock())
sys.modules.setdefault("botocore.config", MagicMock())
sys.modules.setdefault("botocore.exceptions", MagicMock())

AGENT_DIR = Path(__file__).parent.parent
COMMON = AGENT_DIR / "common"
for path in (AGENT_DIR, COMMON, AGENT_DIR / "draft", AGENT_DIR / "evaluate",
             AGENT_DIR / "notify", AGENT_DIR / "ingest", AGENT_DIR / "verify"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import intent  # noqa: E402


def _load(name):
    spec = importlib.util.spec_from_file_location(
        f"lambda_{name}_rev_intent",
        str(AGENT_DIR / name / "index.py"),
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


DESCRIPTION_FEEDBACK = (
    'Replace the description in the front matter with: '
    '"Stop asking whether it\'s a bot. Ask who sent it, what it may do, '
    'and whether the customer can take that permission back."'
)

WALMART = "https://corporate.walmart.com/news/2026/10/Making-It-Possible-for-Agents-to-Shop-on-Behalf-of-Customers"
NU = "https://nu.com/en/newsroom/company/nubank-customers-can-now-use-ai-agents-to-check-their-accounts-and-prepare-online-payments"
LINK_FEEDBACK = (
    "Add these two inline links and keep them:\n"
    f"Walmart announced [a profile for each agent]({WALMART}), with a spending limit. "
    f"A large digital bank in Brazil now lets some customers [connect an agent and revoke it]({NU})."
)

AVOID_BRIEF = """Avoid:
- New citations, internal links, charts, pull quotes or statistics that are not in this brief

United blocked agents. Delta asked for the login.

End on the last question. No summary and no closing aphorism.
"""


class TestIngestMultilineAvoid:
    def setup_method(self):
        self.mod = _load("ingest")

    def test_multiline_avoid_list_is_parsed_and_removed(self):
        d, content = self.mod._split_directives(AVOID_BRIEF)
        assert "charts" in d["avoid"].lower()
        assert "new citations" in d["avoid"].lower()
        assert "Avoid:" not in content
        assert "New citations" not in content
        assert "United blocked agents" in content
        assert "No summary" in content

    def test_single_line_avoid_still_parses(self):
        d, content = self.mod._split_directives("Avoid: vendor comparisons, hype language\n\nNotes.\n")
        assert d["avoid"] == "vendor comparisons, hype language"
        assert content == "Notes."


class TestFrontmatterEdits:
    def test_replace_description_in_front_matter(self):
        edits = intent.parse_frontmatter_edits(DESCRIPTION_FEEDBACK)
        assert edits["description"].startswith("Stop asking whether it's a bot.")
        assert "permission back" in edits["description"]

    def test_title_date_and_categories(self):
        edits = intent.parse_frontmatter_edits(
            'Change the title to: "Agents at the Door"\n'
            "Set the date to 2026-12-19\n"
            'Replace the categories with: ["agent identity", "delegation"]'
        )
        assert edits["title"] == "Agents at the Door"
        assert edits["date"] == "2026-12-19"
        assert edits["categories"] == ["agent identity", "delegation"]

    def test_previous_draft_frontmatter_is_read(self):
        md = (
            '---\ntitle: "Old"\ndate: 2026-12-18\nauthor: "Khaled Zaky"\n'
            'categories: ["agent identity"]\n'
            'description: "Distinguish between malicious bots and legitimate customer agents."\n'
            "---\n\nBody.\n"
        )
        fields = intent.parse_frontmatter_fields(md)
        assert fields["date"] == "2026-12-18"
        assert fields["description"].startswith("Distinguish between")
        assert fields["categories"] == ["agent identity"]


class TestAvoidConstraints:
    def test_multiline_avoid_forbids_charts_citations_and_summary(self):
        flags = intent.author_constraints(
            "New citations, internal links, charts, pull quotes or statistics that are not in this brief",
            "End on the last question. No summary and no closing aphorism.",
        )
        assert flags["no_charts"] and flags["no_diagrams"]
        assert flags["no_new_citations"] and flags["no_internal_links"]
        assert flags["no_tldr"] and flags["end_plain"]

    def test_revision_links_override_no_new_citations(self):
        flags = intent.author_constraints(
            "New citations, charts",
            "Brief.",
            LINK_FEEDBACK,
        )
        assert flags["no_new_citations"] is False
        assert flags["no_charts"] is True

    def test_unsolicited_research_link_is_stripped(self):
        body = "See [the index](https://cequence.ai/learn/agentic) and [United](https://example.com/united)."
        out = intent.strip_unsolicited_links(body, ["https://example.com/united"])
        assert "cequence.ai" not in out
        assert "[United](https://example.com/united)" in out
        assert "the index" in out

    def test_tldr_and_chart_placeholders_are_removed(self):
        body = (
            "## TL;DR\n\nA summary the brief forbade.\n\n"
            "Opening paragraph.\n\n"
            "<!-- CHART: traffic -->\n\n"
            "<!-- DIAGRAM: comparison | a | b -->\n\n"
            "Close.\n"
        )
        out = intent.strip_forbidden_scaffolding(
            body, {"no_tldr": True, "no_charts": True, "no_diagrams": True}
        )
        assert "TL;DR" not in out
        assert "CHART:" not in out and "DIAGRAM:" not in out
        assert "Opening paragraph." in out and "Close." in out


class TestRevisionLinksAndIntent:
    def test_restore_dropped_feedback_links(self):
        body = (
            "Walmart announced a profile for each agent, with a spending limit. "
            "A large digital bank in Brazil now lets some customers connect an agent and revoke it."
        )
        out = intent.restore_feedback_links(body, LINK_FEEDBACK)
        assert f"[a profile for each agent]({WALMART})" in out
        assert f"[connect an agent and revoke it]({NU})" in out

    def test_combine_author_intent_includes_revision_notes(self):
        combined = intent.combine_author_intent("Original brief about bots.", LINK_FEEDBACK)
        assert "Original brief about bots." in combined
        assert "AUTHOR REVISION INSTRUCTIONS" in combined
        assert WALMART in combined

    def test_repair_that_drops_a_requested_link_is_detected(self):
        before = f"Walmart announced [a profile for each agent]({WALMART})."
        after = "Walmart announced a profile for each agent."
        assert intent.repair_undoes_feedback(before, after, LINK_FEEDBACK)
        assert not intent.repair_undoes_feedback(before, before, LINK_FEEDBACK)


class TestEvaluateUsesRevisionIntent:
    def setup_method(self):
        self.mod = _load("evaluate")
        self.mod._voice_refs_cache = ["Reference prose."]

    def test_author_intent_seat_receives_revision_feedback(self):
        captured = {}

        def fake_run_seat(seat, draft_body, **kw):
            if seat == "author_intent":
                captured["author_content"] = kw.get("author_content", "")
            return {"seat": seat, "score": 9, "findings": [], "model": "test"}

        markdown = (
            '---\ntitle: "T"\ndate: 2026-12-19\nauthor: "Khaled Zaky"\n'
            'categories: ["ai"]\ndescription: "A description long enough to pass the frontmatter checks and then some more words."\n'
            "---\n\nMost teams arrive at the same conclusion: identity is the control plane.\n\n"
            "## Why\n\nBind policy at the boundary.\n\n## Next\n\nProve closure.\n"
        )
        with patch.object(self.mod, "run_seat", side_effect=fake_run_seat):
            self.mod.handler(
                {
                    "title": "T",
                    "markdown": markdown,
                    "research": "notes",
                    "verification": {"details": []},
                    "author_content": "Original brief about bots. " * 8,
                    "revision_feedback": LINK_FEEDBACK,
                },
                MagicMock(aws_request_id="t"),
            )
        assert "AUTHOR REVISION INSTRUCTIONS" in captured["author_content"]
        assert WALMART in captured["author_content"]
        assert "Original brief about bots." in captured["author_content"]

    def test_repair_that_strips_a_requested_link_is_rejected(self):
        finding = {
            "quote": "Walmart announced",
            "issue": "added (not from author)",
            "fix": "remove the example",
            "blocking": True,
        }
        body = (
            f"Walmart announced [a profile for each agent]({WALMART}).\n\n"
            "## Line\n\nPerson only.\n\n## Ask\n\nFive questions.\n"
        )
        markdown = (
            '---\ntitle: "T"\ndate: 2026-12-19\nauthor: "Khaled Zaky"\n'
            'categories: ["ai"]\ndescription: "A description long enough to pass the frontmatter checks and then some more words."\n'
            f"---\n\n{body}"
        )

        def fake_run_seat(seat, draft_body, **kw):
            if seat == "fact_checker":
                return {"seat": seat, "score": 2, "findings": [finding], "model": "test"}
            return {"seat": seat, "score": 9, "findings": [], "model": "test"}

        def fake_repair(prompt, **kw):
            return prompt.split("POST BODY:\n", 1)[1].replace(
                f"[a profile for each agent]({WALMART})", "a profile for each agent"
            )

        with patch.object(self.mod, "run_seat", side_effect=fake_run_seat), \
             patch.object(self.mod, "invoke_model", side_effect=fake_repair):
            out = self.mod.handler(
                {
                    "title": "T",
                    "markdown": markdown,
                    "research": "notes",
                    "verification": {"details": []},
                    "author_content": "Original brief about bots. " * 8,
                    "revision_feedback": LINK_FEEDBACK,
                },
                MagicMock(aws_request_id="t"),
            )
        assert WALMART in out["markdown"]
        note = out["evaluation"].get("repair_note") or ""
        assert "rejected" in note


class TestNotifyIntentIncludesFeedback:
    def test_intent_prompt_carries_revision_instructions(self):
        notify = _load("notify")
        captured = {}

        def fake_invoke(prompt, **kw):
            captured["prompt"] = prompt
            return '{"score": 9, "preserved": [], "drifted": []}'

        with patch.object(notify, "invoke_model", side_effect=fake_invoke):
            notify._check_author_intent("Original brief about bots. " * 8, "Draft body.", LINK_FEEDBACK)
        assert "AUTHOR REVISION INSTRUCTIONS" in captured["prompt"]
        assert WALMART in captured["prompt"]
        assert "requested additions are not drift" in captured["prompt"]

    def test_url_diff_treats_feedback_links_as_author_supplied(self):
        notify = _load("notify")
        removed, added = notify._end_to_end_url_diff(
            "See [United](https://example.com/united).",
            f"See [United](https://example.com/united), [Walmart]({WALMART}) "
            f"and [Nubank]({NU}).",
            LINK_FEEDBACK,
        )
        assert WALMART not in added and NU not in added
        assert removed == []


class TestDraftRevisionFrontmatter:
    def test_revision_handler_applies_requested_description(self, monkeypatch):
        draft = _load("draft")
        monkeypatch.setenv("VOICE_PROFILE_OPTIONAL", "1")
        previous = (
            '---\ntitle: "Your Customer Sent an Agent. Your Website Called It a Bot."\n'
            "date: 2026-12-19\nauthor: \"Khaled Zaky\"\ncategories: [\"agent identity\"]\n"
            'description: "Distinguish between malicious bots and legitimate customer agents. '
            'Learn why blocking all automation creates security gaps and how to implement tiered consent based on actual risk."\n'
            "draft: true\n---\n\n"
            + ("Opening paragraph about agents and bots on a customer website. " * 40)
            + "\n\n## Speed bumps\n\n"
            + ("MFA and bot detection assumed automation meant attack. " * 40)
            + "\n\n## Ask\n\nWhat do our terms say?\n"
        )
        revised_body = (
            ("Opening paragraph about agents and bots on a customer website. " * 40)
            + "\n\n## Speed bumps\n\n"
            + ("MFA and bot detection assumed automation meant attack. " * 40)
            + "\n\n## Ask\n\nWhat do our terms say?\n"
        )

        with patch.object(draft, "_load_voice_profile", return_value="Write plainly."), \
             patch.object(draft, "_thinking_plan", return_value="Keep the post."), \
             patch.object(draft, "_invoke_draft_with_backoff", return_value=(revised_body, "test")), \
             patch.object(draft, "_audit_structure", side_effect=lambda body, **kw: body), \
             patch.object(draft, "_restore_placeholders", side_effect=lambda new, prev: new), \
             patch.object(draft, "_audit_citations", side_effect=lambda body, research: body), \
             patch.object(draft, "_audit_voice_profile", side_effect=lambda body, profile, feedback="": body), \
             patch.object(draft, "_generate_description", return_value="Generated description that should not replace a requested one because it is long enough."), \
             patch.object(draft, "_infer_categories", side_effect=lambda title, body, cats: cats or ["ai"]):
            ctx = MagicMock(aws_request_id="t")
            ctx.get_remaining_time_in_millis.return_value = 600_000
            out = draft.handler(
                {
                    "topic": "agents",
                    "research": "notes",
                    "author_content": "Original brief about bots. " * 8,
                    "previous_draft": previous,
                    "feedback": DESCRIPTION_FEEDBACK,
                    "suggested_title": "Your Customer Sent an Agent. Your Website Called It a Bot.",
                    "suggested_description": (
                        "Distinguish between malicious bots and legitimate customer agents. "
                        "Learn why blocking all automation creates security gaps and how to implement tiered consent based on actual risk."
                    ),
                    "categories": ["agent identity"],
                },
                ctx,
            )
        assert "Stop asking whether it's a bot." in out["description"]
        assert "creates security gaps" not in out["description"]
        assert 'description: "Stop asking whether it\'s a bot.' in out["markdown"]
        assert "date: 2026-12-19" in out["markdown"]


@pytest.mark.parametrize("feedback, charts_off, diagrams_off", [
    ("Do not add any charts or diagrams.", True, True),
    ("Don't include a diagram.", True, True),
    ("Add one sentence. No new charts.", True, True),
    ("Remove the chart. Keep the rest.", True, True),
    ("Add a chart for the 13% figure.", False, True),
    ("Keep the chart, but do not add links.", False, True),
    ("Please add a diagram of the flow.", True, False),
    ("I do not like the intro, add a chart.", False, True),
    ("Do not add links, charts or diagrams.", True, True),
    ("Keep it short, no chart.", True, True),
])
def test_feedback_that_refuses_a_figure_is_not_read_as_asking_for_one(feedback, charts_off, diagrams_off):
    flags = intent.author_constraints("charts and diagrams", "", feedback)
    assert (flags["no_charts"], flags["no_diagrams"]) == (charts_off, diagrams_off)


class TestRevisionKeepsChartPaths:
    """A revision may move or drop a figure, never rename its file (2026-12-23 run)."""

    OLD = "ten-ai-engineers-joined-judes-design-studio"
    NEW = "ten-ai-engineers-passed-every-check"

    def _prev(self):
        return (
            "Intro.\n\n"
            f"![Three kinds of done](/postimages/charts/{self.OLD}-diagram-1.svg)\n\n"
            "## Numbers\n\n"
            f"![Where the time goes](/postimages/charts/{self.OLD}-chart-1.svg)\n"
        )

    def test_renamed_paths_map_back_to_rendered_files(self):
        draft = _load("draft")
        new = (
            "## The catch\n\n"
            f"![Three kinds of done](/postimages/charts/{self.NEW}-diagram-1.svg)\n\n"
            f"![Where the time goes](/postimages/charts/{self.NEW}-chart-1.svg)\n"
        )
        out = draft._pin_chart_images(new, self._prev())
        assert f"{self.OLD}-diagram-1.svg" in out
        assert f"{self.OLD}-chart-1.svg" in out
        assert self.NEW not in out

    def test_moved_and_dropped_figures_are_left_alone(self):
        draft = _load("draft")
        new = f"## Moved\n\n![Where the time goes](/postimages/charts/{self.OLD}-chart-1.svg)\n"
        assert draft._pin_chart_images(new, self._prev()) == new

    def test_unknown_figure_is_not_invented(self):
        draft = _load("draft")
        new = f"![New](/postimages/charts/{self.NEW}-diagram-7.svg)\n"
        assert draft._pin_chart_images(new, self._prev()) == new

    def test_no_previous_figures_is_a_no_op(self):
        draft = _load("draft")
        new = f"![A](/postimages/charts/{self.NEW}-diagram-1.svg)\n"
        assert draft._pin_chart_images(new, "Just text.") == new

    def test_handler_pins_paths_in_revision_mode(self):
        import inspect
        draft = _load("draft")
        src = inspect.getsource(draft.handler)
        assert "_pin_chart_images(post_body, draft_body_for_revision)" in src
        assert src.index("_pin_chart_images(") < src.index("_strip_review_comments(post_body)")


class TestChartSelfHealAfterTitleChange:
    def test_reconstructs_figures_under_their_old_names_when_stored(self, monkeypatch):
        monkeypatch.syspath_prepend(str(AGENT_DIR / "chart"))
        chart = _load("chart")
        monkeypatch.setattr(chart, "DRAFTS_BUCKET", "bucket")
        stored = {"charts/2026-12-23-old-title-diagram-1.svg"}

        def head_object(Bucket, Key):
            if Key not in stored:
                raise Exception("404")
            return {}
        monkeypatch.setattr(chart.s3, "head_object", head_object)
        md = (
            "---\ntitle: x\n---\n\nText.\n\n"
            "![D](/postimages/charts/old-title-diagram-1.svg)\n\n"
            "![Ghost](/postimages/charts/old-title-diagram-9.svg)\n"
        )
        out = chart.handler({"markdown": md, "slug": "new-title", "date": "2026-12-23",
                             "title": "New title"}, MagicMock())
        names = {c["filename"] for c in out["charts"]}
        assert "old-title-diagram-1.svg" in names
        assert "old-title-diagram-9.svg" not in names
