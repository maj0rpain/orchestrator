"""The breakdown concept's module: the breakdown noun (ADR-0067), a spec's
approved ticket breakdown kept as a save point so a spec phase that died
mid-publish finishes it on restart, and where that save point lives, which the
ticket module's retire reaches too.

The save point is .orchestrator/breakdown/<parent>/: draft.md, the approved
draft; numbers, one `<k> <number> created|linked` line per ticket, the last
line for <k> winning; and published, the marker written last - the layout
the bash noun wrote, so a save point it left mid-publish is finished here. The
draft has one block per ticket, in draft order:

    @@ ticket <k> <title>
    @@ blocked-by <k>,<k>,...      (optional; blockers by draft position)
    <body>
    @@ end

It is parsed in memory by a copy of the awk parser the bash noun had, gone
since the noun's cutover, with its messages and line numbers. Positions are
text, in their canonical form (canonical_number) from the moment they are
read, so 01 and 1 are one position in `@@ ticket` and `@@ blocked-by` alike.
The save point's numbers file positions are read in canonical form too, when
they are plain numbers, so a record an older version wrote as 01 is found for
position 1; a position field that is not a plain number is kept as written and
matches no draft position.

Every verb keeps the bash noun's arguments, usage lines, stdout, exit codes
and `orch:` messages: publish dies with 1, state with 2, an unknown op with
1. One departure is those canonical positions, and the parent number read
the same way: where bash kept them as written, a draft with `@@ blocked-by 01`
against `@@ ticket 1` now publishes, one with `@@ ticket 1` and
`@@ ticket 01` dies as a position that appears twice, and a resume finds a
numbers record `01 <n> created` for position 1 and prints <n> once. The other
is a save point file or draft file that exists but cannot be read: where bash
read it as empty, publish dies `could not read <path>` before any GitHub call
(_read_or_die), so a rerun never creates a ticket twice.
"""
from __future__ import annotations

import os
import re
from typing import Callable, Dict, List, Mapping, NamedTuple, NoReturn, Optional, Tuple, TypeVar

from orch.common import (AT_LINE_ESCAPE_HINT, ORCH_DIR_NAME, canonical_number, die,
                         file_write_atomic, is_at_line, lines_of, lines_print, mkdir_p_or_die,
                         plain_number, read_raw, read_words, temp_text_file, text_file_append,
                         text_file_write, without_cr)
from orch.gh import adapter_of
from orch.git import Git
from orch.repo import REPO_REMEDY, RepoPin
from orch.ticket import (PARENT_NOT_PLAIN, blockers_set, issue_number_list, ticket_create,
                         ticket_exists, ticket_link)
from orch.triage_labels import TriageLabels

# The verbs, in the unknown-op message's order.
OPS = "publish|state"

MALFORMED = "the breakdown draft is malformed: "


def breakdown_dir(root: str, n: str) -> str:
    """Spec issue <n>'s breakdown save point under the checkout at <root>."""
    return "%s/%s/breakdown/%s" % (root, ORCH_DIR_NAME, n)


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


def _read_or_die(path: str) -> str:
    """The text of the save point file or draft file at <path>; "" when it
    does not exist. Dies `could not read <path>` when it exists but cannot
    be read, as the Round directory's applied-log read does, so a rerun
    never takes an unreadable record for none and creates a ticket twice."""
    text = read_raw(path)
    if text is not None:
        return text
    if os.path.exists(path):
        die("could not read " + path)
    return ""


def breakdown_number(numbers: str, k: str) -> Tuple[str, str]:
    """The number and status of the last line for position <k> in the
    numbers file, both "" when there is none or the file is missing; dies
    when it exists but cannot be read (_read_or_die). A
    line's position field is read in canonical form when it is a plain
    number, so a record an older version wrote as 01 is position 1; any
    other field is kept as written and matches no draft position. Read
    afresh at each call: a ticket's publish appends to it mid-loop."""
    found = ("", "")
    for line in lines_of(_read_or_die(numbers)):
        field, n, status = read_words(line, 3)
        position = canonical_number(field) if plain_number(field) else field
        if position == k:
            found = (n, status)
    return found


def breakdown_record(numbers: str, k: str, n: str, status: str) -> None:
    """One `<k> <n> <status>` line appended to the numbers file; a failed
    write dies."""
    text_file_append(numbers, "%s %s %s" % (k, n, status),
                     "could not write ticket #%s's %s record to %s" % (n, status, numbers))


def _save_draft(text: str, directory: str, saved: str) -> None:
    """The given draft's <text> saved as the save point's draft.md, written
    atomically (file_write_atomic)."""
    mkdir_p_or_die(directory, "could not create " + directory)
    if not file_write_atomic(saved, text, make_directory=False):
        die("could not save the breakdown draft to " + saved)


def _first_numbers(numbers: str) -> List[str]:
    """The first number recorded for each position, in the order the
    positions first appear in the numbers file, as bash's
    `awk '!seen[$1]++ { print $2 }'` prints them. A line's position field
    is read in canonical form when it is a plain number, so 01 and 1 are one
    position; any other field is kept as written and matches no draft
    position. Dies when the file exists but cannot be read (_read_or_die)."""
    seen = set()
    out = []
    for line in lines_of(_read_or_die(numbers)):
        field, n, _ = read_words(line, 3)
        position = canonical_number(field) if plain_number(field) else field
        if position not in seen:
            seen.add(position)
            out.append(n)
    return out


_T = TypeVar("_T")


def _or_die_naming(message: str, call: Callable[[], _T]) -> _T:
    """<call>'s answer; when it dies, its own message stands and publish dies
    with 1 after it, saying <message>, which names the draft ticket."""
    try:
        return call()
    except SystemExit:
        die(message)


def publish(args: List[str], gh_of, root: str) -> int:
    """`breakdown publish <parent> <draft-file>`: every ticket of the draft
    created, linked as a sub-issue of <parent> with its blocking edges, and
    verified, in publishing order; then the published marker, and the
    numbers printed in the order the numbers file first records them
    (_first_numbers). A saved draft wins over the one given; with none, the
    given draft is parsed and ordered before it is saved, so a malformed or
    cyclic draft saves nothing. Every failure dies with 1."""
    if len(args) != 2:
        die("usage: orch.sh breakdown publish <parent> <draft-file>")
    parent, draft = args
    if not plain_number(parent):
        die(PARENT_NOT_PLAIN + parent)
    parent = canonical_number(parent)
    directory = breakdown_dir(root, parent)
    saved = directory + "/draft.md"
    if not os.path.isfile(saved):
        if not os.path.isfile(draft):
            die("draft file not found: " + draft)
        text = _read_or_die(draft)
        breakdown_order(breakdown_parse(text))
        _save_draft(text, directory, saved)
    tickets = {ticket.position: ticket for ticket in breakdown_parse(_read_or_die(saved))}
    order, blockers = breakdown_order(list(tickets.values()))
    numbers = directory + "/numbers"
    labels = TriageLabels(lambda: root)
    gh = None
    for k in order:
        n, status = breakdown_number(numbers, k)
        if status == "linked":
            continue
        want = blockers_set(breakdown_number(numbers, b)[0] for b in blockers[k])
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
            unmade = "could not create a temp file for ticket %s's body" % k
            with temp_text_file(ticket.body, unmade, unmade) as body_file:
                n = str(_or_die_naming(
                    "ticket %s of the draft: the create failed" % k,
                    lambda: ticket_create(gh, labels, ticket.title, body_file)))
            # Recorded before the link, so a rerun can tell "created,
            # unlinked" from "not created". A failed write dies here.
            breakdown_record(numbers, k, n, "created")
        # A ticket created just now holds no link yet: link it and add every
        # edge with nothing read first. One resumed from its created record
        # may hold some from a run that died: link only what is not yet
        # linked and add only the edges it lacks. Both are read back.
        _or_die_naming("ticket %s of the draft (#%s): the link failed" % (k, n),
                       lambda: ticket_link(gh, parent, n, want, fresh=fresh))
        breakdown_record(numbers, k, n, "linked")
    # Read before the marker, so a read that dies leaves no marker to answer
    # complete for a run that failed.
    first_numbers = _first_numbers(numbers)
    text_file_write(directory + "/published", "",
                    "could not write the published marker %s/published" % directory)
    lines_print(first_numbers)
    return 0


def state(args: List[str], gh_of, root: str) -> int:
    """`breakdown state <parent>`: complete, partial or none. The published
    marker answers first, then a saved draft, reading nothing from GitHub;
    with neither, `ticket exists` decides. Misuse, a failed read and a Repo
    that does not resolve exit 2, never read as none."""
    if len(args) != 1:
        die("usage: orch.sh breakdown state <parent>", 2)
    parent = args[0]
    if not plain_number(parent):
        die(PARENT_NOT_PLAIN + parent, 2)
    parent = canonical_number(parent)
    directory = breakdown_dir(root, parent)
    if os.path.isfile(directory + "/published"):
        print("complete")
    elif os.path.isfile(directory + "/draft.md"):
        print("partial")
    else:
        print("none" if ticket_exists(gh_of(), parent) is None else "complete")
    return 0


def run(
    argv: List[str],
    root: str,
    gh=None,
    git=None,
    env: Optional[Mapping[str, str]] = None,
    pin=None,
) -> int:
    """`orch.sh breakdown <op> ...` in the checkout root <root> cli.main
    resolved: the real adapters and the process's environment unless a test
    hands in others."""
    env = os.environ if env is None else env
    git = Git() if git is None else git
    # The Repo, resolved once and memoised, for every gh call the op makes.
    pin = RepoPin(env, git) if pin is None else pin
    op = argv[0] if argv else ""
    if op not in OPS.split("|"):
        die("unknown breakdown op: %s (want %s)" % (op or "<none>", OPS))

    # The gh adapter, made at the first GitHub call: a state the save point
    # answers makes none.
    gh_of = adapter_of(gh, env, pin=pin)
    if op == "publish":
        return publish(argv[1:], gh_of, root)
    return state(argv[1:], gh_of, root)
