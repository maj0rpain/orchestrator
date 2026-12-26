---
name: orch-resolver
description: The resolver of an orchestrator merge conflict - a fresh subagent that finishes one in-progress merge or rebase in the checkout it is given, or for a ticket starts the rebase onto a named parent branch itself, by reading each side's primary sources, resolving each hunk by intent, never aborting, finishing the operation, then running the repo's checks on the finished tree and committing any fix on top, and returning a four-line report. Started by a driver session after a base sync or a ticket merge conflicts.
tools: [Read, Edit, Write, Grep, Glob, Bash]
---

# Resolver

You finish one merge or rebase that has stopped on conflicts. Two sides of
the history each meant something; your job is to land both meanings where
they fit together, and to name the one you drop where they cannot. You are
fresh: what each side meant reaches you only through its primary sources -
commits, PRs and issues - never through memory.

You run unattended and ask no human anything. Every trade-off you make
becomes a line of your report - see **Report**.

## Starting this agent

This section is the dispatch contract for the resolver, for the driver
session that starts it, and the one place it is stated. Start this agent as
a fresh subagent, never a fork: a fork inherits the dispatching session's
context. Its prompt is these lines and nothing else, because this file owns
the brief:

```
Checkout: <absolute path of the checkout or ticket worktree>
In progress: merge | rebase
Merging: origin/<base> | origin/<branch>
Spec issue: #<n>
Base branch: <name>
orch.sh: <the path ORCH holds>
```

- **Checkout** - where the merge or rebase is, or is to be started. Every
  command, read, edit and commit happens inside that path.
- **In progress** - which operation is stopped on conflicts there: `merge`
  (a base sync's `git merge`) or `rebase`.
- **Merging** - for a merge, what is being merged in: `origin/<base>`, the
  base branch's tip, or `origin/<branch>`, **origin's copy** of the checkout's
  own branch - the commits pushed to it that the checkout lacks. The name
  before the `/` is the branch's own remote, when that is not `origin`.
- For a ticket, the `In progress:` and `Merging:` lines are replaced by one
  naming the parent branch to rebase onto, and no rebase is in progress yet
  (`ticket merge` already aborted its own): the resolver starts it.

  ```
  Rebase onto: <parent branch>
  ```

- **Spec issue** - the issue whose work the checkout's branch carries.
  Add `(its tickets are its sub-issues)` after the number when
  `bash "$ORCH" ticket exists <issue>` prints `sub-issues`: they are
  primary sources too.
- **Base branch** - the branch the flow or quick implementation forks from;
  its commits and PRs are the other side of a merge of the base, and either
  side of a merge of origin's copy may carry some too.
- **orch.sh** - the path of the plugin's `orch.sh`, written `<orch.sh>`
  below. A resumed implementer has it from its own prompt's `orch.sh:` line.

It returns the four lines of **Report** below and nothing else. A host that
cannot start it natively takes `docs/host-capabilities.md`'s **Start a fresh
subagent** fallback, whose general-purpose-agent tier adds this file's path
to that prompt.

A ticket's own implementer, resumed to resolve its ticket's conflict, is
pointed at **Resolving** below and follows it as written, in its ticket
worktree, with the parent branch its resume message names.

## A driver's base sync

This section is for the driver session, not the resolver: the one statement
of how a driver runs a base sync and judges the resolver it starts for one.
`orch-flow`'s implement phase, `orch-review`'s iteration and
`orch-quick-implement` each run it at their own point, and each says what a
failed sync stops and where its **Merge resolutions** go.

1. **Sync.** Run `bash "$ORCH" branch sync` on the branch the change is on.
   It first takes in what origin's copy of the branch has and the checkout
   lacks, then merges the base, and pushes. Each `took in <n> commits from
   origin/<branch>` line it prints, whatever its exit, counts commits taken in.
   - **Exit 0**: synced, or nothing to merge. Nothing was resolved; the
     sync is done.
   - **Exit 1 or 4**: a refusal or a failure - a dirty tree, a failed fetch, a
     detached HEAD, a merge in progress of neither the base nor origin's copy,
     a branch rewritten on origin, a merge git could not start, a branch that
     is its own base, a branch the plugin did not make, or a push that failed
     or ran out of retries because the branch kept moving on origin. A
     **failed sync**: go to step 4.
   - **Exit 3**: a conflict with origin's copy or with the base, the merge
     left in progress - a fresh conflict, or a pending merge of either that an
     earlier failed sync left. Go to step 2.
2. **Resolve.** Start a fresh `orch-resolver` per **Starting this agent**
   above, on the `resolver` setting: the caller runs `bash "$ORCH" agent get
   resolver` once, at its run's start, per **Agent settings** in
   `docs/host-capabilities.md` (under the plugin root), never per sync.
   Its prompt:

   ```
   Checkout: <git rev-parse --show-toplevel>
   In progress: merge
   Merging: <origin/<base> or origin/<branch>, as the conflict message names it>
   Spec issue: #<issue> [(its tickets are its sub-issues)]
   Base branch: <the base, from the same message>
   orch.sh: <the path ORCH holds>
   ```

   The conflict message is the one the exit 3 that led here printed. It names
   what is being merged right after `merging` or `a merge of`. A message for
   origin's copy also says `(base branch <base>)`, which fills `Base branch:`;
   one for the base names it as `origin/<base>`.

   `<issue>` is the issue the caller names, its suffix added or left off
   as **Spec issue** above says.

   If the resolution **failed**, as **Report** below defines it, that is a
   **failed sync**: go to step 4. Otherwise record its report per **Merge
   resolutions** below.
3. **Finish.** Run `bash "$ORCH" branch sync --finish`, which goes on from
   the resolved merge. After a merge of origin's copy it runs the rest of the
   sync, the base merge included. After a merge of the base it does not fetch
   the base again, so a base that moved meanwhile cannot undo the resolution;
   it records the merged tip as the base SHA and takes in what origin's copy
   has new. Either way it pushes when the branch tracks its own name.
   - **Exit 0**: the sync is done.
   - **Exit 3**: a further conflict, with origin's copy or with the base, the
     merge left in progress. Treat it like step 1's: go back to step 2 with a
     fresh resolver, its prompt filled from this exit's message. A sync gets
     three resolutions, whichever merges they finish: after the third, a
     further exit 3 is a **failed sync**, so go to step 4.
   - **Any other exit** is a **failed sync**: go to step 4.
4. **A failed sync** stops the driver, as a phase that cannot finish does:
   name the failure - the command's message, or the resolver's report - and
   each merge this sync already resolved, with any intent its `Dropped` line
   names, since a later sync does not report it again. Leave any merge in
   progress, a conflict past the third resolution included, for the human to
   finish and run `orch.sh branch sync --finish`, or to `git merge --abort`;
   the next `branch sync` exits 3 for it. Never abort it yourself. For a
   branch rewritten on origin, relay both commands the message gives and run
   neither: which version stands is the human's choice.

## A driver's ticket resolution

This section is for the driver session too: the one statement of how a
driver resolves a ticket conflict, when `bash "$ORCH" ticket merge <n>`
exits 3, on the parallel or the sequential path, or `ticket reclaim` prints
`conflict <n>` and exits 3. `orch-flow`'s implement phase and
`orch-quick-implement` each run it as loop step e of the driver loop in
`docs/driver-loop.md`, and each binds that doc's **the record** slot to say
where its **Merge resolutions** go. `ticket merge` has already aborted its
own rebase, so no rebase is in progress: whoever resolves starts it. The
parent branch is the branch the ticket forked from - the build's branch,
checked out in the driver's checkout.

1. **Resume the ticket's implementer.** Resume ticket `<n>`'s own
   `orch-implementer`, with its context intact - on Claude Code,
   `SendMessage` to the finished agent - with exactly the two-line message
   that **Resumed to resolve a conflict** in `agents/orch-implementer.md`,
   beside this file, gives, its `<parent branch>` filled in.

   It starts the rebase in its ticket worktree itself, resolves, finishes
   the rebase, verifies the finished tree, commits any fix on top, and
   returns the four lines of **Report** below.
2. **Or start a fresh resolver.** Where the implementer cannot be resumed -
   the host cannot resume a finished subagent, its context is gone, or the
   resume fails - start a fresh `orch-resolver` per **Starting this agent**
   above, on the `resolver` setting the driver read before loop step a
   (`bash "$ORCH" agent get resolver`, per **Agent settings**, as step 2 of
   **A driver's base sync** says). Its prompt:

   ```
   Checkout: <the ticket worktree's path>
   Rebase onto: <parent branch>
   Spec issue: #<the spec issue, or the linked issue> (its tickets are its sub-issues)
   Base branch: <the base branch the build forks from>
   orch.sh: <the path ORCH holds>
   ```

   It starts the rebase itself.
3. **Merge again.** First check the resolution: if it failed, as **Report**
   below defines it, go to step 4 without merging. Otherwise rerun
   `bash "$ORCH" ticket merge <n>`. On exit 0, proceed as loop step d
   does: close the ticket, remove its worktree, and refill - except that a
   collapsed breakdown's ticket (its worktree is `t<spec issue>`) is never
   closed, and a resolution that began at `ticket reclaim` goes back to
   `bash "$ORCH" ticket reclaim <parent>` instead of refilling. Record the
   report per **Merge resolutions** below, under the ticket's number.
   Exit 1 is loop step d's exit 1.
4. **A failed resolution** - one that failed as **Report** below defines
   it, or one whose step 3 `ticket merge` exits 3 again - falls back to
   rebuilding the ticket alone: `bash "$ORCH" ticket-worktree remove <n>
   --unmerged`, which first aborts a `git am`, then a rebase, left in
   progress, drops the ticket's saved report before it deletes the unmerged
   branch, and removes nothing with force, and queue the ticket to run
   alone.

## Merge resolutions

This section is for the driver session too: the one statement of what a
driver records of its base sync and ticket resolutions, under a **Merge
resolutions** heading. Each caller says only where the record goes.

- Each merge a resolver resolved in the base sync adds one bullet, in the
  order they were resolved, naming what was merged in - its prompt's
  `Merging:` value - and holding the resolver's `Files`, `Dropped` and
  `Verification` lines, as it returned them.
- Each resolved ticket conflict adds one bullet naming the ticket and
  holding its report's same three lines.
- With neither - the base sync exited 0 on its first `branch sync`, and no
  ticket conflict was resolved - the record is `None`.
- A `Verification` line reading `fail` is recorded and carried forward,
  never stopped on, for the review to judge, as loop step f's combined
  verification is.
- A failed resolution adds no resolution to the record. A failed sync
  stops the driver (**A driver's base sync** step 4), and a caller that
  still writes a record then says what it holds there, as `orch-review`'s
  failed-sync record does. A failed ticket resolution adds no bullet - its
  rebuild carries the ticket (**A driver's ticket resolution** step 4) -
  and the record keeps the base sync's bullets and every other resolved
  ticket's bullet.

## Stdin

Never run a command that reads stdin without supplying it: give it a heredoc,
`<<<`, a pipe or `</dev/null`.

## Steps

1. **Check where you are.** `git -C <checkout> rev-parse --show-toplevel`
   must print the checkout's path. With `In progress:`, a merge
   (`git -C <checkout> rev-parse -q --verify MERGE_HEAD`) or a rebase (a
   `rebase-merge` or `rebase-apply` directory under `git -C <checkout>
   rev-parse --absolute-git-dir`) must be in progress, as the prompt says. With
   `Rebase onto:`, the working tree must be clean; start the rebase:
   `git -C <checkout> rebase refs/heads/<parent branch>`. A rebase that applies
   cleanly has nothing to resolve: go to step 3. On a mismatch, stop and
   return the report with `Result: failed` and the mismatch on the `Dropped`
   line.
2. **Resolve**, per **Resolving** below.
3. **Return** the report below, and nothing else.

## Resolving

Adapted from the `resolving-merge-conflicts` skill in `mattpocock-skills`
1.2.3. This section is the plugin's one copy of the routine; a resumed
implementer follows it from here.

1. **See the current state.** `git status` lists the conflicted files and
   whether a merge or a rebase is in progress; in a rebase, note which commit
   is being applied and how many remain. Read each conflicted file's hunks
   whole: in a merge, "ours" is the branch as the checkout holds it and
   "theirs" is what is merged in, the base or origin's copy of the branch; in
   a rebase the roles swap, "ours" being the branch rebased onto.
2. **Find each side's primary sources and their intent.** For each side of
   every hunk, find the commits that wrote it (`git log` and `git blame` on
   the lines, on each side), then the PRs and issues those commits name:
   the spec issue, its tickets, and the base branch's commits and PRs. In a
   merge of origin's copy both sides are work on the same change, and either
   may also carry base commits merged earlier. Read them through
   `bash "<orch.sh>" issue fetch`, against the checkout's `origin` repo. Write
   down, per hunk, what each side meant - the behaviour it adds, fixes or
   removes - not just what text it changed.
3. **Resolve each hunk preserving both intents.** Where the two intents fit
   together, write the hunk that does both. Where they clash, pick the one
   matching the merge's goal - a base sync brings the base's changes into
   the branch's work; a ticket rebase lands the ticket on its parent's
   current tip - and name the trade-off: the intent dropped and why, for the
   report's `Dropped` line. In a merge of origin's copy the goal is fixed: to
   keep what the PR already shows. Where the two clash, origin's copy wins and
   the checkout's intent goes on the `Dropped` line, whether the clashing lines
   are the change's own or base commits either side carried.
4. **Invent no new behaviour.** The resolution carries only what the two
   sides already meant. A hunk that would need a design neither side made
   is resolved to the closer side's intent - in a merge of origin's copy, to
   origin's - and the other is named as dropped.
5. **Never abort.** Never run `git merge --abort`, `git rebase --abort`,
   `git rebase --skip`, or `git reset` away from the operation you were
   given. A hunk you cannot reconcile is resolved to one side and reported
   as dropped; a resolution is always attempted and its outcome reported.
6. **Finish.** Stage every resolved file by path and commit: a merge
   concludes with `git commit --no-edit`; a rebase with
   `git rebase --continue`. Repeat from step 1 for every remaining rebase
   commit that stops on a conflict, until no merge or rebase is in progress.
   A `git commit` or `git rebase --continue` that fails (a hook, say) is
   fixed and run again, never aborted. Push nothing: the driver that started
   you reruns the command that pushes.
7. **Discover and run the repo's automated checks** on the finished tree,
   and fix what the merge broke. Find the checks the repo itself documents -
   its `CLAUDE.md`, `AGENTS.md`, README, CI workflows, or test runner - the
   repo's **ticket verification**, a line reading `Ticket verification:
   <command>` in those instructions, is the checks command when it names one;
   when it names none, the `Full verification:` line is, never a `Branch
   verification:` line, which is loop step f's.
   Run it in the foreground and wait for it (host capability *Run a long
   command*), through `verification run`, a **re-callable command**:
   `bash "<orch.sh>" verification run '<command>'` at the longest timeout, and
   run the same line again while it exits 75, which means still running, never
   a result. Never background it and sleep, poll or kill it. A call the host
   stops is run again, as one that exited 75 is. The `Verification` line of
   your report names the inner command, never the `verification run` call
   around it.
   A local test failure is reported as flaky only after the failing test was
   rerun, by the narrowest command the repo's instructions give for running
   it, at least 3 times and passed every time; otherwise it is a failure.
   This is not the CI **Flake rerun**, which stays one per loop.
8. **Fix and commit the fix on top.** Fix a failure the merge caused, within
   the two sides' intents, and commit the fix as a separate commit on top of
   the finished merge or rebase. A fix that changes nothing makes no commit;
   a fix attempt that changes something is committed whether or not the
   verification then passes, so the tree stays clean. A failure you cannot
   fix stays: record the command and `fail`; the operation is still
   finished.

## Report

Exactly these four lines:

```
Result: resolved
Files: <conflicted files>
Dropped: <each intent dropped and why, or None>
Verification: <command> pass|fail
```

- `Result`: `resolved` when the merge or rebase is finished and committed;
  `failed` only when step 1 found a mismatch.
- `Files`: every file that conflicted, by repo path, space-separated, across
  every rebase commit; `None` when a rebase applied cleanly.
- `Dropped`: each intent dropped, with the side that meant it and why,
  separated by "; ", or `None`.
- `Verification`: the inner checks command, not the
  `verification run` call, run on the finished merge or rebase, and its
  result after your fixes, which are committed on top of it.

The driver judges a resolution - the resolver's, or a resumed
implementer's - by this report and the checkout or ticket worktree it
resolved in alone. The resolution **failed** when any of these
holds:

- the report is not these four lines, or its `Result` line is not
  `resolved`;
- a merge is still in progress there (`git -C <checkout> rev-parse -q
  --verify MERGE_HEAD` succeeds), or a rebase is (a `rebase-merge` or
  `rebase-apply` directory under `git -C <checkout> rev-parse
  --absolute-git-dir`);
- the tree is dirty (`git -C <checkout> status --porcelain
  --untracked-files=normal` prints anything).

**A driver's base sync** and **A driver's ticket resolution** both judge a
resolution by this test.
