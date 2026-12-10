"""The signal-safe wait: a wait that a signal which has already arrived still
cuts short.

A Python signal handler runs only between bytecodes or when a blocking call
returns interrupted, so a signal that lands just before a blocking call
blocks is acted on only when the call returns. Wakeup closes that gap:
while it is entered, Python's C-level handler writes each arriving signal's
number into a wakeup pipe (signal.set_wakeup_fd) the instant it arrives, and
its waits select on that pipe, so a byte already written ends them at once.
The pipe is the record: each wait drains it and returns the stop signals
(INT, TERM) among the bytes it read.
"""
from __future__ import annotations

import contextlib
import os
import select
import signal
import subprocess
import time
from typing import FrozenSet, Iterator, Optional, Tuple

# The signals a wait reports: the ones that ask its caller to stop.
STOP_SIGNALS = frozenset({signal.SIGINT, signal.SIGTERM})
# The most bytes one read of the pipe takes.
_CHUNK = 512


def do_nothing(signum, frame) -> None:
    """A handler that does nothing: the SIGCHLD one while entered, and a
    caller's record-and-wake INT and TERM ones. It is there only so the
    C-level handler writes the signal into the pipe."""


@contextlib.contextmanager
def _stops_held() -> Iterator[None]:
    """Blocks the stop signals not already blocked on this thread while
    entered, so a raising INT or TERM handler cannot fire between the steps
    run inside - unless another thread of the process takes the signal; one
    that arrives meanwhile is delivered, and its handler runs, as it is
    left. Start no child inside: it would inherit the mask."""
    held = STOP_SIGNALS - signal.pthread_sigmask(signal.SIG_BLOCK, ())
    try:
        signal.pthread_sigmask(signal.SIG_BLOCK, held)
        yield
    finally:
        signal.pthread_sigmask(signal.SIG_UNBLOCK, held)


class Wakeup:
    """While entered, routes every arriving signal's number into a
    non-blocking, close-on-exec wakeup pipe (os.pipe's descriptors are
    close-on-exec), full-buffer warnings off, and installs a do-nothing
    SIGCHLD handler, so a child's exit wakes a wait too. It installs no INT
    or TERM handler: the caller does, and it must be a Python one for the
    C-level handler to write the pipe. Leaving it restores the previous
    wakeup fd and SIGCHLD handler and closes the pipe, also on an exception.
    Entering and leaving run their steps with INT and TERM held back on this
    thread (_stops_held), each step's undo kept the moment it has run, so a
    raising handler fires between them only when another thread takes the
    signal: a stop that arrives meanwhile raises once they are all done, and
    one raised as entering ends undoes it all.
    Entering it off the main thread raises ValueError, as set_wakeup_fd
    does, leaving both as they were and its pipe closed."""

    def __enter__(self) -> Wakeup:
        undo = contextlib.ExitStack()
        try:
            with _stops_held():
                self._read_fd, self._write_fd = os.pipe()
                undo.callback(os.close, self._read_fd)
                undo.callback(os.close, self._write_fd)
                os.set_blocking(self._read_fd, False)
                os.set_blocking(self._write_fd, False)
                # ValueError off the main thread, the pipe then closed below.
                previous_fd = signal.set_wakeup_fd(self._write_fd, warn_on_full_buffer=False)
                undo.callback(signal.set_wakeup_fd, previous_fd)
                previous_chld = signal.signal(signal.SIGCHLD, do_nothing)
                undo.callback(signal.signal, signal.SIGCHLD, previous_chld)
        except BaseException:
            with _stops_held():
                undo.close()
            raise
        self._undo = undo
        return self

    def __exit__(self, *exc_info) -> None:
        with _stops_held():
            self._undo.close()

    def sleep(self, seconds: float) -> FrozenSet[signal.Signals]:
        """Waits up to <seconds> for a stop signal, and returns the stop
        signals it read: empty when the time ran out. A child's exit alone
        only re-waits for the time left."""
        deadline = time.monotonic() + seconds
        while True:
            stops = self._drain()
            left = deadline - time.monotonic()
            if stops or left <= 0:
                return stops
            select.select([self._read_fd], [], [], left)

    def wait(self, child: subprocess.Popen
             ) -> Tuple[FrozenSet[signal.Signals], Optional[int]]:
        """Waits until <child> has exited or a stop signal is read, and
        returns both: the stop signals it read (empty when none was) and
        <child>'s Popen returncode (None while it still runs). A drain that
        reads a child's exit and a stop together returns both, so a stop is
        never dropped."""
        while True:
            stops = self._drain()
            returncode = child.poll()
            if stops or returncode is not None:
                return stops, returncode
            select.select([self._read_fd], [], [])

    def _drain(self) -> FrozenSet[signal.Signals]:
        """Empties the pipe and returns the stop signals among its bytes."""
        read = b""
        while True:
            try:
                chunk = os.read(self._read_fd, _CHUNK)
            except BlockingIOError:
                break
            read += chunk
        return frozenset(signal.Signals(number) for number in read
                         if number in STOP_SIGNALS)
