"""The git adapter's operations, each run against a real repository under
pytest's temporary directories - most built per test, the read-only ones and
the templates built once for this file - and against the fake, giving the
same answers."""
from __future__ import annotations

import os
import shutil
import subprocess

import pytest

from conftest import (GLOBAL_CONFIG, committed, conflict_edits, copied_origin, git_identity,
                      git_repo, origin_clone, run_git, run_git_failing, ticket_t5, tip,
                      worktree_add, write_staged)
from orch.git import FakeGit, Git, GitFailure, Worktree, git_push_reason

ORIGIN = "https://github.com/fork/widgets.git"


@pytest.mark.parametrize("origin", [ORIGIN, None], ids=["origin", "no-origin"])
def test_origin_url_reads_the_same_from_a_real_repo_and_the_fake(tmp_path, origin):
    real = git_repo(tmp_path, origin)
    fake = FakeGit(remotes={} if origin is None else {"origin": origin})

    assert real.origin_url() == origin
    assert fake.origin_url() == origin


def test_a_repo_with_other_remotes_but_no_origin_has_no_origin_url(tmp_path):
    real = git_repo(tmp_path)
    subprocess.run(
        ["git", "-C", str(tmp_path), "remote", "add", "upstream", ORIGIN],
        check=True,
        stdin=subprocess.DEVNULL,
    )
    fake = FakeGit(remotes={"upstream": ORIGIN})

    assert real.origin_url() is None
    assert fake.origin_url() is None


def test_outside_a_repository_there_is_no_origin_url(tmp_path):
    assert Git(cwd=str(tmp_path)).origin_url() is None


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


def test_toplevel_at_reads_another_directory_s_checkout_the_same_from_both(tmp_path):
    root = tmp_path / "checkout"
    git_repo(root)
    (root / "sub").mkdir()
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    sub, top = str(root / "sub"), str(root.resolve())
    fake = FakeGit(checkouts={sub: top})

    assert Git(cwd=str(elsewhere)).toplevel_at(sub) == top
    assert fake.toplevel_at(sub) == top


@pytest.mark.parametrize("name", ["plain", "missing"])
def test_a_directory_in_no_repository_has_no_toplevel_at(tmp_path, name):
    path = tmp_path / name
    if name == "plain":
        path.mkdir()

    assert Git(cwd=str(tmp_path)).toplevel_at(str(path)) is None
    assert FakeGit().toplevel_at(str(path)) is None


# --- the top level follows the process's directory ---------------------------
# Only the real adapter caches its top level, so these run against it alone.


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

    # config_value hands git's failure on, never taking it for an unset key.
    assert [isinstance(git.config_value("orchestrator.only"), GitFailure), git.tree_state(),
            git.text_hash("root /r\n")] == [True, None, None]


def test_a_pinned_adapter_keeps_reading_its_own_repository_s_config(two_repos, monkeypatch):
    first, second = two_repos
    git = Git(cwd=str(second))
    git.config_value("orchestrator.only")
    monkeypatch.chdir(first)

    assert git.config_value("orchestrator.only") == "second"


# --- the drift line's operations ---------------------------------------------


@pytest.fixture
def audited(tmp_path):
    """A repository whose first commit holds a.md, b.md, sub/d.md and
    -opt.md, then one changing a.md, -opt.md and sub/d.md and renaming b.md;
    its root, the first commit's SHA, and the fake holding the same two
    trees."""
    root = tmp_path / "repo"
    git_repo(root)
    base_files = {"a.md": "a\n", "b.md": "b\n", "sub/d.md": "d\n", "-opt.md": "x\n"}
    base = committed(root, base_files, "files")
    (root / "b.md").rename(root / "moved.md")
    head = committed(root, {"a.md": "changed\n", "-opt.md": "y\n", "sub/d.md": None}, "changes")
    head_files = {"a.md": "changed\n", "moved.md": "b\n", "-opt.md": "y\n"}
    return root, base, FakeGit(commits={base: base_files, head: head_files}, head=head)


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


def test_head_and_commit_presence_read_the_same_from_a_real_repo_and_the_fake(audited, tmp_path):
    root, base, fake = audited
    unborn = tmp_path / "unborn"
    git_repo(unborn)
    missing = "deadbeef" * 5
    real = Git(cwd=str(root))

    assert (real.has_head_commit(), Git(cwd=str(unborn)).has_head_commit()) == (True, False)
    assert (fake.has_head_commit(), FakeGit().has_head_commit()) == (True, False)
    assert (real.has_commit(base), real.has_commit(missing)) == (True, False)
    assert (fake.has_commit(base), fake.has_commit(missing)) == (True, False)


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
    """The history above: its origin's path, the clone's root, and each
    commit's full SHA by name."""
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


@pytest.fixture(params=["top", "sub"])
def where(request):
    """Which directory of a checkout the adapter runs from: its top, or its
    sub directory."""
    return request.param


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
    asserted one of MOVED_COMMANDS, whose unseeded answer
    test_every_moved_command_fails_with_no_stderr_on_an_unseeded_fake
    asserts."""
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


# The commands the one failure shape moved from a bool or a reason string,
# each with arguments a call nothing was seeded for can take.
MOVED_COMMANDS = {
    "merge_abort_at": ("/main",),
    "reset_hard_at": ("/main",),
    "clean_at": ("/main",),
    "fetch_branch": ("main",),
    "fetch_branch_at": ("/main", "main"),
    "worktree_force_remove_at": ("/main", "/main/wt"),
    "worktree_prune_at": ("/main",),
    "fetch_pr_head": ("7",),
    "push": ("origin", "HEAD:refs/heads/main"),
    "push_new_ref": ("origin", "abc123", "refs/claims/7"),
    "fetch_prune": ("origin", "+refs/claims/*:refs/claims/*"),
    "push_set_upstream": ("origin", "HEAD:refs/heads/main"),
    "remote_delete": ("origin", "refs/heads/main"),
}


@pytest.mark.parametrize("name, args", MOVED_COMMANDS.items(), ids=MOVED_COMMANDS.keys())
def test_every_moved_command_fails_with_no_stderr_on_an_unseeded_fake(name, args):
    assert getattr(FakeGit(), name)(*args) == GitFailure(1, "")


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
    origin, _, sha = history
    git = adapter(clone(origin, tmp_path / "clone"), where)

    assert alike(git, "fetch_pr_head", "7") is None
    assert git.resolve_commit(sha["p1"]) == sha["p1"]
    assert command_fails_alike(git, "fetch_pr_head", "8").stderr.startswith("fatal: ")


def test_the_branch_fetch_writes_its_remote_ref_the_same_from_a_real_repo_and_the_fake(
        history, where, tmp_path):
    origin, _, sha = history
    root = clone(origin, tmp_path / "clone")
    run_git(root, "update-ref", "-d", "refs/remotes/origin/side")
    git = adapter(root, where)

    assert alike(git, "fetch_branch", "side") is None
    assert git.resolve_commit("refs/remotes/origin/side") == sha["s1"]
    assert command_fails_alike(git, "fetch_branch", "nowhere").stderr.startswith("fatal: ")


@pytest.mark.parametrize("fetch", [
    lambda git, root, branch: git.fetch_branch(branch),
    lambda git, root, branch: git.fetch_branch_at(str(root), branch),
], ids=["fetch_branch", "fetch_branch_at"])
def test_a_branch_fetch_forces_a_remote_ref_off_origin_s_history_to_origin_s_tip(
        history, tmp_path, fetch):
    origin, _, sha = history
    root = clone(origin, tmp_path / "clone")
    run_git(root, "update-ref", "refs/remotes/origin/side", sha["c3"])

    assert fetch(Git(cwd=str(root)), root, "side") is None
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


@pytest.mark.parametrize("name, valid", [
    ("main", True), ("feature/x-1", True), ("", False), ("a..b", False), ("-x", False),
    ("refs/heads/@{-1}", False),
])
def test_the_branch_name_check_reads_the_same_from_a_real_repo_and_the_fake(
        history, where, name, valid):
    _, root, _ = history
    git = adapter(root, where)
    check = alike if valid else fails_alike

    assert check(git, "is_branch_name", name) is valid


def test_the_fake_refuses_to_seed_an_operation_it_does_not_have():
    with pytest.raises(ValueError, match="no seeded operation 'run'"):
        FakeGit().seed("run", "status", answer="")


# --- the verification noun's operations --------------------------------------

# The working-tree state the bash verification noun hashed before its
# conversion, verbatim but for ROOT and ORCH_DIR_NAME: the source of truth the
# adapter's tree_state answers as, so a record a bash runner left matches when
# its tree does.
BASH_TREE_STATE = r'''
ROOT="$1" ORCH_DIR_NAME=.orchestrator
{
  printf 'head %s\n' "$(git -C "$ROOT" rev-parse HEAD 2>/dev/null || echo none)"
  git -C "$ROOT" diff HEAD --binary 2>/dev/null || git -C "$ROOT" diff --binary 2>/dev/null || true
  git -C "$ROOT" ls-files --others --exclude-standard -z -- ":!$ORCH_DIR_NAME" 2>/dev/null | (
    cd "$ROOT" && while IFS= read -r -d '' f; do
      printf 'untracked %s %s\n' "$f" "$(git hash-object -- "$f" 2>/dev/null)"
    done
  )
} | git hash-object --stdin
'''


def bash_tree_state(root):
    return subprocess.run(
        ["bash", "-c", BASH_TREE_STATE, "_", str(root)], check=True, cwd=str(root),
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
    ).stdout.decode().strip()


def worked_repo(base):
    """A repository at <base>/worked with one commit, then a staged edit, an
    unstaged edit, a binary file, an untracked file in a sub directory, an
    ignored file and a file under .orchestrator: its root."""
    root = base / "worked"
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
def worked(tmp_path):
    """worked_repo's repository, fresh for each test, which may change it:
    its root."""
    return worked_repo(tmp_path)


@pytest.fixture(scope="module")
def read_only_worked(tmp_path_factory):
    """worked_repo's repository, built once for this file and shared by its
    tests, so each may only read it, never change it: its root."""
    return worked_repo(tmp_path_factory.mktemp("read-only-worked"))


def test_the_tree_state_reads_as_the_bash_noun_s_and_the_same_from_the_fake(
        read_only_worked, where):
    assert alike(adapter(read_only_worked, where), "tree_state") == \
        bash_tree_state(read_only_worked)


def test_an_unborn_branch_s_tree_state_reads_as_the_bash_noun_s(tmp_path):
    root = tmp_path / "unborn"
    git_repo(root)
    (root / "new.txt").write_text("new\n")

    assert Git(cwd=str(root)).tree_state() == bash_tree_state(root)


def test_the_tree_state_follows_tracked_and_untracked_content_but_no_ignored_file(worked):
    git = Git(cwd=str(worked))
    before = git.tree_state()
    (worked / "ig.log").write_text("ignored again\n")
    (worked / ".orchestrator" / "x").write_text("x again\n")
    unmoved = git.tree_state()
    (worked / "sub" / "new.txt").write_text("newer\n")

    assert (unmoved, git.tree_state() != before) == (before, True)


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


# Untracked names in `ls-files` order: a dangling symlink, which git cannot
# hash, among hashable files, and a name holding a newline.
UNHASHABLE_LAYOUTS = {
    "dangling-and-newline": ["a\nline.txt", "b-dangling", "c.txt"],
    "dangling-between": ["a.txt", "b-dangling", "c.txt"],
    "two-dangling-in-a-row": ["a.txt", "b-dangling", "c-dangling", "d.txt"],
    "dangling-last": ["a.txt", "b.txt", "z-dangling"],
}


@pytest.mark.parametrize("names", UNHASHABLE_LAYOUTS.values(), ids=UNHASHABLE_LAYOUTS.keys())
def test_an_unhashable_or_newline_named_untracked_file_s_tree_state_reads_as_the_bash_noun_s(
        tmp_path, names):
    root = untracked_tree(tmp_path, names)

    assert Git(cwd=str(root)).tree_state() == bash_tree_state(root)


@pytest.mark.parametrize("names, starts", [
    (["a.txt", "b.txt", "c.txt"], 1),
    (["a.txt", "b-dangling", "c.txt"], 2),
], ids=["all-hashable", "one-unhashable"])
def test_the_tree_state_hashes_its_untracked_files_in_one_run_plus_one_per_unhashable_file(
        tmp_path, names, starts):
    root = untracked_tree(tmp_path, names)
    git, log = wrapped_git(tmp_path, 'exec "$REAL" "$@"', cwd=root)

    git.tree_state()

    assert log.read_text().splitlines().count("hash-object --stdin-paths") == starts


def test_outside_a_repository_there_is_no_tree_state(tmp_path):
    assert fails_alike(Git(cwd=str(tmp_path)), "tree_state") is None


def test_a_text_s_hash_reads_as_git_s_object_name_and_the_same_from_the_fake(tmp_path):
    # The blob name of "root /r\n", as `git hash-object --stdin` gives it:
    # no repository needed.
    assert alike(Git(cwd=str(tmp_path)), "text_hash", "root /r\n") == \
        "2768d62fb131c996f9397aaddaab1f0600ac4382"


def test_a_config_value_reads_the_same_from_a_real_repo_and_the_fake(tmp_path):
    bare = tmp_path / "bare.git"
    subprocess.run(["git", "init", "-q", "--bare", str(bare)], check=True,
                   stdin=subprocess.DEVNULL)
    run_git(bare, "config", "orchestrator.verification.timeout", "1.5")
    git = Git(cwd=str(bare))

    assert alike(git, "config_value", "orchestrator.verification.timeout") == "1.5"
    assert fails_alike(git, "config_value", "orchestrator.unset") is None


def test_a_padded_config_value_reads_back_trimmed_from_a_real_repo_and_the_fake(config_env):
    root, _, real = config_env
    run_git(root, "config", "--local", "orchestrator.route", "  worktree  ")
    fake = FakeGit(local_config={"orchestrator.route": "  worktree  "})

    assert [git.config_value("orchestrator.route") for git in (real, fake)] == [
        "worktree", "worktree"]


def test_a_local_config_value_reads_over_a_global_one_from_a_real_repo_and_the_fake(
        config_env):
    root, _, real = config_env
    run_git(root, "config", "--global", "orchestrator.parallel", "2")
    run_git(root, "config", "--local", "orchestrator.parallel", "5")
    fake = FakeGit(local_config={"orchestrator.parallel": "5"},
                   global_config={"orchestrator.parallel": "2"})

    assert [git.config_value("orchestrator.parallel") for git in (real, fake)] == ["5", "5"]


@pytest.mark.parametrize("scopes, config_file", [
    ({"local"}, ".git/config"),
    ({"global"}, "~/.gitconfig"),
    # git reads the global file first, so it names that one.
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


def test_a_blank_config_value_reads_as_none_beside_an_unset_one_from_a_real_repo_and_the_fake(
        config_env):
    root, _, real = config_env
    run_git(root, "config", "--local", "orchestrator.route", "")
    fake = FakeGit(local_config={"orchestrator.route": ""})

    assert [git.config_value(key) for git in (real, fake)
            for key in ("orchestrator.route", "orchestrator.unset")] == [None] * 4


def test_the_main_checkout_reads_the_same_from_a_worktree_and_the_fake(worked, tmp_path):
    wt = worktree_add(worked, tmp_path / "wt", "-b", "side")

    assert alike(Git(cwd=str(wt)), "main_checkout") == str(worked.resolve())
    assert fails_alike(Git(cwd=str(tmp_path)), "main_checkout") is None


# --- the planning allowlist's dirty-path scan's operation -----------------------


def test_the_dirty_paths_at_a_checkout_read_the_same_from_a_real_repo_and_the_fake(
        read_only_worked, where, tmp_path):
    path = read_only_worked if where == "top" else read_only_worked / "sub"

    assert alike(Git(cwd=str(tmp_path)), "dirty_paths_at", str(path)) == [
        "a.txt", "b.txt", ".orchestrator/x", "bin.dat", "sub/new.txt",
    ]


def test_outside_a_repository_the_dirty_paths_at_it_are_git_s_error_line(tmp_path):
    answer = Git(cwd=str(tmp_path)).dirty_paths_at(str(tmp_path))

    assert answer.startswith("fatal: not a git repository")


def test_an_unseeded_fake_answers_the_dirty_paths_at_a_checkout_with_no_reason(tmp_path):
    assert FakeGit().dirty_paths_at(str(tmp_path)) == "git gave no reason"


# --- the dev width hook's operation -------------------------------------------


@pytest.fixture
def edited(tmp_path):
    """A repository with one commit, then a modified file, an untracked file
    in a new directory, a renamed file and a deleted file: its root."""
    root = tmp_path / "edited"
    git_repo(root)
    committed(root, {"kept.md": "k\n", "old.md": "o\n", "gone.md": "g\n"}, "first")
    (root / "kept.md").write_text("k2\n")
    (root / "new" / "deep").mkdir(parents=True)
    (root / "new" / "deep" / "n.md").write_text("n\n")
    run_git(root, "mv", "old.md", "moved.md")
    (root / "gone.md").unlink()
    return root


def blob(root, path):
    """<path>'s content hash under <root>, as `git hash-object` names it."""
    return run_git(root, "hash-object", "--", path)


def test_the_dirty_file_hashes_read_the_same_from_a_real_repo_and_the_fake(edited, tmp_path):
    # A rename is listed under its new path; a deleted file is left out.
    answer = alike(Git(cwd=str(tmp_path)), "dirty_file_hashes", str(edited))

    assert answer == [
        (blob(edited, "kept.md"), "kept.md"),
        (blob(edited, "moved.md"), "moved.md"),
        (blob(edited, "new/deep/n.md"), "new/deep/n.md"),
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

    answer = Git().dirty_file_hashes(str(root))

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
        answer = Git().dirty_file_hashes(str(root))
    finally:
        unreadable.chmod(0o644)

    kept = ["z-after.md"] if os.geteuid() != 0 else ["b-unreadable.md", "z-after.md"]
    assert answer == [(blob(root, name), name) for name in kept]


def wrapped_git(tmp_path, hash_run, cwd=None):
    """An adapter in <cwd> whose environment puts a `git` wrapper first on
    PATH: it logs each run's subcommand and first argument after any
    leading `-C <dir>` to <tmp_path>/git.log, passes `status` through to the
    real git, and runs the sh line <hash_run> for any other, "$REAL" naming
    the real git: the adapter and the log's path."""
    wrapper = tmp_path / "wrap" / "git"
    wrapper.parent.mkdir()
    log = tmp_path / "git.log"
    wrapper.write_text(
        "#!/bin/sh\n"
        "REAL='%s'\n"
        'run="$1 $2"; if [ "$1" = -C ]; then run="$3 $4"; fi\n'
        'printf "%%s\\n" "$run" >>"%s"\n'
        'if [ "${run%% *}" = status ]; then exec "$REAL" "$@"; fi\n'
        "%s\n" % (shutil.which("git"), log, hash_run))
    wrapper.chmod(0o755)
    env = dict(os.environ, PATH=str(wrapper.parent) + os.pathsep + os.environ["PATH"])
    return Git(cwd=None if cwd is None else str(cwd), env=env), log


def test_one_status_and_one_hash_run_list_any_number_of_dirty_files(edited, tmp_path):
    git, log = wrapped_git(tmp_path, 'exec "$REAL" "$@"')

    assert len(git.dirty_file_hashes(str(edited))) == 3
    assert log.read_text() == "status --porcelain\nhash-object --stdin-paths\n"


def test_a_clean_tree_lists_nothing_with_no_hash_run(tmp_path):
    root = tmp_path / "clean"
    git_repo(root)
    committed(root, {"a.md": "a\n"}, "first")
    git, log = wrapped_git(tmp_path, 'exec "$REAL" "$@"')

    assert git.dirty_file_hashes(str(root)) == []
    assert log.read_text() == "status --porcelain\n"


def test_a_failed_status_lists_no_dirty_file_hashes_from_both(tmp_path):
    assert fails_alike(Git(), "dirty_file_hashes", str(tmp_path)) is None


@pytest.mark.parametrize("hash_run", ["exit 1", '"$REAL" "$@" | sed \'$d\''],
                         ids=["failed", "one-hash-short"])
def test_a_failed_or_short_hash_run_lists_no_dirty_file_hashes(edited, tmp_path, hash_run):
    git, _ = wrapped_git(tmp_path, hash_run)

    assert git.dirty_file_hashes(str(edited)) is None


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


def test_outside_a_repository_there_is_no_worktree_list(tmp_path):
    assert fails_alike(Git(cwd=str(tmp_path)), "worktree_list") is None


def test_a_branch_at_another_checkout_reads_the_same_from_a_real_repo_and_the_fake(
        worked, tmp_path):
    wt = worktree_add(worked, tmp_path / "wt", "-b", "quick/7-bar")

    assert alike(Git(cwd=str(worked)), "branch_at", str(wt)) == "quick/7-bar"


def test_a_detached_or_missing_checkout_has_no_branch_at(worked, tmp_path):
    run_git(worked, "checkout", "-q", "--detach")
    git = Git(cwd=str(tmp_path))

    assert fails_alike(git, "branch_at", str(worked)) is None
    assert fails_alike(git, "branch_at", str(tmp_path / "gone")) is None


def test_the_absolute_git_dir_at_a_worktree_reads_the_same_from_a_real_repo_and_the_fake(
        worked, tmp_path):
    wt = worktree_add(worked, tmp_path / "wt", "-b", "side")

    assert alike(Git(cwd=str(tmp_path)), "absolute_git_dir_at", str(wt)) == \
        str((worked / ".git" / "worktrees" / "wt").resolve())
    assert fails_alike(Git(cwd=str(tmp_path)), "absolute_git_dir_at", str(tmp_path)) is None


# --- the edit guard's operations ----------------------------------------------


def test_the_git_dir_probes_read_the_same_from_a_real_repo_and_the_fake(worked, tmp_path):
    wt = worktree_add(worked, tmp_path / "wt", "-b", "probe")
    git = Git(cwd=str(tmp_path))
    common = str((worked / ".git").resolve())

    assert [alike(git, "guard_probe_at", str(worked / ".git")),
            alike(git, "guard_probe_at", str(worked / "sub")),
            alike(git, "guard_probe_at", str(wt)),
            alike(git, "bare_at", str(worked)),
            alike(git, "absolute_git_common_dir_at", str(wt))] == [
                (True, None), (False, str(worked.resolve())), (False, str(wt.resolve())),
                False, common]


def test_a_bare_repo_is_bare_at(tmp_path):
    bare = tmp_path / "bare.git"
    subprocess.run(["git", "init", "-q", "--bare", str(bare)], check=True,
                   stdin=subprocess.DEVNULL)

    git = Git(cwd=str(tmp_path))

    assert (alike(git, "bare_at", str(bare)), alike(git, "guard_probe_at", str(bare))) == (
        True, (True, None))


def test_outside_a_repository_the_git_dir_probes_answer_could_not(tmp_path):
    git = Git(cwd=str(tmp_path))

    assert [fails_alike(git, name, str(tmp_path)) for name in
            ("guard_probe_at", "bare_at", "absolute_git_common_dir_at")] == [
                (False, None), None, None]


def test_an_adapter_given_an_environment_runs_git_in_it(worked, tmp_path):
    # GIT_DIR in the given environment names worked's repository for a
    # directory in none; the process's own environment has no GIT_DIR.
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    env = dict(os.environ, GIT_DIR=str(worked / ".git"))

    assert Git(env=env).absolute_git_common_dir_at(str(elsewhere)) == \
        str((worked / ".git").resolve())


# --- the exclude writer's operation -------------------------------------------


def test_the_common_dir_reads_the_same_from_a_real_repo_and_the_fake(read_only_worked, where):
    expected = ".git" if where == "top" else "../.git"

    assert alike(adapter(read_only_worked, where), "git_common_dir") == expected


def test_a_worktree_s_common_dir_is_its_main_checkout_s_git_directory(worked, tmp_path):
    wt = worktree_add(worked, tmp_path / "wt", "-b", "common")

    assert alike(Git(cwd=str(wt)), "git_common_dir") == str((worked / ".git").resolve())


def test_outside_a_repository_there_is_no_common_dir(tmp_path):
    assert fails_alike(Git(cwd=str(tmp_path)), "git_common_dir") is None


# --- the review pass's operation ------------------------------------------------


def test_the_current_branch_reads_the_same_from_a_real_repo_and_the_fake(worked, where):
    run_git(worked, "checkout", "-qb", "quick/12-foo")

    assert alike(adapter(worked, where), "current_branch") == "quick/12-foo"


def test_an_unborn_branch_is_the_current_branch(tmp_path):
    git_repo(tmp_path / "fresh")
    run_git(tmp_path / "fresh", "symbolic-ref", "HEAD", "refs/heads/first")

    assert alike(Git(cwd=str(tmp_path / "fresh")), "current_branch") == "first"


def test_a_detached_head_has_no_current_branch(worked):
    run_git(worked, "checkout", "-q", "--detach")

    assert fails_alike(Git(cwd=str(worked)), "current_branch") is None


def test_outside_a_repository_there_is_no_current_branch(tmp_path):
    assert fails_alike(Git(cwd=str(tmp_path)), "current_branch") is None


# --- worktree removal, run in the checkout it names ---------------------------------


def test_a_clean_worktree_is_removed_the_same_from_a_real_repo_and_the_fake(worked, tmp_path):
    wt = worktree_add(worked, tmp_path / "wt", "-b", "side")

    assert alike(Git(cwd=str(tmp_path)), "worktree_remove", str(worked), str(wt)) is None
    assert not wt.exists()
    assert run_git(worked, "rev-parse", "--verify", "refs/heads/side")


def test_a_dirty_worktree_is_kept_with_git_s_status_and_whole_stderr(worked, tmp_path):
    wt = worktree_add(worked, tmp_path / "wt", "-b", "side")
    (wt / "wip.txt").write_text("wip\n")

    assert alike(Git(cwd=str(tmp_path)), "worktree_remove", str(worked), str(wt)) == GitFailure(
        128, "fatal: '%s' contains modified or untracked files, use --force to delete it\n" % wt)
    assert (wt / "wip.txt").exists()


def test_a_locked_worktree_git_refuses_to_remove_gives_its_status_and_whole_stderr(forking):
    path = worktree_add(forking, forking / ".orchestrator" / "worktrees" / "t5", "-b", TICKET)
    run_git(forking, "worktree", "lock", str(path))

    failed = Git(cwd=str(forking)).worktree_remove(str(forking), str(path))

    assert failed.code == 128 and failed.stderr.startswith("fatal: ")
    assert failed.stderr.endswith("\n") and path.exists()


def test_an_unseeded_worktree_removal_on_the_fake_fails_with_no_stderr():
    assert FakeGit().worktree_remove("/main", "/main/wt") == GitFailure(1, "")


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


def test_a_push_to_no_repository_gives_its_first_fatal_line(pushed):
    assert push_reason_alike(Git(cwd=str(pushed)), "push", "nope", ":refs/heads/b") == (
        "fatal: 'nope' does not appear to be a git repository")


def test_a_push_with_no_ref_or_fatal_line_gives_its_first_non_empty_line(pushed):
    assert push_reason_alike(Git(cwd=str(pushed)), "push", "origin",
                             "nosuch:refs/heads/x") == (
        "error: src refspec nosuch does not match any")


@pytest.mark.parametrize("stderr", ["", "\n  \n\t\n"], ids=["empty", "blank-lines"])
def test_a_push_that_printed_nothing_gives_git_gave_no_reason(stderr):
    assert git_push_reason(stderr) == "git gave no reason"


def test_an_unseeded_push_on_the_fake_fails_with_no_reason():
    answer = FakeGit().push("origin", ":refs/orch/claims/5")

    assert (answer, git_push_reason(answer.stderr)) == (
        GitFailure(1, ""), "git gave no reason")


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


def test_a_pruning_fetch_answers_none_or_git_s_failure_from_a_real_repo_and_the_fake(
        pushed):
    git = Git(cwd=str(pushed))
    refspec = "+refs/heads/*:refs/remotes/origin/*"

    assert alike(git, "fetch_prune", "origin", refspec) is None
    failure = command_fails_alike(git, "fetch_prune", "nope", refspec)
    assert failure.stderr.startswith("fatal: ")


def test_an_unseeded_claim_commit_and_lease_push_on_the_fake_fail():
    assert FakeGit().empty_commit("s", "b") is None
    answer = FakeGit().push_new_ref("origin", "c", "refs/orch/claims/5")
    assert (answer, git_push_reason(answer.stderr)) == (
        GitFailure(1, ""), "git gave no reason")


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


def test_a_rename_moves_the_branch_and_its_upstream_the_same_from_a_real_repo_and_the_fake(
        retiring):
    git, fake = Git(cwd=str(retiring)), retiring_fake()

    for adapter_ in (git, fake):
        assert adapter_.branch_rename("main", "kept") is None
        assert (adapter_.branch_exists("main"), adapter_.branch_exists("kept"),
                adapter_.branch_upstream("kept")) == (False, True, "refs/remotes/origin/main")


@pytest.mark.parametrize("old, new, stderr", [
    ("nope", "kept", "fatal: no branch named 'nope'\n"),
    ("main", "gone", "fatal: a branch named 'gone' already exists\n"),
], ids=["missing", "taken"])
def test_a_rename_git_refuses_gives_its_status_and_stderr_the_same_from_both(
        retiring, old, new, stderr):
    git, fake = Git(cwd=str(retiring)), retiring_fake()
    real = git.branch_rename(old, new)

    # git's own wording moves between versions ("No branch named 'nope'." on
    # older ones), so the real run is held to its status and the branch its
    # refusal names; the fake gives today's wording exactly.
    assert fake.branch_rename(old, new) == GitFailure(128, stderr)
    assert real.code == 128
    assert real.stderr.startswith("fatal: ") and "'%s'" % stderr.split("'")[1] in real.stderr
    assert fake.branch_exists(old) is (old == "main")


def test_origin_s_answer_for_a_branch_reads_the_same_from_a_real_repo_and_the_fake(
        retiring, tmp_path):
    git = Git(cwd=str(retiring))

    assert alike(git, "origin_has_branch", "main") is True
    assert alike(git, "origin_has_branch", "gone") is False
    run_git(retiring, "remote", "set-url", "origin", str(tmp_path / "nowhere"))
    assert fails_alike(git, "origin_has_branch", "main") is None


def test_a_tracking_push_lands_and_sets_the_upstream(retiring):
    git = Git(cwd=str(retiring))

    assert alike(git, "push_set_upstream", "origin", "refs/heads/gone:refs/heads/gone") is None
    assert (git.origin_has_branch("gone"), git.branch_upstream("gone")) == (
        True, "refs/remotes/origin/gone")


def test_a_tracking_push_to_no_repository_gives_its_first_fatal_line(retiring):
    assert push_reason_alike(Git(cwd=str(retiring)), "push_set_upstream", "nope",
                             "refs/heads/gone:refs/heads/gone") == (
        "fatal: 'nope' does not appear to be a git repository")


def test_a_remote_delete_removes_origin_s_branch_and_a_refused_one_gives_its_reason(
        retiring):
    git = Git(cwd=str(retiring))
    run_git(retiring, "push", "-q", "origin", "gone")

    assert alike(git, "remote_delete", "origin", "refs/heads/gone") is None
    assert git.origin_has_branch("gone") is False
    assert push_reason_alike(git, "remote_delete", "origin", "refs/heads/main") == (
        "! [remote rejected] main (deletion of the current branch prohibited)")


def test_an_unseeded_tracking_push_or_remote_delete_on_the_fake_fails_with_no_reason():
    fake = FakeGit()

    answers = (fake.push_set_upstream("origin", "refs/heads/a:refs/heads/a"),
               fake.remote_delete("origin", "refs/heads/a"))

    assert answers == (GitFailure(1, ""), GitFailure(1, ""))
    assert [git_push_reason(answer.stderr) for answer in answers] == [
        "git gave no reason", "git gave no reason"]


# --- doctor's flow-upstream check's operation ------------------------------


def test_a_branch_s_upstream_reads_the_same_from_a_real_repo_and_the_fake(retiring):
    git, fake = Git(cwd=str(retiring)), retiring_fake()

    for name, upstream in (("main", "refs/remotes/origin/main"), ("gone", None),
                           ("nope", None)):
        assert (git.branch_upstream(name), fake.branch_upstream(name)) == (upstream, upstream)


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


@pytest.mark.parametrize("scope", ["local", "global"])
def test_config_regexp_returns_empty_mapping_when_no_keys_match(config_env, scope):
    _, _, real = config_env
    fake = FakeGit()

    assert real.config_regexp(scope, r"^orchestrator\.") == {}
    assert fake.config_regexp(scope, r"^orchestrator\.") == {}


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


def test_config_regexp_matches_bash_cache_semantics_for_spaces_valueless_multiline_dups_and_newlines(
    config_env,
):
    root, _, real = config_env
    with (root / ".git" / "config").open("a", encoding="utf-8") as f:
        f.write('[orchestrator "model"]\n\tvalueless\n')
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


def test_config_regexp_rejects_invalid_scope():
    real = Git()
    fake = FakeGit()

    with pytest.raises(ValueError, match="scope"):
        real.config_regexp("system", r"^orchestrator\.")
    with pytest.raises(ValueError, match="scope"):
        fake.config_regexp("system", r"^orchestrator\.")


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


@pytest.mark.parametrize("scope", ["local", "global"])
def test_config_set_and_unset_fail_on_lock_errors_even_for_absent_keys(config_env, scope):
    root, home, real = config_env
    assert real.config_set(scope, "orchestrator.model.closer", "haiku") is None
    lock = (root / ".git" / "config.lock") if scope == "local" else (home / ".gitconfig.lock")
    lock.write_text("")
    fake = FakeGit(
        local_config={"orchestrator.model.closer": "haiku"} if scope == "local" else None,
        global_config={"orchestrator.model.closer": "haiku"} if scope == "global" else None,
        config_write_fails={scope},
    )

    try:
        for git in (real, fake):
            for failed in (git.config_set(scope, "orchestrator.model.closer", "opus"),
                           git.config_unset(scope, "orchestrator.model.closer"),
                           git.config_unset(scope, "orchestrator.model.absent")):
                assert (failed.code,
                        failed.stderr.startswith("error: could not lock config file ")) \
                    == (255, True)
            assert git.config_regexp(scope, r"^orchestrator\.") == {
                "orchestrator.model.closer": "haiku",
            }
    finally:
        lock.unlink()


def test_fake_git_can_fail_a_single_scoped_key_write():
    fake = FakeGit(
        local_config={"orchestrator.effort.implementer": "low"},
        config_write_fails={("local", "orchestrator.effort.implementer")},
    )

    assert fake.config_set("local", "orchestrator.model.implementer", "opus") is None
    assert fake.config_set("local", "orchestrator.effort.implementer", "high") is not None
    assert fake.config_unset("local", "orchestrator.effort.implementer") \
        == (255, "error: could not lock config file .git/config: File exists\n")
    assert fake.config_regexp("local", r"^orchestrator\.") == {
        "orchestrator.model.implementer": "opus",
        "orchestrator.effort.implementer": "low",
    }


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


@pytest.mark.parametrize("scope", ["local", "global"])
def test_config_regexp_entries_lists_none_where_no_key_matches(config_env, scope):
    _, _, real = config_env

    assert real.config_regexp_entries(scope, r"^orchestrator\.") == []
    assert FakeGit().config_regexp_entries(scope, r"^orchestrator\.") == []


def test_config_regexp_entries_answers_none_where_git_cannot_read_the_config(config_env):
    root, _, real = config_env
    (root / ".git" / "config").write_text("[broken\n")

    assert (real.config_regexp_entries("local", r"^orchestrator\."),
            real.config_regexp("local", r"^orchestrator\.")) == (None, None)


@pytest.mark.parametrize("scope", ["local", "global"])
def test_fake_git_config_read_fails_makes_a_scope_s_reads_answer_none(scope):
    other = "global" if scope == "local" else "local"
    held = {"orchestrator.model.closer": "haiku"}
    fake = FakeGit(local_config=held, global_config=held, config_read_fails={scope})

    assert (fake.config_regexp(scope, r"^orchestrator\."),
            fake.config_regexp_entries(scope, r"^orchestrator\."),
            fake.config_regexp(other, r"^orchestrator\.")) == (None, None, held)


def test_init_with_origin_makes_a_repository_whose_origin_reads_back(tmp_path):
    path = tmp_path / "new"

    assert alike(Git(), "init_with_origin", str(path), ORIGIN) is None
    assert Git(cwd=str(path)).origin_url() == ORIGIN


def test_init_with_origin_where_a_file_stands_fails_with_git_s_status(tmp_path):
    path = tmp_path / "file"
    path.write_text("x")

    assert alike(Git(), "init_with_origin", str(path), ORIGIN).code != 0


def test_config_set_and_unset_reject_invalid_scope():
    real = Git()
    fake = FakeGit()

    for git in (real, fake):
        with pytest.raises(ValueError, match="scope"):
            git.config_set("system", "orchestrator.model.implementer", "opus")
        with pytest.raises(ValueError, match="scope"):
            git.config_unset("system", "orchestrator.model.implementer")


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


def test_a_branch_git_refuses_to_create_gives_its_status_and_stderr_the_same_from_both(forking):
    git, fake = Git(cwd=str(forking)), FakeGit(branches={PARENT: None})
    real = git.branch_create(PARENT, "HEAD")

    # As for a refused rename: the real run is held to its status and the
    # branch its refusal names, the fake to today's wording exactly.
    assert fake.branch_create(PARENT, "HEAD") == GitFailure(
        128, "fatal: a branch named '%s' already exists\n" % PARENT)
    assert real.code == 128
    assert real.stderr.startswith("fatal: ") and "'%s'" % PARENT in real.stderr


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


def test_a_branch_git_cannot_delete_gives_its_status_and_stderr_the_same_from_both(forking):
    real = Git(cwd=str(forking)).branch_delete("nope")

    assert FakeGit().branch_delete("nope") == GitFailure(1, "error: branch 'nope' not found\n")
    assert real.code == 1
    assert real.stderr.startswith("error: ") and "'nope'" in real.stderr


# --- a new branch checked out, as branch off and branch create fork one ----------


@pytest.mark.parametrize("start", ["refs/remotes/origin/" + PARENT, "refs/heads/" + PARENT],
                         ids=["origin-s-ref", "local-base"])
def test_a_new_branch_is_checked_out_at_its_start_tracking_nothing_the_same_from_both(
        forking, start):
    # The local base moves on past origin's, so each start forks elsewhere.
    committed(forking, {"b.txt": "b\n"}, "local only")
    commit = run_git(forking, "rev-parse", start)
    git = Git(cwd=str(forking))
    fake = FakeGit(branches={PARENT: "refs/remotes/origin/" + PARENT})
    fake.seed("resolve_commit", start, answer=commit)

    for adapter_ in (git, fake):
        assert adapter_.checkout_new_branch(TICKET, start) is None
        assert (adapter_.current_branch(), adapter_.branch_upstream(TICKET),
                adapter_.resolve_commit("HEAD")) == (TICKET, None, commit)


@pytest.mark.parametrize("name, start, stderr", [
    (PARENT, "HEAD", "fatal: a branch named '%s' already exists\n" % PARENT),
    (TICKET, "refs/heads/nope",
     "fatal: 'refs/heads/nope' is not a commit and a branch '%s' cannot be created from it\n"
     % TICKET),
], ids=["taken", "no-such-start"])
def test_a_new_branch_git_refuses_to_check_out_gives_its_status_and_stderr_the_same_from_both(
        forking, name, start, stderr):
    git, fake = Git(cwd=str(forking)), FakeGit(branches={PARENT: None})
    fake.seed("resolve_commit", "HEAD", answer=run_git(forking, "rev-parse", "HEAD"))
    real = git.checkout_new_branch(name, start)

    # As for a refused rename: the real run is held to its status and the
    # names its refusal quotes, the fake to today's wording exactly.
    assert fake.checkout_new_branch(name, start) == GitFailure(128, stderr)
    assert real.code == 128
    assert real.stderr.startswith("fatal: ") and "'%s'" % name in real.stderr
    assert (git.current_branch(), fake.current_branch()) == (PARENT, None)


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


def test_a_branch_that_does_not_exist_is_refused_with_git_s_status_and_stderr_from_both(forking):
    git, fake = Git(cwd=str(forking)), FakeGit(branches={PARENT: None})
    fake.seed("current_branch", answer=PARENT)
    real = git.checkout_existing_branch("nope")

    assert fake.checkout_existing_branch("nope") == GitFailure(
        1, "error: pathspec 'nope' did not match any file(s) known to git\n")
    assert real.code == 1 and "'nope'" in real.stderr
    assert (git.current_branch(), fake.current_branch()) == (PARENT, PARENT)


def test_a_worktree_is_added_on_an_existing_branch_the_same_from_a_real_repo_and_the_fake(
        forking):
    run_git(forking, "branch", TICKET)
    path = forking / ".orchestrator" / "worktrees" / "t5"

    assert alike(Git(cwd=str(forking)), "worktree_add", str(path), TICKET) is None
    assert run_git(path, "symbolic-ref", "HEAD") == "refs/heads/" + TICKET


def test_a_worktree_git_refuses_to_add_gives_its_status_and_stderr(forking):
    path = forking / ".orchestrator" / "worktrees" / "t5"
    failed = Git(cwd=str(forking)).worktree_add(str(path), "nope")

    assert failed.code == 128 and failed.stderr.startswith("fatal: ")
    assert not path.exists()


def test_an_unseeded_worktree_add_on_the_fake_fails_with_no_stderr():
    assert FakeGit().worktree_add("/main/.orchestrator/worktrees/t5", TICKET) == GitFailure(1, "")


# --- side-checkout add's operations, run in the main checkout they name ----------


def test_the_base_fetch_in_a_named_checkout_moves_its_remote_ref_the_same_from_both(
        forking, tmp_path):
    run_git(forking, "update-ref", "-d", "refs/remotes/origin/" + PARENT)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()

    assert alike(Git(cwd=str(elsewhere)), "fetch_branch_at", str(forking), PARENT) is None
    assert run_git(forking, "rev-parse", "refs/remotes/origin/" + PARENT) == tip(forking, PARENT)
    assert command_fails_alike(Git(cwd=str(elsewhere)), "fetch_branch_at", str(forking),
                               "nowhere").stderr.startswith("fatal: ")


def test_a_detached_worktree_is_added_at_a_ref_the_same_from_a_real_repo_and_the_fake(
        forking, tmp_path):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    path = forking / ".orchestrator" / "checkouts" / "alpha"

    assert alike(Git(cwd=str(elsewhere)), "worktree_add_detached_at", str(forking), str(path),
                 "refs/remotes/origin/" + PARENT) is None
    assert run_git(path, "branch", "--show-current") == ""
    assert run_git(path, "rev-parse", "HEAD") == tip(forking, PARENT)


def test_a_detached_worktree_git_refuses_to_add_gives_its_status_and_stderr(forking):
    path = forking / ".orchestrator" / "checkouts" / "alpha"
    failed = Git().worktree_add_detached_at(str(forking), str(path), "refs/remotes/origin/nope")

    assert failed.code == 128 and failed.stderr.startswith("fatal: ")
    assert not path.exists()
    assert FakeGit().worktree_add_detached_at(str(forking), str(path), "x") == GitFailure(1, "")


# --- the lens bench's operations, run in the checkout they name -------------------


def test_a_checkout_s_root_is_read_from_a_directory_in_it_the_same_from_both(forking, tmp_path):
    inside = forking / "sub"
    inside.mkdir()

    assert alike(Git(cwd=str(tmp_path)), "toplevel_read_at", str(inside)) == str(forking)


def test_a_root_read_outside_any_checkout_gives_git_s_status_and_stderr(tmp_path, monkeypatch):
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    failed = Git().toplevel_read_at(str(tmp_path))

    assert failed.code == 128 and failed.stderr.startswith("fatal: ")
    assert FakeGit().toplevel_read_at(str(tmp_path)) == GitFailure(1, "")


def test_a_file_is_shown_at_a_revision_as_bytes_the_same_from_both(forking, tmp_path):
    assert alike(Git(cwd=str(tmp_path)), "show_at", str(forking), "HEAD:a.txt") == b"a\n"
    failed = Git().show_at(str(forking), "HEAD:nope.txt")
    assert failed.code == 128 and failed.stderr.startswith("fatal: ")
    assert FakeGit().show_at(str(forking), "HEAD:nope.txt") == GitFailure(1, "")


def test_a_dirty_worktree_is_force_removed_then_pruned_the_same_from_both(forking, tmp_path):
    path = tmp_path / "spare"
    run_git(forking, "worktree", "add", "-q", "--detach", str(path), "HEAD")
    (path / "a.txt").write_text("changed\n")

    assert alike(Git(), "worktree_force_remove_at", str(forking), str(path)) is None
    assert not path.exists()
    assert command_fails_alike(Git(), "worktree_force_remove_at", str(forking),
                               str(path)).stderr.startswith("fatal: ")
    assert alike(Git(), "worktree_prune_at", str(forking)) is None
    assert run_git(forking, "worktree", "list").count("\n") == 0
    assert command_fails_alike(Git(), "worktree_prune_at",
                               str(tmp_path / "nowhere")).stderr.startswith("fatal: ")


@pytest.fixture
def landing(forking):
    """<forking> with TICKET forked from PARENT and checked out in its ticket
    worktree, as ticket_t5 adds it, and one commit on each since: (the main
    checkout, the ticket worktree)."""
    wt = ticket_t5(forking, TICKET)
    committed(wt, {"b.txt": "b\n"}, "ticket")
    committed(forking, {"c.txt": "c\n"}, "parent")
    return forking, wt


def conflicted(landing):
    """<landing>'s two branches, each with its own edit of a.txt since the
    fork, as conflict_edits makes them: the ticket branch's tip."""
    main, wt = landing
    conflict_edits(wt, main, "a.txt")
    return tip(main, TICKET)


def test_a_ticket_branch_rebases_onto_its_parent_in_its_worktree_the_same_from_both(landing):
    main, wt = landing

    assert alike(Git(cwd=str(main)), "rebase_at", str(wt), "refs/heads/" + PARENT) is None
    assert run_git(wt, "rev-parse", "HEAD~1") == tip(main, PARENT)


def test_a_conflicting_rebase_stops_on_its_unmerged_paths_and_its_abort_restores_the_tip(
        landing):
    main, wt = landing
    before = conflicted(landing)
    git = Git(cwd=str(main))
    stopped = git.rebase_at(str(wt), "refs/heads/" + PARENT)

    assert stopped.code == 1 and stopped.stderr.startswith("error: could not apply ")
    assert alike(git, "unmerged_paths_at", str(wt)) == ["a.txt"]
    assert alike(git, "rebase_abort_at", str(wt)) is None
    assert (tip(main, TICKET), git.unmerged_paths_at(str(wt))) == (before, [])


def test_an_unmerged_path_listing_that_cannot_run_reads_as_none_the_same_from_both(tmp_path):
    assert fails_alike(Git(cwd=str(tmp_path)), "unmerged_paths_at", str(tmp_path)) == []


def test_aborting_no_rebase_gives_git_s_status_and_stderr(landing):
    failed = Git().rebase_abort_at(str(landing[1]))

    assert failed.code == 128 and failed.stderr.startswith("fatal: ")
    assert FakeGit().rebase_abort_at(str(landing[1])) == GitFailure(1, "")


def test_the_parent_fast_forwards_to_its_rebased_ticket_branch_in_its_checkout(landing):
    main, wt = landing
    git = Git(cwd=str(wt))
    git.rebase_at(str(wt), "refs/heads/" + PARENT)

    assert alike(git, "merge_ff_only_at", str(main), "refs/heads/" + TICKET) is None
    assert (tip(main, PARENT), run_git(main, "rev-parse", "HEAD")) == (tip(main, TICKET),) * 2


def test_a_parent_that_cannot_fast_forward_is_left_at_its_tip(landing):
    main, _ = landing
    before = tip(main, PARENT)
    failed = Git().merge_ff_only_at(str(main), "refs/heads/" + TICKET)

    # git's hint lines ahead of its fatal: line come and go between versions.
    assert failed.code == 128 and "\nfatal: " in "\n" + failed.stderr
    assert tip(main, PARENT) == before
    assert FakeGit().merge_ff_only_at(str(main), "refs/heads/" + TICKET) == GitFailure(1, "")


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
    assert git.rebase_at(str(wt), "refs/heads/" + PARENT) is None
    assert run_git(wt, "rev-parse", "HEAD~1") == tip(main, PARENT)
    assert git.merge_ff_only_at(str(main), "refs/heads/" + TICKET) is None
    assert alike(git, "is_ancestor", "refs/heads/" + TICKET, "refs/heads/" + PARENT) is True


# --- the clean-tree check's and the discard sequence's operations ---------------


def test_a_checkout_s_status_reads_the_same_from_a_real_repo_and_the_fake(landing, tmp_path):
    main, wt = landing
    (wt / "b.txt").write_text("edited\n")
    (wt / "new.txt").write_text("new\n")
    git = Git(cwd=str(tmp_path))

    assert alike(git, "status_at", str(main)) == ""
    assert alike(git, "status_at", str(wt)) == " M b.txt\n?? new.txt\n"


def test_a_checkout_s_short_head_reads_the_same_from_a_real_repo_and_the_fake(landing, tmp_path):
    main, _ = landing
    git = Git(cwd=str(tmp_path))

    assert alike(git, "short_head_at", str(main)) == run_git(main, "rev-parse", "--short", "HEAD")
    assert fails_alike(git, "short_head_at", str(tmp_path)) is None


def test_a_status_that_cannot_run_gives_git_s_status_and_stderr(tmp_path):
    failed = Git().status_at(str(tmp_path))

    assert failed.code == 128 and failed.stderr.startswith("fatal: not a git repository")
    assert FakeGit().status_at(str(tmp_path)) == GitFailure(1, "")


def test_a_merge_in_progress_is_seen_and_aborted_the_same_from_a_real_repo_and_the_fake(
        landing):
    main, _ = landing
    conflicted(landing)
    run_git_failing(main, "merge", "-q", TICKET)
    git = Git()

    assert alike(git, "merge_in_progress_at", str(main)) is True
    assert alike(git, "merge_abort_at", str(main)) is None
    assert fails_alike(git, "merge_in_progress_at", str(main)) is False
    assert command_fails_alike(git, "merge_abort_at", str(main)).stderr.startswith("fatal: ")


def test_a_hard_reset_and_a_clean_discard_tracked_then_untracked_work_the_same_from_both(
        landing):
    _, wt = landing
    (wt / "b.txt").write_text("edited\n")
    (wt / "sub").mkdir()
    (wt / "sub" / "new.txt").write_text("new\n")
    git = Git()

    assert alike(git, "reset_hard_at", str(wt)) is None
    assert git.status_at(str(wt)) == "?? sub/\n"
    assert alike(git, "clean_at", str(wt)) is None
    assert git.status_at(str(wt)) == ""


def test_a_reset_or_clean_that_cannot_run_fails_the_same_from_both(tmp_path):
    git = Git()

    assert command_fails_alike(git, "reset_hard_at", str(tmp_path)).stderr.startswith("fatal: ")
    assert command_fails_alike(git, "clean_at", str(tmp_path)).stderr.startswith("fatal: ")


# --- branch sync's operations ----------------------------------------------------------


def test_a_plain_merge_makes_a_merge_commit_with_git_s_own_message_the_same_from_both(
        landing):
    main, _ = landing
    before = tip(main, PARENT)

    assert alike(Git(cwd=str(main)), "merge_no_edit_at", str(main), "refs/heads/" + TICKET) is None
    assert (run_git(main, "rev-parse", "HEAD^1"), run_git(main, "rev-parse", "HEAD^2")) == (
        before, tip(main, TICKET))
    assert run_git(main, "log", "-1", "--format=%s") == (
        "Merge branch 'refs/heads/%s' into %s" % (TICKET, PARENT))


def test_a_conflicting_merge_fails_leaving_the_merge_in_progress(landing):
    main, _ = landing
    conflicted(landing)
    before = tip(main, PARENT)
    git = Git(cwd=str(main))
    failed = git.merge_no_edit_at(str(main), "refs/heads/" + TICKET)

    assert failed.code == 1 and git.merge_in_progress_at(str(main)) is True
    assert tip(main, PARENT) == before
    assert FakeGit().merge_no_edit_at(str(main), "refs/heads/" + TICKET) == GitFailure(1, "")


def test_the_newest_merge_on_the_first_parent_chain_is_found_under_fix_commits(landing):
    main, _ = landing
    git = Git(cwd=str(main))
    unmerged = alike(git, "newest_merge_commit", "HEAD")
    run_git(main, "merge", "-q", "--no-edit", "refs/heads/" + TICKET)
    merge = run_git(main, "rev-parse", "HEAD")
    committed(main, {"fix.txt": "fix\n"}, "a fix above the merge")

    assert (unmerged, alike(git, "newest_merge_commit", "HEAD")) == (None, merge)


def test_a_commit_s_second_parent_reads_the_same_from_both(landing):
    main, _ = landing
    git = Git(cwd=str(main))
    run_git(main, "merge", "-q", "--no-edit", "refs/heads/" + TICKET)

    assert alike(git, "second_parent", run_git(main, "rev-parse", "HEAD")) == tip(main, TICKET)
    assert fails_alike(git, "second_parent", run_git(main, "rev-parse", "HEAD^1")) is None
    assert fails_alike(git, "second_parent", "nosuch") is None


def test_there_is_no_newest_merge_where_git_cannot_read_the_chain(tmp_path):
    assert fails_alike(Git(cwd=str(tmp_path)), "newest_merge_commit", "HEAD") is None
