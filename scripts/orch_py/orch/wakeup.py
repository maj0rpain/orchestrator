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

held_steps is the one shape of a set of steps that is undone on leaving:
the steps run under stops_held, with INT and TERM held back, and the undo
runs under one hold of them and is retried until it has run, so once the
leave has reached held_steps a raising INT or TERM handler on the calling
thread cannot skip it, but for the Python 3.9-only window its docstring
names, with the first exception caught then passed on. Wakeup is built on
it, and so are stops_recorded and the lens bench's run.

stops_recorded is the one way a caller records stops instead of having them
raise: entered inside an armed Wakeup, it leaves an INT or TERM only in the
pipe, for the next wait to read. The autopilot watch holds its read of the
main checkout and its ticks under it, and the lens bench its claude, the gits
of its runs collection and the making of its temporary directory.
"""
from __future__ import annotations

import contextlib
import os
import select
import signal
import subprocess
import time
from typing import Callable, ContextManager, FrozenSet, Iterator, Optional, Tuple, TypeVar

# The signals a wait reports: the ones that ask its caller to stop.
STOP_SIGNALS = frozenset({signal.SIGINT, signal.SIGTERM})
# The most bytes one read of the pipe takes.
_CHUNK = 512
# What held_steps' steps return, and it yields.
T = TypeVar("T")


def do_nothing(signum, frame) -> None:
    """A handler that does nothing: the SIGCHLD one while a Wakeup is
    entered, and stops_recorded's INT and TERM ones. It is there only so the
    C-level handler writes the signal into the pipe."""


@contextlib.contextmanager
def stops_held() -> Iterator[None]:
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


@contextlib.contextmanager
def held_steps(steps: Callable[[contextlib.ExitStack], T]) -> Iterator[T]:
    """Runs <steps>(undo) under stops_held, undo a fresh ExitStack each step
    registers its undo on the moment it has run, and yields what <steps>
    returns. On leaving, and when a step fails, it closes undo, again after
    each exception raised while closing, until a close completes, then
    raises the first one caught. The close holds back the stop signals not
    blocked when it was entered, from the first call leaving makes here
    until the undo has run, so once leaving has reached this generator a
    stop's handler raising cannot skip the undo, and its stop still passes
    on. A raising handler for another signal, or for a stop another thread
    takes, can still fire between two tries, or in ExitStack between taking
    an undo and running it, and skip the rest; on Python 3.10+ the hold
    still ends. On Python 3.9 alone, when a first stop raises before the
    hold begins, a second stop can raise inside the retry's except handler,
    outside every try, and skip the rest too. Also on 3.9 alone, a raising
    handler for another signal, or for a stop another thread takes, can
    fire after the inner finally's try begins and before the unblock,
    leaving INT and TERM held as its exception passes on; the undo has
    run, or an earlier raise has already left it, by then, so such a raise
    skips only the unblock, never the undo. On 3.10+ the guarantee holds as
    stated."""
    undo = contextlib.ExitStack()
    held = STOP_SIGNALS - signal.pthread_sigmask(signal.SIG_BLOCK, ())
    # Set before the try, so the finally starts with a try and each retry
    # with the inner one: Python 3.9 runs a pending handler before almost
    # every instruction, but never before a try's first (SETUP_FINALLY).
    first: Optional[BaseException] = None
    try:
        with stops_held():
            entered = steps(undo)
        yield entered
    finally:
        # Close, unhold, raise the first exception caught. The close is held
        # here rather than by stops_held, whose entry runs frames where a
        # pending handler may raise before its hold starts: this hold is the
        # first call made, the retries run under it, and a retry repeats no
        # undo, as ExitStack pops each callback as it runs.
        try:
            # The loop is not a helper: a call's first instruction, and the
            # one after it returns, are where a pending handler runs, so a
            # helper would let a stop raise before the hold, outside every
            # try, and skip the whole undo.
            while True:
                try:
                    signal.pthread_sigmask(signal.SIG_BLOCK, held)
                    undo.close()
                    break
                # Every exception, a stop among them, is passed on once the
                # undo has run: the first is kept and the close tried again.
                # On Python 3.9 a second stop can still raise here, outside
                # the try, when the first came before the hold began.
                except BaseException as error:
                    if first is None:
                        first = error
        # The hold ends also when a raise escapes the retries, as one between
        # two tries does; the unblock is the first call made, so on Python
        # 3.10+ another signal's raise cannot escape before it. On 3.9 one
        # can, at an instruction after the try's first and before the call.
        finally:
            try:
                signal.pthread_sigmask(signal.SIG_UNBLOCK, held)
            # The first exception caught passes on. A stop held back during
            # the close raises as the hold ends: it passes on only when the
            # close caught nothing, else it becomes the first's __context__.
            finally:
                if first is not None:
                    raise first


def stops_recorded() -> ContextManager[None]:
    """A context of do-nothing INT and TERM handlers while entered,
    record-and-wake: under an armed Wakeup a stop is only written into its
    pipe, where the next wait reads it, and nothing raises, so a child
    started inside is always held by its starter. The child inherits
    neither stop blocked or ignored: a Python handler is reset to the
    default as it executes its program. Enter it inside the Wakeup and leave
    it first, then read the pipe once more (sleep(0)) where a stop that came
    after the last wait must not be lost.

    It is held_steps over the two installs, so no frame of its own lies
    between leaving and held_steps' restore: the handlers are installed
    under the hold, each restore kept the moment its handler is replaced, so
    a stop between the two installs is recorded once both are in. Leaving
    restores the previous handlers, in reverse order, also on an exception,
    under the hold too, so a stop between the two restores reaches the
    previous handler only once both are back; the restore is retried until
    it has run, also when another signal's handler raises during it - but
    for the points held_steps names, where such a raise can still skip the
    rest - and the first exception caught then passes on."""
    return held_steps(_stops_installed)


def _stops_installed(undo: contextlib.ExitStack) -> None:
    """Installs the do-nothing INT and TERM handlers, each previous one's
    restore on <undo> the moment it is replaced."""
    for signum in STOP_SIGNALS:
        undo.callback(signal.signal, signum, signal.signal(signum, do_nothing))


class Wakeup:
    """While entered, routes every arriving signal's number into a
    non-blocking, close-on-exec wakeup pipe (os.pipe's descriptors are
    close-on-exec), full-buffer warnings off, and installs a do-nothing
    SIGCHLD handler, so a child's exit wakes a wait too. It installs no INT
    or TERM handler: the caller does, and it must be a Python one for the
    C-level handler to write the pipe. Leaving it restores the previous
    wakeup fd and SIGCHLD handler and closes the pipe, also on an exception.
    Entering runs its steps through held_steps, with INT and TERM held back
    on this thread, each step's undo kept the moment it has run, so a
    raising handler fires between them only when another thread takes the
    signal: a stop that arrives meanwhile raises once they are all done. A
    failed step, or leaving, holds INT and TERM back again and retries the
    undo until it has run, so once the leave has reached held_steps a
    raising INT or TERM handler on this thread cannot skip it - but for the
    Python 3.9-only window held_steps names - and then passes the first
    exception caught on. Entering it off the main thread
    raises ValueError, as set_wakeup_fd does, leaving both as they were and
    its pipe closed."""

    def __enter__(self) -> Wakeup:
        self._held = held_steps(self._steps)
        # The Wakeup is what held_steps yields, so this frame only returns it:
        # no step of its own follows the yield (the enter-side window).
        return self._held.__enter__()

    def __exit__(self, *exc_info) -> None:
        self._held.__exit__(*exc_info)

    def _steps(self, undo: contextlib.ExitStack) -> Wakeup:
        """Makes the pipe, routes the wakeup fd into it and installs the
        do-nothing SIGCHLD handler, each undo on <undo> once it has run, and
        returns the Wakeup, for held_steps to yield."""
        self._read_fd, self._write_fd = os.pipe()
        undo.callback(os.close, self._read_fd)
        undo.callback(os.close, self._write_fd)
        os.set_blocking(self._read_fd, False)
        os.set_blocking(self._write_fd, False)
        # ValueError off the main thread, the pipe then closed by the undo.
        previous_fd = signal.set_wakeup_fd(self._write_fd, warn_on_full_buffer=False)
        undo.callback(signal.set_wakeup_fd, previous_fd)
        previous_chld = signal.signal(signal.SIGCHLD, do_nothing)
        undo.callback(signal.signal, signal.SIGCHLD, previous_chld)
        return self

    def now(self) -> float:
        """The clock sleep counts by, in seconds: it never goes back, and only
        the difference of two readings means anything."""
        return time.monotonic()

    def sleep(self, seconds: float) -> FrozenSet[signal.Signals]:
        """Waits up to <seconds> for a stop signal, and returns the stop
        signals it read: empty when the time ran out. A child's exit alone
        only re-waits for the time left."""
        deadline = self.now() + seconds
        while True:
            stops = self._drain()
            left = deadline - self.now()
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
