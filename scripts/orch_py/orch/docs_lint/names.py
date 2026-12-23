"""The docs linter's names rules: no old skill or command name outside
history (ADR-0014), no command named after a host built-in (#374), no old
glossary file name in a skill or agent (#461), every skill directory carrying
the orch- prefix and declaring its name, and every backticked orch- name
resolving to a skill or an agent (#285)."""
from __future__ import annotations

import os
import re
from typing import List, Pattern, Sequence

from orch.docs_lint.markdown import (command_files, matching_lines, name_line, sorted_glob,
                                     text_lines, unread_finding, walked_files)
from orch.git import Git

# Every orchestrator skill carries the orch- prefix. An old unprefixed name
# left in a skill, command, hook, or doc points a model at a skill that no
# longer exists. CHANGELOG, changelog.d/ fragments (CHANGELOG prose not yet
# merged), ADRs, and .out-of-scope/ record history and may name the old ones;
# the pytest suite, scripts/orch_py/tests/, feeds old names in deliberately as
# negative cases, and this module names them to find them.
# The spec review's command and skill were renamed spec-review in 2.0.0
# (#235), so the review-spec names, command included, are old names too.
# The old review skill's directory and name line remain old names. The planning
# entry point was renamed interview in 3.0.0 (#373), so orch-plan, under any
# prefix, and the command orchestrator:plan are old names too, each matched as a
# whole token: .scratch/orch-plan-<slug>.md names a saved plan, not the skill.
# /orchestrator:quick-implement is a live command too (#723), so only the
# quick-implement skill's directory and name line remain old names. The
# commands review, status and doctor were renamed review-pass, flow-status and
# health in 4.0.0 (#374), so orchestrator:review, orchestrator:status and
# orchestrator:doctor are old names too, each matched as a whole token.
# The test audit's command was renamed audit-tests in 5.0.0 (#2499), so
# improve-tests, under any prefix, is an old name too.
OLD_NAMES = re.compile(
    "orchestrator:(flow|handoff|review-spec|orch-review-spec|review|status|doctor)([^a-z-]|$)"
    "|skills/(flow|handoff|review|review-spec|quick-implement|orch-review-spec)/"
    "|^name: (flow|handoff|review|review-spec|quick-implement|orch-review-spec)$"
    "|(^|[^a-z-])(orch-plan|orchestrator:plan)([^a-z-]|$)"
    "|improve-tests")
# Exact literal substrings at least one of which must appear in any line
# OLD_NAMES matches; used to skip non-matching files in C memmem speed instead
# of backtracking a 5-branch alternation over every character.
_OLD_NAME_NEEDLES = (
    "orchestrator:flow",
    "orchestrator:handoff",
    "orchestrator:review",
    "orchestrator:orch-review-spec",
    "orchestrator:status",
    "orchestrator:doctor",
    "orchestrator:plan",
    "skills/flow/",
    "skills/handoff/",
    "skills/review/",
    "skills/review-spec/",
    "skills/quick-implement/",
    "skills/orch-review-spec/",
    "name: flow",
    "name: handoff",
    "name: review",
    "name: quick-implement",
    "name: orch-review-spec",
    "orch-plan",
    "improve-tests",
)
HISTORY = (":(exclude)CHANGELOG.md", ":(exclude)changelog.d", ":(exclude)docs/adr",
           ":(exclude)scripts/orch_py/tests", ":(exclude).out-of-scope",
           ":(exclude)scripts/orch_py/orch/docs_lint/names.py")
OLD_COMMAND_FILES = ("commands/review-spec.md", "commands/plan.md", "commands/review.md",
                     "commands/status.md", "commands/doctor.md", "commands/improve-tests.md")
OLD_SKILL_DIRS = ("skills/orch-review-spec", "skills/orch-plan", "skills/orch-improve-tests")


def tracked_pattern_lines(root: str, label: str, pattern: Pattern[str],
                          pathspecs: Sequence[str] = (),
                          needles: Sequence[str] = ()) -> List[str]:
    """Each line of a file tracked under <root> that <pattern> matches, as
    "<file>:<line>: <label>: <text>", in git's index order; the <pathspecs>,
    if any, narrow the files scanned, a ':(exclude)<path>' one dropping one.
    When git cannot list the tracked files - a failing git, or <root> in no
    repository - one "<scope>: git could not list its tracked files, so the
    <label> scan is unchecked" finding, scanning nothing: <scope> is the
    pathspecs not ':(exclude)' ones, each with a trailing slash, or "./". A
    file that cannot be read gives "<file>: could not be read, so its
    <label>s is unchecked" instead, at its place in that order."""
    paths = Git(cwd=root).tracked_paths(pathspecs)
    if paths is None:
        scope = " ".join(spec + "/" for spec in pathspecs if not spec.startswith(":(exclude)"))
        return ["%s: git could not list its tracked files, so the %s scan is unchecked"
                % (scope or "./", label)]
    found: List[str] = []
    for path, number, line in matching_lines(root, paths, pattern, needles=needles):
        if line is None:
            found.append(unread_finding(path, "its %ss" % label))
        else:
            found.append("%s:%d: %s: %s" % (path, number, label, line))
    return found


def scan_old_names(root: str) -> List[str]:
    """Each old skill or command name in a tracked file outside history, and
    each old command file or skill directory. A tracked file that cannot be
    read gives its unread finding, "its old skill or command names" unchecked,
    at its place among the names. When git cannot list the tracked files, a
    "./: git could not list its tracked files, so the old skill or command
    name scan is unchecked" finding stands for the names, and the old command
    file and skill directory checks still run."""
    found = tracked_pattern_lines(root, "old skill or command name", OLD_NAMES, HISTORY,
                                  needles=_OLD_NAME_NEEDLES)
    found += [path + ": old command file" for path in OLD_COMMAND_FILES
              if os.path.exists(os.path.join(root, path))]
    found += [path + "/: old skill directory" for path in OLD_SKILL_DIRS
              if os.path.exists(os.path.join(root, path))]
    return found


# A plugin command must not share its bare name with a host built-in command
# (CONTRIBUTING.md's Command names, #374): both appear in the typeahead when
# the user types the bare name. Claude Code's built-in commands, bundled skills
# and their aliases, from https://code.claude.com/docs/en/commands (fetched
# 2026-10-09); refresh this list from there. No Junie list until Junie is shown
# to load plugin commands (docs/host-capabilities.md, Run a plugin command).
CLAUDE_CODE_BUILTINS = frozenset("""
add-dir advisor agents allowed-tools android app artifact-capabilities
artifact-diagramming artifacts auto-mode-setup autocompact autofix-pr
background batch bg branch btw bug cd checkpoint checkup chrome claude-api
claude-in-chrome clear code-review color compact config context continue copy
cost dataviz debug deep-research design design-login design-sync desktop diff
doctor effort exit export fast feedback fewer-permission-prompts focus fork
goal heapdump help hooks ide import init insights install-github-app
install-slack-app ios keybindings list-agents login logout loop mcp memory
mobile model new output-style passes permissions plan plugin plugin-authoring
powerup pr-comments privacy-settings proactive quit radio rate-limit-options
rc recap release-notes reload-plugins reload-skills remote-control remote-env
rename reset resume review rewind routines run run-skill-generator sandbox
schedule scroll-speed security-review settings setup-bedrock setup-vertex
share simplify skill-doctor skills slides stats status statusline stickers
stop subtask tasks team-onboarding teleport terminal-setup theme tui
ultraplan ultrareview undo update-config upgrade usage usage-credits verify
vim voice web-setup workflow-authoring workflows
""".split())


def scan_builtin_command_names(root: str) -> List[str]:
    """Each commands/<name>.md file whose <name> is a Claude Code built-in
    command."""
    found: List[str] = []
    for path in command_files(root):
        name = os.path.basename(path)[:-len(".md")]
        if name in CLAUDE_CODE_BUILTINS:
            found.append("commands/%s.md: command named after a host built-in" % name)
    return found


# The glossary was renamed upstream: CONTEXT.md became GLOSSARY.md, and
# CONTEXT-MAP.md became GLOSSARY-MAP.md (#461). Like the old skill names, an
# old glossary name in a skill or agent points a model at a file that no
# longer exists. Only skills/ and agents/ are scanned: the Junie snippet
# docs/junie/AGENTS.md and orch.planning_allowlist still list the legacy names,
# which the planning guard keeps protecting.
OLD_GLOSSARY_NAMES = re.compile(r"CONTEXT(-MAP)?\.md")


def scan_old_glossary_names(root: str) -> List[str]:
    """Each CONTEXT.md or CONTEXT-MAP.md in a tracked file under skills/ or
    agents/, and a tracked file there that cannot be read as its unread
    finding, "its old glossary names" unchecked, at its place among them;
    when git cannot list the tracked files, the one finding "skills/
    agents/: git could not list its tracked files, so the old glossary name
    scan is unchecked"."""
    return tracked_pattern_lines(root, "old glossary name", OLD_GLOSSARY_NAMES,
                                 ("skills", "agents"))


def scan_skill_names(root: str) -> List[str]:
    """Each skill directory off the rule: it carries the orch- prefix, and
    its SKILL.md declares the directory's name."""
    found: List[str] = []
    for path in sorted_glob(root, "skills/*/"):
        skill = os.path.basename(path.rstrip("/"))
        if not skill.startswith("orch-"):
            found.append("skills/%s/: no orch- prefix" % skill)
        name = name_line(os.path.join(path, "SKILL.md"))
        if name != skill:
            found.append("skills/%s/SKILL.md: name: is '%s', not its directory" % (skill, name))
    return found


# A backticked `orch-<name>` sends a model to a skill or an agent, so it must
# name a skills/<name>/ directory or an agents/<name>.md file. ADRs record
# history and may name what no longer exists.
ORCH_NAME = re.compile("`(orch-[a-z0-9-]+)`")
ORCH_NAME_PLACES = ("skills", "agents", "commands", "docs", "README.md", "CONTRIBUTING.md")


def scan_orch_names(root: str) -> List[str]:
    """Each backticked orch- name, every one on a line, in skills/, agents/,
    commands/, docs/ outside docs/adr/, README.md or CONTRIBUTING.md that
    resolves to neither a skill nor an agent, with its file and line. A file
    that cannot be read gives its unread finding instead, at its place among
    the files."""
    found: List[str] = []
    for place in ORCH_NAME_PLACES:
        for path in walked_files(root, place):
            if path.startswith("docs/adr/"):
                continue
            lines = text_lines(os.path.join(root, path))
            if lines is None:
                found.append(unread_finding(path, "its orch- names"))
                continue
            for number, line in enumerate(lines, 1):
                for name in ORCH_NAME.findall(line):
                    if not (os.path.isdir(os.path.join(root, "skills", name))
                            or os.path.isfile(os.path.join(root, "agents", name + ".md"))):
                        found.append("%s:%d: names no skill or agent: %s" % (path, number, name))
    return found
