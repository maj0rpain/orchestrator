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

from conftest import GH_502, GITHUB_ORIGIN, CountingGh, died_of

BANNER = "mise ~/.config/mise/config.toml tools: gh@2.102.0\ntrunk"


def lookup(seed, git):
    """The lookup on the gh fake over <seed>'s store, its repo pinned to
    <git>'s origin."""
    gh = FakeGh(seed.store, {}, pin=RepoPin({}, git), sleep=lambda _: None)
    return default_branch(carrier(gh, git))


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


def test_main_is_the_guess_when_origin_head_is_invalid_or_missing(seed):
    git = branches()
    git.seed("origin_head_branch", answer="not a branch")
    assert lookup(seed, git) == ("main", "fallback")
    assert lookup(seed, branches("main")) == ("main", "fallback")


class CountingGit(FakeGit):
    """FakeGit counting the git work the lookup can make: name_checks, its
    is_branch_name calls, and head_reads, its origin_head_branch reads."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name_checks = self.head_reads = 0

    def is_branch_name(self, name):
        self.name_checks += 1
        return super().is_branch_name(name)

    def origin_head_branch(self):
        self.head_reads += 1
        return super().origin_head_branch()


def counted(seed, *names, head=None):
    """A counting checkout with the acme/widgets origin, each of <names> a
    valid branch name and origin/HEAD naming <head>, and the counting gh fake
    over <seed>'s store pinned to its origin."""
    git = CountingGit(GITHUB_ORIGIN)
    for name in names:
        git.seed("is_branch_name", name, answer=True)
    git.seed("origin_head_branch", answer=head)
    gh = CountingGh(seed.store, {}, pin=RepoPin({}, git), sleep=lambda _: None)
    return gh, git


def carrier(gh, git):
    """A carrier over the gh fake <gh> and the git stand-in <git>."""
    return LookupAdapters(lambda: gh, git, RepoPin({}, git))


def twice(adapters):
    """The lookup's answers to two calls on the one carrier <adapters>."""
    return [default_branch(adapters), default_branch(adapters)]


def test_two_lookups_on_one_carrier_ask_github_and_check_the_name_once(seed):
    seed.default_branch("trunk")
    gh, git = counted(seed, "trunk", "main", head="main")

    assert twice(carrier(gh, git)) == [("trunk", "github")] * 2
    assert (len(gh.default_asks), git.name_checks) == (1, 1)


def test_a_failed_github_read_is_tried_once_and_its_fallback_kept(seed):
    seed.default_branch("trunk")
    seed.fail("adapter_repo_default_branch", GH_502)
    gh, git = counted(seed, "trunk", "develop", head="develop")

    assert twice(carrier(gh, git)) == [("develop", "origin-head")] * 2
    assert (len(gh.default_asks), git.head_reads) == (1, 1)


def test_an_answer_naming_no_branch_is_asked_once_and_its_fallback_kept(seed):
    seed.default_branch("not a branch")
    gh, git = counted(seed, "develop", head="develop")

    assert twice(carrier(gh, git)) == [("develop", "origin-head")] * 2
    assert len(gh.default_asks) == 1


def test_main_is_kept_when_github_fails_and_no_origin_head_names_a_branch(seed):
    seed.fail("adapter_repo_default_branch", GH_502)
    gh, git = counted(seed)

    assert twice(carrier(gh, git)) == [("main", "fallback")] * 2
    assert (len(gh.default_asks), git.head_reads) == (1, 1)


def test_a_carrier_with_no_repo_keeps_its_local_answer_with_no_gh_adapter_made():
    git = CountingGit()
    git.seed("is_branch_name", "develop", answer=True)
    git.seed("origin_head_branch", answer="develop")

    assert twice(unmade(git)) == [("develop", "origin-head")] * 2
    assert git.head_reads == 1


def test_each_carrier_asks_github_for_itself(seed):
    seed.default_branch("trunk")
    gh, git = counted(seed, "trunk")

    assert [default_branch(carrier(gh, git)) for _ in range(2)] == [("trunk", "github")] * 2
    assert len(gh.default_asks) == 2


def test_a_base_setting_answers_with_no_gh_adapter_made():
    git = FakeGit(GITHUB_ORIGIN, local_config={"orchestrator.base": "release"})

    assert base_branch_into(unmade(git)) == "release"


def test_a_branch_recording_its_base_answers_with_no_gh_adapter_made():
    git = FakeGit(GITHUB_ORIGIN, local_config={"branch.feature.orchestrator-base": "develop"})

    assert recorded_base_into(unmade(git), "feature") == "develop"


def test_a_branch_recording_no_base_dies_where_git_cannot_read_the_global_config(capsys):
    git = FakeGit(GITHUB_ORIGIN, config_read_fails=["global"])

    assert died_of(capsys, lambda: recorded_base_into(unmade(git), "feature")) == (
        1, "", "orch: cannot read git config\n")


def test_a_flow_recording_its_base_answers_with_no_gh_adapter_made():
    assert flow_base_fallback_into("release", unmade(FakeGit(GITHUB_ORIGIN))) == "release"


# A checkout other than the fake's own, with its origin/HEAD and a valid
# branch of its own: what at(root) binds a carrier to.
OTHER = "/other"


def two_checkouts():
    """A fake at /repo, origin/HEAD naming trunk, and OTHER, origin/HEAD
    naming develop, each name a valid branch at its own root."""
    git = FakeGit(GITHUB_ORIGIN, toplevel="/repo", checkouts={OTHER: OTHER})
    git.seed("is_branch_name", "trunk", answer=True)
    git.seed("origin_head_branch", answer="trunk")
    other_git = git.at(OTHER)
    other_git.seed("is_branch_name", "develop", answer=True)
    other_git.seed("origin_head_branch", answer="develop")
    return git


def test_a_rebound_carrier_reads_at_the_root_with_the_handed_gh_and_pin(seed):
    git = two_checkouts()
    pin = RepoPin({}, git)
    gh = FakeGh(seed.store, {}, pin=pin, sleep=lambda _: None)

    rebound = LookupAdapters.of(gh, git, {}, pin).at(OTHER)

    assert (rebound.git.toplevel(), rebound.gh(), rebound.pin) == (OTHER, gh, pin)


def test_a_carrier_handed_no_gh_or_pin_rebinds_with_a_fresh_pin_on_the_root():
    env = {"GH_REPO": "acme/widgets"}
    adapters = LookupAdapters.of(None, two_checkouts(), env)

    rebound = adapters.at(OTHER)

    assert isinstance(rebound.pin, RepoPin) and rebound.pin is not adapters.pin
    assert (rebound.pin.git, rebound.pin.env) == (rebound.git, env)


def test_a_rebound_carrier_looks_the_default_branch_up_again_at_its_root():
    git = two_checkouts()
    adapters = LookupAdapters.of(None, git, {}, RepoPin({}, FakeGit()))
    assert default_branch(adapters) == ("trunk", "origin-head")

    assert default_branch(adapters.at(OTHER)) == ("develop", "origin-head")


def test_a_bare_carrier_rebinds_with_a_fresh_pin_under_an_empty_environment():
    adapters = unmade(two_checkouts())

    rebound = adapters.at(OTHER)

    assert rebound.git.toplevel() == OTHER and rebound.pin is not adapters.pin
    assert (rebound.pin.git, rebound.pin.env) == (rebound.git, {})


def test_a_carrier_handed_a_gh_alone_keeps_it_with_a_fresh_pin_on_the_root(seed):
    git = two_checkouts()
    gh = FakeGh(seed.store, {}, pin=RepoPin({}, git), sleep=lambda _: None)
    adapters = LookupAdapters.of(gh, git, {})

    rebound = adapters.at(OTHER)

    assert rebound.gh() is gh and rebound.pin is not adapters.pin
    assert rebound.pin.git == rebound.git
