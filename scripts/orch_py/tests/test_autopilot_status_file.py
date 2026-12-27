"""The status file `orch.sh autopilot tick` leaves in its clone's autopilot
directory, run in-process through autopilot.run on test_autopilot_pickup's
fixture: a FakeGit main checkout under tmp_path, the gh fake on a tmp_path
store, a clock each case may move, and the fake starter. Each case asserts
what a reader of the file sees after a whole tick - its head, and its parts
running, needs_human, up_next and pauses, each with the time its data was
read, the part merge_queue being test_autopilot_status_merges.py's - and, where the file could disturb the tick, the tick's exit code and
messages, with the GitHub reads made for the file alone counted."""
from __future__ import annotations

import json
import os

import pytest

from conftest import API_LIMIT, fake, iso, marker_of, unreadable
from orch.agent import default_plugin_root
from orch.gh import GhFailed
from orch.git import Worktree
from orch.plugin_manifest import plugin_version
from orch.standing import claims_read_or_die
from test_autopilot_pickup import READY_SPEC, RacedGh, p, ready_spec_line  # noqa: F401
from test_autopilot_questions import question_of, url_of
from test_autopilot_tick import NOW, TickCountingGh, unreadable_pause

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


def assert_running_as_on_origin(p, *held):
    """running lists the claims on origin, those on the issues <held>, each once with its
    phase and its start there."""
    claims = [(int(claim.issue), claim.phase, claim.started)
              for claim in claims_read_or_die(fake(p.seed))]
    assert [issue for issue, _, _ in claims] == list(held)
    assert [(item["issue"], item["phase"], item["started_at"])
            for item in items(p, "running")] == claims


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
        "needs_human": {"read_at": iso(NOW), "items": [], "seen": {}},
        "up_next": {"read_at": iso(NOW), "items": []},
        "pauses": {"read_at": iso(NOW), "items": []},
        "merge_queue": {"read_at": iso(NOW), "work": [], "approved": [], "merged": [],
                        "unapproved": {"read_at": iso(NOW), "items": []}},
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


class OperationsGh(TickCountingGh):
    """The gh fake, keeping the name of each GitHub operation it is asked
    for, but the quota read, which costs none."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.operations = []

    def _failing(self, operation, compound=False):
        self.operations.append(operation)
        super()._failing(operation, compound)


# The operations of a reading of a base branch's own CI.
BASE_CI_READS = {"adapter_commits_with_checks", "adapter_commit_checks"}

# What a tick that starts nothing asks GitHub for: the claims, the done and the
# needs-human issues, the open base-broken issues, the PRs approved for merging,
# and the flow issues.
IDLE_OPERATIONS = ["adapter_claim_list", "adapter_issues_labelled_rows",
                   "adapter_issues_labelled_rows", "adapter_issues_labelled_authored",
                   "adapter_prs_open_labelled", "adapter_issues_any_labelled_rows"]


# --- needs the human ----------------------------------------------------------------

ISSUE_URL = "https://github.com/o/r/issues/%d"
ASKED = "2026-05-31T08:00:00Z"
ANSWERED = "2026-05-31T09:00:00Z"


def needing(p, n, title, *labels):
    """Issue #n, open, titled <title>, carrying needs-human and <labels>, at
    spec when none."""
    p.seed.issue(n, "open", "needs-human", *(labels or ["orch:spec"]))
    p.seed.title(n, title)


def human_item(n, title, phase, kind, url, commented_at):
    return {"issue": n, "title": title, "phase": phase, "kind": kind, "url": url,
            "commented_at": commented_at}


def test_needs_human_lists_each_question_reply_and_stop_with_its_comment(p):
    needing(p, 11, "Asked eleven")
    p.seed.comment(11, "o", ASKED, question_of("spec"))
    needing(p, 12, "Answered twelve", "orch:review")
    p.seed.comment(12, "o", ASKED, question_of("implement"))
    p.seed.comment(12, "h", ANSWERED, "1: A")
    needing(p, 13, "Stopped thirteen", "orch:review")
    p.seed.comment(13, "o", ASKED, question_of("review"))
    p.seed.comment(13, "o", ANSWERED, marker_of("failure", "review") + "\nx")
    needing(p, 14, "Failed sync fourteen", "orch:done")
    p.seed.comment(14, "o", ASKED, marker_of("failure", "sync") + "\nx")
    needing(p, 15, "Set aside fifteen", "orch:done")
    p.seed.comment(15, "o", ASKED, marker_of("failure", "merge") + "\nx")

    assert p.tick() == 0
    assert status(p)["needs_human"]["read_at"] == iso(NOW)
    assert items(p, "needs_human") == [
        human_item(11, "Asked eleven", "spec", "question", url_of(11, 1), ASKED),
        human_item(12, "Answered twelve", "implement", "replied", url_of(12, 1), ASKED),
        human_item(13, "Stopped thirteen", "review", "stop", url_of(13, 2), ANSWERED),
        human_item(14, "Failed sync fourteen", "sync", "stop", url_of(14, 1), ASKED),
        human_item(15, "Set aside fifteen", "merge", "stop", url_of(15, 1), ASKED)]


def test_a_stop_with_no_comment_links_to_its_issue_and_has_no_time(p):
    needing(p, 11, "Bare eleven", "orch:implement")
    needing(p, 12, "Bare sync twelve", "orch:done", "orch:sync")

    assert p.tick() == 0
    assert items(p, "needs_human") == [
        human_item(11, "Bare eleven", "implement", "stop", ISSUE_URL % 11, None),
        human_item(12, "Bare sync twelve", "sync", "stop", ISSUE_URL % 12, None)]


def test_an_issue_the_questions_verb_does_not_list_is_left_out(p):
    needing(p, 11, "No flow eleven", "ready-for-agent")
    needing(p, 12, "Done twelve", "orch:done")
    p.seed.comment(12, "o", ASKED, marker_of("failure", "review") + "\nx")

    assert p.tick() == 0
    assert items(p, "needs_human") == []


def test_only_a_changed_issue_s_comments_are_read_again(p):
    p.unwatched()
    needing(p, 11, "Asked eleven")
    p.seed.comment(11, "o", ASKED, question_of("spec"))
    needing(p, 12, "Bare twelve")
    assert p.tick() == 0
    assert p.seed.comment_reads() == 2
    before = status(p)["needs_human"]

    p.clock = lambda: NOW + 60
    assert p.tick(gh_class=OperationsGh) == 0
    assert p.gh.operations == IDLE_OPERATIONS
    assert status(p)["needs_human"] == dict(before, read_at=iso(NOW + 60))

    p.seed.comment(11, "h", ANSWERED, "1: A")
    assert p.tick(gh_class=OperationsGh) == 0
    assert sorted(p.gh.operations) == sorted([*IDLE_OPERATIONS, "adapter_issue_comments"])
    assert items(p, "needs_human") == [
        human_item(11, "Asked eleven", "spec", "replied", url_of(11, 1), ASKED),
        human_item(12, "Bare twelve", "spec", "stop", ISSUE_URL % 12, None)]


def test_an_unchanged_issue_left_out_is_not_read_again_either(p):
    needing(p, 12, "Done twelve", "orch:done")
    assert p.tick() == 0
    assert p.tick() == 0
    assert (p.seed.comment_reads(), items(p, "needs_human")) == (1, [])


def test_an_issue_that_no_longer_needs_the_human_leaves_the_list(p):
    needing(p, 11, "Asked eleven")
    assert p.tick() == 0
    p.seed.labels(11, "orch:spec")

    assert p.tick() == 0
    assert items(p, "needs_human") == []


COMMENTS_FAILED = ("orch: could not read the comments of issue #%d for the status file: HTTP 502"
                   " - it keeps what it last had\n")


def test_an_issue_never_read_is_of_unknown_kind_until_a_later_tick_s_read_works(p, capsys):
    needing(p, 11, "Asked eleven", "orch:review")
    p.seed.comment(11, "o", ASKED, question_of("implement"))
    needing(p, 12, "Failed sync twelve", "orch:done", "orch:sync")
    p.seed.fail_times("adapter_issue_comments", 4, "HTTP 502")
    unknown = [human_item(11, "Asked eleven", "review", "unknown", ISSUE_URL % 11, None),
               human_item(12, "Failed sync twelve", "sync", "unknown", ISSUE_URL % 12, None)]

    for _ in range(2):
        assert p.tick() == 0
        assert capsys.readouterr().err == COMMENTS_FAILED % 11 + COMMENTS_FAILED % 12
        assert items(p, "needs_human") == unknown

    assert p.tick() == 0
    assert items(p, "needs_human") == [
        human_item(11, "Asked eleven", "implement", "question", url_of(11, 1), ASKED),
        human_item(12, "Failed sync twelve", "sync", "stop", ISSUE_URL % 12, None)]


def test_a_failed_read_of_a_changed_issue_keeps_its_last_data_and_is_made_again(p):
    needing(p, 11, "Asked eleven")
    p.seed.comment(11, "o", ASKED, question_of("spec"))
    assert p.tick() == 0
    p.seed.comment(11, "h", ANSWERED, "1: A")
    p.seed.title(11, "Renamed eleven")
    p.seed.fail_times("adapter_issue_comments", 1, "HTTP 502")

    assert p.tick() == 0
    assert items(p, "needs_human") == [
        human_item(11, "Renamed eleven", "spec", "question", url_of(11, 1), ASKED)]

    assert p.tick() == 0
    assert items(p, "needs_human") == [
        human_item(11, "Renamed eleven", "spec", "replied", url_of(11, 1), ASKED)]


@pytest.mark.parametrize("labels, listed", [
    (["orch:done"], []),
    (["orch:review"], [human_item(12, "Twelve", "review", "unknown", ISSUE_URL % 12, None)]),
], ids=["still-done", "in-a-phase-since"])
def test_a_failed_read_keeps_an_issue_left_out_unless_its_labels_say_it_waits(p, labels, listed):
    needing(p, 12, "Twelve", "orch:done")
    assert p.tick() == 0
    p.seed.issue(12, "open", "needs-human", *labels)
    p.seed.title(12, "Twelve")
    p.seed.comment(12, "h", ANSWERED, "a note")
    p.seed.fail("adapter_issue_comments", "HTTP 502")

    assert p.tick() == 0
    assert items(p, "needs_human") == listed


class NeedsHumanFails(TickCountingGh):
    """The counting gh fake, its listing of the needs-human issues alone
    failing with <stderr>."""

    stderr = "HTTP 502"

    def issues_labelled_rows(self, *labels):
        if labels == ("needs-human",):
            self.limits.run(self._refuse)
        return super().issues_labelled_rows(*labels)

    def _refuse(self):
        raise GhFailed(self.stderr)


class NeedsHumanLimited(NeedsHumanFails):
    stderr = API_LIMIT


def test_a_failed_listing_is_warned_of_and_keeps_the_last_data(p, capsys):
    p.issue(7, "Next seven")
    needing(p, 11, "Asked eleven")
    assert p.tick() == 0
    before = status(p)["needs_human"]
    p.clock = lambda: NOW + 60
    capsys.readouterr()

    assert p.tick(gh_class=NeedsHumanFails) == 0
    assert capsys.readouterr().err == (
        "orch: could not list the issues labelled needs-human for the status file: HTTP 502"
        " - it keeps the last ones\n")
    assert status(p)["needs_human"] == before
    assert status(p)["up_next"]["read_at"] == iso(NOW + 60)


def test_a_failed_first_listing_leaves_the_part_out(p):
    assert p.tick(gh_class=NeedsHumanFails) == 0
    assert "needs_human" not in status(p)


def replied_since_last_tick(p):
    """A tick at NOW that finds issue #11 with its question open, which the human then
    answers: the needs_human part it leaves, and the clock moved on a minute."""
    needing(p, 11, "Asked eleven")
    p.seed.comment(11, "o", ASKED, question_of("spec"))
    assert p.tick() == 0
    p.seed.comment(11, "h", ANSWERED, "1: A")
    p.clock = lambda: NOW + 60
    return status(p)["needs_human"]


@pytest.mark.parametrize("name, read_anew", [
    ("limit", True), ("github-limit", False), ("github-early-core", False),
    ("github-early-graphql", False)])
def test_needs_human_is_read_anew_under_a_usage_pause_and_under_no_other(p, name, read_anew):
    before = replied_since_last_tick(p)
    p.pause(name, NOW + 600)

    assert p.tick() == 0
    if read_anew:
        assert status(p)["needs_human"]["read_at"] == iso(NOW + 60)
        assert [item["kind"] for item in items(p, "needs_human")] == ["replied"]
    else:
        assert status(p)["needs_human"] == before
        assert p.seed.comment_reads() == 1


def test_under_a_usage_and_an_early_pause_no_read_is_made_for_the_file(p):
    p.pause("limit", NOW + 600)
    p.pause("github-early-core", NOW + 600)

    assert p.tick(gh_class=OperationsGh) == 0
    assert p.gh.operations == ["adapter_claim_list", "adapter_issues_labelled_rows"]


KEEPS_NEEDS_HUMAN = "the status file keeps its last needs-human issues"
KEEPS_PAUSES = "orch: the status file keeps its last pauses: could not read %s\n"


def test_an_early_pause_file_that_cannot_be_read_ends_the_tick_before_the_merge_queue(
        p, capsys, monkeypatch):
    # A usage pause does not hold the merge queue, so the tick needs to know
    # whether an early pause does.
    p.pause("limit", NOW + 600)
    core = unreadable_pause(p, monkeypatch, "github-early-core")

    assert p.tick() == 1
    assert "needs_human" not in status(p)
    assert capsys.readouterr().err == (
        "orch: {0}: could not read {1}\n"
        "orch: could not read {1}\n".format(KEEPS_NEEDS_HUMAN, core))


def test_a_usage_pause_file_that_cannot_be_read_does_not_hold_the_needs_human_read(
        p, capsys, monkeypatch):
    before = replied_since_last_tick(p)
    limit = unreadable_pause(p, monkeypatch, "limit")
    capsys.readouterr()

    assert p.tick(gh_class=OperationsGh) == 1
    assert p.gh.operations == ["adapter_claim_list", "adapter_issues_labelled_rows",
                               "adapter_issues_labelled_rows", "adapter_issue_comments"]
    assert capsys.readouterr().err == "orch: could not read %s\n" % limit
    assert status(p)["needs_human"] == before


def test_under_an_early_pause_the_other_pool_s_unreadable_file_is_not_warned_of_for_needs_human(
        p, capsys, monkeypatch):
    before = replied_since_last_tick(p)
    p.pause("github-early-core", NOW + 600)
    graphql = unreadable_pause(p, monkeypatch, "github-early-graphql")
    capsys.readouterr()

    assert p.tick(gh_class=OperationsGh) == 0
    assert p.gh.operations == ["adapter_claim_list", "adapter_issues_labelled_rows"]
    err = capsys.readouterr().err
    assert KEEPS_NEEDS_HUMAN not in err
    assert KEEPS_PAUSES % graphql in err
    assert status(p)["needs_human"] == before


def test_under_an_early_pause_an_unreadable_usage_pause_file_is_named_once_as_the_tick_dies(
        p, capsys, monkeypatch):
    p.pause("github-early-core", NOW + 600)
    limit = unreadable_pause(p, monkeypatch, "limit")

    assert p.tick(gh_class=OperationsGh) == 1
    assert p.gh.operations == ["adapter_claim_list", "adapter_issues_labelled_rows"]
    assert capsys.readouterr().err == "orch: could not read %s\n" % limit


def test_a_done_read_that_meets_a_github_limit_warns_of_no_usage_pause_file_for_needs_human(
        p, capsys, monkeypatch):
    unreadable_pause(p, monkeypatch, "limit")
    p.seed.fail_times("adapter_issues_labelled_rows", 1, API_LIMIT)

    assert p.tick() == 0
    assert KEEPS_NEEDS_HUMAN not in capsys.readouterr().err


def test_a_needs_human_listing_that_meets_a_github_limit_ends_the_tick_before_the_usage_check(
        p, capsys, monkeypatch):
    before = busy_tick(p)
    limit = unreadable_pause(p, monkeypatch, "limit")
    capsys.readouterr()

    assert p.tick(gh_class=NeedsHumanLimited) == 0
    assert KEEPS_PAUSES % limit in capsys.readouterr().err
    after = status(p)
    assert after["up_next"] == {"read_at": iso(NOW), "items": PAUSED_NEXT}
    assert after["pauses"] == before["pauses"]


def test_a_done_read_that_meets_a_github_limit_leaves_no_read_for_the_file(p):
    p.seed.fail_times("adapter_issues_labelled_rows", 1, API_LIMIT)

    assert p.tick(gh_class=OperationsGh) == 0
    assert p.gh.operations == ["adapter_claim_list", "adapter_issues_labelled_rows"]


def test_a_listing_that_meets_a_github_limit_records_the_pause_and_ends_the_tick(p):
    before = busy_tick(p)
    # Housekeeping is due: a tick that went on would run it.
    p.stamp(None)

    assert p.tick(gh_class=NeedsHumanLimited) == 0
    assert p.text("github-limit") is not None
    after = status(p)
    assert after["needs_human"] == before["needs_human"]
    assert after["up_next"] == {"read_at": iso(NOW), "items": PAUSED_NEXT}
    assert [item["kind"] for item in items(p, "pauses")] == ["github"]
    assert p.text("housekeeping") is None


def test_a_comment_read_that_meets_a_github_limit_records_the_pause_and_is_the_last(p):
    needing(p, 11, "Asked eleven")
    needing(p, 12, "Asked twelve")
    p.seed.fail_times("adapter_issue_comments", 1, API_LIMIT)

    assert p.tick() == 0
    assert p.seed.comment_reads() == 1
    assert [(item["issue"], item["kind"]) for item in items(p, "needs_human")] == [
        (11, "unknown"), (12, "unknown")]
    assert [item["kind"] for item in items(p, "pauses")] == ["github"]
    assert "up_next" not in status(p)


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


def test_an_issue_the_tick_picks_up_started_when_its_claim_on_origin_says(p):
    p.issue(7, "Picked up seven")
    p.ticking()

    assert p.tick() == 0
    assert_running_as_on_origin(p, 7)


def test_a_sync_request_past_the_sync_slots_waits_for_a_place_as_sync(p):
    p.side("sync-31", 31, "done")
    p.seed.issue(31, "open", "orch:done", "orch:sync")
    p.seed.title(31, "Sync me")
    p.full()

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


@pytest.mark.parametrize("early_ends", [
    {"core": NOW + 900}, {"core": NOW + 900, "graphql": NOW + 800},
], ids=["one-early-pause", "both-early-pauses-core-first"])
def test_under_a_github_pause_running_and_the_last_listing_are_kept_and_every_pause_named(
        p, early_ends):
    before = busy_tick(p)
    p.pause("github-limit", NOW + 600)
    p.pause("limit", NOW + 7200)
    for pool, end in early_ends.items():
        p.pause("github-early-" + pool, end)

    assert p.tick() == 0
    after = status(p)
    assert after["written_at"] == iso(NOW + 60)
    assert after["running"] == before["running"]
    assert after["up_next"] == {"read_at": iso(NOW), "items": PAUSED_NEXT}
    assert items(p, "pauses") == [{"kind": "usage", "until": iso(NOW + 7200)},
                                  {"kind": "github", "until": iso(NOW + 600)},
                                  *({"kind": "early", "until": iso(end)}
                                    for end in early_ends.values())]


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


def test_an_issue_whose_claim_a_limited_pickup_could_not_delete_is_running(p):
    p.issue(7, "Limited seven")
    p.seed.fail_times("adapter_issue_comment", 1, API_LIMIT)
    p.seed.fail("adapter_claim_delete", "HTTP 500 push")
    p.ticking()

    assert p.tick() == 0
    assert_running_as_on_origin(p, 7)
    assert issues(p, "up_next") == []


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
    limit = unreadable_pause(p, monkeypatch, "limit")
    capsys.readouterr()

    assert p.tick() == 0
    assert capsys.readouterr().err.endswith(KEEPS_PAUSES % limit)
    assert status(p)["pauses"] == before["pauses"]


# --- a tick that dies ---------------------------------------------------------------


@pytest.mark.parametrize("failing, queue_read_at", [
    ("adapter_claim_list", NOW), ("adapter_issues_any_labelled_rows", NOW + 60),
], ids=["before-its-queue-part", "after-its-queue-part"])
def test_a_tick_that_dies_midway_leaves_the_last_parts_and_a_renewed_time(
        p, failing, queue_read_at):
    before = busy_tick(p)
    p.seed.fail(failing, "HTTP 502")

    assert p.tick() == 1
    assert status(p) == dict(
        before, written_at=iso(NOW + 60),
        merge_queue=dict(before["merge_queue"], read_at=iso(queue_read_at),
                         unapproved={"read_at": iso(queue_read_at), "items": []}))


@pytest.mark.parametrize("last", [
    None, '{"format": 1, "written_at": "2026-0', "[]", '{"format": 2, "running": {}}',
    '{"format": 1, "running": [], "up_next": {"items": [{"issue": []}]},'
    ' "needs_human": {"items": [], "seen": []}}',
    "[" * 100_000,
], ids=["missing", "cut-short", "not-an-object", "another-format", "malformed-parts",
        "nested-too-deep"])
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


def test_with_no_issue_that_needs_the_human_a_tick_makes_one_read_for_the_file(p):
    p.unwatched()
    busy_tick(p)

    assert p.tick(gh_class=OperationsGh) == 0
    assert p.gh.operations == IDLE_OPERATIONS
