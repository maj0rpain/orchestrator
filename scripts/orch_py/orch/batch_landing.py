"""The Batch landing module, a concept module with no noun: what the watcher
still owes the PRs of a merge batch once its batch PR is merged: a comment on
each that links the batch PR, and a look, LOOK_AFTER seconds after the merge, at
whether GitHub shows it as merged too. One still open then although its head is in
its base is closed with a comment that says so. Until then such a PR is left as it
is: the upkeep of the approvals, the merge queue and sync detection each pass it by.

What is owed is kept in a landing record of this clone, <autopilot
dir>/batch-landing/<batch PR's number>, a JSON object. The Batch step module
(orch/batch_step.py) writes it just before the merge (landing_start), pays what
it can once GitHub has answered that it merged (landing_pay), and drops the
record where GitHub did not merge it (landing_drop). autopilot.py's `tick` does the rest
from the records kept (landings_tend). Each comment is a marked comment naming
the batch PR, looked for before it is posted, so none is posted twice. A lost
record costs what is still owed, and the PRs of a merge that got no answer in the status
file's list of merges.

The record also names the issue and title of each PR and the time of the merge, from
which landing_pay tells the tick's QueueStatus (orch/queue_status.py) of the PRs merged,
also those of a merge that got no answer. A record of an older version names none of them,
tells it nothing and is paid like any other.
"""
from __future__ import annotations

import json
import os
from typing import Callable, List, NamedTuple, Optional, Sequence

from orch import comments
from orch.autopilot_session import autopilot_dir
from orch.base_ci import base_holds
from orch.batch_pr import BatchPr
from orch.common import (file_write_atomic, plain_number, read_text, rm_f_or_raise, stdout_write,
                         warn)
from orch.gh import GhFailed, gh_reason
from orch.markdown import code_span
from orch.marked_comment import marked_comment_write
from orch.merge_approval import QueuedPr
from orch.queue_status import MergedPr, QueueStatus
from orch.tick_step import TickRun, github_paused

# The kinds of the marked comments on a PR of a merged batch: that it was merged,
# and that the watcher closed it.
MERGED_KIND = "batch-merged"
CLOSED_KIND = "batch-closed"
# How long after the merge a PR that GitHub still shows open is closed, in
# seconds; and that time as its comment words it.
LOOK_AFTER = 600
LOOK_AFTER_WORDS = "ten minutes"


class Landing(NamedTuple):
    """What the watcher owes the PRs of one merge batch: the number of the
    <batch> PR, its <base> branch, the <commit> merged, the epoch it was merged
    <at>, the PRs still <untold> that it merged them, those <unlooked> at
    since, and all its <prs>, none where a record of an older version names none."""

    batch: int
    base: str
    commit: str
    at: int
    untold: List[int]
    unlooked: List[int]
    prs: List[MergedPr]

    def due(self, now: int) -> bool:
        """Whether anything owed can be paid at the epoch <now>."""
        return bool(self.untold) or self.look_due(now)

    def look_due(self, now: int) -> bool:
        """Whether PRs are to be looked at, at the epoch <now>."""
        return bool(self.unlooked) and now - self.at >= LOOK_AFTER


def landings_dir(main: str) -> str:
    """Where the landing records live under the main checkout <main>."""
    return autopilot_dir(main) + "/batch-landing"


def landing_path(main: str, batch: int) -> str:
    """The landing record of the batch PR #<batch> under <main>."""
    return "%s/%d" % (landings_dir(main), batch)


def landing_start(main: str, batch: BatchPr, prs: Sequence[QueuedPr], at: int) -> Landing:
    """The Landing of the <batch>, which holds <prs> and is about to be merged at
    the epoch <at>, its record written under <main>."""
    numbers = [pr.number for pr in prs]
    landing = Landing(batch.number, batch.base, batch.head, at, untold=numbers, unlooked=numbers,
                      prs=[MergedPr(pr.issue, pr.number, pr.title) for pr in prs])
    _landing_keep(main, landing)
    return landing


def _landing_keep(main: str, landing: Landing) -> None:
    """Writes the record of <landing> under <main>, or drops it once nothing is
    owed. One that cannot be written is warned of."""
    if not (landing.untold or landing.unlooked):
        landing_drop(main, landing.batch)
        return
    path = landing_path(main, landing.batch)
    if not file_write_atomic(path, json.dumps(landing._asdict()) + "\n"):
        warn("could not write the landing record %s: a PR of the batch PR #%d may get no comment"
             " or stay open" % (path, landing.batch))


def landing_drop(main: str, batch: int) -> None:
    """Drops the landing record of the batch PR #<batch> under <main>, where
    there is one."""
    path = landing_path(main, batch)
    try:
        rm_f_or_raise(path)
    except OSError as failed:
        warn("could not remove the landing record %s: %s - the next tick tries again"
             % (path, failed.strerror))


def _landing_read(main: str, batch: int) -> Optional[Landing]:
    """The Landing the record of the batch PR #<batch> under <main> holds, None
    where it does not read as one."""
    try:
        kept = json.loads(read_text(landing_path(main, batch)) or "")
        prs = [MergedPr(issue, number, title) for issue, number, title in kept.get("prs", [])]
        landing = Landing(batch, kept["base"], kept["commit"], kept["at"], list(kept["untold"]),
                          list(kept["unlooked"]), prs)
    except (ValueError, RecursionError, KeyError, TypeError, AttributeError):
        return None
    texts = [landing.base, landing.commit, *(pr.title for pr in prs)]
    if not all(isinstance(text, str) for text in texts):
        return None
    numbers = [landing.at, *landing.untold, *landing.unlooked,
               *(number for pr in prs for number in (pr.issue, pr.number))]
    return landing if all(type(number) is int for number in numbers) else None


def _landings_kept(main: str) -> List[Landing]:
    """The Landings whose records are kept under <main>, the oldest batch PR's
    first. A record that does not read as one is warned of and dropped."""
    try:
        names = os.listdir(landings_dir(main))
    except FileNotFoundError:
        return []
    except OSError as failed:
        warn("could not list the landing records in %s: %s - the next tick tries again"
             % (landings_dir(main), failed.strerror))
        return []
    landings = []
    # Any other name is a record being written, which a dead tick left.
    for batch in sorted(int(name) for name in names if plain_number(name)):
        landing = _landing_read(main, batch)
        if landing is None:
            warn("could not read the landing record %s: what was owed to the PRs of the batch PR"
                 " #%d is given up" % (landing_path(main, batch), batch))
            landing_drop(main, batch)
        else:
            landings.append(landing)
    return landings


def landings_tend(tick_run: TickRun, status: QueueStatus) -> None:
    """Pays what the landing records say is owed and due, for each batch PR that
    GitHub shows as merged, and tells <status> of its PRs (landing_pay). The record
    of one that was not merged is dropped, but not while GitHub still shows it open
    with its commit in its base. A failed read is warned of and leaves the record for
    the next tick, and a GitHub pause ends the step."""
    now = int(tick_run.ap.clock())
    for landing in _landings_kept(tick_run.main):
        if github_paused(tick_run):
            return
        if not landing.due(now):
            continue
        try:
            state, _ = tick_run.gh.pr_state_draft(landing.batch)
            if state == "MERGED":
                landing_pay(tick_run, landing, status)
            elif state != "OPEN" or not base_holds(tick_run.ap.git, landing.base, landing.commit):
                landing_drop(tick_run.main, landing.batch)
        except GhFailed as failed:
            warn("PR #%d: could not tell whether this merge batch was merged: %s - the next tick"
                 " tries again" % (landing.batch, gh_reason(failed.stderr)))


def landing_pay(tick_run: TickRun, landing: Landing, status: QueueStatus) -> None:
    """Pays what <landing> owes and is due, its batch PR merged, and keeps what is
    left for a later tick. First it tells <status> of the PRs merged."""
    status.prs_merged(landing.prs, landing.at, landing.batch)
    untold = _undone(tick_run, landing.untold, "say that its batch was merged",
                     lambda pr: _tell(tick_run.gh, landing, pr))
    unlooked = landing.unlooked
    if landing.look_due(int(tick_run.ap.clock())):
        unlooked = _undone(tick_run, unlooked, "close it, or tell whether it is still open",
                           lambda pr: _close_if_open(tick_run, landing, pr))
    _landing_keep(tick_run.main, landing._replace(untold=untold, unlooked=unlooked))


def _undone(tick_run: TickRun, prs: Sequence[int], what: str,
            step: Callable[[int], None]) -> List[int]:
    """Takes <step>, which is to do <what>, on each of <prs>: those it is still to
    be taken on, as it failed, which is warned of, or a GitHub pause held."""
    undone = []
    for pr in prs:
        if github_paused(tick_run):
            undone.append(pr)
            continue
        try:
            step(pr)
        except GhFailed as failed:
            warn("PR #%d: could not %s: %s - the next tick tries again"
                 % (pr, what, gh_reason(failed.stderr)))
            undone.append(pr)
    return undone


def _tell(gh, landing: Landing, pr: int) -> None:
    """Says on PR #<pr> that the batch PR of <landing> merged it. Raises GhFailed
    where that failed."""
    _comment_once(gh, pr, MERGED_KIND, landing.batch,
                  "This PR was merged into %s in a merge batch: the watcher combined it with"
                  " other approved PRs, tested them together in the batch PR #%d and merged that"
                  " one.\n" % (code_span(landing.base), landing.batch))


def _close_if_open(tick_run: TickRun, landing: Landing, pr: int) -> None:
    """Closes PR #<pr>, one of <landing>'s, with a comment, where GitHub still shows
    it open although its head is in its base. One that gained commits since the
    merge is a PR like any other. The comment goes first, so that a close that
    failed is made again with no second one. Raises GhFailed where a step
    failed."""
    gh = tick_run.gh
    seen = gh.pr_for_approval(pr)
    if seen.state != "OPEN" or not base_holds(tick_run.ap.git, seen.base, seen.head_oid):
        return
    _comment_once(gh, pr, CLOSED_KIND, landing.batch,
                  "The watcher closes this PR. The batch PR #%d merged it into %s at least %s ago,"
                  " and its head %s is in %s, but GitHub still shows it as open.\n\n"
                  "It shows as closed and not as merged now, so its flow does not count as"
                  " finished, and its side checkout is yours to remove.\n"
                  % (landing.batch, code_span(landing.base), LOOK_AFTER_WORDS, seen.head_oid,
                     code_span(seen.base)))
    gh.pr_close(pr)
    stdout_write("PR #%d: closed: PR #%d merged it into %s, and GitHub still showed it as open\n"
                 % (pr, landing.batch, landing.base))


def _comment_once(gh, pr: int, kind: str, batch: int, text: str) -> None:
    """Posts <text> on PR #<pr> as its marked comment of <kind> over the batch PR
    #<batch>, unless it has that already. Raises GhFailed where that failed."""
    if not comments.marked_posted(gh, pr, kind, str(batch)):
        gh.pr_comment(pr, marked_comment_write(kind, str(batch)) + text)
