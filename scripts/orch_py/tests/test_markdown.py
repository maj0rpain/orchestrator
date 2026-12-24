"""The markdown code-fence rule of orch.markdown: the state of each line, the
unfenced-line reader, the opener of a fence never closed and the fence info
string."""
from __future__ import annotations

import pytest

from orch.markdown import fence_info, fenced, unclosed_fence, unfenced_lines


def test_fenced_marks_delimiters_and_fenced_lines_through_a_fence_never_closed():
    lines = ["a", "```sh", "in", "```", "b", "~~~", "~~", "tail"]

    assert fenced(lines) == [0, 2, 1, 2, 0, 2, 1, 1]


# Each input and the (line number, line) pairs read outside its fences.
@pytest.mark.parametrize("lines, unfenced", [
    (["a", "b"], [(1, "a"), (2, "b")]),
    (["a", "```sh", "# in", "```", "b"], [(1, "a"), (5, "b")]),
    (["# top", "```", "# never closed", "tail"], [(1, "# top")]),
    (["```make test``` runs everything.", "# after", "```sh", "# in", "```", "tail"],
     [(1, "```make test``` runs everything."), (2, "# after"), (6, "tail")]),
    (["~~~ a `b`", "# in", "~~~", "tail"], [(4, "tail")]),
    ([], []),
])
def test_unfenced_lines_numbers_from_1_and_drops_delimiters_and_fenced_lines(lines, unfenced):
    assert list(unfenced_lines(lines)) == unfenced


# Each input and the opener of the fence still open at its end: its line
# number, indent, character and run length.
@pytest.mark.parametrize("lines, opener", [
    ([], None),
    (["a", "b"], None),
    (["a", "```sh", "in", "```", "b"], None),
    (["a", "```sh", "in"], (2, 0, "`", 3)),
    (["~~~~~ a `b`", "in"], (1, 0, "~", 5)),
    (["```", "in", "```", "b", "~~~", "in"], (5, 0, "~", 3)),
    (["````", "```", "~~~~"], (1, 0, "`", 4)),
    ([" ```", "in"], (1, 1, "`", 3)),
    (["- a", "  ```", "  in"], (2, 2, "`", 3)),
    (["   ~~~"], (1, 3, "~", 3)),
    (["```make test``` runs everything.", "b"], None),
    (["```  \r", "in\r"], (1, 0, "`", 3)),
    (["```\r", "in\r", "``` \t\r"], None),
])
def test_unclosed_fence_answers_the_opener_of_the_fence_open_at_the_end(lines, opener):
    assert unclosed_fence(lines) == opener


# Each line and the info string the fence rule reads from it.
@pytest.mark.parametrize("line, info", [
    ("```sh", "sh"),
    ("```make test``` runs everything.", ""),
    ("~~~ a `b`", "a `b`"),
])
def test_fence_info_reads_a_backtick_free_info_string_and_any_tilde_one(line, info):
    assert fence_info(line) == info
