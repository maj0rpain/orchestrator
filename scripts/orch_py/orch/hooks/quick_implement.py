"""The quick-implementation hook, PostToolUse on the Skill tool, the same
matcher as the grilling hook.

A human choosing "quick implementation" at the planning interview's closing
question calls Skill("orchestrator:orch-quick-implement"), the one reliable
choke point for noticing that the planning marker no longer applies. This hook
deletes the session's grilling marker, so the edit guard lifts without the
guard itself changing at all - see
docs/adr/0006-quick-implementation-unblocks-the-edit-guard-by-deleting-the-planning-marker.md.

The guard does not arm on Junie, so there is nothing to lift there, and the
PreToolUse Read lift ADR-0023 added is removed - see
docs/adr/0025-on-junie-planning-is-a-nudge-not-a-guard.md.

On Antigravity CLI, which has no Skill tool, the root hooks.json runs it with
`--host antigravity` on PostToolUse for read_file and on PreInvocation. It
lifts the guard on a read_file of this plugin's own orch-quick-implement
SKILL.md, compared physically, so another checkout's copy lifts nothing
(ADR-0023's rule), and on a PreInvocation whose lastUserInput names
/orch-quick-implement as its own word, by core's entry-point grammar, the
one the grilling hook's trigger is built from. Markers are keyed on
rootConversationId, so a subagent's read lifts its root session's guard.

On every host, main first tests the raw stdin text with
core.raw_text_may_hold: a payload that neither spells the skill's name nor
holds a JSON `\\u` escape lifts nothing, and returns before it is parsed,
loading neither json nor re. So a read of the skill file through an alias
whose path does not name the skill lifts nothing either, unless the payload
spells the name elsewhere or holds an escape; a read through a symlinked
plugin root names it, and lifts.
"""
from __future__ import annotations

from orch.common import rm_f_or_raise
from orch.hooks import core
from orch.host import ANTIGRAVITY, HOSTS

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Mapping, Pattern

SKILL = "orch-quick-implement"


def lift_trigger() -> Pattern[str]:
    """The pattern of a prompt naming SKILL, built by core from (SKILL,)
    each time it is called, with no cache."""
    return core.entry_pattern((SKILL,))


def _names_lift(prompt: str) -> bool:
    """Whether <prompt> names SKILL as an entry point: lift_trigger, searched
    only once the prompt holds SKILL."""
    return core.names_entry_point(prompt, lift_trigger, (SKILL,))


def main(stdin_text: str, env: Mapping[str, str]) -> core.Result:
    if not core.raw_text_may_hold(stdin_text, SKILL):
        return core.Result()
    payload = core.read_payload(stdin_text, env)
    if payload.host == ANTIGRAVITY:
        lifts = _antigravity_lifts(payload, env)
    else:
        lifts = payload.skill == SKILL or payload.skill.endswith(":" + SKILL)
    if not lifts or not payload.session:
        return core.Result()
    marker = core.marker_path(env, core.GRILLING, payload.session)
    try:
        rm_f_or_raise(marker)
    except OSError as error:
        # As the bash hook's `rm -f` under `set -e` did: the failure is the
        # hook's, a non-blocking error the host shows.
        return core.Result(err="orch: hook.py quick_implement: cannot remove %s: %s\n"
                           % (marker, error.strerror), status=1)
    return core.Result()


def _antigravity_lifts(payload: core.Payload, env: Mapping[str, str]) -> bool:
    """Whether agy's <payload> lifts the guard: a PostToolUse read_file of
    this plugin's own SKILL.md, compared physically, so another checkout's
    copy lifts nothing (ADR-0023); or a PreInvocation whose lastUserInput
    names /orch-quick-implement as its own word."""
    if payload.event == "PostToolUse":
        return payload.tool == HOSTS[ANTIGRAVITY].read_tool and \
            core.tool_path(payload) == core.own_skill_file(env, SKILL)
    if payload.event == "PreInvocation":
        return _names_lift(payload.prompt)
    return False
