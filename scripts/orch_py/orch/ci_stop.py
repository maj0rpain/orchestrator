"""The CI stop module, a concept module with no noun: what the `ci` stop says
(ci_stop_detail), the failure stop on the issue of a PR of a flow at orch:done
that fails its checks although its base branch's CI does not, or that is the fix
of that branch's breakage (fix_ci_stop_detail). Sync detection,
in the autopilot noun's `tick`, makes the stop, once per head commit
(orch.issue_timeline's timeline_ci_stop_head), and the Standing module writes
it.
"""
from __future__ import annotations

from typing import Sequence

from orch.base_ci import ci_commit
from orch.ci import ci_names_block
from orch.gh import OpenPr
from orch.markdown import code_span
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
    return ("PR #%d fails its checks at %s, though its base branch %s does not fail its own: the"
            " failure is the PR's own, or comes from combining the PR with its base. %s\n\nThe"
            " checks that failed:\n\n%s"
            % (pr.number, pr.head_oid, code_span(pr.base), base_words, ci_names_block(failed)))


def fix_ci_stop_detail(pr: OpenPr, failed: Sequence[str]) -> str:
    """The detail of the `ci` stop over the open <pr>, the fix of its base
    branch's breakage, whose counted checks <failed> failed."""
    return ("PR #%d fails its checks at %s. It is the fix for the breakage of its base branch"
            " %s, so the CI of that branch was left out of account: the checks named here either"
            " are not repaired yet or fail because of the PR itself.\n\nThe checks that failed:"
            "\n\n%s" % (pr.number, pr.head_oid, code_span(pr.base), ci_names_block(failed)))
