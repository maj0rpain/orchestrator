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
from orch.git import CANNOT_START, GitFailure, cannot_start_refusal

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
    cannot start (status 127), dies with the adapter's cannot_start_refusal,
    naming no doctor, which resolves the root through git too; outside a
    checkout, dies as orch.sh does."""
    read = git.toplevel_read()
    if not isinstance(read, GitFailure):
        return read
    if read.code == CANNOT_START:
        die(cannot_start_refusal(read))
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

