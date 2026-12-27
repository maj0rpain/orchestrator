"""The Merge settle module, a concept module with no noun: how long the merge
queue leaves a base branch to settle after a merge into it, so that the next PR
is synced with, or the next batch built on, the release commit an Action may
push after the merge, and its CI run is not wasted.

The Merge step module (orch/merge_step.py) records each merge it makes
(settle_start), and asks whether the base has settled (base_settled) before a
sync and, for the Batch step module (orch/batch_step.py), before a batch;
`autopilot tick --queue` asks it of each base the look record
(orch/queue_look.py) says has yet to settle. The settle file of each base branch, a
record of the Clone record module (orch/clone_record.py) in the folder merge-settle,
holds the epoch of the last merge into it and the merge commit, in a text format of
its own. While it holds nothing, the base is not waited for: a PR synced too early
only needs a second sync.
"""
from __future__ import annotations

import re
from typing import NamedTuple, Optional

from orch.base_ci import base_tip
from orch.clone_record import CloneRecord, epoch_in
from orch.common import warn
from orch.gh import GhFailed, gh_reason

# The longest a base branch is given to settle after a merge, in seconds.
SETTLE_MAX = 30
# A settle file's text; the commit is missing where GitHub did not name it.
SETTLE_TEXT = re.compile(r"(?P<at>[0-9]+) (?P<commit>[0-9a-f]*)")


class LastMerge(NamedTuple):
    """The last merge into a base branch: the epoch it was made <at>, and its
    <commit>, "" where GitHub did not name it."""

    at: int
    commit: str


def _settle_file(main: str, base: str) -> CloneRecord:
    """The settle file of the branch <base> under the main checkout <main>."""
    return CloneRecord(main, "settle file", base, folder="merge-settle")


def settle_start(main: str, base: str, merge: LastMerge) -> None:
    """Records <merge>, just made into the branch <base>. A record that cannot
    be written is warned of, and the base is then not waited for."""
    _settle_file(main, base).write(
        "%d %s\n" % merge,
        "the next PR may be synced with %s before a release commit lands on it" % base)


def last_merge(main: str, base: str, at: int) -> Optional[LastMerge]:
    """The last merge into the branch <base>, by its settle file as read at the epoch
    <at>; None where that holds none."""
    recorded = SETTLE_TEXT.fullmatch(_settle_file(main, base).text())
    if recorded is None:
        return None
    merged_at = epoch_in(recorded.group("at"), at)
    return None if merged_at is None else LastMerge(merged_at, recorded.group("commit"))


def base_settled(git, main: str, base: str, at: int) -> bool:
    """Whether the branch <base> has settled, at the epoch <at>, since the last
    merge into it: SETTLE_MAX seconds have passed, or its tip, fetched now
    through <git>, contains the merge commit and is not that commit. A failed
    fetch is warned of and counts as not settled."""
    merge = last_merge(main, base, at)
    if merge is None or at >= merge.at + SETTLE_MAX:
        return True
    if not merge.commit:
        return False
    try:
        tip = base_tip(git, base)
    except GhFailed as failed:
        warn("could not tell whether %s has settled since the last merge: %s - the next step"
             " tries again" % (base, gh_reason(failed.stderr)))
        return False
    return tip != merge.commit and git.is_ancestor(merge.commit, tip)
