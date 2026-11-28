"""Tests for orch.hooks.quick_implement: the orch-quick-implement skill loading
deletes the session's grilling marker, lifting the edit guard (ADR-0006)."""
from __future__ import annotations

import json
import os

import pytest

from orch.hooks import quick_implement


def skill_event(skill, session="s1"):
    """A PostToolUse payload of a Skill call."""
    fields = {"hook_event_name": "PostToolUse", "tool_name": "Skill", "cwd": "/repo",
              "tool_input": {"skill": skill}}
    if session is not None:
        fields["session_id"] = session
    return json.dumps(fields)


def marker(tmp_path, kind="grilling", session="s1"):
    """The <kind> marker of <session> in tmp_path, written."""
    path = tmp_path / ("orchestrator-%s-%s" % (kind, session))
    path.write_text("")
    return path


@pytest.mark.parametrize("skill", ["orchestrator:orch-quick-implement", "orch-quick-implement"])
def test_the_quick_implement_skill_deletes_the_session_s_grilling_marker(tmp_path, skill):
    grilling = marker(tmp_path)

    assert quick_implement.main(skill_event(skill), {"TMPDIR": str(tmp_path)}) == ("", "", 0)
    assert not grilling.exists()


def test_it_leaves_the_planning_marker_alone(tmp_path):
    planning = marker(tmp_path, "planning")

    quick_implement.main(skill_event("orchestrator:orch-quick-implement"),
                         {"TMPDIR": str(tmp_path)})

    assert planning.exists()


def test_another_skill_leaves_the_marker_alone(tmp_path):
    grilling = marker(tmp_path)

    assert quick_implement.main(skill_event("mattpocock-skills:tdd"),
                                {"TMPDIR": str(tmp_path)}) == ("", "", 0)
    assert grilling.exists()


def test_the_old_unprefixed_quick_implement_name_is_ignored(tmp_path):
    grilling = marker(tmp_path)

    quick_implement.main(skill_event("orchestrator:quick-implement"), {"TMPDIR": str(tmp_path)})

    assert grilling.exists()


def test_no_marker_for_the_session_is_no_failure(tmp_path):
    assert quick_implement.main(skill_event("orchestrator:orch-quick-implement"),
                                {"TMPDIR": str(tmp_path)}) == ("", "", 0)


def test_with_no_session_id_no_marker_is_removed(tmp_path):
    keyless = marker(tmp_path, session="")

    assert quick_implement.main(skill_event("orchestrator:orch-quick-implement", session=None),
                                {"TMPDIR": str(tmp_path)}) == ("", "", 0)
    assert keyless.exists()


def test_a_read_of_the_installed_skill_file_leaves_the_marker(tmp_path):
    # The Read lift is gone (ADR-0025): the guard does not arm on Junie.
    grilling = marker(tmp_path, session="r1")
    read = json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Read", "session_id": "r1",
                       "tool_input": {"file_path": "/p/skills/orch-quick-implement/SKILL.md"}})

    assert quick_implement.main(read, {"TMPDIR": str(tmp_path)}) == ("", "", 0)
    assert grilling.exists()


@pytest.mark.skipif(os.geteuid() == 0, reason="root deletes in any directory")
def test_a_failed_deletion_exits_1_naming_the_marker(tmp_path):
    grilling = marker(tmp_path)
    tmp_path.chmod(0o500)
    try:
        out, err, status = quick_implement.main(skill_event("orchestrator:orch-quick-implement"),
                                                {"TMPDIR": str(tmp_path)})
    finally:
        tmp_path.chmod(0o700)

    assert (out, status, str(grilling) in err) == ("", 1, True)


@pytest.mark.parametrize("text", ["not json", "[1,2]"])
def test_a_payload_that_is_no_object_fails_open(tmp_path, text):
    assert quick_implement.main(text, {"TMPDIR": str(tmp_path)}) == ("", "", 0)
