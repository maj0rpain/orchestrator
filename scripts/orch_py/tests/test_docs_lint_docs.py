"""The docs linter's rules over the plugin's own docs, orch.docs_lint.docs, in
process on tmp_path roots: every docs/<path>.md a skill or agent names exists
(#901), the driver loop lives once in docs/driver-loop.md (#901), every doc
under docs/ is in CONTRIBUTING.md's Layout map (#1008), and CLAUDE.md's Testing
section names a Full verification (#1980). Every
fixture self-test the bash rules held carries over; each test asserts only
what a rule returns, or what a run of their registry checks prints and exits
with."""
from __future__ import annotations

import pytest
from conftest import answered, lint_section, write
from orch import docs_lint
from orch.docs_lint import docs
from orch.docs_lint.docs import (scan_docs_paths, scan_driver_loop, scan_layout_map,
                                 scan_repo_verification)


# --- docs/ paths resolve (#901) -----------------------------------------------

def docs_paths_root(tmp_path):
    """A root whose skill and agent name docs/ files, some missing: the
    findings scan_docs_paths returns for it."""
    write(tmp_path, "docs/here.md")
    write(tmp_path, "docs/adr/0001-x.md")
    write(tmp_path, "skills/orch-a/SKILL.md", "See `docs/gone.md`.")
    write(tmp_path, "agents/a.md", "Read docs/adr/0002-gone.md.",
          "Read ${CLAUDE_PLUGIN_ROOT}/docs/rooted-gone.md.",
          "Read `<plugin root>/docs/placeholder-gone.md`.")
    write(tmp_path, "agents/b.md", "See `docs/here.md` and docs/adr/0001-x.md.",
          "ADRs live in `docs/adr/`.", "Write `docs/adr/<file>.md`.",
          "Not ours: some/docs/gone.md.")
    return scan_docs_paths(str(tmp_path))


def test_each_missing_docs_file_a_skill_or_agent_names_is_flagged(tmp_path):
    assert docs_paths_root(tmp_path) == [
        "agents/a.md:1: names missing docs/adr/0002-gone.md",
        "agents/a.md:2: names missing docs/rooted-gone.md",
        "agents/a.md:3: names missing docs/placeholder-gone.md",
        "skills/orch-a/SKILL.md:1: names missing docs/gone.md"]


def test_existing_files_directories_placeholders_and_other_roots_docs_are_spared(tmp_path):
    assert not [line for line in docs_paths_root(tmp_path) if line.startswith("agents/b.md")]


def test_each_naming_on_one_line_is_its_own_finding(tmp_path):
    write(tmp_path, "skills/orch-a/SKILL.md", "Read docs/one.md, then (docs/two.md).")

    assert scan_docs_paths(str(tmp_path)) == [
        "skills/orch-a/SKILL.md:1: names missing docs/one.md",
        "skills/orch-a/SKILL.md:1: names missing docs/two.md"]


def test_a_root_with_no_skills_or_agents_is_spared(tmp_path):
    write(tmp_path, "docs/a.md", "See docs/gone.md.")

    assert scan_docs_paths(str(tmp_path)) == []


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


# --- this repo's verification commands (#1980) --------------------------------

NO_FULL = "CLAUDE.md: the ## Testing section has no 'Full verification: <command>' line"
BARE = "CLAUDE.md: a 'Branch verification:' line has no command"
OUTSIDE = "CLAUDE.md: a 'Branch verification:' line is outside the ## Testing section"


@pytest.mark.parametrize("lines", [
    ("Ticket verification: a.sh", "Branch verification: a.sh"),
    ("## Next", "", "Full verification: b.sh"),
    ("Full verification:",),
    ("Full verification:   ",),
    ("Full verification:\t",),
], ids=["no Full", "the line outside the section", "a bare Full line",
        "a Full line of spaces only", "a Full line of a tab only"])
def test_a_testing_section_lacking_the_full_verification_line_is_flagged(tmp_path, lines):
    write(tmp_path, "CLAUDE.md", "# C", "", "## Testing", "", *lines)

    assert scan_repo_verification(str(tmp_path)) == [NO_FULL]


def test_a_testing_section_naming_only_the_full_verification_is_spared(tmp_path):
    write(tmp_path, "CLAUDE.md", "# C", "", "## Testing", "", "Full verification: b.sh", "",
          "## Next")

    assert scan_repo_verification(str(tmp_path)) == []


@pytest.mark.parametrize("gap", ["", "\t", "  "], ids=["no space", "a tab", "two spaces"])
def test_verification_lines_naming_their_command_after_any_whitespace_are_spared(
        tmp_path, gap):
    write(tmp_path, "CLAUDE.md", "# C", "", "## Testing", "",
          "Branch verification:" + gap + "a.sh", "Full verification:" + gap + "b.sh")

    assert scan_repo_verification(str(tmp_path)) == []


def test_a_claude_md_with_no_testing_section_still_flags_its_branch_lines(tmp_path):
    write(tmp_path, "CLAUDE.md", "# C", "", "Branch verification:", "Branch verification: c.sh")

    assert scan_repo_verification(str(tmp_path)) == [
        "CLAUDE.md: has no ## Testing section", BARE, OUTSIDE]


def test_an_extra_bare_branch_line_beside_a_good_one_is_flagged(tmp_path):
    write(tmp_path, "CLAUDE.md", "# C", "", "## Testing", "", "Ticket verification: a.sh",
          "Branch verification: a.sh", "Branch verification:", "Full verification: b.sh")

    assert scan_repo_verification(str(tmp_path)) == [BARE]


def test_a_branch_line_of_spaces_only_beside_a_good_full_line_is_flagged(tmp_path):
    write(tmp_path, "CLAUDE.md", "# C", "", "## Testing", "", "Branch verification:   ",
          "Full verification: b.sh")

    assert scan_repo_verification(str(tmp_path)) == [BARE]


def test_extra_branch_lines_yield_each_fault_line_once(tmp_path):
    write(tmp_path, "CLAUDE.md", "# C", "", "## Testing", "", "Ticket verification: a.sh",
          "Branch verification: a.sh", "Branch verification:", "Full verification: b.sh", "",
          "## Next", "", "Branch verification: c.sh", "Branch verification:")

    assert scan_repo_verification(str(tmp_path)) == [BARE, OUTSIDE]


def test_a_root_with_no_claude_md_is_flagged_for_its_missing_section(tmp_path):
    assert scan_repo_verification(str(tmp_path)) == ["CLAUDE.md: has no ## Testing section"]


# --- the registry's checks ----------------------------------------------------

def test_the_registry_runs_each_rule_under_its_section_header(tmp_path, lint_env, capsys):
    write(tmp_path, "skills/orch-a/SKILL.md", "See docs/gone.md.")
    write(tmp_path, "docs/driver-loop.md", *docs.LOOP_LABELS)
    write(tmp_path, "CLAUDE.md", "# C", "", "## Testing", "", "Full verification: b.sh")
    write(tmp_path, "CONTRIBUTING.md", "## Layout", "", "```", "docs/driver-loop.md", "```")
    checks = lint_section("docs/ paths resolve (#901)", "one driver loop (#901)",
                          "docs/ in the Layout map (#1008)",
                          "orch-interview's Closing section (#1980)", of=docs)

    assert answered(capsys, docs_lint.main([], str(tmp_path), checks)) == (
        1, "\ndocs/ paths resolve (#901)\n"
           "  FAIL every docs/ file a skill or agent names exists\n"
           "     skills/orch-a/SKILL.md:1: names missing docs/gone.md\n"
           "\none driver loop (#901)\n"
           "  ok   the driver loop lives once, in docs/driver-loop.md\n"
           "\ndocs/ in the Layout map (#1008)\n"
           "  ok   every doc under docs/ is in CONTRIBUTING.md's Layout map\n"
           "\norch-interview's Closing section (#1980)\n"
           "  ok   CLAUDE.md's Testing section names a Full verification\n"
           "\n3 passed, 1 failed\n", "")
