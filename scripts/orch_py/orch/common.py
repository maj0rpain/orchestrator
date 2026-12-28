"""The primitives no concept owns, which the entry path and the hooks load on
every run:

- the `orch: ` message lines: die, warn, message_line, err_line, a
  captured error's first line quoted inside a message of our own, and
  refusal_text, a refusal's reason and detail lines joined into one message;
- the stream writes: stdout_write and stderr_write, through surrogateescape,
  and lines_print, the lines printed to stdout, each ended by a newline;
- the @@-line helpers: is_at_line, and AT_LINE_ESCAPE_HINT, what the refusal
  of an unescaped @@ line adds;
- the number tests: plain_number, plain_positive_number (no leading zero),
  is_positive_int, canonical_number (a plain number without its leading
  zeros), int_as_test_reads (an integer as bash's test reads it), and
  is_number and is_positive_number, the decimal-number tests, with
  MAX_DIGITS, the most digits each takes, a decimal number's fraction apart;
  and is_json_number, whether a value read from JSON is a number;
- the whitespace and words: SPACE, the ASCII set bash's [:space:] names,
  trim over it, IFS, the characters bash's read splits on, read_words, the
  split bash's read -r makes, and require_poll_knobs, the check a waiting
  verb reads its knobs with;
- the line helpers: without_cr, first_line, lines_of, byte_lines and
  join_lines (awk's records read and printed), and list_join;
- the tolerant JSON reads: json_int, the integer reader that keeps one
  over-long integer from costing the whole text, and json_object, a text's
  object or an empty one;
- the file reads: read_text (as bash's $(<file) gives it), read_raw,
  read_bytes, read_bytes_opt, file_lines and nonempty_file, the dying reads
  read_or_die, read_existing_or_die, read_text_or_die, file_or_die,
  comment_file_or_die and comment_text_or_die;
- the run cache: run_cache, which starts and ends one, and run_memo, the
  helper every reader cached in it calls - read_bytes_opt, read_raw and
  file_lines here, the docs linter's readers and listers in its markdown
  module;
- the file writes: file_write, file_write_atomic, text_file_write,
  text_file_append, copy_or_die (bash's cp) and mkdir_p_or_die (bash's
  mkdir -p);
- the removals bash's rm -f and rm -rf make: rm_f, rm_f_or_die,
  rm_f_or_raise, rm_rf, rm_rf_or_die and rm_rf_or_raise; and
  move_files_aside, the move of named files aside into a folder, every name
  checked before the first move;
- the state word: state_word over STATE_WORDS, GitHub's state as a message
  prints it; and the dir stamp: dir_stamp, a directory name's UTC stamp, with
  DIR_STAMP_FORMAT, its time format, and DIR_STAMP_PATTERN, its shape;
- the call helpers: capture (bash's capture of a call's stderr and death),
  capture_quiet (the same with the call's stdout dropped),
  subshell (the status a call ends with, as bash's subshell gives it),
  step_reason (a failed step's reason, from its stderr), and the exit
  helpers exit_status and died_status;
- ORCH_DIR_NAME, the orchestrator's directory name, and UTC_STAMP_FORMAT, the
  UTC stamp the plugin writes.

Every `orch: ` message a noun prints, but for the entry point's version check
(orch/__main__.py's require_python), goes through die or warn: die(message,
2) is the exit-2 death, for a command that reserves exit 1 for a meaningful
"no". Both flush stdout first, so a line printed ahead of the message comes
ahead of it, as bash's unbuffered output does. Both build the line with
message_line, which a message handed on rather than printed - the gh
adapter's rate-limit failure - uses alone.
"""
from __future__ import annotations

import os
import sys
import time

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import (Any, Callable, Dict, Iterable, List, NoReturn, Optional, Sequence, Tuple,
                        Union)

# The directory every checkout keeps the orchestrator's own files in.
ORCH_DIR_NAME = ".orchestrator"
# The one format of a UTC timestamp the plugin writes: ISO-8601, to the
# second, as bash's `date -u +%Y-%m-%dT%H:%M:%SZ` prints it.
UTC_STAMP_FORMAT = "%Y-%m-%dT%H:%M:%SZ"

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


def refusal_text(reason: str, details: Sequence[str]) -> str:
    """A refusal's full message, before die's `orch: `: <reason> alone when
    there are no <details>, else <reason>, a colon, and each detail line on
    a line of its own - the one place that join is spelled."""
    return "\n".join([reason + ":", *details]) if details else reason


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


# The most digits of a plain number, as many as a 64-bit number has: a longer
# text is no number, and int may refuse it.
MAX_DIGITS = 20


def plain_number(text: str) -> bool:
    """Whether <text> is a plain number: 1 to MAX_DIGITS ASCII digits and
    nothing else."""
    return len(text) <= MAX_DIGITS and text.isdigit() and text.isascii()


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


def int_as_test_reads(text: str) -> Optional[int]:
    """<text> as bash's test reads an integer for -eq, -gt and -lt; None where
    test would refuse it ("integer expected"), as for an empty text, a word, a
    Python-only spelling such as `1_0` or more digits than a plain number
    has."""
    stripped = text.strip(SPACE)
    if not stripped:
        return None
    digits = stripped[1:] if stripped[0] in "+-" else stripped
    if not plain_number(digits):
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
    one point, and not the point alone. The digits before the point are a
    plain number (plain_number), so its float is finite; those after it are
    unlimited."""
    if not text or not text.isascii():
        return False
    left, dot, right = text.partition(".")
    if not dot:
        return plain_number(left)
    if "." in right:
        return False
    return (bool(left or right) and (not left or plain_number(left))
            and (not right or right.isdigit()))


def is_positive_number(text: str) -> bool:
    """Whether <text> is a number (is_number) above zero: some character of
    it neither a zero nor the point."""
    return is_number(text) and text.strip("0.") != ""


def is_json_number(value: object) -> bool:
    """Whether <value>, as json.loads gives it, is a number, never a boolean.
    It may be of any size, a NaN or an infinity."""
    return isinstance(value, (int, float)) and not isinstance(value, bool)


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


# The active run cache, each bucket's answers by key; None with no run cache
# active. Only run_cache and run_memo touch it.
_RUN_CACHE: Optional[Dict[str, Dict[Any, Any]]] = None


class run_cache:
    """Context manager starting a run cache, which holds every answer run_memo
    is asked for until the block ends, normally or by an exception. One nested
    in another starts empty, and the outer one is back when it ends. For a
    read-only scan, as its answers outlive a change on disk: orch.docs_lint.cli's
    _walk, the docs linter's walk of its checks, is the only production code
    that enters it, so every other command reads the disk on each call."""

    def __enter__(self) -> None:
        global _RUN_CACHE
        self._outer = _RUN_CACHE
        _RUN_CACHE = {}

    def __exit__(self, *exc) -> None:
        global _RUN_CACHE
        _RUN_CACHE = self._outer


def run_memo(bucket: str, key: Any, compute: Callable[[], Any]) -> Any:
    """What <compute> answers, computed once per <key> of <bucket> in a run
    cache, a None answer included, and on every call with none active. Each
    reader names a bucket of its own. The stored answer itself is given, so a
    reader that answers a list hands out a copy."""
    if _RUN_CACHE is None:
        return compute()
    answers = _RUN_CACHE.setdefault(bucket, {})
    if key not in answers:
        answers[key] = compute()
    return answers[key]


def read_bytes_opt(path: Union[str, bytes]) -> Optional[bytes]:
    """The file's raw bytes, or None on OSError; read once in a run cache."""
    def read() -> Optional[bytes]:
        try:
            with open(path, "rb") as f:
                return f.read()
        except OSError:
            return None

    return run_memo("read_bytes_opt", os.fsencode(path), read)


def read_raw(path: str) -> Optional[str]:
    """The file's whole text, decoded as UTF-8 with surrogateescape so bytes
    that are not UTF-8 survive; None when it cannot be read."""
    def decode() -> Optional[str]:
        data = read_bytes_opt(path)
        return None if data is None else data.decode("utf-8", "surrogateescape")

    return run_memo("read_raw", os.fsencode(path), decode)


def read_or_die(path: str, code: int = 1) -> str:
    """The text of the file at <path> (read_raw); "" when it does not exist.
    Dies `could not read <path>`, with exit <code>, when it exists but cannot
    be read, so a caller never takes an unreadable record for none."""
    text = read_raw(path)
    if text is not None:
        return text
    if os.path.exists(path):
        die("could not read " + path, code)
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


def json_int(text: str) -> Union[int, float]:
    """The JSON integer <text>, for json.loads's parse_int: a float, an
    infinity where it is too large for one, when it has more digits than a
    plain number (int_as_test_reads). int refuses an integer of more than 4300
    digits, which would fail the whole text it stands in."""
    value = int_as_test_reads(text)
    return float(text) if value is None else value


def json_object(text: str) -> Dict[str, Any]:
    """The JSON object <text> holds, its integers as json_int reads them; an
    empty one where it holds none, a text cut short or nested too deep among
    them."""
    # Deferred: the hooks load this module on every call, most of which read
    # no JSON.
    import json

    try:
        value = json.loads(text, parse_int=json_int)
    except (ValueError, RecursionError):
        # A text nested too deep is a RecursionError.
        return {}
    return value if isinstance(value, dict) else {}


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


def file_lines(path: str) -> List[str]:
    """The lines of the file at <path> as bash's `read -r` loop reads them,
    a last line with no newline included; none when it cannot be read."""
    return list(run_memo("file_lines", os.fsencode(path),
                         lambda: lines_of(read_raw(path) or "")))


def read_text(path: str) -> Optional[str]:
    """The file's text, its trailing newlines dropped as bash's $(<file)
    drops them; None when it cannot be read."""
    text = read_raw(path)
    return None if text is None else text.rstrip("\n")


def file_or_die(what: str, path: str, code: int = 1) -> str:
    """The whole text of the <what> file at <path> a verb was given, read as
    its bytes (read_existing_or_die), so gh is given them unchanged. Dies
    `<what> file not found` unless <path> is a file, and `could not read
    <path>` when it cannot be read, each with exit <code>."""
    if not os.path.isfile(path):
        die("%s file not found: %s" % (what, path), code)
    return read_existing_or_die(path, code)


def comment_file_or_die(what: str, path: str) -> str:
    """The whole text of the <what> file at <path> that a verb posts to
    GitHub as a comment, its trailing newlines kept. Dies `<what> file not
    found`, `could not read <what> file` when it cannot be read or is not
    UTF-8, and `<what> file is empty` when its text is nothing but
    whitespace."""
    if not os.path.isfile(path):
        die("%s file not found: %s" % (what, path))
    try:
        with open(path, "rb") as f:
            text = f.read().decode("utf-8")
    except (OSError, UnicodeDecodeError):
        die("could not read %s file: %s" % (what, path))
    if not trim(text):
        die("%s file is empty: %s" % (what, path))
    return text


def comment_text_or_die(what: str, path: str) -> str:
    """The text of the <what> file at <path> (comment_file_or_die), its
    trailing newlines dropped as read_text drops them."""
    return comment_file_or_die(what, path).rstrip("\n")


def nonempty_file(path: str) -> bool:
    """Whether <path> exists and is not empty, as bash's `[ -s <path> ]`
    reads it: False when it cannot be read."""
    try:
        return os.stat(path).st_size > 0
    except OSError:
        return False


def text_file_write(path: str, text: str, unwritten: str) -> None:
    """Writes <text> to the file at <path> as UTF-8, surrogateescape, so
    bytes read that way go back as they were. Dies with <unwritten> when it
    cannot be written."""
    try:
        with open(path, "wb") as f:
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


def rm_rf(path: str) -> None:
    """rm -rf <path>, its failure ignored: a link or a file removed, a
    directory with all it holds."""
    if os.path.isdir(path) and not os.path.islink(path):
        import shutil

        shutil.rmtree(path, ignore_errors=True)
    else:
        rm_f(path)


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


def list_join(items: Iterable[str]) -> str:
    """The non-empty items joined with ", ", as a list reads in a sentence."""
    return ", ".join(item for item in items if item)


STATE_WORDS = {"OPEN": "open", "CLOSED": "closed", "MERGED": "merged"}


def state_word(state: str) -> str:
    """GitHub's uppercase issue or PR state as the lowercase word a message
    prints; any other value unchanged."""
    return STATE_WORDS.get(state, state)


# dir_stamp's time format and its shape as a regular expression, owned here
# beside it so a name test or a stamp's read elsewhere (the session logs')
# follows a change to it.
DIR_STAMP_FORMAT = "%Y%m%d-%H%M%S"
DIR_STAMP_PATTERN = r"[0-9]{8}-[0-9]{6}"


def dir_stamp(clock: Callable[[], float] = time.time) -> str:
    """The time <clock> reads, in UTC, as a directory name's stamp,
    DIR_STAMP_FORMAT."""
    return time.strftime(DIR_STAMP_FORMAT, time.gmtime(clock()))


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


def capture_quiet(call: Callable[[], Any]) -> Tuple[Any, str, int]:
    """capture's answer for <call>, its stdout dropped."""
    import io
    from contextlib import redirect_stdout

    with redirect_stdout(io.StringIO()):
        return capture(call)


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


def step_reason(err: str) -> str:
    """A failed step's reason from its stderr <err>: its last `orch: ` line,
    kept whole, else its last non-empty line, else "the step gave no
    reason". Every other line goes on to stderr - bash
    autopilot_pickup_reason."""
    lines = lines_of(err)
    picks = [i for i, line in enumerate(lines) if line.startswith("orch: ")] or [
        i for i, line in enumerate(lines) if line]
    if not picks:
        return "the step gave no reason"
    stderr_write("".join(line + "\n" for i, line in enumerate(lines) if i != picks[-1]))
    return lines[picks[-1]]


def err_line(err: str) -> str:
    """A captured error's first line, everything through its first `orch: `
    dropped, for quoting inside a message of our own."""
    head, found, rest = err.partition("orch: ")
    return (rest if found else head).split("\n", 1)[0]
