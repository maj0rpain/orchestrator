"""The Merge approval module, a concept module with no noun: the approval of
an autopilot flow's PR for merging - the `orch:merge` label on the PR, which
the watcher's label check and `autopilot merge` make exist, and the approval
record, a marked comment on the PR naming the head it covers. It holds which
issue and PR a number names (target_of), whether that PR can be approved and
whether it already is (Approver.judge), the rule by which a record counts
(Approver.recorded_head), and the approval itself (Approver.approve). The
autopilot noun's `merge` and `merge-candidates` are its callers.

The label counts when whoever last added it has write access. A record counts
when its author has write access, it is no older than that adding, and it is
later than any withdrawal; the newest that counts holds. GitHub's times are
whole seconds: a record of the label's own second counts, and of two comments
of one second the higher id is the later. No permission is read twice in a
run.
"""
from __future__ import annotations

import re
from typing import Dict, List, NamedTuple, Optional, Sequence, Tuple

from orch import comments
from orch.branch import branch_name_flow
from orch.branch_record import branch_issue_of
from orch.ci import ci_counted_probe
from orch.gh import (WRITE_PERMISSIONS, ApprovalPr, GhFailed, LabelAddition, OpenPr, Unparsed,
                     gh_issue_not_found, gh_reason, label_listed)
from orch.issue_timeline import (Entry, timeline_body, timeline_question, timeline_read_or_raise,
                                 timeline_stop)
from orch.marked_comment import marked_comment_info, marked_comment_write
from orch.merged_close import prs_by_prefix
from orch.standing import (STANDING_HUMAN_LABEL, STANDING_SYNC_PHASE, SYNC_DROPPED_OPENING,
                           Standing, phase_label, standing_read_or_raise, standing_resume)
from orch.trust import trust_filter_prs

# The label that approves a PR for merging, as a label check makes it exist:
# its name, colour and description. It lives on the PR, so it is none of the
# Standing labels.
MERGE_LABEL = "orch:merge"
MERGE_LABEL_ENTRY = (MERGE_LABEL, "1a7f37", "Approved: the watcher merges this PR")

# The comment id a comment's URL ends in.
_COMMENT_ID = re.compile(r"#issuecomment-([0-9]+)$")


class Target(NamedTuple):
    """What a number names: the flow's issue and its open PR, or, with a
    <refusal>, why it names no PR to approve, whichever of the two is known
    beside it."""

    issue: Optional[int]
    pr: Optional[int]
    refusal: str = ""

    def name(self) -> str:
        """The target as a report line opens: `#<issue> PR #<pr>`, or the one
        of them that is known."""
        parts = []
        if self.issue is not None:
            parts.append("#%d" % self.issue)
        if self.pr is not None:
            parts.append("PR #%d" % self.pr)
        return " ".join(parts)


class OpenPrs:
    """One listing of the repo's open PRs, <listed>: all of them, and <own>,
    those from a branch of this repo."""

    def __init__(self, listed: Sequence[OpenPr]) -> None:
        self.listed = listed
        self.own = trust_filter_prs("the open PRs", listed)

    def of_issue(self, issue: int) -> List[OpenPr]:
        """The PRs of flow issue #<issue>, by their head branch."""
        return prs_by_prefix(self.own, branch_name_flow(str(issue), ""))


def flow_issue_of(head: str) -> Optional[int]:
    """The issue the head branch <head> of a flow's PR names; None for a
    branch that is no flow's, a quick implementation's among them."""
    issue = branch_issue_of(head)
    if issue is None or not head.startswith(branch_name_flow(issue, "")):
        return None
    return int(issue)


def target_of(gh, prs: OpenPrs, number: int) -> Target:
    """The Target <number>, an issue's or a PR's, names among the open PRs
    <prs>. Raises GhFailed where a number that is no open PR's and no issue's
    with one cannot be read."""
    named = next((pr for pr in prs.listed if pr.number == number), None)
    if named is not None:
        if named.cross_repository:
            return Target(None, number, "the PR comes from a fork")
        issue = flow_issue_of(named.head)
        if issue is None:
            return Target(None, number, "the PR is not an autopilot flow's")
        return Target(issue, number)
    matching = prs.of_issue(number)
    if len(matching) == 1:
        return Target(number, matching[0].number)
    prefix = branch_name_flow(str(number), "")
    if matching:
        return Target(number, None, "%d open PRs from a branch starting %s"
                      % (len(matching), prefix))
    try:
        state = gh.issue_state(number)
    except GhFailed as failed:
        if gh_issue_not_found(failed.stderr):
            return Target(number, None, "no issue or PR has that number")
        raise
    if state == "PULL":
        return Target(None, number, "the PR is not open")
    return Target(number, None, "no open PR from a branch starting " + prefix)


class Judgement(NamedTuple):
    """Whether a PR can be approved: <refusal>, why it cannot, or "". Where
    it can: its <head> SHA; whether it is <approved> there already; whether
    the label it carries was added by someone whose adding cannot count
    (<label_void>); whether approving it removes needs-human (<human>), and
    whether that accepts dropped intents (<drops>)."""

    refusal: str
    head: str = ""
    approved: bool = False
    label_void: bool = False
    human: bool = False
    drops: bool = False


class Outcome(NamedTuple):
    """What approving one number did: its report <line>, and whether it
    <failed>, a refusal of a number the caller named included."""

    line: str
    failed: bool


def state_refusal(standing: Standing, pr: ApprovalPr) -> str:
    """Why no approval counts on <pr> of an issue at <standing>, whoever
    gives it; "" where one can."""
    if standing.state != "OPEN":
        return "the issue is closed"
    if not standing.is_done():
        return "the issue is not at " + phase_label("done")
    if pr.state != "OPEN":
        return "the PR is not open"
    if pr.draft:
        return "the PR is a draft"
    return ""


def sync_stop(entries: List[Entry]) -> Optional[int]:
    """The index of the issue's latest stop where that is a sync stop with no
    newer question comment, so an approval may lift needs-human; else None."""
    stop, question = timeline_stop(entries), timeline_question(entries)
    if stop is None or entries[stop].info.arg != STANDING_SYNC_PHASE:
        return None
    return None if question is not None and question > stop else stop


def comment_order(comment: dict) -> Tuple[str, int]:
    """Where <comment> stands among a PR's comments: its creation time, then
    its id, which its URL ends in. Raises Unparsed on one lacking either."""
    comment_id = _COMMENT_ID.search(comment["url"] or "")
    if comment_id is None or not comment["createdAt"]:
        raise Unparsed("a PR comment has no creation time or id")
    return comment["createdAt"], int(comment_id.group(1))


def record_text(sha: str) -> str:
    """The text of an approval record of the head <sha>, its marker line
    first."""
    return ("%sApproved for merging at %s.\n\nThe watcher will merge this PR once it is up to"
            " date with its base branch and its checks are green. Removing the `%s` label"
            " withdraws the approval.\n"
            % (marked_comment_write("approval", sha), sha, MERGE_LABEL))


class Approver:
    """Judges and approves PRs through the gh adapter <gh>, keeping whether
    each user it asked about has write access."""

    def __init__(self, gh) -> None:
        self.gh = gh
        self._writers: Dict[str, bool] = {}

    def writer(self, login: str) -> bool:
        """Whether <login>, "" for a deleted user, has write access or
        higher."""
        if not login:
            return False
        if login not in self._writers:
            self._writers[login] = self.gh.user_permission(login) in WRITE_PERMISSIONS
        return self._writers[login]

    def recorded_head(self, pr: int, added: LabelAddition) -> str:
        """The head named by the approval record that counts on PR #<pr>,
        whose label was last added as <added>; "" where none counts."""
        marked = [(comment, marked_comment_info(comment))
                  for comment in comments.trusted_or_raise(self.gh, str(pr), "pr")]
        relevant = [(comment, info) for comment, info in marked
                    if info.kind in ("approval", "withdrawal")]
        for comment, info in sorted(relevant, key=lambda row: comment_order(row[0]),
                                    reverse=True):
            if info.kind == "withdrawal" or comment["createdAt"] < added.at:
                # Every record left is older, so none of them counts either.
                return ""
            if self.writer(comment["author"] or ""):
                return info.arg
        return ""

    def judge(self, target: Target, skip_human: bool) -> Judgement:
        """The Judgement on <target>, refusing any issue carrying needs-human
        where <skip_human>. Writes nothing; raises GhFailed on a failed
        read."""
        if target.refusal:
            return Judgement(target.refusal)
        standing = standing_read_or_raise(self.gh, target.issue)
        pr = self.gh.pr_for_approval(target.pr)
        refusal = state_refusal(standing, pr)
        if refusal:
            return Judgement(refusal)
        drops = False
        if standing.human:
            if skip_human:
                return Judgement("the issue carries " + STANDING_HUMAN_LABEL)
            entries = timeline_read_or_raise(self.gh, str(target.issue))
            stop = sync_stop(entries)
            if stop is None:
                return Judgement("%s on the issue is not from a sync stop" % STANDING_HUMAN_LABEL)
            drops = timeline_body(entries, stop).startswith(SYNC_DROPPED_OPENING)
        approved = label_void = False
        if label_listed(pr.labels, MERGE_LABEL):
            added = self.gh.pr_label_added(target.pr, MERGE_LABEL)
            if added is None or not self.writer(added.login):
                label_void = True
            else:
                approved = self.recorded_head(target.pr, added) == pr.head_oid
        return Judgement("", pr.head_oid, approved, label_void, standing.human, drops)

    def candidate_row(self, prs: OpenPrs, number: int, every: bool) -> str:
        """What <number> names among the open PRs <prs>, as one tab-separated
        row: the issue, the PR, `eligible`, `approved` or `skip <reason>` as
        approve would take it, <every> as there, and the PR's CI verdict word
        by `review ci`'s rule, `-` standing for an issue, PR or verdict there
        is none of. Writes nothing; raises GhFailed on a failed read, but for
        the checks', whose verdict is `unreachable`."""
        target = target_of(self.gh, prs, number)
        judgement = self.judge(target, skip_human=every)
        if judgement.refusal:
            verdict = "skip " + judgement.refusal
        else:
            verdict = "approved" if judgement.approved else "eligible"
        ci = "-" if target.pr is None else ci_counted_probe(self.gh, target.pr).word
        issue, pr = ("-" if n is None else str(n) for n in (target.issue, target.pr))
        return "\t".join((issue, pr, verdict, ci))

    def record(self, pr: int, judgement: Judgement) -> str:
        """Adds the label to PR #<pr>, then posts the approval record of the
        judged head: "" where both landed, else why not. A label whose adding
        cannot count is taken off first, since adding it again would change
        nothing. A record that cannot be posted takes the label off again."""
        if judgement.label_void:
            reason = self.label_remove(pr)
            if reason:
                return "could not remove the %s added without write access: %s" % (
                    MERGE_LABEL, reason)
        try:
            self.gh.pr_label_add(pr, MERGE_LABEL)
        except GhFailed as failed:
            return "could not add %s: %s" % (MERGE_LABEL, gh_reason(failed.stderr))
        try:
            self.gh.pr_comment(pr, record_text(judgement.head))
        except GhFailed as failed:
            unposted = "could not post the approval record: " + gh_reason(failed.stderr)
            reason = self.label_remove(pr)
            if reason:
                return "%s; %s is still on: it could not be removed: %s" % (
                    unposted, MERGE_LABEL, reason)
            return "%s; %s was taken off again" % (unposted, MERGE_LABEL)
        return ""

    def label_remove(self, pr: int) -> str:
        """Takes the label off PR #<pr>: "" or the reason it could not."""
        try:
            self.gh.pr_label_remove(pr, MERGE_LABEL)
        except GhFailed as failed:
            return gh_reason(failed.stderr)
        return ""

    def approve(self, prs: OpenPrs, number: int, every: bool) -> Outcome:
        """Approves what <number> names among the open PRs <prs>: the label,
        the record, then needs-human removed. <every> says the number was not
        named but taken from every done issue: what cannot be approved is then
        skipped, no failure, and so is any issue carrying needs-human."""
        try:
            target = target_of(self.gh, prs, number)
            judgement = self.judge(target, skip_human=every)
        except GhFailed as failed:
            return Outcome("#%d: not approved: could not check it: %s"
                           % (number, gh_reason(failed.stderr)), failed=True)
        name = target.name()
        if judgement.refusal:
            return Outcome("%s: %s: %s" % (name, "skipped" if every else "refused",
                                           judgement.refusal), failed=not every)
        if not judgement.approved:
            unrecorded = self.record(target.pr, judgement)
            if unrecorded:
                return Outcome("%s: not approved: %s" % (name, unrecorded), failed=True)
        line = "%s: %s at %s" % (name, "already approved" if judgement.approved else "approved",
                                 judgement.head)
        if not judgement.human:
            return Outcome(line, failed=False)
        reason = standing_resume(self.gh, target.issue)
        if reason:
            return Outcome("%s; could not remove %s: %s - the queue passes this PR over until"
                           " that label is removed" % (line, STANDING_HUMAN_LABEL, reason),
                           failed=True)
        accepts = ", which accepts the intents its sync stop lists as dropped"
        return Outcome("%s; removed %s%s" % (line, STANDING_HUMAN_LABEL,
                                             accepts if judgement.drops else ""), failed=False)
