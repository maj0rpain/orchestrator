"""The docs linter's audit rules (#2485): each audit skill's Hand off step
files its picks through the batch form, audit file --run, and its Hunt step
reads agent get auditor while the skill runs no agent sync command, runs
audit begin and names the area-<k>.md findings file (ADR-0064); its Report
step runs audit report and its Rank step states each category it files under
as Category: <c>; and orch-audit-tests' opening names the brief whose Brief
section holds the quality rule (#2528). Structure only, never wording
(ADR-0027)."""
from __future__ import annotations

import os
import re
from typing import List

from orch.docs_lint.markdown import (files_present, flat_lines, md_section, readable_lines,
                                     step_section, step_section_of, unread_finding)
from orch.docs_lint.skills import AUDIT_CODE_SKILL, AUDIT_DOCS_SKILL, AUDIT_TESTS_SKILL
from orch.markdown import unfenced_lines

AUDIT_SKILLS = (AUDIT_DOCS_SKILL, AUDIT_CODE_SKILL, AUDIT_TESTS_SKILL)
# The categories each audit skill files its findings under.
AUDIT_CATEGORIES = {
    AUDIT_DOCS_SKILL: ("documentation",),
    AUDIT_CODE_SKILL: ("bug", "enhancement"),
    AUDIT_TESTS_SKILL: ("enhancement",),
}
# The test auditor's brief, which holds the quality rule orch-audit-tests applies.
TEST_AUDITOR = "agents/orch-test-auditor.md"
_NUMBERED_STEP = re.compile("## [0-9]+\\. ")


def scan_hand_off_batch(root: str, skill: str) -> List[str]:
    """One line when <skill>'s Hand off step does not file its picks through
    the batch form (audit file --run)."""
    if "audit file --run" in step_section(root + "/" + skill, "Hand off"):
        return []
    return [skill + ": the Hand off step does not file through audit file --run"]


def scan_audit_hunt(root: str) -> List[str]:
    """One line per audit skill missing, one per skill whose Hunt step does
    not name agent get auditor, and one per skill that runs an agent sync
    command - a sentence saying it runs none is allowed. A skill that exists
    but cannot be read gets its failed-read finding alone."""
    found: List[str] = []
    for skill in AUDIT_SKILLS:
        path = root + "/" + skill
        if not os.path.isfile(path):
            found.append(skill + ": missing")
            continue
        lines = readable_lines(path)
        if lines is None:
            found.append(unread_finding(skill, "its Hunt step and agent sync runs"))
            continue
        if "agent get auditor" not in step_section_of(lines, "Hunt"):
            found.append(skill + ": the Hunt step does not name agent get auditor")
        if '"$ORCH" agent sync' in flat_lines(lines):
            found.append(skill + ": runs an agent sync command")
    return found


def scan_audit_hunt_run(root: str) -> List[str]:
    """One line per audit skill missing, then, per present skill, one when
    its Hunt step does not name audit begin and one when it does not name the
    area-<k>.md findings file (ADR-0064). A skill that exists but cannot be
    read gets its failed-read finding alone."""
    found, present = files_present(root, AUDIT_SKILLS)
    for skill in present:
        lines = readable_lines(root + "/" + skill)
        if lines is None:
            found.append(unread_finding(skill, "its Hunt step"))
            continue
        section = step_section_of(lines, "Hunt")
        if "audit begin" not in section:
            found.append(skill + ": the Hunt step does not name audit begin")
        if "area-<k>.md" not in section:
            found.append(skill + ": the Hunt step does not name the area-<k>.md findings file")
    return found


def scan_audit_rank_report(root: str) -> List[str]:
    """One line per audit skill missing, then, per present skill, one when
    its Report step does not run audit report and one per category it files
    under that its Rank step does not state in the literal form Category:
    <c>. The Category: check is structural under ADR-0027: Category: is a
    field of the ranked-findings body format that orch.sh's audit filing
    parses (the audit noun, orch/audit.py, dies on a finding without it), the
    same token reading the linter gives flag names and the closer's labels.
    A skill that exists but cannot be read gets its failed-read finding
    alone."""
    found, present = files_present(root, AUDIT_SKILLS)
    for skill in present:
        lines = readable_lines(root + "/" + skill)
        if lines is None:
            found.append(unread_finding(skill, "its Report and Rank steps"))
            continue
        if "audit report" not in step_section_of(lines, "Report"):
            found.append(skill + ": the Report step does not run audit report")
        rank = step_section_of(lines, "Rank")
        found += [skill + ": the Rank step does not state Category: " + category
                  for category in AUDIT_CATEGORIES[skill] if "Category: " + category not in rank]
    return found


def _opening(lines: List[str]) -> List[str]:
    """<lines> before the first numbered step heading outside a fence."""
    cut = next((number - 1 for number, line in unfenced_lines(lines)
                if _NUMBERED_STEP.match(line)), len(lines))
    return lines[:cut]


def scan_quality_rule_home(root: str) -> List[str]:
    """One line when orch-audit-tests' opening - its text before the first
    numbered step heading outside a fence (unfenced_lines) - does not name
    agents/orch-test-auditor.md, and one when that agent's Brief section
    lacks the bolded label **The quality rule.** (#2528); a "<file>: missing"
    line for either file absent, and its failed-read line for either file
    that exists but cannot be read."""
    found: List[str] = []
    skill = root + "/" + AUDIT_TESTS_SKILL
    if not os.path.isfile(skill):
        found.append(AUDIT_TESTS_SKILL + ": missing")
    else:
        skill_lines = readable_lines(skill)
        if skill_lines is None:
            found.append(unread_finding(AUDIT_TESTS_SKILL, "its opening"))
        elif TEST_AUDITOR not in flat_lines(_opening(skill_lines)):
            found.append(AUDIT_TESTS_SKILL + ": the opening does not name " + TEST_AUDITOR)
    agent = root + "/" + TEST_AUDITOR
    if not os.path.isfile(agent):
        found.append(TEST_AUDITOR + ": missing")
    else:
        agent_lines = readable_lines(agent)
        if agent_lines is None:
            found.append(unread_finding(TEST_AUDITOR, "its ## Brief section"))
        elif "**The quality rule.**" not in flat_lines(md_section(agent_lines, "## Brief")):
            found.append(TEST_AUDITOR + ": the Brief section lacks **The quality rule.**")
    return found
