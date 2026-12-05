"""Tests for orch.hooks.session_start: SessionStart with source "clear"
(/clear on Claude Code, /new on Junie) keeps the session ID but wipes the
context, so the session's planning markers go with it; compact, startup and
resume keep them."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from conftest import agy_event, hook_marker, start_event
from orch.hooks import session_start

KINDS = ("grilling", "planning")


def make_markers(hook_env, session):
    """Writes both of <session>'s markers into <hook_env>'s TMPDIR."""
    for kind in KINDS:
        hook_marker(hook_env["TMPDIR"], kind, session).write_text("")


def markers_present(hook_env, session):
    """How many of <session>'s two markers are in <hook_env>'s TMPDIR."""
    return sum(hook_marker(hook_env["TMPDIR"], kind, session).exists() for kind in KINDS)


def test_clear_removes_the_session_s_grilling_and_planning_markers(hook_env):
    make_markers(hook_env, "ss1")

    assert session_start.main(start_event("clear", "ss1"), hook_env) == ("", "", 0)
    assert markers_present(hook_env, "ss1") == 0


def test_clear_on_junie_removes_the_markers_too(hook_env):
    make_markers(hook_env, "ss1")

    session_start.main(start_event("clear", "ss1", cwd="/home/u/.junie", project_path="/repo"),
                       hook_env)

    assert markers_present(hook_env, "ss1") == 0


@pytest.mark.parametrize("source", ["compact", "startup", "resume", ""])
def test_any_other_source_leaves_both_markers_and_prints_nothing(hook_env, source):
    make_markers(hook_env, "ss1")

    assert session_start.main(start_event(source, "ss1"), hook_env) == ("", "", 0)
    assert markers_present(hook_env, "ss1") == 2


def test_with_no_session_id_no_marker_is_removed(hook_env):
    make_markers(hook_env, "")
    make_markers(hook_env, "ss2")

    assert session_start.main(start_event("clear", None), hook_env) == ("", "", 0)
    assert markers_present(hook_env, "") + markers_present(hook_env, "ss2") == 4


def test_another_session_s_markers_stay_in_place(hook_env):
    make_markers(hook_env, "ss3")

    session_start.main(start_event("clear", "ss4"), hook_env)

    assert markers_present(hook_env, "ss3") == 2


def test_clear_with_no_marker_present_exits_0_silently(hook_env):
    assert session_start.main(start_event("clear", "ss1"), hook_env) == ("", "", 0)


@pytest.mark.skipif(os.geteuid() == 0, reason="root deletes in any directory")
def test_a_failed_deletion_still_exits_0_silently(hook_env):
    make_markers(hook_env, "ro1")
    Path(hook_env["TMPDIR"]).chmod(0o500)
    try:
        answer = session_start.main(start_event("clear", "ro1"), hook_env)
    finally:
        Path(hook_env["TMPDIR"]).chmod(0o700)

    assert answer == ("", "", 0)
    assert markers_present(hook_env, "ro1") == 2


@pytest.mark.parametrize("text", ["not json", "[1,2]"])
def test_a_payload_that_is_no_object_fails_open(hook_env, text):
    assert session_start.main(text, hook_env) == ("", "", 0)


# --- Antigravity --------------------------------------------------------------


@pytest.fixture
def agy_env(hook_env):
    """hook_env as hook.py hands it a hook it runs with `--host antigravity`."""
    return dict(hook_env, ORCH_HOOK_HOST="antigravity")


def test_on_antigravity_a_root_session_start_removes_both_its_markers(agy_env):
    make_markers(agy_env, "c1")

    assert session_start.main(agy_event("SessionStart", "c1"), agy_env) == ("", "", 0)
    assert markers_present(agy_env, "c1") == 0


def test_on_antigravity_a_subagent_s_session_start_leaves_its_root_s_markers(agy_env):
    make_markers(agy_env, "c1")

    assert session_start.main(agy_event("SessionStart", "sub", root="c1"), agy_env) == \
        ("", "", 0)
    assert markers_present(agy_env, "c1") == 2


def test_on_antigravity_a_session_start_with_no_ids_removes_no_marker(agy_env):
    make_markers(agy_env, "")

    assert session_start.main('{"hookEventName":"SessionStart"}', agy_env) == ("", "", 0)
    assert markers_present(agy_env, "") == 2


@pytest.mark.skipif(os.geteuid() == 0, reason="root deletes in any directory")
def test_on_antigravity_a_failed_deletion_still_exits_0_silently(agy_env):
    make_markers(agy_env, "ro2")
    Path(agy_env["TMPDIR"]).chmod(0o500)
    try:
        answer = session_start.main(agy_event("SessionStart", "ro2"), agy_env)
    finally:
        Path(agy_env["TMPDIR"]).chmod(0o700)

    assert answer == ("", "", 0)
    assert markers_present(agy_env, "ro2") == 2
