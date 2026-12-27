"""`orch.sh autopilot tick` watching the CI of the base branches it works with:
which bases it reads, the one rerun of a failing stretch and the commit it is
on, the reruns GitHub refuses or does not answer, the pauses and the setting
base-breakage, and what a tick reads - run in-process through autopilot.run on
the tick fixture of test_autopilot_merge_queue.py, against the gh fake on a
tmp_path store and the git fake, whose seeds are each base branch's
first-parent chain. Each case asserts the Actions runs rerun and the tick's
messages."""
from __future__ import annotations

import pytest

from conftest import API_LIMIT, iso
from orch.gh import GhFailed
from orch.gh_fake import SeededCheck
from orch.git import GitFailure
from test_autopilot_base_ci import CountingGh
from test_autopilot_merge_queue import OLDER, OLDEST, PASSED, RUNNING, TIP, Queue
from test_autopilot_status_file import OperationsGh
from test_autopilot_tick import NOW, done_merged

RERUN = "adapter_run_rerun_failed_jobs"


def failed(run, name="suite", attempt=1):
    """A failed check of the Actions run <run> at its attempt <attempt>."""
    return SeededCheck("fail", name, attempt=str(attempt), run=str(run))


@pytest.fixture
def t(tmp_path, seed, proc, claude_bin, monkeypatch):
    # The tick enters the main checkout: the case's directory is restored
    # after it.
    monkeypatch.chdir(tmp_path)
    return Queue(tmp_path, seed, proc, claude_bin)


# --- the one rerun of a failing stretch ---------------------------------------------


@pytest.mark.parametrize("setting", ["file", "fix"])
def test_a_failing_base_has_its_failed_jobs_rerun_once(t, capsys, setting):
    t.set("base-breakage", setting)
    t.base(TIP, OLDER)
    t.seed.commit_checks(TIP, PASSED, failed(42), failed(42, "lint"), failed(43, "docs"))

    assert t.tick() == 0
    assert t.seed.reruns() == ["42", "43"]
    assert capsys.readouterr() == (
        "the CI of main fails at %s: reran the failed jobs of Actions run 42\n"
        "the CI of main fails at %s: reran the failed jobs of Actions run 43\n" % (TIP, TIP), "")

    for run in (42, 43):
        t.seed.run_started(run, iso(NOW))
    t.seed.commit_checks(TIP, PASSED, SeededCheck("pending", "suite", attempt="2", run="42"),
                         failed(42, "lint", 2), failed(43, "docs", 2))
    assert t.tick() == 0
    assert t.seed.reruns() == ["42", "43"]
    assert capsys.readouterr() == ("", "")


def test_several_failing_commits_get_one_rerun_on_the_newest(t):
    t.base(TIP, OLDER, OLDEST)
    t.seed.commit_checks(TIP, failed(42))
    t.seed.commit_checks(OLDER, failed(41))
    t.seed.commit_checks(OLDEST, failed(40))

    assert t.tick() == 0
    assert t.seed.reruns() == ["42"]


@pytest.mark.parametrize("rerun", [
    SeededCheck("pending", "suite", attempt="2", run="41"),
    failed(41, attempt=2),
], ids=["still running", "failed again"])
def test_a_rerun_on_an_older_commit_of_the_stretch_is_its_one_rerun_whoever_asked(t, rerun):
    t.base(TIP, "4" * 40, OLDER)
    t.seed.commit_checks(TIP, failed(42))
    # A commit still at its first run says nothing of the stretch.
    t.seed.commit_checks("4" * 40, RUNNING)
    t.seed.commit_checks(OLDER, rerun)

    assert t.tick() == 0
    assert t.seed.reruns() == []


def test_a_commit_that_failed_while_the_rerun_passed_gets_a_rerun_of_its_own(t):
    t.base(TIP, OLDER, OLDEST)
    t.seed.commit_checks(TIP, failed(42))
    t.seed.commit_checks(OLDER, SeededCheck("pass", "suite", attempt="2", run="41"))
    t.seed.commit_checks(OLDEST, failed(40, attempt=2))

    assert t.tick() == 0
    assert t.seed.reruns() == ["42"]


def test_a_run_left_out_of_a_human_s_rerun_is_asked_for_and_none_on_another_commit(t):
    t.base(TIP, OLDER)
    t.seed.commit_checks(TIP, failed(42))
    t.seed.commit_checks(OLDER, failed(40, attempt=2), failed(41, "docs"))

    assert t.tick() == 0
    assert t.seed.reruns() == ["41"]


def test_a_rerun_that_only_a_passed_check_shows_makes_its_commit_the_one_rerun(t):
    t.base(TIP, OLDER)
    t.seed.commit_checks(TIP, failed(42))
    t.seed.commit_checks(OLDER, failed(41),
                         SeededCheck("pass", "docs", attempt="2", run="40"))

    assert t.tick() == 0
    assert t.seed.reruns() == ["41"]


@pytest.mark.parametrize("answer, line", [
    ("gh: Resource not accessible by personal access token (HTTP 403)",
     "orch: the CI of main fails at %s: GitHub refused to rerun the failed jobs of Actions run 42:"
     " gh: Resource not accessible by personal access token (HTTP 403)\n"),
    ("gh: Bad Gateway (HTTP 502)",
     "orch: the CI of main fails at %s: GitHub did not answer the rerun of the failed jobs of"
     " Actions run 42: gh: Bad Gateway (HTTP 502) - the next tick asks again\n"),
], ids=["refused", "not answered"])
def test_a_run_github_did_not_rerun_is_asked_for_again_by_the_next_tick(t, capsys, answer, line):
    t.base(TIP, OLDER)
    t.seed.commit_checks(TIP, failed(42), failed(43, "docs"))
    t.seed.commit_checks(OLDER, failed(41))
    t.seed.fail_times(RERUN, 1, answer)

    assert t.tick() == 0
    assert t.seed.reruns() == ["43"]
    assert capsys.readouterr().err == line % TIP

    t.seed.commit_checks(TIP, failed(42), failed(43, "docs", 2))
    assert t.tick() == 0
    assert t.seed.reruns() == ["43", "42"]


def test_a_failed_check_outside_actions_has_nothing_to_rerun(t, capsys):
    t.seed.commit_checks(TIP, SeededCheck("fail", "deploy", attempt=""), failed(42))

    assert t.tick() == 0
    assert t.seed.reruns() == ["42"]
    assert capsys.readouterr().err == ""


@pytest.mark.parametrize("checks", [[RUNNING, failed(42, "lint")], []],
                         ids=["still running", "no checks"])
def test_a_base_with_no_finished_commit_changes_nothing(t, capsys, checks):
    t.seed.commit_checks(TIP, *checks)
    before = t.seed.settled()

    assert t.tick() == 0
    assert t.seed.settled() == before
    assert capsys.readouterr() == ("", "")


# --- which bases --------------------------------------------------------------------


def failing_bases(t, **runs):
    """Each base branch of <runs> failing at a tip of its own, by the Actions
    run given."""
    for name, run in runs.items():
        tip = "%040x" % run
        t.base(tip, name=name)
        t.seed.commit_checks(tip, failed(run))


def test_the_configured_base_and_those_of_the_flows_open_prs_are_watched(t):
    t.git.config_set("local", "orchestrator.base", "uat")
    failing_bases(t, main=40, uat=41, beta=42, docs=43, forked=44, old=45)
    t.open_pr(7, 12, base="beta")
    t.open_pr(8, 13, base="uat")
    t.seed.pr(14, "open", "tidy-the-docs", "docs")
    t.open_pr(9, 15, base="forked")
    t.seed.pr_cross(15)
    t.seed.pr(16, "closed", "orch/10-widget", "old")

    assert t.tick() == 0
    assert t.seed.reruns() == ["41", "42"]


def test_a_failed_read_of_which_commits_have_checks_is_warned_of_and_the_next_tick_reads_again(
        t, capsys):
    t.seed.commit_checks(TIP, failed(42))
    t.seed.fail_times("adapter_commits_with_checks", 1, "HTTP 502")

    assert t.tick() == 0
    assert t.seed.reruns() == []
    assert capsys.readouterr() == (
        "", "orch: could not judge the CI of main: HTTP 502 - the next tick tries again\n")

    assert t.tick() == 0
    assert t.seed.reruns() == ["42"]


def test_a_base_that_cannot_be_read_is_warned_of_and_the_next_one_is_handled(t, capsys):
    failing_bases(t, main=40, uat=41)
    t.git.seed("fetch_branch", "main", answer=GitFailure(128, "fatal: no route\n"))
    t.open_pr(7, 12, base="uat")

    assert t.tick() == 0
    assert t.seed.reruns() == ["41"]
    assert capsys.readouterr().err == (
        "orch: could not judge the CI of main: could not fetch main: fatal: no route - the next"
        " tick tries again\n")


def test_open_prs_that_cannot_be_listed_leave_the_configured_base_watched(t, capsys):
    failing_bases(t, main=40, uat=41)
    t.open_pr(7, 12, base="uat")
    t.seed.fail("adapter_prs_open_mergeability", "HTTP 502")

    assert t.tick() == 0
    assert t.seed.reruns() == ["40"]
    assert capsys.readouterr().err == (
        "orch: could not list the open PRs: HTTP 502 - of the base branches this tick watches"
        " only main\n")


# --- when it runs, and what it reads ------------------------------------------------


def test_the_rerun_comes_after_the_merged_pr_close_and_before_the_approvals_upkeep(t):
    t.seed.commit_checks(TIP, failed(42))
    done_merged(t, 50, 3600)

    assert t.tick(gh_class=OperationsGh) == 0
    steps = ["adapter_issue_close", RERUN, "adapter_prs_open_labelled"]
    assert [operation for operation in t.gh.operations if operation in steps] == steps


@pytest.mark.parametrize("pause, reruns", [
    ("limit", ["42"]), ("github-limit", []), ("github-early-core", []),
], ids=["a usage pause", "a GitHub pause", "an early pause"])
def test_a_usage_pause_does_not_hold_the_rerun_and_both_github_pauses_do(t, pause, reruns):
    t.seed.commit_checks(TIP, failed(42))
    t.pause(pause, NOW + 1800)

    assert t.tick() == 0
    assert t.seed.reruns() == reruns


def test_a_rate_limit_met_by_a_rerun_ends_the_tick_and_the_calls(t, capsys):
    t.seed.commit_checks(TIP, failed(42), failed(43, "docs"))
    t.approved(7, 12)
    t.seed.fail_times(RERUN, 1, API_LIMIT)

    assert t.tick(gh_class=OperationsGh) == 0
    assert t.gh.operations.count(RERUN) == 1
    assert "adapter_prs_open_labelled" not in t.gh.operations
    assert "refused" not in capsys.readouterr().err


def test_a_tick_reads_each_base_once_and_lists_the_open_prs_once(t):
    failing_bases(t, main=40, uat=41)
    for issue, pr, base in [(7, 12, "main"), (8, 13, "main"), (9, 14, "uat")]:
        t.seed.issue(issue, "open", "orch:done")
        t.open_pr(issue, pr, base=base)

    assert t.tick(gh_class=CountingGh) == 0
    tips = ["%040x" % 40, "%040x" % 41]
    assert (t.gh.readings, t.gh.commits_read) == ([[tip] for tip in tips], tips)
    assert t.gh.open_pr_reads == 1


@pytest.mark.parametrize("answered", [True, False], ids=["merged", "merged with no answer"])
def test_a_merge_has_the_open_prs_listed_and_its_base_read_once_more(t, answered):
    class Merging(CountingGh):
        """A GitHub that merges, <answered> or not."""

        def pr_merge(self, n, sha):
            answer = super().pr_merge(n, sha)
            if not answered:
                raise GhFailed("unexpected EOF\n")
            return answer

    t.approved(7, 12)
    t.seed.issue(8, "open", "orch:done")
    t.open_pr(8, 13, "CONFLICTING")

    assert t.tick(gh_class=Merging) == 0
    assert t.merged(12) == [True]
    assert t.gh.open_pr_reads == 2
    # The watch, the queue's turn, the same again under its claim, then sync
    # detection.
    assert (t.gh.readings, t.gh.commits_read) == ([[TIP]] * 4, [])
