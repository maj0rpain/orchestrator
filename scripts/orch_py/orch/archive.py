"""orch.sh's archive noun (ADR-0067), a bare global command: archives the
checkout's flow rather than deleting it - the moment a handoff is wanted back
is the moment it was thrown away, and the directory is git-excluded anyway.

In the main checkout, or any checkout but a side checkout, the flow moves
into the checkout's own .orchestrator/archive/. In a side checkout, git
worktree remove would delete the archive with the worktree - it deletes
ignored files - so the flow moves to the main checkout's archive first, and
only then is the worktree removed, never with force (ADR-0037); a refused
removal is kept and warned of, and the archive still counts as made, exit 0.

run(argv, root) takes the arguments after `archive`, as orch.sh hands them on,
and ignores them, as the bash noun did; it returns the exit code, and every
error dies through orch.common.die, exit 1. It keeps the bash noun's stdout,
exit codes and `orch:` messages.
"""
from __future__ import annotations

import os
import time
from typing import Callable, List, Mapping, Optional

from orch.common import die, stdout_write
from orch.flow_state import flow_state_file, require_state_exists
from orch.git import Git
from orch.side_checkout import (
    archive_flow,
    archive_root,
    side_checkout_archive_and_remove_or_exit,
)


def run(
    argv: List[str],
    root: str,
    git=None,
    env: Optional[Mapping[str, str]] = None,
    clock: Callable[[], float] = time.time,
) -> int:
    """`orch.sh archive` in the checkout root <root> cli.main resolved: the
    real git adapter and the process's environment unless a test hands in
    others, the archive directory stamped by <clock>. Every git read runs
    through the adapter bound at <root> once, here, wherever the process
    runs: the checkout's kind, the main checkout, the ticket-worktree
    refusal and the removal."""
    env = os.environ if env is None else env
    git = Git() if git is None else git
    checkout = git.at(root)
    require_state_exists(flow_state_file(root), env)
    home = archive_root(checkout, root)
    if home is None:
        die("could not read the checkouts - nothing was archived")
    # Only a side checkout archives anywhere but in place.
    if home == root:
        stdout_write(archive_flow(checkout, root, home, root, clock) + "\n")
        return 0
    # The directory the command runs in, read before the removal: the close
    # note's test of whether the session's working directory is gone.
    here = os.path.realpath(os.getcwd())
    # A refused removal is kept and warned of: the archive has still succeeded.
    side_checkout_archive_and_remove_or_exit(checkout, root, home, here, "warn", root,
                                              clock)
    return 0
