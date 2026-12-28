"""The Session log module, a concept module with no noun: what a phase
session's log says about Claude Code usage limits, read in one pass by
session_log_read, the append the autopilot noun writes to a session log with
(log_append), and the warning it and the pause extend note there too
(log_warn). The Liveness module names the log
files; this module reads and appends to them. Times are epoch seconds. Ported
from the deleted bash session-log.sh, its one reader autopilot run's session
end.
"""
from __future__ import annotations

import json
import re
import time
from typing import Any, List, NamedTuple, Optional, Tuple

from orch.autopilot_session import logged_reset
from orch.common import is_json_number, json_int, lines_of, read_raw, warn
from orch.jq import jq_alternative

# The text of Claude Code's usage-limit message, with its reset time when it
# gives one: an epoch after `|`, or a `resets <time>`. Matched within one line,
# case-insensitively, as grep -Eio matches it.
LIMIT_PATTERN = re.compile(r"(usage|[0-9]+-hour|weekly) limit reached(\|[0-9]+|[^|]{0,8}resets [^|]*)?",
                           re.IGNORECASE)

# A `resets [<weekday>] <h>[:<mm>]<am|pm>` time, in lower-cased text.
RESETS_PATTERN = re.compile(r"resets\s+(([a-z]{3})[a-z]*\s+)?([0-9]{1,2})(:([0-9]{2}))?\s*(am|pm)")

DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")

# How long ago, in seconds, a `resets <time>` may have passed and still be read
# as passed, not as its next occurrence: 3 hours. It covers the gap between the
# limit message and the read of its log - the 2 hours print mode may wait for
# background tasks (autopilot's AUTOPILOT_BG_WAIT_MS) plus the wrapper's own
# steps - and stays far below the 19 hours at which a five-hour limit's bare
# time of day could mean tomorrow.
JUST_PASSED_WINDOW = 3 * 3600

DAY_SECONDS = 86400

# The longest final reply quoted, in characters, before it is cut with "…".
REPLY_MAX = 500


class SessionLog(NamedTuple):
    """What a session log says: whether the session stopped on a usage
    limit; the reset it named (None when none); the five-hour window's
    reset (logged_reset of its resetsAt, None when it names none) when its
    utilization is 0.9 or more (else None); and the last result event's text
    as one line, cut to REPLY_MAX characters with "…" appended ("" when it
    has none)."""

    limited: bool
    reset: Optional[int]
    early: Optional[int]
    reply: str


NOT_LIMITED = SessionLog(False, None, None, "")


def _at_clock(moment: int, wanted: int) -> int:
    """<moment>, in epoch seconds, moved to the local time of day <wanted>, in
    seconds since midnight: a clock change between now and then shifts a
    moment counted in 86400-second days off it."""
    clock = time.localtime(moment)
    shift = wanted - (clock.tm_hour * 3600 + clock.tm_min * 60 + clock.tm_sec)
    if shift > DAY_SECONDS // 2:
        shift -= DAY_SECONDS
    if shift < -DAY_SECONDS // 2:
        shift += DAY_SECONDS
    return moment + shift


def resets_epoch(text: str, now: float) -> Optional[int]:
    """The moment, in local time and as epoch seconds, of the `resets
    [<weekday>] <h>[:<mm>]<am|pm>` time in <text>, such as "resets 3pm" or
    "resets Mon 9am", seen from <now>; None when <text> holds none. The
    latest occurrence at or before <now> is the answer when it is less than
    JUST_PASSED_WINDOW before it, a time in the past; else the next one is,
    a day after it, or a week with a weekday."""
    found = RESETS_PATTERN.search(text.lower())
    if not found:
        return None
    day, h, m, ap = found.group(2) or "", int(found.group(3)), int(found.group(5) or 0), found.group(6)
    if not 1 <= h <= 12 or m > 59:
        return None
    if ap == "pm" and h != 12:
        h += 12
    if ap == "am" and h == 12:
        h = 0
    now_epoch = int(now)
    local = time.localtime(now_epoch)
    since = local.tm_hour * 3600 + local.tm_min * 60 + local.tm_sec
    wanted = h * 3600 + m * 60
    days_since = 0
    period = DAY_SECONDS
    if day:
        if day not in DAYS:
            return None
        days_since = (local.tm_wday - DAYS.index(day)) % 7
        period = 7 * DAY_SECONDS
    on_its_day = now_epoch - since + wanted - days_since * DAY_SECONDS
    # Still ahead on its own day: the latest one passed is a period earlier.
    still_ahead = _at_clock(on_its_day, wanted) > now_epoch
    latest = on_its_day - period if still_ahead else on_its_day
    passed = _at_clock(latest, wanted)
    if now_epoch - passed < JUST_PASSED_WINDOW:
        return passed
    return _at_clock(latest + period, wanted)


def _rejecting_reset(event: Any) -> Tuple[bool, Optional[int]]:
    """The last rate_limit_event's verdict, as (rejecting, reset): (False,
    None) when no window (top level or under unifiedWindows) has a status
    other than allowed or allowed_warning; else True with the latest reset
    among those windows (logged_reset of each resetsAt), or with None when
    none of them names one. An event of an unexpected shape rejects
    nothing."""
    info = jq_alternative(event.get("rate_limit_info") if isinstance(event, dict) else None, {})
    if not isinstance(info, dict):
        return False, None
    windows = jq_alternative(info.get("unifiedWindows"), {})
    if isinstance(windows, dict):
        windows = list(windows.values())
    elif not isinstance(windows, list):
        return False, None
    allowed = ("allowed", "allowed_warning")
    rejecting = [w for w in [info] + windows if isinstance(w, dict)
                 and jq_alternative(w.get("status"), "allowed") not in allowed]
    if not rejecting:
        return False, None
    resets = [logged_reset(w.get("resetsAt")) for w in rejecting]
    return True, max((reset for reset in resets if reset is not None), default=None)


def _early(event: Any) -> Optional[int]:
    """The five-hour window's reset (logged_reset of its resetsAt) when its
    utilization is 0.9 or more: the event's own when its rateLimitType is
    five_hour, else the one under unifiedWindows; None otherwise."""
    info = jq_alternative(event.get("rate_limit_info") if isinstance(event, dict) else None, {})
    if not isinstance(info, dict):
        return None
    if info.get("rateLimitType") == "five_hour":
        window = info
    else:
        windows = info.get("unifiedWindows")
        if windows is not None and not isinstance(windows, dict):
            return None
        window = (windows or {}).get("five_hour")
    if not isinstance(window, dict):
        return None
    use = window.get("utilization")
    return logged_reset(window.get("resetsAt")) if is_json_number(use) and use >= 0.9 else None


def _reply(result: str) -> str:
    """The final reply: <result>'s whitespace runs as one space, trimmed,
    cut to REPLY_MAX characters with "…" appended."""
    line = re.sub(r"\s+", " ", result)
    line = re.sub(r"^ | $", "", line)
    return line[:REPLY_MAX] + "…" if len(line) > REPLY_MAX else line


def log_append(log: str, text: str) -> None:
    """Appends <text> to the session log <log>; a failed write is lost, as
    bash's `>>` loses it."""
    try:
        with open(log, "a") as f:
            f.write(text)
    except OSError:
        pass


def log_warn(log: str, message: str) -> None:
    """Warns of <message> on stderr and appends it as a line to the session
    log <log>: the wrapper a tick starts has its stderr dropped, so the log
    is where the warning can be read."""
    warn(message)
    log_append(log, message + "\n")


def session_log_read(path: str, now: float) -> SessionLog:
    """Reads the session log at <path> in one pass. The last
    rate_limit_event decides first: a window whose status is neither
    allowed nor allowed_warning is a limit stop at the latest reset among
    such windows (logged_reset of each resetsAt), or at None when none of
    them names one. Only without such a window is the text read - the lines
    that do not parse as JSON in log order, then the last result event's
    text, never an assistant message or a tool result - and the last
    usage-limit message in it decides the reset, a `resets <time>` one read
    from <now>. The result event's text is left out of that search when its
    is_error is exactly false: it is then the session's last assistant
    message, not an error message. Any other is_error, or none, has it
    searched, and the reply is taken from it in every case. A missing or
    unreadable log is not limited, the rest empty."""
    text = read_raw(path)
    if text is None:
        return NOT_LIMITED
    last_rate_limit, last_result = None, None
    plain: List[str] = []
    for line in lines_of(text):
        try:
            event = json.loads(line, parse_int=json_int)
        except (ValueError, RecursionError):
            # A line nested too deep is a RecursionError.
            plain.append(line)
            continue
        if isinstance(event, dict) and event.get("type") == "rate_limit_event":
            last_rate_limit = event
        elif isinstance(event, dict) and event.get("type") == "result":
            last_result = event
    result = last_result.get("result") if last_result is not None else None
    result = result if isinstance(result, str) else ""
    early = _early(last_rate_limit)
    reply = _reply(result)
    rejecting, reset = _rejecting_reset(last_rate_limit)
    if rejecting:
        return SessionLog(True, reset, early, reply)
    # `is`, not `==`: 0 == False in Python, and only a JSON false counts.
    not_an_error = last_result is not None and last_result.get("is_error") is False
    searched = plain if not_an_error else plain + result.split("\n")
    hits = [found.group(0) for line in searched for found in LIMIT_PATTERN.finditer(line)]
    if not hits:
        return SessionLog(False, None, early, reply)
    hit = hits[-1]
    if "|" in hit:
        return SessionLog(True, logged_reset(hit.rsplit("|", 1)[1]), early, reply)
    return SessionLog(True, resets_epoch(hit, now), early, reply)
