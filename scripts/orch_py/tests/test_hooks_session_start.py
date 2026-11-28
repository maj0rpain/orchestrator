"""Tests for orch.hooks.session_start: SessionStart with source "clear"
(/clear on Claude Code, /new on Junie) keeps the session ID but wipes the
context, so the session's planning markers go with it; compact, startup and
resume keep them."""
from __future__ import annotations

import json
import os

import pytest

from orch.hooks import session_start

KINDS = ("grilling", "planning")


def start_event(source, session="ss1", **more):
    """A SessionStart payload."""
    fields = {"hook_event_name": "SessionStart", "cwd": "/repo", "source": source}
    if session is not None:
        fields["session_id"] = session
    fields.update(more)
    return json.dumps(fields)


def make_markers(tmp_path, session):
    """Writes both of <session>'s markers into tmp_path."""
    for kind in KINDS:
        (tmp_path / ("orchestrator-%s-%s" % (kind, session))).write_text("")


def markers_present(tmp_path, session):
    """How many of <session>'s two markers are in tmp_path."""
    return sum((tmp_path / ("orchestrator-%s-%s" % (kind, session))).exists() for kind in KINDS)


def test_clear_removes_the_session_s_grilling_and_planning_markers(tmp_path):
    make_markers(tmp_path, "ss1")

    assert session_start.main(start_event("clear"), {"TMPDIR": str(tmp_path)}) == ("", "", 0)
    assert markers_present(tmp_path, "ss1") == 0


def test_clear_on_junie_removes_the_markers_too(tmp_path):
    make_markers(tmp_path, "ss1")

    session_start.main(start_event("clear", cwd="/home/u/.junie", project_path="/repo"),
                       {"TMPDIR": str(tmp_path)})

    assert markers_present(tmp_path, "ss1") == 0


@pytest.mark.parametrize("source", ["compact", "startup", "resume", ""])
def test_any_other_source_leaves_both_markers_and_prints_nothing(tmp_path, source):
    make_markers(tmp_path, "ss1")

    assert session_start.main(start_event(source), {"TMPDIR": str(tmp_path)}) == ("", "", 0)
    assert markers_present(tmp_path, "ss1") == 2


def test_with_no_session_id_no_marker_is_removed(tmp_path):
    make_markers(tmp_path, "")
    make_markers(tmp_path, "ss2")

    assert session_start.main(start_event("clear", session=None),
                              {"TMPDIR": str(tmp_path)}) == ("", "", 0)
    assert markers_present(tmp_path, "") + markers_present(tmp_path, "ss2") == 4


def test_another_session_s_markers_stay_in_place(tmp_path):
    make_markers(tmp_path, "ss3")

    session_start.main(start_event("clear", session="ss4"), {"TMPDIR": str(tmp_path)})

    assert markers_present(tmp_path, "ss3") == 2


def test_clear_with_no_marker_present_exits_0_silently(tmp_path):
    assert session_start.main(start_event("clear"), {"TMPDIR": str(tmp_path)}) == ("", "", 0)


@pytest.mark.skipif(os.geteuid() == 0, reason="root deletes in any directory")
def test_a_failed_deletion_still_exits_0_silently(tmp_path):
    make_markers(tmp_path, "ro1")
    tmp_path.chmod(0o500)
    try:
        answer = session_start.main(start_event("clear", session="ro1"),
                                    {"TMPDIR": str(tmp_path)})
    finally:
        tmp_path.chmod(0o700)

    assert answer == ("", "", 0)
    assert markers_present(tmp_path, "ro1") == 2


@pytest.mark.parametrize("text", ["not json", "[1,2]"])
def test_a_payload_that_is_no_object_fails_open(tmp_path, text):
    assert session_start.main(text, {"TMPDIR": str(tmp_path)}) == ("", "", 0)
