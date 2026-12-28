"""The side-checkout concept module's add, finished sweep (prune) and lookups -
the verbs `orch.sh side-checkout add` and `prune` run, and Python autopilot
reaches - on a FakeGit checkout at tmp_path and the gh fake on its store: their
stdout, stderr and status, and what they leave on disk and on the fake. Each
message is the one the bash side-checkout noun gave, verbatim, and the cases it
was ported with are those its bash add, prune, covered-tip, fork-PR, merged-PR
close, marker-issue and default-branch sections checked, with the bash
autopilot section's on the name a picked-up issue's side checkout is made under
- save, on both counts, three of orch.side_checkout's departures from bash,
which have no bash original. The second is the sweep's branch test: a finished
flow's checkout on another branch or on none is skipped as not on the flow's
branch, and its cases. The third is the stale record of a worktree whose folder
was deleted by hand: add's refusal of its path, and the cases for it and for
the worktree list add and the name choice read to find it. The fourth is the
merged-PR close's one read of every issue's state, its warnings and the issue
the sweep already closed, and its warning of a recorded PR that is no plain
number, and their cases. Nor have the other cases added since the port a bash original. Among them
are those of later changes to the refusals: a git config that cannot be read; a
flow-less side checkout kept for the ticket worktrees under it, its refusal
naming each one, where bash refused nothing and removed it with them; the lines
naming each ticket worktree left in the sweep's two refused archives, a side
checkout's flow's and the main checkout's, where bash gave a refusal's first
line alone; a removal or a branch delete git refused giving no reason; and git's
own error above add's refusal when the base branch cannot be fetched, which bash
dropped. And among them are
those that count reads: a finished flow's PR read once, where bash read it
twice; the base setting read once for a whole sweep and the add it runs in,
where bash read it again wherever it was needed; the branch records read once
for a whole sweep, where bash read each branch's own, and not at all where
every side checkout holds a flow; and each side checkout's git pointer opened
once by the lookup of an issue's side checkout."""
from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest

from conftest import (EXCLUDE_LINES, GITHUB_ORIGIN, CloseRaising, CountingGh, CountingGit,
                      ReadCountingGit, SideCheckouts, StateReadsGh, block_archive, fake,
                      hold_flow, linked_worktree, opens_tally, outcome, sha_of, wt_dir)
from orch import side_checkout
from orch.branch_record import branch_record_key
from orch.cli import run_context
from orch.gh import LISTING_UNPARSED, GhFailed, PrStateRefs, Unparsed
from orch.gh_fake import FakeGh
from orch.git import GitFailure, Worktree
from orch.git_fake import FakeGit

# The clock the sweep archives and closes at, 2026-06-01T12:00:00Z, and the
# stamp of an archive directory made then.
NOW = 1780315200.0
STAMP = "20260601-120000"
HOUR_AGO = "2026-06-01T11:00:00Z"
MINUTE_AGO = "2026-06-01T11:59:00Z"
# The death of a verb that cannot read git's worktree list.
UNREADABLE = "orch: could not read the checkouts - git worktree list failed\n"


def clone_git(tmp_path, cls=FakeGit, **kwargs):
    """The checkout at tmp_path as a <cls>, a FakeGit, made with <kwargs>:
    origin on GitHub, main and uat branch names, its common directory
    tmp_path/git-dir, and no local branch yet."""
    git = cls(remotes=GITHUB_ORIGIN, toplevel=str(tmp_path), branches={}, **kwargs)
    git.seed("is_branch_name", "main", answer=True)
    git.seed("is_branch_name", "uat", answer=True)
    (tmp_path / "git-dir" / "info").mkdir(parents=True)
    git.seed("git_common_dir", answer=str(tmp_path / "git-dir"))
    return git


class Clone(SideCheckouts):
    """The checkout at tmp_path, its side checkouts and other worktrees, and
    GitHub's default branch main: each side checkout's removal goes
    through, unless refused, and its branch is a local branch. <git_kwargs>
    go to clone_git."""

    def __init__(self, tmp_path, seed, **git_kwargs):
        super().__init__(tmp_path, clone_git(tmp_path, **git_kwargs))
        self.seed = seed
        seed.default_branch("main\n")
        self.git.at(str(tmp_path)).seed("current_branch", answer="main")
        self.git.seed("main_checkout", answer=str(tmp_path))

    @property
    def main(self):
        return str(self.tmp_path)

    def add(self, name, branch, sha=None, marker="7\n"):
        path = super().add(name, branch, sha, marker)
        self.git.at(self.main).seed("worktree_remove", path, answer=None)
        self.git.branches[branch] = None
        return path

    def quick(self, name, issue, n, state="merged"):
        """A flow-less side checkout <name> on quick/<issue>-<name>, its PR
        #n in <state>, and issue #<issue> closed, as that PR's merge closes
        it: its path."""
        branch = "quick/%d-%s" % (issue, name)
        path = self.add(name, branch)
        self.seed.issue(issue, "closed")
        if state == "merged":
            self.merged(self.seed, n, branch, sha_of(name))
        else:
            self.seed.pr(n, state, branch, "main")
        return path

    def flow(self, name, n, phase="done", issue=None):
        """A side checkout <name> holding flow <name>-flow at <phase> on
        orch/<name>-flow, its recorded PR #n merged, its issue <issue>: its
        path."""
        branch = "orch/%s-flow" % name
        path = self.add(name, branch)
        hold_flow(Path(path), slug=name + "-flow", phase=phase, branch=branch, pr=str(n),
                  issue=issue)
        self.merged(self.seed, n, branch, sha_of(name))
        return path

    def switch(self, path, branch):
        """The side checkout at <path> moved onto <branch>, a local branch,
        as the checkout scan reads it - onto a detached HEAD when None."""
        at = [w.path for w in self.worktrees].index(path)
        self.worktrees[at] = Worktree(path, branch)
        if branch is not None:
            self.git.branches[branch] = None

    def hand_made(self, name, **state):
        """A hand-made worktree <name> beside the clone, holding a flow of
        <state>: its path."""
        path = linked_worktree(self.tmp_path, self.tmp_path / "beside" / name)
        self.worktrees.append(Worktree(path, None))
        hold_flow(Path(path), **state)
        return path

    def stale(self, name):
        """A stale record of side checkout <name>: git lists its worktree,
        whose folder was deleted by hand. Its path."""
        path = "%s/.orchestrator/checkouts/%s" % (self.main, name)
        self.worktrees.append(Worktree(path, None))
        return path

    def archived(self, slug):
        return self.tmp_path / ".orchestrator" / "archive" / ("%s-%s" % (STAMP, slug))


@pytest.fixture
def clone(tmp_path, seed):
    return Clone(tmp_path, seed)


def side_run(clone, root, gh=None, here=None):
    """The run object for a verb run on <clone>'s git from the checkout at
    <root> (and in <here>, <root> when None), at NOW, the gh fake on the
    clone's store unless <gh>."""
    return side_checkout.SideCheckoutRun.of(fake(clone.seed) if gh is None else gh, clone.git,
                                            {}, root, lambda: NOW,
                                            here=root if here is None else here)


def prune(capsys, clone, *argv, gh=None):
    """side-checkout prune <argv> from the main checkout, at NOW, the gh fake
    on the clone's store unless <gh>: (exit code, stdout, stderr)."""
    return outcome(capsys, lambda: side_checkout.side_checkout_prune(
        list(argv), side_run(clone, clone.main, gh)))


def add(capsys, clone, *argv, gh=None):
    """side-checkout add <argv> from the main checkout, at NOW: (exit code,
    stdout, stderr), the stdout ending in the path add gives."""
    path, code = None, 0
    try:
        path = side_checkout.side_checkout_add(list(argv), side_run(clone, clone.main, gh))
    except SystemExit as died:
        code = died.code
    out, err = capsys.readouterr()
    assert path is None or out.endswith(path + "\n")
    return code, out, err


def noun(capsys, clone, *argv):
    """`orch.sh side-checkout <argv>` through the noun's run, in a context
    made at the main checkout, at NOW, the gh fake on the clone's store:
    (exit code, stdout, stderr)."""
    return outcome(capsys, lambda: side_checkout.run(
        list(argv), run_context(clone.git, {}), gh=fake(clone.seed), clock=lambda: NOW))


# --- the noun's add and prune ------------------------------------------------------


def test_the_noun_s_prune_runs_the_sweep(capsys, clone, monkeypatch):
    monkeypatch.chdir(clone.main)
    qk = clone.quick("qk", 7, 42)

    assert noun(capsys, clone, "prune") == (
        0, "removed side checkout %s\ndeleted branch quick/7-qk\n" % qk, "")


def test_the_noun_s_add_prints_the_new_path_alone(capsys, adding, monkeypatch):
    monkeypatch.chdir(adding.main)
    path, marker = adding.addable("alpha")

    assert noun(capsys, adding, "add", "alpha", "--issue", "9") == (
        0, path + "\n", "no finished side checkouts\n")
    assert marker.read_text() == "9\n"


# --- the finished sweep: verdicts first ------------------------------------------


def test_the_sweep_archives_removes_and_deletes_each_finished_checkout_and_reports_the_rest(
        capsys, clone):
    hold_flow(clone.tmp_path, slug="main-flow", phase="done", branch="orch/main-flow", pr="45")
    clone.seed.pr(45, "merged", "orch/main-flow", "main")
    clone.seed.pr_head(45, sha_of("main"))
    fl = clone.flow("fl", 41)
    qk = clone.quick("qk", 7, 42)
    op = clone.quick("op", 8, 43, state="open")
    dt = clone.quick("dt", 9, 44)
    clone.git.at(dt).seed("status", answer="?? wip.txt\n")
    nd = clone.flow("nd", 46, phase="implement")
    po = clone.flow("po", 61)
    clone.seed.pr(61, "open", "orch/po-flow", "main")
    hand = clone.hand_made("hand", slug="hand-flow", phase="done", branch="orch/hand-flow", pr="47")

    assert prune(capsys, clone) == (0, "".join(line + "\n" for line in [
        "skipped %s: no merged PR from quick/8-op into main" % op,
        "skipped %s: uncommitted changes or untracked files" % dt,
        "skipped %s: flow nd-flow is at implement, not done" % nd,
        "skipped %s: PR #61 is open" % po,
        "%s: not a side checkout, left alone" % hand,
        ".orchestrator/archive/%s-main-flow" % STAMP,
        "archived the main checkout's flow in place - main is still checked out",
        ".orchestrator/archive/%s-fl-flow" % STAMP,
        "removed side checkout " + fl,
        "deleted branch orch/fl-flow",
        "removed side checkout " + qk,
        "deleted branch quick/7-qk",
    ]), "")
    assert sorted(os.listdir(clone.archived("fl-flow"))) == ["state.json"]
    assert not (clone.tmp_path / ".orchestrator" / "state.json").exists()
    assert sorted(clone.git.branches) == ["orch/nd-flow", "orch/po-flow", "quick/8-op",
                                          "quick/9-dt"]
    assert (Path(hand) / ".orchestrator" / "state.json").is_file()


def test_with_nothing_finished_the_sweep_says_so(capsys, clone):
    clone.quick("op", 8, 43, state="open")

    code, out, _ = prune(capsys, clone)
    assert (code, out.splitlines()[-1]) == (0, "no finished side checkouts")


def test_a_checkout_whose_verdict_cannot_be_read_stops_the_sweep_before_anything_goes(
        capsys, clone):
    fin = clone.quick("fin", 20, 60)
    broken = clone.quick("broken", 21, 61)
    clone.git.at(broken).seed("status",
                              answer=GitFailure(128, "fatal: index file corrupt\nmore"))
    bad = clone.add("bad", "orch/bad-flow")
    (Path(bad) / ".orchestrator").mkdir()
    (Path(bad) / ".orchestrator" / "state.json").write_text('{"phase": "do')
    reads = []
    gh = StateReadsGh(clone.seed.store, {}, sleep=lambda _: None, reads=reads)

    assert prune(capsys, clone, gh=gh) == (1, "", "".join(line + "\n" for line in [
        "orch: could not check %s: git status failed - cannot check the working tree:"
        " fatal: index file corrupt" % broken,
        "orch: could not check %s: could not read %s/.orchestrator/state.json" % (bad, bad),
        "orch: 2 checkout(s) could not be checked - nothing was removed",
    ]))
    assert "quick/20-fin" in clone.git.branches and os.path.isdir(fin)
    assert reads == []


@pytest.mark.parametrize("operation", ["adapter_pr_state_refs", "adapter_prs_merged"])
def test_a_github_read_that_fails_removes_nothing_naming_gh_s_first_line(
        capsys, clone, operation):
    clone.flow("fl", 41)
    clone.quick("qk", 7, 42)
    clone.seed.fail(operation, "HTTP 502: Bad Gateway\nsecond line")

    code, out, err = prune(capsys, clone)
    assert (code, out) == (1, "")
    assert "could not read GitHub: HTTP 502: Bad Gateway\n" in err
    assert "second line" not in err
    assert err.endswith("orch: 1 checkout(s) could not be checked - nothing was removed\n")
    assert sorted(clone.git.branches) == ["orch/fl-flow", "quick/7-qk"]


def test_a_finished_flow_is_judged_on_one_read_of_its_pr(capsys, clone):
    fl = clone.flow("fl", 41)
    clone.seed.fail_after("adapter_pr_state_refs", 1)

    assert prune(capsys, clone) == (0, "".join(line + "\n" for line in [
        ".orchestrator/archive/%s-fl-flow" % STAMP,
        "removed side checkout " + fl,
        "deleted branch orch/fl-flow",
    ]), "")


def test_checkouts_that_cannot_be_read_remove_nothing(capsys, clone):
    clone.git.seed("worktree_list", answer=None)

    assert prune(capsys, clone) == (
        1, "", "orch: could not read the checkouts - nothing was removed\n")


def test_the_whole_sweep_asks_github_for_the_default_branch_once(capsys, clone):
    for i, name in enumerate(("c1", "c2")):
        clone.quick(name, 11 + i, 49 + i)
        clone.seed.issue(11 + i, "open")
        clone.seed.pr_merged(49 + i, HOUR_AGO, 11 + i)
    gh = CountingGh(clone.seed.store, {}, sleep=lambda _: None)

    code, out, _ = prune(capsys, clone, gh=gh)
    assert (code, len(gh.default_asks)) == (0, 1)
    assert out.count("removed side checkout") == 2


# --- the finished sweep: each verdict's reason ------------------------------------


def test_a_side_checkout_on_no_branch_is_skipped_as_having_none(capsys, clone):
    nb = clone.add("nb", "quick/1-nb")
    clone.switch(nb, None)

    assert prune(capsys, clone) == (0, "skipped %s: no branch\nno finished side checkouts\n" % nb,
                                    "")


def test_a_done_flow_whose_pr_is_closed_unmerged_is_skipped_naming_it_closed(capsys, clone):
    pc = clone.flow("pc", 62)
    clone.seed.pr(62, "closed", "orch/pc-flow", "main")

    assert prune(capsys, clone)[:2] == (
        0, "skipped %s: PR #62 is closed\nno finished side checkouts\n" % pc)


def test_a_done_flow_whose_pr_merged_into_another_base_is_skipped_naming_both_bases(
        capsys, clone):
    ob = clone.flow("ob", 63)
    clone.merged(clone.seed, 63, "orch/ob-flow", sha_of("ob"), base="uat")

    assert prune(capsys, clone) == (
        0, "skipped %s: PR #63 merged into uat, not main\nno finished side checkouts\n" % ob, "")
    assert (Path(ob) / ".orchestrator" / "state.json").is_file()
    assert "orch/ob-flow" in clone.git.branches


@pytest.mark.parametrize("kind", ["flow-less", "flow"])
def test_a_tip_past_its_merged_pr_s_head_keeps_the_checkout_and_its_branch(
        capsys, clone, kind):
    if kind == "flow":
        path, branch = clone.flow("up", 81), "orch/up-flow"
    else:
        path, branch = clone.quick("up", 31, 81), "quick/31-up"
    clone.tip(branch, sha_of("up-follow-up"))
    clone.git.seed("ancestry", sha_of("up-follow-up"), sha_of("up"), answer=False)

    assert prune(capsys, clone)[:2] == (0, (
        "skipped %s: %s has commits past PR #81's merged head %s\nno finished side checkouts\n"
        % (path, branch, sha_of("up")[:7])))
    assert branch in clone.git.branches


@pytest.mark.parametrize("on,named", [("quick/13-bar", "quick/13-bar"), (None, "no branch")])
def test_a_finished_flow_checkout_on_another_branch_is_skipped_and_left_whole(
        capsys, clone, on, named):
    path = clone.flow("of", 91)
    clone.switch(path, on)

    assert prune(capsys, clone) == (0, (
        "skipped %s: on %s, not the flow's branch orch/of-flow\nno finished side checkouts\n"
        % (path, named)), "")
    assert (Path(path) / ".orchestrator" / "state.json").is_file()
    assert not (clone.tmp_path / ".orchestrator" / "archive").exists()
    assert sorted(clone.git.branches) == sorted(b for b in ("orch/of-flow", on) if b)


@pytest.mark.parametrize("dt_on,po_on", [("quick/13-bar", "quick/14-baz"), (None, None)])
def test_a_flow_checkout_off_its_branch_still_gives_the_dirty_tree_and_open_pr_reasons_first(
        capsys, clone, dt_on, po_on):
    dt = clone.flow("dt", 92)
    clone.git.at(dt).seed("status", answer="?? wip.txt\n")
    clone.switch(dt, dt_on)
    po = clone.flow("po", 93)
    clone.seed.pr(93, "open", "orch/po-flow", "main")
    clone.switch(po, po_on)

    assert prune(capsys, clone) == (0, "".join(line + "\n" for line in [
        "skipped %s: uncommitted changes or untracked files" % dt,
        "skipped %s: PR #93 is open" % po,
        "no finished side checkouts",
    ]), "")
    assert (Path(dt) / ".orchestrator" / "state.json").is_file()
    assert (Path(po) / ".orchestrator" / "state.json").is_file()
    assert {"orch/dt-flow", "orch/po-flow"} <= set(clone.git.branches)


def test_a_tip_behind_its_merged_pr_s_head_is_swept(capsys, clone):
    bh = clone.quick("bh", 32, 83)
    clone.tip("quick/32-bh", sha_of("bh-behind"))
    clone.git.seed("ancestry", sha_of("bh-behind"), sha_of("bh"), answer=True)

    assert prune(capsys, clone)[:2] == (
        0, "removed side checkout %s\ndeleted branch quick/32-bh\n" % bh)


def test_a_merged_head_this_repo_does_not_hold_keeps_the_checkout_saying_to_fetch(
        capsys, clone):
    ms = clone.add("ms", "quick/35-ms")
    clone.seed.pr(84, "merged", "quick/35-ms", "main")
    clone.seed.pr_head(84, "1" * 40)

    assert prune(capsys, clone)[:2] == (0, (
        "skipped %s: quick/35-ms: PR #84's head 1111111 is not in this repo - fetch it to let the"
        " sweep judge\nno finished side checkouts\n" % ms))


def test_an_older_merged_pr_s_head_covering_the_tip_sweeps_it(capsys, clone):
    mc = clone.add("mc", "quick/33-mc")
    clone.merged(clone.seed, 85, "quick/33-mc", sha_of("mc"))
    clone.merged(clone.seed, 86, "quick/33-mc", sha_of("unrelated"))
    clone.git.seed("ancestry", sha_of("mc"), sha_of("unrelated"), answer=False)

    assert prune(capsys, clone)[:2] == (
        0, "removed side checkout %s\ndeleted branch quick/33-mc\n" % mc)


def test_no_merged_pr_s_head_covering_the_tip_names_the_newest(capsys, clone):
    mn = clone.add("mn", "quick/34-mn")
    for n, head in ((87, "first"), (88, "second")):
        clone.merged(clone.seed, n, "quick/34-mn", sha_of(head))
        clone.git.seed("ancestry", sha_of("mn"), sha_of(head), answer=False)

    assert prune(capsys, clone)[:2] == (0, (
        "skipped %s: quick/34-mn has commits past PR #88's merged head %s\n"
        "no finished side checkouts\n" % (mn, sha_of("second")[:7])))


def test_a_merged_fork_pr_is_no_proof_the_checkout_is_finished(capsys, clone):
    fk = clone.quick("fk", 41, 91)
    clone.seed.pr_cross(91)

    assert prune(capsys, clone) == (
        0, "skipped %s: no merged PR from quick/41-fk into main\nno finished side checkouts\n"
        % fk, "orch: ignored 1 PR(s) from forks for quick/41-fk\n")


def test_a_cross_repository_flag_that_cannot_be_read_removes_nothing(capsys, clone):
    bf = clone.quick("bf", 43, 93)
    clone.seed.pr_cross(93, "maybe")

    assert prune(capsys, clone) == (1, "", (
        "orch: could not check %s: could not read GitHub: the merged PRs from quick/43-bf into"
        " main\norch: 1 checkout(s) could not be checked - nothing was removed\n" % bf))


def test_a_flow_less_checkout_is_held_to_the_base_recorded_for_its_branch(capsys, tmp_path, seed):
    configured = Clone(tmp_path, seed, local_config={
        "orchestrator.base": "main", branch_record_key("quick/15-rb", "base"): "uat",
        branch_record_key("quick/16-rm2", "base"): "uat"})
    rb = configured.add("rb", "quick/15-rb")
    configured.merged(seed, 54, "quick/15-rb", sha_of("rb"), base="uat")
    rm2 = configured.add("rm2", "quick/16-rm2")
    configured.merged(seed, 55, "quick/16-rm2", sha_of("rm2"))

    assert prune(capsys, configured)[:2] == (0, (
        "skipped %s: no merged PR from quick/16-rm2 into uat\nremoved side checkout %s\n"
        "deleted branch quick/15-rb\n" % (rm2, rb)))


def test_a_side_checkout_whose_archive_cannot_be_made_stays_and_the_sweep_carries_on(
        capsys, clone):
    ab = clone.flow("ab", 57)
    ac = clone.quick("ac", 12, 59)
    block_archive(clone.tmp_path)

    assert prune(capsys, clone) == (1, "removed side checkout %s\ndeleted branch quick/12-ac\n"
                                    % ac, (
        "orch: could not archive the flow in side checkout %s: could not create the archive"
        " directory %s - nothing was archived - left as it stands\n"
        % (ab, clone.archived("ab-flow"))))
    assert (Path(ab) / ".orchestrator" / "state.json").is_file()
    assert "orch/ab-flow" in clone.git.branches


def test_a_pr_merged_before_its_issue_was_created_closes_nothing_and_the_checkout_goes(
        capsys, clone):
    clone.quick("bd", 611, 711)
    clone.seed.issue(611, "open")
    clone.seed.pr_merged(711, "2026-06-01T10:00:00Z", 611)
    clone.seed.issue_created(611, HOUR_AGO)

    code, out, _ = prune(capsys, clone)
    assert (code, out.endswith("deleted branch quick/611-bd\n")) == (0, True)
    assert clone.seed.state_of(611) == "OPEN"


# --- the finished sweep and add: the default branch asked only when needed -------


def test_a_sweep_walking_no_side_checkout_never_asks_for_the_default_branch_or_origin_s_url(
        capsys, clone):
    gh = CountingGh(clone.seed.store, {}, sleep=lambda _: None)
    clone.git = CountingGit(clone.git)

    assert prune(capsys, clone, gh=gh)[:2] == (0, "no finished side checkouts\n")
    assert (gh.default_asks, clone.git.by_method["origin_url"]) == ([], 0)


def test_a_sweep_over_a_recorded_base_closed_issue_checkout_never_asks(capsys, tmp_path, seed):
    configured = Clone(tmp_path, seed,
                       local_config={branch_record_key("quick/21-d2", "base"): "main"})
    d2 = configured.quick("d2", 21, 61)
    gh = CountingGh(configured.seed.store, {}, sleep=lambda _: None)

    assert prune(capsys, configured, gh=gh)[:2] == (
        0, "removed side checkout %s\ndeleted branch quick/21-d2\n" % d2)
    assert gh.default_asks == []


@pytest.mark.parametrize("config,finished,asks", [
    ({}, False, 1),
    ({}, True, 1),
    ({"orchestrator.base": "main"}, False, 0),
], ids=["no-base-idle", "no-base-sweep-needs-it", "base-set-idle"])
def test_add_asks_for_the_default_branch_at_most_once(capsys, tmp_path, seed, config, finished,
                                                      asks):
    configured = Adding(tmp_path, seed, local_config=config)
    if finished:
        configured.quick("d3", 22, 62)
    path, _ = configured.addable("d4")
    gh = CountingGh(configured.seed.store, {}, sleep=lambda _: None)

    assert add(capsys, configured, "d4", gh=gh)[:2] == (0, path + "\n")
    assert len(gh.default_asks) == asks


def test_add_and_its_sweep_s_merged_pr_close_ask_for_the_default_branch_once(capsys, adding):
    adding.quick("d5", 23, 63)
    adding.seed.issue(23, "open")
    adding.seed.pr_merged(63, HOUR_AGO, 23)
    path, _ = adding.addable("d6")
    gh = CountingGh(adding.seed.store, {}, sleep=lambda _: None)

    assert add(capsys, adding, "d6", gh=gh)[:2] == (0, path + "\n")
    assert (adding.seed.state_of(23), len(gh.default_asks)) == ("CLOSED", 1)


# --- the finished sweep and add: each clone-wide fact read once ------------------


def test_a_sweep_over_flow_less_side_checkouts_reads_records_and_base_setting_once(
        capsys, tmp_path, seed):
    counted = Clone(tmp_path, seed, cls=ReadCountingGit)
    for i in range(3):
        counted.quick("f%d" % i, 30 + i, 70 + i)

    code, out, _ = prune(capsys, counted)
    assert (code, out.count("removed side checkout"), counted.git.reads()) == (0, 3, (1, 1, 0))


def test_a_sweep_where_every_side_checkout_holds_a_flow_reads_no_record(
        capsys, tmp_path, seed):
    counted = Clone(tmp_path, seed, cls=ReadCountingGit)
    counted.flow("w1", 74)
    counted.flow("w2", 75)

    code, out, _ = prune(capsys, counted)
    assert (code, out.count("removed side checkout"), counted.git.record_reads) == (0, 2, 0)


def test_records_git_cannot_read_stop_the_sweep_with_nothing_removed(capsys, tmp_path, seed):
    unreadable = Clone(tmp_path, seed, cls=ReadCountingGit, records_unreadable=True)
    ur = unreadable.quick("ur", 33, 76)

    assert prune(capsys, unreadable) == (1, "", "orch: cannot read local git config\n")
    assert (os.path.isdir(ur), "quick/33-ur" in unreadable.git.branches) == (True, True)


def test_add_warns_of_a_sweep_its_records_stopped_and_goes_on(capsys, tmp_path, seed):
    unreadable = Adding(tmp_path, seed, cls=ReadCountingGit, records_unreadable=True)
    unreadable.quick("ua", 34, 77)
    path, _ = unreadable.addable("after-ua")

    assert add(capsys, unreadable, "after-ua") == (
        0, path + "\n", "orch: cannot read local git config\n"
        "orch: the finished sweep failed - carrying on with add\n")
    assert "quick/34-ua" in unreadable.git.branches


def test_a_base_setting_git_cannot_read_stops_the_sweep_with_nothing_removed(
        capsys, tmp_path, seed):
    refused = Clone(tmp_path, seed, config_read_fails={"global"})
    rf = refused.quick("rf", 35, 78)

    assert prune(capsys, refused) == (1, "", "orch: cannot read git config\n")
    assert (os.path.isdir(rf), "quick/35-rf" in refused.git.branches) == (True, True)


def test_add_and_its_sweep_share_one_read_of_the_base_setting(capsys, tmp_path, seed):
    counted = Adding(tmp_path, seed, cls=ReadCountingGit)
    counted.quick("s1", 36, 79)
    counted.quick("s2", 37, 80)
    path, _ = counted.addable("after-s")

    code, out, err = add(capsys, counted, "after-s")
    assert (code, out, err.count("removed side checkout")) == (0, path + "\n", 2)
    assert counted.git.reads() == (1, 1, 0)


def test_add_dies_on_a_base_setting_git_cannot_read_before_its_sweep_or_any_worktree(
        capsys, tmp_path, seed):
    refused = Adding(tmp_path, seed, config_read_fails={"global"})
    rs = refused.quick("rs", 38, 81)
    path, _ = refused.addable("after-rs")

    assert add(capsys, refused, "after-rs") == (1, "", "orch: cannot read git config\n")
    assert (os.path.isdir(rs), os.path.exists(path)) == (True, False)


# --- the finished sweep: per-checkout failures -----------------------------------


def test_a_refused_removal_keeps_its_archive_and_branch_and_the_sweep_moves_on(capsys, clone):
    lk = clone.flow("lk", 47)
    clone.git.at(clone.main).seed("worktree_remove", lk, answer=GitFailure(
        128, "fatal: cannot remove a locked working tree\n"))
    q2 = clone.quick("q2", 10, 48)

    code, out, err = prune(capsys, clone)
    assert (code, err) == (1, (
        "orch: could not remove side checkout %s: fatal: cannot remove a locked working tree -"
        " left as it stands. Commit or discard its changes, then run orch.sh side-checkout"
        " remove lk.\n" % lk))
    assert out.endswith("removed side checkout %s\ndeleted branch quick/10-q2\n" % q2)
    assert (clone.archived("lk-flow") / "state.json").is_file()
    assert list(clone.git.branches) == ["orch/lk-flow"]


def test_a_removal_refused_with_no_stderr_says_git_gave_no_reason(capsys, clone):
    lk = clone.flow("lk", 47)
    clone.git.at(clone.main).seed("worktree_remove", lk, answer=GitFailure(128, ""))

    code, _, err = prune(capsys, clone)
    assert (code, err) == (1, (
        "orch: could not remove side checkout %s: git gave no reason - left as it stands."
        " Commit or discard its changes, then run orch.sh side-checkout remove lk.\n" % lk))


class BranchDeleteSilentGit(FakeGit):
    """The FakeGit, whose every branch delete fails with no stderr."""

    def branch_delete(self, name):
        return GitFailure(1, "")


def test_a_branch_delete_failing_with_no_stderr_warns_git_gave_no_reason(
        capsys, tmp_path, seed):
    clone = Clone(tmp_path, seed, cls=BranchDeleteSilentGit)
    clone.quick("db", 11, 58)

    code, _, err = prune(capsys, clone)
    assert (code, err) == (1, "orch: could not delete branch quick/11-db: git gave no reason\n")


def test_a_branch_that_cannot_be_deleted_is_warned_of_and_the_sweep_moves_on(capsys, clone):
    db = clone.quick("db", 11, 58)
    del clone.git.branches["quick/11-db"]
    dd = clone.quick("dd", 14, 63)

    code, out, err = prune(capsys, clone)
    assert (code, err) == (
        1, "orch: could not delete branch quick/11-db: error: branch 'quick/11-db' not found\n")
    assert out == ("removed side checkout %s\nremoved side checkout %s\ndeleted branch"
                   " quick/14-dd\n" % (db, dd))


def test_a_side_checkout_whose_flow_cannot_be_archived_stays_whole(capsys, clone):
    tw = clone.flow("tw", 49)
    ticket = linked_worktree(clone.tmp_path, wt_dir(Path(tw), 8))
    clone.worktrees.append(Worktree(ticket, "orch/tw-flow--t8"))
    ac = clone.quick("ac", 12, 59)

    code, out, err = prune(capsys, clone)
    assert (code, err) == (1, (
        "orch: could not archive the flow in side checkout %s: ticket worktrees are left under"
        " %s - moving them would break git's record of them - left as it stands:\n"
        "       %s (orch.sh ticket-worktree remove 8)\n"
        "     Remove each with orch.sh ticket-worktree remove <n> first.\n" % (tw, tw, ticket)))
    assert out == "removed side checkout %s\ndeleted branch quick/12-ac\n" % ac
    assert (Path(tw) / ".orchestrator" / "state.json").is_file()
    assert "orch/tw-flow" in clone.git.branches


def test_a_flow_less_side_checkout_with_a_ticket_worktree_under_it_stays_whole(capsys, clone):
    qt = clone.quick("qt", 13, 65)
    ticket = linked_worktree(clone.tmp_path, wt_dir(Path(qt), 9))
    (Path(ticket) / "work.txt").write_text("uncommitted\n")
    clone.worktrees.append(Worktree(ticket, "quick/13-qt--t9"))
    ad = clone.quick("ad", 15, 66)

    code, out, err = prune(capsys, clone)
    assert (code, err) == (1, (
        "orch: could not remove side checkout %s: ticket worktrees are left under %s - moving"
        " them would break git's record of them - left as it stands:\n"
        "       %s (orch.sh ticket-worktree remove 9)\n"
        "     Remove each with orch.sh ticket-worktree remove <n> first.\n" % (qt, qt, ticket)))
    assert out == "removed side checkout %s\ndeleted branch quick/15-ad\n" % ad
    assert (Path(ticket) / "work.txt").read_text() == "uncommitted\n"
    assert Path(qt, ".git").is_file()
    assert list(clone.git.branches) == ["quick/13-qt"]


def test_a_main_checkout_flow_that_cannot_be_archived_is_warned_of_with_one_prefix(
        capsys, clone):
    hold_flow(clone.tmp_path, slug="main-flow", phase="done", branch="orch/main-flow", pr="64")
    clone.seed.pr(64, "merged", "orch/main-flow", "main")
    block_archive(clone.tmp_path)

    assert prune(capsys, clone) == (1, "", (
        "orch: could not archive the main checkout's flow: could not create the archive"
        " directory %s - nothing was archived\n" % clone.archived("main-flow")))
    assert (clone.tmp_path / ".orchestrator" / "state.json").is_file()


def test_a_main_checkout_flow_with_a_ticket_worktree_left_is_warned_of_naming_it(
        capsys, clone):
    hold_flow(clone.tmp_path, slug="main-flow", phase="done", branch="orch/main-flow", pr="67")
    clone.seed.pr(67, "merged", "orch/main-flow", "main")
    ticket = linked_worktree(clone.tmp_path, wt_dir(clone.tmp_path, 6))
    clone.worktrees.append(Worktree(ticket, "orch/main-flow--t6"))
    ae = clone.quick("ae", 16, 68)

    assert prune(capsys, clone) == (
        1, "removed side checkout %s\ndeleted branch quick/16-ae\n" % ae, (
            "orch: could not archive the main checkout's flow: ticket worktrees are left under"
            " %s - moving them would break git's record of them:\n"
            "       %s (orch.sh ticket-worktree remove 6)\n"
            "     Remove each with orch.sh ticket-worktree remove <n> first.\n"
            % (clone.main, ticket)))
    assert (clone.tmp_path / ".orchestrator" / "state.json").is_file()


def test_a_detached_main_checkout_s_in_place_archive_names_an_empty_branch(capsys, clone):
    hold_flow(clone.tmp_path, slug="main-flow", phase="done", branch="orch/main-flow", pr="56")
    clone.seed.pr(56, "merged", "orch/main-flow", "main")
    clone.git.at(clone.main).seed("current_branch", answer=None)

    code, out, _ = prune(capsys, clone)
    assert (code, out.splitlines()[-1]) == (
        0, "archived the main checkout's flow in place -  is still checked out")


def test_a_removal_of_the_checkout_the_sweep_ran_in_says_to_close_the_session(capsys, clone):
    qk = clone.quick("qk", 7, 42)

    code, out, _ = outcome(capsys, lambda: side_checkout.side_checkout_prune(
        [], side_run(clone, qk, here=qk + "/sub")))
    assert (code, out) == (0, (
        "removed side checkout %s\nThis session's working directory was that side checkout,"
        " and it is gone - close this session.\ndeleted branch quick/7-qk\n" % qk))


# --- the finished sweep: the merged-PR close backstop (#2477) --------------------


def test_a_finished_checkout_s_open_issue_its_pr_left_behind_is_closed_before_it_goes(
        capsys, clone):
    clone.flow("ff", 701, issue=601)
    clone.seed.issue(601, "open", "orch:done")
    clone.seed.pr_merged(701, HOUR_AGO, 601)
    clone.quick("fq", 602, 702)
    clone.seed.issue(602, "open")
    clone.seed.pr_merged(702, HOUR_AGO, 602)
    clone.quick("fg", 603, 703)
    clone.seed.issue(603, "open")
    clone.seed.pr_merged(703, MINUTE_AGO, 603)
    clone.flow("fb", 704, issue=604)
    clone.seed.issue(604, "closed", "orch:done")
    clone.seed.pr_merged(704, HOUR_AGO, 604)
    clone.quick("fn", 609, 709)
    clone.seed.issue(609, "open")
    clone.seed.pr_merged(709, HOUR_AGO, 99)

    code, out, err = prune(capsys, clone)
    assert (code, err) == (0, (
        "orch: issue #603 is still open: PR #703 merged less than 5 minutes ago - GitHub may"
        " yet close it, and no later sweep will check\n"))
    assert [clone.seed.state_of(n) for n in (601, 602, 603, 604, 609)] \
        == ["CLOSED", "CLOSED", "OPEN", "CLOSED", "OPEN"]
    assert clone.seed.comments_of(601) == [
        "Closed by the orchestrator: PR #701 merged into `main` with `Closes #601`, but GitHub"
        " did not close this issue."]
    assert clone.seed.comments_of(604) == []
    assert out.count("removed side checkout") == 5


def test_one_read_answers_the_states_of_every_finished_checkout_s_issue(capsys, clone):
    hold_flow(clone.tmp_path, slug="bm-flow", phase="done", branch="orch/bm-flow", pr="721",
              issue=621)
    clone.merged(clone.seed, 721, "orch/bm-flow", sha_of("main"))
    fl = clone.flow("fl", 722, issue=622)
    qk = clone.quick("qk", 623, 723)
    for issue in (621, 622, 623):
        clone.seed.issue(issue, "open")
        clone.seed.pr_merged(issue + 100, HOUR_AGO, issue)
    reads = []
    gh = StateReadsGh(clone.seed.store, {}, sleep=lambda _: None, reads=reads)

    assert prune(capsys, clone, gh=gh) == (0, "".join(line + "\n" for line in [
        ".orchestrator/archive/%s-bm-flow" % STAMP,
        "archived the main checkout's flow in place - main is still checked out",
        ".orchestrator/archive/%s-fl-flow" % STAMP,
        "removed side checkout " + fl,
        "deleted branch orch/fl-flow",
        "removed side checkout " + qk,
        "deleted branch quick/623-qk",
    ]), "")
    assert reads == [[621, 622, 623]]
    assert [clone.seed.state_of(n) for n in (621, 622, 623)] == ["CLOSED"] * 3


def test_the_states_are_read_before_the_first_checkout_goes(capsys, clone):
    clone.flow("fl", 726, issue=626)
    clone.quick("qk", 627, 727)
    clone.seed.issue(626, "closed")
    standing = []

    class StandingAtRead(FakeGh):
        def issues_state_labels(self, numbers):
            standing.extend(sorted(clone.git.branches))
            return super().issues_state_labels(numbers)

    code, _, err = prune(capsys, clone,
                         gh=StandingAtRead(clone.seed.store, {}, sleep=lambda _: None))
    assert (code, err) == (0, "")
    assert standing == ["orch/fl-flow", "quick/627-qk"]


def test_finished_checkouts_naming_no_issue_close_nothing_and_read_no_state(capsys, clone):
    clone.flow("nf", 704)
    ot = clone.add("ot", "feature/ot")
    clone.merged(clone.seed, 705, "feature/ot", sha_of("ot"))
    clone.seed.issue(605, "open")
    clone.seed.pr_merged(705, HOUR_AGO, 605)
    reads = []
    gh = StateReadsGh(clone.seed.store, {}, sleep=lambda _: None, reads=reads)

    code, out, err = prune(capsys, clone, gh=gh)
    assert (code, err, reads) == (0, "", [])
    assert out.endswith("removed side checkout %s\ndeleted branch feature/ot\n" % ot)
    assert clone.seed.state_of(605) == "OPEN"


def test_the_main_checkout_s_finished_flow_closes_its_issue(capsys, clone):
    hold_flow(clone.tmp_path, slug="bm-flow", phase="done", branch="orch/bm-flow", pr="706",
              issue=606)
    clone.seed.pr(706, "merged", "orch/bm-flow", "main")
    clone.seed.pr_merged(706, HOUR_AGO, 606)
    clone.seed.issue(606, "open", "orch:done")

    assert prune(capsys, clone)[0] == 0
    assert clone.seed.state_of(606) == "CLOSED"


def test_a_failed_close_warns_and_never_blocks_the_removal(capsys, clone):
    clone.quick("fc", 607, 707)
    clone.seed.issue(607, "open")
    clone.seed.pr_merged(707, HOUR_AGO, 607)
    clone.seed.fail("adapter_issue_close", "HTTP 502")

    code, out, err = prune(capsys, clone)
    assert (code, err) == (0, "orch: could not close issue #607 after PR #707 merged: HTTP 502\n")
    assert clone.seed.state_of(607) == "OPEN"
    assert out.endswith("deleted branch quick/607-fc\n")


class StatesUnparsed(FakeGh):
    """The gh fake, whose many-issue read gets an answer that does not
    parse."""

    def issues_state_labels(self, numbers):
        raise Unparsed(LISTING_UNPARSED)


@pytest.mark.parametrize("gh_class,failure,reason", [
    (FakeGh, "HTTP 502: Bad Gateway\nsecond line", "HTTP 502: Bad Gateway"),
    (StatesUnparsed, None, LISTING_UNPARSED),
], ids=["failed", "unparsed"])
@pytest.mark.parametrize("quick_issues,named", [
    ((624,), "#624"),
    # 624 a second time: named once, where it first stands.
    ((624, 626, 625, 624), "#624, #626, #625"),
], ids=["one-issue", "several"])
def test_a_failed_read_of_the_states_warns_once_closes_nothing_and_removes_every_checkout(
        capsys, clone, gh_class, failure, reason, quick_issues, named):
    for i, issue in enumerate(quick_issues):
        clone.quick("q%d" % i, issue, 724 + i)
        clone.seed.issue(issue, "open")
        clone.seed.pr_merged(724 + i, HOUR_AGO, issue)
    if failure is not None:
        clone.seed.fail("adapter_issues_state_labels", failure)

    code, out, err = prune(capsys, clone,
                           gh=gh_class(clone.seed.store, {}, sleep=lambda _: None))
    assert (code, err) == (0, "orch: could not read the state of issue(s) %s: %s - the merged-PR"
                              " close skips them\n" % (named, reason))
    assert {clone.seed.state_of(n) for n in quick_issues} == {"OPEN"}
    assert out.count("removed side checkout") == len(quick_issues)


def test_an_issue_github_does_not_hold_is_warned_of_and_another_s_is_still_closed(capsys, clone):
    clone.flow("gone", 728, issue=628)
    clone.flow("held", 729, issue=629)
    clone.seed.issue(629, "open", "orch:done")
    clone.seed.pr_merged(729, HOUR_AGO, 629)

    code, out, err = prune(capsys, clone)
    assert (code, err) == (
        0, "orch: #628 is not an issue of this repo - the merged-PR close skips it\n")
    assert clone.seed.state_of(629) == "CLOSED"
    assert out.count("removed side checkout") == 2


class CloseRaisingOnce(FakeGh):
    """The gh fake on <seed>'s store, whose first close alone raises
    <error>."""

    def __init__(self, seed, error):
        super().__init__(seed.store, {}, sleep=lambda _: None)
        self.error = error

    def issue_close(self, *args, **kwargs):
        error, self.error = self.error, None
        if error is not None:
            raise error
        return super().issue_close(*args, **kwargs)


def two_naming_one_issue(clone):
    """Two finished checkouts naming open issue #630: a flow, its PR #730,
    and a flow-less one, its PR #731, each merged an hour ago."""
    clone.flow("first", 730, issue=630)
    clone.quick("second", 630, 731)
    clone.seed.issue(630, "open")
    for n in (730, 731):
        clone.seed.pr_merged(n, HOUR_AGO, 630)


CLOSED_THROUGH = ("Closed by the orchestrator: PR #%d merged into `main` with `Closes #630`, but"
                  " GitHub did not close this issue.")


def test_two_finished_checkouts_naming_one_issue_ask_for_it_once_and_close_it_once(
        capsys, clone):
    two_naming_one_issue(clone)
    # A second close would warn of a merge inside the grace period.
    clone.seed.pr_merged(731, MINUTE_AGO, 630)
    reads = []
    gh = StateReadsGh(clone.seed.store, {}, sleep=lambda _: None, reads=reads)

    code, out, err = prune(capsys, clone, gh=gh)
    assert (code, err, reads) == (0, "", [[630]])
    assert clone.seed.state_of(630) == "CLOSED"
    assert clone.seed.comments_of(630) == [CLOSED_THROUGH % 730]
    assert out.count("removed side checkout") == 2


@pytest.mark.parametrize("error,warning", [
    (GhFailed("HTTP 502"), "orch: could not close issue #630 after PR #730 merged: HTTP 502\n"),
    (SystemExit(1), ""),
], ids=["refused", "died"])
def test_an_issue_whose_first_close_closed_nothing_is_closed_at_the_next_checkout_naming_it(
        capsys, clone, error, warning):
    two_naming_one_issue(clone)

    code, out, err = prune(capsys, clone, gh=CloseRaisingOnce(clone.seed, error))
    assert (code, err) == (0, warning)
    assert clone.seed.state_of(630) == "CLOSED"
    assert clone.seed.comments_of(630) == [CLOSED_THROUGH % 731]
    assert out.count("removed side checkout") == 2


class StateBroken(StateReadsGh):
    """The gh fake, breaking the flow state file <state_file> before it
    answers a verdict's PR read, so the verdict holds and the merged-PR close
    finds a state it cannot read."""

    def __init__(self, *args, state_file, **kwargs):
        super().__init__(*args, **kwargs)
        self.state_file = state_file

    def pr_state_refs(self, n):
        self.state_file.write_text('{"issue": 6')
        return super().pr_state_refs(n)


def test_a_flow_whose_state_cannot_be_read_for_the_close_reads_no_issue(capsys, clone):
    path = clone.flow("ft", 710, issue=610)
    clone.seed.issue(610, "open")
    clone.seed.pr_merged(710, HOUR_AGO, 610)
    reads = []
    gh = StateBroken(clone.seed.store, {}, sleep=lambda _: None, reads=reads,
                     state_file=Path(path) / ".orchestrator" / "state.json")

    _, _, err = prune(capsys, clone, gh=gh)
    assert reads == []
    assert "merged-PR close" not in err
    assert clone.seed.state_of(610) == "OPEN"


def test_a_recorded_issue_of_5000_digits_is_passed_over_and_the_sweep_goes_on(capsys, clone):
    clone.flow("la", 714, issue="9" * 5000)
    clone.flow("lb", 715, issue=615)
    clone.seed.issue(615, "open", "orch:done")
    clone.seed.pr_merged(715, HOUR_AGO, 615)

    code, out, err = prune(capsys, clone)
    assert (code, err) == (0, "")
    assert out.count("removed side checkout") == 2
    assert clone.seed.state_of(615) == "CLOSED"


NO_PR_NUMBER = "https://github.com/acme/widgets/pull/711"
OVER_LONG = "9" * 5000
NO_PR_WARNING = "orch: recorded PR %s of issue #611 is no PR number - the merged-PR close skips it\n"


class RecordedPrMerged(FakeGh):
    """The gh fake, answering the verdict's read of the recorded PR <pr>,
    which its store holds no PR for, as a PR merged into main from
    orch/np-flow, its head side checkout np's tip."""

    def __init__(self, seed, pr):
        super().__init__(seed.store, {}, sleep=lambda _: None)
        self.pr = pr

    def pr_state_refs(self, n):
        assert n == self.pr
        return PrStateRefs(state="MERGED", draft=False, head_oid=sha_of("np"),
                           head="orch/np-flow", base="main")


@pytest.mark.parametrize("pr,state,failure,err", [
    (NO_PR_NUMBER, "open", None, NO_PR_WARNING % NO_PR_NUMBER),
    (OVER_LONG, "open", None, NO_PR_WARNING % OVER_LONG),
    (NO_PR_NUMBER, "closed", None, ""),
    (NO_PR_NUMBER, "open", "HTTP 502",
     "orch: could not read the state of issue(s) #611: HTTP 502 - the merged-PR close skips"
     " them\n"),
], ids=["open", "open-5000-digits", "closed", "unreadable"])
def test_a_recorded_pr_that_is_no_number_closes_nothing_and_warns_only_for_an_open_issue(
        capsys, clone, pr, state, failure, err):
    path = clone.add("np", "orch/np-flow")
    hold_flow(Path(path), slug="np-flow", phase="done", branch="orch/np-flow", pr=pr, issue=611)
    clone.seed.issue(611, state)
    if failure is not None:
        clone.seed.fail("adapter_issues_state_labels", failure)

    code, out, warned = prune(capsys, clone, gh=RecordedPrMerged(clone.seed, pr))
    assert (code, warned) == (0, err)
    assert clone.seed.state_of(611) == state.upper()
    assert out.endswith("deleted branch orch/np-flow\n")


def test_a_death_in_one_checkout_s_close_leaves_the_sweep_running(capsys, clone):
    for name, issue, n in (("da", 612, 712), ("db", 613, 713)):
        clone.quick(name, issue, n)
        clone.seed.issue(issue, "open")
        clone.seed.pr_merged(n, HOUR_AGO, issue)

    code, out, err = prune(capsys, clone, gh=CloseRaising(clone.seed, 612, SystemExit(1)))
    assert (code, err) == (0, "")
    assert [clone.seed.state_of(n) for n in (612, 613)] == ["OPEN", "CLOSED"]
    assert out.count("removed side checkout") == 2
    assert not {"quick/612-da", "quick/613-db"} & set(clone.git.branches)


# --- add ---------------------------------------------------------------------------


class Adding(Clone):
    """A clone add can make side checkout <name> in: origin's base fetched,
    the worktree added at it, and its git folder made as git makes it."""

    def addable(self, name, base="main"):
        path = "%s/.orchestrator/checkouts/%s" % (self.main, name)
        gitdir = self.tmp_path / "git-dir" / "worktrees" / name
        main_git = self.git.at(self.main)
        main_git.seed("fetch_branch", base, answer=None)
        main_git.seed("worktree_add_detached", path, "refs/remotes/origin/" + base, answer=None)
        self.git.at(path).seed("absolute_git_dir", answer=str(gitdir))
        gitdir.mkdir(parents=True, exist_ok=True)
        return path, gitdir / "orchestrator-side-checkout"


@pytest.fixture
def adding(tmp_path, seed):
    return Adding(tmp_path, seed)


def test_add_prints_the_new_side_checkout_s_path_alone_its_sweep_on_stderr(capsys, adding):
    path, marker = adding.addable("alpha")

    assert add(capsys, adding, "Alpha") == (0, path + "\n", "no finished side checkouts\n")
    assert marker.read_text() == ""
    assert (adding.tmp_path / "git-dir" / "info" / "exclude").read_text() == EXCLUDE_LINES


def test_add_with_an_issue_writes_it_into_the_marker(capsys, adding):
    path, marker = adding.addable("quick-one")

    assert add(capsys, adding, "quick-one", "--issue", "123")[:2] == (0, path + "\n")
    assert marker.read_text() == "123\n"


def test_add_forks_from_the_base_branch_in_effect(capsys, tmp_path, seed):
    configured = Adding(tmp_path, seed, local_config={"orchestrator.base": "uat"})
    path, _ = configured.addable("on-uat", base="uat")

    assert add(capsys, configured, "on-uat")[:2] == (0, path + "\n")


def test_add_runs_the_sweep_first_and_reports_it_on_stderr(capsys, adding):
    q3 = adding.quick("q3", 11, 49)
    path, _ = adding.addable("after")

    assert add(capsys, adding, "after") == (
        0, path + "\n", "removed side checkout %s\ndeleted branch quick/11-q3\n" % q3)


def test_add_carries_on_when_its_sweep_fails(capsys, adding):
    adding.quick("q4", 12, 50)
    adding.seed.fail("adapter_prs_merged", "HTTP 502")
    path, _ = adding.addable("after2")

    code, out, err = add(capsys, adding, "after2")
    assert (code, out) == (0, path + "\n")
    assert err.endswith("orch: 1 checkout(s) could not be checked - nothing was removed\n"
                        "orch: the finished sweep failed - carrying on with add\n")
    assert "quick/12-q4" in adding.git.branches


USAGE = "orch: usage: orch.sh side-checkout add <slug> [--issue N]\n"


@pytest.mark.parametrize("argv,err", [
    ((), USAGE),
    (("badissue", "--issue", "12a"), "orch: --issue wants a plain issue number, got: 12a\n"),
    (("badissue", "--bogus"), "orch: unknown side-checkout add flag: --bogus (want --issue)\n"),
    (("!!!",), "orch: slug is empty after normalisation\n"),
], ids=["no-slug", "not-plain", "flag", "empty-normalised"])
def test_add_refuses_a_bad_command_line_before_any_sweep_or_worktree(capsys, adding, argv, err):
    adding.quick("q", 13, 51)

    assert add(capsys, adding, *argv) == (1, "", err)
    assert "quick/13-q" in adding.git.branches


class RecordingGit(FakeGit):
    """The FakeGit, keeping in <asked> each fetch and each worktree add,
    removal and prune it was asked for: the operation's name, then its
    arguments."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.asked = []

    def fetch_branch(self, branch):
        self.asked.append(("fetch_branch", branch))
        return super().fetch_branch(branch)

    def worktree_add_detached(self, path, ref):
        self.asked.append(("worktree_add_detached", path, ref))
        return super().worktree_add_detached(path, ref)

    def worktree_remove(self, path):
        self.asked.append(("worktree_remove", path))
        return super().worktree_remove(path)

    def worktree_prune(self):
        self.asked.append(("worktree_prune",))
        return super().worktree_prune()


def test_add_refuses_a_path_that_exists(capsys, adding):
    path, _ = adding.addable("stray")
    os.makedirs(path)

    assert add(capsys, adding, "stray") == (
        1, "", "no finished side checkouts\norch: side checkout %s already exists\n" % path)


def test_add_refuses_the_path_of_a_live_side_checkout_as_one_that_exists(capsys, adding):
    adding.addable("live")
    path = adding.quick("live", 14, 52, state="open")

    code, out, err = add(capsys, adding, "live")
    assert (code, out) == (1, "")
    assert err.endswith("orch: side checkout %s already exists\n" % path)


def test_add_refuses_a_path_git_still_records_a_deleted_worktree_at_naming_the_remedies(
        capsys, tmp_path, seed):
    recording = Adding(tmp_path, seed, cls=RecordingGit)
    recording.addable("gone")
    path = recording.stale("gone")

    assert add(capsys, recording, "gone") == (
        1, "", "no finished side checkouts\n"
        "orch: side checkout %s is gone from disk, but git still records a worktree there -"
        " run git worktree remove %s, or git worktree prune, then add it again\n" % (path, path))
    assert recording.git.asked == []
    assert not (tmp_path / "git-dir" / "info" / "exclude").exists()


def test_add_dies_when_the_worktree_list_cannot_be_read_fetching_and_adding_nothing(
        capsys, tmp_path, seed):
    recording = Adding(tmp_path, seed, cls=RecordingGit)
    recording.addable("unlisted")
    recording.git.seed("worktree_list", answer=None)

    assert add(capsys, recording, "unlisted") == (
        1, "", "orch: could not read the checkouts - nothing was removed\n"
        "orch: the finished sweep failed - carrying on with add\n" + UNREADABLE)
    assert recording.git.asked == []


class RemovingGit(FakeGit):
    """The FakeGit whose worktree removal, where it goes through, takes the
    folder and its worktree-list entry with it, as git's does."""

    def worktree_remove(self, path):
        refused = super().worktree_remove(path)
        if refused is None:
            shutil.rmtree(path)
            self.seed("worktree_list",
                      answer=[listed for listed in self.worktree_list() if listed.path != path])
        return refused


def test_add_reuses_the_slug_of_a_finished_side_checkout_its_own_sweep_removed(
        capsys, tmp_path, seed):
    removing = Adding(tmp_path, seed, cls=RemovingGit)
    removing.quick("again", 15, 53)
    path, _ = removing.addable("again")

    assert add(capsys, removing, "again") == (
        0, path + "\n", "removed side checkout %s\ndeleted branch quick/15-again\n" % path)


def test_add_dies_when_the_base_branch_cannot_be_fetched_passing_git_s_error_on(
        capsys, adding):
    path, _ = adding.addable("nofetch")
    adding.git.at(adding.main).seed(
        "fetch_branch", "main",
        answer=GitFailure(128, "fatal: couldn't find remote ref refs/heads/main\n"))

    code, out, err = add(capsys, adding, "nofetch")
    assert (code, out) == (1, "")
    assert err.endswith(
        "fatal: couldn't find remote ref refs/heads/main\n"
        "orch: could not fetch base branch main from origin - no side checkout was made\n")
    assert not os.path.exists(path)


def test_add_dies_when_git_refuses_the_worktree_passing_git_s_error_on(capsys, adding):
    path, _ = adding.addable("refused")
    adding.git.at(adding.main).seed("worktree_add_detached", path, "refs/remotes/origin/main",
                                    answer=GitFailure(128, "fatal: invalid reference\n"))

    code, out, err = add(capsys, adding, "refused")
    assert (code, out) == (1, "")
    assert err.endswith("fatal: invalid reference\norch: could not add side checkout %s\n" % path)


@pytest.mark.parametrize("breaks", ["no-git-folder", "unwritable"])
def test_a_marker_that_cannot_be_written_takes_the_fresh_worktree_back_out(
        capsys, tmp_path, seed, breaks):
    recording = Adding(tmp_path, seed, cls=RecordingGit)
    path, marker = recording.addable("nomarker")
    recording.git.at(recording.main).seed("worktree_remove", path, answer=None)
    if breaks == "no-git-folder":
        recording.git.at(path).seed("absolute_git_dir", answer=None)
    else:
        marker.mkdir()

    code, out, err = add(capsys, recording, "nomarker")
    assert (code, out) == (1, "")
    assert err.endswith("orch: could not write the side-checkout marker - removed %s again\n"
                        % path)
    removals = [asked for asked in recording.git.asked if asked[0] == "worktree_remove"]
    assert removals == [("worktree_remove", path)]


# --- the side checkout's name for a picked-up issue -----------------------------


@pytest.mark.parametrize("title,slug", [
    ("Agent settings: repeated kind/host switches and duplicated listing remedy builders"
     " (9 findings)", "agent-settings-repeated-kind-host"),
    ("Fix the widget", "fix-the-widget"),
    ("Aaaaaaaaaabbbbbbbbbbccccccccccddddddddddeeeee rest",
     "aaaaaaaaaabbbbbbbbbbccccccccccdddddddddd"),
    ("!!! ???", "untitled"),
], ids=["long", "short", "long-first-word", "punctuation"])
def test_the_short_slug_is_whole_words_of_at_most_40_characters(title, slug):
    assert side_checkout.short_slug(title) == slug


@pytest.mark.parametrize("taken,name", [
    ((), "fix-gadget"),
    (("fix-gadget",), "fix-gadget-31"),
    (("fix-gadget", "fix-gadget-31"), "fix-gadget-31-2"),
], ids=["free", "slug-taken", "issue-name-taken"])
def test_a_clash_moves_on_to_the_issue_numbered_name_then_its_counted_ones(
        clone, tmp_path, taken, name):
    for entry in taken:
        (tmp_path / ".orchestrator" / "checkouts" / entry).mkdir(parents=True)

    assert side_checkout.side_checkout_free_slug(clone.git, clone.main, "Fix gadget", "31") == name


@pytest.mark.parametrize("on_disk,stale,name", [
    ((), ("fix-gadget",), "fix-gadget-31"),
    (("fix-gadget",), ("fix-gadget-31",), "fix-gadget-31-2"),
], ids=["slug-stale", "issue-name-stale"])
def test_a_name_git_still_records_a_deleted_worktree_at_counts_as_a_clash_and_is_not_cleared(
        tmp_path, seed, on_disk, stale, name):
    recording = Clone(tmp_path, seed, cls=RecordingGit)
    for entry in on_disk:
        (tmp_path / ".orchestrator" / "checkouts" / entry).mkdir(parents=True)
    for entry in stale:
        recording.stale(entry)

    assert side_checkout.side_checkout_free_slug(
        recording.git, recording.main, "Fix gadget", "31") == name
    assert recording.git.asked == []


def test_a_worktree_list_that_cannot_be_read_kills_the_name_choice(capsys, clone):
    clone.git.seed("worktree_list", answer=None)

    assert outcome(capsys, lambda: side_checkout.side_checkout_free_slug(
        clone.git, clone.main, "Fix gadget", "31")) == (1, "", UNREADABLE)


def test_a_plain_file_in_the_side_checkouts_directory_counts_as_a_clash(clone, tmp_path):
    (tmp_path / ".orchestrator" / "checkouts" / "fix-sprocket").mkdir(parents=True)
    (tmp_path / ".orchestrator" / "checkouts" / "fix-sprocket-33").write_text("")

    assert side_checkout.side_checkout_free_slug(
        clone.git, clone.main, "Fix sprocket", "33") == "fix-sprocket-33-2"


# --- the lookups ---------------------------------------------------------------------


def test_the_side_checkout_for_an_issue_is_the_one_whose_marker_records_it(clone):
    clone.add("other", "quick/8-other", marker="8\n")
    seven = clone.add("seven", "quick/7-seven", marker="7\n")

    assert side_checkout.side_checkout_for_issue(clone.git, "7") == seven


def test_the_lookup_opens_each_side_checkout_s_git_pointer_once(clone, monkeypatch):
    other = clone.add("other", "quick/8-other", marker="8\n")
    seven = clone.add("seven", "quick/7-seven", marker="7\n")
    opened = opens_tally(monkeypatch)

    side_checkout.side_checkout_for_issue(clone.git, "7")

    assert [opened[os.path.join(path, ".git")] for path in (other, seven)] == [1, 1]


def test_no_side_checkout_records_an_absent_issue(clone):
    clone.add("seven", "quick/7-seven", marker="7\n")
    clone.add("bare", "quick/9-bare", marker="")

    assert side_checkout.side_checkout_for_issue(clone.git, "9") is None


def test_a_side_checkout_whose_directory_is_missing_records_no_issue(clone, tmp_path):
    missing = str(tmp_path / ".orchestrator" / "checkouts" / "gone")
    clone.worktrees.append(Worktree(missing, "quick/7-gone"))

    assert side_checkout.side_checkout_for_issue(clone.git, "7") is None


def test_a_ticket_worktree_carrying_a_copied_marker_is_no_side_checkout_for_its_issue(
        clone, tmp_path):
    copied = linked_worktree(tmp_path, wt_dir(tmp_path, 41), "7\n")
    clone.worktrees.append(Worktree(copied, "main--t41"))

    assert side_checkout.side_checkout_for_issue(clone.git, "7") is None


def test_no_side_checkout_is_found_when_the_checkouts_cannot_be_read(clone):
    clone.add("seven", "quick/7-seven", marker="7\n")
    clone.git.seed("worktree_list", answer=None)

    assert side_checkout.side_checkout_for_issue(clone.git, "7") is None
