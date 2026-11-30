"""conftest's stop(*started, group=False), the one way a fixture teardown
stops the processes it started: on real tiny processes, each checked by how it
ended."""
from __future__ import annotations

import os
import signal
import subprocess
import time

import pytest

import conftest
from conftest import stop

GROUPS = pytest.mark.parametrize("group", [False, True], ids=["process", "group"])


@pytest.fixture
def sleepers(monkeypatch):
    """Starts a `sleep 30` leading a process group of its own, each call one
    more: the starter. Its teardown undoes the test's fakes of the kills and
    TEARDOWN_WAIT, then stops every one started, so a case whose stop fails
    leaves nothing behind."""
    started = []

    def start():
        popen = subprocess.Popen(["sleep", "30"], start_new_session=True)
        started.append(popen)
        return popen

    yield start
    monkeypatch.undo()
    stop(*started)


@GROUPS
def test_a_process_already_gone_stops_with_no_error(group):
    popen = subprocess.Popen(["true"], start_new_session=True)
    popen.wait()

    stop(popen, group=group)

    assert popen.returncode == 0


@GROUPS
def test_a_process_is_killed_while_the_test_fakes_kill_and_killpg(
        sleepers, monkeypatch, group):
    popen = sleepers()
    monkeypatch.setattr(os, "kill", lambda pid, sig: None)
    monkeypatch.setattr(os, "killpg", lambda pgid, sig: None)

    stop(popen, group=group)

    assert popen.returncode == -signal.SIGKILL


@GROUPS
def test_a_process_still_there_when_the_wait_runs_out_fails_the_stop_naming_it(
        sleepers, monkeypatch, group):
    popen = sleepers()
    monkeypatch.setattr(conftest, "REAL_KILL", lambda pid, sig: None)
    monkeypatch.setattr(conftest, "REAL_KILLPG", lambda pgid, sig: None)
    monkeypatch.setattr(conftest, "TEARDOWN_WAIT", 0.2)
    start = time.monotonic()

    with pytest.raises(pytest.fail.Exception, match="process %d " % popen.pid):
        stop(popen, group=group)

    assert (time.monotonic() - start < 2, popen.poll()) == (True, None)


@GROUPS
def test_one_process_still_there_leaves_every_other_one_killed(
        sleepers, monkeypatch, group):
    stuck, others = sleepers(), [sleepers(), sleepers()]
    real = conftest.REAL_KILLPG if group else conftest.REAL_KILL

    def all_but_stuck(pid, sig):
        if pid != stuck.pid:
            real(pid, sig)

    monkeypatch.setattr(conftest, "REAL_KILLPG" if group else "REAL_KILL", all_but_stuck)
    monkeypatch.setattr(conftest, "TEARDOWN_WAIT", 0.2)

    with pytest.raises(pytest.fail.Exception) as failed:
        stop(stuck, *others, group=group)

    assert ("process %d " % stuck.pid in str(failed.value),
            [popen.returncode for popen in others]) == (
                True, [-signal.SIGKILL, -signal.SIGKILL])
