# orchestrator

A Claude Code plugin that takes a change from plan to pull request: a planning
interview, a spec on a GitHub issue, tickets built test-first, and a bounded
review loop - each step in a fresh session, connected only by written handoffs.

## Why separate sessions

One long session that plans, specs, builds, and reviews carries every earlier
phase's context into the next. The reviewer already believes the
implementer's reasoning. Splitting the phases and passing only a written
handoff between them means each phase judges the work, not the story behind
it. Fresh context per phase also leaves room for the human-in-the-loop
exchanges that the spec review depends on, and that `orch-to-spec` depends on
when no planning close agreed the test seams.

## Requirements

- Claude Code, the Junie CLI, or the Antigravity CLI (see [Install](#install)).
- `gh`, `git` and `python3` 3.9 or newer, with `gh` signed in to the
  repo's GitHub. `orch.sh doctor` checks the rest, and runs on that
  `python3`: without one, it dies naming the install.
- Little per-repo setup, all optional but the triage labels: the five
  canonical triage label names (`needs-triage`, `needs-info`,
  `ready-for-agent`, `ready-for-human`, `wontfix`), or the names a
  `docs/agents/triage-labels.md` table maps them to, must exist on the repo.
  A `Standards:` declaration, `Ticket verification:`, `Branch verification:`
  and `Full verification:` lines, a `GLOSSARY.md` and a `docs/adr` directory
  are read when present.
  [docs/repo-setup.md](docs/repo-setup.md) lists each with its format and what
  happens when it is missing or unreadable. `/orchestrator:health` reports all
  of this at any time, including whether the verification commands are
  installed.

## Install

```
/plugin marketplace add maj0rpain/orchestrator
/plugin install orchestrator@orchestrator
```

The repo doubles as its own single-plugin marketplace, so there is no separate
marketplace repo. It installs at user scope, so it is available in every
project on that machine.

On the Junie CLI, see [docs/junie/README.md](docs/junie/README.md). On the
Antigravity CLI, see [docs/antigravity/README.md](docs/antigravity/README.md).

## Quick start

1. In your repo, run `/orchestrator:interview` and plan the change with it
   until you share an understanding.
2. It closes with one question: pick a flow, a quick implementation, a
   blueprint only, or (Claude Code only) the autopilot flow.
3. For a flow, run `/orchestrator:next` in a fresh session (`/clear`) for each
   phase - spec, implement, review - until the PR is ready. A quick
   implementation runs to its PR on its own; a blueprint stops once its spec
   and tickets are published.

## Running autopilot

The minimum steps for the [autopilot flow](docs/how-it-works.md#autopilot).
`orch.sh` is `scripts/orch.sh` under the plugin's install directory, e.g.
`~/.claude/plugins/cache/orchestrator/orchestrator/<version>/scripts/orch.sh`.

1. Set the permission mode its headless sessions run in, e.g.
   `git config orchestrator.autopilot.permission-mode acceptEdits`.
2. Start the watcher: `orch.sh autopilot watch`.
3. Pick "Autopilot flow" at the planning close.
4. Answer its questions on the issue, then remove the `needs-human` label.

An issue that GitHub shows as blocked by an open issue waits, and starts by
itself once its last blocker closes.

To run the watcher isolated from your machine instead, use the
[container](docs/how-it-works.md#the-container).

To watch every autopilot container on a machine from one read-only web page, on
your phone too, turn on the [dashboard](docs/how-it-works.md#dashboard).

Setup, scheduling, and the question format are in
[docs/how-it-works.md](docs/how-it-works.md#autopilot).

## Four routes

Every route starts from a planning session and is chosen by a human, never by
the model. The terms are defined in [GLOSSARY.md](GLOSSARY.md).

**Flow.** The full pipeline: four phases - plan, spec, implement, review -
each in a fresh session, handing off through files. The spec phase publishes
the spec issue and reviews it with you; the implement phase builds the ticket
breakdown test-first, one fresh subagent per ticket, and opens a draft PR; the
review phase runs a bounded review loop that ends with the PR ready, or on a
bounded stop that says why.

**Quick implementation.** The route with no phases: a linked issue -
possibly rewritten from the plan, unattended - an unattended spec review, its
ticket breakdown, the same test-first build, a review pass by the plugin's own
reviewer agents, and a PR - in one session.

**Autopilot flow.** The flow's phases without the `/clear` and
`/orchestrator:next` between them. A **watcher** (`orch.sh autopilot watch`)
starts each phase - spec, implement, review - as a headless `claude -p`
session in the issue's side checkout. The flow's phase lives in an `orch:`
**phase label** on its issue, and the human is reached only through an issue
comment that @mentions them and the `needs-human` label. It is Claude Code
only.

The closing question recommends your default route when you have set one, for
a repo or for yourself (`git config [--global] orchestrator.route <route>`;
see [How it works](docs/how-it-works.md#default-route)); you still pick.

**Blueprint.** The closing question's "Blueprint only" option: the spec issue
and its ticket breakdown are published, the spec review offered, and then it
stops. A flow or a quick implementation can pick it up later.

```mermaid
flowchart TD
    P[Planning interview] --> Q{Pick a route}
    Q -->|Flow| S[Spec] --> I[Implement] --> R[Review] --> PR1[PR ready]
    Q -->|Quick implementation| QI[Issue] --> QT[Tickets] --> QB[Test-first build] --> QR[Review pass] --> PR2[PR]
    Q -->|Autopilot| A[Watcher starts spec, implement, review headless] --> PR3[PR ready]
    Q -->|Blueprint only| B[Spec issue and tickets published] --> STOP[Stop]
```

Each flow phase runs in its own fresh session. The step-by-step detail is in
[docs/how-it-works.md](docs/how-it-works.md).

## Commands

| Command | What it does |
| --- | --- |
| `/orchestrator:interview` | Start a planning session that ends on the route question. |
| `/orchestrator:start [slug] [--issue N] [--side]` | Start a flow from an approved plan. |
| `/orchestrator:next` | Run the flow's next phase, in a fresh session. |
| `/orchestrator:flow-status` | Phase, issue, branch, PR, and the flow's health. |
| `/orchestrator:health` | Diagnose the machine, the repo, and the active flow. |
| `/orchestrator:redo` | Step back one phase and re-run it. |
| `/orchestrator:abort` | Archive the flow to `.orchestrator/archive/`. |
| `/orchestrator:finish` | Clean up finished side checkouts and flows. |
| `/orchestrator:quick-implement [<issue>] [--side]` | Start a quick implementation. |
| `/orchestrator:quick-autopilot <n>... \| --all \| --limit <k>` | Send issues to autopilot taking every recommended option, after one confirmation. Claude Code only. |
| `/orchestrator:to-spec [<issue>]` | Turn the conversation into a spec issue, outside a flow. |
| `/orchestrator:to-tickets <issue>` | Break an issue into tickets, outside a flow. |
| `/orchestrator:spec-review <issue> [--rounds <n>]` | Review a spec issue on demand. |
| `/orchestrator:review-pass <issue> [--no-smells]` | Run a review pass of the current branch on demand, showing smells and Zen of Python findings unless `--no-smells` is given. |
| `/orchestrator:sync` | Take in what `origin`'s copy of the current plugin-made branch has new, then merge the base branch into it. |
| `/orchestrator:release [--force]` | Open the release PR from the base branch into the default branch. |
| `/orchestrator:finding-triage [--all] [<issue> \| --pr <n>] \| --bundle` | Triage the review loop's filed findings, or bundle them. |
| `/orchestrator:questions` | Gather the pending autopilot questions, put them to you with a second recommendation, and post your replies. |
| `/orchestrator:merge [<n>... \| --all]` | List the autopilot PRs ready to merge with their CI state, ask once which to approve, and approve those; the watcher merges them. |
| `/orchestrator:audit-docs [<direction>]` | Audit the repo's documentation against its code and report where they disagree; picked findings go to the planning interview or are filed as issues. |
| `/orchestrator:audit-code [<direction>]` | Audit the repo's source code for latent bugs, inefficiencies and architecture worth deepening; picked findings go to the planning interview or are filed as issues. |
| `/orchestrator:audit-tests [<direction>]` | Audit the repo's test suite for refactors that cut its cost without testing less; picked candidates go to the planning interview or are filed as issues. |

The agents under `agents/` include `orch-doc-auditor`, `orch-code-auditor` and
`orch-test-auditor`, the read-only hunters of a docs audit, a code audit and a
test audit: each checks one area, the documentation against the code, the
source for bugs and waste, or the tests for cost.

Every command in full:
[docs/how-it-works.md](docs/how-it-works.md#commands-in-detail).

## Further reading

- [docs/how-it-works.md](docs/how-it-works.md) - the phases, every command in
  full, the base branch, hosts, and the hooks.
- [GLOSSARY.md](GLOSSARY.md) and [docs/adr/](docs/adr/) - the domain language
  and the decisions behind it.
- [docs/repo-setup.md](docs/repo-setup.md) - everything orch.sh reads from a
  repo, with each item's format.
- [docs/host-capabilities.md](docs/host-capabilities.md) - how each host
  provides each capability, and the fallbacks.
- [docs/junie/README.md](docs/junie/README.md) - running on the Junie CLI.
- [docs/antigravity/README.md](docs/antigravity/README.md) - running on the
  Antigravity CLI.
- [CONTRIBUTING.md](CONTRIBUTING.md) - layout, authoring rules, development,
  and reporting a bug.
- [CHANGELOG.md](CHANGELOG.md) - every release.

## License

MIT - see [LICENSE](LICENSE).
