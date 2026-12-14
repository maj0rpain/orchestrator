"""orch.sh side-checkout (ADR-0037): add, list, remove, prune and issue, and
the side-checkout concept as the checkout scan and the other nouns need it -
the ownership marker that makes a worktree a side checkout, where a flow is
archived, the archive itself, the side checkout's teardown (archived first,
then removed), and the finished check, the sweep's own, that doctor reports a
side checkout left standing by.
The autopilot noun reaches add, with the name a picked-up issue's side checkout
is made under, the finished sweep (prune), whose merged-PR close calls the pr
module's close_missed_finish in-process, and the side checkout an issue's
marker records. A side checkout is a worktree the plugin makes under the main
checkout's .orchestrator/checkouts/; the marker in the worktree's own git
folder - which git deletes with the worktree - is what makes it one, never a
flow's state file, since a hand-made worktree can hold a flow too.
The verbs run as the bash noun ran them, save one departure: an issue number
is read in canonical form (canonical_number), so `add --issue 012` writes 12
into the marker, `list` and `issue` print a marker an older version wrote as
012 as 12, and the side checkout for issue 12 is found by a 012 marker, where
bash kept each as written.
"""
from __future__ import annotations

import errno
import functools
import os
import shutil
import sys
import time
from contextlib import contextmanager, redirect_stdout
from typing import (Callable, Iterator, List, Mapping, NamedTuple, Optional, Sequence,
                    Tuple)

from orch.base import LookupAdapters, base_in_effect, base_of_record, default_branch
from orch.branch_record import BranchRecords, branch_issue_of, branch_records
from orch.checkout import (SIDE_CHECKOUT_MARKER, Checkout, checkout_branch, checkout_has_flow,
                           checkout_holding, checkout_kind, checkouts, checkouts_or_die,
                           main_checkout_or_die, refuse_ticket_worktrees, side_checkout_marked,
                           side_checkout_marker)
from orch.common import (ORCH_DIR_NAME, canonical_number, capture, die, dir_stamp, err_line,
                         file_write_atomic, first_line, mkdir_p_or_die, plain_number, read_text,
                         state_word, stdout_write, subshell, warn)
from orch.flow_state import flow_state_file, flow_state_get_many, recorded_number
from orch.gh import GhFailed, Unparsed, adapter_of, gh_reason
from orch.git import Git, git_failed
from orch.git_helpers import exclude_orch_dirs, require_clean_tree, tree_status
from orch.repo import RepoPin
from orch.slug import normalize_slug
from orch.trust import trust_filter_prs

# SIDE_CHECKOUT_MARKER, side_checkout_marked and side_checkout_marker are
# defined in orch.checkout and re-exported here so checkout_classify does not
# import this module.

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


def side_checkout_marker_issue(git, path: str) -> Optional[str]:
    """The issue the ownership marker of the worktree at <path> records, in
    canonical form, so a marker an older version wrote zero-padded still
    names the issue GitHub numbers; None when it carries no marker, or
    the marker's content - the whole file, trailing newlines dropped, judged
    as one value - is no plain issue number (a marker of more than one line
    or holding a NUL byte included). For a readable git pointer it starts no
    git process."""
    marker = side_checkout_marker(git, path)
    if marker is None:
        return None
    value = read_text(marker)
    if value is None:
        return None
    return canonical_number(value) if plain_number(value) else None


def side_checkouts_dir(main_root: str) -> str:
    """Where the side checkouts of the main checkout at <main_root> live."""
    return "%s/%s/checkouts" % (main_root, ORCH_DIR_NAME)


def side_checkout_for_issue(git, issue: str) -> Optional[str]:
    """The path of the side checkout whose marker records <issue>, read
    through the git adapter <git>'s checkout scan, as bash
    side_checkout_for_issue found it; None when there is none, the scan failing
    included."""
    found = checkouts(git)
    for checkout in found or ():
        if checkout.kind == "side" and side_checkout_marker_issue(git, checkout.path) == issue:
            return checkout.path
    return None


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


def side_checkout_free_slug(main_root: str, title: str, issue: str) -> str:
    """The name the side checkout for issue <issue>, titled <title>, is made
    under in the main checkout at <main_root> - bash
    autopilot_pickup_side_add's: its short slug, else <slug>-<issue>, else
    <slug>-<issue>-2, -3 and so on, the first with no entry of that name in
    the side checkouts directory, a plain file counting as a clash."""
    directory = side_checkouts_dir(main_root)
    slug = short_slug(title)
    if not os.path.exists(os.path.join(directory, slug)):
        return slug
    stem = slug = "%s-%s" % (slug, issue)
    n = 1
    while os.path.exists(os.path.join(directory, slug)):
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
    judged it: at done, and its recorded PR merged into its own base branch
    (the default branch <default> names where the flow recorded none),
    GitHub read through the gh adapter <gh>. With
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
        pr_state, _ = gh.pr_state_draft(recorded_number(pr))
        if pr_state != "MERGED":
            reason = "PR #%s is %s" % (pr, state_word(pr_state))
            return Verdict(NOT_FINISHED, reason), branch, []
        head, _, merged_base = gh.pr_refs(recorded_number(pr))
    except GhFailed as failed:
        return Verdict(UNREAD, "could not read GitHub: " + gh_reason(failed.stderr)), branch, []
    if merged_base != base:
        reason = "PR #%s merged into %s, not %s" % (pr, merged_base, base)
        return Verdict(NOT_FINISHED, reason), branch, []
    return Verdict(FINISHED, ""), branch, [(pr, head)]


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


def verdict_reads(git, default: Callable[[], str]) -> VerdictReads:
    """One sweep's VerdictReads through the git adapter <git>, <default>
    answering the default branch: the one place the base memo is made."""
    return VerdictReads(default, functools.cache(lambda: base_in_effect(git, default)),
                        functools.cache(lambda: branch_records(git)))


def side_checkout_finished(gh, git, checkout: Checkout, reads: VerdictReads) -> Verdict:
    """Whether the side checkout <checkout>, as the checkout scan found it, is
    finished, as bash side_checkout_finished judged it - the sweep's own test
    and the glossary's **Finished**: the verdict side_checkout_verdict gives,
    without its branch."""
    return side_checkout_verdict(gh, git, checkout, reads)[0]


def side_checkout_verdict(gh, git, checkout: Checkout, reads: VerdictReads
                          ) -> Tuple[Verdict, str]:
    """Whether the side checkout <checkout>, as the checkout scan found it,
    is finished, and the branch the sweep deletes when it is - "" where none
    was read: a clean tree, and either a finished flow (finished_flow, its
    recorded branch), or no flow and a PR merged from the branch the scan
    read for it into the base branch recorded for it (base_of_record over
    <reads>' records, else <reads>' base in effect) - and the branch's tip
    held by a merged PR (tip_covered), so the sweep's branch -D never drops
    a commit. Read through the gh adapter <gh> and the git adapter <git>. A
    git status that cannot run is unread, as an unreadable GitHub is, so
    nothing is removed on a tree that could not be read."""
    path = checkout.path
    status, why = tree_status(git, path)
    if status is None:
        return Verdict(UNREAD, why), ""
    if status:
        return Verdict(NOT_FINISHED, "uncommitted changes or untracked files"), ""
    if checkout.flow:
        verdict, branch, merged = finished_flow(gh, flow_state_file(path), reads.default)
        if verdict.code != FINISHED:
            return verdict, branch
        return tip_covered(git, branch, merged), branch
    branch = checkout.branch
    if branch is None:
        return Verdict(NOT_FINISHED, "no branch"), ""
    base = base_of_record(reads.records().of(branch), reads.base)
    try:
        listed = gh.prs_merged(branch, base)
    except Unparsed:
        return Verdict(UNREAD, "could not read GitHub: the merged PRs from %s into %s"
                       % (branch, base)), branch
    except GhFailed as failed:
        return Verdict(UNREAD, "could not read GitHub: " + gh_reason(failed.stderr)), branch
    prs = trust_filter_prs(branch, listed)
    if not prs:
        return Verdict(NOT_FINISHED, "no merged PR from %s into %s" % (branch, base)), branch
    return tip_covered(git, branch, [(str(pr.number), pr.head_oid) for pr in prs]), branch


def archive_root(git, root: str) -> Optional[str]:
    """The checkout whose .orchestrator/archive/ receives the flow in the
    checkout at <root> - the one computation of the rule. A side checkout's
    flow goes to the main checkout's archive; any other checkout, a ticket
    or hand-made worktree included, archives in place. None when the
    checkouts cannot be read, or <root> is a side checkout and the main
    checkout cannot be read - never archiving a side checkout's flow in
    place."""
    kind = checkout_kind(git, root)
    if kind is None:
        return None
    return git.main_checkout() if kind == "side" else root


def side_checkout_refuse_ticket_worktrees(git, root: str) -> None:
    """Refuses while ticket worktrees are left under the checkout at <root>,
    the one reason this module gives."""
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


def archive_flow(git, root: str, home: str, here_root: str,
                 clock: Callable[[], float] = time.time) -> str:
    """Moves the flow in the checkout at <root> into a directory of its own
    under <home>'s .orchestrator/archive/, named <stamp>-<slug> for
    <clock>'s stamp and the flow's slug - or, when that name is already
    taken, <stamp>-<slug>-2, then -3 and so on (see _make_archive_dir) - and
    gives the directory made, relative to <here_root>, the checkout the
    command runs in, when inside it, else in full. <home> is
    the caller's: a side checkout's flow goes to the main checkout's
    archive; any other checkout archives in place (see archive_root).

    Refuses while ticket worktrees are left under <root>. A failed
    archive-directory creation or move dies naming the path. state.json
    moves last, so a move failing partway leaves the flow recognisable where
    it stands - the entries already moved stay in the new archive directory,
    the rest in place, the message naming both - and a rerun archives what
    is left into a fresh directory. There is no rollback."""
    orch = os.path.join(root, ORCH_DIR_NAME)
    state_file = flow_state_file(root)
    side_checkout_refuse_ticket_worktrees(git, root)
    # A state.json that is not exactly one JSON object still archives - abort
    # is the remedy for it - under a slug standing in for the one it cannot
    # give.
    state = flow_state_get_many(state_file, ("slug",))
    slug = state["slug"] if state is not None else "unreadable"
    dest = _make_archive_dir(
        os.path.join(home, ORCH_DIR_NAME, "archive", dir_stamp(clock) + "-" + slug))
    try:
        names = sorted(name for name in os.listdir(orch) if not name.startswith("."))
    except OSError:
        names = []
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


def side_checkout_close_note(path: str, here: str) -> None:
    """Tells the human to close the session when the command ran in <here>,
    inside <path>, a worktree just removed: the session's working directory
    is gone."""
    if (here + "/").startswith(path + "/"):
        stdout_write("This session's working directory was that side checkout, and it is gone"
                     " - close this session.\n")


def side_checkout_remove_worktree(git, path: str, main_root: str, here: str,
                                  policy: str) -> bool:
    """Removes the side checkout at <path>, through the main checkout at
    <main_root>, never with force - the one site of a side checkout's
    teardown and of its refusal message. Then notes the removal and, when
    <here> (the directory the command ran in, read before the removal) was
    inside <path>, tells the human to close the session. A refusal, naming
    the first line of git's stderr, dies under the `die` <policy>; under
    `warn` it warns and gives False."""
    refused = git.worktree_remove(main_root, path)
    if refused is not None:
        reason = refused.stderr.split("\n", 1)[0]
        message = ("could not remove side checkout %s: %s - left as it stands. Commit or"
                   " discard its changes, then run orch.sh side-checkout remove %s."
                   % (path, reason, os.path.basename(path)))
        if policy == "die":
            die(message)
        warn(message)
        return False
    stdout_write("removed side checkout " + path + "\n")
    side_checkout_close_note(path, here)
    return True


def side_checkout_archive_and_remove(git, path: str, main_root: str, here: str, policy: str,
                                     here_root: str, clock: Callable[[], float] = time.time
                                     ) -> Tuple[int, str]:
    """The one site of ADR-0037's order: the flow in the side checkout at
    <path>, if any, is archived into the main checkout at <main_root> first
    (archive_flow, its directory shown from <here_root>), and only then is
    the worktree removed (see side_checkout_remove_worktree for <here> and
    <policy>). A side checkout with ticket worktrees left under it is never
    torn down: archive_flow refuses them when it holds a flow, and this site
    refuses them, before anything moves, when it holds none. Gives (status,
    archive output): 0 removed, 1 removal refused under `warn`, 2 refused
    with nothing removed, the worktree standing whatever the policy - the
    archive failed (partway, the entries it moved stay archived; see
    archive_flow), or ticket worktrees are left under a checkout holding no
    flow, or the worktree list could not be read - the output then the
    refusal's error as printed. A made archive is noted."""
    if checkout_has_flow(path):
        archive_out, err, code = capture(
            lambda: archive_flow(git, path, main_root, here_root, clock))
    else:
        _, err, code = capture(lambda: side_checkout_refuse_ticket_worktrees(git, path))
        archive_out = ""
    if code != 0:
        return 2, err.rstrip("\n")
    if archive_out:
        stdout_write(archive_out + "\n")
    removed = side_checkout_remove_worktree(git, path, main_root, here, policy)
    return (0 if removed else 1), archive_out


def side_checkout_archive_and_remove_or_exit(git, path: str, main_root: str, here: str,
                                             policy: str, here_root: str,
                                             clock: Callable[[], float] = time.time) -> int:
    """The CLI callers' shape of side_checkout_archive_and_remove - a
    teardown refused with nothing removed relays its error through die,
    everything through its first `orch: ` dropped so it carries one prefix;
    otherwise its status (0 removed, 1 removal refused under `warn`)."""
    status, archive_out = side_checkout_archive_and_remove(
        git, path, main_root, here, policy, here_root, clock)
    if status == 2:
        head, found, rest = archive_out.partition("orch: ")
        die(rest if found else head)
    return status


# --- the finished sweep and add -------------------------------------------------
#
# The side-checkout verbs the autopilot noun reaches too: each takes the verb's
# own arguments and one SideCheckoutRun. Neither starts orch.sh.


class SideCheckoutRun(NamedTuple):
    """What the side-checkout verbs share on every call: the gh and git
    adapters, the environment, the root of the checkout the command runs in
    (an archive's directory is shown from it), the clock an archive is
    stamped by, and the directory the command runs in - None reads the
    working directory."""

    gh: object
    git: Git
    env: Mapping[str, str]
    root: str
    clock: Callable[[], float]
    here: Optional[str] = None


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


def _default_once(side_run: SideCheckoutRun) -> Tuple[SideCheckoutRun, VerdictReads]:
    """<side_run> with its gh asking GitHub for the default branch once
    (pr's DefaultOnce), and the VerdictReads verdict_reads builds on the
    default branch read through it, the lookup's adapters carrying it: the
    one memo of the default branch, with the base memo beside it, which a
    sweep, its merged-PR closes and add share."""
    from orch.pr import DefaultOnce

    once = DefaultOnce(lambda: side_run.gh)
    adapters = LookupAdapters(lambda: once, side_run.git, RepoPin(side_run.env, side_run.git))
    return side_run._replace(gh=once), verdict_reads(side_run.git,
                                                      lambda: default_branch(adapters).name)


def side_checkout_close_missed(side_run: SideCheckoutRun, path: str, branch: str) -> None:
    """The merged-PR backstop (#2477) for a checkout the sweep judged
    finished, run before it is archived or removed, as bash
    side_checkout_close_missed ran it. A flow's issue and PR are the ones its state
    records; a flow-less checkout's PR is the newest merged from <branch>
    and its issue the one a `quick/<issue>-` branch names - any other branch
    is skipped. Reads the issue's state through gh's state-and-labels read,
    and closes it, when open, through pr's close_missed_finish, in-process,
    at the run's clock's time. A failed read or close warns and never fails the
    sweep: a death in the close is the close's alone."""
    from orch.pr import close_missed_finish

    if checkout_has_flow(path):
        state = flow_state_get_many(flow_state_file(path), ("issue", "pr"))
        if state is None or not state["issue"] or not state["pr"]:
            return
        issue, pr = state["issue"], state["pr"]
    else:
        issue = branch_issue_of(branch) if branch.startswith("quick/") else None
        if issue is None:
            return
        pr = ""
    # A recorded issue that is no plain number (state set stores any value)
    # names no issue to read: skip it.
    if not plain_number(issue):
        return
    try:
        state_read, _ = side_run.gh.issue_state_labels(int(issue))
    except GhFailed as failed:
        warn("could not read issue #%s: %s - the merged-PR close skips it"
             % (issue, gh_reason(failed.stderr)))
        return
    if state_read != "OPEN":
        return
    subshell(lambda: close_missed_finish([issue, pr, branch], gh=side_run.gh, git=side_run.git,
                                         env=side_run.env, now=side_run.clock))


def side_checkout_prune(argv: Sequence[str], side_run: SideCheckoutRun,
                        reads: Optional[VerdictReads] = None) -> int:
    """`side-checkout prune`, the sweep behind /orchestrator:finish, as the
    bash noun ran it. Every verdict is read first, so a GitHub that
    cannot be read removes nothing at all. Then each finished side checkout,
    in git's order, has its merged-PR close run, its flow archived into the
    main checkout, its worktree removed - never with force - and its local
    branch deleted with -D, which -d would refuse for a squash merge; a
    failure is reported, that checkout left as it stands, and the sweep
    moves on - a side checkout with ticket worktrees left under it among
    them, refused at teardown whether or not it holds a flow, its ticket
    worktrees and branch kept. The main checkout's finished flow is archived in place, its
    branch left checked out. A hand-made worktree holding a flow is reported
    and left alone. Its status: 0, or 1 when any finished checkout failed;
    it dies when a verdict could not be read. <reads> are the clone-wide
    facts its verdicts share, a caller's that read some already - its gh
    then already the one _default_once made - else _default_once's own."""
    if argv:
        die(PRUNE_USAGE)
    git, root, clock = side_run.git, side_run.root, side_run.clock
    here = _here() if side_run.here is None else side_run.here
    walk = checkouts(git)
    if not walk:
        die("could not read the checkouts - nothing was removed")
    main_root = walk[0].path
    shared, reads = (side_run, reads) if reads is not None else _default_once(side_run)
    with _in_main_checkout(main_root):
        finished: List[Tuple[str, str]] = []
        unread = 0
        for checkout in walk:
            if checkout.kind == "main":
                if not checkout.flow:
                    continue
                verdict, branch, _ = finished_flow(shared.gh, flow_state_file(checkout.path),
                                                   reads.default)
            elif checkout.kind == "side":
                verdict, branch = side_checkout_verdict(shared.gh, git, checkout, reads)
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
        failed = False
        for path, branch in finished:
            side_checkout_close_missed(shared, path, branch)
            if path == main_root:
                failed = not _archive_main_in_place(git, main_root, root, clock) or failed
                continue
            status, archive_out = side_checkout_archive_and_remove(
                git, path, main_root, here, "warn", root, clock)
            if status == 2:
                failure = ("could not archive the flow in" if checkout_has_flow(path)
                           else "could not remove")
                warn("%s side checkout %s: %s - left as it stands"
                     % (failure, path, err_line(archive_out)))
            if status != 0:
                failed = True
                continue
            refused = git.branch_delete(branch)
            if refused is not None:
                warn("could not delete branch %s: %s" % (branch, first_line(refused.stderr)))
                failed = True
                continue
            stdout_write("deleted branch %s\n" % branch)
    return 1 if failed else 0


def _archive_main_in_place(git, main_root: str, root: str, clock: Callable[[], float]) -> bool:
    """The sweep's step for the main checkout's finished flow: archived in
    place, its branch left checked out, each noted; a failed archive warned
    of with one prefix. Whether it was archived."""
    shown, err, code = capture(lambda: archive_flow(git, main_root, main_root, root, clock))
    if code != 0:
        warn("could not archive the main checkout's flow: " + err_line(err))
        return False
    stdout_write(shown + "\n")
    stdout_write("archived the main checkout's flow in place - %s is still checked out\n"
                 % (checkout_branch(git, main_root) or ""))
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


def side_checkout_add(argv: Sequence[str], side_run: SideCheckoutRun) -> str:
    """`side-checkout add <slug> [--issue N]`, as the bash noun ran it: the
    finished sweep first, its report on stderr, a failed one warned of and
    never stopping add; then a worktree under the main checkout's side
    checkouts directory, on no branch at origin/<base>, the base branch in
    effect, freshly fetched - git refuses one branch in two worktrees, and
    the main checkout usually holds the base - carrying the ownership
    marker, with --issue's number written into it, so a session opened
    there picks up the quick implementation's issue. Prints the new path,
    alone, on stdout, and gives it. A bad command line or a failed fetch
    dies before any worktree exists; a failed marker write takes the fresh
    worktree back out."""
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
    # GitHub for the default branch and its one read of the base setting.
    shared, reads = _default_once(side_run)
    base = reads.base()
    finished_sweep(shared, " with add", reads)
    with _in_main_checkout(main_root):
        path = "%s/%s" % (side_checkouts_dir(main_root), slug)
        if os.path.exists(path):
            die("side checkout %s already exists" % path)
        exclude_orch_dirs(git)
        if git_failed(git.fetch_branch_at(main_root, base)):
            die("could not fetch base branch %s from origin - no side checkout was made" % base)
        if git_failed(git.worktree_add_detached_at(main_root, path,
                                                   "refs/remotes/origin/" + base)):
            die("could not add side checkout " + path)
        gitdir = git.absolute_git_dir_at(path)
        if gitdir is None or not _marker_written(gitdir, issue):
            # A freshly added worktree holds nothing of anyone's, so no force
            # is needed.
            git.worktree_remove(main_root, path)
            die("could not write the side-checkout marker - removed %s again" % path)
    stdout_write(path + "\n")
    return path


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
    """`side-checkout list`, as the bash noun ran it: one line per side
    checkout - a worktree carrying the marker, and no other - in git's
    worktree order: <slug> <path>, what it holds, read from the scan's
    Checkout (checkout_holding), and " quick #<issue>" when its marker
    records a plain issue number. Dies when the checkouts cannot be read."""
    if argv:
        die(LIST_USAGE)
    for checkout in checkouts_or_die(git):
        if checkout.kind != "side":
            continue
        issue = side_checkout_marker_issue(git, checkout.path)
        stdout_write("%s %s %s%s\n" % (
            os.path.basename(checkout.path), checkout.path, checkout_holding(checkout),
            " quick #" + issue if issue is not None else ""))
    return 0


def issue_verb(argv: Sequence[str], git) -> int:
    """`side-checkout issue`, as the bash noun ran it: prints the issue
    the side checkout holding the working directory (`pwd -P`) records in
    its marker (see add --issue). Exits 1, printing nothing, when that
    checkout is no side checkout - classified before the marker is read, so
    a ticket worktree carrying a copied marker is none - or its marker
    records no plain issue number; 2 on a usage error, so a caller never
    reads one as the other."""
    if argv:
        die(ISSUE_USAGE, 2)
    here = _here()
    if checkout_kind(git, here) != "side":
        return 1
    issue = side_checkout_marker_issue(git, here)
    if issue is None:
        return 1
    stdout_write(issue + "\n")
    return 0


def remove_verb(argv: Sequence[str], git, root: str, clock: Callable[[], float]) -> int:
    """`side-checkout remove <slug>`, as the bash noun ran it: removes
    side checkout <slug> by hand, never with force, through the main
    checkout. Every refusal runs before anything moves, in this order: the
    usage, an unknown slug (no worktree has <main-root>/.orchestrator/
    checkouts/<slug>, the slug normalised as add normalises it, as its top
    level), a worktree without the marker, uncommitted changes or untracked
    files, and ticket worktrees left inside it - that last refused by the
    teardown site, side_checkout_archive_and_remove, which guards every
    caller. Then any flow is archived into the main checkout, its directory
    shown from <root>, and the worktree is removed, the branch left in
    place; a refused teardown dies with its error, removing nothing, and a
    failed removal dies with the archive standing."""
    if len(argv) != 1:
        die(REMOVE_USAGE)
    here = _here()
    slug = normalize_slug(argv[0])
    main_root = main_checkout_or_die(git)
    path = "%s/%s" % (side_checkouts_dir(main_root), slug)
    if git.toplevel_at(path) != path:
        die("no side checkout %s at %s" % (slug, path))
    if side_checkout_marker(git, path) is None:
        die("%s carries no side-checkout marker - it is not the plugin's to remove, so it is left"
            " alone" % path)
    require_clean_tree(git, path, "side checkout %s has uncommitted changes or untracked files -"
                       " commit or discard them first; it is never removed with force" % path)
    return side_checkout_archive_and_remove_or_exit(git, path, main_root, here, "die", root,
                                                    clock)


def run(argv: List[str], root: str, gh=None, git=None,
        env: Optional[Mapping[str, str]] = None,
        clock: Callable[[], float] = time.time) -> int:
    """`orch.sh side-checkout <op>` in the checkout root <root> cli.main
    resolved: the real adapters and the process's environment unless a test
    hands in others, an archive stamped by <clock>. Only add and prune reach
    GitHub, through the gh adapter <gh>, else one made for this run's
    repo."""
    env = os.environ if env is None else env
    git = Git() if git is None else git
    op, rest = (argv[0], argv[1:]) if argv else ("", [])
    gh_of = adapter_of(gh, env, RepoPin(env, git))
    if op == "add":
        side_checkout_add(rest, SideCheckoutRun(gh_of(), git, env, root, clock))
        return 0
    if op == "list":
        return list_verb(rest, git)
    if op == "remove":
        return remove_verb(rest, git, root, clock)
    if op == "prune":
        return side_checkout_prune(rest, SideCheckoutRun(gh_of(), git, env, root, clock))
    if op == "issue":
        return issue_verb(rest, git)
    die("unknown side-checkout op: %s (want %s)" % (op or "<none>", OPS))
