"""The docs linter's names-a-phrase rule: each listed file, or section of one,
names its phrase, read flattened so a phrase wrapped across lines still
counts. One rule behind many checks, each with its own site list: the Agent
settings sync step, the six Bash-running agents' Stdin sections (#2003), the
long-command and re-callable sites (#1986, ADR-0065), CI looked at without
waiting (#3179), the autopilot docs (#1497, #1502), the PR-writing standard's
sites (#1389), the turn-final reply's sites and glossary term (#1562), the
interview's issue labels, the step f sites' branch verification (#3545), the
Zen of Python doc's readers (#4524) and the local flaky rule (#4434).
A site is "<file>" or "<file>|<heading>", the file under the plugin root."""
from __future__ import annotations

from typing import List, Sequence

from orch.common import file_lines
from orch.docs_lint.markdown import file_text, flat_lines, flat_text, md_section

STDIN_AGENTS = tuple("agents/orch-%s.md|## Stdin" % name for name in (
    "implementer", "fixer", "resolver", "closer", "reviewer-spec", "reviewer-standards"))

LONG_SITES = ("agents/orch-implementer.md", "agents/orch-fixer.md", "agents/orch-resolver.md",
              "skills/orch-review-pass/SKILL.md", "docs/driver-loop.md",
              "skills/orch-review/termination.md", "skills/orch-audit-tests/SKILL.md",
              "skills/orch-spec-review/SKILL.md", "skills/orch-quick-implement/SKILL.md")
# Each site that runs a re-callable command names the term (ADR-0065), by
# structure only: the long-command sites but the test audit's, whose timing
# run is not re-callable.
RECALL_SITES = tuple(site for site in LONG_SITES if site != "skills/orch-audit-tests/SKILL.md")

RUNNING_AUTOPILOT = ("orch.sh autopilot watch", "orchestrator.autopilot.permission-mode")
AUTOPILOT_SECTION = ("orchestrator.autopilot.permission-mode", "orch.sh autopilot tick",
                     "needs-human", "all: recommended", "orch.sh doctor")
# The container and host-alternative subsections sit inside ### Setup (#1502).
AUTOPILOT_SETUP = ("docker/compose.yaml", "docker/.env.example", "systemd")

# Every PR body and PR comment the plugin writes follows docs/pr-writing.md:
# the three body sites, the three comment sites, and the fixer's PR-body check.
PR_WRITING_SITES = ("skills/orch-flow/phase-implement.md",
                    "skills/orch-quick-implement/SKILL.md|## 7. Open the PR",
                    "skills/orch-release/SKILL.md", "agents/orch-closer.md|## The PR comment",
                    "skills/orch-review-pass/SKILL.md", "skills/orch-sync/SKILL.md",
                    "agents/orch-fixer.md|## Checking the PR body")

# The procedure for a long-block question and the unattended-printout guard
# live once in docs/turn-final-reply.md: each site that asks such a question
# or prints such a block names it.
TURN_FINAL_SITES = (
    "skills/orch-finding-triage/SKILL.md|## 3. Propose one batch per source PR",
    "skills/orch-finding-triage/SKILL.md|### B3. Propose one batch",
    "skills/orch-to-tickets/SKILL.md|### 4. Quiz the user",
    "skills/orch-to-tickets/SKILL.md|## Unattended breakdown",
    "skills/orch-audit-tests/SKILL.md|## 7. Hand off",
    "skills/orch-spec-review/SKILL.md|## Disposition",
    "skills/orch-spec-review/applying.md|## Batch view and interactive answers",
    "skills/orch-spec-review/tickets-follow-the-spec.md|## The ticket question",
    "docs/host-capabilities.md|### Guard the batch question",
    "skills/orch-spec-review/unattended-spec-review.md",
    "skills/orch-to-spec/SKILL.md|## Unattended rewrite",
    "skills/orch-flow/phase-spec.md")

# The sites that state the step f rule name the branch verification (#3545).
BRANCH_SITES = ("docs/driver-loop.md", "skills/orch-handoff/SKILL.md", "agents/orch-fixer.md",
                "skills/orch-review/SKILL.md", "skills/orch-quick-implement/SKILL.md")

# The plugin agents that read the Zen of Python doc, and the code audit skill
# that passes its path to each auditor, name it (#4524); the Standards
# reviewer also names the Source prefix its Zen findings carry.
ZEN_DOC = "docs/zen-of-python.md"
ZEN_SITES = ("agents/orch-reviewer-standards.md", "agents/orch-implementer.md",
             "agents/orch-fixer.md", "agents/orch-code-auditor.md",
             "skills/orch-audit-code/SKILL.md")
ZEN_PREFIX = "zen of python | possible"

# The agents that state the local flaky rule rerun the failing test, by the
# narrowest command the repo's instructions give for running it - never a
# section or a framework's command - as does the fixer's CI-found rerun (#4434).
# The fixer names the narrowest command twice, so each of its sites is its own
# section: one cannot stand in for the other.
FLAKY_AGENTS = ("agents/orch-implementer.md", "agents/orch-fixer.md",
                "agents/orch-resolver.md")
FLAKY_RULE = "flaky only after the failing test was rerun"
NARROWEST_SITES = ("agents/orch-implementer.md", "agents/orch-fixer.md|## Steps",
                   "agents/orch-resolver.md", "agents/orch-fixer.md|## A CI-found failure")
NARROWEST = "the narrowest command the repo's instructions give for running it"


def scan_names_phrase(root: str, sites: Sequence[str], phrase: str) -> List[str]:
    """For each of <sites>, "<file>" or "<file>|<heading>": one line when the
    section is missing, or when the file, or that section of it, never names
    <phrase>."""
    found: List[str] = []
    for site in sites:
        name, _, heading = site.partition("|")
        if not name:
            continue
        path = root + "/" + name
        if not heading:
            if phrase not in flat_text(file_text(path)):
                found.append("%s: does not name %s" % (name, phrase))
            continue
        section = md_section(file_lines(path), heading)
        if section is None:
            found.append("%s: no %s section" % (name, heading))
        elif phrase not in flat_lines(section):
            found.append("%s: %s does not name %s" % (name, heading, phrase))
    return found
