"""The Merged-PR close module, a concept module with no noun: the merged-PR
backstop (#2477, #2478), which closes an issue GitHub left open after its PR
merged into the default branch with a closing reference. It holds the grace
period (PR_CLOSE_GRACE), the close (pr_close_missed) and its answer (Close),
the newest-merge pick (newest_merge), the two reads - the merged-PR listing
(pr_merged_closing_read) and a recorded PR's read (pr_merged_recorded) - and
the head-prefix pick (prs_by_prefix). The Breakage end module uses both picks
too, and the Merge approval module's OpenPrs the head-prefix one.

Two entries, both called in process. close_missed_issues is the watcher's:
orch/autopilot.py's tick calls it at most once a tick, never once per issue,
with the issues it may close, and it answers the ones it closed.
close_missed_finish is the finished sweep's: orch/side_checkout.py calls it
once per finished checkout whose issue is open and not yet closed by that
sweep, with that one issue and the PR its flow recorded, if any, and it
answers whether it closed the issue. A failed read or close warns and ends neither
caller. The module raises no death of its own, but one from the gh adapter -
no repo resolves to pin gh to - comes up through both entries, so each caller
runs its entry in a subshell (orch.common), which contains it.
"""
from __future__ import annotations

import enum
import os
import time
from typing import (Callable, List, Mapping, Optional, Sequence, Set, Tuple,
                    TypeVar)

from orch.autopilot_session import iso_epoch
from orch.base import LookupAdapters, default_branch
from orch.branch import branch_name_flow
from orch.common import warn
from orch.gh import COMPLETED, GhFailed, MergedPr, OpenPr, Unparsed, gh_reason
from orch.git import Git
from orch.markdown import code_span
from orch.trust import trust_filter_prs

# The grace period, in seconds, after a merge before the backstop closes an
# issue GitHub left open: GitHub's own close lands within it, so the backstop
# never races it.
PR_CLOSE_GRACE = 300

_Pr = TypeVar("_Pr", MergedPr, OpenPr)


class Close(enum.Enum):
    """pr_close_missed's answers: the issue closed; silently skipped; the
    close failed, its warning on stderr; every other condition held but the
    merge is inside the grace period, which is for the caller to warn of."""
    CLOSED = enum.auto()
    SKIPPED = enum.auto()
    FAILED = enum.auto()
    IN_GRACE = enum.auto()


def prs_by_prefix(prs: Sequence[_Pr], prefix: str) -> List[_Pr]:
    """The adapter's records of <prs>, merged or open, whose head branch
    starts with <prefix>, in their order; a record with no head branch
    never matches a non-empty prefix."""
    return [record for record in prs if record.head.startswith(prefix)]


def pr_close_missed(gh, issue: str, merged: MergedPr, default: str, now: float) -> Close:
    """The backstop for GitHub's auto-close (#2477). <issue> is open and its
    work finished - the caller checked both - and the PR of <merged>, the
    adapter's record, merged into <default>, the default branch, at its
    merge time, a UTC timestamp. Closes the issue as completed, with a
    comment naming the PR and the default branch, when the merge is at
    least PR_CLOSE_GRACE seconds old at <now>, epoch seconds, and its
    closing issues - the numbers of the Repo's own issues among its
    closingIssuesReferences - list <issue>, compared as the digits each is
    written as. Labels are left as they are. A failed close skips this issue
    only."""
    if issue not in [str(closing) for closing in merged.closing]:
        return Close.SKIPPED
    merged_epoch = iso_epoch(merged.merged_at)
    if merged_epoch is None:
        return Close.SKIPPED
    if int(now) - merged_epoch < PR_CLOSE_GRACE:
        return Close.IN_GRACE
    try:
        gh.issue_close(int(issue), reason=COMPLETED,
                       comment="Closed by the orchestrator: PR #%d merged into %s with"
                               " `Closes #%s`, but GitHub did not close this issue."
                               % (merged.number, code_span(default), issue))
    except GhFailed as failed:
        warn("could not close issue #%s after PR #%d merged: %s"
             % (issue, merged.number, gh_reason(failed.stderr)))
        return Close.FAILED
    return Close.CLOSED


def newest_merge(prs: Sequence[MergedPr]) -> Optional[MergedPr]:
    """The newest merge among <prs>, the merged PRs the caller picked, or
    None when none has a merge time, as bash's pr_close_newest picked it:
    the times (one ISO format) compared as strings, a PR with no merge time
    never picked, and of equal times the earlier PR winning."""
    best: Optional[MergedPr] = None
    for merged in prs:
        if merged.merged_at and (best is None or merged.merged_at > best.merged_at):
            best = merged
    return best


def pr_close_newest(gh, issue: str, default: str, prs: Sequence[MergedPr],
                    now: float) -> Tuple[Close, Optional[int]]:
    """pr_close_missed's answer on the newest merge among <prs> - the
    caller's pick of the merged PRs, the ones that may close <issue> - and
    that merge's PR number; SKIPPED and None when none has a merge time."""
    newest = newest_merge(prs)
    if newest is None:
        return Close.SKIPPED, None
    return pr_close_missed(gh, issue, newest, default, now), newest.number


def merged_prs_read(read: Callable[[], List[MergedPr]], subject: str,
                    skip: str) -> Optional[List[MergedPr]]:
    """The MergedPr records <read> - one gh read of the backstop - answers;
    None after a warning naming <subject>, what it reads, and ending in
    <skip>, the caller's words for what it gives up, when the read fails or
    its answer does not parse."""
    try:
        return read()
    except Unparsed:
        warn("%s could not be read: a malformed line - %s" % (subject, skip))
    except GhFailed as failed:
        warn("could not read %s: %s - %s" % (subject, gh_reason(failed.stderr), skip))
    return None


def pr_merged_closing_read(adapters: LookupAdapters, skip: str,
                           issue: str) -> Optional[Tuple[str, List[MergedPr]]]:
    """The backstop's listing read, for a finished checkout with no
    recorded PR and for the tick's backstop: the default branch, then the
    PRs merged into it since <issue> - the oldest the caller may close - was
    created, fork PRs dropped (trust_filter_prs), as the adapter's MergedPr
    records. None after a warning ending in <skip>, the caller's words for
    what it gives up, when any read fails or the merged PRs do not parse."""
    default = default_branch(adapters).name
    try:
        since = adapters.gh().issue_created_at(int(issue))
    except GhFailed as failed:
        warn("could not read the creation time of issue #%s: %s - %s"
             % (issue, gh_reason(failed.stderr), skip))
        return None
    prs = merged_prs_read(lambda: adapters.gh().prs_merged_closing(default, since),
                          "the merged PRs", skip)
    if prs is None:
        return None
    return default, trust_filter_prs("the merged PRs", prs)


def pr_merged_recorded(adapters: LookupAdapters, skip: str, issue: str,
                       number: int) -> Optional[Tuple[str, List[MergedPr]]]:
    """The backstop's read for a recorded PR: the default branch, then PR
    <number> as zero or one MergedPr record - the PR when it merged into
    the default branch - a fork PR dropped (trust_filter_prs, naming
    <issue>). None after a warning ending in <skip>, the caller's words for
    what it gives up, when the read fails or its answer does not parse."""
    default = default_branch(adapters).name
    prs = merged_prs_read(lambda: adapters.gh().pr_merged_closing(number, default),
                          "PR #%d" % number, skip)
    if prs is None:
        return None
    return default, trust_filter_prs("#" + issue, prs)


def close_missed_issues(issues: Sequence[str], gh=None, git=None,
                        env: Optional[Mapping[str, str]] = None,
                        now: Callable[[], float] = time.time) -> Set[str]:
    """The tick's merged-PR backstop (#2478), on <issues>, the open
    orch:done issues not carrying orch:running, oldest first - called
    in-process by autopilot's tick, once a tick and only with issues to
    close. Reads the PRs merged into the default branch since the first
    issue was created - once, and not at all for no issues - and closes
    each issue whose newest merged PR from `orch/<issue>-` should have
    closed it. The issues it closed: none when the read fails. A failed
    read or close warns and skips. The real adapters, the process's
    environment and clock unless a caller hands in others."""
    closed: Set[str] = set()
    if not issues:
        return closed
    env = os.environ if env is None else env
    adapters = LookupAdapters.of(gh, Git() if git is None else git, env)
    read = pr_merged_closing_read(adapters, "no merged-PR close this tick", issues[0])
    if read is None:
        return closed
    default, prs = read
    at = now()
    for issue in issues:
        picked = prs_by_prefix(prs, branch_name_flow(issue, ""))
        answer, _ = pr_close_newest(adapters.gh(), issue, default, picked, at)
        if answer is Close.CLOSED:
            closed.add(issue)
    return closed


def close_missed_finish_read(adapters: LookupAdapters, skip: str, issue: str,
                             recorded_pr: Optional[int],
                             branch: str) -> Optional[Tuple[str, List[MergedPr]]]:
    """The finished checkout's read for the backstop: the default branch,
    then the merged PRs that may close <issue> - <recorded_pr> as
    pr_merged_recorded reads it, or, when it is None, the listing read's
    merges whose head is exactly <branch>. None after the read's warning
    ending in <skip>, the caller's words for what it gives up.

    A departure from bash: a flow's recorded PR alone is read, where bash read
    when the issue was created and every PR merged since."""
    if recorded_pr is not None:
        return pr_merged_recorded(adapters, skip, issue, recorded_pr)
    read = pr_merged_closing_read(adapters, skip, issue)
    if read is None:
        return None
    default, prs = read
    return default, [merged for merged in prs if merged.head == branch]


def close_missed_finish(adapters: LookupAdapters, issue: str, recorded_pr: Optional[int],
                        branch: str, now: Callable[[], float] = time.time) -> bool:
    """The finished sweep's merged-PR backstop (#2477), on <issue>, the open
    issue of one finished checkout, a plain number as text - called
    in-process by orch/side_checkout.py's sweep, once per such checkout whose
    issue that sweep has not closed yet.
    Closes <issue> through <recorded_pr>, the flow's recorded PR, or, when
    it is None, through the newest merge from exactly <branch>. With a
    recorded PR it reads the default branch and that one PR
    (pr_merged_recorded); with none, the listing read
    (pr_merged_closing_read): the PRs merged into the default branch since
    <issue> was created. A merge inside the grace period gets a warning,
    since no later sweep will see it. A failed read or close warns and
    never fails the sweep. Read through the sweep's carrier <adapters>, so
    its default branch is the one the sweep's verdicts read; the process's
    clock unless a caller hands in another.

    Whether it closed <issue>, so the sweep never closes it twice: False for
    a failed read or close, a merge inside the grace period and a PR that
    does not close <issue>. The answer is no exit status: a caller running
    this in a subshell keeps it apart from the status."""
    skip = "no merged-PR close for issue #" + issue
    read = close_missed_finish_read(adapters, skip, issue, recorded_pr, branch)
    if read is None:
        return False
    default, picked = read
    answer, newest = pr_close_newest(adapters.gh(), issue, default, picked, now())
    if answer is Close.IN_GRACE:
        warn("issue #%s is still open: PR #%d merged less than %d minutes ago - GitHub may yet"
             " close it, and no later sweep will check" % (issue, newest, PR_CLOSE_GRACE // 60))
    return answer is Close.CLOSED
