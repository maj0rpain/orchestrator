"""The ticket module's listing reads, body reads and commands: a breakdown's
sub-issue listing read from the gh fake's store, the `## Blocked by` and
`## Ticket` reads and rewrites of a body, code fences and CRLF ends included,
and `ticket exists`, `ticket block`, `ticket unblock`, `ticket retire` and
`ticket reset` against the store, each gh failure through the store's failure
injection under the bash operation name."""
from __future__ import annotations

import os

import pytest

from conftest import GH_502, blocker_line, died_of, fake, snapshot, sub_issue_line
from orch.gh import SubIssue
from orch.repo import REPO_REMEDY
from orch.ticket import (blocked_by_section_numbers, has_ticket_heading,
                         rewrite_blocked_by_section, strip_ticket_sections, ticket_block,
                         ticket_edge_preconditions, ticket_exists, ticket_reset, ticket_retire,
                         ticket_sub_issues, ticket_unblock)


# --- the sub-issue listing ----------------------------------------------------------


def test_a_breakdown_s_sub_issues_are_listed_in_link_order(seed):
    for n in (10, 11, 12, 13):
        seed.issue(n, "open")
    seed.issue(12, "closed")
    seed.sub_issue(10, 12)
    seed.sub_issue(10, 11)
    seed.blocked_by(11, 12, 13)

    assert ticket_sub_issues(fake(seed), "10") == [SubIssue(12, "CLOSED", 0, ""),
                                                   SubIssue(11, "OPEN", 1, "")]


def test_the_fake_s_listing_answers_each_close_reason_in_github_s_spelling(seed):
    seed.issue(10, "open")
    for n, reason in ((11, "completed"), (12, "not planned"), (13, "duplicate"), (14, "")):
        seed.issue(n, "closed", reason=reason)
        seed.sub_issue(10, n)

    assert [row.close_reason for row in ticket_sub_issues(fake(seed), "10")] == [
        "completed", "not_planned", "duplicate", ""]


@pytest.mark.parametrize("code", [1, 2])
def test_a_listing_github_cannot_answer_dies_in_the_gh_failure_grammar(seed, capsys, code):
    seed.issue(10, "open")
    seed.fail("adapter_sub_issues", GH_502)

    assert died_of(capsys, lambda: ticket_sub_issues(fake(seed), "10", code=code)) == (
        code, "", "orch: gh could not list sub-issues of #10: HTTP 502: Bad Gateway\n")


@pytest.mark.parametrize("parent", ["", "#10", "1x"])
def test_a_parent_that_is_no_plain_number_is_refused_before_github(seed, capsys, parent):
    seed.offline()

    assert died_of(capsys, lambda: ticket_sub_issues(fake(seed), parent, code=2)) == (
        1, "", "orch: parent must be a plain issue number, got: %s\n" % parent)


# --- the ## Blocked by section --------------------------------------------------------


@pytest.mark.parametrize("body, numbers", [
    ("## What to build\n\nx\n\n## Blocked by\n\n- #20\n- #7 (the API)\n", ["20", "7"]),
    ("## Blocked by\n\nNone (can start immediately)\n", []),
    ("## What to build\n\n- #20\n", []),
    # A `###` heading does not end the section; a `##` one does.
    ("## Blocked by\n\n- #1\n### Why\n- #2\n## Notes\n- #3\n", ["1", "2"]),
    # A heading inside a code fence is text; only the first section counts.
    ("```\n## Blocked by\n- #1\n```\n## Blocked by\n- #2\n## Blocked by\n- #3\n", ["2"]),
    ("## Blocked by\r\n\r\n- #20\r\n- #21\r\n", ["20", "21"]),
    # A blocker line inside a code fence within the section counts.
    ("## Blocked by\n\n- #1\n~~~\n- #3\n~~~\n- #4\n", ["1", "3", "4"]),
])
def test_the_blocked_by_section_lists_its_numbers_as_written(body, numbers):
    assert blocked_by_section_numbers(body) == numbers


# --- the ## Ticket heading ------------------------------------------------------------


@pytest.mark.parametrize("body, has", [
    ("# Spec\n\n## Ticket\n\nBuild it.\n", True),
    ("# Spec\r\n\r\n## Ticket\r\n", True),
    ("# Spec\n\n## Ticket", True),
    ("# Spec\n\n## Tickets\n\n## Ticket x\n", False),
    ("# Spec\n\n~~~\n## Ticket\n~~~\n", False),
    ("", False),
])
def test_the_ticket_heading_is_found_only_whole_and_outside_a_fence(body, has):
    assert has_ticket_heading(body) is has


@pytest.mark.parametrize("body, stripped", [
    # A section at the end goes, with the blank lines before it.
    ("# Spec\n\nBody.\n\n## Ticket\n\nBuild it.\n\n", "# Spec\n\nBody.\n"),
    # A section before the next heading goes; the heading keeps its blank lines.
    ("# Spec\n\n## Ticket\n\nBuild it.\n\n## Notes\nN.\n", "# Spec\n\n## Notes\nN.\n"),
    # A `###` heading is inside the section; a heading in a fence is text.
    ("A\n## Ticket\n### Sub\n```\n## Notes\n```\n# Next\nB\n", "A\n# Next\nB\n"),
    # Every section goes; CRLF lines are kept as they were.
    ("A\r\n## Ticket\r\nx\r\n## Mid\r\n\r\n## Ticket\r\ny\r\n", "A\r\n## Mid\r\n"),
    # No section: the body as awk prints it, trailing blank lines kept.
    ("A\n\nB\n\n\n", "A\n\nB\n\n\n"),
    ("A\nB", "A\nB\n"),
    # A section in mid-body goes; the blank lines at the body's end are kept.
    ("A\n## Ticket\nx\n## B\n\n", "A\n## B\n\n"),
    # Two adjacent sections both go.
    ("A\n\n## Ticket\nx\n\n## Ticket\ny\n\n## B\n", "A\n\n## B\n"),
])
def test_strip_ticket_sections_cuts_every_section_keeping_every_other_line(body, stripped):
    assert strip_ticket_sections(body) == stripped


# --- ticket exists ----------------------------------------------------------------------


def test_an_issue_with_sub_issues_has_a_sub_issue_breakdown_whatever_its_body(seed):
    for n in (14, 20):
        seed.issue(n, "open")
    seed.issue(21, "closed")
    seed.sub_issue(14, 21)
    seed.body(14, "The spec.\n\n## Ticket\n\nBuild it.\n")

    assert ticket_exists(fake(seed), "14") == "sub-issues"


@pytest.mark.parametrize("body, kind", [
    ("The spec.\n\n## Ticket\n\nBuild it.\n", "collapsed"),
    ("The spec, no breakdown yet.", None),
    ("The spec.\n\n### Ticket\n", None),
    ("The spec quotes the format:\n```md\n## Ticket\n```\n", None),
])
def test_an_issue_with_no_sub_issues_is_collapsed_only_under_a_ticket_heading(seed, body, kind):
    seed.issue(14, "open")
    seed.body(14, body)

    assert ticket_exists(fake(seed), "14") == kind


@pytest.mark.parametrize("operation, message", [
    ("adapter_sub_issues", "orch: gh could not list sub-issues of #14: HTTP 502: Bad Gateway\n"),
    ("adapter_issue_body", "orch: gh could not read issue #14's body: HTTP 502: Bad Gateway\n"),
])
def test_a_github_ticket_exists_cannot_read_dies_with_2_never_no_breakdown_s_1(
        seed, capsys, operation, message):
    seed.issue(14, "open")
    seed.fail(operation, GH_502)

    assert died_of(capsys, lambda: ticket_exists(fake(seed), "14")) == (2, "", message)


def test_ticket_exists_with_no_repo_to_pin_dies_with_2_naming_the_remedy(seed, capsys):
    class Unpinned:
        def resolve(self):
            return None

    seed.issue(14, "open")
    gh = fake(seed)
    gh.repo_pin = Unpinned()

    assert died_of(capsys, lambda: ticket_exists(gh, "14")) == (2, "", "orch: %s\n" % REPO_REMEDY)


def test_ticket_exists_refuses_a_parent_that_is_no_plain_number_with_2(seed, capsys):
    seed.offline()

    assert died_of(capsys, lambda: ticket_exists(fake(seed), "abc")) == (
        2, "", "orch: parent must be a plain issue number, got: abc\n")


# --- ticket block and ticket unblock --------------------------------------------------

UNBLOCKED = "Build the thing.\n\n## Blocked by\n\nNone (can start immediately)\n"


def breakdown(seed, *tickets, parent=96):
    """Open tickets of <parent>'s breakdown, each with UNBLOCKED's body."""
    seed.issue(parent, "open")
    for n in tickets:
        seed.issue(n, "open")
        seed.body(n, UNBLOCKED)
        seed.sub_issue(parent, n)


def test_block_adds_each_missing_edge_once_and_rewrites_the_blocked_by_section(seed):
    breakdown(seed, 801, 802, 803, 804)
    seed.blocked_by(804, 801)

    ticket_block(fake(seed), "804", "803,802,803")

    assert seed.blockers_of(804) == [801, 802, 803]
    assert seed.body_of(804) == (
        "Build the thing.\n\n## Blocked by\n\n- #801\n- #802\n- #803\n")


def test_block_on_an_edge_already_there_writes_no_edge(seed):
    breakdown(seed, 801, 802)
    seed.blocked_by(802, 801)
    seed.fail("adapter_blocker_add")

    ticket_block(fake(seed), "802", "801")

    assert seed.blockers_of(802) == [801]
    assert seed.body_of(802) == (
        "Build the thing.\n\n## Blocked by\n\n- #801\n")


def test_unblock_removes_each_edge_named_and_writes_none_once_the_last_goes(seed):
    breakdown(seed, 801, 802, 803)
    seed.blocked_by(803, 801, 802)

    ticket_unblock(fake(seed), "803", "802")
    assert seed.blockers_of(803) == [801]
    assert seed.body_of(803) == "Build the thing.\n\n## Blocked by\n\n- #801\n"

    seed.fail("adapter_blocker_remove")
    ticket_unblock(fake(seed), "803", "802")
    seed.unfail()
    ticket_unblock(fake(seed), "803", "801")
    assert seed.blockers_of(803) == []
    assert seed.body_of(803) == UNBLOCKED


def test_an_edge_on_a_closed_blocker_is_still_a_record(seed):
    breakdown(seed, 801, 802)
    seed.issue(801, "closed")

    ticket_block(fake(seed), "802", "801")

    assert seed.blockers_of(802) == [801]


def test_block_takes_a_ticket_number_given_with_a_leading_zero(seed):
    breakdown(seed, 801, 802)

    ticket_block(fake(seed), "0802", "801")

    assert seed.blockers_of(802) == [801]


@pytest.mark.parametrize("command, n, by, message", [
    (ticket_block, "abc", "801", "not a plain issue number: abc"),
    (ticket_unblock, "802", "", "--by must be plain issue numbers, got nothing"),
    (ticket_block, "802", "801,x1", "--by must be plain issue numbers, got: 801,x1"),
    (ticket_unblock, "803", "801",
     "ticket #803 is closed - its blocking edges can no longer change anything"),
    (ticket_block, "96", "801", "#96 is not a sub-issue, so it is no ticket of a breakdown"),
    (ticket_block, "802", "801,900",
     "#900 is not a sub-issue of #96, ticket #802's parent - edges never cross breakdowns"),
    (ticket_block, "802", "801,900,901",
     "#900 is not a sub-issue of #96, ticket #802's parent - edges never cross breakdowns"),
])
def test_an_edge_change_refused_before_any_write(seed, store, capsys, command, n, by, message):
    breakdown(seed, 801, 802, 803)
    seed.issue(803, "closed")
    seed.issue(97, "open")
    seed.issue(900, "open")
    seed.issue(901, "open")
    seed.sub_issue(97, 900)
    before = snapshot(store)

    assert died_of(capsys, lambda: command(fake(seed), n, by)) == (1, "", "orch: %s\n" % message)
    assert snapshot(store) == before


@pytest.mark.parametrize("command, want", [(ticket_block, [801, 802, 803]), (ticket_unblock, [])])
def test_block_and_unblock_check_any_number_of_siblings_in_two_reads(seed, command, want):
    breakdown(seed, 801, 802, 803, 804)
    if command is ticket_unblock:
        seed.blocked_by(804, 801, 802, 803)
    seed.fail("adapter_issue_state", GH_502)
    seed.fail_after("adapter_issue_parent", 1, GH_502)
    seed.fail_after("adapter_sub_issues", 1, GH_502)

    command(fake(seed), "804", "801,802,803")

    assert seed.blockers_of(804) == want


def precondition_reads_fail(seed):
    """Every read the edge preconditions could make fails outright."""
    for operation in ("adapter_issue_state", "adapter_issue_parent", "adapter_sub_issues"):
        seed.fail(operation, GH_502)


# 96's breakdown as the caller holds it: 801 and 802 open, 803 closed.
HANDED = [SubIssue(801, "OPEN", 0, ""), SubIssue(802, "OPEN", 0, ""),
          SubIssue(803, "CLOSED", 0, "completed")]


@pytest.mark.parametrize("command, want", [(ticket_block, [801]), (ticket_unblock, [])])
def test_an_edge_change_handed_the_listing_makes_no_precondition_read(seed, command, want):
    breakdown(seed, 801, 802)
    if command is ticket_unblock:
        seed.blocked_by(802, 801)
    precondition_reads_fail(seed)

    command(fake(seed), "802", "801", parent="96", listing=HANDED)

    assert seed.blockers_of(802) == want


@pytest.mark.parametrize("command, n, by, message", [
    (ticket_unblock, "803", "801",
     "ticket #803 is closed - its blocking edges can no longer change anything"),
    (ticket_block, "804", "801", "#804 is not a sub-issue, so it is no ticket of a breakdown"),
    (ticket_block, "802", "801,900",
     "#900 is not a sub-issue of #96, ticket #802's parent - edges never cross breakdowns"),
])
def test_an_edge_change_handed_the_listing_refuses_from_it_before_any_write(
        seed, store, capsys, command, n, by, message):
    breakdown(seed, 801, 802, 803, 804)
    seed.issue(900, "open")
    precondition_reads_fail(seed)
    before = snapshot(store)

    assert died_of(capsys, lambda: command(fake(seed), n, by, parent="96", listing=HANDED)) == (
        1, "", "orch: %s\n" % message)
    assert snapshot(store) == before


@pytest.mark.parametrize("command", [ticket_block, ticket_unblock])
@pytest.mark.parametrize("handed", [{"parent": "96"}, {"listing": HANDED}])
def test_an_edge_change_handed_half_the_listing_raises_before_any_read(seed, command, handed):
    seed.offline()

    with pytest.raises(ValueError):
        command(fake(seed), "802", "801", **handed)


@pytest.mark.parametrize("handed", [{"parent": "96"}, {"listing": HANDED}])
def test_edge_preconditions_handed_half_the_listing_raise_before_any_read(seed, handed):
    seed.offline()

    with pytest.raises(ValueError) as raised:
        ticket_edge_preconditions(fake(seed), "802", [801], **handed)

    assert str(raised.value) == "ticket_edge_preconditions takes parent and listing both or neither"


@pytest.mark.parametrize("n, prepare", [
    ("805", lambda seed: seed.issue(805, "closed")),
    ("802", lambda seed: seed.lag("adapter_sub_issues", 1, sub_issue_line(96, 801, "OPEN", "0"))),
])
def test_a_ticket_its_parent_s_listing_lacks_is_no_sub_issue(seed, capsys, n, prepare):
    breakdown(seed, 801, 802)
    prepare(seed)

    assert died_of(capsys, lambda: ticket_block(fake(seed), n, "801")) == (
        1, "", "orch: #%s is not a sub-issue, so it is no ticket of a breakdown\n" % n)
    assert seed.blockers_of(int(n)) == []


@pytest.mark.parametrize("operation, after, message", [
    ("adapter_sub_issues", 0, "gh could not list sub-issues of #96: HTTP 502: Bad Gateway"),
    ("adapter_blocker_add", 0,
     "gh could not add a blocking edge from ticket #802 on #801: HTTP 502: Bad Gateway"),
    ("adapter_issue_body_edit", 0,
     "gh could not rewrite ticket #802's ## Blocked by section: HTTP 502: Bad Gateway"),
])
def test_a_block_github_fails_dies_naming_the_step(seed, capsys, operation, after, message):
    breakdown(seed, 801, 802)
    seed.fail_after(operation, after, GH_502)

    assert died_of(capsys, lambda: ticket_block(fake(seed), "802", "801")) == (
        1, "", "orch: %s\n" % message)


def test_an_unblock_whose_edge_removal_fails_dies_naming_it(seed, capsys):
    breakdown(seed, 801, 802)
    seed.blocked_by(802, 801)
    seed.fail("adapter_blocker_remove", GH_502)

    assert died_of(capsys, lambda: ticket_unblock(fake(seed), "802", "801")) == (
        1, "", "orch: gh could not remove a blocking edge from ticket #802 on #801:"
               " HTTP 502: Bad Gateway\n")


def test_a_read_back_wrong_once_is_retried_and_wrong_twice_dies(seed, capsys):
    breakdown(seed, 801, 802, 803)
    seed.lag_after("adapter_blockers", 1, 1, blocker_line(999999, "OPEN"))
    ticket_block(fake(seed), "802", "801")
    assert seed.blockers_of(802) == [801]

    seed.lag_after("adapter_blockers", 1, 2, blocker_line(999999, "OPEN"))
    assert died_of(capsys, lambda: ticket_block(fake(seed), "803", "801")) == (
        1, "", "orch: ticket #803's blocking edges did not verify - checked twice, both"
               " failed\n")
    assert seed.body_of(803) == UNBLOCKED


@pytest.mark.parametrize("body, rewritten", [
    ("Intro\n\n## Blocked by\n\n- #999\nold\n\n### Detail\nx\n\n## After\nTail.\n",
     "Intro\n\n## Blocked by\n\n- #1\n- #2\n\n## After\nTail.\n"),
    ("Intro\n\nMore.\n", "Intro\n\nMore.\n\n## Blocked by\n\n- #1\n- #2\n"),
    ("Intro\n\n## Blocked by\n\nNone\n# Top\nTail.\n",
     "Intro\n\n## Blocked by\n\n- #1\n- #2\n\n# Top\nTail.\n"),
    ("Intro\r\n\r\n## Blocked by\r\n\r\nNone\r\n\r\n## After\r\nTail.\r\n",
     "Intro\r\n\r\n## Blocked by\r\n\r\n- #1\r\n- #2\r\n\r\n## After\r\nTail.\r\n"),
    ("Intro\n\n```md\n## Blocked by\n\n- #1\n```\n",
     "Intro\n\n```md\n## Blocked by\n\n- #1\n```\n\n## Blocked by\n\n- #1\n- #2\n"),
    ("## Blocked by\n\n```\n## Not a heading\n```\n\n## After\nTail.\n",
     "## Blocked by\n\n- #1\n- #2\n\n## After\nTail.\n"),
    ("", "## Blocked by\n\n- #1\n- #2\n"),
    # A last line already blank, CRLF ends: no second blank line is added.
    ("Intro\r\n\r\n", "Intro\r\n\r\n## Blocked by\r\n\r\n- #1\r\n- #2\r\n"),
    # Only the first of two sections is replaced.
    ("## Blocked by\n\n- #8\n\n## Blocked by\n\n- #9\n",
     "## Blocked by\n\n- #1\n- #2\n\n## Blocked by\n\n- #9\n"),
])
def test_the_blocked_by_rewrite_replaces_the_first_unfenced_section_or_appends_one(
        body, rewritten):
    assert rewrite_blocked_by_section(body, [1, 2]) == rewritten


# Each body whose last fence never closes, and the text before the section the
# rewrite appends: the body, the closing fence line and one blank line.
@pytest.mark.parametrize("body, before_section, eol", [
    pytest.param("Intro\n\n```\ncode\n", "Intro\n\n```\ncode\n```\n\n", "\n", id="backticks"),
    pytest.param("Intro\n\n~~~~~ md\ncode\n~~~\n", "Intro\n\n~~~~~ md\ncode\n~~~\n~~~~~\n\n",
                 "\n", id="long-tilde-run"),
    pytest.param("Intro\r\n\r\n```\r\ncode\r\n", "Intro\r\n\r\n```\r\ncode\r\n```\r\n\r\n",
                 "\r\n", id="crlf"),
    pytest.param("- item\n\n  ```sh\n  code\n", "- item\n\n  ```sh\n  code\n  ```\n\n", "\n",
                 id="indented-in-a-list-item"),
    pytest.param("Intro\n\n```\n", "Intro\n\n```\n```\n\n", "\n", id="opener-is-the-last-line"),
    pytest.param("Intro\n\n```\ncode\n\n## Blocked by\n\n- #9\n",
                 "Intro\n\n```\ncode\n\n## Blocked by\n\n- #9\n```\n\n", "\n",
                 id="section-inside-the-fence"),
    pytest.param("Intro\n\n```\ncode\n\n", "Intro\n\n```\ncode\n\n```\n\n", "\n",
                 id="blank-last-line"),
])
def test_the_blocked_by_rewrite_closes_an_unclosed_fence_before_the_section_it_appends(
        body, before_section, eol):
    rewritten = rewrite_blocked_by_section(body, [21, 22])

    assert rewritten == before_section + eol.join(
        ["## Blocked by", "", "- #21", "- #22", ""])
    assert rewrite_blocked_by_section(rewritten, [21, 22]) == rewritten
    assert blocked_by_section_numbers(rewritten) == ["21", "22"]


def test_the_blocked_by_rewrite_of_no_blockers_reads_none():
    assert rewrite_blocked_by_section("A\n## Blocked by\n- #1\n", []) == (
        "A\n## Blocked by\n\nNone (can start immediately)\n")


def test_a_rewrite_leaving_the_body_byte_identical_writes_no_body(seed):
    breakdown(seed, 801, 802)
    seed.blocked_by(802, 801)
    seed.body(802, "## Blocked by\n\n- #801")
    seed.fail("adapter_issue_body_edit")

    ticket_block(fake(seed), "802", "801")


# --- ticket retire ----------------------------------------------------------------------

RETIRED = ("This ticket was retired: its spec, #14, changed and will be broken down into"
           " tickets again.")
RETIRED_BY_REDO = ("This ticket was retired by an orchestrator redo: its spec, #14, is being"
                   " redone and will be broken down into tickets again.")


@pytest.fixture
def retiring(seed, tmp_path):
    """#14's breakdown: open #20, closed #21, closed #22 already commented on
    in the redo wording, a ## Ticket section in #14's body, saved reports
    and a breakdown save point under the checkout at tmp_path/repo."""
    seed.issue(14, "open")
    seed.body(14, "# Spec\n\nBody.\n\n## Ticket\n\nBuild it.\n")
    seed.issue(20, "open")
    seed.issue(21, "closed")
    seed.issue(22, "closed")
    seed.comment(22, "fake-gh", "2026-01-01T00:00:00Z", RETIRED_BY_REDO)
    for n in (20, 21, 22):
        seed.sub_issue(14, n)
    root = tmp_path / "repo"
    (root / ".orchestrator" / "reports").mkdir(parents=True)
    for n in (14, 20, 99):
        (root / ".orchestrator" / "reports" / ("%d.md" % n)).write_text("report\n")
    (root / ".orchestrator" / "breakdown" / "14").mkdir(parents=True)
    (root / ".orchestrator" / "breakdown" / "14" / "order").write_text("1\n")
    return root


def test_retire_closes_comments_unlinks_and_cuts_the_breakdown(seed, retiring):
    ticket_retire(fake(seed), "14", str(retiring))

    assert (seed.state_of(20), seed.reason_of(20)) == ("CLOSED", "not planned")
    assert seed.comments_of(20) == [RETIRED]
    assert seed.comments_of(21) == [RETIRED + "\n"]
    assert seed.comments_of(22) == [RETIRED_BY_REDO]
    assert seed.sub_issues_of(14) == []
    assert seed.body_of(14) == "# Spec\n\nBody.\n"
    assert sorted(os.listdir(str(retiring / ".orchestrator" / "reports"))) == ["99.md"]
    assert not (retiring / ".orchestrator" / "breakdown" / "14").exists()


def test_a_retire_run_again_writes_nothing(seed, store, retiring):
    ticket_retire(fake(seed), "14", str(retiring))
    before = snapshot(store)

    ticket_retire(fake(seed), "14", str(retiring))

    assert snapshot(store) == before


def test_a_retired_ticket_already_carrying_the_retire_wording_is_not_commented_again(
        seed, retiring):
    seed.comment(21, "fake-gh", "2026-01-01T00:00:00Z", RETIRED + "\n")

    ticket_retire(fake(seed), "14", str(retiring))

    assert seed.comments_of(21) == [RETIRED + "\n"]


@pytest.mark.parametrize("operation, after, message", [
    ("adapter_sub_issues", 0, "gh could not list sub-issues of #14: HTTP 502: Bad Gateway"),
    ("adapter_issue_close", 0, "gh could not close ticket #20: HTTP 502: Bad Gateway"),
    ("adapter_issue_body_edit", 0,
     "gh could not remove the ## Ticket section from #14: HTTP 502: Bad Gateway"),
])
def test_a_retire_github_fails_dies_naming_the_step(seed, capsys, retiring, operation, after,
                                                    message):
    seed.fail_after(operation, after, GH_502)

    assert died_of(capsys, lambda: ticket_retire(fake(seed), "14", str(retiring))) == (
        1, "", "orch: %s\n" % message)


def test_a_retire_handed_the_listing_lists_nothing_and_retires_every_ticket_in_it(
        seed, retiring):
    seed.fail("adapter_sub_issues", GH_502)
    handed = [SubIssue(20, "OPEN", 0, ""), SubIssue(21, "CLOSED", 0, "completed"),
              SubIssue(22, "CLOSED", 0, "not planned")]

    ticket_retire(fake(seed), "14", str(retiring), listing=handed)

    assert (seed.state_of(20), seed.reason_of(20)) == ("CLOSED", "not planned")
    assert seed.comments_of(21) == [RETIRED + "\n"]
    assert seed.sub_issues_of(14) == []
    assert seed.body_of(14) == "# Spec\n\nBody.\n"


# --- ticket reset -----------------------------------------------------------------------


@pytest.fixture
def resetting(seed, tmp_path):
    """#14's breakdown after a review: open #20, #21 and #22 closed as
    completed, each with a saved report, as #14 and #99 have, under the
    checkout at tmp_path/repo."""
    seed.issue(14, "open")
    seed.issue(20, "open")
    seed.issue(21, "closed", reason="completed")
    seed.issue(22, "closed", reason="completed")
    for n in (20, 21, 22):
        seed.sub_issue(14, n)
    root = tmp_path / "repo"
    (root / ".orchestrator" / "reports").mkdir(parents=True)
    for n in (14, 20, 21, 22, 99):
        (root / ".orchestrator" / "reports" / ("%d.md" % n)).write_text("report\n")
    return root


def reports(root):
    return sorted(os.listdir(str(root / ".orchestrator" / "reports")))


def states(seed, *numbers):
    return [seed.state_of(n) for n in numbers]


def test_reset_reopens_each_completed_ticket_and_drops_its_report_and_the_parent_s(
        seed, resetting):
    ticket_reset(fake(seed), "14", str(resetting))

    assert states(seed, 20, 21, 22) == ["OPEN", "OPEN", "OPEN"]
    assert reports(resetting) == ["20.md", "99.md"]


def test_reset_leaves_a_ticket_closed_any_way_but_completed_closed_with_its_report(
        seed, resetting):
    for n, reason in ((23, "not planned"), (24, "duplicate"), (25, "")):
        seed.issue(n, "closed", reason=reason)
        seed.sub_issue(14, n)
        (resetting / ".orchestrator" / "reports" / ("%d.md" % n)).write_text("report\n")

    ticket_reset(fake(seed), "14", str(resetting))

    assert states(seed, 21, 22, 23, 24, 25) == ["OPEN", "OPEN", "CLOSED", "CLOSED", "CLOSED"]
    assert reports(resetting) == ["20.md", "23.md", "24.md", "25.md", "99.md"]


@pytest.mark.parametrize("unreadable, message", [
    (lambda seed: seed.fail("adapter_sub_issues", GH_502),
     "gh could not list sub-issues of #14: HTTP 502: Bad Gateway"),
    (lambda seed: seed.lag("adapter_sub_issues", 1, "21\tCLOSED\t0"),
     "gh could not list sub-issues of #14: gh answered a sub-issue that does not parse:"
     " 21\tCLOSED\t0"),
], ids=["failed", "refused"])
def test_a_reset_whose_sub_issue_read_fails_dies_before_any_change(seed, capsys, resetting,
                                                                    unreadable, message):
    unreadable(seed)

    assert died_of(capsys, lambda: ticket_reset(fake(seed), "14", str(resetting))) == (
        1, "", "orch: %s\n" % message)
    assert states(seed, 21, 22) == ["CLOSED", "CLOSED"]
    assert reports(resetting) == ["14.md", "20.md", "21.md", "22.md", "99.md"]


def test_a_reopen_failing_partway_dies_with_the_earlier_tickets_reopened(seed, capsys,
                                                                         resetting):
    seed.fail_after("adapter_issue_reopen", 1, GH_502)

    assert died_of(capsys, lambda: ticket_reset(fake(seed), "14", str(resetting))) == (
        1, "", "orch: gh could not reopen ticket #22: HTTP 502: Bad Gateway\n")
    assert states(seed, 21, 22) == ["OPEN", "CLOSED"]
    assert reports(resetting) == ["14.md", "20.md", "99.md"]
