"""conftest's stop(proc, group=False), the one way a fixture teardown stops a
process it started: on real tiny processes, each checked by how it ended."""
from __future__ import annotations

import os
import signal
import subprocess
import time

import pytest

import conftest
from conftest import stop

GROUPS = pytest.mark.parametrize("group", [False, True], ids=["process", "group"])


def sleeper():
    """A started `sleep 30`, leading a process group of its own."""
    return subprocess.Popen(["sleep", "30"], start_new_session=True)


@GROUPS
def test_a_process_already_gone_stops_with_no_error(group):
    proc = subprocess.Popen(["true"], start_new_session=True)
    proc.wait()

    stop(proc, group=group)

    assert proc.returncode == 0


@GROUPS
def test_a_process_is_killed_while_the_test_fakes_kill_and_killpg(monkeypatch, group):
    proc = sleeper()
    monkeypatch.setattr(os, "kill", lambda pid, sig: None)
    monkeypatch.setattr(os, "killpg", lambda pgid, sig: None)

    stop(proc, group=group)

    assert proc.returncode == -signal.SIGKILL


@GROUPS
def test_a_process_still_there_when_the_wait_runs_out_fails_the_stop_naming_it(
        monkeypatch, group):
    proc = sleeper()
    monkeypatch.setattr(conftest, "REAL_KILL", lambda pid, sig: None)
    monkeypatch.setattr(conftest, "REAL_KILLPG", lambda pgid, sig: None)
    monkeypatch.setattr(conftest, "TEARDOWN_WAIT", 0.2)
    start = time.monotonic()

    with pytest.raises(pytest.fail.Exception, match="process %d " % proc.pid):
        stop(proc, group=group)

    assert (time.monotonic() - start < 2, proc.poll()) == (True, None)
    monkeypatch.undo()
    stop(proc)
