"""The merged-PR backstop (#2477, #2478) of the pr noun: the newest-merge
pick (#3074) and pr_close_missed's four statuses, then its two callers -
close_missed_issues, which autopilot's tick calls in process with the
issues it may close, and
close_missed_finish, which side-checkout's sweep calls in process - on the gh fake's store, the cases of the bash
`pr: PR-line pick and newest merge` section among them."""
from __future__ import annotations

import pytest

from conftest import GH_502, GITHUB_ORIGIN, died_of, fake
from orch import pr
from orch.base import LookupAdapters
from orch.gh import GhFailed, MergedPr
from orch.gh_fake import FakeGh
from orch.git import FakeGit


def merged_pr(number, merged_at, *closing):
    """A same-repository MergedPr from branch h, as the adapter answers it:
    PR #<number> merged at <merged_at>, closing <closing>."""
    return MergedPr(number, "h", merged_at, closing, False)


# --- the newest-merge pick (#3074) ----------------------------------------------------


def picked(prs):
    """The newest merge among the merged PRs <prs>: its PR number, merge
    time and closing issues."""
    newest = pr.newest_merge(prs)
    return newest.number, newest.merged_at, newest.closing


def test_the_newest_merge_is_the_pr_with_the_latest_timestamp():
    prs = [merged_pr(1, "2025-01-01T00:00:00Z", 11),
           merged_pr(2, "2025-03-01T00:00:00Z", 12),
           merged_pr(3, "2025-02-01T00:00:00Z", 13)]

    assert picked(prs) == (2, "2025-03-01T00:00:00Z", (12,))


def test_of_equal_merge_timestamps_the_earlier_pr_is_the_newest():
    prs = [merged_pr(4, "2025-03-01T00:00:00Z", 11),
           merged_pr(2, "2025-03-01T00:00:00Z", 12)]

    assert picked(prs) == (4, "2025-03-01T00:00:00Z", (11,))


def test_a_pr_with_no_timestamp_is_never_the_newest():
    assert pr.newest_merge([merged_pr(5, ""), merged_pr(6, "", 7)]) is None


# --- pr_close_missed's four statuses --------------------------------------------------

# The clock the backstop ages a merge against: 2026-06-01T12:00:00Z.
NOW = 1780315200
HOUR_AGO = "2026-06-01T11:00:00Z"
MINUTE_AGO = "2026-06-01T11:59:00Z"
CLOSE_COMMENT = ("Closed by the orchestrator: PR #%d merged into `main` with `Closes #%d`, but"
                 " GitHub did not close this issue.")


def close_missed(seed, issue, merged_at, closing):
    """pr_close_missed on issue <issue> and its PR #(100+issue) merged into
    main at <merged_at>, its closing issues the numbers <closing>, at NOW:
    its status."""
    return pr.pr_close_missed(fake(seed), str(issue), merged_pr(100 + issue, merged_at, *closing),
                              "main", NOW)


def test_an_issue_its_pr_should_have_closed_is_closed_as_completed_with_a_comment(seed, capsys):
    seed.issue(50, "open", "orch:done")

    assert close_missed(seed, 50, HOUR_AGO, (12, 50)) == 0

    assert capsys.readouterr() == ("", "")
    assert (seed.state_of(50), seed.reason_of(50)) == ("CLOSED", "completed")
    assert seed.comments_of(50) == [CLOSE_COMMENT % (150, 50)]
    assert seed.labels_of(50) == ["orch:done"]


@pytest.mark.parametrize("closing", [(), (500, 150)], ids=["none", "substring"])
def test_a_closing_list_not_naming_the_issue_is_a_silent_skip(seed, capsys, closing):
    seed.issue(50, "open")

    assert close_missed(seed, 50, HOUR_AGO, closing) == 1

    assert capsys.readouterr() == ("", "")
    assert seed.state_of(50) == "OPEN"


def test_a_merge_timestamp_that_does_not_read_is_a_silent_skip(seed, capsys):
    seed.issue(50, "open")

    assert close_missed(seed, 50, "yesterday", (50,)) == 1

    assert capsys.readouterr() == ("", "")
    assert seed.state_of(50) == "OPEN"


def test_a_merge_inside_the_grace_period_leaves_the_issue_open_for_the_caller_to_warn(seed, capsys):
    seed.issue(50, "open")

    assert close_missed(seed, 50, MINUTE_AGO, (50,)) == 3
    # A second short of five minutes is still inside it.
    assert close_missed(seed, 50, "2026-06-01T11:55:01Z", (50,)) == 3

    assert capsys.readouterr() == ("", "")
    assert seed.state_of(50) == "OPEN"
    # Five minutes to the second is past it.
    assert close_missed(seed, 50, "2026-06-01T11:55:00Z", (50,)) == 0


def test_a_failed_close_warns_naming_the_issue_and_the_pr(seed, capsys):
    seed.issue(50, "open")
    seed.fail("adapter_issue_close", GH_502)

    assert close_missed(seed, 50, HOUR_AGO, (50,)) == 2

    assert capsys.readouterr() == (
        "", "orch: could not close issue #50 after PR #150 merged: HTTP 502: Bad Gateway\n")
    assert seed.state_of(50) == "OPEN"


# --- the tick's close, close_missed_issues (#2478) --------------------------------------


@pytest.fixture
def github(seed):
    """The repo's default branch main."""
    seed.default_branch("main\n")
    return seed


def checkout():
    """A checkout with origin on acme/widgets, main a valid branch name."""
    git = FakeGit(remotes=GITHUB_ORIGIN)
    git.seed("is_branch_name", "main", answer=True)
    return git


def merged(seed, issue, merged_at, *closing, n=None, head=None, base="main"):
    """Open orch:done issue <issue> and its PR #<n> (100+issue when None)
    from <head> (orch/<issue>-widget when None) merged into <base> at
    <merged_at>, closing <closing> (<issue> alone when none is given)."""
    n = 100 + issue if n is None else n
    seed.issue(issue, "open", "orch:done")
    seed.pr(n, "merged", "orch/%d-widget" % issue if head is None else head, base)
    seed.pr_merged(n, merged_at, *(closing or (issue,)))


def tick(seed, *issues, gh=None):
    """close_missed_issues on <issues>, the done issues not carrying
    orch:running, oldest first, as autopilot's tick calls it, against <gh>
    (the gh fake on <seed>'s store when None), at NOW: the issues it
    closed."""
    return pr.close_missed_issues(list(issues), gh=fake(seed) if gh is None else gh,
                                  git=checkout(), env={}, now=lambda: NOW)


def test_a_tick_closes_exactly_the_issues_whose_merged_pr_should_have(github, capsys):
    merged(github, 50, HOUR_AGO)
    merged(github, 51, MINUTE_AGO)
    merged(github, 52, HOUR_AGO)
    merged(github, 53, HOUR_AGO)
    merged(github, 54, HOUR_AGO, 99)
    merged(github, 55, HOUR_AGO, base="release")
    merged(github, 56, HOUR_AGO, head="orch/560-other")
    merged(github, 57, HOUR_AGO, n=157, head="orch/57-a")
    merged(github, 57, MINUTE_AGO, n=257, head="orch/57-b")
    # #52 stands for an issue carrying orch:running: the tick would not hand
    # it over, so it is left out of the list.

    closed = tick(github, "50", "51", "53", "54", "55", "56", "57")

    assert (closed, capsys.readouterr().err) == ({"50", "53"}, "")
    assert github.comments_of(50) == [CLOSE_COMMENT % (150, 50)]
    assert github.state_of(53) == "CLOSED"
    for n in (51, 52, 54, 55, 56, 57):
        assert github.state_of(n) == "OPEN"


def test_a_fork_pr_is_not_the_issues_pr(github, capsys):
    merged(github, 50, HOUR_AGO)
    github.pr_cross(150)

    closed = tick(github, "50")

    assert (closed, capsys.readouterr().err) == (
        set(), "orch: ignored 1 PR(s) from forks for the merged PRs\n")
    assert github.state_of(50) == "OPEN"


def test_a_tick_handed_no_issue_reads_nothing(github, capsys):
    # Every done issue stands for one carrying orch:running: the tick would
    # hand over none, so the list is empty.
    merged(github, 50, HOUR_AGO)
    github.fail("adapter_issue_created_at", GH_502)
    github.fail("adapter_prs_merged_closing", GH_502)

    closed = tick(github)

    assert (closed, capsys.readouterr().err) == (set(), "")
    assert github.state_of(50) == "OPEN"


def test_the_one_read_is_bounded_by_the_first_issue_handed_over(github, capsys):
    # #85, the oldest, stands for an issue carrying orch:running: the tick
    # would not hand it over, so it is left out of the list; #86's creation
    # bounds the read, so #87's
    # PR, merged after #85 was created but before #86 was, is never read,
    # while #86's, merged before #87 was created, is.
    merged(github, 85, HOUR_AGO)
    github.issue_created(85, "2026-05-29T12:00:00Z")
    merged(github, 86, "2026-05-31T00:00:00Z")
    github.issue_created(86, "2026-05-30T12:00:00Z")
    merged(github, 87, "2026-05-30T00:00:00Z")
    github.issue_created(87, "2026-05-31T12:00:00Z")

    closed = tick(github, "86", "87")

    assert (closed, capsys.readouterr().err) == ({"86"}, "")
    assert (github.state_of(86), github.state_of(87)) == ("CLOSED", "OPEN")


@pytest.mark.parametrize("failing,warning", [
    ("adapter_issue_created_at", "could not read the creation time of issue #50: HTTP 502: Bad"
                                 " Gateway"),
    ("adapter_prs_merged_closing", "could not read the merged PRs: HTTP 502: Bad Gateway"),
], ids=["created", "merged"])
def test_a_failed_read_closes_nothing_with_its_warning(github, capsys, failing, warning):
    merged(github, 50, HOUR_AGO)
    github.fail(failing, GH_502)

    closed = tick(github, "50")

    assert (closed, capsys.readouterr().err) == (
        set(), "orch: %s - no merged-PR close this tick\n" % warning)
    assert github.state_of(50) == "OPEN"


def test_a_malformed_merged_pr_line_closes_nothing_with_its_warning(github, capsys):
    merged(github, 50, HOUR_AGO)
    github.pr_cross(150, "maybe")

    closed = tick(github, "50")

    assert (closed, capsys.readouterr().err) == (
        set(), "orch: the merged PRs could not be read: a malformed line - no merged-PR"
                       " close this tick\n")


class CloseFailing(FakeGh):
    """The gh fake, whose close of issue <n> alone fails with GH_502."""

    def __init__(self, seed, n):
        super().__init__(seed.store, {}, sleep=lambda _: None)
        self.failing = n

    def issue_close(self, n, *args, **kwargs):
        if n == self.failing:
            raise GhFailed(GH_502)
        return super().issue_close(n, *args, **kwargs)


def test_a_failed_close_keeps_its_issue_while_the_others_close(github, capsys):
    for n in (50, 51, 52):
        merged(github, n, HOUR_AGO)

    closed = tick(github, "50", "51", "52", gh=CloseFailing(github, 51))

    assert (closed, capsys.readouterr().err) == (
        {"50", "52"}, "orch: could not close issue #51 after PR #151 merged: HTTP 502: Bad Gateway\n")
    assert [github.state_of(n) for n in (50, 51, 52)] == ["CLOSED", "OPEN", "CLOSED"]


# --- close_missed_finish (#2477) ------------------------------------------------------

FINISH_USAGE = "orch: usage: close_missed_finish <issue> <pr> <branch>\n"
GRACE_WARNING = ("orch: issue #%d is still open: PR #%d merged less than 5 minutes ago - GitHub"
                 " may yet close it, and no later sweep will check\n")


def finish(seed, *args, gh=None):
    """close_missed_finish <args> as side-checkout's sweep hands them on, against
    <gh> (the gh fake on <seed>'s store when None), at NOW: its exit
    code."""
    adapters = LookupAdapters.of(fake(seed) if gh is None else gh, checkout(), {})
    result = pr.close_missed_finish(list(args), adapters, env={}, now=lambda: NOW)
    return 0 if result is None else result


def test_a_finished_flow_closes_its_issue_through_its_recorded_pr(github, capsys):
    merged(github, 601, HOUR_AGO, n=701, head="orch/601-ff")
    # A newer merge from the flow's branch is not the recorded PR.
    merged(github, 601, MINUTE_AGO, n=801, head="orch/601-ff")
    # Neither the creation time nor the merged-PR listing is read.
    github.fail("adapter_issue_created_at", GH_502)
    github.fail("adapter_prs_merged_closing", GH_502)

    assert finish(github, "601", "701", "orch/601-ff") == 0

    assert capsys.readouterr() == ("", "")
    assert github.comments_of(601) == [CLOSE_COMMENT % (701, 601)]


def recorded_pr_open(seed, issue):
    """Open orch:done issue <issue> and its open PR #(100+issue) from
    orch/<issue>-widget into main."""
    seed.issue(issue, "open", "orch:done")
    seed.pr(100 + issue, "open", "orch/%d-widget" % issue, "main")


def recorded_pr_read_failing(seed):
    """Issue 617 and its PR #717 merged an hour ago, whose read fails."""
    merged(seed, 617, HOUR_AGO, n=717)
    seed.fail("adapter_pr_merged_closing", GH_502)


def recorded_pr_answer_malformed(seed):
    """Issue 617 and its PR #717 merged an hour ago, its closing answer x."""
    merged(seed, 617, HOUR_AGO, n=717)
    seed.pr_closing(717, "x")


@pytest.mark.parametrize("plant", [
    lambda seed: merged(seed, 614, HOUR_AGO, base="release"),
    lambda seed: recorded_pr_open(seed, 614),
    lambda seed: merged(seed, 614, HOUR_AGO, 99),
], ids=["another-base", "not-merged", "not-naming-the-issue"])
def test_a_recorded_pr_that_should_not_close_its_issue_closes_nothing_silently(
        github, capsys, plant):
    plant(github)

    assert finish(github, "614", "714", "orch/614-widget") == 0

    assert capsys.readouterr() == ("", "")
    assert github.state_of(614) == "OPEN"


def test_a_recorded_pr_merged_inside_the_grace_period_warns_and_leaves_the_issue_open(
        github, capsys):
    merged(github, 615, MINUTE_AGO, n=715)

    assert finish(github, "615", "715", "orch/615-widget") == 0

    assert capsys.readouterr() == ("", GRACE_WARNING % (615, 715))
    assert github.state_of(615) == "OPEN"


def test_a_recorded_fork_pr_is_dropped_and_closes_nothing(github, capsys):
    merged(github, 616, HOUR_AGO, n=716)
    github.pr_cross(716)

    assert finish(github, "616", "716", "orch/616-widget") == 0

    assert capsys.readouterr() == ("", "orch: ignored 1 PR(s) from forks for #616\n")
    assert github.state_of(616) == "OPEN"


@pytest.mark.parametrize("plant,warning", [
    (recorded_pr_read_failing, "could not read PR #717: HTTP 502: Bad Gateway"),
    (lambda seed: seed.issue(617, "open", "orch:done"),
     "could not read PR #717: GraphQL: Could not resolve to a PullRequest with the number of"
     " 717. (repository.pullRequest)"),
    (recorded_pr_answer_malformed, "PR #717 could not be read: a malformed line"),
], ids=["failed", "missing", "malformed"])
def test_a_failed_recorded_pr_read_warns_closes_nothing_and_exits_0(
        github, capsys, plant, warning):
    plant(github)

    assert finish(github, "617", "717", "orch/617-widget") == 0

    assert capsys.readouterr() == (
        "", "orch: %s - no merged-PR close for issue #617\n" % warning)
    assert github.state_of(617) == "OPEN"


def test_a_flow_less_checkout_closes_its_issue_through_the_newest_merge_from_its_branch(
        github, capsys):
    merged(github, 602, "2026-06-01T10:00:00Z", n=702, head="quick/602-fq")
    merged(github, 602, HOUR_AGO, n=802, head="quick/602-fq")
    # Newer still, but from another branch.
    merged(github, 602, "2026-06-01T11:30:00Z", n=902, head="quick/602-other")

    assert finish(github, "602", "", "quick/602-fq") == 0

    assert capsys.readouterr() == ("", "")
    assert github.comments_of(602) == [CLOSE_COMMENT % (802, 602)]


def test_a_flow_less_checkout_never_closes_through_a_branch_extending_its_own(github, capsys):
    merged(github, 604, HOUR_AGO, n=704, head="quick/604-fq")
    # Newer, and from a branch whose name starts with the checkout's own.
    merged(github, 604, "2026-06-01T11:30:00Z", n=804, head="quick/604-fq-2")

    assert finish(github, "604", "", "quick/604-fq") == 0

    assert capsys.readouterr() == ("", "")
    assert github.comments_of(604) == [CLOSE_COMMENT % (704, 604)]


def test_a_merge_inside_the_grace_period_warns_and_leaves_the_issue_open(github, capsys):
    merged(github, 603, MINUTE_AGO, n=703, head="quick/603-fg")

    assert finish(github, "603", "", "quick/603-fg") == 0

    assert capsys.readouterr() == ("", GRACE_WARNING % (603, 703))
    assert github.state_of(603) == "OPEN"


def test_a_closing_list_not_naming_the_issue_closes_nothing_silently(github, capsys):
    merged(github, 609, HOUR_AGO, 99, n=709, head="quick/609-fn")

    assert finish(github, "609", "", "quick/609-fn") == 0

    assert capsys.readouterr() == ("", "")
    assert github.state_of(609) == "OPEN"


def test_a_failed_close_warns_and_still_exits_0(github, capsys):
    merged(github, 607, HOUR_AGO, n=707, head="quick/607-fc")
    github.fail("adapter_issue_close", GH_502)

    assert finish(github, "607", "707", "quick/607-fc") == 0

    assert capsys.readouterr() == (
        "", "orch: could not close issue #607 after PR #707 merged: HTTP 502: Bad Gateway\n")


@pytest.mark.parametrize("failing,warning", [
    ("adapter_issue_created_at", "could not read the creation time of issue #612: HTTP 502: Bad"
                                 " Gateway"),
    ("adapter_prs_merged_closing", "could not read the merged PRs: HTTP 502: Bad Gateway"),
], ids=["created", "merged"])
def test_a_failed_read_warns_closes_nothing_and_exits_0(github, capsys, failing, warning):
    merged(github, 612, HOUR_AGO, n=712, head="quick/612-fk")
    github.fail(failing, GH_502)

    assert finish(github, "612", "", "quick/612-fk") == 0

    assert capsys.readouterr() == (
        "", "orch: %s - no merged-PR close for issue #612\n" % warning)
    assert github.state_of(612) == "OPEN"


@pytest.mark.parametrize("args", [("612", ""), ("x", "", "quick/612-a")],
                         ids=["too-few", "bad-issue"])
def test_close_missed_finish_dies_with_its_usage_line_on_bad_arguments(github, capsys, args):
    assert died_of(capsys, lambda: finish(github, *args)) == (1, "", FINISH_USAGE)
