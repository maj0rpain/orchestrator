"""The part merge_queue of the status file, as `orch.sh autopilot tick` and `tick
--queue` leave it: the PRs the watcher merged in the last 24 hours, the approved PRs in
the queue's order, the finished PRs without an approval, when the part is written and
what each write leaves alone - run in-process through autopilot.run on
test_autopilot_merge_batch.py's fixture. Each case asserts what a reader of the file
sees. The other parts are test_autopilot_status_file.py's, which this fixture's modules
import."""
from __future__ import annotations

import json
import os

import pytest

from conftest import API_LIMIT, iso, marker_of
from orch.git import GitFailure
from test_autopilot_batch_landing import merged_note, unanswered
from test_autopilot_breakage_exemption import repairs
from test_autopilot_merge_batch import newer_comments, ready, t, under_test  # noqa: F401
from test_autopilot_merge_queue import FAILED, OLDER, PASSED, TIP, main_settles
from test_autopilot_status_file import OperationsGh, status
from test_autopilot_tick import NOW, TickCountingGh, head_of
from test_review_base_ci import check


def merge(issue, pr, at=NOW, batch=None):
    """The item of PR #<pr> of issue #<issue>, merged at <at>, in the batch PR
    #<batch>."""
    return {"issue": issue, "title": "Widget %d" % pr, "pr": pr, "merged_at": iso(at),
            "batch_pr": batch}


def merged_alone(t):
    """PR #12 of issue #7 approved, up to date and green, so that it is merged with no
    batch."""
    t.approved(7, 12)
    t.seed.pr_title(12, "Widget 12")


# --- what is listed ---------------------------------------------------------------


def test_a_tick_lists_a_pr_it_merged_alone(t):
    merged_alone(t)

    assert t.tick() == 0
    assert status(t)["merge_queue"] == {
        "read_at": iso(NOW), "work": [], "approved": [], "merged": [merge(7, 12)],
        "unapproved": {"read_at": iso(NOW), "items": []}}


def merges(t):
    """The merges the file lists."""
    return status(t)["merge_queue"]["merged"]


def of_the_batch(batch, at=NOW):
    """The items of PRs #12, #13 and #14, merged at <at> in the batch PR #<batch>."""
    return [merge(issue, pr, at, batch) for issue, pr in ((7, 12), (8, 13), (9, 14))]


def test_a_tick_lists_each_pr_of_a_batch_it_merged_with_the_batch_pr(t, capsys):
    batch = ready(t, capsys)
    t.after(60)

    assert t.tick() == 0
    assert merges(t) == of_the_batch(batch, NOW + 60)


@pytest.mark.parametrize("queue_part_between", [False, True],
                         ids=["the next tick", "a queue part between the two"])
def test_a_batch_merge_with_no_answer_is_listed_by_the_tick_that_finds_it_merged(
        t, capsys, queue_part_between):
    batch = ready(t, capsys)
    assert t.tick(gh_class=unanswered(t, merges=True)) == 0
    assert merges(t) == []
    if queue_part_between:
        t.after(30)
        main_settles(t)
        assert t.tick("--queue") == 0
        assert status(t)["written_at"] == iso(NOW + 30)
        assert merges(t) == []

    t.after(60)
    assert t.tick() == 0
    assert merges(t) == of_the_batch(batch)


def test_a_batch_whose_landing_is_paid_again_is_listed_once(t, capsys):
    batch = ready(t, capsys)
    assert t.tick() == 0

    # The look at whether GitHub shows its PRs as merged is due by then.
    t.after(600)
    assert t.tick() == 0
    assert t.kept("batch-landing") == []
    assert merges(t) == of_the_batch(batch)


def test_a_landing_record_of_an_older_version_lists_nothing_and_is_paid(t, capsys):
    batch = ready(t, capsys)
    assert t.tick(gh_class=unanswered(t, merges=True)) == 0
    record = json.loads(t.text("batch-landing/%d" % batch))
    del record["prs"]
    t.put("batch-landing/%d" % batch, json.dumps(record))

    assert t.tick() == 0
    assert merges(t) == []
    assert [t.seed.pr_comments_of(pr) for pr in (12, 13, 14)] == [[merged_note(batch)]] * 3


def test_a_landing_record_that_lists_its_prs_is_read_and_paid(t, capsys):
    batch = ready(t, capsys)
    assert t.tick(gh_class=unanswered(t, merges=True)) == 0
    t.put("batch-landing/%d" % batch, json.dumps({
        "batch": batch, "base": "main", "commit": t.head(batch), "at": NOW,
        "untold": [12, 13, 14], "unlooked": [12, 13, 14],
        "prs": [[7, 12, "Widget 12"], [8, 13, "Widget 13"], [9, 14, "Widget 14"]]}))

    assert t.tick() == 0
    assert merges(t) == of_the_batch(batch)
    assert [t.seed.pr_comments_of(pr) for pr in (12, 13, 14)] == [[merged_note(batch)]] * 3


DAY = 24 * 3600


@pytest.mark.parametrize("pause", [None, "github-limit"])
def test_a_merge_leaves_the_list_after_24_hours_also_while_a_pause_holds_the_queue(t, pause):
    merged_alone(t)
    assert t.tick() == 0
    if pause:
        t.pause(pause, NOW + DAY + 600)

    t.after(DAY)
    assert t.tick() == 0
    assert merges(t) == [merge(7, 12)]

    t.after(DAY + 1)
    assert t.tick() == 0
    assert merges(t) == []


# --- the PRs without an approval --------------------------------------------------


def finished(t, issue, pr, *labels):
    """Issue #<issue> at orch:done, carrying <labels> too, and its green, ready PR #<pr>
    without an approval."""
    t.seed.issue(issue, "open", "orch:done", *labels)
    t.seed.title(issue, "Issue %d" % issue)
    t.open_pr(issue, pr, checks="green")


def unapproved(t):
    """The list of the PRs without an approval in the file."""
    return status(t)["merge_queue"]["unapproved"]


def without_the_unapproved(t):
    """merge_queue without that list, which has a read time of its own."""
    return {name: value for name, value in status(t)["merge_queue"].items()
            if name != "unapproved"}


def unapproved_items(*pairs):
    """The items of the PRs of <pairs>, (issue, PR) each."""
    return [{"issue": issue, "title": "Issue %d" % issue, "pr": pr} for issue, pr in pairs]


def test_a_tick_lists_each_ready_pr_of_a_done_issue_without_an_approval(t):
    finished(t, 8, 12)
    finished(t, 7, 13)
    finished(t, 5, 14)
    t.seed.pr_draft(14)
    t.approved(6, 15)
    finished(t, 9, 16, "needs-human")
    t.seed.issue(10, "open", "orch:review")
    t.open_pr(10, 17)

    assert t.tick() == 0
    assert unapproved(t) == {"read_at": iso(NOW), "items": unapproved_items((7, 13), (8, 12))}


OPEN_PRS, DONE_ISSUES = "adapter_prs_open_mergeability", "adapter_issues_labelled_rows"


@pytest.mark.parametrize("listing", [OPEN_PRS, DONE_ISSUES])
def test_a_tick_that_could_not_read_both_listings_keeps_the_last_prs_and_read_time(t, listing):
    finished(t, 7, 12)
    assert t.tick() == 0
    before = unapproved(t)
    finished(t, 8, 13)
    t.seed.fail(listing, "HTTP 502")

    t.after(60)
    assert t.tick() == 0
    assert unapproved(t) == before == {"read_at": iso(NOW), "items": unapproved_items((7, 12))}
    assert status(t)["merge_queue"]["read_at"] == iso(NOW + 60)


@pytest.mark.parametrize("listing", [OPEN_PRS, DONE_ISSUES])
def test_the_prs_without_an_approval_are_left_out_until_they_were_read_once(t, listing):
    finished(t, 7, 12)
    t.seed.fail(listing, "HTTP 502")

    assert t.tick() == 0
    assert "unapproved" not in status(t)["merge_queue"]


def test_a_pr_approved_since_the_listings_leaves_the_prs_without_an_approval(t):
    finished(t, 7, 12)
    finished(t, 8, 13)
    assert t.tick() == 0
    t.approved(7, 12)
    main_settles(t)

    t.after(15)
    assert t.tick("--queue") == 0
    assert unapproved(t) == {"read_at": iso(NOW), "items": unapproved_items((8, 13))}


def test_a_pr_still_without_an_approval_after_a_merge_in_the_tick_is_listed(t):
    merged_alone(t)
    finished(t, 8, 13, "orch:running")

    assert t.tick() == 0
    assert t.merged(12) == [True]
    assert unapproved(t)["items"] == unapproved_items((8, 13))


def waiting(t):
    """The numbers of the PRs that any of the queue's lists has as still waiting: the
    approved ones, those without an approval and those of the work under way."""
    queue = status(t)["merge_queue"]
    worked = [pr for item in queue["work"] for pr in item["prs"]]
    return {pr["pr"] for pr in [*queue["approved"], *queue["unapproved"]["items"], *worked]}


def fails_its_checks(t, newest):
    """PR #12, which is no merge and holds <newest> as main's newest commit, fails the
    check build, which main's tip passed."""
    t.base(TIP, OLDER)
    t.seed.checks(12, "all", "failing")
    t.seed.commit_checks(head_of(12), check("fail", "build", 10))
    t.seed.commit_checks(TIP, check("pass", "build", 0))
    t.holds(12, newest)


@pytest.mark.parametrize("change, stop", [
    (lambda t: t.seed.labels(7, "orch:done", "orch:sync"), marker_of("refusal", "sync")),
    (lambda t: fails_its_checks(t, OLDER), marker_of("failure", "sync")),
    (lambda t: fails_its_checks(t, TIP), "<!-- orch:failure ci "),
], ids=["as its sync session starts", "over its recovery sync", "over its CI"])
def test_a_pr_whose_issue_the_tick_stops_leaves_the_prs_without_an_approval(t, change, stop):
    finished(t, 7, 12)
    finished(t, 8, 13)
    # No side checkout here holds the issue, so neither sync can be made.
    change(t)

    assert t.tick() == 0
    [comment] = t.seed.comments_of(7)
    assert comment.startswith(stop)
    assert "needs-human" in t.labels(7)
    assert unapproved(t)["items"] == unapproved_items((8, 13))
    assert 12 not in waiting(t)


def stale_with_no_listing(t):
    """Stale cleanup stops issue #7 in a tick that does not list the open PRs and whose
    listings of the issues at orch:done and of the needs-human ones, which would show
    the stop too, fail."""
    t.set("base-breakage", "off")
    t.set("auto-sync", "false")
    t.seed.fail_times(DONE_ISSUES, 2, "HTTP 502")
    t.claim(7, phase="sync")


def green_with_no_listing(t):
    """Issue #7 gets the base stop in a tick whose listing of the issues at orch:done
    fails."""
    t.seed.commit_checks(TIP, PASSED)
    t.seed.fail_times(DONE_ISSUES, 1, "HTTP 502")


@pytest.mark.parametrize("change, stop", [
    (stale_with_no_listing, marker_of("failure", "sync")),
    (green_with_no_listing, marker_of("failure", "base")),
], ids=["by stale cleanup", "over its green base"])
def test_a_pr_whose_issue_the_tick_stops_leaves_the_list_a_tick_keeps(t, change, stop):
    finished(t, 7, 12)
    finished(t, 8, 13)
    # Issue #7 is that of a breakage of main, which its PR has yet to repair.
    repairs(t, 7)
    t.planned(7)
    t.seed.commit_checks(TIP, FAILED)
    assert t.tick() == 0
    assert unapproved(t)["items"] == unapproved_items((7, 12), (8, 13))
    change(t)

    t.after(60)
    assert t.tick() == 0
    assert t.seed.comments_of(7)[-1].startswith(stop)
    assert unapproved(t) == {"read_at": iso(NOW), "items": unapproved_items((8, 13))}
    assert 12 not in waiting(t)


def test_a_pr_whose_issue_got_needs_human_since_leaves_the_list_a_tick_keeps(t):
    finished(t, 7, 12)
    finished(t, 8, 13)
    assert t.tick() == 0
    assert unapproved(t)["items"] == unapproved_items((7, 12), (8, 13))
    # Nothing asks for the listing of the open PRs from here on.
    t.set("base-breakage", "off")
    t.set("auto-sync", "false")
    t.seed.labels(7, "orch:done", "needs-human")

    t.after(60)
    assert t.tick() == 0
    assert unapproved(t) == {"read_at": iso(NOW), "items": unapproved_items((8, 13))}


def test_the_prs_without_an_approval_cost_a_tick_no_github_call(t):
    finished(t, 7, 12)

    assert t.tick(gh_class=OperationsGh) == 0
    assert unapproved(t)["items"] == unapproved_items((7, 12))
    assert [t.gh.operations.count(listing) for listing in (OPEN_PRS, DONE_ISSUES)] == [1, 2]
    # With the listing of the open PRs not asked for, none is made for the list.
    t.set("base-breakage", "off")
    t.set("auto-sync", "false")
    t.after(60)
    assert t.tick(gh_class=OperationsGh) == 0
    assert t.gh.operations.count(OPEN_PRS) == 0
    assert unapproved(t) == {"read_at": iso(NOW), "items": unapproved_items((7, 12))}


# --- the approved PRs -------------------------------------------------------------


def waits(issue, pr, base="main", in_batch=False):
    """The item of the approved PR #<pr> of issue #<issue> into <base>, <in_batch> or not."""
    return {"issue": issue, "title": "Widget %d" % pr, "pr": pr, "base": base,
            "in_batch": in_batch}


def approved(t):
    """The approved PRs the file lists, without what test_autopilot_status_reasons.py
    asserts of each: the open batch PR of its base, and why it waits beside that."""
    return [{name: value for name, value in item.items()
             if name not in ("batch_pr", "left_out", "reason")}
            for item in status(t)["merge_queue"]["approved"]]


def test_a_tick_lists_the_approved_prs_by_base_in_the_queue_s_order(t):
    t.set("merge-batch", "1")
    t.base(OLDER, name="uat")
    t.behind(7, 12)
    t.approved(6, 11, base="uat", tip=OLDER)
    t.approved(9, 14)
    for pr in (11, 12, 14):
        t.seed.pr_title(pr, "Widget %d" % pr)
        t.seed.checks(pr, "all", "pending")

    assert t.tick() == 0
    # PR #14 is up to date with main, so it goes before the older issue's.
    assert approved(t) == [waits(9, 14), waits(7, 12), waits(6, 11, "uat")]


def in_the_batch(*in_batch):
    """The items of PRs #12, #13 and #14, those <in_batch> in the open batch."""
    return [waits(issue, pr, in_batch=pr in in_batch) for issue, pr in ((7, 12), (8, 13), (9, 14))]


def test_the_list_says_which_prs_the_open_batch_holds_from_the_tick_that_opens_it(t):
    batch = under_test(t)
    assert approved(t) == in_the_batch(12, 13, 14)

    t.behind(10, 11)
    t.seed.pr_title(11, "Widget 11")
    assert t.tick() == 0
    assert approved(t) == [*in_the_batch(12, 13, 14), waits(10, 11)]

    # The looks find the batch PR green, and a queue part between two ticks merges it.
    t.green(batch)
    t.after(15)
    assert t.tick("--queue") == 0
    assert t.merged(batch) == [True]
    assert approved(t) == [waits(10, 11)]


@pytest.mark.parametrize("fail, held", [
    (lambda t: None, ()),
    (lambda t: t.seed.fail_times("adapter_pr_close", 1, "HTTP 502"), (12, 13, 14)),
], ids=["closed", "still open as its close failed"])
def test_a_batch_given_up_holds_its_prs_until_it_is_closed(t, fail, held):
    under_test(t)
    t.set("merge-batch", "1")
    fail(t)

    assert t.tick() == 0
    assert approved(t) == in_the_batch(*held)


def test_a_batch_that_cannot_be_read_holds_the_prs_it_held(t):
    under_test(t)
    t.seed.fail("adapter_pr_authored", "HTTP 502")

    assert t.tick() == 0
    assert approved(t) == in_the_batch(12, 13, 14)


@pytest.mark.parametrize("end", [
    lambda t, batch: (t.seed.pr(batch, "closed", "orch-batch/main", "main"),
                      t.git.origin.clear()),
    lambda t, batch: t.seed.pr_body(batch, "Merge this.\n"),
], ids=["closed", "its record gone"])
def test_a_batch_a_human_ends_holds_no_pr_also_where_its_approval_is_not_checked(t, end):
    end(t, under_test(t))
    for pr in (12, 13, 14):
        unchecked(t, pr)

    assert t.tick() == 0
    assert approved(t) == in_the_batch()


@pytest.mark.parametrize("verb", [(), ("--queue",)], ids=["a tick", "a queue part"])
def test_a_pr_that_was_set_aside_leaves_the_list(t, verb):
    t.set("merge-batch", "1")
    merged_alone(t)
    t.behind(8, 13)
    t.seed.pr_title(13, "Widget 13")
    t.seed.checks(12, "all", "pending")
    assert t.tick() == 0
    assert approved(t) == [waits(7, 12), waits(8, 13)]

    t.seed.checks(12, "all", "failing")
    t.after(15)
    assert t.tick(*verb) == 0
    assert "needs-human" in t.labels(7)
    assert approved(t) == [waits(8, 13)]
    assert 12 not in waiting(t)


def test_a_pr_whose_setting_aside_did_not_land_stays_among_the_approved_ones(t):
    t.set("merge-batch", "1")
    merged_alone(t)
    t.seed.checks(12, "all", "failing")
    # The stop's first write, which adds needs-human.
    t.seed.fail_times("adapter_issue_relabel", 1, "HTTP 502")

    assert t.tick() == 0
    assert (t.labels(7), t.seed.claim_held(7)) == (["orch:done"], True)
    assert approved(t) == [waits(7, 12)]


def test_a_pr_whose_issue_waits_on_the_human_is_not_listed(t):
    t.three()
    t.seed.labels(8, "orch:done", "needs-human")

    assert t.tick() == 0
    assert [item["pr"] for item in approved(t)] == [12, 14]


def test_a_pr_whose_sync_session_the_tick_stops_instead_of_starting_leaves_the_list(t):
    t.three()
    t.seed.labels(8, "orch:done", "orch:sync")

    # No side checkout here holds the issue.
    assert t.tick() == 0
    assert "needs-human" in t.labels(8)
    assert [item["pr"] for item in approved(t)] == [12, 14]


def test_a_pr_whose_issue_stale_cleanup_stops_leaves_the_approved_prs_a_tick_keeps(t):
    t.set("merge-batch", "1")
    t.three()
    t.claim(7, host="other-host", phase="sync")
    assert t.tick() == 0
    assert approved(t) == in_the_batch()
    t.gh.claim_delete(7)
    t.claim(7, phase="sync")
    t.seed.fail("adapter_prs_open_labelled", "HTTP 502")

    assert t.tick() == 0
    assert "needs-human" in t.labels(7)
    assert approved(t) == [waits(8, 13), waits(9, 14)]


def unchecked(t, pr, error="HTTP 502"):
    """The approval of PR #<pr> takes a read of the PR alone (newer_comments), which
    fails with <error>."""
    newer_comments(t, pr)
    t.seed.fail("adapter_pr_label_added", error)


def test_a_pr_whose_approval_was_not_checked_keeps_its_entry_after_the_others(t):
    t.set("merge-batch", "1")
    t.three()
    t.claim(7, host="other-host", phase="sync")
    assert t.tick() == 0
    assert approved(t) == in_the_batch()
    unchecked(t, 12)
    t.seed.pr_title(12, "A newer title")
    # A PR no file has listed yet has no entry to keep.
    t.behind(10, 11)
    unchecked(t, 11)

    assert t.tick() == 0
    assert approved(t) == [waits(8, 13), waits(9, 14), waits(7, 12)]


@pytest.mark.parametrize("change", [
    lambda t: t.seed.pr_labels(12),
    lambda t: t.seed.labels(7, "orch:done", "needs-human"),
], ids=["its label is off", "its issue waits on the human"])
def test_an_unchecked_pr_is_dropped_once_github_shows_it_waits_no_more(t, change):
    t.set("merge-batch", "1")
    t.three()
    t.claim(8, host="other-host", phase="sync")
    t.claim(7, host="other-host", phase="sync")
    assert t.tick() == 0
    unchecked(t, 12)
    change(t)

    assert t.tick() == 0
    assert [item["pr"] for item in approved(t)] == [13, 14]


# --- a tick that does not reach its end, and reads that fail ------------------------


def without_the_queue(t):
    """The file without merge_queue and the time it was written."""
    return {name: value for name, value in status(t).items()
            if name not in ("merge_queue", "written_at")}


def test_a_tick_that_dies_after_its_queue_part_leaves_the_merges(t):
    assert t.tick() == 0
    before = without_the_queue(t)
    merged_alone(t)
    t.seed.fail("adapter_issues_any_labelled_rows", "HTTP 502")

    t.after(60)
    assert t.tick() == 1
    assert (merges(t), status(t)["written_at"]) == ([merge(7, 12, NOW + 60)], iso(NOW + 60))
    assert without_the_queue(t) == before


def test_a_write_after_the_queue_part_that_fails_is_warned_of_and_made_up_for_at_the_end(
        t, capsys):
    merged_alone(t)
    path = t.path("status.json")

    class Unwritable(TickCountingGh):
        """A GitHub during whose merge something takes the status file's place, until
        the flow issues are listed."""

        def pr_merge(self, n, sha):
            os.remove(path)
            os.mkdir(path)
            return super().pr_merge(n, sha)

        def issues_any_labelled_rows(self, *labels):
            os.rmdir(path)
            return super().issues_any_labelled_rows(*labels)

    assert t.tick(gh_class=Unwritable) == 0
    assert capsys.readouterr().err == "orch: could not write the status file %s\n" % path
    assert merges(t) == [merge(7, 12)]


@pytest.mark.parametrize("fail", [
    lambda t: t.seed.fail("adapter_prs_open_labelled", "HTTP 502"),
    lambda t: t.seed.fail("adapter_issues_state_labels", "HTTP 502"),
    lambda t: setattr(t.git, "fetch_prune", lambda *_: GitFailure(1, "fatal: no origin\n")),
    lambda t: unchecked(t, 13, API_LIMIT + "\n"),
], ids=["the approvals", "their issues", "the batch branches", "one approval, as a pause begins"])
def test_a_queue_part_that_ends_before_its_first_step_keeps_the_last_data_and_read_time(t, fail):
    t.set("merge-batch", "1")
    merged_alone(t)
    t.behind(8, 13)
    t.seed.pr_title(13, "Widget 13")
    assert t.tick() == 0
    before = without_the_unapproved(t)
    assert (approved(t), len(before["merged"])) == ([waits(8, 13)], 1)
    t.behind(9, 14)
    fail(t)

    t.after(60)
    assert t.tick() == 0
    assert without_the_unapproved(t) == before


def test_a_failed_first_read_leaves_the_part_out(t):
    t.seed.fail("adapter_prs_open_labelled", "HTTP 502")

    assert t.tick() == 0
    assert "merge_queue" not in status(t)


def test_a_last_part_of_a_wrong_shape_is_replaced(t):
    # Each shape that counts as wrong is a case of test_dashboard.py's.
    assert t.tick() == 0
    last = status(t)
    last["merge_queue"]["merged"] = [{"issue": 7}]
    t.put("status.json", json.dumps(last))
    merged_alone(t)

    assert t.tick() == 0
    assert merges(t) == [merge(7, 12)]


# --- between two ticks ------------------------------------------------------------


def waited_for(t):
    """PR #12 of issue #7 approved and waiting for its checks since a tick at NOW, and
    green by now."""
    merged_alone(t)
    t.seed.checks(12, "all", "pending")
    assert t.tick() == 0
    t.seed.checks(12, "all", "green")
    t.after(15)


def test_a_queue_part_between_ticks_rewrites_its_part_and_the_time_alone(t):
    waited_for(t)
    # Another setting and a part from a newer version, neither of them the queue's.
    t.set("cap", "9")
    t.put("status.json", json.dumps(dict(status(t), later={"read_at": iso(NOW)})))
    before = status(t)

    assert t.tick("--queue") == 0
    assert status(t) == dict(before, written_at=iso(NOW + 15), merge_queue={
        "read_at": iso(NOW + 15), "work": [], "approved": [],
        "merged": [merge(7, 12, NOW + 15)], "unapproved": before["merge_queue"]["unapproved"]})


@pytest.mark.parametrize("last", [None, '{"format": 1, "written_at": "2026-0',
                                  '{"format": 2, "running": {"items": []}}'],
                         ids=["missing", "cut short", "another format"])
def test_with_no_usable_last_file_it_writes_the_head_and_its_part_alone(t, last):
    waited_for(t)
    os.remove(t.path("status.json"))
    if last is not None:
        t.put("status.json", last)

    assert t.tick("--queue") == 0
    written = status(t)
    assert list(written) == ["format", "written_at", "repo", "version", "cap", "sync_slots",
                             "merge_queue"]
    assert (written["written_at"], written["repo"]) == (iso(NOW + 15), "acme/widgets")
    assert merges(t) == [merge(7, 12, NOW + 15)]


def test_a_look_that_starts_no_queue_part_leaves_the_file_as_it_was(t):
    waited_for(t)
    t.seed.checks(12, "all", "pending")
    before = t.text("status.json")

    assert t.tick("--queue") == 0
    assert t.text("status.json") == before


def test_a_queue_part_that_dies_leaves_the_file_as_it_was(t):
    waited_for(t)
    before = t.text("status.json")

    class Dying(TickCountingGh):
        """A GitHub that merges a PR as the watcher is ended."""

        def pr_merge(self, n, sha):
            super().pr_merge(n, sha)
            raise SystemExit(1)

    assert t.tick("--queue", gh_class=Dying) == 1
    assert t.merged(12) == [True]
    assert t.text("status.json") == before
