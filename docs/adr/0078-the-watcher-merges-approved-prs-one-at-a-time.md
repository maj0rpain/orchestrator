# The watcher merges approved PRs one at a time

Amended by #6522: while the base is failing, the queue still takes the approved
PR of the issue filed for that breakage.

Amended by ADR-0079: approved PRs that merge cleanly are tested and merged
together, in a batch.

Amends ADR-0038: a conflict the merge queue's sync resolves after the approval
is merged with no review when the resolver dropped nothing and CI is green. A
dropped intent still stops for the human. ADR-0038 gains a line pointing here.

Until now the plugin never merged a PR: a human did, on whatever CI result the
PR last had. On 2026-12-24 two PRs that were each green broke `main` together,
one of them merged on a result more than four hours old.

Decision: the watcher merges an autopilot flow's PR once a human with write
access has approved it with the `orch:merge` label on the PR. It takes the
approved PRs one at a time per base branch, brings each up to date with its
base, waits for CI on that exact commit and merges only that commit. The human
still decides what is merged; the watcher decides only when. An approval covers
the PR's head when it is recorded on the PR, by the approval command at once or
by the first watcher tick that can, plus the watcher's own syncs; any other new
commit withdraws it. A failing PR is set aside and the queue goes on; a failing
base holds the queue.

Trade-offs accepted: a merge takes minutes instead of seconds, since no two PRs
are tested at the same time; and a push between a label added by hand and the
tick that records it is approved unseen, a gap the approval command does not
have.

## Considered Options

- **GitHub's merge queue.** Rejected: it is not offered for a repo owned by a
  user account, and it would not settle conflicts.
- **Require branches to be up to date before merging.** Rejected: every merge
  makes every other open PR stale, and required checks can block an Action that
  pushes to the base, as this repo's version bump does.
- **A session that works through the list.** Rejected: it must stay open while
  CI runs, and a crash leaves the run half done.
- **Test several PRs together.** Rejected: a failure then has to be traced to
  one of them, and CI here runs only on PRs and on `main`.
- **The label on the issue, with the other autopilot labels.** Rejected: the
  approval is of the PR's code, given where that code is read.
- **Merge on green even after new commits.** Rejected: the approval would cover
  code its giver never saw.
