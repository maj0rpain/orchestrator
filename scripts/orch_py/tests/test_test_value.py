"""The test-value analyzer, scripts/dev/test_value.py, a standalone script
outside the orch package, loaded by path: its scoring function on hand-built
static records and dynamic items, its report printer through stdout, and its
dynamic-analysis runner in one serial pytest run on a temporary test file.
Each test asserts only what the analyzer gives back: the scored records, the
report's lines, or the items the runner recorded."""
from __future__ import annotations

import importlib.util
from pathlib import Path

ANALYZER_PATH = Path(__file__).resolve().parents[2] / "dev" / "test_value.py"


def _load_analyzer():
    spec = importlib.util.spec_from_file_location("orch_test_value_analyzer",
                                                  str(ANALYZER_PATH))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


analyzer = _load_analyzer()


def record(func, smells=(), file="tests/test_a.py", param_est=1,
           py_subprocess=False):
    """A static record for the test function <func> of <file>, as
    analyze_file_static gives one, with the static <smells> and <param_est>
    parametrize rows; <py_subprocess> says it calls a helper that starts a
    child python."""
    return {
        "file": file,
        "basename": file.rsplit("/", 1)[-1],
        "func": func,
        "node_prefix": "%s::%s" % (file, func),
        "start_line": 1,
        "end_line": 3,
        "loc": 3,
        "param_est": param_est,
        "has_py_subprocess": py_subprocess,
        "has_subprocess": py_subprocess,
        "uses_mod_fixture": False,
        "private_calls": [],
        "smells": sorted(smells),
    }


def item(lines=(), arcs=(), py_subprocess=False, duration_ms=1.0):
    """A measured dynamic item that ran the production <lines> and <arcs> of
    orch/m.py, and no fake or test-helper line, in <duration_ms>;
    <py_subprocess> says it started a child python."""
    return {
        "prod_lines": {("orch/m.py", n) for n in lines},
        "prod_arcs": {("orch/m.py", a, b) for a, b in arcs},
        "call_prod_lines": len(lines),
        "fake_lines": set(),
        "helper_lines": set(),
        "used_subprocess": py_subprocess,
        "used_py_subprocess": py_subprocess,
        "duration_ms": duration_ms,
    }


def scored_by_func(static_records, dynamic_items, min_score=40):
    scored, _ = analyzer.score_tests(static_records, dynamic_items, min_score)
    return {r["func"]: r for r in scored}


def test_an_unmeasured_function_keeps_its_static_smells_but_is_no_candidate():
    by_func = scored_by_func(
        [record("test_ran"),
         record("test_skipped", smells=("bash_fossil", "no_assertion"))],
        {"tests/test_a.py::test_ran": item(lines=(1,), arcs=((0, 1),))})
    skipped = by_func["test_skipped"]
    assert (skipped["not_measured"], skipped["reasons"], skipped["score"],
            skipped["candidate"]) == (True, ["bash_fossil", "no_assertion"], 75,
                                      False)


def test_a_measured_function_that_ran_no_production_line_has_zero_coverage():
    by_func = scored_by_func(
        [record("test_ran"), record("test_empty")],
        {"tests/test_a.py::test_ran": item(lines=(1,)),
         "tests/test_a.py::test_empty": item()})
    empty = by_func["test_empty"]
    assert (empty["not_measured"], empty["reasons"], empty["candidate"]) == (
        False, ["zero_prod_coverage"], True)


def test_without_a_dynamic_pass_no_function_is_unmeasured_and_static_smells_still_make_a_candidate():
    by_func = scored_by_func(
        [record("test_smelly", smells=("bash_fossil",))], {})
    smelly = by_func["test_smelly"]
    assert (smelly["not_measured"], smelly["candidate"]) == (False, True)


def test_a_parametrized_function_is_scored_on_its_measured_rows_alone():
    by_func = scored_by_func(
        [record("test_rows", param_est=2)],
        {"tests/test_a.py::test_rows[measured]": item(lines=(1, 2))})
    rows = by_func["test_rows"]
    assert (rows["not_measured"], rows["prod_lines"], rows["param_count"]) == (
        False, 2, 1)


def test_a_strict_subset_of_a_function_in_another_file_is_cross_file_subsumed():
    by_func = scored_by_func(
        [record("test_small", file="tests/test_a.py"),
         record("test_big", file="tests/test_b.py")],
        {"tests/test_a.py::test_small": item(lines=(1,), arcs=((0, 1),)),
         "tests/test_b.py::test_big": item(lines=(1, 2),
                                           arcs=((0, 1), (1, 2)))})
    assert "cross_file_subsumed" in by_func["test_small"]["reasons"]


def test_a_function_whose_code_ran_in_a_child_python_keeps_its_smells_but_is_no_candidate():
    by_func = scored_by_func(
        [record("test_child", smells=("sigpipe_duplicate",))],
        {"tests/test_a.py::test_child": item(py_subprocess=True)})
    child = by_func["test_child"]
    assert (child["unseen_coverage"], child["not_measured"], child["reasons"],
            child["score"], child["candidate"]) == (
        True, False, ["sigpipe_duplicate"], 45, False)


def test_a_function_with_a_child_python_and_no_traced_run_is_unmeasured_alone():
    by_func = scored_by_func(
        [record("test_ran"), record("test_skipped", py_subprocess=True)],
        {"tests/test_a.py::test_ran": item(lines=(1,))})
    skipped = by_func["test_skipped"]
    assert (skipped["not_measured"], skipped["unseen_coverage"]) == (True,
                                                                     False)


def test_only_a_function_whose_code_ran_in_process_is_slow_without_unique_coverage():
    by_func = scored_by_func(
        [record("test_in_process"), record("test_child", py_subprocess=True)],
        {"tests/test_a.py::test_in_process": item(lines=(1,),
                                                  duration_ms=200.0),
         "tests/test_a.py::test_child": item(lines=(1,), duration_ms=200.0)})
    slow = {func for func, scored in by_func.items()
            if "slow_without_unique_cov" in scored["reasons"]}
    assert slow == {"test_in_process"}


def test_without_a_dynamic_pass_no_coverage_is_unseen_and_static_smells_still_make_a_candidate():
    by_func = scored_by_func(
        [record("test_child", smells=("sigpipe_duplicate",),
                py_subprocess=True)], {})
    child = by_func["test_child"]
    assert (child["unseen_coverage"], child["candidate"]) == (False, True)


def test_a_function_with_unseen_coverage_is_still_protected_by_a_unique_line_it_ran_in_process():
    by_func = scored_by_func(
        [record("test_child", smells=("sigpipe_duplicate",))],
        {"tests/test_a.py::test_child": item(lines=(1,), py_subprocess=True)})
    child = by_func["test_child"]
    assert (child["unseen_coverage"], child["protected"], child["score"],
            child["candidate"]) == (True, True, 27, False)


def report_lines(static_records, dynamic_items, capsys, min_score=40):
    scored, meta = analyzer.score_tests(static_records, dynamic_items,
                                        min_score)
    analyzer.print_report(scored, meta, 60, min_score)
    return capsys.readouterr().out.splitlines()


def test_the_report_counts_every_unmeasured_function_whatever_its_score(capsys):
    lines = report_lines(
        [record("test_ran"),
         record("test_skipped_smelly", smells=("bash_fossil",)),
         record("test_skipped_clean")],
        {"tests/test_a.py::test_ran": item(lines=(1,))}, capsys)
    assert (
        "Not measured: 2 test functions had no traced run (skipped, errored in"
        " setup, or lost with a worker), so they get no coverage signal and are"
        " not candidates") in lines


def test_a_report_without_a_dynamic_pass_has_no_not_measured_line(capsys):
    lines = report_lines([record("test_smelly", smells=("bash_fossil",))], {},
                         capsys)
    assert [line for line in lines if line.startswith("Not measured:")] == []


def test_the_report_counts_every_function_with_unseen_coverage_whatever_its_score(capsys):
    lines = report_lines(
        [record("test_ran"),
         record("test_child_smelly", smells=("sigpipe_duplicate",)),
         record("test_child_clean", py_subprocess=True)],
        {"tests/test_a.py::test_ran": item(lines=(1,)),
         "tests/test_a.py::test_child_smelly": item(py_subprocess=True),
         "tests/test_a.py::test_child_clean": item()}, capsys)
    not_measured_at = next(n for n, line in enumerate(lines)
                           if line.startswith("Not measured:"))
    assert lines[not_measured_at + 1] == (
        "Unseen coverage: 2 test functions ran production code in a child"
        " python the tracer does not follow, so they get no coverage signal"
        " and are not candidates")


def test_a_report_without_a_dynamic_pass_has_no_unseen_coverage_line(capsys):
    lines = report_lines([record("test_child", py_subprocess=True)], {},
                         capsys)
    assert [line for line in lines if line.startswith("Unseen coverage:")] == []


SAMPLE_TESTS = '''
import unittest

import pytest


@pytest.fixture
def skipping():
    pytest.skip("skipped in setup")


@pytest.fixture
def broken():
    raise RuntimeError("setup error")


def test_passes():
    assert True


@pytest.mark.skipif(True, reason="marker skip")
def test_marker_skipped():
    assert True


def test_skips_in_its_body():
    pytest.skip("skipped in the body")


def test_fixture_skipped(skipping):
    assert True


def test_fixture_errored(broken):
    assert True


@pytest.mark.xfail(reason="expected failure")
def test_xfails():
    assert False


def test_xfails_in_its_body():
    pytest.xfail("expected failure in the body")


@pytest.mark.xfail(reason="expected failure")
def test_skips_in_its_body_under_xfail():
    pytest.skip("skipped in the body")


def test_raises_unittest_skiptest_in_its_body():
    raise unittest.SkipTest("skipped by unittest in the body")
'''


def test_the_runner_records_only_the_tests_whose_call_ran_and_fails_only_a_setup_error(
    tmp_path, monkeypatch
):
    monkeypatch.delenv("PYTEST_XDIST_WORKER", raising=False)
    sample = tmp_path / "test_sample.py"
    sample.write_text(SAMPLE_TESTS)
    items, failed, _rc, _out, _err = analyzer.run_dynamic_analysis(
        [str(sample)], "0")
    names = sorted(nodeid.rsplit("::", 1)[-1] for nodeid in items)
    failed_names = [nodeid.rsplit("::", 1)[-1] for nodeid in failed]
    assert (names, failed_names) == (
        ["test_passes", "test_xfails", "test_xfails_in_its_body"],
        ["test_fixture_errored"])
