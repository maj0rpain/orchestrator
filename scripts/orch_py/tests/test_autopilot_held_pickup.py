"""`orch.sh autopilot tick`'s held pickup: no review phase is started on an
issue whose PR is failing while that PR's base branch is failing. Which starts
it holds and which it lets go ahead, the reads it shares with sync detection
and the reads that fail - run in-process through autopilot.run on the tick
fixture of test_autopilot_pickup.py, against the gh fake on a tmp_path store
and the git fake, whose seeds are each base branch's first-parent chain. Each
case asserts the runs started, the labels, comments and claims left, and the
tick's messages."""
from __future__ import annotations

import pytest

from conftest import API_LIMIT, marker_of
from orch.git import GitFailure
from test_autopilot_base_ci import CountingGh
from test_autopilot_merge_queue import FAILED, OLDER, PASSED, RUNNING, TIP, head_of
from test_autopilot_pickup import NOW_PAST, Picker
from test_autopilot_status_file import items, next_item


class Reviews(Picker):
    """The pickup's tick fixture, with issues at the review phase and their
    PRs."""

    def pr(self, issue, pr, checks="failing", base="main"):
        """The open PR #pr of issue #<issue> into <base>, its checks answering
        <checks>."""
        self.seed.pr(pr, "open", "orch/%d-widget" % issue, base)
        self.seed.pr_head(pr, head_of(pr))
        self.seed.pr_mergeable(pr, "MERGEABLE")
        self.seed.checks(pr, "all", checks)

    def review(self, issue, pr, checks="failing", base="main"):
        """Issue #<issue> ready for its review phase, with its open PR #pr."""
        self.flowing(issue, "review", "orch:review", "ready-for-agent")
        self.pr(issue, pr, checks, base)


@pytest.fixture
def r(tmp_path, seed, proc, claude_bin, monkeypatch):
    # The tick enters the main checkout: the case's directory is restored
    # after it.
    monkeypatch.chdir(tmp_path)
    reviews = Reviews(tmp_path, seed, proc, claude_bin)
    reviews.base(TIP)
    return reviews


def held_line(issue, pr, commit=TIP, failed="suite", base="main"):
    """The tick's line on issue #<issue>, whose failing PR #pr is held on
    <base>, which fails <failed> at <commit>."""
    return ("orch: issue #%d: its review is not started: the checks of PR #%d fail while the CI of"
            " %s fails at %s: %s\n" % (issue, pr, base, commit, failed))


# --- what is held -------------------------------------------------------------------


def test_a_review_with_pr_and_base_failing_is_held_and_holds_up_no_other_issue(r, capsys):
    r.review(7, 12)
    r.flowing(8)
    r.set("cap", "1")
    r.seed.commit_checks(TIP, PASSED, FAILED)
    before = (r.labels(7), r.seed.comments_of(7))

    assert r.tick() == 0
    assert (r.runs(), r.seed.claim_held(7)) == (["8"], False)
    assert (r.labels(7), r.seed.comments_of(7)) == before
    assert capsys.readouterr().err == held_line(7, 12)


def re_entered(r):
    """Issue #7's last review loop ended in an automatic re-entry."""
    r.seed.comment(7, "fake-gh", "2026-01-02T00:00:00Z",
                   marker_of("reentry", "review") + "\nopen blocking\n")


def redone(r):
    """Issue #7's flow was stepped back to implement and built again, its
    first PR closed."""
    r.seed.pr(11, "closed", "orch/7-first", "main")


def stopped_on_a_limit(r):
    """Issue #7's review stopped on the usage limit, which has reset."""
    r.seed.labels(7, "orch:review", "orch:limited", "ready-for-agent")
    r.pause("limit", NOW_PAST)


@pytest.mark.parametrize("earlier", [lambda r: None, re_entered, redone, stopped_on_a_limit],
                         ids=["a first review", "a re-entry", "after a redo",
                              "a retry after a limit stop"])
def test_every_start_of_a_review_is_held_until_the_base_is_no_longer_failing(r, capsys, earlier):
    r.review(7, 12)
    earlier(r)
    r.seed.commit_checks(TIP, FAILED)
    labels = r.labels(7)

    # One line on each tick.
    for _ in range(2):
        assert r.tick() == 0
        assert (r.runs(), r.seed.claim_held(7), r.labels(7)) == ([], False, labels)
        assert capsys.readouterr().err.count(held_line(7, 12)) == 1

    r.seed.commit_checks(TIP, PASSED)
    assert r.tick() == 0
    assert r.runs() == ["7"]
    assert "is not started" not in capsys.readouterr().err


def test_the_hold_applies_with_auto_sync_off(r, capsys):
    r.set("auto-sync", "false")
    r.review(7, 12)
    r.seed.commit_checks(TIP, FAILED)

    assert r.tick() == 0
    assert (r.runs(), capsys.readouterr().err) == ([], held_line(7, 12))


def test_a_held_review_is_up_next_as_waiting_on_ci(r):
    r.review(7, 12)
    r.seed.title(7, "Red seven")
    r.seed.commit_checks(TIP, FAILED)

    assert r.tick() == 0
    assert items(r, "up_next") == [next_item(7, "Red seven", "review", "ci")]


# --- what goes ahead ------------------------------------------------------------------


def test_a_base_whose_newer_commit_still_runs_its_checks_over_a_green_one_holds_nothing(r):
    r.base(TIP, OLDER)
    r.seed.commit_checks(TIP, RUNNING)
    r.seed.commit_checks(OLDER, PASSED)
    r.review(7, 12)

    assert r.tick() == 0
    assert r.runs() == ["7"]


@pytest.mark.parametrize("checks", ["green", "pending", "none"])
def test_a_pr_that_is_not_failing_is_reviewed_while_its_base_fails(r, capsys, checks):
    r.review(7, 12, checks)
    r.seed.commit_checks(TIP, FAILED)

    assert r.tick(gh_class=CountingGh) == 0
    assert (r.runs(), r.gh.commits_read) == (["7"], [])
    assert capsys.readouterr().err == ""


def test_a_review_is_judged_against_its_own_pr_s_base(r, capsys):
    r.base(OLDER, name="uat")
    r.seed.commit_checks(TIP, PASSED)
    r.seed.commit_checks(OLDER, FAILED)
    r.review(7, 12)
    r.review(8, 13, base="uat")

    assert r.tick() == 0
    assert r.runs() == ["7"]
    assert capsys.readouterr().err == held_line(8, 13, OLDER, base="uat")


def test_one_failing_pr_among_several_of_an_issue_holds_its_review(r, capsys):
    r.review(7, 12)
    r.pr(7, 13, "green")
    r.seed.commit_checks(TIP, FAILED)

    assert r.tick() == 0
    assert (r.runs(), capsys.readouterr().err) == ([], held_line(7, 12))


def test_the_implement_phase_is_not_held(r):
    r.flowing(7, "implement", "orch:implement", "ready-for-agent")
    r.pr(7, 12)
    r.seed.commit_checks(TIP, FAILED)

    assert r.tick() == 0
    assert r.runs() == ["7"]


# --- the reads ------------------------------------------------------------------------


def test_sync_detection_s_readings_of_the_prs_and_the_base_are_taken_over(r):
    r.seed.issue(6, "open", "orch:done")
    r.pr(6, 11)
    r.review(7, 12)
    r.review(8, 13)
    r.seed.commit_checks(TIP, FAILED)

    assert r.tick(gh_class=CountingGh) == 0
    assert r.runs() == []
    assert (r.gh.commits_read, r.gh.open_pr_reads) == ([TIP], 1)


@pytest.mark.parametrize("break_read, reason", [
    (lambda r: r.seed.fail("adapter_prs_open_mergeability", "HTTP 502"), "HTTP 502"),
    (lambda r: r.seed.fail("adapter_pr_checks", "HTTP 502"), "HTTP 502"),
    (lambda r: r.seed.fail("adapter_commit_checks", "HTTP 502"), "HTTP 502"),
    (lambda r: r.git.seed("fetch_branch", "main", answer=GitFailure(1, "fatal: no route\n")),
     "could not fetch main: fatal: no route"),
], ids=["the open PRs", "the pr's checks", "the base's checks", "the base's commits"])
def test_a_failed_read_warns_and_leaves_the_review_for_the_next_tick(r, capsys, break_read,
                                                                     reason):
    r.review(7, 12)
    r.flowing(8)
    r.set("cap", "1")
    before = (r.labels(7), r.seed.comments_of(7))
    break_read(r)

    assert r.tick() == 0
    assert (r.runs(), r.seed.claim_held(7)) == (["8"], False)
    assert (r.labels(7), r.seed.comments_of(7)) == before
    assert capsys.readouterr().err == (
        "orch: issue #7: its review is not started: could not judge the CI of its PR: %s - the"
        " next tick tries again\n" % reason)


def test_a_read_that_meets_a_github_limit_ends_the_tick_with_no_later_pickup(r):
    r.review(7, 12)
    r.flowing(8)
    r.seed.fail_times("adapter_pr_checks", 1, API_LIMIT)

    assert r.tick() == 0
    assert (r.runs(), r.seed.claim_held(7), r.seed.claim_held(8)) == ([], False, False)
