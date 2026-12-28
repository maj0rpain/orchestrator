"""BaseCommits of orch/base_ci.py, called directly over the counting gh fake: the
misuse no command can reach. What its callers make of a base's CI is tested
through them, in test_review_base_ci.py and test_autopilot_base_ci.py."""
from __future__ import annotations

import pytest

from orch.base_ci import BaseCommits
from orch.gh_fake import SeededCheck
from test_autopilot_base_ci import CountingGh

TIP, OLDER, OUTSIDE = "1" * 40, "2" * 40, "3" * 40


def test_the_checks_of_a_commit_outside_the_base_s_are_refused_before_any_read(seed):
    seed.commit_checks(OUTSIDE, SeededCheck("fail", "suite"))
    gh = CountingGh(seed.store, {}, sleep=lambda _: None)

    with pytest.raises(ValueError) as raised:
        BaseCommits(gh, [TIP, OLDER]).checks(OUTSIDE)

    assert str(raised.value) == "not one of these base commits: " + OUTSIDE
    assert (gh.readings, gh.commits_read) == ([], [])
