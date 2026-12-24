"""The round module's Round and its module functions, against round
directories under tmp_path, checked by the files they leave, their `orch:`
messages and their exits."""
from __future__ import annotations

import errno
import os

import pytest

from orch import spec_round
from orch.spec_round import Round, RoundState
from conftest import died_of, reset_round_files, snapshot, write_files

FILE_OPTIONS = ("--reasons", "--ticket-reasons", "--host-fallbacks")
FUNDAMENTAL = "@@ item 2 fidelity decision A fundamental\n@@ finding fidelity 1\n"
CHANGELOG = "## Spec review\n\nRound 1 of 2"


# --- the round's state ---------------------------------------------------------


@pytest.mark.parametrize("files, expected", [
    ({}, RoundState.OPEN),
    ({"apply-answer": "1A --round 1/2 \n"}, RoundState.APPLYING),
    ({"fundamental.md": FUNDAMENTAL}, RoundState.WAITING),
    ({"apply-answer": "1A --round 1/2 \n", "fundamental.md": FUNDAMENTAL}, RoundState.APPLYING),
    ({"round-complete": "", "settled.md": CHANGELOG + "\n"}, RoundState.COMPLETE),
    ({"applied.log": "the body of issue #14\n"}, RoundState.STRANDED),
], ids=["open", "applying", "waiting", "applying-over-waiting", "complete", "stranded"])
def test_round_directory_reads_as_its_expected_state(tmp_path, files, expected):
    write_files(tmp_path, files)

    assert Round(str(tmp_path)).state() == expected


def test_a_missing_round_directory_is_open(tmp_path):
    assert Round(str(tmp_path / "nowhere")).state() == RoundState.OPEN


def test_a_round_holding_fundamental_md_is_held_whatever_its_state(tmp_path):
    held_dir = tmp_path / "held"
    write_files(held_dir, {"apply-answer": "1A --round 1/2 \n", "fundamental.md": FUNDAMENTAL})
    plain_dir = tmp_path / "plain"
    write_files(plain_dir, {"apply-answer": "1A --round 1/2 \n"})

    assert Round(str(held_dir)).held()
    assert not Round(str(plain_dir)).held()


def test_a_directory_at_round_complete_is_no_complete_marker(tmp_path):
    (tmp_path / "round-complete").mkdir()

    assert Round(str(tmp_path)).state() == RoundState.OPEN


def test_hold_writes_the_blocks_byte_for_byte_and_marks_waiting(tmp_path):
    Round(str(tmp_path)).hold("@@ item 1\nbody\n\n")

    assert (tmp_path / "fundamental.md").read_bytes() == b"@@ item 1\nbody\n\n"
    assert Round(str(tmp_path)).state() == RoundState.WAITING


# --- the round directory's argument and its files -----------------------------------


def test_given_drops_one_trailing_slash_from_the_directory_argument(tmp_path):
    assert Round.given(str(tmp_path) + "/").directory == str(tmp_path)


def test_given_refuses_a_missing_directory_naming_it_without_its_slash(tmp_path, capsys):
    code, _, err = died_of(capsys, lambda: Round.given(str(tmp_path / "nowhere") + "/"))

    assert (code, err) == (1, "orch: no such directory: %s/nowhere\n" % tmp_path)


def test_require_returns_for_a_round_file_that_is_there(tmp_path):
    write_files(tmp_path, {"batch.md": "@@ item 1\n"})

    assert Round(str(tmp_path)).require("batch.md") is None


@pytest.mark.parametrize("shown, named", [("", "spec.fetched.md"), ("spec.md", "spec.md")],
                         ids=["its-name", "shown"])
def test_require_refuses_a_missing_round_file_naming_it(tmp_path, capsys, shown, named):
    code, _, err = died_of(capsys, lambda: Round(str(tmp_path)).require("spec.fetched.md", shown))

    assert (code, err) == (1, "orch: %s not found in %s\n" % (named, tmp_path))


def test_the_lens_and_ticket_files_are_named_by_their_lens_and_number(tmp_path):
    this_round = Round(str(tmp_path))

    assert (this_round.lens_file("fidelity"), this_round.ticket_file("12")) == (
        "lens-fidelity.md", "ticket-12.md")


@pytest.mark.parametrize("name, fetched", [("spec.md", "spec.fetched.md"),
                                           ("ticket-12.md", "ticket-12.fetched.md")])
def test_a_session_file_s_fetched_copy_is_named_after_it(tmp_path, name, fetched):
    assert Round(str(tmp_path)).fetched_file(name) == fetched


@pytest.mark.parametrize("name, fetched", [("spec.md", "spec.fetched.md"),
                                           ("ticket-12.md", "ticket-12.fetched.md")])
def test_the_base_is_the_session_file_until_its_fetched_copy_is_taken(tmp_path, name, fetched):
    this_round = Round(str(tmp_path))
    write_files(tmp_path, {name: "body\n"})
    before = this_round.base_file(name)
    write_files(tmp_path, {fetched: "body\n"})

    assert (before, this_round.base_file(name)) == (name, fetched)


def test_take_base_copies_the_session_file_to_its_fetched_copy(tmp_path):
    write_files(tmp_path, {"ticket-12.md": "as fetched\n"})

    Round(str(tmp_path)).take_base("ticket-12.md")

    assert (tmp_path / "ticket-12.fetched.md").read_text() == "as fetched\n"


def test_take_base_leaves_a_fetched_copy_already_taken_alone(tmp_path):
    write_files(tmp_path, {"spec.md": "edited\n", "spec.fetched.md": "as fetched\n"})

    Round(str(tmp_path)).take_base("spec.md")

    assert (tmp_path / "spec.fetched.md").read_text() == "as fetched\n"


def test_take_base_that_cannot_copy_dies_with_nothing_written(tmp_path, capsys):
    code, _, err = died_of(capsys, lambda: Round(str(tmp_path)).take_base("spec.md"))

    assert (code, err) == (1, "orch: could not copy spec.md to %s/spec.fetched.md - nothing"
                              " written\n" % tmp_path)
    assert os.listdir(str(tmp_path)) == []


def test_ticket_numbers_lists_each_ticket_file_in_name_order(tmp_path):
    write_files(tmp_path, {"ticket-2.md": "", "ticket-10.md": "", "ticket-10.fetched.md": "",
                           "ticket-x.md": "", "tickets.md": "", "spec.md": ""})

    assert Round(str(tmp_path)).ticket_numbers() == ["10", "2"]


# --- the round's local tail -------------------------------------------------------


def applying_over_waiting(directory):
    """<directory> as a held round's resumed apply leaves it before its tail:
    the saved answer, a file copy and fundamental.md."""
    write_files(directory, {
        "apply-answer": "1A --round 1/2 \n",
        "fundamental.md": FUNDAMENTAL,
        "apply-reasons.copy": "reasons\n",
    })


COMPLETE_FILES = {"round-complete": b"", "settled.md": (CHANGELOG + "\n").encode()}


def test_complete_writes_settled_and_round_complete_clearing_temp_files(tmp_path):
    applying_over_waiting(tmp_path)

    Round(str(tmp_path)).complete(CHANGELOG)

    assert snapshot(tmp_path) == COMPLETE_FILES
    assert Round(str(tmp_path)).state() == RoundState.COMPLETE


def test_complete_run_again_appends_the_changelog_once(tmp_path):
    applying_over_waiting(tmp_path)
    Round(str(tmp_path)).complete(CHANGELOG)

    Round(str(tmp_path)).complete(CHANGELOG)

    assert snapshot(tmp_path) == COMPLETE_FILES


def test_complete_appends_after_an_earlier_round_s_changelog(tmp_path):
    (tmp_path / "settled.md").write_text("## Spec review\n\nRound 1 of 2\n")

    Round(str(tmp_path)).complete("## Spec review\n\nRound 2 of 2")

    assert (tmp_path / "settled.md").read_text() == (
        "## Spec review\n\nRound 1 of 2\n## Spec review\n\nRound 2 of 2\n")


APPLIED_LOG = "the body of issue #14\nthe changelog comment on issue #14\n"
LANDED = "the body of issue #14; the changelog comment on issue #14"


def test_complete_s_steps_stop_at_the_first_that_fails(tmp_path, capsys):
    applying_over_waiting(tmp_path)
    (tmp_path / "fundamental.md").unlink()
    (tmp_path / "fundamental.md").mkdir()

    died_of(capsys, lambda: Round(str(tmp_path)).complete(CHANGELOG))

    assert not (tmp_path / "round-complete").exists()
    assert (tmp_path / "apply-answer").exists()
    assert (tmp_path / "settled.md").read_text() == CHANGELOG + "\n"


def test_complete_that_fails_names_the_writes_its_applied_log_records(tmp_path, capsys):
    applying_over_waiting(tmp_path)
    (tmp_path / "applied.log").write_text(APPLIED_LOG)
    (tmp_path / "fundamental.md").unlink()
    (tmp_path / "fundamental.md").mkdir()

    code, _, err = died_of(capsys, lambda: Round(str(tmp_path)).complete(CHANGELOG))

    assert (code, err) == (1, "orch: could not remove %s/fundamental.md - every GitHub write"
                              " landed and settled.md is appended: %s\n" % (tmp_path, LANDED))


def test_answer_clear_removes_the_answer_and_every_file_copy(tmp_path):
    applying_over_waiting(tmp_path)
    (tmp_path / "apply-host-fallbacks.copy").write_text("h\n")

    Round(str(tmp_path)).clear_answer()

    assert sorted(snapshot(tmp_path)) == ["fundamental.md"]


def test_answer_clear_that_fails_names_the_writes_its_applied_log_records(tmp_path, capsys):
    (tmp_path / "apply-answer").mkdir()
    (tmp_path / "applied.log").write_text(APPLIED_LOG)

    code, _, err = died_of(capsys, lambda: Round(str(tmp_path)).clear_answer())

    assert (code, err) == (1, "orch: could not remove %s/apply-answer - every GitHub write"
                              " landed: %s\n" % (tmp_path, LANDED))


# --- applied.log ------------------------------------------------------------------------


def test_logged_records_nothing_with_no_applied_log(tmp_path):
    assert Round(str(tmp_path)).logged("the body of issue #14") is False


# --- the saved answer ---------------------------------------------------------------


GIVEN_ANSWER = [
    '1A, 2 "quoted", 3 it\'s', "--round", "1/2", "--reasons", "reasons.md",
    "--tickets", "1, 3", "--ticket-reasons", "ticket reasons.md", "--issue", "14",
    "--host-fallbacks", "hosts.md",
]
LOADED_ANSWER = [
    '1A, 2 "quoted", 3 it\'s', "--round", "1/2", "--reasons", "round/apply-reasons.copy",
    "--tickets", "1, 3", "--ticket-reasons", "round/apply-ticket-reasons.copy", "--issue", "14",
    "--host-fallbacks", "round/apply-host-fallbacks.copy",
]


@pytest.fixture
def answer_files(tmp_path, monkeypatch):
    """Source files for a saved answer, in tmp_path as the working
    directory, beside its round directory `round`."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "round").mkdir()
    write_files(tmp_path, {"reasons.md": "1 no\n", "ticket reasons.md": "2 later\n",
                           "hosts.md": "- none\n"})
    return tmp_path


def test_answer_save_then_load_gives_back_the_arguments_with_the_copies(answer_files):
    Round("round").save_answer(FILE_OPTIONS, GIVEN_ANSWER)

    assert Round("round").load_answer() == LOADED_ANSWER
    assert (answer_files / "round" / "apply-reasons.copy").read_text() == "1 no\n"
    assert (answer_files / "round" / "apply-ticket-reasons.copy").read_text() == "2 later\n"
    assert (answer_files / "round" / "apply-host-fallbacks.copy").read_text() == "- none\n"


@pytest.mark.parametrize("content", [None, "'unclosed \n", "directory"],
                         ids=["missing", "unbalanced", "directory"])
def test_answer_load_refuses_a_missing_unbalanced_or_unreadable_answer(tmp_path, capsys, content):
    if content == "directory":
        (tmp_path / "apply-answer").mkdir()
    elif content is not None:
        (tmp_path / "apply-answer").write_text(content)

    code, _, err = died_of(capsys, lambda: Round(str(tmp_path)).load_answer())

    assert (code, err) == (1, "orch: %s/apply-answer is unreadable - rerun the round\n" % tmp_path)


# --- the rounds directory, the reset and the round count -------------------------------


@pytest.mark.parametrize("directory, inside", [
    ("/r/.orchestrator/spec-rounds/1", True),
    ("/r/.orchestrator/spec-rounds/1/", True),
    ("/r/.orchestrator/spec-rounds", False),
    ("/r/.orchestrator/spec-rounds-x/1", False),
])
def test_a_directory_is_in_the_flow_only_under_the_rounds_directory(directory, inside):
    assert spec_round.in_flow(directory, "/r/.orchestrator/spec-rounds") is inside


def seeded(directory):
    (directory / "sub").mkdir(parents=True)
    (directory / "sub" / "changelog.md").write_text("stale\n")
    (directory / "spec.md").write_text("stale\n")
    (directory / "map-implementability.md").write_text("map\n")
    (directory / "settled.md").write_text("settled\n")


def test_dir_reset_leaves_only_a_round_token(tmp_path):
    seeded(tmp_path / "14")

    spec_round.dir_reset(str(tmp_path / "14"))

    assert reset_round_files(tmp_path / "14") == {}


def test_dir_reset_with_carry_keeps_only_the_map_and_the_settled_file(tmp_path):
    seeded(tmp_path / "14")

    spec_round.dir_reset(str(tmp_path / "14"), carry=True)

    assert reset_round_files(tmp_path / "14") == {"map-implementability.md": b"map\n",
                                                  "settled.md": b"settled\n"}


@pytest.mark.parametrize("removed, kept", [
    (("map-implementability.md",), ["settled.md"]),
    (("map-implementability.md", "settled.md"), []),
], ids=["no-map", "neither"])
def test_dir_reset_with_carry_keeps_each_carried_file_only_when_it_exists(
        tmp_path, removed, kept):
    seeded(tmp_path / "14")
    for name in removed:
        (tmp_path / "14" / name).unlink()

    spec_round.dir_reset(str(tmp_path / "14"), carry=True)

    assert sorted(reset_round_files(tmp_path / "14")) == kept


@pytest.mark.parametrize("carry", [False, True])
def test_dir_reset_creates_a_directory_never_there(tmp_path, carry):
    spec_round.dir_reset(str(tmp_path / "a" / "14"), carry=carry)

    assert reset_round_files(tmp_path / "a" / "14") == {}


@pytest.mark.parametrize("carry", [False, True])
def test_each_dir_reset_writes_a_round_token_of_its_own(tmp_path, carry):
    spec_round.dir_reset(str(tmp_path / "14"))
    first = (tmp_path / "14" / "round-token").read_text()

    spec_round.dir_reset(str(tmp_path / "14"), carry=carry)

    assert (tmp_path / "14" / "round-token").read_text() != first


def test_dir_reset_that_cannot_write_the_round_token_dies_naming_the_directory(
        tmp_path, capsys, monkeypatch):
    def full(path, mode):
        raise OSError(errno.ENOSPC, "No space left on device", path)
    monkeypatch.setattr("orch.common.open", full, raising=False)

    code, _, err = died_of(capsys, lambda: spec_round.dir_reset(str(tmp_path / "14")))

    assert (code, err) == (1, "orch: could not reset the round directory %s/14\n" % tmp_path)


def test_dir_reset_that_cannot_make_the_directory_dies_naming_it(tmp_path, capsys):
    (tmp_path / "a").write_text("a file\n")

    code, _, err = died_of(capsys, lambda: spec_round.dir_reset(str(tmp_path / "a" / "14")))

    assert (code, err) == (1, "orch: could not reset the round directory %s/a/14\n" % tmp_path)


@pytest.mark.parametrize("arg, k, n", [("1/2", 1, 2), ("2/2", 2, 2), ("10/12", 10, 12)])
def test_count_parse_reads_a_round_and_the_round_count(arg, k, n):
    assert spec_round.count_parse(arg) == (k, n)


@pytest.mark.parametrize("arg", ["", "1", "0/2", "01/2", "a/2"])
def test_count_parse_refuses_what_is_not_two_positive_whole_numbers(capsys, arg):
    code, _, err = died_of(capsys, lambda: spec_round.count_parse(arg))

    assert (code, err) == (1, "orch: want <k>/<n>, a round and the round count, two positive"
                              " whole numbers, got: %s\n" % arg)
