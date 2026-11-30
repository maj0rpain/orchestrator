"""orch.autopilot_container's main(argv, env), the autopilot container's
entrypoint, and its entry script scripts/orch_py/autopilot_container.py: the
cases of the bash suite it replaced, scripts/test/autopilot_container_test.sh,
carried over.

main runs against real git with HOME at tmp_path (so the global config it
writes is real and isolated), FakeGh picked by ORCH_GH_FAKE_STORE in the env
it is given, a recording, refusing wrapper of orch.cli.main in place of the
bash suite's fake orch.sh, and the watcher exec monkeypatched to a recorder.
ORCH_SH names a stub orch.sh that logs each run: in-process, nothing may run
it. Assertions are on what a start leaves: its exit status, stderr, the gh
calls the fake records, the orch calls and the watcher exec recorded, the git
config and the clone directory. Two end-to-end runs start the entry script as
a process."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Callable, List, NamedTuple, Optional

import pytest

from conftest import git_repo, imported_roots, path_without, run_git, writable_after
from orch import autopilot_container, cli
from orch.agent import AGENT_ROLES
from orch.autopilot import AUTOPILOT_SETTING_NAMES
from orch.common import subshell
from orch.gh_fake import FakeStore

REPO = "owner/name"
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

    def cfg(self, key) -> Optional[str]:
        """The key's global git config value; None where it is unset."""
        run = subprocess.run(["git", "config", "--global", "--get", key],
                             env=dict(os.environ, HOME=str(self.home)),
                             stdin=subprocess.DEVNULL, stdout=subprocess.PIPE)
        return run.stdout.decode().rstrip("\n") if run.returncode == 0 else None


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


@pytest.mark.parametrize("changes, want", [
    ({"REPO": None}, "REPO is not set"),
    ({"REPO": ""}, "REPO is not set"),
    ({"GH_TOKEN": None}, "GH_TOKEN is not set"),
    ({"GH_TOKEN": ""}, "GH_TOKEN is not set"),
    ({"CLAUDE_CODE_OAUTH_TOKEN": None},
     "neither CLAUDE_CODE_OAUTH_TOKEN nor ANTHROPIC_API_KEY is set"),
    ({"CLAUDE_CODE_OAUTH_TOKEN": "", "ANTHROPIC_API_KEY": ""},
     "neither CLAUDE_CODE_OAUTH_TOKEN nor ANTHROPIC_API_KEY is set"),
], ids=["no-repo", "empty-repo", "no-gh-token", "empty-gh-token", "no-claude-credential",
        "empty-claude-credentials"])
def test_a_missing_or_empty_variable_refuses_before_gh_or_orch_runs(
        container, capsys, changes, want):
    started = start(container, capsys, **changes)

    assert (started.code, orch_lines(started.err)) == (1, ["orch: environment: " + want])
    assert (container.seed.gh_calls(), container.events) == ([], [])


def test_all_three_missing_is_one_line_each_then_one_exit(container, capsys):
    started = start(container, capsys, REPO=None, GH_TOKEN=None, CLAUDE_CODE_OAUTH_TOKEN=None)

    assert (started.code, started.err) == (1, "orch: environment: REPO is not set\n"
                                              "orch: environment: GH_TOKEN is not set\n"
                                              "orch: environment: neither CLAUDE_CODE_OAUTH_TOKEN"
                                              " nor ANTHROPIC_API_KEY is set\n")
    assert (container.seed.gh_calls(), container.events) == ([], [])


@pytest.mark.parametrize("value", ["0", "two", "-1"])
def test_an_orch_parallel_that_is_not_a_positive_integer_refuses_before_anything_runs(
        container, capsys, value):
    started = start(container, capsys, ORCH_PARALLEL=value)

    assert (started.code, started.err) == (
        1, "orch: environment: ORCH_PARALLEL is %s - it must be a positive integer\n" % value)
    assert (container.seed.gh_calls(), container.events, list(container.home.iterdir()),
            container.clone.exists()) == ([], [], [], False)


def test_a_bad_orch_parallel_and_a_missing_repo_are_one_line_each_then_one_exit(
        container, capsys):
    started = start(container, capsys, REPO=None, ORCH_PARALLEL="two")

    assert (started.code, started.err) == (1, "orch: environment: REPO is not set\n"
                                              "orch: environment: ORCH_PARALLEL is two - it must"
                                              " be a positive integer\n")
    assert (container.seed.gh_calls(), container.events) == ([], [])


@pytest.mark.parametrize("value, shown", [("007", "7\n"), ("", "3\n")],
                         ids=["leading-zeros", "empty"])
def test_an_orch_parallel_with_leading_zeros_or_empty_is_accepted(
        container, capsys, value, shown):
    started = start(container, capsys, ORCH_PARALLEL=value)

    assert (started.code, parallel_show(container)) == (0, shown)


def test_the_api_key_alone_is_accepted(container, capsys):
    assert start(container, capsys, CLAUDE_CODE_OAUTH_TOKEN=None,
                 ANTHROPIC_API_KEY="key").code == 0


def test_the_oauth_token_alone_is_accepted(container, capsys):
    assert start(container, capsys).code == 0


# --- 2. the credential helper ----------------------------------------------------


def test_gh_is_set_up_as_git_s_credential_helper_first(container, capsys):
    start(container, capsys)

    assert container.seed.gh_calls()[0] == "auth setup-git"


def test_a_failing_credential_helper_setup_refuses_before_orch_runs(container, capsys):
    container.seed.fail("adapter_auth_setup_git", "")

    started = start(container, capsys)

    assert (started.code, orch_lines(started.err), container.events) == (
        1, ["orch: credential helper: gh auth setup-git failed"], [])


# --- 3. the commit identity ------------------------------------------------------


def test_the_identity_falls_back_on_the_token_owner(container, capsys):
    start(container, capsys)

    assert (container.cfg("user.name"), container.cfg("user.email")) == (
        "octo", "4242+octo@users.noreply.github.com")


def test_both_identity_variables_override_and_skip_the_token_owner_read(container, capsys):
    start(container, capsys, ORCH_GIT_NAME="Bot", ORCH_GIT_EMAIL="bot@example.com")

    assert (container.cfg("user.name"), container.cfg("user.email")) == ("Bot", "bot@example.com")
    assert "api user" not in container.seed.gh_calls()


@pytest.mark.parametrize("changes, identity", [
    ({"ORCH_GIT_NAME": "Bot"}, ("Bot", "4242+octo@users.noreply.github.com")),
    ({"ORCH_GIT_EMAIL": "bot@example.com"}, ("octo", "bot@example.com")),
], ids=["name-alone", "email-alone"])
def test_each_identity_variable_falls_back_on_its_own(container, capsys, changes, identity):
    start(container, capsys, **changes)

    assert (container.cfg("user.name"), container.cfg("user.email")) == identity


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


@pytest.mark.parametrize("given, mode", [
    ("acceptEdits", "acceptEdits"), (None, "bypassPermissions"), ("", "bypassPermissions"),
], ids=["given", "unset-defaults", "empty-defaults"])
def test_the_permission_mode_is_written_defaulting_to_bypass_permissions(
        container, capsys, given, mode):
    start(container, capsys, ORCH_PERMISSION_MODE=given)

    assert container.cfg("orchestrator.autopilot.permission-mode") == mode


# --- 5. the clone ----------------------------------------------------------------

CLONE_FIX = ("remove the repo volume (docker compose down -v) or run a separate compose project"
             " (-p <name>) for the new repo")


def clones(container):
    return [call for call in container.seed.gh_calls() if call.startswith("repo clone ")]


def reused(container, origin=None):
    """The clone directory as a reused clone: a repository with <origin> as
    its origin when one is given."""
    git_repo(container.clone, origin)


def test_a_first_start_clones_the_repo_into_the_clone_directory(container, capsys):
    start(container, capsys)

    assert clones(container) == ["repo clone %s %s" % (REPO, container.clone)]
    assert (container.clone / ".git").is_dir()


def test_a_second_start_reuses_the_clone(container, capsys):
    start(container, capsys)

    second = start(container, capsys)

    assert (second.code, len(clones(container))) == (0, 1)


def test_a_non_empty_directory_that_is_no_git_clone_is_refused_and_left_alone(container, capsys):
    container.clone.mkdir()
    (container.clone / "file").write_text("x\n")

    started = start(container, capsys)

    assert (started.code, orch_lines(started.err)) == (
        1, ["orch: clone: %s is not empty and is not a git clone" % container.clone])
    assert ((container.clone / "file").read_text(), clones(container), container.events) == (
        "x\n", [], [])


def test_an_empty_clone_directory_is_cloned_into(container, capsys):
    container.clone.mkdir()

    assert (start(container, capsys).code, len(clones(container))) == (0, 1)


def test_a_clone_of_another_repo_is_refused_with_exactly_the_mismatch_line(container, capsys):
    reused(container, "https://github.com/owner/old-repo.git")

    started = start(container, capsys, REPO="owner/new-repo")

    assert (started.code, started.err) == (
        1, "orch: clone: %s is a clone of owner/old-repo, not REPO=owner/new-repo; %s\n"
        % (container.clone, CLONE_FIX))


def test_a_clone_of_another_repo_is_kept_and_nothing_else_runs(container, capsys):
    reused(container, "https://github.com/owner/old-repo.git")

    start(container, capsys, REPO="owner/new-repo")

    assert (clones(container), container.argvs(), container.watched()) == (
        [], ["repo show --name"], [])
    assert not (container.clone / ".orchestrator" / "autopilot" / "host-id").exists()
    assert run_git(container.clone, "remote", "get-url", "origin") == \
        "https://github.com/owner/old-repo.git"


def test_the_origin_is_read_with_gh_repo_removed_so_a_mismatch_is_refused_despite_it(
        container, capsys):
    reused(container, "https://github.com/owner/old-repo.git")

    started = start(container, capsys, REPO="owner/new-repo", GH_REPO="owner/new-repo")

    assert (started.code, started.err) == (
        1, "orch: clone: %s is a clone of owner/old-repo, not REPO=owner/new-repo; %s\n"
        % (container.clone, CLONE_FIX))
    assert ("GH_REPO" in container.calls()[0].env, container.calls()[0].cwd) == (
        False, str(container.clone))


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


@pytest.mark.skipif(os.geteuid() == 0, reason="root deletes from a read-only directory")
def test_a_failing_clone_whose_emptying_fails_still_refuses_with_the_clone_line(
        container, capsys, request):
    container.seed.clone_fails("stuck")
    writable_after(request, container.clone / "stuck")

    started = start(container, capsys)

    assert (started.code, orch_lines(started.err)) == (
        1, ["orch: clone: gh repo clone %s failed" % REPO])


def test_a_clone_directory_that_cannot_be_entered_is_refused(container, capsys):
    container.seed.clone_fails("notadir")

    started = start(container, capsys)

    assert (started.code, orch_lines(started.err)) == (
        1, ["orch: clone: cannot enter %s" % container.clone])


# --- 6. the other settings, from .env alone ----------------------------------------

SETTINGS = [name for name in AUTOPILOT_SETTING_NAMES if name != "permission-mode"]


def variable_of(setting):
    return "ORCH_" + setting.upper().replace("-", "_")


def test_each_setting_variable_given_is_written(container, capsys):
    start(container, capsys, ORCH_PERMISSION_MODE="acceptEdits", ORCH_CAP="3",
          ORCH_HANDLE="maj0rpain", ORCH_ROUNDS="5", ORCH_BUDGET="12", ORCH_MODEL="opus",
          ORCH_EFFORT="high", ORCH_AUTO_SYNC="false", ORCH_GITHUB_RESERVE="0")

    assert {name: container.cfg("orchestrator.autopilot." + name)
            for name in AUTOPILOT_SETTING_NAMES} == {
        "permission-mode": "acceptEdits", "cap": "3", "handle": "maj0rpain", "rounds": "5",
        "budget": "12", "model": "opus", "effort": "high", "auto-sync": "false",
        "github-reserve": "0"}


def test_the_setting_names_come_from_autopilot_settings(container, capsys):
    start(container, capsys)

    assert "autopilot settings" in container.argvs()


def test_an_unset_variable_leaves_its_setting_unset_on_a_first_start(container, capsys):
    start(container, capsys)

    assert [container.cfg("orchestrator.autopilot." + name) for name in SETTINGS] == \
        [None] * len(SETTINGS)


@pytest.mark.parametrize("cleared", ["", None], ids=["empty", "unset"])
def test_a_variable_emptied_or_unset_on_a_later_start_clears_its_setting(
        container, capsys, cleared):
    start(container, capsys, **{variable_of(name): "1" for name in SETTINGS})
    written = [container.cfg("orchestrator.autopilot." + name) for name in SETTINGS]

    start(container, capsys, **{variable_of(name): cleared for name in SETTINGS})

    assert (written, [container.cfg("orchestrator.autopilot." + name) for name in SETTINGS]) \
        == (["1"] * len(SETTINGS), [None] * len(SETTINGS))


def test_a_refused_autopilot_settings_keeps_the_mode_and_never_starts_the_watcher(
        container, capsys):
    container.orch.refuse = "autopilot settings"

    started = start(container, capsys, ORCH_PERMISSION_MODE="plan")

    assert (started.code, orch_lines(started.err)) == (
        1, ["orch: refused autopilot settings",
            "orch: autopilot settings: autopilot settings failed"])
    assert (container.cfg("orchestrator.autopilot.permission-mode"), container.watched()) == (
        "plan", [])


def test_a_setting_write_failing_inside_the_loop_stops_the_start(container, capsys):
    def lock_global(argv):
        if argv == "autopilot settings":
            (container.home / ".gitconfig.lock").mkdir()

    container.orch.before = lock_global

    started = start(container, capsys, ORCH_CAP="2")

    assert (started.code, orch_lines(started.err)[-1:], container.watched()) == (
        1, ["orch: autopilot settings: cannot write orchestrator.autopilot.cap"], [])


ORCH_SH = Path(__file__).resolve().parents[3] / "scripts" / "orch.sh"


def parallel_show(container):
    """`orch.sh parallel show` run in the clone as a process, HOME the
    container's: its stdout."""
    return subprocess.run(["bash", str(ORCH_SH), "parallel", "show"], cwd=str(container.clone),
                          env=dict(os.environ, HOME=str(container.home)),
                          stdin=subprocess.DEVNULL, capture_output=True, text=True).stdout


def test_orch_parallel_is_written_to_the_global_parallel_cap_that_parallel_show_reads(
        container, capsys):
    start(container, capsys, ORCH_PARALLEL="1")

    assert (container.cfg("orchestrator.parallel"), parallel_show(container)) == ("1", "1\n")


@pytest.mark.parametrize("cleared", ["", None], ids=["empty", "unset"])
def test_orch_parallel_emptied_or_unset_on_a_later_start_clears_the_parallel_cap(
        container, capsys, cleared):
    start(container, capsys, ORCH_PARALLEL="2")
    written = container.cfg("orchestrator.parallel")

    start(container, capsys, ORCH_PARALLEL=cleared)

    assert (written, container.cfg("orchestrator.parallel"), parallel_show(container)) == (
        "2", None, "3\n")


@pytest.mark.parametrize("given, verb", [("2", "write"), (None, "clear")],
                         ids=["write", "clear"])
def test_a_failing_write_or_clear_of_the_parallel_cap_stops_the_start(
        container, capsys, given, verb):
    def lock_global(argv):
        if argv == "repo show --name":
            (container.home / ".gitconfig.lock").mkdir()

    start(container, capsys, ORCH_PARALLEL="5")
    container.orch.before = lock_global

    started = start(container, capsys, ORCH_PARALLEL=given)

    assert (started.code, orch_lines(started.err)[-1:], container.watched()[1:]) == (
        1, ["orch: autopilot settings: cannot %s orchestrator.parallel" % verb], [])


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


def test_a_role_variable_reaches_the_role_s_global_agent_setting(container, capsys):
    start(container, capsys, ORCH_MODEL_IMPLEMENTER="opus")

    assert container.cfg("orchestrator.model.implementer") == "opus"


def test_the_role_list_comes_from_agent_roles(container, capsys):
    start(container, capsys)

    assert "agent roles" in container.argvs()


def test_every_orch_call_runs_in_the_clone(container, capsys):
    start(container, capsys)

    assert {call.cwd for call in container.calls()} == {str(container.clone)}


def test_autopilot_show_validates_in_the_clone_its_output_on_stderr_before_the_watcher(
        container, capsys):
    started = start(container, capsys)

    names = [type(event).__name__ + ":" + getattr(event, "argv", "") for event in container.events]
    assert names[-2:] == ["OrchCall:autopilot show", "Watched:"]
    assert ("orchestrator.autopilot.permission-mode bypassPermissions (global)" in started.err,
            started.out) == (True, "")


@pytest.mark.parametrize("refused", ["agent set implementer", "autopilot show", "agent roles",
                                     "agent clear"])
def test_a_refused_orch_call_exits_with_its_line_and_never_starts_the_watcher(
        container, capsys, refused):
    container.orch.refuse = refused

    started = start(container, capsys, ORCH_MODEL_IMPLEMENTER="opus", ORCH_MODEL="opus")

    assert (started.code != 0, container.watched()) == (True, [])
    assert "orch: refused " + refused in started.err


def test_a_refused_agent_roles_names_its_step(container, capsys):
    container.orch.refuse = "agent roles"

    assert "orch: autopilot settings: agent roles failed" in \
        orch_lines(start(container, capsys).err)


def test_a_refused_start_keeps_what_it_already_wrote(container, capsys):
    container.orch.refuse = "agent set"

    start(container, capsys, ORCH_MODEL="opus", ORCH_MODEL_LENS="low")

    assert container.cfg("orchestrator.autopilot.model") == "opus"


# The local keys a reused clone is seeded with that would shadow .env.
SHADOWS = [("orchestrator.autopilot.cap", "9"), ("orchestrator.autopilot.permission-mode", "plan"),
           ("orchestrator.autopilot.bogus", "x"), ("orchestrator.model.implementer", "opus"),
           ("orchestrator.effort.lens", "low"), ("user.name", "Stale"),
           ("user.email", "stale@example.com")]
JUNIE_KEY = ("orchestrator.junie.model.implementer", "keepme")


def shadowed(container):
    """The clone as a reused clone of REPO holding every SHADOWS key and
    Junie's key locally."""
    reused(container, "https://github.com/%s.git" % REPO)
    for key, value in SHADOWS + [JUNIE_KEY]:
        run_git(container.clone, "config", key, value)


def clone_config(container, *args):
    """git config <args> read in the clone, HOME the container's; None where
    the key is unset."""
    run = subprocess.run(["git", "-C", str(container.clone), "config", *args],
                         env=dict(os.environ, HOME=str(container.home)),
                         stdin=subprocess.DEVNULL, stdout=subprocess.PIPE)
    return run.stdout.decode().rstrip("\n") if run.returncode == 0 else None


def local(container, key):
    return clone_config(container, "--local", key)


def start_shadowed(container, capsys):
    shadowed(container)
    return start(container, capsys, ORCH_CAP="2", ORCH_GIT_NAME="Bot",
                 ORCH_GIT_EMAIL="bot@example.com", ORCH_PERMISSION_MODE=None)


def test_stale_local_keys_are_removed_junie_s_kept_and_the_start_succeeds(container, capsys):
    started = start_shadowed(container, capsys)

    assert started.code == 0
    assert ([local(container, key) for key, _ in SHADOWS], local(container, JUNIE_KEY[0])) == (
        [None] * len(SHADOWS), "keepme")


def test_with_stale_local_keys_gone_the_globals_follow_env(container, capsys):
    start_shadowed(container, capsys)

    assert (container.cfg("orchestrator.autopilot.cap"),
            container.cfg("orchestrator.autopilot.permission-mode")) == ("2", "bypassPermissions")
    assert [clone_config(container, key) for key in ("user.name", "user.email")] == [
        "Bot", "bot@example.com"]


def test_each_removed_local_key_warns_once_naming_its_value(container, capsys):
    started = start_shadowed(container, capsys)

    assert [line for line in orch_lines(started.err) if line.startswith("orch: removed local ")] \
        == ["orch: removed local %s (%s) - docker/.env is the one source of truth" % pair
            for pair in SHADOWS]


def test_a_removal_warning_trims_the_value_s_outer_blanks_as_bash_s_read_did(container, capsys):
    reused(container, "https://github.com/%s.git" % REPO)
    run_git(container.clone, "config", "user.name", " \t Spaced  out \t ")

    started = start(container, capsys)

    assert [line for line in orch_lines(started.err) if line.startswith("orch: removed local ")] \
        == ["orch: removed local user.name (Spaced  out) - docker/.env is the one source of truth"]


def test_the_removal_lines_come_before_the_autopilot_show_output(container, capsys):
    lines = start_shadowed(container, capsys).err.splitlines()

    last_removal = max(i for i, line in enumerate(lines) if line.startswith("orch: removed local "))
    assert last_removal < lines.index("orchestrator.autopilot.cap 2 (global)")


def test_the_removal_makes_no_agent_show_and_no_local_agent_clear(container, capsys):
    start_shadowed(container, capsys)

    assert [argv for argv in container.argvs() if argv.startswith("agent show")
            or argv.startswith("agent clear") and not argv.endswith(" --global")] == []


def test_no_shadowing_local_key_is_left_at_any_global_agent_write(container, capsys):
    left = []

    def count(argv):
        if argv.startswith(("agent set ", "agent clear ")):
            left.append(sum(local(container, key) is not None for key, _ in SHADOWS))

    container.orch.before = count

    start_shadowed(container, capsys)

    assert left == [0] * ROLE_CALLS


def test_the_global_agent_writes_precede_autopilot_show_and_the_watcher(container, capsys):
    start_shadowed(container, capsys)

    names = [getattr(event, "argv", "watch") for event in container.events]
    first_write = min(i for i, name in enumerate(names) if name.startswith("agent set")
                      or name.startswith("agent clear"))
    assert first_write < names.index("autopilot show") < names.index("watch")


def test_a_local_parallel_cap_is_removed_with_one_warning_naming_its_value(container, capsys):
    reused(container, "https://github.com/%s.git" % REPO)
    run_git(container.clone, "config", "orchestrator.parallel", "7")
    run_git(container.clone, "config", "orchestrator.parallelism", "keepme")

    started = start(container, capsys)

    assert (started.code, local(container, "orchestrator.parallel"),
            local(container, "orchestrator.parallelism")) == (0, None, "keepme")
    assert [line for line in orch_lines(started.err) if line.startswith("orch: removed local ")] \
        == ["orch: removed local orchestrator.parallel (7) - docker/.env is the one source of truth"]


def test_a_clean_clone_warns_of_no_removal(container, capsys):
    start(container, capsys)

    assert "removed local" not in start(container, capsys).err


def test_a_failed_local_removal_stops_the_start(container, capsys):
    shadowed(container)
    (container.clone / ".git" / "config.lock").mkdir()

    started = start(container, capsys)

    assert (started.code, orch_lines(started.err)[-1:], container.watched()) == (
        1, ["orch: autopilot settings: cannot remove local orchestrator.autopilot.cap"], [])


# --- the host id and 7. the watcher -----------------------------------------------


def host_id_file(container):
    return container.clone / ".orchestrator" / "autopilot" / "host-id"


def test_the_watcher_is_execed_in_the_clone_once(container, capsys):
    start(container, capsys)

    assert [(w.command, w.directory) for w in container.watched()] == [
        (["bash", str(container.stub), "autopilot", "watch"], str(container.clone))]


def test_a_first_start_writes_a_host_id_the_watcher_gets_as_orch_host_id(container, capsys):
    start(container, capsys)

    host_id = host_id_file(container).read_text()
    assert re.fullmatch(r"autopilot-[0-9a-f]{12}\n", host_id)
    assert container.watched()[0].host_id == host_id.rstrip("\n")


def test_a_later_start_reuses_the_host_id(container, capsys):
    start(container, capsys)
    first = host_id_file(container).read_text()

    start(container, capsys)

    assert (host_id_file(container).read_text(), container.watched()[-1].host_id) == (
        first, first.rstrip("\n"))


def test_an_empty_host_id_file_is_written_again(container, capsys):
    start(container, capsys)
    host_id_file(container).write_text("")

    start(container, capsys)

    assert re.fullmatch(r"autopilot-[0-9a-f]{12}\n", host_id_file(container).read_text())


def test_a_host_id_directory_that_cannot_be_created_is_refused(container, capsys):
    reused(container, "https://github.com/%s.git" % REPO)
    (container.clone / ".orchestrator").write_text("a file\n")

    started = start(container, capsys)

    assert (started.code, orch_lines(started.err)[-1:], container.watched()) == (
        1, ["orch: host id: cannot create %s" % host_id_file(container).parent], [])


def test_a_host_id_file_that_cannot_be_written_is_refused(container, capsys, tmp_path):
    reused(container, "https://github.com/%s.git" % REPO)
    host_id_file(container).parent.mkdir(parents=True)
    host_id_file(container).symlink_to(tmp_path / "nowhere" / "host-id")

    started = start(container, capsys)

    assert (started.code, orch_lines(started.err)[-1:], container.watched()) == (
        1, ["orch: host id: cannot write %s" % host_id_file(container)], [])


def test_a_host_id_file_holding_only_a_newline_is_refused_as_empty(container, capsys):
    reused(container, "https://github.com/%s.git" % REPO)
    host_id_file(container).parent.mkdir(parents=True)
    host_id_file(container).write_text("\n")

    started = start(container, capsys)

    assert (started.code, orch_lines(started.err)[-1:], container.watched()) == (
        1, ["orch: host id: %s is empty" % host_id_file(container)], [])


def test_a_start_leaves_the_caller_s_directory_and_environment_as_it_found_them(
        container, capsys):
    here, environ = os.getcwd(), dict(os.environ)

    start(container, capsys, ORCH_MODEL_IMPLEMENTER="opus")

    assert (os.getcwd(), dict(os.environ)) == (here, environ)


# --- the entry script and the image --------------------------------------------

PLUGIN_ROOT = Path(__file__).resolve().parents[3]
ENTRY = PLUGIN_ROOT / "scripts" / "orch_py" / "autopilot_container.py"
DOCKERFILE = PLUGIN_ROOT / "docker" / "Dockerfile"


def run_entry(env, cwd):
    """The entry script started as the image starts it, with <env>: the
    process, run to its end, and its pid."""
    process = subprocess.Popen([sys.executable, str(ENTRY)], env=env, cwd=str(cwd),
                               stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE)
    out, err = process.communicate(timeout=60)
    return out.decode(), err.decode(), process.returncode, process.pid


def test_the_entry_script_refuses_a_missing_environment_with_no_network(tmp_path):
    out, err, code, _ = run_entry({"PATH": os.environ["PATH"], "HOME": str(tmp_path)}, tmp_path)

    assert (out, err, code) == ("", "orch: environment: REPO is not set\n"
                                    "orch: environment: GH_TOKEN is not set\n"
                                    "orch: environment: neither CLAUDE_CODE_OAUTH_TOKEN nor"
                                    " ANTHROPIC_API_KEY is set\n", 1)


def test_the_entry_script_execs_the_watcher_as_its_own_process_in_the_clone(tmp_path, store):
    home = tmp_path / "home"
    home.mkdir()
    clone = tmp_path / "clone"
    stub, log = tmp_path / "orch.sh", tmp_path / "orch.sh.log"
    stub.write_text(STUB_ORCH_SH % log)
    env = {"PATH": os.environ["PATH"], "HOME": str(home), "GIT_TERMINAL_PROMPT": "0",
           "ORCH_GH_FAKE_STORE": str(store), "ORCH_SH": str(stub), "ORCH_CLONE_DIR": str(clone),
           "REPO": REPO, "GH_TOKEN": "tok", "CLAUDE_CODE_OAUTH_TOKEN": "oauth",
           "PYTHONDONTWRITEBYTECODE": "1"}

    _, err, code, pid = run_entry(env, tmp_path)

    host_id = (clone / ".orchestrator" / "autopilot" / "host-id").read_text().rstrip("\n")
    assert (code, log.read_text()) == (0, "pid=%d pwd=%s host=%s args=autopilot watch\n"
                                       % (pid, clone, host_id)), err


def test_the_image_starts_the_entry_script_with_python3_under_tini_and_the_script_exists():
    entrypoints = [line for line in DOCKERFILE.read_text().splitlines()
                   if line.startswith("ENTRYPOINT ")]

    assert [json.loads(line[len("ENTRYPOINT "):]) for line in entrypoints] == [
        ["/usr/bin/tini", "--",
         "python3", "/home/orch/orchestrator/scripts/orch_py/autopilot_container.py"]]
    assert ENTRY.is_file()


def test_the_image_installs_tini_on_its_base_apt_line_beside_python3():
    base = [line.split() for line in DOCKERFILE.read_text().splitlines()
            if "apt-get install" in line and "python3" in line.split()]

    assert [("tini" in words) for words in base] == [True]


@pytest.mark.parametrize("variable", ["CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC",
                                      "CLAUDE_CODE_DISABLE_FILE_CHECKPOINTING"])
def test_the_image_sets_each_lean_session_variable_on_a_line_of_its_own(variable):
    assert DOCKERFILE.read_text().splitlines().count("ENV %s=1" % variable) == 1


def test_the_image_build_reads_the_plugin_version_from_plugin_json_with_no_jq(tmp_path):
    # The build's version read, run by sh as the RUN step runs it, on a planted
    # copy of the build context, with no jq on PATH.
    reads = [line.strip().rstrip("\\").strip().rstrip(";")
             for line in DOCKERFILE.read_text().splitlines()
             if line.strip().startswith('version="$(')]
    source = tmp_path / "orchestrator-src"
    (source / ".claude-plugin").mkdir(parents=True)
    (source / ".claude-plugin" / "plugin.json").write_text(
        '{\n  "name": "orchestrator",\n  "version": "9.8.7"\n}\n')
    script = reads[0].replace("/home/orch/orchestrator-src", str(source))

    done = subprocess.run(["sh", "-c", '%s; printf "%%s" "$version"' % script],
                          env={"PATH": path_without(tmp_path, "jq")},
                          stdin=subprocess.DEVNULL, capture_output=True, text=True)

    assert (len(reads), done.stdout, done.returncode) == (1, "9.8.7", 0), done.stderr


@pytest.mark.skipif(not hasattr(sys, "stdlib_module_names"), reason="needs Python 3.10")
def test_the_entry_script_and_its_module_import_only_the_standard_library_and_orch():
    files = [ENTRY, PLUGIN_ROOT / "scripts" / "orch_py" / "orch" / "autopilot_container.py"]

    assert {path.name: sorted(imported_roots(path) - set(sys.stdlib_module_names) - {"orch"})
            for path in files} == {path.name: [] for path in files}
