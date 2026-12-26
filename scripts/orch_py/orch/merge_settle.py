"""The Merge settle module, a concept module with no noun: how long the merge
queue leaves a base branch to settle after a merge into it, so that the next PR
is synced with, or the next batch built on, the release commit an Action may
push after the merge, and its CI run is not wasted.

The Merge step module (orch/merge_step.py) records each merge it makes
(settle_start), and asks whether the base has settled (base_settled) before a
sync and, for the Batch step module (orch/batch_step.py), before a batch;
`autopilot tick --queue` asks it of each base the look record
(orch/queue_look.py) says has yet to settle. The last merge into each base
branch is kept in a settle file of this clone, <autopilot
dir>/merge-settle/<base, percent-encoded>, holding its epoch seconds and the
merge commit. A file that is lost, does not read as such a
record or is dated in the future means no wait: a PR synced too early only needs
a second sync.
"""
from __future__ import annotations

import re
from typing import NamedTuple, Optional
from urllib.parse import quote

from orch.autopilot_session import autopilot_dir
from orch.base_ci import base_tip
from orch.common import file_write_atomic, read_text, warn
from orch.gh import GhFailed, gh_reason

# The longest a base branch is given to settle after a merge, in seconds.
SETTLE_MAX = 30
# A settle file's text; the commit is missing where GitHub did not name it. Twelve
# digits at most: a longer number is no epoch, and int may refuse it.
SETTLE_TEXT = re.compile(r"(?P<at>[0-9]{1,12}) (?P<commit>[0-9a-f]*)")


class LastMerge(NamedTuple):
    """The last merge into a base branch: the epoch it was made <at>, and its
    <commit>, "" where GitHub did not name it."""

    at: int
    commit: str


def settle_path(main: str, base: str) -> str:
    """The settle file of the branch <base> under the main checkout <main>."""
    return "%s/merge-settle/%s" % (autopilot_dir(main), quote(base, safe=""))


def settle_start(main: str, base: str, merge: LastMerge) -> None:
    """Records <merge>, just made into the branch <base>. A record that cannot
    be written is warned of, and the base is then not waited for."""
    path = settle_path(main, base)
    if not file_write_atomic(path, "%d %s\n" % merge):
        warn("could not write the settle file %s: the next PR may be synced with %s before a"
             " release commit lands on it" % (path, base))


def last_merge(main: str, base: str) -> Optional[LastMerge]:
    """The last merge recorded into the branch <base>, None where no record of
    one can be read."""
    recorded = SETTLE_TEXT.fullmatch(read_text(settle_path(main, base)) or "")
    if recorded is None:
        return None
    return LastMerge(int(recorded.group("at")), recorded.group("commit"))


def base_settled(git, main: str, base: str, at: int) -> bool:
    """Whether the branch <base> has settled, at the epoch <at>, since the last
    merge into it: SETTLE_MAX seconds have passed, or its tip, fetched now
    through <git>, contains the merge commit and is not that commit. A failed
    fetch is warned of and counts as not settled."""
    merge = last_merge(main, base)
    if merge is None or not merge.at <= at < merge.at + SETTLE_MAX:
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
