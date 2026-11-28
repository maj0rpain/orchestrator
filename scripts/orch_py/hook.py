"""`python3 hook.py <hook>`: the plugin's hook entry, which hooks/hooks.json
runs once per hook call, the payload on stdin.

Python puts this script's own directory on sys.path, never the caller's
working directory, so `orch` is the package beside it, with no bootstrap.
HOOKS maps each <hook> argument to its module in orch.hooks and the function
there that runs it, each with main's signature, (stdin_text, env) to a
core.Result; the argument picks the hook, never the payload's
hook_event_name. With no argument, or one naming no hook, it prints
`orch: hook.py: unknown hook <arg>` and exits 1: a non-blocking error the
host shows, never exit 2, which would block.

Below Python 3.9 it exits 0 with no output - a hook fails open - before it
imports `orch`. So this file is in syntax every python3 compiles - no
annotations, f-strings or `from __future__` imports - as orch's __main__.py
is, and writes its one message by hand.
"""
import sys

if tuple(sys.version_info[:2]) < (3, 9):
    sys.exit(0)

import importlib  # noqa: E402 - after the version check, as every import here
import os  # noqa: E402

HOOKS = {
    "bash_guard": ("bash_guard", "main"),
    "grilling": ("grilling", "main"),
    "guard": ("guard", "main"),
    "paste_guard": ("paste_guard", "main"),
    "paste_stop_guard": ("paste_guard", "stop_main"),
    "quick_implement": ("quick_implement", "main"),
    "session_start": ("session_start", "main"),
}


def main(argv):
    hook = argv[1] if len(argv) > 1 else ""
    if hook not in HOOKS:
        sys.stderr.write("orch: hook.py: unknown hook%s\n" % (" " + hook if hook else ""))
        return 1
    from orch.hooks import core

    module, function = HOOKS[hook]
    run = getattr(importlib.import_module("orch.hooks." + module), function)
    env = dict(os.environ)
    env[core.ENTRY_KEY] = argv[0]
    result = run(sys.stdin.buffer.read().decode("utf-8", "replace"), env)
    sys.stdout.buffer.write(result.out.encode("utf-8", "replace"))
    sys.stdout.flush()
    sys.stderr.buffer.write(result.err.encode("utf-8", "replace"))
    sys.stderr.flush()
    return result.status


if __name__ == "__main__":
    sys.exit(main(sys.argv))
