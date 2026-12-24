"""`orch.sh base set|show|clear` and the noun's dispatch, called in-process
through the base module's run, against FakeGit - or, for the setting every
worktree of the clone shares and for a handed checkout read from another
repository's directory, a real repository - the gh fake and a tmp_path
state.json: the checkout's base branch setting, the base note, a flow's own
base (`base set --flow`) and the active-flow note. Each expected message,
exit code and order of checks is the noun's contract, verbatim."""
from __future__ import annotations

import json

import pytest

from conftest import (GH_502, GITHUB_ORIGIN, CountingGh, ReadCountingGit, fake, hold_flow,
                      origin_main_clone, outcome, run_git, uat_default_clone, worktree_add,
                      write)

from orch import base as module
from orch.cli import run_context
from orch.git import Git
from orch.git_fake import FakeGit


def checkout(tmp_path, fake_class=FakeGit, **config):
    """A <fake_class> fake, FakeGit unless another is named, at tmp_path with
    the acme/widgets origin, its local config holding <config> (each key's .
    spelled __)."""
    local = {key.replace("__", "."): value for key, value in config.items()}
    return fake_class(GITHUB_ORIGIN, toplevel=str(tmp_path), local_config=local)


def orch(capsys, seed, git, *argv, env=None, gh=None):
    """`orch.sh base <argv>` in-process, in a context made at the checkout of
    <git>, through the gh fake over <seed>'s store (or <gh>): (exit code,
    stdout, stderr)."""
    gh = fake(seed) if gh is None else gh
    context = run_context(git, {} if env is None else env)
    return outcome(capsys, lambda: module.run(list(argv), context, gh=gh))


def on_origin_head(git, name="main"):
    """<git> with origin/HEAD naming <name>, a valid branch name: the
    default branch a gh that cannot answer settles on."""
    git.seed("origin_head_branch", answer=name)
    git.seed("is_branch_name", name, answer=True)
    return git


def setting(git):
    """The checkout's orchestrator.base, "<unset>" when none is set."""
    return git.config_value("orchestrator.base") or "<unset>"


# --- show and clear --------------------------------------------------------------------


def test_show_names_the_default_branch_as_the_source_when_nothing_is_set(tmp_path, seed,
                                                                          capsys):
    assert orch(capsys, seed, on_origin_head(checkout(tmp_path)), "show") == (
        0, "main (default)\n", "")


def test_show_names_the_setting_as_the_source(tmp_path, seed, capsys):
    git = on_origin_head(checkout(tmp_path, orchestrator__base="uat"))

    assert orch(capsys, seed, git, "show") == (0, "uat (set)\n", "")


def test_a_stored_main_survives_github_later_answering_develop(tmp_path, seed, capsys):
    seed.default_branch("develop")
    git = checkout(tmp_path, orchestrator__base="main")
    git.seed("is_branch_name", "develop", answer=True)

    assert orch(capsys, seed, git, "show") == (0, "main (set)\n", "")


@pytest.mark.parametrize("before", ["uat", None], ids=["set", "unset"])
def test_clear_removes_the_setting_and_prints_the_base_it_falls_back_to(tmp_path, seed, capsys,
                                                                        before):
    git = on_origin_head(checkout(tmp_path, **({"orchestrator__base": before} if before else {})))

    assert orch(capsys, seed, git, "clear") == (0, "main (default)\n", "")
    assert setting(git) == "<unset>"


UNREADABLE_CONFIG = "orch: cannot read git config\n"


def test_show_refuses_a_git_config_git_cannot_read(tmp_path, seed, capsys):
    git = on_origin_head(checkout(tmp_path, orchestrator__base="uat"))
    git.config_read_fails.add("global")

    assert orch(capsys, seed, git, "show") == (1, "", UNREADABLE_CONFIG)


def test_show_refuses_any_argument_with_its_usage_line(tmp_path, seed, capsys):
    git = on_origin_head(checkout(tmp_path, orchestrator__base="uat"))

    assert orch(capsys, seed, git, "show", "--flow") == (1, "", "orch: usage: orch.sh base show\n")
    assert setting(git) == "uat"


# --- set -------------------------------------------------------------------------------

SET_USAGE = "orch: usage: orch.sh base set <branch> [--flow]\n"
MISSING = "orch: branch %s does not exist on origin - push it first, or check the name\n"
UNREACHABLE = "orch: could not reach origin to check that branch %s exists - nothing was set\n"
UNREADABLE = "orch: state.json cannot be read - run orch.sh doctor --flow\n"


def on_origin(git, *names):
    """<git> with origin answering that it has each of <names>, each a valid
    branch name."""
    for name in names:
        git.seed("origin_has_branch", name, answer=True)
        git.seed("is_branch_name", name, answer=True)
    return git


@pytest.mark.parametrize("args", [(), ("uat", "--flaw")], ids=["none", "misspelt-flag"])
def test_set_refuses_its_arguments_with_its_usage_line(tmp_path, seed, capsys, args):
    git = on_origin(on_origin_head(checkout(tmp_path)), "uat")

    assert orch(capsys, seed, git, "set", *args) == (1, "", SET_USAGE)
    assert setting(git) == "<unset>"


def test_every_worktree_of_the_clone_shares_the_setting(tmp_path, seed, capsys):
    """Against real repositories under tmp_path, origin a local bare one, so
    the setting is read back as git keeps it for the whole clone."""
    root, _ = origin_main_clone(tmp_path, {"a.txt": "a\n"})
    run_git(root, "push", "-q", "origin", "HEAD:refs/heads/uat")
    wt = worktree_add(root, tmp_path / "wt", "-b", "base-wt")

    assert orch(capsys, seed, Git(str(root)), "set", "uat") == (0, "uat (set)\n", "")
    assert orch(capsys, seed, Git(str(wt)), "show") == (0, "uat (set)\n", "")


def test_set_refuses_an_invalid_branch_name_before_origin_is_asked(tmp_path, seed, capsys):
    git = on_origin_head(checkout(tmp_path, orchestrator__base="uat"))
    git.seed("origin_has_branch", "release-*", answer=None)

    assert orch(capsys, seed, git, "set", "release-*") == (
        1, "", "orch: release-* is not a valid branch name - nothing was set\n")
    assert setting(git) == "uat"


def test_set_refuses_a_branch_missing_from_origin_leaving_the_config_untouched(tmp_path, seed,
                                                                              capsys):
    git = on_origin_head(checkout(tmp_path))
    git.seed("is_branch_name", "nosuch", answer=True)
    git.seed("origin_has_branch", "nosuch", answer=False)

    assert orch(capsys, seed, git, "set", "nosuch") == (1, "", MISSING % "nosuch")
    assert setting(git) == "<unset>"


def test_set_refuses_when_origin_cannot_be_reached_to_verify(tmp_path, seed, capsys):
    git = on_origin_head(checkout(tmp_path, orchestrator__base="uat"))
    git.seed("origin_has_branch", "main", answer=None)

    assert orch(capsys, seed, git, "set", "main") == (1, "", UNREACHABLE % "main")
    assert setting(git) == "uat"


def test_set_accepts_a_branch_origin_has_writing_orchestrator_base(tmp_path, seed, capsys):
    git = on_origin(on_origin_head(checkout(tmp_path)), "uat")

    assert orch(capsys, seed, git, "set", "uat") == (0, "uat (set)\n", "")
    assert setting(git) == "uat"


def test_setting_the_default_branch_origin_head_names_acts_as_clearing(tmp_path, seed, capsys):
    git = on_origin(on_origin_head(checkout(tmp_path, orchestrator__base="uat")), "main")

    assert orch(capsys, seed, git, "set", "main") == (0, "main (default)\n", "")
    assert setting(git) == "<unset>"


def test_a_guessed_main_is_stored_as_a_setting(tmp_path, seed, capsys):
    """With gh failing and origin/HEAD gone, the only main is the fallback
    literal, so setting it is stored, not cleared."""
    git = on_origin(checkout(tmp_path), "main")

    assert orch(capsys, seed, git, "set", "main") == (0, "main (set)\n", "")
    assert setting(git) == "main"


def test_github_s_main_clears_the_setting(tmp_path, seed, capsys):
    seed.default_branch("main")
    git = on_origin(checkout(tmp_path, orchestrator__base="uat"), "main")

    assert orch(capsys, seed, git, "set", "main") == (0, "main (default)\n", "")
    assert setting(git) == "<unset>"


def counting(seed):
    """The gh fake over <seed>'s store, counting its default-branch asks."""
    return CountingGh(seed.store, {}, sleep=lambda _: None)


def test_set_beside_a_base_less_flow_asks_github_for_the_default_branch_once(tmp_path, seed,
                                                                            capsys):
    """One run asks GitHub for the default branch once, however many times its
    check, its output line and its active-flow note read it."""
    hold_flow(tmp_path, slug="counted", phase="spec")
    seed.default_branch("main")
    git = on_origin(checkout(tmp_path, orchestrator__base="uat"), "main")
    gh = counting(seed)

    assert orch(capsys, seed, git, "set", "main", gh=gh) == (0, "main (default)\n", "")
    assert len(gh.default_asks) == 1
    assert setting(git) == "<unset>"


@pytest.mark.parametrize("head, line", [(True, "main (default)\n"), (False, "main (set)\n")],
                         ids=["origin-head-present", "origin-head-deleted"])
def test_set_with_the_default_branch_read_failing_asks_it_once(tmp_path, seed, capsys, head, line):
    hold_flow(tmp_path, slug="counted", phase="spec")
    seed.fail("adapter_repo_default_branch", GH_502)
    git = on_origin(checkout(tmp_path), "main")
    if head:
        on_origin_head(git)
    gh = counting(seed)

    assert orch(capsys, seed, git, "set", "main", gh=gh) == (0, line, "")
    assert len(gh.default_asks) == 1


def test_set_says_nothing_more_when_the_active_flow_already_has_that_base(tmp_path, seed, capsys):
    hold_flow(tmp_path, slug="flowbase", phase="spec", base="uat")
    git = on_origin(on_origin_head(checkout(tmp_path)), "uat")

    assert orch(capsys, seed, git, "set", "uat") == (0, "uat (set)\n", "")


def test_set_notes_that_an_active_flow_with_another_base_keeps_its_own(tmp_path, seed, capsys):
    state = hold_flow(tmp_path, slug="flowbase", phase="spec", base="uat")
    before = state.read_text()
    git = on_origin(on_origin_head(checkout(tmp_path, orchestrator__base="uat")), "main")

    assert orch(capsys, seed, git, "set", "main") == (
        0, "main (default)\nnote: the active flow flowbase keeps its own base branch: uat\n", "")
    assert state.read_text() == before


def test_set_beside_a_done_flow_gives_no_note(tmp_path, seed, capsys):
    hold_flow(tmp_path, slug="flowbase", phase="done", base="uat")
    git = on_origin(on_origin_head(checkout(tmp_path)), "main")

    assert orch(capsys, seed, git, "set", "main") == (0, "main (default)\n", "")


def test_set_on_a_truncated_state_json_dies_leaving_orchestrator_base_unchanged(tmp_path, seed,
                                                                               capsys):
    write(tmp_path, ".orchestrator/state.json", raw='{"slug": "basetrunc", "pha')
    git = on_origin(on_origin_head(checkout(tmp_path, orchestrator__base="keep")), "uat")

    assert orch(capsys, seed, git, "set", "uat") == (1, "", UNREADABLE)
    assert setting(git) == "keep"


def test_set_from_another_directory_sets_the_handed_checkout_s_base_beside_its_flow(
        tmp_path, seed, capsys, elsewhere):
    # The process's repository has no origin to ask and no flow.
    root, _ = origin_main_clone(tmp_path, {"a.txt": "a\n"})
    run_git(root, "push", "-q", "origin", "HEAD:refs/heads/uat")
    hold_flow(root, slug="flowbase", phase="spec", issue=7, base="main")

    assert outcome(capsys, lambda: module.run(["set", "uat"], run_context(Git(), {}, str(root)),
                                              gh=fake(seed))) == (
        0, "uat (set)\nnote: the active flow flowbase keeps its own base branch: main\n", "")
    assert run_git(root, "config", "orchestrator.base") == "uat"


def test_show_and_clear_from_another_directory_read_the_handed_checkout_s_base(
        tmp_path, seed, capsys, elsewhere):
    # The process's repository has no origin and no base setting.
    root = uat_default_clone(tmp_path)
    run_git(root, "config", "orchestrator.base", "main")

    def base(op):
        return outcome(capsys, lambda: module.run([op], run_context(Git(), {}, str(root)),
                                                  gh=fake(seed)))

    assert base("show") == (0, "main (set)\n", "")
    assert base("clear") == (0, "uat (default)\n", "")
    assert base("show") == (0, "uat (default)\n", "")


# --- one base-setting read per run ------------------------------------------------------


@pytest.mark.parametrize("config, line", [({"orchestrator__base": "uat"}, "uat (set)\n"),
                                          ({}, "main (default)\n")], ids=["set", "unset"])
def test_show_reads_the_base_setting_once(tmp_path, seed, capsys, config, line):
    git = on_origin_head(checkout(tmp_path, ReadCountingGit, **config))

    assert orch(capsys, seed, git, "show") == (0, line, "")
    assert git.base_reads == 1


def test_clear_reads_the_base_setting_once(tmp_path, seed, capsys):
    git = on_origin_head(checkout(tmp_path, ReadCountingGit, orchestrator__base="uat"))

    assert orch(capsys, seed, git, "clear") == (0, "main (default)\n", "")
    assert git.base_reads == 1


def test_set_beside_a_flow_with_another_base_reads_the_base_setting_once(tmp_path, seed, capsys):
    hold_flow(tmp_path, slug="flowbase", phase="spec", base="main")
    git = on_origin(on_origin_head(checkout(tmp_path, ReadCountingGit)), "uat")

    assert orch(capsys, seed, git, "set", "uat") == (
        0, "uat (set)\nnote: the active flow flowbase keeps its own base branch: main\n", "")
    assert git.base_reads == 1


def test_set_naming_the_default_branch_reads_the_base_setting_once(tmp_path, seed, capsys):
    git = on_origin(on_origin_head(checkout(tmp_path, ReadCountingGit, orchestrator__base="uat")),
                    "main")

    assert orch(capsys, seed, git, "set", "main") == (0, "main (default)\n", "")
    assert git.base_reads == 1


@pytest.mark.parametrize("argv, after", [(("set", "uat"), "uat"), (("clear",), "<unset>")],
                         ids=["set", "clear"])
def test_set_and_clear_make_their_write_then_refuse_a_config_git_cannot_read(tmp_path, seed,
                                                                             capsys, argv, after):
    git = on_origin(on_origin_head(checkout(tmp_path, orchestrator__base="keep")), "uat")
    git.config_read_fails.add("global")

    assert orch(capsys, seed, git, *argv) == (1, "", UNREADABLE_CONFIG)
    git.config_read_fails.clear()
    assert setting(git) == after


# --- set --flow ------------------------------------------------------------------------

NO_FLOW = "orch: no active flow - nothing was set\n"
STAMP = "sentinel"


def flow_at(tmp_path, phase="spec", branch=None, base="main"):
    """state.json of the flow flowbase on issue 7 at <phase>, holding <branch>
    and recorded on <base>, updated stamped STAMP: its path."""
    return hold_flow(tmp_path, slug="flowbase", phase=phase, issue=7, base=base, branch=branch,
                     updated=STAMP)


def state_of(state):
    """The state file <state>'s object."""
    return json.loads(state.read_text())


@pytest.mark.parametrize("args", [("main", "--flow"), ("--flow", "main")],
                         ids=["flag-after", "flag-before"])
def test_set_flow_records_the_flow_s_base_leaving_the_checkout_setting(tmp_path, seed, capsys,
                                                                       args):
    state = flow_at(tmp_path, base="uat")
    git = on_origin(on_origin_head(checkout(tmp_path, orchestrator__base="uat")), "main")

    assert orch(capsys, seed, git, "set", *args) == (0, "main (flow)\n", "")
    recorded = state_of(state)
    assert (recorded["base"], setting(git)) == ("main", "uat")
    assert recorded["updated"] != STAMP


def refused(capsys, seed, git, state, name, err, env=None):
    """`base set <name> --flow` refused with <err>, exit 1, the state file
    <state> (None for none) and the checkout setting left as they were."""
    before = state.read_text() if state else None
    assert orch(capsys, seed, git, "set", name, "--flow", env=env) == (1, "", err)
    assert (state.read_text() if state else None, setting(git)) == (before, "<unset>")
    return True


def test_set_flow_with_no_state_json_is_no_active_flow(tmp_path, seed, capsys):
    assert refused(capsys, seed, on_origin(checkout(tmp_path), "uat"), None, "uat", NO_FLOW)


def test_set_flow_refuses_a_done_flow_as_no_active_flow(tmp_path, seed, capsys):
    state = flow_at(tmp_path, phase="done")
    assert refused(capsys, seed, on_origin(checkout(tmp_path), "uat"), state, "uat", NO_FLOW)


def test_set_flow_on_a_truncated_state_json_dies_unreadable(tmp_path, seed, capsys):
    state = write(tmp_path, ".orchestrator/state.json", raw='{"slug": "basetrunc", "pha')
    assert refused(capsys, seed, on_origin(checkout(tmp_path), "uat"), state, "uat", UNREADABLE)


BRANCHED = "orch: flow flowbase already has branch orch/7-flowbase - its base can "


def test_set_flow_refuses_once_the_flow_has_a_branch_saying_to_abort(tmp_path, seed, capsys):
    state = flow_at(tmp_path, branch="orch/7-flowbase")
    assert refused(capsys, seed, on_origin(checkout(tmp_path), "main"), state, "main",
                   BRANCHED + "no longer change; abort to start again on another base\n")


@pytest.mark.parametrize("host, redo", [
    ("claude", "/orchestrator:redo"),
    ("junie", "/orchestrator:redo (or orch-flow's Redo section)")])
def test_set_flow_at_the_review_phase_names_redo_as_the_way_back(tmp_path, seed, capsys, host,
                                                                 redo):
    state = flow_at(tmp_path, phase="review", branch="orch/7-flowbase")
    assert refused(capsys, seed, on_origin(checkout(tmp_path), "main"), state, "main",
                   BRANCHED + "change again once %s retires it\n" % redo,
                   env={"ORCHESTRATOR_HOST": host})


def test_set_flow_refuses_an_invalid_branch_name_before_origin_is_asked(tmp_path, seed, capsys):
    state = flow_at(tmp_path)
    git = checkout(tmp_path)
    git.seed("origin_has_branch", "bad..name", answer=None)
    assert refused(capsys, seed, git, state, "bad..name",
                   "orch: bad..name is not a valid branch name - nothing was set\n")


@pytest.mark.parametrize("answer, err", [(False, MISSING % "nosuch"),
                                         (None, UNREACHABLE % "nosuch")],
                         ids=["missing", "unreachable"])
def test_set_flow_makes_plain_set_s_origin_check(tmp_path, seed, capsys, answer, err):
    state = flow_at(tmp_path)
    git = checkout(tmp_path)
    git.seed("is_branch_name", "nosuch", answer=True)
    git.seed("origin_has_branch", "nosuch", answer=answer)
    assert refused(capsys, seed, git, state, "nosuch", err)
