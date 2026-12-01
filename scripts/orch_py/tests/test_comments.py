"""The Comments module's non-dying trusted reader, as its callers read it:
its answer and its untrusted-comment count, and an answer that does not
parse. Its failures, and the dying reader's, are checked through the
finding-triage noun, whose messages carry them."""
from __future__ import annotations

from orch import comments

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
