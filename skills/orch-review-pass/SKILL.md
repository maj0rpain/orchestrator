---
name: orch-review-pass
description: Run a review pass - one look at a change by the orchestrator's two reviewers, orch-reviewer-standards and orch-reviewer-spec, with no loop around it - no budget, no severity, no fixer, no closer, nothing filed; the session that runs it fixes what it agrees with and records what it declines and the spec questions it meets. Use from orch-quick-implement's step 6 before its PR opens, and standalone, outside any flow, when a human runs /orchestrator:review-pass <issue> or asks for a review of the current branch against a given issue.
---

# Orchestrator review pass

One look at a change by the orchestrator's two reviewers, with no loop
around it. A quick implementation runs one before its PR opens, and a human
may run one on demand. This skill is the one definition of it.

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

## Review pass

One look at a change by the two reviewers, `orch-reviewer-standards` and
`orch-reviewer-spec`, with no loop around it: no budget, no severity, no
fixer, no closer, nothing filed. A quick implementation runs one before its
PR opens (the `orch-quick-implement` skill's step 6), and a human may run one
on demand (see **Standalone review pass**). A review pass has no driver: the
session that runs it fixes what it agrees with itself.

The caller names the spec issue and says where the declines, spec questions
and host fallbacks go. A caller with deviations to hand - a quick
implementation, whose PR does not exist yet - also names a file of them, for
step 3's `--deviations`.

1. **Begin.** Run `bash "$ORCH" review-pass begin <issue>`. If it dies,
   relay its message and stop. It refuses a detached HEAD, the base branch,
   and an issue or branch that an active flow holds: that change belongs to
   that flow, never to a review pass. Otherwise it prints this pass's report
   prefix, `.../iteration-NN` - `<prefix>` from here on - and `NN` is this
   pass's number. Each pass on a branch takes the next number, so a second
   pass never overwrites the first.
2. **Base SHA.** Run `bash "$ORCH" branch base-sha`. That is the base
   branch's tip that `branch off` recorded, or that its latest base sync
   moved it to, or, on a branch made without it, the merge-base with its
   base branch.
3. **Start both reviewers.** First build the pass's known items: run
   `bash "$ORCH" review-pass known-items <issue> <prefix>-known.md`, adding
   `--deviations <file>` when the caller handed one. It writes the earlier
   passes' declines, the spec rulings and the deviations to that file. If it
   dies, relay its message and stop the pass, as a failed review does. Then
   resolve the standards documents, once for the pass: `bash "$ORCH" review
   standards` prints one line, `Standards: ` and the repo's standards
   documents, every path one that exists (a declared list may name a section,
   `path#Heading`), or `Standards: none`; keep it
   verbatim, for both reviewers and any restart step 4 makes. Then
   start `orch-reviewer-standards` and `orch-reviewer-spec` at once, both in one
   message, each as a fresh subagent, never a fork, which would inherit this
   context. Start each as `docs/host-capabilities.md`'s **Start a fresh
   subagent** row describes for the host: on Claude Code, the Agent tool with
   `subagent_type` set to `orchestrator:<agent>`, both on the `reviewer`
   setting: run `bash "$ORCH" agent get reviewer` once, at the pass's start, per
   **Agent settings** in `docs/host-capabilities.md`. Each prompt carries these
   seven variables and nothing else - no issue body, no diff, no brief:

   ```
   Base SHA: <base SHA>
   Spec issue: #<issue>
   Iteration: <NN>
   Report path: <prefix>-<standards|spec>.md
   orch.sh: <the path ORCH holds>
   Known items: <prefix>-known.md
   Standards: <the line review standards printed>
   ```

4. **A failed review.** A missing report, or one that says the base SHA did
   not resolve or the diff was empty, is a failed review, not a clean one.
   Start that reviewer again once. If it fails a second time, stop the pass
   and tell the human which axis failed. A pass never claims an axis nobody
   looked along.
5. **Fix.** Read both reports, and fix, yourself, every finding you agree
   with that is not a spec question (step 7). Use no fixer agent, no closer,
   no severity, no budget, and file nothing. Commit the fixes as one commit.
   After the fixes, run the repo's ticket verification (a `Ticket verification:
   <command>` line in its instructions, else its full verification).
   Run it in the foreground and wait for it (host capability *Run a long
   command*), through `verification run`, a **re-callable command**:
   `bash "$ORCH" verification run '<command>'` at the longest timeout, and run
   the same line again while it exits 75, which means still running. Never
   background it and sleep, poll or kill it. A call the host stops is run again,
   as one that exited 75 is.
   The Spec report's `## Set aside` lines are not findings: each is a
   requirement a known deviation set aside on purpose - one the caller
   handed in with `--deviations`, or, in a standalone pass, one the PR
   body's **Deviations** heading lists - and that record of the deviations
   already carries it: a quick implementation's PR body, under
   **Deviations**, or the open PR's own. Fix none of them, and record none
   as a decline or a spec question.

   **Pattern findings.** A finding whose report bullet carries a `Sites:`
   list is a **pattern finding**: its claim holds at every listed site, the
   first, its leading `file:line`, included. When you agree with one, fix
   every listed site, not only the first. Before committing, grep once more
   for each pattern you fixed: a new site the grep finds within the same
   mechanical reach - the same fix, applied the same way - is fixed in the
   same commit. Each site you do not fix, a listed one or one the grep
   found, is recorded as its own decline line (step 6), carrying that
   site's own `file:line`, the pattern's claim and your reason.

   **Strengthen, don't relax.** Fix the code under test. Never delete or
   weaken an assertion or a fixture the spec names to get a run green. A
   finding you cannot get green without that is a **spec question** (step
   7), recorded as one, never a decline, so a quick implementation's PR
   opens as a draft. A reviewer's test-cost finding against a case the spec
   names is not one: it is declined under **Spec-named tests**, never a spec
   question.

   **Spec-named tests.** A case the spec's Testing Decisions name
   explicitly - a specific behaviour, input or failure - at the seam they
   give for it outranks a test-cost finding (see
   `docs/adr/0070-a-test-case-the-spec-names-outranks-the-standards-axiss-test-cost-check.md`).
   When some finding's fix would delete or weaken a test, read the spec's body
   once: `bash "$ORCH" issue fetch <issue> <file>`, into a `mktemp` file
   outside the working tree, opened with the Read tool. Decline, never fix
   and never record as a spec question, a finding whose fix would leave no
   test asserting a named case at its seam, and a Duplicated coverage or
   Expensive seam finding against a test of a named case that names no
   surviving test - the test that will still assert the case after the fix.
   Its reason is the Testing Decisions line that names the case. Deleting one
   of two tests that both assert the case, folding cases into one
   parametrized test, sharing setup, or moving the test to another seam the
   spec agreed for the case keeps it asserted: judge that finding as any
   other. A spec with no Testing Decisions declines nothing under this rule;
   when the read fails, decline every finding whose fix would delete or weaken
   a test, with the reason `spec unread`.

   A doc-agreement finding is not a smell-baseline finding: a standalone
   pass keeps it. One that says
   the change contradicts an ADR is a spec question (step 7), never fixed or
   declined, since an ADR is never edited.
6. **Declines.** Record each finding you decline, one line each:
   `` `file:line` - <claim> - <reason> `` - its `file:line`, or `-` when the
   report gave `-` for its location; the finding's claim, in a few words;
   and your reason for declining it - for a **Spec-named tests** decline,
   the Testing Decisions line that names the case, or `spec unread`. If you
   declined none, the record says `None declined.` The caller says where
   this record goes. A spec question is never declined.
7. **Spec questions.** A finding is a **spec question**, the third outcome
   beside fix and decline, when its fix needs a decision about *what the
   change does* - its behaviour - that the spec, plan and deviations leave
   unsettled: silent, ambiguous, or self-contradictory on it. A pass has no
   severity, so judge it by the finding's content alone. This is the
   glossary's **Spec question** entry, as it applies to a pass. A finding
   that the change contradicts what the spec clearly asks for is not one:
   fix it. A decision about structure only - which of two refactorings,
   which name - is not one either: fix or decline it as any other finding.
   Never fix a spec question by picking a behaviour, and never decline one:
   hand it to the caller. Record each, one line each:
   `` `file:line` - <the open behaviour, phrased as a question> ``,
   with `-` in place of `file:line` when the report gave `-` for its
   location. The caller says where this record goes, and what happens to
   the PR. See
   `docs/adr/0043-a-spec-question-met-in-a-review-pass-reaches-a-human-before-the-pr-is-ready.md`.

A host that cannot start the reviewers natively takes
`docs/host-capabilities.md`'s **Start a fresh subagent** fallback, with the
prompt above. Record each fallback where the caller puts host fallbacks.

## Standalone review pass

A human may ask for a review pass on demand -
`/orchestrator:review-pass <issue>`, or in plain words - after a quick
implementation, say, or on any branch. It reviews the branch they are on, from
its base SHA, with the given issue as the spec. It is **Review pass** above with
the differences below, never a review loop: no budget, and nothing filed. See
`docs/adr/0029-a-review-on-demand-is-a-review-pass-not-a-loop.md`.

The issue number comes from the human: the command's one numeric argument, or
the issue they named. With no number, ask for one and wait. Never take it from
`state.json` or the active flow. `--no-smells` may come before or after the
number, and leaves out the Standards reviewer's smell-baseline and Zen of
Python findings (step 2). `--smells` stops the pass before `review-pass
begin`: say that smells are now shown by default, and that `--no-smells`
hides them. Any other argument starting `--` stops the pass before
`review-pass begin`: say so, naming the argument.

By default a standalone pass shows everything, as a quick implementation's
pass, **Review pass** above, does: every smell-baseline and Zen of Python
finding is fixed or declined like any other. `--no-smells` exists for passes
that stop converging: in PR 138's retro every pass listed 7 to 9 minor
smells, fixing them added new diff for the next pass to pick at, and the
passes never converged. A quick implementation's pass always keeps them: it
is one look, and the only Standards look the change gets before its PR
(ADR-0021).

1. **Run the pass**: **Review pass** steps 1 to 4, with the human's issue.
   When step 1 dies because an active flow holds this issue or this branch,
   its message names the command to run instead.
2. **Earlier declines and questions.** Before fixing anything, read what
   earlier review passes on the branch's PR declined and asked. Run
   `bash "$ORCH" pr comments <prefix>-comments.md`:
   - exit 0: the PR's comments are in the file (an empty file when there
     are none from trusted authors). Also run
     `bash "$ORCH" pr fetch <prefix>-body.md` for the PR body; if it fails,
     stop and say so, relaying its reason;
   - exit 1: the branch has no open PR; there is nothing to read, and the
     pass goes on as if no pass had run before;
   - exit 2: GitHub could not be read; stop and say so, relaying its
     reason.

   An earlier review pass is the PR body - a quick implementation's pass -
   or any comment, carrying both a **Review** and a **Host fallbacks**
   heading; its declines are the lines under **Review**. `None declined.`
   contributes nothing, and a comment without both headings is ignored.
   Drop every finding in the two reports that matches an earlier decline,
   and keep it aside for step 5. A finding matches when it names the same
   file and makes the same claim, judged on the claim's substance, never on
   a title or wording alone; line numbers are ignored, since they move
   between passes. A finding at `-` matches on the claim alone, and an
   older decline line with no claim matches on file plus reason. The
   reviewers were already told these declines, through **Review pass** step
   3's known items, and hold back what they carry; this drop is the
   backstop for a finding a reviewer raised again anyway.

   Also read every **Spec questions** heading in the PR body and comments:
   its lines are the PR's **earlier spec questions**. They are never matched
   as earlier declines - only lines under **Review** are - and `None.`
   contributes none. An earlier spec question is **ruled** when a **Spec
   rulings** heading in any PR comment lists it, or when a `Spec ruling:`
   comment on the spec issue already answers it. Keep the earlier spec
   questions not yet ruled for step 3, beside the pass's own. With no open
   PR there are none.

   Whether or not there is a PR, read the spec issue's comments with
   `bash "$ORCH" issue comments <issue> <prefix>-issue-comments.md`; if it
   fails, stop and say so, relaying its reason. Its `Spec ruling:` comments
   are the rulings already recorded - by an earlier pass, or by this one
   before a commit or push failed (step 4).

   Then, only when the human passed `--no-smells`, drop every
   smell-baseline finding and every Zen finding still kept, and count them
   together: that count is step 5's hidden smells. A **smell-baseline
   finding** is a Standards-report finding whose Source reads
   `possible <smell> (judgement call)`, with `<smell>` one of the twelve in
   `agents/orch-reviewer-standards.md`'s **Smell baseline**. A **Zen
   finding** is a Standards-report finding whose Source begins
   `zen of python`. A Source beginning `root-cause check`,
   `test-cost check`, `doc-agreement check` or `glossary parse check`, or
   naming no baseline smell and not beginning `zen of python`, is never
   hidden; nor is any Spec-report finding. A smell that matched an earlier
   decline is already under **Previously declined** and is not counted.
   Hidden smells are neither fixed nor declined. The reviewers are unchanged:
   the Standards reviewer still reports smells and Zen findings.
3. **Fix, decline and ask**: **Review pass** steps 5 to 7, on the
   findings step 2 kept, with three differences.
   - **Ask first.** Before fixing anything, put the spec questions - the
     pass's own (**Review pass** step 7) and the earlier ones step 2 kept -
     to the human as one batch, each with a recommended answer and its
     reason, and wait. A question a `Spec ruling:` comment on the spec issue
     already answers (step 2) is not asked: that comment rules it, and the
     change is fixed per it below. A question the human leaves without an
     answer stays **unruled**.
   - **Post each ruling.** For each question the human ruled, post one
     comment on the spec issue, `Spec ruling: <question> - <answer>`, with
     `bash "$ORCH" issue comment <issue> <file>`. When a post fails, stop the
     pass before the commit, naming the ruling not recorded and relaying
     its reason: that question stays unruled, and nothing is committed.
   - **Fix per the rulings.** Then fix the change per each ruling, recorded
     ones from step 2 included, beside the other fixes: every fix, ruled
     ones included, lands in step 4's one commit.

   The pass's declines, rulings, unruled questions and host fallbacks go to
   step 5 below.
4. **Commit and push.** The fixes are one commit, as the pass says. When the
   branch has an upstream (`git rev-parse --abbrev-ref @{upstream}`
   succeeds), push it, so an open PR shows the fixes. With no fixes there is
   nothing to commit or push. When the commit or push fails after step 3
   posted rulings, stop and say the fix did not land: the rulings stay on
   the spec issue, and a rerun finds them there (step 2) and does not ask
   them again.

   **A moved branch** is the one failed push that stops nothing. Git's own
   output tells it, with no fetch: a `[rejected]` line ending in `(fetch
   first)` or `(non-fast-forward)`. Any other failed push, `[remote
   rejected]` included, is handled as above. Keep the commit, run no fetch,
   merge, rebase or force-push, and carry on: the PR body check still runs,
   and step 5's report says the commit is not pushed and how to land it. That
   depends on whether the branch's git config records a base, which `git
   config --get "branch.$(git branch --show-current).orchestrator-base"`
   prints:
   - **a base**: run `/orchestrator:sync`, which takes in origin's commits
     and pushes the fix;
   - **nothing** (exit 1), a branch the plugin did not make, which
     `/orchestrator:sync` refuses: merge origin's copy of the branch in and
     push, by hand (`git pull --no-rebase`, then `git push`).

   After the commit and push, when the branch has an open PR (step 2's
   `pr comments` exited 0), run **Checking the PR body** in
   `agents/orch-fixer.md` (under the plugin root), against the base SHA
   **Review pass** step 2 read, fetching the body afresh: step 2's copy
   predates the commit. Its outcome goes to step 5's **PR body**. With no
   fixes there is no commit, and no check.
5. **Report.** Write `<prefix>-comment.md` to **Comment shape** in
   `docs/pr-writing.md` (under the plugin root), which owns its skeleton
   and style; this step adds only the comment's own parts.
   - **Lead**: the pass's outcome - what it fixed, declined and left open.
     After **A moved branch** (step 4) it also says that the fix commit,
     named by its SHA, is not pushed, and what the human runs to land it.
   - **Summary and Evidence**: the commit is step 4's fix commit.
     **Summary** says what the fix changed. **Evidence** comes from that
     fix's test runs only, never invented: each test it wrote or ran that
     now passes, with the red run of each that failed first, and as its
     last line the verification command it ran after the fix, with `pass`
     or `fail`.
   - **Seven headings**, in order:
     - `## Review` - the declines, or `None declined.`;
     - `## Previously declined` - each finding step 2 dropped as an
       earlier decline, as its `file:line` and claim, or `None.`;
     - `## Spec rulings` - each ruling step 3 posted, as
       `<question> - <answer>`, or `None.`;
     - `## Spec questions` - each question left unruled, as **Review
       pass** step 7 records it, or `None.`;
     - `## Host fallbacks` - each fallback taken, or `None (<host>).`;
     - `## Smells` - exactly one line: `Included.` by default, or
       `<N> hidden (--no-smells).` with `--no-smells`, N being step 2's
       count, 0 included;
     - `## PR body` - step 4's check's outcome value, `Not checked - no
       commit` when the pass made no commit, or `Not checked - no open PR`
       when it committed on a branch with no open PR. After **A moved
       branch**, the check's **An unpushed commit** line follows the outcome.

   **Smells** is its own heading, never a line under **Review**, so a
   later pass's step 2 reads no smell as a decline.

   Then, when the branch has an open PR (step 2's `pr comments` exited 0),
   set its state before posting:
   - **Unruled questions.** When at least one question is left unruled, run
     `bash "$ORCH" pr draft`. It does nothing to a PR already a draft. On
     failure, relay its reason, say the PR stayed ready, and name the open
     questions in the session.
   - **Marking ready.** When the PR's body or comments carry at least one
     spec question under a **Spec questions** heading, every one of those
     is ruled - in this pass, or as step 2 found - and none of this pass's
     own is left unruled, run `bash "$ORCH" pr ready`. A draft held for any
     other reason, with no spec question in its body or comments, is never
     marked ready, and neither is one whose fix commit **A moved branch**
     left unpushed, since the PR lacks the fix: say that a review pass run
     after the commit lands can mark it ready. On failure, relay its reason
     (a failed or unreadable check included) and say the PR stays a draft.

   Either way, then post the report: run
   `bash "$ORCH" pr comment <prefix>-comment.md`:
   - exit 0: the comment is posted; tell the human, with the PR number it
     printed, and repeat the **Lead**'s unpushed commit and what to run, if
     any;
   - exit 1: the branch has no open PR; report the declines, the previously
     declined findings, the spec rulings, the unruled spec questions, host
     fallbacks, the **Smells** line, the **PR body** outcome and any
     unpushed commit with what to run in the session instead. The questions
     were still asked, and the rulings are on the spec issue;
   - exit 2: GitHub could not be read, or the post failed; stop and say so,
     relaying its reason. Never report this as nothing declined.

A standalone review pass does not lift the planning edit guard (ADR-0006,
ADR-0025). In a session where planning ran and neither a flow nor a quick
implementation lifted it, the pass's first edit is denied: stop, and tell the
human to run the review pass in a fresh session.
