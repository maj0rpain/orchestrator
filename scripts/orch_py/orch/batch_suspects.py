"""The Batch suspects module, a concept module with no noun: the suspects of a
base branch - the PRs of the merge batch of it that failed, in the batch's order,
until the one at fault is found - and the suspects record that keeps them, one JSON
file of this clone, <autopilot dir>/batch-suspects, holding those of each base.

The Batch step module (orch/batch_step.py) makes the PRs of a failed batch the
suspects (suspects_keep) and drops each one that changed (suspects_left); the
Merge step module (orch/merge_step.py) moves the head of one it syncs
(suspect_synced) and drops the others once one failed its turn alone
(suspect_failed); and the Queue steps module (orch/queue_steps.py) tests the first
half of them before anything else is batched on that base, and forgets them where
PRs go one at a time there (suspects_forget). A record that is lost, or does
not read as one, holds none: a full batch is then tried again.
"""
from __future__ import annotations

import json
from typing import Dict, List, Sequence

from orch.autopilot_session import autopilot_dir
from orch.batch_pr import BatchedPr, batched_prs
from orch.common import file_write_atomic, read_text, warn


def suspects_path(main: str) -> str:
    """Where the suspects record lives under the main checkout <main>."""
    return autopilot_dir(main) + "/batch-suspects"


def suspects_read(main: str) -> Dict[str, List[BatchedPr]]:
    """The suspects of each base branch that has some, by the record under
    <main>."""
    try:
        kept = json.loads(read_text(suspects_path(main)) or "")
        return {base: batched_prs(prs) for base, prs in kept.items()}
    except (ValueError, RecursionError, TypeError, AttributeError):
        return {}


def suspects_keep(main: str, base: str, suspects: Sequence[BatchedPr]) -> None:
    """Records <suspects> as those of the branch <base>, in place of any it had."""
    kept = suspects_read(main)
    kept.pop(base, None)
    if suspects:
        kept[base] = list(suspects)
    path = suspects_path(main)
    if not file_write_atomic(path, json.dumps(kept) + "\n"):
        warn("could not write the suspects record %s: the search for the PR of %s at fault may"
             " start again" % (path, base))


def suspects_forget(main: str, base: str) -> None:
    """Forgets the suspects of the branch <base>, where it has any."""
    if base in suspects_read(main):
        suspects_keep(main, base, [])


def suspect_synced(main: str, base: str, pr: int, head: str) -> None:
    """Moves PR #<pr> to <head>, where a sync of the merge queue pushed it, if it is
    a suspect of <base>, which it stays."""
    suspects = suspects_read(main).get(base, [])
    if any(suspect.number == pr for suspect in suspects):
        suspects_keep(main, base, [suspect._replace(head=head) if suspect.number == pr
                                   else suspect for suspect in suspects])


def suspect_failed(main: str, base: str, pr: int) -> None:
    """Leaves PR #<pr>, which failed its turn alone, the one suspect of <base> where
    it is one: the others are at no fault that is known."""
    suspects = suspects_read(main).get(base, [])
    failed = [suspect for suspect in suspects if suspect.number == pr]
    if failed:
        suspects_keep(main, base, failed)
