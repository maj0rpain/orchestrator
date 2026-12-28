"""The wait module's stored total of a re-callable wait, against a clock and
a sleep the test hands in, with the orchestrator directory under tmp_path."""
from __future__ import annotations

from pathlib import Path

import pytest

from orch import wait
from conftest import NOW, died_of, unmakeable_wait_folder, unreadable, wait_dir
from conftest import FakeClock as Clock

KEY = "spec-review wait /golden/round fidelity testability"


def opened(tmp_path, block="5", clock=None, key=KEY, **given):
    clock = Clock() if clock is None else clock
    return wait.StoredTotal.open(str(tmp_path / ".orchestrator"), key, block,
                                 clock=clock, sleep=clock.sleep, **given)


def stored_file(tmp_path, text="1000\n1.2\n", key=KEY):
    path = wait_dir(tmp_path) / wait.blob_hash(key)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def test_a_new_total_is_stored_at_once_from_the_first_call(tmp_path):
    total = opened(tmp_path)

    assert total.file == str(wait_dir(tmp_path) / wait.blob_hash(KEY))
    assert Path(total.file).read_text() == "1800000000\n0\n"
    assert total.taken() == 0


def test_taken_uses_the_larger_of_slept_time_and_wall_clock(tmp_path):
    path = stored_file(tmp_path, "1800000005\n1.200\n")
    assert opened(tmp_path).taken() == 1.2

    path.write_text("1799999990\n1.200\n")
    assert opened(tmp_path).taken() == 10


@pytest.mark.parametrize("text", ["", "x\n0\n", "1\nsoon\n", "1\n", "9" * 400 + "\n0\n",
                                  "9" * 5000 + "\n0\n", "1\n" + "9" * 400 + "\n"],
                         ids=["empty", "start", "slept", "one-line", "start-of-400-digits",
                              "start-of-5000-digits", "slept-of-400-digits"])
def test_a_total_whose_lines_are_not_numbers_starts_afresh(tmp_path, text):
    path = stored_file(tmp_path, text)

    total = opened(tmp_path)

    assert path.read_text() == "1800000000\n0\n"
    assert total.taken() == 0


def test_a_tick_sleeps_the_interval_and_a_call_ends_once_its_block_is_spent(tmp_path):
    clock = Clock()
    total = opened(tmp_path, block="1", clock=clock)

    assert total.tick("0.3") is True
    assert total.tick("0.3") is True
    assert total.tick("0.3") is True
    assert total.tick("0.3") is False

    assert clock.slept == [0.3, 0.3, 0.3, 0.1]
    assert Path(total.file).read_text() == "1800000000\n1.000\n"


def test_a_tick_never_sleeps_past_the_block(tmp_path):
    clock = Clock()
    total = opened(tmp_path, block="0.5", clock=clock)

    assert total.tick("6") is False
    assert clock.slept == [0.5]


def test_the_next_call_goes_on_from_the_stored_total(tmp_path):
    first = opened(tmp_path, block="1")
    while first.tick("0.5"):
        pass

    assert opened(tmp_path, block="1", clock=Clock(NOW + 1)).taken() == 1


def test_forget_removes_the_total_and_its_limited_mark(tmp_path):
    total = opened(tmp_path)
    Path(total.mark).write_text("")

    total.forget()

    # Not `waits`: it answers [] for an absent folder too, so would pass with the folder gone.
    assert sorted(p.name for p in wait_dir(tmp_path).iterdir()) == []
    assert total.mark == total.file + ".limited"


def test_a_wait_folder_that_cannot_be_created_dies_with_its_code_naming_it(tmp_path, capsys):
    unmakeable_wait_folder(tmp_path)

    died = died_of(capsys, lambda: opened(tmp_path, code=2))

    assert died == (2, "", "orch: could not create %s/.orchestrator/wait\n" % tmp_path)


def test_a_stored_total_that_cannot_be_read_dies_with_its_code_the_total_kept(
        tmp_path, capsys, monkeypatch):
    path = stored_file(tmp_path, "1000\n1.2\n")
    unreadable(monkeypatch, str(path))

    died = died_of(capsys, lambda: opened(tmp_path, code=2))

    assert died == (2, "", "orch: could not read %s\n" % path)
    assert path.read_text() == "1000\n1.2\n"
