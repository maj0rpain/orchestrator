"""`orch.sh autopilot watch [--every <seconds>]`, run in-process through
autopilot.run in a FakeGit checkout whose git common directory is under
tmp_path: the settings gate it starts with, `--every`, the clone's watch
pidfile in liveness's record format (its process start read from a fake /proc
under ORCH_PROC_DIR), the refusal while another watch is alive, each tick a
fresh `orch.sh autopilot tick` from the fake process starter with a failed one
warned, the looks at the merge queue between two ticks, each a fresh `orch.sh
autopilot tick --queue`, with when they start, the look record they start only
with, one that fails and a stop during or after one, the main checkout read once
or not to be read, the waits for each tick and the sleeps between them from the
scripted fake wakeup - but for two cases on the real wakeup, a real INT in the sleep
after a failed tick and a real stop that also ends the main checkout's read - INT
and TERM during a tick, TERM as it starts and during the sleep, a second one
changing nothing, the INT and TERM handlers put back
also when another signal's handler raises as they are restored, and the pidfile
removed on any other exit, a wakeup that cannot be armed's included. Ported
from the bash autopilot watch section, save the cases of orch.autopilot's
departures from bash, which have no bash original, among them the tick that
refuses TERM and the bad rounds or budget. The looks at the merge queue are
something bash never had, so their cases have no bash original either, nor have
cases the Python suite added, among them the handlers put back and the wakeup
that cannot be armed. The end-to-end checks through orch.sh are
test_autopilot_cli.py's."""
from __future__ import annotations

import errno
import os
import signal
import subprocess

import pytest

from conftest import (OTHER_STOP, PROC_START as START, SIGNALS, STOPS, CountingGit,
                      Interrupted, orch_autopilot, proc_add, raise_interrupted, raised_before,
                      stop_raised_once_set)
from orch import autopilot
from orch.git_fake import FakeGit
from orch.wakeup import Wakeup as RealWakeup, do_nothing
from test_autopilot_pickup import BAD_INTEGER

ORIGIN = "https://github.com/o/r.git"
MODE_KEY = "orchestrator.autopilot.permission-mode"
# The other watch's pid, its process started at START, as this process's is.
OTHER = 4321
# A held tick's pid.
TICK_PID = 5678
TICK = [os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(autopilot.__file__))))), "scripts", "orch.sh"),
    "autopilot", "tick"]
LOOK = TICK + ["--queue"]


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


@pytest.fixture
def look_record(root):
    """The path of the clone's look record, in its autopilot directory, with
    nothing there yet."""
    path = root / ".orchestrator" / "autopilot" / "queue-look"
    path.parent.mkdir(parents=True)
    return path


@pytest.fixture
def looks_due(look_record):
    """The look record in place, so there is something to look at between two
    ticks. The watch does not read what it holds."""
    look_record.write_text("")


def checkout(root, common, mode="dontAsk", checkouts_read=True):
    git = FakeGit({"origin": ORIGIN}, toplevel=str(root),
                  local_config={} if mode is None else {MODE_KEY: mode})
    if common is not None:
        git.seed("git_common_dir", answer=str(common))
    if checkouts_read:
        git.seed("main_checkout", answer=str(root))
    return git


class Ended(Exception):
    """What a test's fake wakeup raises to end the watch other than by a
    signal."""


class Tick:
    """A started tick, its process <pid>, which takes <seconds>: wait() runs
    <during> once, then answers <code>; poll() answers <code>, as an ended
    tick's does."""

    def __init__(self, code=0, during=None, pid=None, seconds=0):
        self.code = code
        self.during = during
        self.pid = pid
        self.seconds = seconds
        self.waits = 0
        self.termed = False

    def wait(self):
        self.waits += 1
        if self.waits == 1 and self.during is not None:
            self.during()
        return self.code

    def poll(self):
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
    takes one. Its clock starts at 0 and moves by each sleep and by the seconds
    a waited-for tick takes. Each wait for a tick takes the next of <waits>, a
    step given the tick that answers the stop signals read and the tick's
    returncode; once they run out, it waits on the tick itself, reading no
    stop. Each sleep keeps its seconds and takes the next of <sleeps>: None
    when the time ran out, or a signal, raised for real and read; once they run
    out, it raises Ended."""

    def __init__(self, waits=(), sleeps=()):
        self.waits = list(waits)
        self.sleeps = list(sleeps)
        self.slept = []
        self.clock = 0

    def __call__(self):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return None

    def now(self):
        return self.clock

    def wait(self, tick):
        self.clock += tick.seconds
        if not self.waits:
            return frozenset(), tick.wait()
        return self.waits.pop(0)(tick)

    def sleep(self, seconds):
        self.slept.append(seconds)
        if not self.sleeps:
            raise Ended()
        self.clock += seconds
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


def starts_timed(seed, git, env, children, *args, wakeup_class=Wakeup):
    """What the watch starts, `tick` or `look`, and at which second, handing out
    <children> in order until it starts one more or its sleeps run out."""
    wakeup = wakeup_class(sleeps=[None] * (4 * len(children)))
    hand_out = Starter(*children)
    timed = []

    def starter(argv, **kwargs):
        if not hand_out.ticks:
            raise Ended()
        timed.append((wakeup.now(), {tuple(TICK): "tick", tuple(LOOK): "look"}[tuple(argv)]))
        return hand_out(argv, **kwargs)

    with pytest.raises(Ended):
        watch(seed, git, env, starter, wakeup, *args)
    return timed


@pytest.mark.parametrize("args,timed", [
    ((), [(0, "tick"), (15, "look"), (30, "look"), (45, "look"), (60, "tick"), (75, "look")]),
    (("--every", "20"), [(0, "tick"), (15, "look"), (20, "tick"), (35, "look")]),
    (("--every", "15"), [(0, "tick"), (15, "tick"), (30, "tick")]),
    (("--every", "5"), [(0, "tick"), (5, "tick"), (10, "tick")])],
                         ids=["default-60", "20", "15", "5"])
def test_the_watch_ticks_every_seconds_and_looks_at_the_queue_every_15_between(
        root, seed, common, env, looks_due, args, timed):
    children = [Tick() for _ in timed]

    assert starts_timed(seed, checkout(root, common), env, children, *args) == timed


@pytest.mark.parametrize("seconds,timed", [
    ([40, 2, 2, 2, 0],
     [(0, "tick"), (55, "look"), (70, "look"), (85, "look"), (100, "tick")]),
    ([0, 20, 0, 0, 0], [(0, "tick"), (15, "look"), (35, "look"), (50, "look"), (60, "tick")]),
    ([0, 70, 0], [(0, "tick"), (15, "look"), (85, "tick")])],
                         ids=["counted-from-the-tick-s-end", "a-look-past-the-next-one",
                              "a-look-past-the-pause"])
def test_a_look_s_time_counts_into_the_pause_and_nothing_starts_while_it_runs(
        root, seed, common, env, looks_due, seconds, timed):
    children = [Tick(seconds=taken) for taken in seconds]

    assert starts_timed(seed, checkout(root, common), env, children) == timed


def test_with_no_look_record_a_pause_starts_nothing_and_the_next_tick_is_on_time(
        root, seed, common, env):
    children = [Tick(), Tick(), Tick()]

    timed = starts_timed(seed, checkout(root, common), env, children, "--every", "40")

    assert timed == [(0, "tick"), (40, "tick"), (80, "tick")]


def test_a_directory_at_the_look_record_s_path_counts_as_no_record(
        root, seed, common, env, look_record, capsys):
    look_record.mkdir()

    timed = starts_timed(seed, checkout(root, common), env, [Tick(), Tick()])

    assert timed == [(0, "tick"), (60, "tick")]
    assert capsys.readouterr() == ("", "")


def test_a_look_record_gone_after_a_look_ends_the_looks_of_that_pause(
        root, seed, common, env, look_record, looks_due):
    children = [Tick(), Tick(), Tick(during=look_record.unlink), Tick()]

    timed = starts_timed(seed, checkout(root, common), env, children)

    assert timed == [(0, "tick"), (15, "look"), (30, "look"), (60, "tick")]


def test_a_look_record_written_during_a_pause_is_looked_at_from_the_next_mark(
        root, seed, common, env, look_record):
    class WrittenMeanwhile(Wakeup):
        """A wakeup in whose sleep from second 15 to 30 the record is written,
        as by a tick run by hand."""

        def sleep(self, seconds):
            if self.now() == 15:
                look_record.write_text("")
            return super().sleep(seconds)

    children = [Tick() for _ in range(4)]

    timed = starts_timed(seed, checkout(root, common), env, children,
                         wakeup_class=WrittenMeanwhile)

    assert timed == [(0, "tick"), (30, "look"), (45, "look"), (60, "tick")]


def test_the_watch_reads_the_main_checkout_once_over_pauses_with_looks_and_without(
        root, seed, common, env, look_record, looks_due):
    git = CountingGit(checkout(root, common))
    children = [Tick(), Tick(), Tick(during=look_record.unlink), Tick(), Tick()]

    timed = starts_timed(seed, git, env, children)

    assert [name for _, name in timed] == ["tick", "look", "look", "tick", "tick"]
    assert git.by_method["main_checkout"] == 1


@pytest.mark.parametrize("every", ["0", "abc"])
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

    # Refused before the checkouts are read.
    git = checkout(root, common, mode=None, checkouts_read=False)
    code = watch(seed, git, env, starter, Wakeup())

    assert (code, capsys.readouterr()) == (1, (
        "", "orch: %s is not set - choose how headless sessions run (git config %s "
        "<default|acceptEdits|plan|dontAsk|bypassPermissions>)\n" % (MODE_KEY, MODE_KEY)))
    assert (starter.starts, pidfile.exists()) == ([], False)


@pytest.mark.parametrize("name,value", [("rounds", "two"), ("budget", "0")])
def test_with_a_bad_rounds_or_budget_the_watch_dies_naming_the_key(
        root, seed, common, env, pidfile, capsys, name, value):
    git = checkout(root, common)
    git.config_set("local", "orchestrator.autopilot." + name, value)
    starter = Starter()

    code = watch(seed, git, env, starter, Wakeup())

    assert (code, capsys.readouterr()) == (1, ("", BAD_INTEGER % (name, value, name)))
    assert (starter.starts, pidfile.exists()) == ([], False)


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

    # Refused before the checkouts are read.
    git = checkout(root, common, checkouts_read=False)
    code = watch(seed, git, env, starter, Wakeup())

    assert (code, capsys.readouterr()) == (1, (
        "", "orch: another autopilot watch (pid %d) is already running in this clone\n"
        % OTHER))
    assert (starter.starts, pidfile.read_text()) == ([], "%d %s\n" % (OTHER, START))


def test_with_no_git_common_directory_the_watch_dies(root, seed, env, capsys):
    starter = Starter()

    # Refused before the checkouts are read.
    git = checkout(root, None, checkouts_read=False)
    code = watch(seed, git, env, starter, Wakeup())

    assert (code, capsys.readouterr()) == (
        1, ("", "orch: could not find the clone's git common directory\n"))
    assert starter.starts == []


def test_where_the_checkouts_cannot_be_read_the_watch_dies_leaving_no_pidfile(
        root, seed, common, env, pidfile, capsys):
    starter = Starter()

    git = checkout(root, common, checkouts_read=False)
    code = watch(seed, git, env, starter, Wakeup(sleeps=[None]))

    assert (code, capsys.readouterr()) == (
        1, ("", "orch: could not read the checkouts - git worktree list failed\n"))
    assert (starter.starts, pidfile.exists()) == ([], False)


def test_an_unreadable_own_start_time_ends_the_watch_with_exit_1_and_no_pidfile(
        root, seed, common, env, proc, pidfile, capsys):
    (proc / str(os.getpid()) / "stat").write_text("garbage\n")
    starter = Starter()

    code = watch(seed, checkout(root, common), env, starter, Wakeup())

    assert (code, capsys.readouterr()) == (
        1, ("", "orch: could not read the start time of pid %d\n" % os.getpid()))
    assert (starter.starts, pidfile.exists()) == ([], False)


# --- the ticks -------------------------------------------------------------------


def test_each_tick_and_look_is_a_fresh_orch_sh_autopilot_tick_its_stdout_dropped(
        root, seed, common, env, looks_due, capsys):
    starter = Starter(Tick(), Tick())

    with pytest.raises(Ended):
        watch(seed, checkout(root, common), env, starter, Wakeup(sleeps=[None]))

    dropped = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL}
    assert starter.starts == [(TICK, dropped), (LOOK, dropped)]
    assert capsys.readouterr() == ("", "")


def test_a_failed_tick_is_warned_and_the_watch_ticks_again(
        root, seed, common, env, pidfile, capsys):
    starter = Starter(Tick(3), Tick())

    with pytest.raises(Ended):
        watch(seed, checkout(root, common), env, starter, Wakeup(sleeps=[None]), "--every", "5")

    assert len(starter.starts) == 2
    assert capsys.readouterr() == ("", (
        "orch: autopilot watch: the tick failed (exit 3); trying again in 5s\n"))


def test_a_failed_look_is_warned_of_and_the_watch_goes_on(
        root, seed, common, env, looks_due, capsys):
    children = [Tick(), Tick(3), Tick(), Tick()]

    timed = starts_timed(seed, checkout(root, common), env, children, "--every", "40")

    assert timed == [(0, "tick"), (15, "look"), (30, "look"), (40, "tick")]
    assert capsys.readouterr() == ("", (
        "orch: autopilot watch: the look at the merge queue failed (exit 3); the next tick sees"
        " to it\n"))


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
def test_a_signal_during_a_look_terms_it_waits_for_it_and_exits_0(
        root, seed, common, env, looks_due, pidfile, capsys, signum):
    tick, look = Tick(), Tick(code=-15)
    starter = Starter(tick, look)
    wakeup = Wakeup(waits=[lambda ended: (frozenset(), ended.wait()), arriving(signum)],
                    sleeps=[None])

    code = watch(seed, checkout(root, common), env, starter, wakeup)

    assert (code, capsys.readouterr()) == (0, ("", ""))
    assert [argv for argv, _ in starter.starts] == [TICK, LOOK]
    assert (tick.termed, look.termed, look.waits, pidfile.exists()) == (False, True, 1, False)


def test_a_signal_as_the_tick_starts_raises_nothing_and_its_stop_terms_the_tick(
        root, seed, common, env, pidfile, capsys):
    signum = signal.SIGTERM
    tick = Tick(code=-15)
    wakeup = Wakeup(waits=[read(signum)])

    code = watch(seed, checkout(root, common), env, Starter(tick, then=raising(signum)), wakeup)

    assert (code, capsys.readouterr()) == (0, ("", ""))
    assert (tick.termed, tick.waits, wakeup.slept, pidfile.exists()) == (True, 1, [], False)


def test_a_wait_reading_a_stop_and_the_tick_s_end_stops_the_watch(
        root, seed, common, env, pidfile, capsys):
    wakeup = Wakeup(waits=[read(signal.SIGINT, code=1)])

    code = watch(seed, checkout(root, common), env, Starter(Tick(1)), wakeup)

    assert (code, capsys.readouterr()) == (0, ("", ""))
    assert (wakeup.slept, pidfile.exists()) == ([], False)


def test_a_second_signal_while_the_termed_tick_is_waited_for_changes_nothing(
        root, seed, common, env, pidfile, capsys):
    signum = signal.SIGTERM
    tick = Tick(code=-15, during=raising(signum))
    wakeup = Wakeup(waits=[read(signum)])

    code = watch(seed, checkout(root, common), env, Starter(tick), wakeup)

    assert (code, capsys.readouterr()) == (0, ("", ""))
    assert (tick.termed, tick.waits, pidfile.exists()) == (True, 1, False)


def test_a_refused_term_of_the_tick_dies_naming_it_unwaited_its_pidfile_and_handler_back(
        root, seed, common, env, pidfile, capsys):
    signum = signal.SIGINT
    before = signal.getsignal(signum)
    tick = Tick(pid=TICK_PID)

    def refused():
        raise PermissionError(errno.EPERM, os.strerror(errno.EPERM))
    tick.terminate = refused

    code = watch(seed, checkout(root, common), env, Starter(tick), Wakeup(waits=[read(signum)]))

    assert (code, capsys.readouterr()) == (1, ("", "orch: autopilot watch: cannot TERM the tick "
                                               "%d: %s\n" % (TICK_PID, os.strerror(errno.EPERM))))
    assert (tick.waits, pidfile.exists(), signal.getsignal(signum) is before) == (0, False, True)


def test_a_signal_during_the_sleep_cuts_it_short_and_exits_0(
        root, seed, common, env, pidfile, capsys):
    tick = Tick()
    starter = Starter(tick, Tick())

    code = watch(seed, checkout(root, common), env, starter, Wakeup(sleeps=[signal.SIGTERM]))

    assert (code, capsys.readouterr()) == (0, ("", ""))
    assert (len(starter.starts), tick.termed, pidfile.exists()) == (1, False, False)


@pytest.mark.parametrize("slept", [1, 3], ids=["before-the-next-look", "before-the-next-tick"])
def test_a_signal_in_the_wait_after_a_look_exits_0_starting_nothing_more(
        root, seed, common, env, looks_due, pidfile, capsys, slept):
    starter = Starter(*[Tick() for _ in range(slept + 1)])
    wakeup = Wakeup(sleeps=[None] * slept + [signal.SIGTERM])

    code = watch(seed, checkout(root, common), env, starter, wakeup)

    assert (code, capsys.readouterr()) == (0, ("", ""))
    assert [argv for argv, _ in starter.starts] == [TICK] + [LOOK] * slept
    assert not pidfile.exists()


def test_a_signal_later_in_a_pause_with_no_look_record_exits_0_starting_nothing_more(
        root, seed, common, env, pidfile, capsys):
    starter = Starter(Tick())
    wakeup = Wakeup(sleeps=[None, None, signal.SIGTERM])

    code = watch(seed, checkout(root, common), env, starter, wakeup)

    assert (code, capsys.readouterr()) == (0, ("", ""))
    assert [argv for argv, _ in starter.starts] == [TICK]
    assert not pidfile.exists()


class InterruptedAsleep(RealWakeup):
    """The real wakeup, a real SIGINT raised as each sleep starts."""

    def sleep(self, seconds):
        signal.raise_signal(signal.SIGINT)
        return super().sleep(seconds)


def test_a_real_sigint_in_the_sleep_after_a_failed_tick_ends_the_watch_with_exit_0(
        root, seed, common, env, pidfile, capsys):
    code = watch(seed, checkout(root, common), env, Starter(Tick(1)), InterruptedAsleep,
                 "--every", "300")

    assert (code, capsys.readouterr()) == (0, (
        "", "orch: autopilot watch: the tick failed (exit 1); trying again in 300s\n"))
    assert not pidfile.exists()


@SIGNALS
def test_a_signal_that_also_ends_the_main_checkout_s_read_exits_0_silently(
        root, seed, common, env, pidfile, capsys, signum):
    git = checkout(root, common)

    def read_ended():
        """The read whose git process the signal, sent to the terminal's
        whole process group, ended too."""
        signal.raise_signal(signum)
        return None
    git.main_checkout = read_ended
    starter = Starter()

    code = watch(seed, git, env, starter, RealWakeup)

    assert (code, capsys.readouterr()) == (0, ("", ""))
    assert (starter.starts, pidfile.exists()) == ([], False)


def test_a_stop_between_installing_the_two_handlers_is_recorded_and_both_come_back(
        root, seed, common, env, capsys, raising_stops, monkeypatch):
    stop_raised_once_set(monkeypatch, do_nothing, OTHER_STOP.get)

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
def usr1_restored():
    """The process's own SIGUSR1 handler put back after the test."""
    saved = signal.getsignal(signal.SIGUSR1)
    yield
    signal.signal(signal.SIGUSR1, saved)


def test_another_signal_raising_as_the_handlers_are_restored_passes_on_and_both_come_back(
        root, seed, common, env, capsys, raising_stops, usr1_restored, monkeypatch):
    # SIGUSR1, another signal than a stop, raises just before the next hold
    # starts: the tick is waited for once the stop is read, as the watch's
    # body ends.
    raised = []
    tick = Tick(during=lambda: raised_before(
        monkeypatch, signal.SIGUSR1, [signal.SIG_BLOCK], raised))
    wakeup = Wakeup(waits=[read(signal.SIGINT)])

    with pytest.raises(Interrupted) as passed:
        watch(seed, checkout(root, common), env, Starter(tick), wakeup)

    assert passed.value is raised[0]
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
