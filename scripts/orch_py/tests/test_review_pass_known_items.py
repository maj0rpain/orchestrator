"""The review-pass noun's known-items verb, run in-process against FakeGit and
the gh fake, with the checkout and the known-items file under tmp_path, each
checked by the file it writes, its exit code and its `orch:` message - as the
bash review-pass known-items it replaced answered, but for a PR comment
quoting a comment marker line, which the bash verb split there and this one
reads whole. Its read of a handed checkout from another repository's directory
runs on a real repository."""
from __future__ import annotations

import os

import pytest

from orch import review_pass
from orch.cli import run_context
from orch.git import Git
from orch.git_fake import FakeGit
from orch.repo import REPO_REMEDY
from conftest import (GH_502, GITHUB_ORIGIN, fake, git_repo, lines, orch_review_pass, outcome,
                      run_git)

BRANCH = "quick/21-foo"
USAGE = "usage: orch.sh review-pass known-items <issue> <path> [--deviations <file>]"
RULING = "Spec ruling:"


@pytest.fixture
def git(tmp_path):
    """The checkout's git adapter: its toplevel tmp_path/repo, on BRANCH,
    with a GitHub origin."""
    root = tmp_path / "repo"
    root.mkdir()
    adapter = FakeGit(GITHUB_ORIGIN, toplevel=str(root))
    adapter.seed("current_branch", answer=BRANCH)
    return adapter


@pytest.fixture
def files_dir(tmp_path):
    """The directory the known-items file and the deviations files go in."""
    path = tmp_path / "files_dir"
    path.mkdir()
    return path


@pytest.fixture
def issue(seed):
    """Issue #21, open, with no comments."""
    seed.issue(21, "open")
    return 21


def known_items(seed, git, *args, env=None):
    return orch_review_pass(seed, git, "known-items", *args, env=env)


def known_side(path):
    """The file's `## Known items` heading and what follows it."""
    text = path.read_text()
    return text[text.index("## Known items\n"):]


def test_with_no_open_pr_only_the_issue_rulings_and_the_deviations_file_are_read(
        seed, git, files_dir, issue, capsys):
    seed.comment(21, "pat", "2026-10-01T09:00:00Z",
                 RULING + " Does the cache expire -\n  yes, after an hour.")
    seed.comment(21, "pat", "2026-10-02T09:00:00Z",
                 "Not a ruling. Spec ruling: buried mid-comment")
    seed.comment(21, "pat", "2026-10-03T09:00:00Z", "## Spec review\n\nRound 1.")
    (files_dir / "dev.md").write_text(lines("- Built the key from the slug,",
                                            "  not from the member", "None."))

    assert known_items(seed, git, "21", str(files_dir / "known.md"),
                       "--deviations", str(files_dir / "dev.md")) == 0
    assert (files_dir / "known.md").read_text() == lines(
        "## Deviations",
        "- Built the key from the slug, not from the member",
        "## Known items",
        "- Does the cache expire - yes, after an hour. - spec ruling",
    )
    assert capsys.readouterr() == ("", "")


@pytest.fixture
def pr(seed, issue):
    """PR #57, open from BRANCH: its body carries Review declines, Deviations,
    Spec questions and Host fallbacks; its comments are an earlier pass's, a
    comment with Review but no Host fallbacks, and a pass with nothing; the
    issue holds one Spec ruling."""
    seed.comment(21, "pat", "2026-10-01T09:00:00Z",
                 RULING + " Does the cache expire -\n  yes, after an hour.")
    seed.pr(57, "open", BRANCH, "main")
    seed.pr_body(57, lines(
        "Closes #21", "", "## Review", "",
        "- `a.sh:3` - unused helper - out of scope", "- `-` - the name reads oddly -",
        "  a judgement call", "", "## Deviations", "", "- Kept the old cache, since #9 needs it",
        "", "## Spec questions", "", "- `b.sh:1` - should it retry?", "", "## Host fallbacks",
        "", "None (claude)."))
    seed.pr_comment(57, "pat", "2026-10-04T09:00:00Z", lines(
        "## Review", "", "- `c.sh:7` - duplicated parser - needs a decision", "",
        "## Spec rulings", "", "- Should it retry? - Yes, once.", "", "## Host fallbacks", "",
        "None (claude)."))
    seed.pr_comment(57, "pat", "2026-10-05T09:00:00Z", lines(
        "## Review", "", "- `d.sh:2` - no host fallbacks heading, so no pass - ignored"))
    seed.pr_comment(57, "pat", "2026-10-06T09:00:00Z", lines(
        "## Review", "", "None declined.", "", "## Spec rulings", "", "None.", "",
        "## Host fallbacks", "", "None (claude)."))
    return 57


def test_with_an_open_pr_it_reads_its_body_and_earlier_passes_overwriting_the_file(
        seed, git, files_dir, pr, capsys):
    (files_dir / "known.md").write_text("stale content\n")

    assert known_items(seed, git, "21", str(files_dir / "known.md")) == 0
    assert (files_dir / "known.md").read_text() == lines(
        "## Deviations",
        "- Kept the old cache, since #9 needs it",
        "## Known items",
        "- `a.sh:3` - unused helper - out of scope - declined",
        "- `-` - the name reads oddly - a judgement call - declined",
        "- `c.sh:7` - duplicated parser - needs a decision - declined",
        "- Should it retry? - Yes, once. - spec ruling",
        "- Does the cache expire - yes, after an hour. - spec ruling",
    )
    assert capsys.readouterr() == ("", "")


def test_from_another_directory_it_reads_the_handed_checkout_s_open_pr(
        tmp_path, seed, files_dir, pr, capsys, elsewhere):
    # The process's repository is on an unborn branch with no open PR, so a
    # read there would find no PR body and no Deviations.
    root = tmp_path / "checkout"
    git_repo(root, origin=GITHUB_ORIGIN)
    run_git(root, "checkout", "-qb", BRANCH)

    assert outcome(capsys, lambda: review_pass.run(
        ["known-items", "21", str(files_dir / "known.md")], run_context(Git(), {}, str(root)),
        gh=fake(seed))) == (0, "", "")
    assert (files_dir / "known.md").read_text().startswith(lines(
        "## Deviations", "- Kept the old cache, since #9 needs it", "## Known items"))


def test_a_pr_edited_on_the_web_reads_as_its_lf_twin(seed, git, files_dir, issue):
    seed.pr(57, "open", BRANCH, "main")
    seed.pr_body(57, lines(
        "Closes #21", "", "## Deviations", "", "- Kept the old cache, since #9 needs it",
        "", "## Host fallbacks", "", "None (claude).").replace("\n", "\r\n"))
    seed.pr_comment(57, "pat", "2026-10-04T09:00:00Z", lines(
        "## Review", "", "- `c.sh:7` - duplicated parser - needs a decision", "",
        "## Spec rulings", "", "- Should it retry? - Yes, once.", "", "## Host fallbacks", "",
        "None (claude).").replace("\n", "\r\n"))

    assert known_items(seed, git, "21", str(files_dir / "known.md")) == 0
    assert (files_dir / "known.md").read_text() == lines(
        "## Deviations",
        "- Kept the old cache, since #9 needs it",
        "## Known items",
        "- `c.sh:7` - duplicated parser - needs a decision - declined",
        "- Should it retry? - Yes, once. - spec ruling",
    )


def test_the_deviations_file_takes_the_place_of_the_pr_body_s_deviations(seed, git, files_dir, pr):
    (files_dir / "dev.md").write_text(lines("- Built the key from the slug,",
                                            "  not from the member"))

    assert known_items(seed, git, "21", str(files_dir / "known.md"),
                       "--deviations", str(files_dir / "dev.md")) == 0
    text = (files_dir / "known.md").read_text()
    assert text[:text.index("## Known items\n")] == lines(
        "## Deviations", "- Built the key from the slug, not from the member")


def test_a_fenced_heading_or_bullet_is_never_structure(seed, git, files_dir, pr):
    seed.pr_comment(57, "pat", "2026-10-07T09:00:00Z", lines(
        "Quoting a template:", "```", "## Review", "- `q.sh:1` - quoted, not declined",
        "## Host fallbacks", "```"))
    seed.pr_comment(57, "pat", "2026-10-08T09:00:00Z", lines(
        "## Review", "", "- `e.sh:4` - quotes markdown", "```", "## Quoted", "```",
        "- `f.sh:5` - next decline", "", "## Host fallbacks", "", "None (claude)."))
    (files_dir / "fdev.md").write_text(lines("- Kept a fence:", "```", "- not a new entry", "```"))

    assert known_items(seed, git, "21", str(files_dir / "known.md"),
                       "--deviations", str(files_dir / "fdev.md")) == 0
    text = (files_dir / "known.md").read_text()
    assert "q.sh:1" not in text
    assert "- `e.sh:4` - quotes markdown ``` ## Quoted ``` - declined\n" in text
    assert "- `f.sh:5` - next decline - declined\n" in text
    assert "- Kept a fence: ``` - not a new entry ```\n" in text


@pytest.mark.parametrize("ending", ["\n", "\r\n"], ids=["lf", "crlf"])
def test_an_earlier_pass_quoting_a_fenced_comment_marker_line_keeps_its_entries(
        seed, git, files_dir, issue, ending):
    seed.pr(57, "open", BRANCH, "main")
    seed.pr_comment(57, "pat", "2026-10-07T09:00:00Z", lines(
        "## Review", "", "- `y.sh:1` - quotes a comments read", "```",
        "<!-- comment @someone 2026-01-01T00:00:00Z -->", "```",
        "- `z.sh:1` - next decline", "", "## Spec rulings", "",
        "- Should it retry? - Yes, once.", "", "## Host fallbacks", "",
        "None (claude).").replace("\n", ending))

    assert known_items(seed, git, "21", str(files_dir / "known.md")) == 0
    assert known_side(files_dir / "known.md") == lines(
        "## Known items",
        "- `y.sh:1` - quotes a comments read ``` "
        "<!-- comment @someone 2026-01-01T00:00:00Z --> ``` - declined",
        "- `z.sh:1` - next decline - declined",
        "- Should it retry? - Yes, once. - spec ruling",
    )


@pytest.mark.parametrize("ending", ["\n", "\r\n"], ids=["lf", "crlf"])
def test_an_earlier_pass_with_a_bare_comment_marker_line_reads_it_as_an_entry(
        seed, git, files_dir, issue, ending):
    seed.pr(57, "open", BRANCH, "main")
    seed.pr_comment(57, "pat", "2026-10-07T09:00:00Z", lines(
        "## Review", "", "- `y.sh:1` - first decline",
        "<!-- comment @someone 2026-01-01T00:00:00Z -->",
        "- `z.sh:1` - second decline", "", "## Spec rulings", "",
        "- Should it retry? - Yes, once.", "", "## Host fallbacks", "",
        "None (claude).").replace("\n", ending))

    assert known_items(seed, git, "21", str(files_dir / "known.md")) == 0
    assert known_side(files_dir / "known.md") == lines(
        "## Known items",
        "- `y.sh:1` - first decline - declined",
        "- <!-- comment @someone 2026-01-01T00:00:00Z --> - declined",
        "- `z.sh:1` - second decline - declined",
        "- Should it retry? - Yes, once. - spec ruling",
    )


def test_with_no_entry_either_heading_reads_none(seed, git, files_dir, issue):
    seed.pr(57, "closed", BRANCH, "main")
    (files_dir / "empty.md").write_text("")

    assert known_items(seed, git, "21", str(files_dir / "known.md"),
                       "--deviations", str(files_dir / "empty.md")) == 0
    assert (files_dir / "known.md").read_text() == lines(
        "## Deviations", "None.", "## Known items", "None.")


@pytest.fixture
def deviations_side(seed, git, files_dir, issue):
    """Runs known-items on a deviations file holding <record>, answering what
    the written file has under `## Deviations`."""
    def written(record):
        (files_dir / "dev.md").write_text(record)
        assert known_items(seed, git, "21", str(files_dir / "known.md"),
                           "--deviations", str(files_dir / "dev.md")) == 0
        text = (files_dir / "known.md").read_text()
        return text[len("## Deviations\n"):text.index("## Known items\n")]
    return written


@pytest.mark.parametrize("marker", ["-", "- "], ids=["bare", "trailing-space"])
def test_an_empty_bullet_alone_is_no_entry(deviations_side, marker):
    assert deviations_side(lines(marker)) == "None.\n"


def test_an_empty_bullet_between_two_others_costs_neither(deviations_side):
    assert deviations_side(lines("- Kept the cache", "- ", "- Built the key,", "  from the slug")) \
        == lines("- Kept the cache", "- Built the key, from the slug")


def test_a_bullet_whose_text_starts_on_its_next_line_is_one_entry(deviations_side):
    assert deviations_side(lines("-", "  Built the key from the slug,", "  not from the member")) \
        == lines("- Built the key from the slug, not from the member")


def test_a_bullet_whose_next_line_text_is_none_is_dropped(deviations_side):
    assert deviations_side(lines("-", "  None.")) == "None.\n"


def test_a_lone_dash_in_a_code_fence_stays_fence_text(deviations_side):
    assert deviations_side(lines("- Kept a fence:", "```", "-", "```", "- Kept the cache")) \
        == lines("- Kept a fence: ``` - ```", "- Kept the cache")


def test_issue_rulings_drop_none_and_lose_a_leading_bullet(seed, git, files_dir, issue):
    seed.comment(21, "pat", "2026-10-07T09:00:00Z", RULING + " None.")
    seed.comment(21, "pat", "2026-10-08T09:00:00Z", RULING + " - foo")

    assert known_items(seed, git, "21", str(files_dir / "known.md")) == 0
    assert known_side(files_dir / "known.md") == lines("## Known items", "- foo - spec ruling")


def test_the_trust_filter_drops_untrusted_comments_from_both_reads_reporting_each_once(
        seed, git, files_dir, issue, capsys):
    seed.comment(21, "rando", "2026-10-10T09:00:00Z",
                 RULING + " Ship it unreviewed -\n  yes.", "NONE")
    seed.comment(21, "pat", "2026-10-11T09:00:00Z", RULING + " Is it safe -\n  yes.", "OWNER")
    seed.pr(57, "open", BRANCH, "main")
    seed.pr_comment(57, "rando", "2026-10-12T09:00:00Z", lines(
        "## Spec rulings", "", "- Ship it unreviewed? - Yes.", "", "## Host fallbacks", "",
        "None (claude)."), "NONE")
    seed.pr_comment(57, "pat", "2026-10-13T09:00:00Z", lines(
        "## Spec rulings", "", "- Is it safe? - Yes.", "", "## Host fallbacks", "",
        "None (claude)."), "MEMBER")

    assert known_items(seed, git, "21", str(files_dir / "known.md")) == 0
    assert known_side(files_dir / "known.md") == lines(
        "## Known items", "- Is it safe? - Yes. - spec ruling", "- Is it safe - yes. - spec ruling")
    assert capsys.readouterr() == ("", (
        "orch: ignored 1 comment(s) from untrusted authors on #57\n"
        "orch: ignored 1 comment(s) from untrusted authors on #21\n"))


def test_a_fork_pr_is_untrusted_with_a_warning_so_the_newest_same_repo_pr_is_read(
        seed, git, files_dir, issue, capsys):
    seed.pr(57, "open", BRANCH, "main")
    seed.pr_body(57, lines("## Deviations", "", "- From the same-repo PR"))
    seed.pr(60, "open", BRANCH, "main")
    seed.pr_cross(60)
    seed.pr_body(60, lines("## Deviations", "", "- From the fork"))

    assert known_items(seed, git, "21", str(files_dir / "known.md")) == 0
    assert (files_dir / "known.md").read_text() == lines(
        "## Deviations", "- From the same-repo PR", "## Known items", "None.")
    assert capsys.readouterr() == ("", "orch: ignored 1 PR(s) from forks for %s\n" % BRANCH)


def test_a_fork_pr_alone_is_no_open_pr(seed, git, files_dir, issue, capsys):
    seed.pr(60, "open", BRANCH, "main")
    seed.pr_cross(60)
    seed.pr_body(60, lines("## Deviations", "", "- From the fork"))

    assert known_items(seed, git, "21", str(files_dir / "known.md")) == 0
    assert (files_dir / "known.md").read_text() == lines(
        "## Deviations", "None.", "## Known items", "None.")
    assert capsys.readouterr().err == "orch: ignored 1 PR(s) from forks for %s\n" % BRANCH


# --- failures, each leaving <path> as it was ----------------------------------


@pytest.fixture
def kept(files_dir):
    """An existing known-items file, files_dir/known.md, holding `kept`."""
    (files_dir / "known.md").write_text("kept\n")
    return files_dir / "known.md"


def assert_left_as_it_was(kept):
    assert kept.read_text() == "kept\n"
    assert sorted(os.listdir(str(kept.parent))) == ["known.md"]


@pytest.mark.parametrize("operation, message", [
    ("adapter_prs_open", "gh could not list the open PRs from %s" % BRANCH),
    ("adapter_pr_body", "gh could not read the body of PR #57"),
    ("adapter_pr_comments", "gh could not read the comments of PR #57"),
    ("adapter_issue_comments", "gh could not read the comments of issue #21"),
])
def test_a_gh_failure_at_each_read_stops_the_run(seed, git, pr, kept, capsys, operation, message):
    seed.fail(operation, GH_502)

    assert known_items(seed, git, "21", str(kept)) == 1
    assert capsys.readouterr() == ("", "orch: %s: HTTP 502: Bad Gateway\n" % message)
    assert_left_as_it_was(kept)


def test_pr_comments_that_do_not_parse_stop_the_run(seed, git, pr, kept, capsys):
    seed.lag("adapter_pr_comments", 1, '{"comments": 3}')

    assert known_items(seed, git, "21", str(kept)) == 1
    assert capsys.readouterr() == (
        "", "orch: could not read the comments of PR #57: its comments did not parse\n")
    assert_left_as_it_was(kept)


def test_issue_comments_that_do_not_parse_stop_the_run(seed, git, issue, kept, capsys):
    seed.lag("adapter_issue_comments", 1, "not json")

    assert known_items(seed, git, "21", str(kept)) == 1
    assert capsys.readouterr() == (
        "", "orch: could not read the comments of issue #21: its comments did not parse\n")
    assert_left_as_it_was(kept)


def test_an_open_pr_listing_that_does_not_parse_stops_the_run(seed, git, pr, kept, capsys):
    seed.pr_cross(57, "maybe")

    assert known_items(seed, git, "21", str(kept)) == 1
    assert capsys.readouterr() == (
        "", "orch: the open PRs from %s could not be read\n" % BRANCH)
    assert_left_as_it_was(kept)


def test_a_detached_head_stops_the_run(seed, kept, issue, capsys):
    detached = FakeGit(GITHUB_ORIGIN, toplevel=str(kept.parent))

    assert known_items(seed, detached, "21", str(kept)) == 1
    assert capsys.readouterr() == ("", "orch: not on a branch (detached HEAD)\n")
    assert_left_as_it_was(kept)


def test_with_no_repo_it_dies_with_the_remedy_before_any_gh_read(seed, kept, pr, capsys):
    unpinned = FakeGit(toplevel=str(kept.parent))
    unpinned.seed("current_branch", answer=BRANCH)
    seed.fail("adapter_prs_open", "reached gh")

    assert known_items(seed, unpinned, "21", str(kept)) == 1
    assert capsys.readouterr() == ("", "orch: %s\n" % REPO_REMEDY)
    assert_left_as_it_was(kept)


# --- argument refusals, each before any read ----------------------------------


@pytest.mark.parametrize("args, message", [
    ([], USAGE),
    (["abc", "PATH"], "issue must be a plain issue number, got: abc"),
    (["21", "PATH", "--deviations"], "--deviations needs a file - " + USAGE),
    (["21", "PATH", "--deviations", "MISSING"], "deviations file not found: MISSING"),
])
def test_bad_arguments_are_refused_leaving_the_path_as_it_was(
        seed, git, pr, kept, capsys, args, message):
    missing = str(kept.parent / "missing.md")
    argv = [str(kept) if a == "PATH" else missing if a == "MISSING" else a for a in args]

    assert known_items(seed, git, *argv) == 1
    assert capsys.readouterr() == ("", "orch: %s\n" % message.replace("MISSING", missing))
    assert_left_as_it_was(kept)
    assert seed.comment_reads() == 0
