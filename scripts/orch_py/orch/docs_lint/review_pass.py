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
from typing import List

from orch.common import file_lines, trim
from orch.docs_lint.markdown import (file_text, flat_lines, flat_text, md_section,
                                     md_section_first_block, skill_body, skill_description)
from orch.docs_lint.skills import QUICK, quick_step_refers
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
    return (scan_names_token(root, (Site(PASS, "## Review pass"),), "review-pass begin")
            + quick_step_refers(root, "## 6. Review", "orch-review-pass", "Review pass",
                                "section"))


def first_block(root: str, name: str, heading: str) -> str:
    """The first fenced block of <name>'s <heading> section, its lines joined
    by newlines and its trailing newlines dropped."""
    return "\n".join(md_section_first_block(file_lines(root + "/" + name), heading)).rstrip("\n")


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
    found = (scan_names_token(root, (STANDALONE,), "pr comments")
             + scan_names_token(root, (STANDALONE,), "**Previously declined**"))
    if first_block(root, PASS, "## Review pass") != "\n".join(PASS_PROMPT):
        found.append("%s: ## Review pass step 3's reviewer prompt is not the seven variables"
                     % PASS)
    return found


# The review loop's reviewers get the same seven variables, with the loop's own
# placeholders.
LOOP_PROMPT = ("Base SHA: <this iteration's base SHA>", "Spec issue: #<spec issue>",
               "Iteration: <NN>", "Report path: <report path>", "orch.sh: <the path ORCH holds>",
               "Known items: <the iteration-NN-known.md step 3 of The iteration built>",
               "Standards: <the line review standards printed>")


def scan_review_loop_prompt(root: str) -> List[str]:
    """One line when orch-review's ## The reviewers prompt block is not those
    seven lines."""
    if first_block(root, REVIEW, "## The reviewers") == "\n".join(LOOP_PROMPT):
        return []
    return ["%s: ## The reviewers prompt is not the seven variables" % REVIEW]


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
    found = [line for token in STANDALONE_SMELL_TOKENS
             for line in scan_names_token(root, (STANDALONE,), token)]
    hints = [line for line in file_lines(root + "/" + REVIEW_PASS_COMMAND)
             if line.startswith("argument-hint:")]
    if not any("--no-smells" in line for line in hints):
        found.append("%s: argument-hint does not name --no-smells" % REVIEW_PASS_COMMAND)
    return found


# The agents that write tests carry one rule for test cost: a paragraph led by
# **Cheapest sufficient test.** in each Test-driven development section. Under
# ADR-0027 the two copies must match, and no wording is pinned.
TDD_AGENTS = ("agents/orch-implementer.md", "agents/orch-fixer.md")
TDD = "## Test-driven development"
CHEAPEST = "**Cheapest sufficient test.**"


def cheapest_paragraph(path: str) -> str:
    """The paragraph of the file's Test-driven development section that a
    line beginning **Cheapest sufficient test.** leads, up to the next blank
    line, flattened to one line; "" when absent."""
    paragraph: List[str] = []
    for line in md_section(file_lines(path), TDD) or []:
        if line.startswith(CHEAPEST):
            paragraph.append(line)
        elif paragraph and not trim(line):
            break
        elif paragraph:
            paragraph.append(line)
    return flat_lines(paragraph)


def scan_cheapest_test(root: str) -> List[str]:
    """One line per Test-driven development section with no such
    paragraph, and one when the copies differ."""
    found: List[str] = []
    first = None
    for name in TDD_AGENTS:
        paragraph = cheapest_paragraph(root + "/" + name)
        if not paragraph:
            found.append("%s: %s has no paragraph led by %s" % (name, TDD, CHEAPEST))
        elif first is None:
            first = (name, paragraph)
        elif paragraph != first[1]:
            found.append("%s: the %s paragraph differs from %s's" % (name, CHEAPEST, first[0]))
    return found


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
    lines = file_lines(root + "/" + STANDARDS)
    base = flat_lines(md_section(lines, "## Smell baseline"))
    section = md_section(lines, "## Test-cost smells")
    found = [] if section is not None else ["%s: no ## Test-cost smells section" % STANDARDS]
    body = flat_lines(section)
    for smell in TEST_COST_SMELLS:
        bold = "**%s**" % smell
        if bold not in body:
            found.append("%s: ## Test-cost smells does not name %s" % (STANDARDS, bold))
        if bold in base:
            found.append("%s: %s is inside the ## Smell baseline" % (STANDARDS, bold))
    return found


# A case the spec's Testing Decisions name outranks a test-cost finding
# (ADR-0070). The rule has three homes, and each must keep naming Testing
# Decisions: the Standards reviewer's Test-cost smells, review-loop triage's
# Authority, and the review pass skill's Review pass.
SPEC_NAMED_HOMES = (Site(STANDARDS, "## Test-cost smells"),
                    Site("skills/orch-review/triage.md",
                         "## Authority: what the loop refuses to act on"),
                    Site(PASS, "## Review pass"))


def scan_spec_named_tests(root: str) -> List[str]:
    """One line per home of the spec-named tests rule that is missing or
    no longer names Testing Decisions."""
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
    """A line of <text> names the orch-review skill as a whole token -
    orch-review or orchestrator:orch-review, never orch-review-pass or
    orch-reviewer-spec."""
    return any(_ORCH_REVIEW.search(line) for line in text.split("\n"))


def scan_review_pass_self_contained(root: str) -> List[str]:
    """One line per reference from orch-review-pass into orch-review, and per
    missing reviewer-start or description token."""
    path = root + "/" + PASS
    raw = file_text(path)
    text = flat_text(raw)
    bold = _BOLD.findall(text)
    found = ["%s: names orch-review's loop-only **%s**" % (PASS, name)
             for name in REVIEW_LOOP_ONLY
             if any(span == name or span.startswith(name + ":") for span in bold)]
    if names_orch_review(raw):
        found.append("%s: names the orch-review skill" % PASS)
    if not names_with_bold(text, "`docs/host-capabilities.md`", "Start a fresh subagent"):
        found.append("%s: does not name docs/host-capabilities.md's **Start a fresh subagent**"
                     % PASS)
    if "subagent_type" not in text:
        found.append("%s: does not name subagent_type" % PASS)
    description = skill_description(path)
    for token in ("/orchestrator:review-pass", "orch-quick-implement"):
        if token not in description:
            found.append("%s: description does not name %s" % (PASS, token))
    return found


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
    found = follows_standalone_pass(flat_text(file_text(root + "/" + REVIEW_PASS_COMMAND)),
                                    REVIEW_PASS_COMMAND + ":")
    if names_orch_review(flat_lines(md_section(file_lines(root + "/" + QUICK), "## 6. Review"))):
        found.append("%s: step 6 names the orch-review skill" % QUICK)
    offer = flat_lines(md_section(file_lines(root + "/" + SYNC), "## 3. Offer a review pass"))
    return found + follows_standalone_pass(offer, SYNC + ": step 3")


def scan_review_loop_sheds_pass(root: str) -> List[str]:
    """One line per copy of the pass left in orch-review, or per missing
    pointer to orch-review-pass."""
    path = root + "/" + REVIEW
    lines = file_lines(path)
    text = flat_text(file_text(path))
    found: List[str] = []
    for heading in ("Review pass", "Standalone review pass"):
        if md_section(lines, "## " + heading) is not None:
            found.append("%s: holds a ## %s section" % (REVIEW, heading))
        if "**%s**" % heading in text:
            found.append("%s: names **%s**" % (REVIEW, heading))
    description = skill_description(path)
    if "orch-review-pass" not in description:
        found.append("%s: description does not name orch-review-pass" % REVIEW)
    if "/orchestrator:review-pass" in description:
        found.append("%s: description names /orchestrator:review-pass" % REVIEW)
    if "orch-review-pass" not in "\n".join(skill_body(path)):
        found.append("%s: body does not name orch-review-pass" % REVIEW)
    return found
