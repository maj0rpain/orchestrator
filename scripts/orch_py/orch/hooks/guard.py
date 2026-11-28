"""The edit guard, PreToolUse on Edit, Write, MultiEdit and NotebookEdit.

Injected context is a suggestion that can drift an hour into a long planning
session - which is exactly when it matters. This is the mechanism half: while
planning is live and no flow has started, code edits are denied, and the
rejection lands back in the model's context as a correction.

The allowlist of planning artifacts, and the planning records (glossary and
ADRs) that get their own redirect, are orch.planning_allowlist's, the one the
flow-start working-tree check reads too; the flow check is orch.flow_state's
flow_state_active.
"""
from __future__ import annotations

import os
import subprocess
from typing import Mapping, Optional

from orch.hooks import core
from orch.planning_allowlist import (PLANNING_RECORD_REDIRECT, planning_allowlist_text,
                                     planning_allowlisted, planning_excluded, planning_record)


def _git(env: Mapping[str, str], directory: str, *args: str) -> Optional[str]:
    """What `git -C <directory> <args>` prints in <env>, its trailing
    newlines stripped as a command substitution strips them; None when it
    fails or git cannot run. Its stderr is dropped."""
    try:
        run = subprocess.run(["git", "-C", directory, *args], env=dict(env),
                             stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL)
    except OSError:
        return None
    if run.returncode != 0:
        return None
    return run.stdout.decode("utf-8", "surrogateescape").rstrip("\n")


def repo_root(env: Mapping[str, str], directory: str) -> Optional[str]:
    """The root of the repo whose files the existing, physical <directory>
    holds, physical too; None when the file is somebody else's business: in
    no git repo, or in a git dir with no working tree of its own.

    Inside a git dir the file belongs to the repo whose git dir it is (a hook
    is code). A git dir with core.worktree set, a submodule's absorbed one,
    still answers --show-toplevel with its own tree, so this is asked first:
    the file is judged against the working tree above the outermost .git it
    sits in. A git dir that is no .git and sits under none (a separate git
    dir) names no working tree of its own: the file is judged against the
    repo its parent directory is in, and let go when there is none. A bare
    repo's files are let go."""
    if _git(env, directory, "rev-parse", "--is-inside-git-dir") != "true":
        return _git(env, directory, "rev-parse", "--show-toplevel")
    if _git(env, directory, "rev-parse", "--is-bare-repository") != "false":
        return None
    common_gitdir = _git(env, directory, "rev-parse", "--path-format=absolute",
                         "--git-common-dir")
    if common_gitdir is None:
        return None
    if common_gitdir.endswith("/.git"):
        outer_gitdir = common_gitdir
    elif "/.git/" in common_gitdir:
        outer_gitdir = common_gitdir.split("/.git/", 1)[0] + "/.git"
    else:
        return _git(env, common_gitdir.rpartition("/")[0], "rev-parse", "--show-toplevel")
    parent = outer_gitdir.rpartition("/")[0]
    # As `cd "$parent" && pwd -P`, which fails on an empty name.
    if not parent or not os.path.isdir(parent) or not os.access(parent, os.X_OK):
        return None
    return os.path.realpath(parent)


def _source_reason(rel: str) -> str:
    """The denial of a source edit. It names only the Skill lift: the guard
    does not arm on Junie - ADR-0025."""
    return (
        "Blocked by the orchestrator: this is a planning session and no flow has\n"
        "started, so '%s' should not be edited yet.\n"
        "\n"
        "Finish planning, then call the Skill tool with \"orchestrator:orch-flow\" to write the\n"
        "handoff and begin the spec phase. Implementation happens in its own session, on\n"
        "its own branch, from a written spec.\n"
        "\n"
        "If the human chose quick implementation instead, lift this block:\n"
        "call the Skill tool with \"orchestrator:orch-quick-implement\".\n"
        "\n"
        "Planning artifacts you may still edit: %s." % (rel, planning_allowlist_text())
    )


def main(stdin_text: str, env: Mapping[str, str]) -> core.Result:
    payload = core.read_payload(stdin_text)
    # Only sessions the grilling hook has marked as planning are guarded. A
    # payload with no session_id is never guarded. On Junie the grilling hook
    # writes a marker under another name, which this hook never reads, so the
    # guard does not arm there - ADR-0025.
    if not payload.session:
        return core.Result()
    if not os.path.exists(core.marker_path(env, "grilling", payload.session)):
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
            " by orch.sh. To begin a flow, call the Skill tool with \"orchestrator:orch-flow\"."
            % rel))
    if planning_allowlisted(rel):
        return core.Result()
    # Under an allowlisted prefix but no planning artifact: say what to do.
    if planning_excluded(rel):
        return core.Result(core.deny(
            "Blocked by the orchestrator: '%s' is another checkout's source. Edit it from a"
            " session opened in that checkout." % rel))
    if planning_record(rel):
        return core.Result(core.deny(
            "Blocked by the orchestrator: '%s' is a record of decisions, and planning does not"
            " change records in place. %s" % (rel, PLANNING_RECORD_REDIRECT)))
    return core.Result(core.deny(_source_reason(rel)))
