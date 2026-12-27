"""Handoff validation: handoff_report and handoff_check, their text forms
handoff_report_text and handoff_check_text, handoff_read_checked, and
handoff_required, across plain and autopilot handoffs."""
from __future__ import annotations

import pytest

from conftest import died_of, unreadable
from orch.handoff import (handoff_check, handoff_check_text, handoff_read_checked, handoff_report,
                          handoff_report_text, handoff_required)

PLAN_BASE = (
    "# Plan handoff\n\n"
    "## Decisions\n\nConvert the phase noun.\n\n"
    "## Rejected alternatives\n\nConvert redo first.\n\n"
    "## Constraints\n\nStandard library only.\n\n"
    "## Open assumptions\n\nNone.\n\n"
    "## Host fallbacks\n\nNone.\n"
)
PLAN_OK = [
    "ok ## Decisions", "ok ## Rejected alternatives", "ok ## Constraints",
    "ok ## Open assumptions", "ok ## Host fallbacks",
]
IMPL_VALID = (
    "# Implement handoff\n\n## PR\n\n#12\n\n## Spec issue\n\n#7\n\n"
    "## Base SHA\n\nabc1234\n\n## Deviations\n\nNone.\n\n"
    "## Verification\n\nscripts/test/all.sh - pass\n\n## Host fallbacks\n\nNone.\n"
)
FENCED_SPEC = (
    "# Spec handoff\n\n## Spec issue\n\n```md\n## Host fallbacks\n```\n\n"
    "~~~\n## Spec issue\n~~~\n"
)


# The golden handoffs, each with the lines and status it reports: plain ones,
# and plans whose `## Autopilot` block is checked.
PLAIN_GOLDENS = pytest.mark.parametrize("name, text, state, expected, status", [
    ("03-implement.md", IMPL_VALID, None,
     ["ok ## PR", "ok ## Spec issue", "ok ## Base SHA", "ok ## Deviations",
      "ok ## Verification", "ok ## Host fallbacks"], 0),
    ("01-plan.md", PLAN_BASE, None, PLAN_OK, 0),
    ("02-spec.md", "# Spec\n\n## Spec issues\n\n#7\n\n## Host fallbacks\n\nNone.\n", None,
     ["FAIL missing section: ## Spec issue", "ok ## Host fallbacks"], 1),
    ("02-spec.md", "# Spec\n\n## Spec issue\n\n   \n\t\n## Host fallbacks\n\nNone.\n", None,
     ["FAIL empty section: ## Spec issue", "ok ## Host fallbacks"], 1),
    ("02-spec.md", FENCED_SPEC, None,
     ["ok ## Spec issue", "FAIL missing section: ## Host fallbacks"], 1),
    ("02-spec.md", "# Spec\n\n## Spec issue\n\n#7\n", '{"slug":"s","host_fallbacks":false}',
     ["ok ## Spec issue"], 0),
    ("02-spec.md", "# Spec\n\n## Spec issue\n\n#7\n", '{"slug":"s","host_fallbacks":true}',
     ["ok ## Spec issue", "FAIL missing section: ## Host fallbacks"], 1),
    ("02-spec.md", "# Spec\n\n## Spec issue\n\n#7\n\n## Host fallbacks\n\nNone.\n\n"
     "## Spec issue\n\n#8\n", None,
     ["FAIL repeated section: ## Spec issue", "ok ## Host fallbacks"], 1),
    ("02-spec.md", "# Spec\n\n## Spec issue\n\n## Spec issue\n\n## Host fallbacks\n\nNone.\n", None,
     ["FAIL repeated section: ## Spec issue", "ok ## Host fallbacks"], 1),
    ("01-plan.md", PLAN_BASE + "\n## Suggested skills\n\n- tdd\n\n## Suggested skills\n\n- tdd\n",
     None, PLAN_OK, 0),
], ids=["valid-implement", "plan-outside-autopilot", "missing-section", "empty-section",
        "fenced-heading", "host-fallbacks-not-required", "host-fallbacks-required",
        "repeated-section", "repeated-empty-section", "repeated-section-not-required"])
AUTOPILOT_GOLDENS = pytest.mark.parametrize("tail, env, switch, tail_lines, status", [
    ("\n## Autopilot\n\nRounds:   3  \nBudget:\t12\n", {"ORCH_AUTOPILOT": "1"}, "",
     ["ok ## Autopilot"], 0),
    ("", {}, "autopilot", ["FAIL missing section: ## Autopilot"], 1),
    ("\n## Autopilot\n\nRounds:\nbudget: 4\n", {}, "autopilot", [
        'FAIL ## Autopilot has no Rounds line (want "Rounds: <n>")',
        'FAIL ## Autopilot has no Budget line (want "Budget: <n>")',
    ], 1),
    ("\n## Autopilot\n\nRounds: three\nBudget: 0\n", {}, "autopilot", [
        "FAIL ## Autopilot Rounds is three - it must be a whole number of 1 or more",
        "FAIL ## Autopilot Budget is 0 - it must be a whole number of 1 or more",
    ], 1),
    ("\n## Autopilot\n\nRounds: 3\nBudget: 4\nBudget: 5\nRounds: 6\n", {}, "autopilot", [
        "FAIL ## Autopilot repeats its Rounds line",
        "FAIL ## Autopilot repeats its Budget line",
    ], 1),
    ("\n## Autopilot\n\nRounds: 3\n\n## Autopilot\n\nBudget: 4\n", {}, "autopilot",
     ["FAIL repeated section: ## Autopilot"], 1),
    ("\n## Autopilot\n\nRounds: 3\nBudget: 4\nBudget: 5\n\n## Autopilot\n\nRounds: 6\n",
     {}, "autopilot", ["FAIL repeated section: ## Autopilot"], 1),
    ("\n## Autopilot\n\nRounds: 3\n\n## Autopilot\n\nBudget: 4\n", {}, "", [], 0),
], ids=["good-session", "missing", "no-lines", "non-numeric", "repeated-lines",
        "two-blocks-keys-split", "two-blocks-keys-repeated", "two-blocks-not-required"])


@PLAIN_GOLDENS
def test_a_plain_handoff_reports_its_expected_lines_and_status(
        tmp_path, name, text, state, expected, status):
    path = tmp_path / name
    path.write_text(text)
    state_path = tmp_path / "state.json"
    if state is not None:
        state_path.write_text(state)

    assert handoff_report(str(path), str(state_path), {}) == (expected, status)


@AUTOPILOT_GOLDENS
def test_an_autopilot_plan_reports_its_autopilot_block(
        tmp_path, tail, env, switch, tail_lines, status):
    plan = tmp_path / "01-plan.md"
    plan.write_text(PLAN_BASE + tail)

    assert handoff_report(str(plan), str(tmp_path / "state.json"), env, autopilot=switch) == (
        PLAN_OK + tail_lines, status)


@PLAIN_GOLDENS
def test_a_plain_handoff_s_text_reports_the_lines_and_status_of_its_file(
        tmp_path, name, text, state, expected, status):
    state_path = tmp_path / "state.json"
    if state is not None:
        state_path.write_text(state)

    assert handoff_report_text(text, str(state_path), {}, name) == (expected, status)


@AUTOPILOT_GOLDENS
def test_an_autopilot_plan_s_text_reports_its_autopilot_block(
        tmp_path, tail, env, switch, tail_lines, status):
    assert handoff_report_text(PLAN_BASE + tail, str(tmp_path / "state.json"), env, "01-plan.md",
                               autopilot=switch) == (PLAN_OK + tail_lines, status)


@pytest.mark.parametrize("name, text, show_ok, autopilot, out, status", [
    ("02-spec.md", FENCED_SPEC, "", "", "FAIL  missing section: ## Host fallbacks\n", 1),
    ("02-spec.md", FENCED_SPEC, "ok", "",
     "ok    ## Spec issue\nFAIL  missing section: ## Host fallbacks\n", 1),
    ("03-implement.md", IMPL_VALID, "", "", "", 0),
    ("01-plan.md", PLAN_BASE, "", "autopilot", "FAIL  missing section: ## Autopilot\n", 1),
], ids=["fail-lines-alone", "ok-lines-shown", "valid", "autopilot-block-required"])
def test_handoff_check_text_relays_the_text_s_report_aligned(
        tmp_path, capsys, name, text, show_ok, autopilot, out, status):
    answer = handoff_check_text(text, str(tmp_path / "state.json"), {}, name, show_ok, autopilot)

    assert (capsys.readouterr(), answer) == ((out, ""), status)


def test_a_text_under_an_unknown_handoff_name_reports_no_lines_and_fails(tmp_path, capsys):
    report = handoff_report_text(IMPL_VALID, str(tmp_path / "state.json"), {}, "notes.md")

    assert (capsys.readouterr(), report) == (
        ("", "orch: unknown handoff file: notes.md\n"), ([], 1))


def test_handoff_check_text_of_an_unknown_handoff_name_fails_without_dying(tmp_path, capsys):
    status = handoff_check_text(IMPL_VALID, str(tmp_path / "state.json"), {}, "notes.md")

    assert (capsys.readouterr(), status) == (("", "orch: unknown handoff file: notes.md\n"), 1)


EMPTY_PLAN = PLAN_BASE.replace("Standard library only.", "  \t")


@pytest.mark.parametrize("text, autopilot, expected, status", [
    (PLAN_BASE, "", PLAN_OK, 0),
    (PLAN_BASE + "\n## Autopilot\n\nRounds: 3\nBudget: 12\n", "autopilot",
     PLAN_OK + ["ok ## Autopilot"], 0),
    (EMPTY_PLAN, "", PLAN_OK[:2] + ["FAIL empty section: ## Constraints"] + PLAN_OK[3:], 1),
], ids=["plain-plan", "autopilot-plan", "empty-section"])
def test_a_crlf_plan_reports_the_lines_and_status_of_its_lf_twin(
        tmp_path, text, autopilot, expected, status):
    plan = tmp_path / "01-plan.md"
    plan.write_bytes(text.replace("\n", "\r\n").encode())

    assert handoff_report(str(plan), str(tmp_path / "state.json"), {}, autopilot=autopilot) == (
        expected, status)


def test_handoff_check_relays_an_invalid_report_as_its_fail_lines_aligned(tmp_path, capsys):
    spec = tmp_path / "02-spec.md"
    spec.write_text(FENCED_SPEC)

    status = handoff_check(str(spec), str(tmp_path / "state.json"), {})

    assert (capsys.readouterr().out, status) == ("FAIL  missing section: ## Host fallbacks\n", 1)


def test_handoff_check_of_a_missing_file_is_one_fail_line_and_status_2(tmp_path, capsys):
    missing = tmp_path / "02-spec.md"

    status = handoff_check(str(missing), str(tmp_path / "state.json"), {})

    assert (capsys.readouterr(), status) == (("FAIL  handoff not found: %s\n" % missing, ""), 2)


def test_handoff_check_of_an_empty_handoff_reports_its_missing_sections(tmp_path, capsys):
    spec = tmp_path / "02-spec.md"
    spec.write_text("")

    status = handoff_check(str(spec), str(tmp_path / "state.json"), {})

    assert (capsys.readouterr().out, status) == (
        "FAIL  missing section: ## Spec issue\nFAIL  missing section: ## Host fallbacks\n", 1)


def test_handoff_check_of_an_unknown_handoff_name_fails_without_dying(tmp_path, capsys):
    impl = tmp_path / "03-implement.md"
    impl.write_text(IMPL_VALID)

    status = handoff_check(str(impl), str(tmp_path / "state.json"), {}, name="notes.md")

    assert (capsys.readouterr(), status) == (("", "orch: unknown handoff file: notes.md\n"), 1)


def test_handoff_report_names_an_unknown_handoff_before_reading_its_file(
        tmp_path, capsys, monkeypatch):
    notes = tmp_path / "notes.md"
    notes.write_text(IMPL_VALID)
    unreadable(monkeypatch, str(notes))

    report = handoff_report(str(notes), str(tmp_path / "state.json"), {})

    assert (capsys.readouterr(), report) == (
        ("", "orch: unknown handoff file: notes.md\n"), ([], 1))


def test_handoff_check_finds_a_file_missing_before_its_name_unknown(tmp_path, capsys):
    missing = tmp_path / "notes.md"

    status = handoff_check(str(missing), str(tmp_path / "state.json"), {})

    assert (capsys.readouterr(), status) == (("FAIL  handoff not found: %s\n" % missing, ""), 2)


def test_handoff_check_of_an_unreadable_file_is_one_fail_line_and_status_2(
        tmp_path, capsys, monkeypatch):
    spec = tmp_path / "02-spec.md"
    spec.write_text(FENCED_SPEC)
    unreadable(monkeypatch, str(spec))

    status = handoff_check(str(spec), str(tmp_path / "state.json"), {})

    assert (capsys.readouterr(), status) == (("FAIL  could not read %s\n" % spec, ""), 2)


@pytest.mark.parametrize("name, text, status", [
    ("03-implement.md", IMPL_VALID, 0),
    ("02-spec.md", FENCED_SPEC, 1),
], ids=["valid", "invalid"])
def test_handoff_read_checked_answers_the_text_it_checked(tmp_path, name, text, status):
    path = tmp_path / name
    path.write_text(text)

    assert handoff_read_checked(str(path), str(tmp_path / "state.json"), {}) == (status, text)


def test_handoff_read_checked_of_a_missing_file_answers_no_text(tmp_path):
    missing = tmp_path / "02-spec.md"

    assert handoff_read_checked(str(missing), str(tmp_path / "state.json"), {}) == (2, None)


def test_handoff_read_checked_of_an_unreadable_file_answers_no_text(tmp_path, monkeypatch):
    spec = tmp_path / "02-spec.md"
    spec.write_text(FENCED_SPEC)
    unreadable(monkeypatch, str(spec))

    assert handoff_read_checked(str(spec), str(tmp_path / "state.json"), {}) == (2, None)


def test_handoff_read_checked_of_an_unknown_handoff_name_answers_no_text(tmp_path):
    impl = tmp_path / "03-implement.md"
    impl.write_text(IMPL_VALID)

    assert handoff_read_checked(str(impl), str(tmp_path / "state.json"), {},
                                name="notes.md") == (1, None)


def test_a_scratch_file_is_checked_as_the_handoff_it_is_named_for(tmp_path):
    scratch = tmp_path / "plan-draft"
    scratch.write_text(PLAN_BASE + "\n## Autopilot\n\nRounds: 3\nBudget: 12\n")

    assert handoff_report(str(scratch), str(tmp_path / "state.json"), {},
                          name="01-plan.md", autopilot="autopilot") == (
        PLAN_OK + ["ok ## Autopilot"], 0)


def test_the_required_sections_are_the_phase_table_s_then_host_fallbacks(tmp_path):
    assert handoff_required("02-spec.md", str(tmp_path / "state.json")) == [
        "## Spec issue", "## Host fallbacks"]


def test_an_unknown_handoff_file_has_no_required_sections(tmp_path, capsys):
    assert died_of(capsys, lambda: handoff_required("notes.md", str(tmp_path / "s.json"))) == (
        1, "", "orch: unknown handoff file: notes.md\n")
