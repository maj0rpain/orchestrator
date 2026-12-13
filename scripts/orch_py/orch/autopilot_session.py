"""The Autopilot session module, a concept module with no noun: the autopilot
concept every noun reads. Whether this is an autopilot session, where a
clone's autopilot files live, the UTC timestamps the pause files hold, every
Limit pause file - its path, read, put, cap, held read and extend - and the
GitHub limit record the gh adapter's limit handling makes in an autopilot
process: the GitHub limit pause under the main checkout and a session's hit
file, in the format and at the path the bash gh adapter's limit record wrote
them (pinned by tests/github_pause/, ADR-0067).

It imports only the standard library and leaf modules, never the autopilot
noun, so any module may import it at its own import.
"""
from __future__ import annotations

import os
import time

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Callable, List, Mapping, Optional, Tuple

from orch.common import (ORCH_DIR_NAME, UTC_STAMP_FORMAT, die, file_write_atomic, read_text,
                         rm_f, warn)

# A GitHub pause is never recorded further ahead than this many seconds:
# no GitHub limit names a later reset.
AUTOPILOT_GITHUB_PAUSE_MAX = 3600


def autopilot_active(env: Mapping[str, str]) -> bool:
    """Whether <env> is an autopilot session's - the one reader of
    ORCH_AUTOPILOT, so no skill reads the variable itself."""
    return env.get("ORCH_AUTOPILOT", "") == "1"


# --- the pause files ------------------------------------------------------------


def epoch_iso(epoch: int) -> str:
    """Epoch seconds as a UTC timestamp."""
    return time.strftime(UTC_STAMP_FORMAT, time.gmtime(epoch))


def iso_epoch(text: str) -> Optional[int]:
    """The UTC timestamp <text>, YYYY-MM-DDTHH:MM:SSZ, as epoch seconds, or
    None for a value that does not read."""
    import calendar

    try:
        return calendar.timegm(time.strptime(text, UTC_STAMP_FORMAT))
    except ValueError:
        return None


def autopilot_dir(main: str) -> str:
    """Where a clone's autopilot files live under its main checkout <main>."""
    return "%s/%s/autopilot" % (main, ORCH_DIR_NAME)


def github_pause_file(main: str) -> str:
    """The GitHub limit file under <main>, the pause a GitHub API rate limit
    writes (#2577)."""
    return autopilot_dir(main) + "/github-limit"


def usage_pause_file(main: str) -> str:
    """The usage limit file under <main>: pickup paused until a usage
    limit's reset."""
    return autopilot_dir(main) + "/limit"


def github_early_file(main: str, pool: str) -> str:
    """The early GitHub pause's file for <pool> (core or graphql) under
    <main>: pickup paused, before any limit is hit, while the pool is below
    the github-reserve (#2577)."""
    return "%s/github-early-%s" % (autopilot_dir(main), pool)


def pause_epoch(path: str) -> int:
    """The reset recorded in the limit file <path> as epoch seconds; 0 when
    the file is missing or its text does not read."""
    return iso_epoch(read_text(path) or "") or 0


def pause_put(path: str, epoch: int) -> bool:
    """Records <epoch> in <path> as one UTC
    timestamp line, keeping a reset already there that is later and
    replacing one that is earlier or does not read. Whether it held: False
    when the file cannot be written."""
    if os.path.isfile(path) and not pause_epoch(path) < epoch:
        return True
    return file_write_atomic(path, epoch_iso(epoch) + "\n")


def github_reset_cap(epoch: int, now: float) -> int:
    """<epoch>, or <now> plus AUTOPILOT_GITHUB_PAUSE_MAX when <epoch> is
    further ahead."""
    return min(epoch, int(now) + AUTOPILOT_GITHUB_PAUSE_MAX)


def pause_held(path: str, now: float, capped: bool) -> Optional[str]:
    """Whether the limit file <path> pauses pickup at <now>, bash
    autopilot_pause_until's read: while its reset is ahead, the reset as
    shown (the file's text); once it has passed, the file removed and None.
    A <capped> file - the GitHub one or an early pool's - more than an hour
    ahead is first rewritten to an hour on, the cut warned; a failed rewrite
    still holds until the cut time, and the next read cuts again. The file
    is read once. A file gone after its existence check holds nothing and
    nothing is removed; one that exists but cannot be read dies `could not
    read <path>`, kept, never read as a passed reset - unlike one whose
    text reads but does not parse, removed as passed."""
    if not os.path.isfile(path):
        return None
    shown = read_text(path)
    if shown is None:
        if os.path.exists(path):
            die("could not read " + path)
        return None
    epoch = iso_epoch(shown) or 0
    if epoch <= now:
        rm_f(path)
        return None
    if capped:
        cut = github_reset_cap(epoch, now)
        if cut != epoch:
            shown = epoch_iso(cut)
            file_write_atomic(path, shown + "\n", make_directory=False)
            warn("the GitHub pause until %s is more than an hour away, which no GitHub limit"
                 " names; it is cut to %s" % (epoch_iso(epoch), shown))
    return shown


def pause_extend(path: str, epoch: int, log: str, what: str = "") -> None:
    """Records <epoch> as the reset of the limit file <path>, by
    pause_put's rule; <what> ("GitHub") prefixes "limit file" in a
    failure's note. A failed write is noted in <log> and on stderr, and is
    no failure of the caller."""
    if not pause_put(path, epoch):
        from orch.session_log import log_append

        message = "autopilot run: could not write the %slimit file %s" % (
            what + " " if what else "", path)
        warn(message)
        log_append(log, message + "\n")


# --- the GitHub limit record ----------------------------------------------------


def github_limit_record(env: Mapping[str, str], reset: int, now: float,
                        main_checkout: Callable[[], Optional[str]]) -> Tuple[int, List[str]]:
    """The GitHub limit record of <reset>: in an autopilot process -
    a tick or the session wrapper, each by a flag of its own, or a session
    (ORCH_AUTOPILOT=1) - the GitHub limit pause under the main checkout
    <main_checkout> answers (None when it cannot be read), its reset capped
    at an hour from <now>, kept if a later one is recorded; in a session,
    which has the wrapper's hit file path, the hit file too. A plain process
    writes nothing. Never fails. Returns the reset this call records - capped
    in an autopilot process, whatever the writes do, and <reset> as read in
    a plain one; never a later one already recorded - for the limit line to
    name, and one clause per failed write, in order, for it to carry."""
    if not (autopilot_active(env) or env.get("ORCH_AUTOPILOT_TICK", "")
            or env.get("ORCH_AUTOPILOT_RUN", "")):
        return reset, []
    capped = github_reset_cap(reset, now)
    clauses = []
    main = main_checkout()
    if main:
        if not pause_put(github_pause_file(main), capped):
            clauses.append("could not write the GitHub limit pause under " + main)
    else:
        clauses.append("could not write the GitHub limit pause: the main checkout is unreadable")
    hit = env.get("ORCH_AUTOPILOT_HIT_FILE", "")
    if autopilot_active(env) and hit and not pause_put(hit, capped):
        clauses.append("could not write the GitHub limit hit file " + hit)
    return capped, clauses
