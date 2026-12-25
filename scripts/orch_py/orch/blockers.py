"""The Blockers module: the issues an issue is blocked by on GitHub. It owns
which of them hold the issue back (open_blockers), how a printed line names them
(reference, open_references), the read of the Repo's own (own_blockers) and the
walk that finds a loop of issues waiting for each other (waiting_loop). The
issue, autopilot, Standing and Status file modules read it; the gh adapter owns
the reads themselves.
"""
from __future__ import annotations

from collections import deque
from typing import List, Mapping, Optional, Sequence, TypeVar

from orch.gh import IssueBlocker, ListedBlocker, gh_or_die

# A blocker as either read answers it.
AnyBlocker = TypeVar("AnyBlocker", IssueBlocker, ListedBlocker)


def reference(number: int, foreign: Optional[str]) -> str:
    """An issue or PR as a blocker's line names it: #<number>, or <foreign>,
    the <owner>/<name>#<number> of one of another repository."""
    return foreign or "#%d" % number


def open_blockers(blockers: Sequence[AnyBlocker]) -> List[AnyBlocker]:
    """The open ones of <blockers>, foreign ones included, in their order: the
    ones that hold an issue back."""
    return [blocker for blocker in blockers if blocker.state == "open"]


def open_references(blockers: Sequence[AnyBlocker]) -> str:
    """The open ones of <blockers> as a line names them, joined with commas;
    "" where none is open."""
    return ",".join(reference(blocker.number, blocker.foreign)
                    for blocker in open_blockers(blockers))


def own_blockers(gh, n: int) -> List[IssueBlocker]:
    """Issue #n's blockers in the Repo, one of another repository left out;
    a failed read raises GhFailed."""
    return [blocker for blocker in gh.issue_blockers(n) if blocker.foreign is None]


def waiting_loop(gh, n: int, blockers: Sequence[int]) -> Optional[str]:
    """The shortest loop of issues waiting for each other that #n is in when
    it waits for the open issues <blockers> of the Repo, as `#6 waits for #7,
    which waits for #6`; None where there is none. It reads the blockers of
    each issue it reaches once, never #n's, and follows only an open blocker
    of the Repo."""
    waited_on_by = {blocker: n for blocker in blockers}
    unread = deque(blockers)
    while unread:
        issue = unread.popleft()
        rows = gh_or_die("read the blockers of issue #%d" % issue, own_blockers, gh, issue)
        for blocker in [row.number for row in open_blockers(rows)]:
            if blocker == n:
                return _loop_text(n, issue, waited_on_by)
            if blocker not in waited_on_by:
                waited_on_by[blocker] = issue
                unread.append(blocker)
    return None


def _loop_text(n: int, last: int, waited_on_by: Mapping[int, int]) -> str:
    """waiting_loop's answer for the loop that <last> closes by waiting for
    #n, <waited_on_by> naming the issue each other one was reached from."""
    chain = [n]
    issue = last
    while issue != n:
        chain.append(issue)
        issue = waited_on_by[issue]
    chain.append(n)
    first, *rest = reversed(chain)
    return "#%d waits for %s" % (first, ", which waits for ".join("#%d" % i for i in rest))
