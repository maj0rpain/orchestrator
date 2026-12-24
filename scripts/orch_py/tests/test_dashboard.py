"""The dashboard's server, over HTTP on a directory of autopilot volumes built
in tmp_path, with a clock each case may move."""
from __future__ import annotations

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
    dashboard <server> over them."""

    def __init__(self, directory):
        self.directory = directory
        self.now = NOW
        self.server = dashboard.DashboardServer(str(directory), ("127.0.0.1", 0), "desk",
                                                  lambda: self.now)

    def status_put(self, project, text):
        """<text> as the status file of the autopilot <project>."""
        path = self.directory / project / ".orchestrator" / "autopilot" / "status.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path

    def status(self, project, repo="acme/shop", written=NOW, **parts):
        """A whole status file, each of <parts> read when it was written."""
        read = {name: {"read_at": iso(written), "items": items} for name, items in parts.items()}
        return self.status_put(project, json.dumps(
            {"format": 1, "written_at": iso(written), "repo": repo, "version": "3.1.0",
             "cap": 2, "sync_slots": 1, **read}))

    def ask(self, path, **how):
        """The server's answer to <path>, as asked."""
        return asked(self.server.server_address[1], path, **how)

    def data(self):
        """What the page is given to show."""
        answer, body = self.ask("/data.json")
        assert answer.status == 200
        return json.loads(body)


@pytest.fixture
def machine(tmp_path):
    machine = Machine(tmp_path / "volumes")
    thread = threading.Thread(target=machine.server.serve_forever, args=(0.01,))
    thread.start()
    yield machine
    machine.server.shutdown()
    thread.join()
    machine.server.server_close()


def test_a_reporting_autopilot_is_listed_with_its_repo_and_version(machine):
    machine.status("shop")

    [repo] = machine.data()["repos"]

    assert (repo["project"], repo["repo"], repo["state"]) == ("shop", "acme/shop", "reporting")
    assert (repo["url"], repo["version"]) == ("https://github.com/acme/shop", "3.1.0")


def test_a_status_file_older_than_three_minutes_is_not_reporting(machine):
    machine.status("shop")

    machine.now = NOW + 180
    assert machine.data()["repos"][0]["state"] == "reporting"
    machine.now = NOW + 181
    [repo] = machine.data()["repos"]
    assert (repo["state"], repo["written_at"], repo["age"]) == ("silent", iso(NOW), 181)


def test_a_missing_or_unknown_status_file_needs_an_update_under_its_projects_name(machine):
    (machine.directory / "bare").mkdir(parents=True)
    machine.status_put("later", json.dumps({"format": 2, "written_at": iso(NOW), "repo": "a/b"}))

    repos = machine.data()["repos"]

    assert [(repo["project"], repo["repo"], repo["state"]) for repo in repos] == [
        ("bare", None, "needs-update"), ("later", None, "needs-update")]


@pytest.mark.parametrize("text", [
    pytest.param('{"format": 1, "written_at": "2027-', id="cut short"),
    pytest.param("", id="empty"),
    pytest.param("[]", id="no object"),
    pytest.param("[" * 100_000, id="nested too deep"),
    pytest.param('{"format": 1, "repo": "acme/shop"}', id="no time written"),
    pytest.param('{"format": 1, "written_at": 5}', id="no time")])
def test_a_broken_status_file_affects_only_its_own_entry(machine, text):
    machine.status_put("broken", text)
    machine.status("shop", running=[running(7)])

    data = machine.data()

    assert [(repo["project"], repo["state"]) for repo in data["repos"]] == [
        ("broken", "broken"), ("shop", "reporting")]
    assert [item["issue"] for item in data["running"]] == [7]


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


def test_a_running_issue_shows_its_phase_start_and_tickets_with_links(machine):
    machine.status("shop", running=[running(7, tickets=[8])])

    [item] = machine.data()["running"]

    assert item == {
        "project": "shop", "issue": 7, "url": "https://github.com/acme/shop/issues/7",
        "title": "Add a cart", "phase": "implement", "started_at": iso(NOW - 600), "age": 600,
        "alive": True,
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
                             "up_next": None, "pauses": None}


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
    assert (repo["repo"], repo["url"], repo["version"]) == (None, None, None)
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
    assert (data["repos"][0]["url"], data["running"][0]["url"]) == (None, None)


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
        "Repos", "Needs you", "Running now", "Up next", "Done in the last 24 hours",
        "Typical times"]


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
    """The entry script, started with <env> as its whole environment."""
    return subprocess.Popen([sys.executable, "-B", str(ENTRY)], env=env, stdin=subprocess.DEVNULL,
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
