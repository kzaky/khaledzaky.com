"""Regression tests for the 2026-12-22 model upgrade test run (e2e-test-20261222-1).

Short notes came back as a stub, the planner never saw the end of the notes, the repair pass
deleted a table row the author had asked for, and a seat quoted a review note as the post.
"""

import importlib.util
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.modules.setdefault("boto3", MagicMock())
sys.modules.setdefault("botocore", MagicMock())
sys.modules.setdefault("botocore.config", MagicMock())
sys.modules.setdefault("botocore.exceptions", MagicMock())

AGENT_DIR = Path(__file__).parent.parent
for path in (AGENT_DIR, AGENT_DIR / "common"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))


def _load(name):
    spec = importlib.util.spec_from_file_location(f"lambda_{name}_notes", str(AGENT_DIR / name / "index.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


NOTES = ("I run three checks in order before an agent gets production access. " * 12
         + "Compare a pilot with a production agent on who approves actions. Cite one public source.")

TABLE_POST = """Intro paragraph about agents and the checks they need before production.

## Pilot vs. production

| | Pilot | Production |
|---|---|---|
| Who approves actions | Nobody per action | A named human |
| What a mistake costs | A wrong answer | Changed state |

## Next steps

Write the list, issue the credential, and run the undo before the agent does any work at all.
"""


def _run_draft(draft, author_content, avoid=""):
    seen = {}

    def generate(prompt, system=None):
        seen.update(prompt=prompt, system=system)
        return "## One\n\nBody.\n\n## Two\n\nBody.\n", "test"

    keep = {"side_effect": lambda body, *a, **kw: body}
    with patch.object(draft, "_load_voice_profile", return_value="Write plainly."), \
         patch.object(draft, "_thinking_plan", return_value="plan"), \
         patch.object(draft, "_invoke_draft_with_backoff", side_effect=generate), \
         patch.object(draft, "_audit_structure", **keep), patch.object(draft, "_insert_chart_placeholders", **keep), \
         patch.object(draft, "_insert_diagram_placeholders", **keep), patch.object(draft, "_audit_citations", **keep), \
         patch.object(draft, "_audit_voice_profile", **keep), patch.object(draft, "_audit_annotations", **keep), \
         patch.object(draft, "_generate_description", return_value="A description."), \
         patch.object(draft, "_infer_categories", return_value=["ai"]):
        ctx = MagicMock(aws_request_id="t")
        ctx.get_remaining_time_in_millis.return_value = 600_000
        draft.handler({"topic": "agents", "research": "notes", "author_content": author_content, "avoid": avoid,
                       "suggested_title": "Agents", "suggested_description": "d", "categories": ["ai"]}, ctx)
    return seen


def test_short_notes_are_developed_not_copy_edited():
    seen = _run_draft(_load("draft"), NOTES)
    assert "ghostwriter" in seen["system"] and NOTES in seen["prompt"]
    assert "±15%" not in seen["prompt"]
    assert "Never give him an experience" in seen["prompt"]


def test_a_long_draft_is_still_copy_edited():
    seen = _run_draft(_load("draft"), "The author wrote this whole paragraph himself. " * 80)
    assert "copy editor" in seen["system"] and "±15%" in seen["prompt"]


def test_notes_that_forbid_citations_keep_the_strict_prompt():
    seen = _run_draft(_load("draft"), NOTES, avoid="new citations")
    assert "NEW CITATIONS ARE FORBIDDEN" in seen["prompt"]


def test_planner_sees_the_end_of_the_notes():
    draft = _load("draft")
    with patch.object(draft, "invoke_with_thinking", return_value="plan") as call:
        draft._thinking_plan("agents", NOTES, research="r")
    assert len(NOTES) > 600 and "who approves actions. Cite one public source." in call.call_args.args[0]


def test_repair_that_deletes_a_table_row_is_rejected():
    ev = _load("evaluate")
    cut = TABLE_POST.replace("| Who approves actions | Nobody per action | A named human |\n", "")
    with patch.object(ev, "invoke_model", return_value=cut):
        kept, reason = ev.repair(TABLE_POST, [{"quote": "A named human", "issue": "x", "fix": "y"}], author_content=NOTES)
    assert kept == TABLE_POST and reason


def test_repair_sees_what_the_author_asked_for():
    ev = _load("evaluate")
    with patch.object(ev, "invoke_model", return_value=TABLE_POST) as call:
        ev.repair(TABLE_POST, [{"quote": "q", "issue": "x", "fix": "y"}], author_content=NOTES)
    assert "who approves actions" in call.call_args.args[0]


def test_seats_judge_the_post_without_review_notes():
    ev = _load("evaluate")
    note = "<!-- ⚡ INSIGHT: This stacks two vendors agreeing with you. -->\n"
    md = "---\ntitle: T\n---\n\nFirst line.\n" + note + "<!-- DIAGRAM: steps | A -->\nLast line.\n"
    body = ev._reader_body(md)
    assert "stacks two vendors" not in body
    assert "First line." in body and "Last line." in body and "DIAGRAM" in body


# --- Review fixes (adversarial review of #120) ------------------------------------------------

import intent  # noqa: E402

ESSAY = (Path(__file__).parent / "fixtures" / "finished_essay_short.md").read_text()

BULLET_NOTES = """Agent credentials, notes for a post

- API keys outlive the task they were issued for
- agents pick their own path at run time, so permissions must cover the worst path
- short-lived, task-scoped tokens: a leak is worth little
- cost: the token issuer is on the critical path, slow issuer means slow agent
- the task definition is the real control, the token only enforces it
- compare static keys vs short-lived tokens on blast radius, audit question, operational cost
- cite one public source on workload identity
- end on what identity engineers already know
"""


def _words(n, sentence="Agents need credentials that expire on their own"):
    """n words as one-sentence paragraphs: prose-like, but not finished paragraphs."""
    base = sentence.split()
    out, paras = [], []
    while len(out) < n:
        take = min(len(base), n - len(out))
        out.extend(base[:take])
        paras.append(" ".join(base[:take]) + ".")
    return "\n\n".join(paras)


def test_a_short_finished_essay_is_copy_edited_not_developed():
    assert 350 < len(ESSAY.split()) < 400
    assert intent.reads_as_finished_prose(ESSAY) and not intent.is_notes(ESSAY)
    seen = _run_draft(_load("draft"), ESSAY)
    assert "copy editor" in seen["system"] and "±15%" in seen["prompt"]
    assert "700 to 1,200 words" not in seen["prompt"]


def test_short_bullet_notes_are_developed():
    assert 60 < len(BULLET_NOTES.split()) < 200
    assert intent.is_notes(BULLET_NOTES)
    seen = _run_draft(_load("draft"), BULLET_NOTES)
    assert "ghostwriter" in seen["system"]


def test_mixed_intro_plus_bullets_is_notes():
    mixed = ESSAY.split("\n\n")[0] + "\n\n" + BULLET_NOTES
    assert intent.is_notes(mixed)


def test_an_essay_with_one_short_list_is_still_finished():
    paras = ESSAY.split("\n\n")
    with_list = "\n\n".join(paras[:3] + ["- scoped to one task\n- valid for minutes"] + paras[3:])
    assert intent.reads_as_finished_prose(with_list) and not intent.is_notes(with_list)


def test_prose_that_asks_for_a_post_is_notes():
    request = ESSAY.replace("None of this is new to identity engineers. What is new is how quickly agents make the "
                            "old shortcuts expensive.", "The post should end on workload identity.")
    assert len(request.split()) < 400 and intent.is_notes(request)


def test_notes_cutoff_is_400_words():
    assert intent.is_notes(_words(399))
    assert not intent.is_notes(_words(401))


def test_an_outline_between_400_and_800_words_is_still_notes():
    outline = "\n".join(f"- point {i} about agents and credentials and scope" for i in range(75))
    assert 400 < len(outline.split()) < 800 and intent.is_notes(outline)
    assert not intent.is_notes(outline + "\n" + "- one more point here" * 80)  # 800+ words: copy-edit


def test_notes_prompt_bans_impersonal_stances():
    seen = _run_draft(_load("draft"), NOTES)
    p = seen["prompt"]
    assert "however impersonally it is worded" in p
    assert "must not add a recommendation" in p and "a prediction, or a position the notes don't state" in p
    assert "either a fact cited from the research or left out" in p
    # The old wording invited advice he never gave.
    assert "how to do it, what goes wrong" not in p and "where it stops working" not in p


def _seat_prompt(ev, notes_mode):
    captured = {}

    def fake(prompt, **kw):
        captured["prompt"] = prompt
        return '{"score": 9, "findings": []}'

    with patch.object(ev, "invoke_model", side_effect=fake):
        ev.run_seat("author_intent", "Body.", author_content=NOTES, notes_mode=notes_mode)
    return captured["prompt"]


def test_intent_seat_is_told_the_mode_and_new_stances_are_additions():
    ev = _load("evaluate")
    notes = _seat_prompt(ev, True)
    assert "NOTES MODE" in notes and "Explaining one of his points" in notes
    assert "IS an addition, however impersonally it" in notes
    edit = _seat_prompt(ev, False)
    assert "COPY-EDIT MODE" in edit and "NOTES MODE" not in edit


def _run_evaluate(ev, author_content, run_seat):
    md = "---\ntitle: T\n---\n\n## A\n\nBody. Teams should rotate keys weekly.\n"
    with patch.object(ev, "run_seat", side_effect=run_seat), \
         patch.object(ev, "_load_voice_references", return_value=[]):
        return ev.handler({"markdown": md, "author_content": author_content}, MagicMock(aws_request_id="t"))


def test_evaluate_passes_the_routing_result_to_the_seats():
    ev = _load("evaluate")
    for content, expected in ((BULLET_NOTES, True), (ESSAY, False)):
        modes = set()

        def seat(name, body, notes_mode=False, modes=modes, **kw):
            modes.add(notes_mode)
            return {"score": 9, "findings": []}

        out = _run_evaluate(ev, content, seat)
        assert modes == {expected} and out["evaluation"]["notes_mode"] is expected


def test_rejected_repair_names_the_fixes_that_did_not_land():
    ev = _load("evaluate")
    block = {"quote": "Teams should rotate keys weekly.", "issue": "stance not in notes", "fix": "cut", "blocking": True}

    def seat(name, body, **kw):
        return {"score": 9, "findings": [block] if name == "author_intent" else []}

    with patch.object(ev, "repair", return_value=("x", "table rows 4 -> 3")), \
         patch.object(ev.gate, "analyze", return_value=[]):
        out = _run_evaluate(ev, BULLET_NOTES, seat)
    note = out["evaluation"]["repair_note"]
    assert "table rows 4 -> 3" in note and "1 fix(es) not applied" in note and "rotate keys weekly" in note


def test_notify_intent_check_uses_the_same_rule():
    notify = _load("notify")
    for content, marker in ((BULLET_NOTES, "short notes"), (ESSAY, "his own draft")):
        with patch.object(notify, "invoke_model", return_value='{"score": 9, "preserved": [], "drifted": []}') as call:
            notify._check_author_intent(content, "---\ntitle: T\n---\nBody.")
        prompt = call.call_args.args[0]
        assert marker in prompt
    assert "IS drift, however impersonally worded" not in prompt  # essay prompt has no notes allowance


def test_draft_lifts_emoji_review_notes_out_of_the_post():
    draft = _load("draft")
    body = ("First para.\n<!-- ⚡ INSIGHT: weak paragraph -->\nSecond para.\n"
            "<!-- 🔍 ENTITY CHECK: \"Acme\" — not found in research -->\nThird para. <!-- ⚡️ INSIGHT: inline -->\n"
            "Fourth.\n<!-- CHART: keep me -->\n")
    clean, notes = draft._strip_review_comments(body)
    assert "INSIGHT" not in clean and "ENTITY" not in clean
    assert "Third para.\nFourth." in clean and "<!-- CHART: keep me -->" in clean
    assert len(notes) == 3 and any("Acme" in n for n in notes)


def test_draft_source_check_counts_emoji_notes_left_in_the_post():
    draft = _load("draft")
    problems = draft._validate_against_source("Para.", "Para.\n<!-- 🔍 ENTITY CHECK: \"Acme\" -->\n")
    assert any("review annotation" in p for p in problems)


def test_unclosed_annotation_does_not_swallow_the_prose_after_it():
    ev = _load("evaluate")
    md = ("---\ntitle: T\n---\n\nFirst line.\n<!-- ⚡ INSIGHT: never closed\n\nSecond paragraph stays.\n"
          "<!-- DIAGRAM: steps | A -->\nLast line.\n")
    body = ev._reader_body(md)
    assert "never closed" not in body
    assert "Second paragraph stays." in body and "DIAGRAM" in body and "Last line." in body


def test_multiline_closed_annotation_is_still_removed():
    ev = _load("evaluate")
    md = "---\ntitle: T\n---\n\nA.\n<!-- 🔍 ENTITY CHECK: \"X\"\nverify before publishing -->\nB.\n"
    body = ev._reader_body(md)
    assert "ENTITY" not in body and "verify before" not in body and "A." in body and "B." in body
