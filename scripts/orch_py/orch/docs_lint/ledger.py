"""The docs linter's durations file rule (#3180): the ledger,
scripts/test/section-durations.tsv, holds one fresh line per section, per
other suite and for shellcheck, and none for anything else.

Its verdict is test_tree.sh's, read the way that file reads the test tree:
all.sh's suites list (suites_read), the section files and their fingerprints
(ledger_fingerprints, ledger_fingerprints_all) and the freshness states
(ledger_states), each ported here word for word, and shown equal to the bash
by a parity test. section-durations.sh keeps writing the file through the
bash; this module dies with the rule when #3951 removes the bash test
machinery. The full run skips the rule while section-durations.sh records the
file (DOCS_LINT_RECORDING), so the suite it measures does not fail on the very
lines being replaced."""
from __future__ import annotations

import glob
import os
import re
from typing import Dict, List, NamedTuple, Optional, Tuple

from orch.common import byte_lines, read_bytes
from orch.docs_lint.checks import Check, Run, nothing
from orch.wait import blob_hash

LEDGER_FILE = "scripts/test/section-durations.tsv"
_HEADER = b"# --- "
# read's default IFS, which splits all.sh's suites list into words.
_IFS = re.compile("[ \t\n]+")
_DIGITS = re.compile("[0-9]+")
STALE_FIX = "run scripts/dev/section-durations.sh --stale"
FULL_FIX = "run the full refresh (scripts/dev/section-durations.sh with no argument)"


def _lines(path: str) -> List[str]:
    """The lines of the file at <path> as awk reads its records, read
    through surrogateescape; none when it cannot be read."""
    return [line.decode("utf-8", "surrogateescape") for line in byte_lines(read_bytes(path))]


def suites_read(file: str, suite_dir: str) -> Tuple[List[str], str]:
    """The suites list of the one `suites=(...)` line of the all.sh at
    <file>, split as bash's read splits it, and "" - or no suites and the
    message saying why: no such line or more than one, an empty list, or a
    name that is no file in <suite_dir>. A missing <file> reads as an empty
    list, as the bash's failed grep leaves it."""
    found = [line for line in _lines(file) if line.startswith("suites=(")]
    if os.path.isfile(file) and len(found) != 1:
        return [], "%s holds %d suites=( lines, not one" % (file, len(found))
    listed = found[0][len("suites=("):].split(")", 1)[0] if found else ""
    suites = [word for word in _IFS.split(listed) if word]
    if not suites:
        return [], "%s holds an empty suites list" % file
    for name in suites:
        if not os.path.isfile(suite_dir + "/" + name):
            return [], "%s names %s, which is no file in %s" % (file, name, suite_dir)
    return suites, ""


def section_files(section_dir: str) -> List[str]:
    """The section files the walk reads: <section_dir>/harness.sh, then every
    other <section_dir>/*.sh but setup.sh, in byte order; the glob's own
    text when it matches nothing, as bash leaves an unmatched glob."""
    harness, setup = section_dir + "/harness.sh", section_dir + "/setup.sh"
    pattern = glob.escape(section_dir) + "/*.sh"
    matched = glob.glob(pattern) or [section_dir + "/*.sh"]
    return [harness] + sorted((path for path in matched if path not in (harness, setup)),
                              key=os.fsencode)


def _title(line: bytes) -> bytes:
    """A section header's title: its `# --- ` dropped, then its trailing
    spaces and dashes."""
    return line[len(_HEADER):].rstrip(b" -")


def _sections(files: List[str]) -> Optional[List[Tuple[bytes, bytes]]]:
    """Each section of <files>, in walk order: its title and its text, the
    file's preamble (the text before its first `# --- ` line) then its own
    lines. None when a file cannot be read."""
    sections: List[Tuple[bytes, List[bytes]]] = []
    for path in files:
        try:
            with open(path, "rb") as f:
                data = f.read()
        except OSError:
            return None
        preamble: List[bytes] = []
        text: Optional[List[bytes]] = None
        for line in byte_lines(data):
            if line.startswith(_HEADER):
                text = list(preamble)
                sections.append((_title(line), text))
            (preamble if text is None else text).append(line + b"\n")
    return [(title, b"".join(text)) for title, text in sections]


def ledger_fingerprints(test_dir: str, suites: List[str]) -> Optional[List[str]]:
    """One "<title><TAB><fingerprint>" line per test section in walk order
    (section_files of <test_dir>/orch), then per named suite file of
    <test_dir>: a section's fingerprint the git blob hash of its text, a
    suite's of its whole file. None when a file cannot be read."""
    sections = _sections(section_files(test_dir + "/orch"))
    if sections is None:
        return None
    for name in suites:
        try:
            with open(test_dir + "/" + name, "rb") as f:
                sections.append((name.encode("utf-8", "surrogateescape"), f.read()))
        except OSError:
            return None
    return ["%s\t%s" % (title.decode("utf-8", "surrogateescape"),
                        blob_hash(text.decode("utf-8", "surrogateescape")))
            for title, text in sections]


class Walk(NamedTuple):
    """ledger_fingerprints_all's result: its status (0, 1 for a failed
    suites list, 2 for a failed fingerprinting), the suites list's message,
    and the fingerprint lines."""

    status: int
    err: str
    lines: List[str]


def ledger_fingerprints_all(test_dir: str) -> Walk:
    """ledger_fingerprints of <test_dir> and every suite of its all.sh's
    suites list but orch_test.sh."""
    suites, err = suites_read(test_dir + "/all.sh", test_dir)
    if err:
        return Walk(1, err, [])
    fingerprints = ledger_fingerprints(test_dir, [s for s in suites if s != "orch_test.sh"])
    if fingerprints is None:
        return Walk(2, "", [])
    return Walk(0, "", fingerprints)


def _fields(line: str) -> List[str]:
    """<line>'s tab-separated fields, as awk -F'\\t' splits a record: none
    for an empty one."""
    return line.split("\t") if line else []


def ledger_states(fingerprints: List[str], durations: str) -> List[str]:
    """One "<title><TAB><state><TAB><lines>" line per title, as
    test_tree.sh's ledger_states prints them: first each title of the walk
    <fingerprints> as missing (no line of the durations file at <durations>),
    duplicated (more than one), stale (a line not four columns, or whose
    fingerprint differs) or fresh; then each title of the durations file the
    walk lacks, in line order, as orphaned, or shellcheck as fresh or
    duplicated; last shellcheck as missing when the file has no line for
    it."""
    fp: Dict[str, str] = {}
    for line in fingerprints:
        fields = _fields(line) or [""]
        fp.setdefault(fields[0], fields[1] if len(fields) > 1 else "")
    count: Dict[str, int] = {}
    shape: Dict[str, Tuple[int, str]] = {}
    for line in _lines(durations):
        fields = _fields(line)
        if not (len(fields) in (3, 4) and _DIGITS.fullmatch(fields[0])
                and _DIGITS.fullmatch(fields[1]) and fields[2]):
            continue
        title = fields[2]
        if title not in count:
            shape[title] = (len(fields), fields[3] if len(fields) == 4 else "")
        count[title] = count.get(title, 0) + 1
    states = []
    for title in fp:
        if title not in count:
            states.append("%s\tmissing\t0" % title)
            continue
        if count[title] > 1:
            state = "duplicated"
        elif shape[title] != (4, fp[title]):
            state = "stale"
        else:
            state = "fresh"
        states.append("%s\t%s\t%d" % (title, state, count[title]))
    for title in count:
        if title in fp:
            continue
        if title != "shellcheck":
            state = "orphaned"
        else:
            state = "duplicated" if count[title] > 1 else "fresh"
        states.append("%s\t%s\t%d" % (title, state, count[title]))
    if "shellcheck" not in count:
        states.append("shellcheck\tmissing\t0")
    return states


def _read_fields(line: str) -> List[str]:
    """<line> split as bash's `IFS=$'\\t' read -r t state n` splits it: tabs
    at either end dropped, a run of tabs one separator, the rest in the last
    field."""
    return re.split("\t+", line.strip("\t"), maxsplit=2)


def scan_ledger_fresh(root: str) -> List[str]:
    """The ledger is fresh: one line per section or suite with no line, per
    line with no section or suite, per stale line (no fingerprint, or one
    that no longer matches the text), per title on two lines, and one for a
    missing shellcheck line, each naming the command that fixes it:
    section-durations.sh --stale, or the full refresh for the missing line of
    shellcheck, which only a full refresh writes. A failed all.sh suites list
    or a failed fingerprinting is one line saying so, and no line is
    judged."""
    path = root + "/" + LEDGER_FILE
    if not os.path.isfile(path):
        return ["%s: missing; %s" % (LEDGER_FILE, FULL_FIX)]
    walk = ledger_fingerprints_all(root + "/scripts/test")
    if walk.status == 1:
        return ["scripts/test/all.sh: " + walk.err]
    if walk.status == 2:
        return [LEDGER_FILE + ": could not fingerprint the test text, so no line is judged"]
    found = []
    for line in ledger_states(walk.lines, path):
        title, state, lines = (_read_fields(line) + ["", ""])[:3]
        if state == "missing":
            if title == "shellcheck":
                found.append("%s: no shellcheck line; %s" % (LEDGER_FILE, FULL_FIX))
            else:
                found.append('%s: section or suite "%s" has no line; %s' % (
                    LEDGER_FILE, title, STALE_FIX))
        elif state == "duplicated":
            found.append('%s: title "%s" is on %s lines; %s' % (LEDGER_FILE, title, lines,
                                                                 STALE_FIX))
        elif state == "stale":
            found.append('%s: the line of "%s" is stale; %s' % (LEDGER_FILE, title, STALE_FIX))
        elif state == "orphaned":
            found.append('%s: the line of "%s" has no section or suite; %s' % (
                LEDGER_FILE, title, STALE_FIX))
    return found


def ledger_check(run: Run) -> Check:
    """The ledger rule's check against the run's root; or, while
    section-durations.sh records the file (DOCS_LINT_RECORDING set), a pass
    saying it is not judged. The full run alone makes it."""
    if run.env.get("DOCS_LINT_RECORDING", ""):
        return Check("the durations file's freshness is not judged while it is being recorded",
                     nothing)
    return Check("the durations file has one fresh line for every section, other suite and"
                 " shellcheck", scan_ledger_fresh)
