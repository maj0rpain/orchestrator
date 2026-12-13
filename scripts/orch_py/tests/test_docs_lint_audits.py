"""The docs linter's audit rules, orch.docs_lint.audits, in process on
tmp_path roots: each audit skill's Hand off step files through the batch form,
its Hunt step reads agent get auditor, runs audit begin and names the
area-<k>.md findings file and runs no agent sync, its Report step runs audit
report and its Rank step states its categories, and orch-audit-tests' opening
names the brief that holds the quality rule (#2485, #2528). Each test asserts
only what a rule returns, or what a run of their registry checks prints and
exits with."""
from __future__ import annotations

from conftest import answered, lint_section, unreadable, write
from orch import docs_lint
from orch.docs_lint import audits
from orch.docs_lint.audits import (scan_audit_hunt, scan_audit_hunt_run, scan_audit_rank_report,
                                   scan_hand_off_batch, scan_quality_rule_home)

DOCS = "skills/orch-audit-docs/SKILL.md"
CODE = "skills/orch-audit-code/SKILL.md"
TESTS = "skills/orch-audit-tests/SKILL.md"
NO_BATCH = ": the Hand off step does not file through audit file --run"


# --- hand off through the batch form -------------------------------------------

def test_a_hand_off_that_files_one_finding_at_a_time_is_flagged(tmp_path):
    write(tmp_path, DOCS, "# A", "", "## 6. Hand off", "",
          'Run `audit file "<t>" --category bug --finding-file f`.')

    assert scan_hand_off_batch(str(tmp_path), DOCS) == [DOCS + NO_BATCH]


def test_a_hand_off_through_the_batch_form_is_spared(tmp_path):
    write(tmp_path, DOCS, "# A", "", "## 6. Hand off", "", "Run `audit file --run <run> 3,7`.")

    assert scan_hand_off_batch(str(tmp_path), DOCS) == []


def test_a_batch_call_outside_the_hand_off_step_is_flagged(tmp_path):
    write(tmp_path, DOCS, "# A", "", "Run `audit file --run <run> 3`.", "", "## 7. Handoff", "",
          "Nothing.")

    assert scan_hand_off_batch(str(tmp_path), DOCS) == [DOCS + NO_BATCH]


# --- the Hunt step reads agent get auditor -------------------------------------

NO_AUDITOR = ": the Hunt step does not name agent get auditor"
SYNCS = ": runs an agent sync command"


def test_a_hunt_reading_no_auditor_an_absent_skill_and_an_agent_sync_are_flagged(tmp_path):
    write(tmp_path, DOCS, "# A", "", "## 3. Hunt", "", "Start the hunters.", "", "## 4. Rank")
    write(tmp_path, CODE, "# A", "", "## 3. Hunt", "",
          'Read `agent get auditor`. Run `bash "$ORCH" agent sync` first.', "", "## 4. Rank")

    assert scan_audit_hunt(str(tmp_path)) == [DOCS + NO_AUDITOR, CODE + SYNCS, TESTS + ": missing"]


def test_a_sentence_saying_the_skill_runs_no_agent_sync_is_allowed(tmp_path):
    write(tmp_path, CODE, "# A", "", "## 3. Hunt", "",
          "Read `agent get auditor`; this skill runs no agent sync.", "", "## 4. Rank")

    assert [line for line in scan_audit_hunt(str(tmp_path)) if CODE in line] == []


def test_a_hunt_step_at_step_4_reading_agent_get_auditor_is_spared(tmp_path):
    write(tmp_path, DOCS, "# A", "", "## 4. Hunt", "", "Read `agent get auditor`.", "",
          "## 5. Rank")

    assert [line for line in scan_audit_hunt(str(tmp_path)) if DOCS in line] == []


def test_no_hunt_heading_is_flagged_even_when_the_phrase_appears_elsewhere(tmp_path):
    write(tmp_path, DOCS, "# A", "", "Read `agent get auditor`.", "", "## 4. Huntt")

    assert DOCS + NO_AUDITOR in scan_audit_hunt(str(tmp_path))


def test_an_audit_tests_hunt_at_step_4_running_agent_sync_is_flagged(tmp_path):
    write(tmp_path, TESTS, "# A", "", "## 4. Hunt", "",
          'Read `agent get auditor`; run `bash "$ORCH" agent sync`.', "", "## 5. Rank")

    assert TESTS + SYNCS in scan_audit_hunt(str(tmp_path))


def test_a_hunt_skill_that_cannot_be_read_is_reported_and_its_hunt_and_syncs_unjudged(
        tmp_path, monkeypatch):
    for skill in (DOCS, CODE, TESTS):
        write(tmp_path, skill, "# A", "", "## 3. Hunt", "", "Read `agent get auditor`.", "",
              "## 4. Rank")
    unreadable(monkeypatch, str(tmp_path / CODE))

    assert scan_audit_hunt(str(tmp_path)) == [
        CODE + ": could not be read, so its Hunt step and agent sync runs is unchecked"]


# --- the Hunt step runs audit begin and names area-<k>.md (ADR-0064) -----------

NO_BEGIN = ": the Hunt step does not name audit begin"
NO_AREA = ": the Hunt step does not name the area-<k>.md findings file"


def test_a_hunt_without_audit_begin_or_area_k_inside_it_is_flagged_and_one_naming_both_spared(
        tmp_path):
    write(tmp_path, DOCS, "# A", "", "## 3. Hunt", "",
          "Run `audit begin docs`; each hunter writes `area-<k>.md`.", "", "## 4. Rank")
    write(tmp_path, CODE, "# A", "", "## 3. Hunt", "", "Each hunter writes `area-<k>.md`.", "",
          "## 4. Rank")
    write(tmp_path, TESTS, "# A", "", "Run `audit begin tests`; write `area-<k>.md`.", "",
          "## 4. Hunt", "", "Start the hunters.", "", "## 5. Rank")

    assert scan_audit_hunt_run(str(tmp_path)) == [CODE + NO_BEGIN, TESTS + NO_BEGIN,
                                                  TESTS + NO_AREA]


def test_absent_audit_skills_are_flagged_as_missing_before_the_present_ones(tmp_path):
    write(tmp_path, CODE, "# A", "", "## 3. Hunt", "", "Run `audit begin code`; write",
          "`area-<k>.md`.")

    assert scan_audit_hunt_run(str(tmp_path)) == [DOCS + ": missing", TESTS + ": missing"]


def test_a_hunt_run_skill_that_cannot_be_read_is_reported_and_its_hunt_unjudged(
        tmp_path, monkeypatch):
    for skill in (DOCS, CODE, TESTS):
        write(tmp_path, skill, "# A", "", "## 3. Hunt", "",
              "Run `audit begin`; each hunter writes `area-<k>.md`.", "", "## 4. Rank")
    unreadable(monkeypatch, str(tmp_path / TESTS))

    assert scan_audit_hunt_run(str(tmp_path)) == [
        TESTS + ": could not be read, so its Hunt step is unchecked"]


# --- the Report step runs audit report and the Rank step states its categories -

NO_REPORT = ": the Report step does not run audit report"


def test_a_report_without_audit_report_and_a_rank_missing_a_category_are_flagged(tmp_path):
    write(tmp_path, DOCS, "# A", "", "## 4. Rank", "", "Write `Category: documentation`.", "",
          "## 5. Report", "", "Run `audit report`.", "", "## 6. Hand off")
    write(tmp_path, CODE, "# A", "", "## 4. Rank", "", "Write `Category: bug`.", "",
          "## 5. Report", "", "Write the HTML.", "", "## 6. Hand off")
    write(tmp_path, TESTS, "# A", "", "Run `audit report`; `Category: enhancement`.", "",
          "## 5. Rank", "", "Rank.", "", "## 6. Report", "", "Open it.", "", "## 7. Hand off")

    assert scan_audit_rank_report(str(tmp_path)) == [
        CODE + NO_REPORT, CODE + ": the Rank step does not state Category: enhancement",
        TESTS + NO_REPORT, TESTS + ": the Rank step does not state Category: enhancement"]


def test_a_rank_and_report_skill_that_cannot_be_read_is_reported_and_its_steps_unjudged(
        tmp_path, monkeypatch):
    for skill in (DOCS, CODE, TESTS):
        write(tmp_path, skill, "# A", "", "## 4. Rank", "",
              "Write `Category: documentation`, `Category: bug`, `Category: enhancement`.", "",
              "## 5. Report", "", "Run `audit report`.", "", "## 6. Hand off")
    unreadable(monkeypatch, str(tmp_path / DOCS))

    assert scan_audit_rank_report(str(tmp_path)) == [
        DOCS + ": could not be read, so its Report and Rank steps is unchecked"]


# --- the quality rule's home (#2528) -------------------------------------------

AUDITOR = "agents/orch-test-auditor.md"
NO_BRIEF = TESTS + ": the opening does not name " + AUDITOR
NO_RULE = AUDITOR + ": the Brief section lacks **The quality rule.**"
BRIEF = ("# B", "", "## Brief", "", "**The quality rule.** Text.", "", "## Reporting rules")


def test_an_audit_tests_opening_naming_no_brief_is_flagged(tmp_path):
    write(tmp_path, TESTS, "# A", "", "Every candidate passes the rule.", "", "## 1. Scope", "",
          "## 4. Hunt", "", "Check again.")
    write(tmp_path, AUDITOR, *BRIEF)

    assert scan_quality_rule_home(str(tmp_path)) == [NO_BRIEF]


def test_an_audit_tests_skill_naming_the_brief_only_in_its_hunt_step_is_flagged(tmp_path):
    write(tmp_path, TESTS, "# A", "", "Every candidate passes the rule.", "", "## 1. Scope", "",
          "## 4. Hunt", "", "Apply it per agents/orch-test-auditor.md.")
    write(tmp_path, AUDITOR, *BRIEF)

    assert scan_quality_rule_home(str(tmp_path)) == [NO_BRIEF]


def test_an_opening_naming_the_brief_wrapped_and_a_brief_holding_the_rule_wrapped_are_spared(
        tmp_path):
    write(tmp_path, TESTS, "# A", "", "The rule is in the brief at",
          "`agents/orch-test-auditor.md` (under", "the plugin root).", "", "## 1. Scope")
    write(tmp_path, AUDITOR, "# B", "", "## Brief", "", "**The quality", "rule.** Text.", "",
          "## Reporting rules")

    assert scan_quality_rule_home(str(tmp_path)) == []


def test_an_opening_naming_the_brief_after_a_fenced_step_heading_is_spared(tmp_path):
    write(tmp_path, TESTS, "# A", "", "```markdown", "## 1. Example", "```", "",
          "Apply agents/orch-test-auditor.md.", "", "## 1. Scope")
    write(tmp_path, AUDITOR, *BRIEF)

    assert scan_quality_rule_home(str(tmp_path)) == []


def test_an_opening_naming_the_brief_on_the_line_before_the_first_step_heading_is_spared(
        tmp_path):
    write(tmp_path, TESTS, "# A", "", "Apply agents/orch-test-auditor.md.", "## 1. Scope")
    write(tmp_path, AUDITOR, *BRIEF)

    assert scan_quality_rule_home(str(tmp_path)) == []


def test_a_skill_naming_the_brief_only_on_its_first_step_heading_is_flagged(tmp_path):
    write(tmp_path, TESTS, "# A", "", "Every candidate passes the rule.", "",
          "## 1. Scope agents/orch-test-auditor.md", "", "Scope it.")
    write(tmp_path, AUDITOR, *BRIEF)

    assert scan_quality_rule_home(str(tmp_path)) == [NO_BRIEF]


def test_a_skill_with_no_step_heading_naming_the_brief_only_on_its_last_line_is_spared(
        tmp_path):
    write(tmp_path, TESTS, "# A", "", "Every candidate passes the rule.",
          "Apply agents/orch-test-auditor.md.")
    write(tmp_path, AUDITOR, *BRIEF)

    assert scan_quality_rule_home(str(tmp_path)) == []


def test_a_brief_whose_brief_section_lacks_the_quality_rule_is_flagged(tmp_path):
    write(tmp_path, TESTS, "# A", "", "Apply agents/orch-test-auditor.md.", "", "## 1. Scope")
    write(tmp_path, AUDITOR, "# B", "", "## Brief", "", "Read the tests.", "",
          "## Reporting rules", "", "**The quality rule.**")

    assert scan_quality_rule_home(str(tmp_path)) == [NO_RULE]


def test_an_audit_tests_skill_that_cannot_be_read_is_reported_and_its_opening_unjudged(
        tmp_path, monkeypatch):
    skill = write(tmp_path, TESTS, "# A", "", "Apply agents/orch-test-auditor.md.", "",
                  "## 1. Scope")
    write(tmp_path, AUDITOR, *BRIEF)
    unreadable(monkeypatch, str(skill))

    assert scan_quality_rule_home(str(tmp_path)) == [
        TESTS + ": could not be read, so its opening is unchecked"]


def test_a_test_auditor_brief_that_cannot_be_read_is_reported_and_its_brief_unjudged(
        tmp_path, monkeypatch):
    write(tmp_path, TESTS, "# A", "", "Apply agents/orch-test-auditor.md.", "", "## 1. Scope")
    brief = write(tmp_path, AUDITOR, *BRIEF)
    unreadable(monkeypatch, str(brief))

    assert scan_quality_rule_home(str(tmp_path)) == [
        AUDITOR + ": could not be read, so its ## Brief section is unchecked"]


def test_an_absent_skill_and_brief_are_flagged_as_missing(tmp_path):
    assert scan_quality_rule_home(str(tmp_path)) == [TESTS + ": missing", AUDITOR + ": missing"]


# --- the registry's audit docs checks -------------------------------------------

def test_the_audit_docs_checks_run_under_their_header_in_order(lint_env, capsys, tmp_path):
    write(tmp_path, DOCS, "# A", "", "## 3. Hunt", "",
          "Run `audit begin docs`; read `agent get auditor`; write `area-<k>.md`.", "",
          "## 4. Rank", "", "Write `Category: documentation`.", "", "## 5. Report", "",
          "Run `audit report`.", "", "## 6. Hand off", "", "Run `audit file --run <run> 3`.")
    write(tmp_path, CODE, "# A", "", "## 3. Hunt", "",
          "Run `audit begin code`; read `agent get auditor`; write `area-<k>.md`.", "",
          "## 4. Rank", "", "Write `Category: bug` and `Category: enhancement`.", "",
          "## 5. Report", "", "Run `audit report`.", "", "## 6. Hand off", "",
          "Run `audit file --run <run> 3`.")
    write(tmp_path, TESTS, "# A", "", "Apply agents/orch-test-auditor.md.", "", "## 4. Hunt", "",
          "Run `audit begin tests`; read `agent get auditor`; write `area-<k>.md`.", "",
          "## 5. Rank", "", "Write `Category: enhancement`.", "", "## 6. Report", "",
          "Run `audit report`.", "", "## 7. Hand off", "", "File them one by one.")
    write(tmp_path, AUDITOR, *BRIEF)
    checks = lint_section("audit docs (#2485)", of=audits)

    assert answered(capsys, docs_lint.main([], str(tmp_path), checks)) == (
        1, "\naudit docs (#2485)\n"
           "  ok   orch-audit-docs hands off through audit file --run\n"
           "  ok   each audit skill's Hunt step reads agent get auditor and runs no agent sync\n"
           "  ok   each audit skill's Hunt step runs audit begin and names area-<k>.md\n"
           "  ok   each audit skill's Report runs audit report and its Rank states the category\n"
           "  ok   orch-audit-tests names the brief that holds the quality rule\n"
           "  ok   orch-audit-code hands off through audit file --run\n"
           "  FAIL orch-audit-tests hands off through audit file --run\n"
           "     " + TESTS + NO_BATCH + "\n"
           "\n6 passed, 1 failed\n", "")
