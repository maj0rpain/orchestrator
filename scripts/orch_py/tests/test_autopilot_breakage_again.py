"""`orch.sh autopilot tick` on a base branch whose base breakages had an issue
before: left alone once a human closed the issue, judged afresh from the merge of
its fix on, and two open issues for one base made one - run in-process through
autopilot.run on the tick fixture of test_autopilot_breakage_end.py, against the
gh fake on a tmp_path store and the git fake, whose seeds are each base branch's
first-parent chain. Each case asserts the Actions runs rerun, the issues left
and the tick's messages."""
from __future__ import annotations

import pytest

from conftest import API_LIMIT, fake
from test_autopilot_base_breakage import failed
from test_autopilot_breakage_end import NOON, Ending, LateFailingGh, closed
from test_autopilot_breakage_issue import FILED, breakage_issue
from test_autopilot_merge_queue import OLDER, PASSED, RUNNING, TIP
from test_autopilot_status_file import OperationsGh
from test_autopilot_tick import NOW

# Commits after TIP, the newest last.
FOURTH, FIFTH, SIXTH = "4" * 40, "5" * 40, "6" * 40


class Again(Ending):
    """The tick fixture of a breakage's end, with the base's commits and the
    closed issues in reach of its helpers."""

    def chain(self, *commits, base="main"):
        """The branch <base> with <commits>, newest first: each its SHA and its
        one check, None for none."""
        self.base(*[sha for sha, _ in commits], name=base)
        for sha, check in commits:
            self.seed.commit_checks(sha, *([check] if check else []))

    def human_closed(self, n, commit=TIP, base="main", **how):
        """The issue #n of a breakage of <base> since <commit>, closed <how> a
        human closed it: as completed unless told."""
        breakage_issue(self, n, base=base, commit=commit)
        fake(self.seed).issue_close(n, **how)

    def fixed_at(self, sha, n=50, pr=12, merged=NOON, base="main"):
        """The fix of issue #n, PR #pr, merged into <base> by the commit <sha>
        at <merged>."""
        self.merged_fix(n, pr, base)
        self.seed.pr_merged(pr, merged)
        self.seed.pr_merge_commit(pr, sha)


@pytest.fixture
def a(tmp_path, seed, proc, claude_bin, monkeypatch):
    # The tick enters the main checkout: the case's directory is restored
    # after it.
    monkeypatch.chdir(tmp_path)
    seed.next_issue(FILED)
    again = Again(tmp_path, seed, proc, claude_bin)
    again.set("handle", "ann")
    again.full()
    return again


# --- closed by a human --------------------------------------------------------------


@pytest.mark.parametrize("how", [
    {}, {"reason": "not planned"}, {"duplicate_of": 7},
], ids=["as completed", "as not planned", "as a duplicate"])
def test_a_breakage_whose_issue_a_human_closed_is_neither_rerun_nor_filed_again(a, capsys, how):
    a.human_closed(50, **how)
    a.chain((FOURTH, failed(43)), (TIP, failed(42, attempt=2)), (OLDER, PASSED))

    assert a.tick() == 0
    assert (a.filed(), a.seed.reruns()) == ([], [])
    assert capsys.readouterr() == (
        "", "orch: the CI of main fails at %s: nothing is rerun or filed until main has been green"
            " again, since issue #50 was filed for this breakage\n" % FOURTH)


@pytest.mark.parametrize("since", [TIP, "e" * 40], ids=["read", "no longer read"])
def test_a_breakage_a_human_closed_counts_as_the_same_while_no_commit_read_is_green(a, since):
    a.human_closed(50, since)
    a.chain((FOURTH, failed(43)), (TIP, None), (OLDER, failed(41)))

    assert a.tick() == 0
    assert (a.filed(), a.seed.reruns()) == ([], [])


@pytest.mark.parametrize("green", [
    [(FOURTH, PASSED), (TIP, failed(42, attempt=2))],
    [(TIP, PASSED)],
    [(FOURTH, PASSED)],
], ids=["after it", "at its first failing commit, rerun since", "that commit no longer read"])
def test_a_breakage_after_a_green_commit_is_rerun_and_filed_again(a, green):
    a.human_closed(50)
    a.chain((FIFTH, failed(43)), *green)

    assert a.tick() == 0
    assert (a.filed(), a.seed.reruns()) == ([], ["43"])

    a.seed.commit_checks(FIFTH, failed(43, attempt=2))
    assert a.tick() == 0
    assert a.filed() == [FILED]
    assert a.seed.body_of(FILED).startswith("<!-- orch:base-broken main %s -->\n" % FIFTH)


def test_only_the_newest_issue_of_the_base_says_whether_its_breakage_is_left_alone(a):
    a.human_closed(50, OLDER)
    a.human_closed(51, FIFTH)
    a.chain((FIFTH, failed(43)), (FOURTH, PASSED), (OLDER, failed(41)))

    assert a.tick() == 0
    assert (a.filed(), a.seed.reruns()) == ([], [])


@pytest.mark.parametrize("spoil", [
    lambda a: a.seed.authorship(50, "eve", "NONE"),
    lambda a: a.human_closed(50, base="uat"),
], ids=["untrusted", "for another base"])
def test_a_closed_issue_that_is_no_trusted_one_of_this_base_does_not_count(a, spoil):
    a.human_closed(50)
    spoil(a)
    a.chain((TIP, failed(42)))

    assert a.tick() == 0
    assert a.seed.reruns() == ["42"]


# --- closed by its fix --------------------------------------------------------------


@pytest.mark.parametrize("merge", [RUNNING, None], ids=["still running", "no checks yet"])
def test_the_commits_before_the_merge_of_the_fix_lead_to_no_rerun_and_no_issue(a, capsys, merge):
    a.human_closed(50)
    a.fixed_at(FIFTH)
    a.chain((FIFTH, merge), (FOURTH, failed(43)), (TIP, failed(42, attempt=2)), (OLDER, PASSED))

    assert a.tick() == 0
    assert (a.filed(), a.seed.reruns()) == ([], [])
    assert capsys.readouterr() == ("", "")


def test_a_failing_commit_from_the_merge_of_the_fix_on_has_its_own_rerun_and_issue(a):
    a.human_closed(50)
    a.fixed_at(FOURTH)
    a.chain((FIFTH, failed(44)), (FOURTH, failed(43)), (TIP, failed(42, attempt=2)),
            (OLDER, PASSED))

    assert a.tick() == 0
    assert (a.filed(), a.seed.reruns()) == ([], ["44"])

    a.seed.commit_checks(FIFTH, failed(44, attempt=2))
    assert a.tick() == 0
    assert a.filed() == [FILED]
    assert a.seed.body_of(FILED).startswith("<!-- orch:base-broken main %s -->\n" % FOURTH)
    where = a.section("Where it broke")
    assert where.startswith("- First failing commit: %s\n- Last green commit: %s\n"
                            % (FOURTH, OLDER))
    # What broke the base before the fix may be what still does.
    assert where.endswith("- #12")


def test_the_issue_filed_after_a_fix_is_left_alone_once_a_human_closed_it(a):
    a.human_closed(50)
    a.fixed_at(FOURTH)
    a.human_closed(51, FOURTH)
    a.chain((FIFTH, failed(44)), (FOURTH, failed(43)), (TIP, failed(42, attempt=2)))

    assert a.tick() == 0
    assert (a.filed(), a.seed.reruns()) == ([], [])


def test_the_stretch_starts_at_the_last_fix_also_when_that_of_an_older_issue(a):
    a.human_closed(50)
    a.human_closed(51)
    a.fixed_at(FOURTH, 51, 13, merged="2026-01-01T13:00:00Z")
    a.fixed_at(FIFTH, 50, 12, merged="2026-01-01T14:00:00Z")
    a.chain((FIFTH, RUNNING), (FOURTH, failed(43)), (TIP, failed(42, attempt=2)))

    assert a.tick() == 0
    assert (a.filed(), a.seed.reruns()) == ([], [])


def test_a_fix_merged_before_every_commit_read_leaves_them_all_judged(a):
    a.human_closed(50, "e" * 40)
    a.fixed_at("f" * 40)
    a.chain((FOURTH, failed(43)), (TIP, failed(42)))

    assert a.tick() == 0
    assert a.seed.reruns() == ["43"]


def test_a_commit_failing_after_a_green_one_is_judged_alike_whatever_was_fixed_before(a):
    a.human_closed(50)
    a.fixed_at(FOURTH)
    a.chain((SIXTH, failed(45)), (FIFTH, PASSED), (FOURTH, failed(43, attempt=2)))

    assert a.tick() == 0
    assert a.seed.reruns() == ["45"]


@pytest.mark.parametrize("spoil", [
    lambda a: a.seed.pr_cross(12),
    lambda a: a.seed.pr(12, "closed", "orch/50-widget", "main"),
], ids=["from a fork", "closed without a merge"])
def test_an_issue_whose_pr_is_no_merged_fix_counts_as_closed_by_a_human(a, spoil):
    a.human_closed(50)
    a.fixed_at(FOURTH)
    spoil(a)
    a.chain((FOURTH, failed(43)), (TIP, failed(42, attempt=2)))

    assert a.tick() == 0
    assert (a.filed(), a.seed.reruns()) == ([], [])


def test_on_a_base_other_than_the_default_the_tick_that_closes_a_fixed_issue_judges_afresh(a):
    a.breakage(50, base="uat")
    a.fixed_at(FOURTH, base="uat")
    a.chain((OLDER, PASSED))
    a.chain((FOURTH, failed(43)), (TIP, failed(42, attempt=2)), base="uat")

    assert a.tick() == 0
    assert (a.state(50), a.filed(), a.seed.reruns()) == ("CLOSED", [], ["43"])


# --- the reads of the issues before ---------------------------------------------------


@pytest.mark.parametrize("operation", ["adapter_issues_labelled_any_state",
                                       "adapter_issue_created_at", "adapter_prs_merged_closing"])
def test_a_failed_read_of_the_closed_issues_files_nothing_and_the_next_tick_files(
        a, capsys, operation):
    a.human_closed(50, FOURTH)
    a.chain((SIXTH, failed(43, attempt=2)), (FIFTH, PASSED))
    a.seed.fail_times(operation, 1, "HTTP 502")

    assert a.tick(gh_class=OperationsGh) == 0
    assert a.filed() == []
    assert "adapter_issues_any_labelled_rows" in a.gh.operations
    assert capsys.readouterr().err == (
        "orch: the CI of main fails at %s: could not tell whether a closed issue was filed for it:"
        " HTTP 502 - the next tick tries again\n" % SIXTH)

    assert a.tick() == 0
    assert a.filed() == [FILED]


def test_the_closed_issues_are_read_only_for_a_failing_base_with_no_open_issue(a):
    a.chain((TIP, PASSED))
    assert a.tick(gh_class=OperationsGh) == 0
    assert "adapter_issues_labelled_any_state" not in a.gh.operations

    a.breakage(50, "bug")
    a.chain((TIP, failed(42)))
    assert a.tick(gh_class=OperationsGh) == 0
    assert "adapter_issues_labelled_any_state" not in a.gh.operations


# --- two watchers -------------------------------------------------------------------

DUPLICATE = ("<!-- orch:duplicate 50 -->\nClosed by the orchestrator: it is a duplicate of issue"
             " #50, the older one for the base branch `main`.")


def closed_as_duplicate(a, n=51, older=50):
    """Whether issue #n is closed as a duplicate of issue #<older>."""
    return (a.state(n), a.seed.reason_of(n), a.seed.duplicate_of(n)) == (
        "CLOSED", "duplicate", older)


@pytest.mark.parametrize("checks", [[failed(42)], [RUNNING]], ids=["failing", "still running"])
def test_the_newer_of_two_open_issues_is_closed_as_a_duplicate_of_the_older(a, capsys, checks):
    a.breakage(50, "bug")
    a.breakage(51, "bug")
    a.breakage(52, "orch:spec")
    a.breakage(53, "bug", base="uat")
    a.ci(*checks)

    assert a.tick() == 0
    assert (closed_as_duplicate(a, 51), closed_as_duplicate(a, 52)) == (True, True)
    assert a.seed.comments_of(51) == a.seed.comments_of(52) == [DUPLICATE]
    assert (a.state(50), a.state(53)) == ("OPEN", "OPEN")
    assert ("closed issue #51: it is a duplicate of issue #50, the older one for the base branch"
            " `main`.\n") in capsys.readouterr().out


def test_on_a_green_base_the_newer_one_is_still_a_duplicate_and_the_older_one_done_with(a):
    a.breakage(50, "bug")
    a.breakage(51, "bug")
    a.ci(PASSED)

    assert a.tick() == 0
    assert closed_as_duplicate(a)
    assert closed(a, 50)


@pytest.mark.parametrize("start", [
    lambda a: a.worked(51, "orch:spec"),
    lambda a: a.claim(51, host="other-host"),
    lambda a: a.seed.labels(51, "base-broken", "orch:spec", "orch:running"),
], ids=["its plan posted", "claimed", "running"])
def test_a_newer_issue_with_work_started_stays_open(a, start):
    a.breakage(50, "bug")
    a.breakage(51, "bug")
    start(a)
    a.ci(failed(42))
    comments = a.seed.comments_of(51)

    assert a.tick() == 0
    assert (a.state(50), a.state(51), a.seed.comments_of(51)) == ("OPEN", "OPEN", comments)


def test_a_duplicate_a_tick_closed_is_passed_over_once_the_older_issue_is_fixed(a):
    a.breakage(50, "bug")
    a.breakage(51, "bug")
    a.chain((TIP, failed(42, attempt=2)))
    assert a.tick() == 0
    assert closed_as_duplicate(a)

    fake(a.seed).issue_close(50, reason="completed")
    a.fixed_at(FOURTH)
    a.chain((FOURTH, failed(43)), (TIP, failed(42, attempt=2)))
    assert a.tick() == 0
    assert a.seed.reruns() == ["43"]

    a.seed.commit_checks(FOURTH, failed(43, attempt=2))
    assert a.tick() == 0
    assert a.filed() == [FILED]


@pytest.mark.parametrize("comment", [
    [], [("ann", "OWNER", "The same as #50.")], [("eve", "NONE", DUPLICATE)],
], ids=["no comment", "a comment of the human's", "the marker by someone untrusted"])
def test_a_duplicate_a_human_closed_counts_as_closed_by_a_human(a, comment):
    a.human_closed(50)
    a.fixed_at(FOURTH)
    a.human_closed(51, duplicate_of=50)
    for author, association, body in comment:
        a.seed.comment(51, author, NOON, body, association)
    a.chain((FOURTH, failed(43)), (TIP, failed(42, attempt=2)))

    assert a.tick() == 0
    assert (a.filed(), a.seed.reruns()) == ([], [])


def test_a_failed_close_of_a_duplicate_warns_and_the_next_tick_closes_its_comment_then_twice(
        a, capsys, monkeypatch):
    monkeypatch.setattr(LateFailingGh, "failures", 1)
    a.breakage(50, "bug")
    a.breakage(51, "bug")
    a.ci(RUNNING)

    assert a.tick(gh_class=LateFailingGh) == 0
    assert (a.state(51), a.gh.done_reads) == ("OPEN", 1)
    assert capsys.readouterr().err == (
        "orch: could not close issue #51: HTTP 502 - the next tick tries again\n")

    assert a.tick(gh_class=LateFailingGh) == 0
    assert closed_as_duplicate(a)
    assert a.seed.comments_of(51) == [DUPLICATE, DUPLICATE]


def test_a_failed_read_of_a_newer_issue_s_work_leaves_it_open_for_the_next_tick(a, capsys):
    a.breakage(50, "bug")
    a.breakage(51, "bug")
    a.ci(RUNNING)
    a.seed.fail_times("adapter_issue_comments", 1, "HTTP 502")

    assert a.tick() == 0
    assert a.state(51) == "OPEN"
    assert capsys.readouterr().err == (
        "orch: issue #51: could not tell what became of its work: HTTP 502 - the next tick tries"
        " again\n")

    assert a.tick() == 0
    assert closed_as_duplicate(a)


@pytest.mark.parametrize("pause, state", [
    ("limit", "CLOSED"), ("github-limit", "OPEN"), ("github-early-core", "OPEN"),
], ids=["a usage pause", "a GitHub pause", "an early pause"])
def test_a_usage_pause_does_not_hold_the_close_of_a_duplicate_and_both_github_pauses_do(
        a, pause, state):
    a.breakage(50, "bug")
    a.breakage(51, "bug")
    a.ci(RUNNING)
    a.pause(pause, NOW + 1800)

    assert a.tick() == 0
    assert a.state(51) == state


def test_a_github_limit_met_by_one_duplicate_s_close_leaves_the_rest_to_a_later_tick(a, capsys):
    for n in (50, 51, 52):
        a.breakage(n, "bug")
    a.ci(RUNNING)
    a.seed.fail_times("adapter_issue_close", 1, API_LIMIT + "\n")

    assert a.tick(gh_class=OperationsGh) == 0
    assert (a.state(51), a.state(52)) == ("OPEN", "OPEN")
    assert a.gh.operations.count("adapter_issue_close") == 1
    assert "adapter_commit_checks" not in a.gh.operations
