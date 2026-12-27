"""`orch.sh autopilot tick`'s recovery sync: the tick syncing the failing PR of
a flow at orch:done once its base branch is not failing - which PRs it syncs
and which it leaves, at most one per base branch a tick, what a sync that does
not push leaves behind, and the `sync` stop of one that does not get through -
run in-process through autopilot.run on the real
temporary repositories of test_autopilot_merge_sync.py, against the gh fake on
a tmp_path store. Each case asserts the tips on origin, the labels, comments
and claims left, and the tick's messages."""
from __future__ import annotations

from pathlib import Path

import pytest

from conftest import (API_LIMIT, base_sha_of, before_first_call, commit_of, marker_of, run_git,
                      unanswered_push)
from test_autopilot_breakage_exemption import repairs
from test_autopilot_merge import LABEL, record_text
from test_autopilot_merge_queue import HOUR
from test_autopilot_merge_sync import (NOON, NOT_REACHED, UNANSWERED, WIDGET, OriginGh, SideFlow,
                                       SyncRepos, base_failing_for_a_tick, conflicting, late,
                                       refused, refused_for_a_tick, repositories, rewritten,
                                       stop_left_unfinished, tick_unreached)
from test_autopilot_session import refuse_replace_onto
from test_autopilot_status_file import assert_running_as_on_origin, items
from test_autopilot_tick import NOW, TickCountingGh, assert_untouched
from test_review_base_ci import check

GEAR = SideFlow(6, 11, "gear")
GADGET = SideFlow(8, 13, "gadget")
GIZMO = SideFlow(9, 14, "gizmo", base="uat")


@pytest.fixture(scope="module")
def template(tmp_path_factory):
    """The repositories with four flows, three on main and one on uat, built
    once for the module and never changed after."""
    built = repositories(tmp_path_factory.mktemp("recovery-sync"), GEAR, WIDGET, GADGET, GIZMO)
    run_git(built.base / "pusher", "push", "-q", "origin",
            "refs/remotes/origin/main:refs/heads/uat")
    return built


class Recovery(SyncRepos):
    """The repositories with PRs that fail their checks, their bases' CI
    green or none at all, and the case's <monkeypatch>."""

    def __init__(self, template, base, seed, proc, claude_bin, monkeypatch):
        super().__init__(template, base, seed, proc, claude_bin)
        self.monkeypatch = monkeypatch

    def failing(self, *flows):
        """The PR of each of <flows> is open and fails."""
        self.flows = flows
        for flow in flows:
            self.seed.issue(flow.issue, "open", "orch:done")
            self.seed.pr(flow.pr, "open", flow.branch, flow.base)
            self.seed.pr_mergeable(flow.pr, "MERGEABLE")
            self.fails(flow)

    def fails(self, flow=WIDGET, minute=10):
        """The checks of <flow>'s PR, triggered at <minute> on the head it has
        now, failed."""
        self.seed.checks(flow.pr, "all", "failing")
        self.seed.commit_checks(self.pr_tip(flow), check("fail", "build", minute))

    def merged_by_hand(self, flow=WIDGET):
        """Somebody merges main's tip into <flow>'s branch and pushes it."""
        run_git(self.pusher, "fetch", "-q", "origin")
        run_git(self.pusher, "checkout", "-q", "-B", "by-hand",
                "refs/remotes/origin/" + flow.branch)
        run_git(self.pusher, "merge", "-q", "--no-ff", "--no-edit", "refs/remotes/origin/main")
        self.pushed(flow)

    def pushed(self, flow=WIDGET):
        """The pusher clone's HEAD is pushed to <flow>'s branch, its PR's head
        ref on origin with it, as GitHub keeps one."""
        run_git(self.pusher, "push", "-q", "--force", "origin", "HEAD:refs/heads/" + flow.branch,
                "HEAD:refs/pull/%d/head" % flow.pr)


@pytest.fixture
def t(template, tmp_path, seed, proc, claude_bin, monkeypatch):
    # The tick enters the main checkout: the case's directory is restored
    # after it.
    monkeypatch.chdir(tmp_path)
    return Recovery(template, tmp_path / "repos", seed, proc, claude_bin, monkeypatch)


# --- a clean sync -----------------------------------------------------------------


def test_a_failing_pr_not_synced_yet_is_synced_with_no_session(t, capsys):
    t.failing(WIDGET)
    t.ran(t.main_tip, "pass")
    before = t.pr_tip()

    assert t.tick() == 0
    assert t.holds(t.main_tip) and t.holds(before)
    assert base_sha_of(t.root, WIDGET.branch) == t.main_tip
    assert_untouched(t)
    assert (t.seed.pr_comments_of(12), t.children.calls) == ([], [])
    assert capsys.readouterr() == ("PR #12: synced with main, its head now %s\n" % t.pr_tip(), "")


def test_a_pr_synced_with_a_failing_base_commit_is_synced_again_once_the_base_is_green(t):
    t.failing(WIDGET)
    assert t.tick() == 0
    synced = t.pr_tip()
    assert t.holds(t.main_tip)

    # The base commit it took in turns out broken.
    t.ran(t.main_tip, "fail")
    t.fails()
    assert t.tick() == 0
    assert t.pr_tip() == synced

    fixed = t.advance("fixed.txt", "fixed\n")
    t.ran(fixed, "pass", 20)
    assert t.tick() == 0
    assert t.holds(fixed) and t.holds(synced)
    assert_untouched(t)
    assert t.children.calls == []


def test_the_fix_of_the_base_s_breakage_is_synced_while_the_base_fails_and_no_other_pr(t):
    t.failing(GADGET, WIDGET)
    t.ran(t.main_tip, "fail")
    repairs(t, WIDGET.issue, commit=t.main_tip)
    held = t.pr_tip(GADGET)

    assert t.tick() == 0
    assert t.holds(t.main_tip)
    assert t.pr_tip(GADGET) == held
    assert (t.seed.pr_comments_of(WIDGET.pr), t.children.calls) == ([], [])


def test_a_pr_with_the_tip_tested_with_a_failing_commit_is_synced_once_the_base_has_a_newer_one(
        t, capsys):
    t.failing(WIDGET)
    newer = t.advance("newer.txt", "newer\n")
    assert t.tick() == 0
    synced = t.pr_tip()
    assert t.holds(newer)
    t.fails(minute=10)
    t.ran(t.main_tip, "fail", 0)
    t.ran(newer, "pass", 20)
    capsys.readouterr()

    assert t.tick() == 0
    assert t.pr_tip() == synced
    assert_untouched(t)
    assert capsys.readouterr() == ("", (
        "orch: PR #12: its checks fail, as those of the base commit %s do, and it waits for a"
        " commit of main newer than %s, which it has\n" % (t.main_tip, newer)))

    newest = t.advance("newest.txt", "newest\n")
    t.ran(newest, "pass", 30)
    assert t.tick() == 0
    assert t.holds(newest)


def test_on_a_base_with_no_ci_a_failing_pr_gets_one_sync_and_then_the_ci_stop(t):
    t.failing(WIDGET)
    assert t.tick() == 0
    synced = t.pr_tip()
    assert t.holds(t.main_tip)
    assert_untouched(t)

    t.advance("newer.txt", "newer\n")
    t.fails()
    assert t.tick() == 0
    assert t.pr_tip() == synced
    [stop] = t.seed.comments_of(7)
    assert "It contains the base commit %s; the base branch runs no CI." % t.main_tip in stop
    assert (t.labels(7), t.seed.claim_held(7)) == (["needs-human", "orch:done"], False)


# --- a sync that does not push ----------------------------------------------------


def test_a_conflict_leaves_its_merge_in_progress_and_files_a_sync_request(t, capsys):
    t.full()
    t.failing(WIDGET)
    before, theirs = t.pr_tip(), conflicting(t)

    assert t.tick() == 0
    assert (commit_of(t.root / WIDGET.side, "MERGE_HEAD"), t.pr_tip()) == (theirs, before)
    assert (t.labels(7), t.seed.comments_of(7), t.seed.claim_held(7)) == (
        ["orch:done", "orch:sync"], [], False)
    assert capsys.readouterr() == (
        "PR #12: syncing it with main hit a conflict - filed a sync request on issue #7\n", "")


def conflicting_once_freed(t, then=lambda: None):
    """The recovery sync of issue #7's failing PR hits a conflict, under a claim taken
    once another watcher's, which the tick's claims read listed, is freed, <then> called
    right after."""
    t.failing(WIDGET)
    t.seed.title(7, "Widget seven")
    conflicting(t)
    t.claim(7, host="other-host", phase="sync")

    def freed():
        t.gh.claim_delete(7)
        then()
    before_first_call(t.monkeypatch, TickCountingGh, "issues_labelled_rows", freed)


def test_an_issue_whose_listed_claim_was_freed_waits_for_the_next_tick_once_its_step_is_over(t):
    conflicting_once_freed(t)

    assert t.tick() == 0
    assert (t.labels(7), t.seed.claim_held(7)) == (["orch:done", "orch:sync"], False)
    assert (t.children.calls, items(t, "running")) == ([], [])
    assert items(t, "up_next") == [{"issue": 7, "title": "Widget seven", "phase": "sync",
                                    "reason": "no-place", "blockers": []}]

    assert t.tick() == 0
    assert t.children.runs() == ["7"]


def test_an_issue_whose_listed_claim_was_freed_is_running_once_by_the_claim_its_step_left_held(t):
    conflicting_once_freed(
        t, then=lambda: t.seed.fail_times("adapter_claim_delete", 1, "HTTP 500 push"))
    t.ticking()

    assert t.tick() == 0
    assert t.labels(7) == ["orch:done", "orch:sync"]
    assert_running_as_on_origin(t, 7)
    assert (t.children.calls, items(t, "up_next")) == ([], [])


@pytest.mark.parametrize("mergeable", ["MERGEABLE", "CONFLICTING"])
def test_a_sync_request_that_cannot_be_filed_is_filed_by_the_next_tick(t, capsys, mergeable):
    t.full()
    t.failing(WIDGET)
    theirs = conflicting(t)
    t.seed.fail_times("adapter_issue_relabel", 1, "HTTP 500")

    assert t.tick() == 0
    assert_untouched(t)
    assert capsys.readouterr() == ("", (
        "orch: PR #12: syncing it with main hit a conflict, but orch:sync could not be added to"
        " issue #7: HTTP 500 - the next tick tries again\n"))

    # GitHub may not have computed the conflict yet.
    t.seed.pr_mergeable(12, mergeable)
    assert t.tick() == 0
    assert commit_of(t.root / WIDGET.side, "MERGE_HEAD") == theirs
    assert t.labels(7) == ["orch:done", "orch:sync"]


def test_an_hour_of_syncs_not_reaching_origin_makes_the_sync_stop(t):
    t.failing(WIDGET)
    for seconds in (0, 60, HOUR - 1):
        tick_unreached(t, seconds)
        assert_untouched(t)

    tick_unreached(t, HOUR)
    assert_sync_stopped(t, NOT_REACHED)

    # Tried again, it has a fresh hour.
    t.seed.labels(7, "orch:done")
    tick_unreached(t, HOUR + 60)
    assert t.labels(7) == ["orch:done"]


def test_a_failed_sync_over_an_hour_after_the_last_one_starts_a_new_hour(t):
    t.failing(WIDGET)
    tick_unreached(t)
    for seconds in (HOUR + 1, 2 * HOUR):
        tick_unreached(t, seconds)
        assert_untouched(t)

    tick_unreached(t, 2 * HOUR + 1)
    assert_sync_stopped(t, NOT_REACHED)


def test_a_push_that_does_not_reach_origin_is_warned_of_and_made_by_the_next_tick(t, capsys):
    t.failing(WIDGET)
    before = t.pr_tip()

    tick_unreached(t)
    assert t.pr_tip() == before
    assert_untouched(t)
    assert capsys.readouterr() == ("", (
        "orch: PR #12: not synced with main: %s - the next tick tries again\n" % UNANSWERED))

    assert t.tick() == 0
    assert t.holds(t.main_tip)


def test_a_sync_that_finds_nothing_to_push_is_warned_of(t, capsys):
    t.failing(WIDGET)
    behind = t.pr_tip()
    assert t.tick() == 0
    synced = t.pr_tip()
    capsys.readouterr()

    assert t.tick(gh_class=late(behind)) == 0
    assert t.pr_tip() == synced
    assert_untouched(t)
    assert capsys.readouterr().err == (
        "orch: PR #12: not synced with main: its side checkout had nothing to push, though GitHub"
        " says the PR lacks `main`'s tip - the next tick tries again\n")


def test_an_hour_of_syncs_that_find_nothing_to_push_makes_the_sync_stop(t):
    t.failing(WIDGET)
    behind = t.pr_tip()
    assert t.tick() == 0

    for seconds in (0, HOUR - 1):
        t.after(seconds)
        assert t.tick(gh_class=late(behind)) == 0
        assert_untouched(t)
    t.after(HOUR)
    assert t.tick(gh_class=late(behind)) == 0
    assert_sync_stopped(t, "for an hour it could not be synced with `main`; the last reason: its side"
                           " checkout had nothing to push, though GitHub says the PR lacks `main`'s"
                           " tip")


def rewritten_on_origin(t):
    """FLOW rewritten on origin, its PR's head ref with it: its new tip."""
    new = rewritten(t)
    t.pushed()
    return new


def assert_sync_stopped(t, why, stops=1):
    """Issue #7 waits on the human after <stops> stops, the newest a `sync` stop
    for <why>, with no orch:sync and its claim released."""
    comments = t.seed.comments_of(7)
    assert (len(comments), comments[-1]) == (stops, marker_of("failure", "sync") + (
        "\nAutopilot failed in the sync: the recovery sync of the failing PR #12 was not made:"
        " %s\n\nThe issue is labelled needs-human; nothing is retried automatically except a"
        " usage-limit stop labelled `orch:limited`. Remove the label to have the watcher start the"
        " sync again.\n" % why))
    assert (t.labels(7), t.seed.claim_held(7)) == (["needs-human", "orch:done"], False)


REFUSED = "it could not be synced with `main`: `error: no space`"


def test_a_refused_sync_is_stopped_and_made_at_the_same_head_once_the_label_is_gone(t, capsys):
    t.failing(WIDGET)
    before = t.pr_tip()

    refused_for_a_tick(t)
    assert_sync_stopped(t, REFUSED)
    assert (t.pr_tip(), t.children.calls) == (before, [])
    assert capsys.readouterr() == ("", "")

    assert t.tick() == 0
    assert t.pr_tip() == before

    t.seed.labels(7, "orch:done")
    assert t.tick() == 0
    assert t.holds(t.main_tip) and t.holds(before)


def test_a_branch_rewritten_on_origin_is_never_pushed_over_only_stopped(t):
    before = t.pr_tip()
    new = rewritten_on_origin(t)
    t.failing(WIDGET)

    assert t.tick() == 0
    assert t.pr_tip() == new
    [stop] = t.seed.comments_of(7)
    assert ("it could not be synced with `main`: `origin/%s was rewritten: it is at %s and no longer"
            " holds %s" % (WIDGET.branch, new, before)) in stop
    assert t.labels(7) == ["needs-human", "orch:done"]


def test_a_refusal_met_as_the_human_takes_the_issue_makes_no_stop(t):
    t.failing(WIDGET)

    def taken_then_refused(key):
        t.seed.labels(7, "orch:done", "needs-human")
        return refused(key)

    assert t.tick(config_set_through=taken_then_refused) == 0
    assert (t.seed.comments_of(7), t.seed.claim_held(7)) == ([], False)


@pytest.mark.parametrize("seconds, git_through, why", [
    (0, {"config_set_through": refused}, REFUSED),
    (HOUR, {"push_through": unanswered_push(lands=False)}, NOT_REACHED),
], ids=["a refusal", "an hour not reaching origin"])
def test_a_stop_whose_comment_fails_is_finished_by_the_next_tick_as_the_same_sync_stop(
        t, seconds, git_through, why):
    t.failing(WIDGET)
    if seconds:
        tick_unreached(t)
    t.after(seconds)
    t.seed.fail_times("adapter_issue_comment", 1, "HTTP 502")

    assert t.tick(**git_through) == 0
    assert (t.labels(7), t.seed.comments_of(7), t.seed.claim_held(7)) == (
        ["needs-human", "orch:done"], [], True)

    t.over(7)
    assert t.tick() == 0
    assert_sync_stopped(t, why)


# --- the hour of syncs that do not get through --------------------------------------


def test_the_merge_queue_s_upkeep_ends_no_hour_and_each_pr_is_stopped_by_its_own(t):
    t.failing(WIDGET, GADGET)
    t.seed.pr_labelled(GADGET.pr, LABEL, "ann", NOON)
    t.seed.pr_comment(GADGET.pr, "ann", NOON, record_text(t.pr_tip(GADGET)))

    for seconds in (0, HOUR - 1):
        tick_unreached(t, seconds)
        assert_untouched(t)
        assert_untouched(t, GADGET.issue)
    tick_unreached(t, HOUR)
    assert_sync_stopped(t, NOT_REACHED)
    [merge_stop] = t.seed.comments_of(GADGET.issue)
    assert merge_stop.startswith(marker_of("failure", "merge"))


def claimed_by_another_watcher(t, tick=tick_unreached):
    """Another watcher holds the claim on issue #7 for a <tick>."""
    t.claim(7, host="other-host", phase="ci")
    tick(t)
    t.gh.claim_delete(7)


def an_earlier_session_running(t, tick=tick_unreached):
    """An earlier session of issue #7 still runs for a <tick>."""
    t.wrapping(7)
    tick(t)
    (t.proc / t.text("run/7.pid").split()[0] / "stat").unlink()


def pr_running_for_a_tick(t):
    t.seed.checks(12, "all", "pending")
    assert t.tick() == 0
    t.fails()


def waiting_on_the_human_for_a_tick(t):
    t.seed.labels(7, "orch:done", "needs-human")
    assert t.tick() == 0
    t.seed.labels(7, "orch:done")


def approved_before_the_claim(t):
    before_first_call(t.monkeypatch, OriginGh, "claim_create",
                      lambda: t.seed.pr_labels(12, LABEL))
    assert t.tick() == 0
    t.seed.pr_labels(12)


def approved_before_the_stop(t):
    def approved_then_unreached(land):
        t.seed.pr_labels(12, LABEL)
        return unanswered_push(lands=False)(land)

    t.after(HOUR)
    assert t.tick(push_through=approved_then_unreached) == 0
    t.seed.pr_labels(12)


def auto_sync_off_for_a_tick(t):
    t.set("auto-sync", "false")
    assert t.tick() == 0
    t.set("auto-sync", "true")


def a_refusal(t):
    refused_for_a_tick(t)
    assert t.labels(7) == ["needs-human", "orch:done"]
    t.seed.labels(7, "orch:done")


def a_refusal_whose_stop_is_left_unfinished(t):
    stop_left_unfinished(t, refused_for_a_tick)


def a_refusal_whose_stop_fails_its_read(t):
    def unread_then_refused(key):
        t.seed.fail_times("adapter_pr_for_approval", 1, "HTTP 502")
        return refused(key)

    assert t.tick(config_set_through=unread_then_refused) == 0


def into_an_up_to_date_branch_for_a_tick(t):
    """The PR is into a branch it is up to date with for a tick, so that at the
    same head it is due for the `ci` stop, or waits while that branch's CI runs."""
    run_git(t.pusher, "push", "-q", "origin", t.first + ":refs/heads/release")
    t.seed.pr(12, "open", WIDGET.branch, "release")
    assert t.tick() == 0
    t.seed.pr(12, "open", WIDGET.branch, WIDGET.base)


def a_ci_stop_claimed_by_another_watcher(t):
    claimed_by_another_watcher(t, into_an_up_to_date_branch_for_a_tick)


def a_ci_stop_with_an_earlier_session_running(t):
    an_earlier_session_running(t, into_an_up_to_date_branch_for_a_tick)


def a_ci_stop_that_fails_its_read(t):
    before_first_call(t.monkeypatch, OriginGh, "claim_create",
                      lambda: t.seed.fail_times("adapter_pr_for_approval", 1, "HTTP 502"))
    into_an_up_to_date_branch_for_a_tick(t)


def a_ci_stop_left_unfinished(t):
    stop_left_unfinished(t, into_an_up_to_date_branch_for_a_tick)


def waiting_on_its_base_s_running_ci_for_a_tick(t):
    t.ran(t.first, "pending")
    into_an_up_to_date_branch_for_a_tick(t)
    t.ran(t.first, "pass")


def reported_as_conflicting_for_a_tick(t):
    t.full()
    t.seed.pr_mergeable(12, "CONFLICTING")
    assert t.tick() == 0
    assert t.labels(7) == ["orch:done", "orch:sync"]
    t.seed.pr_mergeable(12, "MERGEABLE")
    t.seed.labels(7, "orch:done")


def a_conflict(t):
    """Main clashes with the PR for a tick; the merge is dropped, and main takes
    its change back."""
    t.full()
    conflicting(t)
    assert t.tick() == 0
    assert t.labels(7) == ["orch:done", "orch:sync"]
    run_git(t.root / WIDGET.side, "merge", "--abort")
    run_git(t.pusher, "rm", "-q", "work.txt")
    run_git(t.pusher, "commit", "-q", "-m", "taken back")
    run_git(t.pusher, "push", "-q", "origin", "HEAD:refs/heads/main")
    t.seed.labels(7, "orch:done")


@pytest.mark.parametrize("between", [
    base_failing_for_a_tick, pr_running_for_a_tick, waiting_on_the_human_for_a_tick,
    approved_before_the_claim, approved_before_the_stop, auto_sync_off_for_a_tick, a_refusal,
    a_refusal_whose_stop_is_left_unfinished, a_refusal_whose_stop_fails_its_read,
    a_ci_stop_claimed_by_another_watcher, a_ci_stop_with_an_earlier_session_running,
    a_ci_stop_that_fails_its_read, a_ci_stop_left_unfinished,
    waiting_on_its_base_s_running_ci_for_a_tick, reported_as_conflicting_for_a_tick, a_conflict])
def test_the_hour_starts_anew_at_the_same_head_after_a_tick_that_ended_it(t, between):
    t.failing(WIDGET)
    head = t.pr_tip()
    tick_unreached(t)
    t.after(HOUR - 1)
    between(t)
    stops = len(t.seed.comments_of(7))

    tick_unreached(t, HOUR)
    assert (t.pr_tip(), t.labels(7), len(t.seed.comments_of(7))) == (head, ["orch:done"], stops)
    tick_unreached(t, 2 * HOUR)
    assert_sync_stopped(t, NOT_REACHED, stops + 1)


def test_a_sync_that_pushes_ends_the_hour(t):
    t.failing(WIDGET)
    head = t.pr_tip()
    tick_unreached(t)
    assert t.kept("recovery-wait") == ["12-" + head]

    assert t.tick() == 0
    assert t.holds(t.main_tip)
    assert t.kept("recovery-wait") == []


@pytest.mark.parametrize("between", [
    lambda t: t.seed.fail_times("adapter_issues_labelled_rows", 1, "HTTP 502"),
    lambda t: t.seed.fail_times("adapter_prs_open_mergeability", 1, "HTTP 502"),
    lambda t: t.seed.fail_times("adapter_commits_with_checks", 1, "HTTP 502"),
    lambda t: t.seed.fail_times("adapter_pr_for_approval", 1, "HTTP 502"),
    lambda t: t.seed.fail_times("adapter_claim_create", 1, "HTTP 500 push"),
], ids=["the done issues", "the open prs", "the base's ci", "the pr under the claim",
        "the claim"])
def test_a_tick_that_cannot_tell_whether_the_pr_is_due_leaves_its_hour_running(t, between):
    t.failing(WIDGET)
    tick_unreached(t)
    between(t)
    tick_unreached(t, 60)

    tick_unreached(t, HOUR)
    assert_sync_stopped(t, NOT_REACHED)


def passed_over_for_an_older_pr_on_its_base(t):
    t.failing(GEAR, WIDGET)
    assert t.tick() == 0
    assert t.holds(t.main_tip, t.pr_tip(GEAR))
    t.seed.checks(GEAR.pr, "all", "green")


def github_paused_before_its_turn(t):
    t.failing(GEAR, WIDGET)
    t.seed.fail_times("adapter_pr_checks", 1, API_LIMIT + "\n")
    tick_unreached(t)
    t.seed.checks(GEAR.pr, "all", "green")


def a_failed_read_before_the_stop_at_the_limit(t):
    def unread_then_unreached(land):
        t.seed.fail_times("adapter_pr_for_approval", 1, "HTTP 502")
        return unanswered_push(lands=False)(land)

    t.after(HOUR)
    assert t.tick(push_through=unread_then_unreached) == 0


def the_stop_at_the_limit_left_unfinished(t):
    stop_left_unfinished(t, lambda t: tick_unreached(t, HOUR))


# The last two fail a sync at the limit themselves: the next one, over an hour after the
# first, makes the stop only where that failure was recorded.
@pytest.mark.parametrize("between, seconds", [
    (passed_over_for_an_older_pr_on_its_base, HOUR), (claimed_by_another_watcher, HOUR),
    (an_earlier_session_running, HOUR), (github_paused_before_its_turn, HOUR),
    (a_failed_read_before_the_stop_at_the_limit, HOUR + 60),
    (the_stop_at_the_limit_left_unfinished, HOUR + 60)])
def test_the_hour_runs_on_over_a_tick_that_leaves_the_pr_due_for_a_sync(t, between, seconds):
    t.failing(WIDGET)
    tick_unreached(t)
    between(t)
    assert_untouched(t)

    tick_unreached(t, seconds)
    assert_sync_stopped(t, NOT_REACHED)


def test_a_start_of_the_hour_that_cannot_be_written_is_warned_of_and_makes_no_stop(t, capsys):
    t.failing(WIDGET)
    # A directory in its place, which no file can be renamed over.
    blocked = Path(t.path("recovery-wait", "12-" + t.pr_tip()))
    blocked.mkdir(parents=True)

    for seconds in (0, HOUR, 9 * HOUR):
        tick_unreached(t, seconds)
        assert_untouched(t)
        assert ("orch: could not write the wait file %s: PR #12 waits with no limit until it can"
                " be\n" % blocked) in capsys.readouterr().err


def test_a_failed_sync_that_cannot_be_recorded_is_warned_of_and_judged_by_the_run_on_file(
        t, capsys, monkeypatch):
    t.failing(WIDGET)
    tick_unreached(t)
    kept = t.path("recovery-wait", "12-" + t.pr_tip())
    refuse_replace_onto(monkeypatch, kept)
    unwritten = ("orch: could not write the wait file %s: PR #12 waits with no limit until it can"
                 " be\n" % kept)
    capsys.readouterr()

    tick_unreached(t, HOUR - 1)
    assert_untouched(t)
    assert unwritten in capsys.readouterr().err

    tick_unreached(t, HOUR)
    assert_sync_stopped(t, NOT_REACHED)
    assert unwritten in capsys.readouterr().err


def test_a_start_that_cannot_be_removed_is_warned_of_and_removed_by_a_later_tick(t, capsys):
    t.failing(WIDGET)
    # A directory in its place, which no removal of a file takes away.
    blocked = Path(t.path("recovery-wait", "12-" + t.pr_tip()))
    blocked.mkdir(parents=True)

    assert t.tick() == 0
    assert t.holds(t.main_tip)
    for _ in range(2):
        [line] = capsys.readouterr().err.splitlines()
        assert line.startswith("orch: could not remove the wait file %s: " % blocked)
        assert line.endswith(" - the next tick tries again")
        t.seed.checks(12, "all", "pending")
        assert t.tick() == 0

    capsys.readouterr()
    blocked.rmdir()
    blocked.write_text("%d\n" % NOW)
    assert t.tick() == 0
    assert (t.kept("recovery-wait"), capsys.readouterr().err) == ([], "")


# --- one a base branch a tick -------------------------------------------------------


def test_two_prs_on_one_base_are_synced_on_two_ticks_and_one_on_another_base_beside_them(t):
    t.failing(GADGET, WIDGET, GIZMO)
    gadget = t.pr_tip(GADGET)

    assert t.tick() == 0
    assert t.holds(t.main_tip, t.pr_tip(WIDGET)) and t.holds(t.main_tip, t.pr_tip(GIZMO))
    assert t.pr_tip(GADGET) == gadget
    assert_untouched(t, GADGET.issue)

    t.seed.checks(12, "all", "pending")
    assert t.tick() == 0
    assert t.holds(t.main_tip, t.pr_tip(GADGET))


@pytest.mark.parametrize("arrange, git_through", [
    (conflicting, {}),
    (rewritten_on_origin, {}),
    (lambda t: None, {"push_through": unanswered_push(lands=False)}),
], ids=["conflicts", "is refused", "does not reach origin"])
def test_after_a_sync_that_does_not_push_the_next_pr_on_that_base_waits(t, arrange, git_through):
    t.full()
    arrange(t)
    t.failing(WIDGET, GADGET)
    before = t.pr_tip(GADGET)
    claims = []

    class Watched(OriginGh):
        def claim_create(self, n, *claim):
            claims.append(int(n))
            return super().claim_create(n, *claim)

    assert t.tick(gh_class=Watched, **git_through) == 0
    assert (claims, t.pr_tip(GADGET)) == ([7], before)
    assert commit_of(t.root / GADGET.side, "MERGE_HEAD") == ""
    assert_untouched(t, GADGET.issue)


def waits_for_a_newer_base_commit(t):
    t.merged_by_hand()
    t.ran(t.first, "fail", 0)
    t.ran(t.main_tip, "pass", 20)


def gets_a_ci_stop(t):
    t.merged_by_hand()
    t.ran(t.main_tip, "pass", 0)


@pytest.mark.parametrize("arrange, gh_change", [
    (waits_for_a_newer_base_commit, None),
    (gets_a_ci_stop, None),
    (lambda t: t.claim(7, host="other-host", phase="ci"), None),
    (lambda t: t.wrapping(7), None),
    (lambda t: t.seed.fail_times("adapter_claim_create", 1, "HTTP 500 push"), None),
    (lambda t: None, lambda t: t.seed.pr_labels(12, LABEL)),
], ids=["waits", "gets a ci stop", "is claimed by another watcher", "has a session not exited",
        "has a claim that cannot be created", "is approved before its claim"])
def test_a_pr_passed_over_before_its_sync_begins_lets_the_next_one_be_synced(
        t, monkeypatch, arrange, gh_change):
    arrange(t)
    t.failing(WIDGET, GADGET)
    before = t.pr_tip()
    if gh_change:
        before_first_call(monkeypatch, OriginGh, "claim_create", lambda: gh_change(t))

    assert t.tick() == 0
    assert t.pr_tip() == before
    assert t.holds(t.main_tip, t.pr_tip(GADGET))


# --- a pr left alone ----------------------------------------------------------------


@pytest.mark.parametrize("change", [
    lambda t: t.advance("theirs.txt", "theirs\n", WIDGET.branch),
    lambda t: t.seed.pr(12, "open", WIDGET.branch, "uat"),
    lambda t: t.seed.pr_labels(12, LABEL),
    lambda t: t.seed.labels(7, "orch:done", "needs-human"),
    lambda t: t.seed.labels(7, "orch:done", "orch:sync"),
], ids=["pushed to", "retargeted", "approved", "set to wait on the human", "asked for a sync"])
def test_a_pr_that_changed_before_the_claim_was_taken_is_not_synced(
        t, capsys, monkeypatch, change):
    t.full()
    t.failing(WIDGET)
    side = commit_of(t.root / WIDGET.side)

    before_first_call(monkeypatch, OriginGh, "claim_create", lambda: change(t))
    assert t.tick() == 0
    assert not t.holds(t.main_tip)
    assert commit_of(t.root / WIDGET.side) == side
    assert (t.seed.comments_of(7), t.seed.claim_held(7)) == ([], False)
    assert capsys.readouterr() == ("", "")


def test_a_failed_second_read_warns_and_leaves_the_pr_to_the_next_tick(t, capsys, monkeypatch):
    t.failing(WIDGET)

    before_first_call(monkeypatch, OriginGh, "claim_create",
                      lambda: t.seed.fail_times("adapter_pr_for_approval", 1, "HTTP 502"))
    assert t.tick() == 0
    assert not t.holds(t.main_tip)
    assert_untouched(t)
    assert capsys.readouterr().err == (
        "orch: PR #12: could not sync it with its base: HTTP 502 - the next tick tries again\n")

    assert t.tick() == 0
    assert t.holds(t.main_tip)


def test_a_side_checkout_whose_last_session_has_not_exited_is_waited_for(t, capsys):
    t.failing(WIDGET)
    t.wrapping(7)

    assert t.tick() == 0
    assert not t.holds(t.main_tip)
    assert_untouched(t)
    assert capsys.readouterr() == ("", "")

    (t.proc / t.text("run/7.pid").split()[0] / "stat").unlink()
    assert t.tick() == 0
    assert t.holds(t.main_tip)


def test_an_approved_pr_is_left_to_the_merge_queue(t):
    t.failing(WIDGET, GADGET)
    for flow in (WIDGET, GADGET):
        t.seed.pr_labelled(flow.pr, LABEL, "ann", NOON)
        t.seed.pr_comment(flow.pr, "ann", NOON, record_text(t.pr_tip(flow)))
    before = t.pr_tip(GADGET)

    # The queue syncs the older issue's PR alone.
    assert t.tick() == 0
    assert t.holds(t.main_tip)
    assert t.pr_tip(GADGET) == before
