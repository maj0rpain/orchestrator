---
name: orch-quick-autopilot
description: Send one or more issues to autopilot taking every recommended option - a quick autopilot. Selects the issues with `orch.sh autopilot candidates`, shows them once with their label moves, the open blockers each waits for and the skipped ones with reasons, asks the one confirmation, then runs one orch-autopilot-planner subagent per issue, at most 4 at once, and ends with a started, skipped and failed summary. Use when the human runs /orchestrator:quick-autopilot <n>..., --all or --limit <k>. Claude Code only.
---

# Orchestrator quick autopilot

See `GLOSSARY.md`'s **Quick autopilot** entry and
`docs/adr/0061-quick-autopilot-plans-unattended-and-overrides-ready-for-human.md`.
Claude Code only, like every autopilot feature: on a host that cannot start
autopilot, stop and say so. This skill selects, confirms once and dispatches;
each issue's work is the `orch-autopilot-planner` agent's.

```
ORCH="${CLAUDE_PLUGIN_ROOT}/scripts/orch.sh"
```

If `orch.sh` is not at that path, stop and tell the human the quick autopilot is
Claude Code only and needs the full orchestrator plugin
(`/plugin install orchestrator@orchestrator`).

Steps here name capabilities (start a fresh subagent, run a subagent pool,
ask the user a question). `docs/host-capabilities.md` under the plugin
root (two directories above `ORCH`) maps each one to your host.

## 1. Select

The arguments are exactly one form: one or more issue numbers, `--all`, or
`--limit <k>`. With none, or more than one form, stop and say so. Run
`bash "$ORCH" autopilot candidates <the arguments, unchanged>`. It writes
nothing, and prints one line per issue: the number, then `eligible <none|move|
override>` or `skip <reason>`. A blocked issue's eligible line ends in its open
blockers, ` waits #<m>,...`, which are no part of its label move. If it fails,
stop and relay its `orch:` message.
Write nothing to any issue before step 2's confirmation.

## 2. Confirm, once

Show the eligible issues, each with its planned label move (`none`, `move` or
`override`; an `override` replaces a human's `ready-for-human` triage) and, when
its line ends in ` waits #<m>,...`, "waits for #<m>,..." beside it, and the
skipped issues with their reasons. A waiting issue is planned at once like the
others; only its flow waits, until its last blocker closes. Then ask the one
question this skill asks: whether to send the eligible issues to autopilot.
Recommend yes.

With no eligible issue, ask nothing: report the skips and stop. On a no, stop
with nothing written.

## 3. Run one agent per issue

Run the eligible issues as a subagent pool of 4 (host capability
*Run a subagent pool*, no size hint; see that row of
`docs/host-capabilities.md`), in the issue order `autopilot candidates`
printed, each a fresh
`orch-autopilot-planner` subagent.
Its prompt is exactly these three lines, and nothing else:

```
Issue: #<n>
Label move: <none|move|override>
orch.sh: <the path ORCH holds>
```

It needs no agent setting: it starts on the session's model and effort. Each
returns one line: `started`, `skipped <reason>` or `failed <step>: <orch:
message>`. A `started` line goes on, when they apply, with `; waits for
#<m>,...`, the issue's open blockers, and with `; added #<m>: <reason>` for each
blocker the planner added to its issue; a `failed` line ends in the same `added`
parts. One issue's failure never stops the batch: go on with the rest.

## 4. Summarise

End with the summary of every issue: the started, the skipped (the
confirmation's skips, and the agents' `skipped` lines, with their reasons - an
issue found already done names what did the work, and is not closed), and the
failed with their `orch:` messages. A `failed` line after the label move says
the label was moved: a later `/orchestrator:quick-autopilot <n>` plans that
issue again from its interview. Say that the watcher picks the started issues
up, a waiting one once its last blocker closes; this skill starts no watcher.
When the pool took a fallback tier, add one line naming the tier it ended on.

When any agent's line names a blocker, the summary also lists:

- **Every waiting issue** with its blockers, from the `waits for` parts.
- **Every added blocker** with the issue it was added to and its reason, from
  the `added` parts, a failed issue's included. `bash "$ORCH" issue unblock <n>
  --by <m>` removes a wrong one.
- **Every blocker nobody has sent to autopilot**, so that no issue waits
  unnoticed. Once every agent has returned, check each blocker the two lists
  name. For one in another repository (`<owner>/<name>#<m>`), say only that it
  is open. For any other:
  1. `bash "$ORCH" ticket parent <m>`: when it prints a number, the blocker is a
     ticket, and that parent issue is judged in its place, since tickets carry
     no phase label. Otherwise the blocker itself is judged.
  2. `bash "$ORCH" issue labels <issue>` on the judged issue. When it carries no
     phase label (`orch:spec`, `orch:implement`, `orch:review`, `orch:done`) and
     was not started in this run, say that nobody has sent the blocker to
     autopilot, naming the parent when that was judged. A blocker that has
     closed since holds nothing back: leave it out.

  When a check fails, say that the blocker could not be checked, with the
  `orch:` message, and go on. Report such a blocker only: never start it.
