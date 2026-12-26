"""`orch.sh autopilot tick` ending the issue of a base breakage: closed once its
own PR is merged, closed on a green base with no work started, and otherwise
stopped once for the human, the claim that `base` stop is made under, and how it
is listed and lifted - run in-process through autopilot.run on the tick fixture
of test_autopilot_breakage_fix.py, against the gh fake on a tmp_path store and
the git fake. Each case asserts the issues, labels, comments and claims left, and
the tick's messages."""
from __future__ import annotations

import json

import pytest

from conftest import API_LIMIT, before_first_call, iso, orch_autopilot
from orch.gh import GhFailed
from test_autopilot_base_breakage import failed
from test_autopilot_breakage_fix import Fixing
from test_autopilot_breakage_issue import FILED, LISTING, breakage_issue
from test_autopilot_merge import LABEL
from test_autopilot_merge_queue import FAILED, PASSED, RUNNING, TIP
from test_autopilot_status_file import OperationsGh
from test_autopilot_tick import NOW, TickCountingGh

NOON = "2026-01-01T12:00:00Z"
TIPS = {"main": TIP, "uat": "5" * 40}


class Ending(Fixing):
    """The tick fixture of a breakage's fix, with the base's CI and the work on
    the issue in reach of its helpers."""

    def ci(self, *checks, base="main"):
        """The branch <base> with <checks> on its one commit read, TIPS'."""
        self.base(TIPS[base], name=base)
        self.seed.commit_checks(TIPS[base], *checks)

    def worked(self, n=50, *labels, base="main"):
        """The open issue #n of a breakage of <base>, now green, its plan
        comment posted: at orch:spec, or carrying <labels>."""
        self.breakage(n, *labels, base=base)
        self.planned(n)
        self.ci(PASSED, base=base)

    def merged_fix(self, n=50, pr=12, base="main", closing=()):
        """PR #pr from the flow of issue #n, merged into <base>."""
        self.seed.pr(pr, "merged", "orch/%d-widget" % n, base)
        self.seed.pr_merged(pr, NOON, *closing)

    def ap(self, *argv):
        """`orch.sh autopilot <argv>` on this checkout: its exit code."""
        return orch_autopilot(self.seed, self.git, self.env, *argv)


@pytest.fixture
def e(tmp_path, seed, proc, claude_bin, monkeypatch):
    # The tick enters the main checkout: the case's directory is restored
    # after it.
    monkeypatch.chdir(tmp_path)
    seed.next_issue(FILED)
    ending = Ending(tmp_path, seed, proc, claude_bin)
    ending.set("handle", "ann")
    ending.full()
    return ending


def closed(e, n=50):
    """Whether issue #n is closed as completed."""
    return (e.state(n), e.seed.reason_of(n)) == ("CLOSED", "completed")


# --- its own pr merged --------------------------------------------------------------

FIX_MERGED = "Closed by the orchestrator: PR #12, the fix for this breakage, merged into `uat`."


@pytest.mark.parametrize("checks", [[PASSED], [FAILED], [RUNNING]],
                         ids=["green", "failing", "neither"])
def test_an_issue_whose_pr_merged_into_a_base_other_than_the_default_is_closed(e, checks):
    e.worked(50, "orch:done", base="uat")
    e.ci(*checks, base="uat")
    e.merged_fix(base="uat")

    assert e.tick() == 0
    assert closed(e)
    assert e.seed.comments_of(50)[1:] == [FIX_MERGED]


def test_on_the_default_branch_the_close_is_left_to_github_and_the_merged_pr_close(e):
    e.worked(50, "orch:done")
    e.merged_fix(closing=[50])
    e.seed.pr_merged(12, iso(NOW - 60), 50)

    assert e.tick() == 0
    assert (e.state(50), e.labels(50)) == ("OPEN", ["base-broken", "orch:done"])
    assert len(e.seed.comments_of(50)) == 1

    e.after(600)
    assert e.tick() == 0
    assert closed(e)
    assert "GitHub did not close this issue" in e.seed.comments_of(50)[1]


@pytest.mark.parametrize("change", [
    lambda e: e.seed.pr_cross(12),
    lambda e: e.seed.pr(12, "merged", "orch/5-widget", "uat"),
    lambda e: e.seed.pr(12, "closed", "orch/50-widget", "uat"),
    lambda e: e.seed.issue_created(50, "2026-01-02T00:00:00Z"),
], ids=["from a fork", "of another issue", "closed without a merge", "older than the issue"])
def test_a_pr_that_is_no_merged_fix_of_the_issue_closes_nothing(e, change):
    e.worked(50, "orch:done", base="uat")
    e.ci(FAILED, base="uat")
    e.merged_fix(base="uat")
    change(e)

    assert e.tick() == 0
    assert e.state(50) == "OPEN"


def test_under_off_a_failing_base_whose_issue_was_just_closed_gets_no_rerun_and_no_new_issue(e):
    e.set("base-breakage", "off")
    e.worked(50, "orch:done", base="uat")
    e.ci(failed(42), base="uat")
    e.merged_fix(base="uat")

    assert e.tick() == 0
    assert (closed(e), e.filed(), e.seed.reruns()) == (True, [], [])


def test_a_base_notice_does_not_link_an_issue_the_same_tick_closed(e):
    e.worked(50, "orch:done", base="uat")
    e.merged_fix(base="uat")
    e.set("base-breakage", "off")
    e.ci(FAILED, base="uat")
    e.seed.issue(7, "open", "orch:done")
    e.open_pr(7, 13, base="uat")

    assert e.tick() == 0
    assert closed(e)
    [notice] = e.seed.pr_comments_of(13)
    assert "is open for repairing the base branch" not in notice


# --- a green base and no work started -------------------------------------------------

GREEN_AGAIN = ("Closed by the orchestrator: the CI of `main` is green again at the commit %s, and"
               " no work on this issue has started." % TIP)


@pytest.mark.parametrize("labels", [["bug"], ["orch:spec"], ["orch:spec", "needs-human"]],
                         ids=["as filed", "at orch:spec", "its pickup stopped before the plan"])
def test_on_a_green_base_an_issue_with_no_work_started_is_closed(e, capsys, labels):
    e.breakage(50, *labels)
    e.ci(PASSED)

    assert e.tick() == 0
    assert closed(e)
    assert e.seed.comments_of(50) == [GREEN_AGAIN]
    assert capsys.readouterr() == (
        "closed issue #50: the CI of `main` is green again at the commit %s, and no work on this"
        " issue has started.\n" % TIP, "")


@pytest.mark.parametrize("checks", [[], [RUNNING], [PASSED, FAILED]],
                         ids=["no checks", "still running", "failing"])
def test_on_a_base_that_is_not_green_nothing_is_closed_or_stopped(e, checks):
    e.breakage(50, "bug")
    e.worked(51, "orch:spec")
    e.ci(*checks)

    assert e.tick() == 0
    assert (e.state(50), e.seed.comments_of(50)) == ("OPEN", [])
    assert (e.state(51), len(e.seed.comments_of(51)), e.labels(51)) == (
        "OPEN", 1, ["base-broken", "orch:spec"])


# --- a close that fails ----------------------------------------------------------------


class LateFailingGh(TickCountingGh):
    """A GitHub that posts a close's comment and then fails to close, once per
    store."""

    failures = 1

    def issue_close(self, n, reason="", comment="", duplicate_of=None):
        if LateFailingGh.failures:
            LateFailingGh.failures -= 1
            self.issue_comment(n, body=comment)
            raise GhFailed("HTTP 502")
        super().issue_close(n, reason=reason, comment=comment, duplicate_of=duplicate_of)


@pytest.mark.parametrize("base", ["main", "uat"], ids=["on a green base", "of a merged fix"])
def test_a_failed_close_warns_and_the_next_tick_closes_its_comment_then_posted_twice(
        e, capsys, monkeypatch, base):
    monkeypatch.setattr(LateFailingGh, "failures", 1)
    e.breakage(50, "bug", base=base)
    e.ci(PASSED, base=base)
    if base == "uat":
        e.merged_fix(base=base)

    assert e.tick(gh_class=LateFailingGh) == 0
    assert (e.state(50), e.gh.done_reads) == ("OPEN", 1)
    assert capsys.readouterr().err == (
        "orch: could not close issue #50: HTTP 502 - the next tick tries again\n")

    assert e.tick(gh_class=LateFailingGh) == 0
    assert closed(e)
    [first, second] = e.seed.comments_of(50)
    assert first == second == (GREEN_AGAIN if base == "main" else FIX_MERGED)


# --- a green base and work started ---------------------------------------------------

BASE_STOP = ("<!-- orch:failure base -->\n"
             "@ann The CI of the base branch `main` is green again at the commit %s, and work on"
             " this issue has started. What should become of that work?\n\n"
             "To end it, close this issue. To carry on with it, remove the label needs-human.\n"
             % TIP)


def assert_stopped(e, phase="orch:spec", n=50):
    """Issue #n, whose work had started, is open with one `base` stop, its claim
    released and its phase label <phase> kept."""
    assert e.seed.comments_of(n)[1:] == [BASE_STOP]
    assert {"needs-human", phase} <= set(e.labels(n))
    assert (e.state(n), e.seed.claim_held(n)) == ("OPEN", False)


def test_on_a_green_base_an_issue_with_work_started_is_stopped_once(e, capsys):
    e.worked()

    assert e.tick() == 0
    assert_stopped(e)
    assert capsys.readouterr() == ("", "")

    # The human carries on with the work: it is not stopped again.
    e.seed.labels(50, "base-broken", "orch:implement", "ready-for-agent")
    assert e.tick() == 0
    assert len(e.seed.comments_of(50)) == 2
    assert "needs-human" not in e.labels(50)


def test_under_off_an_open_issue_is_still_closed_or_stopped(e):
    e.set("base-breakage", "off")
    e.breakage(50, "bug")
    e.breakage(51, "bug")
    e.worked(52)

    assert e.tick() == 0
    assert closed(e, 50)
    assert (e.state(51), e.seed.reason_of(51)) == ("CLOSED", "duplicate")
    assert_stopped(e, n=52)


@pytest.mark.parametrize("busy, freed", [
    (lambda e: e.seed.labels(50, "base-broken", "orch:spec", "orch:running"),
     lambda e: e.seed.labels(50, "base-broken", "orch:spec")),
    (lambda e: e.claim(50, host="other-host"), lambda e: e.gh.claim_delete(50)),
    (lambda e: e.wrapping(50), lambda e: e.put("run/50.pid", "999999 1\n")),
], ids=["running", "claimed", "its wrapper not yet exited"])
def test_the_stop_waits_silently_until_no_session_is_running(e, capsys, busy, freed):
    e.worked()
    busy(e)

    assert e.tick() == 0
    assert ("needs-human" in e.labels(50), len(e.seed.comments_of(50))) == (False, 1)
    assert capsys.readouterr() == ("", "")

    freed(e)
    assert e.tick() == 0
    assert_stopped(e)


def test_an_issue_claimed_before_its_plan_is_posted_is_not_closed(e):
    e.breakage(50)
    e.ci(PASSED)
    e.claim(50, host="other-host")

    assert e.tick() == 0
    assert (e.state(50), e.seed.comments_of(50)) == ("OPEN", [])


def test_an_issue_whose_pr_is_approved_is_not_stopped(e):
    e.approved(50, 12)
    e.worked(50, "orch:done")

    assert e.tick() == 0
    assert e.merged(12) == [True]
    assert (e.labels(50), len(e.seed.comments_of(50))) == (["base-broken", "orch:done"], 1)


def test_a_stop_by_someone_untrusted_does_not_count(e):
    e.worked()
    e.seed.comment(50, "eve", NOON, BASE_STOP, "NONE")

    assert e.tick() == 0
    assert e.seed.comments_of(50)[1:] == [BASE_STOP, BASE_STOP]


def test_an_issue_stopped_at_done_gets_no_sync_request_from_the_same_tick(e):
    e.worked(50, "orch:done")
    e.open_pr(50, 12, "CONFLICTING", "green")

    assert e.tick() == 0
    assert_stopped(e, "orch:done")
    assert "orch:sync" not in e.labels(50)


# --- the claim ------------------------------------------------------------------------


def test_the_stop_is_made_under_a_claim_at_the_phase_word_base(e):
    e.worked()
    seen = []

    class Watched(TickCountingGh):
        def issue_comment(self, n, body):
            seen.extend(claim.phase for claim in self.claim_list() if claim.issue == "50")
            return super().issue_comment(n, body=body)

    assert e.tick(gh_class=Watched) == 0
    assert seen == ["base"]


@pytest.mark.parametrize("operation, labels", [
    ("adapter_issue_comment", ["base-broken", "needs-human", "orch:spec"]),
    ("adapter_issue_relabel", ["base-broken", "orch:spec"]),
], ids=["comment", "label"])
def test_a_stop_whose_write_failed_is_finished_by_the_next_tick_with_one_comment(
        e, capsys, operation, labels):
    e.worked(50, "orch:spec")
    e.seed.fail_times(operation, 1, "HTTP 502")

    assert e.tick() == 0
    assert (e.labels(50), len(e.seed.comments_of(50)), e.seed.claim_held(50)) == (labels, 1, True)
    assert "orch: could not stop issue #50 - its claim stays held; the next tick tries again\n" in (
        capsys.readouterr().err)
    running = json.loads(e.text("status.json"))["running"]["items"]
    assert (50, "base") in [(item["issue"], item["phase"]) for item in running]

    # The stop is finished as it was opened, though the base fails by now.
    e.over(50)
    e.ci(FAILED)
    assert e.tick() == 0
    assert_stopped(e)


def test_a_claim_left_by_a_tick_that_died_is_released_with_no_stop(e, capsys):
    e.worked()
    e.ci(RUNNING)
    e.claim(50, phase="base")

    assert e.tick() == 0
    assert (len(e.seed.comments_of(50)), e.seed.claim_held(50)) == (1, False)
    assert capsys.readouterr().err == ""


def test_a_claim_that_cannot_be_created_is_warned_of_and_the_next_tick_stops(e, capsys):
    e.worked()
    e.seed.fail_times("adapter_claim_create", 1, "HTTP 500 push")

    assert e.tick() == 0
    assert (len(e.seed.comments_of(50)), e.seed.claim_held(50)) == (1, False)
    assert capsys.readouterr().err == (
        "orch: could not claim issue #50 to stop it over its green base: HTTP 500 push - the next"
        " tick tries again\n")

    assert e.tick() == 0
    assert_stopped(e)


def with_pr(e):
    """Issue #50 at orch:done, its work started, with the green open PR #12."""
    e.worked(50, "orch:done")
    e.open_pr(50, 12, checks="green")


def test_a_claim_that_cannot_be_released_is_released_by_the_next_tick_with_no_stop(
        e, capsys, monkeypatch):
    with_pr(e)
    e.seed.fail_times("adapter_claim_delete", 1, "HTTP 500 push")

    before_first_call(monkeypatch, TickCountingGh, "claim_create",
                      lambda: e.seed.pr_labels(12, LABEL))
    assert e.tick() == 0
    assert (len(e.seed.comments_of(50)), e.seed.claim_held(50)) == (1, True)
    assert "orch: could not release the base claim on issue #50: HTTP 500 push - the next tick" \
           " tries again\n" in capsys.readouterr().err

    e.over(50)
    e.ci(RUNNING)
    assert e.tick() == 0
    assert (len(e.seed.comments_of(50)), e.seed.claim_held(50)) == (1, False)


@pytest.mark.parametrize("change", [
    lambda e: e.seed.pr(12, "merged", "orch/50-widget", "main"),
    lambda e: e.seed.pr_labels(12, LABEL),
    lambda e: e.seed.labels(50, "base-broken", "orch:done", "orch:running"),
    lambda e: e.seed.issue(50, "closed", "base-broken", "orch:done"),
    lambda e: e.seed.comment(50, "fake-gh", NOON, BASE_STOP),
], ids=["its pr merged", "its pr approved", "running", "closed", "stopped by another watcher"])
def test_an_issue_that_changed_before_the_claim_was_taken_gets_no_stop(e, monkeypatch, change):
    with_pr(e)

    before_first_call(monkeypatch, TickCountingGh, "claim_create", lambda: change(e))
    assert e.tick() == 0
    assert e.seed.comments_of(50)[1:] in ([], [BASE_STOP])
    assert ("needs-human" in e.labels(50), e.seed.claim_held(50)) == (False, False)


def test_a_failed_second_read_warns_and_leaves_the_issue_to_the_next_tick(e, capsys):
    with_pr(e)
    e.seed.fail_times("adapter_pr_for_approval", 1, "HTTP 502")

    assert e.tick() == 0
    assert (len(e.seed.comments_of(50)), e.seed.claim_held(50)) == (1, False)
    assert capsys.readouterr().err == (
        "orch: issue #50: could not stop it over its green base: HTTP 502 - the next tick tries"
        " again\n")

    assert e.tick() == 0
    assert_stopped(e, "orch:done")


def test_a_failed_label_check_stops_the_tick_before_the_claim(e):
    e.worked()
    e.seed.fail("adapter_labels_detail", "HTTP 502")

    assert e.tick() == 1
    assert (len(e.seed.comments_of(50)), e.seed.claim_held(50)) == (1, False)


# --- listed and lifted ------------------------------------------------------------------


@pytest.mark.parametrize("phase", ["orch:implement", "orch:done"])
def test_questions_lists_the_stop_at_a_live_phase_and_at_done(e, capsys, phase):
    e.worked(50, phase)
    assert e.tick() == 0
    capsys.readouterr()

    assert e.ap("questions") == 0
    assert capsys.readouterr().out.startswith("50\tstop\tbase\t")


def test_after_resume_the_next_tick_picks_the_issue_up_again(e):
    e.worked()
    assert e.tick() == 0
    assert_stopped(e)

    e.set("cap", "2")
    assert e.ap("resume", "50") == 0
    assert e.tick() == 0
    assert e.runs() == ["50"]
    assert len(e.seed.comments_of(50)) == 2


def test_a_merge_approval_given_after_the_stop_lifts_it_at_done(e, capsys):
    with_pr(e)
    e.seed.permission("fake-gh", "WRITE")
    assert e.tick() == 0
    assert_stopped(e, "orch:done")
    capsys.readouterr()

    assert e.ap("merge", "50") == 0
    assert "needs-human" not in e.labels(50)
    assert e.seed.pr_labels_of(12) == [LABEL]


# --- the reads that fail, and the pauses ---------------------------------------------------


@pytest.mark.parametrize("operation, line", [
    ("adapter_issue_created_at", "could not read the PRs merged into main"),
    ("adapter_prs_merged_closing", "could not read the PRs merged into main"),
    ("adapter_issue_comments", "issue #50: could not tell what became of its work"),
    ("adapter_issue_state_labels", "issue #50: could not tell what became of its work"),
    ("adapter_prs_open_mergeability", "issue #50: could not tell what became of its work"),
])
def test_a_failed_read_warns_and_the_next_tick_stops(e, capsys, operation, line):
    # Off, so that the open PRs are listed for the issue alone.
    e.unwatched()
    e.worked()
    e.seed.fail_times(operation, 1, "HTTP 502")

    assert e.tick(gh_class=OperationsGh) == 0
    assert (len(e.seed.comments_of(50)), e.state(50)) == (1, "OPEN")
    assert "adapter_issues_any_labelled_rows" in e.gh.operations
    assert capsys.readouterr().err == "orch: %s: HTTP 502 - the next tick tries again\n" % line

    assert e.tick() == 0
    assert_stopped(e)


def test_after_a_failed_listing_nothing_is_closed_or_stopped_on_that_tick(e):
    e.breakage(50, "bug")
    e.worked(51)
    e.seed.fail_times(LISTING, 1, "HTTP 502")

    assert e.tick() == 0
    assert (e.state(50), len(e.seed.comments_of(51))) == ("OPEN", 1)

    assert e.tick() == 0
    assert closed(e)
    assert_stopped(e, n=51)


@pytest.mark.parametrize("pause, held", [
    ("limit", False), ("github-limit", True), ("github-early-core", True),
], ids=["a usage pause", "a GitHub pause", "an early pause"])
def test_a_usage_pause_holds_neither_the_close_nor_the_stop_and_both_github_pauses_do(
        e, pause, held):
    e.breakage(50, "bug")
    e.worked(51)
    e.pause(pause, NOW + 1800)

    assert e.tick() == 0
    assert (e.state(50) == "OPEN", "needs-human" not in e.labels(51)) == (held, held)


def test_a_github_limit_met_by_one_close_leaves_the_next_issue_to_a_later_tick(e):
    e.breakage(50, "bug")
    e.breakage(51, "bug")
    e.ci(PASSED)
    e.seed.fail_times("adapter_issue_close", 1, API_LIMIT + "\n")

    assert e.tick() == 0
    assert (e.state(50), e.state(51)) == ("OPEN", "OPEN")


def test_a_github_limit_met_by_one_merged_fix_s_close_leaves_its_base_to_a_later_tick(e):
    # Off, so that only the base of the two issues is watched.
    e.unwatched()
    for n, pr in [(50, 12), (51, 13)]:
        e.worked(n, "orch:done", base="uat")
        e.merged_fix(n, pr, base="uat")
    e.seed.fail_times("adapter_issue_close", 1, API_LIMIT + "\n")

    assert e.tick(gh_class=OperationsGh) == 0
    assert (e.state(50), e.state(51)) == ("OPEN", "OPEN")
    assert "adapter_commit_checks" not in e.gh.operations
