"""The Standards module (orch.standards): standards_resolution called directly
on fixture checkouts under tmp_path, each case checked by the Resolution
record it returns - the declaration (replacing the crawl, in its order,
wrapped whole, first declaring paragraph only), an entry declared twice, the
two-hop crawl (each document once, no third hop, refused mentions left off),
a checkout with nothing to crawl, every declared-entry refusal and the
no-entries rejection, a root file or hop-1 document that cannot be read
rejected naming it, an unreadable root file after the declaring one never
read, checked by the paths standards_resolution reads too, an unreadable
hop-2 document listed and rejecting nothing, and a rejection coming back as a
value rather than a death.
Last, the import graph, checked by what a fresh interpreter prints and the
modules it leaves loaded: the Standards module and doctor's loading without
the review noun, and doctor's Standards check running without it. The other
resolution cases are pinned through `review standards`, in
test_review_standards.py, beside the line it prints and its death; doctor's
report lines built from the record are test_doctor.py's."""
from __future__ import annotations

import os

import pytest

from conftest import fresh_loaded, read_once, unreadable, write, write_files
from orch import standards
from orch.standards import Rejected, Resolution, standards_resolution


def test_a_declaration_replaces_the_crawl_in_its_order_wrapped_whole_first_paragraph_only(
        standards_docs):
    write(standards_docs, "CLAUDE.md", "# claude", "See `docs/agents/p.md`.", "",
          "Standards: `docs/agents/q.md`, then prose", "wrapped with `docs/agents/c.md`.", "",
          "Standards: `docs/agents/p.md`")

    assert standards_resolution(str(standards_docs)) == Resolution(
        "CLAUDE.md", ["docs/agents/q.md", "docs/agents/c.md"], None)


def test_a_declared_entry_given_twice_is_listed_twice_in_order(tmp_path):
    write(tmp_path, "docs/rules.md", raw="rules\n")
    write(tmp_path, "docs/more.md", raw="more\n")
    write(tmp_path, "CLAUDE.md", "Standards: `docs/rules.md`, `docs/more.md`, `docs/rules.md`")

    assert standards_resolution(str(tmp_path)).paths == [
        "docs/rules.md", "docs/more.md", "docs/rules.md"]


def test_the_crawl_lists_both_root_agent_files_then_two_hops_each_once_and_no_third(
        standards_docs):
    # Each refused mention names a file that would exist were its filter to
    # fail: the path clamped at the root, the absolute path or the URL read as
    # relative.
    write(standards_docs, "outside/out.md", raw="")
    write(standards_docs, "etc/x.md", raw="")
    write(standards_docs, "docs/agents/etc/x.md", raw="")
    write(standards_docs, "docs/agents/https:/example.com/README.md", raw="")
    write(standards_docs, "CLAUDE.md", "# claude",
          "See `docs/agents/a.md` and [the guide](docs/agents/missing.md).",
          "Also `AGENTS.md`, `CONTRIBUTING.md#develop` and `docs/agents/` itself.")
    write(standards_docs, "AGENTS.md", "# agents", "Read [c](docs/agents/c.md#section) first.")
    write(standards_docs, "docs/agents/a.md", "# a",
          "Then [b](b.md#top), `CONTRIBUTING.md` again,",
          "[out](../../../outside/out.md), [abs](/etc/x.md),",
          "[url](https://example.com/README.md), `/etc/x.md` and `docs/agents/gone.md`.")
    write(standards_docs, "docs/agents/b.md", "# b",
          "A third hop: [third](../deep/third.md), `docs/deep/third.md`.")

    assert standards_resolution(str(standards_docs)) == Resolution(
        "", ["CLAUDE.md", "AGENTS.md", "docs/agents/a.md", "CONTRIBUTING.md", "docs/agents/c.md",
             "docs/agents/b.md"], None)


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
    ("docs/h.md#develop", "names a missing heading"),
    ("docs/h.md#Fenced", "names a missing heading"),
    ("docs/h.md#Blanked", "names a missing heading"),
], ids=["absolute", "url", "dotdot", "missing", "directory", "symlink-out", "missing-heading",
        "ambiguous-heading", "case", "fenced", "fenced-after-blank"])
def test_a_rejected_entry_comes_back_as_a_record_with_no_paths(tmp_path, entry, reason):
    (tmp_path / "docs/adir").mkdir(parents=True)
    os.symlink("/etc/passwd", str(tmp_path / "docs/out.md"))
    write(tmp_path, "docs/h.md", "# Top", "", "## Develop ##", "text", "### Sub", "", "```",
          "# Fenced", "", "# Blanked", "", "```", "## Twice", "## Twice")
    write(tmp_path, "CONTRIBUTING.md", "Standards: `docs/h.md`, `%s`" % entry)

    assert standards_resolution(str(tmp_path)) == Resolution(
        "CONTRIBUTING.md", [], Rejected(entry, "Standards entry `%s` %s" % (entry, reason)))


def test_an_entry_whose_heading_file_cannot_be_read_is_rejected_naming_the_failed_read(
        tmp_path, monkeypatch):
    write(tmp_path, "docs/h.md", "# Top", "## Develop")
    write(tmp_path, "CONTRIBUTING.md", "Standards: `docs/h.md#Develop`")
    unreadable(monkeypatch, "%s/docs/h.md" % tmp_path)

    assert standards_resolution(str(tmp_path)) == Resolution(
        "CONTRIBUTING.md", [], Rejected(
            "docs/h.md#Develop",
            "Standards entry `docs/h.md#Develop`: could not read %s/docs/h.md" % tmp_path))


# The root files' declarations: CLAUDE.md's and CODING_STANDARDS.md's list
# docs/rules.md, AGENTS.md's and CONTRIBUTING.md's docs/more.md.
DECLARES = "Standards: `docs/rules.md`\n"
DECLARES_MORE = "Standards: `docs/more.md`\n"
UNDECLARED = "# root\nNo declaration here.\n"


@pytest.mark.parametrize("files, blocked", [
    ({"CLAUDE.md": DECLARES, "AGENTS.md": DECLARES_MORE}, "CLAUDE.md"),
    ({"CLAUDE.md": UNDECLARED, "AGENTS.md": DECLARES_MORE}, "AGENTS.md"),
    ({"CODING_STANDARDS.md": DECLARES, "CONTRIBUTING.md": DECLARES_MORE}, "CODING_STANDARDS.md"),
    ({"CODING_STANDARDS.md": UNDECLARED, "CONTRIBUTING.md": DECLARES_MORE}, "CONTRIBUTING.md"),
], ids=["claude-declaring", "agents-after-undeclared-claude", "coding-standards-declaring",
        "contributing-after-undeclared-coding-standards"])
def test_an_unreadable_root_file_met_by_the_declaration_search_rejects_it_with_no_fallback(
        tmp_path, monkeypatch, files, blocked):
    write(tmp_path, "docs/rules.md", raw="rules\n")
    write(tmp_path, "docs/more.md", raw="more\n")
    write_files(tmp_path, files)
    unreadable(monkeypatch, "%s/%s" % (tmp_path, blocked))

    assert standards_resolution(str(tmp_path)) == Resolution(
        blocked, [],
        Rejected(None, "could not read %s/%s" % (tmp_path, blocked), unreadable=blocked))


def test_an_unreadable_root_file_after_the_declaring_one_is_never_read(tmp_path, monkeypatch):
    write(tmp_path, "docs/rules.md", raw="rules\n")
    write(tmp_path, "docs/more.md", raw="more\n")
    write_files(tmp_path, {"CLAUDE.md": DECLARES, "AGENTS.md": DECLARES_MORE})
    unreadable(monkeypatch, "%s/AGENTS.md" % tmp_path)
    blocked_read = standards.read_raw
    asked = []

    def recorded_read(path):
        asked.append(path)
        return blocked_read(path)
    monkeypatch.setattr(standards, "read_raw", recorded_read)

    assert standards_resolution(str(tmp_path)) == Resolution("CLAUDE.md", ["docs/rules.md"], None)
    assert "%s/CLAUDE.md" % tmp_path in asked
    assert "%s/AGENTS.md" % tmp_path not in asked


@pytest.mark.parametrize("blocked", [["docs/a.md"], ["docs/b.md", "docs/a.md"]],
                         ids=["one", "two-naming-the-first-in-crawl-order"])
def test_an_unreadable_hop_1_document_rejects_the_crawl_naming_the_first_met(
        tmp_path, monkeypatch, blocked):
    write(tmp_path, "CLAUDE.md", "See `docs/a.md` and `docs/b.md`.")
    write(tmp_path, "docs/a.md", "Then `docs/c.md`.")
    write(tmp_path, "docs/b.md", "Then `docs/c.md`.")
    write(tmp_path, "docs/c.md", raw="")
    unreadable(monkeypatch, *("%s/%s" % (tmp_path, path) for path in blocked))

    assert standards_resolution(str(tmp_path)) == Resolution(
        "", [], Rejected(None, "could not read %s/docs/a.md" % tmp_path, unreadable="docs/a.md"))


def test_an_unreadable_hop_2_document_is_listed_and_rejects_nothing(tmp_path, monkeypatch):
    write(tmp_path, "CLAUDE.md", "See `docs/a.md`.")
    write(tmp_path, "docs/a.md", "Then `docs/c.md`.")
    write(tmp_path, "docs/c.md", raw="")
    unreadable(monkeypatch, "%s/docs/c.md" % tmp_path)

    assert standards_resolution(str(tmp_path)) == Resolution(
        "", ["CLAUDE.md", "docs/a.md", "docs/c.md"], None)


def test_a_root_file_made_unreadable_after_the_declaration_search_rejects_the_crawl(
        tmp_path, monkeypatch):
    write(tmp_path, "docs/rules.md", raw="rules\n")
    write(tmp_path, "CLAUDE.md", "See `docs/rules.md`.")
    read_once(monkeypatch, "%s/CLAUDE.md" % tmp_path, "orch.standards")

    assert standards_resolution(str(tmp_path)) == Resolution(
        "", [], Rejected(None, "could not read %s/CLAUDE.md" % tmp_path, unreadable="CLAUDE.md"))


def test_a_declaration_with_no_backticked_entries_is_rejected_at_no_entry(tmp_path):
    write(tmp_path, "CLAUDE.md", "Standards: nothing backticked")

    assert standards_resolution(str(tmp_path)) == Resolution(
        "CLAUDE.md", [], Rejected(None, "CLAUDE.md declares Standards: with no entries (want"
                                        " backticked paths)"))


# --- the import graph -----------------------------------------------------------

# Imports the module named argv[1].
LOADS = """
import importlib, sys
importlib.import_module(sys.argv[1])
"""

# Runs doctor's Standards declaration check on the checkout argv[1]: a check
# that imported the review noun inside a function would load it only here.
CHECKS = """
import sys
from orch.doctor import Doctor, check_standards_declaration
check_standards_declaration(
    Doctor(env={}, git=None, root=sys.argv[1], pin=None, gh_of=lambda: None))
"""


@pytest.mark.parametrize("module, loaded", [
    ("orch.standards", []),
    ("orch.doctor", ["orch.doctor"]),
])
def test_the_module_loads_without_the_review_noun(module, loaded):
    assert fresh_loaded(LOADS, module, watched=("orch.review", "orch.doctor")) == ("", loaded)


def test_doctor_s_standards_check_runs_without_the_review_noun(tmp_path):
    write(tmp_path, "docs/rules.md", raw="rules\n")
    write(tmp_path, "CLAUDE.md", "Standards: `docs/rules.md`")

    assert fresh_loaded(CHECKS, str(tmp_path), watched=("orch.review",)) == (
        "ok    Standards declared in CLAUDE.md: docs/rules.md\n", [])
