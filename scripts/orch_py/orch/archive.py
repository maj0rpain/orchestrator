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

archive_flow and archive_root never die: every case in which nothing, or
only part, of a flow was archived raises ArchiveRefused, a reason and its
detail lines, which each caller words itself; a caller that dies of one
does so inside archive_refusal_dies.

run(argv, context) takes the arguments after `archive`, as orch.sh hands them
on, and ignores them, as the bash noun did, and the run's context, which it
works in; it returns the exit code, and every error dies through
orch.common.die, exit 1, a refused archive with its full message. It keeps the
bash noun's stdout, exit codes and `orch:` messages.
"""
from __future__ import annotations

import errno
import os
import shutil
import time
from contextlib import contextmanager
from typing import Callable, Iterator, List, Optional, Sequence

TYPE_CHECKING = False
if TYPE_CHECKING:
    from orch.cli import RunContext

from orch.checkout import (CHECKOUTS_UNREADABLE, BoundCheckout,
                           ticket_worktrees_among, ticket_worktrees_refusal)
from orch.common import ORCH_DIR_NAME, die, dir_stamp, refusal_text, stdout_write
from orch.flow_state import flow_state_file, flow_state_get_many, require_state_exists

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


class ArchiveRefused(Exception):
    """The archive's refusal: nothing, or only part, of a flow was archived.
    <reason> is one line, with no `orch: ` prefix and no trailing colon;
    <details> are the lines under it, which may be none. Each caller words
    it: message is what a caller that dies prints after `orch: `."""

    def __init__(self, reason: str, details: Sequence[str] = ()) -> None:
        super().__init__(reason)
        self.reason = reason
        self.details = tuple(details)

    @property
    def message(self) -> str:
        """The full message: the reason, and any detail lines under it."""
        return refusal_text(self.reason, self.details)


@contextmanager
def archive_refusal_dies() -> Iterator[None]:
    """An ArchiveRefused raised inside the block dies through
    orch.common.die with its full message - the one way a caller that dies
    of a refused archive does so."""
    try:
        yield
    except ArchiveRefused as refused:
        die(refused.message)


def archive_root(checkout: BoundCheckout) -> str:
    """The checkout whose .orchestrator/archive/ receives the flow in the
    checkout of the handle <checkout> - the one computation of the rule. A
    side checkout's flow goes to the main checkout's archive; any other
    checkout, a ticket or hand-made worktree included, archives in place.
    Raises ArchiveRefused when the checkouts cannot be read, or <checkout>
    is a side checkout and the main checkout cannot be read - never
    archiving a side checkout's flow in place."""
    kind = checkout.kind()
    home = checkout.git.main_checkout() if kind == "side" else checkout.directory
    if kind is None or home is None:
        raise ArchiveRefused("could not read the checkouts - nothing was archived")
    return home


def archive_refuse_ticket_worktrees(git, root: str, directory: Optional[str] = None) -> None:
    """Raises ArchiveRefused while ticket worktrees are left under the
    checkout at <root>, the one place the archive's reason is given - or
    when the worktree list cannot be read, never reading that as none. The
    list is matched at <directory>, the directory a handle resolved for
    <root>, or <root> itself when None; the refusal names <root>."""
    worktrees = git.worktree_list()
    if worktrees is None:
        raise ArchiveRefused(CHECKOUTS_UNREADABLE)
    here = root if directory is None else directory
    left = ticket_worktrees_among([worktree.path for worktree in worktrees], here)
    if left:
        raise ArchiveRefused(*ticket_worktrees_refusal(
            left, root, "moving them would break git's record of them"))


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
    other than a taken name raises ArchiveRefused naming the directory
    tried; one making the parent names <base>."""
    unmade = "could not create the archive directory %s - nothing was archived"
    try:
        os.makedirs(os.path.dirname(base), exist_ok=True)
    except OSError:
        raise ArchiveRefused(unmade % base) from None
    dest, suffix = base, 1
    while True:
        try:
            os.mkdir(dest)
            return dest
        except FileExistsError:
            suffix += 1
            dest = "%s-%d" % (base, suffix)
        except OSError:
            raise ArchiveRefused(unmade % dest) from None


def archive_flow(git, root: str, here_root: str, clock: Callable[[], float] = time.time,
                 *, home: str, directory: Optional[str] = None) -> str:
    """Moves the flow in the checkout at <root> into a directory of its own
    under <home>'s .orchestrator/archive/, named <stamp>-<slug> for
    <clock>'s stamp and the flow's slug - or, when that name is already
    taken, <stamp>-<slug>-2, then -3 and so on (see _make_archive_dir) - and
    gives the directory made, relative to <here_root>, the checkout the
    command runs in, when inside it, else in full. The flow is read and
    moved at <directory>, the directory a handle resolved for <root>, or
    <root> itself when None; a refusal naming the checkout, or a flow file
    in it, names it under <root>.

    Every refusal raises ArchiveRefused, in this order: an unreadable
    worktree list, and ticket worktrees left under <root>
    (archive_refuse_ticket_worktrees); a failed listing of <root>'s
    .orchestrator/, naming it, before anything is made or moved - a missing
    one too, since every caller archives only a flow whose
    state.json it has seen; a failed archive-directory creation or move,
    naming the path. state.json moves last, so a move failing partway leaves
    the flow recognisable where it stands - the entries already moved stay in
    the new archive directory, the rest in place, the reason naming both -
    and a rerun archives what is left into a fresh directory. There is no
    rollback."""
    here = root if directory is None else directory
    orch = os.path.join(here, ORCH_DIR_NAME)
    state_file = flow_state_file(here)
    archive_refuse_ticket_worktrees(git, root, here)
    # A state.json that is not exactly one JSON object still archives - abort
    # is the remedy for it - under a slug standing in for the one it cannot
    # give.
    state = flow_state_get_many(state_file, ("slug",))
    slug = state["slug"] if state is not None else "unreadable"
    # The checkout's .orchestrator/ as the caller gave it, which the refusals
    # name; the reads and moves are at <orch>.
    named_orch = os.path.join(root, ORCH_DIR_NAME)
    try:
        names = sorted(name for name in os.listdir(orch) if not name.startswith("."))
    except OSError:
        raise ArchiveRefused("could not list %s - nothing was archived" % named_orch) from None
    dest = _make_archive_dir(
        os.path.join(home, ORCH_DIR_NAME, "archive", dir_stamp(clock) + "-" + slug))
    state_name = os.path.basename(state_file)
    entries = [
        name for name in names
        if name not in FLOW_LESS_ENTRIES and name != state_name
        and os.path.exists(os.path.join(orch, name))
    ]
    if os.path.exists(state_file):
        entries.append(state_name)
    for i, name in enumerate(entries):
        if not _move_into(os.path.join(orch, name), dest):
            named = [os.path.join(named_orch, entry) for entry in entries]
            raise ArchiveRefused("could not move %s into %s - moved there: %s; left in place: %s"
                                 % (named[i], dest, " ".join(named[:i]) or "nothing",
                                    " ".join(named[i:])))
    prefix = here_root + "/"
    return dest[len(prefix):] if dest.startswith(prefix) else dest


def run(argv: List[str], context: RunContext, clock: Callable[[], float] = time.time) -> int:
    """`orch.sh archive` in the run's context <context>, the archive
    directory stamped by <clock>. A refused archive dies with its full
    message."""
    checkout = BoundCheckout.of(context)
    require_state_exists(flow_state_file(checkout.directory), context.env)
    with archive_refusal_dies():
        _archive_checkout(checkout, clock)
    return 0


def _archive_checkout(checkout: BoundCheckout, clock: Callable[[], float]) -> None:
    """The noun's archive of the flow in the checkout of the handle
    <checkout>: in place, its directory printed, or - in a side checkout -
    through the side checkout's teardown."""
    root, directory, git = checkout.root, checkout.directory, checkout.git
    home = archive_root(checkout)
    # Only a side checkout archives anywhere but in place.
    if home == directory:
        stdout_write(archive_flow(git, root, directory, clock, home=home, directory=directory)
                     + "\n")
        return
    # Deferred: orch.side_checkout imports this module at its top for the
    # archive, so a top-level import here would be an import-time cycle.
    from orch.side_checkout import side_checkout_archive_and_remove
    # The directory the command runs in, read before the removal: the close
    # note's test of whether the session's working directory is gone.
    here = os.path.realpath(os.getcwd())
    # A refused removal is kept and warned of: the archive has still succeeded.
    side_checkout_archive_and_remove(BoundCheckout.at(git, home), root, here, "warn", root,
                                     clock)
