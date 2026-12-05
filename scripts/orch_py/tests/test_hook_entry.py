"""The hook entry, scripts/orch_py/hook.py <hook>, and its wiring in
hooks/hooks.json, end to end: each hooks.json command line is read from the
file and run in a subprocess as the host runs it, through `sh -c` with
CLAUDE_PLUGIN_ROOT set to this checkout's root."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import (agy_event, ask_payload, bash_event, edit_event, foreign_imports,
                      hook_marker, needs_stdlib_module_names, path_without, prompt_event,
                      skill_event, start_event, stop_payload)
from hook import HOOKS

PLUGIN_ROOT = Path(__file__).resolve().parents[3]
HOOK_PY = PLUGIN_ROOT / "scripts" / "orch_py" / "hook.py"
HOOKS_JSON = PLUGIN_ROOT / "hooks" / "hooks.json"


def python_hook(hook):
    """The hooks.json command running hook.py <hook>."""
    return 'python3 "${CLAUDE_PLUGIN_ROOT}/scripts/orch_py/hook.py" %s' % hook


# Every event of hooks.json, each with its matchers (None for none) and the
# commands under each, in order: each command names the <hook> argument of the
# bash script it ran before (hook-<name>.sh is hook.py <name>, but
# hook-paste-stop-guard.sh, paste_stop_guard, and hook-bash.sh, bash_guard).
EXPECTED_HOOKS = {
    "PostToolUse": [("Skill", [python_hook("grilling"), python_hook("quick_implement")])],
    "UserPromptSubmit": [(None, [python_hook("grilling")])],
    "SessionStart": [("clear", [python_hook("session_start")])],
    "PreToolUse": [
        ("Edit|Write|MultiEdit|NotebookEdit", [python_hook("guard")]),
        ("Bash", [python_hook("bash_guard")]),
        ("AskUserQuestion", [python_hook("paste_guard")]),
    ],
    "Stop": [(None, [python_hook("paste_stop_guard")])],
}


def wiring():
    """hooks.json as EXPECTED_HOOKS spells it: each event's matchers and the
    command of each hook under them."""
    events = json.loads(HOOKS_JSON.read_text())["hooks"]
    return {
        event: [(group.get("matcher"),
                 [entry["command"] for entry in group["hooks"] if entry["type"] == "command"])
                for group in groups]
        for event, groups in events.items()
    }


def test_each_event_and_matcher_runs_the_hook_argument_of_the_script_it_ran_before():
    assert wiring() == EXPECTED_HOOKS


def command_of(hook):
    """The one hooks.json command line running hook.py <hook>, read from the
    file."""
    lines = {command for groups in wiring().values() for _, commands in groups
             for command in commands if command.endswith("/hook.py\" " + hook)}
    assert len(lines) == 1, lines
    return lines.pop()


def run_line(command, stdin_text, tmp_path, path=None, env=None):
    """<command> run as the host runs a hook: `sh -c`, CLAUDE_PLUGIN_ROOT the
    plugin root, TMPDIR tmp_path, the payload on stdin, <env> added to the
    environment. Its stdout, stderr and exit status."""
    env = dict(dict(os.environ, CLAUDE_PLUGIN_ROOT=str(PLUGIN_ROOT), TMPDIR=str(tmp_path),
                    PYTHONDONTWRITEBYTECODE="1"), **(env or {}))
    if path is not None:
        env["PATH"] = path
    run = subprocess.run(["sh", "-c", command], input=stdin_text.encode(), env=env,
                         cwd=str(tmp_path), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         timeout=30)
    return run.stdout.decode(), run.stderr.decode(), run.returncode


def test_the_quick_implement_line_deletes_the_grilling_marker(tmp_path):
    grilling = hook_marker(tmp_path, "grilling", "e1")
    grilling.write_text("")
    payload = skill_event("orchestrator:orch-quick-implement", "e1")

    answer = run_line(command_of("quick_implement"), payload, tmp_path)

    assert (answer, grilling.exists()) == (("", "", 0), False)


def test_the_session_start_line_deletes_both_markers_with_no_jq_on_path(tmp_path):
    markers = [hook_marker(tmp_path, kind, "e2") for kind in ("grilling", "planning")]
    for marker in markers:
        marker.write_text("")
    payload = start_event("clear", "e2")

    answer = run_line(command_of("session_start"), payload, tmp_path,
                      path=path_without(tmp_path, "jq"))

    assert (answer, [marker.exists() for marker in markers]) == (("", "", 0), [False, False])


def test_the_guard_line_denies_a_source_edit_in_an_armed_session(tmp_path, hook_repo):
    hook_marker(tmp_path, "grilling", "e3").write_text("")
    payload = edit_event(hook_repo / "src" / "x.ts", hook_repo, "e3")

    out, err, status = run_line(command_of("guard"), payload, tmp_path)

    assert (json.loads(out or "{}").get("hookSpecificOutput", {}).get("permissionDecision"),
            err, status) == ("deny", "", 0)


@pytest.mark.parametrize("event, kind, payload_of", [
    ("PostToolUse", "grilling", lambda repo: skill_event("mattpocock-skills:grilling", "e3", repo)),
    ("UserPromptSubmit", "planning", lambda repo: prompt_event("$grill-me x", "e3", repo)),
], ids=["skill", "junie-prompt"])
def test_the_grilling_line_injects_the_planning_message_on_both_its_events(tmp_path, hook_repo,
                                                                           event, kind, payload_of):
    out, err, status = run_line(command_of("grilling"), payload_of(hook_repo), tmp_path)

    assert (json.loads(out)["hookSpecificOutput"]["hookEventName"],
            "Do NOT offer to implement" in json.loads(out)["additionalContext"], err, status,
            hook_marker(tmp_path, kind, "e3").exists()) == (event, True, "", 0, True)


def armed_transcript(tmp_path):
    """A transcript armed by a passing spec-review check, its view never
    pasted, with the view.md it names."""
    view = tmp_path / "round" / "view.md"
    view.parent.mkdir()
    view.write_text("## The batch\n\n1. Fidelity: name the seam\n")
    result = "batch.md passes: 1 items; it is saved in %s" % view
    transcript = tmp_path / "armed.jsonl"
    transcript.write_text(json.dumps({"type": "user", "message": {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": "toolu_c", "content": result}]}}) + "\n")
    return transcript, view


def test_the_paste_guard_line_denies_an_ask_before_the_view_is_pasted(tmp_path):
    transcript, view = armed_transcript(tmp_path)
    out, err, status = run_line(command_of("paste_guard"), ask_payload(transcript), tmp_path,
                                env={"ORCH_PASTE_GUARD_WAIT": "0"})

    assert (json.loads(out)["hookSpecificOutput"]["permissionDecision"], err, status) == \
        ("deny", "", 0)
    assert str(view) in json.loads(out)["reason"]


def test_the_paste_stop_guard_line_blocks_a_turn_end_before_the_view_is_pasted(tmp_path):
    transcript, view = armed_transcript(tmp_path)
    out, err, status = run_line(command_of("paste_stop_guard"), stop_payload(transcript), tmp_path,
                                env={"ORCH_PASTE_GUARD_WAIT": "0"})

    assert (json.loads(out)["decision"], err, status) == ("block", "", 0)
    assert str(view) in json.loads(out)["reason"]


def test_the_bash_guard_line_denies_a_subagent_s_unfed_stdin_read(tmp_path):
    payload = bash_event("echo a; cat", agent="orchestrator:orch-implementer")

    out, err, status = run_line(command_of("bash_guard"), payload, tmp_path,
                                env={"ORCH_AUTOPILOT": ""})

    assert (json.loads(out)["reason"], err, status) == (
        "This Bash call reads stdin, which nothing will feed, so it would hang: 'cat'."
        " Supply input with a heredoc, <<<, a pipe or </dev/null.", "", 0)


@pytest.fixture(scope="module")
def plugin_at_mode_644(tmp_path_factory):
    """A copy of the plugin's Python, every .py file at mode 644, as a host
    that drops the execute bit leaves it (the #142 rule in
    docs/host-capabilities.md, "Execute bit"): the copy's root. Built once
    for the module: a run only reads it, writing no bytecode
    (PYTHONDONTWRITEBYTECODE) and its markers under each test's TMPDIR."""
    root = tmp_path_factory.mktemp("plugin")
    shutil.copytree(HOOK_PY.parent, root / "scripts" / "orch_py",
                    ignore=shutil.ignore_patterns("__pycache__", "tests"))
    for path in root.rglob("*.py"):
        path.chmod(0o644)
    return root


@pytest.mark.parametrize("hook", sorted({command.rsplit(" ", 1)[1]
                                         for groups in wiring().values()
                                         for _, commands in groups for command in commands}))
def test_each_hooks_json_command_runs_with_its_script_at_mode_644(
        tmp_path, plugin_at_mode_644, hook):
    root = plugin_at_mode_644
    payload = {"hook_event_name": "PreToolUse", "tool_name": "Skill", "session_id": "exec644",
               "cwd": str(tmp_path), "tool_input": {"skill": "mattpocock-skills:tdd"}}
    if hook == "guard":
        payload = dict(payload, tool_name="Edit", tool_input={"file_path": str(tmp_path / "x.ts")})

    _, err, status = run_line(command_of(hook), json.dumps(payload), tmp_path,
                              env={"CLAUDE_PLUGIN_ROOT": str(root), "ORCH_PASTE_GUARD_WAIT": "0"})

    assert (err, status) == ("", 0)


def run_entry(tmp_path, *argv):
    """hook.py <argv> run on this interpreter, stdin empty: its stdout,
    stderr and exit status."""
    run = subprocess.run([sys.executable, str(HOOK_PY), *argv], stdin=subprocess.DEVNULL,
                         cwd=str(tmp_path), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"), timeout=30)
    return run.stdout.decode(), run.stderr.decode(), run.returncode


@pytest.mark.parametrize("argv, named", [
    ((), ""),
    (("nope",), " nope"),
    (("orch",), " orch"),
    (("core",), " core"),
], ids=["no-argument", "unknown", "package-name", "core-module"])
def test_a_missing_or_unknown_hook_is_a_non_blocking_error_naming_it(tmp_path, argv, named):
    assert run_entry(tmp_path, *argv) == ("", "orch: hook.py: unknown hook%s\n" % named, 1)


def test_the_entry_reads_a_payload_that_is_not_utf_8_as_no_object(tmp_path):
    run = subprocess.run([sys.executable, str(HOOK_PY), "session_start"], input=b"\xff\xfe{",
                         cwd=str(tmp_path), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         env=dict(os.environ, TMPDIR=str(tmp_path)), timeout=30)

    assert (run.stdout, run.stderr, run.returncode) == (b"", b"", 0)


@needs_stdlib_module_names
def test_the_entry_and_the_hook_package_import_only_the_standard_library_and_orch():
    files = [HOOK_PY, *sorted((HOOK_PY.parent / "orch" / "hooks").glob("*.py"))]

    assert foreign_imports(files) == {}


@pytest.mark.parametrize("argv, named", [
    (("session_start", "--host", "nope"), " nope"),
    (("session_start", "--host", "claude"), " claude"),
    (("session_start", "--host"), ""),
], ids=["unknown", "claude", "no-value"])
def test_a_host_other_than_antigravity_is_a_non_blocking_error_naming_it(tmp_path, argv, named):
    assert run_entry(tmp_path, *argv) == ("", "orch: hook.py: unknown host%s\n" % named, 1)


def test_a_host_before_the_hook_name_is_refused_as_an_unknown_hook(tmp_path):
    assert run_entry(tmp_path, "--host", "antigravity", "session_start") == \
        ("", "orch: hook.py: unknown hook --host\n", 1)


# --- Antigravity's root hooks.json --------------------------------------------

ROOT_HOOKS_JSON = PLUGIN_ROOT / "hooks.json"


def agy_handler(hook):
    """A root hooks.json handler running hook.py <hook> for Antigravity."""
    return {"type": "command",
            "command": "python3 scripts/orch_py/hook.py %s --host antigravity" % hook}


# agy's write and edit tools, the CLI's and the IDE's: one guard group each.
AGY_WRITE_TOOLS = ("write_file", "edit_file", "replace_file_content",
                   "multi_replace_file_content", "write_to_file")

# The root hooks.json, agy's own, exactly: SessionStart, PreInvocation and
# Stop hold handlers directly; PreToolUse and PostToolUse hold one
# {matcher, hooks} group per tool name.
EXPECTED_ROOT_HOOKS = {"hooks": {
    "SessionStart": [agy_handler("session_start")],
    "PreInvocation": [agy_handler("grilling"), agy_handler("quick_implement")],
    "PreToolUse": [{"matcher": "run_command", "hooks": [agy_handler("bash_guard")]},
                   {"matcher": "ask_question", "hooks": [agy_handler("paste_guard")]}] + [
        {"matcher": tool, "hooks": [agy_handler("guard")]} for tool in AGY_WRITE_TOOLS],
    "PostToolUse": [{"matcher": "read_file",
                     "hooks": [agy_handler("grilling"), agy_handler("quick_implement")]}],
    "Stop": [agy_handler("paste_stop_guard")],
}}


def test_the_root_hooks_json_is_agy_s_layout_with_each_event_s_handlers():
    assert json.loads(ROOT_HOOKS_JSON.read_text()) == EXPECTED_ROOT_HOOKS


def root_commands():
    """Every command line of the root hooks.json, a flat event's handlers'
    and a tool event's groups' alike."""
    commands = []
    for entries in json.loads(ROOT_HOOKS_JSON.read_text())["hooks"].values():
        for entry in entries:
            handlers = entry["hooks"] if "matcher" in entry else [entry]
            commands.extend(handler["command"] for handler in handlers)
    return commands


def test_each_root_hooks_json_line_names_a_hook_of_hook_py_for_the_antigravity_host():
    shapes = [command.split(" ") for command in root_commands()]

    assert [(words[:2], words[2] in HOOKS, words[3:]) for words in shapes] == \
        [(["python3", "scripts/orch_py/hook.py"], True, ["--host", "antigravity"])] * len(shapes)


def root_command_of(hook):
    """The one root hooks.json command line running hook.py <hook>."""
    lines = {command for command in root_commands() if command.split(" ")[2] == hook}
    assert len(lines) == 1, lines
    return lines.pop()


def run_agy_line(command, stdin_text, tmp_path):
    """<command> run as agy runs a plugin's hook: `sh -c` from the plugin
    root, PLUGIN_ROOT set to it, TMPDIR tmp_path, the payload on stdin. Its
    stdout, stderr and exit status."""
    env = dict(os.environ, PLUGIN_ROOT=str(PLUGIN_ROOT), TMPDIR=str(tmp_path),
               ANTIGRAVITY_CONVERSATION_ID="agy", PYTHONDONTWRITEBYTECODE="1")
    run = subprocess.run(["sh", "-c", command], input=stdin_text.encode(), env=env,
                         cwd=str(PLUGIN_ROOT), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         timeout=30)
    return run.stdout.decode(), run.stderr.decode(), run.returncode


def test_the_root_session_start_line_deletes_a_root_session_s_markers_writing_nothing(tmp_path):
    markers = [hook_marker(tmp_path, kind, "a1") for kind in ("grilling", "planning")]
    for marker in markers:
        marker.write_text("")

    answer = run_agy_line(root_command_of("session_start"), agy_event("SessionStart", "a1"),
                          tmp_path)

    assert (answer, [marker.exists() for marker in markers]) == (("", "", 0), [False, False])


def test_a_hooks_json_line_ignores_an_inherited_antigravity_host(tmp_path):
    markers = [hook_marker(tmp_path, kind, "e4") for kind in ("grilling", "planning")]
    for marker in markers:
        marker.write_text("")

    answer = run_line(command_of("session_start"), start_event("clear", "e4"), tmp_path,
                      env={"ORCH_HOOK_HOST": "antigravity"})

    assert (answer, [marker.exists() for marker in markers]) == (("", "", 0), [False, False])


def test_a_hooks_json_guard_line_writes_claude_code_s_deny_under_an_inherited_host(
        tmp_path, hook_repo):
    hook_marker(tmp_path, "grilling", "e5").write_text("")
    payload = edit_event(hook_repo / "src" / "x.ts", hook_repo, "e5")

    out, err, status = run_line(command_of("guard"), payload, tmp_path,
                                env={"ORCH_HOOK_HOST": "antigravity"})

    assert (json.loads(out or "{}").get("hookSpecificOutput", {}).get("permissionDecision"),
            err, status) == ("deny", "", 0)


def run_command_event(conversation, root, command):
    """agy's PreToolUse payload on run_command running <command>, from
    <conversation> under root session <root>."""
    return agy_event("PreToolUse", conversation, root, toolCall={
        "name": "run_command", "args": {"CommandLine": command, "WaitMsBeforeAsync": 500}})


def test_the_root_run_command_line_denies_a_subagent_s_pgrep_in_agy_s_shape(tmp_path):
    out, err, status = run_agy_line(root_command_of("bash_guard"),
                                    run_command_event("sub", "a2", "pgrep x"), tmp_path)

    assert (json.loads(out or "{}").get("decision"), err, status) == ("deny", "", 0)


def test_the_root_run_command_line_passes_a_root_session_s_command_writing_nothing(tmp_path):
    assert run_agy_line(root_command_of("bash_guard"), run_command_event("a3", "a3", "cat"),
                        tmp_path) == ("", "", 0)


def test_the_root_grilling_lines_send_a_read_s_pending_message_as_inject_steps(tmp_path,
                                                                               hook_repo):
    grilling_skill = "/opt/skills/grilling/SKILL.md"
    read = agy_event("PostToolUse", "a2", cwd=str(hook_repo),
                     toolCall={"name": "read_file", "args": {"Path": grilling_skill}})
    call = agy_event("PreInvocation", "a2", cwd=str(hook_repo), invocationNum=1,
                     lastUserInput="go on")

    recorded = run_agy_line(root_command_of("grilling"), read, tmp_path)
    out, err, status = run_agy_line(root_command_of("grilling"), call, tmp_path)

    assert recorded == ("", "", 0)
    assert ("Do NOT offer to implement" in
            json.loads(out)["injectSteps"][0]["systemMessage"]["systemMessage"], err, status,
            hook_marker(tmp_path, "grilling", "a2").exists()) == (True, "", 0, True)


def test_the_root_grilling_line_writes_nothing_on_a_call_with_nothing_to_send(tmp_path,
                                                                              hook_repo):
    call = agy_event("PreInvocation", "a3", cwd=str(hook_repo), invocationNum=0,
                     lastUserInput="fix the bug")

    assert run_agy_line(root_command_of("grilling"), call, tmp_path) == ("", "", 0)


@pytest.mark.parametrize("hook, payload", [
    ("paste_guard", agy_event("PreToolUse", "a4", toolCall={"name": "ask_question", "args": {}},
                              transcriptPath="/nonexistent/transcript_full.jsonl")),
    ("paste_stop_guard", agy_event("Stop", "a4", transcriptPath="/nonexistent",
                                   executionNum=0, continuationActive=False)),
], ids=["ask", "stop"])
def test_the_root_paste_guard_lines_pass_an_unarmed_session_writing_nothing(tmp_path, hook,
                                                                           payload):
    assert run_agy_line(root_command_of(hook), payload, tmp_path) == ("", "", 0)


def agy_write(conversation, tool, path, cwd):
    """agy's PreToolUse payload of a <tool> call writing <path>."""
    return agy_event("PreToolUse", conversation, cwd=str(cwd),
                     toolCall={"name": tool, "args": {"Path": str(path)}})


@pytest.mark.parametrize("tool", AGY_WRITE_TOOLS)
def test_the_root_guard_line_denies_a_planning_source_write_in_agy_s_shape(tmp_path, hook_repo,
                                                                           tool):
    hook_marker(tmp_path, "grilling", "a4").write_text("")

    out, err, status = run_agy_line(root_command_of("guard"),
                                    agy_write("a4", tool, hook_repo / "src/x.ts", hook_repo),
                                    tmp_path)

    assert (list(json.loads(out or "{}")), json.loads(out or "{}").get("decision"), err,
            status) == (["decision", "reason"], "deny", "", 0)


def test_the_root_guard_line_lets_another_tool_through_writing_nothing(tmp_path, hook_repo):
    hook_marker(tmp_path, "grilling", "a5").write_text("")
    payload = agy_write("a5", "read_file", hook_repo / "src/x.ts", hook_repo)

    assert run_agy_line(root_command_of("guard"), payload, tmp_path) == ("", "", 0)


def test_the_root_quick_implement_line_lifts_the_guard_on_a_read_of_the_plugin_s_skill_file(
        tmp_path):
    grilling_marker = hook_marker(tmp_path, "grilling", "a6")
    grilling_marker.write_text("")
    read = agy_event("PostToolUse", "a6", toolCall={"name": "read_file", "args": {
        "Path": str(PLUGIN_ROOT / "skills/orch-quick-implement/SKILL.md")}})

    answer = run_agy_line(root_command_of("quick_implement"), read, tmp_path)

    assert (answer, grilling_marker.exists()) == (("", "", 0), False)
