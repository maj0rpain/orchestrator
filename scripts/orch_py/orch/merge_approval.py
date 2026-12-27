"""The Merge approval module, a concept module with no noun: the approval of
an autopilot flow's PR for merging - the `orch:merge` label on the PR, which
the watcher's label check and `autopilot merge` make exist, and the approval
record, a marked comment on the PR naming the head it covers. It holds which
issue and PR a number names (target_of), whether that PR can be approved and
whether it already is (Approver.judge), the rule by which a record counts
(Approver.latest_mark), whether the approval of a PR a step of the merge queue
is about to act on still counts (Approver.still_queued), why a PR is no longer in that
queue as it was judged (Approver.left_queue), the approval itself
(Approver.approve), the move of a record to the tip a sync pushed, by the
tick's own sync (Approver.extend) or a sync session's (Approver.extend_synced),
and the watcher's upkeep of it (Approver.tend): the record of a label added by hand,
and the withdrawal comment and label removal by which an approval that cannot
count is returned and one whose PR gained commits is withdrawn. The upkeep
judges every approval from one listing of the PRs (Approver.labelled_prs) and one
read of their issues (Approver.standings), and reads a PR alone only where those
two do not show that its approval stands, so before every write. It
also answers which PRs hold an approval (QueuedPr), the merge queue the Merge
queue module (orch/merge_queue.py) works on. The autopilot noun's `merge`,
`merge-candidates`, `tick`, `sync-finish` and `sync-dropped` are its callers,
and so are the merge queue's steps (orch/queue_steps.py, orch/merge_step.py,
orch/batch_step.py).

The label counts when whoever last added it has write access. A record counts
when its author has write access, it is no older than that adding, and it is
later than any withdrawal; the newest that counts holds. GitHub's times are
whole seconds: a record of the label's own second counts, and of two comments
of one second the higher id is the later. No permission is read twice in a
run.
"""
from __future__ import annotations

from typing import Container, Dict, List, Mapping, NamedTuple, Optional, Sequence, Set, Tuple

from orch import comments
from orch.base_ci import base_holds
from orch.branch import PushedTips, branch_name_batch, branch_name_flow
from orch.branch_record import branch_issue_of, branch_record
from orch.ci import ci_counted_probe
from orch.common import capture, err_line
from orch.gh import (WRITE_PERMISSIONS, ApprovalPr, Commit, Comparison, GhFailed, KeptRead,
                     LabelAddition, LabelledPr, OpenPr, Unparsed, comment_id, gh_issue_not_found,
                     gh_reason, label_listed)
from orch.issue_timeline import (Entry, timeline_body, timeline_question, timeline_read_or_raise,
                                 timeline_stop)
from orch.markdown import code_block, code_span
from orch.marked_comment import marked_comment_info, marked_comment_write
from orch.merged_close import prs_by_prefix
from orch.standing import (DONE_STOP_PHASES, STANDING_HUMAN_LABEL, STANDING_RUNNING_LABEL,
                           STANDING_SYNC_LABEL, SYNC_DROPPED_OPENING, PrApproval, Standing,
                           claim_of, phase_label, standing_of, standing_read_or_raise,
                           standing_resume)
from orch.trust import trust_filter_prs

# The label that approves a PR for merging, as a label check makes it exist:
# its name, colour and description. It lives on the PR, so it is none of the
# Standing labels.
MERGE_LABEL = "orch:merge"
MERGE_LABEL_ENTRY = (MERGE_LABEL, "1a7f37", "Approved: the watcher merges this PR")

# Why no approval counts on a PR whose head branch is no flow's.
NOT_A_FLOW_S = "the PR is not an autopilot flow's"

# The most commits a withdrawal lists, and the most characters of a commit's
# subject: GitHub refuses a comment over 65536 characters.
COMMITS_LISTED_MAX = 250
SUBJECT_MAX = 100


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


class Mark(NamedTuple):
    """One marked comment on a PR, at <url>: its <kind>, `approval` or
    `withdrawal`, and the head <sha> it names."""

    kind: str
    sha: str
    url: str


class Seen(NamedTuple):
    """The approval on one PR as one reading found it, all that the upkeep
    judges it by: the PR's <number>, the <issue> of its flow, None for no
    flow's, the PR itself, <pr>, the latest adding of its label, <added>, the
    issue's <standing>, None with no issue, and the <mark> that decides."""

    number: int
    issue: Optional[int]
    pr: ApprovalPr
    added: LabelAddition
    standing: Optional[Standing]
    mark: Optional[Mark]


class FlowPr(NamedTuple):
    """Which PR of a flow is meant: the <issue> of the flow, the PR's <number> and its
    <title>, None where the source has none."""

    issue: int
    number: int
    title: Optional[str]


class QueuedPr(NamedTuple):
    """One PR of the merge queue: its <issue>, its <number>, its <title>, its head
    <branch>, its <base> branch, and its <head> SHA, which its approval covers
    but where the PR is <busy>: its issue is claimed, running or asked for a
    sync, or it or its approval record changed while it was judged, so the
    queue waits for it. <human> says the issue waits on the human, so the
    queue passes it over, and <syncing> that it is asked for a sync or a sync
    session of it runs."""

    issue: int
    number: int
    title: str
    branch: str
    base: str
    head: str
    human: bool
    busy: bool
    syncing: bool

    def flow_pr(self) -> FlowPr:
        """Which PR of a flow it is."""
        return FlowPr(self.issue, self.number, self.title)


class LandedPr(NamedTuple):
    """One PR with the label that has landed, its head being in its <base> branch, while
    GitHub still lists it as open: which <pr> it is, first, so that landed PRs sort by
    issue, then number."""

    pr: FlowPr
    base: str


class Approvals(NamedTuple):
    """The merge approvals as one upkeep of them, begun at <read_at>, found them:
    the PRs that hold one, <queued>, the merge queue; by number those listed with
    the label whose approval could not be checked, <unchecked>; and those that have
    <landed>, the oldest issue's first. The last two are without a PR whose issue waits
    on the human."""

    read_at: str
    queued: List[QueuedPr]
    unchecked: Set[int]
    landed: List[LandedPr]


class Upkeep(NamedTuple):
    """What the upkeep of one approval came to: what did not land,
    <undone>, "" for nothing; the PR as <queued>, None where it is not in
    the merge queue; and whether its approval is <new>, recorded just now, so
    that no earlier wait on the PR is this approval's."""

    undone: str = ""
    queued: Optional[QueuedPr] = None
    new: bool = False


class Extension(NamedTuple):
    """What the end of a sync made of the PR's merge approval: whether the PR
    is approved now, <approval>, and what did not land, <undone>, "" for
    nothing."""

    approval: PrApproval
    undone: str = ""


class OpenPrs:
    """One listing of the repo's open PRs, <listed>: all of them, and <own>,
    those from a branch of this repo."""

    def __init__(self, listed: Sequence[OpenPr]) -> None:
        self.listed = listed
        self.own = trust_filter_prs("the open PRs", listed)

    def of_issue(self, issue: int) -> List[OpenPr]:
        """The PRs of flow issue #<issue>, by their head branch."""
        return prs_by_prefix(self.own, branch_name_flow(str(issue), ""))

    def flow_bases(self) -> List[str]:
        """The base branches of the flows' PRs, by their head branch, each
        once."""
        return list(dict.fromkeys(pr.base for pr in self.own if flow_issue_of(pr.head)))

    def of_batches(self) -> List[OpenPr]:
        """The PRs that a merge batch's branch is the head of."""
        return [pr for pr in self.own if pr.head == branch_name_batch(pr.base)]


class OpenPrsReading:
    """One tick's one listing of the repo's open PRs through the gh adapter
    <gh>, a KeptRead: the watch over the bases, the merge queue, sync detection
    and pickup share it, so none is made again for each issue."""

    def __init__(self, gh) -> None:
        self._gh = gh
        self._listing = KeptRead(self._listed)
        self._newest: Optional[OpenPrs] = None

    def of_issue(self, issue: int) -> List[OpenPr]:
        """The open PRs of flow issue #<issue>. Raises GhFailed where the
        listing failed."""
        return self._prs().of_issue(issue)

    def flow_bases(self) -> List[str]:
        """The base branches of the flows' open PRs, each once. Raises
        GhFailed where the listing failed."""
        return self._prs().flow_bases()

    def of_batches(self) -> List[OpenPr]:
        """The open PRs that a merge batch's branch is the head of. Raises
        GhFailed where the listing failed."""
        return self._prs().of_batches()

    def pr_merged(self) -> None:
        """Drops the listing, one of whose PRs the tick may just have
        merged."""
        self._listing.drop()

    def newest(self) -> Optional[OpenPrs]:
        """The newest listing that worked, one dropped since included; None where
        there was none. It makes no listing."""
        return self._newest

    def _prs(self) -> OpenPrs:
        self._newest = self._listing.value()
        return self._newest

    def _listed(self) -> OpenPrs:
        try:
            return OpenPrs(self._gh.prs_open_mergeability())
        except Unparsed:
            raise GhFailed("the open PRs could not be read: a malformed line") from None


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
            return Target(None, number, NOT_A_FLOW_S)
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


def done_stop(entries: List[Entry]) -> Optional[int]:
    """The index of the issue's latest stop where that is a merge, sync, `ci`
    or `base` stop with no newer question comment, so an approval may lift needs-human;
    else None."""
    stop, question = timeline_stop(entries), timeline_question(entries)
    if stop is None or entries[stop].info.arg not in DONE_STOP_PHASES:
        return None
    return None if question is not None and question > stop else stop


def comment_order(comment: dict) -> Tuple[str, int]:
    """Where <comment> stands among a PR's comments: its creation time, then
    its id, which its URL ends in. Raises Unparsed on one lacking either."""
    if not comment["createdAt"]:
        raise Unparsed("a PR comment has no creation time")
    return comment["createdAt"], comment_id(comment["url"])


def record_text(sha: str) -> str:
    """The text of an approval record of the head <sha>, its marker line
    first."""
    return ("%sApproved for merging at %s.\n\nThe watcher will merge this PR once it is up to"
            " date with its base branch and its checks are green. Removing the `%s` label"
            " withdraws the approval.\n"
            % (marked_comment_write("approval", sha), sha, MERGE_LABEL))


def withdrawal_text(sha: str, reason: str, again: str) -> str:
    """The text of the withdrawal comment on a PR at the head <sha>, its
    marker line first: <reason>, why the approval goes, then <again>, how to
    approve the PR again."""
    return "%s%s\n\n%s\n" % (marked_comment_write("withdrawal", sha), reason, again)


def returned_text(sha: str, reason: str) -> str:
    """The withdrawal comment returning an approval that cannot count,
    <reason> saying why, on a PR at the head <sha>."""
    return withdrawal_text(
        sha,
        "This PR's merge approval cannot count: %s. The watcher removes the `%s` label."
        % (reason, MERGE_LABEL),
        "To approve the PR once that has changed, add the label again. It counts only when"
        " someone with write access adds it.")


def commits_text(commits: Sequence[Commit]) -> str:
    """The paragraphs listing <commits>, the newest COMMITS_LISTED_MAX of
    them, with the blank line before; "" for none. They stand in a code
    block, each on one line with its subject cut, so no subject mentions a
    user or an issue."""
    if not commits:
        return ""
    listed = commits[-COMMITS_LISTED_MAX:]
    lines = ["%s %s" % (commit.sha, " ".join(commit.subject.split())[:SUBJECT_MAX])
             for commit in listed]
    text = ("\n\nThe commits that the approval does not cover:\n\n%s"
            % code_block(lines, "text"))
    unlisted = len(commits) - len(listed)
    if unlisted:
        text += "\n\n%d earlier ones are not listed." % unlisted
    return text


def withdrawn_text(sha: str, recorded: str, compared: Optional[Comparison], handle: str) -> str:
    """The withdrawal comment of an approval that covers the head <recorded>,
    on a PR now at the head <sha>, @mentioning <handle>. <compared> is the
    head compared with the recorded one, None where GitHub cannot."""
    if compared is None:
        why = "the PR's head is now %s, and GitHub cannot compare the two." % sha
    elif compared.contains:
        why = "and the PR has gained commits since."
    else:
        why = "which the PR's head no longer contains, so the branch was rewritten."
    commits = [] if compared is None else compared.commits
    return withdrawal_text(
        sha,
        "@%s This PR's merge approval is withdrawn: it covers %s, %s%s"
        % (handle, recorded, why, commits_text(commits)),
        "To approve the PR again, at the head it then has, add the `%s` label again."
        % MERGE_LABEL)


def in_session(seen: Seen, claimed: Container[str]) -> bool:
    """Whether a session of the issue of <seen> may be syncing the PR: the
    issue is running, or among <claimed>, the issues with a claim held."""
    return seen.standing.running or str(seen.issue) in claimed


def record_current_or_moving(seen: Seen, claimed: Container[str]) -> bool:
    """Whether the approval record of <seen> is of the PR's head, or may yet be moved
    there by a session of its issue (in_session, <claimed> as there)."""
    return seen.mark.sha == seen.pr.head_oid or in_session(seen, claimed)


def queued_of(seen: Seen, listed: LabelledPr, claimed: Container[str]) -> QueuedPr:
    """The PR of <seen>, its title and its head branch as <listed>, as the merge
    queue takes it."""
    return QueuedPr(seen.issue, seen.number, listed.title, listed.head, seen.pr.base, seen.pr.head_oid,
                    seen.standing.human, busy=in_session(seen, claimed) or seen.standing.sync,
                    # The only session of an issue at orch:done is a sync's.
                    syncing=seen.standing.sync or seen.standing.running)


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

    def latest_mark(self, pr: int, added: LabelAddition) -> Optional[Mark]:
        """The marked comment that decides on PR #<pr>, whose label was last
        added as <added>: the newest of its withdrawals and of its approval
        records by someone with write access, none older than that adding;
        None where there is none. An `approval` is then the record that
        counts, and its SHA the head it covers."""
        return self.latest_mark_among(comments.trusted_or_raise(self.gh, str(pr), "pr"), added)

    def latest_mark_among(self, trusted: Sequence[dict], added: LabelAddition) -> Optional[Mark]:
        """latest_mark's answer from <trusted>, the PR's trusted comments. Of
        the newest ones alone a mark found is the one that decides, but None
        does not say that no older one does."""
        marked = [(comment, marked_comment_info(comment)) for comment in trusted]
        relevant = [(comment, info) for comment, info in marked
                    if info.kind in ("approval", "withdrawal")]
        for comment, info in sorted(relevant, key=lambda row: comment_order(row[0]),
                                    reverse=True):
            if comment["createdAt"] < added.at:
                # Every comment left is older still.
                return None
            if info.kind == "withdrawal" or self.writer(comment["author"] or ""):
                return Mark(info.kind, info.arg, comment["url"])
        return None

    def extend(self, pr: int, tips: PushedTips, git) -> Extension:
        """Moves the approval record of PR #<pr>, edited in place, to the tip a
        sync pushed, one of <tips>, where the approval covers all that sync
        built on: the recorded SHA is or contains the tip replaced, and the
        pushed one contains it, as the git adapter <git> finds them. Any other
        record is left alone, and whether it covers the PR's head is then told
        by the watcher's next check of the approvals, on a tick or between two."""
        try:
            added = self.gh.pr_label_added(pr, MERGE_LABEL)
            if added is None or not self.writer(added.login):
                return Extension(PrApproval.NONE)
            mark = self.latest_mark(pr, added)
            if mark is None:
                # The next tick records the approval, at the head of then, or the merge
                # queue's run between two ticks when one comes first.
                return Extension(PrApproval.GIVEN)
            if mark.kind == "withdrawal":
                return Extension(PrApproval.NONE)
            if not (git.is_ancestor(tips.replaced, mark.sha)
                    and git.is_ancestor(mark.sha, tips.pushed)):
                return Extension(PrApproval.UNKNOWN)
            if mark.sha != tips.pushed:
                self.gh.pr_comment_edit(mark.url, record_text(tips.pushed))
        except GhFailed as failed:
            return Extension(PrApproval.UNKNOWN,
                             "could not move its approval record to the synced head: "
                             + gh_reason(failed.stderr))
        return Extension(PrApproval.GIVEN)

    def labelled_prs(self) -> List[LabelledPr]:
        """The open PRs carrying the label, in one listing, fork PRs dropped.
        Raises GhFailed on a failed read."""
        return trust_filter_prs("the open PRs labelled " + MERGE_LABEL,
                                self.gh.prs_open_labelled(MERGE_LABEL))

    def standings(self, labelled: Sequence[LabelledPr]) -> Dict[int, Standing]:
        """The Standing of the issue of each flow's PR of <labelled>, by the
        issue's number, in one read; an issue GitHub does not answer for is left
        out. Raises GhFailed on a failed read."""
        flows = (flow_issue_of(pr.head) for pr in labelled)
        issues = list(dict.fromkeys(issue for issue in flows if issue is not None))
        return {issue: standing_of(state, labels)
                for issue, (state, labels) in self.gh.issues_state_labels(issues).items()}

    def extend_synced(self, issue: int, git) -> Extension:
        """extend, for the sync session of issue #<issue> as it ends: on that
        issue's open PR carrying the label, by the tips `branch sync` stored
        at the session's last push, read through the git adapter <git>. With
        no tips stored, nothing was pushed and the record stays."""
        try:
            labelled = self.labelled_prs()
        except GhFailed as failed:
            return Extension(PrApproval.UNKNOWN, "could not list the open PRs labelled %s: %s"
                             % (MERGE_LABEL, gh_reason(failed.stderr)))
        prs = [pr for pr in labelled if flow_issue_of(pr.head) == issue]
        if not prs:
            return Extension(PrApproval.NONE)
        if len(prs) > 1:
            return Extension(PrApproval.UNKNOWN,
                             "it has %d open PRs labelled %s" % (len(prs), MERGE_LABEL))
        record, err, code = capture(lambda: branch_record(git, prs[0].head))
        if code:
            return Extension(PrApproval.UNKNOWN,
                             "could not read the tips its sync pushed: " + err_line(err))
        if record.replaced_tip is None or record.pushed_tip is None:
            return Extension(PrApproval.UNKNOWN)
        return self.extend(prs[0].number, PushedTips(record.replaced_tip, record.pushed_tip), git)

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
            stop = done_stop(entries)
            if stop is None:
                return Judgement("%s on the issue is not from a merge, sync, ci or base stop"
                                 % STANDING_HUMAN_LABEL)
            drops = timeline_body(entries, stop).startswith(SYNC_DROPPED_OPENING)
        approved = label_void = False
        if label_listed(pr.labels, MERGE_LABEL):
            approved, label_void = self.label_judged(target.pr, pr.head_oid)
        return Judgement("", pr.head_oid, approved, label_void, standing.human, drops)

    def label_judged(self, pr: int, head: str) -> Tuple[bool, bool]:
        """Of the label PR #<pr> carries: whether it approves the PR at <head>,
        and whether it is void, added by someone whose adding cannot count.
        Raises GhFailed on a failed read."""
        added = self.gh.pr_label_added(pr, MERGE_LABEL)
        if added is None or not self.writer(added.login):
            return False, True
        mark = self.latest_mark(pr, added)
        return mark is not None and mark.kind == "approval" and mark.sha == head, False

    def still_queued(self, pr: QueuedPr) -> bool:
        """Whether <pr>, which a step of the merge queue is about to act on, is
        still as it was judged (left_queue). Raises GhFailed on a failed read."""
        return not self.left_queue(pr.issue, pr.number, pr.head, pr.base)

    def left_queue(self, issue: int, pr: int, head: str, base: str) -> str:
        """Why PR #<pr> of issue #<issue> is no longer in the merge queue of <base>
        at <head>, for a comment, so <base> stands in it as a code span; "" where it
        is: at that head and into that base, its approval counting there, and its
        issue neither waiting on the human nor running nor asked for a sync. Raises
        GhFailed on a failed read."""
        current = self.gh.pr_for_approval(pr)
        if current.head_oid != head:
            return "its head is no longer " + head
        if current.base != base:
            return "it is no longer into " + code_span(base)
        if not label_listed(current.labels, MERGE_LABEL):
            return "its merge approval is withdrawn"
        # The record is read last, as approval_read does: a sync session that
        # ended before the issue was read is done with it.
        standing = standing_read_or_raise(self.gh, issue)
        refusal = state_refusal(standing, current)
        if refusal:
            return refusal
        for label, carried in ((STANDING_HUMAN_LABEL, standing.human),
                               (STANDING_RUNNING_LABEL, standing.running),
                               (STANDING_SYNC_LABEL, standing.sync)):
            if carried:
                return "the issue carries " + label
        approved, _ = self.label_judged(pr, head)
        return "" if approved else "its merge approval no longer counts"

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
        unposted = self.comment(pr, "the approval record", record_text(judgement.head))
        if unposted:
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

    def tend(self, listed: LabelledPr, standings: Mapping[int, Standing],
             claimed: Container[str], handle: str, git) -> Upkeep:
        """Keeps the approval on the PR <listed> honest: a label that cannot
        count is returned (return_refused), one with no record gets a record of
        the PR's head (record_hand_added), and one whose record is not of that
        head is withdrawn, @mentioning <handle> (withdraw_outdated) - but not
        while its issue is running or claimed, when a sync may have pushed and
        not yet updated the record. <claimed> names the issues with a claim
        held as the tick began. An approval that stands by the listing and its
        issue among <standings> costs no read of its own; every other is judged
        by single reads of the PR, so that no write rests on the listing. None is
        returned or withdrawn while the PR's head is in its base (withdraw), as the
        git adapter <git> finds it. The Upkeep, naming what did not land, for the
        caller to try again, and the PR where it holds an approval. Raises GhFailed
        on a failed read, having written nothing."""
        issue = flow_issue_of(listed.head)
        listed_seen = self.approval_listed(listed, issue, standings)
        if listed_seen is not None and self.stands(listed_seen, claimed):
            return Upkeep(queued=queued_of(listed_seen, listed, claimed))
        seen = self.approval_read(listed.number, issue)
        if seen is None:
            return Upkeep()
        if seen.mark is not None and seen.mark.kind == "withdrawal":
            # An earlier check of the approvals posted it and could not remove the label.
            return Upkeep(self.label_off(seen))
        refusal = self.refusal(seen)
        if refusal:
            return self.return_refused(seen, refusal, git)
        queued = queued_of(seen, listed, claimed)
        if seen.mark is None:
            return self.record_hand_added(seen, queued)
        if record_current_or_moving(seen, claimed):
            return Upkeep(queued=queued)
        return self.withdraw_outdated(seen, queued, handle, git)

    def approval_listed(self, listed: LabelledPr, issue: Optional[int],
                        standings: Mapping[int, Standing]) -> Optional[Seen]:
        """The approval on the PR <listed> of flow issue #<issue>, None for no
        flow's, as the listing and <standings> found it; None where they do not
        answer for it. Its mark is None too where the one that decides may be
        older than the comments listed."""
        if listed.added is None or issue not in standings:
            return None
        trusted = comments.trusted_among(str(listed.number), listed.comments)
        return Seen(listed.number, issue, listed.pr, listed.added, standings[issue],
                    self.latest_mark_among(trusted, listed.added))

    def refusal(self, seen: Seen) -> str:
        """Why the approval <seen> cannot count, whatever its record; "" where
        it can. Raises GhFailed on a failed read."""
        if seen.standing is None:
            return NOT_A_FLOW_S
        refusal = state_refusal(seen.standing, seen.pr)
        if not refusal and not self.writer(seen.added.login):
            return "the label was added by someone without write access"
        return refusal

    def stands(self, seen: Seen, claimed: Container[str]) -> bool:
        """Whether the approval <seen> needs no write: it can count, and its
        record is of the PR's head or may yet be, by <claimed> (record_current_or_moving).
        Raises GhFailed on a failed read."""
        if seen.mark is None or seen.mark.kind != "approval" or self.refusal(seen):
            return False
        return record_current_or_moving(seen, claimed)

    def return_refused(self, seen: Seen, refusal: str, git) -> Upkeep:
        """Returns the approval <seen>, which cannot count for <refusal>: its
        withdrawal comment, then the label off. The whole approval is read
        again just before the comment (changed), and one that changed is left
        for the watcher's next check of the approvals. Raises GhFailed on a
        failed read, having written nothing."""
        if self.changed(seen):
            return Upkeep()
        return Upkeep(self.withdraw(seen, returned_text(seen.pr.head_oid, refusal), git))

    def record_hand_added(self, seen: Seen, queued: QueuedPr) -> Upkeep:
        """Records the approval <seen>, a label added by hand with no record
        yet, at the PR's head, which puts the PR in the merge queue as
        <queued>. The whole approval is read again just before the comment
        (changed), and one that changed is left for the watcher's next check of
        the approvals. Raises GhFailed on a failed read, having written
        nothing."""
        if self.changed(seen):
            return Upkeep()
        unposted = self.comment(seen.number, "its approval record", record_text(seen.pr.head_oid))
        return Upkeep(unposted) if unposted else Upkeep(queued=queued, new=True)

    def withdraw_outdated(self, seen: Seen, queued: QueuedPr, handle: str, git) -> Upkeep:
        """Withdraws the approval <seen>, whose record is not of the PR's head,
        @mentioning <handle>: its withdrawal comment, then the label off. Just
        before the comment the claims are read again, then the whole approval
        (changed); where the issue is claimed or the approval changed, the PR
        stays in the merge queue as <queued>, busy, for the watcher's next check
        of the approvals. Raises GhFailed on a failed read, having written
        nothing."""
        head, recorded = seen.pr.head_oid, seen.mark.sha
        compared = self.gh.commits_compared(recorded, head)
        # Another watcher may have claimed the issue and synced the PR since
        # the tick read the claims. A claim held now may be that sync's; one
        # already released left the head and the record moved, so both are read
        # again after the claims.
        if claim_of(self.gh.claim_list(), seen.issue) is not None or self.changed(seen):
            return Upkeep(queued=queued._replace(busy=True))
        return Upkeep(self.withdraw(seen, withdrawn_text(head, recorded, compared, handle), git))

    def approval_read(self, number: int, issue: Optional[int]) -> Optional[Seen]:
        """The approval on PR #<number> of flow issue #<issue>, None for no
        flow's, as it is now; None where the PR is not open or does not carry
        the label. Raises GhFailed on a failed read."""
        pr = self.gh.pr_for_approval(number)
        if pr.state != "OPEN" or not label_listed(pr.labels, MERGE_LABEL):
            return None
        added = self.gh.pr_label_added(number, MERGE_LABEL)
        if added is None:
            raise Unparsed("no event says who added " + MERGE_LABEL)
        # Read after the head and before the record: a sync session that
        # pushed that head is then either still running or done with the
        # record.
        standing = None if issue is None else standing_read_or_raise(self.gh, issue)
        return Seen(number, issue, pr, added, standing, self.latest_mark(number, added))

    def changed(self, seen: Seen) -> bool:
        """Whether anything the approval <seen> was judged by is no longer as
        it was read: a human or another watcher may have merged the PR, given
        the approval again or moved the issue on since. Raises GhFailed on a
        failed read."""
        return self.approval_read(seen.number, seen.issue) != seen

    def approved_since(self, seen: Seen) -> bool:
        """Whether the PR of <seen> was approved again since that was read, by
        the label added again or by a record newer than any withdrawal. Raises
        GhFailed on a failed read."""
        added = self.gh.pr_label_added(seen.number, MERGE_LABEL)
        if added is None or added != seen.added:
            return True
        mark = self.latest_mark(seen.number, added)
        return mark is not None and mark.kind == "approval" and mark != seen.mark

    def withdraw(self, seen: Seen, text: str, git) -> str:
        """Posts the withdrawal comment <text> on the PR of <seen>, then takes
        the label off, which stays on where the comment did not land: "" or
        what did not land. A PR whose head is in its base, fetched now through
        <git>, keeps both: GitHub has yet to show it as merged, and its issue may
        be closed already. Raises GhFailed where git cannot read that base,
        having written nothing."""
        if base_holds(git, seen.pr.base, seen.pr.head_oid):
            return ""
        unposted = self.comment(seen.number, "its withdrawal", text)
        if unposted:
            return unposted
        # A `return` of its own, since the call writes: it takes the label off the PR.
        return self.label_off(seen)

    def label_off(self, seen: Seen) -> str:
        """Takes the label off the PR of <seen>, whose withdrawal is posted,
        but not from under an approval given since: "" or what failed."""
        try:
            if not self.approved_since(seen):
                self.gh.pr_label_remove(seen.number, MERGE_LABEL)
        except GhFailed as failed:
            return "could not remove %s: %s" % (MERGE_LABEL, gh_reason(failed.stderr))
        return ""

    def comment(self, pr: int, what: str, text: str) -> str:
        """Posts <text>, which is <what>, on PR #<pr>: "" or why it could
        not."""
        try:
            self.gh.pr_comment(pr, text)
        except GhFailed as failed:
            return "could not post %s: %s" % (what, gh_reason(failed.stderr))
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
