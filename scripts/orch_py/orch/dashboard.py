"""The dashboard: the read-only web page over every autopilot on a machine, run
by its entry script scripts/orch_py/dashboard.py. It serves the page - the
files of orch/dashboard_page, read once at the start - and what
orch.dashboard_data takes for it from the autopilots' volumes at each request,
where a history or a session log is read again only once it has changed: at
/data.json what the page shows, and at /changelog.json the changelog entries it
shows on a tap. Both rest on the plugin's public changelog, the one thing
the server reads from outside (orch.dashboard_versions).
Its tests: tests/test_dashboard.py.

Environment, each optional, one set to the empty string counting as unset:
  ORCH_DASHBOARD_DIR      the directory the volumes stand under, each in a
                          directory named for its autopilot's compose project
                          (DIRECTORY_DEFAULT)
  ORCH_DASHBOARD_PORT     the port (PORT_DEFAULT)
  ORCH_DASHBOARD_NAME     one more host name it answers to
  ORCH_DASHBOARD_ADDRESS  the address it listens on (ADDRESS_DEFAULT, the
                          machine itself); a container, whose port is
                          published, has to listen on 0.0.0.0

It has no login, so what it answers is bounded instead. It answers reads alone,
and only those addressed to localhost, 127.0.0.1, a name ending in .ts.net or
the one additional name: a web page opened on the machine could otherwise read
it under a name of its own. A request picks one of a few fixed paths and never
names a file. Each answer's Content-Security-Policy lets the page run, style
itself and connect with what this server serves and nothing else.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Callable, Dict, Mapping, NamedTuple, Tuple

from orch.agent import default_plugin_root
from orch.common import die, plain_number, stdout_write
from orch.dashboard_compose import DIRECTORY_DEFAULT, PORT_DEFAULT
from orch.dashboard_data import HistoryReader, changelog_data, dashboard_data
from orch.dashboard_logs import LogReader
from orch.dashboard_versions import ChangelogReader, changelog_read
from orch.plugin_manifest import plugin_version

ADDRESS_DEFAULT = "127.0.0.1"

PAGE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "dashboard_page")
# Each path of the page, with its file under PAGE_DIR and its content type.
PAGE_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/script.js": ("script.js", "text/javascript; charset=utf-8"),
    "/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json"),
    "/icon-192.png": ("icon-192.png", "image/png"),
    "/icon-512.png": ("icon-512.png", "image/png"),
}
DATA_PATH = "/data.json"
CHANGELOG_PATH = "/changelog.json"

HOST_NAME = r"[a-z0-9_-]+(\.[a-z0-9_-]+)*"
TAILNET_NAME = re.compile(HOST_NAME + r"\.ts\.net")
OWN_NAMES = ("localhost", "127.0.0.1")

# Sent with every answer, a refusal included.
COMMON_HEADERS = {
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; "
                               "connect-src 'self'; img-src 'self'; manifest-src 'self'; "
                               "base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}

# How long a connection may stay silent before it is closed.
CONNECTION_SECONDS = 30


class Answer(NamedTuple):
    """An answer to a request: its <status>, its <body> with its content
    <type>, and the <headers> it has beside the common ones."""

    status: int
    type: str
    body: bytes
    headers: Mapping[str, str] = {}


def _refusal(status: int, message: str, **headers: str) -> Answer:
    return Answer(status, "text/plain; charset=utf-8", (message + "\n").encode(), headers)


def _json_answer(data: object) -> Answer:
    return Answer(200, "application/json", json.dumps(data).encode())


def _page_read() -> Dict[str, Answer]:
    """The answer to each path of the page."""
    page = {}
    for path, (name, content_type) in PAGE_FILES.items():
        with open(os.path.join(PAGE_DIR, name), "rb") as f:
            page[path] = Answer(200, content_type, f.read())
    return page


class DashboardServer(ThreadingHTTPServer):
    """The dashboard over the volumes under <directory>, listening on
    <address>, a host and a port, and answering to <name> too, "" for no
    additional name. <clock> tells the time the data's ages count to, and
    <read> answers the text of the plugin's public changelog."""

    def __init__(self, directory: str, address: Tuple[str, int], name: str,
                 clock: Callable[[], float], read: Callable[[], str] = changelog_read) -> None:
        self.directory = directory
        self.name = name.lower()
        self.clock = clock
        self.page = _page_read()
        self.logs = LogReader()
        self.histories = HistoryReader()
        self.readers_lock = threading.Lock()
        self.changelog = ChangelogReader(read)
        # Read once: an update of the dashboard starts it anew.
        self.version = plugin_version(default_plugin_root()) or None
        super().__init__(address, _Handler)

    def is_answered(self, host: str) -> bool:
        """Whether a request whose Host header is <host> is answered."""
        match = re.fullmatch("(%s)(:[0-9]+)?" % HOST_NAME, host.lower())
        if match is None:
            return False
        name = match[1]
        return name in (*OWN_NAMES, self.name) or TAILNET_NAME.fullmatch(name) is not None

    def answer(self, path: str) -> Answer:
        """The answer to a read of <path>."""
        if path == DATA_PATH:
            now = self.clock()
            changelog = self.changelog.at(now)
            # One request at a time: they share what has been read of the logs
            # and of the histories.
            with self.readers_lock:
                data = dashboard_data(self.directory, self.logs, self.histories, now, changelog)
            return _json_answer({**data, "dashboard_version": self.version})
        if path == CHANGELOG_PATH:
            now = self.clock()
            return _json_answer(changelog_data(self.directory, now, self.changelog.at(now)))
        return self.page.get(path) or _refusal(404, "there is nothing here")


class _Handler(BaseHTTPRequestHandler):
    server: DashboardServer
    timeout = CONNECTION_SECONDS

    def _answer(self) -> None:
        """Answers the request, or refuses it: the name it is addressed to is
        judged before anything else of it."""
        hosts = self.headers.get_all("Host", [])
        if len(hosts) != 1 or not self.server.is_answered(hosts[0]):
            answer = _refusal(403, "the dashboard does not answer to this name "
                                   "(ORCH_DASHBOARD_NAME allows one more)")
        elif self.command not in ("GET", "HEAD"):
            answer = _refusal(405, "the dashboard only answers reads", Allow="GET, HEAD")
        else:
            answer = self.server.answer(self.path)
        self.send_response(answer.status)
        self.send_header("Content-Type", answer.type)
        self.send_header("Content-Length", str(len(answer.body)))
        for name, value in answer.headers.items():
            self.send_header(name, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(answer.body)

    # The names http.server calls by a request's method; it refuses any other
    # method itself.
    do_GET = do_HEAD = do_POST = do_PUT = do_PATCH = do_DELETE = do_OPTIONS = _answer

    def end_headers(self) -> None:
        for name, value in COMMON_HEADERS.items():
            self.send_header(name, value)
        super().end_headers()

    def log_request(self, code: object = "-", size: object = "-") -> None:
        """No line per request: every open page asks six times a minute."""


def main(env: Mapping[str, str], clock: Callable[[], float] = time.time) -> int:
    """Serves the dashboard <env> describes until the process is stopped."""
    port = env.get("ORCH_DASHBOARD_PORT") or PORT_DEFAULT
    name = env.get("ORCH_DASHBOARD_NAME") or ""
    address = env.get("ORCH_DASHBOARD_ADDRESS") or ADDRESS_DEFAULT
    if not plain_number(port) or int(port) > 65535:
        die("ORCH_DASHBOARD_PORT is no port number: " + port)
    if name and not re.fullmatch(HOST_NAME, name.lower()):
        die("ORCH_DASHBOARD_NAME is no host name: " + name)
    try:
        server = DashboardServer(env.get("ORCH_DASHBOARD_DIR") or DIRECTORY_DEFAULT,
                                 (address, int(port)), name, clock)
    except OSError as error:
        die("could not start the dashboard on %s:%s: %s" % (address, port, error))
    with server:
        stdout_write("dashboard: listening on %s:%d\n" % (address, server.server_address[1]))
        server.serve_forever()
    return 0
