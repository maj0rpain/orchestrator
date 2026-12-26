# Orchestrator

The vocabulary this repo uses to talk about itself. Glossary only: no
implementation details, no spec, no decisions. Decisions live in `docs/adr/`.

## Language

### Flow and phases

**Flow**:
One run of the pipeline, from an approved plan to a pull request. A flow is
identified by its slug and holds exactly one issue, one branch, and one PR. One
flow at a time per checkout - a second flow runs in a side checkout - except a
flow at phase `done`, which doesn't count against that limit: it no longer
blocks a new one, which archives it automatically rather than requiring it be
cleared by hand. Its alternative, for changes that don't need the pipeline, is
a quick implementation. An autopilot flow is one whose phases a watcher starts.

**Flow state**:
What a checkout records about its flow, in `.orchestrator/state.json`: the
flow's slug, issue, base branch, branch, PR and phase, and the review
loop's counters. A checkout holds at most one. A flow whose state is at
phase `done` no longer counts as active. In an autopilot flow the phase label on
the issue, not the recorded phase, is the source of truth; the recorded phase is
the phase this checkout last moved to.

**Checkout**:
A working tree of the repo: the main checkout (the clone itself), a side
checkout, a ticket worktree, or a hand-made worktree (one the human made
with `git worktree add`). Each holds at most one flow.
_Avoid_: worktree, when the main checkout is meant too.

**Busy checkout**:
A checkout that holds work a new branch must not move: a flow
mid-pipeline, a branch the plugin made that has no PR yet and is not
retired by a redo, or a working tree with changes outside the planning
allowlist. A quick implementation
started in a busy checkout goes to a side checkout; a flow started in one
is offered a side checkout, except on a dirty tree, which `init` refuses.
_Avoid_: locked checkout, active checkout.

**Plugin-made branch**:
A branch the plugin made and records as its own: a flow's branch, a quick
implementation's branch, or a ticket branch. Any other branch is foreign: no
command syncs it, reclaims onto it, or discards work on it.
_Avoid_: owned branch.

**Side checkout**:
A git worktree the plugin makes inside the repo, so a second flow or a quick
implementation can run beside the work already in this checkout, in a session
of its own. Made when a quick implementation starts in a busy checkout, offered
when a flow does, or made when a human asks for one. It counts as a checkout in
its own right, so it holds at most one flow. One made for a quick implementation
records that implementation's issue, so a session opened in it picks the issue
up without being told. It is removed when its flow is archived with `archive` or
`/orchestrator:abort`, by `/orchestrator:finish` or the watcher once its work is
finished, or by hand, and never with force. An autopilot flow gets one on its
issue's first pickup, recording that issue as a quick implementation's does, and
every later phase reuses it. _Avoid_: sibling worktree, flow worktree, second
checkout.

**Finished**:
A side checkout is finished when a pull request from its branch has merged into
its base branch, every commit on its branch is held by one of its merged pull
requests, its working tree is clean, and it holds no flow, or a flow at `done`
whose branch it is on.
A flow is finished when it is at `done` and its pull request has merged.
`/orchestrator:finish` and the watcher clean up only finished work.

**Phase**:
One of the four stages a flow passes through: **plan**, **spec**, **implement**,
**review**. Each phase runs in its own session with no memory of the previous
one - with one deliberate exception: a review loop drives all of its iterations
from a single session (ADR-0001), so inside the review phase the unit of fresh
context is the loop, not the iteration. The loop is the unit of fresh context
for its driver; the reviewers and the fixer get fresh context every iteration.
A flow's spec review is a step of the spec phase, not a phase of its own.
Unlike the review phase, the spec phase spans several sessions: when it writes
the spec, the session that publishes or rewrites the issue stops there; each
spec review round but the last stops after its changelog; and the last round,
the ticket breakdown and the handoff run in one more, all still in the spec
phase. In an autopilot flow each phase still runs in its own session, started by
the watcher instead of the human. An autopilot flow's spec is written in the
planning session, by a quick autopilot's unattended rewrite, or for a
hand-labelled issue is its body as it stands, so its
spec phase starts at the spec review.

Note the tense: the recorded phase names the stage that runs **next**, not the
one that just finished.

A flow leaves a phase only once the handoff it writes for the next one is
valid; the step back of a Redo retires the handoffs it makes stale.

**Handoff**:
The written record one phase leaves for the next, and the only thing that
crosses a phase boundary. A handoff references artefacts that already exist (an
issue, a PR, a diff) and states what exists nowhere else: reasoning, rejected
options, deviations. In an autopilot flow each handoff is one tagged comment on
the issue, its only copy.

**Redo**:
A deliberate step back to re-run a phase whose output was wrong - never the
review loop's own re-entry, which reruns the *same* accepted change for more
looks. `state.phase` names the phase that runs next, so redoing the phase that
just finished means stepping back one first: `spec -> implement -> review ->
done`, in reverse.

Redoing back to `implement` is only available once the review loop has reached
a terminal state, never mid-budget - re-entry already covers "give this change
more looks," so Redo only has a distinct meaning once the loop is done deciding
that on its own. Redoing back to `spec` re-reviews the flow's existing issue by
default, rather than publishing a second one, and retires that issue's ticket
breakdown so the redone spec is broken down again; like redoing back to
`implement`, it retires the implement attempt's branch and closes its PR, when
they exist, so the redone implement phase starts a fresh one.

**Adopted issue**:
An issue given to a flow at init, instead of one the spec phase publishes.
Checked once, at init, for existing, open, and carrying the `ready-for-agent`
triage label; the spec phase then rewrites its body from the plan when the
plan changed its scope or substance, by `orch-to-spec`'s rewrite mode, and
runs the spec review against it.
_Avoid_: existing issue, pre-existing issue, given issue.

**Interviewed issue**:
An open issue a planning session was run about, or the open issue the human
names in its place when the session closes. When the human picks a route at
the close, the session moves it to the `ready-for-agent` triage label, since
the interview settled what triage would have: the route question says so,
and no separate question is asked. It moves nothing when the issue already
carries that label or the human's answer declines the move, and it overrides
a held label only on the human's answer to a question naming that label.
When the plan finds its work already done, the session offers to close it as
done instead. A blueprint drawn from that session rewrites this issue as its
spec issue rather than publishing a new one; a quick implementation started
from it may rewrite it from the plan, as **Quick implementation** says.
_Avoid_: planned issue, subject issue.

**Next issue**:
The issue a planning session takes when asked for the next issue instead of
an issue number: the oldest open issue that carries the `ready-for-agent`
triage label, carries no phase label, is no ticket of a breakdown, and is
not blocked by an open issue. When no issue qualifies there is no next
issue, and the session asks the human what to plan. _Avoid_: oldest issue,
top issue.

### Autopilot flow

**Autopilot flow**:
A flow whose phases are started by a watcher rather than a human. Its phase is
recorded as a label on its issue, its handoffs are issue comments, and its
questions reach the human as issue comments. It stops for the human only on a
fundamental item, a bounded stop that is not an automatic re-entry (a spec
question the review loop meets among them), a refusal (an untrusted issue
among them), a failure, or an intent a resolver of a sync request dropped; a
session cut off by a usage limit or a GitHub API rate limit is waited out
instead, as a limited issue, short of the third such stop in a row of one
phase, or of one issue's sync requests.
_Avoid_: auto flow, headless flow.

**Watcher**:
The process that starts each autopilot flow's next phase, or its sync on a sync
request, in that flow's side checkout, within the repo's cap and its sync slots,
that works through the merge queue, and that follows up on a failing PR of a
flow at `done` with a base notice, a recovery sync or a `ci` stop. It also
reruns the failed checks of a failing base branch once, and files and closes the
issue of a base breakage.

**Status file**:
The file a watcher rewrites on every tick, and between two ticks once the merge
queue has run, with what it saw and did: what runs, what needs the human, what
comes next, what the merge queue does, and any pause. Its age shows whether the
watcher is alive.

**Dashboard**:
The read-only web page over all autopilots on one machine. It reads their status
files, histories and session logs, and changes nothing.
_Avoid_: host (for the machine), monitor.

**Claim**:
A watcher's exclusive hold on one issue's next phase, sync request, merge queue
step, recovery sync, `ci` stop or base stop - a ref on origin that only one
watcher can create.
_Avoid_: lock (unqualified).

**Claim identity**:
The owner a claim records, by which a watcher tells its own claims from
others' - one per clone (an autopilot container's, kept in its repo volume,
belongs to the one clone there), so two clones on one machine never take each
other's claims for their own.
_Avoid_: host (for the owner).

**Phase label**:
The `orch:` label on an issue that records an autopilot flow's phase.

**Sync request**:
The `orch:sync` label on an open autopilot issue at `orch:done`, asking a
watcher for one base sync of its branch. A human or the watcher adds it, the
watcher also when an approved PR conflicts with its base or a recovery sync
conflicts; the sync session removes it once the sync lands, or when a resolver
of it dropped an intent. The watcher adds none for a conflict while the base
branch's CI is failing, except for the PR of that base's base breakage.
_Avoid_: resync label.

**Merge approval**:
The `orch:merge` label on an autopilot flow's open PR, its issue at
`orch:done`, asking the watcher to merge it. Only a human with write access
gives one, and it covers the PR's head when it is recorded, plus the watcher's
own syncs. The approval command records it at once; for a label added by hand
the watcher does, on the first tick that can, or sooner where the merge queue
runs between two ticks. The approval record, a marked comment on the PR, holds
that head. Any other new commit withdraws the approval.
_Avoid_: approving review, auto-merge.

**Merge queue**:
The PRs holding a merge approval, merged per base branch in merge batches, or
alone where no batch can be built, each time after green CI on the result with
the base's newest commit in it. A PR up to date with its base whose turn has
begun, the queue having synced it to its head or waited on it there, is finished
first; otherwise the oldest issue's goes first. One with a conflict is resolved
beside the queue, or in its own turn where PRs go one at a time, and one whose
issue carries `needs-human` is passed over. The plugin's own, not GitHub's
feature of that name. While the base branch is failing it takes only the
approved PR of that base's base breakage.
_Avoid_: merge train.

**Merge batch**:
Approved PRs of one base branch that the watcher has combined to test and merge
together, in a temporary PR of its own, the batch PR. It holds each PR at the
head its merge approval covers and needs no approval itself. The PRs of one that
failed, also after a rerun where one is possible, are its suspects until the one
at fault is found; meanwhile no other PR of that base is batched.
_Avoid_: merge train, bundle.

**Merge stop**:
The failure stop, with the phase word `merge`, by which the watcher sets aside a
PR of the merge queue: `needs-human` and a stop comment on its issue, the
`orch:merge` label left on the PR. Removing `needs-human` tries the PR again.
_Avoid_: dequeued, ejected.

**Recovery sync**:
A base sync the watcher's tick makes itself on the failing PR of a flow at
`done`, while its base branch's CI is not failing or the PR is the one of that
base's base breakage. It starts no session unless it conflicts.
_Avoid_: retry sync, repair sync.

**Base notice**:
The marked comment on the failing PR of a flow at `done`, one per head commit,
saying that its base branch's CI is failing too and that the watcher follows up
once it no longer is. It links the open issue of that base's base breakage, if
there is one. The PR of that base breakage gets no notice.
_Avoid_: base warning.

**CI stop**:
The failure stop, with the phase word `ci`, on the issue of a PR that still
fails CI on a base that does not: `needs-human` and a stop comment, made at most
once for each head commit. The PR of a base breakage gets it although its base
is failing.
_Avoid_: red stop.

**Standing**:
Where an autopilot flow's issue stands: its phase label, whether a session is
running on it, whether it waits on the human, on a usage limit or on a GitHub
API rate limit, whether a sync is requested, and the claim held on it, if any.
Every change to it is one of a fixed set of transitions.
_Avoid_: protocol state, issue status.

**Fundamental item**:
A material spec review item whose edit would change what the human decided in
planning - for a quick autopilot, what its unattended interview decided on the
human's behalf - reversing or changing a decision the plan recorded, reviving a
rejected alternative, or adding or dropping scope beyond the plan. In round 1 of
a flow's spec review, an item for something the spec relied on that a closed
blocker never built is one too, whether or not the plan recorded any decision.
In an autopilot flow's spec review it is the only kind of item that reaches the
human.

**Save point**:
What a phase writes to its checkout so that a fresh session - started after the
human answers its question, or after the phase died partway - resumes from it,
never redoing or repeating what already landed and never re-exploring code.

**Discard rule**:
What a restarted phase does with uncommitted or in-progress work a dead session
left: discarded in a ticket worktree always, and - on the flow's own branch, a
quick implementation's own branch, or a side checkout's detached HEAD - in every
checkout except an interactive flow's main checkout, where it is refused with
the discard command named. Work on a foreign branch is never discarded: the
phase refuses while it is there. An untracked folder holding its own git
repository is discarded only in a ticket worktree or a side checkout, both made
by the plugin; in any other checkout it is left in place and the phase refuses,
naming it.

**Hand-labelled issue**:
An issue a human gave a phase label by hand, without the planning close's
autopilot route. Its plan comment is the minimal one, and its body is reviewed
as it stands. The issue of a base breakage is handled the same way, also when
the watcher itself gave it the label.

**Plan comment**:
The issue comment tagged `<!-- orch:handoff 01-plan -->` that holds an autopilot
flow's plan handoff.

**Marked comment**:
An issue comment, or a merge approval's record or withdrawal, a base notice or a
merge batch's comment on a PR, whose first line names its kind to orch.sh: a
hidden `<!-- orch:<kind> <arg> -->` marker, a limit stop's taking an optional
cause after its argument and a `ci` stop's its PR's head SHA (question, limit
stop, re-entry, handoff, refusal, failure, approval, withdrawal, base notice,
duplicate, and a merge batch's three: `batch-merged` on a PR it merged,
`batch-closed` on one of those the watcher closes since GitHub still shows it
open, `given-up` on a batch PR given up), or a visible opening the human reads
too (the spec review's `## Spec review` heading, a `Spec ruling:` line).
Question comment, Plan comment and the rest are kinds of marked comment. Only a
trusted comment can be one. A PR comment's `Spec ruling:` line, read by the
review pass, is not a marked comment; the trust filter drops an untrusted PR
comment before the review pass reads its rulings all the same.

**Trusted comment**:
An issue or PR comment whose author is the repo's owner, a member of its
organisation, or a collaborator on it. orch.sh reads only trusted comments;
any other comment is dropped before any marked comment, answer or spec text
is read from it.
_Avoid_: verified comment.

**Trusted issue**:
An issue whose author has a role on the repo (as for a trusted comment), or
whose body and title were each last written by someone other than its
author; a title never renamed follows the body, a renamed one its newest
renamer. An autopilot flow runs only on a trusted issue.

**Issue timeline**:
An autopilot flow's issue's comment history, read once and asked in domain
terms: its newest question comment and whether a trusted comment other than a
re-entry comment follows it, its latest stop, its limit stops in a row for a
phase, its re-entry comments in a row for a phase, and its live handoffs. Only
the timeline and the Marked comment module know how a comment's kind is marked.
_Avoid_: comment log.

**Question comment**:
The issue comment tagged `<!-- orch:question <phase> -->` that asks the human an
autopilot phase's numbered questions.

**Pending question**:
An autopilot flow's newest question comment that no trusted comment other than a
re-entry comment follows yet, on an open issue labelled `needs-human`.
`/orchestrator:questions` puts each one to the human with its own recommendation
and posts the reply.

**Pickup rule**:
The rule a watcher picks issues by: open, neither `orch:running` nor
`needs-human`, and either a phase label other than `orch:done` with no open
blocker, or `orch:done` with a sync request, while no limit pause holds. An
issue is not picked while a session the same clone started for it has not yet
exited, even with its claim released. A tick takes pickable issues by rank -
sync requests first, then the review, implement and spec phases, the phase
furthest along first - and oldest issue first within a rank. The issue of a
base breakage comes before every rank. An issue at the review phase also waits,
a held pickup, while both its PR's CI and the base branch's are failing, except
for the PR of that base's base breakage.

**Pickup**:
A watcher taking one claimed issue to a running session: its issue-trust
check, its side checkout, its flow, its plan comment, a redo when the label
stepped back one phase, then `orch:running` and the session. A failed or refused
step stops the issue and releases the claim; a step that meets a GitHub API rate
limit only deletes the claim. A sync request's pickup is its
issue-trust check, its side checkout's recorded phase, then `orch:running` and
the session: no new side checkout, flow, plan comment or redo.

**Limited issue**:
An autopilot flow's issue whose last session stopped on a Claude Code usage
limit or a GitHub API rate limit, waiting out the reset instead of the
human. A usage-limit stop labels it `orch:limited` in place of
`needs-human`; a GitHub limit stop, posted only once its reset has passed,
adds no label. A tick once the limit pause has passed picks its phase, or
its sync request, up again; a third limit stop in a row of one phase, or of
one issue's sync requests, whatever their causes, waits on the human.
_Avoid_: rate-limited issue.

**Limit pause**:
The stretch in which a clone's watcher picks up no issue: from a session
stopping on a usage limit, or ending with its five-hour usage at 90% or more,
until the latest usage reset any of them named - or, for a stop that named none,
an hour after it; and from an autopilot call meeting a GitHub API rate limit, or
a tick finding a GitHub quota below its reserve, until that quota's reset - or,
for a limit that named none, fifteen minutes after it - and never more than an
hour ahead. A GitHub API rate limit's pause also stops the tick's own GitHub
calls. Running sessions are left alone, and a pause from a usage limit does not
hold the merge queue, whose steps start no session; one from a GitHub API rate
limit or a GitHub quota below its reserve does.

**Cap**:
The most autopilot sessions a repo runs at once, sync slots aside, counted as
the claim refs on origin, the brief claims of a merge queue step (one for each
PR of a merge batch), a recovery sync, a `ci` stop or a base stop among them. It
is soft: watchers acting in the same instant can overshoot it. A sync request
may also take a sync slot beyond it.

**Sync slots**:
The sessions beyond the cap, half the cap rounded down, that only sync requests
may take, so a sync need not wait for a phase session to end while a sync slot
is free.
_Avoid_: reserved slots.

### Repository and tooling

**Repo**:
The GitHub repo whose issues, PRs and checks the orchestrator reads and
writes. The one the checkout's `origin` remote points at, unless the caller
names another; never the one `gh` would pick by default. In a fork, that is
the fork, not the upstream. Its default branch is the one **Base branch**
falls back to.
_Avoid_: upstream, gh's default repo (as the general term).

**Base branch**:
The branch a flow or quick implementation forks from and opens its PR
against. The repo's default branch unless a human has set another for the
checkout - an integration branch such as `uat`, or a long-running feature
branch that several tickets feed. A flow fixes its base branch when it starts.
Neither a later change to the setting nor a redo moves it; a human can correct
it explicitly only while the flow has no branch: before it first branches, or
after a redo retires that branch. The flow an autopilot pickup starts on a base
breakage takes the base branch its issue names. A quick implementation reads it
when it branches. A flow's base SHA is the base branch's tip at the moment it
branched, or at its latest base sync. A quick
implementation's base SHA means the same, recorded on its branch.
_Avoid_: target branch, integration branch (as the general term).

**Base sync**:
Bringing a flow's or quick implementation's branch up to date with its base
branch: merging the remote base branch's tip into it, never rebasing, and
moving its base SHA to that tip. When the branch is already on the remote, it
first takes in any commits the remote's copy has and the checkout lacks. A
conflict is resolved by what each side meant, never by picking a side. It runs
before the change is first reviewed, at the start of every review-loop
iteration, on demand, on a sync request, before the merge queue merges a PR that
has its turn alone, never for one in a merge batch, and by the watcher on the
failing PR of a flow at `done`, while its base is not failing or the PR is the
one of that base's base breakage.
_Avoid_: rebase, update branch.

**Resolver**:
The fresh agent that finishes one in-progress merge or rebase. It reads why
each side changed before resolving a hunk, keeps both intents where it can,
names any intent it drops, commits, then runs the repo's checks on the
finished merge or rebase and commits any fix on top. It never aborts.

**Release record**:
The per-PR versioning change a repo's own instructions require - a changelog
fragment, a CHANGELOG entry, a version bump. Written once per PR, for its
spec issue: by the ticket subagent when the ticket breakdown collapsed onto
the issue, else by the driver loop's driver after the last ticket lands.

**Release PR**:
The PR that carries a base branch other than the default back into the
default branch, closing every still-open issue whose work reached the base
branch since the last release PR was opened. Those issues stay open until it
merges: a PR into a non-default base branch refers to its issue rather than
closing it, because the work has not landed yet. Which issues it closes is
read from what merged into the base branch since then, never remembered by a
human. The issue of a base breakage is closed earlier, once its PR has merged
into the base branch.

**Doctor**:
A diagnostic surface a maintainer or agent can run at any time, via the
`health` command or `orch.sh doctor`, to check that the machine, the repo, and
the active flow are sound. Organized into named scopes - `--env`, `--flow` -
with bare `doctor` covering everything. Every check it runs reports through one
of three states - `ok`, `warn`, or `FAIL` - and the overall report reflects the
worst state seen without aborting partway through.

**Planning allowlist**:
The files a planning session may legitimately change: agent docs, and scratch
files - but never the flow state itself, which only orch.sh writes, nor a
side checkout's or ticket worktree's files. Anything outside it is either
source, which planning never touches, or a record - the glossary and ADRs -
which planning never changes in place: a change planning decides for a record
is written word for word into the spec, or into the linked issue's body for a
quick
implementation, and lands with the change it describes. The edit
guard denies edits outside it while planning, on a host where the guard
arms - not Junie (ADR-0025) - and a flow at `done` does not disarm it. A flow
will not start while the working tree has changes outside it (ADR-0013).

**Agent setting**:
The model and, where the host supports it, reasoning effort a role's agents run
with: each chosen per role and per host by the user, or else inherited from the
session that starts them. Each host has its own setting, since hosts name models
and efforts differently. A role is one of seven groups of the plugin's agents
that share a setting: implementer, lens, reviewer, fixer, closer, resolver and
auditor.

**Agent copy**:
A project-scope copy of one of the plugin's agents that `orch.sh agent sync`
writes into a checkout's host agent directory (`.junie/agents/` for Junie,
`.agents/agents/` for Antigravity), carrying a marker line saying sync owns it
and whatever frontmatter that host needs (for Junie, the role's non-`inherit`
model and effort; for Antigravity, Antigravity CLI tool names, `mainAgent:
false`, and any non-`inherit` model tier). Never committed; sync writes over or
deletes only a file that carries the marker.

**Defined agent**:
One of the plugin's agents started on Antigravity from a subagent type the
session defines mid-conversation, rather than from its agent copy: it runs
on its role's model tier with its agent file as its brief, but without the
copy's tool allowlist. A host fallback, taken when the session has no current
copy of the agent: none was there when the session read its copies at
session start, or the copy changed since.

**Converted noun**:
An `orch.sh` noun whose code has moved from bash to the plugin's Python
package, one noun at a time. `orch.sh` stays its one entry point, and the noun
keeps its arguments, output, exit codes and messages, so no skill, agent or
hook calling it changes; its bash code and bash tests are gone, and its tests
are the pytest suite's. It needs `python3` 3.9 or newer, and dies saying so
without one, pointing at `orch.sh doctor` - or, for doctor itself, naming the
install. `issue` was the first, and `base`, `state`, `repo` and
`default-branch`, converted together, the last; every `orch.sh` noun is now
one.
_Avoid_: Python noun, ported noun.

### Quick implementation and blueprint

**Quick implementation**:
The other route from an approved plan to a pull request, alongside a flow.
Chosen once, by a human, at the close of a planning session - never assumed by
the model. Skips the plan/spec/implement/review pipeline entirely: no phases,
no handoff, no `.orchestrator/state.json`. Still produces its own branch and
PR, and is still held to this project's standards for how a change gets made -
test-driven, reviewed, then opened as a PR. Its review is a review pass, and
it names what it declines in the PR. A spec question its review pass meets
opens the PR as a draft, naming the question, rather than being settled
unattended. Meant for small changes, run hands-off:
it takes an unattended spec review of its linked issue before its ticket
breakdown, on every run. Before that review, it rewrites the linked issue from
the plan when the issue is the interviewed issue of the planning session in
the same conversation and the plan changed its scope or substance, judged
without asking; otherwise it reviews the issue as it stands. It accepts its
own draft breakdown without asking. It skips that breakdown when the linked
issue is a blueprint, including when its spec review retired the blueprint's
breakdown and broke the issue down again, but not when its rewrite retired
that breakdown.

**Blueprint**:
Everything a change needs before implementation, carried no further: its spec
issue - published new, or the interviewed issue rewritten, its earlier breakdown
retired and broken down again if the human chooses - reviewed if the human chose
to, and its ticket breakdown. Chosen once, by a human, at the close of a
planning session, as the alternative to starting a flow or a quick
implementation. A flow later adopts it, or a quick implementation links it;
either way its ticket breakdown is already published and is not run again,
unless a spec review changes the spec and retires that breakdown - by the
human's choice, or by its own recommendation in an unattended spec review - or a
flow's spec phase, finding the plan changed it, rewrites it from the plan and
the human has that rewrite retire that breakdown, or a quick implementation's
rewrite from the plan retires it. _Avoid_: planning-only, parked spec, banked
spec.

**Default route**:
The route a planning session's route question recommends when the user has
set one, for a repo or for themselves: a flow, a quick implementation, a
blueprint or an autopilot flow. It sets the recommendation only: the human
still picks the route at every close. With none set, or on a host that does
not offer the one set, the question recommends from the scope of the work.
_Avoid_: preferred route, automatic route.

**Unattended rewrite**:
`orch-to-spec`'s rewrite mode asking the human nothing, taken only by a quick
implementation or a quick autopilot.

**Quick autopilot**:
Sending one or more issues to autopilot with no human in the planning: each gets
an unattended interview, an unattended rewrite, its triage label moved to
`ready-for-agent` (overriding `ready-for-human`, never `wontfix`), recommended
Rounds and Budget, and `autopilot start`. It may mark its issue as blocked by
another open issue that its work depends on. Run by
`/orchestrator:quick-autopilot`, after one confirmation of the issues selected.
Claude Code only.
_Avoid_: batch autopilot, auto-plan.

**Unattended interview**:
A planning interview that asks the human nothing: every question takes its
recommended answer, and each question with the answer taken is recorded in the
plan's Decisions. Taken only by a quick autopilot. An issue it finds already
done is skipped, never closed.

**Blocker**:
An issue that another issue is marked as blocked by on GitHub. It holds that
issue back while it is open, and is done once it is closed, for whatever
reason.

**Waiting issue**:
An autopilot flow's issue with an open blocker, at a phase label other than
`orch:done`, with no session running. The watcher starts none of its phases
until every blocker is closed. It takes no place under the cap.

**Blocking edge**:
A native GitHub dependency recording that one ticket of a breakdown cannot
start until another, its blocker, is closed. `ticket next` reads only
these, never a ticket body's `## Blocked by` text.

**Foreign link**:
A GitHub sub-issue, parent or dependency link whose other end is an issue of
another repository than the **Repo**. It is no part of a ticket breakdown: a
foreign sub-issue is no ticket, a foreign parent makes its issue no ticket,
and a foreign blocker is no blocking edge. The issue at its other end is
never read as the Repo's issue of the same number.
_Avoid_: cross-repo ticket, external link.

**Ticket breakdown**:
The set of sub-issues published against a spec issue (a flow's, a quick
implementation's linked issue, or a blueprint's) - each one a sub-issue of that
parent, not a second issue the flow or quick implementation now holds, and
may block, or be blocked by, other tickets in the same breakdown. When the
approved breakdown - in a quick implementation, the drafted one - resolves to 0
or 1 tickets, no sub-issue is published at all: the drafted ticket's content, if
there is one, is folded into the parent issue's own body instead, and the parent
is worked as if it were the sole ticket, built in its own ticket worktree,
`t<parent>`, and never closed by the build - a breakdown of one, collapsed
onto its own parent rather than split out beneath it.

**Ticket subagent**:
The fresh, non-fork agent that builds exactly one
ticket of a ticket breakdown, test-first, and checks its own work against
that ticket's acceptance criteria, and that a test exercises every source
file it changed, before reporting. It never reviews its work beyond those
checks: review belongs to the review loop, or to a review pass. It reports
back structurally instead of blocking on a human; a criterion it cannot meet
alone is reported as unmet, and a changed source file no test exercises is
reported as untested, both for the review loop's Spec axis to judge. Used
in the implement phase and in quick implementation. It always builds on
a ticket branch in its own ticket worktree, whether its frontier is built
in parallel or one ticket at a time. When its ticket branch conflicts as
it is merged, it is resumed to resolve the conflict itself, since it knows
its ticket's intent.

**Stop report**:
The report a ticket subagent returns, having built nothing,
when its ticket verification cannot start - a missing tool, or a command
not found or not executable. The driver loop does not land its ticket: it
neither saves the report nor merges or closes that ticket, and stops
refilling; the tickets still in flight are processed as normal, then the
loop stops, naming every missing command.

**Ticket branch**:
The branch one ticket subagent builds a single ticket on, forked from its
flow's or quick implementation's branch at the tip, and merged back into it
before the ticket closes - or, for a collapsed breakdown, with no ticket
closed. It is local and short-lived, gone once merged, and
is not the flow's one branch.

**Ticket worktree**:
The git worktree a ticket branch is checked out in - every ticket subagent
builds in one, so tickets of one breakdown can build at the same time without
sharing a working tree, and a ticket's landing is its branch merging.

**Frontier**:
The open tickets of a ticket breakdown with no open blocker - what `ticket
next` prints. Several can be built at once, up to the clone's parallel cap.

**Parallel cap**:
The most ticket subagents one frontier builds at once, 1 meaning one at a
time. In the autopilot container the env file sets it.

**Driver loop**:
The procedure that builds a ticket breakdown, one frontier
after another: one ticket subagent per ticket, in parallel up to the clone's
parallel cap or one at a time, each ticket's report saved as it returns,
then the ticket merged and closed - a collapsed breakdown's merged, never
closed - then one verification of the combined branch. A stop report is not
saved and its ticket neither merged nor closed; the loop stops refilling,
processes the tickets still in flight, then stops, naming every missing
command. The implement phase and a quick implementation both run it.

### Spec review

**Spec review**:
One review of a spec issue, in one or more rounds. Usually a step of a flow's
spec phase, after the issue exists - published by the spec phase or already
adopted at init - and before its handoff is written. A human may also ask for
one on demand, against any issue, and a quick implementation takes an unattended
one before its ticket breakdown: either way a standalone spec review, which
belongs to no flow and leaves no handoff. An autopilot flow's is also
unattended, but in the flow, one per round for its planned round count. It first
proposes folding into the body anything the issue's comments say that the body
does not - a triage agent brief, a follow-up - so the body stays the one place
the spec is written. In round 1 of a flow's spec review, it also proposes
folding in what the issue's closed blockers changed. Its lenses then read the
spec, body and comments, independently - four in a flow, three in a standalone
review; every finding they report, and every consolidation item, is put to a
human with a proposed edit, and only the edits the human accepts change the
spec - in an unattended spec review, the recommended ones. When the issue
already has a ticket breakdown and the accepted edits touch an open ticket, it
then raises the ticket question -
how that breakdown should follow - which a human answers, and an unattended spec
review answers with its own recommendation: edits to the tickets the change
touches, or retiring the breakdown so the issue is broken down again. A spec
review runs its whole round count, each round reading the body the previous one
published. It is not a loop - no severity, nothing filed - and a review started
after it ends is a new spec review, with its own round count.

**Round**:
One look within a spec review: consolidation, the lenses, one batch of proposed
edits put to the human, the accepted edits applied, the ticket question when
they touch an open ticket, and one changelog comment. Each round reads the body
as the previous round published it. A round's lenses read the rulings of the
earlier rounds of the same review, and reopen one only on evidence it did not
have. _Avoid_: pass, iteration (the review loop's).

**Round count**:
The number of rounds a spec review runs. A flow's spec phase asks the human for
it when the review starts, and a blueprint asks it at the planning close,
before the review; both recommend a count sized to the spec - 2 by default,
fewer for a one-site spec, more for a large one - and a blueprint may answer 0
to skip the review. A spec review run on demand runs 1 unless given
another. A spec review runs its whole round count: a round that finds nothing
does not end it early. An autopilot flow's is chosen once, at the planning
close, and recorded in its plan. _Avoid_: budget (the review loop's).

**Round marker**:
The file in a flow's handoff folder naming the flow's issue, a spec review round
and the round count, written by `orch.sh`, from which `orch.sh spec round` tells
a fresh session the round to resume the review at. It is not a handoff, and it
is never in `state.json`.

**Round directory**:
The directory one round of a spec review works in, holding what the round
reads, its batch and where the round stands for a session that resumes it. A
flow's spec review has one per round; a standalone spec review reuses one
across its rounds.

**Unattended spec review**:
A spec review that asks the human nothing: every recommended edit
is applied, every decision item takes its recommended option, and a ticket
breakdown the edits touch follows its recommended option, retiring included.
The batch is still shown and the changelog still records it all. A quick
implementation takes one, standalone, of one round; an autopilot flow's spec
review is one, in the flow, per round for its planned round count, except that a
fundamental item reaches the human. _Avoid_: auto spec review, silent spec
review.

**Consolidation item**:
One proposed edit in a spec review that folds into the spec body what an
issue comment says and the body does not - a triage agent brief, a
follow-up. In round 1 of a flow's spec review, one may instead fold in what a
closed blocker changed. The review's own session drafts it, never a lens, and it
reaches the human ahead of the lenses' findings, in the same batch, accepted or
declined like any other proposed edit, or applied as recommended in an
unattended spec review. Two comments that contradict each
other become one decision item instead. A comment that opens with a
`## Spec review` heading is the review's own history and never produces one.
_Avoid_: fold (as a noun), proposed fold.

**Material item**:
A spec review item whose edit changes what gets built or how it is proven -
behaviour, scope, an interface, an acceptance criterion or a test seam. Every
decision item and every item recording that the spec contradicts the plan is
material, and so is a recommend-decline whose edit would be. The batch shows its
summary and its reason on one line, and for a decision item its reason, then
each option's summary on a line of its own; its full text, with the findings or
comments it cites, is shown on request. _Avoid_: high-severity item, important
edit.

**Minor item**:
A spec review item that is not material - wording, clarification, naming,
internal consistency, a cross-reference. The batch lists it in one line, and the
human's answer takes its recommendation unless they name it. _Avoid_: nit (the
review loop's), trivial edit.

**Lens**:
One of the four angles a spec review takes, each answering one question of the
spec and nothing else:

- **Fidelity** - does the spec say what the plan decided? Read against the
  plan's decisions, rejected alternatives, and constraints.
- **Consistency** - does the spec agree with itself, with the glossary, and
  with the recorded decisions?
- **Testability** - can every story and decision be proven at the agreed
  seams?
- **Implementability** - could a fresh session build it from the spec alone,
  and does the codebase allow what it asks?

Findings stay with the lens that reported them and are never ranked across
lenses. Fidelity needs a plan, so a standalone spec review runs without it and
records it as not run.

**Seam**:
The public boundary a test observes behaviour at. Seams are agreed with a human
once, before the spec is written: at a planning close they are named
in one line on the route question, and picking a route accepts them; where
no planning close agreed them, `orch-to-spec` asks them as one line when it
writes the spec. They are recorded in the spec, and that agreement is the
only one: the implement phase tests at the seams the spec gives and does not
re-ask. A seam the code turns out not to allow is a deviation, recorded like
any other. In an autopilot flow they are agreed in the planning session,
which writes the spec; a hand-labelled issue's are the ones its body states,
accepted by the human who labelled it. A quick autopilot's are the ones its
unattended rewrite sketches, accepted by the human who ran it. A quick
implementation that reviews its issue as it stands takes the seams its body
states.

### Review loop

**Review loop**:
One run of the review phase in one session: a budget of iterations, every one a
fresh review of the whole change from the base SHA, ending in a terminal state.
The session that runs it is the loop's **driver**: it starts the reviewers,
triages what they report, and decides the terminal state, but never edits the
change itself - that is the fixer's work, and filing is the closer's - except
on a host with no fresh subagent, where it does their work itself (see
**Driver**).
A flow runs a loop each time it enters the review phase; a flow's loops share
one iteration numbering, and only a human decides that a further loop happens,
except an autopilot flow's automatic re-entry.
That further-loop decision is re-entry, not Redo: re-entry reviews the same
accepted change for more looks, Redo disowns it.

**Review pass**:
One look at a change by the two reviewers a review loop starts, with no loop
around it: no budget, no severity, nothing filed. The session that starts it
fixes the findings it agrees with and records each one it declines, with its
reason. A spec question it meets is neither fixed nor declined but put to a
human: in the session by a standalone review pass, whose rulings are recorded
on the spec issue, or, in a quick implementation, by opening the PR as a draft
that names it. A standalone review pass marks ready a PR held in draft for spec
questions once every one is ruled. A quick implementation takes one before its
PR opens. A human may also ask for one on demand, against an issue and the
branch they are on - after a quick implementation, say - which is a standalone
review pass. A standalone review pass keeps the Standards reviewer's
smell-baseline and Zen of Python findings unless the human asks to leave them
out, and then reports only how many it left out; a quick implementation's
review pass always keeps them. Another look is another review pass. A
standalone review pass drops any finding an earlier review pass on the same PR
already declined, and lists it as previously declined. A branch or issue an
active flow holds belongs to that flow, never to a review pass. Its reviewers
are told the pass's known items, and drop the findings those already carry.
_Avoid_: single pass, quick review

**Budget**:
The number of iterations a review loop runs, chosen by a human when the loop
starts, from a number the driver suggests: for a flow's first loop, from the
size of the change; for a further loop, from what the loop before it left. A
loop runs its whole budget: finding nothing does not end it early, because
every iteration is an independent look at the same change, and the value of
the loop is in the number of looks. An autopilot flow's first loop runs the
budget chosen at the planning close, or for a quick autopilot the recommended
one; each loop after a bounded stop, an
automatic re-entry among them, runs one
the driver chooses from what the loop before it left, never more than that
first budget, except that a loop with something to fix runs at least 2,
unless the human's reply names one.
A loop that resumes a pending or interrupted iteration asks for and picks no
budget: it keeps the one already recorded.

**Iteration**:
One pass within a review loop: sync the branch with its base, review the
change, triage what came back, fix what the loop fixes, verify. Iterations are
numbered from 1 and run on across a flow's loops; a flow that has run none
sits at 0. A loop runs as many as its budget allows. A review pass labels its
reviewer prompts with its own pass number, counted from `01` on each branch; it
is not part of a loop.

**Clean iteration**:
An iteration whose triage left nothing to fix, so no fixer ran. An iteration
whose fixer ran but fixed nothing is not clean: its triage found something to
fix, and whatever blocking finding the fixer could not fix is now **open
blocking**.

A loop finishes **Ready** only on a clean final iteration that leaves no open
blocking finding - one found in this iteration or carried in from an earlier
one - and no **missing look**, and files no spec question, with CI green or
absent. Anything else is a bounded stop.

**Driver**:
The session that runs a driver loop or a review loop, starting
the fresh agents that do the work and keeping the run's record. A review
loop's driver syncs the branch with its base, starts the reviewers,
the fixer, the closer and, on a conflict, a resolver, triages what the
reviewers report, waits on CI, and decides the terminal state. It does not
edit the change: every line the loop fixes is the fixer's, and filing is
the closer's. In a clean iteration whose base sync resolved a conflict,
it corrects the PR body itself (**Checking the PR body** in the fixer's
brief): the body is what the PR claims, not the change. The one exception
is a host with no fresh subagent: there the review loop's driver takes the
host-capabilities **Start a fresh subagent** fallback, does the fixer's
and the closer's work in its own session, and records that as a host
fallback. A driver loop's driver starts one ticket subagent per ticket
and saves each ticket's report as it returns, then merges and closes the
ticket - a collapsed breakdown's merged, never closed; on a breakdown that
did not collapse, it then writes the release record, before the combined
branch's verification. On a stop report it saves, merges and closes nothing
of that ticket, stops refilling, and stops once the tickets in flight are
processed, naming every missing command.

**Reviewer**:
A fresh agent a review loop's driver starts for one axis - Standards or Spec -
in one iteration. It reviews the whole change from the base SHA, never from
the previous iteration's HEAD, and writes its findings, unranked, to a report
file. Two reviewers run every iteration, one per axis. A review pass starts
the same two reviewers once, outside any loop.
_Avoid_: spec review (for the Spec-axis reviewer or its report).

**Open blocking**:
A blocking finding the fixer could not fix. It is never filed: it carries into
the next iteration's triage - and, when a loop ends, into a re-entry's first
iteration - until a fixer fixes it, and while it stands in the final record it
blocks **Ready**.

**Missing look**:
An axis whose reviewer failed twice in one iteration, so that iteration
reviewed the change along the other axis only. A missing look in the final
iteration blocks **Ready**: nothing looked along that axis last.

**Fixer**:
A fresh agent a review loop's driver starts within an iteration, and only when
triage left something the loop fixes. It fixes, verifies, commits, corrects
any PR body statement its commit left unsupported (or records the corrections
that did not land when the body write fails), writes the iteration's review
record, and ends with the iteration: one fixer never sees another iteration's
work except through the records.

**Closer**:
A fresh agent a review loop's driver starts once, at termination, to turn the
loop's unfixed findings into filed findings and tell the PR what the loop did.
It reads only this loop's review records, and files nothing the driver's
triage marked met again; whether a finding is already filed is the driver's
call, never the closer's.

**Loop-authored lines**:
Lines the current review loop's own fix commits wrote. A major or nit on them
is filed, never fixed; a blocking finding on them is still fixed. A previous
loop's fixes are not loop-authored for the next one.

**Loop boundary**:
The `iteration` a review loop's driver reads before the loop's first
iteration. The loop's own records are those numbered above it; those at or
below it belong to earlier loops of the flow.

**Review record**:
The written account of one iteration: what was found, at what severity, what was
done about it, which issues were filed, and what CI said. Humans read it after
the fact; later iterations and loops read it for what earlier ones fixed and
filed, since no fixer or closer remembers anything the records do not say.

**Terminal state**:
One of the two ways a review loop can end: the PR marked ready, or a bounded
stop.

**Bounded stop**:
The terminal state of a loop that ended without the change being ready - because
its final iteration was not clean (it started a fixer, whose work nothing has
reviewed), left a blocking
finding its fixer could not fix, lacked one of its two looks, or filed a spec
question, or because its base sync failed, its known items could not be built,
or CI could not be called green. A stop is not a failed change and not a
successful one.

**Automatic re-entry**:
An autopilot review loop's bounded stop whose every reason the next loop can act
on without the human - an unclean final iteration, open blocking, a missing
look, a CI failure the change can fix, or an inherited failure. It posts a
re-entry comment - a marked comment of kind `reentry`, with no @mention -
instead of a question and leaves the issue to the watcher for another loop; the
third bounded stop in a row asks the human instead. After an inherited failure
the watcher starts that loop only once the base branch or the PR is no longer
failing.

**Flake rerun**:
The one permitted re-run of a failing CI check on the theory that it failed for
reasons unrelated to the change. The allowance belongs to the review loop,
not to the iteration: one per loop, spent or not, renewed when the next loop
begins. None is spent on an inherited failure. The watcher's one rerun of a
failing base branch's checks is not one, and spends none.

**Inherited failure**:
A failing CI check on a PR whose cause is on its base branch, not in its change.
The PR waits while the base is failing and is then synced again. It asks nothing
of the human, unless it ends the third bounded stop in a row. The PR of a base
breakage has none on that base: its failures are its own.
_Avoid_: upstream failure, unrelated failure.

**Base breakage**:
A failing base branch whose failed checks, however many, failed again when they
were rerun once, did not finish their rerun within an hour, or could not be
rerun. The watcher files one issue for it, labelled `base-broken`. It ends when
the base branch is green again or its fix has been merged.
_Avoid_: broken build, red main.

**Failing stretch**:
The failing commits of a base branch, among its newest, since its last green
one or since the merge of its last base breakage's fix. The watcher reruns the
failed checks once per failing stretch.
_Avoid_: red streak.

**Base stop**:
The failure stop, with the phase word `base`, on the issue of a base breakage
whose base branch is green again while work on the fix has started:
`needs-human` and a stop comment, made once per issue.
_Avoid_: green stop.

**Required check**:
A CI check that must pass before a change can land. Where branch protection
names them, those are the required checks; where it does not, every check on the
commit counts. A change with no checks at all is not thereby failing.

### Findings and triage

**Finding**:
One problem a review reports - about the change, from the review phase or a
review pass, or about the spec, from a spec review - or one disagreement a
**docs audit** reports between a repo's documentation and its code, or one
candidate a **code audit** or a **test audit** reports.
Only a finding about the change from the review phase carries a **severity**,
which the review phase assigns; the reviewer itself reports findings unranked.
A finding from a review pass carries none: the session that ran the pass
fixes it, declines it, or, when it is a spec question, puts it to a human,
unless a standalone review pass left it out, at the human's asking, as a
smell-baseline or Zen of Python finding. A finding about the spec carries no
severity: the spec review's session marks the item proposing its edit
material or minor, a human accepts or declines that edit, or an unattended
spec review applies it as recommended, and it is never filed. A docs-audit,
code-audit or test-audit finding carries no severity and
is never a **filed finding**: the human picks it for an interview or files it
with `orch.sh audit file`.

**Doc-agreement check**:
The Standards reviewer's check that a change leaves no documentation saying
something the code no longer does. It covers prose docs, comments and
docstrings, and agent and skill instruction files, and it reads the comments and
docstrings in the changed files and, elsewhere, only the passages that mention a
name the change alters or removes. A contradicted ADR is never edited: it is a
decision for a human, to amend it with a new ADR or change the code. A name or
place an ADR was written with, and that has since changed, does not contradict
it. _Avoid_: doc lint, docs drift check.

**Docs audit**:
An on-demand, read-only read of a whole repo, or a named area of it, for
documentation that says something the code does not do - the repo-wide
counterpart of the **doc-agreement check**, which sees only what one change
touches. It covers the same texts and follows the same ADR rule. Each finding
the human picks from it goes to a planning interview or is filed as an issue; it
changes no tracked file in the repo. _Avoid_: docs drift scan.

**Code audit**:
An on-demand, read-only read of a repo's source code - its git hot spots, or a
named area - for latent bugs, inefficiencies and architecture worth deepening,
which the review sees only where a change touches. Test files are read only as
evidence. A latent bug reaches the report only with a failure scenario
confirmed against the code. Each finding the human picks from it goes to a
planning interview or is filed as an issue; it changes no tracked file in
the repo.
_Avoid_: code scan, codebase review.

**Test audit**:
An on-demand, read-only read of a repo's test suite - its git hot spots, or a
named area - for refactors that cut its CPU cost without testing less.
Every candidate names the replacement that takes its place and why it tests
the behaviour as well; one that cannot is dropped, and cost only ranks the
rest. Each candidate the human picks goes to a planning interview or is filed
as an issue; it changes no tracked file in the repo. _Avoid_: test scan,
suite review.

**Audit run**:
One run of a **docs audit**, a **code audit** or a **test audit**, from its
scope to its hand-off. It keeps its working files together in one run
directory, apart from any flow: each area's findings file, the ranked
findings and the report. Two findings of one run **overlap** when their fixes
would change the same function or the same lines; filed together, each one's
issue names the other. _Avoid_: audit session, audit pass.

**Pattern finding**:
A finding whose claim holds at more than one place - one cause or one breached
rule recurring across sites. It lists every site, and its fix reaches or defers
each one.
_Avoid_: recurring finding

**Severity**:
Which of three roles a finding plays - how wrong the change is, and so which
findings the loop may fix without asking anyone:

- **Blocking** - the change is wrong: incorrect behaviour, a spec requirement
  missing or misimplemented, a security problem, a broken or missing test, or a
  failing verification command. Always fixed, in every iteration - or,
  when the fixer cannot, left open, holding the change out of ready.
- **Major** - the change works but carries real cost: a documented standard
  breached, a smell with teeth, scope nobody asked for. Fixed by the loop
  unless the fix needs a decision or would touch the loop's own fixes; filed
  otherwise. A major that is a spec question is filed and holds the PR out of
  ready.
- **Nit** - taste and judgement calls. Fixed by the loop only when it is a
  mechanical nit; filed otherwise.

A final iteration fixes only what is blocking: a major or nit found there is
filed, so a working change is never held in draft by a style finding - though a
spec question found there still holds it.

**Mechanical nit**:
A nit with exactly one correct fix, confined to the lines it names, changing
no behaviour and leaving no wording or taste to choose - a typo, an unused
import, a comment naming the wrong function, a broken link. Rewording prose is
never mechanical, however small.

**Spec question**:
A finding whose fix needs a decision about what the change does that the spec,
plan and deviations leave unsettled - silent, ambiguous, or self-contradictory
on it. A finding that the change contradicts what the spec clearly asks for is
blocking in a review loop, and fixed in a review pass, not a spec question; a
decision about structure only - which of two refactorings, which name - is not
one either. In a review loop only a major can be one; a review pass judges it by
content alone, with no severity. A spec question a review loop files holds the
PR out of ready, so a human rules on it before the PR is marked ready; one a
later loop meets again does not. One a review pass meets is neither fixed nor
declined: a standalone review pass puts it to the human, and one left unruled -
or met in a quick implementation - holds the PR in draft.

**Filed finding**:
A major or nit the loop did not fix, turned into an issue when a loop
terminates - because its fix needed a decision, was a spec question,
was not mechanical, landed on loop-authored lines, was found in a final
iteration, or the fixer could not fix it. It carries the reviewer's finding
and the loop's reasoning about it, including which of those kept it out of the
loop, deduplicated across a loop's iterations by the closer and across a
flow's loops by the driver's triage. Its **Filed** entry names its file and
line, so a later loop's triage matches a finding it meets again on file, line,
and claim. A filed finding enters **finding triage** against the whole codebase
rather than against one diff: a later loop that meets it again leaves it alone,
and tells the human it did.
A filed finding that is a spec question also holds the PR out of ready until a
human re-enters review. Findings the loop demoted on a human's earlier decision
are reported, never filed.

**Known item**:
Something a review has already dealt with - a finding waiting to be filed or
filed by a review loop, a road a rejected alternative closed, a deviation, a
finding declined by a review pass, or a question a spec ruling answered - that a
reviewer is told about so it does not raise it again. A reviewer raises a known
item again only when its location or cause has changed, and the Spec reviewer
reports a deviation no commit carries out. _Avoid_: known issue, duplicate

**Finding triage**:
Checking open filed findings against the current default branch and settling
each: closed as completed when the code it names has since been fixed,
otherwise to `ready-for-agent`, `ready-for-human`, or `wontfix`, with its
category kept or flipped - or, in a re-check, a finding already triaged left
as labelled. A finding whose fix needs a decision goes to a human, never to an
agent - unless the human sends it to a quick autopilot, whose unattended
interview takes that decision on their behalf. The findings are checked at the
default SHA and put to the human one
batch per source PR. It takes the findings still in `needs-triage`, or, as a
**re-check**, the open filed findings whatever their triage label. Not the
driver's triage, which ranks one iteration's findings inside a review loop. With
`--bundle`, it instead takes only the open findings already triaged to
`ready-for-agent` or `ready-for-human`, puts them to the human in one batch
across source PRs, and groups them by code area into bundles.

**Re-check**:
A finding triage that also takes open filed findings already out of
`needs-triage` - every one, one source PR's, or one issue. One still in
`needs-triage` is triaged as usual; one already triaged is closed as completed
when it no longer holds, and otherwise left as labelled unless the human names
another outcome.

**Bundle**:
One issue that carries several filed findings from one code area, so they are
worked on together. Its body restates each member - its claim, location at the
default SHA, and any options - so it reads alone. Each member is closed as a
duplicate of it. A bundle is not a filed finding: it carries no `review:` label,
and finding triage never takes it. _Avoid_: consolidated issue (a consolidation
item is a spec review's)

**Member**:
A filed finding carried by a bundle, closed as its duplicate.

**Default SHA**:
The default branch's remote tip at the moment a finding triage starts: the
commit every finding in that triage is checked at, and the one its comments
cite. Not a base SHA, which is a base branch's tip at the moment a flow or
quick implementation branched, or at its latest base sync.

**Source PR**:
The PR whose review loop filed a finding, named on the filed finding's
`**PR:**` line.

**Category**:
A filed finding's or a bundle's `bug` or `enhancement` label. An audit finding
filed with `orch.sh audit file` carries one too, set by its audit: `bug` or
`enhancement` for a code audit, `enhancement` for a test audit, `documentation`
for a docs audit. The closer
sets it from the finding's axis - `bug` for Spec, `enhancement` for Standards -
and finding triage keeps or flips it: a Standards finding that
is a real defect becomes `bug`, a Spec finding that is a nice-to-have becomes
`enhancement`. A bundle's is `bug` whenever any member's is. The issue of a base
breakage carries `bug`, set by the watcher.

**Root-cause fix**:
A fix that removes a defect's cause everywhere that cause acts - every copy of
the logic, every call site, every input it mishandles - rather than only the
reported instance. Its opposite, a **symptom fix**, makes the reported case pass
while the cause stays live elsewhere. _Avoid_: foundational fix, proper fix

**Branch verification**:
The verification command a repo's instructions name as its branch
verification: the combined-branch check, driver loop step f, runs it in place
of the full verification, and the implement handoff records it. A repo names
one when CI is its full gate; a repo that names none runs its full
verification at the combined-branch check.

**Ticket verification**:
The verification command a ticket subagent, fixer, resolver or review pass
session runs: the one a repo's instructions name as its ticket verification,
or the repo's full verification when they name none. It checks the code a
change can reach; the combined-branch check runs the branch verification where
a repo names one and the full verification otherwise, and CI runs the full
verification.

**Full verification**:
The verification command a repo's instructions name as its full verification:
the whole suite. It runs in CI, and once per branch at the combined-branch
check unless the repo names a branch verification. A repo that names no ticket
verification runs it for every ticket too.

**Re-callable command**:
An `orch.sh` command whose work can outlive one call. A call waits a bounded
time; when the work is still going it says so and exits, and running the same
command again on unchanged code goes on waiting for the same work while it is
still going, never starting a second copy beside it. `verification run`, `review
ci` and `spec-review wait` are re-callable.

### Hosts

**Host**:
The agent CLI that has the plugin installed and runs its skills - Claude Code,
Junie, and so on. "Junie" always means the Junie CLI, not the Junie plugin
for JetBrains IDEs. Claude Code is the reference host; every other host is
supported to the extent it can do what the plugin asks, and anything it
cannot do is reported rather than silently skipped.

**Capability**:
Something a skill needs its host to do - invoke a skill, start a fresh
subagent, start a fresh session - named for what it does rather than for any
host's tool. `docs/host-capabilities.md` says how each host provides each one.

**Host fallback**:
What a skill does instead when its host lacks a capability, or cannot use it
for the step at hand (a Junie CLI capability filter hiding one of the
plugin's agents, say), as documented in
`docs/host-capabilities.md`. Every fallback a phase takes is recorded under
**Host fallbacks** in its handoff, except the review phase's: it writes no
handoff, and records its fallbacks in the iteration's review record and the
loop's terminal PR comment; a quick implementation records its
fallbacks, including any taken during its spec review, under its PR body's
**Host fallbacks**; and a standalone review pass records them in its PR
comment, or reports them in the session when the branch has no PR - so a
reduced run is never mistaken for a full one.

**Subagent pool**:
A list of subagents a skill runs with at most a fixed number in flight, the
next started as each one returns, so a slow subagent holds back only its own
slot. `docs/host-capabilities.md` says how each host runs one.
_Avoid_: rolling pool, worker pool.

**Turn-final reply**:
One plain-text reply that ends a session's turn with no tool call in it,
holding a long block and then the question about it, its answer words spelled
out; the human's next message is the answer. It is never written beside a tool
call, since some hosts hide such text (ADR-0051). A block printed only so a
human watching can see it, asking nothing, is not one, and never ends the
turn.
