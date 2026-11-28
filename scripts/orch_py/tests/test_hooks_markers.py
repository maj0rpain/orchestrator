"""The planning markers across the hooks: the grilling hook writes them, the
edit guard reads the guard's, and the session-start hook deletes them on a
clear. Each case calls the hooks' mains in-process, in order, on one TMPDIR,
so it checks that each hook reads the marker another writes, never a marker
seeded by hand."""
from __future__ import annotations

import json

import pytest

from conftest import hold_flow, prompt_event
from orch.hooks import grilling, guard, session_start

RULES = "Do NOT offer to implement"


def skill_event(skill, session, cwd):
    """A Claude Code PostToolUse payload of a Skill call."""
    return json.dumps({"hook_event_name": "PostToolUse", "tool_name": "Skill",
                       "session_id": session, "cwd": str(cwd), "tool_input": {"skill": skill}})


def edit_event(path, session, cwd=None):
    """An Edit payload naming <path>, with no cwd when <cwd> is None."""
    fields = {"hook_event_name": "PreToolUse", "tool_name": "Edit", "session_id": session,
              "tool_input": {"file_path": str(path)}}
    if cwd is not None:
        fields["cwd"] = str(cwd)
    return json.dumps(fields)


def clear_event(session, **more):
    """A SessionStart payload with source clear."""
    return json.dumps(dict({"hook_event_name": "SessionStart", "session_id": session,
                            "source": "clear"}, **more))


def plan(payload, hook_env):
    """The additionalContext the grilling hook injects for <payload>, None
    when it writes nothing."""
    out = grilling.main(payload, hook_env).out
    return json.loads(out)["additionalContext"] if out else None


def edit_reason(payload, hook_env):
    """The reason the edit guard denies <payload> with, None when it
    allows it."""
    out = guard.main(payload, hook_env).out
    return json.loads(out)["reason"] if out else None


@pytest.mark.parametrize("skill", ["orchestrator:orch-interview", "mattpocock-skills:grilling"])
def test_a_planning_skill_load_arms_the_guard_which_denies_a_source_edit(
        hook_repo, hook_env, skill):
    plan(skill_event(skill, "p1", hook_repo), hook_env)

    assert "should not be edited yet" in edit_reason(
        edit_event(hook_repo / "src/main.ts", "p1", hook_repo), hook_env)


def test_a_source_edit_after_a_grilling_load_outside_any_git_repo_is_allowed(
        tmp_path, hook_repo, hook_env):
    nogit = tmp_path / "nogit"
    nogit.mkdir()
    plan(skill_event("grilling", "ng1", nogit), hook_env)

    assert edit_reason(edit_event(hook_repo / "src/main.ts", "ng1", hook_repo), hook_env) is None


def test_a_source_edit_in_the_session_of_a_junie_planning_prompt_is_allowed(
        hook_repo, hook_env, monkeypatch):
    plan(prompt_event("$grill-with-docs probe test", "j1", hook_repo), hook_env)
    monkeypatch.chdir(hook_repo)

    assert edit_reason(edit_event(hook_repo / "src/main.ts", "j1"), hook_env) is None


def test_a_done_flow_s_planning_load_arms_the_guard_which_denies_a_record_edit(hook_repo, hook_env):
    hold_flow(hook_repo, slug="x", phase="done")
    plan(skill_event("mattpocock-skills:grilling", "e2e", hook_repo), hook_env)

    assert "'GLOSSARY.md' is a record of decisions, and planning does not change records" \
        " in place." in edit_reason(
            edit_event(hook_repo / "GLOSSARY.md", "e2e", hook_repo), hook_env)


def test_after_a_clear_the_same_session_gets_the_planning_message_again(hook_repo, hook_env):
    load = skill_event("mattpocock-skills:grilling", "ss5", hook_repo)
    plan(load, hook_env)
    before = plan(load, hook_env)
    session_start.main(clear_event("ss5", cwd=str(hook_repo)), hook_env)

    assert (before, RULES in plan(load, hook_env)) == (None, True)


def test_after_a_junie_clear_the_same_planning_prompt_gets_the_message_again(hook_repo, hook_env):
    prompt = prompt_event("$grill-me probe", "ss6", hook_repo)
    plan(prompt, hook_env)
    before = plan(prompt, hook_env)
    session_start.main(clear_event("ss6", cwd="/home/u/.junie", project_path=str(hook_repo)),
                       hook_env)

    assert (before, RULES in plan(prompt, hook_env)) == (None, True)


def test_a_clear_disarms_the_guard_a_planning_load_armed(hook_repo, hook_env):
    edit = edit_event(hook_repo / "src/main.ts", "ss7", hook_repo)
    plan(skill_event("mattpocock-skills:grilling", "ss7", hook_repo), hook_env)
    armed = edit_reason(edit, hook_env) is not None
    session_start.main(clear_event("ss7", cwd=str(hook_repo)), hook_env)

    assert (armed, edit_reason(edit, hook_env)) == (True, None)
