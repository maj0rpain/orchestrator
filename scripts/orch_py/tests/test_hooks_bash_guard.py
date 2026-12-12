"""Tests for orch.hooks.bash_guard, the PreToolUse hook on Bash, and the
command walker it reads, orch.hooks.bash_walk: the one decision on a plugin
subagent's or an autopilot session's Bash call - deny a pgrep or pkill word
under every mode, else deny a plain stdin read under any mode but
bypassPermissions, else rewrite the command to close stdin under
bypassPermissions (#2001, #2002, #2085, #2567). On Antigravity, the hook on
run_command for a subagent or an autopilot session, denying only."""
from __future__ import annotations

import json
import os
import subprocess

import pytest

from conftest import agy_tool_call, bash_event
from orch.hooks import bash_guard

PREFIX = "exec </dev/null\n"


def guard(command, mode="default", agent="orch-implementer", env=None):
    """bash_guard's answer to <command> from <agent> under <mode>, env <env>
    (none: an empty one)."""
    return bash_guard.main(bash_event(command, mode, agent), env or {})


def decision(result):
    """The permissionDecision a result wrote, or None for no output."""
    if not result.out:
        return None
    return json.loads(result.out)["hookSpecificOutput"]["permissionDecision"]


def reason(result):
    """The permissionDecisionReason a deny wrote."""
    return json.loads(result.out)["hookSpecificOutput"]["permissionDecisionReason"]


def shown(command):
    """<command> with each newline shown as \\n, for a test id."""
    return command.replace("\n", "\\n")


@pytest.mark.parametrize("agent, env", [
    ("orchestrator:orch-implementer", {}),
    ("orch-implementer", {}),
    (None, {"ORCH_AUTOPILOT": "1"}),
], ids=["plugin-agent", "bare-agent", "autopilot"])
def test_bypass_permissions_rewrites_the_command_to_close_stdin_keeping_the_other_fields(agent,
                                                                                          env):
    result = guard("cat; echo done", "bypassPermissions", agent, env)

    assert json.loads(result.out) == {"hookSpecificOutput": {
        "hookEventName": "PreToolUse", "permissionDecision": "allow",
        "updatedInput": {"command": PREFIX + "cat; echo done", "timeout": 5000,
                         "description": "d"}}}
    assert (result.err, result.status) == ("", 0)


def test_an_already_prefixed_command_is_not_prefixed_twice_and_still_allowed():
    result = guard(PREFIX + "cat; echo done", "bypassPermissions")

    assert (decision(result), json.loads(result.out)["hookSpecificOutput"]["updatedInput"]
            ["command"]) == ("allow", PREFIX + "cat; echo done")


@pytest.mark.parametrize("mode", ["bypassPermissions", "default"])
@pytest.mark.parametrize("agent", [None, "Explore"], ids=["no-agent", "explore"])
def test_an_out_of_scope_call_passes_with_no_output(mode, agent):
    assert guard("pgrep x; cat", mode, agent) == ("", "", 0)


@pytest.mark.parametrize("stdin_text", [
    json.dumps({"permission_mode": "bypassPermissions", "agent_type": "orch-implementer",
                "tool_input": {"timeout": 5000}}),
    json.dumps({"agent_type": "orch-implementer", "tool_input": {"command": 7}}),
    json.dumps({"agent_type": "orch-implementer", "tool_input": "cat"}),
    json.dumps({"agent_type": 7, "tool_input": {"command": "cat"}}),
    "not json {", "", "[1]", '"cat"',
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
    assert guard("cat", "default", None, {"ORCH_AUTOPILOT": "true"}) == ("", "", 0)


POLL = "until ! pgrep -f x; do sleep 5; done"


@pytest.mark.parametrize("mode", ["default", "acceptEdits", "plan", "dontAsk",
                                  "bypassPermissions", None])
def test_a_pgrep_poll_is_denied_under_every_mode(mode):
    assert decision(guard(POLL, mode)) == "deny"


@pytest.mark.parametrize("command", [
    "pkill -f y", "echo $(pgrep x)", "echo `pgrep x`", "ls | xargs pkill", "timeout 5 pkill y",
    "while pgrep x; do sleep 5; done", "true|pgrep x", "/usr/bin/pgrep x",
    "/usr/local/bin/pkill x", "grep -n pgrep file", "echo a\npgrep x", "pgrep",
    "while a; do\n  pgrep x\ndone < file", "{ echo a; pgrep x; } < file",
    "echo a\\\n# pgrep", "echo \\;#x; pgrep y",
    "gh pr create --body \"$(cat <<'EOF'\ncase in point\nEOF\n)\"\npgrep x",
], ids=shown)
def test_an_unquoted_pgrep_or_pkill_word_is_denied(command):
    assert decision(guard(command)) == "deny"


# A substitution inside double quotes is run as code, so its pgrep or pkill
# word counts as unquoted (#5077).
@pytest.mark.parametrize("command", [
    '[ -n "$(pgrep -f x)" ]', '[ -n "`pgrep -f x`" ]',
    'while [ -n "$(pgrep -f worker)" ]; do sleep 5; done', 'x="${y:-$(pgrep z)}"',
    'echo "$(echo "a b") $(pkill x)"', 'x="$(echo a\npgrep -f b)"',
    'echo "$(( $(pgrep -c x) + 1 ))"', 'x="$(cat <<EOF\npgrep x\nEOF\n)"',
    'x="$(case $a in a) pgrep x;; esac)"',
], ids=shown)
def test_a_pgrep_or_pkill_word_in_a_double_quoted_substitution_is_denied(command):
    assert decision(guard(command)) == "deny"


# A substitution nested in another, either way round, is code too, bare or
# inside double quotes.
@pytest.mark.parametrize("command", [
    "echo $(echo `pgrep x`)", 'echo "$(echo `pgrep x`)"',
    "echo `echo $(pgrep x)`", 'echo "`echo $(pgrep x)`"',
], ids=shown)
def test_a_pgrep_word_in_a_substitution_nested_in_another_is_denied(command):
    assert decision(guard(command)) == "deny"


def test_autopilot_denies_a_pkill_word_in_a_double_quoted_substitution():
    assert decision(guard('echo "$(pkill x)"', "default", None, {"ORCH_AUTOPILOT": "1"})) \
        == "deny"


def test_the_poll_deny_gives_the_whole_reason_in_both_hosts_shapes():
    text = ("This Bash call holds an unquoted pgrep or pkill word. pgrep and pkill match"
            " this shell's own command line, so a poll never ends and a kill kills this"
            " shell. To wait for a re-callable command (verification run, review ci,"
            " spec-review wait), run the same command again: it goes on waiting for the"
            " same work, and exits 75 while it is still running. To wait for any other long"
            " command, rerun it in the foreground with timeout: 600000; if the host moves it"
            " to the background, wait for its completion notice and use its exit code, never"
            " starting a second copy (host capability *Run a long command*). If the word is"
            " only an argument, such as a grep pattern, quote it.")

    assert json.loads(guard("pgrep x").out) == {
        "hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                               "permissionDecisionReason": text},
        "decision": "block", "reason": text}


@pytest.mark.parametrize("command", [
    'grep "pgrep -f" file', "cat <<EOF\npgrep x\nEOF", "ls -l", "killall x", "bash -c 'pgrep x'",
    "sleep 5 # pgrep",
    "ps aux |\n# pgrep\ngrep x", "ls|# pgrep", "true &# pgrep", "(# pgrep\ntrue)",
    "(true)# pgrep", 'echo "a \\$(pgrep x)"', "echo \"$(echo 'pgrep')\"", 'echo "$(echo "pgrep")"',
], ids=shown)
def test_a_quoted_commented_or_heredoc_pgrep_passes(command):
    assert guard(command) == ("", "", 0)


@pytest.mark.parametrize("command", [
    "cat", "cat -", "read x", "python", "python3", "python3 -", "node", "node -", "bash -s",
    "sh -s", "python3 - x", "node - --flag", "python3 -u", "node --input-type=module",
    "python3 -v", "cat -n", "FOO=1 cat", "echo a; cat", "true && cat", "false || read x",
    "echo a\ncat",
    "cat >out", "cat > f", "cat 2>/dev/null", "python3 >log", "cat &>o", "cat >> f", ">o cat",
    "cat >& out", "cat 2>& f",
    "\ncat", "cd x &&\ncat", "echo a;\n\ncat", "cat;", ">o; cat",
    "cat | grep x", "python3 | tee log", "bash -s | tee log", "cat 2>&1 | grep x",
    "cat |& grep x", "cat |\n  grep x", "cat | grep '<'", "cat | grep x < f", "read x | true",
    "true && cat | grep x", "echo a; cat | grep x", "echo a\ncat | grep x",
    "node --test-only", "node --print=1+1", "node -p", "node --print", "node -e1", "node -p1",
    "node -pe1", "python3 -ic1", "python3 -Wc1", "python3 -Xc1", "python3 - -c1",
    "python3 - --help", "node - --test",
    'echo "$(date)" if; cat', 'echo "`date`" if; cat', 'echo "$(a)" { ; cat',
    "echo $(date) if; cat", "echo $((1)) if; cat", "diff <(a) if; cat",
], ids=shown)
def test_a_plain_stdin_read_is_denied_outside_bypass_permissions(command):
    assert decision(guard(command, "default")) == "deny"


@pytest.mark.parametrize("command", [
    "cat <<EOF\nx\nEOF", "cat <<< x", "echo x | cat", "cat < f | grep x", 'echo "a|b" | cat',
    "cat <<EOF | grep x\nbody\nEOF", "cat <<< x | grep x", "cat < f", "cat file",
    "python3 script.py", "cat <<EOF\ncat\nread x\nEOF", 'echo "a\ncat\nb"', 'echo "a; cat"',
    "git commit -m 'x && read'", "git status", "read x </dev/null", "echo a # ; cat",
    "cat file -n", "echo a \\\n  cat", "echo x |\n  cat", "git log |\n  read x",
    "printf a |\n# c\ncat", "printf a |\r\n# c\r\ncat",
    "cat >out file", "cat <<\\EOF\ncat\nEOF", "cat --help", "cat --version", "cat -n --help",
    "python3 -h", "python3 -V", "python3 --help", "python3 --version", "node -h", "node -v",
    "node --help", "node --version", "python3 -c 'print(1)'", "python3 -m json.tool f",
    "node --test", "node --test --test-reporter=dot", "node --eval=1", "node --run=x",
    "node --v8-options", "node --completion-bash", "python3 -c1", "python3 -c'print(1)'",
    "python3 -mpytest", "python3 -Ic1", "python3 -Bmpytest", "python3 -c -1", "python3 -c1 -",
    "python3 -VV", "python3 -?", "python3 --help-all", "python3 --help-env",
    "python3 --help-xoptions", "python3 -c", "python3 -m", "python3 -OOc1", "python3 -mjson.tool",
    "python -c'print(1)'",
], ids=shown)
def test_a_fed_read_or_a_command_that_reads_no_stdin_passes(command):
    assert guard(command) == ("", "", 0)


def test_the_reader_deny_names_the_first_reader_part_and_how_to_supply_input():
    text = ("This Bash call reads stdin, which nothing will feed, so it would hang: 'cat -'."
            " Supply input with a heredoc, <<<, a pipe or </dev/null.")

    assert json.loads(guard("echo a; cat -; read x").out) == {
        "hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                               "permissionDecisionReason": text},
        "decision": "block", "reason": text}


def test_the_reader_deny_names_the_whole_pipeline():
    assert "'cat | grep x'" in reason(guard("cat | grep x"))


def test_the_reader_deny_trims_only_the_part_s_leading_whitespace():
    assert "hang: 'read x  '." in reason(guard("echo a;   read x  "))


@pytest.mark.parametrize("agent, env", [("orch-fixer", {}), (None, {"ORCH_AUTOPILOT": "1"})],
                         ids=["fixer", "autopilot"])
def test_node_test_passes_and_cat_is_denied_for_every_in_scope_caller(agent, env):
    assert (guard("node --test", "acceptEdits", agent, env),
            decision(guard("cat", "default", agent, env))) == (("", "", 0), "deny")


# Heredoc delimiters are bash's whole word; << in arithmetic shifts (#2575).
@pytest.mark.parametrize("command", [
    "x=$((1<<n))\ncat", "x=$((1 +\n1<<n))\ncat", "cat <<'END-NOTES'\nx\nEND-NOTES\ncat",
    'x="$((1<<n))"\ncat',
], ids=shown)
def test_a_reader_after_an_arithmetic_shift_or_a_quoted_heredoc_is_denied(command):
    assert decision(guard(command)) == "deny"


def test_a_hyphenated_heredoc_body_is_not_read_as_commands():
    assert guard("cat <<END-NOTES\ncat\nEND-NOTES") == ("", "", 0)


@pytest.mark.parametrize("command", [
    "cat >n <<'END-NOTES'\nx\nEND-NOTES\npgrep -f x", "cat <<END-NOTES\nx\nEND-NOTES\npgrep x",
    "cat <<END.TXT\nx\nEND.TXT\npgrep x", 'cat <<"a b"\nx\na b\npgrep x',
    'cat <<E"N"D\nx\nEND\npgrep x', "x=$((1<<n))\necho\npgrep x", "(( y = 1<<n ))\npgrep x",
    "cat <<\\EOF\nx\nEOF\npgrep x", "cat <<$X\nx\n$X\npgrep x", "x=$((1 +\n1<<n))\npgrep x",
    "((y = 1 +\n1<<n))\npgrep x", "for ((i=0; i<<2; i++)); do :; done\npgrep x",
    "(( a && 1<<n ))\n(( a || 1<<n ))\npgrep x", "(cd a && (ls))\nx=$((1<<n))\npgrep x",
    "cat <<<word\npgrep x", 'cat <<"a\\"b"\nx\na"b\npgrep x', 'cat <<"a\\\\b"\nx\na\\b\npgrep x',
], ids=shown)
def test_a_pgrep_after_a_heredoc_ends_on_its_whole_word_or_after_a_shift_is_denied(command):
    assert decision(guard(command)) == "deny"


@pytest.mark.parametrize("command", [
    "cat <<END-NOTES\npgrep x\nEND-NOTES", "x=$((1)); cat <<END-NOTES\npgrep x\nEND-NOTES",
    "cat <<-END.TXT\n\tpgrep x\n\tEND.TXT", "let x=1<<n\npgrep x\nn", "cat <<''\npgrep x\n",
    'cat <<""\npgrep x\n', "( (cat <<EOF\npgrep x\nEOF\n) )",
    "echo $((1+\n2)); cat <<EOF\npgrep x\nEOF",
], ids=shown)
def test_a_pgrep_inside_a_heredoc_body_passes(command):
    assert guard(command) == ("", "", 0)


# bash expands the substitutions in an unquoted-delimiter heredoc body, so
# their pgrep or pkill word counts as unquoted (#5133).
@pytest.mark.parametrize("command", [
    "cat <<EOF\n$(pgrep x)\nEOF", "cat <<EOF\n`pgrep x`\nEOF", "cat <<EOF\n$(pkill x)\nEOF",
    "cat <<EOF\n$(( $(pgrep -c x) + 1 ))\nEOF", "cat <<-EOF\n\t$(pgrep x)\n\tEOF",
    "cat <<EOF\n$(echo a\npgrep x)\nEOF",
    "cat <<A <<B\na\nA\n$(pgrep x)\nB", "cat <<A; cat <<B\na\nA\n$(pgrep x)\nB",
    "cat <<A <<'B'\n$(pgrep x)\nA\nb\nB", "cat <<EOF; echo done\n$(pgrep x)\nEOF",
    "x=$(cat <<EOF\n$(pgrep x)\nEOF\n)", "cat <<EOF\n$(pgrep x)",
    'cat <<EOF\na " b\n$(pgrep x)\nEOF', "cat <<EOF |\n$(pgrep x)\nEOF\ngrep y",
], ids=shown)
def test_a_pgrep_or_pkill_word_in_an_unquoted_heredoc_body_substitution_is_denied(command):
    assert decision(guard(command)) == "deny"


@pytest.mark.parametrize("command", [
    "cat <<EOF && pgrep x\n$(date)\nEOF", "cat <<EOF || pgrep x\n$(date)\nEOF",
    "{ cat <<EOF; pgrep x; }\n$(date)\nEOF", "cat <<EOF; pgrep x\n$(date)",
    "cat <<EOF\nEO\\\nF\npgrep x", "cat <<EOF \\\n$(pgrep x)\nEOF",
], ids=shown)
def test_a_pgrep_held_past_or_after_an_unquoted_heredoc_body_is_denied(command):
    assert decision(guard(command)) == "deny"


@pytest.mark.parametrize("command", [
    "cat <<EOF; cat\n$(date)\nEOF", "cat <<EOF\n$(date)\nEOF\ncat",
    "cat <<EOF\n$(date\nEOF\ncat",
], ids=shown)
def test_a_reader_held_past_or_after_an_unquoted_heredoc_body_is_denied(command):
    assert reason(guard(command)).startswith("This Bash call reads stdin")


def test_the_reader_deny_on_a_heredoc_part_quotes_the_part_with_none_of_its_body():
    assert "hang: 'cat | grep y <<EOF'." in reason(guard("cat | grep y <<EOF\n$(date)\nEOF"))


@pytest.mark.parametrize("command", [
    "cat <<EOF\na\\\nEOF\npgrep x\nEOF", "cat <<EOF |\n$(date)\nEOF\ncat",
    "cat <<'EOF'\n$(pgrep x)\nEOF", 'cat <<"EOF"\n$(pgrep x)\nEOF',
    "cat <<\\EOF\n$(pgrep x)\nEOF", 'cat <<E"O"F\n$(pgrep x)\nEOF',
    "cat <<EOF\n\\$(pgrep x)\nEOF", "cat <<EOF\n\\`pgrep x\\`\nEOF",
    'cat <<EOF\na " pgrep x\nEOF', "cat <<EOF\n$(date)\ncat\nEOF",
    "cat <<'A' <<B\n$(pgrep x)\nA\nb\nB",
], ids=shown)
def test_a_quoted_escaped_or_plain_heredoc_body_passes(command):
    assert guard(command) == ("", "", 0)


LOOP = 'while read -r k; do\n  IFS= read -r value\n  echo "$k $value"\ndone < pairs.txt'


# A reader inside a still-open compound command is not judged (#3049); the
# documented false negatives, an unfed `{ echo start; cat; }` and a reader
# on an inner line of a multi-line command substitution or array literal,
# pass with them.
@pytest.mark.parametrize("command", [
    "{ read -r a; read -r b; } < file", "time { read -r a; read -r b; } < file",
    "! { read -r a; read -r b; } < file", "echo x | { echo start; cat; }", LOOP,
    "until false; do echo a; read -r v; done < file",
    "for x in 1 2; do echo a; read -r v; done < file",
    "select x in a b; do echo a; read -r v; done < file",
    "while echo a; read -r v; do :; done < file", "if echo a; read -r v; then :; fi < file",
    "{\n  read -r a\n  read -r b\n} < file", "echo x | {\n  read -r a\n  cat\n}",
    "{ echo start; cat; }", "echo x | ( echo a; cat )", "( read -r a; cat ) < file",
    "echo x | ( echo a; cat; echo b )", "( read -r a; cat; echo b ) < file",
    "echo x | (\n  echo a\n  cat\n  echo b\n)", "sleep 1 & { read -r a; read -r b; } < file",
    "if a; then echo 1; elif b; then echo 2; read -r v; else :; fi < file",
    "case $x in\n  a) echo 1; read -r v ;;\n  *) echo 2 ;;\nesac < file",
    "f() {\n  cat\n}\necho x | f", "function f {\n  cat\n}\necho x | f",
    "{ case $x in a) echo 1; cat ;; esac; read -r v; } < file",
    "{ while a; do b; done; read -r v; } < file",
    "while a; do\n  echo done\n  echo ${x}\n  echo {a,b}\n  echo $(date)\n"
    "  find . -exec echo {} \\;\n  read -r v\ndone < file",
    "x=$(\ncat\n)", "arr=(\n$(read -r v)\nb\n)",
], ids=shown)
def test_a_reader_inside_an_open_compound_passes(command):
    assert guard(command) == ("", "", 0)


@pytest.mark.parametrize("command", [
    "{ echo a; }; cat", "(cd a && ls); cat", "while read l; do :; done; cat",
    "if a; then b; elif c; then d; fi; cat", "case $x in a) echo 1 ;; esac; cat",
    "echo ${x}; cat", "echo {a,b}; cat", "echo $(date); cat", "arr=(a b); cat",
    "find . -exec echo {} \\; ; cat", "echo if; cat", "for x in if fi; do :; done; cat",
    "echo \\(; cat", "echo '('; cat", "echo a # (\ncat", "cat <<EOF\n{\nEOF\ncat",
    "cat | { read a; }", "echo x | ( y=${z%)}; cat", 'x="$(if a; then b; fi)"; cat',
    'x="`a; if b; then c; fi`"; cat', 'x="$(case $a in a) echo;; esac)"; cat',
    "gh pr create --body \"$(cat <<'EOF'\nfor the record\nEOF\n)\"\ncat",
    "gh pr create --body \"$(cat <<'EOF'\nif needed\nEOF\n)\"; cat",
    "git commit -m \"$(cat <<'EOF'\n{ note\nEOF\n)\" && cat",
], ids=shown)
def test_a_reader_after_every_compound_has_closed_is_still_denied(command):
    assert decision(guard(command)) == "deny"


@pytest.mark.parametrize("command", ["{ read -r a; read -r b; } < file", LOOP], ids=shown)
def test_autopilot_passes_a_fed_compound(command):
    assert guard(command, "default", None, {"ORCH_AUTOPILOT": "1"}) == ("", "", 0)


def test_a_command_over_8_kb_is_not_scanned():
    assert guard("echo %s; pgrep x" % (" " * 9000)) == ("", "", 0)


def test_bypass_permissions_rewrites_a_command_over_8_kb_holding_pgrep():
    command = "echo %s; pgrep x" % (" " * 9000)

    assert json.loads(guard(command, "bypassPermissions").out)["hookSpecificOutput"] \
        ["updatedInput"]["command"] == PREFIX + command


@pytest.mark.parametrize("command", ["pgrep x", "cat; pgrep x"])
def test_bypass_permissions_denies_a_pgrep_with_no_rewrite(command):
    result = guard(command, "bypassPermissions")

    assert (decision(result), "updatedInput" in result.out) == ("deny", False)


@pytest.mark.parametrize("command", ["cat; pgrep x", "pgrep x; cat"])
def test_a_pgrep_outranks_a_reader_before_or_after_it(command):
    assert reason(guard(command)).startswith("This Bash call holds an unquoted pgrep")


def test_the_command_s_trailing_newlines_are_not_walked():
    assert "hang: 'read \"\n'." in reason(guard('read "\n\n'))


def run_rewritten(command):
    """The bypassPermissions rewrite of <command> run by bash under a 3 s
    timeout, its stdin a pipe held open and never written: its stdout and
    exit status."""
    rewritten = json.loads(guard(command, "bypassPermissions").out)["hookSpecificOutput"] \
        ["updatedInput"]["command"]
    read_end, write_end = os.pipe()
    try:
        run = subprocess.run(["bash", "-c", rewritten], stdin=read_end, stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL, timeout=3)
    finally:
        os.close(read_end)
        os.close(write_end)
    return run.stdout.decode(), run.returncode


@pytest.mark.parametrize("command, printed", [
    ("cat; echo done", "done\n"),
    ("cat <<EOT\nheredoc\nEOT", "heredoc\n"),
    ("cat <<<here-string", "here-string\n"),
    ("echo piped | cat", "piped\n"),
], ids=["stray-read", "heredoc", "here-string", "pipe"])
def test_the_rewrite_ends_a_stray_read_with_stdin_held_open_and_still_feeds_its_readers(command,
                                                                                       printed):
    assert run_rewritten(command) == (printed, 0)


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


def test_on_antigravity_a_subagent_s_pgrep_is_denied_in_agy_s_shape_with_the_poll_reason():
    assert json.loads(agy_guard("while pgrep x; do sleep 5; done").out) == \
        {"decision": "deny", "reason": bash_guard.POLL_REASON}


def test_on_antigravity_a_subagent_s_plain_stdin_read_is_denied_naming_the_reader():
    assert json.loads(agy_guard("echo start; cat -").out) == \
        {"decision": "deny", "reason": bash_guard.READER_REASON % "cat -"}


@pytest.mark.parametrize("command", ["pgrep x", "cat", "ls -l"])
def test_on_antigravity_a_root_session_s_command_is_untouched(command):
    assert agy_guard(command, conversation="r1") == ("", "", 0)


def test_on_antigravity_an_autopilot_root_session_is_in_scope():
    result = agy_guard("cat", conversation="r1", env={"ORCH_AUTOPILOT": "1"})

    assert json.loads(result.out)["decision"] == "deny"


def test_on_antigravity_a_root_session_is_out_of_scope_unless_orch_autopilot_is_1():
    assert agy_guard("cat", conversation="r1", env={"ORCH_AUTOPILOT": "true"}) == ("", "", 0)


@pytest.mark.parametrize("command", ["ls -l", "cat <<<x", "echo a | cat", "cat < file"],
                         ids=shown)
def test_on_antigravity_a_subagent_s_undenied_command_passes_with_no_rewrite_or_allow(command):
    assert agy_guard(command) == ("", "", 0)


@pytest.mark.parametrize("tool, command", [
    ("read_file", "pgrep x"), ("", "pgrep x"), ("run_command", 7), ("run_command", None),
], ids=["other-tool", "no-tool", "non-string-command", "no-command"])
def test_on_antigravity_a_call_with_no_run_command_string_passes_with_no_output(tool, command):
    assert agy_guard(command, tool=tool) == ("", "", 0)
