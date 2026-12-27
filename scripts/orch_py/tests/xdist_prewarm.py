"""Controller-side xdist speedup plugin (loaded via pytest.ini).

Under `PYTHONDONTWRITEBYTECODE=1 pytest -n auto`, every xdist worker would
otherwise parse, AST-rewrite, and compile every test module independently,
wasting N× the collection CPU time without caching any bytecode.

On the xdist controller alone:
1. Size `-n auto` to two more than the physical cores (at most the logical
   count, at least 4) on hosts with more than 4 CPUs (preserving full logical
   count on small CI runners with <= 4 CPUs) so worker startup and import
   contention do not thrash physical cores. PYTEST_XDIST_AUTO_NUM_WORKERS,
   when set, is left to xdist, which takes the count from it.
2. Pytest-rewrite `tests/test_*.py` and `tests/conftest.py`, and plain-compile
   `orch/**/*.py`, the other `tests/*.py` and the entry scripts beside
   `tests/`, once in parallel into a private temporary `PYTHONPYCACHEPREFIX`
   before workers spawn, then remove that temporary directory in
   `pytest_unconfigure`. Workers still run with `PYTHONDONTWRITEBYTECODE=1`,
   so the repository stays free of `__pycache__` while every worker loads
   cached rewritten bytecode with full assertion introspection intact.
"""
from __future__ import annotations

import atexit
import os
import sys
import tempfile
import threading
from pathlib import Path

import pytest

from orch.common import rm_rf

_PYCACHE_KEY = pytest.StashKey[str]()


def _physical_cores() -> int:
    """Physical CPU core count on Linux, falling back to os.cpu_count()."""
    try:
        cores = set()
        cpu_root = "/sys/devices/system/cpu"
        for name in os.listdir(cpu_root):
            if name.startswith("cpu") and name[3:].isdigit():
                topo = os.path.join(cpu_root, name, "topology")
                pkg_p = os.path.join(topo, "physical_package_id")
                core_p = os.path.join(topo, "core_id")
                if os.path.isfile(pkg_p) and os.path.isfile(core_p):
                    with open(pkg_p) as f1, open(core_p) as f2:
                        cores.add((f1.read().strip(), f2.read().strip()))
        if cores:
            return len(cores)
    except OSError:
        pass
    return os.cpu_count() or 1


@pytest.hookimpl(tryfirst=True)
def pytest_xdist_auto_num_workers(config):
    """Size `-n auto` near physical cores on hyperthreaded hosts while keeping
    full logical parallelism on small runners. None, which leaves the count to
    xdist's own hook, when PYTEST_XDIST_AUTO_NUM_WORKERS is set."""
    # Keep this check, and keep it first. This hook runs before xdist's, so
    # without it the variable does nothing. cpu_count and _physical_cores see
    # the host's CPUs, not a container's limits: an autopilot container set to
    # 4 workers started 12 per run, and three runs at once went past its 4 GB
    # limit, which stalled the merge queue (PR #7115).
    if os.environ.get("PYTEST_XDIST_AUTO_NUM_WORKERS"):
        return None
    logical = os.cpu_count() or 1
    physical = _physical_cores()
    if logical <= 4:
        return logical
    return max(min(logical, physical + 2), 4)


def _prewarm_pycache(config, pycache: str) -> None:
    """Pytest-rewrite tests/test_*.py and tests/conftest.py, and plain-compile
    orch/**/*.py, the other tests/*.py and the entry scripts beside tests/,
    once in parallel into <pycache> before xdist spawns workers."""
    import py_compile
    from _pytest.assertion.rewrite import (
        PYC_TAIL, _rewrite_test, _write_pyc, get_cache_dir, try_makedirs,
    )

    tests_dir = Path(__file__).resolve().parent
    orch_dir = tests_dir.parent / "orch"
    rewrite_tests = config.getoption("assertmode", "rewrite") == "rewrite"

    test_files = []
    plain_files = []
    for entry in os.scandir(tests_dir):
        name = entry.name
        if not name.endswith(".py"):
            continue
        if rewrite_tests and (name.startswith("test_") or name == "conftest.py"):
            test_files.append(entry.path)
        else:
            plain_files.append(entry.path)
    test_files.sort(key=lambda p: os.path.getsize(p), reverse=True)

    for entry in os.scandir(tests_dir.parent):
        if entry.name.endswith(".py") and entry.is_file():
            plain_files.append(entry.path)

    for root_dir, _, names in os.walk(orch_dir):
        for name in names:
            if name.endswith(".py"):
                plain_files.append(os.path.join(root_dir, name))

    old_prefix = sys.pycache_prefix
    old_dont_write = sys.dont_write_bytecode
    sys.pycache_prefix = pycache
    sys.dont_write_bytecode = False
    try:
        # Mirror existing stdlib / site-packages .pyc files from sys.modules
        # into <pycache> via symlinks so workers still get instant bytecode
        # hits for stdlib and pytest even with PYTHONPYCACHEPREFIX +
        # PYTHONDONTWRITEBYTECODE=1.
        import importlib.util

        seen_dirs = set()
        for mod in list(sys.modules.values()):
            src = getattr(mod, "__file__", None)
            cached = getattr(mod, "__cached__", None)
            if not src or not cached or not src.endswith(".py"):
                continue
            if not os.path.isfile(cached):
                continue
            target = importlib.util.cache_from_source(os.path.abspath(src))
            target_dir = os.path.dirname(target)
            if target_dir not in seen_dirs:
                seen_dirs.add(target_dir)
                os.makedirs(target_dir, exist_ok=True)
            if not os.path.exists(target):
                try:
                    os.symlink(cached, target)
                except OSError:
                    pass

        test_cache_dir = get_cache_dir(Path(test_files[0])) if test_files else None
        if test_cache_dir is not None:
            try_makedirs(test_cache_dir)
        for p_str in plain_files:
            d = os.path.dirname(p_str)
            if d not in seen_dirs:
                seen_dirs.add(d)
                try_makedirs(get_cache_dir(Path(p_str)))

        n = min(_physical_cores(), 10)
        if n < 1:
            n = 1

        # Greedy LPT bin-packing by weighted size (AST rewriting costs ~4x
        # plain py_compile) so the largest test file gets its own fork instead
        # of striding with other large files.
        work = [(os.path.getsize(p) * 4, True, p) for p in test_files]
        work += [(os.path.getsize(p), False, p) for p in plain_files]
        work.sort(key=lambda item: item[0], reverse=True)
        loads = [0] * n
        bins: list[list[tuple[bool, str]]] = [[] for _ in range(n)]
        for weight, is_test, p_str in work:
            idx = min(range(n), key=loads.__getitem__)
            bins[idx].append((is_test, p_str))
            loads[idx] += weight

        class _SilentState:
            def trace(self, _msg):
                pass

        pids = []
        for i in range(n):
            if not bins[i]:
                continue
            pid = os.fork()
            if pid == 0:
                try:
                    state = _SilentState()
                    for is_test, p_str in bins[i]:
                        if is_test and test_cache_dir is not None:
                            try:
                                fn = Path(p_str)
                                pyc = test_cache_dir / (fn.name[:-3] + PYC_TAIL)
                                source_stat, co = _rewrite_test(fn, config)
                                _write_pyc(state, co, source_stat, pyc)
                            except Exception:  # noqa: BLE001
                                pass
                        else:
                            py_compile.compile(p_str, doraise=False)
                finally:
                    os._exit(0)
            pids.append(pid)
        for pid in pids:
            os.waitpid(pid, 0)
    finally:
        sys.pycache_prefix = old_prefix
        sys.dont_write_bytecode = old_dont_write


def pytest_configure(config):
    if (not hasattr(config, "workerinput")
            and getattr(config.option, "numprocesses", None)
            and not os.environ.get("PYTHONPYCACHEPREFIX")
            and hasattr(os, "fork")
            and threading.active_count() == 1):
        pycache = tempfile.mkdtemp(prefix="orch-pycache-")
        config.stash[_PYCACHE_KEY] = pycache
        atexit.register(rm_rf, pycache)
        _prewarm_pycache(config, pycache)
        os.environ["PYTHONPYCACHEPREFIX"] = pycache


def pytest_unconfigure(config):
    pycache = config.stash.get(_PYCACHE_KEY, None)
    if pycache is not None:
        if os.environ.get("PYTHONPYCACHEPREFIX") == pycache:
            os.environ.pop("PYTHONPYCACHEPREFIX", None)
        rm_rf(pycache)
        del config.stash[_PYCACHE_KEY]
