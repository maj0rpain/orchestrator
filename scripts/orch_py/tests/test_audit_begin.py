"""The audit noun's begin verb, run in-process against FakeGit - or, for a
handed checkout read from another repository's directory, a real repository -
with the checkout, its run directory and its git exclude file under tmp_path, each
checked by its stdout, its exit code, its `orch:` message and the files it
leaves."""
from __future__ import annotations

import pytest

from orch import audit
from orch.cli import run_context
from orch.git import Git
from orch.git_fake import FakeGit
from conftest import AUDIT_CLOCK, AUDIT_USAGE, committed, git_repo, orch_audit, outcome

HEAD = "0123456789abcdef0123456789abcdef01234567"
# The run directory's stamp: AUDIT_CLOCK's UTC time.
STAMP = "20300102-030405"


@pytest.fixture
def root(tmp_path):
    """The checkout's root, tmp_path/repo, holding a .git directory with no
    info directory in it."""
    path = tmp_path / "repo"
    (path / ".git").mkdir(parents=True)
    return path


def checkout_git(root):
    """The checkout's git adapter: its toplevel <root>, HEAD at HEAD, and its
    common directory <root>/.git."""
    git = FakeGit(toplevel=str(root))
    git.seed("resolve_commit", "HEAD", answer=HEAD)
    git.seed("git_common_dir", answer=str(root / ".git"))
    return git


def run_dir(root, kind):
    return root / ".orchestrator" / "audit" / ("%s-%s" % (kind, STAMP))


def exclude_of(root):
    return root / ".git" / "info" / "exclude"


@pytest.mark.parametrize("kind", ["code", "docs", "tests"])
def test_begin_makes_the_kind_s_run_directory_and_prints_its_absolute_path(root, capsys, kind):
    assert orch_audit(checkout_git(root), "begin", kind) == 0

    assert capsys.readouterr() == ("%s\n" % run_dir(root, kind), "")
    assert run_dir(root, kind).is_dir()
    assert (run_dir(root, kind) / "record").read_text() == "kind %s\ncommit %s\n" % (kind, HEAD)


def test_begin_makes_a_missing_info_directory_and_excludes_the_plugin_s_directories(root, capsys):
    assert orch_audit(checkout_git(root), "begin", "code") == 0

    assert exclude_of(root).read_text() == ".orchestrator/\n.scratch/\n"


def test_begin_from_another_directory_records_the_handed_checkout_s_head(
        root, capsys, elsewhere):
    # The process's repository is on an unborn branch, with no HEAD commit.
    git_repo(root)
    head = committed(root, {"a.txt": "a\n"}, "one")

    assert outcome(capsys, lambda: audit.run(["begin", "code"], run_context(Git(), {}, str(root)),
                                             clock=lambda: AUDIT_CLOCK)) == (
        0, "%s\n" % run_dir(root, "code"), "")
    assert (run_dir(root, "code") / "record").read_text() == "kind code\ncommit %s\n" % head


@pytest.mark.parametrize("argv", [["begin", "bogus"], ["bogus"]],
                         ids=["unknown-kind", "unknown-verb"])
def test_a_refused_begin_prints_the_usage_naming_every_form_and_makes_nothing(root, capsys, argv):
    assert orch_audit(checkout_git(root), *argv) == 1

    assert capsys.readouterr() == ("", AUDIT_USAGE)
    assert not (root / ".orchestrator").exists()
    assert not exclude_of(root).exists()


def test_a_checkout_with_no_head_commit_is_refused_and_makes_nothing(root, capsys):
    git = FakeGit(toplevel=str(root))
    git.seed("git_common_dir", answer=str(root / ".git"))

    assert orch_audit(git, "begin", "code") == 1

    assert capsys.readouterr() == ("", "orch: cannot read the HEAD commit\n")
    assert not (root / ".orchestrator").exists()


def test_an_existing_run_directory_is_never_reused(root, capsys):
    git = checkout_git(root)
    orch_audit(git, "begin", "code")
    (run_dir(root, "code") / "area-1.md").write_text("kept")
    capsys.readouterr()

    assert orch_audit(git, "begin", "code") == 1

    assert capsys.readouterr() == (
        "", "orch: the audit run directory already exists: %s\n" % run_dir(root, "code"))
    assert (run_dir(root, "code") / "area-1.md").read_text() == "kept"
