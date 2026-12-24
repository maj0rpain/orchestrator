"""The spec-review noun's begin verb and its top-level refusal, run
in-process against FakeGit, with the checkout, its state.json and its
.orchestrator/spec-review/<n>/ directory under tmp_path, each checked by its
stdout, its exit code, its `orch:` message and the files it leaves - as the
bash spec-review begin answered, but for the round token, which bash never
wrote."""
from __future__ import annotations

import pytest

from conftest import flow_state, orch_spec_review, reset_round_files, state_json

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


def begin(root, *args, env=None):
    return orch_spec_review(root, "begin", *args, env=env)


# --- the refusals before anything is written ----------------------------------


@pytest.mark.parametrize("args", [(), ("14", "--carry-map")], ids=["none", "unknown-flag"])
def test_begin_refuses_anything_but_a_number_and_carry_with_the_usage(root, capsys, args):
    seed_review(root)

    assert begin(root, *args) == 1

    assert capsys.readouterr() == ("", USAGE)
    assert (review_dir(root) / "spec.md").read_text() == "stale\n"


@pytest.mark.parametrize("args", [("abc",), ("../14",)])
def test_begin_refuses_an_issue_that_is_not_a_plain_number(root, capsys, args):
    seed_review(root)

    assert begin(root, *args) == 1

    assert capsys.readouterr() == (
        "", "orch: issue must be a plain issue number, got: %s\n" % args[0])
    assert (review_dir(root) / "spec.md").read_text() == "stale\n"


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


def test_a_flow_at_a_phase_outside_the_flow_s_phases_is_refused_pointing_at_doctor(root, capsys):
    flow_state(root, "bogus", 14)
    seed_review(root)

    assert begin(root, "14") == 1

    assert capsys.readouterr() == (
        "", "orch: the active flow holds issue #14 at phase 'bogus', which is not a flow phase"
            " - refusing to review it; run orch.sh doctor --flow\n")
    assert (review_dir(root) / "spec.md").read_text() == "stale\n"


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
