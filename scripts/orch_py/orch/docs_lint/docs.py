"""The docs linter's rules over the plugin's own docs: every docs/<path>.md a
skill or agent names exists (#901); the driver loop's steps a-f live once, in
docs/driver-loop.md (#901); every doc under docs/ is in CONTRIBUTING.md's
Layout map (#1008); and CLAUDE.md's Testing section names this repo's full
verification (ADR-0058, #1980)."""
from __future__ import annotations

import os
import re
from typing import List, Pattern

from orch.common import SPACE
from orch.docs_lint.markdown import (NotRead, judge_files, md_section, md_section_first_block,
                                     missing_finding, read_file, relative,
                                     skill_and_agent_tree_files, sorted_glob, text_lines,
                                     tree_files, unread_finding)
from orch.space_class import SPACE_CLASS

# --- docs/ paths resolve (#901) -----------------------------------------------

# A skill or agent that names a docs/<path>.md under the plugin root points a
# model at that file, so the file must exist. Directory references (docs/adr/)
# and placeholders (docs/adr/<file>.md) name no one file and are not checked.
# A path under the plugin root's variable or placeholder
# (${CLAUDE_PLUGIN_ROOT}/docs/, <plugin root>/docs/) is checked; one under any
# other directory is not ours.
DOCS_PATH = re.compile("(^|[^A-Za-z0-9_./-]|[}>]/)docs/[A-Za-z0-9_./<>*-]*\\.md")


def scan_docs_paths(root: str) -> List[str]:
    """Each docs/<path>.md a file under skills/ or agents/ names that does
    not exist, as "<file>:<line>: names missing <path>", one line per
    naming."""
    def judge(path: str, lines: List[str]) -> List[str]:
        found: List[str] = []
        for number, line in enumerate(lines, 1):
            if "docs/" not in line:
                continue
            for match in DOCS_PATH.finditer(line):
                named = "docs/" + match.group(0).split("docs/", 1)[1]
                if "<" in named or "*" in named or os.path.exists(root + "/" + named):
                    continue
                found.append("%s:%d: names missing %s" % (path, number, named))
        return found

    paths = [relative(root, path) for path in skill_and_agent_tree_files(root)]
    return judge_files(root, paths, "its docs/ paths", judge, reader=text_lines)


# --- one driver loop (#901) ---------------------------------------------------

# The driver loop's steps a-f live once, in docs/driver-loop.md under the plugin
# root, and the skills that run it point there. A loop step label in a skill or
# agent is a copy of the loop surviving outside the doc.
DRIVER_LOOP = "docs/driver-loop.md"
LOOP_LABELS = ("**a. Entry check.**", "**b. Pick the path.**", "**c. Fill the free slots.**",
               "**d. As each report returns**", "**e. On a merge conflict**",
               "**f. Verify the combined branch**")
# What an unread line names as unchecked, in the doc and outside it.
LABELS_PART = "its driver loop step labels"


def scan_driver_loop(root: str) -> List[str]:
    """For each loop step label in turn: a line when docs/driver-loop.md
    lacks it, then one per line of a file under skills/ or agents/ that
    carries it. The doc's missing or unread line comes first and stands for
    all its labels; the missing or unread lines of the files under skills/
    and agents/ come next, in file order."""
    found: List[str] = []
    lacking: List[str] = []
    doc = read_file(root, DRIVER_LOOP)
    if doc is NotRead.MISSING:
        found.append(missing_finding(DRIVER_LOOP))
    elif doc is NotRead.UNREAD:
        found.append(unread_finding(DRIVER_LOOP, LABELS_PART))
    else:
        lacking = [label for label in LOOP_LABELS if not any(label in line for line in doc)]
    hits_by_label = {label: [] for label in LOOP_LABELS}
    for full in skill_and_agent_tree_files(root):
        rel = relative(root, full)
        lines = read_file(root, rel, text_lines)
        if lines is NotRead.MISSING:
            found.append(missing_finding(rel))
            continue
        if lines is NotRead.UNREAD:
            found.append(unread_finding(rel, LABELS_PART))
            continue
        for label in LOOP_LABELS:
            hits_by_label[label].extend(
                "%s:%d: driver loop step label outside %s" % (rel, number, DRIVER_LOOP)
                for number, line in enumerate(lines, 1)
                if label in line
            )
    for label in LOOP_LABELS:
        if label in lacking:
            found.append("%s: missing loop step label %s" % (DRIVER_LOOP, label))
        found.extend(hits_by_label[label])
    return found


# --- docs/ in the Layout map (#1008) ------------------------------------------

# Every doc under docs/ has a line in CONTRIBUTING.md's Layout map, the code
# block of its ## Layout section, whose lines each start with the path they
# describe. A docs/*.md is listed when a line starts with its path. A
# docs/<dir>/ is listed when a line starts with docs/<dir>/ itself, or when
# every file under it is listed; no directory is exempt.
_AWK_FIELDS = re.compile("[ \t]+")


def layout_paths(lines: List[str]) -> List[str]:
    """The first word of each line of the Layout map's code block in <lines>,
    as awk splits it on blanks."""
    block = md_section_first_block(lines, "## Layout")
    words = (_AWK_FIELDS.split(line.strip(" \t")) for line in block)
    return [fields[0] for fields in words if fields[0]]


def files_under(root: str, folder: str) -> List[str]:
    """Every file under <root>/<folder> at any depth, each relative to
    <root>, in byte order, as find lists them through sort."""
    return [relative(root, path) for path in tree_files(root, (folder.rstrip("/"),))]


def scan_layout_map(root: str) -> List[str]:
    """Each docs/*.md and docs/<dir>/ the Layout map does not list, as
    "CONTRIBUTING.md: the Layout map does not list <path>", a partly listed
    directory followed by its unlisted files. A root with no docs directory
    gives nothing, its CONTRIBUTING.md never read."""
    if not os.path.isdir(root + "/docs"):
        return []

    def judge(contributing: str, lines: List[str]) -> List[str]:
        listed = set(layout_paths(lines))
        unlisted = contributing + ": the Layout map does not list "
        found = [unlisted + relative(root, path) for path in sorted_glob(root, "docs/*.md")
                 if os.path.isfile(path) and relative(root, path) not in listed]
        for path in sorted_glob(root, "docs/*/"):
            folder = relative(root, path)
            if not os.path.isdir(path) or folder in listed:
                continue
            files = files_under(root, folder)
            missing = [name for name in files if name not in listed]
            if missing == files:
                found.append(unlisted + folder)
            elif missing:
                found.append("%s%s (unlisted: %s)" % (unlisted, folder, " ".join(missing)))
        return found

    return judge_files(root, ("CONTRIBUTING.md",), "its Layout map", judge)


# --- this repo's verification commands (#1980) --------------------------------

# This repo's CLAUDE.md Testing section names its full verification (ADR-0058),
# the one command every ticket and the combined-branch check run here.
FULL = "Full verification"
BRANCH_LABEL = "Branch verification"
BRANCH = BRANCH_LABEL + ":"


def _with_command(label: str) -> Pattern[str]:
    """A line naming its command after `label`, written without its colon:
    the label, a colon, any whitespace (none included), then a non-whitespace
    character - the line as doctor's verification-line reader takes it."""
    return re.compile(re.escape(label) + ":" + SPACE_CLASS + "*[^" + re.escape(SPACE) + "]")


_FULL_COMMAND = _with_command(FULL)
_BRANCH_COMMAND = _with_command(BRANCH_LABEL)


def scan_repo_verification(root: str) -> List[str]:
    """One line when the Testing section of CLAUDE.md lacks its `Full
    verification: <command>` line, one for a bare `Branch verification:` line,
    and one for a Branch verification line outside the Testing section, each
    fault named once. Structure only, never wording
    (ADR-0027)."""
    def judge(path: str, lines: List[str]) -> List[str]:
        found: List[str] = []
        body = md_section(lines, "## Testing")
        if body is None:
            body = []
            found.append(path + ": has no ## Testing section")
        else:
            if not any(_FULL_COMMAND.match(line) for line in body):
                found.append("%s: the ## Testing section has no '%s: <command>' line" % (path, FULL))
        branch_lines = [line for line in lines if line.startswith(BRANCH)]
        if not branch_lines:
            return found
        if not all(_BRANCH_COMMAND.match(line) for line in branch_lines):
            found.append(path + ": a 'Branch verification:' line has no command")
        if sum(1 for line in body if line.startswith(BRANCH)) != len(branch_lines):
            found.append(path + ": a 'Branch verification:' line is outside the ## Testing section")
        return found

    return judge_files(root, ("CLAUDE.md",), "its verification lines", judge)
