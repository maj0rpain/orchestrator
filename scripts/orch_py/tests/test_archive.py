"""The archive noun: in the main checkout the flow is archived in place,
refused while a ticket worktree is left; in a side checkout it is archived
into the main checkout's archive and then the worktree is removed, a refused
removal kept and warned of with exit 0 (ADR-0037). Then the archive concept
the noun owns, archive_flow and archive_root called directly: the home
archive_root resolves, the archive directory and the move. Run
in-process from the checkout - or, for a handed checkout, from another
repository's directory - against real repositories under tmp_path, since
git's worktree semantics are git's; only the failed checkout reads run
against FakeGit.
Every expected text is a literal of the noun's output, byte for byte."""
from __future__ import annotations

import os

import pytest

from conftest import (ARCHIVE_STAMP, STEP_ROWS, archive_clock, archive_main, archived,
                      archived_clash, block_archive, died_of, done_flow, files_under, fresh_loaded,
                      hold_flow, move_elsewhere, refusal_of, refuse, run_git, side_checkout,
                      worktree_add)
from orch import archive
from orch.archive import archive_flow, archive_root
from orch.checkout import BoundCheckout
from orch.cli import run_context
from orch.git import FakeGit, Git


@pytest.fixture
def main(tmp_path):
    return archive_main(tmp_path)


def orch_archive(at, monkeypatch, env=None, git=None):
    """`orch.sh archive` in-process, run from the directory <at>, in a
    context made there under <env> (empty when None): its exit code."""
    monkeypatch.chdir(at)
    return archive.run([], run_context(Git() if git is None else git,
                                       {} if env is None else env), clock=archive_clock)


def test_archive_in_the_main_checkout_moves_the_flow_in_place(main, monkeypatch, capsys):
    done_flow(main, "my-feature")
    (main / ".orchestrator" / "review-pass" / "b").mkdir(parents=True)

    assert orch_archive(main, monkeypatch) == 0
    assert capsys.readouterr() == (".orchestrator/archive/%s-my-feature\n" % ARCHIVE_STAMP, "")
    assert sorted(p.name for p in archived(main, "my-feature").iterdir()) == [
        "handoff", "state.json"]
    assert sorted(p.name for p in (main / ".orchestrator").iterdir()) == [
        "archive", "review-pass"]


def test_archive_from_another_directory_moves_the_handed_checkout_s_flow_in_place(
        main, monkeypatch, capsys, tmp_path):
    # The process's repository lists no worktree but its own, so the handed
    # checkout would be found in no checkout there.
    done_flow(main, "my-feature")
    move_elsewhere(tmp_path, monkeypatch)

    assert archive.run([], run_context(Git(), {}, str(main)), clock=archive_clock) == 0
    assert capsys.readouterr() == (".orchestrator/archive/%s-my-feature\n" % ARCHIVE_STAMP, "")
    assert sorted(p.name for p in archived(main, "my-feature").iterdir()) == [
        "handoff", "state.json"]


def test_archive_refuses_while_a_ticket_worktree_is_left(main, monkeypatch, capsys):
    done_flow(main, "my-feature")
    t4 = worktree_add(main, main / ".orchestrator" / "worktrees" / "t4", "-b", "f--t4")
    t5 = worktree_add(main, main / ".orchestrator" / "worktrees" / "t5", "-b", "f--t5")

    assert died_of(capsys, lambda: orch_archive(main, monkeypatch)) == (1, "", (
        "orch: ticket worktrees are left under %s - moving them would break git's record of"
        " them:\n       %s (orch.sh ticket-worktree remove 4)\n"
        "       %s (orch.sh ticket-worktree remove 5)\n"
        "     Remove each with orch.sh ticket-worktree remove <n> first.\n" % (main, t4, t5)))
    assert (main / ".orchestrator" / "state.json").is_file()
    assert not (main / ".orchestrator" / "archive").exists()
    assert run_git(t4, "rev-parse", "--show-toplevel") == str(t4)


def test_archive_handed_a_relative_root_names_it_as_given_when_it_refuses(
        main, monkeypatch, capsys):
    done_flow(main, "my-feature")
    t4 = worktree_add(main, main / ".orchestrator" / "worktrees" / "t4", "-b", "f--t4")
    monkeypatch.chdir(main.parent)

    assert died_of(capsys, lambda: archive.run([], run_context(Git(), {}, "main"),
                                               clock=archive_clock)) == (1, "", (
        "orch: ticket worktrees are left under main - moving them would break git's record of"
        " them:\n       %s (orch.sh ticket-worktree remove 4)\n"
        "     Remove each with orch.sh ticket-worktree remove <n> first.\n" % t4))
    assert (main / ".orchestrator" / "state.json").is_file()


def test_archive_handed_a_relative_root_names_its_flow_s_files_under_it_when_a_move_fails(
        main, monkeypatch, capsys):
    done_flow(main, "my-feature")
    refuse(monkeypatch, "rename", main / ".orchestrator" / "handoff")
    monkeypatch.chdir(main.parent)

    assert died_of(capsys, lambda: archive.run([], run_context(Git(), {}, "main"),
                                               clock=archive_clock)) == (1, "", (
        "orch: could not move main/.orchestrator/handoff into main/.orchestrator/archive/%s-"
        "my-feature - moved there: nothing; left in place: main/.orchestrator/handoff"
        " main/.orchestrator/state.json\n" % ARCHIVE_STAMP))


def test_archive_handed_a_relative_root_names_the_archive_directory_it_cannot_make_under_it(
        main, monkeypatch, capsys):
    done_flow(main, "my-feature")
    block_archive(main)
    monkeypatch.chdir(main.parent)

    assert died_of(capsys, lambda: archive.run([], run_context(Git(), {}, "main"),
                                               clock=archive_clock)) == (1, "", (
        "orch: could not create the archive directory main/.orchestrator/archive/%s-my-feature"
        " - nothing was archived\n" % ARCHIVE_STAMP))


def test_archive_handed_a_relative_root_through_an_adapter_bound_elsewhere_archives_its_flow(
        main, monkeypatch, capsys, tmp_path):
    # Relative to the process's directory, "main" names no checkout: only the
    # adapter, bound at main's parent, resolves it.
    done_flow(main, "my-feature")
    move_elsewhere(tmp_path, monkeypatch)

    assert archive.run([], run_context(Git(cwd=str(main.parent)), {}, "main"),
                       clock=archive_clock) == 0
    assert capsys.readouterr() == (".orchestrator/archive/%s-my-feature\n" % ARCHIVE_STAMP, "")
    assert sorted(p.name for p in archived(main, "my-feature").iterdir()) == [
        "handoff", "state.json"]


def test_archive_in_a_side_checkout_archives_into_the_main_checkout_then_removes_it(
        main, monkeypatch, capsys):
    sc = side_checkout(main, "alpha")
    done_flow(sc, "second")

    assert orch_archive(sc, monkeypatch) == 0
    assert capsys.readouterr() == (
        "%s\nremoved side checkout %s\nThis session's working directory was that side"
        " checkout, and it is gone - close this session.\n" % (archived(main, "second"), sc),
        "")
    assert sorted(p.name for p in archived(main, "second").iterdir()) == [
        "handoff", "state.json"]
    assert not sc.exists()
    assert str(sc) not in run_git(main, "worktree", "list")


def test_archive_in_a_side_checkout_handed_a_relative_root_archives_it_then_removes_it(
        main, monkeypatch, capsys):
    sc = side_checkout(main, "alpha")
    done_flow(sc, "second")
    monkeypatch.chdir(sc.parent)

    assert archive.run([], run_context(Git(), {}, "alpha"), clock=archive_clock) == 0
    assert capsys.readouterr() == (
        "%s\nremoved side checkout alpha\n" % archived(main, "second"), "")
    assert sorted(p.name for p in archived(main, "second").iterdir()) == [
        "handoff", "state.json"]
    assert str(sc) not in run_git(main, "worktree", "list")


def test_archive_in_a_side_checkout_handed_a_relative_root_from_inside_it_says_to_close_it(
        main, monkeypatch, capsys):
    sc = side_checkout(main, "alpha")
    done_flow(sc, "second")
    monkeypatch.chdir(sc)

    assert archive.run([], run_context(Git(), {}, "."), clock=archive_clock) == 0
    assert capsys.readouterr() == (
        "%s\nremoved side checkout .\nThis session's working directory was that side"
        " checkout, and it is gone - close this session.\n" % archived(main, "second"), "")
    assert not sc.exists()


def test_a_side_checkout_handed_a_relative_root_names_its_flow_s_files_under_it_when_a_move_fails(
        main, monkeypatch, capsys, tmp_path):
    # Relative to the process's directory, "alpha" names no checkout: only the
    # adapter, bound at the side checkouts' directory, resolves it.
    sc = side_checkout(main, "alpha")
    done_flow(sc, "second")
    refuse(monkeypatch, "rename", sc / ".orchestrator" / "handoff")
    move_elsewhere(tmp_path, monkeypatch)
    context = run_context(Git(cwd=str(sc.parent)), {}, "alpha")

    assert died_of(capsys, lambda: archive.run([], context, clock=archive_clock)) == (1, "", (
        "orch: could not move alpha/.orchestrator/handoff into %s - moved there: nothing; left"
        " in place: alpha/.orchestrator/handoff alpha/.orchestrator/state.json\n"
        % archived(main, "second")))
    assert str(sc) in run_git(main, "worktree", "list")


def test_a_refused_removal_keeps_the_side_checkout_warns_and_exits_0(
        main, monkeypatch, capsys):
    sc = side_checkout(main, "alpha")
    done_flow(sc, "second")
    (sc / "wip.txt").write_text("wip\n")

    assert orch_archive(sc, monkeypatch) == 0
    assert capsys.readouterr() == (
        "%s\n" % archived(main, "second"),
        "orch: could not remove side checkout %s: fatal: '%s' contains modified or"
        " untracked files, use --force to delete it - left as it stands. Commit or"
        " discard its changes, then run orch.sh side-checkout remove alpha.\n" % (sc, sc))
    assert (archived(main, "second") / "state.json").is_file()
    assert (sc / "wip.txt").is_file()
    assert str(sc) in run_git(main, "worktree", "list")


def test_a_side_checkout_whose_move_fails_is_kept_and_archive_dies(main, monkeypatch, capsys):
    sc = side_checkout(main, "alpha")
    done_flow(sc, "second")
    orch = sc / ".orchestrator"
    refuse(monkeypatch, "rename", orch / "handoff")

    assert died_of(capsys, lambda: orch_archive(sc, monkeypatch)) == (1, "", (
        "orch: could not move %s/handoff into %s - moved there: nothing; left in place:"
        " %s/handoff %s/state.json\n" % (orch, archived(main, "second"), orch, orch)))
    assert (orch / "state.json").is_file()
    assert str(sc) in run_git(main, "worktree", "list")


def test_a_side_checkout_with_a_ticket_worktree_left_is_kept_and_archive_dies_naming_it(
        main, monkeypatch, capsys):
    sc = side_checkout(main, "alpha")
    done_flow(sc, "second")
    t7 = worktree_add(sc, sc / ".orchestrator" / "worktrees" / "t7", "-b", "second--t7")

    assert died_of(capsys, lambda: orch_archive(sc, monkeypatch)) == (1, "", (
        "orch: ticket worktrees are left under %s - moving them would break git's record of"
        " them:\n       %s (orch.sh ticket-worktree remove 7)\n"
        "     Remove each with orch.sh ticket-worktree remove <n> first.\n" % (sc, t7)))
    assert (sc / ".orchestrator" / "state.json").is_file()
    assert not (main / ".orchestrator" / "archive").exists()
    assert str(sc) in run_git(main, "worktree", "list")


def test_a_side_checkout_whose_archive_directory_cannot_be_made_is_kept_and_archive_dies(
        main, monkeypatch, capsys):
    sc = side_checkout(main, "alpha")
    done_flow(sc, "second")
    block_archive(main)

    assert died_of(capsys, lambda: orch_archive(sc, monkeypatch)) == (1, "", (
        "orch: could not create the archive directory %s - nothing was archived\n"
        % archived(main, "second")))
    assert (sc / ".orchestrator" / "state.json").is_file()
    assert str(sc) in run_git(main, "worktree", "list")


def test_with_no_active_flow_archive_dies_naming_the_host_s_start_command(
        main, monkeypatch, capsys):
    assert died_of(capsys, lambda: orch_archive(main, monkeypatch, {"CLAUDECODE": "1"})) == (
        1, "",
        "orch: no active flow (.orchestrator/state.json not found). Run /orchestrator:start"
        " first.\n")
    assert not (main / ".orchestrator" / "archive").exists()


def test_a_failed_checkout_read_archives_nothing(main, monkeypatch, capsys):
    done_flow(main, "my-feature")

    assert died_of(capsys, lambda: orch_archive(
        main, monkeypatch, git=FakeGit(toplevel=str(main)))) == (
        1, "", "orch: could not read the checkouts - nothing was archived\n")
    assert (main / ".orchestrator" / "state.json").is_file()


def test_archive_on_a_truncated_state_json_still_archives_it(main, monkeypatch, capsys):
    """An unparseable state.json refuses the commands that read the flow, but
    never archive, which is how such a flow is cleared."""
    done_flow(main, "my-feature")
    (main / ".orchestrator" / "state.json").write_text("{\"slug\": \"my-feature\", \"pha")

    assert orch_archive(main, monkeypatch) == 0
    assert capsys.readouterr() == (".orchestrator/archive/%s-unreadable\n" % ARCHIVE_STAMP, "")
    assert not (main / ".orchestrator" / "state.json").exists()
    assert (archived(main, "unreadable") / "state.json").is_file()


# --- archive_flow and archive_root, called directly ---


def archive_into_main(main, root):
    """archive_flow on the flow in the checkout at <root>, into the main
    checkout <main>'s archive, shown from <main>: the directory it gives."""
    return archive_flow(BoundCheckout.at(Git(cwd=str(main)), str(root)), str(main),
                        archive_clock, home=str(main))


def archive_in_place(main):
    """archive_flow on the main checkout <main>'s flow, archived in place and
    shown from <main>, which must be refused: (reason, detail lines)."""
    return refusal_of(lambda: archive_into_main(main, main))


def test_a_main_checkout_s_flow_archives_in_place_under_its_archive_root(main):
    done_flow(main, "first")
    checkout = BoundCheckout.at(Git(cwd=str(main)), str(main))

    assert archive_flow(checkout, str(main), archive_clock, home=archive_root(checkout)) == (
        ".orchestrator/archive/%s-first" % ARCHIVE_STAMP)
    assert files_under(archived(main, "first")) == ["handoff/spec.md", "state.json"]


def test_a_main_checkout_whose_checkouts_cannot_be_read_has_no_archive_root(main):
    # Bound at <main>, a fake with no toplevel of its own reads no top level
    # there, so the checkout's kind cannot be read.
    assert refusal_of(lambda: archive_root(BoundCheckout.at(FakeGit(), str(main)))) == (
        "could not read the checkouts - nothing was archived", ())


def test_an_unreadable_worktree_list_under_a_handed_home_archives_nothing(main):
    done_flow(main, "first")
    # Handed the home, the archive reads no checkout kind; the fake's
    # worktree list, never seeded, cannot be read.
    unread = FakeGit(toplevel=str(main))

    assert refusal_of(lambda: archive_flow(BoundCheckout.at(unread, str(main)), str(main),
                                           archive_clock, home=str(main))) == (
        "could not read the checkouts - git worktree list failed", ())
    assert sorted(p.name for p in (main / ".orchestrator").iterdir()) == [
        "handoff", "state.json"]


def test_a_side_checkout_whose_main_checkout_cannot_be_read_has_no_archive_root(main):
    sc = side_checkout(main, "alpha")
    unread = FakeGit(toplevel=str(sc), checkouts={str(sc): str(sc)})
    unread.seed("worktree_list", answer=Git(cwd=str(main)).worktree_list())

    assert refusal_of(lambda: archive_root(BoundCheckout.at(unread, str(sc)))) == (
        "could not read the checkouts - nothing was archived", ())


def test_an_archive_directory_that_cannot_be_made_archives_nothing(main):
    done_flow(main, "first")
    block_archive(main)
    before = (main / ".orchestrator" / "state.json").read_text()

    assert archive_in_place(main) == (
        "could not create the archive directory %s - nothing was archived"
        % archived(main, "first"), ())
    assert (main / ".orchestrator" / "state.json").read_text() == before


def test_an_orchestrator_directory_that_cannot_be_listed_archives_nothing(main, monkeypatch):
    done_flow(main, "first")
    orch = main / ".orchestrator"
    before = ((orch / "state.json").read_text(), (orch / "handoff" / "spec.md").read_text())
    with monkeypatch.context() as patch:
        refuse(patch, "listdir", orch)
        result = archive_in_place(main)

    assert result == ("could not list %s - nothing was archived" % orch, ())
    # The block's end allows the listing again, so what is left can be read.
    # The read goes through os.listdir, the call the refusal patches, rather
    # than iterdir(), so it fails if the refusal outlived the block.
    assert sorted(os.listdir(orch)) == ["handoff", "state.json"]
    assert ((orch / "state.json").read_text(),
            (orch / "handoff" / "spec.md").read_text()) == before


def test_two_same_second_archives_of_one_slug_get_a_directory_each(main):
    sc = side_checkout(main, "alpha")
    hold_flow(main, slug="first", phase="done", issue=1)
    hold_flow(sc, slug="first", phase="done", issue=2)
    main_state = (main / ".orchestrator" / "state.json").read_text()
    side_state = (sc / ".orchestrator" / "state.json").read_text()

    archive_into_main(main, main)
    assert archive_into_main(main, sc) == ".orchestrator/archive/%s-first-2" % ARCHIVE_STAMP
    assert ((archived(main, "first") / "state.json").read_text(),
            (archived_clash(main, "first", 2) / "state.json").read_text()) == (
        main_state, side_state)


def test_a_pre_existing_archive_directory_leaves_the_archive_whole_in_a_fresh_one(main):
    taken = archived(main, "first") / "spec-rounds" / "round-1"
    taken.mkdir(parents=True)
    (taken / "kept.md").write_text("kept\n")
    done_flow(main, "first")
    (main / ".orchestrator" / "spec-rounds" / "round-1").mkdir(parents=True)
    (main / ".orchestrator" / "spec-rounds" / "round-1" / "mine.md").write_text("mine\n")

    archive_into_main(main, main)
    assert (files_under(archived_clash(main, "first", 2)),
            files_under(archived(main, "first"))) == (
        ["handoff/spec.md", "spec-rounds/round-1/mine.md", "state.json"],
        ["spec-rounds/round-1/kept.md"])


def test_a_clash_directory_that_cannot_be_made_is_named_and_archives_nothing(main, monkeypatch):
    done_flow(main, "first")
    archived(main, "first").mkdir(parents=True)
    refuse(monkeypatch, "mkdir", archived_clash(main, "first", 2))
    orch = main / ".orchestrator"
    before = (orch / "state.json").read_text()

    assert archive_in_place(main) == (
        "could not create the archive directory %s - nothing was archived"
        % archived_clash(main, "first", 2), ())
    assert (orch / "state.json").read_text() == before
    assert files_under(orch) == ["handoff/spec.md", "state.json"]


def test_a_move_failing_into_a_clash_directory_names_it_and_leaves_the_state_in_place(
        main, monkeypatch):
    done_flow(main, "first")
    archived(main, "first").mkdir(parents=True)
    orch, dest = main / ".orchestrator", archived_clash(main, "first", 2)
    refuse(monkeypatch, "rename", orch / "handoff")

    assert archive_in_place(main) == (
        "could not move %s/handoff into %s - moved there: nothing; left in"
        " place: %s/handoff %s/state.json" % (orch, dest, orch, orch), ())
    assert (orch / "state.json").is_file()


def test_a_move_failing_after_some_moved_leaves_them_moved_and_the_state_in_place(
        main, monkeypatch):
    done_flow(main, "first")
    (main / ".orchestrator" / "a-notes.md").write_text("n\n")
    refuse(monkeypatch, "rename", main / ".orchestrator" / "handoff")
    orch, dest = main / ".orchestrator", archived(main, "first")

    assert archive_in_place(main) == (
        "could not move %s/handoff into %s - moved there: %s/a-notes.md; left in"
        " place: %s/handoff %s/state.json" % (orch, dest, orch, orch, orch), ())
    assert (dest / "a-notes.md").is_file()
    assert (orch / "state.json").is_file()


def test_a_hand_made_worktree_archives_in_place(main, tmp_path):
    hand = worktree_add(main, tmp_path.resolve() / "hand", "-b", "hand")

    assert archive_root(BoundCheckout.at(Git(cwd=str(main)), str(hand))) == str(hand)


# --- import direction, each module the first orch import of one interpreter ---

# Imports each module with no orch module loaded, as a fresh interpreter
# would, and prints a row of what is loaded after it.
IMPORT_ALONE = STEP_ROWS + """
def import_alone(module, watched):
    for name in list(sys.modules):
        if name.partition(".")[0] == "orch":
            del sys.modules[name]
    return import_step(module, watched)

report_step("orch.init", import_alone, "orch.init", ["orch.side_checkout"])
report_step("orch.archive", import_alone, "orch.archive", ["orch.archive"])
report_step("orch.side_checkout", import_alone, "orch.side_checkout", ["orch.side_checkout"])
"""


def test_init_loads_no_side_checkout_module_and_the_archive_and_side_checkout_import_alone():
    printed, _ = fresh_loaded(IMPORT_ALONE, watched=())

    assert printed.splitlines() == [
        "orch.init: loaded []",
        "orch.archive: loaded ['orch.archive']",
        "orch.side_checkout: loaded ['orch.side_checkout']",
    ]
