"""`orch.sh autopilot tick` testing and merging approved PRs together: which PRs
it puts in a merge batch and which PR goes before one, the batch PR it opens,
follows and merges, whose batch PR counts, what gives a batch up and how a later
tick finishes that, the batch branches left over, and the claims its merge takes - run
in-process through autopilot.run on the merge queue's tick fixture, against the
gh fake on a tmp_path store and a git fake that keeps the batch branches origin
holds and what each batch commit merged. The batch branch on a real origin is
test_autopilot_merge_sync.py's. Each case asserts the PRs' states, bodies and comments, the
branches, labels and claims left, and the tick's messages."""
from __future__ import annotations

import hashlib
from typing import Callable, NamedTuple

import pytest

from conftest import before_first_call, iso
from orch.autopilot_session import autopilot_dir
from orch.common import rm_rf_or_raise
from orch.gh import GhFailed
from orch.git import GitFailure, RefCommit
from orch.git_fake import FakeGit
from orch.merge_approval import flow_issue_of, returned_text
from test_autopilot_breakage_exemption import repairs
from test_autopilot_merge import LABEL
from test_autopilot_merge_queue import (FAILED, LOOK, MERGE_COMMIT, NOON, NOT_FETCHED, OLDER,
                                        OLDEST, QUEUE_PART, RELEASE, TIP, Claimless, Queue,
                                        SilentGh, assert_sync_was_due, between, fixture_at_tip,
                                        merged_with_none_next, released)
from test_autopilot_status_file import OperationsGh, assert_running_as_on_origin, status
from test_autopilot_tick import NOW, TickCountingGh, head_of

BATCH_BRANCH = "refs/heads/orch-batch/main"
# How old the commit of a batch branch with no open PR has to be, in seconds.
BRANCH_AGE = 600
LEFT_ALONE = ("orch: the merge queue of main waits: origin has the branch orch-batch/main with no"
              " batch PR open for it, and its commit is not yet ten minutes old\n")


class BatchGit(FakeGit):
    """The git fake with the refs origin holds, <origin>, those the last fetch
    saw there, <fetched>, the epoch each batch commit was <made>, NOW for any
    other, the heads each merged, <merged>, the pairs of heads that <conflict>,
    and the workflow files each head changes, <workflows>. Its time is <clock>'s."""

    def set_up(self, clock):
        self.origin, self.merged, self.conflict, self.workflows = {}, {}, set(), {}
        self.fetched, self.made, self.clock = {}, {}, clock
        return self

    def fetch_prune(self, remote, refspec):
        self.fetched = dict(self.origin)
        return None

    def refs_commits(self, prefix):
        return [RefCommit(ref.replace("refs/heads", "refs/remotes/origin"), commit,
                          self.made.get(commit, NOW))
                for ref, commit in self.fetched.items()]

    def has_commit(self, sha):
        return True

    def is_ancestor(self, commit, of):
        assert of is not None, "git was asked of a tip that could not be read"
        return commit in self.merged.get(of, []) or super().is_ancestor(commit, of)

    def merge_base(self, one, other):
        return "f" * 40

    def name_status(self, old, new, path):
        assert path == ".github/workflows"
        return [("M", name) for name in self.workflows.get(new, [])]

    def merge_tree(self, onto, head):
        held = [TIP, *self.merged.get(onto, [])]
        return None if any({one, head} in self.conflict for one in held) else "tree"

    def merge_commit(self, tree, onto, head, subject):
        commit = hashlib.sha1((onto + head).encode()).hexdigest()
        self.merged[commit] = self.merged.get(onto, []) + [head]
        self.made[commit] = self.clock()
        return commit

    def push_new_ref(self, remote, commit, ref):
        if ref in self.origin:
            return GitFailure(1, " ! [rejected] %s -> %s (stale info)\n" % (commit, ref))
        self.origin[ref] = commit
        return None

    def remote_delete_seen(self, remote, ref, commit):
        if self.origin.get(ref) != commit:
            return GitFailure(1, " ! [rejected] (delete) -> %s (stale info)\n" % ref)
        del self.origin[ref]
        return None

    def origin_has_branch(self, name):
        return "refs/heads/" + name in self.origin


class Batches(Queue):
    """The merge queue's fixture with the default batch size and a GitHub that
    knows the batch branches: a PR opened from one has its commit as head, and
    once one is merged, so is each PR whose head it holds."""

    # What the checks of a new batch PR answer.
    batch_checks = "pending"

    def __init__(self, tmp_path, seed, proc, claude_bin):
        super().__init__(tmp_path, seed, proc, claude_bin)
        self.git.__class__ = BatchGit
        self.git.set_up(lambda: self.clock())
        self.git.config_unset("local", "orchestrator.autopilot.merge-batch")
        self.git.seed("is_branch_name", "main", answer=True)

    def three(self):
        """PRs #12, #13 and #14 of issues #7, #8 and #9 approved, green, behind
        main and merging cleanly."""
        for issue, pr in ((7, 12), (8, 13), (9, 14)):
            self.behind(issue, pr)
            self.seed.pr_title(pr, "Widget %d" % pr)

    def tick(self, *argv, gh_class=TickCountingGh):
        t = self

        class BatchGh(gh_class):
            def pr_create(self, base, head, title, body, *how):
                number = super().pr_create(base, head, title, body, *how)
                t.opened(number, base, t.git.origin["refs/heads/" + head])
                return number

            def pr_merge(self, n, sha):
                answer = super().pr_merge(n, sha)
                if t.seed.pr_state_of(n) == "MERGED":
                    t.landed(sha)
                return answer

        return super().tick(*argv, gh_class=BatchGh)

    def opened(self, number, base, commit):
        """GitHub's view of the new batch PR #<number> into <base>, at
        <commit>, once it has compared and tested it."""
        self.seed.pr_head(number, commit)
        self.seed.pr_mergeable(number, "MERGEABLE")
        self.seed.checks(number, "all", self.batch_checks)
        tip = self.git.first_parent_commits("refs/remotes/origin/" + base, 1)[0]
        self.seed.compared(tip, commit, "ahead")

    def landed(self, commit):
        """The PRs whose head <commit> holds are merged, as GitHub marks
        them."""
        for number in self.seed.pr_numbers():
            if self.head(number) in self.git.merged.get(commit, []):
                self.seed.pr(number, "merged", self.seed.pr_head_of(number),
                             self.seed.pr_base_of(number))

    def head(self, pr):
        """PR #<pr>'s head SHA."""
        return self.gh.pr_url_head(pr)[1]

    def batches(self):
        """The batch PRs, by number, oldest first."""
        return [n for n in sorted(self.seed.pr_numbers())
                if (self.seed.pr_head_of(n) or "").startswith("orch-batch/")]

    def held(self, batch):
        """The PRs whose head the head of the batch PR #<batch> holds, in the
        order they were merged."""
        by_head = {head_of(pr): pr for pr in range(11, 30)}
        return [by_head[head] for head in self.git.merged[self.head(batch)]]

    def green(self, batch):
        self.seed.checks(batch, "all", "green")


t = fixture_at_tip(Batches)


def newer_comments(t, pr):
    """PR #<pr> has too many newer comments for the listing to tell of its approval, so
    the PR is read alone."""
    for _ in range(20):
        t.seed.pr_comment(pr, "ann", iso(NOW), "Nice.")


def under_test(t):
    """PRs #12, #13 and #14 in a batch PR whose checks are pending: its
    number."""
    t.three()
    assert t.tick() == 0
    [batch] = t.batches()
    return batch


# --- the batch PR -----------------------------------------------------------------


def test_three_clean_prs_are_merged_by_one_batch_pr_at_the_tested_commit(t, capsys):
    batch = under_test(t)
    commit = t.git.origin[BATCH_BRANCH]
    assert t.held(batch) == [12, 13, 14]
    assert t.merged(12, 13, 14, batch) == [False] * 4
    assert capsys.readouterr() == (
        "PR #%d: opened to test and merge 3 approved PRs into main together: #12, #13, #14\n"
        % batch, "")

    t.green(batch)
    assert t.tick() == 0
    assert t.batches() == [batch]
    assert t.merged(12, 13, 14, batch) == [True] * 4
    assert t.git.origin == {}
    assert (t.seed.pr_labels_of(batch), t.seed.pr_comments_of(batch)) == ([], [])
    assert [t.seed.claim_held(issue) for issue in (7, 8, 9)] == [False] * 3
    assert capsys.readouterr() == (
        "PR #%d: merged into main at %s\n" % (batch, commit), "")


def body_of(t, base, keyword):
    """The body of the batch PR of PRs #12 and #13 into <base>, whose issues it
    names with <keyword>."""
    [batch] = t.batches()
    commit = t.head(batch)
    return batch, (
        '<!-- orch:merge-batch {"clone": "this-host", "commit": "%s", "prs": [[7, 12, "%s"],'
        ' [8, 13, "%s"]]} -->\n'
        "The watcher made this merge batch: 2 approved PRs into `%s`, tested together at %s. It"
        " merges this PR once its checks are green. Nobody needs to approve it or to act on"
        " it.\n\n"
        "- #12 at %s: `Widget 12`\n"
        "- #13 at %s: ``Fixes #\u200b1 @ann ` -->``\n\n"
        "%s #7\n%s #8\n"
        % (commit, head_of(12), head_of(13), base, commit, head_of(12), head_of(13), keyword,
           keyword))


def two_titled(t):
    """The titles of PRs #12 and #13, the second one's no more than text."""
    t.seed.pr_title(12, "Widget 12")
    t.seed.pr_title(13, "Fixes #1 @ann ` -->")


def test_the_body_closes_each_issue_and_names_each_pr_into_the_default_branch(t):
    t.behind(7, 12)
    t.behind(8, 13)
    two_titled(t)

    assert t.tick() == 0
    batch, body = body_of(t, "main", "Closes")
    assert t.seed.pr_body_of(batch) == body
    assert t.seed.pr_title_of(batch) == "Merge 2 approved PRs into main together"


def test_the_body_only_refers_to_each_issue_into_another_base(t):
    t.base(OLDER, name="uat")
    t.approved(7, 12, base="uat", tip=OLDER)
    t.approved(8, 13, base="uat", tip=OLDER)
    two_titled(t)

    assert t.tick() == 0
    batch, body = body_of(t, "uat", "Refs")
    assert t.seed.pr_body_of(batch) == body
    assert t.seed.pr_base_of(batch) == "uat"
    assert list(t.git.origin) == ["refs/heads/orch-batch/uat"]


# --- what goes into a batch, and what goes first ----------------------------------


def test_the_batch_size_is_kept_and_the_next_pr_goes_on_after_the_merge(t):
    t.set("merge-batch", "2")
    batch = under_test(t)
    assert t.held(batch) == [12, 13]

    t.green(batch)
    assert t.tick() == 0
    assert t.merged(12, 13, 14) == [True, True, False]


def test_at_a_batch_size_of_1_the_first_pr_has_its_turn_alone(t):
    t.set("merge-batch", "1")
    t.three()

    assert t.tick() == 0
    assert (t.batches(), t.git.origin) == ([], {})
    assert_sync_was_due(t)


def test_one_pr_alone_has_its_turn_without_a_batch(t):
    t.behind(7, 12)

    assert t.tick() == 0
    assert t.batches() == []
    assert_sync_was_due(t)


def turn_begun(t):
    """PR #14 of issue #9 up to date with main and waited for since a tick at NOW,
    then the PRs #12 and #13 of older issues approved."""
    t.approved(9, 14)
    t.seed.checks(14, "all", "pending")
    assert t.tick() == 0
    t.behind(7, 12)
    t.behind(8, 13)


def test_a_pr_whose_turn_has_begun_is_finished_before_any_batch(t):
    turn_begun(t)

    assert t.tick() == 0
    assert (t.batches(), t.merged(12, 13, 14)) == ([], [False] * 3)

    t.seed.checks(14, "all", "green")
    assert t.tick() == 0
    assert (t.batches(), t.merged(12, 13, 14)) == ([], [False, False, True])

    t.after(30)
    assert t.tick() == 0
    [batch] = t.batches()
    assert t.held(batch) == [12, 13]


def test_an_up_to_date_pr_whose_turn_has_not_begun_joins_a_batch(t):
    t.behind(7, 12)
    t.behind(8, 13)
    t.approved(9, 14)

    assert t.tick() == 0
    [batch] = t.batches()
    assert (t.held(batch), t.merged(14)) == ([12, 13, 14], [False])


def test_a_lost_wait_file_only_lets_the_pr_join_a_batch(t):
    turn_begun(t)
    t.seed.checks(14, "all", "green")
    rm_rf_or_raise(t.path("merge-wait"))

    assert t.tick() == 0
    [batch] = t.batches()
    assert (t.held(batch), t.merged(14)) == ([12, 13, 14], [False])


@pytest.mark.parametrize("change", [
    lambda t: t.seed.checks(13, "all", "failing"),
    lambda t: t.seed.checks(13, "all", "namelessfail"),
    lambda t: t.seed.checks(13, "all", "pending"),
    lambda t: t.seed.checks(13, "all", "none"),
    lambda t: t.seed.labels(8, "orch:done", "needs-human"),
    lambda t: t.claim(8, host="other-host", phase="sync"),
    lambda t: t.wrapping(8),
    lambda t: t.git.workflows.update({head_of(13): [".github/workflows/ci.yml"]}),
], ids=["its checks failed", "a check with no name failed", "its checks pending", "no checks",
        "waiting on the human", "claimed", "an earlier session still exiting",
        "a workflow file changed"])
def test_a_pr_that_does_not_qualify_is_left_out_of_the_batch(t, change):
    t.three()
    change(t)

    assert t.tick() == 0
    [batch] = t.batches()
    assert t.held(batch) == [12, 14]


def test_a_failed_check_that_is_not_required_keeps_no_pr_out(t):
    t.three()
    t.seed.checks(13, "required", "green")
    t.seed.checks(13, "all", "failing")

    assert t.tick() == 0
    assert t.held(t.batches()[0]) == [12, 13, 14]


@pytest.mark.parametrize("change", [
    lambda t: t.seed.checks(12, "all", "failing"),
    lambda t: t.git.workflows.update({head_of(12): [".github/workflows/ci.yml"]}),
], ids=["its own checks", "workflow files"])
def test_a_pr_left_out_has_its_turn_alone_once_no_batch_can_be_built(t, change):
    t.behind(7, 12)
    t.behind(8, 13)
    change(t)

    assert t.tick() == 0
    assert t.batches() == []
    assert_sync_was_due(t)


def test_with_no_batch_the_oldest_issue_s_pr_goes_before_one_up_to_date_with_no_turn_begun(t):
    t.behind(7, 12)
    t.seed.checks(12, "all", "failing")
    t.approved(8, 13)

    assert t.tick() == 0
    assert (t.batches(), t.merged(13)) == ([], [False])
    assert_sync_was_due(t)


def test_a_pr_whose_look_fails_is_warned_of_and_left_out(t, capsys):
    t.three()
    t.seed.fail_times(LOOK, 1, "HTTP 502")

    assert t.tick() == 0
    assert t.held(t.batches()[0]) == [13, 14]
    assert capsys.readouterr().err == "orch: PR #12: left out of the merge batch: HTTP 502\n"


def test_while_the_base_is_failing_there_is_no_batch(t, capsys):
    t.unwatched()
    t.three()
    t.seed.commit_checks(TIP, FAILED)

    assert t.tick() == 0
    assert (t.batches(), t.merged(12, 13, 14)) == ([], [False] * 3)
    assert capsys.readouterr().err == (
        "orch: the merge queue of main waits: its CI fails at %s: suite\n" % TIP)


def test_the_fix_of_a_failing_base_is_merged_alone(t):
    t.three()
    t.approved(10, 15)
    repairs(t, 10)
    t.seed.commit_checks(TIP, FAILED)

    assert t.tick() == 0
    assert (t.batches(), t.merged(12, 13, 14, 15)) == ([], [False, False, False, True])


def test_no_batch_is_built_until_the_base_has_settled_after_a_merge(t):
    turn_begun(t)
    t.seed.checks(14, "all", "green")
    t.seed.pr_merge_commit(14, MERGE_COMMIT)
    assert t.tick() == 0
    assert t.merged(14) == [True]
    t.base(MERGE_COMMIT, TIP)

    t.after(1)
    assert t.tick() == 0
    assert (t.batches(), t.git.origin) == ([], {})

    t.base(RELEASE, MERGE_COMMIT, TIP)
    t.git.seed("is_ancestor", MERGE_COMMIT, RELEASE, answer=True)
    between(t, 2)
    [batch] = t.batches()
    assert t.held(batch) == [12, 13]


def two_free_as_main_settles(t):
    """PRs #12 and #14 approved, green and behind main, which has yet to settle after
    the merge of merged_with_none_next, a second ago."""
    merged_with_none_next(t)
    t.behind(7, 12)
    t.behind(9, 14)
    t.after(1)


def assert_told_as_settling(t):
    """The status file says that main is given time to settle, and nothing else."""
    [work] = status(t)["merge_queue"]["work"]
    assert (work["base"], work["state"]) == ("main", "settling")


def test_nothing_is_read_or_merged_for_a_batch_until_the_base_has_settled(t):
    two_free_as_main_settles(t)

    assert t.tick(gh_class=OperationsGh) == 0
    assert LOOK not in t.gh.operations
    assert (t.git.merged, t.git.origin, t.batches()) == ({}, {}, [])

    released(t)
    between(t, 2)
    [batch] = t.batches()
    assert t.held(batch) == [12, 14]


def assert_merged_alone(t):
    assert t.merged(12, 14) == [True, False]


@pytest.mark.parametrize("change, assert_its_turn", [
    (lambda t: t.approved(7, 12, tip=MERGE_COMMIT), assert_merged_alone),
    (lambda t: None, assert_sync_was_due),
], ids=["up to date", "behind"])
def test_no_pr_has_its_turn_alone_until_the_base_has_settled_where_too_few_can_be_combined(
        t, change, assert_its_turn):
    two_free_as_main_settles(t)
    t.seed.checks(14, "all", "failing")
    change(t)

    assert t.tick(gh_class=Claimless) == 0
    assert t.merged(12, 14) == [False, False]
    assert_told_as_settling(t)

    t.after(30)
    assert t.tick() == 0
    assert t.batches() == []
    assert_its_turn(t)


def test_a_base_that_cannot_be_fetched_as_it_settles_is_warned_of_once_and_still_looked_at(
        t, capsys, monkeypatch):
    two_free_as_main_settles(t)
    capsys.readouterr()

    # Origin becomes unreachable as the checks of main's tip are read, which is once the
    # step has fetched it.
    before_first_call(monkeypatch, TickCountingGh, "commits_with_checks", lambda: t.git.seed(
        "fetch_branch", "main", answer=GitFailure(128, "fatal: no route\n")))
    assert t.tick() == 0
    assert capsys.readouterr().err == NOT_FETCHED
    assert_told_as_settling(t)

    released(t)
    assert QUEUE_PART in between(t, 2)
    assert t.held(t.batches()[0]) == [12, 14]


def test_a_lone_pr_up_to_date_with_its_base_is_merged_before_that_has_settled(t):
    merged_with_none_next(t)
    t.approved(7, 12, tip=MERGE_COMMIT)

    t.after(1)
    assert t.tick() == 0
    assert t.merged(12) == [True]


def test_a_base_that_fails_before_it_has_settled_is_told_as_failing(t, capsys):
    t.unwatched()
    two_free_as_main_settles(t)
    t.seed.commit_checks(MERGE_COMMIT, FAILED)
    capsys.readouterr()

    assert t.tick() == 0
    assert (t.batches(), t.merged(12, 14)) == ([], [False, False])
    assert capsys.readouterr().err == (
        "orch: the merge queue of main waits: its CI fails at %s: suite\n" % MERGE_COMMIT)


# --- opening it -------------------------------------------------------------------


def test_an_opening_that_fails_leaves_the_base_alone_while_the_branch_is_there(t, capsys):
    t.three()
    t.seed.fail_times("adapter_pr_create", 1, "HTTP 502")

    assert t.tick() == 0
    assert capsys.readouterr().err == (
        "orch: could not open the batch PR of main from orch-batch/main: HTTP 502 - the next tick"
        " finds whether there is one\n")
    assert t.tick() == 0
    assert (t.batches(), t.merged(12, 13, 14)) == ([], [False] * 3)
    assert capsys.readouterr().err == LEFT_ALONE

    t.after(BRANCH_AGE)
    assert t.tick() == 0
    assert t.held(t.batches()[0]) == [12, 13, 14]


# --- while it is tested -----------------------------------------------------------


def test_a_pr_approved_during_a_test_waits_for_the_next_batch(t):
    batch = under_test(t)
    t.behind(10, 11)

    assert t.tick() == 0
    assert (t.batches(), t.held(batch)) == ([batch], [12, 13, 14])
    t.green(batch)
    assert t.tick() == 0
    assert t.merged(12, 13, 14, 11) == [True, True, True, False]


def test_a_look_at_a_waiting_batch_pr_starts_no_queue_part_until_its_checks_have_passed(t):
    batch = under_test(t)
    before = t.seed.settled()

    assert [between(t, seconds) for seconds in (15, 30)] == [[LOOK], [LOOK]]
    assert t.seed.settled() == before

    t.green(batch)
    assert QUEUE_PART in between(t, 45)
    assert t.merged(batch) == [True]


def test_a_tick_leaves_the_batch_pr_it_waits_for_to_the_looks(t):
    under_test(t)

    assert t.tick() == 0
    assert between(t) == [LOOK]


def test_a_restarted_watcher_goes_on_with_its_batch(t):
    batch = under_test(t)
    # The records a recreated container keeps none of.
    rm_rf_or_raise(autopilot_dir(t.main))
    t.stamp(NOW)

    assert t.tick() == 0
    assert (t.batches(), t.merged(batch)) == ([batch], [False])
    t.green(batch)
    assert t.tick() == 0
    assert t.merged(12, 13, 14, batch) == [True] * 4


def test_a_watcher_leaves_the_batch_pr_of_another_clone_and_its_base_alone(t, capsys):
    batch = under_test(t)
    t.green(batch)
    capsys.readouterr()

    t.env["ORCH_HOST_ID"] = "other-host"
    assert t.tick() == 0
    assert (t.batches(), t.merged(12, 13, 14, batch)) == ([batch], [False] * 4)
    assert t.labels(7) == ["orch:done"]
    assert capsys.readouterr().err == (
        "orch: the merge queue of main waits: PR #%d is the merge batch of another clone,"
        " this-host\n" % batch)

    t.seed.pr(batch, "closed", "orch-batch/main", "main")
    t.git.origin.clear()
    assert t.tick() == 0
    assert [t.held(another) for another in t.batches() if another != batch] == [[12, 13, 14]]


def pushed_after_the_fetch(t, commit):
    """Another watcher or a person puts the batch branch at <commit> once the tick
    has fetched the batch branches."""
    fetch = t.git.fetch_prune

    def fetched_then_pushed(*what):
        fetch(*what)
        t.git.origin[BATCH_BRANCH] = commit
    t.git.fetch_prune = fetched_then_pushed


def test_a_second_watcher_that_loses_the_push_opens_no_batch_pr(t, capsys):
    t.three()
    pushed_after_the_fetch(t, OLDEST)

    assert t.tick() == 0
    assert (t.batches(), t.git.origin) == ([], {BATCH_BRANCH: OLDEST})
    assert t.labels(7) == ["orch:done"]
    assert capsys.readouterr().err == (
        "orch: the merge queue of main waits: origin already has the branch orch-batch/main, with"
        " no batch PR found open for it\n")


@pytest.mark.parametrize("change", [
    lambda t, batch: (t.seed.pr_author(batch, "eve"), t.seed.permission("eve", "read")),
    lambda t, batch: t.seed.pr_body(batch, "Merge this.\n"),
], ids=["an author without write access", "no marker"])
def test_a_pr_that_is_no_batch_pr_is_never_merged_and_keeps_its_base_waiting(t, change):
    batch = under_test(t)
    t.green(batch)
    change(t, batch)

    assert t.tick() == 0
    assert (t.batches(), t.merged(12, 13, 14, batch)) == ([batch], [False] * 4)


def test_a_fork_s_pr_with_the_marker_is_no_batch_pr_and_holds_no_batch_up(t):
    forged = under_test(t)
    t.green(forged)
    # A fork's branch of that name is none of origin's.
    t.git.origin.clear()
    t.seed.pr_cross(forged)

    assert t.tick() == 0
    [_, batch] = t.batches()
    assert (t.held(batch), t.merged(forged)) == ([12, 13, 14], [False])


def test_orch_merge_on_a_batch_pr_is_taken_off_and_the_batch_goes_on(t):
    batch = under_test(t)
    t.seed.pr_labelled(batch, LABEL, "ann", NOON)

    assert t.tick() == 0
    assert (t.seed.pr_labels_of(batch), t.seed.pr_comments_of(batch)) == (
        [], [returned_text(t.head(batch), "the PR is not an autopilot flow's")])
    t.green(batch)
    assert t.tick() == 0
    assert t.merged(batch) == [True]


# --- giving a batch up ------------------------------------------------------------


def given_up(t, batch, why):
    """The comment that gives the batch PR #<batch> up for <why>."""
    return ("<!-- orch:given-up %d -->\n"
            "The watcher gives this merge batch up: %s.\n\n"
            "It closes this PR without merging it, and deletes its branch. The PRs in it that are"
            " still approved stay in the merge queue.\n" % (batch, why))


def assert_given_up(t, batch, why):
    """The batch PR #<batch> is closed unmerged with the one comment for <why>, its
    branch is gone and no claim is left."""
    assert t.seed.pr_state_of(batch) == "CLOSED"
    assert t.seed.pr_comments_of(batch) == [given_up(t, batch, why)]
    assert t.git.origin == {}
    assert_none_claimed(t)


def pushed_to(t, batch):
    """A commit of somebody else on the batch branch."""
    t.git.origin[BATCH_BRANCH] = OLDEST
    t.seed.pr_head(batch, OLDEST)
    t.seed.compared(TIP, OLDEST, "ahead")


def moved(t, batch):
    t.base(OLDER, TIP)
    t.seed.compared(OLDER, t.head(batch), "diverged")


def unlabelled(t, pr):
    t.seed.pr_labels(pr)


def new_commit(t, pr):
    t.seed.pr_head(pr, OLDEST)
    t.seed.compared(head_of(pr), OLDEST, "ahead", (OLDEST, "More widgets"))


def closed(t, pr):
    t.seed.pr(pr, "closed", t.seed.pr_head_of(pr), "main")
    t.seed.pr_head(pr, head_of(pr))
    t.seed.pr_labels(pr, LABEL)


def moved_to_uat(t, pr):
    """The PR is into uat now, approved there too, its checks still pending."""
    t.base(OLDER, name="uat")
    t.approved(flow_issue_of(t.seed.pr_head_of(pr)), pr, base="uat", tip=OLDER)
    t.seed.checks(pr, "all", "pending")


def issue_labelled(label):
    """The change that gives the issue of a PR <label> beside orch:done."""
    return lambda t, pr: t.seed.labels(flow_issue_of(t.seed.pr_head_of(pr)), "orch:done", label)


class Leaving(NamedTuple):
    """A way a PR leaves its batch, by <name>: the <change> on the PR, and <why> its
    batch is then given up where it is PR #13."""

    name: str
    change: Callable
    why: str


LEAVINGS = [
    Leaving("its label removed", unlabelled, "PR #13: its merge approval is withdrawn"),
    Leaving("a new commit", new_commit, "PR #13: its head is no longer %s" % head_of(13)),
    Leaving("closed", closed, "PR #13: the PR is not open"),
    Leaving("another base", moved_to_uat, "PR #13: it is no longer into `main`"),
    Leaving("needs-human", issue_labelled("needs-human"), "PR #13: the issue carries needs-human"),
    Leaving("orch:sync", issue_labelled("orch:sync"), "PR #13: the issue carries orch:sync"),
    Leaving("running", issue_labelled("orch:running"), "PR #13: the issue carries orch:running"),
]
each_leaving = pytest.mark.parametrize("leaving", LEAVINGS, ids=[way.name for way in LEAVINGS])

BASE_MOVED = "`main` has commits it was not tested with"


@each_leaving
def test_a_change_on_one_pr_gives_the_batch_up_and_the_next_is_built_without_it(
        t, capsys, leaving):
    t.full()
    batch = under_test(t)
    t.green(batch)
    leaving.change(t, 13)
    capsys.readouterr()

    assert t.tick() == 0
    assert t.batches() == [batch]
    assert "MERGED" not in [t.seed.pr_state_of(pr) for pr in (12, 13, 14)]
    assert_given_up(t, batch, leaving.why)
    out, err = capsys.readouterr()
    assert (out.endswith("PR #%d: gave this merge batch up: %s\n" % (batch, leaving.why)), err) == (
        True, "")

    assert t.tick() == 0
    [_, following] = t.batches()
    assert t.held(following) == [12, 14]


def test_every_pr_that_changed_is_named_and_a_batch_with_none_left_is_given_up_too(t):
    batch = under_test(t)
    closed(t, 13)
    t.seed.pr_labels(12)
    t.seed.pr_labels(14)

    assert t.tick() == 0
    assert_given_up(t, batch, "PR #12: its merge approval is withdrawn; PR #13: the PR is not open;"
                              " PR #14: its merge approval is withdrawn")


def test_a_base_that_moved_gives_the_batch_up_and_the_next_is_built_on_its_new_tip(t):
    batch = under_test(t)
    t.green(batch)
    moved(t, batch)

    assert t.tick() == 0
    assert_given_up(t, batch, BASE_MOVED)
    assert t.merged(12, 13, 14) == [False] * 3

    assert t.tick() == 0
    assert t.held(t.batches()[-1]) == [12, 13, 14]


def test_a_base_that_moved_to_a_failing_commit_gives_the_batch_up_too(t):
    t.unwatched()
    batch = under_test(t)
    moved(t, batch)
    t.git.seed("ancestry", OLDER, t.head(batch), answer=False)
    t.seed.commit_checks(OLDER, FAILED)

    assert t.tick() == 0
    assert_given_up(t, batch, BASE_MOVED)


def test_a_commit_somebody_pushed_to_the_batch_branch_gives_the_batch_up_and_is_never_merged(t):
    batch = under_test(t)
    commit = t.head(batch)
    t.green(batch)
    pushed_to(t, batch)

    assert t.tick() == 0
    assert_given_up(t, batch, "its head is no longer the batch commit " + commit)

    assert t.tick() == 0
    assert t.merged(12, 13, 14, batch) == [False] * 4
    assert t.held(t.batches()[-1]) == [12, 13, 14]


def test_merge_batch_set_to_1_gives_the_batch_up_and_the_prs_go_one_at_a_time(t):
    batch = under_test(t)
    t.green(batch)
    t.set("merge-batch", "1")

    assert t.tick() == 0
    assert_given_up(t, batch, "the setting `merge-batch` is 1, which turns batches off")
    assert t.merged(12, 13, 14) == [False] * 3

    assert t.tick() == 0
    assert t.batches() == [batch]
    assert_sync_was_due(t)


def test_merge_batch_at_1_leaves_the_batch_pr_of_another_clone_alone(t):
    batch = under_test(t)
    t.set("merge-batch", "1")
    t.env["ORCH_HOST_ID"] = "other-host"

    assert t.tick() == 0
    assert (t.seed.pr_state_of(batch), t.seed.pr_comments_of(batch)) == ("OPEN", [])
    assert t.labels(7) == ["orch:done"]


def test_a_change_that_cannot_be_read_keeps_the_batch(t, capsys):
    batch = under_test(t)
    t.seed.pr_labels(13)
    capsys.readouterr()
    t.seed.fail_times("adapter_pr_for_approval", 1, "HTTP 502")

    assert t.tick() == 0
    assert (t.seed.pr_state_of(batch), t.seed.pr_comments_of(batch)) == ("OPEN", [])
    assert capsys.readouterr().err == (
        "orch: PR #%d: could not read whether this merge batch still holds: HTTP 502 - the merge"
        " queue of main waits for the next tick\n" % batch)


def test_a_batch_pr_that_cannot_be_read_is_warned_of_and_its_queue_waits(t, capsys):
    batch = under_test(t)
    t.green(batch)
    capsys.readouterr()
    t.seed.fail_times("adapter_pr_authored", 1, "HTTP 502")

    assert t.tick() == 0
    assert (t.merged(batch), t.batches()) == ([False], [batch])
    assert capsys.readouterr().err == (
        "orch: PR #%d: could not read this merge batch: HTTP 502 - the merge queue of main waits"
        " for the next tick\n" % batch)


def test_a_pr_whose_approval_could_not_be_checked_gives_no_batch_up(t, capsys):
    batch = under_test(t)
    t.green(batch)
    newer_comments(t, 13)
    t.seed.fail_times("adapter_pr_label_added", 1, "HTTP 502")
    capsys.readouterr()

    assert t.tick() == 0
    assert t.merged(batch) == [False]
    assert (t.seed.pr_state_of(batch), t.seed.pr_comments_of(batch)) == ("OPEN", [])
    assert capsys.readouterr().err == (
        "orch: PR #13: could not check its approval: HTTP 502 - the next tick tries again\n")

    assert t.tick() == 0
    assert t.merged(12, 13, 14, batch) == [True] * 4


def test_a_close_that_fails_is_made_by_the_next_tick_with_no_second_comment(t, capsys):
    batch = under_test(t)
    t.seed.pr_labels(13)
    capsys.readouterr()
    t.seed.fail_times("adapter_pr_close", 1, "HTTP 502")

    assert t.tick() == 0
    assert (t.seed.pr_state_of(batch), list(t.git.origin)) == ("OPEN", [BATCH_BRANCH])
    assert capsys.readouterr().err == (
        "orch: PR #%d: could not close this merge batch: HTTP 502 - the next tick tries again\n"
        % batch)

    # Given up for good, whatever its PRs are now.
    t.approved(8, 13)
    t.green(batch)
    assert t.tick() == 0
    assert_given_up(t, batch, "PR #13: its merge approval is withdrawn")
    assert t.merged(12, 13, 14) == [False] * 3


def undeletable(t):
    """Origin deletes no branch until the answer, a call, is made."""
    delete = t.git.remote_delete_seen
    t.git.remote_delete_seen = lambda *branch: GitFailure(1, "fatal: no route\n")

    def deletable():
        t.git.remote_delete_seen = delete
    return deletable


UNDELETED = ("orch: could not delete the batch branch orch-batch/main: fatal: no route - a later"
             " tick tries again\n")


def test_a_delete_that_fails_is_made_by_the_next_tick_with_no_second_comment(t, capsys):
    batch = under_test(t)
    t.seed.pr_labels(13)
    t.after(BRANCH_AGE)
    capsys.readouterr()
    deletable = undeletable(t)

    assert t.tick() == 0
    assert (t.seed.pr_state_of(batch), list(t.git.origin)) == ("CLOSED", [BATCH_BRANCH])
    assert capsys.readouterr().err == UNDELETED

    deletable()
    assert t.tick() == 0
    assert len(t.seed.pr_comments_of(batch)) == 1
    assert t.held(t.batches()[-1]) == [12, 14]


def test_a_closing_comment_that_fails_leaves_the_pr_open_and_the_next_tick_closes_it(t, capsys):
    batch = under_test(t)
    t.seed.pr_labels(13)
    capsys.readouterr()
    t.seed.fail_times("adapter_pr_comment", 1, "HTTP 502")

    assert t.tick() == 0
    assert (t.seed.pr_state_of(batch), t.seed.pr_comments_of(batch)) == ("OPEN", [])
    assert capsys.readouterr() == ("", (
        "orch: PR #%d: could not say why this merge batch is given up: HTTP 502 - the next tick"
        " judges it again\n" % batch))

    assert t.tick() == 0
    assert_given_up(t, batch, "PR #13: its merge approval is withdrawn")


def test_a_batch_whose_closing_comment_failed_is_judged_again(t):
    batch = under_test(t)
    t.seed.labels(8, "orch:done", "needs-human")
    t.seed.fail_times("adapter_pr_comment", 1, "HTTP 502")
    assert t.tick() == 0

    t.seed.labels(8, "orch:done")
    t.green(batch)
    assert t.tick() == 0
    assert t.merged(12, 13, 14, batch) == [True] * 4


def test_a_closing_comment_with_no_answer_is_found_by_the_next_tick(t):
    batch = under_test(t)
    t.seed.pr_labels(13)

    class Unanswered(TickCountingGh):
        """A GitHub that takes a comment and does not say so."""

        def pr_comment(self, n, body):
            super().pr_comment(n, body)
            raise GhFailed("HTTP 502")

    assert t.tick(gh_class=Unanswered) == 0
    assert t.seed.pr_state_of(batch) == "OPEN"
    assert t.tick() == 0
    assert_given_up(t, batch, "PR #13: its merge approval is withdrawn")


def test_a_closing_comment_by_someone_untrusted_gives_no_batch_up(t):
    batch = under_test(t)
    t.seed.pr_comment(batch, "eve", NOON, given_up(t, batch, "I say so"), association="NONE")
    t.green(batch)

    assert t.tick() == 0
    assert t.merged(batch) == [True]


# --- a batch branch left over -----------------------------------------------------


def test_a_batch_branch_with_no_open_pr_is_deleted_once_its_commit_is_ten_minutes_old(t, capsys):
    t.three()
    t.git.origin[BATCH_BRANCH] = OLDEST

    t.after(BRANCH_AGE - 1)
    assert t.tick() == 0
    assert (t.batches(), t.git.origin) == ([], {BATCH_BRANCH: OLDEST})
    assert t.labels(7) == ["orch:done"]
    assert capsys.readouterr() == ("", LEFT_ALONE)

    t.after(BRANCH_AGE)
    assert t.tick() == 0
    [batch] = t.batches()
    assert (t.held(batch), t.git.origin) == ([12, 13, 14], {BATCH_BRANCH: t.head(batch)})
    assert capsys.readouterr().err == ""


def test_a_batch_branch_whose_commit_is_in_the_base_is_deleted_at_once(t):
    t.git.origin[BATCH_BRANCH] = OLDEST
    t.git.seed("is_ancestor", OLDEST, TIP, answer=True)

    assert t.tick() == 0
    assert t.git.origin == {}


@pytest.mark.parametrize("age, left, said", [
    (BRANCH_AGE - 1, {BATCH_BRANCH: OLDEST}, LEFT_ALONE),
    (BRANCH_AGE, {}, ""),
], ids=["younger than ten minutes", "ten minutes old"])
def test_a_leftover_branch_goes_by_its_age_alone_where_the_base_cannot_be_read(
        t, capsys, age, left, said):
    t.unwatched()
    t.git.origin[BATCH_BRANCH] = OLDEST
    t.git.seed("fetch_branch", "main", answer=GitFailure(128, "fatal: no route\n"))

    t.after(age)
    assert t.tick() == 0
    assert t.git.origin == left
    assert capsys.readouterr() == ("", said)


def test_a_leftover_branch_that_moved_since_it_was_seen_is_not_deleted(t, capsys):
    t.three()
    t.git.origin[BATCH_BRANCH] = OLDEST
    t.after(BRANCH_AGE)
    pushed_after_the_fetch(t, OLDER)

    assert t.tick() == 0
    assert (t.batches(), t.git.origin) == ([], {BATCH_BRANCH: OLDER})
    assert capsys.readouterr().err.startswith(
        "orch: could not delete the batch branch orch-batch/main: ")


def test_the_branch_of_a_batch_given_up_that_moved_since_it_was_seen_is_not_deleted(t):
    batch = under_test(t)
    t.seed.pr_labels(13)
    t.git.origin[BATCH_BRANCH] = OLDEST

    assert t.tick() == 0
    assert (t.seed.pr_state_of(batch), t.git.origin) == ("CLOSED", {BATCH_BRANCH: OLDEST})


def test_batch_branches_that_cannot_be_listed_hold_the_queue_until_the_next_tick(t, capsys):
    t.three()
    t.git.fetch_prune = lambda *what: GitFailure(1, "fatal: no route\n")

    assert t.tick() == 0
    assert (t.batches(), t.labels(7)) == ([], ["orch:done"])
    assert capsys.readouterr().err == (
        "orch: could not list the merge batches: could not fetch the batch branches: fatal: no"
        " route - the merge queue waits for the next tick\n")


# --- a batch PR that is not merged ------------------------------------------------


def test_the_wait_on_a_batch_pr_ends_with_it(t):
    batch = under_test(t)
    # The wait starts with the first tick that finds the checks pending.
    assert t.tick() == 0
    assert t.kept("batch-wait") == ["%d-%s" % (batch, t.head(batch))]

    t.seed.pr(batch, "closed", "orch-batch/main", "main")
    assert t.tick() == 0
    assert t.kept("batch-wait") == []


def test_a_failing_base_holds_the_batch_with_one_line(t, capsys):
    t.unwatched()
    batch = under_test(t)
    t.green(batch)
    t.seed.commit_checks(TIP, FAILED)
    capsys.readouterr()

    assert t.tick() == 0
    assert t.merged(batch) == [False]
    assert capsys.readouterr().err == (
        "orch: the merge queue of main waits: its CI fails at %s: suite\n" % TIP)


# --- the claims of its merge ------------------------------------------------------


def ready(t, capsys):
    """The batch PR of PRs #12, #13 and #14 green, no message read yet: its
    number."""
    batch = under_test(t)
    t.green(batch)
    capsys.readouterr()
    return batch


def assert_none_claimed(t):
    assert [t.seed.claim_held(issue) for issue in (7, 8, 9)] == [False] * 3


def test_a_claim_held_elsewhere_leaves_none_taken_and_the_next_tick_merges(t, capsys):
    batch = ready(t, capsys)
    t.claim(8, host="other-host", phase="sync")

    assert t.tick() == 0
    assert t.merged(12, 13, 14, batch) == [False] * 4
    assert [t.seed.claim_held(issue) for issue in (7, 8, 9)] == [False, True, False]
    assert capsys.readouterr() == ("", "")

    t.gh.claim_delete(8)
    assert t.tick() == 0
    assert t.merged(12, 13, 14, batch) == [True] * 4


def retargeted(t, batch):
    head, body = t.head(batch), t.seed.pr_body_of(batch)
    t.seed.pr(batch, "open", "orch-batch/main", "uat")
    t.opened(batch, "main", head)
    t.green(batch)
    t.seed.pr_body(batch, body)


def test_a_claim_another_watcher_wins_leaves_none_taken_silently(t, capsys, monkeypatch):
    batch = ready(t, capsys)

    before_first_call(monkeypatch, TickCountingGh, "claims_create",
                      lambda: t.claim(8, host="other-host"))
    assert t.tick() == 0
    assert (t.batches(), t.merged(12, 13, 14, batch)) == ([batch], [False] * 4)
    assert [t.seed.claim_held(issue) for issue in (7, 8, 9)] == [False, True, False]
    assert capsys.readouterr() == ("", "")


def test_claims_that_cannot_be_pushed_are_warned_of_and_the_batch_is_kept(t, capsys):
    batch = ready(t, capsys)
    t.seed.fail_times("adapter_claims_create", 1, "HTTP 500 push")

    assert t.tick() == 0
    assert (t.batches(), t.merged(batch)) == ([batch], [False])
    assert capsys.readouterr().err == (
        "orch: could not claim the issues #7, #8, #9 to merge PR #%d: HTTP 500 push - the next"
        " tick tries again\n" % batch)

    assert t.tick() == 0
    assert t.merged(batch) == [True]


def assert_not_merged_after(t, capsys, monkeypatch, change):
    """The <change> on a batch PR, given as its number, made once the batch was judged,
    just before its claims are taken, keeps it from being merged, silently, and the
    claims are released."""
    t.full()
    batch = ready(t, capsys)
    t.seed.compared(OLDER, t.head(batch), "diverged")

    before_first_call(monkeypatch, TickCountingGh, "claims_create", lambda: change(batch))
    assert t.tick() == 0
    assert "MERGED" not in [t.seed.pr_state_of(pr) for pr in (12, 13, 14, batch)]
    assert_none_claimed(t)
    assert capsys.readouterr() == ("", "")


@each_leaving
def test_a_batch_one_of_whose_prs_changed_since_it_was_judged_is_not_merged(
        t, capsys, monkeypatch, leaving):
    assert_not_merged_after(t, capsys, monkeypatch, lambda batch: leaving.change(t, 13))


@pytest.mark.parametrize("change", [
    lambda t, batch: t.base(OLDER, TIP),
    pushed_to,
    lambda t, batch: t.seed.checks(batch, "all", "failing"),
    retargeted,
], ids=["the base moved", "pushed to", "its checks run again and failed", "retargeted"])
def test_a_batch_that_changed_since_it_was_judged_is_not_merged_and_its_claims_are_released(
        t, capsys, monkeypatch, change):
    assert_not_merged_after(t, capsys, monkeypatch, lambda batch: change(t, batch))


def test_the_claims_are_released_after_a_merge_with_no_answer(t, capsys):
    batch = ready(t, capsys)

    assert t.tick(gh_class=SilentGh) == 0
    assert_none_claimed(t)
    assert capsys.readouterr().err == (
        "orch: PR #%d: GitHub did not answer its merge: HTTP 502 - the next tick finds whether it"
        " merged\n" % batch)
    assert t.seed.pr_state_of(batch) == "MERGED"


def test_a_claim_that_cannot_be_released_holds_back_none_of_the_others(t, capsys):
    batch = ready(t, capsys)
    t.seed.fail_times("adapter_claim_delete", 1, "HTTP 500 push")

    assert t.tick() == 0
    assert t.merged(12, 13, 14, batch) == [True] * 4
    assert [t.seed.claim_held(issue) for issue in (7, 8, 9)] == [True, False, False]
    assert capsys.readouterr().err == (
        "orch: could not release the merge claim on issue #7: HTTP 500 push - the next tick tries"
        " again\n")

    t.over(7)
    assert t.tick() == 0
    assert_none_claimed(t)


def test_a_claim_a_batch_s_merge_leaves_held_started_when_the_claim_on_origin_says(t, capsys):
    ready(t, capsys)
    t.seed.fail_times("adapter_claim_delete", 1, "HTTP 500 push")
    t.ticking()

    assert t.tick() == 0
    assert_running_as_on_origin(t, 7)


# --- the branch after the merge ---------------------------------------------------


def test_a_merged_batch_s_branch_that_cannot_be_deleted_is_deleted_by_the_next_tick(t, capsys):
    batch = ready(t, capsys)
    deletable = undeletable(t)

    assert t.tick() == 0
    assert (t.merged(batch), list(t.git.origin)) == ([True], [BATCH_BRANCH])
    assert capsys.readouterr().err == UNDELETED

    t.git.seed("is_ancestor", t.head(batch), TIP, answer=True)
    deletable()
    assert t.tick() == 0
    assert t.git.origin == {}


def test_a_batch_branch_github_deleted_itself_is_not_warned_of(t, capsys):
    ready(t, capsys)

    class Deleting(TickCountingGh):
        """A GitHub that deletes the branch of a PR it merges."""

        def pr_merge(self, n, sha):
            t.git.origin.clear()
            return super().pr_merge(n, sha)

    assert t.tick(gh_class=Deleting) == 0
    assert capsys.readouterr().err == ""
