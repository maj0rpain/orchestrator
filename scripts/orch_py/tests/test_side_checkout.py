"""The side-checkout concept module's teardown - archive-then-remove, called
directly - and add, the issue lookup and the sweep, against real
repositories under tmp_path: git's worktree semantics are git's, so no fake
models them; of the git-reading cases, only the teardown's unreadable
worktree list runs on FakeGit, as a real repository's cannot be made to fail
there. Each message is the one the bash side-checkout noun gave, verbatim."""
from __future__ import annotations

import os

import pytest

from conftest import (ARCHIVE_STAMP, archive_clock, archive_main, committed, died_of, done_flow,
                      fake, origin_clone, refusal_of, run_git, side_checkout, worktree_add)
from orch.checkout import BoundCheckout
from orch.git import FakeGit, Git
from orch.side_checkout import (
    SideCheckoutRun,
    side_checkout_add,
    side_checkout_archive_and_remove,
    side_checkout_for_issue,
    side_checkout_prune,
)


@pytest.fixture
def main(tmp_path):
    return archive_main(tmp_path)


def archive_and_remove(main, path, policy, here=None, git=None, root=None):
    """side_checkout_archive_and_remove on the side checkout at <path>,
    handed as <root>, a path relative to <path> (<path> itself when None),
    run from <here> (the main checkout when None) on <git> (a real adapter
    in the main checkout when None): whether the worktree was removed."""
    git = Git(cwd=str(main)) if git is None else git
    here = str(main if here is None else here)
    side = (BoundCheckout.at(git, str(path)) if root is None
            else BoundCheckout.at(git.at(str(path)), root))
    return side_checkout_archive_and_remove(
        BoundCheckout.at(git, str(main)), side, here, policy, str(main), archive_clock)


def test_a_removal_from_inside_the_side_checkout_says_to_close_the_session(main, capsys):
    sc = side_checkout(main, "alpha")

    assert archive_and_remove(main, sc, "die", here=sc / "sub") is True
    assert capsys.readouterr().out == (
        "removed side checkout %s\nThis session's working directory was that side"
        " checkout, and it is gone - close this session.\n" % sc)


def test_a_removal_handed_a_relative_root_from_inside_it_says_to_close_the_session(
        main, capsys):
    sc = side_checkout(main, "alpha")

    assert archive_and_remove(main, sc, "die", here=sc / "sub", root=".") is True
    assert capsys.readouterr().out == (
        "removed side checkout .\nThis session's working directory was that side"
        " checkout, and it is gone - close this session.\n")


def refusal(sc, root=None):
    """git's refusal to remove the side checkout at <sc>, dirty, handed as
    <root> (<sc> itself when None): the teardown's message."""
    return ("orch: could not remove side checkout %s: fatal: '%s' contains modified or"
            " untracked files, use --force to delete it - left as it stands. Commit or"
            " discard its changes, then run orch.sh side-checkout remove alpha.\n"
            % (sc if root is None else root, sc))


def test_a_refused_removal_handed_a_relative_root_under_die_names_it_as_given(main, capsys):
    sc = side_checkout(main, "alpha")
    (sc / "wip.txt").write_text("wip\n")

    code, _, err = died_of(capsys, lambda: archive_and_remove(main, sc, "die", root="."))
    assert (code, err) == (1, refusal(sc, "."))
    assert (sc / "wip.txt").is_file()


def test_a_refused_removal_handed_a_relative_root_under_warn_names_it_as_given(main, capsys):
    sc = side_checkout(main, "alpha")
    (sc / "wip.txt").write_text("wip\n")

    assert (archive_and_remove(main, sc, "warn", root="."), capsys.readouterr()) == (
        False, ("", refusal(sc, ".")))
    assert (sc / "wip.txt").is_file()


def test_a_refused_removal_under_die_dies_with_the_same_message(main, capsys):
    sc = side_checkout(main, "alpha")
    (sc / "wip.txt").write_text("wip\n")

    code, _, err = died_of(capsys, lambda: archive_and_remove(main, sc, "die"))
    assert (code, err) == (1, refusal(sc))
    assert (sc / "wip.txt").is_file()


def test_the_teardown_site_archives_the_flow_removes_the_checkout_and_gives_true(
        main, capsys):
    sc = side_checkout(main, "alpha")
    done_flow(sc, "alpha-flow")

    assert (archive_and_remove(main, sc, "warn"), capsys.readouterr()) == (True, (
        ".orchestrator/archive/%s-alpha-flow\nremoved side checkout %s\n" % (ARCHIVE_STAMP, sc),
        ""))


def test_the_teardown_site_whose_removal_git_refuses_under_warn_gives_false(main, capsys):
    sc = side_checkout(main, "alpha")
    done_flow(sc, "alpha-flow")
    (sc / "wip.txt").write_text("wip\n")

    assert (archive_and_remove(main, sc, "warn"), capsys.readouterr()) == (False, (
        ".orchestrator/archive/%s-alpha-flow\n" % ARCHIVE_STAMP, refusal(sc)))


def test_the_teardown_site_raises_the_ticket_worktree_refusal_for_a_checkout_with_no_flow(
        main, capsys):
    sc = side_checkout(main, "alpha")
    ticket = worktree_add(sc, sc / ".orchestrator" / "worktrees" / "t7", "-b", "alpha--t7")

    assert refusal_of(lambda: archive_and_remove(main, sc, "warn")) == (
        "ticket worktrees are left under %s - moving them would break git's record of them"
        % sc, ("       %s (orch.sh ticket-worktree remove 7)" % ticket,
               "     Remove each with orch.sh ticket-worktree remove <n> first."))
    assert (capsys.readouterr(), sc.exists()) == (("", ""), True)


def test_the_teardown_site_handed_a_relative_root_names_it_as_given_refusing_a_flow_less_one(
        main, capsys):
    sc = side_checkout(main, "alpha")
    ticket = worktree_add(sc, sc / ".orchestrator" / "worktrees" / "t7", "-b", "alpha--t7")

    assert refusal_of(lambda: archive_and_remove(main, sc, "warn", root=".")) == (
        "ticket worktrees are left under . - moving them would break git's record of them",
        ("       %s (orch.sh ticket-worktree remove 7)" % ticket,
         "     Remove each with orch.sh ticket-worktree remove <n> first."))
    assert (capsys.readouterr(), sc.exists()) == (("", ""), True)


def test_the_teardown_site_handed_a_relative_root_archives_its_flow_and_removes_it(
        main, capsys):
    sc = side_checkout(main, "alpha")
    done_flow(sc, "alpha-flow")

    assert (archive_and_remove(main, sc, "warn", root="."), capsys.readouterr()) == (True, (
        ".orchestrator/archive/%s-alpha-flow\nremoved side checkout .\n" % ARCHIVE_STAMP, ""))
    assert not sc.exists()


def test_the_teardown_site_refuses_a_flow_less_checkout_whose_worktree_list_is_unreadable(
        tmp_path, capsys):
    root, sc = str(tmp_path), str(tmp_path / ".orchestrator" / "checkouts" / "alpha")
    os.makedirs(sc)
    # The removal would go through, so only the refusal keeps the worktree;
    # the worktree list, never seeded, cannot be read.
    unread = FakeGit(toplevel=root)
    unread.seed("worktree_remove", sc, answer=None)

    assert refusal_of(lambda: archive_and_remove(root, sc, "warn", git=unread)) == (
        "could not read the checkouts - git worktree list failed", ())
    assert (capsys.readouterr(), os.path.isdir(sc)) == (("", ""), True)


@pytest.fixture
def cloned(tmp_path, seed):
    """A clone of a bare origin, main checked out with one commit pushed, and
    the default branch seeded as main: the clone's root."""
    origin, clone_root = tmp_path / "origin.git", tmp_path.resolve() / "clone"
    origin_clone(origin, clone_root, "main")
    run_git(clone_root, "checkout", "-qb", "main")
    committed(clone_root, {"a.txt": "a\n"}, "first")
    run_git(clone_root, "push", "-q", "origin", "main")
    seed.default_branch("main\n")
    return clone_root


def run_on(seed, git, root):
    """The side-checkout run on the git adapter <git> from the checkout at
    <root>, the gh fake on <seed>'s store, stamped by archive_clock."""
    return SideCheckoutRun.of(fake(seed), git, {}, root, archive_clock)


def test_a_run_of_holds_the_environment_root_clock_and_here_on_a_carrier_of_its_adapters():
    gh, git, pin, env = object(), object(), object(), {"GH_REPO": "o/r"}

    side_run = SideCheckoutRun.of(gh, git, env, "/root", archive_clock, pin=pin, here="/here")

    assert (side_run.env, side_run.root, side_run.clock, side_run.here, side_run.git,
            side_run.adapters.pin, side_run.gh) == (env, "/root", archive_clock, "/here", git,
                                                    pin, gh)


def test_a_run_of_without_a_pin_pins_the_repo_over_the_environment_the_run_holds():
    side_run = SideCheckoutRun.of(object(), FakeGit(), {"GH_REPO": "o/r"}, "/root", archive_clock)

    assert side_run.adapters.pin.env is side_run.env


def test_a_side_checkout_added_for_an_issue_is_found_for_it_then_swept_once_merged(
        cloned, seed, capsys):
    git = Git(cwd=str(cloned))
    side_run = run_on(seed, git, str(cloned))

    path = side_checkout_add(["alpha", "--issue", "5"], side_run)

    assert capsys.readouterr().out == path + "\n"
    assert (run_git(path, "branch", "--show-current"), run_git(path, "rev-parse", "HEAD")) \
        == ("", run_git(cloned, "rev-parse", "refs/remotes/origin/main"))
    assert side_checkout_for_issue(git, "5") == path \
        == str(cloned / ".orchestrator/checkouts/alpha")
    run_git(path, "checkout", "-qb", "quick/5-alpha")
    run_git(path, "commit", "-q", "--allow-empty", "-m", "work")
    seed.pr(9, "merged", "quick/5-alpha", "main")
    seed.pr_head(9, run_git(path, "rev-parse", "HEAD"))
    seed.issue(5, "closed")

    assert side_checkout_prune([], side_run) == 0
    assert capsys.readouterr() == (
        "removed side checkout %s\ndeleted branch quick/5-alpha\n" % path, "")
    assert side_checkout_for_issue(git, "5") is None
    assert not os.path.exists(path)


@pytest.fixture
def pushed(cloned):
    """The cloned repository, its origin's main moved on past the clone's
    remote ref, and a stray local branch named origin/main at the first
    commit: the clone's root, and the moved tip."""
    clone_root = cloned
    run_git(clone_root, "fetch", "-q", "origin")
    run_git(clone_root, "commit", "-q", "--allow-empty", "-m", "main moves on")
    moved = run_git(clone_root, "rev-parse", "HEAD")
    run_git(clone_root, "push", "-q", "origin", "main")
    run_git(clone_root, "reset", "-q", "--hard", "HEAD~1")
    run_git(clone_root, "branch", "origin/main", "HEAD")
    return clone_root, moved


def test_add_from_a_side_checkout_nests_under_the_main_checkout_at_origin_s_fetched_tip(
        pushed, seed, capsys):
    clone_root, moved = pushed
    first = side_checkout_add(["first"], run_on(seed, Git(cwd=str(clone_root)),
                                                str(clone_root)))
    capsys.readouterr()

    path = side_checkout_add(["second"], run_on(seed, Git(cwd=first), first))

    assert path == str(clone_root / ".orchestrator" / "checkouts" / "second")
    assert run_git(path, "rev-parse", "HEAD") == moved
    assert (run_git(path, "rev-parse", "--show-toplevel"),
            run_git(clone_root, "status", "--porcelain")) == (path, "")

