"""`orch.sh autopilot tick` in a repo that cannot take merge batches: what such a
repo does to a batch PR, how the batch ends then, the 24 hours for which that base
goes one PR at a time, and what starts none - run in-process through autopilot.run
on test_autopilot_merge_batch.py's fixture. Each case asserts the PRs' states and
comments, the branches, records and claims left, and the tick's messages."""
from __future__ import annotations

import pytest

from orch.common import rm_rf_or_raise
from orch.git import GitFailure
from test_autopilot_merge_batch import (BRANCH_AGE, UNDELETED, Batches, assert_given_up, undeletable,
                                        under_test)
from test_autopilot_merge_queue import GRACE, HOUR, OLDER, TIP, assert_sync_was_due
from test_autopilot_tick import head_of

ONE_AT_A_TIME = "the merge queue of `main` takes one PR at a time for the next 24 hours"
BLOCKED = ("the protection of `main` blocks its merge, such as over a missing review or a required"
           " check that has not reported")
DAY = 24 * 3600


@pytest.fixture
def t(tmp_path, seed, proc, claude_bin, monkeypatch):
    # The tick enters the main checkout: the case's directory is restored
    # after it.
    monkeypatch.chdir(tmp_path)
    queue = Batches(tmp_path, seed, proc, claude_bin)
    queue.base(TIP)
    return queue


# --- how a batch ends there -------------------------------------------------------


def assert_one_at_a_time(t, capsys, batch, why):
    """This tick gives the batch PR #<batch> up for <why>, merging nothing, and the
    next gives the oldest issue's PR its turn alone."""
    capsys.readouterr()
    assert t.tick() == 0
    reason = "%s, so %s" % (why, ONE_AT_A_TIME)
    assert_given_up(t, batch, reason)
    assert t.merged(12, 13, 14) == [False] * 3
    assert capsys.readouterr() == ("PR #%d: gave this merge batch up: %s\n" % (batch, reason), "")

    assert t.tick() == 0
    assert t.batches() == [batch]
    assert_sync_was_due(t)


def test_a_batch_pr_the_protection_blocks_is_closed_and_the_base_goes_on_one_pr_at_a_time(
        t, capsys):
    batch = under_test(t)
    t.green(batch)
    t.seed.pr_merge_state(batch, "BLOCKED")

    assert_one_at_a_time(t, capsys, batch, BLOCKED)


@pytest.mark.parametrize("change, wait, why", [
    (lambda t, batch: t.seed.checks(batch, "all", "none"), GRACE,
     "it has no checks, and the merge queue needs CI: it merges only what CI has tested"),
    (lambda t, batch: (t.green(batch), t.seed.pr_mergeable(batch, "UNKNOWN")), HOUR,
     "an hour after it was up to date with its base, GitHub has still not computed whether it can"
     " be merged"),
], ids=["no checks", "its mergeability never computed"])
def test_a_batch_pr_that_never_gets_ready_ends_the_same_way_once_its_wait_is_over(
        t, capsys, change, wait, why):
    batch = under_test(t)
    change(t, batch)
    assert t.tick() == 0

    t.after(wait - 1)
    assert t.tick() == 0
    assert t.batches() == [batch] and t.seed.pr_state_of(batch) == "OPEN"

    t.after(wait)
    assert_one_at_a_time(t, capsys, batch, why)


def test_a_batch_pr_github_refuses_to_merge_ends_the_same_way_and_leaves_no_claim(t, capsys):
    batch = under_test(t)
    t.green(batch)
    refusal = "gh: Merge commits are not allowed on this repository. (HTTP 405)"
    t.seed.fail_times("adapter_pr_merge", 1, refusal + "\n")

    assert_one_at_a_time(t, capsys, batch, "GitHub refused to merge it: `%s`" % refusal)


# --- a batch PR that cannot be opened ---------------------------------------------


def pushes_answer(t, stderr):
    """Origin answers each push of a batch branch with <stderr>, until the answer, a
    call, is made."""
    push = t.git.push_new_ref
    t.git.push_new_ref = lambda *branch: GitFailure(1, stderr)

    def pushable():
        t.git.push_new_ref = push
    return pushable


@pytest.mark.parametrize("refusal", [
    "pull request create failed: GraphQL: No commits between main and orch-batch/main"
    " (createPullRequest)",
    "pull request create failed: HTTP 403: Resource not accessible (https://api.github.com/graphql)",
], ids=["by its rules", "by its status"])
def test_an_opening_github_refuses_leaves_no_branch_and_starts_one_pr_at_a_time(
        t, capsys, refusal):
    t.three()
    t.seed.fail_times("adapter_pr_create", 1, refusal + "\n")

    assert t.tick() == 0
    assert (t.batches(), t.git.origin) == ([], {})
    assert_sync_was_due(t)
    assert (
        "orch: could not open the batch PR of main from orch-batch/main: %s - %s\n"
        % (refusal, ONE_AT_A_TIME)) in capsys.readouterr().err

    assert t.tick() == 0
    assert t.batches() == []


def test_a_push_origin_refuses_starts_one_pr_at_a_time(t, capsys):
    t.three()
    pushable = pushes_answer(t, " ! [remote rejected] a -> b (protected branch hook declined)\n")

    assert t.tick() == 0
    assert_sync_was_due(t)
    assert (
        "orch: could not push the merge batch of main: ! [remote rejected] a -> b (protected branch"
        " hook declined) - %s\n" % ONE_AT_A_TIME) in capsys.readouterr().err

    pushable()
    assert t.tick() == 0
    assert (t.batches(), t.git.origin) == ([], {})


def test_a_refused_opening_whose_branch_cannot_be_deleted_has_the_base_wait_for_it(t, capsys):
    t.three()
    t.seed.fail_times("adapter_pr_create", 1, "GraphQL: No commits (createPullRequest)\n")
    deletable = undeletable(t)

    assert t.tick() == 0
    assert t.labels(7) == ["orch:done"]
    assert capsys.readouterr().err.endswith(UNDELETED)

    deletable()
    t.after(BRANCH_AGE)
    assert t.tick() == 0
    assert (t.batches(), t.git.origin) == ([], {})
    assert_sync_was_due(t)


# --- what starts no 24 hours ------------------------------------------------------


def test_a_push_with_no_answer_has_the_next_tick_try_a_batch_again(t, capsys):
    t.three()
    pushable = pushes_answer(t, "fatal: the remote end hung up unexpectedly\n")

    assert t.tick() == 0
    assert (t.batches(), t.labels(7)) == ([], ["orch:done"])
    assert capsys.readouterr().err == (
        "orch: could not push the merge batch of main: fatal: the remote end hung up unexpectedly"
        " - the next tick finds whether the branch is there\n")

    pushable()
    assert t.tick() == 0
    assert t.held(t.batches()[0]) == [12, 13, 14]


@pytest.mark.parametrize("no_answer", [
    "pull request create failed: HTTP 502: Bad Gateway (https://api.github.com/graphql)",
    'Post "https://api.github.com/graphql": EOF',
    "pull request create failed: GraphQL: Something went wrong while executing your query. This may"
    " be the result of a timeout, or it could be a GitHub bug.",
    "pull request create failed: GraphQL: A pull request already exists for o:orch-batch/main."
    " (createPullRequest)",
], ids=["a server error", "a lost connection", "a time-out", "a PR open already"])
def test_an_opening_github_does_not_answer_or_has_made_starts_none(t, no_answer):
    t.three()
    t.seed.fail_times("adapter_pr_create", 1, no_answer + "\n")

    assert t.tick() == 0
    assert (t.labels(7), len(t.git.origin)) == (["orch:done"], 1)

    t.after(BRANCH_AGE)
    assert t.tick() == 0
    assert t.held(t.batches()[0]) == [12, 13, 14]


@pytest.mark.parametrize("answer", [
    "gh: Bad Gateway (HTTP 502)",
    "gh: Head branch was modified. Review and try the merge again. (HTTP 409)",
], ids=["no answer", "the head moved"])
def test_a_merge_with_no_answer_or_refused_over_a_moved_head_starts_none(t, answer):
    t.seed.next_pr(20)
    batch = under_test(t)
    t.green(batch)
    t.seed.fail_times("adapter_pr_merge", 1, answer + "\n")

    assert t.tick() == 0
    assert (t.seed.pr_state_of(batch), t.seed.pr_comments_of(batch)) == ("OPEN", [])

    assert t.tick() == 0
    assert t.merged(12, 13, 14, batch) == [True] * 4
    t.behind(10, 11)
    t.behind(6, 15)
    t.after(30)
    assert t.tick() == 0
    assert t.held(t.batches()[-1]) == [15, 11]


# --- the 24 hours -----------------------------------------------------------------


def refused(t):
    """A batch of PRs #12, #13 and #14 given up at NOW, as the protection blocks its
    PR."""
    batch = under_test(t)
    t.green(batch)
    t.seed.pr_merge_state(batch, "BLOCKED")
    assert t.tick() == 0
    return batch


def test_after_24_hours_a_batch_is_tried_again(t):
    batch = refused(t)
    # Issue #7 is stopped as its PR's turn alone comes, so #13 and #14 are left.
    t.after(DAY - 1)
    assert t.tick() == 0
    assert t.batches() == [batch]
    assert_sync_was_due(t)

    t.after(DAY)
    assert t.tick() == 0
    [_, following] = t.batches()
    assert t.held(following) == [13, 14]


def test_with_a_lost_record_a_batch_is_tried_again(t):
    refused(t)
    rm_rf_or_raise(t.path("batch-refusal"))

    assert t.tick() == 0
    assert t.held(t.batches()[-1]) == [12, 13, 14]


def test_a_record_that_cannot_be_written_is_warned_of_and_the_batch_still_ends(t, capsys):
    t.put("batch-refusal", "in the way")

    batch = refused(t)
    assert_given_up(t, batch, "%s, so %s" % (BLOCKED, ONE_AT_A_TIME))
    assert capsys.readouterr().err == (
        "orch: could not write the refusal file %s: the next tick tries a merge batch of main"
        " again\n" % t.path("batch-refusal", "main"))


def test_the_other_bases_go_on_with_batches(t):
    t.seed.next_pr(20)
    batch = refused(t)
    t.base(OLDER, name="uat")
    t.approved(10, 11, base="uat", tip=OLDER)
    t.approved(6, 15, base="uat", tip=OLDER)

    assert t.tick() == 0
    [_, into_uat] = t.batches()
    assert (t.seed.pr_base_of(into_uat), t.held(into_uat)) == ("uat", [15, 11])
    assert t.seed.pr_state_of(batch) == "CLOSED"
    assert_sync_was_due(t)


def test_a_conflict_is_met_only_in_a_pr_s_own_turn_meanwhile(t):
    refused(t)
    t.git.conflict.add(frozenset({TIP, head_of(13)}))

    assert t.tick() == 0
    assert t.labels(8) == ["orch:done"]
    assert_sync_was_due(t)


def test_a_closing_comment_that_fails_leaves_the_pr_open_and_the_next_tick_ends_it(t, capsys):
    t.seed.fail_times("adapter_pr_comment", 1, "HTTP 502")
    batch = refused(t)
    assert (t.seed.pr_state_of(batch), t.seed.pr_comments_of(batch)) == ("OPEN", [])
    # The 24 hours count from before the comment, so none is lost with it.
    assert t.kept("batch-refusal") == ["main"]

    assert_one_at_a_time(t, capsys, batch, BLOCKED)


def test_a_batch_pr_whose_closing_comment_failed_is_judged_again(t):
    t.seed.fail_times("adapter_pr_comment", 1, "HTTP 502")
    batch = refused(t)
    t.seed.pr_merge_state(batch, "CLEAN")

    assert t.tick() == 0
    assert t.merged(12, 13, 14, batch) == [True] * 4
