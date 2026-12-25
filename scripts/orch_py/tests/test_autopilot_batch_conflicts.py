"""`orch.sh autopilot tick` on approved PRs that conflict, where PRs are merged in
batches: one that conflicts with its base's newest commit gets a sync request,
one that conflicts only with another PR of the batch waits, and neither holds up
the others - run in-process through autopilot.run on
test_autopilot_merge_batch.py's fixture, whose git fake is told which heads
conflict. A conflict a real session resolves is test_autopilot_merge_sync.py's.
Each case asserts the labels of the issues, the PRs merged or in a batch, and the
tick's messages."""
from __future__ import annotations

import pytest

from orch.git import GitFailure
from test_autopilot_breakage_exemption import repairs
from test_autopilot_merge_batch import Batches, moved, under_test
from test_autopilot_merge_queue import FAILED, OLDEST, TIP
from test_autopilot_tick import TickCountingGh, head_of

ASKED = ["orch:done", "orch:sync"]
NOT_ASKED = ["orch:done"]


@pytest.fixture
def t(tmp_path, seed, proc, claude_bin, monkeypatch):
    # The tick enters the main checkout: the case's directory is restored
    # after it.
    monkeypatch.chdir(tmp_path)
    queue = Batches(tmp_path, seed, proc, claude_bin)
    queue.base(TIP)
    queue.full()
    return queue


def conflict(t, one, other):
    """The commits <one> and <other> conflict."""
    t.git.conflict.add(frozenset({one, other}))


@pytest.mark.parametrize("auto_sync", ["true", "false"])
def test_a_pr_that_conflicts_with_its_base_is_left_out_and_gets_a_sync_request(
        t, capsys, auto_sync):
    t.set("auto-sync", auto_sync)
    t.three()
    conflict(t, TIP, head_of(13))

    assert t.tick() == 0
    [batch] = t.batches()
    assert t.held(batch) == [12, 14]
    assert [t.labels(issue) for issue in (7, 8, 9)] == [NOT_ASKED, ASKED, NOT_ASKED]
    assert capsys.readouterr() == (
        "PR #13: it conflicts with main - filed a sync request on issue #8\n"
        "PR #%d: opened to test and merge 2 approved PRs into main together: #12, #14\n" % batch,
        "")


def test_one_that_conflicts_with_its_base_gets_its_request_while_a_batch_is_tested(t):
    batch = under_test(t)
    t.behind(10, 11)
    conflict(t, TIP, head_of(11))

    assert t.tick() == 0
    assert (t.batches(), t.held(batch), t.labels(10)) == ([batch], [12, 13, 14], ASKED)


def test_one_that_conflicts_with_a_pr_of_the_batch_gets_its_request_once_that_is_merged(t):
    conflict(t, head_of(12), head_of(13))
    batch = under_test(t)
    assert (t.held(batch), t.labels(8)) == ([12, 14], NOT_ASKED)

    t.green(batch)
    assert t.tick() == 0
    assert (t.merged(12, 13, 14), t.labels(8)) == ([True, False, True], NOT_ASKED)

    t.base(t.head(batch), TIP)
    assert t.tick() == 0
    assert t.labels(8) == ASKED


def test_a_pr_of_a_batch_that_conflicts_once_the_base_moved_is_left_out_of_the_next(t):
    batch = under_test(t)
    moved(t, batch)
    conflict(t, TIP, head_of(13))

    assert t.tick() == 0
    assert (t.seed.pr_state_of(batch), t.labels(8)) == ("CLOSED", ASKED)

    assert t.tick() == 0
    assert t.held(t.batches()[-1]) == [12, 14]


def test_while_the_base_is_failing_only_the_fix_gets_a_sync_request(t):
    t.three()
    repairs(t, 9)
    t.seed.commit_checks(TIP, FAILED)
    for pr in (12, 13, 14):
        conflict(t, TIP, head_of(pr))

    assert t.tick() == 0
    assert [t.labels(issue) for issue in (7, 8)] == [NOT_ASKED] * 2
    assert t.labels(9) == ["base-broken", *ASKED]


def test_a_conflicting_pr_whose_issue_waits_on_the_human_gets_none_until_the_label_is_gone(t):
    t.three()
    t.seed.labels(8, "orch:done", "needs-human")
    conflict(t, TIP, head_of(13))

    assert t.tick() == 0
    assert t.labels(8) == ["needs-human", "orch:done"]

    t.seed.labels(8, "orch:done")
    assert t.tick() == 0
    assert t.labels(8) == ASKED


@pytest.mark.parametrize("label", ["orch:sync", "orch:running"])
def test_while_one_pr_s_conflict_is_resolved_the_others_are_batched_and_merged(t, label):
    t.approved(6, 11, label)
    batch = under_test(t)
    t.green(batch)

    assert t.tick() == 0
    assert t.merged(11, 12, 13, 14) == [False, True, True, True]


def test_at_a_batch_size_of_1_a_conflict_is_met_only_in_the_pr_s_own_turn(t):
    t.set("merge-batch", "1")
    t.approved(7, 12)
    t.seed.checks(12, "all", "pending")
    t.behind(8, 13)
    conflict(t, TIP, head_of(13))

    assert t.tick() == 0
    assert t.labels(8) == NOT_ASKED


def test_a_request_that_cannot_be_filed_is_warned_of_and_filed_by_the_next_tick(t, capsys):
    t.behind(8, 13)
    conflict(t, TIP, head_of(13))
    t.seed.fail_times("adapter_issue_relabel", 1, "HTTP 500")

    assert t.tick() == 0
    assert (t.labels(8), t.seed.comments_of(8)) == (NOT_ASKED, [])
    assert capsys.readouterr() == ("", (
        "orch: PR #13: it conflicts with main, but orch:sync could not be added to issue #8: HTTP"
        " 500 - the next tick tries again\n"))

    assert t.tick() == 0
    assert t.labels(8) == ASKED


def test_a_pr_a_session_has_just_resolved_gets_no_second_request(t, capsys):
    t.behind(8, 13)
    conflict(t, TIP, head_of(13))

    class Resolved(TickCountingGh):
        """A GitHub on which a sync session's push lands once the tick has listed
        the approved PRs."""

        def prs_open_labelled(self, label):
            listed = super().prs_open_labelled(label)
            t.seed.pr_head(13, OLDEST)
            return listed

    assert t.tick(gh_class=Resolved) == 0
    assert t.labels(8) == NOT_ASKED
    assert capsys.readouterr() == ("", "")


def test_a_conflict_git_cannot_tell_of_is_warned_of_and_files_nothing(t, capsys):
    batch = under_test(t)
    t.behind(10, 11)
    merge_tree = t.git.merge_tree
    t.git.merge_tree = lambda onto, head: (
        GitFailure(128, "fatal: bad object\n") if head == head_of(11) else merge_tree(onto, head))
    capsys.readouterr()

    assert t.tick() == 0
    assert (t.batches(), t.labels(10)) == ([batch], NOT_ASKED)
    assert capsys.readouterr().err == (
        "orch: PR #11: could not tell whether it conflicts with main: git could not merge PR #11:"
        " fatal: bad object - the next tick tries again\n")


def test_a_base_under_another_clone_s_batch_gets_no_sync_request(t):
    under_test(t)
    t.behind(10, 11)
    conflict(t, TIP, head_of(11))

    t.env["ORCH_HOST_ID"] = "other-host"
    assert t.tick() == 0
    assert t.labels(10) == NOT_ASKED
