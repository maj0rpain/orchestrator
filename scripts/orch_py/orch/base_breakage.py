"""The Base breakage module, a concept module with no noun: what a failing base
branch asks of the watcher. It reruns the failed checks once per failing stretch
- on which commit, and which Actions runs are still to be rerun (failing_commit,
reruns_due) - and holds the base for broken once no such rerun is
still running and a check there still fails (rerun_results). It only reads; the
autopilot noun's `tick` asks for the reruns and files the issue, which the
Breakage issue module writes (orch/breakage_issue.py). The Batch step module
(orch/batch_step.py) finds the runs to rerun for a failed merge batch here too.

Whether a rerun has happened is read from GitHub alone, from the attempt number
of the Actions run behind a check: above 1 once the run was rerun, whoever asked
for it. A failed read raises GhFailed.
"""
from __future__ import annotations

from typing import Dict, Iterator, List, Mapping, NamedTuple, Optional, Sequence

from orch.autopilot_session import iso_epoch
from orch.base_ci import BaseCommits, being_rerun, commit_verdict, was_rerun
from orch.ci import linked_run
from orch.gh import CommitCheck, GhFailed, refusal_reason
from orch.markdown import code_span

# How long after its start a rerun counts as still running, in seconds, and that
# limit in words.
RERUN_MAX = 3600
RERUN_MAX_WORDS = "an hour"


class FailingCommit(NamedTuple):
    """The base commit <sha> that a failing stretch's one rerun is on, and its
    failed <checks>, those being rerun among them; and the <first> commit of
    that stretch."""

    sha: str
    checks: List[CommitCheck]
    first: str


def actions_runs(checks: Sequence[CommitCheck]) -> Dict[int, List[CommitCheck]]:
    """Each Actions run behind one of <checks>, with those of them it is behind."""
    behind: Dict[int, List[CommitCheck]] = {}
    for check in checks:
        run = linked_run(check.link)
        if run:
            behind.setdefault(int(run), []).append(check)
    return behind


def reruns_due(failed: Sequence[CommitCheck]) -> List[int]:
    """The Actions runs behind the <failed> checks of a commit that are still at
    their first attempt."""
    return [run for run, checks in actions_runs(failed).items() if not any(map(was_rerun, checks))]


def failing_stretch(commits: BaseCommits, fixed_at: str) -> Iterator[str]:
    """The failing commits among <commits> since the last green one, newest
    first, and none older than <fixed_at>, the commit that merged the base's last
    fix, "" for none. One that cannot be judged yet, or that has no checks, is
    passed over. Raises GhFailed on a failed read."""
    for sha in commits.shas:
        verdict = commit_verdict(commits.checks(sha))
        if verdict.green:
            return
        if verdict.failing:
            yield sha
        if sha == fixed_at:
            return


def newest_green(commits: BaseCommits, since: str = "") -> str:
    """The newest green commit among <commits>, "" for none; with <since>, only
    that commit, which a later rerun may have turned green, or a newer one
    counts. Raises GhFailed on a failed read."""
    for sha in commits.shas:
        if commit_verdict(commits.checks(sha)).green:
            return sha
        if sha == since:
            break
    return ""


def failing_commit(commits: BaseCommits, fixed_at: str) -> Optional[FailingCommit]:
    """The FailingCommit of the failing stretch among <commits>, a base's
    newest, the last fix merged by <fixed_at> (failing_stretch): its newest
    commit with an Actions run that was rerun, else its newest one; None where no
    commit since that fix fails. Raises GhFailed on a failed read."""
    stretch = list(failing_stretch(commits, fixed_at))
    if not stretch:
        return None
    rerun = (sha for sha in stretch if any(map(was_rerun, commits.checks(sha))))
    commit = next(rerun, stretch[0])
    return FailingCommit(commit, commit_verdict(commits.checks(commit)).failed, stretch[-1])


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
    for run, checks in actions_runs(failing.checks).items():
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
