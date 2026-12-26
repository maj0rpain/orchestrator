"""The Merge queue module, a concept module with no noun: the PRs holding a
merge approval, as the watcher works through them per base branch, in merge
batches or one at a time. It holds the order of each base's PRs (queue_order),
and what the turn of a PR, one of them or a batch PR, comes to (turn_of): the PR
waits, is synced with its base, is merged or is set aside. It only reads; the
Queue steps module (orch/queue_steps.py) chooses whose turn it is, and the Merge
step and Batch step modules (orch/merge_step.py, orch/batch_step.py) take the
claims and make the writes.

The order is found afresh each time, with no record of an earlier one: a PR up
to date with its base goes before the others, so that its CI run is used, and
the oldest issue's first between equals (Place).

A turn reads the base branch's own CI first, from the Base CI module
(orch/base_ci.py). A failed check there holds the whole queue, so no PR is
blamed for it. Only the fix, the PR that repairs that base breakage, is not
held: it goes first, and its base's CI is left out of account.
A PR whose head is in the base already is left alone, since GitHub has yet to show
it as merged. One whose head lacks the base's tip is synced first
(orch/merge_sync.py). Then it reads the PR's counted checks, by `review ci`'s
rule, on a head that contains that tip, and whether the base's protection blocks its merge. A wait on
such a PR has a limit, after which it is set aside: the caller times it
(orch/merge_wait.py). A turn that ends in a write is judged before the claim is
taken, so under the claim the caller judges it again and acts only on the same
Turn, reads the PR once more just before the write (Approver.still_queued, in
orch/merge_approval.py), and before a merge the base's tip last of all
(base_tip, in orch/base_ci.py). A git read that fails raises GhFailed with git's
reason, as the gh adapter's claim reads do, so a failed read is one thing to the
caller.
"""
from __future__ import annotations

import enum
from typing import Callable, Dict, List, NamedTuple, Optional, Sequence, Tuple, Union

from orch.base_ci import BaseReadings
from orch.batch_pr import BatchPr
from orch.ci import (PENDING_BUCKETS, VERDICT_FAILING, VERDICT_NONE, VERDICT_PENDING, checks_in,
                     ci_classify, ci_counted)
from orch.gh import GhFailed
from orch.markdown import code_span
from orch.merge_approval import QueuedPr

# The longest a PR up to date with its base is waited for, in seconds, but for
# one with no checks, and the longest its syncs may fail to reach origin;
# and that limit as a stop comment words it.
WAIT_MAX = 3600
WAIT_MAX_WORDS = "an hour"
WAITED_OUT = WAIT_MAX_WORDS + " after it was up to date with its base, "
NO_CHECKS = ("it has no checks, and the merge queue needs CI: it merges only what CI has"
             " tested")
LANDED = ("the merge queue of %s waits: it has the head of PR #%d, which GitHub does not show as"
          " merged yet")
PROTECTED = ("the protection of %s blocks its merge, such as over a missing review or a required"
             " check that has not reported")


class Move(enum.Enum):
    """What a PR's turn comes to: it waits for a later tick, it waits for a
    limited time and is then set aside, it is synced with its base, it is
    merged, or it is set aside."""
    WAIT = enum.auto()
    WAIT_LIMITED = enum.auto()
    SYNC = enum.auto()
    MERGE = enum.auto()
    SET_ASIDE = enum.auto()


class Turn(NamedTuple):
    """One PR's turn: its <move>, and why - for a wait the line to log, and
    for a limited one why the PR is set aside once it has lasted <limit>
    seconds, and whether it is a wait on the PR's <own> CI or mergeability
    alone, which a look at the PR between two ticks can find over. <barred> says
    that <why> is what the repo does to the PR and not what its checks found, so
    that another PR would fare no better, and <landed> that the PR waits for no more
    than GitHub to show it as merged. For a merge, <tip> is the base's tip that
    the PR was tested on. Where the PR's checks decide it by having failed or not
    finished, <ci> is VERDICT_FAILING or VERDICT_PENDING, and <failed> names those
    that failed, as GitHub does. <why>, but for a wait's line to log, goes into a
    comment, so it holds each name others chose as a code span."""

    move: Move
    why: str = ""
    limit: float = 0
    own: bool = False
    barred: bool = False
    landed: bool = False
    tip: str = ""
    ci: str = ""
    failed: Tuple[str, ...] = ()

    @property
    def failure(self) -> bool:
        """Whether the PR, where it is not merged, has failed its tests."""
        return bool(self.ci)


class Place(enum.IntEnum):
    """Where a PR stands in the queue of its base branch, the first to go
    first: the fix of a failing base, a PR up to date with its base, one
    whose sync is going on, and any other."""
    FIX = enum.auto()
    UP_TO_DATE = enum.auto()
    SYNCING = enum.auto()
    BEHIND = enum.auto()


class Placed(NamedTuple):
    """One PR of the merge queue at its <place> in its base's queue."""

    place: Place
    pr: QueuedPr


def queue_order(git, bases: BaseReadings, queued: Sequence[QueuedPr],
                goes_first: Callable[[QueuedPr], bool]) -> Dict[str, List[Placed]]:
    """The queue of each base branch in its order: by Place, then the oldest
    issue's first, passing over each PR whose issue waits on the human.
    <goes_first> picks the fix of a failing base. Whether a PR is up to date is
    read from the clone by <git>, on the tips <bases> knows, with no
    GitHub call; one whose head the clone does not hold counts as not up to
    date, which only affects the order, since turn_of judges it afresh."""
    candidates = [pr for pr in queued if not pr.human]
    tips = {base: known_tip(bases, base) for base in {pr.base for pr in candidates}}

    def place_of(pr: QueuedPr) -> Place:
        if goes_first(pr):
            return Place.FIX
        tip = tips[pr.base]
        if tip is not None and git.ancestry(tip, pr.head):
            return Place.UP_TO_DATE
        return Place.SYNCING if pr.syncing else Place.BEHIND

    queues: Dict[str, List[Placed]] = {}
    for placed in sorted((Placed(place_of(pr), pr) for pr in candidates),
                         key=lambda placed: (placed.place, placed.pr.issue, placed.pr.number)):
        queues.setdefault(placed.pr.base, []).append(placed)
    return queues


def known_tip(bases: BaseReadings, base: str) -> Optional[str]:
    """The tip of the branch <base> by <bases>, None where git cannot read
    it."""
    try:
        return bases.tip(base)
    except GhFailed:
        # The turn reads the base afresh, and warns where that fails too.
        return None


def known_tip_holds(git, tip: Optional[str], sha: str) -> bool:
    """Whether <tip>, a base branch's as known_tip answers it, has the commit <sha>:
    a tip that could not be read has none. It is given the tip, so that a caller with
    many PRs into one base reads that once."""
    return tip is not None and git.is_ancestor(sha, tip)


def _check_spans(names: Sequence[str]) -> str:
    """The check <names> for a comment, each a code span of its own, and a
    blank one, which no code span can show, said in words."""
    return ", ".join(code_span(name) if name.strip() else "one with no name" for name in names)


def turn_of(gh, bases: BaseReadings, pr: Union[QueuedPr, BatchPr], grace: float,
            fix: bool, failure_waits_for_pending: bool = False) -> Turn:
    """What the turn of <pr>, one of its base's queue or a batch PR, comes to on this
    tick, its base read afresh through <bases>, <grace> the seconds a PR with
    no checks is waited for. For the <fix> of its base's breakage that base
    counts as green. With <failure_waits_for_pending>, as for a batch PR, a failed
    check counts only once none of the PR's counted checks is pending. Writes
    nothing; raises GhFailed on a failed read."""
    base = bases.read(pr.base)
    if base.failed and not fix:
        return Turn(Move.WAIT, "the merge queue of %s waits: its CI fails at %s: %s"
                    % (pr.base, base.judged, ", ".join(base.failed)))
    if bases.holds(pr.base, pr.head):
        return Turn(Move.WAIT, LANDED % (pr.base, pr.number), landed=True)
    compared = gh.commits_compared(base.tip, pr.head)
    # Commits GitHub cannot compare are the sync's to judge.
    if compared is None or not compared.contains:
        return Turn(Move.SYNC)
    checks = ci_counted(gh, pr.number)
    verdict = ci_classify(checks, "")
    if verdict.word == VERDICT_NONE:
        return Turn(Move.WAIT_LIMITED, NO_CHECKS, grace, own=True, barred=True)
    failed = verdict.details
    pending = checks_in(checks, PENDING_BUCKETS)
    if verdict.word == VERDICT_PENDING or (failure_waits_for_pending and pending):
        why = WAITED_OUT + "checks are still pending: " + _check_spans(pending)
        if failed:
            why += ", and others failed: " + _check_spans(failed)
        return Turn(Move.WAIT_LIMITED, why, WAIT_MAX, own=True, ci=VERDICT_PENDING,
                    failed=failed)
    if verdict.word == VERDICT_FAILING:
        why = "its checks failed: " + _check_spans(failed)
        if base.still_runs and not fix:
            return Turn(Move.WAIT_LIMITED, why, WAIT_MAX, ci=VERDICT_FAILING,
                        failed=failed)
        return Turn(Move.SET_ASIDE, why, ci=VERDICT_FAILING, failed=failed)
    mergeability = gh.pr_mergeability(pr.number)
    if not mergeability.computed:
        return Turn(Move.WAIT_LIMITED,
                    WAITED_OUT + "GitHub has still not computed whether it can be merged", WAIT_MAX,
                    own=True, barred=True)
    # GitHub would not refuse this merge to an admin the protection exempts.
    if mergeability.blocked:
        return Turn(Move.SET_ASIDE, PROTECTED % code_span(pr.base), barred=True)
    return Turn(Move.MERGE, tip=base.tip)
