"""What the dashboard's server tells of the plugin's versions, over HTTP: the
newest one, how far each repo is behind it, and the changelog entries since a
repo's version. test_dashboard.py's Machine serves the volumes, with a clock
each case may move and the outside read of the changelog replaced."""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from conftest import iso
from orch import dashboard_versions
from orch.agent import default_plugin_root
from orch.plugin_manifest import plugin_version
from test_dashboard import NOW, machine  # noqa: F401 - machine is a fixture

HOUR = 60 * 60
CHANGELOG = """# Changelog

## 3.10.0

Carts <b>sync</b>.

```
## 9.9.9
```

## 3.2.1

A fix.

- one
- two

## 3.2.0

Colours.

## 3.1.0

Carts are shared.
"""


def behind(machine):
    """How many releases each repo is behind, by project."""
    return {repo["project"]: repo["behind"] for repo in machine.data()["repos"]}


def test_a_repo_is_behind_by_the_releases_since_its_version(machine):
    machine.changelog = CHANGELOG
    machine.status("blog", version="3.10.0")
    machine.status("shop", version="3.1.0")
    machine.status("tools", version="3.2.1")

    assert machine.data()["newest"] == {"version": "3.10.0", "read_at": iso(NOW), "age": 0}
    assert behind(machine) == {"blog": 0, "shop": 3, "tools": 1}


def test_a_running_version_ahead_of_the_newest_is_not_behind(machine):
    machine.changelog = CHANGELOG
    machine.status("shop", version="3.11.0")

    assert behind(machine) == {"shop": 0}


@pytest.mark.parametrize("version", [None, 3, "", "3.1", "3.1.0-dev", "3.1." + "9" * 5000])
def test_a_version_that_is_none_is_not_measured(machine, version):
    machine.status("odd", version=version)
    machine.status("shop")

    assert behind(machine) == {"odd": None, "shop": 0}


def test_the_entries_since_the_oldest_running_version_are_answered_as_text(machine):
    machine.changelog = CHANGELOG
    machine.status("blog", version="3.2.1")
    machine.status("shop", version="3.2.0")
    machine.status("tools", version=None)

    answer, body = machine.ask("/changelog.json")

    assert answer.getheader("Content-Type") == "application/json"
    assert json.loads(body) == {"releases": [
        {"version": "3.10.0", "text": "Carts <b>sync</b>.\n\n```\n## 9.9.9\n```"},
        {"version": "3.2.1", "text": "A fix.\n\n- one\n- two"}]}


def test_the_changelog_is_read_at_most_once_an_hour(machine):
    machine.status("shop")
    machine.data()
    machine.changelog = CHANGELOG

    machine.now = NOW + HOUR - 1
    machine.ask("/changelog.json")
    assert (machine.data()["newest"]["version"], machine.reads) == ("3.1.0", 1)
    machine.now = NOW + HOUR
    assert (machine.data()["newest"]["version"], machine.reads) == ("3.10.0", 2)


@pytest.mark.parametrize("text", [None, "<html>Sign in</html>"], ids=["no answer", "no changelog"])
def test_after_a_failed_read_the_last_version_read_stands_with_its_time(machine, capsys, text):
    machine.changelog = CHANGELOG
    machine.status("shop", version="3.2.0")
    machine.data()
    machine.changelog = text
    machine.now = NOW + HOUR

    data = machine.data()

    assert data["newest"] == {"version": "3.10.0", "read_at": iso(NOW), "age": HOUR}
    assert data["repos"][0]["behind"] == 2
    assert "the plugin's changelog" in capsys.readouterr().err


def test_before_any_read_has_worked_the_running_versions_stand_alone(machine):
    machine.changelog = None
    machine.status("shop")

    data = machine.data()

    assert data["newest"] is None
    assert (data["repos"][0]["version"], data["repos"][0]["behind"]) == ("3.1.0", None)
    assert json.loads(machine.ask("/changelog.json")[1]) == {"releases": []}


def test_a_failed_read_is_not_tried_again_within_the_hour(machine):
    machine.changelog = None

    machine.data()
    machine.now = NOW + HOUR - 1
    machine.data()

    assert machine.reads == 1


def test_a_read_that_takes_long_holds_up_no_answer(machine, monkeypatch):
    monkeypatch.setattr(dashboard_versions, "WAIT_SECONDS", 0)
    machine.connected.clear()
    machine.status("shop")

    data = machine.data()
    machine.connected.set()

    assert (data["newest"], data["repos"][0]["version"]) == (None, "3.1.0")


class PublicRepository(BaseHTTPRequestHandler):
    """A local stand-in for the plugin's public repository; its server notes
    each request's path and headers in <asked>."""

    def do_GET(self):
        self.server.asked.append((self.path, dict(self.headers)))
        self.send_response(200)
        self.end_headers()
        self.wfile.write(CHANGELOG.encode())

    def log_message(self, *_):
        """No line per request."""


@pytest.fixture
def repository():
    server = HTTPServer(("127.0.0.1", 0), PublicRepository)
    server.asked = []
    thread = threading.Thread(target=server.serve_forever, args=(0.01,))
    thread.start()
    yield server
    server.shutdown()
    thread.join()
    server.server_close()


def test_the_outside_read_asks_for_the_changelog_and_tells_nothing_else(repository, monkeypatch):
    monkeypatch.setenv("no_proxy", "*")
    monkeypatch.setenv("GH_TOKEN", "secret")
    host = "127.0.0.1:%d" % repository.server_address[1]
    monkeypatch.setattr(dashboard_versions, "CHANGELOG_URL", "http://%s/CHANGELOG.md" % host)

    assert dashboard_versions.changelog_read() == CHANGELOG

    [(path, headers)] = repository.asked
    assert path == "/CHANGELOG.md"
    assert headers.pop("User-Agent").startswith("Python-urllib/")
    assert headers == {"Accept-Encoding": "identity", "Host": host, "Connection": "close"}


def test_the_dashboards_own_version_is_told(machine):
    assert machine.data()["dashboard_version"] == plugin_version(default_plugin_root())
