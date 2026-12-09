# CLI Conventions

`orch.sh`'s subcommand grammar: when a command acts on a thing, the thing comes
first. `orch.sh <noun> <verb> [args...]` - e.g. `orch.sh branch retire <old>
<new>`, `orch.sh review file <major|nit> <title>
--axis <spec|standards> --finding-file <f> --severity-reason <r>
--location <<file>:<line>> --why <reason>
[--spec-question <q>]`.

## Current nouns

| Noun      | Verbs                                              |
| --------- | --------------------------------------------------- |
| `base`    | `set`, `show`, `clear`                               |
| `parallel` | `show`                                             |
| `route`   | `show`                                               |
| `audit`   | `begin` (takes code, docs or tests), `report`, `file` (a title and flags for one finding, or --run with a run directory and numbers for a run's picks) |
| `autopilot` | `show`, `settings`, `active`, `rounds`, `budget`, `start`, `candidates`, `tick`, `watch`, `run`, `ask`, `answer`, `reenter`, `questions`, `reply`, `resume`, `sync`, `sync-finish`, `sync-dropped`, `sync-fail` |
| `agent`   | `set`, `show`, `clear`, `get`, `definition`, `sync`, `roles` |
| `repo`    | `show`                                               |
| `branch`  | `create`, `off`, `busy`, `base-sha`, `sync`, `retire` |
| `issue`   | `fetch`, `update`, `comment`, `comments`, `publish`, `triage`, `ready`, `next`, `labels`, `close` |
| `pr`      | `open`, `publish`, `release`, `comment`, `comments`, `fetch`, `read`, `update`, `draft`, `ready` |
| `review`  | `begin`, `path`, `file`, `known-items`, `standards`, `ready`, `ci`, `ci-log`, `rerun`, `terminal`, `resume`, `retire` |
| `review-pass` | `begin`, `known-items`                           |
| `spec`    | `fetch`, `update`, `comment`, `comments`, `pause`, `round`, `round-dir` |
| `spec-review` | `begin`, `check`, `apply`, `wait`, `prompt`      |
| `finding-triage` | `scan`, `apply`, `bundle`                     |
| `breakdown` | `publish`, `state`                              |
| `ticket`  | `publish`, `next`, `list`, `close`, `reset`, `parent`, `exists`, `retire`, `report`, `block`, `unblock`, `merge`, `reclaim` |
| `ticket-worktree` | `add`, `list`, `remove`                     |
| `side-checkout` | `add`, `list`, `remove`, `prune`, `issue`     |
| `verification` | `run`, `stop`                                 |
| `state`   | `get`, `set`                                         |
| `handoff` | `path`, `post`, `fetch`, `validate`, `section`       |
| `glossary` | `terms`, `show`, `match`                           |
| `phase`   | `advance`, `boundary`                                |

A compound noun such as `spec-review`, `review-pass` or `finding-triage` is
still one noun, and still follows `<noun> <verb>`: `orch.sh spec-review begin
<n>`.

This table is a map of the shape, not the source of truth for arguments or
behavior - run `orch.sh help` for the live list.

## Exceptions

Two kinds of command don't take this shape, deliberately (and `health` is an
alias of `doctor`: the same command, whose messages keep saying `doctor`,
but for the refusal without a usable python3, `orch.sh health needs python3
3.9 or newer ...`, which names `health`):

- **Bare global commands** with no noun to act on: `doctor`, `init`, `slug`,
  `status`, `archive`, `help`, `default-branch`. Each is already
  the whole idea; splitting it into a fake noun+verb pair would just add
  ceremony. `default-branch` takes one flag, `--sha`, which prints the
  default SHA instead of the branch's name.
- **`redo review` / `redo spec`**: verb-first on purpose. These act on the
  redo mechanism itself (step the flow back a phase), not on ops belonging to
  a `redo` noun the way `review`'s or `spec`'s subcommands act on ops
  belonging to those nouns.

## Going forward

A new subcommand that operates on an existing or new noun follows
`<noun> <verb> [args...]`. Reach for a flat, hyphenated verb only if it falls
into one of the two exceptions above - it's the shape the CLI used to use
across the board, and issue #60 retired it everywhere else.

A new noun is Python (ADR-0067): a module of the `orch` package,
`scripts/orch_py/orch/<noun>.py`, its file name the noun's with each `-` as
`_` (`finding_triage.py` for `finding-triage`), with its one
`OPS = "<verb>|..."` line, and its one `Noun` row in `orch/cli.py`'s `NOUNS`,
naming its module and stating its `sigpipe`, which is `True` for a new noun
(`Noun("orch.<module>", sigpipe=True)`); `orch.sh` hands every argument to the
package, so it needs no edit. Its tests are
pytest, in `scripts/orch_py/tests/`. A new verb on an existing noun goes in that
noun's Python module.

A new bare global command is a Python noun module, as `init`, `slug`,
`status`, `archive` and `help` are, with pytest tests in
`scripts/orch_py/tests/`, unless its job belongs to an existing concept, as
`default-branch` belongs to the base concept, when it goes in that concept's
module as its own `run_<name>` function (`run_default_branch`, in
`orch/base.py`), and its row names that function as its entry
(`Noun("orch.base", sigpipe=True, entry="run_default_branch")`).
