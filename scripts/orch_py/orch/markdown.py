"""The one markdown code-fence rule and what is built on it: the fence state
of each line (fenced), with its two states IN_FENCE and FENCE_DELIMITER, the
lines outside every fence (unfenced_lines), the opener of a fence still open
at the end (unclosed_fence), a fence opener's info string (fence_info), and
where a markdown file's frontmatter ends (frontmatter_end). The docs linter's
own orch.docs_lint.markdown reads its files on this rule."""
from __future__ import annotations

from collections import namedtuple

from orch.common import trim

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Iterable, Iterator, List, Optional, Sequence, Tuple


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


def fence_info(line: str) -> str:
    """The info string of the fence opener <line>, by the fence rule:
    the text after its run of backticks or tildes, trimmed, so "" for a bare
    run; "" for a line not shaped as an opener. It reads the line alone, so
    pass it only a line fenced marks FENCE_DELIMITER while no fence is open."""
    text, char, run = _fence_measure(line)
    return trim(text[run:]) if _opener_shaped(text, char, run) else ""


def frontmatter_end(lines: Sequence[str]) -> int:
    """Where the frontmatter of a markdown file of <lines> ends: the index of
    the "---" line closing it, len(lines) when none closes it, and 0 when
    line 1 is not "---", so the file has none."""
    if not lines or lines[0] != "---":
        return 0
    return next((i for i in range(1, len(lines)) if lines[i] == "---"), len(lines))
