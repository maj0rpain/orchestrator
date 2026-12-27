"""Handoff validation: the rule over a text (handoff_report, judged by a
HandoffRule, those that turn on the flow state built by handoff_rule), and
the path form handoff_read_checked, across plain and autopilot handoffs."""
from __future__ import annotations

import pytest

from conftest import died_of, unreadable
from orch.handoff import HandoffRule, handoff_read_checked, handoff_report, handoff_rule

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
# The rule of a flow started today, outside and in an autopilot session.
PLAIN = HandoffRule(host_fallbacks=True, autopilot_block=False)
AUTOPILOT = HandoffRule(host_fallbacks=True, autopilot_block=True)
UNKNOWN = "orch: unknown handoff file: notes.md\n"


# --- the report over a text -------------------------------------------------------


@pytest.mark.parametrize("name, text, rule, expected, status", [
    ("03-implement.md", IMPL_VALID, PLAIN,
     ["ok ## PR", "ok ## Spec issue", "ok ## Base SHA", "ok ## Deviations",
      "ok ## Verification", "ok ## Host fallbacks"], 0),
    ("01-plan.md", PLAN_BASE, PLAIN, PLAN_OK, 0),
    ("02-spec.md", "# Spec\n\n## Spec issues\n\n#7\n\n## Host fallbacks\n\nNone.\n", PLAIN,
     ["FAIL missing section: ## Spec issue", "ok ## Host fallbacks"], 1),
    ("02-spec.md", "# Spec\n\n## Spec issue\n\n   \n\t\n## Host fallbacks\n\nNone.\n", PLAIN,
     ["FAIL empty section: ## Spec issue", "ok ## Host fallbacks"], 1),
    ("02-spec.md", FENCED_SPEC, PLAIN,
     ["ok ## Spec issue", "FAIL missing section: ## Host fallbacks"], 1),
    ("02-spec.md", "", PLAIN,
     ["FAIL missing section: ## Spec issue", "FAIL missing section: ## Host fallbacks"], 1),
    ("03-implement.md", IMPL_VALID, AUTOPILOT,
     ["ok ## PR", "ok ## Spec issue", "ok ## Base SHA", "ok ## Deviations",
      "ok ## Verification", "ok ## Host fallbacks"], 0),
    ("02-spec.md", "# Spec\n\n## Spec issue\n\n#7\n\n## Host fallbacks\n\nNone.\n\n"
     "## Spec issue\n\n#8\n", PLAIN,
     ["FAIL repeated section: ## Spec issue", "ok ## Host fallbacks"], 1),
    ("02-spec.md", "# Spec\n\n## Spec issue\n\n## Spec issue\n\n## Host fallbacks\n\nNone.\n", PLAIN,
     ["FAIL repeated section: ## Spec issue", "ok ## Host fallbacks"], 1),
    ("01-plan.md", PLAN_BASE + "\n## Suggested skills\n\n- tdd\n\n## Suggested skills\n\n- tdd\n",
     PLAIN, PLAN_OK, 0),
    ("01-plan.md", PLAN_BASE + "\n## Autopilot\n\nRounds: 3\n\n## Autopilot\n\nBudget: 4\n",
     PLAIN, PLAN_OK, 0),
], ids=["valid-implement", "plan-outside-autopilot", "missing-section", "empty-section",
        "fenced-heading", "empty-handoff", "autopilot-block-on-another-handoff",
        "repeated-section", "repeated-empty-section", "repeated-section-not-required",
        "two-blocks-not-required"])
def test_a_handoff_reports_its_expected_lines_and_status(name, text, rule, expected, status):
    assert handoff_report(text, name, rule) == (expected, status)


@pytest.mark.parametrize("state, expected, status", [
    (None, ["ok ## Spec issue", "FAIL missing section: ## Host fallbacks"], 1),
    ({"host_fallbacks": "true"},
     ["ok ## Spec issue", "FAIL missing section: ## Host fallbacks"], 1),
    ({"host_fallbacks": "false"}, ["ok ## Spec issue"], 0),
], ids=["no-state", "host-fallbacks-required", "host-fallbacks-not-required"])
def test_the_flow_state_says_whether_host_fallbacks_is_required(state, expected, status):
    rule = handoff_rule(state, autopilot_block=False)

    assert handoff_report("# Spec\n\n## Spec issue\n\n#7\n", "02-spec.md", rule) == (
        expected, status)


@pytest.mark.parametrize("tail, tail_lines, status", [
    ("\n## Autopilot\n\nRounds:   3  \nBudget:\t12\n", ["ok ## Autopilot"], 0),
    ("", ["FAIL missing section: ## Autopilot"], 1),
    ("\n## Autopilot\n\nRounds:\nbudget: 4\n", [
        'FAIL ## Autopilot has no Rounds line (want "Rounds: <n>")',
        'FAIL ## Autopilot has no Budget line (want "Budget: <n>")',
    ], 1),
    ("\n## Autopilot\n\nRounds: three\nBudget: 0\n", [
        "FAIL ## Autopilot Rounds is three - it must be a whole number of 1 or more",
        "FAIL ## Autopilot Budget is 0 - it must be a whole number of 1 or more",
    ], 1),
    ("\n## Autopilot\n\nRounds: 3\nBudget: 4\nBudget: 5\nRounds: 6\n", [
        "FAIL ## Autopilot repeats its Rounds line",
        "FAIL ## Autopilot repeats its Budget line",
    ], 1),
    ("\n## Autopilot\n\nRounds: 3\n\n## Autopilot\n\nBudget: 4\n",
     ["FAIL repeated section: ## Autopilot"], 1),
    ("\n## Autopilot\n\nRounds: 3\nBudget: 4\nBudget: 5\n\n## Autopilot\n\nRounds: 6\n",
     ["FAIL repeated section: ## Autopilot"], 1),
], ids=["good", "missing", "no-lines", "non-numeric", "repeated-lines",
        "two-blocks-keys-split", "two-blocks-keys-repeated"])
def test_an_autopilot_plan_reports_its_autopilot_block(tail, tail_lines, status):
    assert handoff_report(PLAN_BASE + tail, "01-plan.md", AUTOPILOT) == (
        PLAN_OK + tail_lines, status)


EMPTY_PLAN = PLAN_BASE.replace("Standard library only.", "  \t")


@pytest.mark.parametrize("text, rule, expected, status", [
    (PLAN_BASE, PLAIN, PLAN_OK, 0),
    (PLAN_BASE + "\n## Autopilot\n\nRounds: 3\nBudget: 12\n", AUTOPILOT,
     PLAN_OK + ["ok ## Autopilot"], 0),
    (EMPTY_PLAN, PLAIN, PLAN_OK[:2] + ["FAIL empty section: ## Constraints"] + PLAN_OK[3:], 1),
], ids=["plain-plan", "autopilot-plan", "empty-section"])
def test_a_crlf_plan_reports_the_lines_and_status_of_its_lf_twin(text, rule, expected, status):
    assert handoff_report(text.replace("\n", "\r\n"), "01-plan.md", rule) == (expected, status)


def test_a_text_under_an_unknown_handoff_name_dies_naming_it(capsys):
    assert died_of(capsys, lambda: handoff_report(IMPL_VALID, "notes.md", PLAIN)) == (
        1, "", UNKNOWN)


# --- the path form ----------------------------------------------------------------


@pytest.mark.parametrize("name, text, status", [
    ("03-implement.md", IMPL_VALID, 0),
    ("03-implement.md", IMPL_VALID.replace("\n", "\r\n"), 0),
    ("02-spec.md", FENCED_SPEC, 1),
], ids=["valid", "valid-crlf", "invalid"])
def test_the_path_form_answers_the_text_it_checked(tmp_path, name, text, status):
    path = tmp_path / "draft.md"
    path.write_bytes(text.encode())

    assert handoff_read_checked(str(path), name, PLAIN) == (status, text)


@pytest.mark.parametrize("name, text, show_ok, out", [
    ("02-spec.md", FENCED_SPEC, False, "FAIL  missing section: ## Host fallbacks\n"),
    ("02-spec.md", FENCED_SPEC, True,
     "ok    ## Spec issue\nFAIL  missing section: ## Host fallbacks\n"),
    ("03-implement.md", IMPL_VALID, False, ""),
], ids=["fail-lines-alone", "ok-lines-shown", "valid"])
def test_the_path_form_relays_the_report_aligned(tmp_path, capsys, name, text, show_ok, out):
    path = tmp_path / name
    path.write_text(text)

    handoff_read_checked(str(path), name, PLAIN, show_ok=show_ok)

    assert capsys.readouterr() == (out, "")


@pytest.mark.parametrize("name", ["02-spec.md", "notes.md"], ids=["known-name", "unknown-name"])
def test_a_missing_file_is_one_fail_line_and_status_2_whatever_its_name(tmp_path, capsys, name):
    missing = tmp_path / name

    answer = handoff_read_checked(str(missing), name, PLAIN)

    assert (capsys.readouterr(), answer) == (
        ("FAIL  handoff not found: %s\n" % missing, ""), (2, None))


def test_an_unreadable_file_is_one_fail_line_and_status_2(tmp_path, capsys, monkeypatch):
    spec = tmp_path / "02-spec.md"
    spec.write_text(FENCED_SPEC)
    unreadable(monkeypatch, str(spec))

    answer = handoff_read_checked(str(spec), "02-spec.md", PLAIN)

    assert (capsys.readouterr(), answer) == (("FAIL  could not read %s\n" % spec, ""), (2, None))


def test_an_unknown_handoff_name_dies_before_its_file_is_read(tmp_path, capsys, monkeypatch):
    notes = tmp_path / "notes.md"
    notes.write_text(IMPL_VALID)
    unreadable(monkeypatch, str(notes))

    assert died_of(capsys, lambda: handoff_read_checked(str(notes), "notes.md", PLAIN)) == (
        1, "", UNKNOWN)
