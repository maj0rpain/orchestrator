"""The breakdown concept's module: the breakdown noun (ADR-0067), a spec's
approved ticket breakdown kept as a save point so a spec phase that died
mid-publish finishes it on restart. The save point - its layout, its numbers
file's rules, the state it says and its removal - lives in
orch/breakdown_save_point.py, which this module reads and writes it through.

The draft has one block per ticket, in draft order:

    @@ ticket <k> <title>
    @@ blocked-by <k>,<k>,...      (optional; blockers by draft position)
    <body>
    @@ end

It is parsed in memory by a copy of the awk parser the bash noun had, gone
since the noun's cutover, with its messages and line numbers. Positions are
text, in their canonical form (canonical_number) from the moment they are
read, so 01 and 1 are one position in `@@ ticket` and `@@ blocked-by` alike,
as they are in the save point's numbers file.

Every verb keeps the bash noun's arguments, usage lines, stdout, `orch:`
messages and exit codes: publish dies with 1, state with 2, an unknown op with
1. Nine departures stand. One is those canonical positions, and the parent
number read the same way: where bash kept them as written, a draft
with `@@ blocked-by 01` against `@@ ticket 1` now publishes, one with `@@ ticket 1` and
`@@ ticket 01` dies as a position that appears twice, and a resume finds a
numbers record `01 <n> created` for position 1 and prints <n> once. Another
is a numbers file or draft file that exists but cannot be read. Publish dies
`could not read <path>` before the GitHub write the read would have decided,
and before the published marker, and state, which reads the numbers file behind
a published marker, dies with the same message, exit 2, before it prints a
word. Bash's publish read an unreadable numbers file as empty as it decided
each write, and refused an unreadable draft, given or saved, as malformed, with
awk's error; a draft gone between its existence check and its read is refused
as an unreadable one is, as it was in bash. The draft's parts are held in
memory, so bash's death over a temp directory for them is gone. The third is
the word state prints for a breakdown that exists, with or without a save
point: its kind, sub-issues or collapsed, where bash printed its one word,
complete, for either. The fourth is the published marker, which bash trusted
with no GitHub read: published_breakdown checks it for both verbs, so behind
one state prints the kind or stale, and publish refuses a stale save point,
else prints its numbers and reads no draft, where bash went through its draft
again. The fifth is the link (ticket_link). A ticket publish has just created got its final body, its
`## Blocked by` section included, at the create: it is linked and given its
edges with nothing read first, and its body is neither read nor edited. One
resumed from its created record has the parent's sub-issue listing, and its
blockers when it is to have any, read before any write. Bash, for every ticket,
read the listing before the link and, when it was to have any, the blockers
after it, and read and rewrote the body once the links verified, through a temp
file whose failure was a death of its own; any of those calls failing ended
publish with `the link failed`, where a fresh ticket now makes none of them,
only the read-back that verifies its links, as bash did. The sixth is an issue
of another repository, whose bare number bash took as one of this repo's: such a
sub-issue is left out of the listing with a warning, so state does not count it
as a breakdown and no published number is found through it; and such a blocker
is refused by name wherever publish reads a ticket's blockers, before a resumed
ticket's link or in the read-back after it, publish ending with `the link
failed`. The seventh is the code fence: a line that opens with an inline span in
three backticks opens none, so a `## Ticket` heading or a `## Blocked by`
section below it is found, where bash read all below it as fenced; and a body
whose last fence never closes has it closed before a `## Blocked by` section is
appended, where bash appended the section inside the fence. The eighth is a Repo
that does not resolve, met by publish at its first unlinked ticket: it dies with
the remedy alone, where bash printed the failed gh call and the draft ticket's
failed create or link above it. The ninth is the clone's git exclude lines,
which bash's publish never added: publish adds those missing once the draft is
parsed and ordered, before it writes anything of its own, on a resume too, and
dies where it cannot. What a gh failure's reason says apart from bash,
orch/gh.py names.
"""
from __future__ import annotations

import re
from typing import Callable, Dict, List, NamedTuple, NoReturn, Tuple, TypeVar

from orch.blockers import issue_number_list
from orch.breakdown_save_point import BreakdownSavePoint, SavePointState
from orch.common import (AT_LINE_ESCAPE_HINT, canonical_number, die, file_or_die, is_at_line,
                         lines_of, lines_print, plain_number, without_cr)
from orch.gh import adapter_of
from orch.git_helpers import exclude_orch_dirs
from orch.repo import REPO_REMEDY, RepoPin
from orch.ticket import (PARENT_NOT_PLAIN, blockers_set, ticket_breakdown, ticket_create,
                         ticket_exists, ticket_link)
from orch.triage_labels import TriageLabels

TYPE_CHECKING = False
if TYPE_CHECKING:
    from orch.cli import RunContext

# The verbs, in the unknown-op message's order.
OPS = "publish|state"

# The word for a published breakdown the issue no longer has whole.
STALE = "stale"
STALE_REFUSAL = ("#%s's breakdown save point records a published breakdown the issue no longer"
                 " has - run orch.sh ticket retire %s to finish its retire, then break the"
                 " issue down again")

MALFORMED = "the breakdown draft is malformed: "


class DraftTicket(NamedTuple):
    """One block of a draft: its position in canonical form, its title as
    written, its `@@ blocked-by` list as written ("" for none), and its body, each line
    ending in a newline."""

    position: str
    title: str
    blocked_by: str
    body: str


def _malformed(number: int, message: str) -> NoReturn:
    die("%sline %d: %s" % (MALFORMED, number, message))


def breakdown_parse(text: str) -> List[DraftTicket]:
    """The draft's blocks, in draft order. Each line has one trailing CR
    dropped. Inside a block, a line of one or more backslashes then @@ loses
    one backslash and is a body line; `@@ blocked-by` counts only as a
    block's first line after its `@@ ticket`; `@@ end`, trailing blanks
    allowed, closes it; any other `@@ ` or bare `@@` line is a stray grammar
    line. Outside a block only blank lines may stand. Dies on a malformed
    draft, naming the line as the bash noun's awk parser did before the
    cutover."""
    tickets: List[DraftTicket] = []
    seen = set()
    in_block = first = False
    k = title = blocked = ""
    body: List[str] = []
    for number, line in enumerate(lines_of(text), 1):
        line = without_cr(line)
        if in_block and re.match(r"\\+@@", line):
            body.append(line[1:])
            first = False
        elif line.startswith("@@ ticket "):
            if in_block:
                _malformed(number, "@@ ticket inside an unfinished block" + AT_LINE_ESCAPE_HINT)
            rest = line[len("@@ ticket "):]
            k = rest.split(" ", 1)[0]
            title = rest[len(k):].lstrip(" ")
            if not plain_number(k):
                _malformed(number, "ticket position is not a plain number: " + k)
            k = canonical_number(k)
            if title == "":
                _malformed(number, "ticket %s has no title" % k)
            if k in seen:
                _malformed(number, "ticket %s appears twice" % k)
            seen.add(k)
            in_block = first = True
            blocked = ""
            body = []
        elif in_block and first and line.startswith("@@ blocked-by "):
            blocked = line[len("@@ blocked-by "):]
            first = False
        elif in_block and re.fullmatch(r"@@ end[ \t]*", line):
            tickets.append(DraftTicket(k, title, blocked, "".join(b + "\n" for b in body)))
            in_block = False
        elif in_block and is_at_line(line):
            _malformed(number, "stray grammar line inside ticket %s: %s%s"
                       % (k, line, AT_LINE_ESCAPE_HINT))
        elif in_block:
            body.append(line)
            first = False
        elif not re.fullmatch(r"[ \t]*", line):
            _malformed(number, "text outside a ticket block")
    if in_block:
        die("%sticket %s has no @@ end" % (MALFORMED, k))
    if not tickets:
        die(MALFORMED + "no ticket blocks")
    return tickets


def _blocker_positions(ticket: DraftTicket) -> List[str]:
    """The ticket's blockers by position, each in canonical form: checked by
    the issue-number-list reader, whose sorted, de-duplicated numbers, back
    as text, are those forms. An empty list is no blockers."""
    if ticket.blocked_by == "":
        return []
    numbers = issue_number_list("ticket-%s blocked-by" % ticket.position, ticket.blocked_by)
    return [str(number) for number in numbers]


def breakdown_order(tickets: List[DraftTicket]) -> Tuple[List[str], Dict[str, List[str]]]:
    """The positions in publishing order - draft order, each ticket after
    its blockers - and each position's blockers. Dies, before ordering, on
    a ticket blocked by itself or by a position that is no ticket of the
    draft, checked in draft order; then on a cycle."""
    positions = [ticket.position for ticket in tickets]
    blockers: Dict[str, List[str]] = {}
    for ticket in tickets:
        k = ticket.position
        blockers[k] = _blocker_positions(ticket)
        for b in blockers[k]:
            if b == k:
                die("ticket %s is blocked by itself" % k)
            if b not in positions:
                die("ticket %s is blocked by %s, which is no ticket of the draft" % (k, b))
    order: List[str] = []
    pending = positions
    while pending:
        rest = []
        for k in pending:
            if all(b in order for b in blockers[k]):
                order.append(k)
            else:
                rest.append(k)
        if len(rest) == len(pending):
            die("the breakdown draft's blocked-by edges form a cycle")
        pending = rest
    return order, blockers


_T = TypeVar("_T")


def _or_die_naming(message: str, call: Callable[[], _T]) -> _T:
    """<call>'s answer; when it dies, its own message stands and publish dies
    with 1 after it, saying <message>, which names the draft ticket."""
    try:
        return call()
    except SystemExit:
        die(message)


def publish(args: List[str], gh_of, root: str, git) -> int:
    """`breakdown publish <parent> <draft-file>`: every ticket of the draft
    created, linked as a sub-issue of <parent> with its blocking edges, and
    verified, in publishing order; then the published marker, and the
    numbers printed in the order the numbers file first records them
    (BreakdownSavePoint.first_numbers). A saved draft wins over the one
    given; with none, the given draft is parsed and ordered before it is
    saved, so a malformed or cyclic draft saves nothing. Before the first
    write, on a resume too, the plugin's git exclude lines are added through
    the git adapter <git> (exclude_orch_dirs), as no init may have run in the
    clone; a later failure leaves them there. A save point already
    published when the run starts reads neither draft and writes nothing: its
    numbers are printed, or it is refused when published_breakdown finds it
    stale. Every failure dies with 1."""
    if len(args) != 2:
        die("usage: orch.sh breakdown publish <parent> <draft-file>")
    parent, draft = args
    if not plain_number(parent):
        die(PARENT_NOT_PLAIN + parent)
    parent = canonical_number(parent)
    save_point = BreakdownSavePoint(root, parent)
    if save_point.state() is SavePointState.PUBLISHED:
        word, numbers = published_breakdown(gh_of(), save_point, 1)
        if word == STALE:
            die(STALE_REFUSAL % (parent, parent))
        lines_print(numbers)
        return 0
    text = save_point.draft()
    unsaved = text is None
    if unsaved:
        text = file_or_die("draft", draft)
    tickets = {ticket.position: ticket for ticket in breakdown_parse(text)}
    order, blockers = breakdown_order(list(tickets.values()))
    exclude_orch_dirs(git)
    if unsaved:
        save_point.save_draft(text)
    labels = TriageLabels(lambda: root)
    gh = None
    for k in order:
        n, status = save_point.number(k)
        if status == "linked":
            continue
        want = blockers_set(save_point.number(b)[0] for b in blockers[k])
        if gh is None:
            # The first GitHub call: a Repo that does not resolve dies here,
            # with the draft saved and nothing created, as every adapter
            # call it could not pin would.
            gh = gh_of()
            if not gh.pin():
                die(REPO_REMEDY)
        fresh = not n
        if fresh:
            ticket = tickets[k]
            n = str(_or_die_naming(
                "ticket %s of the draft: the create failed" % k,
                lambda: ticket_create(gh, labels, ticket.title, ticket.body, want)))
            # Recorded before the link, so a rerun can tell "created,
            # unlinked" from "not created". A failed write dies here.
            save_point.record(k, n, "created")
        # A ticket created just now holds no link yet: link it and add every
        # edge with nothing read first. One resumed from its created record
        # may hold some from a run that died: link only what is not yet
        # linked and add only the edges it lacks. Both are read back.
        _or_die_naming("ticket %s of the draft (#%s): the link failed" % (k, n),
                       lambda: ticket_link(gh, parent, n, want, fresh=fresh))
        save_point.record(k, n, "linked")
    # Read before the marker, so a read that dies leaves no marker for a run
    # that failed.
    first_numbers = save_point.first_numbers()
    save_point.mark_published()
    lines_print(first_numbers)
    return 0


def published_breakdown(gh, save_point: BreakdownSavePoint,
                        code: int) -> Tuple[str, List[str]]:
    """What the published breakdown <save_point> records is on GitHub now, and
    the numbers it records (BreakdownSavePoint.first_numbers). STALE when the
    issue has no breakdown, or when a recorded number is not in its sub-issue
    listing; else the breakdown's kind, "sub-issues" or "collapsed". One read
    of the breakdown (ticket_breakdown) answers both. A numbers file or a
    GitHub it cannot read, or a Repo that does not resolve, dies with <code>."""
    numbers = save_point.first_numbers(code)
    kind, listing = ticket_breakdown(gh, save_point.parent, code)
    linked = {str(row.number) for row in listing}
    if kind is None or not linked.issuperset(numbers):
        return STALE, numbers
    return kind, numbers


def state(args: List[str], gh_of, root: str) -> int:
    """`breakdown state <parent>`: sub-issues, collapsed, partial, stale or
    none. A saved draft with no published marker is partial from the save
    point alone, reading nothing from GitHub. Behind a marker
    published_breakdown answers; with no save point, `ticket exists`'s kind,
    or none. Misuse, a failed read and a Repo that does not resolve exit 2,
    never read as a word."""
    if len(args) != 1:
        die("usage: orch.sh breakdown state <parent>", 2)
    parent = args[0]
    if not plain_number(parent):
        die(PARENT_NOT_PLAIN + parent, 2)
    parent = canonical_number(parent)
    save_point = BreakdownSavePoint(root, parent)
    said = save_point.state()
    if said is SavePointState.PUBLISHED:
        word, _ = published_breakdown(gh_of(), save_point, 2)
    elif said is SavePointState.PARTIAL:
        word = said.value
    else:
        word = ticket_exists(gh_of(), parent) or "none"
    print(word)
    return 0


def run(argv: List[str], context: RunContext, gh=None, pin=None) -> int:
    """`orch.sh breakdown <op> ...` in the run's context <context>: the real
    gh adapter and repo pin unless a test hands in others."""
    root, env = context.root, context.env
    # The Repo of the checkout, resolved once and memoised, for every gh call
    # the op makes.
    pin = RepoPin(env, context.git) if pin is None else pin
    op = argv[0] if argv else ""
    if op not in OPS.split("|"):
        die("unknown breakdown op: %s (want %s)" % (op or "<none>", OPS))

    # The gh adapter, made at the first GitHub call: a partial state makes
    # none.
    gh_of = adapter_of(gh, env, pin=pin)
    if op == "publish":
        return publish(argv[1:], gh_of, root, context.git)
    return state(argv[1:], gh_of, root)
