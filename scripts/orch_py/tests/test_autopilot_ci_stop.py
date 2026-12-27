"""`orch.sh autopilot tick`'s `ci` stop: a failing PR of a flow at orch:done
whose base branch is not failing - the PR stopped for the human, the ones
waited for or left alone, the stop made once per head commit, and the claim it
is made under - run in-process through autopilot.run on the fixture of
test_autopilot_base_ci.py, against the gh fake on a tmp_path store and the git
fake. Each case asserts the labels, comments and claims left, and the tick's
messages."""
from __future__ import annotations

import json

import pytest

from conftest import API_LIMIT, before_first_call, marker_of
from orch.git import GitFailure
from test_autopilot_base_ci import (NEWEST, CountingGh,  # noqa: F401 - t is a fixture
                                    approved_and_failing, t)
from test_autopilot_merge import LABEL
from test_autopilot_merge_queue import OLDER, OLDEST, TIP
from test_autopilot_tick import TickCountingGh, assert_untouched, head_of
from test_review_base_ci import check


def stop_text(head, base_words, *failed, pr=12):
    """The whole `ci` stop comment on PR #<pr> at <head>, <base_words> what it
    says of the base commit, <failed> the failed checks."""
    return ("<!-- orch:failure ci %s -->\n"
            "Autopilot failed in the CI check: PR #%d fails its checks at %s, though its base"
            " branch `main` does not fail its own: the failure is the PR's own, or comes from"
            " combining the PR with its base. %s\n\nThe checks that failed:\n\n```text\n%s```\n\n"
            "The issue is labelled needs-human. The watcher does not look at the commit %s again."
            " The way on is a new commit on the PR, or, when the checks look flaky, a rerun of them"
            " on GitHub; then remove the label.\n"
            % (head, pr, head, base_words, "".join("- %s\n" % name for name in failed), head))


def passed(commit):
    return "It was tested with the base commit %s, which passed its own CI." % commit


def assert_stopped(t, base_words=passed(TIP), *failed):
    """Issue #7 carries one `ci` stop on PR #12, its claim released."""
    assert t.seed.comments_of(7) == [
        stop_text(head_of(12), base_words, *(failed or ("build",)))]
    assert (t.labels(7), t.seed.claim_held(7)) == (["needs-human", "orch:done"], False)


def failing(t, issue=7, pr=12, minute=10, rerun=None):
    """PR #<pr> of issue #<issue> failing its check build, triggered at
    <minute> and last run at <rerun>, else then, and up to date with main's
    green tip."""
    t.pr(issue, pr)
    t.seed.commit_checks(head_of(pr), check("fail", "build", minute, rerun))
    t.seed.commit_checks(TIP, check("pass", "build", 0))
    t.holds(pr, TIP)


# --- the stop -----------------------------------------------------------------------


def test_a_failing_pr_up_to_date_with_a_green_base_is_stopped_naming_checks_and_base(t, capsys):
    failing(t)

    assert t.tick() == 0
    assert_stopped(t)
    assert t.seed.pr_comments_of(12) == []
    assert capsys.readouterr() == ("", "")


def test_a_pr_whose_only_failed_check_has_no_name_is_stopped_listing_it_in_words(t, capsys):
    t.pr(7, 12, checks="namelessfail")
    t.seed.commit_checks(head_of(12), check("fail", "", 10), check("pass", "lint", 10))
    t.seed.commit_checks(TIP, check("pass", "build", 0))
    t.holds(12, TIP)

    assert t.tick() == 0
    assert_stopped(t, passed(TIP), "a check with no name")
    assert capsys.readouterr() == ("", "")


def test_a_base_sync_s_merge_failing_behind_a_newer_tip_is_stopped_naming_the_tested_commit(t):
    t.base(NEWEST, TIP, OLDER)
    failing(t)
    t.seed.commit_checks(NEWEST, check("pass", "build", 20))
    t.holds(12, OLDER, merged=OLDER, tip=NEWEST)

    assert t.tick() == 0
    assert_stopped(t)


def test_a_base_with_no_ci_is_named_by_the_commit_the_pr_contains(t):
    t.base(TIP, OLDER)
    failing(t)
    t.seed.commit_checks(TIP)
    t.holds(12, OLDER, merged=OLDER)

    assert t.tick() == 0
    assert_stopped(t, "It contains the base commit %s; the base branch runs no CI." % OLDER)


def test_a_contained_commit_older_than_the_last_20_has_a_ci_that_is_not_known(t):
    failing(t, minute=10)
    t.seed.commit_checks(TIP, check("pass", "build", 20))
    t.holds(12, OLDEST, merged=OLDEST)

    assert t.tick() == 0
    assert_stopped(t, "It contains the base commit %s, whose CI is not known: neither it nor an"
                      " older one among the base branch's newest commits has checks." % OLDEST)


# --- a pr waited for or left alone ----------------------------------------------------


def assert_sync_due(t):
    """The tick took PR #12 for due for a recovery sync: issue #7 has the `sync`
    stop of one refused because, as here, this host has no side checkout to make
    it in. test_autopilot_recovery_sync.py makes them."""
    [stop] = t.seed.comments_of(7)
    assert stop.startswith(marker_of("failure", "sync"))
    assert "no side checkout on this host holds issue #7" in stop


def test_a_merge_of_a_branch_that_is_not_the_base_is_due_for_a_sync_not_a_ci_stop(t):
    failing(t)
    t.holds(12, OLDER, merged=OLDEST)
    t.git.seed("ancestry", OLDEST, TIP, answer=False)

    assert t.tick() == 0
    assert_sync_due(t)


def test_a_pr_whose_base_commit_still_runs_is_waited_for_also_after_a_newer_green_one(t, capsys):
    failing(t)
    t.seed.commit_checks(TIP, check("pass", "build", 0), check("pending", "suite", 0))
    line = ("orch: PR #12: its checks fail, and it waits while the CI of main still runs at %s:"
            " suite\n" % TIP)

    assert t.tick() == 0
    assert_untouched(t)
    assert capsys.readouterr().err == line

    t.base(NEWEST, TIP)
    t.seed.commit_checks(NEWEST, check("pass", "build", 20))
    t.holds(12, TIP, merged=TIP, tip=NEWEST)
    assert t.tick() == 0
    assert_untouched(t)
    assert capsys.readouterr().err == line

    t.seed.commit_checks(TIP, check("pass", "build", 0), check("pass", "suite", 0))
    assert t.tick() == 0
    assert_stopped(t)


@pytest.mark.parametrize("rerun", [None, 40], ids=["run once", "rerun since"])
def test_a_pr_tested_with_a_base_commit_that_failed_is_due_for_a_sync_not_a_ci_stop(t, rerun):
    t.base(NEWEST, TIP, OLDER)
    failing(t, minute=10, rerun=rerun)
    t.seed.commit_checks(OLDER, check("pass", "build", 0))
    t.seed.commit_checks(TIP, check("fail", "suite", 5, rerun))
    t.seed.commit_checks(NEWEST, check("pass", "suite", 20))
    t.holds(12, OLDER, merged=OLDER, tip=NEWEST)

    assert t.tick() == 0
    assert_sync_due(t)


def test_a_pr_with_the_base_s_tip_tested_with_a_failing_commit_waits_for_a_newer_one(t, capsys):
    t.base(TIP, OLDER)
    failing(t, minute=10)
    t.seed.commit_checks(TIP, check("pass", "suite", 20))
    t.seed.commit_checks(OLDER, check("fail", "suite", 0))

    assert t.tick() == 0
    assert_untouched(t)
    assert capsys.readouterr().err == (
        "orch: PR #12: its checks fail, as those of the base commit %s do, and it waits for a"
        " commit of main newer than %s, which it has\n" % (OLDER, TIP))


def test_a_pr_whose_earlier_session_has_not_exited_is_waited_for(t, capsys):
    failing(t)
    t.wrapping(7)

    assert t.tick() == 0
    assert_untouched(t)
    assert capsys.readouterr().err == ""


@pytest.mark.parametrize("change", [approved_and_failing, lambda t: t.set("auto-sync", "false")],
                         ids=["approved for merging", "auto-sync off"])
def test_an_approved_pr_and_any_with_auto_sync_off_get_no_ci_stop(t, change):
    failing(t)
    change(t)

    assert t.tick() == 0
    assert not any("orch:failure ci" in body for body in t.seed.comments_of(7))


@pytest.mark.parametrize("break_read, reason", [
    (lambda t: t.seed.fail("adapter_issue_comments", "HTTP 502"), "HTTP 502"),
    (lambda t: t.git.seed("newest_chain_commit_in", TIP, head_of(12), answer=None),
     "git found no commit of the base branch in PR #12"),
    (lambda t: (t.git.commits.pop(head_of(12)),
                t.git.seed("fetch_pr_head", "12", answer=GitFailure(1, "fatal: no route\n"))),
     "could not fetch the head of PR #12: fatal: no route"),
    (lambda t: (t.holds(12, OLDER, merged=OLDER),
                t.git.seed("ancestry", OLDER, TIP, answer=None)),
     "git could not compare %s with the base branch" % OLDER),
], ids=["the issue's comments", "the commit it contains", "the pr's head", "its merged commit"])
def test_a_failed_read_warns_and_stops_nothing(t, capsys, break_read, reason):
    failing(t)
    break_read(t)

    assert t.tick() == 0
    assert (t.labels(7), t.seed.claim_held(7)) == (["orch:done"], False)
    assert capsys.readouterr().err == (
        "orch: PR #12: could not judge its CI: %s - the next tick tries again\n" % reason)


# --- once per head commit -------------------------------------------------------------


def moved_on(t, sha):
    """PR #12 pushed to <sha>, still failing and up to date with its base."""
    t.seed.pr_head(12, sha)
    t.seed.commit_checks(sha, check("fail", "build", 10))
    t.git.commits[sha] = {}
    t.git.seed("newest_chain_commit_in", TIP, sha, answer=TIP)


def test_a_stopped_commit_is_not_looked_at_again_and_a_new_failing_one_is_stopped(t, capsys):
    failing(t)
    assert t.tick() == 0
    t.seed.labels(7, "orch:done")

    assert t.tick(gh_class=CountingGh) == 0
    assert (t.labels(7), len(t.seed.comments_of(7))) == (["orch:done"], 1)
    assert (t.gh.readings, t.gh.commits_read) == ([], [])
    assert capsys.readouterr() == ("", "")

    moved_on(t, OLDEST)
    assert t.tick() == 0
    assert t.seed.comments_of(7) == [stop_text(head_of(12), passed(TIP), "build"),
                                     stop_text(OLDEST, passed(TIP), "build")]
    assert t.labels(7) == ["needs-human", "orch:done"]


def test_a_ci_stop_by_someone_untrusted_does_not_count(t):
    failing(t)
    forged = marker_of("failure", "ci", head_of(12)) + "\nNothing to see."
    t.seed.comment(7, "eve", "2026-01-01T00:00:00Z", forged, "NONE")

    assert t.tick() == 0
    assert t.seed.comments_of(7) == [forged, stop_text(head_of(12), passed(TIP), "build")]


def test_a_stop_whose_comment_fails_is_finished_by_the_next_tick_for_the_head_it_was_opened_for(
        t, capsys):
    failing(t)
    t.seed.fail_times("adapter_issue_comment", 1, "HTTP 502")

    assert t.tick() == 0
    assert (t.labels(7), t.seed.comments_of(7), t.seed.claim_held(7)) == (
        ["needs-human", "orch:done"], [], True)
    assert "orch: could not stop issue #7 - its claim stays held; the next tick tries again\n" in (
        capsys.readouterr().err)
    running = json.loads(t.text("status.json"))["running"]["items"]
    assert (7, "ci") in [(item["issue"], item["phase"]) for item in running]

    t.over(7)
    moved_on(t, OLDEST)
    assert t.tick() == 0
    assert_stopped(t)


# --- the claim ------------------------------------------------------------------------


def test_the_stop_is_made_under_a_claim_at_the_phase_word_ci(t):
    failing(t)
    seen = []

    class Watched(TickCountingGh):
        def issue_comment(self, n, body):
            seen.extend(claim.phase for claim in self.claim_list() if claim.issue == "7")
            return super().issue_comment(n, body=body)

    assert t.tick(gh_class=Watched) == 0
    assert seen == ["ci"]


@pytest.mark.parametrize("change", [
    lambda t: t.seed.pr_head(12, OLDEST),
    lambda t: t.seed.pr(12, "open", "orch/7-widget", "uat"),
    lambda t: t.seed.pr(12, "merged", "orch/7-widget", "main"),
    lambda t: t.seed.pr_labels(12, LABEL),
    lambda t: t.seed.labels(7, "orch:done", "needs-human"),
    lambda t: t.seed.labels(7, "orch:done", "orch:sync"),
    lambda t: t.seed.labels(7, "orch:done", "orch:running"),
    lambda t: t.seed.labels(7, "orch:review"),
    lambda t: t.seed.issue(7, "closed", "orch:done"),
], ids=["pushed to", "retargeted", "merged", "approved", "set to wait on the human",
        "asked for a sync", "running", "no longer done", "its issue closed"])
def test_a_pr_that_changed_before_the_claim_was_taken_is_left_alone(
        t, capsys, monkeypatch, change):
    failing(t)

    before_first_call(monkeypatch, TickCountingGh, "claim_create", lambda: change(t))
    assert t.tick() == 0
    assert (t.seed.comments_of(7), t.seed.claim_held(7)) == ([], False)
    assert capsys.readouterr() == ("", "")


@pytest.mark.parametrize("operation", ["adapter_pr_for_approval", "adapter_issue_state_labels"])
def test_a_failed_second_read_warns_and_leaves_the_pr_to_the_next_tick(
        t, capsys, monkeypatch, operation):
    failing(t)

    before_first_call(monkeypatch, TickCountingGh, "claim_create",
                      lambda: t.seed.fail_times(operation, 1, "HTTP 502"))
    assert t.tick() == 0
    assert_untouched(t)
    assert capsys.readouterr().err == (
        "orch: PR #12: could not stop it over its CI: HTTP 502 - the next tick tries again\n")

    assert t.tick() == 0
    assert_stopped(t)


def test_a_claim_another_watcher_holds_ends_the_step_silently(t, capsys):
    failing(t)
    t.claim(7, host="other-host", phase="ci")

    assert t.tick() == 0
    assert (t.labels(7), t.seed.comments_of(7), t.seed.claim_held(7)) == (["orch:done"], [], True)
    assert capsys.readouterr().err == ""


def test_a_claim_left_by_a_tick_that_died_is_released_with_no_stop(t, capsys):
    t.pr(7, 12, checks="green")
    t.claim(7, phase="ci")

    assert t.tick() == 0
    assert_untouched(t)
    assert capsys.readouterr().err == ""


def test_a_claim_that_cannot_be_created_is_warned_of_and_the_next_tick_stops(t, capsys):
    failing(t)
    t.seed.fail_times("adapter_claim_create", 1, "HTTP 500 push")

    assert t.tick() == 0
    assert_untouched(t)
    assert capsys.readouterr().err == (
        "orch: could not claim issue #7 to stop PR #12 over its CI: HTTP 500 push - the next tick"
        " tries again\n")

    assert t.tick() == 0
    assert_stopped(t)


def test_a_claim_that_cannot_be_released_is_released_by_the_next_tick_with_no_stop(
        t, capsys, monkeypatch):
    failing(t)
    t.seed.fail_times("adapter_claim_delete", 1, "HTTP 500 push")

    before_first_call(monkeypatch, TickCountingGh, "claim_create",
                      lambda: t.seed.pr_head(12, OLDEST))
    assert t.tick() == 0
    assert (t.seed.comments_of(7), t.seed.claim_held(7)) == ([], True)
    assert capsys.readouterr().err == (
        "orch: could not release the ci claim on issue #7: HTTP 500 push - the next tick tries"
        " again\n")

    t.over(7)
    t.seed.checks(12, "all", "green")
    assert t.tick() == 0
    assert_untouched(t)


def test_a_failed_label_check_stops_the_tick_before_the_claim(t):
    failing(t)
    t.seed.fail("adapter_labels_detail", "HTTP 502")

    assert t.tick() == 1
    assert_untouched(t)


def test_a_github_limit_met_by_one_stop_ends_the_tick_before_the_next_pr(t):
    failing(t)
    failing(t, issue=8, pr=13)
    t.seed.fail_times("adapter_issue_comment", 1, API_LIMIT + "\n")

    assert t.tick() == 0
    assert (t.labels(8), t.seed.claim_held(8)) == (["orch:done"], False)
