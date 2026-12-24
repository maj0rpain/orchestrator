"""The slug noun run in-process: `slug <text>` prints the text's normalized
slug - ASCII letters lowercased, every run of anything but a-z and 0-9 one
hyphen, hyphens trimmed - and dies with the bash noun's usage line given no
text, and with its message when nothing survives, each checked by stdout, exit
code and `orch:` message as the bash slug noun answered them."""
from __future__ import annotations

import pytest

from conftest import died_of
from orch import slug
from orch.cli import run_context
from orch.git_fake import FakeGit


def run_slug(argv):
    """slug's entry run on <argv>, in a context at a fake checkout."""
    return slug.run(argv, run_context(FakeGit(toplevel="/the/checkout"), {}))


@pytest.mark.parametrize("text, expected", [
    ("My Feature!!", "my-feature"),
    ("--Fix_the BUG 42--", "fix-the-bug-42"),
    ("Café Ünïcode", "caf-n-code"),
], ids=["punctuation", "underscores-and-digits", "non-ascii"])
def test_slug_prints_the_normalized_slug(capsys, text, expected):
    assert run_slug([text]) == 0
    assert capsys.readouterr() == (expected + "\n", "")


def test_slug_refuses_a_text_with_nothing_left_after_normalisation(capsys):
    assert died_of(capsys, lambda: run_slug(["!!!"])) == (
        1, "", "orch: slug is empty after normalisation\n")


def test_slug_with_no_text_dies_with_the_usage_line(capsys):
    assert died_of(capsys, lambda: run_slug([])) == (1, "", "orch: usage: orch.sh slug <text>\n")
