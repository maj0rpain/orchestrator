"""The entry point of `python3 -m orch`: its interpreter check and the
standard-library-only runtime."""
from __future__ import annotations

import os
import signal
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import (CLAUDE, TICKET_PARENT, added, committed, died_of, fake, git_repo,
                      hold_flow, outcome, record_base, run_git, wt_path)
from orch import cli, ticket
from orch.common import exclude_orch_dirs
from orch.gh_fake import FakeStore
from orch.git import FakeGit, Git
from orch.help import HELP
from orch.__main__ import main

PACKAGE_ROOT = Path(__file__).resolve().parent.parent
# The file orch.sh execs: `python3 orch_entry.py <noun> ...`.
ENTRY_SCRIPT = PACKAGE_ROOT / "orch_entry.py"
# Every name the package entry routes: the converted nouns and health.
ROUTED_NAMES = sorted(set(cli.NOUNS) | {"health"})


def test_a_python_below_3_9_dies_before_doing_anything(monkeypatch, capsys):
    monkeypatch.setattr(sys, "version_info", (3, 8, 10, "final", 0))

    assert died_of(capsys, lambda: main(["issue", "fetch", "12"])) == (
        1, "",
        "orch: orch.sh issue needs python3 3.9 or newer (found 3.8.10)"
        " - run orch.sh doctor\n",
    )


@pytest.mark.parametrize("noun", ROUTED_NAMES)
def test_a_python_below_3_9_is_refused_naming_every_converted_noun(monkeypatch, capsys, noun):
    monkeypatch.setattr(sys, "version_info", (3, 8, 10, "final", 0))
    remedy = ("install it: brew install python3, or your platform's package manager"
              if noun in ("doctor", "health") else "run orch.sh doctor")

    assert died_of(capsys, lambda: main([noun])) == (
        1, "", "orch: orch.sh %s needs python3 3.9 or newer (found 3.8.10) - %s\n"
        % (noun, remedy))


def test_python_3_9_passes_the_check(monkeypatch, capsys):
    monkeypatch.setattr(sys, "version_info", (3, 9, 0, "final", 0))

    code, _, err = died_of(capsys, lambda: main(["no-such-noun"]))

    assert "needs python3" not in err
    assert code == 1


@pytest.mark.parametrize("argv", [["no-such-noun", "verb"], ["mp-skill", "to-spec"],
                                  ["suite-cost", "run", "--", "true"]],
                         ids=["no-such-noun", "mp-skill", "suite-cost"])
def test_an_unknown_noun_is_an_unknown_command(capsys, argv):
    """mp-skill and suite-cost were removed: they stay unknown commands."""
    assert died_of(capsys, lambda: main(argv)) == (
        1, "", "orch: unknown command: %s (run 'orch.sh help')\n" % argv[0]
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


OUTSIDE_A_CHECKOUT = [(noun,) for noun in ROUTED_NAMES] + [
    ("slug", "Some Text"), ("no-such-noun",), ()]


@pytest.mark.parametrize("argv", OUTSIDE_A_CHECKOUT,
                         ids=[" ".join(argv) or "no-noun" for argv in OUTSIDE_A_CHECKOUT])
def test_outside_a_checkout_every_noun_dies_before_it_runs(capsys, argv):
    assert died_of(capsys, lambda: cli.main(list(argv), git=FakeGit(toplevel=None), env={})) == (
        1, "", "orch: not inside a git repository (%s) - cd into the repo's checkout (its root"
        " or a worktree) and run orch.sh there; a mktemp path is for files, not the working"
        " directory\n" % os.getcwd())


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
        1, "", "orch: not inside a git repository (%s) - cd into the repo's checkout (its root"
        " or a worktree) and run orch.sh there; a mktemp path is for files, not the working"
        " directory\n" % gone)


@pytest.mark.parametrize("env", [{}, {"PWD": "gone"}], ids=["no-pwd", "relative-pwd"])
def test_from_a_removed_directory_without_an_absolute_pwd_the_line_names_a_stand_in(
        capsys, monkeypatch, tmp_path, env):
    removed_directory(monkeypatch, tmp_path)

    assert died_of(capsys, lambda: cli.main(["help"], git=Git(), env=env)) == (
        1, "", "orch: not inside a git repository (a deleted directory) - cd into the repo's"
        " checkout (its root or a worktree) and run orch.sh there; a mktemp path is for"
        " files, not the working directory\n")


def test_from_a_removed_directory_the_remedy_names_the_checkout_oldpwd_is_in(
        capsys, monkeypatch, tmp_path):
    checkout = tmp_path / "checkout"
    git_repo(checkout)
    gone = removed_directory(monkeypatch, tmp_path)
    env = {"PWD": gone, "OLDPWD": str(checkout)}

    assert died_of(capsys, lambda: cli.main(["help"], git=Git(), env=env)) == (
        1, "", "orch: not inside a git repository (%s) - cd into the checkout you came from,"
        " %s, and run orch.sh there; a mktemp path is for files, not the working directory\n"
        % (gone, os.path.realpath(str(checkout))))


@pytest.mark.parametrize("noun", ["state", "route"], ids=["sigpipe-noun", "other-noun"])
def test_a_noun_is_handed_its_arguments_and_the_checkout_root(monkeypatch, noun):
    """The root cli.main resolved reaches the noun it dispatches, through the
    SIGPIPE wrapper or directly: the fake toplevel, not the working
    directory."""
    calls = []
    monkeypatch.setitem(cli.NOUNS, noun, lambda argv, root: calls.append((argv, root)) or 0)

    assert cli.main([noun, "get", "x"], git=FakeGit(toplevel="/the/checkout"), env={}) == 0
    assert calls == [(["get", "x"], "/the/checkout")]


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


def test_a_noun_writing_into_a_closed_pipe_dies_of_sigpipe_silently(tmp_path):
    """bash's printf died of SIGPIPE on a pipe whose reader is gone: so does
    a noun this change converts, with no traceback and no flush warning on
    stderr."""
    git_repo(tmp_path)

    run = into_a_closed_pipe(tmp_path, "slug", "Some Text")

    assert (run.returncode, run.stderr) == (-signal.SIGPIPE, "")


def test_phase_writing_into_a_closed_pipe_dies_of_sigpipe_silently(tmp_path):
    """phase, converted after init, keeps bash printf's silent SIGPIPE death
    too."""
    git_repo(tmp_path)
    hold_flow(tmp_path, slug="x", phase="spec", issue=7)

    run = into_a_closed_pipe(tmp_path, "phase", "boundary")

    assert (run.returncode, run.stderr) == (-signal.SIGPIPE, "")


def test_help_writing_into_a_closed_pipe_dies_of_sigpipe_silently(tmp_path):
    """The help text is longer than a pipe holds, so its write fails mid-run,
    not at the final flush: help still dies silently of SIGPIPE."""
    git_repo(tmp_path)

    run = into_a_closed_pipe(tmp_path, "help")

    assert (run.returncode, run.stderr) == (-signal.SIGPIPE, "")


def test_a_long_handoff_section_writing_into_a_closed_pipe_dies_of_sigpipe_silently(tmp_path):
    """The section's body is longer than a pipe holds, so its write fails
    mid-run: handoff section still dies silently of SIGPIPE."""
    git_repo(tmp_path)
    handoff = tmp_path / "h.md"
    handoff.write_text("## Decisions\n" + "Use X, then Y.\n" * 20000)

    run = into_a_closed_pipe(tmp_path, "handoff", "section", str(handoff), "Decisions")

    assert (run.returncode, run.stderr) == (-signal.SIGPIPE, "")


def test_a_long_state_get_writing_into_a_closed_pipe_dies_of_sigpipe_silently(tmp_path):
    """The state file is longer than a pipe holds, so its write fails
    mid-run: state get still dies silently of SIGPIPE."""
    git_repo(tmp_path)
    hold_flow(tmp_path, slug="s" * 200000, phase="review")

    run = into_a_closed_pipe(tmp_path, "state", "get")

    assert (run.returncode, run.stderr) == (-signal.SIGPIPE, "")


def test_redo_writing_into_a_closed_pipe_dies_of_sigpipe_silently(tmp_path, monkeypatch):
    """redo review prints the new redo number, as bash's printf did, so a
    closed pipe ends it silently too - once the redo itself is done."""
    store = tmp_path / "store"
    store.mkdir()
    seed = FakeStore(str(store))
    seed.issue(21, "open")
    seed.pr(30, "open", "orch/21-redo", "main")
    root = tmp_path / "repo"
    git_repo(root, "https://github.com/acme/widgets.git")
    run_git(root, "commit", "-q", "--allow-empty", "-m", "first")
    run_git(root, "checkout", "-q", "-b", "orch/21-redo")
    hold_flow(root, slug="redo", phase="review", issue=21, branch="orch/21-redo", pr=30,
              iteration=1, budget=1)
    (root / ".orchestrator" / "review").mkdir()
    (root / ".orchestrator" / "review" / "iteration-01.md").write_text(
        "## Terminal state\nstop\n")
    monkeypatch.setenv("ORCH_GH_FAKE_STORE", str(store))

    run = into_a_closed_pipe(root, "redo", "review")

    assert (run.returncode, run.stderr) == (-signal.SIGPIPE, "")
    assert run_git(root, "branch", "--show-current") == "orch/21-redo-redo-1"


def spec_with_ticket(seed):
    """Spec issue #90 with one open sub-issue, #450."""
    for n in (90, 450):
        seed.issue(n, "open")
    seed.sub_issue(90, 450)


def published_into(root, seed, capsys):
    """A spec issue #50 and a body file to publish a ticket under it."""
    seed.issue(50, "open")
    seed.next_issue(100)
    body = root / ".." / "body.md"
    body.write_text("Build the thing.\n")
    return ["ticket", "publish", "50", "A ticket", str(body)]


def a_saved_report(root, seed, capsys):
    reports = root / ".orchestrator" / "reports"
    reports.mkdir(parents=True)
    (reports / "7.md").write_text("Ticket: #7\n")
    return ["ticket", "report", "show", "7"]


def a_merged_leftover(root, seed, capsys):
    """bash's reclaim of a reported ticket already merged: ticket #7 of spec
    #90, its worktree holding one commit, merged into the flow's branch, so
    reclaim prints a line for each of its close and removal."""
    seed.issue(90, "open")
    seed.issue(7, "open")
    seed.sub_issue(90, 7)
    committed(Path(added(capsys, 7)), {"t7.txt": "work 7\n"}, "t7.txt: work 7")
    exclude_orch_dirs(Git())
    hold_flow(root, phase="implement", branch=TICKET_PARENT, issue=90)
    a_saved_report(root, seed, capsys)
    assert ticket.run(["merge", "7"], str(root), gh=fake(seed), env=CLAUDE) == 0
    capsys.readouterr()
    return ["ticket", "reclaim", "90"]


def a_listed_worktree(root, seed, capsys):
    added(capsys, 7)
    return ["ticket-worktree", "list"]


TICKET_STDOUT_VERBS = {
    "ticket next": lambda root, seed, capsys: (spec_with_ticket(seed),
                                               ["ticket", "next", "90"])[1],
    "ticket list": lambda root, seed, capsys: (spec_with_ticket(seed),
                                               ["ticket", "list", "90"])[1],
    "ticket parent": lambda root, seed, capsys: (spec_with_ticket(seed),
                                                 ["ticket", "parent", "450"])[1],
    "ticket exists": lambda root, seed, capsys: (spec_with_ticket(seed),
                                                 ["ticket", "exists", "90"])[1],
    "ticket report show": a_saved_report,
    "ticket publish": published_into,
    "ticket reclaim": a_merged_leftover,
    "ticket-worktree list": a_listed_worktree,
}


@pytest.mark.parametrize("verb", sorted(TICKET_STDOUT_VERBS))
def test_a_ticket_verb_writing_into_a_closed_pipe_dies_of_sigpipe_silently(
        ticket_repo, seed, capsys, monkeypatch, verb):
    """Every ticket and ticket-worktree verb that prints to stdout ends a
    closed stdout pipe as bash's printf did: silently, of SIGPIPE. add's own
    test below checks it, with the checkout it still makes."""
    call = TICKET_STDOUT_VERBS[verb](ticket_repo, seed, capsys)
    monkeypatch.setenv("ORCH_GH_FAKE_STORE", seed.store)
    monkeypatch.setenv("GH_REPO", "acme/widgets")

    run = into_a_closed_pipe(ticket_repo, *call)

    assert (run.returncode, run.stderr) == (-signal.SIGPIPE, "")


def test_ticket_worktree_add_into_a_closed_pipe_still_checks_the_ticket_branch_out(
        ticket_repo, seed):
    run = into_a_closed_pipe(ticket_repo, "ticket-worktree", "add", "7")

    assert (run.returncode, run.stderr) == (-signal.SIGPIPE, "")
    assert run_git(wt_path(ticket_repo, 7), "branch", "--show-current") == TICKET_PARENT + "--t7"


def test_pr_comment_writing_into_a_closed_pipe_dies_of_sigpipe_silently(
        ticket_repo, seed, monkeypatch):
    """pr comment prints the PR number it posted on, as bash's printf did, so
    a closed stdout pipe ends it silently - once the comment is posted."""
    seed.pr(57, "open", TICKET_PARENT, "main")
    note = ticket_repo / ".." / "note.md"
    note.write_text("A note.\n")
    monkeypatch.setenv("ORCH_GH_FAKE_STORE", seed.store)
    monkeypatch.setenv("GH_REPO", "acme/widgets")

    run = into_a_closed_pipe(ticket_repo, "pr", "comment", str(note))

    assert (run.returncode, run.stderr) == (-signal.SIGPIPE, "")
    assert seed.pr_comments_of(57) == ["A note.\n"]


def test_review_path_writing_into_a_closed_pipe_dies_of_sigpipe_silently(tmp_path):
    """review path prints the record's path, as bash's printf did, so a closed
    stdout pipe ends it silently - once the review directory is made."""
    git_repo(tmp_path)
    hold_flow(tmp_path, slug="x", phase="review", issue=7, iteration=1)

    run = into_a_closed_pipe(tmp_path, "review", "path", "1")

    assert (run.returncode, run.stderr) == (-signal.SIGPIPE, "")
    assert (tmp_path / ".orchestrator" / "review").is_dir()


@pytest.mark.parametrize("noun", ["doctor", "health"])
def test_doctor_and_health_writing_into_a_closed_pipe_die_of_sigpipe_silently(
        tmp_path, seed, monkeypatch, noun):
    """`orch.sh doctor | head` ended silently as bash's printf did, under
    either spelling: so does the doctor noun's report."""
    git_repo(tmp_path, "https://github.com/acme/widgets.git")
    monkeypatch.setenv("ORCH_GH_FAKE_STORE", seed.store)

    run = into_a_closed_pipe(tmp_path, noun)

    assert (run.returncode, run.stderr) == (-signal.SIGPIPE, "")


def test_autopilot_writing_into_a_closed_pipe_dies_of_sigpipe_silently(tmp_path):
    """`orch.sh autopilot settings | head` ended silently as bash's printf
    did: so does the autopilot noun."""
    git_repo(tmp_path)

    run = into_a_closed_pipe(tmp_path, "autopilot", "settings")

    assert (run.returncode, run.stderr) == (-signal.SIGPIPE, "")


def test_branch_writing_into_a_closed_pipe_dies_of_sigpipe_silently(tmp_path):
    """`orch.sh branch base-sha | head` ended silently as bash's printf did:
    so does the branch noun."""
    git_repo(tmp_path)
    run_git(tmp_path, "commit", "-q", "--allow-empty", "-m", "first")
    run_git(tmp_path, "checkout", "-q", "-b", "quick/1-x")
    record_base(tmp_path, "quick/1-x", sha="a" * 40)

    run = into_a_closed_pipe(tmp_path, "branch", "base-sha")

    assert (run.returncode, run.stderr) == (-signal.SIGPIPE, "")


@pytest.mark.parametrize("call, origin", [
    (("repo", "show"), "https://github.com/acme/widgets.git"),
    (("default-branch",), None),
], ids=["repo", "default-branch"])
def test_repo_and_default_branch_writing_into_a_closed_pipe_die_of_sigpipe_silently(
        tmp_path, call, origin):
    """`orch.sh repo show | head` and `orch.sh default-branch | head` ended
    silently as bash's printf did: so do both nouns. default-branch
    runs with no origin, so it asks GitHub nothing."""
    git_repo(tmp_path, origin)

    run = into_a_closed_pipe(tmp_path, *call)

    assert (run.returncode, run.stderr) == (-signal.SIGPIPE, "")


def test_base_writing_into_a_closed_pipe_dies_of_sigpipe_silently(tmp_path):
    """`orch.sh base show | head` ended silently as bash's printf did: so
    does the base noun."""
    git_repo(tmp_path)
    run_git(tmp_path, "config", "orchestrator.base", "uat")

    run = into_a_closed_pipe(tmp_path, "base", "show")

    assert (run.returncode, run.stderr) == (-signal.SIGPIPE, "")


def test_a_noun_converted_earlier_keeps_its_flush_failure_on_a_closed_pipe(tmp_path):
    """A noun converted before init, slug, status, archive and help ends a
    closed stdout pipe as it always did: Python's failed flush at exit,
    status 120, never SIGPIPE."""
    git_repo(tmp_path)

    run = into_a_closed_pipe(tmp_path, "route", "show")

    assert (run.returncode, "BrokenPipeError" in run.stderr) == (120, True)
