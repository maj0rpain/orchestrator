# How it works

The detail behind [README.md](../README.md): what each phase does, every
command in full, the base branch, hosts, and the hooks that start a planning
session. Terms in bold are defined in [GLOSSARY.md](../GLOSSARY.md).

## The routes, step by step

A planning session - `orch-interview`, or one of the
[`mattpocock-skills`](https://github.com/mattpocock/skills) grilling entry
points - ends, once a shared understanding is reached, on one question
(`AskUserQuestion` on Claude Code, `ask_user` on Junie, `ask_question` on
Antigravity): flow, quick implementation, or blueprint only.

- **Flow.** `/orchestrator:start` writes `01-plan.md`; then `/clear`.
  - The spec session: `orch-to-spec` publishes the issue (or, for one
    adopted at init, rewrites it from the plan when the plan changed it), the
    spec review runs, and `orch-to-tickets` publishes
    the tickets; it writes `02-spec.md`. Then `/clear`.
  - The implement session: branch `orch/<issue>-<slug>`, one subagent per
    ticket, `ticket next`/`close`, a draft PR; it writes `03-implement.md`.
    Then `/clear`.
  - The review session: the bounded review loop - triage, fix, verify, CI -
    ending ready, or on a bounded stop. After a bounded stop, `/clear` and a
    fresh review session may run again.
- **Quick implementation** (`orchestrator:orch-quick-implement`): an issue,
  possibly rewritten from the plan unattended, an unattended spec review,
  `orch-to-tickets` publishing tickets, branch `quick/<issue>-<slug>`, one
  subagent per ticket building test-first, a review pass, and a PR.
- **Blueprint only**: `orch-to-spec` publishes the issue, a spec review is
  offered, `orch-to-tickets` publishes the tickets, and it stops.

A quick implementation is for work that does not need the pipeline - see
GLOSSARY.md's **Quick implementation** entry. It skips all four phases: no
handoff, no `.orchestrator/state.json`, just a linked issue - possibly rewritten
by `orch-to-spec`'s **Unattended rewrite** - `orch-to-tickets`
publishing that issue's ticket breakdown, the same
one-`orch-implementer`-per-ticket driver loop the implement phase uses,
building its frontier in parallel (ending in `pr publish` instead of a draft
`pr open`), a review pass by the plugin's own reviewer agents, and a PR. A
human can run another review pass of the same branch on demand, with
`/orchestrator:review-pass <issue>` - see GLOSSARY.md's **Review pass** entry.

The plugin carries everything it runs: `orch-to-spec` writes the spec,
`orch-to-tickets` breaks it into tickets, each ticket subagent builds its
ticket test-first, and the plugin owns the state, the handoffs, the branch,
the PR, and the reviewer agents that both the review loop and a review pass
start. If you have `mattpocock-skills` installed, its `grilling`, `grill-me`,
`grill-with-docs`, and `wayfinder` also start a planning session.

Handoffs live in `.orchestrator/handoff/`. It and `.scratch/`, where planning
drafts land, are ignored via `.git/info/exclude` so running the flow never
dirties a repo's working tree.

## The phases

All four phases run.

### Spec

The spec phase works against the flow's issue, however it arrived -
published by `orch-to-spec` in this phase, or already adopted at init,
carrying the required `ready-for-agent` triage label. For an adopted issue,
the phase first decides whether to rewrite its body from the plan, by
`orch-to-spec`'s rewrite mode, or review it as it stands - a rewrite when the
plan changed the issue's scope or substance, as it stands for a blueprint the
plan did not change or a body that already reflects the plan - and prints its
decision. After a `redo spec`, whose `pre-redo-spec-*` handoff folder it finds,
it skips the decision: the body then carries reviewed edits newer than the plan.
Either way, the review first proposes folding into the issue body whatever the
issue's comments say that the body does not. Round 1 also brings the spec up to
date with the issue's closed blockers (`orch.sh issue blockers`): the session
reads each blocker's issue and the changes of its merged PRs, compares them with
the spec, and proposes the edits that follow - names and interfaces as they were
really built, work already done, assumptions that no longer hold - each recorded
against its blocker in the round's changelog. Whether something exists is judged
from the code on the flow's base. The body of a blocker that is not a trusted
issue, or is in another repository, is not read; a blocker read that fails stops
the review. An autopilot flow applies these edits as recommended, and asks only
when the spec relied on something that was never built, or when an edit would
reverse a planning decision or alter the scope. Only a redo back to `spec` runs
the update again. The review then reads the issue, body and comments, through
four independent lenses - Fidelity to the plan, Consistency with itself and the
glossary, Testability at the agreed seams, Implementability from the spec
alone - each a read-only agent (`orch-lens-fidelity`, `orch-lens-consistency`,
`orch-lens-testability`, `orch-lens-implementability`), and puts every finding
to the human as one batch of proposed edits; the edits they accept rewrite the
issue body, and the disposition is recorded on the issue. When the issue already
has a ticket breakdown and the accepted edits touch an open ticket,
the review then asks a ticket question: edit the tickets the change touches,
or retire the breakdown so the issue is broken down again.

### Implement

The implement phase works the spec issue's published ticket breakdown by its
**frontier**: `ticket next` names the ready tickets, and up to the clone's
parallel cap of them are built at once (ADR-0036). Each ready ticket goes to a
fresh `orch-implementer` agent, started in the background, carrying only its
number, the `orch.sh` path and the path of its **ticket worktree**: `orch.sh
ticket-worktree add` forks a ticket branch from the flow's branch tip and
checks it out under `.orchestrator/worktrees/`. The agent builds that one
ticket test-first from its own adapted copy of `tdd`'s rules, on its ticket
branch, commits its own work, and checks its commits against the ticket's
acceptance criteria, and that a test exercises every source file they
changed. Before its first edit it runs the ticket verification once; when
that run cannot start (a missing tool, a command not found or not
executable) it builds, commits, installs and fetches nothing and returns its
report with a `Deviation` line opening `verification cannot start:` and the
missing command. The driver neither saves, merges nor closes that ticket,
leaves its worktree for the next entry check, stops refilling, processes the
tickets in flight as normal, and then stops, naming every missing command.
A verification that starts and merely fails does not stop it.
It cannot start sub-agents or ask the human anything: a call it
cannot make alone comes back as a deviation in its report, a criterion it
could not meet as unmet, and a source file it could not cover as untested.
When a report other than a stop report is in hand, the driving session lands
the ticket branch on the flow's branch with `orch.sh ticket merge` (a rebase
and a fast-forward), closes the ticket, removes its worktree, and refills the
free slots from the re-queried frontier. A ticket whose merge conflicts is
resolved, not rebuilt:
the driver resumes the ticket's own implementer to rebase and resolve it in
its worktree (or starts a fresh `orch-resolver` there), and only if that
resolution fails is the ticket redone alone once nothing else is in flight.
When none remain, it runs the branch verification once on the combined branch
(the full verification where the repo names none), runs a base sync to bring
the flow's branch up to date with its base, and opens the one draft PR for the
whole flow.

A collapsed breakdown, a cap of 1, or a host that cannot start a background
subagent builds one ticket at a time, each in its own ticket worktree
(ADR-0055); a collapsed breakdown's ticket builds in `t<spec issue>`, merged
and never closed. The driver saves each returned report but a stop report.
Leftover ticket worktrees and ticket branches from an interrupted run are
reclaimed by `orch.sh ticket reclaim` at the next implement phase (ADR-0054);
`doctor --flow` still reports the worktrees.

#### Parallel cap

| Command | What it does |
| --- | --- |
| `orch.sh parallel show` | Print the parallel cap: the git config key `orchestrator.parallel`, local or global, when set, 3 otherwise. 1 means one ticket at a time. Set it with `git config orchestrator.parallel <n>`: shared by every worktree, never committed. In the autopilot container it is set from `ORCH_PARALLEL`, globally. A git config git cannot read is refused with `cannot read git config`, never read as unset. |

### Review

The review phase is a bounded loop: a budget of iterations, chosen at
the start by the human (suggested from the size of the change, or for a
further loop from what the loop before it left) or, in an autopilot flow,
taken from the plan for the first loop and sized by the driver for a further
one; a fresh review from the base SHA every one of them by the plugin's own
two reviewer agents (standards and spec); a
blocking/major/nit rubric applied on top of their reports; and every blocking
finding fixed along with the majors and mechanical nits that need no
decision - one fix commit per iteration that fixed anything. The driving
session only triages and decides: a fresh fixer agent makes each fix commit,
and a fresh closer agent files what is left and comments on the PR. The loop
never polishes its own fixes, and its final iteration fixes only what is
blocking. The loop runs its whole budget; when it ends, every major and nit
it left becomes a GitHub issue labelled `review:major` or `review:nit` (a
severity the loop assigned), the repo's `needs-triage` (a label meaning a
human hasn't looked at it yet), and a category - `bug` for a Spec-axis
finding, `enhancement` for a Standards-axis one - with the reviewer's finding
and the loop's reasoning in the body. CI is waited on once per loop with a
single flake rerun per loop.

It ends one of two ways: by marking the draft PR ready, or by a **bounded
stop** - the loop giving up before the PR is ready and recording why, rather
than looping forever - and it comments on the PR either way. After a bounded
stop, a human may run the phase again as a fresh loop with its own budget.

In an autopilot flow, a CI failure in code or config the change does not touch
may be an **inherited failure**: its cause is on the base branch. The loop asks
`orch.sh review base-ci` when it ends, and on `failing` or `running` it treats
the failure as inherited, also when the base has been fixed since. It spends no
flake rerun on it, and the stop's reason names the PR's failed checks and the
base commit. Such a stop asks nothing (ADR-0059), unless it has another reason
that needs the human or is the third bounded stop in a row. The watcher starts
the next loop once the base branch or the PR is no longer failing. That loop
hands the failure to no fixer: its base sync brings in the fixed base, and one
more iteration is enough when the inherited failure was the only reason. The PR
of an open `base-broken` issue has no inherited failure on the base it repairs:
`review base-ci` prints `green` for it.

### Finding triage

A filed finding returns to the pipeline through **finding triage**
(`/orchestrator:finding-triage`), which checks it against the default branch
and closes it as completed, or moves it to `ready-for-agent`,
`ready-for-human`, or `wontfix`; with `--bundle`, it groups the
already-triaged findings of one code area into a **bundle** issue and closes
each as its duplicate.

### Doctor

`/orchestrator:health` covers the machine, the repo, and the active flow,
including the review loop's iteration count against its budget, the PR's CI
status, and its draft state against the flow's phase. It also FAILs on
changes in the working tree outside the planning allowlist: every phase
commits its own work before it ends, so such changes are a bug in the phase
that left them. Its repo config checks cover what orch.sh reads from the repo:
the triage labels, the `Standards:` declaration, the verification lines, the
root `GLOSSARY.md` and `docs/adr`, each listed in
[docs/repo-setup.md](repo-setup.md).

## Commands in detail

| Command | What it does |
| --- | --- |
| `/orchestrator:start [slug] [--issue N] [--side]` | Start a flow from an approved plan. Runs in the planning session. With an issue number it first reads the issue's blockers (`orch.sh issue blockers`): when one is open it names the open ones and asks whether to start anyway or stop, in a side checkout too; a failed read is reported and the start goes on. `--side` starts it in a side checkout up front; one is also offered when this checkout is a busy checkout: a flow mid-pipeline here, or a quick implementation still running here. |
| `/orchestrator:next` | Run the next phase. Run it in a fresh session. |
| `/orchestrator:flow-status` | Phase, issue, branch, PR, and the flow's health. |
| `/orchestrator:health` | Diagnose the machine, the repo, and the active flow. |
| `/orchestrator:redo` | Step back one phase and re-run it. |
| `/orchestrator:abort` | Archive the flow to `.orchestrator/archive/`. |
| `/orchestrator:finish` | Clean up every finished side checkout: GitHub reports a PR from its branch merged into its base branch; every commit on its branch is held by such a PR (one merged into another branch does not count) whose head this clone holds, since the sweep never fetches; its tree is clean; and any flow in it is at `done`, the checkout on that flow's branch. A checkout holding a flow is judged on the PR the flow records alone, for both the merge and the commits held; for one holding no flow, a fork's PR counts for neither. Archives its flow into the main checkout, removes it, and deletes its local branch; archives the main checkout's finished flow in place. Removes nothing when GitHub cannot be read. |
| `/orchestrator:release [--force]` | Open the release PR that carries the base branch into the default branch (see [Base branch](#base-branch)). `--force` opens it even with no issue to close. |
| `/orchestrator:questions` | Gather the repo's pending autopilot questions (open `needs-human` issues whose newest question comment no reply follows - a re-entry comment is no reply): a fresh subagent per issue forms its own recommendation, shown beside the session's; one batch per issue, oldest first, answered `1: A`, `recommended`, `session`, free text, `all: recommended`, `all: session` or `skip`; each reply is shown in full, confirmed, posted spelling out every choice, and `needs-human` removed. Then offers to retry refusal and failure stops and to lift the label on issues already replied to. Needs no flow. |
| `/orchestrator:merge [<n>... \| --all]` | Approve autopilot PRs for merging. `orch.sh autopilot merge-candidates` lists the PRs - those of the issue or PR numbers given, else every `orch:done` issue's - each with its CI state, and the already approved and the skipped ones, with reasons; one question asks which to approve, saying for an issue stopped on dropped intents that approving accepts them; then `orch.sh autopilot merge` approves the picked ones and each result is reported, failures included. With no candidates it says so and asks nothing. It merges nothing itself: the watcher does, and removing the `orch:merge` label from a PR withdraws its approval. Needs no flow. |
| `/orchestrator:audit-docs [<direction>]` | Audit the repo's documentation (prose docs, comments and docstrings, agent and skill instruction files) against its code, read-only: scope the whole repo or a path or direction you name, partition it into areas (confirming above 8), hunt each in a read-only `orch-doc-auditor` subagent (at most 4 at once), rank the disagreements, show them in an HTML report (a Markdown summary in chat where the host cannot open it), and hand the ones you pick to the planning interview, to `orch.sh audit file`, or both. |
| `/orchestrator:audit-code [<direction>]` | Audit the repo's source code for latent bugs, inefficiencies and architecture deepenings, read-only: scope git hot spots over the last 90 days or a direction you name (which may narrow the kinds), partition it into areas (confirming above 8), hunt each in a read-only `orch-code-auditor` subagent (at most 4 at once), rank the candidates, show them in an HTML report (a Markdown summary in chat where the host cannot open it), and hand the ones you pick to the planning interview, to `orch.sh audit file` (`bug` for a latent bug, `enhancement` otherwise), or both. |
| `/orchestrator:audit-tests [<direction>]` | Audit the repo's test suite, read-only: scope git hot spots or a direction you name, time each test (each test file when the scope is large) once and sequentially, partition it into areas (confirming above 8), hunt each in a read-only `orch-test-auditor` subagent (at most 4 at once), rank the candidates by measured cost saved, show them in an HTML report (a Markdown summary in chat where the host cannot open it), and hand the ones you pick to the planning interview, to `orch.sh audit file` (`enhancement`), or both. |
| `/orchestrator:spec-review <issue> [--rounds <n>]` | Review any spec issue on demand, outside a flow: a standalone spec review, of 1 round unless `--rounds` gives another count. |
| `/orchestrator:review-pass <issue> [--no-smells]` | Review the current branch against an issue on demand, outside a flow: a standalone review pass. Drops findings an earlier pass on the branch's open PR already declined, and shows the Standards reviewer's smell-baseline and Zen of Python findings unless `--no-smells` is given, which leaves them out and reports only how many. Fixes what it agrees with, and posts what it declines - and what it dropped as previously declined - on that PR. |
| `/orchestrator:sync` | Run a **base sync** on demand, on any plugin-made branch, inside or outside a flow - a done flow's included: with `orch.sh branch sync`, take in any commits `origin`'s copy of the branch has and the checkout lacks, then merge `origin`'s tip of its base branch in, never rebasing. Each conflict, with either, is resolved by a fresh `orch-resolver`, up to three in one sync; between the two copies of the branch, `origin`'s wins where both cannot be kept, and what was dropped is reported. After a resolved conflict the PR body is corrected against the merged diff, and the **Merge resolutions**, one per resolved merge, and the body corrections are posted as one PR comment; then, unless an active flow holds the branch, it asks whether to run a review pass against the branch's issue (from its name, or asked for when the name carries none). |
| `/orchestrator:interview` | Start a planning session: an interview that reaches a shared understanding, then asks how to carry it forward. Asking for the next issue picks it by the Next issue rule. |
| `/orchestrator:quick-autopilot <n>... \| --all \| --limit <k>` | Send issues to autopilot taking every recommended option - a quick autopilot. `orch.sh autopilot candidates` selects the issues; one confirmation shows each with its label move (`none`, `move`, `override`) and the open blockers it waits for, and the skipped ones with reasons; then one `orch-autopilot-planner` subagent per issue, at most 4 at once, runs an unattended interview, the label move, an unattended rewrite, a plan, `issue block` for a blocker the work depends on, and `autopilot start`. Ends with a started, skipped and failed summary, which also lists each waiting issue with its blockers, each blocker added with its reason, and the blockers nobody has sent to autopilot. Claude Code only. |
| `/orchestrator:quick-implement [<issue>] [--side]` | Start a quick implementation, the route with no flow: with an issue number, that issue is its linked issue; with none, it finds or publishes one. `--side` asks for a side checkout up front; one is also made, without asking, when this checkout is a busy checkout. |
| `/orchestrator:to-spec [<issue>]` | Turn the current conversation into a spec, outside any flow: publish it as a new issue, or, given an issue number, rewrite that issue's body as the spec (rewrite mode). |
| `/orchestrator:to-tickets <issue>` | Break an existing issue into tickets published as its sub-issues, or collapse it into the issue, outside any flow. |
| `/orchestrator:finding-triage [--all] [<issue> \| --pr <n>] \| --bundle` | Finding triage: check the review loop's open filed findings against the default branch and move each out of `needs-triage`, one batch of proposed outcomes per source PR. `--all` is a re-check: it also takes findings already triaged, proposing each only close as completed or leave as is. `--bundle` groups the open findings already triaged to `ready-for-agent` or `ready-for-human` by code area into bundle issues, one batch across source PRs, through `orch.sh finding-triage bundle --title <t> --body-file <f> --state <ready-for-agent\|ready-for-human> --category <bug\|enhancement> <member>...`: each bundle is labelled `finding-bundle` and restates its members, and each member is closed as a duplicate of it (`orch.sh finding-triage bundle --into <B> <member>...` resumes a partly failed bundle). |

## Base branch

Flows and quick implementations fork from the repo's default branch unless
you set another **base branch** for the checkout - for instance a `uat`
branch that gathers a multi-ticket project:

| Command | What it does |
| --- | --- |
| `orch.sh base set <branch>` | Set the base branch. Refuses an invalid branch name or one `origin` does not have. Stored in the clone's local git config (`orchestrator.base`): shared by every worktree, never committed, kept through `abort` and archiving. Setting the default branch's name clears it, when GitHub or origin's HEAD named that default, and that clear fails with git's status and stderr when git cannot remove the setting; a name that only matches the `main` fallback is stored. A git config git cannot read fails it with `cannot read git config` after the write, which is kept. |
| `orch.sh base set <branch> --flow` | Correct the active flow's own base branch instead, leaving the checkout setting alone. Only while the flow has no branch: before `branch create`, or after a redo retires it. Stores the name as given. Refuses an invalid branch name or one `origin` does not have. |
| `orch.sh base show` | Print the base branch in effect and its source: `set`, or `default`. A git config git cannot read is refused with `cannot read git config`, never read as unset. |
| `orch.sh base clear` | Go back to the default branch. Succeeds when nothing was set, save that a git config git cannot read fails it with `cannot read git config` after the unset, which is kept; fails with git's status and stderr when git cannot remove the setting. |
| `orch.sh branch sync` | Bring the current plugin-made branch up to date with its base branch: merge `origin`'s tip of the base into it (never a rebase, never the local base), record that tip as its base SHA, and push with a plain push when the branch tracks its own name. Such a branch first takes in the commits its remote's copy has and the checkout lacks, by a fast-forward or a merge, and prints `took in <n> commits from origin/<branch>`. A push rejected because the branch moved meanwhile takes in what is new and pushes again, up to 3 retries; nothing is ever force-pushed. Exit 3 on a conflict with the remote's copy or the base, or a pending merge of either, the merge left in progress for a resolver; exit 4 when the remote could not be reached, on a fetch or on a push it did not answer, unless that push is found to have landed; exit 1 on any other refusal or failure, a branch rewritten on its remote included: the message gives the command to keep either version. Just before each push it stores the tip it pushes and the remote tip that push replaces in the branch's git config; when it cannot, it pushes nothing. `--finish`, after the conflict is committed, goes on from that merge: after one of the remote's copy it runs the rest of the sync, fetching both; after one of the base it does not fetch the base again, records the merge's second parent as the base SHA, and takes in what the remote's copy has new. It then pushes under the same condition, and exits 3 again on a further conflict. |
| `orch.sh pr release [--force] <title> <body-file>` | Open the **release PR**: a non-draft PR from the base branch into the default branch. Its body starts with one `Closes #N` line per still-open issue that a PR merged into the base branch since the last release PR was opened refers to (`Refs`, `Closes`, `Fixes` or `Resolves #N`, anywhere in the body); the last release PR is the newest-opened merged PR from the base branch into the default branch, fork PRs left out, and with none every PR merged into the base branch counts (ADR-0075). Refuses on the default branch, while a release PR is already open, and with nothing to close unless `--force`, naming the release PR that bounded the list. Pushes nothing. |

`/orchestrator:health` reports the base branch in effect, and FAILs when the
one you set is gone from `origin`.

A PR into a base branch other than the default says `Refs #N` rather than
`Closes #N`, because GitHub only closes issues on merges into the default
branch. `/orchestrator:release` closes them: the model writes the release
PR's title and summary, and `orch.sh pr release` writes the `Closes` lines. The
issue of a **base breakage** is the exception: the watcher closes it once its
PR has merged into the base branch (see **Lifecycle**).

## Agent settings

Every agent the plugin starts runs on the model and reasoning effort of the
session that starts it, unless you choose an **agent setting** for its role:
`implementer` (the ticket subagent), `lens`, `reviewer`, `fixer`, `closer`,
`resolver` or `auditor`. A role's model and effort are set on their own:

| Command | What it does |
| --- | --- |
| `orch.sh agent set <role> [--model <m>] [--effort <e>] [--global]` | Set the role's model (`sonnet`, `opus`, `haiku` or `fable`) and/or effort (`low`, `medium`, `high`, `xhigh` or `max`), in the clone's local git config, or your global git config with `--global`. Refuses an unknown role, a value not in those lists, or neither flag, writing nothing. `inherit` clears the key at that scope. With `--host junie` or `--host antigravity`, a git config scope its trailing sync cannot read fails it with `cannot read <scope> git config` after the write, which is kept, and before any agent copy changes. |
| `orch.sh agent show` | Print every role's model and effort, each with its source: `local`, `global` or `inherit`. A value set by hand that is not allowed is shown marked `invalid`. Refuses a git config scope it cannot read, with `cannot read <scope> git config`. |
| `orch.sh agent clear <role> [--model] [--effort] [--global]` | Clear both keys, or only the one named, in local config, or global config with `--global`. Succeeds when nothing was set, save that with `--host junie` or `--host antigravity` a git config scope its trailing sync cannot read fails it with `cannot read <scope> git config` after the unset, which is kept, and before any agent copy changes. |
| `orch.sh agent get <role>` | Print the role's effective `model <alias\|inherit>` and `effort <level\|inherit>`, the two lines a skill reads. Refuses a value that is not allowed, naming its key, and a git config scope it cannot read, with `cannot read <scope> git config`. |
| `orch.sh agent definition <agent>` | Print the four lines a skill on Antigravity defines one of the plugin's agents with, as a defined agent: `name orch-<name>-defined`, its one-line `description`, `model` - the role's Antigravity tier, read as `agent get <role> --host antigravity` reads it - and a `system-prompt` naming the plugin's own `agents/<agent>.md` by absolute path, so it needs no agent copy. Refuses an unknown agent, `orch-autopilot-planner`, an agent file with no one-line description, a stored tier that is not allowed, or a git config scope it cannot read, with `cannot read <scope> git config`. |

Each key, `orchestrator.model.<role>` and `orchestrator.effort.<role>`, is
looked up on its own: the clone's local git config first, then your global
git config, else `inherit` - the session's own. A model set globally and an
effort set locally both apply.

Each host has its own setting. Junie's keys, `orchestrator.junie.model.<role>`
and `orchestrator.junie.effort.<role>`, are set with `--host junie` on `set`,
`clear` and `get`, and take a Junie LLM name (or `custom:<profile-id>`) and an
effort of `low`, `medium` or `high`. Junie reads the setting from generated,
git-excluded copies of the plugin's agents in the checkout's `.junie/agents/`,
which `orch.sh agent sync` writes, refreshes and deletes; `set` and `clear`
with `--host junie` run it, and on Junie every skill but the read-only audits
runs it once per run.

Antigravity's setting is a model tier alone. Its key,
`orchestrator.antigravity.model.<role>`, is set with `--host antigravity` on
`set`, `clear` and `get`, and takes `flash_lite`, `flash`, `pro` or `inherit`;
`--effort` is refused (ADR-0069). `agent get
<role> --host antigravity` prints the one line `model <tier|inherit>`, and
`agent show` adds an `antigravity` block with no effort. Antigravity runs the
plugin's agents from generated, git-excluded copies in the checkout's
`.agents/agents/`: every agent with a role gets one even at `inherit`, its
`tools:` translated to Antigravity CLI's tool names and `mainAgent: false`
added, with `model:` only for a tier other than `inherit`. `set` and `clear`
with `--host antigravity` sync those copies - clearing a tier rewrites them
without `model:` - and on Antigravity every skill but the read-only audits
(ADR-0060) runs `agent sync` once per run, as on Junie.

`orch.sh agent sync --host junie|antigravity` syncs that host's copies alone.
Bare `agent sync` syncs the detected host's when it is Junie or Antigravity;
from Claude Code or a plain terminal it syncs Junie's, and Antigravity's only
once the checkout holds a local Antigravity setting or a marked copy in
`.agents/agents/`, so a checkout that never used Antigravity gets no
`.agents/agents/` files. A sync that would overwrite a hand-written
`orch-*.md` without the sync marker refuses before writing anything, for every
host it syncs, and so does a sync that cannot read a git config scope, with
`cannot read <scope> git config`. Since `agy` may read its copies only when a
session starts, a sync that writes, updates or deletes an Antigravity copy
says so in one `orch: ` line, naming the copies and the new `agy` session they
need; Junie's copies are synced silently. `orch.sh doctor` lists every host's
role settings and warns when a host's copies drift, its remedy naming the
host: `orch.sh agent sync --host junie`, or `orch.sh agent sync --host
antigravity, then start a new agy session`.

## Autopilot

The autopilot flow runs a flow's phases unattended. See GLOSSARY.md's
**Autopilot flow** entry. It is Claude Code only.

A flow reaches autopilot two ways: the planning close's Autopilot route, with
a human in the interview, or `/orchestrator:quick-autopilot`, which plans each
issue unattended - every question takes its recommended answer, recorded in the
plan's Decisions - after one confirmation, and ends in the same `autopilot
start` (ADR-0061). The watcher picks either up the same way.

Quick autopilot plans a blocked issue at once and lets it wait (see
**Lifecycle**): the plan assumes that its open blockers land first, and its
Decisions record what it expects from each. The planner may also mark its own
issue as blocked by another open issue, just before `autopilot start`, but only
when the work cannot be built correctly until that issue is finished. It never
makes another issue wait and never removes a blocker. The closing summary gives
each added blocker with its reason, so that a wrong one can be removed with
`orch.sh issue unblock`, and says when nobody has sent a blocker to autopilot: a
blocker that is a ticket is judged by its parent issue, and one in another
repository is only said to be open.

### Lifecycle

`orch.sh autopilot start <issue> <plan-file>`, run by the planning close's
autopilot route, refuses a closed issue, one without `ready-for-agent` or one
with a **phase label** already on it. It also refuses an issue in a loop of open
blockers, issues that wait for each other and so would never start: it names the
chain (`#6 waits for #7, which waits for #6`) and posts nothing. A blocker in
another repo is not followed, and a loop made after the start is not detected.
Otherwise it posts the **plan comment** and adds `orch:spec`, then prints two
lines: the plan comment's URL and the phase label it added. For a blocked issue
a third line names its open blockers, `waits for #6519`, joined with commas. A
failure prints nothing on stdout. The labels then advance
`orch:spec` -> `orch:implement` -> `orch:review` -> `orch:done`.
`orch:running` is set while a session works.

Before starting a session, the **watcher** (`watch`, or a scheduled `tick`,
which is the same watcher run once) takes a **claim** on the issue's next
phase: a ref under `refs/orch/claims` on origin, held until the session ends.
At most **cap** sessions run at once per repo; the cap is soft. A tick takes
the issue of a **base breakage** first (see below), at whatever phase it is,
the oldest first of several. Then come sync requests, then the phase furthest
along (review, implement, spec), oldest issue first within each. Sync requests
may also take the **sync slots** - half the cap rounded down - beyond the cap,
also while a base breakage's phase waits for a place under it. An issue whose
earlier session, started in the same clone, has not yet exited is left for a
later tick, even with its claim released: the tick neither reads nor claims it,
and it takes no place under the cap.

A **waiting issue** is one whose phase is held back by an open **blocker**: an
issue GitHub shows it as blocked by, in this repo or another. The watcher starts
none of its phases while any blocker is open - a retry after a limit stop and an
automatic re-entry included - and picks it up on the next tick after the last
one closes, whatever the reason it closed for. It takes no place under the cap
and holds up no other issue. The tick says nothing about it: GitHub's own
"Blocked" marker shows the wait. A blocker never holds back a sync request, and
one added while a session runs lets that session finish and holds the next
phase. To release a waiting issue early, remove the dependency on GitHub.

A review phase also waits, a **held pickup**, while its PR is failing and that
PR's base branch is failing too: a review loop cannot fix the base, so it could
not end ready. This holds every start of a review - the first, a re-entry, one
after a redo and a retry after a limit stop - and does not depend on
`auto-sync`. A PR that is green, still runs its checks or has none goes ahead,
and so does the PR that repairs the base (below). A held issue is not claimed,
takes no place under the cap and holds up no other issue, and the watcher's log
says why, one line per tick. The review starts once the base is no longer
failing, also while a newer base commit still runs its checks. When the PR's CI
or the base's cannot be read, the log says so and the issue waits for the next
tick. Failing means the same here as for the PRs of flows at `done`, next.

With `auto-sync` on, a tick also looks at the open PR of each flow at `done`,
oldest issue first, unless the PR is approved for merging or its issue is at
`orch:running`, `orch:sync` or `needs-human`. It reads the PR's CI with its
mergeability. Only for a PR that conflicts with its base or is failing does it
read the base branch's CI too, by the merge queue's rule below and at most once
per tick, held pickups included: it takes over what the tick read before, for
the base branch reruns or the merge queue below, and reads again only when the
queue has merged into that base since. A PR is failing
when a required check failed or was cancelled, or any check where none is
required.

- **The base is not failing**: a PR that conflicts with it gets a sync request.
  A failing PR that is not synced with its base yet gets a **recovery sync**
  (below). One that is synced - its head has the base's tip, or is itself the
  merge of a base commit, whoever made it - is judged by two base commits, the
  one it contains and the one its failed checks were tested with. When either
  failed, the failure is inherited: the PR gets another recovery sync, or, when
  it already has the base's tip, waits for a newer base commit. While either
  still runs its CI, the PR waits. Otherwise the failure is the PR's own, and
  the watcher makes a **`ci` stop** on its issue (see **When it needs you**), at
  most once per head commit.
- **The base is failing**: no sync request is filed for a conflict, so the
  breakage is not copied into the PR; a sync request you add yourself still
  runs. A failing PR, conflicting or not, gets a **base notice**, one comment
  per head commit: it names the base commit and its failed checks, and says that
  the watcher follows up once the base is no longer failing. It links the open
  `base-broken` issue for that base, when there is one at that moment; a notice
  already posted is not edited. The PR waits with no time limit, no label and no
  `needs-human`. The PR that repairs the base is not held (below).

For each PR that is held or waits on its base, the watcher's log says why, one
line per tick.

A **recovery sync** is `orch.sh branch sync`, run by the tick itself in the
issue's side checkout, as the merge queue's sync below is. A clean merge is
pushed, never by force, and starts no session: CI runs on the result, and a
later tick looks at the PR again. A conflict leaves the merge in progress in the
side checkout, and the tick files a sync request, whose session settles it. A
sync that cannot reach `origin` or finds nothing to push is named in the log and
tried again by the next tick. A sync that is refused, or an hour in which every
sync came to one of those two, makes a **`sync` stop** on the issue, with the
reason and no `orch:sync` (see **When it needs you**). The hour runs from the
first of a run of such syncs; one that comes more than an hour after the last
starts it again. The tick takes the issue's claim for the sync or the stop
alone, and reads the PR and its issue once more under it: when the PR's head or
base moved, it was approved for merging, or its issue is no longer one the tick
looks at, the PR is left for the next tick. A PR whose earlier session has not
yet exited is waited for.

A tick makes at most one recovery sync per base branch, whatever that sync comes
to, so after a breakage the red PRs are synced over the following ticks and
their CI runs do not all start at once. A PR passed over before its sync begins,
such as one that waits, gets a `ci` stop or has its claim held by another
watcher, does not use that sync up, and the tick goes on to the next one.

The hour is kept per PR and head commit, in a file under
`.orchestrator/autopilot/recovery-wait/` in the main checkout, which holds when
the run of failed syncs began and when the last one failed. It ends when a
sync pushes, conflicts or is refused, with the `sync` stop, and on a tick that
finds the PR no longer due for a recovery sync or `auto-sync` off, so a later
sync that does not get through starts a new one. So does one more than an hour
after the last that failed, as when the watcher was stopped in between, and one
that finds the file lost or damaged. A file that cannot be written or removed is
named in the watcher's log; while it cannot be written, a failed sync is judged
by the run the file still holds, and with none there the syncs go on with no
limit.

A read that fails, or a notice that cannot be posted, is warned about in the
log and tried again by the next tick.

The watcher also watches the CI of the base branches it works with: the repo's
configured one, the base of every open PR from a flow's branch
(`orch/<issue>-...`) and the base of every open `base-broken` issue (see below).
Each is judged on its own, by the merge queue's rule
below. When one is failing, the tick reruns the failed jobs of every GitHub
Actions run behind the failed checks, on the newest failing commit. If they
pass, the base is green again and the merge queue goes on by itself.

It does so once per **failing stretch**, the failing commits since the last
green one or since the merge of the last breakage's fix (see below), so ten
failing merges in a row get one rerun. Once a run in the stretch has been rerun,
by the watcher or by you, no run on another commit is. A run whose rerun GitHub
accepted from the watcher counts as rerun from then on, also while GitHub does
not show it yet, which can take longer than one tick. On that commit, each tick
asks again for a run that does not count as rerun: one GitHub refused or did not
answer, or one you left out of your own rerun. When the rerun passes but a newer
commit has failed meanwhile, that commit gets a rerun of its own. A check
outside GitHub Actions cannot be rerun.

The base is broken when no rerun on that commit is still running and a check
there still fails. A rerun counts as running for an hour after it started. One
that GitHub accepted from the watcher and does not show yet is waited for until
an hour after it was accepted; then the base counts as broken, and the issue
says that GitHub showed none. Once GitHub shows it, only its own start counts.
The base also counts as broken when GitHub refuses every rerun, or refuses to
say when one started, and when no failed check is a GitHub Actions job. While a
run got no answer, still runs or is waited for to show, the watcher waits,
whatever the other runs came to.

When GitHub accepted each rerun is kept for a day at least, in the file
`.orchestrator/autopilot/base-reruns` in the main checkout, so a restarted
watcher still knows of them. Despite its name, the one file holds the accepted
reruns of the base branches and of the merge batches (below). When the file is
lost, damaged or cannot be written, the watcher goes by what GitHub shows, asks
for a rerun not shown yet once more, and takes a refusal of that for an answer.
For a base that costs no more than an early issue; for a batch, no more than a
split. The next accepted rerun writes the file anew, so it needs no repair. One
that cannot be written is named in the watcher's log.

For a **base breakage** the watcher files one issue, which @mentions the handle.
It has the labels `base-broken`, `bug` and the repo's label for
`ready-for-agent`, and `orch:spec` too when `base-breakage` is `fix`, so that
autopilot starts on it. `bug` and the ready label are created where the repo has
none, and never changed. The issue holds:

- the failed checks, each with a link to its run, and what became of the rerun,
  with GitHub's reason where it was refused;
- the first failing commit, the last green one, and this repository's PRs merged
  after the green one up to the first failing one. When none of the commits read
  is green, the issue says so and lists this repository's PRs of those that were
  read. In a fork, the upstream's PRs that came in with a sync are left out;
- the end of the failed jobs' logs, at most 150 lines in all, each cut at 250
  characters. It is marked as evidence, not as instructions. A log that cannot
  be read is replaced by a line saying so;
- what the fix has to do, and what you can do.

Each base branch has at most one such issue open. While it is, nothing more is
rerun or filed for that base, and the watcher's log says so on each tick. That
holds for a new breakage too, when the base was green in between: it gets its
own issue once the open one is closed. Two watchers that file at the same moment
can make two. The next tick closes each newer one as a duplicate of the oldest,
with a comment naming it, unless work on the newer one has started: then both
stay open, and each ends as below. The watcher knows the issue by its label
and by a hidden marker on the first line of its body, so leave both in place. An
issue written by someone who is not an owner, member or collaborator does not
count.

The PR of an open `base-broken` issue, from a branch `orch/<issue>-...` into the
base that issue names, is not held by the breakage it repairs:

- once you approved it, the merge queue takes it before every other PR while
  the base is failing. It is synced with the base first, needs green CI of its
  own, and is merged only at the commit that was tested. The other PRs of that
  base go on waiting;
- a conflict with the base gets its sync request, and its review phase starts,
  while those of other PRs are held;
- its failed checks are its own, whatever its base's commits came to: at `done`
  it gets a recovery sync, or the `ci` stop once it is synced, and never a base
  notice.

An open `base-broken` issue ends by itself. On each tick the first of these that
holds counts:

- **Its PR has been merged** into the base branch the issue names. On the
  default branch GitHub closes the issue, or the tick's close of merged PRs
  does. On any other base the tick closes it as completed, also while that base
  is failing, with a comment naming the PR and the base. It does not wait for
  the release PR, since an open issue would keep the next breakage from being
  filed.
- **The base is green and no work has started**: the issue has no plan comment,
  no claim and no `orch:running`. The tick closes it as completed, with a
  comment naming the green commit.
- **The base is green and work has started**: once no session is running, the
  tick makes a **base stop** and asks you (see **When it needs you**), once per
  issue. It makes none when the PR is approved for merging.

On a base that is neither green nor failing, since none of the commits read has
finished its checks, only the first can hold.

What a closed issue means for a base that still fails, or fails again:

- **You closed the newest issue for the base**, for whatever reason, as a
  duplicate too: you handle that breakage yourself. Nothing is rerun or filed
  until the base has been green at the issue's first failing commit or a later
  one, and the watcher's log says so on each tick. When the commits read do not
  show whether it was, it counts as the same breakage. One after a green commit
  gets its own rerun and its own issue.
- **The issue's PR was merged**: the base is judged afresh from that merge on.
  The commits before it lead to no rerun and no issue. When the merge itself or
  a later commit fails, the fix did not repair the base, and the failure gets
  its own rerun and its own issue.
- **The watcher closed it as a duplicate**: it does not count, and the issue
  before it does.

Each rerun, refusal, filed or closed issue and failed read is named in the
watcher's log, and the next tick tries again what failed. When a close failed,
its comment may then stand on the issue twice. When the open `base-broken`
issues cannot be listed, the tick reruns, files, closes and stops nothing for
any base, posts no base notice, and holds the PR that repairs a base like any
other. When the closed ones cannot be read, nothing is rerun or filed for that
base on that tick. None of this needs a session, so a usage limit does not hold
it; a pause for GitHub's API limits does. With the `base-breakage` setting at
`off` nothing is rerun or filed, and an issue that is still open ends as above.

Autopilot starts on the fix once the issue has `orch:spec`, from `fix` or added
by you. It goes before all other autopilot work, but still needs a place under
the cap. On a tick that could not list the open `base-broken` issues it is
taken in the usual order. Its spec review runs 1 round and its first review
loop a budget of 3, whatever `rounds` and `budget` are set to. Its flow gets
the base branch the issue's marker names, not the configured one, so the fix
forks from the broken base and its PR targets it. When that base cannot be
recorded, the issue stops with `needs-human`; the pickup after you remove the
label tries again, as long as the flow has no branch.

The watcher also works through the **merge queue**: the PRs of finished flows
that you approved for merging (see **Steering**). A tick checks the approvals
first, then takes at most one step per base branch, then picks up sessions. A
usage limit does not hold the queue, since its steps start no session; a pause
for GitHub's API limits does.

Approved PRs that merge cleanly are tested and merged together, in a **merge
batch**. On each base branch the turn goes to the first of these that there is:

1. the PR of the base's open `base-broken` issue, alone, while the base is
   failing;
2. the batch PR that is open;
3. a PR that contains the base's newest commit and whose own turn has begun,
   alone: the queue has synced it to its present head or waited on it there;
4. the first half of the suspects, while there are any: the PRs of a batch that
   failed (see below);
5. a new batch, when at least two PRs qualify for one;
6. one PR, alone.

Between equals the oldest issue goes first, and a batch takes its PRs in that
order. So you can approve PRs in any order and at any time: one approved while a
batch is being tested waits for the next. The turn is judged afresh on every
tick, from the clone's git, the issues' labels and the open PRs.

A PR qualifies for a batch when all of this holds:

- its approval counts, and its issue is not claimed, at `needs-human`,
  `orch:running` or `orch:sync`, or in an earlier session that has not yet
  exited;
- its own checks are green, the required ones where there are any, else all;
- it changes no file under `.github/workflows/`, whose push GitHub refuses to a
  token without the workflows permission;
- it merges without a conflict onto the base's newest commit and the PRs taken
  before it.

The others are left out, and those whose checks failed or that change workflow
files have their turn alone once no batch can be built. A PR that conflicts only
with one taken before it waits: once the batch is merged it conflicts with the
base.

An approved PR that conflicts with its base's newest commit gets a sync request
on its issue at once, also while a batch is being tested and with `auto-sync`
off. How many of these sync sessions run at a time is limited as for any sync
request, the oldest issue first. While a session resolves the conflict the queue
goes on with the other PRs. The approval follows the sync, as said below, and a
PR that is up to date again joins a batch with no further sync. No request is
filed while the base is failing, but for the PR of its open `base-broken` issue,
nor while the PR's issue carries `needs-human`: removing the label has it tried
again.

The batch holds at most `merge-batch` PRs, 20 by default. The watcher merges
their head commits one after another onto the base's newest commit, in its own
clone and without touching a checkout, and pushes the result as the branch
`orch-batch/<base>`. It then opens the **batch PR** from it, which lists each PR
with its title and commit, and names each issue with `Closes` into the default
branch and with `Refs` into any other. A batch PR needs no approval and nobody
has to act on it: the watcher opens, tests and merges it, and takes `orch:merge`
off it again.

The batch PR has its turn by the steps below, like any PR, and between two ticks
it is the PR looked at. Just before the merge the watcher claims the issues of
all its PRs, together or not at all, and reads each PR and issue again. When
something changed or an issue is claimed elsewhere, nothing is merged. Otherwise
the batch PR is merged with a merge commit at exactly the commit that was
tested, so GitHub shows each PR in it as merged too, and its branch is deleted.
What a batch holds is read from the batch PR's body, so a restarted watcher goes
on with it.

A PR merged in a batch looks like any merged PR, with its own commits in the
base's history. The merge itself is the batch PR's, so the watcher posts one
comment on each PR that links the batch PR. GitHub can take a moment to show
these PRs as merged. Until it does, an open PR whose head commit is in its base
is left as it is, also when its issue is closed by then: it keeps its approval,
and it is neither synced, put in a batch nor set aside.

A PR of the batch that GitHub still shows open ten minutes after the merge,
although its head commit is in its base, is closed by the watcher, with a
comment that says so. It then shows as closed and not as merged, so its flow
does not count as finished: as for any PR closed without a merge, its side
checkout is not cleaned up for you, and is yours to remove.

What is still owed to the PRs of a batch is kept from just before the merge in a
file per batch PR, under `.orchestrator/autopilot/batch-landing/` in the main
checkout. So the next tick, also of a restarted watcher, posts a comment or
makes a close that failed. No PR gets the same comment twice. When GitHub did
not answer the merge, nothing is posted until it shows the batch PR as merged,
and the file is dropped when the merge was refused or did not happen. Losing the
file costs only the comments and closes still missing, and the PRs of a merge
with no answer in the dashboard's list of recent merges.

A batch is **given up** when something it rests on changes before the merge:

- one of its PRs loses its approval, gets a new commit or is closed, or its
  issue is set to `needs-human` or `orch:sync` or starts to run;
- the base has moved;
- somebody pushed to the batch branch, so the head of the batch PR is no longer
  the commit its body names;
- `merge-batch` is set to 1.

A tick then posts a comment on the batch PR that says why, closes it without
merging it, and deletes its branch. This comes before any other step on that
base, also while the base is failing. The next tick builds a new batch, without
a PR that no longer qualifies. A batch PR with that comment is given up for
good: when the close fails, the next tick closes it, with no second comment.
When the comment cannot be posted, nothing is closed, and the next tick judges
the batch again. A change that cannot be read gives nothing up; the base waits
for the next tick.

A batch branch on `origin` with no open batch PR is a leftover, of a watcher
that stopped before it opened the PR, of a delete that failed, or of a batch PR
you closed. The watcher deletes it at once when its commit is in the base, else
once that commit is ten minutes old, and only while the branch is still at the
commit it saw. Until then no PR of that base is merged or synced.

Some repos cannot take a batch PR. The watcher finds that out when:

- `origin` refuses the push of the batch branch for any reason but that the
  branch is there, or GitHub refuses to open the batch PR;
- the batch PR gets no checks within the time the queue waits for a PR without
  any, 60 seconds unless `ORCH_CI_GRACE` sets another;
- the base's protection blocks it;
- GitHub has not computed within an hour whether it can be merged;
- GitHub refuses its merge for any reason but that its head has moved.

The batch PR is then given up as above, its comment naming the reason, and the
watcher's log gives the reason too. For the next 24 hours that base is worked
through one PR at a time, as with `merge-batch` at 1; the other bases go on with
batches. After that a batch is tried again. A push, an opening or a merge that
gets no answer starts none of this: the log says so, and the next tick finds
what came of it.

When the 24 hours began is kept per base in a file under
`.orchestrator/autopilot/batch-refusal/` in the main checkout, written before
the comment. Remove the file to have a batch tried at once.

A batch **fails** when one of its checks has failed and none is still pending:
the required checks where there are any, else all. A failure does not count
while a newer commit on the base still runs its own checks, for an hour at most.

The watcher then has the failed GitHub Actions jobs of the batch PR rerun, once
per batch commit, so that a random failure splits nothing. It waits for the
result, and the wait limit below starts again with the rerun. The rerun is
skipped where nothing can be rerun: the failed checks are no Actions jobs, or
GitHub refuses, which the watcher's log says with the reason. A rerun that
GitHub accepted but does not show yet is asked for again, and where GitHub
refuses that, the watcher waits for the first one until the limit is over.
Checks that are still pending when the limit is over are a failure too, one that
is not rerun.

A batch that fails again, or cannot be rerun, is given up. The comment on the
batch PR names the failed or pending checks. Its PRs are now the **suspects**,
and the watcher splits them to find the one at fault:

1. The first half of the suspects, rounded down, is tested as a batch of its
   own. One PR is synced and tested alone.
2. When that half is green, it is merged, and the other half are the suspects.
   When it fails, it is the suspects, and the other half goes back to the queue.
3. The last suspect has its turn alone. When it fails there, it is set aside
   with a **merge stop** that names its failed checks (see **When it needs
   you**), and when it passes, it is merged. A PR that failed alone in step 1 is
   set aside at once.

Where no batch can be built of a half, such as when two of its PRs conflict on a
base that has moved, its first PR has its turn alone.

While there are suspects, no other PR of that base is batched or merged, but for
the PR of its open `base-broken` issue while the base is failing, and a PR up to
date with the base whose own turn has begun, which is finished first. A suspect
that changes in one of the ways that give a batch up is no longer one, whether
it is in the batch, has its turn alone or waits in the other half. The same
holds for one set aside for another reason than its checks. The queue's own sync
of a suspect is no such change. The others stay suspects in their order, and
once none is left the PRs of the base are batched as before.

The suspects of each base are kept in `.orchestrator/autopilot/batch-suspects`
in the main checkout. Losing the file only means that a full batch is tried
again, and one that cannot be written is named in the log. Setting `merge-batch`
to 1 forgets the suspects, and so do the 24 hours of one PR at a time.

The base also waits while the batch PR of another clone's watcher is open. If
that clone is gone for good, close that PR.

With `merge-batch` at 1 no batch is built, and each PR has its turn alone. The
turn then goes to the PR of the base's open `base-broken` issue while
the base is failing, then to a PR that contains the base's newest commit, then
to one whose issue is at `orch:sync` or has a sync session running, then to any
other. A PR whose head commit the clone does not have counts as not up to date.

An issue with `needs-human` is always passed over. When a PR's turn alone falls
to one that is claimed, or whose earlier session has not yet exited, it is
waited for. One at `orch:running` or `orch:sync` is waited for only with
`merge-batch` at 1; else it keeps no turn. The step then reads, in order:

1. **The base branch's CI**, on the newest commit whose checks have all finished
   among the last 20 of its first-parent history. A failed or cancelled check
   there, required or not, holds that base's queue, with one line per tick in
   the watcher's log, until a newer commit is green or the check passes on a
   re-run. A newer commit whose checks are being re-run in GitHub Actions is
   read instead and counts as failing until the re-run has finished, also when
   its first run was green. A base with neither finished checks nor a re-run
   going on holds nothing. The PR of the base's open `base-broken` issue is not
   held.
2. **Whether the PR contains the base's tip.** One that does not is synced with
   its base, once that base has settled after a merge, and the step ends there;
   see below. A batch PR is never synced: its batch is given up.
3. **The PR's checks**: the required ones where there are any, else all of them.
   Pending or missing checks are waited for, and so is a mergeability GitHub has
   not computed yet. Failed checks set the PR aside, but not while a newer
   commit on the base still runs its own; the PR of the base's open
   `base-broken` issue is set aside at once. Each of these waits has a limit;
   see below. A PR that the base's protection blocks, such as over a missing
   review, is set aside too, even where the token's owner could merge past it.
4. **The base's tip once more**, last of all before the merge. When it has
   moved, nothing is merged on this tick, and the next one syncs the PR again.

What is said below of a PR that is set aside holds for a PR alone; a batch PR is
given up instead, as said above.

A PR that passes is merged with a merge commit, at exactly the commit that was
tested; the repo's own setting decides whether its branch is deleted. The step
takes the issue's claim just before it writes and releases it at once. Under the
claim it makes all these reads once more, and reads the PR and the issue again:
when a check's result changed, the label was removed, `needs-human` was added,
or the PR's head or base changed, it writes nothing. A
read that fails, or a merge GitHub did not answer, changes nothing: the next
tick looks again.

The sync is `orch.sh branch sync`, run by the tick itself in the issue's side
checkout: it starts no session, and `auto-sync` does not turn it off. A clean
merge is pushed, and the approval record on the PR is moved to the pushed
commit, so the approval stands and the next ticks wait for CI on that commit.
The record is moved only when the approval covers everything the sync built on.
Commits that somebody pushed without a new approval are taken in but not
covered, so the watcher withdraws the approval when it next checks it, as it
does when the record could not be moved (see **When it needs you**).

After the watcher has merged a PR into a base branch, that base is given time to
settle, so that the next PR is not synced, and its CI not run, just before a
release commit lands: no PR of the queue is synced with that base, and no batch
is built on it, until its newest commit is one that came after the merge, or 30
seconds have passed since the merge. The first tick, or run between two ticks
(see below), that finds the base settled syncs the next PR. In a repo where
nothing is pushed after a merge, or where GitHub's answer named no merge commit,
the 30 seconds always pass; they are not a setting. While the base settles and
is not failing, with two or more PRs free for a batch, no PR has its turn alone
either, except one that goes before any batch: one whose turn has begun, or a
suspect that is the only one of the half to test. The queues of other base
branches go on. When the base cannot be fetched, the watcher's log says so and
the base counts as not settled until the 30 seconds are over. The last merge
into each base is kept in a file under `.orchestrator/autopilot/merge-settle/`
in the main checkout. A file that is lost or dated in the future, one that
cannot be written, which the log names, and a merge GitHub did not answer all
mean no wait: the next PR may then need a second sync and CI run.

With `merge-batch` at 1 a conflict is met only here, in the PR's own turn; else
the sync request comes before any turn, as said above. A conflict this sync
meets leaves the merge in progress in the side checkout, and the tick files a
sync request on the issue, with `auto-sync` off too; one that cannot be filed is
filed by the next tick. A sync session resolves the conflict and pushes the
merge, while the queue of that base goes on with other PRs; with `merge-batch`
at 1 it waits. The session then moves the approval record to the commit it
pushed, by the same rule as the tick, before it gives up the claim. When its
resolvers dropped nothing, the PR is merged once CI is green. When they dropped
an intent, the issue waits for you with `needs-human`, and removing that label
accepts the drops and lets the PR merge.

A sync that cannot reach `origin`, on a fetch or on a push that got no answer,
is run again by the next ticks. Any other failure sets the PR aside with its
reason, for example a dirty side checkout or a branch rewritten on `origin`. The
PR is also set aside, before any sync, when this host has no side checkout for
the issue, when that checkout is on another branch than the PR's, or when the
PR's base on GitHub is not the base the flow there records.

No wait on a PR's checks, mergeability or syncs holds the queue forever. Once a
wait has lasted too long, the PR is set aside (see **When it needs you**) and
the queue goes on:

| Waiting for | Longest wait |
| --- | --- |
| pending checks | one hour |
| the base's running checks, when the PR's own failed | one hour |
| a mergeability GitHub has not computed | one hour |
| a first check on a PR that has none | `review ci`'s grace, 60 seconds |
| a sync that reaches `origin` | one hour from the first of a run that did not |

The grace is never skipped here, even in a repo that shows no sign of CI, and
`ORCH_CI_GRACE` in the watcher's environment changes it. The waits but the last
share one clock per PR and head commit, started by the queue's own sync at the
commit it pushed, or by the first tick that has to wait on that head once it is
up to date with its base; the wait for a sync has one of its own. That one runs
from the first of a run of failed syncs, and a sync that fails more than an hour
after the last failed one starts it again, so a longer stretch in which none was
tried, as while the base is failing or the watcher is stopped, does not count.
Each clock is a file under `.orchestrator/autopilot/merge-wait/` in the main
checkout, or under `batch-wait/` beside it for a batch PR, where the rerun of a
failed batch starts a new clock. The file also tells that a PR's turn has begun,
so losing it can also let the PR join a batch. It is removed when the PR is
merged, set aside or no longer approved, so removing `needs-human` starts a
fresh wait. The clocks of a batch PR are removed by the next tick that finds
that PR no longer open. Losing the file otherwise only starts the wait again.
One that cannot be written or removed is named in the watcher's log; while it
cannot be written, the queue waits, but for a failed sync whose clock on file
has already run an hour: that PR is set aside. The clock of a batch's rerun is
an exception to both: without it the batch PR's first clock counts on, or starts
at the next wait where it has none yet, so the wait stays limited. One more file
in `batch-wait/`, that of a rerun GitHub did not answer, does not limit the
batch's wait, and without it no wait changes. Once neither that file nor the
rerun's clock is there, the status file tells the batch as waiting for CI, not
for a rerun. When GitHub accepted a batch's rerun is kept in the file
`base-reruns` (above). It times the grace before that rerun is asked for again,
and keeps the batch waiting, up to its limit, where GitHub refuses that.

Between two ticks, `autopilot watch` checks every 15 seconds whether there is
anything to look at, and only then starts `orch.sh autopilot tick --queue`. That
does the queue's part alone, so a PR is merged within seconds of its CI
finishing instead of on the next tick. The run looks once at each PR that the
last tick, or the last such run, left waiting for its own checks or its
mergeability, a PR just synced and a batch PR included, with one GitHub request
per PR. Checks that are pending or not there yet, and a mergeability GitHub has
not computed, are waited for on. When the checks that count have failed, for a
batch PR once none is pending, or have passed and the mergeability is computed,
or when the PR was closed, pushed to or lost `orch:merge`, the run checks the
approvals and takes the queue's steps at once, as a tick does, and does nothing
else of a tick but to write what they came to in the status file. A PR whose
look failed, or whose look started this, is not looked at again at that head
before the next tick. A pause for GitHub's API limits holds the looks; a usage
limit does not.

After a merge, the same command also looks whether the base has settled, with a
`git fetch` and no GitHub API call. The first run that finds it settled checks
the approvals and takes the queue's steps, once for that merge, so the next PR
is synced without waiting for a tick. This holds also when no PR was waited for
on that base. Until then nothing is synced with the base, and a fetch that fails
is named in the log and tried again by the next run.

What there is to look at, the PRs waited for and the bases that have yet to
settle, is kept in `.orchestrator/autopilot/queue-look` in the main checkout.
The file is there only while there is something to look at, and the watch starts
the command only while the file is there. Losing it only means that nothing is
looked at before the next tick, and one that cannot be written or removed is
named in the log.

Where a scheduler runs the ticks instead of `autopilot watch`, there are no such
looks: the next tick does it all (see **Running it**).

The watcher also writes two files into its clone's `.orchestrator/autopilot/`,
whether or not a dashboard reads them (see **Dashboard**):

- **`status.json`**, the **status file**. Each tick writes it at its start,
  renewing its time, and again at its end: what runs, what needs you, what comes
  next and why it has not started, what the merge queue is doing on each base
  branch and since when, the approved PRs in it and why one is left out, the PRs
  merged in the last 24 hours, the finished PRs without an approval, and any
  limit pause. A tick that a pause ends early writes it too, with the last data
  of what it did not read. As soon as the merge queue has run, in a tick or
  between two, its part and the file's time are written at once, so a tick that
  dies later loses no merge. Kept in this file alone are the list of merges, the
  reasons a batch left PRs out, when each state of the merge queue began, and
  the last data of what could not be read since. A lost file loses these and
  nothing else: how long a state has lasted then counts from the next tick. For
  this file alone the tick lists the `needs-human` issues, and reads the
  comments of those that have changed since it last read them.
- **`history.jsonl`**, the history file: a line for each ended session, with its
  issue, phase, start, end and result. The session's own run adds it, and a tick
  adds the line of a session whose process died. The first tick that finds the
  file missing or not yet filled fills it from the session logs still there,
  keeping the lines it has, and the tick's hourly housekeeping drops lines older
  than a year.

A file that cannot be written is warned about. It stops no tick and no session,
and changes no exit status.

### Setup

Each key is `orchestrator.autopilot.<name>`, read from local git config, then
global git config. A scope git cannot read stops the command with
`cannot read <scope> git config`, never taking a default in its place -
save `autopilot sync-dropped`, whose sync is already pushed: it warns
with that line, takes `auto-sync` as false, and still posts its stop.
`orch.sh autopilot` has no `set` verb, so set one with
`git config orchestrator.autopilot.<name> <value>`, or
`git config --global ...` to apply it in every repo, e.g.
`git config orchestrator.autopilot.permission-mode acceptEdits`.

| Setting | Default | What it does |
| --- | --- | --- |
| `permission-mode` | required, no default: one of `default`, `acceptEdits`, `plan`, `dontAsk`, `bypassPermissions` | The `--permission-mode` every headless session runs in. |
| `cap` | 3 | Sessions that may run at once per repo, sync slots (half of it, rounded down) aside. |
| `handle` | the repo's owner | Who gets @mentioned when it needs you. |
| `rounds` | 2 | Spec review rounds. |
| `budget` | 3 | Review loop iterations. |
| `model` | unset: the session's own default; else one of Claude Code's allowed models, `sonnet`, `opus`, `haiku` or `fable`, or `inherit` | The `--model` the headless phase session runs on. |
| `auto-sync` | `true`: one of `true`, `false` | Turns the tick's look at the PRs of flows at `done` on or off: the sync request on a PR that conflicts with its base, held while the base's CI is failing, the base notice on a failing PR meanwhile, the recovery sync of a failing PR once its base is not failing, the `sync` stop when that sync is refused or does not get through for an hour, and the `ci` stop on a PR that still fails on a base that does not. The PR that repairs a base breakage gets the sync request, the recovery sync and the `ci` stop also while its base is failing, and no base notice (see **Lifecycle**). It skips PRs approved for merging: the merge queue tests them in batches or syncs each in its turn, and files the sync request on one that conflicts with its base, whatever this is set to. |
| `merge-batch` | 20: an integer from 1 to 100 | The most approved PRs the merge queue tests and merges together in one batch PR (see **Lifecycle**). 1 turns batches off: the queue then merges one PR at a time, and a batch PR still open is given up. In a repo that cannot take a batch PR, such as one whose branch protection blocks it, the watcher closes the PR with the reason and merges one PR at a time for 24 hours, then tries a batch again (see **Lifecycle**). Set 1 there to turn batches off for good. |
| `github-reserve` | 20: an integer from 0 to 99 | Percent of GitHub's `core` or `graphql` API limit that must be left for the tick to pick anything up; below it, pickup is paused until that pool's reset, never more than an hour ahead. 0 turns the early pause off. |
| `base-breakage` | `file`: one of `off`, `file`, `fix` | What the tick does when the CI of a base branch it watches fails (see **Lifecycle**). `file` reruns its failed GitHub Actions jobs once per failing stretch and files one issue labelled `base-broken` when that does not help. `fix` does the same and gives the issue `orch:spec`, so that autopilot starts on it at once. `off` reruns and files nothing, and reads a base branch's CI for this only while a `base-broken` issue for it is open, which it still closes or stops once the base is green. |
| `effort` | unset: the session's own default; else one of Claude Code's allowed efforts, `low`, `medium`, `high`, `xhigh` or `max`, or `inherit` | The `--effort` the headless phase session runs on. |

`rounds` and `budget` are only the defaults a hand-labelled issue's minimal
plan comment gets; that of a base breakage's issue always gets 1 round and a
budget of 3. `autopilot tick` and `autopilot watch` refuse to start on a
`rounds` or `budget` that is not a positive integer. A flow started at the
planning close runs the `Rounds` and `Budget` its plan's `## Autopilot` block
sizes from the planned scope. Its first review loop runs that budget; a loop
after a bounded stop runs one the driver sizes from what the last loop left,
never more than it, except that a loop with something to fix runs at least 2,
unless the human's reply names one.

`model` and `effort` are validated against the agent setting's Claude Code
allowed lists; unset or `inherit` passes no flag. The cascade: an agent role
left at `inherit` inherits the phase session's model and effort.

`orch.sh autopilot show` prints each setting's value and source. A headless
session cannot answer a permission prompt, so the permission mode decides what
it may do unattended.

#### The container

`docker/` ships a container that runs the watcher for one repo, isolated from
your machine: headless sessions run in `bypassPermissions` there, and the
container is the boundary. Copy `docker/.env.example` to `docker/.env`
(gitignored), fill it in, and run `docker compose up -d` from `docker/`
(`docker/compose.yaml`). The host's `~/.claude` is never mounted.

- **Claude credential**, one of: `CLAUDE_CODE_OAUTH_TOKEN`, from `claude
  setup-token`, bills to a Claude subscription; `ANTHROPIC_API_KEY` bills to
  API usage.
- **`GH_TOKEN`**, used for `gh` and for `git push` over HTTPS. Use a
  fine-grained personal access token scoped to the one repo, with actions,
  contents, issues and pull requests read/write. Rerunning a failing base
  branch's jobs, or those of a failed merge batch, needs the actions permission;
  without it GitHub refuses the rerun. The issue filed for a breakage then says
  so, and a batch is split at its first failure. Merging approved PRs needs the
  contents permission. A PR that the base branch's protection blocks is never
  merged, even where the token's owner is exempt from it. A PR that changes
  workflow files is never part of a merge batch, and merging it alone needs
  workflows read/write too; without it GitHub refuses the merge and the PR is
  set aside.
- **`REPO`**, as `owner/name`, or `host/owner/name` on another GitHub host. The
  container refuses to start, with an `orch:` line per missing variable in
  `docker compose logs`, when `REPO`, `GH_TOKEN` or both Claude credentials are
  missing. A `REPO` of any other form, such as a clone URL or a bare repo name,
  is refused there too, before anything is cloned: a clone URL's line names the
  value to set where one can be named, any other line gives the accepted form,
  and a URL is never printed, as it may carry a credential. No value is named
  for a URL whose repo name cannot be read, or holds anything but the characters
  a GitHub host, owner or repo name can hold - one with a query, a fragment or
  an `@` in its path, say.
- **Optional:** `ORCH_GIT_NAME` and `ORCH_GIT_EMAIL` (commits default to the
  token owner's login and GitHub noreply address); `ORCH_PERMISSION_MODE`
  (default `bypassPermissions`); `ORCH_<NAME>` for every other setting in the
  Setup table above, the name upper-case with each `-` as `_` (`orch.sh
  autopilot settings` lists them), written to the matching
  `orchestrator.autopilot.<name>` key; `ORCH_PARALLEL`, the parallel cap
  (default 3), written to the global `orchestrator.parallel` key that
  `orch.sh parallel show` reads. A set `ORCH_PARALLEL` that is not a positive
  integer refuses the start with an `orch: environment:` line.
- **Models:** `ORCH_MODEL` and `ORCH_EFFORT` set the headless phase session's
  model and effort (`orchestrator.autopilot.model` / `.effort`).
  `ORCH_MODEL_<ROLE>` and `ORCH_EFFORT_<ROLE>`, with the role upper-case
  (`IMPLEMENTER`, `LENS`, `REVIEWER`, `FIXER`, `CLOSER`, `RESOLVER`,
  `AUDITOR`), set that role's agent setting, written with `orch.sh agent set
  <role> --model|--effort <v> --global`. A role left unset inherits the model
  and effort of the session that starts it, so `ORCH_MODEL` alone moves every
  role whose model is unset,
  `ORCH_EFFORT` likewise, and a role variable overrides it.
- **Unset clears:** `docker/.env` is the one source of truth. Every setting in
  the Setup table has an `ORCH_<NAME>` variable; that variable, `ORCH_PARALLEL`
  and every role variable, unset or empty, clears its global key at each start
  (the permission mode defaults to `bypassPermissions` instead),
  so a line deleted from `.env` takes effect after `docker restart`. Local
  `orchestrator.autopilot.*`, agent-setting, `orchestrator.parallel` and
  `user.name`/`user.email` keys in the clone are removed at each start, so they
  cannot override `.env`.
- **Validated at startup:** once the clone exists, the entrypoint writes these
  keys inside it and runs `orch.sh autopilot show`. Any refusal exits non-zero
  with its `orch:` line, so a typo fails `docker compose up` and never runs the
  watcher. A refused start keeps what it already wrote; the next start, with
  `.env` fixed, writes or clears every key again.

The repo is cloned into a named volume on first start and reused after, so
side checkouts, flow state, logs and the watcher's status and history files
survive a restart and a rebuild. Every start, the first included, confirms the
clone's origin as `REPO`. A clone whose origin is another name - another repo, a
renamed repo's current name, or `owner/name` where `REPO` spells out
`github.com/owner/name` - is refused, not repaired, and kept: set `REPO` to the
value the line names to use that clone, or, for a different repo, remove the
repo volume (`docker compose down -v`) or run a separate compose project
(`-p <name>`). Docker keeps a volume that the dashboard still mounts: take the
dashboard down first (see **Dashboard**).
A clone is reused only once it is known to be finished: the
entrypoint records a finished clone with an `orchestrator-clone-finished` file
in its `.git`, and a volume cloned before that file existed counts as finished
when its HEAD names a commit and its `.git` holds an index. A start that finds
an unfinished clone - one a container stop or restart cut short during the
first clone - logs `clone: <dir> holds an unfinished clone - cloning it
again`, empties the clone directory and clones the repo again; one whose
directory cannot be emptied is refused with a line naming the volume removal.
The emptying deletes the `.git`'s index first and the `.git` last, so an
emptying cut short after its first deletion leaves a `.git` with no marker and
no index, which the next start reads as unfinished and clones again.
A start that cannot tell whether a clone is finished empties nothing and is
refused: the clone directory's `.git`, a marker, or an older volume's index
that it cannot test for any reason but its absence with `clone: cannot read
<path>`, and a git failure reading an older volume's HEAD with `clone: cannot
read the git state of <dir>; <git's reason>`. A clone directory with no `.git`
that cannot be listed is refused with `clone: cannot read <dir>`, never cloned
into.
Session logs stay
where the watcher writes them, under `.orchestrator/autopilot/logs/` in that
volume, and the watcher deletes those last modified more than 14 days ago. The
history file, `.orchestrator/autopilot/history.jsonl`, keeps each session's
times and result for a year, so they outlive the logs. At most once an hour the
watcher also sweeps finished side checkouts, as `/orchestrator:finish` does:
each has its flow archived, its worktree removed and its local branch deleted.
The watcher's stderr is the container's output, shown by `docker compose logs`.

The image runs `tini` as PID 1, with the watcher as its only child. tini reaps
the orphaned processes reparented to it, such as finished session wrappers and
their descendants, so they never pile up as zombies, and it forwards `docker
stop`'s SIGTERM to the watcher, which ends the watch as before. A container
built before this change has no tini: the change applies only once the
container is recreated (`scripts/autopilot-up.py`), and recreating it kills its
running sessions, so do it between flows.

The image also holds Python 3.9, the plugin's minimum version, with the test
tools, in a venv at `/opt/orch-dev-3.9`. Only this repo's own full verification
uses it, and it is not on `PATH`: `python3` stays the container's own Python for
the watcher, the plugin and every other repo's work.

For a repo whose tests need a toolchain, set `EXTRA_APT_PACKAGES` in the
repo's env file (`docker/.env`, or `docker/.env.<name>`) to a space-separated
list of apt packages, e.g. `EXTRA_APT_PACKAGES=python3 make`. It is read when
the image is built, so a change takes effect only with `docker compose up -d
--build`; plain `up -d` reuses the built image.

For a toolchain apt lacks, or has at the wrong version, set
`EXTRA_BUILD_COMMAND` in the same env file to a shell command the image runs as
root once the base tools are installed, e.g.:

```sh
EXTRA_BUILD_COMMAND='curl -LsSf https://astral.sh/uv/install.sh | env UV_INSTALL_DIR=/usr/local/bin sh'
```

Prefer `EXTRA_APT_PACKAGES` for plain apt packages. The command is a build arg
like `EXTRA_APT_PACKAGES`, so it survives `scripts/autopilot-up.py` and plugin
updates. Notes:

- Install into a system path such as `/usr/local/bin`: the command runs as
  root, and anything under root's home is invisible to the `orch` user at
  runtime.
- It runs under `bash -eo pipefail`, so a failing command, including the
  upstream half of a pipeline, fails the build with `build failed:
  EXTRA_BUILD_COMMAND`.
- A change takes effect only with `docker compose up -d --build` (or
  `scripts/autopilot-up.py`).
- Single-quote a value containing `|`, `#` or double quotes; a single-quoted
  value cannot itself contain a single quote.

Run one compose project per repo, each with its own env file, clone and
pidfile: `ORCH_ENV_FILE=.env.<name> docker compose --env-file .env.<name> -p
<name> up -d --build` (`ORCH_ENV_FILE` defaults to `.env`). Both flags:
`ORCH_ENV_FILE` gives the container its settings, `--env-file` gives the build
its args. Without `--env-file`, the image is built with `docker/.env`'s
`EXTRA_APT_PACKAGES` and `EXTRA_BUILD_COMMAND`, not the project's own. Name
each env file `docker/.env.<name>`, beside `.env`: `.env` and `.env.*` (and
`.claude/settings.local.json`) are gitignored and kept out of the image at any
depth, so an env file named or kept elsewhere would hold tokens that can be
committed or baked into the image.

**Updating the plugin.** The plugin is baked into the image at build, so a
container does not see a newer plugin until it is rebuilt. Pull the checkout
and run `scripts/autopilot-up.py`: it brings up `docker/.env` as
the default project and each `docker/.env.<name>` as project `<name>` (never
`.env.example`; a `docker/.env.default` is refused with a failed line of its
own, since `default` means `.env`, and so are a `docker/.env.dashboard`, since
`dashboard` means the dashboard, and a `docker/.env.orch-dashboard`, since that
is the dashboard's own project), creating a project not yet created and
rebuilding one that exists, so it is also how a new project starts. Name
projects to limit it (`scripts/autopilot-up.py work`; `default` means
`.env`). `--fresh` builds
with `--pull --no-cache`, refreshing the base image and Claude Code too;
without it the build cache is used and only the plugin changes. It builds a
project's image first, then checks whether the project is busy, then
recreates its container with `up -d`, so a pickup the watcher starts while the
image builds is seen by the check. A project whose container is running a
phase session, or a pickup in progress, is skipped and reported as busy: its
image is built, but its container is not recreated;
`--force` recreates it anyway and says what it killed. A project whose busy
state cannot be read - a failed `docker compose ps -q` or a failed probe - is
skipped as `busy: unknown` unless `--force`; a failed `docker compose ps -a -q`
does not skip it, and its outcome reads `rebuilt`. It prints an `engine:`
line, then one line per project with the outcome and the plugin version and
commit baked in, keeps going past a failed project, and exits non-zero when
any failed. It warns, but does not refuse, when the checkout has uncommitted
changes, since the build context is the working tree. After a project's
successful build, whether its container was then recreated, the project was
skipped, or its up failed, the script removes each image the project used
before (the one its tag named and the one its container ran) that neither its
tag nor a container of the project uses any more. So a busy project's container
keeps its image until a later run recreates it, and a failed build removes
nothing. The removal is never forced: Docker's refusal, for an image another
container still uses, is a `warning:` on stderr and changes neither the
summary line nor the exit status. An old image Docker already
removed itself, as the build does on Docker's containerd image store, is skipped
without a removal or a warning. It never prunes the build cache or
other images, which your own Docker builds share. To reclaim that space by hand,
run `docker builder prune` (build cache) and `docker image prune` (dangling
images, including those left by rebuilds before this change). A recreated
container keeps its claim identity in the repo volume, so its watcher stops a
killed phase's issue as a failure; claims left by containers recreated before
#1603 carry another identity, and `/orchestrator:health` reports them with
their release command.

While `docker/dashboard.env` exists, a run with no names brings up the
**dashboard** too, after the autopilots, and prints a summary line for it like
theirs. The name `dashboard` brings it up alone, or beside the autopilots named
with it (`scripts/autopilot-up.py work dashboard`). It mounts the repo volume of
every autopilot whose env file and volume exist, whichever were named. It runs
no session, so it is never busy and `--force` makes no difference to it;
`--fresh` applies to its build. A dashboard that fails gives a `failed` line and
a non-zero exit, and changes nothing for the autopilots: a failed build, or
volumes Docker cannot list, leave a running dashboard as it was, and after a
failed start the next run tries again. Without `docker/dashboard.env` there is
no dashboard: naming it fails, and one still there is left alone, with a
`skipped` line that says how to remove it.

On Windows, run `python scripts/autopilot-up.py` from PowerShell with
Windows' own Python, or the same command inside WSL. Under WSL, turn on Docker
Desktop's WSL integration for that distro: its `docker` then drives the same
Docker Desktop engine PowerShell does, so the script rebuilds the containers
you started from PowerShell. A
Docker Engine installed inside the distro is a separate engine with its own
volumes: the script would create fresh containers there, so check the `engine:`
line it prints first.

#### The host alternative

Without Docker, run scheduled one-shot ticks of `orch.sh autopilot tick`
instead of a watcher process. This gives no isolation: headless sessions run
with your files, credentials and settings, so pick the permission mode with
that in mind. A fine-grained token that `gh` uses there needs the permissions
listed for `GH_TOKEN` above. A systemd user unit and timer
(`~/.config/systemd/user/`), with `<repo>` your clone and `<orch.sh>` its path,
as `autopilot-tick.service` and `autopilot-tick.timer`:

```ini
[Service]
Type=oneshot
WorkingDirectory=<repo>
ExecStart=<orch.sh> autopilot tick
```

```ini
[Timer]
OnUnitActiveSec=60
OnBootSec=60
[Install]
WantedBy=timers.target
```

Enable it with `systemctl --user enable --now autopilot-tick.timer`. Or a cron
line:

```
* * * * * cd <repo> && <orch.sh> autopilot tick
```

### Running it

Run `orch.sh autopilot watch [--every <seconds>]` (60 seconds by default), or
have a scheduler (cron or similar) call `orch.sh autopilot tick`.

`autopilot watch` waits `<seconds>` from the end of one tick to the start of the
next. In that pause it checks every 15 seconds whether the last tick or look
left anything to look at, and starts `orch.sh autopilot tick --queue` only where
one did: that looks at the PRs the merge queue waits for and at the bases yet to
settle after a merge (see **Lifecycle**). While the queue waits for nothing, no
process is started between two ticks. It never runs two at once, nor one beside
a tick: one that takes longer than the pause delays the next tick until it has
ended. One that fails is named in the watcher's log and the watch goes on. The
15 seconds are not a setting, and with `--every` at 15 or below there are no
looks. A scheduler that runs the ticks gets none either, so there the queue
moves only on a tick. Stopping the watch also stops the tick or the look it is
running. The watch reads where the main checkout is once, as it starts, and
exits with an error where it cannot. Restart it after moving the main checkout:
until then its ticks go on, but there are no looks.

The **pickup rule**: open, neither `orch:running` nor `needs-human`, and either
a phase label other than `orch:done` with no open blocker, or `orch:done` with a
sync request, while no limit pause holds. The issue of a base breakage is taken
before all others. An issue at the review phase also waits while both its PR's
CI and the base branch's are failing, except for the PR of that base's open
`base-broken` issue (see **Lifecycle**).

### Dashboard

The dashboard is a read-only web page over every autopilot container on one
machine. It runs in a small container of its own and reads the status files,
histories and session logs in the autopilots' volumes. It is off until you turn
it on, and does not show a watcher that runs outside a container.

**Turning it on.** In the plugin checkout, copy `docker/dashboard.env.example`
to `docker/dashboard.env` (gitignored, and kept out of the images), then run
`scripts/autopilot-up.py`. That also updates the autopilots, which write the
files the page needs from this version on. The page is then at
<http://localhost:8787>. The settings file may stay empty. It can set:

- **`ORCH_DASHBOARD_PORT`**, the port on this machine (default 8787).
- **`ORCH_DASHBOARD_NAME`**, one more host name the page answers to, such as the
  machine's short name in the tailnet. It answers to `localhost`, `127.0.0.1`
  and names ending in `.ts.net` anyway, and refuses any other. This changes
  which name is answered, never who can reach the port.

A change takes effect at the next run of the script, with no names or with
`dashboard`. So does a new autopilot: it appears once its volume exists and such
a run has mounted it.

**What it shows**, from top to bottom, all repos mixed:

- **Repos**: a row with one small button per repo: a mark, its name and only
  what is not normal. A dot marks a repo that is fine; a triangle, in red, one
  whose watcher does not report, that needs an update or that has a file that
  cannot be read, and the button says which. A watcher whose status file is
  older than three minutes counts as not reporting. "Needs an update" means that
  there is no status file yet, or that a file has a format the dashboard does
  not know: update that autopilot, or the dashboard if it is the older one. A
  limit pause, old or missing data on pauses, and how many releases the repo is
  behind stand beside the name without the triangle. The owner is part of the
  name only where two repos would otherwise have the same one. Tap a repo to
  narrow the page to it and to open a card with its full name, its state, its
  limit pauses, its plugin version and the newest one; tap it again to show all.
  Tap the version of a repo that is behind to read what is new since.
- **Usage**: one line with how much of the weekly Claude usage is spent and when
  it resets, from the newest reading in any session log. It shows the reading's
  age when that is more than an hour, and is left out when there is no reading.
- **Needs you**: each question, reply and stop, linked to its comment on GitHub.
  You answer there; a replied one stays until `needs-human` is taken off.
- **Running now**: each session's issue, its flow's time so far in total and per
  stage, the tickets being built and the current step. Tap the step for the last
  20.
- **Merging**: first the work under way on each base branch: a batch, as "Batch
  of 16", or a single PR by its title, with its state in words and for how long,
  such as "waiting for CI, 2 min". So a slow queue can be told from a stopped
  one. Tap a batch for its PRs. Where the state is of the base branch itself,
  the line names that branch, such as "main: held, its CI is failing: pytest, 12
  min". While a failed batch is being split to find the PR at fault, the line
  says so before the state. A base the queue has nothing under way on has no
  line, and one the watcher could not judge, as over a failed read, keeps its
  last. Then the other approved PRs in the merge queue, in the order the queue
  will take them, each linked, and with the reason where one was left out of the
  batch: it conflicts with the base, and whether a session is resolving that; a
  failed batch is being split and the PRs under test go first; it conflicts with
  a PR of the batch; its own checks had failed, were still running or were
  missing; it changes workflow files; the batch is full; its issue was claimed
  or in a session; it could not be read; its base had its commits already; or it
  was approved after the batch was built. A conflict with the base and the split
  are as they are now, the others as they were when the batch was built. A PR
  that waits behind a single PR shows only the first two. More than five are
  folded behind a line that gives their number: tap it for the list. A PR whose
  issue carries `needs-human` is under **Needs you** alone. Then how many PRs
  the watcher merged in the last 24 hours and when the last one was. Tap that
  line for the list, the newest first, each PR linked and with its time. A PR
  you merge by hand is not counted. The last line says how many finished PRs
  wait for your approval: the open PRs, drafts aside, of finished flows that
  carry neither `orch:merge` nor, on their issue, `needs-human`. Tap it for
  their links, the oldest issue first. The section is hidden while there is
  nothing to show.
- **Up next**, with the reason each has not started.
- **Done in the last 24 hours**: each flow whose PR became ready, with its total
  time, the time per stage and how much of the total was waiting, when that is
  more than five minutes. Every other session that ended in that time follows,
  with its result.
- **Typical times**: for each repo, the median time per stage and in total over
  the flows done in the last 30 days, and the time the slowest tenth exceeds. It
  takes at least five such flows.

The page asks for new data every 10 seconds while it is visible, and can be
added to a phone's home screen.

**What it can reach.** The page changes nothing: the server answers only reads,
and its container mounts the volumes read-only. That container holds no GitHub
token, no Claude credential and no autopilot's env file. Its port is published
on the machine's loopback address only, so neither your local network nor the
internet reaches it. Its one outside connection reads the plugin's public
changelog, without a token and at most once an hour. It has no login: whoever
reaches it can read issue titles and the sessions' last steps.

**On your phone and other PCs, with Tailscale.** `tailscale serve` makes the
page available to the devices of your tailnet. The plugin never runs it; set it
up once by hand:

1. Install Tailscale on the machine that runs the dashboard and on each device
   that is to open it, all in the same tailnet.
2. Enable HTTPS for the tailnet: on the **DNS** page of the Tailscale admin
   console, turn on MagicDNS, then **HTTPS Certificates**. The machine's full
   name then appears in a public certificate log, so rename the machine first if
   its name should not.
3. On the machine that runs the dashboard, run:

   ```sh
   tailscale serve --bg 8787
   ```

   Give your own port if you set one. On Windows with Docker Desktop, run it in
   PowerShell on Windows itself, with Tailscale for Windows, never inside WSL:
   Docker Desktop publishes the port on Windows' loopback address, also when the
   up script ran in WSL. On Linux it may need `sudo`.
4. Open the address it prints, `https://<machine>.<tailnet>.ts.net`, on the
   other device. `tailscale serve status` prints it again.

With `--bg` it keeps serving after the terminal closes and after a restart.
Every device your tailnet's access rules let reach this machine can open the
page, whoever uses it. Do not use `tailscale funnel`, which would open the page
to the whole internet. To undo the `serve` command, run on the same machine:

```sh
tailscale serve --https=443 off
```

After a change of `ORCH_DASHBOARD_PORT`, run the `serve` command again with the
new port.

**Updating it.** Pull the checkout and run `scripts/autopilot-up.py`, as for the
autopilots (see **Updating the plugin** under **The container**), or
`scripts/autopilot-up.py dashboard` for the dashboard alone. Its own version is
at the foot of the page.

**Removing it.** Undo `tailscale serve`, delete `docker/dashboard.env` so that
the next run does not bring the dashboard back, and run, from any directory:

```sh
docker compose -p orch-dashboard down --remove-orphans
```

The autopilots' volumes are not the dashboard's own, so this never removes one,
not even with `--volumes`. `docker image rm orch-dashboard-dashboard` removes
its image. To remove only an autopilot's volume, which Docker refuses while the
dashboard mounts it, run the `down` command above, remove the volume, and bring
the dashboard up again with `scripts/autopilot-up.py dashboard`.

### When it needs you

It stops for these things, in two kinds.

Stops that ask a question:

- a **fundamental item** in the spec review;
- a review-loop bounded stop that needs the human: a spec question, CI
  unreachable, a failed base sync, known items not built, or a CI failure
  needing a decision. A failure in code the change does not touch needs one
  only when the base's CI does not explain it: an inherited failure asks nothing
  short of the third bounded stop in a row (see **Review**).

Each posts a **question comment** that @mentions the handle and adds
`needs-human`. `/orchestrator:questions` gathers the pending questions and
replies for you. Or reply in one comment like
`1: A, 2: recommended, 3: <free text>`
(`all: recommended` accepts everything), then remove `needs-human`. The next
tick picks the issue up again, and a review-loop stop starts another loop with
a budget the driver sizes from what the last loop left. A bounded stop that
asks nothing is an automatic re-entry (ADR-0059): no `needs-human`, nothing to
reply to.

Stops that only report (no reply format applies; fix what the comment names,
or accept it, then remove `needs-human`):

- a failed session, which is never retried except a limit stop: a usage-limit
  stop labelled `orch:limited` (removing the label starts the phase again),
  and a GitHub API rate limit stop, which adds no label and is picked up
  again by the next tick after the reset;
- a sync refusal; removing the label lets the refused phase be picked up
  again;
- a sync session's own failure, which keeps `orch:sync`; removing the label
  retries the sync. A session that had already pushed leaves an approved PR
  with a commit its approval does not cover, so the approval is withdrawn too
  (see below). Commits pushed to the PR branch by someone else are taken
  in and are no failure by themselves. What can still fail is a merge in
  progress of some other branch, a dirty tree, a failed fetch, a merge git
  could not start, a push git rejects for another reason (permissions, branch
  protection, a hook), a conflict a resolver could not settle or a fourth
  one in the same sync, a branch that kept moving on `origin` through every
  retry, and a branch rewritten on `origin`. For a rewritten branch, first run
  one of the two commands the comment gives, in the side checkout, to keep
  either version: until then every retry stops the same way. A merge of the
  base or of `origin`'s copy left in progress is resumed by the retry; commit
  or abort any other one first;
- a recovery sync that was not made: the watcher's own sync of a failing PR of a
  flow at `done` (see **Lifecycle**) was refused, for one of the reasons above
  or because this host has no side checkout for the issue, or that checkout is
  on another branch than the PR's or records another base; or for an hour no try
  got through, such as when `origin` cannot be reached, counted from the first
  of a run of failed tries, one more than an hour after the last failed one
  starting it again. This `sync` stop has no `orch:sync`, since no session was
  asked for, and its comment gives the reason. Removing the label has the next
  tick try the sync again, at the same head commit too, for as long as the PR is
  due for one;
- a dropped intent after a pushed sync: a resolver of the sync dropped an
  intent. Removing the label accepts the drops (restore a rejected one on the
  branch first). A PR approved for merging then goes on in the merge queue and
  is merged; restoring an intent withdraws the approval, so approve the PR again
  after that. On any other PR no session starts at once: with `auto-sync` on,
  the watcher follows up on it as on any other PR of a flow at `done` (see
  **Lifecycle**), with a new sync request once it conflicts with its base and
  the base's CI is not failing, and with a base notice, a recovery sync or a
  `ci` stop while its checks fail. The PR that repairs a base breakage gets the
  sync request also while its base is failing, and no base notice.
  `orch.sh autopilot sync <issue>` syncs now; with `auto-sync` off, run that
  command to sync again;
- a **merge stop**: the merge queue set an approved PR aside, because its checks
  failed, a wait on it ran too long (see **Lifecycle**), it has no checks at
  all, it could not be synced with its base, the base's protection blocks its
  merge, or GitHub refused the merge, for example because the repo allows no
  merge commits. The comment on the issue names the failed or pending checks,
  says that the queue needs CI or that the protection blocks the merge, or gives
  the sync's or GitHub's reason. `orch:merge` stays on the PR, and the queue
  goes on with the others. Only a PR that has its turn alone is set aside. A
  batch PR makes no stop: one that fails is split until the PR at fault has its
  turn alone and gets this stop, which ends the split (see **Lifecycle**), and
  for one that the repo does not take see below. Removing the label tries the PR
  again. When the fix is a new commit on the PR, approve it again with
  `orch.sh autopilot merge <issue>`, which also removes the label;
- a **`ci` stop**: the PR of a flow at `done` fails its checks although its base
  branch does not, so the failure is the PR's own, or comes from combining the
  PR with its base. The comment on the issue names the PR, the failed checks and
  the base commit the PR was tested with, and says that this commit passed its
  CI, that the base runs none, or that the commit's CI is not known. The PR that
  repairs a base breakage gets this stop also while its base is failing: its
  checks either are not repaired yet or fail because of the PR itself, and the
  comment says instead that the base's CI was left out of account. The watcher
  stops at most once for the same head commit and reruns no check of a PR: push
  a fix, or rerun the checks on GitHub when they look flaky, then remove the
  label;
- a **base stop**: the base branch of an open `base-broken` issue is green
  again, and work on the fix has started. The comment on the issue names the
  green commit. Close the issue to end the work, or remove the label to carry on
  with it. At `done`, approving the PR for merging with
  `orch.sh autopilot merge <issue>` removes the label too. The watcher stops
  once per issue, and not while a session runs or when the PR is approved for
  merging already.

A **base breakage** comes to you as an issue of its own, labelled `base-broken`:
the CI of a base branch fails, and one rerun did not help (see **Lifecycle**).
Add `orch:spec` to it to have autopilot prepare the fix, before its other work,
unless `base-breakage` is `fix`, which adds it already, or fix the base by hand.
Once the base is green, the watcher closes the issue when no work on it has
started, and otherwise makes a base stop. Close the issue yourself to have the
watcher leave this breakage alone: nothing more is rerun or filed for that base
until it has been green again.

A batch PR that the repo does not take asks nothing of you: the protection
blocks it, it gets no checks, or GitHub refuses to open or to merge it. The
watcher closes it with a comment that gives the reason, or only logs the reason
when the PR could not be opened, and merges one PR at a time into that base for
24 hours before it tries a batch again (see **Lifecycle**). In such a repo you
see one closed batch PR a day for as long as that lasts. Set `merge-batch` to 1
to turn batches off for good.

A merge approval can also come back to you. The watcher then posts one comment
on the PR and removes `orch:merge`; the issue's labels stay as they are, and
adding `orch:merge` again approves the PR again.

- **Returned**: the approval cannot count. The PR is not an autopilot flow's,
  its issue is closed or not at `orch:done`, it is a draft, or the label was
  added by someone without write access. The comment gives the reason.
- **Withdrawn**: the PR's head is no longer the approved commit. The comment
  @mentions the handle and lists the commits the approval does not cover. It
  says so when the branch was rewritten, and names both commits when GitHub
  cannot compare them. An issue that waits for you with `needs-human` does not
  stop this; one that is claimed or at `orch:running` does, until its session
  ends.

### Steering

- Relabel the issue one phase back to redo that phase.
- Add `orch:spec` to an open `base-broken` issue to start its fix.
- Close a `base-broken` issue to handle that breakage yourself. The watcher
  reruns and files nothing more for it, and reports the next one after the base
  has been green (see **Lifecycle**).
- Approve a finished flow's PR for merging by adding the `orch:merge` label to
  the PR, or with `orch.sh autopilot merge`. The approval covers one commit,
  the PR's head when it is recorded in a comment on the PR. The command records
  it at once. For a label added by hand the next tick does, or the merge
  queue's run between two ticks when one comes first, so a push before that is
  approved too. The approval counts only when the person who added the label has
  write access. The watcher then merges the PR when its turn comes in the merge
  queue, together with others in a batch PR or alone (see **Lifecycle**). The
  batch PR needs no approval: leave it to the watcher.
- Removing `needs-human` after a `ci` stop starts nothing by itself: the watcher
  does not look at that head commit again. A new commit on the PR is looked at
  afresh, and stopped again when it fails too.
- Withdraw an approval by removing `orch:merge`. When the label is added again,
  the approval is recorded afresh at the head the PR then has.
- A session that stops on Claude Code's usage limit pauses new pickups until
  the reset time. A GitHub API rate limit, hit by a tick or a session, pauses
  the whole tick (it writes its status file and does nothing else, not even
  closing merged PRs) until the limit's reset - a reset recorded never more than
  an hour ahead, since GitHub's limits reset hourly; one found further out is
  cut to an hour from the read that finds it. The same limit met by the
  wrapper's own steps before a session starts (the start-up read and the review
  budget record) releases only the claim: the phase is picked up again after the
  reset. The early GitHub pause acts before any limit is hit: a tick that finds
  `core` or `graphql` with less than `github-reserve` percent of its limit left
  pauses pickup until that pool's reset, cut to an hour from the read when it is
  further out, its note naming the pool. The tick's rerun of a failing base
  branch's jobs, the issue it files, closes or stops for a base breakage, its
  checks of merge approvals and the merge queue wait for both GitHub pauses, but
  not for a usage limit's.
  A failed read of the limits pauses nothing. The session log records how much
  `core` and `graphql` usage the session changed.

### Hand-labelled issue

A human may give an issue a phase label by hand instead of using the planning
close. Its plan comment is the minimal one, and its body is reviewed as it
stands. With an open blocker it waits like any other issue. The plan comment
gives the repo's `rounds` and `budget`, but for a base breakage's issue 1 round
and a budget of 3, also when the watcher itself added the label.

### Autopilot and doctor

`orch.sh doctor` flags a phase label that disagrees with the phase this
checkout's (or a side checkout's) flow state last moved to, and other claim
identities' old claims. It also warns about this clone's claims whose process is
gone; `orch.sh autopilot tick` clears them. A claim whose stop cannot land - say
its issue was deleted or transferred while its session ran - costs the tick only
that issue: the tick warns, naming the issue, leaves the claim held and goes on,
and the next tick tries it again. For an issue gone for good the warning names
the claim ref on origin, `refs/orch/claims/<n>`, to delete by hand; until then
the claim holds one cap slot. A stop that meets a GitHub API rate limit ends the
tick there with exit 0.

### Autopilot commands

| Command | What it does |
| --- | --- |
| `orch.sh autopilot show` | Print the settings, each with its source. |
| `orch.sh autopilot settings` | Print the setting names, one per line, in the order `show` lists them; reads no config and validates nothing. |
| `orch.sh autopilot start <issue> <plan-file>` | Post the plan comment and add `orch:spec`; prints the comment's URL and the label added on success, then `waits for #<m>,...` when the issue has open blockers; nothing on stdout on a failure. Refuses issues that wait for each other, naming the chain, with nothing posted. |
| `orch.sh autopilot candidates [<n>... \| --all \| --limit <k>]` | List, one line per issue, whether a quick autopilot may send it (`eligible none`, `move` or `override`) or why not (`skip <reason>`). A number that is no issue, a PR's included, is `skip missing`. A blocked issue stays eligible, and its line ends in its open blockers (`6522 eligible move waits #6521`). Writes nothing. |
| `orch.sh autopilot watch [--every <seconds>]` | Run the watcher, a tick every `<seconds>`, with `tick --queue` every 15 seconds between two ticks while there is something for it to look at. |
| `orch.sh autopilot tick` | Run the watcher once. |
| `orch.sh autopilot tick --queue` | Between two ticks, look at the approved PRs and batch PRs the last tick left waiting for their CI or mergeability, and with a `git fetch` at the base branches that have yet to settle after a merge, and run the merge queue alone where a PR is ready, failed or changed, or a base has settled. Makes no GitHub call when no PR is waiting and no base has settled. |
| `orch.sh autopilot questions` | List the repo's open `needs-human` autopilot issues: issue, kind (`question`, `replied` or `stop`), phase (`sync`, `merge` or `ci` for a stop at `orch:done`, `base` for a base stop at any phase) and comment URL. |
| `orch.sh autopilot reply <issue> <file>` | Post `<file>` as a comment, then remove `needs-human`; refused unless the label is on and no reply follows the newest question (a re-entry comment is no reply). |
| `orch.sh autopilot resume <issue>` | Remove `needs-human` from the issue, nothing else. |
| `orch.sh autopilot merge (<n>... \| --all)` | Approve autopilot PRs for merging, each `<n>` an issue or a PR number, `--all` every eligible PR of an `orch:done` issue without `needs-human`: add `orch:merge` to the PR, post the approval record naming its head, and remove a `needs-human` a merge, sync, `ci` or base stop left. One line per PR; a PR that cannot be approved is refused with its reason, and exits 1 without stopping the others. |
| `orch.sh autopilot merge-candidates [<n>... \| --all]` | List, one tab-separated line per PR, the issue, the PR, `eligible`, `approved` or `skip <reason>`, and the CI verdict. With no argument, every `orch:done` issue's. Writes nothing. |
| `orch.sh autopilot sync <issue>` | Add `orch:sync` to an `orch:done` issue, asking the next tick to sync its PR with the base branch. |

The rest (`active`, `rounds`, `budget`, `run`, `ask`, `answer`, `reenter`,
`sync-finish`, `sync-dropped`, `sync-fail`) are called by the sessions
themselves.

## Hosts

The plugin runs on Claude Code, the Junie CLI, and the Antigravity CLI;
Junie's setup is in [docs/junie/README.md](junie/README.md), Antigravity's
setup is in [docs/antigravity/README.md](antigravity/README.md), and
[docs/host-capabilities.md](host-capabilities.md) maps each capability to
each host.

Doctor reports the host it detects and the capabilities that host lacks
(from [docs/host-capabilities.md](host-capabilities.md)). It reads Claude
Code from `CLAUDECODE` or `CLAUDE_PLUGIN_ROOT`, Junie from `JUNIE_SHIM_PATH`
(set in Junie CLI's agent shell) or `JUNIE_EXTENSION_ROOT` (set for extension
hooks), and Antigravity from `ANTIGRAVITY_AGENT` or
`ANTIGRAVITY_CONVERSATION_ID` (set in `run_command` shells); set
`ORCHESTRATOR_HOST=claude`, `junie`, or `antigravity` where none reaches the
shell. Install the whole plugin, not just its skills: every skill runs
`scripts/orch.sh`.

The hooks are one set of Python modules, `orch.hooks`, run by
`scripts/orch_py/hook.py <hook>`. Claude Code and Junie read
`hooks/hooks.json`; Antigravity reads only a `hooks.json` at the plugin root,
in its own format, whose lines add `--host antigravity` so the hooks read
`agy`'s payload and write its output shapes (ADR-0072). On Antigravity the
edit guard arms, and the planning message, paste guard and `run_command`
guard run, wherever the plugin's hooks load: through T3 Code, only from a
workspace install at `.agents/plugins/orchestrator/`.

## Activation

A `PostToolUse` hook on `Skill(orch-interview)`, and on the
`mattpocock-skills` entry points named above when they are installed, starts
a planning session. It delivers its message once per session, at the first
planning load that delivers it: one whose working directory is inside a git
repository. A load that sends nothing writes no marker, so on Claude Code and
Antigravity it does not arm the edit guard (on Junie the guard never arms,
ADR-0025).

The message sends the planning rules (no offer to implement and no code edit
while planning; glossary and ADR wording goes into the plan), the repo's
triage labels, the host's ask tool, and a pointer to the `## Closing` section
of `skills/orch-interview/SKILL.md`. Once a shared understanding is reached,
it tells the model to close as that section says rather than decide the next
step itself.

That `## Closing` section, not the message, holds the route question, which
leaves the next step to the human. It has four options (three off Claude
Code, where the autopilot flow is unavailable): start the flow
(`orchestrator:orch-flow`), a quick implementation
(`orchestrator:orch-quick-implement`), a blueprint only (publish the spec,
offer a spec review, publish the ticket breakdown, then stop), or, on Claude
Code only, an autopilot flow. The model does whichever the human picks. By
the same section, the question recommends the default route when one is set
(`orch.sh route show`, below), else a route from the scope of the work. It
names the test seams in one line, which picking a route accepts, and, for an
interviewed issue that can be moved, says that picking a route moves it to
`ready-for-agent`. A free-text answer can change the seams, leave the label,
name another issue or decline every route.

The interview also looks once through the open issues (`orch.sh issue titles`)
for one that should land before the plan, or wait for it, because the waiting
side cannot be built correctly otherwise. It asks about each, and about any
order settled another way, and adds no blocker without a yes. The issue that
waits is never a ticket: its parent waits instead. The close writes the agreed
blockers with `orch.sh issue block` once a route is picked: after the label move
for an interviewed issue, else right after the route publishes the issue. In a
flow that is the spec phase, which reads them from the plan handoff, so the
close says that an issue meant to wait for this one is not held back until then.
A failed `issue block` stops the autopilot route before `autopilot start`; the
other routes warn and go on. Declining every route writes no blocker, and the
unattended interview does not ask.

The autopilot flow runs `orch-to-spec`, writes the agreed blockers of an issue
it published, writes the `orch-handoff` skill's `01-plan.md` with its
`## Autopilot` block to a scratch file, and ends in
`autopilot start <issue> <plan-file>`; the planning session writes no flow
state and makes no side checkout.

Beside a flow already running in the checkout (any phase but `done`), the
message also names that flow - its issue, or its slug when it has none, and
its phase - and states two cases for the model to pick from at the close.
Planning about that flow's own issue gets no route question, only a pointer
to `/orchestrator:next` or `/orchestrator:redo`. Planning about anything else
runs the interviewed-issue step and the done-close (the offer to close an
interviewed issue whose work is already done), then the route question unless
the done-close applies. The side-checkout rules are the `## Closing`
section's, not the message's. Beside a running flow, Blueprint only is the
one route that runs in this checkout: "Start the orchestrator flow" and
"Quick implementation" proceed in a side checkout, a git worktree of their
own opened in its own session. With no flow running, the model honours a
human's request for a side checkout.

`orch.sh side-checkout add <slug> --issue N` makes a side checkout for a
quick implementation and records `N`, its issue, in the side checkout's
ownership marker; without `--issue` the marker records nothing. Run again
after a killed or failed `add` left its worktree without the marker, it
completes that side checkout, recording the rerun's `--issue`; one holding
uncommitted changes or untracked files is refused, with the commands that clear
it. Run inside a checkout, `orch.sh side-checkout issue` prints the recorded
issue, and exits 1, printing nothing, in a checkout that is not a side checkout
or records none, so a session opened there picks the issue up without being
told. `side-checkout list` appends `quick #N` to each side checkout that records
one.

`/clear` (and Junie's `/new`) resets the once-per-session marker: a
`SessionStart` hook on source `clear`, `hook.py session_start`, deletes the
session's planning markers, so the next planning run in the fresh context
gets the message again and the edit guard is no longer armed. Compaction
keeps them.

Junie has no `PostToolUse` event, so the same hook also runs on
`UserPromptSubmit` and fires there when the prompt names a grilling entry
point (`/orch-interview`, `/orchestrator:interview`, `/grilling`,
`$grill-me`, `/wayfinder`, and so on). It sends nothing when Junie picks
grilling on its own. Junie routes grilling into its plan mode, whose plan
agent ends on Junie's own plan screen instead of asking the closing question.
So when the human confirms that screen, which submits `Implement the
suggested plan`, the hook asks the question there, before any file is
edited. On Junie the question is asked with its `ask_user` tool. On Claude
Code the `UserPromptSubmit` entry exits silently.

On Antigravity the hooks run from the root `hooks.json` (ADR-0072), and the
same hook runs on `PreInvocation` and on `PostToolUse` for `read_file`. A
root session's turn's first model call whose prompt names an entry point by
Junie's grammar gets the message; a subagent's model calls send nothing. A
`read_file` of this plugin's own `orch-interview/SKILL.md`, or of a grilling
`SKILL.md`, records the planning as pending, since `PostToolUse` cannot
inject context on `agy`, and the root session's next model call sends it.
Its markers are keyed on the session's `rootConversationId`, so a subagent
plans with its root session, and a new root session's `SessionStart` deletes
them. On Antigravity the question is asked with its `ask_question` tool.

A `PreToolUse` hook on `Edit`/`Write` enforces that: during a planning
session with no flow started, or with only a `done` flow, source edits are
denied. Agent docs, scratch and flow-state files stay writable - the paths
listed in `scripts/orch_py/orch/planning_allowlist.py`. The glossary and
ADRs, the paths its `PLANNING_RECORDS` lists, are records, and planning never
changes them in place: an edit to one is denied with a redirect, and the
exact wording goes into the plan instead, so the spec carries it verbatim
and it lands with the change it describes (ADR-0022). This holds even when
`domain-modeling` or `improve-codebase-architecture` asks to update them
inline. A second `PostToolUse` hook (`hook.py quick_implement`) on the
same `Skill` matcher lifts the guard for a quick implementation: it deletes
the session's marker file when
`orchestrator:orch-quick-implement` fires, without the edit guard itself
changing. The guard arms on Claude Code and on Antigravity. On Antigravity
it covers `agy`'s write and edit tools, guards the root session's subagents
too, and lifts on a `read_file` of this plugin's own
`orch-quick-implement/SKILL.md` by a path that, as the call gives it, names
`orch-quick-implement`, or on a prompt naming `/orch-quick-implement`; a read
through an alias that does not name it may leave the guard armed. Its deny
names that file and `/orch-flow` (ADR-0072). Through T3 Code it arms
only from a workspace install at `.agents/plugins/orchestrator/`. The guard
does not arm on Junie (ADR-0025): there the planning message and the
snippet's standing planning section steer planning away from source edits,
and `orch.sh init`'s working-tree check catches any at flow start.

### Default route

| Command | What it does |
| --- | --- |
| `orch.sh route show` | Print the default route, `flow`, `quick`, `blueprint` or `autopilot`, from the git config key `orchestrator.route`, the clone's local value first, then the user's global one, its ASCII whitespace trimmed, so a value padded with it such as `"flow "` prints as `flow`, or `none` when it is unset or empty; any other value is refused, naming the key, the value and the four words, and a git config git cannot read is refused with `cannot read git config`. Set it with `git config [--global] orchestrator.route <route>`. |
