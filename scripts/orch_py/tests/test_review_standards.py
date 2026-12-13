"""`review standards` (#1532), review.run in-process in a FakeGit checkout
under tmp_path holding fixture standards documents: the `Standards: none`
line, a crawl of one root file, the fallback root files, a path holding a
comma, links in angle brackets and against the file's directory, backticks
pairing per paragraph, fences and headings, CRLF line ends, the first root
file declaring winning, a `Standards:` line in a fence or under no heading,
heading entries, symlinks in and out of the repo, this repo's own
declaration, an autopilot session resolving as a plain one, one rejected
declaration dying with its `orch:` line and nothing on stdout, and an
unreadable root file or hop-1 document dying the same way - each checked
by what the noun prints. The declared-entry refusals, the no-entries
rejection, the two-hop crawl and the declaration replacing the crawl are the
Standards module's, checked by their Resolution records in
test_standards.py. Its usage line is test_review_noun.py's."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from conftest import AUTOPILOT, CLAUDE, answered, orch_review, unreadable, write, write_files

PLUGIN_ROOT = Path(__file__).resolve().parents[3]


def standards(seed, root, capsys, env=None):
    """`orch.sh review standards` in the checkout at <root>, through
    orch_review: (exit code, stdout, stderr), a death's included."""
    return answered(capsys, orch_review(seed, root, "standards", env=env))


def printed(seed, root, capsys):
    """The one line `review standards` prints, asserting it exits 0 with
    nothing on stderr."""
    code, out, err = standards(seed, root, capsys)
    assert (code, err) == (0, "")
    return out


def test_a_repo_with_no_standards_document_prints_none(root, capsys, seed):
    assert printed(seed, root, capsys) == "Standards: none\n"


# --- the crawl ----------------------------------------------------------------


def test_only_claude_md_is_listed_when_agents_md_is_missing(root, standards_docs, capsys, seed):
    write(root, "CLAUDE.md", "# claude", "Nothing to follow.")

    assert printed(seed, root, capsys) == "Standards: CLAUDE.md\n"


def test_with_no_root_agent_file_coding_standards_then_contributing_are_crawled(
        root, standards_docs, capsys, seed):
    write(root, "CONTRIBUTING.md", "# contributing", "See [the standards](docs/agents/a.md).")
    write(root, "CODING_STANDARDS.md", "# coding", "Plain.")
    write(root, "docs/agents/a.md", "Then [b](b.md#top).")
    write(root, "docs/agents/b.md", raw="")

    assert printed(seed, root, capsys) == (
        "Standards: CODING_STANDARDS.md, CONTRIBUTING.md, docs/agents/a.md, docs/agents/b.md\n")


def test_a_path_holding_a_comma_is_listed_whole(root, standards_docs, capsys, seed):
    write(root, "docs/agents/a,b.md", raw="")
    write(root, "CONTRIBUTING.md", "See [the pair](docs/agents/a,b.md) and `docs/agents/c.md`.")

    assert printed(seed, root, capsys) == (
        "Standards: CONTRIBUTING.md, docs/agents/a,b.md, docs/agents/c.md\n")


def test_a_link_in_angle_brackets_with_a_title_is_read_to_its_first_space(
        root, standards_docs, capsys, seed):
    write(root, "CLAUDE.md", 'See [p](<docs/agents/p.md> "the p doc").')

    assert printed(seed, root, capsys) == "Standards: CLAUDE.md, docs/agents/p.md\n"


@pytest.mark.parametrize("text, want", [
    (("# claude", "A span `wrapped", "over a line` then `docs/agents/p.md` here."), "p"),
    (("# claude", "An open tick ` here.", "", "Next `docs/agents/q.md` and a stray ` tick."), "q"),
    (("# claude", "```sh", "echo hi", "```", "", "Then `docs/agents/p.md`."), "p"),
    (("# claude", "## The `x", "See `docs/agents/p.md`."), "p"),
    (("# claude", "```sh", "# run `orch.sh branch", "# retire <old> <new>` then see"
      " `docs/agents/p.md`", "```"), "p"),
], ids=["wrapped-span", "open-tick", "fence-before", "heading-tick", "fenced-hash"])
def test_backticks_pair_per_paragraph_never_across_a_blank_line_or_a_heading(
        root, standards_docs, capsys, text, want, seed):
    write(root, "CLAUDE.md", *text)

    assert printed(seed, root, capsys) == "Standards: CLAUDE.md, docs/agents/%s.md\n" % want


def test_a_crlf_blank_line_ends_a_paragraph(root, standards_docs, capsys, seed):
    write(root, "CLAUDE.md", raw="# claude\r\nAn open tick ` here.\r\n\r\n"
                                 "Next `docs/agents/q.md` and a stray ` tick.\r\n")

    assert printed(seed, root, capsys) == "Standards: CLAUDE.md, docs/agents/q.md\n"


def test_a_fence_under_and_over_a_paragraph_line_keeps_each_path_in_its_own_paragraph(
        root, standards_docs, capsys, seed):
    write(root, "CLAUDE.md", "# claude", "See `docs/agents/q.md` and a stray ` tick", "```sh",
          "a stray ` tick", "", "run `docs/agents/p.md`", "```",
          "then `docs/agents/c.md` and a stray ` tick")

    assert printed(seed, root, capsys) == (
        "Standards: CLAUDE.md, docs/agents/q.md, docs/agents/p.md, docs/agents/c.md\n")


# --- the declaration ----------------------------------------------------------


@pytest.mark.parametrize("files, want", [
    ({"CLAUDE.md": "# claude\nNothing.\n", "AGENTS.md": "Standards: `docs/agents/p.md`\n"},
     "Standards: docs/agents/p.md\n"),
    ({"CLAUDE.md": "Standards: `docs/agents/q.md`\n",
      "AGENTS.md": "Standards: `docs/agents/p.md`\n"}, "Standards: docs/agents/q.md\n"),
    ({"CONTRIBUTING.md": "Standards: `docs/agents/q.md`\n"}, "Standards: docs/agents/q.md\n"),
    ({"CONTRIBUTING.md": "Standards: `docs/agents/q.md`\n",
      "CODING_STANDARDS.md": "Standards: `docs/agents/p.md`\n"}, "Standards: docs/agents/p.md\n"),
    ({"CONTRIBUTING.md": "Standards: `docs/agents/q.md`\n", "CODING_STANDARDS.md": "# coding\n"},
     "Standards: docs/agents/q.md\n"),
    ({"CONTRIBUTING.md": "Standards: `docs/agents/q.md`\n", "CLAUDE.md": "# claude\n"},
     "Standards: CLAUDE.md\n"),
    ({"CONTRIBUTING.md": "# claude\nStandards: `docs/agents/q.md`\n"},
     "Standards: docs/agents/q.md\n"),
], ids=["agents-after-claude", "claude-wins", "contributing", "coding-wins", "coding-silent",
        "claude-present-crawls", "under-a-heading"])
def test_the_first_root_file_declaring_wins(root, standards_docs, capsys, files, want, seed):
    write_files(root, files)

    assert printed(seed, root, capsys) == want


@pytest.mark.parametrize("text", [
    "```\nx\n\nStandards: `docs/agents/p.md`\n```\n",
    "```\nStandards: `docs/agents/p.md`\n```\n",
    "```\n~~~\n\nStandards: `docs/agents/p.md`\n```\n",
    "####### seven\nStandards: `docs/agents/p.md`\n",
], ids=["fenced-after-blank", "after-the-fence", "tilde-inside-backticks", "seven-hashes"])
def test_a_standards_line_in_a_fence_or_under_no_heading_is_no_declaration(
        root, standards_docs, capsys, text, seed):
    write(root, "CONTRIBUTING.md", raw=text)

    assert printed(seed, root, capsys) == "Standards: CONTRIBUTING.md, docs/agents/p.md\n"


def test_a_crlf_blank_line_ends_a_declaration_paragraph(root, standards_docs, capsys, seed):
    write(root, "CONTRIBUTING.md",
          raw="Standards: `docs/agents/q.md`\r\n\r\nSee `docs/agents/nope.md`.\r\n")

    assert printed(seed, root, capsys) == "Standards: docs/agents/q.md\n"


def test_a_crlf_declaration_wrapping_from_its_first_line_keeps_no_cr_in_its_span(
        root, standards_docs, capsys, seed):
    write(root, "docs/agents/wrap.md", raw="# A B\n")
    write(root, "CLAUDE.md", raw="Standards: `docs/agents/wrap.md#A\r\nB`\r\n")

    assert printed(seed, root, capsys) == "Standards: docs/agents/wrap.md#A B\n"


def test_heading_entries_print_as_declared_the_closed_heading_and_backslashes_literal(
        root, standards_docs, capsys, seed):
    write(root, "docs/agents/h.md", "# Top", "", "## Develop ##", "text", "### Sub")
    write(root, "docs/agents/bs.md", "# Top", "## a\\b", "## c\\\\d")
    write(root, "CONTRIBUTING.md", "Standards: `docs/agents/h.md#Develop`, `docs/agents/h.md#Sub`,"
          " `docs/agents/bs.md#a\\b`, `docs/agents/bs.md#c\\\\d`")

    assert printed(seed, root, capsys) == (
        "Standards: docs/agents/h.md#Develop, docs/agents/h.md#Sub, docs/agents/bs.md#a\\b,"
        " docs/agents/bs.md#c\\\\d\n")


def test_a_symlink_to_a_file_inside_the_repo_resolves(root, standards_docs, capsys, seed):
    os.symlink("q.md", str(root / "docs/agents/in.md"))
    write(root, "CONTRIBUTING.md", "Standards: `docs/agents/in.md`")

    assert printed(seed, root, capsys) == "Standards: docs/agents/in.md\n"


# --- symlinks leaving the repo (#2177) ----------------------------------------


@pytest.fixture
def outside(tmp_path):
    """A standards document outside the checkout, mentioning one inside."""
    path = tmp_path / "outside.md"
    path.write_text("# outside\nSee `docs/agents/p.md`.\n")
    return str(path)


def test_a_first_hop_mention_symlinked_out_of_the_repo_is_left_off(root, standards_docs, outside,
                                                                   capsys, seed):
    write(root, "CLAUDE.md", "# claude", "See `docs/agents/lnk.md` and `docs/agents/p.md`.")
    os.symlink(outside, str(root / "docs/agents/lnk.md"))

    assert printed(seed, root, capsys) == "Standards: CLAUDE.md, docs/agents/p.md\n"


def test_a_second_hop_mention_symlinked_out_of_the_repo_is_left_off(root, standards_docs, outside,
                                                                    capsys, seed):
    write(root, "CLAUDE.md", "# claude", "See `docs/agents/hop.md`.")
    write(root, "docs/agents/hop.md", "See `docs/agents/lnk.md`.")
    os.symlink(outside, str(root / "docs/agents/lnk.md"))

    assert printed(seed, root, capsys) == "Standards: CLAUDE.md, docs/agents/hop.md\n"


def test_a_mention_symlinked_to_a_file_inside_the_repo_is_still_listed(
        root, standards_docs, capsys, seed):
    write(root, "CLAUDE.md", "# claude", "See `docs/agents/hop.md`.")
    write(root, "docs/agents/hop.md", "See `docs/agents/inlnk.md`.")
    os.symlink("p.md", str(root / "docs/agents/inlnk.md"))

    assert printed(seed, root, capsys) == (
        "Standards: CLAUDE.md, docs/agents/hop.md, docs/agents/inlnk.md\n")


@pytest.mark.parametrize("links", [("CLAUDE.md",), ("AGENTS.md",), ("CONTRIBUTING.md",)])
def test_a_root_file_symlinked_out_of_the_repo_is_left_off(root, outside, capsys, links, seed):
    for name in links:
        os.symlink(outside, str(root / name))

    assert printed(seed, root, capsys) == "Standards: none\n"


def test_with_both_root_agent_files_symlinked_out_the_fallback_runs(root, standards_docs, outside,
                                                                    capsys, seed):
    os.symlink(outside, str(root / "CLAUDE.md"))
    os.symlink(outside, str(root / "AGENTS.md"))
    write(root, "CONTRIBUTING.md", "# contributing", "See `docs/agents/q.md`.")

    assert printed(seed, root, capsys) == "Standards: CONTRIBUTING.md, docs/agents/q.md\n"


# --- this repo, and an autopilot session ----------------------------------------


def test_the_plugin_root_s_own_declaration_resolves_to_its_three_entries(capsys, seed):
    assert printed(seed, PLUGIN_ROOT, capsys) == (
        "Standards: CONTRIBUTING.md#Develop, docs/agents/cli-conventions.md,"
        " docs/agents/coding-standards.md\n")


@pytest.mark.parametrize("text", ["Standards: `docs/agents/q.md`\n",
                                  "Standards: `docs/agents/gone.md`\n"], ids=["ok", "refused"])
def test_an_autopilot_session_resolves_as_a_plain_one(root, standards_docs, capsys, text, seed):
    write(root, "CONTRIBUTING.md", raw=text)

    assert standards(seed, root, capsys, AUTOPILOT) == standards(seed, root, capsys, CLAUDE)


def test_a_rejected_declaration_dies_naming_the_entry_with_nothing_on_stdout(
        root, standards_docs, capsys, seed):
    write(root, "CONTRIBUTING.md", "Standards: `docs/agents/q.md`, `docs/agents/gone.md`")

    assert standards(seed, root, capsys) == (
        1, "", "orch: Standards entry `docs/agents/gone.md` names a missing file\n")


@pytest.mark.parametrize("blocked", ["CONTRIBUTING.md", "docs/agents/q.md"],
                         ids=["root-file", "hop-1-document"])
def test_an_unreadable_standards_file_dies_naming_it_with_nothing_on_stdout(
        root, standards_docs, capsys, seed, monkeypatch, blocked):
    write(root, "CONTRIBUTING.md", "See `docs/agents/q.md`.")
    unreadable(monkeypatch, "%s/%s" % (root, blocked))

    assert standards(seed, root, capsys) == (
        1, "", "orch: could not read %s/%s\n" % (root, blocked))
