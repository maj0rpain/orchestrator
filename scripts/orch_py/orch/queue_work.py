"""The Queue work module, a concept module with no noun: what the merge queue's steps
leave each base branch in, for the Queue status module (orch/queue_status.py), which
keeps it as the work under way. It holds the states (WorkState), in the order in which the first
that holds is the one told, what one queue part finds on one base (BaseWork), and the
reasons an approved PR waits beside that work (LeftOut).

The modules of the steps (orch/queue_steps.py, orch/merge_step.py, orch/batch_step.py)
tell the BaseWork what they leave the PR or batch that has the turn in, where they leave
it. Once the step on the base is over, BaseWork.left picks the state from that and from
what the base itself is in. Nothing here reads anything: a state rests on what the steps
read for themselves, but that a base whose CI the tick did not read counts as failing
where it was last known to, unless the tick may just have merged into it: a failure read
before that says nothing of its new tip.
"""
from __future__ import annotations

import enum
from typing import Callable, List, NamedTuple, Optional, Sequence, Tuple, Union

from orch.batch_pr import BatchedPr
from orch.merge_approval import LandedPr, QueuedPr


class WorkState(enum.Enum):
    """What the merge queue leaves a base branch in, by the word the status file has
    for it. The first of these that holds is the one told."""

    # The open batch PR is another clone's.
    OTHER_CLONE = "other-clone"
    # Origin has the batch branch with no open batch PR, and approved PRs wait.
    LEFTOVER = "leftover"
    # The base's CI is failing, its fix does not have the turn, and approved PRs wait or
    # a batch PR is open.
    HELD = "held"
    # The base has yet to settle after a merge, and approved PRs still wait.
    SETTLING = "settling"
    # A session is to resolve the conflict of the PR that has the turn alone.
    CONFLICT = "conflict"
    # The batch is given up, but GitHub did not take its comment or its close.
    GIVING_UP = "giving-up"
    # An issue of the PRs that have the turn is claimed or in a session.
    SESSION = "session"
    # The PR lacks its base's newest commit, and its sync was left to a later tick.
    SYNCING = "syncing"
    # The rerun of the batch's failed jobs is not over.
    RERUN = "rerun"
    # Checks are pending or have not reported, GitHub has yet to compute whether the PR
    # can be merged, or a failure does not count yet.
    CI = "ci"
    # The checks are green, and the merge was left to a later tick, had no answer or is
    # not shown by GitHub yet.
    MERGING = "merging"
    # The base has suspects, and the next half of them is not open yet.
    SPLITTING = "splitting"


ORDER = list(WorkState)


class LeftOut(enum.Enum):
    """Why an approved PR waits beside the work under way on its base branch, by the word
    the status file has for it. A conflict with the base goes first, then the split. The
    others are of an open merge batch, as it was when that was built."""

    # It conflicts with its base's newest commit, with no session at that, or with one.
    BASE_CONFLICT = "base-conflict"
    CONFLICT_IN_SESSION = "conflict-in-session"
    # A failed batch of the base is being split, and the PRs under test go first.
    SPLIT = "split"
    # It conflicts with a PR of the batch.
    BATCH_CONFLICT = "batch-conflict"
    # Its own checks have failed, are still running, or are missing at its approved head.
    CHECKS_FAILED = "checks-failed"
    CHECKS_RUNNING = "checks-running"
    NO_CHECKS = "no-checks"
    # It changes workflow files.
    WORKFLOWS = "workflows"
    # The batch holds as many PRs as it may.
    FULL = "batch-full"
    # Its issue is claimed, in a session or asked for one.
    SESSION = "session"
    # A read of it failed.
    UNREAD = "unread"
    # Its base branch has its head, and GitHub has yet to show it as merged.
    LANDED = "landed"
    # It was approved after the batch was built.
    LATER = "approved-later"


class WorkPr(NamedTuple):
    """One PR of the work under way: the <issue> of its flow and its <number>."""

    issue: int
    number: int


class Subject(NamedTuple):
    """What a state is of: the <prs> held, in the number <batch_pr> of their batch PR,
    None for no batch PR. With neither it is of the base branch itself."""

    batch_pr: Optional[int] = None
    prs: Tuple[WorkPr, ...] = ()

    def all_leave(self, leaves: Callable[[int, int], bool]) -> bool:
        """Whether each of its PRs, of which there are some, <leaves>, asked with the
        issue and the number."""
        return bool(self.prs) and all(leaves(pr.issue, pr.number) for pr in self.prs)


THE_BASE = Subject()


class Work(NamedTuple):
    """The work under way on a base branch: its <state> and the <subject> of that."""

    state: WorkState
    subject: Subject


def subject_of(prs: Sequence[Union[QueuedPr, BatchedPr, LandedPr]],
               batch_pr: Optional[int] = None) -> Subject:
    """The Subject of <prs>, in the batch PR #<batch_pr>, None for none."""
    return Subject(batch_pr, tuple(WorkPr(pr.issue, pr.number) for pr in prs))


class BaseWork:
    """What one queue part finds on one base branch, as its steps tell it."""

    def __init__(self) -> None:
        # Whether a failed read, a GitHub pause or a push of the batch branch with no answer
        # ended the step before it was judged.
        self.unjudged = False
        # Whether the watcher has just merged into the base.
        self.merged = False
        self._settling = False
        self._batch: Optional[Subject] = None
        self._turn: Optional[Work] = None
        self._fix_has_turn = False
        self._landed: List[Subject] = []

    # --- what the steps tell ---

    def batch_open(self, number: int, prs: Sequence[Union[QueuedPr, BatchedPr]]) -> None:
        """The batch PR #<number> of the base is open, and holds <prs>."""
        self._batch = subject_of(prs, number)

    def batch_gone(self) -> None:
        """No batch PR of the base is open."""
        self._batch = None
        self._turn_is(None)

    def batch_of_another_clone(self, number: int) -> None:
        """The open batch PR of the base, #<number>, is another clone's."""
        self._turn_is(Work(WorkState.OTHER_CLONE, Subject(number)))

    def batch_in(self, state: WorkState) -> None:
        """The open batch is left in <state>."""
        self._turn_is(Work(state, self._batch or THE_BASE))

    def prs_in(self, state: WorkState, prs: Sequence[Union[QueuedPr, BatchedPr]],
               batch_pr: Optional[int] = None, fix: bool = False) -> None:
        """<prs>, which have the turn, in the batch PR #<batch_pr>, None for none, are
        left in <state>. <fix> says that it is the turn of the fix of the base's
        breakage."""
        self._turn_is(Work(state, subject_of(prs, batch_pr)), fix)

    def branch_left_over(self) -> None:
        """Origin has the batch branch of the base with no open batch PR."""
        self._turn_is(Work(WorkState.LEFTOVER, THE_BASE))

    def _turn_is(self, turn: Optional[Work], fix: bool = False) -> None:
        self._turn, self._fix_has_turn = turn, fix

    def landed(self, subject: Subject) -> None:
        """The base has the batch or the one PR that <subject> holds, and GitHub has yet
        to show a PR of it as merged."""
        self._landed.append(subject)

    def merged_into(self) -> None:
        """The watcher merged into the base, which has to settle from now on."""
        self.merged = self._settling = True

    def unsettled(self) -> None:
        """The base has yet to settle after a merge."""
        self._settling = True

    def not_judged(self) -> None:
        """A failed read, a GitHub pause or a push of the batch branch with no answer ended
        the step before it was judged."""
        self.unjudged = True

    def prs_leave(self, leaves: Callable[[int, int], bool]) -> None:
        """Each PR that <leaves>, asked with its issue and its number, was merged or set
        aside. A turn or a batch with none left is over."""
        if self._turn is not None and self._turn.subject.all_leave(leaves):
            self._turn_is(None)
        if self._batch is not None and self._batch.all_leave(leaves):
            self._batch = None
        self._landed = [subject for subject in self._landed if not subject.all_leave(leaves)]

    # --- what comes of it ---

    def left(self, waiting: bool, failing: bool, splitting: bool) -> Optional[Work]:
        """The first state that holds as the step ends, with its subject; None where
        none does. <waiting> says that approved PRs wait for the base, <failing> that
        its CI fails as far as is known, and <splitting> that it has suspects."""
        of_batch = self._batch or THE_BASE
        holding: List[Work] = []
        if self._turn is not None and (waiting or self._turn.state is not WorkState.LEFTOVER):
            holding.append(self._turn)
        if failing and (waiting or self._batch is not None) and not self._fix_has_turn:
            holding.append(Work(WorkState.HELD, of_batch))
        if self._settling and waiting:
            holding.append(Work(WorkState.SETTLING, of_batch))
        if self._landed:
            # An item is of a batch or of one PR, so the first told stands for them all.
            holding.append(Work(WorkState.MERGING, self._landed[0]))
        if splitting:
            holding.append(Work(WorkState.SPLITTING, of_batch))
        return min(holding, key=lambda work: ORDER.index(work.state), default=None)
