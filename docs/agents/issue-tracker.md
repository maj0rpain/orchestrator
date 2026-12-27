# Issue tracker: GitHub

Issues and specs for this repo live as GitHub issues. Use the `gh` CLI for all
operations.

## Conventions

Resolve the repo first, and pin every `gh` call to it, never to `gh`'s default
repo: `repo="$(bash "<orch.sh>" repo show --name)"`. When `repo show` fails,
stop: an empty pin would fall back to the default. Every recipe in this file
assumes `$repo` is set this way.

Every `gh` command but `gh api` takes the pin as `-R "$repo"`. `gh api` takes no
`-R`: pin it with `GH_REPO="$repo"`, which fills its `{owner}`/`{repo}`
placeholders, and `--hostname "$host"`, which `GH_REPO` does not set, where
`host` is the repo's host: `host="$(bash "<orch.sh>" repo show --host)"`, which
prints `github.com` for an `OWNER/REPO` repo, or your `GH_HOST` when you set
both it and an `OWNER/REPO` `GH_REPO`. When it fails, stop, as for `repo show
--name`. Every `gh api` recipe in this file assumes `$host` is set this way.

Every listing in this file made with `gh`'s own listing commands (`gh issue
list`, `gh pr list`) passes `--limit 1000`: `gh` answers 30 rows by default, cut
before a recipe filters the answer. A listing that answers 1000 rows has reached
the limit: before relying on it, say that the list may be incomplete, and narrow
it with `gh`'s own `--label`, `--state` or `--search` filters, which apply
before the cut. A `gh api` listing passes `--paginate` instead, which reads
every page.

- **Create an issue**: `gh issue create -R "$repo" --title "..." --body "..."`.
  Use a heredoc for multi-line bodies.
- **Read an issue**: `bash "<orch.sh>" issue fetch <number> <file>` writes its
  body as plain multi-line text, and `bash "<orch.sh>" issue
  comments <number> <file>` its comments, each into its own temporary file
  outside the repo (`mktemp`), read pinned to the repo `orch.sh` resolves. Open
  both files with the Read tool, never `cat`; an empty comments file means no
  comments from trusted authors, the spec review's changelogs aside
  (`--with-spec-review` keeps those changelogs). `issue fetch <number> <file>
  --json`, one JSON object `{number, title, body, labels: ["<name>", …],
  comments: [{author: "<login>", createdAt, body}, …]}`, is the machine form,
  for scripts: it puts the whole issue on one line, which `cat` overflows and
  Read cuts off, so agents never read it.
  For an audit-filed body (one `**Audited at:** <sha>` line and a
  `**Location:**` line), the plain form also prints one line after writing
  the file: `cited files changed since <sha>: none`, or the changed cited
  files joined by `, `, or `unknown (<reason>)` when the comparison cannot
  be made. `--json` prints no such line. With `--trusted` in place of `--json`,
  an issue that is not a trusted issue, or whose trust cannot be checked, is
  refused with nothing written.
- **Read an issue's labels**: `bash "<orch.sh>" issue labels <number>...`
  prints one line per issue, in the order named: its number, `open` or
  `closed`, then its labels joined by `, `. It prints nothing when the read
  fails, and refuses a number that is no issue, a PR's included, also printing
  nothing.
- **List issues**: `gh issue list -R "$repo" --state open --limit 1000 --json
  number,title,body,labels,comments --jq '[.[] | {number, title, body, labels:
  [.labels[].name], comments: [.comments[].body]}]'` with appropriate `--label`
  and `--state` filters.
- **Comment on an issue**: `gh issue comment <number> -R "$repo" --body "..."`
- **Apply / remove labels**: `gh issue edit <number> -R "$repo" --add-label
  "..."` / `--remove-label "..."`
- **Close**: `gh issue close <number> -R "$repo" --comment "..."`

Do not infer the repo from `git remote -v` or leave it to `gh`: `orch.sh repo
show --name` is the one answer (see **Repo** in `GLOSSARY.md`).

The `mktemp` file that **Read an issue** and **Read a PR** write into is for the
file only: never `cd` into a `mktemp` path, since orch.sh resolves its checkout
from the cwd.

## Pull requests as a triage surface

**PRs as a request surface: no.** _(Set to `yes` if this repo treats external
PRs as feature requests; `/triage` reads this flag.)_

When set to `yes`, PRs run through the same labels and states as issues, using
these recipes:

- **Read a PR**: `gh pr view <number> -R "$repo" --json
  title,body,comments > <file>`, into a temporary file outside the repo
  (`mktemp`), then read that file, and `gh pr diff <number> -R "$repo"` for the
  diff.
- **List external PRs for triage**: every open PR whose author's role on the
  repo is not `OWNER`, `MEMBER` or `COLLABORATOR`, one JSON object per PR:

  ```bash
  GH_REPO="$repo" gh api --hostname "$host" --paginate \
    'repos/{owner}/{repo}/pulls?state=open&per_page=100' --jq '.[]
    | select(.author_association
      | IN("OWNER", "MEMBER", "COLLABORATOR") | not)
    | {number, title, body, labels: [.labels[].name], author: .user.login,
      authorAssociation: .author_association}'
  ```

  It lists no comments: read a PR's with **Read a PR** above.
- **Comment / label / close**: `gh pr comment -R "$repo"`, `gh pr edit -R
  "$repo" --add-label`/`--remove-label`, `gh pr close -R "$repo"`.

GitHub shares one number space across issues and PRs, so a bare `#42` may be
either: resolve with `gh pr view 42 -R "$repo"` and fall back to `gh issue view
42 -R "$repo"`.

## When a skill says "publish to the issue tracker"

Create a GitHub issue.

## When a skill says "fetch the relevant ticket"

Read it as **Read an issue** above says: `bash "<orch.sh>" issue
fetch <number> <file>` for its plain body and `bash "<orch.sh>" issue
comments <number> <file>` for its comments, each into its own `mktemp` file
outside the repo, both opened with the Read tool, never `cat`.

## Wayfinding operations

Used by `/wayfinder`. The **map** is a single issue with **child** issues as
tickets.

- **Map**: a single issue labelled `wayfinder:map`, holding the Notes /
  Decisions-so-far / Fog body. `gh issue create -R "$repo" --label
  wayfinder:map`.
- **Child ticket**: an issue linked to the map as a GitHub sub-issue (`gh api`
  on the sub-issues endpoint). Where sub-issues aren't enabled, add the child to
  a task list in the map body and put `Part of #<map>` at the top of the child
  body. Labels: `wayfinder:<type>` (`research`/`prototype`/`grilling`/`task`).
  Once claimed, the ticket is assigned to the driving dev.
- **Blocking**: GitHub's **native issue dependencies**, the canonical,
  UI-visible representation. Add an edge with `GH_REPO="$repo" gh api --hostname
  "$host" --method POST
  'repos/{owner}/{repo}/issues/<child>/dependencies/blocked_by' -F
  issue_id=<blocker-db-id>`, where `<blocker-db-id>` is the blocker's numeric
  **database id** (`GH_REPO="$repo" gh api --hostname "$host"
  'repos/{owner}/{repo}/issues/<n>' --jq .id`, _not_ the `#number` or
  `node_id`). GitHub reports `issue_dependencies_summary.blocked_by` (open
  blockers only, the live gate). Where dependencies aren't available, fall back
  to a `Blocked by: #<n>, #<n>` line at the top of the child body. A ticket is
  unblocked when every blocker is closed.
- **Frontier query**: list the map's open children (`gh issue list -R "$repo"
  --state open --limit 1000`, scoped to the map's sub-issues / task list), drop
  any with an open blocker (`issue_dependencies_summary.blocked_by > 0`, or an
  open issue in the `Blocked by` line) or an assignee; first in map order wins.
- **Claim**: `gh issue edit <n> -R "$repo" --add-assignee @me`, the session's
  first write.
- **Resolve**: `gh issue comment <n> -R "$repo" --body "<answer>"`, then `gh
  issue close <n> -R "$repo"`, then append a context pointer (gist + link) to
  the map's Decisions-so-far.
