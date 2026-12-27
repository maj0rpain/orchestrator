"""orch.sh's ticket-worktree noun (ADR-0067), `add`, `list` and `remove`, and
the ticket worktree concept the ticket noun's merge, close and reclaim reach:
a ticket number's check and its worktree's path, the ticket branches of a
branch (ticket_branches_of), which reclaim gathers, ticket_facts - the one read
of everything about a ticket, a TicketFacts record in place of bash's
associative array - and the requirements on it, the merged check of a ticket
branch, where a ticket's saved report lives and its removal, which the ticket
noun's report, reset, retire and reclaim reach, and
ticket_worktree_teardown, the one site that tears a ticket worktree down.
orch.sh hands the noun to the package, and the bash
ticket-worktree module is gone: each helper keeps the name it had there, with
its messages and its order of steps, but for its departures from bash, among
them how the teardown's clean-tree check reads the working tree and words a
failed `git status`, which BoundCheckout.tree_status's docstring
(orch/checkout.py) states, and how a failed add tells a rollback git refused,
which _rollback_outcome's states. ticket_worktrees_under and
refuse_ticket_worktrees are orch.checkout's, their bash copies gone with the
bash side-checkout noun. Doctor's leftover-ticket-worktree check (orch/doctor.py)
picks from its kept worktree list through orch.checkout's
ticket_worktrees_among, the helper ticket_worktrees_under also calls.

A ticket worktree is a ticket's own worktree on its own ticket branch, so the
ticket subagents of one breakdown can build at once without sharing a
working tree (ADR-0036). Each lives at .orchestrator/worktrees/t<n> under the
current checkout's top level - inside the session's project directory, so an
implementer's edits draw no permission prompt - kept out of git status by
the clone's exclude file. Its ticket branch, <parent>--t<n>, forked from
the tip of <parent>, the branch checked out in that checkout, records
the branch it was forked from under
branch.<ticket branch>.orchestrator-ticket-parent.

run(argv, context) takes the arguments after `ticket-worktree`, as orch.sh
hands them on, and the run's context, and returns the exit code; every error
dies through orch.common.die. A git command whose stderr bash let through
hands it on here too, before the `orch:` line, through orch.git's git_failed.
"""
from __future__ import annotations

import os
import sys
from typing import List, NamedTuple, Optional, Tuple

from orch.branch import branch_name_ticket
from orch.branch_record import branch_record, branch_record_set
from orch.checkout import (BoundCheckout, ticket_worktrees_dir, ticket_worktrees_under,
                           worktree_list_or_die)
from orch.common import (ORCH_DIR_NAME, die, lines_print, plain_positive_number, rm_f_or_die,
                         stdout_write, warn)
from orch.git import GitFailure, Worktree, git_failed, git_reason
from orch.git_helpers import exclude_orch_dirs

TYPE_CHECKING = False
if TYPE_CHECKING:
    from orch.cli import RunContext

# The worktree states ticket_facts reads, one word each: a worktree sits at
# the path; git's record names the path and nothing is there; git's record
# names it and something that is not a worktree is there; no record (a
# leftover directory with no record behind it included).
WORKTREE, GONE, OCCUPIED, NONE = "worktree", "gone", "occupied", "none"


class TicketFacts(NamedTuple):
    """Everything about one ticket, read once by ticket_facts:
      n           the ticket number, so a helper handed only the facts can
                  name it
      root        the checkout the facts were read under, where its
                  ticket worktree is removed
      path        where its ticket worktree lives
      worktree    the worktree state: WORKTREE, GONE, OCCUPIED or NONE
      wt_branch   the branch checked out in the ticket worktree; "" during
                  a rebase and in every state but WORKTREE
      parent      the branch checked out at root; "" on a detached HEAD
      own_branch  the ticket's own branch <parent>--t<n>; "" when parent is
                  ""
      own_exists  whether own_branch exists"""

    n: str
    root: str
    path: str
    worktree: str
    wt_branch: str
    parent: str
    own_branch: str
    own_exists: bool


def ticket_worktree_number(text: str) -> str:
    """The ticket number <text> names, or dies: digits only, not zero, no
    leading zero."""
    if not plain_positive_number(text):
        die("not a ticket number: %s (want a positive integer)" % (text or "<none>"))
    return text


def ticket_worktree_path(checkout: str, n: str) -> str:
    """The path of ticket #<n>'s worktree under <checkout>: t<n> directly in
    its ticket_worktrees_dir."""
    return os.path.join(ticket_worktrees_dir(checkout), "t%s" % n)


def ticket_reports_dir(root: str) -> str:
    """The directory the driver's saved ticket reports live in, under the
    checkout at <root>: .orchestrator/reports, one <n>.md each."""
    return "%s/%s/reports" % (root, ORCH_DIR_NAME)


def ticket_report_path(root: str, n: str) -> str:
    """Where ticket <n>'s saved report lives, under the checkout at <root>,
    in ticket_reports_dir."""
    return "%s/%s.md" % (ticket_reports_dir(root), n)


def ticket_report_remove(root: str, n: str) -> None:
    """Ticket <n>'s saved report, under the checkout at <root>, dropped if it
    has one."""
    rm_f_or_die(ticket_report_path(root, n), "could not remove ticket #%s's saved report" % n)


def ticket_branches_of(git, parent: str) -> List[str]:
    """The ticket number of every ticket branch of <parent>: each local
    branch named <parent>--t<n>, <n> as ticket_worktree_number takes one,
    whether or not it records a ticket parent, since a killed add leaves the
    branch before that record is written. Dies when the local branches
    cannot be read, never reading that as none."""
    branches = git.local_branches()
    if branches is None:
        die("could not read the local branches - git for-each-ref failed")
    prefix = branch_name_ticket(parent, "")
    suffixes = [name[len(prefix):] for name in branches if name.startswith(prefix)]
    return [suffix for suffix in suffixes if plain_positive_number(suffix)]


def ticket_facts(checkout: BoundCheckout, n: str, worktrees: Optional[List[Worktree]] = None,
                 branch: Optional[str] = None) -> TicketFacts:
    """Reads everything about ticket <n> (already validated) under the
    checkout <checkout>, and writes nothing. <worktrees>, git's record of the
    checkouts, and <branch>, the branch checked out in <checkout>, come from
    a caller that has already read them; each left out is read here. Dies,
    exit 1, only when that record cannot be read, never reading that as
    none."""
    git = checkout.git
    path = ticket_worktree_path(checkout.directory, n)
    if worktrees is None:
        worktrees = worktree_list_or_die(git)
    entry = next((worktree for worktree in worktrees if worktree.path == path), None)
    state, wt_branch = NONE, ""
    if git.at(path).toplevel() == path:
        state = WORKTREE
        wt_branch = (entry.branch or "") if entry is not None else ""
    elif entry is not None:
        state = OCCUPIED if os.path.lexists(path) else GONE
    if branch is None:
        branch = checkout.branch()
    parent = branch or ""
    own_branch = branch_name_ticket(parent, n) if parent else ""
    own_exists = bool(own_branch) and git.branch_exists(own_branch)
    return TicketFacts(n, checkout.root, path, state, wt_branch, parent, own_branch, own_exists)


def ticket_facts_require_worktree(facts: TicketFacts, *states: str) -> None:
    """Dies, "no ticket worktree for ticket <n> at <path>", unless the
    worktree state in <facts> is one of the <states> its caller accepts."""
    if facts.worktree not in states:
        die("no ticket worktree for ticket %s at %s" % (facts.n, facts.path))


def ticket_facts_require_wt_branch(facts: TicketFacts) -> None:
    """Dies unless the ticket worktree in <facts> is on a branch."""
    if not facts.wt_branch:
        die("ticket worktree %s is not on a branch (detached HEAD)" % facts.path)


def ticket_facts_require_parent(checkout: BoundCheckout, facts: TicketFacts) -> None:
    """Dies unless the checkout <checkout>, the one <facts> were read under,
    is on a branch, through its detached-HEAD refusal (branch_or_die) so
    that message keeps its one home."""
    if not facts.parent:
        checkout.branch_or_die()


def ticket_branch_merged(git, branch: str) -> bool:
    """Whether ticket branch <branch> records a forked-from branch and is
    merged into it, as _merged_into answers."""
    parent = branch_record(git, branch).ticket_parent
    return parent is not None and _merged_into(git, branch, parent)


def _merged_into(git, branch: str, parent: str) -> bool:
    """Whether <branch> is an ancestor of <parent>, both named in full, so a
    tag of either name is never taken for the branch (#2337) - the one
    merged check."""
    return git.is_ancestor("refs/heads/" + branch, "refs/heads/" + parent)


def ticket_branch_merged_or_die(git, branch: str, what: str) -> None:
    """Dies unless ticket_branch_merged holds, shared by ticket-worktree
    remove and ticket close, reading <branch>'s record once. Each refusal
    ends "pass --unmerged to <what>", <what> naming the command's act."""
    parent = branch_record(git, branch).ticket_parent
    if parent is None:
        die("branch %s records no forked-from branch - pass --unmerged to %s" % (branch, what))
    if not _merged_into(git, branch, parent):
        die("branch %s is not merged into %s - merge it first, or pass --unmerged to %s"
            % (branch, parent, what))


def _rollback_outcome(path: str, branch: str, not_removed: Optional[GitFailure],
                      not_deleted: Optional[GitFailure]) -> str:
    """How a failed add's message goes on after naming the worktree's <path>:
    what the rollback left, from git's refusal to remove the worktree there,
    <not_removed>, and its refusal to delete ticket branch <branch>,
    <not_deleted>, each None when git did not refuse. Where git refused both,
    only the removal's reason is given: the branch is taken as kept because
    the worktree still holds it. The forced removal is named for the human
    reading the stop, never run here.

    A departure from bash: a refusal is told, with git's reason, what is
    still there and what clears it, where bash ignored it and said the branch
    was removed."""
    if not_removed is not None and not_deleted is not None:
        return (", and git would not take it back out: %s - the worktree is still at %s, and"
                " branch %s is still there: run git worktree remove --force --force %s, then"
                " git branch -D %s, then add it again"
                % (git_reason(not_removed.stderr), path, branch, path, branch))
    if not_removed is not None:
        return (", and git would not take it back out: %s - the directory is still at %s, and"
                " branch %s was removed: delete the directory, run git worktree prune, then add"
                " it again" % (git_reason(not_removed.stderr), path, branch))
    if not_deleted is not None:
        return (", and git would not delete branch %s: %s - the branch is still there: run git"
                " worktree prune, then git branch -D %s, then add it again"
                % (branch, git_reason(not_deleted.stderr), branch))
    return " - removed branch %s again" % branch


def add(args: List[str], checkout: BoundCheckout) -> None:
    """Forks <parent>--t<n> from the tip of <parent>, the branch checked out
    in <checkout> - named in full, so a tag of its name is never taken for
    it - records the forked-from branch on it, checks it out at
    .orchestrator/worktrees/t<n> under <checkout>'s directory and prints the
    path. The exclude entry is written before the branch exists; anything
    failing after the branch is made takes the worktree and the branch back
    out, never with force, before dying, and where git refuses part of that
    the message says what is still there (_rollback_outcome). A run killed
    after the branch is made leaves it, and `ticket reclaim` discards it."""
    if len(args) != 1:
        die("usage: orch.sh ticket-worktree add <n>")
    n = ticket_worktree_number(args[0])
    git = checkout.git
    facts = ticket_facts(checkout, n)
    ticket_facts_require_parent(checkout, facts)
    path, own_branch = facts.path, facts.own_branch
    if os.path.exists(path):
        die("ticket worktree %s already exists" % path)
    if facts.own_exists:
        die("branch %s already exists" % own_branch)
    exclude_orch_dirs(git)
    if git_failed(git.branch_create(own_branch, "refs/heads/" + facts.parent)):
        die("could not create branch %s" % own_branch)
    if git_failed(git.worktree_add(path, own_branch)) \
            or git_failed(branch_record_set(git, own_branch, ticket_parent=facts.parent)):
        # Never with force, as for every ticket worktree (ADR-0036), so git can
        # refuse the removal, as over a file a post-checkout hook left there.
        # -D deletes the branch's config section too, and is tried after a
        # refused removal as well, since git can drop its record of a worktree
        # whose directory it fails to delete. What git answers to both is kept
        # for the message.
        not_removed = git.worktree_remove(path) if os.path.exists(path) else None
        not_deleted = git.branch_delete(own_branch)
        die("could not add ticket worktree %s%s"
            % (path, _rollback_outcome(path, own_branch, not_removed, not_deleted)))
    stdout_write(path + "\n")


# The results ticket_worktree_teardown returns, one per removal step; each is
# outside 0, 1, 2 and 3, which commands give their own meanings.
TICKET_TEARDOWN_WORKTREE_FAILED = 10
TICKET_TEARDOWN_BRANCH_FAILED = 11


def ticket_worktree_teardown(checkout: BoundCheckout, facts: TicketFacts,
                             unmerged: bool = False, discard: bool = False,
                             drop_report: bool = False) -> int:
    """The one site that tears a ticket worktree down, from the <facts> its
    caller read with ticket_facts under the checkout <checkout>; it reads
    none itself. The branch it
    deletes is always the ticket's own, never one the worktree merely has
    checked out (that one is left in place). <discard> first discards the
    work in the worktree under the label "ticket #<n>". <unmerged> aborts an
    am in progress there, then a rebase in progress, and skips the merged
    check of the ticket branch, which otherwise runs before anything is
    removed. The am's abort runs alone, so uncommitted edits git refuses it
    over are kept and the teardown dies. A dirty worktree is refused and
    nothing is ever forced. <drop_report> then drops the ticket's saved
    report when its ticket branch exists and is not merged, dying with the
    worktree and branch in place when it cannot; a merged ticket's report,
    the record that it landed, is kept. The worktree is then removed and the
    ticket branch deleted with -D (the merged check, when it applies, already
    proved it merged into its forked-from branch, where -d would judge it
    against this checkout's HEAD). A refusal before anything is removed dies.
    A failed removal step prints its message and returns its own result,
    TICKET_TEARDOWN_WORKTREE_FAILED or TICKET_TEARDOWN_BRANCH_FAILED, leaving
    what already happened in place; 0 when both steps are done."""
    ticket_facts_require_parent(checkout, facts)
    git, path = checkout.git, facts.path
    # Only a worktree at the path itself: a leftover t<n> directory's
    # enclosing checkout is not ours to discard, abort or remove.
    if facts.worktree == OCCUPIED:
        die("ticket worktree path %s holds something that is not a worktree, though git's"
            " record names it - delete it and run the command again" % path)
    # A record with its directory gone has nothing to discard, abort or check.
    if facts.worktree == WORKTREE:
        worktree = BoundCheckout.at(git, path)
        if discard:
            worktree.discard("ticket #" + facts.n)
        if unmerged and worktree.am_in_progress() and git_failed(worktree.git.am_abort()):
            die("could not abort the git am in progress in ticket worktree %s" % path)
        if unmerged and worktree.rebasing() and git_failed(worktree.git.rebase_abort()):
            die("could not abort the rebase in progress in ticket worktree %s" % path)
        worktree.require_clean("ticket worktree %s is dirty - commit or discard its changes"
                               " first; it is never removed with force" % path)
    elif facts.worktree == NONE and not facts.own_exists:
        die("no ticket worktree or branch for ticket %s at %s" % (facts.n, path))
    if not unmerged:
        ticket_branch_merged_or_die(git, facts.own_branch, "discard it")
    # The report goes first: one outliving its unmerged branch would read as
    # landed to `ticket reclaim`.
    if drop_report and facts.own_exists and not ticket_branch_merged(git, facts.own_branch):
        ticket_report_remove(checkout.directory, facts.n)
    if facts.worktree != NONE and git_failed(git.worktree_remove(path)):
        warn("could not remove ticket worktree %s" % path)
        return TICKET_TEARDOWN_WORKTREE_FAILED
    if facts.own_exists and git_failed(git.branch_delete(facts.own_branch)):
        warn("could not delete branch %s" % facts.own_branch)
        return TICKET_TEARDOWN_BRANCH_FAILED
    return 0


def list_(args: List[str], checkout: BoundCheckout) -> None:
    """Prints <n> <path> for every ticket worktree under <checkout>'s
    .orchestrator/worktrees/, and nothing else: another checkout's ticket
    worktrees are that checkout's business."""
    if args:
        die("usage: orch.sh ticket-worktree list")
    worktrees = ticket_worktrees_under(checkout.git, checkout.directory)
    lines_print(["%s %s" % pair for pair in worktrees])


def ticket_unmerged_args(args: List[str], usage: str) -> Tuple[str, bool]:
    """`<n> [--unmerged]`'s ticket number and whether --unmerged was given,
    the flag anywhere among them: dies with <usage> on a second number or any
    other flag. <n> is "" when none was given; the caller decides what that
    means."""
    n, unmerged = "", False
    for arg in args:
        if arg == "--unmerged":
            unmerged = True
        elif arg.startswith("-"):
            die("unknown flag: %s (%s)" % (arg, usage))
        elif n:
            die(usage)
        else:
            n = arg
    return n, unmerged


REMOVE_USAGE = "usage: orch.sh ticket-worktree remove <n> [--unmerged]"


def remove(args: List[str], checkout: BoundCheckout) -> None:
    """Removes ticket <n>'s worktree under <checkout> and deletes its
    branch, never with force, --unmerged dropping an unmerged ticket's saved
    report first: argument parsing over ticket_worktree_teardown, dying when
    there is no worktree and exiting 1 when either removal step fails."""
    n, unmerged = ticket_unmerged_args(args, REMOVE_USAGE)
    # Only that a worktree or git's record of one exists is required here:
    # its branch cannot be read, while a rebase leaves HEAD detached, until
    # the teardown has aborted the rebase. A record with something else at
    # its path is the teardown's refusal to make.
    n = ticket_worktree_number(n)
    facts = ticket_facts(checkout, n)
    ticket_facts_require_worktree(facts, WORKTREE, GONE, OCCUPIED)
    status = ticket_worktree_teardown(checkout, facts, unmerged=unmerged, drop_report=unmerged)
    if status != 0:
        sys.exit(1)


VERBS = {"add": add, "list": list_, "remove": remove}
# Every op of the ticket-worktree noun, as its unknown-op refusal names them.
OPS = "add|list|remove"


def run(argv: List[str], context: RunContext) -> int:
    """`orch.sh ticket-worktree <op> ...` in the run's context <context>."""
    op = argv[0] if argv else ""
    verb = VERBS.get(op)
    if verb is None:
        die("unknown ticket-worktree op: %s (want %s)" % (op or "<none>", OPS))
    verb(argv[1:], BoundCheckout.of(context))
    return 0
