"""The round module's Round and its module functions, against the golden
round directories of spec_round/ (ADR-0067) and its saved-answer lines, and
against round directories under tmp_path, checked by the files they leave,
their `orch:` messages and their exits, as bash's spec_round_* functions
answered - save the `stranded` state and the rule that only a regular
round-complete file marks a round complete, both new since the bash cutover
(#4751).

spec_round/states/<name>/ each hold the round files of one state and an
`expected` file naming it; spec_round/answer/ holds the arguments apply
saves (given), what a load reads back (args), and the line each language's
writer writes (python-written, and bash-written, the line bash
spec_round_answer_save wrote before it went with the bash spec-review module)."""
from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest

from orch import spec_round
from orch.spec_round import Round, RoundState
from conftest import died_of, snapshot, unreadable, write_files

GOLDEN = Path(__file__).resolve().parent / "spec_round"
STATES = sorted(path.name for path in (GOLDEN / "states").iterdir())
ROOT_USER = os.geteuid() == 0
FILE_OPTIONS = ("--reasons", "--ticket-reasons", "--host-fallbacks")


def golden_files(name):
    """The round files of the golden state directory <name>, by name, with
    their bytes - its expected file left out."""
    directory = GOLDEN / "states" / name
    return {path.name: path.read_bytes() for path in directory.iterdir()
            if path.name != "expected"}


def lines(name):
    return (GOLDEN / "answer" / name).read_text().splitlines()


# --- the round's state ---------------------------------------------------------


@pytest.mark.parametrize("name", STATES)
def test_each_golden_round_directory_reads_as_its_expected_state(name):
    directory = GOLDEN / "states" / name

    assert Round(str(directory)).state().value == (directory / "expected").read_text().strip()


def test_a_missing_round_directory_is_open(tmp_path):
    assert Round(str(tmp_path / "nowhere")).state() == RoundState.OPEN


def test_a_round_holding_fundamental_md_is_held_whatever_its_state():
    assert Round(str(GOLDEN / "states" / "applying-over-waiting")).held()
    assert not Round(str(GOLDEN / "states" / "applying")).held()


@pytest.mark.parametrize("name", ["apply-answer", "fundamental.md", "round-complete"])
def test_a_dangling_symlink_at_a_round_file_is_no_round_file_as_bash_s_test_e_reads_it(
        tmp_path, name):
    os.symlink(str(tmp_path / "nowhere"), str(tmp_path / name))

    assert Round(str(tmp_path)).state() == RoundState.OPEN


def test_a_directory_at_round_complete_is_no_complete_marker(tmp_path):
    (tmp_path / "round-complete").mkdir()

    assert Round(str(tmp_path)).state() == RoundState.OPEN


def test_a_round_whose_fundamental_md_is_a_dangling_symlink_is_not_held(tmp_path):
    os.symlink(str(tmp_path / "nowhere"), str(tmp_path / "fundamental.md"))

    assert not Round(str(tmp_path)).held()


def test_hold_leaves_the_waiting_golden_s_files(tmp_path):
    blocks = golden_files("waiting")["fundamental.md"].decode()

    Round(str(tmp_path)).hold(blocks)

    assert snapshot(tmp_path) == golden_files("waiting")
    assert Round(str(tmp_path)).state() == RoundState.WAITING


def test_hold_writes_the_blocks_byte_for_byte_with_their_trailing_blank_line(tmp_path):
    Round(str(tmp_path)).hold("@@ item 1\nbody\n\n")

    assert (tmp_path / "fundamental.md").read_bytes() == b"@@ item 1\nbody\n\n"


# --- the round's local tail -------------------------------------------------------

CHANGELOG = golden_files("complete")["settled.md"].decode().rstrip("\n")


def applying_over_waiting(directory):
    """<directory> as a held round's resumed apply leaves it before its tail:
    the saved answer, a file copy and fundamental.md."""
    for name, data in golden_files("applying-over-waiting").items():
        (directory / name).write_bytes(data)
    (directory / "apply-reasons.copy").write_text("reasons\n")


def test_complete_leaves_the_complete_golden_s_files(tmp_path):
    applying_over_waiting(tmp_path)

    Round(str(tmp_path)).complete(CHANGELOG)

    assert snapshot(tmp_path) == golden_files("complete")
    assert Round(str(tmp_path)).state() == RoundState.COMPLETE


def test_complete_run_again_appends_the_changelog_once(tmp_path):
    applying_over_waiting(tmp_path)
    Round(str(tmp_path)).complete(CHANGELOG)

    Round(str(tmp_path)).complete(CHANGELOG)

    assert snapshot(tmp_path) == golden_files("complete")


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


@pytest.mark.skipif(ROOT_USER, reason="root reads any file")
@pytest.mark.parametrize("log, mode, want", [
    ("", 0o600, "nothing"),
    ("the body of issue #14\n", 0, "unknown (could not read {d}/applied.log)"),
], ids=["empty", "unreadable"])
def test_the_already_landed_text_of_an_unreadable_applied_log_is_unknown(tmp_path, log, mode,
                                                                        want):
    (tmp_path / "applied.log").write_text(log)
    (tmp_path / "applied.log").chmod(mode)

    assert Round(str(tmp_path)).landed() == want.format(d=tmp_path)


def test_logged_dies_naming_an_applied_log_that_exists_but_cannot_be_read(tmp_path, capsys,
                                                                         monkeypatch):
    (tmp_path / "applied.log").write_text("the body of issue #14\n")
    unreadable(monkeypatch, "%s/applied.log" % tmp_path)

    assert died_of(capsys, lambda: Round(str(tmp_path)).logged("the body of issue #14")) == (
        1, "", "orch: could not read %s/applied.log\n" % tmp_path)


def test_logged_records_nothing_with_no_applied_log(tmp_path):
    assert Round(str(tmp_path)).logged("the body of issue #14") is False


# --- the saved answer ---------------------------------------------------------------


@pytest.fixture
def answer_files(tmp_path, monkeypatch):
    """The golden answer's source files, in tmp_path as the working
    directory, beside its round directory `round`."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "round").mkdir()
    write_files(tmp_path, {"reasons.md": "1 no\n", "ticket reasons.md": "2 later\n",
                           "hosts.md": "- none\n"})
    return tmp_path


def test_answer_save_writes_the_golden_python_line_and_the_file_copies(answer_files):
    Round("round").save_answer(FILE_OPTIONS, lines("given"))

    assert (answer_files / "round" / "apply-answer").read_bytes() \
        == (GOLDEN / "answer" / "python-written").read_bytes()
    assert (answer_files / "round" / "apply-ticket-reasons.copy").read_text() == "2 later\n"
    assert (answer_files / "round" / "apply-host-fallbacks.copy").read_text() == "- none\n"


@pytest.mark.parametrize("writer", ["bash-written", "python-written"])
def test_answer_load_reads_each_golden_line_as_the_saved_arguments(tmp_path, writer):
    shutil.copyfile(str(GOLDEN / "answer" / writer), str(tmp_path / "apply-answer"))

    assert Round(str(tmp_path)).load_answer() == lines("args")


def test_answer_save_then_load_gives_back_the_arguments_with_the_copies(answer_files):
    Round("round").save_answer(FILE_OPTIONS, lines("given"))

    assert Round("round").load_answer() == lines("args")


@pytest.mark.parametrize("line", [
    "$'1A\\n2B' --round 1/2 \n",
    "1A --reasons $'a\\tb' \n",
], ids=["first", "later"])
def test_answer_load_refuses_a_line_bash_wrote_in_ansi_c_quotes(tmp_path, capsys, line):
    (tmp_path / "apply-answer").write_text(line)

    code, out, err = died_of(capsys, lambda: Round(str(tmp_path)).load_answer())

    assert (code, out) == (1, "")
    assert err == "orch: %s/apply-answer is unreadable - rerun the round\n" % tmp_path


@pytest.mark.parametrize("line, args", [
    ("\\$\\'x --round 1/2 \n", ["$'x", "--round", "1/2"]),
    ("'$'\"'\"'x' \n", ["$'x"]),
    ("a\\ \\$\\'b \n", ["a $'b"]),
], ids=["escaped", "single-quoted", "mid-word"])
def test_answer_load_reads_a_quoted_or_escaped_dollar_quote_as_text(tmp_path, line, args):
    (tmp_path / "apply-answer").write_text(line)

    assert Round(str(tmp_path)).load_answer() == args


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
    ("/r/.orchestrator/spec-rounds/1/deeper", True),
    ("/r/.orchestrator/spec-rounds", False),
    ("/r/.orchestrator/spec-rounds/", False),
    ("/r/.orchestrator/spec-rounds-x/1", False),
    ("/r/.orchestrator/spec-review/14", False),
])
def test_a_directory_is_in_the_flow_only_under_the_rounds_directory(directory, inside):
    assert spec_round.in_flow(directory, "/r/.orchestrator/spec-rounds") is inside


def seeded(directory):
    (directory / "sub").mkdir(parents=True)
    (directory / "sub" / "changelog.md").write_text("stale\n")
    (directory / "spec.md").write_text("stale\n")
    (directory / "map-implementability.md").write_text("map\n")
    (directory / "settled.md").write_text("settled\n")


def test_dir_reset_wipes_the_directory_whole(tmp_path):
    seeded(tmp_path / "14")

    spec_round.dir_reset(str(tmp_path / "14"))

    assert os.listdir(str(tmp_path / "14")) == []


def test_dir_reset_with_carry_keeps_only_the_map_and_the_settled_file(tmp_path):
    seeded(tmp_path / "14")

    spec_round.dir_reset(str(tmp_path / "14"), carry=True)

    assert snapshot(tmp_path / "14") == {"map-implementability.md": b"map\n",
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

    assert sorted(os.listdir(str(tmp_path / "14"))) == kept


@pytest.mark.parametrize("carry", [False, True])
def test_dir_reset_creates_a_directory_never_there(tmp_path, carry):
    spec_round.dir_reset(str(tmp_path / "a" / "14"), carry=carry)

    assert os.listdir(str(tmp_path / "a" / "14")) == []


def test_dir_reset_that_cannot_make_the_directory_dies_naming_it(tmp_path, capsys):
    (tmp_path / "a").write_text("a file\n")

    code, _, err = died_of(capsys, lambda: spec_round.dir_reset(str(tmp_path / "a" / "14")))

    assert (code, err) == (1, "orch: could not reset the round directory %s/a/14\n" % tmp_path)


@pytest.mark.parametrize("arg, k, n", [("1/2", 1, 2), ("2/2", 2, 2), ("10/12", 10, 12)])
def test_count_parse_reads_a_round_and_the_round_count(arg, k, n):
    assert spec_round.count_parse(arg) == (k, n)


@pytest.mark.parametrize("arg", ["", "1", "0/2", "01/2", "1/02", "a/2", "1/2/3", "-1/2", "1/",
                                 "1/0", "1/b", "/2", "1 /2"])
def test_count_parse_refuses_what_is_not_two_positive_whole_numbers(capsys, arg):
    code, _, err = died_of(capsys, lambda: spec_round.count_parse(arg))

    assert (code, err) == (1, "orch: want <k>/<n>, a round and the round count, two positive"
                              " whole numbers, got: %s\n" % arg)
