"""The Standards module (orch.standards): standards_resolution called directly
on fixture checkouts under tmp_path, each case checked by the Resolution
record it returns - a declared list, a crawl, and every declared-entry
refusal, a rejection coming back as a value rather than a death. The
`review standards` line and doctor's report lines built from the record are
pinned by test_review_standards.py and test_doctor.py."""
from __future__ import annotations

import os
import subprocess
import sys

import pytest

import orch
from conftest import write
from orch.standards import Rejected, Resolution, standards_resolution


def test_a_declaration_resolves_to_its_entries_in_order(tmp_path):
    write(tmp_path, "docs/rules.md", raw="rules\n")
    write(tmp_path, "docs/more.md", raw="more\n")
    write(tmp_path, "CLAUDE.md", "Standards: `docs/rules.md`, `docs/more.md`")

    assert standards_resolution(str(tmp_path)) == Resolution(
        "CLAUDE.md", ["docs/rules.md", "docs/more.md"], None)



def test_a_declared_entry_given_twice_is_listed_twice_in_order(tmp_path):
    write(tmp_path, "docs/rules.md", raw="rules\n")
    write(tmp_path, "docs/more.md", raw="more\n")
    write(tmp_path, "CLAUDE.md", "Standards: `docs/rules.md`, `docs/more.md`, `docs/rules.md`")

    assert standards_resolution(str(tmp_path)).paths == [
        "docs/rules.md", "docs/more.md", "docs/rules.md"]


def test_with_no_declaration_the_root_files_and_their_mentions_are_crawled(tmp_path):
    write(tmp_path, "docs/rules.md", "See [more](more.md).")
    write(tmp_path, "docs/more.md", raw="more\n")
    write(tmp_path, "CLAUDE.md", "See `docs/rules.md`.")

    assert standards_resolution(str(tmp_path)) == Resolution(
        "", ["CLAUDE.md", "docs/rules.md", "docs/more.md"], None)


def test_a_checkout_with_nothing_to_crawl_resolves_to_an_empty_list(tmp_path):
    assert standards_resolution(str(tmp_path)) == Resolution("", [], None)


@pytest.mark.parametrize("entry, reason", [
    ("/etc/passwd", "is an absolute path (want a repo-relative path)"),
    ("https://example.com/a.md", "is a URL (want a repo-relative path)"),
    ("../outside.md", "leaves the repo (want a path inside it)"),
    ("docs/missing.md", "names a missing file"),
    ("docs/adir", "is not a regular file"),
    ("docs/out.md", "leaves the repo (want a path inside it)"),
    ("docs/h.md#Gone", "names a missing heading"),
    ("docs/h.md#Twice", "names an ambiguous heading (matches 2 times)"),
], ids=["absolute", "url", "dotdot", "missing", "directory", "symlink-out", "missing-heading",
        "ambiguous-heading"])
def test_a_rejected_entry_comes_back_as_a_record_with_no_paths(tmp_path, entry, reason):
    (tmp_path / "docs/adir").mkdir(parents=True)
    os.symlink("/etc/passwd", str(tmp_path / "docs/out.md"))
    write(tmp_path, "docs/h.md", "# Top", "## Twice", "## Twice")
    write(tmp_path, "CONTRIBUTING.md", "Standards: `docs/h.md`, `%s`" % entry)

    assert standards_resolution(str(tmp_path)) == Resolution(
        "CONTRIBUTING.md", [], Rejected(entry, "Standards entry `%s` %s" % (entry, reason)))


def test_a_declaration_with_no_backticked_entries_is_rejected_at_no_entry(tmp_path):
    write(tmp_path, "CLAUDE.md", "Standards: nothing backticked")

    assert standards_resolution(str(tmp_path)) == Resolution(
        "CLAUDE.md", [], Rejected(None, "CLAUDE.md declares Standards: with no entries (want"
                                        " backticked paths)"))

# --- the import graph -----------------------------------------------------------

# The orch package's parent directory, put first on a fresh interpreter's path.
PACKAGE_PARENT = os.path.dirname(os.path.dirname(os.path.abspath(orch.__file__)))

# Imports the module named argv[2] from the package under argv[1], then prints
# whether the review and doctor nouns' modules were loaded with it.
LOADS = """
import importlib, sys
sys.path.insert(0, sys.argv[1])
importlib.import_module(sys.argv[2])
print("orch.review" in sys.modules, "orch.doctor" in sys.modules)
"""

# Runs doctor's Standards declaration check on the checkout argv[2], then
# prints whether the review noun's module was loaded by it: a check that
# imported the review noun inside a function would load it only here.
CHECKS = """
import sys
sys.path.insert(0, sys.argv[1])
from orch.doctor import Doctor, check_standards_declaration
check_standards_declaration(Doctor({}, None, sys.argv[2], None, lambda: None))
print("orch.review" in sys.modules)
"""


def fresh(script, *argv):
    """What <script> prints, run with <argv> in a fresh interpreter."""
    return subprocess.run([sys.executable, "-I", "-c", script, PACKAGE_PARENT, *argv],
                          stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          universal_newlines=True, check=True).stdout


@pytest.mark.parametrize("module, loaded", [
    ("orch.standards", "False False\n"),
    ("orch.doctor", "False True\n"),
])
def test_the_module_loads_without_the_review_noun(module, loaded):
    assert fresh(LOADS, module) == loaded


def test_doctor_s_standards_check_runs_without_the_review_noun(tmp_path):
    write(tmp_path, "docs/rules.md", raw="rules\n")
    write(tmp_path, "CLAUDE.md", "Standards: `docs/rules.md`")

    assert fresh(CHECKS, str(tmp_path)) == (
        "ok    Standards declared in CLAUDE.md: docs/rules.md\nFalse\n")
