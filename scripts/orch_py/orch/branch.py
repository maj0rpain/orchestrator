"""The branch concept's module and the branch noun (ADR-0067), its one copy
since the noun converted and the bash branch module went: the flow's branch
name and its redo form, a ticket branch's name, the discard rule's
own-branch proof and discard (as bash's discard_own_branch_work was),
branch_retire, every arm of `branch retire <old> <new>`, the start-point
decision and the fork branch off and branch create share, branch create's
own discard-rule decision and the record fields its restart completes, and
the noun's run: its dispatch over the six verbs and its create, off, busy,
base-sha, sync and retire verbs, each with the bash noun's usage line,
output, exit codes and `orch: ` messages, its bash body gone. A branch's record - its base, base SHA, PR, retirement and
ticket parent, and the branch kinds read off it - is the Branch record
module's, which alone spells those keys; the verbs read and write it there.
Each verb that reads the checkout root it is handed - busy, off, create and
sync - binds the git adapter there once, at its start (_Run.bound), so it
reads one checkout from one place whatever directory the process runs in;
base-sha and retire read the repository where the adapter runs.
"""
from __future__ import annotations

import os
from typing import Dict, List, Mapping, NamedTuple, Optional

from orch.base import LookupAdapters, base_branch_into, base_of_record
from orch.branch_record import branch_record, branch_record_key, branch_record_set
from orch.checkout import (BUSY_SIGNALS, checkout_branch, checkout_branch_or_rebasing,
                           checkout_busy, current_branch_or_die, discard_flow_branch_work,
                           merge_in_progress, refuse_busy_checkout, require_flow_branch,
                           work_to_discard)
from orch.common import die, stdout_write
from orch.flow_state import (flow_base_fallback_into, flow_state_file, require_state_read,
                             require_value, state_write_many)
from orch.git import Git, exit_on_failure, git_failed, git_push_reason
from orch.git_helpers import config_value_or_die, require_clean_tree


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


def discard_own_branch_work(git, root: str, env: Mapping[str, str], who: str, branch: str,
                            recorded: str, active: bool) -> None:
    """The discard rule's prelude and the discard in one, as bash's
    discard_own_branch_work was, its bash copy gone: proves <branch> is the
    caller's own, then runs the flow-branch discard in the checkout at
    <root>, <env> telling an autopilot session.
    <recorded> is the flow's recorded branch (empty for none) and <active>
    whether a flow is active, both from the caller's one read of flow state;
    this reads none.
    Own is the branch the flow records, in any phase; else, with an active
    flow, the flow-branch proof dies on it; with none, a `quick` branch."""
    if recorded != branch:
        if active:
            require_flow_branch(who, branch, recorded)
        elif branch_record(git, branch).kind != "quick":
            die("%s: no active flow, and %s is not a quick implementation's branch - nothing"
                " was discarded" % (who, branch))
    discard_flow_branch_work(git, root, env)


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


def fork_new_branch(git, name: str, start: str) -> None:
    """Checks out new branch <name> at exactly <start>, the start point
    new_branch_start decided, with no fallback of its own and no upstream
    (#1152): the base is recorded in the branch's own config, and pr publish
    sets the real upstream on the first push. Dies with git's refusal."""
    failed = git.checkout_new_branch(name, start)
    if failed is not None:
        die("could not create %s from %s: %s" % (name, start, failed.stderr))


# The six verbs, as the unknown-op refusal lists them.
OPS = "create|off|busy|base-sha|sync|retire"


class _Run(NamedTuple):
    """One branch command's context, the one argument every verb but retire
    takes after its own arguments: adapters, the default-branch lookup's
    (LookupAdapters) - the gh adapter's maker, the git adapter and the repo
    pin; root, the checkout root cli.main resolved; and env, the
    environment."""

    adapters: LookupAdapters
    root: str
    env: Mapping[str, str]

    @property
    def git(self):
        """The git adapter the lookup's adapters hold."""
        return self.adapters.git

    def bound(self) -> "_Run":
        """This command with its git adapter bound at root, so a verb that
        reads the checkout there reads every fact of it there, wherever the
        process runs: the lookup's adapters rebound there (LookupAdapters.at),
        the repo pin on the bound adapter unless one was handed in."""
        return self._replace(adapters=self.adapters.at(self.root))


def run(argv: List[str], root: str, gh=None, git=None,
        env: Optional[Mapping[str, str]] = None, pin=None) -> int:
    """`orch.sh branch <op>` in the checkout root <root> cli.main resolved:
    the real adapters and the process's environment unless a test hands in
    others."""
    env = os.environ if env is None else env
    git = Git() if git is None else git
    op, rest = (argv[0], argv[1:]) if argv else ("", [])
    cmd = _Run(LookupAdapters.of(gh, git, env, pin), root, env)
    if op == "busy":
        return busy_verb(rest, cmd)
    if op == "base-sha":
        return base_sha_verb(rest, cmd)
    if op == "retire":
        if len(rest) != 2:
            die("usage: orch.sh branch retire <old> <new>")
        branch_retire(git, rest[0], rest[1])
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


def discard_create_work(git, root: str, env: Mapping[str, str], name: str) -> None:
    """The discard rule's decision for both branch create paths, <name>
    being the flow's branch, in the checkout at
    <root>: on the flow's own branch, or a detached HEAD with no rebase in
    progress, it applies discard_flow_branch_work. On any other branch -
    foreign, or plugin-made but not the flow's, a rebase in progress naming
    the branch it rebases - it discards nothing: with no work to discard it
    returns, so the caller goes on, and with any it dies, exit 1, naming that
    branch."""
    branch = checkout_branch_or_rebasing(git, root)
    if branch is None or branch == name:
        discard_flow_branch_work(git, root, env)
        return
    merging, rebasing, dirty = work_to_discard(git, root)
    if merging or rebasing or dirty:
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


def create_verb(argv: List[str], cmd: _Run) -> int:
    """`branch create`: the flow's branch orch/<issue>-<slug>, named from
    the flow state of the checkout at cmd.root. A restarted implement phase
    finds it already made - state.branch records it and it exists locally -
    and, after the discard rule's decision, it is checked out if not
    current, with no busy refusal; then the branch's record is completed -
    only the fields it lacks written from flow state (missing_record_fields),
    so a record a failed or killed first run left missing or half-written is
    whole, and base_sha and the branch's recorded base and base SHA stay as
    they are (ADR-0054) - and the name printed. A refused write ends the run
    with git's status and stderr, no name printed. Otherwise, in this
    order: the busy refusal, exit 3, on the branch signal only - the flow
    mid-pipeline is its own; the start point off the flow's base (through
    the flow base fallback, read through cmd.adapters);
    the discard rule's decision; the fork; state's branch and
    base_sha in one write; the base and base SHA in the branch's git config,
    where branch sync and branch base-sha find them once the flow is gone;
    the name printed. A refusal before the fork writes and discards nothing.
    The state refusals come before the usage check, as bash's did. Every
    read and command runs through the adapter bound at cmd.root (_Run.bound),
    wherever the process runs."""
    cmd = cmd.bound()
    git, root, env = cmd.git, cmd.root, cmd.env
    state_file = flow_state_file(root)
    state = require_state_read(state_file, env, ("slug", "issue", "branch", "base", "base_sha"),
                               1)
    if argv:
        die("usage: orch.sh branch create")
    require_value("issue", state["issue"])
    name = branch_name_flow(state["issue"], state["slug"])
    if state["branch"] == name and git.branch_exists(name):
        discard_create_work(git, root, env, name)
        if checkout_branch(git) != name:
            if git_failed(git.checkout_existing_branch(name)):
                die("could not check out %s" % name)
        exit_on_failure(branch_record_set(
            git, name, **missing_record_fields(git, name, state, cmd.adapters)))
        stdout_write(name + "\n")
        return 0
    refuse_busy_checkout(git, root, env, "branch")
    base = flow_base_fallback_into(state["base"], cmd.adapters)
    start = new_branch_start(git, name, base, FLOW_GONE_BASE_REMEDY)
    discard_create_work(git, root, env, name)
    fork_new_branch(git, name, start)
    sha = git.resolve_commit("HEAD") or ""
    state_write_many(state_file, [("branch", name, True), ("base_sha", sha, True)])
    exit_on_failure(branch_record_set(git, name, base=base, base_sha=sha))
    stdout_write(name + "\n")
    return 0


def off_verb(argv: List[str], cmd: _Run) -> int:
    """`branch off <name>`: a quick implementation keeps no state.json, so
    the caller names the branch. It refuses a busy checkout at cmd.root,
    under cmd.env, with exit 3,
    every signal applying, before anything else, so it never moves another
    implementation's branch or carries its edits; then forks <name> from the
    base branch in effect (base_branch_into, through
    cmd.adapters), records that base and the base tip at
    branching as the branch's base SHA in its git config - where pr publish
    and its reviewers find them, even if the setting moves - and prints the
    name. A record git refuses ends the run as bash's `set -e` did. Every
    read and command runs through the adapter bound at cmd.root
    (_Run.bound), wherever the process runs."""
    if len(argv) != 1:
        die("usage: orch.sh branch off <name>")
    name = argv[0]
    cmd = cmd.bound()
    git, root, env = cmd.git, cmd.root, cmd.env
    refuse_busy_checkout(git, root, env, *BUSY_SIGNALS)
    base = base_branch_into(cmd.adapters)
    fork_new_branch(git, name, new_branch_start(git, name, base))
    exit_on_failure(branch_record_set(git, name, base=base,
                                      base_sha=git.resolve_commit("HEAD") or ""))
    stdout_write(name + "\n")
    return 0


def busy_verb(argv: List[str], cmd: _Run) -> int:
    """`branch busy`: whether the checkout at cmd.root, under cmd.env, is a
    busy checkout, every signal applying - exit 3 with the one line naming
    what holds it on stdout, exit 0 printing nothing when it is free, exit
    1 on a usage error, a working tree that cannot be read, or a local git
    config that cannot be read (the branch signal's branch_record). Exit 3
    is used by no other failure, so a skill can branch on it. Every read runs through the adapter bound at
    cmd.root (_Run.bound), wherever the process runs."""
    if argv:
        die("usage: orch.sh branch busy")
    cmd = cmd.bound()
    git, root, env = cmd.git, cmd.root, cmd.env
    busy = checkout_busy(git, root, env, BUSY_SIGNALS)
    if busy is None:
        return 0
    stdout_write(busy[0] + "\n")
    return 3


def base_sha_verb(argv: List[str], cmd: _Run) -> int:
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
    branch = current_branch_or_die(git)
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


def sync_verb(argv: List[str], cmd: _Run) -> int:
    """`branch sync [--finish]`: a base sync of the current plugin-made
    branch - origin's tip of its base merged in, never a rebase, never the
    local base - its base SHA moved to that tip, and a push when it tracks
    its own name. The branch is the one the flow of the checkout at
    cmd.root holds, its base the flow's (through the flow base fallback, read through
    cmd.adapters), else one whose git config records a base. Exit 3
    is a conflict, or a pending base merge a failed sync left, the merge left
    in progress for a resolver with nothing else moved; every refusal is exit 1
    with nothing moved, a git config git cannot read among them (its upstream
    read through config_value_or_die before the merge). A failed push is the
    one exit 1 after something moved: the merge and base SHA stand, and a
    rerun retries the push.
    --finish never fetches, and refuses when the local origin/<base> does
    not resolve: the newest merge on HEAD's first-parent chain, searched
    only among the branch's own commits - those not on origin/<base>, so a
    merge in the base's history is never taken for a sync merge - with fix
    commits above it accepted, must have its second parent on origin/<base>;
    that parent is recorded as the base SHA, then pushed.
    Every read and command runs through the adapter bound at cmd.root
    (_Run.bound), wherever the process runs: the current branch, config,
    merge and tree checks, fetch, commit reads, merge, branch record and
    push, and the flow base fallback's default-branch lookup."""
    # bash's case on "$*": the arguments joined by spaces.
    joined = " ".join(argv)
    if joined not in ("", "--finish"):
        die("usage: orch.sh branch sync [--finish]")
    finish = joined == "--finish"
    cmd = cmd.bound()
    git, root, env = cmd.git, cmd.root, cmd.env
    branch = current_branch_or_die(git, suffix=" - nothing was synced")
    state_file = flow_state_file(root)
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
    # Read before anything moves, so a config git cannot read dies with
    # nothing merged, recorded or pushed.
    upstream = config_value_or_die(git, "branch.%s.merge" % branch)
    remote = config_value_or_die(git, "branch.%s.remote" % branch) or "origin"
    if finish:
        if merge_in_progress(git, root):
            die("a merge is in progress on %s - commit it (or git merge --abort), then rerun"
                " orch.sh branch sync --finish; nothing was synced" % branch)
        origin_base = "refs/remotes/origin/" + base
        if git.resolve_commit(origin_base) is None:
            die("origin/%s does not resolve - nothing to finish; nothing was synced" % base)
        merge = git.newest_merge_commit("HEAD", origin_base)
        if merge is None:
            die("no merge commit on the first-parent chain of %s - nothing to finish; nothing"
                " was synced" % branch)
        tip = git.second_parent(merge)
        if tip is None or not git.is_ancestor(tip, origin_base):
            die("the second parent of the newest merge on %s is not on origin/%s - nothing to"
                " finish; nothing was synced" % (branch, base))
    else:
        tip = _merged_base_tip(git, root, branch, base)
    exit_on_failure(branch_record_set(git, branch, base_sha=tip))
    if held:
        state_write_many(state_file, [("base_sha", tip, True)])
    # Its own upstream only: a branch made before branch create and branch off
    # passed --no-track (#1152) may still track its base until its first push.
    if upstream == "refs/heads/" + branch:
        failure = git.push(remote, "refs/heads/%s:refs/heads/%s" % (branch, branch))
        if failure is not None:
            die("could not push %s - the merge and base SHA are recorded; rerun orch.sh branch"
                " sync%s to push: %s" % (branch, " --finish" if finish else "",
                                         git_push_reason(failure.stderr)))
    stdout_write("%s synced with origin/%s at %s\n" % (branch, base, tip))
    return 0


def _merged_base_tip(git, root: str, branch: str, base: str) -> str:
    """A plain sync's merge of origin's tip of <base> into <branch>, through
    <git> bound at the checkout root <root>: that tip. Ends the run with exit 3 on a pending base merge (nothing fetched)
    or a conflict (the merge left in progress), and dies on another merge in
    progress, a dirty tree, a failed fetch or a merge git could not start,
    both after git's stderr."""
    if merge_in_progress(git, root):
        if on_origin_base(git, git.resolve_commit("MERGE_HEAD"), base):
            die("a merge of origin/%s into %s is pending resolution - the merge is left in"
                " progress; resolve and commit it, then run orch.sh branch sync --finish"
                % (base, branch), 3)
        die("a merge is in progress on %s - commit it (or git merge --abort), then rerun"
            " orch.sh branch sync" % branch)
    require_clean_tree(git, root, "the working tree is dirty - commit or discard its changes"
                       " first; nothing was synced")
    if git_failed(git.fetch_branch(base)):
        die("could not fetch %s from origin - nothing was synced" % base)
    tip = git.resolve_commit("refs/remotes/origin/" + base) or ""
    failure = git.merge_no_edit("refs/remotes/origin/" + base)
    # A conflict's line names its cause; any other failure is git's.
    if failure is not None and merge_in_progress(git, root):
        die("merging origin/%s into %s hit a conflict - the merge is left in progress;"
            " resolve and commit it, then run orch.sh branch sync --finish"
            % (base, branch), 3)
    if git_failed(failure):
        die("git could not merge origin/%s into %s" % (base, branch))
    return tip
