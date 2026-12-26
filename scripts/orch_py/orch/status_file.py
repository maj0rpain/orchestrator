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
The part merge_queue has no items. It is left out until the merge queue's steps have
been taken once, and holds:
  read_at   when the merge approvals behind those steps were read
  work      the work under way, by base name, at most one item per base branch: what
            the merge queue left the base in. Each holds base; state, one of the words
            of orch.queue_work's WorkState; since, when that state began, kept while
            the state and what it is of are the same; prs, each PR the item holds, with
            its issue, title and pr (its number), none where the state is of the base
            itself; batch_pr, the number of the open batch PR, null for none; failing,
            the names of the failed checks of the base's CI, none where it is not known
            to fail; and splitting, whether a failed batch of the base is being split. A
            base in no such state has no item, and one the merge queue could not judge
            keeps its last one
  approved  each approved PR, the bases by name and each base's PRs in its queue's
            order: issue, title (the PR's), pr (its number), base, batch_pr, the
            number of the open batch PR of that base, null for none, in_batch,
            whether that holds it, left_out, why it does not, a word of
            orch.queue_work's LeftOut, and reason, why the PR waits, another of these
            words. left_out is as it was when the batch was built, kept while that is
            open, and null where it is not known, as after the last file was lost.
            reason is left_out but for a conflict with the base, found by each run of
            the merge queue, and for the split of a failed batch; it is null for a PR
            that the batch or an item of work holds. One whose issue carries
            needs-human is not listed. One whose approval could not be checked keeps
            its last entry, after the others of its base, while GitHub still lists it
            with orch:merge
  merged    each PR the watcher merged in the last 24 hours, in the order it found
            them merged: issue, title (the PR's), pr (its number), merged_at, and
            batch_pr, the number of the batch PR it was merged in, null for a PR
            merged alone. One of a batch whose merge got no answer has the time of
            the landing record (orch.batch_landing). A single PR whose merge got no
            answer may be missing
  unapproved  the PRs without an approval, with a read_at and items of its own, left
            out until they were read once: each open, ready PR of an issue at
            orch:done, by issue, that does not carry orch:merge and whose issue does
            not carry needs-human: issue, title (the issue's) and pr. They come from
            the tick's listings of the done issues and of the open PRs, read_at being
            the older one's time. Where a tick did not read both, as a queue part
            between two ticks never does, the last ones stay, but for those the
            approvals show as approved by now
A PR whose issue a listing of the tick shows with needs-human, or the tick stopped, is
in none of approved, unapproved and work, but for an item of work that holds another PR
too, and but for approved and work where the approvals were read after that listing.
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
from typing import (Any, Callable, Container, Dict, Iterable, List, Mapping, NamedTuple, Optional,
                    Sequence, Set, Tuple, Union)

from orch import liveness
from orch.autopilot_session import autopilot_dir, epoch_iso, iso_epoch
from orch.batch_pr import BatchedPr
from orch.blockers import open_blockers, reference
from orch.checkout import Checkout, checkouts, ticket_worktrees_among
from orch.common import (capture, err_line, file_write_atomic, json_object, plain_number, read_raw,
                         warn)
from orch.flow_state import now
from orch.gh import ClaimRow, FlowRow, StateRow, label_listed
from orch.issue_timeline import Entry
from orch.merge_approval import MERGE_LABEL, FlowPr, LandedPr, OpenPrs, QueuedPr
from orch.needs_human import Pending, may_need_human, pending_of, pending_unknown
from orch.queue_work import BaseWork, LeftOut, Subject, Work, WorkState
from orch.standing import (STANDING_HUMAN_LABEL, STANDING_SYNC_PHASE, Standing, host_id,
                           standing_of)

FORMAT = 1
RUNNING, NEEDS_HUMAN, UP_NEXT, PAUSES = "running", "needs_human", "up_next", "pauses"
MERGE_QUEUE = "merge_queue"
PARTS = (RUNNING, NEEDS_HUMAN, UP_NEXT, PAUSES, MERGE_QUEUE)

# How long a merge stays in merge_queue, in seconds.
MERGED_SECONDS = 24 * 60 * 60

# Why an issue of up_next was not started: no free place under the cap (or, for
# a sync request, the sync slots), its open blockers, a Limit pause, an earlier
# session of this clone still ending, or a held pickup: its PR's CI and its
# base's are failing, or could not be read.
NO_PLACE, BLOCKED, PAUSED, ENDING, CI = "no-place", "blocked", "pause", "ending", "ci"

Item = Dict[str, Any]
Part = Dict[str, Any]

# The reasons that tell of a conflict with the base.
CONFLICTS = (LeftOut.BASE_CONFLICT.value, LeftOut.CONFLICT_IN_SESSION.value)
# What the last file says of a PR it does not list, where it already held the batch.
NEWLY_APPROVED: Item = {"in_batch": False, "left_out": LeftOut.LATER.value}


class DoneListing(NamedTuple):
    """The tick's listing of the issues at orch:done, made at <read_at>: the <issues>
    that do not wait on the human, by number, oldest first. <open_prs> answers the tick's
    newest listing of the open PRs, None while there is none, and makes none."""

    issues: Sequence[int]
    read_at: str
    open_prs: Callable[[], Optional[OpenPrs]]


def status_path(main: str) -> str:
    """The status file's path under the main checkout <main>."""
    return autopilot_dir(main) + "/status.json"


def _are_items(value: object) -> bool:
    """Whether <value> is a list of items, any issue they name a number."""
    return isinstance(value, list) and all(
        isinstance(item, dict) and isinstance(item.get("issue", 0), int) for item in value)


def _is_part(value: object) -> bool:
    """Whether <value> has a part's shape, as far as a tick relies on it: a
    list of items, and any seen an object."""
    return (isinstance(value, dict) and _are_items(value.get("items"))
            and isinstance(value.get("seen", {}), dict))


def _names_pr(item: Item) -> bool:
    """Whether <item> names a PR and the issue of its flow, each by its number."""
    return isinstance(item.get("issue"), int) and isinstance(item.get("pr"), int)


def _is_merge(item: Item) -> bool:
    """Whether <item> tells of a merge what its readers rely on."""
    return _names_pr(item) and isinstance(item.get("merged_at"), str)


def _is_unapproved(value: object) -> bool:
    """Whether <value> has the shape of merge_queue's list of the PRs without an
    approval."""
    return (_is_part(value) and isinstance(value.get("read_at"), str)
            and all(map(_names_pr, value["items"])))


def _is_approved(item: Item) -> bool:
    """Whether <item> tells of an approved PR what its readers rely on."""
    return (_names_pr(item) and isinstance(item.get("base"), str)
            and isinstance(item.get("in_batch"), bool)
            and all(name in item and isinstance(item[name], (kind, type(None)))
                    for name, kind in (("batch_pr", int), ("left_out", str), ("reason", str))))


def _is_work(item: Item) -> bool:
    """Whether <item> tells of the work under way on a base what its readers rely
    on."""
    return (all(isinstance(item.get(name), str) for name in ("base", "state", "since"))
            and "batch_pr" in item and isinstance(item["batch_pr"], (int, type(None)))
            and isinstance(item.get("splitting"), bool)
            and isinstance(item.get("failing"), list)
            and all(isinstance(name, str) for name in item["failing"])
            and _are_items(item.get("prs")) and all(map(_names_pr, item["prs"])))


def _is_merge_queue(value: object) -> bool:
    """Whether <value> has the shape of the part merge_queue."""
    if not isinstance(value, dict) or not isinstance(value.get("read_at"), str):
        return False
    if not all(_are_items(value.get(name)) for name in ("work", "approved", "merged")):
        return False
    if "unapproved" in value and not _is_unapproved(value["unapproved"]):
        return False
    return (all(map(_is_work, value["work"])) and all(map(_is_approved, value["approved"]))
            and all(map(_is_merge, value["merged"])))


def _has_shape(name: str, value: object) -> bool:
    """Whether <value> has the shape of the part <name>."""
    return _is_merge_queue(value) if name == MERGE_QUEUE else _is_part(value)


def parts_of(status: Mapping[str, object]) -> Dict[str, Part]:
    """The parts <status>, a status file's object, holds, without any that is
    not one."""
    return {name: status[name] for name in PARTS if _has_shape(name, status.get(name))}


def _last_status(main: str) -> Dict[str, Any]:
    """The object of the last status file under <main>; an empty one when it is
    missing, cannot be read, does not parse or has another format."""
    last = json_object(read_raw(status_path(main)) or "")
    return last if last.get("format") == FORMAT else {}


def recent_merges(merged: Iterable[Item], now_epoch: float) -> List[Item]:
    """Those of the items <merged> of merge_queue that at <now_epoch> were merged in the
    last MERGED_SECONDS, one whose time does not read left out."""
    oldest = int(now_epoch) - MERGED_SECONDS
    times = [(iso_epoch(item["merged_at"]), item) for item in merged]
    return [item for at, item in times if at is not None and at >= oldest]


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


def _pr_item(pr: FlowPr) -> Item:
    """What each item of merge_queue that names <pr> opens with."""
    return {"issue": pr.issue, "title": pr.title, "pr": pr.number}


def _approved_items(queued: Iterable[QueuedPr], last: Part, unchecked: Container[int],
                    ) -> List[Item]:
    """The approved PRs: those of <queued>, then the <unchecked>, by number, each of which
    keeps its entry in <last>, the last file's part."""
    items = [{**_pr_item(pr.flow_pr()), "base": pr.base} for pr in queued]
    return items + [item for item in last["approved"] if item["pr"] in unchecked]


def _open_batches_carried_over(approved: Iterable[Item], last: Part,
                               batches: Mapping[str, int]) -> List[Item]:
    """The items <approved>, each with the open batch PR of its base, by <batches>, and
    what <last>, the last file's part, says of the PR and that batch, none having a reason
    yet. A batch PR that <last> already has holds the PRs it held, until batch_open or
    batch_gone tells. It left out each other PR for the reason <last> has, or before the PR
    was approved where <last> does not list it. Of any other batch PR nothing is known
    yet."""
    last_items = {(item["base"], item["pr"]): item for item in last["approved"]}
    last_batches = {item["base"]: item["batch_pr"]
                    for item in [*last["work"], *last["approved"]] if item["batch_pr"]}
    items = []
    for item in approved:
        base = item["base"]
        batch_pr = batches.get(base)
        last_item = last_items.get((base, item["pr"]), NEWLY_APPROVED)
        is_last_batch = batch_pr is not None and last_batches.get(base) == batch_pr
        items.append({**item, "in_batch": is_last_batch and last_item["in_batch"],
                      "batch_pr": batch_pr,
                      "left_out": last_item["left_out"] if is_last_batch else None,
                      "reason": None})
    return items


def _batch_over(items: Iterable[Item]) -> None:
    """The batch PR of the base of the approved PRs <items> is open no more, and what
    they are told of it goes with it."""
    for item in items:
        if item["reason"] == item["left_out"]:
            item["reason"] = None
        item.update(in_batch=False, batch_pr=None, left_out=None)


def _told(work: Item) -> Tuple[str, object]:
    """What the start of the state of the item <work> is told by: the state, and what it
    is of, the batch PR or else the PRs, none for the base itself."""
    return work["state"], work["batch_pr"] or [pr["pr"] for pr in work["prs"]]


class StatusFile:
    """One tick's status file under the main checkout <main>: begin writes it
    with the last file's parts, the tick then tells it what it reads and does,
    and end builds the parts from that and writes it again. A part the tick
    never told of keeps its last data and read time. queue_part_over writes it
    between the two, and is the one write of a `tick --queue`."""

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
        # The merges the tick has found.
        self.merges: List[Item] = []
        # The issues at orch:done, None until the tick has listed them, the PRs its
        # approvals show as approved, the issues that carry needs-human, by its listings
        # or as it stopped them, and those its listings have shown with it since the
        # approvals that merge_queue is of were read.
        self.done: Optional[DoneListing] = None
        self.approved_prs: Set[int] = set()
        self.on_human: Set[int] = set()
        self.on_human_since_queue: Set[int] = set()
        # What the merge queue's steps tell of each base branch, the last file's work
        # under way by base, the title of each PR of the queue it or the approvals name,
        # and the listed PRs whose approval could not be checked, with their bases.
        self.base_works: Dict[str, BaseWork] = {}
        self.last_work: Dict[str, Item] = {}
        self.pr_titles: Dict[int, Optional[str]] = {}
        self.unchecked_prs: Set[int] = set()
        self.unchecked_bases: Set[str] = set()
        # Whether each PR of the queue that was judged on it conflicts with its base.
        self.base_conflicts: Dict[int, bool] = {}

    def _items(self, name: str) -> List[Item]:
        """The items of the part <name>; none when it was never read."""
        return self.parts[name]["items"] if name in self.parts else []

    def _head_now(self) -> Dict[str, Any]:
        """All the file holds beside its parts, as this tick has it."""
        return {"format": FORMAT, "written_at": now(self.clock), **self.head}

    def _write(self) -> None:
        """Writes the file with every part as it is now."""
        self._merge_queue_build()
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

    def claims_released(self, issues: Iterable[str]) -> None:
        """The claims on <issues> are gone."""
        gone = set(issues)
        self.claims = [claim for claim in self.claims or [] if claim.issue not in gone]

    def claim_taken(self, claim: ClaimRow) -> None:
        """The tick took <claim>, and it is still held."""
        self.claims = [*(self.claims or []), claim]

    def issues_listed(self, rows: Sequence[Union[StateRow, FlowRow]]) -> None:
        """A listing answered <rows>: their titles, and which carry needs-human."""
        self.titles.update((row.number, row.title) for row in rows)
        on_human = {row.number for row in rows if label_listed(row.labels, STANDING_HUMAN_LABEL)}
        self.on_human |= on_human
        self.on_human_since_queue |= on_human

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
        alone. Each ranked one waits for a free place until the tick says
        otherwise."""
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

    def done_listed(self, listing: DoneListing) -> None:
        """The tick listed the issues at orch:done, as <listing>."""
        self.done = listing

    def approvals_read(self, prs: Iterable[int]) -> None:
        """The merge approvals show the PRs numbered <prs> as approved."""
        self.approved_prs.update(prs)

    def queue_read(self, read_at: str, queued: Iterable[QueuedPr], unchecked: Container[int],
                   batches: Mapping[str, int], bases: Container[str]) -> None:
        """The merge queue is about to take its steps on the approvals read at
        <read_at>: <queued> are its PRs, those of each base in its queue's order,
        <unchecked>, by number, those whose approval could not be checked, <batches> the
        open batch PRs, by base, and <bases> those the queue takes a step on. The work
        under way on each of <bases> stays until base_left tells, as it does on the base
        of a PR of <unchecked>; on any other there is none."""
        # The approvals are newer than every listing made so far.
        self.on_human_since_queue.clear()
        last = self.parts.get(MERGE_QUEUE, {"work": [], "approved": [], "merged": []})
        listed = _approved_items(queued, last, unchecked)
        approved = _open_batches_carried_over(listed, last, batches)
        self._unchecked_keep(approved, last, unchecked)
        self._last_work_keep(approved, last)
        work = [item for base, item in self.last_work.items()
                if base in bases or base in self.unchecked_bases]
        self.parts[MERGE_QUEUE] = {**last, "read_at": read_at, "work": work,
                                   "approved": sorted(approved, key=lambda item: item["base"])}

    def _unchecked_keep(self, approved: Sequence[Item], last: Part,
                        unchecked: Container[int]) -> None:
        """Keeps what the steps ask of the PRs of <approved> that are <unchecked>, by
        number: which they are, their bases, and whether each conflicts with its base. That
        is by the reason it has in <last>, the last file's part, as <approved> has none
        yet."""
        unchecked_items = [item for item in approved if item["pr"] in unchecked]
        self.unchecked_prs = {item["pr"] for item in unchecked_items}
        self.unchecked_bases = {item["base"] for item in unchecked_items}
        self.base_conflicts = {item["pr"]: item["reason"] in CONFLICTS
                               for item in last["approved"] if item["pr"] in unchecked}

    def _last_work_keep(self, approved: Sequence[Item], last: Part) -> None:
        """Keeps what the items of the work under way are built from: that of <last>, the
        last file's part, by base, and the newest title known of each PR. A title in
        <approved> is newer than one of the approved PRs of <last>, and that newer than one
        of its work, which may be of a PR no longer approved."""
        self.last_work = {item["base"]: item for item in last["work"]}
        worked = [pr for item in last["work"] for pr in item["prs"]]
        self.pr_titles = {item["pr"]: item.get("title")
                          for item in [*worked, *last["approved"], *approved]}

    def pr_landed(self, landed: LandedPr) -> None:
        """The base of the PR <landed> has its head, and GitHub has yet to show it as
        merged. It landed in the batch the last file has it in, if any. One the list of
        merges has as merged in a batch is no work of its own, so it is passed by."""
        pr = landed.pr
        merges = [*self.parts[MERGE_QUEUE]["merged"], *self.merges]
        if any(item["pr"] == pr.number and item.get("batch_pr") for item in merges):
            return
        self.pr_titles[pr.number] = pr.title
        self.work_on(landed.base).landed(self._last_batch_of(landed) or Subject(prs=(pr,)))

    def _last_batch_of(self, landed: LandedPr) -> Optional[Subject]:
        """The batch that holds the PR <landed> by the last file's work under way on its
        base, None where that has it in none. The PR is told by its issue and number alone,
        as it may have been renamed since."""
        last = self.last_work.get(landed.base)
        if last is None or last["batch_pr"] is None:
            return None
        prs = tuple(FlowPr(held["issue"], held["pr"], held.get("title")) for held in last["prs"])
        is_held = any((pr.issue, pr.number) == (landed.pr.issue, landed.pr.number) for pr in prs)
        return Subject(last["batch_pr"], prs) if is_held else None

    def conflict_judged(self, pr: int, found: bool) -> None:
        """Whether PR #<pr> conflicts with the newest commit of its base: <found>."""
        self.base_conflicts[pr] = found

    def is_conflict_judged(self, pr: int) -> bool:
        """Whether conflict_judged was told of PR #<pr>."""
        return pr in self.base_conflicts

    def queue_left(self, suspects: Mapping[str, Container[int]]) -> None:
        """The merge queue's steps are over: each approved PR that neither the open batch
        nor the work under way holds has the reason it waits, the first that fits: its
        conflict with its base, the split of a failed batch while that base has some of
        the <suspects>, by base and number, or why the batch left it out."""
        under_test = {pr["pr"] for work in self.parts[MERGE_QUEUE]["work"] for pr in work["prs"]}
        for base in {item["base"] for item in self._approved()}:
            splitting = self._is_splitting(base, suspects.get(base, ()))
            for item in self._approved_on(base):
                if item["in_batch"] or item["pr"] in under_test:
                    item["reason"] = None
                elif self.base_conflicts.get(item["pr"]):
                    item["reason"] = LeftOut.BASE_CONFLICT.value
                else:
                    item["reason"] = LeftOut.SPLIT.value if splitting else item["left_out"]

    def _is_splitting(self, base: str, suspects: Container[int]) -> bool:
        """Whether a failed batch of <base> is being split: one of its <suspects>, by
        number, is approved."""
        return any(item["pr"] in suspects for item in self._approved_on(base))

    def work_on(self, base: str) -> BaseWork:
        """What the merge queue's steps tell of the work they leave on <base>."""
        return self.base_works.setdefault(base, BaseWork())

    def batch_open(self, base: str, number: int,
                   prs: Sequence[Union[QueuedPr, BatchedPr]]) -> None:
        """The batch PR #<number> of <base> is open, and holds <prs>."""
        held = {pr.number for pr in prs}
        for item in self._approved_on(base):
            item["in_batch"] = item["pr"] in held
        self.work_on(base).batch_open(number, prs)

    def batch_built(self, base: str, number: int, prs: Sequence[QueuedPr],
                    left_out: Mapping[int, LeftOut]) -> None:
        """The watcher opened the batch PR #<number> of <base>, which holds <prs>.
        <left_out> says why it holds none of the others, by number, but for those whose
        approval could not be checked, which the build was never offered."""
        reasons = {**dict.fromkeys(self.unchecked_prs, LeftOut.UNREAD), **left_out}
        for item in self._approved_on(base):
            why = reasons.get(item["pr"])
            item.update(batch_pr=number, left_out=why and why.value)
        self.batch_open(base, number, prs)

    def batch_gone(self, base: str) -> None:
        """No batch PR of <base> is open."""
        _batch_over(self._approved_on(base))
        self.work_on(base).batch_gone()

    def base_left(self, base: str, failing: Optional[Sequence[str]],
                  suspects: Container[int]) -> None:
        """The merge queue's step on <base> is over: its item is what the steps told of it
        (work_on) comes to, none where that is nothing, and the last one where they could
        not judge it. <failing> are the failed checks of its CI by the newest reading, None
        where that failed: they are then those of the last item, so a base held over them
        stays held. <suspects> are its suspects, by number, which count while they are
        approved."""
        base_work = self.work_on(base)
        if base_work.unjudged:
            return
        if failing is None:
            known_failing = self.last_work[base]["failing"] if base in self.last_work else []
        else:
            known_failing = list(failing)
        splitting = self._is_splitting(base, suspects)
        left = base_work.left(bool(self._approved_on(base)), bool(known_failing), splitting)
        queue = self.parts[MERGE_QUEUE]
        items = [item for item in queue["work"] if item["base"] != base]
        if left is not None:
            items.append({**self._work_item(base, left), "failing": known_failing,
                          "splitting": splitting})
        queue["work"] = sorted(items, key=lambda item: item["base"])

    def _work_item(self, base: str, work: Work) -> Item:
        """What <work> alone says of <base>. The state goes on since the last file's item
        where that is in it with the same PRs, or the same batch PR, but that a merge has
        <base> settle anew."""
        prs = [_pr_item(pr._replace(title=self.pr_titles.get(pr.number)))
               for pr in work.subject.prs]
        item = {"base": base, "state": work.state.value, "since": now(self.clock),
                "batch_pr": work.subject.batch_pr, "prs": prs}
        last = self.last_work.get(base)
        if last is not None and not self._settles_anew(base, work) and _told(last) == _told(item):
            item["since"] = last["since"]
        return item

    def _settles_anew(self, base: str, work: Work) -> bool:
        return work.state is WorkState.SETTLING and self.work_on(base).merged

    def issue_stopped(self, issue: str) -> None:
        """A stop put needs-human on <issue>, so its PR waits in no queue and for no
        approval."""
        self.on_human.add(int(issue))
        self._prs_leave(lambda of, _: of == int(issue))

    def prs_merged(self, prs: Sequence[FlowPr], at: int, batch_pr: Optional[int]) -> None:
        """The watcher merged <prs> at the epoch <at>, in the batch PR #<batch_pr>, None
        for a PR merged alone, and none is approved any more. Telling it again changes
        nothing."""
        merged = {pr.number for pr in prs}
        self._prs_leave(lambda _, pr: pr in merged)
        if batch_pr is not None:
            _batch_over(item for item in self._approved() if item["batch_pr"] == batch_pr)
        self.merges += [{**_pr_item(pr), "merged_at": epoch_iso(at), "batch_pr": batch_pr}
                        for pr in prs]

    # --- the merge queue ---

    def _approved(self) -> List[Item]:
        """The approved PRs; none while the queue was never read."""
        return self.parts[MERGE_QUEUE]["approved"] if MERGE_QUEUE in self.parts else []

    def _approved_on(self, base: str) -> List[Item]:
        """The approved PRs into <base>."""
        return [item for item in self._approved() if item["base"] == base]

    def _prs_leave(self, leaves: Callable[[int, int], bool]) -> None:
        """Drops each approved PR that <leaves> the queue, asked with its issue and its
        number, and the work under way on such PRs alone."""
        for base_work in self.base_works.values():
            base_work.prs_leave(leaves)
        if MERGE_QUEUE not in self.parts:
            return
        queue = self.parts[MERGE_QUEUE]

        def stay(prs: Sequence[Item]) -> List[Item]:
            return [pr for pr in prs if not leaves(pr["issue"], pr["pr"])]
        queue["approved"] = stay(queue["approved"])
        queue["work"] = [item for item in queue["work"] if not item["prs"] or stay(item["prs"])]

    def queue_part_over(self) -> None:
        """The write as soon as a queue part is over: what the file holds, with
        merge_queue and the time alone renewed."""
        self._merge_queue_build()
        queue = {name: part for name, part in self.parts.items() if name == MERGE_QUEUE}
        self._file_write({**self.file, "written_at": now(self.clock), **queue})

    def _merge_queue_build(self) -> None:
        """merge_queue with the merges found added, each PR once, and those no longer
        recent dropped, and the PRs without an approval, less those approved or of an
        issue on the human since. The approved PRs and the work under way lose the PRs of
        the issues that a listing newer than their approvals shows with needs-human; an
        older listing drops none, as the approvals tell better. It stays left out while no
        step of the merge queue was ever taken."""
        if MERGE_QUEUE not in self.parts:
            return
        self._prs_leave(lambda issue, _: issue in self.on_human_since_queue)
        queue = self.parts[MERGE_QUEUE]
        merged: Dict[int, Item] = {}
        for item in [*queue["merged"], *self.merges]:
            merged.setdefault(item["pr"], item)
        queue["merged"] = recent_merges(merged.values(), self.clock())
        self._conflict_sessions_build()
        unapproved = self._unapproved_read() or queue.get("unapproved")
        if unapproved is not None:
            queue["unapproved"] = {**unapproved, "items": [
                item for item in unapproved["items"]
                if item["pr"] not in self.approved_prs and item["issue"] not in self.on_human]}

    def _conflict_sessions_build(self) -> None:
        """Whether a session is resolving the conflict of each PR told to have one with
        its base, by the claims held, where they were read."""
        if self.claims is None:
            return
        syncing = {claim.issue for claim in self.claims if claim.phase == STANDING_SYNC_PHASE}
        for item in self._approved():
            if item["reason"] in CONFLICTS:
                word = (LeftOut.CONFLICT_IN_SESSION if str(item["issue"]) in syncing
                        else LeftOut.BASE_CONFLICT)
                item["reason"] = word.value

    def _unapproved_read(self) -> Optional[Part]:
        """The PRs without an approval by the tick's two listings, None where it has not
        made both."""
        open_prs = self.done and self.done.open_prs()
        if open_prs is None:
            return None
        items = [_pr_item(FlowPr(issue, pr.number, self.titles.get(issue)))
                 for issue in self.done.issues for pr in open_prs.of_issue(issue)
                 if not (pr.draft or label_listed(pr.labels, MERGE_LABEL))]
        return {"read_at": self.done.read_at, "items": items}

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
