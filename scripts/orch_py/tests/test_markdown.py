"""The markdown code-fence rule of orch.markdown: the unfenced-line reader,
the fence info string and the fence still open at the end of some lines."""
from __future__ import annotations

import pytest

from conftest import fresh_loaded
from orch.markdown import fence_info, open_fence, unfenced_lines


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


# Each input and the (index, char, run) of the fence still open at its end.
@pytest.mark.parametrize("lines, still_open", [
    (["a", "b"], None),
    (["a", "```sh", "make", "```", "b"], None),
    (["a", "```sh", "make"], (1, "`", 3)),
    (["~~~~", "make", "~~~"], (0, "~", 4)),
    (["```", "a", "```", "b", "```sh", "make"], (4, "`", 3)),
    (["a", "`````", "```", "make", "```"], (1, "`", 5)),
    (["```make test``` runs everything.", "tail"], None),
    ([], None),
], ids=["no-fence", "closed", "open-backticks", "open-long-tildes", "reopened",
        "shorter-run-inside", "backtick-text", "no-lines"])
def test_open_fence_answers_the_opener_of_the_fence_still_open_at_the_end(lines, still_open):
    assert open_fence(lines) == still_open


def test_importing_the_markdown_module_leaves_typing_unloaded():
    assert fresh_loaded("import orch.markdown\n", watched=("typing",)) == ("", [])
