"""orch.clone_record, at its own interface on a temporary directory: what a record
of a clone answers, the file it is kept in and what is told of one that cannot be
written, removed or listed. What each record's loss costs the watcher is in the tick's
tests."""
from __future__ import annotations

import os

import pytest

from conftest import read_only, unreadable
from orch.clone_record import EpochRecord, JsonRecord, record_names
from orch.common import file_write

NOW = 1_700_000_000


def refusal_file(main, base="main"):
    """An epoch record of the branch <base> under the main checkout <main>."""
    return EpochRecord(str(main), "refusal file", base, folder="batch-refusal")


def test_an_epoch_started_is_read_back_and_kept_as_one_line(tmp_path):
    assert refusal_file(tmp_path).start(NOW, "a batch is tried again")

    assert refusal_file(tmp_path).since(NOW + 60) == NOW
    kept = tmp_path / ".orchestrator" / "autopilot" / "batch-refusal" / "main"
    assert kept.read_text() == "1700000000\n"


@pytest.mark.parametrize("text, since", [
    (None, None), ("", None), ("soon\n", None), ("0\n", None),
    ("%d\n" % (NOW + 1), None),
    ("%d\n" % NOW, NOW),
    # More digits than the 4300 that Python's int takes by default.
    ("1" * 5000 + "\n", None),
], ids=["lost", "empty", "no epoch", "zero", "dated in the future", "dated at that very epoch",
        "5000 digits"])
def test_an_epoch_record_holds_only_an_epoch_above_zero_and_not_to_come(tmp_path, text, since):
    record = refusal_file(tmp_path)
    if text is not None:
        file_write(record.path, text)

    assert record.since(NOW) == since


def test_an_epoch_record_that_cannot_be_read_holds_nothing(tmp_path, monkeypatch):
    record = refusal_file(tmp_path)
    record.start(NOW, "a batch is tried again")
    unreadable(monkeypatch, record.path)

    assert record.since(NOW) is None


def look_record(main, decode=dict):
    """A JSON record under the main checkout <main>, its value decoded by <decode>."""
    return JsonRecord(str(main), "look record", "queue-look", decode)


def test_a_json_record_kept_is_read_back_decoded_and_kept_as_one_line(tmp_path):
    record = look_record(tmp_path, decode=lambda kept: set(kept["done"]))
    assert record.keep({"done": [12, 13]}, "nothing is looked at")

    assert record.read() == {12, 13}
    kept = tmp_path / ".orchestrator" / "autopilot" / "queue-look"
    assert kept.read_text() == '{"done": [12, 13]}\n'


@pytest.mark.parametrize("text", [None, "", '{"done": [12', "[" * 100_000],
                         ids=["lost", "empty", "cut short", "nested too deep"])
def test_a_json_record_that_does_not_read_holds_nothing_and_is_not_told(tmp_path, capsys, text):
    record = look_record(tmp_path)
    if text is not None:
        file_write(record.path, text)

    assert record.read() is None
    assert capsys.readouterr().err == ""


@pytest.mark.parametrize("raised", [ValueError, TypeError, AttributeError, KeyError, IndexError])
def test_a_json_record_its_decoder_refuses_holds_nothing_and_is_not_told(
        tmp_path, capsys, raised):
    def refusing(kept):
        raise raised("no look record: %r" % (kept,))

    record = look_record(tmp_path, decode=refusing)
    record.keep({"done": []}, "nothing is looked at")

    assert record.read() is None
    assert capsys.readouterr().err == ""


def test_a_json_record_that_cannot_be_read_holds_nothing(tmp_path, monkeypatch):
    record = look_record(tmp_path)
    record.keep({"done": []}, "nothing is looked at")
    unreadable(monkeypatch, record.path)

    assert record.read() is None


def test_a_name_with_a_slash_is_one_file_in_its_folder(tmp_path):
    refusal_file(tmp_path, base="release/1").start(NOW, "a batch is tried again")

    folder = tmp_path / ".orchestrator" / "autopilot" / "batch-refusal"
    assert [entry.name for entry in folder.iterdir()] == ["release%2F1"]


def test_a_write_that_cannot_be_made_is_told_and_leaves_the_record_as_it_was(tmp_path, capsys):
    record = refusal_file(tmp_path)
    record.start(NOW, "a batch is tried again")

    with read_only(tmp_path / ".orchestrator" / "autopilot" / "batch-refusal"):
        assert not record.start(NOW + 60, "a batch is tried again")

    assert capsys.readouterr().err == (
        "orch: could not write the refusal file %s/.orchestrator/autopilot/batch-refusal/main:"
        " a batch is tried again\n" % tmp_path)
    assert record.since(NOW + 60) == NOW


def test_a_removal_takes_the_file_away_and_answers_that_it_is_gone(tmp_path, capsys):
    record = refusal_file(tmp_path)
    record.start(NOW, "a batch is tried again")

    assert record.remove()
    assert record.since(NOW) is None
    assert not os.path.exists(record.path)
    assert capsys.readouterr().err == ""


def test_a_removal_of_a_record_that_is_not_there_answers_that_it_is_gone(tmp_path, capsys):
    assert refusal_file(tmp_path).remove()
    assert capsys.readouterr().err == ""


@pytest.mark.parametrize("follows", ["", " - the next tick tries again"],
                         ids=["no words that follow", "words that follow"])
def test_a_removal_that_cannot_be_made_is_told_and_leaves_the_record(tmp_path, capsys, follows):
    record = refusal_file(tmp_path)
    record.start(NOW, "a batch is tried again")

    with read_only(tmp_path / ".orchestrator" / "autopilot" / "batch-refusal"):
        assert not record.remove(follows)

    assert capsys.readouterr().err == (
        "orch: could not remove the refusal file %s/.orchestrator/autopilot/batch-refusal/main:"
        " Permission denied%s\n" % (tmp_path, follows))
    assert record.since(NOW) == NOW


def test_a_listing_gives_the_names_in_the_folder_sorted(tmp_path):
    for base in ("main", "develop", "release/1"):
        refusal_file(tmp_path, base=base).start(NOW, "a batch is tried again")

    assert record_names(str(tmp_path), "refusal file", "batch-refusal") == [
        "develop", "main", "release/1"]


def test_a_listed_name_handed_back_to_a_record_reaches_its_own_file(tmp_path):
    refusal_file(tmp_path, base="release/1").start(NOW, "a batch is tried again")

    [listed] = record_names(str(tmp_path), "refusal file", "batch-refusal")
    assert refusal_file(tmp_path, base=listed).remove()

    folder = tmp_path / ".orchestrator" / "autopilot" / "batch-refusal"
    assert list(folder.iterdir()) == []


def test_a_listing_of_no_folder_has_no_name(tmp_path, capsys):
    assert record_names(str(tmp_path), "refusal file", "batch-refusal") == []
    assert capsys.readouterr().err == ""


def test_a_listing_that_cannot_be_made_is_told_and_has_no_name(tmp_path, capsys):
    # A file in the folder's place, which holds no names.
    folder = tmp_path / ".orchestrator" / "autopilot" / "batch-refusal"
    file_write(str(folder), "")

    assert record_names(str(tmp_path), "refusal file", "batch-refusal") == []
    assert capsys.readouterr().err == (
        "orch: could not list the refusal files in %s: Not a directory"
        " - the next tick tries again\n" % folder)
