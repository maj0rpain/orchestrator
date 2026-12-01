"""conftest's shared helpers, checked through their own calls."""
from __future__ import annotations

from conftest import foreign_imports, needs_stdlib_module_names


@needs_stdlib_module_names
def test_foreign_imports_names_only_the_files_importing_outside_the_standard_library_and_orch(
        tmp_path):
    foreign = tmp_path / "foreign.py"
    foreign.write_text("import json\nfrom pytest import mark\n")
    native = tmp_path / "native.py"
    native.write_text("import os.path\nfrom orch import width\nfrom . import sibling\n")

    assert foreign_imports([foreign, native]) == {"foreign.py": ["pytest"]}
