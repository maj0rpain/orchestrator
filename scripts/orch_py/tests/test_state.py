"""`orch.sh state get [<key>]` and `orch.sh state set <key> <value>`, called
in-process through the state module's run in a checkout root under tmp_path
holding a tmp_path state.json - the cases of the deleted bash state
sections, each message and exit code as the bash state noun had it: get with
and without a key, each key's default, the missing and unreadable state file;
set on each settable key with its coercion, the refusal of an owned and an
unknown key, the usage line, a failed write and an unreadable file; the
unknown-op refusal. On an unreadable state.json `state get <key>` and `state
set` die with STATE_UNREADABLE_MSG, where bash passed jq's parse error
through: the conversion's one departure from parity. `state get` with no key
on one that cannot be opened prints cat's error, as bash did."""
from __future__ import annotations

import json
import os

import pytest

from conftest import CLAUDE, PINNED_CLOCK, PINNED_STAMP, hold_flow, outcome, state_json, write
from orch import state
from orch.cli import run_context
from orch.git_fake import FakeGit

NO_FLOW = ("orch: no active flow (.orchestrator/state.json not found). Run /orchestrator:start"
           " first.\n")
UNREADABLE = "orch: state.json cannot be read - run orch.sh doctor --flow\n"


def orch_state(capsys, root, *argv):
    """`orch.sh state <argv>` in-process, in a context made at the checkout at
    <root>, in Claude Code's plain session: (exit code, stdout, stderr)."""
    context = run_context(FakeGit(toplevel=str(root)), CLAUDE, str(root))
    return outcome(capsys, lambda: state.run(list(argv), context, clock=lambda: PINNED_CLOCK))


def a_flow(root, **fields):
    """<root>'s state.json, a flow named state at review with <fields> over
    it: its path."""
    return hold_flow(root, **dict({"slug": "state", "phase": "review", "issue": None}, **fields))


def state_of(root):
    """<root>'s state.json, read."""
    return json.loads(state_json(root).read_text())


# --- state get -------------------------------------------------------------------------


def test_get_prints_a_key_s_value(root, capsys):
    a_flow(root, budget="unbounded")

    assert orch_state(capsys, root, "get", "budget") == (0, "unbounded\n", "")


def test_get_prints_a_number_and_a_boolean_as_json_prints_them(root, capsys):
    a_flow(root, issue=42, flake_rerun_used=True)

    assert [orch_state(capsys, root, "get", key)[1] for key in ("issue", "flake_rerun_used")] \
        == ["42\n", "true\n"]


def test_get_reads_a_stored_false_back_as_false_not_the_key_s_default(root, capsys):
    a_flow(root, budget=False)

    assert orch_state(capsys, root, "get", "budget") == (0, "false\n", "")


@pytest.mark.parametrize("key, default", [
    ("iteration", "0"), ("host_fallbacks", "false"), ("budget", "")])
def test_an_absent_key_reads_as_its_default(root, capsys, key, default):
    """A state file written by an older flow lacks keys a fresh one seeds;
    each key still reads back as what an absent value has always meant."""
    hold_flow(root, other=1)

    assert orch_state(capsys, root, "get", key) == (0, default + "\n", "")


def test_get_of_a_key_outside_the_table_is_refused_as_an_unknown_state_key(root, capsys):
    a_flow(root)

    assert orch_state(capsys, root, "get", "nonsense") == (
        1, "", "orch: unknown state key: nonsense\n")


@pytest.mark.parametrize("argv", [("get",), ()], ids=["get", "bare"])
def test_get_with_no_key_prints_the_whole_file_as_it_stands(root, capsys, argv):
    write(root, ".orchestrator/state.json", raw='{"slug": "s",\n  "phase":"spec"}\n')

    assert orch_state(capsys, root, *argv) == (0, '{"slug": "s",\n  "phase":"spec"}\n', "")


def test_get_with_no_key_prints_an_unreadable_file_too(root, capsys):
    write(root, ".orchestrator/state.json", raw="not json\n")

    assert orch_state(capsys, root, "get") == (0, "not json\n", "")


@pytest.mark.parametrize("argv", [("get", "phase"), ("set", "budget", "3")],
                         ids=["get-key", "set"])
def test_a_missing_state_file_is_refused_as_no_active_flow(root, capsys, argv):
    assert orch_state(capsys, root, *argv) == (1, "", NO_FLOW)


def test_get_of_a_key_on_an_unreadable_file_dies_as_unreadable(root, capsys):
    write(root, ".orchestrator/state.json", raw="not json\n")

    assert orch_state(capsys, root, "get", "budget") == (1, "", UNREADABLE)


# --- state set -------------------------------------------------------------------------


@pytest.mark.parametrize("key, value, stored", [
    ("budget", "3", 3), ("issue", "null", None), ("flake_rerun_used", "true", True),
    ("budget", "unbounded", "unbounded"), ("budget", "12\n", "12\n")],
    ids=["number", "null", "true", "string", "digits-and-newline"])
def test_set_coerces_json_literals_digits_and_strings(root, capsys, key, value, stored):
    """null, true and false as JSON literals, all digits a number, anything
    else a string - digits with a trailing newline included (#711)."""
    a_flow(root)

    assert orch_state(capsys, root, "set", key, value) == (0, "", "")
    assert state_of(root)[key] == stored


def test_set_stamps_updated_and_leaves_the_rest_of_state_json_intact(root, capsys):
    a_flow(root, updated="2020-01-01T00:00:00Z", iteration=2)

    orch_state(capsys, root, "set", "budget", "3")

    assert state_of(root) == {"slug": "state", "phase": "review", "issue": None,
                              "updated": PINNED_STAMP, "iteration": 2, "budget": 3}


def test_set_refuses_phase_naming_phase_advance_as_its_owner_in_full(root, capsys):
    a_flow(root)
    before = state_json(root).read_text()

    assert orch_state(capsys, root, "set", "phase", "review") == (1, "", (
        "orch: state set refuses phase: use phase advance (review ready and redo also move it)"
        "\n"))
    assert state_json(root).read_text() == before


@pytest.mark.parametrize("key, owner", [
    ("branch", "branch create records it"),
    ("pr", "pr open records it"),
    ("bogus", "settable keys are issue, budget, flake_rerun_used")])
def test_set_refuses_a_key_naming_what_owns_it(root, capsys, key, owner):
    a_flow(root)
    before = state_json(root).read_text()

    assert orch_state(capsys, root, "set", key, "1") == (
        1, "", "orch: state set refuses %s: %s\n" % (key, owner))
    assert state_json(root).read_text() == before


def test_set_without_exactly_a_key_and_a_value_prints_its_usage(root, capsys):
    a_flow(root)

    assert orch_state(capsys, root, "set", "budget") == (
        1, "", "orch: usage: orch.sh state set <key> <value>\n")


def test_set_on_an_unreadable_file_dies_as_unreadable_leaving_it_as_it_was(root, capsys):
    write(root, ".orchestrator/state.json", raw="not json\n")

    assert orch_state(capsys, root, "set", "budget", "3") == (1, "", UNREADABLE)
    assert state_json(root).read_text() == "not json\n"
    assert os.listdir(str(state_json(root).parent)) == ["state.json"]
