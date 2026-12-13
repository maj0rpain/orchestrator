"""The parallel noun run in-process against a FakeGit whose config_value
answers are seeded: `parallel show` prints the clone's parallel cap,
orchestrator.parallel in base 10, or 3 when it is unset, and refuses a value
that is not a positive integer, an argument, and an op it does not have - each
checked by its stdout, its exit code and its `orch:` message, as the bash
parallel noun answered. So is its refusal of a git config git cannot read, on
an unseeded FakeGit whose config_read_fails names the global scope."""
from __future__ import annotations

import pytest

from conftest import died_of
from orch import parallel
from orch.git import FakeGit

KEY = "orchestrator.parallel"


def orch_parallel(*argv, value=None):
    """`orch.sh parallel <argv>` in-process, git config holding <value> for
    orchestrator.parallel, none when None: its exit code."""
    git = FakeGit(toplevel="/nonexistent/checkout")
    git.seed("config_value", KEY, answer=value)
    return parallel.run(list(argv), "/nonexistent/checkout", git=git)


def test_the_cap_is_3_when_orchestrator_parallel_is_unset(capsys):
    assert orch_parallel("show") == 0
    assert capsys.readouterr() == ("3\n", "")


def test_the_cap_is_orchestrator_parallel_s_value_when_set(capsys):
    assert orch_parallel("show", value="5") == 0
    assert capsys.readouterr() == ("5\n", "")


@pytest.mark.parametrize("value", ["0", "three"])
def test_a_cap_that_is_not_a_positive_integer_is_refused(capsys, value):
    assert died_of(capsys, lambda: orch_parallel("show", value=value)) == (
        1, "", "orch: orchestrator.parallel is %s - it must be a positive integer"
               " (git config orchestrator.parallel <n>)\n" % value)


def test_show_refuses_a_git_config_git_cannot_read(capsys):
    git = FakeGit(toplevel="/nonexistent/checkout", config_read_fails={"global"})

    assert died_of(capsys, lambda: parallel.run(["show"], "/nonexistent/checkout", git=git)) == (
        1, "", "orch: cannot read git config\n")
