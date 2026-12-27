"""The branch concept's module and the branch noun (ADR-0067), its one copy
since the noun converted and the bash branch module went: the flow's branch
name and its redo form, a merge batch's and a ticket branch's name, the discard rule's
own-branch proof and discard (as bash's discard_own_branch_work was, but for
its departures),
branch_retire, every arm of `branch retire <old> <new>`, the start-point
decision and the fork branch off and branch create share, branch create's
own discard-rule decision, its death on a fork that made no branch and the
record fields its restart completes, and
the noun's run: its dispatch over the six verbs and its create, off, busy,
base-sha, sync and retire verbs, each with the bash noun's usage line,
output, exit codes and `orch: ` messages, but for its departures from bash,
its bash body gone. Among those departures are how `branch sync` reads the
working tree, which BoundCheckout.tree_status's docstring (orch/checkout.py)
states, and how a failed `git status` is worded in create, off and busy, which
git_reason's (orch/git.py) states. A branch's
record - its base, base SHA, PR, retirement, ticket parent and the tips its
last base sync's push replaced and pushed, and the branch kinds read off it -
is the Branch record module's, which alone spells those keys; the verbs read
and write it there.
"""
from __future__ import annotations

import os
from enum import Enum
from typing import Dict, List, Mapping, NamedTuple, NoReturn, Optional, Set

from orch.base import CheckoutRun, LookupAdapters, base_branch_into, base_of_record
from orch.branch_record import branch_record, branch_record_key, branch_record_set
from orch.checkout import (BUSY_SIGNALS, BoundCheckout, checkout_busy, discard_flow_branch_work,
                           refuse_busy_checkout, require_flow_branch)
from orch.common import die, stdout_write
from orch.flow_state import (flow_base_fallback_into, flow_state_file, require_state_read,
                             require_value, state_write_many, state_write_many_try)
from orch.git import (GitFailure, exit_on_failure, git_failed, git_push_reason,
                      git_push_unanswered)
from orch.git_helpers import config_value_or_die

TYPE_CHECKING = False
if TYPE_CHECKING:
    from orch.cli import RunContext


def branch_name_flow(issue: str, slug: str) -> str:
    """The flow's branch name for <issue> and <slug>: the one place the
    `orch/<issue>-<slug>` format lives."""
    return "orch/%s-%s" % (issue, slug)


# What the name of a merge batch's branch starts with, its base following: a
# name no flow uses.
BATCH_BRANCH_PREFIX = "orch-batch/"


def branch_name_batch(base: str) -> str:
    """The name of the branch of a merge batch of the branch <base>."""
    return BATCH_BRANCH_PREFIX + base


def branch_name_redo(issue: str, slug: str, redo_count: str) -> str:
    """The flow's branch name with <redo_count>'s redo suffix: the name a
    redo's branch retire gives the branch it retires."""
    return "%s-redo-%s" % (branch_name_flow(issue, slug), redo_count)


def branch_name_ticket(parent: str, n: str) -> str:
    """Ticket <n>'s ticket branch, forked from <parent>: `<parent>--t<n>`."""
    return "%s--t%s" % (parent, n)


def discard_own_branch_work(checkout: BoundCheckout, env: Mapping[str, str], who: str,
                            branch: str, recorded: str, active: bool) -> None:
    """The discard rule's prelude and the discard in one, as bash's
    discard_own_branch_work was but for its departures, among them the
    wording of a failed `git status`, which git_reason's docstring
    (orch/git.py) states, its bash copy gone: proves <branch> is the
    caller's own, its record read through the handle's adapter, then runs
    the flow-branch discard in the checkout <checkout>, <env> telling an
    autopilot session.
    <recorded> is the flow's recorded branch (empty for none) and <active>
    whether a flow is active, both from the caller's one read of flow state;
    this reads none.
    Own is the branch the flow records, in any phase; else, with an active
    flow, the flow-branch proof dies on it; with none, a `quick` branch."""
    if recorded != branch:
        if active:
            require_flow_branch(who, branch, recorded)
        elif branch_record(checkout.git, branch).kind != "quick":
            die("%s: no active flow, and %s is not a quick implementation's branch - nothing"
                " was discarded" % (who, branch))
    discard_flow_branch_work(checkout, env)


def branch_retire(git, old: str, new: str) -> None:
    """`branch retire <old> <new>`: renames local branch <old> to <new>,
    moves it on origin when it is there, records <new>'s retirement key and
    prints <new>. A rename git refuses
    ends the run with git's own status and stderr, as bash's `set -e` did."""
    rerun = "rerun orch.sh branch retire %s %s" % (old, new)
    old_ok, new_ok = git.branch_exists(old), git.branch_exists(new)
    if old_ok and new_ok:
        die("branch %s already exists" % new)
    if not old_ok and not new_ok:
        die("branch %s does not exist" % old)
    # Origin's own answer for <old>, in both arms, decides the remote steps:
    # what <old> tracks does not say it, as a branch tracking its base or one
    # pushed without -u shows (#5076). Not answered - guess neither way and
    # die before any rename, so a rerun can ask again.
    on_origin = git.origin_has_branch(old)
    if on_origin is None:
        die("could not reach origin to check whether %s is still there - nothing was"
            " changed; %s" % (old, rerun))
    # <old> gone and <new> there: a previous call renamed locally (issue #63),
    # or a retire completed; origin's answer above tells which remote steps
    # remain. This call makes no rename then, so it never rolls one back.
    resumed = not old_ok
    if not resumed:
        exit_on_failure(git.branch_rename(old, new))
    # A leftover remote ref under the old name is exactly what the next
    # implement attempt will reuse, and its plain push is not a force-push -
    # so the old ref's delete is not optional, and both failures die.
    if on_origin:
        push_failure = git.push_set_upstream("origin", "refs/heads/%s:refs/heads/%s" % (new, new))
        if push_failure is not None:
            # The fresh arm's rename is local-only and free to undo, which
            # keeps <old> a branch a retry can find; the resume arm made none.
            # An undo git refuses ends the run as bash's `set -e` did, before
            # the line below.
            if not resumed:
                exit_on_failure(git.branch_rename(new, old))
            die("could not push %s to origin: %s" % (new, git_push_reason(push_failure.stderr)))
        delete_failure = git.remote_delete("origin", "refs/heads/" + old)
        if delete_failure is not None:
            why = git_push_reason(delete_failure.stderr)
            # Answered no - a previous call's delete already landed: carry
            # on. Still there - die. Not answered - die unrecorded, so a
            # rerun takes the resume arm and asks again.
            has = git.origin_has_branch(old)
            if has:
                die("could not delete origin/%s: %s" % (old, why))
            if has is None:
                die("could not confirm origin/%s is gone: could not ask origin whether it is"
                    " still there after its delete failed (%s); %s is pushed but its"
                    " retirement is not recorded; %s" % (old, why, new, rerun))
    # Bash let the record's write print git's own refusal, ahead of its line.
    if git_failed(branch_record_set(git, new, retired=True)):
        die("could not record %s - %s is retired; %s to record it"
            % (branch_record_key(new, "retired"), new, rerun))
    stdout_write(new + "\n")


# The remedy for a base origin says is gone, when the caller names none:
# only a flow has a base it can correct.
GONE_BASE_REMEDY = "start again on another base branch"


def new_branch_start(git, name: str, base: str, remedy: str = GONE_BASE_REMEDY) -> str:
    """The start point branch <name> forks from off base branch <base>,
    shared by branch off and branch create, run before
    anything is written so a refusal leaves the checkout as it was: origin's
    refs/remotes/origin/<base> after a fetch that worked; when origin could
    not be asked, that remote-tracking ref if it exists, else the local
    refs/heads/<base>. Every ref is named in full, so a branch or tag called
    <name> or origin/<base> never captures the name check or the start point
    (#1331, #2337). Dies when <name> is taken, when origin answers that
    <base> is gone (naming <remedy>), or when the fetch failed while origin
    has <base>."""
    if git.branch_exists(name):
        die("branch %s already exists" % name)
    tracking = "refs/remotes/origin/" + base
    # A failed fetch prints none of git's stderr: it is handled below, by
    # asking origin, so it must not read as an error.
    if git.fetch_branch(base) is None:
        return tracking
    # Only an origin that could not be asked earns the local fallback: one
    # that answered "no such branch" means the base is gone, and forking from
    # a stale local copy of it would build on work nobody will merge; one
    # that has the base but failed the fetch could leave a stale ref.
    has = git.origin_has_branch(base)
    if has is False:
        die("base branch %s does not exist on origin - push it, or %s" % (base, remedy))
    if has:
        die("could not fetch %s from origin" % base)
    return tracking if git.ref_exists(tracking) else "refs/heads/" + base


def fork_new_branch(git, name: str, start: str) -> Optional[str]:
    """Checks out new branch <name> at exactly <start>, the start point
    new_branch_start decided, with no fallback of its own and no upstream
    (#1152): the base is recorded in the branch's own config, and pr publish
    sets the real upstream on the first push. None when it did, else the
    message to die with, holding git's refusal."""
    failed = git.checkout_new_branch(name, start)
    if failed is None:
        return None
    return "could not create %s from %s: %s" % (name, start, failed.stderr)


# The six verbs, as the unknown-op refusal lists them.
OPS = "create|off|busy|base-sha|sync|retire"


def run(argv: List[str], context: RunContext, gh=None, pin=None) -> int:
    """`orch.sh branch <op>` in <context>: the real gh adapter and a repo pin
    on the context's adapter unless a test hands in others."""
    op, rest = (argv[0], argv[1:]) if argv else ("", [])
    cmd = CheckoutRun.of(context, gh, pin)
    if op == "busy":
        return busy_verb(rest, cmd)
    if op == "base-sha":
        return base_sha_verb(rest, cmd)
    if op == "retire":
        if len(rest) != 2:
            die("usage: orch.sh branch retire <old> <new>")
        branch_retire(cmd.git, rest[0], rest[1])
        return 0
    if op == "off":
        return off_verb(rest, cmd)
    if op == "sync":
        return sync_verb(rest, cmd)
    if op == "create":
        return create_verb(rest, cmd)
    die("unknown branch op: %s (want %s)" % (op or "<none>", OPS))


# The remedy a flow's create names for a base origin says is gone: a flow
# can correct the base it records.
FLOW_GONE_BASE_REMEDY = "point this flow at another base: orch.sh base set <branch> --flow"


def discard_create_work(checkout: BoundCheckout, env: Mapping[str, str], name: str) -> None:
    """The discard rule's decision for both branch create paths, <name>
    being the flow's branch, in the checkout <checkout>: on the flow's own
    branch, or a detached HEAD with no rebase in progress, it applies
    discard_flow_branch_work. On any other branch -
    foreign, or plugin-made but not the flow's, a rebase in progress naming
    the branch it rebases - it discards nothing: with no work to discard it
    returns, so the caller goes on, and with any - a stopped `git am` that
    left the tree clean included - it dies, exit 1, naming that branch."""
    branch = checkout.branch_or_rebasing()
    if branch is None or branch == name:
        discard_flow_branch_work(checkout, env)
        return
    if checkout.work_to_discard().any:
        die("branch create: the current branch %s is not the flow's branch %s - nothing was"
            " discarded" % (branch, name))


def missing_record_fields(git, name: str, state: Mapping[str, str],
                          adapters: LookupAdapters) -> Dict[str, str]:
    """The fields of the flow's branch <name>'s record a restarted branch
    create writes, each one the record lacks, from the flow state <state>:
    the base, through the flow base fallback (read through <adapters>, the
    default branch looked up only then); the base SHA, where state's
    base_sha is not empty. None of a field the record holds, so a whole
    record gives none and a base SHA a base sync moved stays as it is."""
    record = branch_record(git, name)
    fields = {}
    if record.base is None:
        fields["base"] = flow_base_fallback_into(state["base"], adapters)
    if record.base_sha is None and state["base_sha"]:
        fields["base_sha"] = state["base_sha"]
    return fields


def die_unforked(state_file: str, found: Mapping[str, str], name: str,
                 refusal: str) -> NoReturn:
    """Dies with <refusal>, the message of a fork of <name> that made no
    branch, once the state file at <state_file> records the branch and base
    SHA of <found>, the run's entry read, again - an empty one as null, as
    init and a redo store it. A write that fails is named after <refusal>,
    in the one message."""
    put_back = {key: found[key] or None for key in ("branch", "base_sha")}
    if not state_write_many_try(state_file, put_back):
        die("%s\ncould not put %s back in %s - it records %s, which was not made; rerun orch.sh"
            " branch create" % (refusal.rstrip("\n"), ", ".join(put_back), state_file, name))
    die(refusal)


def create_verb(argv: List[str], cmd: CheckoutRun) -> int:
    """`branch create`: the flow's branch orch/<issue>-<slug>, named from
    the flow state of the checkout at cmd.checkout.directory. A restarted implement phase
    finds it already made - state.branch records it and it exists locally -
    and, after the discard rule's decision, it is checked out if not
    current, with no busy refusal; then the branch's record is completed -
    only the fields it lacks written from flow state (missing_record_fields),
    so a record a failed or killed first run left missing or half-written is
    whole, and base_sha and the branch's recorded base and base SHA stay as
    they are (ADR-0054) - and the name printed. A refused write ends the run
    as _exit_unrecorded does, no name printed. Otherwise, in this
    order: the busy refusal, exit 3, on the branch signal only - the flow
    mid-pipeline is its own; the start point off the flow's base (through
    the flow base fallback, read through cmd.adapters);
    the discard rule's decision; state's branch and base_sha, the commit the
    start point resolves to (empty for none), in one write; the fork; the
    base and base SHA in the branch's git config, where branch sync and
    branch base-sha find them once the flow is gone; the name printed. State
    is written before the fork, so a run stopped between any two steps is
    completed by its rerun: a branch already made is known as the flow's own.
    A fork that fails with no branch made puts state's two values back as
    the run found them (die_unforked); one that fails with the branch made
    keeps the new ones. A refusal before the state write writes and discards
    nothing, except the discard's own over paths git clean left: it writes
    nothing, but comes after the rest is discarded.
    The state refusals come before the usage check, as bash's did."""
    git, env = cmd.git, cmd.env
    state_file = flow_state_file(cmd.checkout.directory)
    state = require_state_read(state_file, env, ("slug", "issue", "branch", "base", "base_sha"),
                               1)
    if argv:
        die("usage: orch.sh branch create")
    require_value("issue", state["issue"])
    name = branch_name_flow(state["issue"], state["slug"])
    if state["branch"] == name and git.branch_exists(name):
        discard_create_work(cmd.checkout, env, name)
        if cmd.checkout.branch() != name:
            if git_failed(git.checkout_existing_branch(name)):
                die("could not check out %s" % name)
        fields = missing_record_fields(git, name, state, cmd.adapters)
        _exit_unrecorded(branch_record_set(git, name, **fields))
        stdout_write(name + "\n")
        return 0
    refuse_busy_checkout(cmd.checkout, env, "branch")
    base = flow_base_fallback_into(state["base"], cmd.adapters)
    start = new_branch_start(git, name, base, FLOW_GONE_BASE_REMEDY)
    discard_create_work(cmd.checkout, env, name)
    sha = git.resolve_commit(start) or ""
    state_write_many(state_file, {"branch": name, "base_sha": sha})
    refusal = fork_new_branch(git, name, start)
    if refusal is not None:
        # git can fail with the branch already made, as when a post-checkout
        # hook fails: it is this run's, and stays recorded for the rerun.
        if git.branch_exists(name):
            die(refusal)
        die_unforked(state_file, state, name, refusal)
    _exit_unrecorded(branch_record_set(git, name, base=base, base_sha=sha))
    stdout_write(name + "\n")
    return 0


def off_verb(argv: List[str], cmd: CheckoutRun) -> int:
    """`branch off <name>`: a quick implementation keeps no state.json, so
    the caller names the branch. It refuses a busy checkout at cmd.checkout.directory,
    under cmd.env, with exit 3,
    every signal applying, before anything else, so it never moves another
    implementation's branch or carries its edits; then forks <name> from the
    base branch in effect (base_branch_into, through
    cmd.adapters), records that base and the base tip at
    branching as the branch's base SHA in its git config - where pr publish
    and its reviewers find them, even if the setting moves - and prints the
    name. A record git refuses ends the run as _exit_unrecorded does."""
    if len(argv) != 1:
        die("usage: orch.sh branch off <name>")
    name = argv[0]
    git = cmd.git
    refuse_busy_checkout(cmd.checkout, cmd.env, *BUSY_SIGNALS)
    base = base_branch_into(cmd.adapters)
    refusal = fork_new_branch(git, name, new_branch_start(git, name, base))
    if refusal is not None:
        die(refusal)
    _exit_unrecorded(branch_record_set(git, name, base=base,
                                       base_sha=git.resolve_commit("HEAD") or ""))
    stdout_write(name + "\n")
    return 0


def busy_verb(argv: List[str], cmd: CheckoutRun) -> int:
    """`branch busy`: whether the checkout at cmd.checkout.directory, under cmd.env, is a
    busy checkout, every signal applying - exit 3 with the one line naming
    what holds it on stdout, exit 0 printing nothing when it is free, exit
    1 on a usage error, a working tree that cannot be read, or a local git
    config that cannot be read (the branch signal's branch_record). Exit 3
    is used by no other failure, so a skill can branch on it."""
    if argv:
        die("usage: orch.sh branch busy")
    busy = checkout_busy(cmd.checkout, cmd.env, BUSY_SIGNALS)
    if busy is None:
        return 0
    stdout_write(busy[0] + "\n")
    return 3


def base_sha_verb(argv: List[str], cmd: CheckoutRun) -> int:
    """`branch base-sha`: the current branch's base SHA, as branch off,
    branch create or branch sync recorded it. A branch made before that was
    recorded falls back to the merge-base with the base it belongs to
    (base_of_record over that one read of its record, else the base in
    effect through cmd.adapters), preferring origin's copy of it to the
    local one. Only a
    fallback: a base merged in mid-branch moves the merge-base and silently
    shrinks the diff it bounds."""
    if argv:
        die("usage: orch.sh branch base-sha")
    git = cmd.git
    branch = cmd.checkout.branch_or_die()
    record = branch_record(git, branch)
    if record.base_sha:
        stdout_write(record.base_sha + "\n")
        return 0
    base = base_of_record(record, lambda: base_branch_into(cmd.adapters))
    ref = next((ref for ref in ("refs/remotes/origin/" + base, "refs/heads/" + base)
                if git.ref_exists(ref)), None)
    if ref is None:
        die("base branch %s of %s is neither on origin nor local - no base SHA to fall back to"
            % (base, branch))
    merge_base = git.merge_base("HEAD", ref)
    if merge_base is None:
        die("%s shares no history with base branch %s" % (branch, base))
    stdout_write(merge_base + "\n")
    return 0


def on_origin_base(git, sha: Optional[str], base: str) -> bool:
    """Whether the local origin/<base> resolves and <sha> is on it - its tip
    or an ancestor of it."""
    ref = "refs/remotes/origin/" + base
    return sha is not None and git.ref_exists(ref) and git.is_ancestor(sha, ref)


# How often one sync pushes again after taking in commits that reached the
# remote's copy of the branch while it ran.
PUSH_RETRIES = 3

# What a failure leaves, where the branch holds nothing to name, once --finish
# has recorded a resolved base merge and once a sync is pushing. The entry
# refusals that say the first say it of this run alone: they read nothing of
# what an earlier sync left. The last does not say whether anything is
# unpushed: a checkout only fast-forwarded holds nothing the remote's copy
# lacks.
NOTHING_SYNCED = "nothing was synced"
RESOLUTION_RECORDED = "the resolved merge and base SHA stand"
RECORDED = "the merges and base SHA are recorded"

# The exits of a sync that a caller tells apart: a conflict, its merge left in
# progress, and an origin it could not reach, which a rerun may.
SYNC_CONFLICT = 3
SYNC_UNREACHED = 4


class RemoteCopy(NamedTuple):
    """The remote's copy of <branch>: the branch as it stands on <remote>,
    its own configured remote."""

    remote: str
    branch: str

    @property
    def name(self) -> str:
        """What every message and printed line calls it."""
        return "%s/%s" % (self.remote, self.branch)

    @property
    def ref(self) -> str:
        """Its remote-tracking ref."""
        return "refs/remotes/" + self.name


class SyncTarget(NamedTuple):
    """What a sync of a checkout acts on: the <branch> it is on, that branch's
    <base>, and the state.json of the flow holding the branch (None when none
    does)."""

    branch: str
    base: str
    held_state: Optional[str]


class PushedTips(NamedTuple):
    """The tips of one push of a synced branch: the remote's tip it
    <replaced>, as last fetched, "" where the remote had no such branch, and
    the tip it <pushed>."""

    replaced: str
    pushed: str


class Merged(NamedTuple):
    """A sync up to its push: the base's <tip> it recorded, and the tip the
    remote's copy was last fetched at, <copy_tip>, "" for none."""

    tip: str
    copy_tip: str


class Synced(NamedTuple):
    """A finished sync: the base's <tip> it recorded, and the <tips> of the push
    it made, None where it had nothing to push."""

    tip: str
    tips: Optional[PushedTips]


class SyncStage(Enum):
    """How far a sync has got: the base SHA is not recorded yet, --finish has
    recorded a resolved base merge and not yet taken in what the remote's copy
    has new, or the sync is pushing, its retries included."""

    UNRECORDED = "unrecorded"
    RESOLUTION_RECORDED = "resolution recorded"
    PUSHING = "pushing"


class SyncProgress:
    """What one sync run has done so far, each fact set once it is true, from
    which _what_stands words a stop: the tips the remote's copy was <seen> at
    before the run's first fetch, whether the run <took_in> commits from that
    copy, the <stage> reached and, only while the copy is fetched again after
    a failed push, git's reason for that <failed_push>."""

    def __init__(self) -> None:
        self.seen: Set[str] = set()
        self.took_in = False
        self.stage = SyncStage.UNRECORDED
        self.failed_push: Optional[str] = None


class SyncStopped(Exception):
    """A sync step that cannot go on: the <reason>, the exit <code>, the
    <joint> between the reason and what stands, and the <remedy> that takes
    the rerun's place, None for the rerun. It never says what stands:
    base_sync, which alone catches it, does."""

    def __init__(self, reason: str, code: int = 1, joint: str = " - ",
                 remedy: Optional[str] = None) -> None:
        super().__init__(reason)
        self.reason = reason
        self.code = code
        self.joint = joint
        self.remedy = remedy


class BaseSync(NamedTuple):
    """One run of `branch sync`: the checkout it is run in, that checkout's
    <branch> and its <base>, the remote's <copy> of the branch (None when it
    tracks none), the state.json of the flow holding the branch (None when
    none does), whether --finish was given and the run's <progress>."""

    checkout: BoundCheckout
    branch: str
    base: str
    copy: Optional[RemoteCopy]
    held_state: Optional[str]
    finish: bool
    progress: SyncProgress

    @property
    def command(self) -> str:
        """The command this run is, as a message names it to rerun."""
        return "orch.sh branch sync" + (" --finish" if self.finish else "")


def sync_verb(argv: List[str], cmd: CheckoutRun) -> int:
    """`branch sync [--finish]`: a base sync of the current plugin-made
    branch - origin's tip of its base merged in, never a rebase, never the
    local base - its base SHA moved to that tip, and a push when it tracks
    its own name. A plain sync of such a branch first takes in the commits
    its remote's copy has and the checkout lacks, printing their number as
    soon as they are in. The branch is the one the flow of the checkout at
    cmd.checkout.directory holds, its base the flow's (through the flow base fallback, read through
    cmd.adapters), else one whose git config records a base. Just before each
    push with something to push, the tip pushed and the remote's tip it
    replaces are stored in the branch's git config; where they cannot be,
    nothing is pushed. Exit 3
    is a conflict with the remote's copy or the base, or a pending merge of
    either a failed sync left, the merge left in progress for a resolver, with
    only what was taken in before a base conflict moved. Exit 4 is an origin
    not reached, on a fetch or a push it did not answer, unless that push is
    found to have landed; a rerun pushes what was merged. A refusal before the
    first merge is exit 1 with nothing moved, a branch rewritten on its remote
    and a git config git cannot read among them (its upstream read through
    config_value_or_die before the merge). Two exits 1 come after something
    moved: a merge git could not start, what was taken in or recorded
    standing, and a push the remote refused or that failed for a reason of its
    own, the merges and base SHA standing, which a rerun retries. A push
    rejected because the remote's copy moved meanwhile is itself retried
    first; what stops a retry, and what stands then, is _push's.
    A failure past the entry refusals and before the base SHA is recorded says
    what stands: what this run took in from the remote's copy and the sync
    merges that copy lacks, an earlier call's included, "not pushed" where it
    lacks one; with none, the resolved merge under --finish, else that nothing
    was synced. A conflict, a git status that cannot run and a failed write of
    the base SHA do not say it.
    --finish goes on from a resolved merge: _finish_sync."""
    # bash's case on "$*": the arguments joined by spaces.
    joined = " ".join(argv)
    if joined not in ("", "--finish"):
        die("usage: orch.sh branch sync [--finish]")
    target = sync_target(cmd)
    synced = base_sync(cmd, target, finish=joined == "--finish")
    stdout_write("%s synced with origin/%s at %s\n" % (target.branch, target.base, synced.tip))
    return 0


def sync_target(cmd: CheckoutRun) -> SyncTarget:
    """What `branch sync` acts on in the checkout of <cmd>. Dies on a detached
    HEAD, an unreadable state.json, a branch the plugin did not make and one
    that is its own base."""
    git, env = cmd.git, cmd.env
    branch = cmd.checkout.branch_or_die(suffix=" - nothing was synced")
    state_file = flow_state_file(cmd.checkout.directory)
    state = {"branch": "", "base": ""}
    if os.path.isfile(state_file):
        state = require_state_read(state_file, env, ("branch", "base"), 1)
    held = state["branch"] == branch
    if held:
        base = flow_base_fallback_into(state["base"], cmd.adapters)
    else:
        record = branch_record(git, branch)
        if not record.records_base:
            die("%s is not a branch the plugin made: no flow here holds it and it records no"
                " base - nothing was synced" % branch)
        base = record.base or ""
    if branch == base:
        die("%s is its own base branch - nothing was synced" % branch)
    return SyncTarget(branch, base, state_file if held else None)


def base_sync(cmd: CheckoutRun, target: SyncTarget, finish: bool) -> Synced:
    """The sync of <target> in the checkout of <cmd>, as sync_verb documents
    it, with --finish where <finish>. Prints the taken-in lines; dies as the
    verb does. A step's SyncStopped is caught here alone, and dies saying what
    stands."""
    git, branch = cmd.git, target.branch
    # Read before anything moves, so a config git cannot read dies with
    # nothing merged, recorded or pushed.
    upstream = config_value_or_die(git, "branch.%s.merge" % branch)
    remote = config_value_or_die(git, "branch.%s.remote" % branch) or "origin"
    # Its own upstream only: a branch made before branch create and branch off
    # passed --no-track (#1152) may still track its base until its first push.
    copy = RemoteCopy(remote, branch) if upstream == "refs/heads/" + branch else None
    sync = BaseSync(cmd.checkout, branch, target.base, copy, target.held_state, finish,
                    SyncProgress())
    try:
        merged = _finish_sync(sync) if finish else _start_sync(sync)
        tips = None if copy is None else _push(sync, copy, merged.copy_tip)
    except SyncStopped as stop:
        die(stop.reason + stop.joint + _what_stands(sync, stop.remedy), stop.code)
    return Synced(merged.tip, tips)


def _push(sync: BaseSync, copy: RemoteCopy, copy_tip: str) -> Optional[PushedTips]:
    """Pushes the synced branch to <copy>, last fetched at <copy_tip>, never
    forced: the tips of the push that landed, None where there was nothing to
    push. While the push is rejected because <copy> moved, takes in what is
    new there and pushes again, up to PUSH_RETRIES times; the base is not
    fetched again. Exit 3 on a conflict with <copy>, the merge left in
    progress; exit 4 where the remote did not answer; every other failure is
    exit 1, what was merged and recorded standing. Raises SyncStopped where a
    step does and when the retries run out."""
    git = sync.checkout.git
    sync.progress.stage = SyncStage.PUSHING
    tips = _tips_stored(sync, copy_tip)
    new = _push_once(sync, copy)
    for _ in range(PUSH_RETRIES):
        if not new:
            return tips
        _require_clean(sync)
        _take_in(sync, copy, new)
        # Nothing is left to push only where the copy holds what the push
        # before sent: that push landed, unanswered, and its tips stand.
        tips = _tips_stored(sync, _tip_of(git, copy.ref)) or tips
        new = _push_once(sync, copy)
    if new:
        raise SyncStopped("could not push %s - it kept moving on %s, through %d retries"
                          % (sync.branch, copy.remote, PUSH_RETRIES), joint="; ")
    return tips


def _tips_stored(sync: BaseSync, replaced: str) -> Optional[PushedTips]:
    """Stores, in the branch's git config, the tip about to be pushed and the
    remote's tip <replaced> by it, "" for none: those tips, or None, storing
    nothing, where the remote is at that tip already. A write that fails ends
    the run; a HEAD that names no commit raises SyncStopped."""
    git = sync.checkout.git
    pushed = _tip_of(git, "HEAD")
    if pushed == replaced:
        return None
    _exit_unrecorded(branch_record_set(git, sync.branch, replaced_tip=replaced,
                                       pushed_tip=pushed))
    return PushedTips(replaced, pushed)


def _push_once(sync: BaseSync, copy: RemoteCopy) -> List[str]:
    """One push of the branch to <copy>: [] when it landed, one the remote did
    not answer included when <copy>, fetched again, is at the pushed tip;
    else the commits <copy> has and the checkout lacks, newest first. Dies
    with git's reason when it has none, so that something else failed the
    push - exit 4 where the remote did not answer. Raises SyncStopped on a
    failed fetch, a comparison git cannot make or a rewritten <copy>."""
    git, branch = sync.checkout.git, sync.branch
    failure = git.push(copy.remote, "refs/heads/%s:refs/heads/%s" % (branch, branch))
    if failure is None:
        return []
    reason = git_push_reason(failure.stderr)
    unanswered = git_push_unanswered(failure.stderr)
    # Whatever the reason: a move after the push began is a [remote rejected].
    seen = _seen_tips(sync)
    sync.progress.failed_push = reason
    copy_tip = _fetched(sync, copy)
    sync.progress.failed_push = None
    if unanswered and copy_tip == git.resolve_commit("HEAD"):
        return []
    new = _commits_to_take_in(sync, copy, seen) if copy_tip else []
    if not new:
        die("could not push %s - the merge and base SHA are recorded; rerun %s to push: %s"
            % (branch, sync.command, reason), SYNC_UNREACHED if unanswered else 1)
    return new


def _start_sync(sync: BaseSync) -> Merged:
    """A plain sync up to its push: the base tip merged and recorded. Exit 3
    on a pending merge of the remote's copy or the base, nothing fetched;
    dies on any other merge in progress."""
    sync.progress.seen = _seen_tips(sync)
    if not sync.checkout.merging():
        return _sync_both(sync)
    kind = _merge_kind(sync, sync.checkout.git.resolve_commit("MERGE_HEAD"), sync.progress.seen)
    if kind is not None:
        _die_unresolved("a merge of %s is pending resolution" % _merge_name(sync, kind))
    die("a merge is in progress on %s - commit it (or git merge --abort), then rerun %s"
        % (sync.branch, sync.command))


def _finish_sync(sync: BaseSync) -> Merged:
    """--finish up to its push: the base tip recorded. It goes by the second
    parent of the newest merge on HEAD's first-parent chain, fix commits
    above it accepted, searched only among the branch's own commits - those
    not on origin's base, so a merge in the base's history is never taken for
    a sync merge. On origin's base, that parent is the tip to record; a tip
    the remote's copy was seen at, the rest of the sync is run. Dies on any
    other parent, no merge, a merge in progress or a local origin/<base>
    that does not resolve."""
    git, branch, base, copy = sync.checkout.git, sync.branch, sync.base, sync.copy
    if sync.checkout.merging():
        die("a merge is in progress on %s - commit it (or git merge --abort), then rerun"
            " %s; nothing was synced" % (branch, sync.command))
    origin_base = "refs/remotes/origin/" + base
    if git.resolve_commit(origin_base) is None:
        die("origin/%s does not resolve - nothing to finish; nothing was synced" % base)
    merge = git.newest_merge_commit("HEAD", origin_base)
    if merge is None:
        die("no merge commit on the first-parent chain of %s - nothing to finish; nothing"
            " was synced" % branch)
    merged = git.second_parent(merge)
    sync.progress.seen = _seen_tips(sync)
    kind = _merge_kind(sync, merged, sync.progress.seen)
    if kind is MergeKind.BASE:
        return Merged(merged, _finish_base_merge(sync, merged))
    if kind is MergeKind.COPY:
        return _sync_both(sync)
    unseen = "" if copy is None else ", nor a tip this clone has seen %s at" % copy.name
    die("the second parent of the newest merge on %s is not on origin/%s%s - nothing to"
        " finish; nothing was synced" % (branch, base, unseen))


def _finish_base_merge(sync: BaseSync, tip: str) -> str:
    """Finishes a resolved merge of the base's <tip>: records it, then takes
    in what the remote's copy has new, and answers the tip that copy was
    fetched at, "" for none. The base is not fetched, so one that moved
    meanwhile cannot undo the resolution. The copy is, first: a failed fetch,
    a rewritten copy, or a dirty tree with commits to take in raises
    SyncStopped with nothing recorded. Exit 3 on a conflict with the copy."""
    copy = sync.copy
    if copy is None:
        _record_base_sha(sync, tip)
        return ""
    copy_tip = _fetched(sync, copy)
    new = []
    if copy_tip:
        new = _commits_to_take_in(sync, copy, sync.progress.seen)
        _print_unpushed_take_ins(sync, copy)
    if new:
        _require_clean(sync)
    _record_base_sha(sync, tip)
    sync.progress.stage = SyncStage.RESOLUTION_RECORDED
    if new:
        _take_in(sync, copy, new)
    return copy_tip


def _sync_both(sync: BaseSync) -> Merged:
    """Takes in the remote's copy, then merges and records origin's tip of the
    base. Both are fetched before either is merged. Exit 3 on a conflict with
    either, the merge left in progress. Raises SyncStopped on a dirty tree, a
    rewritten copy, and, after git's stderr, a merge git could not start or a
    failed fetch, whose exit is 4, but of a base origin says it has not."""
    git, branch, base, copy = sync.checkout.git, sync.branch, sync.base, sync.copy
    _require_clean(sync)
    copy_tip = "" if copy is None else _fetched(sync, copy)
    if git_failed(git.fetch_branch(base)):
        # An origin that answers it has no such branch was reached.
        gone = git.origin_has_branch(base) is False
        raise SyncStopped("could not fetch %s from origin" % base, 1 if gone else SYNC_UNREACHED)
    new = []
    if copy_tip:
        new = _commits_to_take_in(sync, copy, sync.progress.seen)
        _print_unpushed_take_ins(sync, copy)
    if new:
        _take_in(sync, copy, new)
    tip = git.resolve_commit("refs/remotes/origin/" + base) or ""
    failure = git.merge_no_edit("refs/remotes/origin/" + base)
    # A conflict's line names its cause; any other failure is git's.
    if failure is not None and sync.checkout.merging():
        _die_unresolved("merging %s hit a conflict" % _merge_name(sync, MergeKind.BASE))
    if git_failed(failure):
        raise SyncStopped("git could not merge origin/%s into %s" % (base, branch))
    _record_base_sha(sync, tip)
    return Merged(tip, copy_tip)


def _require_clean(sync: BaseSync) -> None:
    """Raises SyncStopped on a dirty tree, which no merge is started over."""
    if sync.checkout.tree_status_or_die():
        raise SyncStopped("the working tree is dirty - commit or discard its changes first",
                          joint="; ")


def _record_base_sha(sync: BaseSync, tip: str) -> None:
    """Records <tip> as the branch's base SHA, in its git config and in the
    state of the flow holding it."""
    _exit_unrecorded(branch_record_set(sync.checkout.git, sync.branch, base_sha=tip))
    if sync.held_state is not None:
        state_write_many(sync.held_state, {"base_sha": tip})


def _exit_unrecorded(failure: Optional[GitFailure]) -> None:
    """exit_on_failure for a write of the branch's record that a <failure>
    ended, but exit 1 where git's status is one a branch verb reserves: 3, a
    busy checkout to create's and off's callers and a conflict to a sync's,
    and 4, an unreached origin."""
    if failure is not None and failure.code in (SYNC_CONFLICT, SYNC_UNREACHED):
        failure = failure._replace(code=1)
    exit_on_failure(failure)


def _seen_tips(sync: BaseSync) -> Set[str]:
    """Every tip this clone has seen the remote's copy at, none where the
    branch tracks none: its remote-tracking ref's value and the tips in that
    ref's reflog. A reflog that cannot be read is one the clone does not keep:
    only the ref's value is known then, so a run's first read comes before its
    fetch moves the ref."""
    git, copy = sync.checkout.git, sync.copy
    if copy is None:
        return set()
    seen = git.reflog_tips(copy.ref) or set()
    current = git.resolve_commit(copy.ref)
    return seen if current is None else seen | {current}


class MergeKind(Enum):
    """What a sync merge brings in: origin's base, or the remote's copy of the
    branch."""

    BASE = "base"
    COPY = "copy"


def _merge_kind(sync: BaseSync, merged: Optional[str], seen: Set[str]) -> Optional[MergeKind]:
    """The kind of sync merge that brings in <merged>: the base's when it is
    on origin's base, else the copy's when it is a tip that was <seen> at,
    else None."""
    if on_origin_base(sync.checkout.git, merged, sync.base):
        return MergeKind.BASE
    return MergeKind.COPY if merged in seen else None


def _source_name(sync: BaseSync, kind: MergeKind) -> str:
    """What a message calls the source of a merge of <kind>. Only a branch
    with a remote's copy has one of that kind."""
    return "origin/" + sync.base if kind is MergeKind.BASE else sync.copy.name


def _merge_name(sync: BaseSync, kind: MergeKind) -> str:
    """What an exit-3 line calls a merge of <kind>. A resolver's prompt is
    filled from it, so one of the copy names the base branch too."""
    name = "%s into %s" % (_source_name(sync, kind), sync.branch)
    return name if kind is MergeKind.BASE else "%s (base branch %s)" % (name, sync.base)


def _die_unresolved(what: str) -> NoReturn:
    """Dies, exit 3, on a merge left in progress for a resolver, <what> saying
    which and why."""
    die("%s - the merge is left in progress; resolve and commit it, then run orch.sh branch sync"
        " --finish" % what, SYNC_CONFLICT)


def _tip_of(git, ref: str) -> str:
    """The commit <ref> is at; raises SyncStopped where it names none."""
    tip = git.resolve_commit(ref)
    if tip is None:
        raise SyncStopped("%s does not resolve to a commit" % ref)
    return tip


def _fetched(sync: BaseSync, copy: RemoteCopy) -> str:
    """Fetches <copy>: the tip it is at. "" only when its remote answers that
    it has no such branch. Raises SyncStopped on any other failed fetch, exit
    4, after git's stderr, and on a fetched tip that does not resolve, exit
    1."""
    git = sync.checkout.git
    failure = git.fetch_remote_branch(copy.remote, copy.branch)
    if failure is not None and git.remote_has_branch(copy.remote, copy.branch) is False:
        return ""
    if git_failed(failure):
        raise SyncStopped("could not fetch %s from %s" % (copy.branch, copy.remote),
                          SYNC_UNREACHED)
    return _tip_of(git, copy.ref)


def _refuse_rewritten(sync: BaseSync, copy: RemoteCopy, unpushed: List[str],
                      seen: Set[str]) -> None:
    """Raises SyncStopped when <copy> was rewritten: one of <unpushed>, the
    checkout's commits it lacks, is a tip it was <seen> at. The stop has a
    remedy, which names a rerun of its own."""
    dropped = next((sha for sha in unpushed if sha in seen), None)
    if dropped is None:
        return
    new = sync.checkout.git.resolve_commit(copy.ref)
    raise SyncStopped(
        "%s was rewritten: it is at %s and no longer holds %s, its tip before, which this"
        " checkout still holds" % (copy.name, new, dropped),
        remedy="take the version there with git reset --hard %s, which drops this checkout's own"
               " commits, or keep the checkout's with git push --force-with-lease=%s:%s %s %s,"
               " then rerun orch.sh branch sync"
               % (new, copy.branch, new, copy.remote, copy.branch))


class SyncMerge(NamedTuple):
    """A merge commit a sync made: its <sha>, the commit it merged in, and its
    <kind>."""

    sha: str
    merged: str
    kind: MergeKind


def _unpushed_merges(sync: BaseSync, copy: RemoteCopy) -> Optional[List[SyncMerge]]:
    """The syncs' merges on the branch's first-parent chain and not on <copy>
    yet, as after a failed push, oldest first. A merge in the base's history,
    as a merged pull request leaves one, is never taken for a sync's. None
    when git cannot list them."""
    git = sync.checkout.git
    merges = git.merges_not_on("HEAD", copy.ref)
    if merges is None:
        return None
    # The progress's tips were read before the fetch: this read adds the tip
    # it fetched.
    seen_by_now = sync.progress.seen | _seen_tips(sync)
    unpushed = []
    for merge in merges:
        if on_origin_base(git, merge, sync.base):
            # Newest first on one chain: every merge below is the base's too.
            break
        merged = git.second_parent(merge)
        kind = _merge_kind(sync, merged, seen_by_now)
        if kind is not None:
            unpushed.append(SyncMerge(merge, merged, kind))
    unpushed.reverse()
    return unpushed


class KeptMerges(NamedTuple):
    """What the branch holds when a sync fails: the <sources> of what the run
    took in and of the sync merges the remote's copy lacks, whether it lacks
    any (<unpushed>), and whether --finish goes on from a <resolved> merge."""

    sources: List[str]
    unpushed: bool
    resolved: bool

    @property
    def anything_stands(self) -> bool:
        """Whether the branch holds anything a rerun goes on from."""
        return bool(self.sources) or self.resolved

    @property
    def text(self) -> str:
        """What stands, without a rerun, as a failure's message says it."""
        if not self.anything_stands:
            return NOTHING_SYNCED
        if self.sources:
            return ("what was taken in from %s stands%s"
                    % (" and ".join(self.sources), ", not pushed" if self.unpushed else ""))
        return "the resolved merge stands"


def _kept_merges(sync: BaseSync) -> KeptMerges:
    """What the branch holds before the base SHA is recorded, listed from git.
    A list of merges git cannot give is left out: the caller is reporting a
    failure of its own."""
    copy = sync.copy
    if copy is None:
        return KeptMerges([], False, sync.finish)
    merges = _unpushed_merges(sync, copy) or []
    kinds = ([MergeKind.COPY] if sync.progress.took_in else []) + [merge.kind for merge in merges]
    sources = [_source_name(sync, kind) for kind in dict.fromkeys(kinds)]
    return KeptMerges(sources, bool(merges), sync.finish)


def _what_stands(sync: BaseSync, remedy: Optional[str]) -> str:
    """What stands of a stopped <sync>, by its progress, and how to go on: the
    stop's <remedy>, else the rerun where anything stands. The one place that
    words it, called only for a stop, so that a sync that succeeds never lists
    the merges for it."""
    progress = sync.progress
    anything_stands = True
    if progress.stage is SyncStage.PUSHING:
        stands = RECORDED
    elif progress.stage is SyncStage.RESOLUTION_RECORDED:
        stands = RESOLUTION_RECORDED
    else:
        kept = _kept_merges(sync)
        stands, anything_stands = kept.text, kept.anything_stands
    after_push = "" if progress.failed_push is None else (
        "the push failed (%s); " % progress.failed_push)
    if remedy is not None:
        next_step = "; " + remedy
    elif anything_stands:
        next_step = "; rerun " + sync.command
    else:
        next_step = ""
    return after_push + stands + next_step


def _print_unpushed_take_ins(sync: BaseSync, copy: RemoteCopy) -> None:
    """Prints the taken-in line, oldest merge first, for each merge of <copy>
    an earlier call left unpushed. Raises SyncStopped where git cannot list
    the merges or count what one took in."""
    merges = _unpushed_merges(sync, copy)
    if merges is None:
        raise SyncStopped("git could not list the merges %s lacks" % copy.name)
    for merge in merges:
        if merge.kind is MergeKind.COPY:
            taken_in = _commits_not_on(sync.checkout.git, merge.merged, merge.sha + "^1")
            _print_taken_in(len(taken_in), copy)


def _commits_to_take_in(sync: BaseSync, copy: RemoteCopy, seen: Set[str]) -> List[str]:
    """The commits the fetched <copy> has and the checkout lacks, newest
    first. Raises SyncStopped where git cannot compare the two and on a <copy>
    rewritten since a tip in <seen>, those it was at before that fetch."""
    git = sync.checkout.git
    _refuse_rewritten(sync, copy, _commits_not_on(git, "HEAD", copy.ref), seen)
    return _commits_not_on(git, copy.ref, "HEAD")


def _take_in(sync: BaseSync, copy: RemoteCopy, new: List[str]) -> None:
    """Takes <new>, the commits <copy> has and the checkout lacks, into it,
    printing their number: a fast-forward when the checkout is only behind,
    else a merge. Ends the run with exit 3 on a conflict, the merge left in
    progress, and raises SyncStopped on a merge git could not start."""
    git = sync.checkout.git
    # --ff-only fast-forwards whatever the user's merge.ff says.
    merge = git.merge_ff_only if git.is_ancestor("HEAD", copy.ref) else git.merge_no_edit
    failure = merge(copy.ref)
    if failure is not None and sync.checkout.merging():
        _die_unresolved("merging %s hit a conflict" % _merge_name(sync, MergeKind.COPY))
    if git_failed(failure):
        raise SyncStopped("git could not merge %s into %s" % (copy.name, copy.branch))
    sync.progress.took_in = True
    _print_taken_in(len(new), copy)


def _commits_not_on(git, rev: str, exclude: str) -> List[str]:
    """The commits <rev> reaches and <exclude> does not, newest first; raises
    SyncStopped where git cannot compare them."""
    commits = git.commits_not_on(rev, exclude)
    if commits is None:
        raise SyncStopped("git could not compare %s with %s" % (rev, exclude))
    return commits


def _print_taken_in(count: int, copy: RemoteCopy) -> None:
    stdout_write("took in %d commit%s from %s\n" % (count, "" if count == 1 else "s", copy.name))
