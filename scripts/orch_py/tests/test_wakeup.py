"""orch.wakeup's Wakeup, in-process with real signals and real children: a
stop already in the wakeup pipe cuts a wait short, wherever it arrived; a
child's exit ends a child wait but not a sleep; and leaving restores what
entering replaced."""
from __future__ import annotations

import os
import signal
import subprocess
import threading
import time

import pytest

from conftest import SIGNALS, Interrupted, raise_interrupted, stop
from orch.wakeup import Wakeup
from orch.wakeup import do_nothing as wakeup_do_nothing

# A sleep's seconds no stop test should come near: a stopped sleep returns
# far sooner than this.
LONG = 300
# The most seconds a sleep a stop cut short may take.
AT_ONCE = 5
# A sleep's seconds when the test waits it out.
SHORT = 0.3


def current_wakeup_fd():
    """The process's wakeup fd, left as it is."""
    fd = signal.set_wakeup_fd(-1)
    signal.set_wakeup_fd(fd)
    return fd


def write_stop(signum):
    """Writes <signum>'s byte into the wakeup pipe, as Python's C-level
    handler does the instant a signal arrives, before any Python handler
    runs."""
    os.write(current_wakeup_fd(), bytes([signum]))


def exited(child):
    """Blocks until <child> has exited, leaving it unreaped for its Popen to
    read."""
    os.waitid(os.P_PID, child.pid, os.WEXITED | os.WNOWAIT)


def do_nothing(signum, frame):
    pass


class Boom(Exception):
    """What a test raises inside the context to leave it on an exception."""


def interrupted_on(monkeypatch, handler):
    """A raising INT handler in place, and an INT raised right after the
    SIGCHLD handler is set to <handler>: one that lands just as that step of
    entering or leaving has run."""
    real = signal.signal

    def set_handler(signum, new):
        replaced = real(signum, new)
        if (signum, new) == (signal.SIGCHLD, handler):
            signal.raise_signal(signal.SIGINT)
        return replaced

    real(signal.SIGINT, raise_interrupted)
    monkeypatch.setattr(signal, "signal", set_handler)


def interrupted_before(monkeypatch, hows):
    """A raising INT handler in place, and an INT raised just before each of
    the next pthread_sigmask calls whose how is <hows>' next, in order: one
    that lands just before a hold starts (SIG_BLOCK) or ends (SIG_UNBLOCK).
    Returns the list of the exceptions the handler raises, in order."""
    raised = []
    left = list(hows)
    real = signal.pthread_sigmask

    def record_and_raise(signum, frame):
        raised.append(Interrupted())
        raise raised[-1]

    def sigmask(how, mask):
        if left and how == left[0]:
            left.pop(0)
            signal.raise_signal(signal.SIGINT)
        return real(how, mask)

    signal.signal(signal.SIGINT, record_and_raise)
    monkeypatch.setattr(signal, "pthread_sigmask", sigmask)
    return raised


@pytest.fixture
def previous():
    """A wakeup fd and a SIGCHLD handler already in place before a Wakeup is
    entered: the fd and the handler."""
    read_fd, write_fd = os.pipe()
    os.set_blocking(write_fd, False)
    signal.set_wakeup_fd(write_fd)
    signal.signal(signal.SIGCHLD, do_nothing)
    yield write_fd, do_nothing
    os.close(read_fd)
    os.close(write_fd)


def open_fds():
    """The file descriptors this process has open."""
    return sorted(os.listdir("/dev/fd"))


@pytest.fixture(autouse=True)
def handlers():
    """Do-nothing INT and TERM handlers, the way the watch installs them,
    with the process's wakeup fd and INT, TERM and SIGCHLD handlers put back
    after the test."""
    saved = {signum: signal.getsignal(signum)
             for signum in (signal.SIGINT, signal.SIGTERM, signal.SIGCHLD)}
    saved_fd = current_wakeup_fd()
    signal.signal(signal.SIGINT, do_nothing)
    signal.signal(signal.SIGTERM, do_nothing)
    yield
    signal.set_wakeup_fd(saved_fd)
    for signum, handler in saved.items():
        signal.signal(signum, handler)


def timed(call):
    """<call>'s answer and the seconds it took."""
    start = time.monotonic()
    answer = call()
    return answer, time.monotonic() - start


@SIGNALS
def test_a_real_signal_while_a_sleep_blocks_cuts_it_short_naming_it(signum):
    sender = threading.Timer(0.1, os.kill, (os.getpid(), signum))
    with Wakeup() as wakeup:
        sender.start()
        stops, seconds = timed(lambda: wakeup.sleep(LONG))
    sender.join()

    assert stops == {signum}
    assert seconds < AT_ONCE


@SIGNALS
def test_a_signal_raised_just_before_a_sleep_cuts_it_short_naming_it(signum):
    with Wakeup() as wakeup:
        signal.raise_signal(signum)
        stops, seconds = timed(lambda: wakeup.sleep(LONG))

    assert stops == {signum}
    assert seconds < AT_ONCE


def test_a_sleep_with_no_signal_returns_after_its_time_with_no_stop():
    with Wakeup() as wakeup:
        stops, seconds = timed(lambda: wakeup.sleep(SHORT))

    assert stops == frozenset()
    assert seconds >= SHORT


def test_a_child_exiting_during_a_sleep_does_not_end_it_early():
    with Wakeup() as wakeup:
        child = subprocess.Popen(["sleep", "0.1"])
        stops, seconds = timed(lambda: wakeup.sleep(SHORT))
    child.wait()

    assert stops == frozenset()
    assert seconds >= SHORT


def test_a_childs_exit_ends_a_wait_with_no_stop_and_its_returncode():
    with Wakeup() as wakeup:
        child = subprocess.Popen(["sh", "-c", "sleep 0.1; exit 3"])
        answer = wakeup.wait(child)

    assert answer == (frozenset(), 3)


def test_a_child_that_exited_before_the_wait_ends_it_with_its_returncode():
    with Wakeup() as wakeup:
        child = subprocess.Popen(["sh", "-c", "exit 3"])
        exited(child)
        answer = wakeup.wait(child)

    assert answer == (frozenset(), 3)


def test_a_child_killed_by_a_signal_ends_a_wait_with_a_negative_returncode():
    with Wakeup() as wakeup:
        child = subprocess.Popen(["sleep", str(LONG)])
        child.terminate()
        answer = wakeup.wait(child)

    assert answer == (frozenset(), -signal.SIGTERM)


@SIGNALS
def test_a_stop_ends_a_wait_while_the_child_runs_with_no_returncode(signum):
    child = subprocess.Popen(["sleep", str(LONG)])
    try:
        with Wakeup() as wakeup:
            write_stop(signum)
            (stops, returncode), seconds = timed(lambda: wakeup.wait(child))
    finally:
        stop(child)

    assert (stops, returncode) == ({signum}, None)
    assert seconds < AT_ONCE


@SIGNALS
def test_a_stop_written_after_the_child_exited_returns_both(signum):
    with Wakeup() as wakeup:
        child = subprocess.Popen(["true"])
        exited(child)
        write_stop(signum)
        answer = wakeup.wait(child)

    assert answer == ({signum}, 0)


def test_leaving_restores_the_previous_wakeup_fd_and_sigchld_handler(previous):
    with Wakeup():
        pass

    assert (current_wakeup_fd(), signal.getsignal(signal.SIGCHLD)) == previous


def test_leaving_on_an_exception_restores_them_too(previous):
    with pytest.raises(Boom):
        with Wakeup():
            raise Boom()

    assert (current_wakeup_fd(), signal.getsignal(signal.SIGCHLD)) == previous


def test_entering_off_the_main_thread_raises_and_changes_nothing(previous):
    raised = []
    fds = open_fds()

    def enter():
        try:
            Wakeup().__enter__()
        except ValueError as error:
            raised.append(error)

    thread = threading.Thread(target=enter)
    thread.start()
    thread.join()

    assert len(raised) == 1
    assert (current_wakeup_fd(), signal.getsignal(signal.SIGCHLD)) == previous
    assert open_fds() == fds


def test_an_int_whose_handler_raises_while_entering_leaves_everything_as_it_was(
        previous, monkeypatch):
    fds = open_fds()
    interrupted_on(monkeypatch, wakeup_do_nothing)

    with pytest.raises(Interrupted):
        with Wakeup():
            pass

    assert (current_wakeup_fd(), signal.getsignal(signal.SIGCHLD), open_fds()) == (
        *previous, fds)


def test_an_int_whose_handler_raises_while_leaving_still_restores_everything(
        previous, monkeypatch):
    fds = open_fds()
    interrupted_on(monkeypatch, previous[1])

    with pytest.raises(Interrupted):
        with Wakeup():
            pass

    assert (current_wakeup_fd(), signal.getsignal(signal.SIGCHLD), open_fds()) == (
        *previous, fds)


def test_an_int_raised_as_leaving_starts_its_hold_still_restores_everything(
        previous, monkeypatch):
    fds = open_fds()

    with pytest.raises(Interrupted):
        with Wakeup():
            interrupted_before(monkeypatch, [signal.SIG_BLOCK])

    assert (current_wakeup_fd(), signal.getsignal(signal.SIGCHLD), open_fds()) == (
        *previous, fds)


def test_an_int_raised_as_a_failed_enter_starts_its_undo_passes_on_after_it(
        previous, monkeypatch):
    fds = open_fds()
    raised = interrupted_before(monkeypatch, [signal.SIG_UNBLOCK, signal.SIG_BLOCK])

    with pytest.raises(Interrupted) as passed:
        with Wakeup():
            pass

    assert (passed.value, passed.value.__context__) == (raised[1], raised[0])
    assert (current_wakeup_fd(), signal.getsignal(signal.SIGCHLD), open_fds()) == (
        *previous, fds)


def test_a_second_int_as_the_undo_is_retried_still_restores_and_passes_the_first(
        previous, monkeypatch):
    fds = open_fds()

    with pytest.raises(Interrupted) as passed:
        with Wakeup():
            raised = interrupted_before(
                monkeypatch, [signal.SIG_BLOCK, signal.SIG_BLOCK])

    assert (passed.value, len(raised)) == (raised[0], 2)
    assert (current_wakeup_fd(), signal.getsignal(signal.SIGCHLD), open_fds()) == (
        *previous, fds)


def test_an_int_as_leaving_on_an_exception_starts_passes_on_after_the_exception(
        previous, monkeypatch):
    fds = open_fds()

    with pytest.raises(Interrupted) as passed:
        with Wakeup():
            interrupted_before(monkeypatch, [signal.SIG_BLOCK])
            raise Boom()

    assert isinstance(passed.value.__context__, Boom)
    assert (current_wakeup_fd(), signal.getsignal(signal.SIGCHLD), open_fds()) == (
        *previous, fds)
