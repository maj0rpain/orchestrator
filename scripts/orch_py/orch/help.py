"""orch.sh's help noun (ADR-0067), a bare global command, also run as
`orch.sh -h`, `orch.sh --help` and a bare `orch.sh`: the command list, which
began as bash cmd_help's here-document and is now edited in place here. The
whole-text HELP comparisons in tests/test_entry_point.py pin the printed output
to the HELP constant; per-entry checks pin an entry's wording.

run(argv, context) takes the arguments after `help` and ignores them, as
cmd_help did, and the run's context, which it ignores too, printing the text and returning 0. A pipe closed before the text is all read
ends the process as SIGPIPE ended cat, through orch.cli's main.
"""
from __future__ import annotations

from orch.common import stdout_write

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import List

    from orch.cli import RunContext

# The command list. Its first line follows the opening quotes' backslash, so
# the text starts at "orch.sh"; each entry names its command at two spaces, its
# continuation lines indented past the command column.
HELP = """\
orch.sh - deterministic operations for the orchestrator flow

  doctor [--env|--flow]       diagnose the machine, the repo, and the active flow;
                              also `health`; what it reads from the repo is
                              listed in docs/repo-setup.md
  default-branch [--sha]      resolve the repo's default branch, as GitHub
                              reports it; --sha prints the default SHA instead,
                              origin/<default>'s tip as it stands, unfetched
  base set <branch>           set this checkout's base branch - the branch
                              flows and quick implementations fork from and
                              open PRs against; refuses a name that is not
                              a valid branch or that origin does not have.
                              Shared by every worktree, never committed; the
                              default branch's name clears it, when GitHub or
                              origin's HEAD named that default.
                              A git config git cannot read fails it with
                              cannot read git config after the write, which
                              is kept. An active flow keeps the base it
                              started with
  base set <branch> --flow    correct the active flow's own base branch
                              instead, leaving the checkout setting alone;
                              only while the flow has no branch (before
                              branch create, or after a redo). Stores
                              the name as given; refuses a name that is not
                              a valid branch or that origin does not have
  base show                   print the base branch in effect and its source:
                              set, or default
  base clear                  remove the setting, falling back to the default
                              branch; succeeds when nothing was set, save
                              that a git config git cannot read fails it with
                              cannot read git config after the unset, which
                              is kept
  parallel show               print the parallel cap, how many ticket
                              subagents a frontier runs at once: git config
                              orchestrator.parallel, else 3; 1 is sequential.
                              Dies naming the key and value when it is not a
                              positive integer
  route show                  print the default route, flow, quick, blueprint
                              or autopilot: git config orchestrator.route,
                              the clone's value before the user's global one,
                              or none when unset or empty. Dies naming the key
                              and value when it is none of the four
  autopilot settings          print the autopilot setting names, one per
                              line, in the order autopilot show lists them;
                              reads no config and validates nothing
  autopilot show              print the autopilot settings, each with its
                              source: orchestrator.autopilot.permission-mode
                              (no default), .cap (3), .handle (the repo's
                              owner), .rounds (2), .budget (3), .model and
                              .effort (no default; the agent setting's Claude
                              Code values or inherit), .auto-sync (true),
                              .github-reserve (20), .base-breakage (off, file
                              or fix; file) and .merge-batch (20).
                              Dies naming the key and value when one is out
                              of range
  autopilot active            exit 0 in an autopilot session (ORCH_AUTOPILOT=1),
                              1 otherwise
  autopilot rounds            print the Rounds line of the flow's issue's
  autopilot budget            plan comment (budget: its Budget line)
  autopilot start <issue> <plan-file>
                              the planning close's last step: refuse a closed
                              issue, one without ready-for-agent or one with a
                              phase label, validate the plan (## Autopilot block included),
                              refuse issues that wait for each other (a loop of
                              open blockers), naming the chain, post the plan as
                              the plan handoff comment, then add orch:spec. On
                              success prints two lines: the posted comment's
                              URL line and the label added; and for a blocked
                              issue a third, `waits for #<m>[,#<m>...]`, its
                              open blockers. A failure prints nothing on stdout
  autopilot candidates [<n>... | --all | --limit <k>]
                              one line per issue, `<n> eligible none|move|
                              override` or `<n> skip <reason>`: whether a
                              quick autopilot may send it. A number that is no
                              issue, a PR's included, is `skip missing`. A
                              blocked issue's eligible line ends in its open
                              blockers, ` waits #<m>[,#<m>...]`. Writes
                              nothing
  autopilot merge (<n>... | --all)
                              approve autopilot PRs for merging, each <n> an
                              issue or a PR number, --all every eligible PR of
                              an orch:done issue without needs-human: add
                              orch:merge to the PR, post the approval record
                              naming its head, and remove a needs-human a
                              merge, sync, ci or base stop left. One line per PR;
                              exit 1 when one was refused or failed, the others
                              approved all the same
  autopilot merge-candidates [<n>... | --all]
                              one tab-separated line per PR, every orch:done
                              issue's unless named: issue, PR, `eligible`,
                              `approved` or `skip <reason>`, and the CI verdict
                              (`-` where there is none). Writes nothing
  autopilot sync <issue>      add orch:sync to an orch:done issue, asking the
                              next tick to take in what origin's copy of its
                              PR branch has new, then merge the base branch
                              into it
  autopilot sync-finish       close a sync: move the PR's approval record to
                              the tip the sync pushed, when the approval covers
                              what the sync built on, then remove orch:sync and
                              release the claim
  autopilot sync-dropped <file>
                              stop a sync whose resolvers dropped the intents
                              in <file>: move the approval record as
                              sync-finish does, then needs-human, not
                              orch:sync, and a comment that says what follows
                              for an approved PR
  autopilot sync-fail <reason>
                              stop a failed sync, keeping orch:sync
  autopilot tick              git-exclude .orchestrator/ in the clone's shared
                              info/exclude, then one watcher pass, writing the
                              status file at its start, once the merge queue's
                              steps are over and at its end: while a GitHub API
                              rate-limit pause holds, the tick does nothing
                              else. Otherwise it reads the GitHub quota for the
                              early pause, cleans up this clone's stale claims
                              and closes
                              the issues of merged PRs. Unless an early GitHub
                              pause holds the tick, it then reads the CI of
                              the base branch in effect and of the base of each
                              flow's open PR and open base-broken issue, reruns
                              the failed GitHub Actions jobs of a failing one,
                              once until it is green again, and when that does
                              not help files one issue labelled base-broken: the
                              failed checks, what the rerun did, the first
                              failing commit, the repo's PRs merged since the
                              last green one and the end of the log (with
                              base-breakage fix, orch:spec too; with off it
                              reruns and files nothing). Once a human closed
                              that issue, it reruns and files nothing for the
                              base until it has been green again; from the merge
                              of the issue's own PR on it judges the base
                              afresh. It closes the newer of two open
                              base-broken issues of one base as a duplicate of
                              the older when no work on it has started. It
                              closes an open base-broken issue once its PR was
                              merged into a base other than the default branch,
                              or once the base is green and no work on it has
                              started; when work has, it stops the issue once
                              with needs-human, after its session has ended and
                              unless its PR has orch:merge. Then it
                              records the head of each PR given orch:merge by
                              hand and takes the label off, with a comment,
                              where it cannot count or others have pushed
                              commits since; and per base
                              branch it labels the issue of each approved PR
                              that conflicts with the base orch:sync, but with
                              merge-batch at 1 or, save for the fix, while the
                              base's CI fails, and takes one step: it combines
                              the approved PRs that merge cleanly, at most
                              merge-batch of them, opens one batch PR for them
                              and merges it once its CI is green, which each
                              PR in it is told in a comment, one GitHub still
                              shows open ten minutes later being closed, or
                              closes it when one of them or the base has
                              changed, when the repo does not take it, and then
                              builds none on that base for 24 hours, or when its
                              CI failed, also after one rerun of the failed
                              GitHub Actions jobs, and then tests its PRs in
                              halves until the one at fault is found; or,
                              where no batch can be built or merge-batch is 1,
                              it takes one approved PR, syncs it
                              in its side checkout when it lacks the base's
                              tip and the base has settled since the watcher's
                              last merge into it (it has a newer commit, or
                              30 seconds have passed), merges it once its CI
                              is green, or
                              sets it aside with needs-human when its CI failed,
                              it could not be synced, a wait on it ran too long,
                              the base's protection blocks it or GitHub refused,
                              holding the queue while the base's own CI fails,
                              save for the PR of that base's open base-broken
                              issue, the fix, which then goes first.
                              Then, unless
                              a usage limit pause or an early GitHub pause holds
                              the tick, it runs the hourly housekeeping (first
                              checks the ten labels, as the tick does
                              before its first label write - a stale stop,
                              paused or not, a breakage's issue filed, a sync
                              request or a claim, a recovery sync's, a ci or
                              base stop's and the merge queue's on a PR alone
                              included, but not the queue's claims for the
                              merge of a merge batch -
                              at most once a tick; then deletes session logs
                              older than 14 days and drops history file lines
                              older than a year, then the finished sweep
                              removes side checkouts and their branches; a
                              GitHub rate limit hit there ends the tick before
                              pickup), detects
                              done issues whose PR needs a sync (when
                              auto-sync is on) and labels them orch:sync,
                              or, while the CI of the PR's base branch fails,
                              files none and posts one base notice per head
                              commit on a failing PR, linking the open
                              base-broken issue of that base; once the base is
                              not failing, and for the fix also while it is,
                              it syncs such a PR in its side
                              checkout, one per base branch, and one that
                              still fails when synced is stopped with
                              needs-human, once per head commit; one whose
                              sync is refused or does not get through for an
                              hour is stopped with needs-human too, and again
                              at the same head if that recurs once the label is
                              removed;
                              leaving approved PRs to the merge queue, then
                              claims each open
                              phase-labelled or orch:sync issue (an open
                              base-broken issue first, then sync requests, then
                              the phase furthest along, oldest
                              first within each; a phase issue below the cap, a
                              sync request below the cap plus the sync slots,
                              half the cap rounded down; a phase issue with an
                              open blocker waits, and so does a review while
                              the CI of its PR and of the PR's base branch both
                              fail, unless that PR is the fix), makes or
                              reuses its side checkout (a phase issue only),
                              records the
                              base branch a base-broken issue names on its flow
                              and starts
                              `autopilot run` detached. Claude Code only;
                              needs orchestrator.autopilot.permission-mode
  autopilot tick --queue      the merge queue alone, between two ticks:
                              git-exclude .orchestrator/ as tick does, then look
                              once, with one GitHub request each, at the PRs
                              the last tick left waiting for their CI or their
                              mergeability, and with a git fetch at the base
                              branches yet to settle after a merge, and where
                              the checks have finished, the PR has changed or a
                              base has settled, check the merge approvals and
                              take the queue's steps as a tick does, writing
                              what they came to in the status file; no GitHub
                              call with no PR waiting and no base settled, or
                              while a GitHub pause holds
  autopilot watch [--every <seconds>]
                              repeat tick (default 60 s) until interrupted,
                              with tick --queue every 15 s between two ticks
                              while the last tick or look left it something to
                              look at;
                              one live watch per clone (a pidfile under the
                              git common directory), a failed tick reported
                              on stderr and the loop carried on
  autopilot run <issue>       the session wrapper a tick starts: runs claude -p
                              in the issue's side checkout, logging under
                              .orchestrator/autopilot/logs/; stops the issue as
                              limited on a usage or GitHub limit, else fails it
                              when the claim is still held at its exit (a
                              GitHub limit met before the session starts only releases it)
  autopilot ask <phase> <file>
                              post <file> as the phase's question comment
                              (@mentioning the handle), add needs-human, then
                              release the claim
  autopilot answer <phase> <file>
                              write the newest question and every later
                              comment to <file>; exit 1 when none follows or the
                              phase was re-entered after its question (or
                              re-entered with no question), 2 on any other
                              failure
  autopilot reenter review <file>
                              post <file> as a re-entry comment (no @mention,
                              no label change) and release the claim, so the
                              watcher starts another review loop; the third in
                              a row asks instead
  autopilot questions         list each open needs-human issue of an autopilot
                              flow, no flow state needed: a tab-separated
                              line of issue, kind (question, replied or
                              stop), phase and comment URL; one line saying
                              so when nothing is pending
  autopilot reply <issue> <file>
                              post <file> as a comment, then remove
                              needs-human; refused unless the label is still
                              on and no reply follows the newest question (a
                              re-entry comment is no reply)
  autopilot resume <issue>    remove needs-human from the issue, nothing else
  agent set <role> [--model <m>] [--effort <e>] [--global]
              [--host junie|antigravity]
                              set a role's agent setting in local config,
                              or global with --global. agent show lists the
                              roles; a refused value names the allowed ones;
                              inherit clears the key at that scope. Validates
                              everything before writing; refuses a call with
                              neither flag. --host sets that host's keys
                              instead, then syncs that host's copies;
                              --host antigravity takes --model alone
                              (flash_lite|flash|pro|inherit) and refuses
                              --effort
  agent show                  print each role's model and effort with each
                              one's source: local, global or inherit; a
                              disallowed hand-set value is marked invalid;
                              then the same for Junie, each line prefixed
                              junie, and for Antigravity, each line
                              prefixed antigravity and holding its model
                              alone, with no effort
  agent clear <role> [--model] [--effort] [--global]
              [--host junie|antigravity]
                              clear the host's keys, or only the one named,
                              in local config, or global with --global;
                              prints nothing of its own, even when nothing
                              was set; a syncing host's copies are then
                              synced, an Antigravity copy rewritten
                              without model:
  agent get <role> [--host junie|antigravity]
                              print exactly `model <alias|inherit>` and
                              `effort <level|inherit>`, each looked up local,
                              then global, else inherit - for --host
                              antigravity one line, `model <tier|inherit>`;
                              refuses a disallowed value, naming its key
  agent definition <agent>    print the four lines a skill on Antigravity
                              defines the plugin agent <agent> with: `name
                              <agent>-defined`, `description <its one-line
                              description>`, `model <tier|inherit>` - the
                              role's Antigravity tier, as agent get --host
                              antigravity reads it - and `system-prompt`,
                              naming the plugin's own agents/<agent>.md by
                              absolute path; refuses an unknown or role-less
                              agent, or one with no one-line description
  agent roles                 print the agent setting's roles, one per line
  agent sync [--host junie|antigravity]
                              write, refresh and delete this checkout's
                              copies of the plugin's agents for each
                              syncing host: .junie/agents/ to match the
                              Junie agent setting, .agents/agents/ with
                              Antigravity's tool names, mainAgent: false
                              and model tier. --host names the one syncing
                              host to sync, refusing any other; bare sync
                              syncs the detected host when it syncs copies,
                              else Junie, and Antigravity once the checkout
                              holds a local Antigravity setting or a marked
                              copy. Refuses an unmarked orch-*.md in the
                              way or an agent with a tool Antigravity
                              cannot name, changing nothing. A sync that
                              writes, updates or deletes an Antigravity
                              copy prints one orch: line naming them and
                              the new agy session they need
  repo show [--name|--host]   print the GitHub repo orch.sh works on and its
                              source: GH_REPO when set, else the checkout's
                              origin - never gh's default repo. --name prints
                              the bare [HOST/]OWNER/REPO alone, for gh -R;
                              --host its host alone, for gh api --hostname:
                              github.com for an OWNER/REPO repo, or GH_HOST
                              when it is set beside an OWNER/REPO GH_REPO.
                              Exits 1, naming GH_REPO, when neither resolves
  init <slug> [--issue N]     start a flow (refuses with exit 3 in a busy
                              checkout: a flow mid-pipeline - a done flow is
                              archived, unless a ticket worktree is left, and
                              the new one starts over it - or a branch the
                              plugin made with no PR yet and not retired
                              by a redo; refuses with exit 1
                              if the working tree has changes outside the
                              planning allowlist);
                              --issue adopts an already-open,
                              ready-for-agent issue N as the flow's spec
                              instead of leaving it unset. Records the base
                              branch in effect as the flow's own
  slug <text>                 normalise text to the kebab-case slug init would
                              store - lowercase, non-alphanumeric runs collapsed
                              to a hyphen, trimmed
  state get [key]             print state.json, or one key
  state set <key> <value>     update one of issue, budget (each a plain
                              number of 1 or more, or null) and
                              flake_rerun_used (true or false). Any other
                              value is refused, naming what the key takes.
                              Any other key is refused, naming the command
                              that owns it -
                              phase moves only through phase advance,
                              review ready, and redo
  phase advance               leave the current phase: validate the handoff
                              it writes for the next one (the spec handoff
                              from spec, the implement handoff from
                              implement; orch.sh handoff path <next phase>
                              prints its file) and the state the next one
                              needs (issue; branch, base_sha, pr), then record
                              the next phase and print the boundary. Leaving
                              implement is refused while the spec issue has
                              an open sub-issue in this repo, or when GitHub
                              cannot be read. On a
                              FAIL the phase stays. Refuses at review (use
                              review ready) and done
  phase boundary              print the block that ends a phase - the
                              handoff the current phase reads, and the
                              host's Next line
  handoff path <phase>        print the handoff path for a phase (in an
                              autopilot flow: fetch the handoff comment into a
                              scratch file under .orchestrator/ and print it)
  handoff post <name> <file>  in an autopilot flow: validate <file> and post
                              it as the issue comment tagged
                              `<!-- orch:handoff <name> -->` (01-plan,
                              02-spec, 03-implement); the newest wins, and a
                              failed post posts nothing
  handoff fetch <name> <file> in an autopilot flow: write the newest such
                              comment's body, marker stripped, to <file>; a
                              newest one tagged retired is no handoff
  handoff validate <file>     check each required section stands exactly once
                              and is non-empty
  handoff section <file> <heading>
                              print the body of the section headed
                              `## <heading>`, blank lines trimmed; a missing
                              file, a missing heading, or a repeated heading
                              is an error
  glossary terms              print every term name in the root GLOSSARY.md,
                              one per line, in glossary order
  glossary show <term>...     print the named entries exactly as written, in
                              the order asked, each once. A term matches its
                              name, case ignored, else an avoided alias
                              (scoped ones included), with # alias of <Term>
                              on stderr. Exits 1 naming each term with no
                              entry, every found entry still printed
  glossary match <file>...    print every entry whose term or unscoped avoided
                              alias the files mention - case ignored, from a
                              word boundary, any ending, any whitespace run
                              for a space - in glossary order, each once.
                              Exits 2 on a missing or unreadable file.
                              show and match put one blank line between
                              entries. An entry starts at a **<Term>**: line,
                              optionally after a - or * bullet, alone or with
                              its definition after it, and runs to the next
                              entry start, the next # line or EOF; an
                              indented _Avoid_: line gives it aliases.
                              With no root GLOSSARY.md, terms and match print
                              nothing; show exits 2. A root GLOSSARY.md with
                              no entries is an error: all three exit 2
  branch create               create orch/<issue>-<slug> off the flow's base
                              branch, recorded at init, recording that base
                              and its tip as the base SHA in state and in
                              the branch's git config, as branch off does.
                              Refuses with exit 3 in a busy checkout, its own
                              flow aside, changing nothing. When state.branch
                              records the branch and it exists, checks it out,
                              completes the branch's record from state where
                              it lacks the base or base SHA, and prints it,
                              base_sha untouched; when git refuses that write
                              it exits with git's status, printing no name. A
                              dirty tree or merge/am/rebase in progress is
                              discarded, or refused with exit 1 in an
                              interactive main checkout; exits 1 too, after
                              discarding the rest, naming any path git clean
                              left, such as a nested repository in a checkout
                              the plugin did not make; any other existing
                              branch is refused before anything is discarded
  branch off <name>           create and check out <name> off the base branch
                              in effect, recording that base on the branch
                              (branch.<name>.orchestrator-base in local git
                              config) and its tip at branching as the base
                              SHA (branch.<name>.orchestrator-base-sha), and
                              no state - for a quick implementation, which
                              keeps none. Refuses with exit 3 in a busy
                              checkout (see branch busy), changing nothing
  branch busy                 tell whether this checkout is a busy checkout,
                              from local git and state only: a flow
                              mid-pipeline (a state.json that cannot be read
                              counts as one), a branch the plugin made with no
                              PR yet (no branch.<name>.orchestrator-pr) and
                              not retired by a redo
                              (branch.<name>.orchestrator-retired, as branch
                              retire records), or
                              changes outside the planning allowlist, checked
                              in that order. Exit 0 printing nothing when
                              free; exit 3 printing the first that holds; exit
                              1 when the working tree or the local git config
                              cannot be read
  branch base-sha             print the current branch's base SHA as branch
                              off, branch create or branch sync recorded it;
                              a branch without one falls
                              back to the merge-base with its recorded base
                              branch (else the base branch in effect), on
                              origin if there, else local
  branch sync [--finish]      merge origin's tip of the current plugin-made
                              branch's base into it (never a rebase, never
                              the local base), record that tip as its base
                              SHA (branch config, and state when this
                              checkout's flow holds it), and push when it
                              tracks its own name. Such a branch first takes
                              in the commits its own remote's copy has and
                              the checkout lacks, by a fast-forward or a
                              merge; once in, their number is printed, "took
                              in <n> commit(s) from <remote>/<branch>", and
                              again on each rerun until a merge of them is on
                              the remote. Exit 3 on a conflict with the
                              remote's copy or the base, or on a pending
                              merge of either a failed sync left (nothing
                              fetched), the merge left in progress; exit 4
                              when the remote could not be reached, on a fetch
                              or a push it did not answer and that did not
                              land; exit 1 on a dirty tree, detached HEAD, a
                              merge in progress of neither, a branch
                              rewritten on its remote (the message gives the
                              command to keep either version), a merge git
                              could not start, a branch that is its own base,
                              or a branch the plugin did not make, nothing
                              moved but commits already taken in before a
                              base merge that could not start.
                              --finish goes on from a resolved and committed
                              conflict, by the newest merge on HEAD's
                              first-parent chain, searched only among commits
                              not on origin's base, with only single-parent
                              fix commits above it. Its second parent is on
                              origin's base: the base is not fetched; that
                              parent is recorded as the base SHA, and what
                              the remote's copy has new is fetched first and
                              taken in after. Or it is a tip this clone has
                              seen the remote's copy at: the sync is run as
                              above, both fetched. Then it pushes under the
                              same condition, printing the same lines. Exit 3
                              on a new conflict, with the remote's copy or,
                              in the second case, the base, the merge left in
                              progress: resolve it and run --finish again.
                              Exit 1 on any other newest merge or none, a
                              merge in progress, origin's base not resolving
                              locally, a dirty tree (after a merge of the
                              base, only when the remote's copy has commits
                              to take in) or a branch
                              rewritten on its remote, nothing recorded or
                              pushed, and on a merge git could not start,
                              what was merged and recorded before it
                              standing; exit 4 on a failed fetch.
                              Either form, when its push is rejected because
                              the remote's copy moved meanwhile, takes in what
                              is new there, as above, and pushes again, up to 3
                              retries, never forcing and never fetching the
                              base again. Exit 3 on a conflict there; exit 1
                              when the branch moved on every try or was
                              rewritten, on a dirty tree or a merge
                              git could not start, and at once, with git's
                              reason, on a push that failed with nothing new on
                              the remote; exit 4 when the branch cannot be
                              fetched or the push got no answer - the merges
                              and base SHA recorded, rerun to push. The tip
                              each push sends and the remote tip it replaces
                              are stored in the branch's git config first; when
                              they cannot be, nothing is pushed
  branch retire <old> <new>   rename <old> aside to <new>, republishing it on
                              origin and deleting the old remote ref, without
                              force-pushing over anything; records the
                              retirement on <new>
                              (branch.<new>.orchestrator-retired) once the
                              rename and its remote steps are done. A rerun
                              after the rename resumes the remote steps only
                              while origin still has <old>; a rerun of a
                              completed retire changes nothing on origin or
                              in local branches, records the retirement on
                              <new>, and prints <new>; an origin that cannot
                              be reached when the run starts exits 1 with
                              nothing changed
  issue publish <title> <body-file>
                              create a GitHub issue under ready-for-agent
                              and verify its title and label by reading them
                              back - recording no state; prints the number
  issue fetch <n> <file> [--json | --trusted]
                              write issue <n>'s body to <file>, recording no
                              state; for an audit-filed body, also prints one
                              line: cited files changed since <sha>: none, or
                              the changed files (unknown (<reason>) when not
                              comparable); with --json, for scripts, the issue as
                              one JSON object {number, title, body, labels:
                              [<name>], comments: [{author, createdAt, body}]};
                              with --trusted, the body, refusing with nothing
                              written an issue that is not trusted or whose
                              trust cannot be checked, the message saying
                              which, under autopilot too - without it an
                              attended read only warns
  issue update <n> <file>     replace issue <n>'s body with <file>, recording
                              no state
  issue comment <n> <file>    post <file> as a comment on issue <n>,
                              recording no state
  issue comments <n> <file> [--with-spec-review]
                              write every trusted comment on issue <n> to
                              <file>, in order, each opened by a line
                              <!-- comment @<login> <createdAt> --> - recording
                              no state; comments from other authors are
                              dropped with an orch: line on stderr; a comment
                              whose body opens with the ## Spec review heading
                              is left out; no comments is an empty file; with
                              --with-spec-review, comments opening with the
                              ## Spec review heading are kept
  issue triage <n> [--override]
                              move open issue <n> to ready-for-agent, removing
                              its other triage labels, verify by reading the
                              labels back, and post one comment saying so -
                              recording no state. Exit 0 when moved, or when
                              it already carries ready-for-agent (nothing
                              changed); exit 2, printing the label, on
                              wontfix or ready-for-human without --override;
                              exit 1 on a closed issue, a filed finding not yet
                              triaged (finding triage moves those) or a gh
                              failure.
                              A failed comment only warns
  issue triage <n> --check    the same read and walk, writing nothing: print
                              ready (it carries ready-for-agent), the held
                              label (wontfix ahead of ready-for-human), or
                              movable, exit 0; exit 1 where the write would
                              die. Not with --override
  issue labels <n>...         print one line per issue, in the order named: its
                              number, open or closed, then its labels joined
                              by ", " (no labels: only number and state);
                              exit 1, printing nothing, when the read fails or
                              a number is no issue, a PR's included; 1 on a
                              usage error - recording no state
  issue titles                print every open issue as <number><TAB><title>,
                              newest first; nothing when none is open; 1 on a
                              usage error or a gh failure - recording no state
  issue close <n> (--completed | --duplicate-of <m>) --comment-file <file>
                              close issue <n> as completed, or as a duplicate
                              of <m> (gh 2.102 or newer), with <file> as its
                              closing comment, in one gh call - reading
                              nothing back, labels unchanged, recording no
                              state
  issue ready <n>             exit 0 when issue <n> carries the repo's
                              ready-for-agent label, 1 when it does not, 2 on
                              a usage error or a gh failure - recording no
                              state
  issue next                  print the Next issue as <number><TAB><title>
                              and exit 0: the oldest open issue carrying the
                              repo's ready-for-agent label and no phase
                              label, that has no parent issue in this repo
                              and no open blocker; exit 1, printing nothing,
                              when none qualifies; 2 on a usage error or a
                              gh failure - recording no state. A parent in
                              another repository is no parent, with a warning
  issue blockers <n>          print one line per issue that blocks issue <n>, in
                              GitHub's order, one of another repository
                              included, as four tab-separated fields: its
                              reference (#<m>, or <owner>/<name>#<m> for
                              another repository); open, completed, not-planned
                              or duplicate; the merged PRs that closed it, each
                              <PR reference>:<base branch>:<merge commit>,
                              joined with commas, or -; and its title. Prints
                              nothing and exits 0 when it has none; 1 on a
                              usage error or a gh failure - recording no state
  issue block <n> --by N,N,...
                              mark open issue <n> as blocked by every --by issue
                              of this repo (a ticket or a closed one is fine)
                              and verify the links by reading them back.
                              Refuses, writing nothing, an issue blocking
                              itself, a loop of open issues waiting for each
                              other, and a ticket of a breakdown (use ticket
                              block for a blocker in the same breakdown, and
                              block its parent issue for any other). A link
                              already there is fine; re-running a failed run
                              finishes it
  issue unblock <n> --by N,N,...
                              remove open issue <n>'s blocked-by link to every
                              --by issue and verify by reading back; refuses a
                              ticket as issue block does. A link that is not
                              there is fine; re-running a failed run finishes it
  pr open <title> <body-file> [--label <name>]...
                              push and open a draft PR against the flow's base
                              branch, or, when a PR is already recorded,
                              update that PR instead (dying if it is closed,
                              merged or on another branch) - Closes its issue into the default
                              branch, Refs it into any other. With none
                              recorded but one open on the flow's branch (a
                              fork's ignored), records that PR on the branch
                              and in state, then updates it rather than
                              opening a second, saying so; a listing GitHub
                              cannot answer fails, changing nothing. --label,
                              repeatable, opens it carrying that label, read
                              back once the PR is recorded: one missing, or a
                              failed read, fails naming the PR; an update
                              adds each label the PR lacks. Refused
                              while the spec issue has an open sub-issue in
                              this repo, or when GitHub cannot be read
  pr publish <issue> <title> <body-file> [--draft] [--label <name>]...
                              push the current branch and open a non-draft PR
                              against the base branch branch off recorded for
                              it (else the base branch in effect) - Closes
                              <issue> into the default branch, Refs it into any
                              other - recording no state; prints the PR number
                              - for a quick implementation whose review pass
                              already ran. --draft opens it as a draft, for a
                              pass that met a spec question. --label as pr
                              open's. With an open PR on the branch already
                              (a fork's ignored), records it on the branch and
                              updates it - title, body, each label it lacks -
                              rather than opening a second, saying so;
                              --draft turns it back into a draft if ready,
                              and without it a draft stays one, with a
                              warning naming pr ready: it never marks a PR
                              ready. A listing GitHub cannot answer fails,
                              changing nothing. Refused while <issue> has an
                              open sub-issue in this repo, or when GitHub
                              cannot be read
  pr release [--force] <title> <body-file>
                              open the release PR: a non-draft PR from the
                              base branch in effect into the default branch,
                              its body one Closes line per still-open issue
                              a PR merged into the base branch since the
                              last release PR was opened refers to
                              (Refs/Closes/Fixes/Resolves #N; with no
                              earlier release, any PR merged into it), then
                              <body-file>. Refuses on the default branch,
                              while a release PR is already open (printing
                              it), and with nothing to close unless --force;
                              pushes nothing, records no state; prints the
                              PR number
  pr comment <file>           post <file> as a comment on the current
                              branch's open PR, recording no state; prints
                              the PR number. Exits 1 printing nothing when
                              the branch has no open PR, 2 when GitHub
                              cannot be read, the post fails, or the call
                              is wrong (no file, detached HEAD)
  pr comments <file>          write every trusted comment on the current
                              branch's open PR to <file>, as issue comments
                              does - recording no state; comments from other
                              authors are dropped with an orch: line on
                              stderr; no comments is an empty file. Exits 1
                              writing nothing when the branch has no open PR,
                              2 when GitHub cannot be read or the call is
                              wrong
  pr read <issue> <file>      write the body of the open PR whose issue line
                              is `Closes #<issue>` or `Refs #<issue>`, a
                              `---` line, then its diff, to <file> -
                              recording no state; exits 1 when no open PR
                              names the issue or GitHub cannot be read
  pr draft                    turn the current branch's open PR into a draft,
                              recording no state. Exits 0 when done or the PR
                              is already a draft (saying so), 1 when the branch
                              has no open PR, 2 when GitHub cannot be read or
                              the call fails (relaying gh's reason), the call
                              is wrong, or an active flow holds the branch
  pr ready                    mark the current branch's open PR ready, as pr
                              draft does: 0 also when it is already ready. Refuses (2) over
                              failed or unreadable checks
  pr fetch <file>             write the current branch's open PR body to
                              <file>, recording no state
  pr update <file>            replace the current branch's open PR body with
                              <file>, recording no state. Refuses, leaving
                              the body unchanged, unless <file> opens with
                              the PR's existing leading run of
                              Closes #<issue> and Refs #<issue> lines,
                              unchanged
  ticket publish <parent> <title> <body-file> [--blocked-by N,N,...]
                              create a ticket labelled ready-for-agent, its
                              `## Blocked by` section already written from the
                              --blocked-by issues, link it as a sub-issue of
                              <parent>, add a blocking edge for every
                              --blocked-by issue, and verify the links it just
                              wrote by reading them back - recording no state;
                              prints the number
  ticket next <parent>       print <parent>'s open sub-issues in this repo with
                              zero open blockers, in the order they were
                              published
  ticket list <parent>       print every sub-issue of <parent> in this repo,
                              open or closed, as <n> open|closed, in the
                              order they were published
  ticket close <n> [--unmerged]
                              close ticket <n>; refuses while ticket <n>'s
                              ticket worktree exists under this checkout and
                              its ticket branch has not merged into its
                              forked-from branch (or records none), leaving
                              the issue open - --unmerged closes it anyway
  ticket report save <n> <file>
                              store ticket <n>'s returned report at
                              .orchestrator/reports/<n>.md, replacing an
                              earlier save, after it git-excludes
                              .orchestrator/ in the clone's shared
                              info/exclude; a missing, empty or unreadable
                              file is refused (exit 1) and nothing is written
  ticket report show <n>     print ticket <n>'s saved report; exits 1 when
                              none is saved
  ticket reset <parent>      reopen every sub-issue of <parent> in this repo
                              closed as completed, and only those - one closed
                              as not planned, as a duplicate or with no reason
                              stays closed; also drops the saved reports of
                              the tickets it reopens and <parent>'s own saved
                              report
  ticket parent <n>          print <n>'s parent issue number, or nothing
                              when <n> has none; a parent in another
                              repository is none, with a warning
  ticket exists <parent>      whether <parent> already has a ticket
                              breakdown: prints sub-issues (it has any in this
                              repo, open or closed) or collapsed (none, but
                              its body has a line that is exactly `## Ticket`
                              outside a code fence); exits 1 printing
                              nothing when neither, 2 when GitHub cannot be
                              read, on a usage error, or when <parent> is not
                              a plain number
  ticket retire <parent>      retire <parent>'s ticket breakdown: close each
                              open sub-issue in this repo as not planned,
                              comment on every one in this repo, unlink it, and
                              cut every `## Ticket` section from the body;
                              afterwards ticket exists exits 1, and the
                              parent's breakdown save point is removed. A
                              repeat changes nothing
  breakdown publish <parent> <draft-file>
                              git-exclude .orchestrator/ in the clone's
                              shared info/exclude, save the approved ticket
                              draft (the first run only; a saved draft wins),
                              then publish every ticket not yet recorded, in
                              dependency order, each created with its
                              `## Blocked by` section written from its
                              blockers. A ticket an earlier
                              run recorded as created but not linked is given
                              the link and edges it lacks, and it alone has
                              that section rewritten, even when its sub-issue
                              link had already landed. The published marker is
                              written last. Prints the numbers in publishing
                              order. A save point already published writes
                              nothing: its numbers are printed again, or, when
                              it is stale (its breakdown gone or only partly
                              linked), it is refused, exit 1, naming ticket
                              retire
  breakdown state <parent>    print one word: sub-issues (a breakdown
                              published as sub-issues, every ticket the save
                              point records still linked), collapsed (one
                              collapsed onto <parent>), partial (a draft saved
                              but not recorded as fully published), stale (the
                              save point records a published breakdown
                              <parent> no longer has whole) or none. partial
                              alone is answered from the save point, reading
                              no GitHub; each word exits 0, and a failed read
                              or misuse exits 2
  ticket block <n> --by N,N,...
                              add a blocking edge on open ticket <n> for every
                              --by sibling (a sub-issue of <n>'s parent; a
                              closed one is fine) it lacks, verify the edges
                              by reading them back, and rewrite <n>'s body's
                              `## Blocked by` section to match. A repeat
                              writes no edge; re-running a failed run
                              finishes it
  ticket unblock <n> --by N,N,...
                              remove the blocking edge on open ticket <n> for
                              every --by sibling it has, verify the rest by
                              reading them back, and rewrite <n>'s body's
                              `## Blocked by` section to match (`None (can
                              start immediately)` once none is left). A repeat
                              removes no edge; re-running a failed run
                              finishes it
  ticket reclaim <parent>    recover what a dead implement run left: refuse
                              unless the branch is the run's own (the flow's,
                              or a quick/<parent>-<slug> made by branch off),
                              then discard its stray work, then per leftover
                              ticket, a ticket branch of the run's branch with
                              no worktree included - reported and merged: close
                              it, remove its worktree and branch; reported,
                              unmerged, its worktree still there: ticket merge
                              it (conflict <n>, exit 3), close, remove;
                              otherwise discard it, its saved report first, so
                              it is rebuilt. One line per action; a failed
                              write exits 1 naming the ticket. Exits 1 too
                              when git clean leaves a path on the run's branch
                              or in a ticket worktree, after discarding the
                              rest, naming the path, such as a nested
                              repository in a checkout the plugin did not make
  ticket merge <n>            land ticket <n>'s branch on the branch it was
                              forked from: rebase it onto that branch's tip
                              inside its ticket worktree, then fast-forward
                              that branch in whichever checkout has it - no
                              merge commit. Exits 1, changing nothing, when
                              the ticket worktree or that checkout is dirty,
                              or the branch is checked out nowhere; on a
                              rebase conflict aborts the rebase and exits 3,
                              both branches at their prior tips. A rebase
                              that fails any other way is aborted and exits
                              1, naming git's reason; an abort that fails
                              exits 1, leaving the worktree mid-rebase
  ticket-worktree add <n>     fork <current-branch>--t<n> from the current
                              branch's tip, record the forked-from branch on
                              it in local git config, check it out at
                              .orchestrator/worktrees/t<n> under this
                              checkout's top level, git-exclude .orchestrator/
                              in the clone's shared info/exclude, and print
                              the worktree's absolute path. Refuses when that
                              worktree or branch already exists. A failure
                              after the branch is made takes the worktree and
                              the branch back out, never with --force; where
                              git refuses part of that, the message says what
                              is still there, git's reason and the commands
                              that clear it. A branch a killed run left is
                              discarded by ticket reclaim
  ticket-worktree list        print <n> <path> for each ticket worktree under
                              this checkout's .orchestrator/worktrees/ only;
                              nothing, exit 0, when there are none
  ticket-worktree remove <n> [--unmerged]
                              remove ticket <n>'s worktree and delete its
                              ticket branch, never with --force. Refuses a
                              dirty worktree and, without
                              --unmerged, a branch not merged into its
                              forked-from branch, before removing anything;
                              --unmerged first aborts a git am, then a
                              rebase, in progress there, then drops the
                              ticket's saved report before it deletes a
                              clean worktree's unmerged branch; a merged
                              branch's report is kept. A worktree whose
                              directory was deleted outside git is cleared
                              the same way: git's record of it is removed
                              (never a prune) and the branch deleted under
                              the same merged rule; something else at its
                              path is refused, naming the path
  side-checkout add <slug> [--issue N]
                              run side-checkout prune first (its report on
                              stderr; a failed sweep is reported and add
                              carries on), then fetch the base branch in
                              effect, add a worktree
                              on no branch at origin/<base> under the main
                              checkout's .orchestrator/checkouts/<slug>, mark
                              it as a side checkout, git-exclude .orchestrator/
                              in the clone's shared info/exclude, and print its
                              path. --issue N records N, a quick
                              implementation's issue, in the marker; without
                              it the marker is empty. Refuses a missing or
                              non-numeric --issue before the sweep, a path
                              that already exists, and one whose folder is
                              gone while git still records a worktree there,
                              naming the commands that clear the record; a
                              failed fetch leaves no worktree. A failed marker
                              write takes the worktree this run made back out,
                              unless git refuses: then the worktree stays and
                              the error names it.
                              Run again after a killed or failed run that left
                              its worktree, it finishes that worktree with this
                              run's --issue, fetching nothing, and prints its
                              path. A failed marker write leaves that worktree
                              where it is. One with uncommitted changes or
                              untracked files, or whose status cannot be read,
                              is refused, naming the commands that clear it,
                              and so is a name another run is still adding
  side-checkout list          print <slug> <path> and then its flow
                              (flow <slug> <phase> #<issue>), its branch
                              (branch <name>), or (no branch), for each side
                              checkout of the clone - marked worktrees only -
                              followed by quick #<N> when it records an issue
  side-checkout issue         print the issue this side checkout records
                              (side-checkout add --issue); exits 1,
                              printing nothing, in a checkout that is no
                              side checkout, or records
                              no plain issue number, and 2 on a usage error
  side-checkout remove <slug> remove side checkout <slug>, never with --force.
                              Refuses an unknown slug, a worktree without the
                              side-checkout marker, uncommitted changes or
                              untracked files, and a ticket worktree inside it,
                              before anything moves; then archives any flow
                              into the main checkout's .orchestrator/archive/
                              and removes the worktree, leaving its branch.
                              Exits 1, the archive standing, when the removal
                              still fails
  side-checkout prune         the finished sweep:
                              for each finished side checkout, archive the
                              flow into the main checkout, remove the worktree
                              (never --force) and delete its branch with -D.
                              One is finished when GitHub reports a PR from
                              its branch merged into its base; every commit on
                              its branch is held by such a PR (one merged into
                              another branch does not count) whose head this
                              clone holds, since the sweep never fetches; its
                              tree is clean; and any flow in it is at done,
                              the checkout on that flow's branch. One holding
                              a flow is judged on the PR the flow records
                              alone, for both the merge and the commits held;
                              for one holding no flow, a fork's PR counts for
                              neither. Also archive the main checkout's
                              finished flow in place, its branch left checked
                              out. Reports every skip with its reason, and a
                              hand-made worktree holding a flow as left alone.
                              Removes nothing, exiting 1, when GitHub cannot be
                              read; exits 1 after a failed step, which leaves
                              that checkout as it stands
  audit begin <code|docs|tests>
                              make an audit run's working directory,
                              .orchestrator/audit/<kind>-<UTC timestamp>/,
                              git-excluded, recording the kind and the HEAD
                              commit in it; prints its absolute path and
                              nothing else. Never reuses a directory, removes
                              the one it made when a later write fails, and
                              reads and writes no flow state
  audit report <dir> <out.html>
                              render the audit run <dir>'s HTML report from
                              its ranked.md and area files into <out.html>,
                              printing its path. Refused, writing nothing and
                              leaving an earlier report as it was, when the
                              run's record, ranked file or an area file it
                              cites does not hold together; the page goes
                              through a temporary file beside <out.html>
  audit file --run <dir> <numbers>
                              file the audit run <dir>'s ranked findings
                              <numbers> (comma-separated) as issues, in number
                              order, each checked through the ranked file's
                              reader before any GitHub call. The body is the
                              finding's resolved fields as bold-labelled
                              paragraphs, a **Location:** line per location
                              and an **Audited at:** line with the commit
                              audit begin recorded; a field beginning with a
                              code fence stands below its label, after a blank
                              line, and a fence a field leaves open is closed
                              after it. Labelled needs-triage and
                              the category. An open issue with the title
                              files nothing. Then a **Related:** #a #b
                              paragraph is written into each issue whose
                              finding overlaps another picked one (an
                              already-open issue only while its body is still
                              the rendering, with or without a Related
                              paragraph, whose numbers are kept, else a
                              warning). Prints one line
                              per finding: number, issue, filed|open,
                              tab-separated; a rerun finishes a failed batch
  review begin                claim the next iteration, refusing once the
                              flow's budget is spent (5 when none is set)
  review path [n]             record path, .orchestrator/review/iteration-NN.md,
                              creating the directory if it is not there yet
  review file <major|nit> <title> --axis <spec|standards>
              --finding-file <f> --severity-reason <r>
              --location <<file>:<line>> --why <reason>
              [--spec-question <q>]
                              file a finding as a GitHub issue labelled
                              review:<severity>, the repo's needs-triage, and
                              bug (spec axis) or enhancement (standards
                              axis),
                              creating the labels if missing; prints the number.
                              The body is rendered from the parts - the finding
                              file, a line closing a code fence it leaves
                              open, then one labelled line per flag - and
                              refused before any write unless it parses back
                              to them. <line> is N or N-M
  review known-items <path> <loop boundary>
                              write the loop's known-items file to <path>,
                              overwriting it: ## Deviations from the implement
                              handoff, then ## Known items - Waiting to be
                              filed from each record above the boundary, Filed
                              from each at or below it, and the plan's
                              Rejected alternatives, each tagged with its
                              source; an empty heading reads None. Refused,
                              writing nothing, without either handoff
  review standards            print the reviewers' Standards: line - root
                              CLAUDE.md and AGENTS.md (with neither,
                              CODING_STANDARDS.md and CONTRIBUTING.md), then
                              the .md paths they mention in backticks or
                              Markdown links, then those mentioned there: two
                              hops, each path once, only paths that exist,
                              joined by ", "; Standards: none when none do.
                              A Standards: paragraph in a root agent file
                              replaces the crawl: its backticked entries are
                              printed as declared, path#Heading too; an
                              entry that does not resolve, a declaration
                              with no entries, or a root file or crawled
                              document it reads that cannot be read, fails
                              with an orch: message. Of the root files and
                              crawled documents, it reads the root files up
                              to the first that declares Standards:, never
                              a later one, and with no declaration the root
                              files and the hop-1 documents; a hop-2
                              document is listed but never read
  review ci [--no-wait] [<pr>]
                              classify the PR's checks - the flow's PR, or <pr>
                              with no flow state: green, failing, none, or
                              unreachable (pending too with --no-wait); exits
                              non-zero on failing and unreachable
                              Blocks at most ORCH_WAIT_BLOCK seconds (default
                              570; a value that is not a positive number is
                              refused): still waiting, it prints nothing,
                              says "orch: still running" on stderr and exits
                              75 - run it again; the 900 s total counts from
                              the first call, per PR and head commit, and is
                              forgotten once an outcome is delivered. The
                              waiting form first git-excludes .orchestrator/
                              in the clone's shared info/exclude.
                              --no-wait makes one pass: it prints pending
                              where the waiting form would wait, never sleeps,
                              reads no total and writes no state, wait file
                              or guard; a GitHub rate limit prints
                              unreachable at once. A refusal (usage, knob,
                              state, Repo or an exclude file that cannot be
                              written) exits 2
  review base-ci              print what the base branch's CI says for the
                              flow's PR, in one look that never waits and
                              writes nothing: unreachable, with the reason;
                              green, where the PR is that of the base's open
                              base-broken issue; failing, where the base is
                              failing now or being rerun, or the base commit the PR contains or
                              the one its failed checks were tested with is;
                              none, where none of the base's last 20 commits
                              has a check;
                              running, where one of those two still runs some;
                              or green. On failing and running the first
                              detail line is the base commit's SHA, then its
                              failed checks, or those still running, one a
                              line. Exits 1 on failing and unreachable; a
                              refusal (usage, state or Repo) exits 2
  review rerun <pr>           rerun the failed jobs of every Actions run
                              behind the failing checks review ci counts;
                              prints each run id. Exits 1 when a failing check
                              is no Actions run, 2 on any other failure
  review ci-log <pr>          print the failed-step log of each failing Actions
                              job behind the checks review ci counts, cut to
                              its last 200 lines; a failing check that is no
                              Actions run, or whose log cannot be read, gets
                              a line saying so
  review ready                mark the draft PR ready and set the phase to done,
                              refusing (1) over failed or unreadable checks,
                              printing the PR number; in a side checkout, a
                              pointer to the finish command on stderr
  review terminal             classify the last iteration: none, pending,
                              interrupted, malformed, unreadable (the record's
                              path cannot be had, the reason on the next line),
                              ready, or stop; exits non-zero on all but the
                              last two. A half-finished redo review's retired
                              record counts
  review resume               resume a review loop whose session died
                              mid-iteration, spending no budget: discard the
                              flow branch's stray work first (refused in an
                              interactive main checkout, exit 1; exit 1 too,
                              after discarding the rest, naming any path git
                              clean left, such as a nested repository in a
                              checkout the plugin did not make), then print
                              rerun <i> after clearing the dead run's
                              reviewer reports, next, or terminate. Exits 1
                              when review terminal says anything but pending
                              or interrupted
  review retire <n>           move every iteration-*.md into pre-redo-<n>/,
                              resuming into an existing one; refuses (moving
                              nothing) a name already in it
  spec fetch <file>           write the spec issue's body to <file>
  spec update <file>          replace the spec issue's body with <file>
  spec comment <file>         post <file> as a comment on the spec issue
  spec comments <file>        write every trusted comment on the spec issue
                              to <file>, as issue comments does; comments
                              from other authors are dropped with an orch:
                              line on stderr
                              all four act on the active flow's issue,
                              refusing once the flow is done; for any other
                              issue use issue <op> <n> <file>
  spec pause                  stop the spec phase's session once the spec is
                              written: write handoff/spec-paused naming the
                              flow's issue, then print the stop block naming
                              the host's way to start a fresh session; the
                              phase stays spec. Refuses without a recorded
                              issue, outside the spec phase, or once the flow
                              is done
  spec pause --round <k>/<n>  stop a flow's spec review session after round k
                              of n, k < n, has applied: write handoff/
                              spec-round naming the flow's issue, k+1 and n,
                              then print the stop block - a failed write
                              prints no block. The last round never pauses.
                              Refuses a malformed <k>/<n>, k not below n, and
                              as spec pause does
  spec round-dir <k>/<n>      make a flow's spec review round k of n ready
                              and print its directory, .orchestrator/
                              spec-rounds/<k>/: emptied (created when
                              missing) but for a new round-token, the lens
                              wait's own file; on round 1 every other round's
                              directory deleted; on a later round round
                              k-1's agent-lens (round 1's lens setting),
                              map-implementability.md and settled.md
                              copied in, each when it exists. Then write
                              handoff/spec-round naming the flow's issue, k
                              and n - a failed write prints no path. Run
                              again, it gives the same but for a new
                              round-token. Refuses a malformed <k>/<n>, k
                              past n, and as spec pause does
  spec round                  print the round a resumed spec review runs
                              next, from handoff/spec-round: "<k> <n>" - k+1
                              once round k's directory holds round-complete -
                              or "done <n>" once round n's does; "<k> <n>
                              applying" while round k's directory holds a
                              saved apply answer (an apply died: run
                              spec-review apply --resume), "<k> <n> waiting"
                              while it holds fundamental.md and an empty or
                              missing applied.log. Exits 1, printing nothing,
                              with no marker or one naming another issue; 2
                              on a malformed marker and on every refusal spec
                              pause makes
  spec-review begin <n> [--carry]
                              start a standalone spec review of issue <n>:
                              refuse while an active flow holds <n> - at spec
                              (pointing at next) or at implement or review
                              (pointing at redo) - or while its directory
                              holds a round whose apply died, naming the
                              resume and how to drop it; otherwise
                              git-exclude .orchestrator/ in the clone's shared
                              info/exclude, empty .orchestrator/spec-review/<n>/
                              and print its path, warning what landed when it
                              holds an unfinished round whose writes landed.
                              --carry, on rounds 2 and later, keeps its
                              map-implementability.md and settled.md
                              through the wipe, each when it exists. Either
                              way the directory then holds a new round-token,
                              the lens wait's own file.
                              Reads state.json only to compare, and never
                              writes it
  spec-review check <dir> [[--tickets] [--unattended] | --full <n>...]
                              validate a round's <dir>/batch.md before the
                              batch question: its grammar, the lens files and
                              their citations, every anchor (each item's and
                              each decision option's) matching exactly once,
                              and a dry run of the all answer, against
                              <dir>/spec.fetched.md, else <dir>/spec.md.
                              Writes only <dir>/view.md, touches no GitHub,
                              reads no flow state. Exit 1 with one orch:
                              line per error, each naming its batch.md or
                              lens-<name>.md line where it has one - every
                              violation it can stand behind in one run; a
                              structure violation stops it; exit
                              0 with the batch view on stdout, the same
                              bytes in <dir>/view.md (overwritten), and a
                              one-line summary on stderr naming view.md by
                              absolute path and saying to end the turn on
                              one plain-text reply with no tool call: the
                              view word for word, then the question.
                              --unattended (not with --full) ends that line
                              instead with "unattended: not a turn-final
                              reply; go straight on to apply", so it never
                              arms the paste guard.
                              --tickets validates
                              <dir>/tickets.md instead, before the ticket
                              question, as apply --tickets would take the all
                              answer: its grammar, each ticket item's anchor
                              against ticket-<t>.fetched.md, else
                              ticket-<t>.md, each ## Ticket item's against
                              <dir>/spec.md, and each edge against its
                              ticket's ## Blocked by - one orch: line per
                              problem, each naming its tickets.md line, or the
                              ticket view on stdout and in view.md - or, with
                              no open ticket affected, the stub, with any
                              earlier view.md removed and none named. The
                              checks that need GitHub stay in apply.
                              --full <n>... validates batch.md the same way,
                              then prints only the named items, any in
                              batch.md, each in full (findings, comments and
                              blockers quoted, Current and Proposed whole), in the
                              order named, that view in view.md; never with
                              --tickets
  spec-review wait <dir> <lens>...
                              wait, across calls, until <dir>/lens-<lens>.md
                              exists for every named lens (fidelity,
                              consistency, testability, implementability),
                              then print
                              "lenses back: <lens> <count>, ..." in the order
                              named, <count> the file's @@ finding lines. Run
                              in the response that starts the lenses. Exit 1,
                              nothing on stdout, naming the lenses still
                              missing after ORCH_SPEC_REVIEW_WAIT_TIMEOUT
                              seconds (default 900), polling every
                              ORCH_SPEC_REVIEW_WAIT_INTERVAL (default 5).
                              Blocks at most ORCH_WAIT_BLOCK seconds per call
                              (default 570): still waiting, nothing on stdout,
                              "orch: still running" on stderr, exit 75 - run
                              it again; the total counts from the first call,
                              per round and lenses, the round known by its
                              directory and the round-token its reset wrote,
                              forgotten once an outcome is delivered. A
                              directory with no round-token, or an empty one,
                              counts per directory and lenses; one that cannot
                              be read exits 1 naming it
  spec-review prompt <dir> <lens>
                              print <lens>'s whole prompt, for the session
                              to pass unchanged: one "<label>: <path>" line
                              per path in its lens-table row, every path
                              absolute, the findings file last. A missing
                              input (glossary.md, docs/adr/, settled.md, the
                              previous map-implementability.md) prints
                              "<label>: none"; Map file: and Findings file:
                              are always given. <dir> is a standalone
                              review's or a flow round's directory and must
                              hold spec.md and comments.md. fidelity only in
                              a directory under .orchestrator/spec-rounds/,
                              its Plan handoff what handoff path spec prints;
                              dies when that fails, and on an unknown lens
  spec-review apply <dir> <answer> --round <k>/<n> [--reasons <file>]
                    [--tickets <answer> [--ticket-reasons <file>]]
                    [--issue <n>] [--unattended] [--host-fallbacks <file>]
                              apply a spec review round's answer - recommended,
                              all, none, or an Other list of departures from
                              the recommendation such as 3B, -4, +2 (<n><letter>
                              a decision's option, -<n> an item declined or a
                              decision left undecided, +<n> a recommend-decline
                              item applied, every item not named as
                              recommended) - to <dir>/batch.md's items: each
                              accepted edit by exact anchor on
                              <dir>/spec.fetched.md (copied from spec.md on
                              the first run) into spec.md,
                              then the body published when it changed and
                              <dir>/changelog.md written and posted. Every
                              check runs before the first write: a malformed
                              batch or lens-<name>.md file, an anchor matching
                              no text or more than once, an unknown item or
                              option, or a bad --reasons line refuses it all.
                              With an applied edit and a ticket breakdown it
                              pauses before any GitHub write, printing the
                              breakdown kind, exit 3; the rerun's --tickets -
                              recommended, all, none, retire, or a list such
                              as 1, 3 - answers <dir>/tickets.md's items, each
                              ticket text edit applied to ticket-<n>.fetched.md
                              (copied from ticket-<n>.md on the first run that
                              finds it) or to the body's ## Ticket section.
                              Writes: ticket text edits, then one ticket
                              unblock per ticket losing edges, then one
                              ticket block per ticket gaining them, each with
                              its comma list of blockers, then the body, then
                              any ticket retire, then the comment, then the
                              changelog appended to <dir>/settled.md, then,
                              last, an empty <dir>/round-complete. The issue
                              is state's (read once from state.json, refusing
                              a done flow) or --issue's (state.json never
                              read); either way the body and comment go through
                              issue update/comment. Each GitHub write lands in
                              <dir>/applied.log; a failed one dies naming those
                              landed. A completed round is refused, and so is
                              an applied.log that no saved answer resumes
  spec-review apply <dir> --resume --round <k>/<n>
                              rerun an apply that died partway, with the
                              answer it saved in <dir> before its first
                              GitHub write, and no other argument; refuses
                              when <dir> holds no saved answer or the answer
                              is for another round
  review-pass begin <issue>   start a review pass of the current branch
                              against issue <issue>: refuse on a detached
                              HEAD, on the base branch, and while an active
                              flow holds <issue> or the branch (pointing at
                              next, or at doctor --flow for an unknown phase);
                              otherwise print the next free report prefix
                              .orchestrator/review-pass/<branch>/iteration-NN,
                              branch name used whole, git-excluding
                              .orchestrator/. Never wipes; reads state.json
                              only to compare, and never writes it
  review-pass known-items <issue> <path> [--deviations <file>]
                              write the pass's known-items file to <path>,
                              overwriting it: ## Deviations from the PR body,
                              or the --deviations file in its place, then
                              ## Known items - the declines under Review in
                              the PR body and in each comment with both Review
                              and Host fallbacks, and the Spec rulings lines
                              of the PR's comments and the issue's
                              "Spec ruling:" comments, each tagged with its
                              source; an empty heading reads None. With no
                              open PR, only the rulings and --deviations are
                              read. Refused, writing nothing, on a missing
                              --deviations file or an unreadable GitHub
  finding-triage scan [--all] [<issue> | --pr <n>]
                              read-only: sort each open review:<severity>
                              finding still in the repo's needs-triage - or
                              the one <issue>, or those whose **PR:** is <n> -
                              against origin/<default>, fetched only when
                              there is a finding to print a line for, one line
                              apiece:
                              <issue> TAB <pr> TAB <file>:<line> TAB <result>
                              TAB <detail> TAB <state>; result unchanged,
                              changed (detail: the newest touching commit's
                              full SHA), gone, or unknown (detail: why), an
                              empty pr or detail printed -, fetching
                              refs/pull/<pr>/head before calling a SHA
                              unreachable; state: the triage-role labels the
                              issue carries, comma-joined in role order
                              (needs-triage, needs-info, ready-for-agent,
                              ready-for-human, wontfix), or - for none.
                              --all: every open review:<severity> finding
                              whatever its triage label - the re-check - and
                              an explicit <issue> need not be in needs-triage
  finding-triage apply <issue> <close-fixed|wontfix> --comment-file <file>
  finding-triage apply <issue> <ready-for-agent|ready-for-human>
                       --category <bug|enhancement> --comment-file <file>
                              finding triage's write on one finding (bundle is
                              its other write): post <file> under the AI
                              disclaimer, remove every other triage-role label
                              it carries, then close it as completed
                              (close-fixed) or as not planned labelled wontfix,
                              or label it with that state, keeping
                              review:<severity> and leaving exactly the one
                              category - the outcome's label and the category
                              each created only where missing, never with
                              --force. --category is required on the open
                              outcomes and refused on the closing ones; state
                              labels are the repo's names for the roles
  finding-triage bundle --title <t> --body-file <f> --state <ready-for-agent|ready-for-human>
                       --category <bug|enhancement> <member>...
  finding-triage bundle --into <B> <member>...
                              group already-triaged filed findings: create
                              one bundle issue, titled <t> with <f> as its
                              body, labelled finding-bundle, the state and the
                              category, each created only where missing -
                              never a review: label - and print its number; then
                              comment each member "Bundled into #B" under the
                              AI disclaimer and close it as a duplicate of the
                              bundle (gh 2.102 or newer), keeping its labels.
                              Every member is checked first, nothing written
                              on a refusal: an issue of the repo (a PR's
                              number is refused), open, a filed
                              review:<severity>, exactly one of
                              ready-for-agent and ready-for-human, none of
                              needs-triage, needs-info and wontfix; at least
                              2 for a new bundle. --state may not be
                              ready-for-agent with a ready-for-human member,
                              nor --category enhancement with a bug member.
                              A member failure dies naming the members left
                              open (or not confirmed closed, where the close
                              may have landed) and the --into command that
                              resumes.
                              --into <B>: close the members into the open
                              finding-bundle issue B, never editing it, nor
                              commenting a member twice; a member already
                              closed into B (a trusted "Bundled into #B"
                              comment) is skipped, the others are checked
                              as above (one is enough)
  redo review                 retire the branch and PR, reopen the spec
                              issue's tickets closed as completed, reset the
                              loop, retire the implement handoff (orch.sh
                              handoff path review) into handoff/pre-redo-<n>/,
                              and step the flow back to implement - refuses
                              unless the review loop ended in a bounded
                              stop
  redo spec [--new-issue]     step the flow back to spec, keeping the existing
                              issue by default and retiring its ticket
                              breakdown (ticket retire) so the redone spec is
                              broken down again; --new-issue closes it and
                              clears state.issue so orch-to-spec starts fresh;
                              the spec handoff and any implement handoff
                              (orch.sh handoff path implement, and review)
                              move into handoff/pre-redo-spec-<UTC timestamp>/;
                              the attempt's branch and PR are retired too
                              (branch to -redo-<n>, PR closed, redo_count
                              bumped when a branch is retired)
  verification run <command>  run <command>, one shell command line, with
                              bash -c detached from this call, in a process
                              group of its own, so stopping the call stops
                              nothing. First git-excludes .orchestrator/ in
                              the clone's shared info/exclude. Blocks
                              ORCH_WAIT_BLOCK seconds (default 570; a value
                              that is not a positive number is refused).
                              Finished in time: prints the command's stdout
                              and stderr whole and exits with its status; a
                              command that itself exits 75
                              is delivered as exit 1 with an orch: line
                              naming its real status. Still going: stdout
                              empty, stderr "orch: still running after <n>s -
                              run the same command again", exit 75. The same
                              line run again on the same checkout, HEAD and
                              working tree attaches to the live run, never
                              starting a second; a finished result nobody
                              collected is delivered once, forgotten only once
                              printed whole, and the next call starts a fresh
                              run. Nothing about a delivered run is kept.
                              Working tree = tracked changes and unignored
                              untracked files, by content; ignored files never
                              count. A finished result is stale only when the
                              tree matches neither the state its run began on
                              nor the one its command left: it is dropped and a
                              fresh run starts. A live run is stale once HEAD or
                              the tree changed: it is stopped by its process
                              group (TERM, then KILL after
                              ORCH_VERIFICATION_GRACE, default 5 s) and a fresh
                              run starts; when the tree changed under two runs
                              in a row, the call stops the second, starts none
                              and exits 1 naming the remedy. Another command's
                              run is left alone. A working tree git cannot diff
                              or list is refused, exit 1, with git's reason.
                              orchestrator.verification.timeout (git config,
                              default 3600 s, fractions allowed) is the ceiling:
                              a run past it is stopped and delivered as failed
                              with an orch: line, exit 1. Records of checkouts
                              that no longer exist are cleared by the next call
  verification stop <checkout>  stop every live verification run of <checkout>
                              or a ticket worktree under it (TERM, then KILL),
                              removing its record; exits 1 when a group
                              survives the KILL. The autopilot wrapper runs it
                              when a session ends
  status                      human-readable summary of this checkout's flow,
                              then one line for every other checkout holding
                              a flow and every side checkout
  archive                     move the live flow into .orchestrator/archive/,
                              leaving the entries that belong to no flow in
                              place: archive/, checkouts/, spec-review/, audit/,
                              review-pass/, autopilot/, breakdown/,
                              reports/, verification/ and wait/
                              (refuses, naming each, while a ticket worktree
                              is left under this checkout). In a side
                              checkout, the flow moves to the main checkout's
                              .orchestrator/archive/ and the worktree is then
                              removed, never with --force: a dirty one is
                              reported and kept, the archive still made
"""


def run(argv: List[str], context: RunContext) -> int:
    """`orch.sh help`: prints HELP, whatever <argv> and <context> hold."""
    stdout_write(HELP)
    return 0
