"""The docs linter's shared readers, orch.docs_lint.markdown, in process on
tmp_path files: the Markdown section reader and its first-block form, the
numbered-step reader, the skill listers, the files-present reader and the whitespace-flattening
helper, each reading a file as awk, grep, sed and tr read one. The markdown
section reader's self-tests live here."""
from __future__ import annotations

import re

import pytest

from conftest import write
from orch.common import file_lines, read_cache
from orch.docs_lint.markdown import (file_text, files_present, flat_text, lint_cache,
                                     matching_lines, md_section, md_section_first_block,
                                     skill_entry_files, skill_top_files, step_section,
                                     text_lines)

DOC = ("# Doc", "", "## Brief  ", "", "Body.", "", "### Detail", "", "Deeper.", "",
       "## Next", "", "Other.", "", "## Empty", "# Top")


@pytest.fixture
def doc(tmp_path):
    """The lines of a doc with a padded ## Brief heading holding a deeper
    subheading, a ## Next, and a ## Empty ended at once by a # Top."""
    return file_lines(str(write(tmp_path, "doc.md", *DOC)))


def test_md_section_gives_the_body_up_to_the_next_same_level_heading_deeper_subheadings_kept(doc):
    assert md_section(doc, "## Brief") == ["", "Body.", "", "### Detail", "", "Deeper.", ""]


def test_md_section_stops_at_a_higher_level_heading_an_empty_section_present(doc):
    assert md_section(doc, "## Empty") == []


def test_md_section_tells_a_missing_heading_from_an_empty_section(doc):
    assert md_section(doc, "## Missing") is None


def test_md_section_matches_the_heading_line_exactly_never_a_prefix(doc):
    assert md_section(doc, "## Brie") is None


@pytest.mark.parametrize("fenced_line", ["# x", "## Filed"], ids=["a bash comment", "a template"])
def test_md_section_keeps_a_fenced_heading_shaped_line_in_its_body_never_ending_there(
        tmp_path, fenced_line):
    lines = file_lines(str(write(tmp_path, "doc.md", "## Usage", "", "```bash", fenced_line,
                                 "```", "", "After.", "", "## Next")))

    assert md_section(lines, "## Usage") == ["", "```bash", fenced_line, "```", "", "After.", ""]


def test_md_section_of_a_heading_present_only_inside_a_fence_is_missing(tmp_path):
    lines = file_lines(str(write(tmp_path, "doc.md", "# Doc", "", "```markdown", "## Filed",
                                 "", "Template.", "```", "", "## Next")))

    assert md_section(lines, "## Filed") is None


def test_step_section_skips_a_fenced_step_heading_and_reads_the_real_one(tmp_path):
    path = write(tmp_path, "skill.md", "# S", "", "```markdown", "## 2. Hunt", "Fenced.", "```",
                 "", "## 4. Hunt", "", "Real.", "", "## 5. Rank")

    assert step_section(str(path), "Hunt") == " Real. "


def test_md_section_first_block_gives_the_first_fenced_block_its_indent_stripped(tmp_path):
    lines = file_lines(str(write(tmp_path, "doc.md", "# R", "", "## Review pass", "",
                                 "3. Start them:", "", "   ```", "   Base SHA: <base SHA>",
                                 "     Iteration: <NN>", "   ```", "", "```", "Second.", "```",
                                 "", "## Next", "", "```", "Elsewhere.", "```")))

    assert md_section_first_block(lines, "## Review pass") == [
        "Base SHA: <base SHA>", "Iteration: <NN>"]


def test_md_section_first_block_of_a_four_backtick_fence_keeps_a_three_backtick_line_inside(
        tmp_path):
    lines = file_lines(str(write(tmp_path, "doc.md", "## Brief", "", "````markdown", "Quoted:",
                                 "```", "inner", "```", "````", "", "```", "Second.", "```")))

    assert md_section_first_block(lines, "## Brief") == ["Quoted:", "```", "inner", "```"]


def test_md_section_first_block_reads_a_tilde_fence_as_a_block(tmp_path):
    lines = file_lines(str(write(tmp_path, "doc.md", "## Brief", "", "~~~", "Tilde.", "~~~",
                                 "", "```", "Second.", "```")))

    assert md_section_first_block(lines, "## Brief") == ["Tilde."]


def test_md_section_first_block_of_a_section_whose_only_fence_is_indented_four_spaces_is_empty(
        tmp_path):
    lines = file_lines(str(write(tmp_path, "doc.md", "## Brief", "", "    ```", "    Code.",
                                 "    ```")))

    assert md_section_first_block(lines, "## Brief") == []


def test_md_section_first_block_of_a_section_with_no_fence_or_no_heading_is_empty(doc):
    assert (md_section_first_block(doc, "## Brief"),
            md_section_first_block(doc, "## Missing")) == ([], [])


def test_skill_top_files_lists_every_md_file_directly_in_a_skill_directory_in_byte_order(
        tmp_path):
    for name in ("skills/orch-review/SKILL.md", "skills/orch-review/triage.md",
                 "skills/orch-review-pass/SKILL.md", "skills/orch-flow/phase-spec.md",
                 "skills/orch-flow/SKILL.md", "skills/orch-flow/deeper/nested.md",
                 "skills/orch-flow/notes.txt", "skills/orch-flow/.hidden.md", "skills/top.md"):
        write(tmp_path, name, "x")
    (tmp_path / "skills/orch-flow/folder.md").mkdir()

    assert [path[len(str(tmp_path)) + 1:] for path in skill_top_files(str(tmp_path))] == [
        "skills/orch-flow/SKILL.md", "skills/orch-flow/phase-spec.md",
        "skills/orch-review-pass/SKILL.md", "skills/orch-review/SKILL.md",
        "skills/orch-review/triage.md"]


def test_skill_top_files_of_a_root_with_no_skills_is_empty(tmp_path):
    assert skill_top_files(str(tmp_path)) == []


def test_skill_entry_files_lists_only_each_skill_directory_s_skill_md_file_in_byte_order(
        tmp_path):
    for name in ("skills/orch-review/SKILL.md", "skills/orch-review/triage.md",
                 "skills/orch-review-pass/SKILL.md", "skills/orch-flow/SKILL.md",
                 "skills/orch-flow/phase-spec.md", "skills/orch-flow/deeper/SKILL.md",
                 "skills/SKILL.md"):
        write(tmp_path, name, "x")
    (tmp_path / "skills/orch-folder/SKILL.md").mkdir(parents=True)

    assert [path[len(str(tmp_path)) + 1:] for path in skill_entry_files(str(tmp_path))] == [
        "skills/orch-flow/SKILL.md", "skills/orch-review-pass/SKILL.md",
        "skills/orch-review/SKILL.md"]


def test_files_present_names_each_missing_path_and_keeps_the_present_ones_in_order(tmp_path):
    write(tmp_path, "skills/b/SKILL.md", "x")
    write(tmp_path, "skills/a/SKILL.md", "x")
    (tmp_path / "skills/c/SKILL.md").mkdir(parents=True)

    assert files_present(str(tmp_path), ["skills/b/SKILL.md", "skills/c/SKILL.md",
                                         "skills/a/SKILL.md", "skills/d/SKILL.md"]) == (
        ["skills/c/SKILL.md: missing", "skills/d/SKILL.md: missing"],
        ["skills/b/SKILL.md", "skills/a/SKILL.md"])


def test_flat_text_collapses_each_space_tab_and_newline_run_to_one_space_keeping_other_whitespace(
        tmp_path):
    path = write(tmp_path, "doc.md", raw="  Run `audit\n\t begin`\r\n\nthen\fstop.\n")

    assert flat_text(file_text(str(path))) == " Run `audit begin`\r then\fstop. "


def test_flat_text_of_a_missing_file_is_empty(tmp_path):
    assert flat_text(file_text(str(tmp_path / "absent.md"))) == ""


# matching_lines skips a file its pattern does not search as a whole text,
# before it reads the file a line at a time. Each of these patterns matches a
# line read alone and would miss it in the whole text, so the skip must stand
# aside for it.
@pytest.mark.parametrize("pattern, numbers", [
    (re.compile(r"\Asecond"), [2]),
    (re.compile(r"first\Z"), [1]),
    (re.compile(r"first(?![^a-z])"), [1]),
    (re.compile(r"(?<![^a-z])second"), [2]),
    (re.compile(r"first(?!.*second)", re.DOTALL), [1]),
    (re.compile("^second$"), [2]),
    (re.compile(r"first\s+second"), []),
], ids=["text-start", "text-end", "negative-lookahead", "negative-lookbehind", "dotall",
        "line-anchors", "no-line-holds-it"])
def test_matching_lines_reads_each_line_alone_whatever_the_pattern_holds(tmp_path, pattern,
                                                                        numbers):
    write(tmp_path, "a.md", "first", "second")

    found = [matching_lines(str(tmp_path), ["a.md"], pattern, needles=needles)
             for needles in ((), ("first", "second"))]

    assert [[number for _, number, _ in lines] for lines in found] == [numbers, numbers]


def test_matching_lines_given_needles_skips_a_file_and_a_line_holding_none(tmp_path):
    write(tmp_path, "a.md", "orch-plan", "plan")
    write(tmp_path, "b.md", "plan")

    assert list(matching_lines(str(tmp_path), ["a.md", "b.md"], re.compile("plan"),
                               needles=("orch-plan",))) == [("a.md", 1, "orch-plan")]


def test_a_lint_run_s_caches_hold_a_file_s_first_read_and_end_with_the_run(tmp_path):
    path = write(tmp_path, "a.md", "one")

    with read_cache(), lint_cache():
        first = (file_lines(str(path)), text_lines(str(path)))
        first[0].append("the caller's own copy")
        path.write_text("two\n")
        again = (file_lines(str(path)), text_lines(str(path)))

    assert (first[1], again, file_lines(str(path)), text_lines(str(path))) == (
        ["one"], (["one"], ["one"]), ["two"], ["two"])
