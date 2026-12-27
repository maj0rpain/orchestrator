"""The ticket-worktree noun and the ticket worktree concept, run in-process in
a real repository under tmp_path - ADR-0067's carve-out for git history
semantics: a fork, a rebase left in progress, the merged check beside a
same-named tag (#2337) and a ticket branch with no upstream (#1152). The
cases of the bash ticket-worktree sections: `add`, `list` and `remove`, the
ticket facts read with no ticket worktree, on a detached HEAD and through an
adapter in another checkout, the back-out after a failed add and what is told
where git refuses it, the teardown's refusals, its failed worktree step through
`remove`, its failed branch step called directly, and what `remove` does with the ticket's saved report.
The cases that read no real git state - the argument and usage
refusals of `add` and `list`, list with no ticket worktrees,
remove's refusals of an unknown flag and of a ticket with no worktree at all -
run through fake_tw instead, on a FakeGit listing no worktrees. Three more run
through tw_in on a fake: add's refusals of an existing ticket branch, on
AddRecordingGit, and of a detached HEAD, and list's refusal of an unreadable
checkout list, on a FakeGit whose unseeded worktree list answers None."""
from __future__ import annotations

import os
import re
import shutil
from pathlib import Path

import pytest

from conftest import (TICKET7, TICKET_PARENT, added, am_stopped, chmodded, committed, died_of,
                      files_under, git_of, has_branch, has_report, lock_ref, mid_rebase,
                      move_elsewhere, no_worktrees, orch_tw, post_checkout, read_only, rebasing,
                      report_path, run_git, run_git_failing, save_report, stopped_am,
                      stopped_am_in_rebase, tip, worktree_add, wt_path)
from orch import ticket_worktree
from orch.checkout import BoundCheckout
from orch.cli import run_context
from orch.git import Git, GitFailure
from orch.git_fake import FakeGit


def context_at(root, git=None):
    """A run context made at the checkout at <root> through <git> (an
    unbound real adapter when None)."""
    return run_context(Git() if git is None else git, {}, str(root))


def tw_in(root, *argv, git=None):
    """`orch.sh ticket-worktree <argv>` in-process, in a context made at the
    checkout at <root> through <git> (an unbound real adapter when None):
    its exit code."""
    return ticket_worktree.run(list(argv), context_at(root, git))


def handle_at(root, git=None):
    """The handle of the checkout at <root>, made from context_at's
    context."""
    return BoundCheckout.of(context_at(root, git))


def fake_tw(root, *argv):
    """`orch.sh ticket-worktree <argv>` in-process in a FakeGit checkout at
    <root> on TICKET_PARENT, its worktree list holding no worktrees: its
    exit code."""
    return tw_in(root, *argv, git=no_worktrees(root))


class AddRecordingGit(FakeGit):
    """FakeGit keeping in <asked>, in order, the name of each branch_create
    and worktree_add asked of it: the two steps by which an add makes
    anything."""

    def __init__(self, **config):
        super().__init__(**config)
        self.asked = []

    def branch_create(self, name, start):
        self.asked.append("branch_create")
        return super().branch_create(name, start)

    def worktree_add(self, path, branch):
        self.asked.append("worktree_add")
        return super().worktree_add(path, branch)


def exclude_count(root, line):
    with open(str(root / ".git" / "info" / "exclude")) as f:
        return f.read().split("\n").count(line)


# --- ticket7_repo, conftest's copy of a repository holding ticket 7's worktree ------


def test_ticket7_repo_reads_clean_and_names_only_its_own_copy(ticket7_repo, ticket7_template):
    path = wt_path(ticket7_repo, 7)
    worktrees = [line for line in run_git(ticket7_repo, "worktree", "list",
                                          "--porcelain").splitlines()
                 if line.startswith("worktree ")]
    git_folder = ticket7_repo / ".git"
    read = [git_folder / name for name in files_under(git_folder)] + [Path(path, ".git")]
    template = os.fsencode(ticket7_template.resolve())

    assert run_git(ticket7_repo, "status", "--porcelain") == ""
    assert run_git(path, "status", "--porcelain") == ""
    assert run_git(path, "branch", "--show-current") == TICKET7
    assert run_git(path, "rev-parse", "HEAD") == tip(ticket7_repo, TICKET_PARENT)
    assert worktrees == ["worktree %s" % ticket7_repo, "worktree %s" % path]
    assert Path(run_git(path, "rev-parse", "--absolute-git-dir")).is_relative_to(ticket7_repo)
    assert [str(file) for file in read if template in file.read_bytes()] == []


# --- ticket-worktree add ------------------------------------------------------------


def test_add_forks_the_ticket_branch_records_its_parent_and_prints_the_path(ticket_repo, elsewhere,
                                                                            capsys):
    forked_from = tip(ticket_repo, TICKET_PARENT)

    assert tw_in(ticket_repo, "add", "7") == 0

    path = wt_path(ticket_repo, 7)
    assert capsys.readouterr() == (path + "\n", "")
    assert run_git(path, "rev-parse", "--show-toplevel") == path
    assert run_git(path, "branch", "--show-current") == TICKET7
    assert tip(ticket_repo, TICKET7) == forked_from
    assert run_git(ticket_repo, "config", "--get",
                   "branch.orch/5-feature--t7.orchestrator-ticket-parent") == TICKET_PARENT
    assert run_git(ticket_repo, "branch", "--show-current") == TICKET_PARENT
    assert exclude_count(ticket_repo, ".orchestrator/") == 1
    assert run_git(ticket_repo, "status", "--porcelain") == ""


def test_add_writes_each_exclude_entry_once(ticket_repo, capsys):
    added(capsys, 7)
    added(capsys, 8)

    assert (exclude_count(ticket_repo, ".orchestrator/"),
            exclude_count(ticket_repo, ".scratch/")) == (1, 1)


def test_add_refuses_an_existing_worktree(ticket_repo, capsys):
    path = added(capsys)

    assert died_of(capsys, lambda: orch_tw("add", "7")) == (
        1, "", "orch: ticket worktree %s already exists\n" % path)


def test_add_refuses_an_existing_ticket_branch_adding_no_worktree(root, tmp_path, capsys):
    git = no_worktrees(root, AddRecordingGit)
    git.branches[TICKET7] = None
    # Where an add that went on would write its exclude entries, on its way
    # to the steps recorded.
    git.seed("git_common_dir", answer=str(tmp_path / "common"))

    assert died_of(capsys, lambda: tw_in(root, "add", "7", git=git)) == (
        1, "", "orch: branch %s already exists\n" % TICKET7)
    assert git.asked == []


@pytest.mark.parametrize("argv, err", [
    (("add",), "orch: usage: orch.sh ticket-worktree add <n>\n"),
    (("add", "07"), "orch: not a ticket number: 07 (want a positive integer)\n"),
])
def test_add_refuses_a_missing_or_bad_ticket_number(root, capsys, argv, err):
    assert died_of(capsys, lambda: fake_tw(root, *argv)) == (1, "", err)


def test_add_refuses_a_detached_head(root, capsys):
    # An unseeded current_branch answers None, which is a detached HEAD.
    git = FakeGit(toplevel=str(root))
    git.seed("worktree_list", answer=[])

    assert died_of(capsys, lambda: tw_in(root, "add", "9", git=git)) == (
        1, "", "orch: not on a branch (detached HEAD)\n")


def test_a_failed_worktree_add_takes_the_branch_back_out(ticket_repo, capsys):
    # .orchestrator/worktrees is a file, so no worktree can be made under it.
    (ticket_repo / ".orchestrator").mkdir()
    (ticket_repo / ".orchestrator" / "worktrees").write_text("")

    code, out, err = died_of(capsys, lambda: orch_tw("add", "3"))

    assert (code, out) == (1, "")
    assert err.endswith("orch: could not add ticket worktree %s - removed branch %s again\n"
                        % (wt_path(ticket_repo, 3), TICKET_PARENT + "--t3"))
    assert not has_branch(ticket_repo, TICKET_PARENT + "--t3")
    assert git_of(ticket_repo, "config", "--get",
                  "branch.orch/5-feature--t3.orchestrator-ticket-parent") == ""
    assert len(run_git(ticket_repo, "worktree", "list").splitlines()) == 1
    assert exclude_count(ticket_repo, ".orchestrator/") == 1


def test_a_failed_parent_record_takes_the_worktree_and_branch_back_out(ticket_repo, capsys):
    # A held config lock lets the branch and the worktree be made, and stops
    # only the parent record's write; git's own refusal comes first, passed
    # through unchanged.
    (ticket_repo / ".git" / "config.lock").write_text("")

    assert died_of(capsys, lambda: orch_tw("add", "3")) == (
        1, "", "error: could not lock config file .git/config: File exists\n"
        "orch: could not add ticket worktree %s - removed branch %s again\n"
        % (wt_path(ticket_repo, 3), TICKET_PARENT + "--t3"))
    assert not os.path.exists(wt_path(ticket_repo, 3))
    assert not has_branch(ticket_repo, TICKET_PARENT + "--t3")


def both_refused(repo, n):
    """The `orch:` line of an add of ticket <n> in <repo> whose rollback git
    refused over an untracked file in the new worktree."""
    path, branch = wt_path(repo, n), "%s--t%s" % (TICKET_PARENT, n)
    return ("orch: could not add ticket worktree %s, and git would not take it back out: fatal:"
            " '%s' contains modified or untracked files, use --force to delete it - the worktree"
            " is still at %s, and branch %s is still there: run git worktree remove --force"
            " --force %s, then git branch -D %s, then add it again\n"
            % (path, path, path, branch, path, branch))


def test_an_add_whose_rollback_git_refuses_names_the_worktree_the_branch_and_what_clears_them(
        ticket_repo, capsys):
    hook = post_checkout(ticket_repo, "touch left.txt")
    path = wt_path(ticket_repo, 7)

    assert died_of(capsys, lambda: orch_tw("add", "7")) == (
        1, "", "hook says no\n" + both_refused(ticket_repo, 7))
    assert os.path.exists(os.path.join(path, "left.txt"))
    assert has_branch(ticket_repo, TICKET7)

    hook.unlink()
    run_git(ticket_repo, "worktree", "remove", "--force", "--force", path)
    run_git(ticket_repo, "branch", "-D", TICKET7)
    assert added(capsys, 7) == path


def test_an_add_whose_worktree_directory_git_cannot_delete_names_the_directory_and_what_clears_it(
        ticket_repo, capsys):
    path = wt_path(ticket_repo, 7)
    worktrees = Path(path).parent
    worktrees.mkdir(parents=True)

    # The hook makes the directory read-only; the block makes it writable again.
    with chmodded(worktrees, 0o700, "deletes in any directory"):
        hook = post_checkout(ticket_repo, "chmod 500 ..")
        died = died_of(capsys, lambda: orch_tw("add", "7"))

    assert died == (
        1, "", "hook says no\norch: could not add ticket worktree %s, and git would not take it back"
        " out: error: failed to delete '%s': Permission denied - the directory is still at %s, and"
        " branch %s was removed: delete the directory, run git worktree prune, then add it again\n"
        % (path, path, path, TICKET7))
    assert os.path.isdir(path)
    assert not has_branch(ticket_repo, TICKET7)

    hook.unlink()
    shutil.rmtree(path)
    run_git(ticket_repo, "worktree", "prune")
    assert added(capsys, 7) == path


def test_an_add_whose_worktree_is_gone_and_branch_git_keeps_names_the_branch_and_what_clears_it(
        ticket_repo, capsys):
    hook = post_checkout(ticket_repo, 'rm -rf "$PWD"')
    path = wt_path(ticket_repo, 7)

    code, out, err = died_of(capsys, lambda: orch_tw("add", "7"))

    # git's reason alone is matched loosely: its wording differs between versions.
    message = re.fullmatch(
        "hook says no\norch: could not add ticket worktree (.+), and git would not delete branch"
        " (.+): error: [Cc]annot delete branch '(.+)' .+ - the branch is still there: run git"
        " worktree prune, then git branch -D (.+), then add it again\n", err)
    assert (code, out) == (1, "")
    assert message is not None, err
    assert message.groups() == (path, TICKET7, TICKET7, TICKET7)
    assert not os.path.exists(path)
    assert has_branch(ticket_repo, TICKET7)

    hook.unlink()
    run_git(ticket_repo, "worktree", "prune")
    run_git(ticket_repo, "branch", "-D", TICKET7)
    assert added(capsys, 7) == path


def test_a_failed_parent_record_whose_rollback_git_refuses_gives_git_s_error_then_what_is_left(
        ticket_repo, capsys):
    post_checkout(ticket_repo, "touch left.txt\nexit 0")
    (ticket_repo / ".git" / "config.lock").write_text("")

    assert died_of(capsys, lambda: orch_tw("add", "7")) == (
        1, "", "error: could not lock config file .git/config: File exists\n"
        + both_refused(ticket_repo, 7))
    assert os.path.exists(wt_path(ticket_repo, 7))
    assert has_branch(ticket_repo, TICKET7)


def test_a_branch_git_will_not_create_dies_handing_git_s_stderr_on(ticket_repo, capsys,
                                                                   monkeypatch):
    monkeypatch.setattr(Git, "branch_create",
                        lambda self, name, start: GitFailure(128, "fatal: no\n"))

    assert died_of(capsys, lambda: orch_tw("add", "7")) == (
        1, "", "fatal: no\norch: could not create branch %s\n" % TICKET7)


def test_a_ticket_branch_has_no_upstream_under_auto_setup_merge_inherit(ticket_repo, capsys):
    run_git(ticket_repo, "push", "-q", "-u", "origin", TICKET_PARENT)
    run_git(ticket_repo, "config", "branch.autoSetupMerge", "inherit")

    added(capsys, 4)

    branch = TICKET_PARENT + "--t4"
    assert git_of(ticket_repo, "config", "--get", "branch.%s.merge" % branch) == ""
    assert git_of(ticket_repo, "config", "--get", "branch.%s.remote" % branch) == ""
    assert git_of(ticket_repo, "rev-parse", "--symbolic-full-name", branch + "@{upstream}") == ""


def test_add_from_a_linked_worktree_lands_under_its_own_top_level(ticket_repo, capsys, tmp_path,
                                                                  monkeypatch):
    linked = tmp_path.resolve() / "elsewhere" / "linked"
    linked.parent.mkdir()
    run_git(ticket_repo, "worktree", "add", "-q", "-b", "orch/6-other", str(linked))
    added(capsys, 2)
    monkeypatch.chdir(linked)

    path = added(capsys, 4)

    assert path == wt_path(linked, 4)
    assert exclude_count(ticket_repo, ".orchestrator/") == 1
    assert run_git(linked, "status", "--porcelain") == ""
    assert orch_tw("list") == 0
    assert capsys.readouterr().out == "4 %s\n" % wt_path(linked, 4)
    monkeypatch.chdir(ticket_repo)
    assert orch_tw("list") == 0
    assert capsys.readouterr().out == "2 %s\n" % wt_path(ticket_repo, 2)


# --- ticket-worktree list ------------------------------------------------------------


def test_list_prints_each_ticket_worktree_under_this_checkout(ticket7_repo, capsys,
                                                              tmp_path, monkeypatch):
    added(capsys, 12)
    move_elsewhere(tmp_path, monkeypatch)

    assert tw_in(ticket7_repo, "list") == 0

    # In git's worktree list order, which sorts t12 before t7.
    assert capsys.readouterr() == (
        "12 %s\n7 %s\n" % (wt_path(ticket7_repo, 12), wt_path(ticket7_repo, 7)), "")


def test_list_with_no_ticket_worktrees_prints_nothing(root, capsys):
    assert fake_tw(root, "list") == 0

    assert capsys.readouterr() == ("", "")


def test_list_dies_when_the_checkouts_cannot_be_read(root, capsys):
    git = FakeGit(toplevel=str(root))

    assert died_of(capsys, lambda: tw_in(root, "list", git=git)) == (
        1, "", "orch: could not read the checkouts - git worktree list failed\n")


def test_list_takes_no_arguments(root, capsys):
    assert died_of(capsys, lambda: fake_tw(root, "list", "7")) == (
        1, "", "orch: usage: orch.sh ticket-worktree list\n")


# --- ticket_facts, the one read of a ticket's facts -----------------------------------


def facts_of(repo, n="7"):
    return ticket_worktree.ticket_facts(handle_at(repo), n)


def test_the_facts_of_nothing_are_none_with_the_own_branch_built_from_the_parent(ticket_repo):
    assert facts_of(ticket_repo) == ticket_worktree.TicketFacts(
        n="7", root=str(ticket_repo), path=wt_path(ticket_repo, 7), worktree="none",
        wt_branch="", parent=TICKET_PARENT, own_branch=TICKET7, own_exists=False)


def test_a_detached_head_reads_no_parent_and_no_own_branch_without_dying(ticket_repo):
    run_git(ticket_repo, "checkout", "-q", "--detach")

    facts = facts_of(ticket_repo)

    assert (facts.parent, facts.own_branch, facts.own_exists) == ("", "", False)


# --- ticket-worktree remove and ticket_worktree_teardown ----------------------------


def teardown_of(repo, n="7", unmerged=False, discard=False):
    """ticket_worktree_teardown on ticket <n>'s facts, read first: its
    result."""
    checkout = handle_at(repo)
    return ticket_worktree.ticket_worktree_teardown(
        checkout, ticket_worktree.ticket_facts(checkout, n), unmerged=unmerged, discard=discard)


def listed(capsys):
    """What `ticket-worktree list` prints now."""
    assert orch_tw("list") == 0
    return capsys.readouterr().out


def worked(wt, message="ticket work"):
    """An empty commit on the branch checked out at <wt>: its SHA."""
    run_git(wt, "commit", "-q", "--allow-empty", "-m", message)
    return run_git(wt, "rev-parse", "HEAD")


def test_remove_of_a_merged_clean_ticket_takes_the_worktree_and_branch(ticket7_repo, capsys,
                                                                       tmp_path, monkeypatch):
    wt = wt_path(ticket7_repo, 7)
    move_elsewhere(tmp_path, monkeypatch)

    assert tw_in(ticket7_repo, "remove", "7") == 0

    assert capsys.readouterr() == ("", "")
    assert not os.path.exists(wt) and not has_branch(ticket7_repo, TICKET7)
    assert len(run_git(ticket7_repo, "worktree", "list").splitlines()) == 1
    assert tw_in(ticket7_repo, "list") == 0
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize("flags, dirt", [
    ((), "README.md"),
    (("--unmerged",), "untracked.txt"),
], ids=["plain-tracked", "unmerged-untracked"])
def test_remove_refuses_a_dirty_worktree_never_forcing_it(ticket7_repo, capsys, flags, dirt):
    wt = wt_path(ticket7_repo, 7)
    Path(wt, dirt).write_text("dirty\n")

    assert died_of(capsys, lambda: orch_tw("remove", "7", *flags)) == (
        1, "", "orch: ticket worktree %s is dirty - commit or discard its changes first; it is"
               " never removed with force\n" % wt)
    assert Path(wt, dirt).read_text() == "dirty\n" and has_branch(ticket7_repo, TICKET7)


def test_remove_refuses_an_unmerged_branch_and_unmerged_discards_it(ticket7_repo, capsys):
    wt = wt_path(ticket7_repo, 7)
    work = worked(wt)

    assert died_of(capsys, lambda: orch_tw("remove", "7")) == (
        1, "", "orch: branch %s is not merged into %s - merge it first, or pass --unmerged to"
               " discard it\n" % (TICKET7, TICKET_PARENT))
    assert os.path.exists(wt) and tip(ticket7_repo, TICKET7) == work
    assert orch_tw("remove", "7", "--unmerged") == 0
    assert not os.path.exists(wt) and not has_branch(ticket7_repo, TICKET7)


def test_remove_refuses_a_branch_that_records_no_forked_from_branch(ticket7_repo, capsys):
    wt = wt_path(ticket7_repo, 7)
    work = worked(wt)
    run_git(ticket7_repo, "config", "--unset", "branch.%s.orchestrator-ticket-parent" % TICKET7)

    assert died_of(capsys, lambda: orch_tw("remove", "7")) == (
        1, "", "orch: branch %s records no forked-from branch - pass --unmerged to discard it\n"
        % TICKET7)
    assert os.path.exists(wt) and tip(ticket7_repo, TICKET7) == work


def test_unmerged_aborts_a_rebase_left_in_progress_before_its_dirty_refusal(ticket7_repo, capsys):
    wt = wt_path(ticket7_repo, 7)
    mid_rebase(ticket7_repo, wt)
    before = tip(ticket7_repo, TICKET7)
    Path(wt, "untracked.txt").write_text("leftover\n")

    code, out, err = died_of(capsys, lambda: teardown_of(ticket7_repo, unmerged=True))

    assert (code, out) == (1, "") and "orch: ticket worktree %s is dirty" % wt in err
    assert not rebasing(wt)
    assert (run_git(wt, "rev-parse", "HEAD"), run_git(wt, "branch", "--show-current")) == (
        before, TICKET7)
    assert os.path.exists(wt)


def test_remove_unmerged_aborts_a_mid_rebase_worktree_s_rebase_then_removes_it(ticket7_repo):
    wt = wt_path(ticket7_repo, 7)
    mid_rebase(ticket7_repo, wt)

    assert orch_tw("remove", "7", "--unmerged") == 0

    assert not os.path.exists(wt) and not has_branch(ticket7_repo, TICKET7)


def test_remove_unmerged_ends_an_am_that_left_conflicted_paths_then_removes_it(ticket7_repo):
    wt = wt_path(ticket7_repo, 7)
    stopped_am(wt, "feature.txt", "-3")
    assert run_git(wt, "status", "--porcelain") != ""

    assert orch_tw("remove", "7", "--unmerged") == 0

    assert not os.path.exists(wt) and not has_branch(ticket7_repo, TICKET7)


def test_remove_unmerged_ends_an_am_and_the_rebase_it_is_stopped_in_then_removes_it(ticket7_repo):
    wt = wt_path(ticket7_repo, 7)
    mid_rebase(ticket7_repo, wt)
    stopped_am_in_rebase(wt, "feature.txt")
    assert rebasing(wt)

    assert orch_tw("remove", "7", "--unmerged") == 0

    assert not os.path.exists(wt) and not has_branch(ticket7_repo, TICKET7)


def test_remove_unmerged_dies_when_git_refuses_the_am_s_abort_keeping_the_edits(ticket7_repo,
                                                                                capsys):
    # An unstaged edit stands where the abort would rewind feature.txt.
    wt = wt_path(ticket7_repo, 7)
    stopped_am(wt, "README.md", applied={"feature.txt": "patched\n"})
    Path(wt, "feature.txt").write_text("edited since\n")

    code, out, err = died_of(capsys, lambda: orch_tw("remove", "7", "--unmerged"))

    assert (code, out) == (1, "")
    assert err.endswith("orch: could not abort the git am in progress in ticket worktree %s\n" % wt)
    assert am_stopped(wt) and has_branch(ticket7_repo, TICKET7)
    assert Path(wt, "feature.txt").read_text() == "edited since\n"


def test_discard_of_a_merged_branch_takes_it_without_unmerged(ticket7_repo):
    wt = wt_path(ticket7_repo, 7)
    Path(wt, "README.md").write_text("dirty\n")

    assert teardown_of(ticket7_repo, discard=True) == 0

    assert not os.path.exists(wt)


def test_a_branch_whose_worktree_is_gone_is_judged_alone(ticket7_repo, capsys):
    wt = wt_path(ticket7_repo, 7)
    run_git(ticket7_repo, "worktree", "remove", wt)
    assert teardown_of(ticket7_repo) == 0
    assert not has_branch(ticket7_repo, TICKET7)

    wt = added(capsys)
    worked(wt, "work")
    run_git(ticket7_repo, "worktree", "remove", wt)
    assert died_of(capsys, lambda: teardown_of(ticket7_repo))[0] == 1
    assert has_branch(ticket7_repo, TICKET7)
    assert teardown_of(ticket7_repo, unmerged=True) == 0
    assert not has_branch(ticket7_repo, TICKET7)

    assert died_of(capsys, lambda: teardown_of(ticket7_repo)) == (
        1, "", "orch: no ticket worktree or branch for ticket 7 at %s\n" % wt)


def test_a_branch_that_cannot_be_deleted_returns_the_branch_step_s_status(ticket7_repo, capsys):
    wt = wt_path(ticket7_repo, 7)
    lock_ref(ticket7_repo, TICKET7)

    assert teardown_of(ticket7_repo) == ticket_worktree.TICKET_TEARDOWN_BRANCH_FAILED == 11

    err = capsys.readouterr().err
    assert err.startswith("error: ")
    assert err.endswith("orch: could not delete branch %s\n" % TICKET7)
    assert not os.path.exists(wt) and has_branch(ticket7_repo, TICKET7)


def test_remove_exits_1_with_the_teardown_s_message_on_a_failed_worktree_step(ticket7_repo, capsys):
    wt = wt_path(ticket7_repo, 7)
    run_git(ticket7_repo, "worktree", "lock", wt)

    code, out, err = died_of(capsys, lambda: orch_tw("remove", "7"))

    assert (code, out) == (1, "")
    assert err.startswith("fatal: ")
    assert err.endswith("orch: could not remove ticket worktree %s\n" % wt)
    assert os.path.exists(wt) and has_branch(ticket7_repo, TICKET7)


def test_a_worktree_on_another_branch_is_removed_keeping_that_branch(ticket7_repo):
    wt = wt_path(ticket7_repo, 7)
    run_git(wt, "checkout", "-qb", "elsewhere")

    assert teardown_of(ticket7_repo) == 0

    assert not os.path.exists(wt)
    assert has_branch(ticket7_repo, "elsewhere") and not has_branch(ticket7_repo, TICKET7)


def test_a_worktree_whose_ticket_branch_is_gone_is_refused_then_cleared_by_unmerged(ticket7_repo,
                                                                                    capsys):
    wt = wt_path(ticket7_repo, 7)
    run_git(wt, "checkout", "-q", "--detach")
    run_git(ticket7_repo, "branch", "-q", "-D", TICKET7)

    assert died_of(capsys, lambda: teardown_of(ticket7_repo))[0] == 1
    assert os.path.exists(wt)
    assert teardown_of(ticket7_repo, unmerged=True) == 0
    assert not os.path.exists(wt)


def test_a_detached_current_checkout_dies_with_the_work_untouched(ticket7_repo, capsys):
    wt = wt_path(ticket7_repo, 7)
    Path(wt, "README.md").write_text("dirty\n")
    run_git(ticket7_repo, "checkout", "-q", "--detach")

    assert died_of(capsys, lambda: teardown_of(ticket7_repo, unmerged=True, discard=True)) == (
        1, "", "orch: not on a branch (detached HEAD)\n")
    assert Path(wt, "README.md").read_text() == "dirty\n"


def test_a_leftover_t_n_directory_is_no_worktree_so_the_enclosing_rebase_stays(ticket_repo, capsys):
    run_git(ticket_repo, "checkout", "-qb", "orch/5-side")
    committed(ticket_repo, {"feature.txt": "side\n"}, "side edit")
    run_git(ticket_repo, "checkout", "-q", TICKET_PARENT)
    committed(ticket_repo, {"feature.txt": "main\n"}, "main edit")
    run_git_failing(ticket_repo, "rebase", "-q", "orch/5-side")
    os.makedirs(wt_path(ticket_repo, 9))

    assert died_of(capsys, lambda: orch_tw("remove", "9", "--unmerged")) == (
        1, "", "orch: no ticket worktree for ticket 9 at %s\n" % wt_path(ticket_repo, 9))
    assert rebasing(ticket_repo)


def test_remove_from_another_branch_judges_that_branch_s_ticket_branch(ticket7_repo, capsys):
    wt = wt_path(ticket7_repo, 7)
    worked(wt)
    run_git(ticket7_repo, "merge", "-q", "--ff-only", TICKET7)
    run_git(ticket7_repo, "checkout", "-qb", "orch/5-elsewhere", "HEAD~1")

    assert died_of(capsys, lambda: orch_tw("remove", "7"))[0] == 1

    assert os.path.exists(wt)


@pytest.mark.parametrize("argv, err", [
    (("remove", "7", "--bogus"),
     "orch: unknown flag: --bogus (usage: orch.sh ticket-worktree remove <n> [--unmerged])\n"),
    (("remove", "7"), None),
])
def test_remove_refuses_bad_arguments_and_a_ticket_with_no_worktree(root, capsys, argv, err):
    err = err or "orch: no ticket worktree for ticket 7 at %s\n" % wt_path(root, 7)

    assert died_of(capsys, lambda: fake_tw(root, *argv)) == (1, "", err)


def test_a_merged_ticket_whose_directory_is_gone_is_removed_with_no_flag(ticket7_repo, capsys,
                                                                         tmp_path):
    wt = wt_path(ticket7_repo, 7)
    worked(wt)
    run_git(ticket7_repo, "merge", "-q", "--ff-only", TICKET7)
    other = tmp_path.resolve() / "other"
    run_git(ticket7_repo, "worktree", "add", "-q", "-b", "gone-other", str(other))
    shutil.rmtree(str(other))
    shutil.rmtree(wt)
    assert listed(capsys) == "7 %s\n" % wt

    assert orch_tw("remove", "7") == 0

    porcelain = run_git(ticket7_repo, "worktree", "list", "--porcelain").splitlines()
    assert "worktree " + wt not in porcelain and "worktree %s" % other in porcelain
    assert listed(capsys) == "" and not has_branch(ticket7_repo, TICKET7)


def test_an_unmerged_ticket_whose_directory_is_gone_is_kept_until_unmerged(ticket7_repo, capsys):
    wt = wt_path(ticket7_repo, 7)
    worked(wt, "unmerged work")
    shutil.rmtree(wt)

    code, _, err = died_of(capsys, lambda: orch_tw("remove", "7"))

    assert code == 1 and "is not merged into" in err
    assert listed(capsys) == "7 %s\n" % wt and has_branch(ticket7_repo, TICKET7)
    assert orch_tw("remove", "7", "--unmerged") == 0
    assert listed(capsys) == "" and not has_branch(ticket7_repo, TICKET7)


def test_something_else_at_the_recorded_path_is_refused_before_the_merged_check(ticket7_repo,
                                                                                capsys):
    wt = wt_path(ticket7_repo, 7)
    worked(wt, "unmerged work")
    shutil.rmtree(wt)
    os.mkdir(wt)
    refusal = (1, "", "orch: ticket worktree path %s holds something that is not a worktree,"
                      " though git's record names it - delete it and run the command again\n"
               % wt)

    assert died_of(capsys, lambda: orch_tw("remove", "7", "--unmerged")) == refusal
    assert died_of(capsys, lambda: orch_tw("remove", "7")) == refusal
    assert os.path.lexists(wt) and listed(capsys) == "7 %s\n" % wt


def test_a_gone_directory_holding_another_branch_keeps_that_branch(ticket7_repo, capsys):
    wt = wt_path(ticket7_repo, 7)
    run_git(wt, "checkout", "-qb", "keep-me")
    worked(wt, "other branch work")
    run_git(ticket7_repo, "merge", "-q", "--ff-only", "keep-me")
    shutil.rmtree(wt)

    assert teardown_of(ticket7_repo) == 0

    assert has_branch(ticket7_repo, "keep-me") and not has_branch(ticket7_repo, TICKET7)
    assert listed(capsys) == ""


def test_a_gone_directory_whose_ticket_branch_is_gone_is_cleared_only_by_unmerged(ticket7_repo,
                                                                                  capsys):
    wt = wt_path(ticket7_repo, 7)
    run_git(wt, "checkout", "-q", "--detach")
    run_git(ticket7_repo, "branch", "-q", "-D", TICKET7)
    shutil.rmtree(wt)

    assert died_of(capsys, lambda: teardown_of(ticket7_repo))[0] == 1
    assert listed(capsys) == "7 %s\n" % wt
    assert teardown_of(ticket7_repo, unmerged=True) == 0
    assert listed(capsys) == ""


# --- the saved report of a ticket whose worktree is removed ---------------------------


def left_of(repo):
    """Which of ticket 7's worktree, ticket branch and saved report are
    there, in that order."""
    return os.path.exists(wt_path(repo, 7)), has_branch(repo, TICKET7), has_report(repo, 7)


@pytest.mark.parametrize("records_parent", [True, False], ids=["unmerged", "no-forked-from-branch"])
def test_remove_unmerged_drops_the_saved_report_of_the_work_it_discards(ticket7_repo, capsys,
                                                                        records_parent):
    worked(wt_path(ticket7_repo, 7))
    if not records_parent:
        run_git(ticket7_repo, "config", "--unset",
                "branch.%s.orchestrator-ticket-parent" % TICKET7)
    save_report(ticket7_repo, 7)

    assert orch_tw("remove", "7", "--unmerged") == 0

    assert capsys.readouterr() == ("", "")
    assert left_of(ticket7_repo) == (False, False, False)


@pytest.mark.parametrize("flags", [(), ("--unmerged",)], ids=["plain", "unmerged-flag"])
def test_remove_of_a_merged_ticket_keeps_the_saved_report_that_says_it_landed(ticket7_repo, capsys,
                                                                              flags):
    worked(wt_path(ticket7_repo, 7))
    run_git(ticket7_repo, "merge", "-q", "--ff-only", TICKET7)
    save_report(ticket7_repo, 7)

    assert orch_tw("remove", "7", *flags) == 0

    assert capsys.readouterr() == ("", "")
    assert left_of(ticket7_repo) == (False, False, True)


def test_remove_unmerged_keeps_the_saved_report_when_there_is_no_ticket_branch(ticket7_repo):
    run_git(wt_path(ticket7_repo, 7), "checkout", "-q", "--detach")
    run_git(ticket7_repo, "branch", "-q", "-D", TICKET7)
    save_report(ticket7_repo, 7)

    assert orch_tw("remove", "7", "--unmerged") == 0

    assert left_of(ticket7_repo) == (False, False, True)


def test_remove_unmerged_refused_over_a_dirty_worktree_keeps_the_saved_report(ticket7_repo, capsys):
    wt = wt_path(ticket7_repo, 7)
    worked(wt)
    Path(wt, "README.md").write_text("dirty\n")
    save_report(ticket7_repo, 7)

    code, _, err = died_of(capsys, lambda: orch_tw("remove", "7", "--unmerged"))

    assert code == 1 and "is dirty" in err
    assert left_of(ticket7_repo) == (True, True, True)


def test_remove_unmerged_stops_when_the_saved_report_cannot_be_removed(ticket7_repo, capsys):
    worked(wt_path(ticket7_repo, 7))
    save_report(ticket7_repo, 7)

    with read_only(report_path(ticket7_repo, 7).parent):
        assert died_of(capsys, lambda: orch_tw("remove", "7", "--unmerged")) == (
            1, "", "orch: could not remove ticket #7's saved report\n")

    assert left_of(ticket7_repo) == (True, True, True)


def test_remove_unmerged_cut_short_at_a_locked_worktree_leaves_no_saved_report(ticket7_repo,
                                                                               capsys):
    wt = wt_path(ticket7_repo, 7)
    worked(wt)
    save_report(ticket7_repo, 7)
    run_git(ticket7_repo, "worktree", "lock", wt)

    code, out, err = died_of(capsys, lambda: orch_tw("remove", "7", "--unmerged"))

    assert (code, out) == (1, "")
    assert err.endswith("orch: could not remove ticket worktree %s\n" % wt)
    assert left_of(ticket7_repo) == (True, True, False)


def test_remove_unmerged_cut_short_at_the_branch_leaves_no_saved_report(ticket7_repo, capsys):
    worked(wt_path(ticket7_repo, 7))
    save_report(ticket7_repo, 7)
    lock_ref(ticket7_repo, TICKET7)

    code, out, err = died_of(capsys, lambda: orch_tw("remove", "7", "--unmerged"))

    assert (code, out) == (1, "")
    assert err.endswith("orch: could not delete branch %s\n" % TICKET7)
    assert left_of(ticket7_repo) == (False, True, False)


# --- the merged check beside a same-named tag (#2337) ---------------------------------


def test_the_merged_check_judges_the_parent_branch_never_a_tag_named_like_it(ticket7_repo):
    wt = wt_path(ticket7_repo, 7)
    worked(wt)
    run_git(ticket7_repo, "merge", "-q", "--ff-only", TICKET7)
    run_git(ticket7_repo, "tag", TICKET_PARENT, "HEAD~1")

    assert orch_tw("remove", "7") == 0


def test_the_merged_check_judges_the_ticket_branch_never_a_tag_named_like_it(ticket7_repo, capsys):
    wt = wt_path(ticket7_repo, 7)
    worked(wt)
    run_git(ticket7_repo, "tag", TICKET7, TICKET_PARENT)

    code, _, err = died_of(capsys, lambda: orch_tw("remove", "7"))

    assert code == 1 and "not merged" in err


# --- the checkout's branch read at root, never where the adapter runs --------------


@pytest.fixture
def beside(ticket_repo, tmp_path):
    """<ticket_repo> and a worktree beside it on quick/2-beside, a commit
    ahead of TICKET_PARENT, with the git adapter run in that worktree:
    (root, adapter)."""
    wt = worktree_add(ticket_repo, tmp_path.resolve() / "beside", "-b", "quick/2-beside")
    committed(wt, {"beside.txt": "beside\n"}, "beside")
    return ticket_repo, Git(cwd=str(wt))


def test_a_detached_root_dies_while_the_adapter_s_checkout_is_on_a_branch(beside, capsys):
    root, git = beside
    run_git(root, "checkout", "-q", "--detach")
    checkout = handle_at(root, git)
    facts = ticket_worktree.ticket_facts(checkout, "7")

    assert died_of(capsys, lambda: ticket_worktree.ticket_facts_require_parent(
        checkout, facts)) == (
        1, "", "orch: not on a branch (detached HEAD)\n")


def test_add_forks_from_root_s_branch_never_a_tag_named_like_it(beside, capsys):
    root, git = beside
    run_git(root, "tag", TICKET_PARENT, "HEAD~1")

    assert tw_in(root, "add", "7", git=git) == 0

    assert tip(root, TICKET7) == tip(root, TICKET_PARENT)
