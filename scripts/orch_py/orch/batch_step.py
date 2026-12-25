"""The Batch step module, a concept module with no noun: the merge queue's steps
on a merge batch. It builds one of the PRs that qualify, pushes its branch and
opens its PR (batch_build), reads the batch PR open on a base (batch_read), and
takes that PR's turn: it waits, or merges it at the batch commit under the claims
on the issues of all its PRs (batch_turn).

The push that creates the branch is what makes a batch the only one on its base:
origin refuses a second watcher's. The commit is put together by the Merge batch
module (orch/merge_batch.py), the PR written and read back by the Batch PR module
(orch/batch_pr.py), and its turn judged, like any PR's, by the Merge queue module
(orch/merge_queue.py). Which of these steps a base takes the Queue steps module
(orch/queue_steps.py) chooses.

A batch PR that cannot be merged is left open, with one line a tick that says why:
nothing it holds is merged, and the queue of its base waits until the PR is closed
and its branch deleted.
"""
from __future__ import annotations

from typing import Iterator, List, NamedTuple, Optional, Sequence, Set

from orch import liveness
from orch.base import LookupAdapters, default_branch
from orch.base_ci import base_tip, pr_head_fetched
from orch.batch_landing import Landing, landing_drop, landing_pay, landing_start
from orch.batch_pr import BatchPr, BatchRecord, batch_body, batch_record, batch_title
from orch.branch import branch_name_batch
from orch.ci import VERDICT_GREEN, ci_look_classify
from orch.common import stdout_write, warn
from orch.gh import GhFailed, gh_reason
from orch.git import git_push_reason, git_push_ref_held, git_push_unanswered
from orch.merge_approval import QueuedPr
from orch.merge_batch import combined
from orch.merge_queue import Move, Turn, turn_of
from orch.merge_step import QueueRun, merge_at_head, sync_free
from orch.merge_wait import ON_BATCH, wait_started_and_over
from orch.queue_look import WaitedPr
from orch.standing import STANDING_MERGE_PHASE, host_id
from orch.tick_step import step_claim_release, step_claims, still_due

# The fewest PRs a merge batch holds.
BATCH_MIN = 2
# Where a change to a workflow file is, whose push GitHub refuses to a token
# without the permission for it.
WORKFLOWS = ".github/workflows"


class OpenBatch(NamedTuple):
    """The batch PR open on a base branch, as it was read: the <pr> and the
    <record> its body opens with."""

    pr: BatchPr
    record: BatchRecord


def batch_read(run: QueueRun, number: int, base: str) -> Optional[OpenBatch]:
    """The OpenBatch that PR #<number>, listed as the open one from the batch
    branch of <base> in this repo, is now; None where it is no batch PR of <base>:
    it is not open or into another branch, its body opens with no record, or its
    author has no write access. Raises GhFailed on a failed read."""
    seen = run.tick_run.gh.pr_authored(number)
    record = batch_record(seen.body)
    if (seen.state, seen.base) != ("OPEN", base) or record is None:
        return None
    if not run.approver.writer(seen.author):
        return None
    return OpenBatch(BatchPr(number, base, seen.head_oid), record)


# --- building one ---------------------------------------------------------------


def _base_failing(run: QueueRun, base: str) -> bool:
    """Whether <run>'s newest reading of the branch <base> shows its CI failing,
    or could not be made: the turn of a PR alone reads the base afresh, and says
    so."""
    try:
        return bool(run.readings.bases.newest(base).failed)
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


def _qualifies(run: QueueRun, tip: str, pr: QueuedPr) -> bool:
    """Whether <pr>, whose issue is free, may join a batch on the base commit
    <tip>: that commit does not have its head yet, its counted checks are green at
    its approved head, which is fetched, and it changes no workflow file. A failed
    read is warned of and leaves the PR out."""
    tick_run = run.tick_run
    if tick_run.ap.git.is_ancestor(pr.head, tip):
        return False
    try:
        look = tick_run.gh.pr_look(pr.number)
        if look.head_oid != pr.head or ci_look_classify(look).word != VERDICT_GREEN:
            return False
        pr_head_fetched(tick_run.ap.git, pr.number, pr.head)
        return not _workflows_changed(tick_run.ap.git, tip, pr)
    except GhFailed as failed:
        warn("PR #%d: left out of the merge batch: %s" % (pr.number, gh_reason(failed.stderr)))
        return False


def _qualifying(run: QueueRun, tip: str, prs: Sequence[QueuedPr]) -> Iterator[QueuedPr]:
    """Those of <prs> that qualify for a batch on the base commit <tip>, each one
    read only when it is drawn."""
    return (pr for pr in prs if _qualifies(run, tip, pr))


def _in_session(run: QueueRun, pr: QueuedPr) -> bool:
    """Whether the issue of <pr> is claimed or running, or an earlier session of
    it in this clone has not yet exited."""
    tick_run = run.tick_run
    return pr.busy or liveness.run_alive(tick_run.main, str(pr.issue), tick_run.ap.env)


def batch_build(run: QueueRun, base: str, prs: Sequence[QueuedPr]) -> bool:
    """Builds a merge batch of those of <prs>, in the queue's order, that qualify,
    and opens its PR, which is then the one waited for on <base>. False where no
    batch can be built, so that a PR may have its turn alone: fewer than BATCH_MIN
    PRs can be combined, <base> is failing, or origin refused the push of the
    batch branch. True also where the base has yet to settle, where the branch is
    there already, and where git or GitHub failed, which is warned of: the queue of
    <base> then waits for the next tick."""
    tick_run = run.tick_run
    git = tick_run.ap.git
    free = [pr for pr in prs if not _in_session(run, pr)]
    if len(free) < BATCH_MIN or _base_failing(run, base):
        return False
    settled = sync_free(run, base)
    try:
        tip = base_tip(git, base)
        batch = combined(git, tip, _qualifying(run, tip, free), run.batch_limit)
    except GhFailed as failed:
        warn("could not build a merge batch of %s: %s - the next tick tries again"
             % (base, gh_reason(failed.stderr)))
        return True
    if len(batch.taken) < BATCH_MIN:
        return False
    return not settled or _batch_open(run, base, batch.commit, batch.taken)


def _batch_open(run: QueueRun, base: str, commit: str, taken: List[QueuedPr]) -> bool:
    """Pushes the batch <commit>, which holds the PRs <taken>, as the batch branch
    of <base>, and opens its PR. False, warned of, where origin refused the
    branch for any reason but that it is there."""
    tick_run = run.tick_run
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
            return True
        warn("could not push the merge batch of %s: %s" % (base, reason))
        return git_push_unanswered(failure.stderr)
    body = batch_body(host_id(ap.env, tick_run.main), base, commit, taken, closes)
    try:
        number = tick_run.gh.pr_create(base, branch, batch_title(base, len(taken)), body)
    except GhFailed as failed:
        warn("could not open the batch PR of %s from %s: %s - the merge queue of %s waits until"
             " there is one or the branch is deleted"
             % (base, branch, gh_reason(failed.stderr), base))
        return True
    stdout_write("PR #%d: opened to test and merge %d approved PRs into %s together: %s\n"
                 % (number, len(taken), base, ", ".join("#%d" % pr.number for pr in taken)))
    run.left.waited[base] = WaitedPr(number, commit, batch=True)
    return True


# --- the batch PR's turn --------------------------------------------------------


def _left_open(batch: BatchPr, why: str) -> None:
    """Says that <batch> is not merged for <why>, and what lets the queue of its
    base go on."""
    warn("PR #%d: this merge batch is not merged: %s - the merge queue of %s waits until the PR"
         " is closed and its branch %s deleted"
         % (batch.number, why, batch.base, branch_name_batch(batch.base)))


def batch_turn(run: QueueRun, batch: OpenBatch, queued: Sequence[QueuedPr]) -> Set[str]:
    """The merge queue's step on the <batch> of this clone, the open PR its base's
    queue waits for, <queued> being that queue: the issues whose claim it left
    held. The PR is judged as any PR is (turn_of), but only at the commit its
    record names, and only while each PR it holds is still in the queue at the
    head taken and none is syncing; it waits, silently, while an issue of theirs
    is claimed."""
    pr, record = batch
    if pr.head != record.commit:
        _left_open(pr, "its head is no longer the batch commit " + record.commit)
        return set()
    by_head = {(one.number, one.head): one for one in queued if not one.syncing}
    changed = [held for held in record.prs if held not in by_head]
    if changed:
        _left_open(pr, "no longer free in the merge queue at the head it holds: "
                   + ", ".join("PR #%d" % held.number for held in changed))
        return set()
    prs = [by_head[held] for held in record.prs]
    if any(_in_session(run, one) for one in prs):
        return set()
    tick_run = run.tick_run
    try:
        turn = turn_of(tick_run.gh, run.readings.bases, pr, run.grace, fix=False)
    except GhFailed as failed:
        warn("PR #%d: could not judge its turn: %s - the merge queue of %s waits for the next tick"
             % (pr.number, gh_reason(failed.stderr), pr.base))
        return set()
    if turn.move is Move.MERGE:
        return _batch_merge(run, batch, prs, turn)
    if turn.move is Move.WAIT:
        warn(turn.why)
    elif turn.move is Move.SYNC:
        _left_open(pr, "%s has commits it was not tested with" % pr.base)
    elif turn.move is Move.SET_ASIDE:
        _left_open(pr, turn.why)
    elif wait_started_and_over(tick_run.main, pr.number, pr.head, ON_BATCH, turn.limit,
                               int(tick_run.ap.clock())):
        _left_open(pr, turn.why)
    elif turn.own:
        run.left.waited[pr.base] = WaitedPr(pr.number, pr.head, batch=True)
    return set()


def _batch_merge(run: QueueRun, batch: OpenBatch, prs: Sequence[QueuedPr],
                 turn: Turn) -> Set[str]:
    """Merges the <batch>, whose <turn> came to it and which holds <prs>, under
    the claims on all their issues, taken together or not at all, and releases
    each of them whatever came of it: the issues whose claim stays held. A claim
    another watcher holds ends the step silently. Once they are released, each PR
    of a merged batch gets its comment (landing_pay)."""
    tick_run = run.tick_run
    issues = list(dict.fromkeys(str(pr.issue) for pr in prs))
    if not step_claims(tick_run, issues, STANDING_MERGE_PHASE, "merge PR #%d" % batch.pr.number):
        return set()
    try:
        landing = _merge_claimed(run, batch, prs, turn)
    finally:
        held = {issue for issue in issues
                if not step_claim_release(tick_run, issue, STANDING_MERGE_PHASE)}
    if landing is not None:
        landing_pay(tick_run, landing)
    return held


def _merge_claimed(run: QueueRun, batch: OpenBatch, prs: Sequence[QueuedPr],
                   turn: Turn) -> Optional[Landing]:
    """Merges the <batch>, its <turn> judged before the claims on the issues of
    <prs> were taken, where all that rests on still holds as it is read again
    under them: the batch PR and its turn, each PR's approval and issue
    (Approver.still_queued) and, last of all, the base's tip. A batch that
    changed is left to the next tick. The landing record is written just before
    the merge, and dropped where GitHub refuses it; one with no answer keeps it for
    the next tick. After the merge the batch branch is deleted. The Landing of a
    batch merged, else None."""
    pr, git = batch.pr, run.tick_run.ap.git
    what = "PR #%d" % pr.number
    if not still_due(what, "judge its turn again", lambda: (
            batch_read(run, pr.number, pr.base) == batch
            and turn_of(run.tick_run.gh, run.readings.bases, pr, run.grace, fix=False) == turn)):
        return None
    if not still_due(what, "merge it", lambda: (
            all(run.approver.still_queued(one) for one in prs)
            and base_tip(git, pr.base) == turn.tip)):
        return None
    main = run.tick_run.main
    landing = landing_start(main, pr, [one.number for one in prs], int(run.tick_run.ap.clock()))
    end = merge_at_head(run, pr)
    if end.merged:
        _branch_delete(git, pr)
        return landing
    if not end.unanswered:
        landing_drop(main, pr.number)
    if end.refusal:
        _left_open(pr, end.refusal)
    return None


def _branch_delete(git, batch: BatchPr) -> None:
    """Deletes the branch of the merged <batch> from origin, only at the commit
    merged. One that is still there is warned of; GitHub may have deleted it
    itself."""
    branch = branch_name_batch(batch.base)
    failure = git.remote_delete_seen("origin", "refs/heads/" + branch, batch.head)
    if failure is not None and git.origin_has_branch(branch) is not False:
        warn("PR #%d: could not delete its branch %s: %s - no merge batch of %s can be built"
             " while it is there"
             % (batch.number, branch, git_push_reason(failure.stderr), batch.base))
