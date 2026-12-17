# Host capabilities

Skills name a **capability** ("invoke a skill", "start a fresh subagent"), and
this table says how each **host** provides it. Read your host's column: Claude
Code has the Skill and Agent tools. "Junie" here and throughout the plugin
means the Junie CLI, not the Junie plugin for JetBrains IDEs. It has no Skill
tool, and it loads the plugin's `agents/`, but its capability filter can hide
them from the model. Antigravity CLI (`agy`) loads the plugin natively via
`.antigravity-plugin/plugin.json`; it has no Skill tool and no `commands/`
loading, it starts the plugin's agents from translated agent copies
(ADR-0069), and it runs the plugin's hooks from a second `hooks.json` at the
plugin root, in its own format (ADR-0072).

A cell marked **Fallback** means that host lacks the capability, or cannot
use it for the step at hand. Do what
[Fallbacks](#fallbacks) says for it, and record it: one line naming the
capability, the fallback taken, and the step, in the phase's handoff under
**Host fallbacks** (see the `orch-handoff` skill). A review loop records its
fallbacks in its terminal PR comment, and a quick implementation records them
in its PR body. A run that needed none says so, naming the host.

A cell marked **Unverified** means nobody has confirmed whether that host has
the capability. Try it; if it is missing, take the fallback and record it the
same way.

Adding a host means adding a column here, giving it a host-name constant in
`scripts/orch_py/orch/host.py` beside `CLAUDE`, `JUNIE` and `ANTIGRAVITY`, the
one name every host comparison in the plugin reads, adding its `Host` row to
the host table, `HOSTS` in the same file, which holds every per-host fact the
plugin uses (its install lines among them, #132), plus its `HostSpec` row in
the agent noun's `HOST_SPECS` (`scripts/orch_py/orch/agent.py`) when the host
has agent settings, and teaching the plugin to detect it
(`host_detect` in `scripts/orch_py/orch/host.py` for a host told apart by its
environment, and `hook_host` in the same file for the hooks: it names
Antigravity outright from the `--host` that `hook.py` is run with from that
host's own root `hooks.json`, else tells a host apart by its hook payload
through `host_from_project_path`).
Fill a cell only with a verified fact, and write "unverified" for anything not
yet confirmed. The Junie CLI column comes from the documentation bundled with
Junie CLI 3419.7 and from tool calls observed in Junie CLI 3419.7 sessions
(recorded under `~/.junie/sessions`),
which count as verified facts. The Antigravity CLI column comes from live
probes against Antigravity CLI (`agy 1.5.13`, some re-checked on `1.5.14`, and
its subagent starts re-tested through T3 Code's ACP on `agy 1.5.24`), a hook
probe through T3 Code's ACP on `agy 1.5.24`, with a throwaway workspace plugin
logging every hook payload (#4057), and its bundled plugin documentation.

`orch.sh doctor` reads this table: every row whose cell in the detected
host's column is marked **Fallback** is reported as a capability that host
lacks, and every row marked **Unverified** as unverified, so keep each marker
on exactly its own cells.

| Capability | Claude Code | Junie CLI | Antigravity CLI |
| --- | --- | --- | --- |
| Invoke a skill from a step | The Skill tool, by scoped name (`orchestrator:orch-flow`). | No Skill tool, so the model cannot invoke one mid-step. A human still starts one with `/<name>`, or Junie picks one automatically. Naming a skill as `$<name>` in a prompt is unverified. **Fallback**. | No Skill tool, so the model cannot invoke one mid-step; a human invokes a skill directly as `/<name>` (e.g. `/orch-flow`). **Fallback**. |
| Ask a multiple-choice question | `AskUserQuestion`. | `ask_user`, which the plan agent and the main agent both have (#202). | `ask_question`. |
| Start a fresh subagent | The Agent tool, as a fresh general-purpose agent, or as one of the plugin's agents from `agents/` by its `orchestrator:<name>`, on its role's [agent setting](#agent-settings). | Junie CLI documents custom subagents, each run in its own context ([Junie CLI subagents](https://junie.jetbrains.com/docs/junie-cli-subagents.html)). It loads the plugin's `agents/` as custom agents (#200), but a capability filter at agent start usually hides them, and starting a hidden agent by name fails with `Unknown agent`. Claude Code and Junie both read its `tools:` YAML list as the agent's allowlist, so an agent left visible starts with the tools it needs. **Fallback**. Take the fallback below's general-purpose tier, a fresh general-purpose agent briefed with the agent's file (Junie cannot define an agent at call time, so it skips the defined-agent tier), and record the reason as the agent hidden by Junie's capability filter. JetBrains tracks the filter as JUNIE-5493: appending the plugin's `docs/junie/AGENTS.md` snippet to `~/.junie/AGENTS.md` keeps the agents visible, and [docs/junie/README.md](junie/README.md) gives the command and a per-prompt fallback. The [agent setting](#agent-settings) reaches Junie in generated copies of the plugin's agents under the checkout's `.junie/agents/`, which a skill refreshes with `bash "$ORCH" agent sync` once per run before its first plugin agent; the copy carries the setting, so nothing is passed to the start. Whether a copy a skill names (rather than the user's prompt) gets past the capability filter is unverified (see **Agent settings**). | `invoke_subagent`, as a fresh general-purpose agent, or as one of the plugin's agents by its bare name (`TypeName: "orch-<name>"`, no `orchestrator:` prefix) and no `Model` argument, on its role's [agent setting](#agent-settings). Antigravity cannot run the plugin's own `agents/` files, whose `tools:` name Claude Code's tools, so the agent runs from its generated copy in the checkout's `.agents/agents/`, which wins over the plugin's agent of the same name and carries Antigravity CLI tool names, so it keeps its tool allowlist: a skill runs `bash "$ORCH" agent sync` once per run before its first plugin agent, except the read-only audits (ADR-0060). A finished subagent is resumed with `send_message` to its `conversationId`. Standalone `agy` runs a subagent's `run_command` and `write_file` without `--dangerously-skip-permissions`; through T3 Code's ACP, in a `full-access` session, a subagent's `run_command` and `write_file` run with no approval stall (re-tested on `agy 1.5.24`). `agy` reads `.agents/agents/` at session start (seen standalone on `agy 1.5.25` and through T3 Code's ACP on `agy 1.5.24`, #4625), so a copy a mid-session `agent sync` writes or changes takes effect only in the next session; that read races the `SessionStart` hook rather than following it, so no hook syncs the copies (ADR-0072). `invoke_subagent` takes no definition (its arguments are `TypeName`, `Role`, `Prompt`, `Model` and `Workspace`); a separate `define_subagent` tool defines a subagent type for the rest of the conversation, seen working standalone on `agy 1.5.25` and through T3 Code's ACP, which the fallback below starts as a defined agent (ADR-0073). When `agent sync` writes, updates or deletes a copy, it says so in one `orch: ` line on stderr, listing the copies by kind (new, updated, deleted) and advising a new `agy` session; a sync that changed no copy prints nothing. When the run's own `agent sync` printed that report: a **new** copy's agent goes straight to a defined agent, the fallback below's first tier, with no native try, recorded under **Host fallbacks** with the reason "agent copy new since the session started; started as a defined agent"; an **updated** copy's agent goes straight to a defined agent too, so it runs the current brief and model tier rather than the copy the session loaded, with the reason "agent copy updated since the session started; started as a defined agent"; a **deleted** copy alone needs nothing, since its agent is gone from the plugin and no skill starts it. When the report lists a new or an updated copy, tell the user once in the session, never at each agent start, to start a new `agy` session for full runs, since only a native copy keeps its tool allowlist. Any other "not found" from `invoke_subagent` for a plugin agent takes a defined agent too, recorded under **Host fallbacks** with the reason "agent not found; started as a defined agent", as the starting skill says; a read-only audit, which runs no `agent sync`, takes it for a hunter `invoke_subagent` reports "not found", whatever the cause, and keeps reporting its never-synced case to the user in the session, as the audit skill says. A defined agent that cannot be defined or started falls through to the general-purpose tier, its reason's tail replaced by the failure, as the fallback below says. |
| Start a background subagent | The Agent tool, run in the background, so several ticket subagents build at once and each report returns as it finishes. | No documented way to start a subagent in the background and keep working while it runs. **Fallback**. | `invoke_subagent` runs asynchronously in the background and notifies the caller when it finishes, started as the **Start a fresh subagent** row says, through T3 Code's ACP too: there it ran in the background and returned its finish notice (re-tested on `agy 1.5.24`). |
| Run a subagent pool | Background Agent calls: at most the pool's size in flight, the next started on each completion notice, with no sleep or poll between them. Where the session's own instructions forbid a background Agent call (seen: Claude Code through the Agent SDK in T3 Code), take the fallback under [Run a subagent pool](#run-a-subagent-pool) and say which tier. | No background subagent, per the row above, so no pool whose slot refills on each return. **Fallback**. | Concurrent `invoke_subagent` calls: at most the pool's size in flight, the next started on each completion notice, with no sleep or poll between them. Through T3 Code's ACP only a single start was re-tested (`agy 1.5.24`), so concurrent starts there are unverified. |
| Start a forked subagent | The Agent tool, as a fork. The plugin never asks for one: a fork inherits the context the plugin keeps out. | None. The plugin never asks for one. **Fallback**. | None. The plugin never asks for one. **Fallback**. |
| Start a fresh session | The human runs `/clear`. | The human runs `/new`. Whether the old session keeps running is unverified. `/new` fires `SessionStart` with `source: clear` per Junie CLI's bundled docs, unverified live. | The human runs `/clear` (alias `/new`). Whether `/clear` fires `SessionStart` or rotates `conversationId` in the interactive TUI is unverified. **Unverified**. |
| Start a headless session | `claude -p`, with `--permission-mode`, `--tools` (an allowlist: Agent, Skill, Bash, Read, Edit, Write, Grep, Glob, SendMessage), `--append-system-prompt` (tells the session it is headless and must not end its turn on a question), `--settings` (`disableBundledSkills`, and the built-in `plugin-authoring@builtin` plugin off), `--strict-mcp-config`, `--exclude-dynamic-system-prompt-sections`, `ORCH_AUTOPILOT=1`, `CLAUDE_CODE_DISABLE_EXPLORE_PLAN_AGENTS=1` and `CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=7200000` (print mode waits 10 minutes for background subagents by default, less than a ticket subagent takes; a finite 2 hours still ends a hung session) in its environment, in the issue's side checkout: what `orch.sh autopilot` starts. `/orchestrator:quick-autopilot` (`orch-quick-autopilot` and its `orch-autopilot-planner` agent) is Claude Code only too: it has no Junie path. | Unverified, and no fallback: `orch.sh autopilot` refuses ("autopilot is Claude Code only"). **Unverified**. | Headless autopilot on `agy -p` is deferred; `orch.sh autopilot` refuses ("autopilot is Claude Code only"). **Fallback**. |
| Run a plugin command | `/orchestrator:<command>`. | Whether Junie loads a Claude plugin's `commands/` is not confirmed. **Unverified**. Where commands do not load, `orch-spec-review` is invoked directly with the issue number. | Antigravity CLI does not load `commands/` from native plugins; invoke skills directly as `/<skill-name>` (e.g. `/orch-flow`, `/orch-interview`, `/orch-spec-review`). **Fallback**. |
| Inject context at planning time | A `PostToolUse` hook on `Skill` (`hook.py grilling`) that fires when the skill name contains `grilling` or `orch-interview`. It sends a short state block (the planning rules, the repo's triage label strings, the ask tool, any flow running beside the session) well under Claude Code's 10 KB inline limit for hook context, and on `grilling` points the agent at the `## Closing` section of `skills/orch-interview/SKILL.md` by absolute path; `orch-interview` loads that section in full. | A `UserPromptSubmit` hook (`hook.py grilling`, #202) that fires when the prompt names a grilling entry point as `/<name>` or `$<name>` (`grilling`, `grill-me`, `grill-with-docs`, `wayfinder`, `improve-codebase-architecture`, or `orch-interview`, each under any scope, or `orchestrator:interview`). The message is the same short state block; every entry point except the `orch-interview` skill itself, and the plan-confirmed prompt below, is pointed at the `## Closing` section of `skills/orch-interview/SKILL.md` by absolute path. Per the bundled docs, only the interactive TUI fires the event and its context reaches the main agent only. A live probe on #202 confirmed the hook fires from the extension's `hooks.json` and that Junie rewrites a typed `/<name>` into `$<name>`. When Junie picks grilling on its own, no prompt names it and no message is sent. Junie's router sends a grilling prompt to its plan agent, which ends on Junie's own plan screen and skips the closing question, so the hook asks it again when the human picks "Confirm and implement". That submits the fixed prompt `Implement the suggested plan` to the main agent, and a live run on #202 showed the question appear there. "Save the plan and stop" submits no prompt, so nothing is asked. | The root `hooks.json` runs `hook.py grilling --host antigravity` on `PreInvocation` and on `PostToolUse` for `read_file` (ADR-0072). A root session's first model call of a turn (`invocationNum` 0) whose `lastUserInput` names a planning entry point, by Junie's grammar, gets the same short state block as `injectSteps`; a subagent's model calls send nothing. A `read_file` of this plugin's own `skills/orch-interview/SKILL.md`, or of a `SKILL.md` whose directory's name contains `grilling`, cannot inject context from `PostToolUse` on `agy`, so it records the planning as pending and the next root `PreInvocation` sends it. Sent once per root session; the ask tool is `ask_question`, a flow's next and redo are `/orch-flow`'s, and every entry point but `orch-interview` is pointed at the `## Closing` section by absolute path. Through T3 Code, only a workspace install at `.agents/plugins/orchestrator/` loads the hooks. |
| Arm the edit guard | A `PostToolUse` hook on `Skill` writes the planning marker, and the edit guard (`hook.py guard`) denies source edits (ADR-0006). A `Skill` call to `orchestrator:orch-quick-implement` lifts it. | None: the guard does not arm on Junie (ADR-0025). The planning message and the `docs/junie/AGENTS.md` planning section steer planning away from source edits, and `orch.sh init`'s working-tree check catches any at flow start. **Fallback**. | The planning trigger writes the grilling marker, keyed on `rootConversationId` so the session's subagents are guarded too, and the edit guard (`hook.py guard --host antigravity`) denies source edits on `PreToolUse` for `write_file`, `edit_file`, `replace_file_content`, `multi_replace_file_content` and `write_to_file` (ADR-0072). A `read_file` of this plugin's own `orch-quick-implement/SKILL.md`, or a prompt naming `/orch-quick-implement`, lifts it; the deny names that file's absolute path and `/orch-flow`. |
| Guard the batch question | Two hooks, armed by a `spec-review check` pass line naming a `view.md` and disarmed by the next `spec-review apply` or human message (apply wins within its own tool call, so a combined `check && apply` call stays disarmed; an `--unattended` pass line carries no such tail and never arms), sharing one transcript scan (`orch/hooks/paste_guard.py`). A `PreToolUse` hook on `AskUserQuestion` (`hook.py paste_guard`) refuses every ask with the view, told to end the turn on it and the question in one plain-text reply, not the ask tool, until one text block after that pass line holds the whole view. A `Stop` hook (`hook.py paste_stop_guard`) refuses to end the turn, handing the view back the same way, unless one text block after that pass line - the same window - holds it (#1287, #1350, #1421, ADR-0051). | No `PreToolUse` guard: the nudge in `check`'s pass line instead. **Fallback**. The `Stop` hook has no tool matcher, so it may fire; whether Junie fires `Stop`, and what its payload holds, is not confirmed. **Unverified**. On Junie's payload or transcript it fails open. | The same two hooks, on `PreToolUse` for `ask_question` and on `Stop`, with the same arm and disarm rules, reading `agy`'s `transcript_full.jsonl` (ADR-0072). The `Stop` guard lets the turn end once `executionNum` is above 0 or `continuationActive` is set. |
| Open a report in the browser | `xdg-open <file>` on Linux or `open <file>` on macOS, through the Bash tool. Where neither command is there or it fails (a headless or remote machine), take the fallback. | Its shell runs the same commands; whether a browser opens from it is unverified. **Unverified**. | Its shell runs `xdg-open` or `open`; whether a browser opens from it is unverified. **Unverified**. |
| A stray stdin read in a Bash call ends instead of hanging | A `PreToolUse` hook on `Bash` (`hook.py bash_guard`, #2001, #2002) acts on plugin subagents (an `agent_type` starting `orchestrator:orch-` or `orch-`) and `ORCH_AUTOPILOT=1` sessions only; a human's own session is untouched. Under `bypassPermissions` it rewrites the command to start with `exec </dev/null`, so a stray read gets end-of-file at once. Under any other mode it denies a command whose parts include a plain stdin read from a fixed list (`cat` with no file argument or with `-`, `read`, `python`, `python3` or `node` with no script named, unless an option gives it its code, module or mode or makes it print and exit, or with `-` as the script, `bash -s`, `sh -s`), with a reason saying how to supply input; a part inside an open compound command (a group, loop, `if`, `case`, subshell or function body) is not judged, its stdin being whatever feeds the compound as a whole (an accepted false negative: an unfed `{ echo start; cat; }` passes and would hang, as does a reader on an inner line of a multi-line command substitution or array literal). | Whether Junie fires a `PreToolUse` hook on its Bash tool, and what its payload holds, is not confirmed; the hook fails open on its payload. **Unverified**. The agent instruction line (never run a command that reads stdin without supplying it, with `</dev/null` as the plain case) is the fallback. | A `PreToolUse` hook on `run_command` (`hook.py bash_guard --host antigravity`, ADR-0072) acts on subagents (`conversationId` differs from `rootConversationId`) and `ORCH_AUTOPILOT=1` sessions only, and denies a plain stdin read from the same list with the same reason. It never rewrites a command: `agy`'s rewriting `"allow"` would also approve the call past its permission check. |
| A process poll or kill by pattern is refused | A `PreToolUse` hook on `Bash` (`hook.py bash_guard`, #2085) acts on plugin subagents (an `agent_type` starting `orchestrator:orch-` or `orch-`) and `ORCH_AUTOPILOT=1` sessions only, under every permission mode; a human's own session is untouched. It denies a command with an unquoted `pgrep` or `pkill` word, or a path ending in `/pgrep` or `/pkill` - a word inside a `$(...)` or backtick substitution within double quotes or in an unquoted-delimiter heredoc body counts, as bash runs it - with a reason telling the session to run a re-callable command again and keeping the foreground-and-wait advice for any other long command (*Run a long command*). Within that one hook the deny outranks the `bypassPermissions` rewrite, so a pgrep poll is denied, not allowed with a rewrite; it does not rely on the host ranking two hooks' outputs. | Whether Junie fires a `PreToolUse` hook on its Bash tool is not confirmed. **Unverified**. The agent instruction line (never background it and sleep, poll or kill it) is the fallback. | The same `run_command` hook, on the same subagents and autopilot sessions, denies an unquoted `pgrep` or `pkill` word with the same reason, before it looks for a stdin read (ADR-0072). |
| Search and read code | The three steps of a lens's search-and-read rules. List the matching files: Grep with `output_mode: files_with_matches`. Search the content: Grep with `-n` and `head_limit`, scoped to the files from step one. Read a range: Read with `offset` and `limit`. Glob for path patterns. | Per the bundled docs, the tool groups are `Read`, `Glob` and `Grep`, and a `tools:` allowlist or hook matcher uses those names. Observed in Junie CLI 3419.7 sessions, the model calls `grep_search(regex, path, file_extension_list)`, in the `Grep` group; `glob_search(glob, path)`, in `Glob`; and `open(path, line_number)`, plus `open_entire_file`, `scroll_up` and `scroll_down`, in `Read`. `grep_search` returns matches grouped by file with line ranges, so line numbers are there, but it has no files-only mode and no result cap the caller sets; its own truncation threshold is unverified. `open` has no offset and limit, and its window size is unverified. **Fallback**. | `grep_search` (regex search with path/filter options), `find_by_name` (glob search), and `read_file` with `StartLine` and `EndLine` for bounded range reads. |
| Run a long command | A **re-callable command** (`verification run`, `review ci`, `spec-review wait`) is run in the Bash tool in the foreground, `timeout: 600000` (its maximum), and run again while it exits 75, which means still running (ADR-0065); it never outlives its work, so nothing is polled. Any other long command is run the same way in the foreground and waited for: a call still running at the timeout is moved to the background by the harness, which notifies the session when it exits, so wait for that notice and use its exit code, never starting a second copy; a run the host stops is a failed run. Never `run_in_background` followed by a sleep, poll or kill, which the harness blocks or kills. | Whether Junie's shell waits for a command this long in the foreground, and its timeout, is not confirmed. **Unverified**. | `run_command` runs in the foreground up to `WaitMsBeforeAsync` (max 10 s), then auto-backgrounds without killing the command and notifies the session when it exits. Re-callable commands (`verification run`, `review ci`, `spec-review wait`) still re-run while they exit 75. |

## Agent settings

This is the one definition of how a skill starts one of the plugin's agents
on its role's **agent setting**: the model and reasoning effort the user
chose for that role with `orch.sh agent set` (see `docs/how-it-works.md`'s
**Agent settings**). A role is one of `implementer`, `lens`, `reviewer`,
`fixer`, `closer`, `resolver` and `auditor`. Each skill or doc that starts an
agent names the roles it starts and points here, and states none of this itself.

- Run `bash "$ORCH" agent get <role>` once, at the start of the skill's run,
  before its first agent starts. It prints `model <alias|inherit>` and
  `effort <level|inherit>`. Every agent of that role the run starts uses
  those values, even if the setting changes mid-run.
- For every agent of that role the run starts, pass `model` and `effort` to
  the Agent tool, leaving out each one whose value is `inherit`. A role with
  no setting starts exactly as it would without this section. The user's
  setting, read and passed by these instructions, is the explicit ask the
  Agent tool's `effort` parameter needs.
- If `agent get` refuses, stop the run and relay its message.
- On Junie and on Antigravity, the setting travels in agent copies instead
  (see **Host fallback**): before a skill starts any plugin agent, it runs
  `bash "$ORCH" agent sync` once per run - except the read-only audit skills,
  `orch-audit-docs`, `orch-audit-code` and `orch-audit-tests`, which never sync
  (ADR-0060): their
  hunters carry the `auditor` setting only from copies the user wrote with
  `orch.sh agent sync --host <host>`. A failed sync stops the run, relaying its
  message. The skill reads no `agent get` and passes nothing to the start:
  the copy carries the setting. On Antigravity bare `agent sync` syncs
  Antigravity's copies, and the skill starts each agent by its bare name with
  no `Model` argument.
- If the Agent tool refuses a valid value (the account has no access to
  `fable`, say), stop and report the refusal, naming `bash "$ORCH" agent
  clear <role>` as the fix. Never retry on another model, or without the
  parameter.

**Host fallback.** The Claude Code setting applies only to a plugin agent
started natively through Claude Code's Agent tool. Junie has its own setting
(`--host junie`), which reaches it in agent copies: project-scope copies of
the plugin's agents that `agent sync` writes into the checkout's
`.junie/agents/`, each with the role's `model:` and `reasoningLevel:` in its
frontmatter. A copy named like a plugin agent wins over the plugin's own, so
the agent starts on the copy's setting. Whether a copy a skill names (rather
than the user's prompt) gets past Junie's capability filter is **Unverified**.
If it is hidden, the general-purpose tier of the **Start a fresh subagent**
fallback below, a general-purpose agent briefed with the agent's file, runs
without the setting and is recorded as a host fallback: Junie cannot define an
agent at call time, so it skips the fallback's defined-agent tier.

Antigravity shares that copy-driven workflow. Its setting (`--host
antigravity`) is a model tier alone - `flash_lite`, `flash`, `pro` or
`inherit`, with `--effort` refused - and its copies, in the checkout's
`.agents/agents/`, are written for every agent with a role even at `inherit`:
each translates the agent's `tools:` to Antigravity CLI's tool names, adds
`mainAgent: false`, and carries `model:` only for a tier other than `inherit`
(ADR-0069). Without a copy the session loaded, Antigravity cannot start the
plugin's agent natively, so it starts it as a defined agent, the first tier of
the **Start a fresh subagent** fallback, on the role's Antigravity model tier
(ADR-0073). The read-only audits keep ADR-0060's exception: they sync nothing,
so in a checkout never synced their hunters run as defined agents on the
`auditor` model tier, reported to the user in the session.

Tiers 2 and 3 of that fallback take
no setting: a general-purpose agent briefed with the agent's file, or the work
done in this session, starts on the session's model and effort, and there the
skill skips the read and starts the agent as the fallback says. Tier 1, a
defined agent, runs on its role's Antigravity model tier, which `orch.sh agent
definition` reads, so the skill reads no `agent get` for it either.

## Fallbacks

### Invoke a skill from a step

Read the skill's `SKILL.md` and follow it verbatim, which is what the Skill
tool would have injected:

- An orchestrator skill (`orch-*`) is `skills/<name>/SKILL.md` under the plugin
  root, the directory `orch.sh`'s `scripts/` sits in.

### Start a fresh subagent

This is the one definition of how any of the plugin's agents (its files under
`agents/` in the plugin root) is started when the host cannot start it
natively. The skill that starts the agent says only which agent, with which
prompt, and where to record the fallback. Take the first tier that fits:

1. **A defined agent.** On a host that can define a subagent at call time
   (Antigravity's `define_subagent`), for an agent the session has no current
   copy of, as the **Start a fresh subagent** row's Antigravity cell says, run
   `bash "$ORCH" agent definition <agent>` (`orch.sh agent definition`), which
   prints `name`, `description`, `model` and `system-prompt`. Call
   `define_subagent` with `Name`, `Description` and `SystemPrompt` from the
   printed `name`, `description` and `system-prompt`, `EnableWriteTools:
   true`, `EnableSubagentTools: false` and `EnableMCPTools: false`. Then start
   the agent with `invoke_subagent`, `TypeName` the printed name and `Model`
   the printed `model`, `inherit` included; `Role` and `Prompt` are what the
   skill would give the agent natively. Define each agent once per
   conversation, before its first start in it, and only invoke it on every
   later start; a pool defines each distinct agent before its first start. A
   `define_subagent` answering "already exists" for the `-defined` name means
   this conversation defined it earlier, so invoke it. No check is made that
   an earlier definition still matches a brief edited since. If
   `define_subagent` is missing, or errors with anything but "already
   exists", or `agent definition` fails, or `invoke_subagent` fails for the
   defined name, take tier 2, and record the case's reason with its tail
   replaced by the failure, for example "agent copy new since the session
   started; defined agent unavailable (<the error, one line>); started as a
   general-purpose agent". A defined agent that started and then failed its
   work is not a fall-through: treat it as a failed native start of that
   agent. A defined agent has no tool allowlist: `EnableWriteTools` grants
   `write_file`, `edit_file` and `run_command` together, and every plugin
   agent needs one of them, so a lens's read-only behaviour rests on its
   brief (ADR-0073).
2. **A fresh general-purpose agent.** On a host that has fresh subagents but
   cannot start the plugin's agent natively (did not load `agents/`, or hid
   it, as Junie's capability filter does), or cannot restrict an agent's tools,
   start a fresh general-purpose agent - still never a fork. Its prompt is the
   one the skill would have given the plugin's agent, plus the path of the
   agent's file, to read and follow as its brief. An agent whose file
   restricts its tools loses that restriction this way and keeps its brief's
   instruction. For a reviewer that is only the Edit and Write restriction:
   it keeps Bash either way, so its read-only behaviour through Bash always
   rested on the brief. A lens loses its Read, Grep, and Glob restriction, so
   its read-only behaviour rests on its brief.
3. **In this session.** On a host with no fresh subagent at all, do the
   subagent's work yourself, in this session, from its brief alone: for one of
   the plugin's agents, its file under `agents/`. Read only the files and the
   issue the brief names, and write the report it asks for - for a lens, the
   findings it returns - before moving on.
   Where the brief names a capability this host lacks, take that capability's
   fallback from this file too, and record it where the starting skill
   says. Where a skill starts several agents at once, run them one at a
   time, finishing each report before starting the next. The loop around the
   subagent does not change: a ticket is still closed only once its report is
   written.

Record the tier taken where the starting skill says, with the reason: which
agent was not available, and why.

### Start a background subagent

Build the frontier one ticket at a time, each in its own ticket worktree,
the subagent run in the foreground: the sequential path of the driver
loop in `docs/driver-loop.md`, which `orch-flow`'s implement phase and
`orch-quick-implement`'s implement step both run. The entry check (`ticket
reclaim`) and the combined verification still run (ADR-0036, ADR-0055).

### Run a subagent pool

Take the first tier that fits, in this order:

1. **The session's own background task tool.** Where the session's
   instructions name a tool for background work in place of a background Agent
   call (seen: `delegate_task`, on Claude Code through the Agent SDK in T3
   Code), start each subagent with it and start the next on each completion.
   Take this tier only when the tool starts the same agent the skill names -
   the plugin's agent itself, with the skill's prompt, the agent's tool
   restrictions and its agent setting - and returns each report as it
   finishes. `delegate_task` does not fit (#5708): it takes a task text and a
   provider, model and options, but no agent type, so each child is a
   general-purpose session with every tool, carrying the parent's effort
   option. A child can start the plugin's agent in its own foreground Agent
   call, and the report comes back, but that wrapper is not the same agent
   and runs two sessions for each subagent. Take the next tier.
2. **Foreground batches.** Where the host runs several foreground subagents
   started in one response, start up to the pool's size in one response and
   wait for all of them, then start the next batch. Order the subagents by the
   size hint the skill names, largest first, so subagents of similar expected
   size share a batch. A skill that names no size hint keeps its own order. On
   Junie, whether several foreground subagents run from one response is
   unverified: try it, and take the next tier if they do not. Through T3
   Code, a foreground Agent call sometimes comes back as a background launch
   ("Async agent launched") rather than its report (#5708). That subagent
   did start: never start it again, and read its report from its completion
   notice. While any of the batch came back so, start the next subagent on
   each completion notice instead of after the whole batch, with at most the
   pool's size in flight, as the row's own mechanism does.
3. **One at a time.** Each subagent in the foreground, its report read before
   the next starts. This is the rule the **Start a fresh subagent** fallback
   already gives for several agents started at once.

Whether a tier fits is judged before the pool's first start, from what the
session's instructions and tools say. A start the host refuses is made again
under the next tier; a subagent that did start is never started a second time.
Subagents already started under an earlier tier keep running: the pool waits
for each one's report and reads it like any other before the skill's next
step, so the quick autopilot's summary lists that issue by the line its planner
returned. The starting skill names the tier the pool ended on: a quick autopilot
in its closing summary, an audit to the user.

A subagent started under any tier is still started as the **Start a fresh
subagent** row and [Agent settings](#agent-settings) say. A tier never swaps
the plugin's agent for a general-purpose one: that swap is the **Start a fresh
subagent** fallback's own decision, taken for its own reasons.

### Start a forked subagent

Nothing to do. No skill asks for a fork, so no phase ever takes this
fallback. The row is marked so doctor reports it and a future skill that
wants a fork has to write the fallback here first.

### Run a plugin command

Invoke the skill the command names, and ask for the section it names if it
names one, passing the command's arguments. Every command is a thin route into
a skill, so the skill alone is complete.

### Arm the edit guard

The guard covers Edit, Write, MultiEdit and NotebookEdit on Claude Code, and
`agy`'s write and edit tools on Antigravity CLI (ADR-0072), wherever its hooks
load. It does not arm on Junie (ADR-0025), so there is no real-time guard
there. `orch.sh init` refuses to start a flow while the working tree has
changes outside the planning allowlist (#126), so planning edits are caught at
flow start instead of prevented.

### Guard the batch question

On every host the batch question, its `show <n>` re-ask, its re-ask after a
question and the ticket question are asked the same way, as a turn-final
reply, per `docs/turn-final-reply.md`, holding `check`'s view word for word.

On Claude Code and on Antigravity CLI two guards enforce it, arming on the
same pass line, disarming on the same `spec-review apply` or human message,
and reading the transcript
through one shared scan, so they match the paste and fail open alike. The
paste guard, on `PreToolUse`, refuses every ask until the view is in chat,
not just the first. Its deny message hands the view back and says to end
the turn on it and the question in plain text, and not to use the ask
tool for it.  The short confirmation ask that follows a near-miss answer
passes, since the human's near-miss message disarmed the guard. The Stop
guard refuses to end the turn unless the view is in chat: one text block
written after the arming pass line, the same window as the paste guard's,
so a view pasted before a re-run `check` does not count. A human message
after the pass line disarms both guards: the obligation is one turn long,
so a review the human walks away from - abandoned, stopped on a failure,
aborted - stops guarding at their next message, and a re-run `check` arms
them again. A human message queued mid-turn, if the host writes it to
the transcript before the turn ends, disarms early, and that turn's Stop
allows without a paste. The Stop guard hands the view back with the same
instruction, and lets the turn end once the payload's `stop_hook_active`
is set, so it cannot loop. Both re-read the transcript for a few seconds
before refusing, so a reply written late still counts. Where a host fires
`Stop` before the final reply is in the transcript, the Stop guard does not
fail open: past the window it refuses the reply not yet written, and the
turn ends on the next stop, once `stop_hook_active` is set. Where a host
never fires `Stop`, the Stop guard does nothing, and the paste guard and
the skill text carry the enforcement. On Antigravity CLI the paste guard
refuses `ask_question`, both read `agy`'s `transcript_full.jsonl`, and the
Stop guard lets the turn end once the payload's `executionNum` is above 0 or
its `continuationActive` is set, since `agy` keeps `continuationActive` false
across its forced continuations (ADR-0072).

Junie has no paste guard, so nothing refuses an ask the view was not pasted
before. Junie reads the same hooks file, and the Stop guard has no tool
matcher, so it may fire there; whether it does is unverified, and on a
payload with no `transcript_path` or a transcript with no arming pass line it
allows the turn to end. The nudge in `spec-review check`'s pass line is the
whole enforcement: it names the `view.md` it wrote and says to end the turn on
one plain-text reply, with no tool call, holding the view above word for word
and then the question with its answer words spelled out. Follow it.

### Search and read code

A lens taking this fallback records no fallback line: every Junie run takes
it, and `orch.sh doctor` already reports the gap. Never use Bash `grep -rl`
on any Junie path: a lens run natively keeps its `Read, Grep, Glob` allowlist
and has no Bash, and one run as a general-purpose agent or in the session
keeps its brief's read-only tools, so every path behaves alike.

- **Files only.** Run `grep_search` narrowed by `path` and
  `file_extension_list`, and take only the file names from its file-grouped
  output.
- **Cap.** Limit the content search to the files from step one, one
  `grep_search` per file through `path`, and act on no more than its first
  30 result lines. The tool's own truncation is unverified.
- **Range read.** Open at the line where the range starts with
  `open(path, line_number)`, then `scroll_down` for the next window, and
  never `open_entire_file`. The window size is unverified and may show more
  than 40 lines; act on at most 40 lines from the range's start and treat
  the rest of the window as unread, so the 40-line limit and the "never read
  a whole file" rule both hold.

### Open a report in the browser

Write a Markdown summary in chat instead of opening the HTML report: the
skill that wrote the report (`orch-audit-tests`) says what the summary
holds. Still name the HTML file's path, so a human on a machine with a
browser can open it by hand.

### Run a long command

A host with no foreground run that long runs the command in the foreground
with the longest timeout it allows, and waits for it to exit. For a command
that is not re-callable, a run the host kills at its timeout is a failed run,
handled as the site that ran it handles a failure. For a re-callable command
(`verification run`, `review ci` and `spec-review wait`), a call the host stops
is run again, as one that exited 75 is: for `verification run` the detached run
is not stopped with the call, and running the line again attaches to it;
`review ci` and `spec-review wait` carry on against their stored total. Never
run the command in the background and sleep, poll or kill it. A host whose
foreground limit is shorter than 570 s sets `ORCH_WAIT_BLOCK` below that limit,
so a re-callable command's call returns, exit 75 while its work goes on, before
the host stops it.

## Finding orch.sh

Only Claude Code sets `CLAUDE_PLUGIN_ROOT` in a skill's shell. Antigravity CLI
does not set `PLUGIN_ROOT` in `run_command` shells either, but gives the model
each `SKILL.md`'s absolute path. Junie CLI's agent shell does not set
`JUNIE_EXTENSION_ROOT` - only `JUNIE_DATA`, `JUNIE_SHIM_PATH`, and
`JUNIE_TMPDIR` - and Junie does not tell the model a skill's own directory
(#201). So every skill that runs `orch.sh`, other than a Claude-Code-only one,
uses the path relative to the skill when the host gave its directory, else
looks for the Junie CLI install with a literal
`ls "$HOME"/.junie/extensions/*/orchestrator/scripts/orch.sh`; CONTRIBUTING.md,
"Resolving orch.sh", gives the order and the Claude-Code-only form.

## Execute bit

Some hosts drop the execute bit on the plugin's scripts when they install or
update it: Junie does, and the first hook to run then fails with `Permission
denied` (#142). So nothing in the plugin relies on the bit. `hooks/hooks.json`
runs each hook as `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/orch_py/hook.py"
<hook>`, and every skill and doc runs `bash "$ORCH" …`, never the script
alone. `scripts/orch_py/tests/test_hook_entry.py` enforces the hooks rule and
runs each hook with its scripts at mode 644; the docs lint's
`scan_orch_bash`, in `orch.docs_lint`'s `orch_sh.py`, enforces the `orch.sh`
rule.
