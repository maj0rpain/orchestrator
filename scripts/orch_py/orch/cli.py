"""The nouns' dispatch, run by the entry point (orch/__main__.py)
once its interpreter check has passed.

main(argv) takes `<noun> <verb> ...` as orch.sh hands them on. It makes the
run's context first, resolving the checkout root through orch.root, so every
noun dies outside a git repository before it runs - help, slug and an unknown
noun included. No noun runs help, as a bare orch.sh always has. A noun not
in NOUNS dies "unknown command: <noun> (run 'orch.sh help')"; `-h` and
`--help`, help's option spellings, run help, and `health` runs doctor, through
ALIASES rather than NOUNS.

When stdout's pipe is closed before a noun's output is all written, main
ends the run silently if the noun's NOUNS row says sigpipe=True (an alias by
the row of the noun it runs), as SIGPIPE ended bash's printf and cat: with no
Python traceback or flush warning. A noun whose row says sigpipe=False keeps
its flush failure on a closed pipe.

The binding rule: a run's location is decided once, here. run_context, the one
maker of a RunContext, defaults the real git adapter and the process's
environment for a dispatched run and binds the adapter at the checkout root,
so every git read made through the context runs at that root wherever the
process runs. The entry shape: every noun's entry is entry(argv, context),
the arguments after the noun and the run's RunContext, followed by any
keywords of its own that are not location. A row whose noun has not yet moved
onto that shape says takes_context=False and is handed context.root in the
context's place, a field allowed only while nouns move.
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
class Noun(namedtuple("Noun", ["module", "sigpipe", "entry", "takes_context"],
                      defaults=["run", False])):
    """One noun's row: the module holding its entry function <entry> (a str,
    "run" by default), whether a closed stdout pipe ends its run silently
    (<sigpipe>, a bool stated on every row), and whether <entry> is handed the
    run's context after the arguments (<takes_context>, the transitional
    field: False hands it the context's root)."""

    __slots__ = ()


class RunContext(namedtuple("RunContext", ["root", "git", "env"])):
    """One run's location: the checkout root <root>, the git adapter <git>
    bound at it, and the environment <env>. Made only by run_context."""

    __slots__ = ()


def run_context(git=None, env: Optional[Mapping[str, str]] = None,
                root: Optional[str] = None) -> RunContext:
    """The run's context: the git adapter <git> (a real one when None) bound
    at <root>, and the environment <env> (os.environ when None). With no
    <root>, it is the checkout root resolved through that adapter and
    environment, dying as orch.root's checkout_root does outside one."""
    git = Git() if git is None else git
    env = os.environ if env is None else env
    root = checkout_root(git, env) if root is None else root
    return RunContext(root, git.at(root), env)


# The nouns, each by its row: main hands its entry the arguments after the
# noun, and the run's context, or its root while the row's noun has not
# moved. A new noun takes sigpipe=True, the silent death of every noun
# converted since init; the nouns converted before init keep sigpipe=False,
# their flush failure on a closed pipe, as they always ended.
NOUNS: Dict[str, Noun] = {
    "issue": Noun("orch.issue", sigpipe=False, takes_context=True),
    "finding-triage": Noun("orch.finding_triage", sigpipe=False, takes_context=True),
    "verification": Noun("orch.verification", sigpipe=False, takes_context=True),
    "audit": Noun("orch.audit", sigpipe=False, takes_context=True),
    "review-pass": Noun("orch.review_pass", sigpipe=False, takes_context=True),
    "spec-review": Noun("orch.spec_review", sigpipe=False, takes_context=True),
    "spec": Noun("orch.spec", sigpipe=False, takes_context=True),
    "breakdown": Noun("orch.breakdown", sigpipe=False, takes_context=True),
    "glossary": Noun("orch.glossary", sigpipe=False, takes_context=True),
    "parallel": Noun("orch.parallel", sigpipe=False, takes_context=True),
    "route": Noun("orch.route", sigpipe=False, takes_context=True),
    "agent": Noun("orch.agent", sigpipe=False, takes_context=True),
    "slug": Noun("orch.slug", sigpipe=True, takes_context=True),
    "status": Noun("orch.status", sigpipe=True, takes_context=True),
    "archive": Noun("orch.archive", sigpipe=True, takes_context=True),
    "init": Noun("orch.init", sigpipe=True, takes_context=True),
    "phase": Noun("orch.phase", sigpipe=True, takes_context=True),
    "handoff": Noun("orch.handoff", sigpipe=True, takes_context=True),
    "redo": Noun("orch.redo", sigpipe=True, takes_context=True),
    "ticket": Noun("orch.ticket", sigpipe=True, takes_context=True),
    "ticket-worktree": Noun("orch.ticket_worktree", sigpipe=True, takes_context=True),
    "pr": Noun("orch.pr", sigpipe=True, takes_context=True),
    "review": Noun("orch.review", sigpipe=True, takes_context=True),
    "doctor": Noun("orch.doctor", sigpipe=True, takes_context=True),
    "help": Noun("orch.help", sigpipe=True, takes_context=True),
    "autopilot": Noun("orch.autopilot", sigpipe=True, takes_context=True),
    "side-checkout": Noun("orch.side_checkout", sigpipe=True, takes_context=True),
    "branch": Noun("orch.branch", sigpipe=True, takes_context=True),
    "repo": Noun("orch.repo", sigpipe=True, takes_context=True),
    # default-branch's entry lives in the base module, beside base's own.
    "default-branch": Noun("orch.base", sigpipe=True, entry="run_default_branch",
                           takes_context=True),
    "base": Noun("orch.base", sigpipe=True, takes_context=True),
    "state": Noun("orch.state", sigpipe=True, takes_context=True),
}

# The other spellings main runs as a noun - help's option spellings and
# doctor's alias health: orch.sh hands them on as given.
ALIASES: Dict[str, str] = {"-h": "help", "--help": "help", "health": "doctor"}


def _entry(row: Noun) -> Callable[[List[str], RunContext], int]:
    """<row>'s entry, taking the arguments and the run's context. Its module
    is imported on call, so a run loads only the noun it runs."""
    entry = getattr(importlib.import_module(row.module), row.entry)
    if row.takes_context:
        return entry
    return lambda argv, context: entry(argv, context.root)


def _sigpipe_as_bash(run: Callable[[List[str], RunContext], int], argv: List[str],
                     context: RunContext) -> int:
    """run(<argv>, <context>) and its exit code, stdout flushed before it
    returns. Python ignores SIGPIPE, so a write into a pipe whose reader is
    gone raises BrokenPipeError where bash died of the signal: die of it too,
    so the shell sees bash's status and nothing is printed."""
    try:
        code = run(argv, context)
        sys.stdout.flush()
        return code
    except BrokenPipeError:
        import signal

        signal.signal(signal.SIGPIPE, signal.SIG_DFL)
        os.kill(os.getpid(), signal.SIGPIPE)
        raise


def main(argv: List[str], git=None, env: Optional[Mapping[str, str]] = None) -> int:
    """Runs the noun <argv> names, help when it names none or its first
    argument is empty (bash's ${1:-help}), once run_context has made the
    run's context from the git adapter <git> and the environment <env>, None
    for either handed on as given: outside a checkout every noun dies first,
    help and an unknown noun included, as the bash orch.sh made it. The noun
    is handed the arguments after it and that context."""
    context = run_context(git, env)
    noun = (argv[0] if argv else "") or "help"
    name = ALIASES.get(noun, noun)
    row = NOUNS.get(name)
    if row is None:
        die("unknown command: %s (run 'orch.sh help')" % noun)
    run = _entry(row)
    if row.sigpipe:
        return _sigpipe_as_bash(run, argv[1:], context)
    return run(argv[1:], context)

