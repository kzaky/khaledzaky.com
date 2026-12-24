"""The discoverability review: advice in the approval email, never a gate.

Three promises are tested here. A good post draws no advice. Each deliberate fault draws
its own. And nothing it does, including crashing, changes a draft or keeps it from the
reviewer.
"""

import io
import json
import re
import tracemalloc
from pathlib import Path

import discover
import pytest

REPO = Path(__file__).resolve().parents[2]
POSTS = sorted((REPO / "src/content/blog").glob("*.md"))

GOOD = """---
title: "Nine Retries Hid One Broken Token"
date: 2026-12-24
categories: ["identity", "cloud"]
description: "A token refresh failed on 9 of 40 calls, and the retry loop hid it for a week. How I found it, and the one alarm that would have."
---

> **TL;DR:** The refresh failed on 9 of 40 calls. Retries turned that into a slow page.

I tested the refresh path 40 times and 9 failed. That is one service in one region, a small sample.

The pattern is the one in [the halt you never tested](https://khaledzaky.com/blog/the-halt-you-never-tested/).

![Nine of forty refresh calls failed, and every failure was retried](/postimages/charts/retry-diagram-1.svg)
"""

PUBLISHED = [
    {"slug": "the-halt-you-never-tested", "title": "The Halt You Never Tested", "categories": ["ai"],
     "description": "Stopping an agent means closing every path.", "text": "halt agent credentials tools queues stop revoke"},
    {"slug": "challenges-with-mfa-adoption", "title": "Challenges with MFA Adoption", "categories": ["identity"],
     "description": "Why MFA adoption is hard.", "text": "mfa token refresh retry authentication adoption users"},
    {"slug": "what-is-cloud", "title": "What is Cloud?", "categories": ["cloud"],
     "description": "Cloud basics.", "text": "cloud servers elastic"},
]


def _areas(markdown, published=PUBLISHED, **kw):
    return {n["area"] for n in discover.review(markdown, published, **kw)}


def test_a_good_post_draws_no_advice():
    assert discover.review(GOOD, PUBLISHED) == []


_DESC = re.search(r'^description: .*$', GOOD, re.MULTILINE).group(0)


@pytest.mark.parametrize("area,old,new,says", [
    ("snippet", _DESC, 'description: ""', "No description"),
    ("snippet", "A token refresh failed", "I have been spending a lot of time on this. A token refresh failed", "opens with"),
    ("snippet", _DESC, _DESC[:-1] + " " + "More words about the same thing. " * 4 + '"', "characters"),
    ("snippet", _DESC, 'description: "Cloud basics."', "Same description as"),
    ("snippet", "Nine Retries Hid One Broken Token", "What is Cloud?", "already has this title"),
    ("grounding", "failed on 9 of 40 calls, and", "failed on 73% of calls, and", "73%"),
    ("tldr", "> **TL;DR:** The refresh failed on 9 of 40 calls. Retries turned that into a slow page.\n", "", "No TL;DR"),
    ("tldr", "**TL;DR:** The refresh failed on 9", "**TL;DR:** The refresh failed on 12", "12"),
    ("links", "/blog/the-halt-you-never-tested/", "/blog/a-post-that-never-existed/", "isn't published"),
    ("links", "[the halt you never tested]", "[here]", "doesn't say where"),
    ("categories", '["identity", "cloud"]', '["identity", "platform engineering"]', "platform engineering"),
    ("categories", '["identity", "cloud"]', "[]", "no category page"),
    ("figures", "Nine of forty refresh calls failed, and every failure was retried", "Retry Flow", "Retry Flow"),
    ("limits", "That is one service in one region, a small sample.", "It fails.", "don't show"),
])
def test_each_fault_draws_its_own_advice(area, old, new, says):
    assert old in GOOD
    notes = discover.review(GOOD.replace(old, new), PUBLISHED)
    assert any(n["area"] == area and says in n["note"] for n in notes), notes


def test_suggested_links_are_real_and_not_already_used():
    md = GOOD.replace("[the halt you never tested](https://khaledzaky.com/blog/the-halt-you-never-tested/)", "an older post")
    text = " ".join(n["note"] for n in discover.review(md, PUBLISHED))
    urls = re.findall(r"https://khaledzaky\.com/blog/([a-z0-9-]+)/", text)
    assert "challenges-with-mfa-adoption" in urls
    assert set(urls) <= {p["slug"] for p in PUBLISHED}


def test_a_republished_post_is_not_its_own_duplicate():
    own = {**PUBLISHED[0], "slug": "nine-retries", "title": "Nine Retries Hid One Broken Token"}
    assert discover.review(GOOD, [*PUBLISHED, own], slug="nine-retries") == []


def test_the_brief_can_rule_areas_out():
    md = GOOD.replace("> **TL;DR:** The refresh failed on 9 of 40 calls. Retries turned that into a slow page.\n", "")
    md = md.replace("[the halt you never tested](https://khaledzaky.com/blog/the-halt-you-never-tested/)", "an older post")
    assert _areas(md) >= {"tldr", "links"}
    assert not _areas(md, ruled_out=("tldr", "links")) & {"tldr", "links"}


def test_feed_parsing_reads_escaped_and_cdata_fields():
    xml = """<rss><channel><link>https://khaledzaky.com/</link>
<item><title>Q&amp;A: &quot;Why&quot;</title><link>https://khaledzaky.com/blog/q-and-a/</link>
<description><![CDATA[One & two]]></description><category>ai</category><category>r&amp;d</category>
<content:encoded>&lt;p&gt;Body text&lt;/p&gt;</content:encoded></item>
<item><title>Elsewhere</title><link>https://example.com/blog/x/</link></item></channel></rss>"""
    (post,) = discover.parse_feed([xml])
    assert discover.parse_feed(list(xml)) == [post], "splitting the stream must not change the result"
    assert post["slug"] == "q-and-a" and post["title"] == 'Q&A: "Why"'
    assert post["description"] == "One & two" and post["categories"] == ["ai", "r&d"]
    assert post["text"].strip() == "Body text"


# --- promises to the reviewer -------------------------------------------------

@pytest.mark.parametrize("path", POSTS, ids=lambda p: p.stem[:40])
def test_every_published_post_gets_a_bounded_review(path):
    """No published post may crash it or draw an unreadable wall of advice."""
    published = [{"slug": p.stem, "text": body, **meta} for p in POSTS
                 for meta, body in [discover.parse_frontmatter(p.read_text(encoding="utf-8"))]]
    md = path.read_text(encoding="utf-8")
    notes = discover.review(md, published, slug=path.stem)
    assert len(notes) <= 12
    assert not any("isn't published" in n["note"] for n in notes)
    assert not any(n["area"] == "grounding" for n in notes), "false alarm on a published description"


def test_a_crash_or_dead_feed_still_returns_text(monkeypatch):
    monkeypatch.setattr(discover, "fetch_published", lambda: 1 / 0)
    assert "not run" in discover.review_block(GOOD)
    monkeypatch.setattr(discover, "fetch_published", list)
    assert "couldn't be read" in discover.review_block(GOOD)


def test_feed_errors_are_swallowed(monkeypatch):
    monkeypatch.undo()  # the real function, not conftest's stub

    def refuse(*_a, **_k):
        raise OSError("no network")

    monkeypatch.setattr(discover.urllib.request, "urlopen", refuse)
    assert discover.fetch_published() == []


def test_the_feed_is_read_within_a_small_memory_budget(monkeypatch):
    """Notify peaks near 105 of its 128 MB, and running out of memory can't be caught."""
    monkeypatch.undo()
    item = ("<item><title>Post {0}</title><link>https://khaledzaky.com/blog/post-{0}/</link><description>d</description>"
            "<content:encoded>" + "caf\u00e9 token agent word{0} " * 1500 + "</content:encoded></item>")
    raw = ("<rss>" + "".join(item.format(i) for i in range(150)) + "</rss>").encode()
    assert len(raw) > 4_000_000
    monkeypatch.setattr(discover.urllib.request, "urlopen", lambda *_a, **_k: io.BytesIO(raw))
    tracemalloc.start()
    try:
        notes = discover.review_block(GOOD)
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert "suggestions only" in notes
    assert peak < 6 * 1024 * 1024, f"peak {peak / 1e6:.1f} MB"


def test_it_is_skipped_when_the_lambda_is_nearly_out_of_time(monkeypatch):
    monkeypatch.setattr(discover, "fetch_published", lambda: pytest.fail("must not start"))
    assert "not run" in discover.review_block(GOOD, seconds_left=5)


def test_submitted_articles_are_told_nothing_changed():
    assert "None of these were applied" in discover.review_block(GOOD, preserve_source=True)


def test_findings_never_reach_the_release_gate():
    """gate.py decides what blocks. It must not know this module exists."""
    assert "discover" not in (REPO / "agent/common/gate.py").read_text(encoding="utf-8")
    assert "level" not in json.dumps(discover.review(GOOD.replace(_DESC, 'description: ""'), PUBLISHED))


def test_categories_match_the_draft_taxonomy():
    source = (REPO / "agent/draft/index.py").read_text(encoding="utf-8")
    block = re.search(r"_CATEGORY_TAXONOMY = \{(.*?)\n\}", source, re.DOTALL).group(1)
    assert tuple(re.findall(r'^    "([a-z-]+)":', block, re.MULTILINE)) == discover.CATEGORIES
