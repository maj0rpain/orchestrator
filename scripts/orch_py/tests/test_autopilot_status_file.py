"""The status file `orch.sh autopilot tick` leaves in its clone's autopilot
directory, run in-process through autopilot.run on test_autopilot_pickup's
fixture: a FakeGit main checkout under tmp_path, the gh fake on a tmp_path
store, a clock each case may move, and the fake starter. Each case asserts
what a reader of the file sees after a whole tick - its head, and its parts
running, up_next and pauses, each with the time its data was read - and,
where the file could disturb the tick, the tick's exit code and messages."""
from __future__ import annotations

import json
import os

import pytest

from conftest import API_LIMIT, iso, unreadable
from orch.agent import default_plugin_root
from orch.git import Worktree
from orch.plugin_manifest import plugin_version
from test_autopilot_pickup import READY_SPEC, RacedGh, p, ready_spec_line  # noqa: F401
from test_autopilot_tick import NOW, TickCountingGh

CLAIMED = "2026-06-01T11:00:00Z"


def status(p):
    """The status file, parsed."""
    return json.loads(p.text("status.json"))


def items(p, part):
    """The items of <part> in the status file."""
    return status(p)[part]["items"]


def issues(p, part):
    """The issues <part> names, in its order."""
    return [item["issue"] for item in items(p, part)]


def running_session(p, n, title, phase="spec"):
    """Issue #n, titled <title>, at <phase>, whose live session of this clone
    was claimed at CLAIMED: its side checkout's path."""
    side = p.side("running-%d" % n, n, phase)
    p.seed.issue(n, "open", "orch:" + phase, "orch:running")
    p.seed.title(n, title)
    p.seed.claim(n, host="this-host", phase=phase, started=CLAIMED)
    p.wrapping(n)
    return side


def ticket_worktree(p, side, n):
    """Ticket #n's worktree in the side checkout at <side>."""
    p.clone.worktrees.append(Worktree("%s/.orchestrator/worktrees/t%d" % (side, n), None))


# --- the head and running ---------------------------------------------------------


def test_a_tick_leaves_the_repo_the_version_the_cap_and_each_running_issue(p):
    p.set("cap", "5")
    side = running_session(p, 7, "Add the widget", "implement")
    ticket_worktree(p, side, 71)
    ticket_worktree(p, side, 72)
    p.put("logs/7-implement-20260601-105500.log", "an earlier session of the phase\n")
    p.put("logs/7-implement-20260601-110005.log", "")

    assert p.tick() == 0
    assert status(p) == {
        "format": 1,
        "written_at": iso(NOW),
        "repo": "acme/widgets",
        "version": plugin_version(default_plugin_root()),
        "cap": 5,
        "sync_slots": 2,
        "running": {"read_at": iso(NOW), "items": [{
            "issue": 7, "title": "Add the widget", "phase": "implement",
            "started_at": CLAIMED, "log": "7-implement-20260601-110005.log", "alive": True,
            "tickets": [71, 72]}]},
        "up_next": {"read_at": iso(NOW), "items": []},
        "pauses": {"read_at": iso(NOW), "items": []},
    }


def test_a_session_with_no_log_yet_names_none_whatever_an_earlier_session_left(p):
    running_session(p, 7, "Add the widget")
    p.put("logs/7-spec-20260601-105500.log", "")

    assert p.tick() == 0
    [item] = items(p, "running")
    assert (item["log"], item["alive"], item["tickets"]) == (None, True, [])


def test_another_clone_s_claim_is_running_with_nothing_known_of_its_process(p):
    p.seed.issue(6, "open", "orch:spec", "orch:running")
    p.seed.title(6, "Elsewhere")
    p.seed.claim(6, host="otherhost", phase="spec", started=CLAIMED)

    assert p.tick() == 0
    assert items(p, "running") == [{
        "issue": 6, "title": "Elsewhere", "phase": "spec", "started_at": CLAIMED, "log": None,
        "alive": None, "tickets": []}]


def test_a_claim_whose_process_is_gone_stays_running_until_its_stop_lands(p):
    p.seed.issue(5, "open", "orch:spec", "orch:running")
    p.claim(5)
    p.seed.fail_times("adapter_issue_relabel", 1, "HTTP 500 relabel")

    assert p.tick() == 0
    assert [(item["issue"], item["alive"]) for item in items(p, "running")] == [(5, False)]

    assert p.tick() == 0
    assert items(p, "running") == []


def test_logs_that_cannot_be_opened_change_nothing_in_the_file(p):
    running_session(p, 7, "Add the widget")
    os.makedirs(p.path("logs"))
    # Opening the log fails for any user, root included.
    os.symlink("gone", p.path("logs", "7-spec-20260601-110005.log"))

    assert p.tick() == 0
    assert [item["log"] for item in items(p, "running")] == ["7-spec-20260601-110005.log"]


def test_checkouts_that_cannot_be_read_are_warned_of_and_running_keeps_its_last_data(p, capsys):
    running_session(p, 7, "Add the widget")
    assert p.tick() == 0
    before = status(p)["running"]
    p.git.seed("worktree_list", answer=None)
    p.clock = lambda: NOW + 60
    capsys.readouterr()

    assert p.tick() == 0
    assert capsys.readouterr().err == (
        "orch: the status file keeps its last running issues: could not read the checkouts\n")
    assert status(p)["running"] == before


# --- up next ----------------------------------------------------------------------


def next_item(n, title, phase, reason, *blockers):
    return {"issue": n, "title": title, "phase": phase, "reason": reason,
            "blockers": list(blockers)}


def test_up_next_has_the_ranked_issues_in_order_then_the_blocked_each_with_its_reason(p):
    p.issue(9, "Spec nine")
    p.issue(8, "Spec eight")
    p.flowing(30, "review", "orch:review", "ready-for-agent")
    p.seed.title(30, "Review thirty")
    p.wrapping(30)
    p.issue(4, "Blocked four", "orch:review", "ready-for-agent")
    p.issue(3, "Blocked three")
    p.seed.issue(2, "open")
    p.seed.issue(1, "closed", reason="completed")
    p.seed.blocked_by(4, 2)
    p.seed.blocked_by(3, 1, 2)
    p.seed.foreign_blocker(3, "other-owner/other-repo", 12)
    p.set("cap", "1")

    assert p.tick() == 0
    assert p.runs() == ["8"]
    assert items(p, "up_next") == [
        next_item(30, "Review thirty", "review", "ending"),
        next_item(9, "Spec nine", "spec", "no-place"),
        next_item(3, "Blocked three", "spec", "blocked", "#2", "other-owner/other-repo#12"),
        next_item(4, "Blocked four", "review", "blocked", "#2")]
    # The one just started is running, its log not known yet.
    assert items(p, "running") == [{
        "issue": 8, "title": "Spec eight", "phase": "spec", "started_at": iso(NOW), "log": None,
        "alive": True, "tickets": []}]


def test_a_sync_request_past_the_sync_slots_waits_for_a_place_as_sync(p):
    p.side("sync-31", 31, "done")
    p.seed.issue(31, "open", "orch:done", "orch:sync")
    p.seed.title(31, "Sync me")
    p.set("cap", "1")
    p.claim(90, host="otherhost")

    assert p.tick() == 0
    assert items(p, "up_next") == [next_item(31, "Sync me", "sync", "no-place")]


def test_an_issue_with_a_claim_is_not_up_next(p):
    p.issue(7, "Held seven")
    p.claim(7, host="otherhost")
    p.set("cap", "1")

    assert p.tick() == 0
    assert (issues(p, "running"), issues(p, "up_next")) == ([7], [])


def test_an_issue_changed_since_the_listing_is_left_out(p):
    p.issue(47, "Late")
    p.seed.lag("adapter_issues_any_labelled_rows", 1, ready_spec_line(47))
    p.seed.issue(47, "open", "needs-human", *READY_SPEC)

    assert p.tick() == 0
    assert (issues(p, "running"), issues(p, "up_next")) == ([], [])


def test_an_issue_another_watcher_claimed_first_is_left_out_until_the_next_tick(p):
    p.issue(7, "Raced seven")

    assert p.tick(gh_class=RacedGh) == 0
    assert (issues(p, "running"), issues(p, "up_next")) == ([], [])

    assert p.tick() == 0
    assert (issues(p, "running"), issues(p, "up_next")) == ([7], [])


def test_an_issue_whose_pickup_was_stopped_is_neither_running_nor_next(p):
    p.issue(7, "Refused seven")
    p.children.fails["init"] = "orch: not ready\n"

    assert p.tick() == 0
    assert p.labels(7) == ["needs-human", *READY_SPEC]
    assert (issues(p, "running"), issues(p, "up_next")) == ([], [])


def test_an_issue_whose_pickup_s_stop_failed_is_running_with_no_live_process(p):
    p.issue(7, "Stuck seven")
    p.children.fails["init"] = "orch: not ready\n"
    p.seed.fail("adapter_issue_relabel", "HTTP 500 relabel")

    assert p.tick() == 0
    assert [(item["issue"], item["alive"]) for item in items(p, "running")] == [(7, False)]
    assert issues(p, "up_next") == []


# --- pauses, and the ticks they end early -------------------------------------------


def busy_tick(p):
    """A tick at NOW that leaves #7 running, #8 waiting for a place and #9
    for its blocker: the file's parts, and the clock moved on a minute."""
    running_session(p, 7, "Running seven")
    p.issue(8, "Next eight")
    p.issue(9, "Blocked nine")
    p.seed.issue(2, "open")
    p.seed.blocked_by(9, 2)
    p.set("cap", "1")
    assert p.tick() == 0
    p.clock = lambda: NOW + 60
    return status(p)


PAUSED_NEXT = [next_item(8, "Next eight", "spec", "pause"),
               next_item(9, "Blocked nine", "spec", "pause")]


@pytest.mark.parametrize("name, kind", [("limit", "usage"), ("github-early-core", "early"),
                                        ("github-early-graphql", "early")])
def test_under_a_usage_or_early_pause_running_is_read_anew_and_the_last_listing_kept(
        p, name, kind):
    busy_tick(p)
    p.pause(name, NOW + 600)
    p.claim(6, host="otherhost")

    assert p.tick() == 0
    after = status(p)
    assert after["written_at"] == iso(NOW + 60)
    assert after["running"]["read_at"] == iso(NOW + 60)
    assert [(item["issue"], item["title"]) for item in items(p, "running")] == [
        (6, None), (7, "Running seven")]
    assert after["up_next"] == {"read_at": iso(NOW), "items": PAUSED_NEXT}
    assert after["pauses"] == {"read_at": iso(NOW + 60),
                               "items": [{"kind": kind, "until": iso(NOW + 600)}]}


def test_under_a_github_pause_running_and_the_last_listing_are_kept_and_every_pause_named(p):
    before = busy_tick(p)
    p.pause("github-limit", NOW + 600)
    p.pause("limit", NOW + 7200)
    p.pause("github-early-core", NOW + 900)

    assert p.tick() == 0
    after = status(p)
    assert after["written_at"] == iso(NOW + 60)
    assert after["running"] == before["running"]
    assert after["up_next"] == {"read_at": iso(NOW), "items": PAUSED_NEXT}
    assert items(p, "pauses") == [{"kind": "usage", "until": iso(NOW + 7200)},
                                  {"kind": "github", "until": iso(NOW + 600)},
                                  {"kind": "early", "until": iso(NOW + 900)}]


def test_a_paused_first_tick_takes_a_running_sync_s_title_from_the_done_listing(p):
    p.seed.issue(31, "open", "orch:done", "orch:sync", "orch:running")
    p.seed.title(31, "Sync me")
    p.claim(31, host="otherhost", phase="sync")
    p.pause("limit", NOW + 600)

    assert p.tick() == 0
    assert [(item["title"], item["phase"]) for item in items(p, "running")] == [
        ("Sync me", "sync")]


def test_an_issue_claimed_since_the_last_listing_leaves_it_under_a_pause(p):
    busy_tick(p)
    p.pause("limit", NOW + 600)
    p.claim(8, host="otherhost")

    assert p.tick() == 0
    assert (issues(p, "running"), issues(p, "up_next")) == ([7, 8], [9])


def test_the_first_tick_after_a_pause_gives_each_issue_its_own_reason_again(p):
    busy_tick(p)
    p.pause("limit", NOW + 60)
    p.clock = lambda: NOW + 30
    assert p.tick() == 0
    p.clock = lambda: NOW + 60

    assert p.tick() == 0
    assert items(p, "up_next") == [next_item(8, "Next eight", "spec", "no-place"),
                                   next_item(9, "Blocked nine", "spec", "blocked", "#2")]
    assert items(p, "pauses") == []


def test_parts_never_read_are_left_out_of_a_paused_first_tick(p):
    p.pause("github-limit", NOW + 600)

    assert p.tick() == 0
    assert "running" not in status(p) and "up_next" not in status(p)
    assert items(p, "pauses") == [{"kind": "github", "until": iso(NOW + 600)}]


def test_a_pickup_that_meets_a_github_limit_leaves_its_issue_next_under_the_pause(p):
    p.issue(7, "Limited seven")
    p.issue(8, "Next eight")
    p.seed.fail_times("adapter_issue_comment", 1, API_LIMIT)

    assert p.tick() == 0
    assert items(p, "running") == []
    assert items(p, "up_next") == [next_item(7, "Limited seven", "spec", "pause"),
                                   next_item(8, "Next eight", "spec", "pause")]
    assert [item["kind"] for item in items(p, "pauses")] == ["github"]


def test_stale_cleanup_that_meets_a_github_limit_still_writes_the_file(p):
    busy_tick(p)
    p.seed.issue(5, "open", "orch:spec", "orch:running")
    p.claim(5)
    p.seed.fail_times("adapter_issue_relabel", 1, API_LIMIT)

    assert p.tick() == 0
    after = status(p)
    assert (issues(p, "running"), after["running"]["read_at"]) == ([5, 7], iso(NOW + 60))
    assert after["up_next"] == {"read_at": iso(NOW), "items": PAUSED_NEXT}


def test_a_github_pause_over_an_hour_ahead_is_named_as_it_is_cut(p):
    p.pause("github-limit", NOW + 7200)

    assert p.tick() == 0
    assert items(p, "pauses") == [{"kind": "github", "until": iso(NOW + 3600)}]


def test_an_early_pause_a_reserve_of_0_turns_off_is_not_named(p):
    p.set("github-reserve", "0")
    p.pause("github-early-core", NOW + 600)

    assert p.tick() == 0
    assert items(p, "pauses") == []


def test_a_pause_file_that_cannot_be_read_is_warned_of_and_pauses_keep_their_last_data(
        p, capsys, monkeypatch):
    before = busy_tick(p)
    p.pause("github-limit", NOW + 600)
    p.pause("limit", NOW + 600)
    unreadable(monkeypatch, p.path("limit"))
    capsys.readouterr()

    assert p.tick() == 0
    assert capsys.readouterr().err.endswith(
        "orch: the status file keeps its last pauses: could not read %s\n" % p.path("limit"))
    assert status(p)["pauses"] == before["pauses"]


# --- the write at the start ---------------------------------------------------------


def test_a_tick_that_dies_midway_leaves_the_last_parts_and_a_renewed_time(p):
    before = busy_tick(p)
    p.seed.fail("adapter_issues_any_labelled_rows", "HTTP 502")

    assert p.tick() == 1
    assert status(p) == dict(before, written_at=iso(NOW + 60))


@pytest.mark.parametrize("last", [
    None, '{"format": 1, "written_at": "2026-0', "[]", '{"format": 2, "running": {}}',
    '{"format": 1, "running": [], "up_next": {"items": [{"issue": []}]}}',
], ids=["missing", "cut-short", "not-an-object", "another-format", "malformed-parts"])
def test_a_tick_that_dies_over_no_usable_last_file_leaves_the_parts_out(p, last):
    if last is not None:
        p.put("status.json", last)
    p.seed.fail("adapter_claim_list", "HTTP 502")

    assert p.tick() == 1
    assert list(status(p)) == ["format", "written_at", "repo", "version", "cap", "sync_slots"]
    assert status(p)["written_at"] == iso(NOW)


def test_a_last_file_that_cannot_be_read_is_replaced(p, monkeypatch):
    busy_tick(p)
    unreadable(monkeypatch, p.path("status.json"))
    p.pause("github-limit", NOW + 600)

    assert p.tick() == 0
    assert "running" not in status(p) and "up_next" not in status(p)


# --- what the file never changes ------------------------------------------------------


@pytest.mark.parametrize("failing, code", [(None, 0), ("adapter_issues_any_labelled_rows", 1)],
                         ids=["whole-tick", "dying-tick"])
def test_a_file_that_cannot_be_written_is_warned_of_and_the_tick_goes_on(
        p, capsys, failing, code):
    p.issue(7, "Issue seven")
    os.makedirs(p.path("status.json"))
    if failing:
        p.seed.fail(failing, "HTTP 502")

    assert p.tick() == code
    assert "orch: could not write the status file %s\n" % p.path("status.json") in (
        capsys.readouterr().err)
    assert p.runs() == ([] if failing else ["7"])


class OperationsGh(TickCountingGh):
    """The gh fake, keeping the name of each GitHub operation it is asked
    for, but the quota read, which costs none."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.operations = []

    def _failing(self, operation, compound=False):
        self.operations.append(operation)
        super()._failing(operation, compound)


def test_a_tick_makes_no_github_read_for_the_file(p):
    busy_tick(p)

    assert p.tick(gh_class=OperationsGh) == 0
    assert p.gh.operations == ["adapter_claim_list", "adapter_issues_labelled_rows",
                               "adapter_issues_any_labelled_rows"]
