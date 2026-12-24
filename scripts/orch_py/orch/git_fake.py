"""The git adapter's in-process fake: FakeGit, a repository held in memory,
answering the operations of orch.git's Git with the same answers.

Each operation's COULD_NOT entry holds its "could not" value, what FakeGit
answers for a call nothing was seeded for: a command's "could not" value is
GitFailure(1, ""), a read's is the value its entry holds. Two reads fall back
first: config_value to the fake's stored config, toplevel_read to the fake's
or the view's toplevel, each answering its entry only when that has none.
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple, Union

from orch.git import (NO_GIT_REASON, FileDiff, GitFailure, Worktree, _absolute, _bound_path,
                      _check_config_scope)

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

# The order `git config --get` reads the scopes' files in, so the first it
# cannot read is the one its refusal names.
_CONFIG_READ_ORDER = ("global", "local")

# A scope's config entries as FakeGit takes them: a mapping of key to value,
# or (key, value) pairs in file order, duplicates kept.
ConfigEntries = Union[Dict[str, Optional[str]], Sequence[Tuple[str, Optional[str]]]]


def _config_entries(entries: Optional[ConfigEntries]) -> List[Tuple[str, Optional[str]]]:
    if entries is None:
        return []
    if isinstance(entries, dict):
        return list(entries.items())
    return list(entries)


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

    def dirty_file_hashes(self) -> Optional[List[Tuple[str, str]]]:
        return self._answer("dirty_file_hashes")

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
