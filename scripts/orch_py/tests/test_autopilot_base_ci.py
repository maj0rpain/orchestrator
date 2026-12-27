"""`orch.sh autopilot tick`'s sync detection reading CI: that of the PRs of
flows at orch:done and of their base branches. The sync requests held while a
base is failing, the base notice on a failing PR, the base's one reading a
tick, shared with the merge queue's, and the reads and the post that fail - run
in-process through autopilot.run on the tick fixture of
test_autopilot_merge_queue.py, against the gh fake on a tmp_path store and the
git fake, whose seeds are each base branch's first-parent chain. Each case
asserts the labels, comments and claims left, and the tick's messages."""
from __future__ import annotations

import pytest

from conftest import marker_of
from orch.gh import GhFailed
from orch.git import GitFailure
from test_autopilot_merge_queue import (CANCELLED, FAILED, OLDER, OLDEST, PASSED, RUNNING, TIP,
                                        Queue)
from test_autopilot_tick import TickCountingGh, head_of

NEWEST = "4" * 40


class Detected(Queue):
    """The merge queue's tick fixture with a PR of a flow at orch:done in reach
    of its helpers."""

    def pr(self, issue, pr, mergeable="MERGEABLE", checks="failing", base="main"):
        """Issue #issue open at orch:done and its PR #pr into <base>, with
        <mergeable> and its checks answering <checks>."""
        self.seed.issue(issue, "open", "orch:done")
        self.open_pr(issue, pr, mergeable, checks, base)


@pytest.fixture
def t(tmp_path, seed, proc, claude_bin, monkeypatch):
    # The tick enters the main checkout: the case's directory is restored
    # after it.
    monkeypatch.chdir(tmp_path)
    detected = Detected(tmp_path, seed, proc, claude_bin)
    detected.base(TIP)
    detected.full()
    detected.unwatched()
    return detected


# --- a conflicting PR ---------------------------------------------------------------


def test_a_conflicting_pr_gets_its_sync_request_only_once_its_base_is_not_failing(t, capsys):
    t.pr(7, 12, "CONFLICTING", "green")
    t.seed.commit_checks(TIP, PASSED, FAILED)
    before = t.seed.settled()

    assert t.tick() == 0
    assert t.seed.settled() == before
    assert capsys.readouterr().err == (
        "orch: PR #12: it conflicts with main, and no sync is requested while the CI of main fails"
        " at %s: suite\n" % TIP)

    t.seed.commit_checks(TIP, PASSED)
    assert t.tick() == 0
    assert t.labels(7) == ["orch:done", "orch:sync"]
    assert capsys.readouterr().err == ""


# --- the base notice ----------------------------------------------------------------


def notice_text(head, base_commit, *failed, repairs=""):
    """The whole base notice on a PR at <head>, naming <base_commit> of main
    and its <failed> checks, <repairs> its sentence on the open issue of that
    breakage."""
    return ("<!-- orch:base-notice %s -->\n"
            "The CI of this PR's base branch, `main`, is failing too, so this PR's failure may come"
            " from there.\n\nThe checks that failed at the base commit %s:\n\n```text\n%s```\n\n"
            "%sOnce the base branch is no longer failing, the watcher follows up: it syncs this PR"
            " with its base, or stops for the human when the failure turns out to be the PR's"
            " own.\n" % (head, base_commit, "".join("- %s\n" % name for name in failed), repairs))


def waits_line(pr, commit, failed):
    """The tick's line on the failing PR #pr, whose base main fails <failed>
    at <commit>."""
    return ("orch: PR #%d: its checks fail, and it waits while the CI of main fails at %s: %s\n"
            % (pr, commit, failed))


def test_a_failing_pr_on_a_failing_base_gets_one_notice_and_waits_with_no_label(t, capsys):
    t.pr(7, 12)
    t.seed.commit_checks(TIP, PASSED, FAILED, CANCELLED)

    assert t.tick() == 0
    assert t.seed.pr_comments_of(12) == [notice_text(head_of(12), TIP, "suite", "lint")]
    assert (t.labels(7), t.seed.comments_of(7)) == (["orch:done"], [])
    assert capsys.readouterr() == ("", waits_line(12, TIP, "suite, lint"))

    # The next tick, and one after a further failing base commit, add none.
    assert t.tick() == 0
    assert capsys.readouterr().err == waits_line(12, TIP, "suite, lint")
    t.base(NEWEST, TIP)
    t.seed.commit_checks(NEWEST, FAILED)
    assert t.tick() == 0
    assert capsys.readouterr().err == waits_line(12, NEWEST, "suite")
    assert len(t.seed.pr_comments_of(12)) == 1
    assert t.labels(7) == ["orch:done"]


def test_a_new_head_on_a_base_that_still_fails_gets_a_notice_of_its_own(t):
    t.pr(7, 12)
    t.seed.commit_checks(TIP, FAILED)
    assert t.tick() == 0

    t.seed.pr_head(12, NEWEST)
    assert t.tick() == 0
    assert t.seed.pr_comments_of(12) == [notice_text(head_of(12), TIP, "suite"),
                                         notice_text(NEWEST, TIP, "suite")]


def test_a_notice_by_someone_untrusted_does_not_count(t):
    t.pr(7, 12)
    t.seed.commit_checks(TIP, FAILED)
    forged = marker_of("base-notice", head_of(12)) + "\nNothing to see."
    t.seed.pr_comment(12, "eve", "2026-01-01T00:00:00Z", forged, "NONE")

    assert t.tick() == 0
    assert t.seed.pr_comments_of(12) == [forged, notice_text(head_of(12), TIP, "suite")]


def test_a_conflicting_pr_that_is_failing_too_gets_the_notice_with_its_one_line(t, capsys):
    t.pr(7, 12, "CONFLICTING")
    t.seed.commit_checks(TIP, FAILED)

    assert t.tick() == 0
    assert t.seed.pr_comments_of(12) == [notice_text(head_of(12), TIP, "suite")]
    assert t.labels(7) == ["orch:done"]
    assert capsys.readouterr().err == (
        "orch: PR #12: it conflicts with main, and no sync is requested while the CI of main fails"
        " at %s: suite\n" % TIP)


def test_a_notice_that_cannot_be_posted_is_warned_about_and_posted_by_the_next_tick(t, capsys):
    t.pr(7, 12)
    t.seed.commit_checks(TIP, FAILED)
    t.seed.fail_times("adapter_pr_comment", 1, "HTTP 502")

    assert t.tick() == 0
    assert t.seed.pr_comments_of(12) == []
    assert capsys.readouterr().err == waits_line(12, TIP, "suite") + (
        "orch: PR #12: could not post its base notice: HTTP 502 - the next tick tries again\n")

    assert t.tick() == 0
    assert t.seed.pr_comments_of(12) == [notice_text(head_of(12), TIP, "suite")]


def test_a_check_whose_name_holds_a_mention_stands_in_the_notice_s_code_block(t):
    t.pr(7, 12)
    t.seed.commit_checks(TIP, ("fail", "@octo ```"))

    assert t.tick() == 0
    notice = notice_text(head_of(12), TIP, "@octo ```")
    # A fence longer than the name's own backticks.
    assert t.seed.pr_comments_of(12) == [notice.replace(
        "```text\n- @octo ```\n```", "````text\n- @octo ```\n````")]


def test_a_failed_check_with_no_name_is_listed_in_the_notice_in_words(t):
    t.pr(7, 12)
    t.seed.commit_checks(TIP, FAILED, ("fail", ""))

    assert t.tick() == 0
    assert t.seed.pr_comments_of(12) == [
        notice_text(head_of(12), TIP, "suite", "a check with no name")]


# --- which PRs, and which failure -----------------------------------------------------


def test_a_pr_is_judged_against_its_own_base_branch(t):
    t.base(OLDER, name="uat")
    t.seed.commit_checks(TIP, FAILED)
    t.pr(7, 12, "CONFLICTING", base="uat")

    assert t.tick() == 0
    assert (t.labels(7), t.seed.pr_comments_of(12)) == (["orch:done", "orch:sync"], [])


def approved_and_failing(t):
    """PR #12 approved for merging, its checks failed."""
    t.approved(7, 12)
    t.seed.checks(12, "all", "failing")


@pytest.mark.parametrize("change", [
    approved_and_failing,
    lambda t: t.seed.labels(7, "orch:done", "needs-human"),
    lambda t: t.set("auto-sync", "false"),
], ids=["approved for merging", "its issue waiting on the human", "auto-sync off"])
def test_a_pr_that_sync_detection_does_not_act_on_gets_no_notice_and_no_line(t, capsys, change):
    t.pr(7, 12)
    t.seed.commit_checks(TIP, FAILED)
    change(t)
    before = t.seed.pr_comments_of(12)

    assert t.tick() == 0
    assert t.seed.pr_comments_of(12) == before
    assert "PR #12" not in capsys.readouterr().err


def test_a_failed_check_that_is_not_required_is_no_failing_pr_and_its_base_is_not_read(t, capsys):
    t.pr(7, 12)
    t.seed.checks(12, "required", "green")
    t.seed.commit_checks(TIP, FAILED)

    assert t.tick(gh_class=CountingGh) == 0
    assert (t.gh.readings, t.gh.commits_read, t.seed.pr_comments_of(12)) == ([], [], [])
    assert capsys.readouterr().err == ""


def test_base_commits_with_no_checks_or_only_a_skipped_one_beside_a_pass_hold_nothing(t):
    t.base(TIP, OLDER, OLDEST)
    # A version-bump commit at the tip, no check on it.
    t.seed.commit_checks(OLDER, PASSED, ("skipping", "suite"))
    t.seed.commit_checks(OLDEST, FAILED)
    t.pr(7, 12, "CONFLICTING")

    assert t.tick() == 0
    assert (t.labels(7), t.seed.pr_comments_of(12)) == (["orch:done", "orch:sync"], [])


def test_a_cancelled_check_under_a_commit_with_none_and_one_still_running_holds_the_sync(t):
    t.base(TIP, OLDER, OLDEST)
    t.seed.commit_checks(OLDER, PASSED, RUNNING)
    t.seed.commit_checks(OLDEST, PASSED, CANCELLED)
    t.pr(7, 12, "CONFLICTING")

    assert t.tick() == 0
    assert t.labels(7) == ["orch:done"]
    assert t.seed.pr_comments_of(12) == [notice_text(head_of(12), OLDEST, "lint")]


# --- how often a base's CI is read ----------------------------------------------------


class CountingGh(TickCountingGh):
    """The gh fake, keeping, in order, the commits whose checks were read and
    the commits each read of which have checks asked for, one such read a
    reading of a base's CI."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.commits_read = []
        self.readings = []

    def commits_with_checks(self, shas):
        self.readings.append(list(shas))
        return super().commits_with_checks(shas)

    def commit_checks(self, sha):
        self.commits_read.append(sha)
        return super().commit_checks(sha)


def test_with_no_failing_or_conflicting_pr_neither_checks_nor_base_are_read(t):
    t.pr(7, 12, checks="green")
    t.pr(8, 13, "UNKNOWN", "pending")
    t.pr(9, 14, checks="none")

    assert t.tick(gh_class=CountingGh) == 0
    assert (t.gh.readings, t.gh.commits_read) == ([], [])
    assert [t.seed.checks_reads(pr) for pr in (12, 13, 14)] == [0, 0, 0]


def test_a_base_with_no_checks_costs_one_read_and_none_of_a_single_commit_s_checks(t):
    t.base(TIP, OLDER, OLDEST)
    t.pr(7, 12, "CONFLICTING")

    assert t.tick(gh_class=CountingGh) == 0
    assert (t.gh.readings, t.gh.commits_read) == ([[TIP, OLDER, OLDEST]], [])
    assert t.labels(7) == ["orch:done", "orch:sync"]


def test_of_check_less_commits_before_a_checked_one_only_the_checked_one_is_read(t):
    t.base(TIP, OLDER, OLDEST)
    t.seed.commit_checks(OLDEST, FAILED)
    t.pr(7, 12)

    assert t.tick(gh_class=CountingGh) == 0
    assert (t.gh.readings, t.gh.commits_read) == ([[TIP, OLDER, OLDEST]], [OLDEST])
    assert t.seed.pr_comments_of(12) == [notice_text(head_of(12), OLDEST, "suite")]


def test_the_prs_on_one_base_share_one_reading_of_its_ci(t):
    t.pr(7, 12)
    t.pr(8, 13, "CONFLICTING")
    t.pr(9, 14)
    t.seed.commit_checks(TIP, FAILED)

    assert t.tick(gh_class=CountingGh) == 0
    assert (t.gh.readings, t.gh.commits_read) == ([[TIP]], [TIP])
    assert [len(t.seed.pr_comments_of(pr)) for pr in (12, 13, 14)] == [1, 1, 1]


def test_the_merge_queue_s_reading_of_the_base_is_taken_over(t, capsys):
    t.approved(6, 11)
    t.pr(7, 12)
    t.seed.commit_checks(TIP, FAILED)

    assert t.tick(gh_class=CountingGh) == 0
    assert (t.gh.readings, t.gh.commits_read) == ([[TIP]], [TIP])
    assert t.seed.pr_comments_of(12) == [notice_text(head_of(12), TIP, "suite")]


@pytest.mark.parametrize("answered", [True, False], ids=["merged", "merged with no answer"])
def test_a_base_the_queue_merged_into_is_read_again_and_its_new_tip_counts(t, answered):
    class Merging(CountingGh):
        """A GitHub on which a merge moves main to NEWEST, a commit that
        fails its CI."""

        def pr_merge(self, n, sha):
            answer = super().pr_merge(n, sha)
            t.base(NEWEST, TIP)
            if not answered:
                raise GhFailed("unexpected EOF\n")
            return answer

    t.approved(6, 11)
    t.pr(7, 12)
    t.seed.commit_checks(TIP, PASSED)
    t.seed.commit_checks(NEWEST, FAILED)

    assert t.tick(gh_class=Merging) == 0
    assert t.merged(11) == [True]
    # The queue read the base twice, the second time under its claim.
    assert t.gh.readings == [[TIP], [TIP], [NEWEST, TIP]]
    assert t.gh.commits_read == [TIP, TIP, NEWEST]
    assert t.seed.pr_comments_of(12) == [notice_text(head_of(12), NEWEST, "suite")]


# --- failed reads ---------------------------------------------------------------------


@pytest.mark.parametrize("break_read, reason", [
    (lambda t: t.seed.fail("adapter_pr_checks", "HTTP 502"), "HTTP 502"),
    (lambda t: t.seed.fail("adapter_commit_checks", "HTTP 502"), "HTTP 502"),
    (lambda t: t.seed.fail("adapter_commits_with_checks", "HTTP 502"), "HTTP 502"),
    (lambda t: t.git.seed("fetch_branch", "main", answer=GitFailure(1, "fatal: no route\n")),
     "could not fetch main: fatal: no route"),
    (lambda t: t.seed.fail("adapter_pr_comments", "HTTP 502"), "HTTP 502"),
], ids=["the pr's checks", "the base's checks", "which base commits have checks",
        "the base's commits", "the pr's comments"])
def test_a_failed_read_warns_and_changes_nothing(t, capsys, break_read, reason):
    t.pr(7, 12)
    t.seed.commit_checks(TIP, FAILED)
    before = t.seed.settled()
    break_read(t)

    assert t.tick() == 0
    assert t.seed.settled() == before
    assert capsys.readouterr().err.endswith(
        "orch: PR #12: could not judge its CI: %s - the next tick tries again\n" % reason)


@pytest.mark.parametrize("operation", ["adapter_commits_with_checks", "adapter_commit_checks"])
def test_a_conflicting_pr_whose_base_cannot_be_read_gets_no_sync_request(t, capsys, operation):
    t.pr(7, 12, "CONFLICTING")
    t.pr(8, 13, "CONFLICTING")
    t.seed.commit_checks(TIP, PASSED)
    t.seed.fail(operation, "HTTP 502")

    assert t.tick(gh_class=CountingGh) == 0
    assert (t.labels(7), t.labels(8)) == (["orch:done"], ["orch:done"])
    assert t.gh.readings == [[TIP]]
    assert capsys.readouterr().err == "".join(
        "orch: PR #%d: could not judge its CI: HTTP 502 - the next tick tries again\n" % pr
        for pr in (12, 13))
