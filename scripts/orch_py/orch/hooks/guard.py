"""The edit guard, PreToolUse on Edit, Write, MultiEdit and NotebookEdit.

Injected context is a suggestion that can drift an hour into a long planning
session - which is exactly when it matters. This is the mechanism half: while
planning is live and no flow has started, code edits are denied, and the
rejection lands back in the model's context as a correction.

Claude Code and Antigravity CLI; it does not arm on Junie (ADR-0025). On
Antigravity the root hooks.json runs it with `--host antigravity`, on
PreToolUse for each of agy's write tools, ANTIGRAVITY_WRITE_TOOLS, whose
names it checks itself, the path from the call's Path, else TargetFile. The
grilling marker under rootConversationId arms it, so a subagent is guarded
by its root session's planning. Its denies take agy's shape and
name /orch-flow to start a flow, and the absolute path of this plugin's
orch-quick-implement SKILL.md, whose read_file lifts the guard.

The allowlist of planning artifacts, and the planning records (glossary and
ADRs) that get their own redirect, are orch.planning_allowlist's, the one the
flow-start working-tree check reads too; the flow check is orch.flow_state's
flow_state_active.
"""
from __future__ import annotations

import os

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Mapping, Optional

from orch.hooks import core
from orch.host import ANTIGRAVITY


def repo_root(env: Mapping[str, str], directory: str) -> Optional[str]:
    """The root of the repo whose files the existing, physical <directory>
    holds, physical too; None when the file is somebody else's business: in
    no git repo, or in a git dir with no working tree of its own, or where
    git cannot run in <env>.

    Inside a git dir the file belongs to the repo whose git dir it is (a hook
    is code). A git dir with core.worktree set, a submodule's absorbed one,
    still answers --show-toplevel with its own tree, so this is asked first:
    the file is judged against the working tree above the outermost .git it
    sits in. A git dir that is no .git and sits under none (a separate git
    dir) names no working tree of its own: the file is judged against the
    repo its parent directory is in, and let go when there is none. A bare
    repo's files are let go."""
    # Imported only here, as repo_root runs only once the session is armed:
    # an unguarded session's edit pays for no adapter import.
    from orch.git import Git

    git = Git(env=env)
    try:
        inside, top = git.guard_probe_at(directory)
        if not inside:
            return top
        if git.bare_at(directory) is not False:
            return None
        common_gitdir = git.absolute_git_common_dir_at(directory)
        if common_gitdir is None:
            return None
        if common_gitdir.endswith("/.git"):
            outer_gitdir = common_gitdir
        elif "/.git/" in common_gitdir:
            outer_gitdir = common_gitdir.split("/.git/", 1)[0] + "/.git"
        else:
            return git.toplevel_at(common_gitdir.rpartition("/")[0])
    except OSError:
        # git cannot start in <env>: every rev-parse above fails alike.
        return None
    parent = outer_gitdir.rpartition("/")[0]
    # As `cd "$parent" && pwd -P`, which fails on an empty name.
    if not parent or not os.path.isdir(parent) or not os.access(parent, os.X_OK):
        return None
    return os.path.realpath(parent)


# agy's write and edit tools, the CLI's and the IDE's, each a PreToolUse
# group of the root hooks.json; the guard checks the name itself too, so a
# matcher agy ignores cannot widen it.
ANTIGRAVITY_WRITE_TOOLS = ("write_file", "edit_file", "replace_file_content",
                           "multi_replace_file_content", "write_to_file")


def _start_flow(host: str) -> str:
    """How a deny on <host> tells the model to start a flow."""
    if host == ANTIGRAVITY:
        return "run /%s" % core.ORCH_FLOW_SKILL
    return "call the Skill tool with \"orchestrator:%s\"" % core.ORCH_FLOW_SKILL


def _lift(host: str, env: Mapping[str, str]) -> str:
    """How a deny on <host> tells the model to lift the guard: on
    Antigravity, a read_file of this plugin's own orch-quick-implement
    SKILL.md, by its absolute path; elsewhere the Skill call. Junie has
    neither, since the guard does not arm there - ADR-0025."""
    if host == ANTIGRAVITY:
        from orch.hooks.quick_implement import SKILL as QUICK_IMPLEMENT

        return "read %s with the %s tool." % (core.skill_file(env, QUICK_IMPLEMENT),
                                              core.ANTIGRAVITY_READ_TOOL)
    from orch.hooks.quick_implement import SKILL as QUICK_IMPLEMENT

    return "call the Skill tool with \"orchestrator:%s\"." % QUICK_IMPLEMENT


def _source_reason(rel: str, host: str, env: Mapping[str, str]) -> str:
    """The denial of a source edit on <host>, naming how to start a flow and
    how to lift the guard."""
    from orch.planning_allowlist import planning_allowlist_text

    return (
        "Blocked by the orchestrator: this is a planning session and no flow has\n"
        "started, so '%s' should not be edited yet.\n"
        "\n"
        "Finish planning, then %s to write the\n"
        "handoff and begin the spec phase. Implementation happens in its own session, on\n"
        "its own branch, from a written spec.\n"
        "\n"
        "If the human chose quick implementation instead, lift this block:\n"
        "%s\n"
        "\n"
        "Planning artifacts you may still edit: %s."
        % (rel, _start_flow(host), _lift(host, env), planning_allowlist_text())
    )


def _unarmed_fast_path(stdin_text: str, env: Mapping[str, str]) -> bool:
    """Returns True when <stdin_text> is demonstrably an unarmed session on
    <env>, avoiding importing `json` on the common unguarded Edit/Write path.
    Returns False (deferring to full JSON parsing) on any ambiguity, escape,
    duplicate key or existing grilling marker."""
    if "\\u" in stdin_text:
        return False
    key = '"rootConversationId"' if env.get(core.HOST_KEY, "") == ANTIGRAVITY else '"session_id"'
    idx = stdin_text.find(key)
    if idx < 0:
        return True
    if stdin_text.find(key, idx + len(key)) >= 0:
        return False
    pos = idx + len(key)
    n = len(stdin_text)
    while pos < n and stdin_text[pos] in " \t\r\n":
        pos += 1
    if pos >= n or stdin_text[pos] != ":":
        return False
    pos += 1
    while pos < n and stdin_text[pos] in " \t\r\n":
        pos += 1
    if pos >= n or stdin_text[pos] != '"':
        return False
    end = stdin_text.find('"', pos + 1)
    if end < 0:
        return False
    session = stdin_text[pos + 1:end]
    if "\\" in session or "\x00" in session:
        return False
    if not session:
        return True
    return not os.path.exists(core.marker_path(env, core.GRILLING, session))


def main(stdin_text: str, env: Mapping[str, str]) -> core.Result:
    if _unarmed_fast_path(stdin_text, env):
        return core.Result()
    payload = core.read_payload(stdin_text, env)
    host = payload.host
    if host == ANTIGRAVITY and payload.tool not in ANTIGRAVITY_WRITE_TOOLS:
        return core.Result()
    # Only sessions the grilling hook has marked as planning are guarded. A
    # payload with no session_id is never guarded. On Junie the grilling hook
    # writes a marker under another name, which this hook never reads, so the
    # guard does not arm there - ADR-0025.
    if not payload.session:
        return core.Result()
    if not os.path.exists(core.marker_path(env, core.GRILLING, payload.session)):
        return core.Result()
    # The file being written, absolute and physical. Resolved only once the
    # session is armed: an unguarded session pays for no path work.
    file = core.tool_path(payload)
    if not file:
        return core.Result()
    # The repo policed is the file's own: the git toplevel of its nearest
    # existing ancestor directory. The payload cwd follows the model's cd and
    # decides nothing here.
    root = repo_root(env, core.existing_ancestor(file.rpartition("/")[0]))
    if root is None:
        return core.Result()
    # Imported only here, as the path work is done only once the session is
    # armed: orch.flow_state reaches most of the package, and an unguarded
    # session's edit pays for none of it.
    from orch.flow_state import flow_state_active, flow_state_file
    from orch.planning_allowlist import (PLANNING_RECORD_REDIRECT, planning_allowlisted,
                                         planning_excluded, planning_record)

    # root with no trailing /, so a repo at / gives the prefix / and not //.
    prefix = (root[:-1] if root.endswith("/") else root) + "/"
    # A flow is already running: the guard's job is done and the phases
    # police themselves from here. A done flow is not running, so it keeps the
    # guard armed.
    state_file = flow_state_file(root)
    if flow_state_active(state_file):
        return core.Result()
    # A file can fall outside root: a repo whose core.worktree names another
    # directory answers --show-toplevel with that directory. Such a file is
    # somebody else's business.
    if not file.startswith(prefix):
        return core.Result()
    rel = file[len(prefix):]
    # The flow state is written only by orch.sh, allowlisted directory or not.
    if file == state_file:
        return core.Result(core.deny(
            "Blocked by the orchestrator: '%s' is flow state, and flow state is written only"
            " by orch.sh. To begin a flow, %s." % (rel, _start_flow(host)), host))
    if planning_allowlisted(rel):
        return core.Result()
    # Under an allowlisted prefix but no planning artifact: say what to do.
    if planning_excluded(rel):
        return core.Result(core.deny(
            "Blocked by the orchestrator: '%s' is another checkout's source. Edit it from a"
            " session opened in that checkout." % rel, host))
    if planning_record(rel):
        return core.Result(core.deny(
            "Blocked by the orchestrator: '%s' is a record of decisions, and planning does not"
            " change records in place. %s" % (rel, PLANNING_RECORD_REDIRECT), host))
    return core.Result(core.deny(_source_reason(rel, host, env), host))
