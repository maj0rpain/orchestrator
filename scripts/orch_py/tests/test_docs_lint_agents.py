"""The docs linter's agents rules, orch.docs_lint.agents, in process on
tmp_path roots: the implementer's dispatch contract and the host fallback are
stated once (#181), every start site reads the agent setting of each role it
starts (#1359), each lens agent owns its brief (#177) and its description names
the skills that run the spec review, every agent is named for its file and
declares a safe tools: list (ADR-0026), and the closer's Filing section names
every labelled line of a filed body. Each test asserts only what a rule
returns, save those that assert a property of the patterns, markers and name
shapes a rule reads."""
from __future__ import annotations

import pytest

from conftest import append_nul_line, unreadable, write
from literal_runs import uncovered
from orch import agent
from orch.docs_lint import agents
from orch.docs_lint.agents import (scan_agent_frontmatter, scan_agent_settings,
                                   scan_closer_filing, scan_dispatch_copies, scan_lens_briefs,
                                   scan_lens_description_starters)

FIVE = "Returns `Ticket`, `Commits`, `Verification`, `Criteria`, `Deviation`."
POINTER = "Start the implementer as its agent file says."
NO_POINTER = ": starts a plugin agent but does not point at **Agent settings**"
# A start of the implementer that points at the settings but reads none.
START_NO_ROLE_READ = "Follow **Dispatching a subagent** per **Agent settings**."
UNREAD_STARTS = ": could not be read, so its agent starts is unchecked"

LENSES = ("fidelity", "consistency", "testability", "implementability")


def lens(root, name, description):
    """agents/orch-lens-<name>.md under <root>, its frontmatter giving
    <description>."""
    write(root, "agents/orch-lens-%s.md" % name, "---", "name: orch-lens-" + name,
          "description: " + description, "---")

AUDITOR_TOOLS = "tools: is not exactly Read, Grep, Glob, Write"
# The tail of each reason agent sync's Antigravity translator refuses with.
WANT = " (want tools: [<tool>, ...], each one of Read|Edit|Write|Grep|Glob|Bash)"


def agent_file(root, name, *frontmatter):
    """agents/<name>.md under <root>, its frontmatter <frontmatter>'s lines."""
    write(root, "agents/%s.md" % name, "---", *frontmatter, "---")

CLOSER = "agents/orch-closer.md"


def no_read(role):
    """The finding tail of a start of a <role> agent with no read of its
    setting."""
    return ": starts an agent of the %s role but does not name agent get %s" % (role, role)


# --- one definition of starting a plugin agent (#181) -------------------------

def test_the_dispatch_scan_flags_each_restated_report_and_general_purpose_tier(tmp_path):
    write(tmp_path, "skills/a/SKILL.md", FIVE)
    write(tmp_path, "skills/b/SKILL.md", "Else start a fresh general-purpose agent",
          "briefed with its file under `agents/`.")
    write(tmp_path, "skills/b/ref.md", FIVE)
    write(tmp_path, "skills/c/SKILL.md",
          "Returns `Ticket`, `Commits`, `Verification`, `Criteria`, `Evidence`, `Deviation`.")
    write(tmp_path, "skills/c/ref.md",
          "Returns `Ticket`, `Commits`, `Verification`, `Criteria`, `Evidence`.")

    assert scan_dispatch_copies(str(tmp_path)) == [
        "skills/a/SKILL.md: restates the implementer's six report lines",
        "skills/b/SKILL.md: restates the general-purpose-agent tier",
        "skills/b/ref.md: restates the implementer's six report lines",
        "skills/c/SKILL.md: restates the implementer's six report lines",
        "skills/c/ref.md: restates the implementer's six report lines"]


def test_the_dispatch_scan_spares_a_pointer_and_a_general_purpose_agent_with_no_agent_file(
        tmp_path):
    write(tmp_path, "skills/a/SKILL.md", POINTER)
    write(tmp_path, "skills/b/SKILL.md", "Summarise the log with a fresh general-purpose agent.")
    write(tmp_path, "skills/b/ref.md", POINTER)
    write(tmp_path, "skills/c/SKILL.md", "Its report ends with `Evidence` and `Deviation`.")
    write(tmp_path, "skills/c/ref.md", POINTER)

    assert scan_dispatch_copies(str(tmp_path)) == []


def test_the_dispatch_scan_reads_the_tier_per_paragraph(tmp_path):
    write(tmp_path, "skills/a/SKILL.md", "A general-purpose agent summarises.", "",
          "Brief it with the agent's file.", "", "", "A general-purpose agent reads",
          "the agent's file.", "", "Another general-purpose agent, briefed from `agents/`.")

    assert scan_dispatch_copies(str(tmp_path)) == [
        "skills/a/SKILL.md: restates the general-purpose-agent tier",
        "skills/a/SKILL.md: restates the general-purpose-agent tier"]


def test_the_dispatch_scan_reports_an_unreadable_file_in_its_place(tmp_path, monkeypatch):
    write(tmp_path, "skills/a/SKILL.md", FIVE)
    write(tmp_path, "skills/b/SKILL.md", FIVE)
    write(tmp_path, "skills/c/SKILL.md", FIVE, "\0")
    write(tmp_path, "skills/d/SKILL.md", raw="")
    unreadable(monkeypatch, str(tmp_path / "skills/b/SKILL.md"))

    assert scan_dispatch_copies(str(tmp_path)) == [
        "skills/a/SKILL.md: restates the implementer's six report lines",
        "skills/b/SKILL.md: could not be read, so its copies of the implementer's report lines"
        " and the general-purpose-agent tier is unchecked",
        "skills/c/SKILL.md: restates the implementer's six report lines"]


# --- start sites read the agent setting (#1359) ------------------------------

def test_the_settings_scan_flags_start_sites_with_no_read_and_spares_those_with_one(tmp_path):
    write(tmp_path, "skills/a/SKILL.md",
          "Start `orch-reviewer-spec` with the Agent tool, `subagent_type` set to",
          "`orchestrator:<agent>`, as **Start a fresh subagent** says.")
    write(tmp_path, "skills/b/SKILL.md", "Start `orch-fixer` under the `orchestrator:`",
          "plugin scope. Read `agent get fixer`",
          "per **Agent settings** in `docs/host-capabilities.md`.",
          "Its record is in `agents/orch-closer.md`.")
    write(tmp_path, "skills/c/SKILL.md",
          "Run the flow with `orchestrator:orch-flow`, then follow **A driver's base sync**.")
    write(tmp_path, "docs/loop.md", "## Dispatching a subagent", "",
          "Start `orch-implementer` under the `orchestrator:` plugin scope, reading",
          "`agent get implementer` per [Agent settings](host-capabilities.md#agent-settings).")
    write(tmp_path, "agents/orch-x.md", "Follow **Dispatching a subagent** in `docs/loop.md`.")

    # skills/b reads its setting wrapped across lines, its agent file path
    # starts no closer, docs/loop.md's linked pointer counts as a read, and
    # skills/c's scoped orch-flow is no start.
    assert scan_agent_settings(str(tmp_path)) == [
        "skills/a/SKILL.md" + NO_POINTER,
        "skills/a/SKILL.md" + no_read("reviewer"),
        "skills/c/SKILL.md" + NO_POINTER,
        "skills/c/SKILL.md" + no_read("resolver"),
        "agents/orch-x.md" + NO_POINTER,
        "agents/orch-x.md" + no_read("implementer")]


def test_the_settings_scan_reads_an_auditor_start_under_the_auditor_role(tmp_path):
    write(tmp_path, "skills/a/SKILL.md",
          "Start `orch-code-auditor` under the `orchestrator:` plugin scope.")

    assert scan_agent_settings(str(tmp_path)) == [
        "skills/a/SKILL.md" + NO_POINTER, "skills/a/SKILL.md" + no_read("auditor")]


def test_a_sibling_file_reads_its_setting_from_its_own_skill_md_alone(tmp_path):
    write(tmp_path, "skills/sib/SKILL.md",
          "Start agents with `subagent_type`. Read `agent get fixer` per **Agent settings**.")
    write(tmp_path, "skills/sib/termination.md", "Start `orch-closer` at termination.")
    write(tmp_path, "skills/sib-ok/SKILL.md",
          "Start agents with `subagent_type`. Read `agent get closer` per **Agent settings**.")
    write(tmp_path, "skills/sib-ok/termination.md", "Start `orch-closer` at termination.")
    write(tmp_path, "skills/sib-iso/SKILL.md", "# Iso", "", "Read the phase file.")
    write(tmp_path, "skills/sib-iso/phase-implement.md", "Follow **Dispatching a subagent**.")
    write(tmp_path, "skills/sib-iso/other.md",
          "Read `agent get implementer` per **Agent settings**.")

    assert scan_agent_settings(str(tmp_path)) == [
        "skills/sib-iso/phase-implement.md" + NO_POINTER,
        "skills/sib-iso/phase-implement.md" + no_read("implementer"),
        "skills/sib/termination.md" + no_read("closer")]


def test_the_settings_scan_reports_an_unreadable_file_in_its_place(tmp_path, monkeypatch):
    write(tmp_path, "skills/a/SKILL.md", START_NO_ROLE_READ)
    write(tmp_path, "skills/b/SKILL.md", START_NO_ROLE_READ)
    write(tmp_path, "skills/c/SKILL.md", START_NO_ROLE_READ, "\0")
    write(tmp_path, "skills/d/SKILL.md", raw="")
    unreadable(monkeypatch, str(tmp_path / "skills/b/SKILL.md"))

    assert scan_agent_settings(str(tmp_path)) == [
        "skills/a/SKILL.md" + no_read("implementer"),
        "skills/b/SKILL.md" + UNREAD_STARTS,
        "skills/c/SKILL.md" + no_read("implementer")]


def test_a_sibling_file_whose_skill_md_cannot_be_read_is_not_judged(tmp_path, monkeypatch):
    write(tmp_path, "skills/a/SKILL.md", "Read `agent get implementer` per **Agent settings**.")
    write(tmp_path, "skills/a/ref.md", "Follow **Dispatching a subagent**.")
    unreadable(monkeypatch, str(tmp_path / "skills/a/SKILL.md"))

    assert scan_agent_settings(str(tmp_path)) == ["skills/a/SKILL.md" + UNREAD_STARTS]


def test_the_settings_scan_reports_a_skill_md_and_its_sibling_that_are_both_unreadable(
        tmp_path, monkeypatch):
    skill = write(tmp_path, "skills/a/SKILL.md", START_NO_ROLE_READ)
    sibling = write(tmp_path, "skills/a/ref.md", START_NO_ROLE_READ)
    unreadable(monkeypatch, str(skill), str(sibling))

    assert scan_agent_settings(str(tmp_path)) == [
        "skills/a/SKILL.md" + UNREAD_STARTS, "skills/a/ref.md" + UNREAD_STARTS]


def test_a_sibling_file_with_no_skill_md_beside_it_is_still_judged(tmp_path):
    write(tmp_path, "skills/a/ref.md", START_NO_ROLE_READ)

    assert scan_agent_settings(str(tmp_path)) == ["skills/a/ref.md" + no_read("implementer")]


def test_a_sibling_file_is_judged_with_a_skill_md_holding_a_nul_byte_as_it_is_without_it(
        tmp_path):
    # Read with no lines of its SKILL.md, the sibling would start no agent.
    write(tmp_path, "skills/a/SKILL.md",
          "Start agents with `subagent_type`. Read `agent get fixer` per **Agent settings**.", "\0")
    write(tmp_path, "skills/a/termination.md", "Start `orch-closer` at termination.")

    assert scan_agent_settings(str(tmp_path)) == [
        "skills/a/termination.md" + no_read("closer")]


def test_a_sibling_file_whose_skill_md_is_empty_is_judged_on_its_own_lines(tmp_path):
    write(tmp_path, "skills/a/SKILL.md", raw="")
    write(tmp_path, "skills/a/ref.md", START_NO_ROLE_READ)

    assert scan_agent_settings(str(tmp_path)) == ["skills/a/ref.md" + no_read("implementer")]


def test_the_settings_scan_flags_a_start_of_every_agent_name_shape(tmp_path):
    # One name per shape, each * as x, so a role or shape added to
    # AGENT_NAME_SHAPES is covered with no edit here.
    names = " ".join("`%s`" % glob.replace("*", "x") for _, glob in agent.AGENT_NAME_SHAPES)
    write(tmp_path, "skills/a/SKILL.md", "Start under the `orchestrator:` plugin scope: %s." % names)

    found = scan_agent_settings(str(tmp_path))

    assert agent.AGENT_NAME_SHAPES
    for role, _ in agent.AGENT_NAME_SHAPES:
        assert "skills/a/SKILL.md" + no_read(role) in found


def test_an_orch_name_matching_no_shape_has_no_role(tmp_path):
    write(tmp_path, "skills/a/SKILL.md", "Start `orch-auditor` under the `orchestrator:` plugin scope.")

    assert scan_agent_settings(str(tmp_path)) == []


def test_the_settings_scan_reads_the_shapes_from_the_agent_module_when_it_runs(
        tmp_path, monkeypatch):
    monkeypatch.setattr(agent, "AGENT_NAME_SHAPES", (("planner", "orch-*-planner"),))
    write(tmp_path, "skills/a/SKILL.md",
          "Start `orch-auto-planner` and `orch-fixer` under the `orchestrator:` plugin scope.")

    assert scan_agent_settings(str(tmp_path)) == [
        "skills/a/SKILL.md" + NO_POINTER, "skills/a/SKILL.md" + no_read("planner")]


@pytest.mark.parametrize("pattern", [agents.SCOPED_START]
                         + [pointer for pointer, _ in agents.SECTION_POINTERS])
def test_every_start_branch_holds_a_start_marker(pattern):
    assert uncovered(pattern, agents._START_MARKERS) == []


def test_every_scoped_start_branch_holds_a_literal_of_the_start_gate():
    assert uncovered(agents.SCOPED_START, agents.START_GATE) == []


def test_no_start_marker_holds_whitespace():
    # The markers are sought in a file's raw text, where a line break can
    # stand for the space its flattened text holds.
    assert [marker for marker in agents._START_MARKERS
            if any(char.isspace() for char in marker)] == []


# --- spec-review lenses run as plugin agents (#177) ---------------------------

def test_the_brief_scan_flags_each_brief_out_of_place_and_spares_a_lens_that_owns_one(tmp_path):
    write(tmp_path, "agents/orch-lens-fidelity.md", "---", "name: orch-lens-fidelity", "---", "",
          "## Brief", "", "## Reporting rules", "", "- Under 400 words.")
    write(tmp_path, "agents/orch-lens-consistency.md", "---", "name: orch-lens-consistency",
          "---", "", "# Consistency lens", "", "Report.")
    write(tmp_path, "agents/orch-lens-testability.md", "---", "name: orch-lens-testability",
          "tools: [Read, Write]", "---", "", "## Brief", "", "Report seams.", "",
          "## Reporting rules", "", "## The findings file", "", "Write it.")
    write(tmp_path, "agents/orch-lens-implementability.md", "---",
          "name: orch-lens-implementability", "tools: [Read, Grep]", "---", "", "## Brief", "",
          "Report gaps.")
    write(tmp_path, "skills/orch-spec-review/SKILL.md", "Run the lenses.", "",
          "**Consistency brief.** Placeholder.")
    write(tmp_path, "skills/orch-spec-review/ref.md", "A reference file.", "",
          "**Testability brief.** Placeholder.")

    assert scan_lens_briefs(str(tmp_path)) == [
        "agents/orch-lens-fidelity.md: has an empty ## Brief section",
        "agents/orch-lens-fidelity.md: has no Write in its tools: list",
        "agents/orch-lens-fidelity.md: has no ## The findings file section",
        "agents/orch-lens-consistency.md: has no ## Brief section",
        "agents/orch-lens-consistency.md: has no Write in its tools: list",
        "agents/orch-lens-consistency.md: has no ## The findings file section",
        "skills/orch-spec-review/SKILL.md: carries the **Consistency brief.** heading",
        "skills/orch-spec-review/ref.md: carries the **Testability brief.** heading",
        "agents/orch-lens-implementability.md: has no Write in its tools: list",
        "agents/orch-lens-implementability.md: has no ## The findings file section"]


def test_the_brief_scan_reads_write_from_a_tools_list_written_without_spaces(tmp_path):
    write(tmp_path, "agents/orch-lens-fidelity.md", "---", "tools:[Write]", "---", "",
          "## Brief", "", "Report.", "", "## The findings file", "", "Write it.")

    assert scan_lens_briefs(str(tmp_path)) == []


def test_the_brief_scan_reports_an_unreadable_spec_review_file_before_the_lens_groups(
        tmp_path, monkeypatch):
    write(tmp_path, "skills/orch-spec-review/a.md", "**Fidelity brief.** Placeholder.")
    write(tmp_path, "skills/orch-spec-review/b.md", "**Fidelity brief.** Placeholder.")
    write(tmp_path, "skills/orch-spec-review/c.md", "**Fidelity brief.** Placeholder.", "\0")
    write(tmp_path, "skills/orch-spec-review/d.md", raw="")
    unreadable(monkeypatch, str(tmp_path / "skills/orch-spec-review/b.md"))

    assert scan_lens_briefs(str(tmp_path)) == [
        "skills/orch-spec-review/b.md: could not be read, so its lens brief headings is unchecked",
        "skills/orch-spec-review/a.md: carries the **Fidelity brief.** heading",
        "skills/orch-spec-review/c.md: carries the **Fidelity brief.** heading"]


def test_the_brief_scan_keeps_an_unreadable_lens_agent_file_in_its_own_lens_group(
        tmp_path, monkeypatch):
    write(tmp_path, "agents/orch-lens-fidelity.md", "---", "tools: [Read]", "---", "",
          "## Brief", "", "Report.", "", "## The findings file", "", "Write it.")
    lens_agent = write(tmp_path, "agents/orch-lens-implementability.md", "Unread.")
    skill = write(tmp_path, "skills/orch-spec-review/SKILL.md", "Run the lenses.")
    write(tmp_path, "skills/orch-spec-review/ref.md", "**Testability brief.** Placeholder.")
    unreadable(monkeypatch, str(lens_agent), str(skill))

    assert scan_lens_briefs(str(tmp_path)) == [
        "skills/orch-spec-review/SKILL.md: could not be read, so its lens brief headings is"
        " unchecked",
        "agents/orch-lens-fidelity.md: has no Write in its tools: list",
        "skills/orch-spec-review/ref.md: carries the **Testability brief.** heading",
        "agents/orch-lens-implementability.md: could not be read, so each of its ## Brief"
        " section, tools: list and ## The findings file section is unchecked"]


@pytest.mark.parametrize("binary", LENSES)
def test_the_brief_scan_spares_a_lens_agent_file_holding_a_nul_byte_as_it_does_without_it(
        tmp_path, binary):
    for name in LENSES:
        nul_line = ("\0",) if name == binary else ()
        write(tmp_path, "agents/orch-lens-%s.md" % name, "---", "tools: [Write]", "---", "",
              "## Brief", "", "Report.", "", "## The findings file", "", "Write it.", *nul_line)

    assert scan_lens_briefs(str(tmp_path)) == []


def test_the_brief_scan_judges_an_empty_lens_agent_file_as_holding_no_section_or_tools(tmp_path):
    write(tmp_path, "agents/orch-lens-consistency.md")

    assert scan_lens_briefs(str(tmp_path)) == [
        "agents/orch-lens-consistency.md: has no ## Brief section",
        "agents/orch-lens-consistency.md: has no Write in its tools: list",
        "agents/orch-lens-consistency.md: has no ## The findings file section"]


def test_the_description_scan_flags_a_missing_lens_file(tmp_path):
    (tmp_path / "agents").mkdir()

    assert scan_lens_description_starters(str(tmp_path)) == [
        "agents/orch-lens-%s.md: missing" % name for name in LENSES]


def test_the_description_scan_flags_a_lens_description_naming_neither_skill(tmp_path):
    for name in LENSES:
        lens(tmp_path, name, "A lens. Started only by the orch-spec-review skill.")
    lens(tmp_path, "testability", "A lens. Started by the orch-flow skill.")

    assert scan_lens_description_starters(str(tmp_path)) == [
        "agents/orch-lens-fidelity.md: description does not name orch-flow",
        "agents/orch-lens-consistency.md: description does not name orch-flow",
        "agents/orch-lens-consistency.md: description does not name orch-quick-implement",
        "agents/orch-lens-testability.md: description does not name orch-quick-implement",
        "agents/orch-lens-implementability.md: description does not name orch-flow",
        "agents/orch-lens-implementability.md: description does not name orch-quick-implement"]


def test_the_description_scan_spares_descriptions_naming_the_skills_that_run_the_review(
        tmp_path):
    for name in LENSES:
        lens(tmp_path, name, "A lens. Started by the orch-spec-review skill, run by orch-flow"
                             " and orch-quick-implement.")
    # Fidelity runs in orch-flow alone.
    lens(tmp_path, "fidelity", "A lens. Started by the orch-flow skill.")

    assert scan_lens_description_starters(str(tmp_path)) == []


@pytest.mark.parametrize("unread", LENSES)
def test_the_description_scan_reports_an_unreadable_lens_file_alone_in_its_place(
        tmp_path, monkeypatch, unread):
    for name in LENSES:
        lens(tmp_path, name, "A lens. Started by the orch-quick-implement skill.")
    unreadable(monkeypatch, str(tmp_path / ("agents/orch-lens-%s.md" % unread)))

    assert scan_lens_description_starters(str(tmp_path)) == [
        "agents/orch-lens-%s.md: " % name
        + ("could not be read, so its description is unchecked" if name == unread
           else "description does not name orch-flow")
        for name in LENSES]


@pytest.mark.parametrize("binary", LENSES)
def test_the_description_scan_spares_a_lens_file_holding_a_nul_byte_as_it_does_without_it(
        tmp_path, binary):
    for name in LENSES:
        lens(tmp_path, name, "A lens. Run by orch-flow and orch-quick-implement.")
    append_nul_line(tmp_path / ("agents/orch-lens-%s.md" % binary))

    assert scan_lens_description_starters(str(tmp_path)) == []


def test_the_description_scan_judges_an_empty_lens_file_as_naming_no_skill(tmp_path):
    for name in LENSES:
        lens(tmp_path, name, "A lens. Run by orch-flow and orch-quick-implement.")
    write(tmp_path, "agents/orch-lens-testability.md")

    assert scan_lens_description_starters(str(tmp_path)) == [
        "agents/orch-lens-testability.md: description does not name orch-flow",
        "agents/orch-lens-testability.md: description does not name orch-quick-implement"]


def test_the_description_scan_puts_a_later_missing_lens_file_ahead_of_an_earlier_one_s_line(
        tmp_path):
    for name in LENSES[:-1]:
        lens(tmp_path, name, "A lens. Started by the orch-quick-implement skill.")

    assert scan_lens_description_starters(str(tmp_path)) == [
        "agents/orch-lens-implementability.md: missing",
        "agents/orch-lens-fidelity.md: description does not name orch-flow",
        "agents/orch-lens-consistency.md: description does not name orch-flow",
        "agents/orch-lens-testability.md: description does not name orch-flow"]


# --- agent frontmatter (ADR-0026) --------------------------------------------

def test_the_frontmatter_scan_flags_each_agent_off_the_rule(tmp_path):
    agent_file(tmp_path, "orch-implementer", "name: orch-implementer", "tools: [Read, Bash]")
    agent_file(tmp_path, "orch-fixer", "name: orch-fixer", "tools: [Read, Bash]")
    agent_file(tmp_path, "orch-closer", "name: orch-closer", "tools: [Read]")
    agent_file(tmp_path, "orch-a", "name: orch-other", "tools: Read, Bash")
    agent_file(tmp_path, "orch-b", "name: orch-b")
    agent_file(tmp_path, "orch-c", "name: orch-c", "tools: [Read, Skill]")
    agent_file(tmp_path, "orch-code-auditor", "name: orch-code-auditor",
               "tools: [Read, Grep, Glob, Write, Bash]")
    agent_file(tmp_path, "orch-test-auditor", "name: orch-test-auditor",
               "tools: [Read, Grep, Glob, Write]")

    # The implementer and the fixer, named for their files with a matching
    # list, and the test auditor with exactly its list, are not flagged.
    assert scan_agent_frontmatter(str(tmp_path)) == [
        "agents/orch-a.md: name: is 'orch-other', not its file",
        "agents/orch-a.md: tools: is not a YAML flow list",
        "agents/orch-b.md: declares no tools:",
        "agents/orch-c.md: lists Skill",
        "agents/orch-closer.md: tools: is not the implementer's",
        "agents/orch-code-auditor.md: " + AUDITOR_TOOLS]


def test_the_frontmatter_scan_holds_each_auditor_to_exactly_its_list(tmp_path):
    agent_file(tmp_path, "orch-code-auditor", "name: orch-code-auditor",
               "tools: [Read, Grep, Glob]")
    agent_file(tmp_path, "orch-test-auditor", "name: orch-test-auditor",
               "tools: [Read, Grep, Glob, Write, Edit]")
    agent_file(tmp_path, "orch-doc-auditor", "name: orch-doc-auditor",
               "tools: [Read, Grep, Glob, Write, Bash]")
    # An auditor no real agent names: held to the list by its role alone.
    agent_file(tmp_path, "orch-x-auditor", "name: orch-x-auditor",
               "tools: [Read, Grep, Glob, Write, Bash]")

    assert scan_agent_frontmatter(str(tmp_path)) == [
        "agents/orch-code-auditor.md: " + AUDITOR_TOOLS,
        "agents/orch-doc-auditor.md: " + AUDITOR_TOOLS,
        "agents/orch-test-auditor.md: " + AUDITOR_TOOLS,
        "agents/orch-x-auditor.md: " + AUDITOR_TOOLS]


def test_the_frontmatter_scan_flags_each_forbidden_tool_and_an_unnamed_agent(tmp_path):
    agent_file(tmp_path, "orch-x", "tools: [Agent, Read,AskUserQuestion]")

    assert scan_agent_frontmatter(str(tmp_path)) == [
        "agents/orch-x.md: name: is '', not its file",
        "agents/orch-x.md: lists Agent", "agents/orch-x.md: lists AskUserQuestion"]


def test_the_frontmatter_scan_holds_each_role_mapped_agent_to_the_antigravity_tool_map(
        tmp_path):
    agent_file(tmp_path, "orch-reviewer-x", "name: orch-reviewer-x",
               "tools: [Read, NotebookEdit, Bash, WebFetch]")
    agent_file(tmp_path, "orch-lens-y", "name: orch-lens-y",
               "tools: [Read, Edit, Write, Grep, Glob, Bash]")
    # A role-less agent never reaches Antigravity, so its tools go unchecked.
    agent_file(tmp_path, "orch-autopilot-planner", "name: orch-autopilot-planner",
               "tools: [Read, WebFetch]")

    assert scan_agent_frontmatter(str(tmp_path)) == [
        "agents/orch-reviewer-x.md: agent sync refuses its Antigravity copy: names tool"
        " NotebookEdit, which has no Antigravity CLI name" + WANT]


@pytest.mark.parametrize("lines, reason", [
    (("---", "name: orch-reviewer-x", "tools: [Read Grep]", "---"),
     "names tool Read Grep, which has no Antigravity CLI name"),
    (("---", "name: orch-reviewer-x", "tools: [Read,]", "---"),
     "names tool , which has no Antigravity CLI name"),
    (("---", "name: orch-reviewer-x", "---", "tools: [Read]"), "has no tools: line"),
])
def test_the_frontmatter_scan_refuses_a_role_mapped_agent_as_agent_sync_does(
        tmp_path, lines, reason):
    # Each tools: line passes the rule's own word split, so only agent sync's
    # translator refuses it; the last sits below the frontmatter, where the
    # translator does not look.
    write(tmp_path, "agents/orch-reviewer-x.md", *lines)

    assert scan_agent_frontmatter(str(tmp_path)) == [
        "agents/orch-reviewer-x.md: agent sync refuses its Antigravity copy: " + reason + WANT]


def test_a_forbidden_tool_on_a_role_mapped_agent_is_flagged_once(tmp_path):
    agent_file(tmp_path, "orch-reviewer-x", "name: orch-reviewer-x", "tools: [Read, Agent]")
    agent_file(tmp_path, "orch-lens-x", "name: orch-lens-x",
               "tools: [Read, Skill, AskUserQuestion]")

    assert scan_agent_frontmatter(str(tmp_path)) == [
        "agents/orch-lens-x.md: lists Skill", "agents/orch-lens-x.md: lists AskUserQuestion",
        "agents/orch-reviewer-x.md: lists Agent"]


def test_a_forbidden_tool_on_the_fixer_still_gets_the_implementer_copy_check(tmp_path):
    agent_file(tmp_path, "orch-implementer", "name: orch-implementer", "tools: [Read, Bash]")
    agent_file(tmp_path, "orch-fixer", "name: orch-fixer", "tools: [Read, Agent]")

    assert scan_agent_frontmatter(str(tmp_path)) == [
        "agents/orch-fixer.md: lists Agent", "agents/orch-fixer.md: tools: is not the implementer's"]


@pytest.mark.parametrize("lines", [
    ("---", "name: orch-reviewer-x", "tools: Read, Grep", "---"),
    # The translator would also refuse it for having no tools: line in its
    # frontmatter; that refusal shows once the line is a flow list.
    ("---", "name: orch-reviewer-x", "---", "tools: Read, Grep"),
])
def test_a_role_mapped_agent_whose_tools_line_is_no_flow_list_is_flagged_once(
        tmp_path, lines):
    write(tmp_path, "agents/orch-reviewer-x.md", *lines)

    assert scan_agent_frontmatter(str(tmp_path)) == [
        "agents/orch-reviewer-x.md: tools: is not a YAML flow list"]


UNREAD_FRONTMATTER = ": could not be read, so its name: and tools: lines is unchecked"


def test_an_unreadable_implementer_draws_its_unread_line_at_its_place_and_no_comparison(
        tmp_path, monkeypatch):
    for name in ("orch-closer", "orch-fixer", "orch-implementer"):
        agent_file(tmp_path, name, "name: " + name, "tools: [Read, Bash]")
    agent_file(tmp_path, "orch-a", "name: orch-a")
    agent_file(tmp_path, "orch-z", "name: orch-z")
    unreadable(monkeypatch, str(tmp_path / "agents/orch-implementer.md"))

    assert scan_agent_frontmatter(str(tmp_path)) == [
        "agents/orch-a.md: declares no tools:",
        "agents/orch-implementer.md" + UNREAD_FRONTMATTER,
        "agents/orch-z.md: declares no tools:"]


@pytest.mark.parametrize("copies", [("orch-fixer",), ("orch-closer",),
                                    ("orch-fixer", "orch-closer")])
def test_a_missing_implementer_is_reported_once_and_first_beside_a_copy_declaring_tools(
        tmp_path, copies):
    for name in copies:
        agent_file(tmp_path, name, "name: " + name, "tools: [Read, Bash]")
    agent_file(tmp_path, "orch-a", "name: orch-a")

    assert scan_agent_frontmatter(str(tmp_path)) == [
        "agents/orch-implementer.md: missing", "agents/orch-a.md: declares no tools:"]


def test_a_missing_implementer_is_not_reported_beside_a_fixer_with_no_tools_line(tmp_path):
    agent_file(tmp_path, "orch-fixer", "name: orch-fixer")

    assert scan_agent_frontmatter(str(tmp_path)) == ["agents/orch-fixer.md: declares no tools:"]


def test_a_missing_implementer_is_not_reported_beside_an_unreadable_fixer(tmp_path, monkeypatch):
    agent_file(tmp_path, "orch-fixer", "name: orch-fixer", "tools: [Read, Bash]")
    unreadable(monkeypatch, str(tmp_path / "agents/orch-fixer.md"))

    assert scan_agent_frontmatter(str(tmp_path)) == ["agents/orch-fixer.md" + UNREAD_FRONTMATTER]


def test_a_fixer_declaring_tools_is_flagged_beside_an_empty_implementer(tmp_path):
    agent_file(tmp_path, "orch-fixer", "name: orch-fixer", "tools: [Read, Bash]")
    write(tmp_path, "agents/orch-implementer.md", raw="")

    assert scan_agent_frontmatter(str(tmp_path)) == [
        "agents/orch-fixer.md: tools: is not the implementer's",
        "agents/orch-implementer.md: name: is '', not its file",
        "agents/orch-implementer.md: declares no tools:"]


# --- closer's filed body lines -----------------------------------------------

def test_the_filing_scan_flags_a_labelled_line_the_section_drops(tmp_path):
    write(tmp_path, CLOSER, "# C", "", "## Filing", "",
          "**Axis:** **Severity:** **Location:** **Why not fixed in the loop:** **Spec question:**",
          "", "## Other", "", "**PR:**")

    assert scan_closer_filing(str(tmp_path)) == [CLOSER + ": ## Filing does not name **PR:**"]


def test_the_filing_scan_flags_a_missing_filing_section_once_per_label(tmp_path):
    write(tmp_path, CLOSER, "# C", "", "## Other")

    assert scan_closer_filing(str(tmp_path)) == [CLOSER + ": no ## Filing section"] * 6


def test_the_filing_scan_spares_a_section_naming_all_six_wrapped_across_lines(tmp_path):
    write(tmp_path, CLOSER, "# C", "", "## Filing", "",
          "**Axis:** **Severity:** **Location:** **PR:** **Why not fixed",
          "in the loop:** **Spec question:**")

    assert scan_closer_filing(str(tmp_path)) == []


def test_a_missing_closer_draws_its_missing_line_alone(tmp_path):
    assert scan_closer_filing(str(tmp_path)) == [CLOSER + ": missing"]


def test_an_unreadable_closer_draws_its_unread_line_alone(tmp_path, monkeypatch):
    write(tmp_path, CLOSER, "# C", "", "## Filing")
    unreadable(monkeypatch, str(tmp_path / CLOSER))

    assert scan_closer_filing(str(tmp_path)) == [
        CLOSER + ": could not be read, so its ## Filing section is unchecked"]
