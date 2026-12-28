"""`orch.sh side-checkout list|issue|remove`, called in-process through the
side-checkout module's run against real repositories under tmp_path: a side
checkout is a git worktree and its marker lives in its git folder, git's own
semantics, which a fake would only restate. Two refusals read no real git state
- list's and remove's on an unreadable checkout list - and run on a FakeGit at
tmp_path instead, building no repository. Each expected message, exit code and
order of checks is the noun's contract, verbatim. add and prune through run are
test_side_checkout_add_prune.py's, except for each run from another
repository's directory and each run from inside a side checkout its sweep
removes, which are here."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from conftest import (ARCHIVE_STAMP, GITHUB_ORIGIN, add_origin, archive_clock, archive_main,
                      archived, block_archive, done_flow, exclude_orchestrator, fake, has_branch,
                      hold_flow, mark_side, move_elsewhere, opens_tally, origin_main_clone, outcome,
                      pause_of, run_git, side_checkout, uat_default_clone, worktree_add, wt_dir)
from orch import side_checkout as module
from orch.cli import run_context
from orch.gh_fake import API_LIMIT
from orch.git import Git
from orch.git_fake import FakeGit


@pytest.fixture
def main(tmp_path):
    return archive_main(tmp_path)


def orch(capsys, monkeypatch, cwd, *argv, git=None, gh=None):
    """`orch.sh side-checkout <argv>` run from <cwd>, in a context made at
    the checkout of the real git adapter there (or <git>), the gh adapter
    <gh> (none when None), at archive_clock's time: (exit code, stdout,
    stderr)."""
    monkeypatch.chdir(str(cwd))
    git = Git(cwd=str(cwd)) if git is None else git
    return outcome(capsys, lambda: module.run(list(argv), run_context(git, {}), gh=gh,
                                              clock=archive_clock))


def from_elsewhere(capsys, monkeypatch, tmp_path, root, *argv, gh=None):
    """`orch.sh side-checkout <argv>` run from another repository's
    directory (move_elsewhere), in a context made at <root> through an
    unbound real adapter, the gh adapter <gh>, at archive_clock's time:
    (exit code, stdout, stderr)."""
    move_elsewhere(tmp_path, monkeypatch)
    return outcome(capsys, lambda: module.run(list(argv), run_context(Git(), {}, str(root)),
                                              gh=gh, clock=archive_clock))


def listed_order(main):
    """The worktree paths git lists, in its order."""
    return [line[len("worktree "):] for line in
            run_git(main, "worktree", "list", "--porcelain").split("\n")
            if line.startswith("worktree ")]


# --- list ----------------------------------------------------------------------


def test_list_prints_each_side_checkout_in_git_s_order_with_what_it_holds(
        capsys, monkeypatch, main, tmp_path):
    alpha = side_checkout(main, "alpha")
    beta = side_checkout(main, "beta")
    mark_side(beta, "12\n")
    gamma = side_checkout(main, "gamma")
    hold_flow(gamma, slug="gamma-flow", phase="spec", issue=7)
    hand = worktree_add(main, tmp_path.resolve() / "hand", "-b", "hand")
    hold_flow(hand, slug="hand-flow", phase="spec")
    ticket = worktree_add(main, wt_dir(main, 4), "-b", "main--t4")
    mark_side(ticket, "4\n")
    rows = {str(alpha): "alpha %s branch alpha\n" % alpha,
            str(beta): "beta %s branch beta quick #12\n" % beta,
            str(gamma): "gamma %s flow gamma-flow spec #7\n" % gamma}

    # The process's repository has no side checkout.
    assert from_elsewhere(capsys, monkeypatch, tmp_path, main, "list") == (
        0, "".join(rows[path] for path in listed_order(main) if path in rows), "")


def test_list_from_a_side_checkout_prints_the_same(capsys, monkeypatch, main):
    alpha = side_checkout(main, "alpha")
    mark_side(alpha, "5\n")

    assert orch(capsys, monkeypatch, alpha, "list") == (
        0, "alpha %s branch alpha quick #5\n" % alpha, "")


def test_list_appends_no_issue_for_a_marker_recording_none(capsys, monkeypatch, main):
    alpha = side_checkout(main, "alpha")
    mark_side(alpha, "4x\n")

    assert orch(capsys, monkeypatch, main, "list") == (0, "alpha %s branch alpha\n" % alpha, "")


def test_list_opens_each_side_checkout_s_git_pointer_once(capsys, monkeypatch, main):
    alpha = side_checkout(main, "alpha")
    mark_side(alpha, "5\n")
    beta = side_checkout(main, "beta")
    opened = opens_tally(monkeypatch)

    orch(capsys, monkeypatch, main, "list")

    assert [opened[str(path / ".git")] for path in (alpha, beta)] == [1, 1]


def test_list_dies_when_the_checkouts_cannot_be_read(capsys, monkeypatch, tmp_path):
    git = FakeGit(toplevel=str(tmp_path))
    git.seed("worktree_list", answer=None)

    assert orch(capsys, monkeypatch, tmp_path, "list", git=git) == (
        1, "", "orch: could not read the checkouts - git worktree list failed\n")


# --- issue ---------------------------------------------------------------------


def test_issue_prints_the_issue_the_side_checkout_s_marker_records(capsys, monkeypatch, main):
    alpha = side_checkout(main, "alpha")
    mark_side(alpha, "123\n\n")

    assert orch(capsys, monkeypatch, alpha, "issue") == (0, "123\n", "")


def test_issue_from_a_folder_inside_the_side_checkout_prints_it_too(capsys, monkeypatch, main):
    alpha = side_checkout(main, "alpha")
    mark_side(alpha, "123\n")
    (alpha / "sub").mkdir()

    assert orch(capsys, monkeypatch, alpha / "sub", "issue") == (0, "123\n", "")


@pytest.mark.parametrize("content", ["", "#5\n"], ids=["empty", "non-plain"])
def test_issue_exits_1_printing_nothing_for_a_marker_recording_no_plain_number(
        capsys, monkeypatch, main, content):
    alpha = side_checkout(main, "alpha")
    mark_side(alpha, content)

    assert orch(capsys, monkeypatch, alpha, "issue") == (1, "", "")


def test_issue_exits_1_printing_nothing_in_a_worktree_with_no_marker(
        capsys, monkeypatch, main):
    alpha = side_checkout(main, "alpha")
    mark_side(alpha).unlink()

    assert orch(capsys, monkeypatch, alpha, "issue") == (1, "", "")


def test_issue_exits_1_printing_nothing_in_the_main_checkout(capsys, monkeypatch, main):
    mark_side(main, "123\n")

    assert orch(capsys, monkeypatch, main, "issue") == (1, "", "")


def test_issue_exits_1_in_a_ticket_worktree_carrying_a_copied_marker(capsys, monkeypatch, main):
    ticket = worktree_add(main, wt_dir(main, 41), "-b", "main--t41")
    mark_side(ticket, "123\n")

    assert orch(capsys, monkeypatch, ticket, "issue") == (1, "", "")


# --- add and prune from another directory ------------------------------------


def test_add_from_another_directory_adds_the_side_checkout_under_the_handed_checkout(
        capsys, monkeypatch, tmp_path, seed):
    clone, _ = origin_main_clone(tmp_path, {"a.txt": "a\n"})
    exclude_orchestrator(clone)
    path = clone / ".orchestrator" / "checkouts" / "alpha"

    # The process's repository has no origin to fork the side checkout from.
    assert from_elsewhere(capsys, monkeypatch, tmp_path, clone, "add", "alpha",
                          gh=fake(seed)) == (0, "%s\n" % path, "no finished side checkouts\n")
    assert str(path) in run_git(clone, "worktree", "list")


def test_prune_from_another_directory_sweeps_the_handed_checkout_s_side_checkouts(
        capsys, monkeypatch, main, tmp_path, seed):
    add_origin(main, GITHUB_ORIGIN["origin"])
    qk = worktree_add(main, main / ".orchestrator" / "checkouts" / "qk", "-b", "quick/7-qk")
    mark_side(qk)
    seed.default_branch("main\n")
    seed.issue(7, "closed")
    seed.pr(42, "merged", "quick/7-qk", "main")
    seed.pr_head(42, run_git(main, "rev-parse", "quick/7-qk"))

    # The process's repository has no side checkout to sweep.
    assert from_elsewhere(capsys, monkeypatch, tmp_path, main, "prune", gh=fake(seed)) == (
        0, "removed side checkout %s\ndeleted branch quick/7-qk\n" % qk, "")
    assert not qk.exists()


# --- add and prune from inside a side checkout their sweep removes ------------


def finished_in(tmp_path, seed, capsys, monkeypatch):
    """A clone (origin_main_clone) with the default branch seeded as main,
    and its side checkout alpha added through the noun's run, alpha's
    quick/5-alpha branch merged by PR #9 and issue #5 closed, the process
    moved into it: (the clone's root, alpha's path)."""
    clone, _ = origin_main_clone(tmp_path, {"a.txt": "a\n"})
    exclude_orchestrator(clone)
    seed.default_branch("main\n")
    assert orch(capsys, monkeypatch, clone, "add", "alpha", gh=fake(seed))[0] == 0
    path = str(clone / ".orchestrator/checkouts/alpha")
    run_git(path, "checkout", "-qb", "quick/5-alpha")
    run_git(path, "commit", "-q", "--allow-empty", "-m", "work")
    seed.pr(9, "merged", "quick/5-alpha", "main")
    seed.pr_head(9, run_git(path, "rev-parse", "HEAD"))
    seed.issue(5, "closed")
    monkeypatch.chdir(path)
    return clone, path


def swept_away(path):
    """The finished sweep's report of removing the side checkout at <path>,
    the one the command ran in, and deleting its quick/5-alpha branch."""
    return ("removed side checkout %s\nThis session's working directory was that side checkout,"
            " and it is gone - close this session.\ndeleted branch quick/5-alpha\n" % path)


def test_the_noun_s_prune_run_inside_the_side_checkout_it_removes_still_deletes_its_branch(
        capsys, monkeypatch, tmp_path, seed):
    clone, path = finished_in(tmp_path, seed, capsys, monkeypatch)

    assert module.run(["prune"], run_context(Git(), {}), gh=fake(seed), clock=archive_clock) == 0
    assert capsys.readouterr() == (swept_away(path), "")
    assert not has_branch(clone, "quick/5-alpha")


def test_the_noun_s_add_run_inside_a_side_checkout_its_sweep_removes_still_adds(
        capsys, monkeypatch, tmp_path, seed):
    clone, path = finished_in(tmp_path, seed, capsys, monkeypatch)
    beta = str(clone / ".orchestrator/checkouts/beta")

    assert module.run(["add", "beta"], run_context(Git(), {}), gh=fake(seed),
                      clock=archive_clock) == 0
    assert capsys.readouterr() == (beta + "\n", swept_away(path))
    assert run_git(beta, "rev-parse", "HEAD") == run_git(clone, "rev-parse", "main")


# An hour before archive_clock's time, past the merged-PR close's grace.
HOUR_BEFORE_THE_SWEEP = "2026-01-02T02:04:05Z"


def two_finished(tmp_path, seed, monkeypatch):
    """A clone whose default branch is uat (uat_default_clone) with two side
    checkouts, each on its finished flow's branch, the flow recording base
    uat and its PR merged there an hour before the sweep: the first in git's
    worktree order, its issue #5 closed, and the second, its issue #6 still
    open. The process is moved into the first: (the clone's root, the
    first's path, the second's path)."""
    clone = uat_default_clone(tmp_path)
    exclude_orchestrator(clone)
    for name in ("alpha", "beta"):
        side_checkout(clone, name)
    _, first, second = listed_order(clone)
    for path, issue, pr, state in ((first, 5, 9, "closed"), (second, 6, 10, "open")):
        branch = os.path.basename(path)
        run_git(path, "commit", "-q", "--allow-empty", "-m", "work")
        hold_flow(Path(path), slug=branch + "-flow", phase="done", branch=branch, base="uat",
                  pr=str(pr), issue=issue)
        seed.pr(pr, "merged", branch, "uat")
        seed.pr_head(pr, run_git(path, "rev-parse", "HEAD"))
        seed.pr_merged(pr, HOUR_BEFORE_THE_SWEEP, issue)
        seed.issue(issue, state)
    monkeypatch.chdir(first)
    return clone, first, second


def assert_both_swept(seed, first, second):
    """Both side checkouts are gone, and the second's issue is closed by a
    comment naming the default branch, uat."""
    assert (os.path.exists(first), os.path.exists(second)) == (False, False)
    assert seed.state_of(6) == "CLOSED"
    assert seed.comments_of(6) == [
        "Closed by the orchestrator: PR #10 merged into `uat` with `Closes #6`, but GitHub did"
        " not close this issue."]


@pytest.mark.parametrize("names_it", ["github", "origin-head"])
def test_prune_run_inside_the_first_checkout_it_removes_closes_the_second_s_missed_issue(
        capsys, monkeypatch, tmp_path, seed, names_it):
    clone, first, second = two_finished(tmp_path, seed, monkeypatch)
    run_git(clone, "remote", "set-url", "origin", GITHUB_ORIGIN["origin"])
    if names_it == "github":
        run_git(clone, "remote", "set-head", "origin", "--delete")
        seed.default_branch("uat\n")
    else:
        seed.fail("adapter_repo_default_branch", "HTTP 502")

    code, _, err = outcome(capsys, lambda: module.run(
        ["prune"], run_context(Git(), {}), gh=fake(seed), clock=archive_clock))

    assert (code, err) == (0, "")
    assert_both_swept(seed, first, second)


def test_a_github_limit_met_after_prune_removes_its_own_checkout_is_paused_under_the_main_one(
        capsys, monkeypatch, tmp_path, seed):
    clone, _, _ = two_finished(tmp_path, seed, monkeypatch)
    # The first checkout's issue is closed, so the one recorded PR the
    # merged-PR close reads is the second's, at its turn.
    seed.fail("adapter_pr_merged_closing", API_LIMIT)
    # A past reset, which the pause records as read, its hour cap being ahead.
    seed.quota("core", 0, 5000, 1700000000)
    env = {"ORCH_GH_FAKE_STORE": seed.store, "ORCH_AUTOPILOT": "1"}

    outcome(capsys, lambda: module.run(["prune"], run_context(Git(), env), clock=archive_clock))

    assert pause_of(clone).read_text() == "2023-11-14T22:13:20Z\n"


def test_a_github_limit_met_by_prune_s_one_state_read_is_paused_under_the_main_checkout(
        capsys, monkeypatch, tmp_path, seed):
    clone, first, second = two_finished(tmp_path, seed, monkeypatch)
    seed.fail("adapter_issues_state_labels", API_LIMIT)
    seed.quota("core", 0, 5000, 1700000000)
    env = {"ORCH_GH_FAKE_STORE": seed.store, "ORCH_AUTOPILOT": "1"}

    code, _, err = outcome(capsys, lambda: module.run(["prune"], run_context(Git(), env),
                                                      clock=archive_clock))

    assert (code, err) == (0, (
        "orch: could not read the state of issue(s) #5, #6: orch: GitHub API rate limit"
        " reached - it resets at 2023-11-14T22:13:20Z. An autopilot session ends its turn now and does not"
        " retry; the watcher picks the work up after the reset. - the merged-PR close skips"
        " them\n"))
    assert pause_of(clone).read_text() == "2023-11-14T22:13:20Z\n"
    assert seed.state_of(6) == "OPEN"
    assert (os.path.exists(first), os.path.exists(second)) == (False, False)


def test_add_run_inside_the_first_checkout_its_sweep_removes_closes_the_second_s_missed_issue(
        capsys, monkeypatch, tmp_path, seed):
    clone, first, second = two_finished(tmp_path, seed, monkeypatch)
    # Set, so add reads no default branch before its sweep does.
    run_git(clone, "config", "orchestrator.base", "uat")
    gamma = str(clone / ".orchestrator" / "checkouts" / "gamma")

    code, out, _ = outcome(capsys, lambda: module.run(
        ["add", "gamma"], run_context(Git(), {}), gh=fake(seed), clock=archive_clock))

    assert (code, out) == (0, gamma + "\n")
    assert_both_swept(seed, first, second)
    assert run_git(gamma, "rev-parse", "HEAD") == run_git(clone, "rev-parse", "uat")


# --- remove --------------------------------------------------------------------


def test_remove_archives_the_flow_into_the_main_checkout_removes_the_worktree_and_keeps_the_branch(
        capsys, monkeypatch, main, tmp_path):
    alpha = side_checkout(main, "alpha")
    done_flow(alpha, "alpha-flow")

    # The process's repository has no side checkout alpha to remove.
    assert from_elsewhere(capsys, monkeypatch, tmp_path, main, "remove", "alpha") == (0, (
        ".orchestrator/archive/%s-alpha-flow\nremoved side checkout %s\n" % (ARCHIVE_STAMP, alpha)),
        "")
    assert sorted(os.listdir(archived(main, "alpha-flow"))) == ["handoff", "state.json"]
    assert not alpha.exists()
    assert str(alpha) not in run_git(main, "worktree", "list")
    assert has_branch(main, "alpha")


def test_remove_normalises_the_slug_as_add_does(capsys, monkeypatch, main):
    side = side_checkout(main, "alpha-one")

    assert orch(capsys, monkeypatch, main, "remove", "Alpha One") == (
        0, "removed side checkout %s\n" % side, "")
    assert not side.exists()


def test_remove_from_inside_the_side_checkout_says_to_close_the_session(capsys, monkeypatch, main):
    alpha = side_checkout(main, "alpha")
    done_flow(alpha, "alpha-flow")

    assert orch(capsys, monkeypatch, alpha, "remove", "alpha") == (0, (
        "%s\nremoved side checkout %s\nThis session's working directory was that side checkout,"
        " and it is gone - close this session.\n" % (archived(main, "alpha-flow"), alpha)), "")


def test_remove_dies_when_the_main_checkout_cannot_be_read_before_judging_the_slug(
        capsys, monkeypatch, tmp_path):
    git = FakeGit(toplevel=str(tmp_path))
    git.seed("main_checkout", answer=None)

    assert orch(capsys, monkeypatch, tmp_path, "remove", "nosuch", git=git) == (
        1, "", "orch: could not read the checkouts - git worktree list failed\n")


@pytest.mark.parametrize("make", ["absent", "directory"])
def test_remove_refuses_an_unknown_slug(capsys, monkeypatch, main, make):
    path = main / ".orchestrator" / "checkouts" / "nosuch"
    if make == "directory":
        path.mkdir(parents=True)

    assert orch(capsys, monkeypatch, main, "remove", "nosuch") == (
        1, "", "orch: no side checkout nosuch at %s\n" % path)


def test_remove_refuses_an_unmarked_worktree_even_a_dirty_one_moving_nothing(
        capsys, monkeypatch, main):
    unmarked = worktree_add(main, main / ".orchestrator" / "checkouts" / "unmarked", "--detach")
    done_flow(unmarked, "unmarked-flow")
    (unmarked / "wip.txt").write_text("wip\n")

    assert orch(capsys, monkeypatch, main, "remove", "unmarked") == (1, "", (
        "orch: %s carries no side-checkout marker - it is not the plugin's to remove, so it is"
        " left alone\n" % unmarked))
    assert (unmarked / ".orchestrator" / "state.json").is_file()
    assert not (main / ".orchestrator" / "archive").exists()


DIRTY = ("orch: side checkout %s has uncommitted changes or untracked files - commit or discard"
         " them first; it is never removed with force\n")


@pytest.mark.parametrize("dirt", ["untracked", "modified"])
def test_remove_refuses_a_dirty_side_checkout_moving_nothing(capsys, monkeypatch, main, dirt):
    alpha = side_checkout(main, "alpha")
    done_flow(alpha, "alpha-flow")
    if dirt == "untracked":
        (alpha / "wip.txt").write_text("wip\n")
    else:
        (alpha / "a.txt").write_text("changed\n")

    assert orch(capsys, monkeypatch, main, "remove", "alpha") == (1, "", DIRTY % alpha)
    assert (alpha / ".orchestrator" / "state.json").is_file()
    assert not (main / ".orchestrator" / "archive").exists()


def ticket_left(side, n):
    return worktree_add(side, wt_dir(side, n), "-b", "alpha--t%d" % n)


def ticket_refusal(side, n, ticket):
    return ("orch: ticket worktrees are left under %s - moving them would break git's record of"
            " them:\n       %s (orch.sh ticket-worktree remove %d)\n"
            "     Remove each with orch.sh ticket-worktree remove <n> first.\n" % (side, ticket, n))


@pytest.mark.parametrize("flow", [False, True], ids=["no-flow", "flow"])
def test_remove_refuses_while_ticket_worktrees_are_left_moving_nothing(
        capsys, monkeypatch, main, flow):
    alpha = side_checkout(main, "alpha")
    if flow:
        done_flow(alpha, "alpha-flow")
    ticket = ticket_left(alpha, 7)

    assert orch(capsys, monkeypatch, main, "remove", "alpha") == (
        1, "", ticket_refusal(alpha, 7, ticket))
    assert alpha.exists() and ticket.exists()
    assert (alpha / ".orchestrator" / "state.json").is_file() == flow
    assert not (main / ".orchestrator" / "archive").exists()
    assert has_branch(main, "alpha")


def test_remove_whose_archive_fails_removes_nothing_and_relays_the_error_with_one_prefix(
        capsys, monkeypatch, main):
    alpha = side_checkout(main, "alpha")
    done_flow(alpha, "alpha-flow")
    block_archive(main)

    assert orch(capsys, monkeypatch, main, "remove", "alpha") == (1, "", (
        "orch: could not create the archive directory %s - nothing was archived\n"
        % archived(main, "alpha-flow")))
    assert (alpha / ".orchestrator" / "state.json").is_file()


def test_remove_whose_worktree_removal_fails_keeps_the_archive_worktree_and_branch(
        capsys, monkeypatch, main):
    alpha = side_checkout(main, "alpha")
    done_flow(alpha, "alpha-flow")
    run_git(main, "worktree", "lock", str(alpha))

    code, out, err = orch(capsys, monkeypatch, main, "remove", "alpha")
    assert (code, out) == (1, ".orchestrator/archive/%s-alpha-flow\n" % ARCHIVE_STAMP)
    assert err.startswith("orch: could not remove side checkout %s: " % alpha)
    assert err.endswith(" - left as it stands. Commit or discard its changes, then run orch.sh"
                        " side-checkout remove alpha.\n")
    assert (archived(main, "alpha-flow") / "state.json").is_file()
    assert alpha.exists() and has_branch(main, "alpha")
