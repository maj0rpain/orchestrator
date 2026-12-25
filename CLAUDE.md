# orchestrator

A Claude Code plugin. See [CONTRIBUTING.md](CONTRIBUTING.md) for layout and
authoring reference.

Standards: `CONTRIBUTING.md#Develop`, `docs/agents/cli-conventions.md`,
`docs/agents/coding-standards.md`.

## Layout

`scripts/orch.sh` is a thin entry point: every noun is Python (ADR-0067), and
`orch.sh` keeps only its `python3` check before it hands
every argument to the standard-library package in `scripts/orch_py/orch/`, as
`python3 -m orch <noun> ...` would run it, through the entry script
`scripts/orch_py/orch_entry.py`. The package owns the noun list, each noun's
code in the module of the concept it serves, its pytest tests beside it in
`scripts/orch_py/tests/`. No script sources a bash module. The hooks are
Python too: each `hooks/hooks.json` line runs `scripts/orch_py/hook.py <hook>`,
the entry to
the `orch.hooks` package, and each line of the root `hooks.json`, read by
Antigravity CLI alone, runs it with `--host antigravity` (ADR-0072).
See CONTRIBUTING.md's Layout for the full map.
There is no top-level `tests/`, and `hooks/` holds only `hooks.json`.

## Agent skills

### Issue tracker

Issues and specs live as GitHub issues on `maj0rpain/orchestrator`, driven by
the `gh` CLI. See `docs/agents/issue-tracker.md`.

### Triage labels

The five canonical triage roles, each label string equal to its name.
See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: `GLOSSARY.md` and `docs/adr/` at the repo root.
See `docs/agents/domain.md`.

### CLI conventions

`orch.sh` subcommand grammar: noun before verb, e.g. `orch.sh branch
retire <old> <new>`. See `docs/agents/cli-conventions.md`.

### Coding standards

Judgement calls on reuse, `orch: ` messages, local names, variable meaning,
reading a process substitution to EOF, per-item helpers that start no
external command and deferred imports.
See `docs/agents/coding-standards.md`.

## Testing

The tests are pytest, in `scripts/orch_py/tests/`. While iterating, run them
from `scripts/orch_py/`: `python3 -m pytest` (`-k <name>` for one test, `-n
auto` for xdist), with the dev dependencies of
`scripts/orch_py/requirements-dev.txt` installed (the image's `/opt/orch-dev`
venv has them, and so does `/opt/orch-dev-3.9`, on Python 3.9, the minimum
version). They use `tmp_path`, `monkeypatch` and the in-process fakes
(`orch.gh_fake`'s `FakeGh` and `FakeStore`, on the fake store its module
docstring documents; `orch.git_fake`'s `FakeGit`; `orch.docker_fake`'s
`FakeDocker` and `DockerStore`), and the planted-command fixtures in
`tests/conftest.py`.
Run `scripts/test/all.sh` before each commit: it runs the docs linter, the
whole pytest suite, then, where the `/opt/orch-dev-3.9` venv is there, the suite
again on Python 3.9 (the part `pytest-3.9`), and prints one verdict line,
`all.sh: PASS` or `all.sh: FAIL (<part>, ...)`. CI runs it on every PR.
Full verification: scripts/test/all.sh
See CONTRIBUTING.md's Develop section.

## Versioning

Every PR to `main` adds one changelog fragment, `changelog.d/<issue>.md`, and
never bumps `version` in `.claude-plugin/plugin.json` or
`.antigravity-plugin/plugin.json` or adds a `## ` heading to `CHANGELOG.md` by
hand. The fragment's first line is exactly `bump: patch`,
`bump: minor` or `bump: major`, and the rest, after any blank lines, is its
CHANGELOG prose. The fragment is named for the PR's issue - in a flow or a quick
implementation, the spec issue, never a ticket - and is written once: by the one
ticket subagent when the breakdown collapsed onto the issue, else by the session
driving the flow or quick implementation after its last ticket lands; no other
ticket subagent writes or edits it. The one PR not held to one fragment is the
watcher's batch PR, from a branch of this repo named `orch-batch/...`: it adds
any number, none included, each held to the same rules. Use semver judgment:
patch for fixes/docs, minor for new features, major for breaking changes. On
merge, the version-bump Action runs `scripts/version-bump.py`, which bumps the
version and writes the CHANGELOG entry from the fragments. CI
(`scripts/test/docs_lint.py`) enforces the rule; a pure CI or repo-hygiene PR
carries the `no-version-bump` label and adds no fragment.
See CONTRIBUTING.md's Develop section.
