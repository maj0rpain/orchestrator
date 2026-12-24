"""The planning allowlist, the one definition the edit guard, the planning
message, the docs lint's Junie planning snippet check and the flow-start
check read: its matcher, and the dirty-path scan the flow-start check refuses
with."""
from __future__ import annotations

import pytest

from conftest import committed, died_of, git_repo, run_git, worktree_add, write_staged
from orch import planning_allowlist
from orch.checkout import BoundCheckout
from orch.git import Git
from orch.git_fake import FakeGit


@pytest.mark.parametrize("path, expected", [
    ("docs/agents/issue-tracker.md", (True, False, False)),
    ("docs/agents", (False, False, False)),
    ("GLOSSARY.md", (False, False, True)),
    ("GLOSSARY.md.bak", (False, False, False)),
    (".orchestrator/worktrees/t3/src.sh", (False, True, False)),
    ("scripts/orch.sh", (False, False, False)),
])
def test_the_matcher_judges_a_path_allowlisted_excluded_or_a_record(path, expected):
    assert (planning_allowlist.planning_allowlisted(path),
            planning_allowlist.planning_excluded(path),
            planning_allowlist.planning_record(path)) == expected


def test_the_scan_lists_each_dirty_path_outside_the_allowlist_both_sides_of_a_move(tmp_path):
    root = tmp_path / "repo"
    git_repo(root)
    body = "".join("line %d\n" % n for n in range(20))
    committed(root, {"src.sh": body, "orig.sh": body + "orig\n", "keep.sh": "k\n",
                     "GLOSSARY.md": "g\n", "docs/agents/domain.md": "d\n"}, "first")
    run_git(root, "config", "status.renames", "copies")
    run_git(root, "mv", "src.sh", "moved.sh")
    (root / "copy.sh").write_text(body + "orig\n")
    write_staged(root, {"orig.sh": body + "orig, changed\n"})
    (root / "keep.sh").write_text("k2\n")
    (root / "GLOSSARY.md").write_text("g2\n")
    (root / "docs" / "agents" / "domain.md").write_text("d2\n")
    (root / "new dir").mkdir()
    (root / "new dir" / "a b.sh").write_text("a\n")
    (root / "new dir" / "c.sh").write_text("c\n")
    (root / ".scratch").mkdir()
    (root / ".scratch" / "plan.md").write_text("p\n")
    (root / ".orchestrator" / "worktrees" / "t3").mkdir(parents=True)
    (root / ".orchestrator" / "worktrees" / "t3" / "x.sh").write_text("x\n")

    assert planning_allowlist.dirty_outside_allowlist(
            BoundCheckout.at(Git(cwd=str(root / "new dir")), str(root))) == [
        "GLOSSARY.md", "copy.sh", "orig.sh", "keep.sh", "moved.sh", "src.sh", "orig.sh",
        ".orchestrator/worktrees/t3/x.sh", "new dir/a b.sh", "new dir/c.sh",
    ]


def test_a_seeded_dirty_list_is_judged_by_the_allowlist():
    git = FakeGit()
    git.at("/repo").seed("dirty_paths", answer=["docs/agents/a.md", "src/a.sh",
                                                ".scratch/p.md", "docs/adr/0001-x.md"])

    assert planning_allowlist.dirty_outside_allowlist(BoundCheckout.at(git, "/repo")) == [
        "src/a.sh", "docs/adr/0001-x.md"]


def test_a_git_status_that_cannot_run_refuses_with_git_s_own_error_line(capsys):
    git = FakeGit()
    git.at("/repo").seed("dirty_paths", answer="fatal: unable to read index file")

    assert died_of(capsys, lambda: planning_allowlist.dirty_outside_allowlist(
        BoundCheckout.at(git, "/repo"))) == (
        1, "",
        "orch: git status failed - cannot check the working tree:"
        " fatal: unable to read index file\n",
    )


def test_the_scan_judges_the_checkout_at_root_from_an_adapter_in_another(tmp_path):
    root = tmp_path.resolve() / "repo"
    git_repo(root)
    committed(root, {"a.sh": "a\n", "b.sh": "b\n"}, "first")
    beside = tmp_path.resolve() / "beside"
    worktree_add(root, beside, "-b", "other")
    (root / "a.sh").write_text("a2\n")
    (beside / "b.sh").write_text("b2\n")

    assert planning_allowlist.dirty_outside_allowlist(
        BoundCheckout.at(Git(cwd=str(beside)), str(root))) == [
        "a.sh"]
