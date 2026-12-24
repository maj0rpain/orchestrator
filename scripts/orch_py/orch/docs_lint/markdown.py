"""The docs linter's readers and listers of Markdown and text files, the ones
most rules share: the file-text and text-file line readers, the grep -n walk
that keeps a file list's lines a pattern matches and the matched-line
function, matched_findings, that gives a rule its finding lines from it, the
Markdown section
reader and its first-block form, the sorted glob, the listers - each skill directory's top-level files
and its SKILL.md alone, the agent files, the skill-and-agent top-level and
whole-tree files and the command files - the
file-tree walk, the grep -r walk, the root-relative path, a skill file's
frontmatter description, its name: line and its body, the numbered-step
reader, the files-present reader, the checked-file line reader and its
failed-read finding, the per-file reader read_file, which tells a missing
file, an unread one and what was read apart, judge_files, which gives a rule
each file's missing line, unread line or judged lines, and the
whitespace-flattening helpers. Each reads a file as awk, find, grep, sed and
tr read one: lines split on newlines alone, and whitespace POSIX [[:space:]]
(orch.common's SPACE) unless a reader names its own."""
from __future__ import annotations

import enum
import glob
import functools
import os
import re
from typing import (Callable, Dict, Iterable, Iterator, List, Optional, Pattern, Sequence,
                    Tuple, TypeVar, Union)

from orch.common import SPACE, file_lines, lines_of, read_raw
from orch.markdown import FENCE_DELIMITER, fenced, frontmatter_end, unfenced_lines
from orch.space_class import SPACE_CLASS

_HEADING = re.compile("(#+)" + SPACE_CLASS)


_FLAT_RUN = re.compile("[ \t\n]+")

# Run-scoped caches activated only inside `with lint_cache():` (docs_lint._walk).
_LINT_CACHE: Optional[Dict[str, dict]] = None


class _LintCacheContext:
    """Context manager enabling run-scoped caches for docs_lint markdown/walk
    helpers; nested entries restore the outer cache on exit."""

    def __init__(self) -> None:
        self._prev = None

    def __enter__(self) -> "_LintCacheContext":
        global _LINT_CACHE
        self._prev = _LINT_CACHE
        _LINT_CACHE = {
            "text_lines": {},
            "text_str": {},
            "flat": {},
            "glob": {},
            "tree": {},
            "walk": {},
            "fenced": {},
        }
        return self

    def __exit__(self, *exc) -> None:
        global _LINT_CACHE
        _LINT_CACHE = self._prev


def lint_cache() -> _LintCacheContext:
    """Returns a context manager that caches docs_lint directory walks and
    derived text views for the duration of a single lint run."""
    return _LintCacheContext()


# What a pattern may hold that lets it match a line read alone and miss the
# same line in its file's whole text: the text's own ends, and what can fail
# on the next line's characters - a negative lookaround, an atomic group or a
# possessive quantifier.
_READS_PAST_A_LINE = (r"\A", r"\Z", "(?!", "(?<!", "(?>", "*+", "++", "?+", "}+")


@functools.lru_cache(maxsize=128)
def _multiline_precheck(pattern_str: str, flags: int) -> Optional[Pattern[str]]:
    """A re.MULTILINE copy of <pattern_str> for whole-file fast skipping, or
    None when the pattern uses features whose whole-file match semantics could
    miss a per-line match."""
    if (flags & re.DOTALL) or any(part in pattern_str for part in _READS_PAST_A_LINE):
        return None
    return re.compile(pattern_str, flags | re.MULTILINE)


def _grep_text(path: str) -> Optional[str]:
    """The decoded text of <path> as grep reads it: "" for a file holding a
    NUL byte, an empty file, and a path that is no file on disk - one
    missing, or a dangling symbolic link - none of which grep prints a line
    of; None for a file on disk whose read fails."""
    cache = _LINT_CACHE
    if cache is not None:
        text_cache = cache["text_str"]
        if path in text_cache:
            return text_cache[path]
    raw = read_raw(path)
    if raw is None:
        text = None if os.path.isfile(path) else ""
    else:
        text = "" if "\0" in raw else raw
    if cache is not None:
        cache["text_str"][path] = text
    return text


def file_text(path: str) -> str:
    """The text of the file at <path>, read through surrogateescape; empty
    when it cannot be read."""
    return read_raw(path) or ""


def readable_lines(path: str) -> Optional[List[str]]:
    """The lines of the file at <path>, as orch.common's file_lines reads
    them; None when it cannot be read, so a caller that checked the file
    exists tells an unreadable file apart from an empty one."""
    text = read_raw(path)
    return None if text is None else lines_of(text)


def unread_finding(name: str, what: str) -> str:
    """The finding for the file <name>, root-relative, that exists but could
    not be read: <what>, the part of it a rule would have judged, is
    unchecked."""
    return "%s: could not be read, so %s is unchecked" % (name, what)


def text_lines(path: str) -> Optional[List[str]]:
    """The lines of the file at <path>, as grep reads a text file; None when
    it is a file on disk that cannot be read, so a caller tells it apart from
    a file grep prints no line of - one holding a NUL byte, an empty file, a
    path missing from disk or a dangling symbolic link - which gives none."""
    cache = _LINT_CACHE
    if cache is not None:
        lines_cache = cache["text_lines"]
        if path in lines_cache:
            cached = lines_cache[path]
            return None if cached is None else list(cached)
    text = _grep_text(path)
    lines = None if text is None else lines_of(text)
    if cache is not None:
        lines_cache[path] = lines
        if lines is not None:
            return list(lines)
    return lines


class NotRead(enum.Enum):
    """Why read_file read nothing: MISSING, the path is no file on disk;
    UNREAD, it is one and could not be read."""
    MISSING = "missing"
    UNREAD = "unread"


# What a reader reads a file as: its lines, or its bytes.
_Read = TypeVar("_Read")


def read_file(root: str, path: str,
              reader: Callable[[str], Optional[_Read]] = readable_lines) -> Union[_Read, NotRead]:
    """What <reader> reads of the file <path>, relative to <root>, an empty
    file's no lines included; or the NotRead saying which of missing and
    unread the file is. <reader> is any per-file reader that answers None
    for a failed read. A rule judge_files fits calls that instead."""
    full = root + "/" + path
    if not os.path.isfile(full):
        return NotRead.MISSING
    value = reader(full)
    return NotRead.UNREAD if value is None else value


def judge_files(root: str, paths: Iterable[str], what: str,
                judge: Callable[[str, _Read], List[str]],
                required: bool = True, missing_first: bool = False,
                reader: Callable[[str], Optional[_Read]] = readable_lines) -> List[str]:
    """The finding lines of each of <paths>, files relative to <root>, each
    file's at its place: "<path>: missing" for one no file on disk, or
    nothing unless <required>; its unread_finding, <what> being the part the
    rule judges, for one <reader> cannot read; else the lines
    <judge>(path, value) returns, value being what <reader> read (read_file).
    With <missing_first> every missing line comes before the other files'
    lines."""
    first: List[str] = []
    found: List[str] = []
    missing = first if missing_first else found
    for path in paths:
        value = read_file(root, path, reader)
        if value is NotRead.MISSING:
            if required:
                missing.append(path + ": missing")
        elif value is NotRead.UNREAD:
            found.append(unread_finding(path, what))
        else:
            found += judge(path, value)
    return first + found


def matching_lines(root: str, paths: Iterable[str],
                   pattern: Pattern[str],
                   needles: Sequence[str] = ()) -> Iterator[Tuple[str, int, Optional[str]]]:
    """(file, line number, line) for each line of each of <paths>, files
    under <root> given relative to it, that <pattern> searches, as grep -n
    reads them, in the order of <paths>. When <needles> is given, any file
    whose text contains none of those literal substrings is skipped. A file
    on disk that cannot be read yields the one item (file, 0, None) at its
    place, needles or no; a file grep prints no line of yields nothing."""
    precheck = _multiline_precheck(pattern.pattern, pattern.flags)
    for path in paths:
        full = os.path.join(root, path)
        if needles or precheck is not None:
            text = _grep_text(full)
            if text is None:
                yield path, 0, None
                continue
            if needles and not any(needle in text for needle in needles):
                continue
            if precheck is not None and not precheck.search(text):
                continue
        lines = text_lines(full)
        if lines is None:
            yield path, 0, None
            continue
        for number, line in enumerate(lines, 1):
            if needles and not any(needle in line for needle in needles):
                continue
            if pattern.search(line):
                yield path, number, line


def matched_findings(root: str, paths: Iterable[str], pattern: Pattern[str],
                     needles: Sequence[str], what: str,
                     word: Callable[[str, int, str], str]) -> List[str]:
    """The finding lines of a rule that greps <paths>, in their order:
    word(file, line number, line) for each line matching_lines finds, and
    unread_finding(file, <what>) at the place of a file on disk that cannot
    be read. A path that is no file on disk draws no line."""
    return [unread_finding(path, what) if line is None else word(path, number, line)
            for path, number, line in matching_lines(root, paths, pattern, needles=needles)]


def relative(root: str, path: str) -> str:
    """<path> under <root>, the root and its slash dropped."""
    return path[len(root) + 1:]


def flat_text(text: str) -> str:
    """<text> on one line, every run of spaces, tabs and newlines collapsed to
    one space, as `tr -s ' \\t\\n'` flattens it: other whitespace is kept, and
    a final newline leaves a final space. A line list's text is each line
    followed by a newline."""
    cache = _LINT_CACHE
    if cache is not None:
        flat_cache = cache["flat"]
        cached = flat_cache.get(text)
        if cached is not None:
            return cached
        result = _FLAT_RUN.sub(" ", text)
        flat_cache[text] = result
        return result
    return _FLAT_RUN.sub(" ", text)


def flat_lines(lines: Optional[List[str]]) -> str:
    """<lines>, each ending in a newline, on one line as flat_text flattens
    them; "" for none."""
    return flat_text("".join(line + "\n" for line in lines or []))


def md_section(lines: List[str], heading: str) -> Optional[List[str]]:
    """The lines after the first line that is exactly <heading> (trailing
    whitespace allowed), up to the next heading of the same or higher level;
    None when the heading is absent, so a missing section is told apart from
    an empty one. Only a line outside a fenced code block, by
    orch.markdown's fenced rule, is read as a heading: a fenced
    heading-shaped line neither opens the section nor ends it, and is kept in
    its body."""
    level = len(heading) - len(heading.lstrip("#"))
    section: Optional[List[str]] = None
    for line, state in zip(lines, fenced(lines)):
        if section is not None:
            match = _HEADING.match(line) if state == 0 else None
            if match and len(match.group(1)) <= level:
                break
            section.append(line)
        elif state == 0 and line.rstrip(SPACE) == heading:
            section = []
    return section


def md_section_first_block(lines: List[str], heading: str) -> List[str]:
    """The lines of the first fenced code block in md_section's <heading>
    section, as orch.markdown's fenced rule reads fences, each with its
    leading whitespace stripped, so an indented block reads the same as a flush one;
    none when the section has no fence or the heading is absent."""
    section = md_section(lines, heading) or []
    block: Optional[List[str]] = None
    for line, state in zip(section, fenced(section)):
        if state == FENCE_DELIMITER:
            if block is not None:
                break
            block = []
        elif block is not None:
            block.append(line.lstrip(SPACE))
    return block or []


def step_section(path: str, step: str) -> str:
    """step_section_of the lines of the file at <path>, read as orch.common's
    file_lines reads them: "" when the file cannot be read, as for one with
    no such heading. A rule that must tell the two apart reads the file
    through judge_files and calls step_section_of on the lines it is
    given."""
    return step_section_of(file_lines(path), step)


def step_section_of(lines: List[str], step: str) -> str:
    """The section of the first "## <n>. <step>" heading of <lines> (trailing
    whitespace allowed), whatever number the step sits at, on one line as
    flat_text flattens its lines; "" when they have no such heading. A line
    inside a fenced code block is no heading (unfenced_lines)."""
    shape = re.compile("## [0-9]+\\. " + re.escape(step) + SPACE_CLASS + "*")
    for _, line in unfenced_lines(lines):
        if shape.fullmatch(line):
            section = md_section(lines, line.rstrip(SPACE)) or []
            return flat_lines(section)
    return ""


def skill_top_files(root: str) -> List[str]:
    """Every .md file directly in a <root>/skills/<name>/ directory, SKILL.md
    and reference files alike, each path under <root> as given, in byte order
    (the C locale's glob order). It never descends into
    subdirectories or lists other files, so a file added beside a SKILL.md
    needs no registration."""
    return [path for path in sorted_glob(root, "skills/*/*.md") if os.path.isfile(path)]


def skill_entry_files(root: str) -> List[str]:
    """Every <root>/skills/<name>/SKILL.md that is a file, each skill's
    entrypoint and never a reference file beside it, in byte order
    (sorted_glob)."""
    return [path for path in sorted_glob(root, "skills/*/SKILL.md") if os.path.isfile(path)]


def sorted_glob(root: str, pattern: str) -> List[str]:
    """The paths <root>/<pattern> globs to, in byte order (the C locale's
    glob order)."""
    cache = _LINT_CACHE
    if cache is not None:
        key = (root, pattern)
        glob_cache = cache["glob"]
        cached = glob_cache.get(key)
        if cached is not None:
            return list(cached)
        result = sorted(glob.glob(glob.escape(root) + "/" + pattern),
                        key=lambda path: path.encode("utf-8", "surrogateescape"))
        glob_cache[key] = result
        return list(result)
    return sorted(glob.glob(glob.escape(root) + "/" + pattern),
                  key=lambda path: path.encode("utf-8", "surrogateescape"))


def agent_files(root: str) -> List[str]:
    """Every agents/*.md file under <root>, in byte order (sorted_glob)."""
    return [path for path in sorted_glob(root, "agents/*.md") if os.path.isfile(path)]


def skill_and_agent_top_files(root: str) -> List[str]:
    """Every skill_top_files file, then every agents/*.md file, each a file
    under <root>, each kind in byte order (sorted_glob)."""
    return skill_top_files(root) + agent_files(root)


def command_files(root: str) -> List[str]:
    """Every commands/*.md file under <root>, in byte order
    (sorted_glob)."""
    return [path for path in sorted_glob(root, "commands/*.md") if os.path.isfile(path)]


def tree_files(root: str, places: Sequence[str], suffix: str = "",
               links: bool = True) -> List[str]:
    """Every file under each of <places> in <root> whose name ends in
    <suffix>, at any depth, each a path under <root>, all in byte order, as
    find lists them through sort. A symbolic link to a file is listed unless
    <links> is False, as `find -type f` leaves it out; a link to a directory
    is never descended into."""
    cache = _LINT_CACHE
    if cache is not None:
        key = (root, tuple(places), suffix, links)
        tree_cache = cache["tree"]
        cached = tree_cache.get(key)
        if cached is not None:
            return list(cached)
    found: List[str] = []
    for place in places:
        for folder, _, names in os.walk(root + "/" + place):
            paths = (folder + "/" + name for name in names if name.endswith(suffix))
            found += [path for path in paths
                      if os.path.isfile(path) and (links or not os.path.islink(path))]
    result = sorted(found, key=lambda path: path.encode("utf-8", "surrogateescape"))
    if cache is not None:
        cache["tree"][key] = result
        return list(result)
    return result


def skill_and_agent_tree_files(root: str) -> List[str]:
    """Every .md file under <root>'s skills/ and agents/, at any depth, each
    a path under <root>, all in byte order."""
    return tree_files(root, ("skills", "agents"), ".md")


def walked_files(root: str, path: str) -> List[str]:
    """The files `grep -r` reads for the argument <path> under <root>, each
    under <root> as "<path>/...": <path> itself when it is a file, else every
    file beneath it, in byte order within each directory, never following a
    symbolic link met on the way; none when <path> is absent."""
    cache = _LINT_CACHE
    if cache is not None:
        key = (root, path)
        walk_cache = cache["walk"]
        cached = walk_cache.get(key)
        if cached is not None:
            return list(cached)
    full = os.path.join(root, path)
    if os.path.isfile(full):
        result = [path]
    elif not os.path.isdir(full):
        result = []
    else:
        files: List[str] = []
        try:
            entries = sorted(os.scandir(full), key=lambda entry: os.fsencode(entry.name))
        except OSError:
            entries = []
        for entry in entries:
            if entry.is_symlink():
                continue
            if entry.is_dir():
                files += walked_files(root, path + "/" + entry.name)
            elif entry.is_file():
                files.append(path + "/" + entry.name)
        result = files
    if cache is not None:
        cache["walk"][key] = result
        return list(result)
    return result


def skill_description(path: str) -> str:
    """skill_description_of the lines of the file at <path>, read as
    orch.common's file_lines reads them: "" when the file cannot be read, as
    for one with no description. A rule that must tell the two apart reads
    the file through judge_files and calls skill_description_of on the lines
    it is given."""
    return skill_description_of(file_lines(path))


def skill_description_of(lines: List[str]) -> str:
    """The description: lines of the frontmatter of <lines> - the lines
    between a `---` fence on line 1 and the next `---`, every line after line
    1 when that fence never closes - joined by newlines; "" when they have no
    fence on line 1 or no such line."""
    frontmatter = lines[1:frontmatter_end(lines)]
    return "\n".join(line for line in frontmatter if line.startswith("description:"))


def name_line(path: str) -> str:
    """What follows "name: " on the first line of the file at <path> that
    starts with it, anywhere in the file; "" when no line does or the file
    cannot be read."""
    for line in file_lines(path):
        if line.startswith("name: "):
            return line[len("name: "):]
    return ""


def skill_body(path: str) -> List[str]:
    """The lines of the file at <path> after its frontmatter: every line
    after the `---` fence closing a `---` fence on line 1, the whole file
    when line 1 is no fence, none when that fence never closes or the file
    cannot be read."""
    lines = file_lines(path)
    end = frontmatter_end(lines)
    closes = 0 < end < len(lines)
    head = end + 1 if closes else end
    return lines[head:]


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
