"""`orch.sh repo show [--name|--host]`, called in-process through the repo
module's run against FakeGit - or, for a handed checkout read from another
repository's directory, a real repository - the SSH lookup an SSH form's host
goes through stood in: each expected output, message and exit code is the
noun's contract, verbatim."""
from __future__ import annotations

import pytest

from conftest import git_repo, outcome
from orch import repo as module
from orch.cli import run_context
from orch.git import Git
from orch.git_fake import FakeGit
from orch.repo import RepoPin

ROOT = "/nonexistent/checkout"
WIDGETS = "https://github.com/acme/widgets.git"
REMEDY = ("orch: no GitHub repo to work on: origin is missing or not a GitHub owner/name"
          " - set GH_REPO=<owner>/<repo>\n")


def identity(host):
    return host


def orch(capsys, *argv, origin=WIDGETS, env=None, lookup=identity, git=None):
    """`orch.sh repo <argv>` in-process, in a context made at a checkout at
    ROOT whose origin is <origin> (None for none), under <env>, an SSH form's
    host looked up through <lookup>: (exit code, stdout, stderr)."""
    env = {} if env is None else env
    if git is None:
        git = FakeGit({} if origin is None else {"origin": origin}, toplevel=ROOT)
    context = run_context(git, env)
    return outcome(capsys, lambda: module.run(
        list(argv), context, pin=RepoPin(env, context.git, lookup)))


# --- show ------------------------------------------------------------------------------


def test_a_github_origin_shows_its_name_and_source(capsys):
    assert orch(capsys, "show", origin="https://github.com/o/r.git") == (0, "o/r (origin)\n", "")


def test_gh_repo_wins_over_origin(capsys):
    env = {"GH_REPO": "fork/widgets"}

    assert orch(capsys, "show", env=env) == (0, "fork/widgets (GH_REPO)\n", "")
    assert orch(capsys, "show", "--name", env=env) == (0, "fork/widgets\n", "")


@pytest.mark.parametrize("env, origin, host", [
    ({}, WIDGETS, "github.com"),
    ({"GH_REPO": "ghe.example.com/fork/widgets"}, WIDGETS, "ghe.example.com"),
    ({"GH_HOST": "other.example.com"}, WIDGETS, "github.com"),
    ({"GH_REPO": "fork/widgets", "GH_HOST": "ghe.example.com"}, WIDGETS, "ghe.example.com"),
    ({}, "git@ghe.example.com:acme/widgets.git", "ghe.example.com"),
], ids=["owner-repo", "explicit-host", "origin-under-user-host", "user-gh-repo-and-host",
        "origin-host"])
def test_show_host_prints_the_host_gh_targets(capsys, env, origin, host):
    assert orch(capsys, "show", "--host", env=env, origin=origin) == (0, host + "\n", "")


def test_show_from_another_directory_names_the_handed_checkout_s_origin(
        tmp_path, capsys, elsewhere):
    # The process's repository has no origin.
    root = tmp_path / "checkout"
    git_repo(root, WIDGETS)

    assert outcome(capsys, lambda: module.run(
        ["show"], run_context(Git(), {}, str(root)))) == (0, "acme/widgets (origin)\n", "")


# --- the SSH lookup --------------------------------------------------------------------


@pytest.mark.parametrize("url", ["git@github-work:acme/widgets.git",
                                 "ssh://git@github-work/acme/widgets.git"])
def test_an_ssh_alias_origin_resolves_through_the_lookup(capsys, url):
    assert orch(capsys, "show", "--name", origin=url, lookup=lambda _: "github.com") == (
        0, "acme/widgets\n", "")


@pytest.mark.parametrize("answer, name", [
    ("ghe.example.com", "ghe.example.com/acme/widgets"),
    ("ssh.github.com", "acme/widgets"),
], ids=["ghe", "ssh-github"])
def test_the_lookup_s_answer_is_normalised_as_gh_does(capsys, answer, name):
    assert orch(capsys, "show", "--name", origin="git@github-work:acme/widgets.git",
                lookup=lambda _: answer) == (0, name + "\n", "")


# --- no repo ---------------------------------------------------------------------------


def test_with_no_repo_show_dies_with_the_repo_remedy(capsys):
    assert orch(capsys, "show", origin=None) == (1, "", REMEDY)


def test_an_origin_with_no_owner_name_path_does_not_resolve(capsys):
    assert orch(capsys, "show", origin="https://example.invalid/notgithub") == (1, "", REMEDY)


def test_an_origin_with_a_credential_in_its_query_does_not_resolve_or_print(capsys):
    assert orch(capsys, "show", origin="https://github.com/o/r?access_token=XYZ") == (
        1, "", REMEDY)
