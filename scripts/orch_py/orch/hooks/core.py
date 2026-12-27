"""What every hook shares: the raw-text test a hook makes before it parses
anything (raw_text_may_hold, with the JSON escape rule it rests on,
holds_json_escape), the payload reader, the hook-host rule (payload_host),
the deny, block and context output each host reads, each host's ask tool,
agy's read and shell tools, marker paths, the tool-path handling, the plugin
root and its skill files, and the entry-point grammar of the grilling and
quick-implementation hooks.

Every hook reads the same JSON payload from stdin and, when it decides or
injects context, writes one JSON object. Hosts differ in both: Junie's
PreToolUse payload carries no cwd (its session_id, missing from Junie's
bundled docs, is there from build 3419.7), and Junie reads its decision and
context from top-level fields where Claude Code reads hookSpecificOutput.
Antigravity, whose root hooks.json runs hook.py with `--host antigravity`
(HOST_KEY in the hook's env), sends its own camelCase payload, keyed on
rootConversationId, and reads its own shapes: injectSteps for context,
decision "deny" and "continue", and empty stdout for a pass-through, since
agy reads `{}` from a PreToolUse hook as a deny.
"""
from __future__ import annotations

import os
from collections import namedtuple

from orch.common import json_object
from orch.host import ANTIGRAVITY, CLAUDE, JUNIE, hook_host
from orch.jq import jq_alternative, jq_tostring

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Callable, Mapping, Optional, Pattern, Sequence


Result = namedtuple("Result", ("out", "err", "status"), defaults=("", "", 0))
Result.__doc__ = (
    """What a hook's main returns: its stdout, its stderr and its exit
    status."""
)

Payload = namedtuple(
    "Payload",
    (
        "session",
        "cwd",
        "event",
        "tool",
        "skill",
        "tool_path",
        "transcript",
        "stop_active",
        "start_source",
        "prompt",
        "host",
        "subagent",
        "tool_args",
        "workspaces",
        "invocation",
        "execution",
        "continuation_active",
        "agent_type",
    ),
)
Payload.__doc__ = (
    """Every payload field the hooks read, each a string ("" when missing or
    null) - agent_type among them, Claude Code's and Junie's alone - but
    stop_active and continuation_active, True only when their field is JSON
    true; subagent, Antigravity's alone; tool_args,
    the tool call's arguments object ({} when it is none); workspaces, a
    tuple of strings; and invocation and execution, Antigravity's counts,
    each an int, or None when missing or no JSON integer."""
)


def jq_text_or_empty(value) -> str:
    """<value> as jq's `(value // "") | tostring` writes it: "" for None or
    False, a string as it is, anything else as its compact JSON text."""
    return jq_tostring(jq_alternative(value, ""))


def _text(value) -> str:
    """A payload value as the hooks read it: jq_text_or_empty's text, any NUL
    dropped."""
    return jq_text_or_empty(value).replace("\x00", "")


def _fields(stdin_text: str) -> dict:
    """The payload's object, or {} for one that is not a JSON object - and
    for one whose tool_input is neither an object nor null, which the bash
    reader's one jq filter failed on as a whole."""
    if not stdin_text:
        return {}
    data = json_object(stdin_text)
    if data.get("tool_input") is not None and not isinstance(data["tool_input"], dict):
        return {}
    return data


def payload_host(env: Optional[Mapping[str, str]], project_path: str = "") -> str:
    """The host a hook serves, the one rule read_payload and the Bash hook
    apply: orch.host's hook_host of env's HOST_KEY (None, or no key: empty)
    and <project_path>."""
    return hook_host((env or {}).get(HOST_KEY, ""), project_path)


def read_payload(stdin_text: str, env: Optional[Mapping[str, str]] = None) -> Payload:
    """The payload on stdin, every field the hooks read. A missing or null
    field reads empty, and so does every field of a payload that is not a JSON
    object. `host` is payload_host of env and the payload's project_path;
    on Antigravity the payload is agy's, read by _antigravity_payload. A missing session_id leaves
    `session` empty, which means "not guarded": no planning marker can be
    keyed to it. `tool_path` is
    tool_input's file_path, else notebook_path, else path, as the payload
    gives it. `cwd` prefers Junie's project_path, because Junie's own cwd is
    ~/.junie, not the repo (#202); this also moves where tool_path resolves a
    relative path on Junie. A payload with neither falls back to the process
    working directory, but on Antigravity, where it reads empty."""
    data = _fields(stdin_text)
    project = _text(data.get("project_path"))
    host = payload_host(env, project)
    if host == ANTIGRAVITY:
        return _antigravity_payload(data)
    tool_input = data.get("tool_input") or {}
    named_path = ""
    for key in ("file_path", "notebook_path", "path"):
        if jq_alternative(tool_input.get(key), None) is not None:
            named_path = _text(tool_input[key])
            break
    return Payload(
        session=_text(data.get("session_id")),
        cwd=project or _text(data.get("cwd")) or os.getcwd(),
        event=_text(data.get("hook_event_name")),
        tool=_text(data.get("tool_name")),
        skill=_text(tool_input.get("skill")),
        tool_path=named_path,
        transcript=_text(data.get("transcript_path")),
        stop_active=data.get("stop_hook_active") is True,
        start_source=_text(data.get("source")),
        prompt=_text(data.get("prompt")),
        host=host,
        subagent=False,
        tool_args=tool_input,
        workspaces=(),
        invocation=None,
        execution=None,
        continuation_active=False,
        agent_type=_text(data.get("agent_type")),
    )


def _antigravity_payload(data: dict) -> Payload:
    """agy's camelCase payload <data>, as read_payload reads it on
    Antigravity. `session` is rootConversationId, the session key: a
    subagent's markers are its root session's, as a Claude Code subagent's
    hooks share its session's id. `subagent` is a conversationId that
    differs from rootConversationId. `tool` and `tool_args` are toolCall's
    name and args, `tool_path` args' Path, else TargetFile (the IDE's
    tools'). agy has no Skill tool, SessionStart source or
    stop_hook_active, so skill, start_source and stop_active read empty. A
    missing cwd reads empty too, never the process working directory: agy
    runs a hook from the plugin's own directory, not the workspace."""
    call = _object(data.get("toolCall"))
    args = _object(call.get("args"))
    conversation = _text(data.get("conversationId"))
    root = _text(data.get("rootConversationId"))
    paths = data.get("workspacePaths")
    if not isinstance(paths, list):
        paths = []
    return Payload(
        session=root,
        cwd=_text(data.get("cwd")),
        event=_text(data.get("hookEventName")),
        tool=_text(call.get("name")),
        skill="",
        tool_path=_text(args.get("Path")) or _text(args.get("TargetFile")),
        transcript=_text(data.get("transcriptPath")),
        stop_active=False,
        start_source="",
        prompt=_text(data.get("lastUserInput")),
        host=ANTIGRAVITY,
        subagent=conversation != root,
        tool_args=args,
        workspaces=tuple(_text(path) for path in paths),
        invocation=_count(data.get("invocationNum")),
        execution=_count(data.get("executionNum")),
        continuation_active=data.get("continuationActive") is True,
        agent_type="",
    )


def _object(value) -> dict:
    """<value> when it is a JSON object, else {}: a field agy sends as
    anything else reads empty."""
    return value if isinstance(value, dict) else {}


def _count(value) -> Optional[int]:
    """<value> when it is a JSON integer, else None (JSON true is no
    integer, though Python's bool is an int)."""
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return None


def _json(obj) -> str:
    """<obj> as the one JSON object a hook writes, ending in a newline."""
    import json

    return json.dumps(obj, ensure_ascii=False, indent=2) + "\n"


def deny(reason: str, host: str = "") -> str:
    """A PreToolUse deny: on <host> ANTIGRAVITY, agy's decision "deny" with
    its reason; else one JSON object both other hosts understand: Claude Code
    reads hookSpecificOutput, Junie reads the top-level decision and reason.
    "block" is Claude Code's legacy top-level value; that Junie accepts it
    too is unverified until the manual Junie acceptance run (#121)."""
    if host == ANTIGRAVITY:
        return _json({"decision": "deny", "reason": reason})
    return _json({
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        },
        "decision": "block",
        "reason": reason,
    })


def block(reason: str, host: str = "") -> str:
    """A Stop refusal: the top-level decision with its reason, which the host
    hands the session as the instruction to go on, not ending the turn -
    "continue" on <host> ANTIGRAVITY, agy's, else "block", Claude Code's.
    Stop has no hookSpecificOutput decision; that Junie reads it is
    unverified (docs/host-capabilities.md, "Guard the batch question")."""
    return _json({"decision": "continue" if host == ANTIGRAVITY else "block",
                  "reason": reason})


def context(event: str, text: str, host: str = "") -> str:
    """Injected context for hook event <event>: on <host> ANTIGRAVITY, one
    of agy's injectSteps, a system message, which agy takes on PreInvocation
    and SessionStart alone; else one JSON object both other hosts
    understand: Claude Code reads hookSpecificOutput, Junie reads the
    top-level additionalContext."""
    if host == ANTIGRAVITY:
        return _json({"injectSteps": [{"systemMessage": {"systemMessage": text}}]})
    return _json({
        "hookSpecificOutput": {"hookEventName": event, "additionalContext": text},
        "additionalContext": text,
    })


def _refuse_bare_names(names: Sequence[str]) -> None:
    """Raise TypeError when <names> is a bare str: a str is itself a
    sequence of str, so it would be read as one name per character."""
    if isinstance(names, str):
        raise TypeError("names must be a sequence of names, not a str")


def entry_pattern(names: Sequence[str], exact: Optional[str] = None) -> Pattern[str]:
    """The pattern of a "/" or "$" reference to an entry point, standing as
    its own word: "$grill-me x" matches, "$grilling-notes" and prose do not.
    <names> is a sequence of names, each matched under any scope; a bare
    str raises TypeError; <exact>, when given, is one more alternative
    matched only as written, for a command such as orchestrator:interview,
    because a bare /interview is not ours. One grammar for the grilling
    trigger, the orch-interview pointer check and the quick-implementation
    lift, so they cannot drift; each hook builds it in a getter that
    names_entry_point calls."""
    _refuse_bare_names(names)
    # Imported here: only a hook that names an entry point builds a pattern,
    # and every hook imports this module.
    import re

    from orch.space_class import SPACE_CLASS

    alt = "([a-z-]+:)?(%s)" % "|".join(names)
    if exact:
        alt += "|" + exact
    return re.compile(r"(\A|%s)[/$](%s)(%s|\Z)" % (SPACE_CLASS, alt, SPACE_CLASS))


def holds_entry_name(text: str, names: Sequence[str], exact: Optional[str] = None) -> bool:
    """Whether <text> holds one of <names>, or <exact>, as a plain substring:
    text that holds none can never match their entry pattern. A bare str
    as <names> raises TypeError."""
    _refuse_bare_names(names)
    return any(name in text for name in names) or bool(exact and exact in text)


def names_entry_point(prompt: str, build_pattern: Callable[[], Pattern[str]],
                      names: Sequence[str], exact: Optional[str] = None) -> bool:
    """Whether <prompt> names one of <names>, or <exact>, as an entry point:
    <build_pattern>, the getter of their entry_pattern, is called and
    searched only once the prompt holds a name, so most prompts build none."""
    return holds_entry_name(prompt, names, exact) and bool(build_pattern().search(prompt))


def holds_json_escape(stdin_text: str) -> bool:
    """Whether the raw payload <stdin_text> holds a JSON `\\u` escape. Such
    an escape can spell any character, so any name: a hook that judges the raw
    text alone must parse a payload that holds one, or an escaped spelling
    would slip past it."""
    return "\\u" in stdin_text


def raw_text_may_hold(stdin_text: str, *needles: str) -> bool:
    """Whether a decoded string of the raw payload <stdin_text> may hold one
    of <needles>: the text holds one as a plain substring, or
    holds_json_escape. False proves that none does, so a hook that acts only
    on those names can return before it parses anything. A needle must be text
    JSON has no other escape for: no `/`, quote, backslash or control
    character."""
    return any(needle in stdin_text for needle in needles) or holds_json_escape(stdin_text)


# The tool each host asks the human a question with, by read_payload's host
# name: the planning message names it, and the paste guard refuses it.
ASK_TOOLS = {CLAUDE: "AskUserQuestion", JUNIE: "ask_user", ANTIGRAVITY: "ask_question"}

# Antigravity's (agy's) read tool and shell tool, each named once: the edit
# guard's deny tells the model to lift it with the read tool, and the hooks
# that check a read or a shell call on agy compare the payload's tool, or a
# transcript call's name, to these.
ANTIGRAVITY_READ_TOOL = "read_file"
ANTIGRAVITY_SHELL_TOOL = "run_command"


# The two marker kinds: grilling, which arms the edit guard, and planning,
# which the guard never reads: Junie's (ADR-0025), and on Antigravity a
# planning message pending for the next root PreInvocation to send.
GRILLING = "grilling"
PLANNING = "planning"


def marker_path(env: Mapping[str, str], kind: str, session: str) -> str:
    """The session's marker of <kind>, $TMPDIR (else /tmp) /
    orchestrator-<kind>-<session>, <kind> GRILLING or PLANNING. Every hook
    that names a marker goes through here, passing one of those constants,
    so a rename cannot silently re-arm or disarm the guard. <session> is
    never empty: a hook with no session_id names no marker."""
    return "%s/orchestrator-%s-%s" % (env.get("TMPDIR") or "/tmp", kind, session)


# How many final-segment symlinks physical_path follows before it stops.
MAX_SYMLINK_HOPS = 40


def tool_path(payload: Payload) -> str:
    """The physical path a tool call names - every symlink followed, the form
    git gives the repo root - or "" when it names none. Claude Code names the
    file under file_path, or under notebook_path for NotebookEdit; Junie's
    tool input may use path instead, and may give it relative to the working
    directory, so a relative path is resolved against the payload's cwd, or
    against / when the cwd is empty (an agy payload with none), never the
    hook's own working directory. Always a path when one is named: an empty
    result would make the edit guard allow it."""
    path = payload.tool_path
    if not path:
        return ""
    if not path.startswith("/"):
        path = payload.cwd + "/" + path
    return physical_path(normalize_path(path))


def normalize_path(path: str) -> str:
    """<path> with its "." and ".." segments collapsed lexically and made
    absolute, so a path is judged by where it lands: docs/adr/../../src/x.ts
    is source, not an ADR. Lexical, not os.path.realpath, because the file
    being written may not exist yet; this is the first step of physical_path,
    which then follows the symlinks. Only the text before a newline is read,
    as the bash reader's `read` did."""
    out = ""
    for seg in path.split("\n", 1)[0].split("/"):
        if seg in ("", "."):
            continue
        if seg == "..":
            out = out.rpartition("/")[0]
        else:
            out += "/" + seg
    return out or "/"


def existing_ancestor(path: str) -> str:
    """<path> itself when it exists as a directory, else its deepest
    ancestor that does, or / when none does."""
    directory = path
    while directory and not os.path.isdir(directory):
        directory = directory.rpartition("/")[0]
    return directory or "/"


def _physical_directory(directory: str) -> str:
    """An existing directory's physical path, as `cd -P <dir> && pwd -P`
    gives it, or its lexical form when it cannot be entered."""
    if not os.access(directory, os.X_OK):
        return directory
    return os.path.realpath(directory)


def physical_path(path: str) -> str:
    """The physical path of an absolute, lexically normalised path that may
    not exist yet: its deepest existing ancestor resolved, the missing
    segments appended, and a final-segment symlink (dangling ones included)
    followed, up to MAX_SYMLINK_HOPS hops; at the cap the last path reached
    is resolved as if it did not exist. Never empty; an ancestor that cannot
    be entered keeps its lexical form."""
    hops = 0
    while True:
        directory = existing_ancestor(path)
        tail = "" if path == directory else path[len(directory.rstrip("/")):]
        resolved = _physical_directory(directory)
        path = (resolved.rstrip("/") if resolved != "/" else "") + tail or "/"
        if os.path.islink(path) and hops < MAX_SYMLINK_HOPS:
            try:
                target = os.readlink(path)
            except OSError:
                break
            if not target.startswith("/"):
                target = path.rpartition("/")[0] + "/" + target
            path = normalize_path(target)
            hops += 1
            continue
        break
    return path


# The environment key hook.py sets to its own path as it was run, from which
# plugin_root reads the plugin root.
ENTRY_KEY = "ORCH_HOOK_ENTRY"

# The environment key hook.py sets to the host its `--host` names, and
# removes when it names none, from which payload_host reads the host.
HOST_KEY = "ORCH_HOOK_HOST"


def plugin_root(env: Mapping[str, str]) -> str:
    """This install's plugin root, the directory two above the entry script's
    (scripts/orch_py/hook.py), as the logical path the hooks hand the model,
    not a symlink-resolved one: env's ENTRY_KEY as hook.py was run, a
    relative one taken against the working directory. Without it, the
    package's own location."""
    entry = env.get(ENTRY_KEY, "")
    if not entry:
        here = os.path.realpath(__file__)
        for _ in range(5):
            here = os.path.dirname(here)
        return here
    if not entry.startswith("/"):
        entry = os.getcwd() + "/" + entry
    return normalize_path(entry + "/../../..")


# The plugin's orch-flow skill, named once for every hook that points at it.
ORCH_FLOW_SKILL = "orch-flow"


def skill_file(env: Mapping[str, str], skill: str) -> str:
    """This plugin's own skills/<skill>/SKILL.md under plugin_root, the
    logical path a hook names to the model. The one spelling of the skill
    layout: own_skill_file resolves it."""
    return normalize_path(plugin_root(env) + "/skills/%s/SKILL.md" % skill)


def own_skill_file(env: Mapping[str, str], skill: str) -> str:
    """skill_file's physical path, as tool_path gives a tool call's path:
    comparing the two tells a read of this plugin's copy from another
    checkout's (ADR-0023)."""
    return physical_path(skill_file(env, skill))
