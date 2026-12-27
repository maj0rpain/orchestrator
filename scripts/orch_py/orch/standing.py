"""The Standing module, the one copy since the bash standing.sh went with the
bash autopilot noun: where an autopilot flow's issue stands. It owns the label
set (the phase labels, orch:running, needs-human, orch:limited and orch:sync)
and the label entries a tick ensures, the phase-label helpers, the label
verdict against a recorded phase and the phase-redo rule (REDO_PAIRS), the
host id, the read of an issue's Standing (standing_read_or_raise, the
read that raises on failure, standing_read, which hands it back,
standing_read_or_die, the read that dies on it, and standing_open_or_die,
which dies on a closed issue too) with the sync-request
and Pickup reads on it, the claims on origin (claims_read, one read;
standing_claim, the create), and every write to an issue's Standing - each a
transition: begin, sync request, resume, start, ask, reenter, stop, sync
finish, sync dropped, limit stop, claim release, the pause a spec review round
makes and a finished phase's close (standing_finish, with its label move),
which the phase noun's finish runs for phase advance and for review ready.
Each keeps the writes, order and messages of the bash standing_ function it was
ported from, save twelve departures; label_verdict, standing_pause,
standing_finish and standing_move_label had no bash copy left before standing.sh
went. First, start refuses a closed issue, whose state bash never checked. Second, start
reads the blockers of the issue before it posts, and a failed read is refused
with nothing posted, where bash read none. Third, start refuses an issue in a
loop of open blockers, naming the chain (`these issues wait for each other:
...`), where bash posted its plan and labelled it. Fourth, start prints a third
line for an issue with an open blocker, `waits for ` and each open blocker,
where bash printed two lines for every issue. Fifth, a claim records, and is
matched by, the clone's claim identity (host_id), the hostname with a hash of
the main checkout's path, where bash used the hostname alone; ORCH_HOST_ID
replaces either. Sixth, sync dropped's comment opens `The sync was pushed, but
its resolvers dropped`, where bash's opened `The sync pushed its merge, but its
resolver dropped`; it tells of the PR's merge approval where the PR has one or
that could not be told, where bash knew no approval; and its ending under
auto-sync has the next sync request wait until the base's CI is not failing,
unless the PR repairs the base's breakage, where bash's named the conflict
alone. Seventh, a line that cannot be written to a landed record ends the
attempt, where bash went on. Eighth, a comment goes to gh as text, so bash's
deaths over a temp file for one are gone. Ninth, a death over a comments read
whose answer does not parse ends in `its comments did not parse`, where bash's
ended in `the comments could not be read`. Tenth, start reads the plan file once
and posts the text it checked, where bash read the file again for the post, so a
file changed since the check was posted unchecked, and one gone or unreadable by
then left a plan comment with no plan in it. Eleventh, a code fence left open by
the text that ask, reenter, stop or sync dropped is given is closed before the
lines the transition adds after it, and a stop's detail beginning with a fence
goes on a line of its own, after a blank line, where bash posted each text as it
came, a detail on the line of the words before it. Twelfth, limit stop's
comments and its third-in-a-row failure stop give the session log's path as a
code span, where bash gave it as it came. How start's check of its plan differs
from bash's, orch/autopilot.py names, and how a gh failure's reason does,
orch/gh.py. The bash module never had the `merge`, `ci` and `base` phase words,
the stops made under them and their wording, or a landed record's `opened` line,
the opening stop.

A phase label, `orch:<phase>`, records an autopilot flow's phase on its
issue. PHASES is the flow's phases in order, read from the phases module
(orch/phases.py's PHASES, its phase table's first column). Labels are
matched as GitHub matches them, in any A-Z casing (label_listed), so a label
the repo holds in its own casing is found and removed.

Begin, sync request and resume are single writes; every other transition
is a chain (Chain): its writes run in order, and one that fails dies naming
the writes that landed before it, the claim held. A chain a session makes
under its claim ends in the release - orch:running removed, then, last, the
claim ref deleted. The resumable chain (#2695): a session wrapper or a
tick's stop hands a chain its landed record (a tick's, the issue's stop
record run/<issue>.stop), a state file of one TSV line per event -
`landed <write>` for a write whose call succeeded, `tried <write>` before a
comment's call (it may have landed though the call failed), `plan <value>`
for what a limit stop's first successful comments read fixed, `stop
<kind> <first line>` for the wrapper's backstop line, read back only
through Chain.noted_stop, and `opened <JSON array
of kind, phase, detail and head>`, the record's opening stop, which the tick's
stop reads or records through Chain.opening_stop. A chain started on it
skips the writes earlier attempts landed, and a comment tried before is
looked for before it is posted again. A line that cannot be written ends
the attempt, dying through the chain's death like a failed write, and the
next attempt (the wrapper's next attempt, or the next tick's stop) resumes
from the record as usual. A skill's orch.sh run hands none.
"""
from __future__ import annotations

import contextlib
import enum
import hashlib
import json
import os
import socket
import sys
import time
from typing import (Callable, List, Mapping, NamedTuple, NoReturn, Optional, Sequence, Tuple)

from orch import comments
from orch.blockers import open_blockers, open_references, waiting_loop
from orch.common import die, plain_number, read_raw, stdout_write, text_file_append
from orch.flow_state import flow_state_get_many, phase_write_try, recorded_number
from orch.gh import ClaimRow, FlowRow, GhFailed, gh_or_die, gh_reason, label_listed
from orch.handoff import handoff_comment_post_url, handoff_read_checked, handoff_rule
from orch.issue_timeline import (timeline_has_body, timeline_limit_count, timeline_read,
                                 timeline_reentry_count)
from orch.markdown import after_label, code_span, fence_closed
from orch.marked_comment import marked_comment_write
from orch.phases import PHASES

# The label an autopilot flow's issue carries while a session holds its claim.
STANDING_RUNNING_LABEL = "orch:running"
# The labels of an issue waiting on the human, of a session stopped on a
# limit, and of a sync request - not a phase label: an issue carrying it
# keeps orch:done.
STANDING_HUMAN_LABEL = "needs-human"
STANDING_LIMITED_LABEL = "orch:limited"
STANDING_SYNC_LABEL = "orch:sync"
# The phase word of a sync request: where a transition takes a phase for a
# sync, it takes this.
STANDING_SYNC_PHASE = "sync"
# The phase word of a merge queue step: of its claim, and of the merge stop
# that sets a PR aside.
STANDING_MERGE_PHASE = "merge"
# The phase word of the stop over a PR failing on a base that is not, or over the
# failing fix of its base's breakage, and of the claim it, or a recovery sync, is
# made under.
STANDING_CI_PHASE = "ci"
# The phase word of the stop on a base breakage's issue whose base is green again
# with work on the fix started, and of the claim it is made under.
STANDING_BASE_PHASE = "base"
# The phase words of the stops an issue may get at orch:done.
DONE_STOP_PHASES = (STANDING_SYNC_PHASE, STANDING_MERGE_PHASE, STANDING_CI_PHASE,
                    STANDING_BASE_PHASE)
# The phase words of the claims a tick takes for one step of its own, starting no
# session.
STEP_PHASES = (STANDING_MERGE_PHASE, STANDING_CI_PHASE, STANDING_BASE_PHASE)


def phase_label(phase: str) -> str:
    return "orch:" + phase


def phase_labels_in(labels: Sequence[str]) -> List[str]:
    """The phases, in table order, whose labels are among <labels>."""
    return [p for p in PHASES if label_listed(labels, phase_label(p))]


def phase_labels_text(labels: Sequence[str]) -> str:
    """The phase labels among <labels>, each spelled `orch:<phase>`, joined
    by single spaces in table order; "" when there are none - bash
    standing_phase_labels_text."""
    return " ".join(phase_label(p) for p in phase_labels_in(labels))


def live_phase(labels: Sequence[str]) -> str:
    """The first phase other than done whose label is among <labels>, in
    table order; "" when there is none - bash standing_live_phase."""
    return next((p for p in phase_labels_in(labels) if p != "done"), "")


def label_entries() -> List[Tuple[str, str, str]]:
    """The standing labels a tick's label check makes exist, each (name,
    colour, description): a label per phase of the table, then the
    running, human, limited and sync labels - bash
    standing_label_entries."""
    colours = {"spec": "1d76db", "implement": "0e8a16", "review": "5319e7"}
    entries = [(phase_label(p), colours.get(p, "c2e0c6"),
                "Autopilot flow: " + (p + " phase next" if p in colours else p)) for p in PHASES]
    return entries + [
        (STANDING_RUNNING_LABEL, "fbca04", "Autopilot session running"),
        (STANDING_HUMAN_LABEL, "d93f0b", "Waiting on the human"),
        (STANDING_LIMITED_LABEL, "c5def5", "Autopilot session stopped on a usage or GitHub API"
                                           " rate limit; retried after the reset"),
        (STANDING_SYNC_LABEL, "0075ca", "Autopilot: base sync requested on a done flow"),
    ]


def phase_text(phase: str) -> str:
    """How a stop comment names what stopped - "the <phase> phase", or "the
    sync" for a sync request, "the merge" for a merge queue step and "the CI
    check" for a `ci` stop, which are no phases."""
    if phase in (STANDING_SYNC_PHASE, STANDING_MERGE_PHASE):
        return "the " + phase
    if phase == STANDING_CI_PHASE:
        return "the CI check"
    return "the %s phase" % phase


def label_verdict(labels: Sequence[str], phase: str) -> Tuple[str, str]:
    """Whether the phase labels among <labels> agree with the recorded
    <phase>, as bash's standing_label_verdict was, its bash copy gone:
    ("none", "") with no phase label;
    ("agrees", <text>) when the one carried is <phase>'s; else ("disagrees",
    <text>), <text> the phase labels' phase_labels_text."""
    text = phase_labels_text(labels)
    if not text:
        return "none", ""
    return ("agrees" if text == phase_label(phase) else "disagrees"), text


# The one source of the phase-redo rule: (labelled, recorded, redo) rows, the
# redo being the `orch.sh redo` argument for a flow labelled <labelled> whose
# checkout last moved to <recorded> - bash STANDING_REDO_PAIRS.
REDO_PAIRS = (("implement", "review", "review"), ("spec", "implement", "spec"))


def redo_phase(labelled: str, recorded: str) -> Optional[str]:
    """The phase-redo rule, bash standing_redo_phase: the `orch.sh redo`
    argument that steps a flow labelled <labelled> back to that phase from
    the <recorded> phase its checkout last moved to, per REDO_PAIRS; None for
    any other pair, which is no redo."""
    return next((redo for pair_labelled, pair_recorded, redo in REDO_PAIRS
                 if (pair_labelled, pair_recorded) == (labelled, recorded)), None)


def redo_rule() -> str:
    """The phase-redo rule as one clause, from REDO_PAIRS, each pair reading
    "from <recorded> to <labelled>" - bash standing_redo_rule."""
    return "a step back " + " or ".join(
        "from %s to %s" % (recorded, labelled) for labelled, recorded, _ in REDO_PAIRS)


# How many hex digits of the main checkout's hash a claim identity carries.
CLONE_HASH_DIGITS = 8


def host_id(env: Mapping[str, str], main: str) -> str:
    """This clone's claim identity, the owner a claim records:
    ORCH_HOST_ID when set and non-empty (the container entrypoint sets it,
    kept in the repo volume across recreates), else the hostname, a dash
    and the first 8 hex digits of the sha256 of <main>'s real path - <main>
    the main checkout, under which this clone's run records live. Derived,
    never stored."""
    override = env.get("ORCH_HOST_ID", "")
    if override:
        return override
    digest = hashlib.sha256(os.fsencode(os.path.realpath(main))).hexdigest()
    return "%s-%s" % (socket.gethostname(), digest[:CLONE_HASH_DIGITS])


# --- the read -------------------------------------------------------------------


class Standing(NamedTuple):
    """The label half of an issue's Standing: its state (OPEN or CLOSED),
    every label, the live phase (live_phase), the text of every phase label
    (phase_labels_text), and whether it carries orch:running, needs-human,
    orch:limited and orch:sync."""

    state: str
    labels: List[str]
    phase: str
    phase_labels: str
    running: bool
    human: bool
    limited: bool
    sync: bool

    def is_done(self) -> bool:
        """Whether the issue carries orch:done."""
        return label_listed(self.labels, phase_label("done"))

    def is_sync(self) -> bool:
        """Whether it is a sync request - orch:sync on an issue at orch:done
        with no live phase: an issue with a live phase label is its
        phase's, and one with orch:sync but no orch:done is no sync
        request."""
        return self.sync and not self.phase and self.is_done()

    def session_phase(self) -> str:
        """The phase word of the session it starts: sync for a sync request,
        else the live phase."""
        return STANDING_SYNC_PHASE if self.is_sync() else self.phase

    def pickable(self) -> bool:
        """The label half of the Pickup rule: open, with a live phase or a
        sync request, and neither running nor waiting on the human. The
        limit pause is the tick's own check."""
        return (self.state == "OPEN" and bool(self.phase or self.is_sync())
                and not self.running and not self.human)

    def startable(self, open_count: int) -> bool:
        """The Pickup rule on the label half and the issue's count of open
        blockers: pickable, and a sync request, which no blocker holds back,
        or an issue with no open blocker."""
        return self.pickable() and (self.is_sync() or open_count == 0)


def standing_of(state: str, labels: Sequence[str]) -> Standing:
    """The label half of Standing from a <state> and <labels>, with no
    GitHub call - bash standing_set."""
    return Standing(state, list(labels), live_phase(labels), phase_labels_text(labels),
                    label_listed(labels, STANDING_RUNNING_LABEL),
                    label_listed(labels, STANDING_HUMAN_LABEL),
                    label_listed(labels, STANDING_LIMITED_LABEL),
                    label_listed(labels, STANDING_SYNC_LABEL))


def startable_standing(row: FlowRow) -> Optional[Standing]:
    """The Standing of the flow issue <row>, read from the row with no GitHub
    call, or None where the Pickup rule starts no session on it."""
    standing = standing_of(row.state, row.labels)
    return standing if standing.startable(len(open_blockers(row.blockers))) else None


def standing_read_or_raise(gh, issue) -> Standing:
    """Issue <issue>'s state and labels, read once through the gh adapter
    <gh>, as its Standing: GhFailed with gh's stderr where the read fails,
    printing nothing."""
    state, labels = gh.issue_state_labels(issue)
    return standing_of(state, labels)


def standing_read(gh, issue) -> Tuple[Optional[Standing], str]:
    """standing_read_or_raise's Standing and "" - bash standing_read; (None,
    gh's reason) where the read fails, printing nothing, for a caller that
    words its own death."""
    try:
        return standing_read_or_raise(gh, issue), ""
    except GhFailed as failed:
        return None, gh_reason(failed.stderr)


def standing_read_or_die(gh, issue: str) -> Standing:
    """standing_read_or_raise of issue #<issue>, dying through gh_or_die "gh
    could not read issue #<issue>: <reason>" where the read fails, an answer
    that does not parse included."""
    return gh_or_die("read issue #" + issue, standing_read_or_raise, gh, int(issue))


def standing_open_or_die(gh, issue: str) -> Standing:
    """standing_read_or_die of issue #<issue>, dying "issue #<issue> is
    closed" unless the issue is open."""
    standing = standing_read_or_die(gh, issue)
    if standing.state != "OPEN":
        die("issue #%s is closed" % issue)
    return standing


def standing_human_guard(gh, issue: str) -> Standing:
    """Issue #<issue>'s Standing, read once; dies unless it is open and
    carries needs-human - bash standing_human_guard."""
    standing = standing_open_or_die(gh, issue)
    if not standing.human:
        die("issue #%s does not carry %s" % (issue, STANDING_HUMAN_LABEL))
    return standing


# --- the claims -----------------------------------------------------------------


def claims_read(gh) -> Tuple[Optional[List[ClaimRow]], str]:
    """The claims on origin, read once through the gh adapter <gh>, by
    issue number, and "" - bash standing_claims_read; (None, the reason)
    where origin cannot be read, saying nothing, for a caller that stays
    silent."""
    try:
        return gh.claim_list(), ""
    except GhFailed as failed:
        return None, gh_reason(failed.stderr)


def claims_read_or_die(gh) -> List[ClaimRow]:
    """claims_read, dying "could not list the claims on origin: <reason>"
    where origin cannot be read."""
    claims, reason = claims_read(gh)
    if claims is None:
        die("could not list the claims on origin: " + reason)
    return claims


def claim_of(claims: Sequence[ClaimRow], issue) -> Optional[ClaimRow]:
    """The claim <claims> hold on issue <issue>; None when none is held -
    bash standing_claim_fields."""
    return next((claim for claim in claims if claim.issue == str(issue)), None)


def standing_claim(gh, claim: ClaimRow) -> Tuple[int, str]:
    """Creates <claim> on origin, exactly its fields - bash standing_claim:
    (0, "") taken, (2, "") a lost race, (1, the reason) any other
    failure."""
    try:
        taken = gh.claim_create(int(claim.issue), claim.phase, int(claim.pid), claim.host,
                                claim.started)
    except GhFailed as failed:
        return 1, gh_reason(failed.stderr)
    return (0, "") if taken else (2, "")


def standing_claims(gh, claims: Sequence[ClaimRow]) -> Tuple[int, str]:
    """standing_claim for each of <claims> together: all of them are taken or
    none is, the lost race then of any one of them."""
    try:
        taken = gh.claims_create(claims)
    except GhFailed as failed:
        return 1, gh_reason(failed.stderr)
    return (0, "") if taken else (2, "")


# --- single writes --------------------------------------------------------------


def standing_relabel_one(gh, issue, add: Sequence[str] = (), remove: Sequence[str] = ()) -> str:
    """One label write on issue <issue>: "" when it landed, else the reason,
    printing nothing - each caller words its own death or warning. A single
    write, not a chain."""
    try:
        gh.issue_relabel(int(issue), add=add, remove=remove)
    except GhFailed as failed:
        return gh_reason(failed.stderr)
    return ""


def standing_resume(gh, issue) -> str:
    """Removes needs-human from issue <issue>, one write: "" or the
    reason."""
    return standing_relabel_one(gh, issue, remove=[STANDING_HUMAN_LABEL])


def standing_sync_request(gh, issue) -> str:
    """The sync request transition - adds orch:sync to issue <issue>, one
    write: "" or the reason."""
    return standing_relabel_one(gh, issue, add=[STANDING_SYNC_LABEL])


def standing_begin(gh, issue, limited: bool = False) -> str:
    """Pickup's last step - removes orch:limited from issue <issue> when
    <limited>, then adds orch:running. It never dies and does not stop the
    issue: "" when both landed, else the failed write's step wording, "step
    removing orch:limited failed: <reason>" or "step adding orch:running
    failed: <reason>"."""
    if limited:
        reason = standing_relabel_one(gh, issue, remove=[STANDING_LIMITED_LABEL])
        if reason:
            return "step removing %s failed: %s" % (STANDING_LIMITED_LABEL, reason)
    reason = standing_relabel_one(gh, issue, add=[STANDING_RUNNING_LABEL])
    if reason:
        return "step adding %s failed: %s" % (STANDING_RUNNING_LABEL, reason)
    return ""


# --- the chain ------------------------------------------------------------------


class OpeningStop(NamedTuple):
    """The stop of the attempt that opened a landed record, kept in it as
    its `opened` line: the stop's kind, phase and detail, and the PR's head SHA
    for a `ci` stop, "" for any other."""
    kind: str
    phase: str
    detail: str
    head: str = ""


class NotedStop(NamedTuple):
    """The stop a landed record's `stop` line notes for the wrapper's
    backstop line: the stop's kind and the first line stop_note recorded."""
    kind: str
    first: str


def opened_read(value: str) -> Optional[OpeningStop]:
    """The opening stop an `opened` line's <value> holds - its kind, phase
    and detail, and its head where it has one, a JSON array of three or four
    strings - or None when it holds no such array."""
    try:
        stop = json.loads(value)
    except (ValueError, RecursionError):
        # An array nested too deep is a RecursionError.
        return None
    if not (isinstance(stop, list) and len(stop) in (3, 4)
            and all(isinstance(part, str) for part in stop)):
        return None
    return OpeningStop(*stop)


class Chain:
    """One chain transition's writes on issue <issue>, through the gh
    adapter <gh>: the writes that landed, seeded with <landed>, and the
    landed record at <state_file> ("" for none), whose landed writes the
    chain takes up and skips. Every failure dies naming the writes that landed and that the claim
    stays held."""

    def __init__(self, gh, issue: str, landed: Sequence[str] = (), state_file: str = "") -> None:
        self.gh = gh
        self.issue = issue
        self.landed = list(landed)
        self.done: List[str] = []
        self.state_file = state_file
        for value in self.values("landed"):
            self.done.append(value)
            self.landed.append(value)

    def _record(self) -> List[Tuple[str, str]]:
        """The landed record's lines, each (key, value); none without one."""
        text = read_raw(self.state_file) if self.state_file else None
        rows = []
        for line in (text or "").split("\n"):
            if line:
                key, _, value = line.partition("\t")
                rows.append((key, value))
        return rows

    def put(self, key: str, value: str) -> None:
        """Records the line in the landed record; nothing without one. A
        line that cannot be written ends the attempt: it dies "could not
        write the <key> line to the landed record", with the writes that
        landed and that the claim stays held."""
        if not self.state_file:
            return
        text_file_append(self.state_file, "%s\t%s" % (key, value),
                         "could not write the %s line to the landed record%s"
                         % (key, self.landed_suffix()))

    def values(self, key: str) -> List[str]:
        """The values of the record's <key> lines, oldest first; none
        without a record."""
        return [value for have, value in self._record() if have == key]

    def get(self, key: str) -> Optional[str]:
        """The value of the record's newest <key> line; None when there is
        none."""
        values = self.values(key)
        return values[-1] if values else None

    def landed_suffix(self) -> str:
        """What a death's clause ends with: the writes that landed and that
        the claim stays held."""
        return " - writes that landed: %s; the claim stays held" % (
            ", ".join(self.landed) or "none")

    def die(self, clause: str) -> NoReturn:
        """Dies with <clause>, the writes that landed and that the claim
        stays held."""
        die(clause + self.landed_suffix())

    def add(self, write: str) -> None:
        """Notes <write> as landed."""
        self.landed.append(write)
        self.done.append(write)
        self.put("landed", write)

    def stop_note(self, kind: str, text: str) -> None:
        """Records the stop's <kind> and the first line of <text> that is
        neither blank nor its hidden marker, for the wrapper's backstop
        line."""
        first = next((line for line in text.split("\n")
                      if line and not line.startswith("<!--")), "")
        self.put("stop", "%s\t%s" % (kind, first))

    def noted_stop(self) -> Optional[NotedStop]:
        """The stop the record's newest `stop` line notes, as stop_note
        wrote it; None without a record, without a `stop` line, or when
        that newest line holds no tab - an older line is never read."""
        line = self.get("stop")
        if line is None or "\t" not in line:
            return None
        kind, _, first = line.partition("\t")
        return NotedStop(kind, first)

    def recorded_stop(self) -> Optional[OpeningStop]:
        """The opening stop the chain's record holds - the stop of the
        attempt that opened the record, its newest readable `opened` line;
        None without one."""
        for value in reversed(self.values("opened")):
            stop = opened_read(value)
            if stop is not None:
                return stop
        return None

    def opening_stop(self, fallback: OpeningStop) -> OpeningStop:
        """The opening stop the chain's stop runs with: its record's
        (recorded_stop) when it holds one. Otherwise the caller's <fallback>,
        first recorded as a new `opened` line (nothing
        without a record); a line that cannot be written dies as put does,
        before any GitHub write."""
        recorded = self.recorded_stop()
        if recorded is not None:
            return recorded
        self.put("opened", json.dumps(list(fallback)))
        return fallback

    def step(self, name: str, what: str, write: Callable[[], None]) -> None:
        """One adapter write: skipped when an earlier attempt landed <name>;
        else <write> run, a gh failure dying "could not <what> on issue
        #<issue>: <reason>", a success noting <name> as landed."""
        if name in self.done:
            return
        try:
            write()
        except GhFailed as failed:
            self.die("could not %s on issue #%s: %s"
                     % (what, self.issue, gh_reason(failed.stderr)))
        self.add(name)

    def relabel(self, add: Sequence[str] = (), remove: Sequence[str] = ()) -> None:
        """One label edit adding <add> and removing <remove>, noted "added
        <label>, removed <label>" and failing "could not add <label>, remove
        <label>", the added ones first."""
        pairs = [("add", "added", label) for label in add] + [
            ("remove", "removed", label) for label in remove]
        self.step(", ".join("%s %s" % (past, label) for _, past, label in pairs),
                  ", ".join("%s %s" % (verb, label) for verb, _, label in pairs),
                  lambda: self.gh.issue_relabel(recorded_number(self.issue), add=add,
                                                remove=remove))

    def timeline(self, purpose: str, note: Optional[Tuple[str, str]] = None):
        """The issue's comments, read once; dies naming <purpose> and why
        the read failed, the stop <note>'s kind and text, when given,
        recorded first by stop_note."""
        entries, reason = timeline_read(self.gh, self.issue)
        if entries is None:
            if note is not None:
                self.stop_note(*note)
            self.die("could not read issue #%s's comments to %s: %s"
                     % (self.issue, purpose, reason or comments.UNPARSED))
        return entries

    def comment(self, name: str, what: str, text: str) -> None:
        """Posts <text> as a comment, once only: skipped when an earlier
        attempt landed <name>. Where the record says an earlier attempt
        tried it, the comments are read first: a body that is <text>,
        trailing whitespace aside, counts as landed with no post, and a
        failed read dies posting nothing. Otherwise the try is recorded and
        <text> posted."""
        if name in self.done:
            return
        if name in self.values("tried"):
            entries = self.timeline("check for this stop's comment")
            if timeline_has_body(entries, text):
                self.add(name)
                return
        self.put("tried", name)
        self.step(name, what, lambda: self.gh.issue_comment(recorded_number(self.issue),
                                                            body=text))

    def release(self) -> None:
        """Removes orch:running, then deletes the claim ref, last."""
        self.relabel(remove=[STANDING_RUNNING_LABEL])
        self.step("deleted the claim ref", "delete the claim ref",
                  lambda: self.gh.claim_delete(recorded_number(self.issue)))


# --- chain transitions ----------------------------------------------------------


def standing_claim_release(chain: Chain) -> None:
    """Only releases the claim - orch:running removed, then the claim ref
    deleted - with no comment, no other label and nothing counted."""
    chain.stop_note("claim release", "could not release the claim")
    chain.release()


def standing_pause(gh, issue: str, reason: str) -> None:
    """Ends a session's turn with the phase unchanged - the claim on issue
    #<issue> released, nothing else. <reason> seeds the writes that
    landed."""
    Chain(gh, issue, [reason] if reason else []).release()


def standing_move_label(chain: Chain, phase: str) -> None:
    """Makes the issue's phase label the one for <phase> - every other phase
    label it carries removed - in one edit, noted as "moved the phase label
    to <label>". A failed read of its labels dies with the writes that
    landed."""
    n = recorded_number(chain.issue)
    try:
        _, labels = chain.gh.issue_state_labels(n)
    except GhFailed as failed:
        chain.die("could not read the labels on issue #%s: %s"
                  % (chain.issue, gh_reason(failed.stderr)))
    label = phase_label(phase)
    remove = [phase_label(p) for p in phase_labels_in(labels) if p != phase]
    chain.step("moved the phase label to " + label, "move the phase label to " + label,
               lambda: chain.gh.issue_relabel(n, add=[label], remove=remove))


def standing_finish(gh, issue: str, phase: str, reason: str, state_file: str,
                    clock: Callable[[], float] = time.time) -> None:
    """A finished phase's close under its claim on issue #<issue>: the phase
    label moved to <phase>, then <phase> recorded in the state file at
    <state_file> (updated stamped with the time <clock> reads), then the
    claim released. <reason> names what was done, and seeds the writes that
    landed. The label moves before the phase is recorded, so a failure
    between the two leaves the label one step ahead, never behind."""
    chain = Chain(gh, issue, [reason] if reason else [])
    standing_move_label(chain, phase)
    if not phase_write_try(state_file, phase, clock):
        chain.die("could not record phase %s in %s" % (phase, state_file))
    chain.landed.append("recorded phase " + phase)
    chain.release()


def standing_ask(chain: Chain, phase: str, text: str, handle: str) -> None:
    """Posts <text> as <phase>'s question comment - the hidden marker line,
    <handle> @mentioned, <text>, a code fence it leaves open closed, then the
    reply instructions - adds needs-human, then releases the claim. The marker
    is written first, so a phase it refuses dies before any write."""
    marker = marked_comment_write("question", phase)
    body = ("%s@%s\n\n%s\nReply in one comment like `1: A, 2: recommended, 3: <free text>`"
            " (`all: recommended` accepts everything).\n"
            % (marker, handle, fence_closed(text)))
    chain.comment("posted the %s question comment" % phase,
                  "post the %s question comment" % phase, body)
    chain.relabel(add=[STANDING_HUMAN_LABEL])
    chain.release()


def standing_reenter(chain: Chain, phase: str, text: str, handle: Callable[[], str]) -> None:
    """The automatic re-entry, under the claim. With fewer than two re-entry
    comments of <phase> in a row it posts <text> as a re-entry comment - no
    @mention, no label change - then releases the claim; with two or more
    it asks instead, @mentioning the handle <handle> answers, noting that.
    Either way a code fence <text> leaves open is closed before the note
    after it.
    A timeline that cannot be read dies with the claim held and no write."""
    entries = chain.timeline("count the automatic re-entries in a row")
    if timeline_reentry_count(entries, phase) >= 2:
        question = ("%s\n\nThis follows two automatic re-entries of the %s loop, so it asks"
                    " instead of starting another.\n" % (fence_closed(text), phase))
        standing_ask(chain, phase, question, handle())
        return
    marker = marked_comment_write("reentry", phase)
    chain.comment("posted the %s re-entry comment" % phase, "post the re-entry comment",
                  "%s%s\n\nThe watcher starts another %s loop.\n"
                  % (marker, fence_closed(text), phase))
    chain.release()


def standing_stop_write(chain: Chain, kind: str, text: str, label: str,
                        remove: str = "") -> None:
    """The write chain of a stop: adds <label> (removing <remove> when
    given) in one edit, posts <text> as the <kind> comment, then releases
    the claim, last."""
    chain.stop_note(kind, text)
    chain.relabel(add=[label], remove=[remove] if remove else [])
    chain.comment("posted the %s comment" % kind, "post the %s comment" % kind, text)
    chain.release()


def failure_closing(phase: str, head: str) -> str:
    """What the failure stop of <phase> says to do next: for a `ci` stop, over a
    PR at the head SHA <head>, how the watcher looks at the PR again, and for
    any other that the label's removal starts it again."""
    if phase == STANDING_CI_PHASE:
        return ("The issue is labelled %s. The watcher does not look at the commit %s again. The"
                " way on is a new commit on the PR, or, when the checks look flaky, a rerun of them"
                " on GitHub; then remove the label." % (STANDING_HUMAN_LABEL, head))
    return ("The issue is labelled %s; nothing is retried automatically except a usage-limit stop"
            " labelled `%s`. Remove the label to have the watcher start %s again."
            % (STANDING_HUMAN_LABEL, STANDING_LIMITED_LABEL, phase_text(phase)))


def standing_stop(chain: Chain, kind: str, phase: str, detail: str, head: str = "") -> None:
    """Ends a phase that will not run (<kind> refusal) or did not finish
    (failure): adds needs-human and removes orch:limited, comments - the
    hidden marker line, naming the PR's <head> on a `ci` stop, then the phase
    and <detail>, or on a `base` stop, after which nothing failed, <detail>
    alone - then releases the claim. A code fence <detail> leaves open is
    closed, so the next steps after it are text, and a <detail> beginning with
    a fence goes on a line of its own, after a blank line, so its opener stays
    one. The marker is written first: a refusal of the writer dies before any
    write."""
    marker = marked_comment_write(kind, phase, head)
    what = phase_text(phase)
    if kind == "refusal":
        text = ("%sAutopilot refused to run %s:%s\n\nThe issue is labelled %s. Remove the"
                " label once this is settled and the watcher picks %s up again.\n"
                % (marker, what, after_label(detail), STANDING_HUMAN_LABEL, what))
    elif phase == STANDING_BASE_PHASE:
        text = "%s%s\n" % (marker, fence_closed(detail))
    else:
        text = "%sAutopilot failed in %s:%s\n\n%s\n" % (
            marker, what, after_label(detail), failure_closing(phase, head))
    standing_stop_write(chain, kind, text, STANDING_HUMAN_LABEL, STANDING_LIMITED_LABEL)


def standing_sync_finish(chain: Chain) -> None:
    """A finished sync's close under its claim - orch:sync removed, then the
    claim released. orch:done stays and no phase is recorded."""
    chain.relabel(remove=[STANDING_SYNC_LABEL])
    chain.release()


class PrApproval(enum.Enum):
    """Whether the PR of a synced issue is approved for merging as its sync
    ends: it is, it is not, or that could not be told."""
    GIVEN = enum.auto()
    NONE = enum.auto()
    UNKNOWN = enum.auto()


# What a dropped-intent stop's comment opens with under its marker line, which
# tells it from a sync's failure stop.
SYNC_DROPPED_OPENING = "The sync was pushed, but its resolvers dropped these intents:"


def dropped_following(issue: str, auto_sync: bool, approval: PrApproval) -> str:
    """What the dropped-intent stop's comment on issue <issue> says to do and
    what follows: the merge of a PR whose <approval> is given, the next sync,
    as <auto_sync> has it, of one with none, and both where that could not be
    told."""
    if approval is PrApproval.GIVEN:
        return ("The PR is approved for merging: removing %s accepts the dropped intents and lets"
                " the watcher merge it. To reject one, restore it on the branch first, then"
                " approve the PR again with `orch.sh autopilot merge %s`, which also removes the"
                " label: a new commit withdraws the approval. The issue no longer carries %s."
                % (STANDING_HUMAN_LABEL, issue, STANDING_SYNC_LABEL))
    sync_now = "orch.sh autopilot sync %s" % issue
    if auto_sync:
        next_sync = ("Once the label is gone, the watcher files a new sync request by itself"
                     " once the PR conflicts with its base and the base's CI is not failing (a PR"
                     " that repairs the base's breakage does not wait for that CI); or run `%s` to"
                     " sync now."
                     % sync_now)
    else:
        next_sync = "To sync again, run `%s`." % sync_now
    if approval is PrApproval.UNKNOWN:
        following = ("It could not be told whether the PR is approved for merging. If it is,"
                     " removing %s also lets the watcher merge it, and restoring an intent"
                     " withdraws the approval, so approve the PR again after that. If it is not,"
                     " nothing is merged. %s" % (STANDING_HUMAN_LABEL, next_sync))
    else:
        following = next_sync
    return ("Review the dropped intents; if you accept them, remove %s. To reject one, restore it"
            " on the branch first, then remove the label. The issue no longer carries %s. %s"
            % (STANDING_HUMAN_LABEL, STANDING_SYNC_LABEL, following))


def standing_sync_dropped(chain: Chain, intents: str, auto_sync: bool,
                          approval: PrApproval) -> None:
    """The dropped-intent stop of a sync that was pushed: orch:sync removed
    and needs-human added in one edit, a failure-kind stop comment marked
    with the phase word sync listing <intents>, a code fence they leave open
    closed before what follows, then the claim released. It asks nothing;
    <auto_sync> and <approval>, the PR's, pick what the comment says
    follows."""
    text = "%s%s\n\n%s\n\nNo reply is needed. %s\n" % (
        marked_comment_write("failure", STANDING_SYNC_PHASE), SYNC_DROPPED_OPENING,
        fence_closed(intents), dropped_following(chain.issue, auto_sync, approval))
    standing_stop_write(chain, "failure", text, STANDING_HUMAN_LABEL, STANDING_SYNC_LABEL)


def standing_limit_stop(chain: Chain, phase: str, reset: str, pause: str, rc: int, log: str,
                        cause: str = "") -> None:
    """Ends a phase whose session stopped on a limit - a usage limit, or
    with <cause> github a GitHub API rate limit. With fewer than two limit
    stops of the phase before it, whatever their causes, a usage-limit stop
    adds orch:limited, comments, then releases the claim; a GitHub limit
    stop adds no label: it comments, then releases the claim. The third in a
    row takes the failure path, naming the cause. The first comments read
    that succeeds fixes the stop's kind and count in the landed record for
    every later attempt; a read that fails fixes nothing, and dies. <reset>
    is "" when the session named none; <pause> is the time the limit file
    holds."""
    what = "the GitHub API rate limit" if cause else "a usage limit"
    when = " (resets %s)" % reset if reset else " (the session gave no reset time)"
    stopped = "the session stopped on %s%s and exited with code %s" % (what, when, rc)
    plan = chain.get("plan")
    if plan is None:
        entries = chain.timeline("count the stops in a row", note=("limit stop", stopped))
        count = timeline_limit_count(entries, phase)
        plan = "third" if count >= 2 else "count:%d" % count
        chain.put("plan", plan)
    if plan == "third":
        standing_stop(chain, "failure", phase, "%s, the third in a row in %s; log: %s"
                      % (stopped, phase_text(phase), code_span(log)))
        return
    retry = int(plan[len("count:"):]) + 1
    marker = marked_comment_write("limited", phase, cause)
    if cause:
        text = ("%sThe session stopped on the GitHub API rate limit in %s, which resets %s.\n\n"
                "Retry %d of 2: the issue is picked up again by the next tick, no label is"
                " added.\n\nLog: %s\n"
                % (marker, phase_text(phase), reset or pause, retry, code_span(log)))
        chain.stop_note("limit stop", text)
        chain.comment("posted the limit stop comment", "post the limit stop comment", text)
        chain.release()
        return
    at = (", which resets " + reset if reset else
          "; it gave no reset time, so the watcher falls back to a one-hour limit pause, until "
          + pause)
    text = ("%sThe session stopped on a usage limit in %s%s.\n\nThe issue is labelled %s; retry"
            " %d of 2, started once the limit pause has passed.\n\nLog: %s\n"
            % (marker, phase_text(phase), at, STANDING_LIMITED_LABEL, retry, code_span(log)))
    standing_stop_write(chain, "limit stop", text, STANDING_LIMITED_LABEL)


# --- start ----------------------------------------------------------------------


def standing_start(gh, issue: str, plan_file: str, ready: str, state_file: str) -> None:
    """`autopilot start <issue> <plan-file>`, bash standing_start: the
    planning close's last step. Refuses an issue that is not a plain number,
    a missing plan file, an issue whose read fails, a closed issue, one
    without the repo's <ready> label (its ready-for-agent) and one already
    carrying a phase label; then checks the plan as the 01-plan handoff with its `##
    Autopilot` block required, its FAIL lines on stderr, refusing an invalid
    one. Past them it posts the text it checked as the plan comment, then
    adds the first phase's label - last, so an issue a failed post leaves
    unlabelled is never picked up - and prints the two lines saying so, then,
    for an issue with an open blocker, a third naming each. An issue in a loop
    of open blockers, which no watcher would ever start, and a failed blocker
    read are refused before the post. <state_file> is the flow state the
    plan's rule is built from, in one read; one that is missing or cannot be
    read is no refusal."""
    if not plain_number(issue):
        die("issue must be a plain issue number, got: " + issue)
    if not os.path.isfile(plan_file):
        die("plan file not found: " + plan_file)
    standing = standing_open_or_die(gh, issue)
    if not label_listed(standing.labels, ready):
        die("issue #%s does not carry the '%s' label - an autopilot flow starts from a ready"
            " issue" % (issue, ready))
    if standing.phase_labels:
        die("issue #%s already carries the phase label %s - it is already an autopilot flow"
            % (issue, standing.phase_labels.split(" ", 1)[0]))
    rule = handoff_rule(flow_state_get_many(state_file, ("host_fallbacks",)),
                        autopilot_block=True)
    with contextlib.redirect_stdout(sys.stderr):
        status, text = handoff_read_checked(plan_file, "01-plan.md", rule)
    if status != 0:
        die("plan %s is not valid - nothing posted" % plan_file)
    number = int(issue)
    blockers = gh_or_die("read the blockers of issue #%d" % number, gh.issue_blockers, number)
    own_open = [row.number for row in open_blockers(blockers) if row.foreign is None]
    loop = waiting_loop(gh, number, own_open)
    if loop is not None:
        die("these issues wait for each other: %s - nothing posted; remove one of these blockers"
            " first" % loop)
    url = handoff_comment_post_url(gh, issue, "01-plan", text)
    if url is None:
        raise SystemExit(1)
    first = phase_label(PHASES[0])
    try:
        gh.issue_relabel(number, add=[first])
    except GhFailed as failed:
        die("posted the 01-plan comment on issue #%s but adding %s failed: %s - the issue is"
            " unlabelled, so no watcher picks it up; re-run autopilot start"
            % (issue, first, gh_reason(failed.stderr)))
    stdout_write("posted the plan comment on issue #%s%s\n" % (issue, ": " + url if url else ""))
    stdout_write("added %s to issue #%s\n" % (first, issue))
    waits = open_references(blockers)
    if waits:
        stdout_write("waits for %s\n" % waits)
