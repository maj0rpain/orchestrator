"""The autopilot reset record of a GitHub API rate limit given up on: in an
autopilot process the gh adapter's limit handling writes the GitHub limit
pause under the main checkout, replacing an earlier or unreadable reset
recorded, and in a session the wrapper's hit file too, each failed write
joined onto the one limit line after " - ". Met through the gh fake on its
store, the main checkout a FakeGit's, and the clock handed in."""
from __future__ import annotations

import pytest

from orch.gh import GhFailed
from orch.gh_fake import FakeGh
from orch.git_fake import FakeGit
from orch.repo import RepoPin

from conftest import GITHUB_LIMIT_LINE, NOW, pause_of


def limited_gh(seed, main, env, reset=NOW + 1800, unreadable=False):
    """The gh fake on <seed>'s store under a primary limit whose core pool
    resets at <reset>, issue #5 open, in <env>, its main checkout <main> - or
    one that cannot be read."""
    seed.issue(5, "open")
    seed.ratelimit()
    seed.quota("core", 0, 5000, int(reset))
    git = FakeGit({"origin": "https://github.com/fork/widgets.git"})
    if not unreadable:
        git.seed("main_checkout", answer=str(main))
    return FakeGh(seed.store, env, pin=RepoPin(env, git), sleep=lambda _: None, now=lambda: NOW)


def limited(seed, main, env, **kwargs):
    """The stderr issue #5's body read fails with, through limited_gh."""
    with pytest.raises(GhFailed) as failed:
        limited_gh(seed, main, env, **kwargs).issue_body(5)
    return failed.value.stderr


@pytest.mark.parametrize("text", ["2027-01-15T08:10:00Z\n", "soon\n"],
                         ids=["earlier", "unreadable"])
def test_an_earlier_or_unreadable_reset_recorded_is_replaced(seed, main, text):
    pause_of(main).parent.mkdir(parents=True)
    pause_of(main).write_text(text)

    limited(seed, main, {"ORCH_AUTOPILOT_RUN": "1"})

    assert pause_of(main).read_bytes() == b"2027-01-15T08:30:00Z\n"


def test_a_failed_pause_write_is_joined_onto_the_limit_line(seed, main):
    pause_of(main).mkdir(parents=True)

    stderr = limited(seed, main, {"ORCH_AUTOPILOT": "1"})

    assert stderr == (GITHUB_LIMIT_LINE % "2027-01-15T08:30:00Z"
                      + " - could not write the GitHub limit pause under %s\n" % main)


def test_an_unreadable_main_checkout_is_joined_onto_the_limit_line(seed, main):
    stderr = limited(seed, main, {"ORCH_AUTOPILOT_TICK": "1"}, unreadable=True)

    assert stderr == (GITHUB_LIMIT_LINE % "2027-01-15T08:30:00Z" + " - could not write the GitHub limit"
                      " pause: the main checkout is unreadable\n")


def test_both_failed_writes_are_joined_in_order(seed, main, tmp_path):
    hit = tmp_path / "5.hit"
    hit.mkdir()
    pause_of(main).mkdir(parents=True)

    stderr = limited(seed, main, {"ORCH_AUTOPILOT": "1", "ORCH_AUTOPILOT_HIT_FILE": str(hit)})

    assert stderr == (GITHUB_LIMIT_LINE % "2027-01-15T08:30:00Z"
                      + " - could not write the GitHub limit pause under %s;" % main
                      + " could not write the GitHub limit hit file %s\n" % hit)
