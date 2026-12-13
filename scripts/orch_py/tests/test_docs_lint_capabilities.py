"""The docs linter's host capabilities rules, orch.docs_lint.capabilities, in
process on tmp_path roots: skills and the agents that invoke a
mattpocock-skills skill point at docs/host-capabilities.md (#127), no skill or
agent names a skill by its Claude-scoped name or hardcodes a host ask-tool
name, and the reference's table, its Agent settings section (#1359), its
Unverified Junie cells (#2003, #1986) and its fallbacks for opening a report
(#1309), running a subagent pool (#3118) and starting a fresh subagent as a
defined agent (#4647) keep their shape. Each test asserts
only what a rule returns, or what a run of their registry checks prints and
exits with."""
from __future__ import annotations

import pytest

from conftest import answered, lint_section, unreadable, write
from orch import docs_lint
from orch.docs_lint import capabilities
from orch.docs_lint.capabilities import (scan_agent_settings_section, scan_ask_tool_names,
                                         scan_capability_pointer, scan_capability_table,
                                         scan_claude_scoped_names, scan_row_unverified,
                                         scan_subagent_pool)

REFERENCE = "docs/host-capabilities.md"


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


@pytest.mark.parametrize("literal", capabilities.CLAUDE_SCOPED_PREFIXES)
def test_the_scoped_names_check_flags_each_of_its_literals_alone(tmp_path, literal):
    write(tmp_path, "skills/orch-a/SKILL.md", literal)

    assert scan_claude_scoped_names(str(tmp_path)) == [
        "skills/orch-a/SKILL.md: names a skill by its Claude-scoped name: 1:" + literal]


@pytest.mark.parametrize("literal", capabilities.ASK_TOOL_NAMES)
def test_the_ask_tool_check_flags_each_of_its_literals_alone(tmp_path, literal):
    write(tmp_path, "skills/orch-a/SKILL.md", literal)

    assert scan_ask_tool_names(str(tmp_path)) == [
        "skills/orch-a/SKILL.md:1: hardcodes host ask-tool name (use %s)" % REFERENCE]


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


def test_the_agent_settings_check_counts_a_start_a_fresh_subagent_row_inside_a_fence(tmp_path):
    write(tmp_path, REFERENCE, *TABLE, "```markdown", LINKED_ROW, "```", "",
          "## Agent settings", "", "## Fallbacks")

    assert scan_agent_settings_section(str(tmp_path)) == []


def test_the_agent_settings_check_finds_nothing_in_a_root_with_no_reference(tmp_path):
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


REPORT = ("docs/host-capabilities.md has a row for opening the report, with the Markdown"
          " fallback")
NO_REPORT_ROW = REFERENCE + ": no row for " + OPEN_REPORT
NO_REPORT_FALLBACK = REFERENCE + ": no fallback for " + OPEN_REPORT


def report_run(root, capsys):
    """(exit code, stdout, stderr) of a run of the registry's audit tests
    section, its capabilities check alone, on <root>."""
    return answered(capsys, docs_lint.main([], str(root), lint_section(
        "audit tests (#1309, #2499)", of=capabilities)))


def test_the_report_check_fails_a_table_with_no_report_row_and_a_fallback_with_no_summary(
        tmp_path, lint_env, capsys):
    root = tmp_path / "root"
    write(root, REFERENCE, *TABLE, "| Ask | `AskUserQuestion`. | `ask_user`. |", "",
          "## Fallbacks", "", "### " + OPEN_REPORT, "", "Say where the file is.")

    assert report_run(root, capsys) == (
        1, "\naudit tests (#1309, #2499)\n"
           "  FAIL " + REPORT + "\n"
           "     " + NO_REPORT_ROW + "\n"
           "  FAIL " + REPORT + "\n"
           "     " + REFERENCE + ": the fallback for " + OPEN_REPORT + " gives no Markdown"
           " summary\n"
           "\n0 passed, 2 failed\n", "")


def test_the_report_check_fails_a_report_row_with_no_fallback_subsection(
        tmp_path, lint_env, capsys):
    root = tmp_path / "root"
    write(root, REFERENCE, *TABLE, REPORT_ROW, "", "## Fallbacks", "", "### Ask", "",
          "Write a Markdown summary.")

    assert report_run(root, capsys) == (
        1, "\naudit tests (#1309, #2499)\n"
           "  FAIL " + REPORT + "\n"
           "     " + NO_REPORT_FALLBACK + "\n"
           "\n0 passed, 1 failed\n", "")


def test_the_report_check_passes_a_report_row_with_a_markdown_summary_fallback_wrapped(
        tmp_path, lint_env, capsys):
    root = tmp_path / "root"
    write(root, REFERENCE, *TABLE, REPORT_ROW, "", "## Fallbacks", "", "### " + OPEN_REPORT,
          "", "Write a Markdown", "summary in chat.")

    assert report_run(root, capsys) == (
        0, "\naudit tests (#1309, #2499)\n  ok   " + REPORT + "\n\n1 passed, 0 failed\n", "")


def test_the_report_check_fails_a_root_with_no_reference_for_its_row_and_its_fallback(
        tmp_path, lint_env, capsys):
    assert report_run(tmp_path / "root", capsys) == (
        1, "\naudit tests (#1309, #2499)\n"
           "  FAIL " + REPORT + "\n"
           "     " + NO_REPORT_ROW + "\n"
           "  FAIL " + REPORT + "\n"
           "     " + NO_REPORT_FALLBACK + "\n"
           "\n0 passed, 2 failed\n", "")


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
    """A reference with the pool row and a fallback naming foreground
    batches, wrapped, and four sites naming the capability, one wrapped."""
    write(root, REFERENCE, *TABLE, POOL_ROW, "", "## Fallbacks", "", "### Run a subagent pool", "",
          "Foreground", "batches next.")
    pool_sites(root, "Host capability *Run a subagent pool*, at most 4.",
               ("Host capability *Run a", "subagent pool*."), "Run a subagent pool.",
               "Run a subagent pool.")


def test_the_pool_check_accepts_a_conforming_reference_and_four_conforming_sites(tmp_path):
    conforming_pool(tmp_path)

    assert scan_subagent_pool(str(tmp_path)) == []


def test_the_pool_check_flags_a_pool_fallback_naming_no_foreground_batches(tmp_path):
    conforming_pool(tmp_path)
    write(tmp_path, REFERENCE, *TABLE, POOL_ROW, "", "## Fallbacks", "", "### Run a subagent pool",
          "", "One at a time.")

    assert scan_subagent_pool(str(tmp_path)) == [
        "docs/host-capabilities.md: the fallback for Run a subagent pool names no foreground"
        " batches"]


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


def test_the_pool_check_reports_a_pool_site_that_cannot_be_read_and_judges_none_of_its_step(
        tmp_path, monkeypatch):
    conforming_pool(tmp_path)
    write(tmp_path, QUICK, "# A", "", "## 3. Run one agent per issue", "", "Start them.")
    unreadable(monkeypatch, str(tmp_path / QUICK))

    assert scan_subagent_pool(str(tmp_path)) == [
        "skills/orch-quick-autopilot/SKILL.md: could not be read, so its Run one agent per issue"
        " step is unchecked"]


# --- defined agent (#4647) ----------------------------------------------------

FRESH_ROW = "| Start a fresh subagent | Agent tool. | General. |"


def fresh_fallback(root, *body):
    """A reference with the Start a fresh subagent row and its fallback
    subsection, its body the lines given."""
    write(root, REFERENCE, *TABLE, FRESH_ROW, "", "## Fallbacks", "", "### Start a fresh subagent",
          "", *body)


def scan_defined_agent(root):
    """The registry's defined-agent check: the Start a fresh subagent fallback
    scanned for its defined-agent phrases."""
    return capabilities.scan_capability_fallback(root, capabilities.FRESH_SUBAGENT,
                                                 *capabilities.DEFINED_AGENT_PHRASES)


def test_the_defined_agent_check_accepts_a_fallback_naming_both_phrases_wrapped(tmp_path):
    fresh_fallback(tmp_path, "1. **A defined agent**, from `orch.sh agent", "definition <agent>`.",
                   "2. **A fresh general-purpose agent.**")

    assert scan_defined_agent(str(tmp_path)) == []


def test_the_defined_agent_check_flags_a_fallback_naming_neither_phrase(tmp_path):
    fresh_fallback(tmp_path, "1. **A fresh general-purpose agent.**")

    assert scan_defined_agent(str(tmp_path)) == [
        "docs/host-capabilities.md: the fallback for Start a fresh subagent names no defined"
        " agent",
        "docs/host-capabilities.md: the fallback for Start a fresh subagent names no orch.sh agent"
        " definition"]


def test_the_defined_agent_check_flags_a_fallback_naming_the_tier_but_not_the_verb(tmp_path):
    fresh_fallback(tmp_path, "1. **A defined agent**, from `agent get`.")

    assert scan_defined_agent(str(tmp_path)) == [
        "docs/host-capabilities.md: the fallback for Start a fresh subagent names no orch.sh agent"
        " definition"]


def test_the_defined_agent_check_flags_a_reference_with_no_row_or_fallback_once_each(tmp_path):
    write(tmp_path, REFERENCE, *TABLE, "| Ask | `AskUserQuestion`. | `ask_user`. |", "",
          "## Fallbacks", "", "### Ask", "", "Ask.")

    assert scan_defined_agent(str(tmp_path)) == [
        "docs/host-capabilities.md: no row for Start a fresh subagent",
        "docs/host-capabilities.md: no fallback for Start a fresh subagent"]


# --- the registry's checks ----------------------------------------------------

def test_a_run_of_the_host_capabilities_checks_prints_each_ok_and_fail_under_its_header(
        tmp_path, lint_env, capsys):
    root = tmp_path / "root"
    write(root, "skills/orch-x/SKILL.md", "See docs/host-capabilities.md.",
          "Ask with `ask_user`.")
    write(root, REFERENCE, "| Capability | Claude Code | Junie CLI | Antigravity CLI |",
          "| --- | --- | --- | --- |",
          "| Start a fresh subagent | The Agent tool ([setting](#agent-settings)). | Ignored."
          " | Ignored. |",
          "| A stray stdin read in a Bash call ends instead of hanging | Ends. | **Unverified**."
          " | Ends. |",
          "| Run a long command | Foreground. | Waits. | Waits. |",
          "| %s | `xdg-open`. | Unverified. | `open`. |" % OPEN_REPORT,
          "| Run a subagent pool | Background. | Foreground. | Background. |", "",
          "## Agent settings", "", "## Fallbacks", "", "### " + OPEN_REPORT, "",
          "A Markdown summary.", "", "### Run a subagent pool", "", "Foreground batches.", "",
          "### Start a fresh subagent", "", "A defined agent, from `orch.sh agent definition`.")
    site = "Run a subagent pool, as docs/host-capabilities.md says."
    pool_sites(root, site, (site,), site, site)
    checks = lint_section("host capabilities (#127)", "start sites read the agent setting (#1359)",
                          "host capability table", "stdin guard instruction (#2003)",
                          "run a long command (#1986)", "audit tests (#1309, #2499)",
                          "subagent pool (#3118)", "defined agent (#4647)", of=capabilities)

    assert answered(capsys, docs_lint.main([], str(root), checks)) == (
        1, "\nhost capabilities (#127)\n"
           "  ok   every skill, and every agent invoking a mattpocock-skills skill, points at the"
           " reference\n"
           "  ok   no skill or agent names a skill by its Claude-scoped name\n"
           "  FAIL no skill or agent hardcodes a host ask-tool name\n"
           "     skills/orch-x/SKILL.md:2: hardcodes host ask-tool name (use"
           " docs/host-capabilities.md)\n"
           "\nstart sites read the agent setting (#1359)\n"
           "  ok   docs/host-capabilities.md has Agent settings before Fallbacks, linked from the"
           " table\n"
           "\nhost capability table\n"
           "  ok   every host capability row has every host's cell filled\n"
           "\nstdin guard instruction (#2003)\n"
           "  ok   the stdin row marks Junie Unverified\n"
           "\nrun a long command (#1986)\n"
           "  FAIL the Run a long command row marks Junie Unverified\n"
           "     docs/host-capabilities.md: Run a long command row's Junie cell not"
           " **Unverified**\n"
           "\naudit tests (#1309, #2499)\n"
           "  ok   docs/host-capabilities.md has a row for opening the report, with the Markdown"
           " fallback\n"
           "\nsubagent pool (#3118)\n"
           "  ok   the reference and each pool site name Run a subagent pool\n"
           "\ndefined agent (#4647)\n"
           "  ok   the Start a fresh subagent fallback names a defined agent and orch.sh agent"
           " definition\n"
           "\n8 passed, 2 failed\n", "")
