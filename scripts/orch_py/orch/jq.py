"""The jq emulation the ports of jq filters read JSON with: a JSON value as
jq's tostring and string interpolation write it (jq_tostring), jq's `.<key>`
(jq_field) and the JqUnreadable it raises, jq's `//` (jq_alternative) and the
White_Space characters jq's regexes read \\s as (JQ_WHITESPACE).

The hooks' core imports this module on every hook call, so it imports no `re`
and defers `json` to the one function that needs it.
"""
from __future__ import annotations

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Any


def jq_tostring(value: Any) -> str:
    """<value> as jq's tostring and string interpolation write it: a string
    as itself, anything else - true and false as words, a number, null, an
    array or object - as its compact JSON text, non-ASCII kept but DEL
    escaped, as jq escapes it."""
    if isinstance(value, str):
        return value
    import json

    # Python's encoder leaves DEL as it is; a DEL can only stand inside a
    # string.
    text = json.dumps(value, separators=(",", ":"), ensure_ascii=False)
    return text.replace("\x7f", "\\u007f")


class JqUnreadable(Exception):
    """A jq step met a value it cannot read."""


def jq_field(value: Any, key: str) -> Any:
    """jq's `.<key>`: None on None, the field on a dict (None where it is
    absent); JqUnreadable on anything else."""
    if value is None:
        return None
    if not isinstance(value, dict):
        raise JqUnreadable(key)
    return value.get(key)


def jq_alternative(value: Any, default: Any) -> Any:
    """<value>, or <default> when it is None or False: jq's
    `<value> // <default>`."""
    return default if value is None or value is False else value


# What jq's regexes (Oniguruma's) read \s as, Unicode's White_Space
# characters: a regex character class's body, to write inside [...].
JQ_WHITESPACE = "\t\n\v\f\r \x85\xa0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000"
