"""orch.git_helpers' clean-tree refusal, on FakeGit's status answers."""
from __future__ import annotations

from conftest import died_of
from orch.git import FakeGit, GitFailure
from orch.git_helpers import require_clean_tree

WT = "/repo/.orchestrator/worktrees/t5"
DIRTY = "ticket worktree %s is dirty - commit or discard its changes first" % WT


def status(answer):
    """A FakeGit whose status at WT is <answer>."""
    git = FakeGit()
    git.seed("status_at", WT, answer=answer)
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
