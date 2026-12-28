"""orch.sh's verification noun (ADR-0067): a shell command line run detached
from the call that started it and waited for in bounded calls (a re-callable
command, ADR-0065).

run(argv, context) takes the arguments after `verification`, as orch.sh hands
them on, and returns the exit code; a usage error or a failure dies through
orch.common.die, exit 1. Both verbs keep the bash noun's usage lines, stdout,
exit codes and `orch:` messages, but for the three lines `run` adds on a stale
run - a replacement, a second replacement's death and a discarded result -
that death's exit 1, git's reason on the refusal of an unreadable tree, and
the plugin's git exclude lines, which `run` adds, as no init may have run in
the clone, and is refused, exit 1, when it cannot.

The noun's terms:

- A **run** is one command line in one checkout, run by `bash -c` with the
  checkout as its directory.
- The **store** is the main checkout's .orchestrator/verification/: one
  directory per run, its **record**, named by the object name of the
  checkout's root, its identity token and the command. A record holds root
  and id (the checkout and its token), state (the working-tree state the run
  began on: the git adapter's tree_state), pid (the runner's liveness record,
  `<pid> <start-time>`), out, err, state-end (the working-tree state its
  command left, read the same way), status (written once the run ends),
  overrun (the ceiling, for a run stopped at it) and replaced (an empty
  mark: the run is a replacement). A record is built whole in a dot-named
  temporary directory in the store and renamed into place, so no call sees
  one without its state, or a replacement without its mark, and no lookup
  or sweep takes the temporary directory for a record. The bash noun's grace
  marks (termed, killed, waiting) are never written; in a record a bash
  runner left they are ignored, but that a termed record with no status is
  stopped by its process group even when its leader is dead.
- A checkout's **identity token**, in its own .orchestrator/verification/id,
  is made once: a checkout removed and made again at the same path has none,
  so it is another checkout.
- The **runner** is a Python process the call starts in a session and process
  group of its own, through RUNNER_BOOTSTRAP, a `-c` start that runs this
  module as __main__ - no noun table, verb or help reaches that entry
  point. It starts the command in its own
  group, so the record's pid names the group that holds both, then ignores
  TERM, so a TERM to the group stops the command and the runner sees it end.
  It waits on the command, never reading its record to decide it is done,
  writes state-end, then status, and exits; so removing the record, by
  whoever, never keeps it alive, and a call that sees status never finds an
  end state still to come. A tree it cannot read, or a state-end it cannot
  write, leaves the record with no end state, and status is written all the
  same. It writes each file to a temporary name inside its record and
  renames it, never making the directory: when the record is gone the write
  fails and the runner exits. When its checkout is already gone it cannot
  start the command, and removes its record and exits.
- The **checkout watch** is the runner's wait on its command, timing out every
  watch interval (ORCH_VERIFICATION_WATCH, default 2 s): after each timeout it
  checks that its checkout root still exists and that the checkout's identity
  token still holds the record's id as the runner read it at its start, kept
  in memory, so a record removed mid-run never reads as a changed token. When
  either check fails, it sends TERM to the group, waits the grace, removes its
  own record, writing no end state, then sends KILL to the group, which ends
  the runner too: no call will ever deliver to a gone checkout, so no
  verification process outlives the checkout it ran in, however the checkout
  was removed.
- The **ceiling** is git config orchestrator.verification.timeout (default
  3600 s), the runner's own timer on its wait: at the ceiling it sends TERM to
  the group, waits the grace (ORCH_VERIFICATION_GRACE, default 5 s), writes
  state-end, overrun and status 1, then sends KILL to the group, which ends
  the runner too; a failed read or write never skips that KILL, and a
  state-end it could not write never skips status. The next call delivers it
  as failed.
- The **orphan sweep**, at the start of every `run`, clears the records of
  checkouts that no longer exist or were made again at their path, stopping a
  live run there first, and removes a temporary directory, or a record still
  with no pid and no status, more than a minute old by its directory's mtime:
  both are left by a call that died partway.

A call blocks ORCH_WAIT_BLOCK seconds (default 570), looking for status every
ORCH_VERIFICATION_INTERVAL seconds (default 0.2). It reads the runner's
liveness, which can start a `ps`, less often: on its first look, then at most
once every LIVENESS_TURN (a second), and once more when its block is spent,
so a dead run is never said to be still running. A run that finishes inside
the call is delivered whole, with its status - a command's own 75 as 1 - and
its record removed once printed; one still going leaves stdout empty, says so
on stderr and exits 75, and the same line run again attaches to it.

A `run` adds the git exclude lines to the clone's shared info/exclude once its
arguments, knobs and ceiling are checked, before it makes the identity token,
its first write under .orchestrator/, and before it reads the working-tree
state, so the state a run is recorded under is read with the lines in place.

A call on a working tree git cannot diff or list dies with git's reason,
before it looks up any record: it starts no run, makes no record, and leaves
one already there for a later call on a readable tree to judge. The exclude
lines and the identity token made before that read stay.

A finished result is delivered to a call whose tree state is its state or
its state-end - its command's own writes never make it stale - and one with
no state-end (a runner that could not read the tree, an earlier version's or
a bash runner's) by its state alone. On any other state it is stale: it is
discarded, with an orch: line saying so, and a fresh run started. A live
run, with no end state yet, is stale on any state but its own, whoever
changed the tree: it is stopped and a fresh run, marked replaced, started -
a **replacement** - with an orch: line saying so. When the stale run is
itself marked replaced, the tree changed under two runs in a row, as under
a command that changes the tree while it runs, which every call would
replace: the call stops it, removes its record, starts no run and dies,
naming the remedy; the same line run again starts a fresh, unmarked run. A
mark lives and dies with its record, so a delivery, a discarded result, a
`stop` and the orphan sweep each end the row. A record with no pid and no
status, made under a minute ago, is a run still starting: a matching one is
waited on as a live one; a stale one is waited on for its pid, within the
block, then stopped as any stale live run, so its runner is never left going
once its record is removed - a call whose block is spent first exits 75. One
whose runner died leaving no status is removed, with no line and no mark, as
nothing was stopped, and a call waiting on it dies; a bash runner's termed
record is stopped by its group, a replacement. A run of another command is
left alone. A call that starts a runner but cannot record its pid sends KILL
to its group, as a start that failed rather than a stop, so no grace; then it
removes its record and dies naming the failure: no record is left without a
pid under a live runner.

Every stop - TERM, a grace, KILL to the survivors, a grace - finishes inside
the call that began it, in batches: a `run` stops in at most two (the orphan
sweep's, then a stale run of its own command), `stop` in one, and that time
counts against the block. Process groups are signalled with os.killpg, so no
setsid binary is needed. A runner stays its starter's child until reaped, so
every runner this process starts is kept in RUNNERS and polled before any
liveness or group check: one that ended is never counted alive as a zombie.

`verification stop <checkout>` stops every live run of the checkout <checkout>
names, or of one of its ticket worktrees, and removes its record, waiting
first, within the block, for the pid of each run still starting. The checkout
named is <checkout> made absolute against the call's own working directory,
then the enclosing checkout's top level when that is inside one, else its
physical path - a removed checkout's included; a <checkout> that cannot be
made absolute, a relative one under an unreadable working directory, dies
stopping nothing. A finished run's record and another checkout's runs are
left, and a group surviving the KILL keeps its record and makes the call exit
1 after the other runs. A run that finishes by itself while the call is under
way, before the call signals it, the wait for the pids of runs still starting
included, is a finished run and keeps its record. The record of a run the call
signalled is removed even when it holds a status, which its runner writes once
the TERM ends its command, unless its group survives the KILL.
"""
from __future__ import annotations

import os
import secrets
import signal
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from subprocess import DEVNULL, Popen
from typing import Dict, List, Mapping, Optional, Sequence, Set

import orch
from orch.checkout import main_checkout_or_die, ticket_path
from orch.common import (
    ORCH_DIR_NAME,
    die,
    exit_status,
    file_write_atomic,
    is_positive_number,
    mkdir_p_or_die,
    plain_number,
    read_text,
    require_poll_knobs,
    rm_f,
    rm_rf,
    warn,
)
from orch.git import Git, GitFailure, git_reason
from orch.git_helpers import config_value_or_die, exclude_orch_dirs
from orch.liveness import record_alive, record_of, record_pid
from orch.wait import still_running, wait_block

TYPE_CHECKING = False
if TYPE_CHECKING:
    from orch.cli import RunContext

# The verbs, each a Verification method of its name.
OPS = "run|stop"

USAGE = "usage: orch.sh verification run <command> | stop <checkout>"
RUN_USAGE = "usage: orch.sh verification run <command>"
STOP_USAGE = "usage: orch.sh verification stop <checkout>"

# The knobs' defaults: the grace a stopped group has after TERM, and after
# KILL, how often a waiting call looks for status, and how often a runner
# watches its checkout, in seconds.
GRACE_DEFAULT = "5"
INTERVAL_DEFAULT = "0.2"
WATCH_DEFAULT = "2"

CEILING_KEY = "orchestrator.verification.timeout"
CEILING_DEFAULT = "3600"

# How old, in seconds, a temporary directory or a pid-less record is when the
# orphan sweep takes it for one a call left partway.
LEFTOVER_AGE = 60

# How often a stop looks whether its groups are gone, in seconds.
STOP_TURN = 0.05

# How often, at most, a waiting call reads its runner's liveness, in seconds:
# without /proc each read starts a `ps`, where the look for status starts
# nothing.
LIVENESS_TURN = 1.0

# The largest exit status a process can have: a larger recorded one is no status.
MAX_STATUS = 255

ENDED = "the run ended without a status - run the same command again"

# The lines of a stale run stopped and replaced, of a replacement that would be
# replaced in its turn, and of a finished result discarded.
REPLACED = ("the working tree changed since this command's run began - that run is stopped"
            " and a fresh one started")
REPLACED_TWICE = ("the working tree changed under two runs of this command in a row - a command"
                  " that changes the working tree while it runs cannot be waited for across"
                  " calls: have git ignore the files it writes, then run the same command"
                  " again")
DISCARDED = ("the working tree is not the one this command's finished run was on - its result"
             " is discarded and the command run again")

# attach_or_clear's verdicts: the call takes the run in the record; or a fresh
# run is started, in place of a stale run the call stopped or of none.
ATTACH = "attach"
REPLACEMENT = "replacement"
FRESH = "fresh"

# The runner's start, a `-c` program that runs this module as __main__. It
# drops the empty entry -c puts first on sys.path, so nothing in the runner's
# directory shadows the package, and puts its first argument, the package
# directory (package_dir), first in its place: on sys.path, never PYTHONPATH,
# which splits a path holding a colon, so the command sees the call's own
# PYTHONPATH, as given.
RUNNER_BOOTSTRAP = '''
import sys
if sys.path and sys.path[0] == "":
    del sys.path[0]
sys.path.insert(0, sys.argv.pop(1))
import runpy
runpy.run_module("orch.verification", run_name="__main__", alter_sys=True)
'''

# The runners this process started, each kept until it is reaped.
RUNNERS: List[Popen] = []


def package_dir() -> str:
    """The directory holding the orch package this module was imported from,
    first on the runner's sys.path."""
    return os.path.dirname(os.path.dirname(os.path.abspath(orch.__file__)))


def reap_runners() -> None:
    """Reaps every runner of RUNNERS that has ended."""
    for runner in list(RUNNERS):
        if runner.poll() is not None:
            RUNNERS.remove(runner)


def group_there(group: int) -> bool:
    """Whether the process group <group> still exists, runners reaped
    first."""
    reap_runners()
    try:
        os.killpg(group, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def groups_left(groups: Sequence[int], grace: float) -> List[int]:
    """Waits up to <grace> seconds for every group of <groups> to be gone:
    those still there."""
    deadline = time.monotonic() + grace
    while True:
        left = [group for group in groups if group_there(group)]
        now = time.monotonic()
        if not left or now >= deadline:
            return left
        time.sleep(min(STOP_TURN, deadline - now))


def signal_groups(groups: Sequence[int], sig: int) -> None:
    for group in groups:
        try:
            os.killpg(group, sig)
        except OSError:
            pass


def stop_batch(groups: Sequence[int], grace: float) -> Set[int]:
    """Stops every group of <groups> as one batch: TERM to each, a grace for
    all, KILL to the survivors, a grace for them. The groups still there."""
    if not groups:
        return set()
    signal_groups(groups, signal.SIGTERM)
    left = groups_left(groups, grace)
    if left:
        signal_groups(left, signal.SIGKILL)
        left = groups_left(left, grace)
    return set(left)


@dataclass(frozen=True)
class RunRecord:
    """A verification record: one run's directory in the store, at <path>,
    or a temporary directory one is built in. Every file name is joined onto
    <path> here. A record is its directory: two for the same path are
    equal, and hash alike as dict keys."""

    path: str

    def file(self, name: str) -> str:
        """The path of the file <name> in the record."""
        return os.path.join(self.path, name)

    def exists(self) -> bool:
        return os.path.isdir(self.path)

    def read(self, name: str) -> Optional[str]:
        return read_text(self.file(name))

    def has(self, name: str) -> bool:
        return os.path.isfile(self.file(name))

    def write(self, name: str, text: str) -> bool:
        """Writes the record's file <name> atomically, never making the
        record: whether it was written."""
        return file_write_atomic(self.file(name), text, make_directory=False)

    def remove(self) -> None:
        rm_rf(self.path)

    def group(self) -> Optional[int]:
        """The process group the record names: its pid's; None when it names
        none it could signal alone."""
        pid = record_pid(self.read("pid") or "")
        return pid if pid is not None and pid > 1 else None

    def old(self, now: float) -> bool:
        """Whether the directory was last changed more than LEFTOVER_AGE
        seconds before <now>."""
        try:
            return now - os.stat(self.path).st_mtime > LEFTOVER_AGE
        except OSError:
            return False

    def starting(self) -> bool:
        """Whether the record is a run still starting: no pid and no status
        yet, made under LEFTOVER_AGE seconds ago (an older one is a leftover
        of a call that died partway, the orphan sweep's)."""
        return (
            self.exists() and not self.has("pid") and not self.has("status")
            and not self.old(time.time())
        )


class Verification:
    """The verbs, on the checkout at <root>, through the git adapter <git>,
    with the knobs <env> sets. The call's block counts from its making."""

    def __init__(self, git, env: Mapping[str, str], root: str) -> None:
        self.git = git
        self.env = env
        self.root = root
        self.started = time.monotonic()

    def begin(self) -> None:
        """The setup a verb that stops runs starts with: the block and the
        poll knobs checked, the store found."""
        self.block_text = wait_block(self.env)
        grace = self.env.get("ORCH_VERIFICATION_GRACE", "") or GRACE_DEFAULT
        interval = self.env.get("ORCH_VERIFICATION_INTERVAL", "") or INTERVAL_DEFAULT
        watch = self.env.get("ORCH_VERIFICATION_WATCH", "") or WATCH_DEFAULT
        require_poll_knobs(
            [("ORCH_VERIFICATION_GRACE", grace), ("ORCH_VERIFICATION_INTERVAL", interval)]
        )
        require_poll_knobs([("ORCH_VERIFICATION_WATCH", watch)])
        self.grace_text = grace
        self.watch_text = watch
        self.grace = float(grace)
        self.interval = float(interval)
        self.store = os.path.join(main_checkout_or_die(self.git), ORCH_DIR_NAME, "verification")

    def alive(self, record: RunRecord) -> bool:
        reap_runners()
        return record_alive(record.read("pid") or "", self.env)

    def died(self, record: RunRecord) -> bool:
        """Whether the run in <record> died leaving no status: its pid record
        is no longer alive, and, read after that, it has no status."""
        return record.has("pid") and not self.alive(record) and not record.has("status")

    def stoppable(self, record: RunRecord) -> bool:
        """Whether the run in <record> has a group to stop: no status, a pid
        record, and either a live runner or a bash runner's termed mark (its
        leader may be dead, its group still there)."""
        return (
            not record.has("status") and record.group() is not None
            and (record.has("termed") or self.alive(record))
        )

    def wait_for_pids(self, records: Sequence[RunRecord]) -> bool:
        """Waits, within the block, for every record of <records> still
        starting to have its pid, so its runner is stopped by its group, never
        left going once its record is removed: True when none is still
        starting, False when one still is as the block runs out."""
        while any(record.starting() for record in records):
            left = self.left()
            if left <= 0:
                return False
            time.sleep(min(self.interval, left))
        return True

    def left(self) -> float:
        """The seconds left of the call's block."""
        return float(self.block_text) - (time.monotonic() - self.started)

    def ceiling(self) -> str:
        """The ceiling, CEILING_KEY or CEILING_DEFAULT when it is unset; dies
        on a value that is no positive number, and where git cannot read the
        config (config_value_or_die)."""
        value = config_value_or_die(self.git, CEILING_KEY) or CEILING_DEFAULT
        if not is_positive_number(value):
            die("%s is %s - it must be a positive number of seconds (git config %s <seconds>)"
                % (CEILING_KEY, value, CEILING_KEY))
        return value

    def identity(self) -> str:
        """This checkout's identity token, made the first time it is asked
        for and never replaced: a fresh token is written whole to a
        temporary file beside the token path and hard-linked to it, so the
        path only ever holds a whole token, and a call whose link finds the
        path taken takes the token another call made there."""
        path = token_path(self.root)
        failure = "could not record this checkout's identity in %s" % os.path.join(
            self.root, ORCH_DIR_NAME)
        token = read_text(path)
        if token is None:
            directory = os.path.dirname(path)
            try:
                os.makedirs(directory, exist_ok=True)
                fd, tmp = tempfile.mkstemp(prefix=os.path.basename(path) + ".", dir=directory)
            except OSError:
                die(failure)
            try:
                with os.fdopen(fd, "w") as f:
                    f.write(secrets.token_hex(20) + "\n")
                os.link(tmp, path)
            except FileExistsError:
                pass  # another call made the token first: it is read below
            except OSError:
                die(failure)
            finally:
                rm_f(tmp)
            token = read_text(path)
        if not token:
            die(failure)
        return token

    def clear_orphans(self) -> None:
        """The orphan sweep: one batch stops the live runs of checkouts that
        no longer exist, and their records go, a group surviving the KILL
        warned about by its process group; then the leftovers of calls that
        died partway go."""
        now = time.time()
        orphans: Dict[RunRecord, str] = {}
        for name in sorted(os.listdir(self.store)):
            record = RunRecord(os.path.join(self.store, name))
            if not record.exists():
                continue
            root, token = record.read("root"), record.read("id")
            if name.startswith(".") or root is None or token is None:
                if record.old(now):
                    record.remove()
                continue
            if not checkout_holds(root, token):
                orphans[record] = root
            elif not (record.has("pid") or record.has("status")) and record.old(now):
                record.remove()
        groups = {record: record.group() for record in orphans if self.stoppable(record)}
        survivors = stop_batch(list(groups.values()), self.grace)
        for record, root in orphans.items():
            if groups.get(record) in survivors:
                warn("the run in %s (process group %d) could not be stopped - its record is"
                     " dropped, stop it by hand" % (root, groups[record]))
            record.remove()

    def run(self, args: List[str]) -> int:
        if len(args) != 1 or not args[0]:
            die(RUN_USAGE)
        command = args[0]
        self.begin()
        ceiling = self.ceiling()
        # Before the state is read: lines added after it would make this
        # run's own state stale for the next call.
        exclude_orch_dirs(self.git)
        token = self.identity()
        state = self.git.tree_state()
        if isinstance(state, GitFailure):
            die("could not read the working tree state: %s" % git_reason(state.stderr))
        mkdir_p_or_die(self.store, "could not create %s" % self.store)
        self.clear_orphans()
        key = self.git.text_hash("root %s\nid %s\ncommand %s\n" % (self.root, token, command))
        if key is None:
            die("could not name the record of the run in %s" % self.store)
        record = RunRecord(os.path.join(self.store, key))
        while True:
            verdict = self.attach_or_clear(record, state)
            if verdict == ATTACH:
                break
            if self.build_and_start(record, command, ceiling, token, state,
                                    replacement=verdict == REPLACEMENT):
                break
        return self.wait(record)

    def attach_or_clear(self, record: RunRecord, state: str) -> str:
        """ATTACH when <record> holds a run the call takes on <state>: a live
        run, or one still starting, that began on it, or a finished one that
        began or ended on it. Otherwise clears it, for a fresh run: REPLACEMENT
        when a stale run was stopped, else FRESH. A finished result on neither
        state is discarded, saying so; a record whose runner died leaving no
        status is removed; a stale run still starting is waited on for its pid
        first, the call exiting 75 when its block is spent before it comes; a
        stale live run is stopped (replace)."""
        if not record.exists():
            return FRESH
        if record.has("status"):
            return self.attach_or_discard(record, state)
        if record.read("state") == state:
            if not self.died(record):
                return ATTACH
            record.remove()
            return FRESH
        if not self.wait_for_pids([record]):
            sys.exit(still_running(self.block_text))
        if self.stoppable(record):
            return self.replace(record)
        if record.has("status"):
            # It finished while judged: its result is judged as any other.
            return self.attach_or_discard(record, state)
        record.remove()
        return FRESH

    def attach_or_discard(self, record: RunRecord, state: str) -> str:
        """ATTACH when the finished run in <record> began or ended on
        <state>; else its result is discarded, saying so, and FRESH. A record
        with no state-end is judged by its state alone."""
        if state in (record.read("state"), record.read("state-end")):
            return ATTACH
        warn(DISCARDED)
        record.remove()
        return FRESH

    def replace(self, record: RunRecord) -> str:
        """Stops the stale run in <record> and removes its record:
        REPLACEMENT, saying so. Dies when its group survives the KILL, the
        record kept, and when the run was itself a replacement, starting no
        run, as a command changing the tree while it runs would be replaced
        by every call."""
        twice = record.has("replaced")
        group = record.group()
        if stop_batch([group], self.grace):
            die("the stale run of this command (process group %d) could not be stopped"
                " - stop it by hand" % group)
        record.remove()
        if twice:
            die(REPLACED_TWICE)
        warn(REPLACED)
        return REPLACEMENT

    def build_and_start(self, record: RunRecord, command: str, ceiling: str, token: str,
                        state: str, replacement: bool) -> bool:
        """Builds <record> whole in a temporary directory, marked replaced
        when it is a <replacement>, renames it into place and starts its
        runner: True. False when another call's record took the name first:
        the temporary directory is removed, for the call to attach to the
        winner."""
        try:
            temporary = RunRecord(tempfile.mkdtemp(prefix=".", dir=self.store))
        except OSError:
            die("could not create a record in %s" % self.store)
        files = [("root", self.root), ("id", token), ("state", state)]
        if replacement:
            files.append(("replaced", ""))
        for name, text in files:
            if not temporary.write(name, text + "\n"):
                temporary.remove()
                die("could not write the record of the run in %s" % temporary.path)
        try:
            os.rename(temporary.path, record.path)
        except OSError:
            temporary.remove()
            if record.exists():
                return False
            die("could not create the record of the run in %s" % record.path)
        self.start(record, command, ceiling)
        return True

    def start(self, record: RunRecord, command: str, ceiling: str) -> None:
        """Starts <record>'s runner and records its pid; when it cannot
        start, removes the record and dies naming the failure. A runner whose
        pid cannot be recorded is sent KILL by its group first, as no call
        could stop it later; when its record is already gone (its runner
        removed it, its checkout gone), the call goes on to wait, and so dies
        saying the run ended."""
        try:
            runner = Popen(
                [sys.executable, "-c", RUNNER_BOOTSTRAP, package_dir(), record.path,
                 command, ceiling, self.grace_text, self.watch_text],
                stdin=DEVNULL, stdout=DEVNULL, stderr=DEVNULL, start_new_session=True,
                env=dict(self.env), cwd="/",
            )
        except (OSError, subprocess.SubprocessError) as failed:
            record.remove()
            die("could not start the run in %s: %s" % (self.root, failed))
        RUNNERS.append(runner)
        pid_line = record_of(runner.pid, self.env)
        if pid_line is None or not record.write("pid", pid_line):
            signal_groups([runner.pid], signal.SIGKILL)
            if record.exists():
                record.remove()
                die("could not start the run in %s: its runner's pid could not be recorded"
                    % self.root)

    def wait(self, record: RunRecord) -> int:
        """Waits for the run in <record> to end, until the block is spent:
        its delivery, or the still-running exit. Whether it died is checked on
        the first turn, then once LIVENESS_TURN has passed since the last
        check, and always on the turn that finds the block spent."""
        check_due = time.monotonic()
        while True:
            reap_runners()
            if record.has("status"):
                return self.deliver(record)
            if not record.exists():
                die(ENDED)
            now = time.monotonic()
            left = self.left()
            due = left <= 0 or now >= check_due
            if due and self.died(record):
                record.remove()
                die(ENDED)
            if due:
                check_due = now + LIVENESS_TURN
            if left <= 0:
                return still_running(self.block_text)
            time.sleep(min(self.interval, left))

    def deliver(self, record: RunRecord) -> int:
        """Prints the finished run's stdout and stderr whole and answers its
        status - 1 for a recorded text that is no exit status, and 1, with an
        orch: line, for a command that itself exited 75 and for a run stopped
        at the ceiling (naming the process group when it is still there after
        a grace) - then forgets the run, only once everything was printed."""
        status = record.read("status") or ""
        overrun = record.read("overrun")
        group = record.group()
        gone = True
        if overrun is not None and group is not None:
            # The runner's KILL ends the group an instant after it wrote the
            # status; waited for before anything is printed.
            gone = not groups_left([group], self.grace)
        streams = []
        for name in ("out", "err"):
            try:
                with open(record.file(name), "rb") as f:
                    streams.append(f.read())
            except OSError:
                die("could not read %s" % record.file(name))
        sys.stdout.flush()
        sys.stdout.buffer.write(streams[0])
        sys.stdout.buffer.flush()
        sys.stderr.flush()
        sys.stderr.buffer.write(streams[1])
        sys.stderr.buffer.flush()
        code = int(status) if plain_number(status) and int(status) <= MAX_STATUS else 1
        if overrun is not None:
            if gone:
                warn("the run was still going after the ceiling of %ss (%s) and was stopped"
                     % (overrun, CEILING_KEY))
            else:
                warn("the run was still going after the ceiling of %ss (%s) and its process"
                     " group %d is left running - stop it by hand" % (overrun, CEILING_KEY, group))
            code = 1
        elif code == 75:
            warn("the command exited 75 - delivered as exit 1, its real status")
            code = 1
        record.remove()
        return code

    def stop(self, args: List[str]) -> int:
        if len(args) != 1 or not args[0]:
            die(STOP_USAGE)
        checkout = checkout_named(self.git, args[0])
        self.begin()
        named: Dict[RunRecord, str] = {}
        names = sorted(os.listdir(self.store)) if os.path.isdir(self.store) else []
        for name in names:
            record = RunRecord(os.path.join(self.store, name))
            root = record.read("root")
            if name.startswith(".") or root is None or record.has("status"):
                continue
            if root == checkout or ticket_path(root, checkout):
                named[record] = root
        self.wait_for_pids(list(named))
        groups = {record: record.group() for record in named if self.stoppable(record)}
        survivors = stop_batch(list(groups.values()), self.grace)
        code = 0
        for record, root in named.items():
            if groups.get(record) in survivors:
                warn("the run in %s (process group %d) could not be stopped - stop it by hand"
                     % (root, groups[record]))
                code = 1
            elif record in groups or not record.has("status"):
                # A status on a run not signalled here is its own: it finished
                # since the listing, and its record is left.
                record.remove()
        return code


def checkout_named(git, path: str) -> str:
    """The checkout root the stop argument <path> names, in the form a run
    records its root in: <path> made absolute against the call's own working
    directory, never the git adapter <git>'s, then the top level git reads
    for it when it is inside a checkout, else its physical path - a removed
    checkout's included. Dies when <path> cannot be made absolute: a
    relative one when the working directory cannot be read."""
    try:
        absolute = os.path.abspath(path)
    except OSError as error:
        die("cannot make %s an absolute path: the working directory cannot be read (%s) - %s"
            % (path, error.strerror, STOP_USAGE))
    return git.at(absolute).toplevel() or os.path.realpath(absolute)


def run(argv: List[str], context: RunContext) -> int:
    """`orch.sh verification <op> ...` in the checkout of the run's context
    <context>."""
    noun = Verification(context.git, context.env, context.root)
    op = argv[0] if argv else ""
    if op not in OPS.split("|"):
        die(USAGE)
    return getattr(noun, op)(argv[1:])


# --- the runner ---------------------------------------------------------------


def token_path(root: str) -> str:
    """The path of the identity token of the checkout root <root>."""
    return os.path.join(root, ORCH_DIR_NAME, "verification", "id")


def checkout_holds(root: str, token: Optional[str]) -> bool:
    """The checkout watch's and the orphan sweep's check: whether the
    checkout root <root> still exists and its identity token still holds
    <token>."""
    return os.path.isdir(root) and read_text(token_path(root)) == token


def runner_main(argv: List[str]) -> int:
    """The runner, on the record at the directory, the command, the ceiling,
    the grace and the watch interval its call hands it. The record's root and
    id are read once, at its start, so a record removed mid-run never reads
    as a changed token."""
    path, command, ceiling, grace, watch = argv
    record = RunRecord(path)
    root, token = record.read("root"), record.read("id")
    if root is None:
        return 1
    try:
        with open(record.file("out"), "wb") as out, open(record.file("err"), "wb") as err:
            child = Popen(["bash", "-c", command], cwd=root, stdin=DEVNULL, stdout=out,
                          stderr=err)
    except OSError:
        record.remove()
        return 1
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    group = os.getpgrp()
    deadline = time.monotonic() + float(ceiling)
    while True:
        left = deadline - time.monotonic()
        if left <= 0:
            break
        try:
            code = child.wait(timeout=min(float(watch), left))
        except subprocess.TimeoutExpired:
            if not checkout_holds(root, token):
                # No call will ever deliver to a gone checkout: its record
                # goes before the KILL that ends this runner too.
                signal_groups([group], signal.SIGTERM)
                wait_grace(child, grace)
                try:
                    record.remove()
                finally:
                    signal_groups([group], signal.SIGKILL)
                return 1
            continue
        write_end_state(record, root)
        record.write("status", "%d\n" % exit_status(code))
        return 0
    signal_groups([group], signal.SIGTERM)
    wait_grace(child, grace)
    try:
        write_end_state(record, root)
        if record.write("overrun", ceiling + "\n"):
            record.write("status", "1\n")
    finally:
        signal_groups([group], signal.SIGKILL)
    return 1


def write_end_state(record: RunRecord, root: str) -> None:
    """Writes the tree state of the checkout root <root>, as its command left
    it, to <record>'s state-end. A tree the runner cannot read, or a write
    that fails, leaves the record with no end state, judged by its state
    alone: the status that follows is written all the same, so the result is
    never lost to it."""
    end = Git().at(root).tree_state()
    if not isinstance(end, GitFailure):
        record.write("state-end", end + "\n")


def wait_grace(child: Popen, grace: str) -> None:
    """Waits the grace for the command <child> to end after a TERM."""
    try:
        child.wait(timeout=float(grace))
    except subprocess.TimeoutExpired:
        pass


if __name__ == "__main__":
    sys.exit(runner_main(sys.argv[1:]))
