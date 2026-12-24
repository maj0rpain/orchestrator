"""The history file, one line per ended session, by whole `orch.sh autopilot
run` and `orch.sh autopilot tick` calls: test_autopilot_run.py's Wrapper, whose
fake starter ends each session through a Standing transition as a real one
does, and test_autopilot_tick.py's Ticker, whose stale cleanup writes the line
of a session whose wrapper died. Each case asserts the file's text, and what a
line that cannot be written leaves unchanged. The lock's cases hold the real
lock from the test; the run's or tick's sleep is the test's own, so none
waits."""
from __future__ import annotations

import fcntl
import json
import os

import pytest

from conftest import API_LIMIT, fake, iso, orch_autopilot
from orch.autopilot import AUTOPILOT_BACKSTOP_PREFIX
from orch.common import dir_stamp
from orch.flow_state import flow_state_file
from orch.gh_fake import FakeGh
from orch.repo import RepoPin
from orch.standing import (Chain, standing_ask, standing_finish, standing_pause, standing_stop,
                           standing_sync_dropped, standing_sync_finish)
from test_autopilot_run import LAUNCHER, NOW, R2, hit, ndjson_with, w  # noqa: F401 - w is a fixture
from test_autopilot_tick import NOW as TICK_NOW, t  # noqa: F401 - t is a fixture


def line(result, issue=7, title="Watch it all", phase="spec", start=NOW, end=NOW):
    """The history file's line of a session, with its newline."""
    return json.dumps({"issue": issue, "title": title, "phase": phase, "start": iso(start),
                       "end": iso(end), "result": result}) + "\n"


def history(at):
    """The text of the history file under the Wrapper or Ticker <at>; None
    when there is none."""
    try:
        with open(at.path("history.jsonl")) as f:
            return f.read()
    except FileNotFoundError:
        return None


def ends_by(w, transition):
    """The Wrapper's session ends through <transition>, given issue #7's
    Chain."""
    w.starter.effect = lambda env: transition(Chain(fake(w.seed), "7"))


# --- a session's result ---------------------------------------------------------


def test_a_session_that_finished_its_phase_adds_one_line_with_its_title_and_times(w):
    w.seed.title(7, "Watch it all")
    times = iter([NOW])
    w.clock = lambda: next(times, NOW + 300)
    ends_by(w, lambda chain: standing_finish(chain.gh, "7", "implement", "",
                                             flow_state_file(w.side)))

    assert w.run() == 0
    assert history(w) == line("finished", start=NOW, end=NOW + 300)


def finished_into(phase):
    """The transition finishing the session's phase, moving the flow to
    <phase>."""
    return lambda w, chain: standing_finish(chain.gh, "7", phase, "", flow_state_file(w.side))


def asked(w, chain):
    standing_ask(chain, "spec", "Which one?\n", "maj0rpain")


def next_session_asked(w, chain):
    """The phase is finished, and the next phase's session has already
    asked the human."""
    finished_into("implement")(w, chain)
    w.seed.labels(7, "orch:implement", "needs-human")


@pytest.mark.parametrize("phase,transition,result", [
    ("spec", finished_into("implement"), "finished"),
    ("review", finished_into("done"), "finished"),
    ("spec", next_session_asked, "finished"),
    ("spec", lambda w, chain: standing_pause(chain.gh, "7", ""), "continues"),
    ("spec", asked, "asked"),
    ("spec", lambda w, chain: (chain.gh.issue_relabel(7, remove=["orch:spec"]), chain.release()),
     "unknown"),
], ids=["next-phase", "done", "next-session-asked", "paused", "asked", "phase-label-gone"])
def test_a_phase_session_that_released_its_claim_has_its_result_from_the_issue_s_labels(
        w, phase, transition, result):
    w.state(phase=phase, iteration=1)
    w.seed.labels(7, "ready-for-agent", "orch:" + phase, "orch:running")
    ends_by(w, lambda chain: transition(w, chain))

    assert w.run() == 0
    assert history(w) == line(result, title="", phase=phase)


@pytest.mark.parametrize("transition,result", [
    (standing_sync_finish, "finished"),
    (lambda chain: chain.release(), "continues"),
    (lambda chain: standing_sync_dropped(chain, "- an intent", True), "asked"),
    (lambda chain: standing_stop(chain, "failure", "sync", "no merge"), "failed"),
], ids=["sync-finish", "released-alone", "sync-dropped", "sync-fail"])
def test_a_sync_session_that_released_its_claim_has_its_result_from_the_issue_s_labels(
        w, transition, result):
    w.state(phase="done")
    w.seed.labels(7, "orch:done", "orch:sync", "orch:running")
    ends_by(w, transition)

    assert w.run() == 0
    assert history(w) == line(result, title="", phase="sync")


@pytest.fixture(params=["spec", "sync"])
def held(request, w):
    """The Wrapper whose session, a spec phase's and then a sync's, keeps
    its claim; its phase word is <word>."""
    w.word = request.param
    if w.word == "sync":
        w.state(phase="done")
        w.seed.labels(7, "orch:done", "orch:sync", "orch:running")
    w.starter.exit = 3
    return w


def usage_limited(w):
    w.starter.out = ndjson_with("Claude AI usage limit reached|%d" % R2)


def github_limited(w):
    w.starter.effect = hit(w, iso(NOW + 1800) + "\n")


@pytest.mark.parametrize("ending,result", [
    (lambda w: None, "failed"), (usage_limited, "limited"), (github_limited, "limited"),
], ids=["failure", "usage-limit", "github-limit"])
def test_a_session_that_kept_its_claim_failed_or_stopped_at_a_limit(held, ending, result):
    ending(held)

    assert held.run() == 0
    assert history(held) == line(result, title="", phase=held.word)


class ResultReadsGh(FakeGh):
    """The gh fake, counting its reads of an issue's state and labels, the
    read a released session's result is found by."""

    result_reads = 0

    def issue_state_labels(self, n):
        self.result_reads += 1
        return super().issue_state_labels(n)


@pytest.mark.parametrize("release,reads", [([7], 1), ([], 0)], ids=["released", "held"])
def test_a_session_s_result_takes_at_most_one_github_read(w, release, reads):
    w.starter.release = release
    gh = ResultReadsGh(w.seed.store, w.env, pin=RepoPin(w.env, w.git), sleep=lambda _: None)

    assert orch_autopilot(w.seed, w.git, w.env, "run", "7", gh=gh, clock=w.clock,
                          starter=w.starter) == 0
    assert gh.result_reads == reads


def test_a_failed_read_behind_the_result_gives_an_unknown_one_noted_in_the_log(w, capsys):
    w.seed.fail("adapter_issue_state_labels", "HTTP 502")
    w.starter.release = [7]

    assert w.run() == 0
    assert history(w) == line("unknown", title="")
    note = ("autopilot run: could not read issue #7: HTTP 502 - the session's result in the"
            " history file is unknown")
    assert capsys.readouterr().err == "orch: " + note + "\n"
    assert note + "\n" in w.log()


def test_claims_that_cannot_be_read_at_the_end_still_add_an_unknown_line(w):
    w.seed.fail_after("adapter_claim_list", 1, "HTTP 500 claims")

    assert w.run() == 1
    assert history(w) == line("unknown", title="")


# --- runs that start no session ----------------------------------------------------


def start_up_limited(w):
    w.seed.fail_times("adapter_issue_state_labels_title", 1, API_LIMIT)


def no_budget(w):
    w.state(phase="review", iteration=0)
    w.seed.labels(7, "orch:review", "orch:running")


def no_launcher(w):
    starter = w.starter

    def starting(argv, **how):
        if argv[0] == LAUNCHER:
            raise FileNotFoundError(2, "No such file or directory", argv[0])
        return starter(argv, **how)
    w.starter = starting


@pytest.mark.parametrize("prevent", [start_up_limited, no_budget, no_launcher])
def test_a_run_that_starts_no_session_adds_no_line(w, prevent):
    prevent(w)

    assert w.run() == 0
    assert w.seed.claim_held(7) is False
    assert history(w) is None


# --- the file a line goes into -------------------------------------------------------

FORMAT = '{"format": 1}\n'
OLDER = line("finished", issue=3, title="An older one")
CUT = OLDER[:40]
ENDED = line("continues", title="")


def put(at, text):
    os.makedirs(at.path(), exist_ok=True)
    with open(at.path("history.jsonl"), "w") as f:
        f.write(text)


@pytest.mark.parametrize("before,after", [
    (FORMAT, FORMAT + ENDED),
    (OLDER, OLDER + ENDED),
    ("", ENDED),
    (FORMAT + CUT, FORMAT + CUT + "\n" + ENDED),
    (CUT, CUT + "\n" + ENDED),
], ids=["with-its-format-line", "without-one", "empty", "cut-short", "cut-short-first-line"])
def test_a_line_is_added_after_the_others_on_a_line_of_its_own_with_no_format_line_written(
        w, before, after):
    put(w, before)
    w.starter.release = [7]

    assert w.run() == 0
    assert history(w) == after


def another_format(w):
    put(w, '{"format": 2}\n' + OLDER)


def a_directory(w):
    os.makedirs(w.path("history.jsonl"))


def no_directory_for_the_lock(w):
    os.makedirs(w.path("history.lock"))


UNWRITABLE = pytest.mark.parametrize("block,reason", [
    (another_format, "its format is not 1, the one this version knows"),
    (a_directory, "Is a directory"),
    (no_directory_for_the_lock, "Is a directory"),
], ids=["another-format", "unreadable", "lock-file-cannot-be-opened"])


@UNWRITABLE
def test_a_line_that_cannot_be_written_is_warned_about_and_changes_no_session_end(
        held, capsys, block, reason):
    block(held)
    before = None if os.path.isdir(held.path("history.jsonl")) else history(held)

    assert held.run() == 0
    assert "needs-human" in held.labels()
    assert held.seed.claim_held(7) is False
    if not os.path.isdir(held.path("history.jsonl")):
        assert history(held) == before
    note = "autopilot run: could not add issue #7's session to the history file %s: %s" % (
        held.path("history.jsonl"), reason)
    assert "orch: " + note + "\n" in capsys.readouterr().err
    assert note + "\n" in held.log()


# --- the lock ------------------------------------------------------------------------


@pytest.fixture
def lock(tmp_path):
    """The history file's lock under the main checkout tmp_path, held by
    another writer until it is closed."""
    folder = tmp_path / ".orchestrator" / "autopilot"
    folder.mkdir(parents=True, exist_ok=True)
    with open(folder / "history.lock", "ab") as other:
        fcntl.flock(other.fileno(), fcntl.LOCK_EX)
        yield other


def run_sleeping(w, sleep):
    return orch_autopilot(w.seed, w.git, w.env, "run", "7", clock=w.clock, starter=w.starter,
                          sleep=sleep)


def test_a_line_is_written_once_another_writer_lets_the_lock_go(w, lock):
    w.starter.release = [7]
    before = []

    def let_go(seconds):
        before.append(history(w))
        lock.close()

    assert run_sleeping(w, let_go) == 0
    assert before == [None]
    assert history(w) == ENDED


def test_a_lock_never_let_go_is_given_up_after_ten_seconds_warned_and_the_run_ends_the_same(
        w, lock, capsys):
    w.starter.release = [7]
    slept = []

    assert run_sleeping(w, slept.append) == 0
    assert sum(slept) == pytest.approx(10)
    assert history(w) is None
    assert ("orch: autopilot run: could not add issue #7's session to the history file %s:"
            " another writer has held its lock for 10 seconds\n" % w.path("history.jsonl")
            ) in capsys.readouterr().err


def test_a_writer_lets_the_lock_go(w, tmp_path):
    w.starter.release = [7]
    w.run()

    with open(w.path("history.lock"), "ab") as other:
        fcntl.flock(other.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)


# --- stale cleanup's line --------------------------------------------------------------

STARTED = TICK_NOW - 3600
LAST_CHANGE = TICK_NOW - 600
DEAD_LOG = "logs/7-spec-%s.log" % dir_stamp(lambda: STARTED)
DEAD = line("failed", title=None, start=STARTED, end=LAST_CHANGE)
# What a wrapper writes once its stop chain gave up.
GAVE_UP = AUTOPILOT_BACKSTOP_PREFIX + "failure: Autopilot failed in the spec phase; "


@pytest.fixture
def dead(t):  # noqa: F811 - the Ticker fixture
    """The Ticker with a claim on issue #7 whose wrapper died: its spec
    session's log started after the claim and last changed ten minutes ago."""
    t.seed.issue(7, "open", "orch:spec", "orch:running")
    t.claim(7)
    session_log(t, "a step\n")
    return t


def session_log(t, text):  # noqa: F811
    t.put(DEAD_LOG, text)
    os.utime(t.path(DEAD_LOG), (LAST_CHANGE, LAST_CHANGE))


def test_a_dead_wrapper_s_session_gets_a_failed_line_ending_at_its_log_s_last_change(dead):
    put(dead, OLDER)

    assert dead.tick() == 0
    assert dead.seed.claim_held(7) is False
    assert history(dead) == OLDER + DEAD


@pytest.mark.parametrize("result", ["finished", "unknown"])
def test_a_dead_wrapper_s_session_that_has_a_line_gets_no_second_one(dead, result):
    before = FORMAT + line(result, start=STARTED, end=TICK_NOW) + OLDER
    put(dead, before)

    assert dead.tick() == 0
    assert history(dead) == before


def test_a_dead_wrapper_s_line_that_was_cut_short_counts_as_none(dead):
    put(dead, DEAD[:-5])

    assert dead.tick() == 0
    assert history(dead) == DEAD[:-5] + "\n" + DEAD


def test_a_stale_stop_that_lands_on_a_later_tick_adds_one_line(dead):
    dead.seed.fail_times("adapter_issue_relabel", 1, "HTTP 500 relabel")

    assert (dead.tick(), dead.seed.claim_held(7)) == (0, True)
    assert (dead.tick(), dead.seed.claim_held(7)) == (0, False)
    assert history(dead) == DEAD


def no_log(t):  # noqa: F811
    os.remove(t.path(DEAD_LOG))


def log_from_before_the_claim(t):  # noqa: F811
    t.seed.claim(7, host="this-host", started=iso(STARTED + 1))


def log_of_no_session(t):  # noqa: F811
    session_log(t, GAVE_UP + "no session ran: the start-up read met a GitHub limit\n")


@pytest.mark.parametrize("arrange", [no_log, log_from_before_the_claim, log_of_no_session])
def test_a_stale_claim_whose_run_started_no_session_adds_no_line(dead, arrange):
    arrange(dead)

    assert dead.tick() == 0
    assert dead.seed.claim_held(7) is False
    assert history(dead) is None


def test_a_session_that_cannot_be_started_is_told_from_one_that_ran_in_the_backstop(w):
    no_launcher(w)
    w.seed.fail("adapter_issue_relabel", "HTTP 500 relabel")

    assert w.run() == 1
    assert w.log().endswith("; the session exited with code 127; no session ran\n")


@UNWRITABLE
def test_stale_cleanup_s_line_that_cannot_be_written_is_warned_about_and_changes_nothing_else(
        dead, capsys, block, reason):
    block(dead)

    assert dead.tick() == 0
    assert dead.seed.claim_held(7) is False
    assert dead.labels(7) == ["needs-human", "orch:spec"]
    assert ("orch: could not add issue #7's session to the history file %s: %s\n"
            % (dead.path("history.jsonl"), reason)) in capsys.readouterr().err


def tick_sleeping(t, sleep):  # noqa: F811
    return orch_autopilot(t.seed, t.git, t.env, "tick", clock=t.clock, starter=t.children,
                          sleep=sleep)


def test_stale_cleanup_s_line_is_written_once_another_writer_lets_the_lock_go(dead, lock):
    assert tick_sleeping(dead, lambda seconds: lock.close()) == 0
    assert history(dead) == DEAD


def test_a_lock_never_let_go_is_warned_about_by_the_tick_which_ends_the_same(
        dead, lock, capsys):
    assert tick_sleeping(dead, lambda seconds: None) == 0
    assert history(dead) is None
    assert dead.seed.claim_held(7) is False
    assert ("orch: could not add issue #7's session to the history file %s: another writer has"
            " held its lock for 10 seconds\n" % dead.path("history.jsonl")
            ) in capsys.readouterr().err
