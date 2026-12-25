"""scripts/test/all.sh, the full verification, end to end: run as a
subprocess against a planted default python - in the venv
ORCH_TEST_PYTEST_VENV names, or first on PATH - and, in some tests, a second
one for the minimum version, in the venv ORCH_TEST_PYTEST_VENV_MIN names. Each
records its calls and answers them; the tests assert only what all.sh prints,
how it exits, the calls it made and what it leaves under TMPDIR."""
from __future__ import annotations

import os
import subprocess
from collections import namedtuple
from pathlib import Path

import pytest

from conftest import write

REPO = Path(__file__).resolve().parents[3]
ALL_SH = REPO / "scripts" / "test" / "all.sh"

# The planted python: each call appends one line to $RECORD - its own path,
# working directory, ORCH_TEST_QUIET and PYTHONDONTWRITEBYTECODE (or "-"
# unset) and PATH, then its arguments, tab-separated - then answers it: the
# version question prints $VERSION, the import check exits $IMPORTS, the docs
# linter prints a line and exits $DOCS_LINT, and pytest prints a line and exits
# $PYTEST.
PLANTED = r"""#!/bin/sh
{
  printf '%s\t%s\t%s\t%s\t%s' "$0" "$PWD" "${ORCH_TEST_QUIET--}" \
    "${PYTHONDONTWRITEBYTECODE--}" "$PATH"
  for arg in "$@"; do printf '\t%s' "$arg"; done
  printf '\n'
} >>"$RECORD"
case "$*" in
  -c*version*) echo "$VERSION" ;;
  -c*) exit "$IMPORTS" ;;
  -m*) echo "pytest's own output"; exit "$PYTEST" ;;
  *) echo "docs_lint's own output"; exit "$DOCS_LINT" ;;
esac
"""


# One recorded call of the planted python: the fields of its record line, by
# name, with its arguments as one list.
Call = namedtuple("Call", "python cwd quiet no_bytecode path args")

ALL_PASS = "docs_lint's own output\npytest's own output\nall.sh: PASS\n"
DOCS_LINT = str(REPO / "scripts" / "test" / "docs_lint.py")


def plant(directory, name, **answers):
    """The planted python as <directory>/<name>, executable. Each of <answers>
    is its own answer, over the one the run's environment gives."""
    own = "".join("%s=%s\n" % answer for answer in answers.items())
    shebang, rest = PLANTED.split("\n", 1)
    write(directory, name, raw="%s\n%s%s" % (shebang, own, rest)).chmod(0o755)


def plant_min_venv(tmp_path, imports_exit=0, pytest_exit=0):
    """A minimum version's venv whose bin/python is a planted python."""
    path = tmp_path / "min-venv"
    plant(path / "bin", "python", IMPORTS=imports_exit, PYTEST=pytest_exit)
    return path


class Run:
    """One all.sh run: its exit, stdout and stderr, the calls the planted
    pythons recorded (each a Call) and the run's TMPDIR. With no <min_venv>
    the minimum version's part is off, so no run picks up the machine's own
    /opt/orch-dev-3.9."""

    def __init__(self, tmp_path, venv, imports_exit=0, docs_lint_exit=0, pytest_exit=0,
                 path=None, min_venv="", version="3.11"):
        record = tmp_path / "record"
        self.tmpdir = tmp_path / "tmp"
        self.tmpdir.mkdir()
        env = {name: value for name, value in os.environ.items()
               if name not in ("ORCH_TEST_QUIET", "PYTHONDONTWRITEBYTECODE")}
        env.update(ORCH_TEST_PYTEST_VENV=str(venv), ORCH_TEST_PYTEST_VENV_MIN=str(min_venv),
                   RECORD=str(record), TMPDIR=str(self.tmpdir), VERSION=version,
                   IMPORTS=str(imports_exit), DOCS_LINT=str(docs_lint_exit),
                   PYTEST=str(pytest_exit))
        if path is not None:
            env["PATH"] = "%s:%s" % (path, env.get("PATH", ""))
        run = subprocess.run(["bash", str(ALL_SH)], cwd=str(tmp_path), env=env,
                             stdin=subprocess.DEVNULL, capture_output=True)
        self.code, self.out, self.err = run.returncode, run.stdout.decode(), run.stderr.decode()
        text = record.read_text() if record.exists() else ""
        records = [line.split("\t") for line in text.splitlines()]
        self.calls = [Call(*fields[:5], args=fields[5:]) for fields in records]
        self.parts = [(call.python, call.args[0]) for call in self.calls if call.args[0] != "-c"]

    def call(self, first):
        """The one recorded call whose first argument is <first>."""
        found = [call for call in self.calls if call.args[0] == first]
        assert len(found) == 1, self.calls
        return found[0]


@pytest.fixture
def venv(tmp_path):
    """A venv directory whose bin/python is the planted python."""
    path = tmp_path / "venv"
    plant(path / "bin", "python")
    return path


@pytest.mark.parametrize("docs_lint_exit, pytest_exit, verdict, code", [
    (0, 0, "all.sh: PASS", 0),
    (1, 0, "all.sh: FAIL (docs_lint)", 1),
    (0, 5, "all.sh: FAIL (pytest)", 1),
    (1, 1, "all.sh: FAIL (docs_lint, pytest)", 1),
], ids=["both pass", "docs_lint fails", "pytest has no result", "both fail"])
def test_the_verdict_line_follows_each_part_s_own_output_and_names_each_failed_part(
        tmp_path, venv, docs_lint_exit, pytest_exit, verdict, code):
    run = Run(tmp_path, venv, docs_lint_exit=docs_lint_exit, pytest_exit=pytest_exit)

    assert (run.code, run.out) == (
        code, "docs_lint's own output\npytest's own output\n%s\n" % verdict)


def test_the_docs_linter_runs_from_the_repo_root_and_pytest_from_the_package_quietly(
        tmp_path, venv):
    run = Run(tmp_path, venv)
    linter = run.call(DOCS_LINT)
    suite = run.call("-m")

    python = str(venv / "bin" / "python")
    assert ((linter.python, linter.cwd, linter.quiet),
            (suite.python, suite.cwd, suite.quiet, suite.no_bytecode), suite.args[:4]) == (
        (python, str(REPO), "1"), (python, str(REPO / "scripts" / "orch_py"), "1", "1"),
        ["-m", "pytest", "-n", "auto"])


def test_with_no_python_in_the_venv_the_python3_first_on_path_runs(tmp_path):
    plant(tmp_path / "bin", "python3")

    run = Run(tmp_path, tmp_path / "no-venv", path=tmp_path / "bin")

    assert (run.out.splitlines()[-1], {call.python for call in run.calls}) == (
        "all.sh: PASS", {str(tmp_path / "bin" / "python3")})


@pytest.mark.parametrize("pytest_exit", [0, 1], ids=["passing", "failing"])
def test_the_run_s_own_temporary_directory_is_gone_after_it(tmp_path, venv, pytest_exit):
    run = Run(tmp_path, venv, pytest_exit=pytest_exit)
    basetemp = next(arg.split("=", 1)[1] for arg in run.call("-m").args
                    if arg.startswith("--basetemp="))

    assert (Path(basetemp).parent.parent, os.path.exists(os.path.dirname(basetemp)),
            list(run.tmpdir.iterdir())) == (run.tmpdir, False, [])


@pytest.mark.parametrize("with_min_venv", [False, True], ids=["alone", "beside a good min venv"])
def test_without_pytest_and_its_plugins_no_part_runs_and_the_run_fails(
        tmp_path, venv, with_min_venv):
    min_venv = plant_min_venv(tmp_path) if with_min_venv else ""

    run = Run(tmp_path, venv, imports_exit=1, min_venv=min_venv)

    assert ([(call.python, call.args[0]) for call in run.calls],
            "scripts/orch_py/requirements-dev.txt" in run.err, run.out, run.code) == (
        [(str(venv / "bin" / "python"), "-c")], True, "all.sh: FAIL (pytest)\n", 1)


@pytest.mark.parametrize("docs_lint_exit, pytest_exit, min_pytest_exit, verdict, code", [
    (0, 0, 0, "all.sh: PASS", 0),
    (0, 0, 1, "all.sh: FAIL (pytest-3.9)", 1),
    (0, 1, 1, "all.sh: FAIL (pytest, pytest-3.9)", 1),
    (1, 1, 0, "all.sh: FAIL (docs_lint, pytest)", 1),
], ids=["all pass", "3.9 alone fails", "both suites fail", "only the earlier parts fail"])
def test_with_a_minimum_version_venv_the_suite_runs_on_it_last_as_its_own_part(
        tmp_path, venv, docs_lint_exit, pytest_exit, min_pytest_exit, verdict, code):
    min_venv = plant_min_venv(tmp_path, pytest_exit=min_pytest_exit)

    run = Run(tmp_path, venv, docs_lint_exit=docs_lint_exit, pytest_exit=pytest_exit,
              min_venv=min_venv)

    python, min_python = (str(path / "bin" / "python") for path in (venv, min_venv))
    assert (run.parts, run.out.splitlines()[-1], run.code) == (
        [(python, DOCS_LINT), (python, "-m"), (min_python, "-m")], verdict, code)


def test_a_default_python_of_the_minimum_version_does_not_run_the_suite_on_it_twice(
        tmp_path, venv):
    run = Run(tmp_path, venv, min_venv=plant_min_venv(tmp_path), version="3.9")

    python = str(venv / "bin" / "python")
    assert (run.parts, run.out, run.err, run.code) == (
        [(python, DOCS_LINT), (python, "-m")], ALL_PASS, "", 0)


@pytest.mark.parametrize("min_venv", ["", "missing", "not-executable"])
def test_without_a_minimum_version_venv_the_run_makes_its_usual_calls_and_no_other(
        tmp_path, venv, min_venv):
    write(tmp_path / "not-executable" / "bin", "python", raw=PLANTED).chmod(0o644)

    run = Run(tmp_path, venv, min_venv=min_venv and tmp_path / min_venv)

    assert ([call.args[0] for call in run.calls], run.out, run.err, run.code) == (
        ["-c", DOCS_LINT, "-m"], ALL_PASS, "", 0)


def test_a_minimum_version_venv_without_the_test_tools_fails_its_part_alone_and_is_named(
        tmp_path, venv):
    min_venv = plant_min_venv(tmp_path, imports_exit=1)

    run = Run(tmp_path, venv, min_venv=min_venv)

    python = str(venv / "bin" / "python")
    assert (run.parts, run.out.splitlines()[-1], run.code, run.err) == (
        [(python, DOCS_LINT), (python, "-m")], "all.sh: FAIL (pytest-3.9)", 1,
        "all.sh: %s cannot import pytest, pytest-xdist and pytest-timeout; install"
        " scripts/orch_py/requirements-dev.txt\n" % (min_venv / "bin" / "python"))


def test_only_the_minimum_version_s_pytest_has_its_venv_s_bin_first_on_path(tmp_path, venv):
    min_venv = plant_min_venv(tmp_path)

    run = Run(tmp_path, venv, min_venv=min_venv)

    caller, min_python = os.environ["PATH"], str(min_venv / "bin" / "python")
    paths = {(call.python, call.args[0]): call.path for call in run.calls}
    min_suite = paths.pop((min_python, "-m"))
    assert (min_suite, set(paths.values()), (min_python, "-c") in paths) == (
        "%s:%s" % (min_venv / "bin", caller), {caller}, True)
