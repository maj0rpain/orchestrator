"""orch.sh's parallel noun (ADR-0067): the clone's parallel cap, how many
ticket subagents one frontier runs at once, 1 meaning sequential. Read here
alone, so the default lives in one place and the skills never call git config;
it is set with git config orchestrator.parallel.

run(argv) takes the arguments after `parallel`, as orch.sh hands them on, and
returns the exit code; every error dies through orch.common.die, exit 1. The
verb keeps the bash noun's usage line, stdout, exit codes and `orch:`
messages, but for one difference: git config's value is read through the git
adapter's config_value, which trims it, so a padded value such as " 5" is
accepted and printed trimmed where bash refused it.
"""
from __future__ import annotations

import os
from typing import List, Mapping, Optional

from orch.common import die, is_positive_int
from orch.git import Git
from orch.root import checkout_root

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
    number of 1 or more dies, as bash's is_positive_int ruled."""
    if argv:
        die("usage: orch.sh parallel show")
    value = git.config_value(PARALLEL_KEY) or str(PARALLEL_DEFAULT)
    if not is_positive_int(value):
        die("%s is %s - it must be a positive integer (git config %s <n>)"
            % (PARALLEL_KEY, value, PARALLEL_KEY))
    print(int(value))
    return 0


def run(argv: List[str], git=None, env: Optional[Mapping[str, str]] = None) -> int:
    """`orch.sh parallel <op> ...`: the real git adapter and the process's
    environment unless a test hands in others. Outside a checkout it dies
    first, as orch.sh does, whatever the op."""
    env = os.environ if env is None else env
    git = Git() if git is None else git
    checkout_root(git, env)
    op = argv[0] if argv else ""
    if op not in OPS.split("|"):
        die("unknown parallel op: %s (want %s)" % (op or "<none>", OPS))
    return show(argv[1:], git)
