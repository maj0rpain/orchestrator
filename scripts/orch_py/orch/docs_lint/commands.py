"""The docs linter's commands, CLI nouns and gh calls rules. Commands are
Claude-only shortcuts and hold no behaviour of their own (#127): each plugin
command a skill or agent offers has a commands/<cmd>.md, no command runs
orch.sh itself, and each routes to an orch- skill, or a section of one, that
exists. No skill or agent calls GitHub's sub-issue endpoints, which only
orch.sh's ticket group calls (#179), and every gh call in one passes -R
(#520). Every noun orch.sh routes, and every verb it dispatches, is in the CLI
conventions' Current nouns table or its Exceptions, read from orch.cli's NOUNS
and ALIASES and each noun module's OPS in process."""
from __future__ import annotations

import importlib
import os
import re
from typing import List

from orch import cli
from orch.common import file_lines
from orch.docs_lint.markdown import (command_files, file_text, flat_text, matching_lines,
                                     md_section, readable_lines, relative,
                                     skill_and_agent_top_files, skill_and_agent_tree_files,
                                     text_lines, unread_finding, walked_files)
from orch.docs_lint.orch_sh import USES_ORCH
from orch.space_class import SPACE_CLASS

# --- commands (#127) ----------------------------------------------------------

OFFERED = re.compile("/orchestrator:([a-z][a-z-]*)")
# A command follows either one of its skill's sections (the flow steps,
# spec-review) or the whole skill (release, #139).
ROUTE = re.compile(r"`orchestrator:orch-[a-z-]+` and follow it(s \*\*[^*]+\*\* section|\.)")
ROUTE_SECTION = re.compile(r".*follow its \*\*([^*]*)\*\* section")


def scan_offered_commands(root: str) -> List[str]:
    """Each plugin command a skill or agent offers that has no
    commands/<cmd>.md, once per file, in byte order. That file is the route
    scan_command_routes checks reaches a skill section."""
    found: List[str] = []
    for path in skill_and_agent_top_files(root):
        offered = {name for line in text_lines(path) for name in OFFERED.findall(line)}
        for name in sorted(offered, key=lambda name: name.encode("utf-8", "surrogateescape")):
            if not os.path.isfile("%s/commands/%s.md" % (root, name)):
                found.append("%s: offers /orchestrator:%s, which has no commands/%s.md"
                             % (relative(root, path), name, name))
    return found


def scan_command_runs_orch(root: str) -> List[str]:
    """Each command that runs orch.sh itself rather than leaving the work to
    the skill it routes to."""
    return [relative(root, path) + ": runs orch.sh itself" for path in command_files(root)
            if any(USES_ORCH.search(line) for line in text_lines(path))]


def scan_command_routes(root: str) -> List[str]:
    """Each command whose first route goes to no orch- skill, to a missing
    skill, or to a missing section of its skill. The route may wrap across
    lines, so the file is read as one line. A routed skill that exists but
    cannot be read gets its failed-read line in place of the section check."""
    found: List[str] = []
    for path in command_files(root):
        name = relative(root, path)
        match = ROUTE.search(flat_text(file_text(path)))
        if not match:
            found.append(name + ": routes to no orch- skill")
            continue
        route = match.group(0)
        skill = route[len("`orchestrator:"):].split("`")[0]
        section = ROUTE_SECTION.fullmatch(route)
        skill_file = "%s/skills/%s/SKILL.md" % (root, skill)
        if not os.path.isfile(skill_file):
            found.append("%s: routes to a missing skill: %s" % (name, skill))
            continue
        if not section:
            continue
        lines = readable_lines(skill_file)
        if lines is None:
            found.append(unread_finding(relative(root, skill_file), name + "'s routed section"))
        elif md_section(lines, "## " + section.group(1)) is None:
            found.append("%s: routes to a missing %s section: %s"
                         % (name, skill, section.group(1)))
    return found


# --- sub-issue endpoints (#179) -----------------------------------------------

# orch.sh's ticket group is the one caller of GitHub's sub-issue endpoints, so
# no brief calls them itself: an agent finds its spec issue through `ticket
# parent`.
SUBISSUE_CALL = re.compile("gh api[^`]*(/parent|sub_issues)|issues/[^ ]*/(parent|sub_issues)")


def scan_subissue_endpoints(root: str) -> List[str]:
    """Each line of a file under agents/ or skills/, at any depth, that calls
    a sub-issue endpoint, as "<file>:<line>: calls a sub-issue endpoint"."""
    files = walked_files(root, "agents") + walked_files(root, "skills")
    return ["%s:%d: calls a sub-issue endpoint" % (path, number)
            for path, number, _ in matching_lines(root, files, SUBISSUE_CALL)]


# --- gh calls pinned to the repo (#520) ---------------------------------------

# A gh call left to gh's own default repo reaches the upstream in a fork, so
# every gh call in a brief either goes through orch.sh or passes -R with the
# repo `orch.sh repo show --name` resolved. A call is `gh <group> <verb>`
# followed by an argument - a flag, a <placeholder>, a quote, or a $ - read up
# to the next backtick, pipe or semicolon; a bare `gh <group> <verb>` in
# running text is a mention, not a call. Each file is read with whitespace
# collapsed, so a call wrapped across lines is still seen.
GH_CALL = re.compile("gh [a-z][a-z-]* [a-z][a-z-]* [-<\"'$][^`|;]*")
PINNED = re.compile("(^| )(-R|--repo)( |=|$)")


def scan_unpinned_gh(root: str) -> List[str]:
    """Each gh call in a skill or agent file that passes no -R, as "<file>:
    gh call without -R: <call>"."""
    return ["%s: gh call without -R: %s" % (relative(root, path), call)
            for path in skill_and_agent_tree_files(root)
            for call in GH_CALL.findall(flat_text(file_text(path)))
            if not PINNED.search(call)]


# --- routed nouns and their verbs are in the CLI conventions ------------------

# docs/agents/cli-conventions.md maps orch.sh's grammar: every noun the Python
# package's entry point routes - a key of orch.cli's NOUNS table or of its
# ALIASES - is either a row of its Current nouns table or is named in its
# Exceptions section, so a new noun cannot ship unmapped. A table noun's verbs
# match its row both ways, a verb Exceptions names as `<noun> <verb>` aside;
# redo's verbs are each named so in Exceptions; a bare global command - one
# Exceptions' "Bare global commands" bullet names - has no verbs to check.
CONVENTIONS = "docs/agents/cli-conventions.md"
TABLE_ROW = re.compile(SPACE_CLASS + "*\\|")
VERBS_SHAPE = re.compile("[a-z|-]+")
BACKTICKED = re.compile("`([^`]+)`")


def routed_nouns() -> List[str]:
    """Each key of orch.cli's NOUNS, then of its ALIASES, read when the rule
    runs, but an option spelling (-h, --help)."""
    keys = list(getattr(cli, "NOUNS", {})) + list(getattr(cli, "ALIASES", {}))
    return [key for key in keys if not key.startswith("-")]


def noun_module(noun: str) -> str:
    """The root-relative path of <noun>'s module, scripts/orch_py/orch/<noun>.py
    with each - as _: every noun is Python (ADR-0067)."""
    return "scripts/orch_py/orch/%s.py" % noun.replace("-", "_")


def noun_verbs(noun: str) -> List[str]:
    """The verbs <noun> dispatches: its module's OPS, "<verb>|...", read when
    the rule runs. A noun with no module, or a module whose OPS is no such
    string, dispatches none."""
    name = "orch." + noun.replace("-", "_")
    try:
        module = importlib.import_module(name)
    except ModuleNotFoundError as error:
        if error.name != name:
            raise
        return []
    ops = getattr(module, "OPS", None)
    if not isinstance(ops, str) or not VERBS_SHAPE.fullmatch(ops):
        return []
    return [verb for verb in ops.split("|") if verb]


def bare_bullet(exceptions: List[str]) -> str:
    """Exceptions' "Bare global commands" bullet, up to the next bullet."""
    found: List[str] = []
    for line in exceptions:
        if found and line.startswith("- "):
            break
        if found or line.startswith("- **Bare global commands**"):
            found.append(line)
    return "\n".join(found)


_TABLE_NOUN = re.compile(SPACE_CLASS + r"*\|" + SPACE_CLASS + r"*`([^`]+)`")


def scan_cli_nouns(root: str) -> List[str]:
    """Each routed noun in neither the Current nouns table nor the Exceptions
    section, and each verb out of step with its noun's row or Exceptions."""
    lines = file_lines(root + "/" + CONVENTIONS)
    rows_by_noun = {}
    for line in md_section(lines, "## Current nouns") or []:
        if TABLE_ROW.match(line):
            match = _TABLE_NOUN.match(line)
            if match and match.group(1) not in rows_by_noun:
                rows_by_noun[match.group(1)] = line
    exception_lines = md_section(lines, "## Exceptions") or []
    exceptions = "\n".join(exception_lines)
    bare = bare_bullet(exception_lines)
    found: List[str] = []
    for noun in routed_nouns():
        verbs = noun_verbs(noun)
        row = rows_by_noun.get(noun, "")
        if not row:
            if not ("`%s`" % noun in exceptions or "`%s " % noun in exceptions):
                found.append("%s: routed noun %s is in neither the Current nouns table nor"
                             " Exceptions" % (CONVENTIONS, noun))
                continue
            if "`%s`" % noun in bare:
                continue
        cells = row.split("|")
        row_verbs = BACKTICKED.findall(cells[2]) if len(cells) > 2 else []
        for verb in verbs:
            if verb not in row_verbs and "`%s %s`" % (noun, verb) not in exceptions:
                found.append("%s: %s verb %s is dispatched but in neither its Current nouns row"
                             " nor Exceptions" % (CONVENTIONS, noun, verb))
        for verb in row_verbs:
            if verb not in verbs:
                found.append("%s: %s verb %s is in its Current nouns row but %s no longer"
                             " dispatches it" % (CONVENTIONS, noun, verb, noun_module(noun)))
    return found
