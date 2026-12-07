"""The command walker the Bash hook (orch.hooks.bash_guard) reads, a module
of its own because its concept is the walker (#2085).

walk splits a command into parts - on `;`, `&&`, `||` and newlines, outside
single and double quotes and outside heredoc bodies; an unquoted `#` at a word
start (a line's start that no backslash continuation joined, the part's
start, or right after an unescaped blank or one of `;&|()`; the part, and so
its last character, carries over a line continuation) ends its line - and calls a test with each part, its unquoted text (the part with
every quoted span, quotes included, replaced by a space), its head and whether
it starts inside an open compound command. The head is the part's
text before its first unquoted single `|` (a `|&` counts as that `|`; the head
holds neither), or the whole part when it holds none, also across a
trailing-`|` line continuation.

The walker carries the open compounds across its part splits (#3049): they
open at `{`, `(`, `if`, `while`, `until`, `for`, `select` and `case` and close
at `}`, `)`, `fi`, `done` and `esac`, each closing only the innermost compound
and only as its own closer; a reserved word counts only in command position,
an unquoted `(` or `)` anywhere. A rare input it mis-reads (a `)` inside a
parameter expansion) errs either way. An accepted false negative: a command
substitution or array literal spread over several lines keeps its inner lines
inside an open `(`, so a reader on them is not judged (`x=$(` newline `cat`
newline `)`). Another: a `#` right after a command substitution's `)`
(`echo $(date)#tag; pgrep x`) is read as a comment, though bash keeps it in the
word; the walker does not tell that `)` from a subshell's, and orch.shell_code's
scanner reads it the same way.

A heredoc delimiter follows bash's word rule (the whole shell word after `<<`
or `<<-`, quotes removed), and a `<<` inside arithmetic - while the depth
carried across parts (each one's `((` minus `))`, stopped at 0 at a split)
plus the current part's count is above 0 - is a shift and opens no heredoc.

This is a faithful port of the bash walker, character by character: it is not
built on shlex, which knows no heredocs or compound commands and would change
which commands the hook denies. No external command.
"""
from __future__ import annotations

import re
from typing import Callable

from orch.common import SPACE, SPACE_CLASS

# The longest command walk scans; a longer one is not scanned (a false
# negative), to stay fast.
MAX_COMMAND = 8192

# bash's [[:blank:]].
BLANK = " \t"

# The characters before an unquoted `#` that make it start a comment: bash's
# word start, the same set as orch.shell_code's _COMMENT_AFTER.
_COMMENT_AFTER = BLANK + ";&|()"

# A test: (part, unquoted text, head, inside) to True, which ends the walk.
Test = Callable[[str, str, str, bool], bool]

# The run of characters each quoting state takes whole: unquoted, inside
# single quotes, inside double quotes.
_RUNS = {
    "": re.compile(r"""[^'"\\#;&|<]+"""),
    "'": re.compile(r"[^']+"),
    '"': re.compile(r'[^"\\]+'),
}
# A trailing lone `|`, which continues the pipeline on the next line.
_PIPE_AT_END = re.compile(r"\|" + SPACE_CLASS + r"*\Z")
# The characters of a word in the compound scan.
_WORD_RUN = re.compile(r"[^\\" + re.escape(SPACE) + r";&|<>()]+")

# The reserved words that open a compound, each with its letter on the open
# compounds; the closers, each with the letter it closes; the words after
# which the next word is in command position again.
_OPENERS = {"{": "{", "if": "i", "while": "l", "until": "l", "for": "l", "select": "l",
            "case": "c"}
_CLOSERS = {"}": "{", "fi": "i", "done": "l", "esac": "c"}
_COMMAND_POSITION = ("do", "then", "elif", "else", "!", "time")


def arith_count(text: str) -> int:
    """The count of `((` minus `))` in unquoted text <text>."""
    return text.count("((") - text.count("))")


def heredoc_word(text: str):
    """The heredoc delimiter at the start of <text> (the text after `<<`),
    read as bash's whole shell word: after `-` and blanks, unquoted
    characters other than blanks and `;&|<>()`, single- and double-quoted
    spans and backslash escapes, with quotes removed. A pair of the word and
    whether tabs are stripped (`<<-`), or None when no character forms a word
    (an empty quoted word is a word)."""
    strip = text[:1] == "-"
    if strip:
        text = text[1:]
    text = text.lstrip(BLANK)
    word = ""
    j = 0
    while j < len(text):
        ch = text[j]
        if ch in BLANK or ch in ";&|<>()":
            break
        if ch == "'":
            end = text.find("'", j + 1)
            if end < 0:
                word += text[j + 1:]
                j = len(text)
            else:
                word += text[j + 1:end]
                j = end + 1
        elif ch == '"':
            j += 1
            while j < len(text) and text[j] != '"':
                ch = text[j]
                if ch == "\\" and text[j + 1:j + 2] in ("\\", "$", "`", '"'):
                    j += 1
                    ch = text[j]
                word += ch
                j += 1
            j += 1
        elif ch == "\\":
            word += text[j + 1:j + 2]
            j += 2
        else:
            word += ch
            j += 1
    if j == 0:
        return None
    return word, strip


class _Compounds:
    """The open compounds, one letter per open compound - `{`, `(`, `i`
    (if), `l` (loop), `c` (case) - updated one part's unquoted text at a
    time."""

    def __init__(self):
        self.open = ""

    def scan(self, text: str) -> None:
        """Updates the open compounds with the unquoted text of one part. A
        part starts in command position; so does the word after `|`, `&`,
        `(`, `)` or a reserved word. An unquoted `(` or `)` counts wherever it
        stands."""
        self._word = ""
        self._command_position = True
        # The `function` keyword: 0, none pending; 1, seen, its name next; 2,
        # its name seen, so a `{` next opens the function body as a compound.
        self._function = 0
        k = 0
        while k < len(text):
            run = _WORD_RUN.match(text, k)
            if run:
                self._word += run.group()
                k = run.end()
                continue
            ch = text[k]
            if ch == "\\":
                self._word += text[k:k + 2]
                k += 2
                continue
            self._end_word()
            if ch == "(":
                self.open += "("
            elif ch == ")" and self.open.endswith("("):
                self.open = self.open[:-1]
            if ch in "()&|":
                self._command_position = True
                self._function = 0
            k += 1
        self._end_word()

    def _end_word(self) -> None:
        """Handles the finished word: a reserved word counts only in command
        position, opening or closing a compound."""
        if not self._word:
            return
        position, word = self._command_position, self._word
        self._word = ""
        self._command_position = False
        if self._function == 1:
            self._function = 2
            return
        if self._function == 2:
            self._function = 0
            if word == "{":
                self.open += "{"
                self._command_position = True
                return
        if not position:
            return
        if word in _OPENERS:
            self.open += _OPENERS[word]
            self._command_position = True
        elif word in _CLOSERS:
            if self.open.endswith(_CLOSERS[word]):
                self.open = self.open[:-1]
            self._command_position = True
        elif word in _COMMAND_POSITION:
            self._command_position = True
        elif word == "function":
            self._function = 1


class _Walk:
    """One walk's state: the part being read, its unquoted text and head,
    where the part's last backslash escape ended, the arithmetic depth and the
    open compounds carried across parts, and the quote and heredoc being
    read."""

    def __init__(self, test: Test):
        self.test = test
        self.part = ""
        self.unquoted = ""
        self.head = None
        self.escape_end = None
        self.arith = 0
        self.compounds = _Compounds()
        self.quote = ""

    def call(self) -> bool:
        """Calls the test with the part, its unquoted text, its head (the
        captured head when one was set, else the whole part) and whether it
        starts inside an open compound, the open compounds having been
        updated from the part just before the call; then clears the part and
        carries its arithmetic count into the depth, stopped at 0."""
        head = self.part if self.head is None else self.head
        self.head = None
        inside = bool(self.compounds.open)
        self.compounds.scan(self.unquoted)
        hit = self.test(self.part, self.unquoted, head, inside)
        self.arith = max(0, self.arith + arith_count(self.unquoted))
        self.part = self.unquoted = ""
        self.escape_end = None
        return hit

    def add(self, text: str) -> None:
        """Adds unquoted <text> to the part and its unquoted text."""
        self.part += text
        self.unquoted += text

    def comment_starts(self, line_start: bool) -> bool:
        """Whether an unquoted `#` read now starts a comment: it is at
        <line_start> (a line's first character, on a line no backslash
        continuation joined, since a newline ends a word), the part is empty,
        or its last character is in _COMMENT_AFTER and no backslash escape
        added it."""
        if line_start or not self.part:
            return True
        escaped = self.escape_end == len(self.part)
        return self.part[-1] in _COMMENT_AFTER and not escaped

    def run(self, command: str) -> bool:
        heredoc_end = None
        strip_tabs = False
        # Whether the line before ended in a backslash continuation, which
        # joins this line to it with no word break.
        joined = False
        for line in command.split("\n"):
            if heredoc_end is not None:
                if strip_tabs:
                    line = line.lstrip("\t")
                if line == heredoc_end:
                    heredoc_end = None
                continue
            n = len(line)
            i = 0
            continued = False
            while i < n:
                run = _RUNS[self.quote].match(line, i)
                if run:
                    self.part += run.group()
                    if not self.quote:
                        self.unquoted += run.group()
                    i = run.end()
                    continue
                c = line[i]
                if self.quote:
                    if self.quote == '"' and c == "\\":
                        self.part += line[i:i + 2]
                        i += 2
                        continue
                    if c == self.quote:
                        self.quote = ""
                    self.part += c
                elif c in "'\"":
                    self.quote = c
                    self.part += c
                    self.unquoted += " "
                elif c == "\\":
                    if i + 1 >= n:
                        continued = True
                        i += 2
                        continue
                    self.add(line[i:i + 2])
                    self.escape_end = len(self.part)
                    i += 2
                    continue
                elif c == "#":
                    if self.comment_starts(i == 0 and not joined):
                        break
                    self.add(c)
                elif c == ";":
                    if self.call():
                        return True
                elif c in "&|":
                    if line[i + 1:i + 2] == c:
                        if self.call():
                            return True
                        i += 2
                        continue
                    if c == "|" and self.head is None:
                        self.head = self.part
                    self.add(c)
                elif c == "<":
                    if line.startswith("<<<", i):
                        self.add("<<<")
                        i += 3
                        continue
                    if not line.startswith("<<", i):
                        self.add(c)
                        i += 1
                        continue
                    if self.arith + arith_count(self.unquoted) <= 0:
                        found = heredoc_word(line[i + 2:])
                        if found is not None:
                            heredoc_end, strip_tabs = found
                    self.add("<<")
                    i += 2
                    continue
                else:
                    self.add(c)
                i += 1
            joined = continued
            if continued or (not self.quote and _PIPE_AT_END.search(self.part)):
                continue
            if not self.quote:
                if self.call():
                    return True
            else:
                self.part += "\n"
        return self.call()


def walk(command: str, test: Test) -> bool:
    """Walks <command>, calling <test> with each part, its unquoted text, its
    head and whether it starts inside an open compound command. The first
    part whose test returns True ends the walk, and walk returns True; else
    False. A command over MAX_COMMAND characters is not scanned."""
    if len(command) > MAX_COMMAND:
        return False
    return _Walk(test).run(command)
