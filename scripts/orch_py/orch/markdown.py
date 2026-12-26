"""The one markdown code-fence rule and what is built on it: the fence state
of each line (fenced), with its two states IN_FENCE and FENCE_DELIMITER, the
lines outside every fence (unfenced_lines), the opener of a fence still open
at the end (unclosed_fence), the line that closes it (fence_closer), a text
with that line added where it needs one (fence_closed), that text as it
follows a label (after_label), a fence opener's info string (fence_info), the
section readers (below), and where a markdown file's frontmatter ends
(frontmatter_end). The docs linter's own orch.docs_lint.markdown reads its
files on this rule.

The section readers find the sections of a text by its headings, a line in a
code fence never one, each line's one trailing CR dropped, so a CRLF text
reads as its LF twin. They keep two end rules, which differ on purpose:
- sections_of, with its readers heading_section and section_body, answers
  every `## ` heading's Section from one parse. A section ends only at the
  next `## ` heading, so a `# ` line inside it is part of its body.
- section_spans answers where each section under one `#` or `##` heading
  starts and ends. A section ends at the next `#` or `##` heading.

And the two writers of text others chose, as code that no backtick in it can
end: code_span and code_block."""
from __future__ import annotations

import re
from collections import namedtuple

from orch.common import lines_of, trim, without_cr

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Dict, Iterable, Iterator, List, Mapping, Optional, Sequence, Tuple


def _run_of(text: str, char: str) -> int:
    """How many times <char> repeats at the start of <text>."""
    return len(text) - len(text.lstrip(char)) if char else 0


# fenced's states for a line inside a fence and for a fence delimiter line;
# a line outside every fence is 0.
IN_FENCE = 1
FENCE_DELIMITER = 2


def _fence_measure(line: str) -> Tuple[str, str, int]:
    """One line as the fence rule measures it: the line with its CR and
    trailing blanks dropped and at most three spaces of indent stripped, its
    first character, and how long that character's leading run is."""
    text = line.rstrip(" \t\r")
    indent = _run_of(text, " ")
    if indent <= 3:
        text = text[indent:]
    char = text[:1]
    return text, char, _run_of(text, char)


def _opener_shaped(text: str, char: str, run: int) -> bool:
    """Whether a measured line <text>, of first character <char> and leading
    run <run>, is shaped as a fence opener: a run of at least three tildes,
    whatever follows it, or of at least three backticks with no backtick in
    the text after the run, as CommonMark refuses a backtick in a backtick
    fence's info string."""
    if run < 3:
        return False
    return char == "~" or (char == "`" and "`" not in text[run:])


def fenced(lines: Iterable[str]) -> List[int]:
    """The one markdown code-fence rule, over <lines> in order: for each,
    FENCE_DELIMITER (2) for a fence delimiter line (opening or closing),
    IN_FENCE (1) for a line inside a fence and 0 otherwise. A fence opens on
    a line whose first non-space character, after at most three spaces of
    indent, starts a run of at least three backticks or tildes, unless the
    run is of backticks and the rest of the line holds a backtick: such a
    line, as "```make test``` runs.", is text. The fence closes only on a
    line that, with the same indent allowance, is a bare run of the same
    character at least as long. Each line's CR and trailing blanks are
    ignored."""
    states = []
    append = states.append
    fence_char = ""
    fence_len = 0
    for line in lines:
        if fence_char:
            # A closer must begin with 0-3 spaces followed by fence_char.
            if fence_char not in line[:4]:
                append(IN_FENCE)
                continue
            text, char, run = _fence_measure(line)
            if char == fence_char and run >= fence_len and run == len(text):
                fence_char = ""
                append(FENCE_DELIMITER)
            else:
                append(IN_FENCE)
        else:
            # An opener must contain at least three backticks or tildes.
            if "```" not in line and "~~~" not in line:
                append(0)
                continue
            text, char, run = _fence_measure(line)
            if _opener_shaped(text, char, run):
                fence_char, fence_len = char, run
                append(FENCE_DELIMITER)
            else:
                append(0)
    return states


def unfenced_lines(lines: List[str]) -> Iterator[Tuple[int, str]]:
    """(line number, line) for each of <lines> outside a fenced code block,
    by the fenced rule - neither a fence delimiter nor inside a fence -
    numbered from 1: the only lines a heading search reads as headings."""
    for number, (line, state) in enumerate(zip(lines, fenced(lines)), 1):
        if state == 0:
            yield number, line


# A fence's opening line: its number counted from 1, its indent in spaces
# (0 to 3), its fence character and how many times that repeats. A
# collections.namedtuple, since this module keeps typing unloaded at run time.
FenceOpener = namedtuple("FenceOpener", ("number", "indent", "char", "run"))


def unclosed_fence(lines: Sequence[str]) -> Optional[FenceOpener]:
    """The opener of the fence still open at the end of <lines>, by the
    fenced rule, or None when no fence is open there."""
    delimiters = [index for index, state in enumerate(fenced(lines))
                  if state == FENCE_DELIMITER]
    # Delimiter lines alternate opener and closer, so an even count leaves
    # every fence closed, and an odd one ends on the open fence's opener.
    if len(delimiters) % 2 == 0:
        return None
    index = delimiters[-1]
    _, char, run = _fence_measure(lines[index])
    return FenceOpener(index + 1, _run_of(lines[index], " "), char, run)


def fence_closer(lines: Sequence[str]) -> str:
    """The line that closes the fence still open at the end of <lines>, with
    no line end: its opener's indent, then the opener's character repeated its
    run length; "" when no fence is open there. fence_closed adds it to a
    text; a writer that holds a list of lines writes it itself."""
    opener = unclosed_fence(lines)
    if opener is None:
        return ""
    return " " * opener.indent + opener.char * opener.run


def fence_closed(text: str) -> str:
    """<text> with the fence still open at its end closed: fence_closer's
    line added on a line of its own, with no line end after it; <text>
    unchanged when no fence is open there. A writer putting lines of its own
    after text it was given passes that text through this first, so its lines
    are outside every fence."""
    closing_line = fence_closer(text.split("\n"))
    if not closing_line:
        return text
    line_end = "" if text.endswith("\n") else "\n"
    return text + line_end + closing_line


def after_label(text: str) -> str:
    """<text>, closed by fence_closed, as a writer puts it straight after a
    label: after a space, on the label's line, or, when <text> begins with a
    code fence, after a blank line, so the fence's opener stays one."""
    begins_with_fence = fenced(text.split("\n"))[0] == FENCE_DELIMITER
    gap = "\n\n" if begins_with_fence else " "
    return gap + fence_closed(text)


def fence_info(line: str) -> str:
    """The info string of the fence opener <line>, by the fence rule:
    the text after its run of backticks or tildes, trimmed, so "" for a bare
    run; "" for a line not shaped as an opener. It reads the line alone, so
    pass it only a line fenced marks FENCE_DELIMITER while no fence is open."""
    text, char, run = _fence_measure(line)
    return trim(text[run:]) if _opener_shaped(text, char, run) else ""


# One `## ` heading of a text, as sections_of reads it: how many times it
# stands outside any code fence, and the body lines of every such occurrence,
# in order. A collections.namedtuple, as FenceOpener is.
Section = namedtuple("Section", ("count", "body"))


def sections_of(text: str) -> Dict[str, Section]:
    """The one parser of a text into headed sections: <text> split into lines
    once, one trailing CR dropped from each, fence-scanned once, and each
    unfenced `## ` heading line mapped to its Section. A body runs up to the
    next unfenced `## ` heading, so a `# ` line is body, where section_spans
    ends a section at it; a line in a code fence never opens or closes one,
    and inside an open one it is body."""
    lines = [without_cr(line) for line in lines_of(text)]
    counts: Dict[str, int] = {}
    bodies: Dict[str, List[str]] = {}
    body: Optional[List[str]] = None
    for line, fence in zip(lines, fenced(lines)):
        if not fence and line.startswith("## "):
            counts[line] = counts.get(line, 0) + 1
            body = bodies.setdefault(line, [])
        elif body is not None:
            body.append(line)
    return {heading: Section(counts[heading], bodies[heading]) for heading in counts}


def heading_section(sections: Mapping[str, Section], heading: str) -> Section:
    """The Section of <heading> in the parse <sections>: none, with no body,
    when the heading does not stand in it."""
    return sections.get(heading, Section(0, []))


def section_body(text: str, heading: str) -> List[str]:
    """The lines of <text> under the `## ` line exactly <heading>, up to the
    next `## ` heading - every such section, in order, when the heading
    stands more than once. A thin reader over sections_of, so each line's
    one trailing CR is dropped."""
    return heading_section(sections_of(text), heading).body


def _ends_span(line: str) -> bool:
    """Whether <line> is a `#` or `##` heading: the hashes alone, or followed
    by a space or a tab."""
    return line in ("#", "##") or line.startswith(("# ", "#\t", "## ", "##\t"))


def section_spans(lines: Sequence[str], heading: str) -> List[Tuple[int, int]]:
    """Where each section under <heading> starts and ends in <lines>: one
    (start, end) for each line that is exactly <heading> outside a code
    fence, in order, so lines[start:end] is the section with its heading
    line. <heading> is a whole `#` or `##` heading line, as `## Ticket`; a
    deeper one is not supported.

    A section ends at the next `#` or `##` heading outside a fence, a bare
    `#` or `##` and <heading> itself included, or at the end of <lines>.
    sections_of beside it ends one only at a `## ` heading, and the docs
    linter's md_section (orch.docs_lint.markdown) at a heading of the same or
    a higher level. Each line is read with one trailing CR dropped."""
    read = [without_cr(line) for line in lines]
    bounds = [number - 1 for number, line in unfenced_lines(read) if _ends_span(line)]
    bounds.append(len(read))
    return [(start, end) for start, end in zip(bounds, bounds[1:]) if read[start] == heading]


def frontmatter_end(lines: Sequence[str]) -> int:
    """Where the frontmatter of a markdown file of <lines> ends: the index of
    the "---" line closing it, len(lines) when none closes it, and 0 when
    line 1 is not "---", so the file has none."""
    if not lines or lines[0] != "---":
        return 0
    return next((i for i in range(1, len(lines)) if lines[i] == "---"), len(lines))


def _longest_backticks(text: str) -> int:
    """How long the longest run of backticks in <text> is."""
    return max(map(len, re.findall("`+", text)), default=0)


def code_span(text: str) -> str:
    """<text> as inline code on one line, so that nothing in it is read as
    markdown or @mentions anybody."""
    line = " ".join(text.split())
    ticks = "`" * (_longest_backticks(line) + 1)
    pad = " " if line.startswith("`") or line.endswith("`") else ""
    return ticks + pad + line + pad + ticks


def code_block(lines: Sequence[str], info: str = "") -> str:
    """<lines> as a code block that none of them can close, its opener's info
    string <info>."""
    text = "".join(line + "\n" for line in lines)
    fence = "`" * max(3, _longest_backticks(text) + 1)
    return "%s%s\n%s%s" % (fence, info, text, fence)
