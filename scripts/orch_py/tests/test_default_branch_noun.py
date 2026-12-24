"""`orch.sh default-branch [--sha]`, called in-process through the base
module's run_default_branch, against FakeGit and the gh fake, but for three
cases on a real clone of a real bare origin under tmp_path, which a fake
would only restate: --sha's no-fetch promise, about the remote-tracking ref,
origin/HEAD looked up beside a local branch named origin/main, and a handed
checkout read from another repository's directory. Each expected output,
message and exit code is the noun's contract, verbatim."""
from __future__ import annotations

from conftest import (GITHUB_ORIGIN, CountingGh, commit_of, committed, fake, outcome,
                      origin_main_clone, run_git, tip, uat_default_clone)
from orch import base as module
from orch.cli import run_context
from orch.git import Git
from orch.git_fake import FakeGit

ROOT = "/nonexistent/checkout"
USAGE = "orch: usage: orch.sh default-branch [--sha]\n"


def checkout(head=None, *names, **config):
    """A FakeGit at ROOT with the acme/widgets origin, origin/HEAD naming
    <head> (None for unset), each of <names> a valid branch name, its local
    config holding <config>."""
    git = FakeGit(GITHUB_ORIGIN, toplevel=ROOT, local_config=config)
    git.seed("origin_head_branch", answer=head)
    for name in names:
        git.seed("is_branch_name", name, answer=True)
    return git


def orch(capsys, git, gh, *argv, env=None):
    """`orch.sh default-branch <argv>` in-process, in a context made at the
    checkout of <git>, through the gh adapter <gh>: (exit code, stdout,
    stderr)."""
    return outcome(capsys, lambda: module.run_default_branch(
        list(argv), run_context(git, {} if env is None else env), gh=gh))


# --- the sources -----------------------------------------------------------------------


def test_default_branch_falls_back_from_github_to_origin_head_to_main(capsys, seed):
    assert orch(capsys, checkout(None, "some-feature"), fake(seed)) == (0, "main\n", "")
    assert orch(capsys, checkout("some-feature", "trunk", "some-feature"), fake(seed)) == (
        0, "some-feature\n", "")
    seed.default_branch("trunk\n")
    assert orch(capsys, checkout("some-feature", "trunk", "some-feature"), fake(seed)) == (
        0, "trunk\n", "")


def test_a_local_branch_named_origin_main_still_leaves_main_the_default(capsys, seed, tmp_path):
    """#1111: a local branch named origin/main makes git's short name for
    origin/HEAD ambiguous (remotes/origin/main); origin/HEAD, read in full,
    still names main. The origin is a local path, so GitHub is not asked."""
    root, _ = origin_main_clone(tmp_path, {"f.txt": "one\n"})
    run_git(root, "branch", "origin/main")

    assert orch(capsys, Git(str(root)), fake(seed)) == (0, "main\n", "")


def test_a_base_setting_leaves_the_default_branch_as_it_is(capsys, seed):
    git = checkout("main", "main", **{"orchestrator.base": "uat"})

    assert orch(capsys, git, fake(seed)) == (0, "main\n", "")


def test_each_run_asks_github_afresh_and_sees_a_rename(capsys, seed):
    gh = CountingGh(seed.store, {}, sleep=lambda _: None)
    git = checkout("main", "main", "trunk")

    seed.default_branch("main\n")
    assert orch(capsys, git, gh) == (0, "main\n", "")
    seed.default_branch("trunk\n")
    assert orch(capsys, git, gh) == (0, "trunk\n", "")
    assert gh.default_asks == ["acme/widgets", "acme/widgets"]


# --- the usage and the checkout ----------------------------------------------------------


def test_any_argument_but_a_lone_sha_is_refused_with_the_usage(capsys, seed):
    assert orch(capsys, checkout("main", "main"), fake(seed), "--sha", "extra") == (1, "", USAGE)


def test_from_another_directory_the_handed_checkout_s_default_branch_is_named(
        capsys, seed, tmp_path, elsewhere):
    """The handed checkout's origin is a local path, so GitHub is not asked:
    its origin/HEAD names uat, where the process's repository has none."""
    root = uat_default_clone(tmp_path)

    assert outcome(capsys, lambda: module.run_default_branch(
        [], run_context(Git(), {}, str(root)), gh=fake(seed))) == (0, "uat\n", "")
    assert outcome(capsys, lambda: module.run_default_branch(
        ["--sha"], run_context(Git(), {}, str(root)), gh=fake(seed))) == (
        0, commit_of(root, "refs/remotes/origin/uat") + "\n", "")


# --- --sha -----------------------------------------------------------------------------


def test_sha_prints_the_remote_tracking_tip_and_never_fetches(capsys, seed, tmp_path):
    root, fetched_tip = origin_main_clone(tmp_path, {"f.txt": "one\n"})
    seed.default_branch("main\n")
    moved = committed(root, {"f.txt": "two\n"}, "moved on")
    run_git(root, "push", "-q", "origin", "HEAD:refs/heads/main")
    run_git(root, "update-ref", "refs/remotes/origin/main", fetched_tip)
    git = Git(str(root))

    assert tip(tmp_path / "origin.git", "main") == moved
    assert orch(capsys, git, fake(seed), "--sha") == (0, fetched_tip + "\n", "")
    assert commit_of(root, "refs/remotes/origin/main") == fetched_tip
    assert orch(capsys, git, fake(seed)) == (0, "main\n", "")


def test_sha_dies_naming_the_missing_remote_tracking_ref(capsys, seed):
    assert orch(capsys, checkout("main", "main"), fake(seed), "--sha") == (
        1, "", "orch: no refs/remotes/origin/main - fetch the default branch first\n")


def test_sha_reads_the_default_branch_s_own_ref(capsys, seed):
    seed.default_branch("trunk\n")
    git = checkout("main", "main", "trunk")
    git.seed("resolve_commit", "refs/remotes/origin/trunk", answer="c" * 40)

    assert orch(capsys, git, fake(seed), "--sha") == (0, "c" * 40 + "\n", "")
