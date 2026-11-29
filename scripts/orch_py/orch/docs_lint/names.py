"""The docs linter's names rules: no old skill or command name outside
history (ADR-0014), no command named after a host built-in (#374), no old
glossary file name in a skill or agent (#461), every skill directory carrying
the orch- prefix and declaring its name, and every backticked orch- name
resolving to a skill or an agent (#285)."""
from __future__ import annotations

import glob
import os
import re
from typing import List, Pattern, Sequence

from orch.common import lines_of, read_bytes
from orch.docs_lint.markdown import file_lines
from orch.git import Git

# Every orchestrator skill carries the orch- prefix. An old unprefixed name
# left in a skill, command, hook, or doc points a model at a skill that no
# longer exists. CHANGELOG, changelog.d/ fragments (CHANGELOG prose not yet
# merged), ADRs, and .out-of-scope/ record history and may name the old ones;
# scripts/test/ and the pytest suite, scripts/orch_py/tests/, feed old names
# in deliberately as negative cases, and this module names them to find them.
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
HISTORY = (":(exclude)CHANGELOG.md", ":(exclude)changelog.d", ":(exclude)docs/adr",
           ":(exclude)scripts/test", ":(exclude)scripts/orch_py/tests", ":(exclude).out-of-scope",
           ":(exclude)scripts/orch_py/orch/docs_lint/names.py")
OLD_COMMAND_FILES = ("commands/review-spec.md", "commands/plan.md", "commands/review.md",
                     "commands/status.md", "commands/doctor.md", "commands/improve-tests.md")
OLD_SKILL_DIRS = ("skills/orch-review-spec", "skills/orch-plan", "skills/orch-improve-tests")


def text_lines(path: str) -> List[str]:
    """The lines of the file at <path>, as grep reads a text file; none when
    it cannot be read or holds a NUL byte, a binary file grep prints no line
    of."""
    data = read_bytes(path)
    if b"\0" in data:
        return []
    return lines_of(data.decode("utf-8", "surrogateescape"))


def tracked_pattern_lines(root: str, label: str, pattern: Pattern[str],
                          pathspecs: Sequence[str] = ()) -> List[str]:
    """Each line of a file tracked under <root> that <pattern> matches, as
    "<file>:<line>: <label>: <text>", in git's index order; the <pathspecs>,
    if any, narrow the files scanned, a ':(exclude)<path>' one dropping one.
    none when <root> is in no repository."""
    found: List[str] = []
    for path in Git(cwd=root).tracked_paths(pathspecs) or []:
        for number, line in enumerate(text_lines(os.path.join(root, path)), 1):
            if pattern.search(line):
                found.append("%s:%d: %s: %s" % (path, number, label, line))
    return found


def scan_old_names(root: str) -> List[str]:
    """Each old skill or command name in a tracked file outside history, and
    each old command file or skill directory."""
    found = tracked_pattern_lines(root, "old skill or command name", OLD_NAMES, HISTORY)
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


def sorted_glob(root: str, pattern: str) -> List[str]:
    """The paths <root>/<pattern> globs to, in byte order as the bash glob
    orders them under the C locale."""
    return sorted(glob.glob(glob.escape(root) + "/" + pattern),
                  key=lambda path: path.encode("utf-8", "surrogateescape"))


def scan_builtin_command_names(root: str) -> List[str]:
    """Each commands/<name>.md file whose <name> is a Claude Code built-in
    command."""
    found: List[str] = []
    for path in sorted_glob(root, "commands/*.md"):
        name = os.path.basename(path)[:-len(".md")]
        if os.path.isfile(path) and name in CLAUDE_CODE_BUILTINS:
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
    agents/."""
    return tracked_pattern_lines(root, "old glossary name", OLD_GLOSSARY_NAMES,
                                 ("skills", "agents"))


def name_line(path: str) -> str:
    """What follows "name: " on the first line of the file at <path> that
    starts with it, anywhere in the file; "" when no line does or the file
    cannot be read."""
    for line in file_lines(path):
        if line.startswith("name: "):
            return line[len("name: "):]
    return ""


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


def walked_files(root: str, path: str) -> List[str]:
    """The files `grep -r` reads for the argument <path> under <root>, each
    under <root> as "<path>/...": <path> itself when it is a file, else every
    file beneath it, in byte order within each directory, never following a
    symbolic link met on the way; none when <path> is absent."""
    full = os.path.join(root, path)
    if os.path.isfile(full):
        return [path]
    if not os.path.isdir(full):
        return []
    files: List[str] = []
    try:
        entries = sorted(os.scandir(full), key=lambda entry: os.fsencode(entry.name))
    except OSError:
        return []
    for entry in entries:
        if entry.is_symlink():
            continue
        if entry.is_dir():
            files += walked_files(root, path + "/" + entry.name)
        elif entry.is_file():
            files.append(path + "/" + entry.name)
    return files


def scan_orch_names(root: str) -> List[str]:
    """Each backticked orch- name, every one on a line, in skills/, agents/,
    commands/, docs/ outside docs/adr/, README.md or CONTRIBUTING.md that
    resolves to neither a skill nor an agent, with its file and line."""
    found: List[str] = []
    for place in ORCH_NAME_PLACES:
        for path in walked_files(root, place):
            if path.startswith("docs/adr/"):
                continue
            for number, line in enumerate(text_lines(os.path.join(root, path)), 1):
                for name in ORCH_NAME.findall(line):
                    if not (os.path.isdir(os.path.join(root, "skills", name))
                            or os.path.isfile(os.path.join(root, "agents", name + ".md"))):
                        found.append("%s:%d: names no skill or agent: %s" % (path, number, name))
    return found
