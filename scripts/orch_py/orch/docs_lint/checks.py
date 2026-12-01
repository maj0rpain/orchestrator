"""The shapes the docs linter's registry is written in: the run's title, a
section header, a check (its label, its rule and the arguments it is called
with), a check its run chooses from the environment, and the run a chosen
check is chosen for."""
from __future__ import annotations

from typing import Callable, List, Mapping, NamedTuple, Tuple


class Run(NamedTuple):
    """What a run hands a chosen check: the plugin root it lints, the
    environment it reads its switches from, and <scratch>, its scratch
    directory, inside the temp root it removes on exit."""

    root: str
    env: Mapping[str, str]
    scratch: str


class Title(NamedTuple):
    """The run's title: <text> alone on the first line, no blank line before
    it; the --base-rules run prints none."""

    text: str


class Header(NamedTuple):
    """A section header: a blank line, then <text>."""

    text: str


class Check(NamedTuple):
    """One check: `ok <label>` when <rule>(root, *<args>) returns no finding
    line, else one FAIL <label> per line. A <base> check is the run
    --base-rules makes."""

    label: str
    rule: Callable[..., List[str]]
    args: Tuple = ()
    base: bool = False


class Chosen(NamedTuple):
    """A check chosen when the run reaches it: <choose>(run) gives its label,
    rule and arguments, as a skip that hangs on a switch needs."""

    choose: Callable[[Run], Check]
    base: bool = False


def nothing(root: str) -> List[str]:
    """The rule of a skip: no finding, whatever the root."""
    return []
