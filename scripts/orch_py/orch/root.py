"""The checkout root every noun needs: every command runs inside a checkout,
and cli.main resolves the root before it dispatches any noun. Outside one it
dies before doing anything, exit 1, with the message orch.sh's bash ROOT block
gave there: the working directory, and a remedy naming the checkout
OLDPWD is in when it is in one - an agent whose working directory drifted
into a mktemp directory still has OLDPWD (#1523).
"""
from __future__ import annotations

import os

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Mapping

from orch.common import die
from orch.git import CANNOT_START, COULD_NOT_START, GitFailure

GENERIC_TARGET = "the repo's checkout (its root or a worktree)"
DELETED_DIRECTORY = "a deleted directory"


def working_directory(env: Mapping[str, str]) -> str:
    """The working directory as bash's $PWD names it: PWD from <env> when it
    is an absolute path to the process's working directory, else that
    directory itself. When that directory cannot be read - it was removed -
    PWD as it stands when absolute, since nothing is left to compare it with,
    else the stand-in DELETED_DIRECTORY."""
    pwd = env.get("PWD", "")
    try:
        here = os.getcwd()
    except OSError:
        # A removed directory has no path left to read: name what is known,
        # so the caller's line stays well formed instead of a traceback.
        return pwd if os.path.isabs(pwd) else DELETED_DIRECTORY
    try:
        if os.path.isabs(pwd) and os.path.samefile(pwd, here):
            return pwd
    except OSError:
        pass
    return here


def checkout_root(git, env: Mapping[str, str]) -> str:
    """The root of the checkout the git adapter <git> runs in. Where git
    cannot start (status 127), dies `git could not be started (<reason>) -
    install git and put it on PATH`, naming no doctor, which resolves the
    root through git too; outside a checkout, dies as orch.sh does."""
    root = git.toplevel_read()
    if not isinstance(root, GitFailure):
        return root
    if root.code == CANNOT_START:
        die((COULD_NOT_START + " - install git and put it on PATH")
            % _start_reason(root.stderr))
    target = GENERIC_TARGET
    came = env.get("OLDPWD", "")
    if came:
        came_from = git.at(came).toplevel()
        if came_from is not None:
            target = "the checkout you came from, %s," % came_from
    die(
        "not inside a git repository (%s) - cd into %s and run orch.sh there;"
        " a mktemp path is for files, not the working directory"
        % (working_directory(env), target)
    )


def _start_reason(stderr: str) -> str:
    """Why git could not start, from a status-127 run's <stderr>: the reason
    in the git adapter's could-not-start line; else its first non-empty
    line, stripped, as a shim that started and exited 127 wrote it; else
    its status."""
    lines = [line.strip() for line in stderr.splitlines() if line.strip()]
    if not lines:
        return "exit status %d" % CANNOT_START
    opening, _, closing = COULD_NOT_START.partition("%s")
    line = lines[0]
    if line.startswith(opening) and line.endswith(closing):
        return line[len(opening):len(line) - len(closing)]
    return line
