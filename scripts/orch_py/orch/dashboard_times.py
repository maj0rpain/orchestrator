"""The Dashboard times module, a concept module with no noun: what the
dashboard makes of a history file's lines (orch.history's HistoryLine), every
time in whole seconds.

A stage's time is the sum of its sessions' durations. A flow's total runs from
the start of its first session; a sync session belongs to no flow and no
stage. Waiting is the total less the time in which a session of the issue ran.
A flow is done from the end of its last review session that finished the phase:
its total ends there, and a session that starts later, after a step back, is
none of the done flow's.
"""
from __future__ import annotations

import statistics
from typing import Dict, List, NamedTuple, Optional, Sequence, Set

from orch.history import FINISHED, HistoryLine
from orch.phases import PHASES
from orch.standing import STANDING_SYNC_PHASE

# The phases autopilot runs sessions for.
STAGES = tuple(phase for phase in PHASES if phase != "done")

# The longest waiting time that is not worth showing.
WAITING_IGNORED_SECONDS = 5 * 60

# The fewest done flows that typical times are given for.
TYPICAL_FLOWS = 5


class FlowTimes(NamedTuple):
    """A flow's <total>, how much of it was <waiting>, None where that is not
    worth showing, and the time of each of its <stages>, None for one without
    a session."""

    total: int
    waiting: Optional[int]
    stages: Dict[str, Optional[int]]


class DoneFlow(NamedTuple):
    """A flow that became done: its <issue>, when that was, its <times> and
    its own <sessions>."""

    issue: int
    done_at: int
    times: FlowTimes
    sessions: Set[HistoryLine]


class Typical(NamedTuple):
    """The <median> of some times, and the value the <slow>est tenth of them
    exceeds."""

    median: int
    slow: int


def is_sync(line: HistoryLine) -> bool:
    """Whether <line> is a sync session's."""
    return line.phase == STANDING_SYNC_PHASE


def _covered_seconds(sessions: Sequence[HistoryLine], start: int, end: int) -> int:
    """How much of the time from <start> to <end> one of <sessions> or more
    ran in."""
    covered, reached = 0, start
    for session in sorted(sessions, key=lambda session: session.start):
        covered += max(0, min(session.end, end) - max(session.start, reached))
        reached = max(reached, session.end)
    return covered


def _flow_times(sessions: Sequence[HistoryLine], end: int) -> Optional[FlowTimes]:
    """The times up to <end> of the flow whose issue had <sessions>, syncs
    among them; None where none of them is the flow's."""
    own = [session for session in sessions if not is_sync(session)]
    if not own:
        return None
    stages: Dict[str, Optional[int]] = dict.fromkeys(STAGES)
    for session in own:
        if session.phase in stages:
            stages[session.phase] = (stages[session.phase] or 0) + session.end - session.start
    start = min(session.start for session in own)
    waiting = end - start - _covered_seconds(sessions, start, end)
    return FlowTimes(end - start, waiting if waiting > WAITING_IGNORED_SECONDS else None, stages)


def running_times(lines: Sequence[HistoryLine], running: HistoryLine) -> Optional[FlowTimes]:
    """The times so far of the flow whose session <running> runs, its end the
    present; None for a sync session. Where <lines>, the clone's history,
    already has that session, it has ended since the claim was read."""
    if is_sync(running):
        return None
    sessions = [line for line in lines if line.issue == running.issue]
    # A session starts after the claim, whose time <running> has.
    if not any(line.phase == running.phase and line.start >= running.start for line in sessions):
        sessions.append(running)
    return _flow_times(sessions, running.end)


def flows_done(lines: Sequence[HistoryLine]) -> List[DoneFlow]:
    """The done flows among <lines>, a clone's history, the last done first."""
    by_issue: Dict[int, List[HistoryLine]] = {}
    for line in lines:
        by_issue.setdefault(line.issue, []).append(line)
    done = []
    for issue, sessions in by_issue.items():
        reviews = [line.end for line in sessions
                   if line.phase == "review" and line.result == FINISHED]
        if not reviews:
            continue
        done_at = max(reviews)
        counted = [line for line in sessions if line.start <= done_at]
        done.append(DoneFlow(issue, done_at, _flow_times(counted, done_at),
                             {line for line in counted if not is_sync(line)}))
    return sorted(done, key=lambda flow: flow.done_at, reverse=True)


def _typical(times: Sequence[int]) -> Optional[Typical]:
    """What is typical of <times>; None of none."""
    if not times:
        return None
    slower = len(times) // 10
    return Typical(int(statistics.median(times)), sorted(times)[len(times) - 1 - slower])


def typical_times(flows: Sequence[DoneFlow]) -> Optional[Dict[str, Optional[Typical]]]:
    """What is typical of <flows>, by stage, over those with a session of it,
    and under "total"; None for too few flows."""
    if len(flows) < TYPICAL_FLOWS:
        return None
    typical = {}
    for stage in STAGES:
        times = [flow.times.stages[stage] for flow in flows]
        typical[stage] = _typical([time for time in times if time is not None])
    typical["total"] = _typical([flow.times.total for flow in flows])
    return typical
