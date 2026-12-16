"""orch.git_helpers' clean-tree refusal, on FakeGit's status answers, and its
git exclude writer, on a real repository."""
from __future__ import annotations

import pytest

from conftest import committed, died_of, git_repo, worktree_add
from orch.git import FakeGit, Git, GitFailure
from orch.git_helpers import exclude_line, require_clean_tree

WT = "/repo/.orchestrator/worktrees/t5"
DIRTY = "ticket worktree %s is dirty - commit or discard its changes first" % WT


def status(answer):
    """A FakeGit whose status at WT is <answer>."""
    git = FakeGit()
    git.at(WT).seed("status", answer=answer)
    return git


def test_a_clean_tree_passes_the_clean_tree_check(capsys):
    require_clean_tree(status(""), WT, DIRTY)

    assert capsys.readouterr() == ("", "")


def test_a_dirty_tree_dies_with_the_caller_s_message(capsys):
    assert died_of(capsys, lambda: require_clean_tree(status("?? new.txt\n"), WT, DIRTY)) == (
        1, "", "orch: %s\n" % DIRTY)


def test_a_status_that_cannot_run_dies_naming_git_s_first_line_never_read_as_clean(capsys):
    failed = GitFailure(128, "fatal: not a git repository\nsecond\n")

    assert died_of(capsys, lambda: require_clean_tree(status(failed), WT, DIRTY)) == (
        1, "", "orch: git status failed - cannot check the working tree:"
        " fatal: not a git repository\n")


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

    assert (main / ".git" / "info" / "exclude").read_text().splitlines()[-1] == "probe/"
    assert not (main / ".git" / "worktrees" / "linked" / "info").exists()
