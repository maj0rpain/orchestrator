"""The review noun's base-ci verb, `review base-ci`, run in-process through
review.run in a FakeGit checkout under tmp_path with the flow's PR #7 recorded,
the gh fake on its store and a FakeClock: each case seeds the base branch's
commits, their checks and the PR's, and asserts the word, the detail lines and
the exit code."""
from __future__ import annotations

import pytest

from conftest import (CLAUDE, GITHUB_ORIGIN, NOW, FakeClock, answered, breakage_issue_body, hold_flow,
                      iso, orch_review, snapshot)
from orch.base_ci import BASE_COMMITS
from orch.gh_fake import SeededCheck
from orch.git import GitFailure
from orch.git_fake import FakeGit
from orch.repo import REPO_REMEDY, RepoPin
from test_autopilot_base_ci import CountingGh

HEAD = "a" * 40
# The base's commits, newest first.
TIP, NEWER, OLDER, OLDEST = "1" * 40, "2" * 40, "3" * 40, "4" * 40
INDENT = "      "


def at(minute):
    """The timestamp <minute> minutes into the case."""
    return iso(NOW + 60 * minute)


def check(bucket, name, minute, rerun=None):
    """A check triggered at <minute>, its latest run started at <rerun>, else
    then."""
    return SeededCheck(bucket, name, at(minute if rerun is None else rerun), at(minute))


def words(word, *details):
    """The lines printed for <word> with its <details>."""
    return word + "\n" + "".join(INDENT + detail + "\n" for detail in details)


class Flow:
    """A flow at review whose PR #7 goes from topic into main."""

    def __init__(self, root, seed):
        self.root, self.seed = root, seed
        self.git = FakeGit(GITHUB_ORIGIN, toplevel=str(root))
        hold_flow(root, slug="baseci", phase="review", issue=3, pr=7)
        seed.pr(7, "open", "topic", "main")
        seed.pr_head(7, HEAD)
        self.git.commits[HEAD] = {}

    def base(self, *shas, contained):
        """main on origin, its first-parent chain <shas>, newest first, of
        which the PR contains <contained>."""
        self.git.seed("fetch_branch", "main", answer=None)
        self.git.seed("first_parent_commits", "refs/remotes/origin/main", BASE_COMMITS,
                      answer=list(shas))
        self.git.seed("newest_chain_commit_in", shas[0], HEAD, answer=contained)

    def pr_failed(self, minute, rerun=None):
        """The PR's check build failed, triggered at <minute>."""
        self.seed.checks(7, "all", "failing")
        self.seed.commit_checks(HEAD, check("fail", "build", minute, rerun),
                                check("pass", "lint", minute))

    def base_ci(self, capsys, *argv, clock=None, git=None, gh=None):
        """`review base-ci <argv>`: its exit code, stdout and stderr."""
        return answered(capsys, orch_review(self.seed, self.root, "base-ci", *argv,
                                            git=git or self.git, clock=clock, gh=gh))


@pytest.fixture
def flow(root, seed):
    return Flow(root, seed)


# --- the base as it is now --------------------------------------------------------


def test_a_failing_base_is_named_with_its_failed_checks(flow, capsys):
    flow.base(TIP, OLDER, contained=OLDER)
    flow.seed.commit_checks(TIP, check("fail", "suite", 5), check("pass", "lint", 5),
                            check("cancel", "container", 5))
    flow.seed.commit_checks(OLDER, check("pass", "suite", 0))

    assert flow.base_ci(capsys) == (1, words("failing", TIP, "suite", "container"), "")


def test_a_skipped_check_on_the_base_is_no_failure(flow, capsys):
    flow.base(TIP, contained=TIP)
    flow.seed.commit_checks(TIP, check("skipping", "suite", 5), check("pass", "lint", 5))

    assert flow.base_ci(capsys) == (0, "green\n", "")


def test_a_base_with_no_check_on_any_commit_is_none(flow, capsys):
    flow.base(TIP, OLDER, contained=OLDER)
    flow.pr_failed(9)

    assert flow.base_ci(capsys) == (0, "none\n", "")


def test_a_base_is_green_while_a_commit_newer_than_the_pr_s_two_still_runs_checks(flow, capsys):
    flow.base(TIP, OLDER, contained=OLDER)
    flow.seed.commit_checks(TIP, check("pending", "suite", 5))
    flow.seed.commit_checks(OLDER, check("pass", "suite", 0))
    flow.pr_failed(3)

    assert flow.base_ci(capsys) == (0, "green\n", "")


def test_a_base_being_rerun_is_failing_whatever_its_first_attempt_came_to(flow, capsys):
    flow.base(TIP, OLDER, contained=OLDER)
    flow.seed.commit_checks(TIP, check("pass", "lint", 5),
                            check("pending", "suite", 5, 9)._replace(attempt="2"))
    flow.seed.commit_checks(OLDER, check("pass", "suite", 0))

    assert flow.base_ci(capsys) == (1, words("failing", TIP, "suite"), "")


# --- the commit the PR was tested with --------------------------------------------


@pytest.mark.parametrize("pr_rerun, base_rerun", [(None, None), (30, None), (None, 30)],
                         ids=["never rerun", "the PR's rerun", "the base commit's rerun"])
def test_a_pr_tested_with_a_broken_base_commit_is_failing_although_the_base_is_fixed(
        flow, capsys, pr_rerun, base_rerun):
    flow.base(TIP, NEWER, OLDER, contained=OLDER)
    flow.seed.commit_checks(TIP, check("pass", "suite", 20))
    flow.seed.commit_checks(NEWER, check("fail", "suite", 10, base_rerun))
    flow.seed.commit_checks(OLDER, check("pass", "suite", 0))
    flow.pr_failed(15, pr_rerun)

    assert flow.base_ci(capsys) == (1, words("failing", NEWER, "suite"), "")


def test_a_pr_tested_before_a_broken_commit_landed_is_not_failing_for_it(flow, capsys):
    flow.base(TIP, NEWER, OLDER, contained=OLDER)
    flow.seed.commit_checks(TIP, check("pass", "suite", 20))
    flow.seed.commit_checks(NEWER, check("fail", "suite", 10))
    flow.seed.commit_checks(OLDER, check("pass", "suite", 0))
    flow.pr_failed(9, rerun=30)

    assert flow.base_ci(capsys) == (0, "green\n", "")


def test_a_base_commit_landed_when_the_first_of_its_checks_was_triggered(flow, capsys):
    flow.base(TIP, NEWER, OLDER, contained=OLDER)
    flow.seed.commit_checks(TIP, check("pass", "suite", 20))
    flow.seed.commit_checks(NEWER, check("pass", "nightly", 18), check("fail", "suite", 10))
    flow.seed.commit_checks(OLDER, check("pass", "suite", 0))
    flow.pr_failed(15)

    assert flow.base_ci(capsys) == (1, words("failing", NEWER, "suite"), "")


def test_a_base_commit_whose_check_was_triggered_again_landed_when_it_was_first_triggered(
        flow, capsys):
    flow.base(TIP, NEWER, OLDER, contained=OLDER)
    flow.seed.commit_checks(TIP, check("pass", "suite", 20))
    flow.seed.commit_checks(NEWER, check("fail", "suite", 10), check("fail", "suite", 18))
    flow.seed.commit_checks(OLDER, check("pass", "suite", 0))
    flow.pr_failed(15)

    assert flow.base_ci(capsys) == (1, words("failing", NEWER, "suite"), "")


def test_a_base_commit_with_no_checks_is_passed_over_as_the_tested_one(flow, capsys):
    flow.base(TIP, NEWER, OLDER, OLDEST, contained=OLDEST)
    flow.seed.commit_checks(TIP, check("pass", "suite", 20))
    flow.seed.commit_checks(OLDER, check("fail", "suite", 10))
    flow.seed.commit_checks(OLDEST, check("pass", "suite", 0))
    flow.pr_failed(15)
    gh = CountingGh(flow.seed.store, CLAUDE, pin=RepoPin(CLAUDE, flow.git), sleep=lambda _: None)

    assert flow.base_ci(capsys, gh=gh) == (1, words("failing", OLDER, "suite"), "")
    assert [sha for sha in gh.commits_read if sha != HEAD] == [TIP, OLDER, OLDEST]


def test_the_latest_triggered_of_the_failed_counted_checks_times_the_pr(flow, capsys):
    flow.base(TIP, NEWER, OLDER, OLDEST, contained=OLDEST)
    flow.seed.commit_checks(TIP, check("pass", "suite", 40))
    flow.seed.commit_checks(NEWER, check("fail", "suite", 20))
    flow.seed.commit_checks(OLDER, check("fail", "container", 10))
    flow.seed.commit_checks(OLDEST, check("pass", "suite", 0))
    # build and test are required; lint, triggered later, is not.
    flow.seed.checks(7, "required", "onerun")
    flow.seed.checks(7, "all", "failing")
    flow.seed.commit_checks(HEAD, check("fail", "build", 5), check("fail", "test", 15),
                            check("fail", "lint", 25))

    assert flow.base_ci(capsys) == (1, words("failing", OLDER, "container"), "")


def test_the_contained_commit_stands_for_the_tested_one_where_none_had_landed(flow, capsys):
    flow.base(TIP, OLDER, contained=OLDER)
    flow.seed.commit_checks(TIP, check("pass", "suite", 20))
    flow.seed.commit_checks(OLDER, check("fail", "suite", 10))
    flow.pr_failed(5)

    assert flow.base_ci(capsys) == (1, words("failing", OLDER, "suite"), "")


# --- the commit the PR contains ---------------------------------------------------


def test_a_broken_commit_the_pr_contains_is_failing_although_it_was_tested_with_a_good_one(
        flow, capsys):
    flow.base(TIP, OLDER, contained=OLDER)
    flow.seed.commit_checks(TIP, check("pass", "suite", 10))
    flow.seed.commit_checks(OLDER, check("fail", "suite", 0))
    flow.pr_failed(15)

    assert flow.base_ci(capsys) == (1, words("failing", OLDER, "suite"), "")


def test_a_pr_with_no_failed_check_is_judged_by_the_commit_it_contains_alone(flow, capsys):
    flow.base(TIP, NEWER, OLDER, contained=OLDER)
    flow.seed.commit_checks(TIP, check("pass", "suite", 20))
    flow.seed.commit_checks(NEWER, check("fail", "suite", 10))
    flow.seed.commit_checks(OLDER, check("pass", "suite", 0))
    flow.seed.checks(7, "all", "green")
    flow.seed.commit_checks(HEAD, check("pass", "build", 15))

    assert flow.base_ci(capsys) == (0, "green\n", "")


def test_a_contained_commit_with_no_checks_has_the_ci_of_the_one_before_it(flow, capsys):
    flow.base(TIP, NEWER, OLDER, contained=NEWER)
    flow.seed.commit_checks(TIP, check("pass", "suite", 20))
    flow.seed.commit_checks(OLDER, check("fail", "suite", 0))

    assert flow.base_ci(capsys) == (1, words("failing", OLDER, "suite"), "")


def test_a_contained_commit_older_than_the_last_20_counts_as_green(flow, capsys):
    flow.base(TIP, OLDER, contained=OLDEST)
    flow.seed.commit_checks(TIP, check("pass", "suite", 20))
    flow.seed.commit_checks(OLDER, check("fail", "suite", 10))
    flow.seed.commit_checks(OLDEST, check("fail", "suite", 0))
    flow.pr_failed(5)

    assert flow.base_ci(capsys) == (0, "green\n", "")


def test_a_pr_head_the_clone_lacks_is_fetched(flow, capsys):
    flow.base(TIP, contained=TIP)
    flow.git.commits.clear()
    flow.seed.commit_checks(TIP, check("pass", "suite", 0))

    assert flow.base_ci(capsys) == (
        1, words("unreachable", "could not fetch the head of PR #7: git gave no reason"), "")

    flow.git.seed("fetch_pr_head", "7", answer=None)
    assert flow.base_ci(capsys) == (0, "green\n", "")


# --- a base commit whose checks still run -----------------------------------------


def test_a_commit_with_any_check_still_running_is_running_whatever_the_others_came_to(
        flow, capsys):
    flow.base(TIP, OLDER, contained=OLDER)
    flow.seed.commit_checks(TIP, check("fail", "lint", 10), check("pending", "suite", 10),
                            check("pending", "container", 10))
    flow.seed.commit_checks(OLDER, check("pass", "suite", 0))
    flow.pr_failed(15)

    assert flow.base_ci(capsys) == (0, words("running", TIP, "suite", "container"), "")


def test_the_commit_a_pr_was_tested_with_is_running_while_it_is_rerun(flow, capsys):
    flow.base(TIP, NEWER, OLDER, contained=OLDER)
    flow.seed.commit_checks(TIP, check("pass", "suite", 20))
    flow.seed.commit_checks(NEWER, check("fail", "lint", 10),
                            check("pending", "suite", 10, 30)._replace(attempt="2"))
    flow.seed.commit_checks(OLDER, check("pass", "suite", 0))
    flow.pr_failed(15)

    assert flow.base_ci(capsys) == (0, words("running", NEWER, "suite"), "")


def test_a_failing_commit_of_the_two_is_told_before_a_running_one(flow, capsys):
    flow.base(TIP, NEWER, OLDER, contained=OLDER)
    flow.seed.commit_checks(TIP, check("pending", "suite", 20))
    flow.seed.commit_checks(NEWER, check("pass", "suite", 10))
    flow.seed.commit_checks(OLDER, check("fail", "suite", 0))
    flow.pr_failed(25)

    assert flow.base_ci(capsys) == (1, words("failing", OLDER, "suite"), "")


# --- the PR that repairs the base --------------------------------------------------


def repairing(flow, base="main"):
    """PR #7 is that of issue #3, the open issue of a breakage of <base>."""
    flow.seed.pr(7, "open", "orch/3-topic", "main")
    flow.seed.pr_head(7, HEAD)
    flow.seed.issue(3, "open", "base-broken", "orch:review")
    flow.seed.body(3, breakage_issue_body(base, TIP))


@pytest.mark.parametrize("bucket", ["fail", "pending"])
def test_the_fix_s_pr_has_a_green_base_whatever_its_base_s_commits_came_to(flow, capsys, bucket):
    flow.base(TIP, contained=TIP)
    flow.seed.commit_checks(TIP, check(bucket, "suite", 0))
    flow.pr_failed(5)
    repairing(flow)

    assert flow.base_ci(capsys) == (0, "green\n", "")


@pytest.mark.parametrize("change", [
    lambda flow: repairing(flow, base="uat"),
    lambda flow: flow.seed.issue(3, "closed", "base-broken", "orch:review"),
    lambda flow: flow.seed.pr(7, "open", "quick/3-topic", "main"),
], ids=["another base's breakage", "its issue closed", "no flow's PR"])
def test_a_pr_that_is_not_the_fix_has_its_base_s_failure(flow, capsys, change):
    flow.base(TIP, contained=TIP)
    flow.seed.commit_checks(TIP, check("fail", "suite", 0))
    repairing(flow)
    change(flow)
    flow.seed.pr_head(7, HEAD)

    assert flow.base_ci(capsys) == (1, words("failing", TIP, "suite"), "")


@pytest.mark.parametrize("operation", ["adapter_commit_checks",
                                       "adapter_issues_labelled_authored"])
def test_a_failed_read_is_unreachable_for_the_fix_s_pr_too(flow, capsys, operation):
    flow.base(TIP, contained=TIP)
    flow.seed.commit_checks(TIP, check("fail", "suite", 0))
    repairing(flow)
    flow.seed.fail(operation, "HTTP 502")

    assert flow.base_ci(capsys) == (1, words("unreachable", "HTTP 502"), "")


# --- a read that fails ------------------------------------------------------------


@pytest.mark.parametrize("operation", ["adapter_pr_state_refs", "adapter_pr_checks",
                                       "adapter_commits_with_checks", "adapter_commit_checks"])
def test_a_read_github_fails_is_unreachable_with_its_reason(flow, capsys, operation):
    flow.base(TIP, contained=TIP)
    # Unreachable is told before the base's own failure.
    flow.seed.commit_checks(TIP, check("fail", "suite", 0))
    flow.seed.fail(operation, "HTTP 502")

    assert flow.base_ci(capsys) == (1, words("unreachable", "HTTP 502"), "")


@pytest.mark.parametrize("operation, args, answer, reason", [
    ("fetch_branch", ("main",), GitFailure(128, "fatal: no route\n"),
     "could not fetch main: fatal: no route"),
    ("first_parent_commits", ("refs/remotes/origin/main", BASE_COMMITS), None,
     "git could not list the commits of main"),
    ("newest_chain_commit_in", (TIP, HEAD), None,
     "git found no commit of the base branch in PR #7"),
])
def test_a_read_git_fails_is_unreachable_with_its_reason(flow, capsys, operation, args, answer,
                                                         reason):
    flow.base(TIP, contained=TIP)
    flow.git.seed(operation, *args, answer=answer)

    assert flow.base_ci(capsys) == (1, words("unreachable", reason), "")


def test_a_failed_check_gone_from_the_head_when_it_is_timed_is_unreachable(flow, capsys):
    flow.base(TIP, contained=TIP)
    flow.seed.commit_checks(TIP, check("pass", "suite", 0))
    flow.pr_failed(5)
    # Rerun between the two reads.
    flow.seed.commit_checks(HEAD, check("pending", "build", 5, 9))

    assert flow.base_ci(capsys) == (
        1, words("unreachable", "GitHub does not say when the failed checks of PR #7 were"
                                " triggered"), "")


def test_it_looks_once_never_waiting_and_writing_nothing(flow, capsys):
    flow.base(TIP, contained=TIP)
    flow.seed.commit_checks(TIP, check("pending", "suite", 0))
    clock, before = FakeClock(), (snapshot(flow.root / ".orchestrator"), flow.seed.settled())

    assert flow.base_ci(capsys, clock=clock) == (0, words("running", TIP, "suite"), "")
    flow.seed.fail("adapter_commit_checks", "You have exceeded a secondary rate limit")
    code, out, _ = flow.base_ci(capsys, clock=clock)

    assert (code, out.split("\n")[0], clock.slept) == (1, "unreachable", [])
    assert (snapshot(flow.root / ".orchestrator"), flow.seed.settled()) == before


# --- the refusals -----------------------------------------------------------------


def test_a_flow_with_no_pr_is_refused_at_exit_2(flow, capsys):
    hold_flow(flow.root, slug="baseci", phase="implement", issue=3)

    assert flow.base_ci(capsys) == (
        2, "", "orch: no PR recorded in state - the implement phase opens it\n")


def test_no_repo_to_pin_is_refused_at_exit_2(flow, capsys):
    git = FakeGit(toplevel=str(flow.root))

    assert flow.base_ci(capsys, git=git) == (2, "", "orch: %s\n" % REPO_REMEDY)
