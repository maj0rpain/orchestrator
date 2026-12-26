"""The Accepted rerun module, a concept module with no noun: when GitHub accepted
each rerun the watch over the base branches asked for. An accepted rerun is a rerun
of an Actions run that GitHub accepted from that watch, whether or not GitHub shows
it yet, which can take longer than one tick.

The autopilot noun's `tick` adds the runs GitHub accepted (accepted_reruns_add) and
hands the accepted reruns (accepted_reruns) to the Base breakage module
(orch/base_breakage.py), which judges by them. They are kept in one record of this
clone, <autopilot dir>/base-reruns, a JSON object from run id to the epoch seconds
GitHub accepted its rerun at. A run id is unique in a repo, so one record serves
every base branch; only the clone's one watcher writes it, so it takes no lock. A
record that is lost or does not read as one holds nothing, and neither does an entry
that is no run and epoch or is dated in the future: its run is judged by what GitHub
shows alone, and the next accepted rerun writes the record without it.
"""
from __future__ import annotations

import json
from typing import Dict, Sequence

from orch.autopilot_session import autopilot_dir
from orch.common import file_write_atomic, is_positive_int, json_object, read_text, warn

# How long an accepted rerun is kept on record, in seconds.
KEPT_FOR = 24 * 3600


def _record_path(main: str) -> str:
    """The record of the accepted reruns under the main checkout <main>."""
    return autopilot_dir(main) + "/base-reruns"


def accepted_reruns(main: str, at: int) -> Dict[int, int]:
    """The accepted reruns on record under <main>, as read at the epoch <at>: by
    Actions run, when GitHub accepted its rerun."""
    kept = json_object(read_text(_record_path(main)) or "")
    return {int(run): since for run, since in kept.items()
            if is_positive_int(run) and type(since) is int and 0 < since <= at}


def accepted_reruns_add(main: str, runs: Sequence[int], at: int) -> None:
    """Adds the Actions <runs>, whose rerun GitHub accepted at the epoch <at>, to the
    record under <main>, and drops the entries older than KEPT_FOR. A record that
    cannot be written stays as it was and is warned of."""
    kept = {run: since for run, since in accepted_reruns(main, at).items()
            if at - since <= KEPT_FOR}
    kept.update(dict.fromkeys(runs, at))
    path = _record_path(main)
    if not file_write_atomic(path, json.dumps(kept) + "\n"):
        warn("could not write the record of accepted reruns %s: the runs just rerun are judged by"
             " what GitHub shows" % path)
