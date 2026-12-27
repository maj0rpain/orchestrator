---
name: orch-handoff
description: Write an orchestrator handoff file into .orchestrator/handoff/ so the next phase can start with fresh context, and amend the plan handoff's Rejected alternatives after a human reverses one. Used by the orch-flow skill at a phase boundary, and for the amendment by the orch-review skill's reply handling and the orch-spec-review skill's spec phase.
---

# Orchestrator handoff

Write the handoff for the phase that is ending. The upstream
`mattpocock-skills:handoff` writes to the OS temp directory and cannot be
model-invoked; this one writes into the repo's git-excluded
`.orchestrator/handoff/` and can.

`orch.sh` resolves as:

```
ORCH="${CLAUDE_PLUGIN_ROOT}/scripts/orch.sh"
```

If `CLAUDE_PLUGIN_ROOT` is unset and the host gave this skill's directory,
`ORCH` is `scripts/orch.sh` two directories above this skill's own directory
(the plugin root). Otherwise run `ls
"$HOME"/.junie/extensions/*/orchestrator/scripts/orch.sh` (the Junie CLI
install). If it prints one path, `ORCH` is that path. If it prints more than
one, stop and show the human the paths.

If `orch.sh` is at none of these paths, this is a skills-only install: stop, and
tell the human `orch.sh` is missing and to install the full orchestrator
plugin (`/plugin install orchestrator@orchestrator` on Claude Code,
`agy plugin install <clone-dir>` on Antigravity, or `maj0rpain/orchestrator` as
a Junie extension, which is unverified).

Get the path from `bash "$ORCH" handoff path <phase>`. Validate with
`bash "$ORCH" handoff validate <path>` and fix anything it flags before
returning.

## In an autopilot flow

When `bash "$ORCH" autopilot active` exits 0, the handoff is one issue comment,
its only copy, and no file is written into `.orchestrator/handoff/`. Write the
handoff to a scratch file (`mktemp`, named for its handoff, e.g.
`.../01-plan.md`), validate it with `bash "$ORCH" handoff validate <file>`, and
post it with `bash "$ORCH" handoff post <name> <file>`, `<name>` being
`01-plan`, `02-spec` or `03-implement`. `handoff post` validates again and posts
nothing when the file is invalid. The `01-plan.md` template gains an `##
Autopilot` block (below) that `handoff validate` requires in autopilot;
interactive plans omit it. The rest of this skill - what belongs in a handoff,
the templates - applies unchanged.

The `## Autopilot` block, written at the end of `01-plan.md`:

```markdown
## Autopilot

Rounds: <n>
Budget: <n>
```

Both lines are whole numbers of 1 or more: the spec review's round count and
the review loop's iteration budget.

## Amending Rejected alternatives

A human's decision can bring back, in whole or in part, an entry in the plan
handoff's **Rejected alternatives**. The entry then stops being authority: the
review loop demotes findings that propose a rejected alternative, and would
demote a reviewer for proposing what the human just ruled for. Amend it.

- **Shape.** Keep the entry, never delete it. Append a note: reversed by the
  ruling on spec question #<n> (or, in the spec review, reversed in the spec
  review), then what now holds and why. A spec question that was not filed is
  cited by its `<file>:<line>` instead of a number. When only part of the entry
  is reversed, the note names only that part, so the rest of the rejection
  keeps its authority.
- **Interactive flow.** Edit the plan handoff file in place.
- **Autopilot flow.** The plan handoff is the `01-plan` comment, and the edit
  is made on a fetched copy: the scratch file `handoff path` fetched, or, where
  nothing has fetched it, `bash "$ORCH" handoff fetch 01-plan <file>` into a
  `mktemp` file outside the repo. Re-post the edited copy with `bash "$ORCH"
  handoff post 01-plan <file>`, or the edit is lost on the next fetch.
- **Idempotent.** An entry that already carries the note for that spec question
  is left as is, and nothing is re-posted when nothing changed, so a re-run
  after a crash finishes the amendment once.
- **Only on a human's decision.** Amend only because a human ruled, with the
  change in view. A session never edits **Rejected alternatives** for its own
  reasons.

## What belongs in one

The reader is a fresh agent with no memory of this session.

- **Reference, do not copy.** The spec, the PR, the diff, and the ADRs already
  exist. Link them by number, URL, or path. Duplicated content goes stale in a
  way linked content does not.
- **Write what exists nowhere else.** Reasoning, rejected options, and the
  reasons behind a judgement call live only in the conversation that just
  happened.
- **Redact.** No keys, tokens, or personal data.
- Every required section must have content. "None" is a valid answer; blank is
  not, because a blank section reads as "not yet considered". Each required
  section appears exactly once, since validation refuses a repeated heading: to
  add to a section, edit the one that is there.
- **Record every host fallback.** Each template ends in **Host fallbacks**: one
  line per capability this phase ran through its documented fallback in the
  host capabilities reference (`docs/host-capabilities.md` under the plugin
  root), naming the capability, the fallback taken, and the step. A phase that
  used none writes `None (<host>).`, naming the host, so the reader can tell a
  full-capability run from an unchecked one.

## Templates

### `01-plan.md` (plan -> spec)

The only handoff whose content exists nowhere else, so it is the one worth
writing carefully.

```markdown
# Handoff: <slug>

## Decisions
<what was settled, and the shape of the thing being built. A glossary or ADR
change (`GLOSSARY.md`, `GLOSSARY-MAP.md`, `docs/adr/`) goes here as verbatim
replacement text, naming the file and the entry it replaces or joins -
planning never edits those files in place, so this is the only record of the
wording until the spec carries it. The agreed test seams go here too, as the
one line the planning close's route question named, so the spec phase does
not ask them again. So do the agreed blockers, one line each with its reason:
`#<a> waits for #<b>`, with `this plan's issue` for an issue not yet published,
whose links the spec phase writes once it has a number.>

## Rejected alternatives
<what was considered and ruled out, each with the reason it lost. Without this
the spec writer re-proposes what the user already killed, and nobody notices
until review.>

## Constraints
<hard limits: compatibility, dependencies, deadlines, things that must not change>

## Open assumptions
<what was assumed rather than confirmed, and what would break if it is wrong>

## Suggested skills
<skills the spec phase should call>

## Host fallbacks
<per **Record every host fallback** above>
```

### `02-spec.md` (spec -> implement)

```markdown
# Handoff: <slug>

## Spec issue
<URL and number. The spec itself lives there - do not restate it.>

## Suggested skills
<usually tdd, plus whatever the spec's Testing Decisions imply>

## Host fallbacks
<per **Record every host fallback** above>
```

### `03-implement.md` (implement -> review)

```markdown
# Handoff: <slug>

## PR
<URL and number. Draft. `pr open` writes the issue line itself, `Closes
#<issue>` into the default branch and `Refs #<issue>` into any other base
(ADR-0015) - the body file passed to it should not add a closing keyword of
its own.>

## Spec issue
<URL and number - the Spec axis diffs against it>

## Base SHA
<from state.json, read after the implement phase's base sync: its value at
the end of implement. The review loop reads its own from state each
iteration, since every base sync moves it>

## Deviations
<where the implementation knowingly departed from the spec, and why. "None" if
it did not. This is how review tells an agreed change from scope creep.>

## Verification
<first line: the exact command that proves the change works, as you just ran
it, and nothing else. The review loop runs this line every iteration and
treats a failure as blocking. Then, on its own line, the result: `pass` or
`fail`, naming no ticket - it is the combined verification, run once over the
whole branch after the frontier was exhausted, and belongs to no ticket. The
command is the one loop step f ran: the repo's branch verification when its
instructions name one, else its full verification, never a ticket
verification, so the review loop's verification command, and the fixer's
`Verification command:` line, are the branch verification in such a repo. You
have the tests fresh; review would be guessing.>

## Unmet criteria
<the acceptance criteria the ticket subagents reported unmet on their `Criteria`
lines, and the source files they listed there as `untested:`, one bullet per
ticket, or "None". Not covered by ADR-0002: the review loop's Spec axis judges
each as an ordinary finding.>

## Merge resolutions
<what the implement phase's base sync and ticket resolutions resolved, per
**Merge resolutions** in `agents/orch-resolver.md` (under the plugin root).
Not required by `handoff validate`, so a handoff written before this section
existed still validates.>

## Host fallbacks
<per **Record every host fallback** above>
```
