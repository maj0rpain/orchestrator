"""The Marked comment module's writer, marked_comment_write: the line each kind
opens with, and its invalid-argument refusals."""
from __future__ import annotations

import pytest

from conftest import died_of
from orch.marked_comment import marked_comment_info, marked_comment_write

SHA = "%040x" % 0xabc


def test_marked_comment_write_formats_valid_markers():
    assert marked_comment_write("handoff", "03-implement") == "<!-- orch:handoff 03-implement -->\n"
    assert (marked_comment_write("handoff", "03-implement", "retired")
            == "<!-- orch:handoff 03-implement retired -->\n")
    assert marked_comment_write("limited", "spec", "github") == "<!-- orch:limited spec github -->\n"
    assert marked_comment_write("failure", "ci", SHA) == "<!-- orch:failure ci %s -->\n" % SHA
    assert marked_comment_write("spec-review") == "## Spec review\n"
    assert marked_comment_write("spec-ruling") == "Spec ruling:\n"


@pytest.mark.parametrize("args, message", [
    (("nope", "x"), "unknown kind: nope"),
    (("spec-review", "x"), "spec-review takes no argument"),
    (("question", "a b"), "question needs an argument without whitespace"),
    (("question", "x", "retired"), "only a handoff can be retired"),
    (("handoff", "x", "github"), "only a limited comment takes a cause"),
    (("handoff", "x", "bogus"), "unknown tag: bogus"),
    (("failure", "merge", SHA), "only a ci failure takes a head SHA"),
    (("question", "ci", SHA), "only a ci failure takes a head SHA"),
    (("failure", "ci", SHA[1:]), "unknown tag: " + SHA[1:]),
], ids=["unknown-kind", "unexpected-arg", "whitespace-arg", "wrong-kind-tag", "wrong-kind-cause",
        "unknown-tag", "another-failure's-head", "another-kind's-head", "short-head"])
def test_marked_comment_write_refuses_invalid_arguments(capsys, args, message):
    assert died_of(capsys, lambda: marked_comment_write(*args)) == (
        1, "", "orch: marked comment: %s\n" % message)


@pytest.mark.parametrize("line, known", [
    ("<!-- orch:failure ci %s -->" % SHA, ("failure", "ci", SHA)),
    ("<!-- orch:failure ci -->", ("failure", "ci", "")),
    ("<!-- orch:failure merge %s -->" % SHA, (None, None, "")),
    ("<!-- orch:question ci %s -->" % SHA, (None, None, "")),
    ("<!-- orch:failure ci %s retired -->" % SHA, (None, None, "")),
], ids=["a ci stop", "one with no head", "another failure's", "another kind's", "a retired one"])
def test_only_a_ci_failure_s_marker_is_read_with_a_head(line, known):
    info = marked_comment_info({"body": line + "\nx"})
    assert (info.kind, info.arg, info.head) == known
