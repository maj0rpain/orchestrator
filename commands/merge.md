---
description: Approve autopilot PRs for merging - list the ones ready to merge with their CI state, ask once which to approve, and approve those with the orch:merge label. The watcher then tests and merges those that merge cleanly together, in a batch PR, and the others one at a time.
argument-hint: "[<n>... | --all]"
---

Call the Skill tool with `orchestrator:orch-merge` and follow it. The user's
arguments, passed through unchanged, are: `$ARGUMENTS`
