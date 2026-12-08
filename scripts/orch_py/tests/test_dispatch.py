"""orch.sh end to end, run through a real bash and python3: its python3
check, and its handoff of every argument to the orch package, run as `python3
-m orch` would be, through the entry script orch_entry.py (ADR-0067) - the
exit status passed through, the PATH python3 with site-packages disabled, a
caller's directory shadowing nothing, PYTHONPATH and a plugin root holding a
colon, a symlinked install, help's text and the deaths outside a checkout. Each
noun's own behaviour is asserted in-process in its own test module, and
test_entry_point.py routes every noun; the few checks here that need a real
process ride on a noun: a real git history, two streams interleaved, a live
run stopped, SIGPIPE. The other Python entry scripts' below-3.9 refusals run
here too. Each orch.sh run is against a fake store seeded in the layout
orch.gh_fake's module docstring states, with ORCH_GH_FAKE_STORE set, in a
checkout under tmp_path but for the deaths outside a checkout."""
from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import (
    GLOBAL_CONFIG,
    VERIFICATION_KNOBS,
    both_markers,
    committed,
    git_repo,
    gone,
    origin_clone,
    path_without,
    run_git,
    side_checkout,
    until,
    verification_records,
    verification_store,
    worktree_add,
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
    link directories. It is built before clean_env runs, so the real-gh
    guard's bin is put first here, as clean_env puts it on every test's."""
    return "%s%s%s" % (real_gh_guard / "bin", os.pathsep,
                       path_without(tmp_path_factory.mktemp("no-python3"), "python3"))


def bash_run(tmp_path, cwd, argv, path=None, knobs=None, unset=(), joined=False):
    """bash <argv> run in <cwd>, HOME tmp_path, PATH <path> (the test's own
    when None), with the variables <knobs> set and those named in <unset>
    unset: its stdout, stderr and exit code. <joined> sends stderr into
    stdout, one stream in the order written, its stderr then empty."""
    env = dict(os.environ, HOME=str(tmp_path), PYTHONDONTWRITEBYTECODE="1", **(knobs or {}))
    for name in unset:
        env.pop(name, None)
    if path is not None:
        env["PATH"] = path
    run = subprocess.run(
        ["/bin/bash", *argv],
        cwd=str(cwd), env=env, stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT if joined else subprocess.PIPE,
        timeout=30,
    )
    return run.stdout.decode(), (run.stderr or b"").decode(), run.returncode


def orch_sh(tmp_path, cwd, seed, *args, path=None, knobs=None, unset=(), joined=False,
            script=None):
    """`orch.sh <args>` run by bash_run on <seed>'s store. <script> overrides
    the orch.sh path (e.g. a symlinked install)."""
    return bash_run(
        tmp_path, cwd, [str(SCRIPTS / "orch.sh" if script is None else script), *args],
        path=path, knobs={"ORCH_GH_FAKE_STORE": seed.store, **(knobs or {})}, unset=unset,
        joined=joined,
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


@pytest.mark.parametrize("module", ["json.py", "orch.py"])
def test_a_module_file_in_the_callers_directory_shadows_nothing(tmp_path, repo, seed, module):
    (repo / module).write_text("import sys\nsys.stderr.write('shadowed\\n')\nsys.exit(7)\n")

    assert orch_sh(tmp_path, repo, seed, "issue", "labels") == (
        "", "orch: usage: orch.sh issue labels <n>...\n", 1)


# --- orch.sh itself ----------------------------------------------------------
# Its python3 refusal and its handoff of every argument to the
# package, which owns the unknown-command and outside-a-checkout deaths.

OUTSIDE = ("orch: not inside a git repository (%s) - cd into %s and run orch.sh there;"
           " a mktemp path is for files, not the working directory\n")
GENERIC_REMEDY = "the repo's checkout (its root or a worktree)"


def test_help_names_no_suite_cost(tmp_path, repo, seed):
    out, _, code = orch_sh(tmp_path, repo, seed, "help")

    assert code == 0 and "suite-cost" not in out


@pytest.fixture
def outside(tmp_path):
    """A directory in no repository, tmp_path/outside: its real path."""
    path = tmp_path / "outside"
    path.mkdir()
    return os.path.realpath(str(path))


def test_an_oldpwd_inside_a_linked_worktree_names_that_worktree_s_toplevel(
        tmp_path, repo, outside, seed):
    run_git(repo, "commit", "-q", "--allow-empty", "-m", "one")
    linked = worktree_add(repo, tmp_path / "repo-wt", "-b", "side")
    (linked / "sub" / "dir").mkdir(parents=True)

    assert orch_sh(tmp_path, outside, seed, "status",
                   knobs={"OLDPWD": str(linked / "sub" / "dir")}) == (
        "", OUTSIDE % (outside, "the checkout you came from, %s," % os.path.realpath(str(linked))),
        1)


@pytest.mark.parametrize("came_from", ["elsewhere", ""], ids=["outside-any-repo", "empty"])
def test_an_oldpwd_in_no_checkout_gives_the_generic_remedy(tmp_path, outside, seed, came_from):
    if came_from:
        (tmp_path / came_from).mkdir()
        came_from = str(tmp_path / came_from)

    assert orch_sh(tmp_path, outside, seed, "status", knobs={"OLDPWD": came_from}) == (
        "", OUTSIDE % (outside, GENERIC_REMEDY), 1)


@pytest.mark.parametrize("argv, named", [((), "help"), (("bogus",), "bogus")],
                         ids=["no-noun", "unknown-noun"])
def test_without_python3_a_run_is_refused_naming_its_noun(
        tmp_path, repo, seed, no_python3_path, argv, named):
    assert orch_sh(tmp_path, repo, seed, *argv, path=no_python3_path) == (
        "", "orch: orch.sh %s needs python3 3.9 or newer (found none) - run orch.sh doctor\n"
        % named, 1)


def test_without_python3_a_run_outside_a_checkout_gets_the_python3_refusal(
        tmp_path, outside, seed, no_python3_path):
    assert orch_sh(tmp_path, outside, seed, "status", path=no_python3_path) == (
        "", "orch: orch.sh status needs python3 3.9 or newer (found none) - run orch.sh doctor\n",
        1)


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

@pytest.mark.parametrize("given", [None, "", "/the/caller/s/path"],
                         ids=["unset", "empty", "set"])
def test_verification_run_hands_the_command_the_pythonpath_orch_sh_was_given(
        tmp_path, repo, seed, given):
    committed(repo, {"README.md": "readme\n"}, "first")
    knobs = dict(VERIFICATION_KNOBS)
    if given is not None:
        knobs["PYTHONPATH"] = given

    answer = orch_sh(tmp_path, repo, seed, "verification", "run",
                     'echo "${PYTHONPATH-unset}"', knobs=knobs,
                     unset=["PYTHONPATH"] if given is None else [])

    assert answer == ("%s\n" % ("unset" if given is None else given), "", 0)


def colon_install(tmp_path):
    """orch.sh at a plugin root whose path holds a colon, the separator
    PYTHONPATH splits on: a symlink to this plugin, kept unresolved as the
    plugin root orch.sh works out."""
    root = tmp_path / "plugins" / "c:olon"
    root.parent.mkdir()
    root.symlink_to(SCRIPTS.parent)
    return root / "scripts" / "orch.sh"


def test_a_converted_noun_runs_from_a_plugin_root_holding_a_colon(tmp_path, repo, seed):
    out, err, code = orch_sh(tmp_path, repo, seed, "help", script=colon_install(tmp_path))

    assert (out.encode("utf-8"), err, code) == (
        HELP_GOLDEN.read_bytes(), "", 0)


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


def test_help_lists_both_verification_verbs_and_no_runner_entry_point(tmp_path, repo, seed):
    out, err, code = orch_sh(tmp_path, repo, seed, "help")
    lines = [line for line in out.splitlines() if "verification" in line]

    assert (err, code) == ("", 0)
    assert [line.split()[:2] for line in lines if line.startswith("  verification ")] == [
        ["verification", "run"], ["verification", "stop"]]
    assert "ORCH_WAIT_BLOCK" in out
    for name in ("orch.verification", "runner_main", "__main__", "RUNNER_BOOTSTRAP"):
        assert name not in out


# --- review-pass -------------------------------------------------------------


def test_help_lists_both_review_pass_verbs(tmp_path, repo, seed):
    out, err, code = orch_sh(tmp_path, repo, seed, "help")

    assert (err, code) == ("", 0)
    assert [line.split()[:3] for line in out.splitlines()
            if line.startswith("  review-pass ")] == [
        ["review-pass", "begin", "<issue>"], ["review-pass", "known-items", "<issue>"]]


# --- spec-review -------------------------------------------------------------


def test_help_lists_all_five_spec_review_verbs(tmp_path, repo, seed):
    out, err, code = orch_sh(tmp_path, repo, seed, "help")

    assert (err, code) == ("", 0)
    assert [line.split()[1] for line in out.splitlines()
            if line.startswith("  spec-review ")] == [
        "begin", "check", "wait", "prompt", "apply", "apply"]


# --- spec --------------------------------------------------------------------


def test_help_lists_every_spec_verb(tmp_path, repo, seed):
    out, err, code = orch_sh(tmp_path, repo, seed, "help")

    assert (err, code) == ("", 0)
    assert [line.split()[1] for line in out.splitlines() if line.startswith("  spec ")] == [
        "fetch", "update", "comment", "comments", "pause", "pause", "round-dir", "round"]


# --- parallel and route ------------------------------------------------------


def test_help_lists_parallel_show_beside_base_and_route_show(tmp_path, repo, seed):
    out, err, code = orch_sh(tmp_path, repo, seed, "help")
    lines = out.splitlines()
    after_base_clear = next(i for i, line in enumerate(lines) if line.startswith("  base clear"))

    assert (err, code) == ("", 0)
    assert any(line.startswith("  parallel show ") for line in lines[after_base_clear:][:4])
    assert any(line.startswith("  route show ") for line in lines)


# --- glossary -----------------------------------------------------------------

# Two entries, the second with an avoided alias.
GLOSSARY = ("# Glossary\n\n**Flow**:\nOne run of the pipeline.\n\n"
            "- **Round**: One review of the spec.\n  _Avoid_: pass.\n")
FLOW_ENTRY = "**Flow**:\nOne run of the pipeline.\n"
ROUND_ENTRY = "- **Round**: One review of the spec.\n  _Avoid_: pass.\n"


def test_glossary_show_warns_of_a_missing_term_after_the_entries_it_found(
        tmp_path, repo, seed):
    (repo / "GLOSSARY.md").write_text(GLOSSARY)

    answer = orch_sh(tmp_path, repo, seed, "glossary", "show", "Nonesuch", "Flow", "Round",
                     "Other", joined=True)

    assert answer == (FLOW_ENTRY + "\n" + ROUND_ENTRY
                      + "orch: no glossary entry for 'Nonesuch'\n"
                      "orch: no glossary entry for 'Other'\n", "", 1)


def test_help_lists_the_glossary_verbs_and_the_entry_grammar(tmp_path, repo, seed):
    out, err, code = orch_sh(tmp_path, repo, seed, "help")

    assert (err, code) == ("", 0)
    assert "glossary terms" in out
    assert "glossary show <term>..." in out
    assert "glossary match <file>..." in out
    assert "optionally after a - or * bullet" in out
    assert "no entries is an error" in out


# --- agent --------------------------------------------------------------------


def py38_script_path(tmp_path):
    """A python3 first on PATH that fakes sys.version_info 3.8.10 before
    running `<script> <args>` on this interpreter through runpy.run_path,
    sys.argv the script and its arguments: that PATH. As a real `python3
    <script>` does, it puts the script's own directory first on sys.path, in
    place of the caller's directory `-c` put there."""
    return python3_on_path(
        tmp_path, "py38-script",
        'exec "%s" -c \'import os, runpy, sys; sys.version_info = (3, 8, 10, "final", 0);'
        ' sys.argv = sys.argv[1:]; sys.path[0] = os.path.dirname(os.path.realpath(sys.argv[0]));'
        ' runpy.run_path(sys.argv[0], run_name="__main__")\''
        ' "$@"\n' % sys.executable
    )


@pytest.mark.parametrize("hook", ["nope", "session_start"])
def test_hook_py_below_python_3_9_exits_0_doing_nothing(tmp_path, hook):
    markers = both_markers(tmp_path, "old")
    run = subprocess.run(
        ["sh", "-c", 'python3 "$1" "$2"', "sh", str(SCRIPTS / "orch_py" / "hook.py"), hook],
        input=json.dumps({"session_id": "old", "source": "clear"}).encode(),
        env=dict(os.environ, PATH=py38_script_path(tmp_path), TMPDIR=str(tmp_path)),
        cwd=str(tmp_path), stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30,
    )

    assert (run.stdout, run.stderr, run.returncode) == (b"", b"", 0)
    assert [marker.exists() for marker in markers] == [True, True]


def test_autopilot_container_py_below_python_3_9_refuses_naming_the_version_it_needs(tmp_path):
    run = subprocess.run(
        ["sh", "-c", 'python3 "$1"', "sh", str(SCRIPTS / "orch_py" / "autopilot_container.py")],
        env=dict(os.environ, PATH=py38_script_path(tmp_path), REPO="owner/name"),
        stdin=subprocess.DEVNULL, cwd=str(tmp_path), stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, timeout=30,
    )

    assert (run.stdout, run.stderr, run.returncode) == (
        b"", b"orch: autopilot_container.py needs python3 3.9 or newer\n", 1)


def test_autopilot_up_py_below_python_3_9_refuses_before_any_docker_call(tmp_path):
    store = tmp_path / "docker-store"
    run = subprocess.run(
        ["sh", "-c", 'python3 "$1"', "sh", str(SCRIPTS / "autopilot-up.py")],
        env=dict(os.environ, PATH=py38_script_path(tmp_path), ORCH_DOCKER_FAKE_STORE=str(store)),
        stdin=subprocess.DEVNULL, cwd=str(tmp_path), stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, timeout=30,
    )

    assert (run.stdout, run.stderr, run.returncode) == (
        b"", b"orch: autopilot-up.py needs python3 3.9 or newer\n", 1)
    assert not store.exists()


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


# --- help ------------------------------------------------------------------

HELP_GOLDEN = Path(__file__).resolve().parent / "help" / "golden.txt"


@pytest.mark.parametrize("argv", [("help",), ("-h",), ("--help",), ()],
                         ids=["help", "-h", "--help", "bare"])
def test_every_help_spelling_prints_the_golden_text_through_the_python_noun(
        tmp_path, repo, seed, argv):
    out, err, code = orch_sh(tmp_path, repo, seed, *argv, path=python3_shim(tmp_path))

    assert (out.encode("utf-8"), err, code) == (HELP_GOLDEN.read_bytes(), "", 0)
    assert (tmp_path / "shim.log").read_text() == "ran\n"


# --- side-checkout -----------------------------------------------------------


def test_side_checkout_list_into_a_pipe_already_closed_dies_of_sigpipe(tmp_path, repo, seed):
    """The pipe's reader is gone before orch.sh starts, so list's first line
    stops it, silently, as SIGPIPE stopped bash's printf."""
    committed(repo, {"a.txt": "a\n"}, "first")
    side_checkout(repo, "alpha")
    reader, writer = os.pipe()
    os.close(reader)
    try:
        run = subprocess.run(
            ["/bin/bash", str(SCRIPTS / "orch.sh"), "side-checkout", "list"], cwd=str(repo),
            env=dict(os.environ, HOME=str(tmp_path), ORCH_GH_FAKE_STORE=seed.store),
            stdin=subprocess.DEVNULL, stdout=writer, stderr=subprocess.PIPE, timeout=30)
    finally:
        os.close(writer)

    assert (run.returncode, run.stderr) == (-signal.SIGPIPE, b"")


# --- doctor and health -------------------------------------------------------

INSTALL_PYTHON3 = "install it: brew install python3, or your platform's package manager"


@pytest.mark.parametrize("path_of, found", [
    (lambda tmp_path, no_python3_path: no_python3_path, "none"),
    (lambda tmp_path, no_python3_path: py38_script_path(tmp_path), "3.8.10"),
], ids=["missing", "below-3.9"])
def test_doctor_and_health_refuse_without_a_usable_python3_naming_the_install(
        tmp_path, repo, seed, no_python3_path, path_of, found):
    path = path_of(tmp_path, no_python3_path)

    answers = [orch_sh(tmp_path, repo, seed, noun, path=path) for noun in ("doctor", "health")]

    assert answers == [
        ("", "orch: orch.sh doctor needs python3 3.9 or newer (found %s) - %s\n"
             % (found, INSTALL_PYTHON3), 1),
        ("", "orch: orch.sh health needs python3 3.9 or newer (found %s) - %s\n"
             % (found, INSTALL_PYTHON3), 1),
    ]
