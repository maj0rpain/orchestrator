#!/usr/bin/env python3
"""scripts/dev/width.py: the 80-column line-width rule (orch.width, which
documents its coverage, its exemptions and its output).

    width.py [--root <dir>] <file>...  |  width.py --root <dir>

With files, it checks each one, its coverage decided by its path inside <dir>,
else inside its own git repo root; with --root alone, it scans every covered
file under <dir>. It exits 0 with or without findings, and 2 with its usage
line on a bad argument. In the per-file form without --root, when git cannot
start, it prints one `width.py: git could not be started (<reason>) - install
git and put it on PATH` line, no findings, and exits 1; the --root forms need
no git. The docs linter's line width check judges the --root
form's files in process (orch.docs_lint.width), naming one it cannot read.
A repo-development tool: it does not ship to users. It needs Python 3.9 or
newer and no bash.

Below Python 3.9 it prints its one `width.py:` line and exits 1 before it
imports `orch`, so this file is in syntax every python3 compiles - no
annotations, f-strings or `from __future__` imports - as version-bump.py is.
Python puts this file's directory, scripts/dev/, on sys.path, not
scripts/orch_py/ where the `orch` package lives, so it puts scripts/orch_py/
first on sys.path. It collates a root scan's paths by the environment's
locale, as the bash rule's sort did; a locale the host lacks leaves code-point
order.
"""
import sys

if tuple(sys.version_info[:2]) < (3, 9):
    sys.stderr.write("width.py: needs python3 3.9 or newer\n")
    sys.exit(1)

import locale  # noqa: E402 - after the version check, as every import here
import os  # noqa: E402

try:
    locale.setlocale(locale.LC_COLLATE, "")
except locale.Error:
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "orch_py"))

from orch import width  # noqa: E402

if __name__ == "__main__":
    sys.exit(width.main(sys.argv[1:]))
