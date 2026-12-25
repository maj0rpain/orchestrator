"""orch.sh's route noun (ADR-0067): the default route, which of the four
routes the interview's Closing lists first. Read here alone, so the skills
never call git config; it is set with git config [--global] orchestrator.route
<route>. git config --get gives the clone's local value before the user's
global one.

run(argv, context) takes the arguments after `route`, as orch.sh hands them on,
and returns the exit code; every error dies through orch.common.die, exit 1. The
verb keeps the bash noun's usage line, stdout, exit codes and `orch:` messages,
but for one difference: git config's value is read through the git adapter's
config_value, which trims its ASCII whitespace, so a value padded with it such
as "flow " is accepted and printed trimmed where bash refused it. A git config
git cannot read dies with `cannot read git config` (config_value_or_die), never
read as unset.
"""
from __future__ import annotations

from typing import List

from orch.common import die
from orch.git_helpers import config_value_or_die

TYPE_CHECKING = False
if TYPE_CHECKING:
    from orch.cli import RunContext

# The verbs.
OPS = "show"

ROUTES = ("flow", "quick", "blueprint", "autopilot")


def show(argv: List[str], git) -> int:
    """`route show`: orchestrator.route, or none when it is unset or empty; a
    value that names no route dies, and so does a git config git cannot
    read."""
    if argv:
        die("usage: orch.sh route show")
    value = config_value_or_die(git, "orchestrator.route")
    if value and value not in ROUTES:
        die("orchestrator.route is %s - it must be one of flow, quick, blueprint"
            " or autopilot (git config orchestrator.route <route>)" % value)
    print(value or "none")
    return 0


def run(argv: List[str], context: RunContext) -> int:
    """`orch.sh route <op> ...`, reading git config through <context>'s
    adapter."""
    op = argv[0] if argv else ""
    if op not in OPS.split("|"):
        die("unknown route op: %s (want %s)" % (op or "<none>", OPS))
    return show(argv[1:], context.git)
