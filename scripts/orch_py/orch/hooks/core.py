"""What every hook shares: the payload reader, the deny, block and context
output both hosts read, the Bash hook's rewriting allow, marker paths, the
tool-path handling and the plugin root.

Every hook reads the same JSON payload from stdin and, when it decides or
injects context, writes one JSON object. Hosts differ in both: Junie's
PreToolUse payload carries no cwd (its session_id, missing from Junie's
bundled docs, is there from build 3419.7), and Junie reads its decision and
context from top-level fields where Claude Code reads hookSpecificOutput.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Mapping, NamedTuple

from orch.common import jq_tostring
from orch.host import host_from_project_path


class Result(NamedTuple):
    """What a hook's main returns: its stdout, its stderr and its exit
    status."""
    out: str = ""
    err: str = ""
    status: int = 0


class Payload(NamedTuple):
    """Every payload field the hooks that use read_payload read - the Bash
    hook reads its payload itself - each a string ("" when missing or null),
    but stop_active, True only when stop_hook_active is JSON true."""
    session: str
    cwd: str
    event: str
    tool: str
    skill: str
    tool_path: str
    transcript: str
    stop_active: bool
    start_source: str
    prompt: str
    host: str


def jq_alternative(value, default):
    """<value>, or <default> when it is None or False: jq's `value // default`,
    which the bash hooks read their payloads with."""
    return default if value is None or value is False else value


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
    try:
        data = json.loads(stdin_text)
    except ValueError:
        return {}
    if not isinstance(data, dict):
        return {}
    if data.get("tool_input") is not None and not isinstance(data["tool_input"], dict):
        return {}
    return data


def read_payload(stdin_text: str) -> Payload:
    """The payload on stdin, every field the hooks that use this reader read
    (the Bash hook reads its own). A missing or null
    field reads empty, and so does every field of a payload that is not a JSON
    object. A missing session_id leaves `session` empty, which means "not
    guarded": no planning marker can be keyed to it. `tool_path` is
    tool_input's file_path, else notebook_path, else path, as the payload
    gives it. `cwd` prefers Junie's project_path, because Junie's own cwd is
    ~/.junie, not the repo (#202); this also moves where tool_path resolves a
    relative path on Junie. A payload with neither falls back to the process
    working directory. `host` is orch.host's host_from_project_path."""
    data = _fields(stdin_text)
    tool_input = data.get("tool_input") or {}
    project = _text(data.get("project_path"))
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
        host=host_from_project_path(project),
    )


def _json(obj) -> str:
    """<obj> as the one JSON object a hook writes, ending in a newline."""
    return json.dumps(obj, ensure_ascii=False, indent=2) + "\n"


def deny(reason: str) -> str:
    """A PreToolUse deny as one JSON object both hosts understand: Claude Code
    reads hookSpecificOutput, Junie reads the top-level decision and reason.
    "block" is Claude Code's legacy top-level value; that Junie accepts it
    too is unverified until the manual Junie acceptance run (#121)."""
    return _json({
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        },
        "decision": "block",
        "reason": reason,
    })


def allow(updated_input) -> str:
    """A PreToolUse allow with the tool's input replaced by <updated_input>,
    in Claude Code's hookSpecificOutput shape."""
    return _json({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "allow",
        "updatedInput": updated_input,
    }})


def block(reason: str) -> str:
    """A Stop refusal: the top-level decision "block" with its reason, which
    Claude Code hands the session as the instruction to go on, not ending the
    turn. Stop has no hookSpecificOutput decision; that Junie reads it is
    unverified (docs/host-capabilities.md, "Guard the batch question")."""
    return _json({"decision": "block", "reason": reason})


def context(event: str, text: str) -> str:
    """Injected context for hook event <event> as one JSON object both hosts
    understand: Claude Code reads hookSpecificOutput, Junie reads the
    top-level additionalContext."""
    return _json({
        "hookSpecificOutput": {"hookEventName": event, "additionalContext": text},
        "additionalContext": text,
    })


# The two marker kinds: grilling, which arms the edit guard, and planning,
# Junie's, which the guard never reads (ADR-0025).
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
    directory, so a relative path is resolved against the payload's cwd.
    Always a path when one is named: an empty result would make the edit
    guard allow it."""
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


def plugin_root(env: Mapping[str, str]) -> str:
    """This install's plugin root, the directory two above the entry script's
    (scripts/orch_py/hook.py), as the logical path the hooks hand the model,
    not a symlink-resolved one: env's ENTRY_KEY as hook.py was run, a
    relative one taken against the working directory. Without it, the
    package's own location."""
    entry = env.get(ENTRY_KEY, "")
    if not entry:
        return str(Path(os.path.realpath(__file__)).parents[4])
    if not entry.startswith("/"):
        entry = os.getcwd() + "/" + entry
    return normalize_path(entry + "/../../..")
