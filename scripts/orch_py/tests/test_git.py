"""The git adapter's operations, each run against a real repository under
pytest's temporary directories - most a private copy per test of a template
built once for this file, the read-only ones built once and shared, the rest
built per test - and against the fake, giving the same answers."""
from __future__ import annotations

import inspect
import os
import shutil
import subprocess

import pytest

from conftest import (FLAG_ECHOED, GLOBAL_CONFIG, TOP_LEVEL_LOOKUP, CountingGit, ReadCountingGit,
                      am_stopped, append_git_config, commit_of, committed, common_dir_git,
                      conflict_edits, copied_origin,
                      died_of, exclude_orchestrator, fresh_loaded, git_argv, git_bytes,
                      git_identity, git_repo, origin_clone, run_git, run_git_failing, stopped_am,
                      tip, worktree_add, wrapped_git, write_staged, wt_dir)
from orch.checkout import BoundCheckout
from orch.git import (Git, GitFailure, RefCommit, Worktree, cannot_start_refusal, git_push_reason,
                      git_push_ref_held, git_reason)
from orch.git_fake import COULD_NOT, FakeGit
from orch.wait import blob_hash

ORIGIN = "https://github.com/fork/widgets.git"


@pytest.mark.parametrize("origin", [ORIGIN, None], ids=["origin", "no-origin"])
def test_origin_url_reads_the_same_from_a_real_repo_and_the_fake(tmp_path, origin):
    real = git_repo(tmp_path, origin)
    fake = FakeGit(remotes={} if origin is None else {"origin": origin})

    assert real.origin_url() == origin
    assert fake.origin_url() == origin


def test_toplevel_reads_the_same_from_a_real_repo_and_the_fake(tmp_path):
    root = tmp_path / "checkout"
    git_repo(root)
    (root / "sub").mkdir()
    fake = FakeGit(toplevel=str(root.resolve()))

    assert Git(cwd=str(root / "sub")).toplevel() == str(root.resolve())
    assert fake.toplevel() == str(root.resolve())


def test_outside_a_repository_there_is_no_toplevel(tmp_path):
    assert Git(cwd=str(tmp_path)).toplevel() is None
    assert FakeGit().toplevel() is None


def test_a_bound_toplevel_reads_another_directory_s_checkout_the_same_from_both(tmp_path):
    root = tmp_path / "checkout"
    git_repo(root)
    (root / "sub").mkdir()
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    sub, top = str(root / "sub"), str(root.resolve())
    fake = FakeGit(checkouts={sub: top})

    assert Git(cwd=str(elsewhere)).at(sub).toplevel() == top
    assert fake.at(sub).toplevel() == top


def test_a_missing_directory_bound_to_has_no_toplevel(tmp_path):
    path = tmp_path / "missing"

    assert Git(cwd=str(tmp_path)).at(str(path)).toplevel() is None
    assert FakeGit().at(str(path)).toplevel() is None


# --- the adapter follows the process's directory -----------------------------
# Only the real adapter runs in a directory and caches its top level, so these
# run against it alone. The path_exists_at test reads the cached top level
# across a change of directory, and the deleted-directory test asks for a top
# level where there is none; the others call config_value and is_branch_name,
# which run in the adapter's own directory and never look the top level up.


@pytest.fixture
def side(tmp_path):
    """A repository with one commit and a worktree S of it on its own branch:
    the repository's root and S."""
    main = tmp_path / "main"
    git_repo(main)
    committed(main, {"a.txt": "a\n"}, "first")
    return main, worktree_add(main, tmp_path / "s", "-b", "s")


def test_an_unpinned_adapter_answers_without_raising_after_leaving_a_removed_worktree(
        side, monkeypatch):
    main, s = side
    monkeypatch.chdir(s)
    git = Git()
    git.config_value("orchestrator.unset")
    monkeypatch.chdir(main)
    shutil.rmtree(s)

    assert git.is_branch_name("main") is True


@pytest.fixture
def two_repos(tmp_path):
    """Two repositories, only the second setting orchestrator.only to
    "second": their roots."""
    first, second = tmp_path / "first", tmp_path / "second"
    git_repo(first)
    git_repo(second)
    run_git(second, "config", "orchestrator.only", "second")
    return first, second


def test_an_unpinned_adapter_reads_the_config_of_the_repository_it_moved_to(
        two_repos, monkeypatch):
    first, second = two_repos
    monkeypatch.chdir(first)
    git = Git()
    git.config_value("orchestrator.only")
    monkeypatch.chdir(second)

    assert git.config_value("orchestrator.only") == "second"


def test_in_a_deleted_directory_the_top_level_reads_fail_without_raising(side, monkeypatch):
    _, s = side
    monkeypatch.chdir(s)
    git = Git()
    git.config_value("orchestrator.unset")
    shutil.rmtree(s)

    # config_value hands git's failure on, never taking it for an unset key,
    # and tree_state hands on the top-level read's.
    assert [isinstance(git.config_value("orchestrator.only"), GitFailure),
            git.text_hash("root /r\n")] == [True, None]
    unread = git.tree_state()
    assert isinstance(unread, GitFailure)
    assert (unread.code, unread.stderr.startswith("fatal:")) == (128, True)


def test_a_pinned_adapter_keeps_reading_its_own_repository_s_config(two_repos, monkeypatch):
    first, second = two_repos
    git = Git(cwd=str(second))
    git.config_value("orchestrator.only")
    monkeypatch.chdir(first)

    assert git.config_value("orchestrator.only") == "second"


def test_an_unpinned_adapter_s_top_level_operation_runs_in_the_repository_it_moved_to(
        two_repos, monkeypatch):
    first, second = two_repos
    committed(first, {"a.txt": "a\n"}, "first")
    committed(second, {"only.txt": "b\n"}, "second")
    monkeypatch.chdir(first)
    git = Git()
    assert git.path_exists_at("HEAD", "only.txt") is False
    monkeypatch.chdir(second)

    assert git.path_exists_at("HEAD", "only.txt") is True


# --- the drift line's operations ---------------------------------------------


# The files each of the audited fixture's two commits holds.
AUDITED_BASE = {"a.md": "a\n", "b.md": "b\n", "sub/d.md": "d\n", "-opt.md": "x\n"}
AUDITED_HEAD = {"a.md": "changed\n", "moved.md": "b\n", "-opt.md": "y\n"}


@pytest.fixture(scope="module")
def audited_template(tmp_path_factory):
    """The audited fixture's repository, built once for the module: its root
    and its two commits' SHAs, oldest first."""
    root = tmp_path_factory.mktemp("audited") / "repo"
    git_repo(root)
    base = committed(root, AUDITED_BASE, "files")
    (root / "b.md").rename(root / "moved.md")
    head = committed(root, {"a.md": "changed\n", "-opt.md": "y\n", "sub/d.md": None}, "changes")
    return root, base, head


@pytest.fixture
def audited(audited_template, tmp_path):
    """A repository whose first commit holds a.md, b.md, sub/d.md and
    -opt.md, then one changing a.md and -opt.md, deleting sub/d.md and
    renaming b.md - a private copy of audited_template: its root, the first
    commit's SHA, and a fake holding the same two trees."""
    template, base, head = audited_template
    root = shutil.copytree(template, tmp_path / "repo", symlinks=True)
    return root, base, FakeGit(commits={base: AUDITED_BASE, head: AUDITED_HEAD}, head=head)


CITED = ["a.md", "b.md", "sub/d.md", "-opt.md", "*.md", ":(glob)**", "missing.md"]


def test_changed_paths_reads_the_same_from_a_real_repo_and_the_fake(audited):
    root, base, fake = audited
    want = {"a.md", "b.md", "sub/d.md", "-opt.md"}

    assert Git(cwd=str(root)).changed_paths(base, CITED) == want
    assert fake.changed_paths(base, CITED) == want


def test_changed_paths_are_from_the_top_whatever_the_directory_and_diff_relative(audited):
    root, base, _ = audited
    run_git(root, "config", "diff.relative", "true")

    assert Git(cwd=str(root / "sub")).changed_paths(base, ["a.md", "sub/d.md"]) \
        == {"a.md", "sub/d.md"}


def test_an_uncommitted_change_is_not_a_changed_path(audited):
    root, _, _ = audited
    (root / "moved.md").write_text("uncommitted\n")
    head = run_git(root, "rev-parse", "HEAD")
    run_git(root, "commit", "-q", "--allow-empty", "-m", "nothing")

    assert Git(cwd=str(root)).changed_paths(head, ["moved.md"]) == set()


def test_changed_paths_fail_for_a_commit_the_clone_lacks_or_an_unborn_head(audited, tmp_path):
    root, _, fake = audited
    unborn = tmp_path / "unborn"
    git_repo(unborn)
    missing = "deadbeef" * 5

    assert Git(cwd=str(root)).changed_paths(missing, ["a.md"]) is None
    assert fake.changed_paths(missing, ["a.md"]) is None
    assert Git(cwd=str(unborn)).changed_paths(missing, ["a.md"]) is None
    assert FakeGit(commits={missing: {}}).changed_paths(missing, ["a.md"]) is None


def test_commit_presence_reads_the_same_from_a_real_repo_and_the_fake(audited):
    root, base, fake = audited
    missing = "deadbeef" * 5
    real = Git(cwd=str(root))

    assert (real.has_commit(base), real.has_commit(missing)) == (True, False)
    assert (fake.has_commit(base), fake.has_commit(missing)) == (True, False)


def test_the_head_commit_read_tells_a_commit_none_and_a_git_failure_apart(audited, tmp_path):
    root, _, fake = audited
    unborn = tmp_path / "unborn"
    git_repo(unborn)
    broken = tmp_path / "broken"
    git_repo(broken)
    append_git_config(broken, "[core\n")
    failed = Git(cwd=str(broken)).head_commit_read()

    assert (Git(cwd=str(root)).head_commit_read(), Git(cwd=str(unborn)).head_commit_read()) == (
        True, False)
    assert (fake.head_commit_read(), FakeGit().head_commit_read()) == (True, False)
    assert (failed.code, git_reason(failed.stderr).startswith("fatal: bad config line")) == (
        128, True)


def test_the_git_reason_is_the_first_non_empty_stderr_line_trimmed():
    assert (git_reason("\n  fatal: detected dubious ownership\nTo add an exception\n"),
            git_reason("git could not be started (No such file or directory)\n"),
            git_reason("")) == (
        "fatal: detected dubious ownership",
        "git could not be started (No such file or directory)", "git gave no reason")


# --- review ci's push-time and no-CI-evidence reads ----------------------------


@pytest.fixture(scope="module")
def tracked(tmp_path_factory):
    """A repository, built once for this file and only read, whose commit one
    holds two workflows, one of them named outside ASCII, a nested one and a
    file in sub/; commit two adds a README. origin/topic's remote-tracking
    ref was updated to one at unix second 1700000060, then to two at
    1700000120, then back to one at 1700000180. Its root and the two SHAs."""
    root = tmp_path_factory.mktemp("tracked") / "repo"
    git_repo(root)
    one = committed(root, {".github/workflows/ci.yml": "on: push\n",
                           ".github/workflows/ci-\u00fc.yml": "on: push\n",
                           ".github/workflows/nested/x.yaml": "x\n",
                           ".github/README.md": "r\n", "sub/keep.txt": "k\n"}, "one")
    two = committed(root, {"README.md": "r\n"}, "two")
    for when, sha in ((60, one), (120, two), (180, one)):
        stamp = "@%d +0000" % (1700000000 + when)
        run_git(root, "update-ref", "-m", "update by push", "refs/remotes/origin/topic", sha,
                env=dict(os.environ, GIT_COMMITTER_DATE=stamp))
    return root, one, two


TOPIC = "refs/remotes/origin/topic"


def test_a_ref_s_verify_reads_the_same_from_a_real_repo_and_the_fake(tracked, where):
    root, _, _ = tracked
    git = adapter(root, where)

    assert alike(git, "ref_exists", TOPIC) is True
    assert fails_alike(git, "ref_exists", "refs/remotes/origin/gone") is False


def test_a_remote_tracking_reflog_reads_newest_first_with_unix_dates_from_both(tracked, where):
    root, one, two = tracked
    git = adapter(root, where)

    assert alike(git, "reflog_dates", TOPIC) == [
        (one, 1700000180), (two, 1700000120), (one, 1700000060)]
    assert fails_alike(git, "reflog_dates", "refs/remotes/origin/gone") is None


def test_a_reflog_s_tips_name_nothing_before_the_entry_that_made_the_ref_in_both(tracked, where):
    root, one, two = tracked
    git = adapter(root, where)

    assert alike(git, "reflog_tips", TOPIC) == {one, two}
    assert fails_alike(git, "reflog_tips", "refs/remotes/origin/gone") is None


LINE_BREAK_TOPICS = [TOPIC + ending for ending in ("\u0085", "\u2028", "\u2029")]
LINE_BREAK_IDS = ["next-line", "line-separator", "paragraph-separator"]
CLONE_TOPICS = [TOPIC, *LINE_BREAK_TOPICS]


@pytest.fixture(scope="module")
def clone_tracked(tmp_path_factory):
    """A repository, built once for this file and only read, each of whose
    remote-tracking refs, TOPIC and those of LINE_BREAK_TOPICS, was made at
    commit one with no reflog entry, as git clone does, then updated to two at
    unix second 1700000060 and to three at 1700000120. Its adapter and the
    three SHAs."""
    root = tmp_path_factory.mktemp("clone-tracked")
    git = git_repo(root)
    one, two, three = (committed(root, {"f.txt": text}, text) for text in "abc")
    for ref in CLONE_TOPICS:
        run_git(root, "-c", "core.logAllRefUpdates=false", "update-ref", ref, one)
        for date, sha in ((1700000060, two), (1700000120, three)):
            run_git(root, "update-ref", ref, sha,
                    env=dict(os.environ, GIT_COMMITTER_DATE="@%d +0000" % date))
    return git, one, two, three


@pytest.mark.parametrize("ref", LINE_BREAK_TOPICS, ids=LINE_BREAK_IDS)
def test_the_reflog_of_a_ref_whose_name_ends_in_a_unicode_line_break_keeps_every_entry(
        clone_tracked, ref):
    git, _, two, three = clone_tracked

    assert alike(git, "reflog_dates", ref) == [(three, 1700000120), (two, 1700000060)]


@pytest.mark.parametrize("ref", CLONE_TOPICS, ids=["ordinary", *LINE_BREAK_IDS])
def test_a_reflog_s_tips_hold_what_its_oldest_entry_moved_the_ref_from_in_both(clone_tracked, ref):
    git, one, two, three = clone_tracked

    assert alike(git, "reflog_tips", ref) == {one, two, three}


def test_a_full_tree_listing_under_a_path_reads_the_same_from_both_from_any_directory(
        tracked, where):
    root, one, two = tracked
    git = adapter(root, where)

    assert alike(git, "tree_names", one, ".github/workflows/") == [
        ".github/workflows/ci-\u00fc.yml", ".github/workflows/ci.yml", ".github/workflows/nested"]
    assert alike(git, "tree_names", two, "docs/") == []
    assert fails_alike(git, "tree_names", "deadbeef" * 5, ".github/workflows/") is None


# --- the scan's, Lines fate's and the default-branch lookup's operations -----
#
# One history, built once for this file, its commits dated a minute apart so
# git's date order is fixed. main: c1 (f.txt "1".."5", old.txt, sub/keep.txt),
# c2 (line 2 to "20"), c3 (line 4 deleted, old.txt deleted), c4 (sub/keep.txt
# only), then m, a --no-ff merge of topic: t1, off c3, line 1 to "10". side,
# off c2, is never merged: s1, line 5 to "50". The PR head p1, off c1, is on
# origin's refs/pull/7/head alone. The checkout is a clone of origin, so it
# holds every branch but not p1.


def dated(root, when, *args):
    """A git run in <root> committing as of minute <when>."""
    stamp = "@%d +0000" % (1700000000 + when * 60)
    run_git(root, *args, env=dict(os.environ, GIT_AUTHOR_DATE=stamp, GIT_COMMITTER_DATE=stamp))
    return run_git(root, "rev-parse", "HEAD")


@pytest.fixture(scope="module")
def history(tmp_path_factory):
    """The history above, never written to: its origin's path, the clone's
    root, and each commit's full SHA by name. A test that fetches into the
    clone takes a private copy, which keeps this origin's URL:
    test_the_pr_head_fetch_brings_in_its_commit_the_same_from_a_real_repo_and_the_fake,
    test_a_branch_fetch_forces_a_remote_ref_off_origin_s_history_to_origin_s_tip
    and the fetching rows of
    test_a_pathless_operation_in_a_subdirectory_answers_as_at_the_top_with_no_lookup."""
    base = tmp_path_factory.mktemp("history")
    origin, author = base / "origin.git", base / "author"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True,
                   stdin=subprocess.DEVNULL)
    subprocess.run(["git", "init", "-q", "-b", "main", str(author)], check=True,
                   stdin=subprocess.DEVNULL)
    sha = {}
    write_staged(author, {"f.txt": "1\n2\n3\n4\n5\n", "old.txt": "x\n", "sub/keep.txt": "k\n"})
    sha["c1"] = dated(author, 1, "commit", "-qm", "c1")
    write_staged(author, {"f.txt": "1\n20\n3\n4\n5\n"})
    sha["c2"] = dated(author, 2, "commit", "-qm", "c2")
    run_git(author, "checkout", "-qb", "side")
    write_staged(author, {"f.txt": "1\n20\n3\n4\n50\n"})
    sha["s1"] = dated(author, 3, "commit", "-qm", "s1")
    run_git(author, "checkout", "-q", "main")
    write_staged(author, {"f.txt": "1\n20\n3\n5\n", "old.txt": None})
    sha["c3"] = dated(author, 4, "commit", "-qm", "c3")
    run_git(author, "checkout", "-qb", "topic")
    write_staged(author, {"f.txt": "10\n20\n3\n5\n"})
    sha["t1"] = dated(author, 5, "commit", "-qm", "t1")
    run_git(author, "checkout", "-q", "main")
    write_staged(author, {"sub/keep.txt": "kk\n"})
    sha["c4"] = dated(author, 6, "commit", "-qm", "c4")
    sha["m"] = dated(author, 7, "merge", "-q", "--no-ff", "topic", "-m", "m")
    run_git(author, "checkout", "-q", "--detach", sha["c1"])
    write_staged(author, {"f.txt": "1\n2\n3\n4\n5 pr\n"})
    sha["p1"] = dated(author, 8, "commit", "-qm", "p1")
    run_git(author, "push", "-q", str(origin), "main", "side", "topic",
            "%s:refs/pull/7/head" % sha["p1"])
    return origin, clone(origin, base / "clone"), sha


def clone(origin, root):
    """A clone of <origin> at <root>, copying none of its objects but those
    its branches reach: its root."""
    subprocess.run(["git", "clone", "-q", "--no-local", str(origin), str(root)], check=True,
                   stdin=subprocess.DEVNULL)
    return root


@pytest.fixture
def where():
    """Run adapter operations from a subdirectory so path/top resolution is
    exercised without running every test twice."""
    return "sub"


def adapter(root, where):
    return Git(cwd=str(root if where == "top" else root / "sub"))


def alike(git, name, *args):
    """<name>(*args) on the real adapter <git>, and on a FakeGit seeded with
    that answer, asserted the same: the answer."""
    answer = getattr(git, name)(*args)
    fake = FakeGit()
    fake.seed(name, *args, answer=answer)
    assert getattr(fake, name)(*args) == answer
    return answer


def fails_alike(git, name, *args):
    """<name>(*args) on the real adapter <git>, a call it cannot make, and on
    a FakeGit nothing was seeded for, asserted the same: the answer."""
    answer = getattr(git, name)(*args)
    assert getattr(FakeGit(), name)(*args) == answer
    return answer


def command_fails_alike(git, name, *args):
    """Command <name>(*args) on the real adapter <git>, a run git refuses,
    asserted a GitFailure with a non-zero status and git's stderr, and a
    FakeGit seeded with it answering the same: the real answer. <name> is
    asserted one of MOVED_COMMANDS."""
    assert name in MOVED_COMMANDS
    failure = alike(git, name, *args)
    assert isinstance(failure, GitFailure)
    assert failure.code != 0 and failure.stderr
    return failure


def push_reason_alike(git, name, *args):
    """<name>(*args), a push git refuses, failing alike on the real adapter
    <git> and the fake, as command_fails_alike asserts: the reason
    git_push_reason derives from its stderr."""
    return git_push_reason(command_fails_alike(git, name, *args).stderr)


# The commands the one failure shape moved from a bool or a reason string.
MOVED_COMMANDS = (
    "merge_abort",
    "reset_hard",
    "clean",
    "rebase_abort",
    "am_abort",
    "checkout_force",
    "fetch_branch",
    "worktree_force_remove",
    "worktree_prune",
    "worktree_add_detached",
    "worktree_unlock",
    "fetch_pr_head",
    "push",
    "push_new_ref",
    "push_new_refs",
    "fetch_prune",
    "push_set_upstream",
    "remote_delete",
    "remote_delete_seen",
)


MAIN = "refs/remotes/origin/main"
MISSING = "deadbeef" * 5


def test_commit_resolution_reads_the_same_from_a_real_repo_and_the_fake(history, where):
    _, root, sha = history
    git = adapter(root, where)

    assert alike(git, "resolve_commit", sha["c2"][:7]) == sha["c2"]
    assert alike(git, "resolve_commit", MAIN) == sha["m"]
    assert fails_alike(git, "resolve_commit", MISSING) is None
    assert fails_alike(git, "resolve_commit", sha["c1"] + "^{tree}") is None
    assert fails_alike(git, "resolve_commit", sha["p1"]) is None


def test_the_pr_head_fetch_brings_in_its_commit_the_same_from_a_real_repo_and_the_fake(
        history, where, tmp_path):
    _, template, sha = history
    git = adapter(shutil.copytree(template, tmp_path / "clone", symlinks=True), where)

    assert alike(git, "fetch_pr_head", "7") is None
    assert git.resolve_commit(sha["p1"]) == sha["p1"]
    assert command_fails_alike(git, "fetch_pr_head", "8").stderr.startswith("fatal: ")


def test_a_branch_fetch_forces_a_remote_ref_off_origin_s_history_to_origin_s_tip(
        history, tmp_path):
    _, template, sha = history
    root = shutil.copytree(template, tmp_path / "clone", symlinks=True)
    run_git(root, "update-ref", "refs/remotes/origin/side", sha["c3"])

    assert Git(cwd=str(root)).fetch_branch("side") is None
    assert run_git(root, "rev-parse", "refs/remotes/origin/side") == sha["s1"]


def test_path_exists_at_reads_the_same_from_a_real_repo_and_the_fake(history, where):
    _, root, sha = history
    git = adapter(root, where)

    assert alike(git, "path_exists_at", MAIN, "sub/keep.txt") is True
    assert alike(git, "path_exists_at", sha["c1"], "old.txt") is True
    assert fails_alike(git, "path_exists_at", MAIN, "old.txt") is False
    assert fails_alike(git, "path_exists_at", MISSING, "f.txt") is False


def hunk_headers(diff):
    return [line for line in diff.text.splitlines() if line.startswith("@@")]


def test_a_file_s_diff_reads_the_same_from_a_real_repo_and_the_fake(history, where):
    _, root, sha = history
    git = adapter(root, where)

    changed = alike(git, "file_diff", sha["c1"], MAIN, "f.txt")
    assert (changed.differs, hunk_headers(changed)) == (True, ["@@ -1,2 +1,2 @@", "@@ -4 +3,0 @@"])
    assert alike(git, "file_diff", sha["c2"], sha["s1"], "sub/keep.txt") == (False, "")
    assert fails_alike(git, "file_diff", MISSING, MAIN, "f.txt") is None


def deleted_then_changed(tmp_path):
    """A repository whose second commit deletes f.txt's line 2 and changes
    its line 4, one unchanged line apart: its root and the two commits."""
    root = tmp_path / "hunks"
    git_repo(root)
    old = committed(root, {"f.txt": "1\n2\n3\n4\n5\n"}, "first")
    new = committed(root, {"f.txt": "1\n3\n40\n5\n"}, "second")
    return root, old, new


# The zero-context hunks of deleted_then_changed's diff: a deletion, then a change.
APART_HUNKS = ["@@ -2 +1,0 @@", "@@ -4 +3 @@"]


def test_a_file_s_diff_keeps_zero_context_hunks_apart_under_diff_inter_hunk_context(tmp_path):
    root, old, new = deleted_then_changed(tmp_path)
    run_git(root, "config", "diff.interHunkContext", "1")

    assert hunk_headers(Git(cwd=str(root)).file_diff(old, new, "f.txt")) == APART_HUNKS


def textconv_driver(root, path, command):
    """<path> in the repository at <root> diffed through a `textconv`
    driver running the sh line <command>, the attribute in the repository's
    own info/attributes, so it shows in no diff."""
    attributes = root / ".git" / "info" / "attributes"
    attributes.parent.mkdir(exist_ok=True)
    attributes.write_text("%s diff=conv\n" % path)
    run_git(root, "config", "diff.conv.textconv", command)


def test_a_file_s_diff_counts_the_file_s_own_lines_under_a_textconv_driver(tmp_path):
    root, old, new = deleted_then_changed(tmp_path)
    textconv_driver(root, "f.txt", "sed p")

    assert hunk_headers(Git(cwd=str(root)).file_diff(old, new, "f.txt")) == APART_HUNKS


def test_name_statuses_read_the_same_from_a_real_repo_and_the_fake(history, where):
    _, root, sha = history
    git = adapter(root, where)

    assert alike(git, "name_status", sha["c2"], sha["c3"], ".") == [("M", "f.txt"),
                                                                    ("D", "old.txt")]
    assert alike(git, "name_status", sha["c3"], sha["c4"], "sub/") == [("M", "sub/keep.txt")]
    assert alike(git, "name_status", sha["c3"], sha["c4"], "f.txt") == []
    assert fails_alike(git, "name_status", MISSING, sha["c4"], ".") is None


def test_git_s_repo_local_variables_read_the_same_from_git_and_the_fake(tmp_path):
    names = alike(Git(cwd=str(tmp_path)), "local_env_vars")

    assert {"GIT_DIR", "GIT_INDEX_FILE", "GIT_WORK_TREE"} <= set(names)
    assert "GIT_TRACE" not in names
    assert FakeGit().local_env_vars() is None


def test_tracked_paths_read_the_same_from_a_real_repo_and_the_fake(tmp_path):
    root = tmp_path / "repo"
    git_repo(root)
    write_staged(root, {"b.md": "b\n", "docs/adr/0001-x.md": "x\n", "docs/a.md": "a\n"})
    (root / "untracked.md").write_text("u\n")
    git = Git(cwd=str(root))

    assert alike(git, "tracked_paths", []) == ["b.md", "docs/a.md", "docs/adr/0001-x.md"]
    assert alike(git, "tracked_paths", [":(exclude)docs/adr"]) == ["b.md", "docs/a.md"]
    assert alike(git, "tracked_paths", ["docs", "missing"]) == ["docs/a.md", "docs/adr/0001-x.md"]
    (tmp_path / "none").mkdir()
    assert fails_alike(Git(cwd=str(tmp_path / "none")), "tracked_paths", []) is None


def test_merge_bases_read_the_same_from_a_real_repo_and_the_fake(history, where):
    _, root, sha = history
    git = adapter(root, where)

    assert alike(git, "merge_base", sha["s1"], MAIN) == sha["c2"]
    assert fails_alike(git, "merge_base", MISSING, MAIN) is None
    assert alike(git, "is_ancestor", sha["t1"], MAIN) is True
    assert fails_alike(git, "is_ancestor", sha["s1"], MAIN) is False
    assert fails_alike(git, "is_ancestor", MISSING, MAIN) is False


def test_an_ancestry_that_cannot_be_judged_reads_apart_from_none_from_both(history, where):
    _, root, sha = history
    git = adapter(root, where)

    assert alike(git, "ancestry", sha["t1"], MAIN) is True
    assert alike(git, "ancestry", sha["s1"], MAIN) is False
    assert fails_alike(git, "ancestry", MISSING, MAIN) is None


# The commit-list logs: (operation, commits of main since c1 touching f.txt,
# by name). The merge m touches f.txt against its first parent alone.
FILE_LOGS = [
    ("file_commits", ["t1", "c3", "c2"]),
    ("first_parent_file_commits", ["m", "c3", "c2"]),
    ("file_commits_oldest_first", ["c2", "c3", "t1"]),
]


@pytest.mark.parametrize("name, commits", FILE_LOGS, ids=[name for name, _ in FILE_LOGS])
def test_a_file_s_commit_list_reads_the_same_from_a_real_repo_and_the_fake(
        history, where, name, commits):
    _, root, sha = history
    git = adapter(root, where)

    assert alike(git, name, MAIN, sha["c1"], "f.txt") == [sha[c] for c in commits]
    assert alike(git, name, MAIN, sha["c4"], "old.txt") == []
    assert fails_alike(git, name, MAIN, MISSING, "f.txt") is None


def test_a_file_s_newest_commit_reads_the_same_from_a_real_repo_and_the_fake(history, where):
    _, root, sha = history
    git = adapter(root, where)

    assert alike(git, "newest_file_commit", MAIN, sha["c1"], "f.txt") == sha["t1"]
    assert alike(git, "newest_file_commit", MAIN, sha["c4"], "old.txt") is None
    assert fails_alike(git, "newest_file_commit", MAIN, MISSING, "f.txt") is None


def test_the_newest_commit_touching_lines_reads_the_same_from_a_real_repo_and_the_fake(
        history, where):
    _, root, sha = history
    git = adapter(root, where)

    assert alike(git, "newest_lines_commit", MAIN, sha["c1"], "f.txt", [(1, 1)]) == [sha["t1"]]
    assert alike(git, "newest_lines_commit", MAIN, sha["c1"], "f.txt", [(3, 3), (2, 2)]) \
        == [sha["c2"]]
    assert alike(git, "newest_lines_commit", MAIN, sha["c1"], "f.txt", [(3, 3)]) == []
    assert fails_alike(git, "newest_lines_commit", MAIN, sha["c1"], "f.txt", [(9, 9)]) is None


def signed(root):
    """HEAD of the repository at <root> written again with a `gpgsig` header
    and moved to: the signed commit's SHA. No signing tool is needed."""
    raw = git_bytes(root, "cat-file", "commit", "HEAD")
    header, _, message = raw.partition(b"\n\n")
    signature = (b"gpgsig -----BEGIN PGP SIGNATURE-----\n \n planted\n"
                 b" -----END PGP SIGNATURE-----")
    commit = subprocess.run(
        git_argv(root, "hash-object", "-t", "commit", "-w", "--stdin"), check=True,
        input=header + b"\n" + signature + b"\n\n" + message, stdout=subprocess.PIPE,
    ).stdout.decode().strip()
    run_git(root, "update-ref", "HEAD", commit)
    return commit


@pytest.fixture(scope="module")
def signature_shown(tmp_path_factory):
    """A repository under `log.showSignature`, built once for this file and
    only read, its `gpg.program` a planted command that prints one line on
    stderr and fails, whose f.txt had line 2 changed by an unsigned commit,
    then line 1 by a signed one: its root, its first commit, and the two later
    commits, newest first."""
    base_dir = tmp_path_factory.mktemp("signature-shown")
    gpg = base_dir / "bin" / "gpg"
    gpg.parent.mkdir()
    gpg.write_text("#!/bin/sh\necho 'gpg: planted verification line' >&2\nexit 1\n")
    gpg.chmod(0o755)
    root = base_dir / "signed"
    git_repo(root)
    base = committed(root, {"f.txt": "1\n2\n"}, "first")
    unsigned = committed(root, {"f.txt": "1\n20\n"}, "second")
    committed(root, {"f.txt": "10\n20\n"}, "third")
    newest = signed(root)
    run_git(root, "config", "gpg.program", str(gpg))
    run_git(root, "config", "log.showSignature", "true")
    return root, base, [newest, unsigned]


def test_a_file_s_commit_list_holds_commits_only_under_log_show_signature(signature_shown):
    root, base, commits = signature_shown

    assert Git(cwd=str(root)).file_commits("HEAD", base, "f.txt") == commits


def test_the_newest_commit_touching_lines_is_found_under_log_show_signature(signature_shown):
    root, base, commits = signature_shown

    assert Git(cwd=str(root)).newest_lines_commit("HEAD", base, "f.txt", [(1, 1)]) \
        == commits[:1]


def test_the_newest_commit_touching_lines_is_found_beside_a_file_named_like_the_revision(
        tmp_path):
    root = tmp_path / "named"
    git_repo(root)
    base = committed(root, {"f.txt": "1\n2\n"}, "first")
    touching = committed(root, {"f.txt": "1\n20\n"}, "second")
    committed(root, {"HEAD": "a file\n"}, "add a file named HEAD")

    assert alike(Git(cwd=str(root)), "newest_lines_commit", "HEAD", base, "f.txt", [(2, 2)]) \
        == [touching]


def test_a_renamed_file_s_commit_list_holds_only_its_current_path_s_under_log_follow(
        tmp_path):
    root = tmp_path / "renamed"
    git_repo(root)
    base = committed(root, {"old.txt": "a\nb\nc\nd\n"}, "first")
    committed(root, {"old.txt": "a\nb\nc\nd\ne\n"}, "edit the old name")
    renamed = committed(root, {"old.txt": None, "new.txt": "a\nb\nc\nd\ne\n"}, "rename")
    run_git(root, "config", "log.follow", "true")

    assert Git(cwd=str(root)).file_commits("HEAD", base, "new.txt") == [renamed]


def test_a_reverse_blame_s_last_seen_commits_read_the_same_from_a_real_repo_and_the_fake(
        history, where):
    _, root, sha = history
    git = adapter(root, where)

    assert alike(git, "blame_last_seen", sha["c1"], MAIN, "f.txt", 4, 4) == [sha["c2"]]
    assert alike(git, "blame_last_seen", sha["c1"], MAIN, "f.txt", 3, 4) \
        == sorted([sha["c2"], sha["m"]])
    assert fails_alike(git, "blame_last_seen", sha["c1"], MAIN, "f.txt", 9, 9) is None
    assert fails_alike(git, "blame_last_seen", MISSING, MAIN, "f.txt", 1, 1) is None


def test_origin_head_s_branch_reads_the_same_from_a_real_repo_and_the_fake(
        history, where, tmp_path):
    _, root, _ = history
    plain = tmp_path / "plain"
    git_repo(plain, ORIGIN)
    (plain / "sub").mkdir()

    assert alike(adapter(root, where), "origin_head_branch") == "main"
    assert fails_alike(adapter(plain, where), "origin_head_branch") is None


def test_origin_head_s_branch_keeps_the_no_break_space_its_name_ends_in(tmp_path):
    root = tmp_path / "named"
    git_repo(root)
    run_git(root, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/foo\u00a0")

    assert alike(Git(cwd=str(root)), "origin_head_branch") == "foo\u00a0"


@pytest.mark.parametrize("name, valid", [("feature/x-1", True), ("a..b", False)])
def test_the_branch_name_check_reads_the_same_from_a_real_repo_and_the_fake(
        history, where, name, valid):
    _, root, _ = history
    git = adapter(root, where)
    check = alike if valid else fails_alike

    assert check(git, "is_branch_name", name) is valid


# --- the verification noun's operations --------------------------------------


@pytest.fixture(scope="module")
def read_only_worked(tmp_path_factory):
    """A repository with one commit, then a staged edit, an unstaged edit, a
    binary file, an untracked file in a sub directory, an ignored file and a
    file under .orchestrator, built once for the module, shared by the tests
    that only read it and never written to: its root. The tests that keep a
    private copy take it from worked:
    test_the_tree_state_follows_tracked_and_untracked_content_but_no_ignored_file,
    test_the_main_checkout_reads_the_same_from_a_worktree_and_the_fake,
    test_the_untracked_nested_repositories_read_the_same_from_a_real_repo_and_the_fake,
    test_the_worktree_list_reads_the_same_from_a_worktree_and_the_fake,
    test_a_worktree_whose_folder_was_deleted_stays_listed_until_it_is_removed,
    test_the_branch_of_another_bound_checkout_reads_the_same_from_a_real_repo_and_the_fake,
    test_a_bound_detached_or_missing_checkout_has_no_current_branch,
    test_a_bound_worktree_s_absolute_git_dir_reads_the_same_from_a_real_repo_and_the_fake,
    test_the_git_dir_probes_read_the_same_from_a_real_repo_and_the_fake,
    test_an_adapter_given_an_environment_runs_git_in_it,
    test_the_current_branch_reads_the_same_from_a_real_repo_and_the_fake,
    test_a_clean_worktree_is_removed_the_same_from_a_real_repo_and_the_fake
    and test_a_dirty_worktree_is_kept_with_git_s_status_and_whole_stderr."""
    root = tmp_path_factory.mktemp("worked") / "worked"
    git_repo(root)
    committed(root, {".gitignore": "ig.log\n", "a.txt": "a\n", "b.txt": "b\n",
                     "sub/keep.txt": "k\n"}, "first")
    write_staged(root, {"a.txt": "a2\n"})
    (root / "b.txt").write_text("b2\n")
    (root / "bin.dat").write_bytes(b"\0\1\2")
    (root / "sub" / "new.txt").write_text("new\n")
    (root / "ig.log").write_text("ignored\n")
    (root / ".orchestrator").mkdir()
    (root / ".orchestrator" / "x").write_text("x\n")
    return root


@pytest.fixture
def worked(read_only_worked, tmp_path):
    """A private copy of read_only_worked's repository, which the test may
    change: its root."""
    return shutil.copytree(read_only_worked, tmp_path / "worked", symlinks=True)


def test_an_unborn_branch_s_tree_state_tracks_untracked_files(tmp_path):
    root = tmp_path / "unborn"
    git_repo(root)
    (root / "new.txt").write_text("new\n")
    git = Git(cwd=str(root))
    first = git.tree_state()
    (root / "new.txt").write_text("newer\n")
    second = git.tree_state()

    assert len(first) == 40 and int(first, 16) >= 0
    assert second != first


def test_the_tree_state_follows_tracked_and_untracked_content_but_no_ignored_file(worked):
    git = Git(cwd=str(worked))
    before = git.tree_state()
    (worked / "ig.log").write_text("ignored again\n")
    (worked / ".orchestrator" / "x").write_text("x again\n")
    unmoved = git.tree_state()
    (worked / "sub" / "new.txt").write_text("newer\n")

    assert (unmoved, git.tree_state() != before) == (before, True)


def test_the_tree_state_is_the_object_name_of_head_the_binary_diff_and_the_untracked_files(
        tmp_path):
    root = tmp_path / "pinned"
    git_repo(root)
    head = committed(root, {"a.txt": "a\n"}, "first")
    (root / "a.txt").write_text("a2\n")
    (root / "new.txt").write_text("new\n")
    diff = git_bytes(root, "diff", "HEAD", "--binary")
    untracked = run_git(root, "hash-object", "new.txt")
    text = b"head %s\n%suntracked new.txt %s\n" % (head.encode(), diff, untracked.encode())

    assert Git(cwd=str(root)).tree_state() == \
        blob_hash(text.decode("utf-8", "surrogateescape"))


def test_an_unborn_branch_s_tree_state_is_the_object_name_of_no_head_and_the_index_diff(
        tmp_path):
    root = a_tracked_file(tmp_path, "unborn")
    (root / "f.txt").write_text("edited\n")
    text = b"head HEAD\nnone\n" + git_bytes(root, "diff", "--binary")

    assert Git(cwd=str(root)).tree_state() == \
        blob_hash(text.decode("utf-8", "surrogateescape"))


def test_the_tree_state_of_a_tree_holding_a_file_named_head_is_read_against_the_head_commit(
        tmp_path):
    root = tmp_path / "born"
    git_repo(root)
    head = committed(root, {"HEAD": "a file\n", "f.txt": "f\n"}, "first")
    write_staged(root, {"f.txt": "staged\n"})
    (root / "f.txt").write_text("edited\n")
    text = b"head %s\n" % head.encode() + git_bytes(root, "diff", "--binary", head)

    assert Git(cwd=str(root)).tree_state() == \
        blob_hash(text.decode("utf-8", "surrogateescape"))


@pytest.mark.parametrize("head_file_tracked", [True, False], ids=["tracked", "untracked"])
def test_an_unborn_branch_s_tree_state_beside_a_file_named_head_holds_the_index_diff(
        tmp_path, head_file_tracked):
    """`rev-parse HEAD` exits 0 there, printing HEAD, so no `none` line
    follows it."""
    root = a_tracked_file(tmp_path, "unborn")
    (root / "HEAD").write_text("a file\n")
    untracked = b"untracked HEAD %s\n" % run_git(root, "hash-object", "HEAD").encode()
    if head_file_tracked:
        run_git(root, "add", "HEAD")
        untracked = b""
    (root / "f.txt").write_text("edited\n")
    text = b"head HEAD\n" + git_bytes(root, "diff", "--binary") + untracked

    assert Git(cwd=str(root)).tree_state() == \
        blob_hash(text.decode("utf-8", "surrogateescape"))


def a_tracked_file(tmp_path, head):
    """A repository holding f.txt, committed when <head> is "born", or only
    added to the index of an unborn branch when it is "unborn": its root."""
    root = tmp_path / head
    git_repo(root)
    write_staged(root, {"f.txt": "f\n"})
    if head == "born":
        run_git(root, "commit", "-qm", "first")
    return root


def external_diff(root):
    """`diff.external` set in <root>'s config to a tool that prints nothing."""
    run_git(root, "config", "diff.external", "true")


def lossy_textconv(root):
    """f.txt diffed in <root> through a `textconv` driver printing only its
    line count."""
    textconv_driver(root, "f.txt", "wc -l <")


@pytest.mark.parametrize("head", ["born", "unborn"])
@pytest.mark.parametrize("reshape", [external_diff, lossy_textconv],
                         ids=["diff-external", "lossy-textconv"])
def test_two_edits_of_a_tracked_file_give_two_tree_states_whatever_the_diff_config(
        tmp_path, head, reshape):
    root = a_tracked_file(tmp_path, head)
    reshape(root)
    git = Git(cwd=str(root))
    (root / "f.txt").write_text("one\n")
    first = git.tree_state()
    (root / "f.txt").write_text("two\n")

    assert git.tree_state() != first


def test_the_tree_state_under_diff_external_is_the_default_config_s(tmp_path):
    root = a_tracked_file(tmp_path, "born")
    (root / "f.txt").write_text("edited\n")
    git = Git(cwd=str(root))
    default = git.tree_state()
    external_diff(root)

    assert git.tree_state() == default


def untracked_tree(tmp_path, names):
    """A repository with one commit and the untracked files <names>, in
    `ls-files` order, each a dangling symlink when its name holds "dangling",
    else a file holding its name: its root."""
    root = tmp_path / "untracked"
    git_repo(root)
    committed(root, {"kept.txt": "k\n"}, "first")
    for name in names:
        if "dangling" in name:
            (root / name).symlink_to(root / "missing")
        else:
            (root / name).write_text(name + "\n")
    return root


def test_an_unhashable_or_newline_named_untracked_file_does_not_break_tree_state(tmp_path):
    root = untracked_tree(tmp_path, ["a\nline.txt", "b-dangling", "c-dangling", "d.txt"])
    git = Git(cwd=str(root))
    first = git.tree_state()
    (root / "d.txt").write_text("changed\n")

    assert len(first) == 40 and int(first, 16) >= 0
    assert git.tree_state() != first


def test_the_tree_state_names_an_unhashable_untracked_file_with_an_empty_hash(tmp_path):
    root = untracked_tree(tmp_path, ["a-dangling"])
    git_repo(root / "nested")
    committed(root / "nested", {"n.txt": "n\n"}, "nested")
    head = run_git(root, "rev-parse", "HEAD")

    assert Git(cwd=str(root)).tree_state() == \
        blob_hash("head %s\nuntracked a-dangling \nuntracked nested/ \n" % head)


def test_the_tree_state_hashes_its_untracked_files_in_one_run_plus_one_per_unhashable_file(
        tmp_path):
    root = untracked_tree(tmp_path, ["a.txt", "b-dangling", "c.txt"])
    git, log = wrapped_git(tmp_path, cwd=root)

    git.tree_state()

    assert log.read_text().splitlines().count("hash-object --stdin-paths") == 2


def git_failing(tmp_path, root, run, failure):
    """wrapped_git's adapter in <root> and its log, where the run logged as
    <run> prints nothing on stdout and ends as <failure> says, and every other
    is the real git's."""
    return wrapped_git(
        tmp_path,
        'if [ "$run" = "%s" ]; then printf %%s \'%s\' >&2; exit %d; fi\nexec "$REAL" "$@"'
        % (run, failure.stderr, failure.code), cwd=root)


UNREADABLE = GitFailure(128, 'error: open("f.txt"): Permission denied\n'
                             "fatal: cannot hash f.txt\n")


def test_a_failed_diff_against_head_fails_the_tree_state_with_no_index_diff(tmp_path):
    root = a_tracked_file(tmp_path, "born")
    git, log = git_failing(tmp_path, root, "diff HEAD", UNREADABLE)

    assert alike(git, "tree_state") == UNREADABLE
    assert "diff --binary" not in log.read_text().splitlines()


def test_a_failed_index_diff_fails_an_unborn_branch_s_tree_state(tmp_path):
    root = a_tracked_file(tmp_path, "unborn")
    git, _ = git_failing(tmp_path, root, "diff --binary", UNREADABLE)

    assert alike(git, "tree_state") == UNREADABLE


@pytest.mark.parametrize("run, failure", [
    ("ls-files --others", GitFailure(129, "fatal: planted listing failure\n")),
    ("hash-object --stdin", GitFailure(3, "fatal: planted hash failure\n")),
    ("hash-object --stdin", GitFailure(0, "warning: planted empty hash\n")),
], ids=["untracked-listing", "final-hash", "final-hash-printing-nothing"])
def test_a_failed_listing_or_final_hash_fails_the_tree_state(tmp_path, run, failure):
    git, _ = git_failing(tmp_path, a_tracked_file(tmp_path, "born"), run, failure)

    assert alike(git, "tree_state") == failure


def test_outside_a_repository_the_tree_state_is_the_top_level_read_s_failure(tmp_path):
    git, log = wrapped_git(tmp_path, cwd=tmp_path)
    failure = alike(git, "tree_state")

    assert isinstance(failure, GitFailure)
    assert (failure.code, failure.stderr.startswith("fatal: not a git repository")) == (128, True)
    assert "diff" not in log.read_text()
    assert FakeGit().tree_state() == GitFailure(1, "")


def test_a_text_s_hash_reads_as_git_s_object_name_and_the_same_from_the_fake(tmp_path):
    # The blob name of "root /r\n", as `git hash-object --stdin` gives it:
    # no repository needed.
    assert alike(Git(cwd=str(tmp_path)), "text_hash", "root /r\n") == \
        "2768d62fb131c996f9397aaddaab1f0600ac4382"


def test_config_value_reads_local_over_global_trims_and_treats_blank_as_none(config_env):
    root, _, real = config_env
    run_git(root, "config", "--global", "orchestrator.parallel", "2")
    run_git(root, "config", "--local", "orchestrator.parallel", "5")
    run_git(root, "config", "--local", "orchestrator.route", "  worktree  ")
    run_git(root, "config", "--local", "orchestrator.blank", "")
    fake = FakeGit(
        local_config={"orchestrator.parallel": "5", "orchestrator.route": "  worktree  ",
                      "orchestrator.blank": ""},
        global_config={"orchestrator.parallel": "2"},
    )

    for key, want in (
        ("orchestrator.parallel", "5"),
        ("orchestrator.route", "worktree"),
        ("orchestrator.blank", None),
        ("orchestrator.unset", None),
    ):
        assert [git.config_value(key) for git in (real, fake)] == [want, want]


@pytest.mark.parametrize("raw, want", [
    ("refs/heads/foo\u00a0", "refs/heads/foo\u00a0"),
    ("\u00a0", "\u00a0"),
    ("\tworktree\t", "worktree"),
    (" \t ", None),
], ids=["ending-in-a-no-break-space", "a-no-break-space-alone", "padded-by-tabs",
        "spaces-and-tabs-only"])
def test_config_value_trims_ascii_whitespace_only_the_same_from_both(config_env, raw, want):
    root, _, real = config_env
    run_git(root, "config", "--local", "orchestrator.key", raw)
    # Not seeded: a seeded answer is returned before the fake's own trim.
    fake = FakeGit(local_config={"orchestrator.key": raw})

    assert [git.config_value("orchestrator.key") for git in (real, fake)] == [want, want]


@pytest.mark.parametrize("scopes, config_file", [
    ({"local"}, ".git/config"),
    ({"local", "global"}, "~/.gitconfig"),
])
def test_a_config_value_git_cannot_read_answers_git_s_refusal_from_a_real_repo_and_the_fake(
        config_env, scopes, config_file):
    root, home, real = config_env
    run_git(root, "config", "--local", "orchestrator.parallel", "5")
    unreadable = {"local": root / ".git" / "config", "global": home / ".gitconfig"}
    for scope in scopes:
        unreadable[scope].write_text("[broken\n")
    fake = FakeGit(local_config={"orchestrator.parallel": "5"}, config_read_fails=scopes)
    fake.seed("config_value", "orchestrator.parallel", answer="5")

    answers = [git.config_value("orchestrator.parallel") for git in (real, fake)]
    # git names the global config by its absolute path, the fake by `~`.
    as_named = [answer._replace(stderr=answer.stderr.replace(str(home), "~"))
                for answer in answers]

    assert as_named == [
        GitFailure(128, "fatal: bad config line 1 in file %s\n" % config_file)] * 2


def test_the_main_checkout_reads_the_same_from_a_worktree_and_the_fake(worked, tmp_path):
    wt = worktree_add(worked, tmp_path / "wt", "-b", "side")

    assert alike(Git(cwd=str(wt)), "main_checkout") == str(worked.resolve())
    assert fails_alike(Git(cwd=str(tmp_path)), "main_checkout") is None


# --- the planning allowlist's dirty-path scan's operation -----------------------


def test_a_bound_checkout_s_dirty_paths_read_the_same_from_a_real_repo_and_the_fake(
        read_only_worked, where, tmp_path):
    path = read_only_worked if where == "top" else read_only_worked / "sub"

    assert alike(Git(cwd=str(tmp_path)).at(str(path)), "dirty_paths") == [
        "a.txt", "b.txt", ".orchestrator/x", "bin.dat", "sub/new.txt",
    ]


def test_outside_a_repository_the_dirty_paths_are_git_s_error_line(tmp_path):
    answer = Git(cwd=str(tmp_path)).dirty_paths()

    assert answer.startswith("fatal: not a git repository")


def test_the_untracked_nested_repositories_read_the_same_from_a_real_repo_and_the_fake(
        worked, where, tmp_path):
    write_staged(worked, {".gitignore": "ignored/\n"})
    for name in ("fixture", "stray/deep/fixture", "ignored"):
        git_repo(worked / name)
    (worked / "stray" / "plain.txt").write_text("plain\n")
    path = worked if where == "top" else worked / "sub"

    assert alike(Git(cwd=str(tmp_path)).at(str(path)), "untracked_repositories") == [
        "fixture/", "stray/deep/fixture/"]


def test_a_tree_with_no_untracked_nested_repository_lists_none(read_only_worked):
    assert alike(Git(cwd=str(read_only_worked)), "untracked_repositories") == []


def test_outside_a_repository_there_is_no_untracked_repository_list(tmp_path):
    assert fails_alike(Git(cwd=str(tmp_path)), "untracked_repositories") is None


# --- the dev width hook's operation -------------------------------------------


@pytest.fixture(scope="module")
def edited_template(tmp_path_factory):
    """The edited fixture's repository, built once for the module: its
    root."""
    root = tmp_path_factory.mktemp("edited") / "edited"
    git_repo(root)
    committed(root, {"kept.md": "k\n", "old.md": "o\n", "gone.md": "g\n"}, "first")
    (root / "kept.md").write_text("k2\n")
    (root / "new" / "deep").mkdir(parents=True)
    (root / "new" / "deep" / "n.md").write_text("n\n")
    run_git(root, "mv", "old.md", "moved.md")
    (root / "gone.md").unlink()
    return root


@pytest.fixture
def edited(edited_template, tmp_path):
    """A repository with one commit, then a modified file, an untracked file
    in a new directory, a renamed file and a deleted file - a private copy of
    edited_template: its root."""
    return shutil.copytree(edited_template, tmp_path / "edited", symlinks=True)


def blob(root, path):
    """<path>'s content hash under <root>, as `git hash-object` names it."""
    return run_git(root, "hash-object", "--", path)


def test_the_dirty_file_hashes_read_the_same_from_a_real_repo_and_the_fake(
        edited, tmp_path, monkeypatch):
    # A rename is listed under its new path; a deleted file and one of another
    # suffix are left out. The process runs from another directory, so the
    # bound checkout's root wins.
    (edited / "run.sh").write_text("r\n")
    (edited / "other.py").write_text("p\n")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    answer = alike(Git().at(str(edited)), "dirty_file_hashes", (".md", ".sh"))

    assert answer == [
        (blob(edited, "kept.md"), "kept.md"),
        (blob(edited, "moved.md"), "moved.md"),
        (blob(edited, "new/deep/n.md"), "new/deep/n.md"),
        (blob(edited, "run.sh"), "run.sh"),
    ]


# Names the hash run's line format could misread: quotes, a backslash,
# spaces, a trailing CR, and a name invalid in UTF-8.
ODD_NAMES = ['q"uote.md', '"lead.md', "back\\slash.md", " sp ace .md", "cr.md\r",
             os.fsdecode(b"bad\xff.md")]


def test_odd_names_are_listed_and_hashed_as_they_are(tmp_path):
    root = tmp_path / "odd"
    git_repo(root)
    for k, name in enumerate(ODD_NAMES):
        (root / name).write_text("%d\n" % k)

    answer = Git().at(str(root)).dirty_file_hashes((".md", ".md\r"))

    assert sorted(answer, key=lambda pair: pair[1]) == sorted(
        ((blob(root, name), name) for name in ODD_NAMES), key=lambda pair: pair[1])


def test_a_name_holding_a_newline_or_an_unreadable_file_is_left_out(tmp_path):
    root = tmp_path / "skips"
    git_repo(root)
    (root / "a\nline.md").write_text("n\n")
    (root / "z-after.md").write_text("z\n")
    unreadable = root / "b-unreadable.md"
    unreadable.write_text("u\n")
    unreadable.chmod(0)
    try:
        answer = Git().at(str(root)).dirty_file_hashes((".md",))
    finally:
        unreadable.chmod(0o644)

    kept = ["z-after.md"] if os.geteuid() != 0 else ["b-unreadable.md", "z-after.md"]
    assert answer == [(blob(root, name), name) for name in kept]


def test_one_status_and_one_hash_run_list_any_number_of_dirty_files(edited, tmp_path):
    git, log = wrapped_git(tmp_path)

    assert len(git.at(str(edited)).dirty_file_hashes((".md",))) == 3
    assert log.read_text() == "status --porcelain\nhash-object --stdin-paths\n"


def test_a_clean_tree_lists_nothing_with_no_hash_run(tmp_path):
    root = tmp_path / "clean"
    git_repo(root)
    committed(root, {"a.md": "a\n"}, "first")
    git, log = wrapped_git(tmp_path)

    assert git.at(str(root)).dirty_file_hashes((".md",)) == []
    assert log.read_text() == "status --porcelain\n"


def test_dirty_files_all_of_other_suffixes_list_nothing_with_no_hash_run(edited, tmp_path):
    git, log = wrapped_git(tmp_path)

    assert git.at(str(edited)).dirty_file_hashes((".sh",)) == []
    assert log.read_text() == "status --porcelain\n"


def test_a_failed_status_lists_no_dirty_file_hashes_from_both(tmp_path):
    assert fails_alike(Git().at(str(tmp_path)), "dirty_file_hashes", (".md",)) is None


@pytest.mark.parametrize("hash_run", ["exit 1", '"$REAL" "$@" | sed \'$d\''],
                         ids=["failed", "one-hash-short"])
def test_a_failed_or_short_hash_run_lists_no_dirty_file_hashes(edited, tmp_path, hash_run):
    git, _ = wrapped_git(tmp_path, hash_run)

    assert git.at(str(edited)).dirty_file_hashes((".md",)) is None


# --- the checkout scan's operations ---------------------------------------------


def test_the_worktree_list_reads_the_same_from_a_worktree_and_the_fake(worked, tmp_path):
    run_git(worked, "checkout", "-qb", "trunk")
    wt = worktree_add(worked, tmp_path / "wt", "-b", "side")
    detached = worktree_add(worked, tmp_path / "detached", "--detach")

    assert alike(Git(cwd=str(wt)), "worktree_list") == [
        Worktree(str(worked.resolve()), "trunk"),
        Worktree(str(detached.resolve()), None),
        Worktree(str(wt.resolve()), "side"),
    ]


def test_a_worktree_whose_folder_was_deleted_stays_listed_until_it_is_removed(worked, tmp_path):
    main = worked.resolve()
    run_git(main, "checkout", "-qb", "trunk")
    first = worktree_add(main, tmp_path.resolve() / "first", "-b", "one")
    second = worktree_add(main, tmp_path.resolve() / "second", "-b", "two")
    shutil.rmtree(first)
    shutil.rmtree(second)
    git = Git(cwd=str(main))

    assert alike(git, "worktree_list") == [
        Worktree(str(main), "trunk"), Worktree(str(first), "one"), Worktree(str(second), "two")]
    assert alike(git, "worktree_remove", str(first)) is None
    assert alike(git, "worktree_list") == [
        Worktree(str(main), "trunk"), Worktree(str(second), "two")]


def test_outside_a_repository_there_is_no_worktree_list(tmp_path):
    assert fails_alike(Git(cwd=str(tmp_path)), "worktree_list") is None


def test_the_branch_of_another_bound_checkout_reads_the_same_from_a_real_repo_and_the_fake(
        worked, tmp_path):
    wt = worktree_add(worked, tmp_path / "wt", "-b", "quick/7-bar")

    assert alike(Git(cwd=str(worked)).at(str(wt)), "current_branch") == "quick/7-bar"


def test_a_bound_detached_or_missing_checkout_has_no_current_branch(worked, tmp_path):
    run_git(worked, "checkout", "-q", "--detach")
    git = Git(cwd=str(tmp_path))

    assert fails_alike(git.at(str(worked)), "current_branch") is None
    assert fails_alike(git.at(str(tmp_path / "gone")), "current_branch") is None


def test_a_bound_worktree_s_absolute_git_dir_reads_the_same_from_a_real_repo_and_the_fake(
        worked, tmp_path):
    wt = worktree_add(worked, tmp_path / "wt", "-b", "side")
    git = Git(cwd=str(tmp_path))

    assert alike(git.at(str(wt)), "absolute_git_dir") == \
        str((worked / ".git" / "worktrees" / "wt").resolve())
    assert fails_alike(git.at(str(tmp_path)), "absolute_git_dir") is None
    assert fails_alike(git.at(str(tmp_path / "gone")), "absolute_git_dir") is None


def test_a_git_dir_flag_git_echoes_is_no_git_dir(read_only_worked, tmp_path):
    # A git older than 2.13 does not know the flag: it prints it and exits 0.
    git, _ = wrapped_git(
        tmp_path,
        'case "$*" in *--absolute-git-dir*) echo --absolute-git-dir; exit 0;; esac\n'
        'exec "$REAL" "$@"', cwd=read_only_worked)

    assert git.absolute_git_dir() is None


# --- the edit guard's operations ----------------------------------------------


def test_the_git_dir_probes_read_the_same_from_a_real_repo_and_the_fake(worked, tmp_path):
    wt = worktree_add(worked, tmp_path / "wt", "-b", "probe")
    git = Git(cwd=str(tmp_path))
    common = str((worked / ".git").resolve())

    assert [alike(git.at(str(worked / ".git")), "guard_probe"),
            alike(git.at(str(worked / "sub")), "guard_probe"),
            alike(git.at(str(wt)), "guard_probe"),
            alike(git.at(str(worked)), "bare"),
            alike(git.at(str(wt)), "git_common_dir")] == [
                (True, None), (False, str(worked.resolve())), (False, str(wt.resolve())),
                False, common]


def test_a_bare_repo_is_bare(tmp_path):
    bare = tmp_path / "bare.git"
    subprocess.run(["git", "init", "-q", "--bare", str(bare)], check=True,
                   stdin=subprocess.DEVNULL)

    git = Git(cwd=str(tmp_path)).at(str(bare))

    assert (alike(git, "bare"), alike(git, "guard_probe")) == (True, (True, None))


def test_outside_a_repository_the_git_dir_probes_answer_could_not(tmp_path):
    git = Git().at(str(tmp_path))

    assert [fails_alike(git, name) for name in
            ("guard_probe", "bare", "git_common_dir")] == [(False, None), None, None]


def test_an_adapter_given_an_environment_runs_git_in_it(worked, tmp_path):
    # GIT_DIR in the given environment names worked's repository for a
    # directory in none; the process's own environment has no GIT_DIR.
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    env = dict(os.environ, GIT_DIR=str(worked / ".git"))

    assert Git(env=env).at(str(elsewhere)).git_common_dir() == \
        str((worked / ".git").resolve())


# --- the exclude writer's operation -------------------------------------------


@pytest.mark.parametrize("where", ["top", "sub"])
def test_the_common_dir_reads_the_same_absolute_one_from_a_real_repo_and_the_fake(
        read_only_worked, where):
    expected = str((read_only_worked / ".git").resolve())

    assert alike(adapter(read_only_worked, where), "git_common_dir") == expected


@pytest.mark.parametrize("printed", [FLAG_ECHOED, (".git",), ()],
                         ids=["flag-echoed", "relative", "nothing"])
def test_a_common_dir_git_does_not_print_as_an_absolute_path_is_none(
        read_only_worked, tmp_path, printed):
    git = common_dir_git(tmp_path, *printed, cwd=read_only_worked)

    assert git.git_common_dir() is None


# --- the review pass's operation ------------------------------------------------


def test_the_current_branch_reads_the_same_from_a_real_repo_and_the_fake(worked, where):
    run_git(worked, "checkout", "-qb", "quick/12-foo")

    assert alike(adapter(worked, where), "current_branch") == "quick/12-foo"


def test_an_unborn_branch_is_the_current_branch(tmp_path):
    git_repo(tmp_path / "fresh")
    run_git(tmp_path / "fresh", "symbolic-ref", "HEAD", "refs/heads/first")

    assert alike(Git(cwd=str(tmp_path / "fresh")), "current_branch") == "first"


def test_outside_a_repository_there_is_no_current_branch(tmp_path):
    assert fails_alike(Git(cwd=str(tmp_path)), "current_branch") is None


# --- worktree removal, run in the checkout the adapter is bound to ---------------


def test_a_clean_worktree_is_removed_the_same_from_a_real_repo_and_the_fake(worked, tmp_path):
    wt = worktree_add(worked, tmp_path / "wt", "-b", "side")

    assert alike(Git(cwd=str(tmp_path)).at(str(worked)), "worktree_remove", str(wt)) is None
    assert not wt.exists()
    assert run_git(worked, "rev-parse", "--verify", "refs/heads/side")


def test_a_dirty_worktree_is_kept_with_git_s_status_and_whole_stderr(worked, tmp_path):
    wt = worktree_add(worked, tmp_path / "wt", "-b", "side")
    (wt / "wip.txt").write_text("wip\n")

    assert alike(Git(cwd=str(tmp_path)).at(str(worked)), "worktree_remove", str(wt)) == \
        GitFailure(128, "fatal: '%s' contains modified or untracked files, use --force to"
                        " delete it\n" % wt)
    assert (wt / "wip.txt").exists()


# --- the claim delete's push ------------------------------------------------------


@pytest.fixture(scope="module")
def pushed_template(tmp_path_factory):
    """The pushed fixture's repositories, built once for the module: their
    directory."""
    base = tmp_path_factory.mktemp("pushed")
    origin, root = base / "origin.git", base / "pushing"
    origin_clone(origin, root, "main")
    run_git(root, "checkout", "-qb", "main")
    run_git(root, "commit", "-q", "--allow-empty", "-m", "one")
    run_git(root, "branch", "b")
    run_git(root, "push", "-q", "origin", "main", "b")
    run_git(root, "commit", "-q", "--amend", "--allow-empty", "-m", "two")
    run_git(root, "checkout", "-q", "b")
    run_git(root, "commit", "-q", "--amend", "--allow-empty", "-m", "three")
    return base


@pytest.fixture
def pushed(pushed_template, tmp_path):
    """A clone of a bare origin under tmp_path whose main and b, both pushed,
    were then rewritten in the clone, so pushing either is rejected: the
    clone's root."""
    copied_origin(pushed_template, tmp_path, "pushing")
    return tmp_path / "pushing"


def test_a_push_that_lands_answers_none_from_a_real_repo_and_the_fake(pushed):
    run_git(pushed, "checkout", "-q", "main")

    assert alike(Git(cwd=str(pushed)), "push", "origin", "+main:refs/heads/new") is None
    assert run_git(pushed, "ls-remote", "origin", "refs/heads/new") != ""


def test_a_rejected_push_gives_its_ref_lines_trimmed_and_joined(pushed):
    assert push_reason_alike(Git(cwd=str(pushed)), "push", "origin",
                             "refs/heads/*:refs/heads/*") == (
        "! [rejected]        b -> b (non-fast-forward); "
        "! [rejected]        main -> main (non-fast-forward)")


@pytest.mark.parametrize("stderr, want", [
    ("", "git gave no reason"),
    ("\n  \n\t\n", "git gave no reason"),
    ("To /nope\nfatal: '/nope' does not appear to be a git repository\nfatal: more\n",
     "fatal: '/nope' does not appear to be a git repository"),
    ("error: failed to push\nmore\n", "error: failed to push"),
], ids=["empty", "blank-lines", "fatal", "first-non-empty"])
def test_git_push_reason_extracts_the_first_reason(stderr, want):
    assert git_push_reason(stderr) == want


def test_a_lease_push_lands_once_and_then_is_refused_while_origin_holds_the_ref(pushed):
    git = Git(cwd=str(pushed))
    git_identity(pushed)
    commit = git.empty_commit("orch claim 5", "host: h")

    assert alike(git, "push_new_ref", "origin", commit, "refs/orch/claims/5") is None
    other = git.empty_commit("orch claim 5", "host: other")
    assert "stale info" in push_reason_alike(git, "push_new_ref", "origin", other,
                                             "refs/orch/claims/5")
    assert run_git(pushed.parent / "origin.git", "log", "-1", "--format=%s%n%b",
                   "refs/orch/claims/5") == (
        "orch claim 5\nhost: h")


def test_a_push_of_several_new_refs_lands_whole_or_not_at_all(pushed):
    git = Git(cwd=str(pushed))
    git_identity(pushed)
    commit = git.empty_commit("orch claim", "host: h")
    five, six, seven = ("refs/orch/claims/%d" % n for n in (5, 6, 7))

    assert alike(git, "push_new_refs", "origin", [(commit, five), (commit, six)]) is None
    other = git.empty_commit("orch claim", "host: other")
    reason = push_reason_alike(git, "push_new_refs", "origin", [(other, seven), (other, five)])
    assert git_push_ref_held(reason)
    held = run_git(pushed.parent / "origin.git", "for-each-ref", "--format=%(refname) %(objectname)",
                   "refs/orch/claims")
    assert held.split() == [five, commit, six, commit]


def test_a_push_that_does_not_reach_origin_finds_no_ref_held(pushed):
    git = Git(cwd=str(pushed))
    commit = git.resolve_commit("HEAD")

    assert not git_push_ref_held(push_reason_alike(git, "push_new_refs", "nowhere",
                                                   [(commit, "refs/orch/claims/5")]))


def test_a_pruning_fetch_answers_none_or_git_s_failure_from_a_real_repo_and_the_fake(
        pushed):
    git = Git(cwd=str(pushed))
    refspec = "+refs/heads/*:refs/remotes/origin/*"

    assert alike(git, "fetch_prune", "origin", refspec) is None
    failure = command_fails_alike(git, "fetch_prune", "nope", refspec)
    assert failure.stderr.startswith("fatal: ")


def test_each_ref_s_commit_and_its_time_read_the_same_from_a_real_repo_and_the_fake(retiring):
    git = Git(cwd=str(retiring))
    run_git(retiring, "update-ref", "refs/remotes/origin/orch-batch/release/1", "gone")
    run_git(retiring, "update-ref", "refs/remotes/origin/orch-batches", "gone")
    at = int(run_git(retiring, "log", "-1", "--format=%ct", "gone"))

    assert alike(git, "refs_commits", "refs/remotes/origin/orch-batch") == [
        RefCommit("refs/remotes/origin/orch-batch/release/1", git.resolve_commit("gone"), at)]
    assert alike(git, "refs_commits", "refs/none") == []
    assert fails_alike(Git(cwd=str(retiring.parent)), "refs_commits", "refs/heads") is None


# --- branch retire's operations ----------------------------------------------------


@pytest.fixture(scope="module")
def retiring_template(tmp_path_factory):
    """The retiring fixture's repositories, built once for the module: their
    directory."""
    base = tmp_path_factory.mktemp("retiring")
    origin, root = base / "origin.git", base / "retiring"
    origin_clone(origin, root, "main")
    run_git(root, "checkout", "-qb", "main")
    run_git(root, "commit", "-q", "--allow-empty", "-m", "one")
    run_git(root, "push", "-q", "-u", "origin", "main")
    run_git(root, "branch", "gone")
    return base


@pytest.fixture
def retiring(retiring_template, tmp_path):
    """A clone of a bare origin under tmp_path holding main, pushed and
    tracking origin/main, and gone, never pushed: the clone's root."""
    copied_origin(retiring_template, tmp_path, "retiring")
    return tmp_path / "retiring"


def retiring_fake():
    """The FakeGit holding the local branches the retiring fixture holds."""
    return FakeGit(branches={"main": "refs/remotes/origin/main", "gone": None})


def test_a_local_branch_exists_the_same_from_a_real_repo_and_the_fake(retiring):
    git, fake = Git(cwd=str(retiring)), retiring_fake()

    for name, exists in (("main", True), ("gone", True), ("nope", False)):
        assert (git.branch_exists(name), fake.branch_exists(name)) == (exists, exists)


def test_the_local_branches_list_the_same_from_a_real_repo_and_the_fake(retiring, tmp_path):
    git, fake = Git(cwd=str(retiring)), retiring_fake()
    run_git(retiring, "tag", "tag-only")

    for adapter_ in (git, fake):
        assert adapter_.branch_create("deep/er--t7", "HEAD") is None
        assert adapter_.local_branches() == ["deep/er--t7", "gone", "main"]
    assert Git(cwd=str(tmp_path)).local_branches() is None


def test_a_rename_moves_the_branch_and_its_upstream_the_same_from_a_real_repo_and_the_fake(
        retiring):
    git, fake = Git(cwd=str(retiring)), retiring_fake()

    for adapter_ in (git, fake):
        assert adapter_.branch_rename("main", "kept") is None
        assert (adapter_.branch_exists("main"), adapter_.branch_exists("kept"),
                adapter_.branch_upstream("kept")) == (False, True, "refs/remotes/origin/main")


def test_a_rename_git_refuses_gives_its_status_and_stderr_the_same_from_both(retiring):
    git, fake = Git(cwd=str(retiring)), retiring_fake()
    real = git.branch_rename("nope", "kept")

    assert fake.branch_rename("nope", "kept") == GitFailure(128, "fatal: no branch named 'nope'\n")
    assert real.code == 128
    assert real.stderr.startswith("fatal: ") and "'nope'" in real.stderr
    assert fake.branch_exists("nope") is False


def test_origin_s_answer_for_a_branch_reads_the_same_from_a_real_repo_and_the_fake(
        retiring, tmp_path):
    git = Git(cwd=str(retiring))

    assert alike(git, "origin_has_branch", "main") is True
    assert alike(git, "origin_has_branch", "gone") is False
    run_git(retiring, "remote", "set-url", "origin", str(tmp_path / "nowhere"))
    assert fails_alike(git, "origin_has_branch", "main") is None


def test_origin_has_no_branch_named_by_a_pattern_that_matches_another(retiring):
    run_git(retiring, "push", "-q", "origin", "main:refs/heads/release-1")

    assert Git(cwd=str(retiring)).origin_has_branch("release-*") is False


def test_origin_has_no_branch_whose_name_is_only_the_tail_of_a_deeper_one(retiring):
    run_git(retiring, "push", "-q", "origin", "main:refs/heads/x/refs/heads/deep")

    assert Git(cwd=str(retiring)).origin_has_branch("deep") is False


def test_origin_has_the_exact_branch_beside_a_deeper_one_ending_in_its_name(retiring):
    run_git(retiring, "push", "-q", "origin", "main:refs/heads/x/refs/heads/deep",
            "main:refs/heads/deep")

    assert Git(cwd=str(retiring)).origin_has_branch("deep") is True


def test_a_tracking_push_lands_and_sets_the_upstream(retiring):
    git = Git(cwd=str(retiring))

    assert alike(git, "push_set_upstream", "origin", "refs/heads/gone:refs/heads/gone") is None
    assert (git.origin_has_branch("gone"), git.branch_upstream("gone")) == (
        True, "refs/remotes/origin/gone")


def test_a_remote_delete_removes_origin_s_branch_and_a_refused_one_gives_its_reason(
        retiring):
    git = Git(cwd=str(retiring))
    run_git(retiring, "push", "-q", "origin", "gone")

    assert alike(git, "remote_delete", "origin", "refs/heads/gone") is None
    assert git.origin_has_branch("gone") is False
    assert push_reason_alike(git, "remote_delete", "origin", "refs/heads/main") == (
        "! [remote rejected] main (deletion of the current branch prohibited)")


def test_a_remote_delete_seen_a_commit_spares_a_branch_that_moved_since(retiring):
    git = Git(cwd=str(retiring))
    run_git(retiring, "push", "-q", "origin", "gone")
    seen, moved = git.resolve_commit("gone"), "refs/heads/gone"

    assert "stale info" in push_reason_alike(git, "remote_delete_seen", "origin", moved, "1" * 40)
    assert git.origin_has_branch("gone") is True
    assert alike(git, "remote_delete_seen", "origin", moved, seen) is None
    assert git.origin_has_branch("gone") is False


# --- doctor's flow-upstream check's operation ------------------------------


def test_a_branch_s_upstream_reads_the_same_from_a_real_repo_and_the_fake(retiring):
    git, fake = Git(cwd=str(retiring)), retiring_fake()

    for name, upstream in (("main", "refs/remotes/origin/main"), ("gone", None),
                           ("nope", None)):
        assert (git.branch_upstream(name), fake.branch_upstream(name)) == (upstream, upstream)


def test_an_upstream_whose_name_ends_in_a_no_break_space_keeps_it(retiring):
    run_git(retiring, "push", "-q", "-u", "origin", "gone:refs/heads/foo\u00a0")

    assert Git(cwd=str(retiring)).branch_upstream("gone") == "refs/remotes/origin/foo\u00a0"


# --- scoped git config -------------------------------------------------------


@pytest.fixture
def config_env(tmp_path, monkeypatch):
    """A fresh repo and an isolated throwaway HOME for scoped git config
    parity tests: (repo_root, home_dir, real_git)."""
    root = tmp_path / "cfg-repo"
    home = tmp_path / "cfg-home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    for name in GLOBAL_CONFIG:
        monkeypatch.delenv(name, raising=False)
    real = git_repo(root)
    return root, home, real


def test_config_regexp_returns_empty_mapping_when_no_keys_match(config_env):
    _, _, real = config_env
    fake = FakeGit()

    assert real.config_regexp("local", r"^orchestrator\.") == {}
    assert fake.config_regexp("local", r"^orchestrator\.") == {}


def test_config_regexp_isolates_local_and_global_scopes(config_env):
    root, _, real = config_env
    run_git(root, "config", "--local", "orchestrator.model.implementer", "opus")
    run_git(root, "config", "--global", "orchestrator.model.implementer", "sonnet")
    run_git(root, "config", "--global", "orchestrator.effort.lens", "high")
    fake = FakeGit(
        local_config={"orchestrator.model.implementer": "opus"},
        global_config={
            "orchestrator.model.implementer": "sonnet",
            "orchestrator.effort.lens": "high",
        },
    )

    assert real.config_regexp("local", r"^orchestrator\.") == {
        "orchestrator.model.implementer": "opus",
    }
    assert fake.config_regexp("local", r"^orchestrator\.") == {
        "orchestrator.model.implementer": "opus",
    }
    assert real.config_regexp("global", r"^orchestrator\.") == {
        "orchestrator.model.implementer": "sonnet",
        "orchestrator.effort.lens": "high",
    }
    assert fake.config_regexp("global", r"^orchestrator\.") == {
        "orchestrator.model.implementer": "sonnet",
        "orchestrator.effort.lens": "high",
    }


def test_config_regexp_handles_spaces_valueless_multiline_dups_and_newlines(
    config_env,
):
    root, _, real = config_env
    append_git_config(root, '[orchestrator "model"]\n\tvalueless\n')
    run_git(root, "config", "--local", "orchestrator.model.spaces", "  opus  ")
    run_git(root, "config", "--local", "orchestrator.model.multi", "line1\nline2\n\n")
    run_git(root, "config", "--local", "orchestrator.model.onlynl", "\n\n")
    run_git(root, "config", "--local", "--add", "orchestrator.model.dup", "first")
    run_git(root, "config", "--local", "--add", "orchestrator.model.dup", "second")
    run_git(root, "config", "--local", "other.section.key", "ignored")
    fake = FakeGit(
        local_config=[
            ("orchestrator.model.valueless", None),
            ("orchestrator.model.spaces", "  opus  "),
            ("orchestrator.model.multi", "line1\nline2\n\n"),
            ("orchestrator.model.onlynl", "\n\n"),
            ("orchestrator.model.dup", "first"),
            ("orchestrator.model.dup", "second"),
            ("other.section.key", "ignored"),
        ]
    )

    want = {
        "orchestrator.model.valueless": "",
        "orchestrator.model.spaces": "  opus  ",
        "orchestrator.model.multi": "line1\nline2",
        "orchestrator.model.onlynl": "",
        "orchestrator.model.dup": "second",
    }
    assert real.config_regexp("local", r"^orchestrator\.") == want
    assert fake.config_regexp("local", r"^orchestrator\.") == want


def test_config_set_writes_overwrites_and_isolates_scopes_the_same(config_env):
    _, _, real = config_env
    fake = FakeGit()

    for git in (real, fake):
        assert git.config_set("local", "orchestrator.model.implementer", "opus") is None
        assert git.config_set("local", "orchestrator.model.implementer", "  sonnet  ") is None
        assert git.config_set("global", "orchestrator.model.implementer", "-custom") is None
        assert git.config_regexp("local", r"^orchestrator\.") == {
            "orchestrator.model.implementer": "  sonnet  ",
        }
        assert git.config_regexp("global", r"^orchestrator\.") == {
            "orchestrator.model.implementer": "-custom",
        }


def test_config_set_fails_on_duplicate_keys_the_same(config_env):
    root, _, real = config_env
    run_git(root, "config", "--local", "--add", "orchestrator.model.dup", "first")
    run_git(root, "config", "--local", "--add", "orchestrator.model.dup", "second")
    fake = FakeGit(
        local_config=[
            ("orchestrator.model.dup", "first"),
            ("orchestrator.model.dup", "second"),
        ]
    )

    for git in (real, fake):
        assert git.config_set("local", "orchestrator.model.dup", "third").code == 5
        assert git.config_regexp("local", r"^orchestrator\.") == {
            "orchestrator.model.dup": "second",
        }


def test_config_unset_removes_present_and_duplicate_keys_and_accepts_absent_keys(config_env):
    root, _, real = config_env
    run_git(root, "config", "--local", "--add", "orchestrator.model.dup", "first")
    run_git(root, "config", "--local", "--add", "orchestrator.model.dup", "second")
    run_git(root, "config", "--global", "orchestrator.model.dup", "global-val")
    fake = FakeGit(
        local_config=[
            ("orchestrator.model.dup", "first"),
            ("orchestrator.model.dup", "second"),
        ],
        global_config={"orchestrator.model.dup": "global-val"},
    )

    for git in (real, fake):
        assert git.config_unset("local", "orchestrator.model.absent") is None
        assert git.config_unset("global", "orchestrator.model.absent") is None
        assert git.config_unset("local", "orchestrator.model.dup") is None
        assert git.config_regexp("local", r"^orchestrator\.") == {}
        assert git.config_regexp("global", r"^orchestrator\.") == {
            "orchestrator.model.dup": "global-val",
        }
        assert git.config_unset("global", "orchestrator.model.dup") is None
        assert git.config_regexp("global", r"^orchestrator\.") == {}


def test_config_set_and_unset_fail_on_lock_errors_even_for_absent_keys(config_env):
    root, _, real = config_env
    assert real.config_set("local", "orchestrator.model.closer", "haiku") is None
    lock = root / ".git" / "config.lock"
    lock.write_text("")
    fake = FakeGit(
        local_config={"orchestrator.model.closer": "haiku"},
        config_write_fails={"local"},
    )

    try:
        for git in (real, fake):
            for failed in (git.config_set("local", "orchestrator.model.closer", "opus"),
                           git.config_unset("local", "orchestrator.model.closer"),
                           git.config_unset("local", "orchestrator.model.absent")):
                assert (failed.code,
                        failed.stderr.startswith("error: could not lock config file ")) \
                    == (255, True)
            assert git.config_regexp("local", r"^orchestrator\.") == {
                "orchestrator.model.closer": "haiku",
            }
    finally:
        lock.unlink()


def test_config_regexp_entries_lists_every_match_in_file_order_duplicates_kept(config_env):
    root, _, real = config_env
    run_git(root, "config", "--local", "user.name", "Stale")
    run_git(root, "config", "--local", "--add", "orchestrator.model.dup", "first")
    run_git(root, "config", "--local", "--add", "orchestrator.model.dup", "second")
    run_git(root, "config", "--local", "other.section.key", "ignored")
    fake = FakeGit(local_config=[("user.name", "Stale"), ("orchestrator.model.dup", "first"),
                                 ("orchestrator.model.dup", "second"),
                                 ("other.section.key", "ignored")])

    want = [("user.name", "Stale"), ("orchestrator.model.dup", "first"),
            ("orchestrator.model.dup", "second")]
    pattern = r"^(orchestrator\.|user\.name$)"
    assert real.config_regexp_entries("local", pattern) == want
    assert fake.config_regexp_entries("local", pattern) == want


def test_config_regexp_entries_answers_none_where_git_cannot_read_the_config(config_env):
    root, _, real = config_env
    (root / ".git" / "config").write_text("[broken\n")

    assert (real.config_regexp_entries("local", r"^orchestrator\."),
            real.config_regexp("local", r"^orchestrator\.")) == (None, None)


# --- the ticket nouns' operations: a ticket branch's life, from its fork to its
# --- fast-forward, in its ticket worktree --------------------------------------

PARENT = "orch/4-feature"
TICKET = PARENT + "--t5"
FORKED_KEY = "branch.%s.orchestrator-ticket-parent" % TICKET


@pytest.fixture(scope="module")
def forking_template(tmp_path_factory):
    """The forking fixture's repositories, built once for the module, with no
    worktree: their directory."""
    base = tmp_path_factory.mktemp("forking")
    origin, root = base / "origin.git", base.resolve() / "forking"
    origin_clone(origin, root, PARENT)
    run_git(root, "checkout", "-qb", PARENT)
    committed(root, {"a.txt": "a\n"}, "one")
    run_git(root, "push", "-q", "-u", "origin", PARENT)
    run_git(root, "config", "branch.autoSetupMerge", "always")
    return base


@pytest.fixture
def forking(forking_template, tmp_path):
    """A clone of a bare origin under tmp_path on PARENT, one commit pushed
    and tracking origin's PARENT, with branch.autoSetupMerge always, so only
    an explicit --no-track keeps a new branch from tracking: its root,
    resolved."""
    copied_origin(forking_template, tmp_path, "forking")
    return tmp_path.resolve() / "forking"


def test_a_branch_is_created_at_its_start_tracking_nothing_the_same_from_both(forking):
    git, fake = Git(cwd=str(forking)), FakeGit(branches={PARENT: "refs/remotes/origin/" + PARENT})

    for adapter_ in (git, fake):
        assert adapter_.branch_create(TICKET, "HEAD") is None
        assert (adapter_.branch_exists(TICKET), adapter_.branch_upstream(TICKET)) == (True, None)
    assert tip(forking, TICKET) == tip(forking, PARENT)


def test_a_deleted_branch_takes_its_config_section_with_it_merged_or_not_the_same_from_both(
        forking):
    run_git(forking, "checkout", "-qb", TICKET)
    committed(forking, {"b.txt": "b\n"}, "unmerged")
    run_git(forking, "checkout", "-q", PARENT)
    run_git(forking, "config", FORKED_KEY, PARENT)
    git = Git(cwd=str(forking))
    fake = FakeGit(branches={PARENT: None, TICKET: None}, local_config={FORKED_KEY: PARENT})

    for adapter_ in (git, fake):
        assert adapter_.config_value(FORKED_KEY) == PARENT
        assert adapter_.branch_delete(TICKET) is None
        assert (adapter_.branch_exists(TICKET), adapter_.config_value(FORKED_KEY)) == (False, None)


# --- a new branch checked out, as branch off and branch create fork one ----------


def test_a_new_branch_is_checked_out_at_its_start_tracking_nothing_the_same_from_both(
        forking):
    start = "refs/remotes/origin/" + PARENT
    committed(forking, {"b.txt": "b\n"}, "local only")
    commit = run_git(forking, "rev-parse", start)
    git = Git(cwd=str(forking))
    fake = FakeGit(branches={PARENT: "refs/remotes/origin/" + PARENT})
    fake.seed("resolve_commit", start, answer=commit)

    for adapter_ in (git, fake):
        assert adapter_.checkout_new_branch(TICKET, start) is None
        assert (adapter_.current_branch(), adapter_.branch_upstream(TICKET),
                adapter_.resolve_commit("HEAD")) == (TICKET, None, commit)


# --- an existing branch checked out, as branch create's restart does -------------


def test_an_existing_branch_is_checked_out_beside_a_same_named_tag_the_same_from_both(forking):
    # The tag sits on the newer commit: the branch, never the tag, is taken.
    branched = run_git(forking, "rev-parse", "HEAD")
    run_git(forking, "branch", TICKET)
    committed(forking, {"b.txt": "b\n"}, "two")
    run_git(forking, "tag", TICKET, "HEAD")
    git, fake = Git(cwd=str(forking)), FakeGit(branches={PARENT: None, TICKET: None})

    for adapter_ in (git, fake):
        assert adapter_.checkout_existing_branch(TICKET) is None
        assert adapter_.current_branch() == TICKET
    assert run_git(forking, "rev-parse", "HEAD") == branched


def test_a_worktree_is_added_on_an_existing_branch_the_same_from_a_real_repo_and_the_fake(
        forking):
    run_git(forking, "branch", TICKET)
    path = wt_dir(forking, 5)

    assert alike(Git(cwd=str(forking)), "worktree_add", str(path), TICKET) is None
    assert run_git(path, "symbolic-ref", "HEAD") == "refs/heads/" + TICKET


# --- side-checkout add's operations, run in the main checkout it binds ----------


def test_the_base_fetch_in_a_bound_checkout_moves_its_remote_ref_the_same_from_both(
        forking, tmp_path):
    run_git(forking, "update-ref", "-d", "refs/remotes/origin/" + PARENT)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    git = Git(cwd=str(elsewhere)).at(str(forking))

    assert alike(git, "fetch_branch", PARENT) is None
    assert run_git(forking, "rev-parse", "refs/remotes/origin/" + PARENT) == tip(forking, PARENT)
    assert command_fails_alike(git, "fetch_branch", "nowhere").stderr.startswith("fatal: ")


def test_a_detached_worktree_is_added_at_a_ref_the_same_from_a_real_repo_and_the_fake(
        forking, tmp_path):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    path = forking / ".orchestrator" / "checkouts" / "alpha"

    assert alike(Git(cwd=str(elsewhere)).at(str(forking)), "worktree_add_detached", str(path),
                 "refs/remotes/origin/" + PARENT) is None
    assert run_git(path, "branch", "--show-current") == ""
    assert run_git(path, "rev-parse", "HEAD") == tip(forking, PARENT)
    assert command_fails_alike(Git(cwd=str(elsewhere)).at(str(forking)),
                               "worktree_add_detached", str(path),
                               "HEAD").stderr.startswith("fatal: ")


def test_a_locked_worktree_is_unlocked_the_same_from_a_real_repo_and_the_fake(forking, tmp_path):
    path = tmp_path / "locked"
    run_git(forking, "worktree", "add", "-q", "--detach", "--lock", str(path), "HEAD")
    git = Git(cwd=str(tmp_path)).at(str(forking))

    assert alike(git, "worktree_unlock", str(path)) is None
    assert "locked" not in run_git(forking, "worktree", "list", "--porcelain").split()
    assert command_fails_alike(git, "worktree_unlock", str(path)).stderr.startswith("fatal: ")


# --- the lens bench's operations, run where the adapter is bound -----------------


def test_a_checkout_s_root_is_read_from_a_directory_in_it_the_same_from_both(forking, tmp_path):
    inside = forking / "sub"
    inside.mkdir()

    assert alike(Git(cwd=str(tmp_path)).at(str(inside)), "toplevel_read") == str(forking)


def test_a_root_read_outside_any_checkout_gives_git_s_status_and_stderr(tmp_path, monkeypatch):
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    failed = Git().at(str(tmp_path)).toplevel_read()

    assert failed.code == 128 and failed.stderr.startswith("fatal: ")
    assert FakeGit().at(str(tmp_path)).toplevel_read() == GitFailure(1, "")


def test_a_root_read_of_a_missing_directory_gives_git_s_cannot_change_to(tmp_path):
    missing = tmp_path / "gone"

    assert Git().at(str(missing)).toplevel_read() == GitFailure(
        128, "fatal: cannot change to '%s': No such file or directory\n" % missing)


def test_a_file_is_shown_at_a_revision_as_bytes_the_same_from_both(forking, tmp_path):
    bound_git = Git(cwd=str(tmp_path)).at(str(forking))

    assert alike(bound_git, "show", "HEAD:a.txt") == b"a\n"
    failed = bound_git.show("HEAD:nope.txt")
    assert failed.code == 128 and failed.stderr.startswith("fatal: ")
    assert FakeGit().at(str(forking)).show("HEAD:nope.txt") == GitFailure(1, "")


def test_a_file_is_shown_at_a_revision_beside_a_file_named_like_the_revision_and_path(forking):
    (forking / "HEAD:a.txt").write_text("another file\n")

    assert alike(Git(cwd=str(forking)), "show", "HEAD:a.txt") == b"a\n"


def test_a_dirty_worktree_is_force_removed_then_pruned_the_same_from_both(forking, tmp_path):
    path = tmp_path / "spare"
    run_git(forking, "worktree", "add", "-q", "--detach", str(path), "HEAD")
    (path / "a.txt").write_text("changed\n")
    bound_git = Git().at(str(forking))

    assert alike(bound_git, "worktree_force_remove", str(path)) is None
    assert not path.exists()
    assert command_fails_alike(bound_git, "worktree_force_remove",
                               str(path)).stderr.startswith("fatal: ")
    assert alike(bound_git, "worktree_prune") is None
    assert run_git(forking, "worktree", "list").count("\n") == 0
    assert command_fails_alike(Git().at(str(tmp_path / "nowhere")),
                               "worktree_prune").stderr.startswith("fatal: ")


@pytest.fixture(scope="module")
def forked_template(forking_template, tmp_path_factory):
    """The forked fixture's repositories, built once for the module on a copy
    of forking_template, with no worktree: their directory."""
    base = tmp_path_factory.mktemp("forked")
    copied_origin(forking_template, base, "forking")
    root = base / "forking"
    git_identity(root)
    exclude_orchestrator(root)
    run_git(root, "checkout", "-qb", TICKET)
    committed(root, {"b.txt": "b\n"}, "ticket")
    run_git(root, "checkout", "-q", PARENT)
    committed(root, {"c.txt": "c\n"}, "parent")
    return base


@pytest.fixture
def forked(forked_template, tmp_path):
    """The forking fixture's clone with git's identity set, .orchestrator/
    kept out of git status, TICKET forked from PARENT and one commit on each
    since, PARENT checked out and TICKET in no worktree - a private copy of
    forked_template: its root, resolved."""
    copied_origin(forked_template, tmp_path, "forking")
    return tmp_path.resolve() / "forking"


@pytest.fixture
def landing(forked):
    """The forked fixture's clone with TICKET checked out in its ticket
    worktree, added for each test: (the main checkout, the ticket
    worktree)."""
    wt = wt_dir(forked, 5)
    run_git(forked, "worktree", "add", "-q", str(wt), TICKET)
    return forked, wt


def conflicted(landing):
    """<landing>'s two branches, each with its own edit of a.txt since the
    fork, as conflict_edits makes them: the ticket branch's tip."""
    main, wt = landing
    conflict_edits(wt, main, "a.txt")
    return tip(main, TICKET)


def test_a_ticket_branch_rebases_onto_its_parent_in_its_worktree_the_same_from_both(landing):
    main, wt = landing

    assert alike(Git(cwd=str(main)).at(str(wt)), "rebase", "refs/heads/" + PARENT) is None
    assert run_git(wt, "rev-parse", "HEAD~1") == tip(main, PARENT)


def test_a_conflicting_rebase_stops_on_its_unmerged_paths_and_its_abort_restores_the_tip(
        landing):
    main, wt = landing
    before = conflicted(landing)
    git = Git(cwd=str(main)).at(str(wt))
    stopped = git.rebase("refs/heads/" + PARENT)

    assert stopped.code == 1 and stopped.stderr.startswith("error: could not apply ")
    assert alike(git, "unmerged_paths") == ["a.txt"]
    assert alike(git, "rebase_abort") is None
    assert (tip(main, TICKET), git.unmerged_paths()) == (before, [])
    assert command_fails_alike(git, "rebase_abort").stderr.startswith("fatal: ")


def test_the_parent_fast_forwards_to_its_rebased_ticket_branch_in_its_checkout(landing):
    main, wt = landing
    git = Git(cwd=str(wt))
    git.rebase("refs/heads/" + PARENT)

    assert alike(git.at(str(main)), "merge_ff_only", "refs/heads/" + TICKET) is None
    assert (tip(main, PARENT), run_git(main, "rev-parse", "HEAD")) == (tip(main, TICKET),) * 2


def test_a_parent_that_cannot_fast_forward_is_left_at_its_tip(forked):
    before = tip(forked, PARENT)
    failed = Git().at(str(forked)).merge_ff_only("refs/heads/" + TICKET)

    # git's hint lines ahead of its fatal: line come and go between versions.
    assert failed.code == 128 and "\nfatal: " in "\n" + failed.stderr
    assert tip(forked, PARENT) == before
    assert FakeGit().at(str(forked)).merge_ff_only("refs/heads/" + TICKET) == GitFailure(1, "")


def test_a_branch_is_resolved_as_a_branch_never_as_a_tag_of_its_name(landing):
    # #2337: a tag named as each branch, at the fork point, which is an
    # ancestor of both - only refs/heads/ keeps the branches apart from it.
    main, wt = landing
    fork = run_git(main, "rev-parse", "HEAD~1")
    for name in (PARENT, TICKET, "tag-only"):
        run_git(main, "tag", name, fork)
    git = Git(cwd=str(main))

    assert alike(git, "is_ancestor", "refs/heads/" + TICKET, "refs/heads/" + PARENT) is False
    assert git.branch_exists("tag-only") is False
    assert git.at(str(wt)).rebase("refs/heads/" + PARENT) is None
    assert run_git(wt, "rev-parse", "HEAD~1") == tip(main, PARENT)
    assert git.merge_ff_only("refs/heads/" + TICKET) is None
    assert alike(git, "is_ancestor", "refs/heads/" + TICKET, "refs/heads/" + PARENT) is True


# --- the clean-tree check's and the discard sequence's operations ---------------


def test_a_checkout_s_status_reads_the_same_from_a_real_repo_and_the_fake(landing, tmp_path):
    main, wt = landing
    (wt / "b.txt").write_text("edited\n")
    (wt / "new.txt").write_text("new\n")
    git = Git(cwd=str(tmp_path))

    assert alike(git.at(str(main)), "status") == ""
    assert alike(git.at(str(wt)), "status") == " M b.txt\n?? new.txt\n"


def test_a_checkout_s_short_head_reads_the_same_from_a_real_repo_and_the_fake(forked, tmp_path):
    git = Git(cwd=str(tmp_path))

    assert alike(git.at(str(forked)), "short_head") == run_git(
        forked, "rev-parse", "--short", "HEAD")
    assert fails_alike(git.at(str(tmp_path)), "short_head") is None


def test_a_status_that_cannot_run_gives_git_s_status_and_stderr(tmp_path):
    failed = Git().at(str(tmp_path)).status()

    assert failed.code == 128 and failed.stderr.startswith("fatal: not a git repository")
    assert FakeGit().at(str(tmp_path)).status() == GitFailure(1, "")


def test_an_untracked_file_is_in_the_status_and_dirties_the_tree_under_show_untracked_no(
        tmp_path, capsys):
    root = tmp_path / "untracked"
    git_repo(root)
    committed(root, {"kept.txt": "k\n"}, "first")
    (root / "new.txt").write_text("new\n")
    run_git(root, "config", "status.showUntrackedFiles", "no")
    dirty = "%s is dirty" % root

    assert Git().at(str(root)).status() == "?? new.txt\n"
    assert died_of(capsys, lambda: BoundCheckout.at(Git(), str(root)).require_clean(dirty)) == (
        1, "", "orch: %s\n" % dirty)


def test_a_merge_in_progress_is_seen_and_aborted_the_same_from_a_real_repo_and_the_fake(
        landing):
    main, _ = landing
    conflicted(landing)
    run_git_failing(main, "merge", "-q", TICKET)
    git = Git().at(str(main))

    assert alike(git, "merge_in_progress") is True
    assert alike(git, "merge_abort") is None
    assert fails_alike(git, "merge_in_progress") is False
    assert command_fails_alike(git, "merge_abort").stderr.startswith("fatal: ")


def test_a_stopped_am_is_aborted_the_same_from_a_real_repo_and_the_fake(landing):
    _, wt = landing
    before = stopped_am(wt, "a.txt")
    git = Git().at(str(wt))

    assert alike(git, "am_abort") is None
    assert (am_stopped(wt), commit_of(wt)) == (False, before)
    assert command_fails_alike(git, "am_abort").stderr


def test_a_forced_checkout_drops_tracked_edits_keeping_orig_head_the_same_from_both(landing):
    _, wt = landing
    run_git(wt, "update-ref", "ORIG_HEAD", "HEAD~1")
    before = commit_of(wt), run_git(wt, "rev-parse", "ORIG_HEAD")
    (wt / "b.txt").write_text("edited\n")
    (wt / "new.txt").write_text("new\n")
    git = Git().at(str(wt))

    assert alike(git, "checkout_force") is None
    assert git.status() == "?? new.txt\n"
    assert (commit_of(wt), run_git(wt, "rev-parse", "ORIG_HEAD")) == before


def test_a_forced_checkout_git_refuses_fails_the_same_from_both(tmp_path):
    assert command_fails_alike(Git().at(str(tmp_path)), "checkout_force").stderr.startswith(
        "fatal: ")


def test_a_hard_reset_and_a_clean_discard_tracked_then_untracked_work_the_same_from_both(
        landing):
    _, wt = landing
    (wt / "b.txt").write_text("edited\n")
    (wt / "sub").mkdir()
    (wt / "sub" / "new.txt").write_text("new\n")
    git = Git().at(str(wt))

    assert alike(git, "reset_hard") is None
    assert git.status() == "?? sub/\n"
    assert alike(git, "clean") is None
    assert git.status() == ""


def test_a_nested_repository_outlives_a_plain_clean_but_not_a_nested_one_the_same_from_both(
        landing):
    _, wt = landing
    fixture = wt / "fixture"
    git_repo(fixture)
    git = Git().at(str(wt))

    assert (alike(git, "clean"), fixture.is_dir()) == (None, True)
    assert (alike(git, "clean", True), fixture.exists()) == (None, False)


def test_the_fake_answers_each_form_of_the_clean_as_it_was_seeded():
    fake = FakeGit()
    fake.seed("clean", answer=None)

    assert (fake.clean(), fake.clean(nested=False), fake.clean(nested=True)) == (
        None, None, GitFailure(1, ""))


# --- the merge batch's operations ------------------------------------------------------


def test_the_tree_of_a_clean_merge_and_its_commit_read_the_same_from_both(forked):
    git = Git(cwd=str(forked))
    parent, ticket = tip(forked, PARENT), tip(forked, TICKET)

    tree = alike(git, "merge_tree", parent, ticket)
    commit = alike(git, "merge_commit", tree, parent, ticket, "Merge it")

    assert run_git(forked, "ls-tree", "--name-only", tree).split() == ["a.txt", "b.txt", "c.txt"]
    assert run_git(forked, "log", "-1", "--format=%T %P %s", commit) == (
        "%s %s %s Merge it" % (tree, parent, ticket))
    assert tip(forked, PARENT) == parent


def test_a_merge_tree_that_conflicts_is_told_from_one_git_cannot_make(landing):
    main, _ = landing
    ticket = conflicted(landing)
    git = Git(cwd=str(main))
    parent = tip(main, PARENT)

    assert alike(git, "merge_tree", parent, ticket) is None
    # git exits 1 for a commit it lacks, as it does for a conflict.
    failure = alike(git, "merge_tree", parent, MISSING)
    assert isinstance(failure, GitFailure)
    assert MISSING in failure.stderr
    assert FakeGit().merge_tree(parent, MISSING) == GitFailure(1, "")


def test_a_merge_commit_git_cannot_make_is_a_failure(forked):
    git = Git(cwd=str(forked))
    parent, ticket = tip(forked, PARENT), tip(forked, TICKET)

    failure = alike(git, "merge_commit", MISSING, parent, ticket, "Merge it")
    assert isinstance(failure, GitFailure) and failure.stderr
    assert FakeGit().merge_commit(MISSING, parent, ticket, "Merge it") == GitFailure(1, "")


# --- branch sync's operations ----------------------------------------------------------


def test_a_plain_merge_makes_a_merge_commit_with_git_s_own_message_the_same_from_both(
        forked):
    before = tip(forked, PARENT)

    assert alike(Git().at(str(forked)), "merge_no_edit", "refs/heads/" + TICKET) is None
    assert (run_git(forked, "rev-parse", "HEAD^1"), run_git(forked, "rev-parse", "HEAD^2")) == (
        before, tip(forked, TICKET))
    assert run_git(forked, "log", "-1", "--format=%s") == (
        "Merge branch 'refs/heads/%s' into %s" % (TICKET, PARENT))


def test_a_conflicting_merge_fails_leaving_the_merge_in_progress(landing):
    main, _ = landing
    conflicted(landing)
    before = tip(main, PARENT)
    git = Git().at(str(main))
    failed = git.merge_no_edit("refs/heads/" + TICKET)

    assert failed.code == 1 and git.merge_in_progress() is True
    assert tip(main, PARENT) == before
    assert FakeGit().at(str(main)).merge_no_edit("refs/heads/" + TICKET) == GitFailure(1, "")


def test_the_newest_merge_on_the_first_parent_chain_is_found_under_fix_commits(forked):
    git = Git(cwd=str(forked))
    before = tip(forked, PARENT)
    unmerged = alike(git, "newest_merge_commit", "HEAD", before)
    run_git(forked, "merge", "-q", "--no-edit", "refs/heads/" + TICKET)
    merge = run_git(forked, "rev-parse", "HEAD")
    committed(forked, {"fix.txt": "fix\n"}, "a fix above the merge")

    assert (unmerged, alike(git, "newest_merge_commit", "HEAD", before)) == (None, merge)
    # A merge at or below the excluded ref is passed over.
    assert alike(git, "newest_merge_commit", "HEAD", merge) is None
    assert alike(git, "newest_merge_commit", "HEAD", "HEAD") is None


def test_the_newest_merge_is_found_beside_a_file_named_like_the_revision(forked):
    before = tip(forked, PARENT)
    run_git(forked, "merge", "-q", "--no-edit", "refs/heads/" + TICKET)
    merge = tip(forked, PARENT)
    (forked / "HEAD").write_text("a file\n")

    assert alike(Git(cwd=str(forked)), "newest_merge_commit", "HEAD", before) == merge


def test_a_commit_s_second_parent_reads_the_same_from_both(forked):
    git = Git(cwd=str(forked))
    run_git(forked, "merge", "-q", "--no-edit", "refs/heads/" + TICKET)

    assert alike(git, "second_parent", run_git(forked, "rev-parse", "HEAD")) == tip(forked, TICKET)
    assert fails_alike(git, "second_parent", run_git(forked, "rev-parse", "HEAD^1")) is None
    assert fails_alike(git, "second_parent", "nosuch") is None


def test_the_commits_and_merges_one_side_lacks_read_newest_first_the_same_from_both(forked):
    git = Git(cwd=str(forked))
    before, ticket = tip(forked, PARENT), tip(forked, TICKET)
    run_git(forked, "merge", "-q", "--no-edit", "refs/heads/" + TICKET)
    merge = run_git(forked, "rev-parse", "HEAD")
    fix = committed(forked, {"fix.txt": "fix\n"}, "a fix above the merge")

    assert alike(git, "commits_not_on", "HEAD", before)[:2] == [fix, merge]
    assert ticket in alike(git, "commits_not_on", "HEAD", before)
    assert alike(git, "commits_not_on", before, "HEAD") == []
    assert alike(git, "merges_not_on", "HEAD", before) == [merge]
    assert alike(git, "merges_not_on", "HEAD", merge) == []


@pytest.mark.parametrize("name", ["commits_not_on", "merges_not_on"])
def test_commits_git_cannot_compare_read_as_none_never_as_no_commits(forked, name):
    assert fails_alike(Git(cwd=str(forked)), name, "HEAD", "nosuch") is None


def test_a_first_parent_chain_passes_over_what_a_merge_brought_in_and_stops_at_the_count(
        forked):
    git = Git(cwd=str(forked))
    before = run_git(forked, "rev-parse", "HEAD")
    run_git(forked, "checkout", "-q", "-b", "chain-ticket")
    run_git(forked, "commit", "-q", "--allow-empty", "-m", "ticket")
    run_git(forked, "checkout", "-q", "-")
    run_git(forked, "merge", "-q", "--no-ff", "-m", "merge ticket", "chain-ticket")
    merge = run_git(forked, "rev-parse", "HEAD")

    assert alike(git, "first_parent_commits", "HEAD", 2) == [merge, before]
    assert alike(git, "first_parent_commits", "HEAD", 1) == [merge]
    assert fails_alike(git, "first_parent_commits", "nosuch", 2) is None


def test_the_newest_commit_of_a_chain_that_another_commit_holds_reads_the_same_from_both(
        forked):
    git = Git(cwd=str(forked))
    base, ticket = tip(forked, PARENT), tip(forked, TICKET)
    fork = run_git(forked, "merge-base", base, ticket)
    run_git(forked, "checkout", "-q", "--detach", ticket)
    run_git(forked, "merge", "-q", "--no-edit", base)
    synced = run_git(forked, "rev-parse", "HEAD")
    run_git(forked, "checkout", "-q", PARENT)
    # The base moves on by a merge, whose other side is no commit of its chain.
    run_git(forked, "merge", "-q", "--no-ff", "--no-edit", "refs/heads/" + TICKET)
    moved = tip(forked, PARENT)

    assert alike(git, "newest_chain_commit_in", PARENT, ticket) == fork
    assert alike(git, "newest_chain_commit_in", PARENT, synced) == base
    assert alike(git, "newest_chain_commit_in", PARENT, moved) == moved
    assert fails_alike(git, "newest_chain_commit_in", PARENT, "nosuch") is None


def test_a_chain_that_shares_no_commit_with_another_has_no_newest_one_in_it(forked):
    git = Git(cwd=str(forked))
    run_git(forked, "checkout", "-q", "--orphan", "unrelated")
    run_git(forked, "commit", "-q", "--allow-empty", "-m", "unrelated")

    assert fails_alike(git, "newest_chain_commit_in", PARENT, "unrelated") is None


def test_a_branch_is_fetched_from_and_asked_of_the_remote_named_the_same_from_both(
        retiring, tmp_path):
    git = Git(cwd=str(retiring))
    fork = tmp_path / "fork.git"
    run_git(retiring, "init", "-q", "--bare", str(fork))
    run_git(retiring, "remote", "add", "fork", str(fork))
    run_git(retiring, "push", "-q", str(fork), "main:refs/heads/only-there")

    assert alike(git, "fetch_remote_branch", "fork", "only-there") is None
    assert run_git(retiring, "rev-parse", "refs/remotes/fork/only-there") == tip(retiring, "main")
    assert alike(git, "remote_has_branch", "fork", "only-there") is True
    assert alike(git, "remote_has_branch", "origin", "only-there") is False
    refused = alike(git, "fetch_remote_branch", "origin", "only-there")
    assert refused.code != 0 and refused.stderr.startswith("fatal: ")
    run_git(retiring, "remote", "set-url", "fork", str(tmp_path / "nowhere"))
    assert fails_alike(git, "remote_has_branch", "fork", "only-there") is None


def test_there_is_no_newest_merge_where_git_cannot_read_the_chain(tmp_path):
    assert fails_alike(Git(cwd=str(tmp_path)), "newest_merge_commit", "HEAD", "HEAD~1") is None


# --- where an operation runs: at(path) binds the adapter ----------------------


@pytest.fixture(scope="module")
def bound_template(tmp_path_factory):
    """The bound fixture's two repositories, built once for the module: their
    directory."""
    base = tmp_path_factory.mktemp("bound")
    for name, branch in (("checkout", "bound"), ("other", "elsewhere")):
        root = base / name
        git_repo(root)
        run_git(root, "symbolic-ref", "HEAD", "refs/heads/" + branch)
        committed(root, {"sub/a.txt": branch + "\n"}, branch)
    return base


@pytest.fixture
def bound(bound_template, tmp_path, monkeypatch):
    """Two repositories, each with one commit: <tmp_path>/checkout on branch
    bound, with a sub directory, and <tmp_path>/other on branch elsewhere, the
    process's directory - private copies of bound_template's: checkout's root
    and other's."""
    checkout, other = (shutil.copytree(bound_template / name, tmp_path / name, symlinks=True)
                       for name in ("checkout", "other"))
    monkeypatch.chdir(other)
    return checkout, other


def test_a_bound_adapter_reads_its_checkout_from_a_process_in_another(bound):
    checkout, _ = bound
    git = Git().at(str(checkout))

    assert (git.current_branch(), git.toplevel()) == ("bound", str(checkout.resolve()))


def git_c_refusal(path):
    """What `git -C <path>` answers for a directory it cannot change to: its
    status and stderr."""
    run = subprocess.run(["git", "-C", str(path), "status"], stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    return GitFailure(run.returncode, run.stderr.decode())


@pytest.fixture(params=["missing", "file", "unenterable"])
def unenterable(request, tmp_path):
    """A directory git -C cannot change to: one that does not exist, a
    regular file, or a directory the process may not enter (skipped as root,
    which enters any directory)."""
    path = tmp_path / request.param
    if request.param == "file":
        path.write_text("not a directory\n")
    elif request.param == "unenterable":
        if os.geteuid() == 0:
            pytest.skip("root enters any directory")
        path.mkdir(mode=0)
        request.addfinalizer(lambda: path.chmod(0o755))
    return path


def test_a_bound_directory_git_cannot_change_to_answers_as_git_c_does(unenterable):
    git = Git().at(str(unenterable))
    refusal = git_c_refusal(unenterable)

    assert refusal.code == 128 and "cannot change to" in refusal.stderr
    assert (git.branch_create("b", "HEAD"), git.fetch_branch("main"),
            git.rebase_abort()) == (refusal,) * 3
    assert (git.current_branch(), git.toplevel(), git.resolve_commit("HEAD")) == (None,) * 3


def test_a_relative_bind_resolves_against_the_adapter_s_own_directory(bound):
    checkout, _ = bound

    assert Git(cwd=str(checkout.parent)).at("checkout").current_branch() == "bound"


def test_binding_twice_composes_like_nested_git_c(bound):
    checkout, _ = bound

    assert Git(cwd=str(checkout.parent)).at("checkout").at("sub").toplevel() == \
        str(checkout.resolve())


def test_an_empty_bind_reads_the_adapter_s_own_directory(bound):
    checkout, _ = bound

    assert Git(cwd=str(checkout)).at("").current_branch() == "bound"


def test_a_top_level_operation_bound_to_a_subdirectory_runs_at_its_checkout_s_top(bound):
    checkout, _ = bound
    want = committed(checkout, {"sub/a.txt": "changed\n"}, "change")
    git = Git().at(str(checkout / "sub"))

    assert git.resolve_commit("HEAD") == want
    # Its path read from the top, as it would never be from sub.
    assert git.name_status("HEAD~1", "HEAD", "sub") == [("M", "sub/a.txt")]


def test_a_top_level_operation_of_an_adapter_bound_at_a_known_top_starts_no_lookup(
        history, tmp_path):
    _, root, sha = history
    git, log = wrapped_git(tmp_path)

    assert git.at_top(str(root)).file_diff(sha["c1"], MAIN, "f.txt").differs is True
    assert log.read_text().splitlines() == ["diff --exit-code"]


def test_a_top_level_operation_of_an_adapter_bound_with_at_looks_its_top_up_first(
        history, tmp_path):
    _, root, sha = history
    git, log = wrapped_git(tmp_path)

    assert git.at(str(root)).file_diff(sha["c1"], MAIN, "f.txt").differs is True
    assert log.read_text().splitlines() == [TOP_LEVEL_LOOKUP, "diff --exit-code"]


def test_an_empty_known_top_on_an_unbound_adapter_knows_nothing_as_an_empty_bind(
        history, tmp_path, monkeypatch):
    _, root, sha = history
    monkeypatch.chdir(root / "sub")
    git, log = wrapped_git(tmp_path)
    unbound = git.at_top("")

    assert unbound.directory() == git.at("").directory()
    assert unbound.file_diff(sha["c1"], MAIN, "f.txt").differs is True
    assert log.read_text().splitlines() == [TOP_LEVEL_LOOKUP, "diff --exit-code"]


# The operations that take no path and once ran at the top level, now in the
# adapter's own directory, with arguments each answers in history's clone. Not
# a list of every operation that takes no path.
PATHLESS = {
    "config_value": ("remote.origin.fetch",),
    "is_branch_name": ("feature/x",),
    "resolve_commit": (MAIN,),
    "merge_base": ("refs/remotes/origin/side", MAIN),
    "ancestry": ("refs/remotes/origin/topic", MAIN),
    "origin_head_branch": (),
    "fetch_pr_head": ("7",),
    "fetch_branch": ("side",),
}

# The PATHLESS operations that write to the repository they run in.
PATHLESS_FETCHES = ("fetch_pr_head", "fetch_branch")


@pytest.mark.parametrize("name", PATHLESS)
@pytest.mark.parametrize("binding", ["bound", "unbound"])
def test_a_pathless_operation_in_a_subdirectory_answers_as_at_the_top_with_no_lookup(
        history, tmp_path, monkeypatch, binding, name):
    _, template, _ = history
    if name in PATHLESS_FETCHES:
        root = shutil.copytree(template, tmp_path / "clone", symlinks=True)
    else:
        root = template
    sub = root / "sub"
    git, log = wrapped_git(tmp_path)
    if binding == "bound":
        git = git.at(str(sub))
    else:
        monkeypatch.chdir(sub)
    from_the_top = getattr(Git(cwd=str(root)), name)(*PATHLESS[name])

    assert getattr(git, name)(*PATHLESS[name]) == from_the_top
    assert TOP_LEVEL_LOOKUP not in log.read_text().splitlines()


def pathless_answers(git):
    """Each PATHLESS operation's answer on <git>, by name, a GitFailure as its
    status."""
    answers = {name: getattr(git, name)(*args) for name, args in PATHLESS.items()}
    return {name: answer.code if isinstance(answer, GitFailure) else answer
            for name, answer in answers.items()}


def test_outside_a_checkout_the_pathless_operations_answer_what_needs_none(config_env, tmp_path):
    root, _, _ = config_env
    run_git(root, "config", "--global", "remote.origin.fetch", "from-global")

    assert pathless_answers(Git().at(str(tmp_path))) == {
        "config_value": "from-global", "is_branch_name": True, "resolve_commit": None,
        "merge_base": None, "ancestry": None, "origin_head_branch": None,
        "fetch_pr_head": 128, "fetch_branch": 128}


def test_bound_at_a_removed_directory_the_pathless_operations_fail(tmp_path):
    assert pathless_answers(Git().at(str(tmp_path / "removed"))) == {
        "config_value": 128, "is_branch_name": False, "resolve_commit": None,
        "merge_base": None, "ancestry": None, "origin_head_branch": None,
        "fetch_pr_head": 128, "fetch_branch": 128}


@pytest.mark.parametrize("name", ["resolve_commit", "merge_base", "origin_head_branch"])
def test_a_one_line_read_whose_git_prints_nothing_answers_none(tmp_path, name):
    git, _ = wrapped_git(tmp_path, "exit 0", cwd=tmp_path)

    assert getattr(git, name)(*PATHLESS[name]) is None


def test_an_adapter_s_directory_is_its_bound_one_made_absolute_its_dot_parts_resolved(bound):
    checkout, other = bound

    assert (Git(cwd=str(checkout)).directory(), Git().at("../checkout").directory(),
            Git(cwd=str(checkout)).at("sub").directory(),
            Git(cwd=str(checkout)).at(".").directory()) == (
        str(checkout), str(checkout), str(checkout / "sub"), str(checkout))


def test_an_unbound_adapter_s_directory_is_the_process_s(bound):
    _, other = bound

    assert (Git().directory(), Git().at("").directory()) == (str(other.resolve()),) * 2


def test_a_bound_adapter_whose_git_is_not_on_path_answers_its_failure_values(tmp_path):
    nowhere = tmp_path / "no-git"
    nowhere.mkdir()
    git = Git(env=dict(os.environ, PATH=str(nowhere))).at(str(tmp_path))
    failed = git.branch_create("b", "HEAD")

    assert git.current_branch() is None
    assert failed.code == 127 and failed.stderr.startswith("git could not be started (")


def test_the_cannot_start_refusal_names_the_reason_in_the_adapter_s_own_line():
    failure = GitFailure(127, "git could not be started (No such file or directory)\n")

    assert cannot_start_refusal(failure) == (
        "git could not be started (No such file or directory) - install git and put it on PATH")


def test_the_cannot_start_refusal_names_a_shim_s_first_non_empty_stderr_line():
    failure = GitFailure(127, "\n  shim: broken  \nsecond line\n")

    assert cannot_start_refusal(failure) == (
        "git could not be started (shim: broken) - install git and put it on PATH")


def test_the_cannot_start_refusal_names_the_exit_status_when_stderr_is_empty():
    assert cannot_start_refusal(GitFailure(127, "")) == (
        "git could not be started (exit status 127) - install git and put it on PATH")


def test_a_git_without_execute_permission_answers_status_127_naming_the_reason(tmp_path):
    shadow = tmp_path / "shadow"
    shadow.mkdir()
    (shadow / "git").write_text("#!/bin/sh\n")
    git = Git(env=dict(os.environ, PATH=str(shadow))).at(str(tmp_path))
    failed = git.branch_create("b", "HEAD")

    assert failed.code == 127 and "Permission denied" in failed.stderr


# --- FakeGit.at: one seeded answer per checkout -------------------------------
# The fake's toplevel is /top, with /top/sub in it; /other is another checkout,
# with /other/sub in it; /nowhere is in no checkout.


def bound_fake(cls=FakeGit, **state):
    """A FakeGit - an instance of <cls> - at /top, whose checkouts map /top/sub
    to it and /other/sub to /other, with <state> besides."""
    return cls(toplevel="/top", checkouts={"/top/sub": "/top", "/other/sub": "/other"},
               **state)


def test_the_fake_s_own_toplevel_and_a_directory_in_it_bind_the_fake_itself():
    fake = bound_fake()
    fake.at("/top/sub").seed("current_branch", answer="main")

    assert (fake.at("/top"), fake.at("/top/sub")) == (fake, fake)
    assert fake.current_branch() == "main"


def test_another_checkout_s_view_keys_its_seeds_by_its_root():
    fake = bound_fake()
    fake.at("/other").seed("current_branch", answer="side")
    fake.at("/other").seed("resolve_commit", "HEAD", answer="abc")

    assert (fake.at("/other/sub").current_branch(),
            fake.at("/other/sub").resolve_commit("HEAD")) == ("side", "abc")
    assert (fake.current_branch(), fake.resolve_commit("HEAD")) == (None, None)
    assert fake.at("/nowhere").current_branch() is None


def test_a_view_shares_the_fake_s_repository_state():
    fake = bound_fake(remotes={"origin": ORIGIN}, commits={"c1": {}}, head="c1",
                      branches={"main": None}, config_read_fails={"global"})
    view = fake.at("/other")
    view.branch_create("made", "HEAD")
    view.config_set("local", "orchestrator.made", "yes")
    fake.config_write_fails.add("local")

    assert (fake.branch_exists("made"), fake.config_regexp("local", "made")) == (
        True, {"orchestrator.made": "yes"})
    assert (view.origin_url(), view.has_commit("c1"), view.head_commit_read(),
            view.branch_exists("main")) == (ORIGIN, True, True, True)
    assert (view.config_regexp("global", "."),
            view.config_set("local", "orchestrator.x", "y").code) == (None, 255)


def test_a_view_s_checkouts_seed_its_current_branch_at_its_root_alone():
    fake = bound_fake(branches={"main": None})
    view = fake.at("/other")
    view.seed("resolve_commit", "main", answer="abc")
    view.checkout_new_branch("made", "main")

    assert (fake.at("/other/sub").current_branch(),
            fake.at("/other/sub").resolve_commit("HEAD")) == ("made", "abc")
    assert view.checkout_existing_branch("main") is None
    assert (fake.at("/other").current_branch(), fake.current_branch()) == ("main", None)


def test_a_view_s_toplevel_is_its_root_or_none_in_no_checkout():
    fake = bound_fake()

    assert (fake.at("/other/sub").toplevel(), fake.at("/nowhere").toplevel(),
            fake.at("/top/sub").toplevel()) == ("/other", None, "/top")


def test_a_fake_s_directory_is_its_toplevel_and_a_view_s_its_root(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    here = str(tmp_path.resolve())
    fake = bound_fake()

    assert (fake.directory(), fake.at("/top/sub").directory(), fake.at("/other/sub").directory(),
            fake.at("/nowhere").directory(), FakeGit().at("wt").directory(),
            FakeGit().directory()) == (
        "/top", "/top", "/other", "/nowhere", here + "/wt", None)


def test_a_fake_s_relative_toplevel_reads_absolute_from_every_root_read(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    fake = FakeGit(toplevel="top")

    assert (fake.toplevel(), fake.toplevel_read(), fake.directory()) == (
        str(tmp_path.resolve() / "top"),) * 3


def test_a_view_s_relative_root_reads_absolute_from_every_root_read(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    view = FakeGit(toplevel="/top", checkouts={"/other/sub": "other"}).at("/other/sub")

    assert (view.toplevel(), view.toplevel_read(), view.directory()) == (
        str(tmp_path.resolve() / "other"),) * 3


def test_relative_roots_bind_and_find_seeded_answers_by_the_root_as_given(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    fake = FakeGit(toplevel="top")
    mapped = FakeGit(toplevel="/top", checkouts={"/other/sub": "other"})
    mapped.at("/other/sub").seed("current_branch", answer="side")

    assert fake.at("") is fake
    assert mapped.at("/other/sub").current_branch() == "side"


class TopElsewhere(FakeGit):
    """FakeGit whose toplevel answers /elsewhere, whatever its root."""

    def toplevel(self):
        return "/elsewhere"


def test_a_subclass_s_toplevel_override_moves_no_directory(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    fake = TopElsewhere(toplevel="top", checkouts={"/other/sub": "other"})

    assert (fake.directory(), fake.at("/other/sub").directory()) == (
        str(tmp_path.resolve() / "top"), str(tmp_path.resolve() / "other"))


def test_a_fake_s_directory_is_normalised_as_the_adapter_s(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    here = str(tmp_path.resolve())
    fake = bound_fake()

    assert (FakeGit(toplevel="top/.").directory(), FakeGit(toplevel="/top/").directory(),
            FakeGit().at("wt/.").directory(), fake.at("/nowhere/").directory(),
            fake.at("/nowhere/sub/..").directory()) == (
        here + "/top", "/top", here + "/wt", "/nowhere", "/nowhere")


def test_an_unseeded_root_read_answers_the_toplevel_else_the_could_not_failure():
    fake = bound_fake()

    assert (fake.toplevel_read(), fake.at("/nowhere").toplevel_read(),
            FakeGit().toplevel_read()) == ("/top", GitFailure(1, ""), GitFailure(1, ""))


def test_an_unseeded_view_s_root_read_answers_its_own_checkout_s_root():
    assert bound_fake().at("/other/sub").toplevel_read() == "/other"


def test_a_seeded_root_read_wins_over_the_toplevel():
    fake = bound_fake()
    fake.seed("toplevel_read", answer=GitFailure(127, "git could not be started (x)\n"))

    assert fake.toplevel_read() == GitFailure(127, "git could not be started (x)\n")


def test_a_view_binds_through_the_fake():
    fake = bound_fake()
    view = fake.at("/other")
    view.seed("current_branch", answer="side")

    assert view.at("/top") is fake
    assert (view.at("/other/sub").current_branch(), view.at("").current_branch()) == (
        "side", "side")


def test_a_relative_bind_joins_onto_the_view_s_root_or_the_fake_s_toplevel():
    fake = bound_fake()
    fake.at("/other").seed("current_branch", answer="side")
    fake.at("/top/elsewhere").seed("current_branch", answer="away")

    assert fake.at("/other").at("sub").current_branch() == "side"
    assert (fake.at("sub"), fake.at("elsewhere").current_branch()) == (fake, "away")


class OnTrunk(FakeGit):
    """FakeGit whose current_branch answers trunk, whatever was seeded."""

    def current_branch(self):
        return "trunk"


class BranchReadsCounted(FakeGit):
    """FakeGit counting its current_branch reads in branch_reads, whichever
    checkout they are bound to."""

    def __init__(self, **state):
        super().__init__(**state)
        self.branch_reads = 0

    def current_branch(self):
        self.branch_reads += 1
        return super().current_branch()


def test_a_subclass_s_override_answers_through_another_checkout_s_view():
    fake = bound_fake(cls=OnTrunk)
    fake.at("/other").seed("current_branch", answer="side")

    assert fake.at("/other/sub").current_branch() == "trunk"


def test_a_count_an_override_keeps_through_a_view_lands_on_the_fake():
    fake = bound_fake(cls=BranchReadsCounted)
    fake.at("/other").current_branch()
    fake.at("/nowhere").current_branch()
    fake.current_branch()

    assert fake.branch_reads == 3


def test_a_subclass_s_view_answers_and_binds_for_its_own_checkout():
    fake = bound_fake(cls=BranchReadsCounted)
    view = fake.at("/other/sub")
    view.seed("current_branch", answer="side")

    assert (view.toplevel(), fake.at("/nowhere").toplevel(), view.at("/top") is fake,
            view.at("/other/sub").current_branch(), view.at("").current_branch(),
            fake.current_branch()) == ("/other", None, True, "side", "side", None)


def test_binding_a_view_runs_no_subclass_s_init():
    fake = bound_fake(cls=BranchReadsCounted)
    fake.current_branch()
    fake.at("/other")

    assert (fake.branch_reads, fake.root) == (1, "/top")


def test_a_subclass_wrapping_the_parent_s_at_sees_its_wrapping_apply_through_a_view():
    fake = bound_fake(cls=ReadCountingGit)
    fake.at("/other").at("/other/sub").current_branch()
    fake.at("/other").current_branch()

    assert fake.branch_reads == 2


def test_a_fake_bound_at_a_known_top_is_what_at_answers():
    fake = bound_fake()
    view = fake.at("/other")
    view.seed("current_branch", answer="side")

    assert (fake.at_top("/top"), view.at_top("/other"), view.at_top("/top")) == (fake, view, fake)
    assert fake.at_top("/other/sub").current_branch() == "side"


def test_a_subclass_s_override_of_at_applies_to_a_known_top_s_bind():
    fake = bound_fake(cls=ReadCountingGit)
    fake.at_top("/top").current_branch()
    fake.at_top("/other").current_branch()

    assert fake.branch_reads == 2


def test_a_counting_adapter_counts_a_known_top_s_bind_and_the_calls_made_through_it():
    git = CountingGit(bound_fake())
    git.at_top("/other").current_branch()

    assert git.by_method == {"at_top": 1, "current_branch": 1}


def test_no_operation_names_a_location_but_path_exists_at_s_revision():
    def located(names):
        return {name for name in names if name.endswith("_at")}

    assert (located(dir(Git)), located(dir(FakeGit)), located(COULD_NOT)) == (
        {"path_exists_at"},) * 3


# Imports the git adapter module and prints which of the fake's names it has.
FAKE_NAMES_ON_THE_ADAPTER = """
import orch.git
print([name for name in ("FakeGit", "COULD_NOT") if hasattr(orch.git, name)])
"""


def test_importing_the_adapter_leaves_the_fake_unloaded_and_brings_none_of_its_names():
    assert fresh_loaded(FAKE_NAMES_ON_THE_ADAPTER, watched=("orch.git", "orch.git_fake")) == (
        "[]\n", ["orch.git"])


# Gives every public Git operation one extra parameter, then imports the fake
# and prints the COULD_NOT names whose operation on the fake lacks it.
SIGNATURES_NOT_TAKEN_FROM_GIT = """
import inspect
from orch.git import Git

EXTRA = inspect.Parameter("extra", inspect.Parameter.POSITIONAL_OR_KEYWORD)
for name, method in vars(Git).items():
    if not name.startswith("_"):
        signature = inspect.signature(method)
        bound_self, *rest = signature.parameters.values()
        method.__signature__ = signature.replace(parameters=[bound_self, EXTRA, *rest])

from orch.git_fake import COULD_NOT, FakeGit
print(sorted(name for name in COULD_NOT
             if "extra" not in inspect.signature(getattr(FakeGit, name)).parameters))
"""


def test_every_seeded_operation_but_the_three_written_by_hand_takes_git_s_signature():
    assert fresh_loaded(SIGNATURES_NOT_TAKEN_FROM_GIT, watched=()) == (
        "['clean', 'config_value', 'toplevel_read']\n", [])


# Takes the Git method argv names off Git, then imports the fake and prints
# the error that import raises, whatever its type.
FAKE_IMPORT_WITHOUT_A_GIT_METHOD = """
import sys
from orch.git import Git

delattr(Git, sys.argv[1])
try:
    import orch.git_fake
except Exception as error:
    print(error)
"""


@pytest.mark.parametrize("name", ["short_head", "clean"], ids=["generated", "written-by-hand"])
def test_a_could_not_name_git_has_no_method_for_fails_the_fake_s_import_by_name(name):
    printed, loaded = fresh_loaded(FAKE_IMPORT_WITHOUT_A_GIT_METHOD, name,
                                   watched=("orch.git_fake",))

    assert loaded == []
    assert name in printed


def public_operations(git_class):
    return {name for name in dir(git_class) if not name.startswith("_")}


def test_every_public_git_operation_is_on_the_fake():
    assert public_operations(Git) - public_operations(FakeGit) == set()


@pytest.mark.parametrize("name", sorted(COULD_NOT))
def test_a_seeded_operation_has_one_name_and_signature_on_git_and_the_fake(name):
    real, fake = getattr(Git, name), getattr(FakeGit, name)

    assert name in public_operations(Git) & public_operations(FakeGit)
    assert (real.__name__, fake.__name__) == (name, name)
    assert inspect.signature(fake) == inspect.signature(real)


@pytest.mark.parametrize("name, args, keywords", [
    ("merge_base", ("one",), {}),
    ("short_head", ("extra",), {}),
    ("ref_exists", (), {"name": "refs/heads/topic"}),
], ids=["too-few", "too-many", "unknown-keyword"])
def test_a_seeded_operation_called_against_git_s_signature_raises(name, args, keywords):
    with pytest.raises(TypeError):
        getattr(FakeGit(), name)(*args, **keywords)


def test_a_seeded_operation_called_by_keyword_answers_the_positional_seed():
    fake = FakeGit()
    fake.seed("merge_base", "topic", "main", answer="b" * 40)

    assert fake.merge_base(other="main", one="topic") == "b" * 40
    assert fake.merge_base("topic", other="main") == "b" * 40


def test_changing_a_seeded_list_answer_leaves_the_seed_alone():
    fake = FakeGit()
    fake.seed("tracked_paths", ["docs"], answer=["docs/a.md"])
    fake.tracked_paths(["docs"]).append("docs/b.md")

    assert fake.tracked_paths(["docs"]) == ["docs/a.md"]


def test_changing_the_unseeded_unmerged_paths_leaves_the_next_fake_s_empty():
    FakeGit().unmerged_paths().append("a.md")

    assert FakeGit().unmerged_paths() == []
