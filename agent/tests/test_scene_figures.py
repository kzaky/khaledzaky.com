"""Scene figures: the lead figure of a post, planned in Draft and drawn in Chart.

On 2026-12-20 the author asked for figures worth reposting instead of "another table", and
23 were drawn by hand to replace shapes the agent had made. These are the types that let the
agent draw that kind of figure itself, and the rules that make it try one first."""

import re
import sys
from pathlib import Path
from xml.etree import ElementTree

import pytest
from test_handlers import _load_module

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "agent" / "chart"))

from renderers import explainer, icons, scenes  # noqa: E402

QUOTE = "a person should decide what happens when the checker is not sure"
BODY = f"We learned that {QUOTE}. Of 30 agents, 25 had no results, and people ignore 96% of their access."
TAIL = f"| takeaway: Failures differ. | evidence: {QUOTE}"
CONTRAST = ("contrast | The camera saw it. Who made the call? | camera;The camera;What the agent did;Which tools it used;What it said"
            " | *scales;The judge;Was that acceptable;Did it follow the rules;Was it right | close: Record it. Then judge it.;Both are needed.")
CASES = ("cases | A bruise is not a broken arm. | first-aid;A bruise;The checker is not sure.;Ask a person"
         " | *stop-sign;A broken arm;It broke a clear rule.;Block it now | close: Decide before the alarm rings.")
SHARE = "share | People ignore 96% of their access. | person;People;96%;of access never used | *robot;Agents studied;25/30;had no results"


@pytest.fixture(scope="module")
def draft():
    return _load_module("draft")


@pytest.fixture(scope="module")
def chart():
    return _load_module("chart")


def _spec(text):
    return f"<!-- DIAGRAM: {text} {TAIL} -->"


# --- drawing ------------------------------------------------------------------------

@pytest.mark.parametrize("spec", [CONTRAST, CASES, SHARE])
def test_a_scene_is_valid_signed_readable_and_marks_one_thing(chart, spec):
    reasons = []
    svg = chart._render_diagram(f"{spec} {TAIL}", reasons)
    assert svg, reasons
    ElementTree.fromstring(svg)
    assert min(float(s) for s in re.findall(r'font-size="([\d.]+)"', svg)) >= explainer.MIN_FONT
    assert svg.count('fill="var(--s2m)"') == 1
    assert ">khaledzaky.com</text>" in svg
    assert "Failures differ" not in svg


def test_the_alt_text_says_what_the_picture_says(chart):
    alt = chart._diagram_alt(f"{SHARE} {TAIL}")
    assert "People: 96% of access never used." in alt and "Agents studied: 25 of 30 had no results." in alt
    assert "?." not in chart._diagram_alt(f"{CONTRAST} {TAIL}")


@pytest.mark.parametrize("value, drawn", [("25/30", (25, 30)), ("96%", (24, 25)), ("31.7%", (8, 25)), ("50%", (5, 10)), ("100%", (10, 10))])
def test_the_shapes_match_the_number(value, drawn):
    assert scenes.share_units(value) == drawn


@pytest.mark.parametrize("value", ["99.9%", "0.4%", "40/30", "300/400", "most", "120%"])
def test_a_share_the_shapes_would_misstate_is_refused(value):
    with pytest.raises(explainer.ExplainerSpecError):
        scenes.share_units(value)


def test_two_short_sentences_get_a_line_each(chart):
    lines = re.findall(r'font-size="21"[^>]*>([^<]+)<', chart._render_diagram(CONTRAST))
    assert lines == ["The camera saw it.", "Who made the call?"]


def test_every_icon_draws_without_text_or_fixed_colours():
    for name in icons.SCENE_ICONS:
        body = icons.draw_icon(name, 0, 0)
        ElementTree.fromstring(body)
        assert "<text" not in body and not re.search(r"#[0-9a-fA-F]{3,6}", body), name


# --- planner and renderer agree --------------------------------------------------------

def test_the_planner_offers_exactly_the_icons_the_renderer_has(draft):
    assert set(draft._SCENE_ICONS) == set(icons.SCENE_ICONS)


def _words(n):
    """Ordinary wide-ish prose of exactly n characters."""
    return ("Which model made this change and who approved it when nobody was watching the run" * 2)[:n].strip()


@pytest.mark.parametrize("kind, rows, value", [("contrast", 2, ""), ("cases", 4, ""), ("share", 3, "96%")])
def test_text_at_the_planner_limits_still_fits_the_drawing(draft, chart, kind, rows, value):
    name, second, third = draft._SCENE_LIMITS[kind]
    cells = ["{icon}", _words(name), value or _words(second), _words(third)] + ([_words(third)] * 3 if kind == "contrast" else [])
    spec = " | ".join([kind, _words(draft._MAX_SCENE_TITLE), *[";".join(cells).format(icon=i) for i in ("robot", "person", "key", "bell")[:rows]]])
    assert draft._scene_problem(f"<!-- DIAGRAM: {spec} -->") == ""
    reasons = []
    assert chart._render_diagram(spec, reasons), reasons


@pytest.mark.parametrize("spec, why", [
    (CASES.replace("first-aid;A bruise", "dragon;A bruise"), "no icon"),
    (CASES.replace("Ask a person", "Ask a person " * 5), "at most"),
    (CASES.replace("A bruise is not a broken arm.", "T " * 40), "68 at most"),
    (SHARE.replace("25/30", "most"), "share like"),
    ("contrast | T | robot;A;b;c", "2 to 2"),
    (CONTRAST.replace("*scales;", "*camera;"), "same icon"),
    (CASES.replace("A bruise;", "Burnt toast;"), "belongs to another post"),
    ("venn | T | A;b | *C;d | close: x", "no closing line"),
])
def test_a_scene_that_could_not_be_drawn_is_caught_while_it_can_be_fixed(draft, spec, why):
    kept, dropped = draft._grounded_diagram_specs([("a", _spec(spec))], BODY)
    assert not kept and why in dropped[0]


# --- the lead figure comes first ---------------------------------------------------------

def _plan(draft, monkeypatch, *answers, body=BODY):
    calls, replies = [], iter(answers)
    monkeypatch.setattr(draft, "_invoke_model", lambda prompt, **_: calls.append(prompt) or next(replies))
    draft._REVIEW_FINDINGS.clear()
    return draft._insert_diagram_placeholders(f"{body}\n\nMore on that point here.\n\nThe end."), calls


def _line(spec, point="Failures differ.", at="We learned that"):
    return f"PLACEHOLDER|{at}|{_spec(spec).replace('Failures differ.', point)}"


STEPS = "steps | How it failed | One;a | *Two;b"


def test_a_good_lead_figure_needs_one_call(draft, monkeypatch):
    out, calls = _plan(draft, monkeypatch, _line(CASES))
    assert len(calls) == 1 and "DIAGRAM: cases" in out


def test_a_grid_alone_gets_one_retry_that_says_what_is_missing(draft, monkeypatch):
    out, calls = _plan(draft, monkeypatch, _line(STEPS, "Steps differ.", "More on that"), _line(CASES))
    assert len(calls) == 2 and "no type A, B or C figure" in calls[1]
    assert "DIAGRAM: cases" in out and "DIAGRAM: steps" in out


def test_the_retry_replaces_a_figure_that_makes_the_same_point(draft, monkeypatch):
    out, _ = _plan(draft, monkeypatch, _line(STEPS, at="More on that"), _line(CASES))
    assert "DIAGRAM: cases" in out and "DIAGRAM: steps" not in out


def test_a_broken_lead_figure_is_sent_back_with_the_reason(draft, monkeypatch):
    out, calls = _plan(draft, monkeypatch, _line(CASES.replace("first-aid;A bruise", "dragon;A bruise")), _line(CASES))
    assert "no icon called 'dragon'" in calls[1] and "DIAGRAM: cases" in out


def test_the_reviewer_is_told_when_there_is_no_lead_figure(draft, monkeypatch):
    out, calls = _plan(draft, monkeypatch, _line(STEPS), "")
    assert len(calls) == 2 and "DIAGRAM: steps" in out
    assert any("no lead figure" in f for f in draft._REVIEW_FINDINGS)


def test_a_short_note_with_no_figure_is_left_alone(draft, monkeypatch):
    out, calls = _plan(draft, monkeypatch, "")
    assert len(calls) == 1 and "DIAGRAM" not in out and not draft._REVIEW_FINDINGS


def test_the_lead_figure_survives_the_limit_of_three(draft, monkeypatch):
    body = BODY + "".join(f"\n\nPoint number {w} is made here." for w in ("one", "two", "three"))
    grids = "\n".join(_line(STEPS, f"Point {w}.", f"Point number {w}") for w in ("one", "two", "three"))
    out, _ = _plan(draft, monkeypatch, f"{grids}\n{_line(CASES)}", body=body)
    assert "DIAGRAM: cases" in out and out.count("DIAGRAM:") == 3


def test_the_prompt_examples_can_be_drawn(draft, chart, monkeypatch):
    _, calls = _plan(draft, monkeypatch, _line(CASES))
    for kind in ("contrast", "cases"):
        example = re.search(rf"Example: <!-- DIAGRAM: ({kind} .*?) -->", calls[0]).group(1)
        assert draft._scene_problem(f"<!-- DIAGRAM: {example} -->") == ""
        reasons = []
        assert chart._render_diagram(example, reasons), reasons


def test_a_failed_retry_keeps_the_figures_already_planned(draft, monkeypatch):
    replies = iter([_line(STEPS)])
    monkeypatch.setattr(draft, "_invoke_model", lambda *_, **__: next(replies))  # the second call raises
    draft._REVIEW_FINDINGS.clear()
    assert "DIAGRAM: steps" in draft._insert_diagram_placeholders(f"{BODY}\n\nThe end.")


def test_a_comparison_the_post_makes_itself_may_be_drawn(draft):
    spec = CASES.replace("A bruise;", "Burnt toast;")
    kept, dropped = draft._grounded_diagram_specs([("a", _spec(spec))], f"{BODY} It is burnt toast.")
    assert kept, dropped


def test_an_icon_name_is_not_a_reused_comparison(draft):
    spec = CONTRAST.replace("*scales;", "*referee;")
    kept, dropped = draft._grounded_diagram_specs([("a", _spec(spec))], BODY)
    assert kept, dropped


def test_the_second_retry_can_still_save_the_lead_figure(draft, monkeypatch):
    broken = _line(CASES.replace("A bruise;", "Burnt toast;"))
    out, calls = _plan(draft, monkeypatch, broken, broken, _line(CASES))
    assert len(calls) == 3 and "DIAGRAM: cases" in out and not any("no lead figure" in f for f in draft._REVIEW_FINDINGS)
