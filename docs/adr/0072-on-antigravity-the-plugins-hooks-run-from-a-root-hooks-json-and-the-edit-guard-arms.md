On Antigravity, the plugin's hooks run from a root hooks.json and the edit
guard arms
==========================================================================

Departs from ADR-0025 for Antigravity, restoring there ADR-0023's read lift
and its rule that only the plugin's own copy of a skill file counts, and
supersedes in part ADR-0071: its pointer to a SessionStart hook that syncs
agent copies.

Antigravity CLI loads a native plugin's hooks only from
`<plugin-root>/hooks.json`, in its own format, so the plugin ships a second
hooks file at its root, read by `agy` alone, whose commands name the host to
`hook.py` outright. The hooks there reuse `orch.hooks`, reading `agy`'s
camelCase payload and writing its output shapes.

The edit guard arms on Antigravity. A planning session's marker, keyed by
`rootConversationId` so its subagents are guarded too, arms the guard on `agy`'s
write and edit tools, and a quick implementation lifts it by a `read_file` of
`orch-quick-implement/SKILL.md` or by `/orch-quick-implement` in the user's
prompt. ADR-0025 dropped the guard on Junie because its lift rested on a path
field nobody had verified, and sessions stayed locked out. On `agy` both lift
triggers were seen live, and the deny names the file whose read lifts it, so
the model can always lift it.

The `run_command` guard acts on subagents (`conversationId` differs from
`rootConversationId`) and autopilot sessions, and only denies: `agy`'s
`"allow"` decision, the one that carries a rewritten command, also approves the
call past `agy`'s own permission check.

No hook syncs agent copies at session start. Probed through T3 Code's ACP on
`agy 1.5.24`, `agy` reads `.agents/agents/` concurrently with the `SessionStart`
hook, not after it: a copy the hook wrote was found once and missed once, and
missed always when the hook waited 2 seconds before writing it.

## Considered Options

- **Keep the nudge, as on Junie (ADR-0025).** Rejected: Antigravity offers a
  verified mechanical trigger and lift, the condition ADR-0013 set for arming.
- **Rewrite a subagent's command to close stdin, as under Claude Code's
  bypassPermissions.** Rejected: the rewrite would auto-approve the command.
- **Sync agent copies in a SessionStart hook.** Rejected: it races the read it
  was meant to precede.

## Consequences

Through T3 Code, `agy` runs with its own config dir, so the hooks fire only
from a workspace install at `.agents/plugins/orchestrator/`; a user-level `agy
plugin install` does not reach those sessions. A copy an `agent sync` writes
mid-session still takes the **Start a fresh subagent** fallback until the next
session.
