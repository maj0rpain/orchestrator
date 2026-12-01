"""scripts/test/all.sh, the full verification, end to end: run as a
subprocess against a planted python - in a venv the venv override names, or
first on PATH - that records each call and answers it, asserting only what
all.sh prints, how it exits, the calls it made and what it leaves under
TMPDIR."""
from __future__ import annotations

import os
import subprocess
from collections import namedtuple
from pathlib import Path

import pytest

from conftest import write

REPO = Path(__file__).resolve().parents[3]
ALL_SH = REPO / "scripts" / "test" / "all.sh"

# The planted python: each call appends one line to $RECORD - its own name,
# working directory, ORCH_TEST_QUIET and PYTHONDONTWRITEBYTECODE (or "-"
# unset), then its arguments, tab-separated - then answers it: the import
# check exits $IMPORTS, the docs linter prints a line and exits $DOCS_LINT,
# and pytest prints a line and exits $PYTEST.
PLANTED = r"""#!/bin/sh
{
  printf '%s\t%s\t%s\t%s' "${0##*/}" "$PWD" "${ORCH_TEST_QUIET--}" \
    "${PYTHONDONTWRITEBYTECODE--}"
  for arg in "$@"; do printf '\t%s' "$arg"; done
  printf '\n'
} >>"$RECORD"
case "$1" in
  -c) exit "$IMPORTS" ;;
  -m) echo "pytest's own output"; exit "$PYTEST" ;;
  *) echo "docs_lint's own output"; exit "$DOCS_LINT" ;;
esac
"""


# One recorded call of the planted python: the fields of its record line, by
# name, with its arguments as one list.
Call = namedtuple("Call", "name cwd quiet no_bytecode args")


def plant(directory, name):
    """The planted python as <directory>/<name>, executable."""
    write(directory, name, raw=PLANTED).chmod(0o755)


class Run:
    """One all.sh run: its exit, stdout and stderr, the calls the planted
    python recorded (each a Call) and the run's TMPDIR."""

    def __init__(self, tmp_path, venv, imports_exit=0, docs_lint_exit=0, pytest_exit=0,
                 path=None):
        record = tmp_path / "record"
        self.tmpdir = tmp_path / "tmp"
        self.tmpdir.mkdir()
        env = {name: value for name, value in os.environ.items()
               if name not in ("ORCH_TEST_QUIET", "PYTHONDONTWRITEBYTECODE")}
        env.update(ORCH_TEST_PYTEST_VENV=str(venv), RECORD=str(record), TMPDIR=str(self.tmpdir),
                   IMPORTS=str(imports_exit), DOCS_LINT=str(docs_lint_exit),
                   PYTEST=str(pytest_exit))
        if path is not None:
            env["PATH"] = "%s:%s" % (path, env.get("PATH", ""))
        run = subprocess.run(["bash", str(ALL_SH)], cwd=str(tmp_path), env=env,
                             stdin=subprocess.DEVNULL, capture_output=True)
        self.code, self.out, self.err = run.returncode, run.stdout.decode(), run.stderr.decode()
        text = record.read_text() if record.exists() else ""
        records = [line.split("\t") for line in text.splitlines()]
        self.calls = [Call(*fields[:4], args=fields[4:]) for fields in records]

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
    linter = run.call(str(REPO / "scripts" / "test" / "docs_lint.py"))
    suite = run.call("-m")

    assert ((linter.name, linter.cwd, linter.quiet),
            (suite.name, suite.cwd, suite.quiet, suite.no_bytecode), suite.args[:4]) == (
        ("python", str(REPO), "1"), ("python", str(REPO / "scripts" / "orch_py"), "1", "1"),
        ["-m", "pytest", "-n", "auto"])


def test_with_no_python_in_the_venv_the_python3_first_on_path_runs(tmp_path):
    plant(tmp_path / "bin", "python3")

    run = Run(tmp_path, tmp_path / "no-venv", path=tmp_path / "bin")

    assert (run.out.splitlines()[-1], sorted({call.name for call in run.calls})) == (
        "all.sh: PASS", ["python3"])


@pytest.mark.parametrize("pytest_exit", [0, 1], ids=["passing", "failing"])
def test_the_run_s_own_temporary_directory_is_gone_after_it(tmp_path, venv, pytest_exit):
    run = Run(tmp_path, venv, pytest_exit=pytest_exit)
    basetemp = next(arg.split("=", 1)[1] for arg in run.call("-m").args
                    if arg.startswith("--basetemp="))

    assert (Path(basetemp).parent.parent, os.path.exists(os.path.dirname(basetemp)),
            list(run.tmpdir.iterdir())) == (run.tmpdir, False, [])


def test_without_pytest_and_its_plugins_neither_part_runs_and_the_run_fails(tmp_path, venv):
    run = Run(tmp_path, venv, imports_exit=1)

    assert ([call.args[0] for call in run.calls],
            "scripts/orch_py/requirements-dev.txt" in run.err,
            run.out.splitlines()[-1], run.code) == (
        ["-c"], True, "all.sh: FAIL (pytest)", 1)
