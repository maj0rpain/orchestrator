"""The Trust module's comment filter, by the comment's author association,
pinned on orch/trust.py's filter_comments - which associations it keeps,
which it drops, a lower-case and an empty association among them, and its
one message - and its fork-PR filter, trust_filter_prs, on the gh adapter's
PR records and on the lines of the listings not yet moved to records."""
from __future__ import annotations

import pytest

from orch import trust
from orch.gh import ListedPr, MergedPrHead, Unparsed

TRUSTED = ("OWNER", "MEMBER", "COLLABORATOR")
UNTRUSTED = ("CONTRIBUTOR", "FIRST_TIME_CONTRIBUTOR", "FIRST_TIMER", "MANNEQUIN", "NONE",
             "owner", "")


def written_by(association):
    """A comment whose author association is <association>."""
    return {"author": "someone", "createdAt": "2026-09-01T10:00:00Z",
            "body": "written by %s" % (association or "empty"),
            "authorAssociation": association}


@pytest.mark.parametrize("association", TRUSTED)
def test_a_trusted_association_s_comment_is_kept(association):
    assert trust.filter_comments("9", [written_by(association)]) == [written_by(association)]


@pytest.mark.parametrize("association", UNTRUSTED, ids=[a or "empty" for a in UNTRUSTED])
def test_any_other_association_s_comment_is_dropped(association, capsys):
    assert trust.filter_comments("9", [written_by(association)]) == []


def test_the_dropped_ones_are_reported_once_naming_the_issue_as_given(capsys):
    every = [written_by(a) for a in TRUSTED + UNTRUSTED]

    trust.filter_comments("09", every)

    assert capsys.readouterr() == (
        "", "orch: ignored 7 comment(s) from untrusted authors on #09\n")


def test_the_fork_pr_records_are_dropped_and_reported_once_naming_the_subject(capsys):
    prs = [MergedPrHead(12, "abc123", True), MergedPrHead(9, "def456", False),
           MergedPrHead(4, "", True), MergedPrHead(0, "fed654", False)]

    kept = trust.trust_filter_prs("topic", prs)

    assert (kept, capsys.readouterr()) == (
        [MergedPrHead(9, "def456", False), MergedPrHead(0, "fed654", False)],
        ("", "orch: ignored 2 PR(s) from forks for topic\n"))


def test_records_with_no_fork_pr_are_kept_in_order_saying_nothing(capsys):
    prs = [ListedPr(12, False), ListedPr(4, False)]

    assert (trust.trust_filter_prs("#7", prs), capsys.readouterr()) == (prs, ("", ""))


def test_the_lines_of_a_listing_not_yet_moved_still_lose_their_flag_and_fork_prs(capsys):
    lines = ["12\ttopic\tMERGEABLE\ttrue", "", "9\tother\tUNKNOWN\tfalse"]

    assert (trust.trust_filter_prs("the open PRs", lines), capsys.readouterr()) == (
        ["9\tother\tUNKNOWN"], ("", "orch: ignored 1 PR(s) from forks for the open PRs\n"))


def test_a_line_whose_flag_is_neither_true_nor_false_is_unparsed():
    with pytest.raises(Unparsed):
        trust.trust_filter_prs("the open PRs", ["12\ttopic\tMERGEABLE\tmaybe"])
