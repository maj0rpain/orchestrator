"""orch.sh's ticket noun (ADR-0067), and the ticket concept
the spec-review, breakdown, phase and redo nouns reach: a breakdown's
sub-issue listing (ticket_sub_issues) and the state of one ticket in it; the
reads and rewrites of a body's markdown - the numbers a ticket's `## Blocked
by` section lists, that section rewritten, and the `## Ticket` heading a
collapsed breakdown sits under (ADR-0012), detected and cut; `ticket exists`,
`ticket block`, `ticket unblock`, `ticket retire` and `ticket reset`, with the
helpers they reach; the create and link breakdown publish runs on each
ticket, ticket_create and ticket_link, with ticket_links_verified,
ticket_edges_verified and blockers_set; and the open-tickets refusal phase
advance makes before it leaves implement, require_no_open_tickets, which
the pr noun's `pr open` and `pr publish` call too. orch.sh hands the noun
to the package, and the bash ticket module is gone: each helper keeps the
name it had there, with its messages and its order of steps, and no bash
code calls into it. Two departures. Close, report, reset, retire and reclaim
read their number argument in canonical form (canonical_number), so the
messages and paths naming it give it without leading zeros, where bash kept
them as written; parent, next, list, block, unblock, exists and publish
keep it as written; and merge refuses a number with a leading zero
(ticket_worktree_number). And publish reads its body file whole where it
checks it, so one that cannot be read dies `could not read <path>` before any
GitHub call, where bash had gh fail on it at the create.

run(argv, context) takes the arguments after `ticket`, as orch.sh hands them
on, and the run's context, and returns the exit code; every error dies through orch.common.die. Its verbs
are `publish`, `next`, `list`, `parent`, `report` (`save`, `show`), the five
above, and the three that land a ticket on the ticket worktree concept
(orch.ticket_worktree): `close`, which refuses a ticket whose ticket branch is
not merged into its forked-from branch before any gh call (#1146); `merge`,
which rebases the ticket branch onto its forked-from branch inside the ticket
worktree and fast-forwards that branch in whichever checkout has it, a conflict
aborted with exit 3; and `reclaim` (ADR-0054), its guard, the discard rule, then
each leftover ticket's first matching case, one line per action. Each is behind
bash's usage line and guard order, and an op it does not run dies with the
"unknown ticket op" refusal, every op named in it. A saved report keeps the
layout bash wrote, .orchestrator/reports/<n>.md, so one a bash-era session
saved still reads back here.

The body reads take the body as awk reads it, one line per newline, a last
line with no newline included, and each line's trailing CR ignored, so a
body edited on the web reads as its LF twin. A heading inside a code fence
(orch.markdown's fenced) is text, never a heading.

`ticket exists` keeps its exit 2 for a GitHub it cannot read, a repo it
cannot pin and a usage error, so a caller never reads a failure as "no
breakdown". `ticket retire` keeps both retirement comment wordings, so a
ticket a retire already commented on, in either, is not commented on again.
"""
from __future__ import annotations

import os
import re
import sys
from typing import Callable, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from orch import comments
from orch.branch import discard_own_branch_work
from orch.branch_record import branch_issue_of, branch_record
from orch.breakdown_save_point import BreakdownSavePoint
from orch.checkout import (BoundCheckout, branch_checkout, require_flow_branch,
                           ticket_worktrees_under)
from orch.common import (ORCH_DIR_NAME, canonical_number, die, file_or_die,
                         file_write_atomic, lines_of, lines_print, mkdir_p_or_die, nonempty_file,
                         plain_number, read_raw, rm_f_or_die, state_word, stdout_write,
                         subshell, without_cr)
from orch.flow_state import flow_state_file, require_state_read
from orch.gh import (COMPLETED, GhFailed, SubIssue, adapter_of, gh_die, gh_or_die,
                     verify_twice)
from orch.git import git_failed, git_reason
from orch.handoff import section_count
from orch.markdown import fenced, unclosed_fence
from orch.repo import REPO_REMEDY, RepoPin
from orch.ticket_worktree import (NONE, TICKET_TEARDOWN_BRANCH_FAILED, WORKTREE, TicketFacts,
                                  ticket_branch_merged,
                                  ticket_branch_merged_or_die, ticket_facts,
                                  ticket_facts_require_worktree,
                                  ticket_facts_require_wt_branch, ticket_unmerged_args,
                                  ticket_worktree_number, ticket_worktree_teardown)
from orch.triage_labels import TriageLabels

TYPE_CHECKING = False
if TYPE_CHECKING:
    from orch.cli import RunContext

# Every op of the ticket noun, as its unknown-op refusal names them.
OPS = "publish|next|list|close|reset|parent|exists|retire|report|block|unblock|merge|reclaim"

# The fixed heading line a collapsed ticket breakdown sits under (ADR-0012).
TICKET_HEADING = "## Ticket"

# The heading of a ticket body's section listing its blockers.
BLOCKED_BY_HEADING = "## Blocked by"

# The refusal of a parent that is no plain issue number, the parent appended.
PARENT_NOT_PLAIN = "parent must be a plain issue number, got: "

# A line that is a `#` or `##` heading: what ends a section.
_SECTION_END = re.compile(r"##?([ \t]|$)")


def ticket_sub_issues(gh, parent: str, code: int = 1) -> List[SubIssue]:
    """<parent>'s sub-issues in this repo, open or closed, in the order
    GitHub published them - the listing the ticket commands read (#394); one
    in another repository is left out, with a warning. A <parent> that is no
    plain number is refused before asking GitHub, always exit 1; a GitHub
    that cannot list them dies in the gh failure contract's grammar, exit
    <code>."""
    if not plain_number(parent):
        die(PARENT_NOT_PLAIN + parent)
    return gh_or_die("list sub-issues of #" + parent, gh.sub_issues, int(parent), code=code)


def require_no_open_tickets(gh, spec: str, command: str) -> None:
    """Dies unless <spec> has no open sub-issue in this repo, blocked or not, bash
    require_no_open_tickets - what phase advance requires before it leaves
    implement. <command> is the refusing command, named in the message. A
    collapsed breakdown or an issue with no sub-issues there has none, so it
    passes; a GitHub that cannot be read dies in ticket_sub_issues'
    grammar."""
    still_open = ["#%d" % row.number for row in ticket_sub_issues(gh, spec) if row.state == "OPEN"]
    if still_open:
        die("#%s still has open tickets: %s - run the driver loop (orch.sh ticket next %s) or"
            " close them, then run %s again" % (spec, " ".join(still_open), spec, command))


def ticket_listing_state(listing: Sequence[SubIssue], n: str) -> str:
    """The state, OPEN or CLOSED, of the sub-issue in <listing> numbered
    <n>, a plain number compared as a number, so "0802" finds #802 for a
    caller that keeps its argument as written; "" when none is."""
    for row in listing:
        if row.number == int(n):
            return row.state
    return ""


def _read(body: str):
    """<body>'s lines with their trailing CR dropped, and the fence state of
    each."""
    lines = [without_cr(line) for line in lines_of(body)]
    return lines, fenced(lines)


def has_ticket_heading(body: str) -> bool:
    """Whether <body> has a line that is exactly TICKET_HEADING outside a
    code fence - the test `ticket exists` uses, and the line
    strip_ticket_sections cuts from."""
    return section_count(body, TICKET_HEADING) > 0


def strip_ticket_sections(body: str) -> str:
    """<body> with every `## Ticket` section removed - the heading line
    outside a code fence, through the line before the next `#` or `##`
    heading outside a code fence, or the end of the body - and the blank
    lines a section at the end leaves behind trimmed. Every other line is
    kept byte for byte, CRLF ends and trailing blank lines included, each
    ending in a newline, as awk prints it."""
    out = []
    held = ""
    skip = False
    raw = lines_of(body)
    lines, fences = _read(body)
    for original, line, f in zip(raw, lines, fences):
        if skip and not f and _SECTION_END.match(line) and line != TICKET_HEADING:
            skip = False
        if not f and line == TICKET_HEADING:
            skip = True
            continue
        if skip:
            continue
        if line == "":
            held += original + "\n"
            continue
        out.append(held + original + "\n")
        held = ""
    if not skip:
        out.append(held)
    return "".join(out)


def blocked_by_section_numbers(body: str) -> List[str]:
    """The blocker numbers the first `## Blocked by` section outside a code
    fence lists in <body>, as written: its `- #<n>` lines, the section
    running to the next `#` or `##` heading outside a code fence, or the end
    of the body. A body with no section, or one reading `None (can start
    immediately)`, lists none."""
    numbers = []
    in_section = done = False
    lines, fences = _read(body)
    for line, f in zip(lines, fences):
        if in_section and not f and _SECTION_END.match(line):
            in_section = False
        if not done and not f and line == BLOCKED_BY_HEADING:
            in_section = done = True
            continue
        match = re.match(r"- #([0-9]+)", line) if in_section else None
        if match:
            numbers.append(match.group(1))
    return numbers



def rewrite_blocked_by_section(body: str, blockers: Sequence[int]) -> str:
    """<body> with its first `## Blocked by` section outside a code fence -
    the heading through the line before the next `#` or `##` heading outside
    a code fence, or the end of the body; `###` does not end it - rewritten
    as: the heading, a blank line, one `- #<n>` line per blocker (or `None
    (can start immediately)` when there is none), then a blank line if
    another heading follows. The section's lines end the way its heading's
    line did, CRLF included. With no such section, one is appended after one
    blank line, its lines ending the way the body's last line did; a code
    fence still open at the end of the body is first closed, by a line of its
    opener's indent, character and run length, so the section is outside it.
    Every other line is kept byte for byte, each ending in a newline, as awk
    prints it."""
    def section(eol: str) -> str:
        if not blockers:
            return "%s%s%sNone (can start immediately)%s" % (BLOCKED_BY_HEADING, eol, eol, eol)
        return BLOCKED_BY_HEADING + eol + eol + "".join("- #%d%s" % (b, eol) for b in blockers)

    out = []
    skip = done = False
    section_cr = last = last_cr = ""
    raw = lines_of(body)
    lines, fences = _read(body)
    for original, line, f in zip(raw, lines, fences):
        cr = "\r" if original.endswith("\r") else ""
        last, last_cr = line, cr
        if skip and not f and _SECTION_END.match(line):
            skip = False
            out.append(section_cr + "\n")
        if not done and not f and line == BLOCKED_BY_HEADING:
            section_cr = cr
            out.append(section(cr + "\n"))
            skip = done = True
            continue
        if skip:
            continue
        out.append(original + "\n")
    if not done:
        eol = last_cr + "\n"
        opener = unclosed_fence(lines)
        if opener:
            out.append(" " * opener.indent + opener.char * opener.run + eol)
        if opener or (raw and last != ""):
            out.append(eol)
        out.append(section(eol))
    return "".join(out)


def issue_number_list(flag: str, text: str) -> List[int]:
    """The one parser of a comma list of issue numbers: sorted and
    de-duplicated. Dies naming <flag> and the whole list on any entry that is
    not a plain issue number, an empty one included."""
    if not re.fullmatch(r"[0-9]+(,[0-9]+)*", text):
        die("%s must be plain issue numbers, got: %s" % (flag, text))
    return sorted({int(entry) for entry in text.split(",")})


def issue_body_rewrite(gh, n: str, read_what: str, write_what: str,
                       rewrite: Callable[[str], str]) -> None:
    """Issue <n>'s body through <rewrite> and back: the body as gh prints it,
    a newline after it, so the bytes the rewrite keeps go back unchanged. A
    result identical to it is not written. A failed read dies with
    <read_what>, a failed write with <write_what>."""
    try:
        printed = gh.issue_body(int(n)) + "\n"
    except GhFailed as failed:
        gh_die(read_what, failed.stderr)
    result = rewrite(printed)
    if result == printed:
        return
    try:
        gh.issue_body_edit(int(n), body=result)
    except GhFailed as failed:
        gh_die(write_what, failed.stderr)


def ticket_blocked_by_rewrite(gh, n: str, want: Sequence[int]) -> None:
    """Ticket <n>'s `## Blocked by` section rewritten from <want>."""
    issue_body_rewrite(gh, n, "read ticket #%s's body" % n,
                       "rewrite ticket #%s's ## Blocked by section" % n,
                       lambda body: rewrite_blocked_by_section(body, want))


def blockers_set(numbers: Iterable[str]) -> List[int]:
    """The numbers of <numbers>, blank entries dropped, sorted numerically
    and de-duplicated; none for an empty list."""
    return sorted({int(n) for n in numbers if n})


def ticket_links_verified(gh, parent: str, child: str, want: Sequence[int]) -> bool:
    """Whether both links read back exactly as published: <parent>'s
    sub-issue listing contains <child>, and <child>'s blockers are the set
    <want>, in any order, both sides de-duplicated. Read fresh every call,
    never cached, so verify_twice's retry reads again; a failed read raises
    GhFailed, never answered as a mismatch (#843)."""
    if not ticket_listing_state(gh.sub_issues(int(parent)), child):
        return False
    return ticket_edges_verified(gh, child, want)


def ticket_edges_verified(gh, n: str, want: Sequence[int]) -> bool:
    """Whether ticket <n>'s blockers, read fresh, are the set <want>, both
    sides sorted and de-duplicated - the verifier verify_twice runs for its
    blocking edges, and ticket_links_verified's second half. A failed read
    raises GhFailed, never answered as a mismatch."""
    return sorted(set(gh.blockers(int(n)))) == sorted(set(want))


def ticket_create(gh, labels: TriageLabels, title: str, body: str, want: Sequence[int]) -> int:
    """The ticket's issue, created with <title> and its final body - the text
    <body>, its `## Blocked by` section written from the blockers <want> -
    under this repo's ready-for-agent label, as <labels> maps the role: its
    number. Dies when the create fails."""
    ready = labels.label("ready-for-agent")
    return gh_or_die("create the ticket", gh.issue_create, title, labels=[ready],
                     body=rewrite_blocked_by_section(body, want))


def ticket_link(gh, parent: str, n: str, want: Sequence[int], *,
                fresh: bool) -> None:
    """Ticket <n> put in place under <parent> with the blockers <want> (a
    blockers_set). <fresh> is required, so every caller says which case it
    is. A fresh ticket, created a moment ago by ticket_create, can hold no
    link yet and already has its final body, its `## Blocked by` section
    written at the create: it is linked and given every edge in <want> with
    nothing read first, and its body is neither read nor edited. A resumed
    one is checked against whatever already landed, with both its pre-reads
    made before any write: the parent's sub-issue listing, then - only when
    <want> is non-empty - its blockers. It is linked only when it is not
    listed, and only the edges it lacks are added, so a resume never writes
    a link already present. Either way every link is then read back through
    verify_twice (ADR-0011). Once they verify, a resumed ticket alone, which
    may hold a stale body, has its `## Blocked by` section rewritten from
    <want>, as `ticket block` writes it."""
    if fresh:
        linked, have = False, []
    else:
        linked = bool(ticket_listing_state(ticket_sub_issues(gh, parent), n))
        have = ticket_blockers(gh, n) if want else []
    if not linked:
        gh_or_die("link ticket #%s as a sub-issue of #%s" % (n, parent), gh.sub_issue_link,
                  int(parent), int(n))
    for b in want:
        if b in have:
            continue
        gh_or_die("add a blocking edge from ticket #%s on #%d" % (n, b), gh.blocker_add,
                  int(n), b)
    verify_twice("read ticket #%s's links" % n,
                 "ticket #%s's sub-issue/blocked-by links did not verify - checked twice, both"
                 " failed" % n,
                 lambda: ticket_links_verified(gh, parent, n, want))
    if not fresh:
        ticket_blocked_by_rewrite(gh, n, want)


def ticket_breakdown(gh, parent: str,
                     code: int = 2) -> Tuple[Optional[str], List[SubIssue]]:
    """<parent>'s ticket breakdown: (its kind, its sub-issue listing). The
    kind is "sub-issues" when the listing holds any sub-issue, open or
    closed, else "collapsed" when <parent>'s body has the `## Ticket`
    heading outside a code fence, else None; the body is read only when the
    listing is empty. A GitHub it cannot read, a repo it cannot pin, or a
    parent that is no plain number dies with <code>: 2 unless the caller
    fails with another, so a kind of None is never confused with a failure."""
    if not plain_number(parent):
        die(PARENT_NOT_PLAIN + parent, code)
    if not gh.pin():
        die(REPO_REMEDY, code)
    listing = ticket_sub_issues(gh, parent, code=code)
    if listing:
        return "sub-issues", listing
    body = gh_or_die("read issue #%s's body" % parent, gh.issue_body, int(parent),
                     code=code)
    return ("collapsed" if has_ticket_heading(body) else None), listing


def ticket_exists(gh, parent: str) -> Optional[str]:
    """`ticket exists <parent>`: ticket_breakdown's kind alone - None is
    bash's exit 1."""
    return ticket_breakdown(gh, parent)[0]


def ticket_edge_preconditions(gh, n: str, by: Sequence[int], *, parent: Optional[str] = None,
                              listing: Optional[Sequence[SubIssue]] = None) -> None:
    """Dies, before any write, unless ticket <n> is a sub-issue, is open,
    and every <by> issue is its sibling - checked in that order, against
    one sub-issue listing of <n>'s parent. A caller holding that listing
    hands <parent> and <listing>, and no GitHub read is made; else two
    are: <n>'s parent, then its listing. A closed blocker is allowed. The
    pair is checked here: one without the other is a ValueError, raised
    before any GitHub read."""
    if (parent is None) != (listing is None):
        raise ValueError("ticket_edge_preconditions takes parent and listing both or neither")
    no_ticket = "#%s is not a sub-issue, so it is no ticket of a breakdown" % n
    if listing is None:
        found = gh_or_die("read issue #%s's parent" % n, gh.issue_parent, int(n))
        if found is None:
            die(no_ticket)
        parent = str(found)
        listing = ticket_sub_issues(gh, parent)
    state = ticket_listing_state(listing, n)
    if not state:
        die(no_ticket)
    if state == "CLOSED":
        die("ticket #%s is closed - its blocking edges can no longer change anything" % n)
    for b in by:
        if not ticket_listing_state(listing, str(b)):
            die("#%d is not a sub-issue of #%s, ticket #%s's parent - edges never cross breakdowns"
                % (b, parent, n))


def ticket_blockers(gh, n: str) -> List[int]:
    """Ticket <n>'s blocker numbers, read fresh, sorted and de-duplicated."""
    return sorted(set(gh_or_die("read ticket #%s's blockers" % n, gh.blockers, int(n))))


def ticket_edges_change(gh, verb: str, n: str, by_text: str, *, parent: Optional[str] = None,
                        listing: Optional[Sequence[SubIssue]] = None) -> None:
    """`ticket block` and `ticket unblock`'s one driver, on ticket <n> and the
    --by list <by_text>: the preconditions, one edge write per edge that
    needs it - block adds those missing, unblock removes those present - the
    edges verified twice against the wanted set, and the `## Blocked by`
    rewrite. Either re-run is idempotent. A caller that already holds <n>'s
    parent and its sub-issue listing hands both, as <parent> and <listing>,
    and the preconditions are checked against them; ticket_edge_preconditions
    checks the pair, and one without the other is its ValueError, raised
    before any GitHub read."""
    if not plain_number(n):
        die("not a plain issue number: " + n)
    if not by_text:
        die("--by must be plain issue numbers, got nothing")
    by = issue_number_list("--by", by_text)
    ticket_edge_preconditions(gh, n, by, parent=parent, listing=listing)
    before = ticket_blockers(gh, n)
    block = verb == "block"
    for b in by:
        if (b in before) == block:
            continue
        gh_or_die("%s a blocking edge from ticket #%s on #%d" % ("add" if block else "remove", n, b),
                  gh.blocker_add if block else gh.blocker_remove, int(n), b)
    want = sorted(set(before) | set(by)) if block else [b for b in before if b not in by]
    verify_twice("read ticket #%s's blockers" % n,
                 "ticket #%s's blocking edges did not verify - checked twice, both failed" % n,
                 lambda: ticket_edges_verified(gh, n, want))
    ticket_blocked_by_rewrite(gh, n, want)


def ticket_block(gh, n: str, by: str, *, parent: Optional[str] = None,
                 listing: Optional[Sequence[SubIssue]] = None) -> None:
    """`ticket block <n> --by <by>`: a native blocking edge on <n> for every
    --by issue it lacks; <parent> and <listing> as ticket_edges_change
    takes them."""
    ticket_edges_change(gh, "block", n, by, parent=parent, listing=listing)


def ticket_unblock(gh, n: str, by: str, *, parent: Optional[str] = None,
                   listing: Optional[Sequence[SubIssue]] = None) -> None:
    """`ticket unblock <n> --by <by>`: the native blocking edge on <n>
    removed for every --by issue it has; <parent> and <listing> as
    ticket_edges_change takes them."""
    ticket_edges_change(gh, "unblock", n, by, parent=parent, listing=listing)


def ticket_reports_dir(root: str) -> str:
    """The directory the driver's saved ticket reports live in, under the
    checkout at <root>: .orchestrator/reports, one <n>.md each."""
    return "%s/%s/reports" % (root, ORCH_DIR_NAME)


def ticket_report_path(root: str, n: str) -> str:
    """Where ticket <n>'s saved report lives, under the checkout at <root>,
    in ticket_reports_dir."""
    return "%s/%s.md" % (ticket_reports_dir(root), n)


def ticket_report_remove(root: str, n: str) -> None:
    """Ticket <n>'s saved report, under the checkout at <root>, dropped if it
    has one."""
    rm_f_or_die(ticket_report_path(root, n), "could not remove ticket #%s's saved report" % n)


def ticket_reset(gh, parent: str, root: str) -> None:
    """`ticket reset <parent>`: every sub-issue of <parent> in this repo closed as
    completed - the close `ticket close` and `ticket reclaim` make - and only
    those, reopened after its saved report is dropped, then the parent's own
    saved report dropped - a collapsed breakdown's one ticket saves its report
    under the parent's number, and a left-over one would read as landed to
    `ticket reclaim`. A sub-issue closed as not planned, as a duplicate or
    with no reason stays closed, silently, keeping its saved report. A
    failed or unparsed sub-issue listing dies before any change; any later
    GitHub failure dies, leaving the tickets before it reopened."""
    subs = ticket_sub_issues(gh, parent)
    parent = canonical_number(parent)
    for row in subs:
        if row.state != "CLOSED" or row.close_reason != COMPLETED:
            continue
        n = str(row.number)
        # The report goes first: once the ticket is open again no rerun
        # removes it, so a death between the two would strand it.
        ticket_report_remove(root, n)
        gh_or_die("reopen ticket #" + n, gh.issue_reopen, row.number)
    ticket_report_remove(root, parent)


# The comment a retire leaves on each ticket, and the wording a retire posted
# before a spec review could retire too: a ticket carrying either is already
# commented on.
RETIRED = ("This ticket was retired: its spec, #%s, changed and will be broken down into"
           " tickets again.")
RETIRED_BY_REDO = ("This ticket was retired by an orchestrator redo: its spec, #%s, is being"
                   " redone and will be broken down into tickets again.")


def ticket_retire(gh, parent: str, root: str, *,
                  listing: Optional[Sequence[SubIssue]] = None) -> None:
    """`ticket retire <parent>`: every sub-issue of <parent> in this repo closed as not
    planned with the retirement comment, a closed one commented on unless it
    carries either wording, its saved report dropped and it unlinked; then the
    parent's own saved report dropped, every `## Ticket` section cut from its
    body and its breakdown save point removed. A caller holding <parent>'s
    sub-issue listing hands it in as <listing>, and no listing is read; else
    the retire reads its own. A breakdown already retired writes nothing. Any
    GitHub failure dies."""
    subs = ticket_sub_issues(gh, parent) if listing is None else listing
    parent = canonical_number(parent)
    message, old_message = RETIRED % parent, RETIRED_BY_REDO % parent
    for row in subs:
        n = str(row.number)
        if row.state == "OPEN":
            gh_or_die("close ticket #" + n, gh.issue_close, row.number, reason="not planned",
                      comment=message)
        else:
            text = comments.rendered(gh, "read ticket #%s's comments" % n, n, "issue")
            if message not in text and old_message not in text:
                gh_or_die("comment on ticket #" + n, gh.issue_comment, row.number,
                          body=message + "\n")
        # Before the unlink: once unlinked, no rerun lists the ticket to clean it.
        ticket_report_remove(root, n)
        gh_or_die("unlink ticket #%s from #%s" % (n, parent), gh.sub_issue_unlink, int(parent),
                  row.number)
    # A collapsed breakdown saved its report under the parent's own number.
    ticket_report_remove(root, parent)
    issue_body_rewrite(gh, parent, "read issue #%s's body" % parent,
                       "remove the ## Ticket section from #" + parent, strip_ticket_sections)
    # The save point goes with it, so `breakdown state` answers none for a
    # retired breakdown, never stale.
    BreakdownSavePoint(root, parent).remove()


def flag_value_once(usage: str, given: bool, left: int) -> None:
    """The rule for a flag that takes a value, shared by `ticket publish
    --blocked-by` and `ticket block`/`unblock --by`: dies with <usage> unless
    this is the flag's first appearance (<given> False) and a value follows
    it (<left>, the arguments left from the flag on, at least 2)."""
    if left < 2 or given:
        die(usage)


PUBLISH_USAGE = ("usage: orch.sh ticket publish <parent> <title> <body-file>"
                 " [--blocked-by N,N,...]")


def ticket_publish(args: List[str], gh_of, checkout: BoundCheckout) -> None:
    """`ticket publish <parent> <title> <body-file> [--blocked-by N,N,...]`:
    a child issue published - ticket_create then ticket_link: created under
    this repo's ready-for-agent label with its `## Blocked by` section
    already written from the --blocked-by numbers, then a native sub-issue
    of <parent> with a native blocking edge for every one of them, every
    link read back - its number printed, the label read from the
    triage-labels doc at <checkout>'s directory. Every argument
    check runs before the first GitHub write, and a second --blocked-by is
    refused, never allowed to replace the first."""
    if len(args) < 3:
        die(PUBLISH_USAGE)
    parent, title, body_file = args[:3]
    rest = args[3:]
    blocked_by: Optional[str] = None
    while rest:
        if rest[0] != "--blocked-by":
            die(PUBLISH_USAGE)
        flag_value_once(PUBLISH_USAGE, blocked_by is not None, len(rest))
        blocked_by, rest = rest[1], rest[2:]
    if not plain_number(parent):
        die(PARENT_NOT_PLAIN + parent)
    if not title:
        die("the title is empty")
    # Read whole where it is checked, before any GitHub call, so gh is given
    # its bytes unchanged.
    body = file_or_die("body", body_file)
    # A wholly empty --blocked-by "" means no blockers. The list comes back
    # de-duplicated: GitHub stores a blocking edge once however often it is
    # requested, so a duplicate would leave the readback's set permanently
    # smaller than the one wanted and fail verification for a correct link.
    want = issue_number_list("--blocked-by", blocked_by) if blocked_by else []
    gh = gh_of()
    child = str(ticket_create(gh, TriageLabels(lambda: checkout.directory), title, body, want))
    ticket_link(gh, parent, child, want, fresh=True)
    stdout_write(child + "\n")


def _one_arg(args: List[str], usage: str, code: int = 1) -> str:
    """The one argument of a verb that takes exactly one; dies with <usage>,
    exit <code>, on any other count."""
    if len(args) != 1:
        die(usage, code)
    return args[0]


def ticket_next(args: List[str], gh_of, _checkout: BoundCheckout) -> None:
    """`ticket next <parent>`: the parent's open sub-issues in this repo with no open
    blocker, one number a line, in the order GitHub published them. A
    sub-issue GitHub gave no dependency summary for is never read as
    unblocked."""
    parent = _one_arg(args, "usage: orch.sh ticket next <parent>")
    lines_print(["%d" % row.number for row in ticket_sub_issues(gh_of(), parent)
                 if row.state == "OPEN" and row.open_blockers == 0])


def ticket_list(args: List[str], gh_of, _checkout: BoundCheckout) -> None:
    """`ticket list <parent>`: every sub-issue of <parent> in this repo, open or closed,
    one `<n> open|closed` line each, in the order GitHub published them - how
    a spec review finds the tickets its accepted edits touch without calling
    a sub-issue endpoint."""
    parent = _one_arg(args, "usage: orch.sh ticket list <parent>")
    lines_print(["%d %s" % (row.number, state_word(row.state))
                 for row in ticket_sub_issues(gh_of(), parent)])


def ticket_parent(args: List[str], gh_of, _checkout: BoundCheckout) -> None:
    """`ticket parent <n>`: <n>'s parent issue number, or nothing (still exit
    0) when <n> has none; a parent in another repository is none, warned of.
    Every gh failure is a real one."""
    n = _one_arg(args, "usage: orch.sh ticket parent <n>")
    if not plain_number(n):
        die("not a plain issue number: " + n)
    parent = gh_or_die("read issue #%s's parent" % n, gh_of().issue_parent, int(n))
    if parent is not None:
        stdout_write("%d\n" % parent)


REPORT_USAGE = "usage: orch.sh ticket report save <n> <file> | show <n>"


def ticket_report(args: List[str], _gh_of, checkout: BoundCheckout) -> None:
    """`ticket report save <n> <file> | show <n>`: a returned ticket report
    outlives the driver session as .orchestrator/reports/<n>.md, at
    <checkout>'s directory. A save replaces an earlier one, through a
    temporary file beside it; a missing or empty file is refused with
    nothing written, a reports directory it cannot make is named under
    <checkout>'s root, and `show` prints the saved bytes as they are, dying
    when no report is saved."""
    op, rest = (args[0], args[1:]) if args else ("", [])
    directory = ticket_reports_dir(checkout.directory)
    if op not in ("save", "show") or len(rest) != (2 if op == "save" else 1):
        die(REPORT_USAGE)
    n = rest[0]
    if not plain_number(n):
        die("not a plain issue number: " + n)
    n = canonical_number(n)
    saved = ticket_report_path(checkout.directory, n)
    if op == "show":
        if not os.path.isfile(saved):
            die("no saved report for ticket #" + n)
        text = read_raw(saved)
        if text is None:
            die("could not read ticket #%s's saved report" % n)
        stdout_write(text)
        return
    report = rest[1]
    if not nonempty_file(report):
        die("report file %s is missing or empty - nothing saved" % report)
    mkdir_p_or_die(directory, "could not create " + ticket_reports_dir(checkout.root))
    unsaved = "could not save ticket #%s's report" % n
    text = read_raw(report)
    if text is None or not file_write_atomic(saved, text, make_directory=False):
        die(unsaved)


def _exists(args: List[str], gh_of, _checkout: BoundCheckout) -> int:
    """`ticket exists <parent>`: exit 0 printing ticket_exists's verdict,
    `sub-issues` or `collapsed`, or exit 1 printing nothing for no
    breakdown. A usage error, a GitHub it cannot read, a repo it cannot pin
    or a parent that is not a plain number exits 2, never 1, so a caller
    never reads a failure as no breakdown."""
    parent = _one_arg(args, "usage: orch.sh ticket exists <parent>", 2)
    kind = ticket_exists(gh_of(), parent)
    if kind is None:
        return 1
    stdout_write(kind + "\n")
    return 0


def _edge_args(verb: str, args: List[str]):
    """`ticket <verb> <n> --by N,N,...`'s target and --by list, the flag
    anywhere among them: dies with <verb>'s usage line on a missing target or
    --by, a second of either, a --by with no value, or any other flag."""
    usage = "usage: orch.sh ticket %s <n> --by N,N,..." % verb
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


def _block(args: List[str], gh_of, _checkout: BoundCheckout) -> None:
    n, by = _edge_args("block", args)
    ticket_block(gh_of(), n, by)


def _unblock(args: List[str], gh_of, _checkout: BoundCheckout) -> None:
    n, by = _edge_args("unblock", args)
    ticket_unblock(gh_of(), n, by)


def _retire(args: List[str], gh_of, checkout: BoundCheckout) -> None:
    parent = _one_arg(args, "usage: orch.sh ticket retire <parent>")
    ticket_retire(gh_of(), parent, checkout.directory)


def _reset(args: List[str], gh_of, checkout: BoundCheckout) -> None:
    parent = _one_arg(args, "usage: orch.sh ticket reset <parent>")
    ticket_reset(gh_of(), parent, checkout.directory)


CLOSE_USAGE = "usage: orch.sh ticket close <n> [--unmerged]"


def ticket_close(args: List[str], gh_of, checkout: BoundCheckout,
                 _env: Mapping[str, str]) -> None:
    """`ticket close <n> [--unmerged]`: closes ticket <n> as completed,
    the close `ticket reset` undoes. Without
    --unmerged, a ticket worktree for <n> under the checkout <checkout> - a
    worktree at that path itself, never a leftover t<n> directory - must be
    on a ticket branch merged into its forked-from branch, so work that has
    not landed is never closed (#1146). With no ticket worktree, no check
    runs. Every refusal comes before any gh call, leaving the issue open."""
    n, unmerged = ticket_unmerged_args(args, CLOSE_USAGE)
    if not n:
        die(CLOSE_USAGE)
    if not plain_number(n):
        die("not a plain issue number: " + n)
    n = canonical_number(n)
    if not unmerged:
        facts = ticket_facts(checkout, n)
        if facts.worktree == WORKTREE:
            ticket_facts_require_wt_branch(facts)
            ticket_branch_merged_or_die(checkout.git, facts.wt_branch, "close it anyway")
    gh_or_die("close ticket #" + n, gh_of().issue_close, int(n), reason=COMPLETED)


def ticket_merge(checkout: BoundCheckout, text: str) -> None:
    """Lands the branch checked out in ticket <text>'s worktree, under the
    checkout <checkout>, on the branch it was forked from: rebases it onto
    that branch's tip inside the ticket worktree, then fast-forwards that
    branch in whichever checkout has it - so history stays linear. Every
    refusal (exit 1) comes before anything moves. Exit 3 means a rebase
    conflict only: it is aborted, leaving both branches at their prior tips.
    A rebase that fails any other way is aborted too and exits 1, naming
    git's reason (git_reason). An abort that fails hands git's stderr on and exits
    1, leaving the ticket worktree mid-rebase. A failed fast-forward hands git's stderr on and
    dies, the ticket branch left rebased. The rebase runs in the ticket
    worktree and the fast-forward in the parent's checkout, each through its
    own handle."""
    n = ticket_worktree_number(text)
    git = checkout.git
    facts = ticket_facts(checkout, n)
    ticket_facts_require_worktree(facts, WORKTREE)
    ticket_facts_require_wt_branch(facts)
    path, wt_branch = facts.path, facts.wt_branch
    parent = branch_record(git, wt_branch).ticket_parent
    if parent is None:
        die("branch %s records no forked-from branch" % wt_branch)
    worktree = BoundCheckout.at(git, path)
    worktree.require_clean("ticket worktree %s is dirty - commit or discard its changes first"
                           % path)
    parent_path = branch_checkout(git, parent)
    if parent_path is None:
        die("%s, the branch %s was forked from, is checked out nowhere - check it out first"
            % (parent, wt_branch))
    parent_checkout = BoundCheckout.at(git, parent_path)
    parent_checkout.require_clean("%s, the checkout of %s, is dirty - commit or discard its"
                                  " changes first" % (parent_path, parent))
    failed = worktree.git.rebase("refs/heads/" + parent)
    if failed is not None:
        # A conflict is a rebase stopped with unmerged paths; anything else -
        # a refusing hook, say - is a plain failure, named by git's reason
        # (git_reason).
        unmerged = worktree.git.unmerged_paths()
        if worktree.rebasing() and git_failed(worktree.git.rebase_abort()):
            die("could not abort the rebase in ticket worktree %s - it is left mid-rebase" % path)
        if unmerged:
            die("rebasing %s onto %s hit a conflict - aborted; both branches are as they were"
                % (wt_branch, parent), 3)
        die("rebasing %s onto %s failed: %s" % (wt_branch, parent, git_reason(failed.stderr)))
    if git_failed(parent_checkout.git.merge_ff_only("refs/heads/" + wt_branch)):
        die("could not fast-forward %s to %s in %s" % (parent, wt_branch, parent_path))


def _merge(args: List[str], _gh_of, checkout: BoundCheckout, _env: Mapping[str, str]) -> None:
    ticket_merge(checkout, _one_arg(args, "usage: orch.sh ticket merge <n>"))


def ticket_reclaim_close(gh, n: str, parent: str) -> None:
    """Closes ticket <n> as completed if it is still open and is not
    <parent> itself - a collapsed breakdown's spec issue is never closed -
    and says so."""
    if n == parent:
        return
    if gh_or_die("read ticket #" + n, gh.issue_state, int(n)) != "OPEN":
        return
    gh_or_die("close ticket #" + n, gh.issue_close, int(n), reason=COMPLETED)
    stdout_write("closed ticket #%s\n" % n)


def ticket_reclaim_remove(checkout: BoundCheckout, facts: TicketFacts) -> None:
    """Tears down the ticket worktree and branch in <facts>, read under the
    checkout <checkout>, discarding the
    work in the worktree first, when either exists. The facts are the
    caller's one read, so its lines follow from them and nothing is probed
    afterwards. A death in the teardown does not end this command before the
    line below is printed; its status says which step failed. A failure dies
    naming the ticket and the step."""
    had_wt, had_branch = facts.worktree != NONE, facts.own_exists
    if not had_wt and not had_branch:
        return
    status = subshell(lambda: ticket_worktree_teardown(checkout, facts, unmerged=True,
                                                       discard=True))
    # A failed branch step means the worktree step passed; any other failure
    # is the worktree's when the facts show any worktree state, else the
    # branch's.
    if status not in (0, TICKET_TEARDOWN_BRANCH_FAILED) and had_wt:
        die("ticket #%s: could not remove its worktree %s" % (facts.n, facts.path))
    if had_wt:
        stdout_write("removed the worktree of ticket #%s\n" % facts.n)
    if status != 0:
        die("ticket #%s: could not delete branch %s" % (facts.n, facts.own_branch))
    if had_branch:
        stdout_write("deleted the branch of ticket #%s\n" % facts.n)


def ticket_reclaim_guard(git, parent: str, branch: str, active: bool, recorded: str,
                         flow_issue: str) -> None:
    """Proves <branch> is the recovered run's own branch for <parent>, or
    dies (exit 1, "nothing was discarded"). <active> says whether a flow is
    active, and <recorded> and <flow_issue> are the flow's branch and issue,
    all from the caller's one read of flow state; it reads none. With an
    active flow it must be the flow's recorded branch and <parent> its issue;
    with none, a `branch off`-made quick/<parent>-<slug> branch."""
    if active:
        require_flow_branch("ticket reclaim", branch, recorded)
        if not flow_issue:
            die("ticket reclaim: on %s, the active flow records no issue yet - nothing was"
                " discarded" % branch)
        if parent != flow_issue:
            die("ticket reclaim: on %s, #%s is not the flow's issue #%s - nothing was discarded"
                % (branch, parent, flow_issue))
        return
    if branch_record(git, branch).kind == "quick" and branch_issue_of(branch) == parent:
        return
    die("ticket reclaim: no active flow, and %s is not a quick implementation's branch for #%s"
        " (quick/%s-<slug>, made by branch off) - nothing was discarded" % (branch, parent, parent))


def ticket_reclaim(args: List[str], gh_of, checkout: BoundCheckout,
                   env: Mapping[str, str]) -> None:
    """`ticket reclaim <parent>`: recovers what a dead implement run left
    (ADR-0054). It first refuses, discarding and reading nothing, unless the
    current branch is the run's own for <parent> (ticket_reclaim_guard). The
    discard rule then runs on that branch, before anything else is touched.
    Then each leftover ticket - a ticket worktree under the checkout
    <checkout>, or an open sub-issue of <parent> in this repo with a saved report - takes the
    first case that matches: reported and merged, close it, reset its
    worktree and remove it; reported and unmerged, reset the tree, `ticket
    merge` it, close it and remove the worktree (a conflict prints `conflict
    <n>` and exits 3, both branches at their prior tips, later leftovers
    untouched); anything else, discard it so it is rebuilt. One line per
    action; a failed write dies naming the ticket."""
    parent = _one_arg(args, "usage: orch.sh ticket reclaim <parent>")
    if not plain_number(parent):
        die(PARENT_NOT_PLAIN + parent)
    parent = canonical_number(parent)
    git, directory = checkout.git, checkout.directory
    branch = checkout.branch()
    if branch is None:
        die("the current checkout is on no branch - nothing to reclaim onto")
    recorded = flow_issue = ""
    active = False
    state_file = flow_state_file(directory)
    if os.path.isfile(state_file):
        state = require_state_read(state_file, env, ("branch", "issue", "phase"), 1)
        recorded, flow_issue = state["branch"], state["issue"]
        active = state["phase"] != "done"
    ticket_reclaim_guard(git, parent, branch, active, recorded, flow_issue)
    discard_own_branch_work(checkout, env, "ticket reclaim", branch, recorded, active)
    gh = gh_of()
    def reported(n: str) -> bool:
        return os.path.isfile(ticket_report_path(directory, n))

    subs = ticket_sub_issues(gh, parent)
    leftovers = [str(row.number) for row in subs
                 if row.state == "OPEN" and reported(str(row.number))]
    # A collapsed breakdown has no sub-issues; its one ticket is the parent,
    # whose saved report is the record that it landed even once its worktree
    # is gone.
    if not subs and reported(parent):
        leftovers.append(parent)
    leftovers += [n for n, _ in ticket_worktrees_under(git, directory)]
    # Numerically, each once, as bash's sort -un keeps the first of a run.
    first: Dict[int, str] = {}
    for n in leftovers:
        first.setdefault(int(n), n)
    for number in sorted(first):
        n = first[number]
        facts = ticket_facts(checkout, n)
        is_reported = reported(n)
        merged = ticket_branch_merged(git, facts.own_branch) if facts.own_exists \
            else is_reported
        if is_reported and merged:
            if n == parent:
                stdout_write("ticket #%s already landed\n" % n)
            ticket_reclaim_close(gh, n, parent)
            ticket_reclaim_remove(checkout, facts)
        elif is_reported and facts.worktree == WORKTREE:
            BoundCheckout.at(git, facts.path).discard("ticket #" + n)
            status = subshell(lambda: ticket_merge(checkout, n))
            if status == 3:
                stdout_write("conflict %s\n" % n)
                sys.exit(3)
            if status != 0:
                die("ticket #%s: could not merge its branch" % n)
            stdout_write("merged ticket #%s\n" % n)
            ticket_reclaim_close(gh, n, parent)
            ticket_reclaim_remove(checkout, facts)
        else:
            ticket_reclaim_remove(checkout, facts)
            ticket_report_remove(directory, n)
            stdout_write("discarded ticket #%s\n" % n)


# The ops this noun runs that read the checkout's git, each taking the
# arguments after the op, the gh adapter's maker, the checkout's handle
# (BoundCheckout) and the environment, and returning nothing.
GIT_VERBS: Dict[str, Callable[[List[str], Callable[[], object], BoundCheckout,
                               Mapping[str, str]], None]] = {
    "close": ticket_close,
    "merge": _merge,
    "reclaim": ticket_reclaim,
}


# The ops this noun runs that read none of the checkout's git themselves -
# those that reach GitHub read only its origin, through the Repo pin run
# hands the gh adapter's maker - each taking the arguments after the op, the
# gh adapter's maker and the checkout's handle (BoundCheckout), reading the
# checkout's files at its directory, and returning its exit code (None for 0).
VERBS: Dict[str, Callable[[List[str], Callable[[], object], BoundCheckout],
                          Optional[int]]] = {
    "publish": ticket_publish,
    "next": ticket_next,
    "list": ticket_list,
    "parent": ticket_parent,
    "report": ticket_report,
    "exists": _exists,
    "block": _block,
    "unblock": _unblock,
    "retire": _retire,
    "reset": _reset,
}


def run(argv: List[str], context: RunContext, gh=None) -> int:
    """`orch.sh ticket <op> ...` in the run's context <context>: the real gh
    adapter unless a test hands in another."""
    git, env = context.git, context.env
    checkout = BoundCheckout.of(context)
    # The checkout's Repo, resolved once and memoised, for every gh call the
    # op makes; the adapter itself is made at the op's first GitHub call.
    gh_of = adapter_of(gh, env, pin=RepoPin(env, git))
    op = argv[0] if argv else ""
    git_verb = GIT_VERBS.get(op)
    if git_verb is not None:
        git_verb(argv[1:], gh_of, checkout, env)
        return 0
    verb = VERBS.get(op)
    if verb is None:
        die("unknown ticket op: %s (want %s)" % (op or "<none>", OPS))
    code = verb(argv[1:], gh_of, checkout)
    return 0 if code is None else code
