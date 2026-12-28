"""The Blockers module: the issues an issue is blocked by on GitHub. It owns
which of them hold the issue back (open_blockers), how a printed line names them
(reference, open_references), the read of the Repo's own (own_blockers), the
walk that finds a loop of issues waiting for each other (waiting_loop), and how
a command's arguments name blockers: the `<n> --by N,N,...` grammar of `issue`
and `ticket`'s `block` and `unblock` (blocker_usage, blocker_args,
blockers_named), and under it the rule for a flag that takes a value
(flag_value_once) and the one parser of a comma list of issue numbers
(issue_number_list). The issue, ticket, breakdown, autopilot, Standing and
Status file modules read it; the gh adapter owns the reads themselves.
"""
from __future__ import annotations

from collections import deque
from typing import List, Mapping, Optional, Sequence, Tuple, TypeVar, Union

from orch.common import die, plain_number
from orch.gh import ClosingPr, IssueBlocker, ListedBlocker, gh_or_die

# A blocker as either read answers it.
AnyBlocker = TypeVar("AnyBlocker", IssueBlocker, ListedBlocker)


def reference(named: Union[ListedBlocker, IssueBlocker, ClosingPr]) -> str:
    """The blocker or closing PR <named> as a blocker's line names it:
    #<number>, or the <owner>/<name>#<number> of one of another repository."""
    return named.foreign or "#%d" % named.number


def open_blockers(blockers: Sequence[AnyBlocker]) -> List[AnyBlocker]:
    """The open ones of <blockers>, foreign ones included, in their order: the
    ones that hold an issue back."""
    return [blocker for blocker in blockers if blocker.state == "open"]


def open_references(blockers: Sequence[AnyBlocker]) -> str:
    """The open ones of <blockers> as a line names them, joined with commas;
    "" where none is open."""
    return ",".join(reference(blocker) for blocker in open_blockers(blockers))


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


def issue_number_list(flag: str, text: str) -> List[int]:
    """The one parser of a comma list of issue numbers: sorted and
    de-duplicated. Dies naming <flag> and the whole list on any entry that is
    not a plain issue number, an empty one included."""
    entries = text.split(",")
    if not all(plain_number(entry) for entry in entries):
        die("%s must be plain issue numbers, got: %s" % (flag, text))
    return sorted({int(entry) for entry in entries})


def flag_value_once(usage: str, given: bool, left: int) -> None:
    """The rule for a flag that takes a value, shared by `ticket publish
    --blocked-by` and the --by of blocker_args: dies with <usage> unless
    this is the flag's first appearance (<given> False) and a value follows
    it (<left>, the arguments left from the flag on, at least 2)."""
    if left < 2 or given:
        die(usage)


def blocker_usage(noun: str, verb: str) -> str:
    """The usage line of `<noun> <verb> <n> --by N,N,...`, <noun> ticket or
    issue."""
    return "usage: orch.sh %s %s <n> --by N,N,..." % (noun, verb)


def blocker_args(noun: str, verb: str, args: List[str]) -> Tuple[str, str]:
    """`<noun> <verb> <n> --by N,N,...`'s target and --by list, the flag
    anywhere among them: dies with blocker_usage's line on a missing target or
    --by, a second of either, a --by with no value, or any other flag."""
    usage = blocker_usage(noun, verb)
    n = ""
    by: Optional[str] = None
    rest = list(args)
    while rest:
        if rest[0] == "--by":
            flag_value_once(usage, by is not None, len(rest))
            by, rest = rest[1], rest[2:]
            continue
        if rest[0].startswith("-") or n:
            die(usage)
        n, rest = rest[0], rest[1:]
    if not n or by is None:
        die(usage)
    return n, by


def blockers_named(by_text: str) -> List[int]:
    """The issues a --by list names, as issue_number_list reads them; an
    empty list is refused."""
    if not by_text:
        die("--by must be plain issue numbers, got nothing")
    return issue_number_list("--by", by_text)
