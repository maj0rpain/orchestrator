"""The Merge wait module, a concept module with no noun: how long the merge queue
has waited on a PR, and how long a PR's recovery sync has not got through. A
wait start is the tick's clock when a tick first had to wait on a PR whose head
is up to date with its base, or when the queue's sync pushed that head. So it
also tells that the PR's turn has begun at that head (wait_since). It is kept in
a wait file of this clone, <autopilot dir>/merge-wait/<pr>-<head SHA>, holding
epoch seconds, so each head has its own; for a batch PR in <autopilot
dir>/batch-wait, by the same names, where the rerun of a failed batch's jobs starts
its wait afresh, in the file of that name ending in -rerun, and each Actions run
whose rerun GitHub accepted has one of its own, ending in -rerun-<run>. A rerun
GitHub did not answer has the file ending in -rerun-unanswered, which limits no wait
and only tells the status file of that rerun.

A head's syncs that a later tick is to finish have a wait of their own, in the file
of that name ending in -sync, and for a recovery sync in
<autopilot dir>/recovery-wait/<pr>-<head SHA>, a folder of its own, since the merge queue
ends every wait in its folder on a PR it does not hold. It counts only while syncs
are tried and keep failing, so its file holds two epochs: when the present run of
failed syncs began and its latest failed sync. A sync that fails longer after that
one than the wait may last begins a new run.

A step of the tick starts a wait and asks whether it is over in one call
(wait_started_and_over): the merge queue's (orch/merge_step.py) on a PR and the
batch step's (orch/batch_step.py) on a batch PR. For a sync that did not finish, the
Tick step module (orch/tick_step.py) records the failure and asks whether the run of
them is over in one call too (sync_failed_and_over). The Merge
step module ends the waits on a PR of the queue it merged or set aside (wait_end),
and the autopilot noun's `tick` every wait on a PR that has left the queue or is
passed over, or is no longer due for the recovery sync (waits_end_but). The waits on
a batch PR, of whatever kind, end in one place alone: that same sweep, which the Queue
steps module (orch/queue_steps.py) makes over those of each batch PR no longer open.
A file that is lost, does not read as its epochs or is dated in the future only
starts the wait again, except the rerun files. Without a batch's rerun clock
(-rerun), its first clock counts on, or starts the next time a tick has to wait on
the batch where it has none yet. Without an accepted run's file (-rerun-<run>), the
rerun may be asked for again, and the batch given up where GitHub refuses that.
Without the unanswered rerun's file (-rerun-unanswered), no wait changes. The status
file tells the batch as waiting for CI, not for a rerun, once neither the rerun clock
nor the unanswered rerun's file is there.
"""
from __future__ import annotations

import os
import re
from typing import Container, NamedTuple, Optional, Tuple

from orch.autopilot_session import autopilot_dir
from orch.common import (epoch_kept, file_write_atomic, is_positive_int, read_text, rm_f_or_raise,
                         warn)

# The folders of the wait files: the merge queue's on the PRs it holds, those on
# its batch PRs, and the recovery syncs'.
QUEUE_WAITS = "merge-wait"
BATCH_WAITS = "batch-wait"
RECOVERY_WAITS = "recovery-wait"


class WaitOn(NamedTuple):
    """What a wait is on: the <folder> its file is in, how the file's name ends,
    <suffix>, and what becomes of a PR while the file cannot be written,
    <unwritten>, as the warning of it words that."""

    folder: str
    suffix: str
    unwritten: str = "waits with no limit until it can be"


# The merge queue's waits, on an up-to-date PR, on its syncs, on a batch PR, on one
# since its failed jobs were rerun and since GitHub did not answer a request for that,
# and the wait on a PR's recovery syncs. The files of the two waits on failed syncs,
# ON_SYNC and ON_RECOVERY, hold two epochs and not a start, so only
# sync_failed_and_over reads and writes them.
ON_PR = WaitOn(QUEUE_WAITS, "")
ON_SYNC = WaitOn(QUEUE_WAITS, "-sync")
ON_BATCH = WaitOn(BATCH_WAITS, "")
ON_RERUN = WaitOn(BATCH_WAITS, "-rerun",
                  "gets no new wait limit for its rerun, and may be told in the status file as"
                  " waiting for CI")
ON_RERUN_UNANSWERED = WaitOn(BATCH_WAITS, "-rerun-unanswered",
                             "may be told in the status file as waiting for CI, not for a rerun")
ON_RECOVERY = WaitOn(RECOVERY_WAITS, "")


def on_rerun_of(run: int) -> WaitOn:
    """The wait on a batch PR since GitHub accepted the rerun of the failed jobs of its
    Actions run <run>."""
    return WaitOn(BATCH_WAITS, "%s-%d" % (ON_RERUN.suffix, run),
                  "may be given up before the rerun of Actions run %d is over" % run)


# A wait file's name; anything else in a folder is left alone.
WAIT_NAME = re.compile(r"(?P<pr>[0-9]+)-(?P<head>[0-9a-f]+)(?:%s|%s|%s(?:-[0-9]+)?)?"
                       % (ON_SYNC.suffix, ON_RERUN_UNANSWERED.suffix, ON_RERUN.suffix))


def waits_dir(main: str, folder: str) -> str:
    """Where the wait files of <folder> live under the main checkout <main>."""
    return "%s/%s" % (autopilot_dir(main), folder)


def wait_path(main: str, pr: int, head: str, on: WaitOn) -> str:
    """The file of the wait <on> of PR #<pr> at the head SHA <head>."""
    return "%s/%d-%s%s" % (waits_dir(main, on.folder), pr, head, on.suffix)


def wait_since(main: str, pr: int, head: str, on: WaitOn, at: int) -> Optional[int]:
    """When the wait <on> of PR #<pr> at <head> began, by its file as read at the
    epoch <at>; None where it has no start. Not for a wait on failed syncs, whose
    file sync_failed_and_over alone reads."""
    return epoch_kept(wait_path(main, pr, head, on), at)


def wait_start(main: str, pr: int, head: str, on: WaitOn, at: int) -> bool:
    """Starts the wait <on> of PR #<pr> at <head> at the epoch <at>. False, warned
    of, where its file cannot be written. Not for a wait on failed syncs, whose
    file sync_failed_and_over alone writes."""
    return _wait_file_write(main, pr, head, on, "%d\n" % at)


def _wait_file_write(main: str, pr: int, head: str, on: WaitOn, text: str) -> bool:
    """Writes <text> to the file of the wait <on> of PR #<pr> at <head>. False,
    warned of, where it cannot be written: the file then keeps what it held."""
    path = wait_path(main, pr, head, on)
    if file_write_atomic(path, text):
        return True
    warn("could not write the wait file %s: PR #%d %s" % (path, pr, on.unwritten))
    return False


def wait_started_and_over(main: str, pr: int, head: str, on: WaitOn, limit: float,
                          at: int) -> bool:
    """Whether the wait <on> of PR #<pr> at <head> has lasted <limit> seconds at
    the epoch <at>, starting it then where it has no start. A start that cannot be
    written is warned of, and the wait is not over. Not for a wait on failed syncs,
    which sync_failed_and_over judges."""
    since = wait_since(main, pr, head, on, at)
    if since is not None:
        return at - since >= limit
    return wait_start(main, pr, head, on, at) and limit <= 0


class FailedSyncs(NamedTuple):
    """A run of failed syncs, no two in a row further apart than the limit on it:
    the epochs at which it <began> and of its <latest> failed sync."""

    began: int
    latest: int


def _failed_syncs_kept(path: str, at: int) -> Optional[FailedSyncs]:
    """The run of failed syncs the wait file at <path> holds, as read at the epoch
    <at>; None where the file cannot be read or does not hold two epochs, in order
    and neither still to come."""
    epochs = (read_text(path) or "").split()
    if len(epochs) != 2 or not all(is_positive_int(epoch) for epoch in epochs):
        return None
    kept = FailedSyncs(int(epochs[0]), int(epochs[1]))
    return kept if kept.began <= kept.latest <= at else None


def sync_failed_and_over(main: str, pr: int, head: str, on: WaitOn, limit: float,
                         at: int) -> bool:
    """Records that a sync of PR #<pr> at <head> failed at the epoch <at>, in the wait
    <on>, and answers whether the run of failed syncs it belongs to has lasted <limit>
    seconds. It begins a new run where none is kept, or where the latest failure kept
    is more than <limit> seconds ago. A failure that cannot be recorded is warned of
    and judged all the same, by the run on file."""
    kept = _failed_syncs_kept(wait_path(main, pr, head, on), at)
    began = at if kept is None or at - kept.latest > limit else kept.began
    _wait_file_write(main, pr, head, on, "%d %d\n" % (began, at))
    return at - began >= limit


def wait_end(main: str, pr: int, head: str) -> None:
    """Ends the merge queue's waits on its PR #<pr> at <head>, on the PR and on its
    syncs, where there are any. The waits on a batch PR end with the sweep
    (waits_end_but) once that PR is no longer open."""
    for on in (ON_PR, ON_SYNC):
        _wait_file_remove(wait_path(main, pr, head, on))


def _wait_file_remove(path: str) -> None:
    """Removes the wait file at <path>, warning where it cannot."""
    try:
        rm_f_or_raise(path)
    except OSError as failed:
        warn("could not remove the wait file %s: %s - the next tick tries again"
             % (path, failed.strerror))


def waits_end_but(main: str, folder: str, kept: Container[int],
                  waiting: Container[Tuple[int, str]]) -> None:
    """Ends every wait in <folder>, one of the folders above, but those on
    the PRs <kept>, all of whose waits stay, at any head, and those on the (PR,
    head SHA) pairs <waiting>. A caller keeps the PRs whose state it does not know,
    or the batch PRs it has just listed as open."""
    directory = waits_dir(main, folder)
    try:
        names = sorted(os.listdir(directory))
    except FileNotFoundError:
        return
    except OSError as failed:
        warn("could not list the wait files in %s: %s - the next tick tries again"
             % (directory, failed.strerror))
        return
    for name in names:
        wait = WAIT_NAME.fullmatch(name)
        if wait is None:
            continue
        pr, head = int(wait.group("pr")), wait.group("head")
        if pr not in kept and (pr, head) not in waiting:
            _wait_file_remove("%s/%s" % (directory, name))
