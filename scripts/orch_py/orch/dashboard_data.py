"""The Dashboard data module, a concept module with no noun: what the
dashboard's page shows, read from the autopilots' volumes. The status files are
read at each call, a history file only once it has changed (HistoryReader), and
the session logs through orch.dashboard_logs, which does the same.

The volumes stand side by side under one directory, each a clone's main
checkout in a directory named for its autopilot's compose project. Of a volume
only its autopilot directory is read, and nothing is written.

dashboard_data answers one JSON-ready object:
  repos        one entry per autopilot, by project: project, repo (its Repo),
               version, behind (how many releases came after that version,
               null where that is not known), state (one of the state words
               below), history (known, or needs-update or broken as a state),
               age (since its watcher last wrote), pauses (the kind and the
               end, until, of each), and parts: for each part of the status
               file its data's age and whether it is old, or null while the
               part has not been read yet
  newest       the plugin's newest version and age (since the changelog it is
               taken from was read), or null before any read has worked
  usage        the weekly Claude usage, from the newest reading in any
               session log: percent, resets_at and age, the reading's; null
               when no log has one
  running, needs_human, up_next
               the items of all repos mixed, each naming its project and its
               issue, with url, title and phase, and beside them:
    running      age (since its start) and alive as the status file tells
                 them, the tickets being built, steps, and times, its flow's so
                 far (orch.dashboard_times' FlowTimes: total, waiting and
                 stages).
                 steps are the last ones of its session, the current one last:
                 the tool, null for a message, and the text. times is null for
                 a sync session, whose own time so far is its age, and where
                 the history or the start is not known. The longest running
                 comes first
    needs_human  kind, comment_url and age, the time it has waited. The
                 longest waiting comes first
    up_next      reason, and blockers. Every repo's first comes before any
                 repo's second, so each keeps its own order
  merge_queue  what the section Merging shows, a list of each kind:
    work         the work under way, by project and then by base branch, at most one
                 item for each: project, base, state (a word of orch.queue_work's
                 WorkState), age (since that state began), prs, the PRs held (each with
                 project, issue, url, title and pr), two or more for a batch and none
                 where the state is of the base itself, batch_pr, the open batch PR, null
                 for none, failing, the names of the base's failed checks, one that is
                 empty or only whitespace said in words (orch.ci's check_words), and
                 splitting, whether a failed batch of the base is being split
    approved     each approved PR that no item of work holds, mixed as up_next is,
                 so that each repo keeps its own order: project, issue, url, title,
                 pr, base, in_batch, whether the open batch PR of that base holds it,
                 and reason, why it is left out (a word of orch.queue_work's LeftOut),
                 null where none is known
    merged       each PR a watcher merged in the last 24 hours, the newest first
                 whatever its repo: project, issue, url, title, age (since the
                 merge), pr, and batch_pr, null for a PR merged alone
    unapproved   each finished PR that waits for the maintainer's approval: project,
                 issue, url, title (the issue's) and pr. Each repo's are by issue,
                 the oldest first, and the repos take turns as in up_next
  done         each flow that became done in the last 24 hours, the newest
               first: project, issue, url, title, age (since it was done) and
               times, as a running one's
  other_sessions
               every other session that ended in that time, the newest first:
               project, issue, url, title, age (since its end), phase, result
               (orch.history's word) and time, how long it ran
  typical_times
               one entry per repo whose history is known, by project: project,
               flows (how many became done in the last 30 days) and times: the
               median and slow (what the slowest tenth exceeds) of each stage
               and of the total, null for a stage no flow had; times is null
               for too few flows
A ticket, a blocker or a PR is a name and a url. Every age is in seconds, and a value
a file does not tell, or tells in a shape that is none, is null. All text but the
words for a nameless check is the files' own, and none is markup: showing it as text is
the page's part.

changelog_data answers the changelog entries behind those counts: releases,
the version and the text of each release since the oldest running version, the
newest first, so that a repo's own are the first <behind> of them.

A file that is missing, broken or of a format not known costs only its own
autopilot's data, and a history file only what is taken from it.
"""
from __future__ import annotations

import itertools
import json
import os
import re
import stat
from typing import (Any, BinaryIO, Collection, Dict, List, Mapping, NamedTuple, Optional, Sequence,
                    Tuple)

from orch.autopilot_session import iso_epoch
from orch.ci import check_words
from orch.common import json_int
from orch.dashboard_logs import (LogFile, LogReader, Step, Usage, log_files,
                                 own_path_check)
from orch.dashboard_times import DoneFlow, flows_done, running_times, typical_times
from orch.dashboard_versions import Changelog, Release
from orch.history import UNKNOWN, HistoryLine, history_lines, history_path
from orch.queue_status import MERGE_QUEUE, Item, Part, recent_merges
from orch.repo import PRINTABLE_NAME_PATTERN, repo_host
from orch.status_file import (FORMAT, NEEDS_HUMAN, PARTS, PAUSES, RUNNING, UP_NEXT, parts_of,
                              status_path)

# What an autopilot's status file says of it: its watcher reports; it has
# stopped reporting; the file is missing or of a format not known, so its
# plugin needs an update; the file cannot be read as one.
REPORTING, SILENT, NEEDS_UPDATE, BROKEN = "reporting", "silent", "needs-update", "broken"

# What a history file is where it can be used, one not written yet included.
KNOWN = "known"

# How old a status file, or a part's data, may be before the page says so.
FRESH_SECONDS = 180

# How far back the lists of done flows and of other ended sessions go.
RECENT_SECONDS = 24 * 60 * 60

# How far back the flows that typical times are taken from became done.
TYPICAL_SECONDS = 30 * 24 * 60 * 60

# An issue as orch.blockers' reference names it: #<n>, or <owner>/<name>#<n>.
# Nine digits at most: a longer number is no issue's, and int may refuse it.
REFERENCE = re.compile("(?P<repo>%s)?#(?P<number>[0-9]{1,9})" % PRINTABLE_NAME_PATTERN)


class Status(NamedTuple):
    """What an autopilot's status file tells: its <state> word, when it was
    written, its Repo and plugin version, and its parts by name. All but the
    state are empty where the file cannot be used."""

    state: str
    written_at: Optional[str] = None
    repo: Optional[str] = None
    version: Optional[str] = None
    parts: Mapping[str, Part] = {}


class History(NamedTuple):
    """What an autopilot's history file tells: its <state>, KNOWN, or
    NEEDS_UPDATE or BROKEN as a status file's, its <lines>, the done <flows>
    among them, and the <titles> by issue, all empty where the file cannot be
    used. Requests share it, so nothing may change what it holds."""

    state: str
    lines: Sequence[HistoryLine] = ()
    flows: Sequence[DoneFlow] = ()
    titles: Mapping[int, str] = {}


class Volume(NamedTuple):
    """What the files of <project>'s autopilot tell: its status file, its
    history, and the session logs, which give the last <steps> of its running
    sessions, by log file name."""

    project: str
    status: Status
    history: History
    steps: Mapping[str, List[Step]]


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


def _pr_link(repo: Optional[str], number: int) -> Dict[str, Optional[str]]:
    """PR #<number> of <repo>, its url None as _repo_url."""
    url = _repo_url(repo)
    return {"name": "#%d" % number, "url": url and "%s/pull/%d" % (url, number)}


def _reference_link(repo: Optional[str], name: str) -> Dict[str, Optional[str]]:
    """The issue <name> names beside <repo>'s own, linked where it reads as a
    reference; a repo it names is on <repo>'s host."""
    match = REFERENCE.fullmatch(name)
    if match is None:
        return {"name": name, "url": None}
    named = match["repo"]
    host = repo_host(repo or "")
    qualified = host + "/" + named if named and host else named
    return {"name": name, "url": _issue_url(qualified or repo, int(match["number"]))}


# --- reading a volume -----------------------------------------------------------


def _own_open(volume: str, path: str) -> BinaryIO:
    """The file <path> of the clone at <volume>, opened to be read. An OSError
    where it cannot be, and where it is no regular file in the volume's own
    autopilot directory: a link could lead to any other file."""
    own_path_check(volume, path)
    # Asked before it is opened: opening a named pipe would wait for a writer.
    if not stat.S_ISREG(os.stat(path).st_mode):
        raise OSError("%s is no regular file" % path)
    return open(path, "rb")


def _status_read(volume: str, now: float) -> Status:
    """What the status file of the clone at <volume> tells at <now>."""
    try:
        with _own_open(volume, status_path(volume)) as f:
            status = json.loads(f.read().decode("utf-8", "replace"), parse_int=json_int)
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


def _history_told(text: str) -> History:
    """What the history file's <text> tells."""
    lines = history_lines(text)
    if lines is None:
        return History(NEEDS_UPDATE)
    titles = {line.issue: line.title for line in lines if line.title}
    return History(KNOWN, lines, flows_done(lines), titles)


class HistoryReader:
    """Reads the volumes' history files, and keeps what each told until it
    changes: a history of a year is long and changes only when a session ends,
    while every open page asks six times a minute. One caller at a time may
    use it."""

    def __init__(self) -> None:
        # By volume: the file's size and last change in nanoseconds, and what it told.
        self._kept: Dict[str, Tuple[Tuple[int, int], History]] = {}

    def told(self, volume: str) -> History:
        """What the history file of the clone at <volume> tells. One that is
        missing or cannot be read is tried again the next time."""
        try:
            # Opened even where what it told is kept: one that no longer opens is broken.
            with _own_open(volume, history_path(volume)) as f:
                # Taken before the read, so that a line added during it is read the next time.
                found = os.fstat(f.fileno())
                mark = (found.st_size, found.st_mtime_ns)
                kept = self._kept.get(volume)
                if kept is not None and kept[0] == mark:
                    return kept[1]
                text = f.read().decode("utf-8", "replace")
        except (FileNotFoundError, NotADirectoryError):
            return History(KNOWN)
        except OSError:
            # The page shows the state.
            return History(BROKEN)
        told = _history_told(text)
        self._kept[volume] = (mark, told)
        return told

    def keep_only(self, volumes: Collection[str]) -> None:
        """Forgets what the history of every volume but <volumes>, those there
        now, told."""
        self._kept = {volume: kept for volume, kept in self._kept.items() if volume in volumes}


def _projects(directory: str) -> List[str]:
    """The compose projects whose volumes stand under <directory>, by name;
    none where there is no such directory."""
    try:
        with os.scandir(directory) as entries:
            return sorted(entry.name for entry in entries if entry.is_dir())
    except FileNotFoundError:
        return []


# --- what the page shows --------------------------------------------------------


def _releases_since(version: Optional[str],
                    changelog: Optional[Changelog]) -> Optional[List[Release]]:
    """The releases since the running <version>, the newest first; None where
    either is not known."""
    return None if changelog is None else changelog.newer_than(version)


def _repo_entry(volume: Volume, now: float, changelog: Optional[Changelog]) -> Dict[str, Any]:
    """The entry of <volume>'s autopilot among the repos."""
    status = volume.status
    parts: Dict[str, Optional[Dict[str, Any]]] = dict.fromkeys(PARTS)
    for name, part in status.parts.items():
        age = _age(part["read_at"], now)
        parts[name] = {"age": age, "old": age > FRESH_SECONDS}
    newer = _releases_since(status.version, changelog)
    return {"project": volume.project, "repo": status.repo, "version": status.version,
            "behind": None if newer is None else len(newer),
            "state": status.state, "history": volume.history.state,
            "age": _age(status.written_at, now), "parts": parts,
            "pauses": [{"kind": _text(pause.get("kind")), "until": _text(pause.get("until"))}
                       for pause in _items(status, PAUSES)]}


def _items(status: Status, name: str) -> List[Item]:
    """The items of the part <name>; none while it has not been read."""
    return status.parts[name]["items"] if name in status.parts else []


def _issue_items(volume: Volume, name: str, now: float) -> List[Dict[str, Any]]:
    """The items of <volume>'s part <name> that name an issue, each with
    what every section shows of it and what its own does."""
    shown = []
    for item in _items(volume.status, name):
        if "issue" not in item:
            continue
        shown.append({"project": volume.project, "issue": item["issue"],
                      "url": _issue_url(volume.status.repo, item["issue"]),
                      "title": _text(item.get("title")), "phase": _text(item.get("phase")),
                      **OWN_FIELDS[name](item, volume, now)})
    return shown


def _running_fields(item: Item, volume: Volume, now: float) -> Dict[str, Any]:
    alive, tickets = item.get("alive"), item.get("tickets")
    steps = volume.steps.get(_text(item.get("log")) or "", [])
    return {"age": _age(item.get("started_at"), now),
            "alive": alive if isinstance(alive, bool) else None,
            "steps": [step._asdict() for step in steps],
            "tickets": [_reference_link(volume.status.repo, "#%s" % ticket)
                        for ticket in (tickets if isinstance(tickets, list) else [])]}


def _running_items(volume: Volume, now: float) -> List[Dict[str, Any]]:
    """The running issues of <volume>, each with its flow's times so far."""
    items = _issue_items(volume, RUNNING, now)
    for item in items:
        times = None
        if item["age"] is not None and volume.history.state == KNOWN:
            times = running_times(volume.history.lines, HistoryLine(
                item["issue"], None, item["phase"] or "", int(now) - item["age"], int(now),
                UNKNOWN))
        item["times"] = times and times._asdict()
    return items


def _needs_human_fields(item: Item, volume: Volume, now: float) -> Dict[str, Any]:
    url = _text(item.get("url")) or ""
    issue_url = _issue_url(volume.status.repo, item["issue"])
    return {"kind": _text(item.get("kind")), "age": _age(item.get("commented_at"), now),
            "comment_url": url if url.startswith("https://") else issue_url}


def _up_next_fields(item: Item, volume: Volume, now: float) -> Dict[str, Any]:
    blockers = item.get("blockers")
    return {"reason": _text(item.get("reason")),
            "blockers": [_reference_link(volume.status.repo, str(blocker))
                         for blocker in (blockers if isinstance(blockers, list) else [])]}


# What each section shows of an item beside its issue.
OWN_FIELDS = {RUNNING: _running_fields, NEEDS_HUMAN: _needs_human_fields,
              UP_NEXT: _up_next_fields}


def _queue_items(status: Status, name: str) -> List[Item]:
    """The list <name> of the part merge_queue; none while it has not been read."""
    return status.parts[MERGE_QUEUE][name] if MERGE_QUEUE in status.parts else []


def _pr_fields(item: Item, volume: Volume) -> Dict[str, Any]:
    """What the section Merging shows of every PR: the <item> of <volume>'s part
    merge_queue, with its issue, its title and its links."""
    repo = volume.status.repo
    return {"project": volume.project, "issue": item["issue"],
            "url": _issue_url(repo, item["issue"]), "title": _text(item.get("title")),
            "pr": _pr_link(repo, item["pr"])}


def _batch_pr_link(volume: Volume, item: Item) -> Optional[Dict[str, Any]]:
    """The batch PR that <item> of <volume>'s part merge_queue names, None for none."""
    batch_pr = item.get("batch_pr")
    return _pr_link(volume.status.repo, batch_pr) if isinstance(batch_pr, int) else None


def _work_items(volume: Volume, now: float) -> List[Dict[str, Any]]:
    """The work under way on each base branch of <volume>'s repo."""
    return [{"project": volume.project, "base": item["base"], "state": item["state"],
             "age": _age(item["since"], now), "batch_pr": _batch_pr_link(volume, item),
             "prs": [_pr_fields(pr, volume) for pr in item["prs"]],
             "failing": [check_words(name) for name in item["failing"]],
             "splitting": item["splitting"]}
            for item in _queue_items(volume.status, "work")]


def _approved_items(volume: Volume) -> List[Dict[str, Any]]:
    """The approved PRs of <volume>'s repo that the work under way does not hold, in its
    order."""
    held = {pr["pr"] for work in _queue_items(volume.status, "work") for pr in work["prs"]}
    return [{**_pr_fields(item, volume), "base": item["base"], "in_batch": item["in_batch"],
             "reason": item["reason"]}
            for item in _queue_items(volume.status, "approved") if item["pr"] not in held]


def _merged_items(volume: Volume, now: float) -> List[Dict[str, Any]]:
    """The PRs the watcher of <volume> merged in the last 24 hours."""
    shown = []
    for item in recent_merges(_queue_items(volume.status, "merged"), now):
        shown.append({**_pr_fields(item, volume), "age": _age(item["merged_at"], now),
                      "batch_pr": _batch_pr_link(volume, item)})
    return shown


def _unapproved_items(volume: Volume) -> List[Dict[str, Any]]:
    """The PRs of <volume>'s repo that wait for an approval, the oldest issue first;
    none while they have not been read."""
    unapproved = volume.status.parts.get(MERGE_QUEUE, {}).get("unapproved", {"items": []})
    items = sorted(unapproved["items"], key=lambda item: (item["issue"], item["pr"]))
    return [_pr_fields(item, volume) for item in items]


def _ended_items(volume: Volume,
                 now: float) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """What <volume>'s history tells of the last 24 hours: the flows that
    became done then, and every other session that ended then."""
    oldest = int(now) - RECENT_SECONDS

    def shown(issue: int, end: int) -> Dict[str, Any]:
        return {"project": volume.project, "issue": issue,
                "url": _issue_url(volume.status.repo, issue), "title": volume.history.titles.get(issue),
                "age": max(0, int(now) - end)}

    recent = [flow for flow in volume.history.flows if flow.done_at >= oldest]
    counted = {session for flow in recent for session in flow.sessions}
    done = [{**shown(flow.issue, flow.done_at), "times": flow.times._asdict()} for flow in recent]
    others = [{**shown(line.issue, line.end), "phase": line.phase, "result": line.result,
               "time": line.end - line.start}
              for line in volume.history.lines if line.end >= oldest and line not in counted]
    return done, others


def _typical_entry(volume: Volume, now: float) -> Dict[str, Any]:
    """The typical times of <volume>'s repo, from its done flows."""
    oldest = int(now) - TYPICAL_SECONDS
    recent = [flow for flow in volume.history.flows if flow.done_at >= oldest]
    times = typical_times(recent)
    return {"project": volume.project, "flows": len(recent),
            "times": times and {name: typical and typical._asdict()
                                for name, typical in times.items()}}


def _in_turns(by_repo: Sequence[List[Dict[str, Any]]]) -> List[Dict[str, Any]]:
    """The items of <by_repo>, a list per repo, mixed: every repo's first before any
    repo's second, so that each keeps its own order."""
    ranks = itertools.zip_longest(*by_repo)
    return [item for item in itertools.chain(*ranks) if item is not None]


def _oldest_first(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """<items> by age, the oldest first and those of no known age last."""
    return sorted(items, key=lambda item: -1 if item["age"] is None else item["age"], reverse=True)


def _newest_entry(changelog: Optional[Changelog], now: float) -> Optional[Dict[str, Any]]:
    """The newest release <changelog> lists."""
    if changelog is None:
        return None
    return {"version": changelog.releases[0].version,
            "age": max(0, int(now) - int(changelog.read_at))}


def changelog_data(directory: str, now: float, changelog: Optional[Changelog]) -> Dict[str, Any]:
    """The entries of <changelog> that the page may show at <now> for the
    volumes under <directory>, as the module's docstring says."""
    since = [_releases_since(_status_read(os.path.join(directory, project), now).version, changelog)
             for project in _projects(directory)]
    longest = max((releases for releases in since if releases is not None), key=len, default=[])
    return {"releases": [release._asdict() for release in longest]}


def _running_steps(status: Status, logs: Mapping[str, LogFile],
                   reader: LogReader) -> Dict[str, List[Step]]:
    """The last steps of each of <logs> a running item of <status> names. Only
    a name listed among them is read, so none leads to another file."""
    named = {_text(item.get("log")) for item in _items(status, RUNNING)}
    return {name: reader.told(log).steps for name, log in logs.items() if name in named}


def _usage_shown(usage: Optional[Usage], now: float) -> Optional[Dict[str, Any]]:
    """The weekly usage as the page shows it, None where no log tells it."""
    if usage is None:
        return None
    return {"percent": usage.percent, "resets_at": usage.resets_at,
            "age": max(0, int(now) - usage.read_at)}


def dashboard_data(directory: str, log_reader: LogReader, history_reader: HistoryReader,
                   now: float, changelog: Optional[Changelog]) -> Dict[str, Any]:
    """What the page shows at <now> of the volumes under <directory>, their
    versions measured by <changelog>, as the module's docstring says.
    <log_reader> reads the session logs and <history_reader> the histories.
    Both are the same at each call, so that a file that has not changed is not
    read again."""
    volumes = []
    logs: List[LogFile] = []
    paths = {project: os.path.join(directory, project) for project in _projects(directory)}
    history_reader.keep_only(paths.values())
    for project, path in paths.items():
        status, own_logs = _status_read(path, now), log_files(path)
        volumes.append(Volume(project, status, history_reader.told(path),
                              _running_steps(status, own_logs, log_reader)))
        logs.extend(own_logs.values())
    log_reader.keep_only(logs)

    def by_repo(name: str) -> List[List[Dict[str, Any]]]:
        return [_issue_items(volume, name, now) for volume in volumes]

    running = [_running_items(volume, now) for volume in volumes]
    merged = [item for volume in volumes for item in _merged_items(volume, now)]
    done, others, typical = [], [], []
    for volume in volumes:
        if volume.history.state != KNOWN:
            continue
        repo_done, repo_others = _ended_items(volume, now)
        done += repo_done
        others += repo_others
        typical.append(_typical_entry(volume, now))
    return {
        "repos": [_repo_entry(volume, now, changelog) for volume in volumes],
        "newest": _newest_entry(changelog, now),
        "usage": _usage_shown(log_reader.newest_usage(logs), now),
        RUNNING: _oldest_first(list(itertools.chain(*running))),
        NEEDS_HUMAN: _oldest_first(list(itertools.chain(*by_repo(NEEDS_HUMAN)))),
        UP_NEXT: _in_turns(by_repo(UP_NEXT)),
        MERGE_QUEUE: {"work": [item for volume in volumes for item in _work_items(volume, now)],
                      "approved": _in_turns([_approved_items(volume) for volume in volumes]),
                      "merged": sorted(merged, key=lambda item: item["age"]),
                      "unapproved": _in_turns([_unapproved_items(volume) for volume in volumes])},
        "done": sorted(done, key=lambda item: item["age"]),
        "other_sessions": sorted(others, key=lambda item: item["age"]),
        "typical_times": typical}
