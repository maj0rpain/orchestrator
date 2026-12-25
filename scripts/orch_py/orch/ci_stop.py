"""The CI stop module, a concept module with no noun: what the `ci` stop says
(ci_stop_detail), the failure stop on the issue of a PR of a flow at orch:done
that fails its checks although its base branch's CI does not. Sync detection,
in the autopilot noun's `tick`, makes the stop, once per head commit
(orch.issue_timeline's timeline_ci_stop_head), and the Standing module writes
it.
"""
from __future__ import annotations

from typing import Sequence

from orch.base_ci import ci_commit
from orch.ci import ci_names_block
from orch.gh import OpenPr
from orch.merge_queue import BaseCi


def ci_stop_detail(pr: OpenPr, base: BaseCi, tested_with: str, failed: Sequence[str]) -> str:
    """The detail of the `ci` stop over the open <pr>, whose counted checks
    <failed> failed: <base> is its base branch's CI, <tested_with> the commit
    of that branch it was tested with. Only a commit that has a CI to read can
    be known as that one; the commit the PR contains stands for any other.
    Raises GhFailed on a failed read."""
    if ci_commit(base.commits, tested_with) is not None:
        base_words = ("It was tested with the base commit %s, which passed its own CI."
                      % tested_with)
    elif base.runs_none:
        base_words = "It contains the base commit %s; the base branch runs no CI." % tested_with
    else:
        base_words = ("It contains the base commit %s, whose CI is not known: neither it nor"
                      " an older one among the base branch's newest commits has checks."
                      % tested_with)
    return ("PR #%d fails its checks at %s, though its base branch `%s` does not fail its own: the"
            " failure is the PR's own, or comes from combining the PR with its base. %s\n\nThe"
            " checks that failed:\n\n%s"
            % (pr.number, pr.head_oid, pr.base, base_words, ci_names_block(failed)))
