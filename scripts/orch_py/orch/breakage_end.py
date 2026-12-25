"""The Breakage end module, a concept module with no noun: how the open issue of
a base breakage (orch/breakage_issue.py) ends, and what an ended one says of its
base's later failures. It is closed as a duplicate where an older one is open for
the same base (duplicate_text), once its fix, its own PR, was merged (merged_fix,
fix_merged_text), and once its base branch is green again (green_again_text), the
first and the last only with no work on it started (work_on). Where work has
started on an issue whose base is green the human is asked, by the base stop: a
failure stop with the phase word `base`, made once per issue (base_stopped,
base_stop_holds, base_stop_text). A human who closes an issue takes its breakage
on, while from the merge of a fix on the base is judged afresh (aftermath). It
only reads; the autopilot noun's `tick` closes the issue or makes the stop, which
the Standing module writes. A failed read raises GhFailed.
"""
from __future__ import annotations

import enum
from typing import List, NamedTuple, Optional, Sequence

from orch.base_breakage import newest_green
from orch.branch import branch_name_flow
from orch.breakage_issue import BROKEN_LABEL, BreakageIssue, trusted_breakage
from orch.gh import AnyStateIssue, MergedPr, OpenPr, label_listed
from orch.issue_timeline import (Entry, timeline_failed, timeline_handoff,
                                 timeline_read_or_raise)
from orch.markdown import code_span
from orch.merge_approval import MERGE_LABEL
from orch.merge_queue import BaseCommits
from orch.merged_close import newest_merge, prs_by_prefix
from orch.standing import (STANDING_BASE_PHASE, STANDING_HUMAN_LABEL, claim_of,
                           standing_read_or_raise)
from orch.trust import trust_filter_prs

# The kind of the hidden marker, naming the older issue, that opens the comment a
# tick closes a duplicate with.
DUPLICATE_KIND = "duplicate"


class Work(enum.Enum):
    """How far the work on a breakage's issue is: not started, a session or a
    step of a watcher at it now, or started and at rest."""
    NONE = enum.auto()
    RUNNING = enum.auto()
    AT_REST = enum.auto()


class Aftermath(NamedTuple):
    """What the issues filed before for a base branch say of its failing CI: the
    newest one, <left>, where the breakage it was filed for is still there and
    the human who closed it has taken that on, None otherwise; and the commit
    that merged the last fix, <fixed_at>, from which on the base is judged, ""
    for none."""

    left: Optional[BreakageIssue]
    fixed_at: str


def fixes_of(issue: BreakageIssue, merged: Sequence[MergedPr]) -> List[MergedPr]:
    """The PRs among <merged> that are from the flow of the breakage <issue>."""
    return prs_by_prefix(merged, branch_name_flow(str(issue.number), ""))


def merged_fixes(gh, newest: BreakageIssue, issues: Sequence[BreakageIssue]) -> List[MergedPr]:
    """The PRs from the flows of the breakages <issues>, all of one base,
    merged into it since the <newest> of them was created, fork PRs aside.
    Raises GhFailed on a failed read."""
    since = gh.issue_created_at(newest.number)
    merged = trust_filter_prs("the PRs merged into " + newest.base,
                              gh.prs_merged_closing(newest.base, since))
    return [fix for issue in issues for fix in fixes_of(issue, merged)]


def merged_fix(gh, issue: BreakageIssue) -> Optional[int]:
    """The newest PR from the flow of the breakage <issue> merged into its base
    since the issue was created, fork PRs aside; None where there is none.
    Raises GhFailed on a failed read."""
    fix = newest_merge(merged_fixes(gh, issue, [issue]))
    return None if fix is None else fix.number


def fix_merged_text(pr: int, base: str) -> str:
    """Why the issue of a breakage of the branch <base> is closed, whose fix, PR
    #<pr>, was merged into it."""
    return "PR #%d, the fix for this breakage, merged into %s." % (pr, code_span(base))


def work_on(gh, number: int, entries: List[Entry]) -> Work:
    """How far the work on issue #<number> is, by its trusted comments
    <entries>, its labels and its claim. Raises GhFailed on a failed read."""
    standing = standing_read_or_raise(gh, number)
    # Read last: a pickup takes the claim before it writes anything else.
    if standing.running or claim_of(gh.claim_list(), number) is not None:
        return Work.RUNNING
    return Work.NONE if timeline_handoff(entries, "01-plan") is None else Work.AT_REST


def aftermath(gh, base: str, commits: BaseCommits) -> Aftermath:
    """The Aftermath of the issues filed for the breakages of the branch <base>,
    whose newest commits are <commits>. The newest issue, one a tick closed as a
    duplicate passed over, has its breakage still there where the base was not
    green since its first failing commit, or <commits> do not show it. Raises
    GhFailed on a failed read."""
    rows = {row.number: row for row in gh.issues_labelled_any_state(BROKEN_LABEL)}
    issues = [issue for issue in map(trusted_breakage, rows.values())
              if issue is not None and issue.base == base]
    newest = next((issue for issue in issues if not closed_by_tick(gh, rows[issue.number])), None)
    if newest is None:
        return Aftermath(None, "")
    fixes = merged_fixes(gh, newest, issues)
    if not fixes_of(newest, fixes) and not newest_green(commits, newest.commit):
        return Aftermath(newest, "")
    last = newest_merge(fixes)
    return Aftermath(None, "" if last is None else last.merge_commit)


def duplicate_text(base: str, older: int) -> str:
    """Why the issue of a breakage of the branch <base> is closed, for which
    issue #<older>, filed at the same moment, is open too."""
    return ("it is a duplicate of issue #%d, the older one for the base branch %s."
            % (older, code_span(base)))


def closed_by_tick(gh, row: AnyStateIssue) -> bool:
    """Whether a tick, and no human, closed the listed issue <row> as a
    duplicate: a trusted comment on it has the marker. Raises GhFailed on a
    failed read."""
    return row.state == "duplicate" and any(
        entry.info.kind == DUPLICATE_KIND
        for entry in timeline_read_or_raise(gh, str(row.number)))


def green_again_text(base: str, green: str) -> str:
    """Why the issue of a breakage of the branch <base>, green again at the
    commit <green>, is closed with no work on it started."""
    return ("the CI of %s is green again at the commit %s, and no work on this issue has started."
            % (code_span(base), green))


def base_stopped(entries: List[Entry]) -> bool:
    """Whether an issue with the trusted comments <entries> has had its base
    stop."""
    return timeline_failed(entries, STANDING_BASE_PHASE)


def base_stop_holds(gh, number: int, prs: Sequence[OpenPr]) -> bool:
    """Whether the base stop is still to be made on issue #<number>, whose
    claim the caller holds: it is open with no session running and has had no
    such stop, and each of <prs>, its open PRs as they were listed, is still open
    and not approved for merging. Raises GhFailed on a failed read."""
    standing = standing_read_or_raise(gh, number)
    if standing.state != "OPEN" or standing.running:
        return False
    if base_stopped(timeline_read_or_raise(gh, str(number))):
        return False
    current = [gh.pr_for_approval(pr.number) for pr in prs]
    return all(pr.state == "OPEN" and not label_listed(pr.labels, MERGE_LABEL) for pr in current)


def base_stop_text(handle: str, base: str, green: str) -> str:
    """What the base stop on the issue of a breakage of the branch <base>, green
    again at the commit <green>, says under its marker, @mentioning <handle>."""
    return ("@%s The CI of the base branch %s is green again at the commit %s, and work on this"
            " issue has started. What should become of that work?\n\nTo end it, close this issue."
            " To carry on with it, remove the label %s."
            % (handle, code_span(base), green, STANDING_HUMAN_LABEL))
