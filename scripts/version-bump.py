#!/usr/bin/env python3
"""scripts/version-bump.py: gathers the changelog fragments of the checkout it
runs from into one version bump (orch.version_bump, which documents the
fragments, the files it edits and its output). Run it from the checkout's root,
as it is or as `python3 scripts/version-bump.py`; run from elsewhere, it finds
no changelog.d/ there and stops naming it. It reads no argument and ignores
any given. The version-bump Action runs it on every push to main. It
needs Python 3.9 or newer and no bash.

Below Python 3.9 it prints its one `version-bump:` line and exits 1 before it
imports `orch`, so this file is in syntax every python3 compiles - no
annotations, f-strings or `from __future__` imports - as autopilot-up.py is.
Python puts this file's directory, scripts/, on sys.path, not scripts/orch_py/
where the `orch` package lives, so it puts scripts/orch_py/ first on sys.path
and hands main the process's working directory as the checkout's root. It
collates by the environment's locale, as version-bump.sh's glob did, so the
first entry under changelog.d/ it refuses is the one that glob gave first; a
locale the host lacks leaves code-point order.
"""
import sys

if tuple(sys.version_info[:2]) < (3, 9):
    sys.stderr.write("version-bump: needs python3 3.9 or newer\n")
    sys.exit(1)

import locale  # noqa: E402 - after the version check, as every import here
import os  # noqa: E402

try:
    locale.setlocale(locale.LC_COLLATE, "")
except locale.Error:
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "orch_py"))

from orch import version_bump  # noqa: E402

if __name__ == "__main__":
    sys.exit(version_bump.main(os.getcwd()))
