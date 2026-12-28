"""The dashboard's server, over HTTP on a directory of autopilot volumes built
in tmp_path, with a clock each case may move."""
from __future__ import annotations

import contextlib
import http.client
import json
import os
import re
import subprocess
import sys
import threading
from html.parser import HTMLParser
from pathlib import Path

import pytest

from conftest import iso, stop
from orch import dashboard
from orch.common import subshell

NOW = 1_800_000_000


def asked(port, path, method="GET", host="localhost"):
    """The answer of the dashboard on <port> to <method> <path> addressed to
    <host>, and its body."""
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        connection.request(method, path, headers={"Host": host})
        answer = connection.getresponse()
        return answer, answer.read()
    finally:
        connection.close()


class Machine:
    """The volumes under <directory>, one per autopilot, and the running
    dashboard <server> over them. <changelog> is the text the plugin's public
    changelog holds, None where it cannot be read, <connected> is cleared to
    hold up its reads, and <reads> counts them."""

    def __init__(self, directory):
        self.directory = directory
        self.now = NOW
        self.changelog = "# Changelog\n\n## 3.1.0\n\nCarts are shared.\n"
        self.connected = threading.Event()
        self.connected.set()
        self.reads = 0
        self.server = dashboard.DashboardServer(str(directory), ("127.0.0.1", 0), "desk",
                                                  lambda: self.now, self.changelog_read)

    def changelog_read(self):
        """The outside read of the changelog, replaced by a local one."""
        self.reads += 1
        self.connected.wait(10)
        if self.changelog is None:
            raise OSError("no connection")
        return self.changelog

    def status_put(self, project, content):
        """<content> as the status file of the autopilot <project>."""
        path = self.directory / project / ".orchestrator" / "autopilot" / "status.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
        return path

    def status(self, project, repo="acme/shop", written=NOW, version="3.1.0", **parts):
        """A whole status file, each of <parts> read when it was written."""
        read = {name: {"read_at": iso(written), "items": items} for name, items in parts.items()}
        return self.status_put(project, json.dumps(
            {"format": 1, "written_at": iso(written), "repo": repo, "version": version,
             "cap": 2, "sync_slots": 1, **read}))

    def log_put(self, project, name, *lines, changed=NOW):
        """<lines>, each bytes or an event to write as JSON, as the session
        log <name> of the autopilot <project>, last changed at <changed>."""
        path = self.directory / project / ".orchestrator" / "autopilot" / "logs" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        written = [line if isinstance(line, bytes) else json.dumps(line).encode() for line in lines]
        path.write_bytes(b"".join(line + b"\n" for line in written))
        os.utime(path, (changed, changed))
        return path

    def ask(self, path, **how):
        """The server's answer to <path>, as asked."""
        return asked(self.server.server_address[1], path, **how)

    def data(self):
        """What the page is given to show."""
        answer, body = self.ask("/data.json")
        assert answer.status == 200
        return json.loads(body)


@contextlib.contextmanager
def served(server):
    """<server> answering requests while entered, and closed on leaving."""
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.001})
    thread.start()
    try:
        yield
    finally:
        server.shutdown()
        thread.join()
        server.server_close()


@pytest.fixture
def machine(tmp_path):
    made = Machine(tmp_path / "volumes")
    with served(made.server):
        yield made


def test_a_reporting_autopilot_is_listed_with_its_repo_and_version(machine):
    machine.status("shop")

    [repo] = machine.data()["repos"]

    assert (repo["project"], repo["repo"]) == ("shop", "acme/shop")
    assert (repo["state"], repo["version"]) == ("reporting", "3.1.0")


def test_a_status_file_older_than_three_minutes_is_not_reporting(machine):
    machine.status("shop")

    machine.now = NOW + 180
    assert machine.data()["repos"][0]["state"] == "reporting"
    machine.now = NOW + 181
    [repo] = machine.data()["repos"]
    assert (repo["state"], repo["age"]) == ("silent", 181)


def test_a_missing_or_unknown_status_file_needs_an_update_under_its_projects_name(machine):
    (machine.directory / "bare").mkdir(parents=True)
    machine.status_put("later", json.dumps({"format": 2, "written_at": iso(NOW), "repo": "a/b"}))

    repos = machine.data()["repos"]

    assert [(repo["project"], repo["repo"], repo["state"]) for repo in repos] == [
        ("bare", None, "needs-update"), ("later", None, "needs-update")]


@pytest.mark.parametrize("content", [
    pytest.param('{"format": 1, "written_at": "2027-', id="cut short"),
    pytest.param("", id="empty"),
    pytest.param("[]", id="no object"),
    pytest.param("[" * 100_000, id="nested too deep"),
    pytest.param('{"format": 1, "repo": "acme/shop"}', id="no time written"),
    pytest.param('{"format": 1, "written_at": 5}', id="no time")])
def test_a_broken_status_file_affects_only_its_own_entry(machine, content):
    machine.status_put("broken", content)
    machine.status("shop", running=[running(7)])

    data = machine.data()

    assert [(repo["project"], repo["state"]) for repo in data["repos"]] == [
        ("broken", "broken"), ("shop", "reporting")]
    assert [item["issue"] for item in data["running"]] == [7]


def test_a_status_file_with_a_number_of_5000_digits_still_tells_the_rest(machine):
    path = machine.status("shop", running=[running(7)])
    # Written as text: json.dumps refuses so long an integer.
    path.write_text(path.read_text().replace('"cap": 2', '"cap": ' + "9" * 5000))

    data = machine.data()

    assert ([repo["state"] for repo in data["repos"]],
            [item["issue"] for item in data["running"]]) == (["reporting"], [7])


def running(n, **changes):
    """An item of the running part: issue #n, whose session of this clone
    runs."""
    return {"issue": n, "title": "Add a cart", "phase": "implement", "started_at": iso(NOW - 600),
            "log": "%d-implement-20270115-080000.log" % n, "alive": True, "tickets": [], **changes}


def human(n, **changes):
    """An item of the needs_human part: issue #n, which asks a question."""
    return {"issue": n, "title": "Pick a colour", "phase": "spec", "kind": "question",
            "url": "https://github.com/acme/shop/issues/%d#issuecomment-1" % n,
            "commented_at": iso(NOW - 60), **changes}


def upcoming(n, **changes):
    """An item of the up_next part: issue #n, which waits for a place."""
    return {"issue": n, "title": "Ship it", "phase": "review", "reason": "no-place",
            "blockers": [], **changes}


def test_a_running_issue_shows_its_phase_age_and_tickets_with_links(machine):
    machine.status("shop", running=[running(7, tickets=[8])])

    [item] = machine.data()["running"]

    assert item == {
        "project": "shop", "issue": 7, "url": "https://github.com/acme/shop/issues/7",
        "title": "Add a cart", "phase": "implement", "age": 600, "alive": True, "steps": [],
        "times": {"total": 600, "waiting": None,
                  "stages": {"spec": None, "implement": 600, "review": None}},
        "tickets": [{"name": "#8", "url": "https://github.com/acme/shop/issues/8"}]}


def test_an_issue_that_needs_the_human_links_to_its_comment(machine):
    machine.status("shop", needs_human=[human(9)])

    [item] = machine.data()["needs_human"]

    assert item == {
        "project": "shop", "issue": 9, "url": "https://github.com/acme/shop/issues/9",
        "title": "Pick a colour", "phase": "spec", "kind": "question", "age": 60,
        "comment_url": "https://github.com/acme/shop/issues/9#issuecomment-1"}


def test_a_link_that_is_no_web_address_gives_way_to_the_issues(machine):
    machine.status("shop", needs_human=[human(9, url="javascript:alert(1)")])

    [item] = machine.data()["needs_human"]

    assert item["comment_url"] == "https://github.com/acme/shop/issues/9"


def test_an_issue_up_next_shows_its_reason_and_its_blockers_with_links(machine):
    machine.status("shop", repo="ghe.example/acme/shop", up_next=[
        upcoming(4), upcoming(5, reason="blocked", blockers=["#3", "acme/tools#2", "soon"])])

    [free, blocked] = machine.data()["up_next"]

    assert (free["issue"], free["reason"], free["blockers"]) == (4, "no-place", [])
    assert (blocked["reason"], blocked["url"]) == (
        "blocked", "https://ghe.example/acme/shop/issues/5")
    assert blocked["blockers"] == [
        {"name": "#3", "url": "https://ghe.example/acme/shop/issues/3"},
        {"name": "acme/tools#2", "url": "https://ghe.example/acme/tools/issues/2"},
        {"name": "soon", "url": None}]


OVER_LONG = "9" * 5000  # more digits than Python converts to a number


@pytest.mark.parametrize("section, item, field", [
    ("up_next", upcoming(5, reason="blocked", blockers=["#" + OVER_LONG]), "blockers"),
    ("running", running(5, tickets=[OVER_LONG]), "tickets"),
], ids=["blocker", "ticket"])
def test_an_over_long_reference_is_a_name_with_no_link(machine, section, item, field):
    machine.status("blog", repo="acme/blog", **{section: [item]})
    machine.status("shop", **{section: [{**item, field: []}]})

    [odd, other] = machine.data()[section]

    assert odd[field] == [{"name": "#" + OVER_LONG, "url": None}]
    assert (other["project"], other["issue"]) == ("shop", 5)


def test_a_reference_is_linked_up_to_nine_digits(machine):
    machine.status("shop", up_next=[upcoming(5, blockers=["#123456789", "#1234567890"])])

    [item] = machine.data()["up_next"]

    assert item["blockers"] == [
        {"name": "#123456789", "url": "https://github.com/acme/shop/issues/123456789"},
        {"name": "#1234567890", "url": None}]


def test_the_items_of_all_repos_are_mixed(machine):
    machine.status("blog", repo="acme/blog",
                   running=[running(1, started_at=iso(NOW - 60)), running(2, started_at=None)],
                   needs_human=[human(3, commented_at=None), human(4, commented_at=iso(NOW - 60))],
                   up_next=[upcoming(5), upcoming(6)])
    machine.status("shop",
                   running=[running(1, started_at=iso(NOW - 90))],
                   needs_human=[human(3, commented_at=iso(NOW - 90))],
                   up_next=[upcoming(9), upcoming(8)])

    data = machine.data()

    def order(section):
        return [(item["project"], item["issue"]) for item in data[section]]

    # The longest first, those of no known time last, and each repo's own
    # order kept in what comes next.
    assert order("running") == [("shop", 1), ("blog", 1), ("blog", 2)]
    assert order("needs_human") == [("shop", 3), ("blog", 4), ("blog", 3)]
    assert order("up_next") == [("blog", 5), ("shop", 9), ("blog", 6), ("shop", 8)]


def merge(pr, ago, **changes):
    """An item of merge_queue's merged list: PR #<pr> of issue #7, merged alone <ago>
    seconds before NOW."""
    return {"issue": 7, "title": "Add a cart", "pr": pr, "merged_at": iso(NOW - ago),
            "batch_pr": None, **changes}


def waits(issue, pr, **changes):
    """An item of merge_queue's approved list: PR #<pr> of issue #<issue> into main."""
    return {"issue": issue, "title": "Add a cart", "pr": pr, "base": "main", "in_batch": False,
            "batch_pr": None, "left_out": None, "reason": None, **changes}


def works(state, *prs, **changes):
    """An item of merge_queue's work list: main in <state> for 90 seconds, holding the PRs
    of <prs>, (issue, PR) each."""
    return {"base": "main", "state": state, "since": iso(NOW - 90), "batch_pr": None,
            "prs": [{"issue": issue, "title": "Add a cart", "pr": pr} for issue, pr in prs],
            "failing": [], "splitting": False, **changes}


def queue_put(machine, project, repo="acme/shop", queue=None, **lists):
    """The status file of the autopilot <project> for <repo>, with the running issue #1
    and the part merge_queue holding <lists>, or being <queue>."""
    path = machine.status(project, repo=repo, running=[running(1)])
    status = json.loads(path.read_text())
    if queue is None:
        queue = {"read_at": iso(NOW), "work": [], "approved": [], "merged": [], **lists}
    status["merge_queue"] = queue
    path.write_text(json.dumps(status))


def merged_order(machine):
    """The project and the PR of each recent merge the page shows, in its order."""
    return [(item["project"], item["pr"]["name"])
            for item in machine.data()["merge_queue"]["merged"]]


def test_a_recent_merge_links_its_pr_its_issue_and_its_batch_pr(machine):
    queue_put(machine, "shop", merged=[merge(12, 90, batch_pr=20)])

    assert machine.data()["merge_queue"]["merged"] == [{
        "project": "shop", "issue": 7, "url": "https://github.com/acme/shop/issues/7",
        "title": "Add a cart", "age": 90,
        "pr": {"name": "#12", "url": "https://github.com/acme/shop/pull/12"},
        "batch_pr": {"name": "#20", "url": "https://github.com/acme/shop/pull/20"}}]


def test_a_pr_merged_alone_names_no_batch_pr(machine):
    queue_put(machine, "shop", merged=[merge(12, 90)])

    [item] = machine.data()["merge_queue"]["merged"]

    assert item["batch_pr"] is None


def test_recent_merges_are_the_newest_first_whatever_their_repo(machine):
    queue_put(machine, "blog", "acme/blog", merged=[merge(1, 300), merge(2, 100)])
    queue_put(machine, "quiet", "acme/quiet")
    queue_put(machine, "shop", merged=[merge(3, 200), merge(4, 50)])

    assert merged_order(machine) == [
        ("shop", "#4"), ("blog", "#2"), ("shop", "#3"), ("blog", "#1")]


def test_a_merge_older_than_24_hours_is_left_out(machine):
    queue_put(machine, "shop", merged=[merge(1, 0), merge(2, 1)])

    machine.now = NOW + 86400
    assert merged_order(machine) == [("shop", "#1")]


def unapproved(*pairs):
    """merge_queue's list of the PRs without an approval, of <pairs>, (issue, PR) each."""
    return {"read_at": iso(NOW), "items": [
        {"issue": issue, "title": "Add a cart", "pr": pr} for issue, pr in pairs]}


def test_a_pr_without_an_approval_links_to_itself_and_its_issue(machine):
    queue_put(machine, "shop", unapproved=unapproved((7, 12)))

    assert machine.data()["merge_queue"] == {
        "work": [], "approved": [], "merged": [], "unapproved": [{
            "project": "shop", "issue": 7, "url": "https://github.com/acme/shop/issues/7",
            "title": "Add a cart",
            "pr": {"name": "#12", "url": "https://github.com/acme/shop/pull/12"}}]}


def test_prs_without_an_approval_are_each_repo_s_oldest_issue_first_the_repos_in_turn(machine):
    queue_put(machine, "blog", "acme/blog", unapproved=unapproved((9, 1), (5, 2), (7, 3)))
    queue_put(machine, "quiet", "acme/quiet")
    queue_put(machine, "shop", unapproved=unapproved((30, 5), (4, 6)))

    assert [(item["project"], item["issue"])
            for item in machine.data()["merge_queue"]["unapproved"]] == [
        ("blog", 5), ("shop", 4), ("blog", 7), ("shop", 30), ("blog", 9)]


def test_an_approved_pr_links_its_pr_and_its_issue_and_says_where_it_waits(machine):
    queue_put(machine, "shop", approved=[waits(7, 12, base="uat", in_batch=True)])

    assert machine.data()["merge_queue"]["approved"] == [{
        "project": "shop", "issue": 7, "url": "https://github.com/acme/shop/issues/7",
        "title": "Add a cart", "base": "uat", "in_batch": True, "reason": None,
        "pr": {"name": "#12", "url": "https://github.com/acme/shop/pull/12"}}]


def test_an_approved_pr_left_out_of_the_batch_says_why(machine):
    queue_put(machine, "shop", approved=[
        waits(7, 12, batch_pr=20, left_out="checks-failed", reason="base-conflict"),
        waits(8, 13, batch_pr=20, left_out="workflows", reason="workflows")])

    assert [(item["pr"]["name"], item["reason"])
            for item in machine.data()["merge_queue"]["approved"]] == [
        ("#12", "base-conflict"), ("#13", "workflows")]


def test_the_work_under_way_links_its_prs_and_its_batch_pr_and_says_for_how_long(machine):
    queue_put(machine, "shop", work=[works("held", (7, 12), (8, 13), batch_pr=20,
                                           failing=["pytest"], splitting=True)])

    assert machine.data()["merge_queue"]["work"] == [{
        "project": "shop", "base": "main", "state": "held", "age": 90,
        "failing": ["pytest"], "splitting": True,
        "batch_pr": {"name": "#20", "url": "https://github.com/acme/shop/pull/20"},
        "prs": [{"project": "shop", "issue": issue, "title": "Add a cart",
                 "url": "https://github.com/acme/shop/issues/%d" % issue,
                 "pr": {"name": "#%d" % pr, "url": "https://github.com/acme/shop/pull/%d" % pr}}
                for issue, pr in ((7, 12), (8, 13))]}]


def test_a_failed_check_of_a_base_with_a_blank_name_is_said_in_words(machine):
    queue_put(machine, "shop", work=[works("ci", failing=["", " \t", "pytest"])])

    [item] = machine.data()["merge_queue"]["work"]

    assert item["failing"] == ["a check with no name", "a check with no name", "pytest"]


def test_the_work_under_way_comes_by_project_and_each_repo_s_by_base(machine):
    queue_put(machine, "shop", work=[works("ci", (7, 12)), works("leftover", base="uat")])
    queue_put(machine, "blog", "acme/blog", work=[works("settling")])

    work = machine.data()["merge_queue"]["work"]

    assert [(item["project"], item["base"], item["batch_pr"]) for item in work] == [
        ("blog", "main", None), ("shop", "main", None), ("shop", "uat", None)]


def test_an_approved_pr_the_work_under_way_holds_is_not_among_the_waiting_ones(machine):
    queue_put(machine, "blog", "acme/blog", approved=[waits(7, 12)])
    queue_put(machine, "shop", work=[works("ci", (7, 12), (8, 13), batch_pr=20)],
              approved=[waits(7, 12, in_batch=True), waits(8, 13, in_batch=True), waits(9, 14)])

    # PR #12 of the other repo is another one.
    assert [(item["project"], item["pr"]["name"])
            for item in machine.data()["merge_queue"]["approved"]] == [
        ("blog", "#12"), ("shop", "#14")]


def test_the_approved_prs_keep_each_repo_s_order_every_repo_s_first_before_any_second(machine):
    queue_put(machine, "blog", "acme/blog", approved=[waits(9, 3), waits(2, 1), waits(5, 2)])
    queue_put(machine, "quiet", "acme/quiet")
    queue_put(machine, "shop", approved=[waits(4, 8), waits(1, 9)])

    assert [(item["project"], item["pr"]["name"])
            for item in machine.data()["merge_queue"]["approved"]] == [
        ("blog", "#3"), ("shop", "#8"), ("blog", "#1"), ("shop", "#9"), ("blog", "#2")]


def without(item, name):
    """<item> with no field <name>."""
    return {field: value for field, value in item.items() if field != name}


def assert_costs_only_itself(machine):
    """The merge_queue of the autopilot shop counts as left out, and neither its other
    parts nor another autopilot's merge_queue do."""
    queue_put(machine, "zoo", "acme/zoo", merged=[merge(12, 5)])

    data = machine.data()

    assert merged_order(machine) == [("zoo", "#12")]
    assert [(repo["state"], repo["parts"]["merge_queue"]) for repo in data["repos"]] == [
        ("reporting", None), ("reporting", {"age": 0, "old": False})]
    assert [item["issue"] for item in data["running"]] == [1, 1]


@pytest.mark.parametrize("queue", [
    [], {"read_at": iso(NOW), "items": []}, {"work": [], "approved": [], "merged": []},
], ids=["no object", "another part's", "no read time"])
def test_a_merge_queue_that_is_none_costs_only_itself(machine, queue):
    queue_put(machine, "shop", queue=queue)
    assert_costs_only_itself(machine)


@pytest.mark.parametrize("change", [
    {"read_at": 5}, {"work": {}}, {"approved": [3]},
    *({"merged": [item]} for item in (
        {"issue": 7}, merge("12", 5), merge(12, 5, merged_at=None))),
    *({"approved": [item]} for item in (
        {"issue": 7}, waits(7, "12"), waits(7, 12, base=None), waits(7, 12, in_batch=None),
        waits(7, 12, batch_pr="20"), waits(7, 12, left_out=[]), waits(7, 12, reason=5),
        without(waits(7, 12), "reason"))),
    *({"work": [item]} for item in (
        works(None), works("ci", base=None), works("ci", since=None), works("ci", since=5),
        works("ci", batch_pr="20"), works("ci", splitting=None), works("ci", failing=[3]),
        works("ci", prs=None), works("ci", prs=[{"issue": 7}]),
        without(works("ci"), "batch_pr"))),
    *({"unapproved": listed} for listed in (
        [], {"items": []}, {"read_at": iso(NOW), "items": [{"issue": 7}]})),
], ids=["read time", "work", "approved",
        "a merge with no PR", "a merge's PR", "a merge's time",
        "an approved PR with no number", "an approved PR's number", "its base",
        "whether it is in the batch", "its batch PR", "why the batch left it out", "its reason",
        "no reason at all",
        "the state of the work", "its base branch", "no start", "its start", "its batch",
        "whether a batch is split", "its failed checks", "its PRs", "one of its PRs",
        "no batch at all",
        "unapproved", "unapproved with no read time", "an unapproved with no PR"])
def test_a_merge_queue_of_a_wrong_shape_costs_only_itself(machine, change):
    queue_put(machine, "shop", **change)
    assert_costs_only_itself(machine)


def test_a_status_file_without_the_merge_queue_shows_no_merges_and_needs_no_update(machine):
    machine.status("shop", running=[running(1)])

    data = machine.data()

    assert data["merge_queue"] == {"work": [], "approved": [], "merged": [], "unapproved": []}
    assert (data["repos"][0]["state"], len(data["running"])) == ("reporting", 1)


def test_a_repo_shows_the_pauses_that_hold(machine):
    machine.status("shop", pauses=[{"kind": "usage", "until": iso(NOW + 3600)}])

    [repo] = machine.data()["repos"]

    assert repo["pauses"] == [{"kind": "usage", "until": iso(NOW + 3600)}]


def test_a_part_left_out_has_no_data_yet_and_an_older_one_its_age(machine):
    machine.status_put("shop", json.dumps({
        "format": 1, "written_at": iso(NOW), "repo": "acme/shop", "version": None,
        "running": {"read_at": iso(NOW - 180), "items": []},
        "needs_human": {"read_at": iso(NOW - 181), "items": []}}))

    [repo] = machine.data()["repos"]

    assert repo["parts"] == {"running": {"age": 180, "old": False},
                             "needs_human": {"age": 181, "old": True},
                             "up_next": None, "pauses": None, "merge_queue": None}


def test_a_part_that_is_none_counts_as_left_out(machine):
    machine.status_put("shop", json.dumps({
        "format": 1, "written_at": iso(NOW), "repo": 5, "version": ["3"],
        "running": {"read_at": "soon", "items": [running(1)]},
        "needs_human": {"read_at": iso(NOW), "items": [
            {"title": "no issue"},
            {"issue": 2, "title": 3, "phase": None, "kind": {}, "url": 4, "commented_at": "x"}]},
        "up_next": {"read_at": iso(NOW), "items": [upcoming(3, blockers=7)]},
        "pauses": {"read_at": iso(NOW), "items": [{"kind": "usage"}, 3]}}))

    data = machine.data()

    [repo] = data["repos"]
    assert (repo["repo"], repo["version"]) == (None, None)
    assert (repo["parts"]["running"], repo["parts"]["pauses"]) == (None, None)
    assert (data["running"], [item["issue"] for item in data["needs_human"]]) == ([], [2])
    assert data["needs_human"][0]["title"] is None
    assert data["up_next"][0]["blockers"] == []


@pytest.mark.parametrize("kind", ["directory", "fifo", "link"])
def test_a_status_file_that_is_no_file_of_its_volume_is_not_read(machine, tmp_path, kind):
    path = machine.status("odd", running=[running(1)])
    if kind == "link":
        path.rename(tmp_path / "elsewhere.json")
        path.symlink_to(tmp_path / "elsewhere.json")
    else:
        path.unlink()
        path.mkdir() if kind == "directory" else os.mkfifo(path)

    data = machine.data()

    assert ([repo["state"] for repo in data["repos"]], data["running"]) == (["broken"], [])


def test_with_no_volume_there_is_no_autopilot(machine):
    assert machine.data()["repos"] == []


def test_markup_in_a_file_is_answered_as_data(machine):
    markup = "<script>alert('1')</script>"
    machine.status("shop", repo=markup, running=[running(7, title=markup)])

    answer, body = machine.ask("/data.json")

    assert answer.getheader("Content-Type") == "application/json"
    data = json.loads(body)
    assert (data["repos"][0]["repo"], data["running"][0]["title"]) == (markup, markup)
    assert data["running"][0]["url"] is None


# --- a session's steps ----------------------------------------------------------

# The log of the session running(7) tells of.
LOG = "7-implement-20270115-080000.log"


def said(*blocks, by=None):
    """The event of an answer of <blocks>, by the subagent the tool use <by>
    started, or by the session itself."""
    return {"type": "assistant", "message": {"role": "assistant", "content": list(blocks)},
            "parent_tool_use_id": by}


def text(words):
    return {"type": "text", "text": words}


def tool(name, **given):
    return {"type": "tool_use", "id": "toolu_1", "name": name, "input": given}


def test_a_running_session_shows_its_tools_and_its_messages(machine):
    machine.status("shop", running=[running(7)])
    machine.log_put(
        "shop", LOG,
        {"type": "system", "subtype": "init"},
        said({"type": "thinking", "thinking": "hm"}, text("I look around.")),
        said(tool("Bash", command="git status", description="Show the status")),
        {"type": "user", "message": {"role": "user", "content": [text("no step")]}},
        said(tool("Bash", command="ls"), by="toolu_1"),
        said(text(" \n"), tool("Read", file_path="/a")))

    [item] = machine.data()["running"]

    assert item["steps"] == [
        {"tool": None, "text": "I look around."}, {"tool": "Bash", "text": "Show the status"},
        {"tool": "Bash", "text": "ls"}, {"tool": "Read", "text": None}]


def result_of(size):
    """The event of a tool's result, <size> characters long."""
    return {"type": "user", "message": {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": "toolu_1", "content": "x" * size}]}}


def steps_shown(machine):
    """The texts of the steps of the one session that runs."""
    [item] = machine.data()["running"]
    return [step["text"] for step in item["steps"]]


def test_an_event_that_names_the_assistant_but_is_no_answer_shows_no_step(machine):
    machine.status("shop", running=[running(7)])
    machine.log_put(
        "shop", LOG, said(text("an answer")),
        {"type": "user", "message": {"role": "assistant", "content": [
            text("no step"), tool("Bash", command="no step")]}})

    assert steps_shown(machine) == ["an answer"]


def test_a_large_log_shows_its_last_twenty_steps(machine):
    machine.status("shop", running=[running(7)])
    machine.log_put("shop", LOG, *[event for n in range(300) for event in
                                   (said(tool("Bash", command="run %d" % n)), result_of(10_000))])

    assert steps_shown(machine) == ["run %d" % n for n in range(280, 300)]


def test_a_step_far_from_the_end_of_a_log_is_not_read(machine):
    machine.status("shop", running=[running(7)])
    machine.log_put("shop", LOG, said(text("long ago")), *[result_of(100_000)] * 20,
                    said(text("just now")))

    assert steps_shown(machine) == ["just now"]


def test_each_text_of_a_step_is_cut_to_300_characters(machine):
    machine.status("shop", running=[running(7)])
    machine.log_put("shop", LOG, said(text("a" * 300), text("b" * 301)),
                    said(tool("Bash", command="c" * 5000)))

    assert steps_shown(machine) == ["a" * 300, "b" * 299 + "…", "c" * 299 + "…"]


def test_markup_in_a_step_is_answered_as_data(machine):
    markup = "<img src=x onerror=alert(1)>"
    machine.status("shop", running=[running(7)])
    machine.log_put("shop", LOG, said(text(markup), tool(markup, command=markup)))

    [item] = machine.data()["running"]

    assert item["steps"] == [{"tool": None, "text": markup}, {"tool": markup, "text": markup}]


# Lines of no format the server knows.
UNKNOWN = [b"\xff\xfe\x00", b"plain words", b"[" * 100_000, b"5", b"[]", {"type": "assistant"},
           {"type": "assistant", "message": "words"},
           {"type": "assistant", "message": {"content": "words"}},
           said("words", {"type": "text", "text": 5}, {"type": "tool_use", "name": None}),
           {"type": "rate_limit_event"}, {"type": "rate_limit_event", "rate_limit_info": []}]


def test_a_log_in_an_unknown_format_costs_only_what_it_would_tell(machine):
    machine.status("odd", running=[running(7)])
    machine.log_put("odd", LOG, *UNKNOWN)
    machine.status("shop", running=[running(8, log="8-spec-20270115-080000.log")])
    machine.log_put("shop", "8-spec-20270115-080000.log", *UNKNOWN,
                    said(text("fine"), {"type": "tool_use", "name": "Odd", "input": "words"}))

    odd, shop = machine.data()["running"]

    assert (odd["issue"], odd["title"], odd["steps"]) == (7, "Add a cart", [])
    assert shop["steps"] == [{"tool": None, "text": "fine"}, {"tool": "Odd", "text": None}]


@pytest.mark.parametrize("kind", ["log", "logs directory", "fifo", "name"])
def test_a_log_that_is_no_file_of_its_volumes_logs_is_not_read(machine, tmp_path, kind):
    log = machine.log_put("shop", LOG, said(text("secret")))
    outside = tmp_path / "outside"
    named = LOG
    if kind == "log":
        log.rename(outside)
        log.symlink_to(outside)
    elif kind == "logs directory":
        log.parent.rename(outside)
        log.parent.symlink_to(outside)
    elif kind == "fifo":
        log.unlink()
        os.mkfifo(log)
    else:
        log.rename(outside)
        named = str(outside)
    machine.status("shop", running=[running(7, log=named)])

    assert steps_shown(machine) == []


# --- the weekly usage -----------------------------------------------------------


def limits(use, written=None, resets=NOW + 86400, window="seven_day"):
    """A rate_limit_event: <use> of the limit of <window>, a fraction, used at
    <written>, no time told where it is None."""
    told = {} if written is None else {"written_at": iso(written)[:-1] + ".944Z"}
    return {"type": "rate_limit_event", "rate_limit_info": {
        "status": "allowed", "resetsAt": resets, "rateLimitType": window,
        "unifiedWindows": {window: {"utilization": use, "resetsAt": resets}}}, **told}


def test_the_usage_is_the_newest_reading_of_all_logs(machine):
    machine.log_put("blog", "3-spec-20270115-070000.log", limits(0.58, NOW - 900))
    machine.log_put("shop", LOG, limits(0.62, NOW - 300, resets=NOW + 7200))
    machine.log_put("shop", "8-spec-20270115-070000.log", limits(0.6, NOW - 600))

    assert machine.data()["usage"] == {"percent": 62, "resets_at": iso(NOW + 7200), "age": 300}


def test_the_usage_is_found_at_the_beginning_of_a_large_log(machine):
    machine.log_put("shop", LOG, limits(0.4, NOW - 300), *[result_of(100_000)] * 20)

    assert machine.data()["usage"]["percent"] == 40


def test_a_newer_reading_at_the_end_of_a_large_log_counts(machine):
    machine.log_put("shop", LOG, limits(0.4, NOW - 300), *[result_of(100_000)] * 20,
                    limits(0.45, NOW - 60), said(text("done")))

    usage = machine.data()["usage"]

    assert (usage["percent"], usage["age"]) == (45, 60)


def test_a_reading_in_the_middle_of_a_large_log_is_not_looked_for(machine):
    machine.log_put("shop", LOG, *[result_of(100_000)] * 10, limits(0.4, NOW - 300),
                    *[result_of(100_000)] * 10)

    assert machine.data()["usage"] is None


def test_a_reading_with_no_time_of_its_own_counts_from_the_logs_start(machine):
    # NOW is 2027-01-15 08:00:00 UTC.
    machine.log_put("shop", "7-spec-20270115-073000.log", limits(0.3))

    assert machine.data()["usage"]["age"] == 1800


def test_with_no_reading_there_is_no_usage(machine):
    machine.log_put("shop", LOG, limits(0.9, NOW, window="five_hour"), said(text("words")))
    machine.log_put("shop", "notes.log", limits(0.5, NOW))

    assert machine.data()["usage"] is None


@pytest.mark.parametrize("use, percent", [(0, 0), (1.2, 120), (10, 1000)])
def test_a_use_from_none_to_ten_times_the_limit_is_shown(machine, use, percent):
    machine.log_put("shop", LOG, limits(use, NOW))

    assert machine.data()["usage"]["percent"] == percent


def test_a_use_of_4300_digits_costs_only_its_own_reading(machine):
    machine.status("blog")
    machine.status("shop")
    machine.log_put("shop", LOG, limits(int("9" * 4300), NOW))

    data = machine.data()

    assert ([repo["project"] for repo in data["repos"]], data["usage"]) == (["blog", "shop"], None)


@pytest.mark.parametrize("use", ["half", None, True, float("nan"), float("inf"), -0.1, 10.1])
def test_a_reading_that_tells_no_use_is_none(machine, use):
    machine.log_put("shop", LOG, limits(0.3, NOW - 60), limits(use, NOW))
    machine.log_put("odd", LOG, *UNKNOWN)

    assert machine.data()["usage"]["percent"] == 30


@pytest.mark.parametrize("resets", ["soon", None, True, 0, float("inf"), 10 ** 30, 253402300800])
def test_a_reading_that_tells_no_reset_still_tells_the_use(machine, resets):
    machine.log_put("shop", LOG, limits(0.3, NOW, resets=resets))

    assert machine.data()["usage"] == {"percent": 30, "resets_at": None, "age": 0}


def test_a_reset_of_5000_digits_still_tells_the_use(machine):
    # Written as text: json.dumps refuses so long an integer.
    event = json.dumps(limits(0.3, NOW, resets="RESETS")).replace('"RESETS"', "9" * 5000)
    machine.log_put("shop", LOG, event.encode())

    assert machine.data()["usage"] == {"percent": 30, "resets_at": None, "age": 0}


def test_a_log_is_read_again_only_once_it_has_changed(machine):
    machine.status("shop", running=[running(7)])
    machine.log_put("shop", LOG, limits(0.1, NOW), said(text("old")))
    machine.data()

    # Other words in a file of the same size and time: only a read would tell.
    machine.log_put("shop", LOG, limits(0.2, NOW), said(text("new")))
    unchanged = machine.data()
    machine.log_put("shop", LOG, limits(0.2, NOW), said(text("new")), changed=NOW + 1)
    changed = machine.data()

    def told(data):
        return data["usage"]["percent"], data["running"][0]["steps"][0]["text"]

    assert (told(unchanged), told(changed)) == ((10, "old"), (20, "new"))


def test_a_deleted_log_tells_nothing_more(machine):
    log = machine.log_put("shop", LOG, limits(0.1, NOW))
    assert machine.data()["usage"]["percent"] == 10

    log.unlink()

    assert machine.data()["usage"] is None


# --- who is answered, and what -------------------------------------------------


@pytest.mark.parametrize("host", [
    "localhost", "localhost:8787", "127.0.0.1", "127.0.0.1:8787", "pc.tail1234.ts.net",
    "PC.Tail1234.TS.net:443", "desk", "Desk:8787"])
def test_a_request_to_an_allowed_name_is_answered(machine, host):
    assert machine.ask("/data.json", host=host)[0].status == 200


@pytest.mark.parametrize("host", [
    "", "evil.example", "localhost.evil.example", "pc.ts.net.evil.example", "evilts.net",
    ".ts.net", "ts.net", "127.0.0.2", "[::1]", "desk2", "localhost:8787:1", "a b.ts.net"])
@pytest.mark.parametrize("path", ["/", "/data.json"])
def test_a_request_to_any_other_name_is_refused(machine, host, path):
    machine.status("shop")

    answer, body = machine.ask(path, host=host)

    assert (answer.status, b"shop" in body) == (403, False)


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE", "OPTIONS"])
def test_a_write_is_refused(machine, method):
    answer, _ = machine.ask("/data.json", method=method)

    assert (answer.status, answer.getheader("Allow")) == (405, "GET, HEAD")


def test_a_head_request_is_answered_without_a_body(machine):
    answer, body = machine.ask("/data.json", method="HEAD")

    assert (answer.status, body) == (200, b"")
    assert int(answer.getheader("Content-Length")) > 0


@pytest.mark.parametrize("path", [
    "/shop/.orchestrator/autopilot/status.json", "/../dashboard.py", "/..%2fdashboard.py",
    "//etc/passwd", "/data.json/../../../../etc/passwd", "http://localhost/data.json", "/nothing"])
def test_a_path_that_points_elsewhere_finds_nothing(machine, path):
    machine.status("shop")

    assert machine.ask(path)[0].status == 404


# --- the page ------------------------------------------------------------------


@pytest.mark.parametrize("path, host, status", [
    ("/", "localhost", 200), ("/data.json", "localhost", 200), ("/nothing", "localhost", 404),
    ("/", "evil.example", 403)])
def test_every_answer_allows_content_from_the_server_alone(machine, path, host, status):
    answer, _ = machine.ask(path, host=host)

    policy = dict(rule.split(" ", 1)
                  for rule in answer.getheader("Content-Security-Policy").split("; "))
    assert answer.status == status
    assert policy["default-src"] == "'none'"
    assert policy["script-src"] == policy["style-src"] == policy["connect-src"] == "'self'"


class Linked(HTMLParser):
    """The addresses a page loads, or links to, and its inline code."""

    def __init__(self, page):
        super().__init__()
        self.addresses, self.inline = [], []
        self.feed(page)

    def handle_starttag(self, tag, attrs):
        self.addresses += [value for name, value in attrs if name in ("src", "href")]
        self.inline += [name for name, _ in attrs if name == "style" or name.startswith("on")]
        if tag == "style" or tag == "script" and "src" not in dict(attrs):
            self.inline.append(tag)


def test_the_page_loads_all_it_needs_from_the_server(machine):
    answer, body = machine.ask("/")
    page = Linked(body.decode())

    assert answer.getheader("Content-Type") == "text/html; charset=utf-8"
    assert (page.inline, len(page.addresses)) == ([], 5)
    types = [machine.ask("/" + address)[0].getheader("Content-Type") for address in page.addresses]
    assert types == ["application/manifest+json", "image/png", "image/png",
                     "text/css; charset=utf-8", "text/javascript; charset=utf-8"]


def test_the_sections_stand_in_order(machine):
    _, body = machine.ask("/")

    assert re.findall("<h2[^>]*>([^<]*)</h2>", body.decode()) == [
        "Repos", "Needs you", "Running now", "Merging", "Up next", "Done in the last 24 hours",
        "Typical times"]


def test_the_page_has_a_place_for_the_newest_version_and_its_own_at_the_foot(machine):
    page = machine.ask("/")[1].decode()

    places = re.findall('id="(repos|chosen_repo|newest|usage|needs_human)"', page)
    assert places == ["repos", "chosen_repo", "newest", "usage", "needs_human"]
    card = page[page.index('id="chosen_repo"'):page.index('id="usage"')]
    assert card.index('id="newest"') < card.index("</section>")
    assert page.index("</main>") < page.index('<footer id="dashboard_version"')


def test_the_page_can_be_added_to_a_home_screen(machine):
    manifest = json.loads(machine.ask("/manifest.webmanifest")[1])

    assert (manifest["name"], manifest["display"]) == ("Autopilots", "standalone")
    assert [icon["sizes"] for icon in manifest["icons"]] == ["192x192", "512x512"]
    for icon in manifest["icons"]:
        answer, body = machine.ask("/" + icon["src"])
        assert (answer.status, body[:8]) == (200, b"\x89PNG\r\n\x1a\n")


# --- the entry script ----------------------------------------------------------

ENTRY = Path(dashboard.__file__).resolve().parents[1] / "dashboard.py"


def entry_started(**env):
    """The entry script, started with <env> as its whole environment, beside a
    proxy that refuses every connection: its outside read must not leave."""
    return subprocess.Popen([sys.executable, "-B", str(ENTRY)],
                            env={"https_proxy": "http://127.0.0.1:1", **env}, stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            universal_newlines=True)


def test_the_entry_script_serves_the_directory_its_environment_names(tmp_path):
    (tmp_path / "shop").mkdir()
    process = entry_started(ORCH_DASHBOARD_DIR=str(tmp_path), ORCH_DASHBOARD_PORT="0",
                            ORCH_DASHBOARD_NAME="desk")
    try:
        port = int(re.fullmatch(r"dashboard: listening on 127\.0\.0\.1:([0-9]+)\n",
                                process.stdout.readline())[1])
        body = asked(port, "/data.json", host="desk")[1]
    finally:
        stop(process)
        process.stdout.close()
        process.stderr.close()

    assert [repo["project"] for repo in json.loads(body)["repos"]] == ["shop"]


@pytest.mark.parametrize("env, message", [
    ({"ORCH_DASHBOARD_PORT": "http"}, "ORCH_DASHBOARD_PORT is no port number: http"),
    ({"ORCH_DASHBOARD_PORT": "65536"}, "ORCH_DASHBOARD_PORT is no port number: 65536"),
    ({"ORCH_DASHBOARD_NAME": "http://desk"}, "ORCH_DASHBOARD_NAME is no host name: http://desk")])
def test_a_setting_that_cannot_be_used_is_refused(capsys, env, message):
    assert subshell(lambda: dashboard.main(env)) == 1
    assert capsys.readouterr().err == "orch: %s\n" % message


def test_a_port_in_use_is_refused(machine, capsys):
    port = str(machine.server.server_address[1])

    assert subshell(lambda: dashboard.main({"ORCH_DASHBOARD_PORT": port})) == 1
    assert capsys.readouterr().err.startswith(
        "orch: could not start the dashboard on 127.0.0.1:%s: " % port)
