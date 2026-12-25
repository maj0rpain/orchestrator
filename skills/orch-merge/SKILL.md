---
name: orch-merge
description: Approve autopilot PRs for merging. Lists the candidates with their CI state from `orch.sh autopilot merge-candidates`, asks once which to approve, runs `orch.sh autopilot merge` on the picked ones and reports each result; the watcher does the merging. Use when the human runs /orchestrator:merge [<n>... | --all], or asks to approve or merge the PRs autopilot has finished.
---

# Orchestrator merge

Gives a **Merge approval** (see `GLOSSARY.md`) to the autopilot PRs the human
picks: the `orch:merge` label on the PR and a record of the commit it covers.
The watcher merges them later, so this skill needs no flow state, waits for
nothing and runs from any checkout of the repo.

What this skill never does:

- **No direct `gh`.** Every GitHub read and write goes through `orch.sh`.
- **No approval without the human's pick.** Nothing is written before step 2's
  answer, and only the PRs it picks are approved.
- **No merge.** The watcher merges; this skill neither merges a PR nor starts a
  watcher.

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

Steps here name capabilities (ask the user a question).
`docs/host-capabilities.md` under the plugin root maps each one to your host.

## 1. List

Run `bash "$ORCH" autopilot merge-candidates <the arguments, unchanged>`. The
arguments are issue or PR numbers, or `--all`; none means `--all`. It writes
nothing, and prints one tab-separated line per PR: the issue, the PR, a verdict
(`eligible`, `approved` or `skip <reason>`) and the CI state (`green`,
`pending`, `failing`, `none` or `unreachable`), with `-` for a field there is
nothing for. If it fails, relay its `orch:` message and stop.

Then run `bash "$ORCH" issue labels <issue>...` on the issues of the `eligible`
and `approved` lines, if there are any. For each that carries `needs-human`,
run `bash "$ORCH" issue comments <issue> <file>`, with a `mktemp` file outside
the repo, and open it with the Read tool. Its latest stop is the newest comment
whose body opens with `<!-- orch:failure` or `<!-- orch:refusal`. When the line
after that marker opens with `The sync was pushed, but its resolvers dropped
these intents:`, the issue is **stopped on dropped intents**: keep the list. If
either read fails, relay its `orch:` message and stop: the question could not
say what an approval accepts.

The **candidates** are:

- every `eligible` line;
- every `approved` line whose issue carries `needs-human`: approving it again
  removes that label, so the queue takes the PR up again.

Any other `approved` line is already in the queue and needs nothing. A PR named
twice, by its issue and by its own number, is one candidate.

With no candidates, ask nothing: say that no PR is waiting for approval, show
the already approved PRs and the skipped lines with their reasons, and stop.
When nothing was printed at all, say that no `orch:done` issue has an open PR.

## 2. Ask, once

Ask **one question** as a **turn-final reply**, per `docs/turn-final-reply.md`
under the plugin root: the list, then the question with its answer words
spelled out. The list holds:

- each candidate: its PR, its issue and its CI state. Beside a `failing` or
  `none` one, say that the watcher sets a PR aside when its checks fail or it
  has none;
- under each candidate stopped on dropped intents, the dropped intents, and
  that **approving this PR accepts them**;
- beside any other candidate whose issue carries `needs-human`, that approving
  it removes that label;
- the already approved PRs, then the skipped ones with their reasons. An issue
  skipped only for carrying `needs-human` was left out by `--all`:
  `/orchestrator:merge <n>` checks whether it can be approved.

The question is which of the candidates to approve for merging. The answers:

- `all` - every candidate listed, those stopped on dropped intents included,
  which the question says when there is one;
- the PR or issue numbers to approve, e.g. `#12 #15`;
- `none` - approve nothing.

On `none`, stop with nothing written. A number that is no candidate's is a
near-miss reply.

## 3. Approve

Run `bash "$ORCH" autopilot merge <PR>...` once, with the PR numbers of the
picked candidates. Never pass `--all`, not even for the answer `all`: it would
also approve a PR that became ready after the question.

It prints one line per PR, and exits 1 when any was refused or failed, the
others approved all the same. When it prints no such line, only an `orch:`
message, nothing was approved: relay the message and stop.

## 4. Report

Give each picked PR's outcome from its line: approved and at which commit,
already approved, refused or not approved with the reason, `needs-human`
removed or not, and dropped intents accepted. Leave no failure out. Retry
nothing: `/orchestrator:merge <n>` tries one again.

When at least one PR is approved, end with these two facts:

- **The watcher does the merging**, while it runs: approved PRs that merge
  cleanly go together, in a batch PR it opens, tests and merges by itself, and
  the others one at a time, each brought up to date with its base first.
  Nothing is merged before CI is green on the result, and a batch PR needs no
  approval.
- **Removing the `orch:merge` label from a PR withdraws its approval**, until
  it is merged. New commits pushed by someone else withdraw it too.
