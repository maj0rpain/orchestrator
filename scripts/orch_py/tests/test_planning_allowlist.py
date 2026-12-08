"""The planning allowlist, the one definition the edit guard, the planning
message, the docs lint's Junie planning snippet check and the flow-start
check read: its matcher, and the dirty-path scan the flow-start check refuses
with."""
from __future__ import annotations

import pytest

from conftest import committed, died_of, git_repo, run_git, write_staged
from orch import planning_allowlist
from orch.git import FakeGit, Git


# A directory prefix, an exact path, an excluded path and a planning record,
# with the near misses each rule must refuse: a prefix's name without its
# slash, and an exact path's longer cousin. Each path's judgement is
# allowlisted, excluded and record, 1 for yes, as the bash matcher judged it
# before it was deleted.
@pytest.mark.parametrize("path, judgement", [
    ("docs/agents/issue-tracker.md", "100"), ("docs/agents", "000"),
    (".scratch/plan.md", "100"), ("GLOSSARY.md", "001"), ("GLOSSARY.md.bak", "000"),
    ("src/GLOSSARY.md", "000"), (".orchestrator/worktrees/t3/src.sh", "010"),
    (".orchestrator/checkouts/side/a.md", "010"), (".orchestrator/handoffs/spec.md", "100"),
    ("docs/adr/0013-the-edit-guard.md", "001"), ("CONTEXT-MAP.md", "001"),
    ("scripts/orch.sh", "000"),
])
def test_the_matcher_judges_a_path_allowlisted_excluded_or_a_record(path, judgement):
    assert "%d%d%d" % (planning_allowlist.planning_allowlisted(path),
                       planning_allowlist.planning_excluded(path),
                       planning_allowlist.planning_record(path)) == judgement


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
            Git(cwd=str(root / "new dir")), str(root)) == [
        "GLOSSARY.md", "copy.sh", "orig.sh", "keep.sh", "moved.sh", "src.sh", "orig.sh",
        ".orchestrator/worktrees/t3/x.sh", "new dir/a b.sh", "new dir/c.sh",
    ]


def test_a_seeded_dirty_list_is_judged_by_the_allowlist():
    git = FakeGit()
    git.seed("dirty_paths_at", "/repo", answer=["docs/agents/a.md", "src/a.sh",
                                                ".scratch/p.md", "docs/adr/0001-x.md"])

    assert planning_allowlist.dirty_outside_allowlist(git, "/repo") == [
        "src/a.sh", "docs/adr/0001-x.md"]


def test_a_git_status_that_cannot_run_refuses_with_git_s_own_error_line(capsys):
    git = FakeGit()
    git.seed("dirty_paths_at", "/repo", answer="fatal: unable to read index file")

    assert died_of(capsys, lambda: planning_allowlist.dirty_outside_allowlist(git, "/repo")) == (
        1, "",
        "orch: git status failed - cannot check the working tree:"
        " fatal: unable to read index file\n",
    )


def test_the_scan_judges_the_checkout_at_root_from_an_adapter_in_another(tmp_path):
    root = tmp_path.resolve() / "repo"
    git_repo(root)
    committed(root, {"a.sh": "a\n", "b.sh": "b\n"}, "first")
    beside = tmp_path.resolve() / "beside"
    run_git(root, "worktree", "add", "-q", "-b", "other", str(beside))
    (root / "a.sh").write_text("a2\n")
    (beside / "b.sh").write_text("b2\n")

    assert planning_allowlist.dirty_outside_allowlist(Git(cwd=str(beside)), str(root)) == [
        "a.sh"]
