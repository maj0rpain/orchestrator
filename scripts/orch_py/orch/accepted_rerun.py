"""The Accepted rerun module, a concept module with no noun: when GitHub accepted
each rerun the watch over the base branches asked for. An accepted rerun is a rerun
of an Actions run that GitHub accepted from that watch, whether or not GitHub shows
it yet, which can take longer than one tick.

The autopilot noun's `tick` adds the runs GitHub accepted (accepted_reruns_add) and
hands the accepted reruns (accepted_reruns) to the Base breakage module
(orch/base_breakage.py), which judges by them. They are kept in the record of
accepted reruns, a JSON record of the Clone record module (orch/clone_record.py)
named base-reruns: an object from run id to the epoch seconds GitHub accepted its
rerun at. A run id is unique in a repo, so one record serves every base branch; only
the clone's one watcher writes it, so it takes no lock. An entry that is no run and
epoch, or whose epoch does not hold, costs its own run alone: that run is judged by
what GitHub shows alone, as every run is while the record holds nothing, and the next
accepted rerun writes the record without the entry.
"""
from __future__ import annotations

from typing import Any, Dict, Sequence

from orch.clone_record import JsonRecord, epoch_holds
from orch.common import is_positive_int

# How long an accepted rerun is kept on record, in seconds.
KEPT_FOR = 24 * 3600
# The most digits of an Actions run, as many as a 64-bit number has: a longer number is no
# run, and int may refuse it.
RUN_DIGITS = 20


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


def accepted_reruns_add(main: str, runs: Sequence[int], at: int) -> None:
    """Adds the Actions <runs>, whose rerun GitHub accepted at the epoch <at>, to the
    record under <main>, and drops the entries older than KEPT_FOR. A record that
    cannot be written stays as it was and is warned of."""
    kept = {run: since for run, since in accepted_reruns(main, at).items()
            if at - since <= KEPT_FOR}
    kept.update(dict.fromkeys(runs, at))
    _reruns_record(main).keep(kept, "the runs just rerun are judged by what GitHub shows")
