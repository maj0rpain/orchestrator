# Coding Standards

Judgement calls for code in this repo that no lint or test enforces. The
Standards reviewer, ticket subagents and the fixer all read this doc. Rules a
check already enforces are left to that check.
Line width is one of them: see CONTRIBUTING's Develop section.

## 1. Reuse, then extract only what reacts the same

Call a helper that already does the job rather than writing its body again.
Extract a new helper when two or more call sites share both the shape and the
reaction to its result. Keep the duplication when a helper would need a mode
argument or callback to serve callers that react differently, or would replace
a single line with a single call. `.out-of-scope/` records extractions already
weighed and declined.

A change that introduces a helper moves onto it every existing site in the repo
that shares both the helper's shape and the reaction to its result. That move
is part of the change, not scope beyond it.

## 2. Route every `orch: ` message through `die` or `warn`

Never write a hand-rolled `printf 'orch: ...' >&2`. `die` prints the message
and exits, with status 1 or the code it is given (`die(message, 2)`); `warn`
prints it and returns, for a non-fatal message.
The exceptions are the checks that run before `die` can be loaded, each
printing its own `orch: ` line: `orch.sh`'s `python3` check
(`orch_python_require`), since `orch.sh` sources
nothing, and `require_python` in the Python entry point
(`scripts/orch_py/orch/__main__.py`), which runs before `orch.common`'s `die`
is imported. The hooks are the other: `scripts/orch_py/hook.py` writes its
unknown-hook and unknown-host lines by hand for the same reason, and each
hook in `scripts/orch_py/orch/hooks/` returns its stderr, `orch: ` lines
included, in its result for `hook.py` to write, never printing it. The
autopilot container's entry script, `scripts/orch_py/autopilot_container.py`,
writes its below-3.9 line by hand for the same reason, and so do the
dashboard's entry script, `scripts/orch_py/dashboard.py`, and
`scripts/autopilot-up.py`'s version check, each before it imports `orch`.

A command that reserves exit 1 for a meaningful "no" exits 1 only for that "no"
and exits 2 on every other failure: each death that is not the "no" itself goes
through `die(message, 2)`, or through a helper's `code=2`, while a helper
misused by its own caller may keep its option check's status 1. The gh guard's
death for want of a Repo exits 1 whatever the command reserved, so such a
command that reaches GitHub resolves the Repo itself before its first GitHub
read (`if not gh.pin(): die(REPO_REMEDY, 2)`). Likewise every noun, being Python
(ADR-0067), dies exit 1, whatever its verb reserved, when it finds no python3
or one below 3.9 (`orch_python_require` in `orch.sh`, `require_python` in the
Python entry point): the verb never started, so the death comes before any
"no" it could mean.

## 3. No variable named after a function its file defines or imports

A variable - a function's local, a parameter among them, or a top-level one -
never takes the name of a function that its own file defines at file level or
imports under that name - for example `die` or `warn`, in a file that imports
them from `orch.common`. The shadowing reads as a call where there is none. Any
other function is not shadowed, so its name is free: a variable may be named
`now` in any file that neither imports `now` from `orch.flow_state` nor
defines a `now` of its own at file level.

The exception is the name of a pytest fixture, in a file that defines or
imports the fixture. A fixture is never called by its name - pytest refuses
the call - and a test that asks for it receives its value in a parameter of
that name, so there the name already reads as that value. A variable may take
it when it holds what the fixture gives, made or received another way:
`repo, new_tip = moved_on` beside a `repo` fixture, a helper's `repo`
parameter, the local a fixture builds its own value in. A variable that holds
anything else still breaks the rule: a parametrized `tracked` that is a bool,
beside a `tracked` fixture giving a repository, takes another name.

## 4. One meaning per variable

A variable holds one meaning over its whole lifetime. When a function needs a
second value, give it a second name rather than reusing the first.

## 5. Read a process substitution to EOF

In the remaining bash (`scripts/orch.sh`, `scripts/test/all.sh`), never leave
a `while read … done < <(…)` loop early with `return`, `break` or `exit`: the
producer may still be writing, and where `SIGPIPE` is ignored it prints a write
error on stderr. Capture the whole output into a variable first
(`out="$(…)"`), then loop over its lines with
`while IFS= read -r line; do …; done <<< "$out"`, which may be left early,
since no producer is still running. Skip that loop when `out` is empty: a
here-string of empty output still feeds it one empty line, where the
process-substitution loop ran no iteration. Or iterate a variable's words
directly when there is no producer to run. Both work on bash 3.2, which
`orch.sh` must run on.

## 6. A per-item helper starts no external command for work bash can do

A helper in the remaining bash (`scripts/orch.sh`, `scripts/test/all.sh`)
called once per item (per file, per label, per issue, per worktree) starts no
external command for work bash can do itself, such as reading a small file,
taking a path's last component or testing membership in a list. Reach for
bash's own builtins: `$(<file)` to read a small file, `${path##*/}` for a
path's last component, and pattern matching (`case`, `[[ ... == ... ]]`) for
membership in a list.

## 7. Defer an import only outside a time-bounded step

A module the entry or a hook imports on every run defers what only one branch
needs into that branch, but only where the deferred import cannot land inside a
time-bounded step - a stop's grace after TERM, a signal handler, a teardown.
There it is imported at the top, as `orch/verification.py` does: its deferred
imports once ran inside a stop's grace and made every stop about 24 ms slower.
`tests/test_hooks_import_cost.py` pins the deferral for the guard hooks', the
grilling hook's, the quick-implementation hook's and `orch.sh help`'s
early-return calls; the limit is a judgement call no test enforces.
