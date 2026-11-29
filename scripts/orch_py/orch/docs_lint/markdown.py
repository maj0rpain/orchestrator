"""The docs linter's readers of Markdown and text files, the ones most rules
share: the Markdown section reader and its first-block form, the skill-file
listing, a skill file's frontmatter description and its body, the
numbered-step reader, the files-present reader and the whitespace-flattening
helper. Each reads as its counterpart in the bash linter docs_lint.sh was
read, through awk, grep, sed and tr: lines split on newlines alone, and
whitespace POSIX [[:space:]] unless a reader names its own."""
from __future__ import annotations

import glob
import os
import re
from typing import Iterable, List, Optional, Tuple

from orch.common import lines_of, read_bytes

# POSIX [[:space:]]: space, tab, newline, vertical tab, form feed and carriage
# return.
SPACE = " \t\n\v\f\r"
_HEADING = re.compile("(#+)[" + SPACE + "]")


_FLAT_RUN = re.compile("[ \t\n]+")


def file_text(path: str) -> str:
    """The text of the file at <path>, read through surrogateescape; empty
    when it cannot be read."""
    return read_bytes(path).decode("utf-8", "surrogateescape")


def file_lines(path: str) -> List[str]:
    """The lines of the file at <path>, read through surrogateescape; none
    when it cannot be read."""
    return lines_of(file_text(path))


def flat_text(text: str) -> str:
    """<text> on one line, every run of spaces, tabs and newlines collapsed to
    one space, as `tr -s ' \\t\\n'` flattens it: other whitespace is kept, and
    a final newline leaves a final space. A line list's text is each line
    followed by a newline."""
    return _FLAT_RUN.sub(" ", text)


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


def md_section_first_block(lines: List[str], heading: str) -> List[str]:
    """The lines of the first fenced code block in md_section's <heading>
    section, each with its leading whitespace stripped, so an indented block
    reads the same as a flush one; none when the section has no fence or the
    heading is absent."""
    block: Optional[List[str]] = None
    for line in md_section(lines, heading) or []:
        if line.lstrip(SPACE).startswith("```"):
            if block is not None:
                break
            block = []
        elif block is not None:
            block.append(line.lstrip(SPACE))
    return block or []


def step_section(path: str, step: str) -> str:
    """The section of the first "## <n>. <step>" heading of the file at
    <path> (trailing whitespace allowed), whatever number the step sits at,
    on one line as flat_text flattens its lines; "" when the file has no such
    heading or cannot be read."""
    lines = file_lines(path)
    shape = re.compile("## [0-9]+\\. " + re.escape(step) + "[" + SPACE + "]*")
    for line in lines:
        if shape.fullmatch(line):
            section = md_section(lines, line.rstrip(SPACE)) or []
            return flat_text("".join(text + "\n" for text in section))
    return ""


def skill_md_files(root: str) -> List[str]:
    """Every .md file directly in a <root>/skills/<name>/ directory, SKILL.md
    and reference files alike, each path under <root> as given, in byte order
    as the bash glob orders them under the C locale. It never descends into
    subdirectories or lists other files, so a file added beside a SKILL.md
    needs no registration."""
    matched = glob.glob(glob.escape(root) + "/skills/*/*.md")
    return sorted((path for path in matched if os.path.isfile(path)),
                  key=lambda path: path.encode("utf-8", "surrogateescape"))


def skill_description(path: str) -> str:
    """The description: lines of the frontmatter of the file at <path> - the
    lines between a `---` fence on line 1 and the next `---`, every line after
    line 1 when that fence never closes - joined by newlines; "" when it has
    no fence on line 1, no such line or cannot be read."""
    found: List[str] = []
    inside = False
    for number, line in enumerate(file_lines(path)):
        if number == 0 and line == "---":
            inside = True
        elif inside and line == "---":
            break
        elif inside and line.startswith("description:"):
            found.append(line)
    return "\n".join(found)


def skill_body(path: str) -> List[str]:
    """The lines of the file at <path> after its frontmatter: every line
    after the `---` fence closing a `---` fence on line 1, the whole file
    when line 1 is no fence, none when that fence never closes or the file
    cannot be read."""
    lines = file_lines(path)
    if not lines or lines[0] != "---":
        return lines
    rest = lines[1:]
    return rest[rest.index("---") + 1:] if "---" in rest else []


def files_present(root: str, paths: Iterable[str]) -> Tuple[List[str], List[str]]:
    """One "<path>: missing" finding line per path with no file under
    <root>, and the paths that are files there, both in <paths>' order."""
    missing: List[str] = []
    present: List[str] = []
    for path in paths:
        if os.path.isfile(root + "/" + path):
            present.append(path)
        else:
            missing.append(path + ": missing")
    return missing, present
