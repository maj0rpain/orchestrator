# Blockers between issues

A reference file of the `orch-interview` skill, read when an attended interview
looks for an order between issues, and when its closing writes the agreed
blockers. The unattended interview never reads it.

An issue can be marked on GitHub as blocked by another: autopilot starts nothing
on it while that **blocker** is open.

## Order against other issues

Once per interview, when the issue or change is understood and before the last
round, run `bash "$ORCH" issue titles`, which prints every open issue as
`<number><TAB><title>`. Open the few that look related, each with `bash "$ORCH"
issue fetch <n> <file>` into its own `mktemp` file, read with the Read tool. For
each, judge whether it should land before this plan, or should wait for it. If a
command fails, report its `orch:` message and go on without what it would have
shown.

- **What counts as a blocker.** The waiting side cannot be built correctly
  until the other has landed. Touching the same files is no reason: the normal
  sync with the base covers that.
- **Ask about each one.** Each order you find becomes a normal numbered question
  in the next round, with its recommendation: should #<a> wait for #<b>? It
  states the other issue's state, its phase label and whether it carries
  `orch:running`, read with `bash "$ORCH" issue labels <n>`. When you find none,
  ask nothing and say nothing.
- **Ask however the order came up.** An order between issues settled in any
  other way during the interview gets the same question. Never add a blocker
  without the user's yes to it.
- **A ticket never waits.** Autopilot starts work by the parent issue. So before
  asking, run `bash "$ORCH" ticket parent <n>` on the issue that would wait,
  this plan's own included when it has a number. When it prints a parent, the
  question names that parent as the issue that would wait, and the link is
  written on it. A ticket may be the blocker.

Record each agreed blocker in the plan's Decisions as `#<a> waits for #<b>` with
its reason, writing `this plan's issue` for an issue that has no number yet.
Write no link now.

## Writing the agreed blockers

Agreed blockers are written only once a route is picked, in both directions:
this plan's issue waiting for another, and another waiting for this one. When
the user declines every route, write none.

For each issue that waits, run `bash "$ORCH" issue block <n> --by <m>[,<m>...]`
as soon as both ends have a number:

- **Both have one at the pick**, as with an interviewed issue: right after the
  label move, or where it would have been, and before the route's skill.
- **The route publishes this plan's issue**: right after it is published. On the
  Blueprint route that is before the review-rounds question, on the Autopilot
  route before the plan is written and `autopilot start` runs, and on the quick
  implementation route in orch-quick-implement's step 1. On the orchestrator
  flow route the plan handoff's Decisions carry the blockers, and the spec phase
  writes them.

**Not held until then.** No link can be written before the issue has a number.
So when another issue, #<m>, is to wait for this plan's unpublished one, the
route question's text says that #<m> is not held back until this plan's issue is
published, which on the orchestrator flow route happens only in the spec phase.

**When an `issue block` fails**, report its `orch:` message, the links not
written and the `issue block` command that writes them. On the Autopilot route,
stop the route there and say that `autopilot start` has not run. On every other
route it is only a warning: write the remaining blockers and go on. Either way
undo nothing: the label move, the published issue and the links already written
stay.
