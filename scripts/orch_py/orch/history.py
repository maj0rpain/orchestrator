"""The Session history module, a concept module with no noun: a clone's history
file, <autopilot dir>/history.jsonl, one JSON object a line. A line per ended
autopilot session holds its issue, title, phase word, start, end and result
(HistoryLine), the times UTC timestamps. The first line of a file already
filled from the session logs is its format line, `{"format": 1}`; a file
without one is still to be filled, so history_add never writes one itself, and
a file whose format line names another number is left as it is. A line that
does not parse, one cut short among them, is no line: every reader skips it.

Every writer holds the history lock, an exclusive flock on history.lock beside
the file - not on the file itself, which a whole rewrite replaces - and the
kernel drops it with the process that holds it. Whoever adds a line says how a
failed one is warned about; nothing here dies.
"""
from __future__ import annotations

import contextlib
import errno
import fcntl
import json
import os
from typing import Any, Callable, Iterator, NamedTuple, Optional

from orch.autopilot_session import autopilot_dir, epoch_iso
from orch.common import lines_of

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
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def _format_of(text: str) -> Any:
    """The format number the first line of the history file's <text> names;
    None where that is no format line."""
    return _json_object(text.split("\n", 1)[0]).get("format")


def _has_session(text: str, line: HistoryLine) -> bool:
    """Whether the history file's <text> has a line for <line>'s session:
    its issue and phase, started when it did."""
    session = (line.issue, line.phase, epoch_iso(line.start))
    for held in lines_of(text):
        fields = _json_object(held)
        if (fields.get("issue"), fields.get("phase"), fields.get("start")) == session:
            return True
    return False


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
            if _has_session(text, line):
                return ""
            new_line = "\n" if text and not text.endswith("\n") else ""
            with open(path, "ab") as f:
                f.write((new_line + _line_text(line)).encode("ascii"))
    except OSError as error:
        return error.strerror or str(error)
    return ""
