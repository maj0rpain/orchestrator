"""The docs linter's width rule, orch.docs_lint.width, in process on tmp_path
roots: no covered line is past 80 columns. Each test asserts only what the
rule returns."""
from __future__ import annotations

from conftest import unreadable, write
from orch.docs_lint.width import scan_line_width


# --- line width (#1524) ---------------------------------------------------------

def test_the_line_width_check_flags_a_covered_line_of_81_columns(tmp_path):
    write(tmp_path, "docs/a.md", "Some prose " + "0" * 70)

    assert scan_line_width(str(tmp_path)) == ["docs/a.md:1: 81 columns, past 80"]


def test_an_unreadable_covered_file_draws_its_unread_line_and_the_others_are_judged(
        tmp_path, monkeypatch):
    for doc in ("docs/a.md", "docs/b.md"):
        write(tmp_path, doc, "Some prose " + "0" * 70)
    unreadable(monkeypatch, str(tmp_path / "docs/a.md"))

    assert scan_line_width(str(tmp_path)) == [
        "docs/a.md: could not be read, so its line width is unchecked",
        "docs/b.md:1: 81 columns, past 80"]
