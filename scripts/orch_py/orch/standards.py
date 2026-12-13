"""The Standards module: a concept module with no noun of its own, holding
the Standards resolution - the list of standards documents both reviewers'
prompts end with. The review noun's `review standards` prints it and
doctor's Standards declaration check reports it, each reading the Resolution
record standards_resolution returns. It imports neither the review noun
(orch.review) nor the doctor noun (orch.doctor), so doctor reads it without
the review noun's import graph.

The resolution takes a `Standards:` declaration in the root files when one
exists, each entry checked (standards_declared), else the two-hop crawl of
the .md paths the root files mention (standards_mentions), over the one
paragraph parse (standards_paragraphs). A declaration it rejects comes back
as a Rejected record carrying the entry it stopped at and the reason; nothing
here dies, so each caller chooses how to report it.
"""
from __future__ import annotations

import os
import re
from typing import List, NamedTuple, Optional, Tuple

from orch.common import (FENCE_DELIMITER, IN_FENCE, SPACE, SPACE_CLASS, fenced, lines_of,
                         read_raw, trim, unfenced_lines)

# A URL's scheme: a letter, then any letters, digits, +, . or -, then a colon.
URL_SCHEME = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*:")
# A backticked span, or a Markdown link's target, as grep -oE finds them.
MENTION = re.compile(r"`[^`]+`|\]\([^)]+\)")
SPAN = re.compile(r"`[^`]+`")
# Where a link's target ends: its first whitespace, a title after it.
BLANK_RUN = re.compile(SPACE_CLASS)
# A heading's closing #s, after whitespace, then any trailing whitespace.
CLOSING_HASHES = re.compile(r"%s+#+%s*$" % (SPACE_CLASS, SPACE_CLASS))
# The root files the resolution reads, the second pair only when the repo has
# neither of the first.
ROOT_FILES = (("CLAUDE.md", "AGENTS.md"), ("CODING_STANDARDS.md", "CONTRIBUTING.md"))


def standards_is_heading(line: str) -> bool:
    """The one ATX heading rule: 1 to 6 #s, at most 3 spaces in, then a
    space, a tab or the line's end."""
    if not re.match(r" {0,3}#", line):
        return False
    h = line.lstrip(" ")
    hashes = len(h) - len(h.lstrip("#"))
    return hashes <= 6 and (len(h) == hashes or h[hashes] in " \t")


def standards_heading_text(line: str) -> str:
    """A heading's text: surrounding whitespace and closing #s trimmed."""
    h = line.lstrip(" ").lstrip("#")
    return trim(CLOSING_HASHES.sub("", h, count=1))


def standards_paragraphs(root: str, relative: str) -> List[Tuple[bool, str]]:
    """The paragraphs of the repo file <relative>, each (fenced, its lines
    joined by spaces), none when it cannot be read. A paragraph ends at a
    blank line (inside a fence or out), an ATX heading outside a fence or a
    fence delimiter line; a heading is a paragraph of its own; lines inside
    a fence join into fenced paragraphs; delimiter lines are in no
    paragraph. Each line's one trailing CR is dropped."""
    text = read_raw(os.path.join(root, relative))
    found: List[Tuple[bool, str]] = []
    joined: List[str] = []
    kind = False

    def flush() -> None:
        if joined:
            found.append((kind, " ".join(joined)))
        del joined[:]

    rows = [line[:-1] if line.endswith("\r") else line for line in lines_of(text or "")]
    for line, fence in zip(rows, fenced(rows)):
        if fence == FENCE_DELIMITER or (fence == IN_FENCE and not trim(line)):
            flush()
        elif fence == IN_FENCE:
            kind = True
            joined.append(line)
        elif standards_is_heading(line):
            flush()
            found.append((False, line))
        elif not trim(line):
            flush()
        else:
            kind = False
            joined.append(line)
    flush()
    return found


def standards_heading_count(root: str, relative: str, heading: str) -> Optional[int]:
    """How many ATX headings of the repo file <relative> read exactly
    <heading>; None when the file cannot be read, never counted as none.
    Lines inside a fenced code block, blank ones and its delimiters too, are
    no headings."""
    text = read_raw(os.path.join(root, relative))
    if text is None:
        return None
    return sum(1 for _, line in unfenced_lines(lines_of(text))
               if standards_is_heading(line) and standards_heading_text(line) == heading)


def standards_resolve(base: str, target: str) -> Optional[str]:
    """The repo-relative path <target> names, taken against <base> (a
    repo-relative directory, "" for the repo root), its # fragment dropped;
    None for a URL, an absolute path, a path holding whitespace, one that
    leaves the repo, or one not ending in .md."""
    target = target.partition("#")[0]
    if not target or target.startswith("/") or any(c in SPACE for c in target):
        return None
    if URL_SCHEME.match(target) or not target.endswith(".md"):
        return None
    out: List[str] = []
    for seg in ("%s/%s" % (base, target)).split("/"):
        if seg in ("", "."):
            continue
        if seg == "..":
            if not out:
                return None
            out.pop()
        else:
            out.append(seg)
    return "/".join(out) or None


def standards_mentions(root: str, relative: str) -> List[str]:
    """The repo-relative .md paths the repo file <relative> mentions, in
    backticks (against the repo root) or as Markdown links (against its
    directory), in the order they appear. Backticks pair per paragraph, so a
    span may wrap a line break and a stray backtick never pairs across a
    blank line."""
    directory = relative.rpartition("/")[0]
    found = []
    for _, paragraph in standards_paragraphs(root, relative):
        for mention in MENTION.findall(paragraph):
            if mention.startswith("`"):
                path = standards_resolve("", mention[1:-1])
            else:
                link = BLANK_RUN.split(mention[2:-1], maxsplit=1)[0]
                link = link[1:] if link.startswith("<") else link
                link = link[:-1] if link.endswith(">") else link
                path = standards_resolve(directory, link)
            if path is not None:
                found.append(path)
    return found


def standards_inside(root: str, relative: str) -> bool:
    """Whether the repo path <relative> is an existing file that, every
    symlink followed, lies under the repo's physical root."""
    path = os.path.join(root, relative)
    if not os.path.isfile(path):
        return False
    return os.path.realpath(path).startswith(os.path.realpath(root) + "/")


def standards_declared(root: str, entry: str) -> Optional[str]:
    """Why the declared <entry> is rejected, or None when it is a
    repo-relative path naming a regular file inside the repo, optionally
    with a #Heading naming one section that matches exactly once. An entry
    with a #Heading whose file cannot be read is rejected as `could not read
    <path>`, never as a missing heading."""
    named = "Standards entry `%s`" % entry
    if entry.startswith("/"):
        return "%s is an absolute path (want a repo-relative path)" % named
    if URL_SCHEME.match(entry):
        return "%s is a URL (want a repo-relative path)" % named
    path, hashed, heading = entry.partition("#")
    depth = 0
    for seg in path.split("/"):
        if seg == "..":
            depth -= 1
            if depth < 0:
                return "%s leaves the repo (want a path inside it)" % named
        elif seg not in ("", "."):
            depth += 1
    full = "%s/%s" % (root, path)
    if not os.path.exists(full):
        return "%s names a missing file" % named
    if not os.path.isfile(full):
        return "%s is not a regular file" % named
    if not standards_inside(root, path):
        return "%s leaves the repo (want a path inside it)" % named
    if not hashed:
        return None
    n = standards_heading_count(root, path, heading)
    if n is None:
        return "%s: could not read %s" % (named, full)
    if n < 1:
        return "%s names a missing heading" % named
    if n != 1:
        return "%s names an ambiguous heading (matches %d times)" % (named, n)
    return None


class Rejected(NamedTuple):
    """A declaration the resolution rejects: the declared entry it stopped
    at, None when the Standards: paragraph has no backticked entries, and
    the reason, the message without its `orch: ` prefix."""

    entry: Optional[str]
    reason: str


class Resolution(NamedTuple):
    """The Standards resolution of a checkout: the root file declaring
    Standards:, "" when the list is crawled; the list, empty on a rejection;
    and the rejection, None unless the declaration is rejected."""

    declared_in: str
    paths: List[str]
    rejected: Optional[Rejected]


def standards_resolution(root: str) -> Resolution:
    """The Standards resolution of the checkout at <root>: a declaration in
    the root files when one exists, else the crawl - CLAUDE.md and
    AGENTS.md, or with neither CODING_STANDARDS.md and CONTRIBUTING.md, then
    the .md paths they mention, then the ones those mention: two hops, never
    a third, each path listed once at its first place and only when it lies
    inside the repo. A declaration's entries are listed as written, in
    order, duplicates included; the first entry rejected ends it."""
    listed: List[str] = []
    for names in ROOT_FILES:
        listed = [name for name in names if standards_inside(root, name)]
        if listed:
            break
    for name in listed:
        declaration = next((text for fence, text in standards_paragraphs(root, name)
                            if not fence and text.startswith("Standards:")), None)
        if declaration is None:
            continue
        entries = [span[1:-1] for span in SPAN.findall(declaration)]
        if not entries:
            reason = "%s declares Standards: with no entries (want backticked paths)" % name
            return Resolution(name, [], Rejected(None, reason))
        for entry in entries:
            reason = standards_declared(root, entry)
            if reason is not None:
                return Resolution(name, [], Rejected(entry, reason))
        return Resolution(name, entries, None)
    hop = list(listed)
    for _ in range(2):
        found: List[str] = []
        for name in hop:
            for path in standards_mentions(root, name):
                if path not in listed and standards_inside(root, path):
                    listed.append(path)
                    found.append(path)
        hop = found
    return Resolution("", listed, None)
