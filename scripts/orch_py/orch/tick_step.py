"""The Tick step module, a concept module with no noun: what the several kinds of step of the
watcher's tick share, so that the modules of the merge queue's steps (orch/queue_steps.py,
orch/merge_step.py, orch/batch_step.py, orch/batch_landing.py) can use it without
importing the autopilot module, which imports them, itself or through one another. It
holds the one value those steps share, the Tick: the run (TickRun), the readings of GitHub
(TickReadings), the label check, the status file and the claims held. Beside it stand
whether a GitHub pause holds (github_paused), and the claim a step takes: its fields
(claim_now), which Pickup's claim has too, taken (step_claim), or the claims on several
issues together (step_claims), what the step rests on read again under it (still_due), and
released with no word (step_claim_release) or by a stop (step_stop), the tick's one way to
run a stop beneath that (stop_contained). Taking a claim notes it in the Tick and
releasing one lets go of it there, which tells the status file each time, so no step says
which claims it left held; stop_contained also tells the status file's QueueStatus
(orch/queue_status.py) of each stop that landed, so that no step tells it itself. For a
failing base branch and a failed merge batch it asks GitHub for the rerun of their failed
Actions jobs (failed_jobs_rerun). For the two kinds of step that sync a PR, a merge queue
step and a recovery sync, it holds what an unfinished sync comes to: one left to a later
tick (sync_unfinished), or a sync request for the conflict it stopped on
(hit_conflict_sync_request), which the merge queue also files for one it finds with no
sync (conflict_sync_request). The Queue steps module (orch/queue_steps.py) decides which
of the merge queue's steps are due, and autopilot.py's `tick` which of the others;
`autopilot run` uses the run and the pause too, with no Tick. This module imports
autopilot.py for type checking only, never at run time.
"""
from __future__ import annotations

import os
from typing import Any, Callable, Dict, List, NamedTuple, Optional, Sequence, Set

from orch import liveness
from orch.autopilot_session import epoch_iso, github_pause
from orch.base_ci import BaseReadings
from orch.breakage_issue import OpenBreakages
from orch.common import stdout_write, subshell, warn
from orch.gh import ClaimRow, GhFailed, gh_reason
from orch.markdown import code_span
from orch.merge_approval import OpenPrsReading
from orch.merge_queue import WAIT_MAX, WAIT_MAX_WORDS
from orch.merge_wait import WaitOn, sync_failed_and_over
from orch.standing import (STANDING_SYNC_LABEL, Chain, OpeningStop, host_id, standing_claim,
                           standing_claims, standing_stop, standing_sync_request)
from orch.status_file import StatusFile

TYPE_CHECKING = False
if TYPE_CHECKING:
    from orch.autopilot import Autopilot


class TickRun(NamedTuple):
    """What the tick and run helpers share: the run's Autopilot <ap>, the
    main checkout <main> its verb resolved, and the gh adapter <gh> - the
    one every ap.gh_of() call answers, its GitHub limit record set on <main>
    by autopilot.tick_run_of, which tick_verb, queue_tick_verb and run_verb
    each call at most once."""

    ap: Autopilot
    main: str
    gh: Any


class TickReadings(NamedTuple):
    """The readings of GitHub one tick's steps share: its listing of the open
    PRs, <prs>, its newest of each base branch's CI, <bases>, and the open
    issues of base breakages, <breakages>."""

    prs: OpenPrsReading
    bases: BaseReadings
    breakages: OpenBreakages

    @classmethod
    def of(cls, tick_run: TickRun) -> TickReadings:
        """The readings of the tick <tick_run>, none made yet."""
        gh = tick_run.gh
        return cls(OpenPrsReading(gh), BaseReadings(gh, tick_run.ap.git), OpenBreakages(gh))

    def merged_into(self, base: str) -> None:
        """Drops what a merge into the branch <base>, which the tick may just
        have made, changes."""
        self.prs.pr_merged()
        self.bases.tip_moved(base)


class Tick(NamedTuple):
    """What the steps of one tick, or of one `tick --queue`, share: the <run>; the
    <readings> of GitHub; the <labels_check>, which checks the labels at most once a tick,
    run before the claims and label writes that need them; the <status> file, whose queue
    is the QueueStatus the steps tell; and the claims held, in two parts: <listed>, the
    issues whose claim the claims read listed, and <taken>, by issue, the claim of each the
    tick took itself. They are kept apart so that an issue whose listed claim was freed
    since, and which a step then claimed and released, still counts as held: a claim freed
    after the claims read is left for the next tick."""

    run: TickRun
    readings: TickReadings
    labels_check: Callable[[], None]
    status: StatusFile
    listed: Set[str]
    taken: Dict[str, ClaimRow]

    @classmethod
    def of(cls, tick_run: TickRun, labels_check: Callable[[], None], status: StatusFile,
           claims: Sequence[ClaimRow]) -> Tick:
        """The Tick of <tick_run> right after its claims read answered <claims>: no reading
        made yet and no claim taken."""
        return cls(tick_run, TickReadings.of(tick_run), labels_check, status,
                   {claim.issue for claim in claims}, {})

    def held(self) -> Set[str]:
        """The issues with a claim held, by the claims read or by the tick itself."""
        return self.listed.union(self.taken)

    def claim_note(self, claim: ClaimRow) -> None:
        """The tick took <claim>, the very row it was created with."""
        self.taken[claim.issue] = claim
        self.status.claim_taken(claim)

    def claim_let_go(self, issue: str) -> None:
        """The claim on <issue> is released: the tick's own where it took one, else the
        listed one."""
        if self.taken.pop(issue, None) is None:
            self.listed.discard(issue)
        self.status.claim_gone(issue)


def github_paused(tick_run: TickRun) -> bool:
    """Whether a GitHub pause holds under the run's main checkout at the
    run's clock, saying nothing but the warning of a pause it cut, bash
    autopilot_github_paused. A pause file that exists but cannot be read
    dies `could not read <path>` (LimitPause.held)."""
    return github_pause(tick_run.main).held(tick_run.ap.clock()) is not None


def stop_contained(tick: Tick, issue: str, tail: str, opening: OpeningStop) -> bool:
    """The tick's one way to run a stop, bash autopilot_stop_contained: a
    single standing_stop attempt, a death inside it ending the stop and not
    the tick (the next tick is the retry). The stop's own failure line
    reaches stderr; when it fails, warns "could not stop issue #<issue> -
    its claim stays held; <tail>" and is False. The stop's Chain is built on
    the run's one gh adapter, its landed record the issue's stop record
    (liveness.stop_path), so a later tick's retry resumes from the first
    write that did not land: the record is removed when the stop lands and
    kept when it fails. A resumed record is finished as its opening stop
    (Chain.opening_stop), whoever resumes it: the caller's <opening> is
    used, and recorded, only for a record that holds no
    readable one, so a stop pickup opened lands as pickup's stop when stale
    cleanup finishes it. A record that cannot be made (stop_record_make)
    warns "could not write the stop record for issue #<issue> - the stop
    runs with no landed record" first, and the stop runs with none, as the
    caller's stop. A stop that has landed released the claim: <tick> lets go of
    it, and its QueueStatus is told of the stop, of no unfinished one, so no
    caller does either."""
    tick_run = tick.run
    record = liveness.stop_path(tick_run.main, issue)
    if not liveness.stop_record_make(tick_run.main, issue):
        warn("could not write the stop record for issue #%s - the stop runs with no landed"
             " record" % issue)
        record = ""
    chain = Chain(tick_run.gh, issue, state_file=record)

    def attempt() -> None:
        stop = chain.opening_stop(opening)
        standing_stop(chain, stop.kind, stop.phase, stop.detail, stop.head)

    if subshell(attempt) == 0:
        tick.status.queue.issue_stopped(issue)
        tick.claim_let_go(issue)
        liveness.stop_forget(tick_run.main, issue)
        return True
    warn("could not stop issue #%s - its claim stays held; %s" % (issue, tail))
    return False


def claim_now(tick_run: TickRun, issue: str, phase: str) -> ClaimRow:
    """The claim this tick takes now on issue #<issue> with the phase word
    <phase>, as the claims read would list it."""
    ap = tick_run.ap
    return ClaimRow(issue, host_id(ap.env, tick_run.main), str(os.getpid()), phase,
                    epoch_iso(int(ap.clock())))


def step_claim(tick: Tick, issue: str, phase: str, step: str) -> bool:
    """Takes the claim on issue #<issue> with the phase word <phase>, one of
    STEP_PHASES, for the tick to do <step> under it, and notes it in <tick>. False,
    silently where another watcher holds the claim, else warned of."""
    tick_run = tick.run
    claim = claim_now(tick_run, issue, phase)
    code, reason = standing_claim(tick_run.gh, claim)
    if code == 2:
        return False
    if code:
        warn("could not claim issue #%s to %s: %s - the next tick tries again"
             % (issue, step, reason))
        return False
    tick.claim_note(claim)
    liveness.tick_begin(tick_run.main, issue, os.getpid(), tick_run.ap.env)
    return True


def step_claims(tick: Tick, issues: Sequence[str], phase: str, step: str) -> bool:
    """step_claim on all of <issues> together, for the one <step> it does under
    their claims: True where it took them all, else it took and noted none."""
    tick_run = tick.run
    claims = [claim_now(tick_run, issue, phase) for issue in issues]
    code, reason = standing_claims(tick_run.gh, claims)
    if code == 2:
        return False
    if code:
        warn("could not claim the issues %s to %s: %s - the next tick tries again"
             % (", ".join("#" + issue for issue in issues), step, reason))
        return False
    for claim in claims:
        tick.claim_note(claim)
        liveness.tick_begin(tick_run.main, claim.issue, os.getpid(), tick_run.ap.env)
    return True


def step_claim_release(tick: Tick, issue: str, phase: str) -> None:
    """Releases the claim a step of a tick took on issue #<issue> with the
    phase word <phase>, with no label and no comment, has <tick> let go of it and
    removes the issue's records. A failed delete is warned of, and leaves the claim
    held for the next tick's stale cleanup."""
    tick_run = tick.run
    try:
        tick_run.gh.claim_delete(int(issue))
    except GhFailed as failed:
        warn("could not release the %s claim on issue #%s: %s - the next tick tries again"
             % (phase, issue, gh_reason(failed.stderr)))
        return
    tick.claim_let_go(issue)
    liveness.issue_forget(tick_run.main, issue)
    liveness.stop_forget(tick_run.main, issue)


def step_stop(tick: Tick, issue: str, opening: OpeningStop) -> bool:
    """Stops issue #<issue> as <opening> says, under the claim a step of <tick>
    took on it, which the stop releases (stop_contained), and removes the issue's
    records. False, warned of, where the stop is unfinished: it keeps the claim for
    the next tick's stale cleanup, which finishes it."""
    if not stop_contained(tick, issue, "the next tick tries again", opening):
        return False
    liveness.issue_forget(tick.run.main, issue)
    return True


def still_due(what: str, step: str, holds: Callable[[], bool]) -> Optional[bool]:
    """Whether what the step on <what>, a PR or an issue as a message names it,
    rests on still <holds>, as that reads it again under the claim on the issue,
    so that the tick may do <step>. None, warned of, where a read fails."""
    try:
        return holds()
    except GhFailed as failed:
        warn("%s: could not %s: %s - the next tick tries again"
             % (what, step, gh_reason(failed.stderr)))
        return None


class Reruns(NamedTuple):
    """What asking GitHub to rerun Actions runs came to: the runs it <accepted>;
    whether one is <unanswered>, or was not asked for since a GitHub pause holds; and
    each run it <refused>, with its reason."""

    accepted: List[int]
    unanswered: bool
    refused: Dict[int, str]


def failed_jobs_rerun(tick_run: TickRun, fails: str, runs: Sequence[int]) -> Reruns:
    """Asks GitHub to rerun the failed jobs of each of the Actions <runs>, for what
    <fails>, as a message opens. A run refused or not answered is warned of. A
    GitHub pause holding after a call ends the calls."""
    accepted: List[int] = []
    unanswered = False
    refused: Dict[int, str] = {}
    for run in runs:
        try:
            refusal = tick_run.gh.run_rerun_failed_jobs(run)
        except GhFailed as failed:
            warn("%s: GitHub did not answer the rerun of the failed jobs of Actions run %d: %s"
                 " - the next tick asks again" % (fails, run, gh_reason(failed.stderr)))
            unanswered = True
            if github_paused(tick_run):
                break
            continue
        if refusal is None:
            stdout_write("%s: reran the failed jobs of Actions run %d\n" % (fails, run))
            accepted.append(run)
        else:
            warn("%s: GitHub refused to rerun the failed jobs of Actions run %d: %s"
                 % (fails, run, refusal))
            refused[run] = refusal
    return Reruns(accepted, unanswered, refused)


def sync_unfinished(tick_run: TickRun, pr: int, head: str, base: str, on: WaitOn, why: str) -> str:
    """What the sync of PR #<pr> at <head> with <base>, left to a later tick for
    <why>, comes to: why to give it up once the run of such syncs, kept in the wait
    <on>, has lasted WAIT_MAX seconds, else "", with a warning. One that comes more
    than WAIT_MAX seconds after the last begins a new run. <why> comes quoted for a
    comment, as queue_sync builds it, and goes into both as it is."""
    if sync_failed_and_over(tick_run.main, pr, head, on, WAIT_MAX, int(tick_run.ap.clock())):
        return "for %s it could not be synced with %s; the last reason: %s" % (
            WAIT_MAX_WORDS, code_span(base), why)
    warn("PR #%d: not synced with %s: %s - the next tick tries again" % (pr, base, why))
    return ""


def hit_conflict_sync_request(gh, issue: str, pr: int, base: str) -> None:
    """conflict_sync_request for issue #<issue>, the tick's sync of whose PR
    #<pr> with <base> stopped on a conflict: its sync session resumes the merge
    left in progress."""
    conflict_sync_request(gh, issue, "PR #%d: syncing it with %s hit a conflict" % (pr, base))


def conflict_sync_request(gh, issue: str, conflict: str) -> None:
    """Files the sync request on issue #<issue>, whose PR has the <conflict> the
    messages open with, for the recovery sync and, whatever the auto-sync setting,
    the merge queue. One that cannot be filed is warned of, and the next tick, which
    finds the same conflict, files it."""
    unfiled = standing_sync_request(gh, issue)
    if unfiled:
        warn("%s, but %s could not be added to issue #%s: %s - the next tick tries again"
             % (conflict, STANDING_SYNC_LABEL, issue, unfiled))
        return
    stdout_write("%s - filed a sync request on issue #%s\n" % (conflict, issue))
