"""Tests for orch.hooks.core, what every hook shares: the payload reader, the
output shapes both hosts read, marker paths, the tool-path handling and the
plugin root."""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from orch.hooks import core


def payload(**fields):
    """A hook payload, as the host writes it on stdin."""
    return json.dumps(fields)


# --- payload ------------------------------------------------------------------


def test_the_reader_reads_every_field_a_hook_reads():
    read = core.read_payload(payload(
        session_id="abc123", project_path="/p", cwd="/c", hook_event_name="PostToolUse",
        tool_name="Skill", tool_input={"skill": "mattpocock-skills:grilling", "file_path": "/f"},
        transcript_path="/t.jsonl", stop_hook_active=True, source="clear", prompt="hi"))

    assert (read.session, read.cwd, read.host, read.event, read.tool, read.skill,
            read.tool_path, read.transcript, read.stop_active, read.start_source,
            read.prompt) == (
        "abc123", "/p", "junie", "PostToolUse", "Skill", "mattpocock-skills:grilling", "/f",
        "/t.jsonl", True, "clear", "hi")


def test_every_absent_field_reads_empty():
    read = core.read_payload("{}")

    assert (read.session, read.cwd, read.host, read.event, read.tool, read.skill,
            read.tool_path, read.transcript, read.stop_active, read.start_source,
            read.prompt) == (
        "", os.getcwd(), "claude", "", "", "", "", "", False, "", "")


def test_null_fields_read_empty():
    read = core.read_payload(payload(session_id=None, tool_input={"skill": None}, prompt=None,
                                     transcript_path=None))

    assert (read.session, read.skill, read.prompt, read.transcript) == ("", "", "", "")


@pytest.mark.parametrize("tool_input, expected", [
    ({"file_path": "/f", "notebook_path": "/n", "path": "/q"}, "/f"),
    ({"notebook_path": "/n", "path": "/q"}, "/n"),
    ({"path": "/q"}, "/q"),
    ({"file_path": None, "path": "/q"}, "/q"),
], ids=["file_path", "notebook_path", "path", "null-file_path"])
def test_the_tool_path_falls_back_from_file_path_to_notebook_path_to_path(tool_input, expected):
    assert core.read_payload(payload(tool_input=tool_input)).tool_path == expected


@pytest.mark.parametrize("value", ["true", 1, False, None])
def test_stop_active_is_set_only_by_a_json_true(value):
    assert core.read_payload(payload(stop_hook_active=value)).stop_active is False


def test_a_value_with_a_tab_newline_and_backslash_reads_byte_for_byte():
    odd = "a\tb\nc\\d\\n"

    read = core.read_payload(payload(prompt=odd, cwd=odd, transcript_path=odd,
                                     tool_input={"file_path": odd}))

    assert (read.prompt, read.cwd, read.transcript, read.tool_path) == (odd, odd, odd, odd)


def test_a_nul_in_a_value_is_dropped_and_no_other_field_moves():
    read = core.read_payload('{"prompt":"a\\u0000b","session_id":"s\\u00009",'
                             '"cwd":"/c\\u0000d","source":"clear"}')

    assert (read.prompt, read.session, read.cwd, read.start_source) == ("ab", "s9", "/cd", "clear")


def test_cwd_is_project_path_when_both_are_set():
    assert core.read_payload(payload(project_path="/proj", cwd="/c")).cwd == "/proj"


def test_cwd_is_cwd_when_only_it_is_set():
    assert core.read_payload(payload(cwd="/c")).cwd == "/c"


def test_cwd_is_the_working_directory_when_neither_is_set(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    assert core.read_payload("{}").cwd == os.getcwd()


def test_the_host_is_junie_for_a_non_empty_project_path():
    assert core.read_payload(payload(project_path="/p")).host == "junie"


@pytest.mark.parametrize("text", ["{}", '{"project_path":""}', '{"project_path":null}', "",
                                  "not json", "[1]"])
def test_the_host_is_claude_for_any_other_payload(text):
    assert core.read_payload(text).host == "claude"


@pytest.mark.parametrize("text", ["not json", '[{"session_id":"x"}]', '"x"',
                                  '{"session_id":"x","tool_input":"y"}'],
                         ids=["not-json", "array", "string", "string-tool_input"])
def test_a_payload_that_is_no_object_leaves_every_field_empty(text, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    read = core.read_payload(text)

    assert (read.session, read.skill, read.cwd) == ("", "", os.getcwd())


# --- Antigravity's payload ----------------------------------------------------

# The env mapping hook.py hands a hook it runs with `--host antigravity`.
ANTIGRAVITY = {core.HOST_KEY: "antigravity"}


def test_on_antigravity_the_reader_reads_every_field_of_agy_s_payload():
    read = core.read_payload(payload(
        conversationId="c2", rootConversationId="c1", hookEventName="PreToolUse",
        toolCall={"name": "write_file", "args": {"Path": "/f", "TargetFile": "/g"}},
        lastUserInput="/orch-interview x", transcriptPath="/t", cwd="/c",
        workspacePaths=["/w1", "/w2"], invocationNum=2, executionNum=1,
        continuationActive=True), ANTIGRAVITY)

    assert (read.host, read.session, read.subagent, read.event, read.tool, read.tool_args,
            read.tool_path, read.prompt, read.transcript, read.cwd, read.workspaces,
            read.invocation, read.execution, read.continuation_active) == (
        "antigravity", "c1", True, "PreToolUse", "write_file", {"Path": "/f", "TargetFile": "/g"},
        "/f", "/orch-interview x", "/t", "/c", ("/w1", "/w2"), 2, 1, True)


def test_on_antigravity_every_absent_field_reads_empty(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    read = core.read_payload("{}", ANTIGRAVITY)

    assert (read.host, read.session, read.subagent, read.event, read.tool, read.tool_args,
            read.tool_path, read.prompt, read.transcript, read.cwd, read.workspaces,
            read.invocation, read.execution, read.continuation_active, read.skill,
            read.start_source, read.stop_active) == (
        "antigravity", "", False, "", "", {}, "", "", "", os.getcwd(), (), None, None, False,
        "", "", False)


def test_on_antigravity_the_tool_path_falls_back_from_path_to_target_file():
    read = core.read_payload(payload(toolCall={"name": "write_to_file",
                                               "args": {"TargetFile": "/g"}}), ANTIGRAVITY)

    assert read.tool_path == "/g"


def test_on_antigravity_a_conversation_that_is_its_own_root_is_no_subagent():
    read = core.read_payload(payload(conversationId="c1", rootConversationId="c1"), ANTIGRAVITY)

    assert (read.session, read.subagent) == ("c1", False)


@pytest.mark.parametrize("value", ["1", 1.5, True, None])
def test_on_antigravity_a_count_that_is_no_json_integer_reads_empty(value):
    read = core.read_payload(payload(invocationNum=value, executionNum=value), ANTIGRAVITY)

    assert (read.invocation, read.execution) == (None, None)


def test_on_antigravity_a_tool_call_that_is_no_object_reads_empty():
    read = core.read_payload(payload(toolCall="read_file"), ANTIGRAVITY)

    assert (read.tool, read.tool_args, read.tool_path) == ("", {}, "")


def test_without_the_host_key_the_reader_reads_claude_code_s_payload():
    read = core.read_payload(payload(session_id="s1", conversationId="c1",
                                     rootConversationId="c1"), {"PATH": "/bin"})

    assert (read.host, read.session) == ("claude", "s1")


# --- output -------------------------------------------------------------------


def test_a_deny_carries_both_hosts_shapes():
    assert json.loads(core.deny("no 'x'\nsee y")) == {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": "no 'x'\nsee y",
        },
        "decision": "block",
        "reason": "no 'x'\nsee y",
    }


def test_a_stop_block_is_the_top_level_decision_and_reason():
    assert json.loads(core.block("paste it first")) == {
        "decision": "block", "reason": "paste it first"}


def test_injected_context_carries_both_hosts_shapes():
    assert json.loads(core.context("UserPromptSubmit", "the rules\tand more")) == {
        "hookSpecificOutput": {
            "hookEventName": "UserPromptSubmit",
            "additionalContext": "the rules\tand more",
        },
        "additionalContext": "the rules\tand more",
    }


def test_each_output_is_one_json_object_on_one_newline_ended_text():
    assert [text.endswith("}\n") for text in (
        core.deny("r"), core.block("r"), core.context("E", "c"))] == [True, True, True]


def test_on_antigravity_a_deny_is_agy_s_deny_decision():
    assert json.loads(core.deny("no 'x'\nsee y", "antigravity")) == {
        "decision": "deny", "reason": "no 'x'\nsee y"}


def test_on_antigravity_a_stop_refusal_is_agy_s_continue_decision():
    assert json.loads(core.block("paste it first", "antigravity")) == {
        "decision": "continue", "reason": "paste it first"}


def test_on_antigravity_injected_context_is_one_system_message_step():
    assert json.loads(core.context("PreInvocation", "the rules\tand more", "antigravity")) == {
        "injectSteps": [{"systemMessage": {"systemMessage": "the rules\tand more"}}]}


def test_on_antigravity_each_output_is_one_json_object_on_one_newline_ended_text():
    assert [text.endswith("}\n") for text in (
        core.deny("r", "antigravity"), core.block("r", "antigravity"),
        core.context("E", "c", "antigravity"))] == [True, True, True]


# --- markers ------------------------------------------------------------------


@pytest.mark.parametrize("env, expected", [
    ({"TMPDIR": "/t"}, "/t/orchestrator-grilling-s1"),
    ({"TMPDIR": ""}, "/tmp/orchestrator-grilling-s1"),
    ({}, "/tmp/orchestrator-grilling-s1"),
], ids=["tmpdir", "empty-tmpdir", "no-tmpdir"])
def test_a_marker_lives_in_tmpdir_else_tmp_keyed_to_kind_and_session(env, expected):
    assert core.marker_path(env, core.GRILLING, "s1") == expected


# --- tool path ----------------------------------------------------------------


def tool_path_of(path, cwd="/nowhere"):
    """tool_path of an Edit payload naming <path>, its cwd <cwd>."""
    return core.tool_path(core.read_payload(payload(cwd=cwd, tool_input={"file_path": path})))


@pytest.fixture
def tree(tmp_path):
    """tmp_path's physical form, holding src/real.ts and an empty docs/."""
    root = tmp_path.resolve()
    (root / "src").mkdir()
    (root / "src" / "real.ts").write_text("")
    (root / "docs").mkdir()
    return root


def test_a_payload_naming_no_path_has_no_tool_path():
    assert core.tool_path(core.read_payload("{}")) == ""


@pytest.mark.parametrize("path, expected", [
    ("/a/b/../../c/./d.ts", "/c/d.ts"),
    ("//a///b/", "/a/b"),
    ("/..", "/"),
    ("/", "/"),
    ("a/../../b", "/b"),
], ids=["dot-segments", "doubled-slashes", "above-root", "root", "relative"])
def test_a_path_is_normalised_lexically(path, expected):
    assert core.normalize_path(path) == expected


def test_a_path_with_a_newline_is_cut_at_it_as_the_bash_reader_did():
    assert core.normalize_path("/a/b\nc/d") == "/a/b"


def test_a_lexical_dot_dot_judges_the_path_by_where_it_lands(tree):
    assert tool_path_of(str(tree / "docs" / "adr" / ".." / ".." / "src" / "x.ts")) == \
        str(tree / "src" / "x.ts")


def test_a_relative_path_resolves_against_the_payload_cwd(tree):
    assert tool_path_of("docs/../src/new.ts", cwd=str(tree)) == str(tree / "src" / "new.ts")


def test_a_missing_tail_is_appended_to_its_deepest_existing_ancestor(tree):
    assert tool_path_of(str(tree / "src" / "a" / "b.ts")) == str(tree / "src" / "a" / "b.ts")


def test_a_symlinked_ancestor_resolves_to_its_physical_directory(tree):
    (tree / "link").symlink_to(tree / "src")

    assert tool_path_of(str(tree / "link" / "new" / "x.ts")) == str(tree / "src" / "new" / "x.ts")


def test_a_final_symlink_is_followed_its_relative_target_from_its_physical_directory(tree):
    (tree / "docs" / "agents").mkdir()
    (tree / "src" / "deep").mkdir()
    (tree / "docs" / "agents" / "sub").symlink_to("../../src/deep")
    (tree / "src" / "deep" / "f.ts").symlink_to("../g.ts")

    assert tool_path_of(str(tree / "docs" / "agents" / "sub" / "f.ts")) == str(tree / "src" / "g.ts")


def test_a_dangling_final_symlink_is_followed_to_its_missing_target(tree):
    (tree / "docs" / "dangling.ts").symlink_to("../src/notyet.ts")

    assert tool_path_of(str(tree / "docs" / "dangling.ts")) == str(tree / "src" / "notyet.ts")


def symlink_chain(directory, links, target):
    """l0 -> l1 -> ... -> l<links-1> -> <target>, relative links in <directory>."""
    for k in range(links):
        (directory / ("l%d" % k)).symlink_to("l%d" % (k + 1) if k + 1 < links else target)


def test_a_chain_of_40_symlinks_is_followed_to_its_end(tree):
    symlink_chain(tree / "src", 40, "real.ts")

    assert tool_path_of(str(tree / "src" / "l0")) == str(tree / "src" / "real.ts")


def test_at_the_40_hop_cap_the_last_path_reached_is_kept(tree):
    symlink_chain(tree / "src", 41, "real.ts")

    assert tool_path_of(str(tree / "src" / "l0")) == str(tree / "src" / "l40")


def test_a_symlink_loop_stops_at_the_cap(tree):
    (tree / "src" / "loop").symlink_to("loop")

    assert tool_path_of(str(tree / "src" / "loop")) == str(tree / "src" / "loop")


@pytest.mark.skipif(os.geteuid() == 0, reason="root enters any directory")
def test_an_ancestor_that_cannot_be_entered_keeps_its_lexical_form(tree):
    (tree / "shut").mkdir()
    (tree / "via").symlink_to(tree / "shut")
    (tree / "shut").chmod(0o600)
    try:
        assert tool_path_of(str(tree / "via" / "x.ts")) == str(tree / "via" / "x.ts")
    finally:
        (tree / "shut").chmod(0o700)


# --- plugin root --------------------------------------------------------------


def test_the_plugin_root_is_two_above_the_entry_s_directory_as_the_entry_was_named(tmp_path):
    (tmp_path / "real").mkdir()
    (tmp_path / "plugin").symlink_to(tmp_path / "real")
    entry = "%s/plugin/scripts/orch_py/hook.py" % tmp_path

    assert core.plugin_root({core.ENTRY_KEY: entry}) == "%s/plugin" % tmp_path


def test_a_relative_entry_is_taken_against_the_working_directory(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    assert core.plugin_root({core.ENTRY_KEY: "scripts/orch_py/hook.py"}) == os.getcwd()


def test_without_an_entry_the_plugin_root_is_the_package_s_own():
    assert core.plugin_root({}) == str(Path(__file__).resolve().parents[3])
