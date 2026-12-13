"""The review-record module's (orch.review_record) terminal-state read,
flat-record fallback during a mid-redo transition, and redo-midway predicate."""
from __future__ import annotations

import pytest

from conftest import hold_flow
from orch.review_record import (redo_midway, review_flat_record_gone, review_terminal_record,
                                review_terminal_state)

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
def test_review_terminal_state_classifies_each_record_state(tmp_path, i, budget, text, expected):
    root = tmp_path / "repo"
    review = root / ".orchestrator" / "review"
    review.mkdir(parents=True)
    if text is not None:
        (review / ("iteration-%02d.md" % int(i))).write_text(text)

    assert review_terminal_state(str(root), i, budget) == expected


def test_review_terminal_state_reports_unreadable_review_directory(tmp_path):
    root = tmp_path / "repo"
    (root / ".orchestrator").mkdir(parents=True)
    (root / ".orchestrator" / "review").write_text("not a directory\n")

    assert review_terminal_state(str(root), "2", "5") == (
        ["unreadable", "cannot create the review directory %s/.orchestrator/review" % root, ""], 1)


def test_the_terminal_record_is_the_flat_one_else_falls_back_mid_redo(tmp_path):
    root = tmp_path / "repo"
    hold_flow(root, slug="x", phase="review", issue=7, branch="orch/7-x-redo-1", redo_count=1)
    retired = root / ".orchestrator" / "review" / "pre-redo-1" / "iteration-02.md"
    retired.parent.mkdir(parents=True)
    retired.write_text("## Terminal state\nstop - CI is red\n")

    assert review_terminal_record(str(root), "2") == str(retired)
    assert review_terminal_state(str(root), "2", "5") == (["stop", "CI is red"], 0)

    flat = root / ".orchestrator" / "review" / "iteration-02.md"
    flat.write_text("## Terminal state\nready\n")
    assert review_terminal_record(str(root), "2") == str(flat)


@pytest.mark.parametrize("i", ["0", "x"])
def test_an_iteration_not_above_zero_has_no_flat_record_to_be_gone(tmp_path, i):
    assert review_flat_record_gone(str(tmp_path), i) is False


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
