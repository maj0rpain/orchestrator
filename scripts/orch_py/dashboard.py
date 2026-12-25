"""`python3 dashboard.py`: the dashboard's web server (orch.dashboard, which
documents its environment), run until the process is stopped.

Python puts this script's own directory on sys.path, never the caller's
working directory, so `orch` is the package beside it. Only when the
interpreter's safe-path flag is set (PYTHONSAFEPATH or `-P`, Python 3.11+),
which leaves that directory out, does this file put it first itself, before
it imports `orch`; otherwise sys.path stays as Python built it.

Below Python 3.9 it prints `orch: dashboard.py needs python3 3.9 or newer` and
exits 1 before it imports `orch`. So this file is in syntax every python3
compiles - no annotations, f-strings or `from __future__` imports - as
autopilot_container.py is, and writes its one message by hand.
"""
import sys

if tuple(sys.version_info[:2]) < (3, 9):
    sys.stderr.write("orch: dashboard.py needs python3 3.9 or newer\n")
    sys.exit(1)

import os  # noqa: E402 - after the version check, as every import here

if getattr(sys.flags, "safe_path", False):
    sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))

from orch import dashboard  # noqa: E402

if __name__ == "__main__":
    sys.exit(dashboard.main(dict(os.environ)))
