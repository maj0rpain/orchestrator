"""The git adapter: the one place the orch package runs `git`. Its in-memory
fake is FakeGit, in orch.git_fake.

Each operation is named for what its callers need, as the gh adapter's are
(ADR-0033).

A hook's adapter runs git in the environment the hook was handed, never
os.environ (orch.hooks).
An operation runs where its adapter is bound, and `at(path)` binds it: the
adapter in the same environment at <path>, as `git -C <path>` run from its
own directory, a top-level operation at the bound checkout's top level.
`at_top(path)` is the bind for a directory the caller has just read as a top
level: `at`'s adapter, knowing that top level, so none of its top-level
operations looks it up, tree_state's own read aside; toplevel and
toplevel_read, the explicit reads, still run git.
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
tree_names' do: those run in the adapter's own directory. The checkout
scan's, Lines fate's and the default-branch lookup's reads answer their "could
not" value, never raising, on a git failure. The one rule: every command - an operation run only for its
effect - answers Optional[GitFailure], None when it is done, else git's status
and stderr. A read answers its value; on a git failure, its "could not"
value, or git's own failure where the read hands it on: toplevel_read,
show, status, tree_state, head_commit_read, merge_tree and merge_commit
answer a GitFailure with git's status and stderr, and dirty_paths git's reason
(git_reason). config_value
tells a config git cannot read, a GitFailure, from an unset key, None, so no
caller takes one for the other; orch.git_helpers' config_value_or_die dies on
the failure.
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

RefCommit = namedtuple("RefCommit", ("ref", "commit", "at"))
RefCommit.__doc__ = (
    """One ref by its full name, the SHA of the commit it names, and the epoch
    that commit was made <at>."""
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


# How git push opens the line of a ref whose status the remote never reported.
_NO_REPORT = " ! [remote failure]"


def git_push_unanswered(stderr: str) -> bool:
    """Whether a failed git push's <stderr> says the remote gave no answer, so
    the push may have landed: a ref whose status it never reported, or no
    ` ! ` ref line at all beside a fatal: one, as a lost connection leaves. A
    local hook that stops the push prints neither."""
    lines = stderr.split("\n")
    if any(line.startswith(_NO_REPORT) for line in lines):
        return True
    return (not any(line.startswith(" ! ") for line in lines)
            and any(line.startswith("fatal:") for line in lines))


def git_push_ref_held(reason: str) -> bool:
    """Whether <reason>, a failed create-only push's (git_push_reason), says
    that the remote already holds a ref it would create."""
    return "stale info" in reason or "already exists" in reason


def git_reason(stderr: str) -> str:
    """The reason a failed git run's <stderr> gives, on one line: its first
    non-empty line, trimmed - for a git that cannot start, the adapter's
    `git could not be started (<reason>)` line; else `NO_GIT_REASON`.

    A departure from bash wherever a message ported from bash, which gave
    git's first line as it was, words a git failure through this: a failed
    `git status`, whichever noun reads the tree (BoundCheckout.tree_status,
    and the dirty-path scan behind the planning allowlist, dirty_paths); the
    side checkout's refused removal and refused branch delete; the refused
    removal and refused branch delete of a failed `ticket-worktree add`'s
    rollback; and `ticket merge`'s failed rebase. Each gives git's first line
    that is not blank, trimmed, or `git gave no reason` where git printed
    none, where bash left the reason empty, save in the failed rebase, where
    bash already said `git gave no reason`, and in the failed add's rollback,
    where bash gave no reason at all. In the planning allowlist's scan the
    wording is the only departure: bash's scan listed untracked files too
    (`-uall`).

    The audit drift line, which `issue fetch` prints, is a case of its own:
    where git fails to read HEAD it gives git's reason, where bash gave the
    fixed phrase `no commit on HEAD`."""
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
# `git config --unset-all`'s exit status when the key was not set.
_CONFIG_KEY_NOT_SET = 5
# `git config --get`'s exit status when the key is not set, and
# `--get-regexp`'s when no key matches.
_CONFIG_GET_UNSET = 1
# `rev-parse --verify -q`'s exit status when the name it is given names no
# object of the type it asks for, as HEAD on an unborn branch.
_VERIFY_NAMES_NONE = 1
# `git merge-tree --write-tree`'s exit status when the two commits conflict.
_MERGE_TREE_CONFLICT = 1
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

    def _absolute_path(self, args: List[str]) -> Optional[str]:
        """The absolute path a `git` run prints: None when it fails, and when
        it prints anything else, as a git too old to know a `rev-parse` flag
        does: it echoes the flag and exits 0."""
        path = self._output(args)
        return path if path is not None and os.path.isabs(path) else None

    def _line(self, args: List[str]) -> Optional[str]:
        """The one line a `git` run prints, its ASCII whitespace trimmed: a
        ref's name may end in non-ASCII whitespace, never in ASCII. None when
        it fails or nothing is left."""
        output = self._output(args)
        return (trim(output) or None) if output is not None else None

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
        for line in lines_of(run.stdout.decode("utf-8", "surrogateescape")):
            sha, _, selector = line.partition(" ")
            date = selector.rpartition("@{")[2][:-1] if selector.endswith("}") else ""
            if date.isdigit():
                entries.append((sha, int(date)))
        return entries

    def reflog_tips(self, ref: str) -> Optional[Set[str]]:
        """Every commit <ref>'s reflog says it was at, as `merge-base
        --fork-point` reads it: the SHA each entry set the ref to, and the one
        the oldest entry moved it from, which has no entry of its own where a
        clone made the ref or the entry expired. None when the reflog cannot
        be read - a ref with none included."""
        entries = self.reflog_dates(ref)
        if entries is None:
            return None
        tips = {sha for sha, _ in entries}
        # With N entries, @{N} is the oldest one's old value; it names no
        # commit where that entry created the ref.
        before_oldest = self.resolve_commit("%s@{%d}" % (ref, len(entries)))
        return tips if before_oldest is None else tips | {before_oldest}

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
        return self.fetch_remote_branch("origin", branch)

    def fetch_remote_branch(self, remote: str, branch: str) -> Optional[GitFailure]:
        """fetch_branch, from <remote> into `refs/remotes/<remote>/<branch>`."""
        refspec = "+refs/heads/%s:refs/remotes/%s/%s" % (branch, remote, branch)
        return self._failure(["fetch", "-q", remote, refspec])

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
        list: `log --no-show-signature -1 -L <start>,<end>:<path>... <ref>
        ^<since> --`, so no signature line comes first whatever the user's
        `log.showSignature`, and a file named like <ref> is not taken for it.
        Empty when none did, or its first line is no full SHA-1 name; None
        when the log cannot run, as for a range past the file's end."""
        follow = [arg for start, end in ranges for arg in ("-L", "%d,%d:%s" % (start, end, path))]
        text = self._text_at_top(
            ["log", "--no-show-signature", "-1", "--format=%H", *follow, ref, "^" + since,
             "--"]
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
        a record a bash runner left still matches, except on a branch with a
        commit, holding staged edits and a top-level file named HEAD: its state
        is read against the commit, not the index as the bash noun read it. The
        state is the object name of a text holding what `rev-parse HEAD`
        prints, `none` after it when it fails, the tracked files' changes
        against HEAD, staged or not - against the index only when
        `rev-parse HEAD` prints HEAD, no commit's name (an unborn branch, or
        one whose ref file is corrupt or unreadable, taken for unborn: it
        fails there, or exits 0 when the top level holds a file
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
        its ASCII whitespace trimmed: a branch's name, which some keys hold,
        may end in non-ASCII whitespace. None when the key is unset (git's
        exit 1) or its value is blank, and git's status and stderr for any
        other exit, such as a config git cannot read - never read as an unset
        key."""
        run = self._run(["config", "--get", key])
        if run.returncode == _CONFIG_GET_UNSET:
            return None
        failure = _run_failure(run)
        if failure is not None:
            return failure
        return trim(run.stdout.decode("utf-8", "surrogateescape")) or None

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
        prints it. None when git fails, as outside a checkout, and when it
        prints anything but an absolute path: a git older than 2.13 echoes
        the flag it does not know."""
        return self._absolute_path(["rev-parse", "--absolute-git-dir"])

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
    # worktree's - and side-checkout add's detached worktree, and its unlock
    # of one a killed add left.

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

    def worktree_unlock(self, path: str) -> Optional[GitFailure]:
        """`worktree unlock <path>`: None when git no longer holds the
        worktree there locked, else git's status and stderr - one that was
        not locked included."""
        return self._failure(["worktree", "unlock", path])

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
        """`git show <spec> --`, so a file named like <spec> is not taken for
        it: what it prints, as bytes; else git's status and stderr."""
        return self._output_or_failure(["show", spec, "--"])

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
        directory. None when git fails, as outside a repository, and when it
        prints anything but an absolute path: a git older than 2.31 echoes
        the --path-format flag it does not know."""
        return self._absolute_path(["rev-parse", "--path-format=absolute", "--git-common-dir"])

    # The bound-checkout handle's branch read (orch.checkout's
    # BoundCheckout.branch).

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

    def push_new_refs(self, remote: str,
                      refs: Sequence[Tuple[str, str]]) -> Optional[GitFailure]:
        """push_new_ref for each (commit, ref) pair of <refs>, in one `git push
        --atomic`: they land together, and only where <remote> holds none of
        them. None when they landed, else git's status and stderr."""
        leases = ["--force-with-lease=%s:" % ref for _, ref in refs]
        return self._failure(["push", "--atomic", *leases, remote,
                              *("%s:%s" % pair for pair in refs)])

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

    # The merge queue's listing of the batch branches (orch.batch_step).

    def refs_commits(self, prefix: str) -> Optional[List[RefCommit]]:
        """The RefCommit of every ref under <prefix>, by name; None when git
        cannot list them. One that names no commit is left out."""
        lines = self._output(["for-each-ref", "--format=%(refname) %(objectname)"
                              " %(committerdate:unix)", prefix])
        if lines is None:
            return None
        rows = (line.split(" ") for line in lines_of(lines))
        return [RefCommit(ref, commit, int(at)) for ref, commit, at in rows if at]

    # Doctor's flow-upstream check's operation (orch.doctor).

    def branch_upstream(self, name: str) -> Optional[str]:
        """The full ref branch <name> tracks; None when it tracks none, or
        there is no such branch."""
        return self._line(
            ["rev-parse", "--symbolic-full-name", "--verify", "--quiet", name + "@{upstream}"]
        )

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
        return self.remote_has_branch("origin", name)

    def remote_has_branch(self, remote: str, name: str) -> Optional[bool]:
        """origin_has_branch, asked of <remote>."""
        ref = "refs/heads/" + name
        run = self._run(["ls-remote", "--quiet", "--exit-code", remote, ref])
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

    def remote_delete_seen(self, remote: str, ref: str, commit: str) -> Optional[GitFailure]:
        """remote_delete, landing only while <remote>'s <ref> is at <commit>."""
        return self._failure(["push", "-q", "--force-with-lease=%s:%s" % (ref, commit), remote,
                              ":" + ref])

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

    # The ticket nouns' operations: a ticket branch made and deleted, and the
    # local branches reclaim picks a run's ticket branches from.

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

    def local_branches(self) -> Optional[List[str]]:
        """Every local branch's name, its refs/heads/ taken off, sorted by
        name - one for-each-ref; None when it fails."""
        prefix = "refs/heads/"
        run = self._run(["for-each-ref", "--format=%(refname)", prefix])
        if run.returncode != 0:
            return None
        refs = lines_of(run.stdout.decode("utf-8", "surrogateescape"))
        return [ref[len(prefix):] for ref in refs]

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
    # so a tag of its name is never taken for it (#2337); the rebase abort
    # the discard sequence's and the ticket worktree teardown's too.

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

    # The merge batch's operations (orch.merge_batch), which write objects alone:
    # neither changes a branch, an index or a checkout's files. The container has
    # git 2.39, whose merge-tree knows --write-tree but not yet --merge-base.

    def merge_tree(self, onto: str, head: str) -> Union[str, None, GitFailure]:
        """The tree merging commit <head> onto commit <onto> gives, by
        `merge-tree --write-tree`: its name; None where the two conflict; else
        git's status and stderr. Git exits 1 for a conflict and for a commit it
        lacks alike, but prints a tree only for the conflict."""
        run = self._run(["merge-tree", "--write-tree", "--name-only", "--no-messages",
                         onto, head])
        if run.returncode == _MERGE_TREE_CONFLICT and run.stdout:
            return None
        failure = _run_failure(run)
        return run.stdout.decode().strip() if failure is None else failure

    def merge_commit(self, tree: str, onto: str, head: str,
                     subject: str) -> Union[str, GitFailure]:
        """A merge commit of <tree>, its parents <onto> then <head> and its
        message <subject>, on no branch: its name, else git's status and
        stderr."""
        output = self._output_or_failure(["commit-tree", tree, "-p", onto, "-p", head,
                                          "-m", subject])
        return output if isinstance(output, GitFailure) else output.decode().strip()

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
        --first-parent --min-parents=2 -1 <rev> ^<exclude> --` finds it:
        single-parent commits above it are passed over, the search is bounded
        to commits not on <exclude>, so <exclude>'s own merges are never
        found, and a file named like <rev> is not taken for it. None when
        there is no such merge, or git cannot read the chain."""
        return self._line(["rev-list", "--first-parent", "--min-parents=2", "-1", rev,
                           "^" + exclude, "--"])

    def commits_not_on(self, rev: str, exclude: str) -> Optional[List[str]]:
        """The commits <rev> reaches and <exclude> does not, newest first, no
        parent before its child: `rev-list --topo-order <rev> ^<exclude>`.
        None when git cannot compare the two."""
        return self._commit_list(["--topo-order", rev, "^" + exclude])

    def merges_not_on(self, rev: str, exclude: str) -> Optional[List[str]]:
        """The merge commits on <rev>'s first-parent chain, <rev> itself
        included, that <exclude> does not reach, newest first. None when git
        cannot compare the two."""
        return self._commit_list(["--first-parent", "--min-parents=2", rev, "^" + exclude])

    def first_parent_commits(self, rev: str, count: int) -> Optional[List[str]]:
        """The first <count> commits of <rev>'s first-parent chain, <rev>
        itself first, newest first. None when git cannot read it."""
        return self._commit_list(["--first-parent", "--max-count=%d" % count, rev])

    def newest_chain_commit_in(self, rev: str, holder: str) -> Optional[str]:
        """The newest commit of <rev>'s first-parent chain, <rev> itself
        included, that <holder> reaches: the one below the chain's commits
        that <holder> lacks. None when it reaches none, or git cannot
        compare the two."""
        lacked = self._commit_list(["--first-parent", rev, "^" + holder])
        if lacked is None:
            return None
        return self.resolve_commit(lacked[-1] + "^1" if lacked else rev)

    def _commit_list(self, args: List[str]) -> Optional[List[str]]:
        """The commits `rev-list <args> --` prints; None when it fails."""
        output = self._output(["rev-list", *args, "--"])
        return None if output is None else output.split()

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

    # The clean-tree check's operation (orch.checkout's
    # BoundCheckout.tree_status), autopilot-up's short commit read (short_head,
    # orch.autopilot_up) and the discard sequence's (orch.checkout), the am
    # abort the ticket worktree teardown's too (orch.ticket_worktree). The
    # sequence's steps answer None when done, else git's status and stderr; what
    # they print on stdout is dropped.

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

    def am_abort(self) -> Optional[GitFailure]:
        """`git am --abort`: None when the am in progress where the adapter
        is bound was aborted, its branch back at the tip it had before the am
        - or, when HEAD moved after the am stopped, left where it is - else
        git's status and stderr, a failure too when no am is in progress. git
        refuses while an unstaged edit or an untracked file stands where the
        abort would rewind a file, the am left in progress."""
        return self._failure(["am", "--abort"])

    def checkout_force(self) -> Optional[GitFailure]:
        """`git checkout -f -q`: None when the tracked files are back at
        HEAD, else git's status and stderr. Unlike reset_hard it leaves
        ORIG_HEAD alone, which `am --abort` rewinds the branch to."""
        return self._failure(["checkout", "-f", "-q"])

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
