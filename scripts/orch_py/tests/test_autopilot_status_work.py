"""The work under way that the part merge_queue of the status file holds, as `orch.sh
autopilot tick` and `tick --queue` leave it: the state of each base branch, the PRs and
the failed checks its item names, when the state began, and what an item is kept or
dropped for - run in-process through autopilot.run on test_autopilot_batch_split.py's
fixture. Each case asserts what a reader of the file sees. The part's other lists are
test_autopilot_status_merges.py's."""
from __future__ import annotations

import pytest

from conftest import API_LIMIT, CUT_OFF, before_first_call, iso
from orch.gh import GhFailed
from test_autopilot_batch_conflicts import conflict
from test_autopilot_batch_landing import unanswered
from test_autopilot_batch_refusal import pushes_answer
from test_autopilot_batch_split import answers, build, failing_batch, suspects, t  # noqa: F401
from test_autopilot_breakage_exemption import repairs
from test_autopilot_breakage_issue import FILED, LISTING
from test_autopilot_merge_batch import (BATCH_BRANCH, ready, turn_begun, under_test,
                                        undeletable)
from test_autopilot_merge_queue import (FAILED, OLDER, PASSED, QUEUE_PART, TIP, SilentGh, between,
                                        main_settles, newer_commit_runs)
from test_autopilot_status_file import OperationsGh, status
from test_autopilot_status_merges import OPEN_PRS, unchecked
from test_autopilot_tick import NOW, TickCountingGh, head_of

ISSUES = {12: 7, 13: 8, 14: 9}
SUITE = [FAILED[1]]


def item(state, *prs, batch=None, base="main", since=NOW, failing=(), splitting=False):
    """The item of <base> in <state> since <since>, which holds <prs>, in the batch PR
    #<batch>."""
    return {"base": base, "state": state, "since": iso(since), "batch_pr": batch,
            "prs": [{"issue": ISSUES[pr], "title": "Widget %d" % pr, "pr": pr} for pr in prs],
            "failing": list(failing), "splitting": splitting}


def renamed(item_of, pr, title):
    """<item_of>, an item, with <title> as that of its PR #<pr>."""
    prs = [{**held, "title": title} if held["pr"] == pr else held for held in item_of["prs"]]
    return {**item_of, "prs": prs}


def work(t):
    """The work under way the file lists."""
    return status(t)["merge_queue"]["work"]


def told(t):
    """The state, the PRs, the batch PR and whether a failed batch is being split, of the
    one item the file lists."""
    [only] = work(t)
    return only["state"], [pr["pr"] for pr in only["prs"]], only["batch_pr"], only["splitting"]


def state_and_failing(t):
    """The state and the failed checks of the one item the file lists."""
    [only] = work(t)
    return only["state"], only["failing"]


def failing_base(t):
    """The check "suite" fails on main's tip."""
    t.seed.commit_checks(TIP, FAILED)


def base_ci_unread(t):
    """The tick's first read of the CI of main fails."""
    t.seed.fail_times("adapter_commit_checks", 1, "HTTP 502")


def alone(t, *labels):
    """PRs go one at a time, and PR #12 of issue #7, carrying <labels> too, is behind
    main."""
    t.set("merge-batch", "1")
    t.full()
    t.behind(7, 12, *labels)
    t.seed.pr_title(12, "Widget 12")


def landed_shown_open(t, capsys):
    """Land the batch of #12, #13 and #14, main settled, while GitHub shows its PRs open:
    the batch PR's number."""
    batch = ready(t, capsys)
    # GitHub shows the batch PR alone as merged, and gave its merge no answer.
    t.landed = lambda commit: t.base(commit, TIP)
    assert t.tick(gh_class=unanswered(t, merges=True)) == 0
    main_settles(t)
    return batch


# --- the twelve states ------------------------------------------------------------

# What the CI of main comes to under a state that goes before the one it tells, with the
# failed checks the item then names.
BASE_CI = [(lambda t: None, ()), (failing_base, SUITE), (base_ci_unread, ())]
BASE_CI_IDS = ["alone", "before a failing base", "before a base whose CI could not be read"]


@pytest.mark.parametrize("change, failing", BASE_CI, ids=BASE_CI_IDS)
def test_a_base_under_another_clone_s_batch_waits_for_it_and_lists_no_pr(t, change, failing):
    batch = under_test(t)
    t.env["ORCH_HOST_ID"] = "other-host"
    change(t)

    assert t.tick() == 0
    assert work(t) == [item("other-clone", batch=batch, failing=failing)]


@pytest.mark.parametrize("change, failing", BASE_CI, ids=BASE_CI_IDS)
def test_a_base_with_a_leftover_batch_branch_waits_for_its_delete(t, change, failing):
    t.three()
    t.git.origin[BATCH_BRANCH] = "3" * 40
    change(t)

    assert t.tick() == 0
    assert work(t) == [item("leftover", failing=failing)]


@pytest.mark.parametrize("fail", [
    lambda t, batch: (t.seed.pr_labels(13), undeletable(t)),
    lambda t, batch: (t.behind(10, 11), t.green(batch), undeletable(t)),
], ids=["given up", "merged"])
def test_a_batch_whose_branch_cannot_be_deleted_leaves_the_base_waiting_for_that(t, fail):
    fail(t, under_test(t))

    assert t.tick() == 0
    assert work(t) == [item("leftover")]


def test_an_opening_with_no_answer_leaves_the_base_waiting_for_the_branch(t):
    t.three()
    t.seed.fail_times("adapter_pr_create", 1, "HTTP 502")

    assert t.tick() == 0
    assert work(t) == [item("leftover")]


def test_a_failing_base_holds_the_approved_prs_and_names_its_failed_checks(t):
    t.three()
    failing_base(t)

    assert t.tick() == 0
    assert work(t) == [item("held", failing=SUITE)]


@pytest.mark.parametrize("also", [
    lambda t: None,
    lambda t: t.claim(8, host="other-host", phase="sync"),
    lambda t: (t.seed.pr_labels(13), t.seed.fail("adapter_pr_close", "HTTP 502")),
], ids=["alone", "before a session", "before a batch being given up"])
def test_a_failing_base_holds_the_open_batch_which_is_named_with_its_prs(t, also):
    batch = under_test(t)
    failing_base(t)
    also(t)

    assert t.tick() == 0
    assert work(t) == [item("held", 12, 13, 14, batch=batch, failing=SUITE)]


def test_a_base_settles_after_a_merge_while_approved_prs_still_wait(t):
    turn_begun(t)
    t.seed.checks(14, "all", "green")

    assert t.tick() == 0
    assert t.merged(14) == [True]
    assert work(t) == [item("settling")]


def test_a_conflict_is_being_resolved_where_prs_go_one_at_a_time(t):
    alone(t, "orch:sync")

    assert t.tick() == 0
    assert work(t) == [item("conflict", 12)]


@pytest.mark.parametrize("operation", ["adapter_pr_comment", "adapter_pr_close"],
                         ids=["its comment", "its close"])
def test_a_batch_whose_end_github_did_not_take_is_being_given_up(t, operation):
    batch = under_test(t)
    t.seed.pr_labels(13)
    t.seed.fail(operation, "HTTP 502")

    assert t.tick() == 0
    assert work(t) == [item("giving-up", 12, 13, 14, batch=batch)]


def test_a_batch_waits_for_the_session_of_one_of_its_prs(t):
    batch = under_test(t)
    t.claim(8, host="other-host", phase="sync")

    assert t.tick() == 0
    assert work(t) == [item("session", 12, 13, 14, batch=batch)]


def test_a_pr_alone_waits_for_the_session_of_its_issue(t):
    alone(t)
    t.claim(7, host="other-host", phase="merge")

    assert t.tick() == 0
    assert work(t) == [item("session", 12)]


def test_a_pr_whose_sync_is_left_to_a_later_tick_is_being_synced(t):
    alone(t)
    t.seed.fail_times("adapter_claim_create", 1, "HTTP 500 push")

    assert t.tick() == 0
    assert work(t) == [item("syncing", 12)]


def test_a_base_that_has_yet_to_settle_goes_before_the_sync_that_waits_for_it(t):
    alone(t)
    t.approved(9, 14)
    t.seed.pr_merge_commit(14, "4" * 40)
    assert t.tick() == 0
    t.base("4" * 40, TIP)

    t.after(1)
    assert t.tick() == 0
    assert work(t) == [item("settling")]


RERUN = "adapter_run_rerun_failed_jobs"


@pytest.mark.parametrize("answer", [
    lambda t: None, lambda t: t.seed.fail_times(RERUN, 1, "HTTP 502"),
], ids=["accepted", "not answered"])
def test_the_ci_of_a_failed_batch_is_rerun_until_that_is_over(t, capsys, answer):
    batch = failing_batch(t, capsys)
    answer(t)
    assert t.tick() == 0
    assert work(t) == [item("rerun", 12, 13, 14, batch=batch)]

    answers(t, batch, "pending", build("pending", 2), PASSED)
    t.after(60)
    assert t.tick() == 0
    assert work(t) == [item("rerun", 12, 13, 14, batch=batch)]

    # It has passed, and GitHub computes whether the PR can be merged.
    answers(t, batch, "green", build("pass", 2), PASSED)
    t.seed.pr_mergeable(batch, "UNKNOWN")
    t.after(120)
    assert t.tick() == 0
    assert work(t) == [item("ci", 12, 13, 14, batch=batch, since=NOW + 120)]


def test_an_unanswered_rerun_is_still_told_once_its_base_is_held_no_more(t, capsys):
    batch = failing_batch(t, capsys)
    t.seed.fail_times(RERUN, 1, "HTTP 502")
    assert t.tick() == 0
    answers(t, batch, "pending", build("pending", 2), PASSED)
    failing_base(t)
    t.after(60)
    assert t.tick() == 0
    assert told(t) == ("held", [12, 13, 14], batch, False)

    t.seed.commit_checks(TIP, PASSED)
    t.after(120)
    assert t.tick() == 0
    assert work(t) == [item("rerun", 12, 13, 14, batch=batch, since=NOW + 120)]


@pytest.mark.parametrize("change", [
    lambda t: t.seed.checks(12, "all", "pending"),
    lambda t: t.seed.checks(12, "all", "none"),
    lambda t: t.seed.pr_mergeable(12, "UNKNOWN"),
    lambda t: newer_commit_runs(t, 12),
], ids=["pending", "not reported", "mergeability not computed", "a failure that does not count"])
def test_a_pr_alone_waits_for_ci(t, change):
    t.approved(7, 12)
    t.seed.pr_title(12, "Widget 12")
    change(t)

    assert t.tick() == 0
    assert work(t) == [item("ci", 12)]


@pytest.mark.parametrize("gh_class, change", [
    (TickCountingGh, lambda t: t.seed.fail_times("adapter_claims_create", 1, "HTTP 500 push")),
    (SilentGh, lambda t: None),
], ids=["left to a later tick", "no answer"])
def test_a_green_batch_whose_merge_is_not_known_of_is_being_merged(t, capsys, gh_class, change):
    batch = ready(t, capsys)
    change(t)

    assert t.tick(gh_class=gh_class) == 0
    assert work(t) == [item("merging", 12, 13, 14, batch=batch)]


def test_a_batch_the_base_already_holds_keeps_its_prs_with_their_titles(t, capsys):
    batch = ready(t, capsys)
    assert t.tick(gh_class=unanswered(t, merges=False)) == 0
    # The merge landed, and GitHub still shows every PR as open.
    t.base(t.head(batch), TIP)
    t.claim(8, host="other-host", phase="sync")

    t.after(60)
    assert t.tick() == 0
    assert work(t) == [item("merging", 12, 13, 14, batch=batch)]
    assert status(t)["merge_queue"]["approved"] == []


def test_a_pr_alone_that_landed_since_the_approvals_were_read_is_being_merged(t):
    alone(t)
    t.unwatched()
    landed = "4" * 40
    t.git.merged[landed] = [head_of(12)]
    t.base(landed, TIP)
    # The upkeep of the approvals still finds the tip before.
    t.git.seed("first_parent_commits", "refs/remotes/origin/main", 1, answer=[TIP])

    assert t.tick() == 0
    assert work(t) == [item("merging", 12)]


def test_a_pr_alone_that_has_landed_is_being_merged_until_github_shows_it_merged(t):
    alone(t)
    landed = "4" * 40
    t.git.merged[landed] = [head_of(12)]
    t.base(landed, TIP)
    assert t.tick() == 0
    assert work(t) == [item("merging", 12)]
    assert status(t)["merge_queue"]["approved"] == []

    t.after(60)
    assert t.tick() == 0
    assert work(t) == [item("merging", 12)]

    t.seed.pr(12, "merged", "orch/7-widget", "main")
    assert t.tick() == 0
    assert work(t) == []


def test_a_landed_batch_keeps_its_item_while_github_shows_its_prs_open(t, capsys):
    batch = landed_shown_open(t, capsys)

    t.after(30)
    assert t.tick("--queue") == 0
    assert status(t)["written_at"] == iso(NOW + 30)
    assert work(t) == [item("merging", 12, 13, 14, batch=batch)]


def test_a_landed_batch_keeps_its_prs_also_where_one_was_renamed_since(t, capsys):
    batch = landed_shown_open(t, capsys)
    # The first landed PR told, the lowest issue's, decides the item.
    t.seed.pr_title(12, "Gadget 12")

    t.after(30)
    assert t.tick("--queue") == 0
    assert work(t) == [renamed(item("merging", 12, 13, 14, batch=batch), 12, "Gadget 12")]


def test_the_prs_of_a_batch_the_file_lists_as_merged_are_no_work_while_still_shown_open(
        t, capsys):
    ready(t, capsys)
    # GitHub shows the batch PR alone as merged.
    t.landed = lambda commit: t.base(commit, TIP)
    assert t.tick() == 0

    t.after(60)
    assert t.tick() == 0
    assert t.merged(12, 13, 14) == [False] * 3
    assert [merge["pr"] for merge in status(t)["merge_queue"]["merged"]] == [12, 13, 14]
    assert work(t) == []


def test_a_failed_batch_is_being_split_until_its_next_half_is_open(t):
    suspects(t, 11, 12, 13, 14)
    assert told(t) == ("splitting", [], None, True)

    t.ticks(1)
    assert t.built[1:] == [[11, 12]]
    assert told(t) == ("ci", [11, 12], t.batches()[-1], True)


def test_the_next_half_waits_for_the_session_of_one_of_its_prs(t):
    suspects(t, 11, 12, 13, 14)
    t.claim(1, host="other-host", phase="sync")

    t.ticks(1)
    assert told(t) == ("session", [11, 12], None, True)


def test_the_split_is_over_with_the_pr_at_fault_set_aside(t):
    suspects(t, 11, 12)
    t.ticks(1)
    assert told(t) == ("settling", [], None, True)

    t.ticks(1)
    assert "needs-human" in t.labels(2)
    assert work(t) == []


# --- a failing base ---------------------------------------------------------------


def fix_waits(t):
    """PR #12 the fix of main, which fails, its checks pending."""
    t.approved(7, 12)
    t.seed.pr_title(12, "Widget 12")
    t.seed.checks(12, "all", "pending")
    repairs(t, 7)
    failing_base(t)


def test_a_failing_base_whose_fix_has_the_turn_shows_the_fix_and_names_the_failed_checks(t):
    fix_waits(t)
    t.behind(8, 13)

    assert t.tick() == 0
    assert work(t) == [item("ci", 12, failing=SUITE)]


def test_the_item_of_a_fix_goes_before_the_batch_that_is_open_beside_it(t):
    t.behind(8, 13)
    t.behind(9, 14)
    assert t.tick() == 0
    fix_waits(t)

    assert t.tick() == 0
    assert work(t) == [item("ci", 12, failing=SUITE)]


def test_once_the_fix_is_set_aside_the_failing_base_holds_the_others(t):
    fix_waits(t)
    t.behind(8, 13)
    t.seed.checks(12, "all", "failing")

    assert t.tick() == 0
    assert "needs-human" in t.labels(7)
    assert work(t) == [item("held", failing=SUITE)]


@pytest.mark.parametrize("change", [
    failing_base, lambda t: t.git.origin.update({BATCH_BRANCH: "3" * 40}),
], ids=["a failing base", "a leftover batch branch"])
def test_a_base_no_approved_pr_waits_for_has_no_item(t, change):
    t.approved(7, 12, "needs-human")
    change(t)

    assert t.tick() == 0
    assert work(t) == []


# --- when a state began -----------------------------------------------------------


def test_a_state_began_when_it_was_first_told_and_a_new_one_when_it_changed(t):
    batch = under_test(t)
    t.after(60)
    assert t.tick() == 0
    assert work(t) == [item("ci", 12, 13, 14, batch=batch)]

    t.claim(8, host="other-host", phase="sync")
    t.after(120)
    assert t.tick() == 0
    assert work(t) == [item("session", 12, 13, 14, batch=batch, since=NOW + 120)]


def test_a_pr_of_the_open_batch_renamed_since_the_last_file_has_its_new_title(t):
    batch = under_test(t)
    t.seed.pr_title(13, "Gadget 13")

    t.after(60)
    assert t.tick() == 0
    assert work(t) == [renamed(item("ci", 12, 13, 14, batch=batch), 13, "Gadget 13")]


def test_a_state_begins_anew_with_another_pr(t):
    alone(t)
    for issue, pr in ((7, 12), (8, 13)):
        t.approved(issue, pr)
        t.seed.checks(pr, "all", "pending")
        t.seed.pr_title(pr, "Widget %d" % pr)
    assert t.tick() == 0
    assert work(t) == [item("ci", 12)]

    t.seed.pr_labels(12)
    t.after(60)
    assert t.tick() == 0
    assert work(t) == [item("ci", 13, since=NOW + 60)]


def test_a_base_settles_anew_after_another_merge(t):
    t.set("merge-batch", "1")
    for issue, pr in ((7, 12), (8, 13), (9, 14)):
        t.approved(issue, pr)
    assert t.tick() == 0
    assert work(t) == [item("settling")]

    t.after(60)
    assert t.tick() == 0
    assert t.merged(12, 13, 14) == [True, True, False]
    assert work(t) == [item("settling", since=NOW + 60)]


# --- what is kept and what goes ---------------------------------------------------


def failing_read(*_):
    raise GhFailed("git could not read it")


class Unread(TickCountingGh):
    """A GitHub that tells the checks of no PR."""

    def pr_checks(self, n, scope):
        raise GhFailed("HTTP 502\n")


@pytest.mark.parametrize("change, gh_class", [
    (lambda t: t.seed.fail("adapter_pr_authored", "HTTP 502"), TickCountingGh),
    (lambda t: (t.seed.pr_labels(13), t.seed.fail("adapter_pr_for_approval", "HTTP 502")),
     TickCountingGh),
    (lambda t: [unchecked(t, pr) for pr in (12, 13, 14)], TickCountingGh),
    (lambda t: None, Unread),
    (lambda t: t.seed.fail("adapter_prs_open_labelled", API_LIMIT + "\n"), TickCountingGh),
], ids=["the batch PR", "a PR that changed", "the approvals", "its checks", "a GitHub pause"])
def test_a_base_that_could_not_be_judged_keeps_its_last_item(t, change, gh_class):
    batch = under_test(t)
    change(t)

    t.after(60)
    assert t.tick(gh_class=gh_class) == 0
    assert work(t) == [item("ci", 12, 13, 14, batch=batch)]


def test_a_pause_after_a_sync_request_ends_the_step_and_keeps_the_last_item(t):
    batch = under_test(t)
    t.green(batch)
    t.behind(10, 11)
    conflict(t, TIP, head_of(11))
    t.seed.fail_times("adapter_issue_relabel", 1, API_LIMIT)

    t.after(60)
    assert t.tick() == 0
    assert t.merged(batch) == [False]
    assert work(t) == [item("ci", 12, 13, 14, batch=batch)]


def in_a_sync_session(t):
    """PR #12 is the one approved, in a sync session of another host: the item's PRs."""
    t.behind(7, 12, "orch:sync")
    t.claim(7, host="other-host", phase="sync")
    return ()


def a_batch_in_a_session(t):
    """The open batch, one of whose issues is claimed: the item's PRs."""
    under_test(t)
    t.claim(8, host="other-host", phase="sync")
    return 12, 13, 14


def alone_in_a_session(t):
    """PRs go one at a time, and the one whose turn it is is claimed: the item's PRs."""
    alone(t)
    t.claim(7, host="other-host", phase="merge")
    return ()


@pytest.mark.parametrize("wait", [in_a_sync_session, a_batch_in_a_session, alone_in_a_session])
def test_a_held_base_whose_ci_could_not_be_read_keeps_its_last_item(t, wait):
    prs = wait(t)
    failing_base(t)
    assert t.tick() == 0
    held = work(t)
    batch = t.batches()[0] if prs else None
    assert held == [item("held", *prs, batch=batch, failing=SUITE)]

    base_ci_unread(t)
    t.after(60)
    assert t.tick() == 0
    assert work(t) == held


def held_batch_in_a_session(t):
    prs = a_batch_in_a_session(t)
    return item("held", *prs, batch=t.batches()[0], failing=SUITE)


def held_pr_in_a_session(t):
    alone_in_a_session(t)
    return item("held", failing=SUITE)


def another_clone_s_batch(t):
    batch = under_test(t)
    t.env["ORCH_HOST_ID"] = "other-host"
    return item("other-clone", batch=batch, failing=SUITE)


def leftover_branch(t):
    t.three()
    t.git.origin[BATCH_BRANCH] = "3" * 40
    return item("leftover", failing=SUITE)


def given_up_but_github_fails(operation):
    """A batch is given up, and GitHub does not take the write <operation>."""
    def given_up(t):
        batch = under_test(t)
        t.seed.pr_labels(13)
        t.seed.fail(operation, "HTTP 502")
        return item("held", 12, 13, 14, batch=batch, failing=SUITE)
    return given_up


def batch_the_base_has(t):
    batch = under_test(t)
    # GitHub still shows every PR as open.
    landed = "4" * 40
    t.git.merged[landed] = [t.head(batch), head_of(12), head_of(13), head_of(14)]
    t.base(landed, TIP)
    return item("held", 12, 13, 14, batch=batch, failing=SUITE)


@pytest.mark.parametrize("prepare", [
    held_batch_in_a_session, held_pr_in_a_session, another_clone_s_batch, leftover_branch,
    given_up_but_github_fails("adapter_pr_comment"), given_up_but_github_fails("adapter_pr_close"),
    batch_the_base_has,
], ids=["a batch in a session", "a PR in a session", "another clone's batch",
        "a leftover batch branch", "a given up batch's comment", "a given up batch's close",
        "a batch the base has"])
def test_a_queue_part_that_ends_before_the_base_s_ci_keeps_its_failed_checks_and_start(t, prepare):
    expected = prepare(t)
    failing_base(t)
    assert t.tick() == 0
    assert work(t) == [expected]

    main_settles(t)
    operations = between(t)
    assert QUEUE_PART in operations
    assert "adapter_commit_checks" not in operations
    assert status(t)["written_at"] == iso(NOW + 15)
    assert work(t) == [expected]

    t.after(60)
    assert t.tick() == 0
    assert work(t) == [expected]


def test_a_base_stays_held_over_its_failed_checks_as_a_queue_part_gives_its_batch_up(t):
    batch = under_test(t)
    failing_base(t)
    assert t.tick() == 0
    assert work(t) == [item("held", 12, 13, 14, batch=batch, failing=SUITE)]
    t.seed.pr_labels(13)

    main_settles(t)
    assert QUEUE_PART in between(t)
    assert t.seed.pr_state_of(batch) == "CLOSED"
    assert state_and_failing(t) == ("held", SUITE)

    t.after(60)
    assert t.tick() == 0
    assert state_and_failing(t) == ("held", SUITE)


def breakage_issue_closed(t):
    """The issue the tick before filed for the breakage of the base is closed."""
    assert "base-broken" in t.labels(FILED)
    t.seed.issue(FILED, "closed", "base-broken")


@pytest.mark.parametrize("prepare", [held_batch_in_a_session, held_pr_in_a_session],
                         ids=["a batch in a session", "a PR in a session"])
@pytest.mark.parametrize("unwatch", [
    lambda t: (breakage_issue_closed(t), t.unwatched()),
    lambda t: t.seed.fail_times(LISTING, 1, "HTTP 502"),
    lambda t: t.seed.fail("adapter_prs_merged_closing", "HTTP 502"),
], ids=["the watch off", "the breakage issues unread", "the merged PRs unread"])
def test_a_tick_whose_watch_does_not_read_a_held_base_keeps_its_failed_checks_and_start(
        t, prepare, unwatch):
    expected = prepare(t)
    failing_base(t)
    t.seed.next_issue(FILED)
    assert t.tick() == 0
    assert work(t) == [expected]
    unwatch(t)

    t.after(60)
    assert t.tick(gh_class=OperationsGh) == 0
    assert "adapter_commit_checks" not in t.gh.operations
    assert status(t)["merge_queue"]["read_at"] == iso(NOW + 60)
    assert work(t) == [expected]


def test_a_held_base_that_is_not_watched_keeps_its_failed_checks_and_start(t):
    t.base(OLDER, name="uat")
    t.approved(8, 13, base="uat", tip=OLDER)
    t.claim(8, host="other-host", phase="merge")
    t.seed.commit_checks(OLDER, FAILED)
    t.seed.next_issue(FILED)
    assert t.tick() == 0
    held = item("held", base="uat", failing=SUITE)
    assert work(t) == [held]
    breakage_issue_closed(t)
    # The tick then watches the configured base, main, alone.
    t.seed.fail(OPEN_PRS, "HTTP 502")

    t.after(60)
    assert t.tick() == 0
    assert status(t)["merge_queue"]["read_at"] == iso(NOW + 60)
    assert work(t) == [held]


def unbuildable(t):
    """Git can put no batch commit together."""
    t.git.merge_commit = failing_read


@pytest.mark.parametrize("fail", [
    unbuildable,
    lambda t: pushes_answer(t, CUT_OFF + "\n"),
], ids=["git could not build it", "no answer to the push of its branch"])
def test_a_base_whose_next_batch_is_not_known_to_be_there_keeps_its_last_item(t, fail):
    t.behind(7, 12)
    t.seed.pr_title(12, "Widget 12")
    t.claim(7, host="other-host", phase="merge")
    assert t.tick() == 0
    t.behind(8, 13)
    t.behind(9, 14)
    fail(t)

    t.after(60)
    assert t.tick() == 0
    assert (t.batches(), work(t)) == ([], [item("session", 12)])


def test_a_base_whose_every_approval_is_unread_keeps_its_last_item_with_no_batch_open(t):
    alone(t)
    t.seed.checks(12, "all", "pending")
    t.claim(7, host="other-host", phase="merge")
    assert t.tick() == 0
    unchecked(t, 12)

    t.after(60)
    assert t.tick() == 0
    assert work(t) == [item("session", 12)]


def test_a_pause_that_ends_the_steps_keeps_the_items_of_the_bases_after_it(t):
    t.set("merge-batch", "1")
    t.base(OLDER, name="uat")
    t.approved(7, 12)
    t.approved(8, 13, base="uat", tip=OLDER)
    for pr in (12, 13):
        t.seed.pr_title(pr, "Widget %d" % pr)
        t.seed.checks(pr, "all", "pending")
    assert t.tick() == 0
    before = work(t)
    assert before == [item("ci", 12), item("ci", 13, base="uat")]

    class Limited(TickCountingGh):
        """A GitHub whose rate limit is reached as the first turn is read."""

        def pr_checks(self, n, scope):
            self._failing("adapter_pr_checks")
            return super().pr_checks(n, scope)

    t.seed.fail("adapter_pr_checks", API_LIMIT)
    t.after(60)
    assert t.tick(gh_class=Limited) == 0
    assert work(t) == before


@pytest.mark.parametrize("change", [
    lambda t: t.seed.pr_labels(12),
    lambda t: t.seed.labels(7, "orch:done", "needs-human"),
], ids=["its approval withdrawn", "its issue waiting on the human"])
def test_a_base_in_no_state_any_more_has_no_item(t, change):
    alone(t)
    t.claim(7, host="other-host", phase="merge")
    assert t.tick() == 0
    change(t)

    assert t.tick() == 0
    assert work(t) == []


def test_a_pr_whose_issue_got_needs_human_leaves_a_queue_whose_approvals_are_unread(t):
    alone(t)
    t.claim(7, host="other-host", phase="merge")
    assert t.tick() == 0
    assert work(t) == [item("session", 12)]
    t.seed.labels(7, "orch:done", "needs-human")
    t.seed.fail("adapter_prs_open_labelled", "HTTP 502")

    assert t.tick() == 0
    queue = status(t)["merge_queue"]
    assert (queue["work"], queue["approved"]) == ([], [])


@pytest.mark.parametrize("before, listing, after, left", [
    ((), "issues_any_labelled_rows", ("needs-human",), []),
    (("needs-human",), "prs_open_labelled", (), [12]),
], ids=["added after the approvals were read", "removed before they were read"])
def test_a_listing_newer_than_the_approvals_alone_takes_a_pr_off_the_queue(
        t, monkeypatch, before, listing, after, left):
    alone(t, "orch:sync", *before)
    t.claim(7, host="other-host", phase="merge")
    before_first_call(monkeypatch, TickCountingGh, listing,
                      lambda: t.seed.labels(7, "orch:done", "orch:sync", *after))

    assert t.tick() == 0
    queue = status(t)["merge_queue"]
    assert [pr["pr"] for base in queue["work"] for pr in base["prs"]] == left
    assert [pr["pr"] for pr in queue["approved"]] == left


@pytest.mark.parametrize("change", [lambda t: None, base_ci_unread],
                         ids=["alone", "with the base's CI unread"])
def test_a_batch_given_up_leaves_its_base_in_no_state(t, change):
    under_test(t)
    t.seed.pr_labels(13)
    change(t)

    assert t.tick() == 0
    assert work(t) == []


def test_a_batch_found_merged_goes_also_where_the_queue_takes_no_step(t, capsys):
    batch = ready(t, capsys)
    assert t.tick(gh_class=unanswered(t, merges=True)) == 0
    assert told(t) == ("merging", [12, 13, 14], batch, False)
    t.seed.fail("adapter_prs_open_labelled", "HTTP 502")

    assert t.tick() == 0
    assert work(t) == []


def test_a_pr_whose_sync_session_the_tick_stops_instead_of_starting_has_no_item(t):
    t.set("merge-batch", "1")
    t.behind(7, 12, "orch:sync")

    # No side checkout here holds the issue.
    assert t.tick() == 0
    assert "needs-human" in t.labels(7)
    assert work(t) == []


def test_the_item_of_a_batch_stays_with_all_its_prs_once_the_issue_of_one_is_stopped(t):
    under_test(t)
    assert t.tick() == 0
    before = work(t)
    assert [pr["pr"] for pr in before[0]["prs"]] == [12, 13, 14]
    # Stale cleanup stops issue #7 in a tick whose queue takes no step.
    t.claim(7, phase="sync")
    t.seed.fail("adapter_prs_open_labelled", "HTTP 502")

    assert t.tick() == 0
    assert "needs-human" in t.labels(7)
    assert [pr["pr"] for pr in status(t)["merge_queue"]["approved"]] == [13, 14]
    assert work(t) == before


def test_a_queue_part_between_two_ticks_renews_the_work_too(t):
    batch = under_test(t)
    t.behind(10, 11)
    t.green(batch)

    t.after(15)
    assert t.tick("--queue") == 0
    assert t.merged(batch) == [True]
    assert work(t) == [item("settling", since=NOW + 15)]


# --- what ends the kept failure ---------------------------------------------------


def test_a_base_read_as_green_loses_the_failed_checks_a_queue_part_kept(t):
    held = held_batch_in_a_session(t)
    failing_base(t)
    assert t.tick() == 0
    main_settles(t)
    between(t)
    assert work(t) == [held]

    t.seed.commit_checks(TIP, PASSED)
    t.after(60)
    assert t.tick() == 0
    assert work(t) == [item("session", 12, 13, 14, batch=held["batch_pr"], since=NOW + 60)]


@pytest.mark.parametrize("argv", [(), ("--queue",)], ids=["a tick", "a queue part"])
def test_a_base_whose_fix_was_just_merged_settles_and_names_no_failed_check(t, argv):
    fix_waits(t)
    t.behind(8, 13)
    assert t.tick() == 0
    assert work(t) == [item("ci", 12, failing=SUITE)]
    t.seed.checks(12, "all", "green")

    t.after(15)
    assert t.tick(*argv) == 0
    assert t.merged(12, 13) == [True, False]
    assert work(t) == [item("settling", since=NOW + 15)]


def test_a_base_never_read_with_no_last_item_names_no_failed_check(t):
    t.unwatched()
    alone_in_a_session(t)
    failing_base(t)

    assert t.tick(gh_class=OperationsGh) == 0
    assert "adapter_commit_checks" not in t.gh.operations
    assert work(t) == [item("session", 12)]
