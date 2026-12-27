"""The docs linter's names-a-token rule: each listed file, or section of one,
names its token (ADR-0077), read flattened so a token wrapped across lines still
counts. One rule behind many checks, each with its own site list: the Agent
settings sync step, the six Bash-running agents' Stdin sections (#2003), the
long-command and re-callable sites (#1986, ADR-0065), CI looked at without
waiting (#3179), the autopilot docs (#1497, #1502), the PR-writing standard's
sites (#1389), the turn-final reply's sites and glossary term (#1562), the
interview's issue labels, the step f sites' branch verification (#3545) and
the Zen of Python doc's readers (#4524).
A site is a Site: a file under the plugin root, and the heading of the one
section of it to read, or none to read the whole file."""
from __future__ import annotations

from typing import List, NamedTuple, Optional, Sequence

from orch.docs_lint.markdown import flat_lines, judge_files, md_section


class Site(NamedTuple):
    """Where a token is named: <file>, under the plugin root, and with a
    <heading> only that heading's section of it."""

    file: str
    heading: Optional[str] = None


STDIN_AGENTS = tuple(Site("agents/orch-%s.md" % name, "## Stdin") for name in (
    "implementer", "fixer", "resolver", "closer", "reviewer-spec", "reviewer-standards"))

LONG_SITES = (Site("agents/orch-implementer.md"), Site("agents/orch-fixer.md"),
              Site("agents/orch-resolver.md"), Site("skills/orch-review-pass/SKILL.md"),
              Site("docs/driver-loop.md"), Site("skills/orch-review/termination.md"),
              Site("skills/orch-audit-tests/SKILL.md"), Site("skills/orch-spec-review/SKILL.md"),
              Site("skills/orch-quick-implement/SKILL.md"))
# Each site that runs a re-callable command names the term (ADR-0065), by
# structure only (ADR-0077): the long-command sites but the test audit's, whose
# timing run is not re-callable.
RECALL_SITES = tuple(site for site in LONG_SITES
                     if site.file != "skills/orch-audit-tests/SKILL.md")

RUNNING_AUTOPILOT = ("orch.sh autopilot watch", "orchestrator.autopilot.permission-mode")
AUTOPILOT_SECTION = ("orchestrator.autopilot.permission-mode", "orch.sh autopilot tick",
                     "needs-human", "all: recommended", "orch.sh doctor")
# The container subsection, whose two files these are, sits inside ### Setup
# (#1502).
AUTOPILOT_SETUP = ("docker/compose.yaml", "docker/.env.example")

# Every PR body and PR comment the plugin writes follows docs/pr-writing.md:
# the three body sites, the three comment sites, and the fixer's PR-body check.
PR_WRITING_SITES = (Site("skills/orch-flow/phase-implement.md"),
                    Site("skills/orch-quick-implement/SKILL.md", "## 7. Open the PR"),
                    Site("skills/orch-release/SKILL.md"),
                    Site("agents/orch-closer.md", "## The PR comment"),
                    Site("skills/orch-review-pass/SKILL.md"), Site("skills/orch-sync/SKILL.md"),
                    Site("agents/orch-fixer.md", "## Checking the PR body"))

# The procedure for a long-block question and the unattended-printout guard
# live once in docs/turn-final-reply.md: each site that asks such a question
# or prints such a block names it.
TURN_FINAL_SITES = (
    Site("skills/orch-finding-triage/SKILL.md", "## 3. Propose one batch per source PR"),
    Site("skills/orch-finding-triage/SKILL.md", "### B3. Propose one batch"),
    Site("skills/orch-to-tickets/SKILL.md", "### 4. Quiz the user"),
    Site("skills/orch-to-tickets/SKILL.md", "## Unattended breakdown"),
    Site("skills/orch-audit-tests/SKILL.md", "## 7. Hand off"),
    Site("skills/orch-spec-review/SKILL.md", "## Disposition"),
    Site("skills/orch-spec-review/applying.md", "## Batch view and interactive answers"),
    Site("skills/orch-spec-review/tickets-follow-the-spec.md", "## The ticket question"),
    Site("docs/host-capabilities.md", "### Guard the batch question"),
    Site("skills/orch-spec-review/unattended-spec-review.md"),
    Site("skills/orch-to-spec/SKILL.md", "## Unattended rewrite"),
    Site("skills/orch-flow/phase-spec.md"))

# The sites that state the step f rule name the branch verification (#3545).
BRANCH_SITES = (Site("docs/driver-loop.md"), Site("skills/orch-handoff/SKILL.md"),
                Site("agents/orch-fixer.md"), Site("skills/orch-review/SKILL.md"),
                Site("skills/orch-quick-implement/SKILL.md"))

# The plugin agents that read the Zen of Python doc, and the code audit skill
# that passes its path to each auditor, name it (#4524); the Standards
# reviewer also names the Source prefix its Zen findings carry.
ZEN_DOC = "docs/zen-of-python.md"
ZEN_SITES = (Site("agents/orch-reviewer-standards.md"), Site("agents/orch-implementer.md"),
             Site("agents/orch-fixer.md"), Site("agents/orch-code-auditor.md"),
             Site("skills/orch-audit-code/SKILL.md"))
ZEN_PREFIX = "zen of python | possible"


def _site_findings(root: str, site: Site, token: str) -> List[str]:
    """scan_names_token's lines for the one <site>."""
    def judge(path: str, lines: List[str]) -> List[str]:
        if not site.heading:
            named = token in flat_lines(lines)
            return [] if named else ["%s: does not name %s" % (path, token)]
        section = md_section(lines, site.heading)
        if section is None:
            return ["%s: no %s section" % (path, site.heading)]
        named = token in flat_lines(section)
        return [] if named else ["%s: %s does not name %s" % (path, site.heading, token)]

    what = "its %s section" % site.heading if site.heading else "whether it names " + token
    return judge_files(root, (site.file,), what, judge)


def scan_names_token(root: str, sites: Sequence[Site], token: str) -> List[str]:
    """For each of <sites>: one line when its section is missing, or when its
    file, or that section of it, never names <token>."""
    return [line for site in sites for line in _site_findings(root, site, token)]
