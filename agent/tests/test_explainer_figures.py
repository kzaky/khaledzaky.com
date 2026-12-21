"""Explainer figures: the takeaway check in Draft, and the three phone-first layouts.

On 2026-12-18 the agent drew a figure titled "Agent Arrives as Attacker" for a post that
argues a customer's agent is not an attacker, and the figures that did explain the post were
made by hand (e01c254, 92794ce). These specs are those hand-made figures."""

import re
import sys
from pathlib import Path
from xml.etree import ElementTree

import pytest
from test_handlers import _load_module

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "agent" / "chart"))

from renderers import explainer, metrics  # noqa: E402

POST = ROOT / "src/content/blog/your-customer-sent-an-agent-your-website-called-it-a-bot.md"

STEPS = (
    "steps | "
    "How a hijacked agent got past the passkey check | "
    "The agent opens the flight page;Hidden text says: change the recovery email first. | "
    "It tries to change the email;It has no passkey, so the site blocks it. | "
    "*It adds its own passkey;The site only checks that someone is signed in.;The hole | "
    "It tries again;The site accepts the new passkey. Email changed. | "
    "fix: Ask for an existing passkey before adding a new one. | "
    "better: Give the agent its own permission that can't touch account settings. | "
    "note: Scripted agent, one fictional airline site. It shows what the controls allow, not how often real agents misbehave.")
SCORECARD = (
    "scorecard | "
    "Five ways to let an AI agent in. Only one did the job safely. | "
    "context: Hidden text told the agent to change the recovery email. Whoever controls it can take over the account. | "
    "cols: Flight;Recovery email | "
    "Signed in, no extra check;The agent acts as the customer;yes:Booked;no:Changed | "
    "Passkey check;The agent can add its own passkey;yes:Booked;no:Changed | "
    "Stricter passkey check;Adding one needs an existing one, and nobody was there to approve;no:Not booked;yes:Safe | "
    "Stricter, but always approved;The customer says yes to every prompt without reading it;yes:Booked;no:Changed | "
    '*"Send my agent" permission;$400 limit, one hour, no account changes;yes:Booked;yes:Safe | '
    "note: Scripted agent, one fictional airline site. It shows what the controls allow, not how often real agents misbehave.")
PATHS = (
    "paths | "
    "Four ways an AI agent reaches your site. One looks just like your customer. | "
    "heads: How the agent gets in;What your site sees | "
    "robot>window;Reads your public pages;No login needed;A visitor,;not signed in | "
    "*robot-as-person>person;Drives a customer's browser;Already signed in as them;Your customer.;Hard to tell apart | "
    "robot-as-person>person-in-cloud;Runs a browser in the cloud;Signs in with the password;Your customer,;from the cloud | "
    "robot>robot-with-permission;Uses an API for agents;Has its own limits;An agent you;can cancel")
DRAW = {"steps": explainer.render_steps_diagram, "scorecard": explainer.render_scorecard_diagram,
        "paths": explainer.render_paths_diagram}


def _draw(spec):
    kind, *fields = [p.strip() for p in spec.split("|")]
    return DRAW[kind](fields)


def _words(svg):
    return " ".join(re.findall(r">([^<>]+)</text>", svg))


@pytest.fixture(scope="module")
def draft():
    return _load_module("draft")


@pytest.fixture(scope="module")
def chart():
    return _load_module("chart")


# --- layouts ----------------------------------------------------------------------

@pytest.mark.parametrize("spec", [STEPS, SCORECARD, PATHS])
def test_layout_is_valid_readable_and_marks_one_thing(spec):
    svg = _draw(spec)
    ElementTree.fromstring(svg)
    assert min(float(s) for s in re.findall(r'font-size="([\d.]+)"', svg)) >= explainer.MIN_FONT
    assert 'viewBox="0 0 480 ' in svg
    assert svg.count('fill="var(--s2m)"') == 1


def test_every_label_survives_the_drawing():
    svg = _words(_draw(STEPS)).replace("&apos;", "'").replace("&#39;", "'")
    for text in ("The agent opens the flight page", "It adds its own passkey", "The hole",
                 "Ask for an existing passkey before adding a new one."):
        assert text in svg


@pytest.mark.parametrize("spec, why", [
    ("steps | T | " + " | ".join(f"Step {i}" for i in range(7)), "2 to 6"),
    ("steps | T | *One | *Two", "one"),
    ("steps | T | One | Two | note: " + "far too much text to fit " * 20, "too long"),
    ("scorecard | T | cols: A | One;d;maybe:X | Two;d;no:Y", "yes"),
    ("paths | T | heads: A;B | dragon>window;a;b;c;d | robot>window;a;b;c;d", "dragon"),
])
def test_a_spec_that_cannot_be_drawn_well_is_refused_with_a_reason(spec, why):
    with pytest.raises(explainer.ExplainerSpecError, match=why):
        _draw(spec)


def test_letter_widths_cover_the_characters_figures_use():
    assert metrics.text_width("iiii", 10, "regular") < metrics.text_width("WWWW", 10, "regular")
    assert all(len(w) == len(metrics.CHARS) for w in metrics.WIDTHS.values())


# --- chart stage --------------------------------------------------------------------

def test_planning_fields_reach_the_alt_text_and_never_the_drawing(chart):
    spec = STEPS + " | takeaway: Anyone signed in could add a passkey. | evidence: SHOULD NOT SHOW"
    svg = chart._render_diagram(spec)
    assert "Anyone signed in could" not in _words(svg) and "SHOULD NOT SHOW" not in svg
    alt = chart._diagram_alt(spec)
    assert "Anyone signed in could add a passkey" in alt and "It adds its own passkey" in alt
    assert "SHOULD NOT SHOW" not in alt and not re.search(r"[\[\]\n]", alt)


def test_a_spec_without_a_takeaway_still_renders(chart):
    old = "comparison | Before | After | a:b"
    assert "<svg" in chart._render_diagram(old)
    assert chart._diagram_alt(old) == "Before"


def test_the_reviewer_is_told_why_a_figure_was_not_drawn(chart):
    reasons = []
    assert chart._render_diagram("scorecard | T | cols: A | One;d;maybe:X | Two;d;no:Y", reasons) is None
    assert "yes" in reasons[0]


# --- takeaway check -------------------------------------------------------------------

QUOTE = "requiring a passkey to change the recovery email, but not to add a new passkey"
BODY = f"The lesson is that {QUOTE}, still fails. The limit was $400 for one hour, says the [W3C](https://w3.org)."


def _check(draft, tail, head="steps | How it failed | One;a | *Two;b", body=BODY):
    return draft._grounded_diagram_specs([("anchor", f"<!-- DIAGRAM: {head} {tail} -->")], body)


def test_a_grounded_figure_is_kept_without_its_evidence(draft):
    kept, dropped = _check(draft, f"| takeaway: Anyone signed in could add a passkey. | evidence: {QUOTE}")
    assert not dropped
    assert "takeaway: Anyone" in kept[0][1] and "evidence" not in kept[0][1]


@pytest.mark.parametrize("tail, why", [
    ("", "no takeaway"),
    (f"| takeaway: {'word ' * 26} | evidence: {QUOTE}", "26 words"),
    ("| takeaway: A point.", "no evidence"),
    ("| takeaway: A point. | evidence: the passkey", "no evidence"),
    ("| takeaway: A point. | evidence: agents are attackers and every bank should block them", "not in the post"),
    (f"| takeaway: It fails 73% of the time. | evidence: {QUOTE}", "73%"),
])
def test_an_ungrounded_figure_is_dropped_with_a_reason(draft, tail, why):
    kept, dropped = _check(draft, tail)
    assert not kept and why in dropped[0]


def test_numbers_and_names_the_post_uses_are_allowed(draft):
    kept, dropped = _check(draft, f"| note: $400, 1 hour, W3C | takeaway: A point. | evidence: {QUOTE}")
    assert kept, dropped


@pytest.mark.parametrize("end", ["-->", "--!>"])
def test_a_quote_from_a_hidden_comment_is_not_evidence(draft, end):
    kept, dropped = _check(draft, f"| takeaway: A point. | evidence: {QUOTE}", body=f"Text. <!-- {QUOTE} {end} More.")
    assert not kept and "not in the post" in dropped[0]


def test_the_same_point_is_not_drawn_twice(draft):
    spec = f"<!-- DIAGRAM: steps | T | One | Two | takeaway: A point. | evidence: {QUOTE} -->"
    kept, dropped = draft._grounded_diagram_specs([("a", spec), ("b", spec)], BODY)
    assert len(kept) == 1 and "same point" in dropped[0]


def test_the_hand_made_figures_pass_against_the_live_post(draft):
    body = POST.read_text(encoding="utf-8").split("---", 2)[2]
    quote = next(" ".join(p.split()[:12]) for p in body.split("\n\n") if len(p.split()) > 30 and p[0].isalpha())
    for spec in (STEPS, SCORECARD, PATHS):
        kept, dropped = draft._grounded_diagram_specs(
            [("a", f"<!-- DIAGRAM: {spec} | takeaway: A point. | evidence: {quote} -->")], body)
        assert kept, dropped


def test_the_prompt_example_can_be_drawn(draft, chart, monkeypatch):
    """The model copies the example, so the example must itself be a figure that works."""
    seen = []
    monkeypatch.setattr(draft, "_invoke_model", lambda prompt, **_: seen.append(prompt) or "NONE")
    draft._insert_diagram_placeholders(BODY)
    example = re.search(r"Example: <!-- DIAGRAM: (steps .*?) -->", seen[0]).group(1)
    reasons = []
    assert chart._render_diagram(example, reasons), reasons
    assert seen[0].index("STEP 1") < seen[0].index("DIAGRAM TYPES")


def test_a_label_that_does_not_fit_is_left_out_and_the_figure_is_kept():
    svg = _words(_draw("steps | T | One;a | *Credentials revoked across every system we have;b;The step that most teams always skip"))
    assert "every system we have" in svg.replace("  ", " ") or "we have" in svg
    assert "always skip" not in svg
