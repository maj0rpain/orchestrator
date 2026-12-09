"""The docs linter's names rules, orch.docs_lint.names, in process on
tmp_path roots - git repos where a rule reads the tracked files, save the one
in no repository that makes the listing fail: old skill and command names, commands named after a host built-in, old glossary names, the
skill directories' prefix and name lines, and backticked orch- names that
resolve. Each test asserts only what a rule returns, or what a run of their
registry checks prints and exits with."""
from __future__ import annotations

import pytest

from conftest import answered, git_repo, lint_section, write, write_files, write_staged
from literal_runs import uncovered
from orch import docs_lint
from orch.docs_lint import names
from orch.docs_lint.names import (scan_builtin_command_names, scan_old_glossary_names,
                                  scan_old_names, scan_orch_names, scan_skill_names)

OLD = "old skill or command name"


def tracked(root, files, untracked=()):
    """<root> a git repo holding <files> (path: text) tracked and the
    <untracked> files (path: text) beside them: its path, a str."""
    git_repo(root)
    write_staged(root, files)
    write_files(root, dict(untracked))
    return str(root)


def flagged(findings, path):
    """The finding lines of <findings> naming <path>, their first part."""
    return [line for line in findings if line.split(":", 1)[0] == path]


# --- old skill and command names (ADR-0014) ----------------------------------

RENAMED = {
    "commands/a.md": "Call `orchestrator:review-spec`.\n",
    "commands/b.md": "Run `/orchestrator:review-spec 12`.\n",
    "commands/c.md": "Call `orchestrator:orch-review-spec`.\n",
    "commands/d.md": "See skills/orch-review-spec/SKILL.md.\n",
    "commands/e.md": "name: orch-review-spec\n",
    "commands/f.md": "See skills/review/SKILL.md.\n",
    "commands/g.md": "name: review\n",
    "commands/p1.md": "Call `orchestrator:orch-plan`.\n",
    "commands/p2.md": "Run `$orch-plan`.\n",
    "commands/p3.md": "Run `/orch-plan`.\n",
    "commands/p4.md": "A hook on `Skill(orch-plan)`.\n",
    "commands/p5.md": "While planning (orch-plan, grilling)\n",
    "commands/p6.md": "Run `/orchestrator:plan`.\n",
    "commands/p7.md": "See skills/orch-plan/SKILL.md.\n",
    "commands/p8.md": "name: orch-plan\n",
    "commands/q1.md": "See skills/quick-implement/SKILL.md.\n",
    "commands/r1.md": "Run `/orchestrator:review 12`.\n",
    "commands/r2.md": "Run `/orchestrator:status`.\n",
    "commands/r3.md": "Run `/orchestrator:doctor`.\n",
    "docs/i1.md": "Run `/orchestrator:improve-tests`.\n",
    "docs/i2.md": "Call `orchestrator:improve-tests`.\n",
    "docs/i3.md": "See skills/orch-improve-tests/SKILL.md.\n",
    "docs/i4.md": "See commands/improve-tests.md.\n",
    "docs/i5.md": "Run improve-tests.\n",
    "scripts/test/x.sh": "# Call `orchestrator:review-spec`.\n",
}
LIVE = {
    "commands/new.md": ("Run `/orchestrator:spec-review 12`.\n"
                        "Call `orchestrator:orch-spec-review`.\nskills/orch-spec-review/\n"),
    "skills/orch-spec-review/SKILL.md": "---\nname: orch-spec-review\n---\n",
    "commands/quick.md": ("Run `/orchestrator:quick-implement 12`.\n"
                          "Call `orchestrator:orch-quick-implement`.\n"),
    "commands/renamed.md": ("Run `/orchestrator:review-pass 12`.\n"
                            "Run `/orchestrator:flow-status`.\n"
                            "Run `/orchestrator:health`.\nCall `orchestrator:orch-review`.\n"
                            "Call `orchestrator:orch-review-pass`.\n"
                            "See skills/orch-review-pass/SKILL.md.\nname: orch-review-pass\n"),
    "commands/interview.md": ("Run `/orchestrator:interview`.\n"
                              "Call `orchestrator:orch-interview`.\n"
                              "skills/orch-interview/\n$orch-interview\n"),
    "commands/scratch.md": "Save it to `.scratch/orch-plan-<slug>.md`.\n",
}
HISTORY = {
    "docs/adr/0001-x.md": "Renamed `orchestrator:review-spec`.\nRun improve-tests.\n",
    "CHANGELOG.md": "Renamed `orchestrator:review-spec`.\nRun improve-tests.\n",
    "changelog.d/1.md": "Run improve-tests.\n",
    "changelog.d/2.md": "Call `orchestrator:review-spec`.\n",
    "scripts/orch_py/tests/test_x.py": '"$orch-plan"\n',
    ".out-of-scope/x.md": "Renamed `orchestrator:review-spec`.\nRun improve-tests.\n",
    "scripts/orch_py/orch/docs_lint/names.py": 'OLD = "improve-tests"\n',
}


@pytest.fixture(scope="module")
def old_names_findings(tmp_path_factory):
    """scan_old_names' findings, a tuple, over a repo tracking every old-name,
    live-name and history file above, and an untracked note naming
    improve-tests."""
    root = tracked(tmp_path_factory.mktemp("old-names") / "root",
                   dict(RENAMED, **LIVE, **HISTORY),
                   untracked=[(".orchestrator/notes.md", "Run improve-tests.\n")])
    return tuple(scan_old_names(root))


@pytest.mark.parametrize("path", sorted(RENAMED))
def test_an_old_skill_or_command_name_in_a_tracked_file_is_flagged_with_its_line(
        old_names_findings, path):
    assert flagged(old_names_findings, path) == [
        "%s:1: %s: %s" % (path, OLD, RENAMED[path].rstrip("\n"))]


@pytest.mark.parametrize("path", sorted(LIVE))
def test_the_live_names_are_spared(old_names_findings, path):
    assert flagged(old_names_findings, path) == []


def test_history_tests_out_of_scope_notes_and_untracked_files_may_name_the_old_ones(
        old_names_findings):
    assert [line for line in old_names_findings
            if line.split(":", 1)[0] not in RENAMED] == []


def test_each_old_command_file_and_skill_directory_is_flagged_in_turn(tmp_path):
    root = tmp_path / "root"
    git_repo(root)
    for path in ("commands/review-spec.md", "commands/plan.md", "commands/review.md",
                 "commands/status.md", "commands/doctor.md", "commands/improve-tests.md",
                 "commands/spec-review.md"):
        write(root, path, raw="")
    for path in ("skills/orch-review-spec", "skills/orch-plan", "skills/orch-improve-tests",
                 "skills/orch-spec-review"):
        (root / path).mkdir(parents=True)

    assert scan_old_names(str(root)) == [
        "commands/review-spec.md: old command file", "commands/plan.md: old command file",
        "commands/review.md: old command file", "commands/status.md: old command file",
        "commands/doctor.md: old command file", "commands/improve-tests.md: old command file",
        "skills/orch-review-spec/: old skill directory", "skills/orch-plan/: old skill directory",
        "skills/orch-improve-tests/: old skill directory"]


def test_a_root_in_no_repository_is_flagged_unchecked_and_the_file_checks_still_run(
        tmp_path, monkeypatch):
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    root = tmp_path / "root"
    write(root, "commands/plan.md", raw="")
    write(root, "skills/orch-x/SKILL.md", "Read `CONTEXT.md` first.")
    (root / "skills/orch-plan").mkdir(parents=True)

    assert scan_old_names(str(root)) == [
        "./: git could not list its tracked files, so the old skill or command name scan is"
        " unchecked",
        "commands/plan.md: old command file", "skills/orch-plan/: old skill directory"]
    assert scan_old_glossary_names(str(root)) == [
        "skills/ agents/: git could not list its tracked files, so the old glossary name scan"
        " is unchecked"]


def test_a_root_with_no_old_name_is_spared(tmp_path):
    assert scan_old_names(tracked(tmp_path / "root", LIVE)) == []


def test_every_old_name_branch_holds_one_of_its_needles():
    assert uncovered(names.OLD_NAMES, names._OLD_NAME_NEEDLES) == []


# --- command names against host built-ins (#374) -----------------------------


def test_a_command_named_after_a_claude_code_built_in_is_flagged_alone(tmp_path):
    for name in ("clear", "interview", "review", "statusline-x"):
        write(tmp_path, "commands/%s.md" % name, raw="")
    write(tmp_path, "commands/notes.txt", raw="")
    (tmp_path / "commands" / "doctor.md").mkdir()

    assert scan_builtin_command_names(str(tmp_path)) == [
        "commands/clear.md: command named after a host built-in",
        "commands/review.md: command named after a host built-in"]


def test_a_root_with_no_commands_is_spared(tmp_path):
    assert scan_builtin_command_names(str(tmp_path)) == []


# --- glossary names (#461) ---------------------------------------------------


def test_an_old_glossary_name_in_a_skill_or_agent_is_flagged_and_the_rest_spared(tmp_path):
    root = tracked(tmp_path / "root", {
        "skills/orch-x/SKILL.md": "Read `CONTEXT.md` first.\n",
        "agents/orch-a.md": "With a `CONTEXT-MAP.md` at the root.\n",
        "agents/orch-new.md": ("Read `GLOSSARY.md`, or with a `GLOSSARY-MAP.md`,"
                               " the one it points to.\n"),
        "README.md": ("Records (GLOSSARY.md, GLOSSARY-MAP.md, CONTEXT.md, CONTEXT-MAP.md,"
                      " docs/adr/).\n"),
    })

    assert scan_old_glossary_names(root) == [
        "agents/orch-a.md:1: old glossary name: With a `CONTEXT-MAP.md` at the root.",
        "skills/orch-x/SKILL.md:1: old glossary name: Read `CONTEXT.md` first."]


# --- skill directory names ---------------------------------------------------


def test_a_skill_directory_off_the_prefix_or_its_name_line_is_flagged(tmp_path):
    write(tmp_path, "skills/flow/SKILL.md", "---", "name: flow", "---")
    write(tmp_path, "skills/orch-x/SKILL.md", "---", "name: orch-y", "---", "name: orch-x")
    write(tmp_path, "skills/orch-ok/SKILL.md", "---", "name: orch-ok", "---")
    write(tmp_path, "skills/orch-ok/ref.md", "A reference file with no name: line.")
    (tmp_path / "skills" / "orch-bare").mkdir()
    write(tmp_path, "skills/orch-file", "not a directory")

    assert scan_skill_names(str(tmp_path)) == [
        "skills/flow/: no orch- prefix",
        "skills/orch-bare/SKILL.md: name: is '', not its directory",
        "skills/orch-x/SKILL.md: name: is 'orch-y', not its directory"]


def test_a_prefixed_skill_named_for_its_directory_is_spared(tmp_path):
    write(tmp_path, "skills/orch-ok/SKILL.md", "---", "name: orch-ok", "---")

    assert scan_skill_names(str(tmp_path)) == []


# --- orch- names resolve (#285) ----------------------------------------------


@pytest.fixture
def orch_names_root(tmp_path):
    """A root with the skill orch-real and the agent orch-helper, and a
    backticked orch- name that resolves to nothing in each place scanned,
    in an ADR, and outside the places scanned."""
    write(tmp_path, "skills/orch-real/SKILL.md", "---", "name: orch-real", "---",
          "Start `orch-helper`, then `orch-ghost` and `orch-real`.")
    write(tmp_path, "agents/orch-helper.md", "---", "name: orch-helper", "---",
          "Invoke `orch-real`.")
    write(tmp_path, "commands/c.md", "Invoke `orch-phantom`.")
    write(tmp_path, "docs/x/d.md", "See `orch-lost`.")
    write(tmp_path, "README.md", "Use `orch-missing`.")
    write(tmp_path, "CONTRIBUTING.md", "Use `orch-absent`.")
    write(tmp_path, "docs/adr/0001-x.md", "Renamed `orch-retired`.")
    write(tmp_path, "scripts/x.md", "Not scanned: `orch-elsewhere`.")
    return str(tmp_path)


def test_each_backticked_orch_name_resolving_to_no_skill_or_agent_is_flagged(orch_names_root):
    assert sorted(scan_orch_names(orch_names_root)) == [
        "CONTRIBUTING.md:1: names no skill or agent: orch-absent",
        "README.md:1: names no skill or agent: orch-missing",
        "commands/c.md:1: names no skill or agent: orch-phantom",
        "docs/x/d.md:1: names no skill or agent: orch-lost",
        "skills/orch-real/SKILL.md:4: names no skill or agent: orch-ghost"]


def test_every_match_on_a_line_is_judged_in_the_order_it_is_read(tmp_path):
    write(tmp_path, "agents/orch-a.md", "x")
    write(tmp_path, "skills/orch-s/SKILL.md", "`orch-one` and `orch-a`, then `orch-two`",
          "", "`orch-three`")
    write(tmp_path, "skills/orch-s/ref.md", "`orch-four`")

    assert scan_orch_names(str(tmp_path)) == [
        "skills/orch-s/SKILL.md:1: names no skill or agent: orch-one",
        "skills/orch-s/SKILL.md:1: names no skill or agent: orch-two",
        "skills/orch-s/SKILL.md:3: names no skill or agent: orch-three",
        "skills/orch-s/ref.md:1: names no skill or agent: orch-four"]


def test_names_that_resolve_and_names_in_adrs_are_spared(tmp_path):
    write(tmp_path, "skills/orch-real/SKILL.md", "`orch-real` and `orch-helper`")
    write(tmp_path, "agents/orch-helper.md", "`orch-real`")
    write(tmp_path, "docs/adr/0001-x.md", "Renamed `orch-retired`.")

    assert scan_orch_names(str(tmp_path)) == []


# --- the names checks in the registry ----------------------------------------

NAMES_HEADERS = ("skill names (ADR-0014)", "command names against host built-ins (#374)",
                 "glossary names (#461)", "orch- names resolve (#285)")


def test_the_full_run_prints_each_names_check_under_its_section_header(
        tmp_path, lint_env, capsys):
    root = tracked(tmp_path / "root", {
        "README.md": "Run `/orchestrator:status` with `orch-gone`.\n",
        "agents/orch-a.md": "Read CONTEXT.md.\n",
        "commands/clear.md": "",
        "skills/orch-s/SKILL.md": "name: orch-s\n",
    })

    assert answered(capsys, docs_lint.main([], root, lint_section(*NAMES_HEADERS))) == (
        1, "\nskill names (ADR-0014)\n"
           "  FAIL no old orchestrator skill or command name outside history\n"
           "     README.md:1: old skill or command name:"
           " Run `/orchestrator:status` with `orch-gone`.\n"
           "\ncommand names against host built-ins (#374)\n"
           "  FAIL no command is named after a host built-in\n"
           "     commands/clear.md: command named after a host built-in\n"
           "\nglossary names (#461)\n"
           "  FAIL no skill or agent names the old glossary files\n"
           "     agents/orch-a.md:1: old glossary name: Read CONTEXT.md.\n"
           "  ok   every skill directory carries the orch- prefix and declares its name\n"
           "\norch- names resolve (#285)\n"
           "  FAIL every backticked orch- name resolves to a skill or an agent\n"
           "     README.md:1: names no skill or agent: orch-gone\n"
           "\n1 passed, 4 failed\n", "")
