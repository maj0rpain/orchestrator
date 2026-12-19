"""The helpers that take the git adapter, beside it: the directories the
plugin keeps out of git status (EXCLUDED_DIRS) and the git exclude writer that
keeps them out (exclude_orch_dirs, exclude_line, exclude_missing), the
working tree's status (tree_status) and the clean-tree refusal bash's
require_clean_tree made (require_clean_tree), the keys a git config scope
holds, dying where git cannot read it (config_scope_read_or_die), and one
key's value, dying the same way (config_value_or_die). orch.git stays the
adapter alone, with its fake."""
from __future__ import annotations

import os

from orch.common import ORCH_DIR_NAME, die, list_join, read_raw

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Dict, List, Optional, Sequence, Tuple

# The directories the plugin writes to and keeps out of git status: its own,
# and .scratch/, where planning drafts land.
EXCLUDED_DIRS = (ORCH_DIR_NAME + "/", ".scratch/")


def _exclude_file(git) -> str:
    """The clone's shared info/exclude, under the common directory the git
    adapter <git> reads - the only one git reads, so a linked worktree writes
    it too. Under "" when the read fails."""
    return (git.git_common_dir() or "") + "/info/exclude"


def exclude_orch_dirs(git) -> None:
    """Keeps every EXCLUDED_DIRS entry out of git status through the clone's
    shared info/exclude, never a tracked .gitignore, read through the git
    adapter <git>; dies as exclude_line does."""
    exclude_line(EXCLUDED_DIRS, git)


def exclude_line(lines: Sequence[str], git) -> None:
    """Makes each of <lines> a line of the clone's shared info/exclude,
    through the git adapter <git>: appends those exclude_missing finds absent,
    making the file's directory first and ending an unterminated last line
    first, so the first line added is never glued onto the user's pattern.
    Does nothing when none is missing; dies naming the missing lines and the
    file when the write fails."""
    path = _exclude_file(git)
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
        die("cannot add %s to the git exclude file %s" % (list_join(missing), path))


def _exclude_missing_at(lines: Sequence[str], path: str) -> List[str]:
    text = read_raw(path)
    present = set() if text is None else set(text.split("\n"))
    return [line for line in lines if line and line not in present]


def exclude_missing(lines: Sequence[str], git) -> List[str]:
    """Each of the non-empty <lines> the clone's shared info/exclude, read
    through the git adapter <git>, lacks as a whole line, in order: every one
    when the file cannot be read."""
    return _exclude_missing_at(lines, _exclude_file(git))


def tree_status(git, path: str) -> Tuple[Optional[str], str]:
    """As bash's tree_status was, its bash copy gone: the working tree at
    <path>'s `git status --porcelain --untracked-files=normal` text, read
    through the git adapter <git> bound there - empty when it is clean,
    untracked files counted whatever the user's git config - and "". A git status that cannot run must never
    read as a clean tree, so instead (None, the line saying why, naming
    git's first error line)."""
    status = git.at(path).status()
    if not isinstance(status, str):
        return None, ("git status failed - cannot check the working tree: "
                      + status.stderr.split("\n", 1)[0])
    return status, ""


def require_clean_tree(git, path: str, dirty: str) -> None:
    """As bash's require_clean_tree was, its bash copy gone: returns when
    the working tree at <path> is clean (tree_status). Dies with <dirty> when it is dirty, and with
    tree_status's own line when git status cannot run: that must refuse,
    never read as a clean tree."""
    status, why = tree_status(git, path)
    if status is None:
        die(why)
    if status:
        die(dirty)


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
    trimmed value, or None when it is unset or blank; dies with `cannot read
    git config` where git cannot read the config, so it never reads as
    unset. The line names no scope: `git config --get` reads them all and
    does not say which one failed."""
    value = git.config_value(key)
    if value is not None and not isinstance(value, str):
        # Neither a value nor None: the adapter's GitFailure.
        die("cannot read git config")
    return value
