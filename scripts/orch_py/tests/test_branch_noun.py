"""`orch.sh branch create|off|busy|base-sha|retire`, called in-process through
the branch module's run: create, off and busy against FakeGit and the gh fake,
base-sha and retire against real repositories with a real origin under
tmp_path, since base-sha's fallback is git's merge-base and retire's moves are
git's own ref naming beside same-named tags, which a fake would only restate -
as are create's and off's full-ref naming beside same-named tags, git's own
refusal of a clashing checkout, create over a stopped `git am`, and create, off
and busy for a handed checkout read from another repository's directory. Three
base-sha cases rest on no git semantics, so they run on a fake at ROOT instead:
its fallback with no recorded SHA, on ReadCountingGit to count its reads of the
branch's record, and its refusals of a detached HEAD and of a base neither on
origin nor local, on FakeGit. Each expected message, exit code and order of
checks is the noun's contract, verbatim."""
from __future__ import annotations

import contextlib
import json

import pytest

from conftest import (AUTOPILOT_ONLY, GITHUB_ORIGIN, CountingGh, CountingGit, ReadCountingGit,
                      am_stopped, commit_of, committed, copied_origin, exclude_orchestrator, fake,
                      git_identity, git_of, hold_flow, interactive_refusal,
                      orch_branch_from_elsewhere, origin_main_clone, outcome, read_only, record_base,
                      run_git, state_json, stopped_am, tip, write)
from orch import branch as module
from orch.branch_record import branch_record_key
from orch.cli import run_context
from orch.git import Git, GitFailure, Worktree
from orch.git_fake import FakeGit
from orch.repo import RepoPin

ROOT = "/nonexistent/checkout"


def orch(capsys, *argv, git=None, env=None, gh=None):
    """`orch.sh branch <argv>` in-process, through <git> (a FakeGit at ROOT
    when None) and the gh adapter <gh>: (exit code, stdout, stderr)."""
    git = FakeGit(toplevel=ROOT) if git is None else git
    context = run_context(git, {} if env is None else env)
    return outcome(capsys, lambda: module.run(list(argv), context, gh=gh))


# --- off -------------------------------------------------------------------------------

NAME = "quick/9-widgets"
ORIGIN_TIP, LOCAL_TIP = "a" * 40, "b" * 40
ABORT = "/orchestrator:abort (or orch-flow's Abort section)"
# A base fetch origin could not answer, as git reports it: a fork falling
# back from it prints none of its stderr.
UNREACHABLE = GitFailure(128, "fatal: unable to access 'https://github.com/o/r.git/'\n")


def forking(tmp_path, base="main", on="main", dirty=(), fetched=True, branches=(), **config):
    """A FakeGit at tmp_path on <on> (None for a detached HEAD), <dirty> changed (a str for a status
    that cannot run), its local config holding <config> (each key's - spelled
    _ and . spelled __), local branch <base> at LOCAL_TIP beside <branches>,
    origin's <base> at ORIGIN_TIP, its fetch working when <fetched>, else
    failing UNREACHABLE."""
    local = {key.replace("__", ".").replace("_", "-"): value for key, value in config.items()}
    git = FakeGit(toplevel=str(tmp_path), local_config=local,
                  branches=dict.fromkeys(b for b in (base, on) + tuple(branches) if b))
    git.seed("current_branch", answer=on)
    git.seed("dirty_paths", answer=dirty if isinstance(dirty, str) else list(dirty))
    git.seed("fetch_branch", base, answer=None if fetched else UNREACHABLE)
    git.seed("resolve_commit", "refs/remotes/origin/" + base, answer=ORIGIN_TIP)
    git.seed("resolve_commit", "refs/heads/" + base, answer=LOCAL_TIP)
    return git


def off(capsys, seed, git, *argv):
    return orch(capsys, "off", *argv, git=git, gh=fake(seed))


def facts(git):
    """What a refused off must leave as it was: the local branches, the
    current branch and the local git config."""
    return (dict(git.branches), git.current_branch(), git.config_regexp("local", "."))


def recorded(git, name=NAME):
    """The base and base SHA <name> records, the branch checked out and its
    upstream."""
    return (git.config_value("branch.%s.orchestrator-base" % name),
            git.config_value("branch.%s.orchestrator-base-sha" % name),
            git.current_branch(), git.branch_upstream(name))


def test_off_forks_from_origin_s_base_records_it_with_no_upstream_and_prints_the_name(
        tmp_path, seed, capsys):
    git = forking(tmp_path)

    assert off(capsys, seed, git, NAME) == (0, NAME + "\n", "")
    assert recorded(git) == ("main", ORIGIN_TIP, NAME, None)
    assert not (tmp_path / ".orchestrator").exists()


def test_off_forks_from_the_base_setting_over_the_default_branch(tmp_path, seed, capsys):
    git = forking(tmp_path, base="uat", orchestrator__base="uat")

    assert off(capsys, seed, git, NAME) == (0, NAME + "\n", "")
    assert recorded(git) == ("uat", ORIGIN_TIP, NAME, None)


def test_off_with_a_base_setting_never_looks_up_an_ssh_alias_origin_s_host(tmp_path, capsys):
    """With the base set, off reads only local git: the repo is never
    resolved, so an SSH-alias origin's host is never looked up (#3148)."""
    git = forking(tmp_path, base="uat", orchestrator__base="uat")
    git.remotes["origin"] = "git@github-work:fork/widgets.git"
    looked_up = []
    pin = RepoPin({}, git, ssh_lookup=lambda host: looked_up.append(host) or host)

    assert outcome(capsys, lambda: module.run(["off", NAME], run_context(git, {}),
                                              pin=pin)) == (
        0, NAME + "\n", "")
    assert looked_up == []


def test_with_no_base_setting_off_forks_from_the_default_branch(tmp_path, seed, capsys):
    git = forking(tmp_path, base="trunk", on="trunk")
    git.seed("origin_head_branch", answer="trunk")
    git.seed("is_branch_name", "trunk", answer=True)

    assert off(capsys, seed, git, NAME) == (0, NAME + "\n", "")
    assert recorded(git) == ("trunk", ORIGIN_TIP, NAME, None)


def test_off_beside_a_flow_mid_pipeline_exits_3_writing_nothing(tmp_path, seed, capsys):
    hold_flow(tmp_path, slug="busy", phase="implement")
    git = forking(tmp_path)
    before = facts(git)

    assert off(capsys, seed, git, NAME) == (3, "", (
        "orch: busy: a flow is mid-pipeline (slug: busy, phase: implement)\n"
        "     One flow at a time - finish it, or run %s.\n" % ABORT))
    assert facts(git) == before


def test_off_on_a_plugin_made_branch_with_no_pr_exits_3_writing_nothing(tmp_path, seed, capsys):
    git = forking(tmp_path, on="quick/1-running", dirty=["README.md"],
                  **{"branch__quick/1-running__orchestrator_base": "main"})
    before = facts(git)

    assert off(capsys, seed, git, NAME) == (3, "", (
        "orch: busy: branch quick/1-running has no PR yet\n"
        "     Open its PR, or switch off it.\n"))
    assert facts(git) == before


def test_off_on_a_tree_dirty_outside_the_allowlist_exits_3_writing_nothing(
        tmp_path, seed, capsys):
    git = forking(tmp_path, dirty=["README.md", "docs/agents/note.md"])
    before = facts(git)

    assert off(capsys, seed, git, NAME) == (3, "", (
        "orch: busy: the working tree has changes outside the planning allowlist: README.md\n"
        "     Commit, stash, or discard these changes.\n"))
    assert facts(git) == before


def test_off_with_only_an_allowlisted_edit_forks(tmp_path, seed, capsys):
    git = forking(tmp_path, dirty=["docs/agents/note.md"])

    assert off(capsys, seed, git, NAME) == (0, NAME + "\n", "")
    assert recorded(git) == ("main", ORIGIN_TIP, NAME, None)


def test_off_on_a_tree_that_cannot_be_read_exits_1_writing_nothing(tmp_path, seed, capsys):
    git = forking(tmp_path, dirty="fatal: index file corrupt")
    before = facts(git)

    assert off(capsys, seed, git, NAME) == (1, "", (
        "orch: git status failed - cannot check the working tree: fatal: index file corrupt\n"))
    assert facts(git) == before


def test_off_refuses_a_name_already_taken_writing_nothing(tmp_path, seed, capsys):
    git = forking(tmp_path, branches=(NAME,))
    before = facts(git)

    assert off(capsys, seed, git, NAME) == (1, "", "orch: branch %s already exists\n" % NAME)
    assert facts(git) == before


def test_off_refuses_a_base_origin_says_is_gone_with_the_default_remedy(tmp_path, seed, capsys):
    git = forking(tmp_path, fetched=False)
    git.seed("origin_has_branch", "main", answer=False)
    git.seed("ref_exists", "refs/remotes/origin/main", answer=True)
    before = facts(git)

    assert off(capsys, seed, git, NAME) == (1, "", (
        "orch: base branch main does not exist on origin - push it, or start again on another"
        " base branch\n"))
    assert facts(git) == before


def test_off_dies_when_the_fetch_fails_while_origin_has_the_base(tmp_path, seed, capsys):
    git = forking(tmp_path, fetched=False)
    git.seed("origin_has_branch", "main", answer=True)
    git.seed("ref_exists", "refs/remotes/origin/main", answer=True)
    before = facts(git)

    assert off(capsys, seed, git, NAME) == (1, "", "orch: could not fetch main from origin\n")
    assert facts(git) == before


@pytest.mark.parametrize("tracked, start_tip", [(True, ORIGIN_TIP), (False, LOCAL_TIP)],
                         ids=["origin-s-local-ref", "local-base"])
def test_with_origin_unreachable_off_forks_from_origin_s_local_ref_else_the_local_base(
        tmp_path, seed, capsys, tracked, start_tip):
    git = forking(tmp_path, fetched=False)
    git.seed("ref_exists", "refs/remotes/origin/main", answer=tracked)

    assert off(capsys, seed, git, NAME) == (0, NAME + "\n", "")
    assert recorded(git) == ("main", start_tip, NAME, None)


@pytest.fixture(scope="module")
def off_repo_template(tmp_path_factory):
    """The off_repo fixture's repositories, built once for the module:
    (their directory, origin's tip, the local tip)."""
    base = tmp_path_factory.mktemp("off_repo")
    root, local_tip = origin_main_clone(base, {"docs/agents/notes.md": "one\n"})
    committed(root, {"docs/agents/notes.md": "two\n"}, "origin moves notes")
    run_git(root, "push", "-q", "origin", "HEAD:refs/heads/main")
    run_git(root, "reset", "-q", "--hard", "HEAD~1")
    run_git(root, "fetch", "-q", "origin")
    origin_tip = commit_of(root, "refs/remotes/origin/main")
    return base, origin_tip, local_tip


@pytest.fixture
def off_repo(off_repo_template, tmp_path):
    """A clone of a bare origin holding main two commits deep, origin/HEAD
    naming it, on main one commit behind origin's: (clone, origin's tip,
    the local tip)."""
    template, origin_tip, local_tip = off_repo_template
    copied_origin(template, tmp_path, "repo")
    return tmp_path / "repo", origin_tip, local_tip


def repo_facts(root, name):
    """Whether <name> exists, the base SHA it records, the branch checked
    out, and the upstream <name> tracks ("" when none), in the real
    repository at <root>."""
    exists = run_git(root, "for-each-ref", "--format=made", "refs/heads/" + name) or "none"
    sha = git_of(root, "config", "--get", "branch.%s.orchestrator-base-sha" % name)
    upstream = run_git(root, "for-each-ref", "--format=%(upstream)", "refs/heads/" + name)
    return exists, sha or "<unset>", run_git(root, "branch", "--show-current"), upstream


def test_off_beside_tags_named_like_the_branch_and_origin_s_base_forks_from_origin_s_tip(
        off_repo, seed, capsys, elsewhere):
    root, origin_tip, local_tip = off_repo
    for tag in (NAME, "origin/main"):
        run_git(root, "tag", tag, local_tip)

    assert orch_branch_from_elsewhere(capsys, seed, root, "off", NAME) == (0, NAME + "\n", "")
    assert (tip(root, NAME), repo_facts(root, NAME)) == (
        origin_tip, ("made", origin_tip, NAME, ""))


def test_off_offline_beside_tags_named_like_the_base_forks_from_the_local_base(
        off_repo, seed, capsys, tmp_path):
    # Origin unreachable, and no remote-tracking ref of the base: neither the
    # tag named main nor the one named origin/main is taken for it, and
    # autoSetupMerge=always, which would track the local base, sets nothing.
    root, _, behind_tip = off_repo
    run_git(root, "config", "branch.autoSetupMerge", "always")
    run_git(root, "update-ref", "-d", "refs/remotes/origin/main")
    run_git(root, "remote", "set-url", "origin", str(tmp_path / "missing.git"))
    for tag in ("main", "origin/main"):
        run_git(root, "tag", tag, behind_tip)
    local_tip = committed(root, {"local.txt": "moves on\n"}, "local base moves on")

    assert orch(capsys, "off", NAME, git=Git(cwd=str(root)), gh=fake(seed)) == (
        0, NAME + "\n", "")
    assert repo_facts(root, NAME) == ("made", local_tip, NAME, "")


def test_off_whose_checkout_clashes_with_an_edit_dies_with_git_s_message_writing_nothing(
        off_repo, seed, capsys):
    root, _, _ = off_repo
    with open(root / "docs" / "agents" / "notes.md", "a") as notes:
        notes.write("mine\n")

    code, out, err = orch(capsys, "off", "quick/7-x", git=Git(cwd=str(root)), gh=fake(seed))

    assert (code, out) == (1, "")
    assert err.startswith("orch: could not create quick/7-x from refs/remotes/origin/main: ")
    assert "would be overwritten" in err and "docs/agents/notes.md" in err
    assert repo_facts(root, "quick/7-x") == ("none", "<unset>", "main", "")
    assert (root / "docs" / "agents" / "notes.md").read_text() == "one\nmine\n"


# --- create ----------------------------------------------------------------------------

FLOW = "orch/11-feat"
GONE_REMEDY = "point this flow at another base: orch.sh base set <branch> --flow"
NO_ISSUE = "orch: no issue recorded in state - the spec phase must publish one first\n"


def flowing(tmp_path, on="main", recorded_branch=None, base="main", issue=11, phase="implement",
            main=True, recorded_sha=None, **forked):
    """Flow feat on <issue> in the checkout at tmp_path, at <phase>, its
    state.json recording branch <recorded_branch>, base <base> and base SHA
    <recorded_sha> (None for no such key), and a FakeGit there as forking makes
    it on <on> (None for a detached HEAD), with <forked> handed on: the
    worktree list naming tmp_path the main checkout when <main>, else a
    hand-made worktree, every step of the discard sequence working and
    leaving a clean tree, and no untracked nested repository."""
    state = {"slug": "feat", "phase": phase, "issue": issue, "branch": recorded_branch}
    if base is not None:
        state["base"] = base
    if recorded_sha is not None:
        state["base_sha"] = recorded_sha
    hold_flow(tmp_path, **state)
    git = forking(tmp_path, base=base or "main", on=on, **forked)
    root = str(tmp_path)
    git.checkouts[root] = root
    git.seed("worktree_list", answer=[Worktree(root, on)] if main else [
        Worktree("/elsewhere/main", "main"), Worktree(root, on)])
    for step in ("merge_abort", "checkout_force", "am_abort", "rebase_abort", "reset_hard",
                 "clean"):
        git.at(root).seed(step, answer=None)
    git.at(root).seed("status", answer="")
    git.at(root).seed("untracked_repositories", answer=[])
    return git


def rebasing_onto(tmp_path, branch):
    """Leaves git's record of a rebase of <branch> in progress in the
    checkout at tmp_path, as a stopped rebase leaves it: HEAD detached."""
    record = tmp_path / ".git" / "rebase-merge"
    record.mkdir(parents=True)
    (tmp_path / ".git" / "HEAD").write_text(ORIGIN_TIP + "\n")
    (record / "head-name").write_text("refs/heads/%s\n" % branch)


def create(capsys, seed, git, *argv, env=None):
    return orch(capsys, "create", *argv, git=git, gh=fake(seed), env=env)


def made(tmp_path, git, name=FLOW):
    """The branch and base SHA the flow's state records, then what recorded
    says of <name>."""
    state = json.loads(state_json(tmp_path).read_text())
    return (state.get("branch"), state.get("base_sha")) + recorded(git, name)


def untouched(tmp_path, git):
    """What a create that writes nothing must leave as it was: the
    state.json's text and what facts reads."""
    return (state_json(tmp_path).read_text(),) + facts(git)


def foreign_refusal(branch):
    return ("orch: branch create: the current branch %s is not the flow's branch %s - nothing"
            " was discarded\n" % (branch, FLOW))


def test_create_forks_the_flow_s_branch_records_it_in_state_and_git_config_and_prints_it(
        tmp_path, seed, capsys):
    git = flowing(tmp_path)

    assert create(capsys, seed, git) == (0, FLOW + "\n", "")
    assert made(tmp_path, git) == (FLOW, ORIGIN_TIP, "main", ORIGIN_TIP, FLOW, None)


def test_create_forks_from_the_base_the_flow_records_over_the_base_setting(
        tmp_path, seed, capsys):
    git = flowing(tmp_path, base="uat", orchestrator__base="main")

    assert create(capsys, seed, git) == (0, FLOW + "\n", "")
    assert made(tmp_path, git) == (FLOW, ORIGIN_TIP, "uat", ORIGIN_TIP, FLOW, None)


def default_branch_trunk(seed, git):
    """Seeds GitHub's default branch as trunk, <git>'s remotes as the
    GitHub origin, trunk, main and uat as branch names, and origin/HEAD's
    branch as main. uat is seeded for a caller that sets a base setting of
    uat itself, so the flow base fallback has a default branch unlike both
    origin/HEAD's and that base setting."""
    seed.default_branch("trunk")
    git.remotes = dict(GITHUB_ORIGIN)
    for name in ("trunk", "main", "uat"):
        git.seed("is_branch_name", name, answer=True)
    git.seed("origin_head_branch", answer="main")


def test_a_state_json_recording_no_base_forks_from_the_flow_base_fallback_s_base(
        tmp_path, seed, capsys):
    # GitHub's default branch, never the base setting or origin/HEAD's branch.
    git = flowing(tmp_path, base=None, orchestrator__base="uat")
    default_branch_trunk(seed, git)
    git.seed("fetch_branch", "trunk", answer=None)
    git.seed("resolve_commit", "refs/remotes/origin/trunk", answer=LOCAL_TIP)

    assert create(capsys, seed, git) == (0, FLOW + "\n", "")
    assert made(tmp_path, git) == (FLOW, LOCAL_TIP, "trunk", LOCAL_TIP, FLOW, None)


def test_create_on_a_plugin_made_branch_with_no_pr_exits_3_discarding_and_writing_nothing(
        tmp_path, seed, capsys):
    # The tree is dirty too: the busy refusal comes before the discard.
    git = flowing(tmp_path, on="quick/6-earlier", dirty=["README.md"],
                  **{"branch__quick/6-earlier__orchestrator_base": "main"})
    before = untouched(tmp_path, git)

    assert create(capsys, seed, git) == (3, "", (
        "orch: busy: branch quick/6-earlier has no PR yet\n"
        "     Open its PR, or switch off it.\n"))
    assert untouched(tmp_path, git) == before


def test_create_checks_the_branch_signal_only_never_its_own_flow_or_the_tree(
        tmp_path, seed, capsys):
    # Its own flow mid-pipeline, and a tree dirty outside the allowlist on a
    # detached HEAD, which an autopilot flow discards.
    git = flowing(tmp_path, on=None, dirty=["README.md"])

    assert create(capsys, seed, git, env=AUTOPILOT_ONLY) == (0, FLOW + "\n", "")
    assert made(tmp_path, git) == (FLOW, ORIGIN_TIP, "main", ORIGIN_TIP, FLOW, None)


@pytest.mark.parametrize("env", [{}, AUTOPILOT_ONLY], ids=["interactive", "autopilot"])
def test_create_refuses_a_name_already_taken_discarding_and_writing_nothing(
        tmp_path, seed, capsys, env):
    # A branch the flow never recorded; the dirty detached HEAD shows the
    # discard never ran: in the interactive main checkout it would refuse.
    git = flowing(tmp_path, on=None, dirty=["README.md"], branches=(FLOW,))
    git.at(str(tmp_path)).seed("reset_hard", answer=GitFailure(1, ""))
    before = untouched(tmp_path, git)

    assert create(capsys, seed, git, env=env) == (
        1, "", "orch: branch %s already exists\n" % FLOW)
    assert untouched(tmp_path, git) == before


@pytest.mark.parametrize("has, message", [
    (False, "base branch main does not exist on origin - push it, or %s" % GONE_REMEDY),
    (True, "could not fetch main from origin"),
], ids=["gone", "fetch-failed"])
def test_create_refuses_a_base_origin_lacks_or_failed_to_fetch_discarding_and_writing_nothing(
        tmp_path, seed, capsys, has, message):
    git = flowing(tmp_path, on=None, dirty=["README.md"], fetched=False)
    git.seed("origin_has_branch", "main", answer=has)
    git.seed("ref_exists", "refs/remotes/origin/main", answer=True)
    before = untouched(tmp_path, git)

    assert create(capsys, seed, git) == (1, "", "orch: %s\n" % message)
    assert untouched(tmp_path, git) == before


@pytest.mark.parametrize("tracked, start_tip", [(True, ORIGIN_TIP), (False, LOCAL_TIP)],
                         ids=["origin-s-local-ref", "local-base"])
def test_with_origin_unreachable_create_forks_from_origin_s_local_ref_else_the_local_base(
        tmp_path, seed, capsys, tracked, start_tip):
    git = flowing(tmp_path, fetched=False)
    git.seed("ref_exists", "refs/remotes/origin/main", answer=tracked)

    assert create(capsys, seed, git) == (0, FLOW + "\n", "")
    assert made(tmp_path, git) == (FLOW, start_tip, "main", start_tip, FLOW, None)


def test_the_fresh_path_on_a_detached_head_in_an_interactive_main_checkout_is_refused(
        tmp_path, seed, capsys):
    git = flowing(tmp_path, on=None, dirty=["README.md", "stray.txt"])
    before = untouched(tmp_path, git)

    assert create(capsys, seed, git) == (
        1, "", interactive_refusal(tmp_path, "README.md, stray.txt"))
    assert untouched(tmp_path, git) == before


def test_the_fresh_path_on_a_detached_head_in_a_hand_made_worktree_discards_and_forks(
        tmp_path, seed, capsys):
    git = flowing(tmp_path, on=None, dirty=["README.md"], main=False)

    assert create(capsys, seed, git) == (0, FLOW + "\n", "")
    assert made(tmp_path, git) == (FLOW, ORIGIN_TIP, "main", ORIGIN_TIP, FLOW, None)


@pytest.mark.parametrize("env, on, recorded_branch, config", [
    ({}, "human-scratch", None, {}),
    (AUTOPILOT_ONLY, "orch/11-feat-redo-1", "orch/11-feat-redo-1", {
        "branch__orch/11-feat-redo-1__orchestrator_base": "main",
        "branch__orch/11-feat-redo-1__orchestrator_retired": "true"}),
], ids=["foreign", "retired-redo-branch-state-still-records"])
def test_the_fresh_path_on_a_dirty_branch_not_the_flow_s_dies_discarding_and_writing_nothing(
        tmp_path, seed, capsys, env, on, recorded_branch, config):
    git = flowing(tmp_path, on=on, recorded_branch=recorded_branch, dirty=["README.md"], **config)
    before = untouched(tmp_path, git)

    assert create(capsys, seed, git, env=env) == (1, "", foreign_refusal(on))
    assert untouched(tmp_path, git) == before


def test_the_fresh_path_on_a_branch_not_the_flow_s_with_a_merge_in_progress_dies(
        tmp_path, seed, capsys):
    git = flowing(tmp_path, on="scratch-m")
    git.at(str(tmp_path)).seed("merge_in_progress", answer=True)
    before = untouched(tmp_path, git)

    assert create(capsys, seed, git, env=AUTOPILOT_ONLY) == (1, "", foreign_refusal("scratch-m"))
    assert untouched(tmp_path, git) == before


def test_the_fresh_path_on_a_foreign_branch_s_rebase_in_progress_dies_naming_it(
        tmp_path, seed, capsys):
    # The rebase detaches HEAD; the branch it rebases is the current one.
    git = flowing(tmp_path, on=None, branches=("scratch-r",))
    rebasing_onto(tmp_path, "scratch-r")
    before = untouched(tmp_path, git)

    assert create(capsys, seed, git, env=AUTOPILOT_ONLY) == (1, "", foreign_refusal("scratch-r"))
    assert untouched(tmp_path, git) == before


def test_the_fresh_path_on_a_tree_that_cannot_be_read_exits_1_writing_nothing(
        tmp_path, seed, capsys):
    git = flowing(tmp_path, dirty="fatal: index file corrupt")
    before = untouched(tmp_path, git)

    assert create(capsys, seed, git) == (1, "", (
        "orch: git status failed - cannot check the working tree: fatal: index file corrupt\n"))
    assert untouched(tmp_path, git) == before


# The restart: the flow's own branch, recorded and made.

STATE_SHA = "c" * 40


def unrecorded(tmp_path, on="main", recorded_sha=STATE_SHA, **forked):
    """flowing's flow with FLOW recorded in flow state and made, unless
    <forked> gives other branches and <on> is not FLOW, its state base SHA
    <recorded_sha>, with <forked> handed on to flowing, and FLOW recording
    nothing in its git config unless <forked> gives it a record."""
    forked.setdefault("branches", (FLOW,))
    return flowing(tmp_path, on=on, recorded_branch=FLOW, recorded_sha=recorded_sha, **forked)


def restarting(tmp_path, on="main", recorded_sha=None, **forked):
    """unrecorded's flow, its state base SHA <recorded_sha>, with FLOW's git
    config holding a base and a base SHA unlike any create would write, and
    <forked> handed on to unrecorded."""
    return unrecorded(tmp_path, on=on, recorded_sha=recorded_sha, **{
        "branch__%s__orchestrator_base" % FLOW: "main",
        "branch__%s__orchestrator_base_sha" % FLOW: "moved-marker"}, **forked)


@pytest.mark.parametrize("on, phase", [("main", "implement"), (FLOW, "done")],
                         ids=["elsewhere-implement", "on-it-done"])
def test_a_restart_checks_the_flow_s_branch_out_and_prints_it_writing_nothing(
        tmp_path, seed, capsys, on, phase):
    git = restarting(tmp_path, on=on, phase=phase)
    state = state_json(tmp_path).read_text()

    assert create(capsys, seed, git) == (0, FLOW + "\n", "")
    assert (state_json(tmp_path).read_text(), recorded(git, FLOW)) == (
        state, ("main", "moved-marker", FLOW, None))


def test_a_restart_is_never_refused_as_busy(tmp_path, seed, capsys):
    git = restarting(tmp_path, on="quick/6-earlier",
                     **{"branch__quick/6-earlier__orchestrator_base": "main"})

    assert create(capsys, seed, git) == (0, FLOW + "\n", "")
    assert git.current_branch() == FLOW


@pytest.mark.parametrize("on", [FLOW, None], ids=["own-branch", "detached-head"])
def test_a_restart_s_dirty_tree_in_an_interactive_main_checkout_is_refused(
        tmp_path, seed, capsys, on):
    git = restarting(tmp_path, on=on, dirty=["README.md", "stray.txt"])
    before = untouched(tmp_path, git)

    assert create(capsys, seed, git) == (
        1, "", interactive_refusal(tmp_path, "README.md, stray.txt"))
    assert untouched(tmp_path, git) == before


def test_a_restart_s_merge_in_progress_in_an_interactive_main_checkout_names_merge_abort(
        tmp_path, seed, capsys):
    git = restarting(tmp_path, on=FLOW)
    git.at(str(tmp_path)).seed("merge_in_progress", answer=True)

    assert create(capsys, seed, git) == (1, "", interactive_refusal(
        tmp_path, " merge in progress", 'git -C "%s" merge --abort; ' % tmp_path))


def test_a_restart_s_own_rebase_in_progress_in_an_interactive_main_checkout_names_it(
        tmp_path, seed, capsys):
    git = restarting(tmp_path, on=None)
    rebasing_onto(tmp_path, FLOW)

    assert create(capsys, seed, git) == (1, "", interactive_refusal(
        tmp_path, "", 'git -C "%s" rebase --abort; ' % tmp_path))


@pytest.mark.parametrize("env, main, on", [
    (AUTOPILOT_ONLY, True, FLOW),
    ({}, False, None),
], ids=["autopilot-own-branch", "hand-made-worktree-detached"])
def test_a_restart_s_dirty_tree_is_discarded_where_the_discard_rule_allows(
        tmp_path, seed, capsys, env, main, on):
    git = restarting(tmp_path, on=on, dirty=["README.md"], main=main)

    assert create(capsys, seed, git, env=env) == (0, FLOW + "\n", "")
    assert git.current_branch() == FLOW


def test_a_restart_s_failed_discard_step_dies_naming_it(tmp_path, seed, capsys):
    git = restarting(tmp_path, on=FLOW, dirty=["README.md"])
    git.at(str(tmp_path)).seed("reset_hard",
                               answer=GitFailure(128, "fatal: Unable to create index.lock\n"))

    assert create(capsys, seed, git, env=AUTOPILOT_ONLY) == (1, "", (
        "fatal: Unable to create index.lock\n"
        "orch: could not discard: git reset --hard failed in %s\n" % tmp_path))


def test_a_restart_s_failed_am_abort_dies_naming_it(tmp_path, seed, capsys):
    git = restarting(tmp_path, on=FLOW)
    write(tmp_path / ".git", "HEAD", "ref: refs/heads/" + FLOW)
    write(tmp_path / ".git", "rebase-apply/applying")
    git.at(str(tmp_path)).seed("am_abort", answer=GitFailure(128, "fatal: am refused\n"))

    assert create(capsys, seed, git, env=AUTOPILOT_ONLY) == (1, "", (
        "fatal: am refused\n"
        "orch: could not discard: git am --abort failed in %s\n" % tmp_path))


def test_a_restart_on_a_dirty_branch_not_the_flow_s_dies_discarding_nothing(
        tmp_path, seed, capsys):
    git = restarting(tmp_path, on="human-scratch", dirty=["README.md", "untracked.txt"])
    before = untouched(tmp_path, git)

    assert create(capsys, seed, git, env=AUTOPILOT_ONLY) == (1, "", foreign_refusal("human-scratch"))
    assert untouched(tmp_path, git) == before


# The restart completes the branch's record: each field it lacks, from flow
# state, never one it holds.

# git's refusal of a local config write while .git/config is locked.
LOCKED = "error: could not lock config file .git/config: File exists\n"


def refusing(git, field, *fields):
    """<git> with the local write of FLOW's record <field> and of each of
    its <fields> refused, and only those."""
    git.config_write_fails = {("local", branch_record_key(FLOW, refused))
                              for refused in (field, *fields)}
    return git


def lifted(git):
    """<git> with every config write refusal lifted."""
    git.config_write_fails = set()
    return git


def test_a_rerun_after_a_refused_base_write_records_the_base_and_base_sha_from_flow_state(
        tmp_path, seed, capsys):
    git = refusing(flowing(tmp_path), "base")

    assert create(capsys, seed, git) == (255, "", LOCKED)
    assert made(tmp_path, git) == (FLOW, ORIGIN_TIP, None, None, FLOW, None)
    assert create(capsys, seed, lifted(git)) == (0, FLOW + "\n", "")
    assert made(tmp_path, git) == (FLOW, ORIGIN_TIP, "main", ORIGIN_TIP, FLOW, None)


def test_a_rerun_after_a_refused_base_sha_write_writes_the_base_sha_only(tmp_path, seed, capsys):
    # The rerun's base write is refused: it succeeds only by writing none.
    git = refusing(flowing(tmp_path), "base_sha")

    assert create(capsys, seed, git) == (255, "", LOCKED)
    assert made(tmp_path, git) == (FLOW, ORIGIN_TIP, "main", None, FLOW, None)
    assert create(capsys, seed, refusing(git, "base")) == (0, FLOW + "\n", "")
    assert made(tmp_path, git) == (FLOW, ORIGIN_TIP, "main", ORIGIN_TIP, FLOW, None)


def test_a_restart_whose_record_is_whole_writes_nothing_and_looks_up_no_default_branch(
        tmp_path, seed, capsys):
    # Flow state records no base and a base SHA unlike the record's; every
    # local config write is refused, so any write would fail the run.
    git = restarting(tmp_path, base=None, recorded_sha=STATE_SHA)
    default_branch_trunk(seed, git)
    git.config_write_fails = {"local"}
    counted, gh = CountingGit(git), CountingGh(seed.store, {}, sleep=lambda _: None)
    state = state_json(tmp_path).read_text()

    assert orch(capsys, "create", git=counted, gh=gh) == (0, FLOW + "\n", "")
    assert (state_json(tmp_path).read_text(), recorded(git, FLOW)) == (
        state, ("main", "moved-marker", FLOW, None))
    assert (gh.default_asks, counted.by_method["origin_head_branch"]) == ([], 0)


def test_a_restart_whose_completing_write_is_refused_dies_with_git_s_status_and_stderr(
        tmp_path, seed, capsys):
    # The base lands, the base SHA is refused; a further rerun completes it.
    git = refusing(unrecorded(tmp_path), "base_sha")
    state = state_json(tmp_path).read_text()

    assert create(capsys, seed, git) == (255, "", LOCKED)
    assert (state_json(tmp_path).read_text(), recorded(git, FLOW)) == (
        state, ("main", None, FLOW, None))
    assert create(capsys, seed, refusing(git, "base")) == (0, FLOW + "\n", "")
    assert recorded(git, FLOW) == ("main", STATE_SHA, FLOW, None)


@pytest.mark.parametrize("argv, prepared", [
    (["create"], flowing),
    (["create"], unrecorded),
    (["off", NAME], forking),
], ids=["create", "restarted create", "off"])
def test_a_record_write_failing_with_git_s_own_status_3_is_not_taken_for_a_busy_checkout(
        tmp_path, seed, capsys, monkeypatch, argv, prepared):
    git = prepared(tmp_path)
    monkeypatch.setattr(git, "config_set", lambda scope, key, value: GitFailure(3, LOCKED))

    assert orch(capsys, *argv, git=git, gh=fake(seed)) == (1, "", LOCKED)


def test_a_restart_with_no_base_in_flow_state_records_the_flow_base_fallback_s_base(
        tmp_path, seed, capsys):
    # GitHub's default branch, never the base setting or origin/HEAD's branch.
    git = unrecorded(tmp_path, base=None, orchestrator__base="uat")
    default_branch_trunk(seed, git)

    assert create(capsys, seed, git) == (0, FLOW + "\n", "")
    assert recorded(git, FLOW) == ("trunk", STATE_SHA, FLOW, None)


@pytest.mark.parametrize("recorded_sha", ["", None], ids=["empty", "absent"])
def test_a_restart_with_no_base_sha_in_flow_state_records_the_base_and_no_base_sha(
        tmp_path, seed, capsys, recorded_sha):
    git = unrecorded(tmp_path, recorded_sha=recorded_sha)

    assert create(capsys, seed, git) == (0, FLOW + "\n", "")
    assert recorded(git, FLOW) == ("main", None, FLOW, None)


def test_a_restart_the_discard_rule_refuses_leaves_the_record_missing(tmp_path, seed, capsys):
    git = unrecorded(tmp_path, on=FLOW, dirty=["README.md"])
    before = untouched(tmp_path, git)

    assert create(capsys, seed, git) == (1, "", interactive_refusal(tmp_path, "README.md"))
    assert untouched(tmp_path, git) == before


# A run stopped or failed around the fork, and its rerun.

MOVED_TIP = "d" * 40


def fork_stopped(git, forks):
    """<git> with the next fork stopped as a kill stops it, right after the
    branch is made when <forks>, else right before; fork_restored lifts it."""
    fork = git.checkout_new_branch

    def stopped(name, start):
        if forks:
            fork(name, start)
        raise KeyboardInterrupt

    git.checkout_new_branch = stopped
    return git


def fork_restored(git):
    """<git> forking as its class does again."""
    del git.checkout_new_branch
    return git


@pytest.mark.parametrize("forks, recorded_sha", [(True, ORIGIN_TIP), (False, MOVED_TIP)],
                         ids=["right-after-the-fork", "right-before-the-fork"])
def test_a_run_stopped_around_the_fork_has_recorded_the_branch_and_its_rerun_completes_it(
        tmp_path, seed, capsys, forks, recorded_sha):
    # Origin's base moves before the rerun: a branch already made keeps the
    # base SHA flow state holds, a missing one is forked from the new tip.
    git = fork_stopped(flowing(tmp_path), forks)

    with pytest.raises(KeyboardInterrupt):
        create(capsys, seed, git)
    assert made(tmp_path, git)[:4] == (FLOW, ORIGIN_TIP, None, None)
    assert git.branch_exists(FLOW) == forks
    git.seed("resolve_commit", "refs/remotes/origin/main", answer=MOVED_TIP)
    assert create(capsys, seed, fork_restored(git)) == (0, FLOW + "\n", "")
    assert made(tmp_path, git) == (FLOW, recorded_sha, "main", recorded_sha, FLOW, None)


@pytest.mark.parametrize("branch, recorded_sha, left", [
    (None, None, (None, None)),
    ("", "", (None, None)),
    (FLOW, STATE_SHA, (FLOW, STATE_SHA)),
], ids=["none-recorded", "empty", "recorded-branch-missing"])
def test_a_start_point_naming_no_commit_ends_with_git_s_refusal_and_flow_state_s_values_as_found(
        tmp_path, seed, capsys, branch, recorded_sha, left):
    # Origin unreachable, and no local base branch either.
    git = flowing(tmp_path, recorded_branch=branch, recorded_sha=recorded_sha, fetched=False)
    git.seed("ref_exists", "refs/remotes/origin/main", answer=False)
    git.seed("resolve_commit", "refs/heads/main", answer=None)
    before = facts(git)

    assert create(capsys, seed, git) == (1, "", (
        "orch: could not create %s from refs/heads/main: fatal: 'refs/heads/main' is not a commit"
        " and a branch '%s' cannot be created from it\n\n" % (FLOW, FLOW)))
    assert made(tmp_path, git)[:2] == left
    assert facts(git) == before


# The stderr of a fork git fails.
FORK_FAILED = "fatal: cannot lock ref\n"
FORK_REFUSAL = "orch: could not create %s from refs/remotes/origin/main: %s" % (FLOW, FORK_FAILED)


def test_a_fork_that_fails_with_the_branch_made_keeps_it_recorded_and_its_rerun_completes_it(
        tmp_path, seed, capsys):
    # As when a post-checkout hook fails: the branch is made and checked out.
    git = flowing(tmp_path)
    fork = git.checkout_new_branch

    def forked_then_failed(name, start):
        fork(name, start)
        return GitFailure(1, FORK_FAILED)

    git.checkout_new_branch = forked_then_failed

    assert create(capsys, seed, git) == (1, "", FORK_REFUSAL + "\n")
    assert made(tmp_path, git) == (FLOW, ORIGIN_TIP, None, None, FLOW, None)
    assert create(capsys, seed, fork_restored(git)) == (0, FLOW + "\n", "")
    assert made(tmp_path, git) == (FLOW, ORIGIN_TIP, "main", ORIGIN_TIP, FLOW, None)


def test_a_refused_fork_whose_put_back_write_fails_names_both_and_its_rerun_forks(
        tmp_path, seed, capsys):
    git = flowing(tmp_path)
    state_directory = state_json(tmp_path).parent

    with contextlib.ExitStack() as held:
        def refused_leaving_state_unwritable(name, start):
            held.enter_context(read_only(state_directory))
            return GitFailure(128, FORK_FAILED)

        git.checkout_new_branch = refused_leaving_state_unwritable

        assert create(capsys, seed, git) == (1, "", FORK_REFUSAL + (
            "could not put branch, base_sha back in %s - it records %s, which was not made;"
            " rerun orch.sh branch create\n" % (state_json(tmp_path), FLOW)))
    assert made(tmp_path, git) == (FLOW, ORIGIN_TIP, None, None, "main", None)
    assert create(capsys, seed, fork_restored(git)) == (0, FLOW + "\n", "")
    assert made(tmp_path, git) == (FLOW, ORIGIN_TIP, "main", ORIGIN_TIP, FLOW, None)


def test_a_failed_flow_state_write_forks_nothing(tmp_path, seed, capsys):
    git = flowing(tmp_path)
    before = untouched(tmp_path, git)

    with read_only(state_json(tmp_path).parent):
        assert create(capsys, seed, git) == (1, "", (
            "orch: could not record branch, base_sha in %s - the flow is unchanged\n"
            % state_json(tmp_path)))
    assert untouched(tmp_path, git) == before


# The refusals before either path.


def test_create_with_no_issue_recorded_is_refused_writing_nothing(tmp_path, seed, capsys):
    git = flowing(tmp_path, issue=None)
    before = untouched(tmp_path, git)

    assert create(capsys, seed, git) == (1, "", NO_ISSUE)
    assert untouched(tmp_path, git) == before


# Real repositories: the full-ref naming, git's refusal of a checkout, and a stopped `git am`.


@pytest.mark.parametrize("kind", ["tag", "branch"])
def test_create_beside_refs_named_like_the_branch_and_origin_s_base_forks_from_origin_s_tip(
        off_repo, seed, capsys, elsewhere, kind):
    # Tags named like both, or a stray local branch named origin/main.
    root, origin_tip, local_tip = off_repo
    hold_flow(root, slug="feat", phase="implement", issue=11, branch=None, base="main")
    for name in ((FLOW, "origin/main") if kind == "tag" else ("origin/main",)):
        run_git(root, kind, name, local_tip)

    assert orch_branch_from_elsewhere(capsys, seed, root, "create") == (0, FLOW + "\n", "")
    assert (tip(root, FLOW), repo_facts(root, FLOW),
            json.loads(state_json(root).read_text())["base_sha"]) == (
        origin_tip, ("made", origin_tip, FLOW, ""), origin_tip)


def test_create_whose_fork_clashes_with_an_edit_dies_with_git_s_message_leaving_no_branch(
        off_repo, seed, capsys):
    # The edit is allowlisted, so there is no work to discard on main.
    root, _, _ = off_repo
    with open(root / "docs" / "agents" / "notes.md", "a") as notes:
        notes.write("mine\n")
    hold_flow(root, slug="feat", phase="implement", issue=11, branch=None, base="main")
    exclude_orchestrator(root)

    code, out, err = orch(capsys, "create", git=Git(cwd=str(root)), gh=fake(seed))

    assert (code, out) == (1, "")
    assert err.startswith("orch: could not create %s from refs/remotes/origin/main: " % FLOW)
    assert "would be overwritten" in err and "docs/agents/notes.md" in err
    state = json.loads(state_json(root).read_text())
    assert (repo_facts(root, FLOW), state["branch"], state["base_sha"],
            (root / "docs" / "agents" / "notes.md").read_text()) == (
        ("none", "<unset>", "main", ""), None, None, "one\nmine\n")


def test_a_restart_whose_checkout_git_refuses_dies_with_git_s_message_after_it(
        off_repo, seed, capsys):
    # The flow's branch tracks an allowlisted file main holds untracked: no
    # work to discard, but a checkout git will not make over it.
    root, _, _ = off_repo
    run_git(root, "checkout", "-qb", FLOW)
    committed(root, {"docs/agents/plan.md": "branch\n"}, "plan")
    run_git(root, "checkout", "-q", "main")
    (root / "docs" / "agents" / "plan.md").write_text("mine\n")
    hold_flow(root, slug="feat", phase="implement", issue=11, branch=FLOW, base="main")
    exclude_orchestrator(root)

    code, out, err = orch(capsys, "create", git=Git(cwd=str(root)), gh=fake(seed))

    assert (code, out) == (1, "")
    assert "would be overwritten" in err and "docs/agents/plan.md" in err
    assert err.endswith("orch: could not check out %s\n" % FLOW)
    assert (run_git(root, "branch", "--show-current"),
            (root / "docs" / "agents" / "plan.md").read_text()) == ("main", "mine\n")


def restarting_with_an_am(root, on):
    """The repository at <root> with flow feat's branch FLOW made and
    recorded, and a `git am` stopped with a clean tree on branch <on>, made
    when it is not FLOW: the commit <on> named before the am. git's identity
    is set there, for the abort the code under test runs."""
    git_identity(root)
    run_git(root, "branch", FLOW)
    record_base(root, FLOW, base="main", sha=tip(root, FLOW))
    hold_flow(root, slug="feat", phase="implement", issue=11, branch=FLOW, base="main")
    exclude_orchestrator(root)
    run_git(root, "checkout", "-q", *([on] if on == FLOW else ["-b", on]))
    return stopped_am(root, "a.txt")


def test_create_on_a_branch_not_the_flow_s_with_a_clean_tree_am_dies_discarding_nothing(
        off_repo, seed, capsys):
    root, _, _ = off_repo
    restarting_with_an_am(root, "human-scratch")
    before = commit_of(root)

    assert orch(capsys, "create", git=Git(cwd=str(root)), gh=fake(seed), env=AUTOPILOT_ONLY) == (
        1, "", foreign_refusal("human-scratch"))
    assert (am_stopped(root), tip(root, "human-scratch")) == (True, before)


def test_a_restart_on_the_flow_s_branch_under_autopilot_discards_a_clean_tree_am(
        off_repo, seed, capsys):
    root, _, _ = off_repo
    before = restarting_with_an_am(root, FLOW)

    assert orch(capsys, "create", git=Git(cwd=str(root)), gh=fake(seed), env=AUTOPILOT_ONLY) == (
        0, FLOW + "\n", "")
    assert (am_stopped(root), tip(root, FLOW), run_git(root, "branch", "--show-current")) == (
        False, before, FLOW)


# --- busy ------------------------------------------------------------------------------

TREE_BUSY = "busy: the working tree has changes outside the planning allowlist: "


def busy(capsys, git, *argv):
    return orch(capsys, "busy", *argv, git=git)


@pytest.mark.parametrize("dirty", [(), ("docs/agents/note.md",)], ids=["clean", "allowlisted"])
def test_a_checkout_clean_outside_the_allowlist_is_free_printing_nothing(tmp_path, capsys, dirty):
    assert busy(capsys, forking(tmp_path, dirty=dirty)) == (0, "", "")


def test_a_dirty_tree_outside_the_allowlist_is_busy_naming_every_path(tmp_path, capsys):
    git = forking(tmp_path, dirty=["README.md", "docs/agents/note.md", "stray.txt"])

    assert busy(capsys, git) == (3, TREE_BUSY + "README.md, stray.txt\n", "")


def test_a_working_tree_that_cannot_be_read_exits_1_printing_no_busy_line(tmp_path, capsys):
    git = forking(tmp_path, dirty="fatal: index file corrupt")

    assert busy(capsys, git) == (1, "", (
        "orch: git status failed - cannot check the working tree: fatal: index file corrupt\n"))


def test_a_plugin_made_branch_with_no_pr_is_busy_ahead_of_a_dirty_tree(tmp_path, capsys):
    git = forking(tmp_path, on="quick/5-held", dirty=["README.md"],
                  **{"branch__quick/5-held__orchestrator_base": "main"})

    assert busy(capsys, git) == (3, "busy: branch quick/5-held has no PR yet\n", "")


def test_busy_from_another_directory_reads_the_handed_checkout_s_branch_record(
        off_repo, seed, capsys, elsewhere):
    root, _, _ = off_repo
    run_git(root, "checkout", "-qb", NAME)
    record_base(root, NAME, "main")

    assert orch_branch_from_elsewhere(capsys, seed, root, "busy") == (
        3, "busy: branch %s has no PR yet\n" % NAME, "")


def test_a_flow_mid_pipeline_is_busy_ahead_of_the_branch_and_tree(tmp_path, capsys):
    hold_flow(tmp_path, slug="held", phase="implement")
    git = forking(tmp_path, on="quick/5-held", dirty=["README.md"],
                  **{"branch__quick/5-held__orchestrator_base": "main"})

    assert busy(capsys, git) == (
        3, "busy: a flow is mid-pipeline (slug: held, phase: implement)\n", "")


# --- base-sha --------------------------------------------------------------------------

QUICK = "quick/1-sha"


@pytest.fixture(scope="module")
def sha_repo_template(tmp_path_factory):
    """The sha_repo fixture's repositories, built once for the module: their
    directory."""
    base = tmp_path_factory.mktemp("sha_repo")
    root, _ = origin_main_clone(base, {"a.txt": "a\n"})
    run_git(root, "checkout", "-q", "--no-track", "-b", QUICK, "refs/remotes/origin/main")
    run_git(root, "commit", "-q", "--allow-empty", "-m", "work on the branch")
    return base


@pytest.fixture
def sha_repo(sha_repo_template, tmp_path):
    """A clone of a bare origin holding main, origin/HEAD naming it, on QUICK
    branched off origin/main with one commit of its own and nothing
    recorded: the clone's root."""
    copied_origin(sha_repo_template, tmp_path, "repo")
    return tmp_path / "repo"


def base_sha(capsys, seed, root, *argv):
    return orch(capsys, "base-sha", *argv, git=Git(cwd=str(root)), gh=fake(seed))


def advance_origin_main(root):
    """Moves origin's main one commit on, fetched, and merges it into QUICK:
    origin's new tip."""
    run_git(root, "checkout", "-q", "-b", "advance", "refs/remotes/origin/main")
    run_git(root, "commit", "-q", "--allow-empty", "-m", "main moves on")
    run_git(root, "push", "-q", "origin", "advance:refs/heads/main")
    run_git(root, "fetch", "-q", "origin")
    run_git(root, "checkout", "-q", QUICK)
    run_git(root, "branch", "-q", "-D", "advance")
    run_git(root, "merge", "-q", "--no-edit", "refs/remotes/origin/main")
    return commit_of(root, "refs/remotes/origin/main")


@pytest.fixture(scope="module")
def moved_sha_repo_template(sha_repo_template, tmp_path_factory):
    """The moved_sha_repo fixture's repositories, built once for the module -
    a copy of sha_repo_template on which advance_origin_main has run once:
    (their directory, origin's main tip before the move, its tip after)."""
    base = tmp_path_factory.mktemp("moved_sha_repo")
    copied_origin(sha_repo_template, base, "repo")
    root = base / "repo"
    branched = commit_of(root, "refs/remotes/origin/main")
    return base, branched, advance_origin_main(root)


@pytest.fixture
def moved_sha_repo(moved_sha_repo_template, tmp_path):
    """The sha_repo fixture's clone, copied from moved_sha_repo_template,
    where origin's main has moved on by one commit, fetched and merged into
    QUICK: (the clone's root, origin's main tip before the move, its tip
    after)."""
    template, branched, moved = moved_sha_repo_template
    copied_origin(template, tmp_path, "repo")
    return tmp_path / "repo", branched, moved


def test_base_sha_prints_the_recorded_base_sha_however_the_base_moved(
        moved_sha_repo, seed, capsys, elsewhere):
    sha_repo, branched, _ = moved_sha_repo
    record_base(sha_repo, QUICK, sha=branched)

    assert orch_branch_from_elsewhere(capsys, seed, sha_repo, "base-sha") == (
        0, branched + "\n", "")


def test_with_no_recorded_sha_it_prints_the_merge_base_with_origin_s_base_over_the_local(
        moved_sha_repo, seed, capsys):
    sha_repo, _, moved = moved_sha_repo
    record_base(sha_repo, QUICK, "main")

    # Local main still sits at the branched tip; origin's copy answers.
    assert base_sha(capsys, seed, sha_repo) == (0, moved + "\n", "")


def test_with_no_remote_tracking_ref_it_uses_the_local_base(moved_sha_repo, seed, capsys):
    sha_repo, branched, _ = moved_sha_repo
    run_git(sha_repo, "branch", "-q", "localbase", branched)
    record_base(sha_repo, QUICK, "localbase")

    assert base_sha(capsys, seed, sha_repo) == (0, branched + "\n", "")


def test_with_neither_key_it_uses_the_base_setting_else_the_default_branch(
        sha_repo, seed, capsys):
    branched = commit_of(sha_repo, "refs/remotes/origin/main")
    run_git(sha_repo, "checkout", "-q", "-b", "uat", branched)
    run_git(sha_repo, "commit", "-q", "--allow-empty", "-m", "uat only")
    run_git(sha_repo, "push", "-q", "origin", "uat:refs/heads/uat")
    run_git(sha_repo, "fetch", "-q", "origin")
    run_git(sha_repo, "checkout", "-q", "-b", "quick/2-legacy", "uat")
    run_git(sha_repo, "commit", "-q", "--allow-empty", "-m", "legacy work")
    run_git(sha_repo, "config", "orchestrator.base", "uat")
    setting = base_sha(capsys, seed, sha_repo)
    run_git(sha_repo, "config", "--unset", "orchestrator.base")

    assert (setting, base_sha(capsys, seed, sha_repo)) == (
        (0, commit_of(sha_repo, "refs/remotes/origin/uat") + "\n", ""), (0, branched + "\n", ""))


def test_with_no_recorded_sha_the_fallback_reads_the_branch_s_record_once(capsys):
    merge_base = "c" * 40
    git = ReadCountingGit(toplevel=ROOT,
                          local_config=[("branch.%s.orchestrator-base" % QUICK, "main")])
    git.seed("current_branch", answer=QUICK)
    git.seed("ref_exists", "refs/remotes/origin/main", answer=True)
    git.seed("merge_base", "HEAD", "refs/remotes/origin/main", answer=merge_base)

    assert (orch(capsys, "base-sha", git=git), git.record_reads) == (
        (0, merge_base + "\n", ""), 1)


def test_a_detached_head_is_refused(capsys):
    # An unseeded current_branch answers None, which is a detached HEAD.
    assert orch(capsys, "base-sha", git=FakeGit(toplevel=ROOT)) == (
        1, "", "orch: not on a branch (detached HEAD)\n")


def test_a_base_neither_on_origin_nor_local_is_refused(capsys):
    git = FakeGit(toplevel=ROOT,
                  local_config=[("branch.%s.orchestrator-base" % QUICK, "gone")])
    git.seed("current_branch", answer=QUICK)

    # An unseeded ref_exists answers that there is no such ref.
    assert orch(capsys, "base-sha", git=git) == (1, "", (
        "orch: base branch gone of %s is neither on origin nor local - no base SHA to fall"
        " back to\n" % QUICK))


def test_a_base_sharing_no_history_with_the_branch_is_refused(sha_repo, seed, capsys):
    run_git(sha_repo, "checkout", "-q", "--orphan", "unrelated")
    run_git(sha_repo, "commit", "-q", "--allow-empty", "-m", "elsewhere")
    run_git(sha_repo, "checkout", "-q", QUICK)
    record_base(sha_repo, QUICK, "unrelated")

    assert base_sha(capsys, seed, sha_repo) == (1, "", (
        "orch: %s shares no history with base branch unrelated\n" % QUICK))


# --- retire ----------------------------------------------------------------------------

OLD, NEW = "orch/7-feature", "orch/7-feature-redo-1"


@pytest.fixture(scope="module")
def tagged_template(tmp_path_factory):
    """The tagged fixture's repositories, built once for the module: their
    directory."""
    base = tmp_path_factory.mktemp("tagged")
    root, _ = origin_main_clone(base, {"a.txt": "a\n"})
    run_git(root, "commit", "-q", "--allow-empty", "-m", "later")
    run_git(root, "checkout", "-q", "-b", OLD)
    run_git(root, "push", "-q", "-u", "origin", OLD)
    for tag in (OLD, NEW):
        run_git(root, "tag", tag, "HEAD~1")
    run_git(root, "push", "-q", "origin", "refs/tags/" + OLD)
    return base


@pytest.fixture
def tagged(tagged_template, tmp_path):
    """A clone of a bare origin holding main, two commits deep, on OLD
    pushed and tracking origin's, a tag named OLD and one named NEW at the
    older commit, OLD's tag pushed too (#2337): (clone, origin)."""
    origin = copied_origin(tagged_template, tmp_path, "repo")
    return tmp_path / "repo", origin


def test_retire_beside_tags_named_like_both_branches_moves_the_branch_itself(
        tagged, seed, capsys, elsewhere):
    root, origin = tagged
    old_tip = tip(root, OLD)

    assert orch_branch_from_elsewhere(capsys, seed, root, "retire", OLD, NEW) == (
        0, NEW + "\n", "")
    assert (tip(root, NEW), tip(origin, NEW),
            run_git(origin, "for-each-ref", "refs/heads/" + OLD),
            run_git(root, "config", "--get", "branch.%s.merge" % NEW)) == (
        old_tip, old_tip, "", "refs/heads/" + NEW)


def test_retire_of_a_name_only_a_tag_has_says_the_branch_does_not_exist(tagged, capsys):
    root, _ = tagged
    run_git(root, "tag", "tg-only", "HEAD~1")

    assert orch(capsys, "retire", "tg-only", "tg-only-redo-1", git=Git(cwd=str(root))) == (
        1, "", "orch: branch tg-only does not exist\n")


def test_retire_resumes_beside_a_tag_named_old_once_new_exists(tagged, capsys):
    # A previous call renamed locally only: origin still has OLD, beside
    # OLD's pushed tag.
    root, origin = tagged
    run_git(root, "tag", "-d", NEW)
    run_git(root, "branch", "-m", OLD, NEW)

    assert orch(capsys, "retire", OLD, NEW, git=Git(cwd=str(root))) == (0, NEW + "\n", "")
    assert (run_git(origin, "for-each-ref", "--format=%(refname)", "refs/heads/"),
            run_git(origin, "for-each-ref", "--format=%(refname)", "refs/tags/")) == (
        "refs/heads/main\nrefs/heads/" + NEW, "refs/tags/" + OLD)
