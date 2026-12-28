"""Why each approved PR waits beside a merge batch, as the part merge_queue of the status
file tells it after `orch.sh autopilot tick` and `tick --queue`: each reason, which goes
first where more than one fits, and what a reason is kept or dropped for - run in-process
through autopilot.run on test_autopilot_batch_split.py's fixture. Each case asserts what
a reader of the file sees. The other fields of the approved PRs are
test_autopilot_status_merges.py's."""
from __future__ import annotations

import pytest

from orch.common import rm_f
from orch.git import GitFailure
from test_autopilot_batch_conflicts import conflict
from test_autopilot_batch_landing import unanswered
from test_autopilot_batch_split import suspects, t  # noqa: F401
from test_autopilot_breakage_exemption import repairs
from test_autopilot_merge_batch import newer_comments, under_test
from test_autopilot_merge_queue import FAILED, LOOK, TIP
from test_autopilot_status_file import OperationsGh, status
from test_autopilot_status_merges import unchecked
from test_autopilot_status_work import item, work
from test_autopilot_tick import head_of

LANDED = "4" * 40


def listed(t):
    """The approved PRs the file lists."""
    return status(t)["merge_queue"]["approved"]


def reasons(t):
    """The reason of each of them, by number."""
    return {entry["pr"]: entry["reason"] for entry in listed(t)}


def one_at_a_time(t):
    """PRs go one at a time: PR #12 of issue #7, up to date with main with its checks
    pending, has the turn, and PRs #13 and #14 of issues #8 and #9 are behind main."""
    t.set("merge-batch", "1")
    t.approved(7, 12)
    t.seed.checks(12, "all", "pending")
    t.behind(8, 13)
    t.behind(9, 14)


# --- the reasons a batch is built with --------------------------------------------


@pytest.mark.parametrize("change, reason", [
    (lambda t: conflict(t, head_of(12), head_of(13)), "batch-conflict"),
    (lambda t: t.seed.checks(13, "all", "failing"), "checks-failed"),
    (lambda t: t.seed.checks(13, "all", "pending"), "checks-running"),
    (lambda t: t.seed.checks(13, "all", "none"), "no-checks"),
    (lambda t: t.git.workflows.update({head_of(13): [".github/workflows/ci.yml"]}), "workflows"),
    (lambda t: t.claim(8, host="other-host", phase="sync"), "session"),
    (lambda t: t.seed.labels(8, "orch:done", "orch:sync"), "session"),
], ids=["it conflicts with a PR of the batch", "its checks failed", "its checks still run",
        "it has no checks", "it changes a workflow file", "its issue is claimed",
        "its issue is asked for a sync"])
def test_a_pr_left_out_of_the_batch_says_why(t, change, reason):
    t.full()
    t.three()
    change(t)

    assert t.tick() == 0
    assert [entry["pr"] for entry in listed(t) if entry["in_batch"]] == [12, 14]
    assert reasons(t) == {12: None, 13: reason, 14: None}


def test_a_pr_the_batch_had_no_place_for_says_that_the_batch_is_full(t):
    t.set("merge-batch", "2")

    under_test(t)
    assert reasons(t) == {12: None, 13: None, 14: "batch-full"}


def test_a_pr_that_could_not_be_read_says_so(t):
    t.three()
    t.seed.fail_times(LOOK, 1, "HTTP 502")

    assert t.tick() == 0
    assert reasons(t) == {12: "unread", 13: None, 14: None}


def test_a_pr_whose_approval_could_not_be_checked_as_the_batch_was_built_says_so(t):
    t.set("merge-batch", "1")
    t.three()
    t.behind(10, 15)
    t.claim(7, host="other-host", phase="sync")
    assert t.tick() == 0
    assert (t.batches(), sorted(reasons(t))) == ([], [12, 13, 14, 15])
    newer_comments(t, 13)
    t.seed.fail_times("adapter_pr_label_added", 1, "HTTP 502")
    t.set("merge-batch", "20")

    assert t.tick() == 0
    assert [entry["pr"] for entry in listed(t) if entry["in_batch"]] == [14, 15]
    assert reasons(t) == {12: "session", 13: "unread", 14: None, 15: None}
    # The approval reads again, and the batch is still open.
    assert t.tick() == 0
    assert reasons(t) == {12: "session", 13: "unread", 14: None, 15: None}


def test_a_pr_that_landed_since_the_approvals_were_read_says_so(t):
    t.three()
    t.git.merged[LANDED] = [head_of(13)]
    # The upkeep of the approvals still finds the tip before.
    t.git.seed("first_parent_commits", "refs/remotes/origin/main", 1, answer=[LANDED])

    assert t.tick() == 0
    assert reasons(t) == {12: None, 13: "landed", 14: None}


# --- how long such a reason is kept -----------------------------------------------


def left_out(t):
    """PR #13 left out, over its failed checks, of the batch of PRs #12 and #14: the
    number of its batch PR."""
    t.three()
    t.seed.checks(13, "all", "failing")
    assert t.tick() == 0
    [batch] = t.batches()
    return batch


@pytest.mark.parametrize("verb", [(), ("--queue",)], ids=["a tick", "a queue part"])
def test_a_reason_is_kept_while_its_batch_is_open_and_gone_once_that_is_merged(t, verb):
    batch = left_out(t)
    t.seed.checks(13, "all", "green")

    t.after(60)
    assert t.tick() == 0
    assert reasons(t) == {12: None, 13: "checks-failed", 14: None}

    t.green(batch)
    t.after(75)
    assert t.tick(*verb) == 0
    assert t.merged(batch) == [True]
    assert reasons(t) == {13: None}


def test_a_reason_is_gone_with_a_batch_that_is_given_up(t):
    left_out(t)
    t.seed.pr_labels(12)

    assert t.tick() == 0
    assert reasons(t) == {13: None, 14: None}


def test_a_reason_is_gone_once_a_landing_tells_of_the_merge_where_the_queue_takes_no_step(t):
    batch = left_out(t)
    t.green(batch)
    assert t.tick(gh_class=unanswered(t, merges=True)) == 0
    assert reasons(t) == {12: None, 13: "checks-failed", 14: None}
    t.seed.fail("adapter_prs_open_labelled", "HTTP 502")

    assert t.tick() == 0
    assert reasons(t) == {13: None}


def test_a_pr_approved_after_the_batch_was_built_says_so(t):
    under_test(t)
    t.behind(10, 11)

    assert t.tick() == 0
    assert reasons(t) == {11: "approved-later", 12: None, 13: None, 14: None}
    assert t.tick() == 0
    assert reasons(t)[11] == "approved-later"


def test_a_pr_approved_while_the_fix_has_the_turn_beside_the_batch_says_so_too(t):
    under_test(t)
    t.approved(10, 15)
    t.seed.checks(15, "all", "pending")
    repairs(t, 10)
    t.seed.commit_checks(TIP, FAILED)
    assert t.tick() == 0
    t.behind(11, 16)

    assert t.tick() == 0
    assert reasons(t)[16] == "approved-later"


def test_with_the_last_file_lost_no_pr_has_a_reason_until_the_next_batch(t):
    left_out(t)
    t.put("status.json", "")

    assert t.tick() == 0
    assert reasons(t) == {12: None, 13: None, 14: None}

    t.behind(10, 11)
    assert t.tick() == 0
    assert reasons(t) == {11: "approved-later", 12: None, 13: None, 14: None}


def test_a_last_file_of_an_earlier_batch_gives_no_reason_beside_the_open_one(t):
    earlier = left_out(t)
    earlier_file = t.text("status.json")
    t.seed.pr_labels(12)
    assert t.tick() == 0
    t.behind(10, 11)
    assert t.tick() == 0
    assert (t.batches()[0], t.held(t.batches()[-1])) == (earlier, [14, 11])
    assert reasons(t) == {11: None, 13: "checks-failed", 14: None}
    # As after a tick that opened the batch and died before it wrote the file.
    t.put("status.json", earlier_file)

    assert t.tick() == 0
    assert reasons(t) == {11: None, 13: None, 14: None}


def test_a_batch_that_cannot_be_read_keeps_the_reasons(t):
    left_out(t)
    t.seed.fail("adapter_pr_authored", "HTTP 502")

    assert t.tick() == 0
    assert reasons(t) == {12: None, 13: "checks-failed", 14: None}


def test_a_pr_that_waits_behind_one_alone_has_no_reason(t):
    one_at_a_time(t)
    t.seed.checks(13, "all", "failing")

    assert t.tick() == 0
    assert reasons(t) == {12: None, 13: None, 14: None}


# --- a conflict with the base -----------------------------------------------------


def test_a_conflict_with_the_base_is_told_with_whether_a_session_is_resolving_it(t):
    t.full()
    t.three()
    conflict(t, TIP, head_of(13))

    assert t.tick() == 0
    assert "orch:sync" in t.labels(8)
    assert reasons(t) == {12: None, 13: "base-conflict", 14: None}
    assert t.tick() == 0
    assert reasons(t)[13] == "base-conflict"

    t.claim(8, host="other-host", phase="sync")
    t.after(15)
    assert t.tick() == 0
    assert reasons(t)[13] == "conflict-in-session"


def test_a_queue_part_between_two_ticks_tells_of_the_session_too(t):
    t.full()
    t.three()
    conflict(t, TIP, head_of(13))
    assert t.tick() == 0
    t.claim(8, host="other-host", phase="sync")

    t.green(t.batches()[0])
    t.after(15)
    assert t.tick("--queue") == 0
    assert reasons(t) == {13: "conflict-in-session"}


def test_a_conflict_is_found_afresh_and_the_reason_of_the_batch_is_told_once_it_is_gone(t):
    left_out(t)
    conflict(t, TIP, head_of(13))
    t.full()
    assert t.tick() == 0
    assert reasons(t) == {12: None, 13: "base-conflict", 14: None}

    t.git.conflict.clear()
    assert t.tick() == 0
    assert reasons(t) == {12: None, 13: "checks-failed", 14: None}


def test_a_pr_approved_later_that_conflicts_first_is_still_told_as_approved_later(t):
    under_test(t)
    t.full()
    t.behind(10, 11)
    conflict(t, TIP, head_of(11))
    assert t.tick() == 0
    assert reasons(t)[11] == "base-conflict"

    t.git.conflict.clear()
    assert t.tick() == 0
    assert reasons(t)[11] == "approved-later"


def test_a_conflict_is_told_with_no_batch_open_also_where_prs_go_one_at_a_time(t):
    one_at_a_time(t)
    conflict(t, TIP, head_of(13))

    assert t.tick() == 0
    assert t.batches() == []
    assert reasons(t) == {12: None, 13: "base-conflict", 14: None}


def test_a_conflict_is_told_beside_the_batch_of_another_clone(t):
    under_test(t)
    t.behind(10, 11)
    conflict(t, TIP, head_of(11))
    t.env["ORCH_HOST_ID"] = "another-host"

    assert t.tick() == 0
    assert reasons(t) == {11: "base-conflict", 12: None, 13: None, 14: None}


def test_the_pr_that_has_the_turn_alone_is_not_left_out_over_its_conflict(t):
    t.set("merge-batch", "1")
    t.full()
    t.behind(7, 12, "orch:sync")
    conflict(t, TIP, head_of(12))

    assert t.tick() == 0
    assert reasons(t) == {12: None}


def test_a_pr_whose_approval_was_not_checked_keeps_its_conflict(t):
    t.full()
    t.three()
    conflict(t, TIP, head_of(13))
    assert t.tick() == 0
    unchecked(t, 13)

    assert t.tick() == 0
    assert reasons(t) == {12: None, 13: "base-conflict", 14: None}


def test_a_pr_whose_conflict_git_cannot_tell_of_has_no_reason_and_costs_no_warning(t, capsys):
    t.set("merge-batch", "1")
    t.full()
    t.approved(7, 12)
    t.seed.checks(12, "all", "pending")
    t.behind(8, 13)
    t.git.merge_tree = lambda *_: GitFailure(128, "fatal: bad object\n")

    assert t.tick() == 0
    assert reasons(t) == {12: None, 13: None}
    assert capsys.readouterr().err == ""


# --- a failed batch being split ---------------------------------------------------


def test_while_a_failed_batch_is_split_every_pr_not_under_test_waits_for_that(t):
    suspects(t, 11, 12, 13, 14)
    t.approved(9, 19)
    t.full()

    t.ticks(1)
    assert t.built[1:] == [[11, 12]]
    assert reasons(t) == {11: None, 12: None, 13: "split", 14: "split", 19: "split"}

    # A conflict with the base goes before it.
    conflict(t, TIP, head_of(19))
    t.ticks(1)
    assert reasons(t)[19] == "base-conflict"


def test_a_suspect_tested_alone_leaves_the_others_waiting_for_the_split(t):
    suspects(t, 11, 12)
    t.approved(9, 19)
    t.seed.checks(11, "all", "pending")

    t.ticks(1)
    assert reasons(t) == {11: None, 12: "split", 19: "split"}


def test_the_split_goes_before_the_reason_of_the_half_under_test_only_while_it_lasts(t):
    suspects(t, 11, 12, 13, 14)
    t.ticks(1)
    t.seed.checks(t.batches()[-1], "all", "pending")
    t.approved(9, 19)
    t.full()
    t.ticks(1)
    assert reasons(t)[19] == "split"

    rm_f(t.path("batch-suspects"))
    t.ticks(1)
    assert reasons(t)[19] == "approved-later"


# --- what it costs ----------------------------------------------------------------


def test_the_reasons_and_the_work_under_way_cost_a_queue_part_no_github_call(t):
    batch = left_out(t)
    t.full()
    t.behind(10, 11)
    conflict(t, TIP, head_of(13))
    assert t.tick() == 0

    assert t.tick(gh_class=OperationsGh) == 0
    assert reasons(t) == {11: "approved-later", 12: None, 13: "base-conflict", 14: None}
    assert work(t) == [item("ci", 12, 14, batch=batch)]
    # From the listing of the approvals to the one look at the batch PR, and then the
    # tick's listing of the issues to pick up.
    start = t.gh.operations.index("adapter_prs_open_labelled")
    assert t.gh.operations[start:] == [
        "adapter_prs_open_labelled", "adapter_issues_state_labels", "adapter_user_permission",
        "adapter_pr_authored", "adapter_user_permission", "adapter_pr_comments",
        "adapter_commits_with_checks", "adapter_commits_compared", LOOK,
        "adapter_issues_any_labelled_rows"]
