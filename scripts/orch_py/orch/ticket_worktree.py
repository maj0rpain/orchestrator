"""orch.sh's ticket-worktree noun (ADR-0067), `add`, `list` and `remove`, and
the ticket worktree concept the ticket noun's merge, close and reclaim reach:
a ticket number's check and its worktree's path, ticket_facts - the one read
of everything about a ticket, a TicketFacts record in place of bash's
associative array - and the requirements on it, the merged check of a ticket
branch, and ticket_worktree_teardown, the one site that tears a ticket
worktree down. orch.sh hands the noun to the package, and the bash
ticket-worktree module is gone: each helper keeps the name it had there, with
its messages and its order of steps. ticket_worktrees_under and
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

run(argv, root) takes the arguments after `ticket-worktree`, as orch.sh hands
them on, and returns the exit code; every error dies through orch.common.die. A
git command whose stderr bash let through hands it on here too, before the
`orch:` line, through orch.git's git_failed. add and remove, which read the
checkout at root, bind the git adapter there once, at their start, so they
read one checkout from one place whatever directory the process runs in;
list reads only git's clone-wide worktree list.
"""
from __future__ import annotations

import os
import sys
from typing import List, NamedTuple, Tuple

from orch.branch import branch_name_ticket
from orch.branch_record import branch_record, branch_record_set
from orch.checkout import (checkout_branch, current_branch_or_die, discard_work_in,
                           rebase_in_progress, ticket_worktrees_dir, ticket_worktrees_under,
                           worktree_list_or_die)
from orch.common import (die, exclude_orch_dirs, lines_print, plain_positive_number,
                         require_clean_tree, stdout_write, warn)
from orch.git import Git, git_failed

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


def ticket_facts(git, root: str, n: str) -> TicketFacts:
    """Reads everything about ticket <n> (already validated) under the
    checkout at <root>, through the git adapter <git>, and writes nothing.
    Reads git's record of the checkouts on every call and dies, exit 1, only
    when it cannot be read, never reading that as none."""
    path = ticket_worktree_path(root, n)
    worktrees = worktree_list_or_die(git)
    entry = next((worktree for worktree in worktrees if worktree.path == path), None)
    state, wt_branch = NONE, ""
    if git.at(path).toplevel() == path:
        state = WORKTREE
        wt_branch = (entry.branch or "") if entry is not None else ""
    elif entry is not None:
        state = OCCUPIED if os.path.lexists(path) else GONE
    parent = checkout_branch(git, root) or ""
    own_branch = branch_name_ticket(parent, n) if parent else ""
    own_exists = bool(own_branch) and git.branch_exists(own_branch)
    return TicketFacts(n, root, path, state, wt_branch, parent, own_branch, own_exists)


def ticket_facts_require_worktree(facts: TicketFacts, *states: str) -> None:
    """Dies, "no ticket worktree for ticket <n> at <path>", unless the
    worktree state in <facts> is one of the <states> its caller accepts."""
    if facts.worktree not in states:
        die("no ticket worktree for ticket %s at %s" % (facts.n, facts.path))


def ticket_facts_require_wt_branch(facts: TicketFacts) -> None:
    """Dies unless the ticket worktree in <facts> is on a branch."""
    if not facts.wt_branch:
        die("ticket worktree %s is not on a branch (detached HEAD)" % facts.path)


def ticket_facts_require_parent(git, facts: TicketFacts) -> None:
    """Dies unless the checkout at <root> - the root in <facts> - is on a
    branch, through current_branch_or_die so that message keeps its one
    home."""
    if not facts.parent:
        current_branch_or_die(git, path=facts.root)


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


def add(args: List[str], git, root: str) -> None:
    """Forks <parent>--t<n> from the tip of <parent>, the branch checked out
    at <root> - named in full, so a tag of its name is never taken for it -
    records the forked-from branch on it, checks it out at
    .orchestrator/worktrees/t<n> under <root> and prints the path. The
    exclude entry is written before the branch exists; anything failing
    after that takes the worktree and the branch back out before dying. Every
    read and command but the exclude write runs through the adapter bound at
    <root>."""
    if len(args) != 1:
        die("usage: orch.sh ticket-worktree add <n>")
    n = ticket_worktree_number(args[0])
    checkout = git.at(root)
    facts = ticket_facts(checkout, root, n)
    ticket_facts_require_parent(checkout, facts)
    path, own_branch = facts.path, facts.own_branch
    if os.path.exists(path):
        die("ticket worktree %s already exists" % path)
    if facts.own_exists:
        die("branch %s already exists" % own_branch)
    # The exclude writer opens the common directory git names from the
    # process's directory, and git names it relative to the adapter's: only
    # the unbound adapter's answer opens there (#5655).
    exclude_orch_dirs(git)
    if git_failed(checkout.branch_create(own_branch, "refs/heads/" + facts.parent)):
        die("could not create branch %s" % own_branch)
    if git_failed(checkout.worktree_add(path, own_branch)) \
            or git_failed(branch_record_set(checkout, own_branch, ticket_parent=facts.parent)):
        # A freshly added worktree holds nothing of anyone's, so no force is
        # needed to take it back out; -D deletes the branch's config section
        # too. Both run silenced, as bash's 2>/dev/null.
        if os.path.exists(path):
            checkout.worktree_remove(path)
        checkout.branch_delete(own_branch)
        die("could not add ticket worktree %s - removed branch %s again" % (path, own_branch))
    stdout_write(path + "\n")


# The results ticket_worktree_teardown returns, one per removal step; each is
# outside 0, 1, 2 and 3, which commands give their own meanings.
TICKET_TEARDOWN_WORKTREE_FAILED = 10
TICKET_TEARDOWN_BRANCH_FAILED = 11


def ticket_worktree_teardown(git, facts: TicketFacts, unmerged: bool = False,
                             discard: bool = False) -> int:
    """The one site that tears a ticket worktree down, from the <facts> its
    caller read with ticket_facts; it reads none itself. The branch it
    deletes is always the ticket's own, never one the worktree merely has
    checked out (that one is left in place). <discard> first discards the
    work in the worktree under the label "ticket #<n>". <unmerged> aborts a
    rebase in progress there and skips the merged check of the ticket
    branch, which otherwise runs before anything is removed. A dirty
    worktree is refused and nothing is ever forced; the worktree is then
    removed and the ticket branch deleted with -D (the merged check, when it
    applies, already proved it merged into its forked-from branch, where -d
    would judge it against this checkout's HEAD). A refusal before anything
    is removed dies. A failed removal step prints its message and returns its
    own result, TICKET_TEARDOWN_WORKTREE_FAILED or
    TICKET_TEARDOWN_BRANCH_FAILED, leaving what already happened in place;
    0 when both steps are done."""
    ticket_facts_require_parent(git, facts)
    path = facts.path
    # Only a worktree at the path itself: a leftover t<n> directory's
    # enclosing checkout is not ours to discard, abort or remove.
    if facts.worktree == OCCUPIED:
        die("ticket worktree path %s holds something that is not a worktree, though git's"
            " record names it - delete it and run the command again" % path)
    # A record with its directory gone has nothing to discard, abort or check.
    if facts.worktree == WORKTREE:
        if discard:
            discard_work_in(git, path, "ticket #" + facts.n)
        if unmerged and rebase_in_progress(git, path) \
                and git_failed(git.at(path).rebase_abort()):
            die("could not abort the rebase in progress in ticket worktree %s" % path)
        require_clean_tree(git, path, "ticket worktree %s is dirty - commit or discard its"
                                      " changes first; it is never removed with force" % path)
    elif facts.worktree == NONE and not facts.own_exists:
        die("no ticket worktree or branch for ticket %s at %s" % (facts.n, path))
    if not unmerged:
        ticket_branch_merged_or_die(git, facts.own_branch, "discard it")
    if facts.worktree != NONE and git_failed(git.at(facts.root).worktree_remove(path)):
        warn("could not remove ticket worktree %s" % path)
        return TICKET_TEARDOWN_WORKTREE_FAILED
    if facts.own_exists and git_failed(git.branch_delete(facts.own_branch)):
        warn("could not delete branch %s" % facts.own_branch)
        return TICKET_TEARDOWN_BRANCH_FAILED
    return 0


def _listing(git, root: str) -> None:
    """Prints <n> <path> for every ticket worktree under the checkout at
    <root>, and nothing else."""
    lines_print(["%s %s" % pair for pair in ticket_worktrees_under(git, root)])


def list_(args: List[str], git, root: str) -> None:
    """Prints <n> <path> for every ticket worktree under this checkout's
    .orchestrator/worktrees/, and nothing else: another checkout's ticket
    worktrees are that checkout's business."""
    if args:
        die("usage: orch.sh ticket-worktree list")
    _listing(git, root)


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


def remove(args: List[str], git, root: str) -> None:
    """Removes ticket <n>'s worktree and deletes its branch, never with
    force: argument parsing over ticket_worktree_teardown, dying when there
    is no worktree and exiting 1 when either removal step fails. Every read
    and command runs through the adapter bound at <root>."""
    n, unmerged = ticket_unmerged_args(args, REMOVE_USAGE)
    git = git.at(root)
    # Only that a worktree or git's record of one exists is required here:
    # its branch cannot be read, while a rebase leaves HEAD detached, until
    # the teardown has aborted the rebase. A record with something else at
    # its path is the teardown's refusal to make.
    n = ticket_worktree_number(n)
    facts = ticket_facts(git, root, n)
    ticket_facts_require_worktree(facts, WORKTREE, GONE, OCCUPIED)
    if ticket_worktree_teardown(git, facts, unmerged=unmerged) != 0:
        sys.exit(1)


VERBS = {"add": add, "list": list_, "remove": remove}
# Every op of the ticket-worktree noun, as its unknown-op refusal names them.
OPS = "add|list|remove"


def run(argv: List[str], root: str, git=None) -> int:
    """`orch.sh ticket-worktree <op> ...` in the checkout root <root>
    cli.main resolved: the real git adapter unless a test hands in
    another."""
    git = Git() if git is None else git
    op = argv[0] if argv else ""
    verb = VERBS.get(op)
    if verb is None:
        die("unknown ticket-worktree op: %s (want %s)" % (op or "<none>", OPS))
    verb(argv[1:], git, root)
    return 0
