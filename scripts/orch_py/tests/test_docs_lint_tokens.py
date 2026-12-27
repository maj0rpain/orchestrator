"""The docs linter's names-a-token rule, orch.docs_lint.tokens, in process on
tmp_path roots: each listed file, or section of one, names its token, read
flattened so a token wrapped across lines still counts - the rule behind the
Agent settings, stdin, long-command, autopilot docs, PR-writing, turn-final
reply, issue labels, branch verification and Zen of Python readers checks.
Each test asserts only what the rule returns."""
from __future__ import annotations

import pytest

from conftest import unreadable, write
from orch.docs_lint.tokens import PR_WRITING_SITES, Site, scan_names_token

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

    assert scan_names_token(str(tmp_path), PR_WRITING_SITES, PR_WRITING) == [
        "skills/orch-flow/phase-implement.md: does not name docs/pr-writing.md",
        "skills/orch-release/SKILL.md: does not name docs/pr-writing.md",
        "agents/orch-closer.md: no ## The PR comment section"]


def test_a_section_that_names_the_phrase_only_outside_it_is_flagged(tmp_path):
    write(tmp_path, "skills/orch-review/SKILL.md", "# R", "", "## The iteration", "",
          "Look at CI.", "", "## Other", "", "Run `review ci --no-wait`.")
    site = Site("skills/orch-review/SKILL.md", "## The iteration")

    assert scan_names_token(str(tmp_path), (site,), "review ci --no-wait") == [
        "skills/orch-review/SKILL.md: ## The iteration does not name review ci --no-wait"]


def test_a_whole_file_site_that_does_not_name_the_phrase_is_flagged(tmp_path):
    write(tmp_path, "skills/orch-interview/SKILL.md", "# I", "", "Read each issue first.")

    assert scan_names_token(str(tmp_path), (Site("skills/orch-interview/SKILL.md"),),
                            "issue labels") == [
        "skills/orch-interview/SKILL.md: does not name issue labels"]


WHOLE_FILE = Site("docs/a.md")
SECTION = Site("docs/a.md", "## A")


@pytest.mark.parametrize("site", [WHOLE_FILE, SECTION], ids=["whole file", "section"])
def test_a_missing_file_is_flagged_as_missing(tmp_path, site):
    assert scan_names_token(str(tmp_path), (site,), "agent sync") == ["docs/a.md: missing"]


@pytest.mark.parametrize("site, unchecked", [
    (WHOLE_FILE, "whether it names agent sync"),
    (SECTION, "its ## A section"),
], ids=["whole file", "section"])
def test_an_unreadable_file_is_flagged_by_the_section_or_token_left_unchecked(
        tmp_path, monkeypatch, site, unchecked):
    unreadable(monkeypatch, str(write(tmp_path, "docs/a.md", "## A", "", "Run agent sync.")))

    assert scan_names_token(str(tmp_path), (site,), "agent sync") == [
        "docs/a.md: could not be read, so %s is unchecked" % unchecked]


@pytest.mark.parametrize("site, found", [
    (WHOLE_FILE, "docs/a.md: does not name agent sync"),
    (SECTION, "docs/a.md: no ## A section"),
], ids=["whole file", "section"])
def test_an_empty_file_is_flagged_as_not_naming_the_phrase_or_lacking_its_section(
        tmp_path, site, found):
    write(tmp_path, "docs/a.md", raw="")

    assert scan_names_token(str(tmp_path), (site,), "agent sync") == [found]


@pytest.mark.parametrize("site, token, found", [
    (WHOLE_FILE, "agent sync", []),
    (WHOLE_FILE, "agent get", ["docs/a.md: does not name agent get"]),
    (SECTION, "agent sync", []),
    (SECTION, "agent get", ["docs/a.md: ## A does not name agent get"]),
], ids=["whole file naming it", "whole file not", "section naming it", "section not"])
def test_a_file_holding_a_nul_byte_is_judged_on_its_lines(tmp_path, site, token, found):
    write(tmp_path, "docs/a.md", raw="## A\n\0\nRun agent sync.\n")

    assert scan_names_token(str(tmp_path), (site,), token) == found


def test_a_missing_file_listed_at_two_sites_is_flagged_at_each_beside_the_others_findings(
        tmp_path):
    write(tmp_path, "docs/b.md", "# B")

    assert scan_names_token(str(tmp_path), (SECTION, Site("docs/b.md"), Site("docs/a.md", "## B")),
                            "agent sync") == [
        "docs/a.md: missing", "docs/b.md: does not name agent sync", "docs/a.md: missing"]


def test_sites_naming_the_phrase_wrapped_across_lines_or_not_are_spared(tmp_path):
    write(tmp_path, "skills/orch-interview/SKILL.md", "# I", "", "Run orch.sh issue", "labels <n>.")
    write(tmp_path, "docs/a.md", "# A", "", "## Padded  ", "", "Run the `--host",
          "junie` sync.")

    assert scan_names_token(str(tmp_path), (Site("skills/orch-interview/SKILL.md"),
                                            Site("docs/a.md", "## Padded")),
                            "issue labels") == [
        "docs/a.md: ## Padded does not name issue labels"]
    assert scan_names_token(str(tmp_path), (Site("docs/a.md", "## Padded"),),
                            "--host junie") == []
