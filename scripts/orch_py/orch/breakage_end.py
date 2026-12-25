"""The Breakage end module, a concept module with no noun: how the open issue of
a base breakage (orch/breakage_issue.py) ends. It is closed once its fix, its own
PR, was merged (merged_fix, fix_merged_text), and once its base branch is green
again with no work on it started (work_on, green_again_text). Where work has
started the human is asked, by the base stop: a failure stop with the phase word
`base`, made once per issue (base_stopped, base_stop_holds, base_stop_text). It
only reads; the autopilot noun's `tick` closes the issue or makes the stop, which
the Standing module writes. A failed read raises GhFailed.
"""
from __future__ import annotations

import enum
from typing import List, Optional, Sequence

from orch.branch import branch_name_flow
from orch.breakage_issue import BreakageIssue
from orch.gh import OpenPr, label_listed
from orch.issue_timeline import (Entry, timeline_failed, timeline_handoff,
                                 timeline_read_or_raise)
from orch.markdown import code_span
from orch.merge_approval import MERGE_LABEL
from orch.merged_close import newest_merge, prs_by_prefix
from orch.standing import (STANDING_BASE_PHASE, STANDING_HUMAN_LABEL, claim_of,
                           standing_read_or_raise)
from orch.trust import trust_filter_prs


class Work(enum.Enum):
    """How far the work on a breakage's issue is: not started, a session or a
    step of a watcher at it now, or started and at rest."""
    NONE = enum.auto()
    RUNNING = enum.auto()
    AT_REST = enum.auto()


def merged_fix(gh, issue: BreakageIssue) -> Optional[int]:
    """The newest PR from the flow of the breakage <issue> merged into its base
    since the issue was created, fork PRs aside; None where there is none.
    Raises GhFailed on a failed read."""
    since = gh.issue_created_at(issue.number)
    merged = trust_filter_prs("the PRs merged into " + issue.base,
                              gh.prs_merged_closing(issue.base, since))
    fix = newest_merge(prs_by_prefix(merged, branch_name_flow(str(issue.number), "")))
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
