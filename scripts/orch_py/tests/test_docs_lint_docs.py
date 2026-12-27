"""The docs linter's rules over the plugin's own docs, orch.docs_lint.docs, in
process on tmp_path roots: every docs/<path>.md a skill or agent names exists
(#901), the driver loop lives once in docs/driver-loop.md (#901), every doc
under docs/ is in CONTRIBUTING.md's Layout map (#1008), and CLAUDE.md's Testing
section names a Full verification (#1980). Each test asserts only what a rule
returns."""
from __future__ import annotations

import pytest
from conftest import unreadable, write
from orch.docs_lint.docs import (scan_docs_paths, scan_driver_loop, scan_layout_map,
                                 scan_repo_verification)


# --- docs/ paths resolve (#901) -----------------------------------------------

def test_each_missing_docs_file_is_flagged_and_existing_or_other_roots_docs_are_spared(tmp_path):
    write(tmp_path, "docs/here.md")
    write(tmp_path, "docs/adr/0001-x.md")
    write(tmp_path, "skills/orch-a/SKILL.md", "See `docs/gone.md`.")
    write(tmp_path, "agents/a.md", "Read docs/adr/0002-gone.md.",
          "Read ${CLAUDE_PLUGIN_ROOT}/docs/rooted-gone.md.",
          "Read `<plugin root>/docs/placeholder-gone.md`.")
    write(tmp_path, "agents/b.md", "See `docs/here.md` and docs/adr/0001-x.md.",
          "ADRs live in `docs/adr/`.", "Write `docs/adr/<file>.md`.",
          "Not ours: some/docs/gone.md.")

    assert scan_docs_paths(str(tmp_path)) == [
        "agents/a.md:1: names missing docs/adr/0002-gone.md",
        "agents/a.md:2: names missing docs/rooted-gone.md",
        "agents/a.md:3: names missing docs/placeholder-gone.md",
        "skills/orch-a/SKILL.md:1: names missing docs/gone.md"]


def test_each_naming_on_one_line_is_its_own_finding(tmp_path):
    write(tmp_path, "skills/orch-a/SKILL.md", "Read docs/one.md, then (docs/two.md).")

    assert scan_docs_paths(str(tmp_path)) == [
        "skills/orch-a/SKILL.md:1: names missing docs/one.md",
        "skills/orch-a/SKILL.md:1: names missing docs/two.md"]


def test_a_root_with_no_skills_or_agents_is_spared(tmp_path):
    write(tmp_path, "docs/a.md", "See docs/gone.md.")

    assert scan_docs_paths(str(tmp_path)) == []


def test_an_unreadable_file_is_reported_and_the_files_after_it_are_still_checked(
        tmp_path, monkeypatch):
    write(tmp_path, "skills/orch-a/SKILL.md", "See `docs/gone-a.md`.")
    write(tmp_path, "skills/orch-b/SKILL.md", "See `docs/gone-b.md`.")
    unreadable(monkeypatch, str(tmp_path / "skills/orch-a/SKILL.md"))

    assert scan_docs_paths(str(tmp_path)) == [
        "skills/orch-a/SKILL.md: could not be read, so its docs/ paths is unchecked",
        "skills/orch-b/SKILL.md:1: names missing docs/gone-b.md"]


def test_a_file_holding_a_nul_byte_names_no_docs_path(tmp_path):
    write(tmp_path, "skills/orch-a/SKILL.md", "See `docs/gone-a.md`.", "\0")
    write(tmp_path, "skills/orch-b/SKILL.md", "See `docs/gone-b.md`.")

    assert scan_docs_paths(str(tmp_path)) == [
        "skills/orch-b/SKILL.md:1: names missing docs/gone-b.md"]


def test_an_empty_file_names_no_docs_path(tmp_path):
    write(tmp_path, "skills/orch-a/SKILL.md", raw="")
    write(tmp_path, "skills/orch-b/SKILL.md", "See `docs/gone-b.md`.")

    assert scan_docs_paths(str(tmp_path)) == [
        "skills/orch-b/SKILL.md:1: names missing docs/gone-b.md"]


# --- one driver loop (#901) ---------------------------------------------------

def test_a_loop_step_label_outside_the_doc_and_one_missing_from_it_are_flagged(tmp_path):
    write(tmp_path, "docs/driver-loop.md", "# Doc", "", "- **a. Entry check.** List.",
          "- **b. Pick the path.** Read.")
    write(tmp_path, "skills/orch-a/SKILL.md", "# A", "", "- **c. Fill the free slots.** Keep.")
    write(tmp_path, "skills/orch-b/SKILL.md", "# B", "",
          "Run the driver loop in `docs/driver-loop.md`: loop step a, the entry check.")

    assert scan_driver_loop(str(tmp_path)) == [
        "docs/driver-loop.md: missing loop step label **c. Fill the free slots.**",
        "skills/orch-a/SKILL.md:3: driver loop step label outside docs/driver-loop.md",
        "docs/driver-loop.md: missing loop step label **d. As each report returns**",
        "docs/driver-loop.md: missing loop step label **e. On a merge conflict**",
        "docs/driver-loop.md: missing loop step label **f. Verify the combined branch**"]


def test_a_root_whose_doc_holds_every_label_and_whose_skills_point_at_it_is_spared(tmp_path):
    write(tmp_path, "docs/driver-loop.md", "# Doc", "", "- **a. Entry check.**",
          "- **b. Pick the path.**", "- **c. Fill the free slots.**",
          "- **d. As each report returns**", "- **e. On a merge conflict**",
          "- **f. Verify the combined branch**")
    write(tmp_path, "agents/orch-b.md", "Run the driver loop in `docs/driver-loop.md`.")

    assert scan_driver_loop(str(tmp_path)) == []


def test_an_unreadable_file_is_reported_before_the_label_groups(tmp_path, monkeypatch):
    write(tmp_path, "docs/driver-loop.md", "# Doc", "", "- **a. Entry check.**",
          "- **b. Pick the path.**", "- **d. As each report returns**",
          "- **e. On a merge conflict**", "- **f. Verify the combined branch**")
    write(tmp_path, "skills/orch-a/SKILL.md", "# A", "", "- **c. Fill the free slots.** Keep.")
    write(tmp_path, "skills/orch-b/SKILL.md", "# B", "", "- **a. Entry check.** List.")
    unreadable(monkeypatch, str(tmp_path / "skills/orch-b/SKILL.md"))

    assert scan_driver_loop(str(tmp_path)) == [
        "skills/orch-b/SKILL.md: could not be read, so its driver loop step labels is unchecked",
        "docs/driver-loop.md: missing loop step label **c. Fill the free slots.**",
        "skills/orch-a/SKILL.md:3: driver loop step label outside docs/driver-loop.md"]


@pytest.mark.parametrize("lineless", [
    "- **a. Entry check.** List.\n\0\n", "",
], ids=["a NUL byte beside a label", "empty"])
def test_a_file_grep_prints_no_line_of_draws_no_driver_loop_line(tmp_path, lineless):
    write(tmp_path, "docs/driver-loop.md", "- **a. Entry check.**", "- **b. Pick the path.**",
          "- **c. Fill the free slots.**", "- **d. As each report returns**",
          "- **e. On a merge conflict**", "- **f. Verify the combined branch**")
    write(tmp_path, "skills/orch-a/SKILL.md", raw=lineless)
    write(tmp_path, "skills/orch-b/SKILL.md", "- **a. Entry check.** List.")

    assert scan_driver_loop(str(tmp_path)) == [
        "skills/orch-b/SKILL.md:1: driver loop step label outside docs/driver-loop.md"]


def test_a_missing_doc_draws_one_line_first_and_labels_outside_it_are_still_flagged(
        tmp_path, monkeypatch):
    write(tmp_path, "skills/orch-a/SKILL.md", "- **a. Entry check.** List.")
    write(tmp_path, "skills/orch-b/SKILL.md", "Unread.")
    unreadable(monkeypatch, str(tmp_path / "skills/orch-b/SKILL.md"))

    assert scan_driver_loop(str(tmp_path)) == [
        "docs/driver-loop.md: missing",
        "skills/orch-b/SKILL.md: could not be read, so its driver loop step labels is unchecked",
        "skills/orch-a/SKILL.md:1: driver loop step label outside docs/driver-loop.md"]


def test_an_unreadable_doc_draws_one_line_first_and_labels_outside_it_are_still_flagged(
        tmp_path, monkeypatch):
    write(tmp_path, "docs/driver-loop.md", "# Doc")
    write(tmp_path, "skills/orch-a/SKILL.md", "- **a. Entry check.** List.")
    write(tmp_path, "skills/orch-b/SKILL.md", "Unread.")
    unreadable(monkeypatch, str(tmp_path / "docs/driver-loop.md"),
               str(tmp_path / "skills/orch-b/SKILL.md"))

    assert scan_driver_loop(str(tmp_path)) == [
        "docs/driver-loop.md: could not be read, so its driver loop step labels is unchecked",
        "skills/orch-b/SKILL.md: could not be read, so its driver loop step labels is unchecked",
        "skills/orch-a/SKILL.md:1: driver loop step label outside docs/driver-loop.md"]


def test_a_doc_holding_a_nul_byte_is_judged_on_its_labels(tmp_path):
    write(tmp_path, "docs/driver-loop.md", "- **a. Entry check.**", "- **b. Pick the path.**",
          "- **c. Fill the free slots.**", "- **d. As each report returns**",
          "- **e. On a merge conflict**", "\0")

    assert scan_driver_loop(str(tmp_path)) == [
        "docs/driver-loop.md: missing loop step label **f. Verify the combined branch**"]


# --- docs/ in the Layout map (#1008) ------------------------------------------

def test_unlisted_docs_files_and_directories_are_flagged_and_listed_ones_spared(tmp_path):
    for doc in ("listed.md", "gone.md", "unlisted/a.md", "partly/a.md", "partly/b.md",
                "whole/a.md", "whole/b.md", "bydir/a.md"):
        write(tmp_path, "docs/" + doc)
    write(tmp_path, "CONTRIBUTING.md", "# C", "", "## Layout", "", "```",
          "docs/listed.md      a doc", "docs/partly/a.md    one of two",
          "docs/whole/a.md     one", "docs/whole/b.md     two", "docs/bydir/         a dir",
          "```", "", "Prose naming docs/gone.md outside the block.", "", "## Next", "", "```",
          "docs/unlisted/", "```")

    assert scan_layout_map(str(tmp_path)) == [
        "CONTRIBUTING.md: the Layout map does not list docs/gone.md",
        "CONTRIBUTING.md: the Layout map does not list docs/partly/"
        " (unlisted: docs/partly/b.md)",
        "CONTRIBUTING.md: the Layout map does not list docs/unlisted/"]


def test_a_directory_with_unlisted_nested_files_names_each_of_them(tmp_path):
    for doc in ("deep/a.md", "deep/sub/b.md", "deep/sub/c.md"):
        write(tmp_path, "docs/" + doc)
    write(tmp_path, "CONTRIBUTING.md", "## Layout", "", "  ```", "  docs/deep/a.md  one", "  ```")

    assert scan_layout_map(str(tmp_path)) == [
        "CONTRIBUTING.md: the Layout map does not list docs/deep/"
        " (unlisted: docs/deep/sub/b.md docs/deep/sub/c.md)"]


def test_a_root_with_no_docs_directory_is_spared(tmp_path):
    write(tmp_path, "CONTRIBUTING.md", "# C")

    assert scan_layout_map(str(tmp_path)) == []


def test_a_missing_contributing_file_draws_its_missing_line_alone(tmp_path):
    write(tmp_path, "docs/a.md")

    assert scan_layout_map(str(tmp_path)) == ["CONTRIBUTING.md: missing"]


def test_an_unreadable_contributing_file_draws_its_unread_line_alone(tmp_path, monkeypatch):
    write(tmp_path, "docs/a.md")
    write(tmp_path, "CONTRIBUTING.md", "# C")
    unreadable(monkeypatch, str(tmp_path / "CONTRIBUTING.md"))

    assert scan_layout_map(str(tmp_path)) == [
        "CONTRIBUTING.md: could not be read, so its Layout map is unchecked"]


def test_a_missing_contributing_file_is_spared_with_no_docs_directory(tmp_path):
    assert scan_layout_map(str(tmp_path)) == []


# --- this repo's verification commands (#1980) --------------------------------

NO_FULL = "CLAUDE.md: the ## Testing section has no 'Full verification: <command>' line"
BARE = "CLAUDE.md: a 'Branch verification:' line has no command"
OUTSIDE = "CLAUDE.md: a 'Branch verification:' line is outside the ## Testing section"


@pytest.mark.parametrize("lines", [
    ("Ticket verification: a.sh", "Branch verification: a.sh"),
    ("## Next", "", "Full verification: b.sh"),
    ("Full verification:",),
], ids=["no Full", "the line outside the section", "a bare Full line"])
def test_a_testing_section_lacking_the_full_verification_line_is_flagged(tmp_path, lines):
    write(tmp_path, "CLAUDE.md", "# C", "", "## Testing", "", *lines)

    assert scan_repo_verification(str(tmp_path)) == [NO_FULL]


def test_a_testing_section_naming_only_the_full_verification_is_spared(tmp_path):
    write(tmp_path, "CLAUDE.md", "# C", "", "## Testing", "", "Full verification: b.sh", "",
          "## Next")

    assert scan_repo_verification(str(tmp_path)) == []


def test_a_claude_md_with_no_testing_section_still_flags_its_branch_lines(tmp_path):
    write(tmp_path, "CLAUDE.md", "# C", "", "Branch verification:", "Branch verification: c.sh")

    assert scan_repo_verification(str(tmp_path)) == [
        "CLAUDE.md: has no ## Testing section", BARE, OUTSIDE]


def test_extra_branch_lines_yield_each_fault_line_once(tmp_path):
    write(tmp_path, "CLAUDE.md", "# C", "", "## Testing", "", "Ticket verification: a.sh",
          "Branch verification: a.sh", "Branch verification:", "Full verification: b.sh", "",
          "## Next", "", "Branch verification: c.sh", "Branch verification:")

    assert scan_repo_verification(str(tmp_path)) == [BARE, OUTSIDE]


def test_a_root_with_no_claude_md_is_flagged_for_the_missing_file(tmp_path):
    assert scan_repo_verification(str(tmp_path)) == ["CLAUDE.md: missing"]


def test_an_empty_claude_md_is_flagged_for_its_missing_section(tmp_path):
    write(tmp_path, "CLAUDE.md", raw="")

    assert scan_repo_verification(str(tmp_path)) == ["CLAUDE.md: has no ## Testing section"]


def test_an_unreadable_claude_md_draws_its_unread_line_alone(tmp_path, monkeypatch):
    write(tmp_path, "CLAUDE.md", "Branch verification:")
    unreadable(monkeypatch, str(tmp_path / "CLAUDE.md"))

    assert scan_repo_verification(str(tmp_path)) == [
        "CLAUDE.md: could not be read, so its verification lines is unchecked"]
