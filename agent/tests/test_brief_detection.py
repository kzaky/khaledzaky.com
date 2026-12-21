"""A Markdown brief is notes to write from, not a finished article to publish.

2026-12-20 (run 909e2310): a brief with ## headings, Markdown links and bold directives
was preserved verbatim, so its Goal, Avoid list and section plan came back as the post,
and "New citations, statistics or charts" under Avoid removed the scorecard it specified.
"""

import importlib.util
import re
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

AGENT = Path(__file__).parent.parent
POSTS = AGENT.parent / "src" / "content" / "blog"
sys.path.insert(0, str(AGENT / "common"))

import intent  # noqa: E402


def _load(name):
    with patch.dict(sys.modules, {"boto3": MagicMock(), "botocore": MagicMock(),
                                  "botocore.config": MagicMock(), "botocore.exceptions": MagicMock()}):
        spec = importlib.util.spec_from_file_location(f"{name}_brief_test", AGENT / name / "index.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def ingest():
    return _load("ingest")


@pytest.fixture(scope="module")
def draft():
    return _load("draft")


LINKS = "See [one](https://a.example/x), [two](https://b.example/y) and [three](https://c.example/z).\n\n"
AVOID = "- Any reference to my employer\n- New citations, statistics or charts that are not in this brief\n"
BRIEF = (
    "# Does Your Suite Catch a Bug?\n\n"
    "**Categories:** ai evals, agent reliability\n\n"
    "**Goal:** Show that a green suite is not evidence.\n\n"
    "**Avoid:**\n\n" + AVOID + "\n"
    "## Thesis\n\nA passing suite tells you the checks ran.\n\n"
    "## Measured results\n\n| F1 | TL;DR and a chart added | No. The seat noted the chart |\n\n" + LINKS
    + "## Section plan\n\n### 1. Six faults (FIGURE: scorecard)\n\n" + "word " * 900
    + "\n\nEnd on the last item. No summary and no closing aphorism.\n\n"
    "## Visual concept\n\nA scorecard with one row per fault.\n"
)


def test_bold_directives_are_read_and_removed(ingest):
    d, content = ingest._split_directives(BRIEF)
    assert d["categories"] == ["ai evals", "agent reliability"]
    assert d["goal"] == "Show that a green suite is not evidence."
    assert "charts that are not in this brief" in d["avoid"]
    assert "Goal:" not in content and "**Avoid" not in content
    assert "## Thesis" in content


def test_bold_label_in_an_article_stays_prose(ingest):
    article = "# Title\n\nOpening paragraph.\n\n**Goal:** what I wanted from the test.\n\n**Avoid:** guessing.\n"
    d, content = ingest._split_directives(article)
    assert d["goal"] == "" and d["avoid"] == ""
    assert content == article.strip()


def test_markdown_brief_is_not_a_finished_article(ingest, draft):
    _, content = ingest._split_directives(BRIEF)
    assert draft._detect_finished_source(content) is False


def test_plain_text_brief_with_markdown_links_is_a_brief(draft):
    text = "THESIS\n\nOne claim.\n\n" + LINKS + "SECTION PLAN\n\n" + "word " * 900
    assert draft._detect_finished_source(text) is False


def test_one_planning_word_or_frontmatter_is_still_an_article(draft):
    article = "## Thesis\n\n" + LINKS + "## Results\n\n" + "word " * 900 + "\n\n## What next\n"
    assert draft._detect_finished_source(article) is True
    with_fm = '---\ntitle: "T"\ndate: 2026-12-20\n---\n\n' + article + "\n## Cold open\n\nText.\n"
    assert draft._detect_finished_source(with_fm) is True


def test_no_published_post_reads_as_a_brief():
    posts = list(POSTS.glob("*.md"))
    assert posts
    assert [p.name for p in posts if intent.is_brief(re.sub(r"(?s)\A---\n.*?\n---\n", "", p.read_text()))] == []


def test_requested_figure_survives_a_ban_on_new_charts(ingest):
    d, content = ingest._split_directives(BRIEF)
    flags = intent.author_constraints(d["avoid"], content)
    assert flags["no_diagrams"] is False
    assert flags["no_charts"] is True
    assert flags["no_tldr"] and flags["end_plain"]


def test_naming_diagrams_in_avoid_still_forbids_them():
    assert intent.author_constraints("charts and diagrams", "## Visual concept\n\nA scorecard.")["no_diagrams"] is True


@pytest.mark.parametrize("text", [
    "Blocked: No. The seat noted the chart.",
    "| F1 | No | a chart was added |",
    "No closing aphorism.\n\n## Visual concept (one diagram)",
])
def test_no_does_not_reach_across_a_sentence_cell_or_heading(text):
    flags = intent.author_constraints("", text)
    assert flags["no_charts"] is False and flags["no_diagrams"] is False


@pytest.mark.parametrize("text", ["Please use no charts.", "Write it without any\ncharts at all."])
def test_plain_ban_still_works(text):
    assert intent.author_constraints("", text)["no_charts"] is True


def test_prompt_names_only_what_is_forbidden(draft):
    rule = draft._scaffolding_rule({"no_tldr": True, "no_charts": True, "no_diagrams": False})
    assert "charts" in rule and "TL;DR" in rule and "diagrams" not in rule
    assert draft._scaffolding_rule({}) == ""
