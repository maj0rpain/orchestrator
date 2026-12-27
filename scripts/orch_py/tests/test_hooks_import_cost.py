"""What a hook call with no planning message to send loads: the grilling
hook, and the quick-implementation hook's Antigravity PreInvocation check,
their calls run one after another in one fresh interpreter, since this pytest
process has already imported every module. A call that returns before it looks
up the repo root leaves the planning message's whole stack unloaded (#5083).
And what every hook call loads before its hook says anything: hook.py run as a
hook line runs it, once per call in a second fresh interpreter, leaves the
standard library's slow starters unloaded (#5224), and each hook call that
returns at once - a guard call that allows, or a grilling call on Claude Code
or a quick-implementation call on any host that names no entry point and so
returns before it parses its payload (#5498, #6999) - leaves json and its own
later branches' modules unloaded too. That interpreter's last step imports the
Autopilot session module, as the bash guard does in every autopilot session,
which leaves typing unloaded (#5508).
And orch.sh help, in an interpreter of its own, leaves typing and dataclasses
unloaded (#5222).

What is loaded in a shared interpreter only grows, so the first call that
loads a watched module is the first one reported."""
from __future__ import annotations

import json
import subprocess
import sys

from conftest import (PACKAGE_ROOT, STEP_ROWS, agy_prompt, agy_read, bash_event,
                      claude_prompt_event, edit_event, fresh_loaded, hook_marker, prompt_event,
                      skill_event)


# The planning message's stack: the flow state, git and triage-label modules,
# and the heavier modules their functions can reach.
MESSAGE_STACK = ("orch.flow_state", "orch.git", "orch.triage_labels", "orch.base", "orch.gh",
                 "orch.repo", "orch.phases", "orch.session_log", "orch.autopilot_session")

# Runs each case of the JSON list argv[1] - its name, a hook module, and the
# payload, env and watched modules of one call - through that module's main,
# and prints a row of the call's result and the watched modules loaded then.
RUN_MAINS = STEP_ROWS + """
import importlib, json

def call_main(module, payload, env, watched):
    result = importlib.import_module(module).main(payload, env)
    return "result %r, loaded %r" % (tuple(result), loaded_of(watched))

for name, *call in json.loads(sys.argv[1]):
    report_step(name, call_main, *call)
"""


def with_own_markers(env, directory):
    """<env> with <directory>, made here, as its marker directory."""
    directory.mkdir()
    return dict(env, TMPDIR=str(directory))


def test_a_hook_main_with_nothing_to_send_leaves_the_message_stack_unloaded(
        hook_env, agy_env, tmp_path):
    sent_env = with_own_markers(hook_env, tmp_path / "already-sent")
    hook_marker(sent_env["TMPDIR"], "grilling", "sent").write_text("")
    # The quick-implementation hook goes first: it alone watches the grilling
    # hook, which every later case loads. Its prompt is non-ASCII, so a \u
    # escape in the payload, and the call is parsed.
    cases = [
        ("quick-implement-agy-prompt-naming-no-entry-point", "orch.hooks.quick_implement",
         agy_prompt("h\u00e9llo", "c1", "/"), with_own_markers(agy_env, tmp_path / "quick-agy"),
         ("orch.hooks.grilling",) + MESSAGE_STACK),
        ("grilling-claude-other-skill", "orch.hooks.grilling",
         skill_event("mattpocock-skills:tdd", "s1", "/"),
         with_own_markers(hook_env, tmp_path / "claude-other"), MESSAGE_STACK),
        ("grilling-agy-prompt-naming-no-entry-point", "orch.hooks.grilling",
         agy_prompt("hello", "c1", "/"), with_own_markers(agy_env, tmp_path / "grilling-agy"),
         MESSAGE_STACK),
        ("grilling-junie-prompt-naming-no-entry-point", "orch.hooks.grilling",
         prompt_event("hello", "s1", "/"), with_own_markers(hook_env, tmp_path / "junie"),
         MESSAGE_STACK),
        ("grilling-claude-already-sent", "orch.hooks.grilling",
         skill_event("mattpocock-skills:grilling", "sent", "/"), sent_env, MESSAGE_STACK),
    ]

    printed, _ = fresh_loaded(RUN_MAINS, json.dumps(cases), watched=())

    assert printed.splitlines() == [
        "%s: result ('', '', 0), loaded []" % name for name, *_ in cases]


# The standard-library modules slow to import that no hook needs before its
# own work: dataclasses brings inspect, ast and re with it.
SLOW_STARTERS = ("dataclasses", "re", "typing")

# Runs the entry file argv[1] (orch_entry.py) as its own program with the
# argument argv[2], its directory first on sys.path as Python puts a script's,
# then writes to stderr which of the modules named after them were loaded. It
# imports nothing itself, so what is loaded is the entry call's.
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


# Runs hook.py, argv[1], as its own program once per case, its directory first
# on sys.path as Python puts a script's, each case five arguments: its name,
# the hook, the host its `--host` names ("" for no `--host`), the payload and
# the watched modules, space-separated. Each run has in-memory standard
# streams, and its row gives its exit status, stdout, stderr and the watched
# modules loaded then. The last row is the Autopilot session module's import.
# The script itself imports only io and sys, so json stays watchable: the
# cases come as arguments and the rows go out as text.
RUN_HOOK_ENTRY = STEP_ROWS + """
import io

entry, *fields = sys.argv[1:]
cases = [fields[start:start + 5] for start in range(0, len(fields), 5)]
sys.path[0] = entry.rpartition("/")[0]
program = compile(open(entry, encoding="utf-8").read(), entry, "exec")

def text_stream(content=b""):
    return io.TextIOWrapper(io.BytesIO(content), encoding="utf-8")

def run_program(hook, host, payload, watched):
    real_streams = sys.stdin, sys.stdout, sys.stderr
    out, err = text_stream(), text_stream()
    sys.argv = [entry, hook] + (["--host", host] if host else [])
    sys.stdin, sys.stdout, sys.stderr = text_stream(payload.encode("utf-8")), out, err
    status = 0
    try:
        exec(program, {"__name__": "__main__", "__file__": entry})
    except SystemExit as ending:
        status = ending.code
    finally:
        sys.stdin, sys.stdout, sys.stderr = real_streams
    out.flush()
    err.flush()
    return "exit %r, stdout %r, stderr %r, loaded %r" % (
        status, out.buffer.getvalue(), err.buffer.getvalue(), loaded_of(watched.split()))

for name, hook, host, payload, watched in cases:
    report_step(name, run_program, hook, host, payload, watched)
report_step("orch.autopilot_session", import_step, "orch.autopilot_session", ["typing"])
"""


def test_a_hook_call_that_returns_at_once_and_the_autopilot_session_import_load_only_what_they_need(
        hook_env):
    at_once = SLOW_STARTERS + ("json",)
    # The unarmed edit guard goes first: it alone watches the git and flow
    # state modules.
    cases = [
        ("guard-unarmed", "guard", "", edit_event("/tmp/a.py", "/"),
         at_once + ("orch.git", "orch.flow_state")),
        ("bash-guard-main-session", "bash_guard", "",
         bash_event("git status", agent=None), at_once),
        ("paste-guard-naming-no-transcript", "paste_guard", "",
         json.dumps({"hook_event_name": "PreToolUse", "tool_name": "AskUserQuestion"}), at_once),
        ("paste-stop-guard-naming-no-transcript", "paste_stop_guard", "",
         json.dumps({"hook_event_name": "Stop"}), at_once),
        ("grilling-claude-other-skill", "grilling", "",
         skill_event("mattpocock-skills:tdd", "s1", "/"), at_once),
        ("grilling-claude-prompt-naming-no-entry-point", "grilling", "",
         claude_prompt_event("hello", "s1", "/"), at_once),
        ("quick-implement-claude-other-skill", "quick_implement", "",
         skill_event("mattpocock-skills:tdd", "s1", "/"), at_once),
        ("quick-implement-agy-prompt-not-naming-it", "quick_implement", "antigravity",
         agy_prompt("hello", "c1", "/"), at_once),
        ("quick-implement-agy-read-not-naming-it", "quick_implement", "antigravity",
         agy_read("/tmp/a.py", "c1", "/"), at_once),
    ]
    fields = [field for name, hook, host, payload, watched in cases
              for field in (name, hook, host, payload, " ".join(watched))]

    run = subprocess.run(
        [sys.executable, "-S", "-B", "-c", RUN_HOOK_ENTRY, str(PACKAGE_ROOT / "hook.py"), *fields],
        stdin=subprocess.DEVNULL, env=hook_env, capture_output=True, text=True, timeout=30)

    assert (run.returncode, run.stderr) == (0, "")
    # The bash guard imports the Autopilot session module in every autopilot
    # session.
    assert run.stdout.splitlines() == [
        "%s: exit 0, stdout b'', stderr b'', loaded []" % name for name, *_ in cases
    ] + ["orch.autopilot_session: loaded []"]


def test_orch_sh_help_loads_neither_typing_nor_dataclasses(hook_env, hook_repo):
    # re is not watched: help's git call imports subprocess, whose locale
    # import loads re on Python 3.11, though not on 3.14.
    returncode, _, loaded = run_entry("orch_entry.py", "help", "", hook_env,
                                      ("dataclasses", "typing"), cwd=hook_repo)

    assert (returncode, loaded) == (0, "")
