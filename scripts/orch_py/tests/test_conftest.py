"""conftest's shared helpers, checked through their own calls."""
from __future__ import annotations

import subprocess

from conftest import (copied_origin, foreign_imports, git_argv, needs_stdlib_module_names,
                      origin_clone, origin_main_clone, run_git)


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
