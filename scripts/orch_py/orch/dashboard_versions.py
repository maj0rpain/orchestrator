"""The Dashboard versions module, a concept module with no noun: the plugin's
releases, as its public changelog lists them, for orch.dashboard_data to
measure the running versions by.

The changelog's version headings are the releases, the newest first, so the
one file tells the newest version too. Reading it is the dashboard's only
outside connection: a plain request for a public file, with no token and
nothing about the user or their repos. Its tests:
tests/test_dashboard_versions.py.
"""
from __future__ import annotations

import http.client
import re
import threading
import urllib.request
from typing import Callable, List, NamedTuple, Optional, Sequence, Tuple

from orch.common import trim, warn
from orch.markdown import sections_of

CHANGELOG_URL = "https://raw.githubusercontent.com/maj0rpain/orchestrator/main/CHANGELOG.md"

# How long after one try to read the changelog the next may follow.
READ_EVERY_SECONDS = 60 * 60

# How long the connection may stay silent before a read has failed.
SILENT_SECONDS = 10

# How long a request waits for a read: less than the page waits for its answer.
WAIT_SECONDS = 3

# Nine digits at most: a longer number is no version, and int may refuse it.
VERSION = re.compile(r"([0-9]{1,9})\.([0-9]{1,9})\.([0-9]{1,9})")


class Release(NamedTuple):
    """A release of the plugin: its <version> and its changelog entry's <text>."""

    version: str
    text: str


class Changelog(NamedTuple):
    """The changelog as read at <read_at>, in epoch seconds: its <releases>,
    the newest first and at least one."""

    read_at: float
    releases: Sequence[Release]

    def newer_than(self, version: Optional[str]) -> Optional[List[Release]]:
        """The releases since <version>, the newest first; None where that is
        no version."""
        running = _numbers(version or "")
        if running is None:
            return None
        return [release for release in self.releases if _numbers(release.version) > running]


def _numbers(version: str) -> Optional[Tuple[int, ...]]:
    """<version>, X.Y.Z, as numbers that compare; None where it is none."""
    match = VERSION.fullmatch(version)
    return match and tuple(int(number) for number in match.groups())


def releases_of(text: str) -> List[Release]:
    """The releases the changelog <text> lists, in its order."""
    releases = []
    for heading, section in sections_of(text).items():
        version = trim(heading[len("## "):])
        if VERSION.fullmatch(version):
            releases.append(Release(version, trim("\n".join(section.body))))
    return releases


def changelog_read() -> str:
    """The text of the plugin's public changelog. An OSError or an
    HTTPException where it cannot be read."""
    with urllib.request.urlopen(CHANGELOG_URL, timeout=SILENT_SECONDS) as answer:
        return answer.read().decode("utf-8", "replace")


class ChangelogReader:
    """The plugin's changelog, read through <read> when it is asked for, at
    most once an hour, a failed read included."""

    def __init__(self, read: Callable[[], str]) -> None:
        self._read = read
        self._lock = threading.Lock()
        self._tried_at: Optional[float] = None
        self._last_read: Optional[Changelog] = None

    def at(self, now: float) -> Optional[Changelog]:
        """The changelog as last read, None before any read has worked. A read
        due at <now> is made first; one that takes longer than WAIT_SECONDS
        goes on by itself, for a later call to find."""
        if self._take_turn(now):
            reading = threading.Thread(target=self._read_anew, args=(now,), daemon=True)
            reading.start()
            reading.join(WAIT_SECONDS)
        return self._last_read

    def _take_turn(self, now: float) -> bool:
        """Takes the turn to read at <now>, at most one in each
        READ_EVERY_SECONDS, and answers whether this caller got it."""
        with self._lock:
            if self._tried_at is not None and now - self._tried_at < READ_EVERY_SECONDS:
                return False
            self._tried_at = now
            return True

    def _read_anew(self, now: float) -> None:
        try:
            releases = releases_of(self._read())
        except (OSError, http.client.HTTPException) as error:
            warn("could not read the plugin's changelog: %s" % error)
            return
        if not releases:
            warn("the plugin's changelog lists no release")
            return
        self._last_read = Changelog(now, releases)
