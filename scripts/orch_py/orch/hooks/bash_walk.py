"""The command walker the Bash hook (orch.hooks.bash_guard) reads, a module
of its own because its concept is the walker (#2085).

walk splits a command into parts - on `;`, `&&`, `||` and newlines, outside
single, double and ANSI-C (`$'...'`) quotes and outside heredoc bodies, whose
substitution code joins the part holding the `<<` (see below); an unquoted
`#` at a word start (a line's start that no backslash continuation joined,
the part's start, or right after an unescaped blank or one of `;&|()`; the
part, and so its last character, carries over a line continuation) ends its
line, save in unquoted backtick text, where it ends at the next unescaped
backtick on its line (see the end rule below) - and calls a test with each
part, its unquoted text (the part with every quoted span, `$'...'` included,
quotes included, replaced by a space - the `$` before a `$'...'` stays -
except that the text of a command substitution inside double quotes or in an
unquoted heredoc body is kept as code, as bash runs it), its head and whether
it starts inside an open compound command.
The head is the part's text before its first unquoted single `|` (a `|&`
counts as that `|`; the head holds neither), or the whole part when it holds
none, also across a trailing-`|` line continuation.

An unquoted `'` in code (in no frame, a `$(` frame or a backtick frame) opens
an ANSI-C quote when the run of `$` ending the part, counted from the end of
its last backslash escape, has odd length: bash pairs `$$` as the PID, and an
escaped `$` is literal, so outside backtick text (see below) `$$'` and `\\$'`
open a plain single quote and `\\$$'` an ANSI-C one. Inside it a backslash
takes the next character, the newline at a line's end included, and an
unescaped `'` closes it, as does a backtick in backtick text (see the end rule
below); no substitution opens in it, as bash runs none in ANSI-C text. Inside
double quotes and in an unquoted heredoc body `$'` is plain text.

Backtick text - a backtick frame, unquoted backtick text (read in no frame
while the part's unquoted text holds an odd count of unescaped backticks, a
closing backtick of text an earlier part opened aside (see below), an
unquoted backtick being plain text and no frame) and any frame opened in
either, a `$(` frame in a quote included - is read after bash's backslash
removal, which drops a backslash before `$` or `\\`, and before `"` in a
backtick frame inside double quotes (not one inside a `$(` frame or a heredoc
body), before the inner command is parsed (#5680); the innermost backtick
frame open, else unquoted backtick text, decides which characters. The
character after a dropped backslash is read as if it stood there unescaped,
and the dropped backslash stays out of the unquoted text, so in backtick text
`\\$'` opens an ANSI-C quote, `\\\\$'` a plain single quote, `\\\\'` none,
and `\\\\(` is an escaped `(`, and in a backtick frame inside double quotes
`\\"` opens or closes a double quote of the inner command. A `\\`` keeps its
reading as an escape, its text read as code.
Backtick text ends at its first unescaped backtick, as bash ends it whatever
is open inside it (#5798). For this end rule and the `\\`` and `\\\\` rule
below, backtick text also takes in unquoted backtick text an earlier part
opened, up to its closing backtick, though that text still gets no backslash
removal (see the false negative below). A backtick read in any frame opened
in backtick text closes every frame back to and including the innermost
backtick frame, or, with none open, every frame, being then the closing
backtick of the unquoted backtick text. So a quote or `$(` left open there closes at that
backtick, and the code after it is read as after any closed backtick text. A
`\\`` or `\\\\` there closes nothing, in every frame, a single quote included,
as bash's backtick-end scan pairs them; in a single quote a backslash before
any other character is text, so `\\'` still closes it.
A `#` comment and a `<<` read in unquoted backtick text, plain or carried,
are read under the end rule too (#5846). The comment ends at the next
unescaped backtick on its line, a `\\`` or `\\\\` in it closing nothing, as
bash's backtick-end scan ignores `#`; that backtick then ends the text,
counted or clearing the carried flag. With no backtick after it the comment
ends its line. A `<<` there queues no heredoc: it is plain text, as it is
inside every frame, so the lines after it are read as code up to the backtick
that ends the text, and the code after that backtick as after any closed
backtick text. An accepted false deny: such a line holding a pgrep or pkill
command word is denied, though bash reads it as heredoc text (`x=` backtick
`cat <<E` newline `pkill x` newline `E` backtick), beside the false deny for a
heredoc body inside a substitution below.
An accepted false negative: a `;`, `&&`, `||` or newline inside unquoted
backtick text splits the part, and the next part reads the text up to the
closing backtick with no backslash removal, so there a `\\\\'` is an escaped
backslash and a quote that hides the code after it up to that backtick,
though bash removes a backslash and runs that code (`x=` backtick
`:; echo \\\\'; pkill x` backtick). That closing backtick is not counted, so
the text after it is read as after any closed backtick text.

An unescaped backtick inside double quotes, `${...}` included, opens a
substitution frame, save in backtick text, where it ends that text (see the end
rule above), and so does a `$(` (and so a `$((`) there when the run of `$`
ending the part, counted as for `$'` from the end of its last backslash escape,
has odd length with that `$(`'s own `$` counted: `"$$("` is the PID and plain
text, while `"$$$("` and `"\\$$("` open a frame. A `$(` frame is closed by its
matching `)` and a backtick frame by its next unescaped backtick, after which
the double quote resumes (#5077), while a frame opened in backtick text closes
by the end rule above; a `)` that ends a case pattern - one that follows a word
on its line while a `case` is the innermost open compound - closes no frame. A
compound opened inside a frame and still open when the frame closes closes with
it. The frame's characters go into the unquoted text, its backticks as `$( `
and ` ) ` and each newline as `;`, while a quoted span inside it is replaced by
a space, its own substitutions walked in turn. A frame splits no part, and
inside it `#`, `<<` and `|` are plain characters, so a heredoc body or a
comment inside a substitution inside double quotes or an unquoted heredoc body
(see below) is read as code: an accepted false deny, beside the one for a
`<<` in unquoted backtick text above. Two accepted false
negatives beside it. A `)` in such a comment or heredoc body closes the frame
early, so the double quote or the heredoc body text resumes and the code after
it reads as quoted text or body text (`echo "$(echo a # )` newline
`pgrep x)"`). And a `case` in command position there - a body line starting
`case`, or one after a `;` in a comment - makes a later `)` that follows a word
on its line end a case pattern, so the frame stays open and the rest of the
command can be read inside it (`x="$(a # b; case c in d)"` newline `pgrep x`).

The walker carries the open compounds across its part splits (#3049): they
open at `{`, `(`, `if`, `while`, `until`, `for`, `select` and `case` and close
at `}`, `)`, `fi`, `done` and `esac`, each closing only the innermost compound
and only as its own closer; a reserved word counts only in command position,
an unquoted `(` or `)` anywhere. A substitution's `)` - closing a `(` right
after `$`, `<` or `>`, so a backtick frame's too - leaves the next word out of
command position, as bash reads it an argument. A rare input it mis-reads (a `)` inside a
parameter expansion) errs either way. An accepted false negative: a command
substitution or array literal spread over several lines keeps its inner lines
inside an open `(`, so a reader on them is not judged (`x=$(` newline `cat`
newline `)`). Another: a `#` right after a command substitution's `)`
(`echo $(date)#tag; pgrep x`) is read as a comment, though bash keeps it in the
word; the comment check, which tests only the part's last character against
the characters a comment may follow, does not tell that `)` from a subshell's,
and orch.shell_code's scanner reads it the same way.

A heredoc delimiter follows bash's word rule (the whole shell word after `<<`
or `<<-`, quotes removed), and a `<<` inside arithmetic - while the depth
carried across parts (each one's `((` minus `))`, stopped at 0 at a split)
plus the current part's count is above 0 - is a shift and opens no heredoc.
A `<<` in unquoted backtick text queues no heredoc either: it is plain text,
read under the end rule (see above).
Every heredoc a line opens is queued in order, with its own word, `<<-` flag
and quotedness (a word holding any `'`, `"` or `\\` is quoted), and their
bodies are read in turn from the line after the one that ends the `<<`'s
command line, each by its own rule (#5133).
Each body line is matched against the current heredoc's terminator before it
is read: after `<<-` strips the tabs of its first physical line and, in an
unquoted body, after each physical line ending in an unescaped backslash is
joined to the next, as bash joins them. A quoted body is skipped whole, as
bash expands nothing in it. An unquoted body is read like double-quoted text
in which `"` is a plain character: a backslash escapes, and a `$(` (whose `$`
ends an odd run of `$`, as inside double quotes) or backtick opens a
substitution frame, its code kept as a double-quoted substitution's is, each
newline in it written as `;`; the frame carries across body lines, and the
terminator closes any frame still open. Body text outside a substitution stays
out of the unquoted text, so no body line is ever a part or a head. The body's
code joins the unquoted text of the part holding the `<<`, never its text, so
that part's test call waits for its last body's terminator, and every later
part of its line is held with it, so the test calls keep their order on the
line; each part's open-compound and arithmetic bookkeeping is still done at its
split. A trailing `|` carries the part past the terminator: the body starts on
the next line, as bash starts it there. A backslash continuation, or a quote or
double-quoted substitution opened after the `<<` and still open at the line's
end, delays the body instead, until the `<<`'s command line ends - the first
line that ends unjoined with no frame open - so the lines between are read as
code of the part holding the `<<`, as bash runs them. An unquoted `$(` or
backtick delays nothing: it is no frame (its `(` is an open compound, a
backtick plain text), so after a `<<` line that ends inside one opened after
the `<<` the body starts on the next line, though bash reads it only after the
substitution closes - an accepted false negative, beside the multi-line command
substitution one above. The walk's end is the terminator of every body still
open, as bash reads end-of-file.

The walker began as a port of the bash walker, character by character, and
now also reads double-quoted substitutions (#5077) and unquoted heredoc
bodies' substitutions (#5133) as code, and ANSI-C quotes (#5481) as quoted
text. It is not built on
shlex, which knows no heredocs or compound commands and would change which
commands the hook denies. No external command.
"""
from __future__ import annotations

import re
from collections import namedtuple

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Callable

from orch.common import SPACE

# The longest command walk scans; a longer one is not scanned (a false
# negative), to stay fast.
MAX_COMMAND = 8192

# bash's [[:blank:]].
BLANK = " \t"

# The characters before an unquoted `#` that make it start a comment: bash's
# word start, the same set as orch.shell_code's _COMMENT_AFTER.
_COMMENT_AFTER = BLANK + ";&|()"
# A comment in unquoted backtick text, up to the next unescaped backtick on its
# line or the line's end: a `\`` or `\\` in it closes nothing, as bash's
# backtick-end scan pairs them (see read_comment).
_BACKTICK_TEXT_COMMENT = re.compile(r"(?:[^\\`]|\\[\\`]?)*")

# A test: (part, unquoted text, head, inside) to True, which ends the walk.
if TYPE_CHECKING:
    Test = Callable[[str, str, str, bool], bool]
else:
    Test = object

# The single- and double-quote frame kinds: a single- or double-quoted span,
# whose characters stay out of the unquoted text.
_QUOTES = ("'", '"')
# The characters that open a quote frame when read unquoted, a `$'...'` one
# included (see quote_kind).
_QUOTE_OPENERS = frozenset(("'", '"'))
# The ANSI-C quote frame: a `$'...'` span, opened by a `'` after a run of `$`
# of odd length, counted from the end of the part's last backslash escape (see
# the module docstring), in which a backslash escapes and an unescaped `'`
# closes it, as does a backtick in backtick text (see end_backtick_text). Its
# characters stay out of the unquoted text too.
_ANSI_C = "$'"
# The substitution frames, opened inside double quotes: a `(` for a `$(` and
# for each `(` inside it, a backtick for a backtick substitution. Their
# characters are code, kept in the unquoted text.
_PAREN = "("
_BACKTICK = "`"
# A backtick frame's opener and closer in the unquoted text: a `$(`, which the
# open compounds read as a substitution's, padded so neither joins a
# neighbouring parenthesis into a `((` or `))`, which reads as arithmetic.
_BACKTICK_OPENER = "$( "
_BACKTICK_CLOSER = " ) "
# What a frame opened inside backtick text writes to the unquoted text when the
# backtick ending that text closes it (see end_backtick_text): a `(` frame a
# closer padded as the backtick frame's is, so no two closers join into a
# `))`; a quote frame nothing.
_FORCED_CLOSER = {_PAREN: _BACKTICK_CLOSER}
# The frame an unquoted heredoc body is read in: text, read like double-quoted
# text except that `"` is a plain character, which no character closes.
_BODY = "<<"
# The frames whose characters stay out of the unquoted text.
_TEXT_FRAMES = frozenset(_QUOTES + (_ANSI_C, _BODY))
# The character that closes each text frame, by kind: None for a heredoc body,
# which no character closes.
_TEXT_CLOSER = {"'": "'", '"': '"', _ANSI_C: "'", _BODY: None}
# The text frames in which a backslash escapes the character after it.
_ESCAPING = frozenset(('"', _ANSI_C, _BODY))
# The text frames in which a `$(` or backtick opens a substitution frame,
# save a backtick in backtick text, which ends it (see end_backtick_text).
_SUBSTITUTING = frozenset(('"', _BODY))
# The characters before which bash removes a backslash in backtick text before
# it parses the inner command: `$` and `\` in any backtick text, and `"` too
# in a backtick frame inside double quotes. bash removes one before a backtick
# as well, but a "\`" keeps its reading as an escape here: no poll hides in it,
# as the poll deny splits words on backticks.
_REMOVAL_TARGETS = "$\\"
_REMOVAL_TARGETS_IN_QUOTES = _REMOVAL_TARGETS + '"'

# The run of characters each frame takes whole: unquoted (no frame), inside
# single quotes, inside double quotes, inside ANSI-C quotes, inside a `$(`,
# inside backticks and in an unquoted heredoc body. Every frame's run but the
# unquoted one stops at a backtick and at a backslash, a single or ANSI-C
# quote's included, so the per-character readers decide whether a backtick in
# backtick text ends that text and whether a backslash escapes (see
# end_backtick_text); outside backtick text a single quote takes both as text.
_RUNS = {
    "": re.compile(r"""[^'"\\#;&|<]+"""),
    "'": re.compile(r"[^'\\`]+"),
    '"': re.compile(r'[^"\\$`]+'),
    _ANSI_C: re.compile(r"[^\\'`]+"),
    _PAREN: re.compile(r"""[^'"\\`()]+"""),
    _BACKTICK: re.compile(r"""[^'"\\`]+"""),
    _BODY: re.compile(r"[^\\$`]+"),
}

# The reserved words that open a compound, each with its letter on the open
# compounds; the closers, each with the letter it closes; the words after
# which the next word is in command position again.
_OPENERS = {"{": "{", "if": "i", "while": "l", "until": "l", "for": "l", "select": "l",
            "case": "c"}
_CLOSERS = {"}": "{", "fi": "i", "done": "l", "esac": "c"}
_COMMAND_POSITION = ("do", "then", "elif", "else", "!", "time")
# A substitution's `(` on the open compounds, and the characters right before
# a `(` that make it one: `$(` (and so `$((`), `<(` and `>(`.
_SUBSTITUTION = "$"
_SUBSTITUTION_AFTER = ("$", "<", ">")
# Characters that cannot appear in a word in the compound scan.
_COMPOUND_TOKEN = re.compile(
    r"([^\\" + re.escape(SPACE) + r";&|<>()]+)|(\\.)|([()&|;])|([" + re.escape(SPACE) + r"<>]+)"
)
_COMMAND_POSITION_SET = frozenset(_COMMAND_POSITION)
_SUBSTITUTION_AFTER_SET = frozenset(_SUBSTITUTION_AFTER)
_RUN_MATCH = {key: pattern.match for key, pattern in _RUNS.items()}
# The characters a case pattern's `)` never directly follows, blanks aside:
# a separator (a newline inside a substitution is written as `;`) or a
# parenthesis, after which no pattern word stands.
_NOT_A_PATTERN = ";&|()"


def arith_count(text: str) -> int:
    """The count of `((` minus `))` in unquoted text <text>."""
    return text.count("((") - text.count("))")


def heredoc_word(text: str):
    """The heredoc delimiter at the start of <text> (the text after `<<`),
    read as bash's whole shell word: after `-` and blanks, unquoted
    characters other than blanks and `;&|<>()`, single- and double-quoted
    spans and backslash escapes, with quotes removed. A triple of the word,
    whether tabs are stripped (`<<-`) and whether the delimiter is quoted
    (holds any `'`, `"` or `\\`, so bash expands nothing in the body), or None
    when no character forms a word (an empty quoted word is a word)."""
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
    quoted = any(ch in text[:j] for ch in "'\"\\")
    return word, strip, quoted


class _Compounds:
    """The open compounds, one letter per open compound - `{`, `(`, `$` (a
    substitution's `(`), `i` (if), `l` (loop), `c` (case) - updated from a part's unquoted text in
    slices of any length: each scan reads on from where the last one
    stopped, its last word still being read, so a part read in slices reads
    as one scan of it would; end_part ends the part."""

    def __init__(self):
        self.open = ""
        self._word = ""
        self._command_position = True
        # The last character of the part scanned so far, "" at its start.
        self._last = ""
        # The `function` keyword: 0, none pending; 1, seen, its name next; 2,
        # its name seen, so a `{` next opens the function body as a compound.
        self._function = 0

    def scan(self, text: str) -> None:
        """Updates the open compounds with <text>, the next slice of a part's
        unquoted text, leaving its last word still being read. A part starts
        in command position; so does the word after `|`, `&`, `;`, `(`, `)`
        or a reserved word (the walker splits parts on `;`, so an unescaped
        one comes only from a substitution walked inside double quotes),
        except after a substitution's `)`, which leaves the next word out of
        command position. An unquoted `(` or `)` counts wherever it stands."""
        if not text:
            return
        cmd_pos = self._command_position
        func = self._function
        # When not in command position and not after `function`, only the
        # operator characters ()&|; can change open compounds or restore
        # command position; plain argument text needs no tokenisation.
        if (not cmd_pos and func == 0 and "(" not in text and ")" not in text
                and "&" not in text and "|" not in text and ";" not in text):
            if self._word:
                if any(ch in text for ch in SPACE + "<>"):
                    self._word = ""
            self._last = text[-1]
            return
        word = self._word
        open_c = self.open
        last = self._last
        openers = _OPENERS
        closers = _CLOSERS
        cmd_words = _COMMAND_POSITION_SET
        subst_after = _SUBSTITUTION_AFTER_SET
        for match in _COMPOUND_TOKEN.finditer(text):
            w = match.group(1)
            if w is not None:
                word += w
                continue
            esc = match.group(2)
            if esc is not None:
                word += esc
                continue
            if word:
                pos = cmd_pos
                w_done = word
                word = ""
                cmd_pos = False
                if func == 1:
                    func = 2
                elif func == 2:
                    func = 0
                    if w_done == "{":
                        open_c += "{"
                        cmd_pos = True
                elif pos:
                    if w_done in openers:
                        open_c += openers[w_done]
                        cmd_pos = True
                    elif w_done in closers:
                        if open_c.endswith(closers[w_done]):
                            open_c = open_c[:-1]
                        cmd_pos = True
                    elif w_done in cmd_words:
                        cmd_pos = True
                    elif w_done == "function":
                        func = 1
            op = match.group(3)
            if op is not None:
                k = match.start()
                before = text[k - 1] if k else last
                closes_sub = op == ")" and open_c.endswith(_SUBSTITUTION)
                if op == "(":
                    open_c += _SUBSTITUTION if before in subst_after else "("
                elif op == ")" and open_c[-1:] in ("(", _SUBSTITUTION):
                    open_c = open_c[:-1]
                cmd_pos = not closes_sub
                func = 0
        # A trailing lone backslash without a following character is kept as
        # part of the word, matching the original text[k:k + 2] slice.
        if text[-1] == "\\" and (len(text) == 1 or text[-2] != "\\"):
            last_match_end = 0
            for m in _COMPOUND_TOKEN.finditer(text):
                last_match_end = m.end()
            if last_match_end < len(text):
                word += text[last_match_end:]
        self._word = word
        self.open = open_c
        self._command_position = cmd_pos
        self._function = func
        self._last = text[-1]

    def end_part(self) -> None:
        """Ends a part: handles its last word, and puts the next part's first
        word in command position."""
        self.end_word()
        self._command_position = True
        self._last = ""
        self._function = 0

    def end_word(self) -> None:
        """Handles the word being read as finished: a reserved word counts
        only in command position, opening or closing a compound."""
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

    def depth(self) -> int:
        """The count of open compounds."""
        return len(self.open)

    def close_to(self, depth: int) -> None:
        """Closes every compound opened past <depth>. It only closes them:
        the caller ends the word being read first, so a reserved word that
        word holds counts before they close."""
        self.open = self.open[:depth]

    def in_case(self) -> bool:
        """Whether a `case` is the innermost open compound."""
        return self.open.endswith(_OPENERS["case"])


# A collections.namedtuple: `re` already loads `collections`, so the record
# adds no start time to the hook.
_Frame = namedtuple("_Frame", ("kind", "compounds_open", "is_text"))
_Frame.__doc__ = (
    """An open frame: its kind (`'`, `"`, _ANSI_C, `(`, a backtick or _BODY,
    "" for the frame that stands for none open), the count of open compounds
    once its opener was read (None for a text frame and for the frame that
    stands for none open) and whether it is a text frame - a quote, an ANSI-C
    quote or an unquoted heredoc body - whose characters stay out of the
    unquoted text."""
)


# The innermost frame when no frame is open.
_NO_FRAME = _Frame("", None, False)


class _Held:
    """A part's test call, held back while the bodies of the heredocs it opened
    are read, or while an earlier part's is held: the part, its unquoted text,
    to which each body's substitution code joins, its head, whether it starts
    inside an open compound, and the count of its bodies still open."""

    def __init__(self, part: str, unquoted: str, head: str, inside: bool):
        self.part = part
        self.unquoted = unquoted
        self.head = head
        self.inside = inside
        self.bodies = 0

    def call(self, test: Test) -> bool:
        """Calls <test> with the part, its unquoted text, its head and whether
        it starts inside an open compound."""
        return test(self.part, self.unquoted, self.head, self.inside)

    def open_body(self) -> None:
        """Counts one more of its heredoc bodies as open."""
        self.bodies += 1

    def end_body(self, code: str) -> None:
        """Ends one of its open heredoc bodies, joining the body's
        substitution <code> to its unquoted text."""
        self.unquoted += code
        self.bodies -= 1


class _Heredoc:
    """A heredoc opened on a line: its delimiter word, whether tabs are
    stripped (`<<-`), its body's reader (None for a quoted delimiter, whose
    body is skipped whole) and the held call of the part holding its `<<`,
    None until that part splits and attaches it."""

    def __init__(self, word: str, strip: bool, quoted: bool):
        self.word = word
        self.strip = strip
        self.reader = None if quoted else _Walk.body_reader()
        self.held = None

    def body_line(self, lines: list, k: int):
        """The body line starting at physical line <k> of <lines>, and the
        index after it: tabs stripped from its first physical line under
        `<<-`, then, in an unquoted body, each physical line ending in an
        unescaped backslash joined to the next, the backslash and newline
        removed, as bash joins them."""
        line = lines[k]
        if self.strip:
            line = line.lstrip("\t")
        k += 1
        while self.reader is not None and k < len(lines) and _continues(line):
            line = line[:-1] + lines[k]
            k += 1
        return line, k

    def read(self, line: str) -> None:
        """Reads body <line>, and the newline after it, in an unquoted body."""
        if self.reader is not None:
            self.reader.read_line(line)
            self.reader.newline()

    def code(self) -> str:
        """The body's substitution code, as unquoted text: "" for a quoted
        body."""
        return "" if self.reader is None else self.reader.unquoted

    def attach(self, held: _Held) -> None:
        """Makes <held> its held call, counting one more of <held>'s bodies as
        open, unless it already has one."""
        if self.held is None:
            self.held = held
            held.open_body()

    def end(self) -> str:
        """Ends its body: hands the body's substitution code to its held call
        and returns "", or returns the code while it has no held call."""
        if self.held is None:
            return self.code()
        self.held.end_body(self.code())
        return ""


def _ends_in_odd_run(text: str, char: str) -> bool:
    """Whether <text> ends in a run of <char> of odd length."""
    return (len(text) - len(text.rstrip(char))) % 2 == 1


def _continues(line: str) -> bool:
    """Whether <line> ends in an unescaped backslash, which joins the next
    line to it."""
    return _ends_in_odd_run(line, "\\")


# A collections.namedtuple, as _Frame is, so the record adds no start time to
# the hook.
_Escape = namedtuple("_Escape", ("length", "code", "dropped"))
_Escape.__doc__ = (
    """The escape a backslash starts: the count of characters of the line it
    takes, the code bash reads of them once backtick backslash removal has
    dropped its backslashes, and whether the removal drops the backslash
    alone, so it ends no escape."""
)


def _escape_at(line: str, i: int, removal_targets: str) -> _Escape:
    """The escape the backslash at <i> of <line> starts, in text where bash's
    backtick backslash removal drops a backslash before each character of
    <removal_targets> ("" outside backtick text)."""
    after = line[i + 1:i + 2]
    if not after or after not in removal_targets:
        # A plain escape pair.
        return _Escape(2, line[i:i + 2], False)
    if after != "\\":
        # The dropped backslash.
        return _Escape(1, "", True)
    following = line[i + 2:i + 4]
    if following[:1] in ("", "`") or following == "\\":
        # One that stands alone before a backtick or a line-ending backslash.
        return _Escape(2, "\\", False)
    if following[0] == "\\" and following[1] in removal_targets + "`":
        # One that escapes the next escape pair whole.
        return _Escape(4, following, False)
    # A dropped backslash leaving one that escapes the next character.
    return _Escape(3, "\\" + following[0], False)


class _Walk:
    """One walk's state: the part being read, its unquoted text and head, the
    substitution code of the heredoc bodies it opened that have ended, where
    the part's last backslash escape ended and the positions in the part of
    the backslashes backtick backslash removal dropped since, the count of
    unescaped backticks its unquoted text holds read in no frame or closing
    unquoted backtick text and whether the part starts inside unquoted
    backtick text an earlier part opened (see count_backticks), the
    arithmetic depth and the open compounds carried across parts, how much of
    the part's unquoted text the open compounds have read, whether the part
    starts inside an open compound, the frames open, innermost last - quotes,
    ANSI-C quotes, a body reader's heredoc body, and the substitutions inside
    double quotes or a body - each a _Frame, whether the line before ended in
    a backslash continuation, the heredocs opened whose bodies have not
    ended, in order, and the held test calls, in order."""

    def __init__(self, test: Test):
        self.test = test
        self.part = ""
        self.unquoted = ""
        self.head = None
        self.body_code = ""
        self.escape_end = None
        self.dropped_at = []
        self.backticks = 0
        self.backtick_carried = False
        self.arith = 0
        self.compounds = _Compounds()
        self.scanned = 0
        self.starts_inside = False
        self.frames = []
        self.joined = False
        self.heredocs = []
        self.held_calls = []

    @classmethod
    def body_reader(cls) -> _Walk:
        """A walker that reads an unquoted heredoc body line by line: it
        starts inside a _BODY frame, which no character closes, so it never
        splits a part or calls a test, and its unquoted text holds only the
        body's substitution code."""
        reader = cls(None)
        reader.open_frame(_BODY, "", " ")
        return reader

    def split(self) -> _Held:
        """Ends the part, returning its test call: the part, its unquoted text
        with the code of its ended bodies, its head (the captured head when
        one was set, else the whole part) and whether it starts inside an open
        compound, the open compounds having been updated from the whole part
        just before. Then clears the part and carries its arithmetic count
        into the depth, stopped at 0, and carries whether unquoted backtick
        text is still open into the next part."""
        head = self.part if self.head is None else self.head
        self.head = None
        self.scan()
        self.compounds.end_part()
        held = _Held(self.part, self.unquoted + self.body_code, head, self.starts_inside)
        self.starts_inside = self.compounds.depth() > 0
        self.arith = max(0, self.arith + arith_count(self.unquoted))
        self.part = self.unquoted = self.body_code = ""
        self.scanned = 0
        self.escape_end = None
        self.dropped_at.clear()
        self.backtick_carried = self.backtick_carried or self.backticks % 2 == 1
        self.backticks = 0
        return held

    def call(self) -> bool:
        """Ends the part and calls the test with it, unless the part opened a
        heredoc whose body is still to be read or a call before it is held,
        in which case the call is held too; True when the test ended the
        walk."""
        held = self.split()
        for heredoc in self.heredocs:
            heredoc.attach(held)
        if held.bodies or self.held_calls:
            self.held_calls.append(held)
            return False
        return held.call(self.test)

    def end_body(self, heredoc: _Heredoc) -> bool:
        """Ends <heredoc>'s body: its substitution code joins the unquoted
        text of the part holding its `<<`, or, when that part has not split
        yet, the body code it splits with. Then every held call that is now
        complete, with every call before it, is made in order - none when the
        part has not split, since no part has split since its `<<`. True when
        a test ended the walk."""
        self.body_code += heredoc.end()
        while self.held_calls and not self.held_calls[0].bodies:
            if self.held_calls.pop(0).call(self.test):
                return True
        return False

    def newline(self) -> None:
        """Adds a newline read inside an open frame: inside a substitution, a
        separator, written as `;` so the whole substitution reads as one line
        of code."""
        self.part += "\n"
        if not self.frames[-1].is_text:
            self.unquoted += ";"

    def scan(self) -> None:
        """Updates the open compounds with the part's unquoted text added
        since the last scan."""
        self.compounds.scan(self.unquoted[self.scanned:])
        self.scanned = len(self.unquoted)

    def finish_word(self) -> None:
        """Updates the open compounds with the part's unquoted text added
        since the last scan, then ends the word being read."""
        self.scan()
        self.compounds.end_word()

    def add(self, text: str) -> None:
        """Adds unquoted <text> to the part and its unquoted text."""
        self.part += text
        self.unquoted += text

    def take_escape(self, line: str, i: int) -> _Escape:
        """Adds to the part what the backslash at <i> of <line> takes, as
        _escape_at says under the removal targets read now, and returns that
        escape: a dropped backslash, which backtick backslash removal drops,
        has its position recorded; any other escape ends the part's last
        escape, clearing the positions recorded before it."""
        escape = _escape_at(line, i, self.removal_targets())
        start = len(self.part)
        self.part += line[i:i + escape.length]
        if escape.dropped:
            self.dropped_at.append(start)
        else:
            self.end_escape()
        return escape

    def end_escape(self) -> None:
        """Ends the part's last escape where the part now ends, clearing the
        positions of the dropped backslashes recorded before it."""
        self.escape_end = len(self.part)
        self.dropped_at.clear()

    def open_frame(self, kind: str, text: str, code: str) -> None:
        """Opens a frame of <kind>, adding its opener <text> to the part and
        <code> to the unquoted text. Unless it is a text frame, the frame
        holds the count of open compounds once the opener is read, scanned
        before the frame is built."""
        self.part += text
        self.unquoted += code
        is_text = kind in _TEXT_FRAMES
        compounds_open = None
        if not is_text:
            self.scan()
            compounds_open = self.compounds.depth()
        self.frames.append(_Frame(kind, compounds_open, is_text))

    def close_frame(self, text: str, code: str) -> None:
        """Closes the innermost frame, adding its closer <text> to the part
        and <code> to the unquoted text. A compound opened inside a frame that
        is not a text frame and still open closes with it, so none outlives a
        substitution: a compound bash runs inside one closes there, and one
        left open is prose read as code (a heredoc body or a comment)."""
        frame = self.frames.pop()
        if not frame.is_text:
            self.finish_word()
            self.compounds.close_to(frame.compounds_open)
        self.part += text
        self.unquoted += code

    def read_quoted(self, line: str, i: int, kind: str) -> int:
        """Reads the character at <i> of <line> that no run took inside the
        innermost frame, a text frame of <kind>, and returns the index after
        what it took: a backslash inside double or ANSI-C quotes or a heredoc
        body, with what _escape_at says it takes, all but a dropped backslash
        ending the part's last escape; a backslash inside single quotes in
        backtick text with the backtick or backslash after it, as bash's
        backtick-end scan pairs them, so neither ends the text, the pair
        ending the part's last escape; the closing quote; a backtick in
        backtick text, which ends it (see end_backtick_text); a backtick
        inside double quotes or a heredoc body, or a `$(` there whose `$` ends
        a run of `$` of odd length (see dollar_run), which opens a
        substitution frame; or any other character, such as a `$` that opens
        none, or a backslash or backtick inside single quotes that none of
        these took."""
        c = line[i]
        if c == "\\" and kind in _ESCAPING:
            return i + self.take_escape(line, i).length
        if (c == "\\" and kind == "'" and line[i + 1:i + 2] in (_BACKTICK, "\\")
                and self.in_backtick_text()):
            self.part += line[i:i + 2]
            self.end_escape()
            return i + 2
        if c == _TEXT_CLOSER[kind]:
            self.close_frame(c, "")
        elif c == _BACKTICK and self.in_backtick_text():
            self.end_backtick_text(c)
        elif (kind in _SUBSTITUTING and line.startswith("$(", i)
              and self.dollar_run() % 2 == 0):
            self.open_frame(_PAREN, "$(", "$(")
            return i + 2
        elif kind in _SUBSTITUTING and c == _BACKTICK:
            self.open_frame(_BACKTICK, c, _BACKTICK_OPENER)
        else:
            self.part += c
        return i + 1

    def read_substitution(self, c: str, kind: str) -> None:
        """Reads <c>, a character that no run took inside the innermost frame,
        a substitution frame of <kind>: a backtick in backtick text ends it
        (see end_backtick_text), closing a backtick frame or a `$(` opened in
        that text, else opens a backtick frame inside a `$(`, written to the
        unquoted text as `$( `; a `(` inside a `(` frame opens another; a `)`
        closes a `(` frame, unless it ends a case pattern, the word before it
        finished first; any other character, a `(` or `)` in a backtick frame
        among them, is code."""
        if c == _BACKTICK and self.in_backtick_text():
            self.end_backtick_text(c)
        elif c == _BACKTICK:
            self.open_frame(_BACKTICK, c, _BACKTICK_OPENER)
        elif c == "(" and kind == _PAREN:
            self.open_frame(_PAREN, c, c)
        elif c == ")" and kind == _PAREN:
            self.finish_word()
            if self.ends_case_pattern():
                self.add(c)
            else:
                self.close_frame(c, c)
        else:
            self.add(c)

    def removal_targets(self) -> str:
        """The characters before which bash's backtick backslash removal
        drops a backslash read now, in backtick text or any frame opened in
        it, since bash removes them from the whole backtick text before it
        parses it. With a backtick frame open, by the innermost one:
        _REMOVAL_TARGETS_IN_QUOTES when quoted_backtick says it is inside
        double quotes, else _REMOVAL_TARGETS. With none open, _REMOVAL_TARGETS
        in unquoted backtick text - while the part's unquoted text holds an
        odd count of unescaped backticks, as count_backticks counts them, the
        text after a `<<` there included, as it queues no heredoc (see
        read_redirect), but not in text an earlier part opened - else "". A
        comment there takes none: its backslashes are text, and only a `\\``
        or `\\\\` in it is paired (see read_comment)."""
        k = self.backtick_frame()
        if k >= 0:
            return (_REMOVAL_TARGETS_IN_QUOTES if self.quoted_backtick(k)
                    else _REMOVAL_TARGETS)
        return _REMOVAL_TARGETS if self.backticks % 2 == 1 else ""

    def backtick_frame(self) -> int:
        """The index of the innermost open backtick frame, -1 when none is
        open."""
        for k in range(len(self.frames) - 1, -1, -1):
            if self.frames[k].kind == _BACKTICK:
                return k
        return -1

    def in_backtick_text(self) -> bool:
        """Whether a character read now is in backtick text: a backtick frame
        is open, or unquoted backtick text is - the part's unquoted text holds
        an odd count of unescaped backticks, as count_backticks counts them,
        or the part starts inside text an earlier part opened and its closing
        backtick is still to come. A frame open with no backtick frame was
        opened in unquoted backtick text when it is open, since the count
        changes only in no frame."""
        return self.backtick_frame() >= 0 or self.backticks % 2 == 1 or self.backtick_carried

    def end_backtick_text(self, c: str) -> None:
        """Ends backtick text at <c>, an unescaped backtick read in it, as
        bash ends backtick text at its first unescaped backtick whatever is
        open inside it: closes every frame opened inside the innermost
        backtick frame, each writing its _FORCED_CLOSER, then that frame,
        writing <c> to the part and _BACKTICK_CLOSER to the unquoted text.
        With no backtick frame open, it closes every frame, and <c> is the
        closing backtick of the unquoted backtick text, written and counted
        as count_backticks counts it."""
        k = self.backtick_frame()
        while len(self.frames) > k + 1:
            self.close_frame("", _FORCED_CLOSER.get(self.frames[-1].kind, ""))
        if k >= 0:
            self.close_frame(c, _BACKTICK_CLOSER)
        else:
            self.add(c)
            self.count_backticks(c)

    def count_backticks(self, text: str) -> None:
        """Counts the unescaped backticks of <text>, read in no frame or
        closing unquoted backtick text. When the part starts inside unquoted
        backtick text an earlier part opened, its first backtick closes that
        text and is not counted, so the text before it is read with no
        backslash removal and the text after it as after any closed backtick
        text."""
        count = text.count(_BACKTICK)
        if count and self.backtick_carried:
            self.backtick_carried = False
            count -= 1
        self.backticks += count

    def quoted_backtick(self, k: int) -> bool:
        """Whether the backtick frame at index <k> of the open frames is
        inside double quotes: the frame just outside it is a double-quote
        frame, not a `$(` frame or a heredoc body. <k> is a backtick frame's
        index, as backtick_frame returns it."""
        return k > 0 and self.frames[k - 1].kind == '"'

    def dollar_run(self) -> int:
        """The length of the run of `$` ending the part, counted from the end
        of its last backslash escape, since an escaped `$` is literal - the
        pair a backslash inside single quotes in backtick text takes among
        them (see read_quoted). bash pairs `$$` as the PID, so a `$` read
        next opens a construct only when this run is even (with it, odd),
        and a `'` after the run opens an ANSI-C quote only when the run is
        odd. The backslashes backtick backslash removal dropped are left out,
        as bash never reads them."""
        start = self.escape_end or 0
        dropped_at = self.dropped_at
        tail = self.part[start:]
        code = "".join(c for k, c in enumerate(tail, start) if k not in dropped_at)
        return len(code) - len(code.rstrip("$"))

    def quote_kind(self, c: str) -> str:
        """The kind of quote frame an unquoted quote <c> read now opens:
        _ANSI_C for a `'` after a run of `$` of odd length (see dollar_run);
        else <c>."""
        if c != "'":
            return c
        return _ANSI_C if self.dollar_run() % 2 else c

    def ends_case_pattern(self) -> bool:
        """Whether a `)` read now inside a `(` frame, the word before it
        finished, ends a case pattern rather than closing the frame: a `case`
        is the innermost open compound and the `)` follows a word on its
        line, since a pattern is never empty."""
        before = self.unquoted.rstrip(BLANK)
        follows_word = before != "" and before[-1] not in _NOT_A_PATTERN
        return follows_word and self.compounds.in_case()

    def comment_starts(self, line_start: bool) -> bool:
        """Whether an unquoted `#` read now starts a comment: it is at
        <line_start> (a line's first character, on a line no backslash
        continuation joined, since a newline ends a word), the part is empty,
        or its last character is in _COMMENT_AFTER and no backslash escape
        added it. The comment ends its line, save in unquoted backtick text,
        where it ends at the next unescaped backtick on its line, which ends
        that text (see read_comment)."""
        if line_start or not self.part:
            return True
        escaped = self.escape_end == len(self.part)
        return self.part[-1] in _COMMENT_AFTER and not escaped

    def read_comment(self, line: str, i: int) -> int:
        """Reads the comment that the unquoted `#` at <i> of <line> starts, and
        returns the index after it. In unquoted backtick text it ends at the
        next unescaped backtick on its line, as bash's backtick-end scan
        ignores `#` - a `\\`` or `\\\\` in it closes nothing - and that
        backtick ends the text (see end_backtick_text), counted or clearing
        the carried flag; the comment goes into the part, never the unquoted
        text. Else, or with no backtick after it, the comment ends its line,
        none of it read."""
        if self.in_backtick_text():
            end = _BACKTICK_TEXT_COMMENT.match(line, i).end()
            if end < len(line):
                self.part += line[i:end]
                self.end_backtick_text(_BACKTICK)
                return end + 1
        return len(line)

    def read_line(self, line: str) -> bool:
        """Reads physical <line> up to its end or a comment that ends it,
        splitting parts and queueing each heredoc it opens (see read_comment
        and read_redirect); True when a test ended the walk."""
        line_start = not self.joined
        continued = False
        run_match = _RUN_MATCH
        frames = self.frames
        no_frame = _NO_FRAME
        n = len(line)
        i = 0
        while i < n:
            kind, _, is_text = frames[-1] if frames else no_frame
            run = run_match[kind](line, i)
            if run:
                chunk = run.group()
                self.part += chunk
                if not is_text:
                    self.unquoted += chunk
                if not kind:
                    self.count_backticks(chunk)
                i = run.end()
                continue
            c = line[i]
            if is_text:
                i = self.read_quoted(line, i, kind)
                continue
            if c in _QUOTE_OPENERS:
                self.open_frame(self.quote_kind(c), c, " ")
            elif c == "\\":
                if i + 1 >= n:
                    continued = True
                    break
                escape = self.take_escape(line, i)
                self.unquoted += escape.code
                i += escape.length
                continue
            elif kind:
                self.read_substitution(c, kind)
            elif c == "#":
                if self.comment_starts(i == 0 and line_start):
                    i = self.read_comment(line, i)
                    continue
                self.add(c)
            elif c == ";":
                if self.call():
                    return True
            elif c in "&|":
                if i + 1 < n and line[i + 1] == c:
                    if self.call():
                        return True
                    i += 2
                    continue
                if c == "|" and self.head is None:
                    self.head = self.part
                self.add(c)
            elif c == "<":
                i = self.read_redirect(line, i)
                continue
            else:
                self.add(c)
            i += 1
        self.joined = continued
        return False

    def read_redirect(self, line: str, i: int) -> int:
        """Reads the unquoted `<` at <i> of <line>, and returns the index after
        what it took: a `<<<`, a `<<`, which queues a heredoc unless it is a
        shift inside arithmetic or is read in unquoted backtick text, where it
        is plain text read under the end rule, so the lines after it are read
        as code up to the backtick that ends that text (see the module
        docstring), or a single `<`."""
        if line.startswith("<<<", i):
            self.add("<<<")
            return i + 3
        if not line.startswith("<<", i):
            self.add("<")
            return i + 1
        if self.arith + arith_count(self.unquoted) <= 0 and not self.in_backtick_text():
            found = heredoc_word(line[i + 2:])
            if found is not None:
                self.heredocs.append(_Heredoc(*found))
        self.add("<<")
        return i + 2

    def command_line_ended(self) -> bool:
        """Whether the line just read ended the command line holding the
        first queued heredoc's `<<`, so the queued bodies start on the next
        line: it ended unjoined and no frame is open."""
        return not self.joined and not self.frames

    def run(self, command: str) -> bool:
        """Walks <command> line by line. Once a line ends the command line
        holding the first queued heredoc's `<<`, the queued bodies are read in
        turn from the next line on, each line matched against the current
        heredoc's terminator before it is read; the walk's end is the
        terminator of every body still open. True when a test ended the
        walk."""
        lines = command.split("\n")
        k = 0
        bodies_started = False
        while k < len(lines):
            if self.heredocs and bodies_started:
                heredoc = self.heredocs[0]
                line, k = heredoc.body_line(lines, k)
                if line != heredoc.word:
                    heredoc.read(line)
                elif self.end_body(self.heredocs.pop(0)):
                    return True
                continue
            line = lines[k]
            k += 1
            if self.read_line(line):
                return True
            bodies_started = bool(self.heredocs) and self.command_line_ended()
            if self.joined or (not self.frames and self.part.rstrip(SPACE).endswith("|")):
                continue
            if self.frames:
                self.newline()
            elif self.call():
                return True
        while self.heredocs:
            if self.end_body(self.heredocs.pop(0)):
                return True
        return self.call()


def walk(command: str, test: Test) -> bool:
    """Walks <command>, calling <test> with each part, its unquoted text, its
    head and whether it starts inside an open compound command. The first
    part whose test returns True ends the walk, and walk returns True; else
    False. A command over MAX_COMMAND characters is not scanned."""
    if len(command) > MAX_COMMAND:
        return False
    return _Walk(test).run(command)
