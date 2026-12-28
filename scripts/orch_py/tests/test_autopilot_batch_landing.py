"""`orch.sh autopilot tick` after it merged a merge batch: the comment each PR of
the batch gets, the PRs GitHub still shows open although their heads are in the
base, which it leaves alone and closes after ten minutes, and the landing record
that a later tick does the rest from - run in-process through autopilot.run on
test_autopilot_merge_batch.py's fixture, with a base that moves on to the merge.
Each case asserts the PRs' states, comments and labels, the claims and records
left, and the tick's messages."""
from __future__ import annotations

import json

import pytest

from orch.common import rm_rf_or_raise
from orch.gh import GhFailed
from orch.gh_fake import FakeGh
from test_autopilot_merge import LABEL, record_text
from test_autopilot_merge_batch import Batches, ready
from test_autopilot_merge_queue import HOUR, MERGE_COMMIT, OLDEST, TIP, fixture_at_tip
from test_autopilot_session import refuse_replace_onto
from test_autopilot_tick import NOW, TickCountingGh, assert_untouched, head_of


class Landings(Batches):
    """The merge batch fixture on a GitHub that closes the issues of a batch
    merged into main, and shows the PRs <unmarked> open although their heads are in
    their base."""

    def __init__(self, tmp_path, seed, proc, claude_bin):
        super().__init__(tmp_path, seed, proc, claude_bin)
        self.unmarked = set()

    def landed(self, commit):
        """The base of the PRs <commit> holds moved on to MERGE_COMMIT, which holds
        <commit> and all that holds."""
        heads = self.git.merged[commit]
        self.git.merged[MERGE_COMMIT] = [commit, *heads]
        for issue, pr in ((7, 12), (8, 13), (9, 14)):
            if head_of(pr) not in heads:
                continue
            base = self.seed.pr_base_of(pr)
            self.base(MERGE_COMMIT, TIP, name=base)
            if base == "main":
                self.seed.issue(issue, "closed", "orch:done")
            if pr not in self.unmarked:
                self.seed.pr(pr, "merged", "orch/%d-widget" % issue, base)

    def notes(self, pr):
        """The comments on PR #<pr> but for its approval record."""
        return [body for body in self.seed.pr_comments_of(pr) if body != record_text(head_of(pr))]


t = fixture_at_tip(Landings)


def merged_note(batch, base="main"):
    """The comment on a PR that the batch PR #<batch> merged into <base>."""
    return ("<!-- orch:batch-merged %d -->\n"
            "This PR was merged into `%s` in a merge batch: the watcher combined it with other"
            " approved PRs, tested them together in the batch PR #%d and merged that one.\n"
            % (batch, base, batch))


# --- the comment on each PR -------------------------------------------------------


def test_each_pr_of_a_merged_batch_gets_one_comment_that_links_the_batch_pr(t, capsys):
    batch = ready(t, capsys)

    assert t.tick() == 0
    assert [t.notes(pr) for pr in (12, 13, 14)] == [[merged_note(batch)]] * 3
    assert capsys.readouterr().err == ""

    assert t.tick() == 0
    assert [t.notes(pr) for pr in (12, 13, 14)] == [[merged_note(batch)]] * 3


def test_a_comment_that_failed_is_posted_by_a_later_tick(t, capsys):
    batch = ready(t, capsys)
    t.seed.fail_times("adapter_pr_comment", 1, "HTTP 502")

    assert t.tick() == 0
    assert [t.notes(pr) for pr in (12, 13, 14)] == [[], [merged_note(batch)], [merged_note(batch)]]
    assert capsys.readouterr().err == (
        "orch: PR #12: could not say that its batch was merged: HTTP 502 - the next tick tries"
        " again\n")

    assert t.tick() == 0
    assert [t.notes(pr) for pr in (12, 13, 14)] == [[merged_note(batch)]] * 3


def test_a_comment_posted_with_no_answer_is_not_posted_twice(t, capsys):
    batch = ready(t, capsys)

    class Unheard(TickCountingGh):
        """A GitHub that posts each comment and never answers so."""

        def pr_comment(self, n, body):
            super().pr_comment(n, body)
            raise GhFailed("HTTP 502\n")

    assert t.tick(gh_class=Unheard) == 0
    assert t.tick() == 0
    assert [t.notes(pr) for pr in (12, 13, 14)] == [[merged_note(batch)]] * 3


def test_with_merge_batch_set_to_1_after_the_merge_the_comments_left_are_still_posted(t, capsys):
    batch = ready(t, capsys)
    t.seed.fail_times("adapter_pr_comment", 1, "HTTP 502")
    assert t.tick() == 0

    t.set("merge-batch", "1")
    assert t.tick() == 0
    assert t.notes(12) == [merged_note(batch)]


def unanswered(t, merges):
    """A TickCountingGh that never answers a merge, which it <merges> or not."""
    class Unanswered(TickCountingGh):
        def pr_merge(self, n, sha):
            if merges:
                super().pr_merge(n, sha)
                t.landed(sha)
            raise GhFailed("HTTP 502\n")
    return Unanswered


def test_a_merge_with_no_answer_is_left_to_the_next_tick_which_posts_the_comments(t, capsys):
    batch = ready(t, capsys)

    assert t.tick(gh_class=unanswered(t, merges=True)) == 0
    assert [t.notes(pr) for pr in (12, 13, 14)] == [[]] * 3

    assert t.tick() == 0
    assert [t.notes(pr) for pr in (12, 13, 14)] == [[merged_note(batch)]] * 3


def test_a_batch_pr_that_cannot_be_read_keeps_its_record_until_a_later_tick_pays(t, capsys):
    batch = ready(t, capsys)
    t.seed.fail_times("adapter_pr_comment", 1, "HTTP 502")
    assert t.tick() == 0
    record = t.text("batch-landing/%d" % batch)
    capsys.readouterr()

    t.seed.fail("adapter_pr_state_refs", "HTTP 502")
    assert t.tick() == 0
    assert capsys.readouterr().err == (
        "orch: PR #%d: could not tell whether this merge batch was merged: HTTP 502 - the next"
        " tick tries again\n" % batch)
    assert t.text("batch-landing/%d" % batch) == record
    assert t.notes(12) == []

    t.seed.unfail()
    assert t.tick() == 0
    assert t.notes(12) == [merged_note(batch)]


def test_nothing_is_posted_while_a_batch_pr_in_its_base_does_not_show_as_merged(t, capsys):
    batch = ready(t, capsys)
    commit = t.head(batch)

    class Late(TickCountingGh):
        """A GitHub that merges a PR, never answers so and still shows it open."""

        def pr_merge(self, n, sha):
            t.landed(sha)
            raise GhFailed("HTTP 502\n")

    assert t.tick(gh_class=Late) == 0
    capsys.readouterr()
    assert t.tick() == 0
    assert [t.notes(pr) for pr in (12, 13, 14)] == [[]] * 3
    # A batch its base has already is not given up, though that has moved.
    assert (t.seed.pr_state_of(batch), t.seed.pr_comments_of(batch)) == ("OPEN", [])
    assert capsys.readouterr().err == (
        "orch: the merge queue of main waits: it has the head of PR #%d, which GitHub does not"
        " show as merged yet\n" % batch)

    t.seed.pr(batch, "merged", "orch-batch/main", "main")
    t.seed.pr_head(batch, commit)
    assert t.tick() == 0
    assert [t.notes(pr) for pr in (12, 13, 14)] == [[merged_note(batch)]] * 3


def refused(t):
    t.seed.fail_times("adapter_pr_merge", 1,
                      "gh: Merge commits are not allowed on this repository. (HTTP 405)\n")
    return TickCountingGh


@pytest.mark.parametrize("answer", [refused, lambda t: unanswered(t, merges=False)],
                         ids=["refused", "no answer, not merged"])
def test_a_merge_that_did_not_happen_leaves_no_pr_with_a_comment(t, capsys, answer):
    batch = ready(t, capsys)

    assert t.tick(gh_class=answer(t)) == 0
    t.seed.checks(batch, "all", "pending")
    assert t.tick() == 0
    assert t.kept("batch-landing") == []

    # Closed unmerged, as a human ends such a batch.
    t.seed.pr(batch, "closed", "orch-batch/main", "main")
    assert t.tick() == 0
    assert (t.merged(12, 13, 14), [t.notes(pr) for pr in (12, 13, 14)]) == ([False] * 3, [[]] * 3)


def untitled(t, batch):
    """The landing record of the batch PR #<batch> names PR #12 with no title."""
    record = json.loads(t.text("batch-landing/%d" % batch))
    record["prs"][0] = [7, 12, None]
    t.put("batch-landing/%d" % batch, json.dumps(record))


@pytest.mark.parametrize("lose", [
    lambda t, batch: rm_rf_or_raise(t.path("batch-landing")),
    untitled,
], ids=["gone", "a PR with no title"])
def test_a_lost_record_costs_only_the_comments_still_missing(t, capsys, lose):
    batch = ready(t, capsys)
    t.seed.fail_times("adapter_pr_comment", 1, "HTTP 502")
    assert t.tick() == 0

    lose(t, batch)
    assert t.tick() == 0
    assert [t.notes(pr) for pr in (12, 13, 14)] == [[], [merged_note(batch)], [merged_note(batch)]]
    assert t.kept("batch-landing") == []


def test_an_unreadable_record_is_warned_of_and_dropped(t, capsys):
    t.put("batch-landing/50", "{")

    assert t.tick() == 0
    assert capsys.readouterr().err == (
        "orch: could not read the landing record %s: what was owed to the PRs of the batch PR #50"
        " is given up\n" % t.path("batch-landing/50"))
    assert t.kept("batch-landing") == []


def test_a_record_dated_at_no_possible_time_is_warned_of_and_dropped(t, capsys):
    batch = ready(t, capsys)
    assert t.tick(gh_class=unanswered(t, merges=True)) == 0
    record = json.loads(t.text("batch-landing/%d" % batch))
    t.put("batch-landing/%d" % batch, json.dumps({**record, "at": int("9" * 20)}))
    capsys.readouterr()

    assert t.tick() == 0
    assert capsys.readouterr().err == (
        "orch: could not read the landing record %s: what was owed to the PRs of the batch PR #%d"
        " is given up\n" % (t.path("batch-landing/%d" % batch), batch))
    assert t.kept("batch-landing") == []


def test_a_record_that_cannot_be_written_is_warned_of_and_the_batch_merged_and_told(
        t, capsys, monkeypatch):
    batch = ready(t, capsys)
    path = t.path("batch-landing/%d" % batch)
    refuse_replace_onto(monkeypatch, path)

    assert t.tick() == 0
    assert t.merged(12, 13, 14, batch) == [True] * 4
    assert [t.notes(pr) for pr in (12, 13, 14)] == [[merged_note(batch)]] * 3
    # Written before the merge, and again once the comments are posted.
    assert capsys.readouterr().err == (
        "orch: could not write the landing record %s: a PR of the batch PR #%d may get no comment"
        " or stay open\n" % (path, batch)) * 2


def test_records_that_cannot_be_listed_are_warned_of(t, capsys):
    # A file in the folder's place, which holds no names.
    t.put("batch-landing", "")

    assert t.tick() == 0
    assert capsys.readouterr().err == (
        "orch: could not list the landing records in %s: Not a directory - the next tick tries"
        " again\n" % t.path("batch-landing"))


def test_a_record_dated_in_the_future_is_kept_and_the_comments_it_owes_are_posted(t, capsys):
    batch = ready(t, capsys)
    assert t.tick(gh_class=unanswered(t, merges=True)) == 0
    record = json.loads(t.text("batch-landing/%d" % batch))
    t.put("batch-landing/%d" % batch, json.dumps({**record, "at": NOW + HOUR}))
    capsys.readouterr()

    assert t.tick() == 0
    assert [t.notes(pr) for pr in (12, 13, 14)] == [[merged_note(batch)]] * 3
    assert t.kept("batch-landing") == [str(batch)]
    assert capsys.readouterr().err == ""


# --- a PR GitHub still shows open -------------------------------------------------


def still_open(t, base="main"):
    """PRs #12 and #13 merged into <base> in a batch at NOW, both still shown
    open: the batch PR's number."""
    t.base(TIP, name=base)
    for issue, pr in ((7, 12), (8, 13)):
        t.approved(issue, pr, base=base)
    t.unmarked = {12, 13}
    assert t.tick() == 0
    [batch] = t.batches()
    t.green(batch)
    assert t.tick() == 0
    assert t.merged(12, 13, batch) == [False, False, True]
    return batch


def assert_left_as_they_are(t, *prs):
    """Each of <prs> is open and approved, and its issue has no claim, no comment
    and no new label."""
    for pr in prs:
        assert (t.seed.pr_state_of(pr), t.seed.pr_labels_of(pr)) == ("OPEN", [LABEL])
    for issue in (7, 8):
        assert_untouched(t, issue)


@pytest.mark.parametrize("base", ["main", "uat"])
def test_a_pr_of_a_merged_batch_still_shown_open_keeps_its_approval_and_is_left_alone(
        t, capsys, base):
    batch = still_open(t, base)
    capsys.readouterr()

    for seconds in (60, 599):
        t.after(seconds)
        assert t.tick() == 0
        assert_left_as_they_are(t, 12, 13)
    assert t.batches() == [batch]
    assert [t.notes(pr) for pr in (12, 13)] == [[merged_note(batch, base)]] * 2
    assert capsys.readouterr() == ("", "")


def test_one_pr_still_shown_open_is_left_alone_with_merge_batch_at_1(t, capsys):
    still_open(t, "uat")
    t.set("merge-batch", "1")
    capsys.readouterr()

    t.after(60)
    assert t.tick() == 0
    assert_left_as_they_are(t, 12, 13)
    assert capsys.readouterr() == ("", "")


def landing_as_the_queue_is_read(t, issue_state):
    """A TickCountingGh on which another watcher's merge of PRs #12 and #13 lands
    in main once the tick has read their issues' states, <issue_state> by then."""
    t.unmarked = {12, 13}

    class Landing(TickCountingGh):
        def issues_state_labels(self, numbers):
            for issue in (7, 8):
                t.seed.issue(issue, issue_state, "orch:done")
            t.git.merged[MERGE_COMMIT] = [head_of(12), head_of(13)]
            t.base(MERGE_COMMIT, TIP)
            return super().issues_state_labels(numbers)

    return Landing


def test_an_approval_is_not_withdrawn_when_the_merge_lands_as_the_tick_reads_it(t):
    t.behind(7, 12)
    t.behind(8, 13)

    assert t.tick(gh_class=landing_as_the_queue_is_read(t, "closed")) == 0
    assert_left_as_they_are(t, 12, 13)


def test_no_step_is_taken_on_prs_whose_merge_lands_as_the_tick_reads_them(t, capsys):
    t.behind(7, 12)
    t.behind(8, 13)

    assert t.tick(gh_class=landing_as_the_queue_is_read(t, "open")) == 0
    assert_left_as_they_are(t, 12, 13)
    assert t.batches() == []
    assert capsys.readouterr().err == (
        "orch: the merge queue of main waits: it has the head of PR #12, which GitHub does not"
        " show as merged yet\n")


@pytest.mark.parametrize("mergeable", ["MERGEABLE", "CONFLICTING"])
def test_sync_detection_leaves_a_failing_pr_whose_head_is_in_its_base(t, capsys, mergeable):
    still_open(t, "uat")
    t.seed.pr_labels(12)
    t.seed.checks(12, "all", "failing")
    t.seed.pr_mergeable(12, mergeable)
    t.full()
    capsys.readouterr()

    t.after(60)
    assert t.tick() == 0
    assert_untouched(t, 7)
    assert capsys.readouterr().err == ""


# --- its close after ten minutes --------------------------------------------------


def closed_note(batch, pr, base="main"):
    """The comment on PR #<pr>, which the watcher closed after the merge of the
    batch PR #<batch>."""
    return ("<!-- orch:batch-closed %d -->\n"
            "The watcher closes this PR. The batch PR #%d merged it into `%s` at least ten minutes"
            " ago, and its head %s is in `%s`, but GitHub still shows it as open.\n\n"
            "It shows as closed and not as merged now, so its flow does not count as finished, and"
            " its side checkout is yours to remove.\n"
            % (batch, batch, base, head_of(pr), base))


@pytest.mark.parametrize("base", ["main", "uat"])
def test_a_pr_still_open_ten_minutes_after_the_merge_is_closed_with_a_comment(t, capsys, base):
    batch = still_open(t, base)
    # GitHub has marked this one by then.
    FakeGh.pr_merge(t.gh, 13, head_of(13))
    capsys.readouterr()

    t.after(599)
    assert t.tick() == 0
    assert t.seed.pr_state_of(12) == "OPEN"

    t.after(600)
    assert t.tick() == 0
    assert (t.seed.pr_state_of(12), t.seed.pr_state_of(13)) == ("CLOSED", "MERGED")
    assert t.notes(12) == [merged_note(batch, base), closed_note(batch, 12, base)]
    assert t.notes(13) == [merged_note(batch, base)]
    assert t.kept("batch-landing") == []
    assert capsys.readouterr() == (
        "PR #12: closed: PR #%d merged it into %s, and GitHub still showed it as open\n"
        % (batch, base), "")


def test_a_pr_that_gained_a_commit_after_the_merge_is_not_closed(t):
    batch = still_open(t)
    t.seed.pr_head(12, OLDEST)
    t.seed.compared(head_of(12), OLDEST, "ahead", (OLDEST, "More widgets"))

    t.after(600)
    assert t.tick() == 0
    assert (t.seed.pr_state_of(12), t.seed.pr_state_of(13)) == ("OPEN", "CLOSED")
    assert closed_note(batch, 12) not in t.notes(12)
    assert t.kept("batch-landing") == []


@pytest.mark.parametrize("failing, noted", [("adapter_pr_comment", False),
                                            ("adapter_pr_close", True)],
                         ids=["the comment", "the close"])
def test_a_close_that_failed_is_made_by_the_next_tick_with_one_comment(t, capsys, failing, noted):
    batch = still_open(t)
    t.seed.fail_times(failing, 1, "HTTP 502")
    capsys.readouterr()

    t.after(600)
    assert t.tick() == 0
    assert (t.seed.pr_state_of(12), t.seed.pr_state_of(13)) == ("OPEN", "CLOSED")
    assert (closed_note(batch, 12) in t.notes(12)) == noted
    assert capsys.readouterr().err == (
        "orch: PR #12: could not close it, or tell whether it is still open: HTTP 502 - the"
        " next tick tries again\n")

    assert t.tick() == 0
    assert t.seed.pr_state_of(12) == "CLOSED"
    assert t.notes(12) == [merged_note(batch), closed_note(batch, 12)]


def test_a_lost_record_leaves_a_pr_still_open_as_it_is(t):
    batch = still_open(t)
    rm_rf_or_raise(t.path("batch-landing"))

    t.after(600)
    assert t.tick() == 0
    assert_left_as_they_are(t, 12, 13)
    assert t.notes(12) == [merged_note(batch)]
