"""The Needs-human module, a concept module with no noun: what an open
autopilot issue carrying needs-human waits for, read from its Standing and
its Issue timeline with no GitHub call. The one definition, which `autopilot
questions` prints and a tick's status file holds."""
from __future__ import annotations

from typing import List, NamedTuple, Optional

from orch.issue_timeline import (Entry, timeline_question, timeline_replied, timeline_stop,
                                 timeline_url)
from orch.standing import DONE_STOP_PHASES, STANDING_SYNC_PHASE, Standing

# What the issue waits for: an answer, needs-human's removal after a reply, or
# a look at a stop - or, while its comments could not be read, one of them.
QUESTION, REPLIED, STOP, UNKNOWN = "question", "replied", "stop", "unknown"


class Pending(NamedTuple):
    """What an issue waits for: the <kind>, its phase word, and the URL and
    the time of the comment the kind is about, each "" where the issue has
    neither a question nor a stop comment."""

    kind: str
    phase: str
    url: str
    commented_at: str


def may_need_human(standing: Standing) -> bool:
    """Whether a needs-human issue at <standing> can be an autopilot flow's
    that waits: it carries a phase label. At orch:done alone its comments
    decide."""
    return bool(standing.phase) or standing.is_done()


def pending_of(standing: Standing, entries: List[Entry]) -> Optional[Pending]:
    """What the needs-human issue at <standing>, one may_need_human takes,
    waits for by its trusted comments <entries>. The newer of its newest
    question comment and its latest stop decides the kind; with neither, it
    is a stop with no comment. None for a done issue that neither a sync, the
    merge queue, its PR's CI nor a green base stopped: it carries no orch:sync,
    which a failed sync keeps, and its latest stop is none of theirs."""
    question, stop = timeline_question(entries), timeline_stop(entries)
    stop_phase = entries[stop].info.arg if stop is not None else ""
    # Whatever phase the comment names, a done issue waits for its sync, its
    # merge, its PR's CI or, over its green base, the human's word on its work.
    done_phase = ""
    if not standing.phase:
        if stop_phase in DONE_STOP_PHASES:
            done_phase = stop_phase
        elif standing.is_sync():
            done_phase = STANDING_SYNC_PHASE
        else:
            return None
    if question is not None and (stop is None or question > stop):
        kind = REPLIED if timeline_replied(entries) else QUESTION
        index = question
    elif stop is not None:
        kind, index = STOP, stop
    else:
        return Pending(STOP, standing.phase or done_phase, "", "")
    return Pending(kind, done_phase or entries[index].info.arg or "",
                   timeline_url(entries, index),
                   entries[index].comment.get("createdAt") or "")


def pending_unknown(standing: Standing) -> Pending:
    """What the needs-human issue at <standing>, one may_need_human takes,
    waits for while its comments cannot be read."""
    return Pending(UNKNOWN, standing.phase or STANDING_SYNC_PHASE, "", "")
