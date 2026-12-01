"""The protocol bound, tests/protocol_bound.py: a small suite written into
tmp_path, whose conftest loads the hook in one line, run by pytest as a
process; only its duration, exit status, stdout and stderr are asserted. Its
one test fails, so pytest-timeout cancels its own timer, and then its fixture
teardown sleeps. Each run takes seconds, so the module starts them all at
once and each test reads its own."""
from __future__ import annotations

import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parent
# The suite's conftest: the one line that loads the hook.
HOOK_LINE = "from protocol_bound import *\n"
# The suite's one test: <marker> above it, its call sleeping CALL seconds
# before it fails, its fixture's teardown then sleeping TEARDOWN.
SUITE = """import time

import pytest

CALL = {call}
TEARDOWN = {teardown}


@pytest.fixture
def slow_teardown():
    yield
    time.sleep(TEARDOWN)

{marker}
def test_fails(slow_teardown):
    time.sleep(CALL)
    assert False
"""
# What faulthandler prints over each thread's stack it dumps.
STACK_DUMP = "most recent call first"
# Well under the 30 s a hung teardown or call sleeps.
WELL_UNDER = 20


class Run:
    """One run of the suite in <directory> with <args>, in <base> - the
    environment, read before any run's thread starts - updated with <env>:
    its exit, stdout, stderr and how long it took."""

    def __init__(self, directory, *args, base, env=None, stdin=b""):
        environ = dict(base)
        environ.update(env or {})
        start = time.monotonic()
        run = subprocess.run([sys.executable, "-m", "pytest", "-p", "no:cacheprovider", *args],
                             cwd=str(directory), env=environ, input=stdin, capture_output=True,
                             timeout=60)
        self.elapsed = time.monotonic() - start
        self.code = run.returncode
        self.out = run.stdout.decode()
        self.err = run.stderr.decode()


def suite(directory, teardown=30, call=0, marker="", ini=""):
    """The suite written into <directory>: its settings, the tests folder on
    the module path and <ini> beneath, the one-line conftest and the one
    test."""
    (directory / "pytest.ini").write_text("[pytest]\npythonpath = %s\n%s" % (TESTS, ini))
    (directory / "conftest.py").write_text(HOOK_LINE)
    (directory / "test_hang.py").write_text(
        SUITE.format(call=call, teardown=teardown, marker=marker))
    return directory


# Each case's suite, then how it is run.
CASES = {
    "hung-teardown": ({}, dict(args=("--timeout=1",))),
    "no-faulthandler-plugin": ({}, dict(args=("-p", "no:faulthandler", "--timeout=1"))),
    "xdist": ({}, dict(args=("-n", "1", "--timeout=1"))),
    "marker": ({"marker": "@pytest.mark.timeout(2)"}, dict(args=("--timeout=1",))),
    "settings": ({"ini": "timeout = 1\n"}, {}),
    "env-over-settings": ({"ini": "timeout = 30\n"}, dict(env={"PYTEST_TIMEOUT": "1"})),
    "option-over-env": ({}, dict(args=("--timeout=1",), env={"PYTEST_TIMEOUT": "30"})),
    "hung-call": ({"teardown": 0, "call": 30}, dict(args=("--timeout=1",))),
    "timeout-off": ({"teardown": 3}, dict(args=("-rf", "--timeout=0"))),
    "pdb": ({"teardown": 3}, dict(args=("-rf", "--timeout=1", "--pdb"), stdin=b"c\n")),
    "trace": ({"teardown": 3}, dict(args=("-rf", "--timeout=1", "--trace"), stdin=b"c\n")),
    "faulthandler-timeout": ({"ini": "faulthandler_timeout = 5\n"}, dict(args=("--timeout=1",))),
}


@pytest.fixture(scope="module")
def runs(tmp_path_factory):
    """Every case's run, all started at once: each case's name to its Run's
    future. The environment is read here, once, before any thread starts:
    under xdist, other modules' tests run on this worker while the threads
    do, and their fixtures change os.environ, which a thread reading it
    would see change under it."""
    base = {name: value for name, value in os.environ.items() if not name.startswith("PYTEST_")}

    def run(name):
        written, how = CASES[name]
        return Run(suite(tmp_path_factory.mktemp(name), **written), *how.get("args", ()),
                   base=base, env=how.get("env"), stdin=how.get("stdin", b""))

    with ThreadPoolExecutor(len(CASES)) as pool:
        yield {name: pool.submit(run, name) for name in CASES}


@pytest.mark.parametrize("case", ["hung-teardown", "no-faulthandler-plugin"])
def test_a_hung_teardown_after_a_failure_is_cut_by_twice_the_timeout_with_every_stack_dumped(
        runs, case):
    run = runs[case].result()

    assert (run.code != 0, STACK_DUMP in run.err) == (True, True), run.err
    assert 2 <= run.elapsed < WELL_UNDER


def test_under_xdist_a_hung_teardown_crashes_its_worker_and_the_run_names_the_test(runs):
    run = runs["xdist"].result()

    assert run.code != 0
    assert "crashed while running 'test_hang.py::test_fails'" in run.out, run.out
    assert run.elapsed < WELL_UNDER


def test_the_timeout_marker_wins_over_the_timeout_option(runs):
    run = runs["marker"].result()

    assert run.code != 0
    assert 4 <= run.elapsed < WELL_UNDER


@pytest.mark.parametrize("case", ["settings", "env-over-settings", "option-over-env"])
def test_the_bound_follows_the_settings_then_the_environment_then_the_option(runs, case):
    run = runs[case].result()

    assert run.code != 0
    assert 2 <= run.elapsed < WELL_UNDER


def test_a_hung_call_fails_by_pytest_timeouts_own_timeout_first(runs):
    run = runs["hung-call"].result()

    assert run.code == 1, run.out + run.err
    assert "FAILED test_hang.py::test_fails - Failed: Timeout" in run.out, run.out


@pytest.mark.parametrize("case", ["timeout-off", "pdb", "trace"])
def test_no_bound_is_armed_with_the_timeout_off_or_a_debugger_on(runs, case):
    run = runs[case].result()

    assert run.code == 1, run.out + run.err
    assert "FAILED test_hang.py::test_fails" in run.out, run.out
    assert STACK_DUMP not in run.err, run.err
    assert run.elapsed >= 3


def test_a_faulthandler_timeout_setting_stops_the_run_before_any_test(runs):
    run = runs["faulthandler-timeout"].result()

    assert run.code == pytest.ExitCode.USAGE_ERROR, run.out + run.err
    assert "faulthandler_timeout" in run.err, run.err
    assert run.elapsed < WELL_UNDER
