"""orch.clone_record, at its own interface on a temporary directory: what a record
of a clone answers, the file it is kept in and what is told of one that cannot be
written. What each record's loss costs the watcher is in the tick's tests."""
from __future__ import annotations

import pytest

from conftest import read_only, unreadable
from orch.clone_record import EpochRecord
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
