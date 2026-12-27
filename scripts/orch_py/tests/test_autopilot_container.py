"""orch.autopilot_container's main(argv, env), the autopilot container's
entrypoint, and its entry script scripts/orch_py/autopilot_container.py: the
cases of the bash suite it replaced, scripts/test/autopilot_container_test.sh,
carried over.

main runs against real git with HOME under tmp_path (so the global config it
writes is real and isolated), FakeGh picked by ORCH_GH_FAKE_STORE in the env
it is given, a recording, refusing wrapper of orch.cli.main in place of the
bash suite's fake orch.sh, and the watcher exec monkeypatched to a recorder.
ORCH_SH names a stub orch.sh that logs each run: in-process, nothing may run
it. Assertions are on what a start leaves: its exit status, stderr, the gh
calls the fake records, the orch calls and the watcher exec recorded, the git
config and the clone directory - and, in the order test, the order of the
module's own deletions, recorded by wrapping them. Two runs start the entry script as a
process: one end to end, and one with PYTHONSAFEPATH set that reaches its own
refusal."""
from __future__ import annotations

import functools
import os
import re
import shutil
import signal
import subprocess
import sys
from pathlib import Path
from typing import Callable, Dict, List, NamedTuple, Optional

import pytest

from conftest import (add_origin, append_git_config, chmodded, committed, fixture_ssh,
                      git_repo, new_template, plant_raising_modules, read_only, run_git,
                      unreadable, write_staged)
from orch import autopilot_container, cli, parallel
from orch.agent import AGENT_ROLES
from orch.autopilot import AUTOPILOT_SETTING_NAMES, setting_variable
from orch.common import subshell
from orch.gh_fake import FakeStore
from orch.git import Git

REPO = "owner/name"
# The origin a clone of REPO has.
REPO_ORIGIN = "https://github.com/%s.git" % REPO
# The stub orch.sh: one line per run - its pid, directory, ORCH_HOST_ID and
# arguments - in the log beside it.
STUB_ORCH_SH = ('#!/usr/bin/env bash\n'
                'printf "pid=%%s pwd=%%s host=%%s args=%%s\\n" "$$" "$PWD" "${ORCH_HOST_ID:-}" "$*"'
                ' >>"%s"\n')


class OrchCall(NamedTuple):
    """One orch.cli.main call the wrapper saw: its argv joined by spaces, the
    process's working directory and os.environ at the call."""

    argv: str
    cwd: str
    env: dict


class Orch:
    """The recording, refusing wrapper of orch.cli.main: it records each
    call in <events>, runs <before> with the joined argv first when one is
    set, and refuses a call whose joined argv holds <refuse> with an `orch:`
    line and exit 1; otherwise it runs the real noun."""

    def __init__(self, real, events):
        self.real = real
        self.events = events
        self.refuse: Optional[str] = None
        self.before: Optional[Callable[[str], None]] = None

    def __call__(self, argv, git=None, env=None):
        joined = " ".join(argv)
        self.events.append(OrchCall(joined, os.getcwd(), dict(os.environ)))
        if self.before is not None:
            self.before(joined)
        if self.refuse is not None and self.refuse in joined:
            sys.stderr.write("orch: refused %s\n" % joined)
            return 1
        return self.real(argv, git, env)


class Watched(NamedTuple):
    """The watcher exec main ended with: its command, directory and the
    ORCH_HOST_ID its env exports."""

    command: List[str]
    directory: str
    host_id: Optional[str]


class Container:
    """A test's container: its env, HOME, clone directory, gh store, the
    orch wrapper, and the events - each OrchCall and Watched - in order."""

    def __init__(self, tmp_path, store, orch, events):
        self.home = tmp_path / "home"
        self.home.mkdir()
        self.clone = tmp_path / "clone"
        self.stub = tmp_path / "orch.sh"
        self.stub_log = tmp_path / "orch.sh.log"
        self.stub.write_text(STUB_ORCH_SH % self.stub_log)
        self.stub.chmod(0o755)
        self.seed = FakeStore(str(store))
        self.orch = orch
        self.events = events
        self.env = {
            "PATH": os.environ["PATH"], "HOME": str(self.home), "GIT_TERMINAL_PROMPT": "0",
            "ORCH_GH_FAKE_STORE": str(store), "ORCH_SH": str(self.stub),
            "ORCH_CLONE_DIR": str(self.clone), "REPO": REPO, "GH_TOKEN": "tok",
            "CLAUDE_CODE_OAUTH_TOKEN": "oauth",
        }

    def calls(self) -> List[OrchCall]:
        return [event for event in self.events if isinstance(event, OrchCall)]

    def argvs(self) -> List[str]:
        return [call.argv for call in self.calls()]

    def watched(self) -> List[Watched]:
        return [event for event in self.events if isinstance(event, Watched)]

    def git_value(self, *args) -> Optional[str]:
        """git <args> run with HOME the container's: its stdout without the
        trailing newline; None on a non-zero exit."""
        run = subprocess.run(["git", *args], env=dict(os.environ, HOME=str(self.home)),
                             stdin=subprocess.DEVNULL, stdout=subprocess.PIPE)
        return run.stdout.decode().rstrip("\n") if run.returncode == 0 else None

    def cfg(self, key) -> Optional[str]:
        """The key's global git config value; None where it is unset."""
        return self.git_value("config", "--global", "--get", key)

    def scope_config(self, scope: str) -> Dict[str, str]:
        """Every key of one git config <scope>, read in one process: `local`
        is the clone's, `global` the container's. An unset key is absent; a
        list git refuses fails the test."""
        directory = ["-C", str(self.clone)] if scope == "local" else []
        listed = self.git_value(*directory, "config", "--" + scope, "--list", "-z")
        assert listed is not None, "git could not list the %s config" % scope
        config = {}
        for entry in listed.split("\0")[:-1]:
            key, _, value = entry.partition("\n")
            config[key] = value
        return config


@pytest.fixture
def container(tmp_path, store, monkeypatch):
    events: list = []
    orch = Orch(cli.main, events)
    monkeypatch.setattr(cli, "main", orch)
    monkeypatch.setattr(autopilot_container, "watch",
                        lambda command, directory, env: events.append(
                            Watched(list(command), directory, env.get("ORCH_HOST_ID"))))
    box = Container(tmp_path, store, orch, events)
    yield box
    assert not box.stub_log.exists(), "orch.sh ran before the exec:\n" + box.stub_log.read_text()


class Started(NamedTuple):
    out: str
    err: str
    code: int


def start(container, capsys, **changes) -> Started:
    """main run on the container's env with <changes>: a value overrides,
    None removes the variable. Its stdout, stderr and exit status."""
    env = dict(container.env)
    for name, value in changes.items():
        if value is None:
            env.pop(name, None)
        else:
            env[name] = value
    code = subshell(lambda: autopilot_container.main(["autopilot_container.py"], env))
    out, err = capsys.readouterr()
    return Started(out, err, code)


def orch_lines(err):
    return [line for line in err.splitlines() if line.startswith("orch: ")]


# --- 1. the environment -------------------------------------------------------


# The form REPO must have, as a refused REPO's line gives it.
REPO_FORM = "it must be owner/name or host/owner/name"


@pytest.mark.parametrize("changes, want", [
    ({"REPO": ""}, "REPO is not set"),
    ({"GH_TOKEN": ""}, "GH_TOKEN is not set"),
    ({"CLAUDE_CODE_OAUTH_TOKEN": "", "ANTHROPIC_API_KEY": ""},
     "neither CLAUDE_CODE_OAUTH_TOKEN nor ANTHROPIC_API_KEY is set"),
    ({"REPO": "app"}, "REPO is app - " + REPO_FORM),
    ({"REPO": "https://me:token@github.com/me/app"},
     "REPO is a clone URL - set it to me/app"),
    ({"REPO": "git@work:me/app.git"}, "REPO is a clone URL - set it to work/me/app"),
    ({"REPO": "https://ghe.example.com/me/app"},
     "REPO is a clone URL - set it to ghe.example.com/me/app"),
    ({"REPO": "me:token@github.com/me/app"}, "REPO is a URL - " + REPO_FORM),
    ({"REPO": "https://github.com/me/token@app"}, "REPO is a URL - " + REPO_FORM),
    ({"REPO": "token@github.com/me/app"}, "REPO is a URL - " + REPO_FORM),
    ({"REPO": "https://github.com/me/app?token=x"}, "REPO is a URL - " + REPO_FORM),
    ({"REPO": "https://github.com/me/app.git?token=x"}, "REPO is a URL - " + REPO_FORM),
    ({"REPO": "https://github.com/me/app#token"}, "REPO is a URL - " + REPO_FORM),
    ({"REPO": "github.com/me/app?token=x"}, "REPO is a URL - " + REPO_FORM),
    ({"REPO": "me/app#token"}, "REPO is a URL - " + REPO_FORM),
    ({"REPO": "github.com/me/app?token=x/y"}, "REPO is a URL - " + REPO_FORM),
    ({"REPO": "me/app+x"}, "REPO is me/app+x - " + REPO_FORM),
], ids=["empty-repo", "empty-gh-token", "empty-claude-credentials", "bare-repo-name",
        "https-url-with-a-credential", "scp-like-url", "url-on-another-host", "unparsed-url",
        "url-whose-name-is-no-repo", "at-sign-and-no-colon", "url-with-a-query",
        "git-url-with-a-query", "url-with-a-fragment", "no-scheme-with-a-query",
        "no-scheme-with-a-fragment", "no-scheme-with-slashes-in-its-query",
        "name-with-a-refused-character"])
def test_a_missing_empty_or_malformed_variable_refuses_before_gh_or_orch_runs(
        container, capsys, tmp_path, monkeypatch, changes, want):
    # An ssh that answers another hostname: a REPO's host is taken as written.
    fixture_ssh(tmp_path, monkeypatch, 'echo "hostname resolved.example.com"\n')

    started = start(container, capsys, **changes)

    assert (started.code, started.err) == (1, "orch: environment: %s\n" % want)
    assert (container.seed.gh_calls(), container.events) == ([], [])


def test_all_three_missing_is_one_line_each_then_one_exit(container, capsys):
    started = start(container, capsys, REPO=None, GH_TOKEN=None, CLAUDE_CODE_OAUTH_TOKEN=None)

    assert (started.code, started.err) == (1, "orch: environment: REPO is not set\n"
                                              "orch: environment: GH_TOKEN is not set\n"
                                              "orch: environment: neither CLAUDE_CODE_OAUTH_TOKEN"
                                              " nor ANTHROPIC_API_KEY is set\n")
    assert (container.seed.gh_calls(), container.events) == ([], [])


def test_a_bad_orch_parallel_and_a_missing_repo_are_one_line_each_then_one_exit(
        container, capsys):
    started = start(container, capsys, REPO=None, ORCH_PARALLEL="two")

    assert (started.code, started.err) == (1, "orch: environment: REPO is not set\n"
                                              "orch: environment: ORCH_PARALLEL is two - it must"
                                              " be a positive integer\n")
    assert (container.seed.gh_calls(), container.events) == ([], [])


def test_a_bare_repo_name_and_a_missing_token_are_one_line_each_then_one_exit(container, capsys):
    started = start(container, capsys, REPO="app", GH_TOKEN=None)

    assert (started.code, started.err) == (1, "orch: environment: REPO is app - %s\n"
                                              "orch: environment: GH_TOKEN is not set\n"
                                           % REPO_FORM)
    assert (container.seed.gh_calls(), container.events) == ([], [])


def test_the_api_key_alone_is_accepted(container, capsys):
    assert start(container, capsys, CLAUDE_CODE_OAUTH_TOKEN=None,
                 ANTHROPIC_API_KEY="key").code == 0


# --- 2. the credential helper ----------------------------------------------------


def test_a_failing_credential_helper_setup_refuses_before_orch_runs(container, capsys):
    container.seed.fail("adapter_auth_setup_git", "")

    started = start(container, capsys)

    assert (started.code, orch_lines(started.err), container.events) == (
        1, ["orch: credential helper: gh auth setup-git failed"], [])


# --- 3. the commit identity ------------------------------------------------------


def test_both_identity_variables_override_and_skip_the_token_owner_read(container, capsys):
    # The failing clone only ends the start early: step 3 has written the identity
    # by then, and the start's result is not what is under test.
    container.seed.clone_fails("leftover")

    start(container, capsys, ORCH_GIT_NAME="Bot", ORCH_GIT_EMAIL="bot@example.com")

    config = container.scope_config("global")
    assert (config.get("user.name"), config.get("user.email")) == ("Bot", "bot@example.com")
    assert "api user" not in container.seed.gh_calls()


@pytest.mark.parametrize("changes, identity", [
    ({"ORCH_GIT_NAME": "Bot"}, ("Bot", "4242+octo@users.noreply.github.com")),
    ({"ORCH_GIT_EMAIL": "bot@example.com"}, ("octo", "bot@example.com")),
], ids=["name-alone", "email-alone"])
def test_each_identity_variable_falls_back_on_its_own(container, capsys, changes, identity):
    # The failing clone only ends the start early: step 3 has written the identity
    # by then, and the start's result is not what is under test.
    container.seed.clone_fails("leftover")

    start(container, capsys, **changes)

    config = container.scope_config("global")
    assert (config.get("user.name"), config.get("user.email")) == identity


def test_a_failing_token_owner_read_refuses_before_orch_runs(container, capsys):
    container.seed.fail("adapter_api_user", "")

    started = start(container, capsys)

    assert (started.code, orch_lines(started.err), container.events) == (
        1, ["orch: commit identity: gh api user failed"], [])


@pytest.mark.parametrize("answer", ['{"id":4242}', '{"login":"octo"}', "not json"],
                         ids=["no-login", "no-id", "not-json"])
def test_a_token_owner_with_no_login_or_id_refuses(container, capsys, answer):
    container.seed.user(answer)

    started = start(container, capsys)

    assert (started.code, orch_lines(started.err), container.events) == (
        1, ["orch: commit identity: gh api user returned no login or id"], [])


# --- 4. the permission mode ------------------------------------------------------


def test_an_empty_permission_mode_defaults_to_bypass_permissions(container, capsys):
    # The failing clone only ends the start early: step 4 has written the permission
    # mode by then, and the start's result is not what is under test.
    container.seed.clone_fails("leftover")

    start(container, capsys, ORCH_PERMISSION_MODE="")

    assert container.cfg("orchestrator.autopilot.permission-mode") == "bypassPermissions"


def global_config_locked_after(container, monkeypatch, operation, key):
    """The git adapter's config <operation> wrapped: each call still runs,
    then one on the global <key> locks the global config, so every later
    global write fails."""
    run = getattr(Git, operation)

    def wrapped(git, scope, called_key, *value):
        failure = run(git, scope, called_key, *value)
        if (scope, called_key) == ("global", key):
            (container.home / ".gitconfig.lock").mkdir()
        return failure
    monkeypatch.setattr(Git, operation, wrapped)


def test_a_permission_mode_that_cannot_be_written_stops_the_start(container, capsys, monkeypatch):
    global_config_locked_after(container, monkeypatch, "config_set", "user.email")

    started = start(container, capsys)

    assert (started.code, orch_lines(started.err)[-1:], container.watched()) == (
        1, ["orch: autopilot settings: cannot write orchestrator.autopilot.permission-mode"], [])


# --- 5. the clone ----------------------------------------------------------------

CLONE_FIX = ("remove the repo volume (docker compose down -v) or run a separate compose project"
             " (-p <name>) for the new repo")


def clones(container):
    return [call for call in container.seed.gh_calls() if call.startswith("repo clone ")]


def refused(container, started):
    """What a refused start leaves: its exit status, its orch: lines, the
    clones made and the watcher execs."""
    return (started.code, orch_lines(started.err), clones(container), container.watched())


@functools.lru_cache(maxsize=None)
def finished_clone_template():
    """reused's template, a repository with a commit, an index and no origin,
    built once per process and never changed after: its root."""
    root = new_template() / "clone"
    git_repo(root)
    committed(root, {"README": "readme\n"}, "first")
    return root


def reused(container, origin=None):
    """The clone directory as a finished clone made before the finished
    marker: a private copy of finished_clone_template, a repository with a
    commit and an index, with <origin> as its origin when one is given."""
    shutil.copytree(str(finished_clone_template()), str(container.clone), symlinks=True)
    if origin is not None:
        add_origin(container.clone, origin)


def finished_marker(container):
    return container.clone / ".git" / "orchestrator-clone-finished"


def marked(container):
    """The clone directory as a marked clone of REPO made by hand: a fresh
    repository with REPO's origin and the finished marker, with no commit and
    no index."""
    git_repo(container.clone, REPO_ORIGIN)
    finished_marker(container).write_text("")


def test_a_marked_clone_with_no_commit_and_no_index_is_reused(container, capsys):
    marked(container)

    started = start(container, capsys)

    assert (started.code, clones(container)) == (0, [])
    assert "removed local" not in started.err


def non_git_files(container):
    """The clone directory as a directory that is no git clone, holding one
    plain file."""
    container.clone.mkdir()
    (container.clone / "file").write_text("x\n")


def cut_during_fetch(container):
    """The clone directory as a clone killed during its fetch: origin
    written, no commit, a file left beside it."""
    git_repo(container.clone, REPO_ORIGIN)
    (container.clone / "leftover").write_text("partial\n")


def cut_during_checkout(container):
    """The clone directory as a clone killed during its checkout: a commit
    and its origin, the index not yet written."""
    reused(container, REPO_ORIGIN)
    (container.clone / ".git" / "index").unlink()
    (container.clone / "leftover").write_text("partial\n")


def cut_before_origin(container):
    """The clone directory as a clone killed before git wrote its origin."""
    git_repo(container.clone)


def unfinished_line(container):
    return "orch: clone: %s holds an unfinished clone - cloning it again" % container.clone


@pytest.mark.parametrize("cut", [cut_during_fetch, cut_during_checkout, cut_before_origin],
                         ids=["during-fetch", "during-checkout", "before-origin"])
def test_an_unfinished_clone_is_warned_about_emptied_and_cloned_again(container, capsys, cut):
    cut(container)

    started = start(container, capsys)

    assert (started.code, orch_lines(started.err)[:1], len(clones(container)),
            len(container.watched())) == (0, [unfinished_line(container)], 1, 1)
    assert not (container.clone / "leftover").exists()


def test_an_older_finished_clone_is_reused_with_its_files_kept_and_gains_the_marker(
        container, capsys):
    reused_with_host_id(container, "autopilot-0123456789ab\n")

    started = start(container, capsys)

    assert (started.code, clones(container), container.watched()[0].host_id) == (
        0, [], "autopilot-0123456789ab")
    assert ((container.clone / "README").read_text(), finished_marker(container).is_file()) == (
        "readme\n", True)


def test_an_unfinished_clone_whose_clone_again_fails_is_left_empty(container, capsys):
    cut_during_fetch(container)
    container.seed.clone_fails("leftover")

    started = start(container, capsys)

    assert (started.code, orch_lines(started.err), container.watched()) == (
        1, [unfinished_line(container), "orch: clone: gh repo clone %s failed" % REPO], [])
    assert os.listdir(str(container.clone)) == []


def cut_with_an_index(container):
    """The clone directory as a clone killed during its fetch, with an index
    of staged files and several entries beside its git folder."""
    cut_during_fetch(container)
    write_staged(container.clone, {"one": "1\n", "two": "2\n", "three": "3\n"})


# The module's own file and directory deletions.
DELETIONS = ("rm_f", "rm_rf")


def wrap_deletion(monkeypatch, name, after):
    """autopilot_container's deletion <name> wrapped: each call still deletes,
    then calls <after> with the deleted path."""
    delete = getattr(autopilot_container, name)

    def wrapped(path):
        delete(path)
        after(path)
    monkeypatch.setattr(autopilot_container, name, wrapped)


def deletions_recorded(container, monkeypatch):
    """The module's own deletions wrapped, each still deleting: the list each
    deleted path is appended to, relative to the clone directory."""
    deleted: List[str] = []

    def record(path):
        deleted.append(os.path.relpath(path, str(container.clone)))
    for name in DELETIONS:
        wrap_deletion(monkeypatch, name, record)
    return deleted


def stopped_after_first_deletion(monkeypatch):
    """The module's own deletions wrapped so the first ends the start once it
    has deleted, as a container stop would."""
    def stop(path):
        sys.exit(128 + signal.SIGTERM)
    for name in DELETIONS:
        wrap_deletion(monkeypatch, name, stop)


def test_an_unfinished_clone_is_emptied_index_first_and_git_folder_last(
        container, capsys, monkeypatch):
    cut_with_an_index(container)
    deleted = deletions_recorded(container, monkeypatch)

    start(container, capsys)

    assert (deleted[0], deleted[-1]) == (os.path.join(".git", "index"), ".git")


def test_an_emptying_stopped_after_its_first_deletion_is_cloned_again_at_the_next_start(
        container, capsys, monkeypatch):
    cut_with_an_index(container)
    with monkeypatch.context() as stopping:
        stopped_after_first_deletion(stopping)
        start(container, capsys)
    left = ((container.clone / ".git").is_dir(), (container.clone / ".git" / "index").exists())

    second = start(container, capsys)

    assert (left, second.code, orch_lines(second.err)[:1], len(clones(container))) == (
        (True, False), 0, [unfinished_line(container)], 1)


def unlistable(directory):
    """<directory> enterable but not listable (0o300) for the with block."""
    return chmodded(directory, 0o300, "lists any directory")


def unsearchable(directory):
    """<directory> listable but not searchable (0o600) for the with block, so
    no path under it can be tested."""
    return chmodded(directory, 0o600, "searches any directory")


def read_only_subdirectory(container):
    """A read-only subdirectory with a file in it, added to the clone
    directory: the with block in which it cannot be emptied."""
    stuck = container.clone / "stuck"
    stuck.mkdir()
    (stuck / "leftover").write_text("partial\n")
    return read_only(stuck)


def unlistable_directory(container):
    """The with block in which the clone directory cannot be listed."""
    return unlistable(container.clone)


@pytest.mark.parametrize("blocked", [read_only_subdirectory, unlistable_directory],
                         ids=["read-only-subdirectory", "unlistable-directory"])
def test_an_unfinished_clone_that_cannot_be_emptied_is_refused_without_a_clone(
        container, capsys, blocked):
    cut_during_fetch(container)

    with blocked(container):
        started = start(container, capsys)

    assert (started.code, orch_lines(started.err)[1:], clones(container),
            container.watched()) == (
        1, ["orch: clone: cannot empty %s of its unfinished clone; remove the repo volume"
            " (docker compose down -v)" % container.clone], [], [])


def unenterable(directory):
    """<directory> neither listable nor searchable (0o000) for the with
    block."""
    return chmodded(directory, 0o000, "lists and searches any directory")


@pytest.mark.parametrize("blocked", [unsearchable, unenterable],
                         ids=["unsearchable", "neither-listable-nor-searchable"])
def test_a_finished_clone_whose_git_folder_cannot_be_tested_is_refused_with_its_files_kept(
        container, capsys, blocked):
    reused(container, REPO_ORIGIN)

    with blocked(container.clone):
        started = start(container, capsys)

    assert refused(container, started) == (
        1, ["orch: clone: cannot read %s" % (container.clone / ".git")], [], [])
    assert (container.clone / "README").read_text() == "readme\n"


def test_a_file_at_the_clone_directory_is_refused_and_kept(container, capsys):
    container.clone.write_text("x\n")

    started = start(container, capsys)

    assert refused(container, started) == (
        1, ["orch: clone: cannot read %s" % (container.clone / ".git")], [], [])
    assert container.clone.read_text() == "x\n"


def test_a_git_file_beside_other_files_is_refused_unwarned_with_every_file_kept(
        container, capsys):
    non_git_files(container)
    (container.clone / ".git").write_text("gitdir: elsewhere\n")

    started = start(container, capsys)

    assert refused(container, started) == (
        1, ["orch: clone: cannot read %s" % finished_marker(container)], [], [])
    assert ((container.clone / ".git").read_text(), (container.clone / "file").read_text()) == (
        "gitdir: elsewhere\n", "x\n")


def test_a_non_empty_unlistable_directory_that_is_no_git_clone_is_refused(container, capsys):
    non_git_files(container)

    with unlistable(container.clone):
        started = start(container, capsys)

    assert refused(container, started) == (
        1, ["orch: clone: cannot read %s" % container.clone], [], [])


def test_a_clone_whose_marker_cannot_be_tested_is_refused_with_its_files_kept(
        container, capsys):
    reused(container, REPO_ORIGIN)
    finished_marker(container).write_text("")

    with unsearchable(container.clone / ".git"):
        started = start(container, capsys)

    assert refused(container, started) == (
        1, ["orch: clone: cannot read %s" % finished_marker(container)], [], [])
    assert (container.clone / "README").read_text() == "readme\n"


def test_an_older_clone_whose_index_cannot_be_tested_is_refused_with_its_files_kept(
        container, capsys):
    reused(container, REPO_ORIGIN)
    index = container.clone / ".git" / "index"
    index.unlink()
    index.symlink_to(index)

    started = start(container, capsys)

    assert refused(container, started) == (
        1, ["orch: clone: cannot read %s" % index], [], [])
    assert (container.clone / "README").read_text() == "readme\n"


def test_an_older_clone_whose_git_state_cannot_be_read_is_refused_with_its_files_kept(
        container, capsys):
    reused(container, REPO_ORIGIN)
    append_git_config(container.clone, "[core\n")

    started = start(container, capsys)

    assert (started.code, clones(container), container.watched()) == (1, [], [])
    assert re.fullmatch(r"orch: clone: cannot read the git state of %s; fatal: bad config line"
                        r" \d+ in file \.git/config" % re.escape(str(container.clone)),
                        "\n".join(orch_lines(started.err)))
    assert (container.clone / "README").read_text() == "readme\n"


def test_a_finished_marker_that_cannot_be_written_is_refused_before_the_settings(
        container, capsys, tmp_path):
    reused(container, REPO_ORIGIN)
    finished_marker(container).symlink_to(tmp_path / "nowhere" / "marker")

    started = start(container, capsys)

    assert (started.code, orch_lines(started.err), container.argvs(), container.watched()) == (
        1, ["orch: clone: cannot write %s" % finished_marker(container)],
        ["repo show --name"], [])
    assert not host_id_file(container).exists()


def test_a_non_empty_directory_that_is_no_git_clone_is_refused_and_left_alone(container, capsys):
    non_git_files(container)

    started = start(container, capsys)

    assert (started.code, orch_lines(started.err)) == (
        1, ["orch: clone: %s is not empty and is not a git clone" % container.clone])
    assert ((container.clone / "file").read_text(), clones(container), container.events) == (
        "x\n", [], [])


def test_an_empty_clone_directory_is_cloned_into(container, capsys):
    container.clone.mkdir()

    assert (start(container, capsys).code, len(clones(container))) == (0, 1)


def mismatch_line(container, origin_name, repo):
    """The line refusing the clone directory, a clone of <origin_name>, as a
    clone of <repo>."""
    return ("orch: clone: %s is a clone of %s, not REPO=%s; to use this clone set REPO=%s, else %s"
            % (container.clone, origin_name, repo, origin_name, CLONE_FIX))


def origin_of(container):
    return run_git(container.clone, "remote", "get-url", "origin")


@pytest.mark.parametrize("repo, current, origin_name", [
    ("github.com/owner/name", None, "owner/name"),
    ("owner/old-name", "owner/new-name", "owner/new-name"),
], ids=["explicit-github-host", "renamed-repo"])
def test_a_first_start_whose_clone_is_not_named_repo_is_refused_and_the_clone_kept_unmarked(
        container, capsys, repo, current, origin_name):
    if current is not None:
        container.seed.clone_resolves_to(current)

    started = start(container, capsys, REPO=repo)

    assert refused(container, started) == (
        1, [mismatch_line(container, origin_name, repo)],
        ["repo clone %s %s" % (repo, container.clone)], [])
    assert container.argvs() == ["repo show --name"]
    assert origin_of(container) == "https://github.com/%s.git" % origin_name
    assert not finished_marker(container).exists()


def test_an_unfinished_clone_made_again_from_another_spelling_of_the_repo_is_refused(
        container, capsys):
    cut_during_checkout(container)

    started = start(container, capsys, REPO="github.com/owner/name")

    assert refused(container, started) == (
        1, [unfinished_line(container),
            mismatch_line(container, "owner/name", "github.com/owner/name")],
        ["repo clone github.com/owner/name %s" % container.clone], [])
    assert container.argvs() == ["repo show --name"]
    assert origin_of(container) == REPO_ORIGIN
    assert not finished_marker(container).exists()


def test_a_repo_on_another_github_host_starts_the_watcher(container, capsys):
    started = start(container, capsys, REPO="ghe.example.com/owner/name")

    assert (started.code, len(container.watched())) == (0, 1), started.err
    assert origin_of(container) == "https://ghe.example.com/owner/name.git"


def test_a_marked_clone_is_refused_for_another_repo_with_its_marker_kept(container, capsys):
    marked(container)

    started = start(container, capsys, REPO="owner/new-repo")

    assert refused(container, started) == (
        1, [mismatch_line(container, REPO, "owner/new-repo")], [], [])
    assert finished_marker(container).is_file()


def test_a_clone_of_another_repo_is_refused_untouched_its_origin_read_with_gh_repo_removed(
        container, capsys):
    reused(container, "https://github.com/owner/old-repo.git")

    started = start(container, capsys, REPO="owner/new-repo", GH_REPO="owner/new-repo")

    assert (started.code, started.err) == (
        1, mismatch_line(container, "owner/old-repo", "owner/new-repo") + "\n")
    assert (clones(container), container.argvs(), container.watched()) == (
        [], ["repo show --name"], [])
    assert ("GH_REPO" in container.calls()[0].env, container.calls()[0].cwd) == (
        False, str(container.clone))
    assert not host_id_file(container).exists()
    assert not finished_marker(container).exists()
    assert origin_of(container) == "https://github.com/owner/old-repo.git"


def test_an_origin_differing_only_in_case_is_accepted(container, capsys):
    reused(container, "https://github.com/Owner/Name.git")

    started = start(container, capsys)

    assert (started.code, len(container.watched())) == (0, 1)


@pytest.mark.parametrize("origin", [None, "/srv/git/some-repo"], ids=["no-origin", "unparseable"])
def test_a_clone_whose_origin_cannot_be_read_is_refused(container, capsys, origin):
    reused(container, origin)

    started = start(container, capsys)

    assert (started.code, started.err) == (
        1, "orch: clone: %s has an unreadable origin, so it cannot be confirmed as REPO=%s; %s\n"
        % (container.clone, REPO, CLONE_FIX))
    assert ([argv for argv in container.argvs() if argv.startswith("autopilot")],
            container.watched()) == ([], [])


def test_an_orch_sh_that_is_not_there_is_refused_before_the_clone(container, capsys, tmp_path):
    started = start(container, capsys, ORCH_SH=str(tmp_path / "missing-orch.sh"))

    assert (started.code, orch_lines(started.err), clones(container)) == (
        1, ["orch: clone: ORCH_SH does not name an orch.sh"], [])


def test_a_failing_clone_leaves_the_directory_empty(container, capsys):
    container.seed.clone_fails("leftover")

    started = start(container, capsys)

    assert (started.code, orch_lines(started.err), container.events) == (
        1, ["orch: clone: gh repo clone %s failed" % REPO], [])
    assert (container.clone.is_dir(), os.listdir(str(container.clone))) == (True, [])


def test_a_clone_directory_that_cannot_be_entered_is_refused(container, capsys):
    container.seed.clone_fails("notadir")

    started = start(container, capsys)

    assert (started.code, orch_lines(started.err)) == (
        1, ["orch: clone: cannot enter %s" % container.clone])


# --- 6. the other settings, from .env alone ----------------------------------------

SETTINGS = [name for name in AUTOPILOT_SETTING_NAMES if name != "permission-mode"]


def global_config(container):
    """The container's global git config file, which one start leaves to the
    next."""
    return container.home / ".gitconfig"


def parallel_show(container, capsys):
    """`parallel show` run in process in the clone, HOME the container's, on
    the real git config: its stdout."""
    env = {"PATH": os.environ["PATH"], "HOME": str(container.home)}
    capsys.readouterr()
    parallel.run(["show"], cli.run_context(Git(cwd=str(container.clone), env=env), env,
                                           str(container.clone)))
    return capsys.readouterr().out


def test_each_setting_variable_given_is_written(container, capsys):
    start(container, capsys, ORCH_PERMISSION_MODE="acceptEdits", ORCH_CAP="3",
          ORCH_HANDLE="maj0rpain", ORCH_ROUNDS="5", ORCH_BUDGET="12", ORCH_MODEL="opus",
          ORCH_EFFORT="high", ORCH_AUTO_SYNC="false", ORCH_GITHUB_RESERVE="0",
          ORCH_BASE_BREAKAGE="fix", ORCH_MERGE_BATCH="5", ORCH_PARALLEL="1")

    config = container.scope_config("global")
    assert {name: config.get("orchestrator.autopilot." + name)
            for name in AUTOPILOT_SETTING_NAMES} == {
        "permission-mode": "acceptEdits", "cap": "3", "handle": "maj0rpain", "rounds": "5",
        "budget": "12", "model": "opus", "effort": "high", "auto-sync": "false",
        "github-reserve": "0", "base-breakage": "fix", "merge-batch": "5"}
    assert (config.get("orchestrator.parallel"), parallel_show(container, capsys)) == ("1", "1\n")


@pytest.mark.parametrize("cleared", ["", None], ids=["empty", "unset"])
def test_a_variable_emptied_or_unset_clears_its_setting_or_the_parallel_cap(
        container, capsys, cleared):
    keys = ["orchestrator.autopilot." + name for name in SETTINGS] + ["orchestrator.parallel"]
    settings = "".join("\t%s = 1\n" % name for name in SETTINGS)
    global_config(container).write_text(
        '[orchestrator "autopilot"]\n' + settings + "[orchestrator]\n\tparallel = 2\n")
    seeded = container.scope_config("global")

    start(container, capsys, ORCH_PARALLEL=cleared,
          **{setting_variable(name): cleared for name in SETTINGS})

    left = container.scope_config("global")
    assert ([seeded.get(key) for key in keys], [left.get(key) for key in keys]) == (
        ["1"] * len(SETTINGS) + ["2"], [None] * len(keys))
    assert parallel_show(container, capsys) == "3\n"


def test_a_setting_write_failing_inside_the_loop_stops_the_start(container, capsys, monkeypatch):
    global_config_locked_after(container, monkeypatch, "config_unset", "orchestrator.parallel")

    started = start(container, capsys, ORCH_CAP="2", ORCH_PERMISSION_MODE="plan")

    assert (started.code, orch_lines(started.err)[-1:], container.watched()) == (
        1, ["orch: autopilot settings: cannot write orchestrator.autopilot.cap"], [])
    assert container.cfg("orchestrator.autopilot.permission-mode") == "plan"


def test_a_setting_clear_failing_inside_the_loop_stops_the_start(container, capsys, monkeypatch):
    global_config(container).write_text('[orchestrator "autopilot"]\n\tcap = 2\n')
    global_config_locked_after(container, monkeypatch, "config_unset", "orchestrator.parallel")

    started = start(container, capsys, ORCH_CAP="")

    assert (started.code, orch_lines(started.err)[-1:], container.watched()) == (
        1, ["orch: autopilot settings: cannot clear orchestrator.autopilot.cap"], [])
    assert container.cfg("orchestrator.autopilot.cap") == "2"


ROLE_CALLS = 2 * len(AGENT_ROLES)


def agent_writes(container):
    return [argv for argv in container.argvs() if argv.startswith(("agent set ", "agent clear "))]


def test_each_role_variable_is_one_agent_set_or_clear_per_role_and_kind(container, capsys):
    start(container, capsys, ORCH_MODEL_IMPLEMENTER="opus", ORCH_EFFORT_LENS="low",
          ORCH_MODEL_RESOLVER="", ORCH_EFFORT_FIXER="high")

    writes = agent_writes(container)
    assert len(writes) == ROLE_CALLS
    assert {"agent set implementer --model opus --global", "agent set lens --effort low --global",
            "agent set fixer --effort high --global", "agent clear resolver --model --global",
            "agent clear reviewer --effort --global"} <= set(writes)
    assert container.cfg("orchestrator.model.implementer") == "opus"


@pytest.mark.parametrize("refused_call", ["agent set implementer", "autopilot show"])
def test_a_refused_orch_call_exits_with_its_line_and_never_starts_the_watcher(
        container, capsys, refused_call):
    container.orch.refuse = refused_call

    started = start(container, capsys, ORCH_MODEL_IMPLEMENTER="opus", ORCH_MODEL="opus")

    assert (started.code != 0, container.watched()) == (True, [])
    assert "orch: refused " + refused_call in started.err
    assert container.cfg("orchestrator.autopilot.model") == "opus"


# The local keys a reused clone is seeded with that would shadow .env.
SHADOWS = [("orchestrator.autopilot.cap", "9"), ("orchestrator.autopilot.permission-mode", "plan"),
           ("orchestrator.autopilot.bogus", "x"), ("orchestrator.model.implementer", "opus"),
           ("orchestrator.effort.lens", "low"), ("user.name", "Stale"),
           ("user.email", "stale@example.com"), ("orchestrator.parallel", "7")]
KEPT_KEYS = [("orchestrator.junie.model.implementer", "keepme"),
             ("orchestrator.parallelism", "keepme")]


def config_entry(key, value):
    """<key> set to <value> as config file lines, under a section header of
    its own."""
    section, *subsection, name = key.split(".")
    header = '%s "%s"' % (section, ".".join(subsection)) if subsection else section
    return "[%s]\n\t%s = %s\n" % (header, name, value)


def shadowed(container):
    """The clone as a reused clone of REPO holding every SHADOWS key and
    non-shadowing keys locally, in list order: a start warns of its removals
    in the config file's order."""
    reused(container, REPO_ORIGIN)
    append_git_config(container.clone, "\n" + "".join(
        config_entry(key, value) for key, value in SHADOWS + KEPT_KEYS))


def clone_config(container, key):
    """The key's git config value read in the clone, HOME the container's;
    None where it is unset."""
    return container.git_value("-C", str(container.clone), "config", key)


def start_shadowed(container, capsys):
    shadowed(container)
    return start(container, capsys, ORCH_CAP="2", ORCH_GIT_NAME="Bot",
                 ORCH_GIT_EMAIL="bot@example.com", ORCH_PERMISSION_MODE=None)


def test_a_shadowed_start_removes_stale_local_keys_warns_and_writes_the_globals_before_show(
        container, capsys):
    left = []

    def count_shadows(argv):
        if argv.startswith(("agent set ", "agent clear ")):
            config = container.scope_config("local")
            left.append(sum(key in config for key, _ in SHADOWS))

    container.orch.before = count_shadows

    started = start_shadowed(container, capsys)

    assert started.code == 0
    local_config = container.scope_config("local")
    assert ([local_config.get(key) for key, _ in SHADOWS],
            [local_config.get(key) for key, _ in KEPT_KEYS]) == (
        [None] * len(SHADOWS), [value for _, value in KEPT_KEYS])
    assert left == [0] * ROLE_CALLS
    global_values = container.scope_config("global")
    assert (global_values.get("orchestrator.autopilot.cap"),
            global_values.get("orchestrator.autopilot.permission-mode")) == (
        "2", "bypassPermissions")
    assert [clone_config(container, key) for key in ("user.name", "user.email")] == [
        "Bot", "bot@example.com"]
    assert [line for line in orch_lines(started.err) if line.startswith("orch: removed local ")] \
        == ["orch: removed local %s (%s) - docker/.env is the one source of truth" % pair
            for pair in SHADOWS]
    lines = started.err.splitlines()
    last_removal = max(i for i, line in enumerate(lines) if line.startswith("orch: removed local "))
    assert last_removal < lines.index("orchestrator.autopilot.cap 2 (global)")
    assert [argv for argv in container.argvs() if argv.startswith("agent show")
            or argv.startswith("agent clear") and not argv.endswith(" --global")] == []
    names = [getattr(event, "argv", "watch") for event in container.events]
    first_write = min(i for i, name in enumerate(names) if name.startswith("agent set")
                      or name.startswith("agent clear"))
    assert first_write < names.index("autopilot show") < names.index("watch")


def test_a_failed_local_removal_stops_the_start(container, capsys):
    shadowed(container)
    (container.clone / ".git" / "config.lock").mkdir()

    started = start(container, capsys)

    assert (started.code, orch_lines(started.err)[-1:], container.watched()) == (
        1, ["orch: autopilot settings: cannot remove local orchestrator.autopilot.cap"], [])


# --- the host id and 7. the watcher -----------------------------------------------


def host_id_file(container):
    return container.clone / ".orchestrator" / "autopilot" / "host-id"


def reused_with_host_id(container, text):
    """The clone directory as a reused clone of REPO whose host-id file holds
    <text>."""
    reused(container, REPO_ORIGIN)
    host_id_file(container).parent.mkdir(parents=True)
    host_id_file(container).write_text(text)


def test_an_empty_host_id_file_is_written_again(container, capsys):
    reused_with_host_id(container, "")

    start(container, capsys)

    assert re.fullmatch(r"autopilot-[0-9a-f]{12}\n", host_id_file(container).read_text())


def test_a_host_id_file_that_cannot_be_written_is_refused(container, capsys, tmp_path):
    reused(container, REPO_ORIGIN)
    host_id_file(container).parent.mkdir(parents=True)
    host_id_file(container).symlink_to(tmp_path / "nowhere" / "host-id")

    started = start(container, capsys)

    assert (started.code, orch_lines(started.err)[-1:], container.watched()) == (
        1, ["orch: host id: cannot write %s" % host_id_file(container)], [])


def test_a_host_id_file_holding_only_a_newline_is_refused_as_empty(container, capsys):
    reused_with_host_id(container, "\n")

    started = start(container, capsys)

    assert (started.code, orch_lines(started.err)[-1:], container.watched()) == (
        1, ["orch: host id: %s is empty" % host_id_file(container)], [])


def test_a_host_id_file_unreadable_at_its_read_is_refused_as_unread(container, capsys,
                                                                    monkeypatch):
    reused_with_host_id(container, "autopilot-0123456789ab\n")
    unreadable(monkeypatch, str(host_id_file(container)))

    started = start(container, capsys)

    assert (started.code, orch_lines(started.err)[-1:], container.watched()) == (
        1, ["orch: host id: cannot read %s" % host_id_file(container)], [])


# --- a default start, read once ---------------------------------------------------
# Every block below only reads what the one start left behind: keep each one
# read-only, so the blocks after it see that start unchanged.


def test_one_default_start_sets_up_git_clones_writes_the_host_id_and_execs_the_watcher_in_the_clone(
        container, capsys):
    here, environ = os.getcwd(), dict(os.environ)

    started = start(container, capsys)

    # the caller's directory and environment are restored
    assert (os.getcwd(), dict(os.environ)) == (here, environ)

    # a clean clone warns of no local removal
    assert "removed local" not in started.err

    # gh is set up as git's credential helper first
    assert container.seed.gh_calls()[0] == "auth setup-git"

    # the identity falls back on the token owner
    config = container.scope_config("global")
    assert (config.get("user.name"), config.get("user.email")) == (
        "octo", "4242+octo@users.noreply.github.com")

    # a first start clones the repo into the clone directory
    assert clones(container) == ["repo clone %s %s" % (REPO, container.clone)]
    assert (container.clone / ".git").is_dir()

    # a first start leaves the finished marker
    assert finished_marker(container).is_file()

    # the setting names and the roles are imported, so no orch call lists them
    assert {"autopilot settings", "agent roles"}.isdisjoint(container.argvs())

    # an unset variable leaves its setting unset on a first start
    assert [config.get("orchestrator.autopilot." + name) for name in SETTINGS] == \
        [None] * len(SETTINGS)

    # every orch call runs in the clone
    assert {call.cwd for call in container.calls()} == {str(container.clone)}

    # autopilot show validates in the clone, its output on stderr, before the watcher
    names = [type(event).__name__ + ":" + getattr(event, "argv", "") for event in container.events]
    assert names[-2:] == ["OrchCall:autopilot show", "Watched:"]
    assert ("orchestrator.autopilot.permission-mode bypassPermissions (global)" in started.err,
            started.out) == (True, "")

    # the watcher is exec'd in the clone once
    assert [(w.command, w.directory) for w in container.watched()] == [
        (["bash", str(container.stub), "autopilot", "watch"], str(container.clone))]

    # a first start writes a host id the watcher gets as ORCH_HOST_ID
    host_id = host_id_file(container).read_text()
    assert re.fullmatch(r"autopilot-[0-9a-f]{12}\n", host_id)
    assert container.watched()[0].host_id == host_id.rstrip("\n")


# --- the entry script ----------------------------------------------------------

PLUGIN_ROOT = Path(__file__).resolve().parents[3]
ENTRY = PLUGIN_ROOT / "scripts" / "orch_py" / "autopilot_container.py"


def run_entry(env, cwd):
    """The entry script started as the image starts it, with <env>, and with
    -B, so it writes no __pycache__ into the checkout whatever <env> holds:
    the process, run to its end, and its pid."""
    process = subprocess.Popen([sys.executable, "-B", str(ENTRY)], env=env, cwd=str(cwd),
                               stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE)
    out, err = process.communicate(timeout=60)
    return out.decode(), err.decode(), process.returncode, process.pid


def test_the_entry_script_execs_the_watcher_as_its_own_process_in_the_clone(tmp_path, store):
    # Built outside the container fixture: the entry script runs as a process,
    # so nothing is monkeypatched and the stub orch.sh is meant to run.
    box = Container(tmp_path, store, None, [])

    _, err, code, pid = run_entry(box.env, tmp_path)

    host_id = (box.clone / ".orchestrator" / "autopilot" / "host-id").read_text().rstrip("\n")
    assert (code, box.stub_log.read_text()) == (0, "pid=%d pwd=%s host=%s args=autopilot watch\n"
                                                % (pid, box.clone, host_id)), err


def test_with_pythonsafepath_set_the_entry_script_reaches_its_own_refusal(tmp_path):
    plant_raising_modules(tmp_path)
    env = {"PATH": os.environ["PATH"], "PYTHONSAFEPATH": "1", "GH_TOKEN": "token",
           "CLAUDE_CODE_OAUTH_TOKEN": "token"}

    out, err, code, _ = run_entry(env, tmp_path)

    assert (out, err, code) == ("", "orch: environment: REPO is not set\n", 1)
