"""The hook entry, scripts/orch_py/hook.py <hook>, and its wiring in
hooks/hooks.json, end to end: each hooks.json command line is read from the
file and run in a subprocess as the host runs it, through `sh -c` with
CLAUDE_PLUGIN_ROOT set to this checkout's root."""
from __future__ import annotations

import ast
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import git_repo, path_without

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
    grilling = tmp_path / "orchestrator-grilling-e1"
    grilling.write_text("")
    payload = json.dumps({"hook_event_name": "PostToolUse", "tool_name": "Skill",
                          "session_id": "e1",
                          "tool_input": {"skill": "orchestrator:orch-quick-implement"}})

    answer = run_line(command_of("quick_implement"), payload, tmp_path)

    assert (answer, grilling.exists()) == (("", "", 0), False)


def test_the_session_start_line_deletes_both_markers_with_no_jq_on_path(tmp_path):
    markers = [tmp_path / ("orchestrator-%s-e2" % kind) for kind in ("grilling", "planning")]
    for marker in markers:
        marker.write_text("")
    payload = json.dumps({"hook_event_name": "SessionStart", "session_id": "e2",
                          "source": "clear"})

    answer = run_line(command_of("session_start"), payload, tmp_path,
                      path=path_without(tmp_path, "jq"))

    assert (answer, [marker.exists() for marker in markers]) == (("", "", 0), [False, False])


def test_the_guard_line_denies_a_source_edit_in_an_armed_session(tmp_path):
    (tmp_path / "orchestrator-grilling-e3").write_text("")
    repo = tmp_path / "repo"
    git_repo(repo)
    payload = json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Edit",
                          "session_id": "e3", "cwd": str(repo),
                          "tool_input": {"file_path": str(repo / "src" / "x.ts")}})

    out, err, status = run_line(command_of("guard"), payload, tmp_path)

    assert (json.loads(out or "{}").get("hookSpecificOutput", {}).get("permissionDecision"),
            err, status) == ("deny", "", 0)


@pytest.mark.parametrize("event, payload", [
    ("PostToolUse", {"hook_event_name": "PostToolUse", "tool_name": "Skill", "session_id": "e3",
                     "tool_input": {"skill": "mattpocock-skills:grilling"}}),
    ("UserPromptSubmit", {"hook_event_name": "UserPromptSubmit", "session_id": "e3",
                          "cwd": "/home/u/.junie", "prompt": "$grill-me x"}),
], ids=["skill", "junie-prompt"])
def test_the_grilling_line_injects_the_planning_message_on_both_its_events(tmp_path, event,
                                                                           payload):
    repo = tmp_path / "repo"
    git_repo(repo)
    where = "project_path" if event == "UserPromptSubmit" else "cwd"
    payload = dict(payload, **{where: str(repo)})
    kind = "planning" if event == "UserPromptSubmit" else "grilling"

    out, err, status = run_line(command_of("grilling"), json.dumps(payload), tmp_path)

    assert (json.loads(out)["hookSpecificOutput"]["hookEventName"],
            "Do NOT offer to implement" in json.loads(out)["additionalContext"], err, status,
            (tmp_path / ("orchestrator-%s-e3" % kind)).exists()) == (event, True, "", 0, True)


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
    payload = json.dumps({"hook_event_name": "PreToolUse", "tool_name": "AskUserQuestion",
                          "session_id": "e3", "transcript_path": str(transcript),
                          "tool_input": {"questions": []}})

    out, err, status = run_line(command_of("paste_guard"), payload, tmp_path,
                                env={"ORCH_PASTE_GUARD_WAIT": "0"})

    assert (json.loads(out)["hookSpecificOutput"]["permissionDecision"], err, status) == \
        ("deny", "", 0)
    assert str(view) in json.loads(out)["reason"]


def test_the_paste_stop_guard_line_blocks_a_turn_end_before_the_view_is_pasted(tmp_path):
    transcript, view = armed_transcript(tmp_path)
    payload = json.dumps({"hook_event_name": "Stop", "session_id": "e4",
                          "transcript_path": str(transcript), "stop_hook_active": False})

    out, err, status = run_line(command_of("paste_stop_guard"), payload, tmp_path,
                                env={"ORCH_PASTE_GUARD_WAIT": "0"})

    assert (json.loads(out)["decision"], err, status) == ("block", "", 0)
    assert str(view) in json.loads(out)["reason"]


def test_the_bash_guard_line_denies_a_subagent_s_unfed_stdin_read(tmp_path):
    payload = json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Bash",
                          "agent_type": "orchestrator:orch-implementer",
                          "permission_mode": "default", "tool_input": {"command": "echo a; cat"}})

    out, err, status = run_line(command_of("bash_guard"), payload, tmp_path,
                                env={"ORCH_AUTOPILOT": ""})

    assert (json.loads(out)["reason"], err, status) == (
        "This Bash call reads stdin, which nothing will feed, so it would hang: 'cat'."
        " Supply input with a heredoc, <<<, a pipe or </dev/null.", "", 0)


def test_every_hooks_json_command_runs_hook_py_through_python3():
    commands = {command for groups in wiring().values() for _, commands in groups
                for command in commands}

    assert sorted(command.split(" ")[:2] for command in commands) == \
        [["python3", '"${CLAUDE_PLUGIN_ROOT}/scripts/orch_py/hook.py"']] * len(commands)


def plugin_at_mode_644(tmp_path):
    """A copy of the plugin's Python under <tmp_path>/plugin, every .py file
    at mode 644, as a host that drops the execute bit leaves it (the #142
    rule in docs/host-capabilities.md, "Execute bit"): the copy's root."""
    root = tmp_path / "plugin"
    shutil.copytree(HOOK_PY.parent, root / "scripts" / "orch_py",
                    ignore=shutil.ignore_patterns("__pycache__", "tests"))
    for path in root.rglob("*.py"):
        path.chmod(0o644)
    return root


@pytest.mark.parametrize("hook", sorted({command.rsplit(" ", 1)[1]
                                         for groups in wiring().values()
                                         for _, commands in groups for command in commands}))
def test_each_hooks_json_command_runs_with_its_script_at_mode_644(tmp_path, hook):
    root = plugin_at_mode_644(tmp_path)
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


def imported_roots(path):
    """The top-level name of every module <path> imports."""
    tree = ast.parse(path.read_text())
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            names.add(node.module.split(".")[0])
    return names


@pytest.mark.skipif(not hasattr(sys, "stdlib_module_names"), reason="needs Python 3.10")
def test_the_entry_and_the_hook_package_import_only_the_standard_library_and_orch():
    files = [HOOK_PY, *sorted((HOOK_PY.parent / "orch" / "hooks").glob("*.py"))]

    assert {path.name: sorted(imported_roots(path) - set(sys.stdlib_module_names) - {"orch"})
            for path in files} == {path.name: [] for path in files}
