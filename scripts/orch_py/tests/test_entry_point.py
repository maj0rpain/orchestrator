"""The entry point of `python3 -m orch`: its interpreter check and the
standard-library-only runtime."""
from __future__ import annotations

import os
import signal
import subprocess
import sys

import pytest

from conftest import (GENERIC_REMEDY, NOT_IN_A_REPOSITORY, PACKAGE_ROOT, died_of,
                      foreign_imports, fresh_loaded, git_repo, needs_stdlib_module_names,
                      outcome, plant_raising_modules)
from orch import cli, repo, review_pass, route, slug
from orch import help as help_noun
from orch.git import FakeGit, Git, GitFailure
from orch.help import HELP
from orch.__main__ import main

PLUGIN_ROOT = PACKAGE_ROOT.parent.parent
# The file orch.sh execs: `python3 orch_entry.py <noun> ...`.
ENTRY_SCRIPT = PACKAGE_ROOT / "orch_entry.py"
# Every name the package entry routes: the converted nouns and health.
ROUTED_NAMES = sorted(set(cli.NOUNS) | {"health"})


@pytest.mark.parametrize("noun, remedy", [
    ("issue", "run orch.sh doctor"),
    ("doctor", "install it: brew install python3, or your platform's package manager"),
    ("health", "install it: brew install python3, or your platform's package manager"),
], ids=["noun", "doctor", "health"])
def test_a_python_below_3_9_is_refused_naming_the_noun_and_remedy(monkeypatch, capsys, noun,
                                                                  remedy):
    monkeypatch.setattr(sys, "version_info", (3, 8, 10, "final", 0))

    assert died_of(capsys, lambda: main([noun, "fetch", "12"])) == (
        1, "", "orch: orch.sh %s needs python3 3.9 or newer (found 3.8.10) - %s\n"
        % (noun, remedy))


def test_python_3_9_passes_the_check(monkeypatch, capsys):
    monkeypatch.setattr(sys, "version_info", (3, 9, 0, "final", 0))

    code, _, err = died_of(capsys, lambda: main(["no-such-noun"]))

    assert "needs python3" not in err
    assert code == 1


def test_an_unknown_noun_is_an_unknown_command(capsys):
    assert died_of(capsys, lambda: main(["no-such-noun", "verb"])) == (
        1, "", "orch: unknown command: no-such-noun (run 'orch.sh help')\n"
    )


def bogus_row(line):
    """The table's rule: `--bogus`, dying exit 1 with the noun's own <line>."""
    return ["--bogus"], (1, "", "orch: %s\n" % line)


DOCTOR_BOGUS_ROW = bogus_row("unknown doctor flag: --bogus (want --env or --flow)")

# Each routed name, its arguments, and the (exit code, stdout, stderr) only
# its own module gives them in a checkout holding no flow. archive is the one
# exception: with no flow, the only line it reaches is the no-active-flow
# death every flow-needing noun shares, so its row proves it routes to a
# module that needs a flow, not to archive's own.
ROUTES = {
    "agent": bogus_row(
        "unknown agent op: --bogus (want set|show|clear|get|definition|sync|roles)"),
    "archive": (["stray"], (1, "", "orch: no active flow (.orchestrator/state.json not found)."
                                   " Run /orchestrator:start first.\n")),
    "audit": bogus_row(
        "usage: orch.sh audit begin <code|docs|tests>\n"
        "   or: orch.sh audit report <dir> <out.html>\n"
        "   or: orch.sh audit file --run <dir> <numbers>\n"
        "   or: orch.sh audit file <title> --category <bug|enhancement|documentation>"
        " --finding-file <f> --location <<file>:<line>|<file>:<start>-<end>> [--location ...]"),
    "autopilot": bogus_row(
        "unknown autopilot op: --bogus (want show|settings|active|rounds|budget|start|candidates"
        "|tick|watch|run|ask|answer|reenter|questions|reply|resume|sync|sync-finish|sync-dropped"
        "|sync-fail)"),
    "base": bogus_row("unknown base op: --bogus (want set|show|clear)"),
    "branch": bogus_row("unknown branch op: --bogus (want create|off|busy|base-sha|sync|retire)"),
    "breakdown": bogus_row("unknown breakdown op: --bogus (want publish|state)"),
    "default-branch": bogus_row("usage: orch.sh default-branch [--sha]"),
    "doctor": DOCTOR_BOGUS_ROW,
    "finding-triage": bogus_row("usage: orch.sh finding-triage <scan|apply|bundle> ..."),
    "glossary": (["--bogus"], (
        2, "", "orch: unknown glossary op: --bogus (want terms|show|match)\n")),
    "handoff": bogus_row("unknown handoff op: --bogus (want path|post|fetch|validate|section)"),
    "health": DOCTOR_BOGUS_ROW,
    "help": (["--bogus"], (0, HELP, "")),
    "init": ([], (1, "", "orch: usage: orch.sh init <slug> [--issue N]\n")),
    "issue": bogus_row("unknown issue op: --bogus (want fetch|update|comment|comments|publish"
                       "|triage|ready|next|labels|close)"),
    "parallel": bogus_row("unknown parallel op: --bogus (want show)"),
    "phase": bogus_row("unknown phase op: --bogus (want advance|boundary)"),
    "pr": bogus_row("unknown pr op: --bogus (want open|publish|release|comment|comments|fetch"
                    "|read|update|draft|ready)"),
    "redo": bogus_row("unknown redo op: --bogus (want review|spec)"),
    "repo": bogus_row("unknown repo op: --bogus (want show)"),
    "review": bogus_row("unknown review op: --bogus (want begin|path|file|known-items|standards"
                        "|ci|ci-log|rerun|ready|terminal|resume|retire)"),
    "review-pass": bogus_row("unknown review-pass op: --bogus (want begin|known-items)"),
    "route": bogus_row("unknown route op: --bogus (want show)"),
    "side-checkout": bogus_row(
        "unknown side-checkout op: --bogus (want add|list|remove|prune|issue)"),
    "slug": ([], (1, "", "orch: usage: orch.sh slug <text>\n")),
    "spec": (["round", "x"], (2, "", "orch: usage: orch.sh spec round\n")),
    "spec-review": bogus_row(
        "unknown spec-review op: --bogus (want begin|check|apply|wait|prompt)"),
    "state": bogus_row("unknown state op: --bogus (want get|set)"),
    "status": (["stray"], (
        0, "No active flow. Run /orchestrator:start from an approved plan.\n", "")),
    "ticket": bogus_row("unknown ticket op: --bogus (want publish|next|list|close|reset|parent"
                        "|exists|retire|report|block|unblock|merge|reclaim)"),
    "ticket-worktree": bogus_row("unknown ticket-worktree op: --bogus (want add|list|remove)"),
    "verification": bogus_row("usage: orch.sh verification run <command> | stop <checkout>"),
}


@pytest.fixture(scope="module")
def flow_less_checkout(tmp_path_factory):
    """A scratch repository holding no flow, built once for the module: its
    path. No routing row writes into it."""
    root = tmp_path_factory.mktemp("flow-less")
    git_repo(root)
    return root


@pytest.mark.parametrize("noun", ROUTED_NAMES)
def test_every_routed_noun_reaches_its_own_module(flow_less_checkout, monkeypatch, capsys,
                                                  noun):
    """Run in a scratch repository, so no flow in the real checkout changes
    what a noun prints, on Claude Code, the host whose commands the lines
    name."""
    monkeypatch.chdir(flow_less_checkout)
    monkeypatch.setenv("ORCHESTRATOR_HOST", "claude")
    argv, expected = ROUTES[noun]

    assert outcome(capsys, lambda: main([noun, *argv])) == expected


@pytest.mark.parametrize("argv", [
    [], ["help"], ["-h"], ["--help"],
], ids=["bare", "help", "-h", "--help"])
def test_every_help_spelling_prints_help(capsys, argv):
    assert cli.main(argv, git=FakeGit(toplevel="/the/checkout"), env={}) == 0
    assert capsys.readouterr() == (HELP, "")


@pytest.mark.parametrize("argv", [("status",), ("no-such-noun",), ()],
                         ids=["noun", "unknown-noun", "no-noun"])
def test_outside_a_checkout_every_noun_dies_before_it_runs(capsys, argv):
    assert died_of(capsys, lambda: cli.main(list(argv), git=FakeGit(toplevel=None), env={})) == (
        1, "", NOT_IN_A_REPOSITORY % (os.getcwd(), GENERIC_REMEDY))


# The line every noun dies with when git cannot start, its reason to fill in.
COULD_NOT_START_DEATH = "orch: git could not be started (%s) - install git and put it on PATH\n"


def git_failing_root_read(code, stderr, **state):
    """A FakeGit whose root read answers status <code> and <stderr>."""
    fake = FakeGit(**state)
    fake.seed("toplevel_read", answer=GitFailure(code, stderr))
    return fake


@pytest.mark.parametrize("argv", [("status",), ("no-such-noun",), ()],
                         ids=["noun", "unknown-noun", "no-noun"])
def test_a_git_that_cannot_start_dies_naming_its_reason_and_the_install_remedy(capsys, argv):
    git = git_failing_root_read(127, "git could not be started (No such file or directory)\n",
                                toplevel="/the/checkout")

    assert died_of(capsys, lambda: cli.main(list(argv), git=git, env={})) == (
        1, "", COULD_NOT_START_DEATH % "No such file or directory")


@pytest.mark.parametrize("stderr, reason", [
    ("\n  sh: 1: git-real: not found  \nsecond\n", "sh: 1: git-real: not found"),
    ("", "exit status 127"),
], ids=["shim-line", "no-stderr"])
def test_a_git_exiting_127_on_its_own_dies_naming_its_first_line_or_its_status(
        capsys, stderr, reason):
    git = git_failing_root_read(127, stderr)

    assert died_of(capsys, lambda: cli.main(["help"], git=git, env={})) == (
        1, "", COULD_NOT_START_DEATH % reason)


def test_a_root_read_refused_outside_a_checkout_keeps_the_line_and_oldpwd_remedy(capsys):
    git = git_failing_root_read(128, "fatal: not a git repository\n",
                                checkouts={"/came/from": "/came/from"})

    assert died_of(capsys, lambda: cli.main(["help"], git=git, env={"OLDPWD": "/came/from"})) == (
        1, "", NOT_IN_A_REPOSITORY % (os.getcwd(), "the checkout you came from, /came/from,"))


def test_the_real_adapter_with_no_git_on_path_dies_naming_the_reason(capsys, tmp_path):
    git = Git(env=dict(os.environ, PATH=str(tmp_path)))

    assert died_of(capsys, lambda: cli.main(["help"], git=git, env={})) == (
        1, "", COULD_NOT_START_DEATH % "No such file or directory")


def removed_directory(monkeypatch, tmp_path):
    """A directory under <tmp_path> this process changed into and then
    removed: its path."""
    gone = tmp_path / "gone"
    gone.mkdir()
    monkeypatch.chdir(gone)
    gone.rmdir()
    return str(gone)


def test_from_a_removed_directory_names_pwd_or_stand_in_and_oldpwd_checkout(
        capsys, monkeypatch, tmp_path):
    checkout = tmp_path / "checkout"
    git_repo(checkout)
    gone = removed_directory(monkeypatch, tmp_path)

    assert died_of(capsys, lambda: cli.main(["help"], git=Git(), env={"PWD": gone})) == (
        1, "", NOT_IN_A_REPOSITORY % (gone, GENERIC_REMEDY))
    assert died_of(capsys, lambda: cli.main(["help"], git=Git(), env={"PWD": "gone"})) == (
        1, "", NOT_IN_A_REPOSITORY % ("a deleted directory", GENERIC_REMEDY))
    assert died_of(capsys, lambda: cli.main(["help"], git=Git(),
                                            env={"PWD": gone, "OLDPWD": str(checkout)})) == (
        1, "", NOT_IN_A_REPOSITORY % (gone, "the checkout you came from, %s,"
                                      % os.path.realpath(str(checkout))))


@pytest.mark.parametrize("sigpipe", [True, False], ids=["sigpipe-row", "other-row"])
def test_a_noun_is_handed_its_arguments_and_the_checkout_root(monkeypatch, sigpipe):
    """The root cli.main resolved reaches a noun whose row is not on the run
    context, through the SIGPIPE wrapper or directly, by the row's
    <sigpipe>: the fake toplevel, not the working directory. Every noun has
    moved, so repo's row stands in, flipped off the context."""
    monkeypatch.setitem(cli.NOUNS, "repo", cli.NOUNS["repo"]._replace(sigpipe=sigpipe,
                                                                      takes_context=False))
    calls = []
    monkeypatch.setattr(repo, "run", lambda argv, root: calls.append((argv, root)) or 0)

    assert cli.main(["repo", "get", "x"], git=FakeGit(toplevel="/the/checkout"), env={}) == 0
    assert calls == [(["get", "x"], "/the/checkout")]


def checkout_with_subdirectory(tmp_path):
    """A real repository under <tmp_path> holding the directory sub/: its
    top, as git names it, and that subdirectory."""
    top = tmp_path / "checkout"
    git_repo(top)
    (top / "sub").mkdir()
    return os.path.realpath(str(top)), str(top / "sub")


def test_a_run_context_made_with_nothing_handed_is_the_real_adapter_bound_at_the_top(
        monkeypatch, tmp_path):
    top, sub = checkout_with_subdirectory(tmp_path)
    monkeypatch.chdir(sub)

    context = cli.run_context()
    monkeypatch.chdir(tmp_path)

    assert isinstance(context.git, Git)
    assert context.env is os.environ
    assert (context.root, context.git.toplevel()) == (top, top)


def test_a_run_context_resolves_its_root_through_the_adapter_and_keeps_the_environment():
    env = {"PWD": "/elsewhere"}

    context = cli.run_context(FakeGit(toplevel="/the/checkout"), env)

    assert (context.root, context.git.toplevel(), context.env) == (
        "/the/checkout", "/the/checkout", env)


def test_a_run_context_handed_a_root_binds_the_adapter_there(monkeypatch, tmp_path):
    top, _ = checkout_with_subdirectory(tmp_path)
    monkeypatch.chdir(tmp_path)

    context = cli.run_context(Git(), {}, top)

    assert (context.root, context.git.toplevel()) == (top, top)


def captured_entry(monkeypatch, module):
    """<module>'s entry replaced by one recording each (argv, context) it is
    handed: the list it records into."""
    calls = []
    monkeypatch.setattr(module, "run", lambda argv, context: calls.append((argv, context)) or 0)
    return calls


@pytest.mark.parametrize("noun, module", [("slug", slug), ("help", help_noun),
                                         ("route", route), ("review-pass", review_pass)])
@pytest.mark.parametrize("sigpipe", [True, False], ids=["sigpipe-row", "other-row"])
def test_a_moved_noun_is_handed_its_arguments_and_a_context_bound_at_the_root(
        monkeypatch, tmp_path, noun, module, sigpipe):
    """Through the closed-pipe wrapper or without it, by the row's
    <sigpipe>: the root the fake resolves, its adapter answering there."""
    monkeypatch.setitem(cli.NOUNS, noun, cli.NOUNS[noun]._replace(sigpipe=sigpipe))
    calls = captured_entry(monkeypatch, module)
    env = {}

    assert cli.main([noun, "a", "b"], git=FakeGit(toplevel="/the/checkout"), env=env) == 0
    [(argv, context)] = calls
    assert (argv, context.root, context.git.toplevel(), context.env) == (
        ["a", "b"], "/the/checkout", "/the/checkout", env)


def test_run_from_a_subdirectory_main_hands_a_context_at_the_checkout_top(monkeypatch, tmp_path):
    top, sub = checkout_with_subdirectory(tmp_path)
    monkeypatch.chdir(sub)
    calls = captured_entry(monkeypatch, slug)

    assert cli.main(["slug", "x"]) == 0
    monkeypatch.chdir(tmp_path)
    [(_, context)] = calls
    assert (context.root, context.git.toplevel()) == (top, top)


# Imports orch.cli, building its noun table.
IMPORTS_CLI = """
from orch import cli
"""


def test_building_the_noun_table_loads_no_noun_module():
    noun_modules = sorted({row.module for row in cli.NOUNS.values()})

    assert fresh_loaded(IMPORTS_CLI, watched=noun_modules) == ("", [])


def test_every_module_imports_with_site_packages_disabled():
    script = (
        "import sys\n"
        "sys.path.insert(0, sys.argv.pop(1))\n"
        "import importlib, pkgutil, orch\n"
        "for m in pkgutil.walk_packages(orch.__path__, 'orch.'):\n"
        "    importlib.import_module(m.name)\n"
        "print('imported')\n"
    )
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")

    run = subprocess.run(
        [sys.executable, "-S", "-c", script, str(PACKAGE_ROOT)],
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        universal_newlines=True,
        timeout=30,
    )

    assert (run.returncode, run.stdout, run.stderr) == (0, "imported\n", "")


@needs_stdlib_module_names
def test_standalone_entry_scripts_import_only_the_standard_library_and_orch():
    scripts = PLUGIN_ROOT / "scripts"
    entries = [
        scripts / "autopilot-up.py",
        scripts / "version-bump.py",
        scripts / "test" / "docs_lint.py",
        scripts / "dev" / "width.py",
        scripts / "dev" / "hook-edit-width.py",
        scripts / "dev" / "lens-bench.py",
        PACKAGE_ROOT / "hook.py",
        PACKAGE_ROOT / "autopilot_container.py",
        ENTRY_SCRIPT,
    ]
    assert foreign_imports(entries) == {}


def entry_help(cwd, **env):
    """The entry script run as orch.sh runs it, `python3 -S orch_entry.py
    help`, in <cwd>, with <env> added to the test's environment: its stdout,
    stderr and exit status."""
    run = subprocess.run(
        [sys.executable, "-S", str(ENTRY_SCRIPT), "help"],
        cwd=str(cwd), env=dict(os.environ, HOME=str(cwd), PYTHONDONTWRITEBYTECODE="1", **env),
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        universal_newlines=True, timeout=30,
    )
    return run.stdout, run.stderr, run.returncode


def test_with_pythonsafepath_set_help_runs_as_without_it_shadowed_by_nothing(tmp_path):
    git_repo(tmp_path)
    plant_raising_modules(tmp_path)

    assert entry_help(tmp_path, PYTHONSAFEPATH="1") == entry_help(tmp_path) == (HELP, "", 0)


def into_a_closed_pipe(cwd, *call):
    """The entry script run with <call> in <cwd>, as orch.sh runs it, its
    stdout a pipe whose reader is already gone: the completed process."""
    reader, writer = os.pipe()
    os.close(reader)
    try:
        return subprocess.run(
            [sys.executable, str(ENTRY_SCRIPT), *call],
            cwd=str(cwd), env=dict(os.environ, HOME=str(cwd)),
            stdin=subprocess.DEVNULL, stdout=writer, stderr=subprocess.PIPE,
            universal_newlines=True, timeout=30,
        )
    finally:
        os.close(writer)


@pytest.mark.parametrize("call", [("slug", "Some Text"), ("help",)],
                         ids=["exit-flush", "mid-write"])
def test_a_sigpipe_noun_writing_into_a_closed_pipe_dies_of_sigpipe_silently(tmp_path, call):
    """Nouns wrapped by _sigpipe_as_bash die silently of SIGPIPE on a closed
    stdout pipe, both on exit flush (short output) and mid-write (long output)."""
    git_repo(tmp_path)

    run = into_a_closed_pipe(tmp_path, *call)

    assert (run.returncode, run.stderr) == (-signal.SIGPIPE, "")
