"""The paste guard, both its legs: main, PreToolUse on AskUserQuestion
(#1287, #1350), and stop_main, Stop (#1421), sharing one transcript scan.
hook.py's table picks the leg from its argument, never from the payload's
hook_event_name.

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

Claude Code only, the PreToolUse leg: Junie's nudge in the pass line is the
whole enforcement there. Junie reads the same hooks file, and a Stop entry has
no tool matcher, so stop_main may fire there; whether Junie fires Stop is
unverified, and on its payload or transcript the guard fails open like any
unreadable input (docs/host-capabilities.md, "Guard the batch question").
"""
from __future__ import annotations

import json
import os
import re
import time
from typing import Callable, List, Mapping, Optional, Tuple

from orch.hooks import core

# Seconds the guards keep re-reading the transcript for the paste before they
# refuse. env's ORCH_PASTE_GUARD_WAIT, a whole number of seconds no larger,
# may shorten it.
PASTE_GUARD_WAIT = 3

# Reads per second of the wait, and the sleep between two of them.
READS_PER_SECOND = 4
READ_INTERVAL = 0.25

# The tail every arming pass line ends with, before the view.md path. The scan's
# search and its capture pattern both read it, and a transcript without it
# cannot arm the guard. It is the tail of orch/spec_review.py's NUDGE.
NEEDLE = "; it is saved in "

# The command text that disarms the guard in a Bash tool_use. The scan's
# search and its decode both read it.
APPLY = "spec-review apply"

DENY_LEAD = ("Blocked by the orchestrator: the human has not seen this round's view in chat."
             " Do not ask this question with the ask tool. ")
BLOCK_LEAD = ("Blocked by the orchestrator: the human has not seen this round's view in your"
              " final reply. ")

# The whitespace a view and a paste are normalised on: what the bash guard's
# jq took for \s, Unicode's White_Space characters.
_WHITESPACE = re.compile("[\t\n\v\f\r \x85\xa0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f"
                         "\u3000]+")


class _Unreadable(Exception):
    """A transcript entry the scan cannot read: a field looked up in a value
    that is neither an object nor null."""


def _get(value, key):
    """<value>'s <key>: None for a None value or a missing key."""
    if value is None:
        return None
    if isinstance(value, dict):
        return value.get(key)
    raise _Unreadable(key)


def _or(value, default):
    """<value>, or <default> when it is None or false."""
    return default if value is None or value is False else value


def _tostring(value) -> str:
    """A string as it is, anything else as its compact JSON text."""
    if isinstance(value, str):
        return value
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False)


def _content(entry):
    return _get(_get(entry, "message"), "content")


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
    return [_or(use.get("id"), "") for use in _objects(content, "tool_use")
            if use.get("name") == "Bash"
            and APPLY in _tostring(_or(_get(use.get("input"), "command"), ""))]


def _result_text(content) -> str:
    """A tool result's content as text: a string as it is, an array's text
    blocks joined on newlines."""
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""
    return "\n".join(_tostring(text) for text in
                     (_or(block.get("text"), "") for block in _objects(content, "text")))


def _decode(raw: bytes):
    """One transcript line's entry, or None when it is not a JSON object."""
    try:
        entry = json.loads(raw.decode("utf-8", "replace"))
    except (ValueError, RecursionError):
        return None
    return entry if isinstance(entry, dict) else None


def _json_escaped(text: str) -> bytes:
    """<text> as JSON writes it inside a string: a backslash before each
    backslash and double quote."""
    return text.replace("\\", "\\\\").replace('"', '\\"').encode("utf-8")


def scan(transcript: str) -> Optional[Tuple[str, List[str]]]:
    """The armed view.md's path and the assistant text blocks written after
    its pass line, or None when the guard is not armed: no arming pass line,
    or an apply or human message after it. Raises OSError on a failed read
    and _Unreadable on an entry it cannot read.

    Bounded: only lines holding the needle or the apply literal, as JSON
    writes them, are decoded to find the last arming pass line and whether a
    later one disarms it - none at all when no line holds the needle - and
    then only the entries after that line, up to the first human message or
    apply call."""
    needle, apply = _json_escaped(NEEDLE), _json_escaped(APPLY)
    pass_line = re.compile(r"\.md passes: .*" + re.escape(NEEDLE) + r"(/.*/view\.md)\Z")
    applied: list = []
    pending: List[Tuple[int, bytes]] = []
    seen_needle = False
    pass_end, view, disarmed = None, "", False
    with open(transcript, "rb") as lines:
        offset = 0
        for raw in lines:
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
                        answers = _or(result.get("tool_use_id"), None)
                        if answers is not None and answers in applied:
                            continue
                        for text in _result_text(result.get("content")).split("\n"):
                            match = pass_line.search(text)
                            if match:
                                pass_end, view, disarmed = end, match.group(1), False
                else:
                    ids = _apply_ids(entry)
                    if ids:
                        applied += ids
                        disarmed = True
            pending = []
        if pass_end is None or disarmed:
            return None
        lines.seek(pass_end)
        blocks: List[str] = []
        for raw in lines:
            entry = _decode(raw)
            if entry is None:
                continue
            if _human(entry) or _apply_ids(entry):
                return None
            content = _content(entry)
            if entry.get("type") == "assistant" and isinstance(content, list):
                blocks += [_tostring(_or(block.get("text"), ""))
                           for block in _objects(content, "text")]
    return view, blocks


def _norm(text: str) -> str:
    return _WHITESPACE.sub(" ", text).strip(" ")


def pasted(view: str, blocks: List[str]) -> bool:
    """Whether one of <blocks> holds every non-blank line of the file
    <view>, whitespace normalised on both sides. Raises OSError when the
    file cannot be read."""
    with open(view, "rb") as f:
        text = f.read().decode("utf-8", "replace")
    lines = [line for line in (_norm(line) for line in text.split("\n")) if line]
    return any(all(line in block for line in lines) for block in map(_norm, blocks))


def _wait(env: Mapping[str, str]) -> int:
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
          sleep: Callable[[float], None] = time.sleep) -> Optional[str]:
    """The armed view.md to refuse with, or None - allow - when the guard is
    not armed, fails open, or finds the paste within the re-read window,
    sleeping through <sleep> between reads."""
    try:
        readable = (bool(transcript) and os.path.isfile(transcript)
                    and os.access(transcript, os.R_OK))
    except ValueError:
        readable = False
    if not readable:
        return None
    tries = _wait(env) * READS_PER_SECOND
    last_size, view = None, ""
    while True:
        try:
            size = os.stat(transcript).st_size
        except OSError:
            return None
        if size != last_size:
            last_size = size
            try:
                found = scan(transcript)
            except (OSError, _Unreadable):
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


def main(stdin_text: str, env: Mapping[str, str],
         sleep: Callable[[float], None] = time.sleep) -> core.Result:
    """PreToolUse on AskUserQuestion: denies the ask while the guard is
    armed and the view is not pasted."""
    payload = core.read_payload(stdin_text)
    if payload.tool != "AskUserQuestion":
        return core.Result()
    view = check(payload.transcript, env, sleep)
    if view is None:
        return core.Result()
    return core.Result(out=core.deny(DENY_LEAD + instruction(view)))


def stop_main(stdin_text: str, env: Mapping[str, str],
              sleep: Callable[[float], None] = time.sleep) -> core.Result:
    """Stop: blocks the turn's end while the guard is armed and the final
    reply does not hold the view."""
    payload = core.read_payload(stdin_text)
    if payload.stop_active:
        return core.Result()
    view = check(payload.transcript, env, sleep)
    if view is None:
        return core.Result()
    return core.Result(out=core.block(BLOCK_LEAD + instruction(view)))
