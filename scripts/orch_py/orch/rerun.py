"""The Rerun module, a concept module with no noun: the one rerun of the failed
GitHub Actions jobs behind a failure, which the watcher asks for before the failure
counts, for a failing base branch and for a failed merge batch. It holds which
Actions runs are behind some checks (actions_runs), whether one counts as rerun
(counts_as_rerun), the stage its rerun is in (rerun_stages), the asking, which also
records what GitHub accepted (failed_jobs_rerun), and that record (accepted_reruns).
What follows from a stage is the caller's: the Base breakage module's
(orch/base_breakage.py) with the autopilot noun's `tick`, and the Batch step module's
(orch/batch_step.py).

An Actions run counts as rerun once GitHub shows it, by an attempt number above 1,
whoever asked for it, or once it is an accepted rerun: one GitHub accepted from the
watcher, whether or not GitHub shows it yet, which can take longer than one tick.
Once GitHub shows a rerun, only what it shows counts.

The accepted reruns are kept in the record of accepted reruns, a JSON record of the
Clone record module (orch/clone_record.py) named base-reruns: an object from run id to
the epoch seconds GitHub accepted its rerun at. A run id is unique in a repo, so one
record serves every base branch and every merge batch: despite its name, which stays so
that an update of the plugin loses no rerun in flight, the file holds a batch's runs
too. Only the clone's one watcher writes it, so it takes no lock. An entry that is no
run and epoch, or whose epoch does not hold, costs its own run alone: that run is
judged by what GitHub shows alone, as every run is while the record holds nothing, and
the next accepted rerun writes the record without the entry.
"""
from __future__ import annotations

import enum
from typing import Any, Dict, List, Mapping, NamedTuple, Optional, Sequence

from orch.base_ci import being_rerun, was_rerun
from orch.ci import linked_run
from orch.clone_record import JsonRecord, epoch_holds
from orch.common import is_positive_int, stdout_write, warn
from orch.gh import CommitCheck, GhFailed, gh_reason
from orch.tick_step import TickRun, github_paused

# How long an accepted rerun is kept on record, in seconds.
KEPT_FOR = 24 * 3600
# The most digits of an Actions run, as many as a 64-bit number has: a longer number is no
# run, and int may refuse it.
RUN_DIGITS = 20


# --- the stage of a rerun -------------------------------------------------------


class RerunStage(enum.Enum):
    """How far the one rerun of an Actions run behind some failed checks is, the first
    of these that holds: one of those checks is running again; one of them shows that
    the rerun is over; another check of the run is unfinished, so GitHub would refuse to
    rerun it; GitHub accepted its rerun less than the caller's limit ago and does not
    show it yet; GitHub accepted it and did not show it within that limit; or the rerun
    is due."""
    RUNNING = enum.auto()
    OVER = enum.auto()
    RUN_UNFINISHED = enum.auto()
    NOT_SHOWN_YET = enum.auto()
    NOT_SHOWN_IN_TIME = enum.auto()
    DUE = enum.auto()


def actions_runs(checks: Sequence[CommitCheck]) -> Dict[int, List[CommitCheck]]:
    """Each Actions run behind one of <checks>, with those of them it is behind."""
    behind: Dict[int, List[CommitCheck]] = {}
    for check in checks:
        run = linked_run(check.link)
        if run:
            behind.setdefault(int(run), []).append(check)
    return behind


def counts_as_rerun(run: int, checks: Sequence[CommitCheck],
                    accepted: Mapping[int, int]) -> bool:
    """Whether the Actions run <run>, behind <checks>, counts as rerun: it is one of
    the <accepted> reruns, or one of those checks shows a rerun of it."""
    return run in accepted or any(map(was_rerun, checks))


def rerun_stages(failed: Sequence[CommitCheck], unfinished: Sequence[CommitCheck],
                 accepted: Mapping[int, int], now: float,
                 unshown_limit: float) -> Dict[int, RerunStage]:
    """The RerunStage at <now>, epoch seconds, of each Actions run behind the <failed>
    checks, none where there is no such run: beside the <unfinished> checks, given when
    GitHub accepted each of the <accepted> reruns, one it does not show being waited for
    for <unshown_limit> seconds. The <failed> checks may hold some being rerun, which
    alone make a run RUNNING."""
    in_progress = actions_runs(unfinished)
    return {run: _rerun_stage(checks, run in in_progress, accepted.get(run), now, unshown_limit)
            for run, checks in actions_runs(failed).items()}


def _rerun_stage(failed: Sequence[CommitCheck], in_progress: bool, accepted_at: Optional[int],
                 now: float, unshown_limit: float) -> RerunStage:
    """The RerunStage at <now> of one Actions run behind the <failed> checks: whether it
    is <in_progress> by a check beside them, and when GitHub accepted its rerun,
    <accepted_at>, None where it did not."""
    if any(map(being_rerun, failed)):
        return RerunStage.RUNNING
    if any(map(was_rerun, failed)):
        return RerunStage.OVER
    if in_progress:
        return RerunStage.RUN_UNFINISHED
    if accepted_at is None:
        return RerunStage.DUE
    if now - accepted_at < unshown_limit:
        return RerunStage.NOT_SHOWN_YET
    return RerunStage.NOT_SHOWN_IN_TIME


# --- the asking -----------------------------------------------------------------


class Reruns(NamedTuple):
    """What asking GitHub to rerun Actions runs came to: the runs it <accepted>;
    whether one is <unanswered>, or was not asked for since a GitHub pause holds; and
    each run it <refused>, with its reason."""

    accepted: List[int]
    unanswered: bool
    refused: Dict[int, str]


def failed_jobs_rerun(tick_run: TickRun, fails: str, runs: Sequence[int]) -> Reruns:
    """Asks GitHub to rerun the failed jobs of each of the Actions <runs>, for what
    <fails>, as a message opens, and adds those it accepted to the record. A run refused
    or not answered is warned of. A GitHub pause holding after a call ends the calls."""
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
    if accepted:
        _record_add(tick_run.main, accepted, int(tick_run.ap.clock()))
    return Reruns(accepted, unanswered, refused)


# --- the record of the accepted reruns ------------------------------------------


def _is_run(text: str) -> bool:
    """Whether <text>, an entry's key, spells an Actions run: a number above zero."""
    # The length first: is_positive_int hands the text to int.
    return len(text) <= RUN_DIGITS and is_positive_int(text)


def _reruns_in(kept: Any) -> Dict[int, int]:
    """The epoch of each Actions run that the JSON value <kept> gives, an entry that is
    no run and epoch left out. Raises AttributeError where <kept> is no object."""
    return {int(run): since for run, since in kept.items()
            if _is_run(run) and type(since) is int}


def _reruns_record(main: str) -> JsonRecord[Dict[int, int]]:
    """The record of the accepted reruns under the main checkout <main>."""
    return JsonRecord(main, "record of accepted reruns", "base-reruns", _reruns_in)


def accepted_reruns(main: str, at: int) -> Dict[int, int]:
    """The accepted reruns on record under <main>, as read at the epoch <at>: by
    Actions run, when GitHub accepted its rerun."""
    kept = _reruns_record(main).read() or {}
    return {run: since for run, since in kept.items() if epoch_holds(since, at)}


def _record_add(main: str, runs: Sequence[int], at: int) -> None:
    """Adds the Actions <runs>, whose rerun GitHub accepted at the epoch <at>, to the
    record under <main>, and drops the entries older than KEPT_FOR. A record that
    cannot be written stays as it was and is warned of."""
    kept = {run: since for run, since in accepted_reruns(main, at).items()
            if at - since <= KEPT_FOR}
    kept.update(dict.fromkeys(runs, at))
    _reruns_record(main).keep(kept, "the runs just rerun are judged by what GitHub shows")
