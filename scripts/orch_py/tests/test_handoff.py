"""The handoffs a phase has due and those a step back makes stale, the
retire a redo sets the stale ones aside with, and the read of several
handoffs review known-items makes, in each Handoff store - and the flow's
issue a store is bound to when it is made."""
from __future__ import annotations

import tempfile

import pytest

from conftest import (AUTOPILOT_ONLY, GH_502, died_of, fake, flow_state, orch_files, state_json,
                      unwritable_temp_file)
from orch.handoff import Readiness, handoff_store, handoffs_due, handoffs_written_from


def test_the_handoffs_due_at_a_phase_are_those_of_every_row_up_to_it():
    assert handoffs_due("spec") == ["01-plan.md"]
    assert handoffs_due("review") == ["01-plan.md", "02-spec.md", "03-implement.md"]
    assert handoffs_due("plan") == []


def test_the_handoffs_a_step_back_makes_stale_are_those_its_phase_or_a_later_one_wrote():
    assert handoffs_written_from("plan") == ["01-plan.md", "02-spec.md", "03-implement.md"]
    assert handoffs_written_from("spec") == ["02-spec.md", "03-implement.md"]
    assert handoffs_written_from("implement") == ["03-implement.md"]
    assert handoffs_written_from("review") == []
    assert handoffs_written_from("done") == []


def no_gh():
    raise AssertionError("the file adapter reaches no gh")


def test_the_file_retire_moves_each_named_handoff_there_into_its_label_s_folder(root):
    directory = orch_files(root, "handoff", "01-plan.md", "02-spec.md")

    handoff_store({}, str(root), no_gh).retire("pre-redo-1", ["02-spec.md", "03-implement.md"])

    assert sorted(str(p.relative_to(directory)) for p in directory.rglob("*.md")) == [
        "01-plan.md", "pre-redo-1/02-spec.md"]


def test_the_file_retire_refuses_a_folder_already_holding_a_named_handoff(root, capsys):
    directory = orch_files(root, "handoff", "02-spec.md", "03-implement.md")
    (directory / "pre-redo-1").mkdir()
    (directory / "pre-redo-1" / "03-implement.md").write_text("an earlier attempt's")

    assert died_of(capsys, lambda: handoff_store({}, str(root), no_gh).retire(
        "pre-redo-1", ["02-spec.md", "03-implement.md"])) == (
        1, "", "orch: %s/pre-redo-1 already holds a retired handoff - refusing to overwrite it\n"
        % directory)
    assert sorted(p.name for p in directory.glob("*.md")) == ["02-spec.md", "03-implement.md"]
    assert (directory / "pre-redo-1" / "03-implement.md").read_text() == "an earlier attempt's"


RETIRED_TEXT = "Retired by an orchestrator redo: this handoff described work the redo sets aside.\n"
ALL_HANDOFFS = ["01-plan.md", "02-spec.md", "03-implement.md"]


def retired_comment(stem):
    """The comment the comment retire posts for the handoff <stem>."""
    return "<!-- orch:handoff %s retired -->\n" % stem + RETIRED_TEXT


def handoff_comments(seed, *bodies):
    """An autopilot flow's issue #7, carrying each of <bodies> as a
    comment, in order."""
    seed.issue(7, "open")
    for body in bodies:
        seed.comment(7, "someone", "2026-01-01T00:00:00Z", body)


def test_the_comment_retire_posts_a_retired_comment_for_each_live_handoff_alone(
        root, seed):
    flow_state(root, "review", 7)
    handoff_comments(seed, "<!-- orch:handoff 02-spec -->\nthe spec",
                     "<!-- orch:handoff 03-implement -->\nthe attempt",
                     retired_comment("03-implement"))

    handoff_store(AUTOPILOT_ONLY, str(root), lambda: fake(seed)).retire(
        "pre-redo-1", ALL_HANDOFFS)

    assert seed.comments_of(7)[3:] == [retired_comment("02-spec")]
    assert seed.comment_reads() == 1
    assert not (root / ".orchestrator" / "handoff").exists()


def test_the_comment_retire_dies_naming_the_comments_already_posted_and_a_rerun_ends_it(
        root, seed, capsys):
    flow_state(root, "review", 7)
    handoff_comments(seed, "<!-- orch:handoff 01-plan -->\nthe plan",
                     "<!-- orch:handoff 02-spec -->\nthe spec",
                     "<!-- orch:handoff 03-implement -->\nthe attempt")
    seed.fail_after("adapter_issue_comment", 1, GH_502)

    assert died_of(capsys, lambda: handoff_store(
        AUTOPILOT_ONLY, str(root), lambda: fake(seed)).retire("pre-redo-1", ALL_HANDOFFS)) == (
        1, "", "orch: could not retire the 02-spec handoff on issue #7: HTTP 502: Bad Gateway"
        " - comments posted: 01-plan; the recorded phase is unchanged, so a re-run retires"
        " the rest\n")
    seed.unfail()
    handoff_store(AUTOPILOT_ONLY, str(root), lambda: fake(seed)).retire(
        "pre-redo-1", ALL_HANDOFFS)

    assert seed.comments_of(7)[3:] == [
        retired_comment("01-plan"), retired_comment("02-spec"), retired_comment("03-implement")]


def test_the_comment_retire_s_first_failed_post_names_no_comment_posted(root, seed, capsys):
    flow_state(root, "review", 7)
    handoff_comments(seed, "<!-- orch:handoff 03-implement -->\nthe attempt")
    seed.fail("adapter_issue_comment", GH_502)

    assert died_of(capsys, lambda: handoff_store(
        AUTOPILOT_ONLY, str(root), lambda: fake(seed)).retire(
            "pre-redo-1", ["03-implement.md"]))[2] == (
        "orch: could not retire the 03-implement handoff on issue #7: HTTP 502: Bad Gateway"
        " - comments posted: none; the recorded phase is unchanged, so a re-run retires"
        " the rest\n")


def second_fails(failing):
    """A temp-file maker whose first call makes a real temp file and whose
    later ones run <failing>."""
    calls = []

    def mkstemp():
        calls.append(None)
        return tempfile.mkstemp() if len(calls) == 1 else failing()
    return mkstemp


@pytest.mark.parametrize("written, death", [
    (False, "could not create a temp file for the retired 02-spec handoff comment"),
    (True, "could not write the retired 02-spec handoff comment"),
], ids=["not made", "not written"])
def test_the_comment_retire_s_temp_file_death_names_the_comments_already_posted(
        root, seed, capsys, tmp_path, written, death):
    flow_state(root, "review", 7)
    handoff_comments(seed, "<!-- orch:handoff 01-plan -->\nthe plan",
                     "<!-- orch:handoff 02-spec -->\nthe spec")
    unwritable = unwritable_temp_file(tmp_path)

    def failing():
        if not written:
            raise OSError("no temp directory")
        return unwritable()

    assert died_of(capsys, lambda: handoff_store(
        AUTOPILOT_ONLY, str(root), lambda: fake(seed)).retire(
            "pre-redo-1", ALL_HANDOFFS, mkstemp=second_fails(failing)))[2] == (
        "orch: %s on issue #7 - comments posted: 01-plan; the recorded phase is unchanged, so a"
        " re-run retires the rest\n" % death)
    assert seed.comments_of(7)[2:] == [retired_comment("01-plan")]


def test_the_comment_retire_dies_with_gh_s_reason_when_the_comments_cannot_be_read(
        root, seed, capsys):
    flow_state(root, "review", 7)
    handoff_comments(seed)
    seed.fail("adapter_issue_comments", GH_502)

    assert died_of(capsys, lambda: handoff_store(
        AUTOPILOT_ONLY, str(root), lambda: fake(seed)).retire(
            "pre-redo-1", ["03-implement.md"])) == (
        1, "", "orch: gh could not read the comments of issue #7: HTTP 502: Bad Gateway\n")


def test_the_comment_retire_requires_the_recorded_issue_even_with_no_handoff_named(
        root, capsys):
    flow_state(root, "review", None)

    assert died_of(capsys, lambda: handoff_store(
        AUTOPILOT_ONLY, str(root), no_gh).retire("pre-redo-1", [])) == (
        1, "", "orch: no issue recorded in state - the spec phase must publish one first\n")


def test_the_comment_retire_with_no_handoff_named_reads_no_comment(root):
    flow_state(root, "review", 7)

    handoff_store(AUTOPILOT_ONLY, str(root), no_gh).retire("pre-redo-1", [])


# --- read_many, the read of several handoffs review known-items makes -------


IMPLEMENT_THEN_PLAN = ["03-implement.md", "01-plan.md"]


def test_the_file_read_many_answers_each_handoff_file_in_name_order(root):
    directory = orch_files(root, "handoff", "01-plan.md", "03-implement.md")

    assert handoff_store({}, str(root), no_gh).read_many(IMPLEMENT_THEN_PLAN, "") == [
        "%s/03-implement.md" % directory, "%s/01-plan.md" % directory]


def test_the_file_read_many_refuses_the_first_missing_file_as_read_does(root, capsys):
    directory = orch_files(root, "handoff")

    assert died_of(capsys, lambda: handoff_store({}, str(root), no_gh).read_many(
        IMPLEMENT_THEN_PLAN, "before leaving the review phase")) == (
        1, "", "orch: handoff not found: %s/03-implement.md - write it before leaving the review"
        " phase\n" % directory)


def comment_read_many(root, seed, hint=""):
    """The comment adapter's read_many of the implement then the plan
    handoff, for the flow on issue #7 in <root>."""
    return handoff_store(AUTOPILOT_ONLY, str(root), lambda: fake(seed)).read_many(
        IMPLEMENT_THEN_PLAN, hint)


def test_the_comment_read_many_copies_each_live_handoff_in_name_order_from_one_read(
        root, seed):
    flow_state(root, "review", 7)
    handoff_comments(seed, "<!-- orch:handoff 01-plan -->\nthe plan",
                     "<!-- orch:handoff 03-implement -->\nthe attempt")

    paths = comment_read_many(root, seed)

    scratch = root / ".orchestrator" / "scratch"
    assert paths == [str(scratch / "03-implement.md"), str(scratch / "01-plan.md")]
    assert [open(path).read() for path in paths] == ["the attempt\n", "the plan\n"]
    assert seed.comment_reads() == 1


def test_the_comment_read_many_refuses_a_missing_second_handoff_as_read_does(
        root, seed, capsys):
    flow_state(root, "review", 7)
    handoff_comments(seed, "<!-- orch:handoff 03-implement -->\nthe attempt")
    scratch = orch_files(root, "scratch", "01-plan.md")

    assert died_of(capsys, lambda: comment_read_many(root, seed, "the plan")) == (
        1, "", "orch: issue #7 has no 01-plan handoff comment - post it with handoff post"
        " the plan\n")
    assert sorted(p.name for p in scratch.iterdir()) == ["03-implement.md"]


def test_the_comment_read_many_refuses_a_missing_first_handoff_copying_neither(
        root, seed, capsys):
    flow_state(root, "review", 7)
    handoff_comments(seed, "<!-- orch:handoff 01-plan -->\nthe plan")
    scratch = orch_files(root, "scratch", "01-plan.md", "03-implement.md")

    assert died_of(capsys, lambda: comment_read_many(root, seed)) == (
        1, "", "orch: issue #7 has no 03-implement handoff comment\n")
    assert list(scratch.iterdir()) == []


def test_the_comment_read_many_dies_with_gh_s_reason_leaving_no_copy(root, seed, capsys):
    flow_state(root, "review", 7)
    handoff_comments(seed, "<!-- orch:handoff 01-plan -->\nthe plan",
                     "<!-- orch:handoff 03-implement -->\nthe attempt")
    seed.fail("adapter_issue_comments", GH_502)
    scratch = orch_files(root, "scratch", "03-implement.md")

    assert died_of(capsys, lambda: comment_read_many(root, seed)) == (
        1, "", "orch: gh could not read the comments of issue #7: HTTP 502: Bad Gateway\n")
    assert list(scratch.iterdir()) == []


def test_the_comment_read_many_exits_1_at_an_unwritable_first_copy_copying_no_later_one(
        root, seed, capsys):
    flow_state(root, "review", 7)
    handoff_comments(seed, "<!-- orch:handoff 01-plan -->\nthe plan",
                     "<!-- orch:handoff 03-implement -->\nthe attempt")
    scratch = orch_files(root, "scratch", "01-plan.md")
    (scratch / "03-implement.md").mkdir()

    assert died_of(capsys, lambda: comment_read_many(root, seed)) == (
        1, "", "orch: could not write %s\n" % (scratch / "03-implement.md"))
    assert not (scratch / "01-plan.md").exists()


# --- the bound issue, the one place every method gets the flow's issue from --


def bound(root, issue, seed=None):
    """A comment store for the checkout at <root>, bound to <issue>, reading
    <seed>'s store through the gh fake - reaching no gh with no <seed>."""
    gh_of = (lambda: fake(seed)) if seed else no_gh
    return handoff_store(AUTOPILOT_ONLY, str(root), gh_of, issue_of=lambda: issue)


def test_a_comment_store_bound_to_an_issue_retires_on_it_with_no_flow_state(root, seed):
    handoff_comments(seed, "<!-- orch:handoff 03-implement -->\nthe attempt")

    bound(root, "7", seed).retire("pre-redo-1", ["03-implement.md"])

    assert seed.comments_of(7)[1:] == [retired_comment("03-implement")]


def test_a_comment_store_on_the_default_reads_the_flow_state_once_across_its_calls(
        root, seed):
    flow_state(root, "review", 7)
    handoff_comments(seed, "<!-- orch:handoff 03-implement -->\nthe attempt")
    store = handoff_store(AUTOPILOT_ONLY, str(root), lambda: fake(seed))
    store.retire("pre-redo-1", [])
    state_json(root).unlink()

    store.retire("pre-redo-1", ["03-implement.md"])

    assert seed.comments_of(7)[1:] == [retired_comment("03-implement")]


def test_a_comment_store_made_with_no_flow_state_reads_no_issue(root):
    store = handoff_store(AUTOPILOT_ONLY, str(root), no_gh)

    assert store.fetched("02-spec.md") == (
        str(root / ".orchestrator" / "scratch" / "02-spec.md"), False)


def test_a_comment_store_bound_to_an_issue_reads_many_of_its_handoffs_with_no_flow_state(
        root, seed):
    handoff_comments(seed, "<!-- orch:handoff 01-plan -->\nthe plan",
                     "<!-- orch:handoff 03-implement -->\nthe attempt")

    paths = bound(root, "7", seed).read_many(IMPLEMENT_THEN_PLAN, "")

    assert [open(path).read() for path in paths] == ["the attempt\n", "the plan\n"]


def test_a_comment_store_bound_to_an_empty_issue_is_not_ready_naming_no_issue(root):
    assert bound(root, "").ready() == (
        Readiness.NOT_READY, "autopilot session, but no issue is recorded - the handoff"
        " comments cannot be read.")


NO_ISSUE = "orch: no issue recorded in state - the spec phase must publish one first\n"


@pytest.mark.parametrize("call", [
    lambda store: store.retire("pre-redo-1", ["03-implement.md"]),
    lambda store: store.path("review"),
    lambda store: store.invalid("02-spec.md", "then run phase advance again"),
    lambda store: store.read_many(IMPLEMENT_THEN_PLAN, ""),
], ids=["retire", "path", "invalid", "read_many"])
def test_a_comment_store_bound_to_an_empty_issue_dies_naming_no_issue_recorded(
        root, capsys, call):
    assert died_of(capsys, lambda: call(bound(root, ""))) == (1, "", NO_ISSUE)


def test_the_file_store_needs_no_flow_state_to_read_and_retire_its_handoffs(root):
    directory = orch_files(root, "handoff", "01-plan.md", "03-implement.md")
    store = handoff_store({}, str(root), no_gh)

    assert store.ready() == (Readiness.READY, "")
    assert store.read("01-plan.md", "") == "%s/01-plan.md" % directory
    assert store.read_many(IMPLEMENT_THEN_PLAN, "") == [
        "%s/03-implement.md" % directory, "%s/01-plan.md" % directory]
    store.retire("pre-redo-1", ["03-implement.md"])
    assert (directory / "pre-redo-1" / "03-implement.md").is_file()
