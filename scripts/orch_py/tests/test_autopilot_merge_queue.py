"""`orch.sh autopilot tick` working through the merge queue: which approved
PR it takes per base branch, the base's own CI, the merge at the tested
commit, the merge stop, the longest waits and their files, the claim a step
takes and the reads that fail - and `tick --queue` between two ticks, which
looks at the PRs waited for: run in-process through autopilot.run on the tick
fixture of test_autopilot_tick.py, against the gh fake on a tmp_path store and the git
fake, whose seeds are each base branch's tip and first-parent chain. The setting
merge-batch is 1, so no merge batch is built. Each case
asserts the PRs' states, the labels, comments and claims left, and the
tick's messages."""
from __future__ import annotations

import json
import os

import pytest

from conftest import (API_LIMIT, GITHUB_LIMIT_LINE, CountingGit, before_first_call, iso, marker_of,
                      orch_autopilot, unreadable)
from orch.gh import Check, GhFailed, Merged
from orch.gh_fake import SeededCheck
from orch.git import GitFailure
from orch.merge_approval import withdrawal_text
from test_autopilot_merge import LABEL, record_text
from test_autopilot_status_file import OperationsGh, assert_running_as_on_origin, status
from test_autopilot_tick import (NOW, TickCountingGh, Ticker, assert_untouched, head_of,
                                 unreadable_pause)

NOON = iso(NOW - 6 * 3600)
# The base's tip and the commits before it, newest first.
TIP, OLDER, OLDEST = "1" * 40, "2" * 40, "3" * 40


class Queue(Ticker):
    """The tick fixture with an approved, green PR up to date with its base
    in reach of its helpers, and PRs merged one at a time."""

    def __init__(self, tmp_path, seed, proc, claude_bin):
        super().__init__(tmp_path, seed, proc, claude_bin)
        self.set("merge-batch", "1")

    def approved(self, issue, pr, *labels, base="main", tip=TIP):
        """Issue #issue open at orch:done, carrying <labels> too, and its PR
        #pr into <base>: approved at its head, which the clone holds and which
        holds <tip>, green and mergeable."""
        self.seed.issue(issue, "open", "orch:done", *labels)
        self.open_pr(issue, pr, checks="green", base=base)
        self.seed.pr_labelled(pr, LABEL, "ann", NOON)
        self.seed.pr_comment(pr, "ann", NOON, record_text(head_of(pr)))
        self.seed.compared(tip, head_of(pr), "ahead")
        self.git.seed("ancestry", tip, head_of(pr), answer=True)

    def behind(self, issue, pr, *labels):
        """The same, but the head lacks main's tip, TIP."""
        self.approved(issue, pr, *labels)
        self.seed.compared(TIP, head_of(pr), "diverged")
        self.git.seed("ancestry", TIP, head_of(pr), answer=False)

    def holds(self, pr, contained, merged=None, tip=TIP):
        """PR #pr's head holds <contained> as the newest commit of its base's
        chain, whose tip is <tip>; the head is the merge of the commit <merged>
        of that base, no merge without one."""
        self.git.commits[head_of(pr)] = {}
        self.git.seed("newest_chain_commit_in", tip, head_of(pr), answer=contained)
        self.git.seed("second_parent", head_of(pr), answer=merged)
        if merged is not None:
            self.git.seed("ancestry", merged, tip, answer=True)

    def merged(self, *prs):
        """Whether each of PRs <prs> is merged."""
        return [self.seed.pr_state_of(pr) == "MERGED" for pr in prs]


def fixture_at_tip(fixture_class):
    """The pytest fixture of a <fixture_class>, main's tip at TIP. A test file
    binds it to the name its tests take."""
    @pytest.fixture
    def at_tip(tmp_path, seed, proc, claude_bin, monkeypatch):
        # The tick enters the main checkout: the case's directory is restored
        # after it.
        monkeypatch.chdir(tmp_path)
        ticker = fixture_class(tmp_path, seed, proc, claude_bin)
        ticker.base(TIP)
        return ticker
    return at_tip


t = fixture_at_tip(Queue)


# --- the merge --------------------------------------------------------------------


def test_a_green_pr_up_to_date_with_its_base_is_merged_and_its_claim_released(t, capsys):
    t.approved(7, 12)

    assert t.tick() == 0
    assert t.merged(12) == [True]
    assert_untouched(t)
    assert capsys.readouterr() == (
        "PR #12: merged into main at %s\n" % head_of(12), "")


def test_a_merge_looks_at_the_pr_once_before_its_claim_and_once_under_it(t):
    t.approved(7, 12)

    assert t.tick(gh_class=OperationsGh) == 0
    assert t.merged(12) == [True]
    claimed = t.gh.operations.index("adapter_claim_create")
    before, under = t.gh.operations[:claimed], t.gh.operations[claimed:]
    assert (before.count(LOOK), under.count(LOOK)) == (1, 1)
    assert "adapter_pr_checks" not in t.gh.operations


@pytest.mark.parametrize("change", [
    lambda t: t.seed.commit_checks(TIP, FAILED),
    lambda t: t.git.seed("is_ancestor", head_of(12), TIP, answer=True),
    lambda t: t.behind(7, 12),
], ids=["its base fails", "its base has its head", "its head lacks the base's tip"])
def test_a_turn_that_ends_before_the_pr_s_checks_count_makes_no_look_at_it(t, change):
    t.approved(7, 12)
    change(t)

    assert t.tick(gh_class=OperationsGh) == 0
    assert t.merged(12) == [False]
    assert LOOK not in t.gh.operations


@pytest.mark.parametrize("change", [
    lambda t: t.seed.pr_labels(12),
    lambda t: t.seed.labels(7, "orch:done", "needs-human"),
    lambda t: t.approved(7, 12, base="uat"),
    lambda t: t.seed.labels(7, "orch:done", "orch:sync"),
    lambda t: t.seed.labels(7, "orch:done", "orch:running"),
    lambda t: t.seed.labels(7, "orch:implement"),
    lambda t: t.seed.issue(7, "closed", "orch:done"),
    lambda t: t.seed.pr_draft(12),
    lambda t: t.seed.pr_labelled(12, LABEL, "eve", NOON),
    lambda t: t.seed.pr_comment(12, "ann", iso(NOW), withdrawal_text(head_of(12), "why", "again")),
    lambda t: t.seed.checks(12, "all", "failing"),
], ids=["its approval withdrawn", "its issue set to wait on the human", "retargeted",
        "its issue asked for a sync", "its issue running", "its issue no longer done",
        "its issue closed", "turned into a draft", "its label added without write access",
        "its withdrawal posted, the label still on", "its checks run again and failed"])
def test_a_green_pr_that_changed_since_it_was_judged_is_not_merged(
        t, capsys, monkeypatch, change):
    t.approved(7, 12)
    t.seed.permission("eve", "read")
    t.full()

    before_first_call(monkeypatch, TickCountingGh, "claim_create", lambda: change(t))
    assert t.tick() == 0
    assert (t.merged(12), t.seed.comments_of(7), t.seed.claim_held(7)) == ([False], [], False)
    assert capsys.readouterr() == ("", "")


def test_a_base_that_moves_within_the_tick_means_no_merge_on_that_tick(t, capsys, monkeypatch):
    t.approved(7, 12)

    # The tick has read the base's tip by the time it looks at the PR.
    before_first_call(monkeypatch, TickCountingGh, "pr_look",
                      lambda: t.base(OLDER, TIP))
    assert t.tick() == 0
    assert (t.merged(12), t.seed.claim_held(7)) == ([False], False)
    assert capsys.readouterr().err == ""

    # The next tick finds the PR behind its base: a sync, which has no side
    # checkout here, and no merge.
    assert t.tick() == 0
    assert_sync_was_due(t)


def test_a_base_that_moves_as_the_pr_is_read_again_under_the_claim_means_no_merge(t, capsys):
    t.approved(7, 12)

    class Moving(TickCountingGh):
        """A GitHub on which the base moves once the tick, holding the claim,
        has read the PR's comments."""

        def pr_comments(self, n):
            read = super().pr_comments(n)
            if t.seed.claim_held(7):
                t.base(OLDER, TIP)
            return read

    assert t.tick(gh_class=Moving) == 0
    assert (t.merged(12), t.seed.comments_of(7), t.seed.claim_held(7)) == ([False], [], False)
    assert capsys.readouterr() == ("", "")


@pytest.mark.parametrize("change", [
    lambda t: t.seed.checks(12, "all", "pending"),
    lambda t: t.seed.checks(12, "all", "none"),
    lambda t: t.seed.pr_mergeable(12, "UNKNOWN"),
], ids=["pending checks", "no checks", "a mergeability not computed yet"])
def test_a_pr_not_ready_to_merge_waits_with_no_claim_and_no_word(t, capsys, change):
    t.approved(7, 12)
    change(t)
    before = t.seed.settled()

    assert t.tick(gh_class=Claimless) == 0
    assert t.seed.settled() == before
    assert capsys.readouterr() == ("", "")


class Claimless(TickCountingGh):
    """A GitHub no claim may be taken on."""

    def claim_create(self, *claim):
        raise AssertionError("a claim was taken: %r" % (claim,))


def test_a_failed_check_that_is_not_required_does_not_stop_the_merge(t):
    t.approved(7, 12)
    t.seed.checks(12, "required", "green")
    t.seed.checks(12, "all", "failing")

    assert t.tick() == 0
    assert t.merged(12) == [True]


def gains_a_commit(t):
    """PR #12's branch pushed to OLDEST, one commit past its approved head and
    still up to date with its base."""
    t.seed.pr_head(12, OLDEST)
    t.seed.compared(head_of(12), OLDEST, "ahead", (OLDEST, "More widgets"))
    t.seed.compared(TIP, OLDEST, "ahead")


@pytest.mark.parametrize("change", [gains_a_commit, lambda t: t.seed.pr_draft(12)],
                         ids=["withdrawn over a new commit", "returned as a draft"])
def test_a_green_pr_whose_withdrawal_or_return_cannot_be_posted_is_not_merged(t, change):
    t.approved(7, 12)
    change(t)
    t.seed.fail_times("adapter_pr_comment", 1, "HTTP 502")

    assert t.tick(gh_class=Claimless) == 0
    assert (t.merged(12), t.seed.pr_labels_of(12)) == ([False], [LABEL])
    assert t.seed.pr_comments_of(12) == [record_text(head_of(12))]

    assert t.tick(gh_class=Claimless) == 0
    assert (t.merged(12), t.seed.pr_labels_of(12)) == ([False], [])


# --- whose turn it is -------------------------------------------------------------


def test_each_base_branch_s_oldest_issue_is_merged_one_a_tick(t):
    t.base(OLDER, name="uat")
    t.approved(9, 11)
    t.approved(7, 12)
    t.approved(8, 13, base="uat", tip=OLDER)
    t.approved(10, 14, base="uat", tip=OLDER)

    assert t.tick() == 0
    assert t.merged(11, 12, 13, 14) == [False, True, True, False]

    assert t.tick() == 0
    assert t.merged(11, 14) == [True, True]


def test_a_second_approved_pr_into_a_base_adds_no_fetch_of_it(t):
    t.unwatched()
    t.git = CountingGit(t.git)
    t.approved(7, 12)
    t.claim(7, host="other-host")
    assert t.tick() == 0
    with_one = t.git.by_method["fetch_branch"]
    assert with_one > 0

    t.approved(8, 13)
    t.claim(8, host="other-host")
    assert t.tick() == 0
    assert t.git.by_method["fetch_branch"] == 2 * with_one
    assert t.merged(12, 13) == [False, False]


@pytest.mark.parametrize("labels", [(), ("orch:sync",)],
                         ids=["not synced yet", "asked for a sync, approved late"])
def test_an_up_to_date_pr_is_merged_before_an_older_issue_s_that_is_behind(t, labels):
    # As a sync session leaves the PR it brought up to date.
    t.approved(8, 13)
    t.behind(7, 12, *labels)
    t.full()

    assert t.tick() == 0
    assert t.merged(12, 13) == [False, True]
    assert t.seed.comments_of(7) == []


def test_an_up_to_date_pr_goes_first_also_where_no_watch_has_read_its_base(t):
    t.unwatched()
    t.behind(7, 12)
    t.approved(8, 13)

    assert t.tick() == 0
    assert t.merged(12, 13) == [False, True]


@pytest.mark.parametrize("label", ["orch:sync", "orch:running"])
def test_a_pr_whose_sync_is_going_on_goes_before_an_older_issue_s_that_is_behind(t, capsys, label):
    t.behind(7, 12)
    t.behind(8, 13, label)
    t.full()
    before = t.seed.settled()

    assert t.tick(gh_class=Claimless) == 0
    assert t.seed.settled() == before
    assert capsys.readouterr().err == ""


def test_a_pr_whose_head_the_clone_does_not_hold_counts_as_behind(t):
    t.behind(7, 12)
    t.approved(8, 13)
    t.git.seed("ancestry", TIP, head_of(13), answer=None)

    assert t.tick() == 0
    assert t.merged(13) == [False]
    assert_sync_was_due(t)


def assert_sync_was_due(t):
    """The turn was that of PR #12 of issue #7, which is behind its base: its
    sync was due, and there is no side checkout here to make it in."""
    assert_set_aside(t, "no side checkout on this host holds issue #7 - run /orchestrator:sync"
                     " where it lives")


@pytest.mark.parametrize("seeded", [
    lambda t: t.behind(6, 11, "needs-human", "orch:sync"),
    lambda t: t.behind(6, 11, "needs-human"),
], ids=["asked for a sync", "behind"])
def test_a_pr_behind_its_base_that_waits_on_the_human_is_passed_over(t, seeded):
    seeded(t)
    t.behind(7, 12)

    assert t.tick() == 0
    assert t.merged(11) == [False]
    assert_sync_was_due(t)


def test_a_pr_whose_issue_waits_on_the_human_is_passed_over(t):
    t.approved(7, 12, "needs-human")
    t.approved(8, 13)

    assert t.tick() == 0
    assert t.merged(12, 13) == [False, True]
    assert t.seed.pr_labels_of(12) == [LABEL]


@pytest.mark.parametrize("busy", [
    lambda t: t.claim(7, host="other-host", phase="sync"),
    lambda t: t.seed.labels(7, "orch:done", "orch:running"),
    lambda t: t.seed.labels(7, "orch:done", "orch:sync"),
    lambda t: t.wrapping(7),
], ids=["claimed", "running", "asked for a sync", "an earlier session still exiting"])
def test_the_queue_waits_for_a_busy_pr_and_passes_none_over_it(t, capsys, busy):
    t.approved(7, 12)
    t.approved(8, 13)
    busy(t)
    t.full()

    assert t.tick() == 0
    assert t.merged(12, 13) == [False, False]
    assert capsys.readouterr().err == ""


# --- the base's own CI ------------------------------------------------------------


PASSED, FAILED, CANCELLED, RUNNING = (
    ("pass", "build"), ("fail", "suite"), ("cancel", "lint"), ("pending", "suite"))


@pytest.mark.parametrize("failed", [FAILED, CANCELLED], ids=["failed", "cancelled"])
def test_a_failing_base_holds_its_queue_with_one_line_until_a_check_passes(t, capsys, failed):
    t.unwatched()
    t.approved(7, 12)
    t.approved(8, 13)
    # The tip has no checks and the commit before it still runs some.
    t.base(TIP, OLDER, OLDEST)
    t.seed.commit_checks(OLDER, RUNNING, PASSED)
    t.seed.commit_checks(OLDEST, PASSED, failed)
    before = t.seed.settled()

    assert t.tick(gh_class=Claimless) == 0
    assert t.seed.settled() == before
    assert capsys.readouterr().err == (
        "orch: the merge queue of main waits: its CI fails at %s: %s\n" % (OLDEST, failed[1]))

    t.seed.commit_checks(OLDEST, PASSED, ("pass", failed[1]))
    assert t.tick() == 0
    assert t.merged(12, 13) == [True, False]


def test_a_held_base_resumes_once_a_newer_commit_is_green_and_holds_no_other_base(t):
    t.base(OLDER, name="uat")
    t.base(TIP, OLDEST)
    t.seed.commit_checks(OLDEST, FAILED)
    t.approved(7, 12)
    t.approved(8, 13, base="uat", tip=OLDER)

    assert t.tick() == 0
    assert t.merged(12, 13) == [False, True]

    t.seed.commit_checks(TIP, PASSED)
    assert t.tick() == 0
    assert t.merged(12) == [True]


def test_a_base_whose_checks_all_still_run_does_not_hold_its_queue(t):
    t.approved(7, 12)
    t.seed.commit_checks(TIP, RUNNING)

    assert t.tick() == 0
    assert t.merged(12) == [True]


RERUNNING = SeededCheck("pending", "suite", attempt="2")


@pytest.mark.parametrize("others, named", [
    # Of the checks that did not pass, the one unfinished at its first attempt
    # is not named.
    ([PASSED, CANCELLED, ("pending", "nightly")], "suite, lint"),
    ([PASSED], "suite"),
], ids=["a failing base", "a green base a human reruns"])
def test_a_base_being_rerun_holds_its_queue_until_the_rerun_has_passed(t, capsys, others, named):
    t.unwatched()
    t.approved(7, 12)
    t.base(TIP, OLDER)
    t.seed.commit_checks(TIP, RERUNNING, *others)
    t.seed.commit_checks(OLDER, PASSED)
    before = t.seed.settled()

    assert t.tick(gh_class=Claimless) == 0
    assert t.seed.settled() == before
    assert capsys.readouterr().err == (
        "orch: the merge queue of main waits: its CI fails at %s: %s\n" % (TIP, named))

    t.seed.commit_checks(TIP, PASSED, SeededCheck("pass", "suite", attempt="2"))
    assert t.tick() == 0
    assert t.merged(12) == [True]


def test_a_base_whose_unfinished_check_is_outside_actions_is_not_being_rerun(t):
    t.approved(7, 12)
    t.base(TIP, OLDER)
    t.seed.commit_checks(TIP, SeededCheck("pending", "deploy", attempt=""),
                         SeededCheck("fail", "suite", attempt="2"))
    t.seed.commit_checks(OLDER, PASSED)

    assert t.tick() == 0
    assert t.merged(12) == [True]


def newer_commit_runs(t, pr):
    """The checks of PR #<pr> failed, and those of a newer commit of main still run."""
    t.seed.checks(pr, "all", "failing")
    t.base(TIP, OLDER)
    t.seed.commit_checks(TIP, RUNNING)
    t.seed.commit_checks(OLDER, PASSED)


def test_a_failing_pr_waits_while_a_newer_base_commit_still_runs_checks(t, capsys):
    t.approved(7, 12)
    newer_commit_runs(t, 12)

    assert t.tick(gh_class=Claimless) == 0
    assert (t.labels(7), t.seed.comments_of(7)) == (["orch:done"], [])
    assert capsys.readouterr().err == ""


# --- the merge stop ---------------------------------------------------------------


def stop_text(why):
    """The whole merge stop comment setting PR #12 aside for <why>."""
    return marker_of("failure", "merge") + (
        "\nAutopilot failed in the merge: PR #12 is set aside from the merge queue: %s\n\nThe"
        " issue is labelled needs-human; nothing is retried automatically except a usage-limit"
        " stop labelled `orch:limited`. Remove the label to have the watcher start the merge"
        " again.\n" % why)


def assert_set_aside(t, why):
    """Issue #7 carries one merge stop, for <why>, its claim released, and
    PR #12, still approved, is not merged."""
    assert t.seed.comments_of(7) == [stop_text(why)]
    assert (t.labels(7), t.seed.claim_held(7)) == (["needs-human", "orch:done"], False)
    assert (t.merged(12), t.seed.pr_labels_of(12)) == ([False], [LABEL])


CHECKS_FAILED = "its checks failed: `build`, `test`"
# The gh fake's oddly named checks as a comment shows them.
ODD_NAMES = "`@octocat/build`, ``te`st``"


def failing(t, answer="tworuns"):
    """PR #12 of issue #7 approved, its failed checks those of the gh fake's
    <answer>."""
    t.approved(7, 12)
    t.seed.checks(12, "all", answer)


@pytest.mark.parametrize("answer, why", [
    ("tworuns", CHECKS_FAILED),
    ("oddnames", "its checks failed: " + ODD_NAMES),
    ("namelessfail", "its checks failed: a check with no name"),
], ids=["plain names", "an @ and a backtick in them", "no name"])
def test_a_failing_pr_is_set_aside_naming_its_failed_checks_and_the_queue_goes_on(
        t, capsys, answer, why):
    failing(t, answer)
    t.approved(8, 13)

    assert t.tick() == 0
    assert_set_aside(t, why)
    assert t.merged(13) == [False]
    assert capsys.readouterr().err == ""

    assert t.tick() == 0
    assert_set_aside(t, why)
    assert t.merged(13) == [True]


def test_a_pr_the_base_s_protection_blocks_is_set_aside_not_merged_past_it(t):
    t.approved(7, 12)
    # The fake merges it all the same, as GitHub does for an exempt admin.
    t.seed.pr_merge_state(12, "BLOCKED")

    assert t.tick() == 0
    assert t.merged(12) == [False]
    assert_set_aside(t, "the protection of `main` blocks its merge, such as over a missing review"
                     " or a required check that has not reported")


def test_a_merge_github_refuses_sets_the_pr_aside_with_its_reason(t):
    refusal = "gh: Merge commits are not allowed on this repository. (HTTP 405)"
    t.approved(7, 12)
    t.seed.fail("adapter_pr_merge", refusal + "\n")

    assert t.tick() == 0
    assert_set_aside(t, "GitHub refused to merge it: `%s`" % refusal)


@pytest.mark.parametrize("change", [
    lambda t: t.seed.pr_head(12, OLDEST),
    lambda t: t.seed.pr_labels(12),
    lambda t: t.seed.labels(7, "orch:done", "needs-human"),
    lambda t: t.seed.pr(12, "merged", "orch/7-widget", "main"),
    lambda t: t.seed.checks(12, "all", "green"),
], ids=["pushed to", "its approval withdrawn", "set aside by another watcher",
        "merged by another watcher", "its checks run again and green"])
def test_a_pr_that_changed_since_it_was_judged_is_not_set_aside(t, monkeypatch, change):
    failing(t)

    before_first_call(monkeypatch, TickCountingGh, "claim_create", lambda: change(t))
    assert t.tick() == 0
    assert (t.seed.comments_of(7), t.seed.claim_held(7)) == ([], False)


def test_a_setting_aside_whose_comment_fails_is_finished_by_the_next_tick(t, capsys):
    failing(t)
    t.seed.fail_times("adapter_issue_comment", 1, "HTTP 502")

    assert t.tick() == 0
    assert (t.labels(7), t.seed.claim_held(7)) == (["needs-human", "orch:done"], True)
    assert "orch: could not stop issue #7 - its claim stays held; the next tick tries again\n" in (
        capsys.readouterr().err)
    t.over(7)

    assert t.tick() == 0
    assert_set_aside(t, CHECKS_FAILED)


@pytest.mark.parametrize("change, held", [
    (lambda t: t.seed.fail_times("adapter_issue_comment", 1, "HTTP 502"), [(7, "merge")]),
    (lambda t: None, []),
    (lambda t: t.seed.pr_labels(12), []),
], ids=["its stop comment not posted", "its stop landed", "its PR no longer due"])
def test_a_setting_aside_is_listed_as_running_only_while_its_claim_stays_held(
        t, monkeypatch, change, held):
    failing(t)

    before_first_call(monkeypatch, TickCountingGh, "claim_create", lambda: change(t))
    assert t.tick() == 0
    running = json.loads(t.text("status.json"))["running"]["items"]
    assert [(item["issue"], item["phase"]) for item in running] == held


def test_a_set_aside_pr_is_listed_by_questions_and_tried_again_after_resume(t, capsys):
    failing(t)
    assert t.tick() == 0
    capsys.readouterr()

    assert orch_autopilot(t.seed, t.git, t.env, "questions") == 0
    assert capsys.readouterr().out == (
        "7\tstop\tmerge\thttps://github.com/o/r/issues/7#issuecomment-1\n")

    t.seed.checks(12, "all", "green")
    assert orch_autopilot(t.seed, t.git, t.env, "resume", "7") == 0
    assert t.tick() == 0
    assert t.merged(12) == [True]


# --- the longest waits ------------------------------------------------------------

HOUR = 3600
# review ci's grace, where ORCH_CI_GRACE sets no other.
GRACE = 60
# PR #12's wait file.
WAIT_FILE = "12-" + head_of(12)
PENDING_TOO_LONG = "an hour after it was up to date with its base, checks are still pending: "


def waiting(t, checks="pending"):
    """PR #12 of issue #7 approved, its checks answering <checks>, and one
    tick gone by, at NOW."""
    t.approved(7, 12)
    t.seed.checks(12, "all", checks)
    assert t.tick() == 0


@pytest.mark.parametrize("answer, names", [
    ("pending", "`build`"),
    ("oddpending", ODD_NAMES),
    ("nameless", "a check with no name"),
], ids=["a plain name", "an @ and a backtick in them", "no name"])
def test_checks_pending_after_an_hour_set_the_pr_aside_naming_them(t, answer, names):
    waiting(t, answer)

    t.after(HOUR - 1)
    assert t.tick() == 0
    assert (t.labels(7), t.seed.comments_of(7)) == (["orch:done"], [])

    t.after(HOUR)
    assert t.tick() == 0
    assert_set_aside(t, PENDING_TOO_LONG + names)


def test_a_failing_pr_waits_an_hour_at_most_for_the_base_s_running_checks(t):
    t.seed.commit_checks(TIP, RUNNING)
    waiting(t, "tworuns")

    t.after(HOUR - 1)
    assert t.tick() == 0
    assert t.seed.comments_of(7) == []

    t.after(HOUR)
    assert t.tick() == 0
    assert_set_aside(t, CHECKS_FAILED)


def test_a_mergeability_not_computed_after_an_hour_sets_the_pr_aside(t):
    t.approved(7, 12)
    t.seed.pr_mergeable(12, "UNKNOWN")
    assert t.tick() == 0

    t.after(HOUR - 1)
    assert t.tick() == 0
    assert t.seed.comments_of(7) == []

    t.after(HOUR)
    assert t.tick() == 0
    assert_set_aside(t, "an hour after it was up to date with its base, GitHub has still not"
                        " computed whether it can be merged")


@pytest.mark.parametrize("env, grace", [({}, GRACE), ({"ORCH_CI_GRACE": "600"}, 600)],
                         ids=["the default grace", "a grace set"])
def test_a_pr_with_no_checks_is_set_aside_once_review_ci_s_grace_has_passed(t, env, grace):
    # Nothing in the repo shows a sign of CI, and the grace is not skipped.
    t.env.update(env)
    waiting(t, "none")

    t.after(grace - 1)
    assert t.tick() == 0
    assert t.seed.comments_of(7) == []

    t.after(grace)
    assert t.tick() == 0
    assert_set_aside(t, "it has no checks, and the merge queue needs CI: it merges only what CI"
                        " has tested")


def test_removing_needs_human_starts_a_fresh_wait(t):
    waiting(t)
    t.after(HOUR)
    assert t.tick() == 0
    assert (t.labels(7), t.kept("merge-wait")) == (["needs-human", "orch:done"], [])

    # Lifted before any tick has seen it.
    t.seed.labels(7, "orch:done")
    assert t.tick() == 0
    t.after(2 * HOUR - 1)
    assert t.tick() == 0
    assert (t.labels(7), len(t.seed.comments_of(7))) == (["orch:done"], 1)

    t.after(2 * HOUR)
    assert t.tick() == 0
    assert (t.labels(7), len(t.seed.comments_of(7))) == (["needs-human", "orch:done"], 2)


def test_a_merge_ends_the_wait(t):
    waiting(t)
    assert t.kept("merge-wait") == [WAIT_FILE]

    t.seed.checks(12, "all", "green")
    assert t.tick() == 0
    assert (t.merged(12), t.kept("merge-wait")) == ([True], [])


@pytest.mark.parametrize("change", [
    lambda t: t.seed.pr(12, "closed", "orch/7-widget", "main"),
    lambda t: t.seed.pr_labels(12),
    lambda t: t.seed.labels(7, "orch:done", "needs-human"),
    lambda t: t.seed.pr_head(12, OLDEST),
    lambda t: t.seed.issue(7, "closed", "orch:done"),
], ids=["closed", "its approval taken off", "its issue waiting on the human", "pushed to",
        "its issue closed"])
def test_a_tick_that_finds_the_pr_out_of_the_queue_ends_its_wait(t, change):
    waiting(t)
    t.approved(8, 13)
    t.seed.checks(13, "all", "pending")
    change(t)

    assert t.tick() == 0
    assert [name for name in t.kept("merge-wait") if name.startswith("12-")] == []


def test_a_label_removed_and_added_back_between_two_ticks_starts_a_fresh_wait(t):
    waiting(t)
    t.seed.pr_labels(12)
    t.seed.pr_labelled(12, LABEL, "ann", iso(NOW + 60))

    t.after(HOUR)
    assert t.tick() == 0
    assert (t.labels(7), t.seed.comments_of(7)) == (["orch:done"], [])
    assert t.text("merge-wait/" + WAIT_FILE) == "%d\n" % (NOW + HOUR)


@pytest.mark.parametrize("text", [None, "", "soon\n", "%d\n" % (NOW + 9 * HOUR)],
                         ids=["lost", "empty", "no epoch", "dated in the future"])
def test_a_lost_wait_file_only_starts_the_wait_again(t, capsys, text):
    waiting(t)
    os.remove(t.path("merge-wait", WAIT_FILE))
    if text is not None:
        t.put("merge-wait/" + WAIT_FILE, text)

    t.after(HOUR)
    assert t.tick() == 0
    assert (t.labels(7), t.text("merge-wait/" + WAIT_FILE)) == (
        ["orch:done"], "%d\n" % (NOW + HOUR))
    assert capsys.readouterr().err == ""

    t.after(2 * HOUR)
    assert t.tick() == 0
    assert_set_aside(t, PENDING_TOO_LONG + "`build`")


def test_a_wait_file_that_cannot_be_written_is_warned_of_and_the_queue_waits(t, capsys):
    # A directory in its place, which no file can be renamed over.
    os.makedirs(t.path("merge-wait", WAIT_FILE))
    waiting(t, "none")

    t.after(HOUR)
    assert t.tick() == 0
    assert (t.labels(7), t.seed.comments_of(7)) == (["orch:done"], [])
    assert capsys.readouterr().err == 2 * (
        "orch: could not write the wait file %s: PR #12 waits with no limit until it can be\n"
        % t.path("merge-wait", WAIT_FILE))


def test_a_wait_file_that_cannot_be_removed_is_warned_of_and_tried_again(t, capsys):
    # A directory in its place, which no removal of a file takes away.
    blocked = t.path("merge-wait", WAIT_FILE)
    os.makedirs(blocked)
    failing(t)
    unremoved = "orch: could not remove the wait file %s: " % blocked

    for _ in range(2):
        assert t.tick() == 0
        assert_set_aside(t, CHECKS_FAILED)
        err = capsys.readouterr().err
        assert err.startswith(unremoved) and err.endswith(" - the next tick tries again\n")
        assert err.count("\n") == 1

    os.rmdir(blocked)
    t.put("merge-wait/" + WAIT_FILE, "%d\n" % NOW)
    assert t.tick() == 0
    assert (t.kept("merge-wait"), capsys.readouterr().err) == ([], "")


def test_wait_files_that_cannot_be_listed_are_warned_of_and_the_queue_goes_on(t, capsys):
    t.approved(7, 12)
    t.put("merge-wait", "")

    assert t.tick() == 0
    assert "orch: could not list the wait files in %s: " % t.path("merge-wait") in (
        capsys.readouterr().err)
    assert t.merged(12) == [True]


@pytest.mark.parametrize("operation", [
    "adapter_prs_open_labelled", "adapter_issues_state_labels", "adapter_commits_with_checks",
    "adapter_commit_checks", "adapter_commits_compared", "adapter_pr_look"])
def test_a_failed_read_neither_starts_nor_ends_a_wait(t, operation):
    t.unwatched()
    t.approved(7, 12)
    t.seed.commit_checks(TIP, PASSED)
    t.seed.checks(12, "all", "pending")
    t.seed.fail_times(operation, 1, "HTTP 502")
    assert t.tick() == 0
    assert t.kept("merge-wait") == []

    t.after(60)
    assert t.tick() == 0
    assert t.text("merge-wait/" + WAIT_FILE) == "%d\n" % (NOW + 60)

    t.after(120)
    t.seed.fail_times(operation, 1, "HTTP 502")
    assert t.tick() == 0
    assert t.text("merge-wait/" + WAIT_FILE) == "%d\n" % (NOW + 60)


def test_a_grace_that_is_no_number_stops_the_tick_before_any_github_call(t, capsys):
    t.env["ORCH_CI_GRACE"] = "oops"

    assert t.tick() == 1
    assert capsys.readouterr().err == "orch: ORCH_CI_GRACE is not a number: oops\n"
    assert t.gh.claim_reads == 0


# --- letting the base settle after a merge ----------------------------------------

# The commit PR #13 is merged by, and the release commit that follows it.
MERGE_COMMIT, RELEASE = "4" * 40, "5" * 40


def main_at(t, *shas):
    """Main moved on to <shas>, newest first, the head of PR #12 behind it."""
    t.base(*shas)
    t.seed.compared(shas[0], head_of(12), "diverged")


def merged_with_none_next(t, gh_class=TickCountingGh):
    """A tick at NOW has merged PR #13 into main by MERGE_COMMIT, now main's
    tip."""
    t.approved(8, 13)
    t.seed.pr_merge_commit(13, MERGE_COMMIT)
    assert t.tick(gh_class=gh_class) == 0
    assert t.merged(13) == [True]
    main_at(t, MERGE_COMMIT, TIP)


def merged_before_the_next(t, gh_class=TickCountingGh):
    """The merge of merged_with_none_next, with PR #12 of issue #7, behind
    main, next."""
    t.behind(7, 12)
    merged_with_none_next(t, gh_class)
    assert t.merged(12) == [False]


def released(t):
    """The release commit has landed on main, on top of MERGE_COMMIT."""
    main_at(t, RELEASE, MERGE_COMMIT, TIP)
    t.git.seed("is_ancestor", MERGE_COMMIT, RELEASE, answer=True)


def assert_sync_waits(t):
    """A tick takes no step on PR #12, whose sync is next."""
    assert t.tick(gh_class=Claimless) == 0
    assert (t.labels(7), t.seed.comments_of(7)) == (["orch:done"], [])


def test_no_pr_is_synced_after_a_merge_until_30_seconds_have_passed(t, capsys):
    merged_before_the_next(t)
    capsys.readouterr()
    t.git.seed("is_ancestor", MERGE_COMMIT, MERGE_COMMIT, answer=True)

    assert_sync_waits(t)
    t.after(29)
    assert_sync_waits(t)
    assert capsys.readouterr().err == ""

    t.after(30)
    assert t.tick() == 0
    assert_sync_was_due(t)


def test_the_next_pr_is_synced_once_its_base_has_a_commit_newer_than_the_merge(t):
    merged_before_the_next(t)

    released(t)
    t.after(1)
    assert t.tick() == 0
    assert_sync_was_due(t)


def test_a_base_read_at_a_commit_without_the_merge_has_not_settled(t):
    merged_before_the_next(t)
    # An origin that serves main as it was before the merge.
    main_at(t, OLDER)
    t.git.seed("is_ancestor", MERGE_COMMIT, OLDER, answer=False)

    t.after(29)
    assert_sync_waits(t)


class NamelessGh(TickCountingGh):
    """A GitHub whose answer to a merge names no commit."""

    def pr_merge(self, n, sha):
        super().pr_merge(n, sha)
        return Merged("")


def test_after_a_merge_whose_commit_github_did_not_name_only_the_30_seconds_count(t):
    merged_before_the_next(t, gh_class=NamelessGh)
    released(t)

    t.after(29)
    assert_sync_waits(t)
    t.after(30)
    assert t.tick() == 0
    assert_sync_was_due(t)


SETTLE_FILE = "merge-settle/main"


@pytest.mark.parametrize("text", [
    None, "", "soon\n", "%d %s\n" % (NOW + 9 * HOUR, MERGE_COMMIT),
    # More digits than the 4300 that Python's int takes by default.
    "%s %s\n" % ("1" * 5000, MERGE_COMMIT),
], ids=["lost", "empty", "no epoch", "dated in the future", "an epoch of 5000 digits"])
def test_after_a_merge_whose_record_is_lost_the_next_pr_is_synced_at_once(t, capsys, text):
    merged_before_the_next(t)
    os.remove(t.path(SETTLE_FILE))
    if text is not None:
        t.put(SETTLE_FILE, text)
    capsys.readouterr()

    assert t.tick() == 0
    assert_sync_was_due(t)
    assert capsys.readouterr().err == ""


def test_a_merge_whose_record_cannot_be_written_is_warned_of_and_holds_no_sync(t, capsys):
    # A directory in its place, which no file can be renamed over.
    os.makedirs(t.path(SETTLE_FILE))
    merged_before_the_next(t)
    assert capsys.readouterr().err == (
        "orch: could not write the settle file %s: the next PR may be synced with main before a"
        " release commit lands on it\n" % t.path(SETTLE_FILE))

    assert t.tick() == 0
    assert_sync_was_due(t)


def test_a_merge_github_did_not_answer_holds_no_sync(t):
    merged_before_the_next(t, gh_class=SilentGh)

    assert t.tick() == 0
    assert_sync_was_due(t)


NOT_FETCHED = ("orch: could not tell whether main has settled since the last merge: could not fetch"
               " main: fatal: no route - the next step tries again\n")


def test_a_base_that_cannot_be_fetched_is_warned_of_and_has_not_settled(t, capsys, monkeypatch):
    merged_before_the_next(t)
    released(t)
    capsys.readouterr()

    t.after(29)
    # Origin becomes unreachable as the PR is compared with its base, which is
    # once the turn has fetched that base.
    before_first_call(monkeypatch, Claimless, "commits_compared", lambda: t.git.seed(
        "fetch_branch", "main", answer=GitFailure(128, "fatal: no route\n")))
    assert t.tick(gh_class=Claimless) == 0
    assert t.seed.comments_of(7) == []
    assert capsys.readouterr().err == NOT_FETCHED


def test_a_wait_that_is_over_needs_no_fetch_of_the_base(t, monkeypatch):
    merged_before_the_next(t)

    t.after(30)
    # Origin becomes unreachable as the PR is compared with its base, and
    # reachable again as a claim is taken.
    before_first_call(monkeypatch, TickCountingGh, "commits_compared", lambda: t.git.seed(
        "fetch_branch", "main", answer=GitFailure(128, "fatal: no route\n")))
    before_first_call(monkeypatch, TickCountingGh, "claim_create",
                      lambda: t.git.seed("fetch_branch", "main", answer=None))
    assert t.tick() == 0
    assert_sync_was_due(t)


def test_a_merge_holds_the_syncs_with_its_own_base_alone(t):
    t.base(OLDER, name="feature/uat")
    t.approved(8, 13, base="feature/uat", tip=OLDER)
    t.seed.pr_merge_commit(13, MERGE_COMMIT)
    assert t.tick() == 0
    assert t.merged(13) == [True]

    t.base(MERGE_COMMIT, OLDER, name="feature/uat")
    t.approved(9, 14, base="feature/uat", tip=OLDER)
    t.seed.compared(MERGE_COMMIT, head_of(14), "diverged")
    t.behind(7, 12)
    assert t.tick() == 0
    assert_sync_was_due(t)
    assert (t.labels(9), t.seed.comments_of(9)) == (["orch:done"], [])


# --- the merge's other answers ----------------------------------------------------


def test_a_merge_refused_because_the_head_moved_is_left_to_the_withdrawal(t, capsys):
    t.approved(7, 12)

    class Pushed(TickCountingGh):
        """A GitHub on which somebody pushes just before the merge call."""

        def pr_merge(self, n, sha):
            t.seed.pr_head(12, OLDEST)
            return super().pr_merge(n, sha)

    assert t.tick(gh_class=Pushed) == 0
    assert_untouched(t)
    assert t.merged(12) == [False]
    assert capsys.readouterr().err == (
        "orch: PR #12: not merged: its head is no longer %s\n" % head_of(12))

    assert t.tick() == 0
    assert t.seed.pr_labels_of(12) == []


class SilentGh(TickCountingGh):
    """A GitHub that merges a PR and never answers so."""

    def pr_merge(self, n, sha):
        super().pr_merge(n, sha)
        raise GhFailed("HTTP 502\n")


NO_ANSWER = ("orch: PR #12: GitHub did not answer its merge: HTTP 502 - the next tick finds"
             " whether it merged\n")


def test_an_unanswered_merge_that_landed_leaves_the_queue_with_no_stop(t, capsys):
    t.approved(7, 12)

    assert t.tick(gh_class=SilentGh) == 0
    assert capsys.readouterr().err == NO_ANSWER

    assert t.tick() == 0
    assert (t.merged(12), t.labels(7), t.seed.comments_of(7)) == ([True], ["orch:done"], [])
    assert t.seed.claim_held(7) is False


def test_an_unanswered_merge_that_did_not_land_is_made_by_the_next_tick(t, capsys):
    t.approved(7, 12)
    t.seed.fail_times("adapter_pr_merge", 1, "HTTP 502\n")

    assert t.tick() == 0
    assert (t.merged(12), t.labels(7), t.seed.claim_held(7)) == ([False], ["orch:done"], False)
    assert capsys.readouterr().err == NO_ANSWER

    assert t.tick() == 0
    assert t.merged(12) == [True]


# --- failed reads -----------------------------------------------------------------


@pytest.mark.parametrize("fail, reason", [
    (lambda t: t.git.seed("fetch_branch", "main", answer=GitFailure(128, "fatal: no route\n")),
     "could not fetch main: fatal: no route"),
    (lambda t: t.base(), "git could not list the commits of main"),
    (lambda t: t.seed.fail("adapter_commits_with_checks", "HTTP 502"), "HTTP 502"),
    (lambda t: (t.seed.commit_checks(TIP, PASSED),
                t.seed.fail("adapter_commit_checks", "HTTP 502")), "HTTP 502"),
    (lambda t: t.seed.fail("adapter_commits_compared", "HTTP 502"), "HTTP 502"),
    (lambda t: t.seed.fail(LOOK, "HTTP 502"), "HTTP 502"),
], ids=["the fetch", "the base's commits", "which base commits have checks",
        "the base's checks", "the comparison", "the look at the PR"])
def test_a_failed_read_changes_nothing_and_logs_one_line(t, capsys, fail, reason):
    t.unwatched()
    t.approved(7, 12)
    fail(t)
    before = t.seed.settled()

    assert t.tick(gh_class=Claimless) == 0
    assert t.seed.settled() == before
    assert capsys.readouterr().err == (
        "orch: PR #12: could not judge its turn: %s - the merge queue of main waits for the next"
        " tick\n" % reason)


def test_a_failed_read_under_the_claim_merges_nothing_and_logs_one_line(t, capsys, monkeypatch):
    t.approved(7, 12)

    before_first_call(monkeypatch, TickCountingGh, "claim_create",
                      lambda: t.seed.fail_times("adapter_pr_for_approval", 1, "HTTP 502"))
    assert t.tick() == 0
    assert (t.merged(12), t.labels(7), t.seed.claim_held(7)) == ([False], ["orch:done"], False)
    assert capsys.readouterr().err == (
        "orch: PR #12: could not merge it: HTTP 502 - the next tick tries again\n")

    assert t.tick() == 0
    assert t.merged(12) == [True]


@pytest.mark.parametrize("stderr, reason, other_merged", [
    ("HTTP 502", "HTTP 502", True),
    (API_LIMIT + "\n", GITHUB_LIMIT_LINE % iso(NOW + 900), False),
], ids=["a failure", "a GitHub limit, which ends the queue part"])
def test_a_look_that_fails_under_the_claim_neither_merges_nor_sets_aside(
        t, capsys, monkeypatch, stderr, reason, other_merged):
    t.base(OLDER, name="uat")
    t.approved(7, 12)
    t.approved(8, 13, base="uat", tip=OLDER)

    before_first_call(monkeypatch, TickCountingGh, "claim_create",
                      lambda: t.seed.fail_times(LOOK, 1, stderr))
    assert t.tick() == 0
    assert t.merged(12, 13) == [False, other_merged]
    assert (t.labels(7), t.seed.comments_of(7), t.seed.claim_held(7)) == (
        ["orch:done"], [], False)
    assert capsys.readouterr().err.splitlines()[0] == (
        "orch: PR #12: could not judge its turn again: %s - the next tick tries again" % reason)


# --- the claim --------------------------------------------------------------------


def test_a_step_claims_the_issue_at_the_phase_word_merge_before_it_merges(t):
    t.approved(7, 12)
    seen = []

    class Watched(TickCountingGh):
        def pr_merge(self, n, sha):
            seen.extend(self.claim_list())
            return super().pr_merge(n, sha)

    assert t.tick(gh_class=Watched) == 0
    assert [(claim.issue, claim.host, claim.phase) for claim in seen] == [
        ("7", "this-host", "merge")]


def test_a_claim_another_watcher_wins_ends_the_step_silently(t, capsys):
    t.approved(7, 12)

    class Losing(TickCountingGh):
        def claim_create(self, *claim):
            return False

    assert t.tick(gh_class=Losing) == 0
    assert (t.merged(12), capsys.readouterr().err) == ([False], "")


def test_a_claim_that_cannot_be_created_is_warned_of_and_the_tick_goes_on(t, capsys):
    t.base(OLDER, name="uat")
    t.approved(7, 12)
    t.approved(8, 13, base="uat", tip=OLDER)
    t.seed.fail_times("adapter_claim_create", 1, "HTTP 500 push")

    assert t.tick() == 0
    assert t.merged(12, 13) == [False, True]
    assert capsys.readouterr().err == (
        "orch: could not claim issue #7 to merge PR #12: HTTP 500 push - the next tick tries"
        " again\n")


@pytest.mark.parametrize("record", [None, ""], ids=["no stop record", "one that opened no stop"])
def test_a_stale_merge_claim_is_released_with_no_stop_and_the_same_tick_carries_on(
        t, capsys, record):
    t.approved(7, 12)
    t.claim(7, phase="merge")
    if record is not None:
        t.put("run/7.stop", record)

    assert t.tick() == 0
    assert t.merged(12) == [True]
    assert_untouched(t)
    assert capsys.readouterr().err == ""


def test_a_release_that_fails_is_warned_of_and_tried_again_by_each_next_tick(t, capsys):
    t.approved(7, 12)
    t.seed.fail_times("adapter_claim_delete", 2, "HTTP 500 push")
    held = ("orch: could not release the merge claim on issue #7: HTTP 500 push - the next tick"
            " tries again\n")

    for _ in range(2):
        assert t.tick() == 0
        assert (t.seed.claim_held(7), capsys.readouterr().err) == (True, held)
        running = json.loads(t.text("status.json"))["running"]["items"]
        assert [(item["issue"], item["phase"]) for item in running] == [(7, "merge")]
        t.over(7)

    assert t.tick() == 0
    assert_untouched(t)


def test_a_claim_a_step_leaves_held_started_when_the_claim_on_origin_says(t):
    t.approved(7, 12)
    t.seed.fail_times("adapter_claim_delete", 1, "HTTP 500 push")
    t.ticking()

    assert t.tick() == 0
    assert_running_as_on_origin(t, 7)


def test_a_step_s_claim_takes_no_place_from_a_session_unless_it_stays_held(t):
    t.set("cap", "1")
    t.approved(7, 12)
    t.seed.issue(5, "open", "orch:spec")
    t.seed.fail_times("adapter_claim_delete", 1, "HTTP 500 push")

    assert t.tick() == 0
    assert (t.merged(12), t.seed.claim_held(5)) == ([True], False)


# --- the pauses -------------------------------------------------------------------


@pytest.mark.parametrize("name, merged", [
    ("limit", True), ("github-limit", False), ("github-early-core", False),
    ("github-early-graphql", False),
])
def test_of_the_pauses_only_a_usage_limit_s_does_not_hold_the_queue(t, name, merged):
    t.approved(7, 12)
    t.pause(name, NOW + 600)

    assert t.tick() == 0
    assert t.merged(12) == [merged]


def test_a_github_limit_met_on_one_base_ends_the_queue_before_the_next(t):
    t.base(OLDER, name="uat")
    t.approved(7, 12)
    t.approved(8, 13, base="uat", tip=OLDER)
    t.seed.fail_times(LOOK, 1, API_LIMIT + "\n")

    assert t.tick() == 0
    assert t.merged(12, 13) == [False, False]


def test_a_failed_label_check_stops_the_tick_before_the_step_s_claim(t, capsys):
    failing(t)
    t.seed.fail("adapter_labels_detail", "HTTP 502")

    assert t.tick(gh_class=Claimless) == 1
    assert t.seed.comments_of(7) == []


# --- the queue between two ticks ----------------------------------------------------

LOOK = "adapter_pr_look"
LOOK_RECORD = "queue-look"


def main_settles(t):
    """The look record says main has yet to settle, which the next look finds it has, so
    the queue part runs between two ticks."""
    t.put(LOOK_RECORD, '{"waited": {}, "settling": ["main"], "done": []}\n')


def between(t, seconds=15, gh_class=OperationsGh):
    """`orch.sh autopilot tick --queue`, <seconds> past NOW: the GitHub
    operations it asked for."""
    t.after(seconds)
    assert t.tick("--queue", gh_class=gh_class) == 0
    return t.gh.operations


def two_waiting(t):
    """PR #12 of issue #7 into main and PR #13 of issue #8 into uat approved,
    both waiting for their checks since a tick at NOW."""
    t.base(OLDER, name="uat")
    t.approved(8, 13, base="uat", tip=OLDER)
    t.seed.checks(13, "all", "pending")
    waiting(t)


def one_waiting_beside_a_settling_base(t):
    """PR #14 of issue #9 into uat approved and waiting for its checks, and main
    yet to settle after merged_before_the_next's merge."""
    t.base(OLDER, name="uat")
    t.approved(9, 14, base="uat", tip=OLDER)
    t.seed.checks(14, "all", "pending")
    merged_before_the_next(t)


def test_a_waiting_pr_is_merged_once_its_checks_have_finished(t, capsys):
    waiting(t)
    t.seed.checks(12, "all", "green")

    between(t)
    assert (t.merged(12), t.seed.claim_held(7), t.kept("merge-wait")) == ([True], False, [])
    assert capsys.readouterr() == ("PR #12: merged into main at %s\n" % head_of(12), "")


def test_a_claim_a_step_leaves_held_between_two_ticks_leaves_running_as_the_last_tick_wrote_it(t):
    t.claim(99, host="other-host")
    waiting(t)
    before = status(t)["running"]
    t.seed.checks(12, "all", "green")
    t.seed.fail_times("adapter_claim_delete", 1, "HTTP 500 push")

    between(t)
    assert (t.merged(12), t.seed.claim_held(7)) == ([True], True)
    assert [item["issue"] for item in before["items"]] == [99]
    assert status(t)["running"] == before


def test_a_waiting_pr_is_merged_while_a_check_that_is_not_required_is_pending(t):
    t.approved(7, 12)
    t.seed.checks(12, "required", "pending")
    t.seed.checks(12, "all", "pending")
    assert t.tick() == 0
    t.seed.checks(12, "required", "green")

    between(t)
    assert t.merged(12) == [True]


def test_a_waiting_pr_is_set_aside_once_its_checks_have_failed(t):
    waiting(t)
    t.seed.checks(12, "all", "tworuns")

    between(t)
    assert_set_aside(t, CHECKS_FAILED)


@pytest.mark.parametrize("still", [
    lambda t: t.seed.checks(12, "all", "pending"),
    lambda t: t.seed.checks(12, "all", "none"),
    lambda t: t.seed.pr_mergeable(12, "UNKNOWN"),
], ids=["pending checks", "no checks yet", "a mergeability not computed yet"])
def test_a_pr_still_waited_for_costs_one_request_each_time_and_writes_nothing(t, capsys, still):
    t.approved(7, 12)
    still(t)
    assert t.tick() == 0
    before = t.seed.settled()

    assert [between(t, seconds) for seconds in (15, 30)] == [[LOOK], [LOOK]]
    assert t.seed.settled() == before
    assert capsys.readouterr() == ("", "")


def test_with_no_pr_waited_for_no_github_call_is_made(t):
    assert t.tick() == 0
    assert between(t) == []

    waiting(t)
    t.seed.checks(12, "all", "green")
    between(t)
    assert t.merged(12) == [True]
    assert between(t, 30) == []


@pytest.mark.parametrize("held", [
    lambda t: t.seed.commit_checks(TIP, FAILED),
    lambda t: (t.seed.checks(12, "all", "tworuns"), t.seed.commit_checks(TIP, RUNNING)),
    lambda t: t.seed.labels(7, "orch:done", "orch:running"),
], ids=["its failing base", "its base's running checks", "a session"])
def test_a_pr_that_waits_for_something_else_than_its_own_ci_is_not_looked_at(t, held):
    t.approved(7, 12)
    held(t)
    t.full()

    assert t.tick() == 0
    assert between(t) == []


# What the queue part of a tick starts with.
QUEUE_PART = "adapter_prs_open_labelled"
# The upkeep's read of one PR alone, where the listing does not show that its approval stands.
READ_ALONE = "adapter_pr_for_approval"


@pytest.mark.parametrize("change", [
    gains_a_commit,
    lambda t: t.seed.pr_labels(12),
    lambda t: t.seed.pr(12, "closed", "orch/7-widget", "main"),
], ids=["pushed to", "its label removed", "closed"])
def test_a_waiting_pr_that_changed_starts_the_queue_part_once(t, change):
    waiting(t)
    change(t)

    assert QUEUE_PART in between(t)
    assert (t.merged(12), t.seed.pr_labels_of(12)) == ([False], [])
    assert between(t, 30) == []


def test_a_pr_approved_at_the_head_it_was_pushed_to_is_looked_at_there(t):
    waiting(t)
    gains_a_commit(t)
    t.git.seed("ancestry", TIP, OLDEST, answer=True)
    t.seed.pr_comment(12, "ann", iso(NOW), record_text(OLDEST))

    assert QUEUE_PART in between(t)
    assert between(t, 30) == [LOOK]


def test_a_reading_the_queue_part_judges_otherwise_waits_for_the_next_tick(t, capsys):
    waiting(t)
    t.seed.checks(12, "all", "green")
    t.seed.commit_checks(TIP, FAILED)

    assert QUEUE_PART in between(t)
    assert t.merged(12) == [False]
    assert "orch: the merge queue of main waits" in capsys.readouterr().err
    assert between(t, 30) == []

    t.seed.commit_checks(TIP, PASSED)
    t.after(60)
    assert t.tick() == 0
    assert t.merged(12) == [True]


def test_a_tick_that_died_leaves_nothing_to_look_at(t):
    t.seed.fail_times_after("adapter_issues_any_labelled_rows", 1, 1, "HTTP 502")
    waiting(t)
    t.after(60)
    assert t.tick() == 1

    assert between(t, 75) == []


def test_a_tick_a_github_pause_held_leaves_nothing_to_look_at(t):
    waiting(t)
    t.pause("github-limit", NOW + 65)
    t.after(60)
    assert t.tick() == 0

    assert between(t, 75) == []


def test_a_tick_that_met_a_github_limit_after_a_wait_leaves_nothing_to_look_at(t):
    # The first look is that of PR #12's turn.
    t.seed.fail_times_after(LOOK, 1, 1, API_LIMIT + "\n")
    two_waiting(t)
    assert t.text("github-limit") is not None

    assert between(t, HOUR + 1) == []


def test_a_child_that_died_leaves_nothing_to_look_at(t):
    waiting(t)
    t.seed.checks(12, "all", "green")
    t.seed.fail_times("adapter_claim_list", 1, "HTTP 502")
    t.after(15)
    assert t.tick("--queue") == 1

    assert between(t, 30) == []
    assert t.merged(12) == [False]


@pytest.mark.parametrize("text", [
    None, "", "soon\n", "[]\n", '{"waited": {}, "settling": ["main"]}\n',
    '{"waited": {"main": [12]}, "settling": ["main"], "done": []}\n',
    '{"waited": {"main": ["12", "abc"]}, "settling": ["main"], "done": []}\n',
    '{"waited": {}, "settling": [12], "done": []}\n',
], ids=["lost", "empty", "no JSON", "no record", "cut", "no head", "no number", "no base"])
def test_with_a_look_record_that_does_not_read_nothing_is_looked_at(t, capsys, text):
    waiting(t)
    os.remove(t.path(LOOK_RECORD))
    if text is not None:
        t.put(LOOK_RECORD, text)

    assert between(t) == []
    assert capsys.readouterr().err == ""


def test_with_a_look_record_that_cannot_be_read_nothing_is_looked_at(t, monkeypatch):
    waiting(t)
    unreadable(monkeypatch, t.path(LOOK_RECORD))

    assert between(t) == []


UNWRITTEN = ("orch: could not write the look record %s: the merge queue's PRs are not looked at"
             " before the next tick\n")


def test_a_look_record_a_tick_can_neither_remove_nor_write_is_warned_of(t, capsys):
    # A directory in its place, which no file can be renamed over.
    os.makedirs(t.path(LOOK_RECORD))
    waiting(t)

    unremoved, unwritten = capsys.readouterr().err.splitlines(keepends=True)
    assert unremoved.startswith("orch: could not remove the look record %s: "
                                % t.path(LOOK_RECORD))
    assert unwritten == UNWRITTEN % t.path(LOOK_RECORD)
    assert between(t) == []


def test_a_look_record_the_child_cannot_remove_is_warned_of_and_nothing_is_looked_at(
        t, capsys, monkeypatch):
    waiting(t)

    def refused(path):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr("orch.queue_look.rm_f_or_raise", refused)
    assert between(t) == []
    assert capsys.readouterr().err == (
        "orch: could not remove the look record %s: Permission denied\n" % t.path(LOOK_RECORD))


def test_a_look_record_the_child_cannot_write_is_warned_of_and_ends_the_looks(t, capsys):
    waiting(t)

    class Blocking(OperationsGh):
        """A GitHub during whose look a directory takes the record's place."""

        def pr_look(self, n):
            os.makedirs(t.path(LOOK_RECORD))
            return super().pr_look(n)

    assert between(t, gh_class=Blocking) == [LOOK]
    assert capsys.readouterr().err == UNWRITTEN % t.path(LOOK_RECORD)
    assert between(t, 30) == []


def test_a_failed_look_is_warned_of_and_not_made_again_before_the_next_tick(t, capsys):
    waiting(t)
    t.seed.fail_times(LOOK, 1, "HTTP 502")

    assert between(t) == [LOOK]
    assert capsys.readouterr().err == (
        "orch: PR #12: could not look at it: HTTP 502 - it is left to the next tick\n")
    assert between(t, 30) == []

    t.after(60)
    assert t.tick() == 0
    assert between(t, 75) == [LOOK]


@pytest.mark.parametrize("change", [
    lambda t: t.seed.fail_times(LOOK, 1, "HTTP 502"),
    lambda t: t.seed.pr_labels(12),
], ids=["the look failed", "the look started the queue part"])
def test_a_look_that_leaves_only_a_pr_done_with_leaves_no_look_record(t, change):
    waiting(t)
    change(t)

    between(t)
    assert t.text(LOOK_RECORD) is None


def look_ahead(pr):
    """A GitHub whose look at PR #<pr> between two ticks answers checks that
    passed, ahead of what the PR's turn, in the queue part it starts, reads."""

    class LookAhead(OperationsGh):
        def pr_look(self, n):
            look = super().pr_look(n)
            if n != pr or QUEUE_PART in self.operations:
                return look
            return look._replace(checks=[Check("pass", "build", "")])

    return LookAhead


@pytest.mark.parametrize("done_with", [
    lambda t: t.seed.fail_times(LOOK, 1, "HTTP 502"),
    lambda t: None,
], ids=["its look failed", "its reading started a queue part"])
def test_a_queue_part_for_one_base_brings_back_no_pr_done_with_on_another(t, done_with):
    two_waiting(t)
    done_with(t)
    # Of the two, the first look is at PR #12.
    between(t, gh_class=look_ahead(12))
    t.seed.checks(13, "all", "green")

    assert QUEUE_PART in between(t, 30)
    assert t.merged(12, 13) == [False, True]
    assert between(t, 45) == []


def test_a_pr_still_waited_for_on_another_base_is_looked_at_after_a_queue_part(t):
    two_waiting(t)
    t.seed.checks(12, "all", "green")

    assert QUEUE_PART in between(t)
    assert between(t, 30) == [LOOK]


def test_a_pr_a_queue_part_passes_over_on_another_base_is_looked_at_no_more(t):
    two_waiting(t)
    t.seed.checks(12, "all", "green")
    t.seed.labels(8, "orch:done", "needs-human")

    assert QUEUE_PART in between(t)
    assert between(t, 30) == []


def test_a_queue_part_whose_listing_fails_leaves_the_other_base_s_pr_looked_at(t):
    two_waiting(t)
    t.seed.checks(12, "all", "green")
    t.seed.fail_times(QUEUE_PART, 1, "HTTP 502")

    between(t)
    assert t.merged(12) == [False]
    assert between(t, 30) == [LOOK]


def test_a_github_limit_met_as_an_approval_is_read_leaves_the_other_base_s_pr_looked_at(t):
    two_waiting(t)
    # Its record is no longer of its head, so the upkeep reads PR #12 alone.
    gains_a_commit(t)
    t.seed.fail_times(READ_ALONE, 1, API_LIMIT + "\n")

    assert between(t)[-1] == READ_ALONE
    assert t.text("github-limit") is not None
    assert between(t, HOUR + 1) == [LOOK]


def test_a_queue_part_that_cannot_list_the_batch_branches_keeps_only_the_settling_base(
        t, monkeypatch):
    t.base(OLDEST, name="dev")
    t.approved(10, 15, base="dev", tip=OLDEST)
    t.seed.checks(15, "all", "pending")
    one_waiting_beside_a_settling_base(t)
    t.seed.checks(15, "all", "green")

    with monkeypatch.context() as unlisted:
        unlisted.setattr(t.git, "fetch_prune",
                         lambda *what: GitFailure(1, "fatal: no route\n"))
        assert QUEUE_PART in between(t)
    assert t.merged(14, 15) == [False, False]
    assert between(t, 20) == []

    released(t)
    assert QUEUE_PART in between(t, 29)
    assert_sync_was_due(t)


@pytest.mark.parametrize("name", ["github-limit", "github-early-core", "github-early-graphql"])
def test_a_github_pause_holds_the_look_and_leaves_the_record_as_it_is(t, capsys, name):
    waiting(t)
    record = t.text(LOOK_RECORD)
    t.pause(name, NOW + 20)

    assert between(t) == []
    assert (t.text(LOOK_RECORD), capsys.readouterr()) == (record, ("", ""))
    assert between(t, 30) == [LOOK]


def test_under_a_github_limit_pause_a_reserve_out_of_range_does_not_stop_the_look_s_run(
        t, capsys):
    waiting(t)
    record = t.text(LOOK_RECORD)
    t.pause("github-limit", NOW + 20)
    t.set("github-reserve", "100")

    assert between(t) == []
    assert (t.text(LOOK_RECORD), capsys.readouterr()) == (record, ("", ""))


def test_a_usage_pause_holds_neither_the_look_nor_the_queue_part(t):
    t.pause("limit", NOW + 600)
    waiting(t)
    t.seed.checks(12, "all", "green")

    between(t)
    assert t.merged(12) == [True]


def test_a_usage_pause_file_that_cannot_be_read_does_not_hold_the_look(t, monkeypatch):
    waiting(t)
    unreadable_pause(t, monkeypatch, "limit")

    assert between(t) == [LOOK]


def test_a_github_limit_a_look_meets_is_recorded_and_ends_the_looks(t):
    two_waiting(t)
    before = t.text("status.json")
    t.seed.checks(13, "all", "green")
    t.seed.fail_times(LOOK, 1, API_LIMIT + "\n")

    assert between(t) == [LOOK]
    assert t.text("github-limit") is not None
    assert t.text("status.json") == before
    assert t.merged(13) == [False]


def test_a_github_limit_met_after_a_look_that_found_a_wait_over_holds_the_queue_part(t):
    two_waiting(t)
    t.seed.checks(12, "all", "green")
    t.seed.fail_times_after(LOOK, 1, 1, API_LIMIT + "\n")

    assert between(t) == [LOOK, LOOK]
    assert t.merged(12) == [False]

    # The pause over, its reading has started no queue part yet.
    assert QUEUE_PART in between(t, HOUR + 1)
    assert t.merged(12) == [True]


def test_after_a_merge_the_first_run_to_find_the_base_settled_syncs_the_next_pr(t, capsys):
    merged_before_the_next(t)
    capsys.readouterr()
    assert between(t) == []
    assert (t.seed.comments_of(7), capsys.readouterr()) == ([], ("", ""))

    released(t)
    assert QUEUE_PART in between(t, 29)
    assert_sync_was_due(t)


def test_a_pr_approved_after_the_merge_is_synced_once_the_base_has_settled(t):
    merged_with_none_next(t)
    t.behind(7, 12)
    main_at(t, MERGE_COMMIT, TIP)

    assert between(t) == []
    assert QUEUE_PART in between(t, 30)
    assert_sync_was_due(t)


def test_one_merge_starts_the_queue_part_once(t):
    merged_with_none_next(t)
    released(t)

    assert QUEUE_PART in between(t)
    assert between(t, 30) == []


def test_after_a_merge_by_the_queue_part_too_the_next_pr_is_synced_once_settled(t):
    t.behind(7, 12)
    t.approved(8, 13)
    t.seed.checks(13, "all", "pending")
    t.seed.pr_merge_commit(13, MERGE_COMMIT)
    assert t.tick() == 0
    t.seed.checks(13, "all", "green")
    between(t)
    assert t.merged(12, 13) == [False, True]

    main_at(t, MERGE_COMMIT, TIP)
    assert between(t, 30) == []
    assert QUEUE_PART in between(t, 45)
    assert_sync_was_due(t)


def test_a_failed_fetch_of_a_settling_base_is_warned_of_and_tried_again_by_the_next_run(t, capsys):
    merged_before_the_next(t)
    released(t)
    t.git.seed("fetch_branch", "main", answer=GitFailure(128, "fatal: no route\n"))
    capsys.readouterr()

    assert between(t, 14) == []
    assert (t.seed.comments_of(7), capsys.readouterr().err) == ([], NOT_FETCHED)

    t.git.seed("fetch_branch", "main", answer=None)
    assert QUEUE_PART in between(t, 29)
    assert_sync_was_due(t)


def test_a_queue_part_for_another_base_leaves_a_settling_base_to_settle(t):
    one_waiting_beside_a_settling_base(t)
    t.seed.checks(14, "all", "green")

    assert QUEUE_PART in between(t)
    assert (t.merged(14), t.seed.comments_of(7)) == ([True], [])

    released(t)
    assert QUEUE_PART in between(t, 29)
    assert_sync_was_due(t)


def test_a_base_that_settles_during_another_base_s_queue_part_starts_none_of_its_own(t):
    one_waiting_beside_a_settling_base(t)
    t.seed.checks(14, "all", "failing")

    class Releasing(OperationsGh):
        """A GitHub on which the release commit lands as the queue part starts."""

        def prs_open_labelled(self, label):
            released(t)
            return super().prs_open_labelled(label)

    assert QUEUE_PART in between(t, gh_class=Releasing)
    assert_sync_was_due(t)
    assert between(t, 30) == []


@pytest.mark.parametrize("change", [
    lambda t: None,
    lambda t: t.seed.labels(7, "orch:done", "orch:running"),
    lambda t: t.seed.fail_times(QUEUE_PART, 1, "HTTP 502"),
    lambda t: os.remove(t.path(LOOK_RECORD)),
], ids=["the next PR held", "the next PR busy", "the approvals unread", "the look record lost"])
def test_a_tick_before_the_base_has_settled_leaves_it_to_settle(t, change):
    merged_before_the_next(t)
    t.full()
    change(t)
    t.after(10)
    assert t.tick() == 0
    t.seed.labels(7, "orch:done")

    released(t)
    assert QUEUE_PART in between(t, 25)
    assert_sync_was_due(t)


def test_a_tick_that_finds_the_base_settled_leaves_no_queue_part_to_run(t):
    merged_before_the_next(t)
    released(t)
    t.after(10)
    assert t.tick() == 0
    assert_sync_was_due(t)

    assert between(t, 25) == []


@pytest.mark.parametrize("name", ["github-limit", "github-early-core"])
def test_a_tick_a_github_pause_held_leaves_no_base_to_settle(t, name):
    merged_before_the_next(t)
    t.pause(name, NOW + 20)
    t.after(10)
    assert t.tick() == 0

    released(t)
    assert between(t, 25) == []


def test_an_early_pause_over_by_the_tick_s_end_leaves_the_base_to_settle(t, capsys):
    merged_before_the_next(t)
    t.pause("github-early-core", NOW + 20)
    t.after(10)
    capsys.readouterr()
    said = []

    def past_the_pause_once_it_is_named():
        said.append(capsys.readouterr().err)
        return NOW + (21 if "no issue is picked up until" in "".join(said) else 10)

    t.clock = past_the_pause_once_it_is_named
    assert t.tick(gh_class=OperationsGh) == 0
    assert QUEUE_PART not in t.gh.operations

    released(t)
    assert QUEUE_PART in between(t, 25)
    assert_sync_was_due(t)


def test_a_github_limit_a_look_meets_leaves_a_settled_base_to_the_next_run(t):
    one_waiting_beside_a_settling_base(t)
    released(t)
    t.seed.fail_times(LOOK, 1, API_LIMIT + "\n")

    assert between(t) == [LOOK]
    assert QUEUE_PART in between(t, HOUR + 1)
    assert_sync_was_due(t)


def test_between_ticks_only_the_queue_part_of_a_tick_runs(t):
    waiting(t)
    t.seed.checks(12, "all", "green")
    t.seed.issue(5, "open", "orch:spec")
    t.seed.issue(8, "open", "orch:done")
    t.open_pr(8, 13, mergeable="CONFLICTING")
    t.claim(9)
    t.after(15)
    t.stamp(None)

    assert t.tick("--queue") == 0
    assert t.merged(12) == [True]
    # No pickup, sync request, stale cleanup or housekeeping.
    assert (t.children.calls, t.seed.claim_held(5)) == ([], False)
    assert (t.labels(5), t.labels(8)) == (["orch:spec"], ["orch:done"])
    assert t.seed.claim_held(9) is True
    assert t.text("housekeeping") is None


def test_the_fix_unknown_for_a_failed_listing_is_warned_of_and_merges_nothing(t, capsys):
    waiting(t)
    t.seed.checks(12, "all", "green")
    t.seed.commit_checks(TIP, FAILED)
    t.seed.fail_times("adapter_issues_labelled_authored", 1, "HTTP 502")

    between(t)
    assert t.merged(12) == [False]
    assert ("orch: could not list the open issues labelled base-broken: HTTP 502 - no PR is taken"
            " for the fix of a failing base\n") in capsys.readouterr().err


@pytest.mark.parametrize("args", [("--bogus",), ("--queue", "x")])
def test_tick_refuses_any_argument_but_queue(t, capsys, args):
    assert t.tick(*args) == 1
    assert capsys.readouterr().err == "orch: usage: orch.sh autopilot tick [--queue]\n"
