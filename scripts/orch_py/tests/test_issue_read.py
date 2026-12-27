"""The issue noun's read verbs - fetch, comments, labels, titles, ready, next and
blockers - run in-process against the gh adapter's fake on a tmp_path store,
each checked by its stdout, its exit code, its `orch:` message and the file it
writes."""
from __future__ import annotations

import pytest

from conftest import (ABSENT, CHECKOUT, FOREIGN_BLOCKER, FOREIGN_PARENT_NONE, GH_502, checkout,
                      comments_answer, git_repo, labels_doc, move_elsewhere, orch_issue,
                      write_labels_doc)
from orch import audit, issue
from orch.cli import run_context
from orch.gh import Unparsed
from orch.gh_fake import FakeGh
from orch.git import Git, GitFailure
from orch.git_fake import FakeGit
from orch.repo import REPO_REMEDY, RepoPin


def content(path):
    """The file's contents byte for byte: no newline translation."""
    return path.read_bytes().decode("utf-8")


# --- issue labels ------------------------------------------------------------


def test_labels_prints_the_number_state_and_labels_of_one_issue(seed, capsys):
    seed.issue(90, "open", "bug", "orch:running")

    assert orch_issue(seed, "labels", "90") == 0
    assert capsys.readouterr() == ("90 open bug, orch:running\n", "")


def test_labels_prints_several_issues_in_the_order_named(seed, capsys):
    seed.issue(90, "open", "bug", "orch:running")
    seed.issue(91, "closed", "ready-for-agent")
    seed.issue(92, "open")

    assert orch_issue(seed, "labels", "92", "90", "91") == 0
    assert capsys.readouterr().out == (
        "92 open\n90 open bug, orch:running\n91 closed ready-for-agent\n"
    )


def test_labels_prints_each_number_as_given_a_repeated_one_repeated(seed, capsys):
    seed.issue(90, "open", "bug")
    seed.issue(91, "closed")

    assert orch_issue(seed, "labels", "090", "91", "90", "91") == 0
    assert capsys.readouterr() == (
        "090 open bug\n91 closed\n90 open bug\n91 closed\n", "")


def test_labels_makes_no_single_issue_read(seed, capsys):
    seed.issue(90, "open", "bug")
    seed.issue(91, "closed")
    seed.fail("adapter_issue_state_labels")

    assert orch_issue(seed, "labels", "90", "91") == 0
    assert capsys.readouterr() == ("90 open bug\n91 closed\n", "")


def test_labels_refuses_a_number_that_is_not_plain_before_any_read(seed, capsys):
    seed.issue(90, "open", "bug")
    seed.fail("adapter_issues_state_labels")

    assert orch_issue(seed, "labels", "90", "abc") == 1
    assert capsys.readouterr() == ("", (
        "orch: issue must be a plain issue number, got: abc"
        " (usage: orch.sh issue labels <n>...)\n"
    ))


def test_a_failed_labels_read_prints_no_line(seed, capsys):
    seed.issue(90, "open", "bug", "orch:running")
    seed.issue(91, "closed")
    seed.fail("adapter_issues_state_labels", GH_502)

    assert orch_issue(seed, "labels", "90", "91") == 1
    assert capsys.readouterr() == (
        "", "orch: gh could not read the labels of the named issues: HTTP 502: Bad Gateway\n")


@pytest.mark.parametrize("named, refused", [
    (("90", "99"), "99"),
    (("90", "62"), "62"),
    (("90", "99", "98"), "99"),
], ids=["an unknown number", "a PR's number", "two missing numbers"])
def test_labels_refuses_the_first_number_that_is_no_issue_printing_nothing(
        seed, capsys, named, refused):
    seed.issue(90, "open", "bug")
    seed.issue(62, "open")
    seed.pull(62)

    assert orch_issue(seed, "labels", *named) == 1
    assert capsys.readouterr() == ("", "orch: #%s is not an issue of this repo\n" % refused)


# --- issue ready -------------------------------------------------------------

MAPPED_DOC = labels_doc(("ready-for-agent", "agent go"))


@pytest.mark.parametrize("label", ["ready-for-agent", "Ready-For-Agent"])
def test_an_issue_carrying_the_ready_label_in_any_case_is_ready(seed, capsys, label):
    seed.issue(70, "open", label, "bug")

    assert orch_issue(seed, "ready", "70") == 0
    assert capsys.readouterr() == ("", "")


@pytest.mark.parametrize("labels", [("needs-triage", "bug"), ()], ids=["other", "none"])
def test_an_issue_without_the_ready_label_is_not_ready_and_says_nothing(seed, capsys, labels):
    seed.issue(71, "open", *labels)

    assert orch_issue(seed, "ready", "71") == 1
    assert capsys.readouterr() == ("", "")


def test_ready_honours_the_repo_s_mapped_ready_label(seed, tmp_path):
    git = checkout(tmp_path, MAPPED_DOC)
    seed.issue(73, "open", "agent go")
    seed.issue(74, "open", "ready-for-agent")

    assert orch_issue(seed, "ready", "73", git=git) == 0
    assert orch_issue(seed, "ready", "74", git=git) == 1


def test_ready_from_another_directory_honours_the_handed_checkout_s_mapped_label(
        seed, tmp_path, monkeypatch):
    # The process's repository has no triage-labels doc, so only the handed
    # checkout's makes "agent go" the ready label.
    root = tmp_path / "repo"
    git_repo(root)
    write_labels_doc(root, MAPPED_DOC)
    seed.issue(73, "open", "agent go")
    move_elsewhere(tmp_path, monkeypatch)

    assert issue.run(["ready", "73"], run_context(Git(), {}, str(root)),
                     gh=FakeGh(seed.store, {}, sleep=lambda _: None)) == 0


def test_a_failed_ready_read_exits_2_naming_the_issue(seed, capsys):
    seed.issue(70, "open", "ready-for-agent")
    seed.fail("adapter_issue_state_labels", GH_502)

    assert orch_issue(seed, "ready", "70") == 2
    assert capsys.readouterr() == (
        "", "orch: gh could not read issue #70: HTTP 502: Bad Gateway\n"
    )


@pytest.mark.parametrize("args, message", [
    ((), "usage: orch.sh issue ready <n>"),
    (("abc",), "issue must be a plain issue number, got: abc (usage: orch.sh issue ready <n>)"),
], ids=["no-issue", "not-a-number"])
def test_a_ready_usage_error_exits_2(seed, capsys, args, message):
    assert orch_issue(seed, "ready", *args) == 2
    assert capsys.readouterr() == ("", "orch: %s\n" % message)


def test_ready_with_no_repo_exits_2_with_the_remedy_alone(seed, capsys):
    seed.issue(70, "open")

    assert orch_issue(seed, "ready", "70", pin=RepoPin({}, FakeGit())) == 2
    assert capsys.readouterr() == ("", "orch: %s\n" % REPO_REMEDY)


# --- issue next --------------------------------------------------------------


def titled(seed, n, title, state, *labels):
    seed.issue(n, state, *labels)
    seed.title(n, title)


def test_next_is_the_oldest_open_ready_issue_with_no_phase_label_parent_or_open_blocker(seed, capsys):
    titled(seed, 100, "Old phase", "open", "ready-for-agent", "orch:spec")
    titled(seed, 101, "Old done", "open", "ready-for-agent", "orch:done")
    titled(seed, 102, "Old sub", "open", "ready-for-agent")
    titled(seed, 103, "Old blocked", "open", "ready-for-agent")
    titled(seed, 104, "Old triage", "open", "needs-triage")
    titled(seed, 105, "Old closed", "closed", "ready-for-agent")
    titled(seed, 106, "The parent", "open", "ready-for-agent")
    titled(seed, 107, "Newer", "open", "ready-for-agent")
    titled(seed, 108, "Blocker", "open", "needs-triage")
    seed.sub_issue(106, 102)
    seed.blocked_by(103, 108)

    assert orch_issue(seed, "next") == 0
    assert capsys.readouterr() == ("106\tThe parent\n", "")


def test_an_issue_whose_parent_is_in_another_repository_is_next_with_a_warning(seed, capsys):
    titled(seed, 12, "Unrelated", "open", "needs-triage")
    titled(seed, 109, "Tracked elsewhere", "open", "ready-for-agent")
    seed.foreign_parent(109, "other-owner/other-repo", 12)

    assert orch_issue(seed, "next") == 0
    assert capsys.readouterr() == ("109\tTracked elsewhere\n", FOREIGN_PARENT_NONE % 109)


def test_an_issue_whose_only_blocker_is_closed_is_next(seed, capsys):
    titled(seed, 110, "Closed blocker", "open", "ready-for-agent")
    titled(seed, 111, "Blocker", "closed", "needs-triage")
    seed.blocked_by(110, 111)

    assert orch_issue(seed, "next") == 0
    assert capsys.readouterr().out == "110\tClosed blocker\n"


def test_with_no_dependency_summary_the_blocked_by_listing_decides(seed, capsys):
    titled(seed, 120, "No summary, open blocker", "open", "ready-for-agent")
    titled(seed, 121, "No summary, closed blocker", "open", "ready-for-agent")
    titled(seed, 122, "Open blocker", "open", "needs-triage")
    titled(seed, 123, "Closed blocker", "closed", "needs-triage")
    seed.blocked_by(120, 122)
    seed.blocked_by(121, 123)
    seed.no_dependency_summary(120)
    seed.no_dependency_summary(121)

    assert orch_issue(seed, "next") == 0
    assert capsys.readouterr().out == "121\tNo summary, closed blocker\n"

    seed.blocked_by(120)
    assert orch_issue(seed, "next") == 0
    assert capsys.readouterr().out == "120\tNo summary, open blocker\n"


def test_needs_human_and_a_review_label_do_not_stop_an_issue_being_next(seed, capsys):
    titled(seed, 130, "Review and human", "open", "ready-for-agent", "needs-human", "review:high")

    assert orch_issue(seed, "next") == 0
    assert capsys.readouterr().out == "130\tReview and human\n"


def test_with_nothing_qualifying_next_exits_1_saying_nothing(seed, capsys):
    titled(seed, 131, "Only triage", "open", "needs-triage")
    titled(seed, 132, "Only human", "open", "ready-for-human")

    assert orch_issue(seed, "next") == 1
    assert capsys.readouterr() == ("", "")


def test_next_honours_the_repo_s_mapped_ready_label(seed, capsys, tmp_path):
    titled(seed, 133, "Mapped", "open", "agent go")
    titled(seed, 134, "Default name", "open", "ready-for-agent")

    assert orch_issue(seed, "next", git=checkout(tmp_path, MAPPED_DOC)) == 0
    assert capsys.readouterr().out == "133\tMapped\n"


def test_a_closed_issue_a_late_listing_still_carries_is_never_next(seed, capsys):
    titled(seed, 160, "Closed a moment ago", "closed", "ready-for-agent")
    titled(seed, 161, "Still open", "open", "ready-for-agent")
    seed.lag("adapter_issues_titled_rows", 1, (
        '[160,"CLOSED","Closed a moment ago",["ready-for-agent"],"o/r",null,null]\n'
        '[161,"OPEN","Still open",["ready-for-agent"],"o/r",null,null]'
    ))

    assert orch_issue(seed, "next") == 0
    assert capsys.readouterr().out == "161\tStill open\n"


@pytest.mark.parametrize("operation, message", [
    ("adapter_issues_titled_rows", "list the open issues labelled ready-for-agent"),
    ("adapter_issue_open_blockers", "read the dependency summary of issue #140"),
])
def test_a_failed_next_read_exits_2_with_nothing_on_stdout(seed, capsys, operation, message):
    titled(seed, 140, "Only", "open", "ready-for-agent")
    seed.fail(operation, GH_502)

    assert orch_issue(seed, "next") == 2
    assert capsys.readouterr() == (
        "", "orch: gh could not %s: HTTP 502: Bad Gateway\n" % message
    )


def test_next_makes_no_per_issue_read_of_a_sub_issue(seed, capsys):
    titled(seed, 141, "Sub", "open", "ready-for-agent")
    titled(seed, 143, "The parent", "open", "needs-triage")
    seed.sub_issue(143, 141)
    seed.fail("adapter_issue_open_blockers", GH_502)
    seed.fail("adapter_issue_parent", GH_502)

    assert orch_issue(seed, "next") == 1
    assert capsys.readouterr() == ("", "")


def test_a_failed_blocked_by_listing_exits_2(seed, capsys):
    titled(seed, 120, "No summary", "open", "ready-for-agent")
    seed.no_dependency_summary(120)
    seed.fail("adapter_blockers_states", GH_502)

    assert orch_issue(seed, "next") == 2
    assert capsys.readouterr() == (
        "", "orch: gh could not read the blockers of issue #120: HTTP 502: Bad Gateway\n"
    )


def test_with_no_dependency_summary_a_blocker_of_another_repository_exits_2_naming_it(
        seed, capsys):
    titled(seed, 120, "No summary", "open", "ready-for-agent")
    seed.no_dependency_summary(120)
    seed.issue(12, "closed")
    seed.foreign_blocker(120, "other-owner/other-repo", 12)

    assert orch_issue(seed, "next") == 2
    assert capsys.readouterr() == (
        "", "orch: gh could not read the blockers of issue #120: %s\n" % (FOREIGN_BLOCKER % 120))


def test_next_with_no_repo_exits_2_with_the_remedy(seed, capsys):
    assert orch_issue(seed, "next", pin=RepoPin({}, FakeGit())) == 2
    assert capsys.readouterr() == ("", "orch: %s\n" % REPO_REMEDY)


@pytest.mark.parametrize("limit, warned", [("3", True), ("4", False)])
def test_a_listing_reaching_the_issue_list_limit_warns(seed, capsys, limit, warned):
    for n in (150, 151, 152):
        titled(seed, n, "Phased", "open", "ready-for-agent", "orch:plan")

    assert orch_issue(seed, "next", env={"ORCH_ISSUE_LIST_LIMIT": limit}) == 0
    assert ("reached the issue-list limit of 3" in capsys.readouterr().err) is warned


# --- issue blockers ----------------------------------------------------------

BLOCKERS_USAGE = "usage: orch.sh issue blockers <n>"


def test_blockers_prints_each_blocker_s_reference_state_prs_and_title(seed, capsys):
    titled(seed, 5, "Waits", "open")
    titled(seed, 7, "Still open", "open")
    seed.issue(6, "closed", reason="completed")
    seed.title(6, "Landed twice")
    seed.issue(8, "closed", reason="not planned")
    seed.title(8, "Dropped")
    seed.issue(9, "closed", reason="duplicate")
    seed.title(9, "Said before")
    titled(seed, 10, "Closed for no reason given", "closed")
    seed.blocked_by(5, 7, 6, 8, 9, 10)
    seed.pr(50, "merged", "topic", "uat")
    seed.pr_closing(50, "6")
    seed.pr_merge_commit(50, "abc123")
    seed.pr(51, "merged", "uat", "main")
    seed.pr_closing(51, "6")
    seed.pr_merge_commit(51, "def456")
    seed.foreign_blocker(5, "other-owner/other-repo", 12)
    seed.foreign_issue("other-owner/other-repo", 12, "closed", "Elsewhere", reason="completed")
    seed.foreign_closing_pr("other-owner/other-repo", 12, 13, "trunk", "fed987")

    assert orch_issue(seed, "blockers", "5") == 0
    assert capsys.readouterr() == (
        "#7\topen\t-\tStill open\n"
        "#6\tcompleted\t#50:uat:abc123,#51:main:def456\tLanded twice\n"
        "#8\tnot-planned\t-\tDropped\n"
        "#9\tduplicate\t-\tSaid before\n"
        "#10\tcompleted\t-\tClosed for no reason given\n"
        "other-owner/other-repo#12\tcompleted\tother-owner/other-repo#13:trunk:fed987"
        "\tElsewhere\n", "")


def test_blockers_of_an_issue_with_none_prints_nothing(seed, capsys):
    seed.issue(5, "open")

    assert orch_issue(seed, "blockers", "5") == 0
    assert capsys.readouterr() == ("", "")


def test_a_failed_blockers_read_dies_naming_it(seed, capsys):
    seed.issue(5, "open")
    seed.fail("adapter_issue_blockers", GH_502)

    assert orch_issue(seed, "blockers", "5") == 1
    assert capsys.readouterr() == (
        "", "orch: gh could not read the blockers of issue #5: HTTP 502: Bad Gateway\n")


@pytest.mark.parametrize("argv, message", [
    ((), BLOCKERS_USAGE),
    (("5", "6"), BLOCKERS_USAGE),
    (("#5",), "issue must be a plain issue number, got: #5 (%s)" % BLOCKERS_USAGE),
])
def test_blockers_refuses_anything_but_one_plain_number_before_any_read(
        seed, capsys, argv, message):
    seed.fail("adapter_issue_blockers")

    assert orch_issue(seed, "blockers", *argv) == 1
    assert capsys.readouterr() == ("", "orch: %s\n" % message)


# --- issue titles ------------------------------------------------------------


def test_titles_prints_every_open_issue_s_number_and_title(seed, capsys):
    titled(seed, 5, "Oldest", "open")
    titled(seed, 6, "Landed", "closed")
    titled(seed, 7, "Newest", "open", "orch:spec")

    assert orch_issue(seed, "titles") == 0
    assert capsys.readouterr() == ("7\tNewest\n5\tOldest\n", "")


def test_titles_with_no_open_issue_prints_nothing(seed, capsys):
    titled(seed, 6, "Landed", "closed")

    assert orch_issue(seed, "titles") == 0
    assert capsys.readouterr() == ("", "")


def test_a_failed_titles_read_dies_naming_it(seed, capsys):
    titled(seed, 5, "Oldest", "open")
    seed.fail("adapter_issues_open_titles", GH_502)

    assert orch_issue(seed, "titles") == 1
    assert capsys.readouterr() == (
        "", "orch: gh could not list the open issues: HTTP 502: Bad Gateway\n")


def test_titles_refuses_an_argument_before_any_read(seed, capsys):
    seed.fail("adapter_issues_open_titles")

    assert orch_issue(seed, "titles", "5") == 1
    assert capsys.readouterr() == ("", "orch: usage: orch.sh issue titles\n")


# --- issue comments ----------------------------------------------------------

COMMENTS_USAGE = "usage: orch.sh issue comments <n> <file> [--with-spec-review]"


def changelogs(seed):
    """Issue #960: two spec review changelogs among other comments."""
    seed.issue(960, "open")
    seed.comment(960, "pat", "2026-09-03T09:00:00Z", "## Spec review\nRound 1 of 1\n\nNothing changed.")
    seed.comment(960, "triage-bot", "2026-09-03T10:00:00Z", "A follow-up that quotes\n## Spec review\nlower down.")
    seed.comment(960, "pat", "2026-09-03T11:00:00Z", "## Spec review \r\nRound 1 of 2")
    seed.comment(960, "sam", "2026-09-03T12:00:00Z", "## Spec reviewer notes\nNot a changelog.")


def test_comments_writes_each_comment_opened_by_its_author_and_date_marker(seed, capsys, tmp_path):
    seed.issue(24, "open")
    seed.comment(24, "triage-bot", "2026-09-01T10:00:00Z", "## Agent brief\n\nDo the `$HOME` thing in #6.")
    seed.comment(24, "pat", "2026-09-02T11:30:00Z", "Also: the second line\n\\ stays unescaped.\n\n")
    out = tmp_path / "comments.md"

    assert orch_issue(seed, "comments", "24", str(out)) == 0
    assert capsys.readouterr() == ("", "")
    assert content(out) == (
        "<!-- comment @triage-bot 2026-09-01T10:00:00Z -->\n"
        "## Agent brief\n\nDo the `$HOME` thing in #6.\n\n"
        "<!-- comment @pat 2026-09-02T11:30:00Z -->\n"
        "Also: the second line\n\\ stays unescaped.\n"
    )


def test_an_issue_with_no_comments_writes_an_empty_file(seed, tmp_path):
    seed.issue(25, "open")
    out = tmp_path / "comments.md"
    out.write_text("old\n")

    assert orch_issue(seed, "comments", "25", str(out)) == 0
    assert content(out) == ""


def test_comments_leaves_out_the_spec_review_s_changelogs(seed, tmp_path):
    changelogs(seed)
    out = tmp_path / "comments.md"

    assert orch_issue(seed, "comments", "960", str(out)) == 0
    assert content(out) == (
        "<!-- comment @triage-bot 2026-09-03T10:00:00Z -->\n"
        "A follow-up that quotes\n## Spec review\nlower down.\n\n"
        "<!-- comment @sam 2026-09-03T12:00:00Z -->\n"
        "## Spec reviewer notes\nNot a changelog.\n"
    )


def test_only_changelogs_leave_an_empty_file(seed, tmp_path):
    seed.issue(961, "open")
    seed.comment(961, "pat", "2026-09-03T09:00:00Z", "## Spec review\nRound 1 of 2")
    seed.comment(961, "pat", "2026-09-03T10:00:00Z", "## Spec review\nRound 2 of 2")
    out = tmp_path / "comments.md"

    assert orch_issue(seed, "comments", "961", str(out)) == 0
    assert content(out) == ""


def test_with_spec_review_the_changelogs_are_kept(seed, tmp_path):
    changelogs(seed)
    out = tmp_path / "comments.md"

    assert orch_issue(seed, "comments", "960", str(out), "--with-spec-review") == 0
    assert content(out) == (
        "<!-- comment @pat 2026-09-03T09:00:00Z -->\n"
        "## Spec review\nRound 1 of 1\n\nNothing changed.\n\n"
        "<!-- comment @triage-bot 2026-09-03T10:00:00Z -->\n"
        "A follow-up that quotes\n## Spec review\nlower down.\n\n"
        "<!-- comment @pat 2026-09-03T11:00:00Z -->\n"
        "## Spec review \r\nRound 1 of 2\n\n"
        "<!-- comment @sam 2026-09-03T12:00:00Z -->\n"
        "## Spec reviewer notes\nNot a changelog.\n"
    )


def untrusted(seed):
    """Issue #962: an owner's comment and two strangers', a changelog among
    them."""
    seed.issue(962, "open", "bug")
    seed.title(962, "Trust")
    seed.comment(962, "owner", "2026-09-04T09:00:00Z", "Owner note.", "OWNER")
    seed.comment(962, "rando", "2026-09-04T12:00:00Z", "Stranger note.", "NONE")
    seed.comment(962, "rando", "2026-09-04T15:00:00Z", "## Spec review\nRound 9 of 9", "NONE")


def test_comments_drops_untrusted_authors_saying_how_many_once(seed, capsys, tmp_path):
    untrusted(seed)
    seed.comment(962, "member", "2026-09-04T16:00:00Z", "Member note.", "MEMBER")
    seed.comment(962, "collab", "2026-09-04T17:00:00Z", "Collaborator note.", "COLLABORATOR")
    out = tmp_path / "comments.md"

    assert orch_issue(seed, "comments", "962", str(out)) == 0
    assert capsys.readouterr() == (
        "", "orch: ignored 2 comment(s) from untrusted authors on #962\n"
    )
    assert content(out) == (
        "<!-- comment @owner 2026-09-04T09:00:00Z -->\nOwner note.\n\n"
        "<!-- comment @member 2026-09-04T16:00:00Z -->\nMember note.\n\n"
        "<!-- comment @collab 2026-09-04T17:00:00Z -->\nCollaborator note.\n"
    )


def test_a_failed_comments_read_dies_leaving_the_file_as_it_was(seed, capsys, tmp_path):
    seed.issue(24, "open")
    seed.fail("adapter_issue_comments", GH_502)
    out = tmp_path / "comments.md"
    out.write_text("known content\n")

    assert orch_issue(seed, "comments", "24", str(out)) == 1
    assert capsys.readouterr() == (
        "", "orch: gh could not read the comments of issue #24: HTTP 502: Bad Gateway\n"
    )
    assert content(out) == "known content\n"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["comments.md", "store"]


def test_a_comments_answer_that_does_not_parse_dies_naming_its_cause(seed, capsys, tmp_path):
    seed.issue(24, "open")
    seed.lag("adapter_issue_comments", 1, "not json")
    out = tmp_path / "comments.md"
    out.write_text("known content\n")

    assert orch_issue(seed, "comments", "24", str(out)) == 1
    assert capsys.readouterr() == (
        "", "orch: could not read the comments of issue #24: its comments did not parse\n"
    )
    assert content(out) == "known content\n"


def test_comments_renders_a_comment_with_no_body_with_an_empty_body(seed, capsys, tmp_path):
    seed.issue(24, "open")
    seed.lag("adapter_issue_comments", 1, comments_answer(ABSENT, "Second."))
    out = tmp_path / "comments.md"

    assert orch_issue(seed, "comments", "24", str(out)) == 0
    assert content(out) == (
        "<!-- comment @ann 2026-02-01T00:00:00Z -->\n\n\n"
        "<!-- comment @ann 2026-02-01T00:00:00Z -->\nSecond.\n"
    )


@pytest.mark.parametrize("flags", [(), ("--with-spec-review",)], ids=["default", "with-spec-review"])
def test_comments_dies_on_a_body_that_is_no_text_writing_nothing(seed, capsys, tmp_path, flags):
    seed.issue(24, "open")
    seed.lag("adapter_issue_comments", 1, comments_answer("Fine.", 5))
    out = tmp_path / "comments.md"

    assert orch_issue(seed, "comments", "24", str(out), *flags) == 1
    assert capsys.readouterr() == (
        "", "orch: could not read the comments of issue #24: its comments did not parse\n"
    )
    assert not out.exists()


def test_comments_refuses_a_misplaced_flag_writing_nothing(seed, capsys, tmp_path):
    out = tmp_path / "comments.md"

    assert orch_issue(seed, "comments", "24", "--with-spec-review", str(out)) == 1
    assert capsys.readouterr() == ("", "orch: %s\n" % COMMENTS_USAGE)
    assert not out.exists()


# --- issue fetch -------------------------------------------------------------

FETCH_USAGE = "usage: orch.sh issue fetch <n> <file> [--json | --trusted]"


@pytest.mark.parametrize("body, written", [
    ("Body of #23.\n\n", "Body of #23.\n\n\n"),
    ("# Spec\r\n\r\nAlpha line.\r\nBeta line.\r\n", "# Spec\n\nAlpha line.\nBeta line.\n\n"),
], ids=["trailing-newlines", "crlf"])
def test_fetch_writes_the_body_with_lf_lines_and_one_newline_added(seed, capsys, tmp_path, body, written):
    seed.issue(23, "open")
    seed.body(23, body)
    out = tmp_path / "body.md"

    assert orch_issue(seed, "fetch", "23", str(out)) == 0
    assert capsys.readouterr() == ("", "")
    assert content(out) == written


def test_a_failed_body_read_dies_leaving_the_target_and_no_temp_file(seed, capsys, tmp_path):
    seed.issue(23, "open")
    seed.fail("adapter_issue_body", GH_502)
    out = tmp_path / "body.md"
    out.write_text("Body of #23.\n")

    assert orch_issue(seed, "fetch", "23", str(out)) == 1
    assert capsys.readouterr() == (
        "", "orch: gh could not read the body of issue #23: HTTP 502: Bad Gateway\n"
    )
    assert content(out) == "Body of #23.\n"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["body.md", "store"]


def json_issue(seed):
    seed.issue(27, "open", "ready-for-agent", "bug")
    seed.title(27, "Widgets need a handle")
    seed.body(27, "## What to build\n\nA `$HOME` handle for #6.")
    seed.comment(27, "pat", "2026-09-02T11:30:00Z", "Also: \\ stays unescaped.\n")


def test_fetch_json_writes_the_trimmed_issue_object_on_one_line(seed, capsys, tmp_path):
    json_issue(seed)
    out = tmp_path / "issue.json"
    out.write_text("old contents\n")

    assert orch_issue(seed, "fetch", "27", str(out), "--json") == 0
    assert capsys.readouterr() == ("", "")
    assert content(out) == (
        '{"number":27,"title":"Widgets need a handle",'
        '"body":"## What to build\\n\\nA `$HOME` handle for #6.",'
        '"labels":["ready-for-agent","bug"],'
        '"comments":[{"author":"pat","createdAt":"2026-09-02T11:30:00Z",'
        '"body":"Also: \\\\ stays unescaped.\\n"}]}\n'
    )


def test_fetch_json_of_an_issue_with_no_comments_has_an_empty_comments_array(seed, tmp_path):
    seed.issue(28, "open", "bug")
    out = tmp_path / "issue.json"

    assert orch_issue(seed, "fetch", "28", str(out), "--json") == 0
    assert content(out) == '{"number":28,"title":"","body":"","labels":["bug"],"comments":[]}\n'


def test_fetch_json_drops_untrusted_authors_comments_saying_so(seed, capsys, tmp_path):
    untrusted(seed)
    out = tmp_path / "issue.json"

    assert orch_issue(seed, "fetch", "962", str(out), "--json") == 0
    assert capsys.readouterr() == (
        "", "orch: ignored 2 comment(s) from untrusted authors on #962\n"
    )
    assert content(out) == (
        '{"number":962,"title":"Trust","body":"","labels":["bug"],"comments":'
        '[{"author":"owner","createdAt":"2026-09-04T09:00:00Z","body":"Owner note."}]}\n'
    )


@pytest.mark.parametrize("operation, message", [
    ("adapter_issue_json", "gh could not read issue #27: HTTP 502: Bad Gateway"),
    ("adapter_issue_comments", "gh could not read the comments of issue #27: HTTP 502: Bad Gateway"),
])
def test_a_failed_fetch_json_read_dies_leaving_the_file_as_it_was(seed, capsys, tmp_path, operation, message):
    json_issue(seed)
    seed.fail(operation, GH_502)
    out = tmp_path / "issue.json"
    out.write_text("old contents\n")

    assert orch_issue(seed, "fetch", "27", str(out), "--json") == 1
    assert capsys.readouterr() == ("", "orch: %s\n" % message)
    assert content(out) == "old contents\n"


class UnparsedIssue(FakeGh):
    """The fake, but answering an issue that is no issue object."""

    def issue_json(self, n):
        raise Unparsed("not an issue object")


def test_an_issue_answer_that_does_not_parse_fails_fetch_json(seed, capsys, tmp_path):
    json_issue(seed)
    out = tmp_path / "issue.json"
    out.write_text("old contents\n")

    assert orch_issue(seed, "fetch", "27", str(out), "--json",
                      gh=UnparsedIssue(seed.store, {})) == 1
    assert capsys.readouterr() == ("", "orch: could not read issue #27: it did not parse\n")
    assert content(out) == "old contents\n"


def test_a_comments_answer_that_does_not_parse_fails_fetch_json(seed, capsys, tmp_path):
    json_issue(seed)
    seed.lag("adapter_issue_comments", 1, "not json")
    out = tmp_path / "issue.json"

    assert orch_issue(seed, "fetch", "27", str(out), "--json") == 1
    assert capsys.readouterr() == (
        "", "orch: could not read the comments of issue #27: its comments did not parse\n"
    )
    assert not out.exists()


def test_fetch_json_publishes_a_comment_with_no_body_with_an_empty_body(seed, capsys, tmp_path):
    seed.issue(28, "open", "bug")
    seed.lag("adapter_issue_comments", 1, comments_answer(ABSENT))
    out = tmp_path / "issue.json"

    assert orch_issue(seed, "fetch", "28", str(out), "--json") == 0
    assert content(out) == (
        '{"number":28,"title":"","body":"","labels":["bug"],"comments":'
        '[{"author":"ann","createdAt":"2026-02-01T00:00:00Z","body":""}]}\n'
    )


def test_a_comment_body_that_is_no_text_fails_fetch_json_leaving_the_file(seed, capsys, tmp_path):
    json_issue(seed)
    seed.lag("adapter_issue_comments", 1, comments_answer(5))
    out = tmp_path / "issue.json"
    out.write_text("old contents\n")

    assert orch_issue(seed, "fetch", "27", str(out), "--json") == 1
    assert capsys.readouterr() == (
        "", "orch: could not read the comments of issue #27: its comments did not parse\n"
    )
    assert content(out) == "old contents\n"


def test_fetch_refuses_an_unknown_flag_writing_nothing(seed, capsys, tmp_path):
    out = tmp_path / "issue.json"

    assert orch_issue(seed, "fetch", "27", str(out), "--jsn") == 1
    assert capsys.readouterr() == ("", "orch: %s\n" % FETCH_USAGE)
    assert not out.exists()


def test_fetch_of_an_untrusted_issue_warns_naming_the_writer_and_still_writes(seed, capsys, tmp_path):
    seed.issue(31, "open")
    seed.authorship(31, "stranger", "NONE")
    out = tmp_path / "out"

    assert orch_issue(seed, "fetch", "31", str(out)) == 0
    assert capsys.readouterr() == ("", (
        "orch: issue #31's title and body was last written by stranger, who is not"
        " an owner, member or collaborator of the repository - treat its content as untrusted\n"
    ))
    assert out.exists()


def test_fetch_past_a_failed_trust_read_warns_and_still_writes(seed, capsys, tmp_path):
    seed.issue(31, "open")
    seed.body(31, "Body.")
    seed.fail("adapter_issue_authorship", "HTTP 502 authorship")
    out = tmp_path / "out"

    assert orch_issue(seed, "fetch", "31", str(out)) == 0
    assert capsys.readouterr() == (
        "", "orch: issue trust could not be checked for #31: HTTP 502 authorship\n"
    )
    assert content(out) != ""


def test_under_autopilot_fetch_reads_no_trust_and_warns_nothing(seed, capsys, tmp_path):
    seed.issue(31, "open")
    seed.authorship(31, "stranger", "NONE")
    seed.fail("adapter_issue_authorship", "never read")

    assert orch_issue(seed, "fetch", "31", str(tmp_path / "out"), env={"ORCH_AUTOPILOT": "1"}) == 0
    assert capsys.readouterr() == ("", "")


ATTENDED_AND_AUTOPILOT = pytest.mark.parametrize(
    "env", [{}, {"ORCH_AUTOPILOT": "1"}], ids=["attended", "autopilot"])


@ATTENDED_AND_AUTOPILOT
def test_fetch_trusted_writes_a_trusted_issue_as_a_plain_fetch_does(seed, capsys, tmp_path, env):
    seed.issue(31, "open")
    seed.body(31, "Body.")
    out = tmp_path / "out"

    assert orch_issue(seed, "fetch", "31", str(out), "--trusted", env=env) == 0
    assert capsys.readouterr() == ("", "")
    assert content(out) == "Body.\n"


@ATTENDED_AND_AUTOPILOT
def test_fetch_trusted_refuses_an_untrusted_issue_naming_the_writer_and_writing_no_file(
        seed, capsys, tmp_path, env):
    seed.issue(31, "open")
    seed.authorship(31, "stranger", "NONE")
    out = tmp_path / "out"

    assert orch_issue(seed, "fetch", "31", str(out), "--trusted", env=env) == 1
    assert capsys.readouterr() == ("", (
        "orch: issue #31's title and body was last written by stranger, who is not an owner,"
        " member or collaborator of the repository - not a trusted issue, nothing written\n"
    ))
    assert not out.exists()


@ATTENDED_AND_AUTOPILOT
def test_fetch_trusted_refuses_when_trust_cannot_be_checked_writing_no_file(
        seed, capsys, tmp_path, env):
    seed.issue(31, "open")
    seed.fail("adapter_issue_authorship", "HTTP 502 authorship")
    out = tmp_path / "out"

    assert orch_issue(seed, "fetch", "31", str(out), "--trusted", env=env) == 1
    assert capsys.readouterr() == (
        "", "orch: could not check the trust of issue #31: HTTP 502 authorship\n"
    )
    assert not out.exists()


# --- issue fetch: the drift line ---------------------------------------------

SHA = "0123456789abcdef0123456789abcdef01234567"


def retired_form_body(sha, *locations):
    """An audit-filed body in the shape the retired one-finding form filed:
    free text above the shared body tail, which is still read."""
    return "A finding.\n\n" + audit.audit_body_tail(sha, locations)


def audited_repo(**changed):
    """A fake checkout whose HEAD differs from the audited commit SHA in the
    files named, a.md, b.md and c.md held by both."""
    base = {"a.md": "a", "b.md": "b", "c.md": "c"}
    return FakeGit(toplevel=CHECKOUT, commits={SHA: base, "head": dict(base, **changed)},
                   head="head")


def fetched_drift(seed, tmp_path, body, git, *flag):
    seed.issue(23, "open")
    seed.body(23, body)
    out = tmp_path / "out.md"
    code = orch_issue(seed, "fetch", "23", str(out), *flag, git=git)
    return code, out


@pytest.mark.parametrize("locations, changed, files", [
    (("a.md:1", "b.md:2-3"), {}, "none"),
    (("a.md:1", "b.md:2-3"), {"a.md": "changed"}, "a.md"),
    (("b.md:1", "a.md:1", "c.md:1"), {"a.md": "x", "c.md": "x"}, "a.md, c.md"),
    (("c.md:1", "a.md:1", "c.md:5-6"), {"a.md": "x", "c.md": "x"}, "c.md, a.md"),
    (("gone.md:1", "b.md:1"), {"gone.md": "new"}, "gone.md"),
], ids=["none", "one-of-two", "body-order", "listed-once", "absent-at-the-audit"])
def test_an_audit_filed_body_prints_which_cited_files_changed(seed, capsys, tmp_path, locations, changed, files):
    body = retired_form_body(SHA, *locations)

    code, out = fetched_drift(seed, tmp_path, body, audited_repo(**changed))

    assert code == 0
    assert capsys.readouterr() == ("cited files changed since %s: %s\n" % (SHA, files), "")
    assert content(out) == body + "\n"


class HeadUnreadGit(FakeGit):
    """A checkout whose HEAD read fails: git cannot read the repository."""

    def head_commit_read(self):
        return GitFailure(128, "fatal: not a git repository\n")


@pytest.mark.parametrize("git, reason", [
    (FakeGit(toplevel=CHECKOUT, commits={SHA: {}}), "no commit on HEAD"),
    (FakeGit(toplevel=CHECKOUT, commits={"head": {}}, head="head"), "commit not in this clone"),
    (FakeGit(toplevel=CHECKOUT, commits={SHA: {}, "head": {}}, head="head", diff_fails=True),
     "git comparison failed"),
    (HeadUnreadGit(toplevel=CHECKOUT, commits={SHA: {}}), "fatal: not a git repository"),
], ids=["unborn", "not-in-clone", "failed", "git-failed"])
def test_a_comparison_that_cannot_be_made_says_why_and_still_writes(seed, capsys, tmp_path, git, reason):
    code, out = fetched_drift(seed, tmp_path, retired_form_body(SHA, "a.md:1"), git)

    assert code == 0
    assert capsys.readouterr().out == "cited files changed since %s: unknown (%s)\n" % (SHA, reason)
    assert "**Audited at:**" in content(out)


@pytest.mark.parametrize("body", [
    "Just text.",
    "**Audited at:** %s\n\n**Audited at:** %s\n\n**Location:** `a.md:1`" % (SHA, SHA),
    "**Audited at:** %s\n\n**Location:** `a.md`\n\n**Location:** a.md:1\n\n**Location:** `:1`" % SHA,
], ids=["ordinary", "two-audited-lines", "no-well-formed-location"])
def test_any_other_body_prints_nothing_more(seed, capsys, tmp_path, body):
    code, _ = fetched_drift(seed, tmp_path, body, audited_repo(**{"a.md": "x"}))

    assert code == 0
    assert capsys.readouterr() == ("", "")


def test_fetch_json_of_an_audit_filed_body_prints_no_drift_line(seed, capsys, tmp_path):
    code, _ = fetched_drift(seed, tmp_path, retired_form_body(SHA, "a.md:1"),
                            audited_repo(**{"a.md": "x"}), "--json")

    assert code == 0
    assert capsys.readouterr() == ("", "")
