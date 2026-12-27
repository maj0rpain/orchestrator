"""The Base breakage module, a concept module with no noun: what a failing base
branch asks of the watcher. It reruns the failed checks once per failing stretch
- on which commit, and which Actions runs are still to be rerun (failing_commit,
reruns_due) - and holds the base for broken once no such rerun is
still running and a check there still fails (rerun_results). It only reads; the
autopilot noun's `tick` asks for the reruns and files the issue, which the
Breakage issue module writes (orch/breakage_issue.py).

Which Actions runs count as rerun, and the stage each one's rerun is in, the Rerun
module says (orch/rerun.py), by what GitHub shows and the accepted reruns the tick
hands in. This module gives it the limit for a rerun not shown yet, and says what a
base does with a stage: a run that is due is rerun, whatever the others came to, and
the base waits while one is running or not shown yet. A rerun not shown in time is
final and not asked for again, since a base's next step is an issue for a human; a
failed merge batch, which holds up the merge queue, asks again (orch/batch_step.py).
A failed read raises GhFailed.
"""
from __future__ import annotations

from typing import Iterator, List, Mapping, NamedTuple, Optional

from orch.autopilot_session import iso_epoch
from orch.base_ci import BaseCommits, commit_verdict
from orch.ci import check_span, linked_run
from orch.gh import CommitCheck, GhFailed, refusal_reason
from orch.markdown import code_span
from orch.rerun import RerunStage, actions_runs, counts_as_rerun, rerun_stages

# How long after its start a rerun counts as still running, and how long after it was
# accepted one that GitHub does not show is waited for, in seconds; and that limit in
# words.
RERUN_MAX = 3600
RERUN_MAX_WORDS = "an hour"


class FailingCommit(NamedTuple):
    """The base commit <sha> that a failing stretch's one rerun is on, and its
    failed <checks>, those being rerun among them; the <first> commit of that
    stretch; and the <stages>, of the rerun of each Actions run behind those checks."""

    sha: str
    checks: List[CommitCheck]
    first: str
    stages: Mapping[int, RerunStage]


def reruns_due(failing: FailingCommit) -> List[int]:
    """The Actions runs behind the failed checks of <failing> whose rerun is due."""
    return [run for run, stage in failing.stages.items() if stage is RerunStage.DUE]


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


def failing_commit(commits: BaseCommits, fixed_at: str, accepted: Mapping[int, int],
                   now: float) -> Optional[FailingCommit]:
    """The FailingCommit of the failing stretch among <commits>, a base's
    newest, the last fix merged by <fixed_at> (failing_stretch): its newest
    commit with an Actions run, behind any of its checks, that counts as rerun,
    given the <accepted> reruns, else its newest one. The stages of its reruns are those
    at <now>, epoch seconds. None where no commit since that fix fails. Raises GhFailed
    on a failed read."""
    stretch = list(failing_stretch(commits, fixed_at))
    if not stretch:
        return None
    rerun = (sha for sha in stretch
             if any(counts_as_rerun(run, checks, accepted)
                    for run, checks in actions_runs(commits.checks(sha)).items()))
    commit = next(rerun, stretch[0])
    failed = commit_verdict(commits.checks(commit)).failed
    # No unfinished checks are given: a run still in progress is asked for all the same,
    # and GitHub's refusal is its answer.
    stages = rerun_stages(failed, [], accepted, now, RERUN_MAX)
    return FailingCommit(commit, failed, stretch[-1], stages)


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
    Actions, once no run is due but those <refused>, by GitHub's reason; None while a
    rerun is still running or, being accepted, is waited for to show. Raises GhFailed on
    a failed read."""
    results = []
    for run, stage in failing.stages.items():
        if run in refused:
            result = ("Actions run %d was not rerun: GitHub refused: %s"
                      % (run, code_span(refused[run])))
        elif stage is RerunStage.RUNNING:
            result = unfinished_result(gh, run, now)
        elif stage is RerunStage.NOT_SHOWN_YET:
            result = ""
        elif stage is RerunStage.NOT_SHOWN_IN_TIME:
            result = ("GitHub accepted the rerun of Actions run %d but showed none within %s."
                      % (run, RERUN_MAX_WORDS))
        else:
            result = "The failed jobs of Actions run %d were rerun once and failed again." % run
        if not result:
            return None
        results.append(result)
    return results + ["%s was not rerun: it is no GitHub Actions job." % check_span(check.name)
                      for check in failing.checks if not linked_run(check.link)]
