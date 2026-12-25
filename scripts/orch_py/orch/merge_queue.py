"""The Merge queue module, a concept module with no noun: the PRs holding a
merge approval, as the watcher works through them, one at a time per base
branch, oldest issue first. It holds the PR whose turn it is on each base
(queue_fronts), and what that turn comes to (turn_of): the PR waits, is synced
with its base, is merged or is set aside. It only reads; the autopilot noun's
`tick` takes the claim and makes the writes.

A turn reads the base branch's own CI first: every check on the newest commit
whose checks have all finished, among the last BASE_COMMITS on the base's
first-parent chain. A failed one holds the whole queue, so no PR is blamed for
it. Only the fix, the PR that repairs that base breakage, is not held: it goes
first, and its base's CI is left out of account. A newer commit that is being
rerun is judged instead, and counts as failing until the rerun has finished: an
older green commit says nothing of it.
The watch over the bases (orch/base_breakage.py), sync detection and pickup
judge by that CI too, and share the tick's newest reading of it (BaseReadings).
A PR whose head lacks the base's tip is synced first (orch/merge_sync.py). Then
it reads the PR's counted checks, by `review ci`'s rule, on a head that
contains that tip, and whether the base's protection blocks its merge. A wait on
such a PR has a limit, after which it is set aside: the caller times it
(orch/merge_wait.py). A turn that ends in a write is judged before the claim is
taken, so under the claim the caller judges it again and acts only on the same
Turn, reads the PR once more just before the write (still_queued), and before a
merge the base's tip last of all (base_tip). A git read that fails raises
GhFailed with git's reason, as the gh adapter's claim reads do, so a failed
read is one thing to the caller.
"""
from __future__ import annotations

import enum
from typing import Callable, Dict, List, NamedTuple, Optional, Sequence, Union

from orch.ci import (FAILING_BUCKETS, PENDING_BUCKETS, VERDICT_FAILING, VERDICT_NONE,
                     VERDICT_PENDING, checks_in, ci_classify, ci_counted)
from orch.gh import CommitCheck, GhFailed, label_listed
from orch.git import git_reason
from orch.merge_approval import MERGE_LABEL, Approver, QueuedPr, state_refusal
from orch.standing import standing_read_or_raise

# How many commits of a base branch's first-parent chain are searched for one
# whose checks have all finished, or that is being rerun.
BASE_COMMITS = 20

# The longest a PR up to date with its base is waited for, in seconds, but for
# one with no checks, and the longest its syncs may fail to reach origin;
# and that limit as a stop comment words it.
WAIT_MAX = 3600
WAIT_MAX_WORDS = "an hour"
WAITED_OUT = WAIT_MAX_WORDS + " after it was up to date with its base, "
NO_CHECKS = ("it has no checks, and the merge queue needs CI: it merges only what CI has"
             " tested")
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
    seconds. For a merge, <tip> is the base's tip that the PR was tested
    on."""

    move: Move
    why: str = ""
    limit: float = 0
    tip: str = ""


class BaseCommits:
    """The newest commits of a base branch's first-parent chain, <shas>, its
    tip first, and each one's checks, read from GitHub when first asked for
    and kept, so that every judgement made of them rests on one reading."""

    def __init__(self, gh, shas: Sequence[str]) -> None:
        self.shas = list(shas)
        self._gh = gh
        self._checks: Dict[str, List[CommitCheck]] = {}

    def checks(self, sha: str) -> List[CommitCheck]:
        """The checks of the commit <sha>. Raises GhFailed on a failed
        read."""
        if sha not in self._checks:
            self._checks[sha] = self._gh.commit_checks(sha)
        return self._checks[sha]


class BaseCi(NamedTuple):
    """A base branch's own CI: its newest <commits>; the one <judged>, the
    newest whose checks have all finished or that is being rerun, "" for none;
    the names of the <failed> checks there, those being rerun among them; and
    whether a newer commit <still_runs> some."""

    commits: BaseCommits
    judged: str
    failed: List[str]
    still_runs: bool

    @property
    def tip(self) -> str:
        """The base's tip."""
        return self.commits.shas[0]

    @property
    def runs_none(self) -> bool:
        """Whether none of the base's newest commits has a check."""
        return not self.judged and not self.still_runs


def queue_fronts(queued: Sequence[QueuedPr],
                 goes_first: Callable[[QueuedPr], bool]) -> List[QueuedPr]:
    """The PR whose turn it is on each base branch: the one of the oldest
    issue, those that <goes_first> picks before the others, passing over each
    whose issue waits on the human."""
    fronts: Dict[str, QueuedPr] = {}
    for pr in sorted(queued, key=lambda pr: (not goes_first(pr), pr.issue, pr.number)):
        if not pr.human:
            fronts.setdefault(pr.base, pr)
    return list(fronts.values())


def base_chain(git, base: str, count: int) -> List[str]:
    """The newest <count> commits of the branch <base>'s first-parent chain
    on origin, fetched now, its tip first. Raises GhFailed where git cannot
    read them."""
    failure = git.fetch_branch(base)
    if failure is not None:
        raise GhFailed("could not fetch %s: %s" % (base, git_reason(failure.stderr)))
    chain = git.first_parent_commits("refs/remotes/origin/" + base, count)
    if not chain:
        raise GhFailed("git could not list the commits of " + base)
    return chain


def base_tip(git, base: str) -> str:
    """The tip of the branch <base> on origin, fetched now. Raises GhFailed
    where git cannot read it."""
    return base_chain(git, base, 1)[0]


def was_rerun(check: CommitCheck) -> bool:
    """Whether the Actions run behind <check> was rerun, whoever asked for it."""
    return check.attempt is not None and check.attempt > 1


def being_rerun(check: CommitCheck) -> bool:
    """Whether <check> is unfinished in an Actions run that was rerun."""
    return check.bucket in PENDING_BUCKETS and was_rerun(check)


def failed_checks(checks: Sequence[CommitCheck]) -> Optional[List[CommitCheck]]:
    """The failed ones of a base commit's <checks>, those being rerun among
    them, none where it is green; None where it cannot be judged: it has no
    checks, or it still runs some and is not being rerun."""
    rerunning = any(map(being_rerun, checks))
    if not checks or (checks_in(checks, PENDING_BUCKETS) and not rerunning):
        return None
    return [check for check in checks if being_rerun(check) or check.bucket in FAILING_BUCKETS]


def base_ci_read(gh, git, base: str) -> BaseCi:
    """The BaseCi of the branch <base>. Raises GhFailed on a failed read."""
    commits = BaseCommits(gh, base_chain(git, base, BASE_COMMITS))
    still_runs = False
    for sha in commits.shas:
        checks = commits.checks(sha)
        failed = failed_checks(checks)
        if failed is not None:
            return BaseCi(commits, sha, [check.name for check in failed], still_runs)
        if checks:
            still_runs = True
    return BaseCi(commits, "", [], still_runs)


class BaseReadings:
    """One tick's newest reading of each base branch's CI (base_ci_read),
    through the gh adapter <gh> and the git adapter <git>: the watch over the
    bases reads first, the merge queue reads afresh, and sync detection and
    pickup take over what they read. A
    failed read is kept too, so no base is read again for each PR into it."""

    def __init__(self, gh, git) -> None:
        self._gh = gh
        self._git = git
        self._newest: Dict[str, Union[BaseCi, GhFailed]] = {}

    def read(self, base: str) -> BaseCi:
        """The BaseCi of the branch <base>, read now. Raises GhFailed on a
        failed read."""
        try:
            reading = base_ci_read(self._gh, self._git, base)
        except GhFailed as failed:
            self._newest[base] = failed
            raise
        self._newest[base] = reading
        return reading

    def newest(self, base: str) -> BaseCi:
        """The newest BaseCi of the branch <base>, read now where this tick
        holds none. Raises GhFailed where that read failed."""
        reading = self._newest.get(base)
        if reading is None:
            return self.read(base)
        if isinstance(reading, GhFailed):
            raise reading
        return reading

    def tip_moved(self, base: str) -> None:
        """Drops the reading of the branch <base>, which the tick may just
        have merged into."""
        self._newest.pop(base, None)


def turn_of(gh, bases: BaseReadings, pr: QueuedPr, grace: float, fix: bool) -> Turn:
    """What the turn of <pr>, the front of its base's queue, comes to on this
    tick, its base read afresh through <bases>, <grace> the seconds a PR with
    no checks is waited for. For the <fix> of its base's breakage that base
    counts as green. Writes nothing; raises GhFailed on a failed read."""
    base = bases.read(pr.base)
    if base.failed and not fix:
        return Turn(Move.WAIT, "the merge queue of %s waits: its CI fails at %s: %s"
                    % (pr.base, base.judged, ", ".join(base.failed)))
    compared = gh.commits_compared(base.tip, pr.head)
    # Commits GitHub cannot compare are the sync's to judge.
    if compared is None or not compared.contains:
        return Turn(Move.SYNC)
    checks = ci_counted(gh, pr.number)
    verdict = ci_classify(checks, "")
    if verdict.word == VERDICT_NONE:
        return Turn(Move.WAIT_LIMITED, NO_CHECKS, grace)
    if verdict.word == VERDICT_PENDING:
        pending = ", ".join(checks_in(checks, PENDING_BUCKETS))
        return Turn(Move.WAIT_LIMITED, WAITED_OUT + "checks are still pending: " + pending,
                    WAIT_MAX)
    if verdict.word == VERDICT_FAILING:
        why = "its checks failed: " + ", ".join(verdict.details)
        if base.still_runs and not fix:
            return Turn(Move.WAIT_LIMITED, why, WAIT_MAX)
        return Turn(Move.SET_ASIDE, why)
    mergeability = gh.pr_mergeability(pr.number)
    if not mergeability.computed:
        return Turn(Move.WAIT_LIMITED,
                    WAITED_OUT + "GitHub has still not computed whether it can be merged", WAIT_MAX)
    # GitHub would not refuse this merge to an admin the protection exempts.
    if mergeability.blocked:
        return Turn(Move.SET_ASIDE, PROTECTED % pr.base)
    return Turn(Move.MERGE, tip=base.tip)


def still_queued(gh, approver: Approver, pr: QueuedPr) -> bool:
    """Whether <pr>, the front of its base's queue, is still as it was judged:
    at that head and into that base, its approval, as <approver> finds it,
    still counting there, and its issue neither waiting on the human nor
    running nor asked for a sync. The caller holds the issue's claim, so no
    other watcher does. Raises GhFailed on a failed read."""
    current = gh.pr_for_approval(pr.number)
    if (current.head_oid != pr.head or current.base != pr.base
            or not label_listed(current.labels, MERGE_LABEL)):
        return False
    # The record is read last, as Approver.tend does: a sync session that
    # ended before the issue was read is done with it.
    standing = standing_read_or_raise(gh, pr.issue)
    if state_refusal(standing, current) or standing.human or standing.running or standing.sync:
        return False
    approved, _ = approver.label_judged(pr.number, pr.head)
    return approved
