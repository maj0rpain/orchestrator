"""The git adapter: the one place the orch package runs `git`, and its fake.

Each operation is named for what its callers need, as the gh adapter's are
(ADR-0033), and each is named once here, with every caller it serves:

- origin_url: the repo pin (orch.repo), its one caller, which keeps the URL
  it read; doctor reads origin through the pin;
- toplevel, the checkout a directory is in: root resolution's
  outside-a-checkout remedy (orch.root), the hooks, the dev width hook, the
  checkout scan's kind (orch.checkout), side-checkout remove, the ticket
  worktree's facts, the verification noun's checkout_named and the triage
  labels of finding triage, the issue noun and audit's two readiness reads;
- toplevel_read, the checkout a directory is in with git's refusal kept:
  root resolution (orch.root), the lens bench (orch.lens_bench) and the
  width reader's per-file form without --root (orch.width);
- worktree_force_remove and worktree_prune: the lens bench
  (orch.lens_bench);
- changed_paths: an audit body's drift line;
- head_commit_read, whether HEAD names a commit with git's failure kept:
  an audit body's drift line and the autopilot container's finished-clone
  check (orch.autopilot_container);
- has_commit: an audit body's drift line, a side checkout's finished
  verdict (orch.side_checkout) and `review ci`'s no-CI-evidence check;
- resolve_commit: audit begin's HEAD commit, finding triage's scan, Lines
  fate, the default-branch noun's SHA, a side checkout's finished verdict,
  branch create's, off's and sync's base SHA, branch sync's merge and the
  lens bench;
- ancestry, whether a side checkout's branch's tip is covered by its merged
  PRs: a side checkout's finished verdict;
- fetch_pr_head: finding triage's scan;
- fetch_branch: finding triage's scan, branch create's and off's fork,
  branch sync's merge and side-checkout add;
- file_diff, file_commits, first_parent_file_commits,
  file_commits_oldest_first, newest_file_commit, newest_lines_commit and
  blame_last_seen: Lines fate;
- path_exists_at: Lines fate and the lens bench;
- merge_base: Lines fate, branch base-sha and the docs linter's changelog
  fragment rule;
- is_ancestor: Lines fate, branch sync and the ticket nouns' merged check
  (ticket-worktree remove, ticket close and ticket reclaim);
- origin_head_branch: the default-branch lookup (orch.base);
- is_branch_name: the default-branch lookup, the name check both base set
  forms make (orch.base's require_on_origin) and doctor's default-branch
  check;
- dirty_paths: the planning allowlist's flow-start scan and the discard
  sequence's check after its clean (orch.checkout);
- untracked_repositories: the flow-branch discard's refusal in an interactive
  flow's main checkout (orch.checkout);
- tree_state and text_hash: the verification noun;
- config_value: orch.git_helpers' config_value_or_die, which the
  verification noun's ceiling, the base setting, branch sync's upstream and
  the parallel and route nouns read;
- worktree_list: the checkout scan (orch.checkout), doctor, side-checkout add,
  the name choice for a picked-up issue's side checkout (orch.side_checkout),
  the ticket worktree's facts and the archive's ticket-worktree refusal
  (orch.archive);
- main_checkout: the checkout scan's main checkout, which the autopilot and
  side-checkout nouns read, side-checkout archive's and the gh adapter's
  rate-limit pause;
- current_branch: the bound-checkout handle's branch (orch.checkout's
  BoundCheckout), which every verb that reads a checkout's branch calls;
- absolute_git_dir: the checkout scan and side-checkout add;
- worktree_add_detached: side-checkout add and the lens bench;
- worktree_remove: side-checkout add's rollback and teardown, and the ticket
  worktree's teardown and add's rollback (orch.ticket_worktree);
- git_common_dir, the absolute common directory: the git exclude writer
  (orch.git_helpers), the clone's orchestrator directory (orch.liveness) and
  the edit guard;
- guard_probe and bare, whether a path is inside a git dir and whether the
  repo is bare: the edit guard (orch.hooks.guard);
- push: the gh adapter's claims and branch sync's finish;
- empty_commit, push_new_ref, fetch_prune and refs_contents: the gh
  adapter's claims;
- branch_exists: branch retire (orch.branch), create's restart, the fork's
  start (branch create and off), doctor's flow-branch check and the ticket
  worktree's facts;
- branch_rename and remote_delete: branch retire;
- origin_has_branch: branch retire, the fork's start, base set and doctor's
  base and upstream checks;
- push_set_upstream: branch retire and pr open's and pr publish's push;
- branch_upstream: doctor's flow-upstream read;
- checkout_new_branch, a new branch checked out with no tracking: branch
  off's and branch create's fork;
- checkout_existing_branch: create's restart;
- ref_exists: the fork's start, branch base-sha, branch sync and `review
  ci`'s push-time check;
- merge_no_edit, newest_merge_commit, its newest first-parent merge, and
  second_parent: branch sync;
- branch_create, worktree_add, rebase, unmerged_paths and merge_ff_only: the
  ticket nouns;
- branch_delete (-D): the ticket nouns and side-checkout prune;
- rebase_abort: the ticket nouns and the discard sequence (orch.checkout);
- merge_in_progress, merge_abort, reset_hard and clean: the discard
  sequence;
- status: the clean-tree check (orch.checkout's BoundCheckout.tree_status
  and require_clean), which the side-checkout verdict reads, the discard
  sequence's check after its clean, and autopilot-up (orch.autopilot_up);
- short_head: autopilot-up;
- config_regexp: the agent and autopilot nouns' scoped config and the
  branch records (orch.branch_record), through orch.git_helpers'
  config_scope_read_or_die - each taking its None for a config git cannot
  read;
- config_regexp_entries, every match in order and None for an unreadable
  config: the autopilot container's entrypoint;
- config_set: the agent noun, base set, the branch records and the
  autopilot container's entrypoint;
- config_unset: the agent noun, base set and clear, and the autopilot
  container's entrypoint;
- reflog_dates, a remote-tracking reflog with its unix dates: `review ci`'s
  push-time check;
- tree_names, a full-tree name listing under a path: `review ci`'s
  no-CI-evidence check and the docs linter's changelog fragment rule;
- show: the docs linter's changelog fragment rule and the lens bench;
- local_env_vars and tracked_paths: the docs linter (orch.docs_lint);
- name_status: the docs linter's changelog fragment rule;
- init_with_origin: the gh fake's clone;
- dirty_file_hashes, a checkout's dirty files of the given suffixes with their
  content hashes: the dev width hook (orch.width_hook).

A hook's adapter runs git in the environment the hook was handed, never
os.environ (orch.hooks).
An operation runs where its adapter is bound, and `at(path)` binds it: the
adapter in the same environment at <path>, as `git -C <path>` run from its
own directory, a top-level operation at the bound checkout's top level.
`at_top(path)` is the bind for a directory the caller has just read as a top
level: `at`'s adapter, knowing that top level, so it never looks it up,
tree_state's own read aside.
`directory()`, on Git, FakeGit and the fake's view alike, answers an
adapter's directory by name, normalised textually, which across a `..` after
a symlink can differ from the one git runs in, and starts no git: the
bound-checkout handle (orch.checkout's BoundCheckout) resolves its path
through it. A
bound directory git cannot change to answers as `git -C` does, status 128
and git's `cannot change to` line, never an exception. No operation names
a location: path_exists_at's `at` names a revision.
There is no generic run: each later noun adds the operations it needs, each
with a test run against a real repository and against FakeGit, asserting the
same answers. An operation that takes no path and lists none runs in the
adapter's own directory, text_hash aside; one whose paths must read the same
from any directory of the checkout runs at its top level, unless its git
command reads or lists them from there itself, as changed_paths' and
tree_names' do: those run in the adapter's own directory. The scan's, Lines
fate's and the lookup's reads answer their "could not" value, never raising,
on a git failure. The one rule: every command - an operation run only for its
effect - answers Optional[GitFailure], None when it is done, else git's status
and stderr. A read answers its value; on a git failure, its "could not"
value, or git's own failure where the read hands it on: toplevel_read,
show, status, tree_state and head_commit_read answer a GitFailure with git's
status and stderr, and dirty_paths git's reason (git_reason). config_value
tells a config git cannot read, a GitFailure, from an unset key, None, so no
caller takes one for the other; orch.git_helpers' config_value_or_die dies on
the failure.
Each operation's COULD_NOT entry holds its "could not" value, what FakeGit
answers for a call nothing was seeded for: a command's "could not" value is
GitFailure(1, ""), a read's is the value its entry holds. Two reads fall back
first: config_value to the fake's stored config, toplevel_read to the fake's
or the view's toplevel, each answering its entry only when that has none.
"""
from __future__ import annotations

import os
import sys
from collections import namedtuple

from orch.common import ORCH_DIR_NAME, lines_of, stderr_write, trim

TYPE_CHECKING = False
if TYPE_CHECKING:
    import subprocess
    from typing import (Any, Dict, Iterable, Iterator, List, Mapping, Optional,
                        Sequence, Set, Tuple, Union)


Worktree = namedtuple("Worktree", ("path", "branch"))
Worktree.__doc__ = (
    """One entry of `git worktree list`: its path, and git's own record of
    the branch checked out there, None on a detached HEAD."""
)

GitFailure = namedtuple("GitFailure", ("code", "stderr"))
GitFailure.__doc__ = (
    """A `git` run that failed: its exit status, and what it printed on
    stderr, for a caller that hands both on as bash's `set -e` did."""
)


def git_failed(failure: Optional[GitFailure]) -> bool:
    """Hands a failed git run's stderr on: whether the run failed."""
    if failure is None:
        return False
    stderr_write(failure.stderr)
    return True


def exit_on_failure(failure: Optional[GitFailure]) -> None:
    """Ends the run with git's status, its stderr printed, when <failure> is
    a failure, as a failed command under bash's `set -e` does."""
    if git_failed(failure):
        sys.exit(failure.code)


FileDiff = namedtuple("FileDiff", ("differs", "text"))
FileDiff.__doc__ = (
    """One file's zero-context diff between two revisions: whether the file
    differs, and the diff's text, empty when it does not."""
)


# The reason a failure gives when git printed none to give.
NO_GIT_REASON = "git gave no reason"

# Each seeded operation's "could not" value: what FakeGit answers for a call
# nothing was seeded for, save config_value and toplevel_read, which answer
# theirs only when the fake's stored config, or its toplevel, has none. A
# read's is what it answers on a git failure, save the reads that hand git's
# own failure on - toplevel_read, show, status and tree_state, whose real
# failure carries git's status and stderr,
# dirty_paths, whose carries git's reason (git_reason),
# and config_value, whose real failure carries git's status and stderr and
# whose None is the unset-key answer, never its failure answer. A
# command's is GitFailure(1, ""), a failure with no stderr, since a real
# command's failure carries git's own status and stderr.
COULD_NOT: Dict[str, Any] = {
    "resolve_commit": None,
    "ref_exists": False,
    "reflog_dates": None,
    "tree_names": None,
    "fetch_pr_head": GitFailure(1, ""),
    "fetch_branch": GitFailure(1, ""),
    "path_exists_at": False,
    "file_diff": None,
    "merge_base": None,
    "name_status": None,
    "local_env_vars": None,
    "tracked_paths": None,
    "is_ancestor": False,
    "ancestry": None,
    "file_commits": None,
    "first_parent_file_commits": None,
    "file_commits_oldest_first": None,
    "newest_file_commit": None,
    "newest_lines_commit": None,
    "blame_last_seen": None,
    "origin_head_branch": None,
    "is_branch_name": False,
    "tree_state": GitFailure(1, ""),
    "text_hash": None,
    "config_value": None,
    "main_checkout": None,
    "worktree_list": None,
    "absolute_git_dir": None,
    "guard_probe": (False, None),
    "bare": None,
    "git_common_dir": None,
    "current_branch": None,
    "push": GitFailure(1, ""),
    "empty_commit": None,
    "push_new_ref": GitFailure(1, ""),
    "fetch_prune": GitFailure(1, ""),
    "refs_contents": None,
    "origin_has_branch": None,
    "push_set_upstream": GitFailure(1, ""),
    "remote_delete": GitFailure(1, ""),
    "worktree_remove": GitFailure(1, ""),
    "worktree_add_detached": GitFailure(1, ""),
    "toplevel_read": GitFailure(1, ""),
    "show": GitFailure(1, ""),
    "worktree_force_remove": GitFailure(1, ""),
    "worktree_prune": GitFailure(1, ""),
    "dirty_paths": NO_GIT_REASON,
    "untracked_repositories": None,
    "worktree_add": GitFailure(1, ""),
    "init_with_origin": GitFailure(1, ""),
    "rebase": GitFailure(1, ""),
    "rebase_abort": GitFailure(1, ""),
    "unmerged_paths": [],
    "merge_ff_only": GitFailure(1, ""),
    "merge_no_edit": GitFailure(1, ""),
    "newest_merge_commit": None,
    "second_parent": None,
    "status": GitFailure(1, ""),
    "dirty_file_hashes": None,
    "short_head": None,
    "merge_in_progress": False,
    "merge_abort": GitFailure(1, ""),
    "reset_hard": GitFailure(1, ""),
    "clean": GitFailure(1, ""),
}

def git_push_reason(stderr: str) -> str:
    """The reason a git push's <stderr> gives - bash git_push_reason: its
    ` ! ` ref lines, trimmed and joined by "; ", since they carry a
    rejection's cause; else its first fatal: line, an auth or network
    failure's; else its first non-empty line; else `NO_GIT_REASON`.
    git's first line is often just "To <url>", so it comes last."""
    bangs: List[str] = []
    fatal = first = ""
    for line in stderr.split("\n"):
        trimmed = trim(line)
        if line.startswith(" ! "):
            bangs.append(trimmed)
        elif line.startswith("fatal:") and not fatal:
            fatal = line
        if not first:
            first = trimmed
    return "; ".join(bangs) or fatal or first or NO_GIT_REASON


def git_reason(stderr: str) -> str:
    """The reason a failed git run's <stderr> gives, on one line: its first
    non-empty line, trimmed - for a git that cannot start, the adapter's
    `git could not be started (<reason>)` line; else `NO_GIT_REASON`."""
    for line in stderr.split("\n"):
        reason = trim(line)
        if reason:
            return reason
    return NO_GIT_REASON


# Lowercase hex characters for SHA-1 matching without importing `re`.
_HEX_LOWER = frozenset("0123456789abcdef")


def _is_full_sha(text: str) -> bool:
    """Whether <text> is a 40-character lowercase hex SHA-1 name."""
    return len(text) == 40 and all(ch in _HEX_LOWER for ch in text)


_CONFIG_SCOPES = ("local", "global")
# The order `git config --get` reads the scopes' files in, so the first it
# cannot read is the one its refusal names.
_CONFIG_READ_ORDER = ("global", "local")
# `git config --unset-all`'s exit status when the key was not set.
_CONFIG_KEY_NOT_SET = 5
# `git config --get`'s exit status when the key is not set, and
# `--get-regexp`'s when no key matches.
_CONFIG_GET_UNSET = 1
# `rev-parse --verify -q`'s exit status when the name it is given names no
# object of the type it asks for, as HEAD on an unborn branch.
_VERIFY_NAMES_NONE = 1
# `git -C <path>`'s exit status when it cannot change to <path>.
_CANNOT_CHANGE_DIRECTORY = 128
# The status a `git` that cannot start answers: the shell's "command not
# found", as the docker adapter's run answers for a docker that cannot start.
CANNOT_START = 127
# What the stderr line a `git` that cannot start answers holds before and
# after the operating system's reason.
_COULD_NOT_START_OPENING = "git could not be started ("
_COULD_NOT_START_CLOSING = ")"


def could_not_start(reason: str) -> str:
    """The stderr line, its newline aside, a `git` that cannot start answers:
    `git could not be started (<reason>)`, <reason> the operating system's."""
    return _COULD_NOT_START_OPENING + reason + _COULD_NOT_START_CLOSING


def could_not_start_reason(line: str) -> Optional[str]:
    """The operating system's reason in <line> when it is the line
    could_not_start writes; None when it is any other line."""
    if line.startswith(_COULD_NOT_START_OPENING) and line.endswith(_COULD_NOT_START_CLOSING):
        return line[len(_COULD_NOT_START_OPENING):-len(_COULD_NOT_START_CLOSING)]
    return None


def cannot_start_refusal(failure: GitFailure) -> str:
    """The refusal for a `git` that cannot start, from its status-127
    <failure>: `git could not be started (<reason>) - install git and put it
    on PATH`, with no prefix and no newline, the line every caller of the
    root read refuses with."""
    return could_not_start(_start_reason(failure.stderr)) + " - install git and put it on PATH"


def _start_reason(stderr: str) -> str:
    """Why git could not start, from a status-127 run's <stderr>: the reason
    in the adapter's could-not-start line; else its first non-empty line,
    stripped, as a shim that started and exited 127 wrote it; else its
    status."""
    lines = [line.strip() for line in stderr.splitlines() if line.strip()]
    if not lines:
        return "exit status %d" % CANNOT_START
    reason = could_not_start_reason(lines[0])
    return lines[0] if reason is None else reason


def _check_config_scope(scope: str) -> None:
    if scope not in _CONFIG_SCOPES:
        raise ValueError("git config scope must be 'local' or 'global', got %r" % scope)


def _run_failure(run: "subprocess.CompletedProcess[bytes]") -> Optional[GitFailure]:
    """A finished `git` <run>'s failure: None when it succeeded, else its
    status and stderr."""
    if run.returncode == 0:
        return None
    return GitFailure(run.returncode, run.stderr.decode("utf-8", "surrogateescape"))


def _absolute(path: str) -> str:
    """<path> as an absolute, normalised directory: joined onto the
    process's current directory, where git resolves it, when relative, and
    normalised whether or not it is absolute - its . and .. parts removed by
    name, following no symlink, and any trailing slash dropped, so a path
    given as . names its directory by name."""
    return os.path.normpath(os.path.join(os.getcwd(), path))


def _bound_path(base: Optional[str], path: str) -> Optional[str]:
    """The directory `git -C <path>` run from <base> changes to: <base> for
    an empty <path>, <path> joined onto <base> otherwise, <path> itself when
    <base> is None (the process's directory, where git resolves it)."""
    if not path:
        return base
    return path if base is None else os.path.join(base, path)


def _status_records(stdout: bytes) -> Iterator[Tuple[str, Optional[str]]]:
    """Each entry of `status --porcelain -z` output as (path, source): the
    source of a rename or copy, the record after its entry, else None."""
    records = stdout.decode("utf-8", "surrogateescape").split("\0")[:-1]
    i = 0
    while i < len(records):
        rec = records[i]
        moved = "R" in rec[:2] or "C" in rec[:2]
        source = records[i + 1] if moved and i + 1 < len(records) else None
        yield rec[3:], source
        i += 2 if moved else 1


def _stdin_paths(paths: Sequence[str]) -> bytes:
    """<paths> as a `git hash-object --stdin-paths` run reads them: each on
    its own line, C-quoted (backslash, double quote and newline escaped),
    since git unquotes a C-quoted line and reads an unquoted line's trailing
    CR as its line ending."""
    quoted = (p.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
              for p in paths)
    return "".join('"%s"\n' % p for p in quoted).encode("utf-8", "surrogateescape")


# A scope's config entries as FakeGit takes them: a mapping of key to value,
# or (key, value) pairs in file order, duplicates kept.
if TYPE_CHECKING:
    ConfigEntries = Union[Dict[str, Optional[str]], Sequence[Tuple[str, Optional[str]]]]
else:
    ConfigEntries = object


def _config_entries(entries: Optional[ConfigEntries]) -> List[Tuple[str, Optional[str]]]:
    if entries is None:
        return []
    if isinstance(entries, dict):
        return list(entries.items())
    return list(entries)


class Git:
    """The real operations, each a `git` run in <cwd> (the current directory
    when None) and in the environment <env> (this process's when None)."""

    def __init__(self, cwd: Optional[str] = None,
                 env: Optional[Mapping[str, str]] = None) -> None:
        self.cwd = cwd
        self.env = None if env is None else dict(env)
        self._top_level: Optional[str] = None
        self._top_dir: Optional[str] = None

    def at(self, path: str) -> Git:
        """This adapter bound to <path>: a new one in the same environment,
        running every operation there, as `git -C <path>` run from this
        adapter's directory does - a relative <path> joined onto it, an
        empty one binding nothing."""
        return Git(cwd=_bound_path(self.cwd, path), env=self.env)

    def at_top(self, path: str) -> Git:
        """The adapter at(<path>) answers, its bound directory known as its
        checkout's top level, so no top-level operation looks it up, save
        tree_state, which always reads its own. Checks nothing: the caller has
        just read <path> as a top level. An empty <path> on an unbound adapter
        binds no directory, so none is known."""
        bound = self.at(path)
        bound._top_level = bound._top_dir = bound.cwd
        return bound

    def directory(self) -> str:
        """The bound directory by name, absolute and normalised textually as
        _absolute does it: joined onto the process's current directory when
        relative and normalised whether or not it is absolute, or the
        process's current directory when unbound. Git itself changes into
        the bound path as the operating system resolves it, so across a ..
        after a symlink the two can differ. Starts no git."""
        return os.getcwd() if self.cwd is None else _absolute(self.cwd)

    def _run(
        self, args: List[str], cwd: Optional[str] = None, data: Optional[bytes] = None
    ) -> "subprocess.CompletedProcess[bytes]":
        """A `git` run, reading <data> on stdin, or nothing when None. In a
        directory it cannot change to - missing, not a directory, or not
        enterable - the failed run `git -C` answers there: status 128 and
        git's `cannot change to` line. A `git` that cannot start answers a
        failed run too, never an exception: status 127, empty stdout and the
        stderr `git could not be started (<reason>)`."""
        import subprocess

        source = {"stdin": subprocess.DEVNULL} if data is None else {"input": data}
        where = self.cwd if cwd is None else cwd
        try:
            return subprocess.run(
                ["git", *args],
                cwd=where,
                env=self.env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                **source,
            )
        except OSError as error:
            # The directory's refusal is git's own answer; any other error
            # names the git that could not start.
            if where is not None and error.filename == where:
                status = _CANNOT_CHANGE_DIRECTORY
                stderr = "fatal: cannot change to '%s': %s\n" % (where, error.strerror)
            else:
                status = CANNOT_START
                stderr = could_not_start(error.strerror or str(error)) + "\n"
            return subprocess.CompletedProcess(
                ["git", *args], status, b"", stderr.encode("utf-8", "surrogateescape"))

    def _output(self, args: List[str]) -> Optional[str]:
        """The one line a `git` run prints, its newline stripped; None when
        the run fails."""
        run = self._run(args)
        if run.returncode != 0:
            return None
        return run.stdout.decode("utf-8", "surrogateescape").rstrip("\n")

    def _line(self, args: List[str]) -> Optional[str]:
        """The one line a `git` run prints, stripped; None when it fails or
        prints nothing."""
        output = self._output(args)
        return (output.strip() or None) if output is not None else None

    def _top(self) -> Optional[str]:
        """The top level of the checkout the adapter runs in: None outside a
        checkout. It is kept while that directory stays the same, which for an
        adapter given a cwd is always; one with none follows the process's
        directory, reading it again after a change of directory."""
        here = self.cwd
        if here is None:
            try:
                here = os.getcwd()
            except FileNotFoundError:
                # A deleted directory is in no checkout: answer as outside one,
                # so the run there fails as git does and the caller reads None.
                return None
        if self._top_level is None or self._top_dir != here:
            self._top_level, self._top_dir = self.toplevel(), here
        return self._top_level

    def _run_at_top(self, args: List[str]) -> "subprocess.CompletedProcess[bytes]":
        """A `git` run at the checkout's top level, as bash's `git -C "$ROOT"`,
        so a root-relative path reads the same from any directory of it;
        outside a checkout, where it runs, for git to fail as it does."""
        return self._run(args, cwd=self._top())

    def _text_at_top(self, args: List[str]) -> Optional[str]:
        """What a `git` run at the top level prints; None when it fails."""
        run = self._run_at_top(args)
        if run.returncode != 0:
            return None
        return run.stdout.decode("utf-8", "surrogateescape")

    def _file_log(self, flags: List[str], ref: str, since: str, path: str) -> Optional[List[str]]:
        """The full SHAs a `log --no-show-signature --no-follow <flags>` of
        the commits of <ref> since <since> touching <path> lists, in its
        order, each line taken as it is, unfiltered as the bash scan took
        them: no signature lines and no commit of an earlier name, whatever
        the user's `log.showSignature` and `log.follow`. None when it cannot
        run, never the empty list of a log that found no commit."""
        text = self._text_at_top(
            ["log", "--no-show-signature", "--no-follow", *flags, "--format=%H", ref,
             "^" + since, "--", ":(top,literal)" + path]
        )
        if text is None:
            return None
        return text.split()

    def local_env_vars(self) -> Optional[List[str]]:
        """The variables `rev-parse --local-env-vars` lists, git's own list of
        its repo-local ones (GIT_DIR, GIT_INDEX_FILE, ...); None when it
        fails or lists none."""
        names = (self._output(["rev-parse", "--local-env-vars"]) or "").split()
        return names or None

    def tracked_paths(self, pathspecs: Sequence[str]) -> Optional[List[str]]:
        """The tracked files `ls-files -- <pathspecs>` lists in this
        adapter's own directory, as `git -C <dir> ls-files` does: in git's
        index order, each relative to that directory, every file when
        <pathspecs> is empty; None when it fails, as outside a repository."""
        run = self._run(["ls-files", "-z", "--", *pathspecs])
        if run.returncode != 0:
            return None
        return [name for name in run.stdout.decode("utf-8", "surrogateescape").split("\0") if name]

    def origin_url(self) -> Optional[str]:
        """The `origin` remote's URL; None when the repository has no origin,
        or there is no repository - any failure of the read."""
        return self._output(["remote", "get-url", "origin"])

    def toplevel(self) -> Optional[str]:
        """The checkout's root, as `git rev-parse --show-toplevel` reads it;
        None outside a repository, or where the bound directory does not
        exist."""
        return self._output(["rev-parse", "--show-toplevel"])

    def changed_paths(self, base: str, paths: Sequence[str]) -> Optional[Set[str]]:
        """Which of <paths> differ between commit <base>'s tree and HEAD's:
        one diff for all of them, each a literal path from the top level
        whatever the directory or the user's diff config, renames not
        detected. None when the comparison cannot be made."""
        run = self._run(
            ["diff", "--name-only", "-z", "--no-renames", "--no-ext-diff", "--no-relative",
             base, "HEAD", "--", *(":(top,literal)" + path for path in paths)]
        )
        if run.returncode != 0:
            return None
        names = run.stdout.decode("utf-8", "surrogateescape").split("\0")
        return {name for name in names if name}

    def head_commit_read(self) -> Union[bool, GitFailure]:
        """Whether HEAD names a commit, with git's failure kept: True for a
        commit; False where `rev-parse --verify -q` answers that it names
        none, as on an unborn branch; else git's status and stderr - a git
        that cannot start, or one that cannot read the repository."""
        run = self._run(["rev-parse", "--verify", "-q", "HEAD^{commit}"])
        if run.returncode == _VERIFY_NAMES_NONE:
            return False
        failure = _run_failure(run)
        return True if failure is None else failure

    def has_commit(self, sha: str) -> bool:
        """Whether the clone holds commit <sha>."""
        return self._run(["cat-file", "-e", sha + "^{commit}"]).returncode == 0

    # review ci's push-time and no-CI-evidence reads, each a "could not" value
    # on a git failure.

    def ref_exists(self, ref: str) -> bool:
        """Whether the full ref <ref> names an object: `rev-parse -q
        --verify`."""
        return self._run(["rev-parse", "-q", "--verify", ref]).returncode == 0

    def reflog_dates(self, ref: str) -> Optional[List[Tuple[str, int]]]:
        """Each entry of <ref>'s reflog, newest first: the SHA it set the ref
        to and the unix second it did; None when the reflog cannot be read -
        a ref with none included."""
        run = self._run(["reflog", "show", "--date=unix", "--format=%H %gd", ref, "--"])
        if run.returncode != 0:
            return None
        entries = []
        for line in run.stdout.decode("utf-8", "surrogateescape").splitlines():
            sha, _, selector = line.partition(" ")
            date = selector.rpartition("@{")[2][:-1] if selector.endswith("}") else ""
            if date.isdigit():
                entries.append((sha, int(date)))
        return entries

    def tree_names(self, rev: str, path: str) -> Optional[List[str]]:
        """The names `ls-tree --full-tree --name-only <rev> -- <path>` lists -
        <path> read from the top level whatever the directory, so a directory
        given with its slash lists its entries, a sub-tree by its own name -
        each as it is, never quoted; None when <rev> names no tree the clone
        holds."""
        run = self._run(["ls-tree", "-z", "--full-tree", "--name-only", rev, "--", path])
        if run.returncode != 0:
            return None
        return [name for name in run.stdout.decode("utf-8", "surrogateescape").split("\0") if name]

    # The scan's, Lines fate's and the default-branch lookup's operations, one
    # that takes a path run at the top level and any other in the adapter's own
    # directory: on a git failure a read answers its "could not" value, a fetch
    # git's status and stderr.

    def resolve_commit(self, rev: str) -> Optional[str]:
        """The full SHA of the commit <rev> names; None when it names none
        the clone holds."""
        return self._line(["rev-parse", "--verify", "-q", rev + "^{commit}"])

    def fetch_pr_head(self, pr: str) -> Optional[GitFailure]:
        """Fetches pull request <pr>'s head from origin, `refs/pull/<pr>/head`,
        so a squash-merged PR's head commit is in the clone: None when it
        did, else git's status and stderr."""
        return self._failure(["fetch", "-q", "origin", "refs/pull/%s/head" % pr])

    def fetch_branch(self, branch: str) -> Optional[GitFailure]:
        """Fetches origin's <branch> into its remote ref,
        `refs/remotes/origin/<branch>`, forced: None when it did, else
        git's status and stderr."""
        refspec = "+refs/heads/%s:refs/remotes/origin/%s" % (branch, branch)
        return self._failure(["fetch", "-q", "origin", refspec])

    def path_exists_at(self, ref: str, path: str) -> bool:
        """Whether <ref>'s tree holds <path>, from the top level; False too
        when <ref> names nothing."""
        return self._run_at_top(["cat-file", "-e", "%s:%s" % (ref, path)]).returncode == 0

    def file_diff(self, old: str, new: str, path: str) -> Optional[FileDiff]:
        """The zero-context diff of the one file <path>, from the top level,
        between revisions <old> and <new>: no hunks fused
        (`--inter-hunk-context=0`), no external tool, and the file's own
        lines, never a textconv driver's (`--no-textconv`); None when the
        diff cannot be made."""
        run = self._run_at_top(
            ["diff", "--exit-code", "-U0", "--inter-hunk-context=0", "--no-ext-diff",
             "--no-textconv", "--no-color", old, new, "--", ":(top,literal)" + path]
        )
        if run.returncode not in (0, 1):
            return None
        return FileDiff(run.returncode == 1, run.stdout.decode("utf-8", "surrogateescape"))

    def merge_base(self, one: str, other: str) -> Optional[str]:
        """The best common ancestor of commits <one> and <other>; None when
        they have none, or either names no commit."""
        return self._line(["merge-base", one, other])

    def name_status(self, old: str, new: str, path: str) -> Optional[List[Tuple[str, str]]]:
        """Each change `diff --no-renames --name-status <old> <new> -- <path>`
        lists, from the top level, as (status, path), the path as git prints
        it; None when the diff cannot be made."""
        text = self._text_at_top(["diff", "--no-renames", "--name-status", old, new, "--", path])
        if text is None:
            return None
        return [(status, changed) for status, _, changed in
                (line.partition("\t") for line in lines_of(text))]

    def is_ancestor(self, commit: str, of: str) -> bool:
        """Whether <commit> is <of> or one of its ancestors: ancestry's
        answer, False too where git cannot judge - either names no
        commit."""
        return self.ancestry(commit, of) is True

    def ancestry(self, commit: str, of: str) -> Optional[bool]:
        """Whether <commit> is <of> or one of its ancestors; None where git
        cannot judge - either names no commit - never read as a no."""
        code = self._run(["merge-base", "--is-ancestor", commit, of]).returncode
        return {0: True, 1: False}.get(code)

    def file_commits(self, ref: str, since: str, path: str) -> Optional[List[str]]:
        """The commits of <ref> not in <since> that touch <path>, newest
        first: `log --no-show-signature --no-follow <ref> ^<since> --
        <path>`."""
        return self._file_log([], ref, since, path)

    def first_parent_file_commits(self, ref: str, since: str, path: str) -> Optional[List[str]]:
        """The same, along <ref>'s first-parent line alone, a merge counted
        by what it brought its first parent: `log --no-show-signature
        --no-follow --first-parent <ref> ^<since> -- <path>`."""
        return self._file_log(["--first-parent"], ref, since, path)

    def file_commits_oldest_first(self, ref: str, since: str, path: str) -> Optional[List[str]]:
        """The commits file_commits lists, oldest first: `log
        --no-show-signature --no-follow --reverse <ref> ^<since> --
        <path>`."""
        return self._file_log(["--reverse"], ref, since, path)

    def newest_file_commit(self, ref: str, since: str, path: str) -> Optional[str]:
        """The newest of the commits file_commits lists, `log
        --no-show-signature --no-follow -1 <ref> ^<since> -- <path>`; None
        when there is none, or when the log cannot run."""
        newest = self._file_log(["-1"], ref, since, path)
        return newest[0] if newest else None

    def newest_lines_commit(
        self, ref: str, since: str, path: str, ranges: Sequence[Tuple[int, int]]
    ) -> Optional[List[str]]:
        """The newest commit of <ref> not in <since> to touch any of the
        <ranges>, (start, end) line ranges of <path> at <ref>, alone in its
        list: `log --no-show-signature -1 -L <start>,<end>:<path>...`, so no
        signature line comes first whatever the user's `log.showSignature`.
        Empty when none did, or its first line is no full SHA-1 name; None
        when the log cannot run, as for a range past the file's end."""
        follow = [arg for start, end in ranges for arg in ("-L", "%d,%d:%s" % (start, end, path))]
        text = self._text_at_top(
            ["log", "--no-show-signature", "-1", "--format=%H", *follow, ref, "^" + since]
        )
        if text is None:
            return None
        first = text.split("\n", 1)[0]
        return [first] if _is_full_sha(first) else []

    def blame_last_seen(
        self, old: str, ref: str, path: str, start: int, end: int
    ) -> Optional[List[str]]:
        """The commits a reverse blame of lines <start>-<end> of <path> at
        <old> names, from <old> to <ref>: each line's last commit to hold it,
        <ref>'s own for a line it still holds, read from the headers naming
        a full SHA-1. Sorted, each once; None when the blame cannot run."""
        text = self._text_at_top(
            ["blame", "--reverse", "--porcelain", "-L", "%d,%d" % (start, end),
             "%s..%s" % (old, ref), "--", path]
        )
        if text is None:
            return None
        return sorted({
            line[:40] for line in text.splitlines()
            if len(line) > 41 and line[40] == " " and "0" <= line[41] <= "9"
            and _is_full_sha(line[:40])
        })

    def origin_head_branch(self) -> Optional[str]:
        """The branch origin/HEAD points at, read in full and its
        `refs/remotes/origin/` taken off - never --short, which a local
        branch named origin/<b> makes remotes/origin/<b>; None when
        origin/HEAD is not set. Unchecked: the caller checks it is a branch
        name."""
        ref = self._line(["symbolic-ref", "--quiet", "refs/remotes/origin/HEAD"])
        if ref is None:
            return None
        prefix = "refs/remotes/origin/"
        return ref[len(prefix):] if ref.startswith(prefix) else ref

    def is_branch_name(self, name: str) -> bool:
        """Whether <name> is a valid branch name, as `check-ref-format
        --branch` takes it: False for an empty one."""
        return self._run(["check-ref-format", "--branch", name]).returncode == 0

    # The operation of the planning allowlist's dirty-path scan and of the
    # discard sequence's check after its clean (orch.checkout).

    def dirty_paths(self) -> Union[List[str], str]:
        """Every path with tracked changes, staged or not, or an untracked
        file, in the checkout, relative to its top level, in `git status
        --porcelain=v1 -z -uall`'s order: each untracked file named on its
        own, and both sides of a rename or copy, since the source is gone
        from where it was. When status cannot run, git's reason, as
        git_reason words it, instead: a str, never a list, so it cannot read
        as a clean tree."""
        run = self._run(["status", "--porcelain=v1", "-z", "-uall"])
        if run.returncode != 0:
            return git_reason(run.stderr.decode("utf-8", "surrogateescape"))
        paths: List[str] = []
        for dirty_path, source in _status_records(run.stdout):
            paths.append(dirty_path)
            if source is not None:
                paths.append(source)
        return paths

    # The flow-branch discard's refusal's operation (orch.checkout).

    def untracked_repositories(self) -> Optional[List[str]]:
        """The untracked folders of the checkout, at any depth, that hold
        their own git repository and that git does not ignore, relative to
        its top level, in git's order, each named with its trailing `/`: what
        a plain clean leaves. Without --directory every other untracked path
        `ls-files --others` lists is a file, so the `/` alone marks one. None
        when git cannot list them."""
        listed = self._text_at_top(["ls-files", "--others", "--exclude-standard", "-z"])
        if listed is None:
            return None
        return [name for name in listed.split("\0") if name.endswith("/")]

    # The verification noun's operations: tree_state and text_hash run at the
    # top level, config_value in the adapter's own directory. On a git failure
    # tree_state and config_value answer git's status and stderr, text_hash
    # None.

    def tree_state(self) -> Union[str, GitFailure]:
        """The working-tree state, as the bash verification noun hashed it, so
        a record a bash runner left still matches: the object name of a text
        holding what `rev-parse HEAD` prints, `none` after it when it fails, the
        tracked files' changes against HEAD, staged or not - against the index
        only when `rev-parse HEAD` prints HEAD, no commit's name (an unborn
        branch, or one whose ref file is corrupt or unreadable, taken for
        unborn: it fails there, or exits 0 when the top level holds a file
        named HEAD), never in place of a diff against HEAD that failed -
        as git's own binary diff of the files' bytes, never an external tool's
        or a textconv driver's output (`--no-ext-diff --no-textconv`), and a
        line per untracked file git does not ignore, by its object name, empty
        for one git cannot hash, .orchestrator left out.
        Ignored files never count. A tree git cannot read is never hashed: the
        answer is the status and stderr of the git run that failed - the diff,
        the untracked files' listing or the text's own hash, which fails too
        when it prints nothing - and outside a checkout those of the top
        level's read, with no diff run."""
        top = self.toplevel_read()
        if isinstance(top, GitFailure):
            return top
        named_head = self._run_at_top(["rev-parse", "HEAD"])
        head = named_head.stdout + (b"" if named_head.returncode == 0 else b"none\n")
        text = b"head " + head.rstrip(b"\n") + b"\n"
        patch_flags = ["--binary", "--no-ext-diff", "--no-textconv"]
        # The closing -- keeps HEAD a revision beside a file of that name.
        against = [] if named_head.stdout.strip() == b"HEAD" else ["HEAD"]
        diff = self._run_at_top(["diff", *against, *patch_flags, "--"])
        diff_failure = _run_failure(diff)
        if diff_failure is not None:
            return diff_failure
        text += diff.stdout
        listed = self._run_at_top(
            ["ls-files", "--others", "--exclude-standard", "-z", "--", ":!" + ORCH_DIR_NAME]
        )
        listing_failure = _run_failure(listed)
        if listing_failure is not None:
            return listing_failure
        names = [name for name in listed.stdout.split(b"\0") if name]
        for name, sha in zip(names, self._untracked_hashes(top, names)):
            text += b"untracked " + name + b" " + sha + b"\n"
        return self._hash(text)

    def _untracked_hashes(self, top: str, names: List[bytes]) -> List[bytes]:
        """The object name of each file <names> lists, relative to <top>, in
        its order, empty for one git cannot hash (a dangling symlink), as the
        bash noun's one `hash-object` run per file left it. One `hash-object
        --stdin-paths` run hashes them all: when it fails partway it has
        printed the hashes of the names before the failing one, which gets
        an empty one, and a new run starts from the next - one run, plus one per file git
        cannot hash."""
        hashes: List[bytes] = []
        while len(hashes) < len(names):
            rest = [name.decode("utf-8", "surrogateescape") for name in names[len(hashes):]]
            run = self._run(["hash-object", "--stdin-paths"], cwd=top, data=_stdin_paths(rest))
            hashes += run.stdout.splitlines()[:len(rest)]
            if len(hashes) < len(names):
                hashes.append(b"")
        return hashes

    def _hash(self, data: bytes) -> Union[str, GitFailure]:
        """The object name `git hash-object --stdin` gives <data>; the run's
        status and stderr when it fails, or exits 0 printing no name."""
        run = self._run(["hash-object", "--stdin"], cwd=self._top(), data=data)
        name = run.stdout.decode("utf-8", "surrogateescape").strip()
        if run.returncode != 0 or not name:
            return GitFailure(run.returncode, run.stderr.decode("utf-8", "surrogateescape"))
        return name

    def text_hash(self, text: str) -> Optional[str]:
        """The object name `git hash-object --stdin` gives <text>, as UTF-8;
        None when git gives none."""
        name = self._hash(text.encode("utf-8", "surrogateescape"))
        return None if isinstance(name, GitFailure) else name

    def config_value(self, key: str) -> Union[str, None, GitFailure]:
        """The value `git config --get` reads for <key> across every scope,
        trimmed; None when the key is unset (git's exit 1) or its value is
        blank, and git's status and stderr for any other exit, such as a
        config git cannot read - never read as an unset key."""
        run = self._run(["config", "--get", key])
        if run.returncode == _CONFIG_GET_UNSET:
            return None
        failure = _run_failure(run)
        if failure is not None:
            return failure
        return run.stdout.decode("utf-8", "surrogateescape").strip() or None

    # The checkout scan's operations (orch.checkout): the list, the main
    # checkout read from it, and a checkout's branch and git folder.

    def worktree_list(self) -> Optional[List[Worktree]]:
        """Every checkout of the clone, the main checkout first, read from
        `git worktree list --porcelain` - the one place the porcelain is
        read: a Worktree for each `worktree` line, its branch
        the `branch refs/heads/` line after it. A worktree whose directory is
        gone is listed too. None when the list fails."""
        run = self._run(["worktree", "list", "--porcelain"])
        if run.returncode != 0:
            return None
        worktrees: List[Worktree] = []
        for line in run.stdout.decode("utf-8", "surrogateescape").split("\n"):
            if line.startswith("worktree "):
                worktrees.append(Worktree(line[len("worktree "):], None))
            elif line.startswith("branch refs/heads/") and worktrees:
                worktrees[-1] = worktrees[-1]._replace(branch=line[len("branch refs/heads/"):])
        return worktrees

    def main_checkout(self) -> Optional[str]:
        """The main checkout's root: the first entry `git worktree list`
        prints. None when the list fails or is empty."""
        worktrees = self.worktree_list()
        return worktrees[0].path if worktrees else None

    def absolute_git_dir(self) -> Optional[str]:
        """The checkout's git folder, as `rev-parse --absolute-git-dir`
        prints it; None outside a checkout."""
        return self._output(["rev-parse", "--absolute-git-dir"])

    # The edit guard's probes (orch.hooks.guard).

    def guard_probe(self) -> Tuple[bool, Optional[str]]:
        """Whether the adapter's directory is inside a git dir, and the root
        of the checkout it is in, as one `rev-parse --is-inside-git-dir
        --show-toplevel` answers both: (False, the root) in a working tree,
        (True, None) inside a git dir, whatever root git names there, and
        (False, None) where git cannot say."""
        run = self._run(["rev-parse", "--is-inside-git-dir", "--show-toplevel"])
        inside, _, top = run.stdout.decode("utf-8", "surrogateescape").partition("\n")
        if inside == "true":
            return True, None
        if run.returncode != 0:
            return False, None
        return False, top.rstrip("\n") or None

    def bare(self) -> Optional[bool]:
        """Whether the repository holding the adapter's directory is bare, as
        `rev-parse --is-bare-repository` answers it; None where git cannot
        say."""
        answer = self._output(["rev-parse", "--is-bare-repository"])
        return {"true": True, "false": False}.get(answer or "")

    # A worktree's removal - the side checkout's teardown and the ticket
    # worktree's - and side-checkout add's detached worktree.

    def worktree_remove(self, path: str) -> Optional[GitFailure]:
        """`worktree remove <path>`, never with force: None when the worktree
        is gone, else git's status and stderr, for the caller to keep as much
        of as it shows."""
        return self._failure(["worktree", "remove", path])

    def worktree_add_detached(self, path: str, ref: str) -> Optional[GitFailure]:
        """`worktree add -q --detach <path> <ref>`: a new worktree at <path>,
        on no branch, at the commit <ref> names. None when it was added, else
        git's status and stderr."""
        return self._failure(["worktree", "add", "-q", "--detach", path, ref])

    # The root read with git's refusal kept - root resolution's (orch.root),
    # the lens bench's (orch.lens_bench) and the width reader's (orch.width)
    # - the lens bench's other operations, and the changelog fragment rule's
    # show (orch.docs_lint).

    def toplevel_read(self) -> Union[str, GitFailure]:
        """The checkout's root, as `git rev-parse --show-toplevel` reads it;
        else git's status and stderr, for a caller that acts on the status or
        lets them through as a command substitution did."""
        output = self._output_or_failure(["rev-parse", "--show-toplevel"])
        if isinstance(output, GitFailure):
            return output
        return output.decode("utf-8", "surrogateescape").rstrip("\n")

    def show(self, spec: str) -> Union[bytes, GitFailure]:
        """`git show <spec>`: what it prints, as bytes; else git's status and
        stderr."""
        return self._output_or_failure(["show", spec])

    def worktree_force_remove(self, path: str) -> Optional[GitFailure]:
        """`git worktree remove --force <path>`: None when the worktree
        went, else git's status and stderr."""
        return self._failure(["worktree", "remove", "--force", path])

    def worktree_prune(self) -> Optional[GitFailure]:
        """`git worktree prune`: None when it ran, else git's status and
        stderr."""
        return self._failure(["worktree", "prune"])


    # The common directory the git exclude writer, the clone's orchestrator
    # directory and the edit guard read.

    def git_common_dir(self) -> Optional[str]:
        """The clone's common directory, whose info/exclude is the one git
        reads for every worktree of it, as `rev-parse --path-format=absolute
        --git-common-dir` prints it: absolute, whatever the adapter's
        directory. None outside a repository."""
        return self._output(["rev-parse", "--path-format=absolute", "--git-common-dir"])

    # The review pass's and the checkout scan's operation.

    def current_branch(self) -> Optional[str]:
        """The branch HEAD names, its refs/heads/ taken off, as `symbolic-ref
        --quiet HEAD` reads it: an unborn one included. None on a detached
        HEAD, or outside a repository."""
        ref = self._output(["symbolic-ref", "--quiet", "HEAD"])
        if ref is None:
            return None
        prefix = "refs/heads/"
        return ref[len(prefix):] if ref.startswith(prefix) else ref

    # The claim delete's operation.

    def push(self, remote: str, refspec: str) -> Optional[GitFailure]:
        """`git push <remote> <refspec>` - bash git_push: None when it
        landed, else git's status and stderr, whose reason its caller
        derives (git_push_reason)."""
        return self._failure(["push", remote, refspec])

    # The claim create's operations.

    def empty_commit(self, subject: str, body: str) -> Optional[str]:
        """A commit of the empty tree with no parent, its message <subject>
        then <body> as two -m paragraphs: its name; None when git cannot make
        it."""
        tree = self._run(["hash-object", "-t", "tree", "--stdin"], data=b"")
        if tree.returncode != 0:
            return None
        return self._line(["commit-tree", tree.stdout.decode().strip(), "-m", subject,
                           "-m", body])

    def push_new_ref(self, remote: str, commit: str, ref: str) -> Optional[GitFailure]:
        """`git push --force-with-lease=<ref>: <remote> <commit>:<ref>`: the
        push lands only where <remote> holds no <ref>. None when it landed,
        else git's status and stderr (its reason: git_push_reason)."""
        return self._failure(["push", "--force-with-lease=%s:" % ref, remote,
                              "%s:%s" % (commit, ref)])

    # The claim list's operations.

    def fetch_prune(self, remote: str, refspec: str) -> Optional[GitFailure]:
        """`git fetch --quiet --prune <remote> <refspec>`: None when it
        fetched, else git's status and stderr."""
        return self._failure(["fetch", "--quiet", "--prune", remote, refspec])

    def refs_contents(self, prefix: str) -> Optional[List[Tuple[str, str]]]:
        """Every ref under <prefix>, in version (numeric) order, with the
        message of the commit it names - one for-each-ref; None when it
        fails."""
        run = self._run(["for-each-ref", "--sort=version:refname",
                         "--format=%(refname)%00%(contents)%00", prefix])
        if run.returncode != 0:
            return None
        fields = run.stdout.decode("utf-8", "surrogateescape").split("\0")
        # Each ref's record is `<ref>\0<message>\0\n`: the newline opens the
        # next ref's field.
        return [(fields[k].lstrip("\n"), fields[k + 1]) for k in range(0, len(fields) - 1, 2)]

    # Doctor's flow-upstream check's operation (orch.doctor).

    def branch_upstream(self, name: str) -> Optional[str]:
        """The full ref branch <name> tracks; None when it tracks none, or
        there is no such branch."""
        # Not _line: its strip would drop the non-ASCII whitespace a ref's name
        # may end in.
        return self._output(
            ["rev-parse", "--symbolic-full-name", "--verify", "--quiet", name + "@{upstream}"]
        ) or None

    # Branch retire's operations (orch.branch).

    def branch_exists(self, name: str) -> bool:
        """Whether local branch <name> exists: `rev-parse --verify --quiet
        refs/heads/<name>`."""
        return self._run(["rev-parse", "--verify", "--quiet", "refs/heads/" + name]).returncode == 0

    def branch_rename(self, old: str, new: str) -> Optional[GitFailure]:
        """`git branch -m <old> <new>`, its upstream moving with it: None when
        it renamed, else git's status and stderr."""
        return self._failure(["branch", "-m", old, new])

    def _output_or_failure(self, args: List[str]) -> Union[bytes, GitFailure]:
        """A `git` run where the adapter runs: what it printed on stdout, as
        bytes, when it succeeded, else its status and stderr."""
        run = self._run(args)
        failure = _run_failure(run)
        return run.stdout if failure is None else failure

    def _failure(self, args: List[str]) -> Optional[GitFailure]:
        """A `git` run where the adapter runs: None when it succeeded, else
        its status and stderr. What it printed on stdout is dropped."""
        return _run_failure(self._run(args))

    def origin_has_branch(self, name: str) -> Optional[bool]:
        """Whether origin has exactly branch <name>: True when a line
        ls-remote prints names the ref refs/heads/<name> itself, False when
        origin answered without one - ls-remote reads its argument as a
        pattern, so a glob or a name that is only the tail of a deeper
        branch matches other refs, and those count for nothing - and None
        when origin could not be asked."""
        ref = "refs/heads/" + name
        run = self._run(["ls-remote", "--quiet", "--exit-code", "origin", ref])
        if run.returncode == 0:
            refs = (line.partition("\t")[2]
                    for line in lines_of(run.stdout.decode("utf-8", "surrogateescape")))
            return ref in refs
        return False if run.returncode == 2 else None

    def push_set_upstream(self, remote: str, refspec: str) -> Optional[GitFailure]:
        """`git push -q -u <remote> <refspec>`: None when it landed and the
        branch tracks what it pushed, else git's status and stderr (its
        reason: git_push_reason)."""
        return self._failure(["push", "-q", "-u", remote, refspec])

    def remote_delete(self, remote: str, ref: str) -> Optional[GitFailure]:
        """`git push -q <remote> --delete <ref>`: None when <remote> no longer
        holds <ref>, else git's status and stderr (its reason:
        git_push_reason)."""
        return self._failure(["push", "-q", remote, "--delete", ref])

    # Branch off's and branch create's operations (orch.branch): a branch
    # checked out, new for the fork, existing for create's restart.

    def checkout_new_branch(self, name: str, start: str) -> Optional[GitFailure]:
        """`git checkout -q --no-track -b <name> <start>`: a new local branch
        at <start>, checked out, tracking nothing whatever
        branch.autoSetupMerge says - branch off's and branch create's fork.
        None when it was made, else git's status and stderr: nothing moved,
        unless git failed after it, as a failed post-checkout hook does,
        leaving the branch made and checked out."""
        return self._failure(["checkout", "-q", "--no-track", "-b", name, start])

    def checkout_existing_branch(self, name: str) -> Optional[GitFailure]:
        """`git checkout -q <name>`: checks out existing local branch <name>,
        a tag of its name never taken for it - branch create's restart. None
        when it is checked out, else git's status and stderr: nothing moved,
        unless git failed after it, as a failed post-checkout hook does,
        leaving the branch checked out."""
        return self._failure(["checkout", "-q", name])

    # The ticket nouns' operations: a ticket branch made and deleted.

    def branch_create(self, name: str, start: str) -> Optional[GitFailure]:
        """`git branch -q --no-track <name> <start>`: a new local branch at
        <start> that tracks nothing, whatever branch.autoSetupMerge says. None
        when it was made, else git's status and stderr."""
        return self._failure(["branch", "-q", "--no-track", name, start])

    def branch_delete(self, name: str) -> Optional[GitFailure]:
        """`git branch -q -D <name>`: deletes local branch <name>, merged or
        not, its config section with it. None when it is gone, else git's
        status and stderr."""
        return self._failure(["branch", "-q", "-D", name])

    def worktree_add(self, path: str, branch: str) -> Optional[GitFailure]:
        """`git worktree add -q <path> <branch>`: checks existing branch
        <branch> out in a new worktree at <path>, its parent folders made.
        None when it was added, else git's status and stderr."""
        return self._failure(["worktree", "add", "-q", path, branch])

    def init_with_origin(self, path: str, url: str) -> Optional[GitFailure]:
        """`git init -q <path>`, then <url> added as its origin remote: the
        repository the gh fake's clone leaves. None when both ran, else the
        failing one's status and stderr."""
        return (self._failure(["init", "-q", path])
                or self._failure(["-C", path, "remote", "add", "origin", url]))

    # The ticket merge's operations, a branch named in full (refs/heads/<b>)
    # so a tag of its name is never taken for it (#2337); the discard
    # sequence's rebase abort too.

    def rebase(self, onto: str) -> Optional[GitFailure]:
        """`rebase -q <onto>`: rebases the branch checked out where the
        adapter is bound onto <onto>. None when it landed, else git's status
        and stderr, a conflict's rebase left in progress."""
        return self._failure(["rebase", "-q", onto])

    def rebase_abort(self) -> Optional[GitFailure]:
        """`rebase --abort`: None when the rebase in progress where the
        adapter is bound was aborted, its branch back at its prior tip, else
        git's status and stderr - a failure too when no rebase is in
        progress."""
        return self._failure(["rebase", "--abort"])

    def unmerged_paths(self) -> List[str]:
        """The unmerged paths where the adapter is bound, `diff --name-only
        --diff-filter=U`'s lines: what tells a rebase stopped on a conflict
        from one failing any other way. Empty when there are none, and when
        the listing cannot run."""
        run = self._run(["diff", "--name-only", "--diff-filter=U"])
        if run.returncode != 0:
            return []
        return run.stdout.decode("utf-8", "surrogateescape").splitlines()

    def merge_ff_only(self, ref: str) -> Optional[GitFailure]:
        """`merge -q --ff-only <ref>`: fast-forwards the branch checked out
        where the adapter is bound to <ref>. None when it moved, else git's
        status and stderr, the branch left at its tip."""
        return self._failure(["merge", "-q", "--ff-only", ref])

    # Branch sync's operations (orch.branch).

    def merge_no_edit(self, ref: str) -> Optional[GitFailure]:
        """`merge --quiet --no-edit <ref>`: merges <ref> into the branch
        checked out where the adapter runs, with git's own message. None
        when it merged, else git's status and stderr - a conflict's merge
        left in progress."""
        return self._failure(["merge", "--quiet", "--no-edit", ref])

    def newest_merge_commit(self, rev: str, exclude: str) -> Optional[str]:
        """The newest merge commit on <rev>'s first-parent chain, <rev>
        itself included, that is not already on <exclude>, as `rev-list
        --first-parent --min-parents=2 -1 <rev> ^<exclude>` finds it:
        single-parent commits above it are passed over, and the search is
        bounded to commits not on <exclude>, so <exclude>'s own merges are
        never found. None when there is no such merge, or git cannot read
        the chain."""
        return self._line(["rev-list", "--first-parent", "--min-parents=2", "-1", rev,
                           "^" + exclude])

    def second_parent(self, commit: str) -> Optional[str]:
        """The full SHA of <commit>'s second parent; None when it has none,
        or names no commit."""
        return self._line(["rev-parse", "--verify", "--quiet", commit + "^2^{commit}"])

    # The dev width hook's operation (orch.width_hook).

    def dirty_file_hashes(self, suffixes: Tuple[str, ...]) -> Optional[List[Tuple[str, str]]]:
        """Each dirty or untracked file whose path ends in one of <suffixes>,
        in the checkout the adapter is bound to, which must be bound at that
        checkout's top level, as a (hash, path) pair, the path relative to
        that top level - git status prints it so, and the hash run reads it
        there - in `git status --porcelain -uall -z`'s order, a rename or
        copy under its new path, each hash from one `git hash-object
        --stdin-paths` run, started only when a file is listed: one status
        and at most one hash run, however many files are dirty. A path of
        another suffix is never read; one that is not a regular readable file
        (a deleted one among them), or holds a newline, is left out. Every
        path is C-quoted for the hash run, which reads an unquoted line's
        trailing CR as its line ending. None when the status or the hash run
        fails, or the hash run prints another number of hashes than paths."""
        here = self.cwd or os.curdir
        status = self._run(["status", "--porcelain", "-uall", "-z"])
        if status.returncode != 0:
            return None
        paths: List[str] = []
        for path, _ in _status_records(status.stdout):
            if not path.endswith(suffixes):
                continue
            full = os.path.join(here, path)
            if "\n" in path or not os.path.isfile(full) or not os.access(full, os.R_OK):
                continue
            paths.append(path)
        if not paths:
            return []
        hashed = self._run(["hash-object", "--stdin-paths"],
                           data=_stdin_paths(paths))
        if hashed.returncode != 0:
            return None
        hashes = hashed.stdout.decode("utf-8", "surrogateescape").splitlines()
        if len(hashes) != len(paths) or not all(hashes):
            return None
        return list(zip(hashes, paths))

    # The clean-tree check's operation (orch.git_helpers), autopilot-up's
    # short commit read (short_head, orch.autopilot_up) and the discard
    # sequence's (orch.checkout). The sequence's steps answer None when done,
    # else git's status and stderr; what they print on stdout is dropped.

    def status(self) -> Union[str, GitFailure]:
        """`git status --porcelain --untracked-files=normal`'s text, empty
        for a clean tree, untracked files listed whatever the user's
        `status.showUntrackedFiles`; when status cannot run, git's status and
        stderr instead, never a str, so it cannot read as a clean tree."""
        output = self._output_or_failure(["status", "--porcelain", "--untracked-files=normal"])
        if isinstance(output, GitFailure):
            return output
        return output.decode("utf-8", "surrogateescape")

    def short_head(self) -> Optional[str]:
        """`git rev-parse --short HEAD`, the checkout's commit abbreviated;
        None when it cannot be read."""
        return self._output(["rev-parse", "--short", "HEAD"])

    def merge_in_progress(self) -> bool:
        """Whether a merge is in progress in the checkout: whether its
        MERGE_HEAD names a commit."""
        return self._run(["rev-parse", "--quiet", "--verify", "MERGE_HEAD"]).returncode == 0

    def merge_abort(self) -> Optional[GitFailure]:
        """`git merge --abort`: None when it aborted, else git's status and
        stderr."""
        return self._failure(["merge", "--abort"])

    def reset_hard(self) -> Optional[GitFailure]:
        """`git reset --hard -q`: None when the tracked files are back at
        HEAD, else git's status and stderr."""
        return self._failure(["reset", "--hard", "-q"])

    def clean(self, nested: bool = False) -> Optional[GitFailure]:
        """`git clean -fdq`, or `git clean -ffdq` when <nested>: None when
        git removed what that form removes, else git's status and stderr.
        Both remove the untracked files and folders git does not ignore, but
        only the <nested> form removes an untracked folder holding its own
        git repository: the plain one leaves it in place and still succeeds,
        so None does not say the tree is clean."""
        return self._failure(["clean", "-ffdq" if nested else "-fdq"])

    # Scoped git config operations for the agent and autopilot nouns.

    def config_regexp(self, scope: str, pattern: str) -> Optional[Dict[str, str]]:
        """The keys at <scope> ('local' or 'global') matching <pattern>, read
        from `git config --<scope> -z --get-regexp <pattern>`: leading and
        trailing spaces kept, a key with no value mapped to '', internal
        newlines kept, trailing newlines stripped, the last entry winning on
        duplicate keys; an empty mapping only when no key matches (git's exit
        1), and None where git cannot read the config."""
        entries = self.config_regexp_entries(scope, pattern)
        return None if entries is None else dict(entries)

    def config_regexp_entries(self, scope: str, pattern: str
                              ) -> Optional[List[Tuple[str, str]]]:
        """Every entry at <scope> ('local' or 'global') whose key matches
        <pattern>, in the config's order, a duplicate key once per value, read
        as config_regexp reads each; none where no key matches (git's exit
        1), and None where git cannot read the config - for a caller that
        must not take an unreadable config for one with no match."""
        _check_config_scope(scope)
        run = self._run(["config", "--" + scope, "-z", "--get-regexp", "--", pattern])
        if run.returncode == _CONFIG_GET_UNSET:
            return []
        if run.returncode != 0:
            return None
        out: List[Tuple[str, str]] = []
        for rec in run.stdout.decode("utf-8", "surrogateescape").split("\0"):
            if rec:
                key, _, value = rec.partition("\n")
                out.append((key, value.rstrip("\n")))
        return out

    def config_set(self, scope: str, key: str, value: str) -> Optional[GitFailure]:
        """Writes <key> = <value> at <scope> ('local' or 'global'): None when
        it wrote, else git's status and stderr."""
        _check_config_scope(scope)
        return self._failure(["config", "--" + scope, "--", key, value])

    def config_unset(self, scope: str, key: str) -> Optional[GitFailure]:
        """Removes every value of <key> at <scope> ('local' or 'global'), in
        config_set's shape: None on exit 0 or exit 5 (key not set), else
        git's status and stderr, such as a lock or write error's."""
        _check_config_scope(scope)
        failure = self._failure(["config", "--" + scope, "--unset-all", "--", key])
        if failure is not None and failure.code == _CONFIG_KEY_NOT_SET:
            return None
        return failure


class FakeGit:
    """The in-process fake: a repository held in memory. <remotes> maps each
    remote's name to its URL; <toplevel> is its top-level directory, None
    for no repository; <commits> maps each commit's SHA to its tree, a path
    to its contents; <head> is HEAD's commit, None on an unborn branch;
    <diff_fails> makes every comparison fail, as a git that cannot read its
    objects does; <checkouts> maps each other directory in a checkout to
    that checkout's root; <local_config> and <global_config> hold the scoped
    git config entries (dict or sequence of (key, value|None) pairs, None
    for a valueless key); <config_write_fails> names scopes ('local',
    'global') or (scope, key) pairs whose config_set and config_unset calls
    fail, as a locked config file does, both answering git's lock refusal;
    <config_read_fails> names scopes whose config_regexp and
    config_regexp_entries reads answer None, as an unreadable config does,
    and while it names any, config_value answers git's read refusal, as `git
    config --get` reads every scope at once;
    <branches> maps each local branch's name to the full ref it
    tracks, None for none:
    branch_rename moves an entry as git moves a branch and its upstream,
    branch_create adds one tracking nothing, checkout_new_branch adds one
    tracking nothing at the commit resolve_commit seeds for its start and
    checks it out - current_branch and HEAD's resolve_commit answering it
    from then on - checkout_existing_branch checks one out, current_branch
    answering it from then on, and branch_delete drops one with its
    branch.<name>. config section, as -D does.

    The operations COULD_NOT names answer what seed() set for their
    arguments, and their "could not" value for a call nothing was seeded
    for - a GitFailure with no stderr for those answering one. Two fall back
    first for a call nothing was seeded for: config_value reads the config
    entries, and toplevel_read answers the toplevel, the fake's or the
    view's, each giving its "could not" value only when there is none.

    at(path) binds by the fake's root as given, never toplevel()'s absolute
    answer: it answers the fake itself where <path> resolves to that root,
    else a view of the fake bound to the checkout root <path> resolves to:
    one git fact is seeded once per checkout, `fake.at(path).seed(...)`, and
    reads the same through the root and any directory <checkouts> maps to
    it. A view runs the fake's own class's operations, so a subclass's
    overrides apply through it as they do on the fake."""

    def __init__(
        self,
        remotes: Optional[Dict[str, str]] = None,
        toplevel: Optional[str] = None,
        commits: Optional[Dict[str, Dict[str, str]]] = None,
        head: Optional[str] = None,
        diff_fails: bool = False,
        checkouts: Optional[Dict[str, str]] = None,
        local_config: Optional[ConfigEntries] = None,
        global_config: Optional[ConfigEntries] = None,
        config_write_fails: Optional[Iterable[Union[str, Tuple[str, str]]]] = None,
        config_read_fails: Optional[Iterable[str]] = None,
        branches: Optional[Dict[str, Optional[str]]] = None,
    ) -> None:
        self.remotes = dict(remotes or {})
        self.root = toplevel
        self.checkouts = dict(checkouts or {})
        self.commits = dict(commits or {})
        self.head = head
        self.diff_fails = diff_fails
        self._config: Dict[str, List[Tuple[str, Optional[str]]]] = {
            "local": _config_entries(local_config),
            "global": _config_entries(global_config),
        }
        self.config_write_fails: Set[Union[str, Tuple[str, str]]] = set(
            config_write_fails or ()
        )
        self.config_read_fails: Set[str] = set(config_read_fails or ())
        self.branches: Dict[str, Optional[str]] = dict(branches or {})
        self._answers: Dict[Tuple[Any, ...], Any] = {}
        # The checkout root this fake's seeded answers are keyed by: None for
        # the fake itself, a view's root for a view.
        self._key_root: Optional[str] = None

    def at(self, path: str) -> FakeGit:
        """This fake bound to <path>, joined onto its root as given when
        relative, as Git.at joins it: the fake itself where <path> resolves,
        through <checkouts>, to that root - never toplevel()'s absolute
        answer - else a view of it that runs this fake's own class's
        operations, a subclass's overrides included."""
        bound = _bound_path(self.root, path)
        root = self.checkouts.get(bound, bound)
        if root == self.root:
            return self
        return _view_class(type(self))(self, root, self.checkouts.get(bound))

    def at_top(self, path: str) -> FakeGit:
        """What at(<path>) answers, a subclass's or a view's own at
        included: the fake looks no top level up, so it has none to know."""
        return self.at(path)

    def seed(self, name: str, *args: Any, answer: Any) -> None:
        """Seeds operation <name>'s answer to <args>: <answer>, replacing any
        seeded before."""
        if name not in COULD_NOT:
            raise ValueError("FakeGit has no seeded operation %r" % name)
        self._answers[_call_key(self._key_root, name, args)] = answer

    def _seeded(self, name: str, *args: Any) -> Any:
        """Operation <name>'s seeded answer to <args>, else _UNSEEDED."""
        return self._answers.get(_call_key(self._key_root, name, args), _UNSEEDED)

    def _answer(self, name: str, *args: Any) -> Any:
        answer = self._seeded(name, *args)
        if answer is _UNSEEDED:
            answer = COULD_NOT[name]
        return list(answer) if isinstance(answer, list) else answer

    def directory(self) -> Optional[str]:
        """The directory the fake runs in, absolute and normalised as
        Git.directory answers it: its toplevel, joined onto the process's
        current directory when relative and normalised whether or not it is
        absolute; None for none."""
        return None if self.root is None else _absolute(self.root)

    def origin_url(self) -> Optional[str]:
        return self.remotes.get("origin")

    def toplevel(self) -> Optional[str]:
        """The fake's toplevel, absolute as `git rev-parse --show-toplevel`
        answers it: joined onto the process's current directory when
        relative; None for none."""
        return None if self.root is None else _absolute(self.root)

    def changed_paths(self, base: str, paths: Sequence[str]) -> Optional[Set[str]]:
        if self.diff_fails or self.head is None or base not in self.commits:
            return None
        old, new = self.commits[base], self.commits[self.head]
        return {path for path in paths if old.get(path) != new.get(path)}

    def head_commit_read(self) -> Union[bool, GitFailure]:
        return self.head is not None

    def has_commit(self, sha: str) -> bool:
        return sha in self.commits

    def resolve_commit(self, rev: str) -> Optional[str]:
        return self._answer("resolve_commit", rev)

    def ref_exists(self, ref: str) -> bool:
        return self._answer("ref_exists", ref)

    def reflog_dates(self, ref: str) -> Optional[List[Tuple[str, int]]]:
        return self._answer("reflog_dates", ref)

    def tree_names(self, rev: str, path: str) -> Optional[List[str]]:
        return self._answer("tree_names", rev, path)

    def fetch_pr_head(self, pr: str) -> Optional[GitFailure]:
        return self._answer("fetch_pr_head", pr)

    def fetch_branch(self, branch: str) -> Optional[GitFailure]:
        return self._answer("fetch_branch", branch)

    def path_exists_at(self, ref: str, path: str) -> bool:
        return self._answer("path_exists_at", ref, path)

    def file_diff(self, old: str, new: str, path: str) -> Optional[FileDiff]:
        return self._answer("file_diff", old, new, path)

    def merge_base(self, one: str, other: str) -> Optional[str]:
        return self._answer("merge_base", one, other)

    def name_status(self, old: str, new: str, path: str) -> Optional[List[Tuple[str, str]]]:
        return self._answer("name_status", old, new, path)

    def local_env_vars(self) -> Optional[List[str]]:
        return self._answer("local_env_vars")

    def tracked_paths(self, pathspecs: Sequence[str]) -> Optional[List[str]]:
        return self._answer("tracked_paths", pathspecs)

    def is_ancestor(self, commit: str, of: str) -> bool:
        return self._answer("is_ancestor", commit, of)

    def ancestry(self, commit: str, of: str) -> Optional[bool]:
        return self._answer("ancestry", commit, of)

    def file_commits(self, ref: str, since: str, path: str) -> Optional[List[str]]:
        return self._answer("file_commits", ref, since, path)

    def first_parent_file_commits(self, ref: str, since: str, path: str) -> Optional[List[str]]:
        return self._answer("first_parent_file_commits", ref, since, path)

    def file_commits_oldest_first(self, ref: str, since: str, path: str) -> Optional[List[str]]:
        return self._answer("file_commits_oldest_first", ref, since, path)

    def newest_file_commit(self, ref: str, since: str, path: str) -> Optional[str]:
        return self._answer("newest_file_commit", ref, since, path)

    def newest_lines_commit(
        self, ref: str, since: str, path: str, ranges: Sequence[Tuple[int, int]]
    ) -> Optional[List[str]]:
        return self._answer("newest_lines_commit", ref, since, path, ranges)

    def blame_last_seen(
        self, old: str, ref: str, path: str, start: int, end: int
    ) -> Optional[List[str]]:
        return self._answer("blame_last_seen", old, ref, path, start, end)

    def origin_head_branch(self) -> Optional[str]:
        return self._answer("origin_head_branch")

    def is_branch_name(self, name: str) -> bool:
        return self._answer("is_branch_name", name)

    def dirty_paths(self) -> Union[List[str], str]:
        return self._answer("dirty_paths")

    def untracked_repositories(self) -> Optional[List[str]]:
        return self._answer("untracked_repositories")

    def tree_state(self) -> Union[str, GitFailure]:
        return self._answer("tree_state")

    def text_hash(self, text: str) -> Optional[str]:
        return self._answer("text_hash", text)

    def config_value(self, key: str) -> Union[str, None, GitFailure]:
        """git's refusal to read a config, as `git config --get` reads every
        scope at once, whenever <config_read_fails> names any scope - the
        global one when both are named, as git reads it first - ahead of any
        seeded answer; else the seeded answer for <key>; else, as `git
        config --get` reads it, its last value in the local config, else in
        the global, blank read as none - so what config_set writes and
        branch_delete drops reads back."""
        for scope in _CONFIG_READ_ORDER:
            if scope in self.config_read_fails:
                return _fake_read_refusal(scope)
        seeded = self._seeded("config_value", key)
        if seeded is not _UNSEEDED:
            return seeded
        for scope in ("local", "global"):
            values = [value for k, value in self._config[scope] if k == key]
            if values:
                return (values[-1] or "").strip() or None
        return None

    def main_checkout(self) -> Optional[str]:
        return self._answer("main_checkout")

    def worktree_list(self) -> Optional[List[Worktree]]:
        return self._answer("worktree_list")

    def absolute_git_dir(self) -> Optional[str]:
        return self._answer("absolute_git_dir")

    def guard_probe(self) -> Tuple[bool, Optional[str]]:
        return self._answer("guard_probe")

    def bare(self) -> Optional[bool]:
        return self._answer("bare")

    def worktree_remove(self, path: str) -> Optional[GitFailure]:
        return self._answer("worktree_remove", path)

    def worktree_add_detached(self, path: str, ref: str) -> Optional[GitFailure]:
        return self._answer("worktree_add_detached", path, ref)

    def toplevel_read(self) -> Union[str, GitFailure]:
        """What seed() set, exactly as seeded; unseeded, the toplevel when
        there is one - absolute, as toplevel() answers it - else the "could
        not" value."""
        seeded = self._seeded("toplevel_read")
        if seeded is not _UNSEEDED:
            return seeded
        root = self.toplevel()
        return COULD_NOT["toplevel_read"] if root is None else root

    def show(self, spec: str) -> Union[bytes, GitFailure]:
        return self._answer("show", spec)

    def worktree_force_remove(self, path: str) -> Optional[GitFailure]:
        return self._answer("worktree_force_remove", path)

    def worktree_prune(self) -> Optional[GitFailure]:
        return self._answer("worktree_prune")

    def worktree_add(self, path: str, branch: str) -> Optional[GitFailure]:
        return self._answer("worktree_add", path, branch)

    def init_with_origin(self, path: str, url: str) -> Optional[GitFailure]:
        return self._answer("init_with_origin", path, url)

    def rebase(self, onto: str) -> Optional[GitFailure]:
        return self._answer("rebase", onto)

    def rebase_abort(self) -> Optional[GitFailure]:
        return self._answer("rebase_abort")

    def unmerged_paths(self) -> List[str]:
        return self._answer("unmerged_paths")

    def merge_ff_only(self, ref: str) -> Optional[GitFailure]:
        return self._answer("merge_ff_only", ref)

    def merge_no_edit(self, ref: str) -> Optional[GitFailure]:
        return self._answer("merge_no_edit", ref)

    def newest_merge_commit(self, rev: str, exclude: str) -> Optional[str]:
        return self._answer("newest_merge_commit", rev, exclude)

    def second_parent(self, commit: str) -> Optional[str]:
        return self._answer("second_parent", commit)

    def status(self) -> Union[str, GitFailure]:
        return self._answer("status")

    def dirty_file_hashes(self, suffixes: Tuple[str, ...]) -> Optional[List[Tuple[str, str]]]:
        return self._answer("dirty_file_hashes", suffixes)

    def short_head(self) -> Optional[str]:
        return self._answer("short_head")

    def merge_in_progress(self) -> bool:
        return self._answer("merge_in_progress")

    def merge_abort(self) -> Optional[GitFailure]:
        return self._answer("merge_abort")

    def reset_hard(self) -> Optional[GitFailure]:
        return self._answer("reset_hard")

    def clean(self, nested: bool = False) -> Optional[GitFailure]:
        """The plain form's seeded answer, or the <nested> form's, seeded
        apart as `seed("clean", True, ...)`."""
        return self._answer("clean", True) if nested else self._answer("clean")

    def git_common_dir(self) -> Optional[str]:
        return self._answer("git_common_dir")

    def current_branch(self) -> Optional[str]:
        return self._answer("current_branch")

    def push(self, remote: str, refspec: str) -> Optional[GitFailure]:
        return self._answer("push", remote, refspec)

    def empty_commit(self, subject: str, body: str) -> Optional[str]:
        return self._answer("empty_commit", subject, body)

    def push_new_ref(self, remote: str, commit: str, ref: str) -> Optional[GitFailure]:
        return self._answer("push_new_ref", remote, commit, ref)

    def fetch_prune(self, remote: str, refspec: str) -> Optional[GitFailure]:
        return self._answer("fetch_prune", remote, refspec)

    def refs_contents(self, prefix: str) -> Optional[List[Tuple[str, str]]]:
        return self._answer("refs_contents", prefix)

    def branch_exists(self, name: str) -> bool:
        return name in self.branches

    def branch_upstream(self, name: str) -> Optional[str]:
        return self.branches.get(name)

    def branch_rename(self, old: str, new: str) -> Optional[GitFailure]:
        if old not in self.branches:
            return GitFailure(128, "fatal: no branch named '%s'\n" % old)
        if new in self.branches:
            return GitFailure(128, "fatal: a branch named '%s' already exists\n" % new)
        self.branches[new] = self.branches.pop(old)
        return None

    def branch_create(self, name: str, start: str) -> Optional[GitFailure]:
        if name in self.branches:
            return GitFailure(128, "fatal: a branch named '%s' already exists\n" % name)
        self.branches[name] = None
        return None

    def checkout_new_branch(self, name: str, start: str) -> Optional[GitFailure]:
        if name in self.branches:
            return GitFailure(128, "fatal: a branch named '%s' already exists\n" % name)
        commit = self._answer("resolve_commit", start)
        if commit is None:
            return GitFailure(128, "fatal: '%s' is not a commit and a branch '%s' cannot be"
                              " created from it\n" % (start, name))
        self.branches[name] = None
        self.seed("current_branch", answer=name)
        self.seed("resolve_commit", "HEAD", answer=commit)
        return None

    def checkout_existing_branch(self, name: str) -> Optional[GitFailure]:
        if name not in self.branches:
            return GitFailure(1, "error: pathspec '%s' did not match any file(s) known to"
                              " git\n" % name)
        self.seed("current_branch", answer=name)
        return None

    def branch_delete(self, name: str) -> Optional[GitFailure]:
        if name not in self.branches:
            return GitFailure(1, "error: branch '%s' not found\n" % name)
        del self.branches[name]
        section = "branch.%s." % name
        self._config["local"] = [
            (k, v) for k, v in self._config["local"] if not k.startswith(section)
        ]
        return None

    def origin_has_branch(self, name: str) -> Optional[bool]:
        return self._answer("origin_has_branch", name)

    def push_set_upstream(self, remote: str, refspec: str) -> Optional[GitFailure]:
        return self._answer("push_set_upstream", remote, refspec)

    def remote_delete(self, remote: str, ref: str) -> Optional[GitFailure]:
        return self._answer("remote_delete", remote, ref)

    def config_regexp_entries(self, scope: str, pattern: str
                              ) -> Optional[List[Tuple[str, str]]]:
        import re

        _check_config_scope(scope)
        if scope in self.config_read_fails:
            return None
        rx = re.compile(pattern)
        return [(key, "" if value is None else value.rstrip("\n"))
                for key, value in self._config[scope] if rx.search(key)]

    def config_regexp(self, scope: str, pattern: str) -> Optional[Dict[str, str]]:
        entries = self.config_regexp_entries(scope, pattern)
        return None if entries is None else dict(entries)

    def _config_write_blocked(self, scope: str, key: str) -> bool:
        return scope in self.config_write_fails or (scope, key) in self.config_write_fails

    def config_set(self, scope: str, key: str, value: str) -> Optional[GitFailure]:
        _check_config_scope(scope)
        if self._config_write_blocked(scope, key):
            return _fake_lock_refusal(scope)
        entries = self._config[scope]
        matches = [i for i, (k, _) in enumerate(entries) if k == key]
        if len(matches) > 1:
            return GitFailure(5, "")
        if matches:
            entries[matches[0]] = (key, value)
        else:
            entries.append((key, value))
        return None

    def config_unset(self, scope: str, key: str) -> Optional[GitFailure]:
        _check_config_scope(scope)
        if self._config_write_blocked(scope, key):
            return _fake_lock_refusal(scope)
        self._config[scope] = [(k, v) for k, v in self._config[scope] if k != key]
        return None


class _FakeGitView(FakeGit):
    """What FakeGit.at answers for a path that does not resolve, through
    <checkouts>, to the fake's root as given: the fake, its every piece of
    state shared - read and written through to it - but its seeded answers,
    read and written, keyed by the view's <root>, and its toplevel <toplevel>,
    the root <checkouts> maps its path to, None for a path it does not map. A
    view runs the fake's own class's operations: for a FakeGit subclass, at()
    answers a view of _view_class's making, which derives from this class and
    then the subclass, so this class's at, toplevel, __init__ and read- and
    write-through win and the subclass's overrides answer every other
    operation."""

    def __init__(self, fake: FakeGit, root: str, toplevel: Optional[str]) -> None:
        # Its own attributes, set past __setattr__, which hands every other
        # write to the fake.
        object.__setattr__(self, "_fake", fake)
        object.__setattr__(self, "_key_root", root)
        object.__setattr__(self, "_toplevel", toplevel)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._fake, name)

    def __setattr__(self, name: str, value: Any) -> None:
        setattr(self._fake, name, value)

    def at(self, path: str) -> FakeGit:
        """The fake bound to <path>, joined onto this view's root when
        relative: this view itself for a <path> resolving to its own root,
        an empty one included, which binds nothing new."""
        bound = _bound_path(self._key_root, path)
        if bound == self._key_root:
            return self
        return self._fake.at(bound)

    def toplevel(self) -> Optional[str]:
        """The root <checkouts> maps the view's path to, absolute as `git
        rev-parse --show-toplevel` answers it: joined onto the process's
        current directory when relative; None for a path it does not map."""
        return None if self._toplevel is None else _absolute(self._toplevel)

    def directory(self) -> Optional[str]:
        """The directory the view runs in, absolute and normalised as
        Git.directory answers it: its root, joined onto the process's current
        directory when relative and normalised whether or not it is
        absolute."""
        return _absolute(self._key_root)


# The view class of each fake class at() has bound a view of, made once.
_VIEW_CLASSES: Dict[type, type] = {FakeGit: _FakeGitView}


def _view_class(fake_class: type) -> type:
    """The class of a view of a <fake_class> fake: _FakeGitView for FakeGit,
    else a class deriving from _FakeGitView and then <fake_class>, made on the
    first ask and kept for every later one."""
    view_class = _VIEW_CLASSES.get(fake_class)
    if view_class is None:
        view_class = type("%sView" % fake_class.__name__, (_FakeGitView, fake_class), {})
        _VIEW_CLASSES[fake_class] = view_class
    return view_class


# The config file FakeGit's blocked write names in git's lock refusal, and its
# unreadable config in git's read refusal, per scope.
_FAKE_CONFIG_FILES = {"local": ".git/config", "global": "~/.gitconfig"}


def _fake_read_refusal(scope: str) -> GitFailure:
    """What `git config --get` answers while the config file of <scope>
    cannot be read: status 128 and git's bad-config refusal."""
    return GitFailure(128, "fatal: bad config line 1 in file %s\n" % _FAKE_CONFIG_FILES[scope])


def _fake_lock_refusal(scope: str) -> GitFailure:
    """What git answers a config write or removal at <scope> while the
    scope's config file is locked: status 255 and its lock refusal."""
    return GitFailure(255, "error: could not lock config file %s: File exists\n"
                      % _FAKE_CONFIG_FILES[scope])

# What FakeGit's seeded answers give for a call nothing was seeded for, told
# apart from a seeded None.
_UNSEEDED = object()


def _call_key(root: Optional[str], name: str, args: Sequence[Any]) -> Tuple[Any, ...]:
    """A call's key among the seeded answers: the checkout <root> it is made
    at (None on the fake itself), then the call, a list argument, such as a
    sequence of line ranges, keyed as the tuple of its items."""
    return (root, name) + tuple(_frozen(arg) for arg in args)


def _frozen(value: Any) -> Any:
    if isinstance(value, (list, tuple)):
        return tuple(_frozen(item) for item in value)
    return value
