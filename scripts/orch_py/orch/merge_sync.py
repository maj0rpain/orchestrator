"""The Merge sync module, a concept module with no noun: the sync of the PR at
the front of the merge queue with its base, in its issue's side checkout on
this host. It is `branch sync` run in-process, starting no session (queue_sync),
once the side checkout is found to hold that PR's branch and to record the
base GitHub gives the PR. It writes to git alone: the autopilot noun's `tick`
holds the claim, and moves the approval record, files a sync request or sets the
PR aside by what the sync came to.
"""
from __future__ import annotations

import contextlib
import enum
import io
from typing import Any, Callable, Mapping, NamedTuple, Optional, Tuple

from orch.base import CheckoutRun, LookupAdapters
from orch.branch import (SYNC_CONFLICT, SYNC_UNREACHED, PushedTips, SyncTarget, base_sync,
                         sync_target)
from orch.checkout import BoundCheckout
from orch.common import capture, err_line, stderr_write, step_reason
from orch.merge_approval import QueuedPr
from orch.side_checkout import side_checkout_for_issue, side_checkout_missing


class SyncEnd(enum.Enum):
    """How a sync ended: it pushed, it stopped on a conflict, a later tick may
    still finish it, or it was refused."""
    PUSHED = enum.auto()
    CONFLICT = enum.auto()
    RETRY = enum.auto()
    REFUSED = enum.auto()


class QueueSync(NamedTuple):
    """What the sync of a PR came to: its <end>; <why> it did not push, ""
    where it did; and the tips of its push, <pushed>, None where it made
    none."""

    end: SyncEnd
    why: str = ""
    pushed: Optional[PushedTips] = None


def _contained(call: Callable[[], Any]) -> Tuple[Any, str, int]:
    """capture's answer for <call>, its stdout dropped."""
    with contextlib.redirect_stdout(io.StringIO()):
        return capture(call)


def _reason(err: str) -> str:
    """step_reason's reason in <err>, its `orch: ` dropped, for quoting in a
    message of our own."""
    return err_line(step_reason(err))


def _mismatch(side: str, target: SyncTarget, pr: QueuedPr) -> str:
    """Why a sync of <target>, what the side checkout at <side> would sync, is
    no sync of <pr>; "" where it is one."""
    if target.branch != pr.branch:
        return "its branch is %s, but its side checkout %s is on %s" % (
            pr.branch, side, target.branch)
    if target.base != pr.base:
        return "its base on GitHub is %s, but the flow in its side checkout %s records %s" % (
            pr.base, side, target.base)
    return ""


def queue_sync(gh, git, pin, env: Mapping[str, str], pr: QueuedPr) -> QueueSync:
    """Syncs <pr> with its base in its issue's side checkout, found through
    the git adapter <git>, and pushes it. A conflict, one an earlier sync left
    pending included, leaves its merge in progress for a sync session. An
    origin not reached, and a sync with nothing to push, whose PR GitHub may
    still serve late, are for a later tick."""
    side = side_checkout_for_issue(git, str(pr.issue))
    if side is None:
        return QueueSync(SyncEnd.REFUSED, side_checkout_missing(str(pr.issue), env))
    checkout = BoundCheckout.at(git, side)
    cmd = CheckoutRun(LookupAdapters.of(gh, checkout.git, env, pin), checkout, env)
    refused = "it could not be synced with %s: " % pr.base
    target, err, code = _contained(lambda: sync_target(cmd))
    if code:
        return QueueSync(SyncEnd.REFUSED, refused + _reason(err))
    mismatch = _mismatch(side, target, pr)
    if mismatch:
        return QueueSync(SyncEnd.REFUSED, mismatch)
    synced, err, code = _contained(lambda: base_sync(cmd, target, finish=False))
    if code == SYNC_CONFLICT:
        return QueueSync(SyncEnd.CONFLICT, _reason(err))
    if code == SYNC_UNREACHED:
        return QueueSync(SyncEnd.RETRY, _reason(err))
    if code:
        return QueueSync(SyncEnd.REFUSED, refused + _reason(err))
    stderr_write(err)
    if synced.pushed is None:
        return QueueSync(SyncEnd.RETRY, "its side checkout had nothing to push, though GitHub says"
                                        " the PR lacks %s's tip" % pr.base)
    return QueueSync(SyncEnd.PUSHED, pushed=synced.pushed)
