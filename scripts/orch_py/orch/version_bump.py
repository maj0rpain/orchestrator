"""version-bump: `scripts/version-bump.py` gathers the changelog fragments of
a checkout into one version bump. Run from the checkout's root, with no
arguments; the version-bump Action runs it on every push to main.

A fragment is changelog.d/<issue>.md, <issue> all digits: its first line is
exactly "bump: patch", "bump: minor" or "bump: major", and the rest, after any
blank lines, is the CHANGELOG prose, non-empty, holding no heading line (a
line of # marks at column 0 followed by whitespace or nothing) and leaving no
code fence open at its end, by the fence rule of orch.markdown.
changelog.d/.gitkeep, tracked so the directory survives a release, is not a
fragment: it is never refused, read or deleted, and the directory is never
removed. Any other entry under changelog.d/, dotfiles included, is refused.

A changelog.d/ that cannot be listed - missing, as it is when the run starts
anywhere but the checkout's root, not a directory or unreadable - is refused
naming changelog.d and the operating system's reason, before any other check.
With an existing changelog.d/ holding no fragment it changes nothing, prints
nothing and exits 0. Otherwise it bumps .claude-plugin/plugin.json and .antigravity-plugin/plugin.json in
lockstep by the highest level among the fragments, editing only each file's
"version" line; inserts "## <new version>", a blank line and the fragments'
prose, in ascending issue-number order and each followed by a blank line,
above CHANGELOG.md's top ## heading; deletes the fragments; and prints the new
version. It does not commit.

A port of the deleted version-bump.sh, byte for byte: files are read and
written as bytes, the lines split on newlines alone as awk and sed split them,
and a blank line is one holding nothing outside awk's POSIX [[:space:]]. Its
departures are a write or delete that fails after the checks, which stops the
run at once with exit 1 where that script carried on and exited 0; the
refusal of a changelog.d/ that cannot be listed, where that script's glob
matched nothing and it exited 0; the refusal of a fragment with an unclosed
code fence, where that script wrote its prose, turning every older CHANGELOG
entry into code; and a fragment, plugin manifest or CHANGELOG.md that cannot
be read after its check, which stops the run before any write naming the file
and the operating system's reason, where that script read it as empty and
refused it as malformed.
"""
from __future__ import annotations

import contextlib
import locale
import os
import re
from typing import Iterator, List, NamedTuple, Optional, Tuple, Union

from orch.common import SPACE, byte_lines, join_lines, rm_f_or_raise, stderr_write, stdout_write
from orch.markdown import unclosed_fence

PLUGIN_JSON = ".claude-plugin/plugin.json"
ANTIGRAVITY_JSON = ".antigravity-plugin/plugin.json"
PLUGIN_JSONS = (PLUGIN_JSON, ANTIGRAVITY_JSON)
CHANGELOG = "CHANGELOG.md"
FRAGMENTS = "changelog.d"
KEEP = ".gitkeep"
# Each first line a fragment may have, and the level it bumps by.
LEVELS = {b"bump: patch": 1, b"bump: minor": 2, b"bump: major": 3}

# awk's POSIX [[:space:]], as bytes.
_SPACE = SPACE.encode()
FRAGMENT_NAME = re.compile(r"[0-9]+\.md")
NOT_A_FRAGMENT = b"not a fragment: changelog.d/ holds only <issue>.md files"
BAD_FIRST_LINE = b"its first line is not 'bump: patch', 'bump: minor' or 'bump: major'"
NOT_BLANK = re.compile(b"[^" + _SPACE + b"]")
HEADING = re.compile(b"#+([" + _SPACE + b"]|\\Z)")
_SPACES = b"[" + _SPACE + b"]*"
SEMVER_LINE = re.compile(_SPACES + b'"version"' + _SPACES + b":" + _SPACES
                         + br'"([0-9]+)\.([0-9]+)\.([0-9]+)"' + _SPACES + b",?" + _SPACES)


class Manifest(NamedTuple):
    """A plugin manifest: its path under the checkout, its lines split on
    newlines alone, and the index of its one "version" line."""

    path: str
    lines: List[bytes]
    version: int


class Stopped(Exception):
    """A run stopped, by a refusal or a failed read, write or delete: its
    stderr line naming <file> and <problem>, bytes."""

    def __init__(self, file: str, problem: bytes) -> None:
        super().__init__(file, problem)
        self.line = b"version-bump: %s: %s\n" % (os.fsencode(file), problem)


@contextlib.contextmanager
def stopping(file: str) -> Iterator[None]:
    """Stops the run naming <file> and the error when its block raises an
    OSError: the one reaction of every failed read, list, write or delete."""
    try:
        yield
    except OSError as error:
        raise Stopped(file, os.fsencode(error.strerror or str(error))) from error


def prose_of(data: bytes) -> List[bytes]:
    """A fragment's prose: every line after the first, leading and trailing
    blank lines dropped and each inner blank line made empty."""
    prose: List[bytes] = []
    held = 0
    for line in byte_lines(data)[1:]:
        if NOT_BLANK.search(line):
            prose.extend([b""] * held)
            held = 0
            prose.append(line)
        elif prose:
            held += 1
    return prose


def heading_of(data: bytes) -> Optional[Tuple[int, bytes]]:
    """A fragment's first heading line after its first line, by its line
    number, and the line; None when it has none."""
    for k, line in enumerate(byte_lines(data)[1:], 2):
        if HEADING.match(line):
            return k, line
    return None


def fragment_problem(data: bytes) -> Optional[bytes]:
    """What is wrong with the fragment <data>, a changelog fragment's bytes:
    its first line no bump: line, its prose empty, a heading line in it, or a
    code fence still open at its end, checked in that order. None when it is
    well formed."""
    if data.split(b"\n", 1)[0] not in LEVELS:
        return BAD_FIRST_LINE
    if not prose_of(data):
        return b"it has no prose after its bump: line"
    heading = heading_of(data)
    if heading is not None:
        return (b"line %d is a heading ('%s'); its prose holds no heading,"
                b" since the release adds the entry's one ## heading" % heading)
    opener = unclosed_fence([line.decode("utf-8", "surrogateescape") for line in byte_lines(data)])
    if opener is not None:
        return (b"line %d opens a code fence that never closes; close it, since an open"
                b" fence turns every older CHANGELOG.md entry into code" % opener.number)
    return None


def fragment_entries(root: str) -> List[str]:
    """The names of the entries under <root>'s changelog.d/ but .gitkeep, in
    the order bash's glob gave them: the collation of the process's
    LC_COLLATE, which the entry script takes from the environment. Stops the
    run naming changelog.d and the error when it cannot be listed - missing,
    not a directory or unreadable - since a checkout always holds it."""
    with stopping(FRAGMENTS):
        entries = os.listdir(os.path.join(root, FRAGMENTS))
    return sorted((name for name in entries if name != KEEP), key=locale.strxfrm)


def issue_order(names: List[str]) -> List[str]:
    """<names>, all <digits>.md, in ascending issue-number order, ties in byte
    order, as `LC_ALL=C sort -n` gives."""
    return sorted(names, key=lambda name: (int(name[:-len(".md")]), os.fsencode(name)))


def read(root: str, file: str) -> bytes:
    """The bytes of <root>'s <file>. Stops the run naming the file and the
    error when it cannot be read."""
    with stopping(file), open(os.path.join(root, file), "rb") as f:
        return f.read()


def version_line(lines: List[bytes]) -> Union[Tuple[int, re.Match], bytes]:
    """The index of a plugin manifest's one "version" line among its <lines>,
    split on newlines alone, and that whole line's MAJOR.MINOR.PATCH match.
    Else what is wrong with it, bytes: no single line holding "version", or
    that line no MAJOR.MINOR.PATCH version line, checked in that order."""
    found = [i for i, line in enumerate(lines) if b'"version"' in line]
    if len(found) != 1:
        return b'it has no single "version" line'
    match = SEMVER_LINE.fullmatch(lines[found[0]])
    if not match:
        return b'its "version" line holds no MAJOR.MINOR.PATCH version'
    return found[0], match


def manifest_problem(data: bytes) -> Optional[bytes]:
    """What is wrong with the plugin manifest <data>, its bytes, as
    version_line judges its version line. None when it is well formed."""
    judged = version_line(data.split(b"\n"))
    return judged if isinstance(judged, bytes) else None


def checked_fragments(root: str, entries: List[str]) -> Tuple[int, List[List[bytes]]]:
    """The highest level among the fragments <entries> name, and their prose
    in issue order. Refuses the first entry that is no fragment, then the
    first fragment that is malformed."""
    for name in entries:
        if not (FRAGMENT_NAME.fullmatch(name) and os.path.isfile(os.path.join(root, FRAGMENTS,
                                                                              name))):
            raise Stopped(FRAGMENTS + "/" + name, NOT_A_FRAGMENT)
    max_level = 0
    proses = []
    for name in issue_order(entries):
        file = FRAGMENTS + "/" + name
        data = read(root, file)
        problem = fragment_problem(data)
        if problem is not None:
            raise Stopped(file, problem)
        # fragment_problem has vetted the first line, so it is a key of LEVELS.
        max_level = max(max_level, LEVELS[data.split(b"\n", 1)[0]])
        proses.append(prose_of(data))
    return max_level, proses


def checked_manifests(root: str) -> Tuple[List[bytes], List[Manifest]]:
    """The version the manifests share, as its three parts, and each
    manifest. Refuses the first manifest missing, with the problem
    version_line finds with its version line - no single "version" line, or
    no MAJOR.MINOR.PATCH version on it, the check manifest_problem makes for
    the docs linter - or drifted from the first."""
    parts: List[bytes] = []
    manifests = []
    for pj in PLUGIN_JSONS:
        if not os.path.isfile(os.path.join(root, pj)):
            raise Stopped(pj, b"missing")
        lines = read(root, pj).split(b"\n")
        judged = version_line(lines)
        if isinstance(judged, bytes):
            raise Stopped(pj, judged)
        index, match = judged
        if not parts:
            parts = list(match.groups())
        elif list(match.groups()) != parts:
            raise Stopped(pj, b"version %s does not match %s (%s)" % (
                b".".join(match.groups()), os.fsencode(PLUGIN_JSON), b".".join(parts)))
        manifests.append(Manifest(pj, lines, index))
    return parts, manifests


def checked_changelog(root: str) -> Tuple[List[bytes], int]:
    """CHANGELOG.md's lines and the index of its first ## heading. Refuses
    one missing or with no ## heading."""
    if not os.path.isfile(os.path.join(root, CHANGELOG)):
        raise Stopped(CHANGELOG, b"missing")
    log = byte_lines(read(root, CHANGELOG))
    top = next((i for i, line in enumerate(log) if line.startswith(b"## ")), None)
    if top is None:
        raise Stopped(CHANGELOG, b"it has no ## heading to insert the entry above")
    return log, top


def bumped(parts: List[bytes], level: int) -> str:
    """The version <parts> bump to at <level>, each part read as a base-10
    integer, as bash's 10# reads it."""
    major, minor, patch = (int(part) for part in parts)
    if level == 3:
        return "%d.0.0" % (major + 1)
    if level == 2:
        return "%d.%d.0" % (major, minor + 1)
    return "%d.%d.%d" % (major, minor, patch + 1)


def written(root: str, file: str, data: bytes) -> None:
    """Writes <data> over <root>'s <file> in place. Stops the run naming the
    file and the error when it cannot be written."""
    with stopping(file), open(os.path.join(root, file), "wb") as f:
        f.write(data)


def removed(root: str, file: str) -> None:
    """rm -f <root>'s <file>: nothing there is no failure. Stops the run
    naming the file and the error when it cannot be removed."""
    with stopping(file):
        rm_f_or_raise(os.path.join(root, file))


def bump(root: str, entries: List[str]) -> str:
    """Bumps the checkout at <root> from the fragments <entries> name: the new
    version. Every check, and every read, runs before the first write; a
    refusal, or a read, write or delete that fails, stops the run at once, what
    it wrote left written."""
    level, proses = checked_fragments(root, entries)
    parts, manifests = checked_manifests(root)
    log, top = checked_changelog(root)
    new = bumped(parts, level)
    old, quoted = b'"%s"' % b".".join(parts), b'"%s"' % new.encode()
    for pj in manifests:
        pj.lines[pj.version] = pj.lines[pj.version].replace(old, quoted, 1)
        written(root, pj.path, b"\n".join(pj.lines))
    entry = b"## %s\n\n" % new.encode() + b"".join(join_lines(prose) + b"\n" for prose in proses)
    written(root, CHANGELOG, join_lines(log[:top]) + entry + join_lines(log[top:]))
    for name in entries:
        removed(root, FRAGMENTS + "/" + name)
    return new


def main(root: str) -> int:
    """Bumps the version of the checkout at <root> from its fragments, printing
    the new version: the exit status. With changelog.d/ listed and holding no
    fragment it prints nothing and exits 0; a stopped run - a changelog.d/
    that cannot be listed among them - prints its one line on stderr and
    exits 1."""
    try:
        entries = fragment_entries(root)
        if not entries:
            return 0
        new = bump(root, entries)
    except Stopped as stopped:
        stderr_write(stopped.line.decode("utf-8", "surrogateescape"))
        return 1
    stdout_write(new + "\n")
    return 0
