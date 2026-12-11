"""The Branch record module (orch.branch_record): a plugin-made branch's
whole branch.<b>.orchestrator-* record, read in one go and written through
one setter, over FakeGit's local config - what is recorded and what reads
back, never which git run made it - with the branch kinds the record
carries and the issue a flow or quick branch name gives."""
from __future__ import annotations

import pytest

from orch.branch_record import (BranchRecord, branch_issue_of, branch_record, branch_record_key,
                                branch_record_set)
from orch.git import FakeGit

from conftest import died_of

B = "orch/12-foo"


def recording(branch=B, **values):
    """A FakeGit whose local config records <values> for <branch>, each a
    field of its record named as the record names it."""
    return FakeGit(local_config=[("branch.%s.orchestrator-%s" % (branch, field.replace("_", "-")),
                                  value) for field, value in values.items()])


@pytest.mark.parametrize("field, key", [
    ("base", "branch.orch/12-foo.orchestrator-base"),
    ("base_sha", "branch.orch/12-foo.orchestrator-base-sha"),
    ("pr", "branch.orch/12-foo.orchestrator-pr"),
    ("retired", "branch.orch/12-foo.orchestrator-retired"),
    ("ticket_parent", "branch.orch/12-foo.orchestrator-ticket-parent"),
])
def test_a_record_field_is_spelled_as_its_branch_s_orchestrator_key(field, key):
    assert branch_record_key(B, field) == key


def test_a_branch_s_record_reads_every_field_it_records():
    git = recording(base="main", base_sha="abc123", pr="41", ticket_parent="orch/9-bar",
                    retired="true")

    assert branch_record(git, B) == BranchRecord(B, base="main", base_sha="abc123", pr="41",
                                                 ticket_parent="orch/9-bar", retired=True)


def test_a_branch_recording_nothing_reads_an_empty_record():
    assert branch_record(FakeGit(), B) == BranchRecord(B, None, None, None, None, False)


@pytest.mark.parametrize("value, base", [("  main \t", "main"), ("", None), ("   ", None),
                                         (None, None)],
                         ids=["padded", "empty", "whitespace-only", "valueless"])
def test_a_recorded_value_reads_stripped_and_a_blank_one_reads_as_none(value, base):
    assert branch_record(recording(base=value), B).base == base


@pytest.mark.parametrize("value, retired", [("true", True), (" true\n", True), ("false", False),
                                            ("yes", False), ("TRUE", False), (None, False)],
                         ids=["true", "padded-true", "false", "yes", "upper-case", "valueless"])
def test_a_branch_is_retired_only_when_its_record_says_true(value, retired):
    assert branch_record(recording(retired=value), B).retired is retired


def test_a_config_that_cannot_be_read_dies_rather_than_read_as_an_empty_record(capsys):
    git = FakeGit(local_config=[("branch.%s.orchestrator-base" % B, "main")],
                  config_read_fails=["local"])

    assert died_of(capsys, lambda: branch_record(git, B)) == (
        1, "", "orch: cannot read local git config\n")


def test_a_branch_name_with_regex_characters_reads_its_own_record_and_no_neighbour_s():
    name = "quick/1-a.b+c"
    git = FakeGit(local_config=[
        ("branch.quick/1-aXbbc.orchestrator-pr", "7"),
        ("branch.quick/1-a.b+c-2.orchestrator-base", "dev"),
        ("branch.xquick/1-a.b+c.orchestrator-retired", "true"),
        ("branch.quick/1-a.b+c.orchestrator-base", "main"),
        ("branch.quick/1-a.b+c.orchestrator-base-shaX", "nope"),
    ])

    assert branch_record(git, name) == BranchRecord(name, base="main")


# --- the write -------------------------------------------------------------------------


def test_a_record_written_reads_back_and_lands_under_its_keys():
    git = FakeGit()

    assert branch_record_set(git, B, base="main", base_sha="abc123", pr="41",
                             ticket_parent="orch/9-bar", retired=True) is None
    assert git.config_regexp("local", "orchestrator-") == {
        "branch.orch/12-foo.orchestrator-base": "main",
        "branch.orch/12-foo.orchestrator-base-sha": "abc123",
        "branch.orch/12-foo.orchestrator-pr": "41",
        "branch.orch/12-foo.orchestrator-ticket-parent": "orch/9-bar",
        "branch.orch/12-foo.orchestrator-retired": "true",
    }
    assert branch_record(git, B) == BranchRecord(B, "main", "abc123", "41", "orch/9-bar", True)


def test_a_write_leaves_the_fields_it_was_not_given_as_recorded():
    git = recording(base="main", pr="41")

    assert branch_record_set(git, B, base_sha="abc123") is None
    assert branch_record(git, B) == BranchRecord(B, base="main", base_sha="abc123", pr="41")


def test_a_base_write_that_fails_leaves_the_base_sha_unwritten():
    git = FakeGit(config_write_fails=[("local", "branch.orch/12-foo.orchestrator-base")])

    failure = branch_record_set(git, B, base="main", base_sha="abc123")

    assert failure is not None and "could not lock config file" in failure.stderr
    assert branch_record(git, B) == BranchRecord(B)


def test_a_base_sha_write_that_fails_after_the_base_wrote_leaves_the_base_and_says_so():
    git = FakeGit(config_write_fails=[("local", "branch.orch/12-foo.orchestrator-base-sha")])

    failure = branch_record_set(git, B, base="main", base_sha="abc123")

    assert failure is not None and "could not lock config file" in failure.stderr
    assert branch_record(git, B) == BranchRecord(B, base="main")


@pytest.mark.parametrize("fields", [
    {"base": "main", "forked_from": "orch/9-bar"},
    {"base": "main", "retired": False},
    {"base": "main", "retired": "true"},
    {"base": "main", "pr": None},
    {"base": "main", "pr": 41},
], ids=["unknown-field", "retired-false", "retired-string", "none", "non-string"])
def test_a_write_given_a_field_the_record_cannot_hold_raises_with_nothing_written(fields):
    git = FakeGit()

    with pytest.raises(TypeError):
        branch_record_set(git, B, **fields)
    assert git.config_regexp("local", "orchestrator-") == {}


# --- branch kinds ----------------------------------------------------------------------


@pytest.mark.parametrize("name, values, kind", [
    (B, {"ticket_parent": "orch/12-foo", "base": "main"}, "ticket"),
    (B, {"ticket_parent": "orch/12-foo"}, "ticket"),
    (B, {"base": "main"}, "flow"),
    (B + "-redo-2", {"base": "main"}, "flow"),
    ("orch/x-foo", {"base": "main"}, "quick"),
    ("quick/12-foo", {"base": "main"}, "quick"),
    ("feature", {"base": "main"}, "quick"),
    (B, {}, "foreign"),
    (B, {"pr": "41", "retired": "true"}, "foreign"),
], ids=["ticket-with-base", "ticket", "flow", "redo", "orch-not-a-flow-name", "quick",
        "any-name", "foreign", "foreign-with-pr"])
def test_a_branch_s_kind_is_read_from_its_record_and_its_name(name, values, kind):
    assert branch_record(recording(name, **values), name).kind == kind


@pytest.mark.parametrize("name, values, records", [
    (B, {"base": "main"}, True),
    ("quick/12-foo", {"base": "main"}, True),
    (B, {}, False),
    (B, {"base": "main", "ticket_parent": "orch/12-foo"}, False),
    (B, {"ticket_parent": "orch/12-foo"}, False),
], ids=["flow", "quick", "foreign", "ticket-with-base", "ticket"])
def test_only_a_flow_or_quick_branch_records_a_base(name, values, records):
    assert branch_record(recording(name, **values), name).records_base is records


@pytest.mark.parametrize("name, issue", [
    ("orch/12-foo", "12"), ("quick/7-bar-baz", "7"), ("orch/12-foo-redo-1", "12"),
    ("orch/12", None), ("orch/12-", None), ("orch/-foo", None), ("orch/1x-foo", None),
    ("quick/", None), ("feature/12-foo", None), ("12-foo", None),
])
def test_a_flow_or_quick_branch_name_gives_its_issue(name, issue):
    assert branch_issue_of(name) == issue
