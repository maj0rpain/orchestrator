"""The handoff noun - `orch.sh handoff <path|post|fetch|validate|section>`,
its contract as the bash cmd_handoff had it, the bash module gone at the
noun's cutover - and the handoff concept the other nouns read: the section
readers (section_body and section_count, below) - the lines under a heading,
and how many times a heading stands outside any code fence - and handoff
validation (handoff_required, host_fallbacks_required), its rule stated over
a text (handoff_report_text, handoff_check_text), with the path forms that
read a file once and call it (handoff_report, handoff_check, and
handoff_read_checked, which answers the text it checked too), pinned by
tests/test_handoff_report.py's golden handoffs, with the plan's `## Autopilot`
block report (autopilot_block_report) and its value reader
(autopilot_block_values), which the autopilot noun's rounds and budget read.
And the posts of a handoff as a marked comment, each taking the handoff's
text, never a path: handoff_comment_post, which `handoff post` and the
autopilot tick's minimal plan make, and handoff_comment_post_url, the plan
comment's post `autopilot start` makes, its URL answered. The handoffs a step
back to a phase makes stale, which the redo noun retires, are orch/phases.py's
query, handoffs_written_from.

One parser, sections_of, owns how a text becomes headed sections: it splits
the text into lines once, drops one trailing CR from each - so a comment
edited on the web, a CRLF file or PR comment reads as its LF twin - and
fence-scans the lines once, collecting each `## ` heading's occurrence count
and body lines. Every heading read here reads from one parse: the handoff
report, which shares its parse with the `## Autopilot` block report, the
block's value reader, `handoff section`, and section_body and section_count,
thin readers over the parser that the review-pass and ticket nouns and the
review-record and known-items modules call. The comment copy (handoff_comment_write) stays
the comment's body byte for byte, CRs included: the CR rule lives in the
reader alone.

A line inside a code fence (orch.markdown.fenced), its delimiters included, is
never a heading: it neither opens nor closes a section, and inside an open
one it is part of the body.

The phase table, the one statement of the flow's phases' order and of what
each one consumes, and its queries live in orch/phases.py; this module reads
a handoff's sections from it by the handoff's name (handoff_sections) for
the required sections, a row's handoff for the handoff name check and
handoff_file_for, and the handoffs due from it (handoffs_due) for the comment
store's fetch of them.

The Handoff store is an adapter pair, picked once by handoff_store, the one
place the choice is made: FileStore, the handoff directory's files, and in
an autopilot session CommentStore, marked comments on the recorded issue,
read once and copied to the scratch directory to be read as files. Both
answer the same nine methods, and none takes the flow's issue: it is bound
once, when handoff_store makes the store - the issue a caller passes, the
one it already holds, else recorded_issue's read of the flow state, made at
most once and only when a method first needs it. The file store never reads
it. Doctor's handoff check reads through ready, fetch_due, fetched and
doctor_missing; the phase noun's advance through read, the dying read, and
invalid, the invalid-handoff refusal; the review noun's `review known-items`
through read_many, the dying read of several handoffs, the issue's comments
read once, which read delegates to; `handoff path` and the spec-review
noun's prompt, which takes the plan handoff from it, through path; and the
redo noun sets the stale handoffs aside through retire, which in the file
store moves them into a labelled folder and in the comment store reads the
issue's comments once, then posts a retired marked comment per live handoff,
dying with the names already posted. Readiness, Fetch and Copy are the
answers' enums, each its own type, so one set's answer never equals
another's.
"""
from __future__ import annotations

import enum
import functools
import os
from typing import (Callable, Dict, List, Mapping, NamedTuple, NoReturn, Optional,
                    Sequence, Tuple, Union)

from orch.autopilot_session import autopilot_active
from orch.common import (ORCH_DIR_NAME, die, file_write_atomic, is_positive_int, lines_of,
                         lines_print, move_files_aside, read_existing_or_die, read_raw, rm_f,
                         stdout_write, trim, warn, without_cr)
from orch.flow_state import (flow_state_file, flow_state_get_many, recorded_number,
                             require_issue, require_state_readable, require_value)
from orch.gh import GhFailed, adapter_of, gh_reason
from orch.issue_timeline import (Entry, timeline_body, timeline_die, timeline_handoff, timeline_read,
                                 timeline_read_or_die)
from orch.markdown import fenced
from orch.marked_comment import marked_comment_write
from orch.phases import PHASE_TABLE, handoff_sections, handoffs_due, phase_handoff
from orch.repo import RepoPin

TYPE_CHECKING = False
if TYPE_CHECKING:
    from orch.cli import RunContext

# The text under the marker of the comment that retires a handoff.
RETIRED_TEXT = "Retired by an orchestrator redo: this handoff described work the redo sets aside.\n"


class Section(NamedTuple):
    """One `## ` heading of a text, as sections_of reads it: how many times
    it stands outside any code fence, and the body lines of every such
    occurrence, in order."""
    count: int
    body: List[str]


def sections_of(text: str) -> Dict[str, Section]:
    """The one parser of a text into headed sections: <text> split into lines
    once, one trailing CR dropped from each, fence-scanned once, and each
    unfenced `## ` heading line mapped to its Section. A body runs up to the
    next unfenced `## ` heading; a line in a code fence never opens or closes
    one, and inside an open one it is body."""
    lines = [without_cr(line) for line in lines_of(text)]
    counts: Dict[str, int] = {}
    bodies: Dict[str, List[str]] = {}
    body: Optional[List[str]] = None
    for line, fence in zip(lines, fenced(lines)):
        if not fence and line.startswith("## "):
            counts[line] = counts.get(line, 0) + 1
            body = bodies.setdefault(line, [])
        elif body is not None:
            body.append(line)
    return {heading: Section(counts[heading], bodies[heading]) for heading in counts}


def heading_section(sections: Mapping[str, Section], heading: str) -> Section:
    """The Section of <heading> in the parse <sections>: none, with no body,
    when the heading does not stand in it."""
    return sections.get(heading, Section(0, []))


def section_body(text: str, heading: str) -> List[str]:
    """The lines of <text> under the `## ` line exactly <heading>, up to the
    next `## ` heading - every such section, in order, when the heading
    stands more than once. A thin reader over sections_of, so each line's
    one trailing CR is dropped."""
    return heading_section(sections_of(text), heading).body


def section_count(text: str, heading: str) -> int:
    """The number of lines of <text> exactly equal to the `## ` <heading>
    outside any code fence, each line's one trailing CR dropped. A thin
    reader over sections_of."""
    return heading_section(sections_of(text), heading).count


# The `## Autopilot` block's heading, and its keys in the order its report
# checks them.
AUTOPILOT_HEADING = "## Autopilot"
AUTOPILOT_BLOCK_KEYS = ("Rounds", "Budget")


def _block_values(body: List[str], key: str) -> List[str]:
    """The value of each `<key>: <value>` line of the `## Autopilot` <body>,
    trimmed, in order: a line whose value is blank holds none."""
    prefix = key + ":"
    values = []
    for line in body:
        value = trim(line[len(prefix):]) if line.startswith(prefix) else ""
        if value:
            values.append(value)
    return values


def autopilot_block_values(text: str, key: str) -> List[str]:
    """The value of each `<key>: <value>` line in <text>'s `## Autopilot`
    section, trimmed, in order, from one parse of <text>: a line whose value
    is blank holds none."""
    return _block_values(section_body(text, AUTOPILOT_HEADING), key)


def autopilot_block_report(sections: Mapping[str, Section]) -> Tuple[List[str], int]:
    """The `## Autopilot` block of the plan parsed as <sections>, in
    handoff_report's lines, as bash's autopilot_block_report gave it:
    `ok ## Autopilot`, or one FAIL line per problem with status 1. The block
    is `Rounds` and `Budget`, each one line holding a whole number of 1 or
    more."""
    block = heading_section(sections, AUTOPILOT_HEADING)
    if block.count == 0:
        return ["FAIL missing section: " + AUTOPILOT_HEADING], 1
    lines = []
    for key in AUTOPILOT_BLOCK_KEYS:
        values = _block_values(block.body, key)
        if not values:
            lines.append('FAIL %s has no %s line (want "%s: <n>")'
                         % (AUTOPILOT_HEADING, key, key))
        elif len(values) > 1:
            lines.append("FAIL %s repeats its %s line" % (AUTOPILOT_HEADING, key))
        elif not is_positive_int(values[0]):
            lines.append("FAIL %s %s is %s - it must be a whole number of 1 or more"
                         % (AUTOPILOT_HEADING, key, values[0]))
    if lines:
        return lines, 1
    return ["ok " + AUTOPILOT_HEADING], 0


def handoff_dir(root: str) -> str:
    """The handoff directory of the checkout at <root>."""
    return "%s/%s/handoff" % (root, ORCH_DIR_NAME)


def handoff_scratch_dir(root: str) -> str:
    """Where an autopilot flow fetches a handoff comment to read it as a
    file."""
    return "%s/%s/scratch" % (root, ORCH_DIR_NAME)


def handoff_file_for(phase: str) -> str:
    """The handoff <phase> consumes; dies on a phase with none."""
    handoff = phase_handoff(phase)
    if handoff is None:
        die("no handoff defined for phase: " + phase)
    return handoff


def host_fallbacks_required(state_file: str) -> bool:
    """Whether a handoff must carry `## Host fallbacks`: required unless the
    state file at <state_file> reads and holds no host_fallbacks true. A
    missing state file has no older flow to spare, and one that cannot be
    read - not exactly one JSON object - is never guessed to be one: both
    require the section. Only a readable state from before 1.0.0, with no
    host_fallbacks true, keeps validating without it."""
    state = flow_state_get_many(state_file, ("host_fallbacks",))
    return state is None or state["host_fallbacks"] == "true"


def _required_sections(name: str, state_file: str) -> Optional[List[str]]:
    """The headings the handoff file <name> must hold - its phase table
    row's sections, then `## Host fallbacks` where host_fallbacks_required -
    or None when no row consumes <name>."""
    sections = handoff_sections(name)
    if sections is None:
        return None
    required = ["## " + section for section in sections]
    if host_fallbacks_required(state_file):
        required.append("## Host fallbacks")
    return required


def handoff_required(name: str, state_file: str) -> List[str]:
    """The headings the handoff file <name> must hold, in order, as bash's
    handoff_required printed them; dies on a name no phase table row
    consumes."""
    required = _required_sections(name, state_file)
    if required is None:
        die("unknown handoff file: " + name)
    return required


def _unknown_handoff(name: str) -> Tuple[List[str], int]:
    """The report of a handoff file name no phase table row consumes: no
    lines and status 1, after its line on stderr."""
    warn("unknown handoff file: " + name)
    return [], 1


def handoff_report_text(text: str, state_file: str, env: Mapping[str, str], name: str,
                        autopilot: str = "") -> Tuple[List[str], int]:
    """The single statement of what a valid handoff is: one line per
    required section of the handoff <text>, each `ok <heading>` or `FAIL
    <problem>`, and status 1 when any failed, else 0.
    <name> is the handoff file name the sections are looked up by. The
    plan's `## Autopilot` block (autopilot_block_report) is checked, and
    required, in an autopilot session or when <autopilot> is `autopilot`. A
    name no row consumes is no lines and status 1, after an `orch: unknown
    handoff file` line on stderr - never a death."""
    required = _required_sections(name, state_file)
    if required is None:
        return _unknown_handoff(name)
    sections = sections_of(text)
    lines = []
    for heading in required:
        section = heading_section(sections, heading)
        if section.count == 0:
            lines.append("FAIL missing section: " + heading)
        elif not trim("".join(section.body)):
            lines.append("FAIL empty section: " + heading)
        else:
            lines.append("ok " + heading)
    failed = any(line.startswith("FAIL ") for line in lines)
    if name == "01-plan.md" and (autopilot_active(env) or autopilot == "autopilot"):
        block, block_failed = autopilot_block_report(sections)
        lines += block
        failed = failed or block_failed == 1
    return lines, 1 if failed else 0


def _file_report(path: str, state_file: str, env: Mapping[str, str], name: str,
                 autopilot: str) -> Tuple[List[str], int, Optional[str]]:
    """handoff_report's lines and status, with the text its one read of
    <path> gave: None when it read none, for an unknown name or a file that
    cannot be read."""
    base = name or os.path.basename(path)
    if handoff_sections(base) is None:
        lines, status = _unknown_handoff(base)
        return lines, status, None
    text = read_raw(path)
    if text is None:
        return ["FAIL could not read " + path], 2, None
    lines, status = handoff_report_text(text, state_file, env, base, autopilot)
    return lines, status, text


def handoff_report(path: str, state_file: str, env: Mapping[str, str], name: str = "",
                   autopilot: str = "") -> Tuple[List[str], int]:
    """handoff_report_text's lines and status for the handoff at <path>, as
    bash's handoff_report gave them. <name> is the file's own basename
    unless given: an autopilot scratch file is not named as its handoff. The
    file is read once, after the name is known: one that cannot be read is
    the one line `FAIL could not read <path>` and status 2, while an empty
    one reports its sections as any other."""
    lines, status, _ = _file_report(path, state_file, env, name, autopilot)
    return lines, status


def _report_relay(lines: List[str], show_ok: str) -> None:
    """Prints a report's <lines> on stdout in the aligned `ok    ` /
    `FAIL  ` form: every FAIL line, and the ok lines too when <show_ok> is
    `ok`."""
    shown = []
    for line in lines:
        if line.startswith("ok ") and show_ok == "ok":
            shown.append("ok    %s" % line[3:])
        elif line.startswith("FAIL "):
            shown.append("FAIL  %s" % line[5:])
    lines_print(shown)


def handoff_check_text(text: str, state_file: str, env: Mapping[str, str], name: str,
                       show_ok: str = "", autopilot: str = "") -> int:
    """Checks the handoff <text> and relays handoff_report_text's verdict on
    stdout (_report_relay): its status, 0 for a valid handoff and 1 for an
    invalid one or an unknown <name>. It never dies."""
    lines, status = handoff_report_text(text, state_file, env, name, autopilot)
    _report_relay(lines, show_ok)
    return status


def handoff_read_checked(path: str, state_file: str, env: Mapping[str, str], show_ok: str = "",
                         name: str = "", autopilot: str = "") -> Tuple[int, Optional[str]]:
    """Checks the handoff at <path> and relays the verdict on stdout, as
    handoff_check_text does: its status, and the text its one read gave, so
    a caller posts the very text that was checked. A missing file is one
    FAIL line and status 2, as is one that cannot be read (`FAIL  could not
    read <path>`); an invalid handoff is status 1, a valid one 0. The text
    is None when none was read: a missing or unreadable file, or an unknown
    name. It never dies - the status is the verdict. <name> is
    handoff_report's, <autopilot> handoff_report_text's."""
    if not os.path.isfile(path):
        stdout_write("FAIL  handoff not found: %s\n" % path)
        return 2, None
    lines, status, text = _file_report(path, state_file, env, name, autopilot)
    _report_relay(lines, show_ok)
    return status, text


def handoff_check(path: str, state_file: str, env: Mapping[str, str], show_ok: str = "",
                  name: str = "", autopilot: str = "") -> int:
    """handoff_read_checked's status, for a caller that needs no text, as
    bash's handoff_check gave it."""
    return handoff_read_checked(path, state_file, env, show_ok, name, autopilot)[0]


class Readiness(enum.Enum):
    """A Handoff store's ready answers: ready; not ready, its finding given;
    ready if gh is, which is for the caller to gate."""
    READY = enum.auto()
    NOT_READY = enum.auto()
    READY_IF_GH = enum.auto()


class Fetch(enum.Enum):
    """handoff_comment_fetch_due's answers, a Handoff store's fetch_due's
    too: every due copy fetched; the comments unread, gh's reason given; a
    copy unwritten, its line on stderr."""
    FETCHED = enum.auto()
    COMMENTS_UNREAD = enum.auto()
    COPY_UNWRITTEN = enum.auto()


class Copy(enum.Enum):
    """handoff_comment_write's answers: the copy written; no live comment to
    copy; the copy unwritten, its line on stderr."""
    WRITTEN = enum.auto()
    NO_LIVE_COMMENT = enum.auto()
    UNWRITTEN = enum.auto()


def handoff_comment_write(entries: List[Entry], name: str, path: str) -> Copy:
    """Writes the body of the newest comment tagged for <name> in the
    timeline <entries>, marker stripped, to <path>: WRITTEN; NO_LIVE_COMMENT,
    <path> untouched, when there is none or the newest is retired; UNWRITTEN,
    <path> untouched, after one `orch: could not write <path>` line on stderr,
    when the write fails. Never dies."""
    index = timeline_handoff(entries, name)
    if index is None:
        return Copy.NO_LIVE_COMMENT
    raw = timeline_body(entries, index).rstrip("\n")
    if not file_write_atomic(path, raw + "\n" if raw else ""):
        warn("could not write " + path)
        return Copy.UNWRITTEN
    return Copy.WRITTEN


def handoff_comment_fetch_due(gh, issue: str, phase: str, scratch: str) -> Tuple[Fetch, str]:
    """Clears the scratch copy of every handoff due at <phase>, reads
    <issue>'s comments once and writes each live one to <scratch>:
    (FETCHED, ""); (COMMENTS_UNREAD, gh's reason, "" for an answer that
    does not parse) when the comments cannot be read, leaving no copy;
    (COPY_UNWRITTEN, "") when a copy cannot be written, its line on stderr,
    after the others are written."""
    due = handoffs_due(phase)
    for handoff in due:
        rm_f("%s/%s" % (scratch, handoff))
    entries, reason = timeline_read(gh, issue)
    if entries is None:
        return Fetch.COMMENTS_UNREAD, reason
    status = Fetch.FETCHED
    for handoff in due:
        path = "%s/%s" % (scratch, handoff)
        if handoff_comment_write(entries, _stem(handoff), path) == Copy.UNWRITTEN:
            status = Fetch.COPY_UNWRITTEN
    return status, ""


def _post_failed(name: str, issue: str, failed: GhFailed) -> None:
    """Warns that gh could not post the <name> handoff on issue #<issue>,
    with gh's reason from <failed>."""
    warn("gh could not post the %s handoff on issue #%s: %s"
         % (name, issue, gh_reason(failed.stderr)))


def _handoff_comment(name: str, text: str) -> str:
    """The body of the comment that holds the handoff <text> under <name>'s
    marker."""
    return marked_comment_write("handoff", name) + text


def handoff_comment_post(gh, issue: str, name: str, text: str) -> bool:
    """Posts the handoff <text>, already validated, silently as a new comment on issue #<issue> under <name>'s marker, as bash's
    handoff_comment_post did - the newest tagged comment is the handoff,
    so a post never edits an earlier one. False, after `orch: gh could not
    post the <name> handoff on issue #<issue>: <reason>` on stderr, when the
    post fails."""
    try:
        gh.issue_comment(recorded_number(issue), body=_handoff_comment(name, text))
    except GhFailed as failed:
        _post_failed(name, issue, failed)
        return False
    return True


def handoff_comment_post_url(gh, issue: str, name: str, text: str) -> Optional[str]:
    """Posts the handoff <text>, already validated, as a new comment on issue #<issue> under <name>'s marker, as bash's
    handoff_comment_post_url did, `autopilot start` its one caller: the
    posted comment's URL, "" where gh printed none. None, after `orch: gh
    could not post the <name> handoff on issue #<issue>: <reason>` on
    stderr, when the post fails."""
    try:
        return gh.issue_comment_url(int(issue), body=_handoff_comment(name, text))
    except GhFailed as failed:
        _post_failed(name, issue, failed)
        return None


def _stem(name: str) -> str:
    """The handoff file <name> without its `.md`, as bash's ${name%.md}."""
    return name[:-3] if name.endswith(".md") else name


def handoff_comment_missing(issue: str, stem: str, hint: str = "") -> NoReturn:
    """Dies naming the handoff <stem> (its file name without the `.md`)
    missing from issue #<issue>'s comments, as bash's
    handoff_comment_missing did; a <hint> follows
    ` - post it with handoff post `."""
    die("issue #%s has no %s handoff comment%s"
        % (issue, stem, " - post it with handoff post " + hint if hint else ""))


def _comment_copy_or_die(status: Copy, path: str, issue: str, stem: str, hint: str = "") -> None:
    """Reacts to handoff_comment_write's <status> for a copy to <path>: exits 1
    for UNWRITTEN, a copy not written (its line already on stderr), and with no
    file at <path> dies naming issue #<issue>'s missing <stem> handoff comment,
    as bash handoff_comment_status did."""
    if status == Copy.UNWRITTEN:
        raise SystemExit(1)
    if not os.path.isfile(path):
        handoff_comment_missing(issue, stem, hint)


def handoff_file_retire(label: str, names: Sequence[str], root: str) -> None:
    """Moves each of the handoffs <names> that exists into the handoff
    directory's <label> folder, made only when there is something to move;
    a folder already holding one of them is refused before any move, one
    that merely exists is fine - as bash's handoff_file_retire was. The redo
    spec's late move of the spec markers goes through it too."""
    directory = handoff_dir(root)
    move_files_aside(directory, "%s/%s" % (directory, label), "a retired handoff", names)


def _handoff_comment_retire(gh, issue: str, names: Sequence[str]) -> None:
    """Retires each of the handoffs <names> by posting a newer comment
    tagged retired on issue #<issue>, as bash's handoff_comment_retire was. The
    comments are read once, before any post - a failed read dies with gh's
    reason - and every handoff is decided from that read: one with no
    comment, or whose newest is already retired, posts nothing, so a redo
    that died partway is finished by the next. A post that fails dies naming
    the comments already posted."""
    entries = timeline_read_or_die(gh, issue)
    posted: List[str] = []
    for name in names:
        stem = _stem(name)
        if timeline_handoff(entries, stem) is None:
            continue
        tail = (" - comments posted: %s; the recorded phase is unchanged, so a re-run"
                " retires the rest" % (", ".join(posted) or "none"))
        try:
            gh.issue_comment(recorded_number(issue),
                             body=marked_comment_write("handoff", stem, "retired") + RETIRED_TEXT)
        except GhFailed as failed:
            die("could not retire the %s handoff on issue #%s: %s%s"
                % (stem, issue, gh_reason(failed.stderr), tail))
        posted.append(stem)


def _show_nothing(path: str) -> None:
    """A store's path <show> for a caller that reads the path rather than
    prints it."""


class FileStore:
    """The file adapter of the Handoff store: the handoff directory's files
    of the checkout at <root>, read in place."""

    def __init__(self, root: str) -> None:
        self.root = root

    def ready(self) -> Tuple[Readiness, str]:
        """Doctor's readiness check: (READY, ""), for the file adapter needs
        nothing - not even the flow's issue."""
        return Readiness.READY, ""

    def fetch_due(self, phase: str) -> Tuple[Fetch, str]:
        """The handoffs due at <phase> are already in the handoff directory:
        nothing to fetch, (FETCHED, "")."""
        return Fetch.FETCHED, ""

    def fetched(self, name: str) -> Tuple[str, bool]:
        """The lookup that does not fetch: the path of the handoff file
        <name> in the handoff directory, and whether it is there. It never
        dies."""
        path = "%s/%s" % (handoff_dir(self.root), name)
        return path, os.path.isfile(path)

    def doctor_missing(self, name: str) -> str:
        """Doctor's finding for the handoff file <name> missing, naming the
        file."""
        return "handoff %s is missing - the phase that writes it has already run." % name

    def read(self, name: str, hint: str) -> str:
        """The dying read, as bash's handoff_read was: read_many of the
        handoff file <name> alone, answering its path."""
        return self.read_many([name], hint)[0]

    def read_many(self, names: Sequence[str], hint: str) -> List[str]:
        """The dying read of several handoffs: the paths of the handoff files
        <names>, in name order, dying at the first missing one in that order
        `handoff not found: <path> - write it <hint>`, <hint> naming the
        caller's situation."""
        paths = []
        for name in names:
            path, there = self.fetched(name)
            if not there:
                die("handoff not found: %s/%s.md%s"
                    % (handoff_dir(self.root), _stem(name),
                       " - write it " + hint if hint else ""))
            paths.append(path)
        return paths

    def invalid(self, name: str, hint: str) -> NoReturn:
        """Dies saying the handoff <name> is not valid, as bash
        handoff_invalid was: naming the file in the handoff directory, with
        a fix to make, ending `, <hint>`."""
        die("%s/%s is not valid - fix it%s"
            % (handoff_dir(self.root), name, ", " + hint if hint else ""))

    def path(self, phase: str,
             show: Callable[[str], None] = _show_nothing) -> Tuple[str, bool]:
        """The path of the handoff <phase> consumes, handed to <show>, and
        whether it is there - False for a missing file. Dies on a phase that
        consumes none."""
        path, there = self.fetched(handoff_file_for(phase))
        show(path)
        return path, there

    def retire(self, label: str, names: Sequence[str]) -> None:
        """Sets the handoffs <names> aside, as a redo does: each existing one
        moves into the handoff directory's <label> folder
        (handoff_file_retire)."""
        handoff_file_retire(label, names, self.root)


class CommentStore:
    """The comment adapter of the Handoff store, an autopilot session's:
    marked comments on the flow's recorded issue, read once and copied to
    the scratch directory of the checkout at <root> to be read as files,
    through the gh adapter <gh_of> makes, made only when one is read or
    posted. <issue_of> answers the flow's issue, the one the store is bound
    to: only handoff_store makes the store, binding it to the issue its
    caller passed, else to recorded_issue's read, cached and made at the
    first call."""

    def __init__(self, root: str, gh_of: Callable[[], object],
                 issue_of: Callable[[], str]) -> None:
        self.root = root
        self.gh_of = gh_of
        self.issue_of = issue_of

    def _issue(self) -> str:
        """The bound issue; dies with today's no-issue message when it is
        empty."""
        issue = self.issue_of()
        require_value("issue", issue)
        return issue

    def ready(self) -> Tuple[Readiness, str]:
        """Doctor's readiness check, for the bound issue: (NOT_READY, its
        finding) when it is empty, else (READY_IF_GH, ""). Only an issue the
        caller bound can be empty: on handoff_store's default binding it dies
        as recorded_issue does instead. Doctor, its one caller, binds."""
        if not self.issue_of():
            return Readiness.NOT_READY, ("autopilot session, but no issue is recorded - the"
                                         " handoff comments cannot be read.")
        return Readiness.READY_IF_GH, ""

    def fetch_due(self, phase: str) -> Tuple[Fetch, str]:
        """Fetches every handoff due at <phase> to the scratch directory,
        reading the bound issue's comments once, as handoff_comment_fetch_due
        answers. It takes the bound issue unchecked, as ready does, so it
        never dies on an issue the caller bound; on handoff_store's default
        binding it dies as recorded_issue does. Doctor binds; path requires
        the issue first."""
        return handoff_comment_fetch_due(self.gh_of(), self.issue_of(), phase,
                                         handoff_scratch_dir(self.root))

    def fetched(self, name: str) -> Tuple[str, bool]:
        """The lookup that does not fetch: the path of the scratch copy of
        the handoff file <name> as of the last fetch_due, and whether it is
        there. It never dies."""
        path = "%s/%s" % (handoff_scratch_dir(self.root), name)
        return path, os.path.isfile(path)

    def doctor_missing(self, name: str) -> str:
        """Doctor's finding for the handoff file <name> missing, naming its
        comment missing on the bound issue."""
        return ("handoff %s comment is missing on issue #%s - the phase that writes it has"
                " already run." % (_stem(name), self.issue_of()))

    def read(self, name: str, hint: str) -> str:
        """The dying read, as bash's handoff_read was: read_many of the
        handoff <name> alone, answering its copy's path."""
        return self.read_many([name], hint)[0]

    def read_many(self, names: Sequence[str], hint: str) -> List[str]:
        """The dying read of several handoffs: requires the bound issue,
        clears the scratch copy of each of <names>, reads the issue's
        comments once and copies each live one to the scratch directory in
        name order, answering the copies' paths in that order. A failed read
        dies with gh's reason before any copy, and at the first name in
        order whose copy is not written it exits 1 after its line, or with
        no live comment dies `issue #<n> has no <stem> handoff comment -
        post it with handoff post <hint>`, copying no later name."""
        issue = self._issue()
        scratch = handoff_scratch_dir(self.root)
        paths = ["%s/%s" % (scratch, name) for name in names]
        for path in paths:
            rm_f(path)
        entries = timeline_read_or_die(self.gh_of(), issue)
        for name, path in zip(names, paths):
            _comment_copy_or_die(handoff_comment_write(entries, _stem(name), path),
                                 path, issue, _stem(name), hint)
        return paths

    def invalid(self, name: str, hint: str) -> NoReturn:
        """Dies saying the handoff <name> is not valid, as bash
        handoff_invalid was: requires the bound issue, then names the
        comment on it, with a fix to post, ending `, <hint>`."""
        die("the %s comment on issue #%s is not valid - post a fixed one%s"
            % (_stem(name), self._issue(), ", " + hint if hint else ""))

    def path(self, phase: str,
             show: Callable[[str], None] = _show_nothing) -> Tuple[str, bool]:
        """The scratch path of the handoff <phase> consumes, and True: it
        requires the bound issue and fetches every handoff due at <phase>
        with one read of its comments - dying on a failed read with gh's
        reason, and exiting 1 alone after a copy not written, both before
        <show> is handed the path - then dies naming the issue's missing
        handoff comment when the copy is not there. Dies first on a phase
        that consumes none."""
        handoff = handoff_file_for(phase)
        issue = self._issue()
        status, reason = self.fetch_due(phase)
        if status == Fetch.COMMENTS_UNREAD:
            timeline_die(issue, reason)
        if status == Fetch.COPY_UNWRITTEN:
            raise SystemExit(1)
        path, there = self.fetched(handoff)
        show(path)
        if not there:
            handoff_comment_missing(issue, _stem(handoff))
        return path, True

    def retire(self, label: str, names: Sequence[str]) -> None:
        """Sets the handoffs <names> aside, as a redo does, ignoring the
        <label>: requires the bound issue - with no handoff named too -
        then retires each handoff on it (_handoff_comment_retire), making
        the gh adapter only when one is named."""
        issue = self._issue()
        if names:
            _handoff_comment_retire(self.gh_of(), issue, names)


def recorded_issue(root: str, env: Mapping[str, str], code: int = 1) -> str:
    """The flow's recorded issue in the checkout at <root>, the require_issue
    read of its flow state under <env>, the one spelling of that read: dies,
    exit <code>, with no state, an unreadable one, or no issue recorded."""
    return require_issue(flow_state_file(root), env, code=code)["issue"]


def handoff_store(env: Mapping[str, str], root: str, gh_of: Callable[[], object],
                  issue: Optional[str] = None) -> Union[FileStore, CommentStore]:
    """The Handoff store this session's handoffs live in, for the checkout
    at <root>, the one place the choice is made: the CommentStore in an
    autopilot session, reading through the gh adapter <gh_of> makes and
    bound to the flow's issue, and the FileStore otherwise, which needs no
    issue. A caller already holding the issue passes it as <issue>, `""`
    included, and the store is bound to that value; a caller holding none
    leaves it out, and the store then reads recorded_issue at its first need
    of it, once. Making a store reads nothing."""
    if not autopilot_active(env):
        return FileStore(root)
    if issue is None:
        return CommentStore(root, gh_of, functools.cache(lambda: recorded_issue(root, env)))
    return CommentStore(root, gh_of, lambda: issue)


# The handoff noun's verbs, as its unknown-op refusal lists them.
OPS = "path|post|fetch|validate|section"


def handoff_name_check(name: str) -> None:
    """Dies unless <name> is a handoff the phase table holds, its file name
    without the `.md`, as bash's handoff_name_check did."""
    names = [_stem(row.handoff) for row in PHASE_TABLE if row.handoff]
    if name not in names:
        die("unknown handoff name: %s (want %s)" % (name, "|".join(names)))


def _autopilot_only(op: str, env: Mapping[str, str]) -> None:
    """Dies unless this is an autopilot session - the only flow whose
    handoffs are comments."""
    if not autopilot_active(env):
        die("handoff %s is for an autopilot flow (ORCH_AUTOPILOT=1): an interactive flow keeps"
            " its handoffs as files" % op)


def _args_or_usage(argv: List[str], count: int, usage: str) -> List[str]:
    """<argv>, once it holds exactly <count> arguments; dies with `usage:
    orch.sh handoff <usage>` otherwise."""
    if len(argv) != count:
        die("usage: orch.sh handoff " + usage)
    return argv


def path_verb(argv: List[str], gh_of, env: Mapping[str, str], root: str) -> int:
    """`handoff path <phase>`: prints the path of the handoff <phase> reads,
    as the store resolves it, exit 1 when it is not there. The comment
    store prints the scratch path, then dies naming the missing comment."""
    phase = _args_or_usage(argv, 1, "path <phase>")[0]
    _, there = handoff_store(env, root, gh_of).path(
        phase, show=lambda path: stdout_write(path + "\n"))
    return 0 if there else 1


def post_verb(argv: List[str], gh_of, env: Mapping[str, str], root: str) -> int:
    """`handoff post <name> <file>`: posts the valid handoff <file> as the
    recorded issue's newest comment tagged <name>; exit 1 when gh refuses
    it. The file is read once, so the text posted is the text checked. An
    invalid one prints its FAIL lines and dies, posting nothing."""
    name, path = _args_or_usage(argv, 2, "post <name> <file>")
    _autopilot_only("post", env)
    handoff_name_check(name)
    if not os.path.isfile(path):
        die("handoff not found: " + path)
    issue = recorded_issue(root, env)
    state_file = flow_state_file(root)
    status, text = handoff_read_checked(path, state_file, env, name=name + ".md")
    if status != 0:
        die("handoff %s is not valid - nothing posted" % path)
    return 0 if handoff_comment_post(gh_of(), issue, name, text) else 1


def fetch_verb(argv: List[str], gh_of, env: Mapping[str, str], root: str) -> int:
    """`handoff fetch <name> <file>`: reads the recorded issue's comments
    once and writes the live <name> handoff to <file>. No live comment dies
    naming it missing, <file> untouched, whether or not it exists; a write
    that fails exits 1 after its line."""
    name, path = _args_or_usage(argv, 2, "fetch <name> <file>")
    _autopilot_only("fetch", env)
    handoff_name_check(name)
    issue = recorded_issue(root, env)
    status = handoff_comment_write(timeline_read_or_die(gh_of(), issue), name, path)
    if status == Copy.NO_LIVE_COMMENT:
        handoff_comment_missing(issue, name)
    return 0 if status == Copy.WRITTEN else 1


def validate_verb(argv: List[str], env: Mapping[str, str], root: str) -> int:
    """`handoff validate <file>`: the per-section report of <file>, its ok
    lines shown, exit 1 when it is missing or invalid. A missing state file
    passes; an unreadable one dies."""
    path = _args_or_usage(argv, 1, "validate <file>")[0]
    state_file = flow_state_file(root)
    require_state_readable(state_file)
    return 0 if handoff_check(path, state_file, env, show_ok="ok") == 0 else 1


def section_verb(argv: List[str]) -> int:
    """`handoff section <file> <heading>`: prints the body of <file>'s one
    `## <heading>` section, its leading and trailing blank lines trimmed and
    its inner ones kept as empty lines, so a section holding only whitespace prints
    nothing. Dies on a missing file, heading, or a repeated one, and dies
    `could not read <file>` on a file that cannot be read or is gone after
    its existence check, never reading it as empty."""
    path, title = _args_or_usage(argv, 2, "section <file> <heading>")
    heading = "## " + title
    if not os.path.isfile(path):
        die("handoff not found: " + path)
    section = heading_section(sections_of(read_existing_or_die(path)), heading)
    if section.count == 0:
        die("section not found: %s in %s" % (heading, path))
    # Two identical sections make a malformed handoff: the body would hold
    # both, joined as if they were one.
    if section.count > 1:
        die("repeated section: %s in %s" % (heading, path))
    body = section.body
    filled = [i for i, line in enumerate(body) if trim(line)]
    if filled:
        # An inner blank line prints empty, whatever whitespace it held, as
        # bash's awk trim printed it.
        lines_print([line if trim(line) else ""
                     for line in body[filled[0]:filled[-1] + 1]])
    return 0


def run(argv: List[str], context: RunContext, gh=None) -> int:
    """`orch.sh handoff <op>` in the run's context <context>: the real gh
    adapter unless a test hands in another."""
    root, env = context.root, context.env
    op, rest = (argv[0], argv[1:]) if argv else ("", [])
    # The gh adapter, made at the first GitHub call, on the pin of the
    # checkout's repo, resolved once: only the comment store and the comment
    # verbs make one.
    gh_of = adapter_of(gh, env, RepoPin(env, context.git))
    if op == "path":
        return path_verb(rest, gh_of, env, root)
    if op == "post":
        return post_verb(rest, gh_of, env, root)
    if op == "fetch":
        return fetch_verb(rest, gh_of, env, root)
    if op == "validate":
        return validate_verb(rest, env, root)
    if op == "section":
        return section_verb(rest)
    die("unknown handoff op: %s (want %s)" % (op or "<none>", OPS))
