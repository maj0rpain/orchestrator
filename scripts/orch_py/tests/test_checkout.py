"""The checkout concept module's scan, branch reads, in-progress probes,
ticket-worktree refusal, busy-checkout refusal and discard sequence, against
real repositories under pytest's temporary directories - most a private copy
per test of a template built once for this file, the read-only ones built once
and shared: git's worktree semantics are git's, so no fake models them -
FakeGit stands in only for a git step that fails, or to prove a git read is
never made.
Each failure message is the deleted bash Checkout module's, from its own
helpers or those deleted with the bash branch noun, or the deleted bash
ticket-worktree module's, verbatim."""
from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from conftest import (
    AUTOPILOT_ONLY,
    CLAUDE_DETECTED,
    am_stopped,
    commit_of,
    committed,
    conflict_edits,
    died_of,
    git_repo,
    hold_flow,
    mark_side,
    record_base,
    run_git,
    run_git_failing,
    side_checkout,
    stopped_am,
    ticket_t5,
    tip,
    worktree_add,
    write,
    wt_path,
)
from orch.archive import archive_root
from orch.checkout import (
    BoundCheckout,
    Checkout,
    branch_checkout,
    checkout_busy,
    checkouts,
    checkouts_or_die,
    discard_flow_branch_work,
    refuse_busy_checkout,
    refuse_ticket_worktrees,
    require_flow_branch,
    ticket_worktrees_under,
)
from orch.cli import run_context
from orch.git import Git, GitFailure
from orch.git_fake import FakeGit
from orch.ticket_worktree import WORKTREE, ticket_facts

UNREADABLE = "orch: could not read the checkouts - git worktree list failed\n"


@pytest.fixture(scope="module")
def feature_template(tmp_path_factory):
    """A repository with one commit on orch/1-feature, built once for this
    file and never changed after, for feature_repo to copy: its root."""
    root = tmp_path_factory.mktemp("feature") / "main"
    git_repo(root)
    committed(root, {"a.txt": "a\n"}, "first")
    run_git(root, "checkout", "-qb", "orch/1-feature")
    return root


def feature_repo(template, base):
    """A private copy at <base>/main, <base> resolved, of the repository at
    <template>, feature_template's or one built on it: its root."""
    root = base / "main"
    shutil.copytree(str(template), str(root), symlinks=True)
    return root


@pytest.fixture
def main(feature_template, tmp_path):
    """A repository with one commit on orch/1-feature, a private copy of
    feature_template: its root, resolved."""
    return feature_repo(feature_template, tmp_path.resolve())


@pytest.fixture(scope="module")
def walked(feature_template, tmp_path_factory):
    """A <main> of its own, built once for this file and only read, with every
    kind of checkout beside it: (main, its checkouts by name). Its side
    checkouts' markers are empty (alpha), 012 (padded) and 7 and 8 on two
    lines (two); ticket worktree t9 carries a copied marker 9."""
    base = tmp_path_factory.mktemp("walked").resolve()
    main = feature_repo(feature_template, base)
    worktrees = main / ".orchestrator" / "worktrees"
    sides = main / ".orchestrator" / "checkouts"
    side = worktree_add(main, sides / "alpha", "-b", "side-branch")
    made = {
        "side": side,
        "padded": worktree_add(main, sides / "padded", "-b", "padded"),
        "two": worktree_add(main, sides / "two", "-b", "two"),
        "t7": worktree_add(main, worktrees / "t7", "-b", "orch/1-feature--t7"),
        "t3": worktree_add(main, Path(wt_path(side, 3)), "-b", "side-branch--t3"),
        "t8": worktree_add(main, worktrees / "t8", "-b", "orch/1-feature--t8"),
        "spaced": worktree_add(main, base / "hand made", "-b", "spaced"),
        "hand": worktree_add(main, base / "hand", "-b", "handmade"),
        "flowed": worktree_add(main, base / "flowed", "-b", "flowed"),
        "detached": worktree_add(main, base / "detached", "--detach"),
        "gone": worktree_add(main, base / "gone", "-b", "gone"),
    }
    for name in ("t0", "t01", "tfoo", "t9"):
        made[name] = worktree_add(main, worktrees / name, "--detach")
    mark_side(side)
    mark_side(made["padded"], "012\n")
    mark_side(made["two"], "7\n8\n")
    mark_side(made["t9"], "9\n")
    for name in ("t8", "gone"):
        shutil.rmtree(str(made[name]))
    hold_flow(made["flowed"])
    return main, made


def by_path(scan):
    return sorted(scan, key=lambda checkout: checkout.path)


def test_the_scan_classifies_every_checkout_the_main_checkout_first_with_its_marker_issue(walked):
    main, made = walked
    p = {name: str(path) for name, path in made.items()}

    scan = checkouts(Git(cwd=str(made["side"])))

    assert scan[0] == Checkout("main", False, "orch/1-feature", str(main))
    assert by_path(scan[1:]) == by_path([
        Checkout("side", False, "side-branch", p["side"]),
        Checkout("side", False, "padded", p["padded"], "12"),
        Checkout("side", False, "two", p["two"]),
        Checkout("ticket", False, "orch/1-feature--t7", p["t7"]),
        Checkout("ticket", False, "side-branch--t3", p["t3"]),
        Checkout("ticket", False, "orch/1-feature--t8", p["t8"]),
        Checkout("hand-made", False, "spaced", p["spaced"]),
        Checkout("hand-made", False, "handmade", p["hand"]),
        Checkout("hand-made", True, "flowed", p["flowed"]),
        Checkout("hand-made", False, None, p["detached"]),
        Checkout("hand-made", False, "gone", p["gone"]),
        Checkout("hand-made", False, None, p["t0"]),
        Checkout("hand-made", False, None, p["t01"]),
        Checkout("hand-made", False, None, p["tfoo"]),
        Checkout("ticket", False, None, p["t9"]),
    ])


def test_the_scan_outside_a_repository_fails_and_checkouts_or_die_names_it(tmp_path, capsys):
    git = Git(cwd=str(tmp_path))

    assert checkouts(git) is None
    assert died_of(capsys, lambda: checkouts_or_die(git)) == (1, "", UNREADABLE)


# --- the git folder -------------------------------------------------------------


def git_dir(git, path):
    """The git folder of the checkout at <path>, through a handle made from
    the git adapter <git>."""
    return BoundCheckout.at(git, path).git_dir()


def test_a_main_checkout_s_git_folder_is_its_dot_git(main, tmp_path):
    assert git_dir(Git(cwd=str(tmp_path)), str(main)) == str(main / ".git")


def test_a_linked_worktree_s_git_folder_is_the_one_its_pointer_names(main, tmp_path):
    wt = worktree_add(main, tmp_path.resolve() / "wt", "-b", "wt")

    assert git_dir(Git(cwd=str(tmp_path)), str(wt)) == str(main / ".git" / "worktrees" / "wt")


# FakeGit answers no git folder: a pointer read through it is read without git.
def test_a_relative_pointer_is_read_from_the_worktree_its_dots_resolved(main, tmp_path):
    wt = worktree_add(main, tmp_path.resolve() / "wt", "-b", "wt")
    (wt / ".git").write_text("gitdir: ../main/./.git/worktrees/wt\n")

    assert git_dir(FakeGit(), str(wt)) == str(main / ".git" / "worktrees" / "wt")


def test_an_unterminated_pointer_line_is_read(main, tmp_path):
    wt = worktree_add(main, tmp_path.resolve() / "wt", "-b", "wt")
    gitdir = str(main / ".git" / "worktrees" / "wt")
    (wt / ".git").write_text("gitdir: " + gitdir)

    assert git_dir(FakeGit(), str(wt)) == gitdir


def test_a_pointer_naming_no_git_folder_asks_git(main, tmp_path):
    wt = worktree_add(main, tmp_path.resolve() / "wt", "-b", "wt")
    sub = wt / "sub"
    sub.mkdir()

    assert git_dir(Git(cwd=str(tmp_path)), str(sub)) == str(main / ".git" / "worktrees" / "wt")


def test_a_path_in_no_checkout_has_no_git_folder(tmp_path):
    assert git_dir(Git(cwd=str(tmp_path)), str(tmp_path)) is None


@pytest.fixture
def decoyed(main, tmp_path, monkeypatch):
    """<main>'s worktree wt, with a sub directory, at <tmp_path>/near/wt, and
    the process's directory <tmp_path>/far, which holds another repository's
    checkout at wt and at wt/sub: (main's git folder for wt, near, far)."""
    near, far = tmp_path.resolve() / "near", tmp_path.resolve() / "far"
    (worktree_add(main, near / "wt", "-b", "wt") / "sub").mkdir()
    git_repo(far / "wt")
    git_repo(far / "wt" / "sub")
    monkeypatch.chdir(far)
    return str(main / ".git" / "worktrees" / "wt"), near, far


@pytest.mark.parametrize("path", ["wt", "wt/sub"], ids=["pointer", "fallback"])
def test_a_relative_path_s_git_folder_is_read_from_the_adapter_s_directory(decoyed, path):
    gitdir, near, _ = decoyed
    checkout = BoundCheckout.at(Git(cwd=str(near)), path)

    assert (checkout.git_dir(), checkout.root) == (gitdir, path)


@pytest.mark.parametrize("path", ["wt", "wt/sub"], ids=["pointer", "fallback"])
def test_a_relative_path_under_an_unbound_adapter_is_resolved_once_when_the_handle_is_made(
        decoyed, monkeypatch, path):
    gitdir, near, far = decoyed
    monkeypatch.chdir(near)
    checkout = BoundCheckout.at(Git(), path)
    monkeypatch.chdir(far)

    assert (checkout.git_dir(), checkout.root) == (gitdir, path)


def test_a_relative_path_under_an_unbound_fake_is_bound_once(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    checkout = BoundCheckout.at(FakeGit(), "wt")

    assert (checkout.git.directory(), checkout.root) == (str(tmp_path.resolve() / "wt"), "wt")


def test_a_relative_path_under_an_unbound_fake_reads_its_git_folder_at_an_absolute_base(
        tmp_path, monkeypatch):
    gitdir = tmp_path.resolve() / "wt" / ".git"
    gitdir.mkdir(parents=True)
    (gitdir / "HEAD").write_text("ref: refs/heads/wt\n")
    monkeypatch.chdir(tmp_path)

    assert BoundCheckout.at(FakeGit(), "wt").git_dir() == str(gitdir)


def test_a_handle_whose_adapter_names_no_directory_answers_its_root_as_its_directory():
    assert BoundCheckout("wt", FakeGit()).directory == "wt"


def near_wt(decoyed, monkeypatch):
    """The handle for <decoyed>'s near wt, made from the relative path wt
    under an adapter bound at near, the process then moved to far."""
    _, near, far = decoyed
    monkeypatch.chdir(near)
    checkout = BoundCheckout.at(Git(cwd=str(near)), "wt")
    monkeypatch.chdir(far)
    return checkout


def test_a_relative_path_s_directory_is_the_adapter_s_directory_joined_with_it(
        decoyed, monkeypatch):
    _, near, _ = decoyed

    assert near_wt(decoyed, monkeypatch).directory == str(near / "wt")


def test_a_relative_path_s_busy_check_reads_the_near_checkout_s_flow_state(
        decoyed, monkeypatch):
    _, near, far = decoyed
    hold_flow(near / "wt", slug="near", phase="spec")
    hold_flow(far / "wt", slug="far", phase="spec")

    assert checkout_busy(near_wt(decoyed, monkeypatch), CLAUDE_DETECTED, ("flow",))[0] == (
        "busy: a flow is mid-pipeline (slug: near, phase: spec)")


def test_a_relative_path_s_in_place_archive_home_is_the_near_checkout(decoyed, monkeypatch):
    _, near, _ = decoyed

    assert archive_root(near_wt(decoyed, monkeypatch)) == str(near / "wt")


def test_a_relative_path_s_ticket_facts_read_the_near_checkout_s_ticket_worktree(
        main, decoyed, monkeypatch):
    _, near, far = decoyed
    t3 = worktree_add(main, Path(wt_path(near / "wt", 3)), "-b", "wt--t3")
    git_repo(Path(wt_path(far / "wt", 3)))
    facts = ticket_facts(near_wt(decoyed, monkeypatch), "3")

    assert (facts.root, facts.path, facts.worktree) == ("wt", str(t3), WORKTREE)


# --- the ticket-worktree refusal ----------------------------------------------------


@pytest.fixture(scope="module")
def ticketed(feature_template, tmp_path_factory):
    """A <main> of its own, built once for this file and only read, with
    ticket worktrees t4 and t12 under it, a hand-made t0, and a side
    checkout's own t5: (main, side)."""
    base = tmp_path_factory.mktemp("ticketed").resolve()
    main = feature_repo(feature_template, base)
    worktrees = main / ".orchestrator" / "worktrees"
    worktree_add(main, worktrees / "t12", "-b", "orch/1-feature--t12")
    worktree_add(main, worktrees / "t4", "-b", "orch/1-feature--t4")
    worktree_add(main, worktrees / "t0", "--detach")
    side = worktree_add(main, base / "side", "-b", "side")
    worktree_add(main, Path(wt_path(side, 5)), "-b", "side--t5")
    return main, side


def test_the_ticket_worktrees_under_a_checkout_are_its_own(ticketed):
    main, side = ticketed
    worktrees = str(main / ".orchestrator" / "worktrees")

    assert sorted(ticket_worktrees_under(Git(cwd=str(main)), str(main))) == [
        ("12", worktrees + "/t12"), ("4", worktrees + "/t4")]


def test_the_ticket_worktree_refusal_names_each_left_and_its_remove_command(ticketed, capsys):
    main, _ = ticketed
    worktrees = str(main / ".orchestrator" / "worktrees")

    code, out, err = died_of(capsys, lambda: refuse_ticket_worktrees(
        Git(cwd=str(main)), str(main), "a redo would strand their unmerged ticket work"))

    assert (code, out) == (1, "")
    assert err == (
        "orch: ticket worktrees are left under %s - a redo would strand their unmerged"
        " ticket work:\n"
        "       %s/t12 (orch.sh ticket-worktree remove 12)\n"
        "       %s/t4 (orch.sh ticket-worktree remove 4)\n"
        "     Remove each with orch.sh ticket-worktree remove <n> first.\n"
        % (main, worktrees, worktrees))


def test_no_ticket_worktree_left_is_no_refusal(main):
    assert refuse_ticket_worktrees(Git(cwd=str(main)), str(main), "why") is None


def test_the_ticket_worktree_refusal_dies_when_the_checkouts_cannot_be_read(tmp_path, capsys):
    assert died_of(capsys, lambda: refuse_ticket_worktrees(
        Git(cwd=str(tmp_path)), str(tmp_path), "why")) == (1, "", UNREADABLE)


def bound(main, path):
    """The handle for the checkout at <path>, made from an adapter run in the
    checkout at <main>."""
    return BoundCheckout.at(Git(cwd=str(main)), str(path))


# --- the handle's kind ----------------------------------------------------------------


@pytest.mark.parametrize("name, kind", [
    ("main", "main"), ("side", "side"), ("t7", "ticket")])
def test_a_handle_answers_its_checkout_s_kind(walked, name, kind):
    main, made = walked
    path = main if name == "main" else made[name]

    assert bound(main, path).kind() == kind


def test_a_handle_at_a_hand_made_ticket_named_worktree_answers_hand_made(ticketed):
    main, _ = ticketed

    assert bound(main, main / ".orchestrator" / "worktrees" / "t0").kind() == "hand-made"


def test_a_handle_in_no_checkout_answers_no_kind(tmp_path):
    assert bound(tmp_path, tmp_path).kind() is None


# --- the busy-checkout refusal --------------------------------------------------------


def refused(capsys, main, *signals):
    return died_of(capsys, lambda: refuse_busy_checkout(
        bound(main, main), CLAUDE_DETECTED, *signals))


@pytest.mark.parametrize("phase", ["spec", "implement", "review"])
def test_a_flow_mid_pipeline_is_busy_exit_3(main, capsys, phase):
    hold_flow(main, slug="foo", phase=phase)

    assert refused(capsys, main, "flow", "branch") == (3, "", (
        "orch: busy: a flow is mid-pipeline (slug: foo, phase: %s)\n"
        "     One flow at a time - finish it, or run /orchestrator:abort.\n" % phase))


def test_a_flow_whose_state_cannot_be_read_is_busy_exit_3(main, capsys):
    hold_flow(main)
    (main / ".orchestrator" / "state.json").write_text("[]\n")

    assert refused(capsys, main, "flow") == (3, "", (
        "orch: busy: a flow's state.json cannot be read\n"
        "     Run orch.sh doctor --flow, or /orchestrator:abort.\n"))


def test_a_done_flow_is_no_refusal(main):
    hold_flow(main, slug="foo", phase="done")

    assert refuse_busy_checkout(
        bound(main, main), CLAUDE_DETECTED, "flow", "branch") is None


def test_a_plugin_made_branch_with_no_pr_is_busy_exit_3(main, capsys):
    run_git(main, "config", "branch.orch/1-feature.orchestrator-base", "main")

    assert refused(capsys, main, "flow", "branch") == (3, "", (
        "orch: busy: branch orch/1-feature has no PR yet\n"
        "     Open its PR, or switch off it.\n"))


@pytest.mark.parametrize("key, value", [
    ("orchestrator-pr", "41"),
    ("orchestrator-retired", "true"),
    ("orchestrator-ticket-parent", "orch/1-main"),
], ids=["with-a-pr", "retired-by-a-redo", "ticket-branch"])
def test_a_plugin_made_branch_with_a_pr_retired_or_a_ticket_s_is_no_refusal(main, key, value):
    run_git(main, "config", "branch.orch/1-feature.orchestrator-base", "main")
    run_git(main, "config", "branch.orch/1-feature." + key, value)

    assert refuse_busy_checkout(
        bound(main, main), CLAUDE_DETECTED, "flow", "branch") is None


def test_a_branch_whose_config_cannot_be_read_dies_rather_than_read_as_free(tmp_path, capsys):
    git = FakeGit(local_config={"branch.orch/1-feature.orchestrator-base": "main"},
                  config_read_fails=["local"])
    git.at(str(tmp_path)).seed("current_branch", answer="orch/1-feature")

    assert died_of(capsys, lambda: checkout_busy(
        BoundCheckout.at(git, str(tmp_path)), CLAUDE_DETECTED, ("branch",))) == (
            1, "", "orch: cannot read local git config\n")


def test_a_foreign_branch_or_detached_head_is_no_refusal(main):
    checkout = bound(main, main)
    foreign = refuse_busy_checkout(checkout, CLAUDE_DETECTED, "flow", "branch")
    run_git(main, "checkout", "-q", "--detach")

    assert (foreign, refuse_busy_checkout(checkout, CLAUDE_DETECTED, "flow", "branch")) == \
        (None, None)


def test_only_the_signals_named_are_checked(main):
    hold_flow(main, slug="foo", phase="implement")
    run_git(main, "config", "branch.orch/1-feature.orchestrator-base", "main")

    assert refuse_busy_checkout(bound(main, main),
                                CLAUDE_DETECTED) is None


def test_a_tree_dirty_outside_the_allowlist_is_busy_on_the_tree_signal_exit_3(main, capsys):
    (main / "a.txt").write_text("edited\n")
    (main / "docs").mkdir()
    (main / "docs" / "agents").mkdir()
    (main / "docs" / "agents" / "note.md").write_text("planned\n")

    assert refused(capsys, main, "flow", "branch", "tree") == (3, "", (
        "orch: busy: the working tree has changes outside the planning allowlist: a.txt\n"
        "     Commit, stash, or discard these changes.\n"))


@pytest.fixture
def beside(main, tmp_path):
    """<main> and a worktree beside it on quick/2-beside, with the git
    adapter run in that worktree: (main, worktree, adapter)."""
    wt = worktree_add(main, tmp_path.resolve() / "beside", "-b", "quick/2-beside")
    return main, wt, Git(cwd=str(wt))


def test_busy_and_discard_reads_inspect_root_not_the_adapter_s_worktree(beside):
    main, wt, git = beside
    checkout = BoundCheckout.at(git, str(main))
    record_base(main, "quick/2-beside", "main")
    (wt / "a.txt").write_text("edited\n")
    (wt / "stray.py").write_text("x\n")
    assert checkout_busy(checkout, CLAUDE_DETECTED, ("branch", "tree")) is None
    assert checkout.work_to_discard() == (False, False, False, [])

    record_base(main, "orch/1-feature", "main")
    (main / "a.txt").write_text("edited\n")
    assert checkout_busy(checkout, CLAUDE_DETECTED, ("branch",)) == (
        "busy: branch orch/1-feature has no PR yet", "Open its PR, or switch off it.")
    assert checkout_busy(checkout, CLAUDE_DETECTED, ("tree",)) == (
        "busy: the working tree has changes outside the planning allowlist: a.txt",
        "Commit, stash, or discard these changes.")
    assert checkout.work_to_discard() == (False, False, False, ["a.txt"])


def test_current_branch_and_detached_head_read_root_not_the_adapter_s_worktree(beside, capsys):
    main, _, git = beside
    checkout = BoundCheckout.at(git, str(main))
    record_base(main, "quick/2-beside", "main")
    assert checkout.branch_or_die() == "orch/1-feature"

    run_git(main, "checkout", "-q", "--detach")
    assert checkout_busy(checkout, CLAUDE_DETECTED, ("branch",)) is None
    assert died_of(capsys, checkout.branch_or_die) == (
        1, "", "orch: not on a branch (detached HEAD)\n")


def test_the_detached_head_refusal_takes_its_exit_code_and_suffix(tmp_path, capsys):
    checkout = BoundCheckout.at(FakeGit(), str(tmp_path))

    assert died_of(capsys, lambda: checkout.branch_or_die(2, " - nothing was synced")) == (
        2, "", "orch: not on a branch (detached HEAD) - nothing was synced\n")


def test_a_handle_made_from_the_context_reads_at_its_root(beside):
    main, _, git = beside
    checkout = BoundCheckout.of(run_context(git, CLAUDE_DETECTED, str(main)))

    assert (checkout.root, checkout.branch(), checkout.git_dir()) == (
        str(main), "orch/1-feature", str(main / ".git"))


# --- the branch reads -----------------------------------------------------------------


def test_a_checkout_s_branch_is_read_here_or_at_a_path(walked):
    main, made = walked
    git = Git(cwd=str(main))

    assert [BoundCheckout.at(git, path).branch() for path in (
        "", str(made["t7"]), str(made["detached"]))] == [
        "orch/1-feature", "orch/1-feature--t7", None]


def test_a_branch_s_checkout_is_the_first_holding_it_a_gone_one_included(walked):
    main, made = walked
    git = Git(cwd=str(main))

    assert [branch_checkout(git, name) for name in (
        "orch/1-feature", "orch/1-feature--t7", "gone", "nope")] == [
        str(main), str(made["t7"]), str(made["gone"]), None]


def test_a_branch_s_checkout_dies_when_the_checkouts_cannot_be_read(tmp_path, capsys):
    assert died_of(capsys, lambda: branch_checkout(Git(cwd=str(tmp_path)), "x")) == (
        1, "", UNREADABLE)


# --- the in-progress probes and the discard sequence ---------------------------------

TICKET = "orch/1-feature--t5"


@pytest.fixture(scope="module")
def stuck_template(feature_template, tmp_path_factory):
    """stuck's repository without its ticket worktree, built once for this
    file and never changed after: a copy of feature_template where a.txt is
    edited one way on TICKET and another way on orch/1-feature, as ticket_t5
    and conflict_edits make them, t5 then removed, so no path in a copy
    points back here: its root."""
    main = feature_repo(feature_template, tmp_path_factory.mktemp("stuck").resolve())
    wt = ticket_t5(main, TICKET)
    conflict_edits(wt, main, "a.txt")
    run_git(main, "worktree", "remove", str(wt))
    return main


@pytest.fixture
def stuck(stuck_template, tmp_path):
    """A private copy of stuck_template, on orch/1-feature, with ticket
    worktree t5 added on its existing branch TICKET, the two branches
    conflicting on a.txt: (main, t5)."""
    main = feature_repo(stuck_template, tmp_path.resolve())
    wt = Path(wt_path(main, 5))
    run_git(main, "worktree", "add", "-q", str(wt), TICKET)
    return main, wt


def start_rebase(wt):
    """Starts a rebase of the worktree <wt>'s branch onto orch/1-feature,
    stopping on its conflict."""
    run_git_failing(wt, "rebase", "-q", "refs/heads/orch/1-feature")


def start_merge(main):
    """Starts a merge of TICKET into <main>'s branch, stopping on its
    conflict."""
    run_git_failing(main, "merge", "-q", TICKET)


def test_a_rebase_in_progress_is_seen_in_its_own_checkout_only(stuck, tmp_path):
    main, wt = stuck
    start_rebase(wt)

    assert [bound(main, path).rebasing() for path in (wt, main, tmp_path)] == [
        True, False, False]


def test_a_rebase_in_progress_yields_the_branch_it_is_rebasing(stuck):
    main, wt = stuck
    start_rebase(wt)

    assert [(bound(main, path).branch(), bound(main, path).branch_or_rebasing())
            for path in (wt, main)] == [(None, TICKET), ("orch/1-feature",) * 2]


def test_a_merge_in_progress_is_seen_in_its_own_checkout_only(stuck):
    main, wt = stuck
    start_merge(main)

    assert (bound(main, main).merging(), bound(main, wt).merging()) == (True, False)


def in_progress(checkout):
    """Whether a rebase, and whether an am, is in progress in <checkout>."""
    return checkout.rebasing(), checkout.am_in_progress()


def am_in_a_rebase(root, onto):
    """A `git am` left stopped in the checkout at <root> inside a rebase of
    its branch onto <onto>, itself stopped on a conflict since cleared."""
    run_git_failing(root, "rebase", "-q", "refs/heads/" + onto)
    run_git(root, "reset", "-q", "--hard")
    stopped_am(root, "a.txt")


def test_a_stopped_am_is_an_am_in_progress_and_no_rebase_in_its_own_checkout_only(
        stuck, tmp_path):
    main, wt = stuck
    stopped_am(wt, "a.txt")

    assert [in_progress(bound(main, path)) for path in (wt, main, tmp_path)] == [
        (False, True), (False, False), (False, False)]


def test_an_am_that_left_the_tree_clean_is_work_to_discard(stuck):
    main, wt = stuck
    stopped_am(wt, "a.txt")

    assert bound(main, wt).work_to_discard() == (False, False, True, [])


def test_an_apply_backend_rebase_is_a_rebase_and_no_am_and_is_discarded_as_one(stuck):
    main, wt = stuck
    checkout = bound(main, wt)
    before = tip(main, TICKET)
    run_git_failing(wt, "rebase", "-q", "--apply", "refs/heads/orch/1-feature")
    assert in_progress(checkout) == (True, False)

    checkout.discard("ticket #5")

    assert (in_progress(checkout), checkout.tree_status()) == ((False, False), ("", ""))
    assert (checkout.branch(), tip(main, TICKET)) == (TICKET, before)


@pytest.mark.parametrize("how", [(), ("-3",)], ids=["clean-tree", "conflicted-paths"])
def test_the_discard_sequence_ends_an_am_with_the_branch_back_at_its_tip(stuck, how):
    main, wt = stuck
    checkout = bound(main, wt)
    before = stopped_am(wt, "a.txt", *how)
    assert (checkout.tree_status() == ("", "")) is (how == ())

    checkout.discard("ticket #5")

    assert (in_progress(checkout), checkout.tree_status()) == ((False, False), ("", ""))
    assert (checkout.branch(), tip(main, TICKET)) == (TICKET, before)


def test_the_discard_sequence_ends_an_am_whose_abort_uncommitted_edits_stand_in_the_way_of(
        stuck):
    main, wt = stuck
    checkout = bound(main, wt)
    committed(wt, {"gone.txt": "kept\n"}, "a file the am deletes")
    before = stopped_am(wt, "clash.txt", applied={"a.txt": "patched\n", "gone.txt": None})
    (wt / "a.txt").write_text("edited since\n")
    (wt / "gone.txt").write_text("made again\n")

    checkout.discard("ticket #5")

    assert (in_progress(checkout), checkout.tree_status()) == ((False, False), ("", ""))
    assert tip(main, TICKET) == before
    assert (wt / "gone.txt").read_text() == "kept\n"


def test_the_discard_sequence_ends_an_am_then_the_rebase_it_is_stopped_in(stuck):
    main, wt = stuck
    checkout = bound(main, wt)
    before = tip(main, TICKET)
    am_in_a_rebase(wt, "orch/1-feature")
    assert in_progress(checkout) == (True, True)

    checkout.discard("ticket #5")

    assert (in_progress(checkout), checkout.tree_status()) == ((False, False), ("", ""))
    assert (checkout.branch(), tip(main, TICKET)) == (TICKET, before)


def test_the_discard_sequence_keeps_a_commit_made_since_the_am_stopped(stuck):
    main, wt = stuck
    checkout = bound(main, wt)
    stopped_am(wt, "a.txt")
    since = committed(wt, {"since.txt": "since\n"}, "since the am")

    checkout.discard("ticket #5")

    assert (in_progress(checkout), checkout.tree_status()) == ((False, False), ("", ""))
    assert tip(main, TICKET) == since


def test_the_discard_sequence_aborts_a_rebase_then_resets_and_cleans(stuck):
    main, wt = stuck
    checkout = bound(main, wt)
    before = tip(main, TICKET)
    start_rebase(wt)
    (wt / "stray.txt").write_text("stray\n")

    checkout.discard("ticket #5")

    assert (checkout.rebasing(), checkout.tree_status()) == (False, ("", ""))
    assert run_git(wt, "rev-parse", "HEAD") == before


def test_the_discard_sequence_aborts_a_merge(stuck):
    main, _ = stuck
    checkout = bound(main, main)
    start_merge(main)

    checkout.discard("ticket #5")

    assert (checkout.merging(), checkout.tree_status()) == (False, ("", ""))


def test_nothing_to_discard_changes_nothing(stuck):
    main, wt = stuck

    bound(main, wt).discard("ticket #5")

    assert run_git(wt, "log", "-1", "--format=%s") == "ticket edit"


# What an untracked nested repository is named, by git's own status.
NESTED = ("fixture/", "stray/deep/fixture/")


def leave_nested(root):
    """Leaves untracked work in the checkout at <root>: NESTED, one nested
    repository at the top and one deep inside an untracked folder, and a
    plain file beside the deep one, stray/plain.txt."""
    for name in NESTED:
        git_repo(root / name)
    (root / "stray" / "plain.txt").write_text("plain\n")


def nested_left(root):
    """Which of NESTED are still on disk in the checkout at <root>."""
    return tuple(name for name in NESTED if (root / name / ".git").is_dir())


@pytest.fixture
def side_root(stuck):
    """A side checkout of <stuck>'s repository, on a branch of its own: its
    root."""
    main, _ = stuck
    return side_checkout(main, "alpha")


def test_the_discard_sequence_removes_nested_repositories_in_a_ticket_worktree(stuck):
    main, wt = stuck
    leave_nested(wt)

    bound(main, wt).discard("ticket #5")

    assert (nested_left(wt), bound(main, wt).tree_status()) == ((), ("", ""))


def test_the_discard_sequence_removes_nested_repositories_in_a_side_checkout_not_its_worktrees(
        stuck, side_root):
    main, _ = stuck
    ticket = worktree_add(main, Path(wt_path(side_root, 3)), "-b", "alpha--t3")
    (ticket / "a.txt").write_text("in progress\n")
    leave_nested(side_root)

    bound(main, side_root).discard("could not discard")

    assert (nested_left(side_root), bound(main, side_root).tree_status()) == ((), ("", ""))
    assert (ticket / "a.txt").read_text() == "in progress\n"


def nested_refusal(root):
    """The discard's refusal for ticket #5 over NESTED left in <root>."""
    return ("orch: ticket #5: git clean left fixture/, stray/deep/fixture/ in %s - remove them"
            " yourself, then run the command again\n" % root)


def test_the_discard_sequence_dies_naming_the_nested_repositories_left_in_a_hand_made_worktree(
        stuck, tmp_path, capsys):
    main, _ = stuck
    hand = worktree_add(main, tmp_path / "hand", "-b", "handmade")
    leave_nested(hand)

    assert died_of(capsys, lambda: bound(main, hand).discard("ticket #5")) == (
        1, "", nested_refusal(hand))
    assert nested_left(hand) == NESTED
    assert not (hand / "stray" / "plain.txt").exists()


def test_the_discard_sequence_leaves_nested_repositories_where_the_kind_cannot_be_read(
        stuck, capsys, monkeypatch):
    main, wt = stuck
    leave_nested(wt)
    monkeypatch.setattr(Git, "worktree_list", lambda self: None)

    assert died_of(capsys, lambda: bound(main, wt).discard("ticket #5")) == (
        1, "", nested_refusal(wt))
    assert nested_left(wt) == NESTED
    assert not (wt / "stray" / "plain.txt").exists()


# A discard step's failure as git gives it: a status and its stderr.
REFUSED = GitFailure(128, "fatal: the step's own reason\n")


# git's record of a stopped am and of a stopped rebase, in the git folder.
AM_RECORD = "rebase-apply/applying"
REBASE_RECORD = "rebase-merge/head-name"


@pytest.mark.parametrize("seeds, record, step", [
    ({"merge_in_progress": True, "merge_abort": REFUSED}, None, "git merge --abort"),
    ({"checkout_force": REFUSED}, AM_RECORD, "git checkout -f"),
    ({"checkout_force": None, "clean": REFUSED}, AM_RECORD, "git clean"),
    ({"checkout_force": None, "clean": None, "am_abort": REFUSED}, AM_RECORD, "git am --abort"),
    ({"rebase_abort": REFUSED}, REBASE_RECORD, "git rebase --abort"),
    ({"reset_hard": REFUSED}, None, "git reset --hard"),
    ({"reset_hard": None, "clean": REFUSED}, None, "git clean"),
], ids=["merge-abort", "checkout-force", "clean-before-am-abort", "am-abort", "rebase-abort",
        "reset", "clean"])
def test_a_failed_discard_step_prints_git_s_stderr_then_dies_naming_it_and_the_checkout(
        tmp_path, capsys, seeds, record, step):
    if record is not None:
        # A git folder holding the operation's record, read from the file system.
        write(tmp_path / ".git", record, raw="")
        write(tmp_path / ".git", "HEAD", raw="ref: refs/heads/x\n")
    git = FakeGit()
    for name, answer in seeds.items():
        git.at(str(tmp_path)).seed(name, answer=answer)

    checkout = BoundCheckout.at(git, str(tmp_path))

    assert died_of(capsys, lambda: checkout.discard("ticket #5")) == (
        1, "", "fatal: the step's own reason\norch: ticket #5: %s failed in %s\n"
        % (step, tmp_path))


@pytest.mark.parametrize("reads", [
    {"status": GitFailure(128, "fatal: index file corrupt\n")},
    {"status": "?? stray/\n", "dirty_paths": "fatal: index file corrupt"},
], ids=["status", "dirty-paths"])
def test_a_tree_that_cannot_be_read_after_the_clean_dies_never_read_as_clean(
        tmp_path, capsys, reads):
    git = FakeGit()
    for name, answer in {"reset_hard": None, "clean": None, **reads}.items():
        git.at(str(tmp_path)).seed(name, answer=answer)
    checkout = BoundCheckout.at(git, str(tmp_path))

    assert died_of(capsys, lambda: checkout.discard("ticket #5")) == (
        1, "", "orch: git status failed - cannot check the working tree: fatal: index file"
        " corrupt\n")


# --- the flow-branch proof -------------------------------------------------------------


@pytest.mark.parametrize("recorded, message", [
    ("", "ticket reclaim: on orch/1-feature, the active flow records no branch yet"
         " - nothing was discarded"),
    ("orch/2-other", "ticket reclaim: the current branch orch/1-feature is not the flow's"
                     " branch orch/2-other - nothing was discarded"),
], ids=["unrecorded", "another"])
def test_a_branch_not_the_flow_s_recorded_one_is_refused(capsys, recorded, message):
    assert died_of(capsys, lambda: require_flow_branch(
        "ticket reclaim", "orch/1-feature", recorded)) == (1, "", "orch: %s\n" % message)


def test_the_flow_s_recorded_branch_passes_the_proof(capsys):
    require_flow_branch("ticket reclaim", "orch/1-feature", "orch/1-feature")

    assert capsys.readouterr() == ("", "")


# --- the flow-branch discard -----------------------------------------------------------


def test_the_flow_branch_discard_in_an_autopilot_main_checkout_discards(stuck):
    main, _ = stuck
    start_merge(main)
    (main / "stray.py").write_text("x\n")
    git = Git(cwd=str(main))

    discard_flow_branch_work(BoundCheckout.at(git, str(main)), AUTOPILOT_ONLY)

    assert (bound(main, main).merging(), git.status()) == (False, "")


def test_the_flow_branch_discard_in_an_interactive_main_checkout_names_the_commands(
        stuck, capsys):
    main, _ = stuck
    start_merge(main)
    (main / "stray.py").write_text("x\n")

    assert died_of(capsys, lambda: discard_flow_branch_work(
        bound(main, main), {})) == (
        1, "", "orch: uncommitted or in-progress work on the flow's branch in the main checkout"
        " - discard it yourself (a.txt, stray.py merge in progress): git -C \"%s\" merge --abort;"
        " git -C \"%s\" reset --hard && git -C \"%s\" clean -fd\n" % (main, main, main))
    assert bound(main, main).merging() is True


def test_the_flow_branch_discard_s_refusal_names_a_relative_path_as_given(
        stuck, capsys, monkeypatch):
    main, _ = stuck
    (main / "stray.py").write_text("x\n")
    monkeypatch.chdir(main.parent)

    assert died_of(capsys, lambda: discard_flow_branch_work(
        BoundCheckout.at(Git(), "main"), {})) == (
        1, "", "orch: uncommitted or in-progress work on the flow's branch in the main checkout"
        " - discard it yourself (stray.py): git -C \"main\" reset --hard"
        " && git -C \"main\" clean -fd\n")


def test_the_flow_branch_discard_in_an_interactive_ticket_worktree_discards(stuck):
    main, wt = stuck
    start_rebase(wt)
    git = Git(cwd=str(wt))

    discard_flow_branch_work(BoundCheckout.at(git, str(wt)), {})

    assert (bound(main, wt).rebasing(), git.status()) == (False, "")


def test_the_flow_branch_discard_names_a_rebase_s_abort_in_an_interactive_main_checkout(
        stuck, capsys):
    main, _ = stuck
    run_git(main, "checkout", "-qb", "work", "HEAD~1")
    committed(main, {"a.txt": "work\n"}, "work edit")
    run_git_failing(main, "rebase", "-q", "refs/heads/orch/1-feature")

    assert died_of(capsys, lambda: discard_flow_branch_work(
        bound(main, main), {})) == (
        1, "", "orch: uncommitted or in-progress work on the flow's branch in the main checkout"
        " - discard it yourself (a.txt): git -C \"%s\" rebase --abort;"
        " git -C \"%s\" reset --hard && git -C \"%s\" clean -fd\n" % (main, main, main))


def test_the_flow_branch_discard_in_an_autopilot_main_checkout_discards_a_clean_tree_am(stuck):
    main, _ = stuck
    before = stopped_am(main, "a.txt")

    discard_flow_branch_work(bound(main, main), AUTOPILOT_ONLY)

    assert (am_stopped(main), tip(main, "orch/1-feature")) == (False, before)
    assert Git(cwd=str(main)).status() == ""


# The commands the interactive refusal names for a stopped am, for a checkout
# given three times.
AM_COMMANDS = 'git -C "%s" checkout -f; git -C "%s" clean -fd; git -C "%s" am --abort;'


def test_the_flow_branch_discard_names_an_am_s_abort_in_an_interactive_main_checkout(
        stuck, capsys):
    main, _ = stuck
    stopped_am(main, "a.txt")
    before = commit_of(main)

    assert died_of(capsys, lambda: discard_flow_branch_work(bound(main, main), {})) == (
        1, "", "orch: uncommitted or in-progress work on the flow's branch in the main checkout"
        " - discard it yourself (): " + AM_COMMANDS % ((main,) * 3)
        + " git -C \"%s\" reset --hard && git -C \"%s\" clean -fd\n" % (main, main))
    assert (am_stopped(main), commit_of(main)) == (True, before)


def test_the_flow_branch_discard_names_an_am_s_abort_before_the_rebase_s_it_is_stopped_in(
        stuck, capsys):
    main, _ = stuck
    am_in_a_rebase(main, TICKET)
    before = commit_of(main)

    assert died_of(capsys, lambda: discard_flow_branch_work(bound(main, main), {})) == (
        1, "", "orch: uncommitted or in-progress work on the flow's branch in the main checkout"
        " - discard it yourself (): " + AM_COMMANDS % ((main,) * 3)
        + " git -C \"%s\" rebase --abort; git -C \"%s\" reset --hard && git -C \"%s\""
        " clean -fd\n" % (main, main, main))
    assert (in_progress(bound(main, main)), commit_of(main)) == ((True, True), before)


@pytest.mark.parametrize("env", [{}, AUTOPILOT_ONLY], ids=["interactive", "autopilot"])
def test_the_flow_branch_discard_removes_nested_repositories_in_a_side_checkout(
        stuck, side_root, env):
    main, _ = stuck
    leave_nested(side_root)

    discard_flow_branch_work(bound(main, side_root), env)

    assert (nested_left(side_root), bound(main, side_root).tree_status()) == ((), ("", ""))


def test_the_flow_branch_discard_in_an_autopilot_main_checkout_dies_naming_what_is_left(
        stuck, capsys):
    main, _ = stuck
    git_repo(main / "fixture")

    assert died_of(capsys, lambda: discard_flow_branch_work(
        bound(main, main), AUTOPILOT_ONLY)) == (
        1, "", "orch: could not discard: git clean left fixture/ in %s - remove them yourself,"
        " then run the command again\n" % main)
    assert (main / "fixture" / ".git").is_dir()


def test_the_flow_branch_discard_s_refusal_names_the_nested_repositories_its_commands_leave(
        stuck, capsys):
    main, _ = stuck
    leave_nested(main)
    before = Git(cwd=str(main)).dirty_paths()

    assert died_of(capsys, lambda: discard_flow_branch_work(bound(main, main), {})) == (
        1, "", "orch: uncommitted or in-progress work on the flow's branch in the main checkout"
        " - discard it yourself (fixture/, stray/deep/fixture/, stray/plain.txt):"
        " git -C \"%s\" reset --hard && git -C \"%s\" clean -fd - git clean leaves fixture/,"
        " stray/deep/fixture/, each holding its own git repository: remove them by hand\n"
        % (main, main))
    assert (nested_left(main), Git(cwd=str(main)).dirty_paths()) == (NESTED, before)


def test_the_flow_branch_discard_dies_when_it_cannot_list_the_nested_repositories(
        stuck, capsys, monkeypatch):
    main, _ = stuck
    leave_nested(main)
    before = Git(cwd=str(main)).dirty_paths()
    monkeypatch.setattr(Git, "untracked_repositories", lambda self: None)

    assert died_of(capsys, lambda: discard_flow_branch_work(bound(main, main), {})) == (
        1, "", "orch: could not list the untracked files in %s - nothing was discarded\n" % main)
    assert (nested_left(main), Git(cwd=str(main)).dirty_paths()) == (NESTED, before)


def test_the_flow_branch_discard_with_nothing_to_discard_reads_no_checkout(main):
    # FakeGit answers no checkout kind: reading one would die.
    git = FakeGit(toplevel=str(main))
    git.at(str(main)).seed("dirty_paths", answer=[])

    assert discard_flow_branch_work(BoundCheckout.at(git, str(main)), {}) is None


def test_the_flow_branch_discard_dies_when_it_cannot_tell_the_main_checkout(main, capsys):
    git = FakeGit(toplevel=str(main))
    git.at(str(main)).seed("dirty_paths", answer=["stray.py"])

    assert died_of(capsys, lambda: discard_flow_branch_work(
        BoundCheckout.at(git, str(main)), {})) == (
        1, "", "orch: could not tell whether %s is the main checkout - nothing was discarded\n"
        % main)


# --- the working tree's status and the clean-tree refusal ----------------------------

WT = "/repo/.orchestrator/worktrees/t5"
DIRTY = "ticket worktree %s is dirty - commit or discard its changes first" % WT
# What git status answers when it cannot run.
STATUS_FAILED = GitFailure(128, "fatal: not a git repository\nsecond\n")
CANNOT_RUN = "git status failed - cannot check the working tree: fatal: not a git repository"


def status_at_wt(answer):
    """The handle for WT, on a FakeGit whose status there is <answer>."""
    git = FakeGit()
    git.at(WT).seed("status", answer=answer)
    return BoundCheckout.at(git, WT)


def test_the_tree_status_is_git_s_text_or_the_line_saying_it_cannot_run():
    assert [status_at_wt(answer).tree_status() for answer in ("?? new.txt\n", STATUS_FAILED)] == [
        ("?? new.txt\n", ""), (None, CANNOT_RUN)]


def test_a_status_failure_with_a_blank_first_line_names_git_s_next_line():
    failed = GitFailure(128, "\n  fatal: not a git repository  \nsecond\n")

    assert status_at_wt(failed).tree_status() == (None, CANNOT_RUN)


def test_a_clean_tree_passes_the_clean_tree_check(capsys):
    status_at_wt("").require_clean(DIRTY)

    assert capsys.readouterr() == ("", "")


def test_a_dirty_tree_dies_with_the_caller_s_message(capsys):
    assert died_of(capsys, lambda: status_at_wt("?? new.txt\n").require_clean(DIRTY)) == (
        1, "", "orch: %s\n" % DIRTY)


def test_a_status_that_cannot_run_dies_naming_git_s_first_line_never_read_as_clean(capsys):
    assert died_of(capsys, lambda: status_at_wt(STATUS_FAILED).require_clean(DIRTY)) == (
        1, "", "orch: %s\n" % CANNOT_RUN)
