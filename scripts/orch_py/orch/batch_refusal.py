"""The Batch refusal module, a concept module with no noun: how long the merge
queue of a base branch takes one PR at a time after the repo refused a merge batch
there, as where the base's protection blocks a batch PR.

The Batch step module (orch/batch_step.py) judges what such a refusal is and
records when it was (refusal_start), and the Queue steps module
(orch/queue_steps.py) asks before a base's step whether one still holds
(refusal_holds). The refusal file of each base branch, an epoch record of the Clone
record module (orch/clone_record.py) in the folder batch-refusal, holds when the last
refusal there was. While it holds nothing, a batch is tried again.
"""
from __future__ import annotations

from orch.clone_record import EpochRecord
from orch.markdown import code_span

# How long a refusal holds, in seconds, and that time as a message words it.
REFUSAL_LASTS = 24 * 3600
REFUSAL_LASTS_WORDS = "24 hours"


def _refusal_file(main: str, base: str) -> EpochRecord:
    """The refusal file of the branch <base> under the main checkout <main>."""
    return EpochRecord(main, "refusal file", base, folder="batch-refusal")


def refusal_follows(base: str) -> str:
    """What follows from a refusal on the branch <base>, for a message to end in."""
    return "the merge queue of %s takes one PR at a time for the next %s" % (
        code_span(base), REFUSAL_LASTS_WORDS)


def refusal_start(main: str, base: str, at: int) -> None:
    """Records that a merge batch was refused on the branch <base> at the epoch
    <at>. A record that cannot be written is warned of, and a batch is then tried
    again at once."""
    _refusal_file(main, base).start(at, "the next tick tries a merge batch of %s again" % base)


def refusal_holds(main: str, base: str, at: int) -> bool:
    """Whether the last refusal of a merge batch on the branch <base> still holds at
    the epoch <at>."""
    since = _refusal_file(main, base).since(at)
    return since is not None and at - since < REFUSAL_LASTS
