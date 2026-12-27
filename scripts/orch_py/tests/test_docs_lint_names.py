"""The docs linter's names rules, orch.docs_lint.names, in process on
tmp_path roots - git repos where a rule reads the tracked files, save the one
in no repository that makes the listing fail: old skill and command names, commands named after a host built-in, old glossary names, the
skill directories' prefix and name lines, and backticked orch- names that
resolve. Each test asserts only what a rule returns, save the one that asserts
every old-name branch holds one of its needles."""
from __future__ import annotations

from conftest import git_repo, unreadable, write, write_files, write_staged
from literal_runs import uncovered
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


def test_old_skill_or_command_names_are_flagged_and_live_history_and_untracked_spared(tmp_path):
    root = tracked(tmp_path / "root", dict(RENAMED, **LIVE, **HISTORY),
                   untracked=[(".orchestrator/notes.md", "Run improve-tests.\n")])

    assert sorted(scan_old_names(root)) == [
        "%s:1: %s: %s" % (path, OLD, RENAMED[path].rstrip("\n")) for path in sorted(RENAMED)]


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


def test_an_unreadable_file_is_reported_and_the_old_names_after_it_are_still_checked(
        tmp_path, monkeypatch):
    root = tracked(tmp_path / "root", {"commands/a.md": "Run `/orchestrator:status`.\n",
                                       "commands/b.md": "Run `/orchestrator:doctor`.\n"})
    unreadable(monkeypatch, root + "/commands/a.md")

    assert scan_old_names(root) == [
        "commands/a.md: could not be read, so its old skill or command names is unchecked",
        "commands/b.md:1: %s: Run `/orchestrator:doctor`." % OLD]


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


def test_an_unreadable_file_is_reported_and_the_old_glossary_names_after_it_are_still_checked(
        tmp_path, monkeypatch):
    root = tracked(tmp_path / "root", {"agents/a.md": "Read `CONTEXT.md` first.\n",
                                       "agents/b.md": "Read `CONTEXT-MAP.md` first.\n"})
    unreadable(monkeypatch, root + "/agents/a.md")

    assert scan_old_glossary_names(root) == [
        "agents/a.md: could not be read, so its old glossary names is unchecked",
        "agents/b.md:1: old glossary name: Read `CONTEXT-MAP.md` first."]


# --- skill directory names ---------------------------------------------------


def test_a_skill_directory_off_the_prefix_or_its_name_line_is_flagged(tmp_path):
    write(tmp_path, "skills/flow/SKILL.md", "---", "name: flow", "---")
    write(tmp_path, "skills/orch-x/SKILL.md", "---", "name: orch-y", "---", "name: orch-x")
    write(tmp_path, "skills/orch-ok/SKILL.md", "---", "name: orch-ok", "---")
    write(tmp_path, "skills/orch-ok/ref.md", "A reference file with no name: line.")
    write(tmp_path, "skills/orch-empty/SKILL.md", raw="")
    write(tmp_path, "skills/orch-file", "not a directory")

    assert scan_skill_names(str(tmp_path)) == [
        "skills/flow/: no orch- prefix",
        "skills/orch-empty/SKILL.md: name: is '', not its directory",
        "skills/orch-x/SKILL.md: name: is 'orch-y', not its directory"]


def test_a_skill_directory_with_no_skill_md_gives_its_missing_line_after_any_prefix_line(tmp_path):
    (tmp_path / "skills" / "bare").mkdir(parents=True)
    (tmp_path / "skills" / "orch-bare").mkdir()

    assert scan_skill_names(str(tmp_path)) == [
        "skills/bare/: no orch- prefix",
        "skills/bare/SKILL.md: missing",
        "skills/orch-bare/SKILL.md: missing"]


def test_an_unreadable_skill_md_leaves_its_name_line_unchecked_after_any_prefix_line(
        tmp_path, monkeypatch):
    unreadable(monkeypatch, *(str(write(tmp_path, "skills/%s/SKILL.md" % skill, "name: other"))
                              for skill in ("flow", "orch-x")))

    assert scan_skill_names(str(tmp_path)) == [
        "skills/flow/: no orch- prefix",
        "skills/flow/SKILL.md: could not be read, so its name: line is unchecked",
        "skills/orch-x/SKILL.md: could not be read, so its name: line is unchecked"]


# --- orch- names resolve (#285) ----------------------------------------------


def test_each_backticked_orch_name_resolving_to_no_skill_or_agent_is_flagged(tmp_path):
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

    assert sorted(scan_orch_names(str(tmp_path))) == [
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


def test_an_unreadable_file_is_reported_and_the_orch_names_after_it_are_still_checked(
        tmp_path, monkeypatch):
    write(tmp_path, "skills/orch-a/SKILL.md", "Start `orch-ghost`.")
    write(tmp_path, "skills/orch-b/SKILL.md", "Start `orch-phantom`.")
    unreadable(monkeypatch, str(tmp_path / "skills/orch-a/SKILL.md"))

    assert scan_orch_names(str(tmp_path)) == [
        "skills/orch-a/SKILL.md: could not be read, so its orch- names is unchecked",
        "skills/orch-b/SKILL.md:1: names no skill or agent: orch-phantom"]


def test_a_file_holding_a_nul_byte_names_no_orch_name(tmp_path):
    write(tmp_path, "skills/orch-a/SKILL.md", "Start `orch-ghost`.", "\0")
    write(tmp_path, "skills/orch-b/SKILL.md", "Start `orch-phantom`.")

    assert scan_orch_names(str(tmp_path)) == [
        "skills/orch-b/SKILL.md:1: names no skill or agent: orch-phantom"]


def test_an_empty_file_names_no_orch_name(tmp_path):
    write(tmp_path, "skills/orch-a/SKILL.md", raw="")
    write(tmp_path, "skills/orch-b/SKILL.md", "Start `orch-phantom`.")

    assert scan_orch_names(str(tmp_path)) == [
        "skills/orch-b/SKILL.md:1: names no skill or agent: orch-phantom"]
