"""The docs linter: named structural rules over the plugin's skills, agents,
commands and docs, run by scripts/test/docs_lint.py.

Each rule is a function of a plugin root (plus the arguments its check gives
it: for the changelog fragment rule a base commit, the no-bump switch, a
scratch directory and the gh adapter) that returns one finding line per
problem, "<file>: <problem>", and none when the root obeys it; a rule never
prints and never exits. Its fixture self-tests are pytest cases on tmp_path
roots, beside the rest of scripts/orch_py/tests/.

The registry (orch.docs_lint.registry) is the one ordered list of checks the
CLI (orch.docs_lint.cli) walks, under the section headers the run prints, and
is the rule index. Run with no argument the CLI runs every check; --base-rules
runs the changelog fragment rule, the one rule that judges a change against a
base, against the plugin root and nothing else, which is all the fragment
workflow needs; any other argument is refused with a usage line and exit 2.
The linter checks structure only: it never runs orch.sh and holds no flow
state.

scripts/test/docs_lint.sh, which the runners and the fragment workflow call,
is a shim that only execs the entry with its arguments, so its usage line and
messages name docs_lint.sh.
"""
from orch.docs_lint.cli import GIT_ENV_UNLISTED, git_env, main

__all__ = ["GIT_ENV_UNLISTED", "git_env", "main"]
