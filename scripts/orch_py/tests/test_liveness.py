"""The Liveness module's writes, called directly beside its reads, which
doctor already calls: the run and tick records, the hit file, the session log
names and their prune, each under a tmp_path main checkout, and the watch
pidfile's take and release under the watch lock (the watch verb's own cases
are test_autopilot_watch.py's). The record, hit file and session log cases
were ported from the deleted bash liveness section; the watch lock's are new,
as the bash took no lock. A live record names the pytest process; a gone one
a child that has exited."""
from __future__ import annotations

import fcntl
import os
import re
import resource
import subprocess
import sys
import time

import pytest

from conftest import (PACKAGE_ROOT, PINNED_CLOCK, before_first_call, died_of, fail_every_lock,
                      kill_recorded, refuse, unreadable)
from orch import liveness
from orch.common import file_write

ENV: dict = {}


def dead_pid():
    """The pid of a process that has exited."""
    child = subprocess.Popen(["true"])
    child.wait()
    return child.pid


@pytest.fixture
def main(tmp_path):
    """The main checkout: tmp_path/main, its run directory made."""
    path = tmp_path / "main"
    (path / ".orchestrator" / "autopilot" / "run").mkdir(parents=True)
    return str(path)


def run_file(main, name):
    return os.path.join(main, ".orchestrator", "autopilot", "run", name)


def logs(main):
    return os.path.join(main, ".orchestrator", "autopilot", "logs")


def read(path):
    with open(path) as f:
        return f.read()


# --- run and tick records ------------------------------------------------------


def test_run_begin_writes_the_caller_s_record_and_clears_the_tick_record_and_hit_file(main):
    file_write(run_file(main, "10.tick"), "old\n")
    file_write(run_file(main, "10.hit"), "x\n")

    assert liveness.run_begin(main, "10", os.getpid(), ENV) is True
    record = read(run_file(main, "10.pid"))
    assert re.fullmatch(r"%d [^\s]+\n" % os.getpid(), record)
    assert liveness.issue_alive(main, "10", ENV) == (True, str(os.getpid()))
    assert not os.path.exists(run_file(main, "10.tick"))
    assert not os.path.exists(run_file(main, "10.hit"))


def unreadable_proc(tmp_path):
    """An ORCH_PROC_DIR holding this process's entry - so it is read as a
    /proc host - and no stat for any pid: every start time is unreadable."""
    proc = tmp_path / "proc"
    (proc / str(os.getpid())).mkdir(parents=True)
    return {"ORCH_PROC_DIR": str(proc)}


def test_run_begin_with_an_unreadable_start_time_fails_keeping_the_tick_record(
        main, tmp_path, capsys):
    file_write(run_file(main, "11.tick"), "old\n")

    assert liveness.run_begin(main, "11", 4242, unreadable_proc(tmp_path)) is False
    assert capsys.readouterr().err == "orch: could not read the start time of pid 4242\n"
    assert not os.path.exists(run_file(main, "11.pid"))
    assert read(run_file(main, "11.tick")) == "old\n"


def test_tick_begin_replaces_an_older_tick_record_with_the_caller_s(main):
    file_write(run_file(main, "12.tick"), "old\n")

    liveness.tick_begin(main, "12", os.getpid(), ENV)

    assert re.fullmatch(r"%d [^\s]+\n" % os.getpid(), read(run_file(main, "12.tick")))


@pytest.mark.parametrize("unreadable_main", [False, True])
def test_a_tick_record_that_cannot_be_written_warns_and_carries_on(
        main, capsys, unreadable_main):
    run_dir = run_file(main, "")
    os.rmdir(run_dir)
    file_write(run_dir.rstrip("/"), "a file\n")

    liveness.tick_begin(None if unreadable_main else main, "13", os.getpid(), ENV)

    assert capsys.readouterr().err == "orch: could not write the tick record for issue #13\n"


def test_the_run_record_outranks_the_tick_record(main):
    liveness.tick_begin(main, "8", os.getpid(), ENV)
    file_write(run_file(main, "8.pid"), "%d 1\n" % os.getpid())

    assert liveness.issue_alive(main, "8", ENV)[0] is False
    os.remove(run_file(main, "8.pid"))
    assert liveness.issue_alive(main, "8", ENV) == (True, str(os.getpid()))


def test_a_run_record_naming_a_live_process_with_its_start_time_is_a_live_run(main):
    liveness.run_begin(main, "16", os.getpid(), ENV)

    assert liveness.run_alive(main, "16", ENV) is True


@pytest.mark.parametrize("record", [
    "{pid} 1\n",
    "{pid}\n",
    "{pid} 1 2\n",
    "not a record\n",
    "",
], ids=["another-start-time", "bare-pid", "extra-words", "no-pid", "empty"])
def test_a_run_record_of_another_start_time_or_malformed_empty_or_bare_pid_is_no_live_run(
        main, record):
    file_write(run_file(main, "17.pid"), record.format(pid=os.getpid()))

    assert liveness.run_alive(main, "17", ENV) is False


@pytest.mark.parametrize("pid, names_a_pid", [
    ("2147483647", True),
    ("2147483648", False),
    ("9" * 5000, False),
], ids=["largest-pid", "one-above", "5000-digits"])
def test_a_record_names_a_pid_only_up_to_the_largest_process_id(main, tmp_path, pid, names_a_pid):
    # A start time recorded for every pid, so only the pid decides. No file name
    # can hold 5000 digits, so that pid gets no stat.
    env = unreadable_proc(tmp_path)
    if len(pid) < 5000:
        file_write(os.path.join(env["ORCH_PROC_DIR"], pid, "stat"),
                   "%s (session) S%s 77\n" % (pid, " 0" * 18))
    record = "%s 77\n" % pid
    file_write(run_file(main, "20.pid"), record)

    assert liveness.record_pid(record) == (int(pid) if names_a_pid else None)
    assert liveness.run_alive(main, "20", env) is names_a_pid


def test_a_run_record_naming_a_gone_process_is_no_live_run(main):
    liveness.run_begin(main, "18", os.getpid(), ENV)
    file_write(run_file(main, "18.pid"), read(run_file(main, "18.pid")).replace(
        str(os.getpid()), str(dead_pid()), 1))

    assert liveness.run_alive(main, "18", ENV) is False


def test_an_unreadable_run_record_is_no_live_run(main, monkeypatch):
    liveness.run_begin(main, "19", os.getpid(), ENV)
    unreadable(monkeypatch, run_file(main, "19.pid"))

    assert liveness.run_alive(main, "19", ENV) is False


def test_no_run_record_is_no_live_run_even_beside_a_live_tick_record(main):
    assert liveness.run_alive(main, "20", ENV) is False
    liveness.tick_begin(main, "20", os.getpid(), ENV)

    assert liveness.issue_alive(main, "20", ENV)[0] is True
    assert liveness.run_alive(main, "20", ENV) is False


def test_run_end_removes_the_record_only_while_it_names_the_caller(main):
    gone = dead_pid()
    liveness.run_begin(main, "14", os.getpid(), ENV)

    liveness.run_end(main, "14", gone, ENV)
    assert os.path.exists(run_file(main, "14.pid"))
    liveness.run_end(main, "14", os.getpid(), ENV)
    assert not os.path.exists(run_file(main, "14.pid"))

    liveness.run_begin(main, "15", os.getpid(), ENV)
    file_write(run_file(main, "15.pid"), "999\n")
    liveness.run_end(main, "15", os.getpid(), ENV)
    assert read(run_file(main, "15.pid")) == "999\n"


def test_issue_forget_leaves_neither_record(main):
    liveness.tick_begin(main, "23", os.getpid(), ENV)
    liveness.run_begin(main, "23", os.getpid(), ENV)
    file_write(run_file(main, "23.tick"), "x\n")

    liveness.issue_forget(main, "23")

    assert sorted(os.listdir(run_file(main, ""))) == []


# --- the hit file -----------------------------------------------------------------


def test_hit_take_gives_the_hit_file_s_text_and_removes_it(main):
    file_write(liveness.hit_path(main, "30"), "2030-01-01T00:00:00Z\n")

    assert liveness.hit_path(main, "30") == run_file(main, "30.hit")
    assert liveness.hit_take(main, "30") == "2030-01-01T00:00:00Z"
    assert not os.path.exists(run_file(main, "30.hit"))
    assert liveness.hit_take(main, "30") == ""


def test_hit_take_of_an_unreadable_hit_file_dies_naming_it_and_keeps_it(
        main, capsys, monkeypatch):
    path = liveness.hit_path(main, "30")
    file_write(path, "2030-01-01T00:00:00Z\n")
    unreadable(monkeypatch, path)

    died = died_of(capsys, lambda: liveness.hit_take(main, "30"))

    assert died == (1, "", "orch: could not read %s\n" % path)
    assert read(path) == "2030-01-01T00:00:00Z\n"


# --- session logs -----------------------------------------------------------------


def test_log_path_names_issue_phase_and_stamp_making_the_logs_directory(main):
    path = liveness.log_path(main, "30", "spec", lambda: PINNED_CLOCK)

    assert path == os.path.join(logs(main), "30-spec-20260102-030405.log")
    assert os.path.isdir(logs(main))


def test_latest_log_picks_the_newest_by_stamp_of_the_phase_or_of_any(main):
    assert liveness.latest_log(main, "30") == ""
    written = liveness.log_path(main, "30", "spec", lambda: PINNED_CLOCK)
    file_write(written, "")
    for name in ("30-spec-20260101-000000.log", "30-spec-notes.log",
                 "30-implement-20990202-000000.log", "300-spec-20991212-000000.log"):
        file_write(os.path.join(logs(main), name), "")

    assert liveness.latest_log(main, "30", "spec") == written
    assert liveness.latest_log(main, "30") == os.path.join(
        logs(main), "30-implement-20990202-000000.log")
    assert liveness.latest_log(main, "3") == ""


def aged(path, days):
    """<path> written, last modified <days> days ago."""
    file_write(path, "")
    then = time.time() - days * 86400
    os.utime(path, (then, then))


def test_the_prune_deletes_only_session_logs_older_than_14_days(main):
    old = liveness.log_path(main, "30", "spec", lambda: PINNED_CLOCK)
    aged(old, 15)
    fresh = os.path.join(logs(main), "31-spec-20260102-030405.log")
    aged(fresh, 13)
    other = os.path.join(logs(main), "notes.txt")
    aged(other, 30)
    odd = os.path.join(logs(main), "x-spec-20260102-030405.log")
    aged(odd, 30)

    assert liveness.logs_prune(main, time.time()) is True
    assert sorted(os.listdir(logs(main))) == ["31-spec-20260102-030405.log", "notes.txt",
                                              "x-spec-20260102-030405.log"]


def test_the_prune_of_no_logs_directory_is_no_failure(main, capsys):
    assert (liveness.logs_prune(main, time.time()), capsys.readouterr().err) == (True, "")


def test_a_logs_path_that_is_no_directory_warns_and_fails(main, capsys):
    file_write(logs(main), "a file\n")

    assert liveness.logs_prune(main, time.time()) is False
    assert capsys.readouterr().err == (
        "orch: could not prune the session logs: %s is not a directory\n" % logs(main))


def test_a_logs_directory_that_cannot_be_listed_warns_and_fails(main, capsys, monkeypatch):
    os.makedirs(logs(main))

    def unlistable(path):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(liveness.os, "scandir", unlistable)

    assert liveness.logs_prune(main, time.time()) is False
    assert capsys.readouterr().err == (
        "orch: could not prune the session logs: %s could not be listed\n" % logs(main))


def test_a_session_log_that_cannot_be_deleted_warns_and_the_rest_are_pruned(
        main, capsys, monkeypatch):
    stuck = os.path.join(logs(main), "30-spec-20260101-000000.log")
    gone = os.path.join(logs(main), "31-spec-20260101-000000.log")
    aged(stuck, 20)
    aged(gone, 20)
    refuse(monkeypatch, "remove", stuck)

    assert liveness.logs_prune(main, time.time()) is False
    assert capsys.readouterr().err == "orch: could not delete the old session log %s\n" % stuck
    assert os.listdir(logs(main)) == ["30-spec-20260101-000000.log"]


# --- the watch pidfile -----------------------------------------------------------


@pytest.fixture
def pidfile(tmp_path):
    """The watch pidfile, in a directory not yet made."""
    return str(tmp_path / "orchestrator" / "autopilot-watch.pid")


OWN_RECORD = liveness.record_of(os.getpid(), ENV)


def test_a_released_handle_released_again_after_another_take_leaves_the_new_holder_s_pidfile(
        pidfile):
    first = liveness.watch_begin(pidfile, ENV)
    liveness.watch_end(first)
    second = liveness.watch_begin(pidfile, ENV)

    liveness.watch_end(first)

    assert read(pidfile) == OWN_RECORD
    liveness.watch_end(second)
    assert not os.path.exists(pidfile)


def refused(pidfile, capsys):
    """watch_begin's death on <pidfile>: its exit code and stderr."""
    with pytest.raises(SystemExit) as died:
        liveness.watch_begin(pidfile, ENV)
    return died.value.code, capsys.readouterr().err


def test_a_second_take_while_the_first_is_held_is_refused_naming_its_pid(pidfile, capsys):
    held = liveness.watch_begin(pidfile, ENV)

    assert refused(pidfile, capsys) == (
        1, "orch: another autopilot watch (pid %d) is already running in this clone\n"
        % os.getpid())
    assert read(pidfile) == OWN_RECORD
    liveness.watch_end(held)


@pytest.mark.parametrize("record", ["", "x 34\n"])
def test_a_held_lock_whose_record_cannot_be_read_is_refused_with_no_pid(
        pidfile, capsys, record):
    held = liveness.watch_begin(pidfile, ENV)
    with open(pidfile, "w") as torn:
        torn.write(record)

    assert refused(pidfile, capsys) == (
        1, "orch: another autopilot watch is already running in this clone\n")
    liveness.watch_end(held)


def test_a_live_record_with_no_lock_held_is_refused_and_left_unchanged(pidfile, capsys):
    parent = liveness.record_of(os.getppid(), ENV)
    file_write(pidfile, parent)

    assert refused(pidfile, capsys) == (
        1, "orch: another autopilot watch (pid %d) is already running in this clone\n"
        % os.getppid())
    assert read(pidfile) == parent


def test_a_record_whose_process_is_gone_is_replaced(pidfile):
    file_write(pidfile, "%d 1\n" % dead_pid())

    held = liveness.watch_begin(pidfile, ENV)

    assert read(pidfile) == OWN_RECORD
    liveness.watch_end(held)


def test_a_record_this_process_left_behind_is_replaced(pidfile):
    file_write(pidfile, OWN_RECORD)

    held = liveness.watch_begin(pidfile, ENV)

    assert read(pidfile) == OWN_RECORD
    liveness.watch_end(held)
    assert not os.path.exists(pidfile)


def test_a_lock_failing_other_than_by_being_held_dies_leaving_no_record(
        pidfile, capsys, monkeypatch):
    fail_every_lock(monkeypatch)

    assert refused(pidfile, capsys) == (1, "orch: could not lock %s\n" % pidfile)
    assert read(pidfile) == ""


def test_a_pidfile_removed_between_the_open_and_the_lock_ends_up_holding_this_record(
        pidfile, capsys, monkeypatch):
    before_first_call(monkeypatch, fcntl, "flock", lambda: os.remove(pidfile))
    held = liveness.watch_begin(pidfile, ENV)

    assert read(pidfile) == OWN_RECORD
    assert refused(pidfile, capsys) == (
        1, "orch: another autopilot watch (pid %d) is already running in this clone\n"
        % os.getpid())
    liveness.watch_end(held)


def test_a_record_that_cannot_be_written_dies_leaving_no_pidfile(pidfile, capsys):
    # A file size limit of 0 fails the record's write with EFBIG; Python
    # ignores the SIGXFSZ that comes with it.
    soft, hard = resource.getrlimit(resource.RLIMIT_FSIZE)
    resource.setrlimit(resource.RLIMIT_FSIZE, (0, hard))
    try:
        death = refused(pidfile, capsys)
    finally:
        resource.setrlimit(resource.RLIMIT_FSIZE, (soft, hard))

    assert death == (1, "orch: could not write %s\n" % pidfile)
    assert not os.path.exists(pidfile)


# A holder that takes the pidfile argv[2] with the orch package under argv[1],
# starts a child that inherits every inheritable file, prints the child's pid
# and exits without releasing, as a crash ends it.
CRASHING_HOLDER = """
import os, subprocess, sys
sys.path.insert(0, sys.argv[1])
from orch import liveness
held = liveness.watch_begin(sys.argv[2], {})
child = subprocess.Popen(["sleep", "60"], close_fds=False, stdout=subprocess.DEVNULL)
print(child.pid, flush=True)
os._exit(0)
"""


def test_a_child_the_holder_started_never_holds_the_lock(pidfile):
    holder = subprocess.run([sys.executable, "-c", CRASHING_HOLDER, str(PACKAGE_ROOT), pidfile],
                            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, check=True)
    child = int(holder.stdout)
    try:
        held = liveness.watch_begin(pidfile, ENV)
    finally:
        kill_recorded(child)

    assert read(pidfile) == OWN_RECORD
    liveness.watch_end(held)
