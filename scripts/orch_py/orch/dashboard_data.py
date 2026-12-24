"""The Dashboard data module, a concept module with no noun: what the
dashboard's page shows, read anew from the autopilots' volumes at each call.

The volumes stand side by side under one directory, each a clone's main
checkout in a directory named for its autopilot's compose project. Of a volume
only its autopilot directory is read, and nothing is written.

dashboard_data answers one JSON-ready object:
  repos        one entry per autopilot, by project: project, repo (its Repo),
               url, version, state (one of the state words below), written_at
               and age (when its watcher last wrote and how long ago), pauses
               (the kind and the end, until, of each), and parts: for each
               part of the status file its data's age and whether it is old,
               or null while the part has not been read yet
  running, needs_human, up_next
               the items of all repos mixed, each naming its project and its
               issue, with url, title and phase, and beside them:
    running      started_at, age and alive as the status file tells them, and
                 the tickets being built. The longest running comes first
    needs_human  kind, comment_url and age, the time it has waited. The
                 longest waiting comes first
    up_next      reason, and blockers. Every repo's first comes before any
                 repo's second, so each keeps its own order
A ticket or a blocker is a name and a url. Every age is in seconds, and a value
a file does not tell, or tells in a shape that is none, is null. All text is
the files' own, never markup: showing it as text is the page's part.

A file that is missing, broken or of a format not known costs only its own
autopilot's data.
"""
from __future__ import annotations

import itertools
import json
import os
import re
import stat
from typing import Any, Dict, List, Mapping, NamedTuple, Optional

from orch.autopilot_session import iso_epoch
from orch.repo import PRINTABLE_NAME_PATTERN, repo_host
from orch.status_file import (FORMAT, NEEDS_HUMAN, PARTS, PAUSES, RUNNING, UP_NEXT, Item, Part,
                              parts_of, status_path)

# What an autopilot's status file says of it: its watcher reports; it has
# stopped reporting; the file is missing or of a format not known, so its
# plugin needs an update; the file cannot be read as one.
REPORTING, SILENT, NEEDS_UPDATE, BROKEN = "reporting", "silent", "needs-update", "broken"

# How old a status file, or a part's data, may be before the page says so.
FRESH_SECONDS = 180

# An issue as orch.blockers' reference names it: #<n>, or <owner>/<name>#<n>.
REFERENCE = re.compile("(?P<repo>%s)?#(?P<number>[0-9]+)" % PRINTABLE_NAME_PATTERN)


class Status(NamedTuple):
    """What an autopilot's status file tells: its <state> word, when it was
    written, its Repo and plugin version, and its parts by name. All but the
    state are empty where the file cannot be used."""

    state: str
    written_at: Optional[str] = None
    repo: Optional[str] = None
    version: Optional[str] = None
    parts: Mapping[str, Part] = {}


def _text(value: object) -> Optional[str]:
    """<value> where it is text, else None."""
    return value if isinstance(value, str) else None


def _age(value: object, now: float) -> Optional[int]:
    """The seconds from the UTC timestamp <value> to <now>, 0 for one still to
    come; None where <value> is none."""
    epoch = iso_epoch(value) if isinstance(value, str) else None
    return None if epoch is None else max(0, int(now) - epoch)


def _repo_url(repo: Optional[str]) -> Optional[str]:
    """The web address of <repo>, [HOST/]OWNER/REPO; None where it is no such
    name."""
    if repo is None or not re.fullmatch(PRINTABLE_NAME_PATTERN, repo):
        return None
    return "https://" + (repo if repo_host(repo) else "github.com/" + repo)


def _issue_url(repo: Optional[str], issue: int) -> Optional[str]:
    """The web address of issue #<issue> of <repo>, None as _repo_url."""
    url = _repo_url(repo)
    return url and "%s/issues/%d" % (url, issue)


def _reference_link(repo: Optional[str], name: str) -> Dict[str, Optional[str]]:
    """The issue <name> names beside <repo>'s own, linked where it reads as a
    reference; a repo it names is on <repo>'s host."""
    match = REFERENCE.fullmatch(name)
    if match is None:
        return {"name": name, "url": None}
    named = match["repo"]
    host = repo_host(repo or "")
    if named and host:
        named = host + "/" + named
    return {"name": name, "url": _issue_url(named or repo, int(match["number"]))}


# --- reading a volume -----------------------------------------------------------


def _status_bytes(volume: str) -> bytes:
    """The status file of the clone at <volume>. An OSError where it cannot be
    read, and where it is no regular file in the volume's own autopilot
    directory: a link could lead to any other file."""
    path = status_path(volume)
    own = os.path.join(os.path.realpath(volume), os.path.relpath(path, volume))
    if os.path.realpath(path) != own:
        raise OSError("%s is a link" % path)
    # Asked before it is opened: opening a named pipe would wait for a writer.
    if not stat.S_ISREG(os.stat(path).st_mode):
        raise OSError("%s is no regular file" % path)
    with open(path, "rb") as f:
        return f.read()


def _status_read(volume: str, now: float) -> Status:
    """What the status file of the clone at <volume> tells at <now>."""
    try:
        status = json.loads(_status_bytes(volume).decode("utf-8", "replace"))
    except (FileNotFoundError, NotADirectoryError):
        return Status(NEEDS_UPDATE)
    except (OSError, ValueError, RecursionError):
        # The page shows the state; a file nested too deep is a RecursionError.
        return Status(BROKEN)
    if not isinstance(status, dict):
        return Status(BROKEN)
    if status.get("format") != FORMAT:
        return Status(NEEDS_UPDATE)
    age = _age(status.get("written_at"), now)
    if age is None:
        return Status(BROKEN)
    parts = {name: part for name, part in parts_of(status).items()
             if _age(part.get("read_at"), now) is not None}
    return Status(SILENT if age > FRESH_SECONDS else REPORTING, status["written_at"],
                  _text(status.get("repo")), _text(status.get("version")), parts)


def _projects(directory: str) -> List[str]:
    """The compose projects whose volumes stand under <directory>, by name;
    none where there is no such directory."""
    try:
        with os.scandir(directory) as entries:
            return sorted(entry.name for entry in entries if entry.is_dir())
    except FileNotFoundError:
        return []


# --- what the page shows --------------------------------------------------------


def _repo_entry(project: str, status: Status, now: float) -> Dict[str, Any]:
    """The entry of <project>'s autopilot among the repos."""
    parts: Dict[str, Optional[Dict[str, Any]]] = dict.fromkeys(PARTS)
    for name, part in status.parts.items():
        age = _age(part["read_at"], now)
        parts[name] = {"age": age, "old": age > FRESH_SECONDS}
    return {"project": project, "repo": status.repo, "url": _repo_url(status.repo),
            "version": status.version, "state": status.state, "written_at": status.written_at,
            "age": _age(status.written_at, now), "parts": parts,
            "pauses": [{"kind": _text(pause.get("kind")), "until": _text(pause.get("until"))}
                       for pause in _items(status, PAUSES)]}


def _items(status: Status, name: str) -> List[Item]:
    """The items of the part <name>; none while it has not been read."""
    return status.parts[name]["items"] if name in status.parts else []


def _issue_items(project: str, status: Status, name: str, now: float) -> List[Dict[str, Any]]:
    """The items of <project>'s part <name> that name an issue, each with what
    every section shows of it and what its own does."""
    shown = []
    for item in _items(status, name):
        if "issue" not in item:
            continue
        shown.append({"project": project, "issue": item["issue"],
                      "url": _issue_url(status.repo, item["issue"]),
                      "title": _text(item.get("title")), "phase": _text(item.get("phase")),
                      **OWN_FIELDS[name](item, status.repo, now)})
    return shown


def _running_fields(item: Item, repo: Optional[str], now: float) -> Dict[str, Any]:
    alive, tickets = item.get("alive"), item.get("tickets")
    return {"started_at": _text(item.get("started_at")), "age": _age(item.get("started_at"), now),
            "alive": alive if isinstance(alive, bool) else None,
            "tickets": [_reference_link(repo, "#%s" % ticket)
                        for ticket in (tickets if isinstance(tickets, list) else [])]}


def _needs_human_fields(item: Item, repo: Optional[str], now: float) -> Dict[str, Any]:
    url = _text(item.get("url")) or ""
    return {"kind": _text(item.get("kind")), "age": _age(item.get("commented_at"), now),
            "comment_url": url if url.startswith("https://") else _issue_url(repo, item["issue"])}


def _up_next_fields(item: Item, repo: Optional[str], now: float) -> Dict[str, Any]:
    blockers = item.get("blockers")
    return {"reason": _text(item.get("reason")),
            "blockers": [_reference_link(repo, str(blocker))
                         for blocker in (blockers if isinstance(blockers, list) else [])]}


# What each section shows of an item beside its issue.
OWN_FIELDS = {RUNNING: _running_fields, NEEDS_HUMAN: _needs_human_fields,
              UP_NEXT: _up_next_fields}


def _oldest_first(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """<items> by age, the oldest first and those of no known age last."""
    return sorted(items, key=lambda item: -1 if item["age"] is None else item["age"], reverse=True)


def dashboard_data(directory: str, now: float) -> Dict[str, Any]:
    """What the page shows at <now> of the volumes under <directory>, as the
    module's docstring says."""
    statuses = {project: _status_read(os.path.join(directory, project), now)
                for project in _projects(directory)}

    def by_repo(name: str) -> List[List[Dict[str, Any]]]:
        return [_issue_items(project, status, name, now) for project, status in statuses.items()]

    ranks = itertools.zip_longest(*by_repo(UP_NEXT))
    return {
        "repos": [_repo_entry(project, status, now) for project, status in statuses.items()],
        RUNNING: _oldest_first(list(itertools.chain(*by_repo(RUNNING)))),
        NEEDS_HUMAN: _oldest_first(list(itertools.chain(*by_repo(NEEDS_HUMAN)))),
        UP_NEXT: [item for item in itertools.chain(*ranks) if item is not None]}
