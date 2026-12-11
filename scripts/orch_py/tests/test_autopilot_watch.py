"""`orch.sh autopilot watch [--every <seconds>]`, run in-process through
autopilot.run in a FakeGit checkout whose git common directory is under
tmp_path: the host and settings gate it starts with, `--every`, the clone's
watch pidfile in liveness's record format (its process start read from a
fake /proc under ORCH_PROC_DIR), the refusal while another watch is alive
and a dead pidfile replaced, each tick a fresh `orch.sh autopilot tick` from
the fake process starter with a failed one warned, the waits for each tick
and the sleep between ticks from the scripted fake wakeup, INT and TERM
during a tick, as it starts and during the sleep, a second one changing
nothing, the INT and TERM handlers put back also when another signal's
handler raises as they are restored, and the pidfile removed on any other
exit, a wakeup that cannot be armed's included. Ported from the bash autopilot watch
section; the end-to-end checks through orch.sh are test_autopilot_cli.py's."""
from __future__ import annotations

import contextlib
import os
import signal
import subprocess

import pytest

from conftest import (PROC_START as START, SIGNALS, Interrupted, orch_autopilot, proc_add,
                      raise_interrupted)
from orch import autopilot
from orch.git import FakeGit

ORIGIN = "https://github.com/o/r.git"
MODE_KEY = "orchestrator.autopilot.permission-mode"
# The other watch's pid, its process started at START, as this process's is.
OTHER = 4321
TICK = [os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(autopilot.__file__))))), "scripts", "orch.sh"),
    "autopilot", "tick"]


@pytest.fixture
def env(proc, claude_bin):
    return {"ORCHESTRATOR_HOST": "claude", "PATH": str(claude_bin), "ORCH_PROC_DIR": str(proc)}


@pytest.fixture
def common(tmp_path):
    """The clone's git common directory."""
    path = tmp_path / "repo.git"
    path.mkdir()
    return path


@pytest.fixture
def pidfile(common):
    return common / "orchestrator" / "autopilot-watch.pid"


def checkout(root, common, mode="dontAsk"):
    git = FakeGit({"origin": ORIGIN}, toplevel=str(root),
                  local_config={} if mode is None else {MODE_KEY: mode})
    if common is not None:
        git.seed("git_common_dir", answer=str(common))
    return git


class Ended(Exception):
    """What a test's fake wakeup raises to end the watch other than by a
    signal."""


class Tick:
    """A started tick: wait() runs <during> once, then answers <code>."""

    def __init__(self, code=0, during=None):
        self.code = code
        self.during = during
        self.waits = 0
        self.termed = False

    def wait(self):
        self.waits += 1
        if self.waits == 1 and self.during is not None:
            self.during()
        return self.code

    def terminate(self):
        self.termed = True


class Starter:
    """The fake process starter: hands out <ticks> in order, keeping each
    start's arguments, and runs <then> as it returns the first."""

    def __init__(self, *ticks, then=None):
        self.ticks = list(ticks)
        self.starts = []
        self.then = then

    def __call__(self, argv, **kwargs):
        self.starts.append((argv, kwargs))
        if self.then is not None:
            then, self.then = self.then, None
            then()
        return self.ticks.pop(0)


class Wakeup:
    """The scripted fake Wakeup, its own factory, as autopilot.run's wakeup=
    takes one. Each wait for a tick takes the next of <waits>, a step given
    the tick that answers the stop signals read and the tick's returncode;
    once they run out, it waits on the tick itself, reading no stop. Each
    sleep keeps its seconds and takes the next of <sleeps>: None when the
    time ran out, or a signal, raised for real and read; once they run out,
    it raises Ended."""

    def __init__(self, waits=(), sleeps=()):
        self.waits = list(waits)
        self.sleeps = list(sleeps)
        self.slept = []

    def __call__(self):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return None

    def wait(self, tick):
        if not self.waits:
            return frozenset(), tick.wait()
        return self.waits.pop(0)(tick)

    def sleep(self, seconds):
        self.slept.append(seconds)
        if not self.sleeps:
            raise Ended()
        signum = self.sleeps.pop(0)
        if signum is None:
            return frozenset()
        signal.raise_signal(signum)
        return frozenset({signum})


def read(signum, code=None):
    """A wait step that reads <signum>'s stop, already in the pipe as the
    wait starts, with the tick's returncode <code>."""
    return lambda tick: (frozenset({signum}), code)


def arriving(signum):
    """A wait step a real <signum> arrives during, read as a stop while the
    tick still runs."""
    def step(tick):
        signal.raise_signal(signum)
        return frozenset({signum}), None
    return step


def raising(signum):
    return lambda: signal.raise_signal(signum)


def watch(seed, git, env, starter, wakeup, *args):
    """`orch.sh autopilot watch <args>` in-process: its exit code, a
    SystemExit's included."""
    return orch_autopilot(seed, git, env, "watch", *args, starter=starter, wakeup=wakeup)


# --- --every ---------------------------------------------------------------------


@pytest.mark.parametrize("args,seconds", [((), 60), (("--every", "5"), 5),
                                          (("--every", "007"), 7)],
                         ids=["default", "five", "leading-zeros"])
def test_the_watch_sleeps_every_seconds_between_ticks_60_by_default(
        root, seed, common, env, capsys, args, seconds):
    wakeup = Wakeup(sleeps=[None])

    with pytest.raises(Ended):
        watch(seed, checkout(root, common), env, Starter(Tick(), Tick()), wakeup, *args)

    assert wakeup.slept == [seconds, seconds]


@pytest.mark.parametrize("every", ["0", "-1", "abc", "1.5", ""])
def test_every_that_is_no_positive_whole_number_is_refused_starting_nothing(
        root, seed, common, env, pidfile, capsys, every):
    starter = Starter()

    code = watch(seed, checkout(root, common), env, starter, Wakeup(), "--every", every)

    assert (code, capsys.readouterr()) == (1, (
        "", "orch: --every must be a positive whole number of seconds, got: %s\n" % every))
    assert (starter.starts, pidfile.exists()) == ([], False)


# --- the gate ----------------------------------------------------------------------


def test_with_no_permission_mode_the_watch_dies_naming_the_key(
        root, seed, common, env, pidfile, capsys):
    starter = Starter()

    code = watch(seed, checkout(root, common, mode=None), env, starter, Wakeup())

    assert (code, capsys.readouterr()) == (1, (
        "", "orch: %s is not set - choose how headless sessions run (git config %s "
        "<default|acceptEdits|plan|dontAsk|bypassPermissions>)\n" % (MODE_KEY, MODE_KEY)))
    assert (starter.starts, pidfile.exists()) == ([], False)


@pytest.mark.parametrize("host,path", [("junie", "bin"), ("claude", "empty")])
def test_off_claude_code_or_with_no_claude_on_path_the_watch_dies(
        root, seed, common, env, pidfile, capsys, tmp_path, host, path):
    (tmp_path / "empty").mkdir()
    env = dict(env, ORCHESTRATOR_HOST=host, PATH=str(tmp_path / path))
    starter = Starter()

    code = watch(seed, checkout(root, common), env, starter, Wakeup())

    assert (code, capsys.readouterr()) == (1, (
        "", "orch: autopilot is Claude Code only (no headless-session fallback on this host;"
        " see docs/host-capabilities.md)\n"))
    assert (starter.starts, pidfile.exists()) == ([], False)


def test_a_model_outside_claude_code_s_list_is_refused_before_the_pidfile(
        root, seed, common, env, pidfile, capsys):
    git = FakeGit({"origin": ORIGIN}, toplevel=str(root), local_config={
        MODE_KEY: "dontAsk", "orchestrator.autopilot.model": "gpt"})
    git.seed("git_common_dir", answer=str(common))

    code = watch(seed, git, env, Starter(), Wakeup())

    assert code == 1
    assert "orchestrator.autopilot.model" in capsys.readouterr().err
    assert not pidfile.exists()


# --- the pidfile -----------------------------------------------------------------


def test_the_pidfile_holds_this_process_s_record_while_the_watch_runs(
        root, seed, common, env, pidfile, capsys):
    seen = []
    starter = Starter(Tick(during=lambda: seen.append(pidfile.read_text())))

    with pytest.raises(Ended):
        watch(seed, checkout(root, common), env, starter, Wakeup())

    assert seen == ["%d %s\n" % (os.getpid(), START)]


def test_while_another_watch_is_alive_the_watch_is_refused_naming_its_pid(
        root, seed, common, env, proc, pidfile, capsys):
    proc_add(proc, OTHER, START)
    pidfile.parent.mkdir()
    pidfile.write_text("%d %s\n" % (OTHER, START))
    starter = Starter()

    code = watch(seed, checkout(root, common), env, starter, Wakeup())

    assert (code, capsys.readouterr()) == (1, (
        "", "orch: another autopilot watch (pid %d) is already running in this clone\n"
        % OTHER))
    assert (starter.starts, pidfile.read_text()) == ([], "%d %s\n" % (OTHER, START))


@pytest.mark.parametrize("record", ["%d %s\n" % (OTHER, START), "%d 1\n" % OTHER, "garbage", ""],
                         ids=["pid-gone", "pid-reused", "malformed", "empty"])
def test_a_pidfile_whose_process_is_gone_is_replaced(
        root, seed, common, env, proc, pidfile, capsys, record):
    proc_add(proc, OTHER + 1, START)
    if "1\n" in record:
        proc_add(proc, OTHER, "9")
    pidfile.parent.mkdir()
    pidfile.write_text(record)
    seen = []
    starter = Starter(Tick(during=lambda: seen.append(pidfile.read_text())))

    with pytest.raises(Ended):
        watch(seed, checkout(root, common), env, starter, Wakeup())

    assert seen == ["%d %s\n" % (os.getpid(), START)]


def test_a_pidfile_directory_that_cannot_be_made_dies_naming_it(
        root, seed, common, env, capsys):
    (common / "orchestrator").write_text("a file\n")
    starter = Starter()

    code = watch(seed, checkout(root, common), env, starter, Wakeup())

    assert (code, capsys.readouterr()) == (
        1, ("", "orch: could not create %s/orchestrator\n" % common))
    assert starter.starts == []


def test_a_pidfile_that_cannot_be_opened_dies_naming_it(
        root, seed, common, env, pidfile, capsys):
    pidfile.mkdir(parents=True)
    starter = Starter()

    code = watch(seed, checkout(root, common), env, starter, Wakeup())

    assert (code, capsys.readouterr()) == (1, ("", "orch: could not write %s\n" % pidfile))
    assert (starter.starts, pidfile.is_dir()) == ([], True)


def test_with_no_git_common_directory_the_watch_dies(root, seed, env, capsys):
    starter = Starter()

    code = watch(seed, checkout(root, None), env, starter, Wakeup())

    assert (code, capsys.readouterr()) == (
        1, ("", "orch: could not find the clone's git common directory\n"))
    assert starter.starts == []


def test_an_unreadable_own_start_time_ends_the_watch_with_exit_1_and_no_pidfile(
        root, seed, common, env, proc, pidfile, capsys):
    (proc / str(os.getpid()) / "stat").write_text("garbage\n")
    starter = Starter()

    code = watch(seed, checkout(root, common), env, starter, Wakeup())

    assert (code, capsys.readouterr()) == (
        1, ("", "orch: could not read the start time of pid %d\n" % os.getpid()))
    assert (starter.starts, pidfile.exists()) == ([], False)


# --- the ticks -------------------------------------------------------------------


def test_each_tick_is_a_fresh_orch_sh_autopilot_tick_its_stdout_dropped(
        root, seed, common, env, capsys):
    starter = Starter(Tick(), Tick())

    with pytest.raises(Ended):
        watch(seed, checkout(root, common), env, starter, Wakeup(sleeps=[None]))

    assert starter.starts == [(TICK, {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL})] * 2
    assert capsys.readouterr() == ("", "")


@pytest.mark.parametrize("code,shown", [(3, 3), (-9, 137)], ids=["exit", "killed"])
def test_a_failed_tick_is_warned_and_the_watch_ticks_again(
        root, seed, common, env, pidfile, capsys, code, shown):
    starter = Starter(Tick(code), Tick())

    with pytest.raises(Ended):
        watch(seed, checkout(root, common), env, starter, Wakeup(sleeps=[None]), "--every", "5")

    assert len(starter.starts) == 2
    assert capsys.readouterr() == ("", (
        "orch: autopilot watch: the tick failed (exit %d); trying again in 5s\n" % shown))


@pytest.mark.parametrize("error,shown", [(FileNotFoundError, 127), (PermissionError, 126)],
                         ids=["missing", "not-executable"])
def test_a_tick_that_cannot_start_is_warned_as_the_shell_s_exit(
        root, seed, common, env, capsys, error, shown):
    def starter(argv, **kwargs):
        raise error("orch.sh")

    with pytest.raises(Ended):
        watch(seed, checkout(root, common), env, starter, Wakeup(), "--every", "5")

    assert capsys.readouterr().err == (
        "orch: autopilot watch: the tick failed (exit %d); trying again in 5s\n" % shown)


# --- INT and TERM ----------------------------------------------------------------

@SIGNALS
def test_a_signal_during_a_tick_terms_it_waits_for_it_and_exits_0(
        root, seed, common, env, pidfile, capsys, signum):
    seen = []
    tick = Tick(code=-15)
    tick.terminate = lambda: seen.append(("termed", pidfile.exists()))
    wakeup = Wakeup(waits=[arriving(signum)])

    code = watch(seed, checkout(root, common), env, Starter(tick), wakeup)

    assert (code, capsys.readouterr()) == (0, ("", ""))
    assert (seen, tick.waits, wakeup.slept, pidfile.exists()) == (
        [("termed", False)], 1, [], False)


@SIGNALS
def test_a_signal_as_the_tick_starts_raises_nothing_and_its_stop_terms_the_tick(
        root, seed, common, env, pidfile, capsys, signum):
    tick = Tick(code=-15)
    wakeup = Wakeup(waits=[read(signum)])

    code = watch(seed, checkout(root, common), env, Starter(tick, then=raising(signum)), wakeup)

    assert (code, capsys.readouterr()) == (0, ("", ""))
    assert (tick.termed, tick.waits, wakeup.slept, pidfile.exists()) == (True, 1, [], False)


@SIGNALS
def test_a_wait_reading_a_stop_and_the_tick_s_end_stops_the_watch(
        root, seed, common, env, pidfile, capsys, signum):
    wakeup = Wakeup(waits=[read(signum, code=1)])

    code = watch(seed, checkout(root, common), env, Starter(Tick(1)), wakeup)

    assert (code, capsys.readouterr()) == (0, ("", ""))
    assert (wakeup.slept, pidfile.exists()) == ([], False)


@SIGNALS
def test_a_second_signal_while_the_termed_tick_is_waited_for_changes_nothing(
        root, seed, common, env, pidfile, capsys, signum):
    tick = Tick(code=-15, during=raising(signum))
    wakeup = Wakeup(waits=[read(signum)])

    code = watch(seed, checkout(root, common), env, Starter(tick), wakeup)

    assert (code, capsys.readouterr()) == (0, ("", ""))
    assert (tick.termed, tick.waits, pidfile.exists()) == (True, 1, False)


@SIGNALS
def test_a_signal_during_the_sleep_cuts_it_short_and_exits_0(
        root, seed, common, env, pidfile, capsys, signum):
    tick = Tick()
    starter = Starter(tick, Tick())

    code = watch(seed, checkout(root, common), env, starter, Wakeup(sleeps=[signum]))

    assert (code, capsys.readouterr()) == (0, ("", ""))
    assert (len(starter.starts), tick.termed, pidfile.exists()) == (1, False, False)


ENDINGS = pytest.mark.parametrize("ending", ["tick", "sleep", "exception"])


@SIGNALS
@ENDINGS
def test_the_watch_leaves_the_signal_handlers_as_it_found_them(
        root, seed, common, env, capsys, signum, ending):
    before = signal.getsignal(signum)
    wakeup, ends = {"tick": (Wakeup(waits=[arriving(signum)]), contextlib.nullcontext()),
                    "sleep": (Wakeup(sleeps=[signum]), contextlib.nullcontext()),
                    "exception": (Wakeup(), pytest.raises(Ended))}[ending]

    with ends:
        watch(seed, checkout(root, common), env, Starter(Tick()), wakeup)

    assert signal.getsignal(signum) is before


STOPS = (signal.SIGINT, signal.SIGTERM)


@pytest.fixture
def raising_stops():
    """Raising INT and TERM handlers in place before the watch, and the
    process's own put back after the test."""
    real = signal.signal
    saved = {signum: real(signum, raise_interrupted) for signum in STOPS}
    yield
    for signum, handler in saved.items():
        real(signum, handler)


def stop_raised_once_set(monkeypatch, handler, pick):
    """A stop raised for real the first time the watch sets INT or TERM to
    <handler>: <pick>(the signal just set). It lands right between the
    watch's two handler steps."""
    real = signal.signal
    raised = []

    def set_handler(signum, new):
        previous = real(signum, new)
        if signum in STOPS and new is handler and not raised:
            raised.append(pick(signum))
            signal.raise_signal(raised[0])
        return previous

    monkeypatch.setattr(signal, "signal", set_handler)


def test_a_stop_between_installing_the_two_handlers_is_recorded_and_both_come_back(
        root, seed, common, env, capsys, raising_stops, monkeypatch):
    other = {signal.SIGINT: signal.SIGTERM, signal.SIGTERM: signal.SIGINT}
    stop_raised_once_set(monkeypatch, autopilot.do_nothing, other.get)

    with pytest.raises(Ended):
        watch(seed, checkout(root, common), env, Starter(Tick()), Wakeup())

    assert [signal.getsignal(signum) for signum in STOPS] == [raise_interrupted] * 2


def test_a_stop_between_restoring_the_two_handlers_raises_only_once_both_are_back(
        root, seed, common, env, capsys, raising_stops, monkeypatch):
    stop_raised_once_set(monkeypatch, raise_interrupted, lambda signum: signum)

    with pytest.raises(Interrupted):
        watch(seed, checkout(root, common), env, Starter(Tick()), Wakeup())

    assert [signal.getsignal(signum) for signum in STOPS] == [raise_interrupted] * 2


@pytest.fixture
def raising_usr1():
    """A raising SIGUSR1 handler in place, another signal than a stop, and
    the process's own put back after the test: the list of the exceptions
    it raises, in order."""
    raised = []

    def record_and_raise(signum, frame):
        raised.append(Interrupted())
        raise raised[-1]

    saved = signal.signal(signal.SIGUSR1, record_and_raise)
    yield raised
    signal.signal(signal.SIGUSR1, saved)


def usr1_before_the_next_block(monkeypatch):
    """A SIGUSR1 raised for real just before the next
    pthread_sigmask(SIG_BLOCK, ...) blocks, once: the first step of the
    next hold."""
    real = signal.pthread_sigmask

    def sigmask(how, mask):
        if how == signal.SIG_BLOCK:
            monkeypatch.setattr(signal, "pthread_sigmask", real)
            signal.raise_signal(signal.SIGUSR1)
        return real(how, mask)

    monkeypatch.setattr(signal, "pthread_sigmask", sigmask)


def test_another_signal_raising_as_the_handlers_are_restored_passes_on_and_both_come_back(
        root, seed, common, env, capsys, raising_stops, raising_usr1, monkeypatch):
    # The tick is waited for once the stop is read, as the watch's body ends.
    tick = Tick(during=lambda: usr1_before_the_next_block(monkeypatch))
    wakeup = Wakeup(waits=[read(signal.SIGINT)])

    with pytest.raises(Interrupted) as passed:
        watch(seed, checkout(root, common), env, Starter(tick), wakeup)

    assert passed.value is raising_usr1[0]
    assert [signal.getsignal(signum) for signum in STOPS] == [raise_interrupted] * 2


# --- any other exit ----------------------------------------------------------------


def test_a_watch_ending_other_than_by_int_or_term_removes_its_pidfile(
        root, seed, common, env, pidfile, capsys):
    seen = []
    starter = Starter(Tick(during=lambda: seen.append(pidfile.exists())))

    with pytest.raises(Ended):
        watch(seed, checkout(root, common), env, starter, Wakeup())

    assert (seen, pidfile.exists()) == ([True], False)


class Unarmable(Wakeup):
    """A fake wakeup that cannot be armed, as off the main thread."""

    def __enter__(self):
        raise ValueError("set_wakeup_fd only works in main thread of the main interpreter")


def test_a_wakeup_that_cannot_be_armed_removes_the_pidfile_and_passes_its_error_on(
        root, seed, common, env, pidfile, capsys):
    before = [signal.getsignal(signum) for signum in STOPS]
    starter = Starter()

    with pytest.raises(ValueError, match="main thread"):
        watch(seed, checkout(root, common), env, starter, Unarmable())

    assert (starter.starts, pidfile.exists()) == ([], False)
    assert [signal.getsignal(signum) for signum in STOPS] == before
