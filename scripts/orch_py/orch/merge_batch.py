"""The Merge batch module, a concept module with no noun: the commit that
combines approved PRs of one base branch, for the watcher to test and merge
together, with why each PR it does not take is left out (combined), and whether
one of them conflicts with a commit (conflicts). It works on the objects of the
clone the git adapter is bound to, and changes no branch, index or file of any
checkout. Its callers see to it that the base's tip is in that clone from the start,
and each PR's head by the time it is merged: the Batch step module
(orch/batch_step.py), which gives the batch commit a branch, fetches a head before it
answers that the PR may join, and the Queue steps module (orch/queue_steps.py), which
files the sync request for a PR that conflicts with its base, has the head before it
asks.

A git call that fails raises GhFailed with git's reason, as the merge queue's
other git reads do (orch/merge_queue.py), so it is never taken for a conflict.
"""
from __future__ import annotations

from typing import Callable, Dict, List, NamedTuple, NoReturn, Optional, Sequence

from orch.gh import GhFailed
from orch.git import GitFailure, git_reason
from orch.merge_approval import QueuedPr
from orch.queue_work import LeftOut


class Batch(NamedTuple):
    """PRs combined on their base's tip: the batch <commit>, the tip itself
    where no PR was taken, the PRs <taken>, in the order they were merged, and why
    each of the others is <left_out>, by number."""

    commit: str
    taken: List[QueuedPr]
    left_out: Dict[int, LeftOut]


def combined(git, base_tip: str, prs: Sequence[QueuedPr],
             why_left_out: Callable[[QueuedPr], Optional[LeftOut]], limit: int) -> Batch:
    """The Batch of at most <limit> of <prs>, tried in their order: each head is
    merged, by a merge commit, onto the commit <base_tip> and the PRs taken
    before it. One is left out where <why_left_out> gives a reason, None where the
    PR may join, its head then being in the clone, or where it conflicts there. Once
    the batch is full each PR after it is left out as FULL, and <why_left_out>, which
    may read GitHub and fetch, is not called for it. Raises GhFailed where git cannot
    merge one."""
    commit = base_tip
    taken: List[QueuedPr] = []
    left_out: Dict[int, LeftOut] = {}
    for pr in prs:
        why = LeftOut.FULL if len(taken) == limit else why_left_out(pr)
        if why is not None:
            left_out[pr.number] = why
            continue
        tree = _merged_tree(git, commit, pr)
        if tree is None:
            left_out[pr.number] = LeftOut.BATCH_CONFLICT
            continue
        commit = _merge_commit(git, tree, commit, pr)
        taken.append(pr)
    return Batch(commit, taken, left_out)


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
