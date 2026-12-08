"""conftest's shared helpers and setup, checked through their own calls."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from conftest import (committed, copied_origin, foreign_imports, git_argv, git_repo,
                      maintenance_off, needs_stdlib_module_names, origin_clone,
                      origin_main_clone, run_git, snapshot)

# The folder whose pytest.ini the suite reads.
SUITE = Path(__file__).resolve().parent.parent
# One real test whose module-scoped fixture, lines-fate's history, builds a
# git repository with no guard of its own.
GIT_BUILDING_TEST = ("tests/test_lines_fate.py::"
                     "test_an_off_ref_sha_whose_both_arms_read_ancestry_looks_it_up_once")


@needs_stdlib_module_names
def test_foreign_imports_names_only_the_files_importing_outside_the_standard_library_and_orch(
        tmp_path):
    foreign = tmp_path / "foreign.py"
    foreign.write_text("import json\nfrom pytest import mark\n")
    native = tmp_path / "native.py"
    native.write_text("import os.path\nfrom orch import width\nfrom . import sibling\n")

    assert foreign_imports([foreign, native]) == {"foreign.py": ["pytest"]}


def refs_of(origin):
    """The refs the bare repository at <origin> holds, one per line."""
    return run_git(origin, "for-each-ref", "--format=%(refname)")


def test_clones_copied_from_a_template_read_clean_and_push_to_the_copied_origin_alone(tmp_path):
    template = tmp_path / "template"
    origin_main_clone(template, {"a.txt": "a\n"})
    run_git(template, "clone", "-q", str(template / "origin.git"), str(template / "pusher"))
    maintenance_off(template / "pusher")
    copy = tmp_path / "copy"

    copied_origin(template, copy, "repo", "pusher")
    clean = [subprocess.run(git_argv(copy / clone, "diff-index", "--quiet", "HEAD"),
                            stdin=subprocess.DEVNULL).returncode for clone in ("repo", "pusher")]
    for clone in ("repo", "pusher"):
        run_git(copy / clone, "push", "-q", "origin", "HEAD:refs/heads/" + clone)

    assert (clean, refs_of(copy / "origin.git"), refs_of(template / "origin.git")) == (
        [0, 0], "refs/heads/main\nrefs/heads/pusher\nrefs/heads/repo", "refs/heads/main")


def test_the_origin_and_the_clone_origin_clone_makes_have_git_s_background_maintenance_off(
        tmp_path):
    origin, root = tmp_path / "origin.git", tmp_path / "repo"

    origin_clone(origin, root)

    assert [(run_git(repository, "config", "--local", "maintenance.auto"),
             run_git(repository, "config", "--local", "gc.auto"))
            for repository in (origin, root)] == [("false", "0"), ("false", "0")]


def test_ticket_repo_pushes_to_its_own_origin_never_the_template_s(
        ticket_template, ticket_repo, tmp_path):
    template_origin = ticket_template / "origin.git"
    template_refs = run_git(template_origin, "for-each-ref")

    assert run_git(ticket_repo, "config", "remote.origin.url") == str(tmp_path / "origin.git")
    run_git(ticket_repo, "push", "-q", "origin", "HEAD:refs/heads/guard")
    assert run_git(tmp_path / "origin.git", "for-each-ref", "--format=%(refname)",
                   "refs/heads/guard") == "refs/heads/guard"
    assert run_git(template_origin, "for-each-ref") == template_refs


def test_a_suite_run_under_git_s_repository_overrides_passes_and_leaves_the_caller_s_repo_alone(
        tmp_path):
    caller = tmp_path / "caller"
    git_repo(caller)
    committed(caller, {"a.txt": "a\n"}, "the caller's one commit")
    git_dir = caller / ".git"
    before = snapshot(git_dir)
    env = {name: value for name, value in os.environ.items() if not name.startswith("PYTEST_")}
    env.update(GIT_DIR=str(git_dir), GIT_COMMON_DIR=str(git_dir), GIT_WORK_TREE=str(caller),
               GIT_INDEX_FILE=str(git_dir / "index"),
               GIT_OBJECT_DIRECTORY=str(git_dir / "objects"))

    run = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "--basetemp", str(tmp_path / "nested"),
         GIT_BUILDING_TEST],
        cwd=SUITE, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True)

    assert run.returncode == 0, run.stdout + run.stderr
    assert snapshot(git_dir) == before
