"""orch.sh side-checkout (ADR-0037): add, list, remove, prune and issue, and
the side-checkout concept as the checkout scan and the other nouns need it -
the ownership marker that makes a worktree a side checkout, the side
checkout's teardown (archived first, through orch.archive's archive_flow into
the main checkout, then removed - taking the side checkout's bound-checkout
handle from its caller, it acts at the handle's directory and names its
root, and hands archive_flow that handle), and the finished check, the
sweep's own, that doctor reports a side checkout left standing by. What an archive is, and
where a flow is archived, are orch.archive's.
The autopilot noun reaches add, with the name a picked-up issue's side checkout
is made under, the finished sweep (prune), whose merged-PR close calls the
Merged-PR close module's close_missed_finish (orch/merged_close.py)
in-process, and the side checkout an issue's marker records, which the Merge
sync module (orch/merge_sync.py) looks up too. A side checkout is a worktree
the plugin makes under the main checkout's .orchestrator/checkouts/; the marker in the worktree's own git
folder - which git deletes with the worktree - is what makes it one, never a
flow's state file, since a hand-made worktree can hold a flow too.
Before it makes a worktree, add writes an add record, a file under the
clone's common git directory, and holds its lock until it ends: so the next
add of the name can tell a worktree a killed or failed add left without its
marker, an unfinished add, and finishes it (unfinished_add). The name choice
for a picked-up issue counts such a worktree's name as free where add would
finish it (_add_would_take).
The verbs run as the bash noun ran them, save five departures. First, an
issue number is read in canonical form (canonical_number), so `add --issue
012` writes 12 into the marker, `list` and `issue` print a marker an older
version wrote as 012 as 12, and the side checkout for issue 12 is found by a
012 marker, where bash kept each as written. Second, a side checkout holding
a finished flow is finished only while it is on that flow's branch
(side_checkout_verdict's flow arm). So prune and add's sweep leave standing a flow checkout on another
branch or on none (a detached HEAD, or a rebase under way), and doctor does
not warn about it as a finished side checkout left standing, where bash
judged it by its flow and tip_covered alone, whatever branch it was on.
Third, a side checkout's name is taken while git still records a worktree at
its path, its folder deleted by hand or not, save a worktree add would finish
(the fifth departure): the name for a picked-up issue moves on past it, and
add refuses it, naming the commands that clear the record of one whose folder
is gone, where bash read the disk alone and left git to refuse the path.
Fourth, the merged-PR close reads the states of all the finished checkouts'
issues in one call before the first removal (missed_closes), where bash read
each at its checkout's turn: a failed read gives one warning naming every
issue and no close runs, an issue GitHub does not hold is warned of at its
checkout's turn, and one the sweep already closed is not tried again. It also
reads a flow's recorded PR as a number (side_checkout_close_missed): one that
is no plain number, on an open issue, is warned of by its value and its issue,
where bash printed close_missed_finish's usage line, and one written with
leading zeros is named without them in the warnings about its read, where bash
kept it as written.
Fifth, add finishes an unfinished add, where bash refused its path, and
refuses a name another run is still adding; the name for a picked-up issue
follows it in both.
Each of the five shows through more than one of the module's functions, so
they are stated here alone. Each function's docstring names its own departures
beyond them, or points to the owner that states them.
"""
from __future__ import annotations

import functools
import os
import sys
import time
from contextlib import contextmanager, redirect_stdout
from typing import (Callable, Dict, Iterator, List, Mapping, NamedTuple, NoReturn, Optional,
                    Sequence, Set, Tuple)

from orch.archive import (ArchiveRefused, archive_flow, archive_refusal_dies,
                          archive_refuse_ticket_worktrees)
from orch.base import LookupAdapters, base_in_effect, base_of_record, base_setting, default_branch
from orch.branch_record import BranchRecords, branch_issue_of, branch_records
from orch.checkout import (CHECKOUTS_UNREADABLE, SIDE_CHECKOUT_MARKER, BoundCheckout, Checkout,
                           checkout_has_flow, checkout_holding, checkout_kind, checkouts,
                           checkouts_or_die, main_checkout_or_die, side_checkout_marked,
                           side_checkout_marker, side_checkout_marker_issue_in,
                           worktree_list_or_die)
from orch.common import (ORCH_DIR_NAME, canonical_number, capture, die, file_write_atomic,
                         plain_number, refusal_text, rm_f_or_raise, state_word, stdout_write,
                         subshell, warn)
from orch.file_lock import LockTry, file_lock_try
from orch.flow_state import flow_state_file, flow_state_get_many, recorded_number
from orch.gh import GhFailed, Unparsed, gh_reason, merged_prs_from_phrase
from orch.git import Git, Worktree, git_failed, git_reason
from orch.git_helpers import exclude_orch_dirs
from orch.host import plugin_cmd
from orch.liveness import clone_orchestrator_dir
from orch.merged_close import close_missed_finish
from orch.slug import normalize_slug
from orch.trust import trust_filter_prs

TYPE_CHECKING = False
if TYPE_CHECKING:
    from orch.cli import RunContext

# SIDE_CHECKOUT_MARKER, side_checkout_marked and side_checkout_marker are
# defined in orch.checkout and re-exported here, so the checkout scan
# (checkouts_of, through checkout_classify_marked) does not import this module.
# The marker-content rule, side_checkout_marker_issue_in, is defined there too,
# since the scan reads each side checkout's issue with it; this module imports
# it to build side_checkout_marker_issue.

def side_checkout_marker_issue(checkout: BoundCheckout) -> Optional[str]:
    """The issue the ownership marker of the worktree <checkout> records, as
    side_checkout_marker_issue_in reads it; None when it carries no marker.
    For a single checkout, with no scan: a reader over the checkout scan
    takes its Checkout's issue instead. For a readable git pointer it starts
    no git process."""
    return side_checkout_marker_issue_in(side_checkout_marker(checkout))


def side_checkouts_dir(main_root: str) -> str:
    """Where the side checkouts of the main checkout at <main_root> live."""
    return "%s/%s/checkouts" % (main_root, ORCH_DIR_NAME)


def side_checkout_for_issue(git, issue: str) -> Optional[str]:
    """The path of the side checkout whose marker records <issue>, read
    from the git adapter <git>'s checkout scan, as bash
    side_checkout_for_issue found it, save the module docstring's first
    departure, a marker's number read in canonical form, so one written as
    012 is found for issue 12; None when there is none, the scan failing
    included."""
    found = checkouts(git)
    for checkout in found or ():
        if checkout.kind == "side" and checkout.issue == issue:
            return checkout.path
    return None


def side_checkout_missing(issue: str, env: Mapping[str, str]) -> str:
    """Why issue <issue> cannot be synced where no side checkout on this host
    holds it, naming the command to run on the host that has it, as the host
    in <env> spells it."""
    return ("no side checkout on this host holds issue #%s - run %s where it lives"
            % (issue, plugin_cmd(env, "sync", "the orch-sync skill")))


# The longest short slug a side checkout is named for: whole words of the
# issue title up to it.
SHORT_SLUG_MAX = 40


def short_slug(title: str) -> str:
    """The normalised <title> as whole hyphen-separated words of at most
    SHORT_SLUG_MAX characters in all - bash autopilot_short_slug. A first
    word over the limit on its own is cut at it, so the slug is never empty;
    a title that normalises to nothing gives `untitled`."""
    norm, _, _ = capture(lambda: normalize_slug(title))
    if not norm:
        return "untitled"
    slug = ""
    for word in norm.split("-"):
        longer = slug + "-" + word if slug else word
        if len(longer) > SHORT_SLUG_MAX:
            return slug or word[:SHORT_SLUG_MAX]
        slug = longer
    return slug


def side_checkout_free_slug(git, main_root: str, title: str, issue: str) -> str:
    """The name the side checkout for issue <issue>, titled <title>, is made
    under in the main checkout at <main_root>: its short slug, else
    <slug>-<issue>, else <slug>-<issue>-2, -3 and so on, the first that is
    free. A name is free when nothing is there, or when what is there is an
    unfinished add that add would finish (_add_would_take, which asks what
    add asks). It is taken by any other entry of that name in the side
    checkouts directory, a plain file included; by a path the git adapter
    <git>'s worktree list, read once, still holds, compared as text, its
    folder deleted by hand; by a running add, its worktree made or not; and
    by an add record whose lock cannot be tried. Nothing is written or
    deleted: a stale add record, like git's own of a deleted worktree, stays
    as it was. Dies when the checkouts cannot be read."""
    worktrees = worktree_list_or_die(git)

    def taken(name: str) -> bool:
        return not _add_would_take(git, _side_add(git, main_root, name, issue), worktrees)

    slug = short_slug(title)
    if not taken(slug):
        return slug
    stem = slug = "%s-%s" % (slug, issue)
    n = 1
    while taken(slug):
        n += 1
        slug = "%s-%d" % (stem, n)
    return slug


# --- the finished check ---
#
# Finished is read from GitHub's PR state, never git ancestry: a squash or
# rebase merge never makes the branch an ancestor of its base (ADR-0037).

# A verdict's codes: finished; not
# finished, the reason given; or the verdict could not be read, GitHub or
# the checkout's own git status, the reason naming which, and its error.
FINISHED, NOT_FINISHED, UNREAD = 0, 1, 2


class Verdict(NamedTuple):
    """A finished check's answer: its code, and the reason - "" for
    finished."""

    code: int
    reason: str


def finished_flow(gh, state_file: str, default: Callable[[], str]
                  ) -> Tuple[Verdict, str, List[Tuple[str, str]]]:
    """Whether the flow at <state_file> is finished, as bash finished_flow
    judged it, save what a gh failure's reason says, which the gh adapter's
    module docstring (orch/gh.py) states: at done, and its recorded PR merged
    into its own base branch (the default branch <default> names where the
    flow recorded none), the PR read once through the gh adapter <gh>. With
    the verdict, the flow's branch and the one merged PR - its number as
    recorded and its head SHA, as tip_covered takes them - the branch tip is
    judged against."""
    state = flow_state_get_many(state_file, ("phase", "slug", "branch", "pr", "base"))
    if state is None:
        return Verdict(UNREAD, "could not read " + state_file), "", []
    branch, pr = state["branch"], state["pr"]
    if state["phase"] != "done":
        reason = "flow %s is at %s, not done" % (state["slug"], state["phase"])
        return Verdict(NOT_FINISHED, reason), branch, []
    if not branch:
        return Verdict(NOT_FINISHED, "no branch"), branch, []
    if not pr:
        return Verdict(NOT_FINISHED, "no PR recorded"), branch, []
    base = state["base"] or default()
    try:
        recorded = gh.pr_state_refs(recorded_number(pr))
    except GhFailed as failed:
        return Verdict(UNREAD, "could not read GitHub: " + gh_reason(failed.stderr)), branch, []
    if recorded.state != "MERGED":
        reason = "PR #%s is %s" % (pr, state_word(recorded.state))
        return Verdict(NOT_FINISHED, reason), branch, []
    if recorded.base != base:
        reason = "PR #%s merged into %s, not %s" % (pr, recorded.base, base)
        return Verdict(NOT_FINISHED, reason), branch, []
    return Verdict(FINISHED, ""), branch, [(pr, recorded.head_oid)]


def tip_covered(git, branch: str, prs: Sequence[Tuple[str, str]]) -> Verdict:
    """Whether <branch>'s local tip is held by a merged PR, as bash
    tip_covered judged it: equal to its head SHA or an ancestor of it, read through
    the git adapter <git>. <prs> are pairs of a PR number and its head SHA,
    as text, newest first; any covering head is enough. Not finished names the
    newest PR whose head is missing from this repo (the sweep never
    fetches), or else the newest PR; unread where git cannot judge a head
    that is present."""
    tip = git.resolve_commit("refs/heads/" + branch)
    if tip is None:
        return Verdict(UNREAD, "could not read the tip of " + branch)
    first = missing = None
    for n, head in prs:
        first = first or (n, head)
        if not head or not git.has_commit(head):
            missing = missing or (n, head)
            continue
        if tip == head:
            return Verdict(FINISHED, "")
        covered = git.ancestry(tip, head)
        if covered:
            return Verdict(FINISHED, "")
        if covered is None:
            return Verdict(UNREAD, "could not compare %s with PR #%s's head %s"
                           % (branch, n, head[:7]))
    if missing is not None:
        return Verdict(NOT_FINISHED, "%s: PR #%s's head %s is not in this repo - fetch it to"
                       " let the sweep judge" % (branch, missing[0], missing[1][:7]))
    first_n, first_head = first or ("", "")
    return Verdict(NOT_FINISHED, "%s has commits past PR #%s's merged head %s"
                   % (branch, first_n, first_head[:7]))


class VerdictReads(NamedTuple):
    """The clone-wide facts one sweep's verdicts share, each read at most
    once per sweep: <default>, the default branch; <base>, the base branch in
    effect, its base setting read at its first call; and <records>, every
    branch's record, read at its first call - so a sweep with no flow-less
    side checkout reads none. A read that dies is not kept: the next call
    reads again."""

    default: Callable[[], str]
    base: Callable[[], str]
    records: Callable[[], BranchRecords]


def verdict_reads(git, default: Callable[[], str], setting: Callable[[], str]) -> VerdictReads:
    """One sweep's VerdictReads through the git adapter <git>, which reads
    the branch records, <default> answering the default branch and <setting>
    the base setting: the one place the base memo is made.

    A departure from bash, for the sweep, add and doctor, which all read
    through it: a git config that cannot be read is a death, which stops add
    or its sweep, where bash read the base setting or the branch's record as
    unset."""
    return VerdictReads(default, functools.cache(lambda: base_in_effect(setting, default)),
                        functools.cache(lambda: branch_records(git)))


def side_checkout_finished(gh, git, checkout: Checkout, reads: VerdictReads) -> Verdict:
    """Whether the side checkout <checkout>, as the checkout scan found it, is
    finished - the sweep's own test and the glossary's **Finished**: the
    verdict side_checkout_verdict gives, without its branch. As bash
    side_checkout_finished judged it, save the flow arm's branch test, the
    module docstring's second departure, and the verdict's others, which
    side_checkout_verdict's docstring points to."""
    return side_checkout_verdict(gh, git, checkout, reads)[0]


def side_checkout_verdict(gh, git, checkout: Checkout, reads: VerdictReads
                          ) -> Tuple[Verdict, str]:
    """Whether the side checkout <checkout>, as the checkout scan found it,
    is finished, and the branch the sweep deletes when it is - "" where none
    was read: a clean tree, and either a finished flow (finished_flow, its
    recorded branch) with the checkout on that branch, or no flow and a PR
    merged from the branch the scan read for it into the base branch
    recorded for it (base_of_record over <reads>' records, else <reads>'
    base in effect) - and the branch's tip held by a merged PR
    (tip_covered), so the sweep's branch -D never drops a commit. A
    finished flow's checkout on another branch, or on none (a detached HEAD,
    or a rebase under way), is not finished, its flow's own verdict
    notwithstanding: the sweep judges a flow checkout only on its flow's
    branch, and does not judge the branch it is on now, whatever that
    branch's own PRs say. Read
    through the gh adapter <gh> and the git adapter <git>. A git status that
    cannot run is unread, as an unreadable GitHub is, so nothing is removed
    on a tree that could not be read.

    As bash side_checkout_finished judged it, save departures stated at their
    owners: the branch test, the module docstring's second; untracked files
    counted, BoundCheckout.tree_status (orch/checkout.py); the wording of a
    failed `git status`, git_reason (orch/git.py); how a branch's merged PRs
    are listed and what a gh failure's reason says, the gh adapter's module
    docstring (orch/gh.py); and a git config that cannot be read,
    verdict_reads."""
    path = checkout.path
    status, why = BoundCheckout.at(git, path).tree_status()
    if status is None:
        return Verdict(UNREAD, why), ""
    if status:
        return Verdict(NOT_FINISHED, "uncommitted changes or untracked files"), ""
    if checkout.flow:
        verdict, branch, merged = finished_flow(gh, flow_state_file(path), reads.default)
        if verdict.code != FINISHED:
            return verdict, branch
        if checkout.branch != branch:
            return Verdict(NOT_FINISHED, "on %s, not the flow's branch %s"
                           % (checkout.branch or "no branch", branch)), branch
        return tip_covered(git, branch, merged), branch
    branch = checkout.branch
    if branch is None:
        return Verdict(NOT_FINISHED, "no branch"), ""
    base = base_of_record(reads.records().of(branch), reads.base)
    try:
        listed = gh.prs_merged(branch, base)
    except Unparsed:
        return Verdict(UNREAD, "could not read GitHub: "
                       + merged_prs_from_phrase(branch, base)), branch
    except GhFailed as failed:
        return Verdict(UNREAD, "could not read GitHub: " + gh_reason(failed.stderr)), branch
    prs = trust_filter_prs(branch, listed)
    if not prs:
        return Verdict(NOT_FINISHED, "no merged PR from %s into %s" % (branch, base)), branch
    return tip_covered(git, branch, [(str(pr.number), pr.head_oid) for pr in prs]), branch


def side_checkout_close_note(path: str, here: str) -> None:
    """Tells the human to close the session when the command ran in <here>,
    inside <path>, a worktree just removed: the session's working directory
    is gone."""
    if (here + "/").startswith(path + "/"):
        stdout_write("This session's working directory was that side checkout, and it is gone"
                     " - close this session.\n")


def side_checkout_remove_worktree(main: BoundCheckout, side: BoundCheckout, here: str,
                                  policy: str) -> bool:
    """Removes the side checkout of the handle <side> at its directory,
    through the main checkout <main>, never with force. Then notes the
    removal and, when <here> (the directory the command ran in, read before
    the removal) was inside that directory, tells the human to close the
    session. It words git's removal refusal alone, naming the side checkout
    by its root: git's reason, as git_reason words it, with its remedy -
    commit or discard the changes, then run orch.sh side-checkout remove
    <name>, the basename of its directory, since a relative root such as .
    has none to give - and dies with it under the `die` <policy>; under
    `warn` it warns and gives False.
    The teardown's other refusals, raised as ArchiveRefused before this
    removal, are worded by side_checkout_archive_and_remove's callers.
    How the reason departs from bash's, git_reason's docstring (orch/git.py)
    states."""
    refused = main.git.worktree_remove(side.directory)
    if refused is not None:
        message = ("could not remove side checkout %s: %s - left as it stands. Commit or"
                   " discard its changes, then run orch.sh side-checkout remove %s."
                   % (side.root, git_reason(refused.stderr), os.path.basename(side.directory)))
        if policy == "die":
            die(message)
        warn(message)
        return False
    stdout_write("removed side checkout " + side.root + "\n")
    side_checkout_close_note(side.directory, here)
    return True


def side_checkout_archive_and_remove(main: BoundCheckout, side: BoundCheckout, here: str,
                                     policy: str, here_root: str,
                                     clock: Callable[[], float] = time.time) -> bool:
    """The one site of ADR-0037's order: the flow in the side checkout of
    the handle <side>, if any, is archived into the main checkout <main>
    first (archive_flow, its directory shown from <here_root>), and only
    then is the worktree removed (see side_checkout_remove_worktree for
    <here> and <policy>). Every step acts at the handle's directory, and
    every message names its root. A side checkout with ticket worktrees
    left under it is never torn down: archive_flow refuses them when it
    holds a flow, and the archive's own check
    (archive_refuse_ticket_worktrees) refuses them, before anything moves,
    when it holds none. Whether the worktree was removed: False when git
    refused the removal under `warn`. A teardown refused with nothing
    removed - the archive failed (partway, the entries it moved stay
    archived; see archive_flow), or ticket worktrees are left under a
    checkout holding no flow, or the worktree list could not be read - lets
    the ArchiveRefused through, the worktree standing whatever the policy,
    for the caller to word. A made archive is noted here, before the
    removal.

    A departure from bash: a flow-less side checkout with ticket worktrees
    left under it is kept, and so is one when the worktree list cannot be
    read, where bash's teardown checked neither, so its sweep removed the
    side checkout with them."""
    if checkout_has_flow(side.directory):
        stdout_write(archive_flow(side, here_root, clock, home=main.directory) + "\n")
    else:
        archive_refuse_ticket_worktrees(side)
    return side_checkout_remove_worktree(main, side, here, policy)


# --- the finished sweep and add -------------------------------------------------
#
# The side-checkout verbs the autopilot noun reaches too: each takes the verb's
# own arguments and one SideCheckoutRun. Neither starts orch.sh.


class SideCheckoutRun(NamedTuple):
    """What the side-checkout verbs share on every call: the default-branch
    lookup's carrier <adapters> - the gh and git adapters, the repo pin and
    the memo of the default branch, so add, its sweep and the sweep's
    merged-PR closes ask GitHub for it at most once - the environment, the
    root of the checkout the command runs in (an archive's directory is
    shown from it), the clock an archive is stamped by, and the directory
    the command runs in - None reads the working directory. The carrier's git
    adapter is bound at the checkout the command runs in, which the sweep may
    remove, so the sweep goes on through the run at_main answers. Every
    caller builds its run through of, and at_main derives the sweep's from
    it."""

    adapters: LookupAdapters
    env: Mapping[str, str]
    root: str
    clock: Callable[[], float]
    here: Optional[str] = None

    @classmethod
    def of(cls, gh, git, env: Mapping[str, str], root: str, clock: Callable[[], float],
           pin=None, here: Optional[str] = None) -> "SideCheckoutRun":
        """A side-checkout run on a carrier of its own, LookupAdapters.of
        over <gh>, <git>, <env> and <pin>, holding <env>, <root>, <clock>
        and <here>: the environment is taken once, so the carrier and the
        run hold the same one."""
        return cls(LookupAdapters.of(gh, git, env, pin), env, root, clock, here)

    def at_main(self, main: BoundCheckout) -> "SideCheckoutRun":
        """This run with its carrier's git reads at the main checkout <main>:
        the same run on the carrier's twin (LookupAdapters.twin) over <main>'s
        git adapter."""
        return self._replace(adapters=self.adapters.twin(main.git))

    @property
    def gh(self):
        """The gh adapter the carrier answers, made at the first read."""
        return self.adapters.gh()

    @property
    def git(self) -> Git:
        """The git adapter the carrier holds."""
        return self.adapters.git


def sweep_reads(side_run: SideCheckoutRun) -> VerdictReads:
    """One sweep's VerdictReads off the carrier of the run <side_run>: the
    default branch through its lookup adapters, kept on the carrier, and the
    base setting and the branch records through its git adapter - the main
    checkout's for the reads the sweep makes itself, the run's own for those
    add makes and hands it."""
    git = side_run.git
    return verdict_reads(git, lambda: default_branch(side_run.adapters).name,
                         lambda: base_setting(git))


PRUNE_USAGE = "usage: orch.sh side-checkout prune"
ADD_USAGE = "usage: orch.sh side-checkout add <slug> [--issue N]"


def _here() -> str:
    """The directory the command runs in, as bash's `pwd -P` reads it; ""
    where it is gone."""
    try:
        return os.path.realpath(os.getcwd())
    except OSError:
        return ""


@contextmanager
def _in_main_checkout(main_root: str) -> Iterator[None]:
    """Runs the body from the main checkout at <main_root>, as bash's `cd
    "$main_root"`, so removing the checkout the command ran in leaves it
    somewhere to stand; dies when it cannot enter it. The directory the
    command ran in is entered again afterwards, as bash's subshell leaves
    it, while it still exists."""
    try:
        before: Optional[str] = os.getcwd()
    except OSError:
        before = None
    try:
        os.chdir(main_root)
    except OSError:
        die("could not enter the main checkout " + main_root)
    try:
        yield
    finally:
        if before is not None:
            try:
                os.chdir(before)
            except OSError:
                pass


class CloseTarget(NamedTuple):
    """What the merged-PR close of one finished checkout acts on: <issue>, the
    issue the checkout names, a plain number as text; <recorded>, its flow's
    recorded PR as the state holds it, None for a flow-less checkout; and
    <branch>, its branch."""

    issue: str
    recorded: Optional[str]
    branch: str


class MissedClose(NamedTuple):
    """The merged-PR close of one finished checkout: <target>, what it acts
    on; and <state>, the state of the target's issue, OPEN or CLOSED as the
    sweep's one read answered it, None where GitHub holds no such issue."""

    target: CloseTarget
    state: Optional[str]


def _issue_and_pr_named(path: str, branch: str) -> Optional[CloseTarget]:
    """The close target of the finished checkout at <path>, on <branch>. A
    flow's issue and PR are the ones its state records; a flow-less
    checkout's issue is the one a `quick/<issue>-` branch names. None for any
    other branch, a state that cannot be read, a flow that recorded no issue
    or no PR, and a recorded issue that is no plain number."""
    if checkout_has_flow(path):
        state = flow_state_get_many(flow_state_file(path), ("issue", "pr"))
        # state set refuses an issue that is no plain number, but a state file
        # that is older or edited by hand can hold one.
        if state is None or not plain_number(state["issue"]) or not state["pr"]:
            return None
        return CloseTarget(issue=state["issue"], recorded=state["pr"], branch=branch)
    issue = branch_issue_of(branch) if branch.startswith("quick/") else None
    return None if issue is None else CloseTarget(issue=issue, recorded=None, branch=branch)


def missed_closes(gh, finished: Sequence[Tuple[str, str]]) -> Dict[str, MissedClose]:
    """The merged-PR close of each of the <finished> checkouts, each its path
    and branch, that names an issue, by its path: the close target
    _issue_and_pr_named answers for it, held whole beside its issue's state.
    Every issue's state is read in one call of the gh adapter <gh>'s
    many-issue read, each number asked for once, in the checkouts' order, and
    none made where no checkout names an issue. None at all, after one warning
    naming each issue, when the read fails or its answer does not parse, so no
    close runs.

    The one read is the module docstring's fourth departure. One is its own:
    a recorded issue that is no plain number is passed over, where bash asked
    GitHub for it and warned. How the read fails, what a gh failure's reason
    says and an answer that does not parse, is stated in the gh adapter's
    module docstring (orch/gh.py)."""
    targets: Dict[str, CloseTarget] = {}
    for path, branch in finished:
        target = _issue_and_pr_named(path, branch)
        if target is not None:
            targets[path] = target
    numbers = list(dict.fromkeys(int(target.issue) for target in targets.values()))
    if not numbers:
        return {}
    try:
        answered = gh.issues_state_labels(numbers)
    except GhFailed as failed:
        warn("could not read the state of issue(s) %s: %s - the merged-PR close skips them"
             % (", ".join("#%d" % number for number in numbers), gh_reason(failed.stderr)))
        return {}
    states = {number: state for number, (state, _) in answered.items()}
    return {path: MissedClose(target=target, state=states.get(int(target.issue)))
            for path, target in targets.items()}


def side_checkout_close_missed(side_run: SideCheckoutRun, missed: MissedClose) -> bool:
    """The merged-PR backstop (#2477) for a checkout the sweep judged
    finished, run before it is archived or removed, on its part <missed> of
    what missed_closes read: it makes no state read of its own. Closes the
    issue, when open, through orch.merged_close's close_missed_finish,
    in-process, at the run's clock's time: through the PR the flow recorded,
    or for a flow-less checkout the newest merged from its branch. An issue
    GitHub does not hold is warned of, and so is a recorded PR that is no
    plain number, on an open issue, naming the issue and the recorded value;
    either closes nothing. <side_run> is the sweep's, at the main checkout
    (at_main), since the sweep may already have removed the checkout the
    command ran in. A failed read or close warns and never fails the sweep: a
    death in the close is the close's alone. Whether it closed the issue.

    As bash side_checkout_close_missed ran it, save the module docstring's
    fourth departure. Two more are stated at their owners: the read of a
    recorded PR, close_missed_finish_read (orch/merged_close.py); and what a
    gh failure's reason says, the gh adapter's module docstring
    (orch/gh.py)."""
    issue, recorded = missed.target.issue, missed.target.recorded
    if missed.state is None:
        warn("#%s is not an issue of this repo - the merged-PR close skips it" % issue)
        return False
    if missed.state != "OPEN":
        return False
    if recorded is not None and not plain_number(recorded):
        warn("recorded PR %s of issue #%s is no PR number - the merged-PR close skips it"
             % (recorded, issue))
        return False
    recorded_pr = None if recorded is None else int(recorded)
    closed = False

    def close() -> None:
        # Kept out of the return value, which subshell reads as a status.
        nonlocal closed
        closed = close_missed_finish(side_run.adapters, issue, recorded_pr,
                                     missed.target.branch, now=side_run.clock)

    subshell(close)
    return closed


def side_checkout_prune(argv: Sequence[str], side_run: SideCheckoutRun,
                        reads: Optional[VerdictReads] = None) -> int:
    """`side-checkout prune`, the sweep behind /orchestrator:finish. Every
    verdict is read first, so a GitHub that cannot be read removes nothing at
    all. Then the states of the issues the finished checkouts name are read in
    one call (missed_closes): when it fails, one warning is given, no
    merged-PR close runs and the status stays as it is. Then each finished
    side checkout, in git's order, has its merged-PR close run
    (side_checkout_close_missed), unless the sweep already closed its issue at
    an earlier checkout, its flow archived into the main checkout, its
    worktree removed - never with force - and its local branch deleted with
    -D, which -d would refuse for a squash merge; a failure is reported, that
    checkout left as it stands, and the sweep moves on - a side checkout with ticket worktrees left under it among
    them, refused at teardown whether or not it holds a flow, its ticket
    worktrees and branch kept. The main checkout's finished flow is archived in place, its
    branch left checked out. A hand-made worktree holding a flow is reported
    and left alone. Its status: 0, or 1 when any finished checkout failed;
    it dies when a verdict could not be read. <reads> are the clone-wide
    facts its verdicts share, a caller's that read some already, through the
    git adapter the caller made them on, else its own; either way the default
    branch is the one <side_run>'s carrier keeps, so the sweep and its
    merged-PR closes ask GitHub for it at most once. The checkouts are listed
    through <side_run>'s git adapter; every later read of the clone the sweep
    makes itself, the merged-PR closes' included, goes through its twin at
    the main checkout (at_main). Before the read of the states, and so
    before the first removal, the repo pin, which reads origin through the
    adapter it was made on, resolves, and the gh adapter's GitHub limit record
    is answered the main checkout: no read runs in a checkout the sweep
    removed.

    As the bash noun ran it, save the module docstring's second departure, a
    flow checkout off its flow's branch left standing, its fourth, how the
    merged-PR close reads the issues' states and a recorded PR, and one of its
    own: an archive refused over ticket worktrees names each one left and the
    command that removes it, where bash gave the refusal's first line alone.
    The rest are stated at their owners: the wording of a refused branch
    delete, git_reason (orch/git.py); and those of the verdict
    (side_checkout_verdict), of its reads (verdict_reads), of the teardown
    (side_checkout_archive_and_remove, and side_checkout_remove_worktree for
    a refused removal), of the archive (orch.archive's archive_flow) and of
    the merged-PR close (missed_closes and side_checkout_close_missed), each
    in or through its own docstring."""
    if argv:
        die(PRUNE_USAGE)
    root, clock = side_run.root, side_run.clock
    here = _here() if side_run.here is None else side_run.here
    walk = checkouts(side_run.git)
    if not walk:
        die("could not read the checkouts - nothing was removed")
    main_root = walk[0].path
    # Bound at the main checkout, which the sweep stands in, so its git still
    # runs once it removes the checkout the command ran in.
    main = BoundCheckout.at(side_run.git, main_root)
    git = main.git
    main_run = side_run.at_main(main)
    if reads is None:
        reads = sweep_reads(main_run)
    with _in_main_checkout(main_root):
        finished: List[Tuple[str, str]] = []
        unread = 0
        for checkout in walk:
            if checkout.kind == "main":
                if not checkout.flow:
                    continue
                verdict, branch, _ = finished_flow(main_run.gh, flow_state_file(checkout.path),
                                                   reads.default)
            elif checkout.kind == "side":
                verdict, branch = side_checkout_verdict(main_run.gh, git, checkout, reads)
            else:
                if checkout.flow:
                    stdout_write("%s: not a side checkout, left alone\n" % checkout.path)
                continue
            if verdict.code == FINISHED:
                finished.append((checkout.path, branch))
            elif verdict.code == NOT_FINISHED:
                stdout_write("skipped %s: %s\n" % (checkout.path, verdict.reason))
            else:
                warn("could not check %s: %s" % (checkout.path, verdict.reason))
                unread += 1
        if unread:
            die("%d checkout(s) could not be checked - nothing was removed" % unread)
        if not finished:
            stdout_write("no finished side checkouts\n")
            return 0
        # The pin may be bound at a checkout about to be removed: it keeps
        # what it resolves, and the gh adapter's GitHub limit record, which
        # would find the main checkout through it, is answered here.
        main_run.adapters.pin.resolve()
        main_run.gh.limits.main_checkout = lambda: main_root
        closes = missed_closes(main_run.gh, finished)
        closed_issues: Set[int] = set()
        failed = False
        for path, branch in finished:
            missed = closes.get(path)
            if missed is not None:
                issue_number = int(missed.target.issue)
                if issue_number not in closed_issues:
                    closed = side_checkout_close_missed(main_run, missed)
                    if closed:
                        closed_issues.add(issue_number)
            if path == main_root:
                failed = not _archive_main_in_place(main, root, clock) or failed
                continue
            side = BoundCheckout.at(git, path)
            try:
                removed = side_checkout_archive_and_remove(main, side, here, "warn", root, clock)
            except ArchiveRefused as archive_refusal:
                failure = ("could not archive the flow in" if checkout_has_flow(side.directory)
                           else "could not remove")
                warn(refusal_text("%s side checkout %s: %s - left as it stands"
                                  % (failure, path, archive_refusal.reason),
                                  archive_refusal.details))
                removed = False
            if not removed:
                failed = True
                continue
            refused = git.branch_delete(branch)
            if refused is not None:
                warn("could not delete branch %s: %s" % (branch, git_reason(refused.stderr)))
                failed = True
                continue
            stdout_write("deleted branch %s\n" % branch)
    return 1 if failed else 0


def _archive_main_in_place(main: BoundCheckout, root: str, clock: Callable[[], float]) -> bool:
    """The sweep's step for the main checkout <main>'s finished flow:
    archived in place, its branch left checked out, each noted; a refused
    archive warned of with its full message. Whether it was archived."""
    try:
        shown = archive_flow(main, root, clock, home=main.directory)
    except ArchiveRefused as refused:
        warn("could not archive the main checkout's flow: " + refused.message)
        return False
    stdout_write(shown + "\n")
    stdout_write("archived the main checkout's flow in place - %s is still checked out\n"
                 % (main.branch() or ""))
    return True


def finished_sweep(side_run: SideCheckoutRun, carrying_on: str = "",
                   reads: Optional[VerdictReads] = None) -> None:
    """The finished sweep as one step of another command: side_checkout_prune
    in a subshell, over the caller's <reads> where it holds them, its report
    on stderr, a failed one warned of as "the finished sweep failed -
    carrying on<carrying_on>" and never stopping the command it runs in."""
    with redirect_stdout(sys.stderr):
        swept = subshell(lambda: side_checkout_prune([], side_run, reads))
    if swept != 0:
        warn("the finished sweep failed - carrying on" + carrying_on)


# An add's record: `side-checkout add` writes one before it makes the worktree
# and holds its lock until the add ends, so a worktree left without the marker
# at the path of a record nobody holds is one a dead add left, for the next add
# of that name to finish.


def _add_record(git, slug: str) -> str:
    """The path of the add record of side checkout <slug>: an empty file of
    that name, in a folder of its own under the common git directory the git
    adapter <git> reads, which every checkout of the clone shares."""
    return "%s/side-checkout-adds/%s" % (clone_orchestrator_dir(git), slug)


class _SideAdd(NamedTuple):
    """One add of a side checkout, made or only looked at: <path>, where the
    side checkout goes; <record>, the path of its add record; and <issue>, the
    issue number its marker will record, or empty."""

    path: str
    record: str
    issue: str


def _side_add(git, main_root: str, slug: str, issue: str) -> _SideAdd:
    """The add of side checkout <slug> for issue <issue>, or for none when
    empty, in the main checkout at <main_root>, its add record's folder read
    through the git adapter <git>."""
    return _SideAdd("%s/%s" % (side_checkouts_dir(main_root), slug), _add_record(git, slug), issue)


def _add_record_take(add: _SideAdd, make: bool) -> Optional[LockTry]:
    """The add record of <add>, held by its lock, for the caller to close;
    made when absent and <make>, None when absent and not. Dies, leaving any
    record there, while a running add holds it, and naming the file when it
    cannot be written or locked."""
    try:
        if make:
            os.makedirs(os.path.dirname(add.record), exist_ok=True)
        tried = file_lock_try(add.record, make)
    except OSError:
        die("could not write %s - no side checkout was made" % add.record)
    if tried is None or tried.refused is None:
        return tried
    tried.file.close()
    if isinstance(tried.refused, BlockingIOError):
        die("another run is still adding side checkout %s - wait for it to end" % add.path)
    die("could not lock %s - no side checkout was made" % add.record)


def _add_record_drop(record: str) -> None:
    """Deletes the add record <record>, whose lock the caller holds; one that
    cannot be deleted is warned of, for the next add to find stale."""
    try:
        rm_f_or_raise(record)
    except OSError:
        warn("could not delete %s - the next add of this side checkout clears it" % record)


def _standing(worktrees: Sequence[Worktree], path: str) -> Optional[Worktree]:
    """The entry of the worktree list <worktrees> at <path>, where that
    worktree stands on disk; None where it does not, or there is none."""
    # Without its own .git file git would read the checkout around the folder.
    if not os.path.isfile(path + "/.git"):
        return None
    return next((worktree for worktree in worktrees if worktree.path == path), None)


class UnfinishedAdd(NamedTuple):
    """The worktree <side> a dead add left without its marker, and why add
    will not finish it, <untidy>: "" when its tree is clean, so add will."""

    side: BoundCheckout
    untidy: str


def unfinished_add(git, path: str, worktrees: Sequence[Worktree]) -> Optional[UnfinishedAdd]:
    """The unfinished add at <path>, where an add record nobody holds names
    it: a worktree that the git adapter <git>'s list <worktrees> holds there,
    standing on disk, on no branch and without the marker; None when what is
    there, if anything, is not one. The one check for an unfinished add that
    add would finish. It writes nothing."""
    worktree = _standing(worktrees, path)
    if worktree is None or worktree.branch is not None:
        return None
    side = BoundCheckout.at(git, path)
    if side_checkout_marker(side) is not None:
        return None
    status, unread = side.tree_status()
    return UnfinishedAdd(side, "it holds uncommitted changes or untracked files" if status
                         else unread)


def _clearing(path: str) -> str:
    """The commands that clear the worktree at <path>, forced twice since git
    may still hold its own lock on it."""
    return ("run git worktree remove --force --force %s to discard it, then add it again"
            % path)


def _unfinished_add_finish(main: BoundCheckout, left: UnfinishedAdd, add: _SideAdd) -> None:
    """Makes the unfinished add <left>, found at <add>'s path, a side checkout
    recording <add>'s issue, through the main checkout <main>, and deletes
    <add>'s add record, whose lock the caller holds. Dies where its tree is
    not clean or not readable, git will not unlock it or the marker cannot be
    written, the worktree and the record left as they stand."""
    path = left.side.root
    if left.untidy:
        die("the worktree an earlier add left at %s cannot be finished: %s - %s"
            % (path, left.untidy, _clearing(path)))
    gitdir = left.side.git_dir()
    # git locks a worktree while it makes one, and a killed git leaves it so.
    if gitdir is not None and os.path.exists(gitdir + "/locked"):
        refused = main.git.worktree_unlock(path)
        if refused is not None:
            die("could not unlock the worktree an earlier add left at %s: %s - run git worktree"
                " unlock %s, then add it again" % (path, git_reason(refused.stderr), path))
    if gitdir is None or not _marker_written(gitdir, add.issue):
        die("could not write the side-checkout marker in the worktree an earlier add left at %s"
            " - it was left as it stands, run the command again to finish it" % path)
    _add_record_drop(add.record)


def _path_refusal(path: str, worktrees: Optional[Sequence[Worktree]]) -> str:
    """Why no side checkout can be made at <path>, with no add record to
    read: something is there, or git's worktree list <worktrees> still holds
    it, compared as text, or is None, unreadable; "" when one can."""
    if os.path.exists(path):
        return "side checkout %s already exists" % path
    if worktrees is None:
        return CHECKOUTS_UNREADABLE
    if any(worktree.path == path for worktree in worktrees):
        return ("side checkout %s is gone from disk, but git still records a worktree there -"
                " run git worktree remove %s, or git worktree prune, then add it again"
                % (path, path))
    return ""


def _add_would_take(git, add: _SideAdd, worktrees: Sequence[Worktree]) -> bool:
    """Whether add would make or finish the side checkout of <add>, by what
    stands at its path now, the git adapter <git>'s worktree list <worktrees>
    and its add record, whose lock is held only for the look. The look does
    not read <add>'s issue. It asks what add asks (unfinished_add,
    _path_refusal), and writes and deletes nothing. No while a running add
    holds the record, or where its lock cannot be tried."""
    try:
        found = file_lock_try(add.record, make=False)
    except OSError:
        if os.path.lexists(add.record):
            return False
        # The records' folder is what cannot be read, which no other name
        # would get past: add dies naming it.
        found = None
    if found is None:
        return not _path_refusal(add.path, worktrees)
    with found.file:
        if found.refused is not None:
            return False
        left = unfinished_add(git, add.path, worktrees)
        if left is None:
            return not _path_refusal(add.path, worktrees)
        return not left.untidy


def _left_finished(main: BoundCheckout, add: _SideAdd) -> bool:
    """Whether the add record of <add> named an unfinished add at its path,
    now finished through the main checkout <main> (_unfinished_add_finish); a
    stale record is deleted."""
    found = _add_record_take(add, make=False)
    if found is None:
        return False
    with found.file:
        left = unfinished_add(main.git, add.path, worktree_list_or_die(main.git))
        if left is None:
            _add_record_drop(add.record)
            return False
        _unfinished_add_finish(main, left, add)
        return True


def _failed_add_dies(git, add: _SideAdd) -> NoReturn:
    """Dies of a `git worktree add` at <add>'s path that failed, git's error
    shown already. git can fail with the worktree made, as when a
    post-checkout hook fails: the message then says what comes next and
    <add>'s add record stays, as it does where the git adapter <git> cannot
    read the worktree list. With nothing made the record is deleted.

    A departure from bash: where git failed with the worktree already made,
    the message says so, and then either to run the command again or why the
    worktree cannot be finished and the command that clears it, where bash
    died `could not add side checkout <path>` alone whatever git had left.
    With nothing made, or a worktree list that cannot be read, the message is
    bash's."""
    failed = "could not add side checkout " + add.path
    worktrees = git.worktree_list()
    if worktrees is None:
        die(failed)
    made = _standing(worktrees, add.path)
    if made is None:
        _add_record_drop(add.record)
        die(failed)
    stopped = failed + ": git failed after making the worktree"
    left = unfinished_add(git, add.path, worktrees)
    untidy = "it is on branch %s" % made.branch if left is None else left.untidy
    if untidy:
        die("%s, and %s - %s" % (stopped, untidy, _clearing(add.path)))
    die(stopped + " - run the command again to finish it")


def _worktree_make(main: BoundCheckout, add: _SideAdd, base: str) -> None:
    """Makes the side checkout of <add>, at whose path nothing stands, at
    origin/<base>, recording <add>'s issue, through the main checkout <main>,
    and deletes <add>'s add record, whose lock the caller holds. A failed
    marker write takes the fresh worktree back out; where git refuses that,
    the worktree and the record stay.

    A departure from bash: a refused removal is told, the message giving git's
    reason and where the worktree still is, where bash ignored it and said the
    worktree was removed."""
    if git_failed(main.git.worktree_add_detached(add.path, "refs/remotes/origin/" + base)):
        _failed_add_dies(main.git, add)
    gitdir = BoundCheckout.at(main.git, add.path).git_dir()
    if gitdir is None or not _marker_written(gitdir, add.issue):
        # Never with force, so git can refuse, as over a file a post-checkout
        # hook left there.
        refused = main.git.worktree_remove(add.path)
        if refused is not None:
            die("could not write the side-checkout marker, and git would not remove the new"
                " worktree: %s - it is still at %s, run the command again for what comes next"
                % (git_reason(refused.stderr), add.path))
        _add_record_drop(add.record)
        die("could not write the side-checkout marker - removed %s again" % add.path)
    _add_record_drop(add.record)


def _fresh_add(main: BoundCheckout, add: _SideAdd, base: str) -> None:
    """Fetches <base> and makes the side checkout of <add> under its add
    record, through the main checkout <main>. The path is looked at again once
    the record is held, since another add of the name can have finished, or
    died, in between: one that died after making the worktree is finished
    here."""
    exclude_orch_dirs(main.git)
    if git_failed(main.git.fetch_branch(base)):
        die("could not fetch base branch %s from origin - no side checkout was made" % base)
    held = _add_record_take(add, make=True)
    with held.file:
        # A record this add just made says nothing of what was there before it.
        left = (None if held.made
                else unfinished_add(main.git, add.path, worktree_list_or_die(main.git)))
        if left is not None:
            _unfinished_add_finish(main, left, add)
            return
        refusal = _path_refusal(add.path, main.git.worktree_list())
        if refusal:
            _add_record_drop(add.record)
            die(refusal)
        _worktree_make(main, add, base)


def side_checkout_add(argv: Sequence[str], side_run: SideCheckoutRun) -> str:
    """`side-checkout add <slug> [--issue N]`: the finished sweep first, its
    report on stderr, a failed one warned of and never stopping add; then a worktree
    under the main checkout's side checkouts directory, on no branch
    at origin/<base>, the base branch in effect, freshly fetched - git refuses
    one branch in two worktrees, and the main checkout usually holds the base -
    carrying the ownership marker, with --issue's number written into it, so a
    session opened there picks up the quick implementation's issue. Prints the
    path, alone, on stdout, and gives it. After the sweep comes the name's
    add record: a running add's is refused, an unfinished add's worktree
    becomes the side checkout, nothing fetched, or is refused where its tree
    is not clean, and a stale one is deleted (_left_finished). Then, before
    anything is written or fetched, a path that exists on disk is refused, and
    so is one gone from disk that git's worktree list, read at the main
    checkout, still holds, compared as text: that stale record is never
    cleared, the refusal naming the commands that clear it. Dies there too when
    the list cannot be read. A bad command line or a failed fetch dies before
    any worktree or add record exists. The record is written just before the
    worktree is made and deleted once the marker is written (_fresh_add); a
    failed marker write takes the fresh worktree back out, and the record
    with it, unless git refuses to remove it, when both stay (_worktree_make),
    as both do when an unfinished add's marker cannot be written
    (_unfinished_add_finish).

    As the bash noun ran it, save the module docstring's five departures: the
    first, --issue's number written into the marker in canonical form; the
    second, its sweep leaving standing a flow checkout off its flow's branch;
    the third, a name git still records a worktree at refused; the fourth, how
    its sweep's merged-PR close reads the issues' states and a recorded PR; and
    the fifth, an unfinished add finished and a name another run is still adding
    refused.
    It has two of its own. A failed fetch of the base branch shows git's own
    error above add's refusal, where bash dropped it. And with no Repo that
    resolves, a sweep that must ask GitHub fails with the remedy and add goes
    on to make the side checkout, where bash's add died with the remedy and
    made nothing. The rest are stated at their owners: a git config that
    cannot be read, verdict_reads; a `git worktree add` that failed with the
    worktree made, _failed_add_dies; a fresh worktree git would not take back
    out, _worktree_make; and its sweep's, side_checkout_prune."""
    if not argv or not argv[0]:
        die(ADD_USAGE)
    slug, rest, issue = argv[0], list(argv[1:]), ""
    while rest:
        if rest[0] != "--issue":
            die("unknown side-checkout add flag: %s (want --issue)" % rest[0])
        issue = rest[1] if len(rest) > 1 else ""
        if not issue:
            die(ADD_USAGE)
        if not plain_number(issue):
            die("--issue wants a plain issue number, got: " + issue)
        issue = canonical_number(issue)
        rest = rest[2:]
    slug = normalize_slug(slug)
    git = side_run.git
    main_root = main_checkout_or_die(git)
    # The base is read before the sweep, so the sweep shares its one ask of
    # GitHub for the default branch, kept on the run's carrier, and its one
    # read of the base setting.
    reads = sweep_reads(side_run)
    base = reads.base()
    finished_sweep(side_run, " with add", reads)
    with _in_main_checkout(main_root):
        # The sweep may have removed the checkout the command ran in, so add
        # reads at the main checkout it stands in.
        main = BoundCheckout.at(git, main_root)
        add = _side_add(main.git, main_root, slug, issue)
        if not _left_finished(main, add):
            refusal = _path_refusal(add.path, main.git.worktree_list())
            if refusal:
                die(refusal)
            _fresh_add(main, add, base)
    stdout_write(add.path + "\n")
    return add.path


def _marker_written(gitdir: str, issue: str) -> bool:
    """Whether the ownership marker was written into the git folder
    <gitdir>: empty, or <issue> on a line of its own."""
    return file_write_atomic(os.path.join(gitdir, SIDE_CHECKOUT_MARKER), issue + "\n" if issue else "",
                             make_directory=False)


# --- the noun: orch.sh side-checkout <op> --------------------------------------

LIST_USAGE = "usage: orch.sh side-checkout list"
ISSUE_USAGE = "usage: orch.sh side-checkout issue"
REMOVE_USAGE = "usage: orch.sh side-checkout remove <slug>"
OPS = "add|list|remove|prune|issue"


def list_verb(argv: Sequence[str], git) -> int:
    """`side-checkout list`, as the bash noun ran it, save the module
    docstring's first departure, a marker's issue number printed in canonical
    form, 012 as 12: one line per side checkout - a worktree carrying the
    marker, and no other - in git's worktree order: <slug> <path>, what it
    holds, read from the scan's Checkout (checkout_holding), and
    " quick #<issue>" when its marker records a plain issue number, the issue
    read from the scan's Checkout too. Dies when the checkouts cannot be read."""
    if argv:
        die(LIST_USAGE)
    for checkout in checkouts_or_die(git):
        if checkout.kind != "side":
            continue
        stdout_write("%s %s %s%s\n" % (
            os.path.basename(checkout.path), checkout.path, checkout_holding(checkout),
            " quick #" + checkout.issue if checkout.issue is not None else ""))
    return 0


def issue_verb(argv: Sequence[str], git) -> int:
    """`side-checkout issue`, as the bash noun ran it, save the module
    docstring's first departure, the number printed in canonical form, 012 as
    12: prints the issue the side checkout holding the working directory
    (`pwd -P`) records in its marker (see add --issue). Exits 1, printing nothing,
    when that checkout is no side checkout - classified before the marker is
    read, so a ticket worktree carrying a copied marker is none - or its marker
    records no plain issue number; 2 on a usage error, so a caller never reads
    one as the other."""
    if argv:
        die(ISSUE_USAGE, 2)
    here = _here()
    if checkout_kind(git, here) != "side":
        return 1
    issue = side_checkout_marker_issue(BoundCheckout.at(git, here))
    if issue is None:
        return 1
    stdout_write(issue + "\n")
    return 0


def remove_verb(argv: Sequence[str], git, root: str, clock: Callable[[], float]) -> int:
    """`side-checkout remove <slug>`: removes side checkout <slug> by hand,
    never with force, through the main checkout. Every refusal runs before
    anything moves, in this order: the usage, an unknown slug (no worktree has
    <main-root>/.orchestrator/checkouts/<slug>, the slug normalised as add normalises it, as its top
    level), a worktree without the marker, uncommitted changes or untracked
    files, and ticket worktrees left inside it - that last refused by the
    teardown site, side_checkout_archive_and_remove, which guards every
    caller. Then any flow is archived into the main checkout, its directory
    shown from <root>, and the worktree is removed, the branch left in
    place; a refused teardown dies with the refusal's full message, removing
    nothing, and a failed removal dies with the archive standing.

    As the bash noun ran it, save departures stated at their owners: how
    untracked files are counted and a failed `git status` is worded,
    BoundCheckout.tree_status (orch/checkout.py); how a flow is archived,
    orch.archive's archive_flow; and how a refused removal is worded,
    side_checkout_remove_worktree. The refusal over ticket worktrees is none:
    bash's remove made it too, flow or no flow, and showed it, as any refused
    archive, whole."""
    if len(argv) != 1:
        die(REMOVE_USAGE)
    here = _here()
    slug = normalize_slug(argv[0])
    main_root = main_checkout_or_die(git)
    path = "%s/%s" % (side_checkouts_dir(main_root), slug)
    side = BoundCheckout.at(git, path)
    if side.git.toplevel() != path:
        die("no side checkout %s at %s" % (slug, path))
    if side_checkout_marker(side) is None:
        die("%s carries no side-checkout marker - it is not the plugin's to remove, so it is left"
            " alone" % path)
    side.require_clean("side checkout %s has uncommitted changes or untracked files -"
                       " commit or discard them first; it is never removed with force" % path)
    with archive_refusal_dies():
        side_checkout_archive_and_remove(BoundCheckout.at(git, main_root), side, here, "die",
                                         root, clock)
    return 0


def run(argv: List[str], context: RunContext, gh=None,
        clock: Callable[[], float] = time.time) -> int:
    """`orch.sh side-checkout <op>` in the run's context <context>, an
    archive stamped by <clock>. Only add and prune reach GitHub, through the
    gh adapter <gh>, else one made for this run's repo."""
    root, git, env = context.root, context.git, context.env
    op, rest = (argv[0], argv[1:]) if argv else ("", [])
    if op == "add":
        side_checkout_add(rest, SideCheckoutRun.of(gh, git, env, root, clock))
        return 0
    if op == "list":
        return list_verb(rest, git)
    if op == "remove":
        return remove_verb(rest, git, root, clock)
    if op == "prune":
        return side_checkout_prune(rest, SideCheckoutRun.of(gh, git, env, root, clock))
    if op == "issue":
        return issue_verb(rest, git)
    die("unknown side-checkout op: %s (want %s)" % (op or "<none>", OPS))
