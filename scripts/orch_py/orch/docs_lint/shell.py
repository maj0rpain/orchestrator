"""The docs linter's shell code and width rules: no plugin script pipes into a
quiet grep or into head, and no covered line is past 80 columns."""
from __future__ import annotations

import os
import re
from typing import List

from orch import shell_code, width
from orch.common import byte_lines, read_bytes

# The finding a rule's bytes become, as the bash printed them.
_DECODE = ("utf-8", "surrogateescape")
# awk's POSIX [[:space:]] in the C locale.
_SPACE = b" \t\n\v\f\r"
_LEADING = re.compile(b"^[" + _SPACE + b"]+")
_CONTINUED = re.compile(b"^q[" + _SPACE + b"]+")
_OPEN_PIPE = re.compile(b"\\|[" + _SPACE + b"]*$")
_WORD_SPLIT = re.compile(b"[" + _SPACE + b"]+")
_HEAD = re.compile(b"^head([);&|]|$)")
_QUOTES = re.compile(b"^[\"']+")
_QUIET = (re.compile(b"^-[A-Za-z0-9]*[qm]"), re.compile(b"^--(quiet|silent)$"),
          re.compile(b"^--max-count(=|$)"))
# What a || becomes before the words are split on |, as awk's SUBSEP.
_OR = b"\x1c"


def _shell_files(root: str) -> List[bytes]:
    """Each *.sh under <root>/scripts that is no directory, as
    `find scripts -name '*.sh' | sort` lists it from <root>: its path inside
    the root, in the order the locale's collation gives the paths."""
    top = os.fsencode(root)
    scripts = os.path.join(top, b"scripts")
    if os.path.islink(scripts):
        return []
    found: List[bytes] = []
    for directory, _, names in os.walk(scripts):
        for name in names:
            path = os.path.join(directory, name)
            if name.endswith(b".sh") and not os.path.isdir(path):
                found.append(os.path.relpath(path, top))
    return sorted((rel for rel in found if b"\n" not in rel), key=width.collation_key)


def _early_exit(segment: bytes) -> bool:
    """Whether <segment>, the words view after one |, starts a quiet grep or
    a head before its next ;, && or ||."""
    cut = len(segment)
    for stop in (b";", b"&&", _OR):
        k = segment.find(stop)
        if k != -1 and k < cut:
            cut = k
    found = [w for w in _WORD_SPLIT.split(segment[:cut])]
    j = 0
    while j < len(found) and found[j] == b"":
        j += 1
    if j < len(found) and _HEAD.search(found[j]):
        return True
    if j >= len(found) or found[j] != b"grep":
        return False
    for option in found[j + 1:]:
        option = _QUOTES.sub(b"", option, count=1)
        if any(quiet.search(option) for quiet in _QUIET):
            return True
    return False


# orch.sh runs under `set -euo pipefail`, and so does the bash test machinery
# (the test runners, their shared setup and the gh fake the sections source).
# In `printf '%s\n' "$v" | grep -q y`, grep exits as soon as it matches; a
# writer still writing later lines is killed by SIGPIPE and exits 141, and
# pipefail turns that into a false "no" although grep matched. It needs load to
# land, so it shows as a rare flake (#987). head exits the same way once it has
# its lines, and a writer with more than a pipe holds left to send fails on
# every run (#1019). The safe form passes the value as a herestring,
# `grep -q y <<<"$v"`, written in full before grep runs, and cuts lines with a
# reader of all its input, `awk -v n=1 'NR<=n'`. Every .sh under scripts/ is
# scanned, whether or not it sets pipefail, test runners included:
# orch_test.sh's section guard fails a section that writes to stderr, and a
# killed writer's "Broken pipe" is such a write (#2291). A pipe is a single |,
# never ||. The quiet flags are -q or -m in any short-flag bundle or as a word,
# --quiet, --silent and --max-count, anywhere among that grep's words up to the
# next |, ;, && or ||. head is flagged whatever its flags, when it is the first
# word after the pipe, ending at whitespace, ), ;, &, | or the line's end, so
# `| header` is not. There are no exemptions. Each line is judged through
# orch.shell_code's words view: its comment is dropped and every quoted string
# collapsed, so a |, grep, option or # inside a string or comment counts for
# nothing, while the code inside $(...) in a string is still read. A pipe
# continued onto the next line, with \ or without, is joined to the grep or
# head that starts the next line.
def scan_early_exit_pipe(root: str) -> List[str]:
    """"<file>:<line>: <text>" for each line of a script under <root>'s
    scripts/ that pipes into a quiet grep or into head, <text> the raw line
    with leading whitespace trimmed; the pipe-continued state resets at each
    file's first line."""
    findings: List[str] = []
    top = os.fsencode(root)
    for rel in _shell_files(root):
        lines = byte_lines(read_bytes(os.path.join(top, rel)))
        continued = False
        for number, (line, words) in enumerate(zip(lines, shell_code.words(lines)), 1):
            view = words.replace(b"||", _OR)
            segments = view.split(b"|")[1:]
            if continued:
                view = _CONTINUED.sub(b"", view, count=1)
                segments = view.split(b"|")
            continued = bool(_OPEN_PIPE.search(view))
            if any(_early_exit(segment) for segment in segments):
                text = _LEADING.sub(b"", line, count=1)
                findings.append(b"%s:%d: %s" % (rel, number, text))
    return [finding.decode(*_DECODE) for finding in findings]


def scan_line_width(root: str) -> List[str]:
    """"<file>:<line>: <length> columns, past 80" for each covered,
    non-exempt line under <root> longer than 80: orch.width's root scan, the
    one rule, whose CONTRIBUTING Develop paragraph states the width and the
    files it covers."""
    return [finding.decode(*_DECODE)
            for finding in width.root_findings(os.path.realpath(root))]
