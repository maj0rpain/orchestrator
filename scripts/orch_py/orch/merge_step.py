"""The Merge step module, a concept module with no noun: the one step of the
merge queue on a PR that has its turn alone, under the claim on its issue
(front_step) - the sync (front_sync), the merge (front_merge) and the setting
aside (set_aside) - and what the Batch step module (orch/batch_step.py) shares
with it: the tick's QueueRun, whether a PR's issue is in a session
(pr_in_session), the merge of a PR at its tested head (merge_at_head), whether a
base has settled (sync_free) and the message on a turn that could not be judged
(turn_unjudged). What a PR's turn
comes to is judged by the Merge queue module (orch/merge_queue.py), whether its
approval still counts by the Merge approval module (orch/merge_approval.py), the
sync made by the Merge sync module (orch/merge_sync.py), the waits timed by the
Merge wait module (orch/merge_wait.py), and whether a base has settled after a
merge told by the Merge settle module (orch/merge_settle.py); the claim and the
stop are the Tick step module's (orch/tick_step.py). Which PR has its turn alone
the Queue steps module (orch/queue_steps.py) chooses. This module imports
autopilot.py, whose `tick` makes the QueueRun, for type checking only, never at
run time.
"""
from __future__ import annotations

from typing import Callable, NamedTuple, Union

from orch import liveness
from orch.base_ci import base_tip
from orch.batch_pr import BatchPr
from orch.batch_suspects import suspect_failed, suspect_synced
from orch.common import stdout_write, warn
from orch.gh import GhFailed, Merged, gh_reason
from orch.markdown import code_span
from orch.merge_approval import Approver, QueuedPr
from orch.merge_queue import Move, turn_of
from orch.merge_settle import LastMerge, base_settled, settle_start
from orch.merge_sync import SyncEnd, SyncPr, queue_sync
from orch.merge_wait import ON_PR, ON_SYNC, wait_end, wait_start, wait_started_and_over
from orch.queue_look import LookRecord, WaitedPr
from orch.queue_status import QueueStatus
from orch.queue_work import WorkState
from orch.standing import STANDING_MERGE_PHASE, OpeningStop
from orch.tick_step import (TickRun, hit_conflict_sync_request, step_claim, step_claim_release,
                            step_stop, still_due, sync_unfinished)

TYPE_CHECKING = False
if TYPE_CHECKING:
    from orch.autopilot import TickReadings


# What a PR is left in where what its turn came to is left to a later tick. A failing base
# holds any other wait, and one to be set aside is in no state of its own.
LEFT_IN = {Move.WAIT_LIMITED: WorkState.CI, Move.SYNC: WorkState.SYNCING,
           Move.MERGE: WorkState.MERGING}


class QueueRun(NamedTuple):
    """What the steps of one tick's merge queue share: the <tick_run>; the
    <approver> that found the PRs approved; the tick's <readings>, of the
    bases' CI among them; the <grace>, in seconds, a PR with no checks is waited
    for; the most PRs a merge batch holds, <batch_limit>, 1 for no batches; the
    tick's <labels_check>, run before the claim of a step on a PR alone and before a
    sync request, not before the claims for the merge of a merge batch; what is <left> to
    look at before the next tick, a record of this run's own, in which the steps fill in
    the PRs or batch PRs waited for with only their own CI or mergeability still missing,
    and the bases yet to settle after a merge; and the <status> of the queue for the status
    file, which they tell of the queue, what each open batch PR holds, each PR they merge
    and what they leave each base in (QueueStatus.work_on), and hand to the merge stop,
    which tells it of the PR set aside (stop_contained in orch/tick_step.py)."""

    tick_run: TickRun
    approver: Approver
    readings: TickReadings
    grace: float
    batch_limit: int
    labels_check: Callable[[], None]
    left: LookRecord
    status: QueueStatus


def pr_in_session(run: QueueRun, pr: QueuedPr) -> bool:
    """Whether the issue of <pr> is claimed or running, or an earlier session of
    it in this clone has not yet exited."""
    tick_run = run.tick_run
    return pr.busy or liveness.run_alive(tick_run.main, str(pr.issue), tick_run.ap.env)


def turn_unjudged(run: QueueRun, pr: Union[QueuedPr, BatchPr], failed: GhFailed) -> None:
    """Says that a read of <pr>, whose turn it is, <failed>, so that its queue
    waits."""
    run.status.work_on(pr.base).not_judged()
    warn("PR #%d: could not judge its turn: %s - the merge queue of %s waits for the next tick"
         % (pr.number, gh_reason(failed.stderr), pr.base))


def pr_left_in(run: QueueRun, pr: QueuedPr, state: WorkState) -> None:
    """Tells <run>'s status that <pr>, which has the turn alone, is left in
    <state>."""
    fix = run.readings.breakages.is_fix(pr.issue, pr.base)
    run.status.work_on(pr.base).prs_in(state, [pr], fix=fix)


class MergeEnd(NamedTuple):
    """What a call to merge a PR came to: whether GitHub <merged> it, and its
    <refusal>, why it did not, for a comment, GitHub's reason in it a code span; ""
    too for a head that moved and for a call that is <unanswered>, which may have
    merged it."""

    merged: bool
    refusal: str = ""
    unanswered: bool = False


def merge_at_head(run: QueueRun, pr: Union[QueuedPr, BatchPr]) -> MergeEnd:
    """Has GitHub merge <pr>, whose turn came to a merge, at its head alone. A
    call with no answer is left to the next tick, which finds the PR merged or
    not. Either a merge or a call with no answer drops from <run>'s readings what
    it changes, and a merge has its base left to settle (settle_start)."""
    tick_run = run.tick_run
    try:
        answer = tick_run.gh.pr_merge(pr.number, pr.head)
    except GhFailed as failed:
        run.readings.merged_into(pr.base)
        warn("PR #%d: GitHub did not answer its merge: %s - the next tick finds whether it merged"
             % (pr.number, gh_reason(failed.stderr)))
        return MergeEnd(False, unanswered=True)
    if isinstance(answer, Merged):
        run.readings.merged_into(pr.base)
        settle_start(tick_run.main, pr.base,
                     LastMerge(int(tick_run.ap.clock()), answer.commit))
        run.left.settling.add(pr.base)
        run.status.work_on(pr.base).merged_into()
        stdout_write("PR #%d: merged into %s at %s\n" % (pr.number, pr.base, pr.head))
        return MergeEnd(True)
    if answer.head_moved:
        warn("PR #%d: not merged: its head is no longer %s" % (pr.number, pr.head))
        return MergeEnd(False)
    return MergeEnd(False, "GitHub refused to merge it: " + code_span(answer.reason))


def front_merge(run: QueueRun, pr: QueuedPr, tip: str) -> str:
    """Merges <pr> at its approved head, where <run>'s approver finds it still
    queued and, read last of all, its base's tip is still <tip>, the one it was
    tested on (still_due): why to set it aside where GitHub refuses it,
    else "". A head that moved is left to the approvals' upkeep."""
    tick_run = run.tick_run
    if not still_due("PR #%d" % pr.number, "merge it", lambda: (
            run.approver.still_queued(pr) and base_tip(tick_run.ap.git, pr.base) == tip)):
        return ""
    end = merge_at_head(run, pr)
    if end.merged:
        wait_end(tick_run.main, pr.number, pr.head)
        run.status.prs_merged([pr.flow_pr()], int(tick_run.ap.clock()), None)
    return end.refusal


def front_sync(run: QueueRun, pr: QueuedPr) -> str:
    """Syncs <pr> with its base, under the claim on its issue and where it is
    still due (still_due), and has <run>'s approver move the approval record to
    the tip pushed: why to set the PR aside where the sync is refused, or where
    a run of syncs left to a later tick has lasted WAIT_MAX seconds, else "". A conflict
    files a sync request. A PR synced has its turn begun at its new head, where its
    wait starts at once, so it is finished before any batch, and stays a suspect
    where it was one. A record
    that could not be moved is warned of: the watcher then withdraws the approval
    when it next checks it."""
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
        pr_left_in(run, pr, WorkState.CONFLICT)
        return ""
    if sync.end is SyncEnd.RETRY:
        return sync_unfinished(tick_run, pr.number, pr.head, pr.base, ON_SYNC, sync.why)
    stdout_write("PR #%d: synced with %s, its head now %s\n"
                 % (pr.number, pr.base, sync.tips.pushed))
    wait_start(tick_run.main, pr.number, sync.tips.pushed, ON_PR, int(ap.clock()))
    suspect_synced(tick_run.main, pr.base, pr.number, sync.tips.pushed)
    run.left.waited[pr.base] = WaitedPr(pr.number, sync.tips.pushed)
    pr_left_in(run, pr, WorkState.CI)
    extension = run.approver.extend(pr.number, sync.tips, ap.git)
    if extension.undone:
        warn("PR #%d: %s - the approval will be withdrawn" % (pr.number, extension.undone))
    return ""


def sync_free(run: QueueRun, base: str) -> bool:
    """Whether the branch <base> has settled since the last merge into it
    (base_settled), so that a PR may be synced with it, or a batch built on it.
    <run> leaves it to look at while it has not, and no longer once it has."""
    tick_run = run.tick_run
    if base_settled(tick_run.ap.git, tick_run.main, base, int(tick_run.ap.clock())):
        run.left.settling.discard(base)
        return True
    run.left.settling.add(base)
    run.status.work_on(base).unsettled()
    return False


def set_aside(run: QueueRun, pr: QueuedPr, why: str, failure: bool) -> bool:
    """Sets <pr> aside for <why>, under the claim on its issue: the merge
    stop, a failure stop with the phase word merge, the approval left on the
    PR. Where <why> is a <failure> of its tests, it is the one at fault among
    any suspects of its base (suspect_failed). A PR <run>'s approver finds no longer
    due (still_due) is left for the next tick, its claim only released. Whether the
    claim stays held, as an unfinished stop keeps it for stale cleanup."""
    tick_run = run.tick_run
    issue = str(pr.issue)
    if not still_due("PR #%d" % pr.number, "set it aside",
                     lambda: run.approver.still_queued(pr)):
        return not step_claim_release(tick_run, issue, STANDING_MERGE_PHASE)
    if failure:
        suspect_failed(tick_run.main, pr.base, pr.number)
    detail = "PR #%d is set aside from the merge queue: %s" % (pr.number, why)
    opening = OpeningStop("failure", STANDING_MERGE_PHASE, detail)
    if not step_stop(tick_run, issue, opening, run.status):
        return True
    wait_end(tick_run.main, pr.number, pr.head)
    return False


def front_step(run: QueueRun, pr: QueuedPr) -> bool:
    """The merge queue's one step on <pr>, which has the turn of its base
    branch alone: whether the claim it took stays held. It waits, silently, while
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
    if pr_in_session(run, pr):
        pr_left_in(run, pr, WorkState.CONFLICT if pr.syncing else WorkState.SESSION)
        return False
    fix = readings.breakages.is_fix(pr.issue, pr.base)
    try:
        turn = turn_of(gh, readings.bases, pr, run.grace, fix)
    except GhFailed as failed:
        turn_unjudged(run, pr, failed)
        return False
    # Told before the step on it, which tells what it changes.
    left_in = WorkState.MERGING if turn.landed else LEFT_IN.get(turn.move)
    if left_in is not None:
        pr_left_in(run, pr, left_in)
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
    if turn.move is Move.SYNC:
        # An `if` of its own, since the call writes: it marks the base as settling or settled.
        if not sync_free(run, pr.base):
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
        return set_aside(run, pr, why, turn.failure)
    return not step_claim_release(tick_run, issue, STANDING_MERGE_PHASE)
