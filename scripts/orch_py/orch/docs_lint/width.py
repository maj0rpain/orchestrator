"""The docs linter's width rule: no covered line is past 80 columns."""
from __future__ import annotations

import os
from typing import List

from orch import width
from orch.common import read_bytes_opt
from orch.docs_lint.markdown import judge_files

# The finding a rule's bytes become, as the bash printed them.
_DECODE = ("utf-8", "surrogateescape")


def scan_line_width(root: str) -> List[str]:
    """"<file>:<line>: <length> columns, past 80" for each covered,
    non-exempt line under <root> longer than 80: orch.width's covered files
    in its order, each judged by its line_findings, the one rule, whose
    CONTRIBUTING Develop paragraph states the width and the files it
    covers."""
    def judge(path: str, data: bytes) -> List[str]:
        return [finding.decode(*_DECODE)
                for finding in width.line_findings(os.fsencode(path), data)]

    top = os.path.realpath(root)
    paths = [os.fsdecode(rel) for rel in width.covered_files(top)]
    return judge_files(top, paths, "its line width", judge, reader=read_bytes_opt)
