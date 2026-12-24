"""The Comments module's raising trusted reader and the non-dying reader
over it, as their callers read them: the raising one's answer for an issue and
for a PR, each with its untrusted-comment count, its refusal of an unknown
kind, and what it makes of an answer that does not parse and of a gh failure;
the non-dying one is checked on failed reads alone. Then the body rule,
for an issue and a PR: an absent or null body reads back as "", and a body that
is no text - trusted or not - fails the read, the dying reader's death on it
checked here. The dying reader's other deaths are checked through the nouns
whose messages carry them."""
from __future__ import annotations

import pytest

from orch import comments
from orch.gh import GhFailed, Unparsed

from conftest import ABSENT, comments_answer, died_of, fake

TRUSTED = {"author": "ann", "createdAt": "2026-02-01T00:00:00Z", "body": "Bundled into #63",
           "url": "https://github.com/o/r/issues/66#issuecomment-1"}


def seeded(seed):
    seed.issue(66, "closed")
    seed.comment(66, "ann", "2026-02-01T00:00:00Z", "Bundled into #63")
    seed.comment(66, "eve", "2026-02-02T00:00:00Z", "Bundled into #99", "NONE")


TRUSTED_PR = {"author": "ann", "createdAt": "2026-03-01T00:00:00Z", "body": "Looks good",
              "url": "https://github.com/o/r/issues/70#issuecomment-1"}


def seeded_pr(seed):
    seed.pr(70, "open", "feature", "main")
    seed.pr_comment(70, "ann", "2026-03-01T00:00:00Z", "Looks good")
    seed.pr_comment(70, "eve", "2026-03-02T00:00:00Z", "Merge me", "NONE")


def test_the_non_dying_read_hands_back_no_reason_on_a_comment_list_that_does_not_parse(seed):
    seeded(seed)
    seed.lag("adapter_issue_comments", 1, '{"comments": [1]}')

    assert comments.trusted_read(fake(seed), "66") == (None, "")


def test_the_non_dying_read_hands_back_gh_s_reason_on_a_gh_failure(seed):
    seeded(seed)
    seed.fail("adapter_issue_comments", "HTTP 502: Bad Gateway\nretry later")

    assert comments.trusted_read(fake(seed), "66") == (None, "HTTP 502: Bad Gateway")


def test_the_raising_read_answers_the_trusted_comments(seed, capsys):
    seeded(seed)

    assert comments.trusted_or_raise(fake(seed), "66") == [TRUSTED]
    assert capsys.readouterr().err == (
        "orch: ignored 1 comment(s) from untrusted authors on #66\n")


def test_the_raising_read_raises_unparsed_on_a_comment_list_that_does_not_parse(seed):
    seeded(seed)
    seed.lag("adapter_issue_comments", 1, '{"comments": [1]}')

    with pytest.raises(Unparsed):
        comments.trusted_or_raise(fake(seed), "66")


def test_the_raising_read_raises_gh_s_failure_with_its_stderr(seed):
    seeded(seed)
    seed.fail("adapter_issue_comments", "HTTP 502: Bad Gateway")

    with pytest.raises(GhFailed) as failed:
        comments.trusted_or_raise(fake(seed), "66")
    assert failed.value.stderr == "HTTP 502: Bad Gateway\n"


def test_the_raising_read_refuses_an_unknown_kind(seed):
    with pytest.raises(ValueError, match="comments: unknown kind: commit"):
        comments.trusted_or_raise(fake(seed), "66", kind="commit")


def test_the_raising_read_answers_a_pr_s_trusted_comments(seed, capsys):
    seeded_pr(seed)

    assert comments.trusted_or_raise(fake(seed), "70", kind="pr") == [TRUSTED_PR]
    assert capsys.readouterr().err == (
        "orch: ignored 1 comment(s) from untrusted authors on #70\n")


# The bodies that are no text: a number and false.
NOT_TEXT_BODIES = pytest.mark.parametrize("body", [5, False], ids=["a number", "false"])


def test_an_absent_or_null_body_reads_back_as_empty_text(seed):
    seeded(seed)
    seed.lag("adapter_issue_comments", 1, comments_answer(ABSENT, None))

    assert [c["body"] for c in comments.trusted_or_raise(fake(seed), "66")] == ["", ""]


def test_an_absent_or_null_body_of_a_pr_comment_reads_back_as_empty_text(seed):
    seed.lag("adapter_pr_comments", 1, comments_answer(ABSENT, None))

    assert [c["body"] for c in comments.trusted_or_raise(fake(seed), "70", kind="pr")] == ["", ""]


@NOT_TEXT_BODIES
def test_the_non_dying_read_hands_back_no_reason_on_a_body_that_is_no_text(seed, body):
    seeded(seed)
    seed.lag("adapter_issue_comments", 1, comments_answer("Fine.", body))

    assert comments.trusted_read(fake(seed), "66") == (None, "")


@NOT_TEXT_BODIES
def test_the_dying_read_dies_unparsed_on_a_body_that_is_no_text(seed, capsys, body):
    seeded(seed)
    seed.lag("adapter_issue_comments", 1, comments_answer("Fine.", body))

    assert died_of(capsys, lambda: comments.trusted(
        fake(seed), "read the comments of issue #66", "66")) == (
        1, "", "orch: could not read the comments of issue #66: its comments did not parse\n")


def test_an_untrusted_comment_s_body_that_is_no_text_fails_the_read(seed):
    seeded(seed)
    seed.lag("adapter_issue_comments", 1, comments_answer(5, association="NONE"))

    assert comments.trusted_read(fake(seed), "66") == (None, "")


def test_a_pr_comment_s_body_that_is_no_text_fails_the_read(seed):
    seed.lag("adapter_pr_comments", 1, comments_answer("Fine.", 5))

    assert comments.trusted_read(fake(seed), "70", kind="pr") == (None, "")
