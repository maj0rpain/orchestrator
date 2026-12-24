"""The verification noun (a re-callable command, ADR-0065), in-process: `run`
and `stop` driven through orch.verification.run against real repositories in
tmp_path and real tiny subprocesses, with the block, grace, ceiling and poll
knobs turned down to fractions of a second. Process lifetime and git's real
tree state are the behaviour under test, so neither is faked: the cases of a
run's own writes (#5884) run commands that write inside the repository
itself, across two calls. A group surviving the KILL, which no
real process can show, is made with os.killpg monkeypatched to signal
nothing. Two refusals run on FakeGit instead: a git config git cannot read,
since a real broken config fails an earlier read before the ceiling read, and
a working tree git cannot read, since a file's mode denies root nothing."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
import time

import pytest

from conftest import (
    VERIFICATION_KNOBS,
    committed,
    died_of,
    file_texts,
    git_repo,
    gone,
    kill_recorded,
    run_git as git,
    stop,
    until,
    verification_records as records,
    verification_store,
    worktree_add,
    write,
)
from orch import verification
from orch.cli import run_context
from orch.git import FakeGit, Git, GitFailure

# The knobs every call runs under unless a test sets its own: a block long
# enough to deliver a quick run, over the shared short grace and fast poll.
KNOBS = dict(VERIFICATION_KNOBS, ORCH_WAIT_BLOCK="10")

# The lines a call prints when it replaces a live run, when it would replace a
# replacement, and when it discards a finished result.
REPLACED = ("orch: the working tree changed since this command's run began - that run is"
            " stopped and a fresh one started\n")
REPLACED_TWICE = ("orch: the working tree changed under two runs of this command in a row - a"
                  " command that changes the working tree while it runs cannot be waited for"
                  " across calls: have git ignore the files it writes, then run the same"
                  " command again\n")
DISCARDED = ("orch: the working tree is not the one this command's finished run was on - its"
             " result is discarded and the command run again\n")
STILL = "orch: still running after 0.05s - run the same command again\n"


def one_commit_repo(root):
    """A repository at <root> with one commit: its root, resolved as git
    names it."""
    git_repo(root)
    committed(root, {"README.md": "readme\n"}, "first")
    return root.resolve()


@pytest.fixture(scope="module")
def repo_template(tmp_path_factory):
    """A repository with one commit, built once per module for `repo` to copy
    and never used as a checkout: its root."""
    return one_commit_repo(tmp_path_factory.mktemp("template") / "repo")


@pytest.fixture
def repo(tmp_path, repo_template):
    """A repository at tmp_path/repo with one commit: its root, resolved as
    git names it."""
    root = tmp_path / "repo"
    shutil.copytree(str(repo_template), str(root), symlinks=True)
    return root.resolve()


@pytest.fixture(scope="module")
def refusing_repo(tmp_path_factory):
    """A repository with one commit shared by the module's cases that never
    touch the store - the refusal cases and the stop with no run: its
    root."""
    return one_commit_repo(tmp_path_factory.mktemp("refusing") / "repo")


@pytest.fixture(autouse=True)
def no_runner_left():
    """Every runner a test started is stopped with its group once it ends,
    through the shared teardown stop: the real killpg, then a wait of at most
    TEARDOWN_WAIT, which the protocol bound backs."""
    yield
    try:
        stop(*verification.RUNNERS, group=True)
    finally:
        del verification.RUNNERS[:]


def verify(root, *argv, **knobs):
    """`orch.sh verification <argv>` in-process in the checkout at <root>,
    under KNOBS with <knobs> over them: its exit code, a SystemExit's
    included."""
    env = dict(os.environ, **KNOBS)
    env.update(knobs)
    try:
        return verification.run(list(argv), run_context(Git(cwd=str(root)), env, str(root)))
    except SystemExit as died:
        return died.code


def the_record(root):
    """The one record in the store of <root>."""
    names = records(root)
    assert len(names) == 1, names
    return verification_store(root) / names[0]


def gated(tmp_path, tail="echo done", gate="gate"):
    """A command line that logs one start to tmp_path/starts, waits for
    tmp_path/<gate> to exist, then runs <tail>: for a run the test releases by
    creating the gate. A run no test releases takes endless."""
    return 'echo start >>"%s"; while [ ! -f "%s" ]; do sleep 0.005; done; %s' % (
        tmp_path / "starts", tmp_path / gate, tail)


def endless(tmp_path):
    """A command line that logs one start to tmp_path/starts, then never ends
    by itself: for a run that is only ever stopped, killed, replaced, ended at
    a ceiling or left to the teardown. It sleeps in the background and waits,
    so a TERM trap runs at once, where bash would hold it back until a
    foreground sleep ended. The one exception is a test that delivers such a
    run's stderr, as the two ceiling tests do: it writes its loop inline, with
    a group redirect that drops bash's report of the ended sleep."""
    return 'echo start >>"%s"; while :; do sleep 600 & wait; done' % (tmp_path / "starts")


def starts(tmp_path):
    path = tmp_path / "starts"
    return len(path.read_text().splitlines()) if path.exists() else 0


def group_of(record):
    return int((record / "pid").read_text().split()[0])


def test_a_run_finishing_inside_the_call_is_delivered_whole_with_its_status(repo, capsys):
    code = verify(repo, "run", "echo out; echo err >&2; exit 3")

    out, err = capsys.readouterr()
    assert (code, out, err) == (3, "out\n", "err\n")


def test_a_run_still_going_exits_75_and_the_same_line_again_attaches(repo, tmp_path, capsys):
    command = gated(tmp_path)

    first = verify(repo, "run", command, ORCH_WAIT_BLOCK="0.05")
    first_out = capsys.readouterr()
    assert until(lambda: starts(tmp_path) == 1)
    again = verify(repo, "run", command, ORCH_WAIT_BLOCK="0.05")
    capsys.readouterr()
    (tmp_path / "gate").write_text("")
    delivered = verify(repo, "run", command)

    assert (first, tuple(first_out)) == (75, ("", STILL))
    assert (again, delivered, capsys.readouterr().out, starts(tmp_path)) == (75, 0, "done\n", 1)
    assert records(repo) == []


def test_a_command_s_own_75_is_delivered_as_1(repo, capsys):
    code = verify(repo, "run", "exit 75")

    assert (code, capsys.readouterr().err) == (
        1, "orch: the command exited 75 - delivered as exit 1, its real status\n")


def test_a_run_nobody_waits_on_is_stopped_at_its_ceiling_and_the_next_call_fails_it(
        repo, tmp_path, capsys):
    git(repo, "config", "orchestrator.verification.timeout", "0.3")
    # The group redirect drops the "Terminated" report bash always makes of the
    # sleep it was in.
    command = ("trap 'echo TERM >\"%s\"; exit 0' TERM; echo partial;"
               " while :; do { sleep 600; } 2>/dev/null; done") % (tmp_path / "termed")

    running = verify(repo, "run", command, ORCH_WAIT_BLOCK="0.05")
    record = the_record(repo)
    assert until(lambda: (record / "status").exists())
    capsys.readouterr()
    code = verify(repo, "run", command)

    out, err = capsys.readouterr()
    assert (running, code, out, (tmp_path / "termed").read_text()) == (75, 1, "partial\n", "TERM\n")
    assert err == ("orch: the run was still going after the ceiling of 0.3s"
                   " (orchestrator.verification.timeout) and was stopped\n")


@pytest.mark.parametrize("verb, knob, value, message", [
    ("run", "ORCH_WAIT_BLOCK", "0", "ORCH_WAIT_BLOCK must be greater than zero: 0"),
    ("stop", "ORCH_VERIFICATION_GRACE", "-1", "ORCH_VERIFICATION_GRACE is not a number: -1"),
    ("run", "ORCH_VERIFICATION_WATCH", "0", "ORCH_VERIFICATION_WATCH must be greater than zero: 0"),
])
def test_a_knob_out_of_range_is_refused(refusing_repo, capsys, verb, knob, value, message):
    code = verify(refusing_repo, verb, "true" if verb == "run" else str(refusing_repo),
                  **{knob: value})

    assert (code, capsys.readouterr().err, records(refusing_repo)) == (
        1, "orch: %s\n" % message, [])


@pytest.fixture
def ceiling_unset_after(refusing_repo):
    """<refusing_repo>, its orchestrator.verification.timeout, which the test
    sets, unset again once the test ends, so no other case sharing it meets
    the key."""
    yield refusing_repo
    git(refusing_repo, "config", "--unset", "orchestrator.verification.timeout")


@pytest.mark.parametrize("ceiling", ["abc", "0",
    "1.2.3",
])
def test_a_ceiling_that_is_no_positive_number_is_refused_naming_its_key(
        ceiling_unset_after, capsys, ceiling):
    git(ceiling_unset_after, "config", "orchestrator.verification.timeout", ceiling)

    code = verify(ceiling_unset_after, "run", "true")

    assert (code, capsys.readouterr().err) == (
        1, "orch: orchestrator.verification.timeout is %s - it must be a positive number of"
           " seconds (git config orchestrator.verification.timeout <seconds>)\n" % ceiling)


def test_a_git_config_git_cannot_read_refuses_the_ceiling_read(refusing_repo, capsys):
    """Through the in-process fake, whose checkout read still answers, so the
    run reaches the ceiling read: a real broken config fails that read
    first."""
    fake = FakeGit(toplevel=str(refusing_repo), config_read_fails={"global"})
    fake.seed("main_checkout", answer=str(refusing_repo))

    assert died_of(capsys, lambda: verification.run(
        ["run", "true"], run_context(fake, dict(os.environ, **KNOBS)))) == (
        1, "", "orch: cannot read git config\n")
    assert records(refusing_repo) == []


@pytest.mark.parametrize("stderr, reason", [
    ('error: open("b.py"): Permission denied\nfatal: cannot hash b.py\n',
     'error: open("b.py"): Permission denied'),
    ("", "git gave no reason"),
], ids=["git-s-reason", "no-reason"])
def test_a_working_tree_git_cannot_read_is_refused_leaving_the_records_as_they_were(
        repo, capsys, stderr, reason):
    record = bash_record(repo, "true", pid="99999999 x\n", out="old\n", err="", status="0\n")
    before = file_texts(record)
    fake = FakeGit(toplevel=str(repo))
    fake.seed("main_checkout", answer=str(repo))
    fake.seed("tree_state", answer=GitFailure(128, stderr))

    assert died_of(capsys, lambda: verification.run(
        ["run", "true"], run_context(fake, dict(os.environ, **KNOBS)))) == (
        1, "", "orch: could not read the working tree state: %s\n" % reason)
    assert records(repo) == [record.name]
    assert file_texts(record) == before


@pytest.mark.parametrize("argv, usage", [
    ((), "usage: orch.sh verification run <command> | stop <checkout>"),
    (("run", ""), "usage: orch.sh verification run <command>"),
    (("stop",), "usage: orch.sh verification stop <checkout>"),
])
def test_a_usage_error_exits_1_with_the_usage_line(refusing_repo, capsys, argv, usage):
    assert (verify(refusing_repo, *argv), capsys.readouterr().err) == (1, "orch: %s\n" % usage)


def started(capsys, root, tmp_path, command, at=None, **knobs):
    """Starts <command> as a live run in the checkout <root> (a call that
    exits 75), under <knobs> over KNOBS, and waits for its start: its record,
    the one new in the store of the main checkout <at> (<root> when None).
    What the call printed is dropped, so a test's capsys reads only the calls
    after it."""
    main = root if at is None else at
    before, count = set(records(main)), starts(tmp_path)
    knobs.setdefault("ORCH_WAIT_BLOCK", "0.05")
    assert verify(root, "run", command, **knobs) == 75
    assert until(lambda: starts(tmp_path) == count + 1)
    capsys.readouterr()
    (name,) = set(records(main)) - before
    return verification_store(main) / name


def test_a_stale_live_run_is_stopped_inside_the_call_and_a_fresh_one_started(
        repo, tmp_path, capsys):
    trapped = "trap 'echo TERM >>\"%s\"; exit 0' TERM; %s" % (
        tmp_path / "log", endless(tmp_path))
    old = group_of(started(capsys, repo, tmp_path, trapped))
    (repo / "README.md").write_text("edited\n")

    code = verify(repo, "run", trapped, ORCH_WAIT_BLOCK="0.05")

    assert (code, gone(old), (tmp_path / "log").read_text()) == (75, True, "TERM\n")
    assert capsys.readouterr() == ("", REPLACED + STILL)
    assert until(lambda: starts(tmp_path) == 2)


def test_a_stale_live_run_ignoring_term_is_killed_inside_the_call(repo, tmp_path, capsys):
    command = "trap '' TERM; " + endless(tmp_path)
    old = group_of(started(capsys, repo, tmp_path, command))
    (repo / "new.txt").write_text("untracked\n")

    code = verify(repo, "run", command, ORCH_WAIT_BLOCK="0.05")

    assert (code, gone(old), capsys.readouterr().err) == (75, True, REPLACED + STILL)


def test_a_run_of_another_command_is_left_alone(repo, tmp_path, capsys):
    command = endless(tmp_path)
    group = group_of(started(capsys, repo, tmp_path, command))

    other = verify(repo, "run", "echo other")
    other_out = capsys.readouterr().out
    attached = verify(repo, "run", command, ORCH_WAIT_BLOCK="0.05")

    assert (other, other_out, attached, gone(group), starts(tmp_path)) == (
        0, "other\n", 75, False, 1)


def test_a_call_waiting_on_a_run_whose_runner_died_dies_saying_so(repo, capsys):
    code = verify(repo, "run", "kill -KILL 0")

    assert (code, capsys.readouterr().err, records(repo)) == (
        1, "orch: the run ended without a status - run the same command again\n", [])


def test_a_run_whose_runner_died_is_met_by_a_fresh_run(repo, tmp_path, capsys):
    command = gated(tmp_path, '[ -f "%s" ] || { : >"%s"; kill -KILL 0; }; echo done'
                    % (tmp_path / "killed", tmp_path / "killed"))
    group = group_of(started(capsys, repo, tmp_path, command))
    (tmp_path / "gate").write_text("")
    assert until(lambda: gone(group))

    code = verify(repo, "run", command)

    assert (code, capsys.readouterr().out, starts(tmp_path)) == (0, "done\n", 2)


@pytest.fixture
def side(repo, tmp_path):
    """A side checkout of <repo> at tmp_path/side, and its ticket worktree
    t5: their roots."""
    path = worktree_add(repo, (tmp_path / "side").resolve(), "-b", "side")
    ticket = worktree_add(repo, path / ".orchestrator" / "worktrees" / "t5", "-b", "t5")
    return path, ticket


@pytest.fixture
def wt(repo, tmp_path):
    """A worktree of <repo> at tmp_path/wt, on its own branch wt: its root,
    resolved as git names it."""
    return worktree_add(repo, (tmp_path / "wt").resolve(), "-b", "wt")


# A watch interval no test outlasts, so the orphan sweep or a stop, never the
# runner's own checkout watch, is what stops a run in a removed checkout.
UNWATCHED = {"ORCH_VERIFICATION_WATCH": "600"}


def side_runs(capsys, repo, side, tmp_path, **knobs):
    """Live runs, under <knobs>, in the side checkout, in its ticket worktree
    and in the main checkout <repo>: their records, in that order."""
    side_root, ticket = side
    return [started(capsys, root, tmp_path, endless(tmp_path), at=repo, **knobs)
            for root in (side_root, ticket, repo)]


def stop_outcome(repo, runs, checkout):
    """`verification stop <checkout>` in <repo> with the records <runs>
    live: its exit code, whether each run's group is gone, and the records
    left."""
    groups = [group_of(record) for record in runs]
    code = verify(repo, "stop", checkout)
    return code, [gone(group) for group in groups], records(repo)


def side_stopped(runs):
    """What stop_outcome gives when the side checkout's run and its ticket
    worktree's run of side_runs' <runs> are stopped and the main checkout's
    is left."""
    return 0, [True, True, False], [runs[2].name]


def test_stop_stops_the_live_runs_of_a_checkout_and_its_ticket_worktrees(
        repo, side, tmp_path, capsys):
    runs = side_runs(capsys, repo, side, tmp_path)
    finished = started(capsys, side[0], tmp_path, gated(tmp_path, "true", "finish"), at=repo)
    (tmp_path / "finish").write_text("")
    assert until(lambda: (finished / "status").exists())

    assert stop_outcome(repo, runs, str(side[0]) + "/") == (
        0, [True, True, False], sorted([runs[2].name, finished.name]))


def test_stop_of_a_relative_dot_stops_the_checkout_the_call_runs_in(
        repo, side, tmp_path, capsys, monkeypatch):
    runs = side_runs(capsys, repo, side, tmp_path)
    monkeypatch.chdir(side[0])

    assert stop_outcome(repo, runs, ".") == side_stopped(runs)


def test_stop_of_a_folder_inside_a_checkout_stops_that_checkout(repo, side, tmp_path, capsys):
    runs = side_runs(capsys, repo, side, tmp_path)
    folder = side[0] / "docs"
    folder.mkdir()

    assert stop_outcome(repo, runs, str(folder)) == side_stopped(runs)


def test_stop_through_a_symlinked_directory_stops_the_checkout_it_leads_to(
        repo, side, tmp_path, capsys):
    runs = side_runs(capsys, repo, side, tmp_path)
    link = tmp_path / "link"
    link.symlink_to(side[0])

    assert stop_outcome(repo, runs, str(link)) == side_stopped(runs)


def test_stop_of_a_path_with_a_doubled_trailing_slash_stops_that_checkout(
        repo, side, tmp_path, capsys):
    runs = side_runs(capsys, repo, side, tmp_path)

    assert stop_outcome(repo, runs, str(side[0]) + "//") == side_stopped(runs)


def test_stop_of_a_removed_checkout_stops_the_runs_recorded_for_it(repo, side, tmp_path, capsys):
    runs = side_runs(capsys, repo, side, tmp_path, **UNWATCHED)
    shutil.rmtree(str(side[0]))

    assert stop_outcome(repo, runs, str(side[0])) == side_stopped(runs)


def test_stop_of_a_relative_path_in_a_removed_working_directory_dies_stopping_nothing(
        repo, side, tmp_path, capsys, monkeypatch):
    runs = side_runs(capsys, repo, side, tmp_path)
    removed = tmp_path / "removed"
    removed.mkdir()
    monkeypatch.chdir(removed)
    removed.rmdir()

    outcome = stop_outcome(repo, runs, ".")

    assert (outcome, capsys.readouterr().err) == (
        (1, [False, False, False], sorted(record.name for record in runs)),
        "orch: cannot make . an absolute path: the working directory cannot be read"
        " (No such file or directory) - usage: orch.sh verification stop <checkout>\n")


def test_stop_from_another_directory_stops_the_handed_checkout_s_live_run(
        repo, tmp_path, capsys, elsewhere):
    # The process's repository has a store of its own, holding no run.
    group = group_of(started(capsys, repo, tmp_path, endless(tmp_path)))
    env = dict(os.environ, **KNOBS)

    assert verification.run(["stop", str(repo)], run_context(Git(), env, str(repo))) == 0
    assert (gone(group), records(repo)) == (True, [])


def test_stop_with_no_live_run_is_a_no_op(refusing_repo, capsys):
    assert (verify(refusing_repo, "stop", str(refusing_repo)), records(refusing_repo)) == (0, [])


def signalling_nothing_to(monkeypatch, group):
    """os.killpg signals nothing to <group>, which so survives every KILL,
    and every other group as it does."""
    real = os.killpg

    def killpg(target, sig):
        if target != group:
            real(target, sig)

    monkeypatch.setattr(os, "killpg", killpg)


def test_stop_exits_1_after_the_other_runs_when_a_group_survives_the_kill(
        repo, side, tmp_path, capsys, monkeypatch):
    side_root, ticket = side
    survivor = started(capsys, side_root, tmp_path, endless(tmp_path), at=repo)
    stopped = started(capsys, ticket, tmp_path, endless(tmp_path), at=repo)
    group, stopped_group = group_of(survivor), group_of(stopped)
    signalling_nothing_to(monkeypatch, group)

    code = verify(repo, "stop", str(side_root), ORCH_VERIFICATION_GRACE="0.1")

    assert (code, capsys.readouterr().err) == (
        1, "orch: the run in %s (process group %d) could not be stopped - stop it by hand\n"
        % (side_root, group))
    assert (records(repo), gone(stopped_group)) == ([survivor.name], True)
    assert [mark for mark in ("termed", "killed", "waiting") if (survivor / mark).exists()] == []


def before_first_call(monkeypatch, name, event):
    """The verbs' method <name> runs <event> just before its first call goes
    on, and is itself on every later one."""
    real = getattr(verification.Verification, name)
    calls = []

    def wrapped(self, *args):
        calls.append(name)
        if len(calls) == 1:
            event()
        return real(self, *args)

    monkeypatch.setattr(verification.Verification, name, wrapped)


@pytest.mark.parametrize("step", ["wait_for_pids", "stoppable"])
def test_a_run_finishing_while_stop_is_under_way_keeps_its_record_for_the_next_call(
        repo, tmp_path, capsys, monkeypatch, step):
    command = gated(tmp_path, "echo done; exit 3")
    record = started(capsys, repo, tmp_path, command)

    def finish():
        (tmp_path / "gate").write_text("")
        assert until(lambda: (record / "status").exists())

    before_first_call(monkeypatch, step, finish)

    stopped = verify(repo, "stop", str(repo))

    assert (stopped, capsys.readouterr().err, records(repo)) == (0, "", [record.name])
    assert (verify(repo, "run", command), capsys.readouterr().out, starts(tmp_path)) == (
        3, "done\n", 1)
    assert records(repo) == []


@pytest.mark.parametrize("pid", ["99999999 x\n", None], ids=["dead-runner", "no-pid-yet"])
def test_stop_removes_a_record_it_did_not_signal_that_holds_no_status(repo, capsys, pid):
    bash_record(repo, "true", pid=pid)

    code = verify(repo, "stop", str(repo), ORCH_WAIT_BLOCK="0.05")

    assert (code, capsys.readouterr().err, records(repo)) == (0, "", [])


def test_a_stale_live_run_whose_group_survives_the_kill_is_refused(
        repo, tmp_path, capsys, monkeypatch):
    command = endless(tmp_path)
    record = started(capsys, repo, tmp_path, command)
    group = group_of(record)
    signalling_nothing_to(monkeypatch, group)
    (repo / "README.md").write_text("edited\n")

    code = verify(repo, "run", command, ORCH_VERIFICATION_GRACE="0.1")

    assert (code, capsys.readouterr().err) == (
        1, "orch: the stale run of this command (process group %d) could not be stopped"
           " - stop it by hand\n" % group)
    assert (records(repo), starts(tmp_path)) == ([record.name], 1)

def test_the_orphan_sweep_stops_a_live_run_in_a_removed_checkout_and_drops_its_record(
        repo, wt, tmp_path, capsys):
    group = group_of(started(capsys, wt, tmp_path, endless(tmp_path), at=repo, **UNWATCHED))
    git(repo, "worktree", "remove", "--force", str(wt))

    code = verify(repo, "run", "true")

    assert (code, gone(group), records(repo)) == (0, True, [])


def test_the_orphan_sweep_drops_a_record_whose_group_survives_the_kill_warning_of_it(
        repo, wt, tmp_path, capsys, monkeypatch):
    group = group_of(started(capsys, wt, tmp_path, endless(tmp_path), at=repo, **UNWATCHED))
    git(repo, "worktree", "remove", "--force", str(wt))
    signalling_nothing_to(monkeypatch, group)

    code = verify(repo, "run", "true", ORCH_VERIFICATION_GRACE="0.1")

    assert (code, capsys.readouterr().err, records(repo)) == (
        0, "orch: the run in %s (process group %d) could not be stopped - its record is"
           " dropped, stop it by hand\n" % (wt, group), [])


def test_a_checkout_made_again_at_its_path_is_never_handed_the_old_result(
        repo, wt, tmp_path, capsys):
    command = gated(tmp_path, "echo done $(cat %s)" % (tmp_path / "round"))
    (tmp_path / "round").write_text("old\n")
    record = started(capsys, wt, tmp_path, command, at=repo)
    (tmp_path / "gate").write_text("")
    assert until(lambda: (record / "status").exists())
    git(repo, "worktree", "remove", "--force", str(wt))
    git(repo, "worktree", "add", "-q", str(wt), "wt")
    (tmp_path / "round").write_text("new\n")

    code = verify(wt, "run", command)

    assert (code, capsys.readouterr().out, starts(tmp_path)) == (0, "done new\n", 2)


def bash_record(root, command, main=None, **files):
    """A record of <command> in the checkout <root>, in the store of the main
    checkout <main> (<root> when None), as a call names and writes it: its
    root, its checkout's identity token (made when the checkout has none),
    the checkout's state now, and <files>, each file name
    mapped to its text, or to None for a file left out. Its directory."""
    token_file = verification_store(root) / "id"
    if not token_file.exists():
        write(token_file.parent, token_file.name, raw="a-bash-token\n")
    token = token_file.read_text().strip()
    key = subprocess.run(
        ["git", "hash-object", "--stdin"], cwd=str(root), check=True, stdout=subprocess.PIPE,
        input=("root %s\nid %s\ncommand %s\n" % (root, token, command)).encode(),
    ).stdout.decode().strip()
    record = verification_store(root if main is None else main) / key
    record.mkdir(parents=True)
    texts = {"root": "%s\n" % root, "id": token + "\n",
             "state": Git(cwd=str(root)).tree_state() + "\n"}
    texts.update(files)
    for name, text in texts.items():
        if text is not None:
            (record / name).write_text(text)
    return record


def backdated(path):
    """<path>, its mtime set two minutes back."""
    then = time.time() - 120
    os.utime(str(path), (then, then))
    return path


def test_the_orphan_sweep_removes_old_leftovers_of_calls_that_died_partway(repo, capsys):
    old_tmp = verification_store(repo) / ".old-tmp"
    old_tmp.mkdir(parents=True)
    (old_tmp / "root").write_text("%s\n" % repo)
    backdated(old_tmp)
    fresh_tmp = verification_store(repo) / ".fresh-tmp"
    fresh_tmp.mkdir()
    old_pidless = backdated(bash_record(repo, "old"))
    fresh_pidless = bash_record(repo, "fresh")
    old_finished = backdated(bash_record(repo, "finished", out="", err="", status="0\n"))

    code = verify(repo, "run", "true")

    assert (code, old_tmp.exists(), fresh_tmp.exists()) == (0, False, True)
    assert records(repo) == sorted([fresh_pidless.name, old_finished.name])
    assert old_pidless.name not in records(repo)


def test_a_failed_runner_start_removes_its_record_and_dies_naming_the_failure(
        repo, capsys, monkeypatch):
    def refused(*args, **kwargs):
        raise OSError("no room for a process")

    monkeypatch.setattr(verification, "Popen", refused)

    code = verify(repo, "run", "true")

    assert (code, capsys.readouterr().err, records(repo)) == (
        1, "orch: could not start the run in %s: no room for a process\n" % repo, [])
    assert [path.name for path in verification_store(repo).iterdir() if path.is_dir()] == []


def test_a_matching_record_with_no_pid_is_a_run_starting_and_is_waited_on(
        repo, tmp_path, capsys):
    command = endless(tmp_path)
    record = bash_record(repo, command)

    code = verify(repo, "run", command, ORCH_WAIT_BLOCK="0.05")

    assert (code, starts(tmp_path), records(repo)) == (75, 0, [record.name])


def test_a_call_losing_the_rename_attaches_to_the_winner(repo, tmp_path, capsys, monkeypatch):
    real = os.rename

    def planted_first(source, target):
        winner = os.path.join(os.path.dirname(target), ".winner")
        shutil.copytree(source, winner)
        for name, text in (("out", "winner\n"), ("err", ""), ("status", "0\n")):
            with open(os.path.join(winner, name), "w") as f:
                f.write(text)
        real(winner, target)
        real(source, target)

    monkeypatch.setattr(os, "rename", planted_first)

    code = verify(repo, "run", endless(tmp_path))

    assert (code, capsys.readouterr().out, starts(tmp_path), verification.RUNNERS) == (
        0, "winner\n", 0, [])
    assert [path.name for path in verification_store(repo).iterdir() if path.is_dir()] == []


def proc_record(pid):
    """The liveness record of <pid> as orch/liveness.py's record_of builds
    it and record_write writes it: the pid and field 22 of its /proc stat."""
    with open("/proc/%d/stat" % pid) as f:
        start = f.read().rsplit(") ", 1)[1].split()[19]
    return "%d %s\n" % (pid, start)


# Starts `bash -c <argv[1]>` as its own session's leader, prints its pid and
# exits, so the group is never this process's child: like a bash runner's, its
# ended members are reaped by init, never left as zombies here.
LAUNCHER = """
import subprocess, sys
leader = subprocess.Popen(["bash", "-c", sys.argv[1]], start_new_session=True,
                          stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL)
print(leader.pid)
"""


@pytest.fixture
def planted():
    """Starts process groups a bash runner could have left: each one's
    leader's pid. Each is killed when the test ends."""
    groups = []

    def plant(command):
        pid = int(subprocess.run(
            [sys.executable, "-c", LAUNCHER, command], check=True, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
        ).stdout)
        groups.append(pid)
        return pid

    yield plant
    kill_recorded(*groups, group=True)


def pid_written_late(record, pid):
    """Writes <pid> as the pid of <record> 0.2 s on, as a call starting the
    record's runner does once Popen returns, unless by then the record has
    gone or holds another state than its planted stale one: the timer."""
    def write_pid():
        try:
            if (record / "state").read_text() != "stale\n":
                return
            (record / ".pid").write_text(pid)
            os.rename(str(record / ".pid"), str(record / "pid"))
        except OSError:
            pass

    timer = threading.Timer(0.2, write_pid)
    timer.start()
    return timer


@pytest.mark.skipif(not os.path.isdir("/proc/self"), reason="the pid is a /proc start time")
@pytest.mark.parametrize("verb, replaced, exit_code, err", [
    ("run", None, 0, REPLACED),
    ("stop", None, 0, ""),
    ("run", "\n", 1, REPLACED_TWICE),
])
def test_a_stale_record_still_starting_has_its_runner_stopped_once_its_pid_is_there(
        repo, capsys, planted, verb, replaced, exit_code, err):
    leader = planted("exec sleep 30")
    record = bash_record(repo, "true", state="stale\n", replaced=replaced)
    timer = pid_written_late(record, proc_record(leader))

    code = verify(repo, verb, "true" if verb == "run" else str(repo))
    timer.join()

    assert (code, gone(leader), records(repo), capsys.readouterr()) == (
        exit_code, True, [], ("", err))


@pytest.mark.parametrize("replaced", [None, "\n"])
def test_a_stale_record_still_starting_whose_pid_never_comes_exits_75_and_is_left(
        repo, capsys, replaced):
    record = bash_record(repo, "true", state="stale\n", replaced=replaced)

    code = verify(repo, "run", "true", ORCH_WAIT_BLOCK="0.05")

    assert (code, capsys.readouterr(), records(repo)) == (75, ("", STILL), [record.name])


def test_a_runner_whose_pid_cannot_be_recorded_is_stopped_and_its_record_removed(
        repo, tmp_path, capsys, monkeypatch):
    # A proc directory holding this process alone: no runner's start time
    # can be read from it.
    (tmp_path / "proc" / str(os.getpid())).mkdir(parents=True)
    runners = []
    real = verification.Popen

    def recorded(*args, **kwargs):
        runner = real(*args, **kwargs)
        runners.append(runner.pid)
        return runner

    monkeypatch.setattr(verification, "Popen", recorded)

    code = verify(repo, "run", endless(tmp_path), ORCH_PROC_DIR=str(tmp_path / "proc"))

    assert (code, capsys.readouterr().err, records(repo)) == (
        1, "orch: could not start the run in %s: its runner's pid could not be recorded\n"
        % repo, [])
    assert until(lambda: gone(runners[0]))


def test_a_run_from_another_directory_is_handed_the_checkout_s_finished_result(
        repo, capsys, elsewhere):
    # The process's repository has a store and a tree of its own, so a read
    # there would find no record and run the command afresh.
    command = "cat README.md"
    bash_record(repo, command, pid="99999999 x\n", out="recorded\n", err="", status="0\n")
    env = dict(os.environ, **KNOBS)

    assert verification.run(["run", command], run_context(Git(), env, str(repo))) == 0
    assert capsys.readouterr() == ("recorded\n", "")


def test_a_stale_finished_result_is_discarded_and_the_run_made_again(repo, tmp_path, capsys):
    command = 'echo start >>"%s"; echo done $(cat README.md)' % (tmp_path / "starts")
    bash_record(repo, command, pid="99999999 x\n", out="bash out\n", err="", status="0\n")
    (repo / "README.md").write_text("edited\n")

    code = verify(repo, "run", command)

    assert (code, capsys.readouterr(), starts(tmp_path), records(repo)) == (
        0, ("done edited\n", DISCARDED), 1, [])


def test_a_record_removed_once_its_status_is_there_never_keeps_its_runner(
        repo, tmp_path, capsys):
    record = started(capsys, repo, tmp_path, gated(tmp_path, "true"))
    group = group_of(record)
    (tmp_path / "gate").write_text("")
    assert until(lambda: (record / "status").exists(), bound=5)
    shutil.rmtree(str(record))

    assert until(lambda: gone(group), bound=2)


def test_a_record_removed_under_a_command_ignoring_term_is_killed_at_the_ceiling(
        repo, tmp_path, capsys):
    git(repo, "config", "orchestrator.verification.timeout", "0.5")
    record = started(capsys, repo, tmp_path, "trap '' TERM; " + endless(tmp_path),
                     ORCH_VERIFICATION_GRACE="0.1")
    group = group_of(record)
    shutil.rmtree(str(record))

    assert until(lambda: gone(group), bound=0.5 + 0.1 + 1)
    assert record.exists() is False


# A watch interval short enough for a runner to look at its checkout many times
# inside a test.
FAST_WATCH = "0.05"


def trapping(tmp_path):
    """A command line that logs one start, and, on TERM, writes TERM to
    tmp_path/termed and keeps running: only a KILL ends it."""
    return "trap 'echo TERM >\"%s\"' TERM; %s" % (tmp_path / "termed", endless(tmp_path))


# How a runner its checkout watch stopped is seen: TERM first, the group still
# there just after it, then the group gone and the record removed after the
# grace.
WATCH_STOPPED = (True, True, True, False)


def watch_stop(tmp_path, record, group):
    """How the runner of <record>, its group <group>, ended: whether TERM
    came, the group was there just after it, the group went, and the record
    is still there."""
    termed = until(lambda: (tmp_path / "termed").exists())
    there = not gone(group)
    return (termed, there, until(lambda: gone(group)), record.exists())


def test_a_runner_whose_checkout_root_is_removed_stops_its_command_and_its_record(
        repo, wt, tmp_path, capsys):
    record = started(capsys, wt, tmp_path, trapping(tmp_path), at=repo,
                     ORCH_VERIFICATION_WATCH=FAST_WATCH)
    group = group_of(record)

    shutil.rmtree(str(wt))

    assert watch_stop(tmp_path, record, group) == WATCH_STOPPED


def test_a_runner_whose_identity_token_is_rewritten_stops_and_its_waiting_call_dies(
        repo, tmp_path, capsys):
    knobs = {"ORCH_WAIT_BLOCK": "30", "ORCH_VERIFICATION_WATCH": FAST_WATCH}
    waited = []
    waiting = threading.Thread(
        target=lambda: waited.append(verify(repo, "run", trapping(tmp_path), **knobs)))
    waiting.start()
    assert until(lambda: starts(tmp_path) == 1 and (the_record(repo) / "pid").exists())
    record = the_record(repo)
    group = group_of(record)

    (verification_store(repo) / "id").write_text("another-token\n")

    assert watch_stop(tmp_path, record, group) == WATCH_STOPPED
    waiting.join(timeout=5)
    assert (waited, capsys.readouterr().err) == (
        [1], "orch: the run ended without a status - run the same command again\n")


def identity(root):
    """The identity token of the checkout at <root>, as a run asks for it."""
    return verification.Verification(Git(cwd=str(root)), {}, str(root)).identity()


def verification_entries(root):
    """The names in the checkout <root>'s verification directory."""
    return sorted(path.name for path in verification_store(root).iterdir())


def test_a_call_losing_the_race_to_make_the_token_takes_the_rival_s(
        repo, monkeypatch):
    token_file = verification_store(repo) / "id"
    read_text = verification.read_text
    reads = []

    def no_token_then_a_rival_planted(path):
        reads.append(path)
        if len(reads) > 1:
            return read_text(path)
        write(token_file.parent, token_file.name, raw="rival-token\n")
        return None

    monkeypatch.setattr(verification, "read_text", no_token_then_a_rival_planted)

    assert (identity(repo), token_file.read_text(), verification_entries(repo)) == (
        "rival-token", "rival-token\n", ["id"])


def identity_failure(root):
    """The stderr of an identity method that could not record <root>'s
    token."""
    return "orch: could not record this checkout's identity in %s/.orchestrator\n" % root


def test_a_link_failing_other_than_on_a_taken_path_dies_leaving_no_token(
        repo, monkeypatch, capsys):
    def refused(source, target):
        raise PermissionError("refused")

    monkeypatch.setattr(os, "link", refused)

    with pytest.raises(SystemExit):
        identity(repo)
    assert (capsys.readouterr().err, verification_entries(repo)) == (identity_failure(repo), [])


def test_an_empty_token_file_dies_and_is_left_as_it_was(repo, capsys):
    write(verification_store(repo), "id", raw="")

    with pytest.raises(SystemExit):
        identity(repo)
    assert (capsys.readouterr().err, verification_entries(repo),
            (verification_store(repo) / "id").read_text()) == (identity_failure(repo), ["id"], "")


def test_a_record_removed_mid_run_never_reads_as_a_changed_token(repo, tmp_path, capsys):
    record = started(capsys, repo, tmp_path, gated(tmp_path, ': >"%s"; sleep 0.3; : >"%s"'
                                                   % (tmp_path / "gated", tmp_path / "ended")),
                     ORCH_VERIFICATION_WATCH=FAST_WATCH)
    group = group_of(record)
    shutil.rmtree(str(record))

    (tmp_path / "gate").write_text("")

    assert until(lambda: gone(group))
    assert ((tmp_path / "ended").exists(), record.exists(), records(repo)) == (True, False, [])


def test_a_runner_whose_checkout_is_gone_before_its_command_starts_removes_its_record(
        tmp_path):
    record = tmp_path / "store" / "record"
    record.mkdir(parents=True)
    for name, text in (("root", tmp_path / "gone"), ("id", "token"), ("state", "state")):
        (record / name).write_text("%s\n" % text)

    runner = subprocess.run(
        [sys.executable, "-c", verification.RUNNER_BOOTSTRAP, verification.package_dir(),
         str(record), "true", "10", "0.1", FAST_WATCH],
        stdin=subprocess.DEVNULL,
        timeout=10)

    assert (runner.returncode, record.exists()) == (1, False)


# --- a run's own writes, and replacements in a row (#5884) --------------------


# A command tail writing bytes no other run writes.
FRESH_BYTES = "date +%s%N"


@pytest.mark.parametrize("written", ["report.xml", "README.md"])
def test_a_finished_run_whose_command_wrote_into_its_checkout_is_delivered_once(
        repo, tmp_path, capsys, written):
    command = gated(tmp_path, '%s >"%s"; echo done' % (FRESH_BYTES, repo / written))
    record = started(capsys, repo, tmp_path, command)
    (tmp_path / "gate").write_text("")
    assert until(lambda: (record / "status").exists())

    code = verify(repo, "run", command)

    assert (code, capsys.readouterr(), starts(tmp_path), records(repo)) == (
        0, ("done\n", ""), 1, [])


# The bytes of an index file git cannot read, which fail its diff under root
# too.
GARBAGE_INDEX = "garbage"


def test_the_end_state_of_a_tree_git_cannot_read_is_not_written(repo, capsys):
    record = bash_record(repo, "true")
    write(repo, ".git/index", raw=GARBAGE_INDEX)

    verification.write_end_state(verification.RunRecord(str(record)), str(repo))

    assert (record / "state-end").exists() is False
    assert capsys.readouterr() == ("", "")


def test_the_end_state_of_a_removed_checkout_is_not_written(repo, tmp_path, capsys):
    removed = worktree_add(repo, tmp_path / "side", "-b", "side")
    record = bash_record(removed, "true", main=repo)
    shutil.rmtree(removed)

    verification.write_end_state(verification.RunRecord(str(record)), str(removed))

    assert (record / "state-end").exists() is False
    assert capsys.readouterr() == ("", "")


def test_a_run_whose_command_left_the_tree_unreadable_is_delivered_with_its_status(
        repo, capsys):
    code = verify(repo, "run", "printf %s >.git/index; echo done; exit 3" % GARBAGE_INDEX)

    assert (code, capsys.readouterr()) == (3, ("done\n", ""))


def test_a_run_stopped_at_its_ceiling_after_writing_into_its_checkout_is_failed_once(
        repo, tmp_path, capsys):
    git(repo, "config", "orchestrator.verification.timeout", "0.3")
    command = ('echo start >>"%s"; %s >report.xml; echo partial;'
               ' while :; do { sleep 600; } 2>/dev/null; done') % (
                   tmp_path / "starts", FRESH_BYTES)
    record = started(capsys, repo, tmp_path, command)
    assert until(lambda: (record / "status").exists())

    code = verify(repo, "run", command)

    assert (code, capsys.readouterr(), starts(tmp_path)) == (
        1, ("partial\n", "orch: the run was still going after the ceiling of 0.3s"
                         " (orchestrator.verification.timeout) and was stopped\n"), 1)


def writing(tmp_path, repo):
    """A command line that writes bytes no other run writes into <repo>'s
    report.xml, then logs one start and never ends by itself: each run
    changes the tree under the one before it."""
    return '%s >"%s"; %s' % (FRESH_BYTES, repo / "report.xml", endless(tmp_path))


def test_a_live_run_on_a_changed_tree_is_replaced_once_saying_so(repo, tmp_path, capsys):
    command = writing(tmp_path, repo)
    old = group_of(started(capsys, repo, tmp_path, command))

    code = verify(repo, "run", command, ORCH_WAIT_BLOCK="0.05")

    assert (code, capsys.readouterr(), gone(old)) == (75, ("", REPLACED + STILL), True)
    assert until(lambda: starts(tmp_path) == 2)


def test_a_tree_changed_under_a_replacement_stops_it_and_dies(repo, tmp_path, capsys):
    command = writing(tmp_path, repo)
    replacement = group_of(replaced_by_its_own_write(repo, tmp_path, capsys, command))

    code = verify(repo, "run", command, ORCH_WAIT_BLOCK="0.05")

    assert (code, capsys.readouterr(), gone(replacement), records(repo)) == (
        1, ("", REPLACED_TWICE), True, [])
    assert starts(tmp_path) == 2


def replaced_by_an_edit(repo, tmp_path, capsys, command):
    """Starts <command> as a live run, edits README.md and runs the same line
    again, replacing it: the replacement's record, once it has started."""
    started(capsys, repo, tmp_path, command)
    (repo / "README.md").write_text("edited\n")
    return rerun_as_replacement(repo, tmp_path, capsys, command)


def replaced_by_its_own_write(repo, tmp_path, capsys, command):
    """Starts <command> as a live run and runs the same line again, replacing
    it because its own write changed the tree: the replacement's record, once
    it has started. <command> writes into the tree, as a line
    writing(tmp_path, repo) built does."""
    started(capsys, repo, tmp_path, command)
    return rerun_as_replacement(repo, tmp_path, capsys, command)


def rerun_as_replacement(repo, tmp_path, capsys, command):
    """Runs <command> again over its live run, on a tree changed since that
    run began, and checks it was replaced and still runs: the replacement's
    record, once it has started. The live run's start must be the only one
    logged in tmp_path/starts, because the replacement's start is waited for
    as the second."""
    replaced = run_until_started(repo, tmp_path, capsys, command, 2)
    assert replaced == (75, REPLACED + STILL)
    return the_record(repo)


def edited_and_run_again(repo, capsys, command):
    """Edits README.md and runs <command> again: the call's exit code and
    stderr."""
    (repo / "README.md").write_text("edited again\n")
    return verify(repo, "run", command, ORCH_WAIT_BLOCK="0.05"), capsys.readouterr().err


def run_until_started(repo, tmp_path, capsys, command, count):
    """Runs <command> and waits until tmp_path/starts holds <count> starts:
    the call's exit code and stderr."""
    code = verify(repo, "run", command, ORCH_WAIT_BLOCK="0.05")
    assert until(lambda: starts(tmp_path) == count)
    return code, capsys.readouterr().err


def test_after_a_death_the_same_line_starts_a_fresh_unmarked_run(repo, tmp_path, capsys):
    command = writing(tmp_path, repo)
    replaced_by_its_own_write(repo, tmp_path, capsys, command)
    assert verify(repo, "run", command, ORCH_WAIT_BLOCK="0.05") == 1
    capsys.readouterr()

    fresh = run_until_started(repo, tmp_path, capsys, command, 3)
    replaced = verify(repo, "run", command, ORCH_WAIT_BLOCK="0.05")

    assert (fresh, replaced, capsys.readouterr().err) == ((75, STILL), 75, REPLACED + STILL)


def test_a_delivered_replacement_ends_the_row(repo, tmp_path, capsys):
    command = gated(tmp_path)
    replaced_by_an_edit(repo, tmp_path, capsys, command)
    (tmp_path / "gate").write_text("")
    assert (verify(repo, "run", command), capsys.readouterr()) == (0, ("done\n", ""))
    (tmp_path / "gate").unlink()
    started(capsys, repo, tmp_path, command)

    assert edited_and_run_again(repo, capsys, command) == (75, REPLACED + STILL)


def test_a_stopped_replacement_ends_the_row(repo, tmp_path, capsys):
    command = endless(tmp_path)
    replaced_by_an_edit(repo, tmp_path, capsys, command)
    assert verify(repo, "stop", str(repo)) == 0
    started(capsys, repo, tmp_path, command)

    assert edited_and_run_again(repo, capsys, command) == (75, REPLACED + STILL)


def test_a_discarded_finished_replacement_says_so_and_ends_the_row(repo, tmp_path, capsys):
    command = gated(tmp_path)
    record = replaced_by_an_edit(repo, tmp_path, capsys, command)
    (tmp_path / "gate").write_text("")
    assert until(lambda: (record / "status").exists())
    (tmp_path / "gate").unlink()
    (repo / "README.md").write_text("edited once more\n")

    discarded = run_until_started(repo, tmp_path, capsys, command, 3)

    assert discarded == (75, DISCARDED + STILL)
    assert edited_and_run_again(repo, capsys, command) == (75, REPLACED + STILL)


def test_a_replacement_whose_group_survives_the_kill_keeps_its_record_and_dies_as_unstoppable_not_replaced_twice(
        repo, tmp_path, capsys, monkeypatch):
    command = endless(tmp_path)
    record = replaced_by_an_edit(repo, tmp_path, capsys, command)
    group = group_of(record)
    signalling_nothing_to(monkeypatch, group)
    (repo / "README.md").write_text("edited again\n")

    code = verify(repo, "run", command, ORCH_VERIFICATION_GRACE="0.1")

    assert (code, capsys.readouterr().err, records(repo)) == (
        1, "orch: the stale run of this command (process group %d) could not be stopped"
           " - stop it by hand\n" % group, [record.name])


def test_a_termed_bash_runner_record_on_a_stale_tree_is_a_first_replacement(
        repo, tmp_path, capsys, planted):
    # The leader ends at once, leaving its sleep in the group it led.
    leader = planted("sleep 30 & exit 0")
    command = endless(tmp_path)
    bash_record(repo, command, state="stale\n", pid="%d x\n" % leader, termed="\n")

    replaced = run_until_started(repo, tmp_path, capsys, command, 1)

    assert (replaced, gone(leader)) == ((75, REPLACED + STILL), True)
    assert edited_and_run_again(repo, capsys, command) == (1, REPLACED_TWICE)


def test_a_stale_record_whose_runner_died_is_removed_silently_and_a_fresh_unmarked_run_started(
        repo, tmp_path, capsys):
    command = endless(tmp_path)
    bash_record(repo, command, state="stale\n", pid="99999999 x\n", replaced="\n")

    fresh = run_until_started(repo, tmp_path, capsys, command, 1)

    assert fresh == (75, STILL)
    assert edited_and_run_again(repo, capsys, command) == (75, REPLACED + STILL)
