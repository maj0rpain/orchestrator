"""The Merge wait module, a concept module with no noun: how long the merge
queue has waited on a PR. A wait start is the tick's clock when a tick first
had to wait on a PR whose head is up to date with its base. It is kept in a
wait file of this clone, <autopilot dir>/merge-wait/<pr>-<head SHA>, holding
epoch seconds, so each head has its own. The first of a head's syncs that a
later tick is to finish starts a wait of its own, on the syncs, in the file of
that name ending in -sync.

The autopilot noun's `tick` asks whether a wait is over (wait_over), which
starts it, and ends it once the PR has left the queue or is passed over
(wait_end, waits_end_but). A file that is lost, does not read as an epoch or is
dated in the future only starts the wait again.
"""
from __future__ import annotations

import os
import re
from typing import Container, Tuple

from orch.autopilot_session import autopilot_dir
from orch.common import file_write_atomic, is_positive_int, read_text, rm_f_or_raise, warn

# What a wait is on, as its file's name ends: an up-to-date PR, or its syncs.
ON_PR = ""
ON_SYNC = "-sync"
# A wait file's name; anything else in the directory is left alone.
WAIT_NAME = re.compile(r"(?P<pr>[0-9]+)-(?P<head>[0-9a-f]+)(?P<on>%s|%s)" % (ON_PR, ON_SYNC))


def waits_dir(main: str) -> str:
    """Where the wait files live under the main checkout <main>."""
    return autopilot_dir(main) + "/merge-wait"


def wait_path(main: str, pr: int, head: str, on: str) -> str:
    """The file of the wait <on>, ON_PR or ON_SYNC, of PR #<pr> at the head
    SHA <head>."""
    return "%s/%d-%s%s" % (waits_dir(main), pr, head, on)


def wait_over(main: str, pr: int, head: str, on: str, limit: float, at: int) -> bool:
    """Whether the wait <on> of PR #<pr> at <head> has lasted <limit> seconds at
    the epoch <at>, starting it then where it has no start. A start that cannot be
    written is warned of, and the wait is not over."""
    path = wait_path(main, pr, head, on)
    text = read_text(path) or ""
    if is_positive_int(text) and int(text) <= at:
        return at - int(text) >= limit
    if not file_write_atomic(path, "%d\n" % at):
        warn("could not write the wait file %s: PR #%d waits with no limit until it can be"
             % (path, pr))
        return False
    return limit <= 0


def wait_end(main: str, pr: int, head: str) -> None:
    """Ends the waits on PR #<pr> at <head>, where there are any."""
    for on in (ON_PR, ON_SYNC):
        _wait_file_remove(wait_path(main, pr, head, on))


def _wait_file_remove(path: str) -> None:
    """Removes the wait file at <path>, warning where it cannot."""
    try:
        rm_f_or_raise(path)
    except OSError as failed:
        warn("could not remove the wait file %s: %s - the next tick tries again"
             % (path, failed.strerror))


def waits_end_but(main: str, unread: Container[int], waiting: Container[Tuple[int, str]]) -> None:
    """Ends every wait but those on the PRs <unread>, whose state is not
    known, and those on the (PR, head SHA) pairs <waiting>."""
    folder = waits_dir(main)
    try:
        names = sorted(os.listdir(folder))
    except FileNotFoundError:
        return
    except OSError as failed:
        warn("could not list the wait files in %s: %s - the next tick tries again"
             % (folder, failed.strerror))
        return
    for name in names:
        wait = WAIT_NAME.fullmatch(name)
        if wait is None:
            continue
        pr, head = int(wait.group("pr")), wait.group("head")
        if pr not in unread and (pr, head) not in waiting:
            _wait_file_remove(wait_path(main, pr, head, wait.group("on")))
