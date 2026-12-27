"""The docs linter's skills' structure rules, orch.docs_lint.skills, in process
on tmp_path roots: the load-bearing headings stay present and in order (#285),
each audit skill keeps its command and its numbered steps (#1309, #2485),
every reference file is named by its SKILL.md (#1147, #1145) and the spec
review's by their sites, quick implementation's steps 1 to 3 run the
unattended modes (#616), each skill's description and body fit their caps
(#4054), a side checkout's recorded issue is read, prefilled and in the
glossary (#874), and orch-interview's Closing holds four route options
(#1980). Each test asserts only what a rule returns."""
from __future__ import annotations

import pytest

from conftest import unreadable, write
from orch.common import run_cache
from orch.docs_lint.skills import (AUDIT_TESTS_SKILL, AUDIT_TESTS_STEPS, scan_interview_closing,
                                   scan_required_headings, scan_side_checkout_issue,
                                   scan_skill_body_size, scan_skill_description_length,
                                   scan_skill_refs, scan_skill_steps, scan_spec_review_refs,
                                   scan_unattended_modes)

QUICK = "skills/orch-quick-implement/SKILL.md"


# --- required headings (#285) -------------------------------------------------

def test_a_missing_required_heading_and_one_out_of_order_are_flagged(tmp_path):
    write(tmp_path, "skills/a/SKILL.md", "# A", "", "## One", "", "text", "", "## Two")
    write(tmp_path, "skills/b/SKILL.md", "# B", "", "## Two", "", "## One")
    write(tmp_path, "skills/c/SKILL.md", "# C", "", "## One", "", "### Two")
    pairs = tuple((name, heading) for name in ("skills/a/SKILL.md", "skills/b/SKILL.md",
                                               "skills/c/SKILL.md")
                  for heading in ("## One", "## Two"))

    assert scan_required_headings(str(tmp_path), pairs) == [
        "skills/b/SKILL.md: required heading out of order: ## Two",
        "skills/c/SKILL.md: missing required heading: ## Two"]


def test_a_required_heading_present_only_inside_a_fence_is_flagged_missing(tmp_path):
    write(tmp_path, "skills/a/SKILL.md", "# A", "", "## One", "", "```markdown", "## Two", "```")

    assert scan_required_headings(str(tmp_path), (("skills/a/SKILL.md", "## One"),
                                                  ("skills/a/SKILL.md", "## Two"))) == [
        "skills/a/SKILL.md: missing required heading: ## Two"]


def test_a_fenced_copy_of_a_later_required_heading_above_an_earlier_one_is_no_order_fault(
        tmp_path):
    write(tmp_path, "skills/a/SKILL.md", "# A", "", "```markdown", "## Two", "```", "", "## One",
          "", "## Two")

    assert scan_required_headings(str(tmp_path), (("skills/a/SKILL.md", "## One"),
                                                  ("skills/a/SKILL.md", "## Two"))) == []


HEADING_PAIRS = tuple((name, heading) for name in ("docs/a.md", "docs/b.md", "docs/c.md")
                      for heading in ("## One", "## Two"))


def test_a_missing_file_gives_one_line_in_place_of_a_line_per_required_heading(tmp_path):
    write(tmp_path, "docs/a.md", "## One")
    write(tmp_path, "docs/c.md", raw="")

    assert scan_required_headings(str(tmp_path), HEADING_PAIRS) == [
        "docs/a.md: missing required heading: ## Two",
        "docs/b.md: missing",
        "docs/c.md: missing required heading: ## One",
        "docs/c.md: missing required heading: ## Two"]


def test_an_unreadable_file_gives_one_line_in_place_of_a_line_per_required_heading(
        tmp_path, monkeypatch):
    for name in ("docs/a.md", "docs/b.md", "docs/c.md"):
        write(tmp_path, name, "## One")
    unreadable(monkeypatch, str(tmp_path / "docs/b.md"))

    assert scan_required_headings(str(tmp_path), HEADING_PAIRS) == [
        "docs/a.md: missing required heading: ## Two",
        "docs/b.md: could not be read, so its required headings is unchecked",
        "docs/c.md: missing required heading: ## Two"]


def test_a_missing_file_listed_in_two_runs_of_pairs_gives_a_line_for_each(tmp_path):
    write(tmp_path, "docs/b.md", "## One")

    assert scan_required_headings(str(tmp_path), (("docs/a.md", "## One"), ("docs/b.md", "## One"),
                                                  ("docs/a.md", "## Two"))) == [
        "docs/a.md: missing", "docs/a.md: missing"]


# --- audit tests (#1309, #2499) -----------------------------------------------

SEVEN_STEPS = ("# I", "", "## 1. Scope", "", "## 2. Measure", "", "## 3. Partition", "",
               "## 4. Hunt", "", "## 5. Rank", "", "## 6. Report", "", "## 7. Hand off")


def test_scan_skill_steps_flags_missing_command_wrong_route_and_bad_steps(tmp_path):
    write(tmp_path, AUDIT_TESTS_SKILL, "# I", "", "## 1. Scope", "", "## 2. Measure", "",
          "## 3. Partition", "", "## 5. Rank", "", "## 4. Hunt", "", "## 6. Report")
    assert scan_skill_steps(str(tmp_path), "audit-tests", AUDIT_TESTS_SKILL,
                            AUDIT_TESTS_STEPS) == [
        "commands/audit-tests.md: missing",
        AUDIT_TESTS_SKILL + ": required heading out of order: ## 5. Rank",
        AUDIT_TESTS_SKILL + ": missing required heading: ## 7. Hand off"]

    write(tmp_path, "commands/audit-tests.md",
          "Call the Skill tool with `orchestrator:orch-interview` and follow it.")
    write(tmp_path, AUDIT_TESTS_SKILL, *SEVEN_STEPS[:-1], "```markdown", "## 7. Hand off", "```")
    assert scan_skill_steps(str(tmp_path), "audit-tests", AUDIT_TESTS_SKILL,
                            AUDIT_TESTS_STEPS) == [
        "commands/audit-tests.md: does not route to orch-audit-tests",
        AUDIT_TESTS_SKILL + ": missing required heading: ## 7. Hand off"]


def test_scan_skill_steps_passes_seven_steps_in_order_and_wrapped_route(tmp_path):
    write(tmp_path, "commands/audit-tests.md", "Call the Skill tool with",
          "`orchestrator:orch-audit-tests` and follow it.")
    write(tmp_path, AUDIT_TESTS_SKILL, *SEVEN_STEPS)

    assert scan_skill_steps(str(tmp_path), "audit-tests", AUDIT_TESTS_SKILL,
                            AUDIT_TESTS_STEPS) == []


def test_scan_skill_steps_reports_an_unreadable_command_ahead_of_the_skill_s_steps(
        tmp_path, monkeypatch):
    command = write(tmp_path, "commands/audit-tests.md", "Wrong route.")
    write(tmp_path, AUDIT_TESTS_SKILL, *SEVEN_STEPS[:-1])
    unreadable(monkeypatch, str(command))

    assert scan_skill_steps(str(tmp_path), "audit-tests", AUDIT_TESTS_SKILL,
                            AUDIT_TESTS_STEPS) == [
        "commands/audit-tests.md: could not be read, so its route is unchecked",
        AUDIT_TESTS_SKILL + ": missing required heading: ## 7. Hand off"]


def test_scan_skill_steps_spares_a_routing_command_holding_a_nul_byte_as_it_does_without_it(
        tmp_path):
    write(tmp_path, "commands/audit-tests.md",
          "Call the Skill tool with `orchestrator:orch-audit-tests` and follow it.", "\0")
    write(tmp_path, AUDIT_TESTS_SKILL, *SEVEN_STEPS)

    assert scan_skill_steps(str(tmp_path), "audit-tests", AUDIT_TESTS_SKILL,
                            AUDIT_TESTS_STEPS) == []


def test_scan_skill_steps_flags_an_empty_command_as_routing_nowhere(tmp_path):
    write(tmp_path, "commands/audit-tests.md", raw="")
    write(tmp_path, AUDIT_TESTS_SKILL, *SEVEN_STEPS)

    assert scan_skill_steps(str(tmp_path), "audit-tests", AUDIT_TESTS_SKILL,
                            AUDIT_TESTS_STEPS) == [
        "commands/audit-tests.md: does not route to orch-audit-tests"]


# --- skill reference files (#1147, #1145) -------------------------------------

def test_a_reference_file_its_skill_md_does_not_name_is_flagged_in_any_skill(tmp_path):
    write(tmp_path, "skills/orch-x/SKILL.md", "# X", "", "On that path, read named.md.")
    write(tmp_path, "skills/orch-x/named.md", raw="")
    write(tmp_path, "skills/orch-x/orphan.md", raw="")
    write(tmp_path, "skills/orch-y/SKILL.md", "# Y")
    write(tmp_path, "skills/orch-y/lost.md", raw="")
    write(tmp_path, "skills/orch-z/SKILL.md", "# Z")
    write(tmp_path, "skills/orch-z/notes.txt", raw="")
    write(tmp_path, "skills/orch-z/sub/deep.md", raw="")

    assert scan_skill_refs(str(tmp_path)) == [
        "skills/orch-x/SKILL.md: does not name orphan.md",
        "skills/orch-y/SKILL.md: does not name lost.md"]


def test_a_skill_with_reference_files_and_no_skill_md_gives_one_missing_line(tmp_path):
    write(tmp_path, "skills/orch-bare/notes.txt", raw="")
    write(tmp_path, "skills/orch-x/one.md", raw="")
    write(tmp_path, "skills/orch-x/two.md", raw="")
    write(tmp_path, "skills/orch-y/SKILL.md", raw="")
    write(tmp_path, "skills/orch-y/one.md", raw="")
    write(tmp_path, "skills/orch-y/two.md", raw="")

    assert scan_skill_refs(str(tmp_path)) == [
        "skills/orch-x/SKILL.md: missing",
        "skills/orch-y/SKILL.md: does not name one.md",
        "skills/orch-y/SKILL.md: does not name two.md"]


def test_an_unreadable_skill_md_gives_one_line_only_beside_a_reference_file(tmp_path, monkeypatch):
    blocked = [str(write(tmp_path, "skills/%s/SKILL.md" % skill, "# S"))
               for skill in ("orch-alone", "orch-x")]
    write(tmp_path, "skills/orch-x/one.md", raw="")
    write(tmp_path, "skills/orch-x/two.md", raw="")
    unreadable(monkeypatch, *blocked)

    assert scan_skill_refs(str(tmp_path)) == [
        "skills/orch-x/SKILL.md: could not be read, so its reference file names is unchecked"]


def test_a_spec_phase_step_4_that_does_not_name_spec_phase_md_is_flagged(tmp_path):
    write(tmp_path, "skills/orch-flow/phase-spec.md", "# Phase: spec", "",
          "4. Invoke `orch-spec-review`.", "5. Then read spec-phase.md.")

    assert scan_spec_review_refs(str(tmp_path)) == [
        "skills/orch-flow/phase-spec.md: spec phase step 4 does not name orch-spec-review's"
        " spec-phase.md",
        "skills/orch-spec-review/applying.md: missing"]


def test_an_empty_applying_file_is_flagged_as_lacking_its_applying_the_answer_section(tmp_path):
    write(tmp_path, "skills/orch-flow/phase-spec.md", "# Phase: spec", "",
          "4. Invoke `orch-spec-review`, reading spec-phase.md.")
    write(tmp_path, "skills/orch-spec-review/applying.md", raw="")

    assert scan_spec_review_refs(str(tmp_path)) == [
        "skills/orch-spec-review/applying.md: no ## Applying the answer section"]


def test_an_applying_the_answer_section_that_does_not_name_spec_review_apply_is_flagged(
        tmp_path):
    write(tmp_path, "skills/orch-flow/phase-spec.md", "# Phase: spec", "",
          "4. Invoke `orch-spec-review`, reading spec-phase.md.")
    write(tmp_path, "skills/orch-spec-review/applying.md", "# S", "", "## Applying the answer", "",
          "Apply it.", "", "## The changelog", "", "Run `spec-review apply`.")

    assert scan_spec_review_refs(str(tmp_path)) == [
        "skills/orch-spec-review/applying.md: ## Applying the answer does not name"
        " spec-review apply"]


def test_a_spec_review_whose_sites_name_their_files_and_command_however_worded_is_spared(
        tmp_path):
    write(tmp_path, "skills/orch-flow/phase-spec.md", "# Phase: spec", "",
          "4. Ask the round count.", "", "   Then invoke `orch-spec-review`, reading its",
          "   spec-phase.md.", "5. Break it down.")
    write(tmp_path, "skills/orch-spec-review/applying.md", "# S", "", "## Applying the answer", "",
          "Hand the reply to `orch.sh spec-review", "apply` once.")

    assert scan_spec_review_refs(str(tmp_path)) == []


PHASE_SPEC = "skills/orch-flow/phase-spec.md"
APPLYING = "skills/orch-spec-review/applying.md"
NO_SPEC_PHASE = PHASE_SPEC + (": spec phase step 4 does not name orch-spec-review's"
                              " spec-phase.md")


@pytest.mark.parametrize("missing, found", [
    (PHASE_SPEC, [PHASE_SPEC + ": missing", APPLYING + ": no ## Applying the answer section"]),
    (APPLYING, [NO_SPEC_PHASE, APPLYING + ": missing"]),
])
def test_a_missing_spec_review_site_is_reported_and_the_other_still_judged(
        tmp_path, missing, found):
    for name in (PHASE_SPEC, APPLYING):
        if name != missing:
            write(tmp_path, name, raw="")

    assert scan_spec_review_refs(str(tmp_path)) == found


@pytest.mark.parametrize("unread, found", [
    (PHASE_SPEC, [PHASE_SPEC + ": could not be read, so its spec phase step 4 is unchecked",
                  APPLYING + ": no ## Applying the answer section"]),
    (APPLYING, [NO_SPEC_PHASE, APPLYING + ": could not be read, so its ## Applying the answer"
                               " section is unchecked"]),
])
def test_an_unreadable_spec_review_site_is_reported_and_the_other_still_judged(
        tmp_path, monkeypatch, unread, found):
    write(tmp_path, PHASE_SPEC, raw="")
    write(tmp_path, APPLYING, raw="")
    unreadable(monkeypatch, str(tmp_path / unread))

    assert scan_spec_review_refs(str(tmp_path)) == found


# --- unattended modes (#616) --------------------------------------------------

def test_steps_1_2_and_3_that_do_not_run_their_unattended_modes_are_flagged(tmp_path):
    write(tmp_path, QUICK, "# Q", "", "## 1. Require a linked issue", "", "Link the issue.", "",
          "## 2. Run an unattended spec review", "", "Run a review.", "",
          "## 3. Publish the ticket breakdown", "", "Run `orch-to-tickets` in its quiz.", "",
          "## 4. Branch", "", "See `orch-spec-review` **Unattended spec review** and"
          " **Unattended breakdown**, and `orch-to-spec` **Unattended rewrite**.")

    assert scan_unattended_modes(str(tmp_path)) == [
        QUICK + ": step 1 does not refer to orch-to-spec's **Unattended rewrite** mode",
        QUICK + ": step 2 does not refer to orch-spec-review's **Unattended spec review** mode",
        QUICK + ": step 3 does not refer to orch-to-tickets' **Unattended breakdown** mode"]


def test_steps_1_2_and_3_that_run_the_unattended_modes_wrapped_or_not_are_spared(tmp_path):
    write(tmp_path, QUICK, "# Q", "", "## 1. Require a linked issue", "",
          "End with `orch-to-spec`'s **Unattended", "rewrite**.", "",
          "## 2. Run an unattended spec review", "", "Run `orch-spec-review`'s **Unattended",
          "spec review**.", "", "## 3. Publish the ticket breakdown", "",
          "Run `orch-to-tickets` in its **Unattended breakdown**.")

    assert scan_unattended_modes(str(tmp_path)) == []


def test_a_missing_quick_implementation_gives_one_line_for_its_three_steps(tmp_path):
    assert scan_unattended_modes(str(tmp_path)) == [QUICK + ": missing"]


def test_an_unreadable_quick_implementation_gives_one_line_for_its_three_steps(
        tmp_path, monkeypatch):
    unreadable(monkeypatch, str(write(tmp_path, QUICK, "# Q")))

    assert scan_unattended_modes(str(tmp_path)) == [
        QUICK + ": could not be read, so its steps 1 to 3 is unchecked"]


# --- skill descriptions and bodies fit their caps (#4054) ---------------------

A1000 = "a" * 1000
B24000 = "b" * 24000


def test_a_description_over_1024_characters_is_flagged_with_its_length(tmp_path):
    write(tmp_path, "skills/long/SKILL.md", "---", "name: long", "description: " + A1000 * 2,
          "---")
    write(tmp_path, "skills/dash/SKILL.md", "---", "name: dash",
          "description: " + A1000 + A1000[:20] + " \u2014 x", "---")
    write(tmp_path, "skills/body/SKILL.md", "---", "name: body", "description: Short.", "---", "",
          "description: " + A1000 * 2)

    assert scan_skill_description_length(str(tmp_path)) == [
        "skills/long/SKILL.md: description is 2000 characters, over 1024"]


def test_an_unreadable_skill_md_is_reported_in_place_of_its_description(tmp_path, monkeypatch):
    long_description = ("---", "description: " + A1000 * 2, "---")
    write(tmp_path, "skills/a/SKILL.md", *long_description)
    write(tmp_path, "skills/b/SKILL.md", *long_description)
    write(tmp_path, "skills/c/SKILL.md", *long_description, "\0")
    write(tmp_path, "skills/d/SKILL.md", raw="")
    unreadable(monkeypatch, str(tmp_path / "skills/b/SKILL.md"))

    assert scan_skill_description_length(str(tmp_path)) == [
        "skills/a/SKILL.md: description is 2000 characters, over 1024",
        "skills/b/SKILL.md: could not be read, so its description is unchecked",
        "skills/c/SKILL.md: description is 2000 characters, over 1024"]


def test_a_skill_md_body_over_24000_bytes_is_flagged_with_its_byte_count(tmp_path):
    write(tmp_path, "skills/exact/SKILL.md", raw="---\nname: exact\n---\n%s\n" % B24000[:23999])
    write(tmp_path, "skills/nonl/SKILL.md", raw="---\nname: nonl\n---\n" + B24000)
    write(tmp_path, "skills/over/SKILL.md", raw="---\nname: over\n---\n%s\n" % B24000)
    # 23998 ASCII bytes, a 3-byte em dash and a newline: 24000 characters,
    # 24002 bytes.
    write(tmp_path, "skills/utf8/SKILL.md",
          raw="---\nname: utf8\n---\n%s\u2014\n" % B24000[:23998])
    write(tmp_path, "skills/fm/SKILL.md",
          raw="---\nname: fm\ndescription: %s\n---\n%s\n" % (A1000, B24000[:23999]))
    write(tmp_path, "skills/crlf/SKILL.md", raw="---\r\nname: crlf\r\n---\r\n%s\n" % B24000[:23999])
    write(tmp_path, "skills/unclosed/SKILL.md", raw="---\nname: unclosed\n%s\n" % B24000)
    write(tmp_path, "skills/ref/SKILL.md", raw="---\nname: ref\n---\nShort.\n")
    write(tmp_path, "skills/ref/reference.md", B24000)

    assert scan_skill_body_size(str(tmp_path)) == [
        "skills/over/SKILL.md: body is 24001 bytes, over 24000",
        "skills/unclosed/SKILL.md: body is 24020 bytes, over 24000",
        "skills/utf8/SKILL.md: body is 24002 bytes, over 24000"]


def test_an_unreadable_skill_md_is_reported_in_place_of_its_body_size_in_a_lint_run(
        tmp_path, monkeypatch):
    write(tmp_path, "skills/a/SKILL.md", B24000)
    write(tmp_path, "skills/b/SKILL.md", B24000)
    write(tmp_path, "skills/c/SKILL.md", B24000)
    write(tmp_path, "skills/d/SKILL.md", raw="")
    unreadable(monkeypatch, str(tmp_path / "skills/b/SKILL.md"))

    with run_cache():
        found = scan_skill_body_size(str(tmp_path))

    assert found == [
        "skills/a/SKILL.md: body is 24001 bytes, over 24000",
        "skills/b/SKILL.md: could not be read, so its body is unchecked",
        "skills/c/SKILL.md: body is 24001 bytes, over 24000"]


def test_the_body_size_check_holds_a_skill_md_s_first_read_until_the_run_ends(tmp_path):
    path = write(tmp_path, "skills/a/SKILL.md", B24000)
    over = ["skills/a/SKILL.md: body is 24001 bytes, over 24000"]

    with run_cache():
        first = scan_skill_body_size(str(tmp_path))
        path.write_text("Short.\n")
        again = scan_skill_body_size(str(tmp_path))

    assert (first, again, scan_skill_body_size(str(tmp_path))) == (over, over, [])


def test_a_skill_md_that_is_no_file_sorting_first_still_lets_every_body_be_sized(tmp_path):
    (tmp_path / "skills/a-new/SKILL.md").mkdir(parents=True)
    write(tmp_path, "skills/over/SKILL.md", raw="---\nname: over\n---\n%s\n" % B24000)

    assert scan_skill_body_size(str(tmp_path)) == [
        "skills/over/SKILL.md: body is 24001 bytes, over 24000"]


# --- a side checkout's recorded issue (#874) ----------------------------------

FLOW = "skills/orch-flow/SKILL.md"
RECORDED = ("One made for a quick implementation records that implementation's issue, so a"
            " session opened in it picks the issue up without being told.")
NO_SENTENCE = ("GLOSSARY.md: the **Side checkout** entry does not carry the recorded-issue"
               " sentence")


def side_checkout_root(root):
    """<root> carrying the recorded issue at every site, the glossary's
    sentence wrapped across lines."""
    write(root, QUICK, "# Q", "", "## 1. Require a linked issue", "",
          "Then `bash \"$ORCH\" side-checkout", "issue`.", "", "## Starting in a side checkout", "",
          "`side-checkout add <slug> --issue <issue>`, then `cd <path> && claude",
          "\"/orchestrator:quick-implement <issue>\"`.")
    write(root, FLOW, "# F", "", "### Starting in a side checkout", "",
          "Run `cd <path> && claude \"/orchestrator:next\"`.")
    write(root, "GLOSSARY.md", "**Side checkout**:",
          "A worktree. One made for a quick implementation records that",
          "implementation's issue, so a session opened in it picks the issue up without",
          "being told.", "", "**Other**:", "Other.")


def test_each_side_checkout_site_that_drops_the_recorded_issue_is_flagged(tmp_path):
    write(tmp_path, QUICK, "# Q", "", "## 1. Require a linked issue", "", "Use the argument.", "",
          "## Starting in a side checkout", "", "Run `side-checkout add <slug>`, then"
          " `cd <path> && claude`.", "", "## Other", "",
          "Run `side-checkout issue`, --issue, claude \"/orchestrator:quick-implement <issue>\".")
    write(tmp_path, FLOW, "# F", "", "### Starting in a side checkout", "", "Run `cd <path> &&"
          " claude`.", "", "## Next phase", "", "claude \"/orchestrator:next\"")
    write(tmp_path, "GLOSSARY.md", "**Side checkout**:", "A worktree.", "", "**Other**:", RECORDED)

    assert scan_side_checkout_issue(str(tmp_path)) == [
        QUICK + ": step 1 does not name side-checkout issue",
        QUICK + ": ## Starting in a side checkout does not prefill claude"
                " \"/orchestrator:quick-implement <issue>\"",
        QUICK + ": ## Starting in a side checkout does not pass --issue",
        FLOW + ": ### Starting in a side checkout does not prefill claude \"/orchestrator:next\"",
        NO_SENTENCE]


def test_skills_and_a_glossary_that_carry_the_recorded_issue_are_spared(tmp_path):
    side_checkout_root(tmp_path)

    assert scan_side_checkout_issue(str(tmp_path)) == []


NO_STEP_1 = QUICK + ": step 1 does not name side-checkout issue"
NO_QUICK_PREFILL = (QUICK + ": ## Starting in a side checkout does not prefill claude"
                            " \"/orchestrator:quick-implement <issue>\"")
NO_ISSUE_FLAG = QUICK + ": ## Starting in a side checkout does not pass --issue"
NO_FLOW_PREFILL = (FLOW + ": ### Starting in a side checkout does not prefill claude"
                          " \"/orchestrator:next\"")
QUICK_BREAKS = [NO_STEP_1, NO_QUICK_PREFILL, NO_ISSUE_FLAG]


def test_empty_side_checkout_skills_are_flagged_for_each_site_they_lack(tmp_path):
    write(tmp_path, QUICK, raw="")
    write(tmp_path, FLOW, raw="")
    write(tmp_path, "GLOSSARY.md", raw="")

    assert scan_side_checkout_issue(str(tmp_path)) == [
        *QUICK_BREAKS, NO_FLOW_PREFILL, NO_SENTENCE]


@pytest.mark.parametrize("missing, found", [
    (QUICK, [QUICK + ": missing", NO_FLOW_PREFILL, NO_SENTENCE]),
    (FLOW, [*QUICK_BREAKS, FLOW + ": missing", NO_SENTENCE]),
])
def test_a_missing_side_checkout_skill_is_reported_and_the_other_and_the_glossary_still_judged(
        tmp_path, missing, found):
    for name in (QUICK, FLOW, "GLOSSARY.md"):
        if name != missing:
            write(tmp_path, name, raw="")

    assert scan_side_checkout_issue(str(tmp_path)) == found


@pytest.mark.parametrize("unread, found", [
    (QUICK, [QUICK + ": could not be read, so its step 1 and ## Starting in a side checkout"
                     " section is unchecked", NO_FLOW_PREFILL, NO_SENTENCE]),
    (FLOW, [*QUICK_BREAKS, FLOW + ": could not be read, so its ### Starting in a side checkout"
                                  " section is unchecked", NO_SENTENCE]),
])
def test_an_unreadable_side_checkout_skill_is_reported_and_the_other_and_the_glossary_still_judged(
        tmp_path, monkeypatch, unread, found):
    for name in (QUICK, FLOW, "GLOSSARY.md"):
        write(tmp_path, name, raw="")
    unreadable(monkeypatch, str(tmp_path / unread))

    assert scan_side_checkout_issue(str(tmp_path)) == found


# --- orch-interview's Closing section (#1980) ---------------------------------

INTERVIEW = "skills/orch-interview/SKILL.md"


def test_a_missing_closing_section_is_left_to_the_required_headings_check(tmp_path):
    write(tmp_path, INTERVIEW, "# I", "", "## The interview")

    assert scan_interview_closing(str(tmp_path)) == []


def test_a_missing_interview_skill_is_left_to_the_required_headings_check(tmp_path):
    assert scan_interview_closing(str(tmp_path)) == []


def test_an_unreadable_interview_skill_leaves_its_closing_section_unchecked(tmp_path, monkeypatch):
    unreadable(monkeypatch, str(write(tmp_path, INTERVIEW, "# I")))

    assert scan_interview_closing(str(tmp_path)) == [
        INTERVIEW + ": could not be read, so its ## Closing section is unchecked"]


def test_a_closing_section_with_three_numbered_route_options_is_flagged(tmp_path):
    write(tmp_path, INTERVIEW, "# I", "", "## Closing", "", "1. a", "2. b", "3. c")

    assert scan_interview_closing(str(tmp_path)) == [
        INTERVIEW + ": the ## Closing section has 3 numbered route options, not 4"]


def test_four_numbered_route_options_in_the_closing_section_are_spared(tmp_path):
    write(tmp_path, INTERVIEW, "# I", "", "## Closing", "", "1. a", "2. b", "   3. c", "4. d", "",
          "## Next", "", "5. e")

    assert scan_interview_closing(str(tmp_path)) == []
