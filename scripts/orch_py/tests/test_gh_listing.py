"""Tests of the gh adapter's Listing (ADR-0033) at its own interface: a wrong
declaration's refusal, and each declared listing's refusal of a malformed
answer. In process, starting no gh."""
from __future__ import annotations

import json
from typing import NamedTuple

import pytest

from orch.gh import (LABELLED_BODY_LISTING, LISTED_PR_LISTING, MERGED_PR_CREATED_LISTING,
                     MERGED_PR_HEAD_LISTING, MERGED_PR_LISTING, OPEN_PR_BODY_LISTING,
                     OPEN_PR_LISTING, STATE_ROW_LISTING, Listing, Unparsed, flag_column,
                     number_column, string_column)


class Sample(NamedTuple):
    number: int
    title: str
    closed: bool


NUMBER = number_column("number")
TITLE = string_column("title")
CLOSED = flag_column("isClosed")


@pytest.mark.parametrize("columns, given", [
    ({"number": NUMBER, "closed": CLOSED, "title": TITLE}, "number, closed, title"),
    ({"number": NUMBER, "title": TITLE}, "number, title"),
    ({"number": NUMBER, "title": TITLE, "closed": CLOSED, "url": TITLE},
     "number, title, closed, url"),
    ({"number": NUMBER, "name": TITLE, "closed": CLOSED}, "number, name, closed"),
], ids=["exchanged", "missing", "extra", "misnamed"])
def test_a_declaration_whose_columns_are_not_its_record_s_fields_in_order_is_refused(
        columns, given):
    with pytest.raises(TypeError) as refused:
        Listing(Sample, **columns)
    assert str(refused.value) == (
        "a Listing's columns must be its record's fields, in order: Sample has"
        " number, title, closed; given " + given)


STATE = [7, "OPEN", ["bug"]]
BODIES = [3, ["bug"], "text"]
OPEN_FROM = [12, False, True]
OPEN_BODIES = [12, "Refs #3", False]
MERGEABILITY = [12, "orch/3-x", "MERGEABLE", ["orch:merge"], False]
MERGED_HEAD = [61, "abc123", False]
MERGED_CREATED = [61, "2026-03-02T00:00:00Z", False]
MERGED_CLOSING = [9, "orch/5-x", "2026-03-02T00:00:00Z",
                  [[5, "fork", "widgets"], [7, "fork", "widgets"]], False, "abc123"]


@pytest.mark.parametrize("listing, fields", [
    pytest.param(STATE_ROW_LISTING, STATE, id="state"),
    pytest.param(LABELLED_BODY_LISTING, BODIES, id="bodies"),
    pytest.param(LISTED_PR_LISTING, OPEN_FROM, id="open from a branch"),
    pytest.param(OPEN_PR_BODY_LISTING, OPEN_BODIES, id="open bodies"),
    pytest.param(OPEN_PR_LISTING, MERGEABILITY, id="open mergeability"),
    pytest.param(MERGED_PR_HEAD_LISTING, MERGED_HEAD, id="merged heads"),
    pytest.param(MERGED_PR_CREATED_LISTING, MERGED_CREATED, id="merged created"),
    pytest.param(MERGED_PR_LISTING, MERGED_CLOSING, id="merged closing"),
])
@pytest.mark.parametrize("malformed", [
    lambda fields: {"number": fields[0]},
    lambda fields: [*fields, fields[-1]],
], ids=["not an array", "one field too wide"])
def test_a_line_that_is_no_array_of_the_listing_s_width_is_unparsed(listing, fields, malformed):
    assert_unparsed(listing, malformed(fields))


# Each column no contract test of its listing already holds wrongly typed.
@pytest.mark.parametrize("listing, fields, place, wrong", [
    pytest.param(STATE_ROW_LISTING, STATE, 1, None, id="state: state"),
    pytest.param(LABELLED_BODY_LISTING, BODIES, 2, None, id="bodies: body"),
    pytest.param(LISTED_PR_LISTING, OPEN_FROM, 0, "12", id="open from a branch: number"),
    pytest.param(OPEN_PR_BODY_LISTING, OPEN_BODIES, 2, "false", id="open bodies: fork flag"),
    pytest.param(OPEN_PR_LISTING, MERGEABILITY, 0, "12", id="open mergeability: number"),
    pytest.param(OPEN_PR_LISTING, MERGEABILITY, 1, None, id="open mergeability: head"),
    pytest.param(OPEN_PR_LISTING, MERGEABILITY, 2, None, id="open mergeability: mergeable"),
    pytest.param(OPEN_PR_LISTING, MERGEABILITY, 3, "x", id="open mergeability: labels"),
    pytest.param(MERGED_PR_HEAD_LISTING, MERGED_HEAD, 0, "61", id="merged heads: number"),
    pytest.param(MERGED_PR_HEAD_LISTING, MERGED_HEAD, 2, "false", id="merged heads: fork flag"),
    pytest.param(MERGED_PR_CREATED_LISTING, MERGED_CREATED, 0, "61", id="merged created: number"),
    pytest.param(MERGED_PR_LISTING, MERGED_CLOSING, 0, "9", id="merged closing: number"),
    pytest.param(MERGED_PR_LISTING, MERGED_CLOSING, 1, None, id="merged closing: head"),
    pytest.param(MERGED_PR_LISTING, MERGED_CLOSING, 2, None, id="merged closing: merge time"),
    pytest.param(MERGED_PR_LISTING, MERGED_CLOSING, 4, "false", id="merged closing: fork flag"),
    pytest.param(MERGED_PR_LISTING, MERGED_CLOSING, 5, None, id="merged closing: merge commit"),
])
def test_a_line_with_one_field_wrongly_typed_is_unparsed(listing, fields, place, wrong):
    assert_unparsed(listing, [*fields[:place], wrong, *fields[place + 1:]])


def assert_unparsed(listing, malformed):
    """<listing> refuses the line holding <malformed>."""
    with pytest.raises(Unparsed) as failed:
        listing.rows(json.dumps(malformed) + "\n")
    assert failed.value.stderr == "gh answered a listing that does not parse"
