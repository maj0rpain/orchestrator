"""The Base breakage module, a concept module with no noun: what a failing base
branch asks of the watcher, which reruns its failed checks once per failing
stretch - the Actions runs still to be rerun, and on which commit
(reruns_due). It only reads; the autopilot noun's `tick` asks for the reruns.

Whether a rerun has happened is read from GitHub alone, from the attempt number
of the Actions run behind a check: above 1 once the run was rerun, whoever asked
for it. A failed read raises GhFailed.
"""
from __future__ import annotations

from typing import Iterator, List, NamedTuple

from orch.ci import linked_run
from orch.merge_queue import BaseCi, BaseCommits, failed_checks, was_rerun


class DueReruns(NamedTuple):
    """The Actions runs whose failed jobs are to be rerun, <runs>, each once,
    and the base <commit> they ran on."""

    commit: str
    runs: List[int]


def failing_stretch(commits: BaseCommits) -> Iterator[str]:
    """The failing commits among <commits> since the last green one, newest
    first. One that cannot be judged yet, or that has no checks, is passed
    over. Raises GhFailed on a failed read."""
    for sha in commits.shas:
        failed = failed_checks(commits.checks(sha))
        if failed is None:
            continue
        if not failed:
            return
        yield sha


def rerun_commit(base: BaseCi) -> str:
    """The commit of the failing <base>'s failing stretch that the stretch's one
    rerun is on: the newest with an Actions run that was rerun, else the newest
    failing one. Raises GhFailed on a failed read."""
    for sha in failing_stretch(base.commits):
        if any(map(was_rerun, base.commits.checks(sha))):
            return sha
    return base.judged


def reruns_due(base: BaseCi) -> DueReruns:
    """The DueReruns of <base>: every Actions run behind a failed check of its
    rerun_commit that is still at its first attempt; none where it is not
    failing. Raises GhFailed on a failed read."""
    if not base.failed:
        return DueReruns(base.judged, [])
    commit = rerun_commit(base)
    runs: List[int] = []
    for check in failed_checks(base.commits.checks(commit)) or []:
        run = linked_run(check.link)
        if run and not was_rerun(check) and int(run) not in runs:
            runs.append(int(run))
    return DueReruns(commit, runs)
