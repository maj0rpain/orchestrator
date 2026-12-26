"""The Merge batch module, a concept module with no noun: the commit that
combines approved PRs of one base branch, for the watcher to test and merge
together (combined), and whether one of them conflicts with a commit
(conflicts). It works on the objects of the clone the git adapter is bound to,
and changes no branch, index or file of any checkout. The callers have fetched the
base's tip and every PR's head into that clone: the Batch step module
(orch/batch_step.py), which gives the batch commit a branch, and the Queue steps
module (orch/queue_steps.py), which files the sync request for a PR that conflicts
with its base.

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
    where no PR was taken, the PRs <taken>, in the order they were merged, and those
    left out as <conflicting> with that tip or a PR taken before them."""

    commit: str
    taken: List[QueuedPr]
    conflicting: List[QueuedPr]


def combined(git, base_tip: str, prs: Iterable[QueuedPr], limit: int) -> Batch:
    """The Batch of at most <limit> of <prs>, tried in their order: each head is
    merged, by a merge commit, onto the commit <base_tip> and the PRs taken
    before it, and one that conflicts there is left out. None is drawn from <prs>
    once the batch is full. Raises GhFailed where git cannot merge one."""
    commit = base_tip
    taken: List[QueuedPr] = []
    conflicting: List[QueuedPr] = []
    for pr in prs:
        tree = _merged_tree(git, commit, pr)
        if tree is None:
            conflicting.append(pr)
            continue
        commit = _merge_commit(git, tree, commit, pr)
        taken.append(pr)
        if len(taken) == limit:
            break
    return Batch(commit, taken, conflicting)


def conflicts(git, onto: str, pr: QueuedPr) -> bool:
    """Whether <pr>'s head conflicts with the commit <onto>. Raises GhFailed where
    git cannot tell."""
    return _merged_tree(git, onto, pr) is None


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
    raise GhFailed("git could not merge PR #%d: %s" % (pr.number, git_reason(failure.stderr)))
