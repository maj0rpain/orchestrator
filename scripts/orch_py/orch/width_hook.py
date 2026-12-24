"""width_hook: the repo's own dev width hook, which scripts/dev/hook-edit-width.py
runs for the project's .claude/settings.json - never the plugin's
hooks/hooks.json, so it is not under orch.hooks, the plugin's shipped hooks.

After an Edit, Write or MultiEdit it checks the edited file: on a regular .md
or .sh file inside a git repo, orch.width's findings (its per-file form, the
repo root as its root), then on a .sh file shellcheck's at warning severity,
run from the repo root when shellcheck is on PATH.

A Bash call is checked the same way on every .md or .sh file it changed in the
checkout holding its cwd, each judged with that checkout's root as its root,
so no file costs a root lookup of its own. PreToolUse snapshots that
checkout's dirty and untracked .md and .sh files with their content hashes
(Git.dirty_file_hashes: one status listing and at most one hash run, whatever
the number of dirty files, and none when no such file is dirty) into
$TMPDIR/orch-width-hook-<session>-<tool use> (/tmp when TMPDIR is unset or
empty; every byte of "<session>-<tool use>" outside [A-Za-z0-9_-] mapped to _).
Its first line is "root<TAB><checkout root>", then one "<hash><TAB><path>"
line per file. PostToolUse and PostToolUseFailure list them again and check
each listed line the snapshot lacks - a new file, a renamed one under its new
path, a dirty one the call changed - then remove the snapshot. Post stays
silent and drops the snapshot when the payload has no cwd, or its cwd is in
another checkout than Pre's or in none, and when the listing fails; once it has
read the snapshot it removes it on every path, an unexpected failure included.
No tool_use_id, or another event, exits 0. Paths are carried surrogate-escaped,
so a name invalid in UTF-8 is checked and named as it is.

Findings go to stderr and the hook exits 2; every other case - and every
unexpected failure - exits 0 with no output, and it never blocks a call. It
reads its payload as JSON with the standard library, needing no jq. A port of
the deleted bash hook, save one difference: that hook judged each file a Bash
call changed by the file's own repo root, where this one uses the checkout's
root, so a file under a nested repo is judged by the outer checkout's coverage.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from typing import Callable, Mapping, Optional, Tuple

from orch import width
from orch.common import read_bytes, rm_f
from orch.git import Git
from orch.hooks.core import Result, jq_text_or_empty

# The suffixes of the files the hook checks, and so of those it hashes.
_CHECKED_SUFFIXES = (".md", ".sh")

# The bytes a snapshot's key keeps; every other byte becomes "_".
_KEY_BYTES = frozenset(b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_-")

# The shellcheck runner: given the repo root and the file as the hook was
# given it, shellcheck's (stdout, stderr), run from the root; None when
# shellcheck is not on PATH.
Shellcheck = Callable[[str, str], Optional[Tuple[str, str]]]


def shellcheck_runner(env: Mapping[str, str]) -> Shellcheck:
    """The real shellcheck runner, finding shellcheck on <env>'s PATH and
    running it in <env>."""
    def runner(root: str, file: str) -> Optional[Tuple[str, str]]:
        program = shutil.which("shellcheck", path=env.get("PATH", os.defpath))
        if program is None:
            return None
        ran = subprocess.run([program, "-S", "warning", file], cwd=root, env=dict(env),
                             stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE)
        return (ran.stdout.decode("utf-8", "surrogateescape"),
                ran.stderr.decode("utf-8", "surrogateescape"))
    return runner


def _checkable(file: str) -> bool:
    """Whether <file> is a regular .md or .sh file, the one kind the hook
    checks."""
    return bool(file) and os.path.isfile(file) and file.endswith(_CHECKED_SUFFIXES)


def check_file_in(root: str, file: str, shellcheck: Shellcheck) -> str:
    """The findings for <file>, a regular .md or .sh file inside the repo at
    <root>: its width findings, named by its path inside <root>, plus
    shellcheck's on a .sh file, run from <root>, joined by newlines with no
    trailing one. <root> is taken as given, and no root is looked up: the
    Bash path passes the root its snapshot records."""
    found = [line.decode("utf-8", "surrogateescape")
             for line in width.files_findings([file], root)]
    if file.endswith(".sh"):
        ran = shellcheck(root, file)
        if ran is not None:
            said = (ran[0] + ran[1]).rstrip("\n")
            if said:
                found.append(said)
    return "\n".join(found)


def check_file(file: str, git: Git, shellcheck: Shellcheck) -> str:
    """The Edit path's check: check_file_in's findings for <file>, judged by
    its own repo root, which one lookup (the toplevel of <git> bound at the
    file's directory) gives; "" for a file that is not a regular .md or .sh file,
    or is outside a repo, which costs no lookup when it is not one."""
    if not _checkable(file):
        return ""
    root = git.at(os.path.dirname(file) or ".").toplevel()
    if not root:
        return ""
    return check_file_in(root, file, shellcheck)


def _report(findings: str) -> Result:
    """Exit 0 for no findings, else <findings> on stderr at exit 2."""
    return Result(err=findings + "\n", status=2) if findings else Result()


def snapshot_path(env: Mapping[str, str], session: str, use_id: str) -> str:
    """Where a Bash call's snapshot goes: under <env>'s TMPDIR (/tmp when it
    is unset or empty), named for <session> and <use_id>, every byte of
    their key outside [A-Za-z0-9_-] mapped to _."""
    key = bytes(byte if byte in _KEY_BYTES else ord("_")
                for byte in ("%s-%s" % (session, use_id)).encode("utf-8", "surrogatepass"))
    return "%s/orch-width-hook-%s" % (env.get("TMPDIR") or "/tmp", key.decode("ascii"))


def _entry(hash_: str, path: str) -> bytes:
    """A snapshot's line for one dirty file, its newline included."""
    return os.fsencode(hash_) + b"\t" + os.fsencode(path) + b"\n"


def _snapshot(snap: str, cwd: str, git: Git) -> None:
    """PreToolUse: the dirty .md and .sh files of the checkout holding <cwd>,
    recorded at <snap>. A listing that fails, or a snapshot that cannot be
    written, leaves none."""
    root = git.at(cwd).toplevel() if cwd else None
    if not root:
        return
    listing = git.at(root).dirty_file_hashes(_CHECKED_SUFFIXES)
    if listing is None:
        return
    try:
        with open(snap, "wb") as handle:
            handle.write(b"root\t" + os.fsencode(root) + b"\n")
            handle.write(b"".join(_entry(hash_, path) for hash_, path in listing))
    except OSError:
        rm_f(snap)


def _changed(snap: str, cwd: str, git: Git, shellcheck: Shellcheck) -> str:
    """PostToolUse: the findings of every regular .md or .sh file listed
    dirty now whose line the snapshot at <snap> lacks, each judged by the
    snapshot's root, joined by newlines; "" when <cwd> is not in the checkout
    the snapshot records, or the listing fails. The cwd check is its one root
    lookup."""
    recorded = read_bytes(snap)
    head = recorded.split(b"\n", 1)[0]
    if not cwd or not head.startswith(b"root\t"):
        return ""
    root = os.fsdecode(head[len(b"root\t"):])
    if not os.path.isdir(root) or git.at(cwd).toplevel() != root:
        return ""
    listing = git.at(root).dirty_file_hashes(_CHECKED_SUFFIXES)
    if listing is None:
        return ""
    before = set(recorded.split(b"\n"))
    found = []
    for hash_, path in listing:
        if _entry(hash_, path)[:-1] in before:
            continue
        file = os.path.join(root, path)
        if not _checkable(file):
            continue
        findings = check_file_in(root, file, shellcheck)
        if findings:
            found.append(findings)
    return "\n".join(found)


def _bash(payload: dict, env: Mapping[str, str], git: Git, shellcheck: Shellcheck) -> Result:
    """The Bash path: PreToolUse snapshots, PostToolUse and
    PostToolUseFailure compare, any other event exits 0."""
    event = jq_text_or_empty(payload.get("hook_event_name"))
    cwd = jq_text_or_empty(payload.get("cwd"))
    use_id = jq_text_or_empty(payload.get("tool_use_id"))
    if not use_id:
        return Result()
    snap = snapshot_path(env, jq_text_or_empty(payload.get("session_id")), use_id)
    if event == "PreToolUse":
        _snapshot(snap, cwd, git)
        return Result()
    if event not in ("PostToolUse", "PostToolUseFailure") or not os.path.isfile(snap):
        return Result()
    try:
        return _report(_changed(snap, cwd, git, shellcheck))
    finally:
        rm_f(snap)


def _hook(stdin_text: str, env: Mapping[str, str], git: Git,
          shellcheck: Shellcheck) -> Result:
    payload = json.loads(stdin_text)
    if payload is not None and not isinstance(payload, dict):
        return Result()
    payload = payload or {}
    if jq_text_or_empty(payload.get("tool_name")) == "Bash":
        return _bash(payload, env, git, shellcheck)
    tool_input = payload.get("tool_input")
    if tool_input is not None and not isinstance(tool_input, dict):
        return Result()
    file = jq_text_or_empty((tool_input or {}).get("file_path"))
    return _report(check_file(file, git, shellcheck))


def main(stdin_text: str, env: Mapping[str, str], git: Optional[Git] = None,
         shellcheck: Optional[Shellcheck] = None) -> Result:
    """The hook on the payload <stdin_text>, in the environment <env>: its
    result, findings on stderr at exit 2, else nothing at exit 0."""
    try:
        return _hook(stdin_text, env, git if git is not None else Git(env=env),
                     shellcheck if shellcheck is not None else shellcheck_runner(env))
    except Exception:  # noqa: BLE001 - every unexpected failure exits 0 silently
        return Result()
