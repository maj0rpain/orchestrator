"""The paste guard, both its legs: main, PreToolUse on AskUserQuestion
(#1287, #1350), and stop_main, Stop (#1421), sharing one transcript scan.
hook.py's table picks the leg from its argument, never from the payload's
hook_event_name. On Antigravity, run from the root hooks.json with `--host
antigravity`, the legs guard ask_question and Stop, reading agy's
transcript_full.jsonl (see Antigravity below).

An attended spec review must paste `spec-review check`'s view into chat
before it asks the human about it, and in later rounds it drifts into asking
with no view on screen. `check` saves the view it printed to <dir>/view.md and
names that file in its stderr pass line. While that pass line arms the guard,
main refuses every AskUserQuestion - an ask unrelated to the spec review too -
and stop_main refuses to let the turn end, unless one assistant text block
written after the arming pass line holds the view; an earlier ask, refused or
not, proves nothing. Each hands the view back with the instruction to end the
turn on it and the question in one plain-text reply, not the ask tool
(ADR-0051): some hosts hide a long text written in the same response as a tool
call. The short confirmation ask after a near-miss answer passes: the human's
near-miss message disarmed the guard.

- Armed by the latest `check` pass line in a tool result that names a view.md
  (spec-review's NUDGE words it, in orch/spec_review.py). An unattended
  check's pass line carries no such tail, so it never arms.
- Disarmed by a later Bash tool_use whose command contains `spec-review
  apply`, whatever its exit status. The apply wins within its own call: a
  tool_result answering such a tool_use (by tool_use_id) never arms, so a
  combined `check && apply` call leaves the guard disarmed. A result with no
  tool_use_id, or another id, arms as usual.
- Disarmed too by a later human message (defined below): the guard's
  obligation is one turn long, the turn that ran `check`. A review the human
  walks away from - abandoned, stopped on a failure before apply, aborted -
  stops guarding at their next message; a review that carries on re-runs
  `check`, and that pass line arms the guard again.
- A paste is one assistant text block holding every non-blank line of
  view.md, both compared with their whitespace normalised (runs collapsed to
  one space, ends trimmed), so a re-wrapped paste counts and a view split
  across blocks does not.
- Only assistant and user entries count, never a request blob's copies, and a
  line that is not JSON is skipped.
- A human message is a user entry not marked isMeta whose content is a
  string, or an array holding a text block and no tool_result. Tool results
  and isMeta entries (skill-load bodies, command caveats) are not.
- Re-reads the transcript for up to PASTE_GUARD_WAIT seconds before it
  refuses: Claude Code does not reliably write a response's text block to the
  transcript by the time a hook fires (#1294). A paste already written is
  seen on the first read. An unchanged transcript - the same size as at the
  last read - is not scanned again: the wait only sleeps through its window.
  env's ORCH_PASTE_GUARD_WAIT may shorten the window, for the tests.
- Bounded scan: a fixed-string search finds the candidate lines (those
  holding the needle or the apply literal as JSON writes them), only those
  are decoded to find the last arming pass line and any later disarm, and
  then only the entries after that line, stopping at the first human message
  or apply call; the transcript is never decoded whole.
- Fails open: a missing or unreadable transcript, a view.md deleted, empty or
  unreadable, a transcript with no arming pass line, or a failed read or size
  read, or an entry the scan cannot read (indexing into a value that is
  neither an object nor null) all allow. So does a human message queued
  mid-turn - typed while the `check` turn is still running, if the host
  writes it to the transcript before that turn ends: it disarms the guard
  early, and that turn's Stop allows without a paste. So does a payload that
  is not a JSON object, or one with no transcript_path.
- stop_main allows when the payload's stop_hook_active is set: the session is
  already going on from this guard's refusal, so it cannot loop.

Antigravity: agy_scan reads the transcript_full.jsonl the payload's
transcriptPath leads to - the path itself, the file of that name in it when
it is a directory, else the one beside it - in place of scan, on the same
arm, paste and disarm rules: a human message is a USER_INPUT step from
USER_EXPLICIT, a paste one PLANNER_RESPONSE step's content, a Bash tool_use
a run_command call in its tool_calls, and a tool result a GENERIC step,
answering its PLANNER_RESPONSE's calls by position, since agy's steps carry
no call ids. stop_main allows when executionNum is above 0 or
continuationActive is set: agy keeps continuationActive false across its
forced continuations. The deny is agy's decision "deny", the Stop refusal
its decision "continue", and an allow writes nothing.

The PreToolUse leg runs on Claude Code and Antigravity, not Junie: Junie's
nudge in the pass line is the whole enforcement there. Junie reads
hooks/hooks.json, and a Stop entry has no tool matcher, so stop_main may fire
there; whether Junie fires Stop is unverified, and on its payload or
transcript the guard fails open like any unreadable input
(docs/host-capabilities.md, "Guard the batch question").
"""
from __future__ import annotations

import os
import time

from orch.hooks import core
from orch.host import ANTIGRAVITY, HOSTS, JUNIE
from orch.jq import JQ_WHITESPACE, JqUnreadable, jq_alternative, jq_field

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Callable, List, Mapping, Optional, Tuple

# Seconds the guards keep re-reading the transcript for the paste before they
# refuse. env's ORCH_PASTE_GUARD_WAIT, a whole number of seconds no larger,
# may shorten it.
PASTE_GUARD_WAIT = 3

# Reads per second of the wait, and the sleep between two of them.
READS_PER_SECOND = 4
READ_INTERVAL = 1 / READS_PER_SECOND

# The tail every arming pass line ends with, before the view.md path. The scan's
# search and its capture pattern both read it, and a transcript without it
# cannot arm the guard. It is the tail of orch/spec_review.py's NUDGE.
NEEDLE = "; it is saved in "

# The command text that disarms the guard in a Bash tool_use. The scan's
# search and its decode both read it.
APPLY = "spec-review apply"

# The payload keys that name a transcript, Claude Code's and Antigravity's: a
# payload whose raw text may hold neither has nothing for either leg to read.
TRANSCRIPT_KEYS = ("transcript_path", "transcriptPath")

# agy's transcript file, which its payload's transcriptPath leads to.
TRANSCRIPT_FULL = "transcript_full.jsonl"

DENY_LEAD = ("Blocked by the orchestrator: the human has not seen this round's view in chat."
             " Do not ask this question with the ask tool. ")
BLOCK_LEAD = ("Blocked by the orchestrator: the human has not seen this round's view in your"
              " final reply. ")

# The whitespace a view and a paste are normalised on: what the bash guard's
# jq took for \s, Unicode's White_Space characters (compiled lazily so unarmed
# hook invocations avoid importing `re`).
_WHITESPACE = None
_SCAN_CHUNK = 4 << 20  # 4 MiB chunk size for single-read C-level needle pre-scan


def _file_contains(handle, needle: bytes) -> Optional[bytes]:
    """Checks whether <handle> (positioned at 0) holds <needle> using large
    reads and C-level substring search. Returns the full bytes when the file
    fits in one chunk and matches (avoiding a second read), b"" when it is
    larger and matches, or None when <needle> is absent."""
    first = handle.read(_SCAN_CHUNK)
    if len(first) < _SCAN_CHUNK:
        return first if needle in first else None
    if needle in first:
        return b""
    overlap = len(needle) - 1
    tail = first[-overlap:] if overlap > 0 else b""
    while True:
        chunk = handle.read(_SCAN_CHUNK)
        if not chunk:
            return None
        if needle in (tail + chunk):
            return b""
        tail = chunk[-overlap:] if overlap > 0 else b""


def _newline_lines(data: bytes):
    """<data>'s lines as a file opened in binary gives them: each ending on
    its newline, a lone CR ending none - so a transcript read whole and one
    read from the file split alike."""
    import io

    return io.BytesIO(data)


def _content(entry):
    return jq_field(jq_field(entry, "message"), "content")


def _objects(items, kind):
    """The objects of <items> whose type is <kind>."""
    return [item for item in items if isinstance(item, dict) and item.get("type") == kind]


def _human(entry) -> bool:
    """Whether <entry> is a human message."""
    if entry.get("type") != "user" or entry.get("isMeta") is True:
        return False
    content = _content(entry)
    return isinstance(content, str) or (
        isinstance(content, list) and bool(_objects(content, "text"))
        and not _objects(content, "tool_result"))


def _apply_ids(entry) -> list:
    """The ids of <entry>'s Bash tool_uses whose command holds APPLY ("" for
    one with no id): none unless it is an assistant entry."""
    if entry.get("type") != "assistant":
        return []
    content = _content(entry)
    if not isinstance(content, list):
        return []
    return [jq_alternative(use.get("id"), "") for use in _objects(content, "tool_use")
            if use.get("name") == "Bash"
            and APPLY in core.jq_text_or_empty(jq_field(use.get("input"), "command"))]


def _result_text(content) -> str:
    """A tool result's content as text: a string as it is, an array's text
    blocks joined on newlines."""
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""
    return "\n".join(core.jq_text_or_empty(block.get("text"))
                     for block in _objects(content, "text"))


# Lazily populated stdlib `json` module (kept as a module attribute so tests
# may monkeypatch paste_guard.json to count decodes without paying for `json`
# import on unarmed hook calls).
json = None


def _decode(raw: bytes):
    """One transcript line's entry, or None when it is not a JSON object."""
    global json
    mod = json
    if mod is None:
        import json as _json

        json = mod = _json
    try:
        entry = mod.loads(raw.decode("utf-8", "replace"))
    except (ValueError, RecursionError):
        return None
    return entry if isinstance(entry, dict) else None


def _pass_line():
    """An arming pass line's pattern, its group the view.md path it names,
    built on NEEDLE as it stands at the scan."""
    import re

    return re.compile(r"\.md passes: .*" + re.escape(NEEDLE) + r"(/.*/view\.md)\Z")


def _json_escaped(text: str) -> bytes:
    """<text> as JSON writes it inside a string: a backslash before each
    backslash and double quote."""
    return text.replace("\\", "\\\\").replace('"', '\\"').encode("utf-8")


def _last_view(text: str, pass_line) -> str:
    """The view.md the last arming pass line among <text>'s lines names, or
    "" when none does."""
    view = ""
    for line in text.split("\n"):
        match = pass_line.search(line)
        if match:
            view = match.group(1)
    return view


def scan(transcript: str) -> Optional[Tuple[str, List[str]]]:
    """The armed view.md's path and the assistant text blocks written after
    its pass line, or None when the guard is not armed: no arming pass line,
    or an apply or human message after it. Raises OSError on a failed read
    and JqUnreadable on an entry it cannot read.

    Bounded: only lines holding the needle or the apply literal, as JSON
    writes them, are decoded to find the last arming pass line and whether a
    later one disarms it - none at all when no line holds the needle - and
    then only the entries after that line, up to the first human message or
    apply call."""
    needle, apply = _json_escaped(NEEDLE), _json_escaped(APPLY)
    with open(transcript, "rb") as lines:
        whole = _file_contains(lines, needle)
        if whole is None:
            return None
        pass_line = _pass_line()
        applied: list = []
        pending: List[Tuple[int, bytes]] = []
        seen_needle = False
        pass_end, view, disarmed = None, "", False
        if whole:
            raw_lines = _newline_lines(whole)
        else:
            lines.seek(0)
            raw_lines = lines
        offset = 0
        for raw in raw_lines:
            offset += len(raw)
            if needle in raw:
                seen_needle = True
            elif apply not in raw:
                continue
            # Nothing is decoded until a line holds the needle: without one
            # the guard cannot arm.
            pending.append((offset, raw))
            if not seen_needle:
                continue
            for end, line in pending:
                entry = _decode(line.replace(b"\0", b""))
                if entry is None:
                    continue
                if _human(entry):
                    disarmed = True
                elif entry.get("type") == "user" and isinstance(_content(entry), list):
                    for result in _objects(_content(entry), "tool_result"):
                        answers = jq_alternative(result.get("tool_use_id"), None)
                        if answers is not None and answers in applied:
                            continue
                        armed = _last_view(_result_text(result.get("content")), pass_line)
                        if armed:
                            pass_end, view, disarmed = end, armed, False
                else:
                    ids = _apply_ids(entry)
                    if ids:
                        applied += ids
                        disarmed = True
            pending = []
        if pass_end is None or disarmed:
            return None
        if whole:
            tail_lines = _newline_lines(whole[pass_end:])
        else:
            lines.seek(pass_end)
            tail_lines = lines
        blocks: List[str] = []
        for raw in tail_lines:
            entry = _decode(raw)
            if entry is None:
                continue
            if _human(entry) or _apply_ids(entry):
                return None
            content = _content(entry)
            if entry.get("type") == "assistant" and isinstance(content, list):
                blocks += [core.jq_text_or_empty(block.get("text"))
                           for block in _objects(content, "text")]
    return view, blocks


def transcript_full(path: str) -> str:
    """The transcript_full.jsonl agy's transcriptPath <path> leads to: <path>
    itself when it names that file, the file of that name inside it when it
    is a directory, else the one beside it. "" for no path."""
    if not path:
        return ""
    if os.path.basename(path) == TRANSCRIPT_FULL:
        return path
    if os.path.isdir(path):
        return os.path.join(path, TRANSCRIPT_FULL)
    return os.path.join(os.path.dirname(path), TRANSCRIPT_FULL)


def _tool_calls(step) -> list:
    """A PLANNER_RESPONSE step's tool calls, none when tool_calls is no
    list."""
    calls = step.get("tool_calls")
    return calls if isinstance(calls, list) else []


def _applies(call) -> bool:
    """Whether agy's tool call <call> is a run_command whose CommandLine
    holds APPLY. Raises JqUnreadable on a call or args that is no object."""
    command = jq_field(jq_field(call, "args"), "CommandLine")
    return (jq_field(call, "name") == HOSTS[ANTIGRAVITY].shell_tool
            and APPLY in core.jq_text_or_empty(command))


def agy_scan(transcript: str) -> Optional[Tuple[str, List[str]]]:
    """scan's answer on agy's transcript_full.jsonl, one step per line, in
    file order: the armed view.md's path and the PLANNER_RESPONSE contents
    written after its pass line, or None. A human message is a USER_INPUT
    step from USER_EXPLICIT; a paste is one PLANNER_RESPONSE step's content;
    a tool result is a GENERIC step, the GENERIC steps after a
    PLANNER_RESPONSE answering its tool_calls by position - agy's steps carry
    no call ids - and one past its last call answering none. Raises OSError
    on a failed read and JqUnreadable on a tool call it cannot read.

    Bounded only as far as positions allow: a transcript no line of which
    holds the needle is decoded not at all, else every step is, since
    counting a result's position takes every step before it."""
    needle = _json_escaped(NEEDLE)
    with open(transcript, "rb") as lines:
        whole = _file_contains(lines, needle)
        if whole is None:
            return None
        pass_line = _pass_line()
        if whole:
            raw_lines = _newline_lines(whole)
        else:
            lines.seek(0)
            raw_lines = lines
        view, blocks, disarmed = "", [], False
        calls: list = []
        answered = 0
        for raw in raw_lines:
            step = _decode(raw)
            if step is None:
                continue
            kind = step.get("type")
            if kind == "USER_INPUT" and step.get("source") == "USER_EXPLICIT":
                disarmed = True
            elif kind == "PLANNER_RESPONSE":
                blocks.append(core.jq_text_or_empty(step.get("content")))
                calls, answered = _tool_calls(step), 0
                if any(_applies(call) for call in calls):
                    disarmed = True
            elif kind == "GENERIC":
                answers = calls[answered] if answered < len(calls) else None
                answered += 1
                if answers is not None and _applies(answers):
                    continue
                armed = _last_view(core.jq_text_or_empty(step.get("content")), pass_line)
                if armed:
                    view, blocks, disarmed = armed, [], False
    if not view or disarmed:
        return None
    return view, blocks


def _norm(text: str) -> str:
    global _WHITESPACE
    if _WHITESPACE is None:
        import re

        _WHITESPACE = re.compile("[%s]+" % JQ_WHITESPACE)
    return _WHITESPACE.sub(" ", text).strip(" ")


def pasted(view: str, blocks: List[str]) -> bool:
    """Whether one of <blocks> holds every non-blank line of the file
    <view>, whitespace normalised on both sides. Raises OSError when the
    file cannot be read."""
    with open(view, "rb") as f:
        text = f.read().decode("utf-8", "replace")
    lines = [line for line in (_norm(line) for line in text.split("\n")) if line]
    return any(all(line in block for line in lines) for block in map(_norm, blocks))


def _window_seconds(env: Mapping[str, str]) -> int:
    """The window's length in seconds: PASTE_GUARD_WAIT, or env's
    ORCH_PASTE_GUARD_WAIT when it is a whole number smaller."""
    given = env.get("ORCH_PASTE_GUARD_WAIT", "")
    if given and all(c in "0123456789" for c in given) and int(given) < PASTE_GUARD_WAIT:
        return int(given)
    return PASTE_GUARD_WAIT


def _nonempty_readable(path: str) -> bool:
    try:
        size = os.stat(path).st_size
    except (OSError, ValueError):
        return False
    return size > 0 and os.access(path, os.R_OK)


def check(transcript: str, env: Mapping[str, str],
          sleep: Callable[[float], None] = time.sleep,
          read: Callable[[str], Optional[Tuple[str, List[str]]]] = scan) -> Optional[str]:
    """The armed view.md to refuse with, or None - allow - when the guard is
    not armed, fails open, or finds the paste within the re-read window,
    sleeping through <sleep> between reads and reading the transcript with
    <read>, scan or agy_scan."""
    try:
        readable = (bool(transcript) and os.path.isfile(transcript)
                    and os.access(transcript, os.R_OK))
    except ValueError:
        readable = False
    if not readable:
        return None
    tries = _window_seconds(env) * READS_PER_SECOND
    last_size, view = None, ""
    while True:
        try:
            size = os.stat(transcript).st_size
        except OSError:
            return None
        if size != last_size:
            last_size = size
            try:
                found = read(transcript)
            except (OSError, JqUnreadable):
                return None
            if found is None:
                return None
            view, blocks = found
            if not _nonempty_readable(view):
                return None
            try:
                if pasted(view, blocks):
                    return None
            except OSError:
                return None
        if tries <= 0:
            return view
        tries -= 1
        sleep(READ_INTERVAL)


def instruction(view: str) -> str:
    """The instruction both legs hand back on refusing, naming <view> and
    ending on its contents, its trailing newlines dropped."""
    try:
        with open(view, "rb") as f:
            contents = f.read().decode("utf-8", "replace").replace("\0", "").rstrip("\n")
    except OSError:
        contents = ""
    return ("End your turn on one plain-text reply, with no tool call: the view below word for"
            " word - every line, composing nothing of your own - then the question, its answer"
            " words spelled out; the human's next message is the answer. It is the view"
            " `spec-review check` printed and saved in %s:\n\n%s" % (view, contents))


def _check_host_transcript(payload: core.Payload, env: Mapping[str, str],
                           sleep: Callable[[float], None]) -> Optional[str]:
    """check's answer on the transcript <payload> names, read as its host
    writes it: agy's transcript_full.jsonl on Antigravity, else Claude
    Code's."""
    if payload.host == ANTIGRAVITY:
        return check(transcript_full(payload.transcript), env, sleep, agy_scan)
    return check(payload.transcript, env, sleep)


def main(stdin_text: str, env: Mapping[str, str],
         sleep: Callable[[float], None] = time.sleep) -> core.Result:
    """PreToolUse on the ask tool, AskUserQuestion or Antigravity's
    ask_question: denies the ask while the guard is armed and the view is
    not pasted."""
    if not core.raw_text_may_hold(stdin_text, *TRANSCRIPT_KEYS):
        return core.Result()
    payload = core.read_payload(stdin_text, env)
    # Not on Junie, whose pass line's nudge is the whole enforcement there.
    if payload.host == JUNIE or payload.tool != HOSTS[payload.host].ask_tool:
        return core.Result()
    view = _check_host_transcript(payload, env, sleep)
    if view is None:
        return core.Result()
    return core.Result(out=core.deny(DENY_LEAD + instruction(view), payload.host))


def stop_main(stdin_text: str, env: Mapping[str, str],
              sleep: Callable[[float], None] = time.sleep) -> core.Result:
    """Stop: blocks the turn's end while the guard is armed and the final
    reply does not hold the view."""
    if not core.raw_text_may_hold(stdin_text, *TRANSCRIPT_KEYS):
        return core.Result()
    payload = core.read_payload(stdin_text, env)
    if _going_on(payload):
        return core.Result()
    view = _check_host_transcript(payload, env, sleep)
    if view is None:
        return core.Result()
    return core.Result(out=core.block(BLOCK_LEAD + instruction(view), payload.host))


def _going_on(payload: core.Payload) -> bool:
    """Whether the session is already going on from a Stop hook's refusal:
    Claude Code's stop_hook_active, or on Antigravity an executionNum above
    0 or continuationActive - which alone stays false across agy's forced
    continuations."""
    return (payload.stop_active or payload.continuation_active
            or (payload.execution or 0) > 0)
