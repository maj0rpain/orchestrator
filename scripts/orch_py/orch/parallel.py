"""orch.sh's parallel noun (ADR-0067): the clone's parallel cap, how many
ticket subagents one frontier runs at once, 1 meaning sequential. Read here
alone, so the default lives in one place and the skills never call git config;
it is set with git config orchestrator.parallel.

run(argv, root) takes the arguments after `parallel`, as orch.sh hands them on,
and returns the exit code; every error dies through orch.common.die, exit 1. The
verb keeps the bash noun's usage line, stdout, exit codes and `orch:` messages,
but for one difference: git config's value is read through the git adapter's
config_value, which trims it, so a padded value such as " 5" is accepted and
printed trimmed where bash refused it. A git config git cannot read dies with
`cannot read git config` (config_value_or_die), never read as unset.
"""
from __future__ import annotations

from typing import List

from orch.common import die, is_positive_int
from orch.git import Git
from orch.git_helpers import config_value_or_die

# The verbs.
OPS = "show"

# The parallel cap's git config key, its one spelling: the autopilot
# container's entrypoint writes it from ORCH_PARALLEL.
PARALLEL_KEY = "orchestrator.parallel"
# The cap when orchestrator.parallel is unset.
PARALLEL_DEFAULT = 3


def show(argv: List[str], git) -> int:
    """`parallel show`: orchestrator.parallel in base 10, leading zeros
    dropped, or PARALLEL_DEFAULT when it is unset; a value that is not a whole
    number of 1 or more dies, as bash's is_positive_int ruled, and so does a
    git config git cannot read."""
    if argv:
        die("usage: orch.sh parallel show")
    value = config_value_or_die(git, PARALLEL_KEY) or str(PARALLEL_DEFAULT)
    if not is_positive_int(value):
        die("%s is %s - it must be a positive integer (git config %s <n>)"
            % (PARALLEL_KEY, value, PARALLEL_KEY))
    print(int(value))
    return 0


def run(argv: List[str], root: str, git=None) -> int:
    """`orch.sh parallel <op> ...`: the real git adapter unless a test hands in
    another. <root> is the checkout root cli.main resolved, unused here."""
    git = Git() if git is None else git
    op = argv[0] if argv else ""
    if op not in OPS.split("|"):
        die("unknown parallel op: %s (want %s)" % (op or "<none>", OPS))
    return show(argv[1:], git)
