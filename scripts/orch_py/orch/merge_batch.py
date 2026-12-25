"""The Merge batch module, a concept module with no noun: the commit that
combines approved PRs of one base branch, for the watcher to test and merge
together (combined). It works on the objects of the clone the git adapter is
bound to, and changes no branch, index or file of any checkout. The caller, the Batch
step module (orch/batch_step.py), has fetched the base's tip and every PR's head
into that clone, and gives the batch commit a branch.

A git call that fails raises GhFailed with git's reason, as the merge queue's
other git reads do (orch/merge_queue.py), so it is never taken for a conflict.
"""
from __future__ import annotations

from typing import Iterable, List, NamedTuple, NoReturn, Optional

from orch.gh import GhFailed
from orch.git import GitFailure, git_reason
from orch.merge_approval import QueuedPr


class Batch(NamedTuple):
    """PRs combined on their base's tip: the batch <commit>, the tip itself
    where no PR was taken; the PRs <taken>, in the order they were merged; and
    those left out, <conflicting_with_base>, whose head conflicts with that tip,
    and <conflicting_with_taken>, whose head conflicts only with PRs taken before
    it. A PR in none of the three was not tried, the batch being full."""

    commit: str
    taken: List[QueuedPr]
    conflicting_with_base: List[QueuedPr]
    conflicting_with_taken: List[QueuedPr]


def combined(git, base_tip: str, prs: Iterable[QueuedPr], limit: int) -> Batch:
    """The Batch of at most <limit> of <prs>, tried in their order: each head is
    merged, by a merge commit, onto the commit <base_tip> and the PRs taken
    before it. None is drawn from <prs> once the batch is full. Raises GhFailed
    where git cannot merge one."""
    commit = base_tip
    taken: List[QueuedPr] = []
    conflicting_with_base: List[QueuedPr] = []
    conflicting_with_taken: List[QueuedPr] = []
    for pr in prs:
        tree = _merged_tree(git, commit, pr)
        if tree is not None:
            commit = _merge_commit(git, tree, commit, pr)
            taken.append(pr)
            if len(taken) == limit:
                break
        elif _merged_tree(git, base_tip, pr) is None:
            conflicting_with_base.append(pr)
        else:
            conflicting_with_taken.append(pr)
    return Batch(commit, taken, conflicting_with_base, conflicting_with_taken)


def _merged_tree(git, onto: str, pr: QueuedPr) -> Optional[str]:
    """The tree of <pr>'s head merged onto the commit <onto>, None where the two
    conflict."""
    tree = git.merge_tree(onto, pr.head)
    if isinstance(tree, GitFailure):
        _refuse(pr, tree)
    return tree


def _merge_commit(git, tree: str, onto: str, pr: QueuedPr) -> str:
    """The commit of <tree> that merges <pr>'s head onto the commit <onto>."""
    commit = git.merge_commit(tree, onto, pr.head, "Merge PR #%d into a merge batch" % pr.number)
    if isinstance(commit, GitFailure):
        _refuse(pr, commit)
    return commit


def _refuse(pr: QueuedPr, failure: GitFailure) -> NoReturn:
    raise GhFailed("git could not merge PR #%d into a merge batch: %s"
                   % (pr.number, git_reason(failure.stderr)))
