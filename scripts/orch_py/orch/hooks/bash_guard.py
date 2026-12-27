"""The Bash hook, PreToolUse on Bash (run_command on Antigravity): the poll
deny on a plugin subagent's or an autopilot session's shell command (#2085).

The hook reads every host's payload through core.read_payload - on
Antigravity, whose root hooks.json runs it with `--host antigravity` on
PreToolUse for run_command, agy's payload. One scope test (_command_in_scope)
yields the command: a string command - tool_input.command on Claude Code and
Junie, toolCall.args.CommandLine of a run_command call on Antigravity, the
hook checking the tool name itself - from a session with ORCH_AUTOPILOT=1 in
the hook's environment, an Antigravity subagent (its conversationId differs
from its rootConversationId), or a plugin subagent (an agent_type starting
`orchestrator:orch-` or `orch-`). Everything else - an Antigravity root
session's command, a payload with no command, and a payload that is not JSON
- passes through with no output. Off Antigravity, a call with no autopilot
whose raw text holds neither `orch-` nor a JSON `\\u` escape passes before
any JSON parse.

An in-scope command is refused, in the host's shape (core.deny) and under
every permission mode, when it holds a pgrep or pkill word, or a path ending
in /pgrep or /pkill, anywhere outside single quotes and quoted-delimiter
heredoc bodies (is_poll): `pgrep -f x` in a wait loop matches the polling
shell's own command line, so the loop never ends, and `pkill -f x` kills that
shell. Double quotes, backticks, `$(...)`, `#` comments and unquoted heredoc
bodies all count, so a mention there is refused too and the reason says how
to quote it. Anything else gets no output: the hook never rewrites or allows
a command. The check is approximate on purpose, not a bash parser (ADR-0074).
"""
from __future__ import annotations

from collections import namedtuple

from orch.hooks import core
from orch.host import ANTIGRAVITY, HOSTS

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Mapping, Optional, Tuple


def _autopilot_active(env: Mapping[str, str]) -> bool:
    """Fast check for ORCH_AUTOPILOT=1, delegating to orch.autopilot_session
    only when ORCH_AUTOPILOT is present so unguarded calls avoid importing it."""
    if not env.get("ORCH_AUTOPILOT"):
        return False
    from orch.autopilot_session import autopilot_active

    return autopilot_active(env)


# The agent_type prefixes of the plugin's own subagents.
AGENT_PREFIXES = ("orchestrator:orch-", "orch-")

# The poll deny's reason.
POLL_REASON = (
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

# The words a poll is: pgrep and pkill, bare or as the end of a path.
POLL_WORDS = ("pgrep", "pkill")
POLL_PATHS = ("/pgrep", "/pkill")
# The characters that end a heredoc's delimiter word.
DELIMITER_END = " \t\n;&|()<>"
# A delimiter word with its quoting removed, so its terminator line.
UNQUOTE = str.maketrans("", "", "'\"\\")
# The double-quote marks and backslashes dropped from an unquoted-delimiter
# body, which tracks no quotes, so an apostrophe there hides nothing.
BODY_UNQUOTE = str.maketrans("", "", "\"\\")
# The characters the kept text splits into words on, each mapped to a space.
WORD_SPLIT = str.maketrans(dict.fromkeys("\t\n;&|()$`", " "))


Heredoc = namedtuple("Heredoc", ("terminator", "strip_tabs", "quoted"))
Heredoc.__doc__ = (
    """A heredoc a `<<` opens: its terminator line, whether its body lines
    drop leading tabs, and whether its delimiter word holds quoting."""
)


def _heredoc(command: str, start: int) -> Tuple[Optional[Heredoc], int]:
    """The Heredoc a `<<` ending just before index <start> of <command>
    opens, or None when its delimiter word is empty, and the index after
    that word."""
    strip_tabs = command.startswith("-", start)
    word_start = start + 1 if strip_tabs else start
    while word_start < len(command) and command[word_start] in " \t":
        word_start += 1
    word_end = word_start
    while word_end < len(command) and command[word_end] not in DELIMITER_END:
        word_end += 1
    word = command[word_start:word_end]
    if not word:
        return None, word_end
    terminator = word.translate(UNQUOTE)
    return Heredoc(terminator, strip_tabs, terminator != word), word_end


def _body_end(command: str, start: int, heredoc: Heredoc) -> int:
    """The index just past <heredoc>'s terminator line, its body starting at
    index <start> of <command>, or the command's end when no line ends it."""
    while start < len(command):
        line_end = command.find("\n", start)
        if line_end < 0:
            line_end = len(command)
        line = command[start:line_end]
        if (line.lstrip("\t") if heredoc.strip_tabs else line) == heredoc.terminator:
            return line_end + 1
        start = line_end + 1
    return len(command)


def _bodies(command: str, start: int, heredocs: list[Heredoc]) -> tuple[str, int]:
    """The kept text of the bodies of <heredocs>, queued in order, the first
    starting at index <start> of <command>, and the index just past the
    last: an unquoted-delimiter body kept with its double-quote marks and
    backslashes dropped, a quoted-delimiter body dropped."""
    kept = []
    for heredoc in heredocs:
        body_end = _body_end(command, start, heredoc)
        if not heredoc.quoted:
            kept.append(command[start:body_end].translate(BODY_UNQUOTE))
        start = body_end
    return "".join(kept), start


def is_poll(command: str) -> bool:
    """Whether <command> holds a pgrep or pkill word, or a path ending in
    /pgrep or /pkill, outside single quotes and quoted-delimiter heredoc
    bodies (#2085, ADR-0074). One pass keeps the command's text, dropping
    single-quoted text, the quote marks of single and double quotes and an
    escape's backslash, and the body of each heredoc whose delimiter holds
    quoting, up to its terminator line; a single quote or such a body left
    open drops the rest. An unquoted-delimiter body is kept with its
    double-quote marks and backslashes dropped, tracking no quotes. A `<<`
    opens a heredoc inside double quotes too, but `<<<` none. The kept text
    is split on blanks and on `;`, `&`, `|`, `(`, `)`, `$` and backtick."""
    kept = []
    heredocs = []
    in_double = False
    i = 0
    while i < len(command):
        char = command[i]
        if char == "\\":
            kept.append(command[i + 1:i + 2])
            i += 2
        elif char == "'" and not in_double:
            close = command.find("'", i + 1)
            if close < 0:
                break
            i = close + 1
        elif char == '"':
            in_double = not in_double
            i += 1
        elif command.startswith("<<<", i):
            kept.append("<<<")
            i += 3
        elif command.startswith("<<", i):
            heredoc, i = _heredoc(command, i + 2)
            if heredoc:
                heredocs.append(heredoc)
            kept.append(" ")
        elif char == "\n":
            kept.append(char)
            body_text, i = _bodies(command, i + 1, heredocs)
            kept.append(body_text)
            heredocs = []
        else:
            kept.append(char)
            i += 1
    words = "".join(kept).translate(WORD_SPLIT).split(" ")
    return any(word in POLL_WORDS or word.endswith(POLL_PATHS) for word in words)


def _cannot_be_in_scope(stdin_text: str, env: Mapping[str, str]) -> bool:
    """Whether a Claude Code or Junie call is out of scope on its raw text
    alone, with no JSON parse: no autopilot, and neither `orch-` nor a JSON
    `\\u` escape, so no agent_type can start with one of AGENT_PREFIXES.
    Never on Antigravity, which marks a subagent by its conversationId, not
    by an `orch-` string; the host is settled by core.payload_host before any
    parse, since hook.py's `--host` alone names Antigravity."""
    if core.payload_host(env) == ANTIGRAVITY or _autopilot_active(env):
        return False
    return "orch-" not in stdin_text and "\\u" not in stdin_text


def _command_in_scope(payload: core.Payload, env: Mapping[str, str]) -> Optional[str]:
    """<payload>'s command, when it is in scope: a string command - on
    Antigravity the CommandLine of a run_command call, the hook checking the
    tool name itself, elsewhere tool_input's command - from a session under
    env's ORCH_AUTOPILOT=1, an Antigravity subagent, or a plugin subagent
    (an agent_type with one of AGENT_PREFIXES). None otherwise. subagent is
    never set off Antigravity, nor agent_type on it, so the scope test needs
    no host branch."""
    if payload.host == ANTIGRAVITY:
        if payload.tool != HOSTS[ANTIGRAVITY].shell_tool:
            return None
        command = payload.tool_args.get("CommandLine")
    else:
        command = payload.tool_args.get("command")
    if not isinstance(command, str):
        return None
    if not (_autopilot_active(env) or payload.subagent
            or payload.agent_type.startswith(AGENT_PREFIXES)):
        return None
    return command


def main(stdin_text: str, env: Mapping[str, str]) -> core.Result:
    if _cannot_be_in_scope(stdin_text, env):
        return core.Result()
    payload = core.read_payload(stdin_text, env)
    command = _command_in_scope(payload, env)
    if command is None or not is_poll(command):
        return core.Result()
    return core.Result(out=core.deny(POLL_REASON, payload.host))
