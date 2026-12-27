"""The docs linter's audit rules, orch.docs_lint.audits, in process on
tmp_path roots: each audit skill's Hand off step files through audit file
--run, its Hunt step reads agent get auditor, runs audit begin and names the
area-<k>.md findings file and runs no agent sync, its Report step runs audit
report and its Rank step states its categories, and orch-audit-tests' opening
names the brief that holds the quality rule (#2485, #2528), each file missing,
unreadable, empty or holding a NUL byte included. Each test asserts only what
a rule returns."""
from __future__ import annotations

import pytest

from conftest import append_nul_line, lines, unreadable, write
from orch.docs_lint.audits import (scan_audit_hunt, scan_audit_hunt_run, scan_audit_rank_report,
                                   scan_hand_off_batch, scan_quality_rule_home)

DOCS = "skills/orch-audit-docs/SKILL.md"
CODE = "skills/orch-audit-code/SKILL.md"
TESTS = "skills/orch-audit-tests/SKILL.md"
SKILLS = (DOCS, CODE, TESTS)
NO_BATCH = ": the Hand off step does not file through audit file --run"


def write_skills(root, *texts, binary=None):
    """Each audit skill in <root> holding <texts>, the skill <binary> a line
    holding a NUL byte after them."""
    for skill in SKILLS:
        nul_line = "\0\n" if skill == binary else ""
        write(root, skill, raw=lines(*texts) + nul_line)


# --- hand off through audit file --run -----------------------------------------

def test_a_hand_off_that_files_one_finding_at_a_time_is_flagged(tmp_path):
    write(tmp_path, DOCS, "# A", "", "## 6. Hand off", "",
          'Run `audit file "<t>" --category bug --finding-file f`.')

    assert scan_hand_off_batch(str(tmp_path), DOCS) == [DOCS + NO_BATCH]


def test_a_hand_off_through_audit_file_run_is_spared(tmp_path):
    write(tmp_path, DOCS, "# A", "", "## 6. Hand off", "", "Run `audit file --run <run> 3,7`.")

    assert scan_hand_off_batch(str(tmp_path), DOCS) == []


def test_a_batch_call_outside_the_hand_off_step_is_flagged(tmp_path):
    write(tmp_path, DOCS, "# A", "", "Run `audit file --run <run> 3`.", "", "## 7. Handoff", "",
          "Nothing.")

    assert scan_hand_off_batch(str(tmp_path), DOCS) == [DOCS + NO_BATCH]


def test_a_missing_audit_skill_is_reported_missing_by_the_hand_off_rule(tmp_path):
    assert scan_hand_off_batch(str(tmp_path), DOCS) == [DOCS + ": missing"]


def test_an_unreadable_audit_skill_leaves_its_hand_off_step_unchecked(tmp_path, monkeypatch):
    unreadable(monkeypatch, str(write(tmp_path, DOCS, "# A")))

    assert scan_hand_off_batch(str(tmp_path), DOCS) == [
        DOCS + ": could not be read, so its Hand off step is unchecked"]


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


HUNT_UNREAD = ": could not be read, so its Hunt step and agent sync runs is unchecked"
SYNCING_HUNT = ("# A", "", "## 3. Hunt", "",
                'Read `agent get auditor`. Run `bash "$ORCH" agent sync`.')


@pytest.mark.parametrize("unread", SKILLS)
def test_an_unreadable_audit_skill_draws_its_hunt_unread_line_alone_at_its_place(
        tmp_path, monkeypatch, unread):
    write_skills(tmp_path, *SYNCING_HUNT)
    unreadable(monkeypatch, str(tmp_path / unread))

    assert scan_audit_hunt(str(tmp_path)) == [
        skill + (HUNT_UNREAD if skill == unread else SYNCS) for skill in SKILLS]


@pytest.mark.parametrize("binary", SKILLS)
def test_an_audit_skill_holding_a_nul_byte_draws_the_hunt_line_it_draws_without_it(
        tmp_path, binary):
    write_skills(tmp_path, *SYNCING_HUNT, binary=binary)

    assert scan_audit_hunt(str(tmp_path)) == [skill + SYNCS for skill in SKILLS]


def test_an_empty_audit_skill_is_judged_by_the_hunt_rule_as_holding_no_step(tmp_path):
    write_skills(tmp_path)

    assert scan_audit_hunt(str(tmp_path)) == [
        skill + NO_AUDITOR for skill in SKILLS]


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


HUNT_RUN_UNREAD = ": could not be read, so its Hunt step is unchecked"
AREALESS_HUNT = ("# A", "", "## 3. Hunt", "", "Run `audit begin <kind>`.")


@pytest.mark.parametrize("unread", SKILLS)
def test_an_unreadable_audit_skill_draws_its_hunt_run_unread_line_alone_at_its_place(
        tmp_path, monkeypatch, unread):
    write_skills(tmp_path, *AREALESS_HUNT)
    unreadable(monkeypatch, str(tmp_path / unread))

    assert scan_audit_hunt_run(str(tmp_path)) == [
        skill + (HUNT_RUN_UNREAD if skill == unread else NO_AREA) for skill in SKILLS]


@pytest.mark.parametrize("binary", SKILLS)
def test_an_audit_skill_holding_a_nul_byte_draws_the_hunt_run_line_it_draws_without_it(
        tmp_path, binary):
    write_skills(tmp_path, *AREALESS_HUNT, binary=binary)

    assert scan_audit_hunt_run(str(tmp_path)) == [skill + NO_AREA for skill in SKILLS]


def test_an_empty_audit_skill_is_judged_by_the_hunt_run_rule_as_holding_no_step(tmp_path):
    write_skills(tmp_path)

    assert scan_audit_hunt_run(str(tmp_path)) == [
        skill + line for skill in SKILLS for line in (NO_BEGIN, NO_AREA)]


def test_a_later_missing_audit_skill_comes_ahead_of_an_earlier_one_s_hunt_run_line(tmp_path):
    write_skills(tmp_path, *AREALESS_HUNT)
    (tmp_path / TESTS).unlink()

    assert scan_audit_hunt_run(str(tmp_path)) == [
        TESTS + ": missing", DOCS + NO_AREA, CODE + NO_AREA]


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


NO_CATEGORY = ": the Rank step does not state Category: "
RANK_REPORT_UNREAD = ": could not be read, so its Report and Rank steps is unchecked"
REPORTLESS_RANK = ("# A", "", "## 4. Rank", "", "Write `Category: documentation`,",
                   "`Category: bug` or `Category: enhancement`.", "", "## 5. Report")


@pytest.mark.parametrize("unread", SKILLS)
def test_an_unreadable_audit_skill_draws_its_rank_and_report_unread_line_alone_at_its_place(
        tmp_path, monkeypatch, unread):
    write_skills(tmp_path, *REPORTLESS_RANK)
    unreadable(monkeypatch, str(tmp_path / unread))

    assert scan_audit_rank_report(str(tmp_path)) == [
        skill + (RANK_REPORT_UNREAD if skill == unread else NO_REPORT) for skill in SKILLS]


@pytest.mark.parametrize("binary", SKILLS)
def test_an_audit_skill_holding_a_nul_byte_draws_the_rank_and_report_line_it_draws_without_it(
        tmp_path, binary):
    write_skills(tmp_path, *REPORTLESS_RANK, binary=binary)

    assert scan_audit_rank_report(str(tmp_path)) == [skill + NO_REPORT for skill in SKILLS]


def test_an_empty_audit_skill_is_judged_by_the_rank_and_report_rule_as_holding_no_step(tmp_path):
    write_skills(tmp_path)

    assert scan_audit_rank_report(str(tmp_path)) == [
        DOCS + NO_REPORT, DOCS + NO_CATEGORY + "documentation",
        CODE + NO_REPORT, CODE + NO_CATEGORY + "bug", CODE + NO_CATEGORY + "enhancement",
        TESTS + NO_REPORT, TESTS + NO_CATEGORY + "enhancement"]


def test_a_later_missing_audit_skill_comes_ahead_of_an_earlier_one_s_rank_and_report_line(tmp_path):
    write_skills(tmp_path, *REPORTLESS_RANK)
    (tmp_path / TESTS).unlink()

    assert scan_audit_rank_report(str(tmp_path)) == [
        TESTS + ": missing", DOCS + NO_REPORT, CODE + NO_REPORT]


# --- the quality rule's home (#2528) -------------------------------------------

AUDITOR = "agents/orch-test-auditor.md"
NO_BRIEF = TESTS + ": the opening does not name " + AUDITOR
NO_RULE = AUDITOR + ": the Brief section lacks **The quality rule.**"
BRIEF = ("# B", "", "## Brief", "", "**The quality rule.** Text.", "", "## Reporting rules")


def test_an_audit_tests_skill_naming_the_brief_only_in_its_hunt_step_is_flagged(tmp_path):
    write(tmp_path, TESTS, "# A", "", "Every candidate passes the rule.", "", "## 1. Scope", "",
          "## 4. Hunt", "", "Apply it per agents/orch-test-auditor.md.")
    write(tmp_path, AUDITOR, *BRIEF)

    assert scan_quality_rule_home(str(tmp_path)) == [NO_BRIEF]


def test_an_opening_naming_the_brief_wrapped_after_a_fenced_step_heading_and_a_wrapped_rule_are_spared(
        tmp_path):
    write(tmp_path, TESTS, "# A", "", "```markdown", "## 1. Example", "```", "",
          "The rule is in the brief at", "`agents/orch-test-auditor.md` (under",
          "the plugin root).", "", "## 1. Scope")
    write(tmp_path, AUDITOR, "# B", "", "## Brief", "", "**The quality", "rule.** Text.", "",
          "## Reporting rules")

    assert scan_quality_rule_home(str(tmp_path)) == []


def test_a_brief_whose_brief_section_lacks_the_quality_rule_is_flagged(tmp_path):
    write(tmp_path, TESTS, "# A", "", "Apply agents/orch-test-auditor.md.", "", "## 1. Scope")
    write(tmp_path, AUDITOR, "# B", "", "## Brief", "", "Read the tests.", "",
          "## Reporting rules", "", "**The quality rule.**")

    assert scan_quality_rule_home(str(tmp_path)) == [NO_RULE]


def test_an_absent_skill_and_brief_are_flagged_as_missing(tmp_path):
    assert scan_quality_rule_home(str(tmp_path)) == [TESTS + ": missing", AUDITOR + ": missing"]


SKILL_UNREAD = TESTS + ": could not be read, so its opening is unchecked"
AUDITOR_UNREAD = AUDITOR + ": could not be read, so its ## Brief section is unchecked"
NAMING_OPENING = ("# A", "", "Apply agents/orch-test-auditor.md.", "", "## 1. Scope")


@pytest.mark.parametrize("unread, found", [
    (TESTS, [SKILL_UNREAD, NO_RULE]),
    (AUDITOR, [NO_BRIEF, AUDITOR_UNREAD]),
])
def test_an_unreadable_skill_or_brief_draws_its_unread_line_alone_at_its_place(
        tmp_path, monkeypatch, unread, found):
    write(tmp_path, TESTS, "# A")
    write(tmp_path, AUDITOR, "# B")
    unreadable(monkeypatch, str(tmp_path / unread))

    assert scan_quality_rule_home(str(tmp_path)) == found


@pytest.mark.parametrize("binary", [TESTS, AUDITOR])
def test_a_skill_or_brief_holding_a_nul_byte_is_spared_as_it_is_without_it(tmp_path, binary):
    write(tmp_path, TESTS, *NAMING_OPENING)
    write(tmp_path, AUDITOR, *BRIEF)
    append_nul_line(tmp_path / binary)

    assert scan_quality_rule_home(str(tmp_path)) == []


def test_an_empty_skill_and_brief_are_flagged_as_naming_nothing(tmp_path):
    write(tmp_path, TESTS)
    write(tmp_path, AUDITOR)

    assert scan_quality_rule_home(str(tmp_path)) == [NO_BRIEF, NO_RULE]
