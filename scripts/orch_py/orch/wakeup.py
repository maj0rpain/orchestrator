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

import os
import select
import signal
import subprocess
import time
from typing import FrozenSet, Optional, Tuple

# The signals a wait reports: the ones that ask its caller to stop.
STOP_SIGNALS = frozenset({signal.SIGINT, signal.SIGTERM})
# The most bytes one read of the pipe takes.
_CHUNK = 512


def do_nothing(signum, frame) -> None:
    """A handler that does nothing: the SIGCHLD one while entered, and a
    caller's record-and-wake INT and TERM ones. It is there only so the
    C-level handler writes the signal into the pipe."""


class Wakeup:
    """While entered, routes every arriving signal's number into a
    non-blocking, close-on-exec wakeup pipe (os.pipe's descriptors are
    close-on-exec), full-buffer warnings off, and installs a do-nothing
    SIGCHLD handler, so a child's exit wakes a wait too. It installs no INT
    or TERM handler: the caller does, and it must be a Python one for the
    C-level handler to write the pipe. Leaving it restores the previous
    wakeup fd and SIGCHLD handler and closes the pipe, also on an exception.
    Entering it off the main thread raises ValueError, as set_wakeup_fd
    does, leaving both as they were and its pipe closed."""

    def __enter__(self) -> Wakeup:
        self._read_fd, self._write_fd = os.pipe()
        try:
            os.set_blocking(self._read_fd, False)
            os.set_blocking(self._write_fd, False)
            # ValueError off the main thread, the pipe then closed below.
            self._previous_fd = signal.set_wakeup_fd(self._write_fd,
                                                     warn_on_full_buffer=False)
        except BaseException:
            self._close()
            raise
        self._previous_chld = signal.signal(signal.SIGCHLD, do_nothing)
        return self

    def __exit__(self, *exc_info) -> None:
        signal.signal(signal.SIGCHLD, self._previous_chld)
        signal.set_wakeup_fd(self._previous_fd)
        self._close()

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

    def _close(self) -> None:
        os.close(self._read_fd)
        os.close(self._write_fd)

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
