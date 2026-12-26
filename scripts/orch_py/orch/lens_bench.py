"""lens_bench: the lens benchmark. `scripts/dev/lens-bench.py` runs main:

    lens-bench.py run <lens> --definition <rev> --out <dir> [-n N] [--model M]
    lens-bench.py measure <dir>...

`run` starts N headless runs (default 5) of one lens definition,
`agents/orch-lens-<lens>.md` read at git revision <rev>, on model M (default
claude-opus-5-5), against the lens's fixture, scripts/dev/lens-bench/<lens>/,
and collects them into <dir>, which it creates. `measure` turns one or more
such directories into a Markdown report on stdout.

A fixture holds `spec.md`, the spec body the lens reads; `map.md`, the
baseline map, when it has one; and `snapshot`, one line, the commit `run`
checks out in a temporary git worktree for the lens to explore. Each run reads
its six paths - spec body, comments file, repo root (the worktree), map file,
settled file and findings file - from a run directory of its own, `spec.md`,
`comments.md`, `map-<lens>.md`, `settled.md` and `lens-<lens>.md`; round 1 has
no map or settled file, so those two do not exist. `claude -p` runs from the
worktree, defining the definition as the agent `lens-new` and asking the
session to start it with the six paths. The worktree is removed when the runs
end or fail; an INT or TERM stops the running `claude -p` (its process group,
so what it started too), removes the worktree and exits 130, keeping the runs
already finished. A TERM of that group the system refuses is named on a
`lens-bench.py:` line instead, exiting 1, `claude -p` perhaps still running.

A directory holds `lens`, `revision` (the full SHA) and `model`, one line
each; `spec.md`, the fixture's spec body; `map.md`, the fixture's baseline
map, when it has one; and one subdirectory per run, `run-1` to `run-N`, each
holding `transcript.jsonl`, the lens agent's transcript, and `map.md`, the map
the lens wrote, when it wrote one.

Per directory, the report gives one row per run - turns (unique assistant
message ids), total input tokens (input + cache read + cache creation, counted
once per unique assistant message id), tool calls per turn, the lines each
ranged Read returned, the characters each Grep returned, each map entry's
range width and, with a baseline map, coverage - then the mean, median,
minimum and maximum of turns, input and coverage over its runs.

Coverage counts the baseline locations a run's map covers: an entry for the
same file whose line range overlaps the location's. A map line's location is
the `<path>:<start>-<end>` or `<path>:<line>` (the one-line range
`<line>-<line>`) the line opens with, after any leading whitespace, an optional `-`
or `*` list marker followed by whitespace, and an optional opening backtick;
a line opening with anything else has none, and anything after the location is
ignored. A run with no map has coverage 0 where there is a baseline map.

Then the diagnosis, per run and summed over the directory's runs. Each code
span (backticked text) in `spec.md`, as CommonMark reads one, is a name the
spec gives. A Read locates spec-named code when its path is a path-like name
(one with no space that holds a `/` or ends in an extension), or ends in `/`
and one; a Grep or Glob, when its pattern holds a name of 3 or more
characters, one of them a letter, digit or underscore, as a whole token, with
no letter, digit or underscore either side. A turn is `named` when all its
calls do, `mixed` when some do, and `unnamed` when none do or it makes no
call; the report gives each label's share of turns and of input. Beside it,
the carried cost by kind: a tool result's kind is `the spec` for the Read of
the first path in the lens's prompt, a ranged read for any other Read passing
offset or limit, a whole read for one passing neither, Grep/Glob for both, and
any other tool by its name. A turn's growth over the previous turn's context
is split among the results read since then by character count, or is
assistant output when there are none, and is carried over the turns left from
that turn on; the fixed base is the first turn's context times the number of
turns.

A repo-development tool: it does not ship to users. Usage errors exit 2. `run`
exits 1 naming the problem, having created no output directory and no
worktree, on an unknown lens (no fixture directory), a revision with no
definition of the lens, or an output directory that already exists; when a
run's `claude -p` fails or leaves no lens transcript, it exits 1 naming the
run, removing that run's subdirectory and keeping the runs before it.
`measure` exits 1 naming it on a missing directory, a directory missing its
lens, revision or model file or its spec body, or a run with no transcript,
before any report is printed.

A pure port of the deleted bash lens bench, quirks included, with no jq and no
awk. The numbers keep jq's arithmetic: IEEE doubles, printed as jq 1.7+
prints a computed number (jq_number). A transcript is read as `jq -s` reads
one; a shape jq's programs would have failed on is refused as not a
transcript. Messages read `lens-bench.py: <message>`.
"""
from __future__ import annotations

import contextlib
import glob
import json
import locale
import math
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
from decimal import Decimal
from typing import (IO, Any, AnyStr, Callable, Dict, Iterator, List, NamedTuple, Optional, Sequence,
                    Tuple, TypeVar)

from orch.common import (SPACE, exit_status, file_write, lines_of, plain_positive_number,
                         read_bytes, read_bytes_opt, read_raw, read_text, rm_rf, stderr_write,
                         stdout_write, trim)
from orch.git import CANNOT_START, Git, GitFailure, cannot_start_refusal, git_failed
from orch.jq import JQ_WHITESPACE, JqUnreadable, jq_alternative, jq_field
from orch.space_class import SPACE_CLASS
from orch.wakeup import STOP_SIGNALS, Wakeup, held_steps, stops_recorded

NAME = "lens-bench.py"
USAGE = ("usage: lens-bench.py run <lens> --definition <rev> --out <dir> [-n N] [--model M]\n"
         "usage: lens-bench.py measure <dir>...\n")
DEFAULT_MODEL = "claude-opus-5-5"
DEFAULT_RUNS = 5
# The agent name the definition is given for the session to start.
AGENT = "lens-new"
PROMPT_HEAD = ("Start the lens-new subagent with exactly this prompt and nothing else, "
               "then reply with its reply:")

# A `claude -p` runner: (argument list, working directory, stdout file) to
# its exit status.
Runner = Callable[[List[str], str, IO[bytes]], int]
# What a step run by _with_stops_recorded answers.
T = TypeVar("T")

_JQ_TRIM = re.compile("^[%s]+|[%s]+$" % (JQ_WHITESPACE, JQ_WHITESPACE))
_JQ_NO_SPACE = re.compile("[^%s]+" % JQ_WHITESPACE)
_WORD_CHAR = re.compile("[A-Za-z0-9_]")
_EXTENSION = re.compile(r"\.[A-Za-z0-9]+$")
_NUMBERED_LINE = re.compile("^ *[0-9]+(\t|→)")
_JSON_SPACE = re.compile(r"[ \t\n\r]*")


class _Failed(Exception):
    """A refusal: its message, printed as `lens-bench.py: <message>`, and
    exit 1."""


class _Usage(Exception):
    """A usage error: both usage lines, and exit 2."""


class _Exited(Exception):
    """A step that failed with no message of ours, ending the run: the
    status it exits with."""


class _Signalled(BaseException):
    """An INT or TERM during `run`, raised by its handler, or on a stop
    recorded while claude or a git of the runs collection ran, or the
    temporary directory was made (_with_stops_recorded), that child ended or
    that directory kept by then: exit 130 through the cleanup."""


# --- jq's values ----------------------------------------------------------------------


def jq_number(x: float) -> str:
    """<x> as jq 1.7+ prints a computed number: its shortest round-trip
    digits, fixed unless the decimal point falls 4 or more places before
    them or more than 15 places past their end, an exponent of at least two
    digits otherwise; -0 as -0, infinities as the largest double, NaN as
    null."""
    if math.isnan(x):
        return "null"
    if math.isinf(x):
        x = math.copysign(sys.float_info.max, x)
    if x == 0:
        return "-0" if math.copysign(1.0, x) < 0 else "0"
    sign = "-" if x < 0 else ""
    _, digit_tuple, exponent = Decimal(repr(abs(x))).normalize().as_tuple()
    digits = "".join(str(d) for d in digit_tuple)
    point = len(digits) + int(exponent)
    if point <= -4 or point > len(digits) + 15:
        power = point - 1
        mantissa = digits[0] + ("." + digits[1:] if len(digits) > 1 else "")
        return "%s%se%s%02d" % (sign, mantissa, "-" if power < 0 else "+", abs(power))
    if point <= 0:
        return sign + "0." + "0" * -point + digits
    if point >= len(digits):
        return sign + digits + "0" * (point - len(digits))
    return sign + digits[:point] + "." + digits[point:]


def _num(x: float) -> str:
    """jq's `num`: a whole number as it is, any other rounded half up to one
    decimal place."""
    if x == math.floor(x):
        return jq_number(x)
    return jq_number(math.floor(x * 10 + 0.5) / 10)


def _tojson(value: Any) -> str:
    """<value> as jq's tojson writes it: compact, numbers as jq prints them."""
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False).replace("\x7f", "\\u007f")
    if value is None or isinstance(value, bool):
        return json.dumps(value)
    if isinstance(value, float):
        return jq_number(value)
    if isinstance(value, list):
        return "[" + ",".join(_tojson(item) for item in value) + "]"
    return "{" + ",".join(_tojson(key) + ":" + _tojson(item) for key, item in value.items()) + "}"


def _pretty(value: Any, depth: int = 0) -> str:
    """<value> as jq prints it unflagged: two spaces an indent level, a
    non-empty array's items and object's members one to a line, numbers as
    jq prints them."""
    inner = "  " * (depth + 1)
    if isinstance(value, list) and value:
        items = [inner + _pretty(item, depth + 1) for item in value]
    elif isinstance(value, dict) and value:
        items = [inner + _tojson(key) + ": " + _pretty(item, depth + 1)
                 for key, item in value.items()]
    else:
        return _tojson(value)
    opener, closer = ("[", "]") if isinstance(value, list) else ("{", "}")
    return opener + "\n" + ",\n".join(items) + "\n" + "  " * depth + closer


def _tostring(value: Any) -> str:
    """jq's tostring: a string as itself, anything else as its JSON."""
    return value if isinstance(value, str) else _tojson(value)


def _json_values(data: bytes) -> Iterator[Any]:
    """The JSON values of a stream, as jq reads them: whitespace apart, bytes
    that are not UTF-8 replaced, every number a double. Raises JqUnreadable
    where the stream stops parsing, after the values before it."""
    text = data.decode("utf-8", "replace")
    decoder = json.JSONDecoder(parse_int=float)
    at = _JSON_SPACE.match(text, 0).end()
    while at < len(text):
        try:
            value, at = decoder.raw_decode(text, at)
        except (ValueError, RecursionError):
            raise JqUnreadable() from None
        yield value
        at = _JSON_SPACE.match(text, at).end()


def _raw_outputs(data: bytes, key: str) -> Tuple[str, bool]:
    """What `jq -r '.<key> // empty'` prints on <data> as a command
    substitution takes it, trailing newlines dropped, and whether jq ended
    without an error: a value it stopped at leaves the lines before it."""
    lines = []
    ok = True
    try:
        for value in _json_values(data):
            found = jq_alternative(jq_field(value, key), None)
            if found is not None:
                lines.append(found if isinstance(found, str) else _pretty(found))
    except JqUnreadable:
        ok = False
    return "".join(line + "\n" for line in lines).rstrip("\n"), ok


def _has(value: Any, key: str) -> bool:
    """jq's `has(<key>)`: false on null, an error on anything not an object."""
    if value is None:
        return False
    if isinstance(value, dict):
        return key in value
    raise JqUnreadable()


def _each(value: Any) -> List[Any]:
    """jq's `.[]?`: an array's items, an object's values, nothing else."""
    if isinstance(value, list):
        return value
    if isinstance(value, dict):
        return list(value.values())
    return []


def _add(values: Sequence[float]) -> Optional[float]:
    """jq's `add`: the values summed in order, null for none."""
    total: Optional[float] = None
    for value in values:
        total = value if total is None else total + value
    return total


def _add_or_zero(values: Sequence[float]) -> float:
    """jq's `add // 0`."""
    total = _add(values)
    return 0.0 if total is None else total


def _number(value: Any) -> float:
    """A token count as jq's `+` takes it: a number, null or false as 0, an
    error on anything else."""
    value = jq_alternative(value, 0.0)
    if isinstance(value, bool) or not isinstance(value, float):
        raise JqUnreadable()
    return value


def _jq_trim(text: str) -> str:
    """jq's gsub("^\\\\s+|\\\\s+$"; "")."""
    return _JQ_TRIM.sub("", text)


def _text(content: Any) -> str:
    """jq's `text` of a message content: a string as itself, an array's
    items' texts joined, anything else empty."""
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""
    pieces = []
    for item in content:
        piece = jq_alternative(item.get("text"), "") if isinstance(item, dict) else _tostring(item)
        pieces.append(_tostring(piece))
    return "".join(pieces)


# --- one transcript --------------------------------------------------------------------


class Turn(NamedTuple):
    """One assistant message id's turn: its context (total input), its tool
    uses, and the (tool-use id, text) of each tool result read since the
    turn before it."""
    context: float
    uses: List[Dict[str, Any]]
    results: List[Tuple[str, str]]


class Transcript(NamedTuple):
    """A transcript read as the jq prelude's `turns`: its first user prompt
    carrying no tool result (None when there is none), its turns, and every
    tool result's text by tool-use id."""
    prompt: Optional[str]
    turns: List[Turn]
    results: Dict[str, str]


def _slurped(path: str) -> List[Any]:
    """The transcript at <path>'s values, as `jq -s` reads them; JqUnreadable
    when it cannot be read or does not parse."""
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError:
        raise JqUnreadable() from None
    return list(_json_values(data))


def _total_input(usage: Any) -> float:
    """A usage's input tokens, cached ones counted."""
    return (_number(jq_field(usage, "input_tokens"))
            + _number(jq_field(usage, "cache_read_input_tokens"))
            + _number(jq_field(usage, "cache_creation_input_tokens")))


def _is(value: Any, kind: str) -> bool:
    """Whether <value> is an object whose type is <kind>."""
    return isinstance(value, dict) and value.get("type") == kind


def transcript_of(messages: List[Any]) -> Transcript:
    """The prelude's `turns` of a slurped transcript."""
    prompt: Optional[str] = None
    turns: List[Turn] = []
    at: Dict[str, int] = {}
    pending: List[Tuple[str, str]] = []
    results: Dict[str, str] = {}
    for message in messages:
        message_body = jq_alternative(jq_field(message, "message"), {})
        if jq_field(message, "type") == "assistant" and jq_field(message_body, "id") is not None:
            message_id = jq_field(message_body, "id")
            if not isinstance(message_id, str):
                raise JqUnreadable()
            if message_id not in at:
                at[message_id] = len(turns)
                usage = jq_alternative(jq_field(message_body, "usage"), {})
                turns.append(Turn(_total_input(usage), [], pending))
                pending = []
            uses = turns[at[message_id]].uses
            content = jq_alternative(jq_field(message_body, "content"), [])
            uses.extend(u for u in _each(content) if _is(u, "tool_use"))
        elif jq_field(message, "type") == "user":
            content = jq_field(message_body, "content")
            if prompt is None and (isinstance(content, str) or not any(
                    _is(item, "tool_result") for item in _each(jq_alternative(content, [])))):
                prompt = _text(content)
            if isinstance(content, list):
                for item in content:
                    if not _is(item, "tool_result"):
                        continue
                    use_id = item.get("tool_use_id")
                    if not isinstance(use_id, str):
                        raise JqUnreadable()
                    text = _text(item.get("content"))
                    pending.append((use_id, text))
                    results[use_id] = text
    return Transcript(prompt, turns, results)


def _ranged_read(use: Dict[str, Any]) -> bool:
    """Whether a tool use is a Read passing offset or limit."""
    return use.get("name") == "Read" and (_has(use.get("input"), "offset")
                                          or _has(use.get("input"), "limit"))


def _use_id(use: Dict[str, Any]) -> str:
    """A tool use's `.id`; JqUnreadable when it is no string, as jq's object
    index on it fails."""
    ident = use.get("id")
    if not isinstance(ident, str):
        raise JqUnreadable()
    return ident


def _result_of(transcript: Transcript, use: Dict[str, Any]) -> str:
    """`$t.results[.id] // ""`: the text of <use>'s result, empty when none
    came."""
    return transcript.results.get(_use_id(use), "")


class Measures(NamedTuple):
    """One run's row: turns, total input, then the tool calls per turn,
    ranged Read line counts and Grep result characters, each a list."""
    turns: float
    input: float
    calls: List[float]
    reads: List[float]
    greps: List[float]


def measures_of(transcript: Transcript) -> Measures:
    """The per-run measures of one transcript."""
    uses = [use for turn in transcript.turns for use in turn.uses]
    reads = [float(sum(1 for line in _result_of(transcript, use).split("\n")
                       if _NUMBERED_LINE.match(line)))
             for use in uses if _ranged_read(use)]
    greps = [float(len(_result_of(transcript, use))) for use in uses
             if use.get("name") == "Grep"]
    return Measures(float(len(transcript.turns)),
                    _add_or_zero([turn.context for turn in transcript.turns]),
                    [float(len(turn.uses)) for turn in transcript.turns], reads, greps)


def _listed(values: List[float]) -> str:
    """The values space-separated, or - when there are none."""
    return " ".join(jq_number(value) for value in values) or "-"


# --- the diagnosis ---------------------------------------------------------------------


class Diagnosis(NamedTuple):
    """One run's diagnosis: per label, its turns and their input, and per
    kind, the carried cost, each an object in jq's key order."""
    run: str
    turns: Dict[str, float]
    input: Dict[str, float]
    carried: Dict[str, float]


def _family(use: Dict[str, Any]) -> Any:
    """read for a Read, search for a Grep or Glob, any other tool's name."""
    name = use.get("name")
    if name == "Read":
        return "read"
    if name in ("Grep", "Glob"):
        return "search"
    return name


def _pathlike(name: str) -> bool:
    """A name with no space that holds a / or ends in an extension."""
    return bool(_JQ_NO_SPACE.fullmatch(name)) and ("/" in name or bool(_EXTENSION.search(name)))


def _token_in(name: str, text: str) -> bool:
    """Whether <name> is in <text> as a whole token: no letter, digit or
    underscore either side of an occurrence."""
    at = text.find(name)
    while at != -1:
        end = at + len(name)
        if ((at == 0 or not _WORD_CHAR.match(text[at - 1]))
                and (end == len(text) or not _WORD_CHAR.match(text[end]))):
            return True
        at = text.find(name, at + 1)
    return False


def _located(use: Dict[str, Any], names: List[str]) -> bool:
    """Whether a tool use targets a name the spec gives."""
    family = _family(use)
    if family == "read":
        path = jq_field(use.get("input"), "file_path")
        return isinstance(path, str) and any(
            path == name or path.endswith("/" + name) for name in names if _pathlike(name))
    if family == "search":
        pattern = jq_field(use.get("input"), "pattern")
        return isinstance(pattern, str) and any(
            _token_in(name, pattern) for name in names
            if len(name) >= 3 and _WORD_CHAR.search(name))
    return False


def _tag(turn: Turn, names: List[str]) -> str:
    """A turn's label: named, mixed or unnamed."""
    located = [_located(use, names) for use in turn.uses]
    if located and all(located):
        return "named"
    return "mixed" if any(located) else "unnamed"


def _bump(totals: Dict[str, float], key: Any, amount: float) -> None:
    """jq's `.[<key>] += <amount>`: a key not there yet is added at the end."""
    if not isinstance(key, str):
        raise JqUnreadable()
    totals[key] = totals[key] + amount if key in totals else amount


def diagnosis_of(transcript: Transcript, names: List[str], run_name: str) -> Diagnosis:
    """The diagnosis of one transcript: <names> the spec's, <run_name> the run's
    name."""
    by_id: Dict[str, Dict[str, Any]] = {}
    for turn in transcript.turns:
        for use in turn.uses:
            by_id[_use_id(use)] = use
    lines = [line for line in (transcript.prompt or "").split("\n") if line != ""]
    spec = _jq_trim(lines[0] if lines else "")

    def kind(ident: str) -> Any:
        use = by_id.get(ident) or {"name": "unknown", "input": {}}
        family = _family(use)
        if family == "read":
            if jq_field(use.get("input"), "file_path") == spec:
                return "the spec"
            return "ranged reads" if _ranged_read(use) else "whole reads"
        return "Grep/Glob" if family == "search" else use.get("name")

    turns = transcript.turns
    count = len(turns)
    labels = {"named": 0.0, "mixed": 0.0, "unnamed": 0.0}
    inputs = {"named": 0.0, "mixed": 0.0, "unnamed": 0.0}
    for turn in turns:
        label = _tag(turn, names)
        labels[label] += 1
        inputs[label] += turn.context
    carried = {"fixed base": turns[0].context * count if count > 0 else 0.0, "the spec": 0.0,
               "ranged reads": 0.0, "whole reads": 0.0, "Grep/Glob": 0.0,
               "assistant output": 0.0}
    for i in range(1, count):
        growth = turns[i].context - turns[i - 1].context
        left = float(count - i)
        sizes = [(ident, float(len(text))) for ident, text in turns[i].results]
        chars = _add_or_zero([size for _, size in sizes])
        if not sizes:
            carried["assistant output"] += growth * left
            continue
        for ident, size in sizes:
            share = size / chars if chars > 0 else 1 / float(len(sizes))
            _bump(carried, kind(ident), growth * left * share)
    return Diagnosis(run_name, labels, inputs, carried)


def _cell(value: float, whole: float) -> str:
    """A value and its share of <whole>, as `<rounded> (<share>%)`."""
    share = _num(0.0 if whole == 0 else value * 100 / whole)
    return "%s (%s%%)" % (jq_number(float(math.floor(value + 0.5))), share)


def _summed(objects: List[Dict[str, float]]) -> Dict[str, float]:
    """The objects summed key by key, keys in the order they first come."""
    totals: Dict[str, float] = {}
    for one in objects:
        for key, value in one.items():
            _bump(totals, key, value)
    return totals


def _heading(kind: str) -> str:
    """A kind's column heading: its first character in ASCII upper case."""
    head = kind[:1]
    return (head.upper() if "a" <= head <= "z" else head) + kind[1:]


FIRST_KINDS = ["fixed base", "the spec", "ranged reads", "whole reads", "Grep/Glob"]


def diagnosis_report(diagnoses: List[Diagnosis]) -> str:
    """The diagnosis tables of one directory: each label's share of turns
    and of input, then the carried cost by kind, one row per run and one
    summed over them. Every other tool is a column by its name."""
    tools = sorted({key for one in diagnoses for key in one.carried}
                   - set(FIRST_KINDS) - {"assistant output"})
    kinds = FIRST_KINDS + tools + ["assistant output"]
    rows = diagnoses + [Diagnosis("All runs", _summed([one.turns for one in diagnoses]),
                                  _summed([one.input for one in diagnoses]),
                                  _summed([one.carried for one in diagnoses]))]
    lines = ["Diagnosis: each turn is named when all its tool calls target a name the spec gives "
             "(a backticked span), unnamed when none does or it makes none, and mixed otherwise.",
             "",
             "| Run | Named turns | Mixed turns | Unnamed turns | Named input | Mixed input "
             "| Unnamed input |",
             "|---|---|---|---|---|---|---|"]
    for row in rows:
        turns = _add(list(row.turns.values()))
        inputs = _add(list(row.input.values()))
        cells = [_cell(row.turns[label], turns) for label in ("named", "mixed", "unnamed")]
        cells += [_cell(row.input[label], inputs) for label in ("named", "mixed", "unnamed")]
        lines.append("| %s | %s |" % (row.run, " | ".join(cells)))
    lines += ["",
              "Carried cost by kind: each tool result carries its share of the next turn's growth "
              "over the turns left, and the fixed base is the first turn's context over every "
              "turn.",
              "",
              "| Run | %s |" % " | ".join(_heading(kind) for kind in kinds),
              "|%s---|" % ("---|" * len(kinds))]
    for row in rows:
        whole = _add(list(row.carried.values()))
        lines.append("| %s | %s |" % (
            row.run, " | ".join(_cell(row.carried.get(kind, 0.0), whole) for kind in kinds)))
    return "".join(line + "\n" for line in lines)


def summary_row(label: str, values: List[float], total: str = "") -> str:
    """The Markdown summary row of <values>: mean, median, minimum and
    maximum, each as <value>/<total> when a total is given."""
    ordered = sorted(values)
    count = len(ordered)
    mean = _add(ordered) / count
    if count % 2 == 1:
        median = ordered[(count - 1) // 2]
    else:
        median = (ordered[count // 2 - 1] + ordered[count // 2]) / 2
    suffix = "/" + total if total else ""
    cells = [_num(value) + suffix for value in (mean, median, ordered[0], ordered[-1])]
    return "| %s | %s |\n" % (label, " | ".join(cells))


# --- code spans ------------------------------------------------------------------------

_FENCE = re.compile("^(```|~~~)")
_HEADING = re.compile(r"^#(#?#?#?#?#?)([ \t]|\Z)")
_ITEM = re.compile(r"^([-*+]|[0-9]+[.)])([ \t]|\Z)")
_FENCE_RUN = re.compile("^(`+|~+)")
_FENCE_CLOSE = re.compile("(`+|~+)[ \t]*")


def _indent(text: str) -> int:
    """The columns <text>'s leading spaces and tabs take, a tab to the next
    multiple of 4."""
    columns = 0
    for char in text:
        if char == " ":
            columns += 1
        elif char == "\t":
            columns += 4 - columns % 4
        else:
            break
    return columns


def _opens_fence(text: str) -> bool:
    """Whether <text>, a line from its first non-blank character, is shaped
    as a fence opener: a run of three or more tildes, whatever follows it, or
    of three or more backticks with no backtick after it on the line, as
    CommonMark refuses a backtick in a backtick fence's info string."""
    if not _FENCE.match(text):
        return False
    fence = _FENCE_RUN.match(text).group()
    return fence[0] == "~" or "`" not in text[len(fence):]


def _run_end(text: str, at: int) -> int:
    """Where the backtick run at <at> ends."""
    while at < len(text) and text[at] == "`":
        at += 1
    return at


def _span_close(text: str, at: int) -> Optional[int]:
    """Where the code span the backtick run at <at> opens closes: the start
    of the next run of the same length, None when the run is literal."""
    start = _run_end(text, at)
    width = start - at
    k = start
    while k < len(text):
        if text[k] != "`":
            k += 1
            continue
        end = _run_end(text, k)
        if end - k == width:
            return k
        k = end
    return None


def _block_spans(block: str) -> List[str]:
    """The code spans of one block, in the order they open. A bold span's
    `**`, which SPANS_AWK stepped over two characters at a time, is two
    stars stepped over one at a time here: neither hides a backslash or a
    backtick, so the code spans are the same."""
    spans = []
    i = 0
    while i < len(block):
        if block[i] == "\\":
            i += 2
            continue
        if block[i] != "`":
            i += 1
            continue
        start = _run_end(block, i)
        closer = _span_close(block, i)
        if closer is None:
            i = start
            continue
        span = block[start:closer].replace("\n", " ")
        if len(span) >= 2 and span[0] == " " and span[-1] == " " and span.strip(" "):
            span = span[1:-1]
        spans.append(span)
        i = closer + (start - i)
    return spans


def code_spans(text: str) -> List[str]:
    """Each code span in Markdown <text>, as CommonMark reads one: a run of
    N backticks opens a span only a run of exactly N closes, a run with no
    such closer is literal, a backslash-escaped backtick opens nothing, a
    line ending inside a span is a space, and one leading and one trailing
    space are dropped when both are there and the span is not all spaces. A
    span lies within one block - a paragraph, a list item or a heading (one
    to six #s, then a space, a tab or the line's end) - and a code block,
    fenced or indented, holds none. A run of three or more backticks
    followed later on its line by a backtick opens no fence: that line is
    paragraph text, and its spans are read. Indentation is measured from the content
    column of the list item holding the line, if any: a fence opens or
    closes within three columns of it, and a line four or more columns past
    it is an indented code block's when no paragraph is open for it to
    continue."""
    spans: List[str] = []
    block: List[str] = []
    fence = ""
    fence_col = 0
    cols: List[int] = []

    def flush() -> None:
        spans.extend(_block_spans("\n".join(block)))
        block.clear()

    def open_fence(line: str, at: int) -> None:
        nonlocal fence, fence_col
        fence = _FENCE_RUN.match(line).group()
        fence_col = at

    for line in lines_of(text):
        ind = _indent(line)
        rest = line.lstrip(" \t")
        if fence:
            if rest != "" and ind < fence_col:
                fence = ""
            else:
                if (ind - fence_col <= 3 and rest.startswith(fence)
                        and _FENCE_CLOSE.fullmatch(rest)):
                    fence = ""
                continue
        if rest == "":
            flush()
            continue
        opens = _opens_fence(rest) or _HEADING.match(rest) or _ITEM.match(rest)
        if not block or opens:
            while cols and ind < cols[-1]:
                cols.pop()
        base = cols[-1] if cols else 0
        if ind - base >= 4 and not block:
            continue
        if ind - base <= 3 and _opens_fence(rest):
            flush()
            open_fence(rest, base)
            continue
        if ind - base <= 3 and _HEADING.match(rest):
            flush()
            block.append(rest)
            flush()
            continue
        item = _ITEM.match(rest) if ind - base <= 3 else None
        if item:
            flush()
            length = item.end()
            marker = length - (1 if length > 1 and re.search("[ \t]", rest[length - 1:]) else 0)
            item_body = rest[marker:]
            gap = _indent(item_body)
            item_body = item_body.lstrip(" \t")
            cols.append(ind + marker + (1 if item_body == "" or gap > 4 else gap))
            if _opens_fence(item_body):
                open_fence(item_body, cols[-1])
                continue
            block.append(rest)
            continue
        block.append(rest)
    flush()
    return spans


# --- map locations ---------------------------------------------------------------------

_LOCATION_LEAD = re.compile("^%s*([-*]%s+)?`?" % (SPACE_CLASS, SPACE_CLASS))
_LOCATION = re.compile("[^%s`:]+:[0-9]+(-[0-9]+)?" % re.escape(SPACE))
_AWK_NUMBER = re.compile(r"[ \t\n]*[-+]?([0-9]+\.?[0-9]*|\.[0-9]+)([eE][-+]?[0-9]+)?[ \t\n]*")


class Location(NamedTuple):
    """A map line's location: its path, and its first and last line."""
    path: str
    start: int
    end: int


def locations(text: str) -> List[Location]:
    """One location per line of the map text <text> that opens with one,
    `<path>:<start>-<end>` or `<path>:<line>`, after any list marker or
    backtick; anything after the first location is ignored."""
    found = []
    for line in lines_of(text):
        located = _LOCATION.match(_LOCATION_LEAD.sub("", line, count=1))
        if not located:
            continue
        where, _, lines = located.group().rpartition(":")
        start, _, end = lines.partition("-")
        found.append(Location(where, int(start), int(end or start)))
    return found


def widths(text: str) -> str:
    """Each of the map text <text>'s entries' range widths, space-separated,
    or - when it has none."""
    return _listed([float(location.end - location.start + 1) for location in locations(text)])


def _same_path(one: str, other: str) -> bool:
    """awk's `==` on two fields: numerically when both look like numbers."""
    if _AWK_NUMBER.fullmatch(one) and _AWK_NUMBER.fullmatch(other):
        return float(one) == float(other)
    return one == other


def covered(baseline: List[Location], entries: List[Location]) -> int:
    """How many of <baseline>'s locations an entry of <entries> covers: one
    for the same path whose line range overlaps the location's."""
    return len({i for entry in entries for i, location in enumerate(baseline)
                if _same_path(entry.path, location.path)
                and entry.start <= location.end and location.start <= entry.end})


# --- measure ---------------------------------------------------------------------------


def _read_or_refuse(reader: Callable[[str], Optional[AnyStr]], path: str) -> AnyStr:
    """<reader>'s text or bytes of the file at <path>, which an existence
    check found: refused `could not read <path>` when it yields none, as for
    a file gone or unreadable since the check."""
    content = reader(path)
    if content is None:
        raise _Failed("could not read %s" % path)
    return content


def _no_trailing_slashes(path: str) -> str:
    """<path> without its trailing slashes; a lone / stays itself."""
    while path.endswith("/") and path != "/":
        path = path[:-1]
    return path


def _sort_number(field: str) -> Decimal:
    """The number `sort -n` reads at the start of <field>, 0 when none."""
    number = re.match(r"[ \t]*(-?)([0-9]*)(?:\.([0-9]*))?", field)
    whole, fraction = number.group(2), number.group(3) or ""
    if not whole and not fraction:
        return Decimal(0)
    return Decimal(number.group(1) + (whole or "0") + "." + (fraction or "0"))


def runs_of(directory: str) -> List[str]:
    """The names of <directory>'s run subdirectories, in numeric order of
    their run-<N> suffix (`sort -t- -k2,2n`), ties in the locale's order."""
    try:
        names = os.listdir(directory)
    except OSError:
        return []
    runs = [name for name in names if name.startswith("run-")
            and os.path.isdir(os.path.join(directory, name))]
    return sorted(runs, key=lambda name: (_sort_number(name.split("-")[1]),
                                          locale.strxfrm(name)))


def _check(directory: str) -> None:
    """Refuses a directory measure cannot read."""
    if not os.path.isdir(directory):
        raise _Failed("%s: no such directory" % directory)
    for name in ("lens", "revision", "model", "spec.md"):
        if not os.path.isfile(os.path.join(directory, name)):
            raise _Failed("%s/%s: missing" % (directory, name))
    for run_name in runs_of(directory):
        transcript = "%s/%s/transcript.jsonl" % (directory, run_name)
        if not os.path.isfile(transcript):
            raise _Failed("%s: missing" % transcript)


def _report(directory: str, out: IO[str]) -> None:
    """One directory's report, written to <out> as it goes: refused `could
    not read <path>` as it reaches a file its check or the report's own
    found but that does not read."""
    baseline = directory + "/map.md"
    has_baseline = os.path.isfile(baseline)
    out.write("## %s\n\n" % directory)
    out.write("Lens %s, revision %s, model %s\n\n" % (
        _read_or_refuse(read_text, directory + "/lens"),
        _read_or_refuse(read_text, directory + "/revision"),
        _read_or_refuse(read_text, directory + "/model")))
    columns = "| Run | Turns | Input | Calls per turn | Ranged Read lines | Grep chars " \
              "| Map entry widths |"
    baseline_at: List[Location] = []
    if has_baseline:
        baseline_at = locations(_read_or_refuse(read_raw, baseline))
        out.write("Baseline map: %d locations\n\n" % len(baseline_at))
        out.write(columns + " Coverage |\n|---|---|---|---|---|---|---|---|\n")
    else:
        out.write("Baseline map: none, so no coverage\n\n")
        out.write(columns + "\n|---|---|---|---|---|---|---|\n")
    total = str(len(baseline_at))
    names = [name for name in code_spans(_read_or_refuse(read_raw, directory + "/spec.md"))
             if name != ""]
    turns_all, input_all, cover_all, diagnoses = [], [], [], []
    for run_name in runs_of(directory):
        path = "%s/%s/transcript.jsonl" % (directory, run_name)
        try:
            transcript = transcript_of(_slurped(path))
            measures = measures_of(transcript)
        except JqUnreadable:
            raise _Failed("%s: not a transcript" % path) from None
        map_path = "%s/%s/map.md" % (directory, run_name)
        # A run with no map has no entries: widths -, covering none.
        map_text = _read_or_refuse(read_raw, map_path) if os.path.isfile(map_path) else ""
        row = "| %s | %s | %s | %s | %s | %s | %s |" % (
            run_name, jq_number(measures.turns), jq_number(measures.input), _listed(measures.calls),
            _listed(measures.reads), _listed(measures.greps),
            widths(map_text))
        if has_baseline:
            cover = covered(baseline_at, locations(map_text))
            row += " %d/%s |" % (cover, total)
            cover_all.append(float(cover))
        out.write(row + "\n")
        try:
            diagnoses.append(diagnosis_of(transcript, names, run_name))
        except JqUnreadable:
            raise _Failed("%s: not a transcript" % path) from None
        turns_all.append(measures.turns)
        input_all.append(measures.input)
    if not turns_all:
        return
    out.write("\nSummary over %d runs:\n\n" % len(turns_all))
    out.write("| Measure | Mean | Median | Min | Max |\n|---|---|---|---|---|\n")
    out.write(summary_row("Turns", turns_all))
    out.write(summary_row("Input", input_all))
    if has_baseline:
        out.write(summary_row("Coverage", cover_all, total))
    out.write("\n")
    out.write(diagnosis_report(diagnoses))


def measure(directories: Sequence[str], out: IO[str]) -> int:
    """The report on <directories>, written to <out>: every directory is
    checked before anything is written. The exit status: 0, or 1 having
    named the problem on stderr."""
    paths = [_no_trailing_slashes(directory) for directory in directories]
    try:
        for path in paths:
            _check(path)
        for n, path in enumerate(paths):
            if n:
                out.write("\n")
            _report(path, out)
    except _Failed as failed:
        _complain(failed)
        return 1
    return 0


def _complain(failed: _Failed) -> None:
    """A refusal's `lens-bench.py: <message>` line on stderr."""
    stderr_write("%s: %s\n" % (NAME, failed))


class _Stdout:
    """The process's stdout, written as stdout_write writes it."""

    @staticmethod
    def write(text: str) -> None:
        stdout_write(text)


# --- run -------------------------------------------------------------------------------


def _with_stops_recorded(step: Callable[[Wakeup], T],
                         wakeup: Callable[[], Wakeup] = Wakeup) -> T:
    """Runs <step> under stops_recorded, inside the Wakeup <wakeup> makes and
    handed to it, and returns its answer. An INT or TERM meanwhile never
    raises inside <step>, so a child it starts is always held: a stop no wait
    of <step>'s own read raises _Signalled in place of the answer, once
    <step> has returned. An exception out of <step> passes on unchanged."""
    with wakeup() as armed:
        with stops_recorded():
            answer = step(armed)
        # The previous handlers are back, so a stop from here on is theirs to
        # raise: this read finds only one recorded since the last wait.
        if armed.sleep(0):
            raise _Signalled()
        return answer


def _term_group(child: "subprocess.Popen[bytes]") -> None:
    """TERMs <child>'s process group, a group already gone included. Any
    other failure to TERM it is the refusal naming the group and the
    error."""
    try:
        os.killpg(child.pid, signal.SIGTERM)
    except ProcessLookupError:
        pass  # The group is already gone: there is nothing to TERM.
    except OSError as error:
        raise _Failed("cannot TERM claude's process group %d: %s"
                      % (child.pid, error.strerror)) from error


def _stop(child: "subprocess.Popen[bytes]", armed: Wakeup) -> None:
    """TERMs <child>'s process group and waits for the child through
    <armed>. Each further stop that wait reads makes it TERM the group and
    wait again. A refused TERM raises the refusal at once, the child not
    waited for: the wait could block forever on a group the TERM never
    reached."""
    stopping = True
    while stopping:
        _term_group(child)
        stops, _ = armed.wait(child)
        stopping = bool(stops)


def _claude_status(argv: List[str], cwd: str, stdout: IO[bytes], armed: Wakeup) -> int:
    """claude_runner's start, wait and stop, run under stops_recorded, so
    nothing raises between starting the child and holding it."""
    try:
        child = subprocess.Popen(argv, cwd=cwd, stdin=subprocess.DEVNULL, stdout=stdout,
                                 start_new_session=True)
    except OSError:
        return 127
    try:
        stops, returncode = armed.wait(child)
        if stops:
            raise _Signalled()
        return exit_status(returncode)
    except BaseException:
        _stop(child, armed)
        raise


def claude_runner(argv: List[str], cwd: str, stdout: IO[bytes], *,
                  wakeup: Callable[[], Wakeup] = Wakeup) -> int:
    """Runs <argv> in <cwd>, its stdout <stdout>, reading nothing, in a
    session of its own: its exit status, 127 when it cannot start. It
    starts, waits for and stops the child as one step of
    _with_stops_recorded, inside the Wakeup <wakeup> makes, so an INT or TERM
    at any moment of that is recorded, never raised, and the next wait reads
    it. A stop read ends in
    _Signalled, once the child's process group, what the child started
    included, is TERMed and the child waited for (_stop). Any other
    exception out of the wait passes on after the same. A refused TERM
    passes the refusal on in their place, the child not waited for. A stop
    recorded after the last wait, or during a start that failed, raises
    _Signalled too, with nothing left to TERM."""
    return _with_stops_recorded(lambda armed: _claude_status(argv, cwd, stdout, armed), wakeup)


def _on_signal(signum: int, frame: Any) -> None:
    """The run's INT and TERM handler."""
    raise _Signalled()


class _Plan(NamedTuple):
    """What run's checks settled: the lens and its fixture, the checkout,
    the revision's full SHA and the lens definition's path in it, the
    snapshot's SHA, the output directory, the number of runs and the
    model."""
    lens: str
    fixture: str
    repo: str
    sha: str
    definition: str
    snapshot: str
    out: str
    runs: int
    model: str


def _arguments(args: List[str]) -> Tuple[str, str, str, int, str]:
    """run's arguments: (lens, revision, output directory, runs, model)."""
    lens = rev = out = ""
    runs, model = str(DEFAULT_RUNS), DEFAULT_MODEL
    rest = list(args)
    while rest:
        arg = rest.pop(0)
        if arg in ("--definition", "--out", "-n", "--model"):
            if not rest:
                raise _Usage()
            value = rest.pop(0)
            if arg == "--definition":
                rev = value
            elif arg == "--out":
                out = value
            elif arg == "-n":
                runs = value
            else:
                model = value
        elif arg.startswith("-") or lens:
            raise _Usage()
        else:
            lens = arg
    if not (lens and rev and out and model):
        raise _Usage()
    if not plain_positive_number(runs):
        raise _Usage()
    return lens, rev, out, int(runs), model


def _planned(args: List[str], bench_dir: str) -> _Plan:
    """run's arguments and every check, in bash's order, before anything is
    created: the fixture's snapshot refused `could not read <path>` when it
    is found but does not read."""
    lens, rev, out, runs, model = _arguments(args)
    fixture = "%s/lens-bench/%s" % (bench_dir, lens)
    if "/" in lens or lens.startswith(".") or not os.path.isdir(fixture):
        raise _Failed("%s: unknown lens, no fixture directory %s" % (lens, fixture))
    for name in ("spec.md", "snapshot"):
        if not os.path.isfile("%s/%s" % (fixture, name)):
            raise _Failed("%s/%s: missing" % (fixture, name))
    read = Git().at(bench_dir).toplevel_read()
    if isinstance(read, GitFailure):
        if read.code == CANNOT_START:
            raise _Failed(cannot_start_refusal(read))
        stderr_write(read.stderr)
        raise _Failed("%s: not in a git repo" % bench_dir)
    git = Git(cwd=read)
    definition = "agents/orch-lens-%s.md" % lens
    sha = git.resolve_commit(rev)
    if sha is None:
        raise _Failed("%s: not a commit" % rev)
    if not git.path_exists_at(sha, definition):
        raise _Failed("%s: no %s at that revision" % (rev, definition))
    snapshot_ref = _read_or_refuse(read_text, fixture + "/snapshot")
    snapshot = git.resolve_commit(snapshot_ref)
    if snapshot is None:
        raise _Failed("%s/snapshot: %s is not a commit" % (fixture, snapshot_ref))
    if os.path.lexists(out):
        raise _Failed("%s: already exists" % out)
    if shutil.which("claude") is None:
        raise _Failed("claude: not on PATH")
    return _Plan(lens, fixture, read, sha, definition, snapshot, out, runs, model)


def frontmatter(lines: List[str], key: str) -> str:
    """The value of <key> in the frontmatter of a file of <lines>, one pair
    of surrounding quotes dropped; empty when it has none."""
    if not lines or lines[0] != "---":
        return ""
    for line in lines[1:]:
        if line == "---":
            return ""
        if line.startswith(key + ":"):
            value = trim(line[len(key) + 1:])
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
            return value
    return ""


def body(lines: List[str]) -> str:
    """A file of <lines> after its frontmatter, leading blank lines dropped,
    as a command substitution takes it."""
    kept: List[str] = []
    inside = False
    for n, line in enumerate(lines):
        if n == 0 and line == "---":
            inside = True
            continue
        if inside:
            inside = line != "---"
            continue
        if kept or line != "":
            kept.append(line)
    return "\n".join(kept).rstrip("\n")


def agents_json(definition: str, model: str) -> str:
    """The --agents JSON defining <definition>'s text as the agent lens-new
    on <model>, as `jq -n` prints it."""
    lines = lines_of(definition)
    tools = frontmatter(lines, "tools").removeprefix("[").removesuffix("]")
    agent = {"description": frontmatter(lines, "description"),
             "tools": [tool for tool in (_jq_trim(item) for item in tools.split(",")) if tool],
             "prompt": body(lines), "model": model}
    return _pretty({AGENT: agent})


def lens_transcript(session: str) -> Optional[str]:
    """The lens agent's transcript in <session>'s subagents directory, under
    ${CLAUDE_CONFIG_DIR:-$HOME/.claude}/projects: the one whose meta names
    agent type lens-new, or the only one there is; None when there is
    none. Refused `could not read <meta>` when a meta it finds does not
    read."""
    config = os.environ.get("CLAUDE_CONFIG_DIR") or os.environ.get("HOME", "") + "/.claude"
    pattern = "%s/*/%s/subagents/agent-*.jsonl" % (glob.escape(config + "/projects"),
                                                   glob.escape(session))
    found = None
    count = 0
    for path in sorted(glob.glob(pattern), key=locale.strxfrm):
        if not os.path.isfile(path):
            continue
        count += 1
        meta = path[:-len(".jsonl")] + ".meta.json"
        if os.path.isfile(meta):
            agent_type, _ = _raw_outputs(_read_or_refuse(read_bytes_opt, meta), "agentType")
            if agent_type == AGENT:
                return path
        found = path
    return found if count == 1 else None


class _Scratch:
    """What run's cleanup removes: the temporary directory holding the
    worktree of the checkout and the run directories, and the output run
    subdirectory being written."""

    def __init__(self, repo: str) -> None:
        self.repo = repo
        self.tmp: Optional[str] = None
        self.partial: Optional[str] = None

    def make_tmp(self) -> str:
        """Makes the temporary directory, keeps its path for clean and
        answers it. Run it under _with_stops_recorded: a stop raised between
        the making and the keeping would lose the path."""
        self.tmp = tempfile.mkdtemp(prefix="lens-bench.", dir=os.environ.get("TMPDIR") or "/tmp")
        return self.tmp

    def clean(self) -> None:
        """Force-removes the worktree, deletes the temporary directory and
        prunes the worktree list, each step's failure ignored, and removes
        the run subdirectory being written."""
        if self.tmp is not None:
            git = Git().at(self.repo)
            git.worktree_force_remove(self.tmp + "/repo")
            rm_rf(self.tmp)
            git.worktree_prune()
        if self.partial is not None:
            rm_rf(self.partial)


def _collect(plan: _Plan, scratch: _Scratch, runner: Runner) -> None:
    """Checks the snapshot out in a temporary worktree and collects the runs
    into the output directory. Making the temporary directory and each git is
    a step of its own under _with_stops_recorded, never ended on a stop: one
    that lands while it runs raises _Signalled once it has ended, whatever it
    answered, before the next step."""
    worktree = _with_stops_recorded(lambda _: scratch.make_tmp()) + "/repo"
    git = Git().at(plan.repo)
    added = _with_stops_recorded(lambda _: git.worktree_add_detached(worktree, plan.snapshot))
    if git_failed(added):
        raise _Failed("%s: cannot check out the snapshot in a worktree" % plan.snapshot)
    shown = _with_stops_recorded(lambda _: git.show("%s:%s" % (plan.sha, plan.definition)))
    if isinstance(shown, GitFailure):
        stderr_write(shown.stderr)
        raise _Exited(shown.code)
    agents = agents_json(shown.decode("utf-8", "replace"), plan.model)

    os.makedirs(plan.out, exist_ok=True)
    for name, value in (("lens", plan.lens), ("revision", plan.sha), ("model", plan.model)):
        file_write("%s/%s" % (plan.out, name), value + "\n")
    shutil.copyfile(plan.fixture + "/spec.md", plan.out + "/spec.md")
    if os.path.isfile(plan.fixture + "/map.md"):
        shutil.copyfile(plan.fixture + "/map.md", plan.out + "/map.md")

    for i in range(1, plan.runs + 1):
        run_dir = "%s/run-%d" % (scratch.tmp, i)
        os.mkdir(run_dir)
        shutil.copyfile(plan.fixture + "/spec.md", run_dir + "/spec.md")
        file_write(run_dir + "/comments.md", "")
        lens_map = "%s/map-%s.md" % (run_dir, plan.lens)
        prompt = "\n".join([PROMPT_HEAD, run_dir + "/spec.md", run_dir + "/comments.md", worktree,
                            lens_map, run_dir + "/settled.md",
                            "%s/lens-%s.md" % (run_dir, plan.lens)])
        stderr_write("run-%d of %d...\n" % (i, plan.runs))
        scratch.partial = "%s/run-%d" % (plan.out, i)
        argv = ["claude", "-p", prompt, "--model", plan.model, "--agents", agents,
                "--permission-mode", "acceptEdits", "--add-dir", run_dir,
                "--output-format", "json"]
        with open(run_dir + "/reply.json", "wb") as reply:
            status = runner(argv, worktree, reply)
        if status != 0:
            raise _Failed("run-%d: claude -p failed" % i)
        session, parsed = _raw_outputs(read_bytes(run_dir + "/reply.json"), "session_id")
        if not parsed or not session:
            raise _Failed("run-%d: claude -p printed no session id" % i)
        transcript = lens_transcript(session)
        if transcript is None:
            raise _Failed("run-%d: no lens transcript for session %s" % (i, session))
        os.mkdir(scratch.partial)
        shutil.copyfile(transcript, scratch.partial + "/transcript.jsonl")
        if os.path.isfile(lens_map):
            shutil.copyfile(lens_map, scratch.partial + "/map.md")
        scratch.partial = None
    stderr_write("%s: %d runs\n" % (plan.out, plan.runs))


def _stops_installed(undo: contextlib.ExitStack) -> None:
    """Installs _on_signal for INT and TERM, each previous handler's restore
    on <undo> the moment it is replaced."""
    for sig in STOP_SIGNALS:
        undo.callback(signal.signal, sig, signal.signal(sig, _on_signal))


def _stops_ignored_on_leaving(undo: contextlib.ExitStack) -> None:
    """Registers on <undo>, for INT and TERM each, its own swap to "ignore":
    one callback per stop, so a close retried after one raised repeats none
    and skips none."""
    for sig in STOP_SIGNALS:
        undo.callback(signal.signal, sig, signal.SIG_IGN)


def _collect_then_clean(plan: _Plan, runner: Runner) -> None:
    """Collects the runs (_collect) inside a held_steps whose undo swaps INT
    and TERM to "ignore", then cleans the scratch up, both stops ignored by
    then: the cleanup starts git, so it runs unheld, and no stop can raise
    in it."""
    scratch = _Scratch(plan.repo)
    try:
        with held_steps(_stops_ignored_on_leaving):
            _collect(plan, scratch, runner)
    finally:
        scratch.clean()


def run(args: List[str], bench_dir: str, runner: Runner = claude_runner) -> int:
    """`run` on <args>, the fixtures under <bench_dir>/lens-bench/, the
    checkout the one <bench_dir> is in, each `claude -p` started through
    <runner>: the exit status. From the worktree's checkout on, an INT or
    TERM ends in _Signalled, which exits 130: its handler raises it, but
    while the temporary directory is made, or a git of the runs collection or
    claude_runner's claude runs, the stop is recorded, and raised once that
    step has ended. It is built on held_steps: an outer one installs the INT
    and TERM handlers, each previous handler's restore kept the moment it is
    replaced, and an inner one around the
    runs collection swaps each stop to "ignore" as its own undo, held and
    retried until it has run; the scratch cleanup runs after the inner one
    is left, with both stops ignored. A stop landing in the install exits
    130 with both previous handlers back; one landing as the leave begins
    exits 130 with the scratch cleaned up and both back; one in the swap or
    the cleanup is ignored; and one in the restore reaches the restored
    handler once both are back. The windows held_steps names remain: the
    frames before leaving reaches held_steps, where a stop's raise skips
    the swap or the restore, and the Python 3.9-only one. Whatever ends it
    otherwise, the scratch is cleaned up and the previous handlers are
    back."""
    try:
        plan = _planned(args, bench_dir)
    except _Failed as failed:
        _complain(failed)
        return 1
    try:
        with held_steps(_stops_installed):
            _collect_then_clean(plan, runner)
        return 0
    except _Failed as failed:
        _complain(failed)
        return 1
    except _Exited as exited:
        return exited.args[0]
    except OSError as error:
        _complain(_Failed("%s: %s" % (error.filename, error.strerror)))
        return 1
    except _Signalled:
        return 130


def main(argv: Sequence[str], bench_dir: str, runner: Runner = claude_runner) -> int:
    """The lens bench on <argv>, the arguments after the program name, its
    fixtures under <bench_dir>/lens-bench/: the exit status."""
    args = list(argv)
    try:
        if args[:1] == ["run"]:
            return run(args[1:], bench_dir, runner)
        if args[:1] == ["measure"] and len(args) > 1 and not any(
                arg.startswith("-") for arg in args[1:]):
            return measure(args[1:], _Stdout())
        raise _Usage()
    except _Usage:
        stderr_write(USAGE)
        return 2
    except _Signalled:
        return 130
