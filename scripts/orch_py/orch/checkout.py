"""The checkout concept's module: the main checkout, the current branch and
a checkout's branch, the branch a rebase in progress is rebasing, the
checkout a branch is checked out in, whether a path is a ticket worktree's
and which of a list of paths are, the checkout scan (of a worktree list it
reads or of one already read, each side checkout's marker issue with it),
one checkout's kind, the side-checkout marker-content rule, what a checkout
the scan found holds (read from its Checkout, never through the git adapter),
whether a merge or a rebase is in progress, the ticket-worktree refusal, the
busy-checkout refusal, and the discard rule's pieces (ADR-0054): the
flow-branch proof, the work to discard, the discard sequence in a checkout
and the flow-branch discard. All of it is
this module's alone, the bash copies gone with the bash side-checkout,
ticket and branch nouns (ADR-0067), but for the main checkout's read itself,
which the git adapter keeps (orch.git's main_checkout), the gh adapter's
GitHub limit record reading it too.
"""
from __future__ import annotations

import os
from collections import namedtuple

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import List, Mapping, Optional, Tuple

from orch.common import (ORCH_DIR_NAME, canonical_number, die, list_join, plain_number,
                         plain_positive_number, read_raw, read_text, refusal_text)
from orch.flow_state import flow_state_file, flow_state_get_many
from orch.git import Worktree, git_failed


Checkout = namedtuple("Checkout", ("kind", "flow", "branch", "path", "issue"),
                      defaults=(None,))
Checkout.__doc__ = (
    """One checkout the scan found: its kind (main, ticket, side or
    hand-made), whether it holds a flow, git's own record of its branch
    (None on a detached HEAD), its path, and for a side checkout the issue
    its ownership marker records, as side_checkout_marker_issue_in reads
    it - None for any other kind, and by default."""
)


# The failed checkout read's message - the one place it is spelled.
CHECKOUTS_UNREADABLE = "could not read the checkouts - git worktree list failed"


def checkouts_unreadable() -> None:
    """Dies naming the failed checkout read."""
    die(CHECKOUTS_UNREADABLE)


def main_checkout_or_die(git) -> str:
    """The main checkout's root, through the git adapter <git>; dies when the
    checkouts cannot be read."""
    main = git.main_checkout()
    if main is None:
        checkouts_unreadable()
    return main


def worktree_list_or_die(git) -> List[Worktree]:
    """The git adapter <git>'s worktree list; dies when the checkouts cannot
    be read, never reading that as none."""
    worktrees = git.worktree_list()
    if worktrees is None:
        checkouts_unreadable()
    return worktrees


def current_branch_or_die(git, code: int = 1, suffix: str = "", *,
                          path: str = "") -> str:
    """The branch checked out in the checkout at <path> (where the git
    adapter <git> runs when empty), read through checkout_branch; dies on a
    detached HEAD, exit <code> - 2 for a verb that reserves exit 1 for a
    "no" - saying "not on a branch (detached HEAD)" and <suffix>."""
    branch = checkout_branch(git, path)
    if branch is None:
        die("not on a branch (detached HEAD)" + suffix, code)
    return branch


def checkout_branch(git, path: str = "") -> Optional[str]:
    """The branch checked out in the checkout at <path> (where the git
    adapter <git> runs when empty, as at("") binds nothing), read in full and
    its refs/heads/ taken off, never through --short; None on a detached
    HEAD."""
    return git.at(path).current_branch()


def checkout_branch_or_rebasing(git, path: str) -> Optional[str]:
    """checkout_branch of the checkout at <path>, but a rebase in progress -
    which detaches HEAD - yields the branch it is rebasing, read from git's
    own rebase-merge or rebase-apply head-name record. None on a detached
    HEAD with no rebase in progress."""
    branch = checkout_branch(git, path)
    if branch is not None:
        return branch
    gitdir = checkout_gitdir_into(git, path)
    if gitdir is None:
        return None
    for record in ("rebase-merge", "rebase-apply"):
        ref = read_raw(os.path.join(gitdir, record, "head-name"))
        ref = "" if ref is None else ref.rstrip("\n")
        if ref.startswith("refs/heads/") and len(ref) > len("refs/heads/"):
            return ref[len("refs/heads/"):]
    return None


def branch_checkout(git, branch: str) -> Optional[str]:
    """The checkout that has <branch> checked out: the first the worktree list names on it, a worktree whose directory is
    gone included - or None. Dies when the checkouts cannot be read."""
    worktrees = worktree_list_or_die(git)
    return next((worktree.path for worktree in worktrees if worktree.branch == branch), None)


def ticket_worktrees_dir(checkout: str) -> str:
    """The directory holding <checkout>'s ticket worktrees, each t<n>
    directly in it - the one place that directory is spelled, which
    orch.ticket_worktree's ticket_worktree_path builds on."""
    return os.path.join(checkout, ORCH_DIR_NAME, "worktrees")


def ticket_path(path: str, checkout: str) -> bool:
    """Whether <path> is a ticket worktree's path: t<n>, n a positive integer
    with no leading zero, directly in <checkout>'s ticket_worktrees_dir."""
    parent, name = os.path.split(path)
    return (name.startswith("t") and plain_positive_number(name[1:])
            and parent == ticket_worktrees_dir(checkout))


def checkouts(git) -> Optional[List[Checkout]]:
    """The one walk over the clone's checkouts, through the git adapter
    <git>'s worktree list, the main checkout first, as bash checkouts was:
    checkouts_listed of that list. None when the list fails."""
    return checkouts_listed(git, git.worktree_list())


def checkouts_listed(git, worktrees: Optional[List[Worktree]]) -> Optional[List[Checkout]]:
    """The checkout scan of <worktrees> through <git>, as checkouts_of
    answers it; None where the worktree list failed (None)."""
    if worktrees is None:
        return None
    return checkouts_of(git, worktrees)


def checkouts_of(git, worktrees: List[Worktree]) -> List[Checkout]:
    """The checkouts of <worktrees>, a worktree list already read, in its
    order, each classified once. Each is
    main for the first entry; ticket when its path is a ticket path under any
    listed checkout (whether or not it carries a side marker); side when it
    carries the side-checkout ownership marker; hand-made for anything else,
    a worktree whose directory is gone included. A side checkout's marker
    issue is read from the marker its classification found, so each
    checkout's git pointer is read once. Only a git pointer that cannot be
    read asks the git adapter <git>."""
    paths = [worktree.path for worktree in worktrees]
    scan = []
    for i, worktree in enumerate(worktrees):
        kind, marker = checkout_classify_marked(git, i, paths)
        scan.append(Checkout(kind, checkout_has_flow(worktree.path), worktree.branch,
                             worktree.path, side_checkout_marker_issue_in(marker)))
    return scan


# The ownership marker's file name, in the worktree's own git folder. It
# (re-exported by orch.side_checkout) and the marker-content rule
# (side_checkout_marker_issue_in) are kept here so the checkout scan
# (checkouts_of, through checkout_classify_marked) does not import
# orch.side_checkout.
SIDE_CHECKOUT_MARKER = "orchestrator-side-checkout"


def side_checkout_marked(gitdir: str) -> bool:
    """Whether the git folder <gitdir> holds the ownership marker - the one
    place the marker's presence is tested."""
    return os.path.isfile(os.path.join(gitdir, SIDE_CHECKOUT_MARKER))


def side_checkout_marker(git, path: str) -> Optional[str]:
    """The ownership marker's path for the worktree at <path>; None when it
    carries none. The git folder comes from the worktree's own git pointer
    (checkout_gitdir_into), so a worktree costs no git process; only a
    pointer that cannot be read that way asks git, through the adapter
    <git>."""
    gitdir = checkout_gitdir_into(git, path)
    if gitdir is None or not side_checkout_marked(gitdir):
        return None
    return os.path.join(gitdir, SIDE_CHECKOUT_MARKER)


def side_checkout_marker_issue_in(marker: Optional[str]) -> Optional[str]:
    """The issue the ownership marker at <marker> records, in canonical
    form, so a marker an older version wrote zero-padded still names the
    issue GitHub numbers; None when <marker> is None or cannot be read, or
    its content - the whole file, trailing newlines dropped, judged as one
    value - is no plain issue number (a marker of more than one line or
    holding a NUL byte included). The one place the marker-content rule is
    spelled."""
    value = None if marker is None else read_text(marker)
    if value is None or not plain_number(value):
        return None
    return canonical_number(value)


def checkout_classify_marked(git, index: int, paths: List[str]) -> Tuple[str, Optional[str]]:
    """The kind of entry <index> of <paths> - main, ticket, side or
    hand-made, checked in that order, as bash checkout_classify was - and,
    for a side checkout, its ownership marker's path (None for any other
    kind): the one place the kind rule is spelled, the marker found as the
    rule tests it."""
    path = paths[index]
    if index == 0:
        return "main", None
    if any(ticket_path(path, root) for root in paths):
        return "ticket", None
    marker = side_checkout_marker(git, path)
    if marker is not None:
        return "side", marker
    return "hand-made", None


def checkout_classify(git, index: int, paths: List[str]) -> str:
    """The kind checkout_classify_marked gives entry <index> of <paths>."""
    return checkout_classify_marked(git, index, paths)[0]


def checkout_kind(git, path: str) -> Optional[str]:
    """The kind checkout_classify gives (main, ticket, side or hand-made)
    the checkout holding <path>, a folder inside a checkout included, as
    bash checkout_kind was, classifying only the matching entry. None when <path> is
    in no checkout, the list fails, or no entry matches."""
    top = git.at(path).toplevel()
    worktrees = git.worktree_list() if top is not None else None
    if worktrees is None:
        return None
    paths = [worktree.path for worktree in worktrees]
    if top not in paths:
        return None
    return checkout_classify(git, paths.index(top), paths)


def checkouts_or_die(git) -> List[Checkout]:
    """What checkouts gives, or dies naming the failed checkout read."""
    scan = checkouts(git)
    if scan is None:
        checkouts_unreadable()
    return scan


def checkout_has_flow(path: str) -> bool:
    """Whether the checkout at <path> holds a flow."""
    return os.path.isfile(flow_state_file(path))


def checkout_holding(checkout: Checkout) -> str:
    """What <checkout>, one the checkout scan found, holds: its flow (flow
    <slug> <phase> #<issue>, (no issue) for none recorded, or flow
    (state.json cannot be read)), read from its path, else the branch the
    scan read for it (branch <name>), else (no branch). Runs no git
    process."""
    state_file = flow_state_file(checkout.path)
    if os.path.isfile(state_file):
        state = flow_state_get_many(state_file, ("issue", "slug", "phase"))
        if state is None:
            return "flow (state.json cannot be read)"
        issue = "#" + state["issue"] if state["issue"] else "(no issue)"
        return "flow %s %s %s" % (state["slug"], state["phase"], issue)
    if checkout.branch is not None:
        return "branch " + checkout.branch
    return "(no branch)"


def checkout_gitdir_into(git, path: str) -> Optional[str]:
    """The absolute git folder of the checkout at <path>, read from its own
    git pointer without starting
    git for a readable pointer: <path>/.git is the git folder itself in a
    main worktree, and in a linked worktree a file whose "gitdir: <dir>"
    line names it, <dir> relative to <path> when it is not absolute, its .
    and .. parts resolved. When that read fails (the pointer is missing,
    unreadable or names no folder holding a HEAD, or <path> is no checkout's
    root) it asks the git adapter <git>. None only when git fails too."""
    base = path if path.startswith("/") else os.path.join(os.getcwd(), path)
    pointer = base + "/.git"
    gitdir: Optional[str] = pointer
    if os.path.isfile(pointer):
        gitdir = _pointed_gitdir(base, pointer)
    if gitdir is not None and os.path.isfile(gitdir + "/HEAD"):
        return gitdir
    return git.at(path).absolute_git_dir()


def _pointed_gitdir(base: str, pointer: str) -> Optional[str]:
    """The folder the "gitdir: <dir>" first line of the git pointer file
    <pointer> names, read from the worktree at <base>, its . and .. parts
    resolved by name alone, never through the filesystem; None when the file
    cannot be read or its first line names none."""
    try:
        with open(pointer, "rb") as f:
            line = f.readline().decode("utf-8", "surrogateescape")
    except OSError:
        return None
    line = line[:-1] if line.endswith("\n") else line
    prefix = "gitdir: "
    if not line.startswith(prefix) or len(line) == len(prefix):
        return None
    gitdir = line[len(prefix):]
    if not gitdir.startswith("/"):
        gitdir = base + "/" + gitdir
    parts = gitdir.split("/")
    if "." not in parts and ".." not in parts:
        return gitdir
    resolved = ""
    for part in parts:
        if part in ("", "."):
            continue
        if part == "..":
            resolved = resolved.rsplit("/", 1)[0]
        else:
            resolved += "/" + part
    return resolved


def merge_in_progress(git, path: str) -> bool:
    """Whether a merge is in progress in the checkout at <path>."""
    return git.at(path).merge_in_progress()


def rebase_in_progress(git, path: str) -> bool:
    """Whether a rebase is in progress in the checkout at <path>: its git
    folder, read as checkout_gitdir_into reads it, holds git's
    rebase-merge or rebase-apply record. False where <path> is no
    checkout."""
    gitdir = checkout_gitdir_into(git, path)
    return gitdir is not None and (os.path.isdir(gitdir + "/rebase-merge")
                                   or os.path.isdir(gitdir + "/rebase-apply"))


def discard_work_in(git, path: str, who: str) -> None:
    """The discard sequence every site of the discard rule (ADR-0054) runs
    in the checkout at <path>: a merge or rebase in
    progress is aborted, then the tree is reset and cleaned, through the git
    adapter <git>. Nothing to discard changes nothing. A failed step prints
    git's stderr, then dies "<who>: <git command> failed in <path>"."""
    path_git = git.at(path)
    if merge_in_progress(git, path) and git_failed(path_git.merge_abort()):
        die("%s: git merge --abort failed in %s" % (who, path))
    if rebase_in_progress(git, path) and git_failed(path_git.rebase_abort()):
        die("%s: git rebase --abort failed in %s" % (who, path))
    if git_failed(path_git.reset_hard()):
        die("%s: git reset --hard failed in %s" % (who, path))
    if git_failed(path_git.clean()):
        die("%s: git clean failed in %s" % (who, path))


def require_flow_branch(who: str, branch: str, recorded: str) -> None:
    """Dies (exit 1, "nothing was discarded") unless <branch> is <recorded>,
    the branch the flow state records, whatever the phase - as bash's
    require_flow_branch was, its bash copy gone: the proof a discard-rule
    caller owes before it discards. It reads nothing: the caller hands over
    the branch from its one read of flow state, empty for none recorded."""
    if not recorded:
        die("%s: on %s, the active flow records no branch yet - nothing was discarded"
            % (who, branch))
    if recorded != branch:
        die("%s: the current branch %s is not the flow's branch %s - nothing was discarded"
            % (who, branch, recorded))


def work_to_discard(git, root: str) -> Tuple[bool, bool, List[str]]:
    """The one definition of work to discard in the checkout at <root>,
    every part read there: (a merge in progress, a rebase in progress, the
    paths dirty outside the planning allowlist). A tree that cannot be read
    dies, never read as no work to discard."""
    from orch.planning_allowlist import dirty_outside_allowlist

    return (merge_in_progress(git, root), rebase_in_progress(git, root),
            dirty_outside_allowlist(git, root))


def discard_flow_branch_work(git, root: str, env: Mapping[str, str]) -> None:
    """The flow-branch case of the discard rule (ADR-0054), in the checkout
    at <root>: a merge or rebase in progress is aborted, and a tree dirty
    outside the planning allowlist is reset and cleaned. Each caller first
    settles that the branch is the one to discard on; this checks no
    ownership. Nothing to discard changes nothing. In an interactive flow's
    main checkout - not an autopilot session by <env>, and checkout_kind
    main - it dies instead, naming the exact discard commands and writing
    nothing, as it does when it cannot tell whether <root> is the main
    checkout. A failed step dies naming it."""
    merging, rebasing, dirty = work_to_discard(git, root)
    if not (merging or rebasing or dirty):
        return
    from orch.autopilot_session import autopilot_active

    if not autopilot_active(env):
        kind = checkout_kind(git, root)
        if kind is None:
            die("could not tell whether %s is the main checkout - nothing was discarded" % root)
        if kind == "main":
            commands = ('git -C "%s" merge --abort; ' % root if merging else "") + (
                'git -C "%s" rebase --abort; ' % root if rebasing else "")
            die("uncommitted or in-progress work on the flow's branch in the main checkout -"
                " discard it yourself (%s%s): %sgit -C \"%s\" reset --hard && git -C \"%s\""
                " clean -fd" % (list_join(dirty), " merge in progress" if merging else "",
                                commands, root, root))
    discard_work_in(git, root, "could not discard")


def ticket_worktrees_under(git, root: str) -> List[Tuple[str, str]]:
    """(<n>, <path>) for every ticket worktree under the checkout at <root>,
    in the worktree list's order, read through the git adapter <git>; dies
    when the checkouts cannot be read, never reading that as none."""
    worktrees = worktree_list_or_die(git)
    return ticket_worktrees_among([worktree.path for worktree in worktrees], root)


def ticket_worktrees_among(paths: List[str], root: str) -> List[Tuple[str, str]]:
    """(<n>, <path>) for every ticket worktree directly under the checkout at
    <root> among <paths>, checkout paths, in their order - the one place
    that pick is spelled. Reads nothing."""
    return [(os.path.basename(path)[1:], path) for path in paths if ticket_path(path, root)]


def ticket_worktrees_refusal(left: List[Tuple[str, str]], root: str,
                             reason: str) -> Tuple[str, List[str]]:
    """The ticket-worktree refusal's reason line and detail lines, for the
    ticket worktrees <left> under the checkout at <root>, as
    ticket_worktrees_under gives them - the one place its wording is
    spelled. The detail lines name each ticket worktree and the command
    that removes it, then the remedy. <reason> is the clause after the
    dash: why the caller cannot proceed."""
    named = ["       %s (orch.sh ticket-worktree remove %s)" % (path, n) for n, path in left]
    return ("ticket worktrees are left under %s - %s" % (root, reason),
            named + ["     Remove each with orch.sh ticket-worktree remove <n> first."])


def refuse_ticket_worktrees(git, root: str, reason: str) -> None:
    """Dies with the ticket-worktree refusal (ticket_worktrees_refusal) when
    any ticket worktree is left under the checkout at <root>."""
    left = ticket_worktrees_under(git, root)
    if left:
        die(refusal_text(*ticket_worktrees_refusal(left, root, reason)))


# The busy signals, in the order checkout_busy checks them. init checks
# no tree signal: it gives a dirty tree its own planning-allowlist refusal.
BUSY_SIGNALS = ("flow", "branch", "tree")


def checkout_busy(git, root: str, env: Mapping[str, str],
                  signals: Tuple[str, ...]) -> Optional[Tuple[str, str]]:
    """The line naming what makes the checkout at <root> a busy checkout -
    one holding work a new branch must not move - and its remedy, or None
    when it is free.
    Reads local git and state facts only, through the git adapter <git>,
    never GitHub: the branch and the tree are read in the checkout at
    <root>, wherever in the same repository <git> runs, and the branch's
    record behind the branch signal, which every checkout of the repository
    shares, through <git> in one read. The signals are checked in this order, the first
    that holds reported, and only those in <signals> apply:
      flow    a flow mid-pipeline (phase not done); a state file that
              cannot be read counts as one
      branch  the branch checked out at <root> records a base but no PR; a
              detached HEAD there never does, nor does a branch a redo
              retired, nor a ticket branch; a local config that cannot be
              read dies, exit 1, never read as free
      tree    the working tree at <root> has changes outside the planning
              allowlist; a tree that cannot be read dies, exit 1, never
              read as free
    A signal outside BUSY_SIGNALS raises ValueError: a programming error.
    The host's abort command is named from <env>."""
    unknown = [signal for signal in signals if signal not in BUSY_SIGNALS]
    if unknown:
        raise ValueError("not a busy signal: %s" % ", ".join(unknown))
    state_file = flow_state_file(root)
    if "flow" in signals and os.path.isfile(state_file):
        state = flow_state_get_many(state_file, ("slug", "phase"))
        if state is None:
            from orch.host import flow_cmd

            return ("busy: a flow's state.json cannot be read",
                    "Run orch.sh doctor --flow, or %s." % flow_cmd(env, "abort"))
        if state["phase"] != "done":
            from orch.host import flow_cmd

            return ("busy: a flow is mid-pipeline (slug: %s, phase: %s)"
                    % (state["slug"], state["phase"]),
                    "One flow at a time - finish it, or run %s." % flow_cmd(env, "abort"))
    if "branch" in signals:
        from orch.branch_record import branch_record

        branch = checkout_branch(git, root)
        if branch is not None:
            record = branch_record(git, branch)
            if record.records_base and not record.retired and record.pr is None:
                return ("busy: branch %s has no PR yet" % branch,
                        "Open its PR, or switch off it.")
    if "tree" in signals:
        from orch.planning_allowlist import dirty_outside_allowlist

        dirty = dirty_outside_allowlist(git, root)
        if dirty:
            return ("busy: the working tree has changes outside the planning allowlist: %s"
                    % list_join(dirty), "Commit, stash, or discard these changes.")
    return None


def refuse_busy_checkout(git, root: str, env: Mapping[str, str], *signals: str) -> None:
    """The busy-checkout refusal: checks the
    <signals> named, as checkout_busy does; in a busy checkout it dies with
    the line naming what holds it and its remedy, exit 3, a code no other
    failure of its callers uses, so a skill can tell a busy checkout apart
    from every other refusal."""
    busy = checkout_busy(git, root, env, signals)
    if busy is not None:
        die("%s\n     %s" % busy, 3)
