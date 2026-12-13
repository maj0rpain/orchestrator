"""Tests for orch.host: host detection, command wording, and session-end blocks."""
from __future__ import annotations

import pytest

from orch import host


@pytest.mark.parametrize("env, expected", [
    ({}, ""),
    ({"CLAUDECODE": "1"}, "claude"),
    ({"CLAUDECODE": "0"}, ""),
    ({"JUNIE_SHIM_PATH": "/j/shim", "CLAUDECODE": "1"}, "junie"),
    ({"ANTIGRAVITY_AGENT": "1", "JUNIE_SHIM_PATH": "/j", "CLAUDECODE": "1"}, "antigravity"),
    ({"ORCHESTRATOR_HOST": "claude", "ANTIGRAVITY_AGENT": "1"}, "claude"),
], ids=[
    "empty",
    "claudecode",
    "claudecode-zero",
    "junie-over-claude",
    "antigravity-over-junie-and-claude",
    "override-claude-over-antigravity",
])
def test_host_detect(env, expected):
    assert host.host_detect(env) == expected


@pytest.mark.parametrize("env, expected", [
    ({"CLAUDECODE": "1"}, "/orchestrator:next"),
    ({"ORCHESTRATOR_HOST": "junie"}, "/orchestrator:next (or orch-flow's Next phase section)"),
    ({}, "/orchestrator:next (or orch-flow's Next phase section)"),
], ids=["claude", "junie", "empty"])
def test_flow_cmd(env, expected):
    assert host.flow_cmd(env, "next") == expected


@pytest.mark.parametrize("env, expected", [
    ({"CLAUDECODE": "1"}, "/clear, then /orchestrator:next"),
    ({"ORCHESTRATOR_HOST": "junie"}, "/new, then ask for the next phase with /orch-flow"),
    ({"ANTIGRAVITY_AGENT": "1"}, "/clear, then ask for the next phase with /orch-flow"),
    ({}, "a fresh session, then /orchestrator:next (or orch-flow's Next phase section)"),
    ({"ORCHESTRATOR_HOST": "vim"},
     "a fresh session, then /orchestrator:next (or orch-flow's Next phase section)"),
], ids=["claude", "junie", "antigravity", "empty", "unknown-host"])
def test_next_phase_cmd(env, expected):
    assert host.next_phase_cmd(env) == expected


def test_finding_triage_cmd_on_antigravity():
    assert host.finding_triage_cmd({"ANTIGRAVITY_AGENT": "1"}) == (
        "/orchestrator:finding-triage (or the orch-finding-triage skill)"
    )


def test_print_next_block_on_antigravity(capsys):
    host.print_next_block({"ANTIGRAVITY_AGENT": "1"}, "Paused.")
    assert capsys.readouterr() == (
        "Paused.\n\n  Next: /clear, then ask for the next phase with /orch-flow\n",
        "",
    )


def test_known_host_is_the_detected_hosts_row():
    assert host.known_host({"CLAUDECODE": "1"}) is host.HOSTS["claude"]


@pytest.mark.parametrize("env", [
    {},
    {"ORCHESTRATOR_HOST": "vim", "CLAUDECODE": "1"},
], ids=["no-signal", "unknown-override"])
def test_known_host_is_none_with_no_host_or_an_unknown_one(env):
    assert host.known_host(env) is None
