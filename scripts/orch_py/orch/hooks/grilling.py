"""The planning-message hook: delivers the planning message once per session
when planning starts. One hook, three hosts; the tool that asks the closing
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

Its two patterns, the trigger and the orch-interview pointer check's, are
module-level getters that build core's entry pattern each time they are
called, with no cache. Each is searched through its own wrapper,
_names_trigger or _names_orch_interview, the one place it is paired with
the names it matches (ENTRY_NAMES or orchestrator:interview for the
trigger, orch-interview for the pointer check). Each wrapper calls
core.names_entry_point, which calls the getter only once a plain substring
test shows the prompt holds one of those names, so most prompts build
neither. Off
Antigravity, main first scans the raw stdin text with core.holds_entry_name,
the same substring test: with no \\u escape, no entry point's name and no
plan-confirmed prompt in it, nothing can be sent, so it returns before the
payload is parsed and loads neither json nor re.

Antigravity CLI: the root hooks.json runs it with `--host antigravity`, on
PreInvocation and on PostToolUse for read_file. A root session's first
model call of a turn (invocationNum 0) whose lastUserInput names an entry
point, by Junie's grammar, gets the message. A read_file of this plugin's own
orch-interview/SKILL.md (compared physically, ADR-0023) or of a grilling
SKILL.md cannot inject context from PostToolUse on agy, so it records
planning as pending - the planning marker kind, holding "closing" for a
grilling read - and the next root PreInvocation sends it, writes the
grilling marker and deletes the pending one. Markers are keyed on
rootConversationId, so a subagent's read records planning for its root, and
a subagent's PreInvocation neither sends nor deletes. The ask tool is
ask_question, and a flow's next and redo are /orch-flow's sections.

It injects context only. It cannot force compliance, which is why the real
durability lives in .orchestrator/state.json and, on Claude Code and
Antigravity, the edit guard; on Junie, orch.sh init's flow-start working-tree check (ADR-0025). It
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

from orch.common import rm_f_or_raise
from orch.hooks import core
from orch.host import ANTIGRAVITY, HOSTS, JUNIE

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Mapping, Optional, Pattern

# The plugin's own planning interview skill, named once.
ORCH_INTERVIEW_SKILL = "orch-interview"
# The third-party grilling skill the planning trigger watches for, named once.
GRILLING_SKILL = "grilling"
# The fixed prompt confirming Junie's plan screen submits to the main agent.
PLAN_CONFIRMED = "Implement the suggested plan"
# The planning entry points a Junie prompt may name, each under any scope,
# listed once: the trigger's alternation and the substring gate are both
# built from it.
ENTRY_NAMES = (GRILLING_SKILL, "grill-me", "grill-with-docs", "wayfinder",
               "improve-codebase-architecture", ORCH_INTERVIEW_SKILL)
# The one more entry point matched only as written: a bare /interview is not
# ours.
ORCH_INTERVIEW_COMMAND = "orchestrator:interview"


def trigger() -> Pattern[str]:
    """The pattern of a prompt naming a planning entry point, built by core
    from ENTRY_NAMES and ORCH_INTERVIEW_COMMAND each time it is called, with
    no cache."""
    return core.entry_pattern(ENTRY_NAMES, ORCH_INTERVIEW_COMMAND)


def _names_trigger(prompt: str) -> bool:
    """Whether <prompt> names a planning entry point: trigger, searched only
    once the prompt holds one of the names it is built from."""
    return core.names_entry_point(prompt, trigger, ENTRY_NAMES, ORCH_INTERVIEW_COMMAND)


def orch_interview() -> Pattern[str]:
    """The pattern of a prompt naming the orch-interview skill, built by core
    from (ORCH_INTERVIEW_SKILL,) each time it is called, with no cache."""
    return core.entry_pattern((ORCH_INTERVIEW_SKILL,))


def _names_orch_interview(prompt: str) -> bool:
    """Whether <prompt> names the orch-interview skill: orch_interview,
    searched only once the prompt holds that name."""
    return core.names_entry_point(prompt, orch_interview, (ORCH_INTERVIEW_SKILL,))


def _nothing_to_send(stdin_text: str, env: Mapping[str, str]) -> bool:
    """True when <stdin_text>, off Antigravity, can send nothing before it is
    parsed: it holds no entry point's name, no plan-confirmed prompt and no
    \\u escape, which could spell either. Antigravity is never judged here,
    as a pending planning marker sends with no name in the payload."""
    if core.payload_host(env) == ANTIGRAVITY or "\\u" in stdin_text:
        return False
    return PLAN_CONFIRMED not in stdin_text and \
        not core.holds_entry_name(stdin_text, ENTRY_NAMES, ORCH_INTERVIEW_COMMAND)


class Flow:
    """The flow beside the planning session, from its one read of the
    state file: whether it is active, readable, and its issue, slug and
    phase. No file is no active flow; otherwise flow_state_running judges
    that read, so a state file that cannot be read is a running flow,
    unnamed."""

    def __init__(self, root: str) -> None:
        # Imported only here, as a Flow is read only once there is a message
        # to build: orch.flow_state reaches most of the package, and a call
        # that sends nothing pays for none of it.
        from orch.flow_state import flow_state_file, flow_state_get_many, flow_state_running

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
    yet", else neither; plus its phase. Init seeds the phase, so a null or
    missing one comes only from an older or hand-edited state.json. Only
    state that cannot be read leaves it unnamed, with no phase claimed."""
    flow_at = "at phase " + flow.phase if flow.phase else "at no recorded phase"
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
    # Before the parse, whose json import loads re: most calls name no entry
    # point and pay for neither.
    if _nothing_to_send(stdin_text, env):
        return core.Result()
    payload = core.read_payload(stdin_text, env)
    if payload.host == ANTIGRAVITY:
        return _antigravity(payload, env)
    event = payload.event or "PostToolUse"
    junie = payload.host == JUNIE
    plan_confirmed = False
    if event == "UserPromptSubmit":
        if not junie:
            return core.Result()
        plan_confirmed = payload.prompt == PLAN_CONFIRMED
        if not plan_confirmed and not _names_trigger(payload.prompt):
            return core.Result()
    elif GRILLING_SKILL not in payload.skill and ORCH_INTERVIEW_SKILL not in payload.skill:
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

    root = _repo_root(payload, env)
    if root is None:
        return core.Result()

    # The orch-interview skill loads in full, so its entry point needs no
    # pointer. Every other entry point, and Junie's plan-confirmed prompt,
    # reads the section.
    if plan_confirmed:
        point_to_closing = True
    elif event == "UserPromptSubmit":
        point_to_closing = not _names_orch_interview(payload.prompt)
    else:
        point_to_closing = ORCH_INTERVIEW_SKILL not in payload.skill
    text = _message(payload.host, env, root, point_to_closing, plan_confirmed)

    # The marker means the message was delivered: written only now, the
    # message built, so a load that ends early leaves none and arms no guard
    # (#2544).
    if marker:
        failed = _write_marker(marker)
        if failed:
            return failed
    return core.Result(out=core.context(event, text))


# What an Antigravity pending-planning marker holds when the read that
# recorded it was a grilling SKILL.md: the message it sends points at the
# `## Closing` section. A read of orch-interview's own leaves it empty.
CLOSING = "closing"


def _antigravity(payload: core.Payload, env: Mapping[str, str]) -> core.Result:
    """The hook on Antigravity: a PostToolUse read of a planning SKILL.md
    records planning as pending, since agy's PostToolUse cannot inject
    context; a root session's PreInvocation sends a pending message, else,
    on a turn's first model call (invocationNum 0), one its prompt's entry
    point asks for. lastUserInput keeps the turn's prompt at every later
    call, so matching there would re-arm a guard a quick implementation has
    just lifted. A subagent's PreInvocation neither sends nor deletes: its
    markers are its root session's."""
    if payload.event == "PostToolUse":
        return _record_pending(payload, env)
    if payload.event != "PreInvocation" or payload.subagent:
        return core.Result()
    marker = pending = ""
    if payload.session:
        marker = core.marker_path(env, core.GRILLING, payload.session)
        pending = core.marker_path(env, core.PLANNING, payload.session)
    sent = bool(marker) and os.path.exists(marker)
    if pending and os.path.exists(pending):
        if sent:
            # Its delete failed after the message went out: retrying it
            # never sends the message twice.
            return _remove_pending(pending, core.Result())
        point_to_closing = _pending_points_to_closing(pending)
        consumed = pending
    elif payload.invocation == 0 and not sent and _names_trigger(payload.prompt):
        consumed = ""
        point_to_closing = not _names_orch_interview(payload.prompt)
    else:
        return core.Result()

    root = _repo_root(payload, env)
    if root is None:
        return core.Result()
    text = _message(payload.host, env, root, point_to_closing, plan_confirmed=False)
    if marker:
        failed = _write_marker(marker)
        if failed:
            return failed
    sending = core.Result(out=core.context(payload.event, text, payload.host))
    # The grilling marker already written stops a second send, so a pending
    # marker that cannot be deleted still lets this one go out. <consumed> is
    # the pending marker this send delivers, "" for a prompt's.
    return _remove_pending(consumed, sending) if consumed else sending


def _record_pending(payload: core.Payload, env: Mapping[str, str]) -> core.Result:
    """A read_file of this plugin's own orch-interview SKILL.md, or of a
    grilling SKILL.md, recorded as planning pending under the session key,
    holding CLOSING for the latter. Another checkout's orch-interview is no
    trigger (ADR-0023). Nothing is recorded once the message was sent, and a
    failed write, reported on stderr, sends nothing and exits 0."""
    if payload.tool != HOSTS[ANTIGRAVITY].read_tool or not payload.session:
        return core.Result()
    path = core.tool_path(payload)
    if path == core.own_skill_file(env, ORCH_INTERVIEW_SKILL):
        held = ""
    elif os.path.basename(path) == "SKILL.md" and GRILLING_SKILL in os.path.basename(
            os.path.dirname(path)):
        held = CLOSING
    else:
        return core.Result()
    if os.path.exists(core.marker_path(env, core.GRILLING, payload.session)):
        return core.Result()
    pending = core.marker_path(env, core.PLANNING, payload.session)
    try:
        with open(pending, "w") as marker:
            marker.write(held)
    except OSError as error:
        return core.Result(err="orch: hook.py grilling: cannot write %s: %s\n"
                           % (pending, error.strerror))
    return core.Result()


def _pending_points_to_closing(pending: str) -> bool:
    """Whether the pending message points at the `## Closing` section: unless
    the marker reads empty, an orch-interview read's. One that cannot be read
    points there too - the pointer only adds a read of the section, where
    leaving it out could skip the close's rules."""
    try:
        with open(pending) as marker:
            return marker.read() != ""
    except OSError:
        return True


def _remove_pending(pending: str, result: core.Result) -> core.Result:
    """<result> once the pending marker is deleted; a failed delete reported
    on its stderr, the exit status still <result>'s."""
    try:
        rm_f_or_raise(pending)
    except OSError as error:
        return result._replace(err=result.err + "orch: hook.py grilling: cannot remove %s: %s\n"
                               % (pending, error.strerror))
    return result


def _write_marker(marker: str) -> Optional[core.Result]:
    """None once the grilling or planning marker <marker> is written, else
    the failure as the hook's result: no message goes out with no marker
    behind it."""
    try:
        open(marker, "w").close()
    except OSError as error:
        # As the bash hook's `: >"$marker"` under `set -e` did: the failure
        # is the hook's, a non-blocking error the host shows.
        return core.Result(err="orch: hook.py grilling: cannot write %s: %s\n"
                           % (marker, error.strerror), status=1)
    return None


def _repo_root(payload: core.Payload, env: Mapping[str, str]) -> Optional[str]:
    """The root of the repository the payload's cwd is in, by the git <env>
    names, or None when the read fails (outside any repository, or where git
    cannot start), or with no cwd (an agy payload with none), which an
    adapter bound at "" would read as the hook's own directory: nothing is
    sent."""
    if not payload.cwd:
        return None
    # Imported only here, as the repo root is looked up only once there is a
    # message to send: a call that sends nothing pays for no adapter import.
    from orch.git import Git

    return Git(env=env).at(payload.cwd).toplevel()


def _message(host: str, env: Mapping[str, str], root: str, point_to_closing: bool,
             plan_confirmed: bool) -> str:
    """The planning message for the repo at <root> in <host>'s words, or, on
    <plan_confirmed>, Junie's closing question again; pointed at the
    `## Closing` section by absolute path on <point_to_closing>."""
    # Imported only here, as the message is built only once it is sent: a
    # call that sends nothing pays for neither module's import.
    from orch.planning_allowlist import planning_allowlist_text, planning_records_text
    from orch.triage_labels import TriageLabels

    # Beside an active flow (#640): the planning may be re-planning that
    # flow, or a different change planned in another terminal on the same
    # checkout. The hook cannot tell which - the skill's arguments are free
    # text - so it states both cases, and the model picks one. A done flow is
    # finished work, so planning beside it gets the ordinary message.
    flow = Flow(root)
    labels = TriageLabels(lambda: root)
    plugin_root = core.plugin_root(env)
    closing_skill = core.skill_file(env, ORCH_INTERVIEW_SKILL)
    if host == JUNIE:
        next_redo = ("the **Next phase** and **Redo** sections of %s\n"
                     "    (this host has no plugin commands: read that file and follow the"
                     " section\n"
                     "    the user picks)" % core.skill_file(env, core.ORCH_FLOW_SKILL))
    elif host == ANTIGRAVITY:
        next_redo = "/%s's **Next phase** and **Redo** sections" % core.ORCH_FLOW_SKILL
    else:
        next_redo = "/orchestrator:next or /orchestrator:redo"

    if point_to_closing:
        closing_line = ("- The rules for closing this planning are in the `## Closing` section"
                        " of\n"
                        "  %s. Read that section by this absolute path before the close, with\n"
                        "  $ORCH there being %s/scripts/orch.sh." % (closing_skill, plugin_root))
    else:
        closing_line = ("- The rules for closing this planning are in the `## Closing` section"
                        " of the %s skill." % ORCH_INTERVIEW_SKILL)

    flow_branches = _flow_branches(flow, next_redo) if flow.active else ""
    confirm_lead = ("Only in the second case above (planning about anything else): before you"
                    " implement anything" if flow.active else "Before you implement anything")
    session_facts = (
        "- This repo's triage labels: ready-for-agent is `%s`, wontfix is `%s`,"
        " ready-for-human is `%s`.\n"
        "- Ask the closing questions with the %s tool."
        % (labels.label("ready-for-agent"), labels.label("wontfix"),
           labels.label("ready-for-human"), HOSTS[host].ask_tool))

    if plan_confirmed:
        return (
            "The orchestrator plugin is installed in this repo, and the user just\n"
            "confirmed a plan from a planning session.\n"
            "%s\n"
            "%s\n"
            "%s\n"
            "- %s, and without editing any file first, ask the\n"
            "  user how to carry the plan out, by the Closing section's route question."
        ) % ("\n" + flow_branches if flow_branches else "", closing_line, session_facts,
             confirm_lead)

    return (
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
