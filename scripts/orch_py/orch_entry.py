"""`python3 orch_entry.py <noun> <verb> ...`: the file orch.sh execs, which
imports the `orch` package's __main__ and runs its main, as `python3 -m orch`
would, so orch/__main__.py's version check stays the single Python 3.9+ gate.

Python puts this script's own directory first on sys.path, never the caller's
working directory, so `orch` is the package beside it and nothing in the
caller's directory - a json.py, an orch.py - shadows it or its imports. That
is why orch.sh runs this file and not a `-c` bootstrap, whose text the tests
could not run, or `-m`, which puts the caller's directory first: the tests run
this very file. Only when the interpreter's safe-path flag is set
(PYTHONSAFEPATH or `-P`, Python 3.11+), which leaves this script's directory
out, does this file put it first itself, before it imports `orch`; otherwise
sys.path stays as Python built it. The directory is never put on PYTHONPATH,
which splits a plugin path holding a colon and would reach every command a
noun starts; the caller's PYTHONPATH is left as given.

This file is in syntax every python3 compiles - no annotations, f-strings or
`from __future__` imports - as hook.py and orch's __main__.py are, so an older
Python reaches the version check's message, never a syntax error.
"""
import sys

if __name__ == "__main__":
    import os

    if getattr(sys.flags, "safe_path", False):
        sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))

    from orch.__main__ import main

    sys.exit(main(sys.argv[1:]))
