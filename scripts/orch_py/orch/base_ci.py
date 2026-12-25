"""The Base CI module, a concept module with no noun: what a base branch's CI
says about a PR into it, so that a failure the PR inherited from its base can
be told from its own, which every failure of the fix is, the PR repairing that
base's breakage. It only reads; `review base-ci` prints the answer
(base_ci_verdict), and the parts under it serve a tick that already holds a
reading of the base.

Two base commits matter to a PR (base_commits_of): the one it contains
(contained_commit), and the one its failed checks were tested with, since
GitHub tests a PR merged with its base as the base is when the checks are triggered. Both times compared are
the checks' creation times, which a rerun keeps. A commit's CI (commit_ci) is
that of the newest commit at or before it that has checks (ci_commit), among
the base's newest ones the Merge queue module reads. A failed read, git's or GitHub's,
raises GhFailed.
"""
from __future__ import annotations

from typing import NamedTuple, Optional, Sequence

from orch.breakage_issue import is_fix_among, open_breakage_issues
from orch.ci import (FAILING_BUCKETS, PENDING_BUCKETS, VERDICT_FAILING, VERDICT_GREEN,
                     VERDICT_NONE, VERDICT_RUNNING, Verdict, checks_in, ci_classify, ci_counted,
                     ci_unreachable)
from orch.gh import GhFailed, gh_reason
from orch.git import git_reason
from orch.merge_approval import flow_issue_of
from orch.merge_queue import BaseCi, BaseCommits, base_ci_read


class PrBaseCommits(NamedTuple):
    """The two commits of a base branch's first-parent chain a PR's CI rests
    on: the newest its head <contains>, and the newest that had landed when its
    failed checks were triggered, the one it was <tested_with>."""

    contains: str
    tested_with: str


def base_commits_of(gh, commits: BaseCommits, pr: int, head: str, contains: str,
                    failed: Sequence[str]) -> PrBaseCommits:
    """The PrBaseCommits of PR #<pr> at <head> among its base's <commits>,
    <contains> the one it contains (contained_commit) and <failed> the names of
    its failed counted checks. The commit it contains stands for the other where
    no check failed, or where none of <commits> is known to have landed by then. Raises GhFailed on a failed read."""
    if not failed:
        return PrBaseCommits(contains, contains)
    tested_with = _landed_by(commits, _triggered(gh, pr, head, failed))
    return PrBaseCommits(contains, tested_with or contains)


def contained_commit(git, tip: str, pr: int, head: str) -> str:
    """The newest commit of the first-parent chain of <tip>, a base branch's,
    that <head>, PR #<pr>'s head, has; the head is fetched where the clone
    lacks it. Raises GhFailed where git cannot tell."""
    if not git.has_commit(head):
        failure = git.fetch_pr_head(str(pr))
        if failure is not None:
            raise GhFailed("could not fetch the head of PR #%s: %s"
                           % (pr, git_reason(failure.stderr)))
    contained = git.newest_chain_commit_in(tip, head)
    if contained is None:
        raise GhFailed("git found no commit of the base branch in PR #%s" % pr)
    return contained


def base_synced(git, tip: str, head: str, contains: str) -> bool:
    """Whether the PR head <head>, holding the commit <contains> of its base
    branch, whose tip is <tip>, is synced with it: it has the tip, or it is a
    base sync's merge, a merge commit whose second parent is on the base
    branch, whoever made it. Raises GhFailed where git cannot tell."""
    if contains == tip:
        return True
    merged = git.second_parent(head)
    if merged is None:
        return False
    on_base = git.ancestry(merged, tip)
    if on_base is None:
        raise GhFailed("git could not compare %s with the base branch" % merged)
    return on_base


def _triggered(gh, pr: int, head: str, failed: Sequence[str]) -> str:
    """When the latest of PR #<pr>'s <failed> checks at <head> was triggered.
    Raises GhFailed where none tells, as when they were rerun since."""
    times = [check.created for check in gh.commit_checks(head)
             if check.name in failed and check.bucket in FAILING_BUCKETS and check.created]
    if not times:
        raise GhFailed("GitHub does not say when the failed checks of PR #%s were triggered" % pr)
    return max(times)


def _landed_by(commits: BaseCommits, moment: str) -> Optional[str]:
    """The newest of <commits> that had landed at <moment>: a commit landed
    when the first of its checks was first triggered, and one with no checks is
    passed over. None where there is none."""
    for sha in commits.shas:
        times = [check.first_created for check in commits.checks(sha) if check.first_created]
        if times and min(times) <= moment:
            return sha
    return None


def ci_commit(commits: BaseCommits, sha: str) -> Optional[str]:
    """The commit the CI of the base commit <sha> is read from: the newest of
    <commits> at or before it that has checks; None where there is none."""
    held = commits.shas[commits.shas.index(sha):] if sha in commits.shas else []
    return next((commit for commit in held if commits.checks(commit)), None)


def commit_ci(commits: BaseCommits, sha: str) -> Verdict:
    """The CI of the base commit <sha>: running while any check of the commit
    it is read from still runs, in a rerun too, else failing where one failed or was
    cancelled, the details that commit and those checks; else green, as it is
    where none of <commits> at or before <sha> has checks."""
    judged = ci_commit(commits, sha)
    if judged is None:
        return Verdict(VERDICT_GREEN)
    checks = commits.checks(judged)
    running = checks_in(checks, PENDING_BUCKETS)
    if running:
        return Verdict(VERDICT_RUNNING, (judged, *running))
    failed = checks_in(checks, FAILING_BUCKETS)
    if failed:
        return Verdict(VERDICT_FAILING, (judged, *failed))
    return Verdict(VERDICT_GREEN)


def base_commits_ci(commits: BaseCommits, two: PrBaseCommits) -> Verdict:
    """The CI of a PR's <two> base commits as one Verdict: the failing one's,
    else the running one's, the commit it was tested with first, else
    green."""
    verdicts = [commit_ci(commits, two.tested_with), commit_ci(commits, two.contains)]
    for word in (VERDICT_FAILING, VERDICT_RUNNING):
        for verdict in verdicts:
            if verdict.word == word:
                return verdict
    return Verdict(VERDICT_GREEN)


def _verdict_of(base_now: BaseCi, of_commits: Verdict) -> Verdict:
    """What the CI <base_now> of a base branch says for a PR into it, the CI of
    whose two base commits is <of_commits>."""
    if base_now.failed:
        return Verdict(VERDICT_FAILING, (base_now.judged, *base_now.failed))
    if base_now.runs_none:
        return Verdict(VERDICT_NONE)
    return of_commits


def base_ci_verdict(gh, git, pr: int) -> Verdict:
    """What the CI of PR #<pr>'s base branch says for it, the first that holds
    of unreachable, a read failed; green, the PR is the fix of that base's
    breakage; failing, the base is failing now or one of the PR's two base
    commits is; none, none of the base's newest commits has a check; running,
    one of the two still runs some; and green."""
    try:
        head, branch, base = gh.pr_refs(pr)
        base_now = base_ci_read(gh, git, base)
        counted = ci_classify(ci_counted(gh, pr), "")
        failed = counted.details if counted.word == VERDICT_FAILING else ()
        contains = contained_commit(git, base_now.tip, pr, head)
        two = base_commits_of(gh, base_now.commits, pr, head, contains, failed)
        verdict = _verdict_of(base_now, base_commits_ci(base_now.commits, two))
        if verdict.word != VERDICT_GREEN and is_fix_among(
                open_breakage_issues(gh), flow_issue_of(branch), base):
            return Verdict(VERDICT_GREEN)
    except GhFailed as failure:
        return ci_unreachable(gh_reason(failure.stderr))
    return verdict
