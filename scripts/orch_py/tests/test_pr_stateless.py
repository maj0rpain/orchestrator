"""The pr noun's entry, run in-process in a FakeGit checkout under tmp_path
against the gh fake on a tmp_path store - the cases of the bash pr sections
for the verbs that need no flow state: `pr release`, `pr comment`, `pr
comments`, `pr fetch`, `pr update` and `pr read`, each usage line, and fork PRs
(#1977) and no repo (#3050) across the verbs that list the branch's PRs. The
cases of orch.pr's departures from bash have no bash original: `pr update`
holding a body's whole leading run of issue lines, where bash compared the
first line alone, a body file that cannot be read, `pr release` bounded by the
last release PR, and a listing cut at its limit.
release, comment, comments, fetch and update for a handed checkout read from
another repository's directory run on a real repository."""
from __future__ import annotations

import os

import pytest

from conftest import (CLAUDE, GH_502, GITHUB_ORIGIN, PR_LIMIT_WARNING, CountingGh, comments_answer,
                      fake, git_repo, orch_pr, outcome, run_git, snapshot, unreadable)
from orch import pr
from orch.batch_pr import batch_body
from orch.cli import run_context
from orch.common import read_raw
from orch.gh import OPEN_PR_BODY_LISTING, Unparsed
from orch.gh_fake import FakeGh
from orch.git import Git
from orch.git_fake import FakeGit
from orch.merge_approval import QueuedPr
from orch.repo import REPO_REMEDY, RepoPin

BRANCH = "orch/12-foo"
# The opening of every PR-body refusal.
BODY_REFUSED = "orch: the PR body does not meet the PR-writing standard - no PR was opened: "


def checkout_git(root, branch=BRANCH, base=None, origin=True):
    """The checkout's git adapter: its toplevel <root>, on <branch> (a
    detached HEAD when None), with <base> as its orchestrator.base setting
    when given, main a branch name, and origin pointing at acme/widgets
    unless <origin> is False."""
    git = FakeGit(GITHUB_ORIGIN if origin else {}, toplevel=str(root),
                  local_config={"orchestrator.base": base} if base else None)
    if branch is not None:
        git.seed("current_branch", answer=branch)
    git.seed("is_branch_name", "main", answer=True)
    return git


# --- pr release --------------------------------------------------------------------


@pytest.fixture
def release_body(tmp_path):
    """A release PR body meeting its standard: a ## Summary and some
    detail."""
    path = tmp_path / "release.md"
    path.write_text("## Summary\n\nShips the uat project.\n\nSome detail.\n")
    return str(path)


def test_release_reads_the_default_branch_once_with_no_base_set(root, seed, capsys,
                                                                release_body):
    seed.default_branch("main")
    git = checkout_git(root)
    gh = CountingGh(seed.store, CLAUDE, pin=RepoPin(CLAUDE, git), sleep=lambda _: None)

    assert orch_pr(seed, git, "release", "Release", release_body, env=CLAUDE, gh=gh) == 1
    assert capsys.readouterr() == ("", "orch: the base branch is the default branch (main) - "
                                       "there is nothing to release; set another with base set\n")
    assert gh.default_asks == ["acme/widgets"]


def test_release_from_another_directory_releases_the_handed_checkout_s_base(
        root, seed, capsys, release_body, elsewhere):
    # The process's repository sets no base, so its base would be main, the
    # default branch, and there would be nothing to release.
    git_repo(root, origin=GITHUB_ORIGIN).config_set("local", "orchestrator.base", "uat")
    seed.default_branch("main")
    seed.next_pr(70)

    assert outcome(capsys, lambda: pr.run(
        ["release", "--force", "Release", release_body], run_context(Git(), CLAUDE, str(root)),
        gh=fake(seed))) == (0, "70\n", "")
    assert (seed.pr_head_of(70), seed.pr_base_of(70)) == ("uat", "main")


@pytest.fixture
def summaryless(tmp_path):
    """A body with no ## Summary heading, though it has an ## Evidence."""
    path = tmp_path / "summaryless.md"
    path.write_text("Ships the uat project.\n\n## Evidence\n\nmake test - pass\n")
    return str(path)


@pytest.fixture
def released(root, seed):
    """A checkout whose base setting is uat, main its default branch; issues
    #5, #6, #7 and #9 open, #3 and #8 closed, #62 an open pull request: the
    checkout's git adapter."""
    seed.default_branch("main")
    for n in (5, 6, 7, 9):
        seed.issue(n, "open")
    for n in (3, 8):
        seed.issue(n, "closed")
    seed.issue(62, "open")
    seed.pull(62)
    return checkout_git(root, base="uat")


def merged(seed, n, body, base="uat"):
    """PR #n merged from topic into <base>, its body <body>."""
    seed.pr(n, "merged", "topic", base)
    seed.pr_body(n, body)


@pytest.mark.parametrize("operation, message", [
    ("adapter_prs_open", "gh could not list the open PRs from uat into main"),
    ("adapter_prs_merged_bodies", "gh could not list the PRs merged into uat"),
])
def test_release_dies_on_a_failed_pr_listing(seed, capsys, released, release_body,
                                             operation, message):
    seed.pr(57, "closed", "uat", "main")
    seed.fail(operation, GH_502)

    assert orch_pr(seed, released, "release", "Release", release_body, env=CLAUDE) == 1
    assert capsys.readouterr() == ("", "orch: %s: HTTP 502: Bad Gateway\n" % message)


NOTHING_TO_CLOSE = ("orch: nothing to close: no PR merged into uat refers to a still-open issue"
                    " - pass --force to release anyway\n")


def test_release_with_no_still_open_issue_referred_to_has_nothing_to_close(
        seed, capsys, released, release_body):
    # #3 is closed, #61 refers to nothing, and #66 merged into main, not uat.
    merged(seed, 60, "Refs #3")
    merged(seed, 61, "No references here.")
    merged(seed, 66, "Closes #5", base="main")

    assert orch_pr(seed, released, "release", "Release", release_body, env=CLAUDE) == 1
    assert capsys.readouterr() == ("", NOTHING_TO_CLOSE)
    assert seed.pr_numbers() == [60, 61, 66]


def test_release_force_opens_with_nothing_to_close_and_the_caller_s_body_alone(
        seed, capsys, released, release_body):
    merged(seed, 60, "Refs #3")
    seed.next_pr(70)

    assert orch_pr(seed, released, "release", "--force", "Release", release_body, env=CLAUDE) == 0
    assert capsys.readouterr() == ("70\n", "")
    assert seed.pr_body_of(70) == read_raw(release_body)


@pytest.fixture
def referring(seed):
    """PRs merged into uat referring to issues every way: every keyword, in
    any case, anywhere in the body; #5 twice, #8 already closed; other
    closing forms (fix, closed) are prose, and #62 is a PR, not an issue."""
    merged(seed, 62, "Refs #5\n\nImplements it.")
    merged(seed, 63, "Summary first.\n\nThis closes #6 and FIXES #7.")
    merged(seed, 64, "resolves #9\nAlso Refs #5, and Closes #8.\nIt prefixes #4 with nothing.")
    merged(seed, 65, "A quick fix #12, closed #13. Refs #62, an open PR.")


def test_release_closes_every_still_open_issue_referred_to_above_the_caller_s_body(
        seed, capsys, released, release_body, referring):
    seed.next_pr(71)
    # Neither a state read per reference nor the listing of every open issue is
    # made: both failing changes nothing.
    seed.fail("adapter_issue_state", GH_502)
    seed.fail("adapter_issues_open_titles", GH_502)

    assert orch_pr(seed, released, "release", "Release uat", release_body, env=CLAUDE) == 0
    assert capsys.readouterr() == ("71\n", "")
    assert seed.pr_body_of(71) == (
        "Closes #5\nCloses #6\nCloses #7\nCloses #9\n\n"
        "## Summary\n\nShips the uat project.\n\nSome detail.\n")
    assert (seed.pr_head_of(71), seed.pr_base_of(71), seed.pr_title_of(71),
            seed.draft_of(71)) == ("uat", "main", "Release uat", False)


def test_release_closes_no_issue_that_only_a_title_in_a_merged_batch_pr_names(
        seed, capsys, released, release_body):
    held = QueuedPr(issue=5, number=12, title="Undo what closes #6", branch=BRANCH, base="uat",
                    head="a" * 40, human=False, busy=False, syncing=False)
    merged(seed, 60, batch_body("this-host", "uat", "b" * 40, [held], closes=False))
    seed.next_pr(71)

    assert orch_pr(seed, released, "release", "Release", release_body, env=CLAUDE) == 0
    assert capsys.readouterr() == ("71\n", "")
    assert seed.pr_body_of(71) == "Closes #5\n\n" + read_raw(release_body)


def test_a_failed_release_pr_open_dies_naming_both_branches_opening_nothing(
        seed, capsys, released, release_body, referring):
    seed.fail("adapter_pr_create", GH_502)

    assert orch_pr(seed, released, "release", "Release", release_body, env=CLAUDE) == 1
    assert capsys.readouterr() == (
        "", "orch: gh could not open the release PR from uat into main: HTTP 502: Bad Gateway\n")
    assert seed.pr_numbers() == [62, 63, 64, 65]


@pytest.mark.parametrize("force", [(), ("--force",)], ids=["plain", "force"])
def test_a_failed_read_of_the_referenced_issues_dies_before_any_release_pr_opens(
        seed, capsys, released, release_body, referring, force):
    seed.fail("adapter_issues_state_labels", GH_502)

    assert orch_pr(seed, released, "release", *force, "Release", release_body, env=CLAUDE) == 1
    assert capsys.readouterr() == (
        "", "orch: gh could not read the state of the referenced issues: HTTP 502: Bad Gateway\n")
    assert seed.pr_numbers() == [62, 63, 64, 65]


@pytest.mark.parametrize("force", [(), ("--force",)], ids=["plain", "force"])
def test_release_refuses_a_body_without_a_summary(seed, capsys, released,
                                                  summaryless, referring, force):
    assert orch_pr(seed, released, "release", *force, "Release", summaryless, env=CLAUDE) == 1
    assert capsys.readouterr() == ("", BODY_REFUSED + "no ## Summary heading\n")
    assert seed.pr_numbers() == [62, 63, 64, 65]


def test_release_needs_a_summary_alone(seed, tmp_path, capsys, released, referring):
    body = tmp_path / "summary-only.md"
    body.write_text("## Summary\n\nShips the uat project.\n")
    seed.next_pr(72)

    assert orch_pr(seed, released, "release", "Release", str(body), env=CLAUDE) == 0
    assert capsys.readouterr() == ("72\n", "")


def test_release_drops_a_reference_to_a_number_the_repo_has_no_issue_for(
        seed, capsys, released, release_body):
    merged(seed, 80, "Refs #99\nCloses #5")
    seed.next_pr(74)

    assert orch_pr(seed, released, "release", "Release", release_body, env=CLAUDE) == 0
    assert seed.pr_body_of(74).startswith("Closes #5\n\n## Summary")
    seed.pr(74, "closed", "uat", "main")
    seed.pr_body(80, "Refs #99")
    capsys.readouterr()

    assert orch_pr(seed, released, "release", "Release", release_body, env=CLAUDE) == 1
    assert capsys.readouterr() == ("", NOTHING_TO_CLOSE)


def test_release_with_no_reference_reads_no_issue(seed, capsys, released, release_body):
    merged(seed, 80, "No references here.")
    seed.fail("adapter_issues_state_labels", GH_502)
    seed.next_pr(75)

    assert orch_pr(seed, released, "release", "Release", release_body, env=CLAUDE) == 1
    assert capsys.readouterr() == ("", NOTHING_TO_CLOSE)
    assert orch_pr(seed, released, "release", "--force", "Release", release_body, env=CLAUDE) == 0
    assert capsys.readouterr() == ("75\n", "")


@pytest.mark.parametrize("argv, message", [
    (("Release",), "usage: orch.sh pr release [--force] <title> <body-file>"),
    (("Release", "/nonexistent/body.md"), "body file not found: /nonexistent/body.md"),
])
def test_release_refuses_bad_arguments_before_any_read(seed, capsys, released, argv,
                                                       message):
    seed.offline()

    assert orch_pr(seed, released, "release", *argv, env=CLAUDE) == 1
    assert capsys.readouterr() == ("", "orch: %s\n" % message)


def test_release_refuses_an_empty_title(seed, capsys, released, release_body):
    seed.offline()

    assert orch_pr(seed, released, "release", "", release_body, env=CLAUDE) == 1
    assert capsys.readouterr() == ("", "orch: the title is empty\n")


def test_release_past_a_fork_s_release_pr_saying_it_was_ignored(seed, capsys,
                                                                released, release_body):
    seed.pr(57, "open", "uat", "main")
    seed.pr_cross(57, "maybe")

    assert orch_pr(seed, released, "release", "--force", "Release", release_body, env=CLAUDE) == 1
    assert capsys.readouterr() == (
        "", "orch: the open PRs from uat into main could not be read\n")
    seed.pr_cross(57)
    seed.next_pr(70)

    assert orch_pr(seed, released, "release", "--force", "Release", release_body, env=CLAUDE) == 0
    assert capsys.readouterr() == ("70\n", "orch: ignored 1 PR(s) from forks for uat\n")
    # #57 afresh, same-repo: no fork PR is left to ignore.
    seed.pr(57, "open", "uat", "main")

    assert orch_pr(seed, released, "release", "--force", "Release", release_body, env=CLAUDE) == 1
    assert capsys.readouterr() == (
        "", "orch: a release PR from uat into main is already open: #70\n")
    assert seed.pr_numbers() == [57, 70]


# The last release PR's opening, and times either side of it.
OPENED = "2026-02-01T00:00:00Z"
BEFORE = "2026-01-10T00:00:00Z"
AFTER = "2026-02-05T00:00:00Z"


def merged_at(seed, n, body, at, base="uat"):
    """PR #n merged from topic into <base> at the UTC timestamp <at>, its
    body <body>."""
    merged(seed, n, body, base)
    seed.pr_merged(n, at)


def release_pr(seed, n, opened, state="merged", head="uat", base="main"):
    """PR #n from <head> into <base> in <state>, opened at the UTC timestamp
    <opened>: an earlier release PR, with the defaults."""
    seed.pr(n, state, head, base)
    seed.pr_created(n, opened)


def nothing_since(n):
    """The nothing-to-close refusal bounded by release PR #<n>."""
    return ("orch: nothing to close: no PR merged into uat since release PR #%d was opened"
            " refers to a still-open issue - pass --force to release anyway\n" % n)


def test_release_closes_only_what_merged_since_the_last_release_pr_was_opened(
        seed, capsys, released, release_body):
    # #7 was referred to before the last release, and since reopened.
    merged_at(seed, 60, "Refs #7", BEFORE)
    release_pr(seed, 61, OPENED)
    merged_at(seed, 63, "Refs #5", AFTER)
    seed.next_pr(70)

    assert orch_pr(seed, released, "release", "Release", release_body, env=CLAUDE) == 0
    assert capsys.readouterr() == ("70\n", "")
    assert seed.pr_body_of(70) == "Closes #5\n\n" + read_raw(release_body)


def test_release_with_nothing_merged_since_the_last_release_refuses_naming_it(
        seed, capsys, released, release_body):
    merged_at(seed, 60, "Refs #7", BEFORE)
    release_pr(seed, 61, OPENED)
    seed.next_pr(70)

    assert orch_pr(seed, released, "release", "Release", release_body, env=CLAUDE) == 1
    assert capsys.readouterr() == ("", nothing_since(61))
    assert orch_pr(seed, released, "release", "--force", "Release", release_body, env=CLAUDE) == 0
    assert capsys.readouterr() == ("70\n", "")
    assert seed.pr_body_of(70) == read_raw(release_body)


@pytest.mark.parametrize("at", ["2026-02-02T00:00:00Z", OPENED],
                         ids=["while-the-release-pr-was-open", "at-its-opening"])
def test_release_closes_what_merged_once_the_last_release_pr_was_opened(
        seed, capsys, released, release_body, at):
    release_pr(seed, 61, OPENED)
    seed.pr_merged(61, "2026-02-03T00:00:00Z")
    merged_at(seed, 63, "Refs #5", at)
    seed.next_pr(70)

    assert orch_pr(seed, released, "release", "Release", release_body, env=CLAUDE) == 0
    assert seed.pr_body_of(70).startswith("Closes #5\n\n## Summary")


def test_release_past_a_release_pr_closed_without_merging(seed, capsys, released,
                                                          release_body):
    merged_at(seed, 60, "Refs #7", BEFORE)
    release_pr(seed, 61, OPENED, state="closed")
    seed.next_pr(70)

    assert orch_pr(seed, released, "release", "Release", release_body, env=CLAUDE) == 0
    assert capsys.readouterr() == ("70\n", "")
    assert seed.pr_body_of(70).startswith("Closes #7\n\n## Summary")


def test_release_past_a_fork_s_merged_release_pr_saying_it_was_ignored(
        seed, capsys, released, release_body):
    merged_at(seed, 60, "Refs #7", BEFORE)
    release_pr(seed, 61, OPENED)
    seed.pr_cross(61)
    seed.next_pr(70)

    assert orch_pr(seed, released, "release", "Release", release_body, env=CLAUDE) == 0
    assert capsys.readouterr() == (
        "70\n", "orch: ignored 1 PR(s) from forks for uat into main\n")
    assert seed.pr_body_of(70).startswith("Closes #7\n\n## Summary")


def test_release_past_merged_prs_between_other_branches(seed, capsys, released,
                                                       release_body):
    merged_at(seed, 60, "Refs #7", BEFORE)
    release_pr(seed, 61, OPENED, head="topic")
    release_pr(seed, 63, OPENED, base="next")
    seed.next_pr(70)

    assert orch_pr(seed, released, "release", "Release", release_body, env=CLAUDE) == 0
    assert seed.pr_body_of(70).startswith("Closes #7\n\n## Summary")


def test_release_is_bounded_by_the_newest_opened_of_two_release_prs(
        seed, capsys, released, release_body):
    # #61 opened last though numbered first; #64 is listed first.
    release_pr(seed, 61, "2026-03-01T00:00:00Z")
    release_pr(seed, 64, OPENED)
    merged_at(seed, 60, "Refs #7", "2026-02-15T00:00:00Z")
    merged_at(seed, 63, "Refs #5", "2026-03-05T00:00:00Z")
    seed.next_pr(70)

    assert orch_pr(seed, released, "release", "Release", release_body, env=CLAUDE) == 0
    assert seed.pr_body_of(70).startswith("Closes #5\n\n## Summary")


@pytest.mark.parametrize("operation, message", [
    ("adapter_prs_merged_created", "gh could not list the merged PRs from uat into main"),
    ("adapter_prs_merged_bodies", "gh could not list the PRs merged into uat"),
], ids=["earlier-release-prs", "bounded-merged-bodies"])
@pytest.mark.parametrize("force", [(), ("--force",)], ids=["plain", "force"])
def test_release_since_an_earlier_release_dies_on_a_failed_merged_pr_read(
        seed, capsys, released, release_body, referring, force, operation, message):
    release_pr(seed, 61, BEFORE)
    seed.fail(operation, GH_502)

    assert orch_pr(seed, released, "release", *force, "Release", release_body, env=CLAUDE) == 1
    assert capsys.readouterr() == ("", "orch: %s: HTTP 502: Bad Gateway\n" % message)
    assert seed.pr_numbers() == [61, 62, 63, 64, 65]


@pytest.mark.parametrize("force", [(), ("--force",)], ids=["plain", "force"])
def test_release_dies_on_earlier_release_prs_that_do_not_parse(
        seed, capsys, released, release_body, referring, force):
    release_pr(seed, 61, BEFORE)
    seed.pr_cross(61, "maybe")

    assert orch_pr(seed, released, "release", *force, "Release", release_body, env=CLAUDE) == 1
    assert capsys.readouterr() == (
        "", "orch: the merged PRs from uat into main could not be read\n")
    assert seed.pr_numbers() == [61, 62, 63, 64, 65]


class UnparsedMergedBodies(FakeGh):
    """The fake, but answering merged PRs' bodies that do not parse."""

    def prs_merged_bodies(self, base, since):
        raise Unparsed("not a JSON string")


@pytest.mark.parametrize("force", [(), ("--force",)], ids=["plain", "force"])
def test_release_dies_on_merged_bodies_that_do_not_parse(
        seed, capsys, released, release_body, referring, force):
    gh = UnparsedMergedBodies(seed.store, CLAUDE)

    assert orch_pr(seed, released, "release", *force, "Release", release_body, env=CLAUDE,
                   gh=gh) == 1
    assert capsys.readouterr() == ("", "orch: the PRs merged into uat could not be read\n")
    assert seed.pr_numbers() == [62, 63, 64, 65]


def limited(limit):
    """CLAUDE's environment with the issue-list limit <limit>."""
    return dict(CLAUDE, ORCH_ISSUE_LIST_LIMIT="%d" % limit)


def test_release_on_cut_merged_bodies_closes_what_the_kept_ones_refer_to_and_warns(
        seed, capsys, released, release_body):
    merged(seed, 60, "Refs #5")
    merged(seed, 61, "Refs #6")
    merged(seed, 63, "Refs #7")
    seed.next_pr(70)

    assert orch_pr(seed, released, "release", "Release", release_body, env=limited(2)) == 0
    assert capsys.readouterr() == ("70\n", PR_LIMIT_WARNING % ("the PRs merged into uat", 2))
    assert seed.pr_body_of(70) == "Closes #6\nCloses #7\n\n" + read_raw(release_body)


def test_release_with_every_reference_past_the_merged_bodies_cut_has_nothing_to_close(
        seed, capsys, released, release_body):
    merged(seed, 60, "Refs #5")
    merged(seed, 61, "No references here.")
    merged(seed, 63, "None here either.")
    seed.next_pr(70)
    warning = PR_LIMIT_WARNING % ("the PRs merged into uat", 2)

    assert orch_pr(seed, released, "release", "Release", release_body, env=limited(2)) == 1
    assert capsys.readouterr() == ("", warning + NOTHING_TO_CLOSE)
    assert seed.pr_numbers() == [60, 61, 63]
    assert orch_pr(seed, released, "release", "--force", "Release", release_body,
                   env=limited(2)) == 0
    assert capsys.readouterr() == ("70\n", warning)
    assert seed.pr_body_of(70) == read_raw(release_body)


def test_release_with_the_open_release_pr_past_the_cut_warns_and_fails_the_create(
        seed, capsys, released, release_body):
    for n in (57, 58, 59):
        seed.pr(n, "open", "uat", "main")
    seed.pr_cross(58)
    seed.pr_cross(59)
    merged(seed, 60, "Refs #5")

    assert orch_pr(seed, released, "release", "Release", release_body, env=limited(2)) == 1
    out, err = capsys.readouterr()
    assert (out, err.startswith(
        PR_LIMIT_WARNING % ("the open PRs from uat into main", 2)
        + "orch: ignored 2 PR(s) from forks for uat\n"
        "orch: gh could not open the release PR from uat into main: a pull request for branch"
        ' "uat" into branch "main" already exists:')) == ("", True)
    assert seed.pr_numbers() == [57, 58, 59, 60]


def test_release_with_the_last_release_pr_past_the_cut_warns_and_reads_every_merged_body(
        seed, capsys, released, release_body):
    merged_at(seed, 60, "Refs #7", BEFORE)
    for n in (61, 64, 65, 66):
        release_pr(seed, n, OPENED)
    for n in (64, 65, 66):
        seed.pr_cross(n)
    merged_at(seed, 63, "Refs #5", AFTER)
    seed.next_pr(70)

    assert orch_pr(seed, released, "release", "Release", release_body, env=limited(3)) == 0
    assert capsys.readouterr() == (
        "70\n", PR_LIMIT_WARNING % ("the merged PRs from uat into main", 3)
        + "orch: ignored 3 PR(s) from forks for uat into main\n")
    assert seed.pr_body_of(70) == "Closes #5\nCloses #7\n\n" + read_raw(release_body)


# --- pr comment and pr comments ------------------------------------------------------

QUICK = "quick/12-foo"


@pytest.fixture
def note(tmp_path):
    """A comment body to post: a review pass's declines."""
    path = tmp_path / "note.md"
    path.write_text("## Review\n\n- `a.sh:3` - declined: out of scope.\n")
    return str(path)


@pytest.fixture
def others(seed):
    """Open PRs that are not quick/12-foo's: one from another branch, and a
    closed one from quick/12-foo."""
    seed.pr(50, "open", "quick/99-other", "main")
    seed.pr(51, "closed", QUICK, "main")


def test_comment_with_no_open_pr_exits_1_posting_nothing(root, seed, capsys, note,
                                                        others):
    assert orch_pr(seed, checkout_git(root, QUICK), "comment", note, env=CLAUDE) == 1
    assert capsys.readouterr() == ("", "")
    assert seed.pr_comments_of(50) + seed.pr_comments_of(51) == []


def test_comment_posts_the_file_on_the_branch_s_open_pr_printing_its_number(
        root, seed, capsys, note, others):
    seed.pr(57, "open", QUICK, "main")

    assert orch_pr(seed, checkout_git(root, QUICK), "comment", note, env=CLAUDE) == 0
    assert capsys.readouterr() == ("57\n", "")
    assert seed.pr_comments_of(57) == [read_raw(note)]


@pytest.mark.parametrize("operation, line", [
    ("adapter_prs_open",
     "gh could not list the open PRs from quick/12-foo: HTTP 502: Bad Gateway"),
    ("adapter_pr_comment", "gh could not comment on PR #57: HTTP 502: Bad Gateway"),
])
def test_comment_exits_2_when_github_cannot_be_read_or_the_post_fails(
        root, seed, capsys, note, operation, line):
    seed.pr(57, "open", QUICK, "main")
    seed.fail(operation, GH_502)

    assert orch_pr(seed, checkout_git(root, QUICK), "comment", note) == 2
    assert capsys.readouterr() == ("", "orch: %s\n" % line)
    assert seed.pr_comments_of(57) == []


@pytest.mark.parametrize("verb, argv, branch, line", [
    ("comment", (), QUICK, "usage: orch.sh pr comment <file>"),
    ("comments", ("a", "b"), QUICK, "usage: orch.sh pr comments <file>"),
    ("comments", ("{file}",), None, "not on a branch (detached HEAD)"),
])
def test_comment_and_comments_refusals_exit_2_without_calling_gh(
        root, seed, tmp_path, capsys, verb, argv, branch, line):
    seed.offline()
    path = tmp_path / "f.md"
    path.write_text("seeded\n")
    args = [arg.format(file=str(path)) for arg in argv]

    assert orch_pr(seed, checkout_git(root, branch), verb, *args) == 2
    assert capsys.readouterr() == ("", "orch: %s\n" % line)
    assert path.read_text() == "seeded\n"


def test_comment_refuses_a_missing_body_file_with_2(root, seed, capsys):
    seed.offline()

    assert orch_pr(seed, checkout_git(root, QUICK), "comment", "/nonexistent/body.md") == 2
    assert capsys.readouterr() == ("", "orch: body file not found: /nonexistent/body.md\n")


def test_comment_of_a_body_file_that_cannot_be_read_dies_with_2_before_any_github_call(
        root, seed, capsys, note, monkeypatch):
    seed.offline()
    unreadable(monkeypatch, note)

    assert orch_pr(seed, checkout_git(root, QUICK), "comment", note) == 2
    assert capsys.readouterr() == ("", "orch: could not read %s\n" % note)


def test_comment_posts_the_files_bytes_unchanged(root, seed, tmp_path):
    seed.pr(57, "open", QUICK, "main")
    path = tmp_path / "note.md"
    path.write_bytes(b"caf\xe9 line\r\nnext\n\n")

    assert orch_pr(seed, checkout_git(root, QUICK), "comment", str(path)) == 0
    assert [c.encode("utf-8", "surrogateescape") for c in seed.pr_comments_of(57)] == [
        b"caf\xe9 line\r\nnext\n\n"]


@pytest.fixture
def pr_comments(tmp_path):
    """The file pr comments writes, seeded with known content."""
    path = tmp_path / "out" / "comments.md"
    path.parent.mkdir()
    path.write_text("known content\n")
    return path


def test_comments_with_no_open_pr_exits_1_writing_nothing(root, seed, capsys, pr_comments):
    seed.pr(56, "open", "quick/99-other", "main")
    seed.pr_comment(56, "pat", "2026-10-01T09:00:00Z", "Not this one.")

    assert orch_pr(seed, checkout_git(root, QUICK), "comments", str(pr_comments), env=CLAUDE) == 1
    assert capsys.readouterr() == ("", "")
    assert pr_comments.read_text() == "known content\n"


def test_comments_of_a_pr_with_none_leaves_an_empty_file(root, seed, capsys, pr_comments):
    seed.pr(57, "open", QUICK, "main")

    assert orch_pr(seed, checkout_git(root, QUICK), "comments", str(pr_comments)) == 0
    assert capsys.readouterr() == ("", "")
    assert pr_comments.read_text() == ""


def test_comments_writes_the_trusted_comments_in_issue_comments_format(
        root, seed, capsys, pr_comments):
    seed.pr(57, "open", QUICK, "main")
    seed.pr_comment(57, "pat", "2026-10-01T09:00:00Z",
                    "## Review\n\n- `a.sh:3` - unused helper - declined: out of scope.\n\n"
                    "## Host fallbacks\n\nNone.")
    seed.pr_comment(57, "bot", "2026-10-02T10:00:00Z", "LGTM")
    seed.pr_comment(57, "rando", "2026-10-03T09:00:00Z", "Stranger note.", "NONE")

    assert orch_pr(seed, checkout_git(root, QUICK), "comments", str(pr_comments), env=CLAUDE) == 0
    assert capsys.readouterr() == (
        "", "orch: ignored 1 comment(s) from untrusted authors on #57\n")
    assert pr_comments.read_text() == (
        "<!-- comment @pat 2026-10-01T09:00:00Z -->\n## Review\n\n"
        "- `a.sh:3` - unused helper - declined: out of scope.\n\n## Host fallbacks\n\nNone.\n\n"
        "<!-- comment @bot 2026-10-02T10:00:00Z -->\nLGTM\n")


@pytest.mark.parametrize("fail, lag, line", [
    (("adapter_prs_open", GH_502), None,
     "gh could not list the open PRs from quick/12-foo: HTTP 502: Bad Gateway"),
    (("adapter_pr_comments", GH_502), None,
     "gh could not read the comments of PR #57: HTTP 502: Bad Gateway"),
    (None, '{"comments": 3}',
     "could not read the comments of PR #57: its comments did not parse"),
    (None, comments_answer("Fine.", 5),
     "could not read the comments of PR #57: its comments did not parse"),
], ids=["listing failed", "comments failed", "comments unparsed", "a body no text"])
def test_comments_exits_2_when_github_cannot_be_read_leaving_the_file(
        root, seed, capsys, pr_comments, fail, lag, line):
    seed.pr(57, "open", QUICK, "main")
    if fail:
        seed.fail(*fail)
    if lag:
        seed.lag("adapter_pr_comments", 1, lag)
    git = checkout_git(root, QUICK)

    assert orch_pr(seed, git, "comments", str(pr_comments)) == 2
    assert capsys.readouterr() == ("", "orch: %s\n" % line)
    assert pr_comments.read_text() == "known content\n"


# --- pr fetch and pr update ----------------------------------------------------------


@pytest.fixture
def fetched(tmp_path):
    """The path pr fetch writes, in a directory of its own, not there yet."""
    (tmp_path / "fetched").mkdir()
    return tmp_path / "fetched" / "body.md"


@pytest.fixture
def new_body(tmp_path):
    """A corrected body opening with #12's Closes line."""
    path = tmp_path / "new.md"
    path.write_text("Closes #12\n\nAdds nothing new.\n")
    return path


@pytest.fixture
def mine(seed):
    """#57, orch/12-foo's open PR, opening with Closes #12, beside #56, the
    open PR of another branch."""
    seed.pr(56, "open", "orch/99-other", "main")
    seed.pr_body(56, "Closes #99")
    seed.pr(57, "open", BRANCH, "main")
    seed.pr_body(57, "Closes #12\n\nAdds `quote_meta`, needed for meta#ts.\n")


@pytest.mark.parametrize("verb, path, said", [
    ("comment", "note", "57\n"), ("comments", "pr_comments", ""), ("fetch", "fetched", ""),
    ("update", "new_body", ""),
])
def test_a_verb_from_another_directory_works_on_the_handed_checkout_s_open_pr(
        root, seed, capsys, request, mine, elsewhere, verb, path, said):
    # The process's repository is on an unborn branch with no open PR.
    git_repo(root, origin=GITHUB_ORIGIN)
    run_git(root, "checkout", "-qb", BRANCH)

    assert outcome(capsys, lambda: pr.run(
        [verb, str(request.getfixturevalue(path))], run_context(Git(), CLAUDE, str(root)),
        gh=fake(seed))) == (0, said, "")


@pytest.mark.parametrize("verb, path", [("fetch", "fetched"), ("update", "new_body")])
def test_fetch_and_update_with_no_open_pr_exit_1_saying_so(root, seed, capsys, request,
                                                          verb, path):
    seed.pr(56, "open", "orch/99-other", "main")

    assert orch_pr(seed, checkout_git(root), verb, str(request.getfixturevalue(path)),
                   env=CLAUDE) == 1
    assert capsys.readouterr() == ("", "orch: no open PR for branch orch/12-foo\n")


def test_fetch_writes_the_branch_s_open_pr_s_body(root, seed, capsys, mine, fetched):
    assert orch_pr(seed, checkout_git(root), "fetch", str(fetched), env=CLAUDE) == 0
    assert capsys.readouterr() == ("", "")
    assert fetched.read_text() == "Closes #12\n\nAdds `quote_meta`, needed for meta#ts.\n\n"


def test_fetch_writes_a_crlf_body_with_lf_line_endings(root, seed, capsys, mine, fetched):
    seed.pr_body(57, "Closes #12\r\n\r\nAlpha line.\r\nBeta line.\r\n")

    assert orch_pr(seed, checkout_git(root), "fetch", str(fetched)) == 0
    assert fetched.read_bytes() == b"Closes #12\n\nAlpha line.\nBeta line.\n\n"


def test_a_failed_fetch_read_leaves_the_target_untouched_and_no_temp_file(
        root, seed, capsys, mine, fetched):
    fetched.write_text("Closes #12\nBeta line.\n")
    seed.fail("adapter_pr_body", GH_502)

    assert orch_pr(seed, checkout_git(root), "fetch", str(fetched)) == 1
    assert capsys.readouterr() == (
        "", "orch: gh could not read the body of PR #57: HTTP 502: Bad Gateway\n")
    assert fetched.read_text() == "Closes #12\nBeta line.\n"
    assert os.listdir(str(fetched.parent)) == ["body.md"]


def test_update_replaces_the_branch_s_open_pr_s_body_and_no_other(root, seed, capsys,
                                                                 mine, new_body, fetched):
    assert orch_pr(seed, checkout_git(root), "update", str(new_body), env=CLAUDE) == 0
    assert capsys.readouterr() == ("", "")
    assert seed.pr_body_of(57) == new_body.read_text()
    assert seed.pr_body_of(56) == "Closes #99"
    assert orch_pr(seed, checkout_git(root), "fetch", str(fetched)) == 0
    assert fetched.read_text() == new_body.read_text() + "\n"


def test_update_keeps_a_refs_line_too(root, seed, mine, new_body):
    seed.pr_body(57, "Refs #12\n\nInto uat.\n")
    new_body.write_text("Refs #12\r\n\nInto uat, corrected.\n")

    assert orch_pr(seed, checkout_git(root), "update", str(new_body)) == 0
    assert seed.pr_body_of(57) == "Refs #12\r\n\nInto uat, corrected.\n"


@pytest.mark.parametrize("first", [
    "Adds nothing new.", "Closes #13", "Refs #12", "", "Closes #12\nCloses #13",
], ids=["no issue line", "another issue", "refs for closes", "empty first line",
        "second issue line"])
def test_update_refuses_a_file_whose_leading_issue_lines_are_not_the_pr_s(
        root, seed, capsys, mine, new_body, first):
    new_body.write_text(first + "\n\nCorrected body.\n")
    before = seed.pr_body_of(57)

    assert orch_pr(seed, checkout_git(root), "update", str(new_body)) == 1
    assert capsys.readouterr() == (
        "", "orch: %s must open with PR #57's issue line, 'Closes #12' - refusing to replace the"
            " body\n" % new_body)
    assert seed.pr_body_of(57) == before


@pytest.fixture
def closing_three(seed, mine):
    """#57's body as pr release writes one: a Closes line for each of three
    issues."""
    seed.pr_body(57, "Closes #1\nCloses #2\nCloses #3\n\n## Summary\n\nShips uat.\n")


def test_update_replaces_a_release_body_keeping_every_issue_line(root, seed, capsys,
                                                                 closing_three, new_body):
    corrected = "Closes #1\nCloses #2\nCloses #3\n\n## Summary\n\nShips uat, corrected.\n"
    new_body.write_text(corrected)

    assert orch_pr(seed, checkout_git(root), "update", str(new_body)) == 0
    assert capsys.readouterr() == ("", "")
    assert seed.pr_body_of(57) == corrected


@pytest.mark.parametrize("opening", [
    pytest.param("Closes #1\n", id="dropped"),
    pytest.param("Closes #1\nCloses #4\nCloses #3\n", id="number changed"),
    pytest.param("Closes #1\nRefs #2\nCloses #3\n", id="keyword changed"),
    pytest.param("Closes #1\nCloses #3\nCloses #2\n", id="reordered"),
    pytest.param("Closes #1\nCloses #2\nCloses #3\nCloses #4\n", id="added"),
    pytest.param("Closes #1\n\nCloses #2\nCloses #3\n", id="split by a blank line"),
])
def test_update_refuses_a_file_not_keeping_every_issue_line_of_a_release_body(
        root, seed, capsys, closing_three, new_body, opening):
    new_body.write_text(opening + "\n## Summary\n\nShips uat, corrected.\n")
    before = seed.pr_body_of(57)

    assert orch_pr(seed, checkout_git(root), "update", str(new_body)) == 1
    assert capsys.readouterr() == (
        "", "orch: %s must open with PR #57's issue lines, 'Closes #1', 'Closes #2', 'Closes #3'"
            " - refusing to replace the body\n" % new_body)
    assert seed.pr_body_of(57) == before


@pytest.mark.parametrize("pr_end, file_end", [("\r\n", "\n"), ("\n", "\r\n")])
def test_update_takes_crlf_and_lf_issue_lines_as_equal(root, seed, mine, new_body,
                                                       pr_end, file_end):
    seed.pr_body(57, pr_end.join(["Closes #1", "Closes #2", "", "Ships uat.", ""]))
    corrected = file_end.join(["Closes #1", "Closes #2", "", "Ships uat, corrected.", ""])
    new_body.write_bytes(corrected.encode())

    assert orch_pr(seed, checkout_git(root), "update", str(new_body)) == 0
    assert seed.pr_body_of(57) == corrected


@pytest.mark.parametrize("body", ["Hand-edited, no issue line.\n", "", "Closes #12 and more\n"])
def test_update_refuses_a_pr_body_with_no_issue_line_to_keep(root, seed, capsys, mine,
                                                             new_body, body):
    seed.pr_body(57, body)

    assert orch_pr(seed, checkout_git(root), "update", str(new_body)) == 1
    assert capsys.readouterr() == (
        "", "orch: PR #57's body does not open with a Closes/Refs #<issue> line, so there is no"
            " issue line to keep - refusing to replace it\n")
    assert seed.pr_body_of(57) == body


@pytest.mark.parametrize("operation, line", [
    ("adapter_pr_body_edit", "gh could not replace the body of PR #57: HTTP 502: Bad Gateway"),
    ("adapter_pr_body", "gh could not read the body of PR #57: HTTP 502: Bad Gateway"),
])
def test_a_failed_update_read_or_write_exits_1_leaving_the_body(root, seed, capsys, mine,
                                                               new_body, operation, line):
    seed.fail(operation, GH_502)

    assert orch_pr(seed, checkout_git(root), "update", str(new_body)) == 1
    assert capsys.readouterr() == ("", "orch: %s\n" % line)
    assert seed.pr_body_of(57) == "Closes #12\n\nAdds `quote_meta`, needed for meta#ts.\n"


@pytest.mark.parametrize("argv, line", [
    (("fetch",), "usage: orch.sh pr fetch <file>"),
    (("update", "a", "b"), "usage: orch.sh pr update <file>"),
    (("update", "/nonexistent/body.md"), "body file not found: /nonexistent/body.md"),
])
def test_fetch_and_update_refusals_exit_1_without_calling_gh(root, seed, capsys, argv, line):
    seed.offline()

    assert orch_pr(seed, checkout_git(root), *argv) == 1
    assert capsys.readouterr() == ("", "orch: %s\n" % line)


def test_update_of_a_body_file_that_cannot_be_read_dies_before_any_github_call(
        root, seed, capsys, new_body, monkeypatch):
    seed.offline()
    unreadable(monkeypatch, str(new_body))

    assert orch_pr(seed, checkout_git(root), "update", str(new_body)) == 1
    assert capsys.readouterr() == ("", "orch: could not read %s\n" % new_body)


# --- no repo (#3050) -----------------------------------------------------------------


@pytest.mark.parametrize("verb, path, code", [
    ("comment", "note", 2),
    ("comments", "pr_comments", 2),
    ("fetch", "pr_comments", 1),
    ("update", "note", 1),
])
def test_with_no_repo_the_branch_s_pr_verbs_die_with_the_remedy_alone_writing_nothing(
        root, seed, capsys, request, verb, path, code):
    # Offline: a gh call would die with another message.
    seed.offline()
    target = request.getfixturevalue(path)
    before = open(str(target)).read()

    assert orch_pr(seed, checkout_git(root, QUICK, origin=False), verb, str(target)) == code
    assert capsys.readouterr() == ("", "orch: %s\n" % REPO_REMEDY)
    assert open(str(target)).read() == before


# --- fork PRs (#1977) ----------------------------------------------------------------

FORK_LINE = "orch: ignored 1 PR(s) from forks for orch/12-foo\n"


@pytest.fixture
def fork(seed):
    """#60, a fork's open PR from orch/12-foo, opening with Closes #12."""
    seed.pr(60, "open", BRANCH, "main")
    seed.pr_cross(60)
    seed.pr_body(60, "Closes #12\n\nStranger.")


@pytest.mark.parametrize("argv, line", [
    (("update", "new_body"), "orch: no open PR for branch orch/12-foo\n"),
    (("fetch", "fetched"), "orch: no open PR for branch orch/12-foo\n"),
    (("comment", "note"), ""),
    (("comments", "pr_comments"), ""),
])
def test_only_a_fork_pr_is_no_open_pr_leaving_it_untouched(root, seed, store, capsys, request,
                                                           fork, argv, line):
    verb, path = argv
    before = snapshot(store)

    assert orch_pr(seed, checkout_git(root), verb, str(request.getfixturevalue(path))) == 1
    assert capsys.readouterr() == ("", FORK_LINE + line)
    assert snapshot(store) == before


@pytest.fixture
def beside_fork(seed, fork):
    """#57, orch/12-foo's own open PR, older than the fork's #60, each with
    a comment."""
    seed.pr(57, "open", BRANCH, "main")
    seed.pr_body(57, "Closes #12\n\nMine.")
    seed.pr_comment(57, "pat", "2026-10-01T09:00:00Z", "Mine too.")
    seed.pr_comment(60, "pat", "2026-10-02T09:00:00Z", "Stranger comment.")


def test_each_verb_acts_on_the_same_repo_pr_beside_a_newer_fork_pr(
        root, seed, capsys, beside_fork, fetched, new_body, note, pr_comments):
    git = checkout_git(root)

    assert orch_pr(seed, git, "fetch", str(fetched)) == 0
    assert fetched.read_text() == "Closes #12\n\nMine.\n"
    assert orch_pr(seed, git, "update", str(new_body)) == 0
    assert orch_pr(seed, git, "comments", str(pr_comments)) == 0
    assert orch_pr(seed, git, "comment", note) == 0
    assert capsys.readouterr() == ("57\n", FORK_LINE * 4)
    assert seed.pr_body_of(57) == new_body.read_text()
    assert seed.pr_body_of(60) == "Closes #12\n\nStranger."
    assert seed.pr_comments_of(60) == ["Stranger comment."]
    assert pr_comments.read_text() == "<!-- comment @pat 2026-10-01T09:00:00Z -->\nMine too.\n"


def test_the_newest_same_repo_pr_wins_beside_a_newer_fork_pr(root, seed, capsys, beside_fork,
                                                             fetched):
    seed.pr(58, "open", BRANCH, "main")
    seed.pr_body(58, "Closes #12\n\nNewer mine.")
    seed.pr(61, "open", BRANCH, "main")
    seed.pr_cross(61)

    assert orch_pr(seed, checkout_git(root), "fetch", str(fetched)) == 0
    assert fetched.read_text() == "Closes #12\n\nNewer mine.\n"


def test_comments_with_an_unreadable_fork_flag_exits_2_writing_nothing(root, seed, capsys,
                                                                       pr_comments):
    seed.pr(58, "open", BRANCH, "main")
    seed.pr_cross(58, "maybe")

    assert orch_pr(seed, checkout_git(root), "comments", str(pr_comments)) == 2
    assert capsys.readouterr() == ("", "orch: the open PRs from orch/12-foo could not be read\n")
    assert pr_comments.read_text() == "known content\n"


# --- pr read -------------------------------------------------------------------------


@pytest.fixture
def pr_md(tmp_path):
    """The path pr read writes, in a directory of its own, not there yet."""
    (tmp_path / "read").mkdir()
    return tmp_path / "read" / "pr.md"


@pytest.fixture
def widget(seed):
    """#57, orch/12-foo's open PR referring to #12, with a diff, beside #56
    closing #99 and #58 closing #120."""
    seed.pr(56, "open", "orch/99-other", "main")
    seed.pr_body(56, "Closes #99\n\nNot this one.\n")
    seed.pr(57, "open", BRANCH, "main")
    seed.pr_body(57, "Refs #12\n\nAdds the widget.\n")
    seed.pr_diff(57, "diff --git a/w b/w\n+widget\n")
    seed.pr(58, "open", "orch/120-bar", "main")
    seed.pr_body(58, "Closes #120\n")


WIDGET = "Refs #12\n\nAdds the widget.\n\n---\ndiff --git a/w b/w\n+widget\n"


def test_read_takes_every_body_from_one_listing(root, seed, capsys, widget, pr_md):
    seed.fail("adapter_pr_body", "HTTP 500")
    seed.fail_after("adapter_prs_open_bodies", 1)

    assert orch_pr(seed, checkout_git(root), "read", "12", str(pr_md)) == 0
    assert capsys.readouterr() == ("", "")
    assert pr_md.read_text() == WIDGET


def test_read_with_no_pr_naming_the_issue_fails_saying_so(root, seed, capsys, widget, pr_md):
    assert orch_pr(seed, checkout_git(root), "read", "13", str(pr_md), env=CLAUDE) == 1
    assert capsys.readouterr() == ("", "orch: no open PR closes or refers to issue #13\n")
    assert not pr_md.exists()


@pytest.mark.parametrize("argv, line", [
    (("12",), "usage: orch.sh pr read <issue> <file>"),
    (("abc", "f"), "not an issue number: abc"),
])
def test_read_refuses_bad_arguments_before_any_read(root, seed, capsys, argv, line):
    seed.offline()

    assert orch_pr(seed, checkout_git(root), "read", *argv) == 1
    assert capsys.readouterr() == ("", "orch: %s\n" % line)


def listing(seed, *lines):
    """The gh fake on <seed>'s store, answering the open PRs with their
    bodies as the adapter reads gh printing <lines>: OpenPrBody records, or
    Unparsed where a line would not parse."""

    class Listed(FakeGh):
        def prs_open_bodies(self):
            return OPEN_PR_BODY_LISTING.rows("".join(line + "\n" for line in lines))

    return Listed(seed.store, CLAUDE, sleep=lambda _: None)


def test_read_fails_on_another_issues_unreadable_line_before_its_own_pr(
        root, seed, capsys, pr_md):
    pr_md.write_text("known content\n")
    lines = ('[-1,"Closes #99",false]', '[57,"Refs #12",false]')

    assert orch_pr(seed, checkout_git(root), "read", "12", str(pr_md),
                   gh=listing(seed, *lines)) == 1
    assert capsys.readouterr() == ("", "orch: the open PRs for issue #12 could not be read\n")
    assert pr_md.read_text() == "known content\n"


@pytest.mark.parametrize("operation, line", [
    ("adapter_prs_open_bodies", "gh could not list the open PRs: HTTP 502: Bad Gateway"),
    ("adapter_pr_diff", "gh could not read the diff of PR #57: HTTP 502: Bad Gateway"),
])
def test_a_failed_read_fails_never_as_no_pr(root, seed, capsys, widget, pr_md, operation, line):
    seed.fail(operation, GH_502)

    assert orch_pr(seed, checkout_git(root), "read", "12", str(pr_md)) == 1
    assert capsys.readouterr() == ("", "orch: %s\n" % line)
    assert not pr_md.exists()


def test_read_writes_the_newer_pr_s_body_byte_for_byte(root, seed, capsys, pr_md):
    seed.pr(70, "open", "orch/13-a", "main")
    seed.pr_body(70, "Closes #13\n\nOlder.\n")
    seed.pr(71, "open", "orch/13-b", "main")
    seed.pr_body(71, 'Closes #13\n\tTab \\ "q" café ✓\n')
    seed.pr_diff(71, "diff --git a/n b/n\n+newer\n")

    assert orch_pr(seed, checkout_git(root), "read", "13", str(pr_md)) == 0
    assert pr_md.read_bytes() == (
        'Closes #13\n\tTab \\ "q" café ✓\n\n---\ndiff --git a/n b/n\n+newer\n'
        .encode())


@pytest.fixture
def fork_closing(seed):
    """#71, a fork's open PR closing #12."""
    seed.pr(71, "open", "stranger/main", "main")
    seed.pr_cross(71)
    seed.pr_body(71, "Closes #12\n\nStranger.")


@pytest.fixture
def read_beside_fork(seed, fork_closing):
    """#70, orch/12-foo's open PR closing #12, older than #71, the fork's
    (fork_closing)."""
    seed.pr(70, "open", BRANCH, "main")
    seed.pr_body(70, "Closes #12\n\nMine.")
    seed.pr_diff(70, "mine diff\n")


def test_read_ignores_a_fork_pr_naming_the_issue_saying_so(root, seed, store, capsys, pr_md,
                                                           read_beside_fork):
    assert orch_pr(seed, checkout_git(root), "read", "12", str(pr_md)) == 0
    assert capsys.readouterr() == ("", "orch: ignored 1 PR(s) from forks for #12\n")
    assert pr_md.read_text() == "Closes #12\n\nMine.\n\n---\nmine diff\n"


def test_read_with_only_a_fork_pr_naming_the_issue_fails(root, seed, capsys, pr_md, fork_closing):
    assert orch_pr(seed, checkout_git(root), "read", "12", str(pr_md)) == 1
    assert capsys.readouterr() == ("", "orch: ignored 1 PR(s) from forks for #12\n"
                                       "orch: no open PR closes or refers to issue #12\n")
    seed.pr_body(71, "Closes #99\n\nStranger.")

    assert orch_pr(seed, checkout_git(root), "read", "12", str(pr_md)) == 1
    assert capsys.readouterr() == ("", "orch: no open PR closes or refers to issue #12\n")
