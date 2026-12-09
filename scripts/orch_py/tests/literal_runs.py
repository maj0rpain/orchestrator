"""The branch literal-run helper, for tests only: what a compiled pattern's
branches force every match to contain, read with Python's own regex parser.

For each combination of a pattern's branches, literal_runs gives that
combination's mandatory literal runs: the maximal runs of literal characters
every string the combination matches holds contiguously. Groups are
transparent, and an alternation inside one multiplies the combinations. A
character class, a negated literal, any-character, an anchor, a boundary or a
repeat whose minimum is 0 ends a run and contributes nothing; a repeat whose
minimum is 1 or more ends the run around it and contributes its body's runs.
Every string the pattern matches is matched by one combination - its first
pass through each repeat picks it - so a needle in one of every combination's
runs is in every match.

The combinations are those of the pattern as the parser rewrites it, not as
written: it factors a prefix every alternative shares out of the alternation,
and turns an alternation of single characters into a class. So `ab|ac` is one
combination, with the one run `a`, and `x|y` one with none. The runs stay
mandatory, so a guard stays sound, but it can report a combination uncovered
whose written alternatives each hold a needle.

Any other construct (a lookaround, a backreference, a conditional) or an
IGNORECASE flag raises ValueError naming it, so a guard reading a pattern it
cannot judge fails loudly rather than passing quietly. The parser is a private
module of the standard library: a Python that drops it fails the import, as
loudly."""
from __future__ import annotations

import re
from typing import List, Pattern, Sequence, Tuple

try:
    from re import _constants as constants, _parser as parser
except ImportError:  # Python 3.9 and 3.10 keep the parser under its old name.
    import sre_constants as constants
    import sre_parse as parser

# A combination being read: the runs it has ended, and the run still open.
State = Tuple[Tuple[str, ...], str]

# Each construct that matches some characters but forces none of them.
_RUN_BREAKS = (constants.IN, constants.NOT_LITERAL, constants.ANY, constants.AT)
_REPEATS = tuple(getattr(constants, name)
                 for name in ("MAX_REPEAT", "MIN_REPEAT", "POSSESSIVE_REPEAT")
                 if hasattr(constants, name))


def literal_runs(pattern: Pattern[str]) -> List[Tuple[str, ...]]:
    """Each branch combination of <pattern>, in the parser's order, as the
    tuple of its mandatory literal runs."""
    if pattern.flags & re.IGNORECASE:
        raise ValueError("literal_runs cannot read an IGNORECASE pattern: %r"
                         % pattern.pattern)
    return [ended(state)[0] for state in _read(parser.parse(pattern.pattern, pattern.flags),
                                                [((), "")])]


def uncovered(pattern: Pattern[str], needles: Sequence[str]) -> List[Tuple[str, ...]]:
    """The runs of each branch combination of <pattern> none of which holds
    one of <needles>: a needle pre-filter would skip what they match."""
    return [runs for runs in literal_runs(pattern)
            if not any(needle in run for run in runs for needle in needles)]


def ended(state: State) -> State:
    """<state> with its open run, if any, ended."""
    runs, run = state
    return (runs + (run,), "") if run else state


def _read(items, states: List[State]) -> List[State]:
    """<states>, each carried through the parsed <items> in turn."""
    for op, av in items:
        states = _step(op, av, states)
    return states


def _step(op, av, states: List[State]) -> List[State]:
    """<states> carried through one parsed item, <op> with argument <av>."""
    if op is constants.LITERAL:
        return [(runs, run + chr(av)) for runs, run in states]
    if op in _RUN_BREAKS:
        return [ended(state) for state in states]
    if op is constants.SUBPATTERN:
        _, add_flags, _, body = av
        if add_flags & re.IGNORECASE:
            raise ValueError("literal_runs cannot read an IGNORECASE group")
        return _read(body, states)
    if op is constants.BRANCH:
        return [after for branch in av[1] for after in _read(branch, states)]
    if op in _REPEATS:
        low, _, body = av
        states = [ended(state) for state in states]
        if low == 0:
            return states
        return [ended(after) for after in _read(body, states)]
    raise ValueError("literal_runs cannot read the construct %s" % op)
