"""The Base breakage module, a concept module with no noun: what a failing base
branch asks of the watcher. It reruns the failed checks once per failing stretch
- on which commit, and which Actions runs are still to be rerun (failing_commit,
FailingCommit.reruns_due) - and holds the base for broken once no such rerun is
still running and a check there still fails (rerun_results). It only reads; the
autopilot noun's `tick` asks for the reruns and files the issue, which the
Breakage issue module writes (orch/breakage_issue.py).

Whether a rerun has happened is read from GitHub alone, from the attempt number
of the Actions run behind a check: above 1 once the run was rerun, whoever asked
for it. A failed read raises GhFailed.
"""
from __future__ import annotations

from typing import Dict, Iterator, List, Mapping, NamedTuple, Optional

from orch.autopilot_session import iso_epoch
from orch.ci import linked_run
from orch.gh import CommitCheck, GhFailed, refusal_reason
from orch.markdown import code_span
from orch.merge_queue import BaseCi, BaseCommits, being_rerun, failed_checks, was_rerun

# How long after its start a rerun counts as still running, in seconds, and that
# limit in words.
RERUN_MAX = 3600
RERUN_MAX_WORDS = "an hour"


class FailingCommit(NamedTuple):
    """The base commit <sha> that a failing stretch's one rerun is on, and its
    failed <checks>, those being rerun among them."""

    sha: str
    checks: List[CommitCheck]

    def runs(self) -> Dict[int, List[CommitCheck]]:
        """Each Actions run behind a failed check, with its failed checks."""
        behind: Dict[int, List[CommitCheck]] = {}
        for check in self.checks:
            run = linked_run(check.link)
            if run:
                behind.setdefault(int(run), []).append(check)
        return behind

    def reruns_due(self) -> List[int]:
        """The Actions runs behind a failed check that are still at their first
        attempt."""
        return [run for run, checks in self.runs().items() if not any(map(was_rerun, checks))]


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


def newest_green(commits: BaseCommits, after: str = "") -> str:
    """The newest green commit among <commits>, "" for none; with <after>, only
    one newer than that commit counts. Raises GhFailed on a failed read."""
    for sha in commits.shas:
        if sha == after:
            break
        if failed_checks(commits.checks(sha)) == []:
            return sha
    return ""


def failing_commit(base: BaseCi) -> FailingCommit:
    """The FailingCommit of the failing <base>: the newest of its failing
    stretch with an Actions run that was rerun, else the newest failing one.
    Raises GhFailed on a failed read."""
    commit = base.judged
    for sha in failing_stretch(base.commits):
        if any(map(was_rerun, base.commits.checks(sha))):
            commit = sha
            break
    return FailingCommit(commit, failed_checks(base.commits.checks(commit)) or [])


def unfinished_result(gh, run: int, now: float) -> str:
    """What the unfinished rerun of Actions run <run> came to at <now>, epoch
    seconds: "" while it is still running, which it counts as for RERUN_MAX
    seconds. Raises GhFailed where GitHub does not answer when it started."""
    try:
        started = iso_epoch(gh.run_started_at(run))
    except GhFailed as failed:
        return ("The rerun of Actions run %d has no result: GitHub refused to say when it started:"
                " %s" % (run, code_span(refusal_reason(failed))))
    if now - started < RERUN_MAX:
        return ""
    return "The rerun of Actions run %d did not finish within %s." % (run, RERUN_MAX_WORDS)


def rerun_results(gh, failing: FailingCommit, refused: Mapping[int, str],
                  now: float) -> Optional[List[str]]:
    """What the one rerun of the checks of <failing> came to at <now>, epoch
    seconds, a sentence for each Actions run and for each check outside
    Actions, once every run was rerun or is one of those <refused>, by
    GitHub's reason; None while a rerun is still running. Raises GhFailed on a
    failed read."""
    results = []
    for run, checks in failing.runs().items():
        if run in refused:
            result = ("Actions run %d was not rerun: GitHub refused: %s"
                      % (run, code_span(refused[run])))
        elif any(map(being_rerun, checks)):
            result = unfinished_result(gh, run, now)
        else:
            result = "The failed jobs of Actions run %d were rerun once and failed again." % run
        if not result:
            return None
        results.append(result)
    return results + ["%s was not rerun: it is no GitHub Actions job." % code_span(check.name)
                      for check in failing.checks if not linked_run(check.link)]
