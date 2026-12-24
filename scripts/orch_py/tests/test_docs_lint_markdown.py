"""The docs linter's shared readers, orch.docs_lint.markdown, in process on
tmp_path files: the Markdown section reader and its first-block form, the
numbered-step reader, the skill listers, the files-present reader and the
whitespace-flattening helper, each reading a file as awk, grep, sed and tr read
one, and the grep line reader and grep -n matcher telling a file that exists but
cannot be read apart from one grep prints no line of. Then the run cache they
share with the readable-lines reader and the glob, tree and walk listers: a
first read or listing, an unreadable file's None included, held as each
caller's own copy until the run ends, and a nested run starting empty. The
markdown section reader's self-tests live here."""
from __future__ import annotations

import contextlib
import os
import re

import pytest

from conftest import unreadable, write
from orch.common import file_lines, run_cache
from orch.docs_lint.markdown import (file_text, files_present, flat_text, matching_lines,
                                     md_section, md_section_first_block, readable_lines,
                                     skill_entry_files, skill_top_files, sorted_glob, step_section,
                                     text_lines, tree_files, walked_files)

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


# matching_lines skips a file its pattern does not search as a whole text,
# before it reads the file a line at a time. Each of these patterns matches a
# line read alone and would miss it in the whole text, so the skip must stand
# aside for it.
@pytest.mark.parametrize("pattern, numbers", [
    (re.compile(r"\Asecond"), [2]),
    (re.compile(r"first(?![^a-z])"), [1]),
    (re.compile(r"first\s+second"), []),
], ids=["text-start", "negative-lookahead", "no-line-holds-it"])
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

    with run_cache():
        first = (file_lines(str(path)), text_lines(str(path)))
        first[0].append("the caller's own copy")
        path.write_text("two\n")
        again = (file_lines(str(path)), text_lines(str(path)))

    assert (first[1], again, file_lines(str(path)), text_lines(str(path))) == (
        ["one"], (["one"], ["one"]), ["two"], ["two"])


@pytest.fixture
def grep_files(tmp_path, monkeypatch):
    """A root holding, in path order, a file holding a NUL byte, an empty
    file, a file that exists but cannot be read, a path missing from disk, a
    dangling symbolic link and a readable file, each but the empty file
    holding the line "hit" where it has text: the root and the paths."""
    write(tmp_path, "binary.md", raw="hit\0\n")
    write(tmp_path, "empty.md", raw="")
    write(tmp_path, "unread.md", "hit")
    (tmp_path / "dangling.md").symlink_to(tmp_path / "nowhere.md")
    write(tmp_path, "readable.md", "hit")
    unreadable(monkeypatch, str(tmp_path / "unread.md"))
    return str(tmp_path), ["binary.md", "empty.md", "unread.md", "missing.md", "dangling.md",
                           "readable.md"]


def test_text_lines_gives_none_for_an_unreadable_file_and_no_lines_for_one_grep_prints_none_of(
        grep_files):
    root, paths = grep_files

    assert [text_lines(root + "/" + path) for path in paths] == [
        [], [], None, [], [], ["hit"]]


@pytest.mark.parametrize("pattern, needles", [
    (re.compile("hit"), ("hit",)),
    (re.compile("hit"), ()),
    (re.compile(r"\Ahit"), ()),
], ids=["needles", "whole-file-precheck", "no-precheck"])
def test_matching_lines_yields_the_unreadable_item_at_its_place_and_nothing_for_unprinted_files(
        grep_files, pattern, needles):
    root, paths = grep_files

    assert list(matching_lines(root, paths, pattern, needles=needles)) == [
        ("unread.md", 0, None), ("readable.md", 1, "hit")]


@pytest.mark.parametrize("pattern, needles", [
    (re.compile("hit"), ("hit",)),
    (re.compile("hit"), ()),
    (re.compile(r"\Ahit"), ()),
], ids=["needles", "whole-file-precheck", "no-precheck"])
def test_matching_lines_reads_each_file_once_so_a_later_failed_read_loses_no_line(
        tmp_path, monkeypatch, pattern, needles):
    write(tmp_path, "a.md", "hit", "miss")
    texts = iter(["hit\nmiss\n"])
    monkeypatch.setattr("orch.docs_lint.markdown.read_raw", lambda path: next(texts, None))

    assert list(matching_lines(str(tmp_path), ["a.md"], pattern, needles=needles)) == [
        ("a.md", 1, "hit")]


def test_a_lint_run_s_caches_give_an_unreadable_file_and_a_binary_or_empty_one_the_same_answer_twice(
        grep_files):
    root, _ = grep_files
    paths = ["unread.md", "binary.md", "empty.md"]

    with run_cache():
        first = ([text_lines(root + "/" + path) for path in paths],
                 list(matching_lines(root, paths, re.compile("hit"), needles=("hit",))))
        again = ([text_lines(root + "/" + path) for path in paths],
                 list(matching_lines(root, paths, re.compile("hit"), needles=("hit",))))

    assert first == again == ([None, [], []], [("unread.md", 0, None)])


@pytest.mark.parametrize("raises", [False, True], ids=["inner-ends", "inner-raises"])
def test_a_nested_run_cache_starts_empty_and_gives_the_outer_one_back_when_it_ends(
        tmp_path, raises):
    path = write(tmp_path, "a.md", "one")
    leaving = pytest.raises(RuntimeError) if raises else contextlib.nullcontext()

    with run_cache():
        text_lines(str(path))
        path.write_text("two\n")
        with leaving, run_cache():
            inner = text_lines(str(path))
            if raises:
                raise RuntimeError("the inner run broke")
        outer = text_lines(str(path))

    assert (inner, outer, text_lines(str(path))) == (["two"], ["one"], ["two"])


def test_text_lines_hands_each_caller_in_a_run_its_own_copy(tmp_path):
    path = write(tmp_path, "a.md", "one")

    with run_cache():
        text_lines(str(path)).append("the caller's own line")
        again = text_lines(str(path))

    assert again == ["one"]


def test_an_unreadable_file_stays_unreadable_for_the_run_though_it_becomes_readable(
        tmp_path, monkeypatch):
    path = write(tmp_path, "a.md", "hit")
    blocked = unreadable(monkeypatch, str(path))

    def answers():
        return (text_lines(str(path)),
                list(matching_lines(str(tmp_path), ["a.md"], re.compile("hit"))))

    with run_cache():
        first = answers()
        blocked.clear()
        again = answers()

    assert first == again == (None, [("a.md", 0, None)])
    assert answers() == (["hit"], [("a.md", 1, "hit")])


def test_readable_lines_holds_a_file_s_first_read_until_the_run_ends(tmp_path):
    path = write(tmp_path, "a.md", "one")

    with run_cache():
        first = readable_lines(str(path))
        path.write_text("two\n")
        again = readable_lines(str(path))

    assert (first, again, readable_lines(str(path))) == (["one"], ["one"], ["two"])


def base_names(paths):
    """The base name of each of <paths>, in their order."""
    return [os.path.basename(path) for path in paths]


@pytest.mark.parametrize("lister, args", [
    (sorted_glob, ("docs/*.md",)),
    (tree_files, (("docs",), ".md")),
    (walked_files, ("docs",)),
], ids=["sorted_glob", "tree_files", "walked_files"])
def test_a_lister_holds_its_first_listing_as_its_own_copy_until_the_run_ends(
        tmp_path, lister, args):
    write(tmp_path, "docs/a.md", "x")

    with run_cache():
        first = lister(str(tmp_path), *args)
        first.append("the caller's own path")
        write(tmp_path, "docs/b.md", "x")
        again = lister(str(tmp_path), *args)

    assert base_names(again) == ["a.md"]
    assert base_names(lister(str(tmp_path), *args)) == ["a.md", "b.md"]


@pytest.fixture
def two_trees(tmp_path):
    """A folder holding two roots: one, with a Markdown file, a symbolic link
    to it and a text file in docs/ and a Markdown file in skills/; and two,
    with one Markdown file in docs/."""
    write(tmp_path, "one/docs/a.md", "x")
    (tmp_path / "one/docs/link.md").symlink_to(tmp_path / "one/docs/a.md")
    write(tmp_path, "one/docs/b.txt", "x")
    write(tmp_path, "one/skills/c.md", "x")
    write(tmp_path, "two/docs/d.md", "x")
    return tmp_path


# Each case is two calls differing in the one argument its id names, the root
# first in each, and the base names each call lists.
@pytest.mark.parametrize("lister, calls, listed", [
    (sorted_glob, [("one", "docs/*.md"), ("two", "docs/*.md")], [["a.md", "link.md"], ["d.md"]]),
    (sorted_glob, [("one", "docs/*.md"), ("one", "skills/*.md")],
     [["a.md", "link.md"], ["c.md"]]),
    (tree_files, [("one", ("docs",), ".md", True), ("two", ("docs",), ".md", True)],
     [["a.md", "link.md"], ["d.md"]]),
    (tree_files, [("one", ("docs",), ".md", True), ("one", ("skills",), ".md", True)],
     [["a.md", "link.md"], ["c.md"]]),
    (tree_files, [("one", ("docs",), ".md", True), ("one", ("docs",), ".txt", True)],
     [["a.md", "link.md"], ["b.txt"]]),
    (tree_files, [("one", ("docs",), ".md", True), ("one", ("docs",), ".md", False)],
     [["a.md", "link.md"], ["a.md"]]),
    (walked_files, [("one", "docs"), ("two", "docs")], [["a.md", "b.txt"], ["d.md"]]),
    (walked_files, [("one", "docs"), ("one", "skills")], [["a.md", "b.txt"], ["c.md"]]),
], ids=["sorted_glob-root", "sorted_glob-pattern", "tree_files-root", "tree_files-places",
        "tree_files-suffix", "tree_files-links", "walked_files-root", "walked_files-path"])
def test_two_calls_of_a_lister_in_a_run_that_differ_in_one_argument_each_get_their_own_answer(
        two_trees, lister, calls, listed):
    with run_cache():
        found = [base_names(lister(str(two_trees / root), *args)) for root, *args in calls]

    assert found == listed
