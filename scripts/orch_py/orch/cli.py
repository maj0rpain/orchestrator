"""The nouns' dispatch, run by the entry point (orch/__main__.py)
once its interpreter check has passed.

main(argv) takes `<noun> <verb> ...` as orch.sh hands them on. It resolves
the checkout root first, through orch.root, so every noun dies outside a git
repository before it runs - help, slug and an unknown noun included. No noun
runs help, as a bare orch.sh always has. A noun not in NOUNS dies
"unknown command: <noun> (run 'orch.sh help')"; `-h` and `--help`, help's
option spellings, run help, and `health` runs doctor, through ALIASES rather
than NOUNS.

When stdout's pipe is closed before a noun's output is all written, main
ends the run silently if the noun's NOUNS row says sigpipe=True (an alias by
the row of the noun it runs), as SIGPIPE ended bash's printf and cat: with no
Python traceback or flush warning. A noun whose row says sigpipe=False keeps
its flush failure on a closed pipe.
"""
from __future__ import annotations

import importlib
import os
import sys
from collections import namedtuple

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Callable, Dict, List, Mapping, Optional

from orch.common import die
from orch.git import Git
from orch.root import checkout_root


# A collections.namedtuple rather than typing.NamedTuple, so a run imports no
# typing (TYPE_CHECKING above).
class Noun(namedtuple("Noun", ["module", "sigpipe", "entry", "takes_root"], defaults=["run", True])):
    """One noun's row: the module holding its entry function <entry> (a str,
    "run" by default), whether a closed stdout pipe ends its run silently
    (<sigpipe>, a bool stated on every row), and whether <entry> is handed the
    checkout root after the arguments (<takes_root>, True by default)."""

    __slots__ = ()


# The nouns, each by its row: main hands its entry the arguments after the
# noun, and the checkout root it resolved when the row takes it. A new noun
# takes sigpipe=True, the silent death of every noun converted since init;
# the nouns converted before init keep sigpipe=False, their flush failure on
# a closed pipe, as they always ended.
NOUNS: Dict[str, Noun] = {
    "issue": Noun("orch.issue", sigpipe=False),
    "finding-triage": Noun("orch.finding_triage", sigpipe=False),
    "verification": Noun("orch.verification", sigpipe=False),
    "audit": Noun("orch.audit", sigpipe=False),
    "review-pass": Noun("orch.review_pass", sigpipe=False),
    "spec-review": Noun("orch.spec_review", sigpipe=False),
    "spec": Noun("orch.spec", sigpipe=False),
    "breakdown": Noun("orch.breakdown", sigpipe=False),
    "glossary": Noun("orch.glossary", sigpipe=False),
    "parallel": Noun("orch.parallel", sigpipe=False),
    "route": Noun("orch.route", sigpipe=False),
    "agent": Noun("orch.agent", sigpipe=False),
    "slug": Noun("orch.slug", sigpipe=True, takes_root=False),
    "status": Noun("orch.status", sigpipe=True),
    "archive": Noun("orch.archive", sigpipe=True),
    "init": Noun("orch.init", sigpipe=True),
    "phase": Noun("orch.phase", sigpipe=True),
    "handoff": Noun("orch.handoff", sigpipe=True),
    "redo": Noun("orch.redo", sigpipe=True),
    "ticket": Noun("orch.ticket", sigpipe=True),
    "ticket-worktree": Noun("orch.ticket_worktree", sigpipe=True),
    "pr": Noun("orch.pr", sigpipe=True),
    "review": Noun("orch.review", sigpipe=True),
    "doctor": Noun("orch.doctor", sigpipe=True),
    "help": Noun("orch.help", sigpipe=True, takes_root=False),
    "autopilot": Noun("orch.autopilot", sigpipe=True),
    "side-checkout": Noun("orch.side_checkout", sigpipe=True),
    "branch": Noun("orch.branch", sigpipe=True),
    "repo": Noun("orch.repo", sigpipe=True),
    # default-branch's entry lives in the base module, beside base's own.
    "default-branch": Noun("orch.base", sigpipe=True, entry="run_default_branch"),
    "base": Noun("orch.base", sigpipe=True),
    "state": Noun("orch.state", sigpipe=True),
}

# The other spellings main runs as a noun - help's option spellings and
# doctor's alias health: orch.sh hands them on as given.
ALIASES: Dict[str, str] = {"-h": "help", "--help": "help", "health": "doctor"}


def _entry(row: Noun) -> Callable[[List[str], str], int]:
    """<row>'s entry, taking the arguments and the checkout root. Its module
    is imported on call, so a run loads only the noun it runs."""
    entry = getattr(importlib.import_module(row.module), row.entry)
    if row.takes_root:
        return entry
    return lambda argv, root: entry(argv)


def _sigpipe_as_bash(run: Callable[[List[str], str], int], argv: List[str], root: str) -> int:
    """run(<argv>, <root>) and its exit code, stdout flushed before it
    returns. Python ignores SIGPIPE, so a write into a pipe whose reader is
    gone raises BrokenPipeError where bash died of the signal: die of it too,
    so the shell sees bash's status and nothing is printed."""
    try:
        code = run(argv, root)
        sys.stdout.flush()
        return code
    except BrokenPipeError:
        import signal

        signal.signal(signal.SIGPIPE, signal.SIG_DFL)
        os.kill(os.getpid(), signal.SIGPIPE)
        raise


def main(argv: List[str], git=None, env: Optional[Mapping[str, str]] = None) -> int:
    """Runs the noun <argv> names, help when it names none or its first
    argument is empty (bash's ${1:-help}), once the checkout root resolves
    through the git adapter <git> (a real one when None) and the environment
    <env> (os.environ when None): outside a checkout every noun dies first,
    help and an unknown noun included, as the bash orch.sh made it. The noun
    is handed the arguments after it, and that root when its row takes it."""
    root = checkout_root(Git() if git is None else git, os.environ if env is None else env)
    noun = (argv[0] if argv else "") or "help"
    name = ALIASES.get(noun, noun)
    row = NOUNS.get(name)
    if row is None:
        die("unknown command: %s (run 'orch.sh help')" % noun)
    run = _entry(row)
    if row.sigpipe:
        return _sigpipe_as_bash(run, argv[1:], root)
    return run(argv[1:], root)

