"""orch.wakeup's Wakeup, in-process with real signals and real children: a
stop already in the wakeup pipe cuts a wait short, wherever it arrived; a
child's exit ends a child wait but not a sleep; and leaving restores what
entering replaced."""
from __future__ import annotations

import contextlib
import dis
import os
import signal
import subprocess
import sys
import threading
import time

import pytest

from conftest import SIGNALS, Interrupted, raise_interrupted, raised_before, stop
from orch import wakeup
from orch.wakeup import STOP_SIGNALS, Wakeup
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


def blocked():
    """The signals blocked on this thread."""
    return signal.pthread_sigmask(signal.SIG_BLOCK, ())


@pytest.fixture(autouse=True)
def handlers():
    """Do-nothing INT and TERM handlers, the way the watch installs them,
    with the process's wakeup fd, signal mask and INT, TERM, SIGCHLD and
    SIGUSR1 handlers put back after the test."""
    saved = {signum: signal.getsignal(signum) for signum
             in (signal.SIGINT, signal.SIGTERM, signal.SIGCHLD, signal.SIGUSR1)}
    saved_fd = current_wakeup_fd()
    saved_mask = blocked()
    signal.signal(signal.SIGINT, do_nothing)
    signal.signal(signal.SIGTERM, do_nothing)
    yield
    # The mask goes back first, so a stop it held lands on a do-nothing handler.
    signal.pthread_sigmask(signal.SIG_SETMASK, saved_mask)
    signal.set_wakeup_fd(saved_fd)
    for signum, handler in saved.items():
        signal.signal(signum, handler)


def stops_at(signum, numbers, passed):
    """The trace and profile functions for a Wakeup's leave that count, in
    <passed>, each point of the wakeup module's own frames where the
    interpreter may run a pending signal's handler - a frame's first
    instruction on entry or resume, the one after a call, a backward jump -
    and raise a real <signum> at each point whose number, from 0, is in
    <numbers>: one that lands there, held back by any hold then in place.
    Wakeup.__exit__'s frame is left out: it is the residual window before
    the leave reaches held_steps. A raise in a trace function switches
    tracing off, so the profile function, which a raise in the trace
    function leaves on, switches it back on for the next point."""
    # Each traced frame's last instruction's name, "exception" once one is
    # raised there; a frame not in it has just been entered or resumed.
    before = {}

    def traced(frame):
        return (frame.f_code.co_filename == wakeup.__file__
                and frame.f_code is not Wakeup.__exit__.__code__)

    def opcode(frame, event, arg):
        if event == "exception":
            before[frame] = "exception"
        if event != "opcode":
            return opcode
        instruction = next(each for each in dis.get_instructions(frame.f_code)
                           if each.offset == frame.f_lasti)
        backward = (instruction.opcode in dis.hasjrel + dis.hasjabs
                    and instruction.argval <= instruction.offset)
        last_opname = before.get(frame)
        before[frame] = instruction.opname
        if last_opname is None or last_opname.startswith("CALL") or backward:
            passed.append(instruction)
            if len(passed) - 1 in numbers:
                signal.raise_signal(signum)
        return opcode

    def call(frame, event, arg):
        if not traced(frame):
            return None
        before.pop(frame, None)
        frame.f_trace_opcodes = True
        return opcode

    def rearm(frame, event, arg):
        if sys.gettrace() is not None:
            return
        sys.settrace(call)
        while frame is not None:
            if traced(frame):
                before[frame] = "exception"
                frame.f_trace, frame.f_trace_opcodes = opcode, True
            frame = frame.f_back

    return call, rearm


def leave_with(signum, numbers):
    """Enters and leaves a Wakeup with a real <signum>, its handler raising,
    landing at each point of the leave whose number is in <numbers>
    (stops_at's), the Interrupted that passes on caught, and returns the
    number of points that leave passed."""
    passed = []
    trace, profile = stops_at(signum, numbers, passed)
    signal.signal(signum, raise_interrupted)
    with contextlib.suppress(Interrupted):
        try:
            with Wakeup():
                sys.setprofile(profile)
                sys.settrace(trace)
        finally:
            sys.setprofile(None)
            sys.settrace(None)
    return len(passed)


def changed_by_leaving(numbers, before_entering):
    """Whether a Wakeup left with an INT landing at each point of its leave
    whose number is in <numbers> (stops_at's) leaves the wakeup fd, the
    SIGCHLD handler or the open fds other than as they were before it was
    entered, and the number of points that leave passed."""
    fds = open_fds()
    points = leave_with(signal.SIGINT, numbers)
    left = (current_wakeup_fd(), signal.getsignal(signal.SIGCHLD), open_fds())
    return left != (*before_entering, fds), points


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
            raised_before(monkeypatch, signal.SIGINT, [signal.SIG_BLOCK], [])

    assert (current_wakeup_fd(), signal.getsignal(signal.SIGCHLD), open_fds()) == (
        *previous, fds)


def test_an_int_raised_as_a_failed_enter_starts_its_undo_passes_on_after_it(
        previous, monkeypatch):
    fds = open_fds()
    raised = []
    raised_before(monkeypatch, signal.SIGINT, [signal.SIG_UNBLOCK, signal.SIG_BLOCK], raised)

    with pytest.raises(Interrupted) as passed:
        with Wakeup():
            pass

    assert (passed.value, passed.value.__context__) == (raised[1], raised[0])
    assert (current_wakeup_fd(), signal.getsignal(signal.SIGCHLD), open_fds()) == (
        *previous, fds)


def test_a_second_int_as_the_undo_is_retried_still_restores_and_passes_the_first(
        previous, monkeypatch):
    fds = open_fds()

    raised = []
    with pytest.raises(Interrupted) as passed:
        with Wakeup():
            raised_before(monkeypatch, signal.SIGINT, [signal.SIG_BLOCK, signal.SIG_BLOCK],
                          raised)

    assert (passed.value, len(raised)) == (raised[0], 2)
    assert (current_wakeup_fd(), signal.getsignal(signal.SIGCHLD), open_fds()) == (
        *previous, fds)


def test_an_int_as_leaving_on_an_exception_starts_passes_on_after_the_exception(
        previous, monkeypatch):
    fds = open_fds()

    with pytest.raises(Interrupted) as passed:
        with Wakeup():
            raised_before(monkeypatch, signal.SIGINT, [signal.SIG_BLOCK], [])
            raise Boom()

    assert isinstance(passed.value.__context__, Boom)
    assert (current_wakeup_fd(), signal.getsignal(signal.SIGCHLD), open_fds()) == (
        *previous, fds)


def test_two_ints_landing_anywhere_in_leaving_past_its_residual_window_restore_everything(
        previous):
    _, points = changed_by_leaving((), previous)
    pairs = [(first, second) for first in range(points)
             for second in range(first + 1, 2 * points)]

    changed = next((pair for pair in pairs if changed_by_leaving(pair, previous)[0]), None)

    assert changed is None


def test_another_signals_raise_anywhere_in_leaving_leaves_int_and_term_unblocked():
    still_held = {}
    for point in range(leave_with(signal.SIGUSR1, ())):
        leave_with(signal.SIGUSR1, (point,))
        held = blocked() & STOP_SIGNALS
        if held:
            still_held[point] = held
            signal.pthread_sigmask(signal.SIG_UNBLOCK, held)

    assert still_held == {}
