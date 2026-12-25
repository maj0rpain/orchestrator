"""`orch.sh autopilot tick`'s recovery sync: the tick syncing the failing PR of
a flow at orch:done once its base branch is not failing - which PRs it syncs
and which it leaves, at most one per base branch a tick, and what a sync that
does not push leaves behind - run in-process through autopilot.run on the real
temporary repositories of test_autopilot_merge_sync.py, against the gh fake on
a tmp_path store. Each case asserts the tips on origin, the labels, comments
and claims left, and the tick's messages."""
from __future__ import annotations

import pytest

from conftest import base_sha_of, commit_of, run_git
from test_autopilot_merge import LABEL, record_text
from test_autopilot_merge_sync import (NOON, UNANSWERED, WIDGET, OriginGh, SideFlow, SyncRepos,
                                       repositories, rewritten, unreached)
from test_review_base_ci import check

GADGET = SideFlow(8, 13, "gadget")
GIZMO = SideFlow(9, 14, "gizmo", base="uat")


@pytest.fixture(scope="module")
def template(tmp_path_factory):
    """The repositories with three flows, two on main and one on uat, built
    once for the module and never changed after."""
    built = repositories(tmp_path_factory.mktemp("recovery-sync"), WIDGET, GADGET, GIZMO)
    run_git(built.base / "pusher", "push", "-q", "origin",
            "refs/remotes/origin/main:refs/heads/uat")
    return built


class Recovery(SyncRepos):
    """The repositories with PRs that fail their checks, their bases' CI
    green or none at all."""

    def failing(self, *flows):
        """The PR of each of <flows> is open and fails."""
        self.flows = flows
        for flow in flows:
            self.seed.issue(flow.issue, "open", "orch:done")
            self.seed.pr(flow.pr, "open", flow.branch, flow.base)
            self.seed.pr_mergeable(flow.pr, "MERGEABLE")
            self.fails(flow)

    def fails(self, flow=WIDGET, minute=10):
        """The checks of <flow>'s PR, triggered at <minute> on the head it has
        now, failed."""
        self.seed.checks(flow.pr, "all", "failing")
        self.seed.commit_checks(self.pr_tip(flow), check("fail", "build", minute))

    def ran(self, commit, bucket, minute=0):
        """The check of the base commit <commit>, triggered at <minute>, came
        to <bucket>."""
        self.seed.commit_checks(commit, check(bucket, "build", minute))

    def merged_by_hand(self, flow=WIDGET):
        """Somebody merges main's tip into <flow>'s branch and pushes it."""
        run_git(self.pusher, "fetch", "-q", "origin")
        run_git(self.pusher, "checkout", "-q", "-B", "by-hand",
                "refs/remotes/origin/" + flow.branch)
        run_git(self.pusher, "merge", "-q", "--no-ff", "--no-edit", "refs/remotes/origin/main")
        self.pushed(flow)

    def pushed(self, flow=WIDGET):
        """The pusher clone's HEAD is pushed to <flow>'s branch, its PR's head
        ref on origin with it, as GitHub keeps one."""
        run_git(self.pusher, "push", "-q", "--force", "origin", "HEAD:refs/heads/" + flow.branch,
                "HEAD:refs/pull/%d/head" % flow.pr)


@pytest.fixture
def t(template, tmp_path, seed, proc, claude_bin, monkeypatch):
    # The tick enters the main checkout: the case's directory is restored
    # after it.
    monkeypatch.chdir(tmp_path)
    return Recovery(template, tmp_path / "repos", seed, proc, claude_bin)


def assert_untouched(t, flow=WIDGET):
    """The issue of <flow> has no stop and no new label, and no claim is held
    on it."""
    assert (t.labels(flow.issue), t.seed.comments_of(flow.issue),
            t.seed.claim_held(flow.issue)) == (["orch:done"], [], False)


def changing(t, change):
    """An OriginGh on which <change> runs as the tick takes its first
    claim."""
    changes = [change]

    class Changing(OriginGh):
        def claim_create(self, *claim):
            if changes:
                changes.pop()(t)
            return super().claim_create(*claim)
    return Changing


# --- a clean sync -----------------------------------------------------------------


def test_a_failing_pr_not_synced_yet_is_synced_with_no_session(t, capsys):
    t.failing(WIDGET)
    t.ran(t.main_tip, "pass")
    before = t.pr_tip()

    assert t.tick() == 0
    assert t.holds(t.main_tip) and t.holds(before)
    assert base_sha_of(t.root, WIDGET.branch) == t.main_tip
    assert_untouched(t)
    assert (t.seed.pr_comments_of(12), t.children.calls) == ([], [])
    assert capsys.readouterr() == ("PR #12: synced with main, its head now %s\n" % t.pr_tip(), "")


def test_a_pr_synced_with_a_failing_base_commit_is_synced_again_once_the_base_is_green(t):
    t.failing(WIDGET)
    assert t.tick() == 0
    synced = t.pr_tip()
    assert t.holds(t.main_tip)

    # The base commit it took in turns out broken.
    t.ran(t.main_tip, "fail")
    t.fails()
    assert t.tick() == 0
    assert t.pr_tip() == synced

    fixed = t.advance("fixed.txt", "fixed\n")
    t.ran(fixed, "pass", 20)
    assert t.tick() == 0
    assert t.holds(fixed) and t.holds(synced)
    assert_untouched(t)
    assert t.children.calls == []


def test_a_pr_with_the_tip_tested_with_a_failing_commit_is_synced_once_the_base_has_a_newer_one(
        t, capsys):
    t.failing(WIDGET)
    newer = t.advance("newer.txt", "newer\n")
    assert t.tick() == 0
    synced = t.pr_tip()
    assert t.holds(newer)
    t.fails(minute=10)
    t.ran(t.main_tip, "fail", 0)
    t.ran(newer, "pass", 20)
    capsys.readouterr()

    assert t.tick() == 0
    assert t.pr_tip() == synced
    assert_untouched(t)
    assert capsys.readouterr() == ("", (
        "orch: PR #12: its checks fail, as those of the base commit %s do, and it waits for a"
        " commit of main newer than %s, which it has\n" % (t.main_tip, newer)))

    newest = t.advance("newest.txt", "newest\n")
    t.ran(newest, "pass", 30)
    assert t.tick() == 0
    assert t.holds(newest)


def test_a_head_that_is_somebody_else_s_merge_of_the_base_is_not_synced_but_stopped(t):
    t.merged_by_hand()
    t.failing(WIDGET)
    t.ran(t.main_tip, "pass")
    t.ran(t.advance("newer.txt", "newer\n"), "pass", 20)
    by_hand = t.pr_tip()

    assert t.tick() == 0
    assert t.pr_tip() == by_hand
    [stop] = t.seed.comments_of(7)
    assert "It was tested with the base commit %s, which passed its own CI." % t.main_tip in stop


def test_on_a_base_with_no_ci_a_failing_pr_gets_one_sync_and_then_the_ci_stop(t):
    t.failing(WIDGET)
    assert t.tick() == 0
    synced = t.pr_tip()
    assert t.holds(t.main_tip)
    assert_untouched(t)

    t.advance("newer.txt", "newer\n")
    t.fails()
    assert t.tick() == 0
    assert t.pr_tip() == synced
    [stop] = t.seed.comments_of(7)
    assert "It contains the base commit %s; the base branch runs no CI." % t.main_tip in stop
    assert (t.labels(7), t.seed.claim_held(7)) == (["needs-human", "orch:done"], False)


# --- a sync that does not push ----------------------------------------------------


def test_a_conflict_leaves_its_merge_in_progress_and_files_a_sync_request(t, capsys):
    t.full()
    t.failing(WIDGET)
    before, theirs = t.pr_tip(), t.advance("work.txt", "theirs\n")

    assert t.tick() == 0
    assert (commit_of(t.root / WIDGET.side, "MERGE_HEAD"), t.pr_tip()) == (theirs, before)
    assert (t.labels(7), t.seed.comments_of(7), t.seed.claim_held(7)) == (
        ["orch:done", "orch:sync"], [], False)
    assert capsys.readouterr() == (
        "PR #12: syncing it with main hit a conflict - filed a sync request on issue #7\n", "")


@pytest.mark.parametrize("mergeable", ["MERGEABLE", "CONFLICTING"])
def test_a_sync_request_that_cannot_be_filed_is_filed_by_the_next_tick(t, capsys, mergeable):
    t.full()
    t.failing(WIDGET)
    theirs = t.advance("work.txt", "theirs\n")
    t.seed.fail_times("adapter_issue_relabel", 1, "HTTP 500")

    assert t.tick() == 0
    assert_untouched(t)
    assert capsys.readouterr() == ("", (
        "orch: PR #12: syncing it with main hit a conflict, but orch:sync could not be added to"
        " issue #7: HTTP 500 - the next tick tries again\n"))

    # GitHub may not have computed the conflict yet.
    t.seed.pr_mergeable(12, mergeable)
    assert t.tick() == 0
    assert commit_of(t.root / WIDGET.side, "MERGE_HEAD") == theirs
    assert t.labels(7) == ["orch:done", "orch:sync"]


def test_a_push_that_does_not_reach_origin_is_warned_of_and_made_by_the_next_tick(t, capsys):
    t.failing(WIDGET)
    before = t.pr_tip()

    assert t.tick(push_through=staticmethod(unreached)) == 0
    assert t.pr_tip() == before
    assert_untouched(t)
    assert capsys.readouterr() == ("", (
        "orch: PR #12: not synced with main: %s - the next tick tries again\n" % UNANSWERED))

    assert t.tick() == 0
    assert t.holds(t.main_tip)


def test_a_sync_that_finds_nothing_to_push_is_warned_of(t, capsys):
    t.failing(WIDGET)
    behind = t.pr_tip()
    assert t.tick() == 0
    synced = t.pr_tip()
    capsys.readouterr()

    class LateGh(OriginGh):
        """A GitHub serving the PR's old head."""

        def _follow(self):
            self.seed.pr_head(12, behind)

    assert t.tick(gh_class=LateGh) == 0
    assert t.pr_tip() == synced
    assert_untouched(t)
    assert capsys.readouterr().err == (
        "orch: PR #12: not synced with main: its side checkout had nothing to push, though GitHub"
        " says the PR lacks main's tip - the next tick tries again\n")


def rewritten_on_origin(t):
    """FLOW rewritten on origin, its PR's head ref with it: its new tip."""
    new = rewritten(t)
    t.pushed()
    return new


def test_a_branch_rewritten_on_origin_is_never_pushed_over_only_warned_of_on_each_tick(t, capsys):
    before = t.pr_tip()
    new = rewritten_on_origin(t)
    t.failing(WIDGET)

    for _ in range(2):
        assert t.tick() == 0
        assert t.pr_tip() == new
        assert_untouched(t)
        [line] = capsys.readouterr().err.splitlines()
        assert line.startswith("orch: PR #12: it could not be synced with main: origin/%s was"
                               " rewritten: it is at %s and no longer holds %s"
                               % (WIDGET.branch, new, before))
        assert line.endswith(" - the next tick tries again")


# --- one a base branch a tick -------------------------------------------------------


def test_two_prs_on_one_base_are_synced_on_two_ticks_and_one_on_another_base_beside_them(t):
    t.failing(GADGET, WIDGET, GIZMO)
    gadget = t.pr_tip(GADGET)

    assert t.tick() == 0
    assert t.holds(t.main_tip, t.pr_tip(WIDGET)) and t.holds(t.main_tip, t.pr_tip(GIZMO))
    assert t.pr_tip(GADGET) == gadget
    assert_untouched(t, GADGET)

    t.seed.checks(12, "all", "pending")
    assert t.tick() == 0
    assert t.holds(t.main_tip, t.pr_tip(GADGET))


@pytest.mark.parametrize("arrange, git_through", [
    (lambda t: t.advance("work.txt", "theirs\n"), {}),
    (rewritten_on_origin, {}),
    (lambda t: None, {"push_through": staticmethod(unreached)}),
], ids=["conflicts", "is refused", "does not reach origin"])
def test_after_a_sync_that_does_not_push_the_next_pr_on_that_base_waits(t, arrange, git_through):
    t.full()
    arrange(t)
    t.failing(WIDGET, GADGET)
    before = t.pr_tip(GADGET)
    claims = []

    class Watched(OriginGh):
        def claim_create(self, n, *claim):
            claims.append(int(n))
            return super().claim_create(n, *claim)

    assert t.tick(gh_class=Watched, **git_through) == 0
    assert (claims, t.pr_tip(GADGET)) == ([7], before)
    assert commit_of(t.root / GADGET.side, "MERGE_HEAD") == ""
    assert_untouched(t, GADGET)


def waits_for_a_newer_base_commit(t):
    t.merged_by_hand()
    t.ran(t.first, "fail", 0)
    t.ran(t.main_tip, "pass", 20)


def gets_a_ci_stop(t):
    t.merged_by_hand()
    t.ran(t.main_tip, "pass", 0)


@pytest.mark.parametrize("arrange, gh_change", [
    (waits_for_a_newer_base_commit, None),
    (gets_a_ci_stop, None),
    (lambda t: t.claim(7, host="other-host", phase="ci"), None),
    (lambda t: t.wrapping(7), None),
    (lambda t: t.seed.fail_times("adapter_claim_create", 1, "HTTP 500 push"), None),
    (lambda t: None, lambda t: t.seed.pr_labels(12, LABEL)),
], ids=["waits", "gets a ci stop", "is claimed by another watcher", "has a session not exited",
        "has a claim that cannot be created", "is approved before its claim"])
def test_a_pr_passed_over_before_its_sync_begins_lets_the_next_one_be_synced(
        t, arrange, gh_change):
    arrange(t)
    t.failing(WIDGET, GADGET)
    before = t.pr_tip()
    gh_class = changing(t, gh_change) if gh_change else OriginGh

    assert t.tick(gh_class=gh_class) == 0
    assert t.pr_tip() == before
    assert t.holds(t.main_tip, t.pr_tip(GADGET))


# --- a pr left alone ----------------------------------------------------------------


@pytest.mark.parametrize("change", [
    lambda t: t.advance("theirs.txt", "theirs\n", WIDGET.branch),
    lambda t: t.seed.pr(12, "open", WIDGET.branch, "uat"),
    lambda t: t.seed.pr_labels(12, LABEL),
    lambda t: t.seed.labels(7, "orch:done", "needs-human"),
    lambda t: t.seed.labels(7, "orch:done", "orch:sync"),
], ids=["pushed to", "retargeted", "approved", "set to wait on the human", "asked for a sync"])
def test_a_pr_that_changed_before_the_claim_was_taken_is_not_synced(t, capsys, change):
    t.full()
    t.failing(WIDGET)
    side = commit_of(t.root / WIDGET.side)

    assert t.tick(gh_class=changing(t, change)) == 0
    assert not t.holds(t.main_tip)
    assert commit_of(t.root / WIDGET.side) == side
    assert (t.seed.comments_of(7), t.seed.claim_held(7)) == ([], False)
    assert capsys.readouterr() == ("", "")


def test_a_failed_second_read_warns_and_leaves_the_pr_to_the_next_tick(t, capsys):
    t.failing(WIDGET)
    breaking = changing(t, lambda t: t.seed.fail_times("adapter_pr_for_approval", 1, "HTTP 502"))

    assert t.tick(gh_class=breaking) == 0
    assert not t.holds(t.main_tip)
    assert_untouched(t)
    assert capsys.readouterr().err == (
        "orch: PR #12: could not sync it with its base: HTTP 502 - the next tick tries again\n")

    assert t.tick() == 0
    assert t.holds(t.main_tip)


def test_a_side_checkout_whose_last_session_has_not_exited_is_waited_for(t, capsys):
    t.failing(WIDGET)
    t.wrapping(7)

    assert t.tick() == 0
    assert not t.holds(t.main_tip)
    assert_untouched(t)
    assert capsys.readouterr() == ("", "")

    (t.proc / t.text("run/7.pid").split()[0] / "stat").unlink()
    assert t.tick() == 0
    assert t.holds(t.main_tip)


def test_an_approved_pr_is_left_to_the_merge_queue(t):
    t.failing(WIDGET, GADGET)
    for flow in (WIDGET, GADGET):
        t.seed.pr_labelled(flow.pr, LABEL, "ann", NOON)
        t.seed.pr_comment(flow.pr, "ann", NOON, record_text(t.pr_tip(flow)))
    before = t.pr_tip(GADGET)

    # The queue syncs the older issue's PR alone.
    assert t.tick() == 0
    assert t.holds(t.main_tip)
    assert t.pr_tip(GADGET) == before


def test_with_auto_sync_off_no_recovery_sync_is_made(t, capsys):
    t.set("auto-sync", "false")
    t.failing(WIDGET)

    assert t.tick() == 0
    assert not t.holds(t.main_tip)
    assert_untouched(t)
    assert capsys.readouterr() == ("", "")
