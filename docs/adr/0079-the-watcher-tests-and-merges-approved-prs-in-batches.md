# The watcher tests and merges approved PRs in batches

Amends ADR-0078, which merged approved PRs one at a time and rejected testing
several together: a failure had to be traced to one of them, and CI ran only on
PRs and on the base.

On 2026-12-25 the maintainer approved 24 PRs within half an hour. One at a time
they needed close to three hours. 16 of them, combined by hand in one PR, were
tested once and merged within minutes.

Decision: the watcher combines the approved PRs of a base branch that merge
cleanly, 20 at most by default, opens a temporary batch PR for them, and merges
it once its CI is green. The approval stays on each PR, and the batch PR needs
none. A batch that fails, and fails again where its CI can be rerun, is split in
halves until the PR at fault is found and set aside. PRs with conflicts are left
out and resolved beside the queue. What ADR-0078 says of approvals and of
merging only the tested commit holds for each PR in a batch.

Trade-offs accepted: a PR is no longer tested alone on the newest base, only
together with the others of its batch, so one that needs another of the same
batch goes unnoticed; a failing PR costs several more CI runs; and a repo whose
checks or protection reject a batch PR has to go one at a time.

## Considered Options

- **Only make each turn faster.** Rejected as the whole answer: CI still runs
  once per PR.
- **Merge without testing again when no files overlap.** Rejected: two PRs that
  were each green broke `main` together on 2026-12-24.
- **Test several combinations at the same time, each on top of the last.**
  Rejected: it needs one CI run per PR all the same, and a failure throws away
  every run after it.
- **Run CI on a pushed branch with no PR.** Rejected: every repo's workflow
  would have to be changed first.
- **Merge the PRs one by one after the batch is green.** Rejected: the base
  would pass through states nobody tested, with a release for each here.
