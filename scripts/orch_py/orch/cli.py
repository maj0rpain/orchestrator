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
ends the run silently, whichever noun it is (an alias as the noun it runs),
as SIGPIPE ended bash's printf and cat: with no Python traceback or flush
warning.

The binding rule: a run's location is decided once, here. run_context, the one
maker of a RunContext, defaults the real git adapter and the process's
environment for a dispatched run and binds the adapter at the checkout root,
so every git read made through the context runs at that root wherever the
process runs. A root the run resolved itself is bound with its top level known
(at_top), so no top-level operation of the run looks it up again, the
working-tree state's own read (orch.git's tree_state) aside; an explicit read
of a checkout's top level (orch.git's toplevel and toplevel_read), the run's
own root included, still runs git; a handed-in root, which need not be a top
level, is bound with at. The entry shape: every noun's entry is
entry(argv, context), the arguments after the noun and the run's RunContext,
followed by any keywords of its own that are not location - slug and help take
the context and ignore it.
"""
from __future__ import annotations

import importlib
import os
import sys
from collections import namedtuple

from orch.common import die
from orch.git import Git
from orch.root import checkout_root

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Callable, Dict, List, Mapping, Optional


# A collections.namedtuple rather than typing.NamedTuple, so a run imports no
# typing (TYPE_CHECKING above).
class Noun(namedtuple("Noun", ["module", "entry"], defaults=["run"])):
    """One noun's row: the module holding its entry function <entry> (a str,
    "run" by default)."""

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
    environment, dying as orch.root's checkout_root does outside one, and the
    adapter is bound with that root known as its top level. A handed-in
    <root> need not be a top level, so its adapter looks its own up."""
    git = Git() if git is None else git
    env = os.environ if env is None else env
    if root is not None:
        return RunContext(root, git.at(root), env)
    resolved = checkout_root(git, env)
    return RunContext(resolved, git.at_top(resolved), env)


# The nouns, each by its row: main hands its entry the arguments after the
# noun and the run's context.
NOUNS: Dict[str, Noun] = {
    "issue": Noun("orch.issue"),
    "finding-triage": Noun("orch.finding_triage"),
    "verification": Noun("orch.verification"),
    "audit": Noun("orch.audit"),
    "review-pass": Noun("orch.review_pass"),
    "spec-review": Noun("orch.spec_review"),
    "spec": Noun("orch.spec"),
    "breakdown": Noun("orch.breakdown"),
    "glossary": Noun("orch.glossary"),
    "parallel": Noun("orch.parallel"),
    "route": Noun("orch.route"),
    "agent": Noun("orch.agent"),
    "slug": Noun("orch.slug"),
    "status": Noun("orch.status"),
    "archive": Noun("orch.archive"),
    "init": Noun("orch.init"),
    "phase": Noun("orch.phase"),
    "handoff": Noun("orch.handoff"),
    "redo": Noun("orch.redo"),
    "ticket": Noun("orch.ticket"),
    "ticket-worktree": Noun("orch.ticket_worktree"),
    "pr": Noun("orch.pr"),
    "review": Noun("orch.review"),
    "doctor": Noun("orch.doctor"),
    "help": Noun("orch.help"),
    "autopilot": Noun("orch.autopilot"),
    "side-checkout": Noun("orch.side_checkout"),
    "branch": Noun("orch.branch"),
    "repo": Noun("orch.repo"),
    # default-branch's entry lives in the base module, beside base's own.
    "default-branch": Noun("orch.base", entry="run_default_branch"),
    "base": Noun("orch.base"),
    "state": Noun("orch.state"),
}

# The other spellings main runs as a noun - help's option spellings and
# doctor's alias health: orch.sh hands them on as given.
ALIASES: Dict[str, str] = {"-h": "help", "--help": "help", "health": "doctor"}


def _entry(row: Noun) -> Callable[[List[str], RunContext], int]:
    """<row>'s entry, taking the arguments and the run's context. Its module
    is imported on call, so a run loads only the noun it runs."""
    return getattr(importlib.import_module(row.module), row.entry)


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
    return _sigpipe_as_bash(_entry(row), argv[1:], context)

