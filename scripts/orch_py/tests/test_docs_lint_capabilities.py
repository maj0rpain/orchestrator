"""The docs linter's host capabilities rules, orch.docs_lint.capabilities, in
process on tmp_path roots: skills and the agents that invoke a
mattpocock-skills skill point at docs/host-capabilities.md (#127), no skill or
agent names a skill by its Claude-scoped name or hardcodes a host ask-tool
name, and the reference's table, its Agent settings section (#1359), its
Unverified Junie cells (#2003, #1986) and its fallbacks for opening a report
(#1309), running a subagent pool (#3118) and starting a fresh subagent as a
defined agent (#4647) keep their shape. Each test asserts only what a rule
returns, but for the one that the fallback rule's type hints resolve (#6425)."""
from __future__ import annotations

import typing

import pytest

from conftest import append_nul_line, unreadable, write
from orch.common import run_cache
from orch.docs_lint import capabilities
from orch.docs_lint.capabilities import (scan_agent_settings_section, scan_ask_tool_names,
                                         scan_capability_fallback, scan_capability_pointer,
                                         scan_capability_table, scan_claude_scoped_names,
                                         scan_row_unverified, scan_subagent_pool)

REFERENCE = "docs/host-capabilities.md"
NO_POINTER = ": never points at docs/host-capabilities.md"
UNREAD_POINTER = (": could not be read, so its pointer at docs/host-capabilities.md is"
                  " unchecked")


# --- host capabilities (#127) -------------------------------------------------

def test_the_pointer_check_flags_a_skill_and_an_invoking_agent_that_never_point_at_the_reference(
        tmp_path):
    write(tmp_path, "skills/orch-x/SKILL.md", "Invoke the skill `x`.")
    write(tmp_path, "skills/orch-y/SKILL.md",
          "Invoke the skill `x` (see docs/host-capabilities.md).")
    write(tmp_path, "skills/orch-y/ref.md", "Invoke the skill `x`.")
    write(tmp_path, "agents/orch-z.md", "Fix it through the `mattpocock-skills:tdd` skill.")
    write(tmp_path, "agents/orch-p.md",
          "Fix it through the `mattpocock-skills:tdd` skill (see docs/host-capabilities.md).")
    write(tmp_path, "agents/orch-q.md", "Read the diff and write the report.")

    assert scan_capability_pointer(str(tmp_path)) == [
        "skills/orch-x/SKILL.md: never points at docs/host-capabilities.md",
        "agents/orch-z.md: never points at docs/host-capabilities.md"]


def test_the_pointer_check_reports_an_unreadable_agent_in_its_place(tmp_path, monkeypatch):
    invoking = "Fix it through the `mattpocock-skills:tdd` skill."
    write(tmp_path, "agents/a.md", invoking)
    write(tmp_path, "agents/b.md", invoking)
    write(tmp_path, "agents/c.md", invoking, "\0")
    write(tmp_path, "agents/d.md", raw="")
    unreadable(monkeypatch, str(tmp_path / "agents/b.md"))

    assert scan_capability_pointer(str(tmp_path)) == [
        "agents/a.md" + NO_POINTER, "agents/b.md" + UNREAD_POINTER, "agents/c.md" + NO_POINTER]


def test_the_pointer_check_gives_an_unreadable_skill_and_agent_an_unread_finding_alone(
        tmp_path, monkeypatch):
    skill = write(tmp_path, "skills/a/SKILL.md", "Invoke the skill `x`.")
    agent = write(tmp_path, "agents/a.md", "Read the diff.")
    unreadable(monkeypatch, str(skill), str(agent))

    assert scan_capability_pointer(str(tmp_path)) == [
        "skills/a/SKILL.md" + UNREAD_POINTER, "agents/a.md" + UNREAD_POINTER]


def test_the_pointer_check_still_flags_an_empty_skill(tmp_path):
    write(tmp_path, "skills/a/SKILL.md", raw="")

    assert scan_capability_pointer(str(tmp_path)) == ["skills/a/SKILL.md" + NO_POINTER]


def test_the_scoped_names_check_flags_a_skill_named_by_its_claude_scope_in_a_skill_and_a_reference(
        tmp_path):
    write(tmp_path, "skills/orch-flow/SKILL.md", "Invoke `orchestrator:orch-handoff`.")
    write(tmp_path, "skills/orch-x/ref.md", "Then invoke `orchestrator:orch-sync`.")
    write(tmp_path, "skills/orch-x/SKILL.md",
          "Invoke the `orch-handoff` skill (`orchestrator:<name>` on Claude Code).")
    write(tmp_path, "agents/orch-z.md", "Read it.", "Start `orchestrator:orch-fixer`.")

    assert scan_claude_scoped_names(str(tmp_path)) == [
        "skills/orch-flow/SKILL.md: names a skill by its Claude-scoped name:"
        " 1:Invoke `orchestrator:orch-handoff`.",
        "skills/orch-x/ref.md: names a skill by its Claude-scoped name:"
        " 1:Then invoke `orchestrator:orch-sync`.",
        "agents/orch-z.md: names a skill by its Claude-scoped name:"
        " 2:Start `orchestrator:orch-fixer`."]


def test_the_scoped_names_check_reports_an_unreadable_file_in_its_place_in_a_lint_run(
        tmp_path, monkeypatch):
    write(tmp_path, "skills/a/SKILL.md", "Invoke `orchestrator:orch-handoff`.")
    write(tmp_path, "skills/b/SKILL.md", "Invoke `orchestrator:orch-sync`.")
    unreadable(monkeypatch, str(tmp_path / "skills/a/SKILL.md"))

    with run_cache():
        found = scan_claude_scoped_names(str(tmp_path))

    assert found == [
        "skills/a/SKILL.md: could not be read, so its Claude-scoped skill names is unchecked",
        "skills/b/SKILL.md: names a skill by its Claude-scoped name:"
        " 1:Invoke `orchestrator:orch-sync`."]


def test_the_ask_tool_check_flags_each_host_ask_tool_name_in_a_skill_an_agent_and_a_reference(
        tmp_path):
    write(tmp_path, "skills/orch-a/SKILL.md", "Ask the human with the `AskUserQuestion` tool.")
    write(tmp_path, "skills/orch-b/SKILL.md", "Ask with `ask_user` on Junie.")
    write(tmp_path, "skills/orch-c/SKILL.md", "Ask with `ask_question` on Antigravity.")
    write(tmp_path, "skills/orch-d/SKILL.md",
          "Ask with the host's ask tool (see `docs/host-capabilities.md`).",
          "Ask with an ask_users list or MyAskUserQuestion.")
    write(tmp_path, "agents/orch-z.md", "Ask the human with `AskUserQuestion`.")
    write(tmp_path, "skills/orch-d/ref.md", "Read it.", "Ask the human with `ask_user`.")

    hardcodes = ": hardcodes host ask-tool name (use docs/host-capabilities.md)"
    assert scan_ask_tool_names(str(tmp_path)) == [
        "skills/orch-a/SKILL.md:1" + hardcodes, "skills/orch-b/SKILL.md:1" + hardcodes,
        "skills/orch-c/SKILL.md:1" + hardcodes, "skills/orch-d/ref.md:2" + hardcodes,
        "agents/orch-z.md:1" + hardcodes]


def test_the_ask_tool_check_reports_an_unreadable_file_in_its_place(tmp_path, monkeypatch):
    write(tmp_path, "skills/a/SKILL.md", "Ask the human with the `AskUserQuestion` tool.")
    write(tmp_path, "skills/b/SKILL.md", "Ask with `ask_user` on Junie.")
    unreadable(monkeypatch, str(tmp_path / "skills/a/SKILL.md"))

    assert scan_ask_tool_names(str(tmp_path)) == [
        "skills/a/SKILL.md: could not be read, so its ask-tool names is unchecked",
        "skills/b/SKILL.md:1: hardcodes host ask-tool name (use docs/host-capabilities.md)"]


# --- start sites read the agent setting (#1359) -------------------------------

TABLE = ("| Capability | Claude Code | Junie CLI |", "| --- | --- | --- |")
LINKED_ROW = ("| Start a fresh subagent | The Agent tool, on its [setting](#agent-settings)."
              " | Ignored. |")


def test_the_agent_settings_check_flags_a_section_after_fallbacks_and_an_unlinked_claude_code_cell(
        tmp_path):
    write(tmp_path, REFERENCE, *TABLE,
          "| Start a fresh subagent | The Agent tool. | Ignored ([settings](#agent-settings)). |",
          "", "## Fallbacks", "", "## Agent settings")

    assert scan_agent_settings_section(str(tmp_path)) == [
        "docs/host-capabilities.md: ## Agent settings is not before ## Fallbacks",
        "docs/host-capabilities.md: the Start a fresh subagent Claude Code cell does not link to"
        " #agent-settings"]


def test_the_agent_settings_check_flags_a_reference_with_no_section_and_no_row(tmp_path):
    write(tmp_path, REFERENCE, *TABLE, "| Ask | The tool. | The tool. |", "", "## Fallbacks")

    assert scan_agent_settings_section(str(tmp_path)) == [
        "docs/host-capabilities.md: has no ## Agent settings section",
        "docs/host-capabilities.md: has no Start a fresh subagent row"]


def test_the_agent_settings_check_accepts_the_section_before_fallbacks_and_a_linked_cell(tmp_path):
    write(tmp_path, REFERENCE, *TABLE, LINKED_ROW, "", "## Agent settings  ", "",
          "## Fallbacks")

    assert scan_agent_settings_section(str(tmp_path)) == []


def test_the_agent_settings_check_flags_a_section_present_only_inside_a_fence(tmp_path):
    write(tmp_path, REFERENCE, *TABLE, LINKED_ROW, "", "```markdown", "## Agent settings", "```",
          "", "## Fallbacks")

    assert scan_agent_settings_section(str(tmp_path)) == [
        "docs/host-capabilities.md: has no ## Agent settings section"]


def test_the_agent_settings_check_reads_no_order_fault_from_a_fenced_fallbacks_above_it(
        tmp_path):
    write(tmp_path, REFERENCE, *TABLE, LINKED_ROW, "", "```markdown", "## Fallbacks", "```", "",
          "## Agent settings", "", "## Fallbacks")

    assert scan_agent_settings_section(str(tmp_path)) == []


# --- host capability table ----------------------------------------------------

def test_the_table_check_flags_a_row_with_an_empty_cell_and_a_row_with_a_stray_pipe(tmp_path):
    write(tmp_path, REFERENCE, "| Capability | Claude Code | Junie CLI | Antigravity CLI |",
          "| --- | --- | --- | --- |",
          "| Ask | `AskUserQuestion`. | `ask_user`. | `ask_question`. |",
          "| Guard | A hook. | Plain text. |  |",
          "| Start | The Agent tool. | One | two | three. |",
          "A | prose line with pipes |")

    assert scan_capability_table(str(tmp_path)) == [
        "docs/host-capabilities.md:4: a row with an empty cell",
        "docs/host-capabilities.md:5: a row with 5 cells, not 4"]


UNVERIFIED_TABLE = (*TABLE, "| Good | Works. | **Unverified**. |", "| Bare | Works. | Works. |",
                    "| Swapped | **Unverified**. | Works. |",
                    "| Other | Mentions Later here. | **Unverified**. |")


@pytest.mark.parametrize("row, findings", [
    ("Good", []),
    ("Bare", ["docs/host-capabilities.md: Bare row's Junie cell not **Unverified**"]),
    ("Swapped", ["docs/host-capabilities.md: Swapped row's Junie cell not **Unverified**"]),
    ("Missing", ["docs/host-capabilities.md: no Missing row"]),
    ("Mentions Later here.", ["docs/host-capabilities.md: no Mentions Later here. row"]),
], ids=["a row whose Junie cell is Unverified", "a row whose Junie cell lacks Unverified",
        "a row Unverified only in the Claude Code cell", "a row absent from the table",
        "a row named only in another cell"])
def test_the_unverified_check_reads_the_named_rows_junie_cell(tmp_path, row, findings):
    write(tmp_path, REFERENCE, *UNVERIFIED_TABLE)

    assert scan_row_unverified(str(tmp_path), row) == findings


# --- audit tests (#1309, #2499) -----------------------------------------------

OPEN_REPORT = "Open a report in the browser"
REPORT_ROW = "| %s | `xdg-open`. | Unverified. |" % OPEN_REPORT


def test_the_report_fallback_flags_a_reference_with_neither_the_row_nor_the_subsection(tmp_path):
    write(tmp_path, REFERENCE, *TABLE, "| Ask | `AskUserQuestion`. | `ask_user`. |", "",
          "## Fallbacks", "", "### Ask", "", "Ask.")

    assert scan_capability_fallback(str(tmp_path), OPEN_REPORT) == [
        REFERENCE + ": no row for " + OPEN_REPORT,
        REFERENCE + ": no fallback for " + OPEN_REPORT]


def test_the_report_fallback_accepts_a_reference_with_the_row_and_any_subsection(tmp_path):
    write(tmp_path, REFERENCE, *TABLE, REPORT_ROW, "", "## Fallbacks", "", "### " + OPEN_REPORT,
          "", "Say where the file is.")

    assert scan_capability_fallback(str(tmp_path), OPEN_REPORT) == []


def test_the_fallback_rules_type_hints_resolve():
    hints = typing.get_type_hints(scan_capability_fallback)

    assert hints["tokens"] == typing.Tuple[str, str]


# --- the reference not read (#7084) -------------------------------------------

# A rule over the reference, the arguments it is called with, and what it
# leaves unchecked in a reference that cannot be read.
REFERENCE_RULES = [
    pytest.param(scan_capability_fallback, (OPEN_REPORT,),
                 "its Open a report in the browser row and fallback", id="fallback"),
    pytest.param(scan_agent_settings_section, (),
                 "its ## Agent settings section and Start a fresh subagent row",
                 id="agent settings"),
    pytest.param(scan_capability_table, (), "its capability table", id="table"),
    pytest.param(scan_row_unverified, ("Run a long command",),
                 "its Run a long command row", id="unverified row")]


@pytest.mark.parametrize("rule, args, what", REFERENCE_RULES)
def test_a_missing_reference_draws_its_missing_line_alone(tmp_path, rule, args, what):
    assert rule(str(tmp_path), *args) == [REFERENCE + ": missing"]


@pytest.mark.parametrize("rule, args, what", REFERENCE_RULES)
def test_an_unreadable_reference_draws_its_unread_line_alone(
        tmp_path, monkeypatch, rule, args, what):
    unreadable(monkeypatch, str(write(tmp_path, REFERENCE, "| Bare | |")))

    assert rule(str(tmp_path), *args) == [
        "%s: could not be read, so %s is unchecked" % (REFERENCE, what)]


# --- subagent pool (#3118) ----------------------------------------------------

POOL_ROW = "| Run a subagent pool | Background. | None. **Fallback**. |"
QUICK = "skills/orch-quick-autopilot/SKILL.md"
CODE = "skills/orch-audit-code/SKILL.md"
DOCS = "skills/orch-audit-docs/SKILL.md"
TESTS = "skills/orch-audit-tests/SKILL.md"


def pool_sites(root, quick, code, docs, tests):
    """The four pool sites under <root>, each step's body as given: quick
    autopilot's step 3, the code and docs audits' step 3 and the test audit's
    step 4."""
    write(root, QUICK, "# A", "", "## 3. Run one agent per issue", "", quick, "",
          "## 4. Summarise")
    write(root, CODE, "# A", "", "## 3. Hunt", "", *code, "", "## 4. Rank")
    write(root, DOCS, "# A", "", "## 3. Hunt  ", "", docs, "", "## 4. Rank")
    write(root, TESTS, "# A", "", "## 4. Hunt", "", tests, "", "## 5. Rank")


def test_the_pool_check_flags_a_reference_with_no_pool_row_or_fallback_and_sites_not_naming_it(
        tmp_path):
    write(tmp_path, REFERENCE, *TABLE, "| Ask | `AskUserQuestion`. | `ask_user`. |", "",
          "## Fallbacks", "", "### Ask", "", "Ask.")
    pool_sites(tmp_path, "Start them.", ("Start them.",), "Start them.", "Start them.")

    assert scan_subagent_pool(str(tmp_path)) == [
        "docs/host-capabilities.md: no row for Run a subagent pool",
        "docs/host-capabilities.md: no fallback for Run a subagent pool",
        "skills/orch-quick-autopilot/SKILL.md: the Run one agent per issue step does not name"
        " Run a subagent pool",
        "skills/orch-audit-code/SKILL.md: the Hunt step does not name Run a subagent pool",
        "skills/orch-audit-docs/SKILL.md: the Hunt step does not name Run a subagent pool",
        "skills/orch-audit-tests/SKILL.md: the Hunt step does not name Run a subagent pool"]


def conforming_pool(root):
    """A reference with the pool row and its fallback subsection, and four
    sites naming the capability, one wrapped."""
    write(root, REFERENCE, *TABLE, POOL_ROW, "", "## Fallbacks", "", "### Run a subagent pool", "",
          "Start them a few at a time.")
    pool_sites(root, "Host capability *Run a subagent pool*, at most 4.",
               ("Host capability *Run a", "subagent pool*."), "Run a subagent pool.",
               "Run a subagent pool.")


def test_the_pool_check_accepts_a_conforming_reference_and_four_conforming_sites(tmp_path):
    conforming_pool(tmp_path)

    assert scan_subagent_pool(str(tmp_path)) == []


def test_the_pool_check_flags_a_capability_named_outside_the_hunt_step(tmp_path):
    conforming_pool(tmp_path)
    write(tmp_path, DOCS, "# A", "", "Run a subagent pool.", "", "## 3. Hunt", "",
          "Start them.", "", "## 4. Rank")

    assert scan_subagent_pool(str(tmp_path)) == [
        "skills/orch-audit-docs/SKILL.md: the Hunt step does not name Run a subagent pool"]


def test_the_pool_check_flags_a_site_whose_step_heading_is_missing(tmp_path):
    conforming_pool(tmp_path)
    write(tmp_path, CODE, "# A", "", "## Hunt", "", "Run a subagent pool.")

    assert scan_subagent_pool(str(tmp_path)) == [
        "skills/orch-audit-code/SKILL.md: the Hunt step does not name Run a subagent pool"]


def test_the_pool_check_flags_a_missing_pool_site_skill(tmp_path):
    conforming_pool(tmp_path)
    (tmp_path / TESTS).unlink()

    assert scan_subagent_pool(str(tmp_path)) == ["skills/orch-audit-tests/SKILL.md: missing"]


def test_the_pool_check_gives_a_missing_reference_one_line_and_still_judges_the_sites(tmp_path):
    conforming_pool(tmp_path)
    (tmp_path / REFERENCE).unlink()
    write(tmp_path, CODE, "# A")

    assert scan_subagent_pool(str(tmp_path)) == [
        "docs/host-capabilities.md: missing",
        "skills/orch-audit-code/SKILL.md: the Hunt step does not name Run a subagent pool"]


def test_the_pool_check_gives_an_unreadable_reference_one_line_and_still_judges_the_sites(
        tmp_path, monkeypatch):
    conforming_pool(tmp_path)
    unreadable(monkeypatch, str(tmp_path / REFERENCE))
    write(tmp_path, CODE, "# A")

    assert scan_subagent_pool(str(tmp_path)) == [
        "docs/host-capabilities.md: could not be read, so its Run a subagent pool row and fallback"
        " is unchecked",
        "skills/orch-audit-code/SKILL.md: the Hunt step does not name Run a subagent pool"]


# Each pool site's skill and the step the rule reads it for.
POOL_STEPS = ((QUICK, "Run one agent per issue"), (CODE, "Hunt"), (DOCS, "Hunt"),
              (TESTS, "Hunt"))
POOL_SKILLS = tuple(skill for skill, _ in POOL_STEPS)


@pytest.mark.parametrize("unread", POOL_SKILLS)
def test_the_pool_check_reports_an_unreadable_pool_site_skill_alone_in_its_place(
        tmp_path, monkeypatch, unread):
    conforming_pool(tmp_path)
    pool_sites(tmp_path, "Start them.", ("Start them.",), "Start them.", "Start them.")
    unreadable(monkeypatch, str(tmp_path / unread))

    assert scan_subagent_pool(str(tmp_path)) == [
        skill + (": could not be read, so its %s step is unchecked" if skill == unread
                 else ": the %s step does not name Run a subagent pool") % step
        for skill, step in POOL_STEPS]


@pytest.mark.parametrize("binary", POOL_SKILLS)
def test_the_pool_check_accepts_a_pool_site_skill_holding_a_nul_byte_as_it_does_without_it(
        tmp_path, binary):
    conforming_pool(tmp_path)
    append_nul_line(tmp_path / binary)

    assert scan_subagent_pool(str(tmp_path)) == []


@pytest.mark.parametrize("empty, step", POOL_STEPS)
def test_the_pool_check_judges_an_empty_pool_site_skill_as_not_naming_the_pool(
        tmp_path, empty, step):
    conforming_pool(tmp_path)
    write(tmp_path, empty)

    assert scan_subagent_pool(str(tmp_path)) == [
        "%s: the %s step does not name Run a subagent pool" % (empty, step)]


# --- defined agent (#4647) ----------------------------------------------------

FRESH_ROW = "| Start a fresh subagent | Agent tool. | General. |"


def fresh_fallback(root, *body):
    """A reference with the Start a fresh subagent row and its fallback
    subsection, its body the lines given."""
    write(root, REFERENCE, *TABLE, FRESH_ROW, "", "## Fallbacks", "", "### Start a fresh subagent",
          "", *body)


def scan_defined_agent(root):
    """The registry's defined-agent check: the Start a fresh subagent fallback
    scanned for its defined-agent tokens."""
    return scan_capability_fallback(root, capabilities.FRESH_SUBAGENT,
                                    *capabilities.DEFINED_AGENT_TOKENS)


def test_the_defined_agent_check_accepts_a_fallback_naming_both_tokens_wrapped(tmp_path):
    fresh_fallback(tmp_path, "1. **The defined agent**, from `orch.sh agent", "definition <agent>`.",
                   "2. **A fresh general-purpose agent.**")

    assert scan_defined_agent(str(tmp_path)) == []


def test_the_defined_agent_check_flags_a_fallback_naming_neither_token(tmp_path):
    fresh_fallback(tmp_path, "1. **A fresh general-purpose agent.**")

    assert scan_defined_agent(str(tmp_path)) == [
        "docs/host-capabilities.md: the fallback for Start a fresh subagent names no defined"
        " agent",
        "docs/host-capabilities.md: the fallback for Start a fresh subagent names no orch.sh agent"
        " definition"]


def test_the_defined_agent_check_flags_a_reference_with_no_row_or_fallback_once_each(tmp_path):
    write(tmp_path, REFERENCE, *TABLE, "| Ask | `AskUserQuestion`. | `ask_user`. |", "",
          "## Fallbacks", "", "### Ask", "", "Ask.")

    assert scan_defined_agent(str(tmp_path)) == [
        "docs/host-capabilities.md: no row for Start a fresh subagent",
        "docs/host-capabilities.md: no fallback for Start a fresh subagent"]
