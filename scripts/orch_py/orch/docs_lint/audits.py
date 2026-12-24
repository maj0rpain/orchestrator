"""The docs linter's audit rules (#2485): each audit skill's Hand off step
files its picks through audit file --run, and its Hunt step
reads agent get auditor while the skill runs no agent sync command, runs
audit begin and names the area-<k>.md findings file (ADR-0064); its Report
step runs audit report and its Rank step states each category it files under
as Category: <c>; and orch-audit-tests' opening names the brief whose Brief
section holds the quality rule (#2528). Structure only, never wording
(ADR-0027)."""
from __future__ import annotations

import re
from typing import List

from orch.docs_lint.markdown import (flat_lines, judge_files, md_section, step_section,
                                     step_section_of)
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
    audit file --run."""
    if "audit file --run" in step_section(root + "/" + skill, "Hand off"):
        return []
    return [skill + ": the Hand off step does not file through audit file --run"]


def scan_audit_hunt(root: str) -> List[str]:
    """One line per audit skill missing, one per skill whose Hunt step does
    not name agent get auditor, and one per skill that runs an agent sync
    command - a sentence saying it runs none is allowed. A skill that exists
    but cannot be read gets its failed-read finding alone."""
    def judge(skill: str, lines: List[str]) -> List[str]:
        found: List[str] = []
        if "agent get auditor" not in step_section_of(lines, "Hunt"):
            found.append(skill + ": the Hunt step does not name agent get auditor")
        if '"$ORCH" agent sync' in flat_lines(lines):
            found.append(skill + ": runs an agent sync command")
        return found

    return judge_files(root, AUDIT_SKILLS, "its Hunt step and agent sync runs", judge)


def scan_audit_hunt_run(root: str) -> List[str]:
    """One line per audit skill missing, then, per present skill, one when
    its Hunt step does not name audit begin and one when it does not name the
    area-<k>.md findings file (ADR-0064). A skill that exists but cannot be
    read gets its failed-read finding alone."""
    def judge(skill: str, lines: List[str]) -> List[str]:
        found: List[str] = []
        section = step_section_of(lines, "Hunt")
        if "audit begin" not in section:
            found.append(skill + ": the Hunt step does not name audit begin")
        if "area-<k>.md" not in section:
            found.append(skill + ": the Hunt step does not name the area-<k>.md findings file")
        return found

    return judge_files(root, AUDIT_SKILLS, "its Hunt step", judge, missing_first=True)


def scan_audit_rank_report(root: str) -> List[str]:
    """One line per audit skill missing, then, per present skill, one when
    its Report step does not run audit report and one per category it files
    under that its Rank step does not state in the literal form Category:
    <c>. The Category: check is structural under ADR-0027 and ADR-0077:
    Category: is a field of the ranked-findings body format that orch.sh's
    audit filing parses (the audit noun, orch/audit.py, dies on a finding
    without it), the same token reading the linter gives flag names and the
    closer's labels.
    A skill that exists but cannot be read gets its failed-read finding
    alone."""
    def judge(skill: str, lines: List[str]) -> List[str]:
        found: List[str] = []
        if "audit report" not in step_section_of(lines, "Report"):
            found.append(skill + ": the Report step does not run audit report")
        rank = step_section_of(lines, "Rank")
        found += [skill + ": the Rank step does not state Category: " + category
                  for category in AUDIT_CATEGORIES[skill] if "Category: " + category not in rank]
        return found

    return judge_files(root, AUDIT_SKILLS, "its Report and Rank steps", judge,
                       missing_first=True)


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
    def judge_opening(skill: str, lines: List[str]) -> List[str]:
        if TEST_AUDITOR in flat_lines(_opening(lines)):
            return []
        return [skill + ": the opening does not name " + TEST_AUDITOR]

    def judge_brief(agent: str, lines: List[str]) -> List[str]:
        if "**The quality rule.**" in flat_lines(md_section(lines, "## Brief")):
            return []
        return [agent + ": the Brief section lacks **The quality rule.**"]

    return (judge_files(root, (AUDIT_TESTS_SKILL,), "its opening", judge_opening)
            + judge_files(root, (TEST_AUDITOR,), "its ## Brief section", judge_brief))
