"""The markdown code-fence rule of orch.markdown: the unfenced-line reader
and the fence info string."""
from __future__ import annotations

import pytest

from orch.markdown import fence_info, unfenced_lines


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


# Each line and the info string the fence rule reads from it.
@pytest.mark.parametrize("line, info", [
    ("```sh", "sh"),
    ("```make test``` runs everything.", ""),
    ("~~~ a `b`", "a `b`"),
])
def test_fence_info_reads_a_backtick_free_info_string_and_any_tilde_one(line, info):
    assert fence_info(line) == info
