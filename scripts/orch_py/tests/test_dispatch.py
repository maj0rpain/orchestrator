"""orch.sh end to end, run through a real bash and python3: its python3
refusal and its handoff of every argument to the orch package, run as
`python3 -m orch` would be, through the entry script orch_entry.py (ADR-0067) -
the exit status passed through, the PATH python3 with site-packages disabled, a
caller's directory shadowing nothing, PYTHONPATH and a plugin root holding a
colon, a symlinked install. Each noun's own behaviour is asserted in-process in
its own test module, and test_entry_point.py routes every noun; the few checks
here that need a real process ride on a noun: a real git history and a live
verification run stopped. Each orch.sh run is against a fake store seeded in
the layout orch.gh_fake's module docstring states, with ORCH_GH_FAKE_STORE set,
in a checkout under tmp_path."""
from __future__ import annotations

import os
import signal
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import (
    GLOBAL_CONFIG,
    VERIFICATION_KNOBS,
    committed,
    git_repo,
    gone,
    origin_clone,
    path_without,
    plant_raising_modules,
    run_git,
    until,
    verification_records,
    verification_store,
)

SCRIPTS = Path(__file__).resolve().parents[2]


@pytest.fixture
def repo(tmp_path):
    """A repository at tmp_path/repo pinned to a GitHub origin."""
    root = tmp_path / "repo"
    git_repo(root, "https://github.com/acme/widgets.git")
    return root


@pytest.fixture(scope="module")
def no_python3_path(tmp_path_factory, real_gh_guard):
    """The test PATH with no python3 on it, built once for the module: its
    commands depend only on the process PATH, and no test writes into its
    link directories. _base_clean_env has already put the real-gh guard's
    bin first on PATH; it is put first again here only for when an earlier
    test left PATH changed, since clean_env restores PATH in each test's own
    setup, after the module's fixtures are built."""
    return "%s%s%s" % (real_gh_guard / "bin", os.pathsep,
                       path_without(tmp_path_factory.mktemp("no-python3"), "python3"))


def bash_run(tmp_path, cwd, argv, path=None, knobs=None, unset=()):
    """bash <argv> run in <cwd>, HOME tmp_path, PATH <path> (the test's own
    when None), with the variables <knobs> set and those named in <unset>
    unset: its stdout, stderr and exit code."""
    env = dict(os.environ, HOME=str(tmp_path), PYTHONDONTWRITEBYTECODE="1", **(knobs or {}))
    for name in unset:
        env.pop(name, None)
    if path is not None:
        env["PATH"] = path
    run = subprocess.run(
        ["/bin/bash", *argv],
        cwd=str(cwd), env=env, stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        timeout=30,
    )
    return run.stdout.decode(), (run.stderr or b"").decode(), run.returncode


def orch_sh(tmp_path, cwd, seed, *args, path=None, knobs=None, unset=(), script=None):
    """`orch.sh <args>` run by bash_run on <seed>'s store. <script> overrides
    the orch.sh path (e.g. a symlinked install)."""
    return bash_run(
        tmp_path, cwd, [str(SCRIPTS / "orch.sh" if script is None else script), *args],
        path=path, knobs={"ORCH_GH_FAKE_STORE": seed.store, **(knobs or {})}, unset=unset,
    )


def test_issue_ready_exits_2_when_github_cannot_answer(tmp_path, repo, seed):
    seed.issue(12, "open", "ready-for-agent")
    seed.fail("adapter_issue_state_labels", "HTTP 502: Bad Gateway")

    assert orch_sh(tmp_path, repo, seed, "issue", "ready", "12") == (
        "", "orch: gh could not read issue #12: HTTP 502: Bad Gateway\n", 2)


def test_a_converted_verb_dies_before_doing_anything_without_python3(
        tmp_path, repo, seed, no_python3_path):
    seed.issue(12, "open")
    note = tmp_path / "note.md"
    note.write_text("A note.\n")

    answer = orch_sh(tmp_path, repo, seed, "issue", "comment", "12", str(note),
                     path=no_python3_path)

    assert answer == ("", "orch: orch.sh issue needs python3 3.9 or newer (found none)"
                          " - run orch.sh doctor\n", 1)
    assert seed.comments_of(12) == []


def python3_on_path(tmp_path, name, body):
    """A python3 in tmp_path/<name>, a `#!/bin/sh` script running body, first
    on PATH: that PATH."""
    shim_dir = tmp_path / name
    shim_dir.mkdir(exist_ok=True)
    shim = shim_dir / "python3"
    shim.write_text("#!/bin/sh\n" + body)
    shim.chmod(0o755)
    return "%s%s%s" % (shim_dir, os.pathsep, os.environ["PATH"])


def python3_shim(tmp_path):
    """A python3 first on PATH that logs `ran` to tmp_path/shim.log and runs
    this interpreter with site-packages disabled: that PATH."""
    return python3_on_path(tmp_path, "python3-S", 'echo ran >>"%s"\nexec "%s" -S "$@"\n'
                           % (tmp_path / "shim.log", sys.executable))


def test_a_converted_verb_runs_with_site_packages_disabled(tmp_path, repo, seed):
    path = python3_shim(tmp_path)
    seed.issue(12, "open", "ready-for-agent")

    answer = orch_sh(tmp_path, repo, seed, "issue", "ready", "12", path=path)

    assert answer == ("", "", 0)
    assert (tmp_path / "shim.log").read_text() == "ran\n"


def test_a_module_file_in_the_callers_directory_shadows_nothing(tmp_path, repo, seed):
    plant_raising_modules(repo)

    assert orch_sh(tmp_path, repo, seed, "issue", "labels") == (
        "", "orch: usage: orch.sh issue labels <n>...\n", 1)


# --- finding-triage ----------------------------------------------------------


def test_finding_triage_scan_reads_a_real_history_fetched_from_a_bare_origin(tmp_path, seed):
    origin, clone = tmp_path / "origin.git", tmp_path / "repo"
    origin_clone(origin, clone)

    def commit(text, message):
        sha = committed(clone, {"src/app.sh": text}, message)
        run_git(clone, "push", "-q", "origin", "HEAD:refs/heads/main")
        return sha

    run_git(clone, "checkout", "-q", "-B", "main")
    filed = commit("one\ntwo\nthree\nfour\n", "reviewed")
    fix = commit("one\ntwo, fixed\nthree\nfour\n", "fix line 2")
    for n, line in ((3, 2), (4, 4)):
        seed.issue(n, "open", "review:nit", "needs-triage")
        seed.body(n, "**Location:** `src/app.sh:%d` at %s\n\n"
                     "**PR:** https://github.com/acme/widgets/pull/7\n" % (line, filed[:10]))

    assert orch_sh(tmp_path, clone, seed, "finding-triage", "scan") == ("".join([
        "3\t7\tsrc/app.sh:2\tchanged\t%s\tneeds-triage\n" % fix,
        "4\t7\tsrc/app.sh:4\tunchanged\t-\tneeds-triage\n",
    ]), "", 0)


# --- verification ------------------------------------------------------------


def test_verification_run_hands_the_command_the_pythonpath_orch_sh_was_given(
        tmp_path, repo, seed):
    committed(repo, {"README.md": "readme\n"}, "first")
    knobs = dict(VERIFICATION_KNOBS, PYTHONPATH="/the/caller/s/path")

    answer = orch_sh(tmp_path, repo, seed, "verification", "run",
                     'echo "${PYTHONPATH-unset}"', knobs=knobs)

    assert answer == ("/the/caller/s/path\n", "", 0)


def colon_install(tmp_path):
    """orch.sh at a plugin root whose path holds a colon, the separator
    PYTHONPATH splits on: a symlink to this plugin, kept unresolved as the
    plugin root orch.sh works out."""
    root = tmp_path / "plugins" / "c:olon"
    root.parent.mkdir()
    root.symlink_to(SCRIPTS.parent)
    return root / "scripts" / "orch.sh"


def test_verification_run_starts_its_runner_from_a_plugin_root_holding_a_colon(
        tmp_path, repo, seed):
    committed(repo, {"README.md": "readme\n"}, "first")

    answer = orch_sh(tmp_path, repo, seed, "verification", "run",
                     'echo "${PYTHONPATH-unset}"', knobs=VERIFICATION_KNOBS,
                     unset=["PYTHONPATH"], script=colon_install(tmp_path))

    assert answer == ("unset\n", "", 0)


def test_verification_stop_stops_a_live_run_through_the_dispatch(tmp_path, repo, seed):
    committed(repo, {"README.md": "readme\n"}, "first")
    going = orch_sh(tmp_path, repo, seed, "verification", "run", "sleep 30",
                    knobs=dict(VERIFICATION_KNOBS, ORCH_WAIT_BLOCK="0.3"))
    record, = verification_records(repo)
    group = int((verification_store(repo) / record / "pid").read_text().split()[0])
    try:
        answer = orch_sh(tmp_path, repo, seed, "verification", "stop", str(repo),
                         knobs=VERIFICATION_KNOBS)

        assert going == ("", "orch: still running after 0.3s - run the same command again\n", 75)
        assert answer == ("", "", 0)
        assert until(lambda: gone(group))
        assert verification_records(repo) == []
    finally:
        try:
            os.killpg(group, signal.SIGKILL)
        except ProcessLookupError:
            pass


# --- agent --------------------------------------------------------------------


def git_config(tmp_path, repo, *args):
    """`git config <args>` in <repo>, HOME tmp_path, as orch_sh runs."""
    env = dict(os.environ, HOME=str(tmp_path))
    for name in GLOBAL_CONFIG:
        env.pop(name, None)
    run_git(repo, "config", *args, env=env)


def test_agent_sync_resolves_the_default_plugin_root_through_a_symlinked_install(
        tmp_path, repo, seed):
    # Install directory with symlinked scripts/ and no local agents/ proves
    # default_plugin_root follows symlinks back to the real plugin root.
    install = tmp_path / "symlinked-install"
    install.mkdir()
    (install / "scripts").symlink_to(SCRIPTS)
    git_config(tmp_path, repo, "orchestrator.junie.model.implementer", "claude-sonnet-4-5")

    answer = orch_sh(tmp_path, repo, seed, "agent", "sync",
                     path=python3_shim(tmp_path), unset=GLOBAL_CONFIG,
                     script=install / "scripts" / "orch.sh")

    assert answer == ("", "", 0)
    copy = repo / ".junie" / "agents" / "orch-implementer.md"
    assert copy.is_file()
    text = copy.read_text()
    assert text.startswith("---\n# written by orch.sh agent sync\nmodel: claude-sonnet-4-5\n")
    assert "name: orch-implementer\n" in text
    assert (tmp_path / "shim.log").read_text() == "ran\n"
