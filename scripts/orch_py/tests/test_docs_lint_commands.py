"""The docs linter's commands, CLI nouns and gh calls rules,
orch.docs_lint.commands, in process on tmp_path roots: every plugin command a
skill or agent offers has a command file, no command runs orch.sh itself and
each is a thin route to an orch- skill section that exists (#127), no skill or
agent calls a sub-issue endpoint (#179), every gh call in one passes -R (#520),
and every noun orch.sh routes, with its verbs, is in the CLI conventions. Each
test asserts only what a rule returns, or what a run of their registry checks
prints and exits with."""
from __future__ import annotations

import pytest

from conftest import answered, lint_section, unreadable, write
from orch import base, cli, docs_lint, redo, side_checkout, ticket_worktree
from orch.docs_lint import commands
from orch.docs_lint.commands import (scan_cli_nouns, scan_command_routes, scan_command_runs_orch,
                                     scan_offered_commands, scan_subissue_endpoints,
                                     scan_unpinned_gh)

ORCH_LINE = 'ORCH="${CLAUDE_PLUGIN_ROOT}/scripts/orch.sh"'


# --- offered commands have a command file (#127) ------------------------------

def test_a_skill_an_agent_and_a_reference_file_offering_a_command_with_no_file_are_flagged(
        tmp_path):
    write(tmp_path, "skills/orch-x/SKILL.md", "Offer `/orchestrator:abort`.")
    write(tmp_path, "agents/orch-z.md", "Offer `/orchestrator:nope 12`.")
    write(tmp_path, "skills/orch-y/SKILL.md", "Offer `/orchestrator:status`.")
    write(tmp_path, "skills/orch-y/ref.md", "Offer `/orchestrator:gone`.")
    write(tmp_path, "commands/status.md", raw="")

    assert scan_offered_commands(str(tmp_path)) == [
        "skills/orch-x/SKILL.md: offers /orchestrator:abort, which has no commands/abort.md",
        "skills/orch-y/ref.md: offers /orchestrator:gone, which has no commands/gone.md",
        "agents/orch-z.md: offers /orchestrator:nope, which has no commands/nope.md"]


def test_a_file_offering_commands_is_flagged_once_per_missing_command_in_byte_order(tmp_path):
    write(tmp_path, "agents/orch-a.md", "Run `/orchestrator:spec-review` or `/orchestrator:spec`.",
          "Then `/orchestrator:spec` again.")

    assert scan_offered_commands(str(tmp_path)) == [
        "agents/orch-a.md: offers /orchestrator:spec, which has no commands/spec.md",
        "agents/orch-a.md: offers /orchestrator:spec-review, which has no"
        " commands/spec-review.md"]


def test_a_command_with_a_command_file_is_spared(tmp_path):
    write(tmp_path, "skills/orch-y/SKILL.md", "Offer `/orchestrator:status`.")
    write(tmp_path, "commands/status.md", raw="")

    assert scan_offered_commands(str(tmp_path)) == []


# --- no command runs orch.sh itself (#127) ------------------------------------

def test_a_command_running_orch_sh_itself_is_flagged_and_a_routing_one_is_spared(tmp_path):
    write(tmp_path, "commands/status.md", ORCH_LINE)
    write(tmp_path, "commands/doctor.md",
          "Invoke `orchestrator:orch-flow` and follow its **Status** section.")
    write(tmp_path, "commands/flow.md", 'Run `bash "$ORCH" init`.')

    assert scan_command_runs_orch(str(tmp_path)) == [
        "commands/flow.md: runs orch.sh itself", "commands/status.md: runs orch.sh itself"]


# --- every command is a thin route (#127) -------------------------------------

def routes_root(root):
    """The routes fixture: an orch-flow skill with a Status section and an
    orch-y skill with a Solo run section, and a command for each way a route
    can break or hold."""
    write(root, "skills/orch-flow/SKILL.md", "## Status")
    write(root, "skills/orch-y/SKILL.md", "## Solo run")
    write(root, "commands/doctor.md",
          "Invoke `orchestrator:orch-flow` and follow its **Doctor** section.")
    write(root, "commands/none.md", "Do the thing.")
    write(root, "commands/w.md", "Invoke `orchestrator:orch-w` and follow it.")
    write(root, "commands/status.md",
          "Invoke `orchestrator:orch-flow` and follow its **Status** section.")
    write(root, "commands/whole.md", "Invoke `orchestrator:orch-y` and follow it.")
    # A command may route to a named section of a skill other than orch-flow
    # (spec-review, #185) - that section must exist in that skill.
    write(root, "commands/deep.md", "Invoke `orchestrator:orch-y` and follow its **Deep run**",
          "section.")
    write(root, "commands/solo.md", "Invoke `orchestrator:orch-y` and follow its **Solo run**",
          "section.")


def test_a_route_to_no_skill_a_missing_skill_or_a_missing_section_is_flagged(tmp_path):
    routes_root(tmp_path)

    assert scan_command_routes(str(tmp_path)) == [
        "commands/deep.md: routes to a missing orch-y section: Deep run",
        "commands/doctor.md: routes to a missing orch-flow section: Doctor",
        "commands/none.md: routes to no orch- skill",
        "commands/w.md: routes to a missing skill: orch-w"]


def test_a_route_to_a_section_whose_heading_ends_in_trailing_whitespace_is_spared(tmp_path):
    write(tmp_path, "skills/orch-y/SKILL.md", "## Solo run", "", "## Padded run  ")
    write(tmp_path, "commands/padded.md",
          "Invoke `orchestrator:orch-y` and follow its **Padded run** section.")

    assert scan_command_routes(str(tmp_path)) == []


def test_a_routed_skill_that_cannot_be_read_is_reported_and_its_section_unjudged(
        tmp_path, monkeypatch):
    skill = write(tmp_path, "skills/orch-y/SKILL.md", "## Solo run")
    write(tmp_path, "commands/solo.md", "Invoke `orchestrator:orch-y` and follow its **Solo run**",
          "section.")
    unreadable(monkeypatch, str(skill))

    assert scan_command_routes(str(tmp_path)) == [
        "skills/orch-y/SKILL.md: could not be read, so commands/solo.md's routed section is"
        " unchecked"]


def test_only_a_commands_first_route_is_judged(tmp_path):
    write(tmp_path, "skills/orch-y/SKILL.md", "## Solo run")
    write(tmp_path, "commands/two.md", "Invoke `orchestrator:orch-y` and follow it.",
          "Or `orchestrator:orch-gone` and follow it.")

    assert scan_command_routes(str(tmp_path)) == []


# --- sub-issue endpoints (#179) -----------------------------------------------

def test_an_agent_or_skill_calling_a_sub_issue_endpoint_is_flagged_and_ticket_parent_is_not(
        tmp_path):
    write(tmp_path, "agents/orch-a.md", "Run `gh api repos/o/r/issues/7/parent`.")
    write(tmp_path, "skills/orch-x/SKILL.md", "Fine.",
          "Run `gh api repos/o/r/issues/7/sub_issues`.")
    write(tmp_path, "skills/orch-x/nested/ref.md", "Read issues/7/sub_issues directly.")
    write(tmp_path, "agents/orch-b.md", 'Run `bash "$ORCH" ticket parent 7`.')

    assert scan_subissue_endpoints(str(tmp_path)) == [
        "agents/orch-a.md:1: calls a sub-issue endpoint",
        "skills/orch-x/SKILL.md:2: calls a sub-issue endpoint",
        "skills/orch-x/nested/ref.md:1: calls a sub-issue endpoint"]


def test_a_root_with_no_agents_or_skills_calls_no_sub_issue_endpoint(tmp_path):
    assert scan_subissue_endpoints(str(tmp_path)) == []


# --- gh calls pinned to the repo (#520) ---------------------------------------

def test_a_gh_call_without_r_is_flagged_even_wrapped_across_lines(tmp_path):
    write(tmp_path, "agents/orch-a.md", "Read it: `gh issue view <n> --json body`.")
    write(tmp_path, "skills/orch-x/SKILL.md", "Read it (`gh issue", "  view <n>`).")

    assert scan_unpinned_gh(str(tmp_path)) == [
        "agents/orch-a.md: gh call without -R: gh issue view <n> --json body",
        "skills/orch-x/SKILL.md: gh call without -R: gh issue view <n>"]


def test_a_bare_gh_command_in_running_text_or_a_call_with_r_or_repo_is_spared(tmp_path):
    write(tmp_path, "agents/orch-b.md",
          "Nothing calls `gh issue create` or `gh label create` directly.",
          'Read it: `gh issue view <n> -R "$repo" --json body`.',
          "Or `gh pr view --repo=o/r <n>`.")

    assert scan_unpinned_gh(str(tmp_path)) == []


def test_every_unpinned_call_in_a_file_is_flagged_and_a_nested_skill_file_is_read(tmp_path):
    write(tmp_path, "skills/orch-x/deep/ref.md",
          "Run `gh pr list --state open | sort` then `gh issue close \"$n\"; done`.")

    assert scan_unpinned_gh(str(tmp_path)) == [
        "skills/orch-x/deep/ref.md: gh call without -R: gh pr list --state open ",
        'skills/orch-x/deep/ref.md: gh call without -R: gh issue close "$n"']


# --- routed nouns and their verbs are in the CLI conventions ------------------

CONVENTIONS = "docs/agents/cli-conventions.md"


def routes(monkeypatch, *nouns, aliases=None):
    """orch.cli routing <nouns>, and <aliases> - none by default - as its
    other spellings."""
    monkeypatch.setattr(cli, "NOUNS", {noun: None for noun in nouns})
    monkeypatch.setattr(cli, "ALIASES", aliases or {})


def test_a_routed_noun_in_neither_the_table_nor_exceptions_is_flagged(tmp_path, monkeypatch):
    routes(monkeypatch, "base", "redo", "help", "widget",
           aliases={"-h": "help", "--help": "help"})
    monkeypatch.setattr(base, "OPS", "set")
    write(tmp_path, CONVENTIONS, "# CLI", "", "## Current nouns", "", "| Noun | Verbs |",
          "| --- | --- |", "| `base` | `set` |", "",
          "widget is mentioned here but not in the table.", "", "## Exceptions", "",
          "- `help`, and `redo review` / `redo spec`.")

    assert scan_cli_nouns(str(tmp_path)) == [
        CONVENTIONS + ": routed noun widget is in neither the Current nouns table nor Exceptions"]


def test_an_alias_is_a_routed_noun_but_an_option_spelling_is_not(tmp_path, monkeypatch):
    routes(monkeypatch, "help", aliases={"-h": "help", "health": "doctor"})
    write(tmp_path, CONVENTIONS, "## Current nouns", "", "## Exceptions", "", "- `help`.")

    assert scan_cli_nouns(str(tmp_path)) == [
        CONVENTIONS + ": routed noun health is in neither the Current nouns table nor Exceptions"]


def verbs_doc(root):
    """The verbs fixture's CLI conventions: rows for base, ticket-worktree and
    side-checkout, doctor a bare global command and redo's verbs named in
    Exceptions."""
    write(root, CONVENTIONS, "# CLI", "", "## Current nouns", "", "| Noun | Verbs |",
          "| --- | --- |", "| `base` | `set`, `show`, `clear` |",
          "| `ticket-worktree` | `go`, `stop` |", "| `side-checkout` | `spin`, `halt` |", "",
          "## Exceptions", "", "- **Bare global commands**: `doctor`.",
          "- **`redo review` / `redo spec`**: not ops belonging to a `redo` noun.")


def test_each_verb_out_of_step_with_its_row_or_exceptions_is_flagged_naming_its_module(
        tmp_path, monkeypatch):
    routes(monkeypatch, "base", "redo", "doctor", "ticket-worktree", "side-checkout")
    monkeypatch.setattr(base, "OPS", "set|show|extra")
    monkeypatch.setattr(redo, "OPS", "review|spec|zap")
    monkeypatch.setattr(ticket_worktree, "OPS", "go|stop")
    monkeypatch.setattr(side_checkout, "OPS", "spin|stop")
    verbs_doc(tmp_path)

    assert scan_cli_nouns(str(tmp_path)) == [
        CONVENTIONS + ": base verb extra is dispatched but in neither its Current nouns row nor"
        " Exceptions",
        CONVENTIONS + ": base verb clear is in its Current nouns row but"
        " scripts/orch_py/orch/base.py no longer dispatches it",
        CONVENTIONS + ": redo verb zap is dispatched but in neither its Current nouns row nor"
        " Exceptions",
        CONVENTIONS + ": side-checkout verb stop is dispatched but in neither its Current nouns"
        " row nor Exceptions",
        CONVENTIONS + ": side-checkout verb halt is in its Current nouns row but"
        " scripts/orch_py/orch/side_checkout.py no longer dispatches it"]


def test_nouns_whose_verbs_match_their_row_exceptions_or_bare_bullet_are_spared(
        tmp_path, monkeypatch):
    routes(monkeypatch, "base", "redo", "doctor", "ticket-worktree")
    monkeypatch.setattr(base, "OPS", "set|show|clear")
    monkeypatch.setattr(redo, "OPS", "review|spec")
    monkeypatch.setattr(ticket_worktree, "OPS", "go|stop")
    verbs_doc(tmp_path)

    assert scan_cli_nouns(str(tmp_path)) == []


def test_a_row_noun_with_no_module_dispatches_none_of_its_row_verbs(tmp_path, monkeypatch):
    routes(monkeypatch, "ghost")
    write(tmp_path, CONVENTIONS, "## Current nouns", "", "| `ghost` | `boo` |", "",
          "## Exceptions")

    assert scan_cli_nouns(str(tmp_path)) == [
        CONVENTIONS + ": ghost verb boo is in its Current nouns row but"
        " scripts/orch_py/orch/ghost.py no longer dispatches it"]


@pytest.mark.parametrize("ops", [None, ["set", "show"], "set|Show", ""])
def test_a_noun_module_with_no_ops_string_of_verbs_dispatches_none(tmp_path, monkeypatch, ops):
    routes(monkeypatch, "base")
    if ops is None:
        monkeypatch.delattr(base, "OPS")
    else:
        monkeypatch.setattr(base, "OPS", ops)
    write(tmp_path, CONVENTIONS, "## Current nouns", "", "| `base` | `set` |", "",
          "## Exceptions")

    assert scan_cli_nouns(str(tmp_path)) == [
        CONVENTIONS + ": base verb set is in its Current nouns row but"
        " scripts/orch_py/orch/base.py no longer dispatches it"]


def test_a_root_with_no_cli_conventions_flags_every_routed_noun(tmp_path, monkeypatch):
    routes(monkeypatch, "base", aliases={"health": "doctor"})

    assert scan_cli_nouns(str(tmp_path)) == [
        CONVENTIONS + ": routed noun base is in neither the Current nouns table nor Exceptions",
        CONVENTIONS + ": routed noun health is in neither the Current nouns table nor Exceptions"]


# --- the registry's checks ----------------------------------------------------

def test_a_run_of_the_commands_checks_prints_each_ok_and_fail_under_their_headers(
        tmp_path, lint_env, capsys, monkeypatch):
    routes(monkeypatch, "base")
    monkeypatch.setattr(base, "OPS", "set")
    root = tmp_path / "root"
    write(root, "skills/orch-flow/SKILL.md", "## Status", "Offer `/orchestrator:status`.")
    write(root, "commands/status.md",
          "Invoke `orchestrator:orch-flow` and follow its **Status** section.")
    write(root, "agents/orch-a.md", "Read it: `gh issue view <n> --json body`.")
    write(root, CONVENTIONS, "## Current nouns", "", "| `base` | `set` |", "", "## Exceptions")
    checks = lint_section("host capabilities (#127)", "sub-issue endpoints (#179)",
                          "gh calls pinned to the repo (#520)",
                          "routed nouns and their verbs are in the CLI conventions", of=commands)

    assert answered(capsys, docs_lint.main([], str(root), checks)) == (
        1, "\nhost capabilities (#127)\n"
           "  ok   every plugin command a skill or agent offers has a command file\n"
           "  ok   no command runs orch.sh itself\n"
           "  ok   every command is a thin route to an orch- skill section that exists\n"
           "\nsub-issue endpoints (#179)\n"
           "  ok   no agent or skill calls a sub-issue endpoint\n"
           "\ngh calls pinned to the repo (#520)\n"
           "  FAIL every gh call in an agent or skill passes -R\n"
           "     agents/orch-a.md: gh call without -R: gh issue view <n> --json body\n"
           "\nrouted nouns and their verbs are in the CLI conventions\n"
           "  ok   every noun orch.sh routes, and every verb it dispatches, is in the CLI"
           " conventions table or its Exceptions\n"
           "\n5 passed, 1 failed\n", "")
