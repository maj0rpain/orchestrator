"""The docs linter's host capabilities rules (#127): skills describe
capabilities and point at one reference, docs/host-capabilities.md, that maps
each capability to each host, so a host without Claude Code's tools can still
follow them. Every skill, and every agent that invokes a mattpocock-skills
skill, points at the reference; no skill or agent names a skill by its
Claude-scoped name or hardcodes a host ask-tool name; and the reference keeps
its shape: every table row filled, its Agent settings section before its
Fallbacks and linked from the table (#1359), the stdin and long-command rows'
Junie cells **Unverified** (#2003, #1986), and the fallbacks for opening a
report (#1309) and running a subagent pool (#3118), named at each pool site."""
from __future__ import annotations

import os
import re
from typing import Iterator, List, Optional, Pattern, Tuple

from orch.common import lines_of
from orch.docs_lint.markdown import (SPACE, file_lines, file_text, flat_text, md_section,
                                    skill_md_files, step_section)
from orch.docs_lint.names import sorted_glob, text_lines
from orch.docs_lint.orch_sh import relative

REFERENCE = "docs/host-capabilities.md"


# An agent brief names host capabilities as a skill does (#157); only one that
# invokes a mattpocock-skills skill must point at the reference, since the
# others name no capability a host could lack.
MATTPOCOCK_SKILL = re.compile("mattpocock-skills:[a-z]")


def scan_capability_pointer(root: str) -> List[str]:
    """Each skill, and each agent that invokes a mattpocock-skills skill,
    that never points at the reference."""
    found: List[str] = []
    for path in sorted_glob(root, "skills/*/SKILL.md") + sorted_glob(root, "agents/*.md"):
        if not os.path.isfile(path):
            continue
        text = file_text(path)
        is_agent = relative(root, path).startswith("agents/")
        if (not is_agent or MATTPOCOCK_SKILL.search(text)) and REFERENCE not in text:
            found.append(relative(root, path) + ": never points at " + REFERENCE)
    return found


def skill_and_agent_files(root: str) -> List[str]:
    """Every skill file, then every agents/*.md file, each a file under
    <root>, in the order the bash globs list them."""
    return skill_md_files(root) + [path for path in sorted_glob(root, "agents/*.md")
                                   if os.path.isfile(path)]


def matching_lines(root: str, pattern: Pattern[str]) -> Iterator[Tuple[str, int, str]]:
    """(file under <root>, line number, line) for each line of a skill or
    agent file that <pattern> matches, as grep -n reads them."""
    for path in skill_and_agent_files(root):
        for number, line in enumerate(text_lines(path), 1):
            if pattern.search(line):
                yield relative(root, path), number, line


# Junie has no plugin scope, so a skill names its siblings bare (orch-flow); the
# Claude-scoped form is only ever the generic orchestrator:<name>.
CLAUDE_SCOPED = re.compile("orchestrator:orch-")


def scan_claude_scoped_names(root: str) -> List[str]:
    """Each line of a skill or agent file that names a skill by its
    Claude-scoped name, with its number and text."""
    return ["%s: names a skill by its Claude-scoped name: %d:%s" % found
            for found in matching_lines(root, CLAUDE_SCOPED)]


# Skills and agents describe the ask capability and point at the reference,
# never naming a host's ask tool.
ASK_TOOL = re.compile(r"\b(AskUserQuestion|ask_user|ask_question)\b")


def scan_ask_tool_names(root: str) -> List[str]:
    """Each line of a skill or agent file that hardcodes a host ask-tool name
    (AskUserQuestion, ask_user, ask_question), with its number."""
    return ["%s:%d: hardcodes host ask-tool name (use %s)" % (path, number, REFERENCE)
            for path, number, _ in matching_lines(root, ASK_TOOL)]


def reference_lines(root: str) -> Optional[List[str]]:
    """The lines of <root>'s reference, as the bash's awk reads them: None
    when the file cannot be opened, where awk dies before its END block and
    prints nothing; none for a directory, which awk skips."""
    path = os.path.join(root, REFERENCE)
    if os.path.isdir(path):
        return []
    try:
        with open(path, "rb") as handle:
            data = handle.read()
    except OSError:
        return None
    return lines_of(data.decode("utf-8", "surrogateescape"))


def cell(line: str, number: int) -> str:
    """Field <number> of a table line split on its pipes, counted from 1 as
    awk -F'|' counts them, the text before the first pipe field 1; "" past
    the last."""
    fields = line.split("|")
    return fields[number - 1] if number <= len(fields) else ""


AGENT_SETTINGS = re.compile("## Agent settings[" + SPACE + "]*")
FALLBACKS = re.compile("## Fallbacks[" + SPACE + "]*")


def scan_agent_settings_section(root: str) -> List[str]:
    """One line when the reference has no ## Agent settings heading or has
    it after ## Fallbacks, and one when it has no Start a fresh subagent row
    or that row's Claude Code cell does not link to #agent-settings.
    Structure only (ADR-0027): the rule's wording is left to review."""
    lines = reference_lines(root)
    if lines is None:
        return []
    settings = fallbacks = 0
    row = linked = False
    for number, line in enumerate(lines, 1):
        if AGENT_SETTINGS.fullmatch(line) and not settings:
            settings = number
        if FALLBACKS.fullmatch(line) and not fallbacks:
            fallbacks = number
        if line.startswith("| Start a fresh subagent |"):
            row = True
            linked = linked or "(#agent-settings)" in cell(line, 3)
    found: List[str] = []
    if not settings:
        found.append(REFERENCE + ": has no ## Agent settings section")
    elif fallbacks and fallbacks < settings:
        found.append(REFERENCE + ": ## Agent settings is not before ## Fallbacks")
    if not row:
        found.append(REFERENCE + ": has no Start a fresh subagent row")
    elif not linked:
        found.append(REFERENCE + ": the Start a fresh subagent Claude Code cell does not link to"
                     " #agent-settings")
    return found


# The reference maps each capability to each host, so every row carries the
# capability and all three hosts' cells, filled, and no stray pipe.
SEPARATOR = re.compile(r"\| *---")
BLANK_CELL = re.compile(" *")


def scan_capability_table(root: str) -> List[str]:
    """Each table row of the reference off the rule, with its line: one
    whose pipes do not give four cells, or one with a cell of spaces alone."""
    found: List[str] = []
    for number, line in enumerate(reference_lines(root) or [], 1):
        if not line.startswith("|") or SEPARATOR.match(line):
            continue
        fields = line.split("|")
        if len(fields) != 6:
            found.append("%s:%d: a row with %d cells, not 4"
                         % (REFERENCE, number, len(fields) - 2))
        elif any(BLANK_CELL.fullmatch(field) for field in fields[1:5]):
            found.append("%s:%d: a row with an empty cell" % (REFERENCE, number))
    return found


# The rows whose Junie cell is **Unverified**: a stray stdin read ending
# instead of hanging (#2003), and a long command run in the foreground (#1986).
STDIN_ROW = "A stray stdin read in a Bash call ends instead of hanging"
LONG_ROW = "Run a long command"


def scan_row_unverified(root: str, row: str) -> List[str]:
    """One line when no table row of the reference has the Capability cell
    <row>, matched with its spaces trimmed and exactly, or when a row that
    has it lacks **Unverified** in its Junie CLI cell."""
    lines = reference_lines(root)
    if lines is None:
        return []
    found = bad = False
    for line in lines:
        if line.startswith("|") and cell(line, 2).strip(" ") == row:
            found = True
            bad = bad or "**Unverified**" not in cell(line, 4)
    if not found:
        return ["%s: no %s row" % (REFERENCE, row)]
    if bad:
        return ["%s: %s row's Junie cell not **Unverified**" % (REFERENCE, row)]
    return []


def scan_capability_fallback(root: str, capability: str, phrase: str,
                             complaint: str) -> List[str]:
    """One line when the reference has no row for <capability>, one when its
    Fallbacks have no ### subsection of that name, and one when that
    subsection, read flattened, lacks <phrase> in any case, ending in the
    <complaint> words."""
    path = os.path.join(root, REFERENCE)
    found: List[str] = []
    if "| %s |" % capability not in file_text(path):
        found.append("%s: no row for %s" % (REFERENCE, capability))
    fallback = md_section(file_lines(path), "### " + capability)
    if fallback is None:
        found.append("%s: no fallback for %s" % (REFERENCE, capability))
    elif phrase.lower() not in flat_text("".join(line + "\n" for line in fallback)).lower():
        found.append("%s: the fallback for %s %s" % (REFERENCE, capability, complaint))
    return found


# Opening the test audit's report is a host capability: a row in the
# reference, with a fallback subsection that gives the Markdown summary in its
# place.
OPEN_REPORT = "Open a report in the browser"


def scan_report_capability(root: str) -> List[str]:
    """scan_capability_fallback for opening the report, its fallback naming
    a Markdown summary."""
    return scan_capability_fallback(root, OPEN_REPORT, "markdown summary",
                                    "gives no Markdown summary")


POOL = "Run a subagent pool"
# Each pool site: its skill and the numbered step that starts the pool, read
# as that one section.
POOL_SITES = (("quick-autopilot", "Run one agent per issue"), ("audit-code", "Hunt"),
              ("audit-docs", "Hunt"), ("audit-tests", "Hunt"))


def scan_subagent_pool(root: str) -> List[str]:
    """scan_capability_fallback for running a subagent pool, its fallback
    naming foreground batches, then one line per pool site (orch-quick-
    autopilot's step 3, the Hunt step of each audit skill) whose skill is
    missing or whose step does not name the capability. Structure only,
    never a site's wording (ADR-0027)."""
    found = scan_capability_fallback(root, POOL, "foreground batches",
                                     "names no foreground batches")
    for skill, step in POOL_SITES:
        path = "skills/orch-%s/SKILL.md" % skill
        if not os.path.isfile(os.path.join(root, path)):
            found.append(path + ": missing")
        elif POOL not in step_section(os.path.join(root, path), step):
            found.append("%s: the %s step does not name %s" % (path, step, POOL))
    return found
