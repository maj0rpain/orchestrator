"""The docs linter's skills' structure rules: the load-bearing headings a
model is sent to by name stay present and in order (#285); each audit skill
keeps its command and its numbered step headings (#1309, #2485); every
reference file beside a SKILL.md is named by it (#1147, #1145), and the spec
review's by the sites that need them; quick implementation's steps 1 to 3 run
the unattended modes defined in their own skills (#616); each skill's
description fits the Agent Skills cap and its SKILL.md body Antigravity's load
cap (#4054); a side checkout's recorded issue is read by step 1, prefilled and
in the glossary (#874); and orch-interview's Closing holds its four route
options (#1980). Structure only, never wording (ADR-0027)."""
from __future__ import annotations

import os
import re
from typing import List, Sequence, Tuple

from orch import glossary
from orch.common import byte_lines, file_lines, read_bytes_opt
from orch.docs_lint.markdown import (file_text, flat_lines, flat_text, md_section,
                                     readable_lines, relative, skill_description_of,
                                     skill_entry_files, skill_top_files, unread_finding)
from orch.docs_lint.phrases import Site, scan_names_phrase
from orch.markdown import unfenced_lines
from orch.space_class import SPACE_CLASS

# Some headings are load-bearing: a step or section that a model is sent to by
# name. Each must stay present exactly as written, in the listed order. The
# list holds headings of skills, agents and the shared docs/ procedures they
# point at (docs/pr-writing.md, docs/turn-final-reply.md), never glossary or
# ADR entries, and nothing below heading level. One (file, heading) pair each,
# the file under the plugin root, in the order the headings must appear within
# their file.
REQUIRED_HEADINGS: Tuple[Tuple[str, str], ...] = (
    ('agents/orch-fixer.md', '## Checking the PR body'),
    ('agents/orch-fixer.md', '## The record'),
    ('agents/orch-implementer.md', '## Root-cause fixes'),
    ('agents/orch-reviewer-standards.md', '## Root-cause check'),
    ('agents/orch-reviewer-standards.md', '## Doc-agreement check'),
    ('skills/orch-flow/phase-spec.md', '# Phase: spec'),
    ('skills/orch-flow/phase-spec.md', '## In an autopilot flow'),
    ('skills/orch-flow/phase-implement.md', '# Phase: implement'),
    ('skills/orch-handoff/SKILL.md', '## In an autopilot flow'),
    ('skills/orch-handoff/SKILL.md', '## Amending Rejected alternatives'),
    ('skills/orch-handoff/SKILL.md', '## What belongs in one'),
    ('skills/orch-handoff/SKILL.md', '### `01-plan.md` (plan -> spec)'),
    ('skills/orch-interview/SKILL.md', '## The interview'),
    ('skills/orch-interview/SKILL.md', '## Domain language'),
    ('skills/orch-interview/SKILL.md', '## Glossary and ADR wording goes into the plan'),
    ('skills/orch-interview/SKILL.md', '## Closing'),
    ('skills/orch-interview/SKILL.md', '### Autopilot route'),
    ('skills/orch-interview/unattended.md', '# Unattended interview'),
    ('skills/orch-quick-implement/SKILL.md', '## 1. Require a linked issue'),
    ('skills/orch-quick-implement/SKILL.md', '## 2. Run an unattended spec review'),
    ('skills/orch-quick-implement/SKILL.md', '## 3. Publish the ticket breakdown'),
    ('skills/orch-quick-implement/SKILL.md', '## 6. Review'),
    ('skills/orch-quick-implement/SKILL.md', '## 7. Open the PR'),
    ('skills/orch-review/autopilot.md', '# Autopilot review loop'),
    ('skills/orch-review/autopilot.md', '## Before the first iteration'),
    ('skills/orch-review/autopilot.md', '### Autopilot budget'),
    ('skills/orch-review/autopilot.md', '## Termination'),
    ('skills/orch-review/termination.md', '# CI, Termination, and the closer'),
    ('skills/orch-review/termination.md', '## CI'),
    ('skills/orch-review/termination.md', '### CI failure judgement'),
    ('skills/orch-review/termination.md', '## Termination'),
    ('skills/orch-review/termination.md', '## The closer'),
    ('skills/orch-review/triage.md', '# Triage, severity, and clean-iteration records'),
    ('skills/orch-review/triage.md', '## Dispositions and triage rules'),
    ('skills/orch-review/triage.md', '## Clean-iteration record'),
    ('skills/orch-review/triage.md', '## Severity'),
    ('skills/orch-review/triage.md', '## Authority: what the loop refuses to act on'),
    ('skills/orch-review-pass/SKILL.md', '## Review pass'),
    ('skills/orch-review-pass/SKILL.md', '## Standalone review pass'),
    ('skills/orch-spec-review/SKILL.md', '## Standalone spec review'),
    ('skills/orch-spec-review/SKILL.md', '## Consolidation'),
    ('skills/orch-spec-review/SKILL.md', '## Disposition'),
    ('skills/orch-spec-review/applying.md', '# Batch view, answers, and applying'),
    ('skills/orch-spec-review/applying.md', '## Batch view and interactive answers'),
    ('skills/orch-spec-review/applying.md', '## Applying the answer'),
    ('skills/orch-spec-review/applying.md', '## The changelog'),
    ('skills/orch-spec-review/batch-file.md', '# The batch file'),
    ('skills/orch-spec-review/spec-phase.md', '# Spec phase'),
    ('skills/orch-spec-review/spec-phase.md', '## Inputs'),
    ('skills/orch-spec-review/standalone.md', '# Standalone spec review'),
    ('skills/orch-spec-review/tickets-follow-the-spec.md', '# Tickets follow the spec'),
    ('skills/orch-spec-review/unattended-spec-review.md', '# Unattended spec review'),
    ('skills/orch-to-spec/SKILL.md', '## Rewrite the issue'),
    ('skills/orch-to-spec/SKILL.md', '## Unattended rewrite'),
    ('skills/orch-to-tickets/SKILL.md', '### 4. Quiz the user'),
    ('skills/orch-to-tickets/SKILL.md', '## Unattended breakdown'),
    ('skills/orch-to-tickets/SKILL.md', '## Ticket template'),
    ('docs/pr-writing.md', '## Style rules'),
    ('docs/pr-writing.md', '## Body layout'),
    ('docs/turn-final-reply.md', '## Turn-final reply'),
    ('docs/turn-final-reply.md', '## Near-miss reply'),
    ('docs/turn-final-reply.md', '## Question path'),
    ('docs/turn-final-reply.md', '## Unattended printout'),
)


def scan_required_headings(root: str,
                           pairs: Sequence[Tuple[str, str]] = REQUIRED_HEADINGS) -> List[str]:
    """Each heading of <pairs> missing from its file, or found above the
    heading listed before it in that file. A heading counts only on a line
    outside a fenced code block (unfenced_lines): a fenced copy is no
    heading."""
    found: List[str] = []
    last, prev = "", 0
    heading_lines: dict = {}
    for name, heading in pairs:
        if not name:
            continue
        if name != last:
            last, prev = name, 0
            heading_lines = {}
            for n, line in unfenced_lines(file_lines(root + "/" + name)):
                if line.startswith("#") and line not in heading_lines:
                    heading_lines[line] = n
        number = heading_lines.get(heading, 0)
        if not number:
            found.append("%s: missing required heading: %s" % (name, heading))
        elif number < prev:
            found.append("%s: required heading out of order: %s" % (name, heading))
        else:
            prev = number
    return found


# orch-audit-tests is defined by its seven steps, orch-audit-docs and
# orch-audit-code by the same six; each command routes to its skill.
AUDIT_TESTS_SKILL = "skills/orch-audit-tests/SKILL.md"
AUDIT_TESTS_STEPS = ("Scope", "Measure", "Partition", "Hunt", "Rank", "Report", "Hand off")
AUDIT_DOCS_SKILL = "skills/orch-audit-docs/SKILL.md"
AUDIT_CODE_SKILL = "skills/orch-audit-code/SKILL.md"
AUDIT_STEPS = ("Scope", "Partition", "Hunt", "Rank", "Report", "Hand off")


def scan_skill_steps(root: str, name: str, skill: str, steps: Sequence[str]) -> List[str]:
    """One line when commands/<name>.md is missing, cannot be read or routes
    elsewhere than orch-<name>, and one per step heading (## <n>. <step>, one per step of
    <steps>) missing from <skill> or out of order."""
    found: List[str] = []
    command = "commands/%s.md" % name
    path = root + "/" + command
    if not os.path.isfile(path):
        found.append(command + ": missing")
    else:
        lines = readable_lines(path)
        if lines is None:
            found.append(unread_finding(command, "its route"))
        elif "`orchestrator:orch-%s` and follow it" % name not in flat_lines(lines):
            found.append("%s: does not route to orch-%s" % (command, name))
    pairs = [(skill, "## %d. %s" % (number, step)) for number, step in enumerate(steps, 1)]
    return found + scan_required_headings(root, pairs)


# A skill's SKILL.md is the entrypoint (capped at 24000 body bytes); path-only
# or shared detail sections sit in reference files beside it, read on demand.
# A reference file is a .md file directly in skills/<name>/ other than
# SKILL.md, and its SKILL.md names it, so no reference file is orphaned. The
# files are worked out from each skill's directory, never listed here.
def scan_skill_refs(root: str) -> List[str]:
    """One line per reference file its skill's SKILL.md does not name."""
    found: List[str] = []
    for path in skill_top_files(root):
        directory, base = os.path.split(path)
        if base == "SKILL.md":
            continue
        if base not in file_text(directory + "/SKILL.md"):
            found.append("%s/SKILL.md: does not name %s" % (relative(root, directory), base))
    return found


SPEC_PHASE = "skills/orch-flow/phase-spec.md"
_NUMBERED = re.compile("[0-9]+\\. ")


def scan_spec_review_refs(root: str) -> List[str]:
    """One line per site that lost its name: orch-flow's spec phase, which
    alone needs orch-spec-review's spec-phase.md, names it in its step 4,
    where it invokes the review; orch-spec-review's Applying the answer names
    the spec-review apply command."""
    found: List[str] = []
    step: List[str] = []
    inside = False
    for line in md_section(file_lines(root + "/" + SPEC_PHASE), "# Phase: spec") or []:
        if _NUMBERED.match(line):
            inside = line.startswith("4. ")
        if inside:
            step.append(line)
    if "spec-phase.md" not in flat_lines(step):
        found.append(SPEC_PHASE + ": spec phase step 4 does not name orch-spec-review's"
                     " spec-phase.md")
    return found + scan_names_phrase(
        root, (Site("skills/orch-spec-review/applying.md", "## Applying the answer"),),
        "spec-review apply")


QUICK = "skills/orch-quick-implement/SKILL.md"


def quick_step_refers(root: str, heading: str, skill: str, section: str, noun: str) -> List[str]:
    """One line when quick implementation's <heading> step does not name
    `<skill>` and its **<section>**, the <noun> it runs. A name ending in one
    s (orch-to-tickets) takes a bare apostrophe."""
    owner = skill + ("'" if skill.endswith("s") and not skill.endswith("ss") else "'s")
    body = flat_lines(md_section(file_lines(root + "/" + QUICK), heading))
    if "`%s`" % skill in body and "**%s**" % section in body:
        return []
    number = heading[len("## "):].split(".")[0]
    return ["%s: step %s does not refer to %s **%s** %s" % (QUICK, number, owner, section, noun)]


# Quick implementation runs hands-off through three unattended modes, each
# defined once in its own skill; its steps 1, 2 and 3 run those modes rather
# than keeping their own copies, as step 6 runs the Review pass.
UNATTENDED_MODES = (("## 1. Require a linked issue", "orch-to-spec", "Unattended rewrite"),
                    ("## 2. Run an unattended spec review", "orch-spec-review",
                     "Unattended spec review"),
                    ("## 3. Publish the ticket breakdown", "orch-to-tickets",
                     "Unattended breakdown"))


def scan_unattended_modes(root: str) -> List[str]:
    """One line per step 1, 2 or 3 that does not refer to its mode."""
    return [line for heading, skill, section in UNATTENDED_MODES
            for line in quick_step_refers(root, heading, skill, section, "mode")]


# The Agent Skills spec caps a skill's frontmatter description at 1024
# characters - characters, not bytes.
def scan_skill_description_length(root: str) -> List[str]:
    """One line per skill whose frontmatter description is over 1024
    characters, and one unread finding per SKILL.md that cannot be read."""
    found: List[str] = []
    for path in skill_entry_files(root):
        lines = readable_lines(path)
        if lines is None:
            found.append(unread_finding(relative(root, path), "its description"))
            continue
        line = skill_description_of(lines)
        text = line[len("description: "):] if line.startswith("description: ") else line
        if len(text) > 1024:
            found.append("%s: description is %d characters, over 1024"
                         % (relative(root, path), len(text)))
    return found


def frontmatter_bytes(data: bytes) -> int:
    """The bytes of <data>'s frontmatter, its `---` fences included, a fence
    read with any CR before its newline; 0 when line 1 is no fence or the
    fence never closes, so a broken fence cannot hide body bytes."""
    lines = byte_lines(data)
    if not lines or lines[0].rstrip(b"\r") != b"---":
        return 0
    size = len(lines[0]) + 1
    for line in lines[1:]:
        size += len(line) + 1
        if line.rstrip(b"\r") == b"---":
            return size
    return 0


# Antigravity CLI loads a SKILL.md only when its body, after its frontmatter,
# is at most 24000 bytes; the reference files beside it are loaded on demand
# and are not capped.
def scan_skill_body_size(root: str) -> List[str]:
    """One line per SKILL.md whose body is over 24000 bytes, and one unread
    finding per SKILL.md that cannot be read."""
    found: List[str] = []
    for path in skill_entry_files(root):
        data = read_bytes_opt(path)
        if data is None:
            found.append(unread_finding(relative(root, path), "its body"))
            continue
        size = max(len(data) - frontmatter_bytes(data), 0)
        if size > 24000:
            found.append("%s: body is %d bytes, over 24000" % (relative(root, path), size))
    return found


# A side checkout made for a quick implementation records its issue, and a
# session opened in it picks the issue up: quick implementation's step 1 reads
# side-checkout issue, both skills' side routes open the new session with the
# command already typed, and quick implementation's passes --issue.
FLOW = "skills/orch-flow/SKILL.md"
SIDE_CHECKOUT_SENTENCE = ("One made for a quick implementation records that implementation's"
                          " issue, so a session opened in it picks the issue up without being"
                          " told.")


def scan_side_checkout_issue(root: str) -> List[str]:
    """One line per break of the recorded-issue rule. The glossary entry is
    read through orch.glossary's show_file, so its grammar is never
    re-derived here."""
    found: List[str] = []
    quick = file_lines(root + "/" + QUICK)
    if "side-checkout issue" not in flat_lines(md_section(quick, "## 1. Require a linked issue")):
        found.append(QUICK + ": step 1 does not name side-checkout issue")
    quick_side = flat_lines(md_section(quick, "## Starting in a side checkout"))
    if 'claude "/orchestrator:quick-implement <issue>"' not in quick_side:
        found.append(QUICK + ': ## Starting in a side checkout does not prefill claude'
                     ' "/orchestrator:quick-implement <issue>"')
    if "--issue" not in quick_side:
        found.append(QUICK + ": ## Starting in a side checkout does not pass --issue")
    flow_side = flat_lines(md_section(file_lines(root + "/" + FLOW),
                                      "### Starting in a side checkout"))
    if 'claude "/orchestrator:next"' not in flow_side:
        found.append(FLOW + ': ### Starting in a side checkout does not prefill claude'
                     ' "/orchestrator:next"')
    entry = flat_text(glossary.show_file(root + "/GLOSSARY.md", "Side checkout"))
    if SIDE_CHECKOUT_SENTENCE not in entry:
        found.append("GLOSSARY.md: the **Side checkout** entry does not carry the recorded-issue"
                     " sentence")
    return found


INTERVIEW = "skills/orch-interview/SKILL.md"
_ROUTE_OPTION = re.compile(SPACE_CLASS + "*[0-9]+\\. ")


def scan_interview_closing(root: str) -> List[str]:
    """One line when orch-interview's ## Closing section does not hold
    exactly four numbered route options. A missing section is
    scan_required_headings' to report."""
    section = md_section(file_lines(root + "/" + INTERVIEW), "## Closing")
    if section is None:
        return []
    count = sum(1 for line in section if _ROUTE_OPTION.match(line))
    if count == 4:
        return []
    return ["%s: the ## Closing section has %d numbered route options, not 4" % (INTERVIEW, count)]
