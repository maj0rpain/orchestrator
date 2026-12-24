"""`orch.sh autopilot tick` working through the merge queue: which approved
PR it takes per base branch, the base's own CI, the merge at the tested
commit, the merge stop, the claim a step takes and the reads that fail - run
in-process through autopilot.run on the tick fixture of
test_autopilot_tick.py, against the gh fake on a tmp_path store and the git
fake, whose seeds are each base branch's tip and first-parent chain. Each case
asserts the PRs' states, the labels, comments and claims left, and the
tick's messages."""
from __future__ import annotations

import pytest

from conftest import API_LIMIT, iso, marker_of, orch_autopilot
from orch.gh import GhFailed
from orch.git import GitFailure
from test_autopilot_merge import LABEL, record_text
from test_autopilot_tick import NOW, TickCountingGh, Ticker

NOON = iso(NOW - 6 * 3600)
# The base's tip and the commits before it, newest first.
TIP, OLDER, OLDEST = "1" * 40, "2" * 40, "3" * 40


def head_of(pr):
    """The head SHA of PR #pr."""
    return "%040x" % (0xabc000 + pr)


class Queue(Ticker):
    """The tick fixture with an approved, green PR up to date with its base
    in reach of its helpers."""

    def approved(self, issue, pr, *labels, base="main", tip=TIP):
        """Issue #issue open at orch:done, carrying <labels> too, and its PR
        #pr into <base>: approved at its head, which holds <tip>, green and
        mergeable."""
        self.seed.issue(issue, "open", "orch:done", *labels)
        self.seed.pr(pr, "open", "orch/%d-widget" % issue, base)
        self.seed.pr_head(pr, head_of(pr))
        self.seed.pr_labelled(pr, LABEL, "ann", NOON)
        self.seed.pr_comment(pr, "ann", NOON, record_text(head_of(pr)))
        self.seed.compared(tip, head_of(pr), "ahead")
        self.seed.checks(pr, "all", "green")
        self.seed.pr_mergeable(pr, "MERGEABLE")

    def over(self, issue):
        """The tick that took the claim on issue #<issue> gone: its tick
        record names no live process."""
        self.put("run/%d.tick" % issue, "999999 1\n")

    def merged(self, *prs):
        """Whether each of PRs <prs> is merged."""
        return [self.seed.pr_state_of(pr) == "MERGED" for pr in prs]


@pytest.fixture
def t(tmp_path, seed, proc, claude_bin, monkeypatch):
    # The tick enters the main checkout: the case's directory is restored
    # after it.
    monkeypatch.chdir(tmp_path)
    queue = Queue(tmp_path, seed, proc, claude_bin)
    queue.base(TIP)
    return queue


# --- the merge --------------------------------------------------------------------


def test_a_green_pr_up_to_date_with_its_base_is_merged_and_its_claim_released(t, capsys):
    t.approved(7, 12)

    assert t.tick() == 0
    assert t.merged(12) == [True]
    assert t.seed.claim_held(7) is False
    assert (t.labels(7), t.seed.comments_of(7)) == (["orch:done"], [])
    assert capsys.readouterr() == (
        "PR #12: merged into main at %s\n" % head_of(12), "")


class MovingGh(TickCountingGh):
    """A GitHub on which <while_judging> runs once the tick has read the
    base's tip, as the tick reads the PR's mergeability."""

    while_judging = staticmethod(lambda: None)

    def pr_mergeability(self, n):
        self.while_judging()
        return super().pr_mergeability(n)


def moving(change):
    """A MovingGh whose <change> runs while the tick judges a PR."""
    return type("Moving", (MovingGh,), {"while_judging": staticmethod(change)})


def test_a_base_that_moves_within_the_tick_means_no_merge_on_that_tick(t, capsys):
    t.approved(7, 12)

    assert t.tick(gh_class=moving(lambda: t.base(OLDER, TIP))) == 0
    assert (t.merged(12), t.seed.claim_held(7)) == ([False], False)
    assert capsys.readouterr().err == ""

    # The next tick finds the PR behind its base, and waits.
    assert t.tick() == 0
    assert t.merged(12) == [False]


@pytest.mark.parametrize("change", [
    lambda t: t.seed.compared(TIP, head_of(12), "diverged"),
    lambda t: t.seed.checks(12, "all", "pending"),
    lambda t: t.seed.checks(12, "all", "none"),
    lambda t: t.seed.pr_mergeable(12, "UNKNOWN"),
], ids=["behind its base", "pending checks", "no checks", "a mergeability not computed yet"])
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
    # No room for a session, so no pickup of the sync request clouds the case.
    t.set("cap", "1")
    t.claim(99, host="other-host")

    assert t.tick() == 0
    assert t.merged(12, 13) == [False, False]
    assert capsys.readouterr().err == ""


# --- the base's own CI ------------------------------------------------------------


PASSED, FAILED, CANCELLED, RUNNING = (
    ("pass", "build"), ("fail", "suite"), ("cancel", "lint"), ("pending", "suite"))


@pytest.mark.parametrize("failed", [FAILED, CANCELLED], ids=["failed", "cancelled"])
def test_a_failing_base_holds_its_queue_with_one_line_until_a_check_passes(t, capsys, failed):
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


def test_a_failing_pr_waits_while_a_newer_base_commit_still_runs_checks(t, capsys):
    t.approved(7, 12)
    t.seed.checks(12, "all", "failing")
    t.base(TIP, OLDER)
    t.seed.commit_checks(TIP, RUNNING)
    t.seed.commit_checks(OLDER, PASSED)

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


CHECKS_FAILED = "its checks failed: build, test"


def failing(t):
    """PR #12 of issue #7 approved, two of its checks failed."""
    t.approved(7, 12)
    t.seed.checks(12, "all", "tworuns")


def test_a_failing_pr_is_set_aside_naming_its_failed_checks_and_the_queue_goes_on(t, capsys):
    failing(t)
    t.approved(8, 13)

    assert t.tick() == 0
    assert_set_aside(t, CHECKS_FAILED)
    assert t.merged(13) == [False]
    assert capsys.readouterr().err == ""

    assert t.tick() == 0
    assert_set_aside(t, CHECKS_FAILED)
    assert t.merged(13) == [True]


def test_a_merge_github_refuses_sets_the_pr_aside_with_its_reason(t):
    refusal = "gh: Merge commits are not allowed on this repository. (HTTP 405)"
    t.approved(7, 12)
    t.seed.fail("adapter_pr_merge", refusal + "\n")

    assert t.tick() == 0
    assert_set_aside(t, "GitHub refused to merge it: " + refusal)


@pytest.mark.parametrize("change", [
    lambda t: t.seed.pr_head(12, OLDEST),
    lambda t: t.seed.pr_labels(12),
    lambda t: t.seed.labels(7, "orch:done", "needs-human"),
    lambda t: t.seed.pr(12, "merged", "orch/7-widget", "main"),
], ids=["pushed to", "its approval withdrawn", "set aside by another watcher",
        "merged by another watcher"])
def test_a_pr_that_changed_since_it_was_judged_is_not_set_aside(t, change):
    failing(t)

    class Changing(TickCountingGh):
        """A GitHub on which the change lands as the claim is taken."""

        def claim_create(self, *claim):
            change(t)
            return super().claim_create(*claim)

    assert t.tick(gh_class=Changing) == 0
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


# --- the merge's other answers ----------------------------------------------------


def test_a_merge_refused_because_the_head_moved_is_left_to_the_withdrawal(t, capsys):
    t.approved(7, 12)
    pushed = moving(lambda: t.seed.pr_head(12, OLDEST))

    assert t.tick(gh_class=pushed) == 0
    assert (t.labels(7), t.seed.comments_of(7), t.seed.claim_held(7)) == (["orch:done"], [], False)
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
    (lambda t: t.seed.fail("adapter_commit_checks", "HTTP 502"), "HTTP 502"),
    (lambda t: t.seed.fail("adapter_commits_compared", "HTTP 502"), "HTTP 502"),
    (lambda t: t.seed.fail("adapter_pr_checks", "HTTP 502"), "HTTP 502"),
    (lambda t: t.seed.fail("adapter_pr_mergeability", "HTTP 502"), "HTTP 502"),
], ids=["the fetch", "the base's commits", "the base's checks", "the comparison",
        "the PR's checks", "the mergeability"])
def test_a_failed_read_changes_nothing_and_logs_one_line(t, capsys, fail, reason):
    t.approved(7, 12)
    fail(t)
    before = t.seed.settled()

    assert t.tick(gh_class=Claimless) == 0
    assert t.seed.settled() == before
    assert capsys.readouterr().err == (
        "orch: PR #12: could not judge its turn: %s - the merge queue of main waits for the next"
        " tick\n" % reason)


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
    assert (t.merged(12), t.seed.claim_held(7)) == ([True], False)
    assert (t.labels(7), t.seed.comments_of(7)) == (["orch:done"], [])
    assert capsys.readouterr().err == ""


def test_a_release_that_fails_is_warned_of_and_tried_again_by_each_next_tick(t, capsys):
    t.approved(7, 12)
    t.seed.fail_times("adapter_claim_delete", 2, "HTTP 500 push")
    held = ("orch: could not release the merge claim on issue #7: HTTP 500 push - the next tick"
            " tries again\n")

    for _ in range(2):
        assert t.tick() == 0
        assert (t.seed.claim_held(7), capsys.readouterr().err) == (True, held)
        t.over(7)

    assert t.tick() == 0
    assert (t.seed.claim_held(7), t.labels(7), t.seed.comments_of(7)) == (False, ["orch:done"], [])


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
    t.seed.fail_times("adapter_pr_checks", 1, API_LIMIT + "\n")

    assert t.tick() == 0
    assert t.merged(12, 13) == [False, False]


def test_a_failed_label_check_stops_the_tick_before_the_step_s_claim(t, capsys):
    failing(t)
    t.seed.fail("adapter_labels_detail", "HTTP 502")

    assert t.tick(gh_class=Claimless) == 1
    assert t.seed.comments_of(7) == []
