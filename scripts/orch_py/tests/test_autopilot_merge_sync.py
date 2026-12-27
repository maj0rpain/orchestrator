"""`orch.sh autopilot tick` syncing the approved PR at the head of the merge
queue with its base, the end of the sync session it starts on a conflict, and
merge batches on a real origin - what the batch branch holds and when it goes,
and which PR is synced or finished before, in or after a batch:
run in-process through autopilot.run on real temporary repositories - a main
checkout, the issue's side checkout and a bare origin - because a fake git
cannot show a push or a merge left in progress, against the gh fake on a
tmp_path store, which reads each PR's head and every comparison of two commits
from that origin. Each case asserts the tip on origin, the approval record,
the labels, comments and claims left, and the messages."""
from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import NamedTuple

import pytest

from conftest import (CUT_OFF, InterceptingGit, advance_remote, base_sha_of,
                      before_first_call, commit_of, committed, copied_origin,
                      exclude_orchestrator, git_identity, git_of, hold_flow, iso,
                      maintenance_off, mark_side, orch_autopilot, origin_main_clone,
                      record_base, relink_worktrees, run_git, unanswered_push, worktree_add)
from orch import branch
from orch.branch_record import branch_record
from orch.cli import run_context
from orch.common import subshell
from orch.gh import COMPARE_STATUSES, Commit, Comparison
from orch.gh_fake import SeededCheck
from orch.git import Git, GitFailure
from test_autopilot_merge import LABEL, record_text
from test_autopilot_merge_queue import HOUR, assert_set_aside, stop_text
from test_autopilot_questions import text_file
from test_autopilot_status_file import status
from test_autopilot_tick import NOW, TickCountingGh, Ticker, assert_untouched
from test_review_base_ci import check

NOON = iso(NOW - 6 * 3600)


class SideFlow(NamedTuple):
    """A flow at done in a side checkout of its own: its <issue>, its <pr>, its
    <slug> and its <base> branch."""

    issue: int
    pr: int
    slug: str
    base: str = "main"

    @property
    def branch(self):
        return "orch/%d-%s" % (self.issue, self.slug)

    @property
    def side(self):
        """Its side checkout, from the main checkout's root."""
        return Path(".orchestrator", "checkouts", self.slug)


WIDGET = SideFlow(7, 12, "widget")
FLOW = WIDGET.branch


class OriginGh(TickCountingGh):
    """The gh fake on which the PR of each of <flows> has the head origin's
    branch of it is at, and which compares commits as origin holds them."""

    seed = origin = None
    flows = ()

    def _follow(self):
        for flow in self.flows:
            self.seed.pr_head(flow.pr, tip_of(self.origin, flow.branch))

    def prs_open_mergeability(self):
        self._follow()
        return super().prs_open_mergeability()

    def pr_for_approval(self, n):
        self._follow()
        return super().pr_for_approval(n)

    def pr_look(self, n):
        self._follow()
        return super().pr_look(n)

    def pr_merge(self, n, sha):
        self._follow()
        return super().pr_merge(n, sha)

    def commits_compared(self, base, head):
        behind = git_of(self.origin, "rev-list", "%s..%s" % (head, base))
        ahead = git_of(self.origin, "rev-list", "--reverse", "%s..%s" % (base, head)).split()
        relation = "diverged" if behind else "ahead"
        return Comparison(COMPARE_STATUSES[relation], [Commit(sha, "a commit") for sha in ahead])


def late(head):
    """An OriginGh serving PR #12's old <head>."""
    class LateGh(OriginGh):
        def _follow(self):
            self.seed.pr_head(12, head)
    return LateGh


def tip_of(origin, branch):
    """The tip of <branch> in the repository at <origin>."""
    return git_of(origin, "rev-parse", "refs/heads/" + branch)


class Template(NamedTuple):
    """The repositories of SyncRepos as every case starts from them: the
    <base> directory holding them, the first commit of every branch, <first>,
    and the tip of origin's main."""

    base: Path
    first: str
    main_tip: str


def flow_added(root, first, flow):
    """<flow> in a side checkout of the main checkout at <root>, its branch cut
    from <first>, the commit checked out there, one commit on it and pushed."""
    side = worktree_add(root, root / flow.side, "-b", flow.branch)
    mark_side(side, "%d\n" % flow.issue)
    record_base(root, flow.branch, flow.base, first)
    hold_flow(side, slug=flow.slug, issue=flow.issue, phase="done", base=flow.base,
              branch=flow.branch, base_sha="")
    committed(side, {"work.txt": "work\n"}, "work")
    run_git(side, "push", "-q", "-u", "origin", flow.branch)


def repositories(base, *flows):
    """The Template under <base>: a main checkout at <base>/repo with the side
    checkout of each of <flows>, and the clone <base>/pusher, all on the bare
    <base>/origin.git, whose main has one more commit than the flows' branches,
    with the setting merge-batch at 1, for PRs merged one at a time."""
    root, first = origin_main_clone(base, {"a.txt": "a\n"})
    pusher = base / "pusher"
    git_identity(root)
    exclude_orchestrator(root)
    run_git(root, "config", "orchestrator.autopilot.permission-mode", "acceptEdits")
    run_git(root, "config", "orchestrator.autopilot.handle", "ann")
    run_git(root, "config", "orchestrator.autopilot.merge-batch", "1")
    for flow in flows:
        flow_added(root, first, flow)
    run_git(base, "clone", "-q", str(base / "origin.git"), str(pusher))
    maintenance_off(pusher)
    git_identity(pusher)
    return Template(base, first, advance_remote(pusher, "moved.txt", "moved\n"))


@pytest.fixture(scope="module")
def template(tmp_path_factory):
    """The Template with issue #7's flow, built once for the module and never
    changed after."""
    return repositories(tmp_path_factory.mktemp("merge-sync"), WIDGET)


class SyncRepos(Ticker):
    """A private copy at <base> of the repositories of <template>; <pusher> is
    somebody else's clone. <flows> are the flows whose PRs are open."""

    flows = ()

    def __init__(self, template, base, seed, proc, claude_bin):
        self.origin = copied_origin(template.base, base, "repo", "pusher")
        self.root, self.pusher = base / "repo", base / "pusher"
        relink_worktrees(self.root, template.base / "repo")
        self.first, self.main_tip = template.first, template.main_tip
        self.set_up(Git(cwd=str(self.root)), str(self.root), seed, proc, claude_bin)
        seed.default_branch("main\n")

    def advance(self, name, text, branch="main"):
        """Commits <text> to <name> on origin's <branch>, from the pusher
        clone: its new tip there."""
        return advance_remote(self.pusher, name, text, branch)

    def live(self, gh_class):
        """<gh_class>, an OriginGh, on this case's origin and flows."""
        return type("Live", (gh_class,),
                    {"seed": self.seed, "origin": self.origin, "flows": self.flows})

    def tick(self, *argv, gh_class=OriginGh, **git_through):
        """`orch.sh autopilot tick <argv>`, its git adapter an InterceptingGit
        with the hooks <git_through>: its exit code."""
        git = InterceptingGit(str(self.root), **git_through)
        self.gh = self.live(gh_class)(self.store, self.env, sleep=lambda _: None, now=self.clock)
        return orch_autopilot(self.seed, git, self.env, "tick", *argv, gh=self.gh,
                              clock=self.clock, starter=self.children)

    def pr_tip(self, flow=WIDGET):
        """The head of <flow>'s PR: origin's branch of it."""
        return tip_of(self.origin, flow.branch)

    def approved(self, flow):
        """Issue #<flow.issue> at orch:done and the PR of <flow> into its base,
        green and mergeable, approved at its head."""
        self.seed.issue(flow.issue, "open", "orch:done")
        self.seed.pr(flow.pr, "open", flow.branch, flow.base)
        self.seed.checks(flow.pr, "all", "green")
        self.seed.pr_mergeable(flow.pr, "MERGEABLE")
        self.seed.pr_labelled(flow.pr, LABEL, "ann", NOON)
        self.seed.pr_comment(flow.pr, "ann", NOON, record_text(self.pr_tip(flow)))

    def ran(self, commit, bucket, minute=0):
        """The check of the base commit <commit>, triggered at <minute>, came
        to <bucket>."""
        self.seed.commit_checks(commit, check(bucket, "build", minute))

    def holds(self, sha, tip=None):
        """Whether the PR's head, or <tip>, contains <sha>."""
        return git_of(self.origin, "merge-base", sha, tip or self.pr_tip()) == sha

    def merged(self, pr):
        """The merged state assert_set_aside reads, of PR #<pr>."""
        return [self.seed.pr_state_of(pr) == "MERGED"]

    def as_session(self, noun, *argv, flow=WIDGET):
        """`orch.sh <noun> <argv>` as a sync session runs it, in <flow>'s
        side checkout: its exit code."""
        gh = self.live(OriginGh)(self.store, self.env, sleep=lambda _: None, now=self.clock)
        git, env = Git(cwd=str(self.root / flow.side)), dict(self.env, ORCH_AUTOPILOT="1")
        if noun == "autopilot":
            return orch_autopilot(self.seed, git, env, *argv, gh=gh)
        assert noun == "branch"
        return subshell(lambda: branch.run(list(argv), run_context(git, env), gh=gh))

    def session_exits(self):
        """The process of the session's wrapper is gone."""
        shutil.rmtree(self.proc / str(self.children.started[-1].pid))


class SyncQueue(SyncRepos):
    """The repositories with PR #12 approved and green at FLOW's tip."""

    flows = (WIDGET,)

    def __init__(self, template, base, seed, proc, claude_bin):
        super().__init__(template, base, seed, proc, claude_bin)
        self.side = self.root / WIDGET.side
        self.approved_tip = self.pr_tip()
        self.approved(WIDGET)

    def session_pushes(self):
        """A tick meets a conflict and starts the sync session, which resolves
        it and pushes: the tip pushed."""
        conflicting(self)
        assert self.tick() == 0
        committed(self.side, {"work.txt": "both\n"}, "resolved")
        assert self.as_session("branch", "sync", "--finish") == 0
        return commit_of(self.side)

    def stored(self):
        """The (replaced, pushed) tips FLOW's git config stores."""
        record = branch_record(self.git, FLOW)
        return record.replaced_tip, record.pushed_tip

    def approve_again(self):
        """PR #12 approved again at the head it has now."""
        self.seed.pr_comment(12, "ann", iso(NOW), record_text(self.pr_tip()))


@pytest.fixture
def t(template, tmp_path, seed, proc, claude_bin, monkeypatch):
    # The tick enters the main checkout: the case's directory is restored
    # after it.
    monkeypatch.chdir(tmp_path)
    return SyncQueue(template, tmp_path / "repos", seed, proc, claude_bin)


def assert_approval_stands(t, tip):
    """PR #12's one comment is its record, of the head <tip>, and issue #7 is
    untouched, its claim released."""
    assert t.seed.pr_comments_of(12) == [record_text(tip)]
    assert t.seed.pr_labels_of(12) == [LABEL]
    assert_untouched(t)


def assert_withdrawn(t):
    """PR #12's approval is withdrawn, its issue not stopped, the PR not
    merged."""
    assert t.seed.pr_labels_of(12) == []
    assert "merge approval is withdrawn" in t.seed.pr_comments_of(12)[-1]
    assert (t.seed.comments_of(7), t.merged(12)) == ([], [False])


# --- a clean sync -----------------------------------------------------------------


@pytest.mark.parametrize("auto_sync", ["true", "false"])
def test_a_pr_behind_its_base_is_synced_with_no_session_and_merged_on_the_next_tick(
        t, capsys, auto_sync):
    t.set("auto-sync", auto_sync)

    assert t.tick() == 0
    pushed = t.pr_tip()
    assert t.holds(t.main_tip) and t.holds(t.approved_tip)
    assert t.stored() == (t.approved_tip, pushed)
    assert base_sha_of(t.root, FLOW) == t.main_tip
    assert_approval_stands(t, pushed)
    assert (t.merged(12), t.children.calls) == ([False], [])
    assert capsys.readouterr() == ("PR #12: synced with main, its head now %s\n" % pushed, "")

    assert t.tick() == 0
    assert (t.merged(12), t.children.calls) == ([True], [])


def test_a_pr_just_synced_is_looked_at_at_its_new_head_and_merged_once_green(t, capsys):
    t.seed.checks(12, "all", "pending")
    assert t.tick() == 0
    pushed = t.pr_tip()

    class LookedAt(OriginGh):
        """A GitHub no queue part may ask for the approved PRs."""

        def prs_open_labelled(self, label):
            raise AssertionError("a queue part ran")

    assert t.tick("--queue", gh_class=LookedAt) == 0

    t.seed.checks(12, "all", "green")
    capsys.readouterr()
    assert t.tick("--queue") == 0
    assert capsys.readouterr() == ("PR #12: merged into main at %s\n" % pushed, "")


def test_a_base_that_moved_before_a_look_has_the_pr_synced_and_looked_at_again(t):
    t.seed.checks(12, "all", "pending")
    assert t.tick() == 0
    later = t.advance("later.txt", "later\n")
    t.seed.checks(12, "all", "green")

    assert t.tick("--queue") == 0
    assert (t.merged(12), t.holds(later)) == ([False], True)

    assert t.tick("--queue") == 0
    assert t.merged(12) == [True]


def test_a_pr_whose_approval_is_withdrawn_as_its_step_begins_is_not_synced(t, monkeypatch):
    before_first_call(monkeypatch, OriginGh, "claim_create", lambda: t.seed.pr_labels(12))
    assert t.tick() == 0
    assert (t.pr_tip(), t.seed.claim_held(7)) == (t.approved_tip, False)


def test_a_base_that_moves_after_ci_passed_leads_to_another_sync_not_a_merge(t):
    assert t.tick() == 0
    later = t.advance("later.txt", "later\n")

    assert t.tick() == 0
    assert t.merged(12) == [False]
    assert t.holds(later)
    assert_approval_stands(t, t.pr_tip())


def test_a_sync_with_nothing_to_push_leaves_the_stored_tips_and_the_record(t, capsys):
    assert t.tick() == 0
    pushed, stored = t.pr_tip(), t.stored()
    capsys.readouterr()

    class LateGh(OriginGh):
        """A GitHub on which the PR's comparison with the base is served
        late."""

        def commits_compared(self, base, head):
            return Comparison(False, [])

    assert t.tick(gh_class=LateGh) == 0
    assert (t.pr_tip(), t.stored()) == (pushed, stored)
    assert_approval_stands(t, pushed)
    assert capsys.readouterr().err == (
        "orch: PR #12: not synced with main: its side checkout had nothing to push, though GitHub"
        " says the PR lacks `main`'s tip - the next tick tries again\n")


# --- the turn across several PRs --------------------------------------------------

# The issues and PRs of 2026-12-25, in the order they were approved.
FIRST = SideFlow(6654, 6740, "first")
LATER = (SideFlow(6638, 6709, "later"), SideFlow(6349, 6678, "last"))


@pytest.fixture(scope="module")
def three_flows(tmp_path_factory):
    """The Template with the flows FIRST and LATER, built once and never
    changed after."""
    return repositories(tmp_path_factory.mktemp("merge-turn"), FIRST, *LATER)


class TurnQueue(SyncRepos):
    """The repositories of three_flows, a PR approved where a case says so."""

    flows = (FIRST, *LATER)


@pytest.fixture
def turns(three_flows, tmp_path, seed, proc, claude_bin, monkeypatch):
    # The tick enters the main checkout: the case's directory is restored
    # after it.
    monkeypatch.chdir(tmp_path)
    return TurnQueue(three_flows, tmp_path / "repos", seed, proc, claude_bin)


def test_a_pr_just_synced_is_merged_first_though_older_issues_prs_are_approved_meanwhile(turns):
    turns.approved(FIRST)
    assert turns.tick() == 0
    assert turns.holds(turns.main_tip, turns.pr_tip(FIRST))

    turns.seed.checks(FIRST.pr, "all", "pending")
    unsynced = [turns.pr_tip(flow) for flow in LATER]
    for flow in LATER:
        turns.approved(flow)
        assert turns.tick() == 0
        assert [turns.pr_tip(later) for later in LATER] == unsynced

    turns.seed.checks(FIRST.pr, "all", "green")
    assert turns.tick() == 0
    assert [turns.merged(flow.pr) for flow in turns.flows] == [[True], [False], [False]]


# --- a merge batch on a real origin -----------------------------------------------


class BatchGh(OriginGh):
    """The OriginGh on which each PR opened from a batch branch has that branch's
    tip as head, green and mergeable."""

    def pr_create(self, base, head, title, body, *how):
        number = super().pr_create(base, head, title, body, *how)
        self.seed.pr_head(number, tip_of(self.origin, head))
        self.seed.checks(number, "all", "green")
        self.seed.pr_mergeable(number, "MERGEABLE")
        return number


def test_a_batch_branch_holds_each_approved_head_and_goes_once_its_pr_is_merged(turns):
    turns.set("merge-batch", "20")
    heads = [turns.pr_tip(flow) for flow in turns.flows]
    for flow in turns.flows:
        turns.approved(flow)
    where = run_git(turns.root, "status", "--porcelain=v2", "--branch")

    assert turns.tick(gh_class=BatchGh) == 0
    [batch] = [n for n in turns.seed.pr_numbers() if turns.seed.pr_head_of(n) == "orch-batch/main"]
    commit = tip_of(turns.origin, "orch-batch/main")
    assert all(turns.holds(sha, commit) for sha in [turns.main_tip, *heads])

    assert turns.tick(gh_class=BatchGh) == 0
    assert turns.merged(batch) == [True]
    assert git_of(turns.origin, "for-each-ref", "refs/heads/orch-batch", "refs/orch") == ""
    assert [turns.pr_tip(flow) for flow in turns.flows] == heads
    assert run_git(turns.root, "status", "--porcelain=v2", "--branch") == where


def test_a_batch_branch_left_over_is_deleted_from_origin_once_its_commit_is_in_the_base(turns):
    run_git(turns.origin, "branch", "orch-batch/main", "main")
    run_git(turns.origin, "branch", "orch-batch/release/1", turns.pr_tip(FIRST))
    turns.clock = lambda: int(run_git(turns.origin, "log", "-1", "--format=%ct",
                                      "orch-batch/release/1"))

    assert turns.tick(gh_class=BatchGh) == 0
    assert git_of(turns.origin, "for-each-ref", "--format=%(refname)",
                  "refs/heads/orch-batch") == "refs/heads/orch-batch/release/1"


def test_a_pr_whose_conflict_a_session_resolved_joins_a_batch_with_no_further_sync(turns):
    turns.set("merge-batch", "20")
    side = turns.root / FIRST.side
    committed(side, {"own.txt": "ours\n"}, "own")
    run_git(side, "push", "-q")
    theirs = turns.advance("own.txt", "theirs\n")
    turns.approved(FIRST)

    assert turns.tick(gh_class=BatchGh) == 0
    assert (turns.labels(FIRST.issue), turns.children.runs()) == (
        ["orch:done", "orch:running", "orch:sync"], [str(FIRST.issue)])

    assert turns.as_session("branch", "sync", flow=FIRST) == branch.SYNC_CONFLICT
    committed(side, {"own.txt": "both\n"}, "resolved")
    assert turns.as_session("branch", "sync", "--finish", flow=FIRST) == 0
    assert turns.as_session("autopilot", "sync-finish", flow=FIRST) == 0
    turns.session_exits()
    resolved = turns.pr_tip(FIRST)
    assert turns.holds(theirs, resolved)

    turns.approved(LATER[0])
    assert turns.tick(gh_class=BatchGh) == 0
    assert turns.pr_tip(FIRST) == resolved
    assert turns.holds(resolved, tip_of(turns.origin, "orch-batch/main"))


def test_a_pr_the_queue_has_just_synced_is_finished_before_any_batch(turns):
    turns.set("merge-batch", "20")
    turns.approved(FIRST)
    assert turns.tick(gh_class=BatchGh) == 0
    assert turns.kept("merge-wait") == ["%d-%s" % (FIRST.pr, turns.pr_tip(FIRST))]

    for flow in LATER:
        turns.approved(flow)
    assert turns.tick(gh_class=BatchGh) == 0
    assert [turns.merged(flow.pr) for flow in turns.flows] == [[True], [False], [False]]
    assert len(turns.seed.pr_numbers()) == 3


def test_a_suspect_the_queue_syncs_in_its_turn_alone_stays_one_until_it_fails(turns):
    turns.set("merge-batch", "20")

    class FailingGh(BatchGh):
        """The BatchGh on which the checks of each batch PR fail, outside Actions."""

        def pr_create(self, *what):
            number = super().pr_create(*what)
            self.seed.checks(number, "all", "failing")
            self.seed.commit_checks(self.pr_url_head(number)[1],
                                    SeededCheck("fail", "build", attempt=""))
            return number

    def batches():
        return [n for n in turns.seed.pr_numbers()
                if (turns.seed.pr_head_of(n) or "").startswith("orch-batch")]

    last, later, first = sorted(turns.flows)
    for flow in turns.flows:
        turns.approved(flow)
    for _ in range(3):
        assert turns.tick(gh_class=FailingGh) == 0
    assert turns.holds(turns.main_tip, turns.pr_tip(last))
    assert not turns.holds(turns.main_tip, turns.pr_tip(later))

    # Pending at the head the sync pushed, it keeps the turn and the others wait.
    turns.seed.checks(last.pr, "all", "pending")
    assert turns.tick(gh_class=FailingGh) == 0
    assert len(batches()) == 1
    turns.seed.checks(last.pr, "all", "failing")
    assert turns.tick(gh_class=FailingGh) == 0
    assert turns.labels(last.issue) == ["needs-human", "orch:done"]

    # It was at fault, so the others are no suspects any more.
    assert turns.tick(gh_class=FailingGh) == 0
    assert len(batches()) == 2
    held = tip_of(turns.origin, "orch-batch/main")
    assert all(turns.holds(turns.pr_tip(flow), held) for flow in (later, first))


# --- whose commits a sync extends the approval over -------------------------------


def test_a_push_landing_after_the_sync_s_own_leaves_the_record_at_the_tip_pushed(t):
    theirs = []

    class LateGh(OriginGh):
        """A GitHub on which somebody pushes just before the record is
        edited."""

        def pr_comment_edit(self, url, body):
            theirs.append(t.advance("theirs.txt", "theirs\n", FLOW))
            super().pr_comment_edit(url, body)

    assert t.tick(gh_class=LateGh) == 0
    assert t.seed.pr_comments_of(12) == [record_text(t.stored()[1])]
    assert t.pr_tip() == theirs[0]

    assert t.tick() == 0
    assert_withdrawn(t)


def taking_in(t, push=None):
    """One tick whose sync takes in a commit nobody approved, pushed just
    before the sync's own push, a later push going through <push>, a push
    hook, when given."""
    moves = [lambda: t.advance("theirs.txt", "theirs\n", FLOW)]

    def moved_then_pushed(land):
        if moves:
            moves.pop()()
        elif push is not None:
            return push(land)
        return land()

    assert t.tick(push_through=moved_then_pushed) == 0


def test_a_sync_that_takes_in_an_unapproved_commit_leaves_the_record_and_ends_in_a_withdrawal(t):
    taking_in(t)
    assert t.holds(t.main_tip)
    assert t.seed.pr_comments_of(12) == [record_text(t.approved_tip)]

    assert t.tick() == 0
    assert_withdrawn(t)


def test_a_commit_an_earlier_call_took_in_and_failed_to_push_is_not_covered_either(t):
    taking_in(t, push=unanswered_push(lands=False))
    # The PR branch is at the unapproved commit; its listing still says the
    # approved one, so the next tick syncs before it can withdraw.
    assert t.tick(gh_class=late(t.approved_tip)) == 0
    assert t.holds(t.main_tip)
    assert t.seed.pr_comments_of(12) == [record_text(t.approved_tip)]

    assert t.tick() == 0
    assert_withdrawn(t)


def test_a_fix_pushed_and_approved_again_is_taken_in_keeps_its_approval_and_is_merged(t):
    fix = t.advance("fix.txt", "fix\n", FLOW)
    t.approve_again()

    assert t.tick() == 0
    pushed = t.pr_tip()
    assert t.holds(fix) and t.holds(t.main_tip)
    assert t.seed.pr_comments_of(12) == [record_text(t.approved_tip), record_text(pushed)]

    assert t.tick() == 0
    assert t.merged(12) == [True]


# --- the record that cannot be edited ---------------------------------------------


@pytest.mark.parametrize("operation", ["adapter_pr_comment_edit", "adapter_pr_label_added"],
                         ids=["the edit", "the read before it"])
def test_a_record_that_cannot_be_edited_is_warned_of_and_ends_in_a_withdrawal(
        t, capsys, operation):
    if operation == "adapter_pr_label_added":
        # The read just before the sync goes through first.
        t.seed.fail_times_after(operation, 1, 1, "HTTP 502")
    else:
        t.seed.fail_times(operation, 1, "HTTP 502")

    assert t.tick() == 0
    assert capsys.readouterr().err == (
        "orch: PR #12: could not move its approval record to the synced head: HTTP 502 - the"
        " approval will be withdrawn\n")
    assert (t.seed.claim_held(7), t.labels(7)) == (False, ["orch:done"])

    assert t.tick() == 0
    assert_withdrawn(t)


def test_a_tick_that_dies_between_its_push_and_the_edit_ends_in_a_withdrawal(t):
    class DyingGh(OriginGh):
        """A GitHub on which the tick dies as it edits the record."""

        def pr_comment_edit(self, url, body):
            raise RuntimeError("killed")

    with pytest.raises(RuntimeError):
        t.tick(gh_class=DyingGh)
    assert t.stored() == (t.approved_tip, t.pr_tip())
    assert t.seed.claim_held(7)
    t.over(7)

    assert t.tick() == 0
    assert_withdrawn(t)
    assert (t.labels(7), t.seed.claim_held(7)) == (["orch:done"], False)


# --- origin not reached -----------------------------------------------------------


def test_a_push_with_no_answer_that_landed_keeps_the_approval(t):
    assert t.tick(push_through=unanswered_push(lands=True)) == 0
    assert t.holds(t.main_tip)
    assert_approval_stands(t, t.pr_tip())


UNANSWERED = ("`could not push %s - the merge and base SHA are recorded; rerun orch.sh branch sync"
              " to push: %s`" % (FLOW, CUT_OFF))
NOT_REACHED = "for an hour it could not be synced with `main`; the last reason: " + UNANSWERED


def tick_unreached(t, seconds=0):
    """A tick <seconds> past NOW whose push does not reach origin."""
    t.after(seconds)
    assert t.tick(push_through=unanswered_push(lands=False)) == 0


def test_a_push_that_did_not_land_is_made_by_a_later_tick(t, capsys):
    assert t.tick(push_through=unanswered_push(lands=False)) == 0
    assert t.pr_tip() == t.approved_tip
    assert_approval_stands(t, t.approved_tip)
    assert capsys.readouterr().err == (
        "orch: PR #12: not synced with main: %s - the next tick tries again\n" % UNANSWERED)

    t.after(HOUR - 1)
    assert t.tick() == 0
    assert t.holds(t.main_tip)
    assert_approval_stands(t, t.pr_tip())


def test_an_hour_of_syncs_not_reaching_origin_sets_the_pr_aside_with_the_last_reason(t):
    assert t.tick(push_through=unanswered_push(lands=False)) == 0
    t.after(HOUR - 1)
    assert t.tick(push_through=unanswered_push(lands=False)) == 0
    assert t.seed.comments_of(7) == []
    t.after(HOUR)
    assert t.tick(push_through=unanswered_push(lands=False)) == 0

    assert_set_aside(t, "for an hour it could not be synced with `main`; the last reason: "
                     + UNANSWERED)

    # Tried again, it has a fresh hour.
    t.seed.labels(7, "orch:done")
    assert t.tick(push_through=unanswered_push(lands=False)) == 0
    assert len(t.seed.comments_of(7)) == 1


def base_failing_for_a_tick(t):
    t.ran(t.main_tip, "fail")
    assert t.tick() == 0
    t.ran(t.main_tip, "pass")


@pytest.mark.parametrize("between", [base_failing_for_a_tick, lambda t: None],
                         ids=["a failing base", "no tick"])
def test_a_failed_sync_over_an_hour_after_the_last_one_leaves_the_pr_to_the_next_tick(
        t, capsys, between):
    tick_unreached(t)
    t.after(HOUR // 2)
    between(t)
    capsys.readouterr()

    tick_unreached(t, HOUR + 1)
    assert_approval_stands(t, t.approved_tip)
    assert capsys.readouterr().err == (
        "orch: PR #12: not synced with main: %s - the next tick tries again\n" % UNANSWERED)

    assert t.tick() == 0
    assert t.holds(t.main_tip)


def fetched_from_a_missing_fork(t):
    """FLOW is fetched from a remote that does not exist, from now on."""
    run_git(t.root, "remote", "add", "fork", str(t.origin) + ".missing")
    run_git(t.root, "config", "branch.%s.remote" % FLOW, "fork")


NOT_FETCHED = "`could not fetch %s from fork - nothing was synced`" % FLOW


def test_an_hour_of_failed_syncs_after_such_a_gap_sets_the_pr_aside_with_the_last_reason(t):
    for seconds in (0, HOUR + 1, 2 * HOUR):
        tick_unreached(t, seconds)
        assert_approval_stands(t, t.approved_tip)

    fetched_from_a_missing_fork(t)
    t.after(2 * HOUR + 1)
    assert t.tick() == 0
    assert_set_aside(t, "for an hour it could not be synced with `main`; the last reason: "
                     + NOT_FETCHED)


def test_two_failed_syncs_exactly_an_hour_apart_set_the_pr_aside(t):
    tick_unreached(t)
    tick_unreached(t, HOUR)
    assert_set_aside(t, NOT_REACHED)


def stop_left_unfinished(t, tick):
    """The stop a <tick> makes on issue #7 fails at its first write, and its
    claim, left held, is deleted by hand."""
    t.seed.fail_times("adapter_issue_relabel", 1, "HTTP 502")
    tick(t)
    assert t.seed.claim_held(7)
    t.gh.claim_delete(7)


def test_a_stop_left_unfinished_at_the_limit_is_made_at_the_next_failed_sync(t):
    tick_unreached(t)
    stop_left_unfinished(t, lambda t: tick_unreached(t, HOUR))
    assert_approval_stands(t, t.approved_tip)

    tick_unreached(t, HOUR + 60)
    assert_set_aside(t, NOT_REACHED)


@pytest.mark.parametrize("text", [
    None, "", "%d\n" % NOW, "soon later\n", "%d %d\n" % (NOW, NOW + 9 * HOUR),
    "%d %d\n" % (NOW + HOUR // 2, NOW + HOUR // 4),
], ids=["lost", "empty", "one epoch", "no epoch", "dated in the future",
        "its latest failure before its first"])
def test_a_damaged_wait_file_of_syncs_only_starts_the_hour_again(t, text):
    tick_unreached(t)
    [name] = t.kept("merge-wait")
    os.remove(t.path("merge-wait", name))
    if text is not None:
        t.put("merge-wait/" + name, text)

    for seconds in (HOUR, 2 * HOUR - 1):
        tick_unreached(t, seconds)
        assert_approval_stands(t, t.approved_tip)
    tick_unreached(t, 2 * HOUR)
    assert_set_aside(t, NOT_REACHED)


def test_a_failed_fetch_of_the_branch_is_retried_too(t, capsys):
    fetched_from_a_missing_fork(t)

    assert t.tick() == 0
    assert capsys.readouterr().err.endswith(
        "orch: PR #12: not synced with main: %s - the next tick tries again\n" % NOT_FETCHED)
    assert_approval_stands(t, t.approved_tip)


# --- what the status file says of it -----------------------------------------------


@pytest.mark.parametrize("change, push, state", [
    (lambda t: None, None, "ci"),
    (lambda t: None, unanswered_push(lands=False), "syncing"),
    (lambda t: conflicting(t), None, "conflict"),
], ids=["synced", "left to a later tick", "a conflict"])
def test_the_status_file_tells_what_a_sync_leaves_its_pr_in(t, change, push, state):
    t.set("merge-batch", "1")
    change(t)

    assert t.tick(push_through=push) == 0
    [work] = status(t)["merge_queue"]["work"]
    assert (work["state"], [pr["pr"] for pr in work["prs"]]) == (state, [12])


def test_the_status_file_tells_of_the_session_the_tick_starts_on_a_conflict_and_of_its_end(t):
    t.set("merge-batch", "20")

    conflicting(t)

    assert t.tick() == 0
    [waiting] = status(t)["merge_queue"]["approved"]
    assert waiting["reason"] == "conflict-in-session"

    assert t.as_session("branch", "sync") == branch.SYNC_CONFLICT
    committed(t.side, {"work.txt": "both\n"}, "resolved")
    assert t.as_session("branch", "sync", "--finish") == 0
    assert t.tick() == 0
    [waiting] = status(t)["merge_queue"]["approved"]
    assert waiting["reason"] is None


# --- a conflict --------------------------------------------------------------------


def conflicting(t):
    """A commit on origin's main that conflicts with the PR's: its SHA."""
    return t.advance("work.txt", "theirs\n")


@pytest.mark.parametrize("auto_sync", ["true", "false"])
def test_a_conflict_leaves_its_merge_in_progress_and_starts_a_sync_session_for_it(
        t, capsys, auto_sync):
    t.set("auto-sync", auto_sync)
    theirs = conflicting(t)

    assert t.tick() == 0
    assert (commit_of(t.side, "MERGE_HEAD"), t.pr_tip()) == (theirs, t.approved_tip)
    assert (t.labels(7), t.children.runs()) == (["orch:done", "orch:running", "orch:sync"], ["7"])
    assert capsys.readouterr() == (
        "PR #12: syncing it with main hit a conflict - filed a sync request on issue #7\n", "")

    # The queue waits for the session.
    assert t.tick() == 0
    assert t.children.runs() == ["7"]
    assert t.seed.pr_comments_of(12) == [record_text(t.approved_tip)]
    assert (t.seed.pr_labels_of(12), t.seed.comments_of(7)) == ([LABEL], [])


def test_a_sync_request_that_cannot_be_filed_is_filed_by_the_next_tick(t, capsys):
    theirs = conflicting(t)
    t.seed.fail_times("adapter_issue_relabel", 1, "HTTP 500")

    assert t.tick() == 0
    assert_approval_stands(t, t.approved_tip)
    assert commit_of(t.side, "MERGE_HEAD") == theirs
    assert capsys.readouterr() == ("", (
        "orch: PR #12: syncing it with main hit a conflict, but orch:sync could not be added to"
        " issue #7: HTTP 500 - the next tick tries again\n"))

    assert t.tick() == 0
    assert commit_of(t.side, "MERGE_HEAD") == theirs
    assert (t.labels(7), t.children.runs()) == (["orch:done", "orch:running", "orch:sync"], ["7"])


# --- the sync session's end ---------------------------------------------------------


def test_sync_finish_moves_the_record_to_the_tip_pushed_and_the_pr_is_merged(t, capsys):
    pushed = t.session_pushes()
    capsys.readouterr()

    # While the session runs, its push is nobody else's.
    assert t.tick() == 0
    assert (t.seed.pr_labels_of(12), t.seed.pr_comments_of(12)) == (
        [LABEL], [record_text(t.approved_tip)])

    assert (t.as_session("autopilot", "sync-finish"), capsys.readouterr()) == (0, ("", ""))
    assert t.pr_tip() == pushed
    assert_approval_stands(t, pushed)

    t.session_exits()
    assert t.tick() == 0
    assert t.merged(12) == [True]


MERGES = ("The PR is approved for merging: removing needs-human accepts the dropped intents and"
          " lets the watcher merge it.")
MAY_MERGE = ("It could not be told whether the PR is approved for merging. If it is, removing"
             " needs-human also lets the watcher merge it")
SYNCS_AGAIN = "Once the label is gone, the watcher files a new sync request by itself"


@pytest.fixture
def intents(tmp_path):
    return text_file(tmp_path, "dropped.txt", "- dropped thing\n")


def test_a_dropped_intent_stop_s_label_removed_accepts_the_drops_and_the_pr_is_merged(
        t, capsys, intents):
    pushed = t.session_pushes()
    capsys.readouterr()

    assert (t.as_session("autopilot", "sync-dropped", intents), capsys.readouterr()) == (
        0, ("", ""))
    [stop] = t.seed.comments_of(7)
    assert MERGES in stop and SYNCS_AGAIN not in stop
    assert t.seed.pr_comments_of(12) == [record_text(pushed)]
    assert (t.labels(7), t.seed.claim_held(7)) == (["needs-human", "orch:done"], False)

    t.session_exits()
    assert t.tick() == 0
    assert (t.merged(12), t.seed.pr_labels_of(12)) == ([False], [LABEL])

    assert t.as_session("autopilot", "resume", "7") == 0
    assert t.tick() == 0
    assert t.merged(12) == [True]


@pytest.mark.parametrize("operation, reason", [
    ("adapter_prs_open_labelled", "could not list the open PRs labelled orch:merge: HTTP 502"),
    ("adapter_pr_label_added",
     "could not move its approval record to the synced head: HTTP 502"),
    ("adapter_pr_comment_edit",
     "could not move its approval record to the synced head: HTTP 502"),
], ids=["the listing", "the approval", "the edit"])
@pytest.mark.parametrize("end", ["sync-finish", "sync-dropped"])
def test_a_sync_end_that_cannot_move_the_record_warns_ends_as_usual_and_leads_to_a_withdrawal(
        t, capsys, intents, end, operation, reason):
    t.session_pushes()
    capsys.readouterr()
    t.seed.fail_times(operation, 1, "HTTP 502")
    argv = [end] if end == "sync-finish" else [end, intents]

    assert (t.as_session("autopilot", *argv), capsys.readouterr()) == (0, ("", (
        "orch: the PR of issue #7: %s - an approval it has will be withdrawn\n" % reason)))
    assert t.seed.claim_held(7) is False
    stops = t.seed.comments_of(7)
    if end == "sync-dropped":
        assert MAY_MERGE in stops[0] and SYNCS_AGAIN in stops[0]
    assert t.labels(7) == (["orch:done"] if end == "sync-finish" else ["needs-human", "orch:done"])

    t.session_exits()
    assert t.tick() == 0
    assert t.seed.pr_labels_of(12) == []
    assert "merge approval is withdrawn" in t.seed.pr_comments_of(12)[-1]
    assert (t.seed.comments_of(7), t.merged(12)) == (stops, [False])


def test_a_push_landing_before_sync_finish_leaves_the_record_at_the_tip_the_session_pushed(t):
    pushed = t.session_pushes()
    t.advance("theirs.txt", "theirs\n", FLOW)

    assert t.as_session("autopilot", "sync-finish") == 0
    assert t.seed.pr_comments_of(12) == [record_text(pushed)]

    t.session_exits()
    assert t.tick() == 0
    assert_withdrawn(t)


def test_a_session_that_took_in_an_unapproved_commit_leaves_the_record_alone(t, capsys):
    conflicting(t)
    assert t.tick() == 0
    theirs = t.advance("theirs.txt", "theirs\n", FLOW)
    committed(t.side, {"work.txt": "both\n"}, "resolved")
    assert t.as_session("branch", "sync", "--finish") == 0
    assert t.holds(theirs)
    capsys.readouterr()

    assert (t.as_session("autopilot", "sync-finish"), capsys.readouterr()) == (0, ("", ""))
    assert_approval_stands(t, t.approved_tip)

    t.session_exits()
    assert t.tick() == 0
    assert_withdrawn(t)


def test_a_session_that_pushes_and_then_fails_is_stopped_and_then_loses_the_approval(t):
    t.session_pushes()

    assert t.as_session("autopilot", "sync-fail", "the comment could not be posted") == 0
    [stop] = t.seed.comments_of(7)
    assert "Autopilot failed in the sync: the comment could not be posted" in stop
    assert t.seed.pr_comments_of(12) == [record_text(t.approved_tip)]

    t.session_exits()
    assert t.tick() == 0
    assert t.seed.pr_labels_of(12) == []
    assert "merge approval is withdrawn" in t.seed.pr_comments_of(12)[-1]
    assert t.labels(7) == ["needs-human", "orch:done", "orch:sync"]
    assert (t.seed.comments_of(7), t.merged(12)) == ([stop], [False])


def test_a_session_that_pushes_and_then_dies_is_stopped_and_then_loses_the_approval(t):
    t.session_pushes()
    t.session_exits()

    assert t.tick() == 0
    [stop] = t.seed.comments_of(7)
    assert "is gone and the claim was never released" in stop
    assert t.seed.pr_labels_of(12) == []
    assert "merge approval is withdrawn" in t.seed.pr_comments_of(12)[-1]
    assert (t.labels(7), t.seed.claim_held(7)) == (["needs-human", "orch:done", "orch:sync"], False)


# --- a refused sync ---------------------------------------------------------------


def refused(key):
    """A git config that takes no pushed tip, which refuses the sync."""
    return GitFailure(255, "error: no space\n") if key.endswith("-pushed-tip") else None


def refused_for_a_tick(t):
    """A tick whose sync is refused."""
    assert t.tick(config_set_through=refused) == 0


def test_tips_that_cannot_be_stored_leave_nothing_pushed_and_set_the_pr_aside(t):
    refused_for_a_tick(t)
    assert_set_aside(t, "it could not be synced with `main`: `error: no space`")
    assert t.pr_tip() == t.approved_tip


def rewritten(t):
    """FLOW rewritten on origin: its new tip."""
    run_git(t.pusher, "checkout", "-q", "-B", "rewrite", "refs/remotes/origin/" + FLOW + "^")
    new = committed(t.pusher, {"other.txt": "other\n"}, "rewritten")
    run_git(t.pusher, "push", "-q", "--force", "origin", "HEAD:refs/heads/" + FLOW)
    return new


def test_a_re_approved_pr_whose_branch_was_rewritten_is_set_aside_with_the_sync_s_reason(t):
    new = rewritten(t)
    t.approve_again()

    assert t.tick() == 0
    [stop] = t.seed.comments_of(7)
    assert stop.startswith(stop_text("it could not be synced with `main`: `origin/%s was rewritten:"
                                     " it is at %s and no longer holds %s"
                                     % (FLOW, new, t.approved_tip)).split("\n\nThe issue")[0])
    assert (t.labels(7), t.pr_tip()) == (["needs-human", "orch:done"], new)


def test_a_refused_sync_of_a_pr_whose_head_moved_meanwhile_is_left_to_the_withdrawal(t):
    # The base sync itself goes through; every push after it finds a new move.
    moves = [lambda n=n: t.advance("move%d.txt" % n, "x\n", FLOW) for n in range(4)]

    def moved_then_pushed(land):
        moves.pop()()
        return land()

    assert t.tick(push_through=moved_then_pushed) == 0
    assert moves == []
    assert_untouched(t)

    assert t.tick() == 0
    assert_withdrawn(t)


# --- a side checkout that cannot be synced ----------------------------------------


def test_a_pr_retargeted_on_github_is_set_aside_before_any_sync_naming_both_bases(t):
    run_git(t.pusher, "push", "-q", "origin", "refs/remotes/origin/main:refs/heads/uat")
    t.advance("uat.txt", "uat\n", "uat")
    t.approved(WIDGET._replace(base="uat"))
    before = commit_of(t.side)

    assert t.tick() == 0
    assert_set_aside(t, "its base on GitHub is `uat`, but the flow in its side checkout `%s`"
                     " records `main`" % t.side)
    assert (commit_of(t.side), t.pr_tip()) == (before, t.approved_tip)


def test_a_side_checkout_on_another_branch_than_the_pr_s_is_set_aside_before_any_sync(t):
    other = "orch/7-widget-r2"
    run_git(t.side, "checkout", "-q", "--no-track", "-b", other)
    record_base(t.root, other, "main")

    assert t.tick() == 0
    assert_set_aside(t, "its branch is `%s`, but its side checkout `%s` is on `%s`"
                     % (FLOW, t.side, other))
    assert t.pr_tip() == t.approved_tip


def test_a_wait_file_of_syncs_goes_once_the_sync_lands(t):
    assert t.tick(push_through=unanswered_push(lands=False)) == 0
    assert t.kept("merge-wait") != []

    assert t.tick() == 0
    t.seed.checks(12, "all", "pending")
    assert t.tick() == 0
    assert t.kept("merge-wait") == ["12-" + t.pr_tip()]
