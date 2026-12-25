"""`orch.sh autopilot tick` keeping merge approvals honest: the approval
record of a label added by hand, the approvals returned and withdrawn, and the
pauses that hold that work - run in-process through autopilot.run on the tick
fixture of test_autopilot_tick.py, against the gh fake on a tmp_path store,
whose clock stamps what a tick writes. Each case asserts the labels and
comments left on the PR and its issue, and the tick's messages."""
from __future__ import annotations

import pytest

from conftest import API_LIMIT, fake, iso, marker_of, orch_autopilot
from orch.gh import LISTED_COMMENTS, LISTED_LABEL_EVENTS
from test_autopilot_merge import HEAD, LABEL, OLD_HEAD, record_text
from test_autopilot_status_file import OperationsGh
from test_autopilot_tick import NOW, TickCountingGh, Ticker

# Three moments before the tick, in order, and the tick's own.
EARLY, NOON, LATE, TICK = (iso(NOW - hours * 3600) for hours in (9, 6, 3, 0))


class Approvals(Ticker):
    """The tick fixture, its writes stamped TICK, with one autopilot PR, #12
    of issue #7 at HEAD, in reach of its helpers."""

    def pr(self, *labels, issue=7, pr=12):
        """Issue #issue open at orch:done, carrying <labels> too, and its
        open PR #pr at HEAD."""
        self.seed.issue(issue, "open", "orch:done", *labels)
        self.seed.pr(pr, "open", "orch/%d-widget" % issue, "main")
        self.seed.pr_head(pr, HEAD)

    def label(self, at=NOON, login="ann", pr=12):
        """The approval label added to PR #pr by <login> at <at>."""
        self.seed.pr_labelled(pr, LABEL, login, at)

    def left(self, pr=12):
        """PR #pr's labels and comments."""
        return self.seed.pr_labels_of(pr), self.seed.pr_comments_of(pr)


@pytest.fixture
def t(tmp_path, seed, proc, claude_bin, monkeypatch):
    # The tick enters the main checkout: the case's directory is restored
    # after it.
    monkeypatch.chdir(tmp_path)
    seed.clock(TICK)
    approvals = Approvals(tmp_path, seed, proc, claude_bin)
    # No comparison says a PR holds the base's tip, so the merge queue waits; with
    # no batches it does not ask git either whether the PR conflicts.
    approvals.set("merge-batch", "1")
    return approvals


# --- the record of a label added by hand ---------------------------------------------


@pytest.mark.parametrize("labels", [(), ("needs-human",), ("orch:running",)])
def test_the_first_tick_to_see_a_hand_added_label_records_the_pr_s_head(t, capsys, labels):
    t.pr(*labels)
    t.label()

    assert t.tick() == 0
    assert t.left() == ([LABEL], [record_text(HEAD)])
    assert capsys.readouterr().err == ""

    assert t.tick() == 0
    assert t.left() == ([LABEL], [record_text(HEAD)])


def test_a_record_that_cannot_be_posted_is_posted_by_the_next_tick_at_the_head_of_then(
        t, capsys):
    t.pr()
    t.label()
    t.seed.fail_times("adapter_pr_comment", 1, "HTTP 502")

    assert t.tick() == 0
    assert t.left() == ([LABEL], [])
    assert capsys.readouterr().err == (
        "orch: PR #12: could not post its approval record: HTTP 502 - the next tick tries"
        " again\n")

    t.seed.pr_head(12, OLD_HEAD)
    assert t.tick() == 0
    assert t.left() == ([LABEL], [record_text(OLD_HEAD)])


# --- a label that cannot count ---------------------------------------------------------


def returned_text(reason):
    """The whole comment returning an approval of the PR at HEAD."""
    return (marker_of("withdrawal", HEAD) + "\nThis PR's merge approval cannot count: %s. The"
            " watcher removes the `orch:merge` label.\n\nTo approve the PR once that has changed,"
            " add the label again. It counts only when someone with write access adds it.\n"
            % reason)


NOT_A_FLOW_S = "the PR is not an autopilot flow's"


@pytest.mark.parametrize("change, reason", [
    (lambda t: t.seed.pr(12, "open", "topic", "main"), NOT_A_FLOW_S),
    (lambda t: t.seed.pr(12, "open", "quick/7-widget", "main"), NOT_A_FLOW_S),
    (lambda t: t.seed.issue(7, "closed", "orch:done"), "the issue is closed"),
    (lambda t: t.seed.issue(7, "open", "orch:review", "orch:running"),
     "the issue is not at orch:done"),
    (lambda t: t.seed.pr_draft(12), "the PR is a draft"),
    (lambda t: t.seed.permission("ann", "read"),
     "the label was added by someone without write access"),
], ids=["another branch's PR", "a quick implementation's PR", "a closed issue",
        "an issue not at orch:done", "a draft", "added without write access"])
def test_a_label_that_cannot_count_is_returned_with_the_reason(t, capsys, change, reason):
    t.pr()
    change(t)
    t.seed.pr_head(12, HEAD)
    t.label()

    assert t.tick() == 0
    assert t.left() == ([], [returned_text(reason)])
    assert capsys.readouterr().err == ""


def test_a_recorded_approval_is_returned_once_its_pr_turns_into_a_draft(t):
    t.pr()
    t.label()
    assert t.tick() == 0
    t.seed.pr_draft(12)

    assert t.tick() == 0
    assert t.left() == ([], [record_text(HEAD), returned_text("the PR is a draft")])


def test_a_fork_s_pr_is_ignored(t, capsys):
    t.pr()
    t.label()
    t.seed.pr_cross(12)

    assert t.tick() == 0
    assert t.left() == ([LABEL], [])
    assert "orch: ignored 1 PR(s) from forks for the open PRs labelled orch:merge\n" in (
        capsys.readouterr().err)


# --- a return or withdrawal whose writes fail --------------------------------------------


def test_a_failed_comment_leaves_the_label_on_for_the_next_tick(t, capsys):
    t.pr()
    t.label()
    t.seed.pr_draft(12)
    t.seed.fail_times("adapter_pr_comment", 1, "HTTP 502")

    assert t.tick() == 0
    assert t.left() == ([LABEL], [])
    assert capsys.readouterr().err == (
        "orch: PR #12: could not post its withdrawal: HTTP 502 - the next tick tries again\n")

    assert t.tick() == 0
    assert t.left() == ([], [returned_text("the PR is a draft")])


def test_a_failed_label_removal_is_finished_by_the_next_tick_with_no_second_comment(t, capsys):
    t.pr()
    t.label()
    t.seed.pr_draft(12)
    t.seed.fail_times("adapter_pr_label_remove", 1, "HTTP 502")

    assert t.tick() == 0
    assert t.left() == ([LABEL], [returned_text("the PR is a draft")])
    assert capsys.readouterr().err == (
        "orch: PR #12: could not remove orch:merge: HTTP 502 - the next tick tries again\n")

    # Neither a PR that could be approved by now nor its new head revives it.
    fake(t.seed).pr_ready(12)
    t.seed.pr_head(12, OLD_HEAD)
    assert t.tick() == 0
    assert t.left() == ([], [returned_text("the PR is a draft")])


# --- an approval whose PR gained commits ---------------------------------------------------


AGAIN = ("\n\nTo approve the PR again, at the head it then has, add the `orch:merge` label"
         " again.\n")
UNCOVERED = "\n\nThe commits that the approval does not cover:\n\n```text\n%s```"
AHEAD = ("@o This PR's merge approval is withdrawn: it covers %s, and the PR has gained commits"
         " since." % OLD_HEAD)
REWRITTEN = ("@o This PR's merge approval is withdrawn: it covers %s, which the PR's head no"
             " longer contains, so the branch was rewritten." % OLD_HEAD)
UNCOMPARED = ("@o This PR's merge approval is withdrawn: it covers %s, the PR's head is now %s, and"
              " GitHub cannot compare the two." % (OLD_HEAD, HEAD))
FIX = ("c" * 40, "Fix `the` widget for @ann")
MORE = (HEAD, "More widgets")
FIX_LINE, MORE_LINE = ("%s %s\n" % commit for commit in (FIX, MORE))


def withdrawn_text(reason):
    """The whole comment withdrawing the approval of the PR at HEAD."""
    return marker_of("withdrawal", HEAD) + "\n" + reason + AGAIN


def outdated(t, *labels, status="ahead", commits=(FIX, MORE)):
    """PR #12 approved at OLD_HEAD and now at HEAD, its issue carrying
    <labels> too, GitHub comparing the two as <status> with <commits>."""
    t.set("handle", "o")
    t.pr(*labels)
    t.label()
    t.seed.pr_comment(12, "ann", NOON, record_text(OLD_HEAD))
    if status:
        t.seed.compared(OLD_HEAD, HEAD, status, *commits)


@pytest.mark.parametrize("status, commits, reason", [
    ("ahead", (FIX, MORE), AHEAD + UNCOVERED % (FIX_LINE + MORE_LINE)),
    ("diverged", (MORE,), REWRITTEN + UNCOVERED % MORE_LINE),
    ("behind", (), REWRITTEN),
    (None, (), UNCOMPARED),
], ids=["new commits", "a rewritten branch", "a branch reset to an older commit",
        "no comparison"])
def test_an_approval_that_does_not_cover_the_pr_s_head_is_withdrawn(
        t, capsys, status, commits, reason):
    outdated(t, status=status, commits=commits)

    assert t.tick() == 0
    assert t.left() == ([], [record_text(OLD_HEAD), withdrawn_text(reason)])
    assert capsys.readouterr().err == ""


def test_a_withdrawal_mentions_the_repo_s_owner_when_no_handle_is_set(t):
    outdated(t)
    t.git.config_unset("local", "orchestrator.autopilot.handle")

    assert t.tick() == 0
    assert "\n@acme This PR's merge approval is withdrawn" in t.left()[1][1]


def test_a_withdrawal_under_needs_human_leaves_that_label_as_it_is(t):
    outdated(t, "needs-human")

    assert t.tick() == 0
    assert t.left()[0] == []
    assert t.labels(7) == ["needs-human", "orch:done"]


def test_a_withdrawal_of_very_many_commits_lists_the_last_250_and_counts_the_rest(t):
    outdated(t, commits=[("%040d" % n, "x" * 5000) for n in range(1, 301)])

    assert t.tick() == 0
    posted = t.left()[1][1]
    assert [line.split()[0] for line in posted.splitlines() if line.startswith("0")] == [
        "%040d" % n for n in range(51, 301)]
    assert "\n\n50 earlier ones are not listed.\n\n" in posted
    # GitHub refuses a longer comment.
    assert len(posted) < 65536


@pytest.mark.parametrize("busy", [
    lambda t: t.seed.labels(7, "orch:done", "orch:running"),
    lambda t: t.claim(7, host="other-host", phase="sync"),
    lambda t: t.claim(7, phase="sync", live=True),
], ids=["running", "claimed by another watcher", "claimed by this one"])
def test_no_approval_is_withdrawn_while_a_session_may_be_syncing_the_pr(t, busy):
    outdated(t)
    busy(t)

    assert t.tick() == 0
    assert t.left() == ([LABEL], [record_text(OLD_HEAD)])


class MeanwhileGh(TickCountingGh):
    """A GitHub on which <meanwhile> runs once, just after the tick first
    reads a PR's comments."""

    meanwhile = None

    def pr_comments(self, n):
        read = super().pr_comments(n)
        if self.meanwhile is not None:
            change, self.meanwhile = self.meanwhile, None
            change()
        return read


def meanwhile(change):
    """A MeanwhileGh whose <meanwhile> is <change>."""
    return type("Meanwhile", (MeanwhileGh,), {"meanwhile": staticmethod(change)})


def record_moved(t):
    """The approval record of PR #12 edited to HEAD, as the end of a sync
    moves it, the claim already released."""
    [record] = fake(t.seed).pr_comments(12)
    fake(t.seed).pr_comment_edit(record["url"], record_text(HEAD))


@pytest.mark.parametrize("change, recorded", [
    (lambda t: t.claim(7, host="other-host", phase="merge"), OLD_HEAD),
    (record_moved, HEAD),
    (lambda t: t.seed.fail_times("adapter_claim_list", 1, "HTTP 502"), OLD_HEAD),
], ids=["its claim still held", "its record moved and claim released", "the claims unreadable"])
def test_no_approval_is_withdrawn_when_another_watcher_syncs_the_pr_within_the_tick(
        t, change, recorded):
    outdated(t)

    assert t.tick(gh_class=meanwhile(lambda: change(t))) == 0
    assert t.left() == ([LABEL], [record_text(recorded)])


def test_no_approval_is_withdrawn_when_a_sync_ends_after_the_tick_read_the_pr_s_head(t):
    outdated(t)
    t.seed.pr_head(12, OLD_HEAD)

    class Syncing(TickCountingGh):
        """A GitHub on which another watcher's sync pushes HEAD, moves the
        record and releases its claim just after the tick reads the old
        head."""

        def pr_for_approval(self, n):
            read = super().pr_for_approval(n)
            if read.head_oid == OLD_HEAD:
                t.seed.pr_head(12, HEAD)
                record_moved(t)
            return read

    assert t.tick(gh_class=Syncing) == 0
    assert t.left() == ([LABEL], [record_text(HEAD)])


class MergingGh(TickCountingGh):
    """A GitHub on which a PR is merged just after the tick reads it open."""

    def pr_for_approval(self, n):
        read = super().pr_for_approval(n)
        if read.state == "OPEN":
            self.pr_merge(n, read.head_oid)
        return read


def test_no_approval_is_returned_when_the_pr_merges_after_the_tick_read_it(t):
    t.pr()
    t.label()
    t.seed.pr_comment(12, "ann", NOON, record_text(HEAD))
    # The merge closes the issue.
    t.seed.issue(7, "closed", "orch:done")

    assert t.tick(gh_class=MergingGh) == 0
    assert t.left() == ([LABEL], [record_text(HEAD)])


def test_no_approval_is_recorded_when_the_pr_merges_after_the_tick_read_it(t):
    t.pr()
    t.label()

    assert t.tick(gh_class=MergingGh) == 0
    assert t.left() == ([LABEL], [])


def test_no_approval_is_withdrawn_when_the_pr_merges_after_the_tick_read_it(t):
    outdated(t)

    assert t.tick(gh_class=MergingGh) == 0
    assert t.left() == ([LABEL], [record_text(OLD_HEAD)])


def label_added_again(t):
    """PR #12's label taken off and added again by ann, who has write
    access."""
    t.seed.pr_labels(12)
    t.label(at=LATE)


@pytest.mark.parametrize("before, change", [
    (lambda t: t.seed.permission("eve", "read"), label_added_again),
    (lambda t: t.seed.labels(7, "orch:review"), lambda t: t.seed.labels(7, "orch:done")),
], ids=["added again by someone with write access", "its issue done by now"])
def test_no_approval_is_returned_for_a_reason_gone_since_the_tick_read_it(t, before, change):
    t.pr()
    t.label(login="eve")
    before(t)

    assert t.tick(gh_class=meanwhile(lambda: change(t))) == 0
    assert t.left() == ([LABEL], [])


def approve(t):
    """PR #12 approved by the command."""
    assert orch_autopilot(t.seed, t.git, t.env, "merge", "7") == 0


def test_an_approval_by_the_command_as_the_tick_finishes_a_withdrawal_stands(t):
    outdated(t)
    t.seed.fail_times("adapter_pr_label_remove", 1, "HTTP 502")
    assert t.tick() == 0
    before = t.left()[1]

    assert t.tick(gh_class=meanwhile(lambda: approve(t))) == 0
    assert t.left() == ([LABEL], before + [record_text(HEAD)])


def test_an_approval_by_the_command_just_after_the_withdrawal_comment_stands(t):
    outdated(t)

    class Approving(TickCountingGh):
        """A GitHub on which the PR is approved again as soon as the tick's
        comment is posted."""

        def pr_comment(self, n, text):
            super().pr_comment(n, text)
            approve(t)

    assert t.tick(gh_class=Approving) == 0
    assert t.left() == ([LABEL], [
        record_text(OLD_HEAD), withdrawn_text(AHEAD + UNCOVERED % (FIX_LINE + MORE_LINE)),
        record_text(HEAD)])


def test_a_withdrawal_the_label_outlived_yields_to_an_approval_by_the_command(t):
    outdated(t)
    t.seed.fail_times("adapter_pr_label_remove", 1, "HTTP 502")
    assert t.tick() == 0
    before = t.left()[1]

    approve(t)
    assert t.tick() == 0
    assert t.left() == ([LABEL], before + [record_text(HEAD)])


# --- which record counts --------------------------------------------------------------------


@pytest.mark.parametrize("at, author", [(EARLY, "ann"), (LATE, "eve")],
                         ids=["older than the label", "from a trusted author with read access"])
def test_a_record_that_does_not_count_is_followed_by_the_tick_s_own(t, at, author):
    t.pr()
    t.seed.permission("eve", "read")
    t.label()
    t.seed.pr_comment(12, author, at, record_text(OLD_HEAD))

    assert t.tick() == 0
    assert t.left() == ([LABEL], [record_text(OLD_HEAD), record_text(HEAD)])


@pytest.mark.parametrize("at", [NOON, LATE], ids=["in the label's second", "after the label"])
def test_a_record_that_counts_and_covers_the_head_is_left_alone(t, at):
    t.pr()
    t.label()
    t.seed.pr_comment(12, "ann", at, record_text(HEAD))

    assert t.tick() == 0
    assert t.left() == ([LABEL], [record_text(HEAD)])


def test_a_label_added_again_after_a_withdrawal_is_recorded_afresh(t):
    outdated(t)
    t.seed.clock(LATE)
    assert t.tick() == 0
    withdrawn = t.left()[1]
    t.label(at=TICK)
    t.seed.clock(TICK)

    assert t.tick() == 0
    assert t.left() == ([LABEL], withdrawn + [record_text(HEAD)])


# --- the upkeep in one read ------------------------------------------------------------------


def approved_and_recorded(t, *prs):
    """Each PR #<pr> of <prs> approved at HEAD, its record posted, its issue
    #<pr + 100>."""
    for pr in prs:
        t.pr(issue=pr + 100, pr=pr)
        t.label(pr=pr)
        t.seed.pr_comment(pr, "ann", NOON, record_text(HEAD))


# The reads of one PR alone.
SINGLE_READS = {"adapter_pr_for_approval", "adapter_pr_label_added", "adapter_issue_state_labels",
                "adapter_pr_comments"}


def test_with_nothing_to_write_twenty_approvals_cost_the_calls_of_two(t):
    # A merge batch would look at each PR for whether it qualifies.
    t.set("merge-batch", "1")
    # The front of the queue waits for its checks, so no step writes either.
    t.base(HEAD)
    t.seed.compared(HEAD, HEAD, "identical")
    t.seed.checks(12, "all", "pending")
    approved_and_recorded(t, 12, 13)
    # The first tick makes the hourly housekeeping.
    assert t.tick() == 0
    assert t.tick(gh_class=OperationsGh) == 0
    of_two = t.gh.operations

    approved_and_recorded(t, *range(14, 32))
    assert t.tick(gh_class=OperationsGh) == 0
    assert t.gh.operations == of_two
    assert not SINGLE_READS & set(of_two)
    assert [t.left(pr) for pr in range(12, 32)] == [([LABEL], [record_text(HEAD)])] * 20


def singly_read(gh_class=TickCountingGh):
    """A <gh_class> keeping, in <read_singly>, the number of each PR the tick
    reads alone."""

    class SinglyRead(gh_class):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.read_singly = []

        def pr_for_approval(self, n):
            self.read_singly.append(n)
            return super().pr_for_approval(n)

    return SinglyRead


def waiting(t):
    """Every issue at orch:running, so that the merge queue takes no step."""
    for pr in (12, 13):
        t.seed.labels(pr + 100, "orch:done", "orch:running")


def commented_over(t):
    """More comments on PR #12 after its record than the listing answers."""
    for _ in range(LISTED_COMMENTS):
        t.seed.pr_comment(12, "ann", LATE, "Looks good.")


def labelled_over(t):
    """More labels added to PR #12 after the approval's than the listing
    answers."""
    for _ in range(LISTED_LABEL_EVENTS):
        t.seed.pr_labelled(12, "bug", "ann", LATE)


@pytest.mark.parametrize("cut_off", [commented_over, labelled_over])
def test_an_approval_older_than_the_listing_answers_is_found_by_a_single_read(t, capsys, cut_off):
    approved_and_recorded(t, 12, 13)
    waiting(t)
    cut_off(t)
    before = t.left()

    assert t.tick(gh_class=singly_read()) == 0
    assert (t.left(), t.gh.read_singly) == (before, [12])
    assert capsys.readouterr().err == ""


def test_only_the_pr_whose_issue_the_one_request_does_not_answer_is_read_singly(t, capsys):
    approved_and_recorded(t, 12, 13)
    waiting(t)

    class Unanswering(singly_read()):
        """A GitHub whose answer for the issues lacks #112."""

        def issues_state_labels(self, numbers):
            answered = super().issues_state_labels(numbers)
            del answered[112]
            return answered

    assert t.tick(gh_class=Unanswering) == 0
    assert (t.left(), t.gh.read_singly) == (([LABEL], [record_text(HEAD)]), [12])
    assert capsys.readouterr().err == ""


def listing_then(change):
    """A GitHub on which <change> runs just after the tick's listing of the
    approved PRs."""

    class ListingThen(TickCountingGh):
        def prs_open_labelled(self, label):
            listed = super().prs_open_labelled(label)
            change()
            return listed

    return ListingThen


PUSHED = "e" * 40


def test_a_push_after_the_listing_is_what_a_hand_added_label_is_recorded_at(t):
    t.pr()
    t.label()

    assert t.tick(gh_class=listing_then(lambda: t.seed.pr_head(12, PUSHED))) == 0
    assert t.left() == ([LABEL], [record_text(PUSHED)])


def test_a_push_after_the_listing_is_what_a_withdrawal_names(t):
    outdated(t)
    t.seed.compared(OLD_HEAD, PUSHED, "ahead", (PUSHED, "Pushed"))

    assert t.tick(gh_class=listing_then(lambda: t.seed.pr_head(12, PUSHED))) == 0
    withdrawal = t.left()[1][1]
    assert withdrawal.startswith(marker_of("withdrawal", PUSHED))
    assert PUSHED + " Pushed" in withdrawal


def test_a_sync_that_ends_after_the_listing_keeps_the_approval(t):
    outdated(t)

    assert t.tick(gh_class=listing_then(lambda: record_moved(t))) == 0
    assert t.left() == ([LABEL], [record_text(HEAD)])


# --- failed reads and the pauses ---------------------------------------------------------------


@pytest.mark.parametrize("operation", [
    "adapter_pr_for_approval", "adapter_pr_label_added", "adapter_issue_state_labels",
    "adapter_pr_comments", "adapter_user_permission", "adapter_commits_compared",
])
def test_a_failed_read_leaves_the_pr_for_the_next_tick_and_changes_nothing(
        t, capsys, operation):
    outdated(t)
    t.seed.fail_times(operation, 1, "HTTP 502")

    assert t.tick() == 0
    assert t.left() == ([LABEL], [record_text(OLD_HEAD)])
    assert capsys.readouterr().err == (
        "orch: PR #12: could not check its approval: HTTP 502 - the next tick tries again\n")

    assert t.tick() == 0
    assert t.left()[0] == []


def test_a_label_no_event_accounts_for_is_left_for_the_next_tick(t, capsys):
    t.pr()
    t.seed.pr_labels(12, LABEL)

    assert t.tick() == 0
    assert t.left() == ([LABEL], [])
    assert capsys.readouterr().err == (
        "orch: PR #12: could not check its approval: no event says who added orch:merge - the"
        " next tick tries again\n")


@pytest.mark.parametrize("operation, reason", [
    ("adapter_prs_open_labelled", "could not list the open PRs labelled orch:merge"),
    ("adapter_issues_state_labels",
     "could not read the issues of the open PRs labelled orch:merge"),
])
def test_a_failed_listing_checks_no_approval_and_the_tick_goes_on(t, capsys, operation, reason):
    t.pr()
    t.label()
    t.seed.pr_mergeable(12, "CONFLICTING")
    t.pr(issue=8, pr=13)
    t.seed.pr_mergeable(13, "CONFLICTING")
    t.seed.fail(operation, "HTTP 502")

    assert t.tick() == 0
    assert t.left() == ([LABEL], [])
    assert capsys.readouterr().err.count(
        "orch: %s: HTTP 502 - no approval is checked this tick\n" % reason) == 1
    # Sync detection still files a request, but none on the approved PR.
    assert ("orch:sync" in t.labels(7), "orch:sync" in t.labels(8)) == (False, True)


def test_one_pr_that_fails_does_not_keep_the_next_from_its_record(t):
    t.pr()
    t.label()
    t.pr(issue=8, pr=13)
    t.label(pr=13)
    t.seed.fail_times("adapter_pr_comment", 1, "HTTP 502")

    assert t.tick() == 0
    assert (t.left(), t.left(13)) == (([LABEL], []), ([LABEL], [record_text(HEAD)]))


@pytest.mark.parametrize("name, recorded", [
    ("limit", True), ("github-limit", False), ("github-early-core", False),
    ("github-early-graphql", False),
])
def test_of_the_pauses_only_a_usage_limit_s_does_not_hold_the_approvals(t, name, recorded):
    t.pr()
    t.label()
    t.pause(name, NOW + 600)

    assert t.tick() == 0
    assert t.left()[1] == ([record_text(HEAD)] if recorded else [])


def test_a_github_limit_met_on_one_pr_ends_the_tick_before_the_next(t, capsys):
    t.pr()
    t.label()
    t.pr(issue=8, pr=13)
    t.label(pr=13)
    t.seed.fail_times("adapter_pr_for_approval", 1, API_LIMIT + "\n")
    t.stamp(None)

    assert t.tick() == 0
    assert t.left(13) == ([LABEL], [])
    assert t.text("housekeeping") is None
    assert ("orch: GitHub API rate limit: the tick does nothing but write its status file until"
            in capsys.readouterr().err)
