"""What the dashboard's server takes from the history files, over HTTP: the
times of the running flows, what became done or ended in the last 24 hours,
and the typical times. test_dashboard.py's Machine serves the volumes, with a
clock each case may move."""
from __future__ import annotations

import json

import pytest

from conftest import iso
from test_dashboard import (  # noqa: F401 - machine is a fixture
    NOW, machine, running, said, text, tool)

MINUTE = 60
HOUR = 60 * MINUTE
DAY = 24 * HOUR
FORMAT_LINE = '{"format": 1}\n'


def ended(issue, phase, start, end, result="continues", title="Add a cart"):
    """The history file's line of a session of #<issue>, with its newline."""
    return json.dumps({"issue": issue, "title": title, "phase": phase, "start": iso(start),
                       "end": iso(end), "result": result}) + "\n"


def flow_done(issue, done_at, spec=4 * MINUTE, implement=8 * MINUTE, review=6 * MINUTE, **changes):
    """The lines of a flow that ran its three sessions back to back, the last
    ending at <done_at>."""
    reviewed = done_at - review
    built = reviewed - implement
    return (ended(issue, "spec", built - spec, built, "finished", **changes)
            + ended(issue, "implement", built, reviewed, "finished", **changes)
            + ended(issue, "review", reviewed, done_at, "finished", **changes))


def history_put(machine, project, *lines, first=FORMAT_LINE):
    """<lines> as the history file of the autopilot <project>, after the line
    <first>."""
    path = machine.directory / project / ".orchestrator" / "autopilot" / "history.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(first + "".join(lines))
    return path


# --- running now -----------------------------------------------------------------


def test_a_running_flow_shows_its_total_and_its_stages_so_far(machine):
    machine.status("shop", running=[running(7, started_at=iso(NOW - 10 * MINUTE))])
    history_put(machine, "shop",
                ended(7, "spec", NOW - 60 * MINUTE, NOW - 55 * MINUTE),
                ended(7, "spec", NOW - 54 * MINUTE, NOW - 50 * MINUTE, "finished"),
                ended(7, "implement", NOW - 49 * MINUTE, NOW - 40 * MINUTE),
                ended(8, "spec", NOW - 90 * MINUTE, NOW - 80 * MINUTE))

    [item] = machine.data()["running"]

    assert item["times"] == {
        "total": 60 * MINUTE, "waiting": 32 * MINUTE,
        "stages": {"spec": 9 * MINUTE, "implement": 19 * MINUTE, "review": None}}


def test_a_running_sync_session_shows_its_own_time_and_steps_and_no_flows(machine):
    log = "7-sync-20270115-075800.log"
    machine.status("shop", running=[
        running(7, phase="sync", started_at=iso(NOW - 2 * MINUTE), log=log)])
    machine.log_put("shop", log, said(text("I merge main.")),
                    said(tool("Bash", command="git merge", description="Merge main")))
    history_put(machine, "shop", flow_done(7, NOW - DAY))

    [item] = machine.data()["running"]

    assert (item["issue"], item["project"], item["phase"]) == (7, "shop", "sync")
    assert (item["age"], item["times"]) == (2 * MINUTE, None)
    assert item["steps"] == [
        {"tool": None, "text": "I merge main."}, {"tool": "Bash", "text": "Merge main"}]


def test_a_session_that_ended_since_the_status_file_was_written_counts_once(machine):
    machine.status("shop", running=[running(7, started_at=iso(NOW - 10 * MINUTE))])
    history_put(machine, "shop",
                ended(7, "implement", NOW - 10 * MINUTE + 1, NOW - 4 * MINUTE, "finished"))

    [item] = machine.data()["running"]

    assert item["times"]["stages"]["implement"] == 6 * MINUTE - 1


@pytest.mark.parametrize("waited, shown", [(300, None), (301, 301)])
def test_waiting_shows_when_it_is_more_than_five_minutes(machine, waited, shown):
    machine.status("shop", running=[running(7, started_at=iso(NOW - MINUTE))])
    history_put(machine, "shop",
                ended(7, "spec", NOW - 2 * MINUTE - waited, NOW - MINUTE - waited))

    assert machine.data()["running"][0]["times"]["waiting"] == shown


# --- done in the last 24 hours ---------------------------------------------------


def test_a_flow_done_in_the_last_day_shows_its_total_waiting_and_stages(machine):
    machine.status("shop")
    history_put(machine, "shop",
                ended(7, "spec", NOW - 5 * HOUR, NOW - 5 * HOUR + 4 * MINUTE, "asked"),
                ended(7, "spec", NOW - 3 * HOUR, NOW - 3 * HOUR + 2 * MINUTE, "finished"),
                ended(7, "implement", NOW - 3 * HOUR + 2 * MINUTE, NOW - 2 * HOUR, "finished"),
                ended(7, "review", NOW - 2 * HOUR, NOW - HOUR, "finished"))

    data = machine.data()

    assert data["done"] == [{
        "project": "shop", "issue": 7, "url": "https://github.com/acme/shop/issues/7",
        "title": "Add a cart", "age": HOUR,
        "times": {"total": 4 * HOUR, "waiting": 2 * HOUR - 4 * MINUTE,
                  "stages": {"spec": 6 * MINUTE, "implement": 58 * MINUTE, "review": HOUR}}}]
    assert data["other_sessions"] == []


def test_every_other_session_that_ended_in_the_last_day_shows_its_result(machine):
    machine.status("blog", repo="acme/blog")
    history_put(machine, "blog", ended(3, "spec", NOW - 2 * HOUR, NOW - HOUR, "asked"))
    machine.status("shop")
    history_put(machine, "shop",
                flow_done(7, NOW - 5 * HOUR),
                ended(7, "sync", NOW - 4 * HOUR, NOW - 4 * HOUR + MINUTE, "finished", title=None),
                ended(8, "implement", NOW - 26 * HOUR, NOW - 25 * HOUR),
                ended(8, "implement", NOW - 25 * HOUR, NOW - 24 * HOUR, "limited"))

    data = machine.data()

    assert [(item["project"], item["issue"], item["phase"], item["result"], item["time"],
             item["age"]) for item in data["other_sessions"]] == [
        ("blog", 3, "spec", "asked", HOUR, HOUR),
        ("shop", 7, "sync", "finished", MINUTE, 4 * HOUR - MINUTE),
        ("shop", 8, "implement", "limited", HOUR, DAY)]
    # The title another session of the issue has stands in for a missing one.
    assert data["other_sessions"][1]["title"] == "Add a cart"
    assert [item["issue"] for item in data["done"]] == [7]


def test_a_session_whose_title_and_result_are_not_text_is_listed_without_them(machine):
    machine.status("shop")
    history_put(machine, "shop",
                ended(7, "spec", NOW - 2 * HOUR, NOW - HOUR, result=["finished"], title=5))

    [item] = machine.data()["other_sessions"]

    assert (item["issue"], item["title"], item["result"]) == (7, None, "unknown")


def test_a_flow_done_longer_ago_is_not_listed(machine):
    machine.status("shop")
    history_put(machine, "shop", flow_done(7, NOW - DAY), flow_done(8, NOW - DAY - 1))

    data = machine.data()

    assert ([item["issue"] for item in data["done"]], data["other_sessions"]) == ([7], [])


def test_the_done_flows_of_all_repos_are_mixed_the_newest_first(machine):
    for project, done_at in ("blog", NOW - 2 * HOUR), ("shop", NOW - HOUR):
        machine.status(project)
        history_put(machine, project, flow_done(7, done_at))

    assert [item["project"] for item in machine.data()["done"]] == ["shop", "blog"]


def test_a_session_after_a_done_flow_stepped_back_is_listed_beside_it(machine):
    machine.status("shop")
    history_put(machine, "shop", flow_done(7, NOW - 5 * HOUR),
                ended(7, "implement", NOW - 2 * HOUR, NOW - HOUR, "failed"))

    data = machine.data()

    assert data["done"][0]["times"]["total"] == 18 * MINUTE
    assert [item["result"] for item in data["other_sessions"]] == ["failed"]


# --- typical times ---------------------------------------------------------------


def flows_spread(count, **changes):
    """<count> done flows, from #1 on, the last one done an hour ago and each
    earlier one an hour before the next, with 1, 2, 3 ... minutes of review."""
    return "".join(flow_done(n, NOW - (count + 1 - n) * HOUR, review=n * MINUTE, **changes)
                   for n in range(1, count + 1))


def test_typical_times_are_the_median_and_what_the_slowest_tenth_exceeds(machine):
    machine.status("shop")
    history_put(machine, "shop", flows_spread(20))

    [typical] = machine.data()["typical_times"]

    assert (typical["project"], typical["flows"]) == ("shop", 20)
    assert typical["times"] == {
        "spec": {"median": 4 * MINUTE, "slow": 4 * MINUTE},
        "implement": {"median": 8 * MINUTE, "slow": 8 * MINUTE},
        # Of 1 to 20 minutes, two are longer than 18.
        "review": {"median": 10 * MINUTE + 30, "slow": 18 * MINUTE},
        "total": {"median": 22 * MINUTE + 30, "slow": 30 * MINUTE}}


@pytest.mark.parametrize("count, slow", [(5, 5), (9, 9), (10, 9), (19, 18)])
def test_the_slowest_tenth_of_a_few_flows_is_whole_flows(machine, count, slow):
    machine.status("shop")
    history_put(machine, "shop", flows_spread(count))

    [typical] = machine.data()["typical_times"]

    assert typical["times"]["review"]["slow"] == slow * MINUTE


def test_fewer_than_five_flows_done_in_the_last_thirty_days_have_no_typical_times(machine):
    machine.status("shop")
    history_put(machine, "shop", flow_done(9, NOW - 30 * DAY - 1), flows_spread(4))

    assert machine.data()["typical_times"] == [{"project": "shop", "flows": 4, "times": None}]


def test_a_flow_done_thirty_days_ago_counts_for_the_typical_times(machine):
    machine.status("shop")
    history_put(machine, "shop", flow_done(9, NOW - 30 * DAY), flows_spread(4))

    [typical] = machine.data()["typical_times"]

    assert (typical["flows"], typical["times"] is None) == (5, False)


def test_a_stage_that_no_flow_had_a_session_of_has_no_typical_time(machine):
    machine.status("shop")
    history_put(machine, "shop", *(
        ended(n, "review", NOW - n * HOUR, NOW - n * HOUR + MINUTE, "finished")
        for n in range(1, 6)))

    [typical] = machine.data()["typical_times"]

    assert typical["times"]["spec"] is None
    assert typical["times"]["total"] == {"median": MINUTE, "slow": MINUTE}


# --- a history that cannot be used as it is --------------------------------------


@pytest.mark.parametrize("skipped", [
    pytest.param('{"issue": 8, "title": "Cut sh\n', id="cut short"),
    pytest.param("[" * 100_000 + "\n", id="nested too deep"),
    pytest.param('{"issue": 8, "phase": "spec", "start": "soon", "end": "later"}\n', id="no time"),
    pytest.param(ended(8, "spec", NOW - MINUTE, NOW - HOUR), id="ends before it starts")])
def test_a_line_that_is_no_session_is_skipped(machine, skipped):
    machine.status("shop")
    history_put(machine, "shop", flow_done(7, NOW - HOUR), skipped,
                ended(9, "spec", NOW - 2 * MINUTE, NOW - MINUTE))

    data = machine.data()

    assert [item["issue"] for item in data["done"]] == [7]
    assert [item["issue"] for item in data["other_sessions"]] == [9]


def test_a_history_not_filled_yet_is_read_and_a_missing_one_is_empty(machine):
    machine.status("blog", repo="acme/blog")
    machine.status("shop", running=[running(7, started_at=iso(NOW - MINUTE))])
    history_put(machine, "blog", flow_done(3, NOW - HOUR), first="")

    data = machine.data()

    assert [repo["history"] for repo in data["repos"]] == ["known", "known"]
    assert [item["issue"] for item in data["done"]] == [3]
    assert data["running"][0]["times"]["total"] == MINUTE


def test_a_history_of_an_unknown_format_costs_only_what_comes_from_it(machine):
    machine.status("blog", repo="acme/blog")
    history_put(machine, "blog", flow_done(3, NOW - HOUR))
    machine.status("shop", running=[running(7)])
    history_put(machine, "shop", flow_done(8, NOW - HOUR), first='{"format": 2}\n')

    data = machine.data()

    assert [(repo["state"], repo["history"]) for repo in data["repos"]] == [
        ("reporting", "known"), ("reporting", "needs-update")]
    assert [(item["issue"], item["age"], item["times"]) for item in data["running"]] == [
        (7, 10 * MINUTE, None)]
    assert [item["project"] for item in data["done"]] == ["blog"]
    assert [typical["project"] for typical in data["typical_times"]] == ["blog"]


def test_a_history_file_that_is_a_link_is_not_read(machine, tmp_path):
    machine.status("shop")
    path = history_put(machine, "shop", flow_done(7, NOW - HOUR))
    path.rename(tmp_path / "elsewhere.jsonl")
    path.symlink_to(tmp_path / "elsewhere.jsonl")

    data = machine.data()

    assert ([repo["history"] for repo in data["repos"]], data["done"]) == (["broken"], [])
