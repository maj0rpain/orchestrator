"""The helpers that take the git adapter, beside it: the directories the
plugin keeps out of git status (EXCLUDED_DIRS) and the git exclude writer that
keeps them out (exclude_orch_dirs, exclude_line, exclude_missing), the clone's
common directory, dying where there is none (git_common_dir_or_die), the keys
a git config scope holds, dying where git cannot read it
(config_scope_read_or_die), and one key's value, dying the same way
(config_value_or_die). orch.git stays the
adapter alone."""
from __future__ import annotations

import os

from orch.common import ORCH_DIR_NAME, die, list_join, read_raw

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Dict, List, Optional, Sequence

# The directories the plugin writes to and keeps out of git status: its own,
# and .scratch/, where planning drafts land.
EXCLUDED_DIRS = (ORCH_DIR_NAME + "/", ".scratch/")


def git_common_dir_or_die(git, code: int = 1) -> str:
    """The clone's common directory, an existing one, as the git adapter
    <git> reads it; dies, exit <code>, when git answers none, or one that is
    not there."""
    common = git.git_common_dir()
    if common is None or not os.path.isdir(common):
        die("could not find the clone's git common directory", code)
    return common


def _exclude_file(common: str) -> str:
    """The clone's shared info/exclude, under its common directory <common> -
    the only one git reads, so a linked worktree writes it too."""
    return common + "/info/exclude"


def exclude_orch_dirs(git, code: int = 1) -> None:
    """Keeps every EXCLUDED_DIRS entry out of git status through the clone's
    shared info/exclude, never a tracked .gitignore, read through the git
    adapter <git>; dies, exit <code>, as exclude_line does."""
    exclude_line(EXCLUDED_DIRS, git, code)


def exclude_line(lines: Sequence[str], git, code: int = 1) -> None:
    """Makes each of <lines> a line of the clone's shared info/exclude,
    through the git adapter <git>: appends those exclude_missing finds absent,
    making the file's directory first and ending an unterminated last line
    first, so the first line added is never glued onto the user's pattern.
    Does nothing when none is missing; dies, exit <code>, as
    git_common_dir_or_die does, before it makes or writes anything, and naming
    the missing lines and the file when the write fails."""
    path = _exclude_file(git_common_dir_or_die(git, code))
    missing = _exclude_missing_at(lines, path)
    if not missing:
        return
    added = "".join(line + "\n" for line in missing).encode("utf-8", "surrogateescape")
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a+b") as f:
            end = f.seek(0, os.SEEK_END)
            if end:
                f.seek(end - 1)
                if f.read(1) != b"\n":
                    added = b"\n" + added
            f.write(added)
    except OSError:
        die("cannot add %s to the git exclude file %s" % (list_join(missing), path), code)


def _exclude_missing_at(lines: Sequence[str], path: Optional[str]) -> List[str]:
    """Each of the non-empty <lines> the file at <path> lacks as a whole
    line: every one when it cannot be read, or <path> is None."""
    text = None if path is None else read_raw(path)
    present = set() if text is None else set(text.split("\n"))
    return [line for line in lines if line and line not in present]


def exclude_missing(lines: Sequence[str], git) -> List[str]:
    """Each of the non-empty <lines> the clone's shared info/exclude, read
    through the git adapter <git>, lacks as a whole line, in order: every one
    when the file cannot be read, or git answers no common directory."""
    common = git.git_common_dir()
    return _exclude_missing_at(lines, None if common is None else _exclude_file(common))


def config_scope_read_or_die(git, scope: str, pattern: str) -> Dict[str, str]:
    """The keys at <scope> matching <pattern>, through the git adapter
    <git>'s config_regexp; dies with `cannot read <scope> git config` where
    git cannot read that scope's config, so it never reads as no keys."""
    keys = git.config_regexp(scope, pattern)
    if keys is None:
        die("cannot read %s git config" % scope)
    return keys


def config_value_or_die(git, key: str) -> Optional[str]:
    """The value of <key>, through the git adapter <git>'s config_value: the
    value with its ASCII whitespace trimmed, or None when it is unset or
    blank; dies with `cannot read git config` where git cannot read the
    config, so it never reads as unset. The line names no scope: `git config
    --get` reads them all and does not say which one failed."""
    value = git.config_value(key)
    if value is not None and not isinstance(value, str):
        # Neither a value nor None: the adapter's GitFailure.
        die("cannot read git config")
    return value
