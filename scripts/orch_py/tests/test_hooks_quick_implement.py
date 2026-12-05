"""Tests for orch.hooks.quick_implement: the orch-quick-implement skill loading
deletes the session's grilling marker, lifting the edit guard (ADR-0006)."""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from conftest import agy_event, hook_marker, skill_event
from orch.hooks import grilling, guard, quick_implement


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


# --- Antigravity --------------------------------------------------------------
#
# On agy the hook lifts the guard on a PostToolUse read_file of this plugin's
# own orch-quick-implement SKILL.md (ADR-0023), and on a PreInvocation whose
# lastUserInput names /orch-quick-implement. Markers are keyed on
# rootConversationId, so a subagent's read lifts its root's guard.

PLUGIN_ROOT = Path(__file__).resolve().parents[3]
OWN_SKILL = PLUGIN_ROOT / "skills" / "orch-quick-implement" / "SKILL.md"


def agy_read(path, conversation, root=None, tool="read_file"):
    """agy's PostToolUse payload of a <tool> call on <path>."""
    return agy_event("PostToolUse", conversation, root,
                     toolCall={"name": tool, "args": {"Path": str(path)}})


def agy_prompt(prompt, conversation, invocation=0, cwd=None):
    """agy's PreInvocation payload of model call <invocation> of a turn whose
    prompt is <prompt>."""
    fields = {"invocationNum": invocation, "lastUserInput": prompt}
    if cwd is not None:
        fields["cwd"] = str(cwd)
    return agy_event("PreInvocation", conversation, **fields)


def test_on_antigravity_a_read_of_the_plugin_s_own_skill_file_lifts_the_guard(agy_env):
    grilling_marker = marker(agy_env, session="a1")

    assert quick_implement.main(agy_read(OWN_SKILL, "a1"), agy_env) == ("", "", 0)
    assert not grilling_marker.exists()


def test_on_antigravity_a_subagent_s_read_of_the_skill_file_lifts_its_root_s_guard(agy_env):
    grilling_marker = marker(agy_env, session="a2")

    assert quick_implement.main(agy_read(OWN_SKILL, "sub", root="a2"), agy_env) == ("", "", 0)
    assert not grilling_marker.exists()


def test_on_antigravity_a_read_through_a_symlink_to_the_plugin_lifts_the_guard(
        tmp_path, agy_env):
    grilling_marker = marker(agy_env, session="a3")
    link = tmp_path / "plugin-link"
    link.symlink_to(PLUGIN_ROOT)

    quick_implement.main(agy_read(link / "skills/orch-quick-implement/SKILL.md", "a3"), agy_env)

    assert not grilling_marker.exists()


@pytest.mark.parametrize("path, tool", [
    ("/elsewhere/checkout/skills/orch-quick-implement/SKILL.md", "read_file"),
    (OWN_SKILL, "view_file"),
    (OWN_SKILL.parent / "README.md", "read_file"),
], ids=["another-checkout-s-copy", "another-tool", "another-file"])
def test_on_antigravity_any_other_read_lifts_nothing(agy_env, path, tool):
    grilling_marker = marker(agy_env, session="a4")

    assert quick_implement.main(agy_read(path, "a4", tool=tool), agy_env) == ("", "", 0)
    assert grilling_marker.exists()


@pytest.mark.parametrize("prompt", [
    "/orch-quick-implement",
    "go: /orch-quick-implement fix the typo",
    "<t3_code_instructions>x</t3_code_instructions>\n/orch-quick-implement",
])
def test_on_antigravity_a_prompt_naming_orch_quick_implement_lifts_the_guard(agy_env, prompt):
    grilling_marker = marker(agy_env, session="a5")

    assert quick_implement.main(agy_prompt(prompt, "a5"), agy_env) == ("", "", 0)
    assert not grilling_marker.exists()


@pytest.mark.parametrize("prompt", ["run orch-quick-implement", "/orch-quick-implementation",
                                    "see a/orch-quick-implement", ""])
def test_on_antigravity_a_prompt_not_naming_it_as_its_own_word_lifts_nothing(agy_env, prompt):
    grilling_marker = marker(agy_env, session="a6")

    assert quick_implement.main(agy_prompt(prompt, "a6"), agy_env) == ("", "", 0)
    assert grilling_marker.exists()


def test_on_antigravity_a_lift_is_not_undone_by_a_later_call_of_the_same_turn(hook_repo,
                                                                            agy_env):
    turn = "/grill-me plan it"
    grilling.main(agy_prompt(turn, "a7", cwd=hook_repo), agy_env)
    quick_implement.main(agy_read(OWN_SKILL, "a7"), agy_env)
    for hook in (grilling, quick_implement):
        hook.main(agy_prompt(turn, "a7", invocation=1, cwd=hook_repo), agy_env)
    write = agy_event("PreToolUse", "a7", cwd=str(hook_repo), toolCall={
        "name": "write_file", "args": {"Path": str(hook_repo / "src/main.ts")}})

    assert guard.main(write, agy_env) == ("", "", 0)


@pytest.mark.skipif(os.geteuid() == 0, reason="root deletes in any directory")
def test_on_antigravity_a_failed_lift_exits_1_naming_the_marker(agy_env):
    grilling_marker = marker(agy_env, session="a8")
    Path(agy_env["TMPDIR"]).chmod(0o500)
    try:
        out, err, status = quick_implement.main(agy_read(OWN_SKILL, "a8"), agy_env)
    finally:
        Path(agy_env["TMPDIR"]).chmod(0o700)

    assert (out, status, str(grilling_marker) in err) == ("", 1, True)
