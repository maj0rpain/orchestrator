# A release PR closes only what merged into the base since the last release

Amends ADR-0015: the `Closes` list is built from the PRs merged into the base
branch since the last release PR was opened, not from every PR ever merged
into it.

`orch.sh pr release` built its `Closes #N` lines from the bodies of every PR
ever merged into the base branch, keeping each reference to a still-open
issue (ADR-0015). Nothing bounded that list at the last release, so a
reference outlived the release that acted on it. An issue a release closed
and a human then reopened for a regression got a `Closes` line in the next
release PR, though nothing merged since addressed it. An issue a human kept
open past a release, such as an epic a PR referred to for part of its work,
got one in every later release PR. And the refusal for nothing to close
passed with no new work on the base branch.

We decided that the list is built from the PRs merged into the base branch
since the last release: at or after the time the newest merged release PR was
opened. That PR is the newest-opened merged PR from the base branch into the
default branch, however it was opened, fork PRs left out; one closed without
merging never counts. With no such PR, every PR merged into the base branch
counts, as before. The rest of ADR-0015 stands: `Refs`, `Closes`, `Fixes` or
`Resolves` anywhere in a body, hand-opened PRs included, one line per
still-open issue.

The bound is the release PR's opening, not its merge, because its `Closes`
lines are written when it is opened. A PR merged into the base branch while
the release PR is open is carried by it and is on no line of it, so a bound at
the merge would drop that PR's issue from every later release.

## Considered Options

- Keep reading every merged body, and drop an issue that was closed after its
  referring PR merged and reopened since. Rejected: it costs a timeline read
  per referenced issue, and it does nothing for an issue kept open on purpose,
  which was never closed.
- Keep reading every merged body, and print beside each `Closes` line the PR
  that referred to the issue, for the caller to strike. Rejected: it hands
  back to a human, on every release, the list ADR-0015 took from them.
- Bound the list at the last release PR's merge. Rejected for the PR merged
  while the release PR is open, above.
- A flag that reads every merged PR again. Rejected: it brings the defect
  back on demand, for a case a human settles by closing one issue.

## Consequences

An issue an earlier release left open gets no `Closes` line in a later
release PR unless a PR merged into the base branch since refers to it: its
line was struck from the release PR, the issue was reopened, or the release
PR was opened by hand without the lines. A human closes such an issue by
hand, or the PR that finishes its work refers to it. A PR that merges into
the base branch in the moment between `pr release` reading the bodies and
opening the release PR is on neither release's list, and its issue is closed
by hand too. The refusal for nothing to close names the release PR that
bounded the list. The first release after a `Refs` line still closes its
issue, as ADR-0015 says. `pr release` reads the PRs merged since the last
release, not up to the issue-list limit of merged PRs on every run.
