"""The planning markers across the hooks: the grilling hook writes them, the
edit guard reads the guard's, and the session-start hook deletes them on a
clear. Each case calls the hooks' mains in-process, in order, on one TMPDIR,
so it checks that each hook reads the marker another writes, never a marker
seeded by hand."""
from __future__ import annotations

import json
import os

import pytest

from conftest import git_repo, hold_flow
from orch.hooks import grilling, guard, session_start

RULES = "Do NOT offer to implement"


@pytest.fixture
def env(tmp_path):
    """The hooks' environment: TMPDIR, where the markers live, and PATH."""
    markers = tmp_path / "tmp"
    markers.mkdir()
    return {"TMPDIR": str(markers), "PATH": os.environ["PATH"]}


@pytest.fixture
def repo(tmp_path):
    """A fresh git repository, physical: its Path."""
    root = tmp_path / "repo"
    git_repo(root)
    return root.resolve()


def skill_event(skill, session, cwd):
    """A Claude Code PostToolUse payload of a Skill call."""
    return json.dumps({"hook_event_name": "PostToolUse", "tool_name": "Skill",
                       "session_id": session, "cwd": str(cwd), "tool_input": {"skill": skill}})


def prompt_event(prompt, session, project):
    """A Junie UserPromptSubmit payload: the repo in project_path, its cwd
    ~/.junie, not the project."""
    return json.dumps({"hook_event_name": "UserPromptSubmit", "session_id": session,
                       "cwd": "/home/u/.junie", "project_path": str(project),
                       "prompt": prompt})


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


def plan(payload, env):
    """The additionalContext the grilling hook injects for <payload>, None
    when it writes nothing."""
    out = grilling.main(payload, env).out
    return json.loads(out)["additionalContext"] if out else None


def edit_reason(payload, env):
    """The reason the edit guard denies <payload> with, None when it
    allows it."""
    out = guard.main(payload, env).out
    return json.loads(out)["reason"] if out else None


@pytest.mark.parametrize("skill", ["orchestrator:orch-interview", "mattpocock-skills:grilling"])
def test_a_planning_skill_load_arms_the_guard_which_denies_a_source_edit(repo, env, skill):
    plan(skill_event(skill, "p1", repo), env)

    assert "should not be edited yet" in edit_reason(edit_event(repo / "src/main.ts", "p1", repo), env)


def test_a_source_edit_after_a_grilling_load_outside_any_git_repo_is_allowed(tmp_path, repo, env):
    nogit = tmp_path / "nogit"
    nogit.mkdir()
    plan(skill_event("grilling", "ng1", nogit), env)

    assert edit_reason(edit_event(repo / "src/main.ts", "ng1", repo), env) is None


def test_a_source_edit_in_the_session_of_a_junie_planning_prompt_is_allowed(
        repo, env, monkeypatch):
    plan(prompt_event("$grill-with-docs probe test", "j1", repo), env)
    monkeypatch.chdir(repo)

    assert edit_reason(edit_event(repo / "src/main.ts", "j1"), env) is None


def test_a_done_flow_s_planning_load_arms_the_guard_which_denies_a_record_edit(repo, env):
    hold_flow(repo, slug="x", phase="done")
    plan(skill_event("mattpocock-skills:grilling", "e2e", repo), env)

    assert "'GLOSSARY.md' is a record of decisions, and planning does not change records" \
        " in place." in edit_reason(edit_event(repo / "GLOSSARY.md", "e2e", repo), env)


def test_after_a_clear_the_same_session_gets_the_planning_message_again(repo, env):
    load = skill_event("mattpocock-skills:grilling", "ss5", repo)
    plan(load, env)
    before = plan(load, env)
    session_start.main(clear_event("ss5", cwd=str(repo)), env)

    assert (before, RULES in plan(load, env)) == (None, True)


def test_after_a_junie_clear_the_same_planning_prompt_gets_the_message_again(repo, env):
    prompt = prompt_event("$grill-me probe", "ss6", repo)
    plan(prompt, env)
    before = plan(prompt, env)
    session_start.main(clear_event("ss6", cwd="/home/u/.junie", project_path=str(repo)), env)

    assert (before, RULES in plan(prompt, env)) == (None, True)


def test_a_clear_disarms_the_guard_a_planning_load_armed(repo, env):
    edit = edit_event(repo / "src/main.ts", "ss7", repo)
    plan(skill_event("mattpocock-skills:grilling", "ss7", repo), env)
    armed = edit_reason(edit, env) is not None
    session_start.main(clear_event("ss7", cwd=str(repo)), env)

    assert (armed, edit_reason(edit, env)) == (True, None)
