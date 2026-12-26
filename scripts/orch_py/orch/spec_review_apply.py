"""The spec-review noun's apply verb, whole: its one entry, apply(), which
orch/spec_review.py's run dispatches to as it does check, wait and prompt,
and behind it the usage line, the one option table, the options record, the
argument parse and checks, --resume's re-parse and saved-answer read, and the
run, served by orch/spec_review_batch.py and orch/spec_review_tickets.py as
the noun is. Here a round's answer is applied, the tickets
followed, the body published when it changed, any retire run, and the
changelog written to <dir>/changelog.md, posted, and appended to the
review-wide settled file, as the bash spec-review module had them, with its
messages, exit codes and order of checks - save seven messages and ten
things it does. Of the messages, two are
of refusals new since the bash cutover (#4751): a rerun on a complete round,
and on a stranded one whose writes landed with no saved answer to resume
them - bash refused both already, through its non-empty applied.log guard.
The third is a missing <dir> given with a trailing slash: apply and apply
--resume make the round with Round.given, so they die `no such directory:
<dir>` without the slash, where bash named <dir> as given. Two are
Round.write_group's, for a group of edges whose write failed or landed
unrecorded: each names every edge that write carried, joined by `; `,
where bash wrote, and named, one edge at a time. The last two are the batch
parser's, reworded for the `@@ blocker` line: a consolidation item `cites no
@@ comment or @@ blocker`, and a `@@ quote` `must follow @@ comment or @@
blocker`, where bash named the `@@ comment` alone.

The ten things it does: a batch, lens, tickets.md or reasons file, or an
applied.log, that exists but cannot be read is refused by its path, where bash
left the others to the shell's own error and took applied.log as recording
nothing; an anchor that matches at two
overlapping places is refused, where bash took it; --issue and each issue
number in tickets.md - an `@@ item`'s ticket, its `by` number, an `@@ closed`
number - are read in canonical form, 012 as 12, where bash kept each as
written, refused a ticket 012 as none of the breakdown's, and did not see that
`block 012 by 12` has a ticket block itself; the edges go as one transaction
per ticket and kind, removals first, where bash wrote each on its own in
tickets.md's order; a resume decides its retire from applied.log and the saved
answer, and is ended by a tickets.md that cannot be read or by a retire's lost
copy of its ticket reasons, where bash, until applied.log recorded the retire,
read the live breakdown; a resume refuses as unreadable a saved answer holding
bash's `$'...'` quoting, which bash wrote for an argument with a control
character in it, or with a non-ASCII one in the C locale, and resumed from
(Round.load_answer); an issue of another repository, whose bare number bash
took as one of this repo's, is no ticket of the breakdown, so an item naming
its number is refused and a retire leaves it linked, and as a ticket's blocker
it ends a `block` or `unblock` item with a message bash never had; the
breakdown's sub-issue listing is read once, and the checks of the tickets, of
their edges and of a retire go by it, where bash read GitHub again for each, a
failed read ending the run; a line that opens with an inline span in three
backticks opens no code fence, so a heading below it is found, and a body whose
last fence never closes has it closed before a `## Blocked by` section is
appended, where bash read the one as a fence and appended inside the other; and
a ticket's rewritten body and a retirement's comment are held in memory, so
bash's deaths over a temp file for them are gone. What a gh failure's reason
says apart from bash, orch/autopilot.py names.

Outside both counts is the batch's `@@ blocker` line, which the bash noun
never had: the refusals of its malformed reference and of its missing quote,
and the ` (blocker <reference>)` a changelog line ends with when its item
cites one.

Every check runs before the first write, so a refusal changes nothing; every
accepted edit is applied to the body as first fetched, <dir>/spec.fetched.md,
so a rerun never applies one twice. With an accepted edit and a ticket
breakdown but no --tickets the run pauses, exit 3, before any GitHub write,
printing the breakdown's kind; the session drafts tickets.md and runs apply
again with --tickets (orch/spec_review_tickets.py). Under autopilot a
round's fundamental items are held back (orch/spec_round.py's Round.hold): the
first run writes fundamental.md and exits 0, the run after the reply applies
the whole batch.

The GitHub writes go in a fixed order - ticket text edits, then edges, then
the body, then the retire, then the changelog comment - each through the
round directory's owner, orch/spec_round.py's Round.write, which appends its
label to <dir>/applied.log once it lands and owns applied.log's reads. The
edges go as one transaction per ticket and kind, removals before additions,
through Round.write_group, which appends one label per edge. The
labels are the ones the deleted bash spec_review_write used, word for word,
so a log bash wrote before the noun's cutover resumes here.
The answer is saved (Round.save_answer) before the first write, so `apply
<dir> --resume --round <k>/<n>` reruns a dead apply with it, skipping the
writes applied.log records; with the changelog comment landed only the
round's local tail runs (Round.complete). With an accepted edit, a resume
takes its retire decision from applied.log and the saved answer, never from
the live breakdown, which the retire itself erases. When applied.log records
the retire, the resume takes no live read of the breakdown and takes the
ticket step in full, without running the retire again: it dies when
tickets.md, or the --ticket-reasons copy of a saved answer that has one, is
missing, cannot be read or is refused. With no retire logged, the saved
--tickets answer decides: when it resolves to a retire against tickets.md,
and its --ticket-reasons copy, if it has one, is not refused, the resume takes
the ticket step as a retire and runs the retire. Deciding from the saved
answer dies when a file it needs is lost: a tickets.md that exists but cannot
be read, or a saved retire's --ticket-reasons copy, missing or unreadable. Any
other resume with an accepted edit and no retire logged, one whose tickets.md
is missing or refused, or whose --ticket-reasons copy is refused, included,
reads the live breakdown as a fresh run does. A resume with no accepted edit
takes no ticket step, as a fresh run takes none.

Flow mode, chosen by a missing --issue, takes the issue from one read of the
Flow state reader and refuses a done flow before any write. Either mode
writes the body and the comment through the in-process issue noun's update
and comment, the ticket writes through orch/ticket.py.
"""
from __future__ import annotations

import os
import re
from typing import Callable, Dict, List, Mapping, NamedTuple, Optional, Sequence, Tuple

from orch import ticket
from orch.autopilot_session import autopilot_active
from orch.common import (canonical_number, capture, die, err_line, lines_of, plain_number,
                         read_existing_or_die, read_raw, stdout_write, text_file_write)
from orch.flow_state import flow_state_file, require_issue
from orch.gh import SubIssue
from orch.issue import Issue
from orch.marked_comment import marked_comment_write
from orch.spec_review_batch import (SPEC_REVIEW_LENSES, TITLES, Violations, decline_reason,
                                    lens_state_line, one_line, reasons_read, validate)
from orch.spec_review_tickets import (TICKETS_NO_BREAKDOWN, TICKETS_NO_EDIT, TicketAnswer,
                                      TicketItem, Tickets, tickets_answer, tickets_follow,
                                      tickets_lines, tickets_parse)
from orch.spec_round import (ROUND_APPLIED_LOG, ROUND_APPLY_ANSWER, ROUND_BATCH,
                             ROUND_CHANGELOG, ROUND_COMPLETE, ROUND_SPEC, ROUND_TICKETS, Round,
                             RoundState, count_parse, label_changelog, label_retire)

_USAGE = (
    "usage: orch.sh spec-review apply <dir> <answer> --round <k>/<n> [--reasons <file>]"
    " [--tickets <answer> [--ticket-reasons <file>]] [--issue <n>] [--unattended]"
    " [--host-fallbacks <file>] | orch.sh spec-review apply <dir> --resume --round <k>/<n>")


class _ValueOption(NamedTuple):
    """A value option's row: the _Options attribute it sets, and whether its
    value is a file the saved answer copies into the round directory."""
    attribute: str
    file: bool


# apply's options that take a value, each declared once.
_VALUE_OPTIONS = {
    "--round": _ValueOption("round", file=False),
    "--reasons": _ValueOption("reasons", file=True),
    "--issue": _ValueOption("issue", file=False),
    "--host-fallbacks": _ValueOption("hosts_file", file=True),
    "--tickets": _ValueOption("ticket_answer", file=False),
    "--ticket-reasons": _ValueOption("ticket_reasons", file=True),
}

# The value options the saved answer copies (Round.save_answer).
_FILE_OPTIONS = tuple(name for name, row in _VALUE_OPTIONS.items() if row.file)


class _Options(NamedTuple):
    """apply's arguments: <saved> the ones the saved answer keeps, in the
    order given. The parse fills them as given; the checks return them
    finished, the issue canonical."""
    directory: str
    answer: str
    have_answer: bool
    unattended: bool
    saved: List[str]
    round: str
    reasons: str
    issue: str
    hosts_file: str
    ticket_answer: str
    ticket_reasons: str


def _local_write(path: str, text: str) -> None:
    """<text> written to <path>, exactly, before any GitHub write - so a
    failure dies saying none was made."""
    text_file_write(path, text, "could not write %s - nothing written to GitHub" % path)


def _item_sections(item) -> List[str]:
    """The changelog sections an item is recorded under - its group's
    (Fidelity for contradicts-the-plan), every lens its findings cite, and
    Consolidation when it cites a comment or a blocker."""
    sections = ["fidelity" if item.group == "contradicts-the-plan" else item.group]
    sections += [finding.lens for finding in item.findings]
    if item.comments or item.blockers:
        sections.append("consolidation")
    return sections


def _quotes(batch, item) -> str:
    """An item's findings, then its comments' and its blockers' quotes, each
    word for word on one line, in double quotes, joined by " / "."""
    texts = [batch.finding_text(f.lens, f.k) for f in item.findings]
    texts += [cited.quote for cited in item.comments + item.blockers]
    return " / ".join('"%s"' % one_line(text) for text in texts)


def _blockers_tail(item) -> str:
    """What every changelog line of an item citing a blocker ends with - `
    (blocker <reference>)`, each reference once; "" when it cites none."""
    references = list(dict.fromkeys(blocker.reference for blocker in item.blockers))
    return " (blocker %s)" % ", ".join(references) if references else ""


def _item_line(batch, index: int, item, disposition, reasons: Dict[int, str],
              unattended: bool) -> str:
    """An item's changelog line, ending with the blockers it cites."""
    return (_disposition_line(batch, index, item, disposition, reasons, unattended)
            + _blockers_tail(item))


def _disposition_line(batch, index: int, item, disposition, reasons: Dict[int, str],
                      unattended: bool) -> str:
    """What the answer did with an item. An applied item reads `- (<n>)
    <summary>`, minor or material alike (#1352)."""
    n = item.n
    if disposition.disposition == "applied":
        return "- (%s) %s" % (n, item.summary)
    if disposition.disposition == "taken":
        label = item.option(disposition.taken).label
        if unattended:
            return "- decision (%s): took %s - %s, as recommended" % (n, disposition.taken, label)
        return "- (%s) decision: took %s - %s" % (n, disposition.taken, label)
    if disposition.disposition == "declined":
        reason = decline_reason(reasons, index, disposition.as_recommended, item.arg)
        if item.group == "contradicts-the-plan":
            reason = "spec departs from the plan: " + reason
        return "- (%s) %s - %s" % (n, _quotes(batch, item), reason)
    if disposition.disposition == "undecided":
        return "- (%s) %s - left undecided" % (n, _quotes(batch, item))
    return "- (%s) resolved by (%s)" % (n, item.resolved)


def _changelog(result, reasons: Dict[int, str], round_arg: str, unattended: bool,
              tickets_section: str, hosts: str) -> str:
    """The round's changelog, from the validated batch, its dispositions and
    the reasons: the spec-review marked comment's line, `Round <k> of <n>`,
    one section per lens and Consolidation, then Tickets and any host
    fallbacks - its trailing newlines dropped."""
    batch = result.batch
    k, _, n = round_arg.partition("/")
    out = marked_comment_write("spec-review") + "Round %s of %s\n" % (k, n)
    if unattended:
        out += "Unattended spec review, run from a quick implementation: applied as recommended.\n"
    for section in ("consolidation",) + SPEC_REVIEW_LENSES:
        out += "\n### %s\n" % TITLES[section]
        if section != "consolidation" and batch.lens(section).state != "ran":
            out += lens_state_line(batch.lens(section)) + "\n"
            continue
        lines = [_item_line(batch, i, item, result.dispositions[i], reasons, unattended) + "\n"
                 for i, item in enumerate(batch.items) if section in _item_sections(item)]
        out += "".join(lines) or "None\n"
    out += "\n### Tickets\n%s\n" % tickets_section
    if hosts:
        out += "\n**Host fallbacks:** %s\n" % hosts
    return out.rstrip("\n")


def _option_value(args: List[str], i: int) -> str:
    """The value after the option at <args>[<i>]; dies `<option> needs a
    value (<usage>)` when none, or an empty one, follows it."""
    if i + 1 >= len(args) or not args[i + 1]:
        die("%s needs a value (%s)" % (args[i], _USAGE))
    return args[i + 1]


def _parse(args: List[str]) -> _Options:
    """apply's arguments as given, refusing a missing value, an unknown
    option and a third positional argument."""
    values = {row.attribute: "" for row in _VALUE_OPTIONS.values()}
    directory = answer = ""
    have_answer = unattended = False
    saved: List[str] = []
    i = 0
    while i < len(args):
        arg = args[i]
        if arg in _VALUE_OPTIONS:
            value = _option_value(args, i)
            saved += [arg, value]
            values[_VALUE_OPTIONS[arg].attribute] = value
            i += 2
            continue
        if arg == "--unattended":
            unattended = True
            saved.append(arg)
            i += 1
            continue
        # An override answer may begin with -, as -4: before <dir> any leading
        # dash makes an unknown option, after it only a double one - one dash
        # is stripped first, so a single dash starts the answer.
        option_like = arg if not directory else (arg[1:] if arg.startswith("-") else arg)
        if option_like.startswith("-"):
            die("unknown option: %s (%s)" % (arg, _USAGE))
        if not directory:
            directory = arg
        elif not have_answer:
            answer, have_answer = arg, True
            saved.append(arg)
        else:
            die(_USAGE)
        i += 1
    return _Options(directory=directory, answer=answer, have_answer=have_answer,
                    unattended=unattended, saved=saved, **values)


def _checked(options: _Options) -> _Options:
    """<options> checked, in order, and returned finished: the issue, when
    given, canonical."""
    if not options.directory or not options.have_answer:
        die(_USAGE)
    if not options.round:
        die("--round <k>/<n> is required (%s)" % _USAGE)
    count_parse(options.round)
    issue = options.issue
    if issue and not plain_number(issue):
        die("--issue must be a plain issue number, got: " + issue)
    if issue:
        issue = canonical_number(issue)
    ticket_answer = options.ticket_answer
    if ticket_answer not in ("", "recommended", "all", "none", "retire") and re.search(
            r"[^0-9, ]", ticket_answer):
        die("--tickets wants recommended, all, none, retire or a list such as 1, 3, got: "
            + ticket_answer)
    if options.ticket_reasons and not ticket_answer:
        die("--ticket-reasons goes with --tickets: it holds the ticket answer's decline reasons")
    if options.unattended:
        if not issue:
            die("--unattended needs --issue: an unattended spec review is a standalone one")
        if options.answer != "recommended":
            die("--unattended takes only the answer recommended, got: " + options.answer)
        if ticket_answer not in ("", "recommended"):
            die("--unattended takes only --tickets recommended, got: " + ticket_answer)
    return options._replace(issue=issue)


def _saved_answer(directory: str) -> Tuple[Round, List[str]]:
    """`apply <dir> --resume`'s round, made by Round.given from <directory>,
    and the answer the dead apply saved in it; dies when it holds no apply
    to resume."""
    this_round = Round.given(directory)
    if this_round.state() is not RoundState.APPLYING:
        die("--resume: %s holds no %s - there is no apply to resume; run apply with its answer"
            % (this_round.directory, ROUND_APPLY_ANSWER))
    return this_round, this_round.load_answer()


def _resume_args(given: List[str]) -> Tuple[Round, str, List[str]]:
    """`apply <dir> --resume --round <k>/<n>`'s arguments, after their own
    checks: the Round the saved answer resolves, the --round value given, and
    the arguments the dead apply saved."""
    directory = round_arg = ""
    i = 0
    while i < len(given):
        arg = given[i]
        if arg == "--round":
            round_arg = _option_value(given, i)
            i += 2
        elif arg.startswith("-"):
            die("--resume takes only <dir> and --round <k>/<n>, got: %s (%s)" % (arg, _USAGE))
        else:
            if directory:
                die(_USAGE)
            directory = arg
            i += 1
    if not directory or not round_arg:
        die(_USAGE)
    this_round, saved = _saved_answer(directory)
    return this_round, round_arg, saved


def _hosts(path: str) -> str:
    """The --host-fallbacks file's text on one line."""
    if not os.path.isfile(path):
        die("--host-fallbacks file not found: " + path)
    text = read_raw(path)
    if text is None:
        die("--host-fallbacks file is unreadable: " + path)
    hosts = one_line(text.replace("\x00", "").rstrip("\n"))
    if not hosts:
        die("--host-fallbacks file is empty: " + path)
    return hosts


def _flow_issue(root: str, env: Mapping[str, str]) -> str:
    """The active flow's issue, from one read of its phase and issue;
    refusing a done flow before any write."""
    state = require_issue(flow_state_file(root), env, ("phase",))
    if state["phase"] == "done":
        die("the flow on issue #%s is done - spec-review apply acts only on an active flow's"
            " issue; for another issue use --issue <n>" % state["issue"])
    return state["issue"]


def _held_blocks(result) -> str:
    """The held-back items' blocks in the batch grammar, behind the batch's
    `@@ lens` lines, from the batch file as validate read it: every line
    newline-ended, as grep and awk print them."""
    held = {item.n for item in result.batch.items if item.fundamental}
    lines = lines_of(result.batch_text)
    lens_lines = [line + "\n" for line in lines if line.startswith("@@ lens ")]
    item_lines = []
    keep = False
    for line in lines:
        if line.startswith("@@ item "):
            fields = re.split(r"[ \t]+", line.strip(" \t"))
            keep = len(fields) > 2 and fields[2] in held
        if keep:
            item_lines.append(line + "\n")
    return "".join(lens_lines + item_lines)


def _refuse_unrunnable(this_round: Round, round_count: str) -> None:
    """apply without --resume runs only on an open or waiting round: dies
    naming any other state of <this_round>, before any write; <round_count>
    is the run's `<k>/<n>`, for the resume it points to."""
    directory = this_round.directory
    round_state = this_round.state()
    if round_state is RoundState.APPLYING:
        die("%s holds the answer of an apply that died - run spec-review apply %s --resume"
            " --round %s to resume it"
            % (this_round.path(ROUND_APPLY_ANSWER), directory, round_count))
    if round_state is RoundState.COMPLETE:
        die("%s holds %s - this round's answer is applied and its changelog posted; run the"
            " next round, if the review has one" % (directory, ROUND_COMPLETE))
    if round_state is RoundState.STRANDED:
        die("%s records writes that already landed: %s, but no saved answer resumes them"
            " and no %s closes the round - apply refuses to run again; start the round over"
            " in a fresh round directory"
            % (this_round.path(ROUND_APPLIED_LOG), this_round.landed(), ROUND_COMPLETE))


class _TicketStep(NamedTuple):
    """The ticket step's checked input: tickets.md parsed, the --tickets
    answer taken against it, and that answer's decline reasons."""
    items: Tickets
    taken: TicketAnswer
    reasons: Dict[int, str]


def _tickets_taken(tickets_text: str, answer: str) -> Tuple[Tickets, TicketAnswer]:
    """<tickets_text>, tickets.md's, parsed, and the --tickets <answer> taken
    against it: dies when the text does not parse or the answer does not fit
    it."""
    items = tickets_parse(tickets_text, Violations(collect=False))
    return items, tickets_answer(items, answer)


def _ticket_reasons_read(path: str, items: Tickets, taken: TicketAnswer) -> Dict[int, str]:
    """The decline reasons of the --ticket-reasons file <path>, none when it
    is empty: dies when the file does not fit <items> and the answer <taken>
    against them."""
    return reasons_read(
        "--ticket-reasons", path, [item.n for item in items.items],
        [taken.dispositions.get(i) == "declined" for i in range(len(items.items))],
        "ticket item", ROUND_TICKETS, "the --tickets answer")


def _ticket_step(tickets_text: str, options: _Options) -> _TicketStep:
    """The ticket step's own checks, which read no GitHub: dies when
    <tickets_text>, tickets.md's, does not parse, or when the --tickets answer
    or the --ticket-reasons file does not fit it."""
    items, taken = _tickets_taken(tickets_text, options.ticket_answer)
    return _TicketStep(items, taken, _ticket_reasons_read(options.ticket_reasons, items, taken))


def _saved_retire(this_round: Round, options: _Options) -> bool:
    """Whether a resume's saved answer, <options>, resolves to a retire
    against <this_round>'s tickets.md. A dead run that took a ticket step
    passed _ticket_step before it saved its answer, so a tickets.md that is
    missing, or that _ticket_step refuses, means it took none: no retire, and
    the refusal is dropped. A tickets.md that cannot be read dies, as it says
    nothing of what the dead run did; so does a retire's --ticket-reasons
    copy, missing or unreadable."""
    tickets_file = this_round.path(ROUND_TICKETS)
    if not options.ticket_answer or not os.path.isfile(tickets_file):
        return False
    tickets_text = read_existing_or_die(tickets_file)
    parsed, _, code = capture(lambda: _tickets_taken(tickets_text, options.ticket_answer))
    if code != 0:
        return False
    items, taken = parsed
    if not taken.retire:
        return False
    # Read outside the capture below, where a lost copy would pass for a
    # refused one.
    if options.ticket_reasons:
        read_existing_or_die(options.ticket_reasons)
    _, _, reasons_code = capture(
        lambda: _ticket_reasons_read(options.ticket_reasons, items, taken))
    return reasons_code == 0


def _write_edges(this_round: Round, applied: Sequence[TicketItem], gh_of: Callable[[], object],
                 issue: str, listing: Optional[Sequence[SubIssue]]) -> None:
    """The edge items of <applied> written, each kind's edges on one ticket as
    one `ticket unblock` or `ticket block` transaction, each edge under its
    own applied.log label. Every removal runs before any addition, so no edge
    set on the way holds a cycle the final one does not. <listing> is the
    sub-issue listing of <issue>'s breakdown."""
    # An edge write trusts the checks tickets_follow made against the listing:
    # it checks them again against that listing, reading nothing.
    parent = None if listing is None else issue
    for kind, change in (("unblock", ticket.ticket_unblock), ("block", ticket.ticket_block)):
        edges = [item for item in applied if item.kind == kind]
        for t in dict.fromkeys(item.t for item in edges):
            blockers = [item.b for item in edges if item.t == t]
            labels = ["%s #%s by #%s" % (kind, t, b) for b in blockers]
            blocker_of = dict(zip(labels, blockers))

            def change_unwritten(unwritten: List[str]) -> None:
                unwritten_blockers = ",".join(blocker_of[label] for label in unwritten)
                change(gh_of(), t, unwritten_blockers, parent=parent, listing=listing)

            this_round.write_group(labels, change_unwritten)


def _run(options: _Options, this_round: Round, resume: bool, gh_of: Callable[[], object],
         git, env: Mapping[str, str], root: str) -> int:
    """apply's run on its finished <options> and the Round of its round
    directory, <this_round>: the round's checks, the answer validated and
    applied, the ticket step and the GitHub writes - its exit code, 3 for the
    ticket pause. <resume> is a --resume run's; <gh_of> answers the run's one
    gh adapter, made at its first call."""
    issue, ticket_answer = options.issue, options.ticket_answer
    if not resume:
        _refuse_unrunnable(this_round, options.round)
    # An autopilot round's two runs (orch/spec_round.py's Round.hold): the
    # first holds the fundamental items back and writes nothing else, the run
    # after the reply, finding fundamental.md, applies the whole batch.
    autopilot_run = ""
    if autopilot_active(env):
        autopilot_run = "resume" if this_round.held() else "hold"
    hosts = _hosts(options.hosts_file) if options.hosts_file else ""
    flow = not issue
    if flow:
        issue = _flow_issue(root, env)

    changelog_file = this_round.path(ROUND_CHANGELOG)
    # The changelog comment landed: only the local tail is left.
    if resume and this_round.logged(label_changelog(issue)):
        this_round.require(ROUND_CHANGELOG)
        settled_log = read_raw(changelog_file)
        if settled_log is None:
            die("could not read %s - every GitHub write landed: %s"
                % (changelog_file, this_round.landed()))
        this_round.complete(settled_log.replace("\x00", "").rstrip("\n"))
        return 0
    this_round.require(ROUND_SPEC)
    this_round.require(ROUND_BATCH)
    spec_file = this_round.path(ROUND_SPEC)
    this_round.take_base(ROUND_SPEC)
    fetched_spec_file = this_round.path(this_round.fetched_file(ROUND_SPEC))
    # Each ticket file's fetched copy, taken by the first run that finds the
    # file - the --tickets rerun, as the session fetches tickets after the
    # pause.
    for t in this_round.ticket_numbers():
        this_round.take_base(this_round.ticket_file(t))

    # Every anchor checked against the fetched copy, and every accepted one
    # applied to it; the first problem refuses the batch.
    result = validate(this_round, fetched_spec_file, Violations(collect=False), env,
                      options.answer, autopilot_run)
    if result.problems:
        die(result.problems[0] + " - nothing applied, nothing written")
    batch = result.batch
    if autopilot_run == "hold" and any(item.fundamental for item in batch.items):
        this_round.hold(_held_blocks(result))
        return 0
    reasons = reasons_read("--reasons", options.reasons, [item.n for item in batch.items],
                           [result.dispositions[i].disposition == "declined"
                            for i in range(len(batch.items))],
                           "item", ROUND_BATCH, "the answer")

    # The ticket step's entry: only an applied edit can leave a ticket behind.
    text, changed = result.text, result.text != result.fetched
    tickets_section = TICKETS_NO_EDIT
    kind, breakdown = "", changed
    # The breakdown's one sub-issue listing this run reads: the ticket-item
    # checks and every edge write check against it, and the retire retires
    # the tickets it holds. None when no breakdown check ran.
    listing = None
    copies: Dict[str, object] = {}
    ticket_items = None
    # A resume's retire is decided from applied.log or the saved answer, never
    # from the live breakdown: the dead run's retire erases that before
    # applied.log records it. The retire then reads its own listing.
    keeps_retire = changed and resume and (
        this_round.logged(label_retire(issue)) or _saved_retire(this_round, options))
    if changed and not keeps_retire:
        found, err, code = capture(lambda: ticket.ticket_breakdown(gh_of(), issue))
        if code == 0:
            kind, listing = found
            if kind is None:
                code = 1
        if code == 1:
            tickets_section, breakdown = TICKETS_NO_BREAKDOWN, False
        elif code != 0:
            die("ticket exists #%s exited %d: %s - nothing written" % (issue, code, err_line(err)))
    if breakdown:
        if not ticket_answer:
            # The pause: the session drafts the ticket items and runs apply
            # again.
            _local_write(spec_file, text)
            this_round.clear_answer()
            stdout_write(kind + "\n")
            return 3
        tickets_file = this_round.path(ROUND_TICKETS)
        if not os.path.isfile(tickets_file):
            die("%s not found in %s - --tickets answers the ticket items it holds"
                % (ROUND_TICKETS, this_round.directory))
        ticket_items, taken, ticket_reasons = _ticket_step(
            read_existing_or_die(tickets_file), options)
        followed = tickets_follow(gh_of(), ticket_items, taken, this_round, text, kind, issue,
                                  listing)
        text, copies = followed.body.text, followed.copies
        tickets_section = tickets_lines(ticket_items, taken, ticket_reasons)
    _local_write(spec_file, text)
    for t, copy in copies.items():
        _local_write(this_round.path(this_round.ticket_file(t)), copy.text)

    # The answer saved before the first GitHub write, for --resume to rerun; a
    # resumed run keeps the file it was resumed from.
    if not resume:
        this_round.save_answer(_FILE_OPTIONS, options.saved)
    log = _changelog(result, reasons, options.round, options.unattended, tickets_section, hosts)
    _local_write(changelog_file, log + "\n")

    issues = Issue(gh_of(), git, env)
    # Ticket text edits, then edges, then the body, then the retire: a ticket's
    # text edit before its edge, whose ## Blocked by rewrite reads the edited
    # body back; a collapsed ## Ticket edit inside the body; a retire after it.
    applied = [] if ticket_items is None else [
        item for i, item in enumerate(ticket_items.items) if taken.applied(i)]
    done = []
    for item in applied:
        if item.kind == "ticket" and item.t not in done:
            done.append(item.t)
            this_round.write("ticket #%s's body" % item.t, lambda: issues.update(
                [item.t, this_round.path(this_round.ticket_file(item.t))]))
    _write_edges(this_round, applied, gh_of, issue, listing)
    if changed:
        this_round.write("the body of issue #" + issue,
                         lambda: issues.update([issue, spec_file]))
    if ticket_items is not None and taken.retire:
        this_round.write(label_retire(issue), lambda: ticket.ticket_retire(
            gh_of(), issue, root, listing=listing))
    this_round.write(label_changelog(issue),
                     lambda: issues.comment([issue, changelog_file]))
    this_round.complete(log)
    return 0


def apply(argv: List[str], gh_of: Callable[[], object], git, env: Mapping[str, str],
          root: str) -> int:
    """`spec-review apply <dir> <answer> --round <k>/<n> [--reasons <file>]
    [--tickets <answer> [--ticket-reasons <file>]] [--issue <n>]
    [--unattended] [--host-fallbacks <file>]`, or `spec-review apply <dir>
    --resume --round <k>/<n>`: its exit code, 3 for the ticket pause. <gh_of>
    answers the run's one gh adapter, made at its first call. A fresh run
    resolves its round directory after every argument check, a resume at its
    saved-answer read, before the saved arguments are parsed."""
    resume = "--resume" in argv
    given = [arg for arg in argv if arg != "--resume"]
    if not resume:
        options = _checked(_parse(given))
        this_round = Round.given(options.directory)
        return _run(options, this_round, resume=False, gh_of=gh_of, git=git, env=env,
                    root=root)
    this_round, resumed_round, saved = _resume_args(given)
    parsed = _parse([this_round.directory] + saved)
    if resumed_round != parsed.round:
        die("--resume --round %s: the saved answer in %s is for round %s"
            % (resumed_round, this_round.directory, parsed.round))
    return _run(_checked(parsed), this_round, resume=True, gh_of=gh_of, git=git, env=env,
                root=root)
