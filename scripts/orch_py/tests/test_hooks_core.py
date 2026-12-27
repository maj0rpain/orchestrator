"""Tests for orch.hooks.core, what every hook shares: the payload reader, the
output shapes each host reads, marker paths, the tool-path handling, the
plugin root, the entry-name helpers and the raw-text test."""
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
        transcript_path="/t.jsonl", stop_hook_active=True, source="clear", prompt="hi",
        agent_type="orchestrator:orch-fixer"))

    assert (read.session, read.cwd, read.host, read.event, read.tool, read.skill,
            read.tool_path, read.transcript, read.stop_active, read.start_source,
            read.prompt, read.agent_type) == (
        "abc123", "/p", "junie", "PostToolUse", "Skill", "mattpocock-skills:grilling", "/f",
        "/t.jsonl", True, "clear", "hi", "orchestrator:orch-fixer")


def test_every_absent_field_reads_empty():
    read = core.read_payload("{}")

    assert (read.session, read.cwd, read.host, read.event, read.tool, read.skill,
            read.tool_path, read.transcript, read.stop_active, read.start_source,
            read.prompt, read.agent_type) == (
        "", os.getcwd(), "claude", "", "", "", "", "", False, "", "", "")


def test_null_fields_read_empty():
    read = core.read_payload(payload(session_id=None, tool_input={"skill": None}, prompt=None,
                                     transcript_path=None, agent_type=None))

    assert (read.session, read.skill, read.prompt, read.transcript, read.agent_type) == (
        "", "", "", "", "")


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


@pytest.mark.parametrize("text, expected_cwd, expected_host", [
    (payload(project_path="/proj", cwd="/c"), "/proj", "junie"),
    (payload(cwd="/c"), "/c", "claude"),
    ('{"project_path":""}', None, "claude"),
    ("not json", None, "claude"),
    ("", None, "claude"),
], ids=["project-path-over-cwd", "cwd-only", "empty-project-path", "non-json", "empty"])
def test_cwd_and_host_follow_project_path_then_cwd_then_working_directory(
        tmp_path, monkeypatch, text, expected_cwd, expected_host):
    monkeypatch.chdir(tmp_path)

    read = core.read_payload(text)

    assert (read.cwd, read.host) == (expected_cwd or os.getcwd(), expected_host)


@pytest.mark.parametrize("text", ["not json", '[{"session_id":"x"}]', '"x"',
                                  '{"session_id":"x","tool_input":"y"}'],
                         ids=["not-json", "array", "string", "string-tool_input"])
def test_a_payload_that_is_no_object_leaves_every_field_empty(text, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    read = core.read_payload(text)

    assert (read.session, read.skill, read.cwd) == ("", "", os.getcwd())


def test_the_reader_reads_claude_code_s_agent_type():
    read = core.read_payload(payload(cwd="/c", agent_type="orch-implementer"))

    assert (read.host, read.agent_type) == ("claude", "orch-implementer")


@pytest.mark.parametrize("value, expected", [
    (True, "true"),
    (["orch-implementer"], '["orch-implementer"]'),
], ids=["true", "array"])
def test_an_agent_type_that_is_no_string_reads_as_its_json_text(value, expected):
    assert core.read_payload(payload(cwd="/c", agent_type=value)).agent_type == expected


def test_a_nul_inside_agent_type_is_dropped():
    read = core.read_payload(payload(cwd="/c", agent_type="orch\x00-implementer"))

    assert read.agent_type == "orch-implementer"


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
        "antigravity", "", False, "", "", {}, "", "", "", "", (), None, None, False,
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


def test_on_antigravity_agent_type_reads_empty():
    read = core.read_payload(payload(agent_type="orch-implementer"), ANTIGRAVITY)

    assert read.agent_type == ""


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


def test_on_antigravity_a_deny_is_agy_s_deny_decision():
    assert json.loads(core.deny("no 'x'\nsee y", "antigravity")) == {
        "decision": "deny", "reason": "no 'x'\nsee y"}


def test_on_antigravity_a_stop_refusal_is_agy_s_continue_decision():
    assert json.loads(core.block("paste it first", "antigravity")) == {
        "decision": "continue", "reason": "paste it first"}


def test_on_antigravity_injected_context_is_one_system_message_step():
    assert json.loads(core.context("PreInvocation", "the rules\tand more", "antigravity")) == {
        "injectSteps": [{"systemMessage": {"systemMessage": "the rules\tand more"}}]}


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


def test_symlink_resolution_caps_at_40_hops(tree):
    ok_dir = tree / "src" / "c40"
    cap_dir = tree / "src" / "c41"
    ok_dir.mkdir()
    cap_dir.mkdir()
    symlink_chain(ok_dir, 40, "../real.ts")
    symlink_chain(cap_dir, 41, "../real.ts")
    (tree / "src" / "loop").symlink_to("loop")

    assert (
        tool_path_of(str(ok_dir / "l0")),
        tool_path_of(str(cap_dir / "l0")),
        tool_path_of(str(tree / "src" / "loop")),
    ) == (str(tree / "src" / "real.ts"), str(cap_dir / "l40"), str(tree / "src" / "loop"))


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


# --- entry names --------------------------------------------------------------

BARE_NAMES_REFUSAL = r"\Anames must be a sequence of names, not a str\Z"


def test_an_entry_pattern_refuses_a_bare_string_as_its_names():
    with pytest.raises(TypeError, match=BARE_NAMES_REFUSAL):
        core.entry_pattern("orch-quick-implement")


def test_the_entry_name_check_refuses_a_bare_string_as_its_names():
    with pytest.raises(TypeError, match=BARE_NAMES_REFUSAL):
        core.holds_entry_name("say hi", "orch-quick-implement")


def test_the_entry_point_check_refuses_a_bare_string_as_its_names():
    name = "orch-quick-implement"

    with pytest.raises(TypeError, match=BARE_NAMES_REFUSAL):
        core.names_entry_point("/%s 1" % name, name)


def test_a_prompt_naming_an_entry_point_builds_its_pattern(no_entry_pattern):
    with pytest.raises(AssertionError, match="entry pattern built for"):
        core.names_entry_point("/orch-quick-implement 1", ("orch-quick-implement",))


# --- raw text -----------------------------------------------------------------


@pytest.mark.parametrize("text, expected", [
    (r'{"skill": "orch\u002dquick-implement"}', True),
    (r'{"prompt": "a\nb \"c\""}', False),
], ids=["a-u-escape", "only-other-escapes"])
def test_a_raw_payload_holds_a_json_escape_only_when_it_has_a_u_escape(text, expected):
    assert core.holds_json_escape(text) is expected


@pytest.mark.parametrize("text, expected", [
    ('{"skill": "tdd"}', False),
    ('{"skill": "wayfinder"}', True),
    ('{"skill": "orch:grill-me"}', True),
    (r'{"skill": "grill\u002dme"}', True),
], ids=["neither", "the-first-needle", "the-second-needle", "an-escape-and-no-needle"])
def test_a_raw_payload_may_hold_a_needle_it_spells_or_could_spell_by_an_escape(text, expected):
    assert core.raw_text_may_hold(text, "wayfinder", "grill-me") is expected
