"""orch.sh's archive noun (ADR-0067), a bare global command, and the archive
concept it serves: archives the checkout's flow rather than deleting it - the
moment a handoff is wanted back is the moment it was thrown away, and the
directory is git-excluded anyway.

The concept: which .orchestrator/ entries belong to no flow and stay in place
(FLOW_LESS_ENTRIES), where a flow is archived (archive_root, the one rule for
the home), the exclusive <stamp>-<slug>[-N] archive directory, the move across
file systems, state.json moving last, and the refusal while ticket worktrees
are left under the checkout (archive_refuse_ticket_worktrees). archive_flow is
the archive itself; init calls it to archive a done flow, and the side
checkout's teardown and sweep call it with the main checkout as the home.

The noun: in the main checkout, or any checkout but a side checkout, the flow
moves into the checkout's own .orchestrator/archive/. In a side checkout, git
worktree remove would delete the archive with the worktree - it deletes
ignored files - so the flow moves to the main checkout's archive first, and
only then is the worktree removed, never with force (ADR-0037), through the
side checkout's teardown in orch.side_checkout; a refused removal is kept and
warned of, and the archive still counts as made, exit 0.

run(argv, root) takes the arguments after `archive`, as orch.sh hands them on,
and ignores them, as the bash noun did; it returns the exit code, and every
error dies through orch.common.die, exit 1. It keeps the bash noun's stdout,
exit codes and `orch:` messages.
"""
from __future__ import annotations

import errno
import os
import shutil
import time
from typing import Callable, List, Mapping, Optional

from orch.checkout import checkout_kind, refuse_ticket_worktrees
from orch.common import ORCH_DIR_NAME, die, dir_stamp, mkdir_p_or_die, stdout_write
from orch.flow_state import flow_state_file, flow_state_get_many, require_state_exists
from orch.git import Git

# The top-level entries under .orchestrator/ that belong to no flow, which
# archive_flow leaves in place: the archive itself, the side checkouts, the
# working directories of a standalone spec review (spec-review/<n>/, an
# unattended one included) and of a review pass (review-pass/<branch>/), of an
# audit run (audit/<kind>-<stamp>/), the autopilot watcher's records
# (autopilot/, kept under the main checkout for the watcher), and the
# breakdown save points (breakdown/<parent>/) and saved ticket reports
# (reports/<n>.md), which are keyed by issue number and shared between a flow
# and flow-less work in the same checkout, the verification runs' records and
# checkout identity token (verification/), which key a command in a checkout
# whatever flow it is in, and the stored totals of re-callable waits (wait/),
# which outlive the phase that started them. The rule: an entry a command
# creates for work that belongs to no flow goes on this list; every other
# entry is the flow's, a spec phase's freely named round directories and a
# flow's spec review round directories (spec-rounds/<k>/) included. The round
# marker lives in the handoff folder, so it goes with it. The one copy of the
# list: tests/test_flow_less_entries.py checks every entry the code builds is
# classified by it.
FLOW_LESS_ENTRIES = ("archive", "checkouts", "spec-review", "review-pass", "audit",
                     "autopilot", "breakdown", "reports", "verification", "wait")


def archive_root(git, root: str) -> str:
    """The checkout whose .orchestrator/archive/ receives the flow in the
    checkout at <root> - the one computation of the rule. A side checkout's
    flow goes to the main checkout's archive; any other checkout, a ticket
    or hand-made worktree included, archives in place. Dies when the
    checkouts cannot be read, or <root> is a side checkout and the main
    checkout cannot be read - never archiving a side checkout's flow in
    place."""
    kind = checkout_kind(git, root)
    home = git.main_checkout() if kind == "side" else root
    if kind is None or home is None:
        die("could not read the checkouts - nothing was archived")
    return home


def archive_refuse_ticket_worktrees(git, root: str) -> None:
    """Refuses while ticket worktrees are left under the checkout at <root>,
    the one place the archive's reason is given."""
    refuse_ticket_worktrees(git, root, "moving them would break git's record of them")


def _move_into(entry: str, dest: str) -> bool:
    """mv <entry> <dest>/: whether it moved - renamed, or across file
    systems copied and removed."""
    target = os.path.join(dest, os.path.basename(entry))
    try:
        os.rename(entry, target)
    except OSError as err:
        if err.errno != errno.EXDEV:
            return False
        try:
            shutil.move(entry, target)
        except (OSError, shutil.Error):
            return False
    return True


def _make_archive_dir(base: str) -> str:
    """Makes <base>, a flow's archive directory, its parent made if missing,
    or - when the name is already taken - <base>-2, then -3 and so on: the
    first name nothing else holds, each taken by an exclusive mkdir, so no
    two archives ever share a directory. Gives the directory made. A failure
    other than a taken name dies naming the directory tried; one making the
    parent names <base>."""
    unmade = "could not create the archive directory %s - nothing was archived"
    mkdir_p_or_die(os.path.dirname(base), unmade % base)
    dest, suffix = base, 1
    while True:
        try:
            os.mkdir(dest)
            return dest
        except FileExistsError:
            suffix += 1
            dest = "%s-%d" % (base, suffix)
        except OSError:
            die(unmade % dest)


def archive_flow(git, root: str, here_root: str, clock: Callable[[], float] = time.time,
                 home: Optional[str] = None) -> str:
    """Moves the flow in the checkout at <root> into a directory of its own
    under <home>'s .orchestrator/archive/, named <stamp>-<slug> for
    <clock>'s stamp and the flow's slug - or, when that name is already
    taken, <stamp>-<slug>-2, then -3 and so on (see _make_archive_dir) - and
    gives the directory made, relative to <here_root>, the checkout the
    command runs in, when inside it, else in full. <home> is the caller's
    when it holds one; when None it is resolved first, by archive_root.

    Refuses while ticket worktrees are left under <root>. A failed listing
    of <root>'s .orchestrator/ dies naming it before anything is made or
    moved - a missing one too, since every caller archives only a flow whose
    state.json it has seen. A failed archive-directory creation or move dies
    naming the path. state.json moves last, so a move failing partway leaves
    the flow recognisable where it stands - the entries already moved stay in
    the new archive directory, the rest in place, the message naming both -
    and a rerun archives what is left into a fresh directory. There is no
    rollback."""
    home = archive_root(git, root) if home is None else home
    orch = os.path.join(root, ORCH_DIR_NAME)
    state_file = flow_state_file(root)
    archive_refuse_ticket_worktrees(git, root)
    # A state.json that is not exactly one JSON object still archives - abort
    # is the remedy for it - under a slug standing in for the one it cannot
    # give.
    state = flow_state_get_many(state_file, ("slug",))
    slug = state["slug"] if state is not None else "unreadable"
    try:
        names = sorted(name for name in os.listdir(orch) if not name.startswith("."))
    except OSError:
        die("could not list %s - nothing was archived" % orch)
    dest = _make_archive_dir(
        os.path.join(home, ORCH_DIR_NAME, "archive", dir_stamp(clock) + "-" + slug))
    entries = [
        os.path.join(orch, name) for name in names
        if name not in FLOW_LESS_ENTRIES and os.path.exists(os.path.join(orch, name))
        and os.path.join(orch, name) != state_file
    ]
    if os.path.exists(state_file):
        entries.append(state_file)
    for i, entry in enumerate(entries):
        if not _move_into(entry, dest):
            die("could not move %s into %s - moved there: %s; left in place: %s"
                % (entry, dest, " ".join(entries[:i]) or "nothing", " ".join(entries[i:])))
    prefix = here_root + "/"
    return dest[len(prefix):] if dest.startswith(prefix) else dest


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
    # Only a side checkout archives anywhere but in place.
    if home == root:
        stdout_write(archive_flow(checkout, root, root, clock, home=home) + "\n")
        return 0
    # Deferred: orch.side_checkout imports this module at its top for the
    # archive, so a top-level import here would be an import-time cycle.
    from orch.side_checkout import side_checkout_archive_and_remove_or_exit
    # The directory the command runs in, read before the removal: the close
    # note's test of whether the session's working directory is gone.
    here = os.path.realpath(os.getcwd())
    # A refused removal is kept and warned of: the archive has still succeeded.
    side_checkout_archive_and_remove_or_exit(checkout, root, home, here, "warn", root,
                                              clock)
    return 0
