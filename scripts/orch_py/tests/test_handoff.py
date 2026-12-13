"""The retire a redo sets the stale handoffs aside with, and the read of
several handoffs review known-items makes, in each Handoff store - and the
flow's issue a store is bound to when it is made."""
from __future__ import annotations

from conftest import AUTOPILOT_ONLY, GH_502, died_of, fake, flow_state, orch_files, state_json
from orch.handoff import Readiness, handoff_store


def no_gh():
    raise AssertionError("the file adapter reaches no gh")


# The file retire tests run with no flow state: the file store needs none.


def test_the_file_retire_moves_each_named_handoff_there_into_its_label_s_folder(root):
    directory = orch_files(root, "handoff", "01-plan.md", "02-spec.md")

    handoff_store({}, str(root), no_gh).retire("pre-redo-1", ["02-spec.md", "03-implement.md"])

    assert sorted(str(p.relative_to(directory)) for p in directory.rglob("*.md")) == [
        "01-plan.md", "pre-redo-1/02-spec.md"]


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


def test_the_comment_retire_dies_with_gh_s_reason_when_the_comments_cannot_be_read(
        root, seed, capsys):
    flow_state(root, "review", 7)
    handoff_comments(seed)
    seed.fail("adapter_issue_comments", GH_502)

    assert died_of(capsys, lambda: handoff_store(
        AUTOPILOT_ONLY, str(root), lambda: fake(seed)).retire(
            "pre-redo-1", ["03-implement.md"])) == (
        1, "", "orch: gh could not read the comments of issue #7: HTTP 502: Bad Gateway\n")


# --- read_many, the read of several handoffs review known-items makes -------


IMPLEMENT_THEN_PLAN = ["03-implement.md", "01-plan.md"]


# The file read_many tests run with no flow state: the file store needs none.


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


def test_the_comment_read_many_dies_with_gh_s_reason_leaving_no_copy(root, seed, capsys):
    flow_state(root, "review", 7)
    handoff_comments(seed, "<!-- orch:handoff 01-plan -->\nthe plan",
                     "<!-- orch:handoff 03-implement -->\nthe attempt")
    seed.fail("adapter_issue_comments", GH_502)
    scratch = orch_files(root, "scratch", "03-implement.md")

    assert died_of(capsys, lambda: comment_read_many(root, seed)) == (
        1, "", "orch: gh could not read the comments of issue #7: HTTP 502: Bad Gateway\n")
    assert list(scratch.iterdir()) == []


# --- the bound issue, the one place every method gets the flow's issue from --


def bound(root, issue, seed=None):
    """A comment store for the checkout at <root>, bound to <issue>, reading
    <seed>'s store through the gh fake - reaching no gh with no <seed>."""
    gh_of = (lambda: fake(seed)) if seed else no_gh
    return handoff_store(AUTOPILOT_ONLY, str(root), gh_of, issue=issue)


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


def test_a_comment_store_bound_to_an_empty_issue_dies_naming_no_issue_recorded(root, capsys):
    assert died_of(capsys, lambda: bound(root, "").retire("pre-redo-1", ["03-implement.md"])) == (
        1, "", NO_ISSUE)
