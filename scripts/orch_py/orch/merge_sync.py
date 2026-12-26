"""The Merge sync module, a concept module with no noun: the sync the tick
makes of a PR with its base, in its issue's side checkout on this host, for the
PR that has its turn alone in the merge queue and for a recovery sync alike. It is `branch
sync` run in-process, starting no session (queue_sync), once the side checkout
is found to hold that PR's branch and to record the base GitHub gives the PR. It
writes to git alone: its caller - the Merge step module (orch/merge_step.py) for
the merge queue, the autopilot noun's `tick` for a recovery sync - holds the
claim, and by what the sync came to files a sync request or stops the issue, and
for the merge queue moves the approval record.
"""
from __future__ import annotations

import enum
from typing import Mapping, NamedTuple, Optional

from orch.base import CheckoutRun, LookupAdapters
from orch.branch import (SYNC_CONFLICT, SYNC_UNREACHED, PushedTips, SyncTarget, base_sync,
                         sync_target)
from orch.checkout import BoundCheckout
from orch.common import capture_quiet, err_line, stderr_write, step_reason
from orch.markdown import code_span
from orch.side_checkout import side_checkout_for_issue, side_checkout_missing


class SyncEnd(enum.Enum):
    """How a sync ended: it pushed, it stopped on a conflict, a later tick may
    still finish it, or it was refused."""
    PUSHED = enum.auto()
    CONFLICT = enum.auto()
    RETRY = enum.auto()
    REFUSED = enum.auto()


class SyncPr(NamedTuple):
    """The PR a sync is for: its <issue>, its head <branch> and its <base>
    branch."""

    issue: str
    branch: str
    base: str


class QueueSync(NamedTuple):
    """What the sync of a PR came to: its <end>; <why> it did not push, ""
    where it did, for a comment, so what others chose or a step said stands in it
    as code spans; and the <tips> of its push, None where it made none."""

    end: SyncEnd
    why: str = ""
    tips: Optional[PushedTips] = None


def _reason(err: str) -> str:
    """step_reason's reason in <err>, its `orch: ` dropped, whole as one code span,
    for quoting in a comment of our own."""
    return code_span(err_line(step_reason(err)))


def _mismatch(side: str, target: SyncTarget, pr: SyncPr) -> str:
    """Why a sync of <target>, what the side checkout at <side> would sync, is
    no sync of <pr>, each name in it a code span; "" where it is one."""
    if target.branch != pr.branch:
        return "its branch is %s, but its side checkout %s is on %s" % (
            code_span(pr.branch), code_span(side), code_span(target.branch))
    if target.base != pr.base:
        return "its base on GitHub is %s, but the flow in its side checkout %s records %s" % (
            code_span(pr.base), code_span(side), code_span(target.base))
    return ""


def queue_sync(gh, git, pin, env: Mapping[str, str], pr: SyncPr) -> QueueSync:
    """Syncs <pr> with its base in its issue's side checkout, found through
    the git adapter <git>, and pushes it. A conflict, one an earlier sync left
    pending included, leaves its merge in progress for a sync session. An
    origin not reached, and a sync with nothing to push, whose PR GitHub may
    still serve late, are for a later tick."""
    side = side_checkout_for_issue(git, pr.issue)
    if side is None:
        return QueueSync(SyncEnd.REFUSED, side_checkout_missing(pr.issue, env))
    checkout = BoundCheckout.at(git, side)
    cmd = CheckoutRun(LookupAdapters.of(gh, checkout.git, env, pin), checkout, env)
    refused = "it could not be synced with %s: " % code_span(pr.base)
    target, err, code = capture_quiet(lambda: sync_target(cmd))
    if code:
        return QueueSync(SyncEnd.REFUSED, refused + _reason(err))
    mismatch = _mismatch(side, target, pr)
    if mismatch:
        return QueueSync(SyncEnd.REFUSED, mismatch)
    synced, err, code = capture_quiet(lambda: base_sync(cmd, target, finish=False))
    if code == SYNC_CONFLICT:
        return QueueSync(SyncEnd.CONFLICT, _reason(err))
    if code == SYNC_UNREACHED:
        return QueueSync(SyncEnd.RETRY, _reason(err))
    if code:
        return QueueSync(SyncEnd.REFUSED, refused + _reason(err))
    stderr_write(err)
    if synced.tips is None:
        return QueueSync(SyncEnd.RETRY, "its side checkout had nothing to push, though GitHub says"
                                        " the PR lacks %s's tip" % code_span(pr.base))
    return QueueSync(SyncEnd.PUSHED, tips=synced.tips)
