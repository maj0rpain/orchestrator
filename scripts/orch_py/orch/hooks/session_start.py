"""The SessionStart hook: resets the session's planning markers when a fresh
session starts in the same session ID, so the next planning run gets the
planning message again, and the edit guard does not stay armed in a context
that was never told why.

On Claude Code and Junie that is source "clear", which Claude Code fires on
/clear and Junie on /new (per Junie CLI's bundled docs). hooks/hooks.json
matches only "clear": compact, startup and resume keep the markers, because a
compacted session is still the same planning session.

On Antigravity, whose SessionStart payload has no source, it is every root
session's start (conversationId equal to rootConversationId), the root
hooks.json running this hook with `--host antigravity`. A subagent's
SessionStart does nothing: its markers are its root session's, which it must
not lift. A resumed or compacted root session with the same id loses its
markers too; a guard armed in a context never told why is the worse failure.

Deletes both kinds, grilling (arms the edit guard) and planning (Junie's,
ADR-0025, and Antigravity's pending message). Emits no context and never
fails the session start: no session id, a missing marker, or a failed
deletion all end in a silent exit 0.
"""
from __future__ import annotations

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Mapping

from orch.common import rm_f
from orch.hooks import core
from orch.host import ANTIGRAVITY


def main(stdin_text: str, env: Mapping[str, str]) -> core.Result:
    payload = core.read_payload(stdin_text, env)
    if not payload.session or not _starts_afresh(payload):
        return core.Result()
    for kind in (core.GRILLING, core.PLANNING):
        rm_f(core.marker_path(env, kind, payload.session))
    return core.Result()


def _starts_afresh(payload: core.Payload) -> bool:
    """Whether <payload> starts a fresh context in its session id: a root
    session's on Antigravity, else source "clear" - the source check also
    standing guard for a host that ignores the matcher."""
    if payload.host == ANTIGRAVITY:
        return not payload.subagent
    return payload.start_source == "clear"
