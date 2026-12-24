"""The docs linter's host capabilities rules (#127): skills describe
capabilities and point at one reference, docs/host-capabilities.md, that maps
each capability to each host, so a host without Claude Code's tools can still
follow them. Every skill, and every agent that invokes a mattpocock-skills
skill, points at the reference; no skill or agent names a skill by its
Claude-scoped name or hardcodes a host ask-tool name; and the reference keeps
its shape: every table row filled, its Agent settings section before its
Fallbacks and linked from the table (#1359), the stdin and long-command rows'
Junie cells **Unverified** (#2003, #1986), and the fallbacks for opening a
report (#1309), running a subagent pool (#3118), named at each pool site, and
starting a fresh subagent, whose first tier is a defined agent (#4647)."""
from __future__ import annotations

import os
import re
from typing import Callable, List, Optional, Pattern, Sequence

from orch.common import file_lines
from orch.docs_lint.markdown import (agent_files, file_text, flat_lines, judge_files,
                                     matched_findings, md_section, readable_lines, relative,
                                     skill_and_agent_top_files, skill_entry_files,
                                     step_section_of, unread_finding)
from orch.markdown import unfenced_lines
from orch.space_class import SPACE_CLASS

REFERENCE = "docs/host-capabilities.md"


# An agent brief names host capabilities as a skill does (#157); only one that
# invokes a mattpocock-skills skill must point at the reference, since the
# others name no capability a host could lack.
MATTPOCOCK_SKILL = re.compile("mattpocock-skills:[a-z]")


def scan_capability_pointer(root: str) -> List[str]:
    """Each skill, and each agent that invokes a mattpocock-skills skill,
    that never points at the reference. A file that cannot be read gets one
    unread finding in place of its pointer."""
    found: List[str] = []
    for path in skill_entry_files(root) + agent_files(root):
        name = relative(root, path)
        lines = readable_lines(path)
        if lines is None:
            found.append(unread_finding(name, "its pointer at " + REFERENCE))
            continue
        text = "".join(line + "\n" for line in lines)
        is_agent = name.startswith("agents/")
        if (not is_agent or MATTPOCOCK_SKILL.search(text)) and REFERENCE not in text:
            found.append(name + ": never points at " + REFERENCE)
    return found


def skill_and_agent_lines(root: str, pattern: Pattern[str], needles: Sequence[str], what: str,
                          word: Callable[[str, int, str], str]) -> List[str]:
    """The finding lines of a rule that greps the skill and agent files, the
    one place that lists them: matched_findings over those files, which words
    each match through <word> and gives a file that cannot be read its unread
    finding, <what> unchecked, at its place."""
    paths = [relative(root, path) for path in skill_and_agent_top_files(root)]
    return matched_findings(root, paths, pattern, needles, what, word)


# Junie has no plugin scope, so a skill names its siblings bare (orch-flow); the
# Claude-scoped form is only ever the generic orchestrator:<name>. The literals
# are the one source of both the pattern and the scan's needles.
CLAUDE_SCOPED_PREFIXES = ("orchestrator:orch-",)
CLAUDE_SCOPED = re.compile("|".join(map(re.escape, CLAUDE_SCOPED_PREFIXES)))


def scan_claude_scoped_names(root: str) -> List[str]:
    """Each line of a skill or agent file that names a skill by its
    Claude-scoped name, with its number and text. A file that cannot be read
    gets one unread finding in place of its names."""
    return skill_and_agent_lines(
        root, CLAUDE_SCOPED, CLAUDE_SCOPED_PREFIXES, "its Claude-scoped skill names",
        lambda path, number, line:
            "%s: names a skill by its Claude-scoped name: %d:%s" % (path, number, line))


# Skills and agents describe the ask capability and point at the reference,
# never naming a host's ask tool. The names are the one source of both the
# pattern and the scan's needles.
ASK_TOOL_NAMES = ("AskUserQuestion", "ask_user", "ask_question")
ASK_TOOL = re.compile(r"\b(%s)\b" % "|".join(map(re.escape, ASK_TOOL_NAMES)))


def scan_ask_tool_names(root: str) -> List[str]:
    """Each line of a skill or agent file that hardcodes a host ask-tool name
    (AskUserQuestion, ask_user, ask_question), with its number. A file that
    cannot be read gets one unread finding in place of its names."""
    return skill_and_agent_lines(
        root, ASK_TOOL, ASK_TOOL_NAMES, "its ask-tool names",
        lambda path, number, _:
            "%s:%d: hardcodes host ask-tool name (use %s)" % (path, number, REFERENCE))


def reference_lines(root: str) -> Optional[List[str]]:
    """The lines of <root>'s reference: None when the file cannot be
    opened, so a check that reads it reports nothing; none for a directory,
    which reads as empty."""
    path = os.path.join(root, REFERENCE)
    if os.path.isdir(path):
        return []
    return readable_lines(path)


def cell(line: str, number: int) -> str:
    """Field <number> of a table line split on its pipes, counted from 1 as
    awk -F'|' counts them, the text before the first pipe field 1; "" past
    the last."""
    fields = line.split("|")
    return fields[number - 1] if number <= len(fields) else ""


AGENT_SETTINGS = re.compile("## Agent settings" + SPACE_CLASS + "*")
FALLBACKS = re.compile("## Fallbacks" + SPACE_CLASS + "*")


def scan_agent_settings_section(root: str) -> List[str]:
    """One line when the reference has no ## Agent settings heading or has
    it after ## Fallbacks, and one when it has no Start a fresh subagent row
    or that row's Claude Code cell does not link to #agent-settings. Only a
    line outside a fence is read as either heading (unfenced_lines); the row
    is read on any line, fenced or not.
    Structure only (ADR-0027): the rule's wording is left to review."""
    lines = reference_lines(root)
    if lines is None:
        return []
    unfenced = list(unfenced_lines(lines))
    settings = next((number for number, line in unfenced if AGENT_SETTINGS.fullmatch(line)), 0)
    fallbacks = next((number for number, line in unfenced if FALLBACKS.fullmatch(line)), 0)
    row = linked = False
    for line in lines:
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
    seen = bad = False
    for line in lines:
        if line.startswith("|") and cell(line, 2).strip(" ") == row:
            seen = True
            bad = bad or "**Unverified**" not in cell(line, 4)
    if not seen:
        return ["%s: no %s row" % (REFERENCE, row)]
    if bad:
        return ["%s: %s row's Junie cell not **Unverified**" % (REFERENCE, row)]
    return []


def scan_capability_fallback(root: str, capability: str,
                             *phrases: Tuple[str, str]) -> List[str]:
    """One line when the reference has no row for <capability>, one when its
    Fallbacks have no ### subsection of that name, and, for each (phrase,
    complaint) pair of <phrases> in order, one when that subsection, read
    flattened, lacks the phrase in any case, ending in the complaint words."""
    path = os.path.join(root, REFERENCE)
    found: List[str] = []
    if "| %s |" % capability not in file_text(path):
        found.append("%s: no row for %s" % (REFERENCE, capability))
    fallback = md_section(file_lines(path), "### " + capability)
    if fallback is None:
        found.append("%s: no fallback for %s" % (REFERENCE, capability))
        return found
    text = flat_lines(fallback).lower()
    found += ["%s: the fallback for %s %s" % (REFERENCE, capability, complaint)
              for phrase, complaint in phrases if phrase.lower() not in text]
    return found


# Opening the test audit's report is a host capability: a row in the
# reference, with a fallback subsection that gives the Markdown summary in its
# place.
OPEN_REPORT = "Open a report in the browser"


POOL = "Run a subagent pool"
# Each pool site: its skill and the numbered step that starts the pool, read
# as that one section.
POOL_SITES = (("quick-autopilot", "Run one agent per issue"), ("audit-code", "Hunt"),
              ("audit-docs", "Hunt"), ("audit-tests", "Hunt"))


def _scan_pool_site(root: str, skill: str, step: str) -> List[str]:
    """The line of the pool site orch-<skill>, whose <step> starts the pool:
    its skill missing or unread, or that step not naming the capability."""
    def judge(path: str, lines: List[str]) -> List[str]:
        if POOL in step_section_of(lines, step):
            return []
        return ["%s: the %s step does not name %s" % (path, step, POOL)]

    return judge_files(root, ("skills/orch-%s/SKILL.md" % skill,), "its %s step" % step, judge)


def scan_subagent_pool(root: str) -> List[str]:
    """scan_capability_fallback for running a subagent pool, its fallback
    naming foreground batches, then one line per pool site (orch-quick-
    autopilot's step 3, the Hunt step of each audit skill) whose skill is
    missing or whose step does not name the capability. A site's skill that
    exists but cannot be read gets its failed-read finding alone. Structure
    only, never a site's wording (ADR-0027)."""
    found = scan_capability_fallback(root, POOL, ("foreground batches",
                                                  "names no foreground batches"))
    for skill, step in POOL_SITES:
        found += _scan_pool_site(root, skill, step)
    return found


FRESH_SUBAGENT = "Start a fresh subagent"
# On Antigravity an agent the session has no current copy of runs as a defined
# agent, the first tier of the Start a fresh subagent fallback, from the four
# values agent definition prints (ADR-0073).
DEFINED_AGENT_PHRASES = (("a defined agent", "names no defined agent"),
                         ("orch.sh agent definition", "names no orch.sh agent definition"))
