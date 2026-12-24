"""The phase table, the one statement of the flow's phases' order and of what
each one consumes, and its pure queries: a phase's row (phase_row), the
handoff it consumes and that handoff's writer (phase_handoff, phase_writer),
the phase after it (phase_next), the phases from it (phases_from), the
handoffs a flow at it has written (handoffs_due) and those a step back to it
makes stale (handoffs_written_from), which the redo noun retires; and a
handoff's required sections by its file name (handoff_sections).

A leaf module: it imports nothing from the orch package, so any module -
the handoff module, Standing, the autopilot noun - imports it at the top
without risking a cycle. Standard library only, Python 3.9+.
"""
from __future__ import annotations

from typing import List, NamedTuple, Optional, Tuple


class PhaseRow(NamedTuple):
    """One row of the phase table: the phase, the handoff file it consumes,
    the writer (the phase that wrote that handoff) and that handoff's
    required section names. done consumes nothing, so its cells are empty."""
    phase: str
    handoff: str
    writer: str
    sections: Tuple[str, ...]


PHASE_TABLE = (
    PhaseRow("spec", "01-plan.md", "plan", ("Decisions", "Rejected alternatives", "Constraints",
                                            "Open assumptions")),
    PhaseRow("implement", "02-spec.md", "spec", ("Spec issue",)),
    PhaseRow("review", "03-implement.md", "implement", ("PR", "Spec issue", "Base SHA",
                                                        "Deviations", "Verification")),
    PhaseRow("done", "", "", ()),
)
# The flow's phases in order, the table's first column.
PHASES = tuple(row.phase for row in PHASE_TABLE)
# The phases a session runs for: every one but done.
STAGES = tuple(phase for phase in PHASES if phase != "done")


def phase_row(phase: str) -> Optional[PhaseRow]:
    """The table's row for <phase>; None when the table does not hold it."""
    for row in PHASE_TABLE:
        if row.phase == phase:
            return row
    return None


def handoff_sections(name: str) -> Optional[Tuple[str, ...]]:
    """The sections of the row whose handoff is the file <name>; None when no
    row consumes it - the empty name included, done's handoff being none."""
    for row in PHASE_TABLE:
        if row.handoff and row.handoff == name:
            return row.sections
    return None


def phase_handoff(phase: str) -> Optional[str]:
    """The handoff <phase> consumes, as bash's phase_cell handoff was; None
    when it consumes none or the table does not hold it."""
    row = phase_row(phase)
    return (row.handoff or None) if row else None


def phase_writer(phase: str) -> Optional[str]:
    """The phase that wrote the handoff <phase> consumes, as bash's
    phase_cell writer was; None when it consumes none or the table does not
    hold it."""
    row = phase_row(phase)
    return (row.writer or None) if row else None


def phase_next(phase: str) -> Optional[str]:
    """The phase after <phase> in the table, as bash phase_next was; None for the
    last phase and for one the table does not hold."""
    if phase not in PHASES[:-1]:
        return None
    return PHASES[PHASES.index(phase) + 1]


def handoffs_due(phase: str) -> List[str]:
    """The handoffs consumed by every row up to and including <phase> -
    every handoff a flow at <phase> has written; none for a phase the table
    does not hold."""
    due = []
    for row in PHASE_TABLE:
        if row.handoff:
            due.append(row.handoff)
        if row.phase == phase:
            return due
    return []


def phases_from(phase: str) -> Optional[List[str]]:
    """<phase> and every phase after it, in table order, as bash's
    phases_from was, its bash copy gone; None for a phase the table does not
    hold."""
    if phase not in PHASES:
        return None
    return list(PHASES[PHASES.index(phase):])


def handoffs_written_from(phase: str) -> List[str]:
    """The handoffs whose writer is <phase> or a phase after it, in table
    order - the ones a step back to <phase> makes stale, as bash's
    handoffs_written_from was. plan, a writer though no row, gives every
    handoff; none for a name the writer column does not hold."""
    stale = []
    found = False
    for row in PHASE_TABLE:
        if not row.handoff:
            continue
        found = found or row.writer == phase
        if found:
            stale.append(row.handoff)
    return stale
