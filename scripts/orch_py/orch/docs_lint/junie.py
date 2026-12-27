"""The docs linter's Junie rules, over the snippet docs/junie/AGENTS.md: it names
every agent (#264), its finding-the-plugin section carries the orch.sh lookup
and points at docs/host-capabilities.md (#416), it is marked once and lists
orch.planning_allowlist's lists (ADR-0025), and its custom-agents section names
the agents the review pass, the interview and the spec review's runners depend
on."""
from __future__ import annotations

import os
import re
from typing import List, Optional

from orch import planning_allowlist
from orch.docs_lint import orch_sh
from orch.docs_lint.markdown import agent_files, flat_lines, judge_files, md_section

SNIPPET = "docs/junie/AGENTS.md"


# JUNIE-5493's workaround: the snippet names every agent so Junie's capability
# filter keeps it visible. Delete this rule along with the snippet once
# JUNIE-5493 is fixed.
def scan_junie_snippet_drift(root: str) -> List[str]:
    """Each agents/*.md whose name the snippet does not hold as a word. It
    checks names only, not which skill lists which agent: that per-skill
    mapping is hand-kept, an accepted drift for a temporary workaround."""
    def judge(snippet: str, lines: List[str]) -> List[str]:
        text = "\n".join(lines)
        found: List[str] = []
        for path in agent_files(root):
            name = os.path.basename(path)[:-len(".md")]
            if not re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", text):
                found.append("agents/%s.md: not named in %s" % (name, snippet))
        return found

    return judge_files(root, (SNIPPET,), "its agent names", judge)


def snippet_section(lines: List[str], heading: str) -> Optional[str]:
    """The <heading> section of the snippet's <lines> on one line, as
    flat_text flattens its lines; None when they have no such section."""
    section = md_section(lines, heading)
    if section is None:
        return None
    return flat_lines(section)


# Junie's agent shell has no plugin-root variable, and its capability filter
# can hide an orch-* skill or agent. The snippet's permanent "finding the
# plugin" section carries the orch.sh lookup the skills state, so a session
# resolves it once, and points at docs/host-capabilities.md for the fallback
# when a piece is hidden. Unlike the JUNIE-5493 section, it stays.
FIND_HEADING = "## orchestrator plugin: finding the plugin"

# The orch.sh lookup the section states, flat: the skills' Junie step, which
# here starts directly with the Junie ls, and its two "If it prints" steps.
JUNIE_LOOKUP = " ".join(("If `CLAUDE_PLUGIN_ROOT` is unset, run `%s` (the Junie CLI install)."
                         % orch_sh.JUNIE_LS, orch_sh.ORCH_JUNIE_ONE, orch_sh.ORCH_JUNIE_MANY))


def scan_junie_snippet_lookup(root: str) -> List[str]:
    """One line per thing the snippet's finding-the-plugin section lacks, or
    the section itself when it is missing."""
    def judge(path: str, lines: List[str]) -> List[str]:
        flat = snippet_section(lines, FIND_HEADING)
        if flat is None:
            return ["%s: no '%s' section" % (path, FIND_HEADING)]
        found: List[str] = []
        if JUNIE_LOOKUP not in flat:
            found.append(path + ": finding the plugin without the orch.sh lookup, in order")
        if "docs/host-capabilities.md" not in flat:
            found.append(path + ": finding the plugin never points at docs/host-capabilities.md")
        return found

    return judge_files(root, (SNIPPET,), "its '%s' section" % FIND_HEADING, judge)


def scan_junie_planning(root: str) -> List[str]:
    """Each way the snippet is off the planning rule: it is pasted between one
    begin and one end marker, and its planning section restates the records
    and the allowlist, whose one definition is orch.planning_allowlist, the
    lists the hooks print, read through the module when the rule runs."""
    def judge(path: str, lines: List[str]) -> List[str]:
        found: List[str] = []
        for marker in ("begin", "end"):
            count = lines.count("<!-- orchestrator:%s -->" % marker)
            if count != 1:
                found.append("%s: has %d %s markers, not 1" % (path, count, marker))
        body = flat_lines(lines)
        for listed, text in (("records", planning_allowlist.planning_records_text()),
                             ("allowlist", planning_allowlist.planning_allowlist_text())):
            if "(%s)" % text not in body:
                found.append("%s: does not list the planning %s as orch.planning_allowlist does:"
                             " (%s)" % (path, listed, text))
        return found

    return judge_files(root, (SNIPPET,), "its markers and planning lists", judge)


AGENTS_HEADING = "## orchestrator plugin: custom agents"


def agents_sentence(lines: List[str], opening: str) -> str:
    """Each sentence of the custom-agents section of the snippet's <lines>
    that starts at <opening>, up to its first full stop, read across wrapped
    lines, one per line; empty when there is none."""
    flat = snippet_section(lines, AGENTS_HEADING) or ""
    return "\n".join(match.group(0) for match in
                     re.finditer("(?:^| )" + re.escape(opening) + "[^.]*", flat))


def scan_junie_review_pass(root: str) -> List[str]:
    """One line when the custom-agents section has no orch-review-pass
    dependency sentence naming both reviewers."""
    def judge(path: str, lines: List[str]) -> List[str]:
        sentence = agents_sentence(lines, "The orch-review-pass skill depends on")
        if "orch-reviewer-spec" in sentence and "orch-reviewer-standards" in sentence:
            return []
        return [path + ": no orch-review-pass dependency sentence naming both reviewers"]

    return judge_files(root, (SNIPPET,), "its orch-review-pass dependency sentence", judge)


def scan_junie_interview_agents(root: str) -> List[str]:
    """One line when the orch-interview dependency sentence is missing, else
    one per agent the orch-flow dependency sentence names after its first
    "depends on" that it lacks, in byte order."""
    def judge(path: str, lines: List[str]) -> List[str]:
        flow = agents_sentence(lines, "The orch-flow skill depends on")
        interview = agents_sentence(lines, "The orch-interview skill depends on")
        if not interview:
            return [path + ": no orch-interview dependency sentence"]
        named = flow.partition("depends on")[2] if "depends on" in flow else flow
        return ["%s: orch-interview dependency sentence does not name %s" % (path, agent)
                for agent in sorted(set(re.findall("orch-[a-z-]+", named)))
                if agent not in interview]

    return judge_files(root, (SNIPPET,), "its orch-interview dependency sentence", judge)


SPEC_REVIEW_RUNNERS = ("orch-quick-implement", "orch-lens-fidelity", "orch-lens-consistency",
                       "orch-lens-testability", "orch-lens-implementability")


def scan_junie_spec_review_runners(root: str) -> List[str]:
    """One line per name the "The orch-flow skill runs the orch-spec-review
    skill" sentence lacks - orch-quick-implement and the four lens agents -
    or the sentence itself when it is missing."""
    def judge(path: str, lines: List[str]) -> List[str]:
        sentence = agents_sentence(lines, "The orch-flow skill runs the orch-spec-review skill")
        if not sentence:
            return [path + ": no sentence saying the orch-flow skill runs the orch-spec-review"
                    " skill"]
        return ["%s: the orch-spec-review runners sentence does not name %s" % (path, name)
                for name in SPEC_REVIEW_RUNNERS if name not in sentence]

    return judge_files(root, (SNIPPET,), "its orch-spec-review runners sentence", judge)
