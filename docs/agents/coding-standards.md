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

A test's verbatim copy of a shared or preamble test helper's whole body is now
enforced by the harness's helper body copies check; the rest of this rule stays
a judgement call.

## 2. Route every `orch: ` message through `die`, `die2` or `warn`

Never write a hand-rolled `printf 'orch: ...' >&2`. `die` and `die2` print the
message and exit; `warn` prints it and returns, for a non-fatal message.
The exceptions are the checks that run before `die` can be loaded, each
printing its own `orch: ` line: `orch.sh`'s `python3` check
(`orch_python_require`), since `orch.sh` sources
nothing, and `require_python` in the Python entry point
(`scripts/orch_py/orch/__main__.py`), which runs before `orch.common`'s `die`
is imported. The hooks are the other: `scripts/orch_py/hook.py` writes its
unknown-hook line by hand for the same reason, and each hook in
`scripts/orch_py/orch/hooks/` returns its stderr, `orch: ` lines included, in
its result for `hook.py` to write, never printing it. The autopilot
container's entry script, `scripts/orch_py/autopilot_container.py`, writes its
below-3.9 line by hand for the same reason, and so does
`scripts/autopilot-up.py`'s version check, before it imports `orch`.

A command that reserves exit 1 for a meaningful "no" exits 1 only for that "no"
and exits 2 on every other failure: each death that is not the "no" itself goes
through `die2`, or through a helper's `--exit 2`, while a helper misused by its
own caller may keep its option check's status 1. The gh guard's death for want
of a Repo exits 1 whatever the command reserved, so such a command that reaches
GitHub resolves the Repo itself before its first GitHub read
(`if not gh.pin(): die(REPO_REMEDY, 2)`). Likewise every noun, being Python
(ADR-0067), dies exit 1, whatever its verb reserved, when it finds no python3
or one below 3.9 (`orch_python_require` in `orch.sh`, `require_python` in the
Python entry point): the verb never started, so the death comes before any
"no" it could mean.

## 3. No variable named after a file-level helper

A variable - a function's local or a test section's top-level one - never takes
the name of a function defined at file level - for example `die`, `now`,
`warn` or tally's `bad`. The shadowing reads as a call where there is none.

## 4. One meaning per variable

A variable holds one meaning over its whole lifetime. When a function needs a
second value, give it a second name rather than reusing the first.

## 5. Read a process substitution to EOF

Never leave a `while read … done < <(…)` loop early with `return`, `break` or
`exit`: the producer may still be writing, and where `SIGPIPE` is ignored it
prints a write error on stderr. Load the output with `mapfile -t` first and loop
over the array, or iterate a variable's words directly when there is no producer
to run.

## 6. A per-item helper starts no external command for work bash can do

A helper called once per item (per file, per label, per issue, per worktree)
starts no external command for work bash can do itself, such as reading a small
file, taking a path's last component or testing membership in a list. Reach for
the primitives: `temp_file_make` for a private temp file, `file_read` to read a
file back exactly, `file_read_text` to read it as `$(cat)` gives it,
`${path##*/}` for a path's last component, `list_has` and
`word_listed` for membership in a newline or space-separated list,
`trim_split` to trim a text's surrounding whitespace, and `newlines_strip` to
drop trailing newlines.
