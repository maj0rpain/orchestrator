"""orch.git_helpers' git exclude writer and its missing-lines question, on a
real repository, but for the writer's refusals on a failed read, on a common
directory that is not there and on an exclude file that cannot be written, which
run on FakeGit."""
from __future__ import annotations

import pytest

from conftest import (FLAG_ECHOED, committed, common_dir_git, died_of, exclude_of, git_repo,
                      unwritable_exclude, worktree_add, write)
from orch.git import Git
from orch.git_fake import FakeGit
from orch.git_helpers import exclude_line, exclude_missing, exclude_orch_dirs

NO_COMMON_DIR = (1, "", "orch: could not find the clone's git common directory\n")

# --- the git exclude writer ----------------------------------------------------


@pytest.mark.parametrize("where", ["top", "linked"])
def test_the_exclude_writer_writes_the_clone_s_shared_exclude_file_from_any_checkout(
        tmp_path, monkeypatch, where):
    main = tmp_path.resolve() / "main"
    git_repo(main)
    committed(main, {"a.txt": "a\n"}, "first")
    linked = worktree_add(main, tmp_path.resolve() / "linked", "-b", "side")
    monkeypatch.chdir(main if where == "top" else linked)

    exclude_line(["probe/"], Git())

    assert exclude_of(main).read_text().splitlines()[-1] == "probe/"
    assert not (main / ".git" / "worktrees" / "linked" / "info").exists()


@pytest.fixture
def clone(tmp_path, monkeypatch):
    """A fresh repository at tmp_path/clone, the process's directory: its
    Path."""
    path = tmp_path / "clone"
    git_repo(path)
    monkeypatch.chdir(path)
    return path


def leave_junk_file(clone):
    """Writes the exclude file an earlier run made under <clone> from the
    flag an old git echoed, holding probe/."""
    write(clone, "\n".join(FLAG_ECHOED) + "/info/exclude", "probe/")


def test_every_line_is_missing_when_git_echoes_the_flag_whatever_an_earlier_run_s_junk_file_holds(
        clone, tmp_path):
    leave_junk_file(clone)

    assert exclude_missing(["probe/", "", "other/"], common_dir_git(tmp_path, *FLAG_ECHOED)) == [
        "probe/", "other/"]


@pytest.mark.parametrize("earlier_run", [False, True], ids=["first-run", "junk-left"])
def test_the_exclude_writer_refuses_and_writes_nothing_when_git_echoes_the_flag(
        clone, tmp_path, capsys, earlier_run):
    if earlier_run:
        leave_junk_file(clone)
    exclude = exclude_of(clone)
    paths, excluded = sorted(clone.rglob("*")), exclude.read_text()
    old_git = common_dir_git(tmp_path, *FLAG_ECHOED)

    assert died_of(capsys, lambda: exclude_line(["probe/"], old_git)) == NO_COMMON_DIR

    assert (sorted(clone.rglob("*")), exclude.read_text()) == (paths, excluded)


@pytest.mark.parametrize("common", [None, "gone"], ids=["failed-read", "no-such-directory"])
def test_the_exclude_writer_refuses_and_makes_nothing_with_no_common_directory(
        tmp_path, capsys, common):
    git = FakeGit()
    git.seed("git_common_dir", answer=None if common is None else str(tmp_path / common))

    assert died_of(capsys, lambda: exclude_line(["probe/"], git)) == NO_COMMON_DIR

    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("common_there", [True, False], ids=["unwritable", "no-common-directory"])
def test_the_exclude_writer_dies_with_the_exit_code_it_is_given(tmp_path, capsys, common_there):
    _, _, stderr = NO_COMMON_DIR
    git = FakeGit()
    if common_there:
        stderr = unwritable_exclude(tmp_path)
        git.seed("git_common_dir", answer=str(tmp_path / ".git"))

    assert died_of(capsys, lambda: exclude_orch_dirs(git, 2)) == (2, "", stderr)
