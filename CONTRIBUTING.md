# Contributing

How the plugin is laid out, the authoring rules its docs lint enforces, and
how to develop and test it. What the plugin does is in
[README.md](README.md) and [docs/how-it-works.md](docs/how-it-works.md).
The docs lint is `scripts/test/docs_lint.py` over `orch.docs_lint`, and its
registry (`scripts/orch_py/orch/docs_lint/registry.py`) lists every rule it
enforces, in the order it runs them. `all.sh` and the fragment workflow start
the linter through that entry, the one way to start it.

## Reporting a bug

Found a bug or want to propose a change? Open a GitHub issue on this repo -
label it `needs-triage` if it isn't already.

## Develop

```
claude --plugin-dir /path/to/orchestrator     # load the working tree directly
claude plugin validate .
scripts/test/all.sh                           # the full verification; run before each commit, and what CI runs
```

While iterating, run only the tests you are working on, from
`scripts/orch_py/`: `python3 -m pytest <file>`, or `-k <name>` for the tests
whose names match. Run `scripts/test/all.sh`, the one verification, before each
commit; CI runs it on every PR. It runs two parts on the default python - the
`/opt/orch-dev` venv's when that venv has an executable `bin/python`, else
`python3` from `PATH` (`ORCH_TEST_PYTEST_VENV` names another venv, so a test
can plant one): the docs linter, `scripts/test/docs_lint.py` from the repo root
(the part `docs_lint`), then the whole pytest suite, `-m pytest -n auto -q -rfE`
from `scripts/orch_py/` (the part `pytest`). Then it runs the suite again on
Python 3.9, the minimum version (the part `pytest-3.9`), when the
`/opt/orch-dev-3.9` venv has an executable `bin/python`, as in the autopilot
image. That pytest alone has the venv's `bin` first on its `PATH`, so the
`python3` a test starts is 3.9 too. `ORCH_TEST_PYTEST_VENV_MIN` names another
venv for it and, set but empty, leaves the part out; it is also left out when
the default python is itself 3.9. Every part has `ORCH_TEST_QUIET=1`, and runs
even when an earlier one failed.
Each part's output goes straight to the terminal, and any non-zero exit fails
that part, a pytest run with no result included. It ends on one verdict line on
stdout, `all.sh: PASS`, or `all.sh: FAIL (<part>, ...)` naming each failed part
in run order, and exits 0 on a pass, 1 otherwise. First it checks that the
default python imports pytest, pytest-xdist and pytest-timeout; when it cannot,
it runs no part, names `scripts/orch_py/requirements-dev.txt` on stderr, prints
`all.sh: FAIL (pytest)` and exits 1, under CI or not. A 3.9 venv that cannot
import them gets the same hint and fails `pytest-3.9` alone. pytest runs with
`PYTHONDONTWRITEBYTECODE=1` and a `--basetemp` under a temporary directory of
all.sh's own, removed on exit, INT and TERM too. The pytest settings load
`tests/xdist_prewarm.py`, which acts on an xdist run alone, in the process that
starts the workers: it compiles the package and the tests once, before the
workers start, into a temporary bytecode directory the workers share and the
run removes, so the checkout still gets no `__pycache__`; and on a machine with
more than 4 CPUs it sizes `-n auto` to the physical cores plus 2, never more
than the CPUs. `PYTEST_XDIST_AUTO_NUM_WORKERS`, when set, sets the count
instead. Keep that: the plugin sees the host's CPUs, not a container's limits,
so the variable is what keeps the test runs of an autopilot container within
its memory (`ORCH_MEMORY`), and ignoring it once stalled the merge queue
(#7115). `tests/test_xdist_prewarm.py` holds it. The plugin calls pytest's own
assertion rewriter, which is no public interface, so a change of the pytest pin
in `requirements-dev.txt` is checked against it.

**The Python package.** Every noun is Python (ADR-0067): it lives in the
`orch` package, `scripts/orch_py/orch/`, and its tests are pytest, in
`scripts/orch_py/tests/` (still no top-level `tests/`). Each noun's code sits in
the package module of the concept it serves, and the package owns the noun list
(`cli.NOUNS`). `orch.sh` stays the one entry point: after its `python3` check
it hands every argument to the package with one `exec`,
which runs it as `python3 -m orch <noun> <arg>...` would, in place of orch.sh,
so stdin, stdout, stderr and the exit code are the noun's own. It runs it
through the entry script beside the package, `scripts/orch_py/orch_entry.py`,
rather than `-m`: `-m` puts the caller's directory ahead of `PYTHONPATH` and
the standard library, so a `json.py` or `orch.py` there would shadow the
package or its imports, and Python 3.9 has no `-P`. A script avoids that
with no `sys.path` handling of its own on a usual start: Python puts the
script's own directory first on `sys.path`, never the caller's, so `orch` is
the package beside it, and the entry script imports `orch/__main__.py`'s
`main` and runs it. Only when the interpreter's safe-path flag is set
(`PYTHONSAFEPATH` or `-P`, Python 3.11+), which leaves that directory out, do
the entry script, `hook.py`, `autopilot_container.py` and `dashboard.py` each
put the real path of their own directory first on `sys.path`, inline before
their first `orch` import, never the caller's directory and never on
`PYTHONPATH`. Being a file, not a `-c` program held in a bash string, the entry
script is the very file the tests run.
`orch.sh` and every hook line start it as `python3 -S`, which skips the `site`
import the standard-library-only package has no use for. For the same start
time, a module the entry or a hook imports on every run keeps `typing` and
`dataclasses` out (`typing`'s names are imported under `TYPE_CHECKING =
False`, and a record is a `collections.namedtuple`) and imports what only one
branch needs inside that branch; `tests/test_hooks_import_cost.py` pins it for
the guard hooks', the grilling hook's, the quick-implementation hook's and
`orch.sh help`'s early-return calls, and for the Autopilot session module's
import, which loads no `typing`.
A module's `TYPE_CHECKING = False` block, the assignment and its
`if TYPE_CHECKING:`, goes after the module's last module-level import.
The package
directory never goes on `PYTHONPATH`, which would split a plugin path holding a
colon and hand the directory on to every command the noun starts; the caller's
own `PYTHONPATH` is left as given. `help`'s option spellings, `-h` and
`--help`, and a bare `orch.sh` run `help`. The entry point,
`orch/__main__.py`, is in syntax every python3 compiles (no annotations,
f-strings or `from __future__` imports) and imports the rest of the package
only after its version check. With no `python3`
on `PATH`, orch.sh's `orch_python_require` dies before doing anything, exit 1,
naming `orch.sh doctor`, whatever the noun, an unknown one included; the
package's entry point dies the same way below Python 3.9. `doctor` and `health`
themselves, which cannot point at doctor, name the install instead, on both
sides. The package makes one run context before it dispatches any noun:
`orch.cli`'s `run_context` resolves the checkout root (`orch/root.py`), so
every noun, `help` and an unknown one included, dies outside a checkout, and
binds the git adapter there, beside the environment. Every noun's entry is
`entry(argv, context)`, followed only by keywords that are not location, and
the noun table states each row's module and entry.
A converted noun kept the bash noun's arguments, stdout, exit codes and
`orch:` messages, and its bash module and section file were deleted with it.
The package uses only the standard library; the dev dependencies (pytest,
pytest-xdist, pytest-timeout) are pinned in
`scripts/orch_py/requirements-dev.txt`, which the autopilot image installs into
a venv at `/opt/orch-dev`, on its own Python, and into one at
`/opt/orch-dev-3.9`, on Python 3.9, which is not on `PATH`.
Locally: `python3 -m venv .venv && .venv/bin/pip
install -r scripts/orch_py/requirements-dev.txt`. From `scripts/orch_py/`,
`python3 -m pytest` runs the whole suite, `-k <name>` the tests whose names
match, `-n <workers>` (or `-n auto`) spreads them over xdist workers.
Every test's whole protocol, its setup, call and teardown, also runs under the
protocol bound (`tests/protocol_bound.py`), which no failure cancels, unlike
pytest-timeout's own timer: at twice the test's effective pytest-timeout
timeout (its `timeout` marker, else `--timeout`, else `PYTEST_TIMEOUT`, else
the settings' `timeout`), it dumps every thread's stack to the real stderr and
ends the run, or under xdist crashes the worker so the run fails naming the
test; it is off when that timeout is 0 and under `--pdb` or `--trace`, and a
run that sets pytest's `faulthandler_timeout`, whose timer would replace the
bound's, is refused as a usage error. A
fixture teardown stops the processes it started as Popens through conftest's
`stop(*started, group=False)`, which kills every one through the real
`os.kill` or `os.killpg`, then waits at most `TEARDOWN_WAIT` seconds for them
all, and the pids it only recorded, with no Popen to wait for, through
`kill_recorded(*pids, group=False)`, which kills them the same way and waits
for none.
`orch.sh` itself (its `python3` check and its handoff to the package) is tested
by pytest, in `test_entry_point.py` and `test_dispatch.py`, and `all.sh` in
`test_all_sh.py`, each run as a process.

The docs lint is Python too: each rule lives in the `orch.docs_lint` rule
module of its subject, which the rule descriptions in this file name, and a
rule's tests are pytest cases, in
`scripts/orch_py/tests/test_docs_lint_<subject>.py`, on plugin roots built in
`tmp_path`; `tests/test_docs_lint.py` tests the CLI and the entry.

CI (`.github/workflows/test.yml`): a `minimum-python` job runs `all.sh` on
the runner's Python 3.9, the minimum, on `ubuntu-24.04`, on both a PR and a
push to `main`. A PR also runs `all.sh` in the autopilot container as one
`container` job, with `ORCH_TEST_PYTEST_VENV_MIN` empty, since the
`minimum-python` job runs the suite on 3.9 beside it, and a final `suite` job,
which runs no suite, needs both and passes only when both did. The container
job also checks the image's `base` stage (it holds the shared tools and a
Python 3.9 venv that uid 1000 can run, and an image built with a package list
starts with its layers unchanged) and the image's `EXTRA_APT_PACKAGES` and
`EXTRA_BUILD_COMMAND` build args. It then has the up script build and start the
dashboard over a volume with one status file, and checks that it answers, on the
loopback address only, that it runs as uid 1000 with the volume mounted
read-only, that its image holds no `claude`, `gh` or `node` and no image its
settings file, and that removing it leaves the autopilot's volume. Before
its builds, the job restores the `base` stage's layers (the
base apt packages, `gh`, Claude Code and the two Python dev venvs) from the
repo's GitHub Actions cache, still builds the image from the PR's commit and
writes the cache; every build shares those layers because that stage takes no
build arg, and a cold or unreadable cache costs time only. A push to `main` does
not run the container job; in a separate job, it builds the image from scratch
with no cache read and writes the cache, so every PR's first run starts warm.
Every job that runs `all.sh`
starts it with SIGPIPE ignored (`trap '' PIPE`), so the PR gate sees what main's
run sees and the ignored disposition catches write-error bugs; the default
disposition is covered by local runs where the shell starts at it (a WSL shell
may not). The suite runs on a
PR's `opened`, `synchronize` and `reopened`; a newer run for the same PR
cancels the older one, and a push to `main` is never cancelled. The changelog
fragment check has its own workflow (see the fragment paragraph below).

A case lives once, in the tests of the module it exercises. The Standing
module's tests (`scripts/orch_py/tests/test_standing.py`) own what a transition
does on its own: its writes, its write chain (the "writes that landed: ..."
wording) and the claim staying held when a write fails partway. Each command's
tests own its refusals, usage, success path and own messages, plus exactly one
partway-failure case, which shows the command passes its own reason first and
exits 1.

orch.sh's own code is all Python: every noun's code is in the Python package
(see The Python package above), each helper in the package module of the concept
it serves, whichever modules call it, and a noun reaches GitHub through the
Python gh adapter, `scripts/orch_py/orch/gh.py`. There is no bash module
directory: orch.sh sources nothing, and no script sources a bash module. The
concept modules with no noun - the Checkout module (`orch/checkout.py`), the
Trust module (`orch/trust.py`), and the Filed finding, Liveness, Session log,
Standing, Blockers, Comments, Issue timeline, Marked comment, Base notice, Merge
approval, Merge queue, CI stop, Base CI, Base breakage, Rerun, Breakage
issue, Breakage end, Queue steps, Merge step, Batch step, Batch PR, Batch
suspects, Batch landing, Batch refusal, Clone record, Merge settle, Merge sync,
Merge batch, Merge wait, Queue look, Queue status, Queue work, Tick step and
Autopilot session modules
(`orch/filed_finding.py`, `orch/liveness.py`, `orch/session_log.py`,
`orch/standing.py`, `orch/blockers.py`, `orch/comments.py`,
`orch/issue_timeline.py`, `orch/marked_comment.py`, `orch/base_notice.py`,
`orch/merge_approval.py`, `orch/merge_queue.py`, `orch/ci_stop.py`,
`orch/base_ci.py`, `orch/base_breakage.py`, `orch/rerun.py`,
`orch/breakage_issue.py`, `orch/breakage_end.py`, `orch/queue_steps.py`,
`orch/merge_step.py`, `orch/batch_step.py`, `orch/batch_pr.py`,
`orch/batch_suspects.py`, `orch/batch_landing.py`, `orch/batch_refusal.py`,
`orch/clone_record.py`, `orch/merge_settle.py`, `orch/merge_sync.py`,
`orch/merge_batch.py`, `orch/merge_wait.py`, `orch/queue_look.py`,
`orch/queue_status.py`, `orch/queue_work.py`, `orch/tick_step.py`,
`orch/autopilot_session.py`) - are
Python modules only. The hooks are Python too: `scripts/orch_py/hook.py` runs
the `orch.hooks` package, which reads the Flow state, triage-label, planning
allowlist, Autopilot session and host modules the nouns read, each the one
definition, with no bash copy.

**Line width** is 80 columns: no covered line is longer than 80. It covers
every `*.md` under `skills/`, `agents/`, `commands/` and `docs/`, the root
`README.md`, `CONTRIBUTING.md`, `GLOSSARY.md` and `CLAUDE.md`, and every
whole-line `#` comment of every `*.sh` under `scripts/`, a line whose text
after its leading blanks starts with `#`, inside a heredoc body too; never
`CHANGELOG.md`, `changelog.d/` or other shell code. Frontmatter, fenced code,
table rows, lines with a URL, a line-1 shebang, `# shellcheck` directives and
one-token lines are exempt. `scripts/dev/width.py` (`orch.width`) is the one
rule, in two forms: `width.py [--root <dir>] <file>...` checks the given
files, judging coverage by each file's path inside `--root` or else its own
git repo root, and
`width.py --root <dir>` scans every covered file under `<dir>`. It names each
over-long line's file, line and length, and exits 0 with or without findings.
In the first form without `--root`, a git that cannot start is refused once,
before any finding: `width.py: git could not be started (<reason>) - install
git and put it on PATH` on stderr and exit 1; the `--root` forms need no git.
The docs lint's line width check (`orch.docs_lint`'s `width.py`) judges the
second form's files in process, and reports one it cannot read as unchecked,
where `width.py` gives no line for it.
The project's edit hook, `scripts/dev/hook-edit-width.py`
(`orch.width_hook`), runs the rule and, for a `.sh` file, shellcheck on each
edited file, and on each `.md` or `.sh` file a Bash call changed in the
checkout holding its cwd (a PreToolUse snapshot of the dirty `.md` and `.sh`
files, compared on PostToolUse or PostToolUseFailure). It needs no `jq`, and a
missing python3, or one below 3.9, leaves it silent at exit 0.

`--plugin-dir` is the development loop: it loads the working tree, so edits take
effect on the next session with no push. The installed copy is a clone of the
default branch pinned to `version` in `plugin.json`, so changes reach it only
after a push plus `/plugin marketplace update orchestrator`.

Every PR to `main` adds one **changelog fragment** and never bumps the version
by hand. The fragment is `changelog.d/<issue>.md`, `<issue>` all digits (a PR
closing several issues names it for one of them); beside the fragments,
`changelog.d/` holds only the tracked `changelog.d/.gitkeep`, which keeps the
directory on `main` after a release and is never a fragment. The fragment is
named for the PR's issue - in a flow or a quick implementation, the spec
issue, never a ticket - and is written once: by the one ticket subagent when
the breakdown collapsed onto the issue, else by the session driving the flow
or quick implementation after its last ticket lands; no other ticket subagent
writes or edits it. Its first line is exactly
`bump: patch`, `bump: minor` or `bump: major` - semver judgement: patch for
fixes and docs, minor for new features, major for breaking changes - and the
rest, after any blank lines, is the CHANGELOG prose for the change, non-empty,
holding no heading line (a line of `#` marks at column 0 followed by a space
or nothing), since the release adds the entry's one `## ` heading, and leaving
no code fence unclosed, since an open fence turns every older `CHANGELOG.md`
entry into code:

```
bump: minor

`orch.sh widget frob` frobs the widget (#123): ...
```

The one PR not held to one fragment is a batch PR, which the watcher opens from
a branch of this repo named `orch-batch/...` to merge several approved PRs
together: it adds any number, none included, those of the PRs it holds.

Two PRs never touch the same fragment, so PRs open at the same time never
conflict on `plugin.json` or `CHANGELOG.md`. On every push to `main`, the
version-bump Action (`.github/workflows/version-bump.yml`) runs `python3
scripts/version-bump.py`, which gathers every fragment on `main` into one
version bump: `version` raised by the highest level among them, one `## <new
version>` entry on top of `CHANGELOG.md` carrying their prose in issue-number
order, the fragments deleted, `.gitkeep` left in place. The Action commits that
as `Release <version>` and pushes it; a push that loses a race with another
merge leaves the fragments to that merge's run. Run `python3
scripts/version-bump.py` from a scratch copy of the checkout to see how a
fragment renders: it edits the files in place and does not commit.
`scripts/orch_py/tests/test_version_bump.py` tests it.

CI enforces the rule through its own workflow, `.github/workflows/fragment.yml`,
which runs the fragment rule through `docs_lint.py --base-rules` (the
registry's one base check, `orch.docs_lint`'s `changelog.py`), and reruns
on a PR's body and label edits: a PR to `main` adds exactly one
well-formed fragment (a batch PR any number, each held to the same rules), and
never changes `version`, adds a `## ` heading to `CHANGELOG.md`, or modifies or
deletes an existing fragment or `.gitkeep`;
the fragment's issue is no sub-issue of an issue of this repo, its parent
looked up through the `orch.gh` adapter and named when it has one - a parent in
another repository is none, and only warned of; and each manifest at HEAD passes
`version-bump.py`'s own check of its version line - exactly one line holding
`"version"`, and that whole line a MAJOR.MINOR.PATCH version line - a refusal
reported in the script's words. A manifest, `CHANGELOG.md` or
the fragment that git cannot show at HEAD or the merge-base is flagged, never
read as empty, and the check that reads it is skipped; a path absent at a
revision still reads as empty. An epic's child shipped as its
own PR is a known false positive, cleared by detaching it from its parent on
GitHub. A pure CI or repo-hygiene PR carries the `no-version-bump` label,
which waives the fragment and ships no version bump: such a PR adds no file
under `changelog.d/` but `.gitkeep`, each file it adds flagged. The other
rules still hold, the manifest check included. The workflow hands the rule the
PR's branch, the repo that holds it and the repo the PR is into in
`PR_HEAD_REF`, `PR_HEAD_REPO` and `PR_BASE_REPO`; the rule alone decides from
them whether it is a batch PR, and where one is missing, or the branch is a
fork's, the PR adds exactly one fragment.

**The pytest fakes.** Each test uses `tmp_path` and `monkeypatch`, and an
in-process test hands a noun's entry `(argv, context, ...)`: a run context
that `orch.cli`'s `run_context` made from its fake git adapter and
environment, and its other fakes as keywords
(`issue.run(argv, run_context(git, env), gh=...)`). ADR-0067 excepts code a
fake would only restate: Lines fate is tested against real repositories; the
verification noun's `run` is handed the
real `Git` adapter on real repositories and starts real processes, since process
lifetime is the behaviour under test, but for two refusals, which run on
`FakeGit`: a git config git cannot read, because a real broken config fails an
earlier read first, and a working tree git cannot read, because a file's mode
denies root nothing; and the init, archive and status nouns'
`run` is handed the real `Git` adapter on real repositories where git's worktree
and git-status semantics are the behaviour under test - init's archive of a done
flow and its git exclude, archive's side-checkout teardown, status's listing of
the other checkouts - as are the checkout scan's and the side-checkout module's
own tests, and the archive module's, which call `archive_flow` and
`archive_root` directly, but for six groups of the checkout module's own tests
(a git step that fails, a git read proven never made, the busy-checkout
refusal's flow and branch signals, the working-tree-status reads, a relative
path under an unbound fake, and the detached-HEAD refusal's exit code and
suffix), two of the side-checkout noun's refusals that read no git state (list's
and remove's on an unreadable checkout list), the archive module's unreadable
checkout reads - the noun's, `archive_flow`'s and `archive_root`'s - and
the side-checkout teardown's unreadable worktree list for a side checkout
holding no flow, which run on `FakeGit`. So are
the ticket nouns' git cases, handed the real `Git` adapter on real repositories
where git's history semantics are the behaviour under test - the ticket noun's
close, merge and reclaim, and the ticket-worktree noun's add, list and remove
and its teardown; their argument, usage and no-worktree refusals, close of a
ticket with no worktree and close's GitHub refusal, add's refusals of an
existing ticket branch and of a detached HEAD, list with no ticket worktrees and
its refusal of an unreadable checkout list, which read no git history, run on
`FakeGit`, as do reclaim's guard (ADR-0054), but for the two cases proving a
refusal discards nothing, and its detached-checkout refusal. So are the review
noun's cases where git's worktree and discard semantics are the behaviour
under test - `review resume`'s first rerun, its
dirty-tree refusal and discard, its rebase, stopped `git am` and side-checkout
cases and its off-branch refusals, and `review ready`'s side-checkout pointer -
while resume's refusals of a loop that is not pending or interrupted, and its
mid-redo rerun, `next` and `terminate`, run on `FakeGit`. So are doctor's
checks that read git's worktrees and history, in a real repository.
So are the branch noun's cases where git's merge, merge-base, ref-naming and
checkout semantics are the behaviour under test - `branch sync` but for the
refusals named below, the merge queue's syncs and the recovery syncs, which run
it, `branch base-sha`'s reads of the recorded and merge-base SHAs, and
`create`'s, `off`'s and `retire`'s full-ref naming beside tags and branches
named like their refs, the checkouts of `create` and `off` that git refuses
over an edit, and `create` over a stopped `git am`; five of sync's refusals
decided before any fetch or merge (a detached HEAD, a branch recording no base,
a branch that is its own base, a ticket branch and an unreadable `state.json`)
and base-sha's refusals of a detached HEAD and of a base neither on origin nor
local run on `FakeGit`, as do sync's refusal of a git config git cannot read,
which a real broken config would refuse at an earlier read first, and
base-sha's fallback with no recorded SHA, run on `ReadCountingGit` to count
its reads of the branch's record, not to test git's merge-base. So are the
merge batch's cases where git's merge, push and ref deletion are the behaviour
under test - the combining of PRs into the batch commit and the finding of those
that conflict with the base (`test_merge_batch.py`), but for a commit git fails
to make, and the batch branch on a real origin, with the syncs before and after
a batch (`test_autopilot_merge_sync.py`) - while the tick's other merge batch
cases run on a `FakeGit`. So are the default-branch noun's cases where git's
ref-naming and remote-tracking semantics are the behaviour under test -
origin/HEAD read beside a local branch named `origin/main` (#1111), and
`--sha`'s remote-tracking tip read with no fetch - and the base noun's case
where git's shared config is: a setting every worktree of the clone reads back.
So are autopilot-up's reads of the plugin
checkout's version, commit and porcelain status, on a real plugin checkout in
`tmp_path`, and the autopilot container's git setup, where git's global and
local config are the behaviour under test: real git with `HOME` under
`tmp_path`, so the global config it writes is the test's own. So is each verb
handed a run context made from a checkout root apart from the process's
directory, through an unbound real adapter, run from another repository's
directory (conftest's `move_elsewhere`), where git's `-C` and working-directory
semantics, which `FakeGit` does not model, are the behaviour under test: the
agent noun's set, clear, sync, definition, show and get, archive, audit begin
and file, autopilot ask, base set, show and clear, breakdown state, the branch
noun's create, off, busy, sync, base-sha and retire, default-branch and its
`--sha`, `doctor --flow`, finding-triage scan, handoff fetch, init, issue
ready, parallel show, phase advance, the pr noun's open, publish, release,
comment, comments, fetch, update, draft and ready, redo review and spec, repo
show, the review noun's ci, ready, rerun and resume, review-pass begin and
known-items, route show, side-checkout add, list, prune and remove, spec
comment, spec-review apply, status, the ticket noun's close, merge and reclaim,
the ticket-worktree noun's add, list and remove, and the verification noun's
run and stop.

- `orch.gh_fake.FakeGh`, the gh adapter's fake, and `FakeStore`, which seeds
  and reads the shared fake store, the file store whose layout `orch.gh_fake`'s
  module docstring documents. A test reads a store field back through
  `FakeStore`'s readers - `state_of`, `labels_of`, `title_of`, `body_of`,
  `comments_of`, `pr_state_of`, `pr_body_of`, `blockers_of`, `repo_labels`,
  `comment_reads` and the rest that docstring names - and sets one through
  its seeders, or through a `FakeGh` operation, such as `claim_delete` or
  `sub_issue_unlink`, where the test acts as the code under test would.
  `repo_labels` answers each repo label parsed, as a (name, colour,
  description) tuple in the store's order, never the labels file's lines. A
  test that checks a run left the store as it was, but for the
  fault-injection files it seeded and the counters the fake moves as it
  reads, compares `FakeStore`'s `settled` before and after the run. Two
  places spell the layout outside `orch.gh_fake`: a test that holds an
  operation on the store's `hold/<operation>` fifo and waits for its `held`
  file; and `conftest.py`'s `snapshot`, which reads every file of the store
  but its `comment_reads` counter, for a test to compare before and after a
  run.
  `orch.gh.adapter` picks the
  fake whenever `ORCH_GH_FAKE_STORE` is set, so a test that runs orch.sh as a
  process reaches it too, and the fake honours the store's failure files
  (`fail/<operation>` with `.after` and `.times`, `offline`, `ratelimit`) under
  `adapter_<method name>`.
- `orch.git_fake.FakeGit`, the git adapter's in-memory fake. Each git
  operation is tested against a real repository in `tmp_path`, or in a
  module-scoped `tmp_path_factory` directory for a repository its tests only
  read, and against the fake, asserting the same answers. The operations
  `orch.git_fake.COULD_NOT` names answer what
  `seed(<operation>, <args>..., answer=...)` set for their arguments, and
  their "could not" value for a call nothing was seeded for - a command's
  `GitFailure(1, "")`, a read's the value its entry holds - but for
  `config_value`, which falls back to the fake's stored local, then global,
  config before giving None, so what `config_set` writes reads back, and
  `toplevel_read`, which answers the fake's toplevel, or a view's, as
  `toplevel()` answers it, and its `GitFailure(1, "")` only when that is
  None; a seeded answer is returned exactly as seeded. A seeded operation is
  a `Git` method and a `COULD_NOT` entry, from which the fake's method is
  generated unless the fake writes it by hand, as it does `config_value`,
  `toplevel_read` and `clean`. While
  the fake's `config_read_fails` names any scope, `config_value` answers
  git's read refusal, a `GitFailure`, over any seeded answer. A bound
  operation is seeded through `at(path)`, `fake.at(path).seed(<operation>,
  <args>..., answer=...)`, keyed by the checkout root `path` resolves to
  through the fake's `checkouts`, so the root and any directory `checkouts`
  maps to it read it. `at` joins a relative path onto the fake's root as
  given, as the real adapter's `at` joins it onto its directory, and looks
  the result up in `checkouts` as spelled, never normalised: it answers the
  fake itself when the root `checkouts` maps that path to, or the path itself
  when `checkouts` does not map it, is the root as given, so the empty path
  answers the fake unless `checkouts` maps the root elsewhere. Any other path
  answers a view keyed apart from it, other spellings of the root that
  `checkouts` does not map to it among them: `.`, the root with a slash
  added, a relative root's own spelling, which is joined onto itself, and the
  absolute `toplevel()` of a root given relative or not normalised. `at_top`
  answers what `at` answers, through a subclass's `at`. A view
  shares the fake's every other piece of state. The fake's `toplevel()`,
  unseeded `toplevel_read()` and `directory()` all answer its toplevel, and
  those of a view of a path `checkouts` maps its checkout root, absolute and
  normalised by name as the real adapter's `directory()` is: joined onto the
  process's directory when relative, and normalised whether or not it is
  absolute, its `.` and `..` parts removed by name, following no symlink, and
  any trailing slash dropped, while `at` binds and keys seeded answers by the
  root as given;
  the fake's `directory()` and `toplevel()` answer None when it has no
  toplevel, where the real adapter's `directory()` answers the process's
  directory; and a view of a path `checkouts` does not map - a checkout's
  root that `checkouts` maps only other directories to among them - answers
  None from `toplevel()` and its `GitFailure(1, "")` from unseeded
  `toplevel_read()`, while its `directory()` still answers that path,
  absolute and normalised.
- `orch.docker_fake.FakeDocker`, the docker adapter's fake: the real adapter
  with its one process boundary, the `docker` run, answered from the on-disk
  store `ORCH_DOCKER_FAKE_STORE` names, each run recorded in the store's
  `calls`; and `DockerStore`, which seeds the store's canned files and reads
  the calls back. `orch.docker.adapter` picks the fake whenever
  `ORCH_DOCKER_FAKE_STORE` is set, so a test that runs a script as a process
  reaches it too; the module's docstring lists the canned files.
- In `conftest.py`: `repository_overrides_unset`, session-scoped and
  autouse, clears git's repository overrides (`REPOSITORY_OVERRIDES`) for the
  whole session, before any fixture is set up, in each xdist worker too, so no
  fixture or test builds its repository in the caller's;
  `clean_env`, autouse, clears the variables that would
  change what a test resolves, sets `GIT_TERMINAL_PROMPT=0` so git never
  blocks prompting on a PTY, and puts the real-gh guard first on `PATH`,
  failing a test that reaches gh, each on top of the session's one baseline
  (`_base_clean_env`), so a test pays only for what the one before it
  changed; `tmp_path` replaces pytest's own with a numbered directory under
  the worker's base temporary directory, made without listing that
  directory; `git_repo` copies a repository `git init --template=` made once
  per worker in place of running `git init` per test, so a test repository
  holds no sample hooks, and its config sets `core.trustctime = false` and
  `core.checkStat = minimal`, so a copied checkout reads clean; `fixture_gh`
  is a fixture gh, a `/bin/sh` script, answering by exact argv and
  recording each call's standard input beside its argv, for the real gh
  adapter's contract tests (ADR-0033).

`orch.sh` is bash 3.2-safe,
because it runs under macOS's `/bin/bash`: it has no version guard, and its
lines use no namerefs, `mapfile`, `declare -A`, `declare -g`, `[[ -v ]]` or
`${x,,}`. The hooks are Python, and need no bash.
The code and tests also run on the autopilot image's tools - bookworm's git
2.39 - as their floor, and the container CI job enforces it.

### Measuring a lens

`scripts/dev/lens-bench.py` measures what a lens definition costs, over
enough runs to tell its effect from run-to-run noise. Each lens with a
benchmark has a fixture, `scripts/dev/lens-bench/<lens>/`: `spec.md`, the
spec body the lens reads; `map.md`, its baseline map, when it has one; and
`snapshot`, the commit whose tree the lens explores. The Implementability
fixture is the 801e6f97 round-1 spec body and baseline map on snapshot
`0fea0b6`, the map pruned from 27 locations to 25 by dropping two no decision
in the spec depends on (#1244). A new lens's benchmark is a new fixture
directory and nothing else.

A human starts the runs, since they need a live `claude` (an agent's nested
`claude -p` with a custom agent is blocked):

```
scripts/dev/lens-bench.py run implementability --definition <rev> --out <dir> [-n N] [--model M]
```

It reads `agents/orch-lens-<lens>.md` at `<rev>`, a commit and never a file
path, checks the snapshot out in a temporary git worktree (removed when the
runs end or fail; your checkout is never touched), and starts N `claude -p`
runs from it, 5 by default, on model M, `claude-opus-5-5` by default. Each
run's lens transcript and map land in `<dir>/run-1` .. `run-N`, beside
`lens`, `revision`, `model`, `spec.md` and the baseline `map.md`. A failed run
stops it, keeping the runs before it; an INT or TERM stops the running
`claude -p` at once, keeps the runs before it and removes the worktree, and a
TERM of its process group the system refuses is named on stderr and exits 1,
though `claude -p` may still run; the output directory must not exist.

Anyone, an agent included, measures directories: `scripts/dev/lens-bench.py
measure <dir>...` prints a Markdown report on stdout, with no `claude`.

The bench is the `orch.lens_bench` module, needing no `jq`, behind that
entry; `scripts/orch_py/tests/test_lens_bench.py` tests it.

To compare against a run made elsewhere, such as the #1196 baseline
transcript, lay it out by hand as a one-run directory: write `lens`,
`revision` and `model`, copy the fixture's `spec.md` and `map.md`, and put the
lens agent's transcript
(`~/.claude/projects/<cwd-slug>/<session>/subagents/agent-*.jsonl`) at
`run-1/transcript.jsonl` and the map it wrote at `run-1/map.md`. Pass that
directory to `measure` beside the new ones for a reference row.

## Layout

```
commands/                     start, next, flow-status, health, redo, abort, finish, release, spec-review, review-pass, sync, interview, quick-implement, quick-autopilot, to-spec, to-tickets, finding-triage, audit-docs, audit-code, audit-tests, questions, merge
agents/                       the fresh agents: two reviewers (the review loop's and the review pass's), the review loop's fixer and closer, the spec review's four lenses, the implementer, the resolver of a merge conflict, the docs audit's doc auditor, the code audit's code auditor, the test audit's test auditor, and the quick autopilot's planner (orch-autopilot-planner, Claude Code only)
skills/orch-flow/             the state machine (judgment); the spec and implement phases sit in `phase-spec.md` and `phase-implement.md` reference files beside SKILL.md
skills/orch-spec-review/      the spec review: consolidation of the issue's comments, then four lenses in a flow (three standalone), one batch question applied by `orch.sh spec-review apply`, plus a ticket question when an existing breakdown is touched; the spec-phase and standalone entries (`spec-phase.md`, `standalone.md`), batch-file grammar (`batch-file.md`), view/answer/apply/changelog rules (`applying.md`), unattended mode (`unattended-spec-review.md`) and ticket step (`tickets-follow-the-spec.md`) sit in reference files beside SKILL.md
skills/orch-review/           the review loop only: rubric, authority rules, terminal states; autopilot-only rules (`autopilot.md`), CI/termination/closer (`termination.md`) and triage/severity/authority/clean-record rules (`triage.md`) sit in reference files beside SKILL.md
skills/orch-review-pass/      the review pass, quick or standalone: one look by the two reviewers, no loop
skills/orch-sync/             a base sync on demand: branch sync, a resolver on a conflict, one PR comment, an offered review pass
skills/orch-handoff/          handoff templates and the Rejected alternatives amendment, model-invocable unlike the upstream one
skills/orch-quick-implement/  the other route: issue (possibly rewritten from the plan by orch-to-spec's Unattended rewrite), unattended spec review, orch-to-tickets, tdd, review pass, PR - no flow
skills/orch-interview/        the planning interview, and its `## Closing` section: the closing rules the planning message (orch/hooks/grilling.py) points to; the unattended interview sits in its `unattended.md` reference file, and the order between issues, asked and written as blockers, in its `blockers.md`
skills/orch-quick-autopilot/  the quick autopilot: selects with `autopilot candidates`, one confirmation, one orch-autopilot-planner per issue, a summary - Claude Code only
skills/orch-to-spec/          turns the conversation into a spec: publishes it as a new issue, or rewrites a given issue's body - attended, or in the Unattended rewrite form a quick implementation or a quick autopilot takes
skills/orch-to-tickets/       breaks an issue into tickets published as sub-issues, or collapses 0-1 into the issue
skills/orch-release/          the release PR: model writes title and summary, pr release writes Closes lines
skills/orch-finding-triage/   finding triage: scan the filed findings against the default branch, one batch per source PR, apply; --bundle groups them into bundles
skills/orch-questions/        gathers the pending autopilot questions, a fresh subagent recommending per issue, one batch per issue, replies via `orch.sh autopilot reply`, then offers `resume` on stops and replied issues
skills/orch-merge/            approves autopilot PRs for merging: lists them with `autopilot merge-candidates`, one question, `orch.sh autopilot merge` on the picked ones, a report - the watcher merges
skills/orch-audit-tests/     audits a repo's test suite for cost-cutting refactors read-only: scope, measure sequentially, partition into areas, hunt in read-only orch-test-auditor subagents, rank by cost saved, HTML report, hand off to orch-interview and `orch.sh audit file`
skills/orch-audit-docs/      audits a repo's documentation against its code read-only: scope, partition into areas, hunt in read-only orch-doc-auditor subagents, rank, HTML report, hand off to orch-interview and `orch.sh audit file`
skills/orch-audit-code/      audits a repo's source code for latent bugs, inefficiencies and architecture deepenings read-only: scope, partition into areas, hunt in read-only orch-code-auditor subagents, rank, HTML report, hand off to orch-interview and `orch.sh audit file`
scripts/orch.sh               the entry point for every deterministic operation (mechanism): the python3 check and one exec handing every argument to the orch package, bash 3.2-safe
scripts/orch_py/orch/         the orch Python package (ADR-0067), one module per noun (issue.py, finding_triage.py, verification.py, audit.py, review_pass.py, spec_review.py, spec.py, breakdown.py, glossary.py, parallel.py, route.py, agent.py, slug.py, status.py, init.py, archive.py, help.py, phase.py, handoff.py, redo.py, ticket.py, ticket_worktree.py, pr.py, review.py, doctor.py, autopilot.py, side_checkout.py, branch.py, repo.py, base.py, state.py, each named as its noun with each - as _) beside the helpers it rebuilt, among them filed_finding.py (the Filed finding module's categories, labels and body parse, FilingLabel, the type a filing's label travels as, a filing's labels made ready from one read of the repo's labels for review file, audit file, finding triage's apply and bundle and the watcher's breakage issue - the severity's label upserted only when missing or drifted, each create-only label created only when missing - the triage-role labels all of those create where a repo lacks them, one table of each role's colour and description and the one function that reads it, the filing helpers audit file takes from it: the category names, the location test and the category label, review file using only the location test, through the dying location check, and the category label, and what review file alone needs: the flag parse, the finding-file input check and the dying location check, each severity's label, the category a review axis starts in, and the body render, and the untriaged-finding check issue triage and autopilot's candidates verdict make; its one copy, the bash filed-finding.sh gone with the bash autopilot noun), common.py (the primitives no concept owns, among them dir_stamp, read_or_die, the read that dies `could not read <path>` when the file exists but cannot be read, which the breakdown save point's numbers read and the Round directory's applied.log check make, lines_print, the lines printed to stdout each ended by a newline, and move_files_aside), git_helpers.py (a concept module with no noun, beside git.py, which stays the adapter alone: the helpers that take the git adapter - the directories the plugin keeps out of git status (EXCLUDED_DIRS), the git exclude writer (exclude_orch_dirs, which every command that can be the first to write under .orchestrator/ calls, exclude_line, exclude_missing), the clone's common directory or a death where there is none (git_common_dir_or_die), and the git config reads that die where git cannot read them (config_scope_read_or_die, config_value_or_die)), markdown.py (a concept module with no noun: the one markdown code-fence rule (fenced, with its states IN_FENCE and FENCE_DELIMITER) and what is built on it, the unfenced-line reader (unfenced_lines), the opener of a fence still open at the end (unclosed_fence), which the version bump refuses a changelog fragment on, the line that closes that fence (fence_closer), which the Blocked by rewrite writes before its own lines, a text with that line added where it leaves a fence open (fence_closed), which review file, audit file and the Standing module's question, re-entry, dropped-intent and stop comments pass the text they are given through before their own lines, that text as it follows a label, after a blank line when it begins with a fence (after_label), which audit file's fields and the stop comments call, a fence opener's info string (fence_info), the two writers of text others chose as code nothing in it can end (code_span, code_block), the section readers - sections_of, every `## ` heading's Section from one parse, with its readers heading_section and section_body, a section ending only at the next `## ` heading; and section_spans, where each section under one `#` or `##` heading starts and ends, a section ending at the next `#` or `##` heading, the two end rules kept apart on purpose - and where a markdown file's frontmatter ends (frontmatter_end), which the docs linter's own orch.docs_lint.markdown reads on), jq.py (a concept module with no noun: the jq emulation the ports of jq filters read JSON with - a value as jq's tostring writes it (jq_tostring), jq's `.<key>` (jq_field) and the JqUnreadable it raises, jq's `//` (jq_alternative) and what jq's regexes read \s as (JQ_WHITESPACE) - which the hooks' core imports on every hook call, so it imports no re and defers json), file_lock.py (a concept module with no noun and a leaf over the standard library: file_lock_try, one try at the exclusive flock on the file still at a path, which the watch lock and side-checkout add's record are held by), space_class.py (a concept module with no noun: SPACE_CLASS, common.py's SPACE as one regex character class, derived from it, for the modules that build a regex over it; the hooks' core imports it inside its entry-pattern builder, beside the re it defers there), lines_fate.py (the Lines fate module, a concept module with no noun: what became of a range of a file's lines at a ref since a commit filed them, read by finding triage's scan), ci.py (the CI module, a concept module with no noun: which checks count for a PR (ci_counted), one look at them and its classification (ci_counted_probe, ci_classify, ci_unreachable), each classification a Verdict record - its word and unindented details - rendered to lines by its lines(), the CI gate pr ready and review ready make (ci_ready_gate), ci_probe, the one look over one scope doctor's CI check reads, ci_look_classify, the counted checks of one look at a PR classified, by which the merge queue judges a PR's turn, takes PRs into a merge batch and looks at a PR between two ticks, the Actions run and the job a check's link names (linked_run, linked_job), which review rerun and ci-log and the Rerun, Base breakage and Breakage issue modules read, and review ci's once and waiting entries (ci_once, ci_wait, over a CiCall the review noun builds), with the grace from the push, the no-CI-evidence skip and wait.py's stored total), standards.py (the Standards module, a concept module with no noun that imports neither the review noun nor the doctor noun: the Standards resolution, its paragraph parse, two-hop crawl and declaration checks, and the Resolution record (standards_resolution) review standards and doctor's Standards declaration check read, a rejected declaration or crawl a Rejected record of its entry, unreadable file and reason rather than a death), review_record.py (the Review record module, a concept module with no noun that imports neither the review noun nor the redo noun: the review loop's terminal-state read - the record path, the record's terminal section, and the classification, review_terminal, its one entry point, whose Terminal answers the word, its detail and the record it read, named under the checkout's root as given, the flat one or its pre-redo-<n>/ fallback, and which the review and redo nouns and doctor's terminal-state check read - review_retire, `review retire`'s move of the records into pre-redo-<n>/, which redo review makes too - the record path, the classification and the retire each taking a BoundCheckout, reading at its directory and naming the review directory under its root in their own refusals, while a refusal a cross-noun or shared helper raises names the directory it is handed (the retire's move_files_aside's, naming the pre-redo folder under it) - redo_midway, the half-finished-redo predicate the terminal-state read and redo's retire plan share, the budget fallback and its default of 5 (review_budget_fallback), which the review and redo nouns, status and doctor's budget check read), merged_close.py (the Merged-PR close module, a concept module with no noun that imports none of the pr, side-checkout and autopilot nouns: the merged-PR backstop, which closes an issue GitHub left open after its PR merged with a closing reference - its grace period, the close and its answer, a Close enum member, the newest-merge pick (newest_merge), the merged-PR listing's read and a recorded PR's read, and the head-prefix pick (prs_by_prefix), both picks used by the Breakage end module too and the head-prefix one by the Merge approval module's OpenPrs - behind two entries, close_missed_issues, which autopilot's tick calls in process once a tick with the issues it may close, and close_missed_finish, which side_checkout.py's sweep calls in process once per finished checkout whose issue is open), merge_approval.py (the Merge approval module, a concept module with no noun: the `orch:merge` label and its label entry, which issue and PR a number names, whether that PR can be approved or already is, the rule by which an approval record counts, whether the approval of a PR a step of the merge queue is about to act on still counts, why a PR is no longer in that queue as it was judged, and the approval itself - the label, the record and the needs-human a merge, sync, `ci` or `base` stop left - the move of a record to the tip a tick's sync or a sync session pushed, and its upkeep on every tick, from one listing of the approved PRs and one read of their issues, a PR read alone only before a write or where those two do not answer for it, which answers the PRs of the merge queue, those whose approval could not be checked and the landed ones, whose head is in their base while GitHub still lists them as open, which queue_steps.py tells the status file are being merged; beside it a tick's one listing of the open PRs, which the watch over the base branches, the merge queue, sync detection and pickup share), merge_queue.py (the Merge queue module, a concept module with no noun that only reads: the order of each base branch's PRs - the fix of a failing base, then a PR up to date with its base by the clone's git, then one whose sync is going on, then any other, the oldest issue's first between equals - and what the turn of one of them, or of a batch PR, comes to over the base branch's own CI, which it reads from base_ci.py - wait, wait for a limited time, sync, merge or set aside - which merge_step.py and batch_step.py act on under claims, once merge_approval.py finds the PRs still queued), merge_step.py (the Merge step module, a concept module with no noun: the merge queue's one step on a PR that has its turn alone, under the claim on its issue - the sync, the merge and the setting aside - and what batch_step.py shares with it: whether a PR's issue is in a session, the merge of a PR at its tested head, whether a base has settled, the message on a turn that could not be judged, and the record of what the merge queue's steps of one tick share: the Tick of tick_step.py, whose status file's QueueStatus they tell of the queue, what each open batch PR holds, each PR merged and what each base is left in, the approver, the grace, the batch limit, and what they leave to look at before the next tick, the PRs waiting for nothing but their own CI or mergeability and the bases yet to settle after a merge), queue_work.py (the Queue work module, a concept module with no noun: the states the merge queue leaves a base branch in, the first that holds first, and what the steps of one queue part tell of one base, BaseWork, from which queue_status.py takes the work under way, and the reasons an approved PR waits beside that, LeftOut), queue_steps.py (the Queue steps module, a concept module with no noun: the merge queue's steps as autopilot.py's tick takes them through its one entry, at most one per base branch, and whose turn it is there - the fix of a failing base, the batch PR this clone has open, a PR whose turn alone has begun, the first half of the suspects of a batch that failed, a new merge batch, or one PR alone; nothing while another clone's batch PR is open - and, before that turn, the sync request on each approved PR that conflicts with its base's newest commit; and after the steps, for the status file, which of the other PRs conflict with it by the commits the clone holds), batch_step.py (the Batch step module, a concept module with no noun: the merge queue's steps on a merge batch - which PRs qualify, and why each other one is left out, the create-only push of its branch and the opening of its PR, the batch PR's turn, its merge at the batch commit under the claims on all its issues, after which the branch is deleted, and what follows when its checks fail: the one rerun of its failed Actions jobs, by the stages rerun.py gives them, then its PRs made the suspects), batch_suspects.py (the Batch suspects module, a concept module with no noun: the suspects record, which keeps per base branch the PRs of the merge batch that failed until the one at fault is found; batch_step.py makes the PRs suspects and drops those that changed, merge_step.py moves the head of one it syncs and drops the others once one failed alone, and queue_steps.py tests them by halves and forgets them where PRs go one at a time), batch_pr.py (the Batch PR module, a concept module with no noun: the title and the body of a batch PR, and the hidden batch record its body opens with, written and read back: the clone that opened it, the batch commit and the PRs it holds), batch_landing.py (the Batch landing module, a concept module with no noun: what the watcher owes the PRs of a merged batch - the comment on each that links the batch PR, and ten minutes later the close, with a comment, of one GitHub still shows open although its head is in its base - and the landing record that keeps it from just before the merge, with the issue and title of each PR, from which the status file's QueueStatus is told of the merges, which batch_step.py writes and autopilot.py's tick pays the rest from), batch_refusal.py (the Batch refusal module, a concept module with no noun: when the repo last refused a merge batch on each base branch, kept in a refusal file per base, and whether that still holds, for 24 hours, in which queue_steps.py takes one PR at a time there; batch_step.py records it), clone_record.py (the Clone record module, a concept module with no noun: how a record the watcher keeps of its clone, a file in the clone's autopilot directory, is named, read, dated, written, removed and listed - the common record, with its path, its percent-encoded name, its text, and its atomic write and its removal, each with the warning of one that cannot be made, the epoch record, the JSON record, with the decoder its module gives it, the sorted names in a record folder, and the one rule for whether an epoch a record gives holds; batch_refusal.py's refusal file, merge_settle.py's settle file, merge_wait.py's wait files, batch_suspects.py's suspects record, queue_look.py's look record, batch_landing.py's landing records, rerun.py's record of accepted reruns and autopilot.py's housekeeping stamp are kept through it; tested in `tests/test_clone_record.py`), queue_look.py (the Queue look module, a concept module with no noun: the look record, which names per base branch the PR the merge queue waits for, the base branches yet to settle after a merge, and the PRs done with until the next tick, with its read, its removal and its write, which leaves no file where there is no PR waited for and no base yet to settle, and whether one look at such a PR finds its wait over; autopilot.py's tick writes the record, its watch starts tick --queue only while the file is there, and tick --queue looks by it), base_ci.py (the Base CI module, a concept module with no noun that only reads: a base branch's newest commits with their checks, the newest green one of them, the base branch's own CI, whose newest reading of a tick sync detection and pickup take over, as the merge queue does its tip to choose whose turn it is, and whose failed checks, not known for a base the tick has not read, queue_steps.py tells the status file, the base's tip fetched now, which merge_step.py, batch_step.py and merge_settle.py take from it, and as last fetched, which queue_steps.py does, the two base commits a PR's CI rests on - the one it contains and the one its failed checks were tested with - whether it is synced with its base, and one base commit's CI), base_breakage.py (the Base breakage module, a concept module with no noun that only reads: the Actions runs a failing base branch still has to have rerun, once per failing stretch, and the commit they ran on, by the stages rerun.py gives them, which autopilot.py's tick has rerun, and what became of those reruns once none still runs or, accepted by GitHub, has yet to show), rerun.py (the Rerun module, a concept module with no noun: the one rerun of the failed Actions jobs behind a failing base branch or a failed merge batch - the Actions runs behind some checks, whether one counts as rerun, the stage of each one's rerun, the caller giving the limit for one GitHub accepted and does not show yet, and the asking, which also adds the runs GitHub accepted to the record base-reruns of the clone's autopilot directory, one for bases and batches, with its read; base_breakage.py, batch_step.py and autopilot.py's tick import from it, and each says what follows from a stage), breakage_issue.py (the Breakage issue module, a concept module with no noun that only reads: the open base-broken issues, by their label and marker, one listing a tick; which PR is the fix, that of such an issue into the base it names, which a failing base does not hold; and the labels, title and body of the one issue autopilot.py's tick files for a base breakage, with the end of the failed jobs' logs), breakage_end.py (the Breakage end module, a concept module with no noun that only reads: how the open issue of a base breakage ends - closed as a duplicate, once its fix was merged or once its base is green with no work on it started, else by the `base` stop - with how far the work on it is and the texts of the close and the stop, which autopilot.py's tick writes, and what the closed issues of a base say of its later failures), merge_sync.py (the Merge sync module, a concept module with no noun: `branch sync` run in-process in the side checkout of the PR whose turn it is in the merge queue or that a recovery sync is due on, with no session, once that checkout is found to hold the PR's branch and record its base, and what it came to - pushed, stopped on a conflict, for a later tick, or refused), merge_batch.py (the Merge batch module, a concept module with no noun: the commit that combines approved PRs of one base branch, each head merged by a merge commit onto the base's tip and those taken before it, in the order given and up to a limit, with why each PR not taken is left out, written to the clone's objects alone, with no checkout touched; and whether a PR conflicts with a commit; batch_step.py calls the first and queue_steps.py the second), merge_settle.py (the Merge settle module, a concept module with no noun: the settle file of each base branch, the time of the queue's last merge into it with the merge commit GitHub's answer named, which merge_step.py writes after a merge, and whether that base has settled since, so that the next PR may be synced with it or a batch built on it - its fetched tip is a newer commit that contains the merge, or 30 seconds have passed), merge_wait.py (the Merge wait module, a concept module with no noun: the wait files of each PR and head the merge queue waits on, one for its checks, which also tells that the PR's turn has begun, and one for its syncs, and in folders of their own those of the batch PRs, with one more once the failed jobs of a batch were rerun, and one for a rerun GitHub did not answer, which limits no wait and only tells the status file of that rerun, and of the PRs whose recovery syncs do not get through, the one call that starts such a wait and says whether it is over, the one of its own that a wait on failed syncs has, which records a failed sync and says whether the run of them has lasted the limit, one longer after the last than that beginning a new run, and the end of a wait), tick_step.py (the Tick step module, a concept module with no noun: what the several kinds of step of autopilot.py's tick share, which autopilot.py, queue_steps.py, merge_step.py, batch_step.py, batch_landing.py and rerun.py import from it, and which imports autopilot.py for type checking only - the Tick, the one value the steps of a tick or of a tick --queue share: the run, which autopilot run uses alone, the tick's readings of the open PRs, the bases' CI and the open base breakages, the label check, the status file and the claims held, those the claims read listed apart from those the tick took itself; and the helpers over it: whether a GitHub pause holds, the claim a step takes, reads again under and releases, noted in the Tick as it is taken and let go of as it is released, the status file told each time, the one way the tick runs a stop, which also tells the QueueStatus of queue_status.py of each stop that landed, so that no step tells it itself, and what a sync that did not finish comes to, left to a later tick or a sync request for its conflict, which queue_steps.py also files for a conflict found with no sync), base_notice.py (the Base notice module, a concept module with no noun: the comment sync detection posts on a failing PR while its base branch's CI is failing too, and whether a PR has one for a head commit), ci_stop.py (the CI stop module, a concept module with no noun: what the `ci` stop says, which sync detection makes on the issue of a PR that fails on a base that does not, or that is the fix of its base's breakage), branch_record.py (the Branch record module, a concept module with no noun and a leaf importing only git.py, git_helpers.py, common.py and the standard library: a plugin-made branch's whole branch.<b>.orchestrator-* record - its base, base SHA, PR, ticket parent, retirement and the tips of its last base-sync push - read in one local-scope git config run - every branch's record at once (branch_records), or one branch's (branch_record, built on that read) - into a BranchRecord, which carries the branch kinds (kind, records_base), its fields written through one setter (branch_record_set), the one spelling of its keys (branch_record_key), the only module that spells them, and the issue a flow or quick branch name gives (branch_issue_of), which the side-checkout and ticket modules import; the base, branch and Checkout modules, the busy check among them, pr open's and pr publish's PR record, and the ticket and ticket-worktree modules read and write every branch record through it), planning_allowlist.py (the planning allowlist's lists, texts and matcher, the one definition, which the edit guard, the planning message, the flow-start check and the docs lint's Junie planning snippet check read, and the dirty-path scan the flow-start check refuses with), flow_state.py (the Flow state module, the one definition of state.json's keys, defaults and reading, and its seed writer: the reader pinned by golden files, the edit guard's flow check (flow_state_active), the seed init writes and creates (flow_state_seed, flow_state_create), the multi-key writer (state_write_many, several keys in one write), the phase writers (phase_write, and phase_write_try, which returns failure for a caller that words its own, each taking further keys to write with the phase), the flow-holding guard, require_state_exists, the no-flow refusal archive makes, require_state_read, a command's entry read of the keys it needs, with its no-flow and unreadable refusals, require_state, the refusal of no flow or an unreadable one, require_state_readable, the refusal of a state file that exists but cannot be read, which state set makes, require_value, a required field's refusal, require_issue, the recorded issue's read with its exit code, which handoff.py's recorded_issue, handoff post, for the issue and host_fallbacks in one read, and spec-review apply read, and the flow base fallback status reads (flow_base_fallback_into)), known_items.py (the Known items module, its one copy: a record's entries, tagged bullets and the known-items file), handoff.py (the handoff noun - path, post, fetch, validate and section - with its usage lines, name check and unknown-op refusal; handoff validation (`HandoffRule`, the conditional sections required, which each caller builds from its own one state read through `handoff_rule`; the required headings, `handoff_required`; the report on a text under a rule, `handoff_report`, which reads no file, flow state or environment; its relay, `report_relay`; and the one path form, `handoff_read_checked`, which reads a file once and answers the text it checked too), the plan's `## Autopilot` block report handoff_report checks for 01-plan.md where the rule requires it and its value reader, which autopilot's rounds and budget read, the Handoff store's adapter pair, FileStore and, under autopilot, CommentStore, picked once by handoff_store and answering the same nine methods - ready, fetch_due, fetched and doctor_missing for the checks doctor makes of the handoffs due, read and invalid for phase advance, read_many for the one read of both handoffs `review known-items` makes, path for `handoff path` and the spec-review prompt, and retire for the stale handoffs a redo sets aside - with the Readiness, Fetch and Copy answer enums, and the comment posts, each taking the handoff's text, that `handoff post` and autopilot's minimal plan make, handoff_comment_post, and `autopilot start` makes, handoff_comment_post_url, and recorded_issue, the recorded issue's read for a caller that needs no other key, which handoff fetch, the autopilot verbs and the store's default binding make; it reads the phase table from phases.py), phases.py (the phase table, its one statement, a leaf module importing nothing from the package: the PhaseRow row type - phase, handoff, writer and sections - PHASE_TABLE, PHASES, the phase list, STAGES, the phases but done, and the pure table queries phase_row, handoff_sections, a handoff's required sections by its file name, phase_handoff, phase_writer, phase_next, handoffs_due, phases_from and handoffs_written_from, the stale handoffs a redo retires), blockers.py (the issues an issue is blocked by: which are open, how a line names them, the walk that finds a loop of issues waiting for each other, which issue.py, autopilot.py, standing.py and status_file.py read, the `<n> --by N,N,...` grammar, which issue.py and ticket.py read, and the comma list of issue numbers, which ticket.py and breakdown.py read), issue_timeline.py (an issue's trusted comments read once, and its live handoffs, for the comment adapter, and the question, reply, answers, stop, `ci` stop head, limit-stop count, re-entry count and re-entered queries, and the body look a resumed stop makes, which standing.py, needs_human.py, merge_approval.py, breakage_end.py and autopilot.py read), marked_comment.py (the first line of every kind of marked comment - the spec review changelog's opening, the retired handoff marker the comment retire posts - and recognising the marked comments the issue, review-pass and spec-review nouns read), ticket.py (the ticket noun - publish, next, list, close, report save and show, parent, merge and reclaim, beside exists, block, unblock, retire and reset - and the ticket concept the other nouns reach: a breakdown's sub-issue listing, the `## Blocked by` and `## Ticket` reads and rewrites, `ticket exists`, `ticket block`, `ticket unblock` and `ticket retire`, as spec-review apply runs them, and `ticket_create`, `ticket_link`, `ticket_links_verified` and `blockers_set`, as breakdown publish runs them, `require_no_open_tickets`, phase advance's open-tickets refusal, which `pr open` and `pr publish` call too, and `ticket reset` and `ticket retire`, as redo runs them, `ticket retire` removing the breakdown save point through breakdown_save_point.py), ticket_worktree.py (the ticket-worktree noun - add, list and remove - and the Ticket worktree concept the ticket noun's close, merge and reclaim reach: a ticket number's check and its worktree's path, ticket_branches_of, the ticket branches of a branch that reclaim gathers, ticket_facts, one read returning a TicketFacts record with its worktree states, and the requirements on it, the merged check of a ticket branch, where a ticket's saved report lives and its removal, which the ticket noun's report, reset, retire and reclaim reach, and ticket_worktree_teardown, with its two failure results), autopilot.py (the autopilot noun, all twenty-two verbs: the verb dispatch with its unknown-op refusal and every usage line; settings and show, with the settings' lookup and validation, the model and effort checked by agent.py's autopilot_setting_check in process; active, rounds and budget; start, through standing.py's standing_start; candidates; merge and merge-candidates, over merge_approval.py; the question, reply and re-entry verbs questions, reply, resume, ask, answer and reenter, and the Sync request verbs sync, sync-finish, sync-dropped and sync-fail, over standing.py's transitions; watch, each tick a fresh `orch.sh autopilot tick` process, with a check for queue_look.py's look record every 15 seconds between two ticks, which starts a fresh `orch.sh autopilot tick --queue` only while the record is there, in the main checkout read once as the watch starts, each waited for and slept between through wakeup.py's Wakeup under do-nothing INT and TERM handlers; tick, with the status file it writes at its start, after its queue part and at its end through status_file.py, the pause files, the claims and done reads, stale cleanup, with a dead session's line in the history file, the merged-PR close through merged_close.py's close_missed_issues in process, the watch over the base branches' CI, with its reruns, the issue it files for a base breakage and that issue's close or `base` stop, the upkeep of the merge approvals, the merge queue's steps through queue_steps.py, the hourly housekeeping, the history file's year's prune among it, sync detection with its recovery syncs, the history file's one fill, ranking and Pickup, each run started detached as `orch.sh autopilot run <issue>`; tick --queue, the looks between two ticks at the PRs the merge queue waits for, through queue_look.py, and at the bases yet to settle, through merge_settle.py, and, where one calls for it, the queue part it shares with tick, the approvals' upkeep and the queue's steps; and run, the session wrapper, with its session end, the line it adds to the history file through history.py, and the review budget record through flow_state.py's writer - and the pause readers bound to a run, which go through autopilot_session.py's per-kind LimitPause value), autopilot_session.py (the Autopilot session module, a concept module with no noun: the autopilot concept every noun reads, whether this is an autopilot session, the autopilot directory, the pause files' UTC timestamps, every Limit pause as one LimitPause value per kind, made by its usage_pause, github_pause and early_pause constructors - its file's path, the hour cap stated once and applied on write and on read to a capped kind, the wording and stream of its held line, and its held read, ends, put, cap and extend - and the GitHub limit record gh.py's limit handling makes in an autopilot process, the GitHub limit pause and a session's hit file; it imports only standard-library and leaf modules, never autopilot.py), session_log.py (the Session log module, its one copy: what a phase session's log says about usage limits, read in one pass - its limit stop, reset, early pause and final reply - which autopilot run's session end reads, the session log append the autopilot noun writes with (log_append), and the warning it and the pause extend print and note in that log too (log_warn)), history.py (the Session history module, a concept module with no noun: the history file, one line per ended autopilot session, its format line, its lock and its year's retention - the line a run or a tick's stale cleanup adds, the one fill from the session logs' names, the tick's hourly prune, and history_lines, which reads a file's text for the dashboard), status_file.py (the Status file module, a concept module with no noun: the file a tick writes at its start and end, and a tick or `tick --queue` as soon as its queue part is over, its format, its parts, all but the merge queue's kept here, and the reason words of up next, through one tick's StatusFile, which holds the tick's QueueStatus, and parts_of, the shape check, shared by its reader the dashboard), queue_status.py (the Queue status module, a concept module with no noun: the merge queue's part of the status file, with the work under way on each base branch, the approved PRs in the queue's order, each with why it waits, the PRs merged in the last 24 hours and those without an approval, through one tick's QueueStatus, which the merge queue's steps and the batch landings tell what they do, which tick_step.py's one way to run a stop tells of each stop, and which imports nothing of status_file.py; its shape check, the type of an item and the check of a list of them, which status_file.py takes from it, and recent_merges, which merges are still listed, shared with the dashboard), needs_human.py (the Needs-human module, a concept module with no noun: what an open needs-human issue waits for - a question, a reply's label removal or a stop - the one definition, which `autopilot questions` prints and the status file holds), plugin_manifest.py (plugin_version, the version the plugin manifest under a root names, which autopilot-up, the status file and the dashboard read), standing.py (the Standing module whole, its one copy since the bash standing.sh went with the bash autopilot noun: the label set and the label entries a tick ensures, the phase label test, the standing read with the Pickup rule and the sync-request reads on it, the phase-redo rule, the host id, the claims read once on origin and the claim create, the single writes - begin, sync request and resume - and the chain transitions, each a Chain whose failure dies naming the writes that landed, the claim held: ask, reenter, stop, sync finish, sync dropped, limit stop, claim release, the pause spec pause --round makes in an autopilot flow, and the finished phase's close, standing_finish, the phase label moved by standing_move_label, then the phase recorded, then the claim released; and the resumable chain's landed record a session wrapper or a tick's stop hands a chain (a tick's, the issue's stop record run/<issue>.stop); doctor reads the standing and claims reads, the host id, the live phase and redo phase reads and the label verdict), pr.py (the pr noun - open, publish, release, comment, comments, fetch, read, update, draft and ready - with the PR-writing standard's body check and the push-then-issue-line step open and publish share; and the current branch's open PR, which review-pass reads too), branch.py (the branch noun - create, off, busy, base-sha, sync and retire - with its unknown-op refusal and every usage line, and the branch concept the other nouns read, its one copy since the bash branch module went: the flow's branch name and its redo form, a ticket branch's name, the discard rule's own-branch proof and discard, branch_retire, every arm of `branch retire`, which redo calls in process, the start-point decision and the fork create and off share (new_branch_start, fork_new_branch), and create's own discard-rule decision (discard_create_work)), review.py (the review noun, all thirteen verbs: the verb dispatch with its unknown-op refusal and every usage line; begin, path, terminal, resume and retire, over review_record.py; file, built on filed_finding.py; known-items, built on known_items.py; standards, which prints the Standards resolution it reads from standards.py; ci and ci --no-wait, their argument parse and usage line, the wait itself ci.py's; base-ci and its answer, what the base's CI says for the flow's PR, over what base_ci.py reads; rerun and ci-log, over the failing counted checks ci.py counts; ready, ci.py's CI gate, the PR marked ready, then phase.py's finish called in process), base.py (the base noun - set, its --flow form included, show and clear - with its unknown-op refusal, every usage line, the base note and require_on_origin's checks, beside the base concept's default-branch lookup and the default-branch noun (run_default_branch), the base branch in effect now, as base_branch_into reads it for init, and the base a branch belongs to, as recorded_base_into reads it through base_of_record, the one rule over a record already read, its recorded base read off the branch's record in branch_record.py), host.py (the host - the host table, HOSTS, one frozen Host row per host keyed by the host constants, holding every per-host fact the plugin uses, the names of the host's tools among them (its ask tool and, on Antigravity's row, its read, shell, write and edit tools), but for the facts only the agent noun uses, such as agy's search tools, which stay in agent.py, beside the no-host defaults, the environment detector, host_detect, and its known-host companion, known_host, the detected host's row or None for no host or an unknown ORCHESTRATOR_HOST, and the host rule the hooks read, hook_host, which names Antigravity from hook.py's `--host` and otherwise falls back to the payload rule for Claude Code and Junie, host_from_project_path - the plugin and flow commands a message names for it, and the stop block naming the fresh session's next step that the phase noun's boundary and advance and spec pause print), checkout.py (the Checkout concept: the bound-checkout handle (BoundCheckout, made once per checkout from a git adapter and a path, from the run context for its root, or by its constructor for a carrier that already holds a root and the adapter bound there, the last two binding nothing again, its path resolved once to its adapter's textually normalised directory, which can differ from the one git runs in across a `..` after a symlink and which the handle exposes as its resolved directory, the one its holders read the checkout's files at, while messages name the path as given), whose interface is one checkout's facts - its kind (main, ticket, side or hand-made, which the handle answers itself), its branch, with its detached-HEAD refusal, the branch a rebase in progress is rebasing, whether a merge, a rebase or a `git am` is in progress, its git folder, the work to discard and the discard sequence, the tree status and the clean-tree refusal - and the helpers that take a handle in place of an adapter and a path, their repository-wide reads made through its adapter - the busy-checkout refusal and the flow-branch discard below, the side-checkout marker read and planning_allowlist.py's dirty-path scan; the main checkout, the checkout a branch is checked out in, the ticket-worktree path, the checkout scan init, status and archive read - every checkout with its kind (checkouts, checkout_classify, checkout_kind) and each side checkout's marker issue, the issue its ownership marker records, read once per scan from the marker its classification found (side_checkout_marker_issue_in, the marker-content rule, beside the marker's name, which the side-checkout module re-exports), what one holds (checkout_holding) - the ticket-worktree listing and refusal (ticket_worktrees_under, refuse_ticket_worktrees), the busy-checkout refusal on its flow, branch and tree signals (checkout_busy, refuse_busy_checkout), and the discard rule's pieces (ADR-0054): the flow-branch proof and the flow-branch discard, the work to discard and the discard sequence being the handle's; its one copy since the bash Checkout module went), side_checkout.py (the side-checkout noun (ADR-0037) - add, list, remove, prune and issue - and the Side checkout concept the other nouns read: the ownership marker, and the teardown, a side checkout archived into the main checkout's archive through archive.py's archive_flow then removed, a site the archive noun calls itself, and the glossary's **Finished**, side_checkout_finished, which doctor's finished-side-checkouts check reads, over the scan's Checkout and one VerdictReads per sweep or check (verdict_reads, given the default branch and the base setting beside it: the default branch, the base in effect read once over that setting and every branch's record read once, at first need), and what the autopilot noun reaches: add (side_checkout_add, with the add record it holds locked while it runs and unfinished_add, the one check for a worktree a killed or failed add left that the next add would finish, the short slug and its clash suffixes a picked-up issue's side checkout is named by), the finished sweep (side_checkout_prune, its merged-PR close calling merged_close.py's close_missed_finish in-process), and the two lookups, side_checkouts_dir and side_checkout_for_issue, the second of which merge_sync.py reaches too), repo.py (the repo noun - show, with --name and --host - and the Repo pin and its resolution, the owner/name split and whether the host came from origin's SSH URL, the pin keeping the origin URL it read, which doctor's origin check reads through it), state.py (the state noun - get and set - over flow_state.py's readers, its multi-key writer and the key table's owner column, which says which keys `state set` may write), triage_labels.py (the triage labels table, its one parser, and the expected labels doctor checks), and liveness.py (the Liveness module, its one copy since the bash liveness.sh went with the bash autopilot noun: the `<pid> <start-time>` record and issue_alive, whether an issue's claim is alive, run_alive, whether an issue's run record names a live process, which the tick asks before it picks the issue up and before a merge queue step, a recovery sync or a `ci` stop on the issue's PR or a `base` stop on the issue, run_since, since when that run has held the issue, the run, tick and hit files with their begin and end, the stop file, the landed record a tick's stop keeps across ticks, the watch pidfile, and the session log naming, the start a log's name gives (log_start), every logged session by name and last change alone (logged_sessions), the log of a claim's session (claim_log) and the logs' 14-day prune) and wait.py (the Wait module's one copy: the re-callable block and a re-callable wait's stored total, with the provisional guard, the limited mark and the decision whether a GitHub rate-limit wait fits in the block, which gh.py's limit handling asks); doctor.py the doctor noun and its alias health (the reporter, the env and flow check registries, the GitHub probe each answer is read once by, and doctor's own checks, each a registry entry named for the bash check it replaced); audit.py the audit noun (begin, report, file and file --run, and the drift line of an audit-filed body that the issue noun reads); review_pass.py the review-pass noun (begin and known-items); spec.py the spec noun (fetch, update, comment and comments on the flow's issue through the issue noun in-process, pause and pause --round with their markers, round-dir and round, reaching the round directory through spec_round.py), its two markers and the round marker's parse; spec_round.py the Round directory's one owner, a concept module with no noun: Round(directory) and Round.given, the argument constructor that drops a <dir> argument's trailing slash and checks the directory, the round file names as constants with Round.path and the lens_file and ticket_file accessors, Round.require, the required-file check, Round.token, the read of the round token the lens wait keys its stored total by, Round.ticket_numbers, the ticket listing, and the fetched-copy rule (fetched_file, base_file and take_base), the round's state, a RoundState enum member, its hold, the saved answer, the round's local tail and applied.log's reads and the GitHub write that records itself, under one label or a group of labels, beside the rounds directory, the reset with its carry, which writes each round a new round token, the in-flow check, round 1's sweep, round k's carry, the round count's parse and the two applied.log labels; glossary.py the glossary noun (terms, show and match: the root GLOSSARY.md's entry grammar as pure functions over text, and show_file, the reader of one entry from any file, which orch.docs_lint's side checkout rule calls in process); parallel.py the parallel noun (show: the parallel cap, read through git.py's config_value); route.py the route noun (show: the default route, read the same way); slug.py the slug noun (it owns normalize_slug, the one normalisation a slug gets, which init and side-checkout import, and prints it); init.py the init noun (the busy and planning-allowlist refusals, the adoption gate, the trust warning, the seed, the archive of a done flow, the folders and git exclude, and the state write); status.py the status noun (the flow lines, the "No active flow" line and the listing of the other checkouts); archive.py the archive noun (the flow archived in place in the main checkout, or from a side checkout into the main checkout's archive and the worktree then removed, through side_checkout.py's teardown) and the archive concept it owns (the flow-less entries, FLOW_LESS_ENTRIES; where a flow is archived, archive_root, the one rule for the home; the exclusive archive directory and the move; the archive itself, archive_flow, which init and side_checkout.py's teardown and sweep call; and its ticket-worktree refusal, archive_refuse_ticket_worktrees); help.py the help noun (the command list, which began as bash cmd_help's and is now edited in place, its printed output pinned to the HELP constant by the whole-text comparisons of tests/test_entry_point.py, an entry's wording by per-entry checks); phase.py the phase noun (advance and boundary, and finish, the phase recorded or, in an autopilot session, the Standing finish, which review ready calls in process); redo.py the redo noun (review and spec, with the retire plan, the attempt retire - the PR closed, then the branch retired through branch.py's branch_retire and recorded in one state write - and the closing write); agent.py the agent noun (set, show, clear, get, definition, sync and roles, the HostSpec table of each host's agent-only settings, keyed by the host constants, its display name read from the host table, as are the agy read, edit, write and shell tool names ANTIGRAVITY_TOOL_MAP translates to, the agent copy-sync of .junie/agents/ for Junie and .agents/agents/ for Antigravity, AGENT_NAME_SHAPES, the agent name shapes orch.docs_lint's agent settings rule reads through agent_shape_ere, and autopilot_setting_check, the autopilot model and effort check, which the autopilot noun calls in process), with junie_session.py (a concept module with no noun that holds Junie's own file reading for doctor's agent settings check: the session index read, the log listing, the one log reader, the session log search, the report of what each agent ran on and the unrecognised-model check, behind its one entry, doctor_records(cache, root, home), which agent.py's settings report imports only when its loop reaches the Junie row, so no agent or autopilot verb loads it); breakdown.py the breakdown noun (publish and state: the draft parse in memory and the publishing order, the save point read and written through breakdown_save_point.py, and published_breakdown, the one rule state and publish share for a published save point: one read of the issue's breakdown, stale when it is gone or a recorded ticket is no longer linked, else its kind; state answers partial from the save point alone, and `ticket exists`'s kind or none when there is no save point); breakdown_save_point.py the breakdown save point's one owner, a concept module with no noun that imports neither the breakdown nor the ticket module: BreakdownSavePoint(root, parent), its layout, the one the bash noun wrote, the numbers file's read and append with their last-line-wins and canonical-position rules, the draft save, the published marker, what the save point says (published, partial or nothing, never whether the breakdown is still on GitHub) and its removal; spec_review.py the spec-review noun (begin, check, apply, wait and prompt), with spec_review_batch.py (the batch and lens findings parse and the validation check and apply share), spec_review_tickets.py (the ticket items parse and the offline checks) and spec_review_apply.py (the apply verb whole, behind its one entry, apply(), which the noun's run dispatches to: its usage line, its one option table, the parse and checks, the answer, the edits, the changelog, --resume, and the order of the GitHub writes, each made through spec_round.py's Round, which saves the answer and records the writes in applied.log); verification.py the verification noun (a re-callable command, its runner started through its own `-c` start, RUNNER_BOOTSTRAP, at the module's `__main__` entry point): standard library only, Python 3.9+; __main__.py the entry point (the version check, in syntax every python3 compiles), cli.py the noun table, each row its module and its entry, and the run context (RunContext: the checkout root, the git adapter bound there and the environment) that run_context, its one maker, makes for every noun's entry(argv, context), gh.py and git.py the only places gh and git run (gh.py's operations among them the sub-issue listing, link and unlink, the blocker list, add and remove that the ticket and issue commands call, claim_delete, the claim ref's push to origin, claim_create, the claim commit pushed only where origin holds none, issues_labelled_rows, the questions verb's needs-human listing, issues_any_labelled_rows, the tick's one listing of its flow issues, prs_open_labelled and issues_state_labels, the listing of the approved PRs and the one read of their issues that a tick's upkeep of the merge approvals makes, pr_look, the one request of a look at a PR, for its turn in the merge queue, for the build of a merge batch and between two ticks, and what doctor asks: the auth status probe for a host, the repo's label list, gh's local default repo, the sub-issue support probe and the merged-PRs read; git.py's push, answering git's failure, its reason derived by `git_push_reason` at the call site, and the claim create's empty_commit and push_new_ref, and git_failed, which hands a failed run's stderr on as bash let it through), gh_fake.py the gh adapter's fake on the gh fake's file store, whose layout its module docstring documents, with its claim seeder and reader (claim, which writes a claim into the store, and claim_held, whether the store holds one), git_fake.py FakeGit, the git adapter's in-memory fake, with COULD_NOT, its seeded operations' "could not" values, root.py the checkout root run_context resolves before cli.main dispatches any noun, and the not-in-a-repo death outside one
scripts/orch_py/tests/        the pytest suite: in-process tests of each noun against the fakes (the verification noun's against real repositories and real processes, but for its two refusals on FakeGit, and the worktree and git-status cases of init, archive and status, and the checkout module's own tests, of which a git step that fails, a git read proven never made, the busy-checkout refusal's flow and branch signals, the working-tree-status reads, a relative path under an unbound fake, and the detached-HEAD refusal's exit code and suffix run on FakeGit, and the ticket noun's close, merge and reclaim and the ticket-worktree noun's add, list, remove and teardown, whose argument, usage and no-worktree refusals, close of a ticket with no worktree, close's GitHub refusal, add's existing-branch and detached-HEAD refusals, list with no ticket worktrees and list's unreadable-checkout-list refusal run on FakeGit, as do reclaim's guard, but for its two discards-nothing cases, and its detached-checkout refusal, and the review noun's ready side-checkout pointer and its resume's first rerun, dirty-tree refusal and discard, rebase, stopped git am and side-checkout cases and off-branch refusals, whose refusals of a loop that is not pending or interrupted and whose mid-redo rerun, next and terminate run on FakeGit, and the side-checkout noun's list, issue and remove, of whose refusals list's and remove's on an unreadable checkout list run on FakeGit, and its add after a killed or failed add of the same name and beside one still running, with the name choice for a picked-up issue beside the same leftovers (test_side_checkout_unfinished.py), and the branch noun's sync and base-sha, of whose refusals decided before any fetch or merge sync's of a detached HEAD, a branch recording no base, a branch that is its own base, a ticket branch and an unreadable state.json, and base-sha's of a detached HEAD and of a base neither on origin nor local, run on FakeGit, as does sync's refusal of a git config git cannot read, and as does base-sha's no-recorded-SHA fallback, on ReadCountingGit to count its record reads, its create, off and retire beside same-named tags and branches and its create and off over a clashing edit and its create over a stopped git am, and the default-branch noun's ambiguous origin/main and no-fetch --sha and the base noun's shared setting across worktrees, and the merge batch's combining of PRs into the batch commit and finding of those that conflict with the base (test_merge_batch.py), of which a commit git fails to make runs on FakeGit, and its batch branch on a real origin, with the syncs before and after a batch (test_autopilot_merge_sync.py), and autopilot-up's version, commit and porcelain reads and the autopilot container's global and local config, and each verb handed a run context made from a checkout root, through an unbound real adapter, run from another repository's directory (move_elsewhere), for git's -C and working-directory semantics FakeGit does not model - agent set, clear, sync, definition, show and get, archive, audit begin and file, autopilot ask, base set, show and clear, breakdown state, branch create, off, busy, sync, base-sha and retire, default-branch and its --sha, doctor --flow, finding-triage scan, handoff fetch, init, issue ready, parallel show, phase advance, pr open, publish, release, comment, comments, fetch, update, draft and ready, redo review and spec, repo show, review ci, ready, rerun and resume, review-pass begin and known-items, route show, side-checkout add, list, prune and remove, spec comment, spec-review apply, status, ticket close, merge and reclaim, ticket-worktree add, list and remove, and verification run and stop - against real repositories, ADR-0067's exceptions for what a fake would only restate), the gh adapter's contract tests against a fixture gh, the git adapter's tests against a real repository and its fake, doctor's report, every group and check through doctor.run, in test_doctor.py, and the end-to-end checks of orch.sh's dispatch (test_dispatch.py), doctor's own python3 refusal among them; protocol_bound.py the protocol bound's hooks, a hard bound on each test's setup, call and teardown that conftest.py imports and an inner pytest run can load from a one-line conftest; conftest.py the clean environment and the real-gh guard, the shared teardown stop (stop, through the real os.kill and os.killpg saved at import, with its TEARDOWN_WAIT, and kill_recorded, for the pids a test only recorded), the stop-signal helpers the wakeup, autopilot watch and lens bench tests share, in one section (STOPS, the stop signals, INT and TERM, OTHER_STOP, each one's other, SIGNALS, the INT/TERM parametrize marker over STOPS, Interrupted, what a raising stop handler raises, with raise_interrupted, that handler, raised_before, a recording raising handler for a signal raised just before given pthread_sigmask calls, stops_set_to, both stops set to one handler while entered and the saved ones put back on leaving, raising_stops, the fixture putting raising INT and TERM handlers in place, and stop_raised_once_set, a stop raised the first time the code under test sets a stop's handler), and the shared fixtures, among them the real-repository ones the checkout, side-checkout, archive, status, init and ticket tests share (worktree_add, mark_side, hold_flow, done_flow, side_checkout, archive_main, the FakeGit side checkouts doctor and the side-checkout sweep share (linked_worktree, SideCheckouts, sha_of, and ReadCountingGit, the FakeGit counting, at the git adapter's boundary, the record, base-setting and bound branch reads), the archive_clock that returns PINNED_CLOCK, with its ARCHIVE_STAMP and archived, the file helpers files_under and orch_files, the patching helpers before_first_call, which runs an act once just before the first call of a method or function, and fail_every_lock, which makes every lock fail other than by being held, the fresh-interpreter probe fresh_loaded, and the ticket nouns' ticket_repo with its TICKET_PARENT and TICKET7, ticket7_repo, relink_worktrees, orch_tw, wt_dir, wt_path, added, git_of, loose_tip, has_branch, lock_ref, conflicting, git_dir_of, rebasing, mid_rebase, am_stopped, stopped_am, stopped_am_in_rebase, interactive_refusal, no_worktrees and CloseReasonsRecorded, the gh fake keeping each close's reason), new_template, the directory a template built once per process goes in, shared by the autopilot container and autopilot-up tests, add_origin, which writes a repository's origin remote, shared by the autopilot container, review ready and side-checkout noun tests, and the shared constants any test imports: the pinned clock PINNED_CLOCK with its ISO 8601 form PINNED_STAMP, and the env dicts CLAUDE (the host named by ORCHESTRATOR_HOST), CLAUDE_DETECTED (the host found from CLAUDECODE), AUTOPILOT (CLAUDE under autopilot) and AUTOPILOT_ONLY (autopilot with no host)
scripts/orch_py/tests/lens_bench/ the lens benchmark's hand-built output directories, which tests/test_lens_bench.py measures
scripts/orch_py/orch_entry.py the package's entry, which orch.sh execs as `python3 -S "$ORCH_SCRIPTS/orch_py/orch_entry.py" <noun> <arg>...`: it imports the orch package's __main__ and runs its main, as `python3 -m orch` would, its own directory first on sys.path, never the caller's, under PYTHONSAFEPATH too; in syntax every python3 compiles, so orch/__main__.py's version check stays the one Python 3.9+ gate
scripts/orch_py/hook.py       the hook entry, run by each hooks/hooks.json line as `python3 -S "${CLAUDE_PLUGIN_ROOT}/scripts/orch_py/hook.py" <hook>`, and by each root hooks.json line as `python3 -S scripts/orch_py/hook.py <hook> --host antigravity`, one process per hook call: `--host antigravity` after the hook name sets the hook's host, any other `--host` value, or none, exits 1 with an `orch:` line, and any other argument is ignored; its HOOKS table maps <hook> to its orch/hooks/ module's function, an unknown or missing one exits 1 with an `orch:` line; below Python 3.9 it exits 0 with no output (fail open), before it imports orch; its own directory first on sys.path, never the caller's, under PYTHONSAFEPATH too
scripts/orch_py/autopilot_container.py the autopilot container's entrypoint, the image's ENTRYPOINT as `/usr/bin/tini -- python3 /home/orch/orchestrator/scripts/orch_py/autopilot_container.py`, so tini is PID 1 and reaps orphans: it hands its argv and a copy of its environment to orch.autopilot_container's main; below Python 3.9 it exits 1 with an `orch:` line, before it imports orch; its own directory first on sys.path, never the caller's, under PYTHONSAFEPATH too
scripts/orch_py/orch/autopilot_container.py the entrypoint's steps, main(argv, env): checks the env file (the required variables, REPO an owner/name or host/owner/name, and ORCH_PARALLEL a positive integer), sets gh up as git's credential helper, configures the commit identity and the permission mode, clones the repo (or reuses a finished clone, one carrying the orchestrator-clone-finished marker in its .git or, cloned before the marker, with a HEAD commit and an index; an unfinished clone, cut short by a container stop, is warned about, emptied and cloned again; a .git, a marker or an index it cannot test, or a clone directory with no .git it cannot list, for any reason but its absence, or a git failure reading HEAD, is refused with nothing emptied), confirms every clone's origin as REPO (a mismatch, or an origin it cannot read, is refused with the clone kept) and writes the marker, removes the clone's shadowing local keys (orchestrator.autopilot.*, the agent settings, orchestrator.parallel and the commit identity), writes the parallel cap from ORCH_PARALLEL and the other autopilot settings to the global git config, writes the role settings and runs the `autopilot show` validation through orch.cli.main in-process, writes the host id, then execs `bash $ORCH_SH autopilot watch` (watch, the one exec); CLONE_DIR_DEFAULT is the clone directory's default, which orch.docs_lint's clone directory rule reads; tests/test_autopilot_container.py tests it
scripts/orch_py/orch/hooks/   the hooks ported to Python, each module's main(stdin_text, env) returning its output and exit status: core.py what every hook shares (the raw-text test a hook makes before it parses its payload, raw_text_may_hold, with the one JSON `\u` escape rule it rests on, holds_json_escape, the payload reader, Antigravity's camelCase one among them, keyed on rootConversationId, each host's deny, block and context shapes - Antigravity's injectSteps, decision "deny" and "continue", and empty stdout for a pass-through - payload_host, the one hook-host rule the payload reader and the Bash hook apply, marker paths, the tool-path handling, the plugin root, the entry-point grammar the grilling and quick-implementation hooks share), grilling.py (the planning message, on PostToolUse for Skill, on Junie's UserPromptSubmit, and on Antigravity's PreInvocation and PostToolUse for read_file, the latter recording it pending, its marker written only once the message is built), guard.py (the edit guard, its repo root resolved by git, on Claude Code and Antigravity), session_start.py, quick_implement.py (the lift, on Antigravity a read_file of the plugin's own orch-quick-implement SKILL.md by a path that names the skill, or a prompt naming it), paste_guard.py (both paste guards, PreToolUse on AskUserQuestion, ask_question on Antigravity, as main and Stop as stop_main, sharing one bounded transcript scan, Antigravity's on its transcript_full.jsonl steps; the PreToolUse one is not run on Junie) and bash_guard.py (the Bash hook, on plugin subagents' and autopilot Bash calls, and on Antigravity's run_command for subagents and autopilot: under every mode it denies a pgrep or pkill word outside single quotes and quoted-delimiter heredoc bodies, read by one short character loop that is approximate on purpose (ADR-0074), and writes nothing for any other command, never rewriting one); tested in-process, and end to end from both hooks files in tests/test_hook_entry.py
scripts/orch_py/requirements-dev.txt the pinned dev dependencies: pytest, pytest-xdist, pytest-timeout (the package itself needs none)
scripts/orch_py/pytest.ini    the pytest settings: the tests folder, the package on the module path, the per-test timeout (and through it the protocol bound, tests/protocol_bound.py, at twice it), no cache directory, the built-in pytest plugins the suite uses none of switched off (logging, doctest, pastebin, nose, junitxml, stepwise, legacypath), tests/xdist_prewarm.py loaded, and xdist's worksteal distribution
scripts/orch_py/tests/xdist_prewarm.py the pytest plugin pytest.ini loads, which acts on an xdist run alone, in the process that starts the workers: it compiles the package and the tests once into a temporary PYTHONPYCACHEPREFIX directory the workers share and the run removes, through pytest's own assertion rewriter, and sizes `-n auto` on a machine with more than 4 CPUs to its physical cores plus 2, unless `PYTEST_XDIST_AUTO_NUM_WORKERS` is set (Develop)
scripts/orch_py/dashboard.py  the dashboard's entry, its image's ENTRYPOINT: below Python 3.9 it exits 1 with an `orch:` line, before it imports orch, then hands orch.dashboard's main a copy of its environment
scripts/orch_py/orch/dashboard.py the dashboard's web server (how-it-works' Dashboard): main(env, clock), the settings it takes from the environment, the host names it answers to, the headers of every answer and the fixed paths it serves; tested over HTTP in `tests/test_dashboard.py`
scripts/orch_py/orch/dashboard_data.py what the page shows, taken at each request from the autopilots' volumes, a history file read again only once it has changed, and the JSON shape of it, which its module docstring documents
scripts/orch_py/orch/dashboard_logs.py what the page takes from the session logs, read from a log's start and end alone: a session's last steps and the weekly Claude usage
scripts/orch_py/orch/dashboard_times.py the times made of the history's lines: a flow's total, waiting and stages, which flows are done, and the typical times; tested in `tests/test_dashboard_times.py`
scripts/orch_py/orch/dashboard_versions.py the plugin's releases, read from its public changelog at most once an hour; tested in `tests/test_dashboard_versions.py`
scripts/orch_py/orch/dashboard_page/ the page itself, plain HTML, CSS and script with its manifest and icons: whatever the data holds goes in as text, never as markup; its script is run on the server's data in `tests/test_dashboard_page.py`, which needs `node` and is skipped where there is none
scripts/orch_py/orch/dashboard_compose.py the dashboard's compose project, which autopilot_up.py brings up: its name, its settings file's name, its removal command, the server's default directory and port, which dashboard.py takes from it, and its compose file, made anew for each run from the autopilots' repo volumes
scripts/autopilot-up.py        the autopilot-up entry, run as it is or as `python3 scripts/autopilot-up.py`: below Python 3.9 it exits 1 with an `orch:` line before it imports orch, then puts scripts/orch_py/ first on sys.path and hands orch.autopilot_up's main the checkout above it
scripts/orch_py/orch/autopilot_up.py brings the autopilot compose projects up or rebuilds them from the checkout (how-it-works' Updating the plugin), and last, while docker/dashboard.env exists, the dashboard's: main(argv, env, root), tested in `tests/test_autopilot_up.py` against FakeDocker and real git
scripts/orch_py/orch/docker.py the docker adapter, the one place the plugin runs `docker`: a compose operation takes its directory and env in its Compose, docker/ with ORCH_ENV_FILE, --env-file and -p, and the compose file's text where it is no file there, which goes in on stdin, and engine, volumes, project_has_containers, image_ids and image_rm take only the env; adapter(env) picks FakeDocker when ORCH_DOCKER_FAKE_STORE is set
scripts/orch_py/orch/version_bump.py gathers the changelog fragments into one version bump, a port of the deleted version-bump.sh byte for byte but for the departures its docstring names: main(root), tested in `tests/test_version_bump.py` on checkouts built in tmp_path
scripts/orch_py/orch/docker_fake.py FakeDocker, the docker adapter's fake: its `docker` runs answered from per-project canned files in the ORCH_DOCKER_FAKE_STORE store, which records each call; DockerStore seeds the store and reads the calls back
docker/                       the autopilot container: `Dockerfile`, `compose.yaml` and `.env.example` (how-it-works' Autopilot Setup documents them); and the dashboard's: `dashboard.Dockerfile` and `dashboard.env.example`, copied to `dashboard.env` to turn it on (how-it-works' Dashboard)
scripts/version-bump.py       the version-bump Action's script, run from the checkout's root as `python3 scripts/version-bump.py`: below Python 3.9 it exits 1 with a `version-bump:` line before it imports orch, then puts scripts/orch_py/ first on sys.path and hands orch.version_bump's main the working directory (Develop)
scripts/dev/lens-bench.py     the lens benchmark: run collects headless runs of a lens definition, measure turns them into a Markdown report of per-run cost, coverage, a summary and a diagnosis of the turns spent locating code the spec names; below Python 3.9 it exits 1 with a `lens-bench.py:` line before it imports orch, then puts scripts/orch_py/ first on sys.path and hands orch.lens_bench's main its arguments and its own directory as the bench directory (Develop, Measuring a lens)
scripts/orch_py/orch/lens_bench.py the lens benchmark, whole, a port of the deleted bash lens bench with no jq or awk, its numbers printed as jq prints them: main(argv, bench_dir, runner), measure(directories, out) and run, `claude -p` started through an injectable runner, tested in `tests/test_lens_bench.py` in-process (run with a fake runner against a tmp_path checkout) and end to end
scripts/dev/width.py          the line-width rule's entry, run as it is or as `python3 scripts/dev/width.py`: below Python 3.9 it exits 1 with a `width.py:` line before it imports orch, then puts scripts/orch_py/ first on sys.path and hands orch.width's main its arguments; orch.docs_lint's line width check judges its --root form's files in process (Develop)
scripts/orch_py/orch/width.py the line-width rule, whole: which files it covers and which lines are past 80 columns, a port of the deleted bash rule byte for byte except frontmatter and fenced code, which the frontmatter and fence rules (orch.markdown's frontmatter_end and fenced) judge, and a shell file's comments, every whole-line # comment judged, heredoc bodies and open quotes included, where the bash rule skipped those: main(argv), covered_files, line_findings, root_findings and files_findings, tested in `tests/test_width.py` on trees built in tmp_path
scripts/orch_py/orch/wakeup.py the signal-safe wait, whole: Wakeup, a context manager that while entered routes every arriving signal's number into a wakeup pipe (signal.set_wakeup_fd) and installs a do-nothing SIGCHLD handler (do_nothing), so a signal that arrived just before a wait still cuts it short; its now() reads the clock its sleeps count by, its sleep(seconds) returns the stop signals (INT, TERM) it drained, and its wait(child) those and the child's Popen returncode; leaving restores the previous wakeup fd and SIGCHLD handler; entering runs its steps through held_steps, the shared context manager that runs a set of steps under stops_held, a context manager that holds the stop signals (STOP_SIGNALS, INT and TERM) back on the calling thread while entered; on leaving or a failed step, held_steps holds the stop signals back again and retries the steps' undo under that one hold until it has run, then passes the first exception caught on; stops_recorded, built on held_steps too, is the context manager of do-nothing INT and TERM handlers under which a stop is only written into the pipe and never raises, used by the autopilot watch around its read of the main checkout and around its ticks, and by the lens bench around its claude, while it starts, waits for and stops it, around each git of its runs collection and around the making of its temporary directory; the lens bench run is built on held_steps as well, its handler install and restore an outer held_steps and its swap to "ignore" before its cleanup an inner one's undo; tested in `tests/test_wakeup.py` in-process with real signals and real children, but for stops_recorded, tested through its two callers in `tests/test_autopilot_watch.py` and `tests/test_lens_bench.py`
scripts/dev/hook-edit-width.py the project's edit hook's entry, registered in .claude/settings.json: below Python 3.9 it exits 0 silently before it imports orch, then puts scripts/orch_py/ first on sys.path and hands orch.width_hook's main the payload and the environment (Develop)
scripts/orch_py/orch/width_hook.py the project's edit hook: the width rule and shellcheck on each edited file and each file a Bash call changed, a port of the deleted bash hook, its dependencies injected; not under orch.hooks, the plugin's shipped hooks; tested in `tests/test_width_hook.py` against FakeGit
scripts/dev/lens-bench/       the lens benchmark's fixtures, one directory per lens: its spec body, baseline map and snapshot commit
scripts/test/                 the verification's two entries: all.sh, the full verification, which runs the docs linter, the whole pytest suite, then, where the `/opt/orch-dev-3.9` venv is there, the suite again on Python 3.9, and prints one verdict line (Develop), tested in `tests/test_all_sh.py`, and docs_lint.py
scripts/test/docs_lint.py     the docs linter's entry, the one way to start it, which all.sh and the fragment workflow run: below Python 3.9 it exits 1 with a `docs_lint.py:` line before it imports orch, then puts scripts/orch_py/ first on sys.path, clears git's repo-local and identity variables (orch.docs_lint's git_env) and hands orch.docs_lint's main its arguments and the plugin root two directories above it
scripts/orch_py/orch/docs_lint/ the docs linter, every rule of it, Python 3.9+ and standard library only: checks.py the registry's shapes, registry.py the one ordered list of checks the CLI walks (the rule index), cli.py main(argv, root, checks) with the tally and git_env, markdown.py the readers and listers most rules share and the one answer to a failed read, which its docstring states (judge_files, which gives a rule each file's missing line, unread line or judged lines, judge_together, which gives a rule that compares files their missing lines alone, else their unread lines alone, else its judged lines, the matched-line function (matched_findings) that gives a rule that greps a file list its finding lines, the per-file reader read_file, the missing and unread findings' wording, the reader of the SKILL.md beside a skill file (skill_md_lines), the line readers readable_lines and text_lines, the section, numbered-step and frontmatter readers over lines, the sorted glob, the skill, agent and command listings, the file-tree walk, the grep -r walk, the root-relative path and the flattening helpers), and the rule modules by subject (agents.py: the agents rules, that the host fallback for starting a plugin agent and the implementer's report lines are each stated once, every start site points at Agent settings and names agent get for each role it starts, read through orch.agent's AGENT_NAME_SHAPES, each lens agent owns a non-empty brief, writes a findings file and has a description naming the skills that run the spec review, every agent is named for its file and declares a safe tools: list, a role-mapped one naming only tools agent sync can translate for Antigravity, and the closer's Filing section names every labelled line of a filed body; capabilities.py: the host capabilities rules, that every skill and every agent invoking a mattpocock-skills skill points at docs/host-capabilities.md, no skill or agent names a skill by its Claude-scoped name or hardcodes a host ask-tool name, and the reference keeps its filled table, its Agent settings section, its Unverified Junie cells, its report and subagent pool fallbacks, and its Start a fresh subagent fallback naming a defined agent and orch.sh agent definition; changelog.py: the CHANGELOG rule and the changelog fragment rule; commands.py: the commands, CLI nouns and gh calls rules, that every plugin command a skill or agent offers has a commands/<cmd>.md, no command runs orch.sh itself and each is a thin route to an orch- skill section that exists, no skill or agent calls a sub-issue endpoint and every gh call in one passes -R, and every noun orch.cli's NOUNS and ALIASES route, with the verbs each noun module's OPS dispatches, is in docs/agents/cli-conventions.md's Current nouns table or its Exceptions; docker.py: the Docker and autopilot rules, that .dockerignore lists every pattern of .gitignore's Secrets block, docker/.env.example names every build arg docker/compose.yaml interpolates, every autopilot setting's variable, read through orch.autopilot's AUTOPILOT_SETTING_NAMES and setting_variable, and ORCH_PARALLEL, the autopilot service's CPU and memory limits read ORCH_CPUS and ORCH_MEMORY, and the pinned clone directory, the repo volume's mount target, orch.autopilot_container's CLONE_DIR_DEFAULT and the image's directory are one path; docs.py: the rules over the plugin's own docs, that every docs/<path>.md a skill or agent names exists, the driver loop's steps a-f live once, in docs/driver-loop.md, every doc under docs/ is in CONTRIBUTING.md's Layout map, and CLAUDE.md's Testing section names a Full verification; names.py: the names rules, that no old skill or command name is left outside history, no command is named after a host built-in, no skill or agent names an old glossary file, every skill directory carries the orch- prefix and declares its name, and every backticked orch- name resolves to a skill or an agent; orch_sh.py: the orch.sh resolution, run-through-bash, plugin-root placeholder and skills-only stop text rules; junie.py: the Junie snippet's rules, that docs/junie/AGENTS.md names every agent, finds the plugin, is marked once and lists orch.planning_allowlist's lists, and names each skill's custom agents in its dependency sentences; tokens.py: the names-a-token rule, that each listed file or section names its token, behind the Agent settings, stdin, long-command, autopilot docs, PR-writing, turn-final reply, issue labels, branch verification and Zen of Python readers checks, and the Zen check that the four agents reading docs/zen-of-python.md and orch-audit-code name it and the Standards reviewer names its zen of python | possible Source prefix; skills.py: the skills' structure rules, that the load-bearing headings stay present and in order, each audit skill keeps its command and numbered steps, every reference file is named by its SKILL.md and the spec review's by their sites, quick implementation's steps 1 to 3 run the unattended modes, each skill's description and SKILL.md body fit their caps, a side checkout's recorded issue is read, prefilled and in the glossary, read through orch.glossary's show_file, and orch-interview's Closing holds four route options; review_pass.py: the review loop and review pass rules, that the review pass is defined once in orch-review-pass and quick implementation's step 6 runs it, a standalone pass reads earlier declines and takes --no-smells, the pass's and the loop's reviewer prompts are the seven variables, the implementer and the fixer carry one Cheapest sufficient test paragraph and the Standards reviewer its four test-cost smells outside the smell baseline, the Standards reviewer's Test-cost smells, triage's Authority and the review pass's Review pass section each name Testing Decisions (the spec-named tests rule), and orch-review-pass refers into no orch-review section while every caller invokes it and orch-review keeps no copy; audits.py: the audit rules, that each audit skill's Hand off step files through audit file --run, its Hunt step reads agent get auditor, runs audit begin and names the area-<k>.md findings file and the skill runs no agent sync, its Report step runs audit report and its Rank step states its categories, and orch-audit-tests' opening names the brief whose Brief section holds the quality rule; width.py: the width rule, that no covered line, a whole-line # comment of a shell file among them, is past 80 columns, through orch.width's covered_files and line_findings); tested in `tests/test_docs_lint.py` (the CLI in process and the entry end to end) and `tests/test_docs_lint_<subject>.py`
docs/how-it-works.md          the phases, every command in full, the base branch, hosts, and activation
docs/host-capabilities.md     how each host provides each capability a skill names, and the fallbacks
docs/driver-loop.md           the driver loop (loop steps a-f, its slots, dispatching a subagent) the implement phase and a quick implementation both run
docs/repo-setup.md            everything orch.sh reads from a repo: Standards declaration, verification lines, glossary, ADR directory, triage labels
docs/pr-writing.md            the PR-writing standard: style rules, body and release layouts, and the comment shape every PR body and comment follows
docs/turn-final-reply.md      the turn-final reply procedure and the unattended-printout rule, written once
docs/zen-of-python.md         PEP 20 as fourteen code heuristics, written once, with their weight and scope: the Standards reviewer checks against them, the implementer and fixer write to them, the code auditor hunts with them
docs/adr/                     the architecture decision records
docs/agents/                  this repo's agent-skill configuration: issue tracker, triage labels, domain docs, CLI conventions, coding standards
docs/junie/README.md          Junie CLI setup: the AGENTS.md snippet and the per-prompt fallback
docs/junie/AGENTS.md          Junie snippet: standing planning and finding-the-plugin sections (where orch.sh is, what to do when an orch-* skill or agent is hidden), and each skill's custom agents (JUNIE-5493 workaround)
docs/antigravity/README.md    Antigravity CLI setup: native plugin install, the workspace install T3 Code needs, direct skill invocation, doctor, the hooks, and current fallbacks
hooks/hooks.json              Claude Code's and Junie's hook wiring: each line runs hook.py <hook>
hooks.json                    Antigravity CLI's hook wiring, in agy's format, read by agy alone (ADR-0072): each line runs hook.py <hook> --host antigravity from the plugin root
```

### Prose for judgment, code for facts

Reading state, naming branches, resolving the default branch, and validating
handoffs all have one right answer, so they live in the orch package behind
`orch.sh` (`scripts/orch_py/orch/`), where they cannot drift between
sessions.

## Resolving orch.sh

Only Claude Code expands `CLAUDE_PLUGIN_ROOT` in skills. Junie expands it only
inside `hooks/hooks.json` (which keeps `${CLAUDE_PLUGIN_ROOT}` as is), while
Antigravity CLI uses `PLUGIN_ROOT` in hooks, does not load
`hooks/hooks.json`, and runs the root `hooks.json`'s relative commands from
the plugin's directory. Antigravity CLI gives the model each skill's own
directory, so the relative path works directly without a shell probe. Junie
CLI's agent shell has no `JUNIE_EXTENSION_ROOT` either, and Junie does not tell
the model a skill's own directory. So every skill that runs `orch.sh`, other
than a Claude-Code-only one (see below), states the path one way, in this
order: the `ORCH=` line, then the relative path when the host gave the skill's
directory, then the Junie CLI install lookup:

````
```
ORCH="${CLAUDE_PLUGIN_ROOT}/scripts/orch.sh"
```

If `CLAUDE_PLUGIN_ROOT` is unset and the host gave this skill's directory,
`ORCH` is `scripts/orch.sh` two directories above this skill's own directory
(the plugin root). Otherwise run `ls
"$HOME"/.junie/extensions/*/orchestrator/scripts/orch.sh` (the Junie CLI
install). If it prints one path, `ORCH` is that path. If it prints more than
one, stop and show the human the paths.
````

The Junie step is prose carrying a literal `ls`, not a bash line that sets
`ORCH`, because hosts may not keep shell variables between calls. The glob uses
`$HOME/.junie`, the one install path confirmed so far, and its one-level
`extensions/*/orchestrator` matches the installed extension but not the
marketplace clone under `extensions/marketplaces/`. Keep the relative-path
sentence, the Junie `ls` sentence and the two "If it prints" sentences intact,
in that order, then call `bash "$ORCH" <subcommand>` everywhere else. Do not
copy the scripts into a skill. Commands never run `orch.sh`: each is a thin
route into a skill, usually an `orch-flow` section (see [Naming host
capabilities](#naming-host-capabilities)).

A skill that reads another file under the plugin root names it as
`"${CLAUDE_PLUGIN_ROOT}/<path>"`, and the same file carries a sentence starting
``If `CLAUDE_PLUGIN_ROOT` is unset, the plugin root is``, naming the same
steps the `ORCH` fallback does: two directories above this skill's own
directory when the host gave it, else two directories above the `orch.sh` that
`ls` printed. The docs lint (`orch.docs_lint`'s `orch_sh.py`, its tests
pytest cases in `test_docs_lint_orch_sh.py`) fails when a
skill or command mentions `CLAUDE_PLUGIN_ROOT` any other way, runs `orch.sh`
without these steps in order or without `bash`, names the plugin root without
both steps in order in that same sentence, or names a path through a
`<plugin root>/` placeholder.

A skill that is Claude Code only, like the quick autopilot, takes a second form
instead. It is marked by its frontmatter `description:` ending in "Claude Code
only." (read from the frontmatter only, never the body; a command is never
marked, so one whose description ends so stays cross-host). Its form is the
`ORCH=` line, then one stop for when `orch.sh` is not at that path, saying the
skill is Claude Code only and needs the full plugin. The stop names `ORCH` or
`orch.sh`, never `CLAUDE_PLUGIN_ROOT`. It leaves out the Junie lookup, the "If
it prints" steps, the relative fallback, the plugin-root fallback sentence and
orch-flow's skills-only stop text. The docs lint still requires the `ORCH=`
line of a marked skill that uses `orch.sh`, or the `ORCH` variable written
without braces, and still flags `CLAUDE_PLUGIN_ROOT` outside it, and flags a
marked skill that carries the Junie lookup or any skills-only stop text. Every
other skill and every command stays on the cross-host form above. A marked
skill that names a file under the plugin root defines the plugin root there as
two directories above `ORCH`, since it has no fallback sentence to define it.

## Naming host capabilities

Skills and the agent briefs under `agents/` describe capabilities ("invoke a
skill", "start a fresh subagent", "ask a multiple-choice question") in
host-neutral prose and point at
[docs/host-capabilities.md](docs/host-capabilities.md),
which maps each capability to each host and documents the fallback where a host
lacks one. Never hardcode a host's ask-tool name (`AskUserQuestion`, `ask_user`,
`ask_question`) in `skills/` or `agents/`; the docs lint (`orch.docs_lint`'s
`capabilities.py`, its tests pytest cases in `test_docs_lint_capabilities.py`)
fails on any occurrence. A phase records every fallback it
took in its handoff's **Host fallbacks** section, which `handoff validate`
requires for flows started on 1.0.0 or later (a flow already in progress at
upgrade is exempt); the review phase writes no handoff, and records its
fallbacks in the iteration's review record and the loop's terminal PR comment;
an agent records its own where its brief says. Commands
are Claude Code shortcuts only: each one routes
to a skill, or to one section of it (usually an `orch-flow` section), and holds
no behaviour of its own, so invoking the skill on another host is complete.
The docs lint (`capabilities.py` and `commands.py`, their tests pytest cases in
`test_docs_lint_capabilities.py` and `test_docs_lint_commands.py`) fails when a
skill, or an agent that invokes a `mattpocock-skills` skill, never points at the
reference, when a skill or agent offers a `/orchestrator:<cmd>` that has no
`commands/<cmd>.md`, or when a
command runs `orch.sh` or routes to a section that does not exist, or when the
reference lacks its **Run a subagent pool**
row and fallback subsection, or a subagent pool site (`orch-quick-autopilot`'s
step 3, an
audit's Hunt step) does not name that capability.

## Command names

A command must not share its bare name with a host built-in command (for
example Claude Code's `/plan`, `/review`, `/status` or `/doctor`), because the
typeahead lists both. The docs lint enforces this against the list of Claude
Code built-ins in `orch.docs_lint`'s `names.py`, its tests pytest cases in
`test_docs_lint_names.py`.
