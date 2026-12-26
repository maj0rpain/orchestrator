"""The combining of approved PRs into one batch commit (orch.merge_batch),
against real git: each case builds a clone whose PR heads are commits beside its
main, combines them, and reads the batch commit back with git itself. Only a
failure to make a commit is seeded, on FakeGit."""
from __future__ import annotations

import pytest

from conftest import commit_of, committed, git_identity, git_repo, run_git, worktree_add
from orch.gh import GhFailed
from orch.git import NO_GIT_REASON
from orch.git_fake import FakeGit
from orch.merge_approval import QueuedPr
from orch.merge_batch import combined, conflicts
from orch.queue_work import LeftOut

SHARED = "one\ntwo\nthree\n"
MISSING = "1" * 40


class Clone:
    """A clone on its branch main, whose tip <base> is one commit ahead of
    <first>, the commit PRs are cut from unless a case says otherwise."""

    def __init__(self, root):
        self.root = root
        self.git = git_repo(root)
        git_identity(root)
        run_git(root, "checkout", "-qb", "main")
        self.first = committed(root, {"shared.txt": SHARED, "base.txt": "old\n"}, "first")
        self.base = committed(root, {"base.txt": "new\n"}, "second")

    def pr(self, number, files, start=None):
        """PR #<number>, whose one commit writes <files> on <start>, by default
        <first>. main is checked out again after."""
        run_git(self.root, "checkout", "-q", "--detach", start or self.first)
        head = committed(self.root, files, "work of %d" % number)
        run_git(self.root, "checkout", "-q", "main")
        return queued(number, head)

    def merged_in_turn(self, prs):
        """The tree `git merge` gives for <prs> one after another on <base>, in
        a worktree of its own, which is removed again."""
        turn = self.root.parent / "turn"
        run_git(self.root, "worktree", "add", "-q", "--detach", str(turn), self.base)
        for pr in prs:
            run_git(turn, "merge", "-q", "--no-ff", "--no-edit", pr.head)
        tree = commit_of(turn, "HEAD^{tree}")
        run_git(self.root, "worktree", "remove", "--force", str(turn))
        return tree

    def merges(self, commit):
        """The PR head each merge of the batch <commit> brought in, the first
        merge first, down to <base>."""
        chain = run_git(self.root, "rev-list", "--reverse", "--first-parent", "--parents",
                        "%s..%s" % (self.base, commit))
        return [line.split()[2] for line in chain.splitlines()]


def queued(number, head):
    """PR #<number> of the merge queue at <head>, free to be merged."""
    return QueuedPr(issue=number, number=number, title="", branch="orch/%d-work" % number, base="main",
                    head=head, human=False, busy=False, syncing=False)


def joins(pr):
    """Why <pr> may not join the batch: it may."""
    return None


class Asked:
    """Says why a PR may not join a batch by <reasons>, by number, None for any
    other, and keeps the numbers it was <asked> of, in order."""

    def __init__(self, reasons=()):
        self.reasons = dict(reasons)
        self.asked = []

    def __call__(self, pr):
        self.asked.append(pr.number)
        return self.reasons.get(pr.number)


def outside_objects(root):
    """Every file under <root> with its bytes, but for git's object store: in a
    clone its checkout's files, and its branches, HEADs and indexes, those of
    its worktrees among them."""
    store = root / ".git" / "objects"
    return {path: path.read_bytes() for path in root.rglob("*")
            if path.is_file() and store not in path.parents}


@pytest.fixture
def clone(tmp_path):
    return Clone(tmp_path / "clone")


def test_each_head_is_merged_onto_the_base_in_the_queue_s_order(clone):
    prs = [clone.pr(9, {"nine.txt": "9\n"}), clone.pr(3, {"three.txt": "3\n"}),
           clone.pr(5, {"shared.txt": SHARED + "four\n"})]

    batch = combined(clone.git, clone.base, prs, joins, 20)

    assert (batch.taken, batch.left_out) == (prs, {})
    assert clone.merges(batch.commit) == [pr.head for pr in prs]
    assert commit_of(clone.root, batch.commit + "^{tree}") == clone.merged_in_turn(prs)


def test_a_pr_that_conflicts_leaves_no_trace_and_the_next_is_tried(clone):
    first = clone.pr(3, {"three.txt": "3\n"})
    on_base = clone.pr(4, {"base.txt": "mine\n", "four.txt": "4\n"})
    last = clone.pr(5, {"five.txt": "5\n"})

    batch = combined(clone.git, clone.base, [first, on_base, last], joins, 20)

    assert (batch.taken, batch.left_out) == ([first, last], {4: LeftOut.BATCH_CONFLICT})
    assert clone.merges(batch.commit) == [first.head, last.head]
    assert commit_of(clone.root, batch.commit + "^{tree}") == clone.merged_in_turn([first, last])
    assert on_base.head not in run_git(clone.root, "rev-list", batch.commit).split()


def test_a_conflict_with_the_base_is_told_from_one_with_a_pr_taken_before(clone):
    taken = clone.pr(3, {"shared.txt": "ONE\ntwo\nthree\n"})
    on_batch = clone.pr(4, {"shared.txt": "1\ntwo\nthree\n"})
    on_base = clone.pr(5, {"base.txt": "mine\n"})

    batch = combined(clone.git, clone.base, [taken, on_batch, on_base], joins, 20)

    assert batch.taken == [taken]
    assert batch.left_out == {4: LeftOut.BATCH_CONFLICT, 5: LeftOut.BATCH_CONFLICT}
    assert [conflicts(clone.git, clone.base, pr) for pr in (taken, on_batch, on_base)] == [
        False, False, True]


def test_the_first_pr_conflicting_leaves_the_base_s_commit_with_none_taken(clone):
    on_base = clone.pr(4, {"base.txt": "mine\n"})

    batch = combined(clone.git, clone.base, [on_base], joins, 20)

    assert batch == (clone.base, [], {4: LeftOut.BATCH_CONFLICT})


def test_a_pr_with_a_reason_not_to_join_is_left_out_with_it_and_not_merged(clone):
    first = clone.pr(3, {"three.txt": "3\n"})
    barred = clone.pr(4, {"four.txt": "4\n"})
    last = clone.pr(5, {"five.txt": "5\n"})

    batch = combined(clone.git, clone.base, [first, barred, last],
                     Asked({4: LeftOut.WORKFLOWS}), 20)

    assert (batch.taken, batch.left_out) == ([first, last], {4: LeftOut.WORKFLOWS})
    assert clone.merges(batch.commit) == [first.head, last.head]


def test_the_limit_counts_the_prs_taken_and_those_after_it_are_left_out_unasked(clone):
    on_base = clone.pr(2, {"base.txt": "mine\n"})
    barred = clone.pr(7, {"seven.txt": "7\n"})
    prs = [clone.pr(n, {"%d.txt" % n: "new\n"}) for n in (3, 4, 5)]
    late = clone.pr(6, {"base.txt": "mine too\n"})
    why_left_out = Asked({7: LeftOut.CHECKS_FAILED, 5: LeftOut.CHECKS_RUNNING})

    batch = combined(clone.git, clone.base, [on_base, barred, *prs, late], why_left_out, 2)

    assert why_left_out.asked == [2, 7, 3, 4]
    assert batch.taken == prs[:2]
    assert batch.left_out == {2: LeftOut.BATCH_CONFLICT, 7: LeftOut.CHECKS_FAILED,
                              5: LeftOut.FULL, 6: LeftOut.FULL}
    assert clone.merges(batch.commit) == [pr.head for pr in prs[:2]]


@pytest.mark.parametrize("taken_before", [False, True], ids=["first", "after-another"])
def test_a_head_the_clone_lacks_is_a_failure_and_no_conflict(clone, taken_before):
    before = [clone.pr(3, {"three.txt": "3\n"})] if taken_before else []

    with pytest.raises(GhFailed) as failed:
        combined(clone.git, clone.base, [*before, queued(4, MISSING)], joins, 20)

    assert failed.value.stderr == (
        "git could not merge PR #4: merge-tree: %s - not something we can merge" % MISSING)


def test_a_merge_commit_git_cannot_make_is_a_failure():
    git = FakeGit()
    git.seed("merge_tree", "base", "head", answer="tree")

    with pytest.raises(GhFailed) as failed:
        combined(git, "base", [queued(3, "head")], joins, 20)

    assert failed.value.stderr == "git could not merge PR #3: " + NO_GIT_REASON


def test_no_checkout_s_branch_index_or_files_change(clone):
    side = worktree_add(clone.root, clone.root.parent / "side", "-b", "orch/8-side")
    prs = [clone.pr(3, {"three.txt": "3\n"}), clone.pr(4, {"base.txt": "mine\n"})]
    for checkout in (clone.root, side):
        (checkout / "shared.txt").write_text("staged\n")
        run_git(checkout, "add", "shared.txt")
        (checkout / "shared.txt").write_text("not staged\n")
        (checkout / "untracked.txt").write_text("untracked\n")
    before = outside_objects(clone.root), outside_objects(side)

    batch = combined(clone.git, clone.base, prs, joins, 20)

    assert batch.taken == prs[:1]
    assert (outside_objects(clone.root), outside_objects(side)) == before
