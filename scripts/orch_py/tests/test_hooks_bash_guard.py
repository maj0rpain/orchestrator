"""Tests for orch.hooks.bash_guard, the PreToolUse hook on Bash: on a plugin
subagent's or an autopilot session's Bash call it refuses a pgrep or pkill
word outside single quotes and quoted-delimiter heredoc bodies, under every
permission mode, and returns no output for anything else (#2085, ADR-0074).
On Antigravity, the same refusal on run_command for a subagent or an
autopilot session."""
from __future__ import annotations

import json

import pytest

from conftest import agy_tool_call, bash_event
from orch.hooks import bash_guard

# The poll refusal's whole reason, from the spec (#5862).
REASON = (
    "This Bash call holds a pgrep or pkill word outside single quotes. pgrep and pkill match"
    " this shell's own command line, so a poll never ends and a kill kills this shell. To"
    " wait for a re-callable command (verification run, review ci, spec-review wait), run the"
    " same command again: it goes on waiting for the same work, and exits 75 while it is"
    " still running. To wait for any other long command, rerun it in the foreground with"
    " timeout: 600000; if the host moves it to the background, wait for its completion"
    " notice and use its exit code, never starting a second copy (host capability *Run a"
    " long command*). If the word is only text, such as a grep pattern or a message, put it"
    " in single quotes or in a heredoc with a quoted delimiter (`<<'EOF'`); double quotes do"
    " not hide it.")


def guard(command, mode="default", agent="orch-implementer", env=None):
    """bash_guard's answer to <command> from <agent> under <mode>, env <env>
    (none: an empty one)."""
    return bash_guard.main(bash_event(command, mode, agent), env or {})


def decision(result):
    """The permissionDecision a result wrote, or None for no output."""
    if not result.out:
        return None
    return json.loads(result.out)["hookSpecificOutput"]["permissionDecision"]


def shown(value):
    """A test id for <value>: a command with each newline shown as \\n and
    each tab as \\t, or a refused flag as "refused" or "passes"."""
    if isinstance(value, bool):
        return "refused" if value else "passes"
    return value.replace("\n", "\\n").replace("\t", "\\t")


@pytest.mark.parametrize("command, refused", [
    ("until ! pgrep -f x; do sleep 5; done", True),
    ("pkill -f x", True),
    ("true; pgrep x", True),
    ("true && pgrep x", True),
    ("false || pgrep x", True),
    ("ls | pgrep x", True),
    ("! pgrep x", True),
    ("while pgrep x; do sleep 5; done", True),
    ("timeout 5 pkill x", True),
    ("echo x | xargs pkill", True),
    ("echo $(pgrep x)", True),
    ("echo `pgrep x`", True),
    ('echo "pgrep x"', True),
    ('p"grep" x', True),
    ("echo a\npgrep x", True),
    ("cat <<EOF\npgrep x\nEOF", True),
    ('bash <<EOF\necho "pgrep x"\nEOF', True),
    ('bash <<EOF\np"grep" x\nEOF', True),
    ("cat <<EOF\nuse \\pgrep\nEOF", True),
    ("sleep 5 # pgrep", True),
    ("/usr/bin/pkill x", True),
    ("/bin/pgrep x", True),
    ("echo \\' ; pgrep x", True),
    ('echo "it\'s"; pgrep x', True),
    ("sleep 1&pgrep x", True),
    ("(true)pgrep x", True),
    ("x=$(cat <<<'a')\npgrep x", True),
    ("cat <<'EOF'; pgrep x\nbody\nEOF", True),
    ("cat <<'EOF'\nbody\nEOF\npgrep x", True),
    ("cat <<-'EOF'\n\tpgrep x\n\tEOF\npkill x", True),
    ("cat <<A <<'B'\npgrep x\nA\nbody\nB", True),
    ("cat <<'A' <<B\nbody\nA\npkill y\nB", True),
    ("cat <<'A' <<'B'\nbody\nA\nbody\nB\npgrep x", True),
    ("cat <<'EOF'>f\npgrep x\nEOF", False),
    ("cat <<'EOF';\npgrep x\nEOF", False),
    ("gh pr create --body \"$(cat <<'EOF'\ndon't pgrep x\nEOF\n)\"", False),
    ("cat <<'EOF'\npgrep x", False),
    ("grep -n 'pgrep -f' file", False),
    ("cat <<'EOF'\npgrep x\nEOF", False),
    ('cat <<"EOF"\npgrep x\nEOF', False),
    ("cat <<\\EOF\npgrep x\nEOF", False),
    ("cat <<-'EOF'\n\tpgrep x\n\tEOF", False),
    ("cat <<'A' <<B\npgrep x\nA\nbody\nB", False),
    ("cat <<'A' <<'B'\npgrep x\nA\npkill y\nB", False),
    ("echo 'a; pgrep x", False),
    ("pgrepx", False),
    ("mypkill", False),
    ("ls -l", False),
], ids=shown)
def test_a_pgrep_or_pkill_word_outside_single_quotes_and_quoted_heredoc_bodies_is_refused(
        command, refused):
    assert decision(guard(command)) == ("deny" if refused else None)


@pytest.mark.parametrize("mode", ["default", "bypassPermissions"])
def test_a_pgrep_poll_is_denied_under_every_mode(mode):
    assert decision(guard("until ! pgrep -f x; do sleep 5; done", mode)) == "deny"


def test_the_poll_deny_gives_the_whole_reason_in_claude_code_s_and_junie_s_shape():
    assert json.loads(guard("pgrep x").out) == {
        "hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                               "permissionDecisionReason": REASON},
        "decision": "block", "reason": REASON}


@pytest.mark.parametrize("mode", ["default", "bypassPermissions"])
@pytest.mark.parametrize("command", ["cat", "read x", "python3"])
def test_an_in_scope_bare_stdin_read_gets_no_output(command, mode):
    assert guard(command, mode) == ("", "", 0)


@pytest.mark.parametrize("agent, env", [
    ("orchestrator:orch-implementer", {}),
    ("orch-implementer", {}),
    (None, {"ORCH_AUTOPILOT": "1"}),
], ids=["plugin-agent", "bare-agent", "autopilot"])
def test_an_in_scope_call_s_poll_is_denied(agent, env):
    assert decision(guard("pgrep x", "default", agent, env)) == "deny"


@pytest.mark.parametrize("mode", ["bypassPermissions", "default"])
@pytest.mark.parametrize("agent", [None, "Explore"], ids=["no-agent", "explore"])
def test_an_out_of_scope_call_passes_with_no_output(mode, agent):
    assert guard("pgrep x", mode, agent) == ("", "", 0)


@pytest.mark.parametrize("stdin_text", [
    json.dumps({"permission_mode": "bypassPermissions", "agent_type": "orch-implementer",
                "tool_input": {"timeout": 5000}}),
    json.dumps({"agent_type": "orch-implementer", "tool_input": {"command": 7}}),
    json.dumps({"agent_type": "orch-implementer", "tool_input": "pgrep x"}),
    json.dumps({"agent_type": 7, "tool_input": {"command": "pgrep x"}}),
    "not json {", "", "[1]", '"pgrep x"',
], ids=["no-command", "non-string-command", "string-tool-input", "non-string-agent",
        "not-json", "empty", "array", "string"])
def test_a_payload_with_no_string_command_or_not_an_object_passes_with_no_output(stdin_text):
    assert bash_guard.main(stdin_text, {"ORCH_AUTOPILOT": ""}) == ("", "", 0)


# The early return before the payload is decoded looks for a plugin agent's
# prefix in the payload's text, so a JSON escape that hides it must leave the
# payload to the JSON reader.
@pytest.mark.parametrize("agent", ["\\u006frch-implementer", "orch\\u002dimplementer",
                                   "orchestrator:orch\\u002dimplementer"])
def test_a_plugin_agent_named_through_a_json_escape_is_still_in_scope(agent):
    payload = ('{"tool_name":"Bash","agent_type":"%s","tool_input":{"command":"pgrep -f x"}}'
               % agent)

    assert decision(bash_guard.main(payload, {})) == "deny"


def test_autopilot_takes_only_the_exact_value_1():
    assert guard("pgrep x", "default", None, {"ORCH_AUTOPILOT": "true"}) == ("", "", 0)


# --- Antigravity's run_command --------------------------------------------------

# hook.py's env for a hook it runs with `--host antigravity`.
AGY_ENV = {"ORCH_HOOK_HOST": "antigravity"}


def agy_guard(command, conversation="sub", root="r1", tool="run_command", env=None):
    """bash_guard's answer, on Antigravity, to agy's PreToolUse on <tool> running
    <command> as its CommandLine, from <conversation> under root session <root>
    (a subagent by default), env AGY_ENV with <env> added."""
    payload = agy_tool_call("PreToolUse", conversation, tool,
                            {"CommandLine": command, "WaitMsBeforeAsync": 500}, root)
    return bash_guard.main(payload, dict(AGY_ENV, **(env or {})))


def test_on_antigravity_a_subagent_s_pgrep_is_denied_in_agy_s_shape_with_the_whole_reason():
    assert json.loads(agy_guard("while pgrep x; do sleep 5; done").out) == \
        {"decision": "deny", "reason": REASON}


@pytest.mark.parametrize("command", ["pgrep x", "cat", "ls -l"])
def test_on_antigravity_a_root_session_s_command_is_untouched(command):
    assert agy_guard(command, conversation="r1") == ("", "", 0)


def test_on_antigravity_an_autopilot_root_session_is_in_scope():
    result = agy_guard("pgrep x", conversation="r1", env={"ORCH_AUTOPILOT": "1"})

    assert json.loads(result.out)["decision"] == "deny"


def test_on_antigravity_a_root_session_is_out_of_scope_unless_orch_autopilot_is_1():
    assert agy_guard("pgrep x", conversation="r1", env={"ORCH_AUTOPILOT": "true"}) == \
        ("", "", 0)


@pytest.mark.parametrize("command", ["ls -l", "cat", "read x", "echo a | cat"], ids=shown)
def test_on_antigravity_a_subagent_s_command_with_no_poll_passes_with_no_output(command):
    assert agy_guard(command) == ("", "", 0)


@pytest.mark.parametrize("tool, command", [
    ("read_file", "pgrep x"), ("", "pgrep x"), ("run_command", 7), ("run_command", None),
], ids=["other-tool", "no-tool", "non-string-command", "no-command"])
def test_on_antigravity_a_call_with_no_run_command_string_passes_with_no_output(tool, command):
    assert agy_guard(command, tool=tool) == ("", "", 0)
