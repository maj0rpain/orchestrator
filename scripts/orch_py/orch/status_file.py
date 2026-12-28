"""The Status file module, a concept module with no noun: the file a tick
writes at its start and at its end with what it saw and did, for a reader
outside the clone. Its age shows whether the watcher is alive. A tick, and `tick
--queue` between two ticks, also writes it as soon as a queue part is over: then the
part merge_queue and written_at alone change, so a tick that dies later loses no
merge.

The file is <autopilot dir>/status.json, one JSON object:
  format      FORMAT; a reader leaves a file with another alone
  written_at  when it was written
  repo        the Repo, [HOST/]OWNER/REPO, or null where none resolves
  version     the version of the plugin the tick runs, or null
  cap, sync_slots  the settings the tick ran with
and the parts running, needs_human, up_next and pauses, each {"read_at": when
its data was read, "items": [...]}, and left out until it has been read once:
  running  each issue with a claim, by number: issue, title, phase,
           started_at (when the claim was taken), and, for a claim of this
           clone, log (its session log's file name), alive (whether its
           process is) and tickets (the numbers of the ticket worktrees in
           its side checkout). log is null until the session has one; log and
           alive are null, and tickets empty, for another clone's claim
  needs_human  each open needs-human issue `autopilot questions` lists, by
           number: issue, title, phase, kind (question, replied or stop, as
           orch.needs_human tells them, or unknown until a read of its
           comments works), and the url and commented_at (its time) of the
           comment the kind is about, or the issue's own url and null where
           there is none. Beside its items the part holds seen: by issue
           number, the time of the issue's last change when its comments were
           last read, for the issues left out too, so a tick reads again only
           those of an issue that has changed since
  up_next  the issues the tick ranked, in its order, then those only an open
           blocker holds back, oldest first: issue, title, phase, reason (one
           of the reason words below) and blockers, the open ones named as
           orch.blockers names them, under the reason BLOCKED alone
  pauses   each Limit pause that holds: kind (usage, github or early) and
           until, its end
The part merge_queue has no items. The Queue status module (orch/queue_status.py) keeps it
and describes it.
Every time is a UTC timestamp, YYYY-MM-DDTHH:MM:SSZ. A title nothing has read
yet is null.

Nothing here stops a tick or changes its exit status: a file that cannot be
written, and a local read that fails, are warned about, the part concerned
keeping its last data. It makes no GitHub read itself - the needs-human
issues' are the tick's, handed to it - and opens no session log.
"""
from __future__ import annotations

import json
import os
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple, Union

from orch import liveness
from orch.autopilot_session import autopilot_dir
from orch.blockers import open_blockers, reference
from orch.checkout import Checkout, checkouts, ticket_worktrees_among
from orch.common import (capture, err_line, file_write_atomic, json_object, plain_number, read_raw,
                         warn)
from orch.flow_state import now
from orch.gh import ClaimRow, FlowRow, StateRow, label_listed
from orch.issue_timeline import Entry
from orch.needs_human import Pending, may_need_human, pending_of, pending_unknown
from orch.queue_status import MERGE_QUEUE, Item, Part, QueueStatus, are_items, is_merge_queue
from orch.standing import STANDING_HUMAN_LABEL, Standing, host_id, standing_of

FORMAT = 1
RUNNING, NEEDS_HUMAN, UP_NEXT, PAUSES = "running", "needs_human", "up_next", "pauses"
PARTS = (RUNNING, NEEDS_HUMAN, UP_NEXT, PAUSES, MERGE_QUEUE)

# Why an issue of up_next was not started: no free place under the cap (or, for
# a sync request, the sync slots), its open blockers, a Limit pause, an earlier
# session of this clone still ending, or a held pickup: its PR's CI and its
# base's are failing, or could not be read. NO_PLACE is also the reason of an
# issue whose claim, listed by the tick's claims read, was freed since, and
# which a step of the tick then claimed and released: it waits for the next
# tick, even where the cap has room.
NO_PLACE, BLOCKED, PAUSED, ENDING, CI = "no-place", "blocked", "pause", "ending", "ci"


def status_path(main: str) -> str:
    """The status file's path under the main checkout <main>."""
    return autopilot_dir(main) + "/status.json"


def _is_part(value: object) -> bool:
    """Whether <value> has a part's shape, as far as a tick relies on it: a
    list of items, and any seen an object."""
    return (isinstance(value, dict) and are_items(value.get("items"))
            and isinstance(value.get("seen", {}), dict))


def _has_shape(name: str, value: object) -> bool:
    """Whether <value> has the shape of the part <name>."""
    return is_merge_queue(value) if name == MERGE_QUEUE else _is_part(value)


def parts_of(status: Mapping[str, object]) -> Dict[str, Part]:
    """The parts <status>, a status file's object, holds, without any that is
    not one."""
    return {name: status[name] for name in PARTS if _has_shape(name, status.get(name))}


def _last_status(main: str) -> Dict[str, Any]:
    """The object of the last status file under <main>; an empty one when it is
    missing, cannot be read, does not parse or has another format."""
    last = json_object(read_raw(status_path(main)) or "")
    return last if last.get("format") == FORMAT else {}


def _human_item(row: StateRow, pending: Optional[Pending]) -> Optional[Item]:
    """The needs_human item of the issue <row>, which waits for <pending>;
    None where that is nothing."""
    if pending is None:
        return None
    return {"issue": row.number, "title": row.title, "phase": pending.phase,
            "kind": pending.kind, "url": pending.url or row.url,
            "commented_at": pending.commented_at or None}


def _human_item_now(row: StateRow, standing: Standing, last_item: Optional[Item],
                    last_seen_at: Optional[str],
                    entries_of: Callable[[int], Optional[List[Entry]]],
                    ) -> Tuple[Optional[Item], Optional[str]]:
    """The needs_human item of the issue <row>, of <standing>, and its seen
    time, each None for none. <last_item> and <last_seen_at> are the last
    file's, which stand where the issue has not changed since. Where
    <entries_of> cannot read its comments they stand too, but for an item of
    unknown kind where the last file has none to keep."""
    if last_seen_at == row.updated_at:
        return last_item, last_seen_at
    entries = entries_of(row.number)
    if entries is not None:
        return _human_item(row, pending_of(standing, entries)), row.updated_at
    if last_item is None and (last_seen_at is None or standing.session_phase()):
        return _human_item(row, pending_unknown(standing)), last_seen_at
    return last_item, last_seen_at


class StatusFile:
    """One tick's status file under the main checkout <main>: begin writes it
    with the last file's parts, the tick then tells it what it reads and does,
    and end builds the parts from that and writes it again. A part the tick
    never told of keeps its last data and read time. queue_part_over writes it
    between the two, and is the one write of a `tick --queue`. What becomes of the
    merge queue the tick tells its <queue>, the QueueStatus, itself."""

    def __init__(self, main: str, git, env: Mapping[str, str], clock: Callable[[], float],
                 head: Mapping[str, object]) -> None:
        self.main = main
        self.git = git
        self.env = env
        self.clock = clock
        self.head = head
        last = _last_status(main)
        self.parts = parts_of(last)
        # What the file holds, or with no usable last one is to hold.
        self.file: Dict[str, Any] = last or self._head_now()
        # Each title known, by issue: the last file's, then the listings'.
        self.titles: Dict[int, Optional[str]] = {
            item.get("issue"): item.get("title")
            for name in (RUNNING, UP_NEXT) for item in self._items(name)}
        # The claims held, None until the tick has read them.
        self.claims: Optional[List[ClaimRow]] = None
        self.claims_read_at = ""
        self.queue = QueueStatus(self.parts.get(MERGE_QUEUE), clock)

    def _items(self, name: str) -> List[Item]:
        """The items of the part <name>; none when it was never read."""
        return self.parts[name]["items"] if name in self.parts else []

    def _head_now(self) -> Dict[str, Any]:
        """All the file holds beside its parts, as this tick has it."""
        return {"format": FORMAT, "written_at": now(self.clock), **self.head}

    def _write(self) -> None:
        """Writes the file with every part as it is now."""
        self._queue_build()
        self._file_write({**self._head_now(), **self.parts})

    def _file_write(self, status: Dict[str, Any]) -> None:
        self.file = status
        path = status_path(self.main)
        if not file_write_atomic(path, json.dumps(status, indent=2) + "\n"):
            warn("could not write the status file " + path)

    def begin(self) -> None:
        """The write at the tick's start: the last file's parts, the time
        renewed, so a tick that dies leaves both."""
        self._write()

    # --- what the tick reads and does ---

    def claims_read(self, claims: Sequence[ClaimRow]) -> None:
        """The tick's one read of the claims answered <claims>."""
        self.claims = [claim for claim in claims if plain_number(claim.issue)]
        self.claims_read_at = now(self.clock)

    def claim_gone(self, issue: str) -> None:
        """The claim on <issue> is gone."""
        self.claims = [claim for claim in self.claims or [] if claim.issue != issue]

    def claim_taken(self, claim: ClaimRow) -> None:
        """The tick took <claim>, which takes the place of any other on its issue: one
        the claims read listed there was freed since."""
        self.claims = [held for held in self.claims or [] if held.issue != claim.issue] + [claim]

    def issues_listed(self, rows: Sequence[Union[StateRow, FlowRow]]) -> None:
        """A listing answered <rows>: their titles, and which carry needs-human."""
        self.titles.update((row.number, row.title) for row in rows)
        self.queue.on_human_listed(
            {row.number for row in rows if label_listed(row.labels, STANDING_HUMAN_LABEL)})

    def needs_human_listed(self, rows: Sequence[StateRow],
                           entries_of: Callable[[int], Optional[List[Entry]]]) -> None:
        """The listing of the needs-human issues answered <rows>.
        <entries_of> reads an issue's trusted comments, None where it cannot,
        and is asked only for an issue that has changed since its last read
        that worked. Where that fails, the issue keeps its last data, being
        left out included; one with none, or that its labels alone now list,
        is of unknown kind."""
        read_at = now(self.clock)
        self.issues_listed(rows)
        last_items = {item.get("issue"): item for item in self._items(NEEDS_HUMAN)}
        last_seen = self.parts.get(NEEDS_HUMAN, {}).get("seen", {})
        items: List[Item] = []
        seen: Dict[str, str] = {}
        for row in sorted(rows, key=lambda row: row.number):
            standing = standing_of(row.state, row.labels)
            if not may_need_human(standing):
                continue
            item, seen_at = _human_item_now(row, standing, last_items.get(row.number),
                                            last_seen.get(str(row.number)), entries_of)
            if seen_at is not None:
                seen[str(row.number)] = seen_at
            if item is not None:
                items.append(dict(item, title=row.title))
        self.parts[NEEDS_HUMAN] = {"read_at": read_at, "items": items, "seen": seen}

    def flow_listed(self, ranked: Sequence[Tuple[str, str]],
                    blocked: Sequence[Tuple[FlowRow, str]]) -> None:
        """The tick ranked <ranked>, (issue, phase word) each, and found
        <blocked>, (row, phase word) each, held back by an open blocker
        alone. Until the tick says otherwise, each ranked one has the reason
        NO_PLACE: it waits for a free place, or for the next tick where its
        listed claim was freed and a step then claimed and released it."""
        items = [self._next_item(int(issue), phase, NO_PLACE) for issue, phase in ranked]
        for row, phase in blocked:
            names = [reference(blocker) for blocker in open_blockers(row.blockers)]
            items.append(self._next_item(row.number, phase, BLOCKED, names))
        self.parts[UP_NEXT] = {"read_at": now(self.clock), "items": items}

    def _next_item(self, issue: int, phase: str, reason: str,
                   blockers: Sequence[str] = ()) -> Item:
        return {"issue": issue, "title": self.titles.get(issue), "phase": phase,
                "reason": reason, "blockers": list(blockers)}

    def session_ending(self, issue: str) -> None:
        """The tick left <issue>, which it listed, to its earlier session."""
        self._waits(issue, ENDING)

    def review_held(self, issue: str) -> None:
        """The tick held the review of <issue>, which it listed, over CI."""
        self._waits(issue, CI)

    def _waits(self, issue: str, reason: str) -> None:
        """<issue>, which the tick listed, waits for <reason>."""
        for item in self._items(UP_NEXT):
            if item["issue"] == int(issue):
                item["reason"] = reason

    def passed_over(self, issue: str) -> None:
        """<issue>, which the tick listed, is no longer next: it was started or
        stopped, has changed since the listing, or another watcher claimed it
        first."""
        self.parts[UP_NEXT]["items"] = [
            item for item in self._items(UP_NEXT) if item["issue"] != int(issue)]

    # --- the merge queue ---

    def queue_part_over(self) -> None:
        """The write as soon as a queue part is over: what the file holds, with
        merge_queue and the time alone renewed."""
        self._queue_build()
        queue = {name: part for name, part in self.parts.items() if name == MERGE_QUEUE}
        self._file_write({**self.file, "written_at": now(self.clock), **queue})

    def _queue_build(self) -> None:
        """merge_queue as its QueueStatus has it now, left out while that has none."""
        part = self.queue.build(self.titles, self.claims)
        if part is not None:
            self.parts[MERGE_QUEUE] = part

    # --- the end ---

    def end(self, paused: bool, pauses_held: Callable[[], List[Tuple[str, str]]]) -> None:
        """The write at the tick's end. <paused> is whether a Limit pause
        ended it early, and <pauses_held> answers the kind and end of each
        one that holds; where it dies, the part keeps its last data."""
        self._running_build()
        self._up_next_build(paused)
        held, err, code = capture(pauses_held)
        if code:
            warn("the status file keeps its last pauses: " + err_line(err))
        else:
            self.parts[PAUSES] = {
                "read_at": now(self.clock),
                "items": [{"kind": kind, "until": until} for kind, until in held]}
        self._write()

    def _running_build(self) -> None:
        """running from the claims held, where the tick read them."""
        if self.claims is None:
            return
        me = host_id(self.env, self.main)
        scan: Optional[List[Checkout]] = []
        # One checkout scan for them all, and none where no session is ours.
        if any(claim.host == me for claim in self.claims):
            scan = checkouts(self.git)
        if scan is None:
            warn("the status file keeps its last running issues: could not read the checkouts")
            return
        items = [self._running_item(claim, claim.host == me, scan) for claim in self.claims]
        self.parts[RUNNING] = {"read_at": self.claims_read_at,
                               "items": sorted(items, key=lambda item: item["issue"])}

    def _running_item(self, claim: ClaimRow, mine: bool, scan: List[Checkout]) -> Item:
        issue = int(claim.issue)
        item: Item = {"issue": issue, "title": self.titles.get(issue), "phase": claim.phase,
                      "started_at": claim.started or None, "log": None, "alive": None,
                      "tickets": []}
        if not mine:
            return item
        alive, pid = liveness.issue_alive(self.main, claim.issue, self.env)
        log = liveness.claim_log(self.main, claim.issue, claim.phase, claim.started)
        item["log"] = os.path.basename(log) or None
        # A record naming this process is the tick's own: no session started.
        item["alive"] = alive and pid != str(os.getpid())
        paths = [checkout.path for checkout in scan]
        for side in scan:
            if side.kind == "side" and side.issue == claim.issue:
                item["tickets"] += [int(n) for n, _ in ticket_worktrees_among(paths, side.path)]
        return item

    def _up_next_build(self, paused: bool) -> None:
        """up_next less each issue with a claim, whether the claims or the
        listing were read by this tick or an earlier one; while <paused>, the
        pause is every issue's reason."""
        if UP_NEXT not in self.parts:
            return
        if self.claims is None:
            claimed = {item.get("issue") for item in self._items(RUNNING)}
        else:
            claimed = {int(claim.issue) for claim in self.claims}
        items = [item for item in self._items(UP_NEXT) if item.get("issue") not in claimed]
        if paused:
            items = [dict(item, reason=PAUSED, blockers=[]) for item in items]
        self.parts[UP_NEXT]["items"] = items
