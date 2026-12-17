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


@pytest.mark.parametrize("mode", ["default", "bypassPermissions"])
def test_a_pgrep_poll_is_denied_under_every_mode(mode):
    assert decision(guard(POLL, mode)) == "deny"


@pytest.mark.parametrize("command", [
    "pkill -f y", "echo $(pgrep x)", "echo `pgrep x`", "ls | xargs pkill", "timeout 5 pkill y",
    "while pgrep x; do sleep 5; done", "true|pgrep x", "/usr/bin/pgrep x",
    "/usr/local/bin/pkill x", "grep -n pgrep file", "echo a\npgrep x", "pgrep",
    "while a; do\n  pgrep x\ndone < file", "{ echo a; pgrep x; } < file",
    "echo a\\\n# pgrep", "echo \\;#x; pgrep y",
    "gh pr create --body \"$(cat <<'EOF'\ncase in point\nEOF\n)\"\npgrep x",
    "printf $'it\\'s\\n'; pkill -f x", "x=$(printf $'it\\'s'); pkill x",
    "x=`printf $'it\\'s'`; pkill x", "echo $$'a'; pkill x",
    "echo \\$'a\\'; pkill x; echo 'b'", "echo \\$$'it\\'s'; pkill x",
    "echo \"$'a\\'\"; pkill x", "cat <<EOF\n$'a\\'\nEOF\npkill x",
], ids=shown)
def test_an_unquoted_pgrep_or_pkill_word_is_denied(command):
    assert decision(guard(command)) == "deny"


# Inside backticks bash removes a backslash before `$` or `\`, and before `"`
# in backticks inside double quotes, before it parses the inner command, so
# the inner quoting is read after that removal (#5680); a `$(` frame, a
# heredoc body's backtick `\"` and a `\`` keep their reading.
@pytest.mark.parametrize("command", [
    "x=`printf \\$'it\\'s'`; pkill x", "x=`echo \\\\$'a\\'`; pkill x; echo 'b'",
    "x=`echo \\\\'`; pkill x", "x=`echo \"\\\\\"'\"`; pkill x",
    "x=$(echo \\$'a\\'; pkill x)", "x=`echo a` \\$'a\\'; pkill x; echo 'b'",
    "echo \\` \\$'a\\'; pkill x; echo 'b'", "x=`echo \\` a \\`; pkill x`",
    "x=\"`printf \\$'it\\'s'`\"; pkill x", "cat <<EOF\n`printf \\$'it\\'s'; pkill x`\nEOF",
    "x=\"`echo \\\\'`\"; pkill x", "x=\"`echo \\` a \\`; pkill x`\"",
    "x=\"`echo \\\"'\\\"; pkill x`\"", "x=\"`echo \\\"`\"; pkill x",
    "x=\"`echo \\\"`\"; echo \"a\"; pkill x",
    "cat <<EOF\n`echo \\\"; pkill x`\nEOF",
    "x=`:; echo a` \\$'a\\'; pkill x; echo 'b'", "x=`:\necho a` \\$'a\\'; pkill x; echo 'b'",
    "x=`: && echo a` \\$'a\\'; pkill x; echo 'b'", "x=`: || echo a` \\$'a\\'; pkill x; echo 'b'",
    "x=`echo a`; y=`:; echo b` \\$'a\\'; pkill x; echo 'b'",
    "x=`echo \"$(printf \\$'it\\'s')\"; pkill x`; echo 'b'",
    "x=\"`echo \\\"$(printf \\$'it\\'s')\\\"; pkill x`\"; echo 'b'",
    "x=`printf \\$\\$\\$'it\\'s'`; pkill x", "x=`printf \\$\\$'a\\'`; pkill x",
    "x=`echo \\\\\\$'a\\'`; pkill x", "x=`echo \\\\` \\$'a\\'; pkill x; echo 'b'",
], ids=shown)
def test_a_pkill_after_backtick_text_read_after_bash_s_backslash_removal_is_denied(command):
    assert decision(guard(command)) == "deny"


@pytest.mark.parametrize("command", [
    "x=`echo \\$'a\\'; pkill x'`", "x=\"$(echo `echo \\\"'\\\" ; pkill x ; \\\"'`)\"",
], ids=shown)
def test_a_pkill_quoted_in_backtick_text_read_after_bash_s_backslash_removal_passes(command):
    assert guard(command) == ("", "", 0)


# bash ends backtick text at its first unescaped backtick, whatever quote or
# substitution is open inside it, and runs the rest of the line (#5798).
@pytest.mark.parametrize("command", [
    "x=\"`echo 'a`\"; pkill x", "x=\"`echo $'a`\"; pkill x",
    "x=\"$(echo `echo \"a`)\"; pkill x", "x=\"$(echo `echo 'a`)\"; pkill x",
    "x=`echo 'a`; pkill x", "x=`echo \\$'a`; pkill x", "x=$(echo `echo 'a`); pkill x",
    "x=`:; echo 'a`; pkill x", "x=\"`echo $(echo 'a`)\"; pkill x",
    "x=\"`echo $(echo $'a`)\"; pkill x", "x=\"$(echo `echo $'a`)\"; pkill x",
    "x=`echo \"a`; pkill x", "x=`echo \"$(echo 'a`; pkill x",
    "x=\"`echo \"$(echo 'a`\"; pkill x", "x=$(echo `echo \"$(echo 'a`); pkill x",
    "x=`:&& echo 'a`; pkill x", "x=`:|| echo 'a`; pkill x", "x=`:\necho 'a`; pkill x",
    "x=`echo 'a\\\\`; pkill x", "x=`:; printf \\$'it\\'s'`; pgrep x",
    "x=`echo 'a\\'; pkill x`",
], ids=shown)
def test_a_pkill_after_a_quote_left_open_in_backtick_text_is_denied(command):
    assert decision(guard(command)) == "deny"


@pytest.mark.parametrize("command", [
    "x=`echo 'a\\`; pkill x'`", "x=`echo $'a\\`; pkill x'`", "x=\"`echo 'a\\`; pkill x'`\"",
    "x=\"$(echo `echo 'a\\`; pkill x'`)\"", "x=`:; echo 'a\\`; pkill x'`",
], ids=shown)
def test_a_pkill_quoted_behind_an_escaped_backtick_in_backtick_text_passes(command):
    assert guard(command) == ("", "", 0)


# A `#` comment in unquoted backtick text ends at the backtick that ends the
# text, and a `<<` there queues no heredoc, so bash runs the code after that
# backtick (#5846). The last command is an accepted false deny: bash reads its
# `pkill x` as heredoc text.
@pytest.mark.parametrize("command", [
    "x=`echo #`; pkill x", "x=`:; echo #`; pkill x", "x=`cat <<EOF`\npkill x",
    "x=`cat <<'E'\nfoo`; pkill x\nE", "x=`cat <<\"E\"\nfoo`; pkill x\nE",
    "x=`cat <<\\E\nfoo`; pkill x\nE", "x=`:; cat <<'E'\nfoo`; pkill x\nE",
    "x=`:; cat <<\"E\"\nfoo`; pkill x\nE", "x=`:; cat <<\\E\nfoo`; pkill x\nE",
    "x=$(echo `cat <<'E'\nfoo`); pkill x\nE", "x=$(echo `cat <<\"E\"\nfoo`); pkill x\nE",
    "x=$(echo `cat <<\\E\nfoo`); pkill x\nE", "x=`cat <<E\nfoo`; pkill x\nE",
    "x=`echo # a\\\\`; pkill x", "x=`echo # a\nb`; pkill x", "x=`cat <<E\npkill x\nE`",
], ids=shown)
def test_a_pkill_after_a_comment_or_heredoc_in_backtick_text_is_denied(command):
    assert decision(guard(command)) == "deny"


@pytest.mark.parametrize("command", [
    "x=`echo # pkill x`", "x=`echo # a\\`; pkill x`",
], ids=shown)
def test_a_pkill_in_a_comment_in_backtick_text_passes(command):
    assert guard(command) == ("", "", 0)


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


# bash pairs `$$` as the PID, so inside double quotes or an unquoted heredoc
# body a `$(` opens a substitution only when its `$` ends an odd run of `$`,
# counted from the end of the last backslash escape: `"$$("` opens none,
# `"\$$("` one.
@pytest.mark.parametrize("command", [
    'echo "$$(x"; pgrep y', 'echo "\\$$(pkill x)"', "cat <<EOF\n\\$$(pkill x)\nEOF",
    'echo "$$$(pkill x)"',
], ids=shown)
def test_a_pgrep_or_pkill_word_is_denied_however_a_quoted_dollar_run_before_a_paren_pairs(command):
    assert decision(guard(command)) == "deny"


# A substitution nested in another, either way round, is code too, bare or
# inside double quotes.
@pytest.mark.parametrize("command", [
    "echo $(echo `pgrep x`)", 'echo "$(echo `pgrep x`)"',
    "echo `echo $(pgrep x)`", 'echo "`echo $(pgrep x)`"',
], ids=shown)
def test_a_pgrep_word_in_a_substitution_nested_in_another_is_denied(command):
    assert decision(guard(command)) == "deny"


def test_the_poll_deny_gives_the_whole_reason_in_both_hosts_shapes():
    assert json.loads(guard("pgrep x").out) == {
        "hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                               "permissionDecisionReason": bash_guard.POLL_REASON},
        "decision": "block", "reason": bash_guard.POLL_REASON}


@pytest.mark.parametrize("command", [
    'grep "pgrep -f" file', "cat <<EOF\npgrep x\nEOF", "cat <<EOF\n$$(pkill x)\nEOF", "ls -l",
    "killall x", "bash -c 'pgrep x'", "sleep 5 # pgrep",
    "ps aux |\n# pgrep\ngrep x", "ls|# pgrep", "true &# pgrep", "(# pgrep\ntrue)",
    "(true)# pgrep", 'echo "a \\$(pgrep x)"', "echo \"$(echo 'pgrep')\"", 'echo "$(echo "pgrep")"',
    "git commit -m $'Don\\'t poll with pgrep'", "echo $'$(pgrep x)'", "echo $'`pgrep x`'",
], ids=shown)
def test_a_quoted_commented_or_heredoc_pgrep_passes(command):
    assert guard(command) == ("", "", 0)


@pytest.mark.parametrize("command", [
    "cat", "cat -", "read x", "python3", "node", "bash -s",
    "FOO=1 cat", "echo a; cat", "true && cat", "false || read x", "echo a\ncat",
    ">o cat", "cat 2>/dev/null", "cat | grep x < f",
    "node --test-only", "node -e1", "python3 -ic1", "python3 - -c1",
    'echo "$(date)" if; cat', "diff <(a) if; cat",
    "cat > f",
    'echo "`date`" if; cat', "echo $'it\\'s'; cat",
], ids=shown)
def test_a_plain_stdin_read_is_denied_outside_bypass_permissions(command):
    assert decision(guard(command, "default")) == "deny"


@pytest.mark.parametrize("command", [
    "cat <<EOF\nx\nEOF", "cat <<< x", "echo x | cat", "cat < f | grep x",
    "cat file", "python3 script.py", "read x </dev/null",
    "cat <<EOF\ncat\nread x\nEOF", 'echo "a; cat"', "echo a # ; cat",
    "echo a \\\n  cat", "printf a |\n# c\ncat", "cat >out file", "cat --help",
    "python3 -c 'print(1)'", "python3 -OOc1", "python3 -mjson.tool",
    "node --test", "node --eval=1",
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
    "cat >n <<'END-NOTES'\nx\nEND-NOTES\npgrep -f x",
    'cat <<E"N"D\nx\nEND\npgrep x',
    "x=$((1<<n))\necho\npgrep x",
    "((y = 1 +\n1<<n))\npgrep x",
    "cat <<<word\npgrep x",
    'cat <<"a\\"b"\nx\na"b\npgrep x',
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
    "cat <<EOF\n$(pgrep x)\nEOF",
    "cat <<EOF\n`pgrep x`\nEOF",
    "cat <<EOF\n$(( $(pgrep -c x) + 1 ))\nEOF",
    "cat <<-EOF\n\t$(pgrep x)\n\tEOF",
    "cat <<A <<'B'\n$(pgrep x)\nA\nb\nB",
    "cat <<EOF |\n$(pgrep x)\nEOF\ngrep y",
], ids=shown)
def test_a_pgrep_or_pkill_word_in_an_unquoted_heredoc_body_substitution_is_denied(command):
    assert decision(guard(command)) == "deny"


@pytest.mark.parametrize("command", [
    "cat <<EOF && pgrep x\n$(date)\nEOF", "cat <<EOF || pgrep x\n$(date)\nEOF",
    "{ cat <<EOF; pgrep x; }\n$(date)\nEOF", "cat <<EOF; pgrep x\n$(date)",
    "cat <<EOF\nEO\\\nF\npgrep x", "cat <<EOF \\\n$(pgrep x)\nEOF",
    "cat <<EOF \\\n && pkill -f server\nhello\nEOF",
    'cat <<EOF "a\nb" && pkill -f server\nhello\nEOF',
    "cat <<EOF \\\n && echo x\nhello\nEOF\npgrep x",
], ids=shown)
def test_a_pgrep_held_past_or_after_an_unquoted_heredoc_body_is_denied(command):
    assert decision(guard(command)) == "deny"


@pytest.mark.parametrize("command", [
    "cat <<EOF; cat\n$(date)\nEOF", "cat <<EOF\n$(date)\nEOF\ncat",
    "cat <<EOF\n$(date\nEOF\ncat", "cat <<EOF \\\n && cat\nhello\nEOF",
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
    "cat <<'A' <<B\n$(pgrep x)\nA\nb\nB", "cat <<EOF \\\n && echo x\npgrep x\nEOF",
    'cat <<EOF "a\nb"\npgrep x\nEOF', "x=$(cat <<EOF\npgrep x\nEOF\n)",
], ids=shown)
def test_a_quoted_escaped_or_plain_heredoc_body_passes(command):
    assert guard(command) == ("", "", 0)


LOOP = 'while read -r k; do\n  IFS= read -r value\n  echo "$k $value"\ndone < pairs.txt'


# A reader inside a still-open compound command is not judged (#3049); the
# documented false negatives, an unfed `{ echo start; cat; }` and a reader
# on an inner line of a multi-line command substitution or array literal,
# pass with them.
@pytest.mark.parametrize("command", [
    "{ read -r a; read -r b; } < file", LOOP,
    "for x in 1 2; do echo a; read -r v; done < file",
    "if a; then echo 1; elif b; then echo 2; read -r v; else :; fi < file",
    "case $x in\n  a) echo 1; read -r v ;;\n  *) echo 2 ;;\nesac < file",
    "echo x | ( echo a; cat; echo b )",
    "f() {\n  cat\n}\necho x | f",
    "while a; do\n  echo done\n  echo ${x}\n  echo {a,b}\n  echo $(date)\n"
    "  find . -exec echo {} \\;\n  read -r v\ndone < file",
    "x=$(\ncat\n)",
    "function f {\n  cat\n}\necho x | f",
], ids=shown)
def test_a_reader_inside_an_open_compound_passes(command):
    assert guard(command) == ("", "", 0)


@pytest.mark.parametrize("command", [
    "{ echo a; }; cat", "(cd a && ls); cat", "while read l; do :; done; cat",
    "if a; then b; elif c; then d; fi; cat", "case $x in a) echo 1 ;; esac; cat",
    "echo ${x}; cat", "echo if; cat", "echo \\(; cat", "cat | { read a; }",
    "gh pr create --body \"$(cat <<'EOF'\nfor the record\nEOF\n)\"\ncat",
    "x=`echo \\\\( a`; cat",
], ids=shown)
def test_a_reader_after_every_compound_has_closed_is_still_denied(command):
    assert decision(guard(command)) == "deny"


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
], ids=["stray-read", "heredoc"])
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
