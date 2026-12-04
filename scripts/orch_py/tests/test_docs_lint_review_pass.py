"""The docs linter's review loop and review pass rules,
orch.docs_lint.review_pass, in process on tmp_path roots: the pass is defined
once and quick implementation runs it (#342), a standalone pass reads earlier
declines and both reviewer prompts are the seven variables (#418, #1532), a
standalone pass takes --no-smells (#419, #4524), the test-cost paragraph and
smells sit where they belong (#1307), the pass lives in its own skill
(#1138), and the three homes of the spec-named tests rule name Testing
Decisions (#4516). Each test asserts only what a rule returns, or what a run
of their registry checks prints and exits with."""
from __future__ import annotations

from conftest import answered, lint_section, write
from orch import docs_lint
from orch.docs_lint import review_pass
from orch.docs_lint.review_pass import (scan_cheapest_test, scan_previously_declined,
                                        scan_review_loop_prompt, scan_review_loop_sheds_pass,
                                        scan_review_pass, scan_review_pass_callers,
                                        scan_review_pass_self_contained, scan_spec_named_tests,
                                        scan_standalone_smells, scan_test_cost_smells)

PASS = "skills/orch-review-pass/SKILL.md"
QUICK = "skills/orch-quick-implement/SKILL.md"
REVIEW = "skills/orch-review/SKILL.md"
STANDARDS = "agents/orch-reviewer-standards.md"
SYNC = "skills/orch-sync/SKILL.md"
TRIAGE = "skills/orch-review/triage.md"
COMMAND = "commands/review-pass.md"
PASS_PROMPT = ("Base SHA: <base SHA>", "Spec issue: #<issue>", "Iteration: <NN>",
               "Report path: <prefix>-<standards|spec>.md", "orch.sh: <the path ORCH holds>")
LOOP_PROMPT = ("Base SHA: <this iteration's base SHA>", "Spec issue: #<spec issue>",
               "Iteration: <NN>", "Report path: <report path>", "orch.sh: <the path ORCH holds>",
               "Known items: <the iteration-NN-known.md step 3 of The iteration built>")
STANDARDS_LINE = "Standards: <the line review standards printed>"
DECLINES = ("## Standalone review pass", "", "Run `orch.sh pr comments <file>`; list **Previously",
            "declined**.")


def pass_with_prompt(root, *prompt, rest=DECLINES):
    """Writes orch-review-pass with <prompt> as its Review pass step 3 block,
    indented as a list item's, and <rest> after it."""
    write(root, PASS, "# R", "", "## Review pass", "", "3. Start them:", "", "   ```",
          *("   " + line for line in prompt), "   ```", "", *rest)


# --- review pass (#342) -------------------------------------------------------

def test_a_review_pass_skipping_review_pass_begin_and_a_step_6_not_running_it_are_flagged(
        tmp_path):
    write(tmp_path, PASS, "# R", "", "## Review pass", "", "Start the reviewers.", "",
          "## Other", "", "run review-pass begin")
    write(tmp_path, QUICK, "# Q", "", "## 6. Review", "", "Start the reviewers.", "",
          "## 7. Open the PR", "", "See `orch-review-pass` **Review pass**.")

    assert scan_review_pass(str(tmp_path)) == [
        PASS + ": ## Review pass does not name review-pass begin",
        QUICK + ": step 6 does not refer to orch-review-pass's **Review pass** section"]


def test_a_missing_review_pass_section_is_flagged(tmp_path):
    write(tmp_path, PASS, "# R", "", "## Other")

    assert PASS + ": no ## Review pass section" in scan_review_pass(str(tmp_path))


def test_a_review_pass_defined_once_and_run_by_step_6_is_spared(tmp_path):
    write(tmp_path, PASS, "# R", "", "## Review pass", "", "Run `orch.sh review-pass begin <issue>`.")
    write(tmp_path, QUICK, "# Q", "", "## 6. Review", "",
          "Run the `orch-review-pass` skill's **Review", "pass** section.")

    assert scan_review_pass(str(tmp_path)) == []


# --- previously declined (#418) -----------------------------------------------

def test_a_standalone_pass_dropping_declines_and_a_prompt_carrying_them_inline_are_flagged(
        tmp_path):
    pass_with_prompt(tmp_path, "Base SHA: <base SHA>", "Spec issue: #<issue>",
                     "Earlier declines: <list>", *PASS_PROMPT[2:], "Known items: <prefix>-known.md",
                     rest=("## Standalone review pass", "", "Post it."))

    assert scan_previously_declined(str(tmp_path)) == [
        PASS + ": ## Standalone review pass does not name pr comments",
        PASS + ": ## Standalone review pass does not name **Previously declined**",
        PASS + ": ## Review pass step 3's reviewer prompt is not the seven variables"]


def test_the_old_five_and_six_variable_prompts_are_flagged(tmp_path):
    for prompt in (PASS_PROMPT, PASS_PROMPT + ("Known items: <prefix>-known.md",)):
        pass_with_prompt(tmp_path, *prompt)

        assert scan_previously_declined(str(tmp_path)) == [
            PASS + ": ## Review pass step 3's reviewer prompt is not the seven variables"]


def test_a_pass_reading_earlier_declines_and_passing_the_seven_variables_is_spared(tmp_path):
    pass_with_prompt(tmp_path, *PASS_PROMPT, "Known items: <prefix>-known.md", STANDARDS_LINE)

    assert scan_previously_declined(str(tmp_path)) == []


def test_a_pass_with_no_standalone_section_gets_the_sections_missing_line(tmp_path):
    pass_with_prompt(tmp_path, "Base SHA: <base SHA>", rest=())

    assert PASS + ": no ## Standalone review pass section" in scan_previously_declined(
        str(tmp_path))


# --- review loop reviewer prompt (#1532) --------------------------------------

def test_a_six_variable_loop_prompt_with_no_standards_line_is_flagged(tmp_path):
    write(tmp_path, REVIEW, "# R", "", "## The reviewers", "", "```", *LOOP_PROMPT, "```")

    assert scan_review_loop_prompt(str(tmp_path)) == [
        REVIEW + ": ## The reviewers prompt is not the seven variables"]


def test_the_seven_variable_loop_prompt_is_spared(tmp_path):
    write(tmp_path, REVIEW, "# R", "", "## The reviewers", "", "```", *LOOP_PROMPT,
          STANDARDS_LINE, "```")

    assert scan_review_loop_prompt(str(tmp_path)) == []


# --- standalone pass smells (#419, #4524) -------------------------------------

HIDDEN = "With `--no-smells`, hide them: `<N> hidden (--no-smells).`"
ZEN = "A Source beginning `zen of python` is hidden too."
NO_SMELLS_HINT = 'argument-hint: "<issue> [--no-smells]"'


def test_a_standalone_pass_and_argument_hint_naming_no_smells_are_spared(tmp_path):
    write(tmp_path, PASS, "# R", "", "## Standalone review pass", "", HIDDEN, ZEN)
    write(tmp_path, COMMAND, "---", NO_SMELLS_HINT, "---")

    assert scan_standalone_smells(str(tmp_path)) == []


def test_a_standalone_pass_and_argument_hint_naming_only_smells_are_flagged(tmp_path):
    write(tmp_path, PASS, "# R", "", "## Standalone review pass", "",
          "With `--smells`, keep them: `<N> hidden (--smells).`", ZEN)
    write(tmp_path, COMMAND, "---", 'argument-hint: "<issue> [--smells]"', "---")

    assert scan_standalone_smells(str(tmp_path)) == [
        PASS + ": ## Standalone review pass does not name --no-smells",
        PASS + ": ## Standalone review pass does not name hidden (--no-smells).",
        COMMAND + ": argument-hint does not name --no-smells"]


def test_a_standalone_pass_and_an_argument_hint_naming_neither_flag_are_flagged(tmp_path):
    write(tmp_path, PASS, "# R", "", "## Standalone review pass", "", "Run the pass.", ZEN, "",
          "## Other", "", "--no-smells")
    write(tmp_path, COMMAND, "---", 'argument-hint: "<issue>"', "---", "",
          "Pass --no-smells along.")

    assert scan_standalone_smells(str(tmp_path)) == [
        PASS + ": ## Standalone review pass does not name --no-smells",
        PASS + ": ## Standalone review pass does not name hidden (--no-smells).",
        COMMAND + ": argument-hint does not name --no-smells"]


def test_a_standalone_pass_without_the_hidden_line_is_flagged_though_review_pass_names_it(
        tmp_path):
    write(tmp_path, PASS, "# R", "", "## Review pass", "", "`0 hidden (--no-smells).`", "",
          "## Standalone review pass", "", "With `--no-smells`, hide them.", ZEN)
    write(tmp_path, COMMAND, "---", NO_SMELLS_HINT, "---")

    assert scan_standalone_smells(str(tmp_path)) == [
        PASS + ": ## Standalone review pass does not name hidden (--no-smells)."]


def test_a_standalone_pass_without_the_zen_rule_is_flagged_though_review_pass_names_it(
        tmp_path):
    write(tmp_path, PASS, "# R", "", "## Review pass", "", ZEN, "",
          "## Standalone review pass", "", HIDDEN)
    write(tmp_path, COMMAND, "---", NO_SMELLS_HINT, "---")

    assert scan_standalone_smells(str(tmp_path)) == [
        PASS + ": ## Standalone review pass does not name zen of python"]


def test_a_no_smells_flag_and_hidden_line_wrapped_across_lines_are_spared(tmp_path):
    write(tmp_path, PASS, "# R", "", "## Standalone review pass", "",
          "Hide the smell findings when the", "human passes", "--no-smells, and report `<N>",
          "hidden (--no-smells).`", "A Source beginning `zen of python`", "is hidden too.")
    write(tmp_path, COMMAND, "---", NO_SMELLS_HINT, "---")

    assert scan_standalone_smells(str(tmp_path)) == []


# --- test cost (#1307) --------------------------------------------------------

CHEAPEST = ("**Cheapest sufficient test.** Pick the cheapest seam.", "Cost is only the tiebreak.")


def test_a_test_driven_development_section_with_no_cheapest_paragraph_is_flagged(tmp_path):
    write(tmp_path, "agents/orch-implementer.md", "# I", "", "## Test-driven development", "",
          "Rules.", "", "## Other", "", *CHEAPEST)
    write(tmp_path, "agents/orch-fixer.md", "# F", "", "## Test-driven development", "",
          *CHEAPEST, "", "More.")

    assert scan_cheapest_test(str(tmp_path)) == [
        "agents/orch-implementer.md: ## Test-driven development has no paragraph led by"
        " **Cheapest sufficient test.**"]


def test_copies_of_the_cheapest_paragraph_that_differ_are_flagged(tmp_path):
    write(tmp_path, "agents/orch-implementer.md", "# I", "", "## Test-driven development", "",
          *CHEAPEST, "", "Next paragraph.")
    write(tmp_path, "agents/orch-fixer.md", "# F", "", "## Test-driven development", "",
          CHEAPEST[0], "Cost is only the excuse.", "", "More.")

    assert scan_cheapest_test(str(tmp_path)) == [
        "agents/orch-fixer.md: the **Cheapest sufficient test.** paragraph differs from"
        " agents/orch-implementer.md's"]


def test_identical_cheapest_paragraphs_wrapped_differently_are_spared(tmp_path):
    write(tmp_path, "agents/orch-implementer.md", "# I", "", "## Test-driven development", "",
          *CHEAPEST, "", "Next paragraph.")
    write(tmp_path, "agents/orch-fixer.md", "# F", "", "Intro.", "", "## Test-driven development",
          "", "A fix.", "", "**Cheapest sufficient test.** Pick the", "cheapest seam. Cost is only",
          "the tiebreak.")

    assert scan_cheapest_test(str(tmp_path)) == []


def test_a_missing_test_cost_smell_and_one_inside_the_smell_baseline_are_flagged(tmp_path):
    write(tmp_path, STANDARDS, "# S", "", "## Smell baseline", "", "- **Waiting**: a sleep.", "",
          "## Test-cost smells", "", "- **Duplicated coverage**: again.",
          "- **Expensive seam**: costly.")

    assert scan_test_cost_smells(str(tmp_path)) == [
        STANDARDS + ": ## Test-cost smells does not name **Per-test setup**",
        STANDARDS + ": ## Test-cost smells does not name **Waiting**",
        STANDARDS + ": **Waiting** is inside the ## Smell baseline"]


def test_a_standards_reviewer_with_no_test_cost_section_is_flagged_with_every_smell_unnamed(
        tmp_path):
    write(tmp_path, STANDARDS, "# S", "", "## Smell baseline", "", "- **Mysterious Name**: a name.")

    assert scan_test_cost_smells(str(tmp_path)) == [
        STANDARDS + ": no ## Test-cost smells section",
        STANDARDS + ": ## Test-cost smells does not name **Duplicated coverage**",
        STANDARDS + ": ## Test-cost smells does not name **Expensive seam**",
        STANDARDS + ": ## Test-cost smells does not name **Per-test setup**",
        STANDARDS + ": ## Test-cost smells does not name **Waiting**"]


def test_four_test_cost_smells_outside_the_smell_baseline_are_spared(tmp_path):
    write(tmp_path, STANDARDS, "# S", "", "## Smell baseline", "", "- **Mysterious Name**: a name.",
          "", "## Test-cost smells", "", "- **Duplicated coverage**: a.", "- **Expensive seam**: b.",
          "- **Per-test setup**: c.", "- **Waiting**: d.")

    assert scan_test_cost_smells(str(tmp_path)) == []


def test_a_test_cost_smell_wrapped_across_lines_counts_in_either_section(tmp_path):
    write(tmp_path, STANDARDS, "# S", "", "## Smell baseline", "",
          "- **Mysterious Name**: a name, not **Per-test", "setup**.", "", "## Test-cost smells", "",
          "- **Duplicated", "coverage**: a.", "- **Expensive seam**: b.", "- **Per-test setup**: c.",
          "- **Waiting**: d.")

    assert scan_test_cost_smells(str(tmp_path)) == [
        STANDARDS + ": **Per-test setup** is inside the ## Smell baseline"]


# --- spec-named tests (#4516) ------------------------------------------------

SMELLS_HEADING = "## Test-cost smells"
AUTHORITY_HEADING = "## Authority: what the loop refuses to act on"
REVIEW_PASS_HEADING = "## Review pass"
NAMED = "Read the spec's Testing Decisions first."


def plant_spec_named_homes(root, standards_line=NAMED, triage_line=NAMED,
                           pass_line=NAMED):
    """Writes the three homes of the spec-named tests rule, each section
    holding the given line, a line of None leaving that section out."""
    def body(heading, line):
        return ("# H", "", heading, "", line) if line is not None else ("# H", "", "## Other")
    write(root, STANDARDS, *body(SMELLS_HEADING, standards_line))
    write(root, TRIAGE, *body(AUTHORITY_HEADING, triage_line))
    write(root, PASS, *body(REVIEW_PASS_HEADING, pass_line))


def test_three_sections_naming_testing_decisions_are_spared(tmp_path):
    plant_spec_named_homes(tmp_path)

    assert scan_spec_named_tests(str(tmp_path)) == []


def test_the_standards_reviewers_test_cost_smells_dropping_testing_decisions_is_flagged(
        tmp_path):
    plant_spec_named_homes(tmp_path, standards_line="Read the spec first.")

    assert scan_spec_named_tests(str(tmp_path)) == [
        STANDARDS + ": " + SMELLS_HEADING + " does not name Testing Decisions"]


def test_triages_authority_dropping_testing_decisions_is_flagged(tmp_path):
    plant_spec_named_homes(tmp_path, triage_line="Covered deviations only.")

    assert scan_spec_named_tests(str(tmp_path)) == [
        TRIAGE + ": " + AUTHORITY_HEADING + " does not name Testing Decisions"]


def test_the_review_pass_dropping_testing_decisions_is_flagged(tmp_path):
    plant_spec_named_homes(tmp_path, pass_line="Decline what you must.")

    assert scan_spec_named_tests(str(tmp_path)) == [
        PASS + ": " + REVIEW_PASS_HEADING + " does not name Testing Decisions"]


def test_a_missing_home_section_is_flagged_as_missing(tmp_path):
    plant_spec_named_homes(tmp_path, triage_line=None)

    assert scan_spec_named_tests(str(tmp_path)) == [
        TRIAGE + ": no " + AUTHORITY_HEADING + " section"]


# --- review pass skill (#1138) ------------------------------------------------

def test_a_pass_referring_into_the_loop_and_missing_its_start_tokens_is_flagged(tmp_path):
    write(tmp_path, PASS, "---", "name: orch-review-pass", "description: One look.", "---", "",
          "See **The iteration** and **Authority: what the loop refuses to act on**,",
          "judged as **Met", "again** does, with **Severity**.", "Start them as `orch-review` says.")

    assert scan_review_pass_self_contained(str(tmp_path)) == [
        PASS + ": names orch-review's loop-only **The iteration**",
        PASS + ": names orch-review's loop-only **Severity**",
        PASS + ": names orch-review's loop-only **Authority**",
        PASS + ": names orch-review's loop-only **Met again**",
        PASS + ": names the orch-review skill",
        PASS + ": does not name docs/host-capabilities.md's **Start a fresh subagent**",
        PASS + ": does not name subagent_type",
        PASS + ": description does not name /orchestrator:review-pass",
        PASS + ": description does not name orch-quick-implement"]


def test_a_self_contained_pass_is_spared(tmp_path):
    write(tmp_path, PASS, "---", "name: orch-review-pass",
          "description: One look, from orch-quick-implement or /orchestrator:review-pass <issue>.",
          "---", "", "## Review pass", "",
          "A pass has no severity, and no closer. Start `orch-reviewer-spec` and",
          "`orch-reviewer-standards` with `subagent_type`, or `docs/host-capabilities.md`'s",
          "**Start a fresh", "subagent**. Follow **Review pass** and `orchestrator:orch-review-pass`.")

    assert scan_review_pass_self_contained(str(tmp_path)) == []


def test_callers_that_invoke_orch_review_or_skip_the_standalone_pass_are_flagged(tmp_path):
    write(tmp_path, COMMAND, "Call `orchestrator:orch-review` and follow its"
          " **Standalone review pass**.")
    write(tmp_path, QUICK, "# Q", "", "## 6. Review", "",
          "Invoke `orch-review` and `orch-review-pass`'s **Review pass**.")
    write(tmp_path, SYNC, "# S", "", "## 3. Offer a review pass", "",
          "Invoke `orch-review`'s **Review pass**.", "", "## 4. Other", "",
          "`orch-review-pass` **Standalone review pass**")

    assert scan_review_pass_callers(str(tmp_path)) == [
        COMMAND + ": does not name orch-review-pass's **Standalone review pass**",
        COMMAND + ": names the orch-review skill",
        QUICK + ": step 6 names the orch-review skill",
        SYNC + ": step 3 does not name orch-review-pass's **Standalone review pass**",
        SYNC + ": step 3 names the orch-review skill"]


def test_callers_that_invoke_orch_review_pass_are_spared(tmp_path):
    write(tmp_path, COMMAND, "Call `orchestrator:orch-review-pass` and follow its **Standalone",
          "review pass**.")
    write(tmp_path, QUICK, "# Q", "", "## 6. Review", "", "Invoke `orch-review-pass`'s **Review pass**.")
    write(tmp_path, SYNC, "# S", "", "## 3. Offer a review pass", "",
          "Invoke `orch-review-pass`'s **Standalone review pass**.")

    assert scan_review_pass_callers(str(tmp_path)) == []


def test_a_copy_of_the_pass_left_in_orch_review_and_no_pointer_to_it_are_flagged(tmp_path):
    write(tmp_path, REVIEW, "---", "name: orch-review",
          "description: The loop, and /orchestrator:review-pass <issue>.", "---", "",
          "## Review pass", "", "See **Standalone", "review pass** and **Review", "pass**.", "",
          "## Standalone review pass", "", "More.")

    assert scan_review_loop_sheds_pass(str(tmp_path)) == [
        REVIEW + ": holds a ## Review pass section",
        REVIEW + ": names **Review pass**",
        REVIEW + ": holds a ## Standalone review pass section",
        REVIEW + ": names **Standalone review pass**",
        REVIEW + ": description does not name orch-review-pass",
        REVIEW + ": description names /orchestrator:review-pass",
        REVIEW + ": body does not name orch-review-pass"]


def test_an_orch_review_that_points_to_orch_review_pass_is_spared(tmp_path):
    write(tmp_path, REVIEW, "---", "name: orch-review",
          "description: The loop. The review pass is orch-review-pass.", "---", "", "# Loop", "",
          "A review pass lives in the `orch-review-pass` skill.")

    assert scan_review_loop_sheds_pass(str(tmp_path)) == []


def test_an_orch_review_naming_orch_review_pass_only_in_its_frontmatter_is_flagged(tmp_path):
    write(tmp_path, REVIEW, "---", "name: orch-review",
          "description: The loop. The review pass is orch-review-pass.", "---", "", "# Loop", "",
          "No pointer here.")

    assert scan_review_loop_sheds_pass(str(tmp_path)) == [
        REVIEW + ": body does not name orch-review-pass"]


def test_a_body_description_line_does_not_satisfy_the_description_check(tmp_path):
    write(tmp_path, REVIEW, "---", "name: orch-review", "description: The loop.", "---", "",
          "description: see orch-review-pass.")

    assert scan_review_loop_sheds_pass(str(tmp_path)) == [
        REVIEW + ": description does not name orch-review-pass"]


def test_an_orch_review_with_no_frontmatter_keeps_its_whole_file_as_its_body(tmp_path):
    write(tmp_path, REVIEW, "# Loop", "", "A review pass lives in the `orch-review-pass` skill.")

    assert REVIEW + ": body does not name orch-review-pass" not in scan_review_loop_sheds_pass(
        str(tmp_path))


# --- the registry's checks ----------------------------------------------------

def test_a_run_of_the_review_pass_checks_prints_each_ok_and_fail_under_its_header(
        tmp_path, lint_env, capsys):
    root = tmp_path / "root"
    write(root, REVIEW, "# R", "", "## The reviewers", "", "```", *LOOP_PROMPT, STANDARDS_LINE, "```")
    write(root, PASS, "# R", "", "## Standalone review pass", "", HIDDEN, ZEN)
    checks = lint_section("review loop reviewer prompt (#1532)",
                          "standalone pass smells (#419, #4524)", of=review_pass)

    assert answered(capsys, docs_lint.main([], str(root), checks)) == (
        1, "\nreview loop reviewer prompt (#1532)\n"
           "  ok   the review loop's reviewer prompt is the seven variables\n"
           "\nstandalone pass smells (#419, #4524)\n"
           "  FAIL a standalone review pass takes --no-smells, hides zen of python findings with"
           " it, and review-pass offers it\n"
           "     " + COMMAND + ": argument-hint does not name --no-smells\n"
           "\n1 passed, 1 failed\n", "")
