"""The Autopilot session module, a concept module with no noun: the autopilot
concept every noun reads. Whether this is an autopilot session, where a
clone's autopilot files live, the UTC timestamps the pause files hold, the
reset a session log names as epoch seconds (logged_reset), every Limit pause
as one LimitPause value per kind - usage_pause, github_pause and
early_pause, each holding its file's path, whether the hour cap applies, and
its held line's wording and stream, with its held read, ends, put, cap and
extend, the hour cap stated once in the module - and the GitHub limit record the
gh adapter's limit handling makes in an autopilot process: the GitHub limit
pause under the main checkout and a session's hit file, in the format and at
the path the bash gh adapter's limit record wrote them (pinned by
tests/test_github_limit_record.py and tests/test_autopilot_session.py,
ADR-0067).

It imports only the standard library and leaf modules, never the autopilot
noun, so any module may import it at its own import.
"""
from __future__ import annotations

import os
import time
from collections import namedtuple

from orch.common import (ORCH_DIR_NAME, UTC_STAMP_FORMAT, file_write_atomic, is_json_number,
                         plain_number, read_text, read_text_or_die, rm_f, warn)

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Any, Callable, List, Mapping, Optional, Tuple

# A GitHub pause is never recorded further ahead than this many seconds:
# no GitHub limit names a later reset.
AUTOPILOT_GITHUB_PAUSE_MAX = 3600

# 9999-12-31T23:59:59Z, the last moment a UTC timestamp can write and read back.
LAST_EPOCH = 253402300799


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


def logged_reset(value: Any) -> Optional[int]:
    """The usage reset <value>, a JSON number or a digits text from a session
    log, as epoch seconds, a fraction floored. None for any other value, and
    for a number that is no moment from 1 to LAST_EPOCH. Never raises."""
    if isinstance(value, str) and plain_number(value):
        epoch = int(value)
    elif is_json_number(value):
        epoch = value
    else:
        return None
    # Compared before int, which raises on a NaN or an infinity: neither is in
    # the range.
    return int(epoch) if 1 <= epoch < LAST_EPOCH + 1 else None


def autopilot_dir(main: str) -> str:
    """Where a clone's autopilot files live under its main checkout <main>."""
    return "%s/%s/autopilot" % (main, ORCH_DIR_NAME)


def _github_pause_file(main: str) -> str:
    """The GitHub limit file under <main>, the pause a GitHub API rate limit
    writes (#2577)."""
    return autopilot_dir(main) + "/github-limit"


def _usage_pause_file(main: str) -> str:
    """The usage limit file under <main>: pickup paused until a usage
    limit's reset."""
    return autopilot_dir(main) + "/limit"


def _github_early_file(main: str, pool: str) -> str:
    """The early GitHub pause's file for <pool> (core or graphql) under
    <main>: pickup paused, before any limit is hit, while the pool is below
    the github-reserve (#2577)."""
    return "%s/github-early-%s" % (autopilot_dir(main), pool)


def _pause_epoch(path: str) -> int:
    """The reset recorded in the limit file <path> as epoch seconds; 0 when
    the file is missing or its text does not read."""
    return iso_epoch(read_text(path) or "") or 0


def _pause_put(path: str, epoch: int) -> bool:
    """Records <epoch> in <path> as one UTC
    timestamp line, keeping a reset already there that is later and
    replacing one that is earlier or does not read. Whether it held: False
    when the file cannot be written."""
    if os.path.isfile(path) and not _pause_epoch(path) < epoch:
        return True
    return file_write_atomic(path, epoch_iso(epoch) + "\n")


def _github_cap(epoch: int, now: float) -> int:
    """The hour cap, its one statement: <epoch>, or <now> plus
    AUTOPILOT_GITHUB_PAUSE_MAX when <epoch> is further ahead."""
    return min(epoch, int(now) + AUTOPILOT_GITHUB_PAUSE_MAX)


class LimitPause(namedtuple("LimitPause", ("path", "capped", "wording", "stderr", "prefix"))):
    """One Limit pause kind under a main checkout: its file <path>, whether
    the hour cap applies to it (<capped>) as it is recorded and as it is
    read, the <wording> of the line naming its reset while it holds, whether
    that line goes to stderr (<stderr>, else stdout), and the <prefix>
    ("GitHub", or "") of "limit file" in a failed extend's note. Made by
    usage_pause, github_pause and early_pause, never by hand. A namedtuple,
    as the noun table's Noun row is, so importing this module loads no
    typing."""

    __slots__ = ()

    def cap(self, epoch: int, now: float) -> int:
        """The reset a put of <epoch> at <now> asks to record, not what the
        file ends up holding: cut to an hour on when the pause is capped,
        else <epoch>."""
        return _github_cap(epoch, now) if self.capped else epoch

    def put(self, epoch: int, now: float) -> bool:
        """Records <epoch>, through cap, in the pause file, keeping a reset
        already there that is later and replacing one that is earlier or
        does not read. Whether it held: False when the file cannot be
        written."""
        return _pause_put(self.path, self.cap(epoch, now))

    def extend(self, epoch: int, now: float, log: str) -> None:
        """put, a failure noted in the session log <log> and on stderr, and
        no failure of the caller."""
        if self.put(epoch, now):
            return
        from orch.session_log import log_warn

        log_warn(log, "autopilot run: could not write the %slimit file %s" % (
            self.prefix + " " if self.prefix else "", self.path))

    def _text(self) -> Optional[str]:
        """The pause file's text, None where there is none; dies `could not
        read <path>` when it exists but cannot be read."""
        return read_text_or_die(self.path) if os.path.isfile(self.path) else None

    def ends(self, now: float) -> Optional[str]:
        """The reset the pause holds until at <now>, cut as held cuts it,
        None when it holds nothing - held's answer for a caller that only
        looks: the file is left as it is and nothing is said. Dies as held
        does."""
        epoch = iso_epoch(self._text() or "") or 0
        return epoch_iso(self.cap(epoch, now)) if epoch > now else None

    def held(self, now: float) -> Optional[str]:
        """Whether the pause holds pickup at <now>, bash
        autopilot_pause_until's read: while its reset is ahead, the reset as
        shown (the file's text); once it has passed, the file removed (a
        failed removal ignored) and None. A capped pause more than an hour
        ahead is first rewritten to an hour on, the cut warned; a failed
        rewrite still holds until the cut time, and the next read cuts
        again. The file is read once, through common.read_text_or_die. A
        file gone after its existence check holds nothing and nothing is
        removed; one that exists but cannot be read dies `could not read
        <path>`, kept, never read as a passed reset - unlike one whose text
        reads but does not parse, removed as passed."""
        shown = self._text()
        if shown is None:
            return None
        epoch = iso_epoch(shown) or 0
        if epoch <= now:
            rm_f(self.path)
            return None
        cut = self.cap(epoch, now)
        if cut != epoch:
            shown = epoch_iso(cut)
            file_write_atomic(self.path, shown + "\n", make_directory=False)
            warn("the GitHub pause until %s is more than an hour away, which no GitHub limit"
                 " names; it is cut to %s" % (epoch_iso(epoch), shown))
        return shown


def usage_pause(main: str) -> LimitPause:
    """The usage limit's pause under the main checkout <main>: uncapped, its
    held line on stdout."""
    return LimitPause(_usage_pause_file(main), capped=False,
                      wording="usage limit: no issue is picked up until",
                      stderr=False, prefix="")


def github_pause(main: str) -> LimitPause:
    """The GitHub API rate limit's pause under the main checkout <main>:
    capped, its held line on stderr, which the watcher keeps so its log says
    why it is idle."""
    return LimitPause(_github_pause_file(main), capped=True,
                      wording="GitHub API rate limit: the tick does nothing but write its status"
                              " file until",
                      stderr=True, prefix="GitHub")


def early_pause(main: str, pool: str) -> LimitPause:
    """The early GitHub pause of <pool> (core or graphql) under the main
    checkout <main>: capped, its held line on stderr."""
    return LimitPause(_github_early_file(main, pool), capped=True,
                      wording="GitHub %s pool is below the github-reserve:"
                      " no issue is picked up until" % pool,
                      stderr=True, prefix="")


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
    # The pause caps <reset> as it records it; this cap names the reset returned
    # and the hit file's, whether or not the main checkout reads.
    capped = _github_cap(reset, now)
    clauses = []
    main = main_checkout()
    if main:
        if not github_pause(main).put(reset, now):
            clauses.append("could not write the GitHub limit pause under " + main)
    else:
        clauses.append("could not write the GitHub limit pause: the main checkout is unreadable")
    hit = env.get("ORCH_AUTOPILOT_HIT_FILE", "")
    if autopilot_active(env) and hit and not _pause_put(hit, capped):
        clauses.append("could not write the GitHub limit hit file " + hit)
    return capped, clauses
