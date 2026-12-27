"""`orch.sh state get [<key>]` and `orch.sh state set <key> <value>`, the
state noun, ported from the deleted bash state noun: a read of one key of the
flow's state.json, or the whole file as it stands, and a write of one key
skill prose sets. A module of its own rather than a part of orch.flow_state,
which the other nouns import for its readers and writers: this one is only
the command surface over them. The key table, its owner column included, is
orch.flow_state's STATE_KEYS. The one value that reaches the writer as
untyped text is `state set`'s command-line argument, so what checks it lives
here, beside its one caller: each settable key's value rule (VALUE_RULES),
which refuses any other value before the state file is read, and the coercion
that turns an accepted one into a JSON number, boolean or null, never a
string (cli_value_json). The writer takes every value as given.

Two departures from bash: `state set` refuses a value its key does not take,
where bash stored any other text as a string; and on a state.json that is not
exactly one JSON object, `state get <key>` and `state set` die with
STATE_UNREADABLE_MSG, as the nouns' entry read does, where bash passed jq's
own parse error and status through. `state get` with no key on one that cannot be opened
prints cat's error and status, as bash's `cat` did.
"""
from __future__ import annotations

import os
import sys
import time
from typing import Callable, List, Mapping, NamedTuple, Sequence, Union

from orch.common import die, is_positive_int, stderr_write, stdout_write
from orch.flow_state import (STATE_KEYS, STATE_UNREADABLE_MSG, flow_state_file, flow_state_get,
                             require_state_exists, require_state_readable, state_write_many)

TYPE_CHECKING = False
if TYPE_CHECKING:
    from orch.cli import RunContext

OPS = "get|set"

# Each key's owner: - for a key state set may write; otherwise the reason it
# refuses, printed as "state set refuses <key>: <owner>".
OWNERS = {key: owner for key, _, _, owner in STATE_KEYS}
# The keys state set may write, in table order.
SETTABLE = [key for key, owner in OWNERS.items() if owner == "-"]


class ValueRule(NamedTuple):
    """What `state set` takes for one key: <shape>, the wanted values in
    words, as the refusal prints them, and <accepts>, whether a command-line
    text is one of them."""
    shape: str
    accepts: Callable[[str], bool]


_POSITIVE_OR_NULL = ValueRule("a plain number of 1 or more, or null",
                              lambda text: text == "null" or is_positive_int(text))
# Each settable key's value rule: every key of SETTABLE needs one.
VALUE_RULES = {
    "issue": _POSITIVE_OR_NULL,
    "budget": _POSITIVE_OR_NULL,
    "flake_rerun_used": ValueRule("true or false", lambda text: text in ("true", "false")),
}

# The words `state set` stores as JSON literals.
_JSON_WORDS = {"null": None, "true": True, "false": False}


def cli_value_json(value: str) -> Union[int, bool, None]:
    """<value>, a command-line text its key's value rule accepts, as
    `state set` stores it: null, true and false literally, a plain number as
    the number it spells."""
    if value in _JSON_WORDS:
        return _JSON_WORDS[value]
    return int(value)


def get(argv: Sequence[str], state_file: str, env: Mapping[str, str]) -> None:
    """`orch.sh state get [<key>]`: <key>'s value (flow_state_get), or with
    no key the whole file as it stands, JSON or not. Dies with no flow, for
    a key outside the table "unknown state key: <key>", and with
    STATE_UNREADABLE_MSG when the key's file cannot be read. With no key, a
    file that cannot be opened prints cat's error, `cat: <path>: <reason>`,
    and exits 1, as bash's `cat` did. Any further argument is ignored, as
    bash ignored it."""
    require_state_exists(state_file, env)
    if not argv:
        try:
            with open(state_file, "rb") as f:
                text = f.read().decode("utf-8", "surrogateescape")
        except OSError as err:
            stderr_write("cat: %s: %s\n" % (state_file, os.strerror(err.errno)))
            sys.exit(1)
        stdout_write(text)
        return
    try:
        value = flow_state_get(state_file, argv[0])
    except ValueError:
        die("unknown state key: %s" % argv[0])
    if value is None:
        die(STATE_UNREADABLE_MSG)
    stdout_write(value + "\n")


def set_key(argv: Sequence[str], state_file: str, env: Mapping[str, str],
            clock: Callable[[], float]) -> None:
    """`orch.sh state set <key> <value>`: <value>, one <key>'s value rule
    accepts, stored under <key> as cli_value_json types it, updated stamped,
    printing nothing. Only the keys skill prose sets are public: every other
    key has a command that owns it, and that command's guard is the point - a
    phase set here would skip the handoff phase advance validates. Dies, in this
    order: with no flow, the usage line, an unknown key naming the settable
    ones, an owned key naming its owner, "state set <key> wants <shape>, got:
    <value>" for a value the key's rule refuses, then STATE_UNREADABLE_MSG for
    a file that cannot be read and "could not record <key> in <state> - the
    flow is unchanged" for a failed write, each leaving the file as it was."""
    require_state_exists(state_file, env)
    if len(argv) != 2:
        die("usage: orch.sh state set <key> <value>")
    key, value = argv
    owner = OWNERS.get(key)
    if owner is None:
        die("state set refuses %s: settable keys are %s" % (key, ", ".join(SETTABLE)))
    if owner != "-":
        die("state set refuses %s: %s" % (key, owner))
    rule = VALUE_RULES[key]
    if not rule.accepts(value):
        die("state set %s wants %s, got: %s" % (key, rule.shape, value))
    require_state_readable(state_file)
    state_write_many(state_file, {key: cli_value_json(value)}, clock)


def run(argv: List[str], context: RunContext,
        clock: Callable[[], float] = time.time) -> int:
    """`orch.sh state <op>` on the flow state of the root of the run's context
    <context>: the system clock unless a test hands in another; a missing or
    empty op is get."""
    env = context.env
    state_file = flow_state_file(context.root)
    op, rest = (argv[0] or "get", argv[1:]) if argv else ("get", [])
    if op == "get":
        get(rest, state_file, env)
    elif op == "set":
        set_key(rest, state_file, env, clock)
    else:
        die("unknown state op: %s (want %s)" % (op, OPS))
    return 0
