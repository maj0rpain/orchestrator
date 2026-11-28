"""The quick-implementation hook, PostToolUse on the Skill tool, the same
matcher as the grilling hook.

A human choosing "quick implementation" at the planning interview's closing
question calls Skill("orchestrator:orch-quick-implement"), the one reliable
choke point for noticing that the planning marker no longer applies. This hook
deletes the session's grilling marker, so the edit guard lifts without the
guard itself changing at all - see
docs/adr/0006-quick-implementation-unblocks-the-edit-guard-by-deleting-the-planning-marker.md.

Claude Code only. The guard does not arm on Junie, so there is nothing to lift
there, and the PreToolUse Read lift ADR-0023 added is removed - see
docs/adr/0025-on-junie-planning-is-a-nudge-not-a-guard.md.
"""
from __future__ import annotations

import os
from typing import Mapping

from orch.hooks import core

SKILL = "orch-quick-implement"


def main(stdin_text: str, env: Mapping[str, str]) -> core.Result:
    payload = core.read_payload(stdin_text)
    if payload.skill != SKILL and not payload.skill.endswith(":" + SKILL):
        return core.Result()
    if not payload.session:
        return core.Result()
    marker = core.marker_path(env, core.GRILLING, payload.session)
    try:
        os.remove(marker)
    except FileNotFoundError:
        pass
    except OSError as error:
        # As the bash hook's `rm -f` under `set -e` did: the failure is the
        # hook's, a non-blocking error the host shows.
        return core.Result(err="orch: hook.py quick_implement: cannot remove %s: %s\n"
                           % (marker, error.strerror), status=1)
    return core.Result()
