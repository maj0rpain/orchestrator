"""The Trust module's comment filter, by the comment's author association,
pinned on orch/trust.py's filter_comments - which associations it keeps,
which it drops, a lower-case and an empty association among them, and its
one message - its fork-PR filter, trust_filter_prs, on the gh adapter's
PR records, and its pure issue trust rule, authorship_check, over an issue's
Authorship."""
from __future__ import annotations

import pytest

from orch import trust
from orch.gh import Authorship, ListedPr, MergedPrHead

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



def test_a_role_holding_author_s_issue_is_trusted_whoever_wrote_it_last():
    assert trust.authorship_check(Authorship(
        author="ann", association="MEMBER", editor="ann", renamer="ann")) is None


def test_a_stranger_s_body_another_user_edited_with_a_title_never_renamed_is_trusted():
    assert trust.authorship_check(Authorship(
        author="eve", association="NONE", editor="ann", renamer="")) is None


def test_a_stranger_s_body_and_title_both_last_written_by_another_user_are_trusted():
    assert trust.authorship_check(Authorship(
        author="eve", association="CONTRIBUTOR", editor="ann", renamer="ann")) is None


def test_a_stranger_s_issue_whose_title_another_user_renamed_is_untrusted_by_its_body():
    assert trust.authorship_check(Authorship(
        author="eve", association="CONTRIBUTOR", editor="", renamer="ann")) == trust.Untrusted(
        "eve", "body")


def test_a_stranger_s_issue_nobody_else_edited_or_renamed_is_untrusted_by_both():
    assert trust.authorship_check(Authorship(
        author="eve", association="NONE", editor="", renamer="")) == trust.Untrusted(
        "eve", "title and body")


def test_a_stranger_s_own_body_edit_with_no_rename_is_untrusted_by_title_and_body():
    assert trust.authorship_check(Authorship(
        author="eve", association="CONTRIBUTOR", editor="eve", renamer="")) == trust.Untrusted(
        "eve", "title and body")


def test_a_stranger_s_edited_body_under_a_title_the_stranger_renamed_is_untrusted_by_its_title():
    assert trust.authorship_check(Authorship(
        author="eve", association="NONE", editor="ann", renamer="eve")) == trust.Untrusted(
        "eve", "title")
