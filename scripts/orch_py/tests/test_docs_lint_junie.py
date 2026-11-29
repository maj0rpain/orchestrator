"""The docs linter's Junie rules, orch.docs_lint.junie, in process on tmp_path
roots: docs/junie/AGENTS.md names every agent (#264), finds the plugin (#416),
is marked once and lists orch.planning_allowlist's lists (ADR-0025), and its
custom-agents section names the agents the review pass, the interview and the
spec review's runners depend on. Every fixture self-test the bash rules held
carries over; each test asserts only what a rule returns, or what a run of
their registry checks prints and exits with."""
from __future__ import annotations

import pytest

from conftest import answered, lint_section, write
from orch import docs_lint, planning_allowlist
from orch.docs_lint import junie
from orch.docs_lint.junie import (scan_junie_interview_agents, scan_junie_planning,
                                  scan_junie_review_pass, scan_junie_snippet_drift,
                                  scan_junie_snippet_lookup, scan_junie_spec_review_runners)

SNIPPET = "docs/junie/AGENTS.md"
FIND = "## orchestrator plugin: finding the plugin"
JUNIE_LS = ("If `CLAUDE_PLUGIN_ROOT` is unset, run"
            " `ls \"$HOME\"/.junie/extensions/*/orchestrator/scripts/orch.sh`"
            " (the Junie CLI install).")
ONE = "If it prints one path, `ORCH` is that path."
MANY = "If it prints more than one, stop and show the human the paths."
REFERENCE = "See docs/host-capabilities.md."
NO_LOOKUP = "docs/junie/AGENTS.md: finding the plugin without the orch.sh lookup, in order"
NO_REFERENCE = "docs/junie/AGENTS.md: finding the plugin never points at docs/host-capabilities.md"

AGENTS = "## orchestrator plugin: custom agents"
FLOW = "The orch-flow skill depends on the orch-a, orch-b, and orch-c custom agents."


def agents_section(root, *body):
    """The snippet under <root>: the custom-agents heading, a blank line and
    <body>."""
    write(root, SNIPPET, AGENTS, "", *body)


def find_section(root, *body):
    """The snippet under <root>: its markers around the finding-the-plugin
    heading and <body>."""
    write(root, SNIPPET, "<!-- orchestrator:begin -->", FIND, *body, "<!-- orchestrator:end -->")


# --- Junie snippet names every agent (#264) -----------------------------------

def test_the_drift_check_flags_an_agent_the_snippet_omits_and_accepts_one_it_names(tmp_path):
    write(tmp_path, "agents/orch-named.md", "---", "name: orch-named", "---")
    write(tmp_path, "agents/orch-extra.md", "---", "name: orch-extra", "---")
    write(tmp_path, SNIPPET, "Start `orch-named` by name.")

    assert scan_junie_snippet_drift(str(tmp_path)) == [
        "agents/orch-extra.md: not named in docs/junie/AGENTS.md"]


# --- Junie snippet finds the plugin (#416) ------------------------------------

def test_the_lookup_check_flags_a_snippet_with_no_finding_the_plugin_section(tmp_path):
    write(tmp_path, SNIPPET, "## orchestrator plugin: planning", JUNIE_LS, ONE, MANY, REFERENCE)

    assert scan_junie_snippet_lookup(str(tmp_path)) == [
        "docs/junie/AGENTS.md: no '## orchestrator plugin: finding the plugin' section"]


@pytest.mark.parametrize("body, finding", [
    ((JUNIE_LS, MANY, REFERENCE), NO_LOOKUP),
    ((JUNIE_LS, MANY, ONE, REFERENCE), NO_LOOKUP),
    ((JUNIE_LS, ONE, MANY), NO_REFERENCE),
    ((JUNIE_LS, ONE, MANY, "## other section", REFERENCE), NO_REFERENCE),
], ids=["a lookup missing its one-install step", "the lookup's steps out of order",
        "a section that never points at the reference", "a reference only outside the section"])
def test_the_lookup_check_flags(tmp_path, body, finding):
    find_section(tmp_path, *body)

    assert scan_junie_snippet_lookup(str(tmp_path)) == [finding]


def test_the_lookup_check_accepts_a_complete_section_wrapped_across_lines(tmp_path):
    find_section(tmp_path, JUNIE_LS, ONE, MANY, REFERENCE)
    assert scan_junie_snippet_lookup(str(tmp_path)) == []

    find_section(tmp_path, JUNIE_LS.replace(" run ", " run\n"), ONE, MANY, REFERENCE)
    assert scan_junie_snippet_lookup(str(tmp_path)) == []


# --- Junie planning snippet (ADR-0025) ----------------------------------------

def test_the_planning_check_flags_markers_off_one_and_records_drifting_from_the_package(
        tmp_path, monkeypatch):
    monkeypatch.setattr(planning_allowlist, "PLANNING_ALLOWLIST", ("docs/agents/", ".scratch/"))
    monkeypatch.setattr(planning_allowlist, "PLANNING_RECORDS", ("GLOSSARY.md", "docs/adr/"))
    write(tmp_path, SNIPPET, "<!-- orchestrator:begin -->", "Records (GLOSSARY.md) are recorded.",
          "Artifacts (docs/agents/,", ".scratch/) are fine.", "<!-- orchestrator:begin -->")

    assert scan_junie_planning(str(tmp_path)) == [
        "docs/junie/AGENTS.md: has 2 begin markers, not 1",
        "docs/junie/AGENTS.md: has 0 end markers, not 1",
        "docs/junie/AGENTS.md: does not list the planning records as orch.planning_allowlist"
        " does: (GLOSSARY.md, docs/adr/)"]


def test_the_planning_check_spares_a_snippet_marked_once_listing_the_package_lists(tmp_path):
    write(tmp_path, SNIPPET, "<!-- orchestrator:begin -->",
          "Records (%s) are recorded." % planning_allowlist.planning_records_text(),
          "Artifacts (%s) are fine." % planning_allowlist.planning_allowlist_text(),
          "<!-- orchestrator:end -->")

    assert scan_junie_planning(str(tmp_path)) == []


def test_the_planning_check_flags_a_missing_snippet_on_every_count(tmp_path):
    assert scan_junie_planning(str(tmp_path)) == [
        "docs/junie/AGENTS.md: has 0 begin markers, not 1",
        "docs/junie/AGENTS.md: has 0 end markers, not 1",
        "docs/junie/AGENTS.md: does not list the planning records as orch.planning_allowlist"
        " does: (%s)" % planning_allowlist.planning_records_text(),
        "docs/junie/AGENTS.md: does not list the planning allowlist as orch.planning_allowlist"
        " does: (%s)" % planning_allowlist.planning_allowlist_text()]


# --- the custom-agents section's dependency sentences -------------------------

def test_an_orch_review_pass_sentence_missing_a_reviewer_is_flagged(tmp_path):
    agents_section(tmp_path,
                   "The orch-review-pass skill depends on the orch-reviewer-spec custom agent.")

    assert scan_junie_review_pass(str(tmp_path)) == [
        "docs/junie/AGENTS.md: no orch-review-pass dependency sentence naming both reviewers"]


@pytest.mark.parametrize("body", [
    ("The orch-review-pass skill depends on the orch-reviewer-spec and orch-reviewer-standards"
     " custom agents.",),
    ("The orch-review-pass skill depends on the orch-reviewer-spec and",
     "orch-reviewer-standards custom agents."),
], ids=["on one line", "wrapped across lines"])
def test_an_orch_review_pass_sentence_naming_both_reviewers_is_not_flagged(tmp_path, body):
    agents_section(tmp_path, *body)

    assert scan_junie_review_pass(str(tmp_path)) == []


@pytest.mark.parametrize("body", [
    (FLOW,),
    (FLOW, "", "## Elsewhere", "",
     "The orch-interview skill depends on the orch-a, orch-b, and orch-c custom agents."),
], ids=["no sentence", "a sentence outside the custom-agents section"])
def test_no_orch_interview_dependency_sentence_is_flagged(tmp_path, body):
    agents_section(tmp_path, *body)

    assert scan_junie_interview_agents(str(tmp_path)) == [
        "docs/junie/AGENTS.md: no orch-interview dependency sentence"]


def test_an_orch_interview_sentence_missing_an_orch_flow_agent_is_flagged(tmp_path):
    agents_section(tmp_path, FLOW, "",
                   "The orch-interview skill depends on the orch-a and orch-b custom agents.")

    assert scan_junie_interview_agents(str(tmp_path)) == [
        "docs/junie/AGENTS.md: orch-interview dependency sentence does not name orch-c"]


def test_an_orch_interview_sentence_wrapped_across_lines_and_complete_is_not_flagged(tmp_path):
    agents_section(tmp_path, FLOW, "", "The orch-interview skill depends on the orch-a, orch-b,",
                   "orch-c custom agents.")

    assert scan_junie_interview_agents(str(tmp_path)) == []


def test_no_spec_review_runners_sentence_is_flagged(tmp_path):
    agents_section(tmp_path)

    assert scan_junie_spec_review_runners(str(tmp_path)) == [
        "docs/junie/AGENTS.md: no sentence saying the orch-flow skill runs the orch-spec-review"
        " skill"]


RUNNERS = ("The orch-flow skill runs the orch-spec-review skill with the orch-lens-fidelity,",
           "orch-lens-consistency, orch-lens-testability, and orch-lens-implementability",
           "custom agents")


def test_a_runners_sentence_without_orch_quick_implement_is_flagged(tmp_path):
    agents_section(tmp_path, *RUNNERS[:-1], RUNNERS[-1] + ".")

    assert scan_junie_spec_review_runners(str(tmp_path)) == [
        "docs/junie/AGENTS.md: the orch-spec-review runners sentence does not name"
        " orch-quick-implement"]


def test_a_complete_runners_sentence_wrapped_across_lines_is_not_flagged(tmp_path):
    agents_section(tmp_path, *RUNNERS[:-1], RUNNERS[-1] + ", and the orch-quick-implement skill"
                   " runs it with the", "same agents.")

    assert scan_junie_spec_review_runners(str(tmp_path)) == []


# --- the registry's run --------------------------------------------------------

def test_the_full_run_prints_each_junie_check_under_its_section_header(tmp_path, capsys,
                                                                        monkeypatch):
    monkeypatch.delenv("ORCH_TEST_QUIET", raising=False)
    monkeypatch.setenv("TMPDIR", str(tmp_path))
    root = tmp_path / "root"
    write(root, "agents/orch-reviewer-spec.md", "---", "name: orch-reviewer-spec", "---")
    find_section(root, JUNIE_LS, ONE, MANY, REFERENCE, AGENTS, "",
                 "The orch-review-pass skill depends on the orch-reviewer-spec custom agent.")
    checks = lint_section("Junie snippet names every agent (#264)",
                          "Junie snippet finds the plugin (#416)",
                          "Junie planning snippet (ADR-0025)", "review pass skill (#1138)",
                          of=junie)

    assert answered(capsys, docs_lint.main([], str(root), checks)) == (
        1, "\nJunie snippet names every agent (#264)\n"
           "  ok   the Junie snippet names every agent\n"
           "\nJunie snippet finds the plugin (#416)\n"
           "  ok   the Junie snippet finds the plugin\n"
           "\nJunie planning snippet (ADR-0025)\n"
           "  FAIL the Junie snippet is marked once and lists orch.planning_allowlist's lists\n"
           "     docs/junie/AGENTS.md: does not list the planning records as"
           " orch.planning_allowlist does: (%s)\n"
           "  FAIL the Junie snippet is marked once and lists orch.planning_allowlist's lists\n"
           "     docs/junie/AGENTS.md: does not list the planning allowlist as"
           " orch.planning_allowlist does: (%s)\n"
           "\nreview pass skill (#1138)\n"
           "  FAIL Junie's custom-agent block names orch-review-pass's reviewers\n"
           "     docs/junie/AGENTS.md: no orch-review-pass dependency sentence naming both"
           " reviewers\n"
           "  FAIL Junie's snippet names every orch-flow agent for orch-interview\n"
           "     docs/junie/AGENTS.md: no orch-interview dependency sentence\n"
           "  FAIL Junie's snippet says which skills run the spec review's lenses\n"
           "     docs/junie/AGENTS.md: no sentence saying the orch-flow skill runs the"
           " orch-spec-review skill\n"
           "\n2 passed, 5 failed\n"
           % (planning_allowlist.planning_records_text(),
              planning_allowlist.planning_allowlist_text()), "")
