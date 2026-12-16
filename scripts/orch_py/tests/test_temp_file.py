"""orch.temp_file's temporary text file, on an injected maker under
tmp_path: the deaths when the file cannot be made or written, and its removal
on exit."""
from __future__ import annotations

import os
import tempfile

import pytest

from conftest import died_of, files_under, unwritable_temp_file
from orch.common import die
from orch.temp_file import temp_text_file

UNMADE = "could not create a temp file for the body"
UNWRITTEN = "could not write the body's temp file"


def made_under(tmp):
    """A temporary-file maker whose file is made under <tmp>."""
    return lambda: tempfile.mkstemp(dir=str(tmp))


def test_a_maker_that_cannot_make_the_file_dies_with_the_unmade_message(capsys):
    def mkstemp():
        raise OSError("no space left")

    def run():
        with temp_text_file("body\n", UNMADE, UNWRITTEN, mkstemp=mkstemp):
            pass

    assert died_of(capsys, run) == (1, "", "orch: %s\n" % UNMADE)


def test_a_text_that_cannot_be_written_dies_with_the_unwritten_message_leaving_no_file(
        tmp_path, capsys):
    def run():
        with temp_text_file("body\n", UNMADE, UNWRITTEN,
                            mkstemp=unwritable_temp_file(tmp_path)):
            pass

    assert died_of(capsys, run) == (1, "", "orch: %s\n" % UNWRITTEN)
    assert files_under(tmp_path) == []


def test_the_file_holds_the_text_and_is_removed_on_exit(tmp_path):
    with temp_text_file("body \udcff\n", UNMADE, UNWRITTEN,
                        mkstemp=made_under(tmp_path)) as path:
        with open(path, "rb") as f:
            assert f.read() == b"body \xff\n"

    assert files_under(tmp_path) == []


def test_the_file_is_removed_after_a_death_inside_the_with_body(tmp_path, capsys):
    def run():
        with temp_text_file("body\n", UNMADE, UNWRITTEN, mkstemp=made_under(tmp_path)):
            die("the gh call failed")

    assert died_of(capsys, run) == (1, "", "orch: the gh call failed\n")
    assert files_under(tmp_path) == []


def test_a_file_the_with_body_already_removed_makes_the_exit_raise(tmp_path):
    with pytest.raises(FileNotFoundError):
        with temp_text_file("body\n", UNMADE, UNWRITTEN, mkstemp=made_under(tmp_path)) as path:
            os.remove(path)
