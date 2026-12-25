---
name: orch-sync
description: Run a base sync on demand - bring the current plugin-made branch (a flow's orch/ branch, including a done flow's, or a quick/ branch) up to date with its base branch by taking in what origin's copy of the branch has new, then merging origin's tip of the base, inside or outside a flow. Starts a resolver on each conflict, corrects the PR body against the diff after a resolved conflict, records its Merge resolutions and the body corrections as one PR comment, and offers a review pass unless an active flow holds the branch. Use when a human runs /orchestrator:sync, or asks to catch a branch or PR up with its base.
---

# Orchestrator base sync, on demand

A **base sync** (see `GLOSSARY.md`) brings a branch up to date with its base
branch: it first takes in any commits origin's copy of the branch has and the
checkout lacks, then merges the remote base branch's tip into it, never
rebasing, and moves its base SHA to that tip. A flow runs one before its PR
opens and at the start of every review-loop iteration, and a quick
implementation before its review pass. This skill runs one when a
human asks - after the review loop marked the PR ready and the base moved
again, say. See
`docs/adr/0038-a-merge-conflict-is-resolved-not-rebuilt.md`.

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

Steps here name capabilities (start a fresh subagent, ask a multiple-choice
question, invoke a skill). `docs/host-capabilities.md` under the plugin root
maps each one to your host. Where your host's cell says **Fallback**, or
**Unverified** and the capability turns out missing, take the fallback it
documents and name it in your report to the human.

The sync acts on the branch checked out here, whatever it is. `orch.sh branch
sync` itself decides whether the plugin made it - the branch this checkout's
flow holds, or one whose git config records its base - and refuses any
other, the base branch included.

## 1. Sync

First read the `resolver` setting, once: `bash "$ORCH" agent get resolver`,
per **Agent settings** in `docs/host-capabilities.md`. Then follow **A
driver's base sync** in `agents/orch-resolver.md` (under the plugin root),
steps 1 to 4, on the current branch, starting each resolver on that setting. A
resolver's issue is the one the branch's name carries - the number after `orch/`
or `quick/` in `orch/<issue>-…` or `quick/<issue>-…`. On a branch whose name
carries no issue, it is the issue the human gives: ask for one and wait.

- **Exit 0 on the first `branch sync`** - a clean merge, or nothing to
  merge: tell the human which, with any `took in` line it printed, and stop.
  Nothing more happens: no PR body check, no comment, no review pass. No
  conflict was resolved, so the PR body stands as it is.
- **A failed sync** - a refusal, a failed resolution, a push that failed or
  ran out of retries, a conflict after the third resolution, or any other
  `branch sync --finish` exit but 0 and 3: relay the failure and stop, as that
  section's step 4 says, leaving any merge in progress for the human. Never
  abort it.
- **One or more conflicts resolved** - the last `branch sync --finish` exited
  0: the sync stands. Tell the human of any `took in` line printed on the way,
  and go to step 2.

## 2. Check the PR body and record the Merge resolutions

A resolved merge may have removed or rewritten code the PR body
describes, so correct the body before recording the merges. First learn
whether the branch has an open PR: run `bash "$ORCH" pr comments <file>`,
to a temporary file outside the repo (`mktemp`):

- **Exit 0**: there is an open PR. Run **Checking the PR body** in
  `agents/orch-fixer.md` (under the plugin root), unattended, against the
  base SHA `bash "$ORCH" branch base-sha` prints after the sync. Keep its
  outcome value for the comment.
- **Exit 1**: the branch has no open PR. Skip the check, write and post
  no comment, and put the **Merge resolutions** in your report to the
  human instead, saying the PR body check was skipped - there is no PR.
  Step 2 ends here.
- **Exit 2**: GitHub could not be read. The check does not run; its
  outcome is `Not updated - <reason>`, `<reason>` being the `orch.sh`
  message.

Never ask the human whether to correct the body: the check makes its
corrections and records them.

Then write one comment to a temporary file outside the repo (`mktemp`), to
**Comment shape** in `docs/pr-writing.md` (under the plugin root), which
owns its skeleton and style; this step adds only the comment's own parts.

- **Lead**: the base tip merged, each merge whose conflicts a resolver
  resolved, named by what it merged in (`origin/<branch>` or
  `origin/<base>`), and whether the body was corrected.
- **Summary and Evidence**: the commits are the merges whose conflicts a
  resolver resolved, one or more, the only merges this step is reached for.
  **Summary** says what each resolution changed. **Evidence** is only each
  resolver's `Verification` line: its command, then `pass` or `fail`.
- **Two headings**, in order:
  - `## Merge resolutions` - the sync's **Merge resolutions**, one bullet
    per resolved merge, per **Merge resolutions** in
    `agents/orch-resolver.md` (under the plugin root);
  - `## PR body` - the check's outcome value.

Post it with `bash "$ORCH" pr comment <file>`:

- **Exit 0**: posted. Tell the human the PR number it printed, and the PR
  body lines the check corrected, if any.
- **Exit 1**: the PR closed since the probe. Put the **Merge resolutions**
  and the **PR body** outcome in your report to the human instead.
- **Any other exit**: report the failure with its message, and the **Merge
  resolutions** and the **PR body** outcome with it, since the corrections
  may already have reached GitHub. The sync still stands: it is merged,
  recorded and pushed, and nothing is undone.

A resolver `Verification` line reading `fail` is reported too, never acted on
here: a review pass judges it.

## 3. Offer a review pass

Only after a conflict was resolved. Read `bash "$ORCH" state get phase` and
`bash "$ORCH" state get branch`. When both succeed, the phase is not `done`,
and the branch is the current branch, this checkout's active flow holds it:
offer no review pass, since a branch an active flow holds belongs to that
flow (ADR-0029). Tell the human that the flow's next review-loop iteration
syncs and reviews the merged code.

Otherwise - no flow here, a `done` flow, or a flow holding another branch -
ask the human, as a multiple-choice question, whether to run a review pass
against step 1's issue - the one the branch's name carries, or the one the
human gave: run it now, or not. On a yes, invoke the `orch-review-pass`
skill and follow its **Standalone review pass** section with that issue -
one pass, never a review loop. On a no, stop.

## Autopilot branch

Taken when `bash "$ORCH" autopilot active` exits 0: a watcher started this
session on a **sync request** (see `GLOSSARY.md`), headless, in the done flow's
side checkout. The watcher files none for a conflict while the base branch's CI
is failing, except on the PR that repairs that base; a request a human added
runs all the same. When the watcher filed the request after a sync of its own,
of an approved PR in its turn or a **recovery sync**, hit the conflict, that
checkout already holds the conflicting merge in progress, and step 1's `branch
sync` exits 3 for it. When it filed it because an approved PR conflicts with its
base, no merge is in progress yet, and step 1's `branch sync` starts it.
Wait for no CI: end after the push, and the watcher follows up on the PR's CI
after the session, syncing the PR again or stopping for the human when it
fails. No human reads the session, so ask no question and run no review pass:
step 3 never runs. The issue is the one the branch's name carries, and the
session ends in exactly one of three transitions, each an `orch.sh autopilot`
call:

- **Sync finish** - `bash "$ORCH" autopilot sync-finish`: moves the approval
  record of an approved PR, as below, then removes `orch:sync` and releases the
  claim. `orch:done` stays and no phase is recorded.
- **Dropped-intent stop** - `bash "$ORCH" autopilot sync-dropped <file>`:
  after the push, moves the approval record, as below, removes `orch:sync`,
  adds `needs-human`, posts a stop comment and releases the claim. `<file>`
  (a `mktemp` file outside the repo) lists each intent the sync's resolvers
  dropped, naming the merge it was dropped in, with a link to the Merge
  resolutions comment. It asks nothing:
  removing `needs-human` accepts the drops (restore a rejected one on the
  branch first). On a PR approved for merging, that also lets the watcher merge
  it, and the comment says so. On any other PR nothing is merged: with
  `auto-sync` on, the watcher files a new sync request by itself once the PR
  conflicts with its base and the base's CI is not failing (the PR that repairs
  that base does not wait for its CI), or `orch.sh autopilot sync <issue>` syncs
  now; with it off, that command syncs again. The command writes the comment
  that fits.
- **Failure stop** - `bash "$ORCH" autopilot sync-fail "<reason>"`: adds
  `needs-human` with a stop comment naming the reason and **keeps**
  `orch:sync`, so `orch.sh autopilot resume` retries the sync. A retried
  sync request that finds the previous attempt's merge still in progress, of
  the base or of origin's copy of the branch, resumes it through a fresh
  resolver: step 1's `branch sync` exits 3 for it.

A **merge approval** (see `GLOSSARY.md`) covers one commit, which its approval
record on the PR names. Sync finish and the Dropped-intent stop move that record
to the tip this sync pushed, before they release the claim, so the approval
stands. They leave it alone when the sync took in commits the approval does not
cover; the watcher then withdraws the approval. An `orch:` warning that the
record could not be moved needs nothing from you: the transition still lands
when its exit is 0, and the approval is withdrawn. The Failure stop never moves
the record, so an approval is also withdrawn when a sync that had pushed ends
there. Never edit the record or `orch:merge` yourself.

Run step 1 as written. Then:

- **Exit 0 on the first `branch sync`** - a clean merge, or nothing to merge
  (`branch sync` pushes a clean merge itself when the branch tracks its own
  name): run **Sync finish**, with no PR body check and no comment.
- **`branch sync --finish` exits 3** - a further conflict, not a failure yet:
  step 1 starts a fresh resolver for it, up to three resolutions in the sync.
- **A failed sync** - the first `branch sync` exited 1 or 4 (a refused branch, a
  failed fetch, a dirty tree, a merge in progress of neither the base nor
  origin's copy, a branch rewritten on origin, a failed push), a resolver gave
  up, a conflict followed the third resolution, or `branch sync --finish`
  exited anything but 0 or 3. A push that ran out of retries, because the
  branch kept moving on origin, is one from either command. Run the **Failure
  stop** with that failure as its reason, both commands of a rewritten branch's
  message included, and in it any intent a resolver already dropped in this
  sync: the retry does not report it again. Leave any merge in progress; never
  abort it.
- **One or more conflicts resolved** - run step 2 unattended (a missing PR
  skips the check and the comment). Then, when any resolver's report lists
  dropped intents, run the **Dropped-intent stop**; otherwise **Sync finish**. A
  resolver `Verification` line reading `fail` is not a failure: it is
  reported in the Merge resolutions comment, as step 2 says, and the sync
  ends as it otherwise would.
