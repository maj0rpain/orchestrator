"""The docs linter's agents rules: the host fallback for starting a plugin
agent and the implementer's dispatch contract are each stated once (#181);
every start of a plugin agent reads its role's agent setting (#1359); each
spec-review lens owns its brief as a plugin agent (#177) and its description
names the skills that run the spec review; every agent is named for its file
and declares a safe tools: list (ADR-0026), a role-mapped one naming only
tools agent sync can translate for Antigravity (ADR-0069); and the closer's Filing section
names every labelled line of a filed finding's body."""
from __future__ import annotations

import functools
import os
import re
from typing import List, Optional, Pattern, Sequence, Tuple

from orch import agent
from orch.common import SPACE
from orch.docs_lint.markdown import (NotRead, agent_files, flat_lines, judge_files, md_section,
                                     missing_finding, name_line_of, not_read_finding, read_file,
                                     relative, skill_description_of, skill_md_lines,
                                     skill_top_files, sorted_glob, tree_files)
from orch.host import CLAUDE, HOSTS

# The implementer's report lines. Its contract's one copy is
# agents/orch-implementer.md, so a skill naming five or more of them is a
# second copy: the five original ones with `Evidence` or without it, or
# `Evidence` in place of one of them.
REPORT_LINES = ("Ticket", "Commits", "Verification", "Criteria", "Deviation", "Evidence")
_PARAGRAPH_BREAK = re.compile("\n\n+")


def paragraphs(text: str) -> List[str]:
    """<text>'s paragraphs as awk's paragraph mode (RS = "") reads them:
    split at each run of empty lines, leading and trailing newlines
    dropped."""
    text = text.strip("\n")
    return _PARAGRAPH_BREAK.split(text) if text else []


def scan_dispatch_copies(root: str) -> List[str]:
    """Each skill file that restates the implementer's report lines, and one
    line per paragraph of it that restates the general-purpose-agent tier: a
    general-purpose agent briefed with a plugin agent's file. A
    general-purpose agent named with no agent file is not the tier."""
    def judge(path: str, lines: List[str]) -> List[str]:
        found: List[str] = []
        text = "".join(line + "\n" for line in lines)
        if sum("`%s`" % label in text for label in REPORT_LINES) >= 5:
            found.append(path + ": restates the implementer's six report lines")
        for paragraph in paragraphs(text):
            if "general-purpose" in paragraph and ("agents/" in paragraph
                                                   or "agent's file" in paragraph):
                found.append(path + ": restates the general-purpose-agent tier")
        return found

    paths = [relative(root, path) for path in skill_top_files(root)]
    return judge_files(root, paths, "its copies of the implementer's report lines and"
                                    " the general-purpose-agent tier", judge)


# A file starts a plugin agent when, read flattened (with its SKILL.md for a
# sibling skill file), it starts one under the `orchestrator:` plugin scope -
# its roles then come from the orch- agent names the file itself gives, never
# from an agent's file path - or when it points at a shared section that starts
# one: **Dispatching a subagent** starts the implementer, **A driver's base
# sync** and **A driver's ticket resolution** the resolver. A skill's scoped
# name, such as `orchestrator:orch-flow`, is not a start, and a **Start a fresh
# subagent** pointer is not a read.
SCOPED_START = re.compile("`orchestrator:` plugin scope|subagent_type|orchestrator:<agent>")
# The literals a file's context holds one of before its scoped starts are
# read: every SCOPED_START branch holds one, and every scoped agent name
# holds orchestrator:.
START_GATE = ("orchestrator:", "subagent_type")
# Each shared section pointer, with the role of the agent its section starts.
SECTION_POINTERS = ((re.compile(re.escape("**Dispatching a subagent**")), "implementer"),
                    (re.compile(r"\*\*A driver's (base sync|ticket resolution)\*\*"),
                     "resolver"))
SETTINGS_POINTER = re.compile(r"\*\*Agent settings\*\*|#agent-settings\)")
SHAPES_MODULE = "scripts/orch_py/orch/agent.py"


def agent_start_files(root: str) -> List[str]:
    """Every file a start site can live in: each skill file, then every .md
    file under agents/ and docs/, at any depth, in byte order, as find lists
    them."""
    return skill_top_files(root) + tree_files(root, ("agents", "docs"), ".md", links=False)


def name_shapes() -> List[Tuple[str, Pattern[str]]]:
    """Each plugin agent name shape as (role, the unanchored ERE its glob
    stands for), read from orch.agent when the rule runs, a shape with no
    role or no glob left out."""
    return [(role, re.compile(agent.agent_shape_ere(glob)))
            for role, glob in agent.AGENT_NAME_SHAPES if role and glob]


@functools.lru_cache(maxsize=16)
def _compiled_shape_patterns(
    patterns: Tuple[str, ...]
) -> Tuple[Tuple[Pattern[str], ...], Pattern[str], Pattern[str], bool]:
    """Compiled per-shape, unprefixed-body, and orchestrator:-scoped patterns
    for <patterns>, plus whether every pattern starts with 'orch-'.

    Matching the unprefixed `\\b(?:...)\\b` first lets Python's regex engine
    anchor on the shared literal prefix when present, and then step back by
    one character if immediately preceded by `/` (matching `/?\\b...\\b(\\.md)?`
    identically without backtracking at every character)."""
    named = tuple(re.compile(r"/?\b(?:%s)\b(\.md)?" % pat) for pat in patterns)
    all_orch = bool(patterns) and all(pat.startswith("orch-") for pat in patterns)
    if all_orch:
        tails = "|".join("(?:%s)" % pat[len("orch-"):] for pat in patterns)
        body = re.compile(r"\borch-(?:%s)\b(?:\.md)?" % tails)
    else:
        body = re.compile(r"\b(?:%s)\b(?:\.md)?" % "|".join("(?:%s)" % pat for pat in patterns))
    scoped = re.compile("orchestrator:(%s)" % "|".join(patterns))
    return named, body, scoped, all_orch


def agent_names(text: str, shapes: Sequence[Tuple[str, Pattern[str]]]) -> List[str]:
    """Each orch- agent name <text> gives, as grep -oE reads the shapes'
    alternation, leftmost-longest: a name with its leading / or trailing .md
    when it has one."""
    named, body, _, all_orch = _compiled_shape_patterns(tuple(shape.pattern for _, shape in shapes))
    if all_orch and "orch-" not in text:
        return []
    names: List[str] = []
    at = 0
    while True:
        found = body.search(text, at)
        if found is None:
            return names
        start = found.start()
        if start > at and text[start - 1] == "/":
            start -= 1
        end = max(match.end() for match in (shape.match(text, start) for shape in named)
                  if match)
        names.append(text[start:end])
        at = end


def started_roles(text: str, context: str,
                  shapes: Sequence[Tuple[str, Pattern[str]]]) -> List[str]:
    """The roles of the plugin agents a file whose flattened text is <text>
    starts, read in <context>, sorted and each once."""
    roles: List[str] = []
    _, _, scoped, _ = _compiled_shape_patterns(tuple(shape.pattern for _, shape in shapes))
    if (any(literal in context for literal in START_GATE)
            and (SCOPED_START.search(context) or scoped.search(context))):
        for name in agent_names(text, shapes):
            if name.startswith("/") or name.endswith(".md"):
                continue
            role = agent.agent_role_of(name)
            # Truthiness, not `is not None`: a role-less shape's "" names no role.
            if role:
                roles.append(role)
    roles += [role for pointer, role in SECTION_POINTERS if pointer.search(text)]
    return sorted(set(roles))


# Substrings that cannot wrap across lines and at least one of which must
# appear in a file (or its sibling SKILL.md) for started_roles to return any
# role; skipping flat_lines on files lacking all four avoids regex work on ADRs.
_START_MARKERS = START_GATE + ("Dispatching", "driver's")


def _hold_start_marker(lines: List[str]) -> bool:
    """Whether any of <lines> holds a start marker."""
    text = "\n".join(lines)
    return any(marker in text for marker in _START_MARKERS)


def scan_agent_settings(root: str) -> List[str]:
    """Each start site that does not point at docs/host-capabilities.md's
    **Agent settings**, and each role it starts without naming `agent get
    <role>`. A sibling skill file is read with its own SKILL.md, the
    entrypoint always loaded ahead of it, never with other sibling files, so a
    role started there can read its setting once in SKILL.md. A readable
    sibling whose SKILL.md cannot be read is not judged."""
    shapes = name_shapes()
    if not shapes:
        return [SHAPES_MODULE + ": no AGENT_NAME_SHAPES read"]

    def judge(path: str, lines: List[str]) -> List[str]:
        context_lines = lines
        if path.startswith("skills/") and os.path.basename(path) != "SKILL.md":
            skill_lines = skill_md_lines(root, path)
            if skill_lines is None:
                return []
            context_lines = skill_lines + lines
        if not _hold_start_marker(context_lines):
            return []
        context = flat_lines(context_lines)
        roles = started_roles(flat_lines(lines), context, shapes)
        if not roles:
            return []
        found: List[str] = []
        if not SETTINGS_POINTER.search(context):
            found.append(path + ": starts a plugin agent but does not point at **Agent settings**")
        found += [path + ": starts an agent of the %s role but does not name agent get %s"
                  % (role, role) for role in roles if "agent get " + role not in context]
        return found

    paths = [relative(root, path) for path in agent_start_files(root)]
    return judge_files(root, paths, "its agent starts", judge)


# Each lens owns its brief as a plugin agent, the way the review loop's
# reviewers own theirs (ADR-0018), so orch-spec-review carries only the
# lens-to-agent table, and the host fallback runs a lens from its agent file.
LENSES = ("fidelity", "consistency", "testability", "implementability")
# The characters a tools: line's list is read without, as `tr -d '[] '`.
UNLISTED = {ord(char): None for char in "[] "}


def first_line(lines: List[str], prefix: str) -> Optional[str]:
    """The first of <lines> starting with <prefix>, or None."""
    return next((line for line in lines if line.startswith(prefix)), None)


def _lens_brief_faults(path: str, lines: List[str]) -> List[str]:
    """Each fault of the lens agent file <path>, root-relative, of <lines>:
    an empty or absent ## Brief, no Write in its tools: list, no ## The
    findings file section."""
    found: List[str] = []
    brief = md_section(lines, "## Brief")
    if brief is None:
        found.append(path + ": has no ## Brief section")
    elif not any(char not in SPACE for line in brief for char in line):
        found.append(path + ": has an empty ## Brief section")
    listed = (first_line(lines, "tools:") or "").translate(UNLISTED).split(",")
    if "Write" not in listed and "tools:Write" not in listed:
        found.append(path + ": has no Write in its tools: list")
    if md_section(lines, "## The findings file") is None:
        found.append(path + ": has no ## The findings file section")
    return found


def scan_lens_briefs(root: str) -> List[str]:
    """Each lens brief out of place. The briefs' one copy is each lens
    agent's ## Brief section, so the check is on structure, never on the
    briefs' wording: every lens agent has a non-empty ## Brief, and no
    orch-spec-review .md file has a **<Lens> brief.** heading. A lens writes
    its findings to one file (#1115), so it also has Write in its tools: list
    and a ## The findings file section saying which file. A missing lens
    agent file gives nothing here, as scan_lens_description_starters reports
    it. The missing or unread line of an orch-spec-review file comes ahead of
    every lens's group."""
    found: List[str] = []
    spec_review: List[Tuple[str, List[str]]] = []
    skill_files = [relative(root, path)
                   for path in sorted_glob(root, "skills/orch-spec-review/*.md")
                   if os.path.isfile(path)]
    for name in skill_files:
        lines = read_file(root, name)
        if isinstance(lines, NotRead):
            found.append(not_read_finding(name, lines, "its lens brief headings"))
        else:
            spec_review.append((name, lines))
    for lens in LENSES:
        found += judge_files(root, ("agents/orch-lens-%s.md" % lens,),
                             "each of its ## Brief section, tools: list and "
                             "## The findings file section",
                             _lens_brief_faults, required=False)
        heading = "**%s brief.**" % lens.capitalize()
        found += [name + ": carries the %s heading" % heading
                  for name, skill_lines in spec_review
                  if any(heading in line for line in skill_lines)]
    return found


def scan_lens_description_starters(root: str) -> List[str]:
    """Each lens agent file missing, all of them first, and each skill a
    lens agent's frontmatter description does not name: orch-flow for every lens, orch-quick-implement
    for every lens but Fidelity. Junie's capability filter sees the
    description, so it must name the skill that runs the spec review."""
    def judge(path: str, lines: List[str]) -> List[str]:
        description = skill_description_of(lines)
        starters = ["orch-flow"]
        if path != "agents/orch-lens-fidelity.md":
            starters.append("orch-quick-implement")
        return [path + ": description does not name " + skill
                for skill in starters if skill not in description]

    return judge_files(root, ["agents/orch-lens-%s.md" % lens for lens in LENSES],
                       "its description", judge, missing_first=True)


# Every agent declares its name and its allowlist. Claude Code and Junie CLI
# both read a YAML flow list as the allowlist (#204, ADR-0024), and an agent
# listing Agent, Skill or AskUserQuestion could start sub-agents, invoke a
# skill, or block on a human (#262, ADR-0026). The fixer and the closer build
# as the implementer does, so their allowlists are copies of its. agent sync
# translates a role-mapped agent's list through orch.agent's
# ANTIGRAVITY_TOOL_MAP for its Antigravity copy (ADR-0069), so such an agent
# must pass that translator: the rule runs it rather than parsing the list
# again, and approves exactly what sync accepts. It runs the translator only
# on a tools: line that is a flow list naming no forbidden tool, so a line
# that is not one, or a forbidden tool, is reported once, by the rule's own
# check; any other refusal shows once the line passes both checks.
# Auditors are picked by the auditor role's name shape in orch.agent, not by a list.
FORBIDDEN_TOOLS = ("Agent", "Skill", HOSTS[CLAUDE].ask_tool)
IMPLEMENTER = "agents/orch-implementer.md"
IMPLEMENTER_COPIES = ("agents/orch-fixer.md", "agents/orch-closer.md")
AUDITOR_TOOLS = "tools: [Read, Grep, Glob, Write]"
# A word of the tools: list, split as bash splits an unquoted expansion.
_WORD_BREAK = re.compile("[ \t\n]+")


def _frontmatter_faults(path: str, lines: List[str]) -> List[str]:
    """Each way the agent file <path>, root-relative, of <lines> is off the
    rule on its own, the implementer's list left out."""
    agent_name = os.path.basename(path)[:-len(".md")]
    role = agent.agent_role_of(agent_name)
    where = path + ": "
    found: List[str] = []
    name = name_line_of(lines)
    if name != agent_name:
        found.append(where + "name: is '%s', not its file" % name)
    tools = first_line(lines, "tools:")
    if tools is None:
        found.append(where + "declares no tools:")
        return found
    flow_list = tools.startswith("tools: [") and tools.endswith("]")
    if not flow_list:
        found.append(where + "tools: is not a YAML flow list")
    listed = tools[len("tools: "):] if tools.startswith("tools: ") else tools
    words = _WORD_BREAK.split(listed.translate(UNLISTED).replace(",", " "))
    forbidden = [tool for tool in words if tool in FORBIDDEN_TOOLS]
    found.extend(where + "lists " + tool for tool in forbidden)
    if flow_list and not forbidden and role is not None:
        try:
            agent.antigravity_copy_content("\n".join(lines), "inherit")
        except agent.UntranslatableAgentError as refusal:
            found.append(where + "agent sync refuses its Antigravity copy: %s" % refusal)
    if role == "auditor" and tools != AUDITOR_TOOLS:
        found.append(where + "tools: is not exactly Read, Grep, Glob, Write")
    return found


def scan_agent_frontmatter(root: str) -> List[str]:
    """Each way an agent is off the rule: its name: line is not its file's
    name, it declares no tools: line, the line is no YAML flow list, it lists
    a forbidden tool, agent sync's Antigravity translator refuses a
    role-mapped agent whose tools: line is a flow list naming no forbidden
    tool, with its reason, the fixer's or the closer's is not the
    implementer's, or an auditor's is not exactly Read, Grep, Glob, Write.
    Each but the translator reads the file's
    first name: and tools: lines; the translator runs only on a tools: line
    that is a flow list naming no forbidden tool. The fixer's and the
    closer's lists are compared only with an implementer that was read: an
    unreadable one gives its own unread line alone, and a missing one its
    missing line, first, when either has a list to compare."""
    implementer = read_file(root, IMPLEMENTER)

    def judge(path: str, lines: List[str]) -> List[str]:
        found = _frontmatter_faults(path, lines)
        tools = first_line(lines, "tools:")
        if path not in IMPLEMENTER_COPIES or tools is None:
            return found
        if (not isinstance(implementer, NotRead)
                and tools != (first_line(implementer, "tools:") or "")):
            found.append(path + ": tools: is not the implementer's")
        return found

    paths = [relative(root, path) for path in agent_files(root)]
    found = judge_files(root, paths, "its name: and tools: lines", judge)
    if implementer is not NotRead.MISSING:
        return found
    copies = [read_file(root, path) for path in IMPLEMENTER_COPIES]
    if any(not isinstance(copy, NotRead) and first_line(copy, "tools:") is not None
           for copy in copies):
        return [missing_finding(IMPLEMENTER)] + found
    return found


# The six labels - **Spec question:** only on a spec question - are the field
# names of a filed finding's body format, which `review file` renders from its
# flags and the finding-triage skill's prose reads. The closer's **Filing**
# section names each one as the line `review file` renders from its flag, so a
# label dropped there is a field that skill's reader cannot find described.
# Every label stays pinned, not only the ones orch.sh's scan parses. Under
# ADR-0027 and ADR-0077 this is a structural rule, not a phrase pin: the
# labels are the field names of a body format, so each is a token, and checking
# that a section names them is like checking for a required heading.
CLOSER = "agents/orch-closer.md"
FILING = "## Filing"
FILING_LINES = ("**Axis:**", "**Severity:**", "**Location:**", "**PR:**",
                "**Why not fixed in the loop:**", "**Spec question:**")


def scan_closer_filing(root: str) -> List[str]:
    """Each labelled body line the closer's ## Filing section does not name,
    read flattened so a label wrapped across lines still counts, or, once
    per label, the section itself when it is missing."""
    def judge(path: str, lines: List[str]) -> List[str]:
        section = md_section(lines, FILING)
        if section is None:
            return ["%s: no %s section" % (path, FILING)] * len(FILING_LINES)
        body = flat_lines(section)
        return ["%s: %s does not name %s" % (path, FILING, label)
                for label in FILING_LINES if label not in body]

    return judge_files(root, (CLOSER,), "its %s section" % FILING, judge)
