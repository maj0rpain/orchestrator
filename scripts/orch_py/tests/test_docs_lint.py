"""The docs linter's CLI, orch.docs_lint's main: in process on stub
registries over a tmp_path root, asserting only what a run prints and exits
with, and that a file read after the run sees the disk anew; its
git-environment function on a mapping; and end to end through
scripts/test/docs_lint.py, copied into a tmp_path git repo beside a link to
this tree's scripts/orch_py, the repo's one commit holding the checkout's two
plugin manifests and CHANGELOG.md."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import answered, committed, git_repo, run_git, write
from orch import docs_lint
from orch.docs_lint.checks import Check, Chosen, Header, Title
from orch.docs_lint.markdown import text_lines


def finding(*lines):
    """A stub rule returning <lines> whatever root it is given."""
    return lambda root: list(lines)


def test_a_passing_check_prints_its_ok_line_and_the_summary_and_exits_0(tmp_path, lint_env, capsys):
    code = docs_lint.main([], str(tmp_path), [Check("the stub passes", finding())])

    assert answered(capsys, code) == (0, "  ok   the stub passes\n\n1 passed, 0 failed\n", "")


def test_each_finding_is_a_fail_line_its_finding_indented_five_spaces_and_the_run_exits_1(
        tmp_path, lint_env, capsys):
    checks = [Header("first section"), Check("the stub passes", finding()),
              Header("second section"), Check("the stub fails", finding("a.md: one", "b.md: two"))]

    assert answered(capsys, docs_lint.main([], str(tmp_path), checks)) == (
        1, "\nfirst section\n  ok   the stub passes\n"
           "\nsecond section\n  FAIL the stub fails\n     a.md: one\n"
           "  FAIL the stub fails\n     b.md: two\n\n1 passed, 2 failed\n", "")


def test_orch_test_quiet_hides_the_ok_lines_alone(tmp_path, lint_env, capsys, monkeypatch):
    monkeypatch.setenv("ORCH_TEST_QUIET", "1")
    checks = [Title("the linter"), Header("a section"), Check("the stub passes", finding()),
              Check("the stub fails", finding("a.md: bad"))]

    assert answered(capsys, docs_lint.main([], str(tmp_path), checks)) == (
        1, "the linter\n\na section\n  FAIL the stub fails\n     a.md: bad\n\n1 passed, 1 failed\n",
        "")


def test_each_rule_is_called_with_the_root_and_its_check_s_arguments(tmp_path, lint_env, capsys):
    checks = [Check("the args", lambda root, *args: ["%s %s" % (root, " ".join(args))],
                    ("x", "y"))]

    assert docs_lint.main([], str(tmp_path), checks) == 1
    assert "     %s x y\n" % tmp_path in capsys.readouterr().out


@pytest.mark.parametrize("argv", [["--base-rulez"], ["--base-rules", "--base-rules"], ["x"]])
def test_any_other_argument_prints_the_usage_line_alone_and_exits_2(tmp_path, lint_env, capsys,
                                                                     argv):
    checks = [Check("never run", finding())]

    assert answered(capsys, docs_lint.main(argv, str(tmp_path), checks)) == (
        2, "", "docs_lint.py: usage: docs_lint.py [--base-rules]\n")


def test_base_rules_runs_the_base_checks_alone_with_no_header(tmp_path, lint_env, capsys):
    checks = [Header("a section"), Check("not a base check", finding("x: y")),
              Check("the base check", finding(), base=True)]

    assert answered(capsys, docs_lint.main(["--base-rules"], str(tmp_path), checks)) == (
        0, "  ok   the base check\n\n1 passed, 0 failed\n", "")


def test_a_title_prints_its_line_alone_and_not_under_base_rules(tmp_path, lint_env, capsys):
    checks = [Title("the linter"), Header("a section"),
              Check("the base check", finding(), base=True)]

    assert answered(capsys, docs_lint.main([], str(tmp_path), checks)) == (
        0, "the linter\n\na section\n  ok   the base check\n\n1 passed, 0 failed\n", "")
    assert answered(capsys, docs_lint.main(["--base-rules"], str(tmp_path), checks)) == (
        0, "  ok   the base check\n\n1 passed, 0 failed\n", "")


def test_a_chosen_check_is_chosen_from_the_run_when_the_walk_reaches_it(tmp_path, lint_env, capsys,
                                                                         monkeypatch):
    monkeypatch.setenv("STUB_SWITCH", "on")
    seen = []

    def choose(run):
        seen.append((run.root, run.env.get("STUB_SWITCH")))
        return Check("switched " + run.env["STUB_SWITCH"], finding())

    assert answered(capsys, docs_lint.main([], str(tmp_path), [Chosen(choose)])) == (
        0, "  ok   switched on\n\n1 passed, 0 failed\n", "")
    assert seen == [(str(tmp_path), "on")]


def test_a_rule_that_raises_is_uncaught_and_no_tally_prints(tmp_path, lint_env, capsys):
    def raising(root):
        raise RuntimeError("the stub broke")

    with pytest.raises(RuntimeError, match="the stub broke"):
        docs_lint.main([], str(tmp_path), [Check("ok first", finding()), Check("raises", raising)])
    assert "passed" not in capsys.readouterr().out


def test_the_checks_of_one_run_share_a_file_s_first_read_which_ends_with_the_run(
        tmp_path, lint_env, capsys):
    path = write(tmp_path, "a.md", "one")

    def read_then_rewrite(root):
        found = text_lines(root + "/a.md")
        path.write_text("two\n")
        return found

    checks = [Check("the first reader", read_then_rewrite),
              Check("the second reader", lambda root: text_lines(root + "/a.md"))]

    assert answered(capsys, docs_lint.main([], str(tmp_path), checks)) == (
        1, "  FAIL the first reader\n     one\n  FAIL the second reader\n     one\n"
           "\n0 passed, 2 failed\n", "")
    assert text_lines(str(path)) == ["two"]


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


# --- the entry, end to end, from a copy -----------------------------------------

SCRIPTS = Path(__file__).resolve().parents[2]
CHECKOUT = SCRIPTS.parent


@pytest.fixture(scope="module")
def copy(tmp_path_factory):
    """A git repo whose one commit, on main, holds the checkout's own two
    plugin manifests and CHANGELOG.md, with the docs linter's entry script
    copied in and scripts/orch_py a link to this tree's, both untracked: its
    root."""
    root = tmp_path_factory.mktemp("docs-lint") / "plugin"
    git_repo(root)
    run_git(root, "symbolic-ref", "HEAD", "refs/heads/main")
    names = (".claude-plugin/plugin.json", ".antigravity-plugin/plugin.json", "CHANGELOG.md")
    committed(root, {name: (CHECKOUT / name).read_text() for name in names}, "copy")
    # After the commit, which stages every file in the repo.
    (root / "scripts" / "test").mkdir(parents=True)
    shutil.copy2(SCRIPTS / "test" / "docs_lint.py", root / "scripts" / "test" / "docs_lint.py")
    (root / "scripts" / "orch_py").symlink_to(SCRIPTS / "orch_py")
    return root


@pytest.fixture
def entry_tmp(tmp_path):
    """An empty directory for the entry run's TMPDIR, isolating the run."""
    path = tmp_path / "entry-tmp"
    path.mkdir()
    return path


def entry_env(entry_tmp, **more):
    """The environment an entry run gets: this process's, quiet off and
    neither fragment switch set, TMPDIR <entry_tmp> as plain isolation for
    the run, PYTHONDONTWRITEBYTECODE set so it writes no bytecode through the
    link into this tree, then <more>."""
    env = {name: value for name, value in os.environ.items()
           if name not in ("ORCH_TEST_QUIET", "CHANGELOG_BASE", "NO_VERSION_BUMP")}
    return dict(env, TMPDIR=str(entry_tmp), PYTHONDONTWRITEBYTECODE="1", **more)


def entry_run(root, entry_tmp, *argv, env=None, **more):
    """The copy at <root>'s entry run with <argv>: (exit, stdout, stderr)."""
    run = subprocess.run([sys.executable, str(root / "scripts" / "test" / "docs_lint.py"), *argv],
                         env=env or entry_env(entry_tmp, **more), stdin=subprocess.DEVNULL,
                         capture_output=True)
    return run.returncode, run.stdout.decode(), run.stderr.decode()


def test_the_entry_lints_its_own_copy_whatever_repo_git_dir_names(copy, entry_tmp, tmp_path):
    git_repo(tmp_path / "other")

    assert entry_run(copy, entry_tmp, "--base-rules", CHANGELOG_BASE="HEAD",
                     GIT_DIR=str(tmp_path / "other" / ".git")) == (
        1, "  FAIL the PR adds one changelog fragment and bumps nothing by hand\n"
           "     changelog.d/: no changelog fragment added; add one, changelog.d/<issue>.md\n"
           "\n0 passed, 1 failed\n", "")
