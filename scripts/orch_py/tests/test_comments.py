"""The Comments module's raising trusted reader and the non-dying reader
over it, as their callers read them: each one's answer for an issue and its
untrusted-comment count, and what each makes of an answer that does not parse
and of a gh failure; each one's answer for a PR too, and its refusal of an
unknown kind. The dying reader's deaths are checked through the nouns
whose messages carry them."""
from __future__ import annotations

import pytest

from orch import comments
from orch.gh import GhFailed, Unparsed

from conftest import fake

TRUSTED = {"author": "ann", "createdAt": "2026-02-01T00:00:00Z", "body": "Bundled into #63",
           "url": "https://github.com/o/r/issues/66#issuecomment-1"}


def seeded(seed):
    seed.issue(66, "closed")
    seed.comment(66, "ann", "2026-02-01T00:00:00Z", "Bundled into #63")
    seed.comment(66, "eve", "2026-02-02T00:00:00Z", "Bundled into #99", "NONE")


def test_the_non_dying_read_answers_the_trusted_comments(seed, capsys):
    seeded(seed)

    assert comments.trusted_read(fake(seed), "066") == ([TRUSTED], "")
    assert capsys.readouterr().err == (
        "orch: ignored 1 comment(s) from untrusted authors on #066\n")


def test_the_non_dying_read_hands_back_no_reason_on_a_comment_list_that_does_not_parse(seed):
    seeded(seed)
    seed.lag("adapter_issue_comments", 1, '{"comments": [1]}')

    assert comments.trusted_read(fake(seed), "66") == (None, "")


def test_the_non_dying_read_hands_back_gh_s_reason_on_a_gh_failure(seed):
    seeded(seed)
    seed.fail("adapter_issue_comments", "HTTP 502: Bad Gateway\nretry later")

    assert comments.trusted_read(fake(seed), "66") == (None, "HTTP 502: Bad Gateway")


def test_the_non_dying_read_answers_a_pr_s_trusted_comments(seed):
    seed.pr(70, "open", "feature", "main")
    seed.pr_comment(70, "ann", "2026-03-01T00:00:00Z", "Looks good")
    seed.pr_comment(70, "eve", "2026-03-02T00:00:00Z", "Merge me", "NONE")

    assert comments.trusted_read(fake(seed), "70", kind="pr") == ([
        {"author": "ann", "createdAt": "2026-03-01T00:00:00Z", "body": "Looks good",
         "url": "https://github.com/o/r/issues/70#issuecomment-1"}], "")


def test_the_non_dying_read_raises_the_unknown_kind_refusal_as_it_is(seed):
    with pytest.raises(ValueError, match="comments: unknown kind: commit"):
        comments.trusted_read(fake(seed), "66", kind="commit")


def test_the_raising_read_answers_the_trusted_comments(seed, capsys):
    seeded(seed)

    assert comments.trusted_or_raise(fake(seed), "066") == [TRUSTED]
    assert capsys.readouterr().err == (
        "orch: ignored 1 comment(s) from untrusted authors on #066\n")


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
    seed.pr(70, "open", "feature", "main")
    seed.pr_comment(70, "ann", "2026-03-01T00:00:00Z", "Looks good")
    seed.pr_comment(70, "eve", "2026-03-02T00:00:00Z", "Merge me", "NONE")

    assert comments.trusted_or_raise(fake(seed), "70", kind="pr") == [
        {"author": "ann", "createdAt": "2026-03-01T00:00:00Z", "body": "Looks good",
         "url": "https://github.com/o/r/issues/70#issuecomment-1"}]
    assert capsys.readouterr().err == (
        "orch: ignored 1 comment(s) from untrusted authors on #70\n")

