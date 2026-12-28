"""The Base CI module, a concept module with no noun: a base branch's newest
commits (BaseCommits), whether one of them can be judged, is green or is failing
(CommitVerdict, commit_verdict), the newest green one (newest_green), the
branch's own CI (BaseCi, base_ci_read), one tick's readings of it (BaseReadings),
and which of those commits the CI of a PR into it rests on, so that a failure the
PR inherited from its base can be told from its own. It only reads; the merge queue, the watch over the bases, sync detection and
pickup judge by it, and `review base-ci` answers from it (orch/review.py).

A base branch's own CI is every check on the newest commit whose checks have all
finished, among the last BASE_COMMITS on the base's first-parent chain. A newer
commit that is being rerun is judged instead, and counts as failing until the
rerun has finished: an older green commit says nothing of it.

Two base commits matter to a PR (base_commits_of): the one it contains
(contained_commit), and the one its failed checks were tested with, since
GitHub tests a PR merged with its base as the base is when the checks are triggered. Both times compared are
the checks' creation times, which a rerun keeps. A commit's CI (commit_ci) is
that of the newest commit at or before it that has checks (checked_commit),
among those newest ones, and travels as a CommitCi. A failed read, git's or
GitHub's, raises GhFailed.
"""
from __future__ import annotations

from typing import Dict, List, NamedTuple, Optional, Sequence, Set, Tuple, Union

from orch.ci import (FAILING_BUCKETS, PENDING_BUCKETS, VERDICT_FAILING, VERDICT_GREEN,
                     VERDICT_RUNNING, checks_in)
from orch.gh import CommitCheck, GhFailed
from orch.git import git_reason

# How many commits of a base branch's first-parent chain are searched for one
# whose checks have all finished, or that is being rerun.
BASE_COMMITS = 20


class BaseCommits:
    """The newest commits of a base branch's first-parent chain, <shas>, its
    tip first, and each one's checks, read from GitHub when first asked for
    and kept, so that every judgement made of them rests on one reading. One
    read before the first tells which of them have checks at all, and only
    those have theirs read."""

    def __init__(self, gh, shas: Sequence[str]) -> None:
        self.shas = list(shas)
        self._gh = gh
        self._with_checks: Optional[Set[str]] = None
        self._checks: Dict[str, List[CommitCheck]] = {}

    def checks(self, sha: str) -> List[CommitCheck]:
        """The checks of <sha>, one of these commits. Raises GhFailed on a
        failed read. A <sha> that is not one of these commits is a programming
        error, a ValueError."""
        if sha not in self.shas:
            raise ValueError("not one of these base commits: " + sha)
        if self._with_checks is None:
            self._with_checks = self._gh.commits_with_checks(self.shas)
        if sha not in self._with_checks:
            return []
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


def base_tip_held(git, base: str) -> Optional[str]:
    """The tip of the branch <base> on origin as the clone last fetched it, None where
    git cannot read it. Fetches nothing."""
    chain = git.first_parent_commits("refs/remotes/origin/" + base, 1)
    return chain[0] if chain else None


def base_tip(git, base: str) -> str:
    """The tip of the branch <base> on origin, fetched now. Raises GhFailed
    where git cannot read it."""
    return base_chain(git, base, 1)[0]


def base_holds(git, base: str, sha: str) -> bool:
    """Whether the branch <base> on origin, fetched now, has the commit <sha>, which
    the clone then has too. Raises GhFailed where git cannot read the branch."""
    return git.is_ancestor(sha, base_tip(git, base))


def was_rerun(check: CommitCheck) -> bool:
    """Whether the Actions run behind <check> was rerun, whoever asked for it."""
    return check.attempt is not None and check.attempt > 1


def being_rerun(check: CommitCheck) -> bool:
    """Whether <check> is unfinished in an Actions run that was rerun."""
    return check.bucket in PENDING_BUCKETS and was_rerun(check)


class CommitVerdict(NamedTuple):
    """What the checks of a base commit say of it: whether it can be <judged>,
    and its <failed> checks, those being rerun among them, none where it cannot
    be judged. It is in one of three states: not judged, green or failing."""

    judged: bool
    failed: List[CommitCheck]

    @property
    def green(self) -> bool:
        """Whether the commit can be judged and no check of it failed."""
        return self.judged and not self.failed

    @property
    def failing(self) -> bool:
        """Whether the commit can be judged and some check of it failed."""
        return self.judged and bool(self.failed)


def commit_verdict(checks: Sequence[CommitCheck]) -> CommitVerdict:
    """The CommitVerdict of a base commit by its <checks>. It cannot be judged
    where it has no checks, or still runs some and is not being rerun."""
    rerunning = any(map(being_rerun, checks))
    if not checks or (checks_in(checks, PENDING_BUCKETS) and not rerunning):
        return CommitVerdict(judged=False, failed=[])
    failed = [check for check in checks if being_rerun(check) or check.bucket in FAILING_BUCKETS]
    return CommitVerdict(judged=True, failed=failed)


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


def base_ci_read(gh, git, base: str) -> BaseCi:
    """The BaseCi of the branch <base>. Raises GhFailed on a failed read."""
    commits = BaseCommits(gh, base_chain(git, base, BASE_COMMITS))
    still_runs = False
    for sha in commits.shas:
        checks = commits.checks(sha)
        verdict = commit_verdict(checks)
        if verdict.judged:
            return BaseCi(commits, sha, [check.name for check in verdict.failed], still_runs)
        if checks:
            still_runs = True
    return BaseCi(commits, "", [], still_runs)


class BaseReadings:
    """One tick's newest reading of each base branch's CI (base_ci_read),
    through the gh adapter <gh> and the git adapter <git>: the watch over the
    bases reads first; the merge queue takes that over to choose whose turn it
    is, and reads afresh for the turn itself; and sync detection and pickup take
    over the newest of these. A failed read is kept too, so no base is read
    again for each PR into it."""

    def __init__(self, gh, git) -> None:
        self._gh = gh
        self._git = git
        self._newest: Dict[str, Union[BaseCi, GhFailed]] = {}
        # The bases the tick may have merged into.
        self._moved: Set[str] = set()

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

    def known_failed(self, base: str) -> Optional[List[str]]:
        """The names of the failed checks of the newest BaseCi of the branch <base>. Where
        this tick holds none, not having read it or its read having failed, they are not
        known, None, but for a base the tick may have merged into (tip_moved): none then,
        as a failure read before says nothing of its new tip. Reads nothing."""
        reading = self._newest.get(base)
        if isinstance(reading, BaseCi):
            return reading.failed
        return [] if base in self._moved else None

    def tip(self, base: str) -> str:
        """The tip of the branch <base>: that of the newest BaseCi, or fetched
        now where this tick holds none, with no GitHub call either way. Raises
        GhFailed where git cannot read it."""
        reading = self._newest.get(base)
        if isinstance(reading, BaseCi):
            return reading.tip
        return base_tip(self._git, base)

    def holds(self, base: str, sha: str) -> bool:
        """Whether the branch <base> has the commit <sha>, by its tip as `tip`
        answers it: an open PR into it with that head is one GitHub has yet to show
        as merged. Raises GhFailed where git cannot read the branch."""
        return self._git.is_ancestor(sha, self.tip(base))

    def tip_moved(self, base: str) -> None:
        """Drops the reading of the branch <base>, which the tick may just
        have merged into, and keeps that it may have."""
        self._newest.pop(base, None)
        self._moved.add(base)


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


def pr_head_fetched(git, pr: int, head: str) -> None:
    """Fetches <head>, PR #<pr>'s head, where the clone lacks it. Raises GhFailed
    where git cannot."""
    if git.has_commit(head):
        return
    failure = git.fetch_pr_head(str(pr))
    if failure is not None:
        raise GhFailed("could not fetch the head of PR #%s: %s" % (pr, git_reason(failure.stderr)))


def contained_commit(git, tip: str, pr: int, head: str) -> str:
    """The newest commit of the first-parent chain of <tip>, a base branch's,
    that <head>, PR #<pr>'s head, has; the head is fetched where the clone
    lacks it. Raises GhFailed where git cannot tell."""
    pr_head_fetched(git, pr, head)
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


def checked_commit(commits: BaseCommits, sha: str) -> Optional[str]:
    """The commit the CI of the base commit <sha> is read from: the newest of
    <commits> at or before it that has checks; None where there is none."""
    held = commits.shas[commits.shas.index(sha):] if sha in commits.shas else []
    return next((commit for commit in held if commits.checks(commit)), None)


class CommitCi(NamedTuple):
    """The CI of a base commit: its <word>, one of the VERDICT_* words, the
    <commit> it was read from, and the names of the <checks> that run or failed
    there. Where the CI is green, the commit is "" and the checks are none."""

    word: str
    commit: str = ""
    checks: Tuple[str, ...] = ()


def commit_ci(commits: BaseCommits, sha: str) -> CommitCi:
    """The CI of the base commit <sha>: running while any check of the commit
    it is read from still runs, in a rerun too, else failing where one failed or was
    cancelled; else green, as it is where none of <commits> at or before <sha>
    has checks."""
    read_from = checked_commit(commits, sha)
    if read_from is None:
        return CommitCi(VERDICT_GREEN)
    checks = commits.checks(read_from)
    running = checks_in(checks, PENDING_BUCKETS)
    if running:
        return CommitCi(VERDICT_RUNNING, read_from, tuple(running))
    failed = checks_in(checks, FAILING_BUCKETS)
    if failed:
        return CommitCi(VERDICT_FAILING, read_from, tuple(failed))
    return CommitCi(VERDICT_GREEN)


def base_commits_ci(commits: BaseCommits, pr_commits: PrBaseCommits) -> CommitCi:
    """The CI of a PR's two base commits, <pr_commits>, as one CommitCi: the
    failing one's, else the running one's, the commit it was tested with first,
    else green."""
    answers = [commit_ci(commits, pr_commits.tested_with),
               commit_ci(commits, pr_commits.contains)]
    for word in (VERDICT_FAILING, VERDICT_RUNNING):
        for answer in answers:
            if answer.word == word:
                return answer
    return CommitCi(VERDICT_GREEN)
