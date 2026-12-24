"""The Merge queue module, a concept module with no noun: the PRs holding a
merge approval, as the watcher works through them, one at a time per base
branch, oldest issue first. It holds the PR whose turn it is on each base
(queue_fronts), and what that turn comes to (turn_of): the PR waits, is merged
or is set aside. It only reads; the autopilot noun's `tick` takes the claim and
makes the writes.

A turn reads the base branch's own CI first: every check on the newest commit
whose checks have all finished, among the last BASE_COMMITS on the base's
first-parent chain. A failed one holds the whole queue, so no PR is blamed for
it. Then it reads the PR's counted checks, by `review ci`'s rule, on a head that
contains the base's tip. A PR about to be set aside is read once more under the
claim (still_queued), since it may have changed since it was judged. A git read
that fails raises GhFailed with git's reason, as the gh adapter's claim reads
do, so a failed read is one thing to the caller.
"""
from __future__ import annotations

import enum
from typing import Dict, List, NamedTuple, Sequence

from orch.ci import (FAILING_BUCKETS, VERDICT_FAILING, VERDICT_GREEN, ci_classify, ci_counted)
from orch.gh import GhFailed, label_listed
from orch.git import git_reason
from orch.merge_approval import MERGE_LABEL, QueuedPr
from orch.standing import standing_read_or_raise

# How many commits of a base branch's first-parent chain are searched for one
# whose checks have all finished.
BASE_COMMITS = 20


class Move(enum.Enum):
    """What a PR's turn comes to: it waits for a later tick, it is merged, or
    it is set aside."""
    WAIT = enum.auto()
    MERGE = enum.auto()
    SET_ASIDE = enum.auto()


class Turn(NamedTuple):
    """One PR's turn: its <move>, and why - for a wait the line to log, ""
    where it needs none."""

    move: Move
    why: str = ""


class BaseCi(NamedTuple):
    """A base branch's own CI: its <tip>; the commit <judged>, the newest
    whose checks have all finished, "" for none; the names of the <failed>
    checks there; and whether a newer commit <still_runs> some."""

    tip: str
    judged: str
    failed: List[str]
    still_runs: bool


def queue_fronts(queued: Sequence[QueuedPr]) -> List[QueuedPr]:
    """The PR whose turn it is on each base branch: the one of the oldest
    issue, passing over each whose issue waits on the human."""
    fronts: Dict[str, QueuedPr] = {}
    for pr in sorted(queued, key=lambda pr: (pr.issue, pr.number)):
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


def base_ci_read(gh, git, base: str) -> BaseCi:
    """The BaseCi of the branch <base>. Raises GhFailed on a failed read."""
    chain = base_chain(git, base, BASE_COMMITS)
    still_runs = False
    for sha in chain:
        checks = gh.commit_checks(sha)
        if any(check.bucket == "pending" for check in checks):
            still_runs = True
        elif checks:
            failed = [check.name for check in checks if check.bucket in FAILING_BUCKETS]
            return BaseCi(chain[0], sha, failed, still_runs)
    return BaseCi(chain[0], "", [], still_runs)


def turn_of(gh, git, pr: QueuedPr) -> Turn:
    """What the turn of <pr>, the front of its base's queue, comes to on this
    tick. Writes nothing; raises GhFailed on a failed read."""
    base = base_ci_read(gh, git, pr.base)
    if base.failed:
        return Turn(Move.WAIT, "the merge queue of %s waits: its CI fails at %s: %s"
                    % (pr.base, base.judged, ", ".join(base.failed)))
    compared = gh.commits_compared(base.tip, pr.head)
    if compared is None or not compared.contains:
        return Turn(Move.WAIT)
    verdict = ci_classify(ci_counted(gh, pr.number), "")
    if verdict.word == VERDICT_FAILING and not base.still_runs:
        return Turn(Move.SET_ASIDE, "its checks failed: " + ", ".join(verdict.details))
    if verdict.word != VERDICT_GREEN or gh.pr_mergeability(pr.number) == "UNKNOWN":
        return Turn(Move.WAIT)
    if base_chain(git, pr.base, 1)[0] != base.tip:
        return Turn(Move.WAIT)
    return Turn(Move.MERGE)


def still_queued(gh, pr: QueuedPr) -> bool:
    """Whether <pr> is still as it was judged: open, approved, at that head,
    its issue not waiting on the human. Raises GhFailed on a failed read."""
    now = gh.pr_for_approval(pr.number)
    return (now.state == "OPEN" and now.head_oid == pr.head
            and label_listed(now.labels, MERGE_LABEL)
            and not standing_read_or_raise(gh, pr.issue).human)
