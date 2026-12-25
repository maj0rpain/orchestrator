"""`orch.sh autopilot tick` testing and merging approved PRs together: which PRs
it puts in a merge batch and which PR goes before one, the batch PR it opens,
follows and merges, whose batch PR counts, and the claims its merge takes - run
in-process through autopilot.run on the merge queue's tick fixture, against the
gh fake on a tmp_path store and a git fake that keeps the batch branches origin
holds and what each batch commit merged. The batch branch on a real origin is
test_autopilot_merge_sync.py's. Each case asserts the PRs' states, bodies and comments, the
branches, labels and claims left, and the tick's messages."""
from __future__ import annotations

import hashlib

import pytest

from conftest import iso
from orch.autopilot_session import autopilot_dir
from orch.common import rm_rf_or_raise
from orch.git import GitFailure
from orch.git_fake import FakeGit
from orch.merge_approval import returned_text
from test_autopilot_breakage_exemption import repairs
from test_autopilot_merge import LABEL
from test_autopilot_merge_queue import (FAILED, HOUR, LOOK, MERGE_COMMIT, NOON, OLDER, OLDEST,
                                        QUEUE_PART, RELEASE, TIP, Queue, SilentGh,
                                        assert_sync_was_due, between)
from test_autopilot_status_file import OperationsGh
from test_autopilot_tick import NOW, TickCountingGh, head_of

BATCH_BRANCH = "refs/heads/orch-batch/main"


class BatchGit(FakeGit):
    """The git fake with the refs origin holds, <origin>, the heads each batch
    commit merged, <merged>, the pairs of heads that <conflict>, and the
    workflow files each head changes, <workflows>."""

    def set_up(self):
        self.origin, self.merged, self.conflict, self.workflows = {}, {}, set(), {}
        return self

    def has_commit(self, sha):
        return True

    def is_ancestor(self, commit, of):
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
        self.git.set_up()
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
        by_head = {head_of(pr): pr for pr in (11, 12, 13, 14, 15)}
        return [by_head[head] for head in self.git.merged[self.head(batch)]]

    def green(self, batch):
        self.seed.checks(batch, "all", "green")


@pytest.fixture
def t(tmp_path, seed, proc, claude_bin, monkeypatch):
    # The tick enters the main checkout: the case's directory is restored
    # after it.
    monkeypatch.chdir(tmp_path)
    queue = Batches(tmp_path, seed, proc, claude_bin)
    queue.base(TIP)
    return queue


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
        '<!-- orch:merge-batch {"clone": "this-host", "commit": "%s", "prs": [[12, "%s"],'
        ' [13, "%s"]]} -->\n'
        "The watcher made this merge batch: 2 approved PRs into `%s`, tested together at %s. It"
        " merges this PR once its checks are green. Nobody needs to approve it or to act on"
        " it.\n\n"
        "- #12 at %s: `Widget 12`\n"
        "- #13 at %s: ``Fixes #1 @ann ` --\u200b``\n\n"
        "%s #7\n%s #8\n"
        % (commit, head_of(12), head_of(13), base, commit, head_of(12), head_of(13), keyword,
           keyword)).replace("\u200b", ">")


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


@pytest.mark.parametrize("label", ["orch:sync", "orch:running"])
def test_a_pr_whose_sync_is_going_on_neither_joins_a_batch_nor_holds_it_up(t, label):
    t.three()
    t.approved(6, 11, label)
    t.full()

    assert t.tick() == 0
    [batch] = t.batches()
    assert t.held(batch) == [12, 13, 14]


@pytest.mark.parametrize("change", [
    lambda t: t.seed.checks(13, "all", "failing"),
    lambda t: t.seed.checks(13, "all", "pending"),
    lambda t: t.seed.checks(13, "all", "none"),
    lambda t: t.seed.labels(8, "orch:done", "needs-human"),
    lambda t: t.claim(8, host="other-host", phase="sync"),
    lambda t: t.wrapping(8),
    lambda t: t.git.conflict.add(frozenset({TIP, head_of(13)})),
    lambda t: t.git.conflict.add(frozenset({head_of(12), head_of(13)})),
    lambda t: t.git.workflows.update({head_of(13): [".github/workflows/ci.yml"]}),
], ids=["its checks failed", "its checks pending", "no checks", "waiting on the human", "claimed",
        "an earlier session still exiting", "a conflict with the base",
        "a conflict with a PR taken", "a workflow file changed"])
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


# --- opening it -------------------------------------------------------------------


def test_an_opening_that_fails_leaves_the_base_alone_while_the_branch_is_there(t, capsys):
    t.three()
    t.seed.fail_times("adapter_pr_create", 1, "HTTP 502")

    assert t.tick() == 0
    assert capsys.readouterr().err == (
        "orch: could not open the batch PR of main from orch-batch/main: HTTP 502 - the merge"
        " queue of main waits until there is one or the branch is deleted\n")
    assert t.tick() == 0
    assert (t.batches(), t.merged(12, 13, 14)) == ([], [False] * 3)
    assert capsys.readouterr().err == (
        "orch: the merge queue of main waits: origin already has the branch orch-batch/main, with"
        " no batch PR found open for it\n")

    t.git.origin.clear()
    assert t.tick() == 0
    assert t.held(t.batches()[0]) == [12, 13, 14]


def refusing(t, stderr):
    """Origin answers each push of a batch branch with <stderr>."""
    t.git.push_new_ref = lambda *push: GitFailure(1, stderr)


def test_a_push_origin_refuses_leaves_the_first_pr_its_turn_alone(t, capsys):
    t.three()
    refusing(t, " ! [remote rejected] a -> b (protected branch hook declined)\n")

    assert t.tick() == 0
    assert t.batches() == []
    assert_sync_was_due(t)
    assert "orch: could not push the merge batch of main: " in capsys.readouterr().err


def test_a_push_with_no_answer_is_left_to_the_next_tick(t, capsys):
    t.three()
    refusing(t, "fatal: the remote end hung up unexpectedly\n")

    assert t.tick() == 0
    assert (t.batches(), t.labels(7)) == ([], ["orch:done"])
    assert capsys.readouterr().err.startswith("orch: could not push the merge batch of main: ")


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


def test_a_second_watcher_that_loses_the_push_opens_no_batch_pr(t):
    t.three()
    t.git.origin[BATCH_BRANCH] = OLDEST

    assert t.tick() == 0
    assert (t.batches(), t.git.origin) == ([], {BATCH_BRANCH: OLDEST})
    assert t.labels(7) == ["orch:done"]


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


# --- a batch PR that is not merged ------------------------------------------------


def left_open(batch, why):
    """The line on the batch PR #<batch> that stays open for <why>."""
    return ("orch: PR #%d: this merge batch is not merged: %s - the merge queue of main waits"
            " until the PR is closed and its branch orch-batch/main deleted\n" % (batch, why))


def pushed_to(t, batch):
    t.seed.pr_head(batch, OLDEST)
    t.seed.compared(TIP, OLDEST, "ahead")


def moved(t, batch):
    t.base(OLDER, TIP)
    t.seed.compared(OLDER, t.head(batch), "diverged")


LEAVES = "no longer free in the merge queue at the head it holds: PR #13"


@pytest.mark.parametrize("change, why", [
    (pushed_to, "its head is no longer the batch commit %(commit)s"),
    (moved, "main has commits it was not tested with"),
    (lambda t, batch: t.seed.checks(batch, "all", "failing"), "its checks failed: build"),
    (lambda t, batch: t.seed.pr_merge_state(batch, "BLOCKED"),
     "the protection of main blocks its merge, such as over a missing review or a required check"
     " that has not reported"),
    (lambda t, batch: t.seed.pr_labels(13), LEAVES),
    (lambda t, batch: t.seed.labels(8, "orch:done", "needs-human"), LEAVES),
    (lambda t, batch: t.seed.labels(8, "orch:done", "orch:sync"), LEAVES),
    (lambda t, batch: t.seed.pr(13, "closed", "orch/8-widget", "main"), LEAVES),
], ids=["pushed to", "the base moved", "its checks failed", "blocked by the protection",
        "an approval withdrawn", "an issue waiting on the human", "an issue asked for a sync",
        "a PR of it closed"])
def test_a_batch_that_changed_or_failed_is_left_open_and_merges_nothing(t, capsys, change, why):
    t.full()
    batch = under_test(t)
    commit = t.head(batch)
    t.green(batch)
    change(t, batch)
    capsys.readouterr()

    assert t.tick() == 0
    assert (t.batches(), t.merged(12, 14, batch)) == ([batch], [False] * 3)
    assert t.seed.pr_state_of(13) != "MERGED"
    assert capsys.readouterr().err == left_open(batch, why % {"commit": commit})


def test_a_batch_pr_whose_checks_never_finish_is_left_open_after_an_hour(t, capsys):
    batch = under_test(t)
    # The wait starts with the first tick that finds the checks pending.
    assert t.tick() == 0
    assert t.kept("batch-wait") == ["%d-%s" % (batch, t.head(batch))]
    capsys.readouterr()

    t.after(HOUR)
    assert t.tick() == 0
    assert capsys.readouterr().err == left_open(
        batch, "an hour after it was up to date with its base, checks are still pending: build")

    # Its wait ends with it.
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


def claiming(change):
    """A TickCountingGh on which <change> runs just before the claims of a batch
    are taken."""
    class Claiming(TickCountingGh):
        def claims_create(self, claims):
            change()
            return super().claims_create(claims)
    return Claiming


def test_a_claim_another_watcher_wins_leaves_none_taken_silently(t, capsys):
    batch = ready(t, capsys)

    assert t.tick(gh_class=claiming(lambda: t.claim(8, host="other-host"))) == 0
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


@pytest.mark.parametrize("change", [
    lambda t, batch: t.seed.pr_labels(13),
    lambda t, batch: t.seed.pr_head(13, OLDEST),
    lambda t, batch: t.seed.pr(13, "closed", "orch/8-widget", "main"),
    lambda t, batch: t.seed.labels(8, "orch:done", "needs-human"),
    lambda t, batch: t.seed.labels(8, "orch:done", "orch:sync"),
    lambda t, batch: t.seed.labels(8, "orch:done", "orch:running"),
    lambda t, batch: t.base(OLDER, TIP),
    pushed_to,
    lambda t, batch: t.seed.checks(batch, "all", "failing"),
    retargeted,
], ids=["an approval withdrawn", "a new commit", "a PR of it closed",
        "an issue waiting on the human", "an issue asked for a sync", "an issue running",
        "the base moved", "pushed to", "its checks run again and failed", "retargeted"])
def test_a_batch_that_changed_since_it_was_judged_is_not_merged_and_its_claims_are_released(
        t, capsys, change):
    t.full()
    batch = ready(t, capsys)
    t.seed.compared(OLDER, t.head(batch), "diverged")

    assert t.tick(gh_class=claiming(lambda: change(t, batch))) == 0
    assert "MERGED" not in [t.seed.pr_state_of(pr) for pr in (12, 13, 14, batch)]
    assert_none_claimed(t)
    assert capsys.readouterr() == ("", "")


def test_the_claims_are_released_after_a_merge_github_refuses(t, capsys):
    batch = ready(t, capsys)
    refusal = "gh: Merge commits are not allowed on this repository. (HTTP 405)"
    t.seed.fail_times("adapter_pr_merge", 1, refusal + "\n")

    assert t.tick() == 0
    assert (t.batches(), t.merged(batch)) == ([batch], [False])
    assert [t.labels(issue) for issue in (7, 8, 9)] == [["orch:done"]] * 3
    assert_none_claimed(t)
    assert capsys.readouterr().err == left_open(batch, "GitHub refused to merge it: " + refusal)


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


# --- the branch after the merge ---------------------------------------------------


def test_a_batch_branch_that_cannot_be_deleted_is_warned_of(t, capsys):
    batch = ready(t, capsys)
    t.git.remote_delete_seen = lambda *delete: GitFailure(1, "fatal: no route\n")

    assert t.tick() == 0
    assert t.merged(batch) == [True]
    assert capsys.readouterr().err == (
        "orch: PR #%d: could not delete its branch orch-batch/main: fatal: no route - no merge"
        " batch of main can be built while it is there\n" % batch)


def test_a_batch_branch_github_deleted_itself_is_not_warned_of(t, capsys):
    ready(t, capsys)

    class Deleting(TickCountingGh):
        """A GitHub that deletes the branch of a PR it merges."""

        def pr_merge(self, n, sha):
            t.git.origin.clear()
            return super().pr_merge(n, sha)

    assert t.tick(gh_class=Deleting) == 0
    assert capsys.readouterr().err == ""
