"""The docs linter's review loop and review pass rules: a review pass is
defined once, in orch-review-pass, and quick implementation's step 6 runs it
(#342); a standalone pass reads earlier declines through pr comments, and the
pass's and the loop's reviewer prompts are the seven variables (#418, #1532,
ADR-0045); a standalone pass takes --no-smells, which hides zen of python
findings too, and the command offers it (#419, #4524);
the agents that write tests carry one Cheapest sufficient test paragraph, and
the Standards reviewer its four test-cost smells outside the smell baseline
(#1307, ADR-0018); a case the spec's Testing Decisions name outranks a
test-cost finding in the three sections that hold that rule (#4516,
ADR-0070); and the pass lives in its own skill, which refers into no
loop section, while every caller invokes it and orch-review keeps no copy
(#1138). Structure only, never wording (ADR-0027)."""
from __future__ import annotations

import re
from typing import List, Sequence

from orch.common import trim
from orch.docs_lint.markdown import (NotRead, flat_lines, judge_files, md_section,
                                     md_section_first_block, read_file, skill_body_of,
                                     skill_description_of)
from orch.docs_lint.skills import QUICK, StepRun, quick_steps_refer
from orch.docs_lint.tokens import Site, scan_names_token

PASS = "skills/orch-review-pass/SKILL.md"
REVIEW = "skills/orch-review/SKILL.md"
STANDALONE = Site(PASS, "## Standalone review pass")


def names_with_bold(text: str, token: str, bold: str) -> bool:
    """<text> names <token>, as given, and <bold> in bold, as **<bold>**."""
    return token in text and "**%s**" % bold in text


# A review pass is defined once, in orch-review-pass's ## Review pass section,
# which starts with review-pass begin. Quick implementation's step 6 runs that
# section rather than keeping its own copy.
def scan_review_pass(root: str) -> List[str]:
    """One line per break of that rule."""
    step = StepRun("## 6. Review", "orch-review-pass", "Review pass")
    return (scan_names_token(root, (Site(PASS, "## Review pass"),), "review-pass begin")
            + quick_steps_refer(root, (step,), "its step 6", "section"))


def holds_prompt(lines: List[str], heading: str, prompt: Sequence[str]) -> bool:
    """The first fenced block of the <heading> section of <lines>, any blank
    lines ending it dropped, is the lines of <prompt>."""
    block = "\n".join(md_section_first_block(lines, heading)).rstrip("\n")
    return block == "\n".join(prompt)


# The reviewers hear of earlier passes only through the known-items file: the
# pass's step 3 prompt is these seven variables, Standards last, and carries no
# earlier items inline (ADR-0045).
PASS_PROMPT = ("Base SHA: <base SHA>", "Spec issue: #<issue>", "Iteration: <NN>",
               "Report path: <prefix>-<standards|spec>.md", "orch.sh: <the path ORCH holds>",
               "Known items: <prefix>-known.md", "Standards: <the line review standards printed>")


# A standalone review pass reads earlier passes' declines through pr comments
# and lists what it dropped as **Previously declined**.
def scan_previously_declined(root: str) -> List[str]:
    """One line per break of that rule, and one when the pass's reviewer
    prompt is not the seven variables."""
    def judge(path: str, lines: List[str]) -> List[str]:
        if holds_prompt(lines, "## Review pass", PASS_PROMPT):
            return []
        return ["%s: ## Review pass step 3's reviewer prompt is not the seven variables" % path]

    return (scan_names_token(root, (STANDALONE,), "pr comments")
            + scan_names_token(root, (STANDALONE,), "**Previously declined**")
            + judge_files(root, (PASS,), "its ## Review pass prompt block", judge))


# The review loop's reviewers get the same seven variables, with the loop's own
# placeholders.
LOOP_PROMPT = ("Base SHA: <this iteration's base SHA>", "Spec issue: #<spec issue>",
               "Iteration: <NN>", "Report path: <report path>", "orch.sh: <the path ORCH holds>",
               "Known items: <the iteration-NN-known.md step 3 of The iteration built>",
               "Standards: <the line review standards printed>")


def scan_review_loop_prompt(root: str) -> List[str]:
    """One line when orch-review's ## The reviewers prompt block is not those
    seven lines."""
    def judge(path: str, lines: List[str]) -> List[str]:
        if holds_prompt(lines, "## The reviewers", LOOP_PROMPT):
            return []
        return ["%s: ## The reviewers prompt is not the seven variables" % path]

    return judge_files(root, (REVIEW,), "its ## The reviewers prompt block", judge)


REVIEW_PASS_COMMAND = "commands/review-pass.md"


# A standalone review pass shows the Standards reviewer's smell-baseline and
# Zen of Python findings unless the human passes --no-smells (#4524, reversing
# #419's default). Under ADR-0027 and ADR-0077 each is a token, as review-pass
# begin is: the skill's ## Standalone review pass section names --no-smells,
# its step 5's hidden (--no-smells). report line and its step 2's zen of python
# hiding rule, and the command's argument-hint offers the flag. The shared
# ## Review pass section quick implementation runs hides nothing, so it never
# stands in.
STANDALONE_SMELL_TOKENS = ("--no-smells", "hidden (--no-smells).", "zen of python")


def scan_standalone_smells(root: str) -> List[str]:
    """One line per token the standalone section drops, and one when the
    argument-hint drops the flag."""
    def judge(path: str, lines: List[str]) -> List[str]:
        hints = [line for line in lines if line.startswith("argument-hint:")]
        if any("--no-smells" in line for line in hints):
            return []
        return ["%s: argument-hint does not name --no-smells" % path]

    found = [line for token in STANDALONE_SMELL_TOKENS
             for line in scan_names_token(root, (STANDALONE,), token)]
    return found + judge_files(root, (REVIEW_PASS_COMMAND,), "its argument-hint", judge)


# The agents that write tests carry one rule for test cost: a paragraph led by
# **Cheapest sufficient test.** in each Test-driven development section. Under
# ADR-0027 the two copies must match, and no wording is pinned.
TDD_AGENTS = ("agents/orch-implementer.md", "agents/orch-fixer.md")
TDD = "## Test-driven development"
CHEAPEST = "**Cheapest sufficient test.**"


def cheapest_paragraph(lines: List[str]) -> str:
    """The paragraph of the Test-driven development section of <lines> that a
    line beginning **Cheapest sufficient test.** leads, up to the next blank
    line, flattened to one line; "" when absent."""
    paragraph: List[str] = []
    for line in md_section(lines, TDD) or []:
        if line.startswith(CHEAPEST):
            paragraph.append(line)
        elif paragraph and not trim(line):
            break
        elif paragraph:
            paragraph.append(line)
    return flat_lines(paragraph)


def scan_cheapest_test(root: str) -> List[str]:
    """One line per Test-driven development section with no such
    paragraph, and one when the copies differ. An agent missing or unreadable
    gives its own line and is compared with nothing; the other's paragraph is
    still checked for being there."""
    agents = [(path, read_file(root, path)) for path in TDD_AGENTS]
    paragraphs = [(path, cheapest_paragraph(lines)) for path, lines in agents
                  if not isinstance(lines, NotRead)]
    # With no paragraph in any agent, judge compares nothing, so the empty pair
    # is never read.
    first_path, first_paragraph = next((pair for pair in paragraphs if pair[1]), ("", ""))

    def judge(path: str, lines: List[str]) -> List[str]:
        paragraph = cheapest_paragraph(lines)
        if not paragraph:
            return ["%s: %s has no paragraph led by %s" % (path, TDD, CHEAPEST)]
        if paragraph == first_paragraph:
            return []
        return ["%s: the %s paragraph differs from %s's" % (path, CHEAPEST, first_path)]

    return judge_files(root, TDD_AGENTS, "its %s paragraph" % CHEAPEST, judge)


# The Standards reviewer carries four test-cost smells in a section of its own,
# kept apart from the pinned smell baseline (ADR-0018), so a standalone review
# pass never counts them as baseline smells.
STANDARDS = "agents/orch-reviewer-standards.md"
TEST_COST_SMELLS = ("Duplicated coverage", "Expensive seam", "Per-test setup", "Waiting")


def scan_test_cost_smells(root: str) -> List[str]:
    """One line per test-cost smell missing from the Standards reviewer's
    ## Test-cost smells section, or named in bold inside its ## Smell
    baseline, and one when the section is missing - a missing section then
    leaving every smell unnamed."""
    def judge(path: str, lines: List[str]) -> List[str]:
        base = flat_lines(md_section(lines, "## Smell baseline"))
        section = md_section(lines, "## Test-cost smells")
        found = [] if section is not None else ["%s: no ## Test-cost smells section" % path]
        body = flat_lines(section)
        for smell in TEST_COST_SMELLS:
            bold = "**%s**" % smell
            if bold not in body:
                found.append("%s: ## Test-cost smells does not name %s" % (path, bold))
            if bold in base:
                found.append("%s: %s is inside the ## Smell baseline" % (path, bold))
        return found

    return judge_files(root, (STANDARDS,),
                       "its ## Test-cost smells and ## Smell baseline sections", judge)


# A case the spec's Testing Decisions name outranks a test-cost finding
# (ADR-0070). The rule has three homes, and each must keep naming Testing
# Decisions: the Standards reviewer's Test-cost smells, review-loop triage's
# Authority, and the review pass skill's Review pass.
SPEC_NAMED_HOMES = (Site(STANDARDS, "## Test-cost smells"),
                    Site("skills/orch-review/triage.md",
                         "## Authority: what the loop refuses to act on"),
                    Site(PASS, "## Review pass"))


def scan_spec_named_tests(root: str) -> List[str]:
    """One line per home of the spec-named tests rule whose section is
    missing or no longer names Testing Decisions."""
    return scan_names_token(root, SPEC_NAMED_HOMES, "Testing Decisions")


# The review pass lives in its own skill, orch-review-pass, so a pass loads none
# of orch-review's loop text. That holds only while the pass's skill refers into
# no loop section, every caller invokes orch-review-pass, and orch-review keeps
# no copy of the pass. The loop-only names, the spec's closed list: orch-review's
# loop sections, plus Met again, the loop's triage outcome. A pass's skill names
# one when a bold span is the name, or begins with the name and a colon.
REVIEW_LOOP_ONLY = ("Before the first iteration", "The iteration", "The reviewers", "The fixer",
                    "The closer", "Starting an agent", "Severity", "Authority", "CI",
                    "Termination", "Met again")
_BOLD = re.compile(r"\*\*([^*]+)\*\*")
_ORCH_REVIEW = re.compile("(^|[^a-z0-9-])orch-review([^a-z0-9-]|$)")


def names_orch_review(text: str) -> bool:
    """<text>, flattened to one line, names the orch-review skill as a whole
    token - orch-review or orchestrator:orch-review, never orch-review-pass
    or orch-reviewer-spec."""
    return _ORCH_REVIEW.search(text) is not None


def scan_review_pass_self_contained(root: str) -> List[str]:
    """One line per reference from orch-review-pass into orch-review, and per
    missing reviewer-start or description token."""
    def judge(path: str, lines: List[str]) -> List[str]:
        text = flat_lines(lines)
        bold = _BOLD.findall(text)
        found = ["%s: names orch-review's loop-only **%s**" % (path, name)
                 for name in REVIEW_LOOP_ONLY
                 if any(span == name or span.startswith(name + ":") for span in bold)]
        if names_orch_review(text):
            found.append("%s: names the orch-review skill" % path)
        if not names_with_bold(text, "`docs/host-capabilities.md`", "Start a fresh subagent"):
            found.append("%s: does not name docs/host-capabilities.md's **Start a fresh subagent**"
                         % path)
        if "subagent_type" not in text:
            found.append("%s: does not name subagent_type" % path)
        description = skill_description_of(lines)
        for token in ("/orchestrator:review-pass", "orch-quick-implement"):
            if token not in description:
                found.append("%s: description does not name %s" % (path, token))
        return found

    return judge_files(root, (PASS,), "its orch-review references, reviewer start and description",
                       judge)


def follows_standalone_pass(text: str, prefix: str) -> List[str]:
    """One line, after <prefix> and a space, when <text> does not name
    orch-review-pass's **Standalone review pass**, and one when it names the
    orch-review skill."""
    found: List[str] = []
    if not names_with_bold(text, "orch-review-pass", "Standalone review pass"):
        found.append("%s does not name orch-review-pass's **Standalone review pass**" % prefix)
    if names_orch_review(text):
        found.append("%s names the orch-review skill" % prefix)
    return found


SYNC = "skills/orch-sync/SKILL.md"


def scan_review_pass_callers(root: str) -> List[str]:
    """One line per caller of the pass that does not name orch-review-pass and
    the section it follows, or names orch-review. Quick implementation's step
    6 is named by scan_review_pass."""
    def judge_command(path: str, lines: List[str]) -> List[str]:
        return follows_standalone_pass(flat_lines(lines), path + ":")

    def judge_quick(path: str, lines: List[str]) -> List[str]:
        if names_orch_review(flat_lines(md_section(lines, "## 6. Review"))):
            return ["%s: step 6 names the orch-review skill" % path]
        return []

    def judge_sync(path: str, lines: List[str]) -> List[str]:
        offer = flat_lines(md_section(lines, "## 3. Offer a review pass"))
        return follows_standalone_pass(offer, path + ": step 3")

    return (judge_files(root, (REVIEW_PASS_COMMAND,), "its **Standalone review pass** reference",
                        judge_command)
            + judge_files(root, (QUICK,), "its ## 6. Review section's orch-review reference",
                          judge_quick)
            + judge_files(root, (SYNC,), "its ## 3. Offer a review pass section", judge_sync))


def scan_review_loop_sheds_pass(root: str) -> List[str]:
    """One line per copy of the pass left in orch-review, or per missing
    pointer to orch-review-pass."""
    def judge(path: str, lines: List[str]) -> List[str]:
        text = flat_lines(lines)
        found: List[str] = []
        for heading in ("Review pass", "Standalone review pass"):
            if md_section(lines, "## " + heading) is not None:
                found.append("%s: holds a ## %s section" % (path, heading))
            if "**%s**" % heading in text:
                found.append("%s: names **%s**" % (path, heading))
        description = skill_description_of(lines)
        if "orch-review-pass" not in description:
            found.append("%s: description does not name orch-review-pass" % path)
        if "/orchestrator:review-pass" in description:
            found.append("%s: description names /orchestrator:review-pass" % path)
        if "orch-review-pass" not in "\n".join(skill_body_of(lines)):
            found.append("%s: body does not name orch-review-pass" % path)
        return found

    return judge_files(root, (REVIEW,), "its review pass copies and orch-review-pass pointers",
                       judge)
