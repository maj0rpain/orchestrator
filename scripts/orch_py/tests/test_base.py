"""The base module's default-branch lookup, as the bash lookup found it:
GitHub's answer through the repo pin when it names a branch, else
origin/HEAD's branch, else main - the name and its source, never a failure -
and the readers on it, each taking the lookup's adapters whole and making the
gh adapter only when GitHub is asked."""
from __future__ import annotations

import pytest

from orch.base import LookupAdapters, base_branch_into, default_branch, recorded_base_into
from orch.flow_state import flow_base_fallback_into
from orch.gh_fake import FakeGh
from orch.git import FakeGit
from orch.repo import RepoPin

from conftest import GH_502, GITHUB_ORIGIN, died_of

BANNER = "mise ~/.config/mise/config.toml tools: gh@2.102.0\ntrunk"


def lookup(seed, git):
    """The lookup on the gh fake over <seed>'s store, its repo pinned to
    <git>'s origin."""
    pin = RepoPin({}, git)
    gh = FakeGh(seed.store, {}, pin=pin, sleep=lambda _: None)
    return default_branch(LookupAdapters(lambda: gh, git, pin))


def unmade(git):
    """The lookup's adapters on <git>, a pin on its origin, with a gh maker
    that fails the test if it is ever called."""

    def never():
        raise AssertionError("the gh adapter was made")

    return LookupAdapters(never, git, RepoPin({}, git))


def branches(*names):
    """A checkout with the acme/widgets origin, where each of <names> is a
    valid branch name."""
    git = FakeGit(GITHUB_ORIGIN)
    for name in names:
        git.seed("is_branch_name", name, answer=True)
    return git


def test_github_s_answer_wins_when_it_names_a_branch(seed):
    seed.default_branch("trunk")
    git = branches("trunk", "main")
    git.seed("origin_head_branch", answer="main")

    assert lookup(seed, git) == ("trunk", "github")


@pytest.mark.parametrize("answer", ["not a branch", BANNER + "\n", "\n"],
                         ids=["not-a-branch", "banner", "empty"])
def test_an_answer_that_names_no_branch_falls_through_to_origin_head(seed, answer):
    seed.default_branch(answer)
    git = branches("trunk", "develop")
    git.seed("origin_head_branch", answer="develop")

    assert lookup(seed, git) == ("develop", "origin-head")


def test_a_failed_github_read_falls_through_with_no_death_or_warning(seed, capsys):
    seed.default_branch("trunk")
    seed.fail("adapter_repo_default_branch", GH_502)
    git = branches("trunk", "develop")
    git.seed("origin_head_branch", answer="develop")

    assert lookup(seed, git) == ("develop", "origin-head")
    assert capsys.readouterr() == ("", "")


def test_origin_head_must_name_a_branch_or_main_is_the_guess(seed):
    git = branches()
    git.seed("origin_head_branch", answer="not a branch")

    assert lookup(seed, git) == ("main", "fallback")


def test_main_is_the_guess_when_nothing_answers(seed):
    assert lookup(seed, branches("main")) == ("main", "fallback")


def test_no_gh_adapter_is_made_when_no_repo_resolves():
    git = FakeGit()
    git.seed("is_branch_name", "develop", answer=True)
    git.seed("origin_head_branch", answer="develop")

    assert default_branch(unmade(git)) == ("develop", "origin-head")


def test_a_base_setting_answers_with_no_gh_adapter_made():
    git = FakeGit(GITHUB_ORIGIN, local_config={"orchestrator.base": "release"})

    assert base_branch_into(unmade(git)) == "release"


def test_a_branch_recording_its_base_answers_with_no_gh_adapter_made():
    git = FakeGit(GITHUB_ORIGIN, local_config={"branch.feature.orchestrator-base": "develop"})

    assert recorded_base_into(unmade(git), "feature") == "develop"


def test_a_recorded_base_dies_where_git_cannot_read_the_local_config(capsys):
    git = FakeGit(GITHUB_ORIGIN, local_config={"branch.feature.orchestrator-base": "develop"},
                  config_read_fails=["local"])

    assert died_of(capsys, lambda: recorded_base_into(unmade(git), "feature")) == (
        1, "", "orch: cannot read local git config\n")


def test_a_flow_recording_its_base_answers_with_no_gh_adapter_made():
    assert flow_base_fallback_into("release", unmade(FakeGit(GITHUB_ORIGIN))) == "release"
