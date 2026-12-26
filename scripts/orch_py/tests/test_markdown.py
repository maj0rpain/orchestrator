"""orch.markdown: the code-fence rule - the state of each line, the
unfenced-line reader, the opener of a fence never closed, the line closing it,
the text with that line added and the fence info string - and the section
readers built on it: the spans of a heading's sections (section_spans), and
the difference kept between where they end and where section_body's do."""
from __future__ import annotations

import pytest

from orch.markdown import (after_label, fence_closed, fence_closer, fence_info, fenced,
                           section_body, section_spans, unclosed_fence, unfenced_lines)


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


# Each input and the line closing the fence still open at its end.
@pytest.mark.parametrize("lines, closer", [
    ([], ""),
    (["a", "b"], ""),
    (["a", "```sh", "in", "```", "b"], ""),
    (["a", "```", "in"], "```"),
    (["~~~~~ md", "in", "~~~"], "~~~~~"),
    (["- a", "  ```sh", "  in"], "  ```"),
    (["``` \t\r", "in\r"], "```"),
])
def test_fence_closer_answers_the_line_closing_the_fence_open_at_the_end(lines, closer):
    assert fence_closer(lines) == closer


# Each text and what stands in for it before a line of a writer's own.
@pytest.mark.parametrize("text, closed", [
    ("", ""),
    ("a\n", "a\n"),
    ("a\r\n```sh\nin\n```\n\n", "a\r\n```sh\nin\n```\n\n"),
    ("a\n```sh\nin", "a\n```sh\nin\n```"),
    ("a\n```sh\nin\n", "a\n```sh\nin\n```"),
    ("~~~~~ md\nin\n~~~", "~~~~~ md\nin\n~~~\n~~~~~"),
    ("- a\n  ```sh\n  in\n", "- a\n  ```sh\n  in\n  ```"),
    ("a\n```", "a\n```\n```"),
], ids=["empty", "no fence", "a closed fence", "open, no final newline",
        "open, a final newline", "a longer tilde run", "an indented fence",
        "the opener is the last line"])
def test_fence_closed_closes_a_fence_left_open_and_changes_no_other_text(text, closed):
    assert fence_closed(text) == closed


# Each text and what stands in for it straight after a label.
@pytest.mark.parametrize("text, placed", [
    ("", " "),
    ("a\n```sh\nin", " a\n```sh\nin\n```"),
    ("```sh\nin\n```\nb", "\n\n```sh\nin\n```\nb"),
    ("```sh\nin", "\n\n```sh\nin\n```"),
    ("```make test``` runs.", " ```make test``` runs."),
], ids=["empty", "a fence later on, open", "begins with a closed fence",
        "begins with an open fence", "begins with an inline span"])
def test_after_label_puts_a_beginning_fence_after_a_blank_line(text, placed):
    assert after_label(text) == placed


# Each line and the info string the fence rule reads from it.
@pytest.mark.parametrize("line, info", [
    ("```sh", "sh"),
    ("```make test``` runs everything.", ""),
    ("~~~ a `b`", "a `b`"),
])
def test_fence_info_reads_a_backtick_free_info_string_and_any_tilde_one(line, info):
    assert fence_info(line) == info


# Each input, a heading and the (start, end) of every section of that heading in it.
@pytest.mark.parametrize("lines, heading, spans", [
    ([], "## Ticket", []),
    (["# Spec", "x"], "## Ticket", []),
    (["a", "## Ticket", "x", ""], "## Ticket", [(1, 4)]),
    (["## Ticket", "x", "# Next", "y"], "## Ticket", [(0, 2)]),
    (["## Ticket", "x", "## Next", "y"], "## Ticket", [(0, 2)]),
    (["## Ticket", "x", "#", "y"], "## Ticket", [(0, 2)]),
    (["## Ticket", "x", "##", "y"], "## Ticket", [(0, 2)]),
    (["## Ticket", "x", "#\tNext", "y"], "## Ticket", [(0, 2)]),
    (["## Ticket", "x", "##\tNext", "y"], "## Ticket", [(0, 2)]),
    # A deeper heading does not end it, nor does a line that is no heading.
    (["## Ticket", "### Sub", "###", "#123", "##x"], "## Ticket", [(0, 5)]),
    # A heading-shaped line in a fence neither starts nor ends a section.
    (["```", "## Ticket", "```", "## Ticket", "~~~", "# in", "## Ticket", "~~~", "x", "# Next"],
     "## Ticket", [(3, 9)]),
    (["```", "## Ticket", "```"], "## Ticket", []),
    (["```", "never closed", "## Ticket", "x"], "## Ticket", []),
    (["## Ticket", "x", "## Mid", "y", "## Ticket", "z"], "## Ticket", [(0, 2), (4, 6)]),
    (["## Ticket", "x", "## Ticket", "y"], "## Ticket", [(0, 2), (2, 4)]),
    (["## Tickets", "## Ticket x"], "## Ticket", []),
    (["a\r", "## Ticket\r", "~~~\r", "# in\r", "~~~\r", "##\r", "## Ticket\r"],
     "## Ticket", [(1, 5), (6, 7)]),
    # A level-one heading's sections: a `##` heading ends one too.
    (["# Top", "x", "## Sub", "# Top", "y"], "# Top", [(0, 2), (3, 5)]),
])
def test_section_spans_answers_where_each_section_of_a_heading_starts_and_ends(
        lines, heading, spans):
    assert section_spans(lines, heading) == spans


# Each text, its `## Ticket` section's body and the (start, end) of its `## Ticket` spans.
@pytest.mark.parametrize("text, body, spans", [
    ("## Ticket\nx\n# Top\ny\n## Next\nz\n", ["x", "# Top", "y"], [(0, 2)]),
])
def test_a_level_one_heading_stays_in_section_body_s_section_and_ends_section_spans(
        text, body, spans):
    assert section_body(text, "## Ticket") == body
    assert section_spans(text.splitlines(), "## Ticket") == spans
