"""Tests for orch.host: host detection, command wording, and session-end blocks."""
from __future__ import annotations

from pathlib import Path

import pytest

from orch import host
from orch.common import file_lines
from orch.docs_lint.markdown import md_section

PLUGIN_ROOT = Path(__file__).resolve().parents[3]
ORCH_FLOW_SKILL_FILE = PLUGIN_ROOT / "skills" / "orch-flow" / "SKILL.md"
HOST_CAPABILITIES_FILE = PLUGIN_ROOT / "docs" / "host-capabilities.md"


@pytest.mark.parametrize("env, expected", [
    ({}, ""),
    ({"CLAUDECODE": "1"}, "claude"),
    ({"CLAUDECODE": "0"}, ""),
    ({"CLAUDE_PLUGIN_ROOT": "/p"}, "claude"),
    ({"JUNIE_EXTENSION_ROOT": "/j"}, "junie"),
    ({"JUNIE_SHIM_PATH": "/j/shim"}, "junie"),
    ({"JUNIE_SHIM_PATH": "/j/shim", "CLAUDECODE": "1"}, "junie"),
    ({"ANTIGRAVITY_AGENT": "1"}, "antigravity"),
    ({"ANTIGRAVITY_CONVERSATION_ID": "abc"}, "antigravity"),
    ({"ANTIGRAVITY_AGENT": "1", "JUNIE_SHIM_PATH": "/j", "CLAUDECODE": "1"}, "antigravity"),
    ({"ORCHESTRATOR_HOST": "claude", "ANTIGRAVITY_AGENT": "1"}, "claude"),
    ({"ORCHESTRATOR_HOST": "antigravity", "CLAUDECODE": "1"}, "antigravity"),
    ({"ORCHESTRATOR_HOST": "junie", "CLAUDECODE": "1"}, "junie"),
], ids=[
    "empty",
    "claudecode",
    "claudecode-zero",
    "claude-plugin-root",
    "junie-extension-root",
    "junie-shim-path",
    "junie-over-claude",
    "antigravity-agent",
    "antigravity-conversation-id",
    "antigravity-over-junie-and-claude",
    "override-claude-over-antigravity",
    "override-antigravity-over-claude",
    "override-junie-over-claude",
])
def test_host_detect(env, expected):
    assert host.host_detect(env) == expected


@pytest.mark.parametrize("env, expected", [
    ({"CLAUDECODE": "1"}, "/orchestrator:next"),
    ({"ORCHESTRATOR_HOST": "junie"}, "/orchestrator:next (or orch-flow's Next phase section)"),
    ({"ANTIGRAVITY_AGENT": "1"}, "/orchestrator:next (or orch-flow's Next phase section)"),
    ({}, "/orchestrator:next (or orch-flow's Next phase section)"),
], ids=["claude", "junie", "antigravity", "empty"])
def test_flow_cmd(env, expected):
    assert host.flow_cmd(env, "next") == expected


def test_every_flow_section_is_a_heading_of_orch_flow():
    lines = file_lines(str(ORCH_FLOW_SKILL_FILE))
    missing = [section for section in host.FLOW_SECTIONS.values()
               if md_section(lines, "## " + section) is None]
    assert missing == []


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


def test_the_host_table_holds_claude_code_junie_and_antigravity_in_that_order():
    assert list(host.HOSTS) == ["claude", "junie", "antigravity"]


def capability_header_cells():
    header = next(line for line in file_lines(str(HOST_CAPABILITIES_FILE))
                  if line.startswith("| Capability |"))
    return [cell.strip() for cell in header.strip("|").split("|")]


@pytest.mark.parametrize("key", list(host.HOSTS))
def test_each_hosts_capabilities_column_is_a_column_of_the_capabilities_reference(key):
    assert host.HOSTS[key].capabilities_column in capability_header_cells()


@pytest.mark.parametrize("env, expected", [
    ({"CLAUDECODE": "1"}, "claude"),
    ({"JUNIE_EXTENSION_ROOT": "/j"}, "junie"),
    ({"ANTIGRAVITY_AGENT": "1"}, "antigravity"),
    ({"ORCHESTRATOR_HOST": "claude", "ANTIGRAVITY_AGENT": "1"}, "claude"),
    ({"ORCHESTRATOR_HOST": "junie", "CLAUDECODE": "1"}, "junie"),
    ({"ORCHESTRATOR_HOST": "antigravity", "CLAUDECODE": "1"}, "antigravity"),
], ids=[
    "claude-signal",
    "junie-signal",
    "antigravity-signal",
    "override-claude",
    "override-junie",
    "override-antigravity",
])
def test_known_host_is_the_detected_hosts_row(env, expected):
    assert host.known_host(env) is host.HOSTS[expected]


@pytest.mark.parametrize("env", [
    {},
    {"ORCHESTRATOR_HOST": "vim", "CLAUDECODE": "1"},
], ids=["no-signal", "unknown-override"])
def test_known_host_is_none_with_no_host_or_an_unknown_one(env):
    assert host.known_host(env) is None
