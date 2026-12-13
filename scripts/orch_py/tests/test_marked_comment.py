"""The Marked comment module's writer, marked_comment_write: the line each kind
opens with, and its invalid-argument refusals."""
from __future__ import annotations

import pytest

from conftest import died_of
from orch.marked_comment import marked_comment_write


def test_marked_comment_write_formats_valid_markers():
    assert marked_comment_write("handoff", "03-implement") == "<!-- orch:handoff 03-implement -->\n"
    assert (marked_comment_write("handoff", "03-implement", "retired")
            == "<!-- orch:handoff 03-implement retired -->\n")
    assert marked_comment_write("limited", "spec", "github") == "<!-- orch:limited spec github -->\n"
    assert marked_comment_write("spec-review") == "## Spec review\n"
    assert marked_comment_write("spec-ruling") == "Spec ruling:\n"


@pytest.mark.parametrize("args, message", [
    (("nope", "x"), "unknown kind: nope"),
    (("spec-review", "x"), "spec-review takes no argument"),
    (("question", "a b"), "question needs an argument without whitespace"),
    (("question", "x", "retired"), "only a handoff can be retired"),
    (("handoff", "x", "github"), "only a limited comment takes a cause"),
    (("handoff", "x", "bogus"), "unknown tag: bogus"),
], ids=["unknown-kind", "unexpected-arg", "whitespace-arg", "wrong-kind-tag", "wrong-kind-cause",
        "unknown-tag"])
def test_marked_comment_write_refuses_invalid_arguments(capsys, args, message):
    assert died_of(capsys, lambda: marked_comment_write(*args)) == (
        1, "", "orch: marked comment: %s\n" % message)
