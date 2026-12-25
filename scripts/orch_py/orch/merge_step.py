"""The Merge step module, a concept module with no noun: the merge queue's steps
as a tick of the watcher takes them, at most one per base branch (queue_steps),
each under the claim on its PR's issue (front_step) - the sync (front_sync), the
merge (front_merge) and the setting aside (set_aside). What a PR's turn comes to
is judged by the Merge queue module (orch/merge_queue.py), whether its approval
still counts by the Merge approval module (orch/merge_approval.py), the sync made
by the Merge sync module (orch/merge_sync.py), the waits timed by the Merge
wait module (orch/merge_wait.py), and whether a base has settled after a merge
told by the Merge settle module (orch/merge_settle.py); the claim and the stop
are the Tick step module's (orch/tick_step.py). autopilot.py's `tick` makes the
one QueueRun its steps share and calls queue_steps, on the PRs its upkeep of the
merge approvals found approved, and hands what the steps left to look at before
the next tick to the Queue look module (orch/queue_look.py). This module imports
autopilot.py, which imports it, for type checking only, never at run time.
"""
from __future__ import annotations

from typing import Callable, List, NamedTuple, Set

from orch import liveness
from orch.base_ci import base_tip
from orch.common import stdout_write, warn
from orch.gh import GhFailed, Merged, gh_reason
from orch.merge_approval import Approver, QueuedPr
from orch.merge_queue import Move, queue_fronts, turn_of
from orch.merge_settle import LastMerge, base_settled, settle_start
from orch.merge_sync import SyncEnd, SyncPr, queue_sync
from orch.merge_wait import ON_PR, ON_SYNC, wait_end, wait_started_and_over
from orch.queue_look import LookRecord, WaitedPr
from orch.standing import STANDING_MERGE_PHASE, OpeningStop
from orch.tick_step import (TickRun, github_paused, hit_conflict_sync_request, step_claim,
                            step_claim_release, step_stop, still_due, sync_unfinished)

TYPE_CHECKING = False
if TYPE_CHECKING:
    from orch.autopilot import TickReadings


class QueueRun(NamedTuple):
    """What the steps of one tick's merge queue share: the <tick_run>; the
    <approver> that found the PRs approved; the tick's <readings>, of the
    bases' CI among them; the <grace>, in seconds, a PR with no checks is waited
    for; the tick's <labels_check>, run just before a step's claim; and what is
    <left> to look at before the next tick, in which the steps fill in the PRs
    waited for with only their own CI or mergeability still missing, and the
    bases yet to settle after a merge."""

    tick_run: TickRun
    approver: Approver
    readings: TickReadings
    grace: float
    labels_check: Callable[[], None]
    left: LookRecord


def front_merge(run: QueueRun, pr: QueuedPr, tip: str) -> str:
    """Merges <pr> at its approved head, where <run>'s approver finds it still
    queued and, read last of all, its base's tip is still <tip>, the one it was
    tested on (still_due): why to set it aside where GitHub refuses it,
    else "". A head that moved is left to the approvals' upkeep, and a call
    with no answer to the next tick, which finds the PR merged or not. Either
    a merge or a call with no answer drops from <run>'s readings what it
    changes, and a merge has its base left to settle (settle_start)."""
    tick_run = run.tick_run
    if not still_due("PR #%d" % pr.number, "merge it", lambda: (
            run.approver.still_queued(pr) and base_tip(tick_run.ap.git, pr.base) == tip)):
        return ""
    try:
        answer = tick_run.gh.pr_merge(pr.number, pr.head)
    except GhFailed as failed:
        run.readings.merged_into(pr.base)
        warn("PR #%d: GitHub did not answer its merge: %s - the next tick finds whether it merged"
             % (pr.number, gh_reason(failed.stderr)))
        return ""
    if isinstance(answer, Merged):
        run.readings.merged_into(pr.base)
        settle_start(tick_run.main, pr.base,
                     LastMerge(int(tick_run.ap.clock()), answer.commit))
        run.left.settling.add(pr.base)
        stdout_write("PR #%d: merged into %s at %s\n" % (pr.number, pr.base, pr.head))
        wait_end(tick_run.main, pr.number, pr.head)
        return ""
    if answer.head_moved:
        warn("PR #%d: not merged: its head is no longer %s" % (pr.number, pr.head))
        return ""
    return "GitHub refused to merge it: " + answer.reason


def front_sync(run: QueueRun, pr: QueuedPr) -> str:
    """Syncs <pr> with its base, under the claim on its issue and where it is
    still due (still_due), and has <run>'s approver move the approval record to
    the tip pushed: why to set the PR aside where the sync is refused, or where
    for WAIT_MAX seconds each one was left to a later tick, else "". A conflict
    files a sync request. A PR synced is waited for at its new head. A record
    that could not be moved is warned of: the approval is then withdrawn, by the
    next tick."""
    if not still_due("PR #%d" % pr.number, "sync it with " + pr.base,
                     lambda: run.approver.still_queued(pr)):
        return ""
    tick_run = run.tick_run
    ap = tick_run.ap
    issue = str(pr.issue)
    sync = queue_sync(tick_run.gh, ap.git, ap.pin, ap.env, SyncPr(issue, pr.branch, pr.base))
    if sync.end is SyncEnd.REFUSED:
        return sync.why
    if sync.end is SyncEnd.CONFLICT:
        hit_conflict_sync_request(tick_run.gh, issue, pr.number, pr.base)
        return ""
    if sync.end is SyncEnd.RETRY:
        return sync_unfinished(tick_run, pr.number, pr.head, pr.base, ON_SYNC, sync.why)
    stdout_write("PR #%d: synced with %s, its head now %s\n"
                 % (pr.number, pr.base, sync.tips.pushed))
    run.left.waited[pr.base] = WaitedPr(pr.number, sync.tips.pushed)
    extension = run.approver.extend(pr.number, sync.tips, ap.git)
    if extension.undone:
        warn("PR #%d: %s - the approval will be withdrawn" % (pr.number, extension.undone))
    return ""


def sync_free(run: QueueRun, base: str) -> bool:
    """Whether the branch <base> has settled since the last merge into it
    (base_settled), so that a PR may be synced with it. <run> leaves it to look
    at while it has not, and no longer once it has."""
    tick_run = run.tick_run
    if base_settled(tick_run.ap.git, tick_run.main, base, int(tick_run.ap.clock())):
        run.left.settling.discard(base)
        return True
    run.left.settling.add(base)
    return False


def set_aside(run: QueueRun, pr: QueuedPr, why: str) -> bool:
    """Sets <pr> aside for <why>, under the claim on its issue: the merge
    stop, a failure stop with the phase word merge, the approval left on the
    PR. A PR <run>'s approver finds no longer due (still_due) is left for the
    next tick, its claim only released. Whether the claim stays held, as an
    unfinished stop keeps it for stale cleanup."""
    tick_run = run.tick_run
    issue = str(pr.issue)
    if not still_due("PR #%d" % pr.number, "set it aside",
                     lambda: run.approver.still_queued(pr)):
        return not step_claim_release(tick_run, issue, STANDING_MERGE_PHASE)
    detail = "PR #%d is set aside from the merge queue: %s" % (pr.number, why)
    if not step_stop(tick_run, issue, OpeningStop("failure", STANDING_MERGE_PHASE, detail)):
        return True
    wait_end(tick_run.main, pr.number, pr.head)
    return False


def front_step(run: QueueRun, pr: QueuedPr) -> bool:
    """The merge queue's one step on its front <pr> for that PR's base
    branch: whether the claim it took stays held. It waits, silently, while
    the PR is busy or an earlier session of its issue in this clone has not
    yet exited, and a failed read waits with one line. A limited wait that is
    over sets the PR aside, <run>'s grace the limit of one with no checks; the
    base's CI is read through <run>'s readings, and a failing one does not hold
    its fix. A PR that lacks its base's tip is synced, its approval record moved
    with it, but waits while that base has yet to settle after a merge
    (sync_free). Only a step that writes takes the claim, after the tick's
    label check, so a check that dies leaves none held; a claim another watcher
    holds ends the step silently, and one that cannot be created warns. Under the
    claim the turn is judged again, and one that comes out otherwise is left to
    the next tick."""
    tick_run, readings = run.tick_run, run.readings
    ap, main, gh = tick_run.ap, tick_run.main, tick_run.gh
    issue = str(pr.issue)
    if pr.busy or liveness.run_alive(main, issue, ap.env):
        return False
    fix = readings.breakages.is_fix(pr.issue, pr.base)
    try:
        turn = turn_of(gh, readings.bases, pr, run.grace, fix)
    except GhFailed as failed:
        warn("PR #%d: could not judge its turn: %s - the merge queue of %s waits for the next tick"
             % (pr.number, gh_reason(failed.stderr), pr.base))
        return False
    if turn.move is Move.WAIT:
        warn(turn.why)
        return False
    if turn.move is Move.WAIT_LIMITED:
        # An `if` of its own, since the call writes: it starts the wait.
        if not wait_started_and_over(main, pr.number, pr.head, ON_PR, turn.limit,
                                     int(ap.clock())):
            if turn.own:
                run.left.waited[pr.base] = WaitedPr(pr.number, pr.head)
            return False
    if turn.move is Move.SYNC and not sync_free(run, pr.base):
        return False
    run.labels_check()
    if not step_claim(tick_run, issue, STANDING_MERGE_PHASE, "merge PR #%d" % pr.number):
        return False
    if not still_due("PR #%d" % pr.number, "judge its turn again",
                     lambda: turn_of(gh, readings.bases, pr, run.grace, fix) == turn):
        return not step_claim_release(tick_run, issue, STANDING_MERGE_PHASE)
    if turn.move is Move.SYNC:
        why = front_sync(run, pr)
    elif turn.move is Move.MERGE:
        why = front_merge(run, pr, turn.tip)
    else:
        why = turn.why
    if why:
        return set_aside(run, pr, why)
    return not step_claim_release(tick_run, issue, STANDING_MERGE_PHASE)


def fix_goes_first(readings: TickReadings, pr: QueuedPr) -> bool:
    """Whether <pr> goes before every other PR into its base: it is the
    fix of that base's breakage, and by <readings> the base is failing now."""
    if not readings.breakages.is_fix(pr.issue, pr.base):
        return False
    try:
        return bool(readings.bases.newest(pr.base).failed)
    except GhFailed:
        # Only a full tick's watch over the bases has warned of it. The turn
        # reads the base afresh, and warns where that fails too.
        return False


def queue_steps(run: QueueRun, queued: List[QueuedPr]) -> Set[str]:
    """The tick's steps of the merge queue, at most one per base branch, on
    the PRs <queued> that <run>'s approver found approved, a failing base's fix
    first (fix_goes_first): the issues whose claim a step left held. The PRs
    <run> leaves waited for are then those these steps found. A GitHub pause
    holding after a step ends them."""
    held: Set[str] = set()
    run.left.waited.clear()
    fronts = queue_fronts(run.tick_run.ap.git, run.readings.bases, queued,
                          lambda pr: fix_goes_first(run.readings, pr))
    for pr in fronts:
        if front_step(run, pr):
            held.add(str(pr.issue))
        if github_paused(run.tick_run):
            break
    return held
