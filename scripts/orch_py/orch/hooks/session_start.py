"""The SessionStart hook: resets the session's planning markers when a fresh
session starts in the same session ID - source "clear", which Claude Code
fires on /clear and Junie on /new (per Junie CLI's bundled docs). The context
the planning message went into is gone, so the next planning run must get it
again, and the edit guard must not stay armed in a context that was never told
why. hooks.json matches only "clear": compact, startup and resume keep the
markers, because a compacted session is still the same planning session.

Deletes both kinds, grilling (Claude Code, arms the edit guard) and planning
(Junie, ADR-0025). Emits no context and never fails the session start: no
session_id, a missing marker, or a failed deletion all end in a silent exit 0.
"""
from __future__ import annotations

import os
from typing import Mapping

from orch.hooks import core


def main(stdin_text: str, env: Mapping[str, str]) -> core.Result:
    payload = core.read_payload(stdin_text)
    # The source check also stands guard for a host that ignores the matcher.
    if not payload.session or payload.start_source != "clear":
        return core.Result()
    for kind in (core.GRILLING, core.PLANNING):
        try:
            os.remove(core.marker_path(env, kind, payload.session))
        except OSError:
            pass
    return core.Result()
