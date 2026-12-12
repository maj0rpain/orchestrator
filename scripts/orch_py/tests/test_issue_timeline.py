"""The Issue timeline's body match, timeline_has_body: a comment body counts
as the text when the two differ only by trailing ASCII whitespace, never when
they differ by leading whitespace. Then its raising reader and the non-dying
reader over it, through the fake store: the raising reader's entries for an
issue, and what each makes of an answer that does not parse - a comment list
or a comment body that is not text - and of a gh failure. The dying helper's
two deaths, called directly; the dying reader's are checked through the
nouns whose messages carry them."""
from __future__ import annotations

import pytest

from orch.gh import GhFailed, Unparsed
from orch.issue_timeline import (Entry, timeline_die, timeline_has_body, timeline_read,
                                 timeline_read_or_raise)
from orch.marked_comment import MarkedInfo, marked_comment_info

from conftest import died_of, fake


def _entries(*bodies):
    comments = [{"body": body} for body in bodies]
    return [Entry(comment, marked_comment_info(comment)) for comment in comments]


@pytest.mark.parametrize("body, text, matches", [
    ("Stopped: no tests.", "Stopped: no tests.", True),
    ("Stopped: no tests. \t\n\v\f\r", "Stopped: no tests.", True),
    ("Stopped: no tests.", "Stopped: no tests.\r\n\n", True),
    ("Stopped: no tests.", " Stopped: no tests.", False),
    ("\tStopped: no tests.", "Stopped: no tests.", False),
])
def test_a_comment_body_is_the_text_with_trailing_ascii_whitespace_aside(body, text, matches):
    assert timeline_has_body(_entries("an earlier comment", body), text) is matches


# A comment list whose one comment's body is no text.
NOT_TEXT = ('{"comments": [{"author": {"login": "ann"}, "authorAssociation": "OWNER",'
            ' "createdAt": "2026-02-01T00:00:00Z", "body": 5, "url": null}]}')

# The answers that do not parse: a comment list, and a comment body that is
# not text.
UNPARSED_ANSWERS = pytest.mark.parametrize(
    "answer", ['{"comments": [1]}', NOT_TEXT],
    ids=["a comment list that does not parse", "a body that is not text"])

# The dying helper's exit code: 1 by default, else the one it is given.
EXIT_CODES = pytest.mark.parametrize(
    "given, code", [((), 1), ((2,), 2)], ids=["by default", "when given"])


def seeded(seed):
    seed.issue(66, "open")
    seed.comment(66, "ann", "2026-02-01T00:00:00Z", "<!-- orch:handoff 01-plan -->\nPlanned.")


def test_the_raising_read_answers_the_entries_of_the_trusted_comments(seed):
    seeded(seed)

    assert timeline_read_or_raise(fake(seed), "66") == [Entry(
        {"author": "ann", "createdAt": "2026-02-01T00:00:00Z",
         "body": "<!-- orch:handoff 01-plan -->\nPlanned.",
         "url": "https://github.com/o/r/issues/66#issuecomment-1"},
        MarkedInfo("handoff", "01-plan", False, ""))]


@UNPARSED_ANSWERS
def test_the_raising_read_raises_unparsed_on_an_answer_that_does_not_parse(seed, answer):
    seeded(seed)
    seed.lag("adapter_issue_comments", 1, answer)

    with pytest.raises(Unparsed):
        timeline_read_or_raise(fake(seed), "66")


def test_the_raising_read_raises_gh_s_failure_with_its_stderr(seed):
    seeded(seed)
    seed.fail("adapter_issue_comments", "HTTP 502: Bad Gateway")

    with pytest.raises(GhFailed) as failed:
        timeline_read_or_raise(fake(seed), "66")
    assert failed.value.stderr == "HTTP 502: Bad Gateway\n"


@UNPARSED_ANSWERS
def test_the_non_dying_read_hands_back_no_reason_on_an_answer_that_does_not_parse(seed, answer):
    seeded(seed)
    seed.lag("adapter_issue_comments", 1, answer)

    assert timeline_read(fake(seed), "66") == (None, "")


def test_the_non_dying_read_hands_back_gh_s_reason_on_a_gh_failure(seed):
    seeded(seed)
    seed.fail("adapter_issue_comments", "HTTP 502: Bad Gateway\nretry later")

    assert timeline_read(fake(seed), "66") == (None, "HTTP 502: Bad Gateway")


@EXIT_CODES
def test_the_dying_helper_dies_unparsed_on_an_empty_reason_with_the_exit_code(capsys, given, code):
    assert died_of(capsys, lambda: timeline_die("66", "", *given)) == (
        code, "", "orch: could not read issue #66's comments\n")


@EXIT_CODES
def test_the_dying_helper_dies_with_gh_s_reason_and_the_exit_code(capsys, given, code):
    assert died_of(capsys, lambda: timeline_die("66", "HTTP 502: Bad Gateway", *given)) == (
        code, "", "orch: gh could not read the comments of issue #66: HTTP 502: Bad Gateway\n")
