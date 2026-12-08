"""conftest's shared helpers, checked through their own calls."""
from __future__ import annotations

from conftest import foreign_imports, needs_stdlib_module_names, run_git


@needs_stdlib_module_names
def test_foreign_imports_names_only_the_files_importing_outside_the_standard_library_and_orch(
        tmp_path):
    foreign = tmp_path / "foreign.py"
    foreign.write_text("import json\nfrom pytest import mark\n")
    native = tmp_path / "native.py"
    native.write_text("import os.path\nfrom orch import width\nfrom . import sibling\n")

    assert foreign_imports([foreign, native]) == {"foreign.py": ["pytest"]}


def test_ticket_repo_pushes_to_its_own_origin_never_the_template_s(
        ticket_template, ticket_repo, tmp_path):
    template_origin = ticket_template / "origin.git"
    template_refs = run_git(template_origin, "for-each-ref")

    assert run_git(ticket_repo, "config", "remote.origin.url") == str(tmp_path / "origin.git")
    run_git(ticket_repo, "push", "-q", "origin", "HEAD:refs/heads/guard")
    assert run_git(tmp_path / "origin.git", "for-each-ref", "--format=%(refname)",
                   "refs/heads/guard") == "refs/heads/guard"
    assert run_git(template_origin, "for-each-ref") == template_refs
