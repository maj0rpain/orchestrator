"""What a hook call with no planning message to send loads: the grilling
hook, and the quick-implementation hook's Antigravity PreInvocation check,
each run in a fresh interpreter, since this pytest process has already
imported every module. A call that returns before it looks up the repo root
leaves the planning message's whole stack unloaded (#5083). And what every
hook call loads before its hook says anything: hook.py run as a hook line
runs it leaves the standard library's slow starters unloaded (#5224)."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import (agy_prompt, agy_read, bash_event, claude_prompt_event, edit_event,
                      hook_marker, prompt_event, skill_event)

PACKAGE_ROOT = Path(__file__).resolve().parent.parent

# The planning message's stack: the flow state, git and triage-label modules,
# and everything they import.
MESSAGE_STACK = ("orch.flow_state", "orch.git", "orch.triage_labels", "orch.base", "orch.gh",
                 "orch.repo", "orch.phases", "orch.session_log", "orch.autopilot_session")

# Runs the main of the hook module named argv[2] on stdin argv[3] and the
# env of JSON argv[4], then prints its result and which of the modules named
# after it were loaded, as one JSON object.
RUN_HOOK = """
import importlib, json, sys
sys.path.insert(0, sys.argv[1])
result = importlib.import_module(sys.argv[2]).main(sys.argv[3], json.loads(sys.argv[4]))
print(json.dumps({"result": list(result),
                  "loaded": [m for m in sys.argv[5:] if m in sys.modules]}))
"""


def run_hook(module, payload, env, watched):
    """<module>'s main run on <payload> and <env> in a fresh interpreter: its
    result as a list, and the modules of <watched> it left loaded."""
    run = subprocess.run([sys.executable, "-c", RUN_HOOK, str(PACKAGE_ROOT), module, payload,
                          json.dumps(env), *watched],
                         stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30,
                         check=True)
    ran = json.loads(run.stdout)
    return ran["result"], ran["loaded"]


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
    pytest.param(skill_event("mattpocock-skills:grilling", "sent", "/"), "hook_env",
                 id="claude-grilling-already-sent"),
])
def test_a_grilling_call_with_nothing_to_send_leaves_the_message_stack_unloaded(
        request, payload, env_fixture):
    env = request.getfixturevalue(env_fixture)
    hook_marker(env["TMPDIR"], "grilling", "sent").write_text("")

    assert run_hook("orch.hooks.grilling", payload, env, MESSAGE_STACK) == (["", "", 0], [])


def test_quick_implement_s_prompt_check_loads_neither_the_grilling_hook_nor_its_stack(agy_env):
    assert run_hook("orch.hooks.quick_implement", agy_prompt("hello", "c1", "/"), agy_env,
                    ("orch.hooks.grilling",) + MESSAGE_STACK) == (["", "", 0], [])


# The standard-library modules slow to import that no hook needs before its
# own work: dataclasses brings inspect, ast and re with it.
SLOW_STARTERS = ("dataclasses", "re", "typing")

# Runs hook.py, the file argv[1], as its own program with the hook name
# argv[2], its directory first on sys.path as Python puts a script's, then
# writes to stderr which of the modules named after them were loaded. It
# imports nothing itself, so what is loaded is the hook call's.
RUN_ENTRY = """
import sys
entry, hook, watched = sys.argv[1], sys.argv[2], sys.argv[3:]
sys.path[0] = entry.rpartition("/")[0]
sys.argv = [entry, hook]
try:
    exec(compile(open(entry).read(), entry, "exec"), {"__name__": "__main__", "__file__": entry})
finally:
    sys.stderr.write(" ".join(m for m in watched if m in sys.modules))
"""


@pytest.mark.parametrize("hook, payload", [
    pytest.param("bash_guard", bash_event("git status", agent=None), id="bash-guard-main-session"),
    pytest.param("guard", edit_event("/tmp/a.py", "/"), id="guard-unarmed"),
    pytest.param("paste_guard", json.dumps({"hook_event_name": "PreToolUse",
                                            "tool_name": "AskUserQuestion"}),
                 id="paste-guard-naming-no-transcript"),
])
def test_a_guard_call_that_allows_at_once_loads_no_slow_starter(hook_env, hook, payload):
    run = subprocess.run(
        [sys.executable, "-S", "-c", RUN_ENTRY, str(PACKAGE_ROOT / "hook.py"), hook,
         *SLOW_STARTERS],
        input=payload, env=hook_env, capture_output=True, text=True, timeout=30)

    assert (run.returncode, run.stdout, run.stderr) == (0, "", "")
