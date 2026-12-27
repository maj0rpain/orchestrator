"""`orch.sh autopilot tick`, its second half - ranking and Pickup within
the Cap and the Sync slots, the direct read before each claim, the label
check after that read and before the claim, a failed one creating no claim,
the issues waiting on an open blocker, and Pickup's steps in order (the
trust check, the side checkout, init, the plan comment, the recorded phase,
redo) up to the detached start of `autopilot run` - run in-process through autopilot.run on the tick fixture
of test_autopilot_tick: a FakeGit main checkout under tmp_path, the gh fake
on a tmp_path store, a fixed clock, and the fake starter standing in for
the init, redo and run children. Each case asserts what the tick leaves
behind: its exit code and messages, the labels, comments and claims on the
store, the side checkouts and flows under tmp_path, and the children it
started. Ported from the bash autopilot sections that held them: autopilot
tick and run, the flow-issue read at the issue-list limit, the direct read
before each claim, the cap, lost claims and the order, side checkouts,
refusals and failed steps, limited issues, the trust check, sync requests,
pickup rank and sync slots, a pickup that meets a GitHub limit, and contained
stops - save the cases of orch.autopilot's departures from bash, which have no
bash original, among them those of an issue waiting on an open blocker, of an
issue whose earlier run is still alive, and of a stop resumed from its landed
record. Beside the lost claims, the skip of a held issue - one whose claim the
tick's claims read lists and its stale cleanup did not release - with no direct
read and no claim attempt. And the gate's refusal of a bad rounds or budget,
before any claim, with the order it names bad settings in."""
from __future__ import annotations

import json
import os
import subprocess
import tempfile
from pathlib import Path

import pytest

from conftest import API_LIMIT, PROC_START, hold_flow, stat_of, write
from orch.gh_fake import FakeStore
from orch.git import GitFailure
from orch.side_checkout import short_slug
from test_autopilot_tick import (CHILD_START, LABEL_READ_FAILURE, LIVE_PID, NOW, TickCountingGh, Ticker,
                                 assert_stopped_once, stop_record_kept)
from test_standing import LosingGh

READY_SPEC = ["orch:spec", "ready-for-agent"]
HUMAN_SPEC = ["needs-human", "orch:spec", "ready-for-agent"]
# The refusal of an autopilot setting that is not a positive integer, given
# its name, its value and its name again.
BAD_INTEGER = ("orch: orchestrator.autopilot.%s is %s - it must be a positive integer"
               " (git config orchestrator.autopilot.%s <n>)\n")
# A limit pause that has passed.
NOW_PAST = NOW - 60


def ready_spec_line(n):
    """The line gh prints for open issue #n of acme/widgets, ready for agent
    at spec and blocked by none, in FLOW_ROW_JQ's fields."""
    return '[%d,"OPEN","Late",["orch:spec","ready-for-agent"],"acme/widgets",[]]' % n


class Picker(Ticker):
    """The tick fixture, with issues a pickup can make a side checkout for
    and side checkouts already holding a flow."""

    def addable(self, name):
        """Side checkout <name> can be added: origin's main fetched, the
        worktree added at it and its git folder made as git makes it. Its
        path."""
        path = "%s/.orchestrator/checkouts/%s" % (self.main, name)
        gitdir = Path(self.main) / "git-dir" / "worktrees" / name
        main_git = self.git.at(self.main)
        main_git.seed("fetch_branch", "main", answer=None)
        main_git.seed("worktree_add_detached", path, "refs/remotes/origin/main", answer=None)
        self.git.at(path).seed("absolute_git_dir", answer=str(gitdir))
        gitdir.mkdir(parents=True, exist_ok=True)
        (gitdir / "HEAD").write_text("ref: refs/heads/main\n")
        return path

    def issue(self, n, title, *labels):
        """Issue #n, open, titled <title>, carrying <labels> (ready for
        agent at spec when none), its side checkout addable under its short
        slug."""
        self.seed.issue(n, "open", *(labels or READY_SPEC))
        self.seed.title(n, title)
        self.addable(short_slug(title))

    def side(self, name, n, phase="spec"):
        """Side checkout <name> recording issue #n, holding its flow at
        <phase>: its path."""
        path = self.clone.add(name, "orch/%d-%s" % (n, name), marker="%d\n" % n)
        hold_flow(Path(path), slug=name, issue=n, phase=phase)
        return path

    def flowing(self, n, phase="spec", *labels):
        """Issue #n, open with <labels> (ready for agent at spec when none),
        its side checkout flowing-<n> holding its flow at <phase> and its
        plan comment posted, so a pickup starts neither init nor a post.
        The side checkout's path."""
        path = self.side("flowing-%d" % n, n, phase)
        self.seed.issue(n, "open", *(labels or READY_SPEC))
        self.planned(n)
        return path

    def added(self, name):
        """The side checkout <name> a pickup added, listed from now on as
        git lists a worktree, its git pointer naming the folder add
        marked."""
        from orch.git import Worktree

        path = "%s/.orchestrator/checkouts/%s" % (self.main, name)
        with open(os.path.join(path, ".git"), "w") as f:
            f.write("gitdir: %s/git-dir/worktrees/%s\n" % (self.main, name))
        self.clone.worktrees.append(Worktree(path, None))
        return path

    def runs(self):
        return self.children.runs()

    def recorded(self, path):
        return json.loads((Path(path) / ".orchestrator" / "state.json").read_text())["phase"]


@pytest.fixture
def p(tmp_path, seed, proc, claude_bin, monkeypatch):
    monkeypatch.chdir(tmp_path)
    return Picker(tmp_path, seed, proc, claude_bin)


# --- the cap, held claims and the order ------------------------------------------


def test_a_tick_under_a_cap_of_2_starts_the_two_oldest_and_the_third_waits(p):
    for n in (9, 7, 8):
        p.issue(n, "Issue %d" % n)
    p.set("cap", "2")

    assert p.tick() == 0
    assert p.runs() == ["7", "8"]
    assert p.labels(9) == READY_SPEC
    assert p.seed.claim_held(9) is False


def test_claims_of_other_claim_identities_count_against_the_cap_and_a_held_claim_skips_its_issue(p):
    p.issue(7, "Issue 7")
    p.issue(8, "Issue 8")
    p.claim(7, host="otherhost")
    p.claim(90, host="otherhost")
    p.set("cap", "3")

    assert p.tick() == 0
    assert p.runs() == ["8"]
    assert p.seed.claim_held(7) is True
    assert p.labels(7) == READY_SPEC


def test_a_claim_create_failing_for_another_reason_stops_the_tick_naming_it(p, capsys):
    p.issue(7, "Issue 7")
    p.seed.fail("adapter_claim_create", "HTTP 500 pushing the ref")

    assert p.tick() == 1
    assert capsys.readouterr().err.endswith(
        "orch: could not claim issue #7: HTTP 500 pushing the ref - the tick stops\n")
    assert p.children.calls == []


def test_a_started_run_leaves_a_tick_record_of_the_run_s_process(p):
    p.issue(7, "Issue 7")

    assert p.tick() == 0
    run = p.children.started[-1]
    assert p.text("run/7.tick") == "%d %s\n" % (run.pid, CHILD_START)


def test_a_run_the_starter_cannot_start_leaves_the_tick_record_of_the_tick_s_process(p):
    p.issue(7, "Issue 7")
    p.children.unstartable.add("autopilot")

    assert p.tick() == 0
    assert p.text("run/7.tick") == "%d %s\n" % (os.getpid(), PROC_START)


def test_a_run_with_no_readable_start_time_warns_and_leaves_the_tick_s_own_record(p, capsys):
    p.issue(7, "Issue 7")
    p.children.timeless.add("autopilot")

    assert p.tick() == 0
    assert "orch: could not write the tick record for issue #7\n" in capsys.readouterr().err
    assert p.text("run/7.tick") == "%d %s\n" % (os.getpid(), PROC_START)


def test_a_claim_whose_run_is_still_starting_is_left_alone_by_the_next_tick(p, proc):
    p.issue(7, "Issue 7")
    assert p.tick() == 0
    before = (p.labels(7), p.seed.comments_of(7))

    # The first tick's process has exited and its pid runs another process;
    # the run it started has not written its run record yet.
    (proc / str(os.getpid()) / "stat").write_text(stat_of(os.getpid(), "1"))
    assert p.tick() == 0
    assert p.seed.claim_held(7) is True
    assert (p.labels(7), p.seed.comments_of(7)) == before


def test_a_stop_record_left_for_an_issue_is_removed_when_a_tick_claims_it(p):
    p.issue(7, "Issue 7")
    p.put("run/7.stop", "landed\tposted the failure comment\n")

    assert p.tick() == 0
    assert p.runs() == ["7"]
    assert not stop_record_kept(p, 7)


# --- the label check before a claim ------------------------------------------------


def test_a_tick_with_a_fresh_stamp_checks_the_labels_before_it_claims_an_issue(p):
    p.issue(7, "Issue 7")

    assert p.tick() == 0
    assert ("orch:running", "fbca04", "Autopilot session running") in p.seed.repo_labels()
    assert p.runs() == ["7"]


@pytest.mark.parametrize("operation,message", [LABEL_READ_FAILURE])
def test_a_failed_label_check_before_a_claim_stops_the_tick_creating_no_claim(
        p, capsys, operation, message):
    p.issue(7, "Issue 7")
    p.seed.fail(operation, "HTTP 502")

    assert p.tick() == 1
    assert capsys.readouterr().err == "orch: %s\n" % message
    assert (p.seed.claim_held(7), p.labels(7), p.children.calls) == (False, READY_SPEC, [])


# --- pickup rank and sync slots ---------------------------------------------------


def rank_sides(p):
    """Issues 20, 21 and 22 at spec, implement and review, and the sync
    requests 31 and 32, each with a side checkout recording its phase."""
    for n, phase in ((20, "spec"), (21, "implement"), (22, "review"), (31, "done"),
                     (32, "done")):
        p.side("rank-%d" % n, n, phase)
    p.seed.issue(20, "open", "ready-for-agent", "orch:spec")
    p.seed.issue(21, "open", "ready-for-agent", "orch:implement")
    p.seed.issue(22, "open", "ready-for-agent", "orch:review")
    p.seed.issue(31, "open", "orch:done", "orch:sync")
    p.seed.issue(32, "open", "orch:done", "orch:sync")


def test_sync_requests_come_first_then_review_implement_and_spec_oldest_first(p):
    rank_sides(p)
    p.set("cap", "6")

    assert p.tick() == 0
    assert p.runs() == ["31", "32", "22", "21", "20"]
    assert p.labels(31) == ["orch:done", "orch:running", "orch:sync"]


def test_at_a_full_cap_the_sync_slots_take_sync_requests_and_no_phase(p):
    rank_sides(p)
    p.set("cap", "4")
    for n in (90, 91, 92, 93):
        p.claim(n, host="otherhost")

    assert p.tick() == 0
    assert p.runs() == ["31", "32"]
    assert p.labels(20) == READY_SPEC


def test_with_cap_and_sync_slots_claimed_no_sync_request_is_read_or_claimed(p):
    rank_sides(p)
    p.set("cap", "4")
    for n in range(90, 96):
        p.claim(n, host="otherhost")
    assert p.tick(gh_class=ReadCounting) == 0
    assert p.runs() == []
    assert p.gh.reads == []


def test_at_cap_1_there_is_no_sync_slot(p):
    rank_sides(p)
    p.full()

    assert p.tick() == 0
    assert p.runs() == []


def test_a_limited_issue_ranks_by_what_it_resumes(p):
    rank_sides(p)
    p.set("cap", "6")
    p.seed.issue(20, "closed")
    p.seed.issue(22, "closed")
    p.seed.labels(21, "ready-for-agent", "orch:implement", "orch:limited")
    p.seed.labels(31, "orch:done", "orch:sync", "orch:limited")

    assert p.tick() == 0
    assert p.runs() == ["31", "32", "21"]


def test_a_sync_request_another_watcher_holds_is_passed_over_unread_and_the_next_claimed(p):
    rank_sides(p)
    p.set("cap", "6")
    p.claim(31, host="otherhost")

    assert p.tick(gh_class=ReadCounting) == 0
    assert p.runs()[:2] == ["32", "22"]
    assert "31" not in p.runs()
    assert 31 not in p.gh.reads


# --- the flow listing and the direct read before each claim -----------------------


class ReadCounting(TickCountingGh):
    """The counting gh fake, keeping each issue it reads directly and
    counting its listings of the flow issues."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.reads = []
        self.flow_reads = 0

    def issue_flow_row(self, n):
        self.reads.append(n)
        return super().issue_flow_row(n)

    def issues_any_labelled_rows(self, *labels):
        self.flow_reads += 1
        return super().issues_any_labelled_rows(*labels)


def test_an_idle_tick_over_unpickable_flow_issues_lists_once_and_reads_no_issue(p):
    p.seed.issue(41, "open", "orch:spec", "orch:running")
    p.seed.issue(42, "open", "orch:implement", "needs-human")
    p.seed.issue(43, "open", "orch:done")
    p.seed.issue(44, "open", "orch:done", "orch:running")
    p.seed.issue(45, "closed", "ready-for-agent", "orch:spec")
    p.seed.issue(46, "open", "ready-for-agent")

    assert p.tick(gh_class=ReadCounting) == 0
    assert (p.gh.done_reads, p.gh.flow_reads, p.gh.reads) == (1, 1, [])
    assert p.children.calls == []
    assert not any(p.seed.claim_held(n) for n in (42, 43, 45, 46))


def test_a_sync_request_in_a_free_sync_slot_is_read_and_the_phase_past_the_cap_never(p):
    p.issue(45, "Cap 45")
    p.side("sync-46", 46, "done")
    p.seed.issue(46, "open", "orch:done", "orch:sync")
    p.set("cap", "2")
    p.claim(90, host="otherhost")
    p.claim(91, host="otherhost")

    assert p.tick(gh_class=ReadCounting) == 0
    assert 46 in p.gh.reads and 45 not in p.gh.reads
    assert p.runs() == ["46"]


@pytest.mark.parametrize("state,labels", [
    ("closed", READY_SPEC),
    ("open", HUMAN_SPEC),
    ("open", ["orch:implement", "ready-for-agent"]),
])
def test_a_row_served_late_whose_issue_is_no_longer_pickable_there_is_skipped_silently(
        p, capsys, state, labels):
    p.issue(47, "Late 47")
    p.seed.lag("adapter_issues_any_labelled_rows", 1, ready_spec_line(47))
    p.seed.issue(47, state, *labels)

    assert p.tick() == 0
    assert p.children.calls == []
    assert "47" not in capsys.readouterr().err
    assert p.seed.claim_held(47) is False


def test_the_pickup_acts_on_the_direct_read_s_limited_flag_not_the_row_s(p):
    p.issue(48, "Limited 48", "orch:limited", *READY_SPEC)
    p.seed.lag("adapter_issues_any_labelled_rows", 1, ready_spec_line(48))

    assert p.tick() == 0
    assert p.runs() == ["48"]
    assert p.labels(48) == ["orch:running", "orch:spec", "ready-for-agent"]


def test_a_failed_direct_read_stops_the_tick_and_makes_no_claim(p, capsys):
    p.issue(49, "Read 49")
    p.seed.fail("adapter_issue_flow_row", "HTTP 502")

    assert p.tick() == 1
    assert capsys.readouterr().err.endswith("orch: could not read issue #49: HTTP 502\n")
    assert p.seed.claim_held(49) is False


def test_a_failed_flow_listing_fails_the_tick_naming_the_labels(p, capsys):
    p.issue(7, "Issue 7")
    p.seed.fail("adapter_issues_any_labelled_rows", "HTTP 502")

    assert p.tick() == 1
    assert capsys.readouterr().err.endswith(
        "orch: could not list the issues labelled orch:spec or orch:implement or orch:review or"
        " orch:sync: HTTP 502\n")
    assert p.seed.claim_held(7) is False


# --- waiting issues -----------------------------------------------------------------


@pytest.mark.parametrize("phase", ["spec", "implement", "review"])
def test_an_issue_with_an_open_blocker_starts_no_phase_and_nothing_is_said_of_it(
        p, capsys, phase):
    p.flowing(47, phase, "orch:" + phase, "ready-for-agent")
    p.seed.issue(46, "open")
    p.seed.blocked_by(47, 46)
    before = p.labels(47), p.seed.comments_of(47)

    assert p.tick() == 0
    assert (p.runs(), p.seed.claim_held(47)) == ([], False)
    assert (p.labels(47), p.seed.comments_of(47)) == before
    assert "47" not in "".join(capsys.readouterr())


@pytest.mark.parametrize("reason", ["completed", "not planned", "duplicate", ""])
def test_a_waiting_issue_starts_on_the_tick_after_its_last_blocker_closes(p, reason):
    p.issue(47, "Waiting 47")
    p.seed.issue(45, "open")
    p.seed.issue(46, "open")
    p.seed.blocked_by(47, 45, 46)

    p.seed.issue(45, "closed", reason=reason)
    assert p.tick() == 0
    assert p.runs() == []

    p.seed.issue(46, "closed", reason=reason)
    assert p.tick() == 0
    assert p.runs() == ["47"]


def test_a_waiting_issue_ranked_first_takes_no_place_under_the_cap_and_costs_no_read(p):
    p.issue(46, "Blocker 46", "needs-triage")
    p.issue(47, "Waiting 47", "orch:review", "ready-for-agent")
    p.issue(48, "Next 48")
    p.seed.blocked_by(47, 46)
    p.set("cap", "1")

    assert p.tick(gh_class=ReadCounting) == 0
    assert (p.runs(), p.gh.flow_reads, p.gh.reads) == (["48"], 1, [48])


def test_an_open_blocker_of_another_repository_holds_an_issue_until_it_closes(p):
    p.issue(47, "Waiting 47")
    p.seed.foreign_blocker(47, "other-owner/other-repo", 12)

    assert p.tick() == 0
    assert p.runs() == []

    p.seed.foreign_issue("other-owner/other-repo", 12, "closed", "Elsewhere", reason="completed")
    assert p.tick() == 0
    assert p.runs() == ["47"]


def test_a_blocked_issue_stopped_on_a_limit_is_not_retried(p):
    p.flowing(47, "implement", "orch:implement", "orch:limited", "ready-for-agent")
    p.seed.issue(46, "open")
    p.seed.blocked_by(47, 46)
    p.pause("limit", NOW_PAST)

    assert p.tick() == 0
    assert (p.runs(), p.seed.claim_held(47)) == ([], False)
    assert p.labels(47) == ["orch:implement", "orch:limited", "ready-for-agent"]


def test_a_blocked_issue_whose_review_loop_re_entered_starts_no_other_loop(p):
    from orch.marked_comment import marked_comment_write

    p.flowing(47, "review", "orch:review", "ready-for-agent")
    p.seed.comment(47, "fake-gh", "2026-01-02T00:00:00Z",
                   marked_comment_write("reentry", "review") + "open blocking\n")
    p.seed.issue(46, "open")
    p.seed.blocked_by(47, 46)

    assert p.tick() == 0
    assert (p.runs(), p.seed.claim_held(47)) == ([], False)


def test_a_sync_request_on_a_blocked_done_issue_runs(p):
    p.side("sync-47", 47, "done")
    p.seed.issue(47, "open", "orch:done", "orch:sync")
    p.seed.issue(46, "open")
    p.seed.blocked_by(47, 46)

    assert p.tick() == 0
    assert p.runs() == ["47"]


def test_a_blocker_added_while_a_session_runs_leaves_the_session_alone(p):
    p.issue(47, "Running 47")
    assert p.tick() == 0
    p.seed.issue(46, "open")
    p.seed.blocked_by(47, 46)
    before = p.labels(47), p.seed.comments_of(47)

    assert p.tick() == 0
    assert (p.labels(47), p.seed.comments_of(47)) == before
    assert (p.seed.claim_held(47), p.runs()) == (True, ["47"])


def test_a_blocker_only_the_direct_read_shows_stops_the_claim_silently(p, capsys):
    p.issue(47, "Late 47")
    p.seed.issue(46, "open")
    p.seed.blocked_by(47, 46)
    p.seed.lag("adapter_issues_any_labelled_rows", 1, ready_spec_line(47))

    assert p.tick(gh_class=ReadCounting) == 0
    assert (p.gh.reads, p.children.calls, p.seed.claim_held(47)) == ([47], [], False)
    assert "47" not in "".join(capsys.readouterr())


# --- an issue whose claim the tick's claims read lists ------------------------------


def test_an_issue_another_claim_identity_holds_is_not_read_claimed_or_started(p, capsys):
    p.issue(7, "Held 7")
    p.claim(7, host="otherhost")

    assert p.tick(gh_class=ReadCounting) == 0
    assert (p.gh.reads, p.children.calls, p.text("run/7.tick")) == ([], [], None)
    assert (p.labels(7), p.seed.claim_held(7)) == (READY_SPEC, True)
    assert "7" not in "".join(capsys.readouterr())


@pytest.mark.parametrize("failing", ["adapter_issue_flow_row", "adapter_claim_create"])
def test_a_held_issue_whose_direct_read_or_claim_create_would_fail_does_not_stop_the_tick(
        p, failing):
    p.issue(7, "Held 7")
    p.claim(7, host="otherhost")
    p.seed.fail(failing, "HTTP 502")

    assert p.tick() == 0


def test_a_held_issue_ranked_first_counts_once_against_the_cap(p):
    for n in (7, 8, 9):
        p.issue(n, "Held cap %d" % n)
    p.claim(7, host="otherhost")
    p.set("cap", "2")

    assert p.tick() == 0
    assert p.runs() == ["8"]


def test_an_issue_this_clone_s_live_claim_holds_is_passed_over_and_its_claim_not_stopped(p):
    p.issue(7, "Own live 7")
    p.claim(7)
    p.put("run/7.tick", "%d %s\n" % (os.getpid(), PROC_START))
    p.seed.fail("adapter_claim_create", "HTTP 502")

    assert p.tick(gh_class=ReadCounting) == 0
    assert (p.gh.reads, p.children.calls, p.seed.comments_of(7)) == ([], [], [])
    assert (p.labels(7), p.seed.claim_held(7)) == (READY_SPEC, True)


def test_an_issue_whose_stale_claim_cannot_be_stopped_is_warned_of_and_passed_over(p, capsys):
    p.issue(7, "Own stale 7")
    p.claim(7)
    p.seed.fail("adapter_issue_relabel", "HTTP 500 relabel")
    p.seed.fail("adapter_claim_create", "HTTP 502")

    assert p.tick(gh_class=ReadCounting) == 0
    assert "orch: could not stop issue #7 - its claim stays held;" in capsys.readouterr().err
    assert (p.gh.reads, p.seed.claim_held(7)) == ([], True)


def test_an_issue_whose_stale_claim_the_tick_released_is_read_directly_and_not_claimed(
        p, capsys):
    p.issue(7, "Released 7")
    p.claim(7)
    p.seed.lag("adapter_issues_any_labelled_rows", 1, ready_spec_line(7))

    assert p.tick(gh_class=ReadCounting) == 0
    assert (p.gh.reads, p.seed.claim_held(7), p.runs()) == ([7], False, [])
    assert "could not" not in capsys.readouterr().err


class RacedGh(ReadCounting):
    """The read-counting gh fake, on which another watcher's claim on issue
    #7 lands after the tick's claims read, just before its claim create."""

    def claim_create(self, n, phase, pid, host, started):
        if n == 7:
            FakeStore(self.store).claim(7, host="otherhost")
        return super().claim_create(n, phase, pid, host, started)


def test_a_claim_taken_after_the_claims_read_is_a_lost_race_skipped_silently(p, capsys):
    p.issue(7, "Raced 7")
    p.issue(8, "Raced 8")

    assert p.tick(gh_class=RacedGh) == 0
    assert p.runs() == ["8"]
    assert [claim.host for claim in p.gh.claim_list() if claim.issue == "7"] == ["otherhost"]
    assert p.labels(7) == READY_SPEC
    assert "#7" not in "".join(capsys.readouterr())


def test_a_tick_passing_held_issues_over_reads_the_claims_once(p):
    p.issue(7, "Once 7")
    p.issue(8, "Once 8")
    p.claim(7, host="otherhost")
    p.claim(8)
    p.put("run/8.tick", "%d %s\n" % (os.getpid(), PROC_START))

    assert p.tick() == 0
    assert p.gh.claim_reads == 1


class FreeingGh(ReadCounting):
    """The read-counting gh fake, on which the claim on issue #7 is deleted
    after the tick's claims read, as it lists the flow issues."""

    def issues_any_labelled_rows(self, *labels):
        self.claim_delete(7)
        return super().issues_any_labelled_rows(*labels)


def test_a_claim_freed_within_a_tick_is_passed_over_and_picked_up_by_the_next(p):
    p.issue(7, "Freed within 7")
    p.claim(7, host="otherhost")

    assert p.tick(gh_class=FreeingGh) == 0
    assert (p.gh.reads, p.runs(), p.seed.claim_held(7)) == ([], [], False)

    assert p.tick() == 0
    assert p.runs() == ["7"]


# --- an issue whose earlier run is still alive ------------------------------------


def test_an_issue_whose_run_record_is_live_is_not_read_claimed_or_started(p, capsys):
    p.issue(7, "Issue 7")
    p.wrapping(7)

    assert p.tick(gh_class=ReadCounting) == 0
    assert (p.gh.reads, p.children.calls, p.seed.claim_held(7)) == ([], [], False)
    assert p.labels(7) == READY_SPEC
    assert p.text("run/7.tick") is None
    assert "7" not in "".join(capsys.readouterr())


def test_an_issue_waiting_on_its_live_run_takes_no_place_under_the_cap(p):
    p.issue(7, "Issue 7")
    p.issue(8, "Issue 8")
    p.wrapping(7)
    p.set("cap", "1")

    assert p.tick() == 0
    assert p.runs() == ["8"]
    assert p.seed.claim_held(7) is False


def test_an_issue_waiting_on_its_run_is_picked_up_by_the_tick_after_the_run_record_is_gone(p):
    p.issue(7, "Issue 7")
    p.wrapping(7)
    assert p.tick() == 0
    assert p.runs() == []

    os.remove(p.path("run", "7.pid"))
    assert p.tick() == 0
    assert p.runs() == ["7"]


@pytest.mark.parametrize("record", [
    "%d %s\n" % (LIVE_PID + 7, PROC_START),
    "not a record\n",
], ids=["gone-process", "malformed"])
def test_an_issue_whose_run_record_is_not_alive_is_picked_up(p, record):
    p.issue(7, "Issue 7")
    p.put("run/7.pid", record)

    assert p.tick() == 0
    assert p.runs() == ["7"]


def test_a_live_tick_record_alone_does_not_hold_its_issue_back(p):
    p.issue(7, "Issue 7")
    p.put("run/7.tick", "%d %s\n" % (os.getpid(), PROC_START))

    assert p.tick() == 0
    assert p.runs() == ["7"]


def test_a_sync_request_whose_run_record_is_live_waits_like_a_phase(p):
    p.side("sync-seven", 7, "done")
    p.seed.issue(7, "open", "orch:done", "orch:sync")
    p.wrapping(7)

    assert p.tick(gh_class=ReadCounting) == 0
    assert (p.gh.reads, p.children.calls, p.seed.claim_held(7)) == ([], [], False)
    assert p.labels(7) == ["orch:done", "orch:sync"]


# --- side checkouts, init and the plan comment -------------------------------------


def test_a_hand_labelled_issue_gets_a_side_checkout_its_flow_and_the_minimal_plan(p, capsys):
    p.issue(7, "Add the widget")
    side = "%s/.orchestrator/checkouts/add-the-widget" % p.main

    assert p.tick() == 0
    [(argv, how)] = p.children.of("init")
    assert argv[1:] == ["init", "add-the-widget", "--issue", "7"]
    assert (how["cwd"], how["env"]["ORCH_AUTOPILOT"], how["stdout"]) == (
        side, "1", subprocess.DEVNULL)
    assert "ORCH_AUTOPILOT" not in p.env
    assert p.recorded(side) == "spec"
    plan = p.seed.comments_of(7)[-1]
    assert plan.startswith("<!-- orch:handoff 01-plan -->\n")
    assert "## Autopilot\n\nRounds: 2\nBudget: 3\n" in plan
    assert "This issue was adopted to be reviewed as it stands: no spec was written for it." in plan
    assert p.labels(7) == ["orch:running", "orch:spec", "ready-for-agent"]
    assert p.runs() == ["7"]
    assert "no finished side checkouts\n" in capsys.readouterr().err


@pytest.mark.parametrize("name,value", [("rounds", "two"), ("budget", "0")])
def test_a_bad_rounds_or_budget_dies_before_any_github_call_leaving_the_issue_untouched(
        p, capsys, name, value):
    p.issue(7, "Add the widget")
    p.set(name, value)

    assert p.tick() == 1
    assert capsys.readouterr() == ("", BAD_INTEGER % (name, value, name))
    assert p.gh.claim_reads == 0
    assert (p.seed.claim_held(7), p.labels(7), p.seed.comments_of(7)) == (False, READY_SPEC, [])
    assert not os.path.exists("%s/.orchestrator/checkouts/add-the-widget" % p.main)


@pytest.mark.parametrize("bad,named", [
    ({"budget": "0", "rounds": "two", "effort": "huge"}, "effort is huge"),
    ({"budget": "0", "rounds": "two"}, "rounds is two"),
], ids=["effort-first", "rounds-before-budget"])
def test_of_several_bad_settings_the_tick_names_the_first_it_checks(p, capsys, bad, named):
    for name, value in bad.items():
        p.set(name, value)

    assert p.tick() == 1
    err = capsys.readouterr().err
    assert err.startswith("orch: orchestrator.autopilot.%s - " % named)
    assert err.count("\n") == 1


def test_the_minimal_plan_is_posted_with_no_usable_temp_directory(p, tmp_path, monkeypatch):
    p.side("held-7", 7)
    p.seed.issue(7, "open", *READY_SPEC)
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path / "no-such-directory"))

    assert p.tick() == 0
    [plan] = p.seed.comments_of(7)
    assert plan.startswith("<!-- orch:handoff 01-plan -->\n## Decisions\n")
    assert "## Autopilot\n\nRounds: 2\nBudget: 3\n" in plan
    assert p.runs() == ["7"]


@pytest.mark.parametrize("state, required", [
    (None, True),
    ("not json", True),
    ('{"phase": "done", "host_fallbacks": true}', True),
    ('{"phase": "done"}', False),
], ids=["no-state", "unreadable-state", "host-fallbacks-required", "older-flow"])
def test_the_minimal_plan_holds_host_fallbacks_unless_the_watcher_s_state_spares_it(
        p, state, required):
    if state is not None:
        write(Path(p.main), ".orchestrator/state.json", raw=state)
    p.issue(7, "Add the widget")

    assert p.tick() == 0
    [plan] = p.seed.comments_of(7)
    assert ("\n## Host fallbacks\n\nNone\n" in plan) is required
    assert "\n## Autopilot\n" in plan


def test_the_minimal_plan_gives_the_repo_s_own_rounds_and_budget(p):
    p.issue(7, "Add the widget")
    p.set("rounds", "4")
    p.set("budget", "5")

    assert p.tick() == 0
    assert "## Autopilot\n\nRounds: 4\nBudget: 5\n" in p.seed.comments_of(7)[-1]


def test_a_plan_comment_the_issue_already_has_is_not_posted_again(p):
    p.flowing(7)

    assert p.tick() == 0
    assert len(p.seed.comments_of(7)) == 1
    assert p.children.of("init") == []
    assert p.runs() == ["7"]


def test_a_re_pickup_reuses_the_issue_s_side_checkout_whatever_its_name(p):
    side = p.clone.add("26-legacy-title", "orch/26-x", marker="26\n")
    p.seed.issue(26, "open", *READY_SPEC)
    p.seed.title(26, "Legacy title")

    assert p.tick() == 0
    [(argv, how)] = p.children.of("init")
    assert (argv[2], how["cwd"]) == ("26-legacy-title", side)
    assert p.runs() == ["26"]


def test_an_init_refusal_stops_the_issue_keeping_its_side_checkout_and_the_tick_goes_on(
        p, capsys):
    p.issue(7, "Needs ready", "orch:spec")
    p.children.fails["init"] = "orch: issue #7 does not carry ready-for-agent\n"

    assert p.tick() == 0
    assert p.runs() == []
    assert p.labels(7) == ["needs-human", "orch:spec"]
    assert p.seed.claim_held(7) is False
    assert ("step init failed: `orch: issue #7 does not carry ready-for-agent`"
            in p.seed.comments_of(7)[-1])
    assert "spec phase" in p.seed.comments_of(7)[-1]


def test_a_failed_title_read_is_a_failed_side_checkout_add(p):
    p.issue(8, "Blocked add")
    p.seed.fail("adapter_issue_title_labels", "HTTP 502 title")

    assert p.tick() == 0
    assert ("step side-checkout add failed: could not read the issue's title: HTTP 502 title"
            in p.seed.comments_of(8)[-1])
    assert p.seed.claim_held(8) is False


def test_a_failed_side_checkout_add_is_a_failure_its_report_on_the_tick_s_stderr(p, capsys):
    p.seed.issue(8, "open", *READY_SPEC)
    p.seed.title(8, "Blocked add")
    p.git.at(p.main).seed("fetch_branch", "main", answer=GitFailure(1, ""))

    assert p.tick() == 0
    comment = p.seed.comments_of(8)[-1]
    assert ("step side-checkout add failed: `orch: could not fetch base branch main from origin"
            " - no side checkout was made`") in comment
    assert "no finished side checkouts" not in comment
    assert "no finished side checkouts\n" in capsys.readouterr().err
    assert (p.labels(8), p.seed.claim_held(8)) == (HUMAN_SPEC, False)


def test_a_pickup_whose_short_slug_git_still_records_a_deleted_worktree_at_takes_the_next_name(p):
    p.issue(7, "Add the widget")
    p.clone.stale("add-the-widget")
    side = p.addable("add-the-widget-7")

    assert p.tick() == 0
    [(argv, how)] = p.children.of("init")
    assert (argv[2], how["cwd"]) == ("add-the-widget-7", side)
    assert p.labels(7) == ["orch:running", "orch:spec", "ready-for-agent"]
    assert p.runs() == ["7"]


def test_a_worktree_list_that_cannot_be_read_is_a_failed_side_checkout_add(p):
    p.issue(8, "Blocked add")
    p.git.seed("worktree_list", answer=None)

    assert p.tick() == 0
    assert ("step side-checkout add failed: `orch: could not read the checkouts - git worktree"
            " list failed`") in p.seed.comments_of(8)[-1]
    assert (p.labels(8), p.seed.claim_held(8), p.runs()) == (HUMAN_SPEC, False, [])


def test_a_failed_plan_comment_post_is_a_failure(p):
    p.issue(9, "No plan")
    p.seed.fail_times("adapter_issue_comment", 1, "HTTP 500 comment")

    assert p.tick() == 0
    assert ("step minimal plan comment failed: `orch: gh could not post the 01-plan handoff on"
            " issue #9: HTTP 500 comment`") in p.seed.comments_of(9)[-1]
    assert (p.labels(9), p.seed.claim_held(9), p.runs()) == (HUMAN_SPEC, False, [])


def test_a_failed_orch_running_write_keeps_begin_s_own_wording(p):
    p.flowing(21)
    p.seed.fail_times("adapter_issue_relabel", 1, "HTTP 500")

    assert p.tick() == 0
    assert ("Autopilot failed in the spec phase: step adding orch:running failed: HTTP 500"
            in p.seed.comments_of(21)[-1])
    assert p.seed.claim_held(21) is False


def test_a_step_s_reason_is_its_last_orch_line_the_other_lines_reaching_stderr(p, capsys):
    p.issue(7, "Noisy init")
    p.children.fails["init"] = "warning one\norch: first\nwarning two\norch: the real cause\n"

    assert p.tick() == 0
    assert "step init failed: `orch: the real cause`" in p.seed.comments_of(7)[-1]
    assert "warning one\norch: first\nwarning two\n" in capsys.readouterr().err


@pytest.mark.parametrize("err,reason", [
    ("first\nlast words\n\n", "last words"),
    ("", "the step gave no reason"),
])
def test_with_no_orch_line_the_reason_is_the_last_non_empty_line_or_none_given(p, err, reason):
    p.issue(7, "Plain init")
    p.children.fails["init"] = err

    assert p.tick() == 0
    assert "step init failed: `%s`\n" % reason in p.seed.comments_of(7)[-1]


def test_a_succeeding_step_passes_its_stderr_on(p, capsys):
    p.issue(7, "Fine init")
    p.children.notes["init"] = "note a\nnote b\n"

    assert p.tick() == 0
    assert p.runs() == ["7"]
    assert "note a\nnote b\n" in capsys.readouterr().err


# --- the recorded phase and redo -----------------------------------------------------


def test_a_label_not_one_step_back_from_the_recorded_phase_is_refused_naming_the_rule(p):
    p.side("skip-7", 7, "spec")
    p.seed.issue(7, "open", "ready-for-agent", "orch:review")

    assert p.tick() == 0
    assert (p.runs(), p.children.of("redo")) == ([], [])
    assert ("the issue is labelled orch:review, but its side checkout last moved to phase spec -"
            " only a step back from review to implement or from implement to spec is a redo"
            ) in p.seed.comments_of(7)[-1]
    assert sorted(p.labels(7)) == sorted(["needs-human", "orch:review", "ready-for-agent"])
    assert p.seed.claim_held(7) is False


def test_one_step_back_runs_redo_in_the_side_checkout_and_starts_the_new_phase(p):
    side = p.side("back-7", 7, "implement")
    p.seed.issue(7, "open", *READY_SPEC)

    assert p.tick() == 0
    [(argv, how)] = p.children.of("redo")
    assert (argv[1:], how["cwd"], how["env"]["ORCH_AUTOPILOT"]) == (["redo", "spec"], side, "1")
    assert p.recorded(side) == "spec"
    assert p.runs() == ["7"]


def test_a_redo_refusal_is_a_refusal(p):
    p.side("back-7", 7, "review")
    p.seed.issue(7, "open", "ready-for-agent", "orch:implement")
    p.children.fails["redo"] = "orch: the review loop has not reached a terminal state\n"

    assert p.tick() == 0
    comment = p.seed.comments_of(7)[-1]
    assert ("redo review refused: `orch: the review loop has not reached a terminal state`"
            in comment)
    assert "refused to run the implement phase" in comment
    assert p.runs() == []


def test_an_unreadable_state_file_stops_the_issue_with_the_plain_reason(p):
    side = p.flowing(7)
    (Path(side) / ".orchestrator" / "state.json").write_text('{"phase": "sp')

    assert p.tick() == 0
    assert ("step reading the recorded phase failed: state.json in `%s` cannot be read - run"
            " orch.sh doctor --flow" % side) in p.seed.comments_of(7)[-1]
    assert (p.labels(7), p.seed.claim_held(7), p.runs()) == (HUMAN_SPEC, False, [])


# --- the trust check ----------------------------------------------------------------


def test_an_untrusted_issue_is_refused_first_leaving_no_side_checkout_flow_or_plan(p):
    p.issue(8, "Trust 8")
    p.seed.authorship(8, "stranger", "NONE")

    assert p.tick() == 0
    assert p.children.calls == []
    comment = p.seed.comments_of(8)[-1]
    assert ("the issue's title and body was last written by stranger, who is not an owner,"
            " member or collaborator of the repository - an owner, member or collaborator must"
            " edit it before autopilot runs on it") in comment
    assert "refused to run the spec phase" in comment
    assert (p.labels(8), p.seed.claim_held(8)) == (["needs-human", "orch:spec",
                                                     "ready-for-agent"], False)
    assert not os.path.exists(os.path.join(p.main, ".orchestrator", "checkouts"))
    assert not any("01-plan" in body for body in p.seed.comments_of(8))


def test_a_failed_trust_read_fails_closed(p):
    p.issue(12, "Trust 12")
    p.seed.fail("adapter_issue_authorship", "HTTP 502 authorship")

    assert p.tick() == 0
    assert p.children.calls == []
    assert "step trust read failed: HTTP 502 authorship" in p.seed.comments_of(12)[-1]
    assert (p.labels(12), p.seed.claim_held(12)) == (HUMAN_SPEC, False)


# --- limited issues -----------------------------------------------------------------


def test_after_a_usage_pause_limited_issues_start_oldest_first_orch_limited_removed(p):
    for n in (5, 6, 7):
        p.issue(n, "Lim %d" % n, *(READY_SPEC + (["orch:limited"] if n > 5 else [])))
    p.set("cap", "2")
    p.pause("limit", NOW_PAST)

    assert p.tick() == 0
    assert p.runs() == ["5", "6"]
    assert p.labels(6) == ["orch:running", "orch:spec", "ready-for-agent"]
    assert p.labels(7) == ["orch:limited", "orch:spec", "ready-for-agent"]


def test_under_the_usage_pause_no_limited_issue_is_picked_up(p):
    p.issue(6, "Lim 6", "orch:limited", *READY_SPEC)
    p.pause("limit", NOW + 3600)

    assert p.tick() == 0
    assert (p.runs(), p.labels(6)) == ([], ["orch:limited", "orch:spec", "ready-for-agent"])


# --- sync requests --------------------------------------------------------------------


def test_a_sync_request_with_a_done_side_checkout_starts_its_run_and_adds_nothing(p):
    side = p.side("sync-seven", 7, "done")
    p.seed.issue(7, "open", "orch:done", "orch:sync")

    assert p.tick() == 0
    assert p.runs() == ["7"]
    assert p.labels(7) == ["orch:done", "orch:running", "orch:sync"]
    assert [argv[1] for argv, _ in p.children.calls] == ["autopilot"]
    assert p.seed.comments_of(7) == []
    assert p.recorded(side) == "done"


def test_with_auto_sync_false_a_hand_added_sync_request_is_still_picked_up(p):
    p.side("sync-seven", 7, "done")
    p.seed.issue(7, "open", "orch:done", "orch:sync")
    p.set("auto-sync", "false")

    assert p.tick() == 0
    assert p.runs() == ["7"]


def test_a_hand_added_sync_request_runs_while_the_base_is_failing(p):
    p.side("sync-seven", 7, "done")
    p.seed.issue(7, "open", "orch:done", "orch:sync")
    p.open_pr(7, 12, "CONFLICTING", "none")
    p.seed.commit_checks("1" * 40, ("fail", "suite"))

    assert p.tick() == 0
    assert p.runs() == ["7"]


def test_a_sync_request_whose_side_checkout_is_not_at_done_is_refused_naming_it(p):
    p.side("sync-seven", 7, "review")
    p.seed.issue(7, "open", "orch:done", "orch:sync")

    assert p.tick() == 0
    comment = p.seed.comments_of(7)[-1]
    assert comment.startswith("<!-- orch:refusal sync -->\n")
    assert ("the issue carries a sync request, but its side checkout records phase review, not"
            " done") in comment
    assert (p.labels(7), p.seed.claim_held(7), p.runs()) == (
        ["needs-human", "orch:done", "orch:sync"], False, [])


def test_a_sync_request_with_no_side_checkout_is_refused_saying_where_to_sync(p):
    p.seed.issue(12, "open", "orch:done", "orch:sync")

    assert p.tick() == 0
    comment = p.seed.comments_of(12)[-1]
    assert comment.startswith("<!-- orch:refusal sync -->\n")
    assert ("no side checkout on this host holds issue #12 - run /orchestrator:sync where it"
            " lives") in comment
    assert (p.labels(12), p.seed.claim_held(12)) == (["needs-human", "orch:done", "orch:sync"],
                                                      False)
    assert p.children.calls == []
    assert not os.path.exists(os.path.join(p.main, ".orchestrator", "checkouts"))


def test_an_untrusted_sync_request_is_refused_by_the_trust_check(p):
    p.side("sync-13", 13, "done")
    p.seed.issue(13, "open", "orch:done", "orch:sync")
    p.seed.authorship(13, "stranger", "NONE")

    assert p.tick() == 0
    assert "last written by stranger" in p.seed.comments_of(13)[-1]
    assert p.labels(13) == ["needs-human", "orch:done", "orch:sync"]


def test_a_sync_request_counts_toward_the_cap_ahead_of_the_phases(p):
    p.side("sync-seven", 7, "done")
    p.seed.issue(7, "open", "orch:done", "orch:sync")
    p.issue(8, "Sync eight")
    p.issue(6, "Sync six")
    p.set("cap", "2")

    assert p.tick() == 0
    assert p.runs() == ["7", "6"]
    assert p.labels(8) == READY_SPEC


# --- a pickup that meets a GitHub limit --------------------------------------------


def test_a_pickup_that_meets_a_github_limit_only_deletes_the_claim_and_ends_the_tick(p):
    p.issue(7, "Limit pickup 7")
    p.issue(8, "Limit pickup 8")
    p.seed.fail_times("adapter_issue_comment", 1, API_LIMIT)

    assert p.tick() == 0
    assert p.seed.claim_held(7) is False
    assert not any("orch:" in body for body in p.seed.comments_of(7))
    assert p.labels(7) == READY_SPEC
    assert (p.seed.claim_held(8), p.runs()) == (False, [])
    assert p.text("github-limit") is not None

    os.remove(p.path("github-limit"))
    p.added("limit-pickup-7")
    p.children.calls.clear()
    assert p.tick() == 0
    assert p.runs() == ["7", "8"]


def test_a_failed_claim_delete_after_a_github_limit_leaves_the_claim_held(p, capsys):
    p.issue(9, "Limit pickup 9")
    p.seed.fail_times("adapter_issue_comment", 1, API_LIMIT)
    p.seed.fail("adapter_claim_delete", "HTTP 500 push")

    assert p.tick() == 0
    assert p.seed.claim_held(9) is True
    assert ("orch: could not delete the claim ref on issue #9; it stays held for stale cleanup\n"
            in capsys.readouterr().err)


# --- stops that cannot land are contained --------------------------------------------


def test_a_failed_step_whose_stop_cannot_land_is_contained_and_the_next_issue_picked_up(
        p, capsys):
    p.issue(7, "Contained step 7", "orch:spec")
    p.flowing(8)
    p.children.fails["init"] = "orch: not ready\n"
    p.seed.fail_times("adapter_issue_relabel", 1, "HTTP 500 relabel")

    assert p.tick() == 0
    err = capsys.readouterr().err
    warning = ("orch: could not stop issue #7 - its claim stays held; failure: step init failed:"
               " `orch: not ready`; a later tick's stale cleanup stops it\n")
    assert warning in err
    assert "orch: could not " in err[:err.index(warning)]
    assert p.seed.claim_held(7) is True
    assert p.runs() == ["8"]

    p.over(7)
    assert p.tick() == 0
    assert (p.labels(7), p.seed.claim_held(7)) == (["needs-human", "orch:spec"], False)


def test_a_failed_step_whose_release_fails_is_resumed_by_stale_cleanup_posting_one_comment(p):
    p.issue(7, "Resumed step 7", "orch:spec")
    p.children.fails["init"] = "orch: not ready\n"
    p.seed.fail_times_after("adapter_issue_relabel", 1, 1, "HTTP 500 relabel")

    assert p.tick() == 0
    assert (p.seed.claim_held(7), len(p.seed.comments_of(7))) == (True, 1)
    assert stop_record_kept(p, 7)

    p.over(7)
    assert p.tick() == 0
    assert_stopped_once(p, 7)
    assert "step init failed: `orch: not ready`" in p.seed.comments_of(7)[0]
    assert not stop_record_kept(p, 7)


def assert_refused_once(p, n):
    """Issue #n carries one comment, a spec-phase refusal's, and the labels
    needs-human and orch:spec; its claim is released and its stop record
    gone."""
    assert len(p.seed.comments_of(n)) == 1
    assert "Autopilot refused to run the spec phase" in p.seed.comments_of(n)[0]
    assert (p.labels(n), p.seed.claim_held(n)) == (HUMAN_SPEC, False)
    assert not stop_record_kept(p, n)


def test_a_refusal_whose_release_fails_is_finished_by_stale_cleanup_as_the_refusal(p):
    p.issue(8, "Refused release 8")
    p.seed.authorship(8, "stranger", "NONE")
    p.seed.fail_times("adapter_claim_delete", 1, "HTTP 500 push")

    assert p.tick() == 0
    assert (p.seed.claim_held(8), len(p.seed.comments_of(8))) == (True, 1)
    assert stop_record_kept(p, 8)

    p.over(8)
    assert p.tick() == 0
    assert_refused_once(p, 8)


def test_a_refused_stop_that_fails_again_under_stale_cleanup_is_finished_as_the_refusal_later(
        p, capsys):
    p.issue(8, "Refused twice 8")
    p.seed.authorship(8, "stranger", "NONE")
    p.seed.fail_times("adapter_claim_delete", 2, "HTTP 500 push")

    assert p.tick() == 0
    p.over(8)
    capsys.readouterr()
    assert p.tick() == 0
    assert ("orch: could not stop issue #8 - its claim stays held; the next tick tries again;"
            " if the issue is gone for good, delete the claim ref by hand: git push origin"
            " :refs/orch/claims/8\n") in capsys.readouterr().err
    assert (p.seed.claim_held(8), stop_record_kept(p, 8)) == (True, True)

    assert p.tick() == 0
    assert_refused_once(p, 8)


def test_a_failed_step_whose_comment_did_not_land_is_finished_with_the_step_s_reason(p):
    p.issue(7, "Comment lost 7", "orch:spec")
    p.children.fails["init"] = "orch: not ready\n"
    p.seed.fail_times("adapter_issue_comment", 1, "HTTP 500 comment")

    assert p.tick() == 0
    assert (p.seed.claim_held(7), p.seed.comments_of(7)) == (True, [])

    p.over(7)
    assert p.tick() == 0
    assert_stopped_once(p, 7)
    assert "step init failed: `orch: not ready`" in p.seed.comments_of(7)[0]
    assert "is gone" not in p.seed.comments_of(7)[0]


def test_a_failed_step_whose_comment_landed_but_errored_is_not_posted_again(p):
    LosingGh.lost = False
    p.issue(7, "Comment errored 7", "orch:spec")
    p.children.fails["init"] = "orch: not ready\n"

    assert p.tick(gh_class=LosingGh) == 0
    assert (p.seed.claim_held(7), len(p.seed.comments_of(7))) == (True, 1)

    p.over(7)
    assert p.tick(gh_class=LosingGh) == 0
    assert_stopped_once(p, 7)
    assert "step init failed: `orch: not ready`" in p.seed.comments_of(7)[0]


def test_a_pickup_whose_stop_meets_a_github_limit_ends_the_tick(p, capsys):
    p.issue(7, "Limited stop 7", "orch:spec")
    p.issue(8, "Limited stop 8")
    p.children.fails["init"] = "orch: not ready\n"
    p.seed.fail_times("adapter_issue_relabel", 1, API_LIMIT)

    assert p.tick() == 0
    assert "could not stop issue #7 - its claim stays held" in capsys.readouterr().err
    assert p.text("github-limit") is not None
    assert (p.seed.claim_held(7), p.seed.claim_held(8)) == (True, False)


def test_a_claim_held_after_a_failed_stale_stop_still_counts_against_the_cap(p):
    p.set("cap", "1")
    p.claim(5)
    p.issue(7, "Cap stale 7")

    assert p.tick() == 0
    assert p.tick() == 0
    assert p.seed.claim_held(7) is False


def test_a_claim_held_after_a_failed_pickup_stop_still_counts_against_the_cap(p):
    p.set("cap", "1")
    p.issue(7, "Cap pickup 7", "orch:spec")
    p.issue(8, "Cap pickup 8")
    p.children.fails["init"] = "orch: not ready\n"
    p.seed.fail("adapter_issue_relabel", "HTTP 500 relabel")

    assert p.tick() == 0
    assert p.tick() == 0
    assert p.seed.claim_held(8) is False


def test_an_issue_whose_pickup_is_stopped_still_uses_its_place_under_the_cap_in_that_tick(p):
    p.set("cap", "1")
    p.issue(7, "Stopped place 7", "orch:spec")
    p.flowing(8)
    p.children.fails["init"] = "orch: not ready\n"

    assert p.tick() == 0
    assert_stopped_once(p, 7)
    assert (p.runs(), p.seed.claim_held(8)) == ([], False)

    assert p.tick() == 0
    assert p.runs() == ["8"]


# --- the run's detached start --------------------------------------------------------


def test_each_run_starts_detached_from_the_main_checkout_through_orch_sh(p):
    from orch.agent import default_plugin_root

    p.issue(7, "Issue 7")

    assert p.tick() == 0
    [(argv, how)] = p.children.of("autopilot")
    assert argv == [os.path.join(default_plugin_root(), "scripts", "orch.sh"),
                    "autopilot", "run", "7"]
    assert (how["cwd"], how["start_new_session"], how["stdin"], how["stdout"],
            how["stderr"]) == (p.main, True, subprocess.DEVNULL, subprocess.DEVNULL,
                               subprocess.DEVNULL)
    assert how["env"]["ORCH_AUTOPILOT_TICK"] == "1"
    assert p.children.started[-1].waited is False


def test_under_orch_autopilot_foreground_the_run_starts_the_same_way_and_is_waited_for(p):
    p.issue(7, "Issue 7")
    p.env["ORCH_AUTOPILOT_FOREGROUND"] = "1"

    assert p.tick() == 0
    [(_, how)] = p.children.of("autopilot")
    assert how["start_new_session"] is True
    assert p.children.started[-1].waited is True


def test_under_orch_autopilot_foreground_the_tick_record_names_the_run_while_it_is_waited_for(
        p):
    p.issue(7, "Issue 7")
    p.env["ORCH_AUTOPILOT_FOREGROUND"] = "1"

    assert p.tick() == 0
    run = p.children.started[-1]
    assert run.watched_at_wait == "%d %s\n" % (run.pid, CHILD_START)


def test_a_run_the_starter_cannot_start_is_ignored_its_claim_left_for_stale_cleanup(p, capsys):
    p.issue(7, "Issue 7")
    p.issue(8, "Issue 8")
    p.children.unstartable.add("autopilot")

    assert p.tick() == 0
    assert [argv[3] for argv, _ in p.children.of("autopilot")] == ["7", "8"]
    assert (p.seed.claim_held(7), p.seed.claim_held(8)) == (True, True)
    assert p.labels(7) == ["orch:running", "orch:spec", "ready-for-agent"]
    assert capsys.readouterr().out == ""
