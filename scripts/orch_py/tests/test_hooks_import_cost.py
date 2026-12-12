"""What a hook call with no planning message to send loads: the grilling
hook, and the quick-implementation hook's Antigravity PreInvocation check,
each run in a fresh interpreter, since this pytest process has already
imported every module. A call that returns before it looks up the repo root
leaves the planning message's whole stack unloaded (#5083). And what every
hook call loads before its hook says anything: hook.py run as a hook line
runs it leaves the standard library's slow starters unloaded (#5224), and each
guard call that allows at once leaves json and its own later branches' modules
unloaded too, as orch.sh help leaves typing and dataclasses (#5222). Two
more test the probe helpers themselves: run_entry writes no bytecode, and
fresh_loaded fails a probe that ends before its report."""
from __future__ import annotations

import json
import subprocess
import sys

import pytest

from conftest import (PACKAGE_ROOT, agy_prompt, agy_read, bash_event, claude_prompt_event,
                      edit_event, fresh_loaded, hook_marker, prompt_event, skill_event)


# The planning message's stack: the flow state, git and triage-label modules,
# and everything they import.
MESSAGE_STACK = ("orch.flow_state", "orch.git", "orch.triage_labels", "orch.base", "orch.gh",
                 "orch.repo", "orch.phases", "orch.session_log", "orch.autopilot_session")

# Runs the main of the hook module named argv[1] on stdin argv[2] and the
# env of JSON argv[3], then prints its result as JSON.
RUN_HOOK = """
import importlib, json, sys
result = importlib.import_module(sys.argv[1]).main(sys.argv[2], json.loads(sys.argv[3]))
print(json.dumps(list(result)))
"""


def run_hook(module, payload, env, watched):
    """<module>'s main run on <payload> and <env> in a fresh interpreter: its
    result as a list, and the modules of <watched> it left loaded."""
    printed, loaded = fresh_loaded(RUN_HOOK, module, payload, json.dumps(env), watched=watched)
    return json.loads(printed), loaded


@pytest.mark.parametrize("payload, env_fixture", [
    pytest.param(claude_prompt_event("hello", "s1", "/"), "hook_env", id="claude-user-prompt"),
    pytest.param(skill_event("mattpocock-skills:tdd", "s1", "/"), "hook_env",
                 id="claude-other-skill"),
    pytest.param(agy_prompt("hello", "c1", "/"), "agy_env",
                 id="agy-prompt-naming-no-entry-point"),
    pytest.param(agy_read("/etc/hostname", "c1", "/"), "agy_env",
                 id="agy-read-of-no-planning-skill"),
    pytest.param(prompt_event("hello", "s1", "/"), "hook_env",
                 id="junie-prompt-naming-no-entry-point"),
])
def test_a_grilling_call_with_nothing_to_send_leaves_the_message_stack_unloaded(
        request, payload, env_fixture):
    env = request.getfixturevalue(env_fixture)

    assert run_hook("orch.hooks.grilling", payload, env, MESSAGE_STACK) == (["", "", 0], [])


def test_a_grilling_call_already_sent_leaves_the_message_stack_unloaded(hook_env):
    hook_marker(hook_env["TMPDIR"], "grilling", "sent").write_text("")

    assert run_hook("orch.hooks.grilling", skill_event("mattpocock-skills:grilling", "sent", "/"),
                    hook_env, MESSAGE_STACK) == (["", "", 0], [])


def test_quick_implement_s_prompt_check_loads_neither_the_grilling_hook_nor_its_stack(agy_env):
    assert run_hook("orch.hooks.quick_implement", agy_prompt("hello", "c1", "/"), agy_env,
                    ("orch.hooks.grilling",) + MESSAGE_STACK) == (["", "", 0], [])


# The standard-library modules slow to import that no hook needs before its
# own work: dataclasses brings inspect, ast and re with it.
SLOW_STARTERS = ("dataclasses", "re", "typing")

# Runs the entry file argv[1] (hook.py or orch_entry.py) as its own program
# with the argument argv[2], its directory first on sys.path as Python puts a
# script's, then writes to stderr which of the modules named after them were
# loaded. It imports nothing itself, so what is loaded is the entry call's.
RUN_ENTRY = """
import sys
entry, arg, watched = sys.argv[1], sys.argv[2], sys.argv[3:]
sys.path[0] = entry.rpartition("/")[0]
sys.argv = [entry, arg]
try:
    exec(compile(open(entry).read(), entry, "exec"), {"__name__": "__main__", "__file__": entry})
finally:
    sys.stderr.write(" ".join(m for m in watched if m in sys.modules))
"""


def run_entry(entry, arg, payload, env, watched, cwd=None):
    """<entry>, a file beside hook.py, run with <arg> on stdin <payload>, env
    <env> and working directory <cwd> in a fresh interpreter started with -S,
    as a hook line and orch.sh start it, and with -B, so it writes no
    __pycache__ into the checkout whatever <env> holds: its exit status,
    stdout, and in place of its stderr the modules of <watched> it left
    loaded."""
    run = subprocess.run(
        [sys.executable, "-S", "-B", "-c", RUN_ENTRY, str(PACKAGE_ROOT / entry), arg, *watched],
        input=payload, env=env, cwd=cwd, capture_output=True, text=True, timeout=30)
    return run.returncode, run.stdout, run.stderr


# Each guard call that allows at once, with what it must leave unloaded: the
# slow starters, json, and the modules only its later branches need.
@pytest.mark.parametrize("hook, payload, extras", [
    pytest.param("bash_guard", bash_event("git status", agent=None), ("orch.hooks.bash_walk",),
                 id="bash-guard-main-session"),
    pytest.param("guard", edit_event("/tmp/a.py", "/"), ("orch.git", "orch.flow_state"),
                 id="guard-unarmed"),
    pytest.param("paste_guard", json.dumps({"hook_event_name": "PreToolUse",
                                            "tool_name": "AskUserQuestion"}), (),
                 id="paste-guard-naming-no-transcript"),
    pytest.param("paste_stop_guard", json.dumps({"hook_event_name": "Stop"}), (),
                 id="paste-stop-guard-naming-no-transcript"),
])
def test_a_guard_call_that_allows_at_once_loads_only_what_it_needs(hook_env, hook, payload, extras):
    watched = SLOW_STARTERS + ("json",) + extras

    assert run_entry("hook.py", hook, payload, hook_env, watched) == (0, "", "")


def test_orch_sh_help_loads_neither_typing_nor_dataclasses(hook_env, hook_repo):
    # re is not watched: help's git call imports subprocess, whose locale
    # import loads re on Python 3.11, though not on 3.14.
    returncode, _, loaded = run_entry("orch_entry.py", "help", "", hook_env,
                                      ("dataclasses", "typing"), cwd=hook_repo)

    assert (returncode, loaded) == (0, "")


def test_run_entry_writes_no_bytecode_whatever_env_it_is_given(hook_env, hook_repo, tmp_path):
    prefix = tmp_path / "pycache"
    prefix.mkdir()

    returncode = run_entry("orch_entry.py", "help", "",
                           dict(hook_env, PYTHONPYCACHEPREFIX=str(prefix)), (), cwd=hook_repo)[0]

    assert (returncode, list(prefix.rglob("*"))) == (0, [])


@pytest.mark.parametrize("exit_call", ["sys.exit(0)", "os._exit(0)"])
def test_fresh_loaded_fails_a_probe_that_ends_before_its_report(exit_call):
    code = ("import os, sys\nsys.stderr.write('probe ended early\\n')\nsys.stderr.flush()\n"
            + exit_call + "\n")

    with pytest.raises(AssertionError, match="probe ended early"):
        fresh_loaded(code, watched=("json",))
