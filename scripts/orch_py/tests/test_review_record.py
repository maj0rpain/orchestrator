"""The review-record module's (orch.review_record) terminal-state read,
review_terminal: its answer's word, detail and record, the lines and status
derived from them, the flat-record fallback during a mid-redo transition and
the flow state reads it makes; and the redo-midway predicate."""
from __future__ import annotations

import pytest

from conftest import hold_flow, record
from orch import review_record
from orch.checkout import BoundCheckout
from orch.git_fake import FakeGit
from orch.review_record import redo_midway, review_terminal

def handle(root):
    """The handle of the checkout at <root>, a Path, through a FakeGit."""
    return BoundCheckout.at(FakeGit(), str(root))


def relative(root):
    """The handle of the checkout at <root>, a Path, handed as the relative
    root <root>'s name, which only its FakeGit, made at <root>'s parent,
    resolves."""
    return BoundCheckout.at(FakeGit(toplevel=str(root.parent)), root.name)


MALFORMED = [
    "malformed",
    "expected: first line 'ready', or 'stop' with its reason after a separator (-, –, —, :) or"
    " on the lines below",
]


@pytest.mark.parametrize("i, budget, text, expected", [
    ("0", "5", None, (["none"], 1)),
    ("3", "5", None, (["pending"], 1)),
    ("5", "5", None, (["interrupted"], 1)),
    ("5", "5", "## Terminal state\n\n  \t\n\n## Notes\nafter\n", (["interrupted"], 1)),
    ("2", "5", "## Terminal state\n\nready\n\n## Notes\nafter\n", (["ready"], 0)),
    ("2", "5", "## Terminal state\nstop\n## Notes\nafter\n", (["stop"], 0)),
    ("2", "5", "## Terminal state\nstop - CI is red\n## Notes\nafter\n",
     (["stop", "CI is red"], 0)),
    ("2", "5", "## Terminal state\nstop—CI is red\n", (["stop", "CI is red"], 0)),
    ("2", "5", "## Terminal state\nstop\nthe base sync failed\n\n  twice\n\n## Notes\nafter\n",
     (["stop", "the base sync failed", "", "  twice"], 0)),
    ("2", "5", "## Terminal state\nstop CI failed\n", (MALFORMED, 1)),
    ("2", "5", "## Terminal state\r\n\r\nready\r\n\r\n## Notes\r\nafter\r\n", (["ready"], 0)),
    ("2", "5", "## Terminal state\r\nstop\r\nthe base sync failed\r\n\r\n  twice\r\n",
     (["stop", "the base sync failed", "", "  twice"], 0)),
], ids=["iteration-0", "missing-before-budget", "missing-at-budget", "empty-section", "ready",
        "stop-bare", "stop-hyphen", "stop-em-dash", "stop-reason-below", "malformed",
        "crlf-ready", "crlf-stop-reason-below"])
def test_review_terminal_classifies_each_record_state(tmp_path, i, budget, text, expected):
    root = tmp_path / "repo"
    review = root / ".orchestrator" / "review"
    review.mkdir(parents=True)
    flat = review / ("iteration-%02d.md" % int(i))
    if text is not None:
        flat.write_text(text)

    terminal = review_terminal(handle(root), i, budget)

    assert (terminal.lines, terminal.status) == expected
    assert terminal.record == ("" if i == "0" else str(flat))


def test_review_terminal_answers_unreadable_for_a_review_directory_it_cannot_make(
        tmp_path):
    root = tmp_path / "repo"
    (root / ".orchestrator").mkdir(parents=True)
    (root / ".orchestrator" / "review").write_text("not a directory\n")
    message = "cannot create the review directory %s/.orchestrator/review" % root

    terminal = review_terminal(handle(root), "2", "5")

    assert (terminal.lines, terminal.status) == (["unreadable", message, ""], 1)
    assert (terminal.word, terminal.detail, terminal.record) == ("unreadable", message, "")


@pytest.fixture
def state_reads(monkeypatch):
    """The Review record module's own flow state reads, counted: a list
    that grows by one per read, each read delegated to the real one."""
    reads = []
    real = review_record.flow_state_get_many

    def counted(*args):
        reads.append(args)
        return real(*args)
    monkeypatch.setattr(review_record, "flow_state_get_many", counted)
    return reads


def test_the_terminal_record_is_the_flat_one_else_falls_back_mid_redo(tmp_path,
                                                                      state_reads):
    root = tmp_path / "repo"
    hold_flow(root, slug="x", phase="review", issue=7, branch="orch/7-x-redo-1", redo_count=1)
    retired = record(root, 2, raw="## Terminal state\nstop - CI is red\n", under="pre-redo-1")

    assert review_terminal(handle(root), "2", "5") == ("stop", "CI is red", str(retired))
    assert len(state_reads) == 1

    flat = record(root, 2, raw="## Terminal state\nready\n")
    assert review_terminal(handle(root), "2", "5") == ("ready", "", str(flat))
    assert len(state_reads) == 1


def test_a_state_handed_over_is_used_without_reading_flow_state(tmp_path, state_reads):
    root = tmp_path / "repo"
    hold_flow(root, slug="x", phase="review", issue=7, branch="orch/7-x", redo_count=0)
    retired = record(root, 2, raw="## Terminal state\nready\n", under="pre-redo-1")
    state = {"issue": "7", "slug": "x", "branch": "orch/7-x-redo-1", "redo_count": "1"}

    assert review_terminal(handle(root), "2", "5", state) == ("ready", "", str(retired))
    assert state_reads == []


def test_a_failed_state_read_counts_as_no_redo_in_progress(tmp_path, state_reads):
    root = tmp_path / "repo"
    hold_flow(root)
    (root / ".orchestrator" / "state.json").write_text("[]\n")
    record(root, 2, raw="## Terminal state\nready\n", under="pre-redo-1")
    flat = root / ".orchestrator" / "review" / "iteration-02.md"

    assert review_terminal(handle(root), "2", "5") == ("pending", "", str(flat))
    assert len(state_reads) == 1


def test_an_empty_state_handed_over_counts_as_no_redo_in_progress(tmp_path, state_reads):
    root = tmp_path / "repo"
    hold_flow(root, slug="x", phase="review", issue=7, branch="orch/7-x-redo-1", redo_count=1)
    record(root, 2, raw="## Terminal state\nready\n", under="pre-redo-1")
    flat = root / ".orchestrator" / "review" / "iteration-02.md"

    assert review_terminal(handle(root), "2", "5", {}) == ("pending", "", str(flat))
    assert state_reads == []


@pytest.mark.parametrize("redo, under, named", [
    ({}, "", "repo/.orchestrator/review/iteration-02.md"),
    ({"branch": "orch/7-x-redo-1", "redo_count": 1}, "pre-redo-1",
     "repo/.orchestrator/review/pre-redo-1/iteration-02.md"),
], ids=["flat", "retired"])
def test_a_relative_root_s_record_is_read_at_the_directory_and_named_under_the_root(
        tmp_path, redo, under, named):
    root = tmp_path / "repo"
    hold_flow(root, slug="x", phase="review", issue=7, **redo)
    record(root, 2, raw="## Terminal state\nstop - CI is red\n", under=under)

    assert review_terminal(relative(root), "2", "5") == ("stop", "CI is red", named)


def test_a_redo_is_midway_while_the_branch_is_its_count_s_redo_name():
    assert redo_midway("12", "foo", "orch/12-foo-redo-2", "2") == "2"


@pytest.mark.parametrize("branch, redo_count", [
    ("orch/12-foo-redo-2", "0"),
    ("orch/12-foo-redo-1", "2"),
    ("orch/12-foo", "2"),
], ids=["no-redo", "other-count", "flow-branch"])
def test_a_redo_is_not_midway_unless_its_count_is_above_zero_and_the_branch_is_its_name(
        branch, redo_count):
    assert redo_midway("12", "foo", branch, redo_count) is None


def test_a_slug_that_merely_ends_in_a_redo_name_is_not_midway():
    assert redo_midway("12", "foo-redo-1", "orch/12-foo-redo-1", "1") is None
