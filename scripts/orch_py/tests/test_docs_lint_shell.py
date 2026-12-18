"""The docs linter's width rule, orch.docs_lint.shell, in process on tmp_path
roots: no covered line is past 80 columns. Each test asserts only what the
rule returns."""
from __future__ import annotations

from conftest import write
from orch.docs_lint.shell import scan_line_width


# --- line width (#1524) ---------------------------------------------------------

def test_the_line_width_check_flags_a_covered_line_of_81_columns(tmp_path):
    write(tmp_path, "docs/a.md", "Some prose " + "0" * 70)

    assert scan_line_width(str(tmp_path)) == ["docs/a.md:1: 81 columns, past 80"]
