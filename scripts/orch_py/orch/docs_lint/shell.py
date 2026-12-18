"""The docs linter's width rule: no covered line is past 80 columns."""
from __future__ import annotations

import os
from typing import List

from orch import width

# The finding a rule's bytes become, as the bash printed them.
_DECODE = ("utf-8", "surrogateescape")


def scan_line_width(root: str) -> List[str]:
    """"<file>:<line>: <length> columns, past 80" for each covered,
    non-exempt line under <root> longer than 80: orch.width's root scan, the
    one rule, whose CONTRIBUTING Develop paragraph states the width and the
    files it covers."""
    return [finding.decode(*_DECODE)
            for finding in width.root_findings(os.path.realpath(root))]
