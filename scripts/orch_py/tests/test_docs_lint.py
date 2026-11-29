"""The docs linter's CLI, orch.docs_lint's main: in process on stub
registries over a tmp_path root, asserting only what a run prints and exits
with and what it leaves under TMPDIR; its git-environment function on a
mapping; and end to end through scripts/test/docs_lint.py from a tmp_path git
copy of the checkout's tracked files."""
from __future__ import annotations

import json
import os
import runpy
import shutil
import signal
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from conftest import answered, committed, died_of, git_repo, imported_roots, run_git, until
from orch import docs_lint
from orch.docs_lint.checks import Check, Chosen, Header, Title


@pytest.fixture
def tmp(tmp_path, monkeypatch):
    """The run's TMPDIR, an empty directory: tmp_path/tmp."""
    path = tmp_path / "tmp"
    path.mkdir()
    monkeypatch.setenv("TMPDIR", str(path))
    monkeypatch.delenv("ORCH_TEST_QUIET", raising=False)
    return path


def finding(*lines):
    """A stub rule returning <lines> whatever root it is given."""
    return lambda root: list(lines)


def test_a_passing_check_prints_its_ok_line_and_the_summary_and_exits_0(tmp_path, tmp, capsys):
    code = docs_lint.main([], str(tmp_path), [Check("the stub passes", finding())])

    assert answered(capsys, code) == (0, "  ok   the stub passes\n\n1 passed, 0 failed\n", "")


def test_each_finding_is_a_fail_line_its_finding_indented_five_spaces_and_the_run_exits_1(
        tmp_path, tmp, capsys):
    checks = [Header("first section"), Check("the stub passes", finding()),
              Header("second section"), Check("the stub fails", finding("a.md: one", "b.md: two"))]

    assert answered(capsys, docs_lint.main([], str(tmp_path), checks)) == (
        1, "\nfirst section\n  ok   the stub passes\n"
           "\nsecond section\n  FAIL the stub fails\n     a.md: one\n"
           "  FAIL the stub fails\n     b.md: two\n\n1 passed, 2 failed\n", "")


def test_orch_test_quiet_hides_the_ok_lines_alone(tmp_path, tmp, capsys, monkeypatch):
    monkeypatch.setenv("ORCH_TEST_QUIET", "1")
    checks = [Header("a section"), Check("the stub passes", finding()),
              Check("the stub fails", finding("a.md: bad"))]

    assert answered(capsys, docs_lint.main([], str(tmp_path), checks)) == (
        1, "\na section\n  FAIL the stub fails\n     a.md: bad\n\n1 passed, 1 failed\n", "")


def test_each_rule_is_called_with_the_root_and_its_check_s_arguments(tmp_path, tmp, capsys):
    checks = [Check("the args", lambda root, *args: ["%s %s" % (root, " ".join(args))],
                    ("x", "y"))]

    assert docs_lint.main([], str(tmp_path), checks) == 1
    assert "     %s x y\n" % tmp_path in capsys.readouterr().out


@pytest.mark.parametrize("argv", [["--base-rulez"], ["--base-rules", "--base-rules"], ["x"]])
def test_any_other_argument_prints_the_usage_line_alone_and_exits_2(tmp_path, tmp, capsys,
                                                                     argv):
    checks = [Check("never run", finding())]

    assert answered(capsys, docs_lint.main(argv, str(tmp_path), checks)) == (
        2, "", "docs_lint.sh: usage: docs_lint.sh [--base-rules]\n")
    assert list(tmp.iterdir()) == []


def test_base_rules_runs_the_base_checks_alone_with_no_header(tmp_path, tmp, capsys):
    checks = [Header("a section"), Check("not a base check", finding("x: y")),
              Check("the base check", finding(), base=True)]

    assert answered(capsys, docs_lint.main(["--base-rules"], str(tmp_path), checks)) == (
        0, "  ok   the base check\n\n1 passed, 0 failed\n", "")


def test_a_title_prints_its_line_alone_and_not_under_base_rules(tmp_path, tmp, capsys):
    checks = [Title("the linter"), Header("a section"),
              Check("the base check", finding(), base=True)]

    assert answered(capsys, docs_lint.main([], str(tmp_path), checks)) == (
        0, "the linter\n\na section\n  ok   the base check\n\n1 passed, 0 failed\n", "")
    assert answered(capsys, docs_lint.main(["--base-rules"], str(tmp_path), checks)) == (
        0, "  ok   the base check\n\n1 passed, 0 failed\n", "")


def test_a_chosen_check_is_chosen_from_the_run_when_the_walk_reaches_it(tmp_path, tmp, capsys,
                                                                         monkeypatch):
    monkeypatch.setenv("STUB_SWITCH", "on")
    seen = []

    def choose(run):
        seen.append((run.root, run.env.get("STUB_SWITCH"), os.path.isdir(run.tmp)))
        return Check("switched " + run.env["STUB_SWITCH"], finding())

    assert answered(capsys, docs_lint.main([], str(tmp_path), [Chosen(choose)])) == (
        0, "  ok   switched on\n\n1 passed, 0 failed\n", "")
    assert seen == [(str(tmp_path), "on", True)]


def test_the_temp_root_is_made_under_tmpdir_before_any_check_and_removed_after(
        tmp_path, tmp, capsys):
    during = []
    checks = [Check("the stub looks",
                    lambda root: during.extend(p.is_dir() for p in tmp.iterdir()) or [])]

    assert docs_lint.main([], str(tmp_path), checks) == 0
    assert during == [True]
    assert list(tmp.iterdir()) == []


def test_the_temp_root_holds_the_run_s_scratch_directory_while_the_checks_run(
        tmp_path, tmp, capsys):
    during = []

    def look(run):
        during.append(([[str(entry) for entry in root.iterdir() if entry.is_dir()]
                        for root in tmp.iterdir()], run.tmp))
        return Check("the stub looks", finding())

    assert docs_lint.main([], str(tmp_path), [Chosen(look)]) == 0
    ((roots, scratch),) = during
    assert roots == [[scratch]]
    assert list(tmp.iterdir()) == []


def test_a_rule_that_raises_is_uncaught_and_its_temp_root_removed(tmp_path, tmp, capsys):
    def raising(root):
        raise RuntimeError("the stub broke")

    with pytest.raises(RuntimeError, match="the stub broke"):
        docs_lint.main([], str(tmp_path), [Check("ok first", finding()), Check("raises", raising)])
    assert list(tmp.iterdir()) == []
    assert "passed" not in capsys.readouterr().out


def test_a_temp_root_that_cannot_be_made_is_refused_before_any_check(tmp_path, tmp, capsys,
                                                                      monkeypatch):
    def unmade(**kwargs):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(tempfile, "mkdtemp", unmade)
    ran = []

    assert answered(capsys, docs_lint.main([], str(tmp_path), [
        Check("never run", lambda root: ran.append(root) or [])])) == (
        1, "", "docs_lint.sh: cannot make a temp directory\n")
    assert ran == []


IDENTITY = ("GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL", "GIT_AUTHOR_DATE",
            "GIT_COMMITTER_NAME", "GIT_COMMITTER_EMAIL", "GIT_COMMITTER_DATE")


def test_the_git_env_drops_git_s_repo_local_and_identity_variables_and_blocks_prompts(
        tmp_path):
    env = dict({name: "x" for name in IDENTITY}, PATH=os.environ["PATH"],
               GIT_DIR=str(tmp_path / "elsewhere"), GIT_INDEX_FILE="index",
               GIT_TRACE="0", GIT_TERMINAL_PROMPT="1", HOME=str(tmp_path))

    assert docs_lint.git_env(env) == {"PATH": os.environ["PATH"], "GIT_TRACE": "0",
                                      "GIT_TERMINAL_PROMPT": "0", "HOME": str(tmp_path)}
    assert env["GIT_DIR"] == str(tmp_path / "elsewhere")


# --- the entry, end to end, from a copy of the checkout -------------------------

SCRIPTS = Path(__file__).resolve().parents[2]
CHECKOUT = SCRIPTS.parent
ENTRY = SCRIPTS / "test" / "docs_lint.py"
SKIPPED = "  ok   the changelog fragment rule skipped (CHANGELOG_BASE unset)\n"


@pytest.fixture(scope="module")
def copy(tmp_path_factory):
    """A git repo holding a copy of the checkout's files - its tracked ones
    and those git would track - committed on main: its root."""
    root = tmp_path_factory.mktemp("docs-lint") / "plugin"
    listed = subprocess.run(["git", "-C", str(CHECKOUT), "ls-files", "-z", "--cached", "--others",
                             "--exclude-standard"], check=True, stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE).stdout.decode().split("\0")
    for name in filter(None, listed):
        source = CHECKOUT / name
        if source.is_file() and not source.is_symlink():
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(str(source), str(root / name))
    git_repo(root)
    run_git(root, "symbolic-ref", "HEAD", "refs/heads/main")
    run_git(root, "add", "-A")
    run_git(root, "commit", "-qm", "copy")
    return root


@pytest.fixture
def own_copy(tmp_path, copy):
    """A copy of <copy> of this test's own, to change: its root."""
    root = tmp_path / "plugin"
    shutil.copytree(str(copy), str(root), symlinks=True)
    return root


@pytest.fixture
def entry_tmp(tmp_path):
    """The entry run's TMPDIR, an empty directory."""
    path = tmp_path / "entry-tmp"
    path.mkdir()
    return path


def entry_env(entry_tmp, **more):
    """The environment an entry run gets: this process's, TMPDIR its own,
    quiet off and neither fragment switch set, then <more>."""
    env = {name: value for name, value in os.environ.items()
           if name not in ("ORCH_TEST_QUIET", "CHANGELOG_BASE", "NO_VERSION_BUMP")}
    return dict(env, TMPDIR=str(entry_tmp), **more)


def entry_run(root, entry_tmp, *argv, env=None, **more):
    """The copy at <root>'s entry run with <argv>: (exit, stdout, stderr)."""
    run = subprocess.run([sys.executable, str(root / "scripts" / "test" / "docs_lint.py"), *argv],
                         env=env or entry_env(entry_tmp, **more), stdin=subprocess.DEVNULL,
                         capture_output=True)
    return run.returncode, run.stdout.decode(), run.stderr.decode()


def test_the_entry_passes_the_copy_as_it_is_leaving_its_tmpdir_empty(copy, entry_tmp):
    code, out, err = entry_run(copy, entry_tmp)

    assert (code, err, "  FAIL " in out) == (0, "", False)
    assert out.startswith("docs lint\n\nskill names (ADR-0014)\n")
    assert SKIPPED in out and out.endswith(", 0 failed\n")
    assert list(entry_tmp.iterdir()) == []


def test_the_entry_fails_the_copy_with_one_file_broken_leaving_its_tmpdir_empty(
        own_copy, entry_tmp):
    path = own_copy / ".antigravity-plugin" / "plugin.json"
    version = json.loads(path.read_text())["version"]
    path.write_text(path.read_text().replace('"%s"' % version, '"0.0.1"'))

    code, out, err = entry_run(own_copy, entry_tmp)

    assert (code, err) == (1, "")
    assert ("  FAIL both plugin.json manifests carry CHANGELOG.md's top entry version\n"
            "     .antigravity-plugin/plugin.json: version is '0.0.1', not '%s'"
            " (.claude-plugin/plugin.json)\n" % version) in out
    assert out.endswith(", 1 failed\n")
    assert list(entry_tmp.iterdir()) == []


RECORDING_SKIP = "  ok   the durations file's freshness is not judged while it is being recorded\n"
LEDGER = "scripts/test/section-durations.tsv"


def test_the_entry_judges_the_durations_file_unless_it_is_being_recorded(own_copy, entry_tmp):
    with open(str(own_copy / LEDGER), "a") as f:
        f.write("10\t20\tgone\tabc\n")

    judged = entry_run(own_copy, entry_tmp)
    recording = entry_run(own_copy, entry_tmp, DOCS_LINT_RECORDING="1")

    assert judged[0] == 1 and (
        "  FAIL the durations file has one fresh line for every section, other suite and"
        " shellcheck\n     %s: the line of \"gone\" has no section or suite; run"
        " scripts/dev/section-durations.sh --stale\n" % LEDGER) in judged[1]
    assert (recording[0], RECORDING_SKIP in recording[1], "  FAIL " in recording[1]) == (
        0, True, False)
    assert list(entry_tmp.iterdir()) == []


def test_the_entry_lints_its_own_copy_whatever_repo_git_dir_names(copy, entry_tmp, tmp_path):
    git_repo(tmp_path / "other")

    assert entry_run(copy, entry_tmp, "--base-rules", CHANGELOG_BASE="HEAD",
                     GIT_DIR=str(tmp_path / "other" / ".git"))[:2] == (
        1, "  FAIL the PR adds one changelog fragment and bumps nothing by hand\n"
           "     changelog.d/: no changelog fragment added; add one, changelog.d/<issue>.md\n"
           "\n0 passed, 1 failed\n")


def test_base_rules_with_no_base_prints_the_skip_and_a_summary_alone(copy, entry_tmp):
    assert entry_run(copy, entry_tmp, "--base-rules") == (0, SKIPPED + "\n1 passed, 0 failed\n", "")


def test_base_rules_at_a_base_with_no_merge_base_fails_naming_it(copy, entry_tmp):
    code, out, _ = entry_run(copy, entry_tmp, "--base-rules", CHANGELOG_BASE="no-such-ref")

    assert (code, out) == (1, "  FAIL the PR adds one changelog fragment and bumps nothing by hand\n"
                              "     CHANGELOG_BASE: no merge-base with HEAD for 'no-such-ref'\n"
                              "\n0 passed, 1 failed\n")


def test_base_rules_at_head_fails_a_pr_adding_no_fragment(copy, entry_tmp):
    code, out, _ = entry_run(copy, entry_tmp, "--base-rules", CHANGELOG_BASE="HEAD")

    assert code == 1 and "no changelog fragment added" in out and out.endswith(", 1 failed\n")


def test_base_rules_at_head_honours_no_version_bump(copy, entry_tmp):
    code, out, _ = entry_run(copy, entry_tmp, "--base-rules", CHANGELOG_BASE="HEAD",
                             NO_VERSION_BUMP="1")

    assert (code, out.rsplit("\n", 2)[-2]) == (0, "1 passed, 0 failed")


def test_the_entry_refuses_another_argument_with_the_usage_line_and_exit_2(copy, entry_tmp):
    assert entry_run(copy, entry_tmp, "--base-rulez") == (
        2, "", "docs_lint.sh: usage: docs_lint.sh [--base-rules]\n")


def test_the_entry_under_orch_test_quiet_hides_its_ok_lines_and_keeps_its_summary(
        copy, entry_tmp):
    code, out, err = entry_run(copy, entry_tmp, ORCH_TEST_QUIET="1")

    assert (code, err, "  ok " in out) == (0, "", False)
    assert out.startswith("docs lint\n\nskill names (ADR-0014)\n")
    assert out.endswith(" passed, 0 failed\n")


def test_the_entry_passes_on_a_path_holding_only_python3_and_git(copy, entry_tmp, tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "python3").symlink_to(sys.executable)
    (bin_dir / "git").symlink_to(shutil.which("git"))

    code, out, err = entry_run(copy, entry_tmp, env=entry_env(entry_tmp, PATH=str(bin_dir)))

    assert (code, err, out.endswith(", 0 failed\n")) == (0, "", True)


def test_a_term_mid_run_empties_its_tmpdir_and_exits_143(own_copy, entry_tmp, seed, store):
    seed.issue(12, "open")
    (store / "hold").mkdir()
    os.mkfifo(str(store / "hold" / "adapter_issue_parent"))
    committed(own_copy, {"changelog.d/12.md": "bump: patch\n\nA fix.\n"}, "fragment")
    process = subprocess.Popen(
        [sys.executable, str(own_copy / "scripts" / "test" / "docs_lint.py"), "--base-rules"],
        env=entry_env(entry_tmp, CHANGELOG_BASE="HEAD~1", GH_REPO="o/r",
                      ORCH_GH_FAKE_STORE=str(store)),
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        assert until(lambda: (store / "held").is_file(), 20)
        assert len(list(entry_tmp.iterdir())) == 1

        process.send_signal(signal.SIGTERM)

        assert process.wait(20) == 143
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
    assert list(entry_tmp.iterdir()) == []


def test_the_entry_below_python_3_9_prints_its_one_line_and_exits_1(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", [str(ENTRY)])
    monkeypatch.setattr(sys, "version_info", (3, 8, 10, "final", 0))

    assert died_of(capsys, lambda: runpy.run_path(str(ENTRY), run_name="__main__")) == (
        1, "", "docs_lint.py: needs python3 3.9 or newer\n")


@pytest.mark.skipif(not hasattr(sys, "stdlib_module_names"), reason="needs Python 3.10")
def test_the_entry_and_its_package_import_only_the_standard_library_and_orch():
    files = [ENTRY, *sorted(Path(docs_lint.__file__).parent.glob("*.py"))]

    assert {path.name: sorted(imported_roots(path) - set(sys.stdlib_module_names) - {"orch"})
            for path in files} == {path.name: [] for path in files}
