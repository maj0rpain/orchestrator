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

import functools
import itertools
import os
import re
from typing import Dict, List, NamedTuple, Sequence, Tuple

from orch import glossary
from orch.common import byte_lines, read_bytes_opt
from orch.docs_lint.markdown import (flat_lines, flat_text, judge_files, md_section, relative,
                                     skill_description_of, skill_entry_files, skill_top_files)
from orch.docs_lint.tokens import Site, scan_names_token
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
    ('skills/orch-interview/blockers.md', '# Blockers between issues'),
    ('skills/orch-interview/blockers.md', '## Order against other issues'),
    ('skills/orch-interview/blockers.md', '## Writing the agreed blockers'),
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


def _heading_findings(name: str, lines: List[str], headings: Sequence[str]) -> List[str]:
    """scan_required_headings' lines for the one run of <headings> listed for
    the file <name>, whose lines are <lines>."""
    first_at: Dict[str, int] = {}
    for number, line in unfenced_lines(lines):
        if line.startswith("#"):
            first_at.setdefault(line, number)
    found: List[str] = []
    previous = 0
    for heading in headings:
        number = first_at.get(heading)
        if number is None:
            found.append("%s: missing required heading: %s" % (name, heading))
        elif number < previous:
            found.append("%s: required heading out of order: %s" % (name, heading))
        else:
            previous = number
    return found


def scan_required_headings(root: str,
                           pairs: Sequence[Tuple[str, str]] = REQUIRED_HEADINGS) -> List[str]:
    """Each heading of <pairs> missing from its file, or found above the
    heading listed before it in that file. A heading counts only on a line
    outside a fenced code block (unfenced_lines): a fenced copy is no
    heading. Each run of consecutive pairs of one file is judged on its own."""
    found: List[str] = []
    for name, run in itertools.groupby(pairs, key=lambda pair: pair[0]):
        judge = functools.partial(_heading_findings, headings=[heading for _, heading in run])
        found += judge_files(root, (name,), "its required headings", judge)
    return found


# orch-audit-tests is defined by its seven steps, orch-audit-docs and
# orch-audit-code by the same six; each command routes to its skill.
AUDIT_TESTS_SKILL = "skills/orch-audit-tests/SKILL.md"
AUDIT_TESTS_STEPS = ("Scope", "Measure", "Partition", "Hunt", "Rank", "Report", "Hand off")
AUDIT_DOCS_SKILL = "skills/orch-audit-docs/SKILL.md"
AUDIT_CODE_SKILL = "skills/orch-audit-code/SKILL.md"
AUDIT_STEPS = ("Scope", "Partition", "Hunt", "Rank", "Report", "Hand off")


def scan_skill_steps(root: str, name: str, skill: str, steps: Sequence[str]) -> List[str]:
    """One line when commands/<name>.md routes elsewhere than orch-<name>,
    then one per step heading (## <n>. <step>, one per step of <steps>)
    missing from <skill> or out of order."""
    def judge(command: str, lines: List[str]) -> List[str]:
        if "`orchestrator:orch-%s` and follow it" % name in flat_lines(lines):
            return []
        return ["%s: does not route to orch-%s" % (command, name)]

    pairs = [(skill, "## %d. %s" % (number, step)) for number, step in enumerate(steps, 1)]
    return (judge_files(root, ("commands/%s.md" % name,), "its route", judge)
            + scan_required_headings(root, pairs))


def _unnamed_references(name: str, lines: List[str], references: Sequence[str]) -> List[str]:
    """scan_skill_refs' lines for the one SKILL.md <name>, whose lines are
    <lines>, beside the files <references>."""
    text = "\n".join(lines)
    return ["%s: does not name %s" % (name, reference) for reference in references
            if reference not in text]


# A skill's SKILL.md is the entrypoint (capped at 24000 body bytes); path-only
# or shared detail sections sit in reference files beside it, read on demand.
# A reference file is a .md file directly in skills/<name>/ other than
# SKILL.md, and its SKILL.md names it, so no reference file is orphaned. The
# files are worked out from each skill's directory, never listed here.
def scan_skill_refs(root: str) -> List[str]:
    """One line per reference file its skill's SKILL.md does not name."""
    found: List[str] = []
    for directory, paths in itertools.groupby(skill_top_files(root), key=os.path.dirname):
        names = [os.path.basename(path) for path in paths]
        references = [name for name in names if name != "SKILL.md"]
        if references:
            judge = functools.partial(_unnamed_references, references=references)
            found += judge_files(root, (relative(root, directory) + "/SKILL.md",),
                                 "its reference file names", judge)
    return found


SPEC_PHASE = "skills/orch-flow/phase-spec.md"
_NUMBERED = re.compile("[0-9]+\\. ")


def scan_spec_review_refs(root: str) -> List[str]:
    """One line per site that lost its name: orch-flow's spec phase, which
    alone needs orch-spec-review's spec-phase.md, names it in its step 4,
    where it invokes the review; orch-spec-review's Applying the answer names
    the spec-review apply command."""
    def judge(path: str, lines: List[str]) -> List[str]:
        step: List[str] = []
        inside = False
        for line in md_section(lines, "# Phase: spec") or []:
            if _NUMBERED.match(line):
                inside = line.startswith("4. ")
            if inside:
                step.append(line)
        if "spec-phase.md" in flat_lines(step):
            return []
        return [path + ": spec phase step 4 does not name orch-spec-review's spec-phase.md"]

    applying = Site("skills/orch-spec-review/applying.md", "## Applying the answer")
    return (judge_files(root, (SPEC_PHASE,), "its spec phase step 4", judge)
            + scan_names_token(root, (applying,), "spec-review apply"))


QUICK = "skills/orch-quick-implement/SKILL.md"


class StepRun(NamedTuple):
    """What a step of quick implementation runs: <heading>, the step's; the
    <skill> that owns it; and the <section> of that skill, in bold there."""

    heading: str
    skill: str
    section: str


def quick_steps_refer(root: str, steps: Sequence[StepRun], what: str, noun: str) -> List[str]:
    """One line per step of <steps> in quick implementation that does not name
    its `<skill>` and that skill's **<section>**, the <noun> it runs; <what>
    names the steps in an unread line. A name ending in one s
    (orch-to-tickets) takes a bare apostrophe."""
    def judge(path: str, lines: List[str]) -> List[str]:
        found: List[str] = []
        for heading, skill, section in steps:
            body = flat_lines(md_section(lines, heading))
            if "`%s`" % skill in body and "**%s**" % section in body:
                continue
            owner = skill + ("'" if skill.endswith("s") and not skill.endswith("ss") else "'s")
            number = heading[len("## "):].split(".")[0]
            found.append("%s: step %s does not refer to %s **%s** %s"
                         % (path, number, owner, section, noun))
        return found

    return judge_files(root, (QUICK,), what, judge)


# Quick implementation runs hands-off through three unattended modes, each
# defined once in its own skill; its steps 1, 2 and 3 run those modes rather
# than keeping their own copies, as step 6 runs the Review pass.
UNATTENDED_MODES = (
    StepRun("## 1. Require a linked issue", "orch-to-spec", "Unattended rewrite"),
    StepRun("## 2. Run an unattended spec review", "orch-spec-review", "Unattended spec review"),
    StepRun("## 3. Publish the ticket breakdown", "orch-to-tickets", "Unattended breakdown"))


def scan_unattended_modes(root: str) -> List[str]:
    """One line per step 1, 2 or 3 that does not refer to its mode."""
    return quick_steps_refer(root, UNATTENDED_MODES, "its steps 1 to 3", "mode")


# The Agent Skills spec caps a skill's frontmatter description at 1024
# characters - characters, not bytes.
def scan_skill_description_length(root: str) -> List[str]:
    """One line per skill whose frontmatter description is over 1024
    characters."""
    def judge(path: str, lines: List[str]) -> List[str]:
        line = skill_description_of(lines)
        text = line[len("description: "):] if line.startswith("description: ") else line
        if len(text) > 1024:
            return ["%s: description is %d characters, over 1024" % (path, len(text))]
        return []

    paths = [relative(root, path) for path in skill_entry_files(root)]
    return judge_files(root, paths, "its description", judge)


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
    """One line per SKILL.md whose body is over 24000 bytes."""
    def judge(path: str, data: bytes) -> List[str]:
        size = max(len(data) - frontmatter_bytes(data), 0)
        if size > 24000:
            return ["%s: body is %d bytes, over 24000" % (path, size)]
        return []

    paths = [relative(root, path) for path in skill_entry_files(root)]
    return judge_files(root, paths, "its body", judge, reader=read_bytes_opt)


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
    re-derived here. A missing or unreadable GLOSSARY.md reads as one with no
    entries, so it gives the entry's line, not a missing or unread one."""
    def judge_quick(path: str, lines: List[str]) -> List[str]:
        found: List[str] = []
        step = flat_lines(md_section(lines, "## 1. Require a linked issue"))
        if "side-checkout issue" not in step:
            found.append(path + ": step 1 does not name side-checkout issue")
        side = flat_lines(md_section(lines, "## Starting in a side checkout"))
        if 'claude "/orchestrator:quick-implement <issue>"' not in side:
            found.append(path + ': ## Starting in a side checkout does not prefill claude'
                         ' "/orchestrator:quick-implement <issue>"')
        if "--issue" not in side:
            found.append(path + ": ## Starting in a side checkout does not pass --issue")
        return found

    def judge_flow(path: str, lines: List[str]) -> List[str]:
        side = flat_lines(md_section(lines, "### Starting in a side checkout"))
        if 'claude "/orchestrator:next"' in side:
            return []
        return [path + ': ### Starting in a side checkout does not prefill claude'
                ' "/orchestrator:next"']

    found = judge_files(root, (QUICK,), "its step 1 and ## Starting in a side checkout section",
                        judge_quick)
    found += judge_files(root, (FLOW,), "its ### Starting in a side checkout section", judge_flow)
    entry = flat_text(glossary.show_file(root + "/GLOSSARY.md", "Side checkout"))
    if SIDE_CHECKOUT_SENTENCE not in entry:
        found.append("GLOSSARY.md: the **Side checkout** entry does not carry the recorded-issue"
                     " sentence")
    return found


INTERVIEW = "skills/orch-interview/SKILL.md"
_ROUTE_OPTION = re.compile(SPACE_CLASS + "*[0-9]+\\. ")


def scan_interview_closing(root: str) -> List[str]:
    """One line when orch-interview's ## Closing section does not hold
    exactly four numbered route options. A missing section or a missing file
    is scan_required_headings' to report."""
    def judge(path: str, lines: List[str]) -> List[str]:
        section = md_section(lines, "## Closing")
        if section is None:
            return []
        count = sum(1 for line in section if _ROUTE_OPTION.match(line))
        if count == 4:
            return []
        return ["%s: the ## Closing section has %d numbered route options, not 4" % (path, count)]

    return judge_files(root, (INTERVIEW,), "its ## Closing section", judge, required=False)
