"""Tests for orch.hooks.quick_implement: the orch-quick-implement skill loading
deletes the session's grilling marker, lifting the edit guard (ADR-0006). On
Antigravity, which has no Skill tool, a read_file of this plugin's own
orch-quick-implement SKILL.md, by a path that names the skill, lifts it, and so
does a turn's prompt naming /orch-quick-implement (ADR-0072)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from conftest import agy_prompt, agy_read, agy_tool_call, hook_marker, read_only, skill_event
from orch.hooks import grilling as grilling_hook, guard, quick_implement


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


def test_a_skill_name_spelled_through_an_escape_deletes_the_marker(hook_env):
    grilling = marker(hook_env)
    payload = skill_event("orchestrator:orch-quick-implement", "s1").replace(
        "orch-quick-implement", "orch\\u002dquick\\u002dimplement")

    assert quick_implement.main(payload, hook_env) == ("", "", 0)
    assert not grilling.exists()


def test_another_skill_naming_it_in_its_arguments_leaves_the_marker_alone(hook_env):
    grilling = marker(hook_env)
    fields = json.loads(skill_event("mattpocock-skills:tdd", "s1"))
    fields["tool_input"]["args"] = "then /orch-quick-implement"

    assert quick_implement.main(json.dumps(fields), hook_env) == ("", "", 0)
    assert grilling.exists()


def test_no_marker_for_the_session_is_no_failure(hook_env):
    assert quick_implement.main(skill_event("orchestrator:orch-quick-implement", "s1"),
                                hook_env) == ("", "", 0)


def test_with_no_session_id_no_marker_is_removed(hook_env):
    keyless = marker(hook_env, session="")

    assert quick_implement.main(skill_event("orchestrator:orch-quick-implement", None),
                                hook_env) == ("", "", 0)
    assert keyless.exists()


def test_a_failed_deletion_exits_1_naming_the_marker(hook_env):
    grilling = marker(hook_env)
    with read_only(hook_env["TMPDIR"]):
        out, err, status = quick_implement.main(
            skill_event("orchestrator:orch-quick-implement", "s1"), hook_env)

    assert (out, status, str(grilling) in err) == ("", 1, True)


# --- Antigravity --------------------------------------------------------------
#
# On agy the hook lifts the guard on a PostToolUse read_file of this plugin's
# own orch-quick-implement SKILL.md (ADR-0023), by a path that names the skill,
# and on a PreInvocation whose lastUserInput names /orch-quick-implement.
# Markers are keyed on rootConversationId, so a subagent's read lifts its
# root's guard.

PLUGIN_ROOT = Path(__file__).resolve().parents[3]
OWN_SKILL = PLUGIN_ROOT / "skills" / "orch-quick-implement" / "SKILL.md"


def test_on_antigravity_a_read_of_the_plugin_s_own_skill_file_lifts_the_guard(agy_env):
    grilling_marker = marker(agy_env, session="a1")

    assert quick_implement.main(agy_read(OWN_SKILL, "a1"), agy_env) == ("", "", 0)
    assert not grilling_marker.exists()


def test_on_antigravity_a_subagent_s_read_of_the_skill_file_lifts_its_root_s_guard(agy_env):
    grilling_marker = marker(agy_env, session="a2")

    assert quick_implement.main(agy_read(OWN_SKILL, "sub", root_id="a2"), agy_env) == ("", "", 0)
    assert not grilling_marker.exists()


def test_on_antigravity_a_read_through_a_symlink_to_the_plugin_lifts_the_guard(
        tmp_path, agy_env):
    grilling_marker = marker(agy_env, session="a3")
    link = tmp_path / "plugin-link"
    link.symlink_to(PLUGIN_ROOT)

    quick_implement.main(agy_read(link / "skills/orch-quick-implement/SKILL.md", "a3"), agy_env)

    assert not grilling_marker.exists()


def test_on_antigravity_a_read_through_an_alias_not_naming_the_skill_lifts_nothing(
        tmp_path, agy_env):
    grilling_marker = marker(agy_env, session="a3")
    alias = tmp_path / "alias.md"
    alias.symlink_to(OWN_SKILL)
    payload = agy_read(alias, "a3")

    assert "orch-quick-implement" not in payload and "\\u" not in payload
    assert quick_implement.main(payload, agy_env) == ("", "", 0)
    assert grilling_marker.exists()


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


def test_on_antigravity_a_prompt_naming_no_entry_point_builds_no_pattern(agy_env,
                                                                         no_entry_pattern):
    # A non-ASCII prompt reaches the hook as a \u escape, so it is parsed.
    payload = agy_prompt("h\u00e9llo", "a7")

    assert "h\\u00e9llo" in payload
    assert quick_implement.main(payload, agy_env) == ("", "", 0)


def test_on_antigravity_a_lift_is_not_undone_by_a_later_call_of_the_same_turn(hook_repo,
                                                                            agy_env):
    turn = "/grill-me plan it"
    grilling_hook.main(agy_prompt(turn, "a7", cwd=hook_repo), agy_env)
    quick_implement.main(agy_read(OWN_SKILL, "a7"), agy_env)
    for hook in (grilling_hook, quick_implement):
        hook.main(agy_prompt(turn, "a7", invocation=1, cwd=hook_repo), agy_env)
    write = agy_tool_call("PreToolUse", "a7", "write_file",
                          {"Path": str(hook_repo / "src/main.ts")}, cwd=hook_repo)

    assert guard.main(write, agy_env) == ("", "", 0)
