#!/usr/bin/env python3
"""scripts/dev/hook-edit-width.py: the repo's own dev width hook
(orch.width_hook, which documents what it checks, its snapshot and its
silences), the payload on stdin. The project's .claude/settings.json runs it
on PreToolUse Bash, PostToolUse Edit|Write|MultiEdit, PostToolUse Bash and
PostToolUseFailure Bash - never the plugin's hooks/hooks.json. Findings go to
stderr at exit 2; every other case exits 0 with no output. A
repo-development tool: it does not ship to users. It needs Python 3.9 or newer
and no bash or jq.

Below Python 3.9 it exits 0 with no output - a hook fails open - before it
imports `orch`, so this file is in syntax every python3 compiles - no
annotations, f-strings or `from __future__` imports - as version-bump.py is.
Python puts this file's directory, scripts/dev/, on sys.path, not
scripts/orch_py/ where the `orch` package lives, so it puts scripts/orch_py/
first on sys.path.
"""
import sys

if tuple(sys.version_info[:2]) < (3, 9):
    sys.exit(0)

import os  # noqa: E402 - after the version check, as every import here

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "orch_py"))

from orch import width_hook  # noqa: E402
from orch.common import stderr_write  # noqa: E402

if __name__ == "__main__":
    try:
        PAYLOAD = sys.stdin.buffer.read().decode("utf-8", "surrogateescape")
    except (AttributeError, OSError):  # no stdin to read: exit 0, as a hook fails open
        sys.exit(0)
    RESULT = width_hook.main(PAYLOAD, os.environ)
    stderr_write(RESULT.err)
    sys.exit(RESULT.status)
