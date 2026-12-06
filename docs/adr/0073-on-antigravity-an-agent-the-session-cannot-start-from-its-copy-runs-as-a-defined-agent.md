On Antigravity, an agent the session cannot start from its copy runs as a
defined agent
=========================================================================

Supersedes in part ADR-0071: its rule that a plugin agent reported "not
found" takes the general-purpose tier of the **Start a fresh subagent**
fallback; and in part ADR-0069: its rule that a read-only audit's hunter
(ADR-0060's audits, which run no `agent sync`) takes that general-purpose
fallback in a checkout never synced.

`agy` reads `.agents/agents/` once, at session start (#4625), so a copy an
`agent sync` writes mid-session is "not found", an updated one runs as the
session loaded it, and an audit in a checkout never synced has no copy at
all. Probes on `agy 1.5.25`, standalone and through T3 Code's ACP in
`full-access` mode, found `define_subagent`, which defines a subagent type for
the rest of the conversation. `invoke_subagent`'s `Model` is honoured for it.
`define_subagent` refuses a name that already exists, a loaded copy's or one
defined earlier in the conversation.

So such an agent runs as a defined agent: `orch-<name>-defined`, its system
prompt pointing at the plugin's own agent file as its brief, started on its
role's Antigravity tier, defined once per conversation. It is the first tier
of the **Start a fresh subagent** fallback, before the general-purpose agent,
and is still recorded as a host fallback.

`define_subagent` has no per-tool allowlist, only `EnableWriteTools`, which
grants `write_file`, `edit_file` and `run_command` together. Every plugin
agent needs one of them - lenses and auditors write their findings file,
reviewers run commands - so every defined agent gets all three, a lens
included. Against the general-purpose agent it lacks only `grep_search` and
`find_by_name`, which `run_command` covers, and subagent and MCP tools no
plugin agent uses, and it gains the role's model tier and the current brief;
against a native copy it loses the
mechanical allowlist, which is why a new `agy` session remains the full run.

## Considered Options

- **Keep the general-purpose agent.** Rejected: it runs on the session's
  model, never the role's tier, and has subagent and MCP tools a defined agent
  does not.
- **Start an updated copy natively.** Rejected: it keeps the allowlist but
  runs a stale brief, which can break what the skill parses back.
- **Put the agent file's whole body in `SystemPrompt`.** Rejected: the model
  must reproduce up to hundreds of lines inside a tool argument, at a cost in
  tokens and fidelity; the general-purpose tier already works from a
  read-the-file brief.
- **Define each agent under its bare name.** Rejected: a copy the session
  loaded holds that name, so the define fails exactly in the updated-copy
  case, and "already exists" would mean two different things.
