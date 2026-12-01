"""The planning-message hook: delivers the planning message once per session
when planning starts. One hook, two hosts; the tool that asks the closing
question and the sentence on how to run the next skill differ between them,
and only Junie asks the question again when a plan is confirmed.

Claude Code: PostToolUse on the Skill tool. Two skills mark that planning has
begun: the plugin's own orch-interview, and, when mattpocock-skills is
installed, its grilling, through which grill-me, grill-with-docs, wayfinder
and improve-codebase-architecture all funnel.

Junie CLI: UserPromptSubmit (#202). Junie has no PostToolUse event and no
Skill tool, so the hook matches a planning entry point named in the raw prompt
(Junie rewrites a typed /<skill> into $<skill>). Accepted gap: when Junie
picks grilling on its own, no prompt names it and nothing is sent. Junie's
router sends grilling to its plan agent, which ends on its own plan screen, so
on Junie the closing question is asked again when that screen is confirmed.
The payload's host tells the hosts apart; Claude Code's own UserPromptSubmit
is ignored.

It injects context only. It cannot force compliance, which is why the real
durability lives in .orchestrator/state.json and, on Claude Code, the edit
guard; on Junie, orch.sh init's flow-start working-tree check (ADR-0025). It
sends only what depends on the session: the planning rules, this repo's
triage labels, the host's ask tool, and, beside a running flow, that flow and
its two cases (about that flow, point to its next or redo; about anything
else, the close). The fixed closing rules - the interviewed-issue step, the
done-close (#985), the route question and the routes, side checkout included
(#640, #729) - live in orch-interview's "## Closing" section (#1980), because
Claude Code keeps hook context of 10 KB or more out of the conversation.
Entry points that do not load that skill are pointed at the section by
absolute path.
"""
from __future__ import annotations

import os
import re
from typing import Mapping, Optional, Pattern

from orch.common import SPACE_CLASS
from orch.flow_state import flow_state_file, flow_state_get_many, flow_state_running
from orch.git import Git
from orch.hooks import core
from orch.planning_allowlist import planning_allowlist_text, planning_records_text
from orch.triage_labels import TriageLabels

# The fixed prompt confirming Junie's plan screen submits to the main agent.
PLAN_CONFIRMED = "Implement the suggested plan"
# The planning entry points a Junie prompt may name, each under any scope.
ENTRY_POINTS = ("grilling|grill-me|grill-with-docs|wayfinder|improve-codebase-architecture"
                "|orch-interview")


def entry_pattern(names: str, exact: Optional[str] = None) -> Pattern[str]:
    """The pattern of a "/" or "$" reference to an entry point, standing as
    its own word: "$grill-me x" matches, "$grilling-notes" and prose do not.
    <names> is an alternation of names, each matched under any scope;
    <exact>, when given, is one more alternative matched only as written,
    for a command such as orchestrator:interview, because a bare /interview
    is not ours. One grammar for the trigger and the pointer check, so they
    cannot drift."""
    alt = "([a-z-]+:)?(%s)" % names
    if exact:
        alt += "|" + exact
    return re.compile(r"(\A|%s)[/$](%s)(%s|\Z)" % (SPACE_CLASS, alt, SPACE_CLASS))


TRIGGER = entry_pattern(ENTRY_POINTS, "orchestrator:interview")
ORCH_INTERVIEW = entry_pattern("orch-interview")


class Flow:
    """The flow beside the planning session, from its one read of the
    state file: whether it is active, readable, and its issue, slug and
    phase. No file is no active flow; otherwise flow_state_running judges
    that read, so a state file that cannot be read is a running flow,
    unnamed."""

    def __init__(self, root: str) -> None:
        self.active = False
        self.readable = False
        self.issue = self.slug = self.phase = ""
        state = flow_state_file(root)
        if not os.path.isfile(state):
            return
        values = flow_state_get_many(state, ("issue", "slug", "phase"))
        self.active = flow_state_running(values)
        if values is None:
            return
        self.readable = True
        self.issue, self.slug, self.phase = values["issue"], values["slug"], values["phase"]


def _flow_branches(flow: Flow, next_redo: str) -> str:
    """The closing's two cases beside an active flow, the flow named by
    whatever state.json holds: its issue, else its slug with "has no issue
    yet", else neither; plus its phase, where a null phase is a flow init
    just started. Only state that cannot be read leaves it unnamed, with no
    phase claimed."""
    flow_at = "at phase " + flow.phase if flow.phase else "just started"
    if not flow.readable:
        named, subject = "a flow is active in this checkout", "that flow's own work"
    elif flow.issue:
        named = "the flow for #%s is active in this checkout, %s" % (flow.issue, flow_at)
        subject = "this flow's issue, #" + flow.issue
    elif flow.slug:
        named = ("the flow %s is active in this checkout, %s; it has no issue yet"
                 % (flow.slug, flow_at))
        subject = "this flow's change"
    else:
        named = "a flow with no issue or slug is active in this checkout, " + flow_at
        subject = "this flow's change"
    return ("- Beside this planning session, %s. At the close, decide\n"
            "  from this planning session's conversation which of two cases applies:\n"
            "  - If this planning was about %s: ask no route question and\n"
            "    skip the interviewed-issue step and the done-close, since that flow already"
            " holds the\n"
            "    work. The next step is that flow's: point the user to %s.\n"
            "  - Otherwise: run the interviewed-issue step and the done-close\n"
            "    unchanged, then the route question unless the done-close applies."
            % (named, subject, next_redo))


def main(stdin_text: str, env: Mapping[str, str]) -> core.Result:
    payload = core.read_payload(stdin_text)
    event = payload.event or "PostToolUse"
    junie = payload.host == "junie"
    plan_confirmed = False
    if event == "UserPromptSubmit":
        if not junie:
            return core.Result()
        plan_confirmed = payload.prompt == PLAN_CONFIRMED
        if not plan_confirmed and not TRIGGER.search(payload.prompt):
            return core.Result()
    elif "grilling" not in payload.skill and "orch-interview" not in payload.skill:
        # grill-me and grill-with-docs route through grilling rather than
        # being it, so matching the substring catches them without
        # double-firing.
        return core.Result()

    # No session_id, no marker: there is nothing to key the guard to, so it
    # stays unarmed and the once-per-session check cannot apply. On Claude
    # Code the marker also arms the edit guard. On Junie it does not
    # (ADR-0025): its marker is the planning kind, which the guard never
    # reads, and only keeps the message to once per session and gates the
    # plan confirmation. A plan confirmation counts only in a session that
    # planned, so it needs the marker rather than being stopped by it, and
    # asks on every confirmation.
    marker = ""
    if payload.session:
        marker = core.marker_path(env, core.PLANNING if junie else core.GRILLING, payload.session)
    if plan_confirmed:
        if not marker or not os.path.exists(marker):
            return core.Result()
    elif marker and os.path.exists(marker):
        return core.Result()

    try:
        root = Git(env=env).toplevel_at(payload.cwd)
    except OSError:
        # git cannot start in <env>: as no repository, nothing is sent.
        return core.Result()
    if root is None:
        return core.Result()

    # Beside an active flow (#640): the planning may be re-planning that
    # flow, or a different change planned in another terminal on the same
    # checkout. The hook cannot tell which - the skill's arguments are free
    # text - so it states both cases, and the model picks one. A done flow is
    # finished work, so planning beside it gets the ordinary message.
    flow = Flow(root)
    labels = TriageLabels(lambda: root)
    plugin_root = core.plugin_root(env)
    closing_skill = plugin_root + "/skills/orch-interview/SKILL.md"
    if junie:
        ask_tool = "the ask_user tool"
        next_redo = ("the **Next phase** and **Redo** sections of %s/skills/orch-flow/SKILL.md\n"
                     "    (this host has no plugin commands: read that file and follow the"
                     " section\n"
                     "    the user picks)" % plugin_root)
    else:
        ask_tool = "the AskUserQuestion tool"
        next_redo = "/orchestrator:next or /orchestrator:redo"

    # The orch-interview skill loads in full, so its entry point needs no
    # pointer. Every other entry point, and Junie's plan-confirmed prompt,
    # reads the section.
    if plan_confirmed:
        point_to_closing = True
    elif event == "UserPromptSubmit":
        point_to_closing = not ORCH_INTERVIEW.search(payload.prompt)
    else:
        point_to_closing = "orch-interview" not in payload.skill
    if point_to_closing:
        closing_line = ("- The rules for closing this planning are in the `## Closing` section"
                        " of\n"
                        "  %s. Read that section by this absolute path before the close, with\n"
                        "  $ORCH there being %s/scripts/orch.sh." % (closing_skill, plugin_root))
    else:
        closing_line = ("- The rules for closing this planning are in the `## Closing` section"
                        " of the orch-interview skill.")

    flow_branches = _flow_branches(flow, next_redo) if flow.active else ""
    confirm_lead = ("Only in the second case above (planning about anything else): before you"
                    " implement anything" if flow.active else "Before you implement anything")
    session_facts = (
        "- This repo's triage labels: ready-for-agent is `%s`, wontfix is `%s`,"
        " ready-for-human is `%s`.\n"
        "- Ask the closing questions with %s."
        % (labels.label("ready-for-agent"), labels.label("wontfix"),
           labels.label("ready-for-human"), ask_tool))

    if plan_confirmed:
        return core.Result(out=core.context(event, (
            "The orchestrator plugin is installed in this repo, and the user just\n"
            "confirmed a plan from a planning session.\n"
            "%s\n"
            "%s\n"
            "%s\n"
            "- %s, and without editing any file first, ask the\n"
            "  user how to carry the plan out, by the Closing section's route question."
        ) % ("\n" + flow_branches if flow_branches else "", closing_line, session_facts,
             confirm_lead)))

    text = (
        "The orchestrator plugin is installed in this repo. Planning is phase one\n"
        "of an orchestrated flow: plan -> spec -> implement -> review, where each phase\n"
        "runs in a fresh session connected by handoff files.\n"
        "\n"
        "While this planning session is running:\n"
        "\n"
        "- Do NOT offer to implement, and do NOT write or edit code. Planning artifacts\n"
        "  (%s) are fine; source files are not.\n"
        "- Glossary and ADR changes (%s) are records: never edit them. Write the exact"
        " wording you intend into the plan, so the spec carries it verbatim.\n"
        "%s%s\n"
        "%s\n"
        "- When you reach a shared understanding, do not close with a scripted line and\n"
        "  do not decide the next step yourself: close as the Closing section says.\n"
        "\n"
        "If this session runs under a wayfinder skill, \"approved\" means the\n"
        "whole map is done, not that one ticket resolved. Do not start the flow after a"
        " single ticket."
    ) % (planning_allowlist_text(), planning_records_text(),
         flow_branches + "\n" if flow_branches else "", closing_line, session_facts)

    # The marker means the message was delivered: written only now, the
    # message built, so a load that ends early leaves none and arms no guard
    # (#2544).
    if marker:
        try:
            open(marker, "w").close()
        except OSError as error:
            # As the bash hook's `: >"$marker"` under `set -e` did: the
            # failure is the hook's, a non-blocking error the host shows,
            # and no message goes out with no marker behind it.
            return core.Result(err="orch: hook.py grilling: cannot write %s: %s\n"
                               % (marker, error.strerror), status=1)
    return core.Result(out=core.context(event, text))
