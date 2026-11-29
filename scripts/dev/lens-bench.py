#!/usr/bin/env python3
"""scripts/dev/lens-bench.py: the lens benchmark (orch.lens_bench, which
documents its fixtures, its output directories and its report).

    lens-bench.py run <lens> --definition <rev> --out <dir> [-n N] [--model M]
    lens-bench.py measure <dir>...

`run` collects N headless `claude -p` runs of agents/orch-lens-<lens>.md, read
at <rev>, against the fixture scripts/dev/lens-bench/<lens>/ into <dir>;
`measure` prints a Markdown report of such directories on stdout. Usage errors
exit 2, refusals 1, an INT or TERM during `run` 130. A repo-development tool:
it does not ship to users. It needs Python 3.9 or newer and no bash, jq or awk.

Below Python 3.9 it prints its one `lens-bench.py:` line and exits 1 before it
imports `orch`, so this file is in syntax every python3 compiles - no
annotations, f-strings or `from __future__` imports - as width.py is. Python
puts this file's directory, scripts/dev/, on sys.path, not scripts/orch_py/
where the `orch` package lives, so it puts scripts/orch_py/ first on sys.path
and hands main this directory as the bench directory, the fixtures' parent and
the directory whose checkout `run` reads revisions from. It collates by the
environment's locale, as the bash lens bench's globs did; a locale the host lacks
leaves code-point order.
"""
import sys

if tuple(sys.version_info[:2]) < (3, 9):
    sys.stderr.write("lens-bench.py: needs python3 3.9 or newer\n")
    sys.exit(1)

import locale  # noqa: E402 - after the version check, as every import here
import os  # noqa: E402

try:
    locale.setlocale(locale.LC_COLLATE, "")
except locale.Error:
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "orch_py"))

from orch import lens_bench  # noqa: E402

if __name__ == "__main__":
    sys.exit(lens_bench.main(sys.argv[1:], HERE))
