"""The import graph the CI module's split (#4750) leaves: the pr noun's
module, and the review pass's module that loads it, each load in a fresh
interpreter without the review noun's module. Load time only: neither
module importing the review noun inside a function is left to review."""
import os
import subprocess
import sys

import pytest

import orch

# The orch package's parent directory, put first on a fresh interpreter's path.
PACKAGE_PARENT = os.path.dirname(os.path.dirname(os.path.abspath(orch.__file__)))

# Imports the module named argv[2] from the package under argv[1], then prints
# whether the review noun's module was loaded with it.
LOADS_REVIEW = """
import importlib, sys
sys.path.insert(0, sys.argv[1])
importlib.import_module(sys.argv[2])
print("orch.review" in sys.modules)
"""


@pytest.mark.parametrize("module", ["orch.pr", "orch.review_pass"])
def test_module_loads_without_the_review_noun(module):
    loaded = subprocess.run([sys.executable, "-I", "-c", LOADS_REVIEW, PACKAGE_PARENT, module],
                            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            universal_newlines=True, check=True)
    assert loaded.stdout == "False\n"
