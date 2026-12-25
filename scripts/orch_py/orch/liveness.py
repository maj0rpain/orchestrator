"""The Liveness module, a concept module with no noun: whether the process
behind a record - an autopilot flow's claim held by this clone, a watch - is
still running.

It owns the main checkout's autopilot run/ layout (run/<issue>.pid, the run
record; run/<issue>.tick, the tick record: the tick's from the claim until
the tick starts the run, then the run's until its run record replaces it, or,
for a merge queue step, a recovery sync, a `ci` stop or a base stop, which start
no run, the tick's until the step releases its claim; run/<issue>.hit, the hit
file: the reset of a GitHub API rate limit a session hit; and run/<issue>.stop, the stop record: the landed
record of a tick's stop, kept across ticks so a retried stop resumes), the
record format,
`<pid> <start-time>`, which the deleted bash liveness.sh wrote too, and the
start-time reader: field 22 of /proc/<pid>/stat under ORCH_PROC_DIR (default
/proc) on a host with /proc, else `ps -o lstart=`, its words joined by `_`. A
record is alive while its pid runs with the start time it records; a
bare-pid or malformed one is stale. It answers whether an issue's claim is
alive (issue_alive, its run record, else its tick record) and whether the
wrapper this clone started for an issue still runs (run_alive, its run record
alone), which the tick asks before it picks the issue up and before a merge
queue step, a recovery sync or a `ci` stop on the issue's PR and before a base
stop on the issue. It owns too the
watch pidfile, under the clone's git common directory, holding its watch's
record and held by the watch lock - an exclusive flock on it, which its watch
keeps for its whole life and only the holder of which removes it - and the
session log naming (logs/<issue>-<phase>-<stamp>.log), the session's start as
that name gives it (log_start), every logged session by name and last change
alone (logged_sessions), and its retention: a session log last modified more
than 14 days ago is deleted (logs_prune). A session writes the hit file only at
the path the wrapper hands it.
"""
from __future__ import annotations

import calendar
import fcntl
import os
import re
import subprocess
import time
from typing import BinaryIO, Callable, List, Mapping, NamedTuple, Optional, Tuple

from orch.autopilot_session import autopilot_dir, iso_epoch
from orch.common import (DIR_STAMP_FORMAT, DIR_STAMP_PATTERN, dir_stamp, die, file_write,
                         file_write_atomic, mkdir_p_or_die, plain_number, read_raw, read_text,
                         read_text_or_die, rm_f, rm_f_or_raise, warn)


def proc_start(pid: int, env: Mapping[str, str]) -> Optional[str]:
    """The process's start time as one whitespace-free token; None when it
    cannot be read."""
    root = env.get("ORCH_PROC_DIR", "") or "/proc"
    if os.path.isdir(os.path.join(root, str(os.getpid()))):
        stat = read_text(os.path.join(root, str(pid), "stat"))
        if stat is None:
            return None
        # After the command name, field 22 is the 20th word.
        words = stat.rsplit(") ", 1)[-1].split()
        return words[19] if len(words) > 19 else None
    try:
        run = subprocess.run(
            ["ps", "-o", "lstart=", "-p", str(pid)], stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        )
    except OSError:
        return None
    words = run.stdout.decode("utf-8", "surrogateescape").split()
    if run.returncode != 0 or not words:
        return None
    return "_".join(words)


def record_of(pid: int, env: Mapping[str, str]) -> Optional[str]:
    """The process's record, `<pid> <start-time>` and a newline; None when
    its start time cannot be read."""
    start = proc_start(pid, env)
    return None if start is None else "%d %s\n" % (pid, start)


def record_pid(record: str) -> Optional[int]:
    """The pid a record names; None when its first word is no plain pid."""
    words = record.split()
    if not words or not plain_number(words[0]):
        return None
    return int(words[0])


def record_alive(record: str, env: Mapping[str, str]) -> bool:
    """Whether the record's process is running with the recorded start
    time."""
    parts = _record_parts(record)
    return parts is not None and proc_start(parts[0], env) == parts[1]


def _record_parts(record: str) -> Optional[Tuple[int, str]]:
    """The pid and start time a well-formed record, `<pid> <start-time>`,
    names; None for any other record - empty, torn, bare-pid or with extra
    words."""
    words = record.split()
    pid = record_pid(record)
    if pid is None or len(words) != 2:
        return None
    return pid, words[1]


def run_dir(main: str) -> str:
    """The directory of the issues' run and tick records under the main
    checkout <main> - bash liveness_subdir run."""
    return autopilot_dir(main) + "/run"


def issue_record(main: str, issue: str) -> str:
    """Issue <issue>'s record text - its run record's when there is one,
    else its tick record's, else "" - bash liveness_issue_record; "" too for
    a record that cannot be read."""
    for kind in ("pid", "tick"):
        path = _issue_file(main, issue, kind)
        if os.path.isfile(path):
            return read_raw(path) or ""
    return ""


def issue_alive(main: str, issue: str, env: Mapping[str, str]) -> Tuple[bool, str]:
    """Whether the process behind issue <issue>'s claim is alive, by its
    record under the main checkout <main> (issue_record); with neither
    record, gone - bash liveness_issue_alive. With it, the pid the record
    names, its first word, "" where there is no record."""
    record = issue_record(main, issue)
    return record_alive(record, env), record.split(" ", 1)[0].rstrip("\n")


def run_alive(main: str, issue: str, env: Mapping[str, str]) -> bool:
    """Whether issue <issue>'s run record under the main checkout <main>
    names a live process, by the record-alive rule: whether the wrapper this
    clone started for the issue still runs. Never its tick record, which can
    outlive its claim and name the tick itself. A missing, empty,
    unreadable, malformed or bare-pid run record is no live run."""
    record = read_text(_issue_file(main, issue, "pid"))
    return record is not None and record_alive(record, env)


def run_since(main: str, issue: str, env: Mapping[str, str]) -> Optional[int]:
    """When the live wrapper of issue <issue> under <main> wrote its run
    record, in epoch seconds: it opens its session's log only after that, so
    a log of the issue that started earlier is an earlier session's. None
    when no wrapper of the issue runs (run_alive)."""
    if not run_alive(main, issue, env):
        return None
    try:
        return int(os.stat(_issue_file(main, issue, "pid")).st_mtime)
    except FileNotFoundError:
        # It ended between the two reads.
        return None


def record_write(pid: int, path: str, env: Mapping[str, str]) -> bool:
    """Writes the process <pid>'s record to the file at <path>. Whether it
    held: False, with an orch: line, when the start time cannot be read or
    the file cannot be written."""
    record = record_of(pid, env)
    if record is None:
        warn("could not read the start time of pid %d" % pid)
        return False
    if not file_write_atomic(path, record, make_directory=False):
        warn("could not write " + path)
        return False
    return True


def file_alive(pid: int, path: str, env: Mapping[str, str]) -> bool:
    """Whether the file at <path> holds the record of <pid>, alive by the
    record-alive rule. An empty, malformed or unreadable file, or a record
    naming another pid, is stale."""
    record = read_text(path)
    return record is not None and record_pid(record) == pid and record_alive(record, env)


def _issue_file(main: str, issue: str, kind: str) -> str:
    """Issue <issue>'s file of <kind> (pid, tick, hit or stop) in the run
    directory under <main>."""
    return "%s/%s.%s" % (run_dir(main), issue, kind)


def tick_begin(main: Optional[str], issue: str, pid: int, env: Mapping[str, str]) -> None:
    """Right after a tick takes a claim, writes the process <pid>'s record
    as issue <issue>'s tick record under the main checkout <main> (None when
    it cannot be read), over an older one; once the tick has started the
    issue's run, it is called again with the run's pid (autopilot's
    spawn_run), so the record names the run until run_begin replaces it. A
    rewrite landing after run_begin leaves a tick record of the run's own
    process, which the run record outranks. A failed write warns and carries
    on, leaving any older record: with no record, the claim's process counts
    as gone. Any stop record
    the issue still has is removed first (stop_forget), so a record left by
    an earlier claim never applies to this one."""
    if main is not None:
        stop_forget(main, issue)
    record = record_of(pid, env)
    if (main is not None and record is not None
            and file_write_atomic(_issue_file(main, issue, "tick"), record)):
        return
    warn("could not write the tick record for issue #%s" % issue)


def run_begin(main: str, issue: str, pid: int, env: Mapping[str, str]) -> bool:
    """Writes the process <pid>'s run record for issue <issue> under <main>
    and removes the issue's tick record and hit file. Dies "could not create
    <dir>" when the run directory cannot be made; False, with an orch: line
    and the tick record left, when the record cannot be written."""
    mkdir_p_or_die(run_dir(main), "could not create " + run_dir(main))
    if not record_write(pid, _issue_file(main, issue, "pid"), env):
        return False
    rm_f(_issue_file(main, issue, "tick"))
    rm_f(_issue_file(main, issue, "hit"))
    return True


def run_end(main: str, issue: str, pid: int, env: Mapping[str, str]) -> None:
    """Removes issue <issue>'s run record only while it still names <pid>,
    so a later run's record survives an earlier run's exit."""
    path = _issue_file(main, issue, "pid")
    if file_alive(pid, path, env):
        rm_f(path)


def issue_forget(main: str, issue: str) -> None:
    """Removes both of issue <issue>'s records."""
    rm_f(_issue_file(main, issue, "pid"))
    rm_f(_issue_file(main, issue, "tick"))


def hit_path(main: str, issue: str) -> str:
    """Issue <issue>'s hit file, beside its run record: where a session
    writes the reset of a GitHub API rate limit it hit (#2577)."""
    return _issue_file(main, issue, "hit")


def stop_path(main: str, issue: str) -> str:
    """Issue <issue>'s stop record, beside its run record: the landed record
    of a tick's stop of the issue - its opening stop, the kind, phase and
    detail of the attempt that opened it, beside the writes that landed -
    kept across ticks until that stop lands or a tick takes a fresh claim on
    the issue."""
    return _issue_file(main, issue, "stop")


def stop_record_make(main: str, issue: str) -> bool:
    """Makes the run directory under <main> where it is missing and opens
    issue <issue>'s stop record for appending, created empty where it is
    missing. Whether both held."""
    try:
        file_write(stop_path(main, issue), "", append=True)
    except OSError:
        return False
    return True


def stop_forget(main: str, issue: str) -> None:
    """Removes issue <issue>'s stop record; a failed removal is ignored."""
    rm_f(stop_path(main, issue))


def hit_take(main: str, issue: str) -> str:
    """The text of issue <issue>'s hit file, its trailing newlines dropped,
    the file removed; "" when there is none. A failed removal is ignored.
    The file is read once, through common.read_text_or_die, as
    autopilot_session.LimitPause.held reads a pause file: one gone after its
    existence check is no hit and nothing is removed; one that exists but
    cannot be read dies `could not read <path>`, kept, so the GitHub reset
    it records is never lost."""
    path = hit_path(main, issue)
    if not os.path.isfile(path):
        return ""
    text = read_text_or_die(path)
    if text is None:
        return ""
    rm_f(path)
    return text


def logs_dir(main: str) -> str:
    """The session logs' directory under the main checkout <main>."""
    return autopilot_dir(main) + "/logs"


# A session log's name, as log_path writes it: its issue, its phase word (a
# flow phase, or sync for a sync session's log) and its stamp.
LOG_NAME = re.compile(r"(?P<issue>[0-9]+)-(?P<phase>[^-]+)-(?P<stamp>%s)\.log"
                      % DIR_STAMP_PATTERN)


def log_path(main: str, issue: str, phase: str, clock: Callable[[], float]) -> str:
    """A new session log's path, logs/<issue>-<phase>-<stamp>.log, stamped
    with the time <clock> reads; makes the logs directory, dying "could not
    create <dir>" when it cannot."""
    folder = logs_dir(main)
    mkdir_p_or_die(folder, "could not create " + folder)
    return "%s/%s-%s-%s.log" % (folder, issue, phase, dir_stamp(clock))


def log_start(log: str) -> Optional[int]:
    """When the session of the session log at <log> started, in epoch
    seconds, as its name's stamp gives it; None for a name that is no
    session log's or a stamp that is no time."""
    parsed = LOG_NAME.fullmatch(os.path.basename(log))
    if not parsed:
        return None
    try:
        return calendar.timegm(time.strptime(parsed["stamp"], DIR_STAMP_FORMAT))
    except ValueError:
        return None


class LoggedSession(NamedTuple):
    """A session as its log's name and last change give it, the log never
    opened: its issue, its phase word, and its start and end in epoch
    seconds."""

    issue: int
    phase: str
    start: int
    end: int


def logged_sessions(main: str) -> List[LoggedSession]:
    """The session of each session log under <main>, in no order; none where
    there is no logs directory, and an OSError where it cannot be listed or a
    log's last change cannot be read."""
    try:
        entries = list(os.scandir(logs_dir(main)))
    except FileNotFoundError:
        return []
    sessions = []
    for entry in entries:
        parsed, start = LOG_NAME.fullmatch(entry.name), log_start(entry.name)
        if parsed and start is not None:
            sessions.append(LoggedSession(int(parsed["issue"]), parsed["phase"], start,
                                          int(entry.stat(follow_symlinks=False).st_mtime)))
    return sessions


def latest_log(main: str, issue: str, phase: str = "") -> str:
    """The newest session log of issue <issue> (of <phase>, when given),
    ordered by its stamp whatever its phase; "" when there is none. A name
    LOG_NAME does not match in full is no session log."""
    try:
        names = os.listdir(logs_dir(main))
    except OSError:
        return ""
    stamped = []
    for name in names:
        parsed = LOG_NAME.fullmatch(name)
        if not parsed or parsed["issue"] != issue:
            continue
        if phase and parsed["phase"] != phase:
            continue
        stamped.append((parsed["stamp"], name))
    if not stamped:
        return ""
    return "%s/%s" % (logs_dir(main), max(stamped)[1])


def claim_log(main: str, issue: str, phase: str, claimed: str) -> str:
    """The log of the session whose claim on issue <issue> at <phase> was
    taken at <claimed>, a UTC timestamp: latest_log, unless its stamp is
    earlier, which makes it an earlier session's; "" when there is none yet.
    Only the names are read."""
    log = latest_log(main, issue, phase)
    taken, started = iso_epoch(claimed), log_start(log)
    if taken is not None and (started is None or started < taken):
        return ""
    return log


# How old a session log must be to be pruned: 14 days, a fixed constant and
# no setting.
LOG_RETENTION_SECONDS = 14 * 24 * 60 * 60


def logs_prune(main: str, now: float) -> bool:
    """Deletes the session logs (logs/<issue>-<phase>-<stamp>.log) last
    modified more than 14 days before <now>, and nothing else in the logs
    directory. Whether it all went: a missing logs directory is no failure;
    one that is no directory, or cannot be listed, or a log that cannot be
    deleted, warns with an orch: line and is."""
    folder = logs_dir(main)
    if not os.path.exists(folder):
        return True
    if not os.path.isdir(folder):
        warn("could not prune the session logs: %s is not a directory" % folder)
        return False
    try:
        entries = list(os.scandir(folder))
    except OSError:
        warn("could not prune the session logs: %s could not be listed" % folder)
        return False
    pruned = True
    for entry in sorted(entries, key=lambda entry: entry.name):
        try:
            old = (entry.is_file(follow_symlinks=False)
                   and now - entry.stat(follow_symlinks=False).st_mtime > LOG_RETENTION_SECONDS)
        except OSError:
            old = False
        if not old or not LOG_NAME.fullmatch(entry.name):
            continue
        path = "%s/%s" % (folder, entry.name)
        try:
            rm_f_or_raise(path)
        except OSError:
            warn("could not delete the old session log " + path)
            pruned = False
    return pruned


def clone_orchestrator_dir(git) -> str:
    """The clone's orchestrator directory, under the git common directory
    the git adapter <git> reads, made absolute, which every worktree of the
    clone reaches alike. Dies when there is none."""
    common = git.git_common_dir()
    if not common or not os.path.isdir(common):
        die("could not find the clone's git common directory")
    return os.path.realpath(common) + "/orchestrator"


def watch_pidfile(git) -> str:
    """The clone's watch pidfile - bash liveness_watch_pidfile."""
    return clone_orchestrator_dir(git) + "/autopilot-watch.pid"


def watch_begin(pidfile: str, env: Mapping[str, str]) -> Optional[BinaryIO]:
    """Takes the watch pidfile <pidfile> for this process: the handle, the
    pidfile open and held by the watch lock, an exclusive flock kept until
    watch_end, its record this process's. Exactly one process holds the
    lock, and the kernel drops a dead holder's, so a record whose process is
    gone is replaced. Dies while another watch holds the lock, naming the
    pid its record names (no pid when the record cannot be read), or while
    the record names a live process other than this one holding no lock (a
    watch from before the lock), leaving its pidfile unchanged; dies "could not create <dir>" when
    the directory cannot be made, "could not lock <pidfile>" when the lock
    fails other than by being held, and "could not write <pidfile>" when the
    pidfile cannot be opened or its record written. None, with a warning
    and no pidfile, when this process's start time cannot be read."""
    directory = os.path.dirname(pidfile)
    mkdir_p_or_die(directory, "could not create " + directory)
    hold = _watch_lock(pidfile)
    other = _held_record(hold)
    # A record naming this process is one it left behind, a release that
    # could not remove the pidfile: no other watch runs, so it is replaced.
    if record_alive(other, env) and record_pid(other) != os.getpid():
        hold.close()
        die(_watch_refusal(other))
    record = record_of(os.getpid(), env)
    if record is None:
        warn("could not read the start time of pid %d" % os.getpid())
        watch_end(hold)
        return None
    data = record.encode("utf-8")
    try:
        hold.truncate(0)
        whole = hold.write(data) == len(data)
    except OSError:
        whole = False
    if not whole:
        watch_end(hold)
        die("could not write " + pidfile)
    return hold


def _watch_lock(pidfile: str) -> BinaryIO:
    """The watch pidfile <pidfile> opened - made when absent - and locked by
    an exclusive, non-blocking flock, still the file at its path once
    locked: one an exiting watch removed between the open and the lock is
    closed, and the take tried again. Python opens it non-inheritable, so no
    process the watch starts holds the lock, and unbuffered, so a record
    write that fails leaves nothing for the close to write again. Dies as
    watch_begin says."""
    while True:
        try:
            hold = open(pidfile, "a+b", buffering=0)
        except OSError:
            die("could not write " + pidfile)
        try:
            fcntl.flock(hold.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            other = _held_record(hold)
            hold.close()
            die(_watch_refusal(other))
        except OSError:
            hold.close()
            die("could not lock " + pidfile)
        if _still_at(hold, pidfile):
            return hold
        hold.close()


def _still_at(hold: BinaryIO, path: str) -> bool:
    """Whether the open file <hold> is still the file at <path>."""
    try:
        return os.path.samestat(os.fstat(hold.fileno()), os.stat(path))
    except OSError:
        return False


def _held_record(hold: BinaryIO) -> str:
    """The record in the open pidfile <hold>; "" when it cannot be read."""
    try:
        hold.seek(0)
        return hold.read().decode("utf-8", "surrogateescape")
    except OSError:
        return ""


def _watch_refusal(other: str) -> str:
    """The refusal of a watch while another runs, naming the pid the other
    watch's record <other> names, or no pid when the record is empty or
    malformed - anything but `<pid> <start-time>`, a torn or bare-pid record
    included."""
    parts = _record_parts(other)
    if parts is None:
        return "another autopilot watch is already running in this clone"
    return "another autopilot watch (pid %d) is already running in this clone" % parts[0]


def watch_end(hold: BinaryIO) -> None:
    """Releases the watch pidfile watch_begin took, by its handle <hold>:
    removes the pidfile while the lock is still held, then drops the lock by
    closing the file. Only the holder removes it, so an exiting watch never
    removes a pidfile another watch holds; a second release of one handle
    does nothing."""
    if hold.closed:
        return
    rm_f(hold.name)
    hold.close()
