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
`~/.gemini/config/plugins/orchestrator/`, copying `skills/`, `agents/`,
`scripts/` and the root `hooks.json` alongside the promoted `plugin.json`.

For a single workspace instead of a user-level install, place the checkout at
`.agents/plugins/orchestrator/` inside that workspace:

```
git clone https://github.com/maj0rpain/orchestrator.git .agents/plugins/orchestrator
```

In both layouts Antigravity gives the model the exact path of each
`SKILL.md`, so skills resolve `scripts/orch.sh` two directories above the
skill's directory without needing `CLAUDE_PLUGIN_ROOT`.

**Through T3 Code, use the workspace install.** T3 Code runs `agy` with its
own data and config dirs, so a user-level `agy plugin install` does not reach
its sessions: the plugin, and with it the [hooks](#hooks), loads there only
from a workspace install at `.agents/plugins/orchestrator/` (ADR-0072).

## Running skills

Antigravity CLI does not load Claude Code's `commands/` directory from native
plugins. Invoke skills directly by name:

- `/orch-interview` to plan a change
- `/orch-flow` to start or continue a flow
- `/orch-quick-implement` for a quick implementation
- `/orch-spec-review` or `/orch-review-pass` for standalone reviews
- `/orch-merge` to approve autopilot PRs for merging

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
`agy` reads `.agents/agents/` at session start (seen standalone on `agy 1.5.25`
and through T3 Code's ACP on `agy 1.5.24`, #4625), so a copy synced or changed
mid-session is seen only from the next session. So `agent sync` reports
whenever it writes, updates or deletes a copy, in one `orch: ` line listing the
copies by kind and saying to start a new `agy` session to run them as synced;
it prints nothing when no copy changed. For example:

```
orch: Antigravity agent copies changed in .agents/agents (new orch-fixer.md orch-implementer.md; updated orch-reviewer-spec.md orch-reviewer-standards.md) - agy may read them only when a session starts, so this session may not see new copies and may run updated ones as they were; start a new agy session to run them as synced
```

A skill whose own sync printed that report starts each new or updated copy's
agent as a defined agent, with no native try, and tells you once to start a
new `agy` session for full runs: a defined agent runs on its role's tier with
the current brief, but only a native copy keeps the tool allowlist (see
[Current fallbacks](#current-fallbacks)).

The read-only audits run no `agent sync` (ADR-0060). Run `orch.sh agent sync
--host antigravity` yourself before starting the session for their hunters to
run natively, with their tool allowlist and the `auditor` tier; in a checkout
never synced, an audit starts each hunter as a defined agent on the `auditor`
tier, with the hunter's file as its brief, and tells you so.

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

## Hooks

`agy` loads a native plugin's hooks only from a `hooks.json` at the plugin
root, in its own format, so the plugin ships one there beside Claude Code's
and Junie's `hooks/hooks.json`, which `agy` ignores (ADR-0072). Each of its
commands runs `python3 -S scripts/orch_py/hook.py <hook> --host antigravity`
from the plugin's directory; the hooks are the same `orch.hooks` modules the
other hosts run, reading `agy`'s payload and writing `agy`'s output shapes.
Markers are keyed on the session's `rootConversationId`, so a subagent shares
its root session's planning. On Antigravity:

- **Planning message** (`grilling`, on `PreInvocation` and on `PostToolUse`
  for `read_file`): a root session's turn whose prompt names a planning entry
  point, such as `/orch-interview` or `/grill-me`, gets the planning message
  before its first model call; a subagent's does not. A `read_file` of this
  plugin's own `orch-interview/SKILL.md`, or of a grilling `SKILL.md`, records
  the planning as pending, and the root session's next model call sends it.
  It is sent at most once per session, names `ask_question` as the ask tool
  and `/orch-flow` for a flow's next and redo, and points every entry point
  but `orch-interview` at that skill's `## Closing` section.
- **Edit guard** (`guard`, on `PreToolUse` for `write_file`, `edit_file`,
  `replace_file_content`, `multi_replace_file_content` and `write_to_file`):
  while a session is planning and no flow has started, an edit of a source
  file is refused, with the planning allowlist, the records redirect and the
  flow-state deny as on Claude Code. The refusal names `/orch-flow` to start a
  flow and the absolute path of `orch-quick-implement/SKILL.md`.
- **Quick-implementation lift** (`quick_implement`, on `PostToolUse` for
  `read_file` and on `PreInvocation`): a `read_file` of this plugin's own
  `orch-quick-implement/SKILL.md` by a path that, as the call gives it, names
  `orch-quick-implement`, or a prompt naming `/orch-quick-implement`, lifts the
  edit guard. A read through an alias that does not name it may leave the guard
  armed.
- **Paste guard** (`paste_guard` on `PreToolUse` for `ask_question`, and
  `paste_stop_guard` on `Stop`): in an attended spec review, an
  `ask_question` is refused, and the turn kept going, until `spec-review
  check`'s view is pasted into chat. It reads `agy`'s `transcript_full.jsonl`,
  and fails open when it cannot.
- **`run_command` guard** (`bash_guard`, on `PreToolUse` for `run_command`):
  a subagent's, or an `ORCH_AUTOPILOT=1` session's, command with a `pgrep` or
  `pkill` word outside single quotes and quoted-delimiter heredoc bodies is
  refused, and the refusal says how to quote a mere mention. Your own
  session's commands are untouched, and no command is ever rewritten, since
  `agy`'s rewriting decision would also approve the call.
- **Session reset** (`session_start`, on `SessionStart`): a new root session
  deletes the planning markers keyed to its id; a subagent's start leaves
  them.

A hook with nothing to say writes nothing: `agy` reads `{}` from a
`PreToolUse` hook as a deny. No hook syncs agent copies at session start,
because `agy` reads `.agents/agents/` at the same time as the `SessionStart`
hook runs, not after it.

## Current fallbacks

- **Agent copies read at session start**: seen standalone on `agy 1.5.25` and
  through T3 Code's ACP on `agy 1.5.24` (#4625), `agy` reads `.agents/agents/`
  once, when the session starts, so a copy synced mid-session is "not found"
  until the next session, and an updated copy runs as the session loaded it
  (seen standalone on `agy 1.5.25`). So a skill starts the agent of a new or
  updated copy, and any other plugin agent `invoke_subagent` reports "not
  found", as a defined agent, recorded as a host fallback: it defines
  `orch-<name>-defined` with `define_subagent` from what `orch.sh agent
  definition` prints, once per conversation, and starts it on the role's tier
  with the plugin's agent file as its brief, but without the copy's tool
  allowlist (ADR-0073). Where `define_subagent` is missing or fails, the agent
  starts as a general-purpose subagent briefed with its file, on the session's
  model. `agent sync` reports the copies it
  changed and says to start a new `agy` session, and `doctor`'s drift remedy
  names that new session after the sync. No `SessionStart` hook can sync them
  first: `agy`'s read races the hook (ADR-0072), so sync before you start the
  session. `invoke_subagent` takes no definition (its arguments are
  `TypeName`, `Role`, `Prompt`, `Model` and `Workspace`); a separate
  `define_subagent` tool defines a subagent for the rest of the conversation,
  seen working standalone on `agy 1.5.25` and through T3 Code's ACP, honouring
  `invoke_subagent`'s `Model` and refusing a name that already exists.
- **Read-only audits in an unsynced checkout**: they run no `agent sync`
  (ADR-0060), so without copies their hunters start as defined agents on the
  `auditor` tier, with the hunter's file as their brief and without its tool
  allowlist, which the audit reports to you.
- **Hooks through a user-level install under T3 Code**: T3 Code sessions load
  no user-level plugin, so without the workspace install at
  `.agents/plugins/orchestrator/` none of the [hooks](#hooks) run there, and
  skills follow their documented fallbacks, with `orch.sh init` checking the
  working tree at flow start.
- **Autopilot**: headless autopilot (`orch.sh autopilot`) is Claude Code only
  and refuses on Antigravity CLI.
