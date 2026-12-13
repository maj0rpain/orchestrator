"""`python3 hook.py <hook> [--host antigravity]`: the plugin's hook entry,
which hooks/hooks.json (Claude Code's and Junie's) and the root hooks.json
(Antigravity's) run once per hook call, the payload on stdin.

Python puts this script's own directory on sys.path, never the caller's
working directory, so `orch` is the package beside it. Only when the
interpreter's safe-path flag is set (PYTHONSAFEPATH or `-P`, Python 3.11+),
which leaves that directory out, does this file put it first itself, before
it imports `orch`; otherwise sys.path stays as Python built it.
HOOKS maps each <hook> argument to its module in orch.hooks and the function
there that runs it, each with main's signature, (stdin_text, env) to a
core.Result; the argument picks the hook, never the payload's
hook_event_name. With no argument, or one naming no hook, it prints
`orch: hook.py: unknown hook <arg>` and exits 1: a non-blocking error the
host shows, never exit 2, which would block.

The root hooks.json names its host outright: `--host <host>` after the hook
name, its one value in NAMED_HOSTS, sets core.HOST_KEY to it in the env the
hook is handed, as core.ENTRY_KEY is set, and the hook reads agy's payload and
writes agy's shapes. Without `--host` any inherited HOST_KEY is removed, so a
hooks/hooks.json line behaves as it always has. `--host` with another value,
or none, prints `orch: hook.py: unknown host <value>` and exits 1; `--host`
before the hook name is read as the hook name, an unknown hook. Only
`--host` as the argument after the hook name is read; any other argument
there, or after the host, is ignored, as it always has been.

Below Python 3.9 it exits 0 with no output - a hook fails open - before it
imports `orch`. So this file is in syntax every python3 compiles - no
annotations, f-strings or `from __future__` imports - as orch's __main__.py
is, and writes its refusals by hand.
"""
import sys

if tuple(sys.version_info[:2]) < (3, 9):
    sys.exit(0)

import os  # noqa: E402 - after the version check, as every import here

if getattr(sys.flags, "safe_path", False):
    sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))

from orch.host import ANTIGRAVITY  # noqa: E402

HOOKS = {
    "bash_guard": ("bash_guard", "main"),
    "grilling": ("grilling", "main"),
    "guard": ("guard", "main"),
    "paste_guard": ("paste_guard", "main"),
    "paste_stop_guard": ("paste_guard", "stop_main"),
    "quick_implement": ("quick_implement", "main"),
    "session_start": ("session_start", "main"),
}

# The hosts `--host` may name, after the hook name: those whose hooks file
# names its host outright, Antigravity's root hooks.json.
NAMED_HOSTS = (ANTIGRAVITY,)


def refuse(what, value):
    """Writes `orch: hook.py: <what> <value>` - no value when it is empty -
    and returns exit status 1, a non-blocking error."""
    sys.stderr.write("orch: hook.py: %s%s\n" % (what, " " + value if value else ""))
    return 1


def main(argv):
    hook = argv[1] if len(argv) > 1 else ""
    if hook not in HOOKS:
        return refuse("unknown hook", hook)
    host_given = argv[2:3] == ["--host"]
    host = argv[3] if host_given and len(argv) > 3 else ""
    if host_given and host not in NAMED_HOSTS:
        return refuse("unknown host", host)
    from orch.hooks import core

    module, function = HOOKS[hook]
    mod = __import__("orch.hooks." + module, fromlist=[function])
    run = getattr(mod, function)
    env = dict(os.environ)
    env[core.ENTRY_KEY] = argv[0]
    env.pop(core.HOST_KEY, None)
    if host:
        env[core.HOST_KEY] = host
    result = run(sys.stdin.buffer.read().decode("utf-8", "replace"), env)
    sys.stdout.buffer.write(result.out.encode("utf-8", "replace"))
    sys.stdout.flush()
    sys.stderr.buffer.write(result.err.encode("utf-8", "replace"))
    sys.stderr.flush()
    return result.status


if __name__ == "__main__":
    sys.exit(main(sys.argv))
