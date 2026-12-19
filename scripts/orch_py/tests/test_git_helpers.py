"""orch.git_helpers' git exclude writer, on a real repository."""
from __future__ import annotations

import pytest

from conftest import committed, git_repo, worktree_add
from orch.git import Git
from orch.git_helpers import exclude_line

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
