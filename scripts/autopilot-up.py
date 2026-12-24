#!/usr/bin/env python3
"""scripts/autopilot-up.py [--fresh] [--force] [name...]: creates or rebuilds
the autopilot compose projects, and the dashboard's, from this checkout
(orch.autopilot_up, which documents the arguments and the output). Run it as it is, or as `python3
scripts/autopilot-up.py`; it needs Python 3.9 or newer and no bash.

Below Python 3.9 it prints its one `orch:` line and exits 1 before it imports
`orch`, so this file is in syntax every python3 compiles - no annotations,
f-strings or `from __future__` imports - as hook.py and orch's __main__.py
are, and writes that line by hand. Python puts this file's directory,
scripts/, on sys.path, not scripts/orch_py/ where the `orch` package lives,
so it puts scripts/orch_py/ first on sys.path - `orch` then resolves to that
package, never to anything named orch beside this file - and hands main the
plugin checkout: the directory above its own. It collates by the
environment's locale, as autopilot-up.sh's glob did, so the projects run in
the order that glob gave; a locale the host lacks leaves code-point order.
"""
import sys

if tuple(sys.version_info[:2]) < (3, 9):
    sys.stderr.write("orch: autopilot-up.py needs python3 3.9 or newer\n")
    sys.exit(1)

import locale  # noqa: E402 - after the version check, as every import here
import os  # noqa: E402

try:
    locale.setlocale(locale.LC_COLLATE, "")
except locale.Error:
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "orch_py"))

from orch import autopilot_up  # noqa: E402

if __name__ == "__main__":
    sys.exit(autopilot_up.main(sys.argv[1:], dict(os.environ), os.path.dirname(HERE)))
