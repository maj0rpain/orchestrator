"""Tests of tests/xdist_prewarm.py: the worker count `-n auto` comes to.

They ask the hook through pytest's own config, as xdist does, so xdist's
implementation answers wherever the plugin's gives none.

Do not drop or loosen the tests that set PYTEST_XDIST_AUTO_NUM_WORKERS: they
are all that guards the one way to hold a run's memory down in a container.
Ignoring the variable fails nothing else, and shows only later, as test runs
the OOM killer stops and a stalled merge queue (PR #7115).
"""
from __future__ import annotations

import pytest

from tests import xdist_prewarm

WORKERS = "PYTEST_XDIST_AUTO_NUM_WORKERS"


def auto_num_workers(config) -> int:
    return config.hook.pytest_xdist_auto_num_workers(config=config)


@pytest.fixture
def twenty_cpus(monkeypatch):
    """A host of 20 logical CPUs on 10 cores."""
    monkeypatch.setattr(xdist_prewarm.os, "cpu_count", lambda: 20)
    monkeypatch.setattr(xdist_prewarm, "_physical_cores", lambda: 10)


@pytest.mark.parametrize("count", [1, 4, 16])
def test_the_variable_sets_the_worker_count(
        monkeypatch, pytestconfig, twenty_cpus, count):
    monkeypatch.setenv(WORKERS, str(count))
    assert auto_num_workers(pytestconfig) == count


@pytest.mark.parametrize("value", [None, ""])
def test_without_the_variable_the_cores_set_the_worker_count(
        monkeypatch, pytestconfig, twenty_cpus, value):
    if value is None:
        monkeypatch.delenv(WORKERS, raising=False)
    else:
        monkeypatch.setenv(WORKERS, value)
    assert auto_num_workers(pytestconfig) == 12
