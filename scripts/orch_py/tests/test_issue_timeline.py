"""The Issue timeline's body match, timeline_has_body: a comment body counts
as the text when the two differ only by trailing ASCII whitespace, never when
they differ by leading whitespace."""
from __future__ import annotations

import pytest

from orch.issue_timeline import Entry, timeline_has_body
from orch.marked_comment import marked_comment_info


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
