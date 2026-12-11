"""The entry point of `python3 -m orch`: its interpreter check and the
standard-library-only runtime."""
from __future__ import annotations

import importlib
import os
import signal
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import (GENERIC_REMEDY, NOT_IN_A_REPOSITORY, died_of, foreign_imports,
                      git_repo, needs_stdlib_module_names, outcome)
from orch import cli, route, state
from orch.git import FakeGit, Git
from orch.help import HELP
from orch.__main__ import main

PACKAGE_ROOT = Path(__file__).resolve().parent.parent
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
    # bash's ${1:-help} ran help for an empty first argument too.
    [""], ["", "status"],
], ids=["bare", "help", "-h", "--help", "empty-alone", "empty-with-arguments"])
def test_every_help_spelling_prints_help(capsys, argv):
    assert cli.main(argv, git=FakeGit(toplevel="/the/checkout"), env={}) == 0
    assert capsys.readouterr() == (HELP, "")


@pytest.mark.parametrize("argv", [[], [""]], ids=["no-noun", "empty-noun"])
def test_a_python_below_3_9_refuses_a_run_naming_no_noun_as_help(monkeypatch, capsys, argv):
    monkeypatch.setattr(sys, "version_info", (3, 8, 10, "final", 0))

    assert died_of(capsys, lambda: main(argv)) == (
        1, "", "orch: orch.sh help needs python3 3.9 or newer (found 3.8.10)"
        " - run orch.sh doctor\n")


@pytest.mark.parametrize("argv", [("status",), ("no-such-noun",), ()],
                         ids=["noun", "unknown-noun", "no-noun"])
def test_outside_a_checkout_every_noun_dies_before_it_runs(capsys, argv):
    assert died_of(capsys, lambda: cli.main(list(argv), git=FakeGit(toplevel=None), env={})) == (
        1, "", NOT_IN_A_REPOSITORY % (os.getcwd(), GENERIC_REMEDY))


def removed_directory(monkeypatch, tmp_path):
    """A directory under <tmp_path> this process changed into and then
    removed: its path."""
    gone = tmp_path / "gone"
    gone.mkdir()
    monkeypatch.chdir(gone)
    gone.rmdir()
    return str(gone)


def test_from_a_removed_directory_the_line_names_it_as_pwd_does(capsys, monkeypatch, tmp_path):
    gone = removed_directory(monkeypatch, tmp_path)

    assert died_of(capsys, lambda: cli.main(["help"], git=Git(), env={"PWD": gone})) == (
        1, "", NOT_IN_A_REPOSITORY % (gone, GENERIC_REMEDY))


@pytest.mark.parametrize("env", [{}, {"PWD": "gone"}], ids=["no-pwd", "relative-pwd"])
def test_from_a_removed_directory_without_an_absolute_pwd_the_line_names_a_stand_in(
        capsys, monkeypatch, tmp_path, env):
    removed_directory(monkeypatch, tmp_path)

    assert died_of(capsys, lambda: cli.main(["help"], git=Git(), env=env)) == (
        1, "", NOT_IN_A_REPOSITORY % ("a deleted directory", GENERIC_REMEDY))


def test_from_a_removed_directory_the_remedy_names_the_checkout_oldpwd_is_in(
        capsys, monkeypatch, tmp_path):
    checkout = tmp_path / "checkout"
    git_repo(checkout)
    gone = removed_directory(monkeypatch, tmp_path)
    env = {"PWD": gone, "OLDPWD": str(checkout)}

    assert died_of(capsys, lambda: cli.main(["help"], git=Git(), env=env)) == (
        1, "", NOT_IN_A_REPOSITORY % (gone, "the checkout you came from, %s,"
                                      % os.path.realpath(str(checkout))))


@pytest.mark.parametrize("noun, module", [("state", state), ("route", route)],
                         ids=["sigpipe-noun", "other-noun"])
def test_a_noun_is_handed_its_arguments_and_the_checkout_root(monkeypatch, noun, module):
    """The root cli.main resolved reaches the noun it dispatches, through the
    SIGPIPE wrapper or directly: the fake toplevel, not the working
    directory."""
    calls = []
    monkeypatch.setattr(module, "run", lambda argv, root: calls.append((argv, root)) or 0)

    assert cli.main([noun, "get", "x"], git=FakeGit(toplevel="/the/checkout"), env={}) == 0
    assert calls == [(["get", "x"], "/the/checkout")]


def test_a_noun_row_states_its_module_and_sigpipe_with_no_sigpipe_default():
    assert cli.Noun._fields == ("module", "sigpipe", "entry", "takes_root")
    assert "sigpipe" not in cli.Noun._field_defaults


def test_the_nouns_converted_with_init_and_after_die_silently_of_sigpipe():
    """Each noun keeps the closed-pipe end it had: the silent SIGPIPE death
    for these, the flush failure for the nouns converted before init."""
    assert {noun for noun, row in cli.NOUNS.items() if row.sigpipe} == {
        "init", "slug", "status", "archive", "help", "phase", "handoff", "redo", "ticket",
        "ticket-worktree", "pr", "review", "doctor", "autopilot", "side-checkout", "branch",
        "repo", "default-branch", "base", "state"}


@pytest.mark.parametrize("noun", sorted(cli.NOUNS))
def test_every_noun_row_resolves_to_a_callable_entry(noun):
    row = cli.NOUNS[noun]

    assert callable(getattr(importlib.import_module(row.module), row.entry))


def test_only_slug_and_help_take_no_checkout_root():
    assert {noun for noun, row in cli.NOUNS.items() if not row.takes_root} == {"slug", "help"}


# Imports orch.cli from the package under argv[1], then prints each noun
# module of its table already loaded.
LOADED_NOUN_MODULES = """
import sys
sys.path.insert(0, sys.argv[1])
from orch import cli
print(sorted({row.module for row in cli.NOUNS.values()} & set(sys.modules)))
"""


def test_building_the_noun_table_loads_no_noun_module():
    loaded = subprocess.run([sys.executable, "-I", "-c", LOADED_NOUN_MODULES, str(PACKAGE_ROOT)],
                            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            universal_newlines=True, check=True, timeout=30)

    assert loaded.stdout == "[]\n"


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
