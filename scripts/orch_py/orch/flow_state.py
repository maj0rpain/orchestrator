"""The Flow state module, the one definition of a checkout's flow state,
.orchestrator/state.json: its keys, defaults and reading, read by the nouns
and the hooks alike (the edit guard and the planning message), and every write
of the file. Its bash copy, the hooks' readers, is gone. Python init writes a
new flow's seed - built from the key table's seed column, which holds its spec
phase, and created in one write - the multi-key writer (state_write_many, and
state_write_many_try for a caller that words its own failure) sets the keys
of a mapping in one write, each to its JSON value as given, the phase
writers (phase_write and phase_write_try) check a phase against the phases
module's table (orch/phases.py's PHASES) and record it, with any further
keys of the same mapping shape in the same write, and the state noun's
`state set` (orch.state) writes one settable key, the key table's owner
column saying which, turning its command-line text into a JSON value
itself. The golden state.json files of tests/flow_state/, under read/ and
refused/, pin the readers (ADR-0067); tests/test_init.py checks the seed's
parsed keys and values, as init writes them, against a dict of its own.

Beside the reader sit the refusals and guards built on it: flow_state_running,
the running-flow rule over its values, which the planning message
(orch.hooks.grilling) applies too, flow_state_active, the edit guard's flow
check (orch.hooks.guard), flow_holding_phase,
the guard a branch or issue an active flow holds answers to (ADR-0029),
STATE_UNREADABLE_MSG, the refusal an unreadable state.json earns,
require_state_exists, the refusal when there is no flow, require_state, the
refusal of no flow or an unreadable one, require_state_readable, the refusal
of a state file that exists but cannot be read, which state set makes,
require_state_read, a command's entry read of the keys it needs,
require_value, the refusal of a required field left empty, and require_issue,
the entry read of the flow's issue a command that needs one makes; then what
the base reads as when a flow never recorded it, flow_base_fallback_into, its
one copy. The review budget's fallback is the review-record module's
(orch.review_record).
"""
from __future__ import annotations

import os
import time
from collections import namedtuple
from types import MappingProxyType

from orch.common import (ORCH_DIR_NAME, UTC_STAMP_FORMAT, die, file_write_atomic,
                         int_as_test_reads, plain_number)
from orch.host import flow_cmd
from orch.jq import jq_tostring

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Any, Callable, Dict, Mapping, Optional, Sequence, Union
    from orch.base import LookupAdapters

# Every flow state key, in the order init seeds them into state.json, with its
# default, seed and owner: the one key table, which pytest's golden tests pin.
# Adding a key is one row here; an arg row also needs its value in
# flow_state_seed's arg_values, and without it init dies "could not build the
# state seed".
# default: what a key reads as when it is null or missing - a flow started by
# an older release lacks keys a fresh one seeds, and each reads back as its
# default; a stored false is never replaced by it. seed: the JSON literal
# Python init writes, or arg where init supplies the value at run time
# (flow_state_seed's arg_values). owner: - for a key `state set` may write;
# otherwise the reason it refuses, printed as "state set refuses <key>:
# <owner>". A settable key also needs its value rule in orch.state's
# VALUE_RULES. Only the keys skill prose sets are settable: every other key
# has a command that owns it, and that command's guard is the point - a phase
# set here would skip the handoff phase advance validates.
STATE_KEYS = (
    ("slug", "", "arg", "init seeds it"),
    # The seed holds the spec phase, the phase table's first, so init writes
    # a new flow's state file once.
    ("phase", "", '"spec"', "use phase advance (review ready and redo also move it)"),
    # Seeded from --issue when given; state.json carries no field for whether
    # it was adopted or published - nothing downstream needs that distinction
    # recorded (ADR-0005).
    ("issue", "", "arg", "-"),
    # When a flow base may change: see the docstring of set_flow in orch/base.py.
    ("base", "", "arg", "init seeds it"),
    ("branch", "", "null", "branch create records it"),
    ("pr", "", "null", "pr open records it"),
    ("base_sha", "", "null", "branch create records it"),
    # Null until the review loop asks a human for one, or autopilot run records
    # the plan's before a first-loop review session; review begin reads null as
    # the default.
    ("budget", "", "null", "-"),
    ("iteration", "0", "0", "review begin counts it"),
    # Seeded at flow level, because redo and a re-entry leave it alone and a
    # later loop renews it: one per loop, spent or not, renewed by review begin
    # at the first iteration of each loop, so that one refilled each iteration
    # could not become an infinite retry loop.
    ("flake_rerun_used", "false", "false", "-"),
    ("redo_count", "0", "0", "a redo that retires a branch counts it"),
    # Marks a flow whose handoffs must record Host fallbacks (handoff.py's
    # handoff_rule); an older flow without it reads false.
    ("host_fallbacks", "false", "true", "init seeds it"),
    ("created", "", "arg", "init seeds it"),
    ("updated", "", "arg", "every state change stamps it"),
)
_DEFAULTS = {key: default for key, default, _, _ in STATE_KEYS}

# The one spelling of the refusal a state.json that is not exactly one JSON
# object earns.
STATE_UNREADABLE_MSG = "state.json cannot be read - run orch.sh doctor --flow"
# The one spelling of the issue's required-field message.
NO_ISSUE_MSG = "no issue recorded in state - the spec phase must publish one first"


def flow_state_file(root: str) -> str:
    """The state file of the checkout at <root>, one trailing / stripped
    from <root>."""
    root = root[:-1] if root.endswith("/") else root
    return "%s/%s/state.json" % (root, ORCH_DIR_NAME)


def now(clock: Callable[[], float] = time.time) -> str:
    """The time <clock> reads as the created and updated stamp: ISO-8601,
    UTC, to the second, as bash's now printed it."""
    return time.strftime(UTC_STAMP_FORMAT, time.gmtime(clock()))


def _state_text(state: Mapping[str, Any]) -> str:
    """<state> as jq prints a state file: two-space indented, non-ASCII
    kept, and a trailing newline."""
    import json

    return json.dumps(state, indent=2, ensure_ascii=False) + "\n"


def flow_state_seed(slug: str, issue: str, base: str,
                    clock: Callable[[], float] = time.time) -> Dict[str, Any]:
    """The state a new flow is seeded with, ported from the deleted bash
    flow_state_seed: every key of the table in table order, a constant row
    its seed literal and an arg row its arg_values value, created and updated
    stamped with the time <clock> reads. An empty <issue> seeds null, any
    other a number. An arg row with no arg_values value raises KeyError: a
    programming error, never a seed of null."""
    import json

    stamp = now(clock)
    arg_values = {"slug": slug, "issue": int(issue) if issue else None, "base": base,
                  "created": stamp, "updated": stamp}
    return {key: arg_values[key] if seed == "arg" else json.loads(seed)
            for key, _, seed, _ in STATE_KEYS}


def flow_state_create(path: str, state: Mapping[str, Any]) -> bool:
    """Writes <state> to <path> as jq prints it, creating the file or
    replacing it whole, ported from the deleted bash flow_state_create:
    through a temporary file beside it, so a failed write - its directory
    gone included - leaves <path> untouched and no temporary file. Whether
    it succeeded."""
    return file_write_atomic(path, _state_text(state), make_directory=False)


def state_write_many_try(path: str, values: Mapping[str, Any],
                         clock: Callable[[], float] = time.time) -> bool:
    """Sets every key of <values> in the state file at <path> in one write,
    each to its JSON value as given: updated stamped with the time <clock>
    reads, then the keys set, each in place in the file's key order and a
    new one last, in the mapping's order, the file rewritten as
    flow_state_create writes it. Whether it succeeded, printing nothing and
    leaving the file untouched when it is absent, is not exactly one JSON
    object, or cannot be written."""
    state = _state_object(path)
    if state is None:
        return False
    state = dict(state, updated=now(clock))
    state.update(values)
    return flow_state_create(path, state)


def state_write_many(path: str, values: Mapping[str, Any],
                     clock: Callable[[], float] = time.time) -> None:
    """state_write_many_try, dying "could not record <keys> in <path> - the
    flow is unchanged" where the write fails, each key of <values> named in
    the mapping's order."""
    if not state_write_many_try(path, values, clock):
        die("could not record %s in %s - the flow is unchanged"
            % (", ".join(values), path))


def _phase_values(phase: str, values: Mapping[str, Any]) -> Dict[str, Any]:
    """The keys a phase write records: phase first, then <values>. Dies
    unless <phase> is a flow phase, as bash's require_flow_phase did."""
    from orch.phases import PHASES

    if phase not in PHASES:
        die("not a flow phase: %s (want one of: %s)" % (phase, " ".join(PHASES)))
    return {"phase": phase, **values}


def phase_write_try(path: str, phase: str, clock: Callable[[], float] = time.time,
                    values: Mapping[str, Any] = MappingProxyType({})) -> bool:
    """Records <phase> in the state file at <path>, ported from the deleted
    bash phase_write_try, with the keys of <values> written with it in one
    write (state_write_many_try): the phase and the keys are recorded
    together or not at all. Dies unless <phase> is a flow phase, writing
    nothing; whether the write succeeded otherwise, printing nothing and
    leaving the file untouched when it is absent, is not exactly one JSON
    object, or cannot be written, for a caller that words its own
    failure."""
    return state_write_many_try(path, _phase_values(phase, values), clock)


def phase_write(path: str, phase: str, clock: Callable[[], float] = time.time,
                values: Mapping[str, Any] = MappingProxyType({})) -> None:
    """phase_write_try, dying "could not record phase in <path> - the flow
    is unchanged" where the write fails, phase followed by each key of
    <values> in the mapping's order (state_write_many)."""
    state_write_many(path, _phase_values(phase, values), clock)


def _refuse_constant(name: str) -> Any:
    raise ValueError("not JSON: " + name)


def _state_int(text: str) -> Union[int, str]:
    """The JSON integer <text>, for json.loads's parse_int: <text> itself when
    it has more digits than a plain number (int_as_test_reads), so a reader
    takes it as it takes a word. Not the float json_int gives: that may be an
    infinity, which the next write would store and the next read refuse."""
    value = int_as_test_reads(text)
    return text if value is None else value


def _state_float(text: str) -> Union[float, str]:
    """The JSON number <text>, one with a point or an exponent, for json.loads's
    parse_float: <text> itself when it is too large for a float, as _state_int
    gives an integer too long, so that no write stores an infinity."""
    # Deferred: the hooks load this module, and a state file rarely holds a float.
    import math

    value = float(text)
    return text if math.isinf(value) else value


def _state_object(path: str) -> Optional[Dict[str, Any]]:
    """The JSON object the state file at <path> holds, read as bytes and
    decoded as UTF-8 with any bad byte replaced, its integers as _state_int
    and its other numbers as _state_float reads them. None when there is no
    file or it cannot be read, or when it is not exactly one JSON object
    (null, an array, truncated JSON, trailing text, a second value or a NaN or
    Infinity included)."""
    import json

    try:
        with open(path, "rb") as f:
            state = json.loads(f.read().decode("utf-8", "replace"), parse_int=_state_int,
                               parse_float=_state_float, parse_constant=_refuse_constant)
    except (OSError, ValueError, RecursionError):
        # A text nested too deep is a RecursionError.
        return None
    return state if isinstance(state, dict) else None


def flow_state_get_many(path: str, keys: Sequence[str]) -> Optional[Dict[str, str]]:
    """Every one of <keys> in the state file at <path>, in one read: a dict
    of each key's value as jq's tostring prints it, a NUL inside it dropped,
    or the key's table default when it is null or missing - never for a
    stored false or 0. None for a failed read, which assigns nothing: no
    file, or one that is not exactly one JSON object (null, an array,
    truncated JSON, trailing text or a second value included). A key outside
    the table raises ValueError, before any read: a programming error, never
    a failed read. With no keys nothing is read."""
    unknown = [key for key in keys if key not in _DEFAULTS]
    if unknown:
        raise ValueError("not a flow state key: %s" % ", ".join(unknown))
    if not keys:
        return {}
    state = _state_object(path)
    if state is None:
        return None
    values = {}
    for key in keys:
        value = state.get(key)
        values[key] = (_DEFAULTS[key] if value is None else jq_tostring(value)).replace("\0", "")
    return values


def flow_state_get(path: str, key: str) -> Optional[str]:
    """<key>'s value in the state file at <path>, as jq's tostring prints
    it, or its table default when it is null or missing - never for a stored
    false or 0. A NUL inside it is kept, as jq -r printed it. None for a
    failed read: no file, or one that is not exactly one JSON object. A key
    outside the table raises ValueError, before any read: a programming
    error, never a failed read."""
    if key not in _DEFAULTS:
        raise ValueError("not a flow state key: %s" % key)
    state = _state_object(path)
    if state is None:
        return None
    value = state.get(key)
    return _DEFAULTS[key] if value is None else jq_tostring(value)


def flow_state_running(values: Optional[Mapping[str, str]]) -> bool:
    """Whether a flow whose state file exists is running, judged on
    flow_state_get_many's <values>, which hold "phase": the running-flow
    rule's one copy. A failed read (None) is a running flow, so a guard
    fails closed; otherwise the flow runs unless its phase is exactly
    "done", as the reader gives it, a NUL dropped: finished work waiting for
    the next init to archive it (ADR-0009). Whether the file exists is the
    caller's check, made first: no file is no flow."""
    return values is None or values["phase"] != "done"


def flow_state_active(path: str) -> bool:
    """Whether the state file at <path> names a running flow, the edit
    guard's flow check. No file is no flow; otherwise flow_state_running
    judges the phase as flow_state_get_many reads it, so an unreadable file,
    or one with no phase, is a running flow."""
    if not os.path.isfile(path):
        return False
    return flow_state_running(flow_state_get_many(path, ("phase",)))


Hold = namedtuple("Hold", ("phase", "issue"))
Hold.__doc__ = (
    """An active flow's hold on a branch or issue: its phase, and the issue
    it holds, both from the one read that found the hold."""
)


class StateUnreadable(Exception):
    """state.json exists but cannot be read: a guard reading it fails
    closed."""


def flow_holding_phase(state_file: str, branch: str, issue: str) -> Optional[Hold]:
    """The Hold of the active flow (phase not done) recorded in <state_file>
    when it holds <branch>, or <issue> where one is given; None when there is
    no state file or no active flow holds them. Raises StateUnreadable when
    the file exists and cannot be read. Reads it only when it exists, in one
    read."""
    if not os.path.isfile(state_file):
        return None
    state = flow_state_get_many(state_file, ("phase", "branch", "issue"))
    if state is None:
        raise StateUnreadable(state_file)
    if state["phase"] == "done":
        return None
    if state["branch"] != branch and (not issue or state["issue"] != issue):
        return None
    return Hold(state["phase"], state["issue"])


def require_state_exists(state_file: str, env: Mapping[str, str], code: int = 1) -> None:
    """Dies, exit <code>, when there is no state file at <state_file>,
    naming the host's start command from <env>: the one spelling of the
    no-flow refusal."""
    if not os.path.isfile(state_file):
        die("no active flow (%s/state.json not found). Run %s first."
            % (ORCH_DIR_NAME, flow_cmd(env, "start")), code)


def require_state(state_file: str, env: Mapping[str, str]) -> None:
    """Dies unless an active flow's state file exists (require_state_exists)
    and is exactly one JSON object, STATE_UNREADABLE_MSG its refusal - as
    bash's require_state was, its bash copy gone: for a command that needs a
    flow but reads no key."""
    require_state_exists(state_file, env)
    require_state_readable(state_file)


def require_state_readable(state_file: str) -> None:
    """Dies with STATE_UNREADABLE_MSG when a state file exists at
    <state_file> but is not exactly one JSON object, as bash's
    require_state_readable did. A missing file passes: the caller settles
    whether a flow must exist."""
    if os.path.isfile(state_file) and _state_object(state_file) is None:
        die(STATE_UNREADABLE_MSG)


def require_state_read(state_file: str, env: Mapping[str, str], keys: Sequence[str],
                       code: int) -> Dict[str, str]:
    """A command's entry read: every one of <keys> in <state_file>, in one
    read (flow_state_get_many). Dies, exit <code> - 2 for a command that
    reserves exit 1 for a meaningful "no" - when there is no state file
    (require_state_exists), and with STATE_UNREADABLE_MSG when it cannot be
    read."""
    require_state_exists(state_file, env, code)
    state = flow_state_get_many(state_file, keys)
    if state is None:
        die(STATE_UNREADABLE_MSG, code)
    return state


# The one spelling of each required field's message, by key.
REQUIRED_MSGS = {
    "issue": NO_ISSUE_MSG,
    "branch": "no branch recorded in state",
    "pr": "no PR recorded in state - the implement phase opens it",
    "base_sha": "no base SHA recorded in state - branch create records it",
}


def require_value(key: str, value: str, code: int = 1) -> None:
    """Dies, exit <code>, with <key>'s required-field message when <value>
    is empty, as bash's require_value did. It reads nothing. A key with no message
    exits 2, whatever the value: a programming error."""
    message = REQUIRED_MSGS.get(key)
    if message is None:
        die("no required-field message for state key: %s" % key, 2)
    if not value:
        die(message, code)


def recorded_number(value: str) -> Union[int, str]:
    """A recorded issue or PR number <value> - flow state's issue or PR, or a
    side checkout's marker issue - as a gh adapter call takes it: a plain
    number as an int; anything else as it is, for gh to refuse with its own
    reason, as bash's adapter calls did."""
    return int(value) if plain_number(value) else value


def require_issue(state_file: str, env: Mapping[str, str],
                  keys: Sequence[str] = (), code: int = 1) -> Dict[str, str]:
    """The state read of <state_file>, its recorded issue and any further
    <keys> a caller reads with it, in one read; dies, exit <code> - 2 where
    bash's caller died through die2 - in the order bash's require_issue had,
    when there is no state file (naming the host's start command from <env>),
    when it cannot be read, and when no issue is recorded."""
    state = require_state_read(state_file, env, ("issue",) + tuple(keys), code)
    require_value("issue", state["issue"], code)
    return state


def flow_base_fallback_into(raw: str, adapters: LookupAdapters) -> str:
    """The base read from state, <raw>, or the default branch where it is
    empty - a flow started before base was recorded - read through the
    lookup's adapters <adapters>, the gh adapter made only when the default
    branch is looked up. Never fails."""
    if raw:
        return raw
    from orch.base import default_branch

    return default_branch(adapters).name

