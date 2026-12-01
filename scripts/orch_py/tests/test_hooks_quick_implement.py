"""Tests for orch.hooks.quick_implement: the orch-quick-implement skill loading
deletes the session's grilling marker, lifting the edit guard (ADR-0006)."""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from conftest import hook_marker, skill_event
from orch.hooks import quick_implement


def marker(hook_env, kind="grilling", session="s1"):
    """The <kind> marker of <session> in <hook_env>'s TMPDIR, written."""
    path = hook_marker(hook_env["TMPDIR"], kind, session)
    path.write_text("")
    return path


@pytest.mark.parametrize("skill", ["orchestrator:orch-quick-implement", "orch-quick-implement"])
def test_the_quick_implement_skill_deletes_the_session_s_grilling_marker(hook_env, skill):
    grilling = marker(hook_env)

    assert quick_implement.main(skill_event(skill, "s1"), hook_env) == ("", "", 0)
    assert not grilling.exists()


def test_it_leaves_the_planning_marker_alone(hook_env):
    planning = marker(hook_env, "planning")

    quick_implement.main(skill_event("orchestrator:orch-quick-implement", "s1"), hook_env)

    assert planning.exists()


def test_another_skill_leaves_the_marker_alone(hook_env):
    grilling = marker(hook_env)

    assert quick_implement.main(skill_event("mattpocock-skills:tdd", "s1"), hook_env) \
        == ("", "", 0)
    assert grilling.exists()


def test_the_old_unprefixed_quick_implement_name_is_ignored(hook_env):
    grilling = marker(hook_env)

    quick_implement.main(skill_event("orchestrator:quick-implement", "s1"), hook_env)

    assert grilling.exists()


def test_no_marker_for_the_session_is_no_failure(hook_env):
    assert quick_implement.main(skill_event("orchestrator:orch-quick-implement", "s1"),
                                hook_env) == ("", "", 0)


def test_with_no_session_id_no_marker_is_removed(hook_env):
    keyless = marker(hook_env, session="")

    assert quick_implement.main(skill_event("orchestrator:orch-quick-implement", None),
                                hook_env) == ("", "", 0)
    assert keyless.exists()


def test_a_read_of_the_installed_skill_file_leaves_the_marker(hook_env):
    # The Read lift is gone (ADR-0025): the guard does not arm on Junie.
    grilling = marker(hook_env, session="r1")
    read = json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Read", "session_id": "r1",
                       "tool_input": {"file_path": "/p/skills/orch-quick-implement/SKILL.md"}})

    assert quick_implement.main(read, hook_env) == ("", "", 0)
    assert grilling.exists()


@pytest.mark.skipif(os.geteuid() == 0, reason="root deletes in any directory")
def test_a_failed_deletion_exits_1_naming_the_marker(hook_env):
    grilling = marker(hook_env)
    Path(hook_env["TMPDIR"]).chmod(0o500)
    try:
        out, err, status = quick_implement.main(
            skill_event("orchestrator:orch-quick-implement", "s1"), hook_env)
    finally:
        Path(hook_env["TMPDIR"]).chmod(0o700)

    assert (out, status, str(grilling) in err) == ("", 1, True)


@pytest.mark.parametrize("text", ["not json", "[1,2]"])
def test_a_payload_that_is_no_object_fails_open(hook_env, text):
    assert quick_implement.main(text, hook_env) == ("", "", 0)
