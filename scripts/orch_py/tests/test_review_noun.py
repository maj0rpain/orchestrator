"""The review noun's entry, review.run, in-process in a FakeGit checkout
under tmp_path with tmp_path flow state and review records: the cases of the
bash review begin, path, terminal, resume and retire sections, the usage lines
of `path`, `retire`, `ci` and `rerun`, and the one state read `terminal` and
`resume` make. Resume's cases that rest on git's worktree and discard semantics
run in a real repository instead: its first rerun, its dirty tree refused and
discarded, its rebase, its stopped git am, its side checkout, its off-branch
refusals and its runs from another directory. Its refusals of a loop that is
not pending or interrupted, and its mid-redo rerun, next and terminate, stay on
FakeGit.
Most of resume's discard cases, and its refusals off the flow's branch, run in
an autopilot session."""
from __future__ import annotations

import json
import shutil

import pytest

from conftest import (AUTOPILOT, PINNED_CLOCK, CLAUDE, TICKET_PARENT, FakeClock, am_stopped,
                      answered, committed, exclude_of, fake, hold_flow, interactive_refusal,
                      move_elsewhere, orch_review, outcome, rebasing, record, record_base, refuse,
                      run_git, run_git_failing, state_json, stopped_am, tip, worktree_add, write)
from orch import review
from orch.cli import run_context
from orch.git import Git
from orch.git_fake import FakeGit
from orch.git_helpers import exclude_orch_dirs


# --- usage lines --------------------------------------------------------------


@pytest.mark.parametrize("argv, code, usage", [
    (("path", "1", "2"), 1, "usage: orch.sh review path [iteration]"),
    (("retire",), 1, "usage: orch.sh review retire <n>"),
    (("ci", "1", "2"), 2, "usage: orch.sh review ci [--no-wait] [<pr>]"),
    (("base-ci", "9"), 2, "usage: orch.sh review base-ci"),
    (("rerun", "1", "2"), 2, "usage: orch.sh review rerun <pr>"),
], ids=["path", "retire", "ci", "base-ci", "rerun"])
def test_each_verb_given_the_wrong_arguments_dies_with_its_usage_line(root, capsys, argv, code,
                                                                       usage, seed):
    hold_flow(root, slug="x", phase="review", issue=7, pr=9, iteration=1)

    assert answered(capsys, orch_review(seed, root, *argv)) == (code, "", "orch: %s\n" % usage)
    assert not exclude_of(root).exists()


# --- review begin -------------------------------------------------------------


def flow(root, **state):
    """A flow at phase review on issue #7 in the checkout at <root>, with
    <state>'s keys, a phase among them overriding review: its state.json."""
    return hold_flow(root, **dict(dict(slug="x", phase="review", issue=7), **state))


def state_of(root):
    """<root>'s state.json, read."""
    return json.loads(state_json(root).read_text())


SPENT = ("orch: budget of %s iterations spent - stop the loop and report, do not start"
         " another\n")


def test_begin_past_the_budget_refuses_leaving_the_flow_as_it_was(root, capsys, seed):
    state = flow(root, iteration=5, budget=5)
    before = state.read_text()

    assert answered(capsys, orch_review(seed, root, "begin")) == (1, "", SPENT % 5)
    assert state.read_text() == before


@pytest.mark.parametrize("budget", [{}, {"budget": "lots"}, {"budget": "9" * 5000}],
                         ids=["missing", "non-numeric", "5000-digits"])
def test_begin_reads_a_budget_nobody_counted_as_the_default_of_5(root, capsys, budget, seed):
    flow(root, iteration=4, **budget)

    assert orch_review(seed, root, "begin") == 0
    assert capsys.readouterr() == ("5\n", "")
    assert answered(capsys, orch_review(seed, root, "begin")) == (1, "", SPENT % 5)


def test_begin_prints_the_next_iteration_and_records_it(root, capsys, seed):
    flow(root, iteration=2, budget=5, flake_rerun_used=True)

    assert orch_review(seed, root, "begin", env=CLAUDE, clock=FakeClock(PINNED_CLOCK)) == 0
    assert capsys.readouterr() == ("3\n", "")
    assert {k: state_of(root)[k] for k in ("iteration", "flake_rerun_used", "updated")} == {
        "iteration": 3, "flake_rerun_used": True, "updated": "2026-01-02T03:04:05Z"}


def test_a_loop_s_first_iteration_renews_its_flake_rerun_in_the_same_write(root, capsys, seed):
    flow(root, iteration=0, budget=5, flake_rerun_used=True)

    assert orch_review(seed, root, "begin") == 0
    assert capsys.readouterr() == ("1\n", "")
    assert state_of(root)["iteration"] == 1
    # JSON false, never the number 0, which compares equal to False.
    assert state_of(root)["flake_rerun_used"] is False


def test_the_iteration_after_a_recorded_terminal_state_starts_a_loop_renewing_the_rerun(
        root, capsys, seed):
    flow(root, iteration=2, budget=5, flake_rerun_used=True)
    record(root, 2, raw="## Terminal state\nstop - CI failing.\n")

    assert orch_review(seed, root, "begin") == 0
    assert capsys.readouterr() == ("3\n", "")
    assert (state_of(root)["iteration"], state_of(root)["flake_rerun_used"]) == (3, False)


@pytest.mark.parametrize("text", ["## Findings\nNone\n", "## Terminal state\n\n  \n"],
                         ids=["no-section", "empty-section"])
def test_a_record_with_no_terminal_state_leaves_the_flake_rerun_spent(root, capsys, text, seed):
    flow(root, iteration=2, budget=5, flake_rerun_used=True)
    record(root, 2, raw=text)

    assert orch_review(seed, root, "begin") == 0
    assert capsys.readouterr() == ("3\n", "")
    assert state_of(root)["flake_rerun_used"] is True


@pytest.mark.parametrize("iteration", ["abc", "9" * 5000, "0" * 5000],
                         ids=["word", "5000-digits", "5000-zeros"])
def test_begin_on_an_iteration_that_is_no_number_dies_recording_nothing(
        root, capsys, seed, iteration):
    state = flow(root, iteration=iteration, budget=5)
    before = state.read_text()

    assert answered(capsys, orch_review(seed, root, "begin")) == (
        1, "", "orch: not an iteration number: %s\n" % iteration)
    assert state.read_text() == before


# --- review path --------------------------------------------------------------


def review_dir(root):
    return root / ".orchestrator" / "review"


@pytest.mark.parametrize("argv, name", [((), "iteration-05.md"), (("2",), "iteration-02.md"),
                                        (("123",), "iteration-123.md")],
                         ids=["recorded", "padded", "wide"])
def test_path_prints_the_iteration_s_flat_record_making_the_review_directory(root, capsys, argv,
                                                                            name, seed):
    flow(root, iteration=5)

    assert orch_review(seed, root, "path", *argv) == 0
    assert capsys.readouterr() == ("%s/%s\n" % (review_dir(root), name), "")
    assert review_dir(root).is_dir()


@pytest.mark.parametrize("n", ["nope", "-1"])
def test_path_refuses_what_is_not_an_iteration_number_printing_no_path(root, capsys, n, seed):
    flow(root, iteration=5)

    assert answered(capsys, orch_review(seed, root, "path", n)) == (
        1, "", "orch: not an iteration number: %s\n" % n)


# --- review terminal ----------------------------------------------------------


@pytest.mark.parametrize("text, out, status", [
    ("## Terminal state\nready\n", "ready\n", 0),
    (None, "pending\n", 1),
], ids=["ready", "pending"])
def test_terminal_prints_the_classification_and_exits_its_status(root, capsys, seed, text, out,
                                                                 status):
    flow(root, iteration=2, budget=5)
    if text is not None:
        record(root, 2, raw=text)

    assert orch_review(seed, root, "terminal") == status
    assert capsys.readouterr() == (out, "")


def test_terminal_on_a_review_directory_it_cannot_make_prints_unreadable_and_a_blank_line(
        root, capsys, seed):
    flow(root, iteration=2, budget=5)
    review_dir(root).write_text("not a directory\n")

    assert orch_review(seed, root, "terminal") == 1
    assert capsys.readouterr() == (
        "unreadable\ncannot create the review directory %s\n\n" % review_dir(root), "")


MALFORMED = ("malformed\nexpected: first line 'ready', or 'stop' with its reason after a"
             " separator (-, –, —, :) or on the lines below\n")


def midway(root, branch="orch/21-rtmid-redo-1"):
    """A flow at review on issue #21, slug rtmid, whose redo review has
    retired iteration 1 of budget 1 into pre-redo-1/ and, on <branch>,
    not yet made its closing write: the retired record's path."""
    flow_state = dict(slug="rtmid", phase="review", issue=21, branch=branch, redo_count=1,
                      iteration=1, budget=1)
    hold_flow(root, **flow_state)
    retired = review_dir(root) / "pre-redo-1" / "iteration-01.md"
    retired.parent.mkdir(parents=True)
    return retired


@pytest.mark.parametrize("text, out, status", [
    ("## Terminal state\nstop\nCI failed twice.\n", "stop\nCI failed twice.\n", 0),
    (None, "interrupted\n", 1),
    ("## Terminal state\nstopped here\n", MALFORMED, 1),
], ids=["stop", "no-record", "malformed"])
def test_terminal_mid_redo_reads_the_retired_record(root, capsys, text, out, status, seed,
                                                    handed_state):
    retired = midway(root)
    if text is None:
        shutil.rmtree(str(retired.parent))
    else:
        retired.write_text(text)

    assert orch_review(seed, root, "terminal", env=CLAUDE) == status
    assert capsys.readouterr() == (out, "")


def test_after_a_completed_redo_the_flow_branch_reads_its_flat_record_alone(root, capsys, seed):
    midway(root, branch="orch/21-rtmid").write_text("## Terminal state\nstop\nold.\n")

    assert orch_review(seed, root, "terminal") == 1
    assert capsys.readouterr() == ("interrupted\n", "")


# --- review retire ------------------------------------------------------------


def records(root, *names):
    """Each of <names> written empty under <root>'s review directory."""
    for name in names:
        write(review_dir(root), name, raw="")


def review_files(root):
    """Every file under <root>'s review directory, by its path there."""
    return sorted(p.relative_to(review_dir(root)).as_posix()
                  for p in review_dir(root).rglob("*") if p.is_file())


def test_retire_moves_every_record_and_its_reports_into_the_redo_s_folder(root, capsys, seed):
    flow(root)
    records(root, "iteration-01.md", "iteration-03.md", "iteration-03-spec.md", "notes.md")

    assert orch_review(seed, root, "retire", "2", env=CLAUDE) == 0
    assert capsys.readouterr() == ("%s/pre-redo-2\n" % review_dir(root), "")
    assert review_files(root) == ["notes.md", "pre-redo-2/iteration-01.md",
                                  "pre-redo-2/iteration-03-spec.md", "pre-redo-2/iteration-03.md"]


def test_retire_with_nothing_to_move_prints_the_folder_and_makes_none(root, capsys, seed):
    flow(root)

    assert orch_review(seed, root, "retire", "1") == 0
    assert capsys.readouterr() == ("%s/pre-redo-1\n" % review_dir(root), "")
    assert list(review_dir(root).iterdir()) == []


def test_retire_resumes_into_the_folder_a_died_run_of_the_same_redo_made(root, capsys, seed):
    flow(root)
    records(root, "pre-redo-1/iteration-01.md", "iteration-02.md")

    assert orch_review(seed, root, "retire", "1") == 0
    assert capsys.readouterr() == ("%s/pre-redo-1\n" % review_dir(root), "")
    assert review_files(root) == ["pre-redo-1/iteration-01.md", "pre-redo-1/iteration-02.md"]


def test_retire_refuses_to_overwrite_a_record_moving_nothing(root, capsys, seed):
    flow(root)
    records(root, "pre-redo-1/iteration-02.md", "iteration-01.md", "iteration-02.md")

    assert answered(capsys, orch_review(seed, root, "retire", "1")) == (
        1, "", "orch: %s/pre-redo-1 already holds a review record - redo_count should only"
        " increase - refusing to overwrite it\n" % review_dir(root))
    assert review_files(root) == ["iteration-01.md", "iteration-02.md",
                                  "pre-redo-1/iteration-02.md"]


def test_retire_refuses_what_is_not_a_redo_number(root, capsys, seed):
    flow(root)
    records(root, "iteration-01.md")

    assert answered(capsys, orch_review(seed, root, "retire", "nope")) == (
        1, "", "orch: not a redo number: nope\n")
    assert review_files(root) == ["iteration-01.md"]


# --- review resume (ADR-0054) -------------------------------------------------


def dead_run(root):
    """What a run that died in iteration 2 leaves in the checkout at <root>:
    a flow on TICKET_PARENT at iteration 2 of budget 5, iteration 1's record
    and iteration 2's two reviewer reports."""
    flow(root, branch=TICKET_PARENT, iteration=2, budget=5)
    record(root, 1, raw="## Findings\nNone\n")
    records(root, "iteration-02-spec.md", "iteration-02-standards.md")


@pytest.fixture
def resuming(ticket_repo):
    """ticket_repo, the working directory, with .orchestrator/ git-excluded
    as a real flow's is, holding what dead_run leaves: its root."""
    exclude_orch_dirs(Git())
    dead_run(ticket_repo)
    return ticket_repo


def clean_on(root, branch):
    """A FakeGit checkout at <root> on <branch>, its tree clean."""
    git = FakeGit(toplevel=str(root))
    git.seed("current_branch", answer=branch)
    git.seed("dirty_paths", answer=[])
    return git


def orch_resume(seed, root, env=None):
    """`orch.sh review resume` in the real checkout at <root>: its exit
    code."""
    return orch_review(seed, root, "resume", env=env, git=Git())


def flow_files(root):
    """The state file's text and the review directory's files."""
    return state_json(root).read_text(), review_files(root)


def facts(root):
    """What a refused resume leaves as it was: the state file, the review
    directory and the tree's status."""
    return flow_files(root) + (run_git(root, "status", "--porcelain"),)


def test_resume_with_no_record_clears_the_dead_run_s_reports_and_reruns_it(resuming, capsys,
                                                                            seed):
    before = state_json(resuming).read_text()

    assert orch_resume(seed, resuming, CLAUDE) == 0
    assert capsys.readouterr() == ("rerun 2\n", "")
    assert review_files(resuming) == ["iteration-01.md"]
    assert state_json(resuming).read_text() == before


def test_resume_mid_redo_reruns_an_iteration_whose_flat_record_is_gone(root, capsys, seed,
                                                                         handed_state):
    dead_run(root)
    redo_branch = TICKET_PARENT + "-redo-1"
    flow(root, slug="feature", issue=5, branch=redo_branch, redo_count=1, iteration=2, budget=5)
    record(root, 2, raw="## Findings\nNone\n", under="pre-redo-1")

    assert orch_review(seed, root, "resume", git=clean_on(root, redo_branch)) == 0
    assert capsys.readouterr() == ("rerun 2\n", "")


def test_resume_with_a_record_short_of_the_budget_goes_on_to_the_next(root, capsys, seed):
    dead_run(root)
    record(root, 2, raw="## Findings\nNone\n")
    before = state_json(root).read_text()

    assert orch_review(seed, root, "resume", git=clean_on(root, TICKET_PARENT)) == 0
    assert capsys.readouterr() == ("next\n", "")
    assert "iteration-02-spec.md" in review_files(root)
    assert state_json(root).read_text() == before


def test_resume_with_a_record_at_the_budget_terminates(root, capsys, seed):
    dead_run(root)
    flow(root, branch=TICKET_PARENT, iteration=2, budget=2)
    record(root, 2, raw="## Findings\nNone\n")
    before = state_json(root).read_text()

    assert orch_review(seed, root, "resume", git=clean_on(root, TICKET_PARENT)) == 0
    assert capsys.readouterr() == ("terminate\n", "")
    assert state_json(root).read_text() == before


# These two seed nothing in git: a resume that asked it anything before
# refusing would find no current branch and die with another message.
@pytest.mark.parametrize("iteration, text, word", [
    (0, None, "none"),
    (2, "## Terminal state\nready\n", "ready"),
    (2, "## Terminal state\nstop - CI failed.\n", "stop"),
    (2, "## Terminal state\nstopped\n", "malformed"),
], ids=["none", "ready", "stop", "malformed"])
def test_resume_refuses_a_loop_that_is_not_pending_or_interrupted_touching_nothing(
        root, capsys, iteration, text, word, seed):
    dead_run(root)
    flow(root, branch=TICKET_PARENT, iteration=iteration, budget=5)
    if text is not None:
        record(root, 2, raw=text)
    before = flow_files(root)

    assert answered(capsys, orch_review(seed, root, "resume")) == (
        1, "", "orch: nothing to resume: review terminal says %s\n" % word)
    assert flow_files(root) == before


def test_resume_refuses_an_unreadable_record_touching_nothing(root, capsys, seed):
    dead_run(root)
    shutil.rmtree(str(review_dir(root)))
    review_dir(root).write_text("a file\n")
    before = state_json(root).read_text()

    assert answered(capsys, orch_review(seed, root, "resume")) == (
        1, "", "orch: nothing to resume: review terminal says unreadable\n")
    assert state_json(root).read_text() == before


def test_a_dirty_tree_in_an_interactive_main_checkout_is_refused_touching_nothing(resuming,
                                                                                  capsys, seed):
    (resuming / "README.md").write_text("hand edit\n")
    before = facts(resuming)

    assert answered(capsys, orch_resume(seed, resuming)) == (
        1, "", interactive_refusal(resuming, "README.md"))
    assert facts(resuming) == before


def test_on_the_flow_s_branch_under_autopilot_resume_discards_then_reruns(resuming, capsys, seed):
    (resuming / "README.md").write_text("hand edit\n")
    (resuming / "stray.txt").write_text("junk\n")

    assert orch_resume(seed, resuming, AUTOPILOT) == 0
    assert capsys.readouterr() == ("rerun 2\n", "")
    assert run_git(resuming, "status", "--porcelain") == ""


def test_a_rebase_in_progress_on_the_flow_s_branch_is_its_branch_and_discarded(resuming,
                                                                               capsys, seed):
    run_git(resuming, "checkout", "-qb", "side", TICKET_PARENT + "~1")
    committed(resuming, {"feature.txt": "from-side\n"}, "side")
    run_git(resuming, "checkout", "-q", TICKET_PARENT)
    run_git_failing(resuming, "rebase", "-q", "side")

    assert orch_resume(seed, resuming, AUTOPILOT) == 0
    assert capsys.readouterr() == ("rerun 2\n", "")
    assert not rebasing(str(resuming))
    assert run_git(resuming, "branch", "--show-current") == TICKET_PARENT


def test_a_clean_tree_am_on_the_flow_s_branch_under_autopilot_is_discarded_then_reruns(
        resuming, capsys, seed):
    before = stopped_am(resuming, "feature.txt")

    assert orch_resume(seed, resuming, AUTOPILOT) == 0
    assert capsys.readouterr() == ("rerun 2\n", "")
    assert (am_stopped(resuming), tip(resuming, TICKET_PARENT)) == (False, before)


@pytest.mark.parametrize("how, recorded, message", [
    ("other", TICKET_PARENT, "the current branch stray is not the flow's branch %s" % TICKET_PARENT),
    ("detached", TICKET_PARENT, "the current checkout is on no branch"),
    ("other", None, "on stray, the active flow records no branch yet"),
], ids=["another-branch", "detached", "no-branch-recorded"])
def test_resume_off_the_flow_s_branch_is_refused_discarding_nothing(resuming, capsys, how,
                                                                     recorded, message, seed):
    flow(resuming, branch=recorded, iteration=2, budget=5)
    run_git(resuming, "checkout", "-qb", "stray")
    if how == "detached":
        run_git(resuming, "checkout", "-q", "--detach")
    (resuming / "README.md").write_text("hand edit\n")
    before = facts(resuming)

    assert answered(capsys, orch_resume(seed, resuming, AUTOPILOT)) == (
        1, "", "orch: review resume: %s - nothing was discarded\n" % message)
    assert facts(resuming) == before


def test_with_the_flow_done_only_a_quick_branch_is_resumed_onto(resuming, capsys, seed):
    flow(resuming, branch=TICKET_PARENT, iteration=2, budget=5, phase="done")
    run_git(resuming, "checkout", "-qb", "stray")
    before = facts(resuming)

    assert answered(capsys, orch_resume(seed, resuming, AUTOPILOT)) == (
        1, "", "orch: review resume: no active flow, and stray is not a quick implementation's"
        " branch - nothing was discarded\n")
    assert facts(resuming) == before


def test_a_dirty_tree_in_a_side_checkout_is_discarded_in_a_plain_session(resuming, tmp_path,
                                                                         capsys, monkeypatch, seed):
    side = worktree_add(resuming, tmp_path / "side", "-b", "sideflow")
    monkeypatch.chdir(side)
    flow(side, branch="sideflow", iteration=1, budget=3)
    (side / "README.md").write_text("hand edit\n")

    assert orch_resume(seed, side) == 0
    assert capsys.readouterr() == ("rerun 1\n", "")
    assert run_git(side, "status", "--porcelain") == ""


def test_resume_from_another_directory_reads_the_handed_checkout_s_branch_record(
        resuming, capsys, seed, elsewhere):
    flow(resuming, branch=TICKET_PARENT, iteration=2, budget=5, phase="done")
    run_git(resuming, "checkout", "-qb", "quick/9-thing")
    record_base(resuming, "quick/9-thing", "main")
    (resuming / "stray.txt").write_text("junk\n")

    assert outcome(capsys, lambda: review.run(
        ["resume"], run_context(Git(), AUTOPILOT, str(resuming)), gh=fake(seed))) == (
        0, "rerun 2\n", "")
    assert run_git(resuming, "status", "--porcelain") == ""


def test_resume_handed_a_relative_root_names_a_report_it_cannot_clear_under_it(
        resuming, capsys, seed, monkeypatch):
    refuse(monkeypatch, "remove", review_dir(resuming) / "iteration-02-spec.md")
    monkeypatch.chdir(resuming.parent)

    assert outcome(capsys, lambda: review.run(
        ["resume"], run_context(Git(), CLAUDE, resuming.name), gh=fake(seed))) == (
        1, "", "orch: could not clear the dead iteration's reviewer report"
               " repo/.orchestrator/review/iteration-02-spec.md\n")


def test_resume_handed_a_relative_root_only_its_adapter_resolves_clears_at_the_directory(
        resuming, capsys, seed, tmp_path, monkeypatch):
    move_elsewhere(tmp_path, monkeypatch)

    assert outcome(capsys, lambda: review.run(
        ["resume"], run_context(Git(cwd=str(resuming.parent)), CLAUDE, resuming.name),
        gh=fake(seed))) == (0, "rerun 2\n", "")
    assert review_files(resuming) == ["iteration-01.md"]


# --- a relative root ----------------------------------------------------------
#
# The checkout handed as the relative root "repo", which only the adapter
# resolves: the process's directory, elsewhere, holds no such name.

# The review directory under the root as given.
GIVEN_REVIEW = "repo/.orchestrator/review"


def test_begin_handed_a_relative_root_reads_its_flow_and_record_at_the_directory(
        root, capsys, seed, elsewhere):
    flow(root, iteration=2, budget=5, flake_rerun_used=True)
    record(root, 2, raw="## Terminal state\nstop - CI failing.\n")

    assert answered(capsys, orch_review(seed, root, "begin", relative=True)) == (0, "3\n", "")
    assert (state_of(root)["iteration"], state_of(root)["flake_rerun_used"]) == (3, False)


def test_path_handed_a_relative_root_prints_the_record_under_the_directory(root, capsys, seed,
                                                                           elsewhere):
    flow(root, iteration=2)

    assert answered(capsys, orch_review(seed, root, "path", relative=True)) == (
        0, "%s/iteration-02.md\n" % review_dir(root), "")


def test_terminal_handed_a_relative_root_reads_the_record_at_the_directory(root, capsys, seed,
                                                                           elsewhere):
    flow(root, iteration=2, budget=5)
    record(root, 2, raw="## Terminal state\nstop - CI failing.\n")

    assert answered(capsys, orch_review(seed, root, "terminal", relative=True)) == (
        0, "stop\nCI failing.\n", "")


def test_retire_handed_a_relative_root_moves_and_prints_under_the_directory(root, capsys, seed,
                                                                            elsewhere):
    flow(root)
    records(root, "iteration-01.md")

    assert answered(capsys, orch_review(seed, root, "retire", "1", relative=True)) == (
        0, "%s/pre-redo-1\n" % review_dir(root), "")
    assert review_files(root) == ["pre-redo-1/iteration-01.md"]


def test_retire_handed_a_relative_root_refuses_an_overwrite_naming_the_directory(
        root, capsys, seed, elsewhere):
    """move_files_aside, a cross-noun helper, names the pre-redo folder under
    the directory it is handed, never under the root as given."""
    flow(root)
    records(root, "pre-redo-1/iteration-01.md", "iteration-01.md")

    assert answered(capsys, orch_review(seed, root, "retire", "1", relative=True)) == (
        1, "", "orch: %s/pre-redo-1 already holds a review record - redo_count should only"
        " increase - refusing to overwrite it\n" % review_dir(root))
    assert review_files(root) == ["iteration-01.md", "pre-redo-1/iteration-01.md"]


@pytest.mark.parametrize("argv, code, out, err", [
    (("path",), 1, "", "orch: cannot create the review directory %s\n" % GIVEN_REVIEW),
    (("terminal",), 1, "unreadable\ncannot create the review directory %s\n\n" % GIVEN_REVIEW,
     ""),
    (("retire", "1"), 1, "", "orch: cannot create the review directory %s\n" % GIVEN_REVIEW),
], ids=["path", "terminal", "retire"])
def test_a_review_directory_a_relative_root_cannot_make_is_named_under_the_root_as_given(
        root, capsys, seed, elsewhere, argv, code, out, err):
    flow(root, iteration=2, budget=5)
    review_dir(root).write_text("not a directory\n")

    assert answered(capsys, orch_review(seed, root, *argv, relative=True)) == (code, out, err)
