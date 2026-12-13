"""`python3 autopilot_container.py`: the autopilot container's entrypoint,
run by the image's ENTRYPOINT under tini (PID 1), called through python3 so
it relies on no exec bit.
It hands the process's argv and a copy of its environment to
orch.autopilot_container's main, which ends by exec-ing the watcher.

Python puts this script's own directory on sys.path, never the caller's
working directory, so `orch` is the package beside it. Only when the
interpreter's safe-path flag is set (PYTHONSAFEPATH or `-P`, Python 3.11+),
which leaves that directory out, does this file put it first itself, before
it imports `orch`; otherwise sys.path stays as Python built it.

Below Python 3.9 it prints `orch: autopilot_container.py needs python3 3.9 or
newer` and exits 1 before it imports `orch`. So this file is in syntax every
python3 compiles - no annotations, f-strings or `from __future__` imports -
as hook.py and orch's __main__.py are, and writes its one message by hand.
"""
import sys

if tuple(sys.version_info[:2]) < (3, 9):
    sys.stderr.write("orch: autopilot_container.py needs python3 3.9 or newer\n")
    sys.exit(1)

import os  # noqa: E402 - after the version check, as every import here

if getattr(sys.flags, "safe_path", False):
    sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))

from orch import autopilot_container  # noqa: E402

if __name__ == "__main__":
    sys.exit(autopilot_container.main(sys.argv, dict(os.environ)))
