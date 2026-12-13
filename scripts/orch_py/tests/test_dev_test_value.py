"""The test-value analyzer, scripts/dev/test_value.py, loaded by its path (it
is not part of the orch package) and driven in-process through main(argv) on
one fixture test file in tmp_path, with its dynamic-pass runner replaced so no
nested pytest runs. Each test asserts only what a run leaves: its exit status,
its stdout and stderr, and whether its --json file exists."""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "dev" / "test_value.py"
REPORT_HEAD = "Test Value Report: "
FAILED_LINE = "test_value.py: dynamic pass failed"


def load_analyzer():
    """The analyzer script, loaded as a module from its path."""
    spec = importlib.util.spec_from_file_location("dev_test_value", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


analyzer = load_analyzer()


def traced_item():
    """One traced test item, as the dynamic-pass runner returns it."""
    return {
        "prod_lines": {("orch/a.py", 1)},
        "prod_arcs": {("orch/a.py", 1, 2)},
        "call_prod_lines": 1,
        "fake_lines": set(),
        "helper_lines": set(),
        "used_subprocess": False,
        "used_py_subprocess": False,
        "duration_ms": 1.0,
    }


@pytest.fixture
def fixture_file(tmp_path):
    """One small test file for the static pass to read."""
    path = tmp_path / "test_fixture.py"
    path.write_text("def test_one():\n    assert 1 + 1 == 2\n")
    return path


def replace_runner(monkeypatch, rc, items=None, failed=(), out="", err=""):
    """Make the dynamic pass return <rc>, <items>, <failed>, <out> and <err>."""
    def runner(test_files, workers):
        return dict(items or {}), list(failed), rc, out, err
    monkeypatch.setattr(analyzer, "run_dynamic_analysis", runner)


def run_main(capsys, *argv):
    """main(<argv>) in-process: (exit status, stdout, stderr)."""
    status = analyzer.main(list(argv))
    out, err = capsys.readouterr()
    return status, out, err


def test_a_usage_error_with_no_items_fails_with_pytest_stderr_and_no_report(
        monkeypatch, capsys, tmp_path, fixture_file):
    replace_runner(monkeypatch, 4, err="ERROR: unrecognized arguments: -n\n")
    json_path = tmp_path / "report.json"

    status, out, err = run_main(capsys, "--json", str(json_path), str(fixture_file))

    assert (status, REPORT_HEAD in out, json_path.exists()) == (1, False, False)
    collected = err.index("Dynamic tracing collected 0 test items (pytest exit 4).")
    failed = err.index(FAILED_LINE + " (pytest exit 4, 0 items collected)")
    cause = err.index("ERROR: unrecognized arguments: -n")
    assert collected < failed < cause


def test_a_failed_pass_shows_only_the_last_40_lines_of_pytest_stderr(
        monkeypatch, capsys, fixture_file):
    replace_runner(monkeypatch, 3, err="".join("line %d\n" % n for n in range(1, 46)))

    status, _, err = run_main(capsys, str(fixture_file))

    shown = [line for line in err.splitlines() if line.startswith("line ")]
    assert (status, shown) == (1, ["line %d" % n for n in range(6, 46)])


def test_a_failed_pass_shows_pytest_stderr_then_stdout_each_under_its_header(
        monkeypatch, capsys, fixture_file):
    replace_runner(monkeypatch, 2, out="stdout text\n", err="stderr text\n")

    status, _, err = run_main(capsys, str(fixture_file))

    tail = err[err.index(FAILED_LINE):].splitlines()[1:]
    assert (status, tail) == (1, [
        "Tail of pytest's stderr:", "stderr text",
        "Tail of pytest's stdout:", "stdout text",
    ])


def test_a_failed_pass_with_empty_stdout_prints_no_stdout_header(
        monkeypatch, capsys, fixture_file):
    replace_runner(monkeypatch, 5, err="stderr text\n")

    status, _, err = run_main(capsys, str(fixture_file))

    tail = err[err.index(FAILED_LINE):].splitlines()[1:]
    assert (status, tail) == (1, ["Tail of pytest's stderr:", "stderr text"])


def test_a_clean_exit_that_collected_no_items_fails(monkeypatch, capsys, fixture_file):
    replace_runner(monkeypatch, 0)

    status, out, err = run_main(capsys, str(fixture_file))

    assert (status, REPORT_HEAD in out, FAILED_LINE in err) == (1, False, True)


def test_a_collection_error_shows_the_failed_items_before_the_failed_pass_line(
        monkeypatch, capsys, fixture_file):
    replace_runner(monkeypatch, 2, items={"tests/test_a.py::test_a": traced_item()},
                   failed=["tests/test_a.py::test_b"])

    status, out, err = run_main(capsys, str(fixture_file))

    assert (status, REPORT_HEAD in out) == (1, False)
    warning = err.index("Warning: 1 test item(s) failed during tracing:")
    failed_item = err.index("  FAILED tests/test_a.py::test_b")
    failed = err.index(FAILED_LINE + " (pytest exit 2, 1 items collected)")
    assert warning < failed_item < failed


def test_a_pass_where_some_traced_tests_failed_warns_and_still_reports(
        monkeypatch, capsys, fixture_file):
    replace_runner(monkeypatch, 1, items={"tests/test_a.py::test_a": traced_item()},
                   failed=["tests/test_a.py::test_b"], err="1 failed\n")

    status, out, err = run_main(capsys, str(fixture_file))

    assert (status, out.startswith(REPORT_HEAD), FAILED_LINE in err) == (0, True, False)
    assert "  FAILED tests/test_a.py::test_b" in err


def test_no_dynamic_prints_the_static_report_without_running_the_dynamic_pass(
        monkeypatch, capsys, fixture_file):
    def runner(test_files, workers):
        raise AssertionError("the dynamic pass ran")
    monkeypatch.setattr(analyzer, "run_dynamic_analysis", runner)

    status, out, _ = run_main(capsys, "--no-dynamic", str(fixture_file))

    assert (status, out.startswith(REPORT_HEAD)) == (0, True)
