"""The docs linter's names-a-phrase rule, orch.docs_lint.phrases, in process on
tmp_path roots: each listed file, or section of one, names its phrase, read
flattened so a phrase wrapped across lines still counts - the rule behind the
Agent settings, stdin, long-command, autopilot docs, PR-writing, turn-final
reply, issue labels, branch verification, Zen of Python readers and local
flaky rule checks.
Every fixture self-test the bash rule held carries over; each test asserts
only what the rule returns, or what a run of its registry checks prints and
exits with."""
from __future__ import annotations

import pytest

from conftest import answered, lint_section, write
from orch import docs_lint
from orch.docs_lint import phrases
from orch.docs_lint.checks import Check
from orch.docs_lint.phrases import PR_WRITING_SITES, Site, scan_names_phrase

PR_WRITING = "docs/pr-writing.md"


def test_a_site_that_never_names_the_phrase_or_lacks_its_section_is_flagged(tmp_path):
    write(tmp_path, "skills/orch-flow/phase-implement.md", "# Phase: implement", "", "Open the PR.")
    write(tmp_path, "skills/orch-flow/SKILL.md", "# F", "", "### Phase: review", "",
          "See `docs/pr-writing.md`.")
    write(tmp_path, "skills/orch-quick-implement/SKILL.md", "# Q", "", "## 7. Open the PR", "",
          "Write it per", "`docs/pr-writing.md`.")
    write(tmp_path, "skills/orch-release/SKILL.md", "# R", "", "Write the summary.")
    write(tmp_path, "agents/orch-closer.md", "# C", "", "## Filing", "", "File.")
    for site in ("skills/orch-review-pass/SKILL.md", "skills/orch-sync/SKILL.md"):
        write(tmp_path, site, "# S", "", "Post per `docs/pr-writing.md`.")
    write(tmp_path, "agents/orch-fixer.md", "# X", "", "## Checking the PR body", "",
          "Check the human layer per `docs/pr-writing.md`.")

    assert scan_names_phrase(str(tmp_path), PR_WRITING_SITES, PR_WRITING) == [
        "skills/orch-flow/phase-implement.md: does not name docs/pr-writing.md",
        "skills/orch-release/SKILL.md: does not name docs/pr-writing.md",
        "agents/orch-closer.md: no ## The PR comment section"]


def test_a_section_that_names_the_phrase_only_outside_it_is_flagged(tmp_path):
    write(tmp_path, "skills/orch-review/SKILL.md", "# R", "", "## The iteration", "",
          "Look at CI.", "", "## Other", "", "Run `review ci --no-wait`.")
    site = Site("skills/orch-review/SKILL.md", "## The iteration")

    assert scan_names_phrase(str(tmp_path), (site,), "review ci --no-wait") == [
        "skills/orch-review/SKILL.md: ## The iteration does not name review ci --no-wait"]


def test_a_whole_file_site_that_does_not_name_the_phrase_is_flagged(tmp_path):
    write(tmp_path, "skills/orch-interview/SKILL.md", "# I", "", "Read each issue first.")

    assert scan_names_phrase(str(tmp_path), (Site("skills/orch-interview/SKILL.md"),),
                             "issue labels") == [
        "skills/orch-interview/SKILL.md: does not name issue labels"]


def test_a_missing_file_is_flagged_as_not_naming_the_phrase_or_lacking_its_section(tmp_path):
    assert scan_names_phrase(str(tmp_path), (Site("GLOSSARY.md"), Site("docs/a.md", "## A")),
                             "x") == [
        "GLOSSARY.md: does not name x", "docs/a.md: no ## A section"]


def test_sites_naming_the_phrase_wrapped_across_lines_or_not_are_spared(tmp_path):
    write(tmp_path, "skills/orch-interview/SKILL.md", "# I", "", "Run orch.sh issue", "labels <n>.")
    write(tmp_path, "docs/a.md", "# A", "", "## Padded  ", "", "Run the `--host",
          "junie` sync.")

    assert scan_names_phrase(str(tmp_path), (Site("skills/orch-interview/SKILL.md"),
                                             Site("docs/a.md", "## Padded")),
                             "issue labels") == [
        "docs/a.md: ## Padded does not name issue labels"]
    assert scan_names_phrase(str(tmp_path), (Site("docs/a.md", "## Padded"),),
                             "--host junie") == []


# --- the registry's checks ----------------------------------------------------

def test_a_run_of_the_phrase_checks_prints_each_ok_and_fail_under_its_header(
        tmp_path, lint_env, capsys):
    root = tmp_path / "root"
    write(root, "GLOSSARY.md", "**Turn-final reply**:", "The last reply of a turn.")
    checks = lint_section("the turn-final reply (#1562)", of=phrases)

    code, out, err = answered(capsys, docs_lint.main([], str(root), checks))

    assert (code, err) == (1, "")
    assert out.startswith("\nthe turn-final reply (#1562)\n"
                          "  FAIL each turn-final reply site names docs/turn-final-reply.md\n"
                          "     skills/orch-finding-triage/SKILL.md: no ## 3. Propose one batch per"
                          " source PR section\n")
    assert out.endswith("  ok   the glossary defines Turn-final reply\n\n1 passed, 12 failed\n")


ANTIGRAVITY_README = "docs/antigravity/README.md"
SUBAGENTS = "## Subagents and agent settings"


def antigravity_readme_checks():
    """The host capability table's phrase checks on the Antigravity
    README."""
    return [check for check in lint_section("host capability table", of=phrases)
            if isinstance(check, Check) and check.args[0][0].file == ANTIGRAVITY_README]


def test_the_antigravity_readme_checks_flag_a_subagents_section_naming_none_of_its_phrases(
        tmp_path, lint_env, capsys):
    root = tmp_path / "root"
    write(root, ANTIGRAVITY_README, "# A", "", SUBAGENTS, "", "Copies are written for you.",
          "", "## Other", "", "Run `orch.sh agent sync --host antigravity`, then"
          " `orch.sh doctor`.")

    code, out, _ = answered(capsys, docs_lint.main([], str(root), antigravity_readme_checks()))

    assert code == 1
    assert [line.strip() for line in out.splitlines() if line.startswith("     ")] == [
        "%s: %s does not name %s" % (ANTIGRAVITY_README, SUBAGENTS, phrase)
        for phrase in ("--host antigravity", "agent sync", "orch.sh doctor")]


def test_the_antigravity_readme_checks_pass_a_subagents_section_naming_its_phrases(
        tmp_path, lint_env, capsys):
    root = tmp_path / "root"
    write(root, ANTIGRAVITY_README, "# A", "", SUBAGENTS, "", "Run `orch.sh agent sync",
          "--host antigravity`; `orch.sh doctor` reports drift.")

    code, out, _ = answered(capsys, docs_lint.main([], str(root), antigravity_readme_checks()))

    assert (code, out.endswith("\n3 passed, 0 failed\n")) == (0, True)


ZEN_DOC = "docs/zen-of-python.md"
ZEN_PREFIX = "zen of python | possible"
STANDARDS_REVIEWER = "agents/orch-reviewer-standards.md"
ZEN_READERS = (STANDARDS_REVIEWER, "agents/orch-implementer.md", "agents/orch-fixer.md",
               "agents/orch-code-auditor.md", "skills/orch-audit-code/SKILL.md")


def plant_zen_readers(root, omit=None):
    """The five Zen of Python readers, each naming the doc, the Standards
    reviewer its Source prefix too - but for <omit>, a (file, phrase) pair
    whose phrase that file leaves out."""
    for name in ZEN_READERS:
        phrases_named = [ZEN_DOC] + ([ZEN_PREFIX] if name == STANDARDS_REVIEWER else [])
        named = [phrase for phrase in phrases_named if (name, phrase) != omit]
        write(root, name, "# R", "", *["Read `%s`." % phrase for phrase in named])


def test_the_zen_readers_check_passes_every_reader_naming_the_doc_and_the_source_prefix(
        tmp_path, lint_env, capsys):
    root = tmp_path / "root"
    plant_zen_readers(root)

    code, out, _ = answered(capsys, docs_lint.main(
        [], str(root), lint_section("the Zen of Python's readers (#4524)", of=phrases)))

    assert (code, out.endswith("\n2 passed, 0 failed\n")) == (0, True)


@pytest.mark.parametrize("omit", [(name, ZEN_DOC) for name in ZEN_READERS]
                         + [(STANDARDS_REVIEWER, ZEN_PREFIX)])
def test_the_zen_readers_check_fails_a_reader_that_stops_naming_its_phrase(
        tmp_path, lint_env, capsys, omit):
    root = tmp_path / "root"
    plant_zen_readers(root, omit=omit)

    code, out, _ = answered(capsys, docs_lint.main(
        [], str(root), lint_section("the Zen of Python's readers (#4524)", of=phrases)))

    assert code == 1
    assert [line.strip() for line in out.splitlines() if line.startswith("     ")] == [
        "%s: does not name %s" % omit]


FLAKY_HEADER = "the local flaky rule (#4434)"
FLAKY_RULE = "flaky only after the failing test was rerun"
NARROWEST = "the narrowest command the repo's instructions give for running it"
FIXER = "agents/orch-fixer.md"
FLAKY_AGENTS = ("agents/orch-implementer.md", FIXER, "agents/orch-resolver.md")
CI_FOUND = "## A CI-found failure"
STEPS = "## Steps"
# How each narrowest-command site is named in a failure line, in check order.
NARROWEST_SITES = ("agents/orch-implementer.md:", "%s: %s" % (FIXER, STEPS),
                   "agents/orch-resolver.md:", "%s: %s" % (FIXER, CI_FOUND))
NEW_RULE = ("A local test failure is reported as flaky only after the failing test was",
            "rerun, by the narrowest command the repo's instructions give for running",
            "it, at least 3 times and passed every time; otherwise it is a failure.")
HALF_RULE = ("A local test failure is reported as flaky only after the failing test was",
             "rerun alone at least 3 times and passed every time; otherwise it is a",
             "failure.")
OLD_RULE = ("A local test failure is reported as flaky only after its section was",
            "rerun alone at least 3 times and passed every time; otherwise it is a",
            "failure.")
NEW_CI_RERUN = ("Rerun the failing test, by the narrowest command the repo's",
                "instructions give for running it.")
OLD_CI_RERUN = ("Rerun the failing test, by the narrowest command the repo's",
                "instructions give for running one test or section.")


def plant_flaky_agents(root, rule, ci_rerun):
    """The three agents stating the local flaky rule in <rule>'s words, the
    fixer's A CI-found failure section its rerun in <ci_rerun>'s."""
    for name in FLAKY_AGENTS:
        ci_section = ("", CI_FOUND, "", *ci_rerun) if name == FIXER else ()
        write(root, name, "# A", "", STEPS, "", *rule, *ci_section)


def flaky_rule_failures(root, capsys):
    """(exit code, each failure line) of a run of the flaky rule's checks
    on <root>."""
    code, out, _ = answered(capsys, docs_lint.main(
        [], str(root), lint_section(FLAKY_HEADER, of=phrases)))
    return code, [line.strip() for line in out.splitlines() if line.startswith("     ")]


def test_the_flaky_rule_check_passes_agents_naming_the_failing_test_and_its_narrowest_command(
        tmp_path, lint_env, capsys):
    root = tmp_path / "root"
    plant_flaky_agents(root, NEW_RULE, NEW_CI_RERUN)

    assert flaky_rule_failures(root, capsys) == (0, [])


def test_the_flaky_rule_check_fails_every_site_still_rerunning_a_section(
        tmp_path, lint_env, capsys):
    root = tmp_path / "root"
    plant_flaky_agents(root, OLD_RULE, OLD_CI_RERUN)

    assert flaky_rule_failures(root, capsys) == (1, [
        "%s: does not name %s" % (name, FLAKY_RULE) for name in FLAKY_AGENTS] + [
        "%s does not name %s" % (site, NARROWEST) for site in NARROWEST_SITES])


def test_the_flaky_rule_check_fails_a_fixer_flaky_rule_the_ci_found_rerun_cannot_stand_in_for(
        tmp_path, lint_env, capsys):
    root = tmp_path / "root"
    plant_flaky_agents(root, NEW_RULE, NEW_CI_RERUN)
    write(root, FIXER, "# A", "", STEPS, "", *HALF_RULE, "", CI_FOUND, "", *NEW_CI_RERUN)

    assert flaky_rule_failures(root, capsys) == (1, [
        "%s: %s does not name %s" % (FIXER, STEPS, NARROWEST)])
