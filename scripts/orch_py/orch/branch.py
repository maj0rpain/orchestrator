"""The branch concept's module and the branch noun (ADR-0067), its one copy
since the noun converted and the bash branch module went: the flow's branch
name and its redo form, a ticket branch's name, the discard rule's
own-branch proof and discard (as bash's discard_own_branch_work was),
branch_retire, every arm of `branch retire <old> <new>`, the start-point
decision and the fork branch off and branch create share, branch create's
own discard-rule decision, its death on a fork that made no branch and the
record fields its restart completes, and
the noun's run: its dispatch over the six verbs and its create, off, busy,
base-sha, sync and retire verbs, each with the bash noun's usage line,
output, exit codes and `orch: ` messages, its bash body gone. A branch's
record - its base, base SHA, PR, retirement, ticket parent and the tips its
last base sync's push replaced and pushed, and the branch kinds read off it -
is the Branch record module's, which alone spells those keys; the verbs read
and write it there.
"""
from __future__ import annotations

import os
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
    discard_own_branch_work was, its bash copy gone: proves <branch> is the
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
    merging, rebasing, am_stopped, dirty = checkout.work_to_discard()
    if merging or rebasing or am_stopped or dirty:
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

# What a failure leaves, before a sync has moved anything and once it has
# recorded the base SHA. The second does not say whether anything is unpushed:
# a checkout only fast-forwarded holds nothing the remote's copy lacks.
NOTHING_SYNCED = "nothing was synced"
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
    """A finished sync: the base's <tip> it recorded, and the tips of the push
    it made, None where it had nothing to push."""

    tip: str
    pushed: Optional[PushedTips]


class BaseSync(NamedTuple):
    """One run of `branch sync`: the checkout it is run in, that checkout's
    <branch> and its <base>, the remote's <copy> of the branch (None when it
    tracks none), the state.json of the flow holding the branch (None when
    none does) and whether --finish was given."""

    checkout: BoundCheckout
    branch: str
    base: str
    copy: Optional[RemoteCopy]
    held_state: Optional[str]
    finish: bool

    @property
    def command(self) -> str:
        """The command this run is, as a message names it to rerun."""
        return "orch.sh branch sync" + (" --finish" if self.finish else "")

    @property
    def unmoved(self) -> str:
        """What a failure before this run moved anything leaves, and what to
        run next when a resolved merge is part of it. Whether that merge is
        pushed is left out: it may have been, by hand."""
        if self.finish:
            return "the resolved merge stands; rerun " + self.command
        return NOTHING_SYNCED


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
    standing, and a push that did not land, the merges and base SHA standing,
    which a rerun retries. A push rejected because the remote's copy moved
    meanwhile is itself retried first; what stops a retry, and what stands
    then, is _push's.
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
    verb does."""
    git, branch = cmd.git, target.branch
    # Read before anything moves, so a config git cannot read dies with
    # nothing merged, recorded or pushed.
    upstream = config_value_or_die(git, "branch.%s.merge" % branch)
    remote = config_value_or_die(git, "branch.%s.remote" % branch) or "origin"
    # Its own upstream only: a branch made before branch create and branch off
    # passed --no-track (#1152) may still track its base until its first push.
    copy = RemoteCopy(remote, branch) if upstream == "refs/heads/" + branch else None
    sync = BaseSync(cmd.checkout, branch, target.base, copy, target.held_state, finish)
    merged = _finish_sync(sync) if finish else _start_sync(sync)
    pushed = None if copy is None else _push(sync, copy, merged.copy_tip)
    return Synced(merged.tip, pushed)


def _push(sync: BaseSync, copy: RemoteCopy, copy_tip: str) -> Optional[PushedTips]:
    """Pushes the synced branch to <copy>, last fetched at <copy_tip>, never
    forced: the tips of the push that landed, None where there was nothing to
    push. While the push is rejected because <copy> moved, takes in what is
    new there and pushes again, up to PUSH_RETRIES times; the base is not
    fetched again. Exit 3 on a conflict with <copy>, the merge left in
    progress; exit 4 where the remote did not answer; every other failure is
    exit 1, what was merged and recorded standing."""
    git = sync.checkout.git
    stands = "%s; rerun %s" % (RECORDED, sync.command)
    tips = _tips_stored(sync, copy_tip, stands)
    new = _push_once(sync, copy, stands)
    for _ in range(PUSH_RETRIES):
        if not new:
            return tips
        _require_clean(sync, stands)
        _take_in(sync, copy, new, stands)
        # Nothing is left to push only where the copy holds what the push
        # before sent: that push landed, unanswered, and its tips stand.
        tips = _tips_stored(sync, _tip_of(git, copy.ref, stands), stands) or tips
        new = _push_once(sync, copy, stands)
    if new:
        die("could not push %s - it kept moving on %s, through %d retries; %s"
            % (sync.branch, copy.remote, PUSH_RETRIES, stands))
    return tips


def _tips_stored(sync: BaseSync, replaced: str, stands: str) -> Optional[PushedTips]:
    """Stores, in the branch's git config, the tip about to be pushed and the
    remote's tip <replaced> by it, "" for none: those tips, or None, storing
    nothing, where the remote is at that tip already. A write that fails ends
    the run, and so does a HEAD that names no commit, saying what <stands>."""
    git = sync.checkout.git
    pushed = _tip_of(git, "HEAD", stands)
    if pushed == replaced:
        return None
    _exit_unrecorded(branch_record_set(git, sync.branch, replaced_tip=replaced,
                                       pushed_tip=pushed))
    return PushedTips(replaced, pushed)


def _push_once(sync: BaseSync, copy: RemoteCopy, stands: str) -> List[str]:
    """One push of the branch to <copy>: [] when it landed, one the remote did
    not answer included when <copy>, fetched again, is at the pushed tip;
    else the commits <copy> has and the checkout lacks, newest first. Dies
    with git's reason when it has none, so that something else failed the
    push - exit 4 where the remote did not answer - and on a failed fetch,
    saying what <stands>, or a rewritten <copy>."""
    git, branch = sync.checkout.git, sync.branch
    failure = git.push(copy.remote, "refs/heads/%s:refs/heads/%s" % (branch, branch))
    if failure is None:
        return []
    reason = git_push_reason(failure.stderr)
    unanswered = git_push_unanswered(failure.stderr)
    # Whatever the reason: a move after the push began is a [remote rejected].
    seen = _seen_tips(git, copy)
    copy_tip = _fetched(git, copy, "the push failed (%s); %s" % (reason, stands))
    if unanswered and copy_tip == git.resolve_commit("HEAD"):
        return []
    new = _commits_to_take_in(git, copy, seen, RECORDED) if copy_tip else []
    if not new:
        die("could not push %s - the merge and base SHA are recorded; rerun %s to push: %s"
            % (branch, sync.command, reason), SYNC_UNREACHED if unanswered else 1)
    return new


def _start_sync(sync: BaseSync) -> Merged:
    """A plain sync up to its push: the base tip merged and recorded. Exit 3
    on a pending merge of the remote's copy or the base, nothing fetched;
    dies on any other merge in progress."""
    git, branch, base, copy = sync.checkout.git, sync.branch, sync.base, sync.copy
    if not sync.checkout.merging():
        return _sync_both(sync)
    merge_head = git.resolve_commit("MERGE_HEAD")
    if on_origin_base(git, merge_head, base):
        die("a merge of origin/%s into %s is pending resolution - the merge is left in"
            " progress; resolve and commit it, then run orch.sh branch sync --finish"
            % (base, branch), SYNC_CONFLICT)
    if copy is not None and merge_head in _seen_tips(git, copy):
        die("a merge of %s into %s (base branch %s) is pending resolution - the merge is"
            " left in progress; resolve and commit it, then run orch.sh branch sync --finish"
            % (copy.name, branch, base), SYNC_CONFLICT)
    die("a merge is in progress on %s - commit it (or git merge --abort), then rerun %s"
        % (branch, sync.command))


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
    if on_origin_base(git, merged, base):
        return Merged(merged, _finish_base_merge(sync, merged))
    if copy is not None and merged in _seen_tips(git, copy):
        return _sync_both(sync)
    unseen = "" if copy is None else ", nor a tip this clone has seen %s at" % copy.name
    die("the second parent of the newest merge on %s is not on origin/%s%s - nothing to"
        " finish; nothing was synced" % (branch, base, unseen))


def _finish_base_merge(sync: BaseSync, tip: str) -> str:
    """Finishes a resolved merge of the base's <tip>: records it, then takes
    in what the remote's copy has new, and answers the tip that copy was
    fetched at, "" for none. The base is not fetched, so one that moved
    meanwhile cannot undo the resolution. The copy is, first: a failed fetch,
    a rewritten copy, or a dirty tree with commits to take in dies with
    nothing recorded. Exit 3 on a conflict with the copy."""
    git, copy = sync.checkout.git, sync.copy
    if copy is None:
        _record_base_sha(sync, tip)
        return ""
    seen = _seen_tips(git, copy)
    copy_tip = _fetched(git, copy, sync.unmoved)
    new = _new_on_copy(git, copy, sync.base, seen) if copy_tip else []
    if new:
        _require_clean(sync, NOTHING_SYNCED)
    _record_base_sha(sync, tip)
    if new:
        _take_in(sync, copy, new, "the resolved merge and base SHA stand; rerun " + sync.command)
    return copy_tip


def _sync_both(sync: BaseSync) -> Merged:
    """Takes in the remote's copy, then merges and records origin's tip of
    the base. Both are fetched before either is merged. Exit 3 on a
    conflict with either, the merge left in progress; exit 4 on a failed fetch,
    but of a base origin says it has not; dies on a dirty tree, a
    rewritten copy, and, after git's stderr, a failed fetch or a merge git
    could not start, saying what stands."""
    git, branch, base, copy = sync.checkout.git, sync.branch, sync.base, sync.copy
    _require_clean(sync, NOTHING_SYNCED)
    # Read before the fetch moves the ref: a clone keeping no reflogs knows
    # only this value.
    seen = set() if copy is None else _seen_tips(git, copy)
    copy_tip = "" if copy is None else _fetched(git, copy, sync.unmoved)
    if git_failed(git.fetch_branch(base)):
        # An origin that answers it has no such branch was reached.
        gone = git.origin_has_branch(base) is False
        die("could not fetch %s from origin - %s" % (base, sync.unmoved),
            1 if gone else SYNC_UNREACHED)
    new = _new_on_copy(git, copy, base, seen) if copy_tip else []
    if new:
        _take_in(sync, copy, new, _standing(sync, seen, False) or NOTHING_SYNCED)
    tip = git.resolve_commit("refs/remotes/origin/" + base) or ""
    failure = git.merge_no_edit("refs/remotes/origin/" + base)
    # A conflict's line names its cause; any other failure is git's.
    if failure is not None and sync.checkout.merging():
        die("merging origin/%s into %s hit a conflict - the merge is left in progress;"
            " resolve and commit it, then run orch.sh branch sync --finish"
            % (base, branch), SYNC_CONFLICT)
    if git_failed(failure):
        stands = _standing(sync, seen, bool(new))
        die("git could not merge origin/%s into %s%s"
            % (base, branch, " - " + stands if stands else ""))
    _record_base_sha(sync, tip)
    return Merged(tip, copy_tip)


def _require_clean(sync: BaseSync, stands: str) -> None:
    """Dies on a dirty tree, which no merge is started over, saying what
    <stands>."""
    sync.checkout.require_clean("the working tree is dirty - commit or discard its changes first; "
                                + stands)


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


def _seen_tips(git, copy: RemoteCopy) -> Set[str]:
    """Every tip this clone has seen <copy> at: its remote-tracking ref's
    value and the tips in that ref's reflog. A reflog that cannot be read is
    one the clone does not keep."""
    seen = git.reflog_tips(copy.ref) or set()
    current = git.resolve_commit(copy.ref)
    return seen if current is None else seen | {current}


def _tip_of(git, ref: str, stands: str) -> str:
    """The commit <ref> is at; dies, saying what <stands>, where it names
    none."""
    tip = git.resolve_commit(ref)
    if tip is None:
        die("%s does not resolve to a commit - %s" % (ref, stands))
    return tip


def _fetched(git, copy: RemoteCopy, stands: str) -> str:
    """Fetches <copy>: the tip it is at. "" only when its remote answers that
    it has no such branch; any other failed fetch dies, exit 4, after git's
    stderr, and a fetched tip that does not resolve dies, exit 1, each saying
    what <stands>."""
    failure = git.fetch_remote_branch(copy.remote, copy.branch)
    if failure is not None and git.remote_has_branch(copy.remote, copy.branch) is False:
        return ""
    if git_failed(failure):
        die("could not fetch %s from %s - %s" % (copy.branch, copy.remote, stands),
            SYNC_UNREACHED)
    return _tip_of(git, copy.ref, stands)


def _refuse_rewritten(git, copy: RemoteCopy, unpushed: List[str], seen: Set[str],
                      stands: str) -> None:
    """Dies when <copy> was rewritten: one of <unpushed>, the checkout's
    commits it lacks, is a tip it was <seen> at. The message says what
    <stands>."""
    dropped = next((sha for sha in unpushed if sha in seen), None)
    if dropped is None:
        return
    new = git.resolve_commit(copy.ref)
    die("%s was rewritten: it is at %s and no longer holds %s, its tip before, which this"
        " checkout still holds - %s; take the version there with git reset"
        " --hard %s, which drops this checkout's own commits, or keep the checkout's with git"
        " push --force-with-lease=%s:%s %s %s, then rerun orch.sh branch sync"
        % (copy.name, new, dropped, stands, new, copy.branch, new, copy.remote, copy.branch))


class SyncMerge(NamedTuple):
    """A merge commit a sync made: its <sha>, the commit it merged in, and
    the <source> that commit is from, as a message names it."""

    sha: str
    merged: str
    source: str


def _unpushed_merges(git, copy: RemoteCopy, base: str, seen: Set[str]) -> Optional[List[SyncMerge]]:
    """The syncs' merges on the branch's first-parent chain and not on <copy>
    yet, as after a failed push, oldest first: of origin's <base> when the
    second parent is on it, else of <copy> when that is a tip it was <seen>
    at. None when git cannot list them."""
    merges = git.merges_not_on("HEAD", copy.ref)
    if merges is None:
        return None
    unpushed = []
    for merge in reversed(merges):
        merged = git.second_parent(merge)
        if on_origin_base(git, merged, base):
            unpushed.append(SyncMerge(merge, merged, "origin/" + base))
        elif merged in seen:
            unpushed.append(SyncMerge(merge, merged, copy.name))
    return unpushed


def _standing(sync: BaseSync, seen: Set[str], took_in: bool) -> str:
    """What stands when git cannot start a merge, and what to rerun: what this
    run <took_in> from the remote's copy, a fast-forward included, and the
    merges on the branch the copy lacks, an earlier call's among them. Only
    such a merge is called not pushed: a fast-forward leaves nothing the copy
    lacks. With neither, the resolved merge --finish goes on from, which was
    pushed by hand; "" on a plain sync, where nothing stands. <seen> holds the
    tips the copy was seen at before this run's fetch."""
    git, copy = sync.checkout.git, sync.copy
    if copy is None:
        return ""
    # A list git cannot give is left out: the caller is reporting a failure of
    # its own.
    merges = _unpushed_merges(git, copy, sync.base, seen | _seen_tips(git, copy)) or []
    sources = ([copy.name] if took_in else []) + [merge.source for merge in merges]
    if not sources:
        return sync.unmoved if sync.finish else ""
    unpushed = ", not pushed" if merges else ""
    return ("what was taken in from %s stands%s; rerun %s"
            % (" and ".join(dict.fromkeys(sources)), unpushed, sync.command))


def _print_unpushed_take_ins(git, copy: RemoteCopy, base: str, seen: Set[str]) -> None:
    """Prints the taken-in line, oldest merge first, for each unpushed merge
    of <copy>, a tip of which was <seen>."""
    merges = _unpushed_merges(git, copy, base, seen)
    if merges is None:
        die("git could not list the merges %s lacks - %s" % (copy.name, NOTHING_SYNCED))
    for merge in merges:
        if merge.source == copy.name:
            _print_taken_in(len(_commits_not_on(git, merge.merged, merge.sha + "^1",
                                                NOTHING_SYNCED)), copy)


def _new_on_copy(git, copy: RemoteCopy, base: str, seen: Set[str]) -> List[str]:
    """The commits the fetched <copy> has and the checkout lacks, newest
    first. Each merge of <copy> an earlier call left unpushed has its line
    printed. Dies on a <copy> rewritten since a tip in <seen>."""
    new = _commits_to_take_in(git, copy, seen, NOTHING_SYNCED)
    _print_unpushed_take_ins(git, copy, base, seen | _seen_tips(git, copy))
    return new


def _commits_to_take_in(git, copy: RemoteCopy, seen: Set[str], stands: str) -> List[str]:
    """The commits the fetched <copy> has and the checkout lacks, newest
    first. Dies on a <copy> rewritten since a tip in <seen>, saying what
    <stands>."""
    _refuse_rewritten(git, copy, _commits_not_on(git, "HEAD", copy.ref, stands), seen, stands)
    return _commits_not_on(git, copy.ref, "HEAD", stands)


def _take_in(sync: BaseSync, copy: RemoteCopy, new: List[str], stands: str) -> None:
    """Takes <new>, the commits <copy> has and the checkout lacks, into it,
    printing their number: a fast-forward when the checkout is only behind,
    else a merge. Ends the run with exit 3 on a conflict, the merge left in
    progress, and dies on a merge git could not start, saying what
    <stands>."""
    git = sync.checkout.git
    # --ff-only fast-forwards whatever the user's merge.ff says.
    merge = git.merge_ff_only if git.is_ancestor("HEAD", copy.ref) else git.merge_no_edit
    failure = merge(copy.ref)
    if failure is not None and sync.checkout.merging():
        die("merging %s into %s (base branch %s) hit a conflict - the merge is left in"
            " progress; resolve and commit it, then run orch.sh branch sync --finish"
            % (copy.name, copy.branch, sync.base), SYNC_CONFLICT)
    if git_failed(failure):
        die("git could not merge %s into %s - %s" % (copy.name, copy.branch, stands))
    _print_taken_in(len(new), copy)


def _commits_not_on(git, rev: str, exclude: str, stands: str) -> List[str]:
    """The commits <rev> reaches and <exclude> does not, newest first; dies
    where git cannot compare them, saying what <stands>."""
    commits = git.commits_not_on(rev, exclude)
    if commits is None:
        die("git could not compare %s with %s - %s" % (rev, exclude, stands))
    return commits


def _print_taken_in(count: int, copy: RemoteCopy) -> None:
    stdout_write("took in %d commit%s from %s\n" % (count, "" if count == 1 else "s", copy.name))
