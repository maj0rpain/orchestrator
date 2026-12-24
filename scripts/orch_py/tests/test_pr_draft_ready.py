"""The pr noun's draft and ready verbs, run in-process against FakeGit - or,
for a handed checkout read from another repository's directory, a real
repository - and the gh fake, with the checkout and its state.json under tmp_path, each checked by
its stdout, its `orch:` message, its exit code and the PR's draft flag in the
store - as the bash pr draft and pr ready answered. pr ready's CI gate is
the CI module's ci_ready_gate (orch/ci.py)."""
from __future__ import annotations

import pytest

from orch import pr
from orch.flow_state import STATE_UNREADABLE_MSG
from orch.cli import run_context
from orch.git import FakeGit, Git
from orch.repo import REPO_REMEDY
from conftest import (GH_502, GITHUB_ORIGIN, CLAUDE, fake, git_repo, hold_flow, orch_pr, outcome,
                      run_git, snapshot, write)

BRANCH = "quick/12-foo"
ACTIVE = pytest.mark.parametrize("phase", ["spec", "implement", "review"])
FORK_LINE = "orch: ignored 1 PR(s) from forks for %s\n" % BRANCH


@pytest.fixture
def git(root):
    """The checkout's git adapter: its toplevel <root>, on BRANCH, with a
    GitHub origin."""
    adapter = FakeGit(GITHUB_ORIGIN, toplevel=str(root))
    adapter.seed("current_branch", answer=BRANCH)
    return adapter


@pytest.fixture
def mine(seed):
    """PR #57, open from BRANCH into main, ready, beside another branch's
    open PR #50 and the branch's closed #51 and merged #52, every one of
    them a draft."""
    seed.pr(50, "open", "quick/99-other", "main")
    seed.pr(51, "closed", BRANCH, "main")
    seed.pr(52, "merged", BRANCH, "main")
    for n in (50, 51, 52):
        seed.pr_draft(n)
    seed.pr(57, "open", BRANCH, "main")
    return 57


# --- pr draft ----------------------------------------------------------------


def test_draft_turns_the_branch_s_open_pr_into_a_draft(seed, git, mine, capsys):
    assert orch_pr(seed, git, "draft", env=CLAUDE) == 0

    assert capsys.readouterr() == ("PR #57 is now a draft\n", "")
    assert seed.draft_of(57)


def test_draft_leaves_a_pr_already_a_draft_as_it_is(seed, git, mine, capsys):
    seed.pr_draft(57)

    assert orch_pr(seed, git, "draft") == 0

    assert capsys.readouterr() == ("PR #57 is already a draft\n", "")
    assert seed.draft_of(57)


def test_a_failed_conversion_exits_2_with_gh_s_reason(seed, git, mine, capsys):
    seed.fail("adapter_pr_draft",
              "HTTP 422: Draft pull requests are not supported in this repository.\nsecond line")

    assert orch_pr(seed, git, "draft") == 2

    assert capsys.readouterr() == ("", "orch: gh could not turn PR #57 into a draft: HTTP 422:"
                                   " Draft pull requests are not supported in this repository.\n")
    assert not seed.draft_of(57)


# --- pr ready ----------------------------------------------------------------


def test_ready_marks_the_branch_s_open_draft_pr_ready(seed, git, mine, capsys):
    seed.pr_draft(57)

    assert orch_pr(seed, git, "ready", env=CLAUDE) == 0

    assert capsys.readouterr() == ("PR #57 is now ready\n", "")
    assert not seed.draft_of(57)
    assert seed.draft_of(50)


def test_ready_leaves_a_pr_already_ready_reading_no_checks(seed, git, mine, capsys):
    seed.checks(57, "required", "failing")

    assert orch_pr(seed, git, "ready", env=CLAUDE) == 0

    assert capsys.readouterr() == ("PR #57 is already ready\n", "")
    assert seed.checks_reads(57) == 0


def test_a_failed_promotion_exits_2_with_gh_s_reason(seed, git, mine, capsys):
    seed.pr_draft(57)
    seed.fail("adapter_pr_ready", "HTTP 403: Resource not accessible by integration\nsecond line")

    assert orch_pr(seed, git, "ready", env=CLAUDE) == 2

    assert capsys.readouterr() == (
        "", "orch: gh could not mark PR #57 ready: HTTP 403: Resource not accessible by"
        " integration\n")
    assert seed.draft_of(57)


@pytest.mark.parametrize("op, draft, said", [
    ("draft", False, "PR #57 is now a draft\n"),
    ("ready", True, "PR #57 is now ready\n"),
])
def test_draft_and_ready_from_another_directory_read_the_handed_checkout_s_branch(
        seed, root, mine, capsys, elsewhere, op, draft, said):
    # The process's repository is on another branch, with no PR open from it.
    git_repo(root, origin=GITHUB_ORIGIN)
    run_git(root, "checkout", "-qb", BRANCH)
    if draft:
        seed.pr_draft(mine)

    assert outcome(capsys, lambda: pr.run([op], run_context(Git(), CLAUDE, str(root)),
                                          gh=fake(seed))) == (0, said, "")
    assert seed.draft_of(mine) is not draft


# --- pr ready's CI gate: one look at the counted checks ----------------------

GATE = [
    # (required answer, every check's answer, exit, stderr, reads)
    pytest.param("tworuns", None, 2, "orch: PR #57 has failed checks: build, test\n", 1,
                 id="two failed checks"),
    pytest.param("boom", None, 2, "orch: PR #57 checks cannot be read: dial tcp: lookup"
                 " api.github.com: no such host\n", 1, id="unreachable required checks"),
    pytest.param("pending", None, 0, "orch: PR #57 checks are still pending\n", 1,
                 id="a pending check"),
    pytest.param(None, None, 0, "", 2, id="no checks at all"),
    pytest.param("none", "failing", 2, "orch: PR #57 has failed checks: build\n", 2,
                 id="no required checks and every check failing"),
    pytest.param("green", "failing", 0, "", 1,
                 id="green required checks beside a failing other check"),
]


@pytest.mark.parametrize("required, every, code, err, reads", GATE)
def test_the_ci_gate(seed, git, mine, capsys, required, every, code, err, reads):
    for scope, answer in (("required", required), ("all", every)):
        if answer is not None:
            seed.checks(57, scope, answer)
    seed.pr_draft(57)

    assert orch_pr(seed, git, "ready", env=CLAUDE) == code

    assert capsys.readouterr() == ("" if code else "PR #57 is now ready\n", err)
    assert seed.draft_of(57) == bool(code)
    assert seed.checks_reads(57) == reads


def test_a_done_flow_s_branch_gets_past_the_guard_to_the_gate(seed, git, root, mine, capsys):
    hold_flow(root, slug="x", phase="done", issue=30, branch=BRANCH)
    seed.checks(57, "required", "failing")
    seed.pr_draft(57)

    assert orch_pr(seed, git, "ready", env=CLAUDE) == 2

    assert capsys.readouterr() == ("", "orch: PR #57 has failed checks: build\n")
    assert seed.draft_of(57)


# --- both verbs' shared front ------------------------------------------------


@pytest.mark.parametrize("verb", ["draft", "ready"])
def test_no_open_pr_exits_1_touching_no_closed_or_merged_pr(seed, git, verb, capsys):
    seed.pr(50, "open", "quick/99-other", "main")
    seed.pr(51, "closed", BRANCH, "main")
    seed.pr(52, "merged", BRANCH, "main")
    if verb == "ready":
        seed.pr_draft(51)
    before = snapshot(seed.store)

    assert orch_pr(seed, git, verb, env=CLAUDE) == 1

    assert capsys.readouterr() == ("", "")
    assert snapshot(seed.store) == before


@pytest.mark.parametrize("verb, draft, said", [
    ("draft", False, "PR #57 is now a draft\n"),
    ("draft", True, "PR #57 is already a draft\n"),
    ("ready", True, "PR #57 is now ready\n"),
    ("ready", False, "PR #57 is already ready\n"),
], ids=["draft a ready PR", "draft a draft PR", "ready a draft PR", "ready a ready PR"])
def test_the_draft_flag_comes_from_one_listing_with_no_read_of_the_pr(
        seed, git, mine, capsys, verb, draft, said):
    if draft:
        seed.pr_draft(57)
    seed.fail("adapter_pr_state_draft", GH_502)
    seed.fail("adapter_pr_state_refs", GH_502)
    seed.fail_after("adapter_prs_open", 1, GH_502)

    assert orch_pr(seed, git, verb, env=CLAUDE) == 0

    assert capsys.readouterr() == (said, "")
    assert seed.draft_of(57) == (verb == "draft")


def test_an_unreadable_pr_list_exits_2(seed, git, mine, capsys):
    seed.fail("adapter_prs_open", GH_502)

    assert orch_pr(seed, git, "draft", env=CLAUDE) == 2

    assert capsys.readouterr() == (
        "", "orch: gh could not list the open PRs from %s: HTTP 502: Bad Gateway\n" % BRANCH)


def test_a_pr_list_that_does_not_parse_exits_2(seed, git, mine, capsys):
    seed.pr_cross(57, "maybe")

    assert orch_pr(seed, git, "draft", env=CLAUDE) == 2

    assert capsys.readouterr() == (
        "", "orch: the open PRs from %s could not be read\n" % BRANCH)


@ACTIVE
def test_a_branch_an_active_flow_holds_is_refused(seed, git, root, mine, phase, capsys):
    hold_flow(root, slug="x", phase=phase, issue=30, branch=BRANCH)
    before = snapshot(seed.store)

    assert orch_pr(seed, git, "draft", env=CLAUDE) == 2

    assert capsys.readouterr() == (
        "", "orch: the active flow holds %s at phase %s - its PR changes state only through"
        " the review loop\n" % (BRANCH, phase))
    assert snapshot(seed.store) == before


@pytest.mark.parametrize("state", [
    {"slug": "x", "phase": "done", "issue": 30, "branch": BRANCH},
    {"slug": "x", "phase": "review", "issue": 12, "branch": "orch/12-x"},
], ids=["a done flow on the branch", "an active flow on another branch"])
def test_a_flow_that_does_not_hold_the_branch_lets_it_through(seed, git, root, mine,
                                                              state, capsys):
    hold_flow(root, **state)

    assert orch_pr(seed, git, "draft", env=CLAUDE) == 0

    assert capsys.readouterr() == ("PR #57 is now a draft\n", "")


def test_a_state_json_that_cannot_be_read_exits_2(seed, git, root, mine, capsys):
    write(root, ".orchestrator/state.json", raw="{\n")
    before = snapshot(seed.store)

    assert orch_pr(seed, git, "draft", env=CLAUDE) == 2

    assert capsys.readouterr() == ("", "orch: %s\n" % STATE_UNREADABLE_MSG)
    assert snapshot(seed.store) == before


def test_a_detached_head_exits_2(seed, root, mine, capsys):
    detached = FakeGit(GITHUB_ORIGIN, toplevel=str(root))

    assert orch_pr(seed, detached, "draft", env=CLAUDE) == 2

    assert capsys.readouterr() == ("", "orch: not on a branch (detached HEAD)\n")


def test_no_repo_exits_2_with_the_remedy_calling_no_gh(seed, root, mine, capsys):
    unpinned = FakeGit(toplevel=str(root))
    unpinned.seed("current_branch", answer=BRANCH)
    seed.offline()

    assert orch_pr(seed, unpinned, "draft", env=CLAUDE) == 2

    assert capsys.readouterr() == ("", "orch: %s\n" % REPO_REMEDY)


# --- fork PRs (#1977) --------------------------------------------------------


def test_only_a_fork_pr_exits_1_leaving_it_untouched(seed, git, capsys):
    seed.pr(60, "open", BRANCH, "main")
    seed.pr_cross(60)
    before = snapshot(seed.store)

    assert orch_pr(seed, git, "draft", env=CLAUDE) == 1

    assert capsys.readouterr() == ("", FORK_LINE)
    assert snapshot(seed.store) == before


def test_beside_a_newer_fork_pr_the_same_repo_pr_is_acted_on(seed, git, mine, capsys):
    seed.pr(60, "open", BRANCH, "main")
    seed.pr_cross(60)

    assert orch_pr(seed, git, "draft", env=CLAUDE) == 0

    assert capsys.readouterr()[1] == FORK_LINE
    assert seed.draft_of(57)
    assert not seed.draft_of(60)

