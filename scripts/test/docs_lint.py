#!/usr/bin/env python3
"""scripts/test/docs_lint.py: the docs linter (orch.docs_lint, which
documents its rules, its registry and its output).

    docs_lint.py [--base-rules]

No argument runs every check against the plugin root; --base-rules runs the
changelog fragment rule alone; any other argument is refused with the usage
line, exit 2. It exits 0 when every check passes and 1 when one fails, and a
TERM empties its temp root and exits 143. It needs Python 3.9 or newer and
git, and no bash, jq or awk. scripts/test/docs_lint.sh, which the runners and
the fragment workflow call, only execs it with its arguments.

Below Python 3.9 it prints its one `docs_lint.py:` line and exits 1 before it
imports `orch`, so this file is in syntax every python3 compiles - no
annotations, f-strings or `from __future__` imports - as width.py is. Python
puts this file's directory, scripts/test/, on sys.path, not scripts/orch_py/
where the `orch` package lives, so it puts scripts/orch_py/ first on sys.path.
It clears git's repo-local and identity variables from its environment and
sets GIT_TERMINAL_PROMPT=0 (orch.docs_lint's git_env), so every git and gh
read it makes acts on its own checkout, then hands main the plugin root, two
directories above this file. It collates the paths of the shell code and width
rules' scans by the environment's locale, as the bash rules' sort did; a locale
the host lacks leaves code-point order.
"""
import sys

if tuple(sys.version_info[:2]) < (3, 9):
    sys.stderr.write("docs_lint.py: needs python3 3.9 or newer\n")
    sys.exit(1)

import locale  # noqa: E402 - after the version check, as every import here
import os  # noqa: E402

try:
    locale.setlocale(locale.LC_COLLATE, "")
except locale.Error:
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "orch_py"))

from orch import docs_lint  # noqa: E402

if __name__ == "__main__":
    env = docs_lint.git_env(os.environ)
    if env is None:
        sys.stderr.write(docs_lint.GIT_ENV_UNLISTED)
        sys.exit(1)
    os.environ.clear()
    os.environ.update(env)
    sys.exit(docs_lint.main(sys.argv[1:], os.path.dirname(os.path.dirname(HERE))))
