"""The ticket noun's landing verbs - `close`, `merge` and `reclaim` - run
in-process in a real repository under tmp_path, against the gh fake on a
tmp_path store - or, for a close on a handed checkout's repo, a fixture gh:
ADR-0067's carve-out for git history semantics, a rebase, a fast-forward and a
same-named tag (#2337). The cases of the bash ticket close, ticket merge,
same-named tag and ticket reclaim sections that read real git state: close's
merged refusal (#1146) and --unmerged; merge's refusals of a worktree that is
there before anything moves, a clean merge, a conflict's exit 3 with both
branches at their prior tips, an abort failing after that conflict, a rebase
failing any other way and a fast-forward failing after a clean rebase; and
reclaim's guard (ADR-0054) in two cases, one per arm, proving a refusal
discards nothing, each leftover's case - a ticket branch with no worktree, as a
killed `ticket-worktree add` leaves, included - and, under a relative root, the
report `report save` keeps found by reclaim. close's and reclaim's argument refusals,
close of a ticket with no worktree, close's GitHub refusal, merge's no-worktree
refusal, and reclaim's other guard cases and detached-checkout refusal run on
FakeGit in test_ticket_noun.py."""
from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest

from conftest import (AUTOPILOT, CLAUDE, FOREIGN_LEFT_OUT, GH_502, GITHUB_ORIGIN, RECLAIM_ACTIVE,
                      RECLAIM_DONE, TICKET7, TICKET_PARENT, CloseReasonsRecorded, CountingGit, added, am_stopped,
                      committed, conflicting, died_of, fake, git_dir_of, git_repo, has_branch,
                      has_report, hold_flow, lock_ref, mid_rebase, move_elsewhere, orch_tw,
                      read_only, rebasing, report_path, run_git, run_git_failing, save_report, seed_foreign_12,
                      stopped_am, tip, write, wt_dir, wt_path)
from orch import ticket
from orch.cli import run_context
from orch.git import Git, GitFailure
from orch.git_helpers import exclude_orch_dirs
from test_ticket_worktree import tw_in


def orch_ticket(seed, *argv, env=None, gh=None):
    """`orch.sh ticket <argv>` in-process, in a context made at the working
    directory's checkout, on <seed>'s store unless <gh> is given, under
    <env> (Claude Code's plain session when None): its exit code."""
    return ticket.run(list(argv), run_context(Git(), CLAUDE if env is None else env),
                      gh=fake(seed) if gh is None else gh)


def orch_ticket_at(root, seed, *argv, gh=None):
    """`orch.sh ticket <argv>` in-process, in a context made at the checkout
    root <root> through an unbound real adapter, whatever the process's
    directory, on <seed>'s store unless <gh> is given: its exit code."""
    return ticket.run(list(argv), run_context(Git(), CLAUDE, str(root)),
                      gh=fake(seed) if gh is None else gh)


def work(path, name, text):
    """<name> committed holding <text> in the checkout at <path>, its message
    "<name>: <text>"."""
    committed(Path(path), {name: text + "\n"}, "%s: %s" % (name, text))


def switched(repo, capsys, n):
    """Ticket <n>'s worktree, switched to other-<n> with its forked-from
    record set to TICKET_PARENT and one commit: its path."""
    wt = added(capsys, n)
    run_git(wt, "checkout", "-q", "-b", "other-%s" % n)
    run_git(repo, "config", "branch.other-%s.orchestrator-ticket-parent" % n, TICKET_PARENT)
    work(wt, "other%s.txt" % n, "one")
    return wt


# --- ticket close ---------------------------------------------------------------------


def test_close_refuses_a_ticket_whose_ticket_branch_is_unmerged(ticket7_repo, seed, capsys):
    seed.issue(7, "open")
    work(wt_path(ticket7_repo, 7), "ticket.txt", "one")

    assert died_of(capsys, lambda: orch_ticket(seed, "close", "7")) == (
        1, "", "orch: branch %s is not merged into %s - merge it first, or pass --unmerged to"
               " close it anyway\n" % (TICKET7, TICKET_PARENT))
    assert seed.state_of(7) == "OPEN"


def test_close_unmerged_closes_an_unmerged_ticket_reading_no_checkouts(ticket7_repo, seed, capsys,
                                                                       monkeypatch):
    seed.issue(7, "open")
    work(wt_path(ticket7_repo, 7), "ticket.txt", "one")
    monkeypatch.setattr(Git, "worktree_list", lambda self: None)

    assert orch_ticket(seed, "close", "7", "--unmerged") == 0

    assert capsys.readouterr() == ("", "")
    assert seed.state_of(7) == "CLOSED"


def test_close_closes_a_ticket_merge_landed(ticket_repo, seed, capsys, tmp_path, monkeypatch):
    seed.issue(8, "open")
    work(added(capsys, 8), "ticket8.txt", "two")
    assert orch_ticket(seed, "merge", "8", env=CLAUDE) == 0
    move_elsewhere(tmp_path, monkeypatch)

    assert orch_ticket_at(ticket_repo, seed, "close", "8") == 0

    assert capsys.readouterr() == ("", "")
    assert seed.state_of(8) == "CLOSED"


def test_close_from_a_detached_head_closes_a_merged_ticket(ticket_repo, seed, capsys):
    seed.issue(20, "open")
    work(added(capsys, 20), "ticket20.txt", "one")
    run_git(ticket_repo, "merge", "-q", "--ff-only", TICKET_PARENT + "--t20")
    run_git(ticket_repo, "checkout", "-q", "--detach")

    assert orch_ticket(seed, "close", "20") == 0

    assert seed.state_of(20) == "CLOSED"


def test_close_refuses_a_ticket_branch_recording_no_forked_from_branch(ticket_repo, seed, capsys):
    seed.issue(9, "open")
    added(capsys, 9)
    run_git(ticket_repo, "config", "--unset",
            "branch.%s--t9.orchestrator-ticket-parent" % TICKET_PARENT)

    assert died_of(capsys, lambda: orch_ticket(seed, "close", "9")) == (
        1, "", "orch: branch %s--t9 records no forked-from branch - pass --unmerged to close it"
               " anyway\n" % TICKET_PARENT)
    assert seed.state_of(9) == "OPEN"


def test_close_refuses_a_ticket_worktree_on_a_detached_head(ticket_repo, seed, capsys):
    seed.issue(10, "open")
    wt = added(capsys, 10)
    run_git(wt, "checkout", "-q", "--detach")

    assert died_of(capsys, lambda: orch_ticket(seed, "close", "10")) == (
        1, "", "orch: ticket worktree %s is not on a branch (detached HEAD)\n" % wt)
    assert seed.state_of(10) == "OPEN"


def test_close_asks_the_merged_check_of_the_checked_out_branch(ticket_repo, seed, capsys):
    seed.issue(24, "open")
    switched(ticket_repo, capsys, 24)

    assert died_of(capsys, lambda: orch_ticket(seed, "close", "24")) == (
        1, "", "orch: branch other-24 is not merged into %s - merge it first, or pass --unmerged"
               " to close it anyway\n" % TICKET_PARENT)
    assert seed.state_of(24) == "OPEN"


def test_close_ignores_a_leftover_directory_and_a_worktree_whose_directory_is_gone(ticket_repo,
                                                                                   seed, capsys):
    seed.issue(11, "open")
    seed.issue(25, "open")
    os.makedirs(wt_path(ticket_repo, 11))
    wt = added(capsys, 25)
    work(wt, "ticket25.txt", "one")
    shutil.rmtree(wt)

    assert orch_ticket(seed, "close", "11") == 0
    assert orch_ticket(seed, "close", "25") == 0

    assert (seed.state_of(11), seed.state_of(25)) == ("CLOSED", "CLOSED")


# --- ticket merge ---------------------------------------------------------------------


def subjects(root, ref, count):
    """The subjects of the <count> newest commits on <ref>, newest first."""
    return run_git(root, "log", "--format=%s", "-%d" % count, ref).split("\n")


def tips(repo):
    """(TICKET_PARENT's tip, TICKET7's tip)."""
    return tip(repo, TICKET_PARENT), tip(repo, TICKET7)


def test_merge_rebases_the_ticket_branch_and_fast_forwards_its_parent(ticket7_repo, seed, capsys,
                                                                      tmp_path, monkeypatch):
    wt = wt_path(ticket7_repo, 7)
    work(wt, "ticket.txt", "one")
    work(wt, "ticket2.txt", "two")
    work(ticket7_repo, "other.txt", "landed-first")
    flow_tip = tip(ticket7_repo, TICKET_PARENT)
    move_elsewhere(tmp_path, monkeypatch)

    assert orch_ticket_at(ticket7_repo, seed, "merge", "7") == 0

    assert capsys.readouterr() == ("", "")
    assert subjects(ticket7_repo, TICKET_PARENT, 3) == ["ticket2.txt: two", "ticket.txt: one",
                                         "other.txt: landed-first"]
    assert run_git(ticket7_repo, "rev-parse", TICKET_PARENT + "~2") == flow_tip
    assert run_git(ticket7_repo, "rev-list", "--merges", TICKET_PARENT) == ""
    assert tip(ticket7_repo, TICKET_PARENT) == tip(ticket7_repo, TICKET7)
    assert (ticket7_repo / "ticket2.txt").read_text() == "two\n"
    assert run_git(ticket7_repo, "status", "--porcelain") == ""
    assert tw_in(ticket7_repo, "remove", "7") == 0


def test_a_conflict_exits_3_leaving_both_branches_at_their_prior_tips(ticket7_repo, seed, capsys):
    wt = wt_path(ticket7_repo, 7)
    conflicting(ticket7_repo, 7)
    before = tips(ticket7_repo)

    assert died_of(capsys, lambda: orch_ticket(seed, "merge", "7")) == (
        3, "", "orch: rebasing %s onto %s hit a conflict - aborted; both branches are as they"
               " were\n" % (TICKET7, TICKET_PARENT))
    assert tips(ticket7_repo) == before
    assert not rebasing(wt)
    assert (run_git(wt, "status", "--porcelain")
            == run_git(ticket7_repo, "status", "--porcelain") == "")


def test_an_abort_that_fails_after_a_conflict_hands_git_s_stderr_on_left_mid_rebase(
        ticket7_repo, seed, capsys, monkeypatch):
    wt = wt_path(ticket7_repo, 7)
    conflicting(ticket7_repo, 7)
    monkeypatch.setattr(Git, "rebase_abort",
                        lambda self: GitFailure(128, "fatal: abort refused\n"))

    assert died_of(capsys, lambda: orch_ticket(seed, "merge", "7")) == (
        1, "", "fatal: abort refused\norch: could not abort the rebase in ticket worktree %s"
               " - it is left mid-rebase\n" % wt)
    assert rebasing(wt)


def test_a_rebase_already_in_progress_is_refused_and_left_for_its_owner(ticket7_repo, seed, capsys):
    wt = wt_path(ticket7_repo, 7)
    mid_rebase(ticket7_repo, wt)
    before = tips(ticket7_repo)

    assert died_of(capsys, lambda: orch_ticket(seed, "merge", "7")) == (
        1, "", "orch: ticket worktree %s is not on a branch (detached HEAD)\n" % wt)
    assert rebasing(wt)
    assert tips(ticket7_repo) == before


def refusing_hook(repo, tmp_path, script):
    """A pre-rebase hook running <script>, through core.hooksPath."""
    hooks = tmp_path / "hooks"
    hooks.mkdir()
    hook = hooks / "pre-rebase"
    hook.write_text("#!/bin/sh\n" + script)
    hook.chmod(0o755)
    run_git(repo, "config", "core.hooksPath", str(hooks))


def test_a_rebase_failing_without_a_conflict_exits_1_naming_git_s_first_line(ticket7_repo, seed,
                                                                             capsys, tmp_path):
    wt = wt_path(ticket7_repo, 7)
    work(wt, "ticket.txt", "one")
    work(ticket7_repo, "other.txt", "landed-first")
    before = tips(ticket7_repo)
    refusing_hook(ticket7_repo, tmp_path, 'echo "no rebasing today"\necho "second line"\nexit 1\n')

    assert died_of(capsys, lambda: orch_ticket(seed, "merge", "7")) == (
        1, "", "orch: rebasing %s onto %s failed: no rebasing today\n" % (TICKET7, TICKET_PARENT))
    assert tips(ticket7_repo) == before
    assert not rebasing(wt)


def test_a_rebase_git_refuses_over_a_clean_tree_am_exits_1_naming_git_s_reason(ticket7_repo, seed,
                                                                                capsys):
    wt = wt_path(ticket7_repo, 7)
    work(wt, "ticket.txt", "one")
    work(ticket7_repo, "other.txt", "landed-first")
    stopped_am(wt, "feature.txt")
    before = tips(ticket7_repo)

    code, out, err = died_of(capsys, lambda: orch_ticket(seed, "merge", "7"))

    assert (code, out) == (1, "")
    assert err.startswith("orch: rebasing %s onto %s failed: " % (TICKET7, TICKET_PARENT))
    assert "'git am' is in progress" in err and err.count("\n") == 1
    assert (tips(ticket7_repo), am_stopped(wt)) == (before, True)


def test_a_fast_forward_failing_after_a_clean_rebase_leaves_the_ticket_branch_rebased(ticket7_repo,
                                                                                      seed, capsys):
    wt = wt_path(ticket7_repo, 7)
    work(wt, "ticket.txt", "one")
    work(ticket7_repo, "other.txt", "landed-first")
    flow_tip = tip(ticket7_repo, TICKET_PARENT)
    # A git run holding the checkout's index: status still reads the tree
    # clean, but no merge can write it.
    lock = ticket7_repo / ".git" / "index.lock"
    lock.write_text("")

    code, out, err = died_of(capsys, lambda: orch_ticket(seed, "merge", "7"))

    lock.unlink()
    assert (code, out) == (1, "")
    # git's own lines first, whichever prefix its version puts on them.
    assert err.split(": ", 1)[1].startswith("Unable to create '%s'" % lock)
    assert err.endswith("orch: could not fast-forward %s to %s in %s\n"
                        % (TICKET_PARENT, TICKET7, ticket7_repo))
    assert tip(ticket7_repo, TICKET_PARENT) == flow_tip
    assert run_git(ticket7_repo, "rev-parse", TICKET7 + "~1") == flow_tip
    assert subjects(ticket7_repo, TICKET7, 1) == ["ticket.txt: one"]


def refused_changing_nothing(repo, seed, capsys, err, n="7"):
    """`ticket merge <n>` dies with <err>, both of ticket 7's branches at
    their prior tips."""
    before = tips(repo)
    assert died_of(capsys, lambda: orch_ticket(seed, "merge", n)) == (1, "", err)
    assert tips(repo) == before


def test_merge_refuses_a_dirty_tree_on_either_side(ticket7_repo, seed, capsys):
    wt = wt_path(ticket7_repo, 7)
    work(wt, "ticket.txt", "one")
    Path(wt, "README.md").write_text("dirty\n")

    refused_changing_nothing(ticket7_repo, seed, capsys,
                             "orch: ticket worktree %s is dirty - commit or"
                             " discard its changes first\n" % wt)
    assert Path(wt, "README.md").read_text() == "dirty\n"
    run_git(wt, "checkout", "-q", "--", "README.md")
    (ticket7_repo / "README.md").write_text("dirty\n")

    refused_changing_nothing(ticket7_repo, seed, capsys,
                             "orch: %s, the checkout of %s, is dirty - commit or discard its"
                             " changes first\n" % (ticket7_repo, TICKET_PARENT))
    assert (ticket7_repo / "README.md").read_text() == "dirty\n"


def test_merge_refuses_a_forked_from_branch_checked_out_nowhere(ticket7_repo, seed, capsys):
    work(wt_path(ticket7_repo, 7), "ticket.txt", "one")
    run_git(ticket7_repo, "checkout", "-q", "--detach")

    refused_changing_nothing(ticket7_repo, seed, capsys,
                             "orch: %s, the branch %s was forked from, is checked out nowhere"
                             " - check it out first\n" % (TICKET_PARENT, TICKET7))


def test_merge_refuses_a_branch_recording_no_forked_from_branch(ticket7_repo, seed, capsys):
    work(wt_path(ticket7_repo, 7), "ticket.txt", "one")
    run_git(ticket7_repo, "config", "--unset", "branch.%s.orchestrator-ticket-parent" % TICKET7)

    refused_changing_nothing(ticket7_repo, seed, capsys,
                             "orch: branch %s records no forked-from branch\n" % TICKET7)


def test_merge_refuses_a_ticket_worktree_whose_directory_is_gone(ticket7_repo, seed, capsys):
    wt = wt_path(ticket7_repo, 7)
    work(wt, "ticket.txt", "one")
    shutil.rmtree(wt)

    refused_changing_nothing(ticket7_repo, seed, capsys,
                             "orch: no ticket worktree for ticket 7 at %s\n" % wt)
    assert "\nworktree %s\n" % wt in "\n" + run_git(ticket7_repo, "worktree", "list", "--porcelain")


def test_merge_fast_forwards_a_parent_checked_out_in_a_linked_worktree(ticket_repo, seed, capsys,
                                                                       tmp_path, monkeypatch):
    linked = tmp_path.resolve() / "elsewhere" / "linked"
    run_git(ticket_repo, "worktree", "add", "-q", "-b", "orch/6-other", str(linked))
    monkeypatch.chdir(linked)
    work(added(capsys, 4), "ticket.txt", "four")
    work(linked, "other.txt", "landed-first")

    assert orch_ticket(seed, "merge", "4") == 0

    assert run_git(linked, "rev-parse", "HEAD") == tip(ticket_repo, "orch/6-other--t4")
    assert subjects(linked, "HEAD", 2) == ["ticket.txt: four", "other.txt: landed-first"]
    assert (linked / "ticket.txt").read_text() == "four\n"
    assert run_git(ticket_repo, "branch", "--show-current") == TICKET_PARENT


def test_merge_lands_the_branch_checked_out_leaving_the_ticket_s_own(ticket_repo, seed, capsys):
    switched(ticket_repo, capsys, 24)
    own_tip = tip(ticket_repo, TICKET_PARENT + "--t24")

    assert orch_ticket(seed, "merge", "24") == 0

    assert tip(ticket_repo, TICKET_PARENT) == tip(ticket_repo, "other-24")
    assert tip(ticket_repo, TICKET_PARENT + "--t24") == own_tip


# --- ticket merge beside a same-named tag (#2337) ---------------------------------------


def test_merge_lands_on_the_parent_branch_never_a_tag_named_like_it(ticket7_repo, seed):
    old = run_git(ticket7_repo, "rev-parse", "HEAD~1")
    work(wt_path(ticket7_repo, 7), "ticket.txt", "one")
    work(ticket7_repo, "other.txt", "landed-first")
    run_git(ticket7_repo, "tag", TICKET_PARENT, old)
    flow_tip = tip(ticket7_repo, TICKET_PARENT)

    assert orch_ticket(seed, "merge", "7") == 0

    assert run_git(ticket7_repo, "rev-parse", "refs/heads/%s~1" % TICKET7) == flow_tip


def test_merge_lands_the_ticket_branch_never_a_tag_named_like_it(ticket7_repo, seed):
    old = run_git(ticket7_repo, "rev-parse", "HEAD~1")
    work(wt_path(ticket7_repo, 7), "ticket.txt", "one")
    run_git(ticket7_repo, "tag", TICKET7, old)

    assert orch_ticket(seed, "merge", "7") == 0

    assert tip(ticket7_repo, TICKET_PARENT) == tip(ticket7_repo, TICKET7)


# --- ticket reclaim (ADR-0054) ----------------------------------------------------------

SPEC = 90
# A ticket branch of the run's branch with no worktree.
TICKET8 = TICKET_PARENT + "--t8"


def reclaim_setup(repo, seed, capsys, count):
    """A flow on TICKET_PARENT for spec issue #90, active in implement, with
    .orchestrator/ git-excluded as a real flow's is, and <count> published
    tickets numbered 7 on, each with a ticket worktree holding one commit,
    t<k>.txt reading "work <k>". Ticket 7's worktree is already there, so a
    caller with a <count> of 1 or more takes ticket7_repo; `add` makes the
    others'."""
    seed.issue(SPEC, "open")
    for k in range(7, 7 + count):
        seed.issue(k, "open")
        seed.sub_issue(SPEC, k)
        wt = wt_path(repo, 7) if k == 7 else added(capsys, k)
        work(wt, "t%d.txt" % k, "work %d" % k)
    exclude_orch_dirs(Git())
    hold_flow(repo, phase="implement", branch=TICKET_PARENT, issue=SPEC)


def reclaim(seed, env=None):
    """`ticket reclaim 90`: its exit code."""
    return orch_ticket(seed, "reclaim", str(SPEC), env=env)


def has_worktree(repo, n):
    return os.path.exists(wt_path(repo, n) + "/.git")


def removed(n, branch=True):
    """The lines a teardown of ticket <n>'s worktree, and its branch when
    <branch>, prints."""
    return "removed the worktree of ticket #%s\n" % n + (
        "deleted the branch of ticket #%s\n" % n if branch else "")


def test_a_reported_merged_ticket_is_closed_and_removed_and_a_rerun_does_nothing(ticket7_repo, seed,
                                                                                 capsys, tmp_path,
                                                                                 monkeypatch):
    reclaim_setup(ticket7_repo, seed, capsys, 1)
    save_report(ticket7_repo, 7)
    assert orch_ticket(seed, "merge", "7") == 0
    gh = CloseReasonsRecorded(seed)
    move_elsewhere(tmp_path, monkeypatch)

    assert orch_ticket_at(ticket7_repo, seed, "reclaim", str(SPEC), gh=gh) == 0

    assert capsys.readouterr() == ("closed ticket #7\n" + removed(7), "")
    assert seed.state_of(7) == "CLOSED"
    assert gh.closes == [(7, "completed")]
    assert not has_worktree(ticket7_repo, 7) and not has_branch(ticket7_repo, TICKET7)
    assert orch_ticket_at(ticket7_repo, seed, "reclaim", str(SPEC)) == 0
    assert capsys.readouterr() == ("", "")


def test_a_reported_unmerged_dirty_ticket_is_reset_merged_closed_and_removed(ticket7_repo, seed,
                                                                             capsys):
    reclaim_setup(ticket7_repo, seed, capsys, 1)
    save_report(ticket7_repo, 7)
    (wt_dir(ticket7_repo, 7) / "untracked.txt").write_text("junk\n")
    (wt_dir(ticket7_repo, 7) / "t7.txt").write_text("work 7\nmore\n")
    work(ticket7_repo, "other.txt", "landed-first")

    assert reclaim(seed) == 0

    assert capsys.readouterr() == ("merged ticket #7\nclosed ticket #7\n" + removed(7), "")
    assert (ticket7_repo / "t7.txt").read_text() == "work 7\n"
    assert subjects(ticket7_repo, TICKET_PARENT, 1) == ["t7.txt: work 7"]
    assert not has_worktree(ticket7_repo, 7)


CONFLICT = ("orch: rebasing %s onto %s hit a conflict - aborted; both branches are as they"
            " were\n" % (TICKET7, TICKET_PARENT))


def test_a_conflict_exits_3_with_both_tips_kept_and_later_leftovers_untouched(ticket7_repo, seed,
                                                                              capsys):
    reclaim_setup(ticket7_repo, seed, capsys, 2)
    save_report(ticket7_repo, 7)
    save_report(ticket7_repo, 8)
    conflicting(ticket7_repo, 7)
    before = tips(ticket7_repo)

    assert died_of(capsys, lambda: reclaim(seed)) == (3, "conflict 7\n", CONFLICT)
    assert tips(ticket7_repo) == before
    assert seed.state_of(7) == "OPEN"
    assert (has_worktree(ticket7_repo, 8), seed.state_of(8)) == (True, "OPEN")


def test_a_reported_worktree_left_mid_rebase_is_reset_then_its_conflict_reported(ticket7_repo, seed,
                                                                                 capsys):
    reclaim_setup(ticket7_repo, seed, capsys, 1)
    save_report(ticket7_repo, 7)
    mid_rebase(ticket7_repo, wt_path(ticket7_repo, 7))

    assert died_of(capsys, lambda: reclaim(seed)) == (3, "conflict 7\n", CONFLICT)
    assert not rebasing(wt_path(ticket7_repo, 7))


def test_a_reported_worktree_whose_rebase_stopped_without_a_conflict_is_reset_then_landed(
        ticket7_repo, seed, capsys):
    reclaim_setup(ticket7_repo, seed, capsys, 1)
    save_report(ticket7_repo, 7)
    wt = wt_path(ticket7_repo, 7)
    work(ticket7_repo, "other.txt", "landed-first")
    run_git_failing(wt, "rebase", "-q", "--exec", "false", TICKET_PARENT)
    assert rebasing(wt)

    assert reclaim(seed) == 0

    assert capsys.readouterr() == ("merged ticket #7\nclosed ticket #7\n" + removed(7), "")
    assert subjects(ticket7_repo, TICKET_PARENT, 1) == ["t7.txt: work 7"]
    assert seed.state_of(7) == "CLOSED"
    assert not has_worktree(ticket7_repo, 7) and not has_branch(ticket7_repo, TICKET7)


def test_unreported_worktrees_are_discarded_leaving_their_tickets_open(ticket7_repo, seed, capsys):
    reclaim_setup(ticket7_repo, seed, capsys, 2)
    (wt_dir(ticket7_repo, 8) / "untracked.txt").write_text("junk\n")
    (wt_dir(ticket7_repo, 8) / "t8.txt").write_text("work 8\nmore\n")

    assert reclaim(seed) == 0

    assert capsys.readouterr() == (removed(7) + "discarded ticket #7\n" + removed(8)
                                   + "discarded ticket #8\n", "")
    assert not any(has_worktree(ticket7_repo, n)
                   or has_branch(ticket7_repo, "%s--t%s" % (TICKET_PARENT, n)) for n in (7, 8))
    assert (seed.state_of(7), seed.state_of(8)) == ("OPEN", "OPEN")


@pytest.mark.parametrize("is_reported, printed, state", [
    (False, removed(7) + "discarded ticket #7\n", "OPEN"),
    (True, "merged ticket #7\nclosed ticket #7\n" + removed(7), "CLOSED"),
], ids=["unreported", "reported-unmerged"])
def test_a_ticket_worktree_holding_a_nested_repository_is_reclaimed(ticket7_repo, seed, capsys,
                                                                    is_reported, printed, state):
    reclaim_setup(ticket7_repo, seed, capsys, 1)
    if is_reported:
        save_report(ticket7_repo, 7)
    git_repo(wt_dir(ticket7_repo, 7) / "fixture")

    assert reclaim(seed) == 0

    assert capsys.readouterr() == (printed, "")
    assert (has_worktree(ticket7_repo, 7), seed.state_of(7)) == (False, state)
    assert (ticket7_repo / "t7.txt").exists() is is_reported


@pytest.mark.parametrize("is_reported, printed, state", [
    (False, removed(7) + "discarded ticket #7\n", "OPEN"),
    (True, "merged ticket #7\nclosed ticket #7\n" + removed(7), "CLOSED"),
], ids=["unreported", "reported-unmerged"])
def test_a_ticket_worktree_holding_a_stopped_am_is_reclaimed_landing_none_of_its_patches(
        ticket7_repo, seed, capsys, is_reported, printed, state):
    reclaim_setup(ticket7_repo, seed, capsys, 1)
    if is_reported:
        save_report(ticket7_repo, 7)
    stopped_am(wt_path(ticket7_repo, 7), "feature.txt")

    assert reclaim(seed) == 0

    assert capsys.readouterr() == (printed, "")
    assert (has_worktree(ticket7_repo, 7), seed.state_of(7)) == (False, state)
    assert subjects(ticket7_repo, TICKET_PARENT, 1) == [
        "t7.txt: work 7" if is_reported else "feature"]


def test_a_reported_ticket_whose_leftover_outlives_the_discard_is_kept_naming_it(ticket7_repo, seed,
                                                                                 capsys):
    reclaim_setup(ticket7_repo, seed, capsys, 1)
    save_report(ticket7_repo, 7)
    wt = wt_path(ticket7_repo, 7)
    # A gitlink on the ticket branch: the discard's reset never reaches into it.
    nested = Path(wt, "fixture")
    git_repo(nested)
    committed(nested, {"f.txt": "one\n"}, "nested")
    run_git(wt, "add", "fixture")
    run_git(wt, "commit", "-qm", "gitlink")
    (nested / "f.txt").write_text("two\n")
    before = tips(ticket7_repo)

    assert died_of(capsys, lambda: reclaim(seed)) == (
        1, "", "orch: ticket #7: git clean left fixture in %s - remove them yourself, then run"
        " the command again\n" % wt)
    assert (tips(ticket7_repo), seed.state_of(7)) == (before, "OPEN")
    assert has_worktree(ticket7_repo, 7)
    assert has_report(ticket7_repo, 7)


def test_a_collapsed_breakdown_s_merged_ticket_is_removed_never_closing_the_spec(ticket_repo, seed,
                                                                                 capsys):
    reclaim_setup(ticket_repo, seed, capsys, 0)
    work(added(capsys, SPEC), "t90.txt", "work")
    save_report(ticket_repo, SPEC)
    run_git(ticket_repo, "merge", "-q", "--ff-only", "%s--t%s" % (TICKET_PARENT, SPEC))

    assert reclaim(seed) == 0

    assert capsys.readouterr() == ("ticket #90 already landed\n" + removed(SPEC), "")
    assert seed.state_of(SPEC) == "OPEN"
    assert not has_worktree(ticket_repo, SPEC)


def test_a_collapsed_ticket_already_landed_keeps_its_report_and_the_spec_open(ticket_repo, seed,
                                                                              capsys):
    reclaim_setup(ticket_repo, seed, capsys, 0)
    save_report(ticket_repo, SPEC)

    assert reclaim(seed) == 0

    assert capsys.readouterr() == ("ticket #90 already landed\n", "")
    assert report_path(ticket_repo, SPEC).read_text() == "Ticket: #90\n"
    assert seed.state_of(SPEC) == "OPEN"


def test_a_closed_spec_issue_s_saved_report_still_makes_it_a_leftover_its_state_never_read(
        ticket_repo, seed, capsys):
    reclaim_setup(ticket_repo, seed, capsys, 0)
    seed.issue(SPEC, "closed")
    save_report(ticket_repo, SPEC)
    seed.fail("adapter_issue_state", GH_502)
    gh = CloseReasonsRecorded(seed)

    assert orch_ticket(seed, "reclaim", str(SPEC), gh=gh) == 0

    assert capsys.readouterr() == ("ticket #90 already landed\n", "")
    assert gh.closes == []


def test_reclaim_leaves_the_local_issue_a_foreign_sub_issue_shares_its_number_with(
        ticket_repo, seed, capsys):
    seed.issue(12, "open")
    seed_foreign_12(seed)
    exclude_orch_dirs(Git())
    hold_flow(ticket_repo, phase="implement", branch=TICKET_PARENT, issue=40)
    save_report(ticket_repo, 12)
    before = seed.settled()

    assert orch_ticket(seed, "reclaim", "40") == 0

    assert capsys.readouterr() == ("", FOREIGN_LEFT_OUT % 40)
    assert seed.settled() == before
    assert report_path(ticket_repo, 12).read_text() == "Ticket: #12\n"


def test_a_failed_close_dies_naming_the_ticket_touching_no_later_leftover(ticket7_repo, seed,
                                                                          capsys):
    reclaim_setup(ticket7_repo, seed, capsys, 2)
    save_report(ticket7_repo, 7)
    save_report(ticket7_repo, 8)
    run_git(ticket7_repo, "merge", "-q", "--ff-only", TICKET7)
    seed.fail("adapter_issue_close", GH_502)

    assert died_of(capsys, lambda: reclaim(seed)) == (
        1, "", "orch: gh could not close ticket #7: HTTP 502: Bad Gateway\n")
    assert (has_worktree(ticket7_repo, 8), seed.state_of(8)) == (True, "OPEN")


def test_a_leftover_the_listing_holds_is_closed_with_no_state_read_of_its_own(ticket7_repo, seed,
                                                                              capsys):
    reclaim_setup(ticket7_repo, seed, capsys, 1)
    save_report(ticket7_repo, 7)
    seed.fail("adapter_issue_state", GH_502)

    assert reclaim(seed) == 0

    assert capsys.readouterr() == ("merged ticket #7\nclosed ticket #7\n" + removed(7), "")
    assert seed.state_of(7) == "CLOSED"


def test_a_leftover_the_listing_lacks_whose_state_read_fails_once_merged_is_closed_by_a_rerun(
        ticket7_repo, seed, capsys):
    reclaim_setup(ticket7_repo, seed, capsys, 0)
    seed.issue(7, "open")
    work(wt_path(ticket7_repo, 7), "t7.txt", "work 7")
    save_report(ticket7_repo, 7)
    seed.fail("adapter_issue_state", GH_502)

    assert died_of(capsys, lambda: reclaim(seed)) == (
        1, "merged ticket #7\n", "orch: gh could not read ticket #7: HTTP 502: Bad Gateway\n")
    assert seed.state_of(7) == "OPEN"
    assert has_worktree(ticket7_repo, 7) and has_branch(ticket7_repo, TICKET7)
    assert has_report(ticket7_repo, 7)

    seed.unfail()
    assert reclaim(seed) == 0

    assert capsys.readouterr() == ("closed ticket #7\n" + removed(7), "")
    assert seed.state_of(7) == "CLOSED"
    assert not has_worktree(ticket7_repo, 7) and not has_branch(ticket7_repo, TICKET7)
    assert has_report(ticket7_repo, 7)


def branch_alone(repo):
    """Ticket 7's worktree taken out, its branch left standing."""
    run_git(repo, "worktree", "remove", "--force", wt_path(repo, 7))


def test_a_branch_left_with_no_worktree_is_deleted_and_only_the_branch_noted(ticket7_repo, seed,
                                                                             capsys):
    reclaim_setup(ticket7_repo, seed, capsys, 1)
    save_report(ticket7_repo, 7)
    run_git(ticket7_repo, "merge", "-q", "--ff-only", TICKET7)
    branch_alone(ticket7_repo)

    assert reclaim(seed) == 0

    assert capsys.readouterr() == ("closed ticket #7\ndeleted the branch of ticket #7\n", "")
    assert not has_branch(ticket7_repo, TICKET7)


DISCARDED_BRANCH = "deleted the branch of ticket #7\ndiscarded ticket #7\n"


def test_the_branch_a_killed_add_left_is_discarded_and_add_then_succeeds(ticket_repo, seed, capsys):
    reclaim_setup(ticket_repo, seed, capsys, 0)
    seed.issue(7, "open")
    seed.sub_issue(SPEC, 7)
    # What a kill after add's first step leaves: no worktree, no ticket parent.
    run_git(ticket_repo, "branch", "-q", TICKET7)

    assert reclaim(seed) == 0

    assert capsys.readouterr() == (DISCARDED_BRANCH, "")
    assert not has_branch(ticket_repo, TICKET7)
    assert seed.state_of(7) == "OPEN"
    assert added(capsys, 7) == wt_path(ticket_repo, 7)


@pytest.mark.parametrize("is_reported", [False, True], ids=["unreported", "reported"])
def test_an_unmerged_branch_with_no_worktree_is_discarded_with_its_report(ticket7_repo, seed,
                                                                          capsys, is_reported):
    reclaim_setup(ticket7_repo, seed, capsys, 1)
    if is_reported:
        save_report(ticket7_repo, 7)
    branch_alone(ticket7_repo)

    assert reclaim(seed) == 0

    assert capsys.readouterr() == (DISCARDED_BRANCH, "")
    assert (has_branch(ticket7_repo, TICKET7), has_report(ticket7_repo, 7)) == (False, False)
    assert seed.state_of(7) == "OPEN"


def test_a_closed_ticket_s_merged_branch_with_no_worktree_is_deleted_discarding_nothing(
        ticket7_repo, seed, capsys):
    reclaim_setup(ticket7_repo, seed, capsys, 1)
    save_report(ticket7_repo, 7)
    assert orch_ticket(seed, "merge", "7") == 0
    assert orch_ticket(seed, "close", "7") == 0
    branch_alone(ticket7_repo)

    assert reclaim(seed) == 0

    assert capsys.readouterr() == ("deleted the branch of ticket #7\n", "")
    assert not has_branch(ticket7_repo, TICKET7)
    assert (has_report(ticket7_repo, 7), seed.state_of(7)) == (True, "CLOSED")


def test_leftover_branches_cost_no_more_worktree_list_and_branch_reads_than_none(ticket_repo, seed,
                                                                                capsys):
    reclaim_setup(ticket_repo, seed, capsys, 0)
    for n in (7, 8, 9):
        run_git(ticket_repo, "branch", "-q", "%s--t%d" % (TICKET_PARENT, n))

    def reads():
        git = CountingGit(Git())
        assert ticket.run(["reclaim", str(SPEC)], run_context(git, CLAUDE), gh=fake(seed)) == 0
        return (capsys.readouterr().out.count("discarded ticket"),
                git.by_method["worktree_list"], git.by_method["current_branch"])

    discarded, *with_leftovers = reads()
    discarded_again, *with_none = reads()

    assert (discarded, discarded_again) == (3, 0)
    assert with_leftovers == with_none


def test_a_branch_that_is_no_ticket_s_of_the_run_s_branch_is_left_alone(ticket_repo, seed, capsys):
    reclaim_setup(ticket_repo, seed, capsys, 0)
    others = ["orch/6-other--t7", TICKET_PARENT + "-more--t7", TICKET7 + "--t8",
              TICKET_PARENT + "--t", TICKET_PARENT + "--t0", TICKET_PARENT + "--t07",
              TICKET_PARENT + "--t7x"]
    for name in others:
        run_git(ticket_repo, "branch", "-q", name)

    assert reclaim(seed) == 0

    assert capsys.readouterr() == ("", "")
    assert [name for name in others if not has_branch(ticket_repo, name)] == []


def test_a_branch_list_git_cannot_read_dies_naming_the_read_discarding_nothing(
        ticket7_repo, seed, capsys, monkeypatch):
    reclaim_setup(ticket7_repo, seed, capsys, 1)
    monkeypatch.setattr(Git, "local_branches", lambda self: None)

    assert died_of(capsys, lambda: reclaim(seed)) == (
        1, "", "orch: could not read the local branches - git for-each-ref failed\n")
    assert (has_worktree(ticket7_repo, 7), has_branch(ticket7_repo, TICKET7)) == (True, True)


def test_a_saved_report_that_cannot_be_removed_keeps_its_unmerged_branch(ticket7_repo, seed,
                                                                         capsys):
    reclaim_setup(ticket7_repo, seed, capsys, 1)
    save_report(ticket7_repo, 7)
    branch_alone(ticket7_repo)

    with read_only(report_path(ticket7_repo, 7).parent):
        assert died_of(capsys, lambda: reclaim(seed)) == (
            1, "", "orch: could not remove ticket #7's saved report\n")
    assert (has_branch(ticket7_repo, TICKET7), has_report(ticket7_repo, 7)) == (True, True)


def test_a_discard_cut_short_at_the_branch_is_discarded_again_never_read_as_landed(
        ticket7_repo, seed, capsys, tmp_path):
    reclaim_setup(ticket7_repo, seed, capsys, 1)
    save_report(ticket7_repo, 7)
    branch_alone(ticket7_repo)
    # Git refuses to delete a branch another worktree has checked out.
    holder = str(tmp_path / "holder")
    run_git(ticket7_repo, "worktree", "add", "-q", holder, TICKET7)

    code, out, err = died_of(capsys, lambda: reclaim(seed))

    assert (code, out) == (1, "")
    assert err.endswith("orch: ticket #7: could not delete branch %s\n" % TICKET7)
    assert (has_branch(ticket7_repo, TICKET7), has_report(ticket7_repo, 7)) == (True, False)
    run_git(ticket7_repo, "worktree", "remove", holder)
    assert reclaim(seed) == 0
    assert capsys.readouterr() == (DISCARDED_BRANCH, "")
    assert not has_branch(ticket7_repo, TICKET7)
    assert seed.state_of(7) == "OPEN"


def test_a_ticket_whose_attempt_remove_unmerged_discarded_is_left_open(ticket7_repo, seed, capsys):
    reclaim_setup(ticket7_repo, seed, capsys, 1)
    save_report(ticket7_repo, 7)
    assert orch_tw("remove", "7", "--unmerged") == 0

    assert reclaim(seed) == 0

    assert capsys.readouterr() == ("", "")
    assert seed.state_of(7) == "OPEN"


def test_a_ticket_whose_remove_unmerged_was_cut_short_at_the_branch_is_left_open(ticket7_repo, seed,
                                                                                 capsys):
    reclaim_setup(ticket7_repo, seed, capsys, 1)
    save_report(ticket7_repo, 7)
    lock = lock_ref(ticket7_repo, TICKET7)
    assert died_of(capsys, lambda: orch_tw("remove", "7", "--unmerged"))[0] == 1
    lock.unlink()

    assert reclaim(seed) == 0

    assert capsys.readouterr() == (DISCARDED_BRANCH, "")
    assert not has_branch(ticket7_repo, TICKET7)
    assert seed.state_of(7) == "OPEN"


def test_a_ticket_readded_with_no_commit_after_remove_unmerged_is_left_open(ticket7_repo, seed,
                                                                            capsys):
    reclaim_setup(ticket7_repo, seed, capsys, 1)
    save_report(ticket7_repo, 7)
    assert orch_tw("remove", "7", "--unmerged") == 0
    added(capsys, 7)

    assert reclaim(seed) == 0

    assert capsys.readouterr() == (removed(7) + "discarded ticket #7\n", "")
    assert not has_worktree(ticket7_repo, 7) and not has_branch(ticket7_repo, TICKET7)
    assert seed.state_of(7) == "OPEN"


def test_a_worktree_on_another_branch_loses_the_ticket_s_own_branch(ticket7_repo, seed, capsys):
    reclaim_setup(ticket7_repo, seed, capsys, 1)
    run_git(wt_path(ticket7_repo, 7), "checkout", "-q", "-b", "elsewhere")

    assert reclaim(seed) == 0

    assert capsys.readouterr() == (removed(7) + "discarded ticket #7\n", "")
    assert not has_worktree(ticket7_repo, 7) and not has_branch(ticket7_repo, TICKET7)
    assert has_branch(ticket7_repo, "elsewhere")


def test_a_worktree_that_cannot_be_removed_dies_naming_the_ticket(ticket7_repo, seed, capsys):
    reclaim_setup(ticket7_repo, seed, capsys, 1)
    run_git(ticket7_repo, "worktree", "lock", wt_path(ticket7_repo, 7))

    code, out, err = died_of(capsys, lambda: reclaim(seed))

    assert (code, out) == (1, "")
    assert err.endswith("orch: could not remove ticket worktree %s\norch: ticket #7: could not"
                        " remove its worktree %s\n"
                        % (wt_path(ticket7_repo, 7), wt_path(ticket7_repo, 7)))
    assert has_worktree(ticket7_repo, 7)


def test_a_branch_delete_failing_after_the_worktree_went_dies_naming_the_branch(ticket7_repo, seed,
                                                                                capsys,
                                                                                monkeypatch):
    reclaim_setup(ticket7_repo, seed, capsys, 1)
    # Not a ref lock: the discard's reset writes the ticket branch's ref too.
    monkeypatch.setattr(Git, "branch_delete", lambda self, name: GitFailure(1, "error: no\n"))

    assert died_of(capsys, lambda: reclaim(seed)) == (
        1, removed(7, branch=False), "error: no\norch: could not delete branch %s\n"
        "orch: ticket #7: could not delete branch %s\n" % (TICKET7, TICKET7))
    assert (has_worktree(ticket7_repo, 7), has_branch(ticket7_repo, TICKET7)) == (False, True)


def test_a_discard_failing_before_any_removal_gets_the_worktree_line(ticket7_repo, seed, capsys):
    reclaim_setup(ticket7_repo, seed, capsys, 1)
    wt = wt_path(ticket7_repo, 7)
    # A git run holding the ticket worktree's index, so its reset cannot run.
    lock = git_dir_of(wt) / "index.lock"
    lock.write_text("")

    code, out, err = died_of(capsys, lambda: reclaim(seed))
    assert (code, out) == (1, "")
    assert err.startswith("fatal: Unable to create '%s': File exists.\n" % lock)
    assert err.endswith(
        "\norch: ticket #7: git reset --hard failed in %s\norch: ticket #7: could not"
        " remove its worktree %s\n" % (wt, wt))
    assert (has_worktree(ticket7_repo, 7), has_branch(ticket7_repo, TICKET7)) == (True, True)


def test_a_plain_directory_at_the_recorded_path_is_refused_keeping_all_three(ticket7_repo, seed,
                                                                             capsys):
    reclaim_setup(ticket7_repo, seed, capsys, 1)
    wt = wt_path(ticket7_repo, 7)
    shutil.rmtree(wt)
    os.mkdir(wt)

    code, out, err = died_of(capsys, lambda: reclaim(seed))

    assert (code, out) == (1, "")
    assert "delete it and run the command again" in err
    assert err.endswith("orch: ticket #7: could not remove its worktree %s\n" % wt)
    assert os.path.isdir(wt) and has_branch(ticket7_repo, TICKET7)
    assert orch_tw("list") == 0
    assert capsys.readouterr().out == "7 %s\n" % wt


@pytest.mark.parametrize("landed, branch, printed", [
    (True, True, "closed ticket #7\n" + removed(7)),
    (False, False, removed(7, branch=False) + "discarded ticket #7\n"),
], ids=["merged-branch", "unreported-nobranch"])
def test_a_leftover_whose_directory_is_gone_has_its_record_cleared(ticket7_repo, seed, capsys,
                                                                   tmp_path, landed, branch,
                                                                   printed):
    reclaim_setup(ticket7_repo, seed, capsys, 1)
    wt = wt_path(ticket7_repo, 7)
    stale = str(tmp_path.resolve() / "stale")
    if landed:
        # Another record whose directory is gone, which is no leftover.
        run_git(ticket7_repo, "worktree", "add", "-q", "-b", "rc-stale", stale)
        shutil.rmtree(stale)
        save_report(ticket7_repo, 7)
        run_git(ticket7_repo, "merge", "-q", "--ff-only", TICKET7)
    if not branch:
        run_git(wt, "checkout", "-q", "--detach")
        run_git(ticket7_repo, "branch", "-q", "-D", TICKET7)
    shutil.rmtree(wt)

    assert reclaim(seed) == 0

    assert capsys.readouterr() == (printed, "")
    assert orch_tw("list") == 0
    assert capsys.readouterr().out == ""
    assert not has_branch(ticket7_repo, TICKET7)
    if landed:
        assert "worktree %s\n" % stale in (
            run_git(ticket7_repo, "worktree", "list", "--porcelain") + "\n")


def test_a_dirty_flow_branch_is_refused_in_a_plain_main_checkout_and_discarded_by_autopilot(
        ticket7_repo, seed, capsys):
    reclaim_setup(ticket7_repo, seed, capsys, 1)
    save_report(ticket7_repo, 7)
    run_git(ticket7_repo, "branch", "-q", TICKET8)
    (ticket7_repo / "README.md").write_text("# repo\nhand\n")

    code, out, err = died_of(capsys, lambda: reclaim(seed))

    assert (code, out) == (1, "")
    assert "reset --hard" in err
    assert (has_worktree(ticket7_repo, 7), seed.state_of(7)) == (True, "OPEN")
    assert has_branch(ticket7_repo, TICKET8)
    assert run_git(ticket7_repo, "status", "--porcelain") == "M README.md"
    assert reclaim(seed, env=AUTOPILOT) == 0
    assert run_git(ticket7_repo, "status", "--porcelain") == ""
    assert (has_worktree(ticket7_repo, 7), seed.state_of(7)) == (False, "CLOSED")


def test_a_clean_tree_am_on_the_flow_s_branch_is_discarded_by_autopilot_and_reclaim_goes_on(
        ticket7_repo, seed, capsys):
    reclaim_setup(ticket7_repo, seed, capsys, 1)
    before = stopped_am(ticket7_repo, "feature.txt")

    assert reclaim(seed, env=AUTOPILOT) == 0

    assert capsys.readouterr() == (removed(7) + "discarded ticket #7\n", "")
    assert (am_stopped(ticket7_repo), tip(ticket7_repo, TICKET_PARENT)) == (False, before)


def on_branch(repo, name, base=True):
    """<name> made and checked out, recording a base when <base>."""
    run_git(repo, "checkout", "-q", "-b", name)
    if base:
        run_git(repo, "config", "branch.%s.orchestrator-base" % name, "main")


@pytest.mark.parametrize("state, branch, message", [
    (RECLAIM_ACTIVE, ("stray", False),
     "the current branch stray is not the flow's branch %s" % TICKET_PARENT),
    (RECLAIM_DONE, None,
     "no active flow, and %s is not a quick implementation's branch for #90" % TICKET_PARENT),
], ids=["another-branch", "no-flow"])
def test_the_guard_refuses_any_branch_but_the_run_s_own_discarding_nothing(ticket7_repo, seed,
                                                                           capsys, state, branch,
                                                                           message):
    reclaim_setup(ticket7_repo, seed, capsys, 1)
    (ticket7_repo / "README.md").write_text("# repo\nhand\n")
    hold_flow(ticket7_repo, **state)
    run_git(ticket7_repo, "branch", "-q", TICKET8)
    if branch:
        on_branch(ticket7_repo, *branch)

    code, out, err = died_of(capsys, lambda: reclaim(seed, env=AUTOPILOT))

    assert (code, out) == (1, "")
    assert message in err and err.endswith(" - nothing was discarded\n")
    assert run_git(ticket7_repo, "status", "--porcelain") == "M README.md"
    assert (has_worktree(ticket7_repo, 7), seed.state_of(7)) == (True, "OPEN")
    assert has_branch(ticket7_repo, TICKET8)


def test_with_no_flow_an_owned_quick_branch_is_reclaimed(ticket7_repo, seed, capsys):
    reclaim_setup(ticket7_repo, seed, capsys, 1)
    (ticket7_repo / "README.md").write_text("# repo\nhand\n")
    hold_flow(ticket7_repo, **RECLAIM_DONE)
    on_branch(ticket7_repo, "quick/90-thing")

    assert reclaim(seed, env=AUTOPILOT) == 0

    assert run_git(ticket7_repo, "status", "--porcelain") == ""
    assert (has_worktree(ticket7_repo, 7), seed.state_of(7)) == (False, "OPEN")



# --- a verb handed a checkout from another repository's directory ----------------


def test_under_a_relative_root_reclaim_finds_the_report_the_report_verb_saved(
        ticket7_repo, seed, capsys, tmp_path, monkeypatch):
    reclaim_setup(ticket7_repo, seed, capsys, 1)
    run_git(ticket7_repo, "merge", "-q", "--ff-only", TICKET7)
    saved = tmp_path / "report.md"
    saved.write_text("Ticket: #7\n")
    move_elsewhere(tmp_path, monkeypatch)

    def relative(*argv):
        # The root is given relative to the adapter's directory,
        # ticket7_repo's parent, so it names no checkout from the process's
        # directory.
        context = run_context(Git(cwd=str(ticket7_repo.parent)), CLAUDE, ticket7_repo.name)
        return ticket.run(list(argv), context, gh=fake(seed))

    assert relative("report", "save", "7", str(saved)) == 0
    assert relative("reclaim", str(SPEC)) == 0

    assert capsys.readouterr() == ("closed ticket #7\n" + removed(7), "")
    assert seed.state_of(7) == "CLOSED"


def test_close_from_another_repository_s_directory_closes_the_issue_on_the_handed_checkout_s_repo(
        ticket_repo, fixture_gh, tmp_path, monkeypatch):
    # The process's repository has no origin, so no repo to close it on.
    run_git(ticket_repo, "remote", "set-url", "origin", GITHUB_ORIGIN["origin"])
    close = ["issue", "close", "7", "--reason", "completed"]
    fixture_gh.reply(close)
    move_elsewhere(tmp_path, monkeypatch)

    context = run_context(Git(), dict(CLAUDE, PATH=fixture_gh.path()), str(ticket_repo))
    assert ticket.run(["close", "7"], context) == 0

    assert fixture_gh.argvs() == [close]
    assert [repo for repo, _, _ in fixture_gh.calls()] == ["acme/widgets"]
