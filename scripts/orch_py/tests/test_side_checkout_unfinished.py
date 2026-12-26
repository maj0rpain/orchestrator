"""`orch.sh side-checkout add` after an add of the same name that was killed or
failed part way, and beside one still running, and the name choice for a
picked-up issue beside the same leftovers, in-process through the
side-checkout module's run and side_checkout_free_slug on a real clone under
tmp_path: git's worktrees, their locks and its hooks are the behaviour under
test, which a fake would only restate. A test plants the state a killed run
leaves on disk - the worktree without its marker, and the record add writes
before it makes one - and kills no run."""
from __future__ import annotations

import fcntl
import os
import shutil
import subprocess
import sys

import pytest

from conftest import (PACKAGE_ROOT, advance_remote, archive_clock, before_first_call,
                      exclude_orchestrator, fail_every_lock, fake, git_dir_of, git_repo,
                      kill_recorded, mark_side, origin_main_clone, outcome, read_only, run_git,
                      worktree_add)
from orch import side_checkout as module
from orch.cli import run_context
from orch.git import Git

# What add's own finished sweep reports, on stderr, with nothing to sweep.
SWEPT = "no finished side checkouts\n"


@pytest.fixture
def clone(tmp_path, seed):
    """A clone of a bare origin on main, its .orchestrator/ kept out of git
    status and GitHub's default branch seeded as main: its root."""
    root, _ = origin_main_clone(tmp_path, {"a.txt": "a\n"})
    exclude_orchestrator(root)
    seed.default_branch("main\n")
    return root


@pytest.fixture
def orch(capsys, seed, clone):
    """`orch.sh side-checkout <argv>` run in the clone, as a call taking
    <argv>: (exit code, stdout, stderr)."""
    return lambda *argv: outcome(capsys, lambda: module.run(
        list(argv), run_context(Git(cwd=str(clone)), {}), gh=fake(seed), clock=archive_clock))


def path_of(clone, name="alpha"):
    """Where side checkout <name> of the clone at <clone> lives."""
    return clone / ".orchestrator" / "checkouts" / name


def record_of(clone, name="alpha"):
    """The record an add of side checkout <name> writes."""
    return clone / ".git" / "orchestrator" / "side-checkout-adds" / name


def recorded(clone, name="alpha"):
    """The record a dead add of side checkout <name> left, planted: its
    path."""
    record = record_of(clone, name)
    record.parent.mkdir(parents=True, exist_ok=True)
    record.write_bytes(b"")
    return record


def unfinished(clone, name="alpha"):
    """What an add of side checkout <name> killed after git made the worktree
    leaves: the worktree, on no branch and unmarked, and the record. The
    worktree's path."""
    recorded(clone, name)
    return worktree_add(clone, path_of(clone, name), "--detach")


def marker_of(path):
    """The text of the ownership marker of the worktree at <path>; None when
    it carries none."""
    marker = git_dir_of(path) / "orchestrator-side-checkout"
    return marker.read_text() if marker.is_file() else None


def worktree_count(clone):
    """How many worktrees git records in the clone, the main checkout's own
    included."""
    return run_git(clone, "worktree", "list", "--porcelain").count("worktree ")


# --- completing what a killed add left ------------------------------------------


@pytest.mark.parametrize("flags,marker", [(("--issue", "012"), "12\n"), ((), "")],
                         ids=["issue", "no-issue"])
def test_a_rerun_finishes_the_worktree_a_killed_add_left(orch, clone, flags, marker):
    path = unfinished(clone)

    assert orch("add", "alpha", *flags) == (0, "%s\n" % path, SWEPT)
    assert marker_of(path) == marker
    assert not record_of(clone).exists()
    assert worktree_count(clone) == 2


def test_finishing_a_worktree_fetches_nothing_and_leaves_it_at_its_commit(orch, clone, tmp_path):
    path = unfinished(clone)
    stood_at = run_git(path, "rev-parse", "HEAD")
    # Pushed from another repository: from the clone, even to origin's path,
    # git 2.56 would move the clone's own origin/main.
    pusher = tmp_path / "pusher"
    git_repo(pusher, str(tmp_path / "origin.git"))
    advance_remote(pusher, "b.txt", "b\n")

    assert orch("add", "alpha")[0] == 0
    assert run_git(path, "rev-parse", "HEAD") == stood_at
    assert run_git(clone, "rev-parse", "refs/remotes/origin/main") == stood_at


def test_a_finished_worktree_is_a_side_checkout_like_any_other_until_it_is_swept(
        orch, clone, seed):
    path = unfinished(clone)
    orch("add", "alpha", "--issue", "5")

    assert orch("list") == (0, "alpha %s (no branch) quick #5\n" % path, "")
    assert module.side_checkout_for_issue(Git(cwd=str(clone)), "5") == str(path)

    run_git(path, "checkout", "-qb", "quick/5-alpha")
    run_git(path, "commit", "-q", "--allow-empty", "-m", "work")
    seed.pr(9, "merged", "quick/5-alpha", "main")
    seed.pr_head(9, run_git(path, "rev-parse", "HEAD"))
    seed.issue(5, "closed")

    assert orch("prune") == (
        0, "removed side checkout %s\ndeleted branch quick/5-alpha\n" % path, "")


def git_locked(path):
    """git's own lock on the worktree at <path>, as `git worktree add` holds
    it until its checkout ends: the lock file's path."""
    lock = git_dir_of(path) / "locked"
    lock.write_text("initializing\n")
    return lock


def test_a_worktree_git_still_holds_locked_is_unlocked_finished_and_then_removable(orch, clone):
    path = unfinished(clone)
    git_locked(path)

    assert orch("add", "alpha") == (0, "%s\n" % path, SWEPT)
    assert orch("remove", "alpha") == (0, "removed side checkout %s\n" % path, "")
    assert not path.exists()


def test_a_worktree_git_will_not_unlock_is_left_as_it_stands(orch, clone):
    path = unfinished(clone)
    lock = git_locked(path)

    with read_only(git_dir_of(path)):
        code, out, err = orch("add", "alpha")

    assert (code, out) == (1, "")
    assert err.startswith(SWEPT + "orch: could not unlock the worktree an earlier add left at %s: "
                          % path)
    assert err.endswith(" - run git worktree unlock %s, then add it again\n" % path)
    assert (marker_of(path), lock.exists(), record_of(clone).exists()) == (None, True, True)


def test_a_marker_that_cannot_be_written_leaves_the_unfinished_worktree_for_the_next_run(
        orch, clone):
    path = unfinished(clone)
    in_the_way = git_dir_of(path) / "orchestrator-side-checkout"
    in_the_way.mkdir()

    assert orch("add", "alpha") == (1, "", SWEPT + (
        "orch: could not write the side-checkout marker in the worktree an earlier add left at %s"
        " - it was left as it stands, run the command again to finish it\n" % path))
    assert path.is_dir() and record_of(clone).exists()

    in_the_way.rmdir()
    assert orch("add", "alpha")[:2] == (0, "%s\n" % path)


def test_a_record_that_cannot_be_deleted_is_warned_of_and_add_still_succeeds(orch, clone):
    path = unfinished(clone)
    record = record_of(clone)

    with read_only(record.parent):
        assert orch("add", "alpha", "--issue", "5") == (0, "%s\n" % path, SWEPT + (
            "orch: could not delete %s - the next add of this side checkout clears it\n" % record))

    assert (marker_of(path), record.exists()) == ("5\n", True)


# --- a worktree add must not finish ----------------------------------------------


def clearing(path):
    """How a refusal ends that names the commands clearing the worktree at
    <path>."""
    return (" - run git worktree remove --force --force %s to discard it, then add it again\n"
            % path)


def untracked_file(path):
    (path / "wip.txt").write_text("wip\n")


def index_git_cannot_read(path):
    (git_dir_of(path) / "index").write_text("no index\n")


def test_an_unfinished_worktree_holding_changes_is_refused_naming_what_clears_it(orch, clone):
    path = unfinished(clone)
    untracked_file(path)

    assert orch("add", "alpha") == (1, "", SWEPT + (
        "orch: the worktree an earlier add left at %s cannot be finished: it holds uncommitted"
        " changes or untracked files" % path) + clearing(path))
    assert (marker_of(path), record_of(clone).exists()) == (None, True)
    assert (path / "wip.txt").read_text() == "wip\n"


def test_an_unfinished_worktree_whose_status_cannot_be_read_is_refused_with_git_s_reason(
        orch, clone):
    path = unfinished(clone)
    index_git_cannot_read(path)

    code, out, err = orch("add", "alpha")

    assert (code, out) == (1, "")
    assert err.startswith(SWEPT + (
        "orch: the worktree an earlier add left at %s cannot be finished: git status failed -"
        " cannot check the working tree: " % path))
    assert "index file" in err
    assert err.endswith(clearing(path))
    assert (marker_of(path), record_of(clone).exists()) == (None, True)


def test_the_clearing_commands_work_on_a_worktree_git_still_holds_locked(orch, clone):
    path = unfinished(clone)
    git_locked(path)
    (path / "a.txt").unlink()
    _, _, err = orch("add", "alpha")
    command = err.partition("run git ")[2].partition(" to discard it")[0]

    run_git(clone, *command.split())

    assert orch("add", "alpha") == (0, "%s\n" % path, SWEPT)
    assert (marker_of(path), record_of(clone).exists()) == ("", False)


def test_an_unmarked_worktree_with_no_record_is_refused_as_a_human_s(orch, clone):
    path = worktree_add(clone, path_of(clone), "--detach")

    assert orch("add", "alpha") == (
        1, "", SWEPT + "orch: side checkout %s already exists\n" % path)
    assert marker_of(path) is None


# --- a stale record --------------------------------------------------------------


def test_a_record_with_nothing_at_its_path_is_cleared_and_the_side_checkout_made(orch, clone):
    recorded(clone)

    assert orch("add", "alpha", "--issue", "5") == (0, "%s\n" % path_of(clone), SWEPT)
    assert (marker_of(path_of(clone)), record_of(clone).exists()) == ("5\n", False)


def marked_side_checkout(clone, path):
    mark_side(worktree_add(clone, path, "--detach"), "7\n")


def branch_worktree(clone, path):
    worktree_add(clone, path, "-b", "mine")


def plain_folder(clone, path):
    path.mkdir(parents=True)


def plain_file(clone, path):
    path.parent.mkdir(parents=True)
    path.write_text("")


def folder_git_records_a_worktree_at(clone, path):
    worktree_add(clone, path, "--detach")
    (path / ".git").unlink()


@pytest.mark.parametrize("make,marker", [
    (marked_side_checkout, "7\n"), (branch_worktree, None), (plain_folder, None),
    (plain_file, None), (folder_git_records_a_worktree_at, None)])
def test_a_record_beside_what_no_dead_add_left_is_cleared_and_the_path_refused(
        orch, clone, make, marker):
    recorded(clone)
    path = path_of(clone)
    make(clone, path)

    code, out, err = orch("add", "alpha", "--issue", "5")

    assert (code, out) == (1, "")
    assert err.endswith("orch: side checkout %s already exists\n" % path)
    assert not record_of(clone).exists()
    if (path / ".git").exists():
        assert marker_of(path) == marker


def test_a_record_beside_a_path_gone_from_disk_that_git_still_records_is_cleared(orch, clone):
    path = unfinished(clone)
    shutil.rmtree(path)

    assert orch("add", "alpha") == (1, "", SWEPT + (
        "orch: side checkout %s is gone from disk, but git still records a worktree there -"
        " run git worktree remove %s, or git worktree prune, then add it again\n" % (path, path)))
    assert not record_of(clone).exists()


# --- a running add and its lock --------------------------------------------------

RUNNING = "orch: another run is still adding side checkout %s - wait for it to end\n"


def test_a_name_another_run_is_adding_is_refused_and_nothing_is_written(orch, clone):
    path = unfinished(clone)

    with open(str(record_of(clone))) as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        assert orch("add", "alpha", "--issue", "5") == (1, "", SWEPT + RUNNING % path)

    assert (marker_of(path), record_of(clone).exists()) == (None, True)


def test_a_second_add_during_the_first_one_s_checkout_is_refused_and_the_first_finishes(
        orch, clone, monkeypatch):
    second = []
    before_first_call(monkeypatch, Git, "worktree_add_detached",
                      lambda: second.append(orch("add", "alpha", "--issue", "6")))

    assert orch("add", "alpha", "--issue", "5")[:2] == (0, "%s\n" % path_of(clone))
    # The first add's own sweep reported before the second one ran.
    assert second == [(1, "", SWEPT + SWEPT + RUNNING % path_of(clone))]
    assert (marker_of(path_of(clone)), record_of(clone).exists()) == ("5\n", False)


def test_an_add_whose_name_another_finished_adding_during_its_fetch_is_refused(
        orch, clone, monkeypatch):
    first = []
    before_first_call(monkeypatch, Git, "fetch_branch",
                      lambda: first.append(orch("add", "alpha", "--issue", "6")))

    assert orch("add", "alpha", "--issue", "5") == (
        1, "", "orch: side checkout %s already exists\n" % path_of(clone))
    assert first[0][:2] == (0, "%s\n" % path_of(clone))
    assert (marker_of(path_of(clone)), record_of(clone).exists()) == ("6\n", False)


def test_an_add_left_unfinished_during_another_s_fetch_is_finished_by_it(
        orch, clone, monkeypatch):
    before_first_call(monkeypatch, Git, "fetch_branch", lambda: unfinished(clone))

    assert orch("add", "alpha", "--issue", "5") == (0, "%s\n" % path_of(clone), SWEPT)
    assert (marker_of(path_of(clone)), record_of(clone).exists()) == ("5\n", False)


def test_an_unfinished_worktree_another_run_finishes_before_the_lock_is_refused(
        orch, clone, monkeypatch):
    path = unfinished(clone)
    first = []
    before_first_call(monkeypatch, fcntl, "flock",
                      lambda: first.append(orch("add", "alpha", "--issue", "6")))

    code, out, err = orch("add", "alpha", "--issue", "5")

    assert first[0][:2] == (0, "%s\n" % path)
    assert (code, out, err) == (1, "", "orch: side checkout %s already exists\n" % path)
    assert (marker_of(path), record_of(clone).exists()) == ("6\n", False)


def test_a_record_deleted_between_the_open_and_the_lock_is_made_and_held_again(
        orch, clone, monkeypatch):
    second = []
    before_first_call(monkeypatch, fcntl, "flock", record_of(clone).unlink)
    before_first_call(monkeypatch, Git, "worktree_add_detached",
                      lambda: second.append(orch("add", "alpha")))

    assert orch("add", "alpha")[:2] == (0, "%s\n" % path_of(clone))
    assert second == [(1, "", SWEPT + SWEPT + RUNNING % path_of(clone))]
    assert not record_of(clone).exists()


# `side-checkout add alpha` in the working directory's clone, with the orch
# package under argv[1], that starts a child inheriting every inheritable file
# once git made the worktree, prints the child's pid and exits as a kill ends
# it.
KILLED_ADD = """
import os, subprocess, sys
sys.path.insert(0, sys.argv[1])
from orch import side_checkout
from orch.cli import run_context
from orch.git import Git
real = Git.worktree_add_detached
def killed_after(self, *args):
    real(self, *args)
    child = subprocess.Popen(["sleep", "60"], close_fds=False, stdout=subprocess.DEVNULL)
    print(child.pid, flush=True)
    os._exit(0)
Git.worktree_add_detached = killed_after
side_checkout.run(["add", "alpha"], run_context(Git(), {}))
"""


def test_a_child_that_outlives_a_killed_add_never_holds_its_record(orch, clone):
    run_git(clone, "config", "orchestrator.base", "main")
    killed = subprocess.run([sys.executable, "-c", KILLED_ADD, str(PACKAGE_ROOT)], cwd=str(clone),
                            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, check=True)
    try:
        assert orch("add", "alpha", "--issue", "5") == (0, "%s\n" % path_of(clone), SWEPT)
    finally:
        kill_recorded(int(killed.stdout))

    assert (marker_of(path_of(clone)), record_of(clone).exists()) == ("5\n", False)


def test_a_lock_failing_other_than_by_being_held_dies_naming_the_record_and_leaves_it(
        orch, clone, monkeypatch):
    fail_every_lock(monkeypatch)

    assert orch("add", "alpha") == (1, "", SWEPT + (
        "orch: could not lock %s - no side checkout was made\n" % record_of(clone)))
    assert (path_of(clone).exists(), record_of(clone).exists()) == (False, True)


def record_linked_to_nothing(record):
    """A symlink whose target does not exist stands where <record> goes."""
    record.unlink()
    record.symlink_to(record.parent / "no-such-file")


def test_a_record_that_is_a_symlink_to_nothing_dies_naming_it_and_makes_no_worktree(
        orch, clone):
    record = recorded(clone)
    record_linked_to_nothing(record)

    assert orch("add", "alpha") == (1, "", SWEPT + (
        "orch: could not write %s - no side checkout was made\n" % record))
    assert (path_of(clone).exists(), worktree_count(clone)) == (False, 1)


def plain_file_for_records_folder(clone):
    """A plain file stands where the folder of the clone's add records goes."""
    folder = record_of(clone).parent
    folder.parent.mkdir()
    folder.write_text("")


def test_a_record_that_cannot_be_written_dies_naming_it_and_makes_no_worktree(orch, clone):
    record = record_of(clone)
    plain_file_for_records_folder(clone)

    assert orch("add", "alpha") == (1, "", SWEPT + (
        "orch: could not write %s - no side checkout was made\n" % record))
    assert (path_of(clone).exists(), worktree_count(clone)) == (False, 1)


# --- an add that fails -----------------------------------------------------------


def post_checkout(clone, script):
    """A failing post-checkout hook of the clone, running <script> in the new
    worktree first."""
    hook = clone / ".git" / "hooks" / "post-checkout"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text("#!/bin/sh\necho 'hook says no' >&2\n%s\nexit 1\n" % script)
    hook.chmod(0o755)


def test_a_failing_checkout_hook_is_shown_once_and_a_rerun_finishes_the_side_checkout(
        orch, clone):
    post_checkout(clone, "")
    path = path_of(clone)

    code, out, err = orch("add", "alpha", "--issue", "5")
    assert (code, out) == (1, "")
    assert "hook says no\n" in err
    assert err.endswith("orch: could not add side checkout %s: git failed after making the"
                        " worktree - run the command again to finish it\n" % path)

    assert orch("add", "alpha", "--issue", "5") == (0, "%s\n" % path, SWEPT)
    assert (marker_of(path), record_of(clone).exists()) == ("5\n", False)


@pytest.mark.parametrize("script,untidy", [
    ("touch left.txt", "it holds uncommitted changes or untracked files"),
    ('echo bad > "$(git rev-parse --git-dir)/index"',
     "git status failed - cannot check the working tree: "),
    ("git checkout -q -b hooked", "it is on branch hooked"),
], ids=["untracked", "unreadable", "on-a-branch"])
def test_a_failing_checkout_hook_whose_worktree_no_rerun_can_finish_names_what_clears_it(
        orch, clone, script, untidy):
    # The hook's own checkout, on the branch it makes, runs no hook.
    post_checkout(clone, script.replace("git checkout", "git -c core.hooksPath=/dev/null checkout"))
    path = path_of(clone)

    code, out, err = orch("add", "alpha")

    assert (code, out) == (1, "")
    assert ("orch: could not add side checkout %s: git failed after making the worktree, and %s"
            % (path, untidy)) in err
    assert err.endswith(clearing(path))
    assert (marker_of(path), record_of(clone).exists()) == (None, True)


def test_a_failed_add_whose_worktree_list_cannot_be_read_keeps_the_record(
        orch, clone, monkeypatch):
    post_checkout(clone, "")
    before_first_call(monkeypatch, Git, "worktree_add_detached",
                      lambda: monkeypatch.setattr(Git, "worktree_list", lambda self: None))

    code, out, err = orch("add", "alpha")

    assert (code, out) == (1, "")
    assert err.endswith("orch: could not add side checkout %s\n" % path_of(clone))
    assert record_of(clone).exists()


def test_a_fresh_add_leaves_no_record(orch, clone):
    assert orch("add", "alpha", "--issue", "5") == (0, "%s\n" % path_of(clone), SWEPT)
    assert (marker_of(path_of(clone)), record_of(clone).exists()) == ("5\n", False)


def test_a_failed_fetch_leaves_no_record_and_no_worktree(orch, clone, tmp_path):
    (tmp_path / "origin.git").rename(tmp_path / "moved.git")

    code, out, err = orch("add", "alpha")

    assert (code, out) == (1, "")
    assert err.endswith("orch: could not fetch base branch main from origin - no side checkout"
                        " was made\n")
    assert (record_of(clone).exists(), worktree_count(clone)) == (False, 1)


def test_a_worktree_add_that_makes_nothing_leaves_no_record(orch, clone):
    (clone / ".git" / "worktrees").write_text("")

    code, out, err = orch("add", "alpha")

    assert (code, out) == (1, "")
    assert err.endswith("orch: could not add side checkout %s\n" % path_of(clone))
    assert (record_of(clone).exists(), path_of(clone).exists()) == (False, False)


# A post-checkout script putting a folder where the ownership marker goes.
MARKER_BLOCKED = 'mkdir "$(git rev-parse --git-dir)/orchestrator-side-checkout"\n'


def test_a_marker_that_cannot_be_written_on_a_fresh_worktree_leaves_no_record_and_no_worktree(
        orch, clone):
    post_checkout(clone, MARKER_BLOCKED + "exit 0")

    assert orch("add", "alpha") == (1, "", SWEPT + (
        "orch: could not write the side-checkout marker - removed %s again\n" % path_of(clone)))
    assert (record_of(clone).exists(), worktree_count(clone)) == (False, 1)


def test_a_fresh_worktree_without_its_marker_that_git_will_not_remove_keeps_its_record(
        orch, clone):
    post_checkout(clone, MARKER_BLOCKED + "touch left.txt\nexit 0")
    path = path_of(clone)

    code, out, err = orch("add", "alpha")

    assert (code, out) == (1, "")
    assert ("orch: could not write the side-checkout marker, and git would not remove the new"
            " worktree: " in err)
    assert err.endswith(" - it is still at %s, run the command again for what comes next\n" % path)
    assert (path.is_dir(), marker_of(path), record_of(clone).exists()) == (True, None, True)


# --- the name chosen for a picked-up issue ---------------------------------------


def chosen(clone):
    """The name a picked-up issue #31 titled Alpha gets its side checkout
    under: alpha where that is free, else alpha-31."""
    return module.side_checkout_free_slug(Git(cwd=str(clone)), str(clone), "Alpha", "31")


@pytest.mark.parametrize("locked", [False, True], ids=["unlocked", "git-locked"])
def test_the_name_choice_gives_an_unfinished_worktree_s_name_and_add_finishes_it(
        orch, clone, locked):
    path = unfinished(clone)
    if locked:
        git_locked(path)

    assert chosen(clone) == "alpha"
    assert (marker_of(path), record_of(clone).exists()) == (None, True)
    assert orch("add", "alpha", "--issue", "31") == (0, "%s\n" % path, SWEPT)
    assert (marker_of(path), worktree_count(clone)) == ("31\n", 2)


def test_a_name_another_run_is_adding_counts_as_taken_before_and_after_its_worktree_is_made(
        clone):
    with open(str(recorded(clone))) as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        assert chosen(clone) == "alpha-31"
        worktree_add(clone, path_of(clone), "--detach")
        assert chosen(clone) == "alpha-31"


@pytest.mark.parametrize("spoil", [untracked_file, index_git_cannot_read])
def test_an_unfinished_worktree_add_would_refuse_counts_as_taken(clone, spoil):
    path = unfinished(clone)
    spoil(path)

    assert chosen(clone) == "alpha-31"
    assert (marker_of(path), record_of(clone).exists()) == (None, True)


def record_no_file_can_be_opened_at(record):
    """A folder stands where <record> was, which no open to append takes."""
    record.unlink()
    record.mkdir()


@pytest.mark.parametrize("spoil", [
    pytest.param(lambda monkeypatch, record: fail_every_lock(monkeypatch), id="fail_every_lock"),
    pytest.param(lambda monkeypatch, record: record_no_file_can_be_opened_at(record),
                 id="record_no_file_can_be_opened_at"),
    pytest.param(lambda monkeypatch, record: record_linked_to_nothing(record),
                 id="record_linked_to_nothing")])
def test_a_record_whose_lock_cannot_be_tried_makes_its_name_count_as_taken(
        clone, monkeypatch, spoil):
    record = recorded(clone)
    spoil(monkeypatch, record)

    assert chosen(clone) == "alpha-31"
    assert os.path.lexists(record)


def test_a_records_folder_that_cannot_be_read_takes_no_name_and_is_left_to_add(orch, clone):
    record = record_of(clone)
    plain_file_for_records_folder(clone)

    assert chosen(clone) == "alpha"
    assert orch("add", "alpha")[2].endswith(
        "orch: could not write %s - no side checkout was made\n" % record)


def test_a_stale_record_with_nothing_at_its_path_leaves_the_name_free_and_stays_as_it_was(
        orch, clone):
    record = recorded(clone)
    record.write_text("as it was")
    before_choice = record.stat()

    assert chosen(clone) == "alpha"
    after = record.stat()
    assert (after.st_ino, after.st_mtime_ns) == (before_choice.st_ino, before_choice.st_mtime_ns)
    assert record.read_text() == "as it was"
    assert orch("add", "alpha", "--issue", "31") == (0, "%s\n" % path_of(clone), SWEPT)
    assert not record.exists()


def test_a_name_with_no_record_is_chosen_without_one_being_made(clone):
    assert chosen(clone) == "alpha"
    assert not (clone / ".git" / "orchestrator").exists()


@pytest.mark.parametrize("make", [
    marked_side_checkout, branch_worktree, plain_folder, plain_file,
    folder_git_records_a_worktree_at])
def test_a_stale_record_beside_what_no_dead_add_left_leaves_the_name_taken(clone, make):
    record = recorded(clone)
    make(clone, path_of(clone))

    assert chosen(clone) == "alpha-31"
    assert record.exists()
