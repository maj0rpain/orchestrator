# orchestrator on the Antigravity CLI

Antigravity CLI (`agy`) loads this repo natively through
`.antigravity-plugin/plugin.json`. See
[docs/host-capabilities.md](../host-capabilities.md) for the live capability
matrix and [docs/how-it-works.md's Hosts section](../how-it-works.md#hosts)
for host detection and why the whole plugin must be installed.

## Install

Clone the repository and install it as a user-level plugin:

```
git clone https://github.com/maj0rpain/orchestrator.git
agy plugin install ./orchestrator
```

`agy plugin install` unpacks the plugin into
`~/.gemini/config/plugins/orchestrator/`, copying `skills/`, `agents/`, and
`scripts/` alongside the promoted `plugin.json`.

For a single workspace instead of a user-level install, place the checkout at
`.agents/plugins/orchestrator/` inside that workspace. In both layouts
Antigravity gives the model the exact path of each `SKILL.md`, so skills
resolve `scripts/orch.sh` two directories above the skill's directory without
needing `CLAUDE_PLUGIN_ROOT`.

## Running skills

Antigravity CLI does not load Claude Code's `commands/` directory from native
plugins. Invoke skills directly by name:

- `/orch-interview` to plan a change
- `/orch-flow` to start or continue a flow
- `/orch-quick-implement` for a quick implementation
- `/orch-spec-review` or `/orch-review-pass` for standalone reviews

For a fresh session between flow phases, run `/clear` (alias `/new`) and then
ask for the next phase with `/orch-flow`.

## Host detection and doctor

Antigravity CLI exports `ANTIGRAVITY_AGENT` and `ANTIGRAVITY_CONVERSATION_ID`
to `run_command` shells, so `orch.sh` detects `antigravity` automatically. If
you run `orch.sh` in a terminal outside Antigravity, set:

```
export ORCHESTRATOR_HOST=antigravity
bash ~/.gemini/config/plugins/orchestrator/scripts/orch.sh doctor
```

`orch.sh doctor` reports the capabilities Antigravity CLI currently falls back
on or leaves unverified, checks for stray skills-only copies in
`~/.gemini/config/skills`, and verifies `git`, `gh` and repo config. It
runs on `python3` 3.9 or newer, reporting the one it runs on; without one, it
dies naming the install.

## Subagents and agent settings

`agy` starts the plugin's agents natively through `invoke_subagent`, standalone
and through T3 Code's ACP alike, from generated, git-excluded copies in the
checkout's `.agents/agents/orch-*.md` (ADR-0069, ADR-0071). Antigravity does
not know Claude Code's tool names, so the plugin's own `agents/` files fail
fast there; a workspace copy of the same name wins over the plugin's agent, so
the copy is what runs.
`orch.sh agent sync` writes one copy for every agent with a role - every agent
but the Claude-Code-only `orch-autopilot-planner` - even when every role is
`inherit`, each with:

- the sync marker line, `# written by orch.sh agent sync`, right after its
  opening `---`;
- its `tools:` list translated to Antigravity CLI's names, in order: `Read` to
  `read_file`, `Edit` to `edit_file`, `Write` to `write_file`, `Grep` to
  `grep_search`, `Glob` to `find_by_name`, `Bash` to `run_command`, so the
  lenses, reviewers and auditors keep their mechanical tool allowlists;
- `mainAgent: false`, which keeps the internal agents out of `agy`'s
  main-agent choices while they stay invocable;
- `model: <tier>`, only when the role's tier is not `inherit`.

Every skill but the read-only audits (`orch-audit-docs`, `orch-audit-code`,
`orch-audit-tests`) runs `agent sync` once per run, before its first plugin
agent: on Antigravity, bare `agent sync` syncs Antigravity's copies alone. It
then starts each agent by its bare name, `TypeName: "orch-<name>"` with no
`orchestrator:` prefix and no `Model` argument (the copy carries the tier),
and resumes a finished subagent with `send_message` to its `conversationId`.
`agy` reads `.agents/agents/` at session start (seen through T3 Code on `agy
1.5.24`; standalone unverified, its test held by #4625), so a copy synced or
changed mid-session is seen only from the next session. So `agent sync` reports
whenever it writes, updates or deletes a copy, in one `orch: ` line listing the
copies by kind and saying to start a new `agy` session to run them as synced;
it prints nothing when no copy changed. For example:

```
orch: Antigravity agent copies changed in .agents/agents (new orch-fixer.md orch-implementer.md; updated orch-reviewer-spec.md orch-reviewer-standards.md) - agy may read them only when a session starts, so this session may not see new copies and may run updated ones as they were; start a new agy session to run them as synced
```

A skill whose own sync printed that report still starts each agent natively
first, and tells you once to start a new `agy` session for full runs.

The read-only audits run no `agent sync` (ADR-0060). Run `orch.sh agent sync
--host antigravity` yourself before starting the session for their hunters to
run natively, with their tool allowlist and the `auditor` tier; in a checkout
never synced, an audit starts a general-purpose subagent briefed with the
hunter's file and tells you so.

Antigravity's agent setting is a model tier per role, set with `--host
antigravity`. For example, to run the reviewers on the `pro` tier:

```
orch.sh agent set reviewer --host antigravity --model pro
```

That stores `orchestrator.antigravity.model.reviewer` in git config and syncs
the copies, printing the report above for the copies it updated; the new
tier reaches the next session, so start a new `agy` session before relying on
it. `agent clear` reports the same way when it changes a copy. A tier is
`flash_lite`, `flash`, `pro` or `inherit`: `agy` takes only tier names in an
agent's `model:` and silently drops an agent whose `model:` holds a raw model
ID, so `set` refuses one. Antigravity has no effort setting, so `--effort` is
refused. `orch.sh agent get reviewer --host
antigravity` prints the one line `model <tier|inherit>`, and `orch.sh agent
clear reviewer --host antigravity` (or `--model inherit`) rewrites the role's
copies without `model:`, never deleting them.

Sync deletes a marked copy only once its agent is gone from the plugin, and
never touches an `orch-*.md` without the marker: it refuses, naming each such
file, before writing anything. From Claude Code or a plain terminal, bare
`agent sync` syncs Antigravity's copies only once the checkout holds a local
Antigravity setting or a marked copy; `--host antigravity` syncs them from any
host.

Run `orch.sh doctor` to check the setting. It lists each role's Antigravity
tier on every host, and fails on a tier that is not allowed or on a hand-set
`orchestrator.antigravity.effort.<role>` key. On Antigravity, or once the
checkout holds a local Antigravity setting or `.agents/agents/orch-*.md` files,
it also warns when the copies are missing, stale, extra or unmarked, naming
`orch.sh agent sync --host antigravity, then start a new agy session` as the
remedy.

## Current fallbacks

- **Agent copies read at session start**: seen through T3 Code on `agy
  1.5.24`, `agy` reads `.agents/agents/` once, when the session starts, so a
  copy synced mid-session is "not found" until the next session, and an
  updated copy may still run as the session loaded it. The plugin agent then
  starts as a general-purpose subagent briefed with its file, or from its
  earlier copy, recorded as a host fallback. `agent sync` reports the copies it
  changed and says to start a new `agy` session, and `doctor`'s drift remedy
  names that new session after the sync. A sync before the session starts
  needs a SessionStart hook (#4057); whether standalone `agy` also reads its
  copies only at session start is tested in #4625.
- **Read-only audits in an unsynced checkout**: they run no `agent sync`
  (ADR-0060), so without copies their hunters start as general-purpose
  subagents briefed with the hunter's file, which the audit reports to you.
- **Lifecycle hooks (#4057)**: planning-context injection, the planning edit
  guard, the batch paste guard, and the Bash stdin/pgrep guard hooks are not
  wired yet; skills follow their documented fallbacks and `orch.sh init` checks
  the working tree at flow start.
- **Autopilot**: headless autopilot (`orch.sh autopilot`) is Claude Code only
  and refuses on Antigravity CLI.
