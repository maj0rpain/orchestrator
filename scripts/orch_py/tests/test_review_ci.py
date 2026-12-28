"""The review noun's ci verb, `review ci [--no-wait] [<pr>]`, run in-process
through review.run in a FakeGit checkout under tmp_path - or, for a handed
checkout read from another repository's directory, a real one - with flow
state and the wait store there, the gh fake on its store and a FakeClock -
its sleep advancing its clock, so no test sleeps - each call checked by its
stdout, stderr, exit code and the files it leaves: the cases of the bash
review ci, required-scope-asked-no-more-after-none (#5085),
grace-from-the-push (#475), --no-wait, no-CI-evidence (#476) and review ci
<pr> sections, and the rate limits met inside it. The classification
interface's cases call it directly."""
from __future__ import annotations

import pytest

from conftest import (CLAUDE, GITHUB_LIMIT_LINE, GITHUB_ORIGIN, NOW, FakeClock,
                      answered, committed, exclude_of, fake, git_repo, hold_flow,
                      move_elsewhere, orch_review, pause_of, snapshot, unwritable_exclude,
                      wait_dir, waits)
from orch import review, wait
from orch.ci import CiCall, Verdict, ci_classify, ci_ready_gate
from orch.gh import Check
from orch.cli import run_context
from orch.git import Git
from orch.git_fake import FakeGit
from orch.repo import REPO_REMEDY

# The short knobs `ci` runs a call under, which the call's own env may
# replace.
KNOBS = {"ORCH_CI_GRACE": "0.3", "ORCH_CI_TIMEOUT": "1", "ORCH_CI_INTERVAL": "0.05"}
# A wait spent over several calls: no grace, a short timeout and wait block.
SPEND = {"ORCH_CI_GRACE": "0", "ORCH_CI_TIMEOUT": "2", "ORCH_WAIT_BLOCK": "0.5"}
HEAD = "a" * 40
EARLIER = "2" * 40
NEWER = "4" * 40
TRACKING = "refs/remotes/origin/topic"
INDENT = "      "


def checkout(root):
    """The FakeGit of the checkout at <root>, its origin on GitHub."""
    return FakeGit(GITHUB_ORIGIN, toplevel=str(root))


def ci(root, seed, *argv, env=None, clock=None, git=None, gh=None, relative=False):
    """`orch.sh review ci <argv>` through orch_review, under Claude Code's
    plain session with KNOBS and <env> over them, the checkout handed as a
    relative root with <relative>: its exit code."""
    env = dict(dict(CLAUDE, **KNOBS), **(env or {}))
    return orch_review(seed, root, "ci", *argv, env=env, clock=clock, git=git, gh=gh,
                       relative=relative)


@pytest.fixture
def bare_flow(root, seed):
    """A flow at review with PR #7 recorded, open from topic onto main in
    the store, and no CI signal anywhere."""
    hold_flow(root, slug="reviewci", phase="review", issue=3, pr=7)
    seed.pr(7, "open", "topic", "main")
    return root


@pytest.fixture
def flow(bare_flow, seed):
    """bare_flow, the base tip's one check run as the CI evidence that keeps
    the grace."""
    seed.check_run("main")
    return bare_flow


def key_of(text):
    """The stored total's file name for the wait <text> names."""
    return wait.blob_hash(text)


def still(block):
    return "orch: still running after %ss - run the same command again\n" % block


# The two forms of review ci a case runs in: waiting, and --no-wait.
FORMS = pytest.mark.parametrize("argv", [(), ("--no-wait",)], ids=["waiting", "no-wait"])


def pushed(git, head, age):
    """<head> pushed to origin's topic <age> seconds before NOW, by the
    remote-tracking ref's reflog."""
    git.seed("ref_exists", TRACKING, answer=True)
    git.seed("reflog_dates", TRACKING, answer=[(head, int(NOW) - age)])


# --- the verdicts ---------------------------------------------------------------


@pytest.mark.parametrize("answer, code, out", [
    ("green", 0, "green\n"),
    ("failing", 1, "failing\n%sbuild\n" % INDENT),
    ("cancel", 1, "failing\n%sbuild\n" % INDENT),
    ("namelessfail", 1, "failing\n%sa check with no name\n" % INDENT),
    ("none", 0, "none\n%snothing reported before the 0.3s grace ran out\n" % INDENT),
    ("boom", 1, "unreachable\n%sdial tcp: lookup api.github.com: no such host\n" % INDENT),
], ids=["green", "failing", "cancel", "a failed check with no name", "none", "unreachable"])
def test_each_verdict_prints_its_word_and_detail_lines_with_its_exit(flow, seed, capsys,
                                                                      answer, code, out):
    seed.checks(7, "all", answer)

    assert answered(capsys, ci(flow, seed, env=CLAUDE)) == (code, out, "")


# --- the git exclude ----------------------------------------------------------------


def test_a_wait_excludes_the_plugin_s_directories(by_pr, seed):
    seed.checks(7, "all", "green")

    assert ci(by_pr, seed, "7") == 0

    assert exclude_of(by_pr).read_text() == ".orchestrator/\n.scratch/\n"


def test_an_exclude_file_that_cannot_be_written_refuses_a_wait_at_exit_2_making_no_wait_folder(
        by_pr, seed, capsys):
    seed.checks(7, "all", "green")
    stderr = unwritable_exclude(by_pr)

    assert answered(capsys, ci(by_pr, seed, "7")) == (2, "", stderr)
    assert not wait_dir(by_pr).exists()


# --- the required-then-counted widening ------------------------------------------


def test_a_required_check_not_yet_registered_is_waited_for_inside_the_grace(flow, seed, capsys):
    seed.checks(7, "required", "none", "green")
    seed.checks(7, "all", "failing")

    assert answered(capsys, ci(flow, seed, env={"ORCH_CI_GRACE": "5"})) == (0, "green\n", "")


def test_required_checks_decide_it_where_branch_protection_names_them(flow, seed, capsys):
    seed.checks(7, "required", "green")
    seed.checks(7, "all", "failing")

    assert answered(capsys, ci(flow, seed)) == (0, "green\n", "")


def test_a_repo_requiring_nothing_widens_to_every_check_once_the_grace_is_out(flow, seed,
                                                                               capsys):
    seed.checks(7, "required", "none")
    seed.checks(7, "all", "green")

    assert answered(capsys, ci(flow, seed, env={"ORCH_CI_GRACE": "0.2"})) == (0, "green\n", "")


# --- the required scope asked no more once it answered none after the grace -----


def test_a_repo_requiring_nothing_reads_every_check_alone_on_each_later_poll(flow, seed,
                                                                             capsys):
    seed.checks(7, "required", "none")
    seed.checks(7, "all", "pending", "pending", "green")

    assert answered(capsys, ci(flow, seed, env={"ORCH_CI_GRACE": "0"})) == (0, "green\n", "")
    assert seed.checks_reads(7) == 4


def test_a_required_check_registering_after_none_does_not_narrow_the_same_call(flow, seed,
                                                                               capsys):
    seed.checks(7, "required", "none", "green")
    seed.checks(7, "all", "pending", "failing")

    assert answered(capsys, ci(flow, seed, env={"ORCH_CI_GRACE": "0"})) == (
        1, "failing\n%sbuild\n" % INDENT, "")


def test_a_required_scope_answering_pending_is_asked_again_and_every_check_never_read(
        flow, seed, capsys):
    seed.checks(7, "required", "pending", "green")
    seed.checks(7, "all", "failing")

    assert answered(capsys, ci(flow, seed, env={"ORCH_CI_GRACE": "0"})) == (0, "green\n", "")
    assert seed.checks_reads(7) == 2


def test_the_next_call_of_a_wait_asks_the_required_scope_afresh(flow, seed, capsys):
    seed.pr_head(7, HEAD)
    seed.checks(7, "required", "none", "green")
    seed.checks(7, "all", "pending")
    clock = FakeClock()

    codes = [ci(flow, seed, env=SPEND, clock=clock), ci(flow, seed, env=SPEND, clock=clock)]

    assert (codes, capsys.readouterr().out) == ([75, 0], "green\n")


def test_a_required_none_inside_the_grace_leaves_the_required_scope_asked_after_it(flow, seed,
                                                                                  capsys):
    seed.checks(7, "required", "none", "green")
    seed.checks(7, "all", "failing")
    knobs = {"ORCH_CI_GRACE": "1", "ORCH_CI_INTERVAL": "1", "ORCH_CI_TIMEOUT": "5"}

    assert answered(capsys, ci(flow, seed, env=knobs)) == (0, "green\n", "")
    assert seed.checks_reads(7) == 2


def test_a_failed_required_read_after_the_grace_is_unreachable(flow, seed, capsys):
    seed.checks(7, "required", "boom")
    seed.checks(7, "all", "green")

    assert answered(capsys, ci(flow, seed, env={"ORCH_CI_GRACE": "0"})) == (
        1, "unreachable\n%sdial tcp: lookup api.github.com: no such host\n" % INDENT, "")


def test_checks_still_pending_at_the_timeout_are_unreachable(flow, seed, capsys):
    seed.checks(7, "all", "pending")

    assert answered(capsys, ci(flow, seed, env=dict(CLAUDE, ORCH_CI_TIMEOUT="0.2"))) == (
        1, "unreachable\n%schecks were still pending after 0.2s\n" % INDENT, "")
    assert waits(flow) == []


def test_checks_nobody_could_read_are_unreachable_not_none(flow, seed, capsys):
    seed.fail("adapter_pr_checks", "gh pr checks answered with something jq could not read")

    assert answered(capsys, ci(flow, seed)) == (
        1, "unreachable\n%sgh pr checks answered with something jq could not read\n" % INDENT, "")


# --- the grace counts from the push (#475) --------------------------------------


@pytest.fixture
def pushed_flow(flow, seed):
    """flow, PR #7's head HEAD, pushed an hour ago: its git adapter."""
    seed.pr_head(7, HEAD)
    git = checkout(flow)
    pushed(git, HEAD, 3600)
    return git


@FORMS
def test_an_old_push_with_nothing_reported_is_none_without_waiting_the_grace(flow, seed, capsys,
                                                                            pushed_flow, argv):
    seed.checks(7, "required", "none", "green")
    seed.checks(7, "all", "none")
    clock = FakeClock()

    code = ci(flow, seed, *argv, env={"ORCH_CI_GRACE": "5"}, git=pushed_flow, clock=clock)

    assert answered(capsys, code) == (
        0, "none\n%snothing reported before the 5s grace ran out\n" % INDENT, "")
    assert clock.slept == []


def test_a_reflog_entry_for_another_sha_leaves_the_grace_counting_from_the_call(
        flow, seed, capsys, pushed_flow):
    seed.checks(7, "required", "none", "green")
    seed.pr_head(7, "1" * 40)

    code = ci(flow, seed, env={"ORCH_CI_GRACE": "5"}, git=pushed_flow)

    assert answered(capsys, code) == (0, "green\n", "")


def test_no_remote_tracking_ref_for_the_head_branch_leaves_the_grace_counting_from_the_call(
        flow, seed, capsys, pushed_flow):
    seed.checks(7, "required", "none", "green")
    seed.pr(7, "open", "elsewhere", "main")
    seed.pr_head(7, HEAD)

    code = ci(flow, seed, env={"ORCH_CI_GRACE": "5"}, git=pushed_flow)

    assert answered(capsys, code) == (0, "green\n", "")


def test_the_timeout_counts_from_the_call_even_when_the_push_is_old(flow, seed, capsys,
                                                                   pushed_flow):
    seed.checks(7, "required", "pending", "green")

    code = ci(flow, seed, env={"ORCH_CI_TIMEOUT": "5"}, git=pushed_flow)

    assert answered(capsys, code) == (0, "green\n", "")


def test_a_push_younger_than_the_grace_still_waits_it_before_widening(flow, seed, capsys):
    seed.pr_head(7, HEAD)
    git = checkout(flow)
    pushed(git, HEAD, 60)
    seed.checks(7, "required", "none", "green")
    seed.checks(7, "all", "failing")

    assert answered(capsys, ci(flow, seed, env={"ORCH_CI_GRACE": "600"}, git=git)) == (
        0, "green\n", "")


# --- the grace is skipped on no evidence of CI (#476) -----------------------------

NO_SIGNALS = ("none\n%sno CI signals found: no workflow files in the head, no required checks on"
              " main, no checks or statuses on earlier PR commits or the main tip\n" % INDENT)
GRACE_OUT = "none\n%snothing reported before the 0.3s grace ran out\n" % INDENT


def evidence_git(root, head=HEAD, workflows=()):
    """The checkout's git adapter holding commit <head>, pushed 60 seconds
    before NOW, whose tree lists <workflows> under .github/workflows/ - its
    listing unreadable where None."""
    git = FakeGit(GITHUB_ORIGIN, toplevel=str(root), commits={head: {}})
    pushed(git, head, 60)
    git.seed("tree_names", head, ".github/workflows/",
             answer=None if workflows is None else list(workflows))
    return git


@pytest.fixture
def evidence_flow(bare_flow, seed):
    """bare_flow, PR #7's head HEAD."""
    seed.pr_head(7, HEAD)
    return bare_flow


def no_ci(root, seed, capsys, git=None):
    """One review ci call on evidence_flow's PR #7, every CI signal
    absent but what the test seeds, under a 600s grace: (exit, stdout,
    stderr). The required probe answers none then green, so green means
    the grace was waited and none that it was skipped."""
    seed.checks(7, "required", "none", "green")
    seed.checks(7, "all", "none")
    git = evidence_git(root) if git is None else git
    return answered(capsys, ci(root, seed, env={"ORCH_CI_GRACE": "600"}, git=git))


def test_with_no_evidence_of_ci_anywhere_none_arrives_without_the_grace(bare_flow, seed, capsys):
    seed.pr_head(7, HEAD)
    seed.checks(7, "required", "none", "green")
    seed.checks(7, "all", "none")
    clock = FakeClock()

    code = ci(bare_flow, seed, env=dict(CLAUDE, ORCH_CI_GRACE="600"), git=evidence_git(bare_flow),
              clock=clock)

    assert answered(capsys, code) == (0, NO_SIGNALS, "")
    assert clock.slept == []


def test_evidence_of_ci_keeps_the_grace_and_none_still_comes_after_it(flow, seed, capsys):
    seed.pr_head(7, HEAD)
    seed.checks(7, "all", "none")
    git = FakeGit(GITHUB_ORIGIN, toplevel=str(flow), commits={HEAD: {}})
    git.seed("tree_names", HEAD, ".github/workflows/", answer=[])

    assert answered(capsys, ci(flow, seed, git=git)) == (0, GRACE_OUT, "")
    assert seed.evidence_reads(7) == 1


@pytest.mark.parametrize("answer, out", [("failing", "failing\n%sbuild\n" % INDENT),
                                         ("green", "green\n")], ids=["failing", "green"])
def test_with_no_evidence_of_ci_a_check_reported_on_the_head_still_decides_it(
        bare_flow, seed, capsys, answer, out):
    seed.pr_head(7, HEAD)
    seed.checks(7, "required", "none", "green")
    seed.checks(7, "all", answer)

    code = ci(bare_flow, seed, env={"ORCH_CI_GRACE": "600"}, git=evidence_git(bare_flow))

    assert answered(capsys, code) == (0 if answer == "green" else 1, out, "")


# Each signal present, absent and unreadable. Present or unreadable keeps the
# grace (green); absent skips it (none). An earlier PR commit's absent case is
# test_several_earlier_commits_and_no_evidence_give_none_from_one_evidence_read.
@pytest.mark.parametrize("workflows, kept", [
    ([".github/workflows/ci.yml"], True),
    ([".github/workflows/notes.txt"], False),
    (None, True),
], ids=["yml", "not-a-workflow", "unreadable"])
def test_a_workflow_file_in_the_head_s_tree_keeps_the_grace(evidence_flow, seed, capsys,
                                                            workflows,
                                                            kept):
    git = evidence_git(evidence_flow, workflows=workflows)

    assert no_ci(evidence_flow, seed, capsys, git=git) == (
        0, "green\n" if kept else NO_SIGNALS, "")


def test_a_head_this_clone_does_not_hold_keeps_the_grace(evidence_flow, seed, capsys):
    git = FakeGit(GITHUB_ORIGIN, toplevel=str(evidence_flow))
    pushed(git, HEAD, 60)

    assert no_ci(evidence_flow, seed, capsys, git=git) == (0, "green\n", "")


@pytest.mark.parametrize("signal, kept", [
    (lambda seed: seed.required_checks("main", "build"), True),
    (lambda seed: seed.rules("main", "required_status_checks"), True),
    (lambda seed: seed.rules("main", "deletion"), False),
    (lambda seed: seed.fail("adapter_branch_rules"), True),
], ids=["classic", "ruleset", "ruleset-without-checks", "rules-unreadable"])
def test_required_checks_on_the_base_keep_the_grace(evidence_flow, seed, capsys, signal, kept):
    signal(seed)

    assert no_ci(evidence_flow, seed, capsys) == (0, "green\n" if kept else NO_SIGNALS, "")


@pytest.mark.parametrize("signal", [
    lambda seed: seed.check_run(EARLIER),
    lambda seed: seed.status(EARLIER),
    lambda seed: seed.fail("adapter_pr_commits_checked", "gh: Server Error (HTTP 502)"),
    lambda seed: seed.evidence_raw(7, "no", EARLIER + "\tmaybe", HEAD + "\tno"),
], ids=["check-run", "status", "unreadable", "not-yes-or-no"])
def test_a_check_on_an_earlier_pr_commit_keeps_the_grace(evidence_flow, seed, capsys, signal):
    seed.pr_head(7, HEAD, EARLIER, "5" * 40, HEAD)
    signal(seed)

    assert no_ci(evidence_flow, seed, capsys) == (0, "green\n", "")


def test_several_earlier_commits_and_no_evidence_give_none_from_one_evidence_read(
        evidence_flow, seed, capsys):
    seed.pr_head(7, HEAD, EARLIER, "5" * 40, "6" * 40, HEAD)

    assert no_ci(evidence_flow, seed, capsys) == (0, NO_SIGNALS, "")
    assert seed.evidence_reads(7) == 1


@pytest.mark.parametrize("signal, kept", [
    (lambda seed: seed.check_run("main"), True),
    (lambda seed: seed.status("main"), True),
    (lambda seed: seed.no_base_ref(7), True),
    (lambda seed: (seed.check_run(HEAD), seed.status(HEAD)), False),
], ids=["check-run", "status", "unreadable", "head-only"])
def test_a_check_on_the_base_tip_keeps_the_grace(evidence_flow, seed, capsys, signal, kept):
    signal(seed)

    assert no_ci(evidence_flow, seed, capsys) == (0, "green\n" if kept else NO_SIGNALS, "")


@pytest.mark.parametrize("lines, kept", [
    ((HEAD + "\tno", NEWER + "\tyes"), True),
    ((HEAD + "\tyes", NEWER + "\tno"), False),
], ids=["newer-checked", "refs-head-checked"])
def test_a_commit_newer_than_the_refs_head_is_judged_as_an_earlier_one(evidence_flow, seed,
                                                                      capsys,
                                                                      lines, kept):
    seed.evidence_raw(7, "no", *lines)

    assert no_ci(evidence_flow, seed, capsys) == (0, "green\n" if kept else NO_SIGNALS, "")


def test_a_pr_that_will_not_say_what_its_head_is_keeps_the_grace(evidence_flow, seed, capsys):
    seed.fail("adapter_pr_state_refs")

    assert no_ci(evidence_flow, seed, capsys) == (0, "green\n", "")


@FORMS
def test_with_the_grace_spent_a_green_verdict_reads_no_evidence_of_ci(evidence_flow, seed,
                                                                      capsys, argv):
    seed.checks(7, "all", "green")

    code = ci(evidence_flow, seed, *argv, env={"ORCH_CI_GRACE": "0"},
              git=evidence_git(evidence_flow))

    assert answered(capsys, code) == (0, "green\n", "")
    assert seed.evidence_reads(7) == 0


@FORMS
def test_with_the_grace_spent_none_still_says_no_ci_signals_from_one_evidence_read(
        evidence_flow, seed, capsys, argv):
    seed.checks(7, "all", "none")

    code = ci(evidence_flow, seed, *argv, env={"ORCH_CI_GRACE": "0"},
              git=evidence_git(evidence_flow))

    assert answered(capsys, code) == (0, NO_SIGNALS, "")
    assert seed.evidence_reads(7) == 1


# --- the stored total across calls ----------------------------------------------


def test_a_wait_not_over_within_its_block_exits_75_storing_its_total(flow, seed, capsys):
    seed.checks(7, "all", "pending")
    seed.pr_head(7, HEAD)

    code = ci(flow, seed, env=dict(CLAUDE, **SPEND))

    assert answered(capsys, code) == (75, "", still("0.5"))
    total = wait_dir(flow) / key_of("review ci 7 " + HEAD)
    assert waits(flow) == [total.name]
    assert total.read_text() == "%d\n0.500\n" % NOW


def test_a_relative_root_s_wait_reads_its_pr_and_stores_its_total_at_the_directory(
        flow, seed, capsys, elsewhere):
    seed.checks(7, "all", "pending")
    seed.pr_head(7, HEAD)

    code = ci(flow, seed, env=dict(CLAUDE, **SPEND), relative=True)

    assert answered(capsys, code) == (75, "", still("0.5"))
    assert waits(flow) == [key_of("review ci 7 " + HEAD)]


def test_the_calls_go_on_to_the_total_s_timeout_and_forget_it(flow, seed, capsys):
    seed.checks(7, "all", "pending")
    seed.pr_head(7, HEAD)
    clock = FakeClock()
    codes = []
    while not codes or codes[-1] == 75 and len(codes) < 30:
        codes.append(ci(flow, seed, env=SPEND, clock=clock))
        out, err = capsys.readouterr()

    assert (codes[-1], out, err) == (
        1, "unreachable\n%schecks were still pending after 2s\n" % INDENT, "")
    assert codes[:-1] == [75] * 4
    assert waits(flow) == []


def test_a_delivered_wait_is_forgotten_so_the_next_starts_its_own_total(flow, seed, capsys):
    seed.pr_head(7, HEAD)
    clock = FakeClock()
    seed.checks(7, "all", "pending")
    ci(flow, seed, env=SPEND, clock=clock)
    seed.checks(7, "all", "green")
    assert ci(flow, seed, env=SPEND, clock=clock) == 0
    seed.checks(7, "all", "pending")
    capsys.readouterr()

    code = ci(flow, seed, env=dict(SPEND, ORCH_CI_TIMEOUT="0.9"), clock=clock)

    assert answered(capsys, code) == (75, "", still("0.5"))


def test_a_new_head_commit_starts_its_own_total_and_the_old_one_keeps_its_own(flow, seed,
                                                                            capsys):
    seed.checks(7, "all", "pending")
    clock = FakeClock()
    seed.pr_head(7, "d" * 40)
    for _ in range(3):
        ci(flow, seed, env=dict(SPEND, ORCH_CI_TIMEOUT="100"), clock=clock)
    seed.pr_head(7, "e" * 40)
    probe = dict(SPEND, ORCH_CI_TIMEOUT="1")

    assert ci(flow, seed, env=probe, clock=clock) == 75
    seed.pr_head(7, "d" * 40)
    assert ci(flow, seed, env=probe, clock=clock) == 1


def test_a_head_that_cannot_be_read_keys_the_total_by_the_pr_alone(flow, seed, capsys):
    seed.checks(7, "all", "pending")
    seed.fail("adapter_pr_state_refs")
    clock = FakeClock()

    codes = [ci(flow, seed, env=SPEND, clock=clock) for _ in range(5)]

    assert codes == [75, 75, 75, 75, 1]
    assert capsys.readouterr().out.endswith("checks were still pending after 2s\n")


# --- the provisional guard and rate limits in the wait ----------------------------

SECONDARY = "You have exceeded a secondary rate limit."
LIMIT_LINE = GITHUB_LIMIT_LINE % "2027-01-15T08:15:00Z"


@pytest.mark.parametrize("argv", [(), ("7",)], ids=["flow-pr", "pr-by-number"])
def test_a_limit_met_reading_the_refs_ends_the_call_as_still_running_storing_no_total(
        flow, seed, capsys, main, argv):
    seed.ratelimit(SECONDARY)
    clock = FakeClock()
    git = checkout(flow)
    git.seed("main_checkout", answer=str(main))

    code = ci(flow, seed, *argv, env=dict(CLAUDE, ORCH_GH_LIMIT_WAIT="30", ORCH_CI_GRACE="0",
                                          ORCH_CI_TIMEOUT="100", ORCH_WAIT_BLOCK="5"),
              clock=clock, git=git)

    assert answered(capsys, code) == (75, "", still("5"))
    assert (clock.slept, waits(flow)) == ([5.0], [])
    assert not pause_of(main).exists()


def test_a_limit_the_block_cannot_hold_leaves_the_total_stored_and_exits_75_quietly(
        flow, seed, capsys):
    seed.fail("adapter_pr_checks", SECONDARY)
    clock = FakeClock()

    code = ci(flow, seed, env={"ORCH_GH_LIMIT_WAIT": "30", "ORCH_CI_GRACE": "0",
                               "ORCH_WAIT_BLOCK": "5"}, clock=clock)

    assert answered(capsys, code) == (75, "", still("5"))
    zeros = "0" * 40
    assert clock.slept == [5.0]
    assert waits(flow) == [key_of("review ci 7 " + zeros)]


def test_a_secondary_limit_the_block_can_hold_is_slept_and_retried(flow, seed, capsys):
    seed.fail_times("adapter_pr_checks", 1, SECONDARY + "\n")
    seed.checks(7, "all", "green")
    clock = FakeClock()

    code = ci(flow, seed, env={"ORCH_GH_LIMIT_WAIT": "30", "ORCH_CI_GRACE": "0"}, clock=clock)

    assert answered(capsys, code) == (0, "green\n", "")
    assert clock.slept == [30.0]


def test_a_primary_limit_prints_the_one_limit_line_as_unreachable(flow, seed, capsys):
    seed.ratelimit()

    code = ci(flow, seed, "7", env={"ORCH_CI_GRACE": "0"})

    assert answered(capsys, code) == (
        1, "unreachable\n      could not read PR #7: %s\n" % LIMIT_LINE, "")


def test_a_limit_met_reading_the_evidence_for_none_exits_75_storing_its_total(
        evidence_flow, seed, capsys):
    seed.checks(7, "all", "none")
    seed.fail("adapter_branch_rules", SECONDARY)
    clock = FakeClock()

    code = ci(evidence_flow, seed, env={"ORCH_GH_LIMIT_WAIT": "30", "ORCH_CI_GRACE": "0",
                                        "ORCH_WAIT_BLOCK": "5"},
              clock=clock, git=evidence_git(evidence_flow))

    assert answered(capsys, code) == (75, "", still("5"))
    assert waits(evidence_flow) == [key_of("review ci 7 " + HEAD)]


# --- refusals ---------------------------------------------------------------------


@pytest.mark.parametrize("knobs, message", [
    ({"ORCH_CI_GRACE": "oops"}, "ORCH_CI_GRACE is not a number: oops"),
    ({"ORCH_CI_INTERVAL": "0"}, "ORCH_CI_INTERVAL must be greater than zero: 0"),
], ids=["grace", "interval"])
def test_a_knob_the_wait_cannot_read_is_refused_at_exit_2(flow, seed, capsys, knobs, message):
    seed.checks(7, "all", "green")

    assert answered(capsys, ci(flow, seed, env=knobs)) == (2, "", "orch: %s\n" % message)
    assert waits(flow) == []
    assert not exclude_of(flow).exists()


def test_a_grace_that_is_no_number_is_refused_under_no_wait(flow, seed, capsys):
    assert answered(capsys, ci(flow, seed, "--no-wait", "7", env={"ORCH_CI_GRACE": "oops"})) == (
        2, "", "orch: ORCH_CI_GRACE is not a number: oops\n")


def test_knobs_only_the_wait_reads_do_not_refuse_a_no_wait_call(flow, seed, capsys):
    seed.checks(7, "all", "green")

    code = ci(flow, seed, "--no-wait", env={"ORCH_CI_GRACE": "0", "ORCH_CI_TIMEOUT": "oops",
                                            "ORCH_CI_INTERVAL": "0", "ORCH_WAIT_BLOCK": "0"})

    assert answered(capsys, code) == (0, "green\n", "")


def test_a_pr_argument_that_is_no_number_is_refused_at_exit_2(root, seed, capsys):
    assert answered(capsys, ci(root, seed, "7x")) == (2, "", "orch: not a PR number: 7x\n")


def test_a_flow_state_with_no_pr_is_refused_at_exit_2(root, seed, capsys):
    hold_flow(root, slug="x", phase="review", issue=3)

    assert answered(capsys, ci(root, seed)) == (
        2, "", "orch: no PR recorded in state - the implement phase opens it\n")


def test_a_recorded_pr_that_is_no_number_goes_to_gh_as_it_is_and_ends_unreachable(root, seed,
                                                                                capsys):
    hold_flow(root, slug="x", phase="review", issue=3, pr="seven")
    seed.fail("adapter_pr_checks", 'no pull requests found for branch "seven"')

    assert answered(capsys, ci(root, seed)) == (
        1, 'unreachable\n%sno pull requests found for branch "seven"\n' % INDENT, "")


def test_no_repo_to_pin_is_refused_at_exit_2(flow, seed, capsys):
    git = FakeGit(toplevel=str(flow))

    assert answered(capsys, ci(flow, seed, git=git)) == (2, "", "orch: %s\n" % REPO_REMEDY)


def test_ci_from_another_directory_reads_the_pr_head_in_the_handed_checkout(
        bare_flow, seed, capsys, tmp_path, monkeypatch):
    # The process's repository holds no commit, so the head would read as
    # one this clone never fetched there, keeping the grace (green).
    git_repo(bare_flow, GITHUB_ORIGIN["origin"])
    seed.pr_head(7, committed(bare_flow, {"a.txt": "a\n"}, "first"))
    seed.checks(7, "required", "none", "green")
    seed.checks(7, "all", "none")
    move_elsewhere(tmp_path, monkeypatch)
    clock = FakeClock()
    env = dict(CLAUDE, ORCH_GH_FAKE_STORE=str(seed.store), **dict(KNOBS, ORCH_CI_GRACE="600"))

    code = review.run(["ci"], run_context(Git(), env, str(bare_flow)), clock=clock,
                      sleep=clock.sleep)

    assert answered(capsys, code) == (0, NO_SIGNALS, "")


# --- review ci <pr> ------------------------------------------------------------------


@pytest.fixture
def by_pr(root, seed):
    """No flow state; PR #7 open from topic onto main with head HEAD, the
    base tip's check run as evidence of CI."""
    seed.check_run("main")
    seed.pr(7, "open", "topic", "main")
    seed.pr_head(7, HEAD)
    return root


BY_PR = {"ORCH_CI_GRACE": "0", "ORCH_CI_TIMEOUT": "1.5", "ORCH_WAIT_BLOCK": "0.4"}


def test_a_pr_number_reads_its_pr_with_no_flow_state(by_pr, seed, capsys):
    seed.checks(7, "all", "green")

    assert answered(capsys, ci(by_pr, seed, "7", env=dict(CLAUDE, **BY_PR))) == (0, "green\n", "")


def test_a_waiting_call_by_pr_number_stores_its_total_under_the_flow_form_s_key(by_pr, seed,
                                                                               capsys):
    seed.checks(7, "all", "pending")

    code = ci(by_pr, seed, "7", env=dict(BY_PR, ORCH_CI_INTERVAL="1"))

    assert answered(capsys, code) == (75, "", still("0.4"))
    assert waits(by_pr) == [key_of("review ci 7 " + HEAD)]
    before = snapshot(wait_dir(by_pr))
    ci(by_pr, seed, "7", "--no-wait", env=BY_PR)
    assert snapshot(wait_dir(by_pr)) == before


@pytest.mark.parametrize("argv", [("99", "--no-wait"), ("99",)], ids=["no-wait", "waiting"])
def test_a_pr_given_by_number_that_cannot_be_read_is_unreachable(by_pr, seed, capsys, argv):
    code = ci(by_pr, seed, *argv, env=dict(CLAUDE, **BY_PR))

    assert answered(capsys, code) == (
        1, "unreachable\n%scould not read PR #99: GraphQL: Could not resolve to a PullRequest"
           " with the number of 99. (repository.pullRequest)\n" % INDENT, "")
    assert waits(by_pr) == []


# --- review ci --no-wait ------------------------------------------------------------


NO_WAIT = {"ORCH_CI_GRACE": "0", "ORCH_CI_TIMEOUT": "100"}


@pytest.mark.parametrize("answer, code, out", [
    ("green", 0, "green\n"),
    ("failing", 1, "failing\n%sbuild\n" % INDENT),
    ("none", 0, "none\n%snothing reported before the 0s grace ran out\n" % INDENT),
    ("pending", 0, "pending\n"),
], ids=["green", "failing", "none", "pending"])
def test_no_wait_makes_one_pass_writing_nothing(flow, seed, capsys, answer, code, out):
    seed.checks(7, "all", answer)
    before = snapshot(flow / ".orchestrator")
    clock = FakeClock()

    assert answered(capsys, ci(flow, seed, "--no-wait", env=dict(CLAUDE, **NO_WAIT),
                               clock=clock)) == (code, out, "")
    assert (snapshot(flow / ".orchestrator"), clock.slept) == (before, [])
    assert not wait_dir(flow).exists()
    assert not exclude_of(flow).exists()


def test_no_wait_prints_pending_inside_the_grace_without_waiting_it(flow, seed, capsys):
    seed.checks(7, "required", "none", "green")
    seed.checks(7, "all", "failing")
    clock = FakeClock()

    code = ci(flow, seed, "--no-wait", env={"ORCH_CI_GRACE": "600"}, clock=clock)

    assert (answered(capsys, code), clock.slept) == ((0, "pending\n", ""), [])


def test_no_wait_reads_no_total_an_earlier_waiting_call_spent(flow, seed, capsys):
    seed.pr_head(7, "b" * 40)
    seed.checks(7, "all", "pending")
    clock = FakeClock()
    ci(flow, seed, env={"ORCH_CI_GRACE": "0", "ORCH_CI_TIMEOUT": "100", "ORCH_WAIT_BLOCK": "0.3"},
       clock=clock)
    capsys.readouterr()
    before = snapshot(wait_dir(flow))

    code = ci(flow, seed, "--no-wait", env={"ORCH_CI_GRACE": "0", "ORCH_CI_TIMEOUT": "0.1"},
              clock=clock)

    assert answered(capsys, code) == (0, "pending\n", "")
    assert snapshot(wait_dir(flow)) == before


def test_no_wait_gives_a_secondary_limit_up_at_once_writing_nothing(flow, seed, capsys,
                                                                    tmp_path):
    seed.checks(7, "all", "pending")
    seed.ratelimit(SECONDARY)
    before = snapshot(flow / ".orchestrator")
    clock = FakeClock()
    git = checkout(flow)
    git.seed("main_checkout", answer=str(flow))

    code = ci(flow, seed, "--no-wait", env={"ORCH_GH_LIMIT_WAIT": "30"}, clock=clock, git=git)

    assert answered(capsys, code) == (1, "unreachable\n%s%s\n" % (INDENT, LIMIT_LINE), "")
    assert (clock.slept, snapshot(flow / ".orchestrator")) == ([], before)
    assert not (flow / ".orchestrator" / "autopilot").exists()


# --- the classification interface ------------------------------------------------


def test_a_verdict_renders_its_word_then_each_detail_indented():
    verdict = Verdict("failing", ("build", "test"))

    assert verdict.lines() == ["failing", INDENT + "build", INDENT + "test"]


@pytest.mark.parametrize("word, printed", [
    ("failing", [" build", "a check with no name", "a check with no name"]),
    ("running", [" build", "a check with no name", "a check with no name"]),
    ("unreachable", [" build", "", "  "]),
    ("none", [" build", "", "  "]),
])
def test_a_blank_detail_is_said_in_words_only_where_details_name_checks(word, printed):
    verdict = Verdict(word, (" build", "", "  "))

    assert verdict.lines() == [word] + [INDENT + detail for detail in printed]


@pytest.mark.parametrize("checks, stderr, verdict", [
    ([Check("pass", "build", "")], "", Verdict("green")),
    ([], "", Verdict("none")),
    ([Check("pending", "build", ""), Check("pass", "lint", "")], "", Verdict("pending")),
    ([Check("fail", "build", ""), Check("pass", "lint", ""), Check("cancel", "test", "")], "",
     Verdict("failing", ("build", "test"))),
    ([Check("fail", "", ""), Check("pass", "lint", "")], "", Verdict("failing", ("",))),
    ([Check("cancel", "", ""), Check("pass", "lint", "")], "", Verdict("failing", ("",))),
    ([Check("fail", "", ""), Check("fail", "build", "")], "", Verdict("failing", ("", "build"))),
    ([Check("pending", "", ""), Check("pass", "lint", "")], "", Verdict("pending")),
    (None, "error connecting to api.github.com\n",
     Verdict("unreachable", ("error connecting to api.github.com",))),
], ids=["green", "none", "pending", "failing", "a failed check with no name",
        "a cancelled check with no name", "a failed check with no name before a named one",
        "a pending check with no name", "unreachable"])
def test_a_read_classifies_as_its_verdict_with_details_unindented(checks, stderr, verdict):
    assert ci_classify(checks, stderr) == verdict


def test_a_widened_none_carries_its_added_detail_unindented(root, seed):
    seed.checks(7, "all", "none")
    call = CiCall(fake(seed), checkout(root), "7", True, {"ORCH_CI_GRACE": "0"})

    assert call.probe(0) == (Verdict("none", ("nothing reported before the 0s grace ran out",)),
                             False)


@pytest.mark.parametrize("answer, names", [
    ("spaced", "build, a check with no name"),
    ("namelessfail", "a check with no name"),
], ids=["a name of only whitespace beside a named one", "no name"])
def test_the_ready_gate_names_failed_checks_stripped_and_blank_ones_in_words(
        seed, capsys, answer, names):
    seed.checks(7, "required", answer)

    with pytest.raises(SystemExit) as died:
        ci_ready_gate(fake(seed), 7)

    assert (died.value.code, capsys.readouterr().err) == (
        1, "orch: PR #7 has failed checks: %s\n" % names)
