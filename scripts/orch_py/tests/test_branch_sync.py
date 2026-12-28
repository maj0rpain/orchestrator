"""`orch.sh branch sync [--finish]`, called in-process through the branch
module's run, against real repositories with a real bare origin under
tmp_path: a base sync's logic is git's merge, merge-base and push, which a
fake would only restate. Checked through tips, merge parents, git config,
state.json and what reached the bare origin; each expected message, exit
code and order of checks is the verb's contract, verbatim. Five refusals
decided before any fetch or merge run on RecordingGit instead, a FakeGit
subclass at tmp_path: a detached HEAD, a branch recording no base, a branch
that is its own base, a ticket branch and an unreadable state.json. So does
the refusal of a git config git cannot read: a real broken config fails an
earlier read before the sync reaches its upstream reads."""
from __future__ import annotations

import contextlib
import io
import json
from typing import NamedTuple

import pytest

from conftest import (CUT_OFF, CountingGit, InterceptingGit, RealGit, advance_remote, base_sha_of,
                      commit_of, committed, copied_origin, exclude_orchestrator, fake,
                      git_identity, git_of, hold_flow, loose_tip, maintenance_off, on_remote_tip,
                      orch_branch_from_elsewhere, origin_main_clone, outcome, record_base,
                      run_git, run_git_failing, state_json, tip, unanswered_push, write)
from orch import branch as module
from orch.branch_record import branch_record
from orch.cli import run_context
from orch.common import subshell
from orch.gh_fake import FakeStore
from orch.git import Git, GitFailure
from orch.git_fake import FakeGit

FLOW = "orch/11-bsync"
QUICK = "quick/12-qsync"
COPY_REF = "refs/remotes/origin/" + FLOW
NOT_MADE = ("orch: %s is not a branch the plugin made: no flow here holds it and it records"
            " no base - nothing was synced\n")
CONFLICT = ("orch: merging origin/main into %s hit a conflict - the merge is left in progress;"
            " resolve and commit it, then run orch.sh branch sync --finish\n" % FLOW)
PENDING = ("orch: a merge of origin/main into %s is pending resolution - the merge is left in"
           " progress; resolve and commit it, then run orch.sh branch sync --finish\n" % FLOW)
FINISH_MERGING = ("orch: a merge is in progress on %s - commit it (or git merge --abort), then"
                  " rerun orch.sh branch sync --finish; nothing was synced\n" % FLOW)
MERGING = ("orch: a merge is in progress on %s - commit it (or git merge --abort), then rerun"
           " orch.sh branch sync\n" % FLOW)


def stands_unpushed(*sources):
    """What a failed sync says of what it took in from <sources> that the
    remote's copy lacks, without the rerun."""
    return "what was taken in from %s stands, not pushed" % " and ".join(sources)


def unpushed_resolution(source):
    """What a failed --finish says of a resolved merge of <source> that the
    remote's copy lacks."""
    return stands_unpushed(source) + "; rerun orch.sh branch sync --finish"


class Repo(NamedTuple):
    """A sync's repositories: the checkout synced, its bare origin, and the
    clone origin's main is moved on from."""

    root: object
    origin: object
    pusher: object


def hold_bsync(root, base_sha):
    """The checkout at <root> made to hold a flow on FLOW with base main and
    base SHA <base_sha>."""
    hold_flow(root, slug="bsync", issue=11, phase="implement", base="main", branch=FLOW,
              base_sha=base_sha)


def copied_repo(template, directory):
    """The repositories of <template>, a template's directory, copied into
    <directory>, the clones' origin the copied one: their Repo."""
    origin = copied_origin(template, directory, "repo", "pusher")
    return Repo(directory / "repo", origin, directory / "pusher")


@pytest.fixture(scope="module")
def repo_template(tmp_path_factory):
    """The repo fixture's repositories, built once for the module: their
    directory."""
    base = tmp_path_factory.mktemp("repo")
    root, branched = origin_main_clone(base, {"a.txt": "a\n"})
    origin, pusher = base / "origin.git", base / "pusher"
    git_identity(root)
    exclude_orchestrator(root)
    run_git(root, "checkout", "-q", "--no-track", "-b", FLOW, "refs/remotes/origin/main")
    record_base(root, FLOW, "main", branched)
    hold_bsync(root, branched)
    committed(root, {"work.txt": "work\n"}, "work on the branch")
    run_git(base, "clone", "-q", str(origin), str(pusher))
    maintenance_off(pusher)
    git_identity(pusher)
    return base


@pytest.fixture
def repo(repo_template, tmp_path):
    """A clone of a bare origin holding main, origin/HEAD naming it, on FLOW
    - branched off origin/main with no upstream, its base and base SHA
    recorded in git config, one commit of its own - held by this checkout's
    flow, which records the same base and base SHA."""
    return copied_repo(repo_template, tmp_path)


@pytest.fixture(scope="module")
def moved_on_template(repo_template, tmp_path_factory):
    """The moved_on fixture's repositories, built once for the module - a
    copy of repo_template on which advance has run once: (their directory,
    origin's new main tip)."""
    base = tmp_path_factory.mktemp("moved_on")
    return base, advance(copied_repo(repo_template, base), "moved.txt", "moved\n")


@pytest.fixture
def moved_on(moved_on_template, tmp_path):
    """The repo fixture's repositories, copied from moved_on_template, where
    origin's main has moved on by one commit the checkout has not fetched:
    (the Repo, that new tip)."""
    template, new_tip = moved_on_template
    return copied_repo(template, tmp_path), new_tip


def advance(repo, name, text, branch="main", remote="origin"):
    """Commits <text> to <name> on <remote>'s <branch>, from the pusher clone:
    its new tip there."""
    return advance_remote(repo.pusher, name, text, branch, remote)


def advance_fetched(repo, name, text):
    """Commits <text> to <name> on origin's main and fetches it into the
    checkout, which leaves refs/remotes/origin/main already naming the moved
    base, as a stopped sync's own fetch does: main's new tip."""
    new_tip = advance(repo, name, text)
    run_git(repo.root, "fetch", "-q", "origin")
    return new_tip


def failing_read(read, *args):
    """The real adapter's method <read>, but answering None, as where git
    fails, whenever its first arguments are <args>."""
    real = getattr(Git, read)

    def answer(self, *given):
        return None if given[:len(args)] == args else real(self, *given)
    return answer


def git_failing(repo, read, *args):
    """The real adapter at the checkout, whose <read> is failing_read's."""
    return type("Failing", (RealGit,), {read: failing_read(read, *args)})(str(repo.root))


def sync_on(capsys, git, seed, *argv):
    """`orch.sh branch sync <argv>` through the adapter <git>, bound at the
    checkout: (exit, stdout, stderr)."""
    return outcome(capsys, lambda: module.run(["sync", *argv], run_context(git, {}),
                                              gh=fake(seed)))


def run_sync(repo, seed, *argv):
    """`orch.sh branch sync <argv>` in the checkout, its output let through:
    what the noun's run returns, or the exit it dies with raised."""
    return module.run(["sync", *argv], run_context(Git(cwd=str(repo.root)), {}), gh=fake(seed))


def sync(capsys, repo, seed, *argv):
    """`orch.sh branch sync <argv>` in the checkout: (exit, stdout, stderr)."""
    return outcome(capsys, lambda: run_sync(repo, seed, *argv))


def synced(branch, tip_sha):
    return "%s synced with origin/main at %s\n" % (branch, tip_sha)


def state_sha(root):
    return json.loads(state_json(root).read_text())["base_sha"]


def bare_of(repo, remote):
    """The path of <remote>'s bare repository: origin's, or the one tracking
    makes beside the checkout for any other."""
    return repo.origin if remote == "origin" else repo.root.parent / (remote + ".git")


def remote_tip(repo, branch=FLOW, remote="origin"):
    """The tip of <branch> on <remote>; "" when it has none. Read from the
    remote's bare repository by its path, so it still answers once a test has
    broken the checkout's URL for <remote>."""
    bare = bare_of(repo, remote)
    sha = loose_tip(bare, branch)
    if sha is not None:
        return sha
    listed = run_git(repo.root, "ls-remote", str(bare), "refs/heads/" + branch)
    return listed.split("\t")[0]


def merging(root):
    """Whether a merge is in progress in the checkout at <root>."""
    return commit_of(root, "MERGE_HEAD") != ""


def clashing(repo):
    """FLOW and origin's main each edit clash.txt their own way: origin's
    tip."""
    committed(repo.root, {"clash.txt": "ours\n"}, "clash: ours")
    return advance(repo, "clash.txt", "theirs\n")


def stopped_unseen(repo, seed):
    """`orch.sh branch sync` in the checkout, which must stop on a conflict,
    its output discarded: a template can be built while a test's capsys is
    active, and that test asserts its own output alone."""
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        exit_code = subshell(lambda: run_sync(repo, seed))
    assert exit_code == 3


def conflicted(repo, seed):
    """FLOW and origin's main clash, and a sync stops on the conflict:
    origin's tip."""
    theirs = clashing(repo)
    stopped_unseen(repo, seed)
    return theirs


def rejecting(repo):
    """A pre-receive hook on origin refusing every push: its path."""
    hook = repo.origin / "hooks" / "pre-receive"
    hook.write_text("#!/bin/sh\nexit 1\n")
    hook.chmod(0o755)
    return hook


def sync_rejected(capsys, repo, seed, *argv):
    """`orch.sh branch sync <argv>` in the checkout, origin refusing its push
    and taking pushes again afterwards: (exit, stdout, stderr)."""
    hook = rejecting(repo)
    refused = sync(capsys, repo, seed, *argv)
    hook.unlink()
    return refused


# --- the merge -------------------------------------------------------------------------


def test_with_nothing_to_merge_it_records_origin_s_tip_and_makes_no_commit(repo, seed, capsys):
    before, main_tip = commit_of(repo.root), commit_of(repo.root, "refs/remotes/origin/main")

    assert sync(capsys, repo, seed) == (0, synced(FLOW, main_tip), "")
    assert (commit_of(repo.root), base_sha_of(repo.root, FLOW), state_sha(repo.root)) == (
        before, main_tip, main_tip)


def test_origin_s_base_tip_is_merged_never_the_local_base_never_rebased_never_pushed(
        moved_on, seed, capsys, elsewhere):
    repo, new_tip = moved_on
    local_main, before = tip(repo.root, "main"), commit_of(repo.root)

    assert orch_branch_from_elsewhere(capsys, seed, repo.root, "sync") == (
        0, synced(FLOW, new_tip), "")
    assert (commit_of(repo.root, "HEAD^1"), commit_of(repo.root, "HEAD^2")) == (before, new_tip)
    assert tip(repo.root, "main") == local_main
    assert (base_sha_of(repo.root, FLOW), state_sha(repo.root)) == (new_tip, new_tip)
    assert remote_tip(repo) == ""


def test_a_local_branch_and_a_tag_named_origin_main_never_stand_in_for_origin_s_tip(
        moved_on, seed, capsys):
    repo, new_tip = moved_on
    stale = tip(repo.root, "main")
    run_git(repo.root, "branch", "-q", "origin/main", stale)
    run_git(repo.root, "tag", "origin/main", stale)

    assert sync(capsys, repo, seed) == (0, synced(FLOW, new_tip), "")
    assert (commit_of(repo.root, "HEAD^2"), base_sha_of(repo.root, FLOW)) == (new_tip, new_tip)


def uat_apart(repo):
    """origin's uat, one commit ahead of origin's main: its tip."""
    run_git(repo.pusher, "push", "-q", "origin", "refs/remotes/origin/main:refs/heads/uat")
    return advance(repo, "uat.txt", "uat\n", "uat")


def test_a_held_branch_syncs_with_the_flow_s_base_over_its_config_s_and_the_setting(
        repo, seed, capsys):
    uat_apart(repo)
    record_base(repo.root, FLOW, "uat")
    run_git(repo.root, "config", "orchestrator.base", "uat")
    before, main_tip = commit_of(repo.root), commit_of(repo.root, "refs/remotes/origin/main")

    assert sync(capsys, repo, seed) == (0, synced(FLOW, main_tip), "")
    assert (commit_of(repo.root), base_sha_of(repo.root, FLOW)) == (before, main_tip)


def test_a_held_flow_recording_no_base_syncs_with_the_default_branch(repo, seed, capsys):
    # The flow base fallback, never the branch config's base or the setting.
    uat_apart(repo)
    hold_flow(repo.root, slug="bsync", issue=11, phase="implement", base="", branch=FLOW,
              base_sha="")
    record_base(repo.root, FLOW, "uat")
    run_git(repo.root, "config", "orchestrator.base", "uat")
    new_tip = advance(repo, "main.txt", "main\n")

    assert sync(capsys, repo, seed) == (0, synced(FLOW, new_tip), "")
    assert (commit_of(repo.root, "HEAD^2"), state_sha(repo.root)) == (new_tip, new_tip)


@pytest.mark.parametrize("phase", ["done", "pr"])
def test_a_flow_s_branch_at_any_phase_is_held(moved_on, seed, capsys, phase):
    repo, new_tip = moved_on
    hold_flow(repo.root, slug="bsync", issue=11, phase=phase, base="main", branch=FLOW,
              base_sha="")

    assert sync(capsys, repo, seed) == (0, synced(FLOW, new_tip), "")
    assert state_sha(repo.root) == new_tip


def test_an_archived_flow_s_branch_syncs_through_its_config_writing_no_state(
        moved_on, seed, capsys):
    repo, new_tip = moved_on
    state_json(repo.root).unlink()

    assert sync(capsys, repo, seed) == (0, synced(FLOW, new_tip), "")
    assert (commit_of(repo.root, "HEAD^2"), base_sha_of(repo.root, FLOW)) == (new_tip, new_tip)
    assert not state_json(repo.root).exists()


@pytest.mark.parametrize("name", [QUICK, "feature/named"], ids=["quick", "any-name"])
def test_a_branch_recording_a_base_syncs_through_its_config_leaving_another_flow_s_state(
        moved_on, seed, capsys, name):
    repo, new_tip = moved_on
    run_git(repo.root, "checkout", "-q", "--no-track", "-b", name, "refs/remotes/origin/main")
    record_base(repo.root, name, "main")
    committed(repo.root, {"quick.txt": "quick\n"}, "quick work")
    state_before = state_json(repo.root).read_text()

    assert sync(capsys, repo, seed) == (0, synced(name, new_tip), "")
    assert (commit_of(repo.root, "HEAD^2"), base_sha_of(repo.root, name)) == (new_tip, new_tip)
    assert state_json(repo.root).read_text() == state_before


# --- the push --------------------------------------------------------------------------


def test_a_branch_tracking_its_own_name_has_the_merge_pushed(moved_on, seed, capsys):
    repo, _ = moved_on
    tracking(repo)

    assert sync(capsys, repo, seed)[0] == 0
    assert remote_tip(repo) == commit_of(repo.root)


def test_a_branch_still_tracking_its_base_is_never_pushed(moved_on, seed, capsys):
    # Made before #1152: its upstream is its base, so a push would land there.
    repo, origin_main = moved_on
    run_git(repo.root, "branch", "-q", "--set-upstream-to=origin/main")

    assert sync(capsys, repo, seed)[0] == 0
    assert (remote_tip(repo, "main"), remote_tip(repo)) == (origin_main, "")


# --- taking in the remote's copy of the branch -----------------------------------------


def tracking(repo, remote="origin"):
    """FLOW pushed to <remote> and tracking its copy there; a <remote> other
    than origin is made for it, a bare repository both clones know."""
    if remote != "origin":
        bare = bare_of(repo, remote)
        run_git(repo.root, "init", "-q", "--bare", str(bare))
        for clone in (repo.root, repo.pusher):
            run_git(clone, "remote", "add", remote, str(bare))
    run_git(repo.root, "push", "-q", "-u", remote, FLOW)


def parents(repo, rev="HEAD"):
    """The parents of <rev> in the checkout, in order."""
    return run_git(repo.root, "rev-parse", rev + "^@").split()


def landed(repo, before, remote="origin"):
    """Whether <remote>'s FLOW is now the checkout's commit, reached from its
    tip <before> without a force: <before> is an ancestor."""
    return (remote_tip(repo, remote=remote) == commit_of(repo.root)
            and run_git(repo.root, "merge-base", before, "HEAD") == before)


def took_in(n, remote="origin"):
    return "took in %s from %s/%s\n" % (n, remote, FLOW)


def test_two_merges_of_the_same_base_tip_end_in_an_unchanged_tree_and_a_landed_push(
        moved_on, seed, capsys):
    # The #6273 case: each side merged the same main tip on its own.
    repo, main_tip = moved_on
    tracking(repo)
    for clone, side in ((repo.root, "ours"), (repo.pusher, "theirs")):
        on_remote_tip(clone, FLOW)
        run_git(clone, "merge", "-q", "-m", side, "refs/remotes/origin/main")
    run_git(repo.pusher, "push", "-q", "origin", FLOW)
    ours, theirs = commit_of(repo.root), commit_of(repo.pusher)
    tree = commit_of(repo.root, "HEAD^{tree}")

    assert sync(capsys, repo, seed) == (0, took_in("1 commit") + synced(FLOW, main_tip), "")
    assert (parents(repo), commit_of(repo.root, "HEAD^{tree}")) == ([ours, theirs], tree)
    assert landed(repo, theirs)


def test_a_checkout_only_behind_is_fast_forwarded_whatever_merge_ff_says(repo, seed, capsys):
    tracking(repo)
    run_git(repo.root, "config", "merge.ff", "false")
    advance(repo, "one.txt", "one\n", FLOW)
    theirs = advance(repo, "two.txt", "two\n", FLOW)

    assert sync(capsys, repo, seed) == (
        0, took_in("2 commits") + synced(FLOW, tip(repo.root, "main")), "")
    assert (commit_of(repo.root), remote_tip(repo)) == (theirs, theirs)


def test_commits_on_both_sides_are_merged_from_the_branch_s_own_remote_before_the_base(
        moved_on, seed, capsys):
    repo, main_tip = moved_on
    tracking(repo, "fork")
    theirs = advance(repo, "theirs.txt", "theirs\n", FLOW, "fork")
    ours = committed(repo.root, {"ours.txt": "ours\n"}, "ours")

    assert sync(capsys, repo, seed) == (
        0, took_in("1 commit", "fork") + synced(FLOW, main_tip), "")
    assert commit_of(repo.root, "HEAD^2") == main_tip
    assert parents(repo, "HEAD^1") == [ours, theirs]
    assert (base_sha_of(repo.root, FLOW), state_sha(repo.root)) == (main_tip, main_tip)
    assert landed(repo, theirs, "fork")
    assert remote_tip(repo) == ""


def test_the_number_taken_in_counts_the_base_commits_someone_s_merge_brought_along(
        moved_on, seed, capsys):
    repo, main_tip = moved_on
    tracking(repo)
    advance(repo, "theirs.txt", "theirs\n", FLOW)
    run_git(repo.pusher, "merge", "-q", "--no-edit", "refs/remotes/origin/main")
    run_git(repo.pusher, "push", "-q", "origin", FLOW)
    theirs = commit_of(repo.pusher)
    committed(repo.root, {"ours.txt": "ours\n"}, "ours")

    # Their commit, their merge and main's commit.
    assert sync(capsys, repo, seed) == (0, took_in("3 commits") + synced(FLOW, main_tip), "")
    assert landed(repo, theirs)


def test_a_branch_deleted_on_its_remote_syncs_as_one_never_taken_in(moved_on, seed, capsys):
    repo, main_tip = moved_on
    tracking(repo, "fork")
    run_git(repo.pusher, "push", "-q", "fork", "--delete", FLOW)

    assert sync(capsys, repo, seed) == (0, synced(FLOW, main_tip), "")
    assert remote_tip(repo, remote="fork") == commit_of(repo.root)


def test_a_failed_fetch_of_the_branch_is_refused_moving_nothing(moved_on, seed, capsys):
    # Never read as a branch deleted there.
    repo, _ = moved_on
    tracking(repo, "fork")
    before, sha_before = commit_of(repo.root), base_sha_of(repo.root, FLOW)
    missing = unreachable(repo, "fork")

    code, out, err = sync(capsys, repo, seed)

    assert (code, out) == (4, "")
    assert err.startswith("fatal: '%s' does not appear to be a git repository\n" % missing)
    assert err.endswith("\norch: could not fetch %s from fork - nothing was synced\n" % FLOW)
    assert (commit_of(repo.root), base_sha_of(repo.root, FLOW)) == (before, sha_before)
    assert remote_tip(repo, remote="fork") == before


def test_a_failed_fetch_of_a_branch_whose_name_holds_a_percent_sign_names_it_as_it_is(
        repo, seed, capsys):
    name = "quick/12-100%s-done"
    run_git(repo.root, "branch", "-m", name)
    run_git(repo.root, "push", "-q", "-u", "origin", name)
    unreachable(repo)

    code, out, err = sync(capsys, repo, seed)

    assert (code, out) == (4, "")
    assert err.endswith(
        "\norch: could not fetch quick/12-100%s-done from origin - nothing was synced\n")


def test_a_failed_fetch_of_the_base_takes_in_none_of_the_branch_s_new_commits(
        repo, seed, capsys):
    tracking(repo, "fork")
    theirs = advance(repo, "theirs.txt", "theirs\n", FLOW, "fork")
    before = commit_of(repo.root)
    unreachable(repo)

    code, out, err = sync(capsys, repo, seed)

    assert (code, out) == (4, "")
    assert err.endswith("\norch: could not fetch main from origin - nothing was synced\n")
    assert (commit_of(repo.root), remote_tip(repo, remote="fork")) == (before, theirs)


# --- a branch rewritten on its remote --------------------------------------------------


def rewritten(repo, remote="origin"):
    """<remote>'s FLOW, at the checkout's commit, forced to another commit in
    its place: (the tip dropped, the new tip)."""
    dropped = commit_of(repo.root)
    return dropped, replaced(repo, dropped, remote)


def replaced(repo, dropped, remote="origin"):
    """<remote>'s FLOW forced from its tip <dropped> to another commit in its
    place: the new tip."""
    run_git(repo.pusher, "fetch", "-q", remote)
    run_git(repo.pusher, "checkout", "-q", "-B", FLOW, dropped + "^")
    new = committed(repo.pusher, {"rewritten.txt": "new\n"}, "in its place")
    run_git(repo.pusher, "push", "-q", "--force", remote, FLOW)
    return new


def rewrite_refusal(dropped, new, remote="origin", stands="nothing was synced"):
    return ("orch: %(remote)s/%(flow)s was rewritten: it is at %(new)s and no longer holds"
            " %(dropped)s, its tip before, which this checkout still holds - %(stands)s;"
            " take the version there with git reset --hard %(new)s, which drops this checkout's"
            " own commits, or keep the checkout's with git push"
            " --force-with-lease=%(flow)s:%(new)s %(remote)s %(flow)s, then rerun orch.sh branch"
            " sync\n" % {"remote": remote, "flow": FLOW, "new": new, "dropped": dropped,
                       "stands": stands})


@pytest.mark.parametrize("way", ["reset", "push"])
def test_a_rewritten_branch_is_refused_until_either_version_is_kept(
        moved_on, seed, capsys, way):
    repo, main_tip = moved_on
    tracking(repo, "fork")
    dropped, new = rewritten(repo, "fork")
    ours = committed(repo.root, {"ours.txt": "ours\n"}, "ours")
    refusal = (1, "", rewrite_refusal(dropped, new, "fork"))

    first, rerun = sync(capsys, repo, seed), sync(capsys, repo, seed)

    assert (first, rerun) == (refusal, refusal)
    assert (commit_of(repo.root), remote_tip(repo, remote="fork")) == (ours, new)
    # The command the refusal names for each way.
    if way == "reset":
        run_git(repo.root, "reset", "-q", "--hard", new)
    else:
        run_git(repo.root, "push", "-q", "--force-with-lease=%s:%s" % (FLOW, new), "fork", FLOW)
    kept = commit_of(repo.root)
    assert sync(capsys, repo, seed) == (0, synced(FLOW, main_tip), "")
    assert landed(repo, kept, "fork")


def test_a_rewrite_fetched_by_hand_first_is_refused_all_the_same(repo, seed, capsys):
    tracking(repo)
    dropped, new = rewritten(repo)
    run_git(repo.root, "fetch", "-q", "origin")

    assert sync(capsys, repo, seed) == (1, "", rewrite_refusal(dropped, new))
    assert (commit_of(repo.root), remote_tip(repo)) == (dropped, new)


@pytest.mark.parametrize("fetched_by", ["hand", "a first sync"])
def test_a_rewrite_already_fetched_is_refused_where_the_old_tip_has_no_reflog_entry(
        repo, seed, capsys, fetched_by):
    # As after a git clone, or once the entry has expired.
    tracking(repo)
    run_git(repo.root, "reflog", "expire", "--expire=all", COPY_REF)
    dropped, new = rewritten(repo)
    if fetched_by == "hand":
        run_git(repo.root, "fetch", "-q", "origin")
    else:
        sync(capsys, repo, seed)

    assert sync(capsys, repo, seed) == (1, "", rewrite_refusal(dropped, new))
    assert (commit_of(repo.root), remote_tip(repo)) == (dropped, new)


def test_a_rewrite_is_refused_in_a_clone_keeping_no_reflogs_too(repo, seed, capsys):
    # Only the remote-tracking ref's value, before the sync's fetch, tells.
    run_git(repo.root, "config", "core.logAllRefUpdates", "false")
    tracking(repo)
    dropped, new = rewritten(repo)

    assert sync(capsys, repo, seed) == (1, "", rewrite_refusal(dropped, new))
    assert (commit_of(repo.root), remote_tip(repo)) == (dropped, new)


def test_a_branch_reset_to_an_older_commit_never_has_the_dropped_ones_pushed_back(
        repo, seed, capsys):
    tracking(repo)
    dropped, older = commit_of(repo.root), commit_of(repo.root, "HEAD^")
    run_git(repo.pusher, "push", "-q", "--force", "origin", "%s:refs/heads/%s" % (older, FLOW))

    assert sync(capsys, repo, seed) == (1, "", rewrite_refusal(dropped, older))
    assert (commit_of(repo.root), remote_tip(repo)) == (dropped, older)


# --- the took in line, printed until the merge is on the remote ------------------------


def test_a_rerun_after_a_failed_push_prints_the_line_until_the_merge_is_on_the_remote(
        moved_on, seed, capsys):
    repo, main_tip = moved_on
    tracking(repo)
    committed(repo.root, {"ours.txt": "ours\n"}, "ours")
    theirs = advance(repo, "theirs.txt", "theirs\n", FLOW)
    first = sync_rejected(capsys, repo, seed)
    stopped_at = commit_of(repo.root)

    # The base is merged on top of it by now.
    assert (first[:2], commit_of(repo.root, "HEAD^2")) == ((1, took_in("1 commit")), main_tip)
    assert sync(capsys, repo, seed) == (0, took_in("1 commit") + synced(FLOW, main_tip), "")
    assert commit_of(repo.root) == stopped_at and landed(repo, theirs)
    assert sync(capsys, repo, seed) == (0, synced(FLOW, main_tip), "")


def test_each_merge_not_yet_on_the_remote_has_a_line_of_its_own_and_no_other_merge_has(
        repo, seed, capsys):
    tracking(repo)
    main_tip = tip(repo.root, "main")
    committed(repo.root, {"ours.txt": "ours\n"}, "ours")
    advance(repo, "one.txt", "one\n", FLOW)
    first = sync_rejected(capsys, repo, seed)
    # A merge of a branch that is no copy of FLOW, above the first.
    run_git(repo.root, "branch", "-q", "side", "HEAD^")
    run_git(repo.root, "checkout", "-q", "side")
    committed(repo.root, {"side.txt": "side\n"}, "side")
    run_git(repo.root, "checkout", "-q", FLOW)
    run_git(repo.root, "merge", "-q", "--no-edit", "side")
    advance(repo, "two.txt", "two\n", FLOW)
    theirs = advance(repo, "three.txt", "three\n", FLOW)

    assert first[:2] == (1, took_in("1 commit"))
    assert sync(capsys, repo, seed) == (
        0, took_in("1 commit") + took_in("2 commits") + synced(FLOW, main_tip), "")
    assert landed(repo, theirs)


def test_a_sync_that_takes_commits_in_and_succeeds_lists_the_unpushed_merges_once(
        moved_on, seed, capsys):
    repo, main_tip = moved_on
    tracking(repo)
    committed(repo.root, {"ours.txt": "ours\n"}, "ours")
    advance(repo, "theirs.txt", "theirs\n", FLOW)
    git = CountingGit(Git(str(repo.root)))

    assert sync_on(capsys, git, seed) == (
        0, took_in("1 commit") + synced(FLOW, main_tip), "")
    assert git.by_method["merges_not_on"] == 1


# --- a conflict ------------------------------------------------------------------------


def test_a_conflict_exits_3_leaving_the_merge_in_progress_and_nothing_else_moved(
        repo, seed, capsys, elsewhere):
    tracking(repo)
    clashing(repo)
    run_git(repo.root, "push", "-q")
    before, pushed = commit_of(repo.root), remote_tip(repo)
    sha_before = base_sha_of(repo.root, FLOW)

    assert orch_branch_from_elsewhere(capsys, seed, repo.root, "sync") == (3, "", CONFLICT)
    assert merging(repo.root)
    assert (commit_of(repo.root), base_sha_of(repo.root, FLOW), state_sha(repo.root)) == (
        before, sha_before, sha_before)
    assert remote_tip(repo) == pushed


def test_a_pending_base_merge_exits_3_again_fetching_and_moving_nothing(repo, seed, capsys):
    conflicted(repo, seed)
    merge_head = commit_of(repo.root, "MERGE_HEAD")
    fetched = commit_of(repo.root, "refs/remotes/origin/main")
    tree = git_of(repo.root, "status", "--porcelain")
    advance(repo, "later.txt", "later\n")

    assert sync(capsys, repo, seed) == (3, "", PENDING)
    assert (commit_of(repo.root, "MERGE_HEAD"),
            commit_of(repo.root, "refs/remotes/origin/main")) == (merge_head, fetched)
    assert git_of(repo.root, "status", "--porcelain") == tree


def only_fast_forwards(monkeypatch):
    """merge.ff=only for every git run: a merge that is no fast-forward is
    one git cannot start."""
    for key, value in (("GIT_CONFIG_COUNT", "1"), ("GIT_CONFIG_KEY_0", "merge.ff"),
                       ("GIT_CONFIG_VALUE_0", "only")):
        monkeypatch.setenv(key, value)


def test_a_merge_git_could_not_start_exits_1_as_no_conflict_after_git_s_reason(
        moved_on, seed, capsys, monkeypatch):
    # merge.ff=only refuses the diverged merge before git writes any merge
    # state. Its refusal's wording varies across git versions, so only its
    # presence before the die line is asserted.
    repo, _ = moved_on
    before = commit_of(repo.root)
    only_fast_forwards(monkeypatch)
    sha_before = base_sha_of(repo.root, FLOW)

    code, out, err = sync(capsys, repo, seed)
    die_line = "orch: git could not merge origin/main into %s - nothing was synced\n" % FLOW
    assert (code, out, err.endswith(die_line)) == (1, "", True)
    assert err[:-len(die_line)].strip()
    assert not merging(repo.root)
    assert (commit_of(repo.root), base_sha_of(repo.root, FLOW)) == (before, sha_before)


# --- a conflict with the remote's copy of the branch -----------------------------------


def copy_clashing(repo, remote):
    """FLOW and <remote>'s FLOW each edit clash.txt their own way: (the
    checkout's commit, <remote>'s tip)."""
    theirs = advance(repo, "clash.txt", "theirs\n", FLOW, remote)
    return committed(repo.root, {"clash.txt": "ours\n"}, "clash: ours"), theirs


def copy_conflict(remote="origin"):
    """The line of a conflict with <remote>'s FLOW."""
    return ("orch: merging %s/%s into %s (base branch main) hit a conflict - the merge is left in"
            " progress; resolve and commit it, then run orch.sh branch sync --finish\n"
            % (remote, FLOW, FLOW))


def test_a_conflict_with_the_remote_s_copy_exits_3_naming_it_and_the_base_and_again_on_a_rerun(
        moved_on, seed, capsys):
    repo, _ = moved_on
    tracking(repo, "fork")
    ours, theirs = copy_clashing(repo, "fork")
    sha_before = base_sha_of(repo.root, FLOW)

    assert sync(capsys, repo, seed) == (3, "", copy_conflict("fork"))
    assert sync(capsys, repo, seed) == (3, "", (
        "orch: a merge of fork/%s into %s (base branch main) is pending resolution - the merge is"
        " left in progress; resolve and commit it, then run orch.sh branch sync --finish\n"
        % (FLOW, FLOW)))
    assert (commit_of(repo.root), commit_of(repo.root, "MERGE_HEAD")) == (ours, theirs)
    assert (base_sha_of(repo.root, FLOW), remote_tip(repo, remote="fork")) == (sha_before, theirs)


def test_a_resolved_merge_of_the_remote_s_copy_has_its_line_on_every_rerun_until_pushed(
        moved_on, seed, capsys):
    repo, main_tip = moved_on
    tracking(repo)
    _, theirs = copy_clashing(repo, "origin")
    stopped = sync(capsys, repo, seed)
    merge = resolve(repo)
    unpushed = sync_rejected(capsys, repo, seed)

    assert (stopped[:2], unpushed[:2]) == ((3, ""), (1, took_in("1 commit")))
    assert sync(capsys, repo, seed) == (0, took_in("1 commit") + synced(FLOW, main_tip), "")
    assert parents(repo) == [merge, main_tip] and landed(repo, theirs)
    assert sync(capsys, repo, seed) == (0, synced(FLOW, main_tip), "")


def test_commits_taken_in_before_a_base_conflict_have_their_line(repo, seed, capsys):
    tracking(repo)
    theirs = advance(repo, "theirs.txt", "theirs\n", FLOW)
    clashing(repo)

    assert sync(capsys, repo, seed) == (3, took_in("1 commit"), CONFLICT)
    assert commit_of(repo.root, "HEAD^2") == theirs
    assert remote_tip(repo) == theirs


def never_a_tip(repo):
    """origin's FLOW moved on by two commits in one push, fetched into the
    checkout: (the first, which edits clash.txt and was never origin's tip,
    the second)."""
    on_remote_tip(repo.pusher, FLOW)
    never_tip = committed(repo.pusher, {"clash.txt": "theirs\n"}, "clash: theirs")
    theirs = committed(repo.pusher, {"later.txt": "later\n"}, "later")
    run_git(repo.pusher, "push", "-q", "origin", FLOW)
    run_git(repo.root, "fetch", "-q", "origin")
    return never_tip, theirs


def test_a_leftover_merge_of_a_commit_on_the_remote_s_copy_never_its_tip_is_refused(
        repo, seed, capsys):
    tracking(repo)
    never_tip, theirs = never_a_tip(repo)
    committed(repo.root, {"clash.txt": "ours\n"}, "clash: ours")
    run_git_failing(repo.root, "merge", "-q", "--no-edit", never_tip)

    assert sync(capsys, repo, seed) == (1, "", MERGING)
    assert (commit_of(repo.root, "MERGE_HEAD"), remote_tip(repo)) == (never_tip, theirs)


def test_a_merge_of_the_remote_s_copy_git_could_not_start_exits_1_moving_nothing(
        moved_on, seed, capsys, monkeypatch):
    repo, _ = moved_on
    tracking(repo, "fork")
    theirs = advance(repo, "theirs.txt", "theirs\n", FLOW, "fork")
    ours = committed(repo.root, {"ours.txt": "ours\n"}, "ours")
    sha_before = base_sha_of(repo.root, FLOW)
    only_fast_forwards(monkeypatch)

    code, out, err = sync(capsys, repo, seed)

    assert (code, out) == (1, "")
    assert err.endswith("\norch: git could not merge fork/%s into %s - nothing was synced\n"
                        % (FLOW, FLOW))
    assert not merging(repo.root)
    assert (commit_of(repo.root), base_sha_of(repo.root, FLOW)) == (ours, sha_before)
    assert remote_tip(repo, remote="fork") == theirs


def test_a_base_merge_git_could_not_start_keeps_a_fast_forward_never_calling_it_unpushed(
        moved_on, seed, capsys, monkeypatch):
    repo, _ = moved_on
    tracking(repo, "fork")
    committed(repo.root, {"ours.txt": "ours\n"}, "ours")
    run_git(repo.root, "push", "-q", "fork", FLOW)
    theirs = advance(repo, "theirs.txt", "theirs\n", FLOW, "fork")
    sha_before = base_sha_of(repo.root, FLOW)
    only_fast_forwards(monkeypatch)

    code, out, err = sync(capsys, repo, seed)

    assert (code, out) == (1, took_in("1 commit", "fork"))
    assert err.endswith("\norch: git could not merge origin/main into %s - what was taken in from"
                        " fork/%s stands; rerun orch.sh branch sync\n" % (FLOW, FLOW))
    assert not merging(repo.root)
    assert (commit_of(repo.root), base_sha_of(repo.root, FLOW)) == (theirs, sha_before)
    assert remote_tip(repo, remote="fork") == theirs


@pytest.fixture(scope="module")
def unpushed_template(moved_on_template, tmp_path_factory):
    """The unpushed_repo fixture's repositories, built once for the module on
    a copy of moved_on_template, a real sync's push refused by origin: (their
    directory, the checkout's commit, origin's tip of FLOW, origin's main
    tip). The sync's gh fake has a store of its own, never asked, as the flow
    records its base."""
    template, main_tip = moved_on_template
    base = tmp_path_factory.mktemp("unpushed")
    repo = copied_repo(template, base)
    unasked = FakeStore(str(tmp_path_factory.mktemp("unpushed_store")))
    tracking(repo)
    theirs = advance(repo, "theirs.txt", "theirs\n", FLOW)
    ours = committed(repo.root, {"ours.txt": "ours\n"}, "ours")
    hook = rejecting(repo)
    assert subshell(lambda: run_sync(repo, unasked)) == 1
    hook.unlink()
    assert (parents(repo, "HEAD^1"), commit_of(repo.root, "HEAD^2")) == ([ours, theirs], main_tip)
    return base, commit_of(repo.root), theirs, main_tip


@pytest.fixture
def unpushed_repo(unpushed_template, tmp_path):
    """The moved_on fixture's repositories, copied from unpushed_template,
    where FLOW tracks origin's FLOW and holds what a sync whose push failed
    leaves, a merge of origin's FLOW, then one of origin's main: (the Repo,
    the checkout's commit, origin's tip of FLOW, origin's main tip)."""
    template, merged, theirs, main_tip = unpushed_template
    return copied_repo(template, tmp_path), merged, theirs, main_tip


UNPUSHED = stands_unpushed("origin/" + FLOW, "origin/main")


@pytest.mark.parametrize("moved", ["main", FLOW], ids=["base", "copy"])
def test_a_rerun_s_merge_git_could_not_start_names_what_an_earlier_call_left_unpushed(
        unpushed_repo, seed, capsys, monkeypatch, moved):
    repo, merged, _, main_tip = unpushed_repo
    advance(repo, "later.txt", "later\n", moved)
    pushed = remote_tip(repo)
    only_fast_forwards(monkeypatch)

    code, out, err = sync(capsys, repo, seed)

    assert (code, out) == (1, took_in("1 commit"))
    assert err.endswith("\norch: git could not merge origin/%s into %s - %s; rerun orch.sh branch"
                        " sync\n" % (moved, FLOW, UNPUSHED))
    assert not merging(repo.root)
    assert (commit_of(repo.root), base_sha_of(repo.root, FLOW)) == (merged, main_tip)
    assert remote_tip(repo) == pushed


def unreachable(repo, remote="origin"):
    """<remote>'s URL naming no repository: the path it names."""
    missing = repo.root.parent / "missing.git"
    run_git(repo.root, "config", "remote.%s.url" % remote, str(missing))
    return missing


def without_its_base(repo):
    """origin holding no main any more."""
    run_git(repo.origin, "branch", "-m", "main", "trunk")


def without_branch_and_base(repo):
    """origin holding neither FLOW nor main any more."""
    run_git(repo.origin, "update-ref", "-d", "refs/heads/" + FLOW)
    without_its_base(repo)


def dirty(repo):
    """The checkout's tree with an uncommitted change."""
    (repo.root / "a.txt").write_text("dirty\n")


DIRTY = "the working tree is dirty - commit or discard its changes first; "


@pytest.mark.parametrize("spoil, code, failure", [
    (unreachable, 4, "could not fetch %s from origin - " % FLOW),
    (without_its_base, 1, "could not fetch main from origin - "),
    (without_branch_and_base, 1, "could not fetch main from origin - "),
    (dirty, 1, DIRTY),
], ids=["fetch of the copy", "fetch of the base", "copy deleted", "dirty tree"])
def test_a_rerun_that_fails_names_the_merges_an_earlier_call_left_unpushed(
        unpushed_repo, seed, capsys, spoil, code, failure):
    repo, merged, _, main_tip = unpushed_repo
    spoil(repo)

    ended, out, err = sync(capsys, repo, seed)

    assert (ended, out) == (code, "")
    assert err.endswith("orch: %s%s; rerun orch.sh branch sync\n" % (failure, UNPUSHED))
    assert (commit_of(repo.root), base_sha_of(repo.root, FLOW)) == (merged, main_tip)


@pytest.mark.parametrize("read, args, failure", [
    ("resolve_commit", (COPY_REF,), "%s does not resolve to a commit" % COPY_REF),
    ("commits_not_on", ("HEAD",), "git could not compare HEAD with %s" % COPY_REF),
    ("commits_not_on", (COPY_REF,), "git could not compare %s with HEAD" % COPY_REF),
], ids=["fetched tip", "comparison", "comparison with HEAD"])
def test_a_rerun_git_cannot_read_the_copy_for_names_the_merges_left_unpushed(
        unpushed_repo, seed, capsys, read, args, failure):
    repo, merged, _, _ = unpushed_repo

    assert sync_on(capsys, git_failing(repo, read, *args), seed) == (
        1, "", "orch: %s - %s; rerun orch.sh branch sync\n" % (failure, UNPUSHED))
    assert commit_of(repo.root) == merged


def test_a_rerun_git_cannot_count_a_taken_in_merge_for_names_the_merges_left_unpushed(
        unpushed_repo, seed, capsys):
    repo, merged, theirs, _ = unpushed_repo

    code, out, err = sync_on(capsys, git_failing(repo, "commits_not_on", theirs), seed)

    assert (code, out) == (1, "")
    assert err.startswith("orch: git could not compare %s with " % theirs)
    assert err.endswith(" - %s; rerun orch.sh branch sync\n" % UNPUSHED)
    assert commit_of(repo.root) == merged


def test_a_rerun_git_cannot_list_the_unpushed_merges_for_says_nothing_was_synced(
        unpushed_repo, seed, capsys):
    repo, _, _, _ = unpushed_repo

    assert sync_on(capsys, git_failing(repo, "merges_not_on"), seed) == (1, "", (
        "orch: git could not list the merges origin/%s lacks - nothing was synced\n" % FLOW))


def pull_request_merged(repo):
    """origin's main moved on by a merge commit, as a merged pull request
    leaves one, made in the pusher clone: its new tip there."""
    run_git(repo.pusher, "fetch", "-q", "origin")
    run_git(repo.pusher, "checkout", "-q", "-B", "pr", "refs/remotes/origin/main")
    committed(repo.pusher, {"pr.txt": "pr\n"}, "a pull request")
    run_git(repo.pusher, "checkout", "-q", "-B", "main", "refs/remotes/origin/main")
    run_git(repo.pusher, "merge", "-q", "--no-ff", "--no-edit", "pr")
    run_git(repo.pusher, "push", "-q", "origin", "HEAD:refs/heads/main")
    return commit_of(repo.pusher)


def test_a_rerun_after_a_fast_forward_to_the_base_never_names_the_base_s_own_merges(
        repo, seed, capsys):
    # FLOW with no commit of its own, so the sync only fast-forwards it.
    run_git(repo.root, "reset", "-q", "--hard", "refs/remotes/origin/main")
    tracking(repo)
    base_tip = pull_request_merged(repo)
    assert sync_rejected(capsys, repo, seed)[0] == 1
    assert commit_of(repo.root) == base_tip
    dirty(repo)

    assert sync(capsys, repo, seed) == (1, "", "orch: %snothing was synced\n" % DIRTY)


def test_a_rerun_over_a_rewritten_branch_names_the_merges_left_unpushed_and_no_rerun_of_its_own(
        unpushed_repo, seed, capsys):
    repo, merged, theirs, _ = unpushed_repo
    new = replaced(repo, theirs)

    assert sync(capsys, repo, seed) == (1, "", rewrite_refusal(theirs, new, stands=UNPUSHED))
    assert (commit_of(repo.root), remote_tip(repo)) == (merged, new)


# --- --finish --------------------------------------------------------------------------


def resolve(repo):
    """The clash.txt conflict of the merge in progress resolved and
    committed: the merge commit."""
    (repo.root / "clash.txt").write_text("both\n")
    run_git(repo.root, "add", "clash.txt")
    run_git(repo.root, "commit", "-q", "--no-edit")
    return commit_of(repo.root)


def resolved(repo, seed):
    """A conflict's merge resolved and committed, FLOW tracking origin's
    FLOW: (the merge commit, origin's main tip it merged). A test takes
    resolved_repo instead, unless it starts from another history: this builds
    on <repo> as it stands."""
    tracking(repo)
    theirs = conflicted(repo, seed)
    return resolve(repo), theirs


@pytest.fixture(scope="module")
def resolved_template(repo_template, tmp_path_factory):
    """The resolved_repo fixture's repositories, built once for the module by
    resolved on a copy of repo_template: (their directory, the merge commit,
    origin's main tip it merged). The sync's gh fake has a store of its own,
    never asked, as the flow records its base."""
    base = tmp_path_factory.mktemp("resolved")
    unasked = FakeStore(str(tmp_path_factory.mktemp("resolved_store")))
    merge, theirs = resolved(copied_repo(repo_template, base), unasked)
    return base, merge, theirs


@pytest.fixture
def resolved_repo(resolved_template, tmp_path):
    """The repo fixture's repositories, copied from resolved_template, where
    FLOW tracks origin's FLOW and holds a sync's conflicting merge of
    origin's main, resolved and committed, neither finished nor pushed: (the
    Repo, the merge commit, origin's main tip it merged)."""
    template, merge, theirs = resolved_template
    return copied_repo(template, tmp_path), merge, theirs


def test_finish_records_the_merge_s_second_parent_and_pushes_never_fetching_the_base(
        resolved_repo, seed, capsys, elsewhere):
    repo, merge, theirs = resolved_repo
    # origin's main moves on again, fetched, then again, not fetched.
    fetched = advance_fetched(repo, "again.txt", "again\n")
    advance(repo, "unfetched.txt", "unfetched\n")

    assert orch_branch_from_elsewhere(capsys, seed, repo.root, "sync", "--finish") == (
        0, synced(FLOW, theirs), "")
    assert not merging(repo.root)
    assert (commit_of(repo.root), base_sha_of(repo.root, FLOW), state_sha(repo.root)) == (
        merge, theirs, theirs)
    assert remote_tip(repo) == merge
    assert commit_of(repo.root, "refs/remotes/origin/main") == fetched


def test_finish_accepts_fix_commits_above_the_merge(resolved_repo, seed, capsys):
    repo, _, theirs = resolved_repo
    committed(repo.root, {"fixup.txt": "fix\n"}, "resolver fix")
    committed(repo.root, {"fixup.txt": "fix again\n"}, "resolver fix again")

    assert sync(capsys, repo, seed, "--finish") == (0, synced(FLOW, theirs), "")
    assert (base_sha_of(repo.root, FLOW), remote_tip(repo)) == (theirs, commit_of(repo.root))


def test_finish_on_a_chain_holding_no_merge_is_refused(repo, seed, capsys):
    sha_before = base_sha_of(repo.root, FLOW)

    assert sync(capsys, repo, seed, "--finish") == (1, "", (
        "orch: no merge commit on the first-parent chain of %s - nothing to finish; nothing"
        " was synced\n" % FLOW))
    assert base_sha_of(repo.root, FLOW) == sha_before


def test_finish_on_a_merge_whose_second_parent_is_not_on_origin_s_base_is_refused(
        repo, seed, capsys, elsewhere):
    side = run_git(repo.root, "commit-tree", "-p", "HEAD", "-m", "side", "HEAD^{tree}")
    foreign = run_git(repo.root, "commit-tree", "-p", "HEAD", "-p", side, "-m", "foreign merge",
                      "HEAD^{tree}")
    run_git(repo.root, "reset", "-q", "--hard", foreign)
    sha_before = base_sha_of(repo.root, FLOW)

    assert orch_branch_from_elsewhere(capsys, seed, repo.root, "sync", "--finish") == (1, "", (
        "orch: the second parent of the newest merge on %s is not on origin/main - nothing to"
        " finish; nothing was synced\n" % FLOW))
    assert (commit_of(repo.root), base_sha_of(repo.root, FLOW)) == (foreign, sha_before)


def test_finish_while_a_merge_is_in_progress_is_refused(repo, seed, capsys):
    conflicted(repo, seed)
    sha_before = base_sha_of(repo.root, FLOW)

    assert sync(capsys, repo, seed, "--finish") == (1, "", FINISH_MERGING)
    assert merging(repo.root)
    assert base_sha_of(repo.root, FLOW) == sha_before


def test_finish_whose_push_is_rejected_records_the_base_sha_and_a_rerun_pushes(
        resolved_repo, seed, capsys):
    repo, merge, theirs = resolved_repo
    pushed = remote_tip(repo)

    assert sync_rejected(capsys, repo, seed, "--finish") == (1, "", (
        "orch: could not push %s - the merge and base SHA are recorded; rerun orch.sh branch"
        " sync --finish to push: ! [remote rejected] %s -> %s (pre-receive hook declined)\n"
        % (FLOW, FLOW, FLOW)))
    assert (base_sha_of(repo.root, FLOW), remote_tip(repo)) == (theirs, pushed)
    assert sync(capsys, repo, seed, "--finish")[0] == 0
    assert remote_tip(repo) == merge


def test_finish_on_an_unheld_branch_records_its_config_only_and_pushes_nothing(
        resolved_repo, seed, capsys):
    repo, merge, theirs = resolved_repo
    run_git(repo.root, "checkout", "-q", "--no-track", "-b", QUICK, merge)
    record_base(repo.root, QUICK, "main")
    state_before = state_json(repo.root).read_text()

    assert sync(capsys, repo, seed, "--finish") == (0, synced(QUICK, theirs), "")
    assert base_sha_of(repo.root, QUICK) == theirs
    assert state_json(repo.root).read_text() == state_before
    assert remote_tip(repo, QUICK) == ""


def over_a_base_merge(repo):
    """origin's main moved on by a merged pull request, fetched into the
    checkout, and FLOW rebuilt on it: reset onto origin's main, pushed with
    FLOW tracking origin's FLOW, then one commit of its own, its base SHA
    re-recorded as that tip in git config and the flow state: the tip."""
    base_tip = pull_request_merged(repo)
    run_git(repo.root, "fetch", "-q", "origin")
    run_git(repo.root, "reset", "-q", "--hard", base_tip)
    tracking(repo)
    committed(repo.root, {"work.txt": "work\n"}, "work on the branch")
    record_base(repo.root, FLOW, sha=base_tip)
    hold_bsync(repo.root, base_tip)
    return base_tip


def test_finish_never_takes_a_merge_in_the_base_s_history_for_the_branch_s_own(
        repo, seed, capsys):
    base_tip = over_a_base_merge(repo)
    pushed = remote_tip(repo)

    assert sync(capsys, repo, seed, "--finish") == (1, "", (
        "orch: no merge commit on the first-parent chain of %s - nothing to finish; nothing"
        " was synced\n" % FLOW))
    assert (base_sha_of(repo.root, FLOW), state_sha(repo.root)) == (base_tip, base_tip)
    assert remote_tip(repo) == pushed


def test_finish_over_a_merge_in_the_base_s_history_records_the_sync_merge_s_second_parent(
        repo, seed, capsys):
    over_a_base_merge(repo)
    merge, theirs = resolved(repo, seed)

    assert sync(capsys, repo, seed, "--finish") == (0, synced(FLOW, theirs), "")
    assert (base_sha_of(repo.root, FLOW), state_sha(repo.root)) == (theirs, theirs)
    assert remote_tip(repo) == merge


def test_finish_after_an_aborted_later_sync_re_records_the_earlier_sync_merge(
        resolved_repo, seed, capsys):
    repo, _, theirs = resolved_repo
    assert sync(capsys, repo, seed, "--finish")[0] == 0
    # A later sync conflicts, fetching origin's moved-on main, and a human
    # aborts its merge.
    committed(repo.root, {"clash.txt": "ours again\n"}, "clash: ours again")
    advance(repo, "clash.txt", "theirs again\n")
    stopped_unseen(repo, seed)
    run_git(repo.root, "merge", "--abort")

    assert sync(capsys, repo, seed, "--finish") == (0, synced(FLOW, theirs), "")
    assert (base_sha_of(repo.root, FLOW), state_sha(repo.root)) == (theirs, theirs)


def test_finish_with_no_origin_base_ref_is_refused_before_the_search(repo, seed, capsys):
    # One commit ahead of origin's FLOW, so a wrong push would move it.
    tracking(repo)
    committed(repo.root, {"ahead.txt": "ahead\n"}, "ahead of origin")
    run_git(repo.root, "update-ref", "-d", "refs/remotes/origin/main")
    sha_before, pushed = base_sha_of(repo.root, FLOW), remote_tip(repo)

    assert sync(capsys, repo, seed, "--finish") == (1, "", (
        "orch: origin/main does not resolve - nothing to finish; nothing was synced\n"))
    assert (base_sha_of(repo.root, FLOW), state_sha(repo.root)) == (sha_before, sha_before)
    assert remote_tip(repo) == pushed


# --- --finish after a resolved merge of the remote's copy ------------------------------


def copy_resolved(repo, seed, remote="origin"):
    """FLOW, tracking <remote>'s, clashes with it, a sync stops on the
    conflict, its output discarded, and its merge is resolved and committed:
    (the merge commit, <remote>'s tip it merged). A test of origin's copy
    takes copy_resolved_repo instead. One of a fork's builds its state here:
    copied_origin re-points only origin in the clones it copies, so a copied
    fork template would push into the template's own fork."""
    tracking(repo, remote)
    _, theirs = copy_clashing(repo, remote)
    stopped_unseen(repo, seed)
    return resolve(repo), theirs


@pytest.fixture(scope="module")
def copy_resolved_template(repo_template, tmp_path_factory):
    """The copy_resolved_repo fixture's repositories, built once for the
    module by copy_resolved on a copy of repo_template: (their directory, the
    merge commit, origin's tip of FLOW it merged). The sync's gh fake has a
    store of its own, never asked, as the flow records its base."""
    base = tmp_path_factory.mktemp("copy_resolved")
    unasked = FakeStore(str(tmp_path_factory.mktemp("copy_resolved_store")))
    merge, theirs = copy_resolved(copied_repo(repo_template, base), unasked)
    return base, merge, theirs


@pytest.fixture
def copy_resolved_repo(copy_resolved_template, tmp_path):
    """The repo fixture's repositories, copied from copy_resolved_template,
    where FLOW tracks origin's FLOW and holds a sync's conflicting merge of
    it, resolved and committed, neither finished nor pushed: (the Repo, the
    merge commit, origin's tip of FLOW it merged)."""
    template, merge, theirs = copy_resolved_template
    return copied_repo(template, tmp_path), merge, theirs


def test_finish_after_the_remote_s_copy_takes_in_what_is_new_there_then_merges_the_base(
        repo, seed, capsys):
    _, theirs = copy_resolved(repo, seed, "fork")
    fixed = committed(repo.root, {"fixup.txt": "fix\n"}, "resolver fix")
    newer = advance(repo, "newer.txt", "newer\n", FLOW, "fork")
    main_tip = advance(repo, "moved.txt", "moved\n")

    assert sync(capsys, repo, seed, "--finish") == (
        0, took_in("1 commit", "fork") * 2 + synced(FLOW, main_tip), "")
    assert commit_of(repo.root, "HEAD^2") == main_tip
    assert parents(repo, "HEAD^1") == [fixed, newer]
    assert (base_sha_of(repo.root, FLOW), state_sha(repo.root)) == (main_tip, main_tip)
    assert landed(repo, newer, "fork") and landed(repo, theirs, "fork")


def test_finish_after_the_remote_s_copy_stops_on_a_conflict_with_the_base_and_finishes_that(
        copy_resolved_repo, seed, capsys):
    repo, merge, theirs = copy_resolved_repo
    main_tip = advance(repo, "clash.txt", "main's\n")
    sha_before = base_sha_of(repo.root, FLOW)

    assert sync(capsys, repo, seed, "--finish") == (3, took_in("1 commit"), CONFLICT)
    assert (commit_of(repo.root), commit_of(repo.root, "MERGE_HEAD")) == (merge, main_tip)
    assert (base_sha_of(repo.root, FLOW), remote_tip(repo)) == (sha_before, theirs)
    resolve(repo)
    # The base is merged on top of the unpushed merge by now.
    assert sync(capsys, repo, seed, "--finish") == (
        0, took_in("1 commit") + synced(FLOW, main_tip), "")
    assert landed(repo, theirs)


def test_finish_after_the_remote_s_copy_stops_on_a_second_conflict_with_it(
        copy_resolved_repo, seed, capsys):
    repo, merge, _ = copy_resolved_repo
    newer = advance(repo, "clash.txt", "theirs again\n", FLOW)

    assert sync(capsys, repo, seed, "--finish") == (3, took_in("1 commit"), copy_conflict())
    assert (commit_of(repo.root), commit_of(repo.root, "MERGE_HEAD")) == (merge, newer)
    assert remote_tip(repo) == newer


def test_finish_prints_the_line_again_after_a_failed_push_until_the_merge_is_on_the_remote(
        copy_resolved_repo, seed, capsys):
    repo, _, theirs = copy_resolved_repo
    main_tip = advance_fetched(repo, "moved.txt", "moved\n")
    unpushed = sync_rejected(capsys, repo, seed, "--finish")

    assert (unpushed[:2], commit_of(repo.root, "HEAD^2")) == ((1, took_in("1 commit")), main_tip)
    assert sync(capsys, repo, seed, "--finish") == (
        0, took_in("1 commit") + synced(FLOW, main_tip), "")
    assert landed(repo, theirs)
    assert sync(capsys, repo, seed, "--finish") == (0, synced(FLOW, main_tip), "")


def test_finish_after_the_remote_s_copy_keeps_the_merge_when_the_base_cannot_be_fetched(
        repo, seed, capsys):
    merge, theirs = copy_resolved(repo, seed, "fork")
    newer = advance(repo, "newer.txt", "newer\n", FLOW, "fork")
    sha_before = base_sha_of(repo.root, FLOW)
    unreachable(repo)

    code, out, err = sync(capsys, repo, seed, "--finish")

    assert (code, out) == (4, "")
    assert err.endswith("\norch: could not fetch main from origin - %s\n"
                        % unpushed_resolution("fork/" + FLOW))
    assert (commit_of(repo.root), commit_of(repo.root, "HEAD^2")) == (merge, theirs)
    assert (base_sha_of(repo.root, FLOW), remote_tip(repo, remote="fork")) == (sha_before, newer)


def test_finish_after_the_remote_s_copy_names_what_stands_when_git_could_not_merge_the_base(
        copy_resolved_repo, seed, capsys, monkeypatch):
    repo, merge, theirs = copy_resolved_repo
    advance_fetched(repo, "moved.txt", "moved\n")
    sha_before = base_sha_of(repo.root, FLOW)
    only_fast_forwards(monkeypatch)

    code, out, err = sync(capsys, repo, seed, "--finish")

    assert (code, out) == (1, took_in("1 commit"))
    assert err.endswith("\norch: git could not merge origin/main into %s - %s\n"
                        % (FLOW, unpushed_resolution("origin/" + FLOW)))
    assert (commit_of(repo.root), base_sha_of(repo.root, FLOW)) == (merge, sha_before)
    assert remote_tip(repo) == theirs


@pytest.mark.parametrize("moved", ["main", FLOW], ids=["base", "copy"])
def test_finish_over_a_merge_pushed_by_hand_says_it_stands_never_that_it_is_not_pushed(
        copy_resolved_repo, seed, capsys, monkeypatch, moved):
    repo, _, _ = copy_resolved_repo
    run_git(repo.root, "push", "-q", "origin", FLOW)
    committed(repo.root, {"ours.txt": "ours\n"}, "ours")
    advance(repo, "later.txt", "later\n", moved)
    pushed = remote_tip(repo)
    only_fast_forwards(monkeypatch)

    code, out, err = sync(capsys, repo, seed, "--finish")

    assert (code, out) == (1, "")
    assert err.endswith("\norch: git could not merge origin/%s into %s - the resolved merge stands;"
                        " rerun orch.sh branch sync --finish\n" % (moved, FLOW))
    assert remote_tip(repo) == pushed


def test_finish_after_the_remote_s_copy_refuses_a_dirty_tree_naming_the_resolved_merge(
        copy_resolved_repo, seed, capsys):
    repo, merge, theirs = copy_resolved_repo
    dirty(repo)

    assert sync(capsys, repo, seed, "--finish") == (
        1, "", "orch: %s%s\n" % (DIRTY, unpushed_resolution("origin/" + FLOW)))
    assert (commit_of(repo.root), remote_tip(repo)) == (merge, theirs)


def test_finish_over_a_dirty_tree_and_a_merge_pushed_by_hand_says_the_merge_stands(
        copy_resolved_repo, seed, capsys):
    repo, _, _ = copy_resolved_repo
    run_git(repo.root, "push", "-q", "origin", FLOW)
    dirty(repo)

    assert sync(capsys, repo, seed, "--finish") == (1, "", (
        "orch: %sthe resolved merge stands; rerun orch.sh branch sync --finish\n" % DIRTY))


def test_finish_on_a_merge_of_a_commit_on_the_remote_s_copy_never_its_tip_is_refused(
        repo, seed, capsys):
    tracking(repo)
    never_tip, theirs = never_a_tip(repo)
    run_git(repo.root, "merge", "-q", "--no-ff", "--no-edit", never_tip)
    merge, sha_before = commit_of(repo.root), base_sha_of(repo.root, FLOW)

    assert sync(capsys, repo, seed, "--finish") == (1, "", (
        "orch: the second parent of the newest merge on %s is not on origin/main, nor a tip this"
        " clone has seen origin/%s at - nothing to finish; nothing was synced\n" % (FLOW, FLOW)))
    assert (commit_of(repo.root), base_sha_of(repo.root, FLOW)) == (merge, sha_before)
    assert remote_tip(repo) == theirs


# --- --finish and what changed on the remote's copy meanwhile --------------------------


# A resolved merge of origin's main and one of origin's FLOW, by the fixture
# that hands each out.
RESOLVED_KINDS = pytest.mark.parametrize("resolved_kind", ["resolved_repo", "copy_resolved_repo"],
                                         ids=["base", "copy"])

# What each of them merged, as a message names it.
RESOLVED_SOURCE = {"resolved_repo": "origin/main", "copy_resolved_repo": "origin/" + FLOW}


@RESOLVED_KINDS
def test_finish_refuses_a_branch_reset_to_an_older_commit_meanwhile(
        request, seed, capsys, resolved_kind):
    repo, merge, _ = request.getfixturevalue(resolved_kind)
    dropped, sha_before = remote_tip(repo), base_sha_of(repo.root, FLOW)
    # The commit FLOW was cut from: the stopped sync recorded no newer one.
    older = sha_before
    run_git(repo.pusher, "push", "-q", "--force", "origin", "%s:refs/heads/%s" % (older, FLOW))

    stands = stands_unpushed(RESOLVED_SOURCE[resolved_kind])
    assert sync(capsys, repo, seed, "--finish") == (
        1, "", rewrite_refusal(dropped, older, stands=stands))
    assert (commit_of(repo.root), base_sha_of(repo.root, FLOW)) == (merge, sha_before)
    assert remote_tip(repo) == older


@RESOLVED_KINDS
def test_finish_refuses_a_failed_fetch_of_the_branch_recording_and_pushing_nothing(
        request, seed, capsys, resolved_kind):
    repo, merge, _ = request.getfixturevalue(resolved_kind)
    pushed, sha_before = remote_tip(repo), base_sha_of(repo.root, FLOW)
    unreachable(repo)

    code, out, err = sync(capsys, repo, seed, "--finish")

    assert (code, out) == (4, "")
    assert err.endswith("\norch: could not fetch %s from origin - %s\n"
                        % (FLOW, unpushed_resolution(RESOLVED_SOURCE[resolved_kind])))
    assert (commit_of(repo.root), base_sha_of(repo.root, FLOW)) == (merge, sha_before)
    assert remote_tip(repo) == pushed


@RESOLVED_KINDS
def test_finish_where_git_cannot_compare_the_branch_with_its_copy_names_the_resolved_merge(
        request, seed, capsys, resolved_kind):
    repo, merge, _ = request.getfixturevalue(resolved_kind)
    sha_before = base_sha_of(repo.root, FLOW)

    assert sync_on(capsys, git_failing(repo, "commits_not_on", "HEAD"), seed, "--finish") == (
        1, "", "orch: git could not compare HEAD with %s - %s\n"
        % (COPY_REF, unpushed_resolution(RESOLVED_SOURCE[resolved_kind])))
    assert (commit_of(repo.root), base_sha_of(repo.root, FLOW)) == (merge, sha_before)


@RESOLVED_KINDS
def test_finish_where_git_cannot_list_the_unpushed_merges_says_the_resolved_merge_stands(
        request, seed, capsys, resolved_kind):
    repo, merge, _ = request.getfixturevalue(resolved_kind)
    sha_before = base_sha_of(repo.root, FLOW)

    assert sync_on(capsys, git_failing(repo, "merges_not_on"), seed, "--finish") == (1, "", (
        "orch: git could not list the merges origin/%s lacks - the resolved merge stands; rerun"
        " orch.sh branch sync --finish\n" % FLOW))
    assert (commit_of(repo.root), base_sha_of(repo.root, FLOW)) == (merge, sha_before)


def test_finish_after_the_base_takes_in_the_branch_s_new_commits_never_fetching_the_base(
        resolved_repo, seed, capsys):
    repo, merge, main_tip = resolved_repo
    newer = advance(repo, "newer.txt", "newer\n", FLOW)
    advance(repo, "unfetched.txt", "unfetched\n")

    assert sync(capsys, repo, seed, "--finish") == (
        0, took_in("1 commit") + synced(FLOW, main_tip), "")
    assert parents(repo) == [merge, newer]
    assert (base_sha_of(repo.root, FLOW), state_sha(repo.root)) == (main_tip, main_tip)
    assert commit_of(repo.root, "refs/remotes/origin/main") == main_tip
    assert landed(repo, newer)


def test_finish_after_the_base_stops_on_a_conflict_with_the_branch_s_new_commits(
        resolved_repo, seed, capsys):
    repo, merge, main_tip = resolved_repo
    newer = advance(repo, "clash.txt", "theirs again\n", FLOW)

    assert sync(capsys, repo, seed, "--finish") == (3, "", copy_conflict())
    assert (commit_of(repo.root), commit_of(repo.root, "MERGE_HEAD")) == (merge, newer)
    assert (base_sha_of(repo.root, FLOW), state_sha(repo.root)) == (main_tip, main_tip)
    assert remote_tip(repo) == newer


def test_finish_after_the_base_names_what_stands_when_git_could_not_merge_the_new_commits(
        resolved_repo, seed, capsys, monkeypatch):
    repo, merge, main_tip = resolved_repo
    newer = advance(repo, "newer.txt", "newer\n", FLOW)
    only_fast_forwards(monkeypatch)

    code, out, err = sync(capsys, repo, seed, "--finish")

    assert (code, out) == (1, "")
    assert err.endswith("\norch: git could not merge origin/%s into %s - the resolved merge and"
                        " base SHA stand; rerun orch.sh branch sync --finish\n"
                        % (FLOW, FLOW))
    assert (commit_of(repo.root), base_sha_of(repo.root, FLOW)) == (merge, main_tip)
    assert remote_tip(repo) == newer


def test_finish_after_the_base_refuses_a_dirty_tree_with_commits_to_take_in(
        resolved_repo, seed, capsys):
    repo, merge, _ = resolved_repo
    sha_before = base_sha_of(repo.root, FLOW)
    newer = advance(repo, "newer.txt", "newer\n", FLOW)
    dirty(repo)

    assert sync(capsys, repo, seed, "--finish") == (
        1, "", "orch: %s%s\n" % (DIRTY, unpushed_resolution("origin/main")))
    assert (commit_of(repo.root), base_sha_of(repo.root, FLOW)) == (merge, sha_before)
    assert remote_tip(repo) == newer


def test_finish_after_the_base_pushes_over_a_dirty_tree_with_nothing_to_take_in(
        resolved_repo, seed, capsys):
    repo, merge, main_tip = resolved_repo
    pushed = remote_tip(repo)
    dirty(repo)

    assert sync(capsys, repo, seed, "--finish") == (0, synced(FLOW, main_tip), "")
    assert (remote_tip(repo), (repo.root / "a.txt").read_text()) == (merge, "dirty\n")
    assert landed(repo, pushed)


# --- the branch moving on its remote during the sync -----------------------------------


def sync_through_hooks(capsys, repo, seed, *argv, **hooks):
    """`orch.sh branch sync <argv>` in the checkout on an InterceptingGit
    with <hooks>: (exit, stdout, stderr)."""
    return sync_on(capsys, InterceptingGit(str(repo.root), **hooks), seed, *argv)


def sync_while(capsys, repo, seed, moves, *argv):
    """`orch.sh branch sync <argv>` in the checkout, the next of <moves>,
    callables a test gives, run just before each of its pushes until none is
    left - a push made from another clone in the moment before the sync's
    own: (exit, stdout, stderr)."""
    def moved_then_pushed(land):
        if moves:
            moves.pop(0)()
        return land()

    return sync_through_hooks(capsys, repo, seed, *argv, push_through=moved_then_pushed)


def test_a_branch_moved_once_during_a_sync_ends_in_a_landed_push_holding_both_sides(
        moved_on, seed, capsys):
    repo, main_tip = moved_on
    tracking(repo, "fork")
    committed(repo.root, {"ours.txt": "ours\n"}, "ours")
    advance(repo, "before.txt", "before\n", FLOW, "fork")

    def move():
        advance(repo, "one.txt", "one\n", FLOW, "fork")
        advance(repo, "two.txt", "two\n", FLOW, "fork")

    # The retry's line counts its own commits, the first line never repeated.
    assert sync_while(capsys, repo, seed, [move]) == (
        0, took_in("1 commit", "fork") + took_in("2 commits", "fork") + synced(FLOW, main_tip), "")
    assert commit_of(repo.root, "HEAD^1^2") == main_tip
    assert commit_of(repo.root, "HEAD^2") == commit_of(repo.pusher)
    assert (base_sha_of(repo.root, FLOW), state_sha(repo.root)) == (main_tip, main_tip)
    assert landed(repo, commit_of(repo.pusher), "fork")


def test_a_push_landing_after_the_sync_s_own_has_begun_is_taken_in_too(repo, seed, capsys):
    # The pre-push hook runs once git has read origin's refs, so origin itself
    # refuses the sync's push: a [remote rejected], no (fetch first).
    tracking(repo)
    committed(repo.root, {"ours.txt": "ours\n"}, "ours")
    on_remote_tip(repo.pusher, FLOW)
    theirs = committed(repo.pusher, {"theirs.txt": "theirs\n"}, "theirs")
    hook = repo.root / ".git" / "hooks" / "pre-push"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text("#!/bin/sh\nrm \"$0\"\nunset GIT_DIR\ngit -C '%s' push -q origin '%s'\n"
                    % (repo.pusher, FLOW))
    hook.chmod(0o755)

    assert sync(capsys, repo, seed) == (
        0, took_in("1 commit") + synced(FLOW, tip(repo.root, "main")), "")
    assert commit_of(repo.root, "HEAD^2") == theirs and landed(repo, theirs)


@RESOLVED_KINDS
def test_a_branch_moved_once_during_a_finish_ends_in_a_landed_push_holding_both_sides(
        request, seed, capsys, resolved_kind):
    repo, merge, _ = request.getfixturevalue(resolved_kind)
    moves = [lambda: advance(repo, "newer.txt", "newer\n", FLOW)]

    code, out, err = sync_while(capsys, repo, seed, moves, "--finish")

    newer = commit_of(repo.pusher)
    # The resolved merge of the remote's copy has its own line, once.
    lines = took_in("1 commit") * (2 if resolved_kind == "copy_resolved_repo" else 1)
    assert (code, out, err) == (0, lines + synced(FLOW, base_sha_of(repo.root, FLOW)), "")
    assert parents(repo) == [merge, newer] and landed(repo, newer)


def moves_on_every_try(repo):
    """One move of origin's FLOW for each push of a sync that spends its
    retries, and one too many."""
    return [lambda n=n: advance(repo, "try%d.txt" % n, "try\n", FLOW) for n in range(5)]


@pytest.mark.parametrize("argv", [(), ("--finish",)], ids=["plain", "finish"])
def test_a_branch_moving_on_every_try_stops_after_3_retries_and_a_rerun_starts_afresh(
        resolved_repo, seed, capsys, argv):
    repo, _, main_tip = resolved_repo
    moves = moves_on_every_try(repo)
    command = " ".join(("orch.sh branch sync",) + argv)

    assert sync_while(capsys, repo, seed, moves, *argv) == (1, took_in("1 commit") * 3, (
        "orch: could not push %s - it kept moving on origin, through 3 retries; the merges and"
        " base SHA are recorded; rerun %s\n" % (FLOW, command)))
    # The first push and 3 retries; the last move is not taken in.
    theirs = commit_of(repo.pusher)
    assert (len(moves), remote_tip(repo)) == (1, theirs)
    assert commit_of(repo.root, "HEAD^2") == commit_of(repo.pusher, "HEAD^")
    assert (base_sha_of(repo.root, FLOW), state_sha(repo.root)) == (main_tip, main_tip)
    # One more move, on the rerun's first push, still leaves it retries.
    assert sync_while(capsys, repo, seed, moves, *argv) == (
        0, took_in("1 commit") * 5 + synced(FLOW, main_tip), "")
    assert landed(repo, theirs) and landed(repo, commit_of(repo.pusher))


def test_a_push_rejected_for_another_reason_uses_no_retry_the_merge_and_base_sha_standing(
        moved_on, seed, capsys):
    repo, new_tip = moved_on
    tracking(repo)
    pushed = remote_tip(repo)
    # The hook would be gone by a second push.
    hook = rejecting(repo)
    moves = [lambda: None, hook.unlink]

    code, out, err = sync_while(capsys, repo, seed, moves)

    assert (code, out, moves) == (1, "", [hook.unlink])
    assert err == ("orch: could not push %s - the merge and base SHA are recorded; rerun orch.sh"
                   " branch sync to push: ! [remote rejected] %s -> %s (pre-receive hook"
                   " declined)\n" % (FLOW, FLOW, FLOW))
    assert (commit_of(repo.root, "HEAD^2"), base_sha_of(repo.root, FLOW), state_sha(repo.root)) == (
        new_tip, new_tip, new_tip)
    assert remote_tip(repo) == pushed


def test_the_base_moving_during_a_sync_uses_no_retry_and_waits_for_a_later_sync(
        moved_on, seed, capsys):
    repo, main_tip = moved_on
    tracking(repo)
    pushed = remote_tip(repo)
    moves = [lambda: advance(repo, "later.txt", "later\n"), lambda: None]

    assert sync_while(capsys, repo, seed, moves) == (0, synced(FLOW, main_tip), "")
    assert (len(moves), commit_of(repo.root, "HEAD^2")) == (1, main_tip)
    assert base_sha_of(repo.root, FLOW) == main_tip
    assert landed(repo, pushed)


# --- a retry that cannot go on ---------------------------------------------------------


STANDS = "the merges and base SHA are recorded"


def stopped_at_a_retry(capsys, repo, seed, main_tip, move, *argv):
    """`orch.sh branch sync <argv>` whose first push <move> gets rejected and
    which pushes no more, the base merged and recorded: (exit, stdout,
    stderr)."""
    moves = [move, lambda: None]
    stopped = sync_while(capsys, repo, seed, moves, *argv)
    assert len(moves) == 1
    assert commit_of(repo.root, "HEAD^2") == main_tip
    assert (base_sha_of(repo.root, FLOW), state_sha(repo.root)) == (main_tip, main_tip)
    return stopped


def test_a_conflict_at_a_retry_exits_3_leaving_its_merge_in_progress(moved_on, seed, capsys):
    repo, main_tip = moved_on
    tracking(repo)
    committed(repo.root, {"clash.txt": "ours\n"}, "clash: ours")

    assert stopped_at_a_retry(
        capsys, repo, seed, main_tip, lambda: advance(repo, "clash.txt", "theirs\n", FLOW)) == (
        3, "", copy_conflict())
    theirs = commit_of(repo.pusher)
    assert (commit_of(repo.root, "MERGE_HEAD"), remote_tip(repo)) == (theirs, theirs)


def test_a_rewrite_found_at_a_retry_is_refused_never_pushing_the_dropped_commits_back(
        moved_on, seed, capsys):
    repo, main_tip = moved_on
    tracking(repo)
    dropped = commit_of(repo.root)

    stopped = stopped_at_a_retry(capsys, repo, seed, main_tip, lambda: replaced(repo, dropped))

    new = commit_of(repo.pusher)
    assert stopped == (1, "", rewrite_refusal(dropped, new, stands=STANDS))
    assert remote_tip(repo) == new


def test_a_failed_fetch_of_the_branch_at_a_retry_names_the_push_s_failure_too(
        moved_on, seed, capsys):
    repo, main_tip = moved_on
    tracking(repo, "fork")
    fork = bare_of(repo, "fork")

    def move():
        advance(repo, "theirs.txt", "theirs\n", FLOW, "fork")
        # Pushes still reach the fork; fetches no longer do.
        run_git(repo.root, "config", "remote.fork.pushurl", str(fork))
        unreachable(repo, "fork")

    code, out, err = stopped_at_a_retry(capsys, repo, seed, main_tip, move)

    assert (code, out) == (4, "")
    # git pads the rejected ref's line to its table's width.
    assert " ".join(err.split()).endswith(
        " orch: could not fetch %s from fork - the push failed (! [rejected] %s -> %s (fetch"
        " first)); %s; rerun orch.sh branch sync" % (FLOW, FLOW, FLOW, STANDS))
    assert remote_tip(repo, remote="fork") == commit_of(repo.pusher)


def moved_and_failing(repo, monkeypatch, read, *args):
    """A move of origin's FLOW, from which on every adapter's <read> is
    failing_read's: the sync's own reads up to its first push succeed."""
    def move():
        advance(repo, "theirs.txt", "theirs\n", FLOW)
        monkeypatch.setattr(Git, read, failing_read(read, *args))
    return move


@pytest.mark.parametrize("argv", [(), ("--finish",)], ids=["plain", "finish"])
def test_a_retry_git_cannot_compare_the_branch_with_its_copy_for_names_the_rerun(
        resolved_repo, seed, capsys, monkeypatch, argv):
    repo, _, main_tip = resolved_repo
    move = moved_and_failing(repo, monkeypatch, "commits_not_on", "HEAD")

    assert stopped_at_a_retry(capsys, repo, seed, main_tip, move, *argv) == (1, "", (
        "orch: git could not compare HEAD with %s - %s; rerun %s\n"
        % (COPY_REF, STANDS, " ".join(("orch.sh branch sync",) + argv))))
    assert remote_tip(repo) == commit_of(repo.pusher)


def test_a_fetched_tip_that_does_not_resolve_at_a_retry_names_the_push_s_failure_too(
        moved_on, seed, capsys, monkeypatch):
    repo, main_tip = moved_on
    tracking(repo)
    move = moved_and_failing(repo, monkeypatch, "resolve_commit", COPY_REF)

    code, out, err = stopped_at_a_retry(capsys, repo, seed, main_tip, move)

    assert (code, out) == (1, "")
    # git pads the rejected ref's line to its table's width.
    assert " ".join(err.split()) == (
        "orch: %s does not resolve to a commit - the push failed (! [rejected] %s -> %s (fetch"
        " first)); %s; rerun orch.sh branch sync" % (COPY_REF, FLOW, FLOW, STANDS))
    assert remote_tip(repo) == commit_of(repo.pusher)


def test_a_merge_git_could_not_start_at_a_retry_exits_1_keeping_what_was_merged(
        moved_on, seed, capsys, monkeypatch):
    repo, main_tip = moved_on
    tracking(repo)

    def move():
        advance(repo, "theirs.txt", "theirs\n", FLOW)
        only_fast_forwards(monkeypatch)

    code, out, err = stopped_at_a_retry(capsys, repo, seed, main_tip, move)

    assert (code, out) == (1, "")
    assert err.endswith("\norch: git could not merge origin/%s into %s - %s; rerun orch.sh branch"
                        " sync\n" % (FLOW, FLOW, STANDS))
    assert not merging(repo.root)
    assert remote_tip(repo) == commit_of(repo.pusher)


def test_a_tree_made_dirty_before_a_retry_is_refused_keeping_what_was_merged(
        moved_on, seed, capsys):
    repo, main_tip = moved_on
    tracking(repo)

    def move():
        advance(repo, "theirs.txt", "theirs\n", FLOW)
        dirty(repo)

    assert stopped_at_a_retry(capsys, repo, seed, main_tip, move) == (1, "", (
        "orch: %s%s; rerun orch.sh branch sync\n" % (DIRTY, STANDS)))
    assert remote_tip(repo) == commit_of(repo.pusher)


# --- refusals --------------------------------------------------------------------------


def test_a_dirty_tree_is_refused_moving_nothing(moved_on, seed, capsys, elsewhere):
    repo, _ = moved_on
    before, sha_before = commit_of(repo.root), base_sha_of(repo.root, FLOW)
    dirty(repo)

    assert orch_branch_from_elsewhere(capsys, seed, repo.root, "sync") == (
        1, "", "orch: %snothing was synced\n" % DIRTY)
    assert (commit_of(repo.root), base_sha_of(repo.root, FLOW)) == (before, sha_before)
    assert (repo.root / "a.txt").read_text() == "dirty\n"


def test_a_dirty_tree_on_a_branch_with_no_remote_copy_names_no_earlier_sync_s_merge(
        moved_on, seed, capsys):
    repo, main_tip = moved_on
    assert sync(capsys, repo, seed) == (0, synced(FLOW, main_tip), "")
    dirty(repo)

    assert sync(capsys, repo, seed) == (1, "", "orch: %snothing was synced\n" % DIRTY)


def test_a_failed_fetch_is_refused_with_git_s_stderr_never_merging_the_local_base(
        repo, seed, capsys):
    run_git(repo.root, "checkout", "-q", "main")
    committed(repo.root, {"local.txt": "local\n"}, "local main only")
    run_git(repo.root, "checkout", "-q", FLOW)
    before, sha_before = commit_of(repo.root), base_sha_of(repo.root, FLOW)
    missing = unreachable(repo)

    code, out, err = sync(capsys, repo, seed)
    assert (code, out) == (4, "")
    assert err.startswith("fatal: '%s' does not appear to be a git repository\n" % missing)
    assert err.endswith("\norch: could not fetch main from origin - nothing was synced\n")
    assert (commit_of(repo.root), base_sha_of(repo.root, FLOW)) == (before, sha_before)


# --- from another process directory ----------------------------------------------------


def test_a_held_flow_recording_no_base_syncs_from_another_directory_with_the_checkout_s_default(
        repo, seed, capsys, elsewhere):
    # The handed checkout's origin/HEAD names uat; the process's repository
    # has no origin, so its own default branch would be main.
    uat_tip = uat_apart(repo)
    run_git(repo.root, "fetch", "-q", "origin")
    run_git(repo.root, "remote", "set-head", "origin", "uat")
    hold_flow(repo.root, slug="bsync", issue=11, phase="implement", base="", branch=FLOW,
              base_sha="")

    assert orch_branch_from_elsewhere(capsys, seed, repo.root, "sync") == (
        0, "%s synced with origin/uat at %s\n" % (FLOW, uat_tip), "")
    assert commit_of(repo.root, "HEAD^2") == uat_tip


@pytest.mark.parametrize("argv,refusal", [((), MERGING), (("--finish",), FINISH_MERGING)],
                         ids=["plain", "finish"])
def test_a_merge_in_progress_in_the_handed_checkout_is_refused_from_another_directory(
        repo, seed, capsys, elsewhere, argv, refusal):
    run_git(repo.root, "checkout", "-q", "-b", "other", "refs/remotes/origin/main")
    committed(repo.root, {"other.txt": "other\n"}, "other side")
    run_git(repo.root, "checkout", "-q", FLOW)
    committed(repo.root, {"other.txt": "mine\n"}, "mine")
    git_of(repo.root, "merge", "-q", "--no-edit", "refs/heads/other")

    assert orch_branch_from_elsewhere(capsys, seed, repo.root, "sync", *argv) == (1, "", refusal)
    assert merging(repo.root)


# --- refusals before any fetch or merge ------------------------------------------------


class RecordingGit(FakeGit):
    """FakeGit keeping in <sent>, in order, each merge and push asked of it:
    the checkout's merge and origin are the boundary, so what reached them is
    the sync's behaviour."""

    def __init__(self, **config):
        super().__init__(**config)
        self.sent = []

    def merge_no_edit(self, ref):
        self.sent.append(("merge", ref))
        return super().merge_no_edit(ref)

    def push(self, remote, refspec):
        self.sent.append(("push", remote, refspec))
        return super().push(remote, refspec)


def ready_to_sync(root, branch):
    """A RecordingGit at <root> on <branch>, clean, recording base main and
    base SHA b0 and tracking its own name on origin, where origin's copy has
    nothing new and a plain sync's fetches, merge and push of origin's main
    tip t1 would each succeed."""
    git = RecordingGit(toplevel=str(root), local_config={
        "branch.%s.orchestrator-base" % branch: "main",
        "branch.%s.orchestrator-base-sha" % branch: "b0",
        "branch.%s.remote" % branch: "origin",
        "branch.%s.merge" % branch: "refs/heads/" + branch})
    at_root = git.at(str(root))
    at_root.seed("current_branch", answer=branch)
    at_root.seed("merge_in_progress", answer=False)
    at_root.seed("status", answer="")
    copy = "refs/remotes/origin/" + branch
    at_root.seed("fetch_remote_branch", "origin", branch, answer=None)
    at_root.seed("commits_not_on", "HEAD", copy, answer=[])
    at_root.seed("commits_not_on", copy, "HEAD", answer=[])
    at_root.seed("merges_not_on", "HEAD", copy, answer=[])
    at_root.seed("fetch_branch", "main", answer=None)
    at_root.seed("resolve_commit", "refs/remotes/origin/main", answer="t1")
    at_root.seed("merge_no_edit", "refs/remotes/origin/main", answer=None)
    at_root.seed("push", "origin", "refs/heads/%s:refs/heads/%s" % (branch, branch), answer=None)
    return git


def test_a_detached_head_is_refused_saying_nothing_was_synced(tmp_path, seed, capsys):
    hold_bsync(tmp_path, "b0")
    git = ready_to_sync(tmp_path, FLOW)
    git.at(str(tmp_path)).seed("current_branch", answer=None)

    assert sync_on(capsys, git, seed) == (
        1, "", "orch: not on a branch (detached HEAD) - nothing was synced\n")
    assert git.sent == []


def test_a_branch_recording_no_base_is_refused_even_with_a_base_setting(tmp_path, seed, capsys):
    hold_bsync(tmp_path, "b0")
    git = ready_to_sync(tmp_path, "feature/hand-made")
    git.config_unset("local", "branch.feature/hand-made.orchestrator-base")
    bare = sync_on(capsys, git, seed)
    git.config_set("local", "orchestrator.base", "main")

    assert (bare, sync_on(capsys, git, seed)) == (
        (1, "", NOT_MADE % "feature/hand-made"),) * 2
    assert (git.sent, branch_record(git, "feature/hand-made").base_sha) == ([], "b0")


def test_a_branch_recorded_as_its_own_base_is_refused(tmp_path, seed, capsys):
    hold_bsync(tmp_path, "b0")
    git = ready_to_sync(tmp_path, "main")

    assert sync_on(capsys, git, seed) == (
        1, "", "orch: main is its own base branch - nothing was synced\n")
    assert (git.sent, branch_record(git, "main").base_sha) == ([], "b0")


def test_a_ticket_branch_is_refused_as_no_plugin_made_branch_to_sync(tmp_path, seed, capsys):
    hold_bsync(tmp_path, "b0")
    git = ready_to_sync(tmp_path, "feature/ticketed")
    git.config_unset("local", "branch.feature/ticketed.orchestrator-base")
    git.config_set("local", "branch.feature/ticketed.orchestrator-ticket-parent", "main")

    assert sync_on(capsys, git, seed) == (1, "", NOT_MADE % "feature/ticketed")
    assert git.sent == []


def test_an_unreadable_state_json_is_refused(tmp_path, seed, capsys):
    write(tmp_path, ".orchestrator/state.json", raw="{ not json\n")
    git = ready_to_sync(tmp_path, FLOW)

    assert sync_on(capsys, git, seed) == (
        1, "", "orch: state.json cannot be read - run orch.sh doctor --flow\n")
    assert git.sent == []


def test_a_git_config_git_cannot_read_is_refused_merging_recording_and_pushing_nothing(
        tmp_path, seed, capsys):
    # Only global unreadable: a held branch's base is the flow's, so the
    # upstream reads are what dies.
    hold_bsync(tmp_path, "b0")
    state_before = state_json(tmp_path).read_text()
    git = ready_to_sync(tmp_path, FLOW)
    git.config_read_fails.add("global")

    assert sync_on(capsys, git, seed) == (
        1, "", "orch: cannot read git config\n")
    assert (git.sent, branch_record(git, FLOW).base_sha) == ([], "b0")
    assert state_json(tmp_path).read_text() == state_before


# --- the tips a push stores, and a push or fetch origin does not answer -----------------


def stored_tips(repo):
    """The (replaced, pushed) tips the last push stored in FLOW's git config."""
    record = branch_record(Git(cwd=str(repo.root)), FLOW)
    return record.replaced_tip, record.pushed_tip


def test_a_push_stores_the_tip_it_pushes_and_the_one_it_replaces_a_sync_with_none_leaves_them(
        moved_on, seed, capsys):
    repo, _ = moved_on
    tracking(repo)
    before = remote_tip(repo)

    assert sync(capsys, repo, seed)[0] == 0
    assert stored_tips(repo) == (before, remote_tip(repo))

    assert sync(capsys, repo, seed)[0] == 0
    assert stored_tips(repo) == (before, remote_tip(repo))


def test_a_retried_push_stores_the_tip_that_moved_in_as_the_one_it_replaces(
        moved_on, seed, capsys):
    repo, _ = moved_on
    tracking(repo)
    moves = [lambda: advance(repo, "theirs.txt", "theirs\n", FLOW)]

    assert sync_while(capsys, repo, seed, moves)[0] == 0
    assert stored_tips(repo) == (commit_of(repo.pusher), remote_tip(repo))


def test_a_push_making_the_branch_again_on_its_remote_stores_no_tip_replaced(
        moved_on, seed, capsys):
    repo, _ = moved_on
    tracking(repo)
    run_git(repo.origin, "update-ref", "-d", "refs/heads/" + FLOW)

    assert sync(capsys, repo, seed)[0] == 0
    assert stored_tips(repo) == (None, remote_tip(repo))


@pytest.mark.parametrize("key, code, ends", [
    ("replaced-tip", 255, 255),
    ("pushed-tip", 255, 255),
    ("base-sha", 255, 255),
    # Git's own statuses 3 and 4 are never taken for a conflict or an
    # unreached origin.
    ("pushed-tip", 4, 1),
    ("base-sha", 3, 1),
])
def test_a_push_whose_tips_cannot_be_stored_is_not_made(moved_on, seed, capsys, key, code, ends):
    repo, _ = moved_on
    tracking(repo)
    before = remote_tip(repo)

    def unwritable(written):
        if written.endswith(key):
            return GitFailure(code, "error: could not write config file\n")
        return None

    assert sync_through_hooks(capsys, repo, seed, config_set_through=unwritable) == (
        ends, "", "error: could not write config file\n")
    assert remote_tip(repo) == before


def test_a_push_of_a_head_that_does_not_resolve_is_not_made_the_base_sha_standing(
        moved_on, seed, capsys):
    repo, main_tip = moved_on
    tracking(repo)
    before = remote_tip(repo)

    assert sync_on(capsys, git_failing(repo, "resolve_commit", "HEAD"), seed) == (1, "", (
        "orch: HEAD does not resolve to a commit - the merges and base SHA are recorded; rerun"
        " orch.sh branch sync\n"))
    assert (remote_tip(repo), base_sha_of(repo.root, FLOW)) == (before, main_tip)


# A remote that took the pack and never reported the ref's status.
NO_REPORT = " ! [remote failure]      a -> a (remote failed to report status)\n"


@pytest.mark.parametrize("stderr", [CUT_OFF + "\n", NO_REPORT], ids=["cut off", "no report"])
def test_a_push_with_no_answer_that_landed_ends_the_sync_as_a_success(
        moved_on, seed, capsys, stderr):
    repo, main_tip = moved_on
    tracking(repo)

    assert sync_through_hooks(
        capsys, repo, seed, push_through=unanswered_push(lands=True, stderr=stderr)) == (
        0, synced(FLOW, main_tip), "")
    assert remote_tip(repo) == commit_of(repo.root)


@pytest.mark.parametrize("stderr", [CUT_OFF + "\n", NO_REPORT], ids=["cut off", "no report"])
def test_a_push_with_no_answer_that_did_not_land_exits_4_and_a_rerun_pushes(
        moved_on, seed, capsys, stderr):
    repo, main_tip = moved_on
    tracking(repo)
    before = remote_tip(repo)

    assert sync_through_hooks(
        capsys, repo, seed, push_through=unanswered_push(lands=False, stderr=stderr)) == (4, "", (
        "orch: could not push %s - the merge and base SHA are recorded; rerun orch.sh branch sync"
        " to push: %s\n" % (FLOW, stderr.strip())))
    assert remote_tip(repo) == before

    assert sync(capsys, repo, seed) == (0, synced(FLOW, main_tip), "")
    assert remote_tip(repo) == commit_of(repo.root)
    assert stored_tips(repo) == (before, remote_tip(repo))


def test_a_push_a_local_hook_refuses_is_no_unanswered_one(moved_on, seed, capsys):
    repo, _ = moved_on
    tracking(repo)
    hook = repo.root / ".git" / "hooks" / "pre-push"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text("#!/bin/sh\nexit 1\n")
    hook.chmod(0o755)

    assert sync(capsys, repo, seed)[0] == 1


def test_a_base_origin_no_longer_has_is_a_refusal_not_an_unreached_origin(repo, seed, capsys):
    tracking(repo)
    without_its_base(repo)

    code, _, err = sync(capsys, repo, seed)

    assert code == 1
    assert err.endswith("orch: could not fetch main from origin - nothing was synced\n")
