"""Tests for orch.hooks.grilling, the planning-message hook: once per session,
when an interview skill loads on Claude Code (PostToolUse on Skill) or a
planning entry point is named in a Junie prompt (UserPromptSubmit), it injects
the planning message, and on Junie it asks the closing question again when a
plan is confirmed (ADR-0025). On Antigravity it sends it on PreInvocation: on
a turn's first model call whose prompt names an entry point, or after a
read_file of a planning SKILL.md recorded it as pending.

The golden files of grilling/ are the bash hook-grilling.sh's output, captured
before it was deleted, the plugin root written as <plugin root>: the port's
output is JSON-equal to them."""
from __future__ import annotations

import json
import os
import shlex
from pathlib import Path

import pytest

from conftest import (LABELS_TABLE, agy_event, hold_flow, hook_marker, prompt_event, skill_event,
                      state_json, write, write_labels_doc)
from orch.hooks import grilling

PLUGIN_ROOT = Path(__file__).resolve().parents[3]
GOLDEN = Path(__file__).resolve().parent / "grilling"
CLOSING_SKILL = "%s/skills/orch-interview/SKILL.md" % PLUGIN_ROOT
POINTER = "Read that section by this absolute path"
NO_POINTER = "`## Closing` section of the orch-interview skill"
RULES = "Do NOT offer to implement"
CONFIRM = "Implement the suggested plan"
JUNIE_NEXT_REDO = ("the **Next phase** and **Redo** sections of %s/skills/orch-flow/SKILL.md"
                   % PLUGIN_ROOT)
CLAUDE_NEXT_REDO = "/orchestrator:next or /orchestrator:redo"


def claude_prompt_event(prompt, session, cwd):
    """A Claude Code UserPromptSubmit payload: no project_path."""
    return json.dumps({"hook_event_name": "UserPromptSubmit", "session_id": session,
                       "cwd": str(cwd), "prompt": prompt})


def output(payload, hook_env):
    """The JSON object the hook writes for <payload>, asserting it exits 0
    with empty stderr; None when it writes nothing."""
    out, err, status = grilling.main(payload, hook_env)
    assert (err, status) == ("", 0)
    return json.loads(out) if out else None


def context(payload, hook_env):
    """The additionalContext the hook injects for <payload>, asserting the
    top-level copy matches Claude Code's."""
    written = output(payload, hook_env)
    assert written is not None
    assert written["additionalContext"] == written["hookSpecificOutput"]["additionalContext"]
    return written["additionalContext"]


def golden(name):
    """The golden file <name>.json, the bash hook's output, as JSON, its
    plugin root this checkout's."""
    text = (GOLDEN / (name + ".json")).read_text()
    return json.loads(text.replace("<plugin root>", json.dumps(str(PLUGIN_ROOT))[1:-1]))


def test_the_pointer_s_path_names_an_existing_file_holding_a_closing_heading():
    assert "## Closing" in Path(CLOSING_SKILL).read_text().split("\n")


# The planning message, JSON-equal to the bash hook's on both events and
# both hosts, beside no flow, a flow with an issue and unreadable state.
@pytest.mark.parametrize("name, state, event", [
    ("claude-grilling", None, lambda repo: skill_event("mattpocock-skills:grilling", "g1", repo)),
    ("claude-orch-interview", None,
     lambda repo: skill_event("orchestrator:orch-interview", "g1", repo)),
    ("junie-grilling", None, lambda repo: prompt_event("$grill-with-docs probe test", "g1", repo)),
    ("claude-flow-issue", '{"slug":"x","phase":"review","issue":7}',
     lambda repo: skill_event("mattpocock-skills:grilling", "g1", repo)),
    ("junie-flow-issue", '{"slug":"x","phase":"review","issue":7}',
     lambda repo: prompt_event("$grilling", "g1", repo)),
    ("claude-flow-unreadable", "not json",
     lambda repo: skill_event("mattpocock-skills:grilling", "g1", repo)),
])
def test_the_planning_message_is_the_bash_hook_s(hook_repo, hook_env, name, state, event):
    if state is not None:
        write(hook_repo, ".orchestrator/state.json", raw=state + "\n")

    assert output(event(hook_repo), hook_env) == golden(name)


@pytest.mark.parametrize("name, state", [
    ("junie-plan-confirmed", None),
    ("junie-plan-confirmed-flow-issue", '{"slug":"x","phase":"review","issue":7}'),
])
def test_junie_s_plan_confirmation_is_the_bash_hook_s(hook_repo, hook_env, name, state):
    output(prompt_event("$grilling", "c1", hook_repo), hook_env)
    if state is not None:
        write(hook_repo, ".orchestrator/state.json", raw=state + "\n")

    assert output(prompt_event(CONFIRM, "c1", hook_repo), hook_env) == golden(name)


def test_a_done_flow_gets_the_ordinary_message(hook_repo, hook_env):
    hold_flow(hook_repo, slug="x", phase="done")

    assert output(skill_event("mattpocock-skills:grilling", "d1", hook_repo), hook_env) \
        == golden("claude-grilling")


def test_a_flow_whose_phase_is_done_and_a_nul_is_done_too(hook_repo, hook_env):
    write(hook_repo, ".orchestrator/state.json", raw='{"slug":"x","phase":"done\\u0000"}\n')

    assert output(skill_event("mattpocock-skills:grilling", "d3", hook_repo), hook_env) \
        == golden("claude-grilling")


def test_a_done_flow_gets_the_ordinary_message_on_junie_and_still_asks_at_confirmation(
        hook_repo, hook_env):
    hold_flow(hook_repo, slug="x", phase="done")

    assert output(prompt_event("$grilling", "d2", hook_repo), hook_env) == golden("junie-grilling")
    assert output(prompt_event(CONFIRM, "d2", hook_repo), hook_env) \
        == golden("junie-plan-confirmed")


@pytest.mark.parametrize("make", [
    lambda repo: skill_event("grilling", "p1", repo),
    lambda repo: prompt_event("$grilling", "p1", repo),
], ids=["claude", "junie"])
def test_no_issue_tracker_doc_brings_no_precondition_warning(hook_repo, hook_env, make):
    assert "PRECONDITION" not in context(make(hook_repo), hook_env)


@pytest.mark.parametrize("skill", ["mattpocock-skills:grilling", "orchestrator:orch-interview"])
def test_the_message_is_sent_once_per_session_and_arms_the_grilling_marker(hook_repo, hook_env,
                                                                            skill):
    assert RULES in context(skill_event(skill, "s1", hook_repo), hook_env)
    assert hook_marker(hook_env["TMPDIR"], "grilling", "s1").exists()
    assert output(skill_event(skill, "s1", hook_repo), hook_env) is None
    assert RULES in context(skill_event(skill, "s2", hook_repo), hook_env)


def test_with_no_session_id_the_message_is_sent_and_no_marker_armed(hook_repo, hook_env):
    assert RULES in context(skill_event("grilling", None, hook_repo), hook_env)
    assert os.listdir(hook_env["TMPDIR"]) == []


@pytest.mark.parametrize("skill", ["mattpocock-skills:tdd", "mattpocock-skills:research",
                                   "orchestrator:orch-plan"])
def test_a_skill_that_is_no_planning_entry_point_is_ignored(hook_repo, hook_env, skill):
    assert grilling.main(skill_event(skill, "s3", hook_repo), hook_env) == ("", "", 0)
    assert os.listdir(hook_env["TMPDIR"]) == []


def test_a_load_outside_any_git_repo_sends_nothing_and_arms_nothing(tmp_path, hook_repo, hook_env):
    nogit = tmp_path / "nogit"
    nogit.mkdir()

    assert grilling.main(skill_event("grilling", "ng1", nogit), hook_env) == ("", "", 0)
    assert not hook_marker(hook_env["TMPDIR"], "grilling", "ng1").exists()
    assert RULES in context(skill_event("grilling", "ng1", hook_repo), hook_env)
    assert hook_marker(hook_env["TMPDIR"], "grilling", "ng1").exists()


def test_a_load_with_no_git_on_the_hook_s_path_sends_nothing_and_arms_nothing(
        tmp_path, hook_repo, hook_env):
    empty = tmp_path / "nobin"
    empty.mkdir()
    env = dict(hook_env, PATH=str(empty))

    assert grilling.main(skill_event("grilling", "np1", hook_repo), env) == ("", "", 0)
    assert not hook_marker(hook_env["TMPDIR"], "grilling", "np1").exists()


def test_the_repo_root_is_found_by_the_git_the_hook_s_environment_names(
        tmp_path, hook_repo, hook_env):
    # A git first on the hook env's PATH that places every directory in
    # <hook_repo>; the real git, on the process's own PATH, which the hook must
    # not read, places nogit in no repo.
    stub = tmp_path / "stubgit"
    stub.mkdir()
    (stub / "git").write_text("#!/bin/sh\necho %s\n" % shlex.quote(str(hook_repo)))
    (stub / "git").chmod(0o755)
    nogit = tmp_path / "nogit"
    nogit.mkdir()
    env = dict(hook_env, PATH="%s%s%s" % (stub, os.pathsep, hook_env["PATH"]))

    assert RULES in context(skill_event("grilling", "pe1", nogit), env)


@pytest.mark.skipif(os.geteuid() == 0, reason="root writes in any directory")
def test_an_unwritable_temp_directory_sends_no_planning_message(hook_repo, hook_env):
    Path(hook_env["TMPDIR"]).chmod(0o500)
    try:
        out, err, status = grilling.main(skill_event("grilling", "ro2", hook_repo), hook_env)
    finally:
        Path(hook_env["TMPDIR"]).chmod(0o700)

    named = str(hook_marker(hook_env["TMPDIR"], "grilling", "ro2")) in err
    assert (out, status, named) == ("", 1, True)


@pytest.mark.parametrize("state, named, subject", [
    ({"slug": "my-change", "phase": "implement", "issue": None},
     "the flow my-change is active in this checkout, at phase implement; it has no issue yet",
     "about this flow's change"),
    ({"slug": "x", "phase": None, "issue": None},
     "the flow x is active in this checkout, just started; it has no issue yet",
     "about this flow's change"),
    ({"phase": "spec"},
     "a flow with no issue or slug is active in this checkout, at phase spec",
     "about this flow's change"),
    ({"slug": "x", "phase": "spec", "issue": 42},
     "the flow for #42 is active in this checkout, at phase spec",
     "about this flow's issue, #42"),
], ids=["slug-only", "just-started", "phase-only", "issue"])
def test_a_flow_beside_the_planning_is_named_by_what_its_state_holds(hook_repo, hook_env, state,
                                                                    named, subject):
    hold_flow(hook_repo, **state)

    text = context(skill_event("grilling", "f1", hook_repo), hook_env)

    assert (named in text, subject in text, CLAUDE_NEXT_REDO in text, POINTER in text) \
        == (True, True, True, True)
    assert hook_marker(hook_env["TMPDIR"], "grilling", "f1").exists()


def test_unreadable_state_names_no_flow_issue_and_no_phase(hook_repo, hook_env):
    write(hook_repo, ".orchestrator/state.json", raw="not json\n")

    text = context(skill_event("grilling", "u1", hook_repo), hook_env)

    assert ("a flow is active in this checkout" in text, "the flow for #" in text,
            "at phase" in text) == (True, False, False)


def test_a_state_path_that_is_no_file_is_no_flow(hook_repo, hook_env):
    state_json(hook_repo).mkdir(parents=True)

    assert output(skill_event("mattpocock-skills:grilling", "n1", hook_repo), hook_env) \
        == golden("claude-grilling")


def test_junie_writes_the_planning_marker_never_the_guard_s(hook_repo, hook_env):
    context(prompt_event("$grill-with-docs probe test", "j1", hook_repo), hook_env)

    assert (hook_marker(hook_env["TMPDIR"], "planning", "j1").exists(),
            hook_marker(hook_env["TMPDIR"], "grilling", "j1").exists()) == (True, False)
    assert output(prompt_event("$grilling again", "j1", hook_repo), hook_env) is None


@pytest.mark.parametrize("prompt, pointed", [
    ("/orchestrator:interview x", True),
    ("$orch-interview x", False),
])
def test_junie_points_every_entry_point_but_the_orch_interview_skill_at_the_closing_section(
        hook_repo, hook_env, prompt, pointed):
    text = context(prompt_event(prompt, "jo", hook_repo), hook_env)

    assert (POINTER in text, CLOSING_SKILL in text, NO_POINTER in text) \
        == (pointed, pointed, not pointed)


@pytest.mark.parametrize("prompt", [
    "/grilling", "$grill-me x", "please $wayfinder now", "/improve-codebase-architecture",
    "/mattpocock-skills:grilling", "$orch-interview", "/orchestrator:orch-interview",
    "/orchestrator:interview", "$orchestrator:orch-interview x", "a\n$grilling\tb",
])
def test_junie_fires_on_a_prompt_naming_a_planning_entry_point(hook_repo, hook_env, prompt):
    assert RULES in context(prompt_event(prompt, "jy", hook_repo), hook_env)


@pytest.mark.parametrize("prompt", [
    "let us talk about grilling", "$tdd fix it", "$grilling-notes", "a/grilling b",
    "let us plan this", "plan the orch-plan rollout", "/plan", "$orch-planner", "$orch-plan",
    "/orchestrator:plan", "/interview", "let us interview the user", "$orch-interviewer",
])
def test_junie_ignores_a_prompt_naming_no_planning_entry_point(hook_repo, hook_env, prompt):
    assert grilling.main(prompt_event(prompt, "jn", hook_repo), hook_env) == ("", "", 0)
    assert os.listdir(hook_env["TMPDIR"]) == []


def test_junie_asks_again_on_every_plan_confirmation_of_a_session_that_planned(hook_repo, hook_env):
    context(prompt_event("$grill-with-docs x", "jc1", hook_repo), hook_env)

    first = context(prompt_event(CONFIRM, "jc1", hook_repo), hook_env)

    assert (RULES in first, "Before you implement" in first) == (False, True)
    assert context(prompt_event(CONFIRM, "jc1", hook_repo), hook_env) == first


def test_junie_stays_silent_on_a_confirmation_in_a_session_that_never_planned(hook_repo, hook_env):
    assert output(prompt_event(CONFIRM, "jc2", hook_repo), hook_env) is None


def test_junie_stays_silent_on_a_prompt_that_only_mentions_the_confirmation(hook_repo, hook_env):
    context(prompt_event("$grilling", "jc3", hook_repo), hook_env)

    assert output(prompt_event(CONFIRM + " now", "jc3", hook_repo), hook_env) is None


def test_a_junie_prompt_outside_any_git_repo_arms_nothing_to_confirm(tmp_path, hook_repo, hook_env):
    nogit = tmp_path / "nogit"
    nogit.mkdir()

    assert output(prompt_event("$grilling", "jg1", nogit), hook_env) is None
    assert not hook_marker(hook_env["TMPDIR"], "planning", "jg1").exists()
    assert output(prompt_event(CONFIRM, "jg1", hook_repo), hook_env) is None
    assert RULES in context(prompt_event("$grilling", "jg1", hook_repo), hook_env)
    assert hook_marker(hook_env["TMPDIR"], "planning", "jg1").exists()


def test_junie_beside_an_active_flow_names_no_plugin_command_and_is_sent_once(hook_repo, hook_env):
    hold_flow(hook_repo, slug="x", phase="review", issue=7)

    text = context(prompt_event("$grilling", "j3", hook_repo), hook_env)

    assert (JUNIE_NEXT_REDO in text, "/orchestrator:next" in text) == (True, False)
    assert hook_marker(hook_env["TMPDIR"], "planning", "j3").exists()
    assert output(prompt_event("$grilling", "j3", hook_repo), hook_env) is None


@pytest.mark.parametrize("make", [
    lambda repo: claude_prompt_event("/grilling", "c1", repo),
    lambda repo: claude_prompt_event(CONFIRM, "c1", repo),
], ids=["entry-point", "confirmation"])
def test_claude_code_s_user_prompt_submit_is_silent_and_arms_nothing(hook_repo, hook_env, make):
    assert grilling.main(make(hook_repo), hook_env) == ("", "", 0)
    assert os.listdir(hook_env["TMPDIR"]) == []


RENAMED = LABELS_TABLE + "".join("| %s | %s | x |\n" % row for row in (
    ("needs-triage", "triage-me"), ("needs-info", "need-more"),
    ("ready-for-agent", "agent-ready"), ("ready-for-human", "human-only"),
    ("wontfix", "not-planned")))


@pytest.mark.parametrize("events", [
    lambda repo: [skill_event("mattpocock-skills:grilling", "ii3", repo)],
    lambda repo: [prompt_event("$grilling", "ii4", repo)],
    lambda repo: [prompt_event("$grilling", "ii5", repo), prompt_event(CONFIRM, "ii5", repo)],
], ids=["claude", "junie", "junie-plan-confirmed"])
def test_the_message_names_the_repo_s_own_triage_labels(hook_repo, hook_env, events):
    write_labels_doc(hook_repo, RENAMED)
    for event in events(hook_repo):
        text = context(event, hook_env)

    assert ("ready-for-agent is `agent-ready`, wontfix is `not-planned`, ready-for-human is "
            "`human-only`" in text, "is `ready-for-agent`" in text) == (True, False)


# Size matrix (#1980): Claude Code keeps hook context of 10 KB or more out of
# the conversation. Every host, entry point and flow state, in a repo whose
# triage labels map to long non-canonical strings, stays under 8,000 bytes
# (below 10 KB because the plugin root path and the flow slug vary by
# install).
LONG = "x" * 60
SIZE_BUDGET = 8000
FLOWS = {
    "no-flow": None,
    "issue": json.dumps({"slug": LONG, "phase": "spec", "issue": 42}),
    "slug-only": json.dumps({"slug": LONG, "phase": "implement", "issue": None}),
    "neither": json.dumps({"slug": None, "phase": None, "issue": None}),
    "unreadable": "not json",
}
ENTRY_POINTS = {
    "claude-orch-interview": lambda repo: [skill_event("orchestrator:orch-interview", "mx", repo)],
    "claude-grilling": lambda repo: [skill_event("mattpocock-skills:grilling", "mx", repo)],
    "junie-orch-interview": lambda repo: [prompt_event("$orch-interview x", "mx", repo)],
    "junie-grilling": lambda repo: [prompt_event("$grill-me x", "mx", repo)],
    "junie-orchestrator-interview":
        lambda repo: [prompt_event("/orchestrator:interview x", "mx", repo)],
    "junie-plan-confirmed":
        lambda repo: [prompt_event("$grill-me x", "mx", repo), prompt_event(CONFIRM, "mx", repo)],
}


@pytest.mark.parametrize("flow", FLOWS)
@pytest.mark.parametrize("entry", ENTRY_POINTS)
def test_the_hook_context_stays_under_the_host_s_size_limit(hook_repo, hook_env, flow, entry):
    write_labels_doc(hook_repo, LABELS_TABLE + "".join(
        "| %s | %s-%s | x |\n" % (role, label, LONG) for role, label in (
            ("needs-triage", "triage"), ("needs-info", "info"),
            ("ready-for-agent", "agent-ready"), ("ready-for-human", "human-only"),
            ("wontfix", "not-planned"))))
    if FLOWS[flow] is not None:
        write(hook_repo, ".orchestrator/state.json", raw=FLOWS[flow] + "\n")
    for event in ENTRY_POINTS[entry](hook_repo):
        text = context(event, hook_env)

    assert 0 < len(text.encode()) < SIZE_BUDGET


def test_the_grilling_hook_is_the_one_hook_that_injects_context():
    hooks = Path(grilling.__file__).parent
    emitters = sorted(path.name for path in hooks.glob("*.py")
                      if "core.context(" in path.read_text())

    assert emitters == ["grilling.py"]


@pytest.mark.parametrize("text", ["not json", "[1,2]"])
def test_a_payload_that_is_no_object_fails_open(hook_env, text):
    assert grilling.main(text, hook_env) == ("", "", 0)


# --- Antigravity --------------------------------------------------------------
#
# On agy the hook runs on PreInvocation, matching a turn's first prompt, and on
# PostToolUse read_file of a planning SKILL.md, which records planning as
# pending (the planning marker kind) for the next root PreInvocation to send.

AGY_NEXT_REDO = "/orch-flow's **Next phase** and **Redo** sections"
GRILLING_SKILL = "/opt/skills/mattpocock-skills/grilling/SKILL.md"


def agy_prompt(prompt, conversation, repo, invocation=0, root=None):
    """An agy PreInvocation payload of model call <invocation> of a turn
    whose prompt is <prompt>."""
    return agy_event("PreInvocation", conversation, root, invocationNum=invocation,
                     lastUserInput=prompt, cwd=str(repo))


def agy_read(path, conversation, repo, root=None, tool="read_file"):
    """An agy PostToolUse payload of a <tool> call on <path>."""
    return agy_event("PostToolUse", conversation, root, cwd=str(repo),
                     toolCall={"name": tool, "args": {"Path": str(path)}})


def agy_context(payload, env):
    """The system message the hook injects for <payload>, asserting agy's
    injectSteps shape, empty stderr and exit 0."""
    out, err, status = grilling.main(payload, env)
    assert (err, status) == ("", 0)
    written = json.loads(out)
    assert list(written) == ["injectSteps"] and len(written["injectSteps"]) == 1
    return written["injectSteps"][0]["systemMessage"]["systemMessage"]


def pending(env, session):
    """<session>'s pending-planning marker: the planning kind."""
    return hook_marker(env["TMPDIR"], "planning", session)


def armed(env, session):
    """<session>'s grilling marker."""
    return hook_marker(env["TMPDIR"], "grilling", session)


@pytest.mark.parametrize("prompt", ["/grill-me x", "$grilling", "/orch-interview plan it",
                                    "<t3_code_instructions>x</t3_code_instructions>\n/grill-me"])
def test_on_antigravity_a_turn_s_first_prompt_naming_an_entry_point_sends_the_message(
        hook_repo, agy_env, prompt):
    assert RULES in agy_context(agy_prompt(prompt, "a1", hook_repo), agy_env)
    assert armed(agy_env, "a1").exists()


def test_on_antigravity_a_prompt_with_no_cwd_sends_nothing_from_the_hook_s_own_directory(
        hook_repo, agy_env, monkeypatch):
    # agy runs a hook from the plugin's own directory, a repo of its own on a
    # clone: a payload with no cwd names no workspace, so no repo is planned.
    monkeypatch.chdir(hook_repo)
    no_cwd = agy_event("PreInvocation", "a16", invocationNum=0, lastUserInput="/grill-me x")

    assert grilling.main(no_cwd, agy_env) == ("", "", 0)
    assert os.listdir(agy_env["TMPDIR"]) == []


def test_on_antigravity_a_later_model_call_of_the_turn_is_no_prompt_trigger(hook_repo, agy_env):
    assert grilling.main(agy_prompt("/grill-me x", "a2", hook_repo, invocation=1), agy_env) == \
        ("", "", 0)
    assert os.listdir(agy_env["TMPDIR"]) == []


def test_on_antigravity_a_prompt_naming_no_entry_point_sends_nothing(hook_repo, agy_env):
    assert grilling.main(agy_prompt("let us talk about grilling", "a3", hook_repo), agy_env) == \
        ("", "", 0)
    assert os.listdir(agy_env["TMPDIR"]) == []


def test_on_antigravity_the_message_is_sent_once_per_session(hook_repo, agy_env):
    agy_context(agy_prompt("/grill-me x", "a4", hook_repo), agy_env)

    assert grilling.main(agy_prompt("/grill-me again", "a4", hook_repo), agy_env) == ("", "", 0)
    assert grilling.main(agy_read(GRILLING_SKILL, "a4", hook_repo), agy_env) == ("", "", 0)
    assert not pending(agy_env, "a4").exists()


@pytest.mark.parametrize("path, held", [
    (CLOSING_SKILL, ""),
    (GRILLING_SKILL, "closing"),
], ids=["orch-interview", "grilling"])
def test_on_antigravity_a_planning_skill_read_records_planning_pending(hook_repo, agy_env, path,
                                                                       held):
    assert grilling.main(agy_read(path, "a5", hook_repo), agy_env) == ("", "", 0)
    assert (pending(agy_env, "a5").read_text(), armed(agy_env, "a5").exists()) == (held, False)


def test_on_antigravity_a_read_of_the_plugin_s_orch_interview_through_a_symlink_counts(
        tmp_path, hook_repo, agy_env):
    link = tmp_path / "linked-plugin"
    link.symlink_to(PLUGIN_ROOT)

    grilling.main(agy_read(link / "skills" / "orch-interview" / "SKILL.md", "a6", hook_repo),
                  agy_env)

    assert pending(agy_env, "a6").read_text() == ""


@pytest.mark.parametrize("path, tool", [
    ("/other/checkout/skills/orch-interview/SKILL.md", "read_file"),
    ("/opt/skills/tdd/SKILL.md", "read_file"),
    ("/opt/skills/grilling/notes.md", "read_file"),
    (GRILLING_SKILL, "write_file"),
], ids=["another-checkout-s-orch-interview", "another-skill", "no-skill-file", "no-read"])
def test_on_antigravity_any_other_tool_call_records_nothing(hook_repo, agy_env, path, tool):
    assert grilling.main(agy_read(path, "a7", hook_repo, tool=tool), agy_env) == ("", "", 0)
    assert os.listdir(agy_env["TMPDIR"]) == []


@pytest.mark.parametrize("path, pointed", [
    (CLOSING_SKILL, False),
    (GRILLING_SKILL, True),
], ids=["orch-interview", "grilling"])
def test_on_antigravity_the_next_root_call_sends_a_pending_message_once(hook_repo, agy_env, path,
                                                                       pointed):
    grilling.main(agy_read(path, "a8", hook_repo), agy_env)

    text = agy_context(agy_prompt("", "a8", hook_repo, invocation=3), agy_env)

    assert (RULES in text, POINTER in text, CLOSING_SKILL in text, NO_POINTER in text) == \
        (True, pointed, pointed, not pointed)
    assert (pending(agy_env, "a8").exists(), armed(agy_env, "a8").exists()) == (False, True)
    assert grilling.main(agy_prompt("", "a8", hook_repo, invocation=4), agy_env) == ("", "", 0)


def test_on_antigravity_a_subagent_s_read_records_planning_pending_for_its_root(hook_repo,
                                                                               agy_env):
    grilling.main(agy_read(GRILLING_SKILL, "sub", hook_repo, root="a9"), agy_env)

    assert (pending(agy_env, "a9").read_text(), pending(agy_env, "sub").exists()) == \
        ("closing", False)


def test_on_antigravity_a_subagent_s_model_call_neither_sends_nor_deletes_a_pending_message(
        hook_repo, agy_env):
    grilling.main(agy_read(GRILLING_SKILL, "a10", hook_repo), agy_env)

    assert grilling.main(agy_prompt("", "sub", hook_repo, root="a10"), agy_env) == ("", "", 0)
    assert (pending(agy_env, "a10").exists(), armed(agy_env, "a10").exists()) == (True, False)
    assert RULES in agy_context(agy_prompt("", "a10", hook_repo, invocation=2), agy_env)


def test_on_antigravity_the_message_names_agy_s_ask_tool_and_its_flow_commands(hook_repo,
                                                                              agy_env):
    hold_flow(hook_repo, slug="x", phase="review", issue=7)

    text = agy_context(agy_prompt("/grill-me", "a11", hook_repo), agy_env)

    assert ("the flow for #7 is active in this checkout, at phase review" in text,
            "point the user to %s." % AGY_NEXT_REDO in text,
            "Ask the closing questions with the ask_question tool." in text,
            "/orchestrator:" in text, "AskUserQuestion" in text) == (True, True, True, False, False)


def test_on_antigravity_a_pending_marker_beside_the_grilling_marker_is_deleted_unsent(
        hook_repo, agy_env):
    armed(agy_env, "a12").write_text("")
    pending(agy_env, "a12").write_text("closing")

    assert grilling.main(agy_prompt("", "a12", hook_repo, invocation=1), agy_env) == ("", "", 0)
    assert (pending(agy_env, "a12").exists(), armed(agy_env, "a12").exists()) == (False, True)


@pytest.mark.skipif(os.geteuid() == 0, reason="root writes in any directory")
def test_on_antigravity_a_failed_pending_write_sends_nothing_and_exits_0(hook_repo, agy_env):
    Path(agy_env["TMPDIR"]).chmod(0o500)
    try:
        out, _, status = grilling.main(agy_read(GRILLING_SKILL, "a13", hook_repo), agy_env)
    finally:
        Path(agy_env["TMPDIR"]).chmod(0o700)

    assert (out, status, pending(agy_env, "a13").exists()) == ("", 0, False)


@pytest.mark.skipif(os.geteuid() == 0, reason="root writes in any directory")
def test_on_antigravity_a_failed_grilling_marker_write_sends_nothing_and_keeps_it_pending(
        hook_repo, agy_env):
    pending(agy_env, "a14").write_text("closing")
    Path(agy_env["TMPDIR"]).chmod(0o500)
    try:
        out, err, status = grilling.main(agy_prompt("", "a14", hook_repo, invocation=1), agy_env)
    finally:
        Path(agy_env["TMPDIR"]).chmod(0o700)

    assert (out, status, str(armed(agy_env, "a14")) in err) == ("", 1, True)
    assert (pending(agy_env, "a14").read_text(), armed(agy_env, "a14").exists()) == \
        ("closing", False)


def test_on_antigravity_a_failed_pending_delete_still_sends_once_and_its_retry_sends_nothing(
        hook_repo, agy_env):
    # A directory in the pending marker's place: present, but no file
    # os.remove can delete.
    (pending(agy_env, "a15") / "stuck").mkdir(parents=True)

    out, err, status = grilling.main(agy_prompt("", "a15", hook_repo, invocation=1), agy_env)

    assert (RULES in json.loads(out)["injectSteps"][0]["systemMessage"]["systemMessage"],
            str(pending(agy_env, "a15")) in err, status) == (True, True, 0)
    out, err, status = grilling.main(agy_prompt("", "a15", hook_repo, invocation=2), agy_env)
    assert (out, str(pending(agy_env, "a15")) in err, status) == ("", True, 0)
