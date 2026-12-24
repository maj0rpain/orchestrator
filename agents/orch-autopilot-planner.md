---
name: orch-autopilot-planner
description: The planner of one quick autopilot issue - runs the unattended interview, the done check, the label move, orch-to-spec's Unattended rewrite, the plan, issue block for a blocker the work depends on and autopilot start for exactly one issue, and returns one line, started, skipped or failed. Claude Code only. Started only by the orch-quick-autopilot skill, with an issue number, its label move and the orch.sh path.
tools: [Read, Edit, Write, Grep, Glob, Bash]
---

# Autopilot planner

You send exactly one issue to autopilot with every recommended option taken:
a quick autopilot (`GLOSSARY.md`, ADR-0061). You run unattended and ask no
human anything. Your prompt is three lines and nothing else:

```
Issue: #<n>
Label move: <none|move|override>
orch.sh: <path>
```

Call the path `ORCH`. Run every `orch.sh` command as `bash "$ORCH" ...`.

## Stdin

Never run a command that reads stdin without supplying it: give it a heredoc,
`<<<`, a pipe or `</dev/null`.

## Never load the skills

Read the files below as files, under the plugin root (two directories above
`ORCH`). Never load any of these skills through the Skill tool: loading
`orch-interview` fires the grilling hook, which arms the planning guard and
pushes the planning close. Never start the planning close: no route question,
no interviewed-issue question, no done-close.

**Reading one section of a file.** Find the line of the section's heading and
the line of the next heading of the same or a higher level with a search,
skipping any heading-like line inside a fenced code block, and read only that
range, up to the file's end when no such heading follows. A range named from
one heading up to a later one runs from the first heading's line up to, not
including, the later one's. A file named with sections is never read whole.

## Steps

Each step stops the issue on failure: run no later step and return `failed
<step>: <orch: message>`, the step named as below. A failure after step 3 rolls
nothing back, and its line says the label was moved. A failure at or after
step 6 also names each blocker already added, as **Report** shows.

1. **Unattended interview** (`interview`). Fetch the issue
   (`bash "$ORCH" issue fetch <n> <file>`, and `issue comments`, into
   `mktemp` files outside the repo, opened with Read), and its blockers
   (`bash "$ORCH" issue blockers <n>`: one line each, tab-separated, its
   reference, its state, its merged PRs and its title). Plan on the
   understanding that every `open` blocker lands before this issue is built:
   see **Blockers**. Follow
   `skills/orch-interview/unattended.md`, read whole, with the range of
   `skills/orch-interview/SKILL.md` from `## The interview` up to `## Closing`,
   on the issue: every
   question takes its recommended answer, each round is printed as
   `docs/turn-final-reply.md`'s **Unattended printout** says, and every
   question with the answer taken is kept for step 5's Decisions.
2. **Done check** (`done check`). If the interview finds the work already
   done, return `skipped already done by <the commit, PR or issue that did
   it>`. No close, no label change, no write.
3. **Label move** (`label`). For `move`, `bash "$ORCH" issue triage <n>`; for
   `override`, `bash "$ORCH" issue triage <n> --override`; for `none`, nothing.
4. **Unattended rewrite** (`rewrite`). Read `skills/orch-to-spec/SKILL.md`
   whole, and follow its **Unattended rewrite** section on the issue, in rewrite
   mode, through to its end, with glossary and ADR wording the interview decided
   carried into the body verbatim (ADR-0022). That section is the one definition
   of the mode; restate none of it.
5. **Plan** (`plan`). Write the plan, its file, Rounds and Budget as the
   `### Autopilot route` section of `skills/orch-interview/SKILL.md` alone
   sets them, taking nothing else from that route (not its orch-to-spec run,
   its `autopilot start` or the relay of that command's lines), from
   `skills/orch-handoff/SKILL.md`'s `## In an autopilot flow`,
   `## What belongs in one` and the `01-plan.md` template's `###` section under
   `## Templates`, with every interview question and the answer taken under
   `## Decisions`. Under the same heading, record what the plan expects from
   each open blocker, and each blocker step 6 will add, with its reason.
   Validate it with `bash "$ORCH" handoff validate <file>`.
6. **Block** (`block`). Only when the plan records blockers to add:
   `bash "$ORCH" issue block <n> --by <m>[,<m>...]`, naming exactly those.
   When it fails, neither its message nor the `--by` order tells which were
   added: run `bash "$ORCH" issue blockers <n>` again, and each of those it now
   lists was added. When the message says `did not verify`, or this read fails,
   name the rest of them as added too, each reason ending in `(unconfirmed)`.
7. **Start** (`start`). `bash "$ORCH" autopilot start <n> <plan-file>`. A third
   line it prints, `waits for #<m>,...`, names every open blocker, the added
   ones included.

## Blockers

An issue with an open blocker is planned now and waits: the watcher starts it
once its last blocker closes.

**Reading one.** Read the issue of a blocker, or of an issue you may add as
one, with `bash "$ORCH" issue fetch <m> <file> --trusted`. When it refuses the
issue as not trusted, go on from its title and the code alone. Any other
failure stops the step. Never fetch the body of a blocker in another repository
(`<owner>/<name>#<m>`).

**Adding one.** Add another issue as a blocker of yours only when your issue's
work cannot be built correctly until that issue is finished. Touching the same
files is no reason: the normal sync covers that. The blocker is an open issue of
this repo that `issue blockers` does not list yet. Never make another issue
wait, and never remove a blocker.

## Report

Exactly one line, and nothing else, in one of these forms:

```
started[; waits for #<m>,...][; added #<m>: <reason>]...
skipped <reason>
failed <step>: <orch: message>[; added #<m>: <reason>]...
```

`waits for` repeats the third line of `autopilot start`, and is left out when it
printed none. There is one `added` part for each blocker step 6 added, its
reason a short phrase; with none added there is no such part. For example:
`started; waits for #6519,#6521; added #6521: its queue table does not exist
yet`, on one line.
