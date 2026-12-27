"""The spec-review noun's begin verb and its top-level refusal, run
in-process against FakeGit, with the checkout, its state.json, its git
exclude file and its .orchestrator/spec-review/<n>/ directory under tmp_path,
each checked by its stdout, its exit code, its `orch:` message and the files
it leaves - as the bash spec-review begin answered, but for the round token,
the git exclude and the check of where the round stands, which bash never
made."""
from __future__ import annotations

import pytest

from conftest import (flow_state, orch_spec_review, refuse, refused_lines, reset_round_files,
                      snapshot, state_json)

USAGE = "orch: usage: orch.sh spec-review begin <n> [--carry]\n"


def review_dir(root, n="14"):
    return root / ".orchestrator" / "spec-review" / n


def seed_review(root):
    """A round directory holding a map, a settled file and the round's other
    files, nested ones included."""
    d = review_dir(root)
    (d / "sub").mkdir(parents=True, exist_ok=True)
    (d / "map-implementability.md").write_text("map\n")
    (d / "settled.md").write_text("## Spec review\nRound 1 of 2\n")
    (d / "spec.md").write_text("stale\n")
    (d / "lens-implementability.md").write_text("stale\n")
    (d / "sub" / "changelog.md").write_text("stale\n")


def left(root, n="14"):
    """What begin left in issue <n>'s directory beside its round token."""
    return reset_round_files(review_dir(root, n))


def exclude_of(root):
    return root / ".git" / "info" / "exclude"


def begin(root, *args, env=None):
    return orch_spec_review(root, "begin", *args, env=env)


# --- the refusals before anything is written ----------------------------------


@pytest.mark.parametrize("args", [(), ("14", "--carry-map")], ids=["none", "unknown-flag"])
def test_begin_refuses_anything_but_a_number_and_carry_with_the_usage(root, capsys, args):
    seed_review(root)

    assert begin(root, *args) == 1

    assert capsys.readouterr() == ("", USAGE)
    assert (review_dir(root) / "spec.md").read_text() == "stale\n"
    assert not exclude_of(root).exists()


@pytest.mark.parametrize("args", [("abc",), ("../14",)])
def test_begin_refuses_an_issue_that_is_not_a_plain_number(root, capsys, args):
    seed_review(root)

    assert begin(root, *args) == 1

    assert capsys.readouterr() == (
        "", "orch: issue must be a plain issue number, got: %s\n" % args[0])
    assert (review_dir(root) / "spec.md").read_text() == "stale\n"
    assert not exclude_of(root).exists()


@pytest.mark.parametrize("op", ["wipe", ""])
def test_an_op_the_noun_does_not_have_is_refused_naming_the_ones_it_does(root, capsys, op):
    assert orch_spec_review(root, *((op,) if op else ())) == 1

    assert capsys.readouterr() == ("", "orch: unknown spec-review op: %s"
                                   " (want begin|check|apply|wait|prompt)\n" % (op or "<none>"))


# --- the flow guard --------------------------------------------------------------

HOLDS = {
    "spec": "the active flow holds issue #14 at phase spec - the flow's own spec phase will"
            " review it; run /orchestrator:next (or orch-flow's Next phase section)",
    "implement": "the active flow holds issue #14 at phase implement - the ticket subagents"
                 " build from this spec, so it cannot change behind the flow; run"
                 " /orchestrator:redo (or orch-flow's Redo section) to step back to the spec"
                 " phase",
    "review": "the active flow holds issue #14 at phase review - the ticket subagents build"
              " from this spec, so it cannot change behind the flow; run /orchestrator:redo (or"
              " orch-flow's Redo section) to step back to the spec phase",
}


@pytest.mark.parametrize("phase", ["spec", "implement", "review"])
def test_an_active_flow_holding_the_issue_refuses_it_naming_the_next_step(root, capsys, phase):
    flow_state(root, phase, 14)
    seed_review(root)
    before = state_json(root).read_bytes()

    assert begin(root, "14") == 1

    assert capsys.readouterr() == ("", "orch: %s\n" % HOLDS[phase])
    assert (review_dir(root) / "spec.md").read_text() == "stale\n"
    assert state_json(root).read_bytes() == before
    assert not exclude_of(root).exists()


def test_a_flow_at_a_phase_outside_the_flow_s_phases_is_refused_pointing_at_doctor(root, capsys):
    flow_state(root, "bogus", 14)
    seed_review(root)

    assert begin(root, "14") == 1

    assert capsys.readouterr() == (
        "", "orch: the active flow holds issue #14 at phase 'bogus', which is not a flow phase"
            " - refusing to review it; run orch.sh doctor --flow\n")
    assert (review_dir(root) / "spec.md").read_text() == "stale\n"
    assert not exclude_of(root).exists()


def test_an_active_flow_on_another_issue_lets_the_issue_through(root, capsys):
    flow_state(root, "implement", 14)
    seed_review(root)
    before = state_json(root).read_bytes()

    assert begin(root, "15") == 0

    assert capsys.readouterr() == ("%s/\n" % review_dir(root, "15"), "")
    assert (review_dir(root) / "spec.md").read_text() == "stale\n"
    assert state_json(root).read_bytes() == before


def test_a_done_flow_holds_nothing(root, capsys):
    flow_state(root, "done", 14)
    seed_review(root)
    before = state_json(root).read_bytes()

    assert begin(root, "14") == 0

    assert capsys.readouterr() == ("%s/\n" % review_dir(root), "")
    assert left(root) == {}
    assert state_json(root).read_bytes() == before


# --- the reset ----------------------------------------------------------------------


def test_with_no_state_json_begin_wipes_the_directory_and_writes_no_state(root, capsys):
    seed_review(root)

    assert begin(root, "14") == 0

    assert capsys.readouterr() == ("%s/\n" % review_dir(root), "")
    assert left(root) == {}
    assert not state_json(root).exists()


def test_a_directory_never_there_is_created_holding_only_a_round_token(root, capsys):
    assert begin(root, "15") == 0

    assert capsys.readouterr().out == "%s/\n" % review_dir(root, "15")
    assert left(root, "15") == {}


def test_carry_keeps_only_the_map_and_the_settled_file_with_their_content(root, capsys):
    seed_review(root)

    assert begin(root, "14", "--carry") == 0

    assert capsys.readouterr() == ("%s/\n" % review_dir(root), "")
    assert left(root) == {"map-implementability.md": b"map\n",
                          "settled.md": b"## Spec review\nRound 1 of 2\n"}


# --- the git exclude ------------------------------------------------------------------

# begin's arguments on round 1 and on a later round.
ROUND_ARGS = pytest.mark.parametrize("args", [("14",), ("14", "--carry")],
                                     ids=["round-1", "carry"])


@ROUND_ARGS
def test_begin_excludes_the_plugin_s_directories(root, capsys, args):
    seed_review(root)

    assert begin(root, *args) == 0

    assert capsys.readouterr() == ("%s/\n" % review_dir(root), "")
    assert exclude_of(root).read_text() == ".orchestrator/\n.scratch/\n"


# --- a round whose apply died -----------------------------------------------------------

BODY_WRITE = "the body of issue #14"
ANSWER = "1A --round 1/2 \n"


@ROUND_ARGS
@pytest.mark.parametrize("answer, applied, landed", [
    (ANSWER, BODY_WRITE + "\n", BODY_WRITE),
    (ANSWER, None, "nothing"),
    ("1A --round '1/2\n", None, "nothing"),
], ids=["a-write-landed", "none-landed", "unreadable-answer"])
def test_a_round_whose_apply_died_is_refused_naming_its_resume_and_how_to_drop_it(
        root, capsys, args, answer, applied, landed):
    seed_review(root)
    directory = review_dir(root)
    (directory / "apply-answer").write_text(answer)
    if applied is not None:
        (directory / "applied.log").write_text(applied)
    before = snapshot(directory)

    assert begin(root, *args) == 1

    assert capsys.readouterr() == ("", refused_lines(
        "%s/apply-answer holds the answer of an apply that died - already landed: %s; run"
        " spec-review apply %s --resume --round <k>/<n> to finish the round, or delete %s and"
        " run spec-review begin again to drop it, along with the settled file and the code map"
        " earlier rounds of the review left there" % (directory, landed, directory, directory)))
    assert snapshot(directory) == before
    assert not exclude_of(root).exists()


# --- an unfinished round whose writes landed with no saved answer -------------------------


def seed_stranded(root):
    """seed_review's round directory, its body write landed and no saved
    answer to resume it from."""
    seed_review(root)
    (review_dir(root) / "applied.log").write_text(BODY_WRITE + "\n")


def started_over(root):
    """The warning that issue 14's stranded round starts over."""
    return ("orch: %s/applied.log records writes that already landed: %s, but no saved answer"
            " resumes them - starting the round over\n" % (review_dir(root), BODY_WRITE))


@pytest.mark.parametrize("args, kept", [
    (("14",), set()),
    (("14", "--carry"), {"map-implementability.md", "settled.md"}),
], ids=["round-1", "carry"])
def test_a_stranded_round_starts_over_with_a_warning_naming_what_landed(
        root, capsys, args, kept):
    seed_stranded(root)

    assert begin(root, *args) == 0

    assert capsys.readouterr() == ("%s/\n" % review_dir(root), started_over(root))
    assert set(left(root)) == kept


def test_an_exclude_file_that_cannot_be_written_stops_begin_before_the_warning_and_the_reset(
        root, capsys):
    seed_stranded(root)
    exclude_of(root).mkdir(parents=True)
    before = snapshot(review_dir(root))

    assert begin(root, "14") == 1

    assert capsys.readouterr() == (
        "", "orch: cannot add .orchestrator/, .scratch/ to the git exclude file %s\n"
            % exclude_of(root))
    assert snapshot(review_dir(root)) == before


def test_a_stranded_round_s_reset_that_fails_has_already_warned_what_landed(
        root, capsys, monkeypatch):
    seed_stranded(root)
    refuse(monkeypatch, "makedirs", review_dir(root))

    assert begin(root, "14") == 1

    assert capsys.readouterr() == (
        "", started_over(root)
        + "orch: could not reset the round directory %s\n" % review_dir(root))


# --- the rounds reset without a word --------------------------------------------------------


@pytest.mark.parametrize("files", [
    {"round-complete": "", "applied.log": BODY_WRITE + "\n"},
    {"fundamental.md": "@@ item 1 fidelity decision B\n"},
], ids=["complete", "waiting"])
def test_a_complete_or_waiting_round_is_reset_with_nothing_on_stderr(root, capsys, files):
    seed_review(root)
    for name, text in files.items():
        (review_dir(root) / name).write_text(text)

    assert begin(root, "14") == 0

    assert capsys.readouterr() == ("%s/\n" % review_dir(root), "")
    assert left(root) == {}
