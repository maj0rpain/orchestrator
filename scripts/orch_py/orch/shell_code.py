r"""shell_code: the rule of what counts as code in a shell file - its
top-level tracking, for the width rule, and its words view, for the docs
linter's early-exit-pipe rule: for each line of a shell file, whether it
starts outside any open quote, substitution, arithmetic or heredoc, and its
words view - its comment dropped, every quoted string, ${...} and quoted
heredoc body line collapsed to a q and a closing backtick to a space, the code
inside $(...) within double quotes and unquoted heredocs still read, and a
line continuing one that ends in a backslash prefixed with "q ". No code view.

It carries the quoting stack across lines - single quotes, $'...', double
quotes, ${...}, $(...), backticks - line continuation, heredocs (quoted or
not, <<-, several on one line) and the arithmetic frame, and starts fresh at
each file's first line: each call to top_level or words is one file. Lines are
bytes, read a byte at a time, as under LC_ALL=C. An unescaped $$ is the PID,
read as one token that opens nothing, so a $', $(, $(( or ${ opens only on an
odd run of unescaped $: $$' opens a plain quote, $$$' an ANSI-C quote.

A heredoc's delimiter is read as bash reads it: one shell word after << or <<-
and any blanks, a run of characters other than blanks and ; & | < > ( ),
single-quoted spans, double-quoted spans and backslash-escaped characters; its
terminator line is that word with its quotes and escaping backslashes removed,
and a word with any quoting makes a quoted heredoc. A << inside arithmetic is
a shift and opens no heredoc: the arithmetic frame is its own, apart from the
$( frame, opened by $(( wherever $( is read as code, or by an unquoted
adjacent ((, and closed by its matching )); $( ( and ( ( stay a substitution
and a subshell, and let x=1<<n is still a heredoc.

Backtick text ends at its first unescaped backtick, as bash ends it, whatever
is open inside it: while a backtick frame is anywhere on the stack, a backtick
read in any frame opened inside the innermost backtick frame - a quote, ${...},
$(...), arithmetic - closes every frame back to and including that backtick
frame, each writing to the words view what its own close writes. In every
frame in backtick text, a single quote included, \` and \\ close nothing, as
bash's backtick-end scan pairs them; in a single quote a backslash before any
other character is text, so \' still closes it. Backslash removal in backtick
text is not applied. While a backtick frame is on the stack, a # comment ends
at the next unescaped backtick on its line, which then ends the backtick text,
or at the line's end when none follows; and a << queues no heredoc and reads
no delimiter word: it is written as << in the words view, and what follows it
is read as code.
"""
from __future__ import annotations

import re
from typing import Iterable, List, NamedTuple

# The frames of the quoting stack.
CODE = b"N"          # the bottom frame: code
SINGLE = b"S"        # '...'
ANSI = b"E"          # $'...'
DOUBLE = b"D"        # "..."
HEREDOC = b"H"       # an unquoted heredoc body line
PARAM = b"P"         # ${...}
SUBST = b"C"         # $(...)
ARITH = b"A"         # $((...)) or ((...))
BACKTICK = b"B"      # `...`

# The characters before a # that make it start a comment.
_COMMENT_AFTER = b" \t;&|()"
# The characters that end an unquoted heredoc delimiter.
_DELIMITER_END = b" \t;&|<>()"
# The characters a backslash escapes inside a double-quoted delimiter; `in`
# finds the empty slice too, so a backslash ending the line is one.
_DQ_ESCAPED = b"\\$`\""
# The characters a backslash pairs with in a single quote in backtick text.
_BACKTICK_ESCAPED = (b"`", b"\\")
# Fast-path chunk scanners for plain runs within each frame kind.
_RUN_SINGLE = re.compile(b"[^'\\\\`]+")
_RUN_ANSI = re.compile(b"[^\\\\'`]+")
_RUN_QUOTED = re.compile(b'[^\\\\$`"\'{}]+')
_RUN_CODE = re.compile(b'[^\\\\#$\'"()`<]+')


def _backtick_after(line: bytes, i: int) -> int:
    """The index of the first unescaped backtick in <line> from index <i>, a
    backslash pairing with the character after it, or -1 when none follows."""
    n = len(line)
    while i < n:
        c = line[i:i + 1]
        if c == b"`":
            return i
        i += 2 if c == b"\\" else 1
    return -1


class _QueuedHeredoc(NamedTuple):
    """A heredoc queued by its <<, its body still to come."""

    word: bytes    # its terminator word
    quoted: bool   # whether its delimiter had any quoting
    strip: bool    # whether it is <<-
    depth: int     # the quoting stack's depth at its <<


class _Scanner:
    """The scanner's state across one file's lines."""

    def __init__(self) -> None:
        self.stack: List[bytes] = [CODE]
        self.depth: List[int] = [0]
        self.heredocs: List[_QueuedHeredoc] = []
        self.current = 0      # the 1-based queued heredoc being read, 0 none
        self.prev = b""       # the character before a continuation backslash
        # Whether the last code line ended in a continuation backslash; a
        # heredoc body line is no code line and sets it to False, the value
        # it always holds there.
        self.cont = False
        self.out = bytearray()  # the words view of the line being scanned
        self.words = b""      # the last line's words view

    def push(self, frame: bytes) -> None:
        self.stack.append(frame)
        self.depth.append(0)

    def pop(self) -> None:
        self.stack.pop()
        self.depth.pop()

    def in_backtick_text(self) -> bool:
        """Whether a backtick frame is anywhere on the stack."""
        return BACKTICK in self.stack

    def close(self) -> None:
        """Pops the top frame, writing what its close writes to the words
        view: a space for a backtick, a q for a quote and for a ${...} outside
        a double quote or heredoc, and nothing for a $(...) or arithmetic, whose
        callers write the parentheses they read."""
        frame = self.stack[-1]
        self.pop()
        if frame == BACKTICK:
            self.out += b" "
        elif frame in (SINGLE, ANSI, DOUBLE) or (
                frame == PARAM and self.stack[-1] not in (DOUBLE, HEREDOC)):
            self.out += b"q"

    def end_backtick(self) -> None:
        """Ends the innermost backtick text at an unescaped backtick, as bash
        does: closes every frame opened inside it, then the backtick frame."""
        while self.stack[-1] != BACKTICK:
            self.close()
        self.close()

    def open_subst(self, line: bytes, i: int) -> int:
        """Opens the $(( or $( at index i, adding it to the words view;
        returns the index of its last character."""
        if line[i:i + 3] == b"$((":
            self.push(ARITH)
            self.out += b"$(("
            return i + 2
        self.push(SUBST)
        self.out += b"$("
        return i + 1

    def heredoc(self, line: bytes, i: int) -> int:
        """Reads the heredoc opened by the << at index i, queueing it when it
        has a delimiter word; returns the index the scan resumes after."""
        n = len(line)
        j = i + 2
        strip = line[j:j + 1] == b"-"
        if strip:
            j += 1
        while line[j:j + 1] in (b" ", b"\t"):
            j += 1
        word = b""
        quoted = False
        k = j
        while k < n:
            dc = line[k:k + 1]
            if dc == b"'":
                quoted = True
                k += 1
                while k < n and line[k:k + 1] != b"'":
                    word += line[k:k + 1]
                    k += 1
            elif dc == b'"':
                quoted = True
                k += 1
                while k < n and line[k:k + 1] != b'"':
                    if line[k:k + 1] == b"\\" and line[k + 1:k + 2] in _DQ_ESCAPED:
                        k += 1
                    word += line[k:k + 1]
                    k += 1
            elif dc == b"\\":
                quoted = True
                k += 1
                word += line[k:k + 1]
            elif dc in _DELIMITER_END:
                break
            else:
                word += dc
            k += 1
        if k > j:
            self.heredocs.append(_QueuedHeredoc(word, quoted, strip, len(self.stack)))
            return k - 1
        return i + 1

    def scan(self, line: bytes) -> None:
        """Walks <line> from the stack's state, building its words view in
        self.out: a comment ends the walk, unless a backtick ending the
        backtick text it is in follows it, a heredoc opened on it is queued,
        and a continuation backslash in code sets self.cont and keeps the
        character before it."""
        n = len(line)
        prev = self.prev
        self.prev = b""
        self.out = bytearray()
        out = self.out
        i = 0
        while i < n:
            m = self.stack[-1]
            if m == SINGLE:
                run = _RUN_SINGLE.match(line, i)
                if run:
                    i = run.end()
                    prev = line[i - 1:i]
                    continue
                c = line[i:i + 1]
                if c == b"'":
                    self.close()
                elif c == b"`" and self.in_backtick_text():
                    self.end_backtick()
                elif (c == b"\\" and line[i + 1:i + 2] in _BACKTICK_ESCAPED
                        and self.in_backtick_text()):
                    # bash's backtick-end scan pairs \` and \\
                    i += 1
                prev = c
                i += 1
                continue
            if m == ANSI:
                run = _RUN_ANSI.match(line, i)
                if run:
                    i = run.end()
                    prev = line[i - 1:i]
                    continue
                c = line[i:i + 1]
                if c == b"\\":
                    i += 1
                elif c == b"'":
                    self.close()
                elif c == b"`" and self.in_backtick_text():
                    self.end_backtick()
                prev = c
                i += 1
                continue
            if m in (DOUBLE, HEREDOC, PARAM):
                run = _RUN_QUOTED.match(line, i)
                if run:
                    i = run.end()
                    prev = line[i - 1:i]
                    continue
                c = line[i:i + 1]
                c2 = line[i:i + 2]
                if c == b"\\":
                    i += 1
                elif c2 == b"$$":
                    # the PID: its second $ opens nothing
                    i += 1
                elif c2 == b"$(":
                    i = self.open_subst(line, i)
                elif c2 == b"${":
                    self.push(PARAM)
                    i += 1
                elif c == b"`" and self.in_backtick_text():
                    self.end_backtick()
                elif c == b"`":
                    self.push(BACKTICK)
                    out += b"`"
                elif m == DOUBLE and c == b'"':
                    self.close()
                elif m == PARAM and c == b'"':
                    self.push(DOUBLE)
                elif m == PARAM and c == b"'" and self.stack[-2] != DOUBLE:
                    self.push(SINGLE)
                elif m == PARAM and c == b"{":
                    self.depth[-1] += 1
                elif m == PARAM and c == b"}":
                    if self.depth[-1]:
                        self.depth[-1] -= 1
                    else:
                        self.close()
                prev = c
                i += 1
                continue
            run = _RUN_CODE.match(line, i)
            if run:
                chunk = run.group()
                out += chunk
                i = run.end()
                prev = chunk[-1:]
                continue
            c = line[i:i + 1]
            c2 = line[i:i + 2]
            if c == b"\\":
                # code: the bottom frame, a $(...), an arithmetic or a backtick
                if i == n - 1:
                    self.prev = prev
                    self.cont = True
                else:
                    out += b"qq"
                i += 1
            elif c == b"#" and (prev == b"" or prev in _COMMENT_AFTER):
                end = _backtick_after(line, i + 1) if self.in_backtick_text() else -1
                if end < 0:
                    return
                # the comment ends at that backtick, which ends the text
                i = end
                continue
            elif c2 == b"$$":
                # the PID, kept in the words view: its second $ opens nothing
                out += c2
                i += 1
            elif c2 == b"$'":
                self.push(ANSI)
                i += 1
            elif c == b"'":
                self.push(SINGLE)
            elif c == b'"':
                self.push(DOUBLE)
            elif c2 == b"$(":
                i = self.open_subst(line, i)
            elif c2 == b"((" and m != ARITH:
                self.push(ARITH)
                out += b"(("
                i += 1
            elif c2 == b"${":
                self.push(PARAM)
                i += 1
            elif c == b"`" and self.in_backtick_text():
                self.end_backtick()
            elif c == b"`":
                self.push(BACKTICK)
                out += b"`"
            elif m == ARITH and c == b"(":
                self.depth[-1] += 1
                out += c
            elif m == ARITH and c == b")":
                if self.depth[-1]:
                    self.depth[-1] -= 1
                    out += c
                elif c2 == b"))":
                    self.close()
                    out += c2
                    i += 1
                else:
                    self.close()
                    out += c
            elif m == SUBST and c == b"(":
                self.depth[-1] += 1
                out += c
            elif m == SUBST and c == b")":
                if self.depth[-1]:
                    self.depth[-1] -= 1
                else:
                    self.close()
                out += c
            elif line[i:i + 3] == b"<<<":
                out += b"<<<"
                i += 2
            elif c2 == b"<<" and self.in_backtick_text():
                # no heredoc: what follows is read as code
                out += c2
                i += 1
            elif c2 == b"<<" and m != ARITH:
                i = self.heredoc(line, i)
                out += b"q"
            else:
                out += c
            prev = c
            i += 1

    def command_line_ended(self) -> bool:
        """Whether the code line just scanned ended the command line holding
        the first queued heredoc's <<, so the queued bodies start on the next
        line: it did not end in a continuation, and its stack is no deeper
        than at that <<."""
        return not self.cont and len(self.stack) <= self.heredocs[0].depth

    def step(self, line: bytes) -> bool:
        """<line>'s top-level flag, stepping the state past it and leaving
        its words view in self.words. The queued heredocs' bodies start on the
        line after the one that ends the first one's <<'s command line, so a
        continuation, or a quote or substitution opened after the << and left
        open, delays them."""
        if self.current:
            self.words = b"q"
            heredoc = self.heredocs[self.current - 1]
            end = line.lstrip(b"\t") if heredoc.strip else line
            if end == heredoc.word:
                self.current = self.current + 1 if self.current < len(self.heredocs) else 0
                if not self.current:
                    self.heredocs = []
            elif not heredoc.quoted:
                # The body line is scanned for its $(...) and backticks, then
                # the stack and the heredoc queue are put back and the
                # previous character cleared: a << inside them ends with the
                # line, as bash reads it.
                base = len(self.stack)
                queued = len(self.heredocs)
                self.push(HEREDOC)
                self.scan(line)
                del self.stack[base:], self.depth[base:]
                del self.heredocs[queued:]
                self.prev = b""
                # A body starts only after a line that ended with no
                # continuation, so the flag is False on every body line; a
                # trailing \ inside the body's substitutions continues nothing.
                self.cont = False
                self.words = bytes(self.out)
            return False
        top = len(self.stack) == 1
        lead = b"q " if self.cont else b""
        self.cont = False
        self.scan(line)
        self.words = lead + bytes(self.out)
        if self.heredocs and not self.current and self.command_line_ended():
            self.current = 1
        return top


def top_level(lines: Iterable[bytes]) -> List[bool]:
    """Each of one file's <lines>' top-level flag: True when the line starts
    outside any open quote, substitution, arithmetic or heredoc."""
    scanner = _Scanner()
    return [scanner.step(line) for line in lines]


def words(lines: Iterable[bytes]) -> List[bytes]:
    """Each of one file's <lines>' words view: its comment dropped, every
    quoted string, ${...} and quoted heredoc body line a q, a closing backtick
    a space, the code inside $(...) still read, and a line continuing one that
    ends in \\ prefixed with "q "."""
    scanner = _Scanner()
    views: List[bytes] = []
    for line in lines:
        scanner.step(line)
        views.append(scanner.words)
    return views

