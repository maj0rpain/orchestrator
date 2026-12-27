"""`orch.sh autopilot tick` waiting for a rerun of a base's failed jobs that GitHub
accepted and does not show yet: which Actions runs it asks for again, when it files
the issue and what that says of the rerun, and what a record of the accepted reruns
that is damaged or cannot be written costs - run in-process through autopilot.run on
the tick fixture of test_autopilot_breakage_issue.py, against the gh fake, which
leaves a commit's checks as seeded after a rerun, and the git fake. Each case moves
the clock between ticks and asserts the Actions runs rerun, the issues filed and the
tick's messages."""
from __future__ import annotations

import json
import os

import pytest

from conftest import API_LIMIT, iso
from orch.gh_fake import SeededCheck
from test_autopilot_base_breakage import RERUN, failed
from test_autopilot_breakage_issue import FILED, FORBIDDEN, t  # noqa: F401 - t is a fixture
from test_autopilot_merge_queue import HOUR, OLDER, PASSED, TIP
from test_autopilot_session import refuse_replace_onto
from test_autopilot_tick import NOW

NEWER = "4" * 40
NOT_SHOWN = "GitHub accepted the rerun of Actions run %d but showed none within an hour."
RERAN = "the CI of main fails at %s: reran the failed jobs of Actions run %d\n"


def assert_waits(t, capsys, seconds, *reruns):
    """A tick <seconds> past NOW leaves the Actions runs rerun at <reruns>, files
    nothing and says nothing."""
    t.after(seconds)
    assert t.tick() == 0
    assert (t.seed.reruns(), t.filed()) == ([str(run) for run in reruns], [])
    assert capsys.readouterr() == ("", "")


# --- the wait -----------------------------------------------------------------------


def test_an_accepted_rerun_not_shown_yet_is_waited_for_and_not_asked_for_again(t, capsys):
    t.broken(failed(42))
    assert t.tick() == 0
    assert capsys.readouterr() == (RERAN % (TIP, 42), "")

    assert_waits(t, capsys, 60, 42)
    assert_waits(t, capsys, HOUR - 1, 42)


def test_a_rerun_accepted_an_hour_ago_and_still_not_shown_files_the_issue(t):
    t.broken(failed(42))
    assert t.tick() == 0

    t.after(HOUR)
    assert t.tick() == 0
    assert (t.seed.reruns(), t.filed()) == (["42"], [FILED])
    assert t.section("What the rerun did") == "- " + NOT_SHOWN % 42


def test_a_newer_commit_that_fails_meanwhile_gets_no_rerun_and_the_older_one_s_is_judged(
        t, capsys):
    t.broken(failed(42))
    assert t.tick() == 0
    capsys.readouterr()
    t.base(NEWER, TIP, OLDER)
    t.seed.commit_checks(NEWER, failed(43))

    assert_waits(t, capsys, HOUR - 1, 42)
    t.after(HOUR)
    assert t.tick() == 0
    assert (t.seed.reruns(), t.filed()) == (["42"], [FILED])
    assert t.section("What the rerun did") == "- " + NOT_SHOWN % 42


def test_a_rerun_accepted_for_another_base_within_the_hour_leaves_both_waited_for(t, capsys):
    t.broken(failed(42))
    assert t.tick() == 0
    t.open_pr(7, 12, base="uat")
    t.broken(failed(43), tip=NEWER, name="uat")
    t.after(600)
    assert t.tick() == 0
    capsys.readouterr()

    assert_waits(t, capsys, 1200, 42, 43)


def refused_first(t):
    """GitHub refuses the first rerun a tick asks for, as it does on every such tick,
    and accepts the others."""
    t.seed.fail_times(RERUN, 1, FORBIDDEN)


def test_a_refused_run_beside_an_accepted_one_is_warned_of_and_filed_at_the_accepted_one_s_hour(
        t, capsys):
    t.broken(failed(42), failed(43, "docs"))
    for since in (0, HOUR - 1, HOUR):
        assert t.filed() == []
        refused_first(t)
        t.after(since)
        assert t.tick() == 0
        assert capsys.readouterr().err == (
            "orch: the CI of main fails at %s: GitHub refused to rerun the failed jobs of Actions"
            " run 42: %s\n" % (TIP, FORBIDDEN))

    assert (t.seed.reruns(), t.filed()) == (["43"], [FILED])
    assert t.section("What the rerun did") == (
        "- Actions run 42 was not rerun: GitHub refused: `%s`\n- %s" % (FORBIDDEN, NOT_SHOWN % 43))


@pytest.mark.parametrize("answer", ["HTTP 502", API_LIMIT],
                         ids=["by itself", "with a GitHub pause"])
def test_a_run_with_no_answer_is_asked_for_again_without_the_accepted_one(t, answer):
    t.broken(failed(42), failed(43, "docs"))
    t.seed.fail_times_after(RERUN, 1, 1, answer)
    assert t.tick() == 0
    assert t.seed.reruns() == ["42"]

    # Past the pause, and within the hour.
    t.after(HOUR - 60)
    assert t.tick() == 0
    assert (t.seed.reruns(), t.filed()) == (["42", "43"], [])


# --- once GitHub shows the rerun ----------------------------------------------------


@pytest.mark.parametrize("shown, filed, result", [
    (SeededCheck("pending", "suite", attempt="2", run="42"), [], None),
    (failed(42, attempt=2), [FILED],
     "- The failed jobs of Actions run 42 were rerun once and failed again."),
    (SeededCheck("pass", "suite", attempt="2", run="42"), [], None),
], ids=["still running", "failed again", "passed"])
def test_a_rerun_shown_after_all_is_judged_by_what_github_shows(t, shown, filed, result):
    t.broken(failed(42))
    assert t.tick() == 0
    t.after(60)
    assert t.tick() == 0

    t.seed.commit_checks(TIP, PASSED, shown)
    t.seed.run_started(42, iso(NOW + 90))
    t.after(120)
    assert t.tick() == 0
    assert (t.seed.reruns(), t.filed()) == (["42"], filed)
    if filed:
        assert t.section("What the rerun did") == result


def test_the_hour_of_a_rerun_shown_running_counts_from_its_own_start(t, capsys):
    t.broken(failed(42))
    assert t.tick() == 0
    capsys.readouterr()
    t.seed.commit_checks(TIP, PASSED, SeededCheck("pending", "suite", attempt="2", run="42"))
    t.seed.run_started(42, iso(NOW + HOUR // 2))

    assert_waits(t, capsys, HOUR, 42)
    t.after(HOUR // 2 + HOUR)
    assert t.tick() == 0
    assert (t.seed.reruns(), t.filed()) == (["42"], [FILED])
    assert t.section("What the rerun did") == (
        "- The rerun of Actions run 42 did not finish within an hour.")


# --- the record ---------------------------------------------------------------------


def test_with_a_lost_record_the_run_is_asked_for_once_more(t, capsys):
    t.broken(failed(42))
    assert t.tick() == 0
    os.remove(t.path("base-reruns"))
    t.after(60)
    assert t.tick() == 0
    assert (t.seed.reruns(), t.filed()) == (["42", "42"], [])
    capsys.readouterr()

    assert_waits(t, capsys, 120, 42, 42)


@pytest.mark.parametrize("since", ["soon", None, True, 0, NOW + 0.5, NOW + 9999],
                         ids=["a text", "null", "a boolean", "zero", "a fraction", "in the future"])
def test_a_bad_entry_of_the_record_costs_its_own_run_alone(t, capsys, since):
    t.broken(failed(42), failed(43, "docs"))
    t.put("base-reruns", json.dumps({"42": int(NOW) - 60, "43": since}))
    assert t.tick() == 0
    assert (t.seed.reruns(), t.filed()) == (["43"], [])
    capsys.readouterr()

    assert_waits(t, capsys, 60, 43)


def test_an_entry_whose_run_has_5000_digits_is_skipped_and_the_others_hold(t, capsys):
    t.broken(failed(42), failed(43, "docs"))
    t.put("base-reruns", '{"%s": %d, "42": %d}\n' % ("1" * 5000, NOW - 60, NOW - 60))
    assert t.tick() == 0
    assert (t.seed.reruns(), t.filed()) == (["43"], [])
    assert json.loads(t.text("base-reruns")) == {"42": NOW - 60, "43": NOW}
    assert capsys.readouterr().err == ""


def test_a_record_that_cannot_be_written_is_warned_of_and_left_as_it_was(t, capsys, monkeypatch):
    t.broken(failed(42), failed(43, "docs"))
    t.put("base-reruns", json.dumps({"43": int(NOW) - 60}))
    refuse_replace_onto(monkeypatch, t.path("base-reruns"))
    # The base after main, whose rerun failed already.
    t.open_pr(7, 12, base="uat")
    t.broken(failed(44, attempt=2), tip=NEWER, name="uat")

    assert t.tick() == 0
    assert (t.seed.reruns(), t.filed()) == (["42"], [FILED])
    assert capsys.readouterr().err == (
        "orch: could not write the record of accepted reruns %s: the runs just rerun are judged"
        " by what GitHub shows\n" % t.path("base-reruns"))

    t.after(60)
    assert t.tick() == 0
    assert (t.seed.reruns(), t.filed()) == (["42", "42"], [FILED])
