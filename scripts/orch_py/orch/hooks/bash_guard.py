"""The Bash hook, PreToolUse on Bash (run_command on Antigravity): the one
decision for a plugin subagent's or an autopilot session's shell command
(#2001, #2002, #2085, #2567).

In scope on Claude Code and Junie: an agent_type starting
`orchestrator:orch-` or `orch-`, or ORCH_AUTOPILOT=1 in the hook's
environment, and a string tool_input.command.
Everything else, a payload with no command, and a payload that is not JSON,
passes through with no output and no walk.

The hook walks the command at most once (orch.hooks.bash_walk) and emits
exactly one decision, in this order:
  1. deny, when the command holds an unquoted pgrep or pkill word, under
     every permission mode. `pgrep -f x` in a wait loop matches the polling
     shell's own command line, so the loop never ends; `pkill -f x` kills
     that shell. A word inside a `$(...)` or backtick substitution within
     double quotes (#5077) or in an unquoted-delimiter heredoc body (#5133)
     counts as unquoted, as bash runs it; a quoted-delimiter body is still
     text. The walk goes on past a stdin reader looking for one.
  2. else deny, when a part is a plain stdin read (is_reader), naming the
     first such part, under any mode but bypassPermissions: nothing will feed
     it, so it would hang. A part that starts inside an open compound command
     (a group, subshell, loop, `if`, `case` or function body) is not judged:
     its stdin is whatever feeds the compound as a whole, a redirection after
     its closer or a pipe before its opener. Accepted false negative: an
     unfed reader inside a compound, `{ echo start; cat; }`, passes and would
     hang, and so does a reader on an inner line of a multi-line command
     substitution or array literal, which the walker keeps inside an open `(`
     (#3049).
  3. else, under bypassPermissions, allow with the command rewritten to
     `exec </dev/null`, a newline, then the original, so a stray read gets
     end-of-file at once; heredocs and here-strings inside the command still
     feed their readers, as they redirect after the exec, and a pipe feeds
     only the commands after it. An already-prefixed command is returned
     unchanged, still allowed. Under bypassPermissions the walk looks only
     for a pgrep or pkill word.
  4. else no output.

On Antigravity, whose root hooks.json runs this hook with `--host
antigravity` on PreToolUse for run_command, the payload is agy's (read by
core.read_payload) and the hook checks the tool name itself. In scope: a
subagent's payload (its conversationId differs from its rootConversationId),
or ORCH_AUTOPILOT=1 in the hook's environment, with a string
toolCall.args.CommandLine; a root session's command passes untouched. The
same walk denies, in agy's shape, steps 1 and 2 with the same reasons, and
nothing else is written: agy's payload carries no permission mode, and agy's
"allow", the one decision that carries a rewritten command, would also
approve the call past agy's own permission check, so step 3 never applies.
"""
from __future__ import annotations

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Mapping

from orch.common import SPACE
from orch.hooks import core
from orch.host import ANTIGRAVITY


def _autopilot_active(env: Mapping[str, str]) -> bool:
    """Fast check for ORCH_AUTOPILOT=1, delegating to orch.autopilot_session
    only when ORCH_AUTOPILOT is present so unguarded calls avoid importing it."""
    if not env.get("ORCH_AUTOPILOT"):
        return False
    from orch.autopilot_session import autopilot_active

    return autopilot_active(env)

# The line a bypassPermissions rewrite puts before the command.
STDIN_CLOSE = "exec </dev/null\n"

# The agent_type prefixes of the plugin's own subagents.
AGENT_PREFIXES = ("orchestrator:orch-", "orch-")

# The poll deny's reason.
POLL_REASON = (
    "This Bash call holds an unquoted pgrep or pkill word. pgrep and pkill match this"
    " shell's own command line, so a poll never ends and a kill kills this shell. To wait"
    " for a re-callable command (verification run, review ci, spec-review wait), run the"
    " same command again: it goes on waiting for the same work, and exits 75 while it is"
    " still running. To wait for any other long command, rerun it in the foreground with"
    " timeout: 600000; if the host moves it to the background, wait for its completion"
    " notice and use its exit code, never starting a second copy (host capability *Run a"
    " long command*). If the word is only an argument, such as a grep pattern, quote it.")

# Lazily compiled regexes for in-scope command scanning so out-of-scope calls
# (root session Bash tool calls) pay no `re` import or compilation cost.
_POLL_SPLIT = None
_REDIRECT_ALONE = None
_REDIRECT = None
_ASSIGNMENT = None
_PYTHON_CODE = None


def _ensure_regexes() -> None:
    global _POLL_SPLIT, _REDIRECT_ALONE, _REDIRECT, _ASSIGNMENT, _PYTHON_CODE
    if _POLL_SPLIT is not None:
        return
    import re

    # The characters a pgrep or pkill word is split on, besides whitespace.
    _POLL_SPLIT = re.compile(r"[;&|()$`]")
    # An output redirection word: alone (its target the next word), or joined
    # to its target.
    _REDIRECT_ALONE = re.compile(r"([0-9]*|&)>(>|&)?\Z")
    _REDIRECT = re.compile(r"([0-9]*|&)>")
    # A leading VAR=value word.
    _ASSIGNMENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=")
    # A python single-dash word giving it its code or module (-c, -m, -c<code>,
    # -Ic1, -Bmpytest): c or m after zero or more no-argument flag letters. `i`
    # is left out (python then reads stdin after the code); W and X are left out
    # (they take the rest of the word as their value).
    _PYTHON_CODE = re.compile(r"-[bBdEIOPqRsSuvx]*[cm]")


def read_words(text: str) -> list:
    """The words bash's `read -ra` splits <text> into under the default IFS:
    its first line, split on spaces and tabs."""
    first = text.split("\n", 1)[0]
    if "\t" in first:
        first = first.replace("\t", " ")
    return [word for word in first.split(" ") if word]


def is_poll(unquoted: str) -> bool:
    """Whether the unquoted text of a command part holds a word equal to
    pgrep or pkill, or a path ending in /pgrep or /pkill (#2085). Words split
    on whitespace and on `;`, `&`, `|`, `(`, `)`, `$` and backtick."""
    if "pgrep" not in unquoted and "pkill" not in unquoted:
        return False
    _ensure_regexes()
    return any(word in ("pgrep", "pkill") or word.endswith(("/pgrep", "/pkill"))
               for word in read_words(_POLL_SPLIT.sub(" ", unquoted)))


# The stdin-read deny's reason, naming the reader part.
READER_REASON = ("This Bash call reads stdin, which nothing will feed, so it would hang: '%s'."
                 " Supply input with a heredoc, <<<, a pipe or </dev/null.")

_PYTHON_NO_READ = ("-h", "-V", "-VV", "-?", "--help", "--version", "--help-all", "--help-env",
                   "--help-xoptions")
# node's no-read options, besides a word starting --eval= or --run=. Not
# --print=*, bare -p or --print (node reads its script from stdin under them),
# nor the joined short forms -e<code> and -p<code> (node rejects them).
_NODE_NO_READ = ("-h", "-v", "--help", "--version", "--v8-options", "--completion-bash",
                 "--test")


def is_no_read_option(interpreter: str, word: str) -> bool:
    """Whether option <word> is a no-read option of <interpreter> (node, or
    else python or python3): one under which the program reads no script from
    stdin, because it gives the program its code, its module or its mode, or
    makes it print and exit."""
    if interpreter == "node":
        return word in _NODE_NO_READ or word.startswith(("--eval=", "--run="))
    _ensure_regexes()
    return word in _PYTHON_NO_READ or bool(_PYTHON_CODE.match(word))


def script_is_stdin(interpreter: str, args: list) -> bool:
    """Whether <interpreter> run with <args> reads its script from stdin. The
    words are read left to right and the first decisive one decides: a
    no-read option, no; a lone -, yes; a word that is not an option, no (it
    names a script, or is an option's value); no decisive word, yes. Words
    after a lone - belong to the script, so they never excuse the read."""
    for word in args:
        if is_no_read_option(interpreter, word):
            return False
        if word == "-":
            return True
        if not word.startswith("-"):
            return False
    return True


def is_reader(head: str) -> bool:
    """Whether the pipeline head <head> is a plain stdin read (#2002). A head
    is a plain read when its first word, after leading VAR=value words and
    with output redirections dropped (they feed nothing to stdin, so they
    name no file argument), is `cat` with no file argument (only options
    other than --help and --version, or `-`), `read`, `python`, `python3` or
    `node` whose script is stdin (script_is_stdin), or `bash`/`sh` with `-s`
    first - and the head holds no `<`, which would feed it. A `|` feeds only
    the commands after it, so only the head is judged. First-word matching
    only."""
    if "<" in head:
        return False
    _ensure_regexes()
    words = []
    skip = False
    for word in read_words(head):
        if skip:
            skip = False
        elif _REDIRECT_ALONE.match(word):
            skip = True
        elif not _REDIRECT.match(word):
            words.append(word)
    k = 0
    while k < len(words) and _ASSIGNMENT.match(words[k]):
        k += 1
    if k >= len(words):
        return False
    command, args = words[k], words[k + 1:]
    if command == "cat":
        return (all(word.startswith("-") for word in args)
                and not any(word in ("--help", "--version") for word in args))
    if command in ("python", "python3", "node"):
        return script_is_stdin(command, args)
    if command == "read":
        return True
    if command in ("bash", "sh"):
        return args[:1] == ["-s"]
    return False


class _Scan:
    """The walk's test: a pgrep or pkill word ends the walk; else, when
    readers are wanted, the first part outside every compound whose head is
    a plain stdin read is kept, leading whitespace trimmed."""

    def __init__(self, readers_wanted: bool):
        self.readers_wanted = readers_wanted
        self.poll = False
        self.reader = ""

    def part(self, part: str, unquoted: str, head: str, inside: bool) -> bool:
        if is_poll(unquoted):
            self.poll = True
            return True
        if self.readers_wanted and not inside and not self.reader and is_reader(head):
            self.reader = part.lstrip(SPACE)
        return False


def _scoped_command(stdin_text: str, env: Mapping[str, str]):
    """The payload object and its command, when the payload is in scope: an
    object whose tool_input.command is a string, from a plugin subagent or
    under env's ORCH_AUTOPILOT=1. None otherwise."""
    autopilot = _autopilot_active(env)
    # Fast-path out-of-scope root-session calls without importing `json`:
    # every in-scope non-autopilot agent_type starts with "orch-" or
    # "orchestrator:orch-", so both contain "orch-" (unless JSON \u-escaped).
    if not autopilot and "orch-" not in stdin_text and "\\u" not in stdin_text:
        return None
    import json

    try:
        data = json.loads(stdin_text)
    except ValueError:
        return None
    if not isinstance(data, dict) or not isinstance(data.get("tool_input"), dict):
        return None
    command = data["tool_input"].get("command")
    if not isinstance(command, str):
        return None
    agent = data.get("agent_type")
    if not autopilot and not (
            isinstance(agent, str) and agent.startswith(AGENT_PREFIXES)):
        return None
    return data, command


def _deny_reason(command: str, readers_wanted: bool) -> str:
    """The reason <command> is denied, from one walk: POLL_REASON for a
    pgrep or pkill word, else, when <readers_wanted>, READER_REASON naming
    its first plain stdin read; "" when it is not denied."""
    from orch.hooks import bash_walk

    scan = _Scan(readers_wanted)
    # The command as the bash hook walked it, read through `$(...)`: its
    # trailing newlines and any NUL gone.
    bash_walk.walk(command.replace("\0", "").rstrip("\n"), scan.part)
    if scan.poll:
        return POLL_REASON
    if scan.reader:
        return READER_REASON % scan.reader
    return ""


def _antigravity_main(payload: core.Payload, env: Mapping[str, str]) -> core.Result:
    """The decision on agy's PreToolUse payload <payload>: in scope, a
    run_command call - the hook checks the tool name itself - from a
    subagent or under env's ORCH_AUTOPILOT=1, its CommandLine a string; then
    a deny in agy's shape, or no output. Never an allow: agy's allow, the
    one decision that carries a rewritten command, also approves the call
    past agy's own permission check."""
    command = payload.tool_args.get("CommandLine")
    in_scope = payload.subagent or _autopilot_active(env)
    if payload.tool != core.ANTIGRAVITY_SHELL_TOOL or not isinstance(command, str) or not in_scope:
        return core.Result()
    reason = _deny_reason(command, readers_wanted=True)
    return core.Result(out=core.deny(reason, payload.host) if reason else "")


def main(stdin_text: str, env: Mapping[str, str]) -> core.Result:
    # The host is settled before any parse, so a Claude Code or Junie call
    # parses its payload once, in _scoped_command: core.payload_host, the
    # rule core.read_payload applies, read here with no project path, since
    # hook.py's `--host` alone names Antigravity.
    if core.payload_host(env) == ANTIGRAVITY:
        return _antigravity_main(core.read_payload(stdin_text, env), env)
    scoped = _scoped_command(stdin_text, env)
    if scoped is None:
        return core.Result()
    data, command = scoped
    bypass = data.get("permission_mode") == "bypassPermissions"
    reason = _deny_reason(command, readers_wanted=not bypass)
    if reason:
        return core.Result(out=core.deny(reason))
    if not bypass:
        return core.Result()
    rewritten = command if command.startswith(STDIN_CLOSE) else STDIN_CLOSE + command
    return core.Result(out=core.allow(dict(data["tool_input"], command=rewritten)))
