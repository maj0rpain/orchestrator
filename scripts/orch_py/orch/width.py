"""width: the 80-column line-width rule, whole - which files it covers and
which lines in them are too wide. `scripts/dev/width.py` runs main:

    width.py [--root <dir>] <file>...  |  width.py --root <dir>

It prints "<file>:<line>: <cols> columns, past 80" for each covered,
non-exempt line longer than 80, <file> relative to the root, and nothing when
clean. With files, it checks each one, skipping a missing, non-regular or
uncovered file silently; coverage is decided by the file's path inside the
root: <dir> given by --root, else the file's own git repo root (a file in no
repo is skipped). With --root and no files, it scans every covered file under
<dir>, in the order the locale collates their paths.

Covered: every *.md under skills/, agents/, commands/ and docs/, the root
README.md, CONTRIBUTING.md, GLOSSARY.md and CLAUDE.md, and every whole-line
"#" comment of every *.sh under scripts/: a line whose text after its leading
blanks starts with "#". Frontmatter, fenced code, table rows, lines with a
URL, a line-1 shebang, "# shellcheck" directives and one-token lines are
exempt.
Columns count characters, so a multi-byte character is one column.

Every line of a markdown file is decoded once as UTF-8 with surrogateescape.
Frontmatter is judged by the frontmatter rule, orch.markdown's
frontmatter_end, on those decoded lines, and fenced code by the fence rule,
orch.markdown's fenced, on the decoded lines after the frontmatter. A shell
file's comment rule departs from the deleted bash rule too: it judges every
whole-line "#" comment, where the bash rule skipped some. Every other check is
a port of
the deleted bash rule, byte for byte: files are read as bytes and split on
newlines alone as awk splits them, every pattern matched on bytes with
[[:space:]] the C locale's class, and columns are the line's bytes less its UTF-8 continuation bytes, the
awk's LC_ALL=C count. A repo-development tool,
not an orch.sh noun. It exits 0 with or without findings; a bad argument
prints the usage line and exits 2. In the per-file form without --root, a git
that cannot start is refused once, before any finding is printed:
"width.py: git could not be started (<reason>) - install git and put it on
PATH" on stderr, nothing on stdout, exit 1; any other failed root read is "in
no repo". The --root forms look up no root and need no git.
"""
from __future__ import annotations

import fnmatch
import functools
import locale
import os
import re
from typing import List, Optional, Sequence, Union

from orch.common import SPACE, byte_lines, join_lines, read_bytes, stderr_write, stdout_write
from orch.git import CANNOT_START, Git, GitFailure, cannot_start_refusal
from orch.markdown import fenced, frontmatter_end

StrOrBytesPath = Union[str, bytes, "os.PathLike[str]"]

USAGE = "width.py: usage: width.py [--root <dir>] <file>... | width.py --root <dir>\n"
LIMIT = 80
# The patterns the bash rule's covered matched with a bash case, whose * matches
# across /.
COVERED = (b"skills/*.md", b"agents/*.md", b"commands/*.md", b"docs/*.md",
           b"README.md", b"CONTRIBUTING.md", b"GLOSSARY.md", b"CLAUDE.md",
           b"scripts/*.sh")
# The directories a root scan lists every regular file under.
SCANNED = (b"skills", b"agents", b"commands", b"docs", b"scripts")

# awk's POSIX [[:space:]] in the C locale.
_SPACE = SPACE.encode()
_SPACE_IN = re.compile(b"[" + _SPACE + b"]")
_SHELLCHECK = re.compile(b"^#[" + _SPACE + b"]*shellcheck")
_HEADING_MARKS = re.compile(b"^#+[" + _SPACE + b"]*")
_LIST_MARKER = re.compile(b"^([-*+]|[0-9]+[.)])[" + _SPACE + b"]+")
_CONTINUATION = re.compile(b"[\x80-\xbf]")


class _CannotStart(Exception):
    """git could not be started for a root read: its message is the refusal
    line, cannot_start_refusal's, that main writes."""


def covered(rel: bytes) -> bool:
    """Whether the rule covers the file at <rel>, its path inside the root."""
    return any(fnmatch.fnmatchcase(rel, pattern) for pattern in COVERED)


def _one_token(stripped: bytes) -> bool:
    """Whether <stripped>, a line its leading blanks stripped, holds one token
    once heading or comment #s, trailing blanks and one list marker go."""
    bare = _HEADING_MARKS.sub(b"", stripped, count=1).rstrip(_SPACE)
    bare = _LIST_MARKER.sub(b"", bare, count=1)
    return not _SPACE_IN.search(bare)


def _markdown_spared(lines: Sequence[bytes]) -> List[bool]:
    """For each of a markdown file's <lines>, whether it is frontmatter or
    fenced code: by orch.markdown's frontmatter rule, from a "---" line 1
    through its closer, or every line when none closes it; then by its fence
    rule over the lines after it, a fence delimiter or a line inside one.
    The lines are decoded with surrogateescape, which is one-to-one, so a
    decoded line is "---" exactly when its bytes are."""
    decoded = [line.decode("utf-8", "surrogateescape") for line in lines]
    end = frontmatter_end(decoded)
    closes = 0 < end < len(decoded)
    head = end + 1 if closes else end
    return [True] * head + [state != 0 for state in fenced(decoded[head:])]


def line_findings(name: bytes, data: bytes) -> List[bytes]:
    """The findings of one file named <name> holding <data>, each line
    without its newline, as the bash rule's awk program judged them, its
    frontmatter and fenced code as orch.markdown's frontmatter and fence
    rules judge them."""
    lines = byte_lines(data)
    # A line's column count (bytes minus UTF-8 continuation bytes) never
    # exceeds len(line), so a file with no line past LIMIT has no findings.
    if not any(len(line) > LIMIT for line in lines):
        return []
    is_shell = name.endswith(b".sh")
    spared = [] if is_shell else _markdown_spared(lines)
    findings: List[bytes] = []
    for number, line in enumerate(lines, 1):
        if len(line) <= LIMIT:
            continue
        stripped = line.lstrip(_SPACE)
        if is_shell:
            if not stripped.startswith(b"#"):
                continue
            if number == 1 and stripped.startswith(b"#!"):
                continue
            if _SHELLCHECK.match(stripped):
                continue
        elif spared[number - 1]:
            continue
        if stripped.startswith(b"|") or b"http://" in line or b"https://" in line:
            continue
        if _one_token(stripped):
            continue
        cols = len(line) if line.isascii() else len(line) - len(_CONTINUATION.findall(line))
        if cols > LIMIT:
            findings.append(b"%s:%d: %d columns, past %d" % (name, number, cols, LIMIT))
    return findings


def _file_findings(root: bytes, rel: bytes) -> List[bytes]:
    """The findings of the file at <rel> inside <root>, named <rel>; none
    when it cannot be read."""
    return line_findings(rel, read_bytes(os.path.join(root, rel)))


def _walk_regular(directory: bytes, root: bytes, found: List[bytes]) -> None:
    """Recursively appends root-relative paths of regular (non-symlink) files
    under <directory>, using scandir's d_type to avoid lstat syscalls."""
    try:
        with os.scandir(directory) as entries:
            for entry in entries:
                try:
                    if entry.is_symlink():
                        continue
                    if entry.is_dir(follow_symlinks=False):
                        _walk_regular(entry.path, root, found)
                    elif entry.is_file(follow_symlinks=False):
                        found.append(os.path.relpath(entry.path, root))
                except OSError:
                    pass
    except OSError:
        pass


def _candidates(root: bytes) -> List[bytes]:
    """The paths, inside <root>, a root scan weighs: every regular file under
    the scanned directories, as `find -type f` lists them, symlinks left out,
    and each root-level *.md that is a regular file or a symlink to one."""
    found: List[bytes] = []
    for top in SCANNED:
        top_dir = os.path.join(root, top)
        if os.path.islink(top_dir) or not os.path.isdir(top_dir):
            continue
        _walk_regular(top_dir, root, found)
    try:
        with os.scandir(root) as entries:
            for entry in entries:
                if entry.name.endswith(b".md"):
                    try:
                        if entry.is_file(follow_symlinks=True):
                            found.append(entry.name)
                    except OSError:
                        pass
    except OSError:
        pass
    return found


def collation_key(path: bytes):
    """<path>'s place in the locale's collation, as `sort` places it: by the
    locale, then by bytes where the locale finds two paths equal."""
    return (locale.strxfrm(os.fsdecode(path)), path)


def covered_files(root: StrOrBytesPath) -> List[bytes]:
    """The path, inside <root>, of every covered file under <root>, a
    directory, in the order the locale's collation gives them."""
    return sorted((rel for rel in _candidates(os.fsencode(root))
                   if b"\n" not in rel and covered(rel)),
                  key=collation_key)


def root_findings(root: StrOrBytesPath) -> List[bytes]:
    """The findings of every covered file under <root>, a directory, in
    covered_files' order."""
    top = os.fsencode(root)
    findings: List[bytes] = []
    for rel in covered_files(top):
        findings.extend(_file_findings(top, rel))
    return findings


def _physical(directory: bytes) -> bytes:
    """<directory> resolved as `pwd -P` resolves it."""
    return os.path.realpath(directory or b".")


def files_findings(
    files: Sequence[StrOrBytesPath], root: Optional[StrOrBytesPath] = None
) -> List[bytes]:
    """The findings of each of <files> in turn, each named by its path inside
    <root> (a directory, resolved physically), else inside its own repo root
    as git reads it; a file that is not a regular file, lies outside its root
    or is not covered gives none. Given <root>, it looks up no repo root;
    without one, it looks up each distinct physical directory's root once per
    call, a directory in no repo included, and raises _CannotStart, holding
    the refusal line, at the first read that finds git cannot start."""
    given = None if root is None else _physical(os.fsencode(root))
    reader = Git()

    @functools.cache
    def repo_top(directory: bytes) -> Optional[bytes]:
        """The physical root of the repo holding <directory>, a physical
        directory; None when it is in no repo, as any failed read but one
        reads. Raises _CannotStart when git cannot start. Cached for this
        call."""
        read = reader.at(os.fsdecode(directory)).toplevel_read()
        if not isinstance(read, GitFailure):
            return _physical(os.fsencode(read))
        if read.code == CANNOT_START:
            raise _CannotStart(cannot_start_refusal(read))
        return None

    findings: List[bytes] = []
    for file in files:
        path = os.fsencode(file)
        if not os.path.isfile(path):
            continue
        directory = _physical(os.path.dirname(path))
        absolute = os.path.join(directory, os.path.basename(path))
        top = given if given is not None else repo_top(directory)
        if top is None:
            continue
        if not absolute.startswith(top + b"/"):
            continue
        rel = absolute[len(top) + 1:]
        if covered(rel):
            findings.extend(_file_findings(top, rel))
    return findings


def main(argv: Sequence[str]) -> int:
    """Runs the rule on <argv>, the arguments after the program name: the
    exit status, 0 with or without findings, 1 when git cannot start in the
    per-file form without --root, 2 on a bad argument."""
    root: Optional[str] = None
    files: List[str] = []
    args = list(argv)
    while args:
        arg = args.pop(0)
        if arg == "--root":
            if not args or not os.path.isdir(args[0]):
                stderr_write(USAGE)
                return 2
            root = args.pop(0)
        elif arg.startswith("-"):
            stderr_write(USAGE)
            return 2
        else:
            files.append(arg)
    if files:
        try:
            findings = files_findings(files, root)
        except _CannotStart as refusal:
            stderr_write("width.py: %s\n" % refusal)
            return 1
    elif root is not None:
        findings = root_findings(_physical(os.fsencode(root)))
    else:
        stderr_write(USAGE)
        return 2
    stdout_write(join_lines(findings).decode("utf-8", "surrogateescape"))
    return 0
