"""The Queue steps module, a concept module with no noun: the merge queue's steps
as a tick of the watcher takes them, at most one per base branch (queue_steps),
and whose turn it is there. autopilot.py's queue_part makes the one QueueRun the
steps share, on the PRs its upkeep of the merge approvals found approved, and
returns what they left in it to look at before the next tick, which its callers
hand to the Queue look module (orch/queue_look.py).

Whose turn it is on a base, and in which order, one function states and takes
(_turn_taken), from what another found to stand there (_base_found). Around that order
stand these rules. Between equals the oldest issue's goes first, and a batch takes the
PRs in that order. A batch branch with no open batch PR holds the base until it is
deleted, and while the batch PR of another clone is open nothing is done there. A PR
that conflicts with the base's newest commit gets a sync request before any turn, but
for those two waits, so a session resolves the conflict beside the queue, and keeps no
turn meanwhile. With the setting merge-batch at 1 a batch PR of this clone still open is
given up, and PRs go one at a time in the order of the queue (queue_order, in
orch/merge_queue.py), one whose sync is going on included, and a conflict is met only in
the PR's own turn. So it is too for a while on a base where the repo refused a batch
(orch/batch_refusal.py), but that a batch PR still open there keeps its turn. Any
suspects of such a base are forgotten.

The steps on one PR are the Merge step module's (orch/merge_step.py), those on a batch
the Batch step module's (orch/batch_step.py).
"""
from __future__ import annotations

from typing import Dict, List, NamedTuple, Optional, Sequence, Set

from orch.base_ci import base_tip_held, pr_head_fetched
from orch.batch_pr import BatchedPr
from orch.batch_refusal import refusal_holds
from orch.batch_step import (OpenBatch, all_ready, base_failing, batch_branches,
                             batch_build_ends_step, batch_read, batch_turn,
                             batch_upkeep_ends_step, leftover_cleared, suspects_left)
from orch.batch_suspects import suspects_forget, suspects_read
from orch.common import warn
from orch.gh import GhFailed, OpenPr, gh_reason
from orch.git import RefCommit
from orch.merge_approval import Approvals, QueuedPr
from orch.merge_batch import conflicts
from orch.merge_queue import Place, Placed, known_tip, queue_order
from orch.merge_step import QueueRun, front_step
from orch.merge_wait import BATCH_WAITS, ON_PR, wait_since, waits_end_but
from orch.standing import host_id
from orch.tick_step import TickReadings, conflict_sync_request, github_paused, still_due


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


def queue_steps(run: QueueRun, approvals: Approvals) -> None:
    """The tick's steps of the merge queue, at most one per base branch, on
    the PRs that <run>'s approver found approved, by <approvals>, a failing base's fix
    first (fix_goes_first). They fill in <run>'s record of what is left to look at. A base
    with a batch branch, suspects or a landed PR has a step also where none of its PRs is
    queued. A GitHub pause holding after a step ends them. Where the batch branches, or the
    open PRs where there is such a branch, cannot be listed, no step is taken. Else the
    status file is told of the queue before the first one, after each what it left its base
    in, and after the last which PRs conflict with their base (_conflicts_told), so why each
    one waits."""
    tick_run, readings, queue_status = run.tick.run, run.tick.readings, run.tick.status.queue
    queues = queue_order(tick_run.ap.git, readings.bases, approvals.queued,
                         lambda pr: fix_goes_first(readings, pr))
    try:
        branches = batch_branches(tick_run.ap.git)
        # GitHub closes a PR whose branch is gone, so without a batch branch none is open.
        batches = {pr.base: pr for pr in readings.prs.of_batches()} if branches else {}
    except GhFailed as failed:
        warn("could not list the merge batches: %s - the merge queue waits for the next tick"
             % gh_reason(failed.stderr))
        return
    main = tick_run.main
    bases = list(dict.fromkeys([*queues, *branches, *suspects_read(main),
                                *(pr.base for pr in approvals.landed)]))
    queue_status.queue_read(approvals.read_at,
                            [placed.pr for queue in queues.values() for placed in queue],
                            approvals.unchecked,
                            {base: pr.number for base, pr in batches.items()}, bases)
    for pr in approvals.landed:
        queue_status.pr_landed(pr)
    waits_end_but(main, BATCH_WAITS, {pr.number for pr in batches.values()}, ())
    for base in bases:
        _base_step(run, base, queues.get(base, []), batches.get(base), branches.get(base))
        queue_status.base_left(base, readings.bases.known_failed(base),
                               _suspect_numbers(main).get(base, set()))
        if github_paused(tick_run):
            break
    for base, queue in queues.items():
        _conflicts_told(run, base, queue)
    queue_status.queue_left(_suspect_numbers(main))


def _suspect_numbers(main: str) -> Dict[str, Set[int]]:
    """The numbers of the suspects of each base branch that has some, by the record
    under <main>."""
    return {base: {suspect.number for suspect in suspects}
            for base, suspects in suspects_read(main).items()}


def _turn_begun(run: QueueRun, placed: Placed) -> bool:
    """Whether the PR <placed> is up to date with its base and its turn alone has
    begun: the queue has synced it to its head or waited on it there, which the
    wait file of that head tells."""
    tick_run = run.tick.run
    return placed.place is Place.UP_TO_DATE and wait_since(
        tick_run.main, placed.pr.number, placed.pr.head, ON_PR,
        int(tick_run.ap.clock())) is not None


def _conflicts_with_base(run: QueueRun, tip: str, pr: QueuedPr) -> bool:
    """Whether the head of <pr> conflicts with <tip>, its base's newest commit, which
    the status file is told. One that git cannot tell of is warned of and counts as
    none."""
    git = run.tick.run.ap.git
    try:
        pr_head_fetched(git, pr.number, pr.head)
        found = conflicts(git, tip, pr)
    except GhFailed as failed:
        warn("PR #%d: could not tell whether it conflicts with %s: %s - the next tick tries again"
             % (pr.number, pr.base, gh_reason(failed.stderr)))
        return False
    run.tick.status.queue.conflict_judged(pr.number, found)
    return found


def _conflicts_told(run: QueueRun, base: str, queue: Sequence[Placed]) -> None:
    """Tells the status file whether each PR of <queue>, the queue of <base>, conflicts
    with <base> where the step there did not judge that: the PR is busy, PRs go one at a
    time, or the step ended before. It goes by the commits the clone holds, since nothing
    is fetched for the status file alone, and a PR they do not tell of counts as none,
    with no warning, as no step rests on it."""
    git, queue_status = run.tick.run.ap.git, run.tick.status.queue
    tip = base_tip_held(git, base)
    if tip is None:
        return
    for pr in (placed.pr for placed in queue):
        if queue_status.is_conflict_judged(pr.number) or not git.has_commit(pr.head):
            continue
        try:
            queue_status.conflict_judged(pr.number, conflicts(git, tip, pr))
        except GhFailed:
            continue


def _conflict_request(run: QueueRun, pr: QueuedPr) -> None:
    """Files the sync request for <pr>, which conflicts with its base, where <run>'s
    approver finds it still queued as it was judged: a session that has just
    resolved the conflict moved its head."""
    run.tick.labels_check()
    what = "PR #%d" % pr.number
    if still_due(what, "ask for a sync of it with " + pr.base,
                 lambda: run.approver.still_queued(pr)):
        conflict_sync_request(run.tick.run.gh, str(pr.issue),
                              "%s: it conflicts with %s" % (what, pr.base))


def _conflicts_sent_off(run: QueueRun, base: str, order: List[Placed]) -> List[Placed]:
    """<order>, the queue of <base>, without the PRs that conflict with the newest
    commit of <base>, for each of which it files a sync request. While <base> is
    failing only the fix is one of them, so that no breakage is copied into a PR.
    One that is busy stays in the order untried, and so does each where that commit
    cannot be read. A GitHub pause holding after a request ends them."""
    tip = known_tip(run.tick.readings.bases, base)
    if tip is None:
        return order
    conflicting = [placed for placed in order
                   if not placed.pr.busy and _conflicts_with_base(run, tip, placed.pr)]
    sent_off = conflicting
    if conflicting and base_failing(run, base):
        sent_off = [placed for placed in conflicting
                    if run.tick.readings.breakages.is_fix(placed.pr.issue, base)]
    for placed in sent_off:
        _conflict_request(run, placed.pr)
        if github_paused(run.tick.run):
            break
    return [placed for placed in order if placed not in sent_off]


def _suspects_step(run: QueueRun, base: str, suspects: Sequence[BatchedPr],
                   queued: Sequence[QueuedPr]) -> None:
    """The step on the <suspects> of <base>, whose queue is <queued>, with no batch
    PR open: their first half, rounded down, is tested as a batch of its own, one PR
    alone as any PR that has the turn. Where no batch can be built of that half, its
    first PR has its turn alone. It waits, silently, while one of the half has to be
    waited for (all_ready)."""
    half = all_ready(run, base, suspects[:max(1, len(suspects) // 2)], queued)
    if not half:
        return
    if len(half) > 1:
        # An `if` of its own, since the call writes: it pushes a batch branch and opens its PR.
        if batch_build_ends_step(run, base, half):
            return
    front_step(run, half[0])


class BaseFound(NamedTuple):
    """What stands on a base branch whose step goes on to a turn: this clone's open
    <batch>, None for none; the <queue> of the base, and its <order> without the PRs sent
    off for a conflict; and the <suspects> left."""

    batch: Optional[OpenBatch]
    queue: List[Placed]
    order: List[Placed]
    suspects: List[BatchedPr]


def _base_step(run: QueueRun, base: str, queue: List[Placed], listed: Optional[OpenPr],
               branch: Optional[RefCommit]) -> None:
    """The step on <base>, whose queue is <queue>, whose batch branch on origin is
    <branch> and whose open PR from it is <listed>, each None for none: the turn
    (_turn_taken) on what stands there (_base_found), if the step gets that far. Where
    PRs go one at a time, any suspects of <base> are forgotten."""
    tick_run = run.tick.run
    one_at_a_time = run.batch_limit == 1 or refusal_holds(tick_run.main, base,
                                                          int(tick_run.ap.clock()))
    if one_at_a_time:
        # No batch is split there any more.
        suspects_forget(tick_run.main, base)
    found = _base_found(run, base, queue, listed, branch, one_at_a_time)
    if found is not None:
        _turn_taken(run, base, found, one_at_a_time)


def _base_found(run: QueueRun, base: str, queue: List[Placed], listed: Optional[OpenPr],
                branch: Optional[RefCommit], one_at_a_time: bool) -> Optional[BaseFound]:
    """What stands on <base>, given as _base_step has it, once the PRs that conflict
    with it are sent off, unless PRs go <one_at_a_time>. It tells the status file of an
    open batch, and with none open deletes a batch <branch> left over from origin
    (leftover_cleared). None where the step is over for this tick: the open batch is
    another clone's, which is warned of, the branch left over is still there, or a failed
    read or a GitHub pause leaves open whose turn it is. The status file is told which."""
    tick_run, queue_status = run.tick.run, run.tick.status.queue
    work = queue_status.work_on(base)
    batch = None
    if listed is not None:
        try:
            batch = batch_read(run, listed.number, base)
        except GhFailed as failed:
            warn("PR #%d: could not read this merge batch: %s - the merge queue of %s waits for"
                 " the next tick" % (listed.number, gh_reason(failed.stderr), base))
            work.not_judged()
            return None
        if batch is None:
            queue_status.batch_gone(base)
    if batch is not None:
        queue_status.batch_open(base, batch.pr.number, batch.record.prs)
        if batch.record.clone != host_id(tick_run.ap.env, tick_run.main):
            warn("the merge queue of %s waits: PR #%d is the merge batch of another clone, %s"
                 % (base, batch.pr.number, batch.record.clone))
            work.batch_of_another_clone(batch.pr.number)
            return None
    elif branch is not None:
        # An `if` of its own, since the call writes: it deletes the branch from origin.
        if not leftover_cleared(run, base, branch):
            return None
    order = queue
    if not one_at_a_time:
        order = _conflicts_sent_off(run, base, queue)
        if github_paused(tick_run):
            work.not_judged()
            return None
    try:
        suspects = suspects_left(run, base, [placed.pr for placed in order])
    except GhFailed as failed:
        warn("could not read whether the PRs of a failed merge batch of %s changed: %s - its merge"
             " queue waits for the next tick" % (base, gh_reason(failed.stderr)))
        work.not_judged()
        return None
    return BaseFound(batch, queue, order, suspects)


def _turn_taken(run: QueueRun, base: str, found: BaseFound, one_at_a_time: bool) -> None:
    """The turn on <base>, by what was <found> there. The first of these that holds has it:

    1. this clone's batch that is to be given up (batch_upkeep_ends_step);
    2. no PR left in the order: nothing is done;
    3. the fix of the failing base, alone;
    4. the open batch PR;
    5. where PRs go <one_at_a_time>, the first PR of the queue, alone;
    6. the PR up to date with its base whose turn has begun, alone;
    7. the suspects: their first half, as a batch or alone;
    8. a new merge batch;
    9. one PR, alone.

    A PR whose sync is going on gets none by 6, 8 or 9."""
    batch, order = found.batch, found.order
    queue_status = run.tick.status.queue
    queued = [placed.pr for placed in order]
    if batch is not None:
        # An `if` of its own, since the call writes: it comments, closes the PR, deletes its branch.
        if batch_upkeep_ends_step(run, batch, queued):
            return
    if not order:
        if batch is not None or (not found.queue and base in queue_status.unchecked_bases):
            # The approvals of all that the turn could be of were not checked.
            queue_status.work_on(base).not_judged()
        return
    first = order[0]
    if first.place is Place.FIX:
        front_step(run, first.pr)
        return
    if batch is not None:
        batch_turn(run, batch, queued)
        return
    if one_at_a_time:
        front_step(run, first.pr)
        return
    free = sorted((placed for placed in order if not placed.pr.syncing),
                  key=lambda placed: (placed.pr.issue, placed.pr.number))
    begun = next((placed.pr for placed in free if _turn_begun(run, placed)), None)
    if begun is not None:
        front_step(run, begun)
        return
    if found.suspects:
        _suspects_step(run, base, found.suspects, queued)
        return
    syncing = [placed.pr for placed in found.queue if placed not in free]
    if not free:
        return
    # An `if` of its own, since the call writes: it pushes a batch branch and opens its PR.
    if batch_build_ends_step(run, base, [placed.pr for placed in free], syncing):
        return
    front_step(run, free[0].pr)
