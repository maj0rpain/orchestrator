"""The Batch step module, a concept module with no noun: the merge queue's steps
on a merge batch. It builds one of the PRs that qualify, pushes its branch and
opens its PR (batch_build_ends_step), reads the batch PR open on a base
(batch_read), gives the batch up once what it rests on has changed
(batch_upkeep_ends_step), and takes that PR's turn: it waits, or merges it at the
batch commit under the claims on the issues of all its PRs (batch_turn). It also
deletes a batch branch left with no open batch PR (leftover_cleared), as a watcher
that died after its push leaves one.

The push that creates the branch is what makes a batch the only one on its base:
origin refuses a second watcher's. The commit is put together by the Merge batch
module (orch/merge_batch.py), the PR written and read back by the Batch PR module
(orch/batch_pr.py), and its turn judged, like any PR's, by the Merge queue module
(orch/merge_queue.py). Which of these steps a base takes the Queue steps module
(orch/queue_steps.py) chooses.

Giving a batch up is one operation, whatever the reason (_give_up): a comment on
its PR that says why, then the close, then the delete of its branch. A caller for
whom something follows from it records that before the call. A batch PR that has
the comment is given up for good, so a later tick only finishes the close and the
delete.

Where the repo takes no batch PR, the queue of that base takes one PR at a time for
a while, which the Batch refusal module (orch/batch_refusal.py) keeps: the push of
the branch or the opening of the PR is refused (_unopened), or the batch is given up
since its PR gets no checks, is blocked by the base's protection, is never computed
to be mergeable, or its merge is refused for any reason but a moved head
(_repo_refused). A call with no answer is no refusal, and is left to the next tick.

A batch whose checks do not finish in time is split with no rerun. One whose checks
fail has its failed Actions jobs rerun once: _batch_failed decides between that, a wait
and the split, by the state its failed runs are in (_rerun_state), and _reruns_ask asks
GitHub for the reruns. A batch that is split is given up with its PRs the suspects of
its base (_split), which the Batch suspects module (orch/batch_suspects.py) keeps until
the one at fault is found, and from which each one that changed is dropped
(suspects_left).
"""
from __future__ import annotations

import enum
from typing import Dict, List, Mapping, NamedTuple, Optional, Sequence, Tuple

from orch import comments
from orch.base import LookupAdapters, default_branch
from orch.base_breakage import actions_runs
from orch.base_ci import base_tip, pr_head_fetched, was_rerun
from orch.batch_landing import Landing, landing_drop, landing_pay, landing_start
from orch.batch_pr import (GIVEN_UP_KIND, BatchedPr, BatchPr, BatchRecord, batch_body,
                           batch_record, batch_title, given_up_text)
from orch.batch_refusal import refusal_follows, refusal_start
from orch.batch_suspects import suspects_keep, suspects_read
from orch.branch import BATCH_BRANCH_PREFIX, branch_name_batch
from orch.ci import (FAILING_BUCKETS, PENDING_BUCKETS, VERDICT_FAILING, VERDICT_GREEN,
                     VERDICT_NONE, VERDICT_PENDING, ci_look_classify)
from orch.common import stdout_write, warn
from orch.gh import CommitCheck, GhFailed, gh_reason, pr_create_refused
from orch.git import (RefCommit, git_push_reason, git_push_ref_held, git_push_unanswered,
                      git_reason)
from orch.markdown import code_span
from orch.merge_approval import QueuedPr
from orch.merge_batch import combined
from orch.merge_queue import (LANDED, WAIT_MAX, Move, Turn, known_tip, known_tip_holds,
                              turn_of)
from orch.merge_step import QueueRun, merge_at_head, pr_in_session, sync_free, turn_unjudged
from orch.merge_wait import (ON_BATCH, ON_RERUN, ON_RERUN_UNANSWERED, on_rerun_of, wait_since,
                             wait_start, wait_started_and_over)
from orch.queue_look import WaitedPr
from orch.queue_work import LeftOut, WorkState
from orch.standing import STANDING_MERGE_PHASE, host_id
from orch.tick_step import failed_jobs_rerun, step_claim_release, step_claims, still_due

# The fewest PRs a merge batch holds.
BATCH_MIN = 2
# Where a change to a workflow file is, whose push GitHub refuses to a token
# without the permission for it.
WORKFLOWS = ".github/workflows"
# How old the commit of a batch branch with no open batch PR has to be before the
# branch is deleted, in seconds: time for another watcher to open its PR; and
# that time as the message on a younger one words it.
LEFTOVER_AGE = 600
LEFTOVER_AGE_WORDS = "ten minutes"
# Why a PR is in no batch, by what its own checks come to where they are not green.
LEFT_OUT_BY = {VERDICT_FAILING: LeftOut.CHECKS_FAILED, VERDICT_PENDING: LeftOut.CHECKS_RUNNING,
               VERDICT_NONE: LeftOut.NO_CHECKS}
# Where the clone keeps origin's batch branches.
BATCH_REFS = "refs/remotes/origin/" + BATCH_BRANCH_PREFIX.rstrip("/")


class OpenBatch(NamedTuple):
    """The batch PR open on a base branch, as it was read: the <pr>, the
    <record> its body opens with, and whether a comment on it says that the batch
    is <given_up>."""

    pr: BatchPr
    record: BatchRecord
    given_up: bool


def batch_read(run: QueueRun, number: int, base: str) -> Optional[OpenBatch]:
    """The OpenBatch that PR #<number>, listed as the open one from the batch
    branch of <base> in this repo, is now; None where it is no batch PR of <base>:
    it is not open or into another branch, its body opens with no record, or its
    author has no write access. Raises GhFailed on a failed read."""
    gh = run.tick.run.gh
    seen = gh.pr_authored(number)
    record = batch_record(seen.body)
    if (seen.state, seen.base) != ("OPEN", base) or record is None:
        return None
    if not run.approver.writer(seen.author):
        return None
    given_up = comments.marked_posted(gh, number, GIVEN_UP_KIND, str(number))
    return OpenBatch(BatchPr(number, base, seen.head_oid), record, given_up)


# --- the batch branches ---------------------------------------------------------


def batch_branches(git) -> Dict[str, RefCommit]:
    """The batch branches on origin, fetched now, by the base branch each is for.
    Raises GhFailed where git cannot tell."""
    failure = git.fetch_prune("origin", "+refs/heads/%s*:%s/*" % (BATCH_BRANCH_PREFIX, BATCH_REFS))
    if failure is not None:
        raise GhFailed("could not fetch the batch branches: " + git_reason(failure.stderr))
    branches = git.refs_commits(BATCH_REFS)
    if branches is None:
        raise GhFailed("git could not list the batch branches")
    return {branch.ref[len(BATCH_REFS) + 1:]: branch for branch in branches}


def leftover_cleared(run: QueueRun, base: str, branch: RefCommit) -> bool:
    """Whether origin's <branch>, the batch branch of <base>, which has no open
    batch PR, is deleted: at once where its commit is in <base>, else once that
    commit is LEFTOVER_AGE seconds old. One that is there still is warned of."""
    merged = known_tip_holds(run.tick.run.ap.git, known_tip(run.tick.readings.bases, base),
                             branch.commit)
    if not merged and run.tick.run.ap.clock() - branch.at < LEFTOVER_AGE:
        warn("the merge queue of %s waits: origin has the branch %s with no batch PR open for it,"
             " and its commit is not yet %s old"
             % (base, branch_name_batch(base), LEFTOVER_AGE_WORDS))
        run.tick.status.queue.work_on(base).branch_left_over()
        return False
    return _branch_delete(run, base, branch.commit)


def _branch_delete(run: QueueRun, base: str, commit: str) -> bool:
    """Deletes the batch branch of <base> from origin, only at <commit>, the one it
    was seen at. Whether it is gone, as also where GitHub deleted it itself; one that
    is still there is warned of."""
    git = run.tick.run.ap.git
    branch = branch_name_batch(base)
    failure = git.remote_delete_seen("origin", "refs/heads/" + branch, commit)
    if failure is None or git.origin_has_branch(branch) is False:
        return True
    warn("could not delete the batch branch %s: %s - a later tick tries again"
         % (branch, git_push_reason(failure.stderr)))
    run.tick.status.queue.work_on(base).branch_left_over()
    return False


# --- building one ---------------------------------------------------------------


def base_failing(run: QueueRun, base: str) -> bool:
    """Whether <run>'s newest reading of the branch <base> shows its CI failing,
    or could not be made: the turn of a PR alone reads the base afresh, and says
    so."""
    try:
        return bool(run.tick.readings.bases.newest(base).failed)
    except GhFailed:
        return True


def _workflows_changed(git, tip: str, pr: QueuedPr) -> bool:
    """Whether <pr> changes a file under WORKFLOWS, since its branch left the base
    at <tip>. Raises GhFailed where git cannot tell."""
    fork = git.merge_base(tip, pr.head)
    changes = None if fork is None else git.name_status(fork, pr.head, WORKFLOWS)
    if changes is None:
        raise GhFailed("git could not compare it with its base")
    return bool(changes)


def _why_left_out(run: QueueRun, tip: str, pr: QueuedPr) -> Optional[LeftOut]:
    """Why <pr>, whose issue is free, may not join a batch on the base commit <tip>;
    None where it qualifies: that commit does not have its head yet, its counted checks
    are green at its approved head, which is fetched, and it changes no workflow file. A
    failed read is warned of."""
    tick_run = run.tick.run
    if tick_run.ap.git.is_ancestor(pr.head, tip):
        return LeftOut.LANDED
    try:
        look = tick_run.gh.pr_look(pr.number)
        if look.head_oid != pr.head:
            return LeftOut.NO_CHECKS
        verdict = ci_look_classify(look).word
        if verdict != VERDICT_GREEN:
            return LEFT_OUT_BY[verdict]
        pr_head_fetched(tick_run.ap.git, pr.number, pr.head)
        return LeftOut.WORKFLOWS if _workflows_changed(tick_run.ap.git, tip, pr) else None
    except GhFailed as failed:
        warn("PR #%d: left out of the merge batch: %s" % (pr.number, gh_reason(failed.stderr)))
        return LeftOut.UNREAD


def batch_build_ends_step(run: QueueRun, base: str, prs: Sequence[QueuedPr],
                          syncing: Sequence[QueuedPr] = ()) -> bool:
    """Whether the step on <base> is over with the build of a merge batch, which this
    makes: of those of <prs>, in the queue's order, that qualify, opening its PR, which
    is then the one waited for on <base>. The status file is told why each of the others
    is left out, <syncing>, those of the queue asked for a sync, being left to their
    sessions. False where no batch can be built, so that a PR may have its turn alone:
    fewer than BATCH_MIN PRs are free, <base> is failing, fewer than BATCH_MIN can be
    combined, which is found out on a settled base only, or the repo refused the push of
    the batch branch or the PR. True also with no batch built: where <base> has yet to
    settle, which ends the step before anything is read for a batch, where the branch is
    there already, and where git or GitHub failed, which is warned of. The queue of <base>
    then waits for the next tick."""
    tick_run = run.tick.run
    git = tick_run.ap.git
    free = [pr for pr in prs if not pr_in_session(run, pr)]
    left_out = {pr.number: LeftOut.SESSION for pr in (*prs, *syncing) if pr not in free}
    if len(free) < BATCH_MIN or base_failing(run, base):
        return False
    # An `if` of its own, since the call writes: it marks the base as settling or settled.
    if not sync_free(run, base):
        return True
    try:
        tip = base_tip(git, base)
        batch = combined(git, tip, free, lambda pr: _why_left_out(run, tip, pr), run.batch_limit)
    except GhFailed as failed:
        warn("could not build a merge batch of %s: %s - the next tick tries again"
             % (base, gh_reason(failed.stderr)))
        run.tick.status.queue.work_on(base).not_judged()
        return True
    if len(batch.taken) < BATCH_MIN:
        return False
    left_out.update(batch.left_out)
    # A `return` of its own, since the call writes: it pushes the batch branch and opens its PR.
    return _batch_open_ends_step(run, base, batch.commit, batch.taken, left_out)


def _batch_open_ends_step(run: QueueRun, base: str, commit: str, taken: List[QueuedPr],
                          left_out: Mapping[int, LeftOut]) -> bool:
    """Whether the step on <base> is over with the opening of a batch, which this
    makes: it pushes the batch <commit>, which holds the PRs <taken> and not those of
    <left_out>, as the batch branch of <base>, and opens its PR. False where origin
    refused the branch for any reason but that it is there, or GitHub refused the PR and
    the branch is deleted again: <base> then takes one PR at a time (_unopened). True
    also with no PR opened, where the branch is there, already or still, or a call had no
    answer: <base> then waits for the next tick."""
    tick_run = run.tick.run
    ap = tick_run.ap
    branch = branch_name_batch(base)
    # Read before the push, so that a failed read leaves no branch behind.
    closes = base == default_branch(LookupAdapters.of(tick_run.gh, ap.git, ap.env, ap.pin)).name
    failure = ap.git.push_new_ref("origin", commit, "refs/heads/" + branch)
    if failure is not None:
        reason = git_push_reason(failure.stderr)
        if git_push_ref_held(reason):
            warn("the merge queue of %s waits: origin already has the branch %s, with no batch PR"
                 " found open for it" % (base, branch))
            run.tick.status.queue.work_on(base).branch_left_over()
            return True
        unpushed = "could not push the merge batch of %s: %s" % (base, reason)
        if git_push_unanswered(failure.stderr):
            warn(unpushed + " - the next tick finds whether the branch is there")
            run.tick.status.queue.work_on(base).not_judged()
            return True
        _unopened(run, base, unpushed)
        return False
    body = batch_body(host_id(ap.env, tick_run.main), base, commit, taken, closes)
    try:
        number = tick_run.gh.pr_create(base, branch, batch_title(base, len(taken)), body)
    except GhFailed as failed:
        unopened = "could not open the batch PR of %s from %s: %s" % (
            base, branch, gh_reason(failed.stderr))
        if not pr_create_refused(failed):
            warn(unopened + " - the next tick finds whether there is one")
            run.tick.status.queue.work_on(base).branch_left_over()
            return True
        _unopened(run, base, unopened)
        return not _branch_delete(run, base, commit)
    stdout_write("PR #%d: opened to test and merge %d approved PRs into %s together: %s\n"
                 % (number, len(taken), base, ", ".join("#%d" % pr.number for pr in taken)))
    run.tick.status.queue.batch_built(base, number, taken, left_out)
    run.tick.status.queue.work_on(base).batch_in(WorkState.CI)
    run.left.waited[base] = WaitedPr(number, commit, batch=True)
    return True


def _unopened(run: QueueRun, base: str, why: str) -> None:
    """Says <why> the batch PR of <base> cannot be opened, and has the queue of
    <base> take one PR at a time from now on (refusal_start)."""
    refusal_start(run.tick.run.main, base, int(run.tick.run.ap.clock()))
    warn("%s - %s" % (why, refusal_follows(base)))


# --- giving a batch up ----------------------------------------------------------


def _base_moved(base: str) -> str:
    """Why a batch is given up once <base> has moved."""
    return "%s has commits it was not tested with" % code_span(base)


def _free_by_head(queued: Sequence[QueuedPr]) -> Dict[Tuple[int, str], QueuedPr]:
    """Those of <queued> that no sync is due or going on for, by number and
    head."""
    return {(pr.number, pr.head): pr for pr in queued if not pr.syncing}


def _left_queue(run: QueueRun, base: str, held: BatchedPr,
                free: Dict[Tuple[int, str], QueuedPr]) -> str:
    """Why <held>, a PR of a batch or a suspect, is no longer in the queue of <base>
    as it was taken, <free> being the PRs free there (_free_by_head); "" where it is.
    One that is not free is read on its own, so that a failed read of the upkeep is
    not taken for a change. Raises GhFailed on a failed read."""
    if (held.number, held.head) in free:
        return ""
    return run.approver.left_queue(held.issue, held.number, held.head, base)


def _batch_changed(run: QueueRun, batch: OpenBatch, queued: Sequence[QueuedPr]) -> str:
    """Why the <batch> is to be given up, <queued> being its base's queue; "" where
    all it rests on still holds, as far as the clone and the queue tell. Raises
    GhFailed on a failed read."""
    pr, record = batch.pr, batch.record
    if run.batch_limit == 1:
        return "the setting `merge-batch` is 1, which turns batches off"
    if pr.head != record.commit:
        return "its head is no longer the batch commit " + record.commit
    if run.tick.run.ap.git.ancestry(run.tick.readings.bases.tip(pr.base), pr.head) is False:
        return _base_moved(pr.base)
    free = _free_by_head(queued)
    changes = []
    for held in record.prs:
        left = _left_queue(run, pr.base, held, free)
        if left:
            changes.append("PR #%d: %s" % (held.number, left))
    return "; ".join(changes)


def suspects_left(run: QueueRun, base: str, queued: Sequence[QueuedPr]) -> List[BatchedPr]:
    """The suspects of <base>, in their order, <queued> being its queue. One whose
    head is in <base> by now, or that left the queue (_left_queue), is dropped from
    their record for good. Raises GhFailed on a failed read."""
    main = run.tick.run.main
    suspects = suspects_read(main).get(base, [])
    free = _free_by_head(queued)
    left = [suspect for suspect in suspects
            if not run.tick.readings.bases.holds(base, suspect.head)
            and not _left_queue(run, base, suspect, free)]
    if len(left) < len(suspects):
        suspects_keep(main, base, left)
    return left


def all_ready(run: QueueRun, base: str, held: Sequence[BatchedPr],
              queued: Sequence[QueuedPr], batch_pr: Optional[int] = None) -> List[QueuedPr]:
    """The PRs <held>, those of the batch PR #<batch_pr> or, with None, suspects, as
    <queued>, the queue of <base>, has them; none while one has to be waited for: its
    issue is claimed or in a session, or the upkeep of the approvals could not tell that
    it is in the queue. The status file is told which."""
    free = _free_by_head(queued)
    ready = [free[pr.number, pr.head] for pr in held if (pr.number, pr.head) in free]
    work = run.tick.status.queue.work_on(base)
    if any(pr_in_session(run, pr) for pr in ready):
        work.prs_in(WorkState.SESSION, held, batch_pr)
        return []
    if len(ready) < len(held):
        work.not_judged()
        return []
    return ready


def batch_upkeep_ends_step(run: QueueRun, batch: OpenBatch,
                           queued: Sequence[QueuedPr]) -> bool:
    """Whether the step on its base is over with the upkeep of the <batch> of this
    clone, which this makes: the batch's own, not that of the merge approvals. It gives
    the batch up where something it rests on has changed, <queued> being its base's
    queue, and finishes the end of one given up already. True also, with one line,
    where the base has the batch already and GitHub has yet to show its PR as
    merged, and where a failed read leaves open whether something changed."""
    pr = batch.pr
    try:
        landed = run.tick.readings.bases.holds(pr.base, pr.head)
        why = "" if landed or batch.given_up else _batch_changed(run, batch, queued)
    except GhFailed as failed:
        warn("PR #%d: could not read whether this merge batch still holds: %s - the merge queue"
             " of %s waits for the next tick" % (pr.number, gh_reason(failed.stderr), pr.base))
        run.tick.status.queue.work_on(pr.base).not_judged()
        return True
    if landed:
        warn(LANDED % (pr.base, pr.number))
        run.tick.status.queue.work_on(pr.base).batch_in(WorkState.MERGING)
        return True
    if batch.given_up:
        _batch_close(run, pr)
        return True
    if why:
        _give_up(run, pr, why)
    return bool(why)


def _give_up(run: QueueRun, batch: BatchPr, why: str) -> None:
    """Gives <batch> up for <why>: the comment that says so, then the close and the
    delete (_batch_close). Without that comment, warned of, nothing is closed: the
    next tick finds the comment after all, or judges the batch again."""
    try:
        run.tick.run.gh.pr_comment(batch.number, given_up_text(batch.number, why))
    except GhFailed as failed:
        warn("PR #%d: could not say why this merge batch is given up: %s - the next tick judges it"
             " again" % (batch.number, gh_reason(failed.stderr)))
        run.tick.status.queue.work_on(batch.base).batch_in(WorkState.GIVING_UP)
        return
    stdout_write("PR #%d: gave this merge batch up: %s\n" % (batch.number, why))
    _batch_close(run, batch)


def _repo_refused(run: QueueRun, batch: BatchPr, why: str) -> None:
    """Gives <batch> up for <why>, by which the repo takes no batch PR: the queue of
    its base takes one PR at a time from now on (refusal_start), which is recorded
    before the comment."""
    tick_run = run.tick.run
    refusal_start(tick_run.main, batch.base, int(tick_run.ap.clock()))
    _give_up(run, batch, "%s, so %s" % (why, refusal_follows(batch.base)))


def _batch_close(run: QueueRun, batch: BatchPr) -> None:
    """Closes <batch>, which is given up, then deletes its branch. A close that
    fails is warned of and leaves the branch."""
    tick_run = run.tick.run
    try:
        tick_run.gh.pr_close(batch.number)
    except GhFailed as failed:
        warn("PR #%d: could not close this merge batch: %s - the next tick tries again"
             % (batch.number, gh_reason(failed.stderr)))
        run.tick.status.queue.work_on(batch.base).batch_in(WorkState.GIVING_UP)
        return
    run.tick.status.queue.batch_gone(batch.base)
    _branch_delete(run, batch.base, batch.head)


# --- the batch PR's turn --------------------------------------------------------


def _turn(run: QueueRun, batch: BatchPr) -> Turn:
    """What the turn of <batch> comes to (turn_of), a failed check counting only
    once none of its counted checks is pending. Raises GhFailed on a failed
    read."""
    return turn_of(run.tick.run.gh, run.tick.readings.bases, batch, run.grace, fix=False,
                   failure_waits_for_pending=True)


def _wait_started_and_over(run: QueueRun, batch: BatchPr, limit: float) -> bool:
    """Whether <batch> has been waited for <limit> seconds, since its failed jobs
    were last rerun or else since its wait began, which starts now where it has
    not (wait_started_and_over)."""
    main, now = run.tick.run.main, int(run.tick.run.ap.clock())
    rerun = wait_since(main, batch.number, batch.head, ON_RERUN, now) is not None
    return wait_started_and_over(main, batch.number, batch.head, ON_RERUN if rerun else ON_BATCH,
                                 limit, now)


def _checks_awaited(run: QueueRun, batch: BatchPr) -> None:
    """Tells the status file that <batch> waits for its checks: for a rerun of its
    failed jobs, where GitHub accepted one or did not answer the request, else for its
    CI."""
    main, now = run.tick.run.main, int(run.tick.run.ap.clock())
    rerun = any(wait_since(main, batch.number, batch.head, on, now) is not None
                for on in (ON_RERUN, ON_RERUN_UNANSWERED))
    run.tick.status.queue.work_on(batch.base).batch_in(WorkState.RERUN if rerun else WorkState.CI)


def batch_turn(run: QueueRun, batch: OpenBatch, queued: Sequence[QueuedPr]) -> None:
    """The merge queue's step on the <batch> of this clone, the open PR its base's
    queue waits for, whose upkeep left the step to it (batch_upkeep_ends_step),
    <queued> being that queue. The PR is judged as any PR is (_turn), the batch given
    up where its base has moved since or the repo takes no batch PR, and one whose
    checks failed or did not finish in time is rerun or given up (_batch_failed). It
    waits, silently, while one of its PRs has to be waited for (all_ready)."""
    pr = batch.pr
    prs = all_ready(run, pr.base, batch.record.prs, queued, pr.number)
    if not prs:
        return
    try:
        turn = _turn(run, pr)
    except GhFailed as failed:
        turn_unjudged(run, pr, failed)
        return
    work = run.tick.status.queue.work_on(pr.base)
    if turn.move is Move.MERGE or turn.landed:
        work.batch_in(WorkState.MERGING)
    if turn.move is Move.MERGE:
        _batch_merge(run, batch, prs, turn)
        return
    if turn.move is Move.WAIT:
        warn(turn.why)
        return
    if turn.move is Move.SYNC:
        _give_up(run, pr, _base_moved(pr.base))
        return
    if turn.move is Move.WAIT_LIMITED:
        # An `if` of its own, since the call writes: it starts the wait.
        if not _wait_started_and_over(run, pr, turn.limit):
            if turn.own:
                run.left.waited[pr.base] = WaitedPr(pr.number, pr.head, batch=True)
            if turn.ci == VERDICT_PENDING:
                _checks_awaited(run, pr)
            else:
                work.batch_in(WorkState.CI)
            return
    if turn.barred:
        _repo_refused(run, pr, turn.why)
    else:
        _batch_failed(run, batch, turn)


# --- a batch that fails ---------------------------------------------------------


def _batch_failed(run: QueueRun, batch: OpenBatch, turn: Turn) -> None:
    """Splits the <batch> (_split), whose checks by its <turn> failed or did not
    finish in time, unless a rerun of its failed Actions jobs may still clear the
    failure: each Actions run is rerun once, and checks that did not finish are
    not. Where the commit's checks, read after the <turn> was judged, show a rerun
    of a failed one, the next tick judges the batch again, up to the wait limit.
    Else the state of the failed runs decides (_rerun_state)."""
    if turn.ci == VERDICT_PENDING:
        _split(run, batch, turn.why)
        return
    try:
        checks = run.tick.run.gh.commit_checks(batch.pr.head)
    except GhFailed as unread:
        turn_unjudged(run, batch.pr, unread)
        return
    # Told before the steps below, of which giving the batch up tells what it changes.
    _checks_awaited(run, batch.pr)
    failed = [check for check in checks
              if check.bucket in FAILING_BUCKETS and check.name in turn.failed]
    unfinished = [check for check in checks if check.bucket in PENDING_BUCKETS]
    if not failed or any(check.name in turn.failed for check in unfinished):
        if _wait_started_and_over(run, batch.pr, WAIT_MAX):
            _split(run, batch, turn.why)
        return
    if any(map(was_rerun, failed)):
        _split(run, batch, turn.why + ", also after a rerun of its failed jobs")
        return
    rerun = _rerun_state(run, batch.pr, failed, unfinished)
    if rerun.stage is RerunStage.NONE:
        hopeless = True
    elif rerun.stage is RerunStage.RUN_UNFINISHED:
        hopeless = _wait_started_and_over(run, batch.pr, WAIT_MAX)
    elif rerun.stage is RerunStage.NOT_SHOWN_YET:
        hopeless = False
    elif rerun.stage is RerunStage.DUE:
        refused = not _reruns_ask(run, batch.pr, failed)
        if refused and rerun.accepted_before:
            # That rerun may be why GitHub refuses this one: its run is in progress.
            hopeless = _wait_started_and_over(run, batch.pr, WAIT_MAX)
        else:
            hopeless = refused
    if hopeless:
        _split(run, batch, turn.why)


def _split(run: QueueRun, batch: OpenBatch, why: str) -> None:
    """Gives the <batch> up for <why>, its failure, its PRs the suspects of its base
    from now on, in place of any others: they are recorded first, so they stay the
    same whatever becomes of the rest."""
    suspects_keep(run.tick.run.main, batch.pr.base, batch.record.prs)
    _give_up(run, batch.pr, why)


class RerunStage(enum.Enum):
    """How far the one rerun of the Actions runs behind a batch's failed checks is, the
    first of these that holds: there is no such run; one of them has an unfinished check,
    so GitHub would refuse to rerun it; GitHub accepted a rerun of one less than the grace
    ago and does not show it yet; or a rerun is due."""
    NONE = enum.auto()
    RUN_UNFINISHED = enum.auto()
    NOT_SHOWN_YET = enum.auto()
    DUE = enum.auto()


class RerunState(NamedTuple):
    """The <stage> of the rerun of a batch's failed Actions runs, and whether GitHub
    <accepted_before> a rerun of any of them, which is told only of the stages
    NOT_SHOWN_YET and DUE."""

    stage: RerunStage
    accepted_before: bool = False


def _rerun_state(run: QueueRun, batch: BatchPr, failed: Sequence[CommitCheck],
                 unfinished: Sequence[CommitCheck]) -> RerunState:
    """The state of the Actions runs behind the <failed> checks of <batch>, none of which
    shows a rerun yet, beside its <unfinished> checks, by the wait files of those runs. It
    writes nothing and starts no wait."""
    runs = actions_runs(failed)
    if not runs:
        return RerunState(RerunStage.NONE)
    if runs.keys() & actions_runs(unfinished).keys():
        return RerunState(RerunStage.RUN_UNFINISHED)
    main, now = run.tick.run.main, int(run.tick.run.ap.clock())
    asked = [wait_since(main, batch.number, batch.head, on_rerun_of(failed_run), now)
             for failed_run in runs]
    accepted = [since for since in asked if since is not None]
    fresh = any(now - since < run.grace for since in accepted)
    return RerunState(RerunStage.NOT_SHOWN_YET if fresh else RerunStage.DUE, bool(accepted))


def _reruns_ask(run: QueueRun, batch: BatchPr, failed: Sequence[CommitCheck]) -> bool:
    """Asks GitHub to rerun the Actions runs behind the <failed> checks of <batch>:
    whether it accepted one or left one unanswered, so that the batch waits. An accepted
    one starts the wait limit again, and has the batch PR looked at between two ticks."""
    main, now = run.tick.run.main, int(run.tick.run.ap.clock())
    reruns = failed_jobs_rerun(
        run.tick.run, "PR #%d: this merge batch fails at %s" % (batch.number, batch.head),
        list(actions_runs(failed)))
    if reruns.accepted:
        for on in (ON_RERUN, *map(on_rerun_of, reruns.accepted)):
            wait_start(main, batch.number, batch.head, on, now)
        run.left.waited[batch.base] = WaitedPr(batch.number, batch.head, batch=True)
    if reruns.unanswered:
        wait_start(main, batch.number, batch.head, ON_RERUN_UNANSWERED, now)
    if not reruns.accepted and not reruns.unanswered:
        return False
    run.tick.status.queue.work_on(batch.base).batch_in(WorkState.RERUN)
    return True


def _batch_merge(run: QueueRun, batch: OpenBatch, prs: Sequence[QueuedPr],
                 turn: Turn) -> None:
    """Merges the <batch>, whose <turn> came to it and which holds <prs>, under
    the claims on all their issues, taken together or not at all, and releases
    each of them whatever came of it. A claim another watcher holds ends the step
    silently. Once they are released, each PR of a merged batch gets its comment
    (landing_pay)."""
    tick = run.tick
    issues = list(dict.fromkeys(str(pr.issue) for pr in prs))
    if not step_claims(tick, issues, STANDING_MERGE_PHASE, "merge PR #%d" % batch.pr.number):
        return
    try:
        landing = _merge_claimed(run, batch, prs, turn)
    finally:
        for issue in issues:
            step_claim_release(tick, issue, STANDING_MERGE_PHASE)
    if landing is not None:
        landing_pay(tick, landing)


def _merge_claimed(run: QueueRun, batch: OpenBatch, prs: Sequence[QueuedPr],
                   turn: Turn) -> Optional[Landing]:
    """Merges the <batch>, its <turn> judged before the claims on the issues of
    <prs> were taken, where all that rests on still holds as it is read again
    under them: the batch PR and its turn, each PR's approval and issue
    (Approver.still_queued) and, last of all, the base's tip. A batch that
    changed is left to the next tick. The landing record is written just before
    the merge, and dropped where GitHub refuses it, which gives the batch up but
    for a moved head; one with no answer keeps it for the next tick. After the merge
    the batch branch is deleted. The Landing of a batch merged, else None."""
    pr, git = batch.pr, run.tick.run.ap.git
    what = "PR #%d" % pr.number
    if not still_due(what, "judge its turn again", lambda: (
            batch_read(run, pr.number, pr.base) == batch and _turn(run, pr) == turn)):
        return None
    if not still_due(what, "merge it", lambda: (
            all(run.approver.still_queued(one) for one in prs)
            and base_tip(git, pr.base) == turn.tip)):
        return None
    main = run.tick.run.main
    landing = landing_start(main, pr, prs, int(run.tick.run.ap.clock()))
    end = merge_at_head(run, pr)
    if end.merged:
        _branch_delete(run, pr.base, pr.head)
        return landing
    if not end.unanswered:
        landing_drop(main, pr.number)
    if end.refusal:
        _repo_refused(run, pr, end.refusal)
    return None
