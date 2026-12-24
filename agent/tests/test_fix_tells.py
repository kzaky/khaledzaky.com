"""Draft rewords AI-sounding paragraphs itself instead of only warning about them.

The model proposes, common/gate.py decides. These tests play a careless or hostile model:
whatever it returns, facts, links and paragraphs that were not flagged must survive.
"""

import importlib.util
import json
import re
import sys
import time
from pathlib import Path
from unittest.mock import MagicMock

import pytest

for _name in ("boto3", "botocore", "botocore.config", "botocore.exceptions"):
    sys.modules.setdefault(_name, MagicMock())

AGENT = Path(__file__).resolve().parent.parent
POSTS = AGENT.parent / "src" / "content" / "blog"
sys.path[:0] = [str(AGENT), str(AGENT / "common")]

import gate  # noqa: E402

FACTORY = "ten-ai-engineers-passed-every-check-a-fake-meeting-found-what-they-missed"


@pytest.fixture
def draft():
    spec = importlib.util.spec_from_file_location("draft_fix_tells", AGENT / "draft" / "index.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _model(draft, monkeypatch, *replies, review=None):
    prompts = []
    queue = list(replies)

    def fake(prompt, **kw):
        if kw.get("label") == "review_rewordings":
            assert kw["model_id"] == draft.DRAFT_MODEL_ID != draft.MODEL_ID
            if review is not None:
                return review
            return json.dumps({"verdicts": [{"id": i, "keep": True} for i in range(prompt.count("] WAS: "))]})
        prompts.append(prompt)
        reply = queue.pop(0) if queue else {"edits": []}
        return reply if isinstance(reply, str) else json.dumps(reply)

    monkeypatch.setattr(draft, "_invoke_model", fake)
    return prompts


BEATS = """## One

The gate runs on every merge, and it takes a few minutes. The agents are ready. The habit isn't yet.

Nothing here should ever change, because it was never flagged as a problem by anything.

## Two

We looked at the queue for 12 days. The work is done. The proof is missing.

I read [the report](https://x.example/r) twice before I believed it. Tests passed. Users left.
"""


# --- detection ---------------------------------------------------------------

def test_the_post_a_reader_called_agent_written_is_now_caught():
    body = gate.split_frontmatter((POSTS / f"{FACTORY}.md").read_text())[1]
    if "The habit isn't yet." not in body:
        pytest.skip("the published post has since been edited")
    assert any("The habit isn't yet." in t["text"] for t in gate.tell_paragraphs(body))
    assert any("two short sentences" in f for f in gate.slop_findings(body))


def test_two_beat_rule_never_fires_on_the_authors_pre_agent_posts():
    seen = 0
    for p in POSTS.glob("*.md"):
        fm, body = gate.split_frontmatter(p.read_text())
        if re.search(r"date:\s*\"?(\d{4}-\d\d-\d\d)", fm).group(1) < "2026-02-21":
            seen += 1
            assert not [t for t in gate.tell_paragraphs(body) if any("two short" in i for i in t["issues"])], p.name
            assert gate.strip_chat_residue(body) == (body, []), p.name
    assert seen >= 15


def test_speech_is_not_a_slogan():
    assert gate.two_beat_ending('I asked Jude. "For sure." It shipped.') == ""
    assert gate.two_beat_ending("Did it hold? Was it enough?") == ""
    assert gate.two_beat_ending("The work is done. The proof is missing.")


def test_paragraphs_exclude_code_tables_lists_headings_and_figures():
    body = "# H\n\nProse one.\n\n```\nA b. C d.\n\nE f. G h.\n```\n\n- item one. item two.\n\n| a | b |\n\n> quote\n\n![x](/y.svg)\n\n<!-- CHART: z -->\n\nProse two."
    assert [t for _, _, t in gate.prose_paragraphs(body)] == ["Prose one.", "Prose two."]


# --- the guard ---------------------------------------------------------------

OLD = "The review took 21 minutes on [Stripe](https://stripe.dev/x), and **Jude** said \"not really\" about `main`. It holds. It isn't proven."
GOOD = "The review took 21 minutes on [Stripe](https://stripe.dev/x), and **Jude** said \"not really\" about `main`, which holds but isn't proven."


def test_a_faithful_rewording_is_accepted():
    assert gate.reword_problem(OLD, GOOD) is None


def test_a_possessive_is_the_same_name():
    before = "Much of it began as Jude's asks from her tools. It is ready. The habit isn't yet."
    assert gate.reword_problem(before, "Much of it began as Jude's asks from her tools, and it is ready, but the habit isn't yet.") is None
    assert "name" in gate.reword_problem(before, "Much of it began as her asks from her tools, and it is ready, but the habit isn't yet.")


@pytest.mark.parametrize("bad,why", [
    (GOOD.replace("21", "20"), "numbers"),
    (GOOD.replace("https://stripe.dev/x", "https://evil.example"), "links"),
    (GOOD.replace("[Stripe](https://stripe.dev/x)", "Stripe"), "links"),
    (GOOD.replace("not really", "yes"), "quotes"),
    (GOOD.replace("`main`", "`prod`"), "code"),
    (GOOD.replace("**Jude**", "Jude"), "bold"),
    (GOOD.replace("on [Stripe]", "at Google on [Stripe]"), "name"),
    (GOOD.replace("isn't proven", "is proven"), "caveat"),
    (GOOD.replace("which holds", "which doesn't hold"), "negation"),
    (GOOD.replace("which holds", "which always holds"), "strong"),
    (GOOD.replace("which holds", "which I think holds"), "first-person"),
    (GOOD.replace("which holds but", "which holds because it"), "cause"),
    (GOOD.replace("which holds but", "as it holds but"), "cause"),
    (GOOD.replace(", which", " \u2014 which"), "dash"),
    (GOOD + " <script>x</script>", "markup"),
    (GOOD + "\n\nAnother paragraph.", "single"),
    ("## " + GOOD, "single"),
    (GOOD + " " + "And more words follow here to pad it out. " * 6, "length"),
    (OLD, "two short"),
    ("", "single"),
])
def test_an_unfaithful_rewording_is_refused(bad, why):
    problem = gate.reword_problem(OLD, bad)
    assert problem and why in problem, problem


# --- the pass ----------------------------------------------------------------

def test_flagged_paragraphs_are_fixed_and_the_rest_is_byte_identical(draft, monkeypatch):
    _model(draft, monkeypatch, {"edits": [
        {"id": 0, "text": "The gate runs on every merge, and it takes a few minutes. The agents are ready, but the habit isn't."},
        {"id": 1, "text": "We looked at the queue for 12 days, and the work is done while the proof is missing."},
        {"id": 2, "text": "I read [the report](https://x.example/r) twice before I believed it, and while tests passed, users left."}]})
    out = draft._fix_tells(BEATS)
    assert not gate.tell_paragraphs(out)
    assert "Nothing here should ever change, because it was never flagged as a problem by anything." in out
    assert [ln for ln in out.split("\n") if ln.startswith("#")] == ["## One", "## Two"]
    assert out.count("\n") == BEATS.count("\n")
    assert len(draft._STYLE_EDITS) == 3 and draft._STYLE_EDITS[1]["before"].startswith("We looked")


def test_a_refused_rewording_is_retried_with_the_reason_then_left_alone(draft, monkeypatch):
    bad = {"edits": [{"id": 1, "text": "We looked at the queue for 14 days, and the work is done while the proof is missing."}]}
    prompts = _model(draft, monkeypatch, bad, bad)
    assert draft._fix_tells(BEATS) == BEATS
    assert "REFUSED: changes the numbers" in prompts[1] and len(prompts) == 2
    assert any("could not be reworded safely" in f for f in draft._REVIEW_FINDINGS)
    assert draft._STYLE_EDITS == []


@pytest.mark.parametrize("reply", [
    "not json", "{", "[]", '{"edits": "x"}', '{"edits": [1, null, {"id": "0", "text": "x"}, {"id": 99, "text": "x"}, {"id": true, "text": "x"}, {"id": 0}]}',
    '{"edits": [{"id": -1, "text": "x"}]}'])
def test_a_malformed_reply_changes_nothing(draft, monkeypatch, reply):
    _model(draft, monkeypatch, reply, reply)
    assert draft._fix_tells(BEATS) == BEATS


def test_a_model_failure_keeps_the_draft(draft, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("throttled")
    monkeypatch.setattr(draft, "_invoke_model", boom)
    assert draft._fix_tells(BEATS) == BEATS
    assert draft._trim_analogies(BEATS * 3) == BEATS * 3


def test_wording_the_author_asked_for_in_his_notes_is_kept(draft, monkeypatch):
    prompts = _model(draft, monkeypatch)
    draft._fix_tells(BEATS, feedback="Change section two to: The work is done. The proof is missing. Keep the rest.")
    assert "PARAGRAPH: We looked at the queue" not in prompts[0]
    assert any("as you wrote it" in f for f in draft._REVIEW_FINDINGS)


@pytest.mark.parametrize("review", ["not json", "{}", '{"verdicts": [{"id": 1, "keep": false, "why": "run-on"}]}',
                                    '{"verdicts": [{"id": 0, "keep": "yes"}, {"id": 1, "keep": true}, {"id": 1, "keep": false}]}'])
def test_a_rewording_needs_a_clear_yes_from_the_second_reader(draft, monkeypatch, review):
    edit = {"edits": [{"id": 1, "text": "We looked at the queue for 12 days, and the work is done while the proof is missing."}]}
    _model(draft, monkeypatch, edit, edit, review=review)
    assert draft._fix_tells(BEATS) == BEATS and draft._STYLE_EDITS == []


CONTRAST = "The question isn't what the check does. It's what happens after it fires."


def test_the_contrast_is_a_tell_from_the_third_in_a_post():
    para = CONTRAST + " We log every one of them for later review by the team."
    filler = "\n\nPlain prose about the way the system runs from day to day.\n\n"
    assert not gate.tell_paragraphs(filler.join([para] * 2))
    assert len(gate.tell_paragraphs(filler.join([para] * 3))) == 3


@pytest.mark.parametrize("text", [
    "It isn't in the numbers. We checked.", "The rule does not only apply to agents, it applies to people.",
    "I haven't tested these yet, but they are worth a look.", "The deploy is not live, but it will be tomorrow."])
def test_ordinary_negatives_are_not_contrasts(text):
    assert gate.contrasts(text) == 0


# Real rewordings from the first run over 26 published posts, each one worse than the original.
@pytest.mark.parametrize("before,after,why", [
    ("That isn't risk-based governance. It's a blunt instrument.", "That isn't risk-based governance, it's a blunt instrument.", "comma"),
    ("The question isn't what the check does. The question is what happens after it fires.",
     "The question isn't what the check does but what happens after it fires.", "contrast"),
    ("The layer you skip isn't the one that slows you down. It's the one that stops you later.",
     "The layer you skip isn't the one that slows you down, although it is the one that stops you later.", "condition"),
    ("Risk can't be an afterthought. It's the routing key.", "Risk can't be an afterthought when it's the routing key.", "condition"),
    ("If you can't, you don't have governance. **You have hope.**",
     "If you can't, you don't have governance and what you have instead is this: **You have hope.**", "length"),
    ("This is supervision over time. **Not a checklist.**", "This is supervision over time: **Not a checklist.**", "colon"),
])
def test_the_misses_from_the_first_run_are_refused(before, after, why):
    problem = gate.reword_problem(before, after, dropping_reversal=True)
    assert problem and why in problem, problem


def test_saying_the_point_directly_is_accepted():
    assert gate.reword_problem(CONTRAST, "What matters is what happens after the check fires.", dropping_reversal=True) is None


# --- analogies ---------------------------------------------------------------

ANALOGY = """## How the factory works

A software factory is a production line where requests move through stations.

The fix was live but off, so the padlock was on the door and the key was still in a drawer.

Tickets move from planning to review, and each station leaves a record for the next.

Labels act as a switchboard that shows where each ticket is.

The last step checks the running system after every release goes out.

![A staircase of gates](/a.svg)

Every company climbs the staircase one step at a time as the stakes rise.
"""


def test_an_extra_analogy_is_reworded_literally(draft, monkeypatch):
    _model(draft, monkeypatch, {"main": "production line", "extras": [
        {"analogy": "padlock and key", "words": ["padlock", "key"], "edits": [
            {"id": 1, "text": "The fix was live but off, and it still needed one real booking to switch on."}]}]})
    out = draft._trim_analogies(ANALOGY)
    assert "padlock" not in out and "one real booking" in out and "production line" in out


@pytest.mark.parametrize("extra,kwargs", [
    # a figure draws it
    ({"analogy": "staircase", "words": ["staircase", "climbs"], "edits": [{"id": 5, "text": "Every company adds gates one at a time as the stakes rise."}]}, {}),
    # the author asked for it
    ({"analogy": "switchboard", "words": ["switchboard", "ticket"], "edits": [{"id": 3, "text": "Labels show where each one is."}]}, {"author_analogies": "a switchboard"}),
    # another paragraph still uses it
    ({"analogy": "stations", "words": ["station", "production"], "edits": [{"id": 0, "text": "A software factory is a production line where requests move in order."}]}, {}),
    # the rewording kept it
    ({"analogy": "switchboard", "words": ["switchboard", "ticket"], "edits": [{"id": 3, "text": "Labels are a switchboard showing where each ticket is."}]}, {}),
    # one borrowed word is an idiom, and idioms are his voice
    ({"analogy": "switchboard", "words": ["switchboard"], "edits": [{"id": 3, "text": "Labels show where each ticket is."}]}, {}),
    # nothing to check it by
    ({"analogy": "switchboard", "words": [], "edits": [{"id": 3, "text": "Labels show where each ticket is."}]}, {}),
    ("junk", {}),
])
def test_an_analogy_the_post_still_needs_is_kept(draft, monkeypatch, extra, kwargs):
    _model(draft, monkeypatch, {"main": "production line", "extras": [extra]})
    assert draft._trim_analogies(ANALOGY, **kwargs) == ANALOGY


# --- chat leftovers ----------------------------------------------------------

def test_chat_assistant_leftovers_are_removed():
    text = ("Here's the revised draft:\n\n# Title\n\nStripe ships daily.:contentReference[oaicite:3]{index=3} See [a](https://a.example/p?utm_source=chatgpt.com).\n\n"
            "Also [b](https://b.example/?x=1&utm_source=openai&y=2) \u301012\u2020source\u3011.\n\nWant me to tighten the intro?")
    out, notes = gate.strip_chat_residue(text)
    assert out == "# Title\n\nStripe ships daily. See [a](https://a.example/p).\n\nAlso [b](https://b.example/?x=1&y=2)." and len(notes) == 4


@pytest.mark.parametrize("text", [
    "Intro.\n\nLet me know if you would like to hear more, she said.\n\nThe end.",
    "Here's the thing I learned.\n\nMiddle.\n\nEnd.",
    "Intro.\n\nMiddle.\n\nWhat would you want me to build next?",
    "Intro.\n\n```\nutm_source=chatgpt.com :contentReference[oaicite:1]\n```\n\nThe tag `?utm_source=chatgpt.com` shows up in logs.",
    "", "One line."])
def test_the_authors_own_words_are_not_mistaken_for_leftovers(text):
    assert gate.strip_chat_residue(text) == (text, [])


@pytest.mark.parametrize("hostile", [
    "\ue200cite\ue202turn" + "0000\ue202turn" * 4000, "\ue200cite\ue202turn0" + "000\ue202turn0" * 4000,
    "cite" + "turn0" * 8000, "Sure, " + "a " * 20000, "[" * 4000, "\u3010" * 8000, '"' * 8000, "A. " * 8000])
def test_a_crafted_paste_cannot_hang_the_pipeline(hostile):
    start = time.perf_counter()
    text = f"{hostile}\n\nMiddle.\n\nEnd."
    gate.strip_chat_residue(text)
    gate.tell_paragraphs(text)
    gate.reword_problem(hostile, hostile + "x")
    assert time.perf_counter() - start < 3


def test_private_use_citation_tokens_are_removed():
    assert gate.strip_chat_residue("Fact \ue200cite\ue202turn0search1\ue202turn2news3\ue201.")[0] == "Fact."


# --- wiring ------------------------------------------------------------------

def test_a_pasted_finished_article_is_fixed_and_an_explicit_preserve_flag_is_not(draft):
    src = (AGENT / "draft" / "index.py").read_text()
    at = src.index("post_body = _fix_tells(post_body, feedback=_notes)")
    block = src[src.rindex("    # An explicit preserve_source flag", 0, at):at]
    assert 'if preserve_source and preserve_reason == "explicit flag":' in block
    assert src.index("_gate.strip_chat_residue(author_content)") < src.index("_detect_finished_source(author_content)\n        preserve_reason")


def test_the_review_email_shows_every_change():
    import notify.index as n
    edit = {"why": "two short sentences", "before": "It works. It holds.", "after": "It works and it holds."}
    report = {"preserve_source": True, "source_differences": [], "review_findings": [], "blockers": [], "style_edits": [edit]}
    src = "See [a](https://a.example/?utm_source=chatgpt.com)."
    block = n._fidelity_block(report, src, "It works and it holds. See [a](https://a.example/).")
    assert "was: It works. It holds." in block and "now: It works and it holds." in block
    assert "preserved intact" not in block and "DO NOT APPROVE" not in block


def test_the_second_reader_is_told_that_losing_the_punch_is_the_point(draft, monkeypatch):
    seen = []
    monkeypatch.setattr(draft, "_invoke_model", lambda p, **k: seen.append(p) or "{}")
    draft._review_rewordings({(0, 1): ("It works. It holds.", "It works and it holds.", "why")})
    assert "never a reason to turn it down" in seen[0]


# --- second round (2026-12-24): what the first scrub traded or never saw ---

@pytest.mark.parametrize("after", [
    "Human oversight is a routing problem, not a checkbox.",
    "Human oversight is a routing problem rather than a checkbox."])
def test_one_contrast_may_not_be_traded_for_another(after):
    before = "Human oversight is not a checkbox. It is a routing problem."
    problem = gate.reword_problem(before, after, dropping_reversal=True, fixing_contrast=True)
    assert problem and "contrast" in problem
    assert gate.reword_problem(before, "Human oversight is a routing problem.", dropping_reversal=True, fixing_contrast=True) is None


def test_a_fix_for_something_else_may_not_add_a_contrast():
    before = "The work is done. The proof is missing from the report."
    assert "contrast" in gate.reword_problem(before, "The work is done rather than the proof in the report.")


FILL = "\n\nPlain prose about the way the system runs from day to day.\n\n"


def test_tails_bold_punchlines_and_signposts_are_found_at_their_thresholds():
    tail = "Observability is a control for the platform team, not a feature."
    assert not gate.tell_paragraphs(FILL.join([tail] * 3)) and len(gate.tell_paragraphs(FILL.join([tail] * 4))) == 4
    punch = "If nobody owns the action, there is no governance here. **You have hope.**"
    assert not gate.tell_paragraphs(punch) and len(gate.tell_paragraphs(FILL.join([punch] * 2))) == 2
    for s in ("That distinction matters more than it sounds.", "There's one more result worth sitting with, for a reason.",
              "It works for a week, and then something subtle happens."):
        assert gate.tell_paragraphs(s), s


def test_a_bold_punchline_may_lose_its_bold_but_a_bold_term_may_not():
    assert gate.reword_problem("Without an owner there is no governance. **You have hope.**",
                               "Without an owner there is no governance and you have hope.") is None
    assert "bold" in gate.reword_problem("The **closure** step is last. It holds.", "The closure step is last and it holds.")


def test_the_new_rules_never_fire_on_the_authors_pre_agent_posts():
    for p in POSTS.glob("*.md"):
        fm, body = gate.split_frontmatter(p.read_text())
        if re.search(r"date:\s*\"?(\d{4}-\d\d-\d\d)", fm).group(1) < "2026-02-21":
            found = [i for t in gate.tell_paragraphs(body) for i in t["issues"]]
            assert not [i for i in found if "tail" in i or "punchline" in i or "announces" in i], p.name


@pytest.mark.parametrize("before,after", [
    ("The bank plans a March release. That timeline is a target, not a guaranteed launch.", "The bank plans a March release."),
    ("The figures are debated, so treat this as a heuristic, not a settled measurement.", "The figures are debated, so treat this as a heuristic."),
    ("Both are directional vendor figures, not controlled studies.", "Both are directional vendor figures."),
    ("ID-JAG is an active IETF draft, not a published RFC.", "ID-JAG is an active IETF draft."),
    ("That's my inference, not a legal conclusion.", "That's my inference."),
    ("I haven't tested these yet, and they need work.", "They need work.")])
def test_a_caveat_is_never_cut(before, after):
    assert gate.caveats(after) < gate.caveats(before)
    assert gate.reword_problem(before, after, dropping_reversal=True, fixing_contrast=True)
    assert not gate._tails(before)
