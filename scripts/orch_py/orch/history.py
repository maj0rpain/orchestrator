"""The Session history module, a concept module with no noun: a clone's history
file, <autopilot dir>/history.jsonl, one JSON object a line. A line per ended
autopilot session holds its issue, title, phase word, start, end and result
(HistoryLine), the times UTC timestamps. The first line of a file already
filled from the session logs is its format line, `{"format": 1}`; a file
without one is still to be filled, so history_add never writes one itself, and
a file whose format line names another number is left as it is. A line that
does not parse, one cut short among them, is no line: every reader skips it,
and a whole rewrite drops it. history_lines reads a file's text for a reader
outside the clone. history_fill fills the file, once, from the
session logs' names and last changes, opening none; history_prune drops the
lines older than a year.

Every writer holds the history lock, an exclusive flock on history.lock beside
the file - not on the file itself, which a whole rewrite replaces - and the
kernel drops it with the process that holds it. Each caller says how a write
that failed is warned about; nothing here dies.
"""
from __future__ import annotations

import contextlib
import errno
import fcntl
import json
import os
from typing import (Any, Callable, Dict, Iterable, Iterator, List, Mapping, NamedTuple, Optional,
                    Set, Tuple)

from orch import liveness
from orch.autopilot_session import autopilot_dir, epoch_iso, iso_epoch
from orch.common import file_write_atomic, lines_of
from orch.phases import PHASES

# The format this version writes and knows.
HISTORY_FORMAT = 1

# What became of a session: its phase, or its sync, is finished; the phase or
# the sync goes on in another session; it asked the human; it failed; it
# stopped at a limit; or a read behind the result failed.
FINISHED = "finished"
CONTINUES = "continues"
ASKED = "asked"
FAILED = "failed"
LIMITED = "limited"
UNKNOWN = "unknown"

# How old a line's end must be for the line to be dropped: a year.
RETENTION_SECONDS = 365 * 24 * 60 * 60

# Why a whole rewrite failed: common.file_write_atomic names no reason.
UNWRITTEN = "it could not be written"

# How long a writer waits for the lock, in tenths of a second, the time
# between two tries.
LOCK_WAIT_TENTHS = 100


class HistoryLine(NamedTuple):
    """One ended session: its issue and the issue's title (None where the
    writer has none), its phase word, its start and end in epoch seconds,
    and its result, one of the words above."""

    issue: int
    title: Optional[str]
    phase: str
    start: int
    end: int
    result: str


class Session(NamedTuple):
    """Which session a line is for: its issue, its phase word and its start,
    a UTC timestamp, so two sort by time as text."""

    issue: int
    phase: str
    start: str


class HeldLine(NamedTuple):
    """A line the file holds: its text, without the newline, its session and
    its end, a UTC timestamp."""

    text: str
    session: Session
    end: str


def history_path(main: str) -> str:
    """The history file under the main checkout <main>."""
    return autopilot_dir(main) + "/history.jsonl"


@contextlib.contextmanager
def history_locked(main: str, sleep: Callable[[float], None]) -> Iterator[None]:
    """The history lock of the clone at <main>, held while entered, its
    directory made first. While another writer holds it, it is tried again
    every tenth of a second, <sleep> waiting between, for ten seconds, and
    then given up with an OSError that says so, as every other failure to
    take it is an OSError."""
    os.makedirs(autopilot_dir(main), exist_ok=True)
    with open(autopilot_dir(main) + "/history.lock", "ab") as hold:
        _lock_take(hold.fileno(), sleep)
        yield


def _lock_take(descriptor: int, sleep: Callable[[float], None]) -> None:
    """Takes the lock on the open file <descriptor>, as history_locked
    says."""
    for tried in range(LOCK_WAIT_TENTHS + 1):
        if tried:
            sleep(0.1)
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return
        except BlockingIOError:
            continue
    raise TimeoutError(errno.ETIMEDOUT, "another writer has held its lock for %d seconds"
                       % (LOCK_WAIT_TENTHS // 10))


def _history_text(path: str) -> str:
    """The text of the history file at <path>, "" for none; an OSError where
    it cannot be read."""
    try:
        with open(path, "rb") as f:
            return f.read().decode("utf-8", "surrogateescape")
    except FileNotFoundError:
        return ""


def _json_object(text: str) -> dict:
    """The JSON object the line <text> holds; an empty one where it holds
    none, a line cut short among them."""
    try:
        value = json.loads(text)
    except (ValueError, RecursionError):
        # A line nested too deep is a RecursionError.
        return {}
    return value if isinstance(value, dict) else {}


def _format_of(text: str) -> Any:
    """The format number the first line of the history file's <text> names;
    None where that is no format line."""
    return _json_object(text.split("\n", 1)[0]).get("format")


def _held_lines(text: str) -> List[HeldLine]:
    """The lines of the history file's <text>: never its format line, nor one
    that does not parse as a session's."""
    held = []
    for line in lines_of(text):
        fields = _json_object(line)
        issue, phase, start, end = (fields.get(name) for name in ("issue", "phase", "start", "end"))
        if isinstance(issue, int) and all(isinstance(value, str) for value in (phase, start, end)):
            held.append(HeldLine(line, Session(issue, phase, start), end))
    return held


def history_lines(text: str) -> Optional[Tuple[HistoryLine, ...]]:
    """The ended sessions the history file's <text> tells of, in its order;
    None where its format line names a format not known. A line whose times
    are none, or end before they start, is skipped as one cut short is. A
    title or a result that is no text is None or unknown."""
    if _format_of(text) not in (None, HISTORY_FORMAT):
        return None
    lines = []
    for held in _held_lines(text):
        start, end = iso_epoch(held.session.start), iso_epoch(held.end)
        if start is None or end is None or end < start:
            continue
        fields = _json_object(held.text)
        title, result = fields.get("title"), fields.get("result")
        lines.append(HistoryLine(held.session.issue, title if isinstance(title, str) else None,
                                 held.session.phase, start, end,
                                 result if isinstance(result, str) else UNKNOWN))
    return tuple(lines)


def _session_of(line: HistoryLine) -> Session:
    """The session <line> is for."""
    return Session(line.issue, line.phase, epoch_iso(line.start))


def _line_text(line: HistoryLine) -> str:
    """<line> as the file holds it, with its newline, in ASCII, so a line
    cut short never ends inside a character."""
    fields = dict(line._asdict(), start=epoch_iso(line.start), end=epoch_iso(line.end))
    return json.dumps(fields) + "\n"


def history_add(main: str, line: HistoryLine, sleep: Callable[[float], None]) -> str:
    """Adds <line> to the history file under <main>, under the history lock
    (<sleep> waits for it), on a new line where the last one was cut short,
    unless the file has a line for its session: "" when the file has one
    then, else why not."""
    path = history_path(main)
    try:
        with history_locked(main, sleep):
            text = _history_text(path)
            if _format_of(text) not in (None, HISTORY_FORMAT):
                return "its format is not %d, the one this version knows" % HISTORY_FORMAT
            if any(held.session == _session_of(line) for held in _held_lines(text)):
                return ""
            new_line = "\n" if text and not text.endswith("\n") else ""
            with open(path, "ab") as f:
                f.write((new_line + _line_text(line)).encode("ascii"))
    except OSError as error:
        return _reason(error)
    return ""


def _reason(error: OSError) -> str:
    """Why a write failed, from the <error> it met."""
    return error.strerror or str(error)


# --- the whole rewrites ---


def _rewritten(format_line: str, held: Iterable[HeldLine]) -> str:
    """The file's text of <format_line>, "" for none, and the lines
    <held>."""
    return format_line + "".join(line.text + "\n" for line in held)


def _format_line() -> str:
    """The first line of a filled file, with its newline."""
    return json.dumps({"format": HISTORY_FORMAT}) + "\n"


def _has_format_line(path: str) -> bool:
    """Whether the history file at <path> has a format line, of this format or
    another, by its first line alone; not where there is no file."""
    try:
        with open(path, "rb") as f:
            return _format_of(f.readline().decode("utf-8", "surrogateescape")) is not None
    except FileNotFoundError:
        return False


def history_fill(main: str, live: Set[int], titles: Mapping[int, str], env: Mapping[str, str],
                 sleep: Callable[[float], None]) -> str:
    """Fills the history file under <main> from the session logs still there,
    under the history lock (<sleep> waits for it), and gives it its format
    line, in one atomic write that keeps the lines it has: "" when it has a
    format line then, else why not. <live> is the issues in a live phase and
    <titles> each title the caller knows, by issue; <env> is what the liveness
    of a running session is read by. Asked again of a filled file, it only
    reads the first line."""
    path = history_path(main)
    try:
        if _has_format_line(path):
            return ""
        with history_locked(main, sleep):
            text = _history_text(path)
            # Another tick may have filled it before the lock was taken.
            if _format_of(text) is not None:
                return ""
            held = _held_lines(text)
            lines = "".join(_line_text(line) for line in _logged_lines(
                main, {line.session for line in held}, live, titles, env))
            if not file_write_atomic(path, _rewritten(_format_line(), held) + lines):
                return UNWRITTEN
    except OSError as error:
        return _reason(error)
    return ""


def _logged_lines(main: str, held: Set[Session], live: Set[int], titles: Mapping[int, str],
                  env: Mapping[str, str]) -> List[HistoryLine]:
    """The line of each session with a log under <main>, oldest first, but for
    the sessions <held>, which have one, and the running ones, which get
    theirs when they end. Its result is unknown, but finished for the last
    review session of a done flow (_done_reviews)."""
    lines = [HistoryLine(log.issue, titles.get(log.issue), log.phase, log.start, log.end, UNKNOWN)
             for log in liveness.logged_sessions(main)]
    lines.sort(key=lambda line: (line.start, line.issue))
    # The held and the running ones count here: either may be a flow's last.
    finished = _done_reviews(held | {_session_of(line) for line in lines}, live)
    since = {issue: liveness.run_since(main, str(issue), env)
             for issue in {line.issue for line in lines}}
    filled = []
    for line in lines:
        running_since = since[line.issue]
        running = running_since is not None and line.start >= running_since
        if running or _session_of(line) in held:
            continue
        filled.append(line._replace(result=FINISHED) if _session_of(line) in finished else line)
    return filled


def _done_reviews(sessions: Iterable[Session], live: Set[int]) -> Set[Session]:
    """The last review session of each flow among <sessions> that counts as
    done: it has a session of every stage, and its issue is not among <live>,
    those in a live phase."""
    flows: Dict[int, List[Session]] = {}
    for session in sessions:
        flows.setdefault(session.issue, []).append(session)
    stages = set(PHASES) - {"done"}
    return {max((session for session in flow if session.phase == "review"),
                key=lambda session: session.start)
            for issue, flow in flows.items()
            if issue not in live and stages <= {session.phase for session in flow}}


def history_prune(main: str, now: float, sleep: Callable[[float], None]) -> str:
    """Rewrites the history file under <main>, under the history lock (<sleep>
    waits for it), in one atomic write, without the lines that ended more than
    a year before <now> and those cut short: "" once it holds none, else why
    not. A file with no format line gets none, and one in another format is
    left as it is, which is no failure."""
    path = history_path(main)
    oldest = epoch_iso(int(now) - RETENTION_SECONDS)
    try:
        with history_locked(main, sleep):
            text = _history_text(path)
            named = _format_of(text)
            if named not in (None, HISTORY_FORMAT):
                return ""
            kept = _rewritten("" if named is None else _format_line(),
                              [line for line in _held_lines(text) if line.end >= oldest])
            if kept != text and not file_write_atomic(path, kept):
                return UNWRITTEN
    except OSError as error:
        return _reason(error)
    return ""
