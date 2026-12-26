"""`orch.sh autopilot tick` on the PR that repairs a base breakage, the fix: the
PR of an open base-broken issue into the base that issue names. While that base
is failing, the merge queue takes it alone, its conflict gets a sync request,
its review starts, and its own failed checks are its own - run in-process
through autopilot.run on the tick fixtures of test_autopilot_merge_queue.py,
test_autopilot_base_ci.py and test_autopilot_held_pickup.py, against the gh fake
on a tmp_path store and the git fake. Each case asserts the merges, labels,
comments and runs left."""
from __future__ import annotations

import pytest

from conftest import before_first_call, breakage_issue_body, marker_of
from test_autopilot_base_ci import Detected
from test_autopilot_breakage_issue import LISTING
from test_autopilot_held_pickup import Reviews
from test_autopilot_merge_queue import FAILED, OLDER, PASSED, TIP, Queue
from test_autopilot_tick import TickCountingGh, head_of
from test_review_base_ci import check


def repairs(t, issue, base="main", commit=TIP):
    """The open issue #<issue> is that of a breakage of <base> since
    <commit>, so its PR into <base> is the fix."""
    t.seed.labels(issue, "base-broken", *t.labels(issue))
    t.seed.body(issue, breakage_issue_body(base, commit))


@pytest.fixture
def make(tmp_path, seed, proc, claude_bin, monkeypatch):
    """Makes a tick fixture of the class it is given, main failing at TIP."""
    # The tick enters the main checkout: the case's directory is restored
    # after it.
    monkeypatch.chdir(tmp_path)

    def made(fixture_class):
        t = fixture_class(tmp_path, seed, proc, claude_bin)
        t.base(TIP)
        t.seed.commit_checks(TIP, FAILED)
        return t
    return made


# --- the merge queue --------------------------------------------------------------


@pytest.fixture
def q(make):
    return make(Queue)


def test_while_the_base_fails_the_queue_merges_the_fix_and_no_older_issue_s_pr(q):
    q.approved(7, 12)
    q.approved(9, 14)
    repairs(q, 9)

    assert q.tick() == 0
    assert q.merged(12, 14) == [False, True]

    # The base has not turned green yet: the others go on waiting.
    assert q.tick() == 0
    assert q.merged(12) == [False]


def test_a_fix_behind_its_failing_base_goes_before_an_older_issue_s_pr_under_way(q):
    q.approved(7, 12)
    q.behind(9, 14)
    repairs(q, 9)

    assert q.tick() == 0
    # The sync was due, and this host has no side checkout to make it in.
    assert "no side checkout on this host holds issue #9" in q.seed.comments_of(9)[0]

    # The fix now waits on the human, and is passed over: no other PR goes in.
    assert "needs-human" in q.labels(9)
    assert q.tick() == 0
    assert q.merged(12, 14) == [False, False]


def test_the_fix_of_another_base_s_breakage_waits_as_any_other_pr(q):
    q.approved(9, 14)
    repairs(q, 9, base="uat")

    assert q.tick() == 0
    assert q.merged(14) == [False]


def test_the_fix_of_a_failing_base_whose_name_ends_in_a_no_break_space_is_merged(q):
    q.base(TIP, name="foo\u00a0")
    q.approved(9, 14, base="foo\u00a0")
    repairs(q, 9, base="foo\u00a0")

    assert q.tick() == 0
    assert q.merged(14) == [True]


def test_an_unapproved_fix_is_not_merged(q):
    q.approved(9, 14)
    repairs(q, 9)
    q.seed.pr_labels(14)

    assert q.tick() == 0
    assert q.merged(14) == [False]


@pytest.mark.parametrize("newer", [[], [("pending", "suite")]],
                         ids=["a failing base", "a newer base commit still running"])
def test_a_fix_with_failing_ci_of_its_own_is_set_aside_and_not_merged(q, newer):
    q.base(OLDER, TIP)
    q.seed.commit_checks(OLDER, *newer)
    q.approved(9, 14, tip=OLDER)
    repairs(q, 9)
    q.seed.checks(14, "all", "failing")

    assert q.tick() == 0
    assert q.merged(14) == [False]
    assert "needs-human" in q.labels(9)
    assert "its checks failed: `build`" in q.seed.comments_of(9)[0]


def test_a_fix_behind_its_failing_base_is_synced_before_it_is_merged(q):
    q.approved(9, 14)
    repairs(q, 9)
    q.seed.compared(TIP, head_of(14), "diverged")

    assert q.tick() == 0
    assert q.merged(14) == [False]
    # The sync was due, and this host has no side checkout to make it in.
    assert "no side checkout on this host holds issue #9" in q.seed.comments_of(9)[0]


def test_a_fix_whose_head_moved_since_it_was_judged_is_not_merged(q, monkeypatch):
    q.approved(9, 14)
    repairs(q, 9)

    before_first_call(monkeypatch, TickCountingGh, "claim_create",
                      lambda: q.seed.pr_head(14, OLDER))
    assert q.tick() == 0
    assert q.merged(14) == [False]


def test_once_the_base_is_green_the_fix_waits_its_turn_behind_an_older_issue(q):
    q.approved(7, 12)
    q.approved(9, 14)
    repairs(q, 9)
    q.planned(9)
    q.seed.commit_checks(TIP, PASSED)

    assert q.tick() == 0
    assert q.merged(12, 14) == [True, False]
    assert q.labels(9) == ["base-broken", "orch:done"]


def test_after_a_failed_listing_of_the_breakage_issues_the_queue_holds_the_fix_too(q):
    q.approved(9, 14)
    repairs(q, 9)
    q.seed.fail_times(LISTING, 1, "HTTP 502")

    assert q.tick() == 0
    assert q.merged(14) == [False]

    assert q.tick() == 0
    assert q.merged(14) == [True]


# --- sync detection ---------------------------------------------------------------


@pytest.fixture
def d(make):
    detected = make(Detected)
    detected.full()
    return detected


def test_a_conflicting_fix_gets_its_sync_request_while_another_pr_s_is_held(d):
    d.pr(7, 12, "CONFLICTING", "green")
    d.pr(9, 14, "CONFLICTING")
    repairs(d, 9)

    assert d.tick() == 0
    assert (d.labels(7), d.labels(9)) == (["orch:done"], ["base-broken", "orch:done", "orch:sync"])
    assert d.seed.pr_comments_of(14) == []


def fix_failing(d):
    """PR #14, the fix, failing its check build at orch:done, its head holding
    TIP as the newest of main's."""
    d.pr(9, 14)
    repairs(d, 9)
    d.seed.commit_checks(head_of(14), check("fail", "build", 10))
    d.holds(14, TIP)


FIX_STOP = (
    "<!-- orch:failure ci %s -->\n"
    "Autopilot failed in the CI check: PR #14 fails its checks at %s. It is the fix for the"
    " breakage of its base branch `main`, so the CI of that branch was left out of account: the"
    " checks named here either are not repaired yet or fail because of the PR itself.\n\nThe"
    " checks that failed:\n\n```text\n- build\n```\n\nThe issue is labelled needs-human."
    % (head_of(14), head_of(14)))


def assert_fix_stopped(d, earlier=0):
    """Issue #9 carries one `ci` stop with the fix's own text after its
    <earlier> comments, its PR no comment, and its claim is released."""
    [stop] = d.seed.comments_of(9)[earlier:]
    assert stop.startswith(FIX_STOP)
    assert (d.labels(9), d.seed.claim_held(9)) == (
        ["base-broken", "needs-human", "orch:done"], False)
    assert d.seed.pr_comments_of(14) == []


def test_a_failing_fix_synced_with_its_failing_base_gets_the_ci_stop_and_no_notice(d):
    fix_failing(d)

    assert d.tick() == 0
    assert_fix_stopped(d)


@pytest.mark.parametrize("bucket", ["fail", "pending"])
def test_a_failing_fix_tested_with_a_base_commit_not_green_gets_the_ci_stop(d, bucket):
    d.base(OLDER, TIP)
    d.seed.commit_checks(OLDER, check("pass", "suite", 20))
    fix_failing(d)
    d.seed.commit_checks(TIP, check(bucket, "suite", 0))
    d.holds(14, TIP, merged=TIP, tip=OLDER)
    # The base is green again, and the human carries on with the work after its
    # base stop.
    d.planned(9)
    d.seed.comment(9, "fake-gh", "2026-01-02T00:00:00Z", marker_of("failure", "base") + "\n@ann\n")

    assert d.tick() == 0
    assert_fix_stopped(d, earlier=2)


def test_after_a_failed_listing_a_failing_pr_waits_with_no_notice_until_the_next_tick(d):
    fix_failing(d)
    d.pr(7, 12)
    d.pr(8, 13, "CONFLICTING")
    d.seed.fail_times(LISTING, 1, "HTTP 502")

    assert d.tick() == 0
    assert (d.labels(9), d.seed.comments_of(9)) == (["base-broken", "orch:done"], [])
    assert [d.seed.pr_comments_of(pr) for pr in (12, 13, 14)] == [[], [], []]

    assert d.tick() == 0
    assert_fix_stopped(d)
    assert [len(d.seed.pr_comments_of(pr)) for pr in (12, 13)] == [1, 1]


# --- the review phase -------------------------------------------------------------


def test_the_fix_s_review_starts_while_another_s_is_held(make):
    r = make(Reviews)
    r.review(7, 12)
    r.review(9, 14)
    repairs(r, 9)

    assert r.tick() == 0
    assert r.runs() == ["9"]
