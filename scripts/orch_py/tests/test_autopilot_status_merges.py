"""The part merge_queue of the status file, as `orch.sh autopilot tick` and `tick
--queue` leave it: the PRs the watcher merged in the last 24 hours, when the part is
written and what each write leaves alone - run in-process through autopilot.run on
test_autopilot_merge_batch.py's fixture. Each case asserts what a reader of the file
sees. The other parts are test_autopilot_status_file.py's, which this fixture's modules
import."""
from __future__ import annotations

import json
import os

import pytest

from conftest import iso
from orch.git import GitFailure
from test_autopilot_batch_landing import merged_note, unanswered
from test_autopilot_merge_batch import ready, t  # noqa: F401
from test_autopilot_status_file import status
from test_autopilot_tick import NOW, TickCountingGh


def merge(issue, pr, at=NOW, batch=None):
    """The item of PR #<pr> of issue #<issue>, merged at <at>, in the batch PR
    #<batch>."""
    return {"issue": issue, "title": "Widget %d" % pr, "pr": pr, "merged_at": iso(at),
            "batch_pr": batch}


def merged_alone(t):
    """PR #12 of issue #7 approved, up to date and green, so that it is merged with no
    batch."""
    t.approved(7, 12)
    t.seed.pr_title(12, "Widget 12")


# --- what is listed ---------------------------------------------------------------


def test_a_tick_lists_a_pr_it_merged_alone(t):
    merged_alone(t)

    assert t.tick() == 0
    assert status(t)["merge_queue"] == {
        "read_at": iso(NOW), "work": [], "approved": [], "merged": [merge(7, 12)]}


def merges(t):
    """The merges the file lists."""
    return status(t)["merge_queue"]["merged"]


def of_the_batch(batch, at=NOW):
    """The items of PRs #12, #13 and #14, merged at <at> in the batch PR #<batch>."""
    return [merge(issue, pr, at, batch) for issue, pr in ((7, 12), (8, 13), (9, 14))]


def test_a_tick_lists_each_pr_of_a_batch_it_merged_with_the_batch_pr(t, capsys):
    batch = ready(t, capsys)
    t.after(60)

    assert t.tick() == 0
    assert merges(t) == of_the_batch(batch, NOW + 60)


@pytest.mark.parametrize("queue_part_between", [False, True],
                         ids=["the next tick", "a queue part between the two"])
def test_a_batch_merge_with_no_answer_is_listed_by_the_tick_that_finds_it_merged(
        t, capsys, queue_part_between):
    batch = ready(t, capsys)
    assert t.tick(gh_class=unanswered(t, merges=True)) == 0
    assert merges(t) == []
    if queue_part_between:
        t.after(30)
        # Its look finds main settled, so the queue part runs.
        t.put("queue-look", '{"waited": {}, "settling": ["main"], "done": []}\n')
        assert t.tick("--queue") == 0
        assert status(t)["written_at"] == iso(NOW + 30)
        assert merges(t) == []

    t.after(60)
    assert t.tick() == 0
    assert merges(t) == of_the_batch(batch)


def test_a_batch_whose_landing_is_paid_again_is_listed_once(t, capsys):
    batch = ready(t, capsys)
    assert t.tick() == 0

    # The look at whether GitHub shows its PRs as merged is due by then.
    t.after(600)
    assert t.tick() == 0
    assert t.kept("batch-landing") == []
    assert merges(t) == of_the_batch(batch)


def test_a_landing_record_of_an_older_version_lists_nothing_and_is_paid(t, capsys):
    batch = ready(t, capsys)
    assert t.tick(gh_class=unanswered(t, merges=True)) == 0
    record = json.loads(t.text("batch-landing/%d" % batch))
    del record["prs"]
    t.put("batch-landing/%d" % batch, json.dumps(record))

    assert t.tick() == 0
    assert merges(t) == []
    assert [t.seed.pr_comments_of(pr) for pr in (12, 13, 14)] == [[merged_note(batch)]] * 3


DAY = 24 * 3600


@pytest.mark.parametrize("pause", [None, "github-limit"])
def test_a_merge_leaves_the_list_after_24_hours_also_while_a_pause_holds_the_queue(t, pause):
    merged_alone(t)
    assert t.tick() == 0
    if pause:
        t.pause(pause, NOW + DAY + 600)

    t.after(DAY)
    assert t.tick() == 0
    assert merges(t) == [merge(7, 12)]

    t.after(DAY + 1)
    assert t.tick() == 0
    assert merges(t) == []


# --- a tick that does not reach its end, and reads that fail ------------------------


def without_the_queue(t):
    """The file without merge_queue and the time it was written."""
    return {name: value for name, value in status(t).items()
            if name not in ("merge_queue", "written_at")}


def test_a_tick_that_dies_after_its_queue_part_leaves_the_merges(t):
    assert t.tick() == 0
    before = without_the_queue(t)
    merged_alone(t)
    t.seed.fail("adapter_issues_any_labelled_rows", "HTTP 502")

    t.after(60)
    assert t.tick() == 1
    assert (merges(t), status(t)["written_at"]) == ([merge(7, 12, NOW + 60)], iso(NOW + 60))
    assert without_the_queue(t) == before


def test_a_write_after_the_queue_part_that_fails_is_warned_of_and_made_up_for_at_the_end(
        t, capsys):
    merged_alone(t)
    path = t.path("status.json")

    class Unwritable(TickCountingGh):
        """A GitHub during whose merge something takes the status file's place, until
        the flow issues are listed."""

        def pr_merge(self, n, sha):
            os.remove(path)
            os.mkdir(path)
            return super().pr_merge(n, sha)

        def issues_any_labelled_rows(self, *labels):
            os.rmdir(path)
            return super().issues_any_labelled_rows(*labels)

    assert t.tick(gh_class=Unwritable) == 0
    assert capsys.readouterr().err == "orch: could not write the status file %s\n" % path
    assert merges(t) == [merge(7, 12)]


@pytest.mark.parametrize("fail", [
    lambda t: t.seed.fail("adapter_prs_open_labelled", "HTTP 502"),
    lambda t: t.seed.fail("adapter_issues_state_labels", "HTTP 502"),
    lambda t: setattr(t.git, "fetch_prune", lambda *_: GitFailure(1, "fatal: no origin\n")),
], ids=["the approvals", "their issues", "the batch branches"])
def test_a_failed_read_keeps_the_last_data_and_read_time(t, fail):
    merged_alone(t)
    assert t.tick() == 0
    before = status(t)["merge_queue"]
    # So that there are issues to read.
    t.behind(8, 13)
    fail(t)

    t.after(60)
    assert t.tick() == 0
    assert status(t)["merge_queue"] == before


def test_a_failed_first_read_leaves_the_part_out(t):
    t.seed.fail("adapter_prs_open_labelled", "HTTP 502")

    assert t.tick() == 0
    assert "merge_queue" not in status(t)


@pytest.mark.parametrize("change", [
    {"read_at": 5}, {"work": {}}, {"approved": [3]}, {"merged": [{"issue": 7}]},
    {"merged": [dict(merge(7, 12), pr="12")]}, {"merged": [dict(merge(7, 12), merged_at=None)]},
    {"unapproved": []},
], ids=["read_at", "work", "approved", "a merge with no PR", "its PR", "its time", "unapproved"])
def test_a_last_part_of_a_wrong_shape_is_replaced(t, change):
    assert t.tick() == 0
    last = status(t)
    last["merge_queue"].update(change)
    t.put("status.json", json.dumps(last))
    merged_alone(t)

    assert t.tick() == 0
    assert merges(t) == [merge(7, 12)]


# --- between two ticks ------------------------------------------------------------


def waited_for(t):
    """PR #12 of issue #7 approved and waiting for its checks since a tick at NOW, and
    green by now."""
    merged_alone(t)
    t.seed.checks(12, "all", "pending")
    assert t.tick() == 0
    t.seed.checks(12, "all", "green")
    t.after(15)


def test_a_queue_part_between_ticks_rewrites_its_part_and_the_time_alone(t):
    waited_for(t)
    # Another setting and a part from a newer version, neither of them the queue's.
    t.set("cap", "9")
    t.put("status.json", json.dumps(dict(status(t), later={"read_at": iso(NOW)})))
    before = status(t)

    assert t.tick("--queue") == 0
    assert status(t) == dict(before, written_at=iso(NOW + 15), merge_queue={
        "read_at": iso(NOW + 15), "work": [], "approved": [],
        "merged": [merge(7, 12, NOW + 15)]})


@pytest.mark.parametrize("last", [None, '{"format": 1, "written_at": "2026-0',
                                  '{"format": 2, "running": {"items": []}}'],
                         ids=["missing", "cut short", "another format"])
def test_with_no_usable_last_file_it_writes_the_head_and_its_part_alone(t, last):
    waited_for(t)
    os.remove(t.path("status.json"))
    if last is not None:
        t.put("status.json", last)

    assert t.tick("--queue") == 0
    written = status(t)
    assert list(written) == ["format", "written_at", "repo", "version", "cap", "sync_slots",
                             "merge_queue"]
    assert (written["written_at"], written["repo"]) == (iso(NOW + 15), "acme/widgets")
    assert merges(t) == [merge(7, 12, NOW + 15)]


def test_a_look_that_starts_no_queue_part_leaves_the_file_as_it_was(t):
    waited_for(t)
    t.seed.checks(12, "all", "pending")
    before = t.text("status.json")

    assert t.tick("--queue") == 0
    assert t.text("status.json") == before


def test_a_queue_part_that_dies_leaves_the_file_as_it_was(t):
    waited_for(t)
    before = t.text("status.json")

    class Dying(TickCountingGh):
        """A GitHub that merges a PR as the watcher is ended."""

        def pr_merge(self, n, sha):
            super().pr_merge(n, sha)
            raise SystemExit(1)

    assert t.tick("--queue", gh_class=Dying) == 1
    assert t.merged(12) == [True]
    assert t.text("status.json") == before
