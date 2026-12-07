"""The side-checkout concept module's archive and teardown - archive_root,
archive_flow, and archive-then-remove with its or-exit wrapper - and add, the
issue lookup and the sweep, against real repositories under tmp_path: git's
worktree semantics are git's, so no fake models them. Each message is the one
the bash side-checkout noun gave, verbatim."""
from __future__ import annotations

import errno
import os

import pytest

from conftest import (ARCHIVE_STAMP, archive_clock, archive_main, archived, committed, died_of,
                      done_flow, fake, hold_flow, origin_clone, refuse_rename, run_git,
                      side_checkout, worktree_add)
from orch.git import Git
from orch.side_checkout import (
    SideCheckoutRun,
    archive_flow,
    archive_root,
    side_checkout_add,
    side_checkout_archive_and_remove_or_exit,
    side_checkout_for_issue,
    side_checkout_prune,
)


@pytest.fixture
def main(tmp_path):
    return archive_main(tmp_path)


def tear_down(main, path, policy, here=None):
    """side_checkout_archive_and_remove_or_exit on the side checkout at
    <path>, run from <here> (the main checkout when None): its status."""
    here = str(main if here is None else here)
    return side_checkout_archive_and_remove_or_exit(
        Git(cwd=str(main)), str(path), str(main), here, policy, str(main), archive_clock)


def archive_in_place(main, capsys):
    """archive_flow on the main checkout <main>'s flow, archived in place and
    shown from <main>, which must die: its (exit code, stdout, stderr)."""
    return died_of(capsys, lambda: archive_flow(
        Git(cwd=str(main)), str(main), str(main), str(main), archive_clock))


def test_a_removal_from_inside_the_side_checkout_says_to_close_the_session(main, capsys):
    sc = side_checkout(main, "alpha")

    assert tear_down(main, sc, "die", here=sc / "sub") == 0
    assert capsys.readouterr().out == (
        "removed side checkout %s\nThis session's working directory was that side"
        " checkout, and it is gone - close this session.\n" % sc)


def refusal(sc):
    return ("orch: could not remove side checkout %s: fatal: '%s' contains modified or"
            " untracked files, use --force to delete it - left as it stands. Commit or"
            " discard its changes, then run orch.sh side-checkout remove alpha.\n" % (sc, sc))


def test_a_refused_removal_under_die_dies_with_the_same_message(main, capsys):
    sc = side_checkout(main, "alpha")
    (sc / "wip.txt").write_text("wip\n")

    code, _, err = died_of(capsys, lambda: tear_down(main, sc, "die"))
    assert (code, err) == (1, refusal(sc))
    assert (sc / "wip.txt").is_file()


def block_archive(main):
    """A file where <main>'s archive directory goes, so none can be made."""
    (main / ".orchestrator").mkdir(exist_ok=True)
    (main / ".orchestrator" / "archive").write_text("")


def test_an_archive_directory_that_cannot_be_made_archives_nothing(main, capsys):
    done_flow(main, "first")
    block_archive(main)
    before = (main / ".orchestrator" / "state.json").read_text()

    code, out, err = archive_in_place(main, capsys)
    assert (code, out, err) == (1, "", (
        "orch: could not create the archive directory %s - nothing was archived\n"
        % archived(main, "first")))
    assert (main / ".orchestrator" / "state.json").read_text() == before


def archive_into_main(main, root):
    """archive_flow on the flow in the checkout at <root>, into the main
    checkout <main>'s archive, shown from <main>: the directory it gives."""
    return archive_flow(Git(cwd=str(main)), str(root), str(main), str(main), archive_clock)


def test_two_same_second_archives_of_one_slug_get_a_directory_each(main):
    sc = side_checkout(main, "alpha")
    hold_flow(main, slug="first", phase="done", issue=1)
    hold_flow(sc, slug="first", phase="done", issue=2)
    main_state = (main / ".orchestrator" / "state.json").read_text()
    side_state = (sc / ".orchestrator" / "state.json").read_text()

    archive_into_main(main, main)
    assert archive_into_main(main, sc) == ".orchestrator/archive/%s-first-2" % ARCHIVE_STAMP
    assert ((archived(main, "first") / "state.json").read_text(),
            (archived(main, "first-2") / "state.json").read_text()) == (main_state, side_state)


def test_a_pre_existing_archive_directory_leaves_the_archive_whole_in_a_fresh_one(main):
    taken = archived(main, "first") / "spec-rounds" / "round-1"
    taken.mkdir(parents=True)
    (taken / "kept.md").write_text("kept\n")
    done_flow(main, "first")
    (main / ".orchestrator" / "spec-rounds" / "round-1").mkdir(parents=True)
    (main / ".orchestrator" / "spec-rounds" / "round-1" / "mine.md").write_text("mine\n")

    archive_into_main(main, main)
    assert ([str(p.relative_to(archived(main, "first-2")))
             for p in sorted(archived(main, "first-2").rglob("*"))],
            [str(p.relative_to(archived(main, "first")))
             for p in sorted(archived(main, "first").rglob("*"))]) == (
        ["handoff", "handoff/spec.md", "spec-rounds", "spec-rounds/round-1",
         "spec-rounds/round-1/mine.md", "state.json"],
        ["spec-rounds", "spec-rounds/round-1", "spec-rounds/round-1/kept.md"])


def test_a_taken_name_whose_next_cannot_be_made_dies_naming_it_archiving_nothing(
        main, monkeypatch, capsys):
    done_flow(main, "first")
    archived(main, "first").mkdir(parents=True)
    before = (main / ".orchestrator" / "state.json").read_text()
    real_mkdir = os.mkdir

    def refused_mkdir(path, *args, **kwargs):
        if path == str(archived(main, "first-2")):
            raise PermissionError(errno.EACCES, "Permission denied", path)
        return real_mkdir(path, *args, **kwargs)

    monkeypatch.setattr(os, "mkdir", refused_mkdir)
    code, out, err = archive_in_place(main, capsys)
    assert (code, out, err) == (1, "", (
        "orch: could not create the archive directory %s - nothing was archived\n"
        % archived(main, "first-2")))
    assert (main / ".orchestrator" / "state.json").read_text() == before


def test_a_move_failing_partway_names_what_moved_and_what_was_left(
        main, monkeypatch, capsys):
    done_flow(main, "first")
    (main / ".orchestrator" / "notes.md").write_text("n\n")
    refuse_rename(monkeypatch, main / ".orchestrator" / "handoff")
    orch, dest = main / ".orchestrator", archived(main, "first")

    code, out, err = archive_in_place(main, capsys)
    assert (code, out, err) == (1, "", (
        "orch: could not move %s/handoff into %s - moved there: nothing; left in place:"
        " %s/handoff %s/notes.md %s/state.json\n" % (orch, dest, orch, orch, orch)))


def test_a_move_failing_after_some_moved_leaves_them_moved_and_the_state_in_place(
        main, monkeypatch, capsys):
    done_flow(main, "first")
    (main / ".orchestrator" / "a-notes.md").write_text("n\n")
    refuse_rename(monkeypatch, main / ".orchestrator" / "handoff")
    orch, dest = main / ".orchestrator", archived(main, "first")

    code, _, err = archive_in_place(main, capsys)
    assert (code, err) == (1, (
        "orch: could not move %s/handoff into %s - moved there: %s/a-notes.md; left in"
        " place: %s/handoff %s/state.json\n" % (orch, dest, orch, orch, orch)))
    assert (dest / "a-notes.md").is_file()
    assert (orch / "state.json").is_file()


def test_a_side_checkout_whose_archive_cannot_be_made_keeps_the_worktree(main, capsys):
    sc = side_checkout(main, "alpha")
    done_flow(sc, "second")
    block_archive(main)

    code, out, err = died_of(capsys, lambda: tear_down(main, sc, "die"))
    assert (code, out, err) == (1, "", (
        "orch: could not create the archive directory %s - nothing was archived\n"
        % archived(main, "second")))
    assert (sc / ".orchestrator" / "state.json").is_file()


def test_a_hand_made_worktree_archives_in_place(main, tmp_path):
    hand = worktree_add(main, tmp_path.resolve() / "hand", "-b", "hand")

    assert archive_root(Git(cwd=str(main)), str(hand)) == str(hand)


def test_no_archive_root_when_the_checkouts_cannot_be_read(tmp_path):
    assert archive_root(Git(cwd=str(tmp_path)), str(tmp_path)) is None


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


def test_a_side_checkout_added_for_an_issue_is_found_for_it_then_swept_once_merged(
        cloned, seed, capsys):
    git = Git(cwd=str(cloned))
    side_run = SideCheckoutRun(fake(seed), git, {}, str(cloned), archive_clock)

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
    first = side_checkout_add(["first"], SideCheckoutRun(
        fake(seed), Git(cwd=str(clone_root)), {}, str(clone_root), archive_clock))
    capsys.readouterr()

    path = side_checkout_add(["second"], SideCheckoutRun(
        fake(seed), Git(cwd=first), {}, first, archive_clock))

    assert path == str(clone_root / ".orchestrator" / "checkouts" / "second")
    assert run_git(path, "rev-parse", "HEAD") == moved
    assert (run_git(path, "rev-parse", "--show-toplevel"),
            run_git(clone_root, "status", "--porcelain")) == (path, "")

