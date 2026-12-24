"""Discoverability review: advice for the person approving a post, never a gate.

Notify runs this once on the final draft and prints the result in the review email. It
is deterministic (no model call) and read-only: it returns lines of text, takes no
decision and never touches the draft. A failure here must cost the reviewer some advice
and nothing else, which is why callers use ``review_block`` (it swallows its own errors).

What it looks at, and why each one is here:

  * snippet     - the description is what a search result or an answer engine shows first.
                  Published ones opened with "I have been spending a lot of time..." and
                  "This is the part where I want to start with a concession".
  * grounding   - a number in the title or description that the post never states
  * TL;DR       - present, and its numbers appear in the post too
  * links       - to posts that exist, with words that say where they go
  * categories  - a new tag mints a new public page with one post on it
  * figures     - alt text a screen reader or a crawler can use ("Eval Stack" is not)
  * limits      - a post that reports measurements says what they don't show

Length is mentioned as a display fact, not a target. Google sets no character limit and
the author does not want titles rewritten to fit one.

The list of published posts comes from the site's own public feed, so it is current
without a copy to maintain and needs no AWS permission.
"""

import codecs
import html
import logging
import math
import re
import urllib.request
from collections import Counter

import gate

logger = logging.getLogger()

SITE = "https://khaledzaky.com"
FEED_URL = f"{SITE}/rss.xml"
_FEED_LIMIT = 8 * 1024 * 1024
# Notify has 128 MB and already peaks near 105 MB on a real run. Running out of memory
# kills the Lambda and no except clause catches it, so the feed (about 1 MB, most of it
# article text) is read in pieces and only this much of each post's text is kept.
_CHUNK = 32 * 1024
_TEXT_KEPT = 9000
# With their real links hidden, 28 of the 35 published posts that link to another post
# got at least one of those links back in the top three (2026-12-24).
RELATED_MIN = 0.12

# The seven categories the Draft Lambda chooses from. Older posts carry others; those
# pages stay, but a new post should not add to them (test_discover keeps this in step).
CATEGORIES = ("ai", "cloud", "security", "identity", "devops", "platform-engineering", "leadership")

_GENERIC_OPENER = re.compile(
    r"^(?:in this (?:post|article|essay)|this (?:post|article|essay|is)\b|here are my\b|i(?:'ve| have) been\b|"
    r"a (?:look|deep dive|guide) (?:at|into)\b|(?:let's|let us)\b|welcome\b)", re.IGNORECASE)
_VAGUE_ANCHOR = re.compile(
    r"^(?:here|this|link|this (?:post|article|link|page)|(?:click|read) (?:here|more|this)|more|"
    r"(?:an )?earlier post|https?://\S+)$", re.IGNORECASE)
_NUMBER = re.compile(r"(?<![\w.])\$?\d[\d,]*(?:\.\d+)?%?")
_MEASURED = re.compile(r"\b(?:I|we) (?:ran|tested|measured|planted|replayed|benchmarked|scored|sampled)\b", re.IGNORECASE)
_LIMITS = re.compile(
    r"\b(?:limit(?:s|ed|ation|ations)?|caveats?|sample|small (?:test|set|run)|not a benchmark|"
    r"doesn['\u2019]t (?:prove|show|mean)|does not (?:prove|show|mean)|can['\u2019]t (?:prove|say|tell)|"
    r"one (?:run|post|model|case)|directional|may not generalize)\b", re.IGNORECASE)
_LINK = re.compile(r"(?<!!)\[([^\]]+)\]\(([^)\s]+)[^)]*\)")
_IMAGE = re.compile(r"!\[([^\]]*)\]\(([^)\s]+)[^)]*\)")
_POST_URL = re.compile(r"^(?:https?://(?:www\.)?khaledzaky\.com)?/blog/([a-z0-9-]+)/?(?:[?#].*)?$")
_STOP = frozenset(["a", "about", "after", "all", "also", "an", "and", "any", "are", "as", "at", "be", "because", "been", "before", "being", "but", "by", "can", "do", "does", "doing", "don", "each", "even", "for", "from", "get", "gets", "had", "has", "have", "how", "i", "if", "in", "into", "is", "isn", "it", "its", "just", "like", "made", "make", "more", "most", "my", "new", "next", "no", "not", "now", "of", "on", "one", "only", "or", "other", "our", "out", "over", "own", "post", "same", "so", "some", "still", "such", "than", "that", "the", "their", "them", "then", "there", "these", "they", "this", "those", "through", "to", "two", "up", "us", "use", "used", "using", "was", "way", "we", "were", "what", "when", "where", "which", "while", "who", "why", "will", "with", "without", "would", "you", "your", "khaled", "zaky", "blog"])


def _words(text):
    return [w for w in re.findall(r"[a-z][a-z0-9]{2,}", text.lower()) if w not in _STOP]


def _plain(body):
    """Reader-visible prose: no comments, code, images or link targets."""
    body = re.sub(r"<!--.*?-->", " ", body, flags=re.DOTALL)
    body = "\n".join(line for _, line in gate._prose_lines(body))
    return _LINK.sub(r"\1", _IMAGE.sub(" ", body))


def _numbers(text):
    text = re.sub(r"^[ \t>]*\d+[.)][ \t]", "", text, flags=re.MULTILINE)  # list markers
    return {n.rstrip(",.").replace(",", "") for n in _NUMBER.findall(text)}


def _split_tldr(body):
    """(TL;DR text, the rest). A "## TL;DR" section runs to the next heading, the inline
    and blockquote forms to the next blank line."""
    m = re.search(r"^(#{1,4}[ \t]+|>?[ \t]*\**)tl;\s?dr", body, re.IGNORECASE | re.MULTILINE)
    if not m:
        return "", body
    end = re.search(r"^#{1,4}[ \t]|^---$" if m.group(1).startswith("#") else r"\n[ \t]*\n", body[m.end():], re.MULTILINE)
    stop = m.end() + end.start() if end else len(body)
    return body[m.start():stop], body[:m.start()] + body[stop:]


def parse_frontmatter(markdown):
    """title, description and categories as the site will read them."""
    front, body = gate.split_frontmatter(markdown)
    out = {"title": "", "description": "", "categories": []}
    for key in ("title", "description"):
        m = re.search(rf"^{key}:[ \t]*(.*)$", front, re.MULTILINE)
        value = m.group(1).strip() if m else ""
        if len(value) > 1 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1].replace('\\"', '"')
        out[key] = value
    m = re.search(r"^categories:[ \t]*\[(.*)\]", front, re.MULTILINE)
    if m:
        out["categories"] = [c.strip().strip("\"'") for c in m.group(1).split(",") if c.strip()]
    return out, body


# ---------------------------------------------------------------------------
# What is already published
# ---------------------------------------------------------------------------

def _parse_item(item):
    def field(tag, limit=None):
        start = item.find(f"<{tag}>")
        end = item.find(f"</{tag}>", start)
        if start < 0 or end < 0:
            return ""
        start += len(tag) + 2
        value = item[start:end if limit is None else min(end, start + limit)].strip()
        return html.unescape(value.removeprefix("<![CDATA[").removesuffix("]]>"))

    m = _POST_URL.match(field("link"))
    if not m:
        return None
    return {
        "slug": m.group(1), "title": field("title"), "description": field("description"),
        "categories": [html.unescape(c) for c in re.findall(r"<category>(.*?)</category>", item)],
        "text": re.sub(r"<[^>]*>?", " ", field("content:encoded", 2 * _TEXT_KEPT))[:_TEXT_KEPT],
    }


def parse_feed(chunks):
    """[{slug, title, description, categories, text}] from the site's RSS, read in pieces."""
    posts, buffer = [], ""
    for chunk in chunks:
        buffer += chunk
        while (end := buffer.find("</item>")) >= 0:
            start = buffer.find("<item>")
            if 0 <= start < end and (post := _parse_item(buffer[start:end])):
                posts.append(post)
            buffer = buffer[end + len("</item>"):]
    return posts


def _decoded(stream):
    """Text chunks from a byte stream, up to the size limit. A character split across two
    reads is held back by the incremental decoder."""
    decoder = codecs.getincrementaldecoder("utf-8")("replace")
    left = _FEED_LIMIT
    while left > 0 and (data := stream.read(min(_CHUNK, left))):
        left -= len(data)
        yield decoder.decode(data)


def fetch_published(timeout=5):
    """Published posts from the live feed, or [] when it can't be read."""
    try:
        with urllib.request.urlopen(FEED_URL, timeout=timeout) as resp:  # noqa: S310 - fixed https URL
            return parse_feed(_decoded(resp))
    except Exception as e:
        logger.warning("discover: feed unavailable (%s)", str(e)[:120])
        return []


def related_posts(meta, body, published, limit=3):
    """Published posts closest to this one that it doesn't link yet (tf-idf cosine)."""
    linked = {m.group(1) for _, url in _LINK.findall(body) if (m := _POST_URL.match(url))}
    if not published:
        return []

    def counts_of(p):
        return Counter(_words(f"{p['title']} {p['title']} {p['description']} {p['text']}"))

    # Two passes, one post's words in memory at a time.
    seen = Counter()
    for p in published:
        seen.update(set(counts_of(p)))

    def vector(counts):
        v = {w: (1 + math.log(n)) * math.log((1 + len(published)) / (1 + seen[w])) for w, n in counts.items() if seen[w]}
        norm = math.sqrt(sum(x * x for x in v.values())) or 1.0
        return {w: x / norm for w, x in v.items()}

    mine = vector(Counter(_words(f"{meta['title']} {meta['title']} {meta['description']} {_plain(body)}")))
    scored = []
    for p in published:
        if p["slug"] in linked:
            continue
        theirs = vector(counts_of(p))
        scored.append((sum(x * theirs.get(w, 0.0) for w, x in mine.items()), p))
    scored.sort(key=lambda s: (-s[0], s[1]["slug"]))
    return [p for score, p in scored[:limit] if score >= RELATED_MIN]


# ---------------------------------------------------------------------------
# The review
# ---------------------------------------------------------------------------

def review(markdown, published=(), ruled_out=(), slug=""):
    """Return [{"area", "note"}]. Empty means nothing to suggest.

    ``ruled_out`` names areas the author's own brief excluded ("no TL;DR", "no internal
    links"): suggesting them back would argue with him."""
    meta, body = parse_frontmatter(markdown)
    published = [p for p in published if p["slug"] != slug]  # a republished post is not its own duplicate
    text = _plain(body)
    notes = []

    def add(area, note):
        notes.append({"area": area, "note": note})

    # Snippet
    title, desc = meta["title"], meta["description"]
    if not desc:
        add("snippet", "No description. The site falls back to a generic line shared by other pages.")
    else:
        if _GENERIC_OPENER.match(desc):
            add("snippet", f'The description opens with "{" ".join(desc.split()[:6])}...". Open with what the post found or argues.')
        if len(desc) > 200:
            add("snippet", f"The description is {len(desc)} characters, and results usually show about 160. Check the main point comes first.")
        unstated = sorted(_numbers(desc) - _numbers(text) - _numbers(title))
        if unstated:
            add("grounding", f"The description gives {', '.join(unstated[:4])}, which the post doesn't state in that form.")
        for p in published:
            if p["description"] and p["description"].strip().lower() == desc.strip().lower():
                add("snippet", f'Same description as "{p["title"]}".')
    if any(p["title"].strip().lower() == title.strip().lower() for p in published):
        add("snippet", "A published post already has this title.")

    # TL;DR
    summary, rest = _split_tldr(body)
    if not summary and "tldr" not in ruled_out:
        add("tldr", "No TL;DR. Yours normally opens a post and answers its main question.")
    unstated = sorted(_numbers(_plain(summary)) - _numbers(_plain(rest)))
    if unstated:
        add("tldr", f"The TL;DR gives {', '.join(unstated[:4])}, which the rest of the post doesn't repeat in that form.")

    # Links
    slugs = {p["slug"] for p in published}
    links = _LINK.findall(re.sub(r"<!--.*?-->", "", body, flags=re.DOTALL))
    for _, url in links:
        m = _POST_URL.match(url)
        if m and slugs and m.group(1) not in slugs:
            add("links", f"Link to a post that isn't published: /blog/{m.group(1)}/")
    vague = [a for a, _ in links if _VAGUE_ANCHOR.match(a.strip())]
    if vague:
        add("links", f"Link text that doesn't say where it goes: {', '.join(repr(a[:40]) for a in vague[:4])}.")
    if "links" not in ruled_out and not any(_POST_URL.match(url) for _, url in links):
        close = related_posts(meta, body, published)
        if close:
            add("links", "No links to your other posts. Closest matches, if one fits a sentence you already have:")
            for p in close:
                add("links", f'  "{p["title"]}" {SITE}/blog/{p["slug"]}/')

    # Categories
    fresh = [c for c in meta["categories"] if c not in CATEGORIES]
    if fresh:
        add("categories", f"{', '.join(repr(c) for c in fresh)} would create or extend a page outside your usual set ({', '.join(CATEGORIES)}).")
    if not meta["categories"]:
        add("categories", "No categories, so the post appears on no category page.")

    # Figures
    thin = [alt or "(empty)" for alt, _ in _IMAGE.findall(body) if len(alt.split()) < 4]
    if thin:
        add("figures", f"Alt text too short to describe the figure: {', '.join(repr(a) for a in thin[:4])}.")

    # Limits
    if _MEASURED.search(text) and not _LIMITS.search(text):
        add("limits", "Reports your own measurements but never says what they don't show (sample, model, one run).")
    return notes


def review_block(markdown, *, slug="", preserve_source=False, ruled_out=(), seconds_left=None):
    """The email section. Never raises and never uses the last of the Lambda's time:
    advice must not stop a post reaching review."""
    if seconds_left is not None and seconds_left < 12:
        logger.warning("discover: skipped, %.1fs left", seconds_left)
        return "\n--- DISCOVERABILITY (not run; nothing else is affected) ---\n"
    try:
        published = fetch_published()
        notes = review(markdown, published, ruled_out, slug)
    except Exception as e:
        logger.warning("discover: review failed (%s)", str(e)[:160])
        return "\n--- DISCOVERABILITY (not run; nothing else is affected) ---\n"
    lines = ["\n--- DISCOVERABILITY (suggestions only; nothing was changed) ---"]
    if preserve_source:
        lines.append("  This is your submitted article. None of these were applied to it.")
    if not published:
        lines.append("  The published-post list couldn't be read, so links and duplicates weren't checked.")
    lines += [f"  {n['note']}" if n["note"].startswith("  ") else f"  \u2022 {n['area']}: {n['note']}" for n in notes[:14]]
    if not notes:
        lines.append("  Nothing to suggest.")
    return "\n".join(lines) + "\n---\n"
