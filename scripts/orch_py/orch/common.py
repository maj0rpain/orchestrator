"""The primitives no concept owns: the `orch: ` message lines, the hint an
unescaped @@ line's refusal adds, the @@-line test and the trailing-CR drop the
@@ grammars read each line with, the plain-number tests every verb checks its
issue numbers with - any plain number, and one with no leading zero - a
plain number's canonical form, without its leading zeros, the decimal-number tests and the poll-knob check a waiting verb reads its knobs
with, the ASCII whitespace set bash's [:space:] names (SPACE) and its
regex character class (SPACE_CLASS), the whitespace trim over it, the word
split bash's read -r makes, the atomic file write, the plain file write and append, the surrogateescape
stdout and stderr writes, the lines printed to stdout, each ended by a
newline (lines_print), the file read as bash's
$(<file) gives it, the file's bytes, none when it cannot be read, the file's
text that dies `could not read <path>` when it exists but cannot be read, ""
when it is missing (read_or_die), and the one that dies the same way when
it is missing too (read_existing_or_die), the lines
of a text and of a file, the byte lines awk reads a file's records as and the
bytes its print writes them back as, the
markdown code-fence rule and the unfenced-line reader built on it
(unfenced_lines), where a markdown file's frontmatter ends
(frontmatter_end), the temporary file a comment is handed to gh from, the
words a list and
a state read as in a line, the orchestrator's directory name, the UTC stamp
a run directory is named with, the git exclude writer, the copy bash's cp
makes, the directory bash's mkdir -p makes, the removals bash's rm -f and
rm -rf make, the move of named files aside into a folder, every name
checked before the first move, as bash's move_files_aside made it (its bash
copy gone), the clean-tree refusal bash's require_clean_tree made (its bash
copy gone), the keys a git config scope holds, dying where git cannot read
it (config_scope_read_or_die), and one key's value, dying the same way
(config_value_or_die), the capture of a call's stderr and death
that bash's capture made, with the first-line quote bash's err_line made (its bash copy gone),
the status a call ends with that bash's subshell gives (subshell), a
JSON value as jq's tostring and string interpolation write it (jq_tostring),
jq's `.<key>` (jq_field) and the JqUnreadable it raises, jq's `//`
(jq_alternative) and the White_Space characters jq's regexes read \\s as
(JQ_WHITESPACE).

Every `orch: ` message a noun prints, but for the entry point's version check
(orch/__main__.py's require_python), goes through die or warn: die(message, 2) is the
exit-2 death, for a command that reserves exit 1 for a meaningful "no". Both flush stdout first, so a line printed ahead of
the message comes ahead of it, as bash's unbuffered output does. Both build
the line with message_line, which a message handed on rather than printed -
the gh adapter's rate-limit failure - uses alone.
"""
from __future__ import annotations

import os
import sys
import time

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import (Any, Callable, Dict, Iterable, Iterator, List, NoReturn, Optional, Sequence,
                        Tuple, Union)

# The directory every checkout keeps the orchestrator's own files in.
ORCH_DIR_NAME = ".orchestrator"
# The one format of a UTC timestamp the plugin writes: ISO-8601, to the
# second, as bash's `date -u +%Y-%m-%dT%H:%M:%SZ` prints it.
UTC_STAMP_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
# The directories the plugin writes to and keeps out of git status: its own,
# and .scratch/, where planning drafts land.
EXCLUDED_DIRS = (ORCH_DIR_NAME + "/", ".scratch/")

# What the refusal of an unescaped @@ line inside a block adds: how a body
# line starting with @@ is written. The breakdown draft grammar's parser and
# the spec review grammars' block reader both append it.
AT_LINE_ESCAPE_HINT = " - a body line starting with @@ is written \\@@"


def is_at_line(line: str) -> bool:
    """Whether <line> is an @@ line: `@@`, or `@@ ` and more."""
    return line == "@@" or line.startswith("@@ ")


def without_cr(line: str) -> str:
    """<line> with one trailing CR dropped, if it has one."""
    return line[:-1] if line.endswith("\r") else line


def first_line(text: str) -> str:
    """<text>'s first line, its trailing CR dropped; "" for empty text."""
    return without_cr(text.split("\n", 1)[0])


def die(message: str, code: int = 1) -> NoReturn:
    """Prints `orch: <message>` on stderr and exits with <code>."""
    warn(message)
    sys.exit(code)


def warn(message: str) -> None:
    """die's line on stderr, without the exit."""
    sys.stdout.flush()
    stderr_write(message_line(message))


def message_line(message: str) -> str:
    """The `orch: <message>` line die and warn print, newline included, for a
    caller that hands the line on rather than printing it."""
    return "orch: " + message + "\n"


def stdout_write(text: str) -> None:
    """Writes <text> to stdout, bytes read through surrogateescape going back
    as they were."""
    _stream_write(sys.stdout, text)


def stderr_write(text: str) -> None:
    """Writes <text> to stderr as stdout_write writes stdout."""
    _stream_write(sys.stderr, text)


def lines_print(lines: Sequence[str]) -> None:
    """<lines> on stdout, each ended by a newline - a verdict's, a
    classification's, a log's tail."""
    stdout_write("".join(line + "\n" for line in lines))


def _stream_write(stream, text: str) -> None:
    """Writes <text> to <stream> through its byte buffer, as UTF-8 with
    surrogateescape, after what its text layer holds; a stream with no
    buffer - a capture's StringIO - takes the text as it is."""
    buffer = getattr(stream, "buffer", None)
    if buffer is None:
        stream.write(text)
        return
    stream.flush()
    buffer.write(text.encode("utf-8", "surrogateescape"))
    buffer.flush()


def plain_number(text: str) -> bool:
    """Whether <text> is a plain number: one or more ASCII digits and nothing
    else."""
    return text.isdigit() and text.isascii()


def canonical_number(text: str) -> str:
    """The canonical form of <text>, a plain number: the same digits without
    leading zeros, "0" kept as "0". It never dies and never validates - call
    it only on text plain_number accepted.

    A number given as an argument, or read from an agent-written file, is
    compared as text with numbers from GitHub, flow state or an earlier run,
    which never carry leading zeros; so a caller replaces it with this form
    right after its plain_number guard, and "012" means issue 12."""
    return text.lstrip("0") or "0"


# bash's [:space:], the ASCII whitespace set: the characters trim drops.
SPACE = " \t\n\r\v\f"
# SPACE as one regex character class (identical to "[%s]" % re.escape(SPACE),
# spelled literally so importing orch.common does not pull in `re`).
SPACE_CLASS = "[\\ \\\t\\\n\\\r\\\x0b\\\x0c]"


def int_as_test_reads(text: str) -> Optional[int]:
    """<text> as bash's test reads an integer for -eq, -gt and -lt; None where
    test would refuse it ("integer expected"), as for an empty text, a word or
    a Python-only spelling such as `1_0`."""
    stripped = text.strip(SPACE)
    if not stripped:
        return None
    digits = stripped[1:] if stripped[0] in "+-" else stripped
    if not (digits.isdigit() and digits.isascii()):
        return None
    return int(stripped, 10)


def plain_positive_number(text: str) -> bool:
    """Whether <text> is a plain number (plain_number) with no leading
    zero."""
    return plain_number(text) and not text.startswith("0")


def is_positive_int(text: str) -> bool:
    """Whether <text> is a plain number (plain_number) above zero, leading
    zeros allowed, as bash's is_positive_int was."""
    return plain_number(text) and int(text) > 0


def trim(text: str) -> str:
    """<text> with leading and trailing whitespace removed."""
    return text.strip(SPACE)


# bash's default IFS, the characters `read` splits words on.
IFS = " \t\n"


def read_words(text: str, count: int) -> List[str]:
    """<text> split as bash's `read -r` splits a line into <count> names:
    a word each, separated by runs of spaces, tabs or newlines, the last name
    taking the rest, its trailing ones dropped. A name past the words is
    empty."""
    rest = text.strip(IFS)
    words = []
    for _ in range(count - 1):
        i = 0
        n = len(rest)
        while i < n and rest[i] not in IFS:
            i += 1
        words.append(rest[:i])
        rest = rest[i:].lstrip(IFS)
    words.append(rest)
    return words


def is_number(text: str) -> bool:
    """Whether <text> is a non-negative decimal number: digits with at most
    one point, and not the point alone."""
    if not text or not text.isascii():
        return False
    left, dot, right = text.partition(".")
    if not dot:
        return left.isdigit()
    if "." in right:
        return False
    return bool(left or right) and (not left or left.isdigit()) and (not right or right.isdigit())


def is_positive_number(text: str) -> bool:
    """Whether <text> is a number (is_number) above zero: some character of
    it neither a zero nor the point."""
    return is_number(text) and text.strip("0.") != ""


def require_poll_knobs(knobs: Sequence[Tuple[str, str]], code: int = 1) -> None:
    """Dies, exit <code> (2 where bash died through die2), unless every
    (name, value) of <knobs> holds a number and the last, the poll interval,
    one greater than zero, with the messages bash's require_poll_knobs gave: a
    non-number would make a poll loop's comparisons meaningless, and a zero
    interval would poll as fast as it can."""
    for name, value in knobs:
        if not is_number(value):
            die("%s is not a number: %s" % (name, value), code)
    name, value = knobs[-1]
    if not is_positive_number(value):
        die("%s must be greater than zero: %s" % (name, value), code)


def file_write(path: str, text: str, append: bool = False) -> None:
    """Writes <text> to <path>, or appends it when <append>, as UTF-8 with
    surrogateescape, so text read_raw read writes back byte for byte, its
    directory made first. An OSError is raised to the caller."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "ab" if append else "wb") as f:
        f.write(text.encode("utf-8", "surrogateescape"))


def file_write_atomic(path: str, text: str, make_directory: bool = True) -> bool:
    """Writes <text> to <path> through a temporary file beside it, renamed
    over it, its directory made first unless <make_directory> is False: a
    reader never sees half a file, and a failed write leaves the file as it
    was and no temporary file behind. Whether it succeeded - False, with
    <make_directory> False, when the directory is gone."""
    import tempfile

    directory = os.path.dirname(path) or "."
    try:
        if make_directory:
            os.makedirs(directory, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=os.path.basename(path) + ".", dir=directory)
    except OSError:
        return False
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(text.encode("utf-8", "surrogateescape"))
        os.replace(tmp, path)
    except OSError:
        rm_f(tmp)
        return False
    return True


# Active run-scoped file read caches (bytes, raw text, lines), populated only
# inside `with read_cache():` (e.g. a single docs_lint run). None otherwise, so
# normal commands never retain stale reads across mutations.
_READ_CACHE: Optional[Tuple[Dict[bytes, Optional[bytes]], Dict[bytes, Optional[str]],
                            Dict[bytes, List[str]]]] = None


class _ReadCacheContext:
    """Context manager enabling a run-scoped cache for read_bytes, read_raw and
    file_lines. Nested entries preserve the outer cache on exit."""

    def __init__(self) -> None:
        self._prev = None

    def __enter__(self) -> "_ReadCacheContext":
        global _READ_CACHE
        self._prev = _READ_CACHE
        _READ_CACHE = ({}, {}, {})
        return self

    def __exit__(self, *exc) -> None:
        global _READ_CACHE
        _READ_CACHE = self._prev


def read_cache() -> _ReadCacheContext:
    """Returns a context manager that caches read_bytes, read_raw and
    file_lines for the duration of a read-only scan."""
    return _ReadCacheContext()


def read_bytes_opt(path: Union[str, bytes]) -> Optional[bytes]:
    """The file's raw bytes, or None on OSError; cached when read_cache() is
    active."""
    cache = _READ_CACHE
    if cache is not None:
        key = os.fsencode(path)
        bytes_cache = cache[0]
        if key in bytes_cache:
            return bytes_cache[key]
        try:
            with open(path, "rb") as f:
                data: Optional[bytes] = f.read()
        except OSError:
            data = None
        bytes_cache[key] = data
        return data
    try:
        with open(path, "rb") as f:
            return f.read()
    except OSError:
        return None


def read_raw(path: str) -> Optional[str]:
    """The file's whole text, decoded as UTF-8 with surrogateescape so bytes
    that are not UTF-8 survive; None when it cannot be read."""
    cache = _READ_CACHE
    if cache is not None:
        key = os.fsencode(path)
        raw_cache = cache[1]
        if key in raw_cache:
            return raw_cache[key]
        data = read_bytes_opt(path)
        text = None if data is None else data.decode("utf-8", "surrogateescape")
        raw_cache[key] = text
        return text
    try:
        with open(path, "rb") as f:
            return f.read().decode("utf-8", "surrogateescape")
    except OSError:
        return None


def read_or_die(path: str) -> str:
    """The text of the file at <path> (read_raw); "" when it does not exist.
    Dies `could not read <path>` when it exists but cannot be read, so a
    caller never takes an unreadable record for none."""
    text = read_raw(path)
    if text is not None:
        return text
    if os.path.exists(path):
        die("could not read " + path)
    return ""


def read_existing_or_die(path: str, code: int = 1) -> str:
    """The text of the file at <path> (read_raw), which must exist: unlike
    read_or_die, a missing file dies too - a missing file and an unreadable
    one both die `could not read <path>`, with exit <code>."""
    text = read_raw(path)
    if text is None:
        die("could not read " + path, code)
    return text


def read_text_or_die(path: str) -> Optional[str]:
    """The text of the file at <path> (read_text), its trailing newlines
    dropped; None when it does not exist. Dies `could not read <path>` when
    it exists but cannot be read, so a caller never takes an unreadable
    record for none. Unlike read_or_die, the text is stripped and a missing
    file answers None, not ""; unlike read_existing_or_die, the text is
    stripped and a missing file answers None rather than dying."""
    text = read_text(path)
    if text is not None:
        return text
    if os.path.exists(path):
        die("could not read " + path)
    return None


def lines_of(text: str) -> List[str]:
    """<text>'s lines, a final newline ending the last rather than starting
    an empty one; none for empty text. Splits on newlines alone."""
    if not text:
        return []
    lines = text.split("\n")
    if lines[-1] == "":
        lines.pop()
    return lines


def byte_lines(data: bytes) -> List[bytes]:
    """<data>'s lines as awk reads its records: split on newlines, a final
    newline ending the last line rather than starting an empty one."""
    lines = data.split(b"\n")
    if lines[-1] == b"":
        lines.pop()
    return lines


def join_lines(lines: List[bytes]) -> bytes:
    """<lines> as awk's print writes them, each ending in one newline."""
    return b"".join(line + b"\n" for line in lines)


def read_bytes(path: Union[str, bytes]) -> bytes:
    """The bytes of the file at <path>; none when it cannot be read, as head,
    grep and awk read no line of it."""
    data = read_bytes_opt(path)
    return b"" if data is None else data


def _run_of(text: str, char: str) -> int:
    """How many times <char> repeats at the start of <text>."""
    return len(text) - len(text.lstrip(char)) if char else 0


# fenced's states for a line inside a fence and for a fence delimiter line;
# a line outside every fence is 0.
IN_FENCE = 1
FENCE_DELIMITER = 2


def _fence_measure(line: str) -> Tuple[str, str, int]:
    """One line as common's fence rule measures it: the line with its CR and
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
    """The one markdown code-fence rule, as bash's FENCE_AWK was, over
    <lines> in order: for each, FENCE_DELIMITER (2) for a fence delimiter line
    (opening or closing), IN_FENCE (1) for a line inside a fence and 0
    otherwise. A fence opens on a line whose first non-space character, after
    at most three spaces of indent, starts a run of at least three backticks
    or tildes, unless the run is of backticks and the rest of the line holds a
    backtick: such a line, as "```make test``` runs.", is text; it closes only on a line that, with the same indent allowance,
    is a bare run of the same character at least as long. Each line's CR and
    trailing blanks are ignored."""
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


def fence_info(line: str) -> str:
    """The info string of the fence opener <line>, by common's fence rule:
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


def file_lines(path: str) -> List[str]:
    """The lines of the file at <path> as bash's `read -r` loop reads them,
    a last line with no newline included; none when it cannot be read."""
    cache = _READ_CACHE
    if cache is not None:
        key = os.fsencode(path)
        lines_cache = cache[2]
        cached = lines_cache.get(key)
        if cached is not None:
            return list(cached)
        lines = lines_of(read_raw(path) or "")
        lines_cache[key] = lines
        return list(lines)
    return lines_of(read_raw(path) or "")


def read_text(path: str) -> Optional[str]:
    """The file's text, its trailing newlines dropped as bash's $(<file)
    drops them; None when it cannot be read."""
    text = read_raw(path)
    return None if text is None else text.rstrip("\n")


def comment_text_or_die(what: str, path: str) -> str:
    """The text of the <what> file at <path> that a verb posts to GitHub as
    a comment, its trailing newlines dropped as read_text drops them. Dies
    `<what> file not found`, `could not read <what> file` when it cannot be
    read or is not UTF-8, and `<what> file is empty` when its text is
    nothing but whitespace."""
    if not os.path.isfile(path):
        die("%s file not found: %s" % (what, path))
    try:
        with open(path, "rb") as f:
            text = f.read().decode("utf-8")
    except (OSError, UnicodeDecodeError):
        die("could not read %s file: %s" % (what, path))
    if not trim(text):
        die("%s file is empty: %s" % (what, path))
    return text.rstrip("\n")


def nonempty_file(path: str) -> bool:
    """Whether <path> exists and is not empty, as bash's `[ -s <path> ]`
    reads it: False when it cannot be read."""
    try:
        return os.stat(path).st_size > 0
    except OSError:
        return False


def text_file_write(file: Union[str, int], text: str, unwritten: str) -> None:
    """Writes <text> to <file> - a path, or an open descriptor it closes -
    as UTF-8, surrogateescape, so bytes read that way go back as they were.
    Dies with <unwritten> when it cannot be written."""
    try:
        with open(file, "wb") as f:
            f.write(text.encode("utf-8", "surrogateescape"))
    except OSError:
        die(unwritten)


def text_file_append(path: str, text: str, unappended: str) -> None:
    """Appends <text> and a newline to the file at <path>, made where it is
    missing, as UTF-8, surrogateescape, as text_file_write writes. Dies with
    <unappended> when it cannot be appended."""
    try:
        with open(path, "ab") as f:
            f.write((text + "\n").encode("utf-8", "surrogateescape"))
    except OSError:
        die(unappended)


def copy_or_die(source: str, target: str, uncopied: str) -> None:
    """cp <source> <target>: the file's bytes copied over whatever <target>
    held. Dies with <uncopied> when it cannot be copied."""
    import shutil

    try:
        shutil.copyfile(source, target)
    except OSError:
        die(uncopied)


def mkdir_p_or_die(path: str, unmade: str, code: int = 1) -> None:
    """mkdir -p <path>: the directory and any missing parents made, one
    already there no failure. Dies with <unmade>, exit <code>, when it
    cannot be made."""
    try:
        os.makedirs(path, exist_ok=True)
    except OSError:
        die(unmade, code)


def rm_f(path: str) -> None:
    """rm -f <path>, its failure ignored."""
    try:
        os.remove(path)
    except OSError:
        pass


def rm_f_or_raise(path: str) -> None:
    """rm -f <path>: nothing there is no failure, but an entry there that
    cannot be removed raises its OSError - unlike rm_f, which hides that."""
    try:
        os.remove(path)
    except FileNotFoundError:
        pass


def rm_rf_or_raise(path: str) -> None:
    """rm -rf <path>: a link or a file removed, a directory with all it
    holds; nothing there is no failure, but a path there that cannot be
    removed raises its OSError - unlike rm_rf_or_die, which dies."""
    if os.path.isdir(path) and not os.path.islink(path):
        import shutil

        shutil.rmtree(path)
    else:
        rm_f_or_raise(path)


def rm_f_or_die(path: str, unremoved: str) -> None:
    """rm -f <path>: nothing there is no failure; dies with <unremoved>
    when something there cannot be removed."""
    try:
        rm_f_or_raise(path)
    except OSError:
        die(unremoved)


def rm_rf_or_die(path: str, unremoved: str) -> None:
    """rm -rf <path>: a link or a file removed, a directory with all it
    holds; nothing there is no failure. Dies with <unremoved> when it
    cannot."""
    try:
        rm_rf_or_raise(path)
    except OSError:
        die(unremoved)


def move_files_aside(directory: str, dest: str, what: str, names: Sequence[str]) -> None:
    """Moves each of <names> that exists in <directory> into exactly <dest>,
    made only when there is something to move - as bash's move_files_aside
    was, its bash copy gone.
    A <dest> already holding one of them is refused, naming <what>, before
    any move; a <dest> that merely exists is fine. Dies, too, when <dest>
    cannot be made or a file cannot be moved."""
    if not any(os.path.exists(os.path.join(directory, name)) for name in names):
        return
    if any(os.path.exists(os.path.join(dest, name)) for name in names):
        die("%s already holds %s - refusing to overwrite it" % (dest, what))
    mkdir_p_or_die(dest, "could not create " + dest)
    import shutil

    for name in names:
        source = os.path.join(directory, name)
        if os.path.exists(source):
            try:
                shutil.move(source, os.path.join(dest, name))
            except OSError:
                die("could not move %s into %s" % (source, dest))


class _TempTextFile:
    """Context manager backing temp_text_file without importing contextlib or
    tempfile at module load."""

    def __init__(
        self,
        text: str,
        unmade: str,
        unwritten: str,
        mkstemp: Optional[Callable[[], Tuple[int, str]]] = None,
    ) -> None:
        self._text = text
        self._unmade = unmade
        self._unwritten = unwritten
        self._mkstemp = mkstemp
        self._path = ""

    def __enter__(self) -> str:
        mkstemp = self._mkstemp
        if mkstemp is None:
            import tempfile

            mkstemp = tempfile.mkstemp
        try:
            fd, path = mkstemp()
        except OSError:
            die(self._unmade)
        self._path = path
        try:
            text_file_write(fd, self._text, self._unwritten)
        except BaseException:
            os.remove(path)
            raise
        return path

    def __exit__(self, *exc) -> None:
        os.remove(self._path)


def temp_text_file(
    text: str,
    unmade: str,
    unwritten: str,
    mkstemp: Optional[Callable[[], Tuple[int, str]]] = None,
) -> _TempTextFile:
    """Yields the path of a temporary file, made by <mkstemp>, holding
    <text> as UTF-8 - surrogateescape, so bytes read that way come back as
    they were - and removes it on exit, a death included. Dies with <unmade>
    when the file cannot be made, and with <unwritten> when it cannot be
    written."""
    return _TempTextFile(text, unmade, unwritten, mkstemp)


def jq_tostring(value: Any) -> str:
    """<value> as jq's tostring and string interpolation write it: a string
    as itself, anything else - true and false as words, a number, null, an
    array or object - as its compact JSON text, non-ASCII kept but DEL
    escaped, as jq escapes it."""
    if isinstance(value, str):
        return value
    import json

    # Python's encoder leaves DEL as it is; a DEL can only stand inside a
    # string.
    text = json.dumps(value, separators=(",", ":"), ensure_ascii=False)
    return text.replace("\x7f", "\\u007f")


class JqUnreadable(Exception):
    """A jq step met a value it cannot read."""


def jq_field(value: Any, key: str) -> Any:
    """jq's `.<key>`: None on None, the field on a dict (None where it is
    absent); JqUnreadable on anything else."""
    if value is None:
        return None
    if not isinstance(value, dict):
        raise JqUnreadable(key)
    return value.get(key)


def jq_alternative(value: Any, default: Any) -> Any:
    """<value>, or <default> when it is None or False: jq's
    `<value> // <default>`."""
    return default if value is None or value is False else value


# What jq's regexes (Oniguruma's) read \s as, Unicode's White_Space
# characters: a regex character class's body, to write inside [...].
JQ_WHITESPACE = "\t\n\v\f\r \x85\xa0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000"


def list_join(items: Iterable[str]) -> str:
    """The non-empty items joined with ", ", as a list reads in a sentence."""
    return ", ".join(item for item in items if item)


STATE_WORDS = {"OPEN": "open", "CLOSED": "closed", "MERGED": "merged"}


def state_word(state: str) -> str:
    """GitHub's uppercase issue or PR state as the lowercase word a message
    prints; any other value unchanged."""
    return STATE_WORDS.get(state, state)


# bash's tr '[:upper:]' '[:lower:]', which lowercases ASCII letters alone.
_ASCII_LOWER = str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz")
# A run of anything but a slug's characters, one hyphen in a slug (compiled on
# first use so importing orch.common does not pull in `re`).
_SLUG_SEPARATORS = None


def normalize_slug(text: str) -> str:
    """The one normalisation a slug gets, as bash's normalize_slug made it,
    its bash copy gone: ASCII letters lowercased, each run of anything but a-z and 0-9 one
    hyphen, hyphens trimmed. Like bash's sed it reads <text> a line at a time,
    so a newline survives, and trailing newlines go as $(...) drops them. Dies
    when nothing survives."""
    global _SLUG_SEPARATORS
    if _SLUG_SEPARATORS is None:
        import re

        _SLUG_SEPARATORS = re.compile(r"[^a-z0-9]+")
    lines = [_SLUG_SEPARATORS.sub("-", line.translate(_ASCII_LOWER)).strip("-")
             for line in text.split("\n")]
    slug = "\n".join(lines).rstrip("\n")
    if not slug:
        die("slug is empty after normalisation")
    return slug


# dir_stamp's shape as a regular expression, owned here beside it so a name
# test elsewhere (the session log prune) follows a change to it.
DIR_STAMP_PATTERN = r"[0-9]{8}-[0-9]{6}"


def dir_stamp(clock: Callable[[], float] = time.time) -> str:
    """The time <clock> reads, in UTC, as a directory name's stamp:
    %Y%m%d-%H%M%S."""
    return time.strftime("%Y%m%d-%H%M%S", time.gmtime(clock()))


def _exclude_file(git) -> str:
    """The clone's shared info/exclude, under the common directory the git
    adapter <git> reads - the only one git reads, so a linked worktree writes
    it too. Under "" when the read fails."""
    return (git.git_common_dir() or "") + "/info/exclude"


def exclude_orch_dirs(git) -> None:
    """Keeps every EXCLUDED_DIRS entry out of git status through the clone's
    shared info/exclude, never a tracked .gitignore, read through the git
    adapter <git>; dies as exclude_line does."""
    exclude_line(EXCLUDED_DIRS, git)


def exclude_line(lines: Sequence[str], git) -> None:
    """Makes each of <lines> a line of the clone's shared info/exclude,
    through the git adapter <git>: appends those exclude_missing finds absent,
    making the file's directory first and ending an unterminated last line
    first, so the first line added is never glued onto the user's pattern.
    Does nothing when none is missing; dies naming the missing lines and the
    file when the write fails."""
    path = _exclude_file(git)
    missing = _exclude_missing_at(lines, path)
    if not missing:
        return
    added = "".join(line + "\n" for line in missing).encode("utf-8", "surrogateescape")
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a+b") as f:
            end = f.seek(0, os.SEEK_END)
            if end:
                f.seek(end - 1)
                if f.read(1) != b"\n":
                    added = b"\n" + added
            f.write(added)
    except OSError:
        die("cannot add %s to the git exclude file %s" % (list_join(missing), path))


def _exclude_missing_at(lines: Sequence[str], path: str) -> List[str]:
    text = read_raw(path)
    present = set() if text is None else set(text.split("\n"))
    return [line for line in lines if line and line not in present]


def exclude_missing(lines: Sequence[str], git) -> List[str]:
    """Each of the non-empty <lines> the clone's shared info/exclude, read
    through the git adapter <git>, lacks as a whole line, in order: every one
    when the file cannot be read."""
    return _exclude_missing_at(lines, _exclude_file(git))


def tree_status(git, path: str) -> Tuple[Optional[str], str]:
    """As bash's tree_status was, its bash copy gone: the working tree at
    <path>'s `git status
    --porcelain` text, read through the git adapter <git>'s status_at -
    empty when it is clean - and "". A git status that cannot run must never
    read as a clean tree, so instead (None, the line saying why, naming
    git's first error line)."""
    status = git.status_at(path)
    if not isinstance(status, str):
        return None, ("git status failed - cannot check the working tree: "
                      + status.stderr.split("\n", 1)[0])
    return status, ""


def require_clean_tree(git, path: str, dirty: str) -> None:
    """As bash's require_clean_tree was, its bash copy gone: returns when
    the working tree at <path> is clean (tree_status). Dies with <dirty> when it is dirty, and with
    tree_status's own line when git status cannot run: that must refuse,
    never read as a clean tree."""
    status, why = tree_status(git, path)
    if status is None:
        die(why)
    if status:
        die(dirty)


def config_scope_read_or_die(git, scope: str, pattern: str) -> Dict[str, str]:
    """The keys at <scope> matching <pattern>, through the git adapter
    <git>'s config_regexp; dies with `cannot read <scope> git config` where
    git cannot read that scope's config, so it never reads as no keys."""
    keys = git.config_regexp(scope, pattern)
    if keys is None:
        die("cannot read %s git config" % scope)
    return keys


def config_value_or_die(git, key: str) -> Optional[str]:
    """The value of <key>, through the git adapter <git>'s config_value: the
    trimmed value, or None when it is unset or blank; dies with `cannot read
    git config` where git cannot read the config, so it never reads as
    unset. The line names no scope: `git config --get` reads them all and
    does not say which one failed."""
    value = git.config_value(key)
    if value is not None and not isinstance(value, str):
        # Neither a value nor None: the adapter's GitFailure.
        die("cannot read git config")
    return value


def capture(call: Callable[[], Any]) -> Tuple[Any, str, int]:
    """bash's capture: runs <call> with its stderr taken, a death included -
    (its answer, or None when it died; its stderr, byte for byte; 0, or the
    exit it died with). For a caller that words a callee's failure as its
    own, its message quoted through err_line."""
    import io
    from contextlib import redirect_stderr

    err = io.StringIO()
    try:
        with redirect_stderr(err):
            answer = call()
    except SystemExit as died:
        return None, err.getvalue(), died_status(died)
    return answer, err.getvalue(), 0


def exit_status(code: int) -> int:
    """A waited command's exit status as bash's $? gives it: 128 plus the
    signal for one a signal ended."""
    return 128 - code if code < 0 else code


def died_status(died: SystemExit) -> int:
    """The status a caught death stands for, by Python's own process-exit
    rule: 0 for a code of None, an int code as itself, 1 for any other.
    Unlike a real exit, it writes no message for a string code."""
    if died.code is None:
        return 0
    return died.code if isinstance(died.code, int) else 1


def subshell(call: Callable[[], Optional[int]]) -> int:
    """bash's `(<call>) || st=$?`: runs <call>, its output let through, and
    gives the status it ended with - what it returned (None read as 0), or
    the exit it died with - so a death in it never ends the caller."""
    try:
        answer = call()
    except SystemExit as died:
        return died_status(died)
    return 0 if answer is None else answer


def err_line(err: str) -> str:
    """A captured error's first line, everything through its first `orch: `
    dropped, for quoting inside a message of our own."""
    head, found, rest = err.partition("orch: ")
    return (rest if found else head).split("\n", 1)[0]
