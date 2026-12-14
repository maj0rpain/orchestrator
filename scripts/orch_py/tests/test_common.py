"""The primitives of orch.common no concept owns: so far a plain number's
canonical form, the unfenced-line reader and the fence info string, the move of named files aside into a folder, an integer as bash's test reads
one, the clean-tree refusal, on FakeGit's status answers, the git exclude
writer, on a real repository, the two
runners that read a caught death as a status, the file writer the fake
stores share, the read that dies on a file that exists but cannot be
read, and the read that dies on a file that is missing or cannot be read."""
from __future__ import annotations

import sys

import pytest

from conftest import committed, died_of, files_under, git_repo, unreadable, worktree_add
from orch.common import (capture, exclude_line, fence_info, file_write, int_as_test_reads,
                         move_files_aside, read_existing_or_die, read_or_die, read_raw,
                         read_text_or_die, require_clean_tree, rm_rf_or_raise, subshell,
                         unfenced_lines)
from orch.git import FakeGit, Git, GitFailure


def test_int_as_test_reads_parses_ascii_integers_and_rejects_non_integers():
    assert [int_as_test_reads(t) for t in (" 3\n", "-0", "007", "", "3x", "1_0", "٣")] == [
        3, 0, 7, None, None, None, None]


# Each input and the (line number, line) pairs read outside its fences.
@pytest.mark.parametrize("lines, unfenced", [
    (["a", "b"], [(1, "a"), (2, "b")]),
    (["a", "```sh", "# in", "```", "b"], [(1, "a"), (5, "b")]),
    (["# top", "```", "# never closed", "tail"], [(1, "# top")]),
    (["```make test``` runs everything.", "# after", "```sh", "# in", "```", "tail"],
     [(1, "```make test``` runs everything."), (2, "# after"), (6, "tail")]),
    (["~~~ a `b`", "# in", "~~~", "tail"], [(4, "tail")]),
    ([], []),
])
def test_unfenced_lines_numbers_from_1_and_drops_delimiters_and_fenced_lines(lines, unfenced):
    assert list(unfenced_lines(lines)) == unfenced


# Each line and the info string the fence rule reads from it.
@pytest.mark.parametrize("line, info", [
    ("```sh", "sh"),
    ("```make test``` runs everything.", ""),
    ("~~~ a `b`", "a `b`"),
])
def test_fence_info_reads_a_backtick_free_info_string_and_any_tilde_one(line, info):
    assert fence_info(line) == info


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
    git.at(WT).seed("status", answer=answer)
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


# --- the git exclude writer ----------------------------------------------------


@pytest.mark.parametrize("where", ["top", "linked"])
def test_the_exclude_writer_writes_the_clone_s_shared_exclude_file_from_any_checkout(
        tmp_path, monkeypatch, where):
    main = tmp_path.resolve() / "main"
    git_repo(main)
    committed(main, {"a.txt": "a\n"}, "first")
    linked = worktree_add(main, tmp_path.resolve() / "linked", "-b", "side")
    monkeypatch.chdir(main if where == "top" else linked)

    exclude_line(["probe/"], Git())

    assert (main / ".git" / "info" / "exclude").read_text().splitlines()[-1] == "probe/"
    assert not (main / ".git" / "worktrees" / "linked" / "info").exists()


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


def test_read_or_die_returns_empty_when_missing_and_dies_when_unreadable(
        tmp_path, capsys, monkeypatch):
    assert read_or_die(str(tmp_path / "nowhere")) == ""

    path = tmp_path / "file"
    path.write_text("text\n")
    unreadable(monkeypatch, str(path))
    assert died_of(capsys, lambda: read_or_die(str(path))) == (
        1, "", "orch: could not read %s\n" % path)


def test_read_existing_or_die_reads_text_and_dies_on_missing_or_unreadable(
        tmp_path, capsys, monkeypatch):
    path = tmp_path / "file"
    path.write_text("first\nsecond\n")
    assert read_existing_or_die(str(path)) == "first\nsecond\n"

    missing = tmp_path / "nowhere"
    assert died_of(capsys, lambda: read_existing_or_die(str(missing), code=2)) == (
        2, "", "orch: could not read %s\n" % missing)

    unreadable(monkeypatch, str(path))
    assert died_of(capsys, lambda: read_existing_or_die(str(path))) == (
        1, "", "orch: could not read %s\n" % path)


def test_read_text_or_die_strips_trailing_newlines_returns_none_when_missing_and_dies_when_unreadable(
        tmp_path, capsys, monkeypatch):
    assert read_text_or_die(str(tmp_path / "nowhere")) is None

    path = tmp_path / "file"
    path.write_text("first\nsecond\n\n")
    assert read_text_or_die(str(path)) == "first\nsecond"

    unreadable(monkeypatch, str(path))
    assert died_of(capsys, lambda: read_text_or_die(str(path))) == (
        1, "", "orch: could not read %s\n" % path)


# --- the raising removal --------------------------------------------------------


def test_rm_rf_or_raise_removes_file_dir_or_symlink_and_ignores_missing(tmp_path):
    rm_rf_or_raise(str(tmp_path / "missing"))
    (tmp_path / "file").write_text("text")
    rm_rf_or_raise(str(tmp_path / "file"))
    (tmp_path / "tree" / "deeper").mkdir(parents=True)
    (tmp_path / "tree" / "deeper" / "file").write_text("text")
    rm_rf_or_raise(str(tmp_path / "tree"))
    (tmp_path / "target").mkdir()
    (tmp_path / "target" / "file").write_text("text")
    (tmp_path / "link").symlink_to(tmp_path / "target")
    rm_rf_or_raise(str(tmp_path / "link"))

    assert files_under(tmp_path) == ["target/file"]


@pytest.mark.parametrize("make, refusing, exc", [
    (lambda path: path.mkdir(), "shutil.rmtree", PermissionError(13, "Permission denied")),
    (lambda path: path.write_text("text"), "os.remove", PermissionError(13, "Permission denied")),
    (lambda path: path.mkdir(), "shutil.rmtree", FileNotFoundError(2, "No such file or directory")),
], ids=["dir-eperm", "file-eperm", "dir-enoent-mid-walk"])
def test_rm_rf_or_raise_propagates_removal_errors(tmp_path, monkeypatch, make, refusing, exc):
    def failing(*_, **__):
        raise exc

    make(tmp_path / "path")
    monkeypatch.setattr(refusing, failing)

    with pytest.raises(type(exc)):
        rm_rf_or_raise(str(tmp_path / "path"))
