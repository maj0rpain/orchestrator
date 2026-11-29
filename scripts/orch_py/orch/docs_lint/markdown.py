"""The docs linter's readers of Markdown and text files, each as the bash
linter's awk, grep and sed read them: lines split on newlines alone, and
whitespace POSIX [[:space:]]."""
from __future__ import annotations

import re
from typing import List, Optional

from orch.common import lines_of, read_bytes

# POSIX [[:space:]]: space, tab, newline, vertical tab, form feed and carriage
# return.
SPACE = " \t\n\v\f\r"
_HEADING = re.compile("(#+)[" + SPACE + "]")


def file_lines(path: str) -> List[str]:
    """The lines of the file at <path>, read through surrogateescape; none
    when it cannot be read."""
    return lines_of(read_bytes(path).decode("utf-8", "surrogateescape"))


def md_section(lines: List[str], heading: str) -> Optional[List[str]]:
    """The lines after the first line that is exactly <heading> (trailing
    whitespace allowed), up to the next heading of the same or higher level;
    None when the heading is absent, so a missing section is told apart from
    an empty one."""
    level = len(heading) - len(heading.lstrip("#"))
    section: Optional[List[str]] = None
    for line in lines:
        if section is not None:
            match = _HEADING.match(line)
            if match and len(match.group(1)) <= level:
                break
            section.append(line)
        elif line.rstrip(SPACE) == heading:
            section = []
    return section
