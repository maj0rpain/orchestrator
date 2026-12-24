"""The autopilot container's entrypoint, run by its entry script
scripts/orch_py/autopilot_container.py (the image's ENTRYPOINT): it checks
the environment, sets git and `orchestrator.autopilot.*` up from it, clones
the repo (or reuses a finished clone), confirms the clone's origin as REPO on
every start and execs `orch.sh autopilot watch` in the clone, so the watcher
is the only child of the container's init (tini, PID 1, which reaps the
orphans reparented to it). A clone not confirmed as REPO is refused and kept
as it is, never recorded as finished. A clone is finished once
the clone step has recorded it with CLONE_FINISHED_MARKER; a clone without
it is finished only when its HEAD names a commit and its git folder holds an
index (a volume cloned before the marker). Any other clone is unfinished - a
container stop cut it short, and the step's cleanup of a failed clone never
ran - so a start warns, empties the clone directory and clones again. A
start whose clone step cannot read - a `.git`, a marker or an index it
cannot test, or a clone directory with no `.git` it cannot list, for a
reason other than its absence, or a git failure of the HEAD test other than
git's answer that HEAD names no commit - dies with an `orch:` line naming
what it could not read, and empties nothing. The emptying deletes the git
folder's index first and the git folder last, so one cut short reads as
unfinished at the next start. The module began as a port of the bash
autopilot-container.sh, since deleted. Its tests:
tests/test_autopilot_container.py.

Environment: REPO (owner/name, or host/owner/name on another GitHub host),
GH_TOKEN, and CLAUDE_CODE_OAUTH_TOKEN or ANTHROPIC_API_KEY are required.
ORCH_GIT_NAME, ORCH_GIT_EMAIL,
ORCH_PERMISSION_MODE, ORCH_PARALLEL, one ORCH_<NAME> for each other setting
`orch.sh autopilot settings` lists (the name upper-case, each `-` as `_`),
ORCH_MODEL_<ROLE> and ORCH_EFFORT_<ROLE> (roles from `orch.sh agent roles`,
upper-case) are optional. ORCH_CLONE_DIR (default CLONE_DIR_DEFAULT) is not an
env-file setting: compose sets it to the repo volume's mount target and the
tests use it to place the clone. ORCH_SH names the installed plugin's orch.sh.
A variable set to the empty string counts as unset. The environment check
also refuses a REPO of any other form - a clone URL, whose line names the
value to set and never echoes the URL, or a bare name - and a set
ORCH_PARALLEL that is not a positive integer, as `parallel show` rules,
before gh or any orch call runs. ORCH_PARALLEL is the parallel
cap, written to the global orchestrator.parallel key (not an autopilot
setting: `parallel show` reads the same key outside the container); a setting
variable is written to its global orchestrator.autopilot.<name> key; a role
variable is that role's agent setting, written with `agent set --global`, and
a role left unset inherits the phase session's model and effort. Unset
clears: an unset ORCH_PARALLEL, setting or role variable clears its global
key, so .env is the one source of truth; ORCH_PERMISSION_MODE defaults to
bypassPermissions instead. Local keys in the clone would override .env, so
each start removes the clone's local orchestrator.autopilot.* keys,
agent-setting keys, orchestrator.parallel and user.name/user.email, warning
for each. Once the clone exists the settings are written in it,
`orch.sh autopilot show` validates them, and a refusal keeps what was written
and never starts the watcher. The first failing step exits non-zero with an
`orch:` line on stderr.

The gh calls go through orch.gh's adapter on the env main is given, unpinned.
The orch calls run in-process through orch.cli.main, looked up at each call:
the nouns read os.environ and the working directory, so for each call main
changes into the clone and sets os.environ to that call's env, restoring both
after. Only the watcher is a process, started by watch, the one exec.
"""
from __future__ import annotations

import io
import os
import re
import stat
import sys
from contextlib import ExitStack, redirect_stderr, redirect_stdout
from enum import Enum
from typing import Mapping, Optional, Sequence, Tuple

from orch import cli
from orch.common import (IFS, die, is_positive_int, mkdir_p_or_die, nonempty_file, read_text, rm_f,
                         rm_rf, subshell, text_file_write, warn)
from orch.autopilot import SETTING_PREFIX
from orch.gh import GhFailed, Unparsed, adapter
from orch.git import Git, GitFailure, git_failed, git_reason
from orch.parallel import PARALLEL_KEY
from orch.repo import repo_from_url, same_repo

# The clone's directory when ORCH_CLONE_DIR is unset: the repo volume's mount
# target.
CLONE_DIR_DEFAULT = "/home/orch/repo"
# The way out of a clone directory the start cannot use: a fresh volume.
VOLUME_FIX = "remove the repo volume (docker compose down -v)"
# What the line refusing a clone not confirmed as REPO ends with: the two ways
# out for a different repo.
CLONE_FIX = VOLUME_FIX + " or run a separate compose project (-p <name>) for the new repo"
# The finished-clone marker, in the clone's git folder, named as
# orch.checkout's SIDE_CHECKOUT_MARKER is: its presence records that a clone
# step ended with the clone in place, its content means nothing.
CLONE_FINISHED_MARKER = "orchestrator-clone-finished"
PERMISSION_MODE_DEFAULT = "bypassPermissions"
# The env-file variable that sets the parallel cap, orch.parallel's key,
# outside orchestrator.autopilot.*.
PARALLEL_VARIABLE = "ORCH_PARALLEL"

# The names REPO may be: owner/name or host/owner/name, no segment empty or
# holding whitespace, `:` or `@`.
REPO_NAME_PATTERN = r"[^/\s:@]+(/[^/\s:@]+){1,2}"
# The parsed names a clone URL's refusal may print: REPO_NAME_PATTERN's shape,
# each segment only characters a GitHub host, owner or repo name can hold, so
# a URL's query or fragment, which may carry a credential, is never printed.
PRINTABLE_NAME_PATTERN = r"[A-Za-z0-9._-]+(/[A-Za-z0-9._-]+){1,2}"
# What a refused REPO's line ends with where it cannot name the value to set.
REPO_FORM = "it must be owner/name or host/owner/name"

# The clone's local keys that would shadow .env's global ones: the whole local
# orchestrator.autopilot section (unknown keys too), each role's Claude Code
# agent-setting keys, the parallel cap and the commit identity. Junie's keys
# are not among them.
SHADOW_PATTERN = (r"^(%s|orchestrator\.(model|effort)\.|%s$|user\.(name|email)$)"
                  % (re.escape(SETTING_PREFIX), re.escape(PARALLEL_KEY)))
# The kinds of a role's agent setting, each an ORCH_<KIND>_<ROLE> variable.
AGENT_KINDS = ("model", "effort")


class Stdout(Enum):
    """How an orch call's stdout is taken: let through, captured, or sent to
    stderr (bash's >&2)."""

    THROUGH = "through"
    CAPTURE = "capture"
    TO_STDERR = "to-stderr"


def watch(command: Sequence[str], directory: str, env: Mapping[str, str]) -> None:
    """Replaces this process with <command>, run in <directory> with <env>:
    the watcher is the only child of the container's init (tini, PID 1)."""
    sys.stdout.flush()
    sys.stderr.flush()
    os.chdir(directory)
    os.execvpe(command[0], list(command), dict(env))


def run_orch(argv: Sequence[str], directory: str, env: Mapping[str, str],
             stdout: Stdout = Stdout.THROUGH, quiet: bool = False) -> Tuple[int, str]:
    """`orch.sh <argv>` run in-process through orch.cli.main, as bash ran it
    in <directory> with <env> exported: the working directory and os.environ
    are that call's for its length, PWD naming the directory and MISE_QUIET
    set as orch.sh sets it, both restored after: its stdout taken as the
    Stdout member <stdout> says, its stderr thrown away (bash's 2>/dev/null)
    when <quiet>. Its exit status - a death included - and its stdout where
    <stdout> is Stdout.CAPTURE, else ""."""
    captured = io.StringIO()
    saved_cwd, saved_env = os.getcwd(), dict(os.environ)
    with ExitStack() as streams:
        if stdout is Stdout.CAPTURE:
            streams.enter_context(redirect_stdout(captured))
        elif stdout is Stdout.TO_STDERR:
            streams.enter_context(redirect_stdout(sys.stderr))
        if quiet:
            streams.enter_context(redirect_stderr(io.StringIO()))
        try:
            os.chdir(directory)
            os.environ.clear()
            os.environ.update(env, PWD=directory, MISE_QUIET="1")
            code = subshell(lambda: cli.main(list(argv)))
            sys.stdout.flush()
        finally:
            os.environ.clear()
            os.environ.update(saved_env)
            os.chdir(saved_cwd)
    return code, captured.getvalue()


def _repo_refusal(repo: str) -> Optional[str]:
    """What is wrong with <repo>, the REPO given, or None for a name of
    REPO_NAME_PATTERN's form. A value holding a `:` or an `@` counts as a URL
    and is never echoed, as it may carry a credential; a clone URL's refusal
    names the value to set where that is of PRINTABLE_NAME_PATTERN's form, an
    SSH form's host as written, so no ssh runs."""
    if not repo:
        return "REPO is not set"
    if re.fullmatch(REPO_NAME_PATTERN, repo):
        return None
    if ":" not in repo and "@" not in repo:
        return "REPO is %s - %s" % (repo, REPO_FORM)
    name = repo_from_url(repo, lookup=lambda host: host)
    if name is not None and re.fullmatch(PRINTABLE_NAME_PATTERN, name):
        return "REPO is a clone URL - set it to " + name
    return "REPO is a URL - " + REPO_FORM


def _environment(env: Mapping[str, str]) -> None:
    """Step 1: one `environment:` line per missing variable, one for a REPO
    that is not owner/name or host/owner/name, and one for an ORCH_PARALLEL
    set to anything but a positive integer, then one exit."""
    refused = False
    repo_refusal = _repo_refusal(env.get("REPO", ""))
    if repo_refusal is not None:
        warn("environment: " + repo_refusal)
        refused = True
    if not env.get("GH_TOKEN"):
        warn("environment: GH_TOKEN is not set")
        refused = True
    if not env.get("CLAUDE_CODE_OAUTH_TOKEN") and not env.get("ANTHROPIC_API_KEY"):
        warn("environment: neither CLAUDE_CODE_OAUTH_TOKEN nor ANTHROPIC_API_KEY is set")
        refused = True
    parallel = env.get(PARALLEL_VARIABLE, "")
    if parallel and not is_positive_int(parallel):
        warn("environment: %s is %s - it must be a positive integer" % (PARALLEL_VARIABLE, parallel))
        refused = True
    if refused:
        sys.exit(1)


def _identity(env: Mapping[str, str], gh, git) -> None:
    """Step 3: the commit identity, each key falling back on its own to the
    token owner."""
    name = env.get("ORCH_GIT_NAME", "")
    email = env.get("ORCH_GIT_EMAIL", "")
    if not name or not email:
        try:
            login, user_id = gh.api_user()
        except Unparsed:
            login, user_id = "", ""
        except GhFailed:
            die("commit identity: gh api user failed")
        if not login or not user_id:
            die("commit identity: gh api user returned no login or id")
        name = name or login
        email = email or "%s+%s@users.noreply.github.com" % (user_id, login)
    for key, value in (("user.name", name), ("user.email", email)):
        if git_failed(git.config_set("global", key, value)):
            die("commit identity: cannot write " + key)


def _emptied(directory: str) -> None:
    """Every entry under <directory> deleted, each failure ignored: the git
    folder's index first, then every entry but the git folder, then the git
    folder last. Neither caller's clone carries the finished marker, so an
    emptying cut short after its first deletion leaves a clone that reads as
    unfinished, which the next start empties and clones again."""
    git_dir = os.path.join(directory, ".git")
    rm_f(os.path.join(git_dir, "index"))
    try:
        names = os.listdir(directory)
    except OSError:
        # Ignored, as every failure here: each caller judges what is left.
        names = []
    for name in names:
        if name != ".git":
            rm_rf(os.path.join(directory, name))
    rm_rf(git_dir)


def _stat_or_die(path: str) -> Optional[os.stat_result]:
    """<path>'s stat result, or None where testing it fails with
    FileNotFoundError, the one failure that means absent. Any other failure -
    a NotADirectoryError among them - dies `clone: cannot read <path>`, so a
    path the clone step needs never reads as absent when it cannot be
    tested."""
    try:
        return os.stat(path)
    except FileNotFoundError:
        return None
    except OSError:
        die("clone: cannot read " + path)


def _file_present_or_die(path: str) -> bool:
    """Whether <path> is there, a file, as _stat_or_die tests it."""
    found = _stat_or_die(path)
    return found is not None and stat.S_ISREG(found.st_mode)


def _clone_finished_or_die(env: Mapping[str, str], clone_dir: str) -> bool:
    """Whether the git clone at <clone_dir> is finished: it carries the
    finished marker, or - a volume cloned before the marker - its git folder
    holds an index and its HEAD names a commit. A clone killed during its
    checkout has a HEAD commit but no index yet, as git writes the index
    only once every file is checked out. A test that cannot read dies, so a
    volume in use is never taken for a cut-short clone: the marker's and the
    index's, as _file_present_or_die does, and the HEAD test's, where git fails
    other than by answering that HEAD names no commit, `clone: cannot read
    the git state of <clone_dir>; <git's reason>`."""
    git_dir = os.path.join(clone_dir, ".git")
    if _file_present_or_die(os.path.join(git_dir, CLONE_FINISHED_MARKER)):
        return True
    if not _file_present_or_die(os.path.join(git_dir, "index")):
        return False
    head = Git(cwd=clone_dir, env=env).head_commit_read()
    if isinstance(head, GitFailure):
        die("clone: cannot read the git state of %s; %s" % (clone_dir, git_reason(head.stderr)))
    return head


def _repo_cloned(gh, repo: str, clone_dir: str) -> None:
    """<repo> cloned into <clone_dir>; a failed clone empties the directory
    and dies."""
    try:
        gh.repo_clone(repo, clone_dir)
    except GhFailed:
        if os.path.isdir(clone_dir):
            _emptied(clone_dir)
        die("clone: gh repo clone %s failed" % repo)


def _clone_of_repo_or_die(env: Mapping[str, str], clone_dir: str) -> None:
    """Dies unless the clone at <clone_dir> is a clone of REPO: its origin,
    read by orch's one parser (`repo show --name`, GH_REPO removed), is
    compared case-insensitively, and an origin that is missing or unparseable
    is refused too. The clone is kept as it is, so a corrected REPO reuses
    it."""
    repo = env["REPO"]
    unpinned = {name: value for name, value in env.items() if name != "GH_REPO"}
    code, out = run_orch(["repo", "show", "--name"], clone_dir, unpinned,
                         stdout=Stdout.CAPTURE, quiet=True)
    clone_repo = out.rstrip("\n")
    if code != 0 or not clone_repo:
        die("clone: %s has an unreadable origin, so it cannot be confirmed as REPO=%s; %s"
            % (clone_dir, repo, CLONE_FIX))
    if not same_repo(clone_repo, repo):
        die("clone: %s is a clone of %s, not REPO=%s; to use this clone set REPO=%s, else %s"
            % (clone_dir, clone_repo, repo, clone_repo, CLONE_FIX))


def _clone(env: Mapping[str, str], gh, orch_sh: str, clone_dir: str) -> None:
    """Step 5: clone, or reuse a finished clone, confirm the clone - a fresh,
    a cloned-again or a reused one - as a clone of REPO, then record it
    finished with the finished marker. An unfinished clone - one a container
    stop cut short - is warned about, emptied and cloned again. A path counts as
    absent only where testing it fails with FileNotFoundError: a `.git`, a
    marker or an index that cannot be tested, a clone directory with no
    `.git` that cannot be listed, or a HEAD git cannot read is refused with
    nothing emptied and no clone."""
    if not orch_sh or not os.path.isfile(orch_sh):
        die("clone: ORCH_SH does not name an orch.sh")
    repo = env["REPO"]
    has_git = _stat_or_die(os.path.join(clone_dir, ".git")) is not None
    if has_git and not _clone_finished_or_die(env, clone_dir):
        warn("clone: %s holds an unfinished clone - cloning it again" % clone_dir)
        _emptied(clone_dir)
        try:
            left_empty = not os.listdir(clone_dir)
        except OSError:
            # A directory that cannot be listed cannot be shown left empty.
            left_empty = False
        if not left_empty:
            die("clone: cannot empty %s of its unfinished clone; %s" % (clone_dir, VOLUME_FIX))
        _repo_cloned(gh, repo, clone_dir)
    elif not has_git:
        try:
            entries = os.listdir(clone_dir)
        except FileNotFoundError:
            # No clone directory yet: the clone makes it.
            entries = []
        except OSError:
            die("clone: cannot read " + clone_dir)
        if entries:
            die("clone: %s is not empty and is not a git clone" % clone_dir)
        _repo_cloned(gh, repo, clone_dir)
    here = os.getcwd()
    try:
        os.chdir(clone_dir)
    except OSError:
        die("clone: cannot enter " + clone_dir)
    os.chdir(here)
    _clone_of_repo_or_die(env, clone_dir)
    marker = os.path.join(clone_dir, ".git", CLONE_FINISHED_MARKER)
    if not _file_present_or_die(marker):
        text_file_write(marker, "", "clone: cannot write " + marker)


def _shadows_removed(clone: Git) -> None:
    """The local keys of the clone that would shadow .env removed, one
    warning each: they are read before the global ones written after. The
    warning names the value with its outer blanks trimmed, as the bash
    entrypoint's `read -r key value` trimmed them under the default IFS."""
    shadows = clone.config_regexp_entries("local", SHADOW_PATTERN)
    if shadows is None:
        die("autopilot settings: cannot read the local keys that would shadow .env")
    for key, value in shadows:
        if clone.config_unset("local", key) is not None:
            die("autopilot settings: cannot remove local " + key)
        warn("removed local %s (%s) - docker/.env is the one source of truth"
             % (key, value.strip(IFS)))


def _global_from_env(clone: Git, key: str, value: str) -> None:
    """The global <key> written with <value>, or cleared where <value> is
    empty: .env is the one source of truth. A failure dies with its line."""
    if not value:
        if clone.config_unset("global", key) is not None:
            die("autopilot settings: cannot clear " + key)
    elif git_failed(clone.config_set("global", key, value)):
        die("autopilot settings: cannot write " + key)


def _settings(env: Mapping[str, str], clone_dir: str, clone: Git) -> None:
    """Step 6: the parallel cap and the other settings, from .env alone - a
    variable set is written, one unset or empty clears its global key - then
    each role's agent setting, then `autopilot show`'s validation. A refusal
    exits with its `orch:` line, keeps what was already written and never
    reaches the watcher."""
    _shadows_removed(clone)
    _global_from_env(clone, PARALLEL_KEY, env.get(PARALLEL_VARIABLE, ""))
    code, settings = run_orch(["autopilot", "settings"], clone_dir, env, stdout=Stdout.CAPTURE)
    if code != 0:
        die("autopilot settings: autopilot settings failed")
    for setting in settings.split():
        if setting != "permission-mode":
            _global_from_env(clone, SETTING_PREFIX + setting,
                             env.get("ORCH_" + setting.upper().replace("-", "_"), ""))
    code, roles = run_orch(["agent", "roles"], clone_dir, env, stdout=Stdout.CAPTURE)
    if code != 0:
        die("autopilot settings: agent roles failed")
    for role in roles.split():
        for kind in AGENT_KINDS:
            value = env.get("ORCH_%s_%s" % (kind.upper(), role.upper()), "")
            argv = (["agent", "set", role, "--" + kind, value, "--global"] if value
                    else ["agent", "clear", role, "--" + kind, "--global"])
            if run_orch(argv, clone_dir, env)[0] != 0:
                sys.exit(1)
    if run_orch(["autopilot", "show"], clone_dir, env, stdout=Stdout.TO_STDERR)[0] != 0:
        sys.exit(1)


def _host_id(clone_dir: str) -> str:
    """The claim identity: kept in the clone's volume, so a recreated
    container keeps it and another project or machine has its own; written
    once, again where the file is missing or empty. Dies `host id: <path>
    is empty` when the file reads as empty text, and `host id: cannot read
    <path>` when its read fails, the file gone or unreadable, never read as
    empty."""
    path = os.path.join(clone_dir, ".orchestrator", "autopilot", "host-id")
    folder = os.path.dirname(path)
    if not nonempty_file(path):
        mkdir_p_or_die(folder, "host id: cannot create " + folder)
        text_file_write(path, "autopilot-%s\n" % os.urandom(6).hex(),
                        "host id: cannot write " + path)
    host_id = read_text(path)
    if host_id is None:
        die("host id: cannot read " + path)
    if not host_id:
        die("host id: %s is empty" % path)
    return host_id


def main(argv: Sequence[str], env: Mapping[str, str]) -> int:
    """The container's start, on <env> - the process's environment, a copy:
    os.environ is set aside for each orch call. Ends in watch; a refusal
    dies with its `orch:` line."""
    env = dict(env)
    _environment(env)
    gh = adapter(env)
    try:
        gh.auth_setup_git()
    except GhFailed:
        die("credential helper: gh auth setup-git failed")
    git = Git(env=env)
    _identity(env, gh, git)
    # 4. The permission mode: a value only, `autopilot show` validates it.
    if git_failed(git.config_set("global", "orchestrator.autopilot.permission-mode",
                                 env.get("ORCH_PERMISSION_MODE") or PERMISSION_MODE_DEFAULT)):
        die("autopilot settings: cannot write orchestrator.autopilot.permission-mode")
    orch_sh = env.get("ORCH_SH", "")
    clone_dir = env.get("ORCH_CLONE_DIR") or CLONE_DIR_DEFAULT
    _clone(env, gh, orch_sh, clone_dir)
    _settings(env, clone_dir, Git(cwd=clone_dir, env=env))
    host_id = _host_id(clone_dir)
    # 7. The watcher becomes the only child of the container's init (tini, PID 1).
    watch(["bash", orch_sh, "autopilot", "watch"], clone_dir,
          dict(env, PWD=clone_dir, ORCH_HOST_ID=host_id))
    return 0
