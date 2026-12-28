"""`orch.sh autopilot tick` starting the fix of a base breakage: the numbers of
its plan, its place before all other autopilot work and under the cap, and the
base branch its flow is given - run in-process through autopilot.run on the tick
fixtures of test_autopilot_pickup.py and test_autopilot_breakage_issue.py,
against the gh fake on a tmp_path store and the git fake. Each case asserts the
runs started, the comments and labels left, and the base each flow records."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from conftest import hold_flow
from test_autopilot_breakage_issue import FILED, LISTING, Broken, breakage_issue
from test_autopilot_merge_queue import TIP
from test_autopilot_pickup import READY_SPEC, Picker

FIX_PLAN = "## Autopilot\n\nRounds: 1\nBudget: 3\n"


class Fixing(Broken, Picker):
    """The pickup's tick fixture, with the issues of base breakages."""

    def breakage(self, n, *labels, base="main"):
        """The open issue #n of a breakage of <base>, carrying <labels> too
        (ready for agent at spec when none), its side checkout addable."""
        breakage_issue(self, n, base=base)
        self.seed.labels(n, "base-broken", *(labels or READY_SPEC))
        self.seed.title(n, "Breakage %d" % n)
        self.clone.addable("breakage-%d" % n)
        self.base(TIP, name=base)

    def side_of(self, n):
        """The path of the side checkout a pickup of breakage #n adds."""
        return "%s/.orchestrator/checkouts/breakage-%d" % (self.main, n)

    def base_recorded(self, path):
        """The base branch the flow in the side checkout at <path> records."""
        return json.loads((Path(path) / ".orchestrator" / "state.json").read_text())["base"]


@pytest.fixture
def f(tmp_path, seed, proc, claude_bin, monkeypatch):
    # The tick enters the main checkout: the case's directory is restored
    # after it.
    monkeypatch.chdir(tmp_path)
    seed.next_issue(FILED)
    return Fixing(tmp_path, seed, proc, claude_bin)


# --- the plan -----------------------------------------------------------------------


def test_the_plan_of_a_breakage_labelled_by_hand_has_1_round_and_a_budget_of_3(f):
    f.set("rounds", "4")
    f.set("budget", "5")
    f.breakage(50)

    assert f.tick() == 0
    assert f.runs() == ["50"]
    assert FIX_PLAN in f.seed.comments_of(50)[-1]


def test_a_breakage_filed_under_fix_is_started_with_the_same_plan_by_the_same_tick(f):
    f.set("base-breakage", "fix")
    f.set("rounds", "4")
    f.set("budget", "5")
    f.broken()
    f.clone.addable("the-ci-of-main-fails-suite")

    assert f.tick() == 0
    assert (f.filed(), f.runs()) == ([FILED], [str(FILED)])
    assert FIX_PLAN in f.seed.comments_of(FILED)[-1]


# --- the priority -------------------------------------------------------------------


def test_a_breakage_goes_before_sync_requests_and_every_phase_the_oldest_breakage_first(f):
    f.set("cap", "6")
    f.side("sync-31", 31, "done")
    f.seed.issue(31, "open", "orch:done", "orch:sync")
    f.flowing(22, "review", "orch:review", "ready-for-agent")
    # Two of one base and one of another, the oldest at the earliest phase.
    f.breakage(52)
    f.breakage(51, base="uat")
    f.breakage(50)
    f.seed.labels(52, "base-broken", "orch:review", "ready-for-agent")
    f.side("breakage-52", 52, "review")
    # Work on it has started, so it is not closed as a duplicate of the other.
    f.planned(52)

    assert f.tick() == 0
    assert f.runs() == ["50", "51", "52", "31", "22"]


def test_a_breakage_filed_by_the_tick_itself_goes_before_everything_else_too(f):
    f.set("base-breakage", "fix")
    f.side("sync-31", 31, "done")
    f.seed.issue(31, "open", "orch:done", "orch:sync")
    f.broken()
    f.clone.addable("the-ci-of-main-fails-suite")

    assert f.tick() == 0
    assert f.runs() == [str(FILED), "31"]


def test_with_a_full_cap_a_breakage_waits_and_a_sync_request_uses_its_slot(f):
    f.set("cap", "2")
    f.claim(90, host="otherhost")
    f.claim(91, host="otherhost")
    f.side("sync-31", 31, "done")
    f.seed.issue(31, "open", "orch:done", "orch:sync")
    f.breakage(50)

    assert f.tick() == 0
    assert (f.runs(), f.seed.claim_held(50)) == (["31"], False)


def test_after_a_failed_listing_no_breakage_goes_before_other_work_on_that_tick(f):
    f.set("cap", "1")
    f.flowing(22, "review", "orch:review", "ready-for-agent")
    f.breakage(50)
    f.seed.fail_times(LISTING, 1, "HTTP 502")

    assert f.tick() == 0
    assert f.runs() == ["22"]


def test_an_untrusted_issue_with_the_label_goes_before_nothing(f):
    f.set("cap", "1")
    f.flowing(22, "review", "orch:review", "ready-for-agent")
    f.breakage(50)
    f.seed.authorship(50, "eve", "NONE")

    assert f.tick() == 0
    assert f.runs() == ["22"]


# --- the base -----------------------------------------------------------------------


def test_the_fix_of_another_base_than_the_configured_one_has_that_base_recorded(f):
    f.breakage(50, base="uat")

    assert f.tick() == 0
    [(argv, how)] = f.children.of("base")
    assert argv[1:] == ["base", "set", "uat", "--flow"]
    assert (how["cwd"], how["env"]["ORCH_AUTOPILOT"]) == (f.side_of(50), "1")
    assert f.base_recorded(f.side_of(50)) == "uat"
    assert f.runs() == ["50"]


def test_the_fix_of_a_base_whose_name_ends_in_a_no_break_space_has_it_recorded_whole(f):
    f.breakage(50, base="foo\u00a0")

    assert f.tick() == 0
    assert (f.runs(), f.base_recorded(f.side_of(50))) == (["50"], "foo\u00a0")


def test_the_fix_of_the_configured_base_has_nothing_recorded_afresh(f):
    f.breakage(50)

    assert f.tick() == 0
    assert (f.children.of("base"), f.runs()) == ([], ["50"])


def test_a_base_that_could_not_be_recorded_stops_the_issue_and_a_later_pickup_records_it(f):
    f.breakage(50, base="uat")
    f.children.fails["base"] = "orch: could not reach origin\n"

    assert f.tick() == 0
    assert (f.runs(), f.labels(50)) == ([], sorted(["base-broken", "needs-human", *READY_SPEC]))
    [stop] = f.seed.comments_of(50)
    assert stop.startswith("<!-- orch:failure spec -->\n")
    assert "step base set failed: `orch: could not reach origin`" in stop

    f.children.fails.clear()
    f.added("breakage-50")
    f.seed.labels(50, "base-broken", *READY_SPEC)
    assert f.tick() == 0
    assert (f.runs(), f.base_recorded(f.side_of(50))) == (["50"], "uat")


def test_a_flow_that_has_a_branch_keeps_its_base(f):
    f.breakage(50, "orch:implement", "ready-for-agent", base="uat")
    side = f.side("breakage-50", 50, "implement")
    hold_flow(Path(side), slug="breakage-50", issue=50, phase="implement", base="main",
              branch="orch/50-breakage-50")

    assert f.tick() == 0
    assert (f.children.of("base"), f.runs()) == ([], ["50"])


@pytest.mark.parametrize("spoil, reason", [
    (lambda f: f.seed.fail("adapter_issue_body", "HTTP 502"),
     "could not read the issue's body: HTTP 502"),
    (lambda f: f.seed.body(50, "The base is broken.\n"),
     "the issue is labelled base-broken, but the first line of its body is not the watcher's"
     " marker, which names the base branch"),
], ids=["a failed read", "no marker"])
def test_a_base_that_cannot_be_read_from_the_issue_stops_it(f, spoil, reason):
    f.breakage(50, base="uat")
    spoil(f)

    assert f.tick() == 0
    assert f.runs() == []
    assert "step base set failed: " + reason in f.seed.comments_of(50)[-1]
