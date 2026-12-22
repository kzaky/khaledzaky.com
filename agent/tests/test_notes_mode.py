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
