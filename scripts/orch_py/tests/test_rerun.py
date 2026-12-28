"""The Rerun module, orch.rerun, at its interface: the stage of the rerun of each
Actions run behind some failed checks, one table over the checks, the accepted reruns
and the limit for one not shown yet, and the record of the accepted reruns as
asking GitHub for them writes it and as it is read back. What a failing base and a
failed merge batch do with a stage is test_autopilot_accepted_rerun.py's,
test_autopilot_base_breakage.py's and test_autopilot_batch_split.py's."""
from __future__ import annotations

import json

import pytest

from conftest import API_LIMIT
from orch.autopilot import Autopilot, tick_run_of
from orch.gh import CommitCheck
from orch.gh_fake import FakeGh
from orch.rerun import Reruns, RerunStage, accepted_reruns, failed_jobs_rerun, rerun_stages
from test_autopilot_base_breakage import RERUN
from test_autopilot_session import refuse_replace_onto
from test_autopilot_tick import NOW as AT
from test_autopilot_tick import Ticker

LIMIT = 60
DAY = 24 * 3600


def check(bucket, attempt=1, run=42):
    """A check in <bucket> at the <attempt> of the Actions run <run>; outside Actions
    where that is None."""
    if run is None:
        return CommitCheck(bucket, "deploy", "https://ci.example/1", "", "", None)
    link = "https://github.com/o/r/actions/runs/%d/job/1" % run
    return CommitCheck(bucket, "suite", link, "", "", attempt)


# --- the stages ---------------------------------------------------------------------


FAILED = check("fail")
FAILED_AGAIN = check("fail", attempt=2)
RERUNNING = check("pending", attempt=2)
UNFINISHED = check("pending")
JUST_NOW = {42: AT}


@pytest.mark.parametrize("failed, unfinished, accepted, stages", [
    ([], [UNFINISHED], JUST_NOW, {}),
    ([check("fail", run=None)], [], {}, {}),
    ([FAILED], [], {}, {42: RerunStage.DUE}),
    ([FAILED], [check("pending", run=43)], {43: AT}, {42: RerunStage.DUE}),
    ([FAILED], [], {42: AT - LIMIT}, {42: RerunStage.NOT_SHOWN_IN_TIME}),
    ([FAILED], [], {42: AT - LIMIT + 1}, {42: RerunStage.NOT_SHOWN_YET}),
    ([FAILED], [UNFINISHED], {}, {42: RerunStage.RUN_UNFINISHED}),
    ([FAILED], [UNFINISHED], JUST_NOW, {42: RerunStage.RUN_UNFINISHED}),
    ([FAILED], [UNFINISHED], {42: AT - LIMIT}, {42: RerunStage.RUN_UNFINISHED}),
    ([FAILED], [RERUNNING], {}, {42: RerunStage.RUN_UNFINISHED}),
    ([FAILED_AGAIN], [RERUNNING], JUST_NOW, {42: RerunStage.OVER}),
    ([FAILED, FAILED_AGAIN], [], {}, {42: RerunStage.OVER}),
    ([FAILED_AGAIN, RERUNNING], [UNFINISHED], JUST_NOW, {42: RerunStage.RUNNING}),
    ([FAILED, check("fail", 2, run=43), check("fail", run=44), check("fail", run=None)], [],
     {44: AT}, {42: RerunStage.DUE, 43: RerunStage.OVER, 44: RerunStage.NOT_SHOWN_YET}),
], ids=["no failed check", "none in Actions", "nothing asked for", "only another run's",
        "accepted the limit ago", "accepted just within the limit", "run unfinished",
        "unfinished goes before not shown yet", "unfinished goes before not shown in time",
        "a rerun shown only beside the failed checks", "over goes before unfinished and accepted",
        "one of its failed checks shows the rerun", "running goes before all others",
        "each run by itself"])
def test_the_rerun_of_each_run_is_in_the_first_stage_that_holds(
        failed, unfinished, accepted, stages):
    assert rerun_stages(failed, unfinished, accepted, AT, LIMIT) == stages


def test_the_limit_for_a_rerun_not_shown_yet_is_the_caller_s():
    accepted = {42: AT - LIMIT}
    assert rerun_stages([FAILED], [], accepted, AT, 3600) == {42: RerunStage.NOT_SHOWN_YET}


# --- the asking and the record ------------------------------------------------------


FAILS = "PR #50: this merge batch fails at " + "a" * 40
REFUSAL = "gh: Resource not accessible (HTTP 403)"


@pytest.fixture
def t(tmp_path, seed, proc, claude_bin):
    return Asked(tmp_path, seed, proc, claude_bin)


class Asked(Ticker):
    """The tick fixture's main checkout, asked for reruns with no tick."""

    def ask(self, *runs):
        """What asking GitHub to rerun the Actions <runs> came to, at the clock."""
        # A tick's process, so that a GitHub limit it meets makes a pause.
        env = dict(self.env, ORCH_AUTOPILOT_TICK="1")
        gh = FakeGh(self.store, env, sleep=lambda _: None, now=self.clock)
        ap = Autopilot(self.main, self.git, env, None, lambda: gh, self.clock, self.children)
        return failed_jobs_rerun(tick_run_of(ap, self.main), FAILS, runs)

    def on_record(self, *entries):
        """The record of the accepted reruns holding <entries>, as (run, value) pairs."""
        self.put("base-reruns", json.dumps(dict(entries)))

    def accepted(self):
        return accepted_reruns(self.main, int(self.clock()))


def test_an_accepted_rerun_is_on_record_with_the_time_it_was_asked_for(t, capsys):
    assert t.ask(42, 43) == Reruns([42, 43], False, {})
    assert t.accepted() == {42: AT, 43: AT}
    assert capsys.readouterr() == (
        "%s: reran the failed jobs of Actions run 42\n"
        "%s: reran the failed jobs of Actions run 43\n" % (FAILS, FAILS), "")

    t.after(60)
    t.ask(43, 44)
    assert t.accepted() == {42: AT, 43: AT + 60, 44: AT + 60}


@pytest.mark.parametrize("answer, asked", [
    (REFUSAL, Reruns([], False, {42: REFUSAL, 43: REFUSAL})),
    ("HTTP 502", Reruns([], True, {})),
], ids=["refused", "unanswered"])
def test_an_asking_that_github_accepts_no_run_of_leaves_the_record_unwritten(
        t, monkeypatch, capsys, answer, asked):
    t.seed.fail_times(RERUN, 2, answer)
    refuse_replace_onto(monkeypatch, t.path("base-reruns"))

    assert t.ask(42, 43) == asked
    assert t.text("base-reruns") is None
    assert "record of accepted reruns" not in capsys.readouterr().err


def test_a_run_accepted_before_a_github_pause_ends_the_calls_is_on_record(t):
    t.seed.fail_times_after(RERUN, 1, 1, API_LIMIT)

    assert t.ask(42, 43, 44) == Reruns([42], True, {})
    assert t.seed.reruns() == ["42"]
    assert t.accepted() == {42: AT}


def test_the_next_addition_drops_an_entry_older_than_a_day_and_keeps_a_younger_one(t):
    t.on_record(("42", AT - DAY - 1), ("43", AT - DAY))
    t.ask(44)
    assert t.accepted() == {43: AT - DAY, 44: AT}


@pytest.mark.parametrize("text", ["", "{\"42\":", "[42]", "\x00"],
                         ids=["empty", "cut short", "no object", "no JSON"])
def test_a_record_that_does_not_read_holds_nothing_and_the_next_addition_mends_it(t, text):
    t.put("base-reruns", text)
    assert t.accepted() == {}

    t.ask(43)
    assert t.accepted() == {43: AT}


@pytest.mark.parametrize("since", ["soon", None, True, 0, AT + 0.5, AT + 9999],
                         ids=["a text", "null", "a boolean", "zero", "a fraction", "in the future"])
def test_a_bad_entry_of_the_record_costs_its_own_run_alone(t, since):
    t.on_record(("42", AT - 60), ("43", since))
    assert t.accepted() == {42: AT - 60}


def test_an_entry_of_no_run_costs_no_other(t):
    t.on_record(("a run", AT - 60), ("42", AT - 60))
    assert t.accepted() == {42: AT - 60}


def test_an_entry_whose_run_has_5000_digits_is_skipped_and_the_others_hold(t, capsys):
    t.on_record(("1" * 5000, AT - 60), ("42", AT - 60))
    assert t.accepted() == {42: AT - 60}

    t.ask(43)
    assert json.loads(t.text("base-reruns")) == {"42": AT - 60, "43": AT}
    assert capsys.readouterr().err == ""


def test_an_entry_whose_epoch_has_5000_digits_costs_its_own_run_alone(t):
    # Written as text: json.dumps refuses so long an integer.
    t.put("base-reruns", '{"42": %d, "43": %s}' % (AT - 60, "9" * 5000))
    assert t.accepted() == {42: AT - 60}


def test_a_record_that_cannot_be_written_is_warned_of_and_left_as_it_was(
        t, monkeypatch, capsys):
    t.on_record(("43", AT - 60))
    refuse_replace_onto(monkeypatch, t.path("base-reruns"))

    assert t.ask(42) == Reruns([42], False, {})
    assert t.accepted() == {43: AT - 60}
    assert capsys.readouterr().err == (
        "orch: could not write the record of accepted reruns %s: the runs just rerun are judged"
        " by what GitHub shows\n" % t.path("base-reruns"))
