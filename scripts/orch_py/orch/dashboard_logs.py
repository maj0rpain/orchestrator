"""The Dashboard logs module, a concept module with no noun: what the
dashboard's page takes from the autopilots' session logs, a session's last
steps and the weekly Claude usage. A log is Claude Code's stream of JSON
events, one a line, and may be many megabytes long, so only its start and its
end are read, never the whole of a large one, and neither again before the log
has changed (LogReader).

A step is a use of a tool, with its description or else its command, or a
message the session wrote; a subagent's count as its session's. A line that is
no event, such as the one a read's edge cuts, and an event of a shape not known
are no steps, so a log of a format not known costs only what it would tell.

A usage reading is a rate_limit_event that tells of the seven-day window. Most
logs have one among their first lines, and a long session has newer ones.
"""
from __future__ import annotations

import os
import re
from typing import Any, Dict, Iterable, List, NamedTuple, Optional, Tuple

from orch.autopilot_session import epoch_iso, iso_epoch, logged_reset
from orch.common import is_json_number, json_object
from orch.liveness import log_start, logs_dir

# The most steps told of a session, and the most characters of each text.
STEPS_MAX = 20
TEXT_MAX = 300

# How much of a log's end is read. The last 20 steps took 156 KB at the median
# of 1,373 logs, and 460 KB at most.
END_BYTES = 512 * 1024
# How much of a log's start is read for a usage reading.
START_BYTES = 64 * 1024

USAGE_EVENT = "rate_limit_event"
WEEK = "seven_day"
# The most use a reading may tell, as a fraction of the limit: 1000%.
USE_MAX = 10


class LogFile(NamedTuple):
    """A session log as it was when it was listed: its <path>, when its session
    <started> in epoch seconds, its <size> in bytes and when it last <changed>
    in nanoseconds."""

    path: str
    started: int
    size: int
    changed: int


class Step(NamedTuple):
    """A step: the <tool> used and what it was used for, None where the use
    does not tell; or, with no tool, a message's <text>."""

    tool: Optional[str]
    text: Optional[str]


class Usage(NamedTuple):
    """A reading of the weekly Claude usage: the <percent> used, when the limit
    <resets_at>, None where the reading does not tell, and when it was
    <read_at>, in epoch seconds."""

    percent: int
    resets_at: Optional[str]
    read_at: int


class LogTold(NamedTuple):
    """What a log tells: its last <steps>, and its newest <usage> reading."""

    steps: List[Step]
    usage: Optional[Usage]


NOTHING_TOLD = LogTold([], None)


def own_path_check(volume: str, path: str) -> None:
    """An OSError where <path>, which starts with <volume>, passes a link
    below it: a link could lead to any file outside the volume."""
    own = os.path.join(os.path.realpath(volume), os.path.relpath(path, volume))
    if os.path.realpath(path) != own:
        raise OSError("%s is a link" % path)


def _log_file(entry: os.DirEntry) -> Optional[LogFile]:
    """The session log <entry> is; None where it is none, or is gone."""
    started = log_start(entry.name)
    if started is None or not entry.is_file(follow_symlinks=False):
        return None
    try:
        found = entry.stat(follow_symlinks=False)
    except OSError:
        return None
    return LogFile(entry.path, started, found.st_size, found.st_mtime_ns)


def log_files(volume: str) -> Dict[str, LogFile]:
    """The session logs of the clone at <volume>, by file name; none where
    they cannot be listed, which costs the page only what they would tell."""
    folder = logs_dir(volume)
    try:
        own_path_check(volume, folder)
        with os.scandir(folder) as entries:
            found = {entry.name: _log_file(entry) for entry in entries}
    except OSError:
        return {}
    return {name: log for name, log in found.items() if log is not None}


# --- what a log's lines tell ----------------------------------------------------


def _event(line: bytes) -> Dict[str, Any]:
    """The event <line> holds, an empty one where it holds none."""
    return json_object(line.decode("utf-8", "replace"))


def _cut(value: object) -> Optional[str]:
    """<value> trimmed and cut to TEXT_MAX characters, the last one "…" where
    it was longer; None where it is no text or a blank one."""
    if not isinstance(value, str) or not value.strip():
        return None
    words = value.strip()
    return words if len(words) <= TEXT_MAX else words[:TEXT_MAX - 1] + "…"


def _block_step(block: object) -> Optional[Step]:
    """The step the content block <block> of an answer is, None for none."""
    if not isinstance(block, dict):
        return None
    if block.get("type") == "text":
        message = _cut(block.get("text"))
        return None if message is None else Step(None, message)
    tool = _cut(block.get("name"))
    if block.get("type") != "tool_use" or tool is None:
        return None
    given = block.get("input")
    if not isinstance(given, dict):
        return Step(tool, None)
    return Step(tool, _cut(given.get("description")) or _cut(given.get("command")))


def _event_steps(event: Dict[str, Any]) -> List[Step]:
    """The steps of <event>, in order; none where it is no answer."""
    message = event.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if event.get("type") != "assistant" or not isinstance(content, list):
        return []
    steps = [_block_step(block) for block in content]
    return [step for step in steps if step is not None]


def _last_steps(lines: List[bytes]) -> List[Step]:
    """The last STEPS_MAX steps of <lines>, in order."""
    steps: List[Step] = []
    for line in reversed(lines):
        # Looked for as text first: the lines between answers are mostly tool
        # results, the largest of a log.
        if b'"assistant"' not in line:
            continue
        steps = _event_steps(_event(line)) + steps
        if len(steps) >= STEPS_MAX:
            break
    return steps[-STEPS_MAX:]


def _written_at(event: Dict[str, Any]) -> Optional[int]:
    """When <event> was written, in epoch seconds; None where it does not
    tell. Claude Code writes the time with a fraction of a second."""
    written = event.get("written_at")
    if not isinstance(written, str):
        return None
    return iso_epoch(re.sub(r"\.[0-9]+Z$", "Z", written))


def _usage(event: Dict[str, Any], started: int) -> Optional[Usage]:
    """The usage reading <event> is, None for none, as where its use is no
    number from 0 to USE_MAX. One that tells no time counts from when its
    session <started>."""
    if event.get("type") != USAGE_EVENT:
        return None
    try:
        window = event["rate_limit_info"]["unifiedWindows"][WEEK]
        use = window["utilization"]
    except (KeyError, TypeError):
        # Another window's event, or a shape that is no reading.
        return None
    if not (is_json_number(use) and 0 <= use <= USE_MAX):
        return None
    reset = logged_reset(window.get("resetsAt"))
    written = _written_at(event)
    return Usage(round(use * 100), None if reset is None else epoch_iso(reset),
                 started if written is None else written)


def _last_usage(lines: List[bytes], started: int) -> Optional[Usage]:
    """The last usage reading among <lines>, None for none."""
    for line in reversed(lines):
        # Looked for as text first: parsing every line would take far longer.
        usage = _usage(_event(line), started) if USAGE_EVENT.encode() in line else None
        if usage is not None:
            return usage
    return None


# --- reading logs ---------------------------------------------------------------


def _log_read(log: LogFile) -> LogTold:
    """What <log> tells, read from its end, and from its start only where the
    end tells no usage reading. An OSError where it cannot be read."""
    with open(log.path, "rb") as f:
        f.seek(max(0, log.size - END_BYTES))
        end = f.read(END_BYTES).split(b"\n")
        usage = _last_usage(end, log.started)
        if usage is None:
            f.seek(0)
            usage = _last_usage(f.read(START_BYTES).split(b"\n"), log.started)
    return LogTold(_last_steps(end), usage)


class LogReader:
    """Reads session logs, and keeps what each told until it changes. One
    caller at a time may use it."""

    def __init__(self) -> None:
        self._kept: Dict[str, Tuple[LogFile, LogTold]] = {}

    def told(self, log: LogFile) -> LogTold:
        """What <log> tells; nothing where it cannot be read, which is tried
        again the next time."""
        kept = self._kept.get(log.path)
        if kept is not None and kept[0] == log:
            return kept[1]
        try:
            told = _log_read(log)
        except OSError:
            return NOTHING_TOLD
        self._kept[log.path] = (log, told)
        return told

    def newest_usage(self, logs: Iterable[LogFile]) -> Optional[Usage]:
        """The newest usage reading of <logs>, None for none. The last changed
        are read first, and none that last changed before the newest reading
        found: it cannot hold a newer one."""
        newest: Optional[Usage] = None
        for log in sorted(logs, key=lambda log: log.changed, reverse=True):
            if newest is not None and log.changed < newest.read_at * 10 ** 9:
                break
            usage = self.told(log).usage
            if usage is not None and (newest is None or usage.read_at > newest.read_at):
                newest = usage
        return newest

    def keep_only(self, logs: Iterable[LogFile]) -> None:
        """Forgets what every log but <logs>, those there now, told."""
        paths = {log.path for log in logs}
        self._kept = {path: kept for path, kept in self._kept.items() if path in paths}
