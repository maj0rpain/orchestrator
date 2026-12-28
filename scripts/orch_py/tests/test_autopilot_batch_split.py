"""`orch.sh autopilot tick` on a merge batch that fails: when its failure counts,
the one rerun of its failed jobs, its split in halves until the PR at fault is
found and set aside, and what becomes of the suspects meanwhile - run in-process
through autopilot.run on test_autopilot_merge_batch.py's fixture. The sync of a
suspect that has its turn alone is test_autopilot_merge_sync.py's. Each case
asserts the reruns asked for, the batches built, the PRs' states and comments, the
labels left, the work under way in the status file, and the tick's messages."""
from __future__ import annotations

import json
import os

import pytest

from orch.common import rm_rf_or_raise
from orch.gh import Check, GhFailed
from orch.gh_fake import SeededCheck
from orch.git import GitFailure
from test_autopilot_batch_conflicts import conflict
from test_autopilot_merge_batch import Batches, assert_given_up, each_leaving, under_test
from test_autopilot_merge_queue import (GRACE, HOUR, LOOK, ODD_NAMES, OLDER, PASSED,
                                        PENDING_TOO_LONG, RUNNING, TIP, between, fixture_at_tip,
                                        stop_text)
from test_autopilot_session import refuse_replace_onto
from test_autopilot_status_file import OperationsGh, status
from test_autopilot_tick import NOW, TickCountingGh, head_of

RERUN = "adapter_run_rerun_failed_jobs"
# The run of the failed check "build", as the gh fake's checks link it.
RUN = "4242"
# The run of the check "test", where that failed too.
OTHER_RUN = "4343"


class Splits(Batches):
    """The merge batch fixture with the PRs <at_fault>: green on their own, their
    checks fail in a batch that holds one and in their turn alone, where nothing
    can be rerun."""

    def __init__(self, tmp_path, seed, proc, claude_bin):
        super().__init__(tmp_path, seed, proc, claude_bin)
        self.at_fault = set()
        self.built = []
        self.seed.next_pr(50)

    def eight(self, *at_fault):
        """PRs #11 to #18 of issues #1 to #8 approved, green and up to date with
        main, none's turn begun, those <at_fault> among them."""
        self.at_fault.update(at_fault)
        for issue in range(1, 9):
            self.approved(issue, issue + 10)

    def opened(self, number, base, commit):
        super().opened(number, base, commit)
        self.built.append(self.held(number))
        if self.at_fault:
            failing = self.at_fault.intersection(self.held(number))
            self.seed.checks(number, "all", "failing" if failing else "green")
            if failing:
                self.seed.commit_checks(commit, SeededCheck("fail", "build", attempt=""))

    def tick(self, *argv, gh_class=TickCountingGh):
        t = self

        class FaultyGh(gh_class):
            """A GitHub on which a PR at fault fails its checks in its turn alone,
            which has its head compared with the base's tip, as no other look at it
            does."""

            compared = ()

            def commits_compared(self, base, head):
                self.compared += (head,)
                return super().commits_compared(base, head)

            def pr_look(self, n):
                look = super().pr_look(n)
                if n not in t.at_fault or look.head_oid not in self.compared:
                    return look
                return look._replace(checks=[Check("fail", "build", "")])

        return super().tick(*argv, gh_class=FaultyGh)

    def ticks(self, count):
        """<count> ticks a minute apart, so that a merge has settled by the next."""
        for _ in range(count):
            self.after(self.clock() - NOW + 60)
            assert self.tick() == 0


t = fixture_at_tip(Splits)


def answers(t, batch, answer, *checks):
    """The batch PR #<batch>'s checks answer <answer>, and GitHub gives <checks>
    for its commit."""
    t.seed.checks(batch, "all", answer)
    t.seed.commit_checks(t.head(batch), *checks)


def build(bucket, attempt=1):
    """The check "build" of the batch commit in <bucket>, at the <attempt> of its
    run."""
    return SeededCheck(bucket, "build", attempt=str(attempt), run=RUN)


def failing_batch(t, capsys):
    """The batch PR of PRs #12, #13 and #14, its check "build" failed at the first
    attempt, no message read yet: its number."""
    batch = under_test(t)
    answers(t, batch, "failing", build("fail"), PASSED)
    capsys.readouterr()
    return batch


def rerun_batch(t, capsys):
    """The same once a tick has had its failed jobs rerun and the rerun shows."""
    batch = failing_batch(t, capsys)
    assert t.tick() == 0
    answers(t, batch, "pending", build("pending", 2), PASSED)
    capsys.readouterr()
    return batch


def assert_going_on(t, batch):
    """The batch PR #<batch> is the only one, open and with no comment."""
    assert (t.batches(), t.seed.pr_state_of(batch), t.seed.pr_comments_of(batch)) == (
        [batch], "OPEN", [])


# --- the one rerun ----------------------------------------------------------------


def test_a_failure_that_one_rerun_clears_splits_nothing(t, capsys):
    batch = failing_batch(t, capsys)

    assert t.tick() == 0
    assert t.seed.reruns() == [RUN]
    assert_going_on(t, batch)
    assert capsys.readouterr() == (
        "PR #%d: this merge batch fails at %s: reran the failed jobs of Actions run %s\n"
        % (batch, t.head(batch), RUN), "")

    rerun_pending(t, batch, 0)
    assert_going_on(t, batch)

    answers(t, batch, "green", build("pass", 2), PASSED)
    assert t.tick() == 0
    assert t.merged(12, 13, 14, batch) == [True] * 4
    assert t.seed.reruns() == [RUN]


FAILED_AGAIN = "its checks failed: `build`, also after a rerun of its failed jobs"


def test_a_batch_that_fails_again_is_given_up_naming_its_failed_checks(t, capsys):
    batch = rerun_batch(t, capsys)
    answers(t, batch, "failing", build("fail", 2), PASSED)

    assert t.tick() == 0
    assert t.seed.reruns() == [RUN]
    assert_given_up(t, batch, FAILED_AGAIN)
    assert t.merged(12, 13, 14) == [False] * 3


def test_a_rerun_that_does_not_show_yet_is_waited_for_and_then_asked_for_again(t, capsys):
    batch = failing_batch(t, capsys)
    assert t.tick() == 0

    t.after(GRACE - 1)
    assert t.tick() == 0
    assert t.seed.reruns() == [RUN]
    t.after(GRACE)
    assert t.tick() == 0
    assert t.seed.reruns() == [RUN] * 2
    assert_going_on(t, batch)


def test_a_rerun_with_no_answer_is_asked_for_again_by_the_next_tick(t, capsys):
    batch = unanswered_rerun(t, capsys)

    assert t.tick() == 0
    assert_going_on(t, batch)
    assert capsys.readouterr() == ("", (
        "orch: PR #%d: this merge batch fails at %s: GitHub did not answer the rerun of the failed"
        " jobs of Actions run %s: HTTP 502 - the next tick asks again\n"
        % (batch, t.head(batch), RUN)))

    assert t.tick() == 0
    assert t.seed.reruns() == [RUN]
    assert_going_on(t, batch)


def refused(t, times=1):
    """GitHub refuses the next <times> reruns."""
    t.seed.fail_times(RERUN, times, "gh: Resource not accessible (HTTP 403)")


@pytest.mark.parametrize("answer, checks, change, names", [
    ("external", [SeededCheck("fail", "build", attempt=""),
                  SeededCheck("fail", "ext-ci", attempt="")], lambda t: None, "`ext-ci`, `build`"),
    ("oddnames", [SeededCheck("fail", "@octocat/build", attempt=""),
                  SeededCheck("fail", "te`st", attempt="")], lambda t: None, ODD_NAMES),
    ("namelessfail", [SeededCheck("fail", "", attempt="")], lambda t: None,
     "a check with no name"),
    ("failing", [build("fail")], refused, "`build`"),
], ids=["checks outside Actions", "an @ and a backtick in their names", "a check with no name",
        "GitHub refuses it"])
def test_a_batch_that_fails_where_nothing_can_be_rerun_is_given_up_at_once(
        t, answer, checks, change, names):
    batch = under_test(t)
    answers(t, batch, answer, *checks)
    change(t)

    assert t.tick() == 0
    assert t.seed.reruns() == []
    assert_given_up(t, batch, "its checks failed: " + names)
    assert t.merged(12, 13, 14) == [False] * 3
    assert t.kept("batch-wait") == []


def test_a_rerun_not_shown_yet_whose_repeat_is_refused_is_waited_for_up_to_the_limit(t, capsys):
    # GitHub refuses the repeat since the rerun it accepted is in progress.
    batch = failing_batch(t, capsys)
    assert t.tick() == 0

    for since in (GRACE, HOUR - 1):
        t.after(since)
        refused(t)
        assert t.tick() == 0
        assert_going_on(t, batch)
    t.after(HOUR)
    refused(t)
    assert t.tick() == 0
    assert t.seed.reruns() == [RUN]
    assert_given_up(t, batch, "its checks failed: `build`")


BOTH_FAILED = [build("fail"), SeededCheck("fail", "test", attempt="1", run=OTHER_RUN)]


def both_failed_one_refused(t):
    """The batch PR of PRs #12, #13 and #14 after a tick at which both of its runs had
    failed: GitHub refused the rerun of RUN and accepted that of OTHER_RUN."""
    batch = under_test(t)
    answers(t, batch, "tworuns", *BOTH_FAILED)
    refused(t)
    assert t.tick() == 0
    return batch


OTHER_PASSED = [build("fail"), SeededCheck("pass", "test", attempt="2", run=OTHER_RUN)]


def test_a_batch_is_split_once_its_accepted_rerun_is_over_where_another_run_s_was_refused(t):
    batch = both_failed_one_refused(t)
    assert t.seed.reruns() == [OTHER_RUN]
    assert_going_on(t, batch)

    answers(t, batch, "failing", *OTHER_PASSED)
    refused(t)
    assert t.tick() == 0
    assert_given_up(t, batch, "its checks failed: `build`")


def test_an_accepted_rerun_not_shown_yet_is_waited_for_where_another_run_s_is_over(t):
    batch = under_test(t)
    answers(t, batch, "tworuns", *BOTH_FAILED)
    assert t.tick() == 0
    assert t.seed.reruns() == [RUN, OTHER_RUN]

    answers(t, batch, "failing", *OTHER_PASSED)
    t.after(HOUR - 1)
    refused(t)
    assert t.tick() == 0
    assert_going_on(t, batch)


def test_two_failed_runs_are_both_asked_for_again_once_the_grace_of_the_accepted_one_is_over(t):
    batch = both_failed_one_refused(t)
    assert t.seed.reruns() == [OTHER_RUN]

    t.after(GRACE - 1)
    assert t.tick() == 0
    assert t.seed.reruns() == [OTHER_RUN]
    t.after(GRACE)
    assert t.tick() == 0
    assert t.seed.reruns() == [OTHER_RUN, RUN, OTHER_RUN]
    assert_going_on(t, batch)


def test_two_failed_runs_both_refused_once_the_grace_is_over_split_the_batch_at_the_limit(t):
    batch = both_failed_one_refused(t)

    for since in (GRACE, HOUR - 1):
        t.after(since)
        refused(t, times=2)
        assert t.tick() == 0
        assert_going_on(t, batch)
    t.after(HOUR)
    refused(t, times=2)
    assert t.tick() == 0
    assert t.seed.reruns() == [OTHER_RUN]
    assert_given_up(t, batch, "its checks failed: `build`, `test`")


def test_a_check_that_failed_again_splits_the_batch_beside_an_unfinished_one_of_its_run(t):
    # The unfinished check is not required, so the failure counts.
    batch = under_test(t)
    t.seed.checks(batch, "required", "failing")
    answers(t, batch, "failing", build("fail", 2),
            SeededCheck("pending", "docs", attempt="2", run=RUN))

    assert t.tick() == 0
    assert t.seed.reruns() == []
    assert_given_up(t, batch, FAILED_AGAIN)


@pytest.mark.parametrize("answer, others, names", [
    ("failing", [], "`build`"),
    ("tworuns", [SeededCheck("fail", "test", run=OTHER_RUN)], "`build`, `test`"),
], ids=["alone", "beside a run not rerun yet"])
def test_a_check_that_failed_again_splits_the_batch_where_its_link_names_no_run(
        t, answer, others, names):
    batch = under_test(t)
    answers(t, batch, answer, SeededCheck("fail", "build", attempt="2"), *others)

    assert t.tick() == 0
    assert t.seed.reruns() == []
    assert_given_up(t, batch,
                    "its checks failed: %s, also after a rerun of its failed jobs" % names)


def test_a_failed_check_whose_run_is_not_over_is_waited_for(t, capsys):
    # GitHub refuses to rerun a run in progress, here for a check that is not required.
    batch = under_test(t)
    t.seed.checks(batch, "required", "failing")
    answers(t, batch, "failing", build("fail"), SeededCheck("pending", "docs", run=RUN))

    assert t.tick() == 0
    assert t.seed.reruns() == []
    assert_going_on(t, batch)

    answers(t, batch, "failing", build("fail"), SeededCheck("pass", "docs", run=RUN))
    assert t.tick() == 0
    assert t.seed.reruns() == [RUN]


def test_a_failed_check_whose_run_stays_unfinished_splits_the_batch_at_the_limit(t):
    batch = under_test(t)
    t.seed.checks(batch, "required", "failing")
    answers(t, batch, "failing", build("fail"), SeededCheck("pending", "docs", run=RUN))
    assert t.tick() == 0

    t.after(HOUR - 1)
    assert t.tick() == 0
    assert_going_on(t, batch)
    t.after(HOUR)
    assert t.tick() == 0
    assert t.seed.reruns() == []
    assert_given_up(t, batch, "its checks failed: `build`")


def test_an_accepted_rerun_whose_wait_file_cannot_be_written_splits_nothing(t, capsys):
    batch = failing_batch(t, capsys)
    # A directory in its place, which no file can be renamed over.
    blocked = t.path("batch-wait", "%d-%s-rerun" % (batch, t.head(batch)))
    os.makedirs(blocked)

    assert t.tick() == 0
    assert t.seed.reruns() == [RUN]
    assert_going_on(t, batch)
    assert capsys.readouterr().err == (
        "orch: could not write the wait file %s: PR #%d %s\n" % (blocked, batch, NO_NEW_LIMIT))


@pytest.mark.parametrize("answer, looks", [
    (lambda t: None, [LOOK]),
    (lambda t: t.seed.fail_times(RERUN, 1, "HTTP 502"), []),
], ids=["accepted", "not answered"])
def test_only_after_an_accepted_rerun_is_the_batch_pr_looked_at_between_two_ticks(
        t, capsys, answer, looks):
    batch = failing_batch(t, capsys)
    answer(t)
    assert t.tick() == 0

    answers(t, batch, "pending", build("pending", 2), PASSED)
    assert between(t) == looks


def test_every_wait_on_a_batch_merged_after_a_rerun_is_over_with_the_next_tick(t, capsys):
    batch = rerun_batch(t, capsys)
    assert t.kept("batch-wait") == ["%d-%s-rerun" % (batch, t.head(batch))]

    answers(t, batch, "green", build("pass", 2), PASSED)
    assert t.tick() == 0
    assert t.merged(batch) == [True]
    assert t.tick() == 0
    assert t.kept("batch-wait") == []


# --- the record of the accepted reruns --------------------------------------------


def test_a_batch_whose_record_is_lost_is_asked_for_again_at_once_and_split_where_refused(
        t, capsys):
    batch = failing_batch(t, capsys)
    assert t.tick() == 0

    os.remove(t.path("base-reruns"))
    t.after(GRACE - 2)
    assert t.tick() == 0
    assert t.seed.reruns() == [RUN] * 2
    assert_going_on(t, batch)

    os.remove(t.path("base-reruns"))
    t.after(GRACE - 1)
    refused(t)
    assert t.tick() == 0
    assert t.seed.reruns() == [RUN] * 2
    assert_given_up(t, batch, "its checks failed: `build`")


def test_an_accepted_rerun_that_cannot_be_recorded_is_warned_of_and_a_refused_repeat_ends_the_batch(
        t, capsys, monkeypatch):
    batch = failing_batch(t, capsys)
    refuse_replace_onto(monkeypatch, t.path("base-reruns"))

    assert t.tick() == 0
    assert_going_on(t, batch)
    assert capsys.readouterr().err == (
        "orch: could not write the record of accepted reruns %s: the runs just rerun are judged"
        " by what GitHub shows\n" % t.path("base-reruns"))

    refused(t)
    assert t.tick() == 0
    assert_given_up(t, batch, "its checks failed: `build`")


def test_a_rerun_accepted_between_two_ticks_is_not_asked_for_again_within_the_grace(t, capsys):
    batch = under_test(t)
    # The tick that finds its checks pending has the PR looked at between two ticks.
    assert t.tick() == 0
    answers(t, batch, "failing", build("fail"), PASSED)

    between(t)
    assert t.seed.reruns() == [RUN]
    t.after(15 + GRACE - 1)
    assert t.tick() == 0
    assert t.seed.reruns() == [RUN]
    assert_going_on(t, batch)


def older_version_s_file(t, batch):
    """The wait file an older version wrote for the accepted rerun of the batch PR
    #<batch>'s failed run, accepted at NOW: its name."""
    name = "%d-%s-rerun-%s" % (batch, t.head(batch), RUN)
    t.put("batch-wait/" + name, "%d\n" % NOW)
    return name


def test_the_wait_file_an_older_version_left_for_an_accepted_rerun_is_not_read(t, capsys):
    batch = failing_batch(t, capsys)
    older_version_s_file(t, batch)

    t.after(1)
    assert t.tick() == 0
    assert t.seed.reruns() == [RUN]
    assert_going_on(t, batch)


def test_the_wait_file_an_older_version_left_is_removed_once_its_batch_pr_is_closed(t):
    batch = under_test(t)
    left = older_version_s_file(t, batch)
    assert t.tick() == 0
    assert left in t.kept("batch-wait")

    t.seed.pr(batch, "closed", "orch-batch/main", "main")
    assert t.tick() == 0
    assert t.kept("batch-wait") == []


def test_a_base_that_fails_beside_a_batch_waiting_for_its_rerun_gets_its_own_rerun(t):
    t.base(OLDER, name="uat")
    t.open_pr(20, 21, base="uat", checks="pending")
    t.seed.next_issue(100)
    batch = under_test(t)
    answers(t, batch, "failing", build("fail"), PASSED)
    assert t.tick() == 0
    assert t.seed.reruns() == [RUN]

    t.seed.commit_checks(OLDER, SeededCheck("fail", "suite", run="42"))
    for since in (1, 2, GRACE - 1):
        t.after(since)
        assert t.tick() == 0
        assert t.seed.reruns() == [RUN, "42"]
    assert sorted(json.loads(t.text("base-reruns"))) == ["42", RUN]
    # No issue is filed for uat.
    assert t.seed.state_of(100) is None
    assert_going_on(t, batch)


# --- when a failure counts --------------------------------------------------------


@pytest.mark.parametrize("attempt", [1, 2], ids=["before the rerun", "after it"])
def test_a_failed_batch_with_checks_still_pending_is_neither_rerun_nor_split(t, capsys, attempt):
    batch = failing_batch(t, capsys) if attempt == 1 else rerun_batch(t, capsys)
    before = t.seed.reruns()
    answers(t, batch, "unfinished", build("fail", attempt), ("pending", "lint"))

    assert t.tick() == 0
    assert_going_on(t, batch)
    # Nor does a look between two ticks find its wait over.
    assert between(t) == [LOOK]
    assert t.seed.reruns() == before

    answers(t, batch, "failing", build("fail", attempt), ("pass", "lint"))
    assert t.tick() == 0
    assert t.seed.reruns() == [RUN]
    if attempt == 1:
        assert_going_on(t, batch)
    else:
        assert_given_up(t, batch, FAILED_AGAIN)


@pytest.mark.parametrize("answer, checks, names", [
    ("failing", [build("pending", 2)], "`build`"),
    ("failing", [build("pass", 2)], "`build`"),
    ("tworuns", [build("pending", 2), SeededCheck("fail", "test", attempt="2", run=OTHER_RUN)],
     "`build`, `test`"),
], ids=["it runs", "it passed", "it runs beside a check that failed again"])
def test_a_rerun_that_shows_only_on_the_commit_yet_is_waited_for_up_to_the_limit(
        t, capsys, answer, checks, names):
    # GitHub answers the PR's checks and the commit's in two reads, the rerun between them.
    batch = rerun_batch(t, capsys)
    answers(t, batch, answer, *checks)

    t.after(HOUR - 1)
    assert t.tick() == 0
    assert_going_on(t, batch)
    t.after(HOUR)
    assert t.tick() == 0
    assert_given_up(t, batch, "its checks failed: " + names)


@pytest.mark.parametrize("answer, why", [
    ("pending", PENDING_TOO_LONG + "`build`"),
    ("unfinished", PENDING_TOO_LONG + "`lint`, and others failed: `build`"),
], ids=["none failed", "one failed"])
def test_a_batch_whose_checks_never_finish_is_given_up_after_an_hour_with_no_rerun(
        t, answer, why):
    batch = under_test(t)
    answers(t, batch, answer, build("fail"))
    assert t.tick() == 0

    t.after(HOUR - 1)
    assert t.tick() == 0
    assert_going_on(t, batch)
    t.after(HOUR)
    assert t.tick() == 0
    assert t.seed.reruns() == []
    assert_given_up(t, batch, why)


def test_the_wait_limit_starts_again_with_the_rerun(t, capsys):
    batch = waited_for_before_it_failed(t, capsys)
    assert t.tick() == 0
    assert t.seed.reruns() == [RUN]

    rerun_pending(t, batch, 2 * HOUR - 3)
    assert_going_on(t, batch)
    rerun_pending(t, batch, 2 * HOUR - 2)
    assert_given_up(t, batch, PENDING_TOO_LONG + "`build`")


def waited_for_before_it_failed(t, capsys):
    """The batch PR of PRs #12, #13 and #14, waited for since a tick at NOW, its check
    "build" failed two seconds before that wait is over: its number."""
    batch = under_test(t)
    assert t.tick() == 0
    t.after(HOUR - 2)
    answers(t, batch, "failing", build("fail"), PASSED)
    return batch


def unanswered_rerun(t, capsys):
    """failing_batch, and a GitHub that does not answer the next rerun."""
    batch = failing_batch(t, capsys)
    t.seed.fail_times(RERUN, 1, "HTTP 502")
    return batch


def rerun_pending(t, batch, seconds):
    """A tick <seconds> after NOW finds the rerun of the batch PR #<batch> pending."""
    answers(t, batch, "pending", build("pending", 2), PASSED)
    t.after(seconds)
    assert t.tick() == 0


def assert_told_as_ci(t, batch):
    """The batch PR #<batch> goes on, and the status file has it wait for its CI."""
    assert_going_on(t, batch)
    [work] = status(t)["merge_queue"]["work"]
    assert (work["state"], work["batch_pr"]) == ("ci", batch)


def the_first_clock_counts_on(t, batch):
    rerun_pending(t, batch, HOUR - 1)
    assert_told_as_ci(t, batch)
    rerun_pending(t, batch, HOUR)
    assert_given_up(t, batch, PENDING_TOO_LONG + "`build`")


def the_first_clock_starts_at_the_next_wait(t, batch):
    for seconds in (60, 60 + HOUR - 1):
        rerun_pending(t, batch, seconds)
        assert_told_as_ci(t, batch)
    rerun_pending(t, batch, 60 + HOUR)
    assert_given_up(t, batch, PENDING_TOO_LONG + "`build`")


def the_rerun_is_told_as_ci(t, batch):
    rerun_pending(t, batch, 60)
    assert_told_as_ci(t, batch)


NO_NEW_LIMIT = ("gets no new wait limit for its rerun, and may be told in the status file as"
                " waiting for CI")


@pytest.mark.parametrize("failed_batch, suffix, lost, assert_lost", [
    (waited_for_before_it_failed, "-rerun", NO_NEW_LIMIT, the_first_clock_counts_on),
    (failing_batch, "-rerun", NO_NEW_LIMIT, the_first_clock_starts_at_the_next_wait),
    (unanswered_rerun, "-rerun-unanswered",
     "may be told in the status file as waiting for CI, not for a rerun",
     the_rerun_is_told_as_ci),
], ids=["the clock, after a first one", "the clock, with no first one",
        "an unanswered rerun"])
def test_a_rerun_file_that_cannot_be_written_is_warned_of_with_what_is_lost(
        t, capsys, failed_batch, suffix, lost, assert_lost):
    batch = failed_batch(t, capsys)
    # A directory in its place, which no file can be renamed over.
    blocked = t.path("batch-wait", "%d-%s%s" % (batch, t.head(batch), suffix))
    os.makedirs(blocked)
    capsys.readouterr()

    assert t.tick() == 0
    assert_going_on(t, batch)
    warned = [line for line in capsys.readouterr().err.splitlines() if "wait file" in line]
    assert warned == [
        "orch: could not write the wait file %s: PR #%d %s" % (blocked, batch, lost)]

    assert_lost(t, batch)


def test_a_failure_does_not_count_while_a_newer_base_commit_still_runs_checks(t, capsys):
    batch = failing_batch(t, capsys)
    t.base(TIP, OLDER)
    t.seed.commit_checks(TIP, RUNNING)
    t.seed.commit_checks(OLDER, PASSED)

    assert t.tick() == 0
    assert t.seed.reruns() == []
    assert_going_on(t, batch)

    t.seed.commit_checks(TIP, PASSED)
    assert t.tick() == 0
    assert t.seed.reruns() == [RUN]


def test_a_failed_batch_whose_commit_s_checks_cannot_be_read_waits(t, capsys):
    batch = failing_batch(t, capsys)
    t.unwatched()

    class Unread(TickCountingGh):
        """A GitHub that does not answer for the batch commit's checks."""

        def commit_checks(self, sha):
            if sha == t.head(batch):
                raise GhFailed("HTTP 502")
            return super().commit_checks(sha)

    assert t.tick(gh_class=Unread) == 0
    assert_going_on(t, batch)
    assert capsys.readouterr() == ("", (
        "orch: PR #%d: could not judge its turn: HTTP 502 - the merge queue of main waits for the"
        " next tick\n" % batch))


# --- the split --------------------------------------------------------------------


def assert_blamed(t, pr, why="its checks failed: `build`"):
    """PR #<pr> of issue #<pr - 10> is set aside for <why>, still approved and not
    merged, its claim released."""
    issue = pr - 10
    assert t.seed.comments_of(issue) == [stop_text(why).replace("PR #12", "PR #%d" % pr)]
    assert t.labels(issue) == ["needs-human", "orch:done"]
    assert (t.merged(pr), t.seed.claim_held(issue)) == ([False], False)


@pytest.mark.parametrize("at_fault, built", [
    (11, [[11, 12, 13, 14], [11, 12], [12, 13, 14, 15, 16, 17, 18]]),
    (12, [[11, 12, 13, 14], [11, 12], [13, 14, 15, 16, 17, 18]]),
    (15, [[11, 12, 13, 14], [15, 16], [16, 17, 18]]),
    (18, [[11, 12, 13, 14], [15, 16]]),
], ids=["the first", "the second", "in the second half", "the last"])
def test_the_one_of_eight_prs_that_fails_is_found_and_set_aside_and_the_others_are_merged(
        t, at_fault, built):
    t.eight(at_fault)
    others = [pr for pr in range(11, 19) if pr != at_fault]

    t.ticks(15)
    assert t.built == [list(range(11, 19)), *built]
    assert_blamed(t, at_fault)
    assert t.merged(*others) == [True] * 7
    assert t.git.origin == {}


def test_one_of_two_that_failed_alone_is_set_aside_at_once_and_the_other_goes_back(t):
    t.approved(1, 11)
    t.approved(2, 12)
    t.at_fault.add(11)
    t.ticks(2)
    assert (t.built, t.merged(11, 12)) == ([[11, 12]], [False, False])

    t.ticks(1)
    assert_blamed(t, 11)

    # An ordinary PR again, so it joins a new one.
    t.approved(3, 13)
    t.ticks(1)
    assert t.built == [[11, 12], [12, 13]]


def test_while_there_are_suspects_no_other_pr_of_the_base_is_batched_or_merged(t):
    t.eight(18)
    t.ticks(2)
    t.base(OLDER, name="uat")
    t.approved(20, 21)
    t.approved(21, 22, base="uat", tip=OLDER)

    for _ in range(6):
        t.ticks(1)
        assert t.merged(21) == [False]
    assert t.built[1:] == [[11, 12, 13, 14], [15, 16]]
    assert t.merged(22) == [True]

    t.ticks(3)
    assert_blamed(t, 18)
    assert t.merged(21) == [True]


def test_a_suspect_set_aside_for_no_failure_of_its_checks_leaves_the_others_suspects(t):
    t.approved(1, 11)
    t.approved(2, 12)
    t.at_fault.add(12)
    t.ticks(2)
    t.seed.pr_merge_state(11, "BLOCKED")
    t.approved(3, 13)
    t.approved(4, 14)

    t.ticks(1)
    assert t.labels(1) == ["needs-human", "orch:done"]
    t.ticks(1)
    assert_blamed(t, 12)
    assert t.built == [[11, 12]]


def test_no_batch_of_the_first_half_is_built_until_the_base_has_settled_after_a_merge(t):
    t.eight(18)
    t.ticks(4)
    assert t.merged(11, 12, 13, 14) == [True] * 4
    built, commits = list(t.built), dict(t.git.merged)

    t.after(t.clock() - NOW + 29)
    assert t.tick(gh_class=OperationsGh) == 0
    assert LOOK not in t.gh.operations
    assert (t.built, t.git.merged, t.git.origin) == (built, commits, {})

    t.ticks(1)
    assert t.built == [*built, [15, 16]]


# --- a suspect that changes -------------------------------------------------------


def suspects(t, *prs):
    """PRs <prs>, each of issue #<pr - 10>, the suspects since the batch of them
    failed, in this order, with no step taken on them yet."""
    for pr in prs:
        t.approved(pr - 10, pr)
    t.at_fault.add(prs[-1])
    t.ticks(2)
    assert t.built == [list(prs)]


@each_leaving
def test_a_suspect_that_changes_while_it_waits_is_none_and_the_others_stay_in_their_order(
        t, leaving):
    t.full()
    suspects(t, 11, 12, 13, 14, 15, 16)
    t.ticks(1)
    assert t.built[1:] == [[11, 12, 13]]

    # The batch under test does not hold it, so it goes on.
    leaving.change(t, 14)
    t.ticks(3)
    assert t.merged(11, 12, 13, 14, 15) == [True, True, True, False, True]
    assert t.built[1:] == [[11, 12, 13]]
    t.ticks(1)
    assert_blamed(t, 16)


@each_leaving
def test_a_suspect_that_changes_in_the_batch_gives_it_up_and_the_others_stay_suspects(t, leaving):
    t.full()
    suspects(t, 11, 12, 13, 14, 15, 16)
    t.ticks(1)
    t.approved(7, 17)

    leaving.change(t, 12)
    t.ticks(2)
    # Half of PRs #11, #13, #14, #15 and #16.
    assert t.built[1:] == [[11, 12, 13], [11, 13]]


@each_leaving
def test_a_suspect_that_changes_in_its_turn_alone_leaves_the_turn_to_the_next(t, leaving):
    t.full()
    suspects(t, 11, 12)
    t.seed.checks(11, "all", "pending")
    t.ticks(1)
    t.approved(3, 13)

    leaving.change(t, 11)
    t.ticks(1)
    assert_blamed(t, 12)
    assert (t.built, t.merged(11, 13)) == ([[11, 12]], [False, False])


def test_with_no_suspect_left_the_prs_of_the_base_are_batched_again(t):
    suspects(t, 11, 12)
    t.approved(3, 13)
    t.approved(4, 14)
    t.seed.pr_labels(11)
    t.seed.pr_labels(12)

    t.ticks(1)
    assert t.built == [[11, 12], [13, 14]]

    # Approved again later, they are PRs like any other.
    t.at_fault.clear()
    t.approved(1, 11)
    t.approved(2, 12)
    t.approved(5, 15)
    t.ticks(2)
    assert t.built[2:] == [[11, 12, 15]]


def test_suspects_that_all_changed_while_the_queue_was_empty_are_none_later(t):
    suspects(t, 11, 12)
    t.seed.pr_labels(11)
    t.seed.pr_labels(12)
    t.ticks(1)

    for pr in (11, 12, 13):
        t.approved(pr - 10, pr)
    t.ticks(1)
    assert t.built == [[11, 12], [11, 12, 13]]


def test_a_suspect_that_cannot_be_read_holds_the_base_and_stays_one(t, capsys):
    suspects(t, 11, 12)
    t.seed.pr_labels(11)
    t.seed.fail_times("adapter_pr_for_approval", 1, "HTTP 502")
    capsys.readouterr()

    t.ticks(1)
    assert t.labels(2) == ["orch:done"]
    assert capsys.readouterr().err == (
        "orch: could not read whether the PRs of a failed merge batch of main changed: HTTP 502 -"
        " its merge queue waits for the next tick\n")
    t.ticks(1)
    assert_blamed(t, 12)


def test_a_suspect_that_conflicts_with_the_base_gets_a_sync_request_and_is_none(t):
    t.full()
    suspects(t, 11, 12, 13, 14)
    conflict(t, TIP, head_of(11))

    t.ticks(1)
    assert t.labels(1) == ["orch:done", "orch:sync"]
    # Half of PRs #12, #13 and #14 is PR #12, alone.
    assert (t.built, t.merged(12, 13)) == ([[11, 12, 13, 14]], [True, False])


def test_the_first_suspect_has_its_turn_alone_where_no_batch_of_the_half_can_be_built(t):
    suspects(t, 11, 12, 13, 14)
    conflict(t, head_of(11), head_of(12))

    t.ticks(1)
    assert (t.built, t.merged(11, 12, 13)) == ([[11, 12, 13, 14]], [True, False, False])


def test_a_suspect_whose_turn_alone_has_begun_is_finished_before_a_batch_of_the_half(t):
    suspects(t, 11, 12, 13, 14)
    for pr in (11, 12):
        t.seed.checks(pr, "all", "pending")
    t.ticks(1)
    assert t.merged(11, 12) == [False, False]

    for pr in (11, 12):
        t.seed.checks(pr, "all", "green")
    t.ticks(1)
    assert (t.built, t.merged(11, 12)) == ([[11, 12, 13, 14]], [True, False])


def test_a_suspect_that_was_merged_is_none_also_while_github_shows_it_open(t):
    suspects(t, 11, 12, 13, 14)
    t.ticks(2)
    assert t.merged(11, 12) == [True, True]
    t.approved(1, 11)
    t.git.merged[TIP] = [head_of(11), head_of(12)]

    t.ticks(1)
    assert t.merged(11, 13) == [False, True]


# --- the suspects record ----------------------------------------------------------


def rewritten(text):
    return lambda t: t.put("batch-suspects", text)


def test_the_suspects_of_a_record_in_the_format_on_disk_are_split(t):
    for pr in (11, 12, 13, 14):
        t.approved(pr - 10, pr)
    t.put("batch-suspects",
          '{"main": [[1, 11, "%s"], [2, 12, "%s"], [3, 13, "%s"], [4, 14, "%s"]]}\n'
          % tuple(head_of(pr) for pr in (11, 12, 13, 14)))

    t.ticks(1)
    assert t.built == [[11, 12]]


@pytest.mark.parametrize("lose", [
    lambda t: rm_rf_or_raise(t.path("batch-suspects")),
    rewritten('{"main": [[1, 11]]}'),
    rewritten('{"main": [["1", 11, "%s"]]}' % head_of(11)),
], ids=["lost", "no head", "no number"])
def test_with_a_lost_record_of_the_suspects_a_full_batch_is_tried_again(t, lose):
    suspects(t, 11, 12, 13, 14)
    lose(t)

    t.ticks(1)
    assert t.built == [[11, 12, 13, 14]] * 2


def test_merge_batch_at_1_forgets_the_suspects(t):
    suspects(t, 11, 12, 13, 14)
    t.set("merge-batch", "1")
    t.seed.checks(11, "all", "pending")
    t.ticks(1)
    t.set("merge-batch", "20")
    # Its turn alone has not begun by the queue's records, so it joins a batch.
    rm_rf_or_raise(t.path("merge-wait"))
    t.seed.checks(11, "all", "green")

    t.ticks(1)
    assert t.built == [[11, 12, 13, 14]] * 2


def test_a_repo_that_refuses_a_batch_of_the_suspects_has_them_forgotten(t):
    suspects(t, 11, 12, 13, 14)
    t.git.push_new_ref = lambda *push: GitFailure(
        1, " ! [remote rejected] a -> b (protected branch hook declined)\n")

    t.ticks(1)
    # PR #11 went on alone at once, and no suspect outlives the 24 hours.
    assert t.merged(11, 12) == [True, False]
    t.ticks(1)
    assert t.merged(12) == [True]
    assert "main" not in (t.text("batch-suspects") or "")


def test_a_closing_comment_that_fails_leaves_the_same_suspects_once_the_batch_is_closed(
        t, capsys):
    for issue in (1, 2, 3, 4):
        t.approved(issue, issue + 10)
    t.at_fault.add(14)
    t.ticks(1)
    [batch] = t.batches()
    t.seed.fail_times("adapter_pr_comment", 1, "HTTP 502")

    t.ticks(1)
    assert_going_on(t, batch)
    t.ticks(1)
    assert_given_up(t, batch, "its checks failed: `build`")
    t.ticks(1)
    assert t.built == [[11, 12, 13, 14], [11, 12]]


def test_a_suspects_record_that_cannot_be_written_is_warned_of_and_the_batch_given_up(t, capsys):
    t.approved(1, 11)
    t.approved(2, 12)
    t.at_fault.add(12)
    t.ticks(1)
    os.makedirs(t.path("batch-suspects"))
    capsys.readouterr()

    t.ticks(1)
    assert_given_up(t, t.batches()[0], "its checks failed: `build`")
    assert capsys.readouterr().err == (
        "orch: could not write the suspects record %s: the search for the PR of main at fault may"
        " start again\n" % t.path("batch-suspects"))
