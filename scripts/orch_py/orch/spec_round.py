"""The round directory's one owner: every file saying where a spec review
round stands - the saved answer, fundamental.md, round-complete and
settled.md - and applied.log, the record of the round's GitHub writes that
landed. Round(directory) is the lifecycle of the round its directory holds (a
standalone review's one directory holds each of its rounds in turn): its
state, the hold, the saved answer, the local tail, and the applied.log reads
and the one GitHub write that records itself, under one label or a group of
them. Round.given makes it from a
verb's <dir> argument, its trailing slash dropped and the directory checked.
It names the round's files too: each fixed round file is a constant here,
the lens and ticket files have accessors, Round.require checks a round file
is there, Round.token reads the round token and Round.ticket_numbers lists the
ticket files. The round token, `round-token`, is a random value every reset
writes anew, last: it names the one round working in a directory that later
rounds reuse, and the lens wait keys its stored total by it. It is never
carried to the next round. The session files,
spec.md and ticket-<t>.md, follow its fetched-copy rule: Round.take_base
takes a session file's fetched copy, and Round.base_file answers the base a
batch is checked against, that copy once taken. What acts on the rounds
directory or on an argument rather than on one round - the fixed round-file
names, the rounds directory, the reset with its carry, the in-flow check, the
entries removal, the round count's parse, round 1's sweep, round k's carry and
the two applied.log labels - are module functions and constants. The one
exception is the three file-name accessors, Round.lens_file,
Round.ticket_file and Round.fetched_file: each acts on its argument alone,
but is a Round method so its callers name every round file through a Round.
The spec noun
(orch/spec.py), the spec-review noun (orch/spec_review.py), its apply verb,
whole in orch/spec_review_apply.py, and its batch and tickets modules
(orch/spec_review_batch.py, orch/spec_review_tickets.py) act on one round
through a Round: they reach every round file - the session files and their
fetched copies, the lens files, batch.md, tickets.md, view.md, the saved
answer, fundamental.md, round-complete, settled.md and applied.log - through
here alone, build no round-file path nor the fetched-copy rule themselves,
and leave to it the reset and the carry of what a round hands the next. The
module functions above still take a directory string - begin and `spec
round-dir` reset theirs with dir_reset, the prompt's Fidelity check asks
in_flow of its. A round-file check that does not refuse with
Round.require's `<name> not found in <dir>` - one that words its own
refusal, or one that refuses nothing, such as a poll waiting for the file -
tests Round.path itself; apply's --tickets check, whose refusal goes on to
say what --tickets answers, is one.

Every function keeps bash's messages and the order of its local steps, but
for Round.write_group's two failure messages, which name every label the
write carried, joined by `; `, where bash wrote one at a time. The
golden round directories of tests/spec_round/ hold each state's files, read
by pytest alone since no bash reader of the round directory is left. The
golden line bash wrote before its saved-answer writer went,
tests/spec_round/answer/bash-written, is the bash side of the saved-answer
format, which a round that died under bash still resumes by.

The saved answer (apply-answer) is one shell-quoted line, as bash's `printf
%q` writes it: Round.save_answer writes each word with shlex.quote, and
Round.load_answer reads it with shlex.split. That reads every line bash
writes but one holding control characters, which %q writes as $'...' and
shlex.split would read as a literal $ and the quoted text: such a line is
refused, as unreadable.

Standard library only, Python 3.9+ (ADR-0067).
"""
from __future__ import annotations

import enum
import glob
import os
import re
import secrets
import shlex
from typing import Callable, List, Sequence, Tuple

from orch.common import (ORCH_DIR_NAME, capture, copy_or_die, die, err_line, lines_of,
                         mkdir_p_or_die, nonempty_file, plain_positive_number, read_or_die,
                         read_raw, read_text_or_die, rm_f_or_die, rm_rf_or_die, text_file_append,
                         text_file_write)

# The empty file Round.complete writes in a round's directory, as its last
# local step but the answer's clearing: a round counts as complete only when
# its directory holds it.
ROUND_COMPLETE = "round-complete"
# The held-back fundamental items of an autopilot round, written by
# Round.hold (Round.complete removes it): while it exists the round waits for
# the human's answer.
ROUND_FUNDAMENTAL = "fundamental.md"
# The saved answer of an apply that is running or died in the round's
# directory, written by Round.save_answer and cleared by Round.clear_answer:
# while it exists the round is applying.
ROUND_APPLY_ANSWER = "apply-answer"
# The file every round's changelog is appended to, read by the next round's
# lenses.
ROUND_SETTLED = "settled.md"
# The round's GitHub writes that landed, one label a line, each appended by
# Round.write_group once its write lands: a resume skips the writes it records.
ROUND_APPLIED_LOG = "applied.log"
# The files a round's sessions write and read besides, each named once here
# and reached through Round.path: the body as fetched (a session file), the
# issue's comments, the batch, its ticket items, the compact view, the
# changelog, the glossary the Consistency lens reads and the Implementability
# lens's code map.
ROUND_SPEC = "spec.md"
ROUND_COMMENTS = "comments.md"
ROUND_BATCH = "batch.md"
ROUND_TICKETS = "tickets.md"
ROUND_VIEW = "view.md"
ROUND_CHANGELOG = "changelog.md"
ROUND_GLOSSARY = "glossary.md"
ROUND_MAP = "map-implementability.md"
# The round token, one round's own random value, written by dir_reset: the lens
# wait keys its stored total by it, so a total an abandoned wait left is never
# found by a later round in the same directory. No ROUND_CARRIED entry: it is
# never handed on.
ROUND_TOKEN = "round-token"
# The parameterised round files, as Round.lens_file and Round.ticket_file
# fill them: a lens's findings, and an open ticket's body as fetched (a
# session file).
_LENS_FILE = "lens-%s.md"
_TICKET_FILE = "ticket-%s.md"
# What a session file's fetched copy adds before its extension
# (Round.fetched_file): spec.md's is spec.fetched.md.
_FETCHED = ".fetched"
# What a round hands the next: the Implementability lens's code map and the
# settled file, kept by dir_reset's carry.
ROUND_CARRIED = (ROUND_MAP, ROUND_SETTLED)
# The file round 1 of a flow's spec review writes its `agent get lens` read
# to, in its round directory: every later round, in a session of its own,
# starts its lenses on these values rather than reading the setting again, so
# the whole review runs on one lens setting (#1353). A flow's round-dir
# carries it; a standalone review reads the lens setting once, in one
# session.
ROUND_LENS_SETTING = "agent-lens"


class RoundState(enum.Enum):
    """Where a round stands, as Round.state answers it: each member's value
    is the word that names the state where it is printed."""

    APPLYING = "applying"
    WAITING = "waiting"
    COMPLETE = "complete"
    STRANDED = "stranded"
    OPEN = "open"


def label_changelog(issue: str) -> str:
    """The applied.log label of the changelog comment, which the resume
    reads back."""
    return "the changelog comment on issue #%s" % issue


def label_retire(issue: str) -> str:
    """The applied.log label of the breakdown's retire, which the resume
    reads back."""
    return "the retire of #%s's ticket breakdown" % issue


def _ansi_c_quoted(line: str) -> bool:
    """Whether a word of <line> starts with an unquoted $' - the ANSI-C
    quoting bash's %q writes for a word holding control characters, and for
    nothing else, since it writes a literal $ as \\$."""
    quote = ""
    escaped = False
    word_start = True
    for i, char in enumerate(line):
        if escaped:
            escaped, word_start = False, False
            continue
        if quote == "'":
            if char == "'":
                quote = ""
            continue
        if quote == '"':
            if char == "\\":
                escaped = True
            elif char == '"':
                quote = ""
            continue
        if char in " \t\n":
            word_start = True
            continue
        if word_start and char == "$" and line[i + 1:i + 2] == "'":
            return True
        word_start = False
        if char == "\\":
            escaped = True
        elif char in "'\"":
            quote = char
    return False


def _remove(path: str) -> bool:
    """rm -f <path>: whether nothing is left there - true when there was
    nothing; a directory is left, as rm without -r leaves it."""
    if not os.path.lexists(path):
        return True
    if os.path.isdir(path) and not os.path.islink(path):
        return False
    try:
        os.remove(path)
    except OSError:
        return False
    return True


def _ends_with(path: str, log: str) -> bool:
    """Whether the file at <path> ends with <log> and a newline: its last
    bytes, as many as <log> and a newline take, compared to <log> with their
    trailing newlines dropped; false when it cannot be read."""
    want = (log + "\n").encode("utf-8", "surrogateescape")
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError:
        return False
    return data[-len(want):].rstrip(b"\n") == log.encode("utf-8", "surrogateescape")


class Round:
    """The round its <directory> holds: where it stands (state, held), the
    writes it makes itself - the saved answer and its file copies,
    fundamental.md, settled.md's append, round-complete, applied.log and the
    session files' fetched copies - the round-file paths and names (path,
    lens_file, ticket_file, fetched_file, base_file), the required-file
    check (require), the round token's read (token), the ticket files' numbers
    and the fetched-copy rule (take_base, base_file). Round.given makes one
    from a verb's <dir> argument. The callers write the other round files
    themselves, at the paths Round.path builds."""

    def __init__(self, directory: str) -> None:
        self.directory = directory

    @classmethod
    def given(cls, arg: str) -> "Round":
        """The round of a verb's <dir> argument <arg>, one trailing slash
        dropped; dies `no such directory: <dir>`, naming it without that
        slash, when it is not a directory. Round(directory) stays unchecked,
        for a round directory that may not exist yet."""
        directory = arg[:-1] if arg.endswith("/") else arg
        if not os.path.isdir(directory):
            die("no such directory: " + directory)
        return cls(directory)

    def path(self, name: str) -> str:
        """The round file <name>'s path, `<directory>/<name>`: the one
        builder of a round-file path, the messages that name one included."""
        return "%s/%s" % (self.directory, name)

    def require(self, name: str, shown: str = "") -> None:
        """Dies `<shown> not found in <directory>` unless the round file
        <name> is a file; <shown> is <name> unless given, for a check that
        names the file it stands for."""
        if not os.path.isfile(self.path(name)):
            die("%s not found in %s" % (shown or name, self.directory))

    def lens_file(self, lens: str) -> str:
        """The name of <lens>'s findings file in the round directory,
        `lens-<lens>.md`; Round.path makes it a path."""
        return _LENS_FILE % lens

    def ticket_file(self, t: str) -> str:
        """The name of ticket #<t>'s session file in the round directory,
        `ticket-<t>.md`; Round.path makes it a path."""
        return _TICKET_FILE % t

    def token(self) -> str:
        """The round token dir_reset wrote; "" when the directory holds none
        or an empty one - no reset made it, or one died writing the token.
        Dies `could not read <path>` when the token exists but cannot be
        read, so it is never taken for a missing one."""
        return read_text_or_die(self.path(ROUND_TOKEN)) or ""

    def ticket_numbers(self) -> List[str]:
        """The numbers of the round's ticket files, in the order of their
        names; the fetched copies are not among them."""
        prefix, suffix = _TICKET_FILE.split("%s")
        pattern = re.compile(re.escape(prefix) + "([0-9]+)" + re.escape(suffix))
        numbers = []
        for name in sorted(os.listdir(self.directory)):
            match = pattern.fullmatch(name)
            if match:
                numbers.append(match.group(1))
        return numbers

    def fetched_file(self, name: str) -> str:
        """The name of the session file <name>'s fetched copy, the copy
        apply takes before its first edit: spec.md's is spec.fetched.md,
        ticket-<t>.md's ticket-<t>.fetched.md."""
        stem, extension = os.path.splitext(name)
        return stem + _FETCHED + extension

    def base_file(self, name: str) -> str:
        """The name of the session file <name>'s base, the text a batch's
        anchors are checked and applied against: its fetched copy once one
        has been taken, else <name> itself."""
        fetched = self.fetched_file(name)
        return fetched if os.path.exists(self.path(fetched)) else name

    def take_base(self, name: str) -> None:
        """The session file <name> copied to its fetched copy when that copy
        is missing, an existing copy left alone, so every apply run of the
        round - fresh, resumed or held - edits against the text as first
        fetched; dies `could not copy <name> to <copy> - nothing written`
        when the copy fails."""
        fetched = self.path(self.fetched_file(name))
        if not os.path.exists(fetched):
            copy_or_die(self.path(name), fetched,
                        "could not copy %s to %s - nothing written" % (name, fetched))

    def state(self) -> RoundState:
        """RoundState.APPLYING while the directory holds the saved apply
        answer, else RoundState.WAITING while it holds fundamental.md and
        applied.log is empty or missing, else RoundState.COMPLETE while it
        holds the round-complete file - a directory there is no marker
        Round.complete writes - else RoundState.STRANDED while applied.log is
        non-empty - writes landed that no saved answer resumes and no
        complete tail closed, judged by size alone so an unreadable log
        counts - else RoundState.OPEN. A missing directory is open."""
        if os.path.exists(self.path(ROUND_APPLY_ANSWER)):
            return RoundState.APPLYING
        has_writes = nonempty_file(self.path(ROUND_APPLIED_LOG))
        if self.held() and not has_writes:
            return RoundState.WAITING
        if os.path.isfile(self.path(ROUND_COMPLETE)):
            return RoundState.COMPLETE
        if has_writes:
            return RoundState.STRANDED
        return RoundState.OPEN

    def held(self) -> bool:
        """Whether the directory holds fundamental.md, the items an autopilot
        round held back - apart from the state, as a resumed apply of a held
        round is `applying` and held at once."""
        return os.path.exists(self.path(ROUND_FUNDAMENTAL))

    def save_answer(self, file_options: Sequence[str], args: Sequence[str]) -> None:
        """apply's answer arguments <args> saved to apply-answer, one
        shell-quoted line, before the first GitHub write. The argument after
        each of <file_options> is a file, copied into the directory as
        apply-<option>.copy first and saved as the copy, so a resume never
        reads a file the dead session left elsewhere."""
        saved = []
        file_option = ""
        for arg in args:
            if file_option:
                copy = self.path("apply-%s.copy" % (
                    file_option[2:] if file_option.startswith("--") else file_option))
                copy_or_die(arg, copy,
                            "could not copy %s to %s - nothing written to GitHub" % (arg, copy))
                saved.append(copy)
                file_option = ""
                continue
            saved.append(arg)
            if arg in file_options:
                file_option = arg
        line = "".join(shlex.quote(word) + " " for word in saved) + "\n"
        path = self.path(ROUND_APPLY_ANSWER)
        text_file_write(path, line, "could not write %s - nothing written to GitHub" % path)

    def load_answer(self) -> List[str]:
        """The saved answer's arguments; dies when the file is unreadable, or
        holds a line shlex.split cannot read as bash would."""
        path = self.path(ROUND_APPLY_ANSWER)
        unreadable = "%s is unreadable - rerun the round" % path
        text = read_raw(path) if not os.path.isdir(path) else None
        if text is None or _ansi_c_quoted(text):
            die(unreadable)
        try:
            return shlex.split(text)
        except ValueError:
            die(unreadable)

    def clear_answer(self) -> None:
        """The saved answer and its file copies removed, at the end of the
        run that no resume continues; dies naming the writes applied.log
        records when one is left."""
        paths = [self.path(ROUND_APPLY_ANSWER)]
        paths += sorted(glob.glob(glob.escape(self.path("apply-")) + "*.copy"))
        removed = [_remove(path) for path in paths]
        if not all(removed):
            die("could not remove %s - every GitHub write landed: %s"
                % (self.path(ROUND_APPLY_ANSWER), self.landed()))

    def hold(self, blocks: str) -> None:
        """The end of an autopilot round's first run - the held-back
        fundamental items' <blocks> written, byte for byte, to
        fundamental.md: the round's save point, which the state reads as
        waiting."""
        path = self.path(ROUND_FUNDAMENTAL)
        text_file_write(path, blocks, "could not write %s - nothing written to GitHub" % path)

    def complete(self, log: str) -> None:
        """The round's local tail once its changelog comment landed, safe to
        run again: <log> appended to settled.md unless it already ends with
        it, then fundamental.md removed, round-complete written, the saved
        answer cleared. Its messages name the writes applied.log records."""
        landed_text = self.landed()
        settled = self.path(ROUND_SETTLED)
        if not os.path.isfile(settled) or not _ends_with(settled, log):
            text_file_append(settled, log, "could not append the changelog to %s - every GitHub"
                             " write landed: %s" % (settled, landed_text))
        appended = "every GitHub write landed and settled.md is appended: " + landed_text
        fundamental = self.path(ROUND_FUNDAMENTAL)
        rm_f_or_die(fundamental, "could not remove %s - %s" % (fundamental, appended))
        marker = self.path(ROUND_COMPLETE)
        text_file_write(marker, "", "could not write %s - %s" % (marker, appended))
        self.clear_answer()

    def logged(self, label: str) -> bool:
        """Whether applied.log records <label>, as a line of its own; not
        when there is no applied.log. Dies naming the log when it exists but
        cannot be read (read_or_die), so no write is made a second time."""
        return label in lines_of(read_or_die(self.path(ROUND_APPLIED_LOG)))

    def landed(self) -> str:
        """The writes applied.log records, joined for a message, or "nothing"
        when none landed - each line a newline ends. An applied.log that
        exists but cannot be read gives `unknown (could not read <log>)`:
        this text only words another death, so it never dies itself."""
        log = self.path(ROUND_APPLIED_LOG)
        text = read_raw(log)
        if text is None and os.path.exists(log):
            return "unknown (could not read %s)" % log
        labels = [line for line in (text or "").split("\n")[:-1] if line]
        return "; ".join(labels) or "nothing"

    def write(self, label: str, call: Callable[[], object]) -> None:
        """One GitHub write, <call>, recorded in applied.log as <label>:
        write_group's one-label case."""
        self.write_group([label], lambda _: call())

    def write_group(self, labels: Sequence[str], call: Callable[[List[str]], object]) -> None:
        """One GitHub write that lands every one of <labels>, a label given
        twice kept at its first place. <call> is handed those applied.log
        does not record yet, and they are appended to it together once the
        call lands; with none left nothing runs. A failure dies naming them
        and every write already landed; nothing is rolled back and
        changelog.md stays."""
        unwritten = [label for label in dict.fromkeys(labels) if not self.logged(label)]
        if not unwritten:
            return
        named = "; ".join(unwritten)
        _, err, code = capture(lambda: call(unwritten))
        if code != 0:
            die("could not write %s: %s - already landed: %s; %s is kept, and the review stops"
                " here" % (named, err_line(err), self.landed(), self.path(ROUND_CHANGELOG)))
        log = self.path(ROUND_APPLIED_LOG)
        text_file_append(log, "\n".join(unwritten),
                         "%s landed, but %s could not record it" % (named, log))


def rounds_dir(root: str) -> str:
    """The flow's rounds directory of the checkout at <root>: where a flow's
    spec review rounds work, one directory per round number, under the
    orchestrator directory. Not under spec-review/, the flow-less entry
    archive keeps: these belong to the flow and are archived with it. Built
    as one "%s/%s/<name>" format naming ORCH_DIR_NAME, the form the
    flow-less entries classification (tests/test_flow_less_entries.py)
    scans for."""
    return "%s/%s/spec-rounds" % (root, ORCH_DIR_NAME)


def in_flow(directory: str, rounds: str) -> bool:
    """Whether <directory> is under the flow's rounds directory <rounds>, at
    any depth - a flow's round directory, not a standalone review's."""
    path = (directory[:-1] if directory.endswith("/") else directory) + "/"
    return path.startswith(rounds + "/") and len(path) > len(rounds) + 1


def entries_rm_or_die(directory: str, kept: Sequence[str], unremoved: str) -> None:
    """Every entry of <directory> but the names in <kept> deleted, in name
    order; dies with <unremoved> when <directory> cannot be listed or an
    entry cannot be removed."""
    try:
        names = sorted(os.listdir(directory))
    except OSError:
        die(unremoved)
    for name in names:
        if name not in kept:
            rm_rf_or_die(os.path.join(directory, name), unremoved)


def dir_reset(directory: str, carry: bool = False) -> None:
    """A round's working directory made ready to run in: the reset a flow's
    `spec round-dir` and a standalone review's begin run, keeping bash
    spec_round_dir_reset's messages. With <carry>, every entry of an
    existing <directory> but the code map and the settled file is deleted in
    place, keeping what a round hands the next; without it <directory> is
    removed whole. Either way it is then created when missing, and a new
    round token is written last. Dies naming the directory when it cannot,
    where bash's rm, find or mkdir gave its own error."""
    unreset = "could not reset the round directory %s" % directory
    if carry and os.path.isdir(directory):
        entries_rm_or_die(directory, ROUND_CARRIED, unreset)
    else:
        rm_rf_or_die(directory, unreset)
    mkdir_p_or_die(directory, unreset)
    text_file_write(Round(directory).path(ROUND_TOKEN), secrets.token_hex(20) + "\n", unreset)


def count_parse(arg: str) -> Tuple[int, int]:
    """A round and the round count, `<k>/<n>`, two positive whole numbers
    with k no greater than n; dies otherwise."""
    want = ("want <k>/<n>, a round and the round count, two positive whole numbers, got: %s"
            % arg)
    if "/" not in arg:
        die(want)
    k, n = arg.split("/", 1)
    if not plain_positive_number(k) or not plain_positive_number(n):
        die(want)
    if int(k) > int(n):
        die("round %s is past the round count %s" % (k, n))
    return int(k), int(n)


def first_round_sweep(rounds: str, directory: str) -> None:
    """Round 1's sweep: every entry of the rounds directory <rounds> but
    round 1's <directory> deleted, so a redone review leaks nothing stale;
    dies naming <directory> when it cannot, as dir_reset does, where bash's
    find gave its own error."""
    entries_rm_or_die(rounds, ("1",), "could not reset the round directory %s" % directory)


def carry_into(rounds: str, k: int) -> None:
    """Copies into round <k>'s directory under <rounds> what round k-1 of a
    flow's review hands it - the lens setting, the code map and the settled
    file, each when it exists; dies naming the file when a copy fails. A
    copy, not a carry in place: every round keeps its own directory for the
    final session to read its changelog from."""
    previous = Round("%s/%d" % (rounds, k - 1))
    current = Round("%s/%d" % (rounds, k))
    for name in (ROUND_LENS_SETTING,) + ROUND_CARRIED:
        source = previous.path(name)
        if os.path.isfile(source):
            copy_or_die(source, current.path(name),
                        "cannot copy round %d's %s into %s" % (k - 1, name, current.directory))
