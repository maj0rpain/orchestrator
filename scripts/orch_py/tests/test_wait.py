"""The wait module's handling of a GitHub rate limit inside a re-callable
wait, against a clock and a sleep the test hands in, with the orchestrator
directory under tmp_path: the provisional guard of a read made before the
wait's key is known and its limited_check, the ORCH_WAIT_BLOCK knob check, the
limited mark that ends a call as still running, and the decision whether a
limit wait fits in what is left of the block."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from orch import wait
from conftest import NOW, died_of
from conftest import FakeClock as Clock

KEY = "review ci 4 0123abc"
# An open wait's code given at open, and the exit its wait-store deaths use.
CODES = [({}, 1), ({"code": 2}, 2)]


def orch_dir(tmp_path):
    return str(tmp_path / ".orchestrator")


def guarded(tmp_path, block="5", clock=None, name="4", **given):
    clock = Clock() if clock is None else clock
    return wait.Guard.open(orch_dir(tmp_path), name, block, clock=clock, sleep=clock.sleep,
                           **given)


def opened(tmp_path, block="5", clock=None, key=KEY, **given):
    clock = Clock() if clock is None else clock
    return wait.StoredTotal.open(orch_dir(tmp_path), key, block, clock=clock, sleep=clock.sleep,
                                 **given)


def unmakeable_wait_folder(tmp_path):
    """The wait folder's path taken by a file, so it cannot be made."""
    (tmp_path / ".orchestrator").mkdir()
    (tmp_path / ".orchestrator" / "wait").write_text("a file\n")


# --- the provisional guard ---------------------------------------------------


def test_the_guard_marks_under_its_provisional_name_and_clears_an_old_mark(tmp_path):
    folder = tmp_path / ".orchestrator" / "wait"
    folder.mkdir(parents=True)
    (folder / "pending-4.limited").write_text("")

    guard = guarded(tmp_path)

    assert guard.mark == str(folder / "pending-4.limited")
    assert not Path(guard.mark).exists()
    assert guard.limited_check() is True


# --- the limited mark ----------------------------------------------------------


def test_a_limit_the_block_could_not_hold_ends_the_call_storing_the_total(tmp_path):
    clock = Clock()
    total = opened(tmp_path, block="5", clock=clock)
    assert total.tick("1") is True

    assert total.limit_fits(60) is False
    assert Path(total.mark).exists()
    assert total.limited_check() is False

    assert not Path(total.mark).exists()
    assert Path(total.file).read_text() == "1800000000\n1.000\n"


def test_with_no_mark_left_the_limited_check_goes_on(tmp_path):
    total = opened(tmp_path)

    assert total.limited_check() is True
    assert Path(total.file).read_text() == "1800000000\n0\n"


def test_the_total_s_mark_ends_the_call_a_guard_opened_before_it(tmp_path):
    clock = Clock()
    guard = guarded(tmp_path, block="5", clock=clock)
    clock.now += 3

    total = wait.StoredTotal.open(orch_dir(tmp_path), KEY, "5", clock=clock, sleep=clock.sleep,
                                  call_start=guard.call_start)

    assert total.limit_fits(60) is False
    assert clock.slept == [2]
    assert total.limited_check() is False


# --- the fits decision ---------------------------------------------------------


@pytest.mark.parametrize("spent, seconds", [(0, 60), (10, 50)], ids=["roomy", "exactly"])
def test_a_limit_wait_the_rest_of_the_block_holds_fits_with_no_sleep_and_no_mark(
        tmp_path, spent, seconds):
    clock = Clock()
    total = opened(tmp_path, block="60", clock=clock)
    clock.now += spent

    assert total.limit_fits(seconds) is True
    assert clock.slept == []
    assert not Path(total.mark).exists()


def test_a_call_whose_block_is_spent_marks_the_limit_without_sleeping(tmp_path):
    clock = Clock()
    total = opened(tmp_path, block="5", clock=clock)
    clock.now += 7

    assert total.limit_fits(1) is False
    assert clock.slept == []
    assert Path(total.mark).exists()


def test_the_rest_of_a_fractional_block_is_slept_as_awk_prints_it(tmp_path):
    clock = Clock()
    guard = guarded(tmp_path, block="0.25", clock=clock)

    assert guard.limit_fits(60) is False
    assert clock.slept == [0.25]


def test_a_mark_that_cannot_be_written_still_answers_that_the_wait_does_not_fit(tmp_path):
    clock = Clock()
    guard = guarded(tmp_path, block="5", clock=clock)
    Path(guard.mark).mkdir()

    assert guard.limit_fits(60) is False
    assert clock.slept == [5]


# --- the ORCH_WAIT_BLOCK knob check ------------------------------------------


@pytest.mark.parametrize("env, block", [({}, "570"), ({"ORCH_WAIT_BLOCK": ""}, "570"),
                                        ({"ORCH_WAIT_BLOCK": "0.5"}, "0.5")],
                         ids=["unset", "empty", "set"])
def test_the_block_is_the_knob_s_text_else_its_default(env, block):
    assert wait.wait_block(env, code=2) == block


@pytest.mark.parametrize("value, message", [
    ("soon", "ORCH_WAIT_BLOCK is not a number: soon"),
    ("0", "ORCH_WAIT_BLOCK must be greater than zero: 0"),
], ids=["not-a-number", "zero"])
@pytest.mark.parametrize("code", [1, 2], ids=["die", "die2"])
def test_a_bad_block_dies_through_the_dier_given(capsys, value, message, code):
    died = died_of(capsys, lambda: wait.wait_block({"ORCH_WAIT_BLOCK": value}, code=code))

    assert died == (code, "", "orch: %s\n" % message)


# --- a failed key, folder or total write -----------------------------------------


@pytest.mark.parametrize("given, code", CODES, ids=["default", "code-2"])
def test_a_guard_whose_wait_folder_cannot_be_made_dies_with_its_code_naming_it(
        tmp_path, capsys, given, code):
    unmakeable_wait_folder(tmp_path)

    died = died_of(capsys, lambda: guarded(tmp_path, **given))

    assert died == (code, "", "orch: could not create %s/.orchestrator/wait\n"
                    % tmp_path)


@pytest.mark.parametrize("given, code", CODES, ids=["default", "code-2"])
def test_a_wait_that_cannot_be_keyed_dies_with_its_code_making_no_folder(
        tmp_path, capsys, given, code):
    died = died_of(capsys, lambda: opened(tmp_path, key="review ci \ud800", **given))

    assert died == (code, "", "orch: could not key the wait\n")
    assert not (tmp_path / ".orchestrator").exists()


def test_a_total_whose_wait_folder_cannot_be_made_dies_with_its_code_naming_it(
        tmp_path, capsys):
    unmakeable_wait_folder(tmp_path)

    died = died_of(capsys, lambda: opened(tmp_path, code=2))

    assert died == (2, "", "orch: could not create %s/.orchestrator/wait\n" % tmp_path)


@pytest.mark.skipif(os.geteuid() == 0, reason="root writes into a read-only directory")
def test_a_fresh_total_that_cannot_be_stored_dies_with_its_code(tmp_path, capsys):
    folder = tmp_path / ".orchestrator" / "wait"
    folder.mkdir(parents=True)
    folder.chmod(0o555)
    try:
        died = died_of(capsys, lambda: opened(tmp_path, code=2))
    finally:
        folder.chmod(0o755)

    assert died == (2, "", "orch: could not store the wait\n")


@pytest.mark.skipif(os.geteuid() == 0, reason="root writes into a read-only directory")
@pytest.mark.parametrize("given, code", CODES, ids=["default", "code-2"])
def test_a_total_that_cannot_be_stored_at_the_block_s_end_dies_leaving_the_old_total(
        tmp_path, capsys, given, code):
    clock = Clock()
    total = opened(tmp_path, block="1", clock=clock, **given)
    folder = tmp_path / ".orchestrator" / "wait"
    folder.chmod(0o555)
    try:
        died = died_of(capsys, lambda: total.tick("5"))
    finally:
        folder.chmod(0o755)

    assert died == (code, "", "orch: could not store the wait\n")
    assert sorted(p.name for p in folder.iterdir()) == [Path(total.file).name]
    assert Path(total.file).read_text() == "1800000000\n0\n"


@pytest.mark.skipif(os.geteuid() == 0, reason="root writes into a read-only directory")
def test_a_limited_total_that_cannot_be_stored_dies_with_its_code(tmp_path, capsys):
    total = opened(tmp_path, code=2)
    assert total.limit_fits(60) is False
    folder = tmp_path / ".orchestrator" / "wait"
    folder.chmod(0o555)
    try:
        died = died_of(capsys, total.limited_check)
    finally:
        folder.chmod(0o755)

    assert died == (2, "", "orch: could not store the wait\n")
