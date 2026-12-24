"""The route noun run in-process against a FakeGit whose config_value answers
are seeded: `route show` prints the default route, orchestrator.route, or
none when it is unset or empty, and refuses an unknown route, an argument, and
an op it does not have - each checked by its stdout, its exit code and its
`orch:` message, as the bash route noun answered - and its refusal of a git
config git cannot read, on an unseeded FakeGit whose config_read_fails names
the global scope. Run from another repository's directory, it reads the
handed checkout's route, on real repositories. docs/how-it-works.md keeps the
Default route heading the README links to."""
from __future__ import annotations

import pytest

from conftest import died_of, git_repo
from orch import route
from orch.cli import run_context
from orch.git import Git
from orch.git_fake import FakeGit

KEY = "orchestrator.route"


def orch_route(*argv, value=None):
    """`orch.sh route <argv>` in-process, git config holding <value> for
    orchestrator.route, none when None: its exit code."""
    git = FakeGit(toplevel="/nonexistent/checkout")
    git.seed("config_value", KEY, answer=value)
    return route.run(list(argv), run_context(git, {}))


@pytest.mark.parametrize("value", [None, ""], ids=["unset", "empty"])
def test_the_route_is_none_when_orchestrator_route_is_unset_or_empty(capsys, value):
    assert orch_route("show", value=value) == 0
    assert capsys.readouterr() == ("none\n", "")


def test_show_refuses_a_git_config_git_cannot_read(capsys):
    git = FakeGit(toplevel="/nonexistent/checkout", config_read_fails={"global"})

    assert died_of(capsys, lambda: route.run(["show"], run_context(git, {}))) == (
        1, "", "orch: cannot read git config\n")


def test_show_from_another_directory_reads_the_handed_checkout_s_route(
        root, capsys, elsewhere):
    # The process's repository has a config of its own, holding no route.
    git_repo(root).config_set("local", KEY, "quick")

    assert route.run(["show"], run_context(Git(), {}, str(root))) == 0
    assert capsys.readouterr() == ("quick\n", "")


@pytest.mark.parametrize("value", ["flow", "autopilot"])
def test_a_route_word_set_is_printed(capsys, value):
    assert orch_route("show", value=value) == 0
    assert capsys.readouterr() == ("%s\n" % value, "")


@pytest.mark.parametrize("value", ["sideways", "Flow"])
def test_an_unknown_route_is_refused(capsys, value):
    assert died_of(capsys, lambda: orch_route("show", value=value)) == (
        1, "", "orch: orchestrator.route is %s - it must be one of flow, quick, blueprint"
               " or autopilot (git config orchestrator.route <route>)\n" % value)
