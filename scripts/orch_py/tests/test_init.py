"""The init noun, which starts a flow. Its argument parsing, the busy,
unreadable-git-config and planning-allowlist refusals, the adoption gate, the
trust warning, the seed and the folders it makes run in-process against
FakeGit and the gh fake, the dirty list faked through FakeGit's
dirty_paths, an unreadable config through its config_read_fails; the
archive of a done flow and the git exclude run against real repositories under
tmp_path, since git's worktree semantics are git's. Every expected message is
the exact text init prints."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from conftest import (ARCHIVE_STAMP, CLAUDE_DETECTED, GH_502, GITHUB_ORIGIN, PINNED_CLOCK, archived,
                      committed, done_flow, fake, git_repo, hold_flow, labels_doc,
                      orch_review_pass, outcome, refuse, run_git, side_checkout, snapshot,
                      state_json, worktree_add, write_labels_doc, wt_path)
from orch import init
from orch.cli import run_context
from orch.gh_fake import FakeGh
from orch.git import Git
from orch.git_fake import FakeGit
from orch.repo import RepoPin

USAGE = "orch: usage: orch.sh init <slug> [--issue N]\n"


def checkout_git(root, dirty=(), base="main"):
    """A FakeGit at <root>, its origin a GitHub repo: <dirty> the paths its
    status finds changed, <root>/.git its common directory, and <base> its
    orchestrator.base setting when one is given."""
    git = FakeGit(GITHUB_ORIGIN, toplevel=str(root))
    git.at(str(root)).seed("dirty_paths", answer=list(dirty))
    git.seed("git_common_dir", answer=str(root / ".git"))
    if base is not None:
        git.seed("config_value", "orchestrator.base", answer=base)
    return git


def orch_init(seed, git, *argv, env=None, clock=lambda: PINNED_CLOCK, root=None):
    """`orch.sh init <argv>` in-process, in a context made at <root> - the
    checkout of <git> when None - on the gh fake over <seed>'s store, at the
    time <clock> reads, PINNED_CLOCK unless given: its exit code, a
    SystemExit's included."""
    env = dict(CLAUDE_DETECTED) if env is None else env
    pin = RepoPin(env, git)
    gh = FakeGh(seed.store, env, pin=pin, sleep=lambda _: None)
    try:
        return init.run(list(argv), run_context(git, env, root), gh=gh, pin=pin, clock=clock)
    except SystemExit as died:
        return died.code


# --- arguments -----------------------------------------------------------------


@pytest.mark.parametrize("argv, err", [
    ((), USAGE),
    (("feat", "--issue", "x"), "orch: --issue wants a plain issue number, got: x\n"),
    (("feat", "--bogus"), "orch: unknown init flag: --bogus (want --issue)\n"),
    (("!!",), "orch: slug is empty after normalisation\n"),
], ids=["no-slug", "issue-word", "unknown-flag", "empty-after-normalising"])
def test_a_usage_error_dies_exit_1_writing_nothing(root, seed, capsys, argv, err):
    assert orch_init(seed, checkout_git(root), *argv) == 1

    assert capsys.readouterr() == ("", err)
    assert not (root / ".orchestrator").exists()


# --- the seed and the folders --------------------------------------------------


def later_after_first():
    """A clock that reads PINNED_CLOCK on its first call and a whole minute
    later on every call after: a second state write, which restamps updated
    to the second, stamps a time the first did not."""
    readings = iter([PINNED_CLOCK])
    return lambda: next(readings, PINNED_CLOCK + 60)


@pytest.mark.parametrize("argv, expected_issue", [((), None), (("--issue", "42"), 42)],
                         ids=["no-issue", "issue"])
def test_init_writes_initial_state_folders_and_git_exclude(
        root, seed, capsys, argv, expected_issue):
    seed.issue(42, "open", "ready-for-agent")

    assert orch_init(seed, checkout_git(root, base="rélease/2.0"), "Seed Golden", *argv,
                     clock=later_after_first()) == 0

    assert capsys.readouterr() == ("seed-golden\n", "")
    assert json.loads((root / ".orchestrator" / "state.json").read_text(encoding="utf-8")) == {
        "slug": "seed-golden",
        "phase": "spec",
        "issue": expected_issue,
        "base": "rélease/2.0",
        "branch": None,
        "pr": None,
        "base_sha": None,
        "budget": None,
        "iteration": 0,
        "flake_rerun_used": False,
        "redo_count": 0,
        "host_fallbacks": True,
        "created": "2026-01-02T03:04:05Z",
        "updated": "2026-01-02T03:04:05Z",
    }
    assert sorted(p.name for p in (root / ".orchestrator").iterdir()) == \
        ["handoff", "review", "state.json"]
    assert (root / ".git" / "info" / "exclude").read_text() == ".orchestrator/\n.scratch/\n"


def test_with_no_base_setting_the_seed_records_github_s_default_branch(root, seed, capsys):
    seed.default_branch("trunk")
    git = checkout_git(root, base=None)
    git.seed("is_branch_name", "trunk", answer=True)

    assert orch_init(seed, git, "feat") == 0

    assert json.loads((root / ".orchestrator" / "state.json").read_text())["base"] == "trunk"


def test_a_git_config_git_cannot_read_refuses_writing_no_flow_state(root, seed, capsys):
    git = checkout_git(root)
    git.config_read_fails.add("global")

    assert orch_init(seed, git, "feat") == 1
    assert capsys.readouterr() == ("", "orch: cannot read git config\n")
    assert not (root / ".orchestrator" / "state.json").exists()


# --- the planning-allowlist refusal --------------------------------------------


@pytest.mark.parametrize("dirty, must_have, must_lack", [
    (["stray.sh", "docs/agents/x.md", "sub/b.sh"],
     ("outside the planning allowlist", "stray.sh", "sub/b.sh"),
     ("Planning records changed", "docs/agents/x.md")),
    (["GLOSSARY.md", ".scratch/plan.md", "docs/adr/1.md"],
     ("Planning records changed", "GLOSSARY.md", "docs/adr/1.md", "Implementation Decision"),
     ("Changes outside the planning allowlist", ".scratch/plan.md")),
    (["GLOSSARY.md", "stray.sh", "docs/adr/1.md"],
     ("Planning records changed", "GLOSSARY.md", "docs/adr/1.md",
      "Changes outside the planning allowlist", "stray.sh"),
     ()),
], ids=["outside-only", "records-only", "both"])
def test_changes_outside_the_allowlist_refuse_in_their_three_message_forms(
        root, seed, capsys, dirty, must_have, must_lack):
    assert orch_init(seed, checkout_git(root, dirty), "feat") == 1

    out, err = capsys.readouterr()
    assert out == "" and err.startswith("orch: ")
    for phrase in must_have:
        assert phrase in err
    for phrase in must_lack:
        assert phrase not in err
    assert not (root / ".orchestrator").exists()


def test_only_allowlisted_changes_let_init_start(root, seed, capsys):
    dirty = ["docs/agents/x.md", ".scratch/plan.md", ".orchestrator/note"]

    assert orch_init(seed, checkout_git(root, dirty), "feat") == 0
    assert capsys.readouterr() == ("feat\n", "")


def test_a_git_status_that_cannot_run_refuses_with_git_s_own_error_line(root, seed, capsys):
    git = checkout_git(root)
    git.at(str(root)).seed("dirty_paths", answer="fatal: index file corrupt")

    assert orch_init(seed, git, "feat") == 1
    assert capsys.readouterr() == (
        "", "orch: git status failed - cannot check the working tree: fatal: index file corrupt\n")
    assert not (root / ".orchestrator").exists()


# --- the busy-checkout refusal -------------------------------------------------


def test_a_flow_mid_pipeline_refuses_exit_3_before_the_allowlist_check(root, seed, capsys):
    hold_flow(root, slug="my-feature", phase="spec")
    before = state_json(root).read_bytes()

    assert orch_init(seed, checkout_git(root, ["stray.sh"]), "other") == 3
    assert capsys.readouterr() == (
        "", "orch: busy: a flow is mid-pipeline (slug: my-feature, phase: spec)\n"
            "     One flow at a time - finish it, or run /orchestrator:abort.\n")
    assert state_json(root).read_bytes() == before


def test_a_plugin_made_branch_with_no_pr_refuses_exit_3(root, seed, capsys):
    git = checkout_git(root, ["stray.sh"])
    git.at(str(root)).seed("current_branch", answer="quick/3-running")
    git.config_set("local", "branch.quick/3-running.orchestrator-base", "main")

    assert orch_init(seed, git, "beside") == 3
    assert capsys.readouterr() == (
        "", "orch: busy: branch quick/3-running has no PR yet\n"
            "     Open its PR, or switch off it.\n")
    assert not (root / ".orchestrator").exists()


# --- the adoption gate ---------------------------------------------------------


@pytest.mark.parametrize("label", ["ready-for-agent", "Ready-For-Agent"])
def test_an_open_issue_carrying_ready_for_agent_is_adopted(root, seed, capsys, label):
    seed.issue(42, "open", "needs-info", label)

    assert orch_init(seed, checkout_git(root), "adopted", "--issue", "42") == 0
    assert capsys.readouterr() == ("adopted\n", "")
    assert json.loads(state_json(root).read_text())["issue"] == 42


def test_a_repo_that_renames_ready_for_agent_adopts_by_its_own_label(root, seed, capsys):
    write_labels_doc(root, labels_doc(("ready-for-agent", "-agent")))
    seed.issue(43, "open", "-agent")

    assert orch_init(seed, checkout_git(root), "dashed", "--issue", "43") == 0
    assert capsys.readouterr() == ("dashed\n", "")


@pytest.mark.parametrize("setup, err", [
    (lambda seed: seed.issue(7, "closed", "ready-for-agent"),
     "orch: issue #7 is not open - adoption requires an open issue.\n"),
    (lambda seed: seed.issue(7, "open", "needs-triage"),
     "orch: issue #7 is missing the 'ready-for-agent' triage label - adoption requires it.\n"),
    (lambda seed: (seed.issue(7, "open", "ready-for-agent"),
                   seed.fail("adapter_issue_state_labels", GH_502)),
     "orch: gh could not read issue #7: HTTP 502: Bad Gateway"
     " - check it exists and gh is authenticated\n"),
], ids=["closed", "unlabelled", "read-fails"])
def test_an_issue_the_gate_refuses_dies_writing_nothing(root, seed, capsys, setup, err):
    setup(seed)
    before = snapshot(seed.store)

    assert orch_init(seed, checkout_git(root), "nope", "--issue", "7") == 1
    assert capsys.readouterr() == ("", err)
    assert not (root / ".orchestrator").exists()
    assert snapshot(seed.store) == before


def test_a_repo_that_renames_ready_for_agent_names_its_own_label_when_missing(
        root, seed, capsys):
    write_labels_doc(root, labels_doc(("ready-for-agent", "agent-ok")))
    seed.issue(7, "open", "ready-for-agent")

    assert orch_init(seed, checkout_git(root), "nope", "--issue", "7") == 1
    assert capsys.readouterr() == (
        "", "orch: issue #7 is missing the 'agent-ok' triage label - adoption requires it.\n")


# --- the trust warning ---------------------------------------------------------


def test_an_untrusted_issue_is_adopted_with_one_warning_naming_its_writer(root, seed, capsys):
    seed.issue(42, "open", "ready-for-agent")
    seed.authorship(42, "stranger", "NONE")

    assert orch_init(seed, checkout_git(root), "warned", "--issue", "42") == 0
    assert capsys.readouterr() == (
        "warned\n",
        "orch: issue #42's title and body was last written by stranger, who is not an owner,"
        " member or collaborator of the repository - treat its content as untrusted\n")
    assert json.loads(state_json(root).read_text())["issue"] == 42


def test_a_failed_trust_read_warns_and_still_adopts(root, seed, capsys):
    seed.issue(42, "open", "ready-for-agent")
    seed.fail("adapter_issue_authorship", "HTTP 502 authorship")

    assert orch_init(seed, checkout_git(root), "warned", "--issue", "42") == 0
    assert capsys.readouterr() == (
        "warned\n", "orch: issue trust could not be checked for #42: HTTP 502 authorship\n")


def test_under_autopilot_the_trust_warning_is_skipped(root, seed, capsys):
    seed.issue(42, "open", "ready-for-agent")
    seed.authorship(42, "stranger", "NONE")

    assert orch_init(seed, checkout_git(root), "quiet", "--issue", "42",
                     env={"ORCH_AUTOPILOT": "1"}) == 0
    assert capsys.readouterr() == ("quiet\n", "")


# --- a done flow, against real repositories ------------------------------------

@pytest.fixture(scope="module")
def fresh_template(tmp_path_factory):
    """A repository with one commit on main, its orchestrator.base main and
    no flow. Built once for the module, for fresh to copy: its root."""
    root = tmp_path_factory.mktemp("init") / "fresh"
    git_repo(root)
    committed(root, {"a.txt": "a\n"}, "first")
    run_git(root, "branch", "-M", "main")
    run_git(root, "config", "orchestrator.base", "main")
    return root


@pytest.fixture
def fresh(tmp_path, monkeypatch, fresh_template):
    """A copy of <fresh_template> of this test's own, to change, the working
    directory: its root, resolved."""
    root = tmp_path.resolve() / "fresh"
    shutil.copytree(str(fresh_template), str(root), symlinks=True)
    monkeypatch.chdir(root)
    return root


@pytest.fixture
def main(fresh):
    """The fresh repository holding a done flow named first with a spec
    handoff, the working directory: its root, resolved."""
    done_flow(fresh, "first")
    return fresh


def real_init(seed, path, *argv):
    """`orch.sh init <argv>` in-process in the checkout at <path>, on real
    git and the gh fake over <seed>'s store, at PINNED_CLOCK: its exit code."""
    return orch_init(seed, Git(cwd=str(path)), *argv)


def slug_of(path):
    """The slug the flow in the checkout at <path> records."""
    return json.loads(state_json(path).read_text())["slug"]


def archived_slug(archive):
    """The slug the flow archived in the directory <archive> records."""
    return json.loads((archive / "state.json").read_text())["slug"]


def test_a_done_flow_is_archived_in_place_its_note_printed_before_the_slug(
        main, seed, capsys):
    assert real_init(seed, main, "second") == 0

    archive = ".orchestrator/archive/%s-first" % ARCHIVE_STAMP
    assert capsys.readouterr() == ("%s\nsecond\n" % archive, "")
    assert sorted(p.name for p in (main / archive).iterdir()) == ["handoff", "state.json"]
    assert archived_slug(main / archive) == "first"
    assert (slug_of(main), json.loads(state_json(main).read_text())["phase"]) == \
        ("second", "spec")
    assert sorted(p.name for p in (main / ".orchestrator").iterdir()) == \
        ["archive", "handoff", "review", "state.json"]


def test_a_done_flow_handed_as_a_relative_root_prints_its_note_relative_to_it(
        main, seed, monkeypatch, capsys):
    monkeypatch.chdir(main.parent)

    assert orch_init(seed, Git(), "second", root=main.name) == 0
    assert capsys.readouterr() == (
        ".orchestrator/archive/%s-first\nsecond\n" % ARCHIVE_STAMP, "")
    assert slug_of(main) == "second"


def test_a_relative_root_s_folder_that_cannot_be_made_is_named_under_it(
        fresh, seed, monkeypatch, capsys):
    refuse(monkeypatch, "makedirs", fresh / ".orchestrator" / "handoff")
    monkeypatch.chdir(fresh.parent)

    assert orch_init(seed, Git(), "second", root=fresh.name) == 1
    assert capsys.readouterr() == (
        "", "mkdir: cannot create directory 'fresh/.orchestrator/handoff': Permission denied\n")


def test_from_a_side_checkout_a_done_flow_moves_into_the_main_checkout_s_archive(
        main, seed, capsys, monkeypatch):
    side = side_checkout(main, "alpha")
    done_flow(side, "side-flow")
    monkeypatch.chdir(side)

    assert real_init(seed, side, "next") == 0

    archive = archived(main, "side-flow")
    assert capsys.readouterr() == ("%s\nnext\n" % archive, "")
    assert archived_slug(archive) == "side-flow"
    assert slug_of(side) == "next"
    assert slug_of(main) == "first"


def test_a_done_flow_with_a_rejected_issue_is_left_in_place(main, seed, capsys):
    before = state_json(main).read_bytes()

    assert real_init(seed, main, "nope", "--issue", "99") == 1

    assert capsys.readouterr()[1].startswith("orch: gh could not read issue #99: ")
    assert state_json(main).read_bytes() == before
    assert not (main / ".orchestrator" / "archive").exists()


def test_a_done_flow_with_a_valid_issue_is_archived_and_the_new_flow_records_it(
        main, seed, capsys):
    seed.issue(42, "open", "ready-for-agent")

    assert real_init(seed, main, "second", "--issue", "42") == 0

    assert capsys.readouterr() == (
        ".orchestrator/archive/%s-first\nsecond\n" % ARCHIVE_STAMP, "")
    assert json.loads(state_json(main).read_text())["issue"] == 42


# --- the git exclude, against real repositories --------------------------------


def exclude_of(root):
    return root / ".git" / "info" / "exclude"


def test_the_plugin_s_directories_are_excluded_once_across_runs_and_review_pass_begin(
        fresh, seed, capsys):
    git = Git(cwd=str(fresh))
    before = exclude_of(fresh).read_text()

    assert real_init(seed, fresh, "first") == 0
    state_json(fresh).unlink()
    assert real_init(seed, fresh, "second") == 0
    run_git(fresh, "checkout", "-qb", "quick/7-bar")
    assert orch_review_pass(seed, git, "begin", "7") == 0

    assert exclude_of(fresh).read_text() == before + ".orchestrator/\n.scratch/\n"
    assert run_git(fresh, "status", "--porcelain") == ""


@pytest.mark.parametrize("before, after", [
    (".scratch/\n", ".scratch/\n.orchestrator/\n"),
    ("secrets.env", "secrets.env\n.orchestrator/\n.scratch/\n"),
], ids=["scratch-kept", "unterminated"])
def test_an_exclude_file_s_lines_are_kept_and_its_last_line_ended_first(
        fresh, seed, capsys, before, after):
    exclude_of(fresh).write_text(before)

    assert real_init(seed, fresh, "feat") == 0

    assert exclude_of(fresh).read_text() == after
    (fresh / ".scratch").mkdir()
    (fresh / ".scratch" / "plan.md").write_text("plan\n")
    assert run_git(fresh, "status", "--porcelain") == ""


# --- from another process directory -------------------------------------------


def test_init_from_another_directory_seeds_and_excludes_in_the_handed_checkout(
        fresh, seed, capsys, elsewhere):
    # The process's repository sets no base and has no origin, so a read
    # there would seed main and write its own exclude file.
    run_git(fresh, "config", "orchestrator.base", "uat")
    before = exclude_of(fresh).read_text()

    context = run_context(Git(), dict(CLAUDE_DETECTED), str(fresh))
    assert outcome(capsys, lambda: init.run(
        ["feat"], context, gh=fake(seed), clock=lambda: PINNED_CLOCK)) == (0, "feat\n", "")
    assert (json.loads(state_json(fresh).read_text())["base"], exclude_of(fresh).read_text()) == (
        "uat", before + ".orchestrator/\n.scratch/\n")


# --- failures ------------------------------------------------------------------


def test_a_done_flow_whose_checkouts_cannot_be_read_dies_left_in_place(root, seed, capsys):
    hold_flow(root, slug="first", phase="done")
    before = state_json(root).read_bytes()

    assert orch_init(seed, checkout_git(root), "next") == 1
    assert capsys.readouterr() == (
        "", "orch: could not read the checkouts - nothing was archived\n")
    assert state_json(root).read_bytes() == before
    assert sorted(p.name for p in (root / ".orchestrator").iterdir()) == ["state.json"]


def test_a_done_flow_with_a_ticket_worktree_left_dies_naming_it_left_in_place(
        main, seed, capsys):
    # Excluded, as the plugin's first run excludes it, so the ticket
    # worktree is no change outside the planning allowlist.
    exclude_of(main).write_text(".orchestrator/\n")
    t4 = worktree_add(main, Path(wt_path(main, 4)), "-b", "first--t4")
    before = state_json(main).read_bytes()

    assert real_init(seed, main, "second") == 1
    assert capsys.readouterr() == ("", (
        "orch: ticket worktrees are left under %s - moving them would break git's record of"
        " them:\n       %s (orch.sh ticket-worktree remove 4)\n"
        "     Remove each with orch.sh ticket-worktree remove <n> first.\n" % (main, t4)))
    assert state_json(main).read_bytes() == before
    assert not (main / ".orchestrator" / "archive").exists()


def test_a_state_file_that_cannot_be_written_dies_naming_it(root, seed, capsys):
    state_json(root).mkdir(parents=True)

    assert orch_init(seed, checkout_git(root), "feat") == 1
    assert capsys.readouterr() == ("", "orch: could not write .orchestrator/state.json\n")
    assert state_json(root).is_dir()


def test_an_exclude_write_that_fails_dies_keeping_the_done_flow_s_archive(main, seed, capsys):
    """The exclude file a link under a plain file, which git reads as no
    file and no one, root included, can write."""
    exclude_of(main).unlink()
    exclude_of(main).symlink_to(main / "a.txt" / "exclude")

    assert real_init(seed, main, "second") == 1

    assert capsys.readouterr() == (
        "", "orch: cannot add .orchestrator/, .scratch/ to the git exclude file"
            " %s\n" % (main / ".git" / "info" / "exclude"))
    archive = archived(main, "first")
    assert archived_slug(archive) == "first"
    assert not state_json(main).exists()
