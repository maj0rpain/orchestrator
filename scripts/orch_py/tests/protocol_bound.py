"""The protocol bound: a hard bound on each test's whole protocol - setup,
call and teardown - that no failure cancels.

pytest-timeout cancels its per-test timer in pytest_exception_interact, which
pytest calls for every failing test, so a failed test's fixture teardown runs
with no timeout of its own. This plugin arms faulthandler's
dump_traceback_later around the protocol instead, at twice the test's
effective pytest-timeout timeout, so pytest-timeout's own failure, which
names the test and keeps the summary, comes first wherever it still runs. On
a hang it dumps every thread's stack to the real stderr and ends the process,
nonzero; under xdist the controller reports the crashed worker and its test.

pytest's own faulthandler plugin cancels any faulthandler dump in its
pytest_exception_interact too, so the bound is armed again, for the time it
has left, once every other pytest_exception_interact has run. A process has
one faulthandler timer, so a run that sets pytest's faulthandler_timeout,
whose dump would replace the bound's and never end the run, is refused as a
usage error.

No bound is armed when the effective timeout is 0 or unset, or under --pdb or
--trace. The suite's conftest imports these hooks, and an inner pytest run
can load them from a one-line conftest:

    from protocol_bound import *
"""
from __future__ import annotations

import faulthandler
import os
import sys
import time

import pytest

# The duplicate of the real stderr each dump goes to, kept the way pytest's
# own faulthandler plugin keeps one, so a dump reaches the terminal (or the
# xdist controller) while capture is on.
STDERR_KEY = pytest.StashKey[int]()
# When the protocol bound of the test running now runs out, on the monotonic
# clock.
DEADLINE_KEY = pytest.StashKey[float]()
# Cached per-session defaults so bound_of avoids config.getoption/getini on
# every test: (disabled, cli_timeout, ini_timeout).
DEFAULTS_KEY = pytest.StashKey[tuple]()

__all__ = ("pytest_configure", "pytest_exception_interact", "pytest_runtest_protocol",
           "pytest_unconfigure")


def pytest_configure(config):
    """Refuses a run that sets pytest's faulthandler_timeout, then keeps a
    duplicate of the real stderr: capture is suspended here. With pytest's
    faulthandler plugin off, the setting does not exist and nothing is
    refused."""
    try:
        faulthandler_timeout = config.getini("faulthandler_timeout")
    except ValueError:
        faulthandler_timeout = None
    if float(faulthandler_timeout or 0) > 0:
        raise pytest.UsageError(
            "protocol_bound: faulthandler_timeout is set, and its dump would replace the"
            " protocol bound's - a process has one faulthandler timer - and never end the"
            " run; leave faulthandler_timeout unset")
    config.stash[STDERR_KEY] = os.dup(sys.stderr.fileno())
    disabled = bool(config.getoption("usepdb", False) or config.getoption("trace", False))
    cli_timeout = config.getoption("timeout", None)
    cli_val = float(cli_timeout) if cli_timeout is not None else None
    try:
        ini_timeout = config.getini("timeout")
    except ValueError:
        ini_timeout = None
    ini_val = float(ini_timeout) if ini_timeout else None
    config.stash[DEFAULTS_KEY] = (disabled, cli_val, ini_val)


def pytest_unconfigure(config):
    if STDERR_KEY in config.stash:
        os.close(config.stash[STDERR_KEY])
        del config.stash[STDERR_KEY]


def timeout_of(item):
    """<item>'s effective pytest-timeout timeout, from the sources
    pytest-timeout documents, in its order: the test's timeout marker, else
    --timeout, else PYTEST_TIMEOUT, else the settings' timeout. None when no
    source sets one."""
    marker = item.get_closest_marker("timeout")
    if marker is not None:
        value = marker.kwargs["timeout"] if "timeout" in marker.kwargs else (
            marker.args[0] if marker.args else None)
        if value is not None:
            return float(value)
    config = item.config
    defaults = config.stash.get(DEFAULTS_KEY, None)
    if defaults is not None:
        _, cli_val, ini_val = defaults
        if cli_val is not None:
            return cli_val
        env_val = os.environ.get("PYTEST_TIMEOUT")
        if env_val is not None:
            return float(env_val)
        return ini_val
    for value in (config.getoption("timeout", None), os.environ.get("PYTEST_TIMEOUT")):
        if value is not None:
            return float(value)
    try:
        value = config.getini("timeout")
    except ValueError:
        return None
    return float(value) if value else None


def bound_of(item):
    """The protocol bound for <item> in seconds, twice its effective timeout,
    or None when none is armed: no timeout, a timeout of 0, --pdb or
    --trace."""
    config = item.config
    defaults = config.stash.get(DEFAULTS_KEY, None)
    if defaults is not None:
        if defaults[0]:
            return None
    elif config.getoption("usepdb", False) or config.getoption("trace", False):
        return None
    timeout = timeout_of(item)
    return 2 * timeout if timeout else None


def arm(item, seconds):
    """Arms the dump that ends the run in <seconds>."""
    faulthandler.dump_traceback_later(seconds, exit=True, file=item.config.stash[STDERR_KEY])


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_protocol(item, nextitem):
    bound = bound_of(item)
    if not bound:
        yield
        return
    item.stash[DEADLINE_KEY] = time.monotonic() + bound
    arm(item, bound)
    try:
        yield
    finally:
        faulthandler.cancel_dump_traceback_later()
        del item.stash[DEADLINE_KEY]


@pytest.hookimpl(trylast=True)
def pytest_exception_interact(node):
    """Arms the bound of the test running now again, for the time it has
    left, after pytest's faulthandler plugin cancelled it."""
    deadline = node.stash.get(DEADLINE_KEY, None)
    if deadline is not None:
        arm(node, max(deadline - time.monotonic(), 0.001))
