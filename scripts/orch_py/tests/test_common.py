"""The primitives of orch.common no concept owns: so far a plain number's
canonical form, the unfenced-line reader, the move of named files aside into a folder, an integer as bash's test reads
one, the clean-tree refusal, on FakeGit's status answers, the two
runners that read a caught death as a status, the file writer the fake
stores share, the read that dies on a file that exists but cannot be
read, and the read that dies on a file that is missing or cannot be read."""
from __future__ import annotations

import sys

import pytest

from conftest import died_of, files_under, unreadable
from orch.common import (canonical_number, capture, file_write, int_as_test_reads,
                         move_files_aside, read_existing_or_die, read_or_die, read_raw,
                         read_text_or_die, require_clean_tree, rm_rf_or_raise, subshell, unfenced_lines)
from orch.git import FakeGit, GitFailure


# Each text and what `[ "$text" -eq ... ]` reads it as, None where test
# refuses it with "integer expected" - each answer checked against bash.
@pytest.mark.parametrize("text, value", [
    ("3", 3), (" 3", 3), ("\n3", 3), ("3 ", 3), ("3\t", 3), ("3\n", 3), ("3 \n\n", 3),
    ("3\v", 3), ("+3", 3), ("-0", 0), ("007", 7), ("", None), ("x", None), ("1_0", None),
    ("3x", None), ("٣", None),
])
def test_an_integer_reads_as_bash_s_test_reads_it(text, value):
    assert int_as_test_reads(text) == value


@pytest.mark.parametrize("text, canonical", [
    ("012", "12"), ("0", "0"), ("00", "0"), ("12", "12"),
])
def test_a_plain_number_s_canonical_form_drops_its_leading_zeros(text, canonical):
    assert canonical_number(text) == canonical


# Each input and the (line number, line) pairs read outside its fences.
@pytest.mark.parametrize("lines, unfenced", [
    (["a", "b"], [(1, "a"), (2, "b")]),
    (["a", "```sh", "# in", "```", "b"], [(1, "a"), (5, "b")]),
    (["# top", "```", "# never closed", "tail"], [(1, "# top")]),
    ([], []),
])
def test_unfenced_lines_numbers_from_1_and_drops_delimiters_and_fenced_lines(lines, unfenced):
    assert list(unfenced_lines(lines)) == unfenced


def test_the_named_files_that_exist_move_aside_into_the_folder_made_for_them(tmp_path):
    (tmp_path / "a").write_text("A")
    (tmp_path / "other").write_text("kept")

    move_files_aside(str(tmp_path), str(tmp_path / "aside"), "a file", ["a", "b"])

    assert files_under(tmp_path) == ["aside/a", "other"]
    assert (tmp_path / "aside" / "a").read_text() == "A"


def test_no_folder_is_made_when_none_of_the_named_files_exists(tmp_path):
    move_files_aside(str(tmp_path), str(tmp_path / "aside"), "a file", ["a", "b"])

    assert not (tmp_path / "aside").exists()


def test_a_folder_that_merely_exists_is_moved_into(tmp_path):
    (tmp_path / "aside").mkdir()
    (tmp_path / "aside" / "older").write_text("O")
    (tmp_path / "a").write_text("A")

    move_files_aside(str(tmp_path), str(tmp_path / "aside"), "a file", ["a"])

    assert files_under(tmp_path) == ["aside/a", "aside/older"]


def test_a_folder_already_holding_one_of_the_files_is_refused_before_any_move(
        tmp_path, capsys):
    (tmp_path / "aside").mkdir()
    (tmp_path / "aside" / "b").write_text("old b")
    (tmp_path / "a").write_text("A")
    (tmp_path / "b").write_text("B")

    assert died_of(capsys, lambda: move_files_aside(
        str(tmp_path), str(tmp_path / "aside"), "a retired handoff", ["a", "b"])) == (
        1, "", "orch: %s already holds a retired handoff - refusing to overwrite it\n"
        % (tmp_path / "aside"))
    assert files_under(tmp_path) == ["a", "aside/b", "b"]
    assert (tmp_path / "aside" / "b").read_text() == "old b"


# --- the clean-tree refusal -----------------------------------------------------

WT = "/repo/.orchestrator/worktrees/t5"
DIRTY = "ticket worktree %s is dirty - commit or discard its changes first" % WT


def status(answer):
    """A FakeGit whose status at WT is <answer>."""
    git = FakeGit()
    git.seed("status_at", WT, answer=answer)
    return git


def test_a_clean_tree_passes_the_clean_tree_check(capsys):
    require_clean_tree(status(""), WT, DIRTY)

    assert capsys.readouterr() == ("", "")


def test_a_dirty_tree_dies_with_the_caller_s_message(capsys):
    assert died_of(capsys, lambda: require_clean_tree(status("?? new.txt\n"), WT, DIRTY)) == (
        1, "", "orch: %s\n" % DIRTY)


def test_a_status_that_cannot_run_dies_naming_git_s_first_line_never_read_as_clean(capsys):
    failed = GitFailure(128, "fatal: not a git repository\nsecond\n")

    assert died_of(capsys, lambda: require_clean_tree(status(failed), WT, DIRTY)) == (
        1, "", "orch: git status failed - cannot check the working tree:"
        " fatal: not a git repository\n")


# --- the runners that catch a death ---------------------------------------------

def dies_with(code):
    """A call that writes a line to stderr, then dies with SystemExit(<code>)."""
    def call():
        sys.stderr.write("before the exit\n")
        raise SystemExit(code)
    return call


# Each runner's status for a call that died, read off what it returns.
RUNNERS = {
    "capture": lambda call: capture(call)[2],
    "subshell": subshell,
}


# Python's own process-exit rule: what `python3 -c 'raise SystemExit(<code>)'`
# exits with.
@pytest.mark.parametrize("runner", sorted(RUNNERS))
@pytest.mark.parametrize("code, status", [(None, 0), (3, 3), ("x", 1)])
def test_a_death_reads_as_the_status_the_process_would_exit_with_whichever_runner_catches_it(
        runner, code, status):
    assert RUNNERS[runner](dies_with(code)) == status


def test_capture_answers_none_on_a_death_with_the_stderr_written_before_it_byte_for_byte():
    assert capture(dies_with(3)) == (None, "before the exit\n", 3)


def test_capture_takes_no_stderr_for_a_string_exit_code():
    def call():
        raise SystemExit("x")

    assert capture(call) == (None, "", 1)


@pytest.mark.parametrize("answer, status", [(None, 0), (0, 0), (4, 4)])
def test_subshell_reads_a_returned_answer_as_its_status(answer, status):
    assert subshell(lambda: answer) == status


# --- the file writer ------------------------------------------------------------


def test_file_write_makes_a_missing_parent_directory(tmp_path):
    path = str(tmp_path / "made" / "deeper" / "file")

    file_write(path, "text\n")

    assert read_raw(path) == "text\n"


# "\udcff" is the lone surrogate surrogateescape decodes the non-UTF-8 byte
# 0xff to, so a byte read_raw read must write back as it was.
@pytest.mark.parametrize("text", ["café → 日本\n", "byte \udcff\n"])
def test_file_write_writes_text_that_read_raw_reads_back_unchanged(tmp_path, text):
    path = str(tmp_path / "file")

    file_write(path, text)

    assert read_raw(path) == text


def test_file_write_appends_when_asked(tmp_path):
    path = str(tmp_path / "file")
    file_write(path, "first\n")

    file_write(path, "second\n", append=True)

    assert read_raw(path) == "first\nsecond\n"


def test_file_write_raises_os_error_where_the_parent_is_a_file(tmp_path):
    (tmp_path / "parent").write_text("a file")

    with pytest.raises(OSError):
        file_write(str(tmp_path / "parent" / "file"), "text\n")


# --- the read that dies ---------------------------------------------------------


def test_read_or_die_dies_naming_a_file_that_exists_but_cannot_be_read(tmp_path, capsys,
                                                                     monkeypatch):
    path = tmp_path / "file"
    path.write_text("text\n")
    unreadable(monkeypatch, str(path))

    assert died_of(capsys, lambda: read_or_die(str(path))) == (
        1, "", "orch: could not read %s\n" % path)


def test_read_or_die_reads_a_missing_file_as_empty(tmp_path):
    assert read_or_die(str(tmp_path / "nowhere")) == ""


def test_read_existing_or_die_returns_an_existing_file_s_whole_text(tmp_path):
    path = tmp_path / "file"
    path.write_text("first\nsecond\n")

    assert read_existing_or_die(str(path)) == "first\nsecond\n"


def test_read_existing_or_die_dies_naming_a_missing_file(tmp_path, capsys):
    path = tmp_path / "nowhere"

    assert died_of(capsys, lambda: read_existing_or_die(str(path))) == (
        1, "", "orch: could not read %s\n" % path)


def test_read_existing_or_die_dies_naming_a_file_that_exists_but_cannot_be_read(
        tmp_path, capsys, monkeypatch):
    path = tmp_path / "file"
    path.write_text("text\n")
    unreadable(monkeypatch, str(path))

    assert died_of(capsys, lambda: read_existing_or_die(str(path))) == (
        1, "", "orch: could not read %s\n" % path)


def test_read_text_or_die_returns_a_file_s_text_its_trailing_newlines_dropped(tmp_path):
    path = tmp_path / "file"
    path.write_text("first\nsecond\n\n")

    assert read_text_or_die(str(path)) == "first\nsecond"


def test_read_text_or_die_answers_none_for_a_missing_file(tmp_path):
    assert read_text_or_die(str(tmp_path / "nowhere")) is None


def test_read_text_or_die_dies_naming_a_file_that_exists_but_cannot_be_read(tmp_path, capsys,
                                                                           monkeypatch):
    path = tmp_path / "file"
    path.write_text("text\n")
    unreadable(monkeypatch, str(path))

    assert died_of(capsys, lambda: read_text_or_die(str(path))) == (
        1, "", "orch: could not read %s\n" % path)


def test_read_existing_or_die_dies_with_the_exit_code_it_is_given(tmp_path, capsys):
    path = tmp_path / "nowhere"

    assert died_of(capsys, lambda: read_existing_or_die(str(path), code=2)) == (
        2, "", "orch: could not read %s\n" % path)


# --- the raising removal --------------------------------------------------------


def test_rm_rf_or_raise_takes_a_missing_path_as_no_failure(tmp_path):
    rm_rf_or_raise(str(tmp_path / "missing"))

    assert files_under(tmp_path) == []


def test_rm_rf_or_raise_removes_a_file(tmp_path):
    (tmp_path / "file").write_text("text")

    rm_rf_or_raise(str(tmp_path / "file"))

    assert not (tmp_path / "file").exists()


def test_rm_rf_or_raise_removes_a_directory_with_all_it_holds(tmp_path):
    (tmp_path / "tree" / "deeper").mkdir(parents=True)
    (tmp_path / "tree" / "deeper" / "file").write_text("text")

    rm_rf_or_raise(str(tmp_path / "tree"))

    assert not (tmp_path / "tree").exists()


def test_rm_rf_or_raise_removes_a_link_to_a_directory_and_keeps_its_target(tmp_path):
    (tmp_path / "target").mkdir()
    (tmp_path / "target" / "file").write_text("text")
    (tmp_path / "link").symlink_to(tmp_path / "target")

    rm_rf_or_raise(str(tmp_path / "link"))

    assert files_under(tmp_path) == ["target/file"]


@pytest.mark.parametrize("make, refusing", [
    (lambda path: path.mkdir(), "shutil.rmtree"),
    (lambda path: path.write_text("text"), "os.remove"),
])
def test_rm_rf_or_raise_raises_a_removal_that_fails(tmp_path, monkeypatch, make, refusing):
    def refused(*_, **__):
        raise PermissionError(13, "Permission denied")

    make(tmp_path / "path")
    monkeypatch.setattr(refusing, refused)

    with pytest.raises(PermissionError):
        rm_rf_or_raise(str(tmp_path / "path"))


def test_rm_rf_or_raise_raises_an_entry_vanishing_inside_a_directory_s_removal(tmp_path,
                                                                               monkeypatch):
    def vanished(*_, **__):
        raise FileNotFoundError(2, "No such file or directory")

    (tmp_path / "tree").mkdir()
    monkeypatch.setattr("shutil.rmtree", vanished)

    with pytest.raises(FileNotFoundError):
        rm_rf_or_raise(str(tmp_path / "tree"))
