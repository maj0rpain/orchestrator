"""The docs linter's orch.sh rules: every skill and command resolves orch.sh
the documented way for its form (#123), every skill and doc runs it through
bash (#142), no skill or command names a path through a <plugin root>/
placeholder (#155), and every skill but a Claude-Code-only one carries
orch-flow's skills-only stop text word for word (#128, #121).

A skill marked by its frontmatter description ending in "Claude Code only."
(#2718, ADR-0027) takes the Claude-Code-only form: the ORCH= line, one stop,
and no Junie lookup or skills-only stop text. A command is never marked, so one
whose description ends so is still held to the cross-host form."""
from __future__ import annotations

import os
import re
from typing import List

from orch.common import file_lines
from orch.docs_lint.markdown import (command_files, flat_lines, readable_lines, relative,
                                     skill_description_of, skill_top_files, sorted_glob,
                                     unread_finding)


def skill_and_command_files(root: str) -> List[str]:
    """Every skill file, then every commands/*.md file, each a file under
    <root>, each kind in byte order (sorted_glob)."""
    return skill_top_files(root) + command_files(root)


def claude_code_only(lines: List[str]) -> bool:
    """Whether the frontmatter description of a SKILL.md of <lines> ends in
    "Claude Code only."."""
    return skill_description_of(lines).endswith("Claude Code only.")


def claude_code_only_skill(path: str) -> bool:
    """Whether the file at <path> is a SKILL.md marked "Claude Code only."
    (claude_code_only); one that cannot be read is not."""
    return os.path.basename(path) == "SKILL.md" and claude_code_only(file_lines(path))


# Only Claude Code expands CLAUDE_PLUGIN_ROOT in skills (Junie expands it only
# in hooks/hooks.json; Antigravity sets PLUGIN_ROOT in hooks), so skill and
# command text must pair it with the relative fallback. The documented form
# (CONTRIBUTING.md, "Resolving orch.sh") is the ORCH= line, the relative step,
# and the Junie step, or, for a skill marked "Claude Code only.", the ORCH=
# line and one stop. A cross-host command that uses orch.sh, or SKILL.md whose
# skill uses it in any of its files, not marked "Claude Code only.", is held to
# every step: the ORCH= line, as a line of its own, and the relative step, the
# Junie step, the one-install step and the several-installs stop, these four in
# the documented order; sibling skill reference files are spared that block. In
# any cross-host skill file or command CLAUDE_PLUGIN_ROOT is allowed only on the
# ORCH= line, in the relative sentence, and in the plugin-root fallback sentence
# and its plugin-root paths; a file that names the plugin root carries the
# relative step before the Junie step in that sentence. A marked skill's
# SKILL.md, when the skill uses orch.sh or `$ORCH`, is held to the ORCH= line;
# any file of a marked skill has CLAUDE_PLUGIN_ROOT nowhere else and no Junie
# lookup. Any other mention of the variable, any missing step, or a file that
# runs orch.sh without the ORCH= line, is a regression. hooks/hooks.json is
# deliberately out of scope: Claude Code and Junie expand it there.
ORCH_LINE = 'ORCH="${CLAUDE_PLUGIN_ROOT}/scripts/orch.sh"'
# Hosts that give the skill's directory (such as Antigravity CLI) resolve
# scripts/orch.sh relative to it first; hosts that do not (Junie CLI, #201)
# fall back to a literal ls of the Junie extension install.
ORCH_RELATIVE = ("If `CLAUDE_PLUGIN_ROOT` is unset and the host gave this skill's directory,"
                 " `ORCH` is `scripts/orch.sh`")
ORCH_RELATIVE_TAIL = "two directories above this skill's own directory (the plugin root)."
JUNIE_LS = 'ls "$HOME"/.junie/extensions/*/orchestrator/scripts/orch.sh'
ORCH_JUNIE = "Otherwise run `%s`" % JUNIE_LS
ORCH_JUNIE_ONE = "If it prints one path, `ORCH` is that path."
ORCH_JUNIE_MANY = "If it prints more than one, stop and show the human the paths."
# A path under the plugin root other than orch.sh (#155) is the one other
# documented form: "${CLAUDE_PLUGIN_ROOT}/<path>", in a file that also carries
# this sentence naming the same unset fallback the ORCH line has...
ROOT_FALLBACK = "If `CLAUDE_PLUGIN_ROOT` is unset, the plugin root is"
ROOT_PATH = '"${CLAUDE_PLUGIN_ROOT}/'
# ...and that sentence takes the relative path first, then the Junie step.
ROOT_RELATIVE = "two directories above this skill's own directory"
ROOT_JUNIE = "two directories above the `orch.sh` that `ls` printed"
# The steps wrap differently from file to file, so order is checked on the
# file's text with every run of whitespace collapsed to one space.
ORCH_STEPS = " ".join((ORCH_RELATIVE, ORCH_RELATIVE_TAIL, ORCH_JUNIE, "(the Junie CLI install).",
                       ORCH_JUNIE_ONE, ORCH_JUNIE_MANY))
# The spellings that name orch.sh: the one source of USES_ORCH, which the
# commands rule reads line by line, and of uses_orch's whole-file check.
ORCH_SPELLINGS = ("orch.sh", "$ORCH")
USES_ORCH = re.compile("|".join(map(re.escape, ORCH_SPELLINGS)))


def uses_orch(path: str) -> bool:
    """Whether the file at <path> names orch.sh or `$ORCH`. One that cannot
    be read counts as naming neither: its own unread finding reports it."""
    lines = readable_lines(path)
    if lines is None:
        return False
    return any(spelling in line for line in lines for spelling in ORCH_SPELLINGS)


def skill_uses_orch(path: str) -> bool:
    """Whether <path> is a SKILL.md and any .md file in its skill directory,
    itself or a sibling reference file, uses orch.sh or `$ORCH`, judged on
    the files that can be read."""
    return path.endswith("/SKILL.md") and any(
        uses_orch(sibling)
        for sibling in sorted_glob(os.path.dirname(path), "*.md"))


def in_order(text: str, first: str, then: str) -> bool:
    """Whether <text> holds <first>, then <then> after it."""
    start = text.find(first)
    return start >= 0 and text.find(then, start + len(first)) >= 0


def cc_orch_resolution(name: str, path: str, lines: List[str]) -> List[str]:
    """The Claude-Code-only form's findings for the skill file <path>, named
    <name>, of <lines> (#2718): it names CLAUDE_PLUGIN_ROOT on its ORCH= line
    alone, carries no Junie lookup, and its SKILL.md needs the ORCH= line
    whenever the skill uses orch.sh."""
    found: List[str] = []
    flat = flat_lines(lines)
    if "CLAUDE_PLUGIN_ROOT" in flat.replace(ORCH_LINE, ""):
        found.append(name + ": CLAUDE_PLUGIN_ROOT outside the ORCH= line")
    if JUNIE_LS in flat:
        found.append(name + ": Claude Code only skill carries the Junie lookup")
    if skill_uses_orch(path) and ORCH_LINE not in lines:
        found.append(name + ": uses orch.sh without the ORCH= line")
    return found


def cross_host_orch_resolution(name: str, path: str, lines: List[str],
                               command: bool) -> List[str]:
    """The cross-host form's findings for the skill file or, with <command>,
    the command <path>, named <name>, of <lines>."""
    found: List[str] = []
    flat = flat_lines(lines)
    rest = flat.replace(ORCH_LINE, "").replace(ORCH_RELATIVE, "")
    if ROOT_FALLBACK in flat:
        rest = rest.replace(ROOT_FALLBACK, "").replace(ROOT_PATH, "")
    if "CLAUDE_PLUGIN_ROOT" in rest:
        found.append(name + ": CLAUDE_PLUGIN_ROOT outside the ORCH= line and its fallback")
    if ROOT_FALLBACK in flat:
        # The sentence runs to the first full stop followed by a space;
        # orch.sh's own dot is followed by a backtick, so it does not end it.
        sentence = flat.split(ROOT_FALLBACK, 1)[1].split(". ", 1)[0]
        if ROOT_JUNIE not in sentence:
            found.append(name + ": names the plugin root without the Junie step")
        elif not in_order(sentence, ROOT_RELATIVE, ROOT_JUNIE):
            found.append(name + ": names the plugin root out of the documented order")
    if skill_uses_orch(path) or (command and uses_orch(path)):
        steps = ((ORCH_RELATIVE, "the relative step"), (ORCH_JUNIE, "the Junie step"),
                 (ORCH_JUNIE_ONE, "the one-install step"),
                 (ORCH_JUNIE_MANY, "the stop on several Junie installs"))
        if ORCH_LINE not in lines:
            found.append(name + ": uses orch.sh without the ORCH= line")
        found += [name + ": uses orch.sh without " + step
                  for text, step in steps if text not in flat]
        if ORCH_STEPS not in flat:
            found.append(name + ": resolves orch.sh out of the documented order")
    return found


def scan_orch_resolution(root: str) -> List[str]:
    """Each finding of a skill file or command off the orch.sh resolution of
    its form: SKILL.md and commands/*.md carry the full ORCH= resolution when
    using orch.sh (for a skill, whenever SKILL.md or any sibling reference file
    uses it); sibling skill reference files are spared that block, while every
    skill file and command is held to the CLAUDE_PLUGIN_ROOT and plugin-root
    fallback rules. Checked on the flat text, so a sentence wrapped at 80
    columns still counts. A file that cannot be read gets one unread finding
    in place of its resolution, and a readable skill file whose SKILL.md, the
    file that picks its form, cannot be read is not judged."""
    found: List[str] = []
    skills = set(skill_top_files(root))
    for path in skill_and_command_files(root):
        name = relative(root, path)
        lines = readable_lines(path)
        if lines is None:
            found.append(unread_finding(name, "its orch.sh resolution"))
            continue
        if path not in skills:
            found += cross_host_orch_resolution(name, path, lines, command=True)
            continue
        skill = os.path.dirname(path) + "/SKILL.md"
        skill_lines = readable_lines(skill) if os.path.isfile(skill) else []
        if skill_lines is None:
            # The SKILL.md's own unread finding stands for both files.
            continue
        if claude_code_only(skill_lines):
            found += cc_orch_resolution(name, path, lines)
        else:
            found += cross_host_orch_resolution(name, path, lines, command=False)
    return found


# Some hosts drop the execute bit on install or update, so orch.sh is always
# run through bash, quoted or not (#142; docs/host-capabilities.md, "Execute
# bit").
BASH_RUN = 'bash "$ORCH"'
ORCH_RUN = re.compile(r"\$\{?ORCH\b")
BASH_DOCS = ("README.md", "CONTRIBUTING.md", "docs/how-it-works.md", "docs/junie/README.md",
             "docs/antigravity/README.md", "docs/host-capabilities.md")


def scan_orch_bash(root: str) -> List[str]:
    """Each line of a skill file, command or bash-run doc naming $ORCH or
    ${ORCH} other than as bash "$ORCH", with its file and line and the line
    with its bash runs taken out; for a file that cannot be read, one unread
    finding in place of its lines."""
    paths = skill_and_command_files(root) + [path for path in
                                             (root + "/" + doc for doc in BASH_DOCS)
                                             if os.path.isfile(path)]
    found: List[str] = []
    for path in paths:
        lines = readable_lines(path)
        if lines is None:
            found.append(unread_finding(relative(root, path), "its orch.sh runs"))
            continue
        for number, line in enumerate(lines, 1):
            rest = line.replace(BASH_RUN, "")
            if ORCH_RUN.search(rest):
                found.append("%s:%d: runs orch.sh without bash: %s"
                             % (relative(root, path), number, rest))
    return found


# A skill's commands name the plugin root through CLAUDE_PLUGIN_ROOT, never a
# "<plugin root>" placeholder the driver must work out for itself (#155).
PLACEHOLDER = "<plugin root>/"


def scan_plugin_root_placeholder(root: str) -> List[str]:
    """Each line of a skill file or command holding a <plugin root>/
    placeholder, with its file and line; for a file that cannot be read, one
    unread finding in place of its lines."""
    found: List[str] = []
    for path in skill_and_command_files(root):
        name = relative(root, path)
        lines = readable_lines(path)
        if lines is None:
            found.append(unread_finding(name, "its %s placeholders" % PLACEHOLDER))
            continue
        found += ["%s:%d: %s placeholder" % (name, number, PLACEHOLDER)
                  for number, line in enumerate(lines, 1) if PLACEHOLDER in line]
    return found


# With no full install at all, doctor has no orch.sh to run from, so the skill
# is the one that has to explain the failure (#128). One stop text, copied
# into each skill but a Claude-Code-only one (#2718), checked only as a
# copy-match against orch-flow's (ADR-0027): once the Junie install is verified
# (#121), every copy must change together, so they may not drift apart. The
# stop text is located by its first and last lines - the copy-match's anchor,
# not a pinned phrase.
STOP_FIRST = re.compile(r"^If `orch.sh` is at none of these paths")
STOP_LAST = re.compile(r"which is unverified\)\.$")


def stop_text(path: str) -> str:
    """The stop text of the file at <path>: each run of lines from one its
    first line pattern matches to the next its last line pattern matches (or
    the file's end), as awk's range pattern prints them, trailing newlines
    dropped; "" when it has none."""
    kept: List[str] = []
    inside = False
    for line in file_lines(path):
        if not inside and STOP_FIRST.search(line):
            inside = True
        if inside:
            kept.append(line)
            inside = not STOP_LAST.search(line)
    return "".join(line + "\n" for line in kept).rstrip("\n")


def scan_stop_text(root: str) -> List[str]:
    """Each skill whose stop text is not orch-flow's word for word, each
    Claude-Code-only skill carrying any, or orch-flow itself when it carries
    none to match."""
    reference = stop_text(root + "/skills/orch-flow/SKILL.md")
    if not reference:
        return ["skills/orch-flow/SKILL.md: carries no skills-only stop text"]
    found: List[str] = []
    for path in sorted_glob(root, "skills/*/SKILL.md"):
        name = relative(root, path)
        if claude_code_only_skill(path):
            if stop_text(path):
                found.append(name + ": Claude Code only skill carries skills-only stop text")
        elif stop_text(path) != reference:
            found.append(name + ": skills-only stop text differs from orch-flow's")
    return found
