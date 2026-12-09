"""The tests-only branch literal-run helper, tests/literal_runs.py: for each
combination of a compiled pattern's branches, as the regex parser rewrites
them, the runs of literal characters
every string that combination matches must hold, and a loud refusal of any
construct it cannot read that way."""
from __future__ import annotations

import re

import pytest

from literal_runs import literal_runs, uncovered


@pytest.mark.parametrize("pattern, runs", [
    (r"^ab\bcd$", [("ab", "cd")]),
    (r"x(?:ab|cd)y", [("xaby",), ("xcdy",)]),
    (r"ab[xy]cd", [("ab", "cd")]),
    (r"ab[^x]cd", [("ab", "cd")]),
    (r"ab(?:cd)?ef", [("ab", "ef")]),
    (r"ab(?:cd)+ef", [("ab", "cd", "ef")]),
    (r"ab.cd", [("ab", "cd")]),
])
def test_the_runs_of_a_pattern_are_its_literals_split_at_every_non_literal(pattern, runs):
    assert literal_runs(re.compile(pattern)) == runs


@pytest.mark.parametrize("pattern, runs", [
    ("ab|ac", [("a",)]),
    ("x|y", [()]),
])
def test_the_combinations_are_those_of_the_parsers_rewritten_pattern(pattern, runs):
    # The parser factors out a shared prefix and makes a class of single
    # characters, so the written alternatives are not each a combination.
    assert literal_runs(re.compile(pattern)) == runs


@pytest.mark.parametrize("pattern, construct", [
    (re.compile(r"ab(?=c)"), "ASSERT"),
    (re.compile(r"(a)\1"), "GROUPREF"),
    (re.compile("ab", re.IGNORECASE), "IGNORECASE"),
    (re.compile("a(?i:b)"), "IGNORECASE"),
])
def test_a_construct_the_runs_cannot_read_is_refused_by_name(pattern, construct):
    with pytest.raises(ValueError, match=construct):
        literal_runs(pattern)


def test_a_branch_whose_runs_hold_no_needle_is_uncovered():
    assert uncovered(re.compile(r"\bxab\b|cd+e"), ("ab", "x")) == [("c", "d", "e")]
