"""Junie's own files, read for orch.sh doctor's agent settings check
(ADR-0052): the newest Junie session for the checkout, from Junie's session
index, and what each orch agent ran on in it, from the log naming it among
the newest few; then, when some role has a Junie model set, the models
Junie did not recognise, from its newest log. Every log is listed once and
read at most once. doctor_records is the one entry: the agent settings
report imports this module only when its loop reaches the Junie row, so no
agent or autopilot verb loads it."""
from __future__ import annotations

import json
import os
import re
import stat

from orch.agent import AGENT_ROLES, agent_role_of
from orch.common import json_int, lines_of, read_raw
from orch.host import JUNIE

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Any, Dict, List, Optional, Tuple

    from orch.agent import ConfigCache

# The shape of the log line Junie writes when it runs an orch agent.
_EXEC_RE = re.compile(
    r"Executing agent custom_agent_(orch-[A-Za-z0-9-]*)_[0-9]* with parameters"
)
_LAST_NAME_RE = re.compile(
    r".*custom_agent_(orch-[A-Za-z0-9-]*)_[0-9]* with parameters"
)
# Junie's unrecognised-model phrase at every start position, overlapping ones
# included: a plain match would miss one starting inside an earlier one's
# value.
_UNRECOGNIZED_PHRASE = "Unrecognized 'model' value '"
_UNRECOGNIZED_AT_RE = re.compile(
    r"(?=%s([^']*)')" % re.escape(_UNRECOGNIZED_PHRASE)
)
_ALLOWED_NAMES_RE = re.compile(r".*(Allowed LLM names:.*)")
# The most logs the search for the log naming a session tries, newest first.
_SESSION_LOG_TRIES = 5


def _json_sort_key(value: Any) -> Tuple[int, Any]:
    """Total-order sort key matching jq's sort_by ordering across JSON types:
    null < false < true < numbers < strings < arrays < objects."""
    if value is None:
        return (0, 0)
    if isinstance(value, bool):
        return (1, int(value))
    if isinstance(value, (int, float)):
        return (2, value)
    if isinstance(value, str):
        return (3, value)
    if isinstance(value, list):
        return (4, tuple(_json_sort_key(item) for item in value))
    if isinstance(value, dict):
        return (5, tuple((k, _json_sort_key(v)) for k, v in sorted(value.items())))
    return (6, str(value))


def _junie_path(home: str, *parts: str) -> str:
    """<home>/.junie/<parts>, joined as bash's "$HOME"/.junie/... reads it:
    an empty <home> gives the absolute /.junie/..., never a cwd-relative path."""
    return "/".join((home, ".junie") + parts)


def _logs(home: str) -> List[str]:
    """Paths of the regular files <home>/.junie/logs/log-*.log, each stat'ed
    once, newest first by modification time and equal times by name - the
    log a strict "newer than the best" pass over a name-sorted listing picks
    comes first. A log whose stat fails is left out; none when the directory
    cannot be listed."""
    logs_dir = _junie_path(home, "logs")
    try:
        names = os.listdir(logs_dir)
    except OSError:
        return []
    dated: List[Tuple[int, str, str]] = []
    for name in names:
        if not (name.startswith("log-") and name.endswith(".log") and len(name) >= 8):
            continue
        path = os.path.join(logs_dir, name)
        try:
            info = os.stat(path)
        except OSError:
            continue
        if stat.S_ISREG(info.st_mode):
            dated.append((-info.st_mtime_ns, name, path))
    dated.sort()
    return [path for _, _, path in dated]


def _read_log(path: str) -> bytes:
    """The bytes of the Junie log at <path>, raising OSError when it cannot
    be read: every Junie log read goes through here."""
    with open(path, "rb") as f:
        return f.read()


def _log_lines(data: bytes) -> List[str]:
    """The lines of a Junie log's bytes <data>, decoded as UTF-8 with
    surrogateescape, each with its NUL bytes dropped as bash's read dropped
    them, so a logged value is compared as it prints."""
    text = data.decode("utf-8", "surrogateescape")
    return [line.replace("\0", "") for line in lines_of(text)]


def _read_log_lines(path: str) -> List[str]:
    """The lines of the Junie log at <path>; none when it cannot be read,
    as the doctor's checks stay best-effort."""
    try:
        return _log_lines(_read_log(path))
    except OSError:
        return []


def _session_log(
    logs: List[str], sid: str
) -> Tuple[Optional[List[str]], bool, Optional[bytes]]:
    """Reads the newest _SESSION_LOG_TRIES of <logs>, newest first, each
    once, up to the first that holds <sid>; a log that cannot be read counts
    toward the tries and is skipped. Returns (session_lines, logs_untried,
    newest_data): the lines of the log holding <sid>, None when no tried log
    holds it; whether the try limit leaves any of <logs> untried; and the
    newest log's undecoded bytes, b"" when there is none or it cannot be
    read, None when it is the session's own log."""
    needle = sid.encode("utf-8", "surrogateescape")
    logs_untried = len(logs) > _SESSION_LOG_TRIES
    newest_data = b""
    for index, path in enumerate(logs[:_SESSION_LOG_TRIES]):
        try:
            data = _read_log(path)
        except OSError:
            continue
        if needle in data:
            return _log_lines(data), logs_untried, (None if index == 0 else newest_data)
        if index == 0:
            newest_data = data
    return None, logs_untried, newest_data


def _field(line: str, word: str) -> str:
    """The value after <word>= in a Junie log line (not preceded by a letter),
    up to a space, comma or closing parenthesis; empty when absent."""
    match = re.match(r"^.*[^A-Za-z]" + re.escape(word) + r"=([^ ,)]*)", line)
    return match.group(1) if match is not None else ""


def _parse_json_stream(text: str) -> List[Any]:
    """Parses a stream of zero or more whitespace-separated JSON values (as
    `jq -s` reads JSONL or multi-line JSON objects), their integers as
    json_int reads them."""
    decoder = json.JSONDecoder(parse_int=json_int)
    values: List[Any] = []
    pos = 0
    length = len(text)
    while pos < length:
        while pos < length and text[pos] in " \t\r\n":
            pos += 1
        if pos >= length:
            break
        obj, pos = decoder.raw_decode(text, pos)
        values.append(obj)
    return values


def _check_session(
    root: str,
    home: str,
    records: List[Tuple[str, str]],
) -> Optional[str]:
    """The id of the newest Junie session for <root>, read best-effort from
    <home>/.junie/sessions/index.jsonl with stdlib json (no jq dependency);
    None, with a "cannot tell" record saying why, when no id is found."""
    index = _junie_path(home, "sessions", "index.jsonl")
    if not os.path.isfile(index):
        records.append(("ok", "junie session: cannot tell (no Junie session index)"))
        return None
    # Decoded with surrogateescape, as jq skipped over bytes that are not
    # UTF-8: only malformed JSON makes the index not parse.
    text = read_raw(index)
    values: Optional[List[Any]] = None
    if text is not None:
        try:
            values = _parse_json_stream(text)
        except (json.JSONDecodeError, RecursionError):
            # Reported below; an index nested too deep is a RecursionError.
            pass
    if values is None:
        records.append(("ok", "junie session: cannot tell (the session index does not parse)"))
        return None
    matched: List[Dict[str, Any]] = []
    for item in values:
        if item is None:
            continue
        if not isinstance(item, dict):
            records.append(("ok", "junie session: cannot tell (the session index does not parse)"))
            return None
        if item.get("projectDir") == root:
            matched.append(item)
    matched.sort(key=lambda entry: _json_sort_key(entry.get("updatedAt")))
    raw_sid = matched[-1].get("sessionId") if matched else None
    if raw_sid is None or raw_sid is False or raw_sid == "":
        records.append(("ok", "junie session: cannot tell (no session for this checkout)"))
        return None
    return str(raw_sid)


def _report_session_runs(
    cache: ConfigCache,
    sid: str,
    log_lines: Optional[List[str]],
    logs_untried: bool,
    records: List[Tuple[str, str]],
) -> None:
    """Best-effort report of what each orch-* agent ran on in Junie session
    <sid>, from <log_lines>, the lines of the log naming it (None when no
    tried log names it, <logs_untried> saying whether older logs were left
    untried), against each role's Junie setting."""
    if log_lines is None:
        if logs_untried:
            reason = "none of the newest %d logs names session %s" % (_SESSION_LOG_TRIES, sid)
        else:
            reason = "no log names session %s" % sid
        records.append(("ok", "junie session: cannot tell (%s)" % reason))
        return
    agents_ran: List[str] = []
    last_line: Dict[str, str] = {}
    for line in log_lines:
        if _EXEC_RE.search(line) is None:
            continue
        name_match = _LAST_NAME_RE.match(line)
        if name_match is None:
            continue
        agent_name = name_match.group(1)
        if agent_name not in last_line:
            agents_ran.append(agent_name)
        last_line[agent_name] = line
    if not agents_ran:
        records.append(("ok", "junie session: cannot tell (the log holds no agent runs)"))
        return
    pending: List[Tuple[str, str]] = []
    for agent_name in agents_ran:
        line = last_line[agent_name]
        model = _field(line, "model")
        if not model:
            records.append(("ok", "junie session: cannot tell (the log does not parse)"))
            return
        effort = "inherited"
        for word in ("effort", "reasoningEffort"):
            val = _field(line, word)
            if val and val != "null":
                effort = val
                break
        role = agent_role_of(agent_name)
        if role is not None:
            set_model, _ = cache.lookup("model", role, JUNIE)
            set_effort, _ = cache.lookup("effort", role, JUNIE)
        else:
            set_model, set_effort = "inherit", "inherit"
        mismatch = False
        if set_model != "inherit" and model != set_model and not model.startswith(set_model + "-"):
            mismatch = True
        if set_effort != "inherit" and effort != set_effort:
            mismatch = True
        verdict = "warn" if mismatch else "ok"
        pending.append((
            verdict,
            "junie %s ran model %s, effort %s (set model %s, effort %s)"
            % (agent_name, model, effort, set_model, set_effort),
        ))
    records.extend(pending)


def _any_model_set(cache: ConfigCache) -> bool:
    """Whether some role has a set Junie model: an effective Junie model
    other than inherit, so a hand-stored inherit counts as none. Only then
    can the unrecognised-model check produce a record."""
    return any(cache.lookup("model", role, JUNIE)[0] != "inherit" for role in AGENT_ROLES)


def _check_unrecognized(
    cache: ConfigCache,
    newest_lines: List[str],
    records: List[Tuple[str, str]],
) -> None:
    """Best-effort FAIL on Junie's own Unrecognized 'model' value lines when
    the value is a role's effective Junie model. The value inherit names no
    role's model - it is the setting's word for no model set, stored or not,
    and reaches no agent copy - so it fails no role. <newest_lines> is a
    list, never None: the lines of the newest Junie log, [] when there is no
    newest log or it cannot be read. This check reads no log itself."""
    values: List[str] = []
    seen = set()
    # A line reports the value of its last occurrence, but each value's last
    # line is the last naming it anywhere: one line can name two values.
    last_line: Dict[str, str] = {}
    for line in newest_lines:
        # The plain phrase first: the overlapping-match pattern tries every
        # character of a line, and most lines never name the phrase.
        if _UNRECOGNIZED_PHRASE not in line:
            continue
        occurrences = [m.group(1) for m in _UNRECOGNIZED_AT_RE.finditer(line)]
        if not occurrences:
            continue
        for occurrence in occurrences:
            last_line[occurrence] = line
        val = occurrences[-1]
        if val and val != "inherit" and val not in seen:
            seen.add(val)
            values.append(val)
    for val in values:
        names_match = _ALLOWED_NAMES_RE.match(last_line[val])
        names = names_match.group(1) if names_match is not None else ""
        for role in AGENT_ROLES:
            effective, src = cache.lookup("model", role, JUNIE)
            if effective != val:
                continue
            records.append((
                "fail",
                "Junie did not recognise model %s, set for %s (%s) - it fell back to the session model"
                % (val, role, src),
            ))
            if names:
                records.append(("remedy", names))
            records.append(("remedy", "orch.sh agent set %s --host junie --model <id>" % role))


def doctor_records(cache: ConfigCache, root: str, home: str) -> List[Tuple[str, str]]:
    """Junie's doctor records, each a kind and its message, in report order,
    for the checkout at <root> with Junie's files under <home> and each
    role's Junie setting read from the agent settings' config cache <cache>:
    the newest Junie session's agent runs, then, when some role has a Junie
    model set, the models Junie did not recognise, both from one listing of
    its logs and reading each log at most once. It reads no environment."""
    records: List[Tuple[str, str]] = []
    logs = _logs(home)
    sid = _check_session(root, home, records)
    if sid is not None:
        session_lines, logs_untried, newest_data = _session_log(logs, sid)
        _report_session_runs(cache, sid, session_lines, logs_untried, records)
    if _any_model_set(cache):
        if sid is None:
            newest_lines = _read_log_lines(logs[0]) if logs else []
        elif newest_data is None:
            # The newest log's lines are the session's only when the newest
            # log is the session's own; b"" (none, or unreadable) gives none.
            newest_lines = session_lines
        else:
            newest_lines = _log_lines(newest_data)
        _check_unrecognized(cache, newest_lines, records)
    return records
