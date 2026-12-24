"""The triage-label mapping: which rows of the repo's triage-labels doc are
read, what each role's label is, and which labels a checkout is expected to
carry."""
from __future__ import annotations

import pytest

from conftest import LABELS_TABLE, labels_doc, unreadable, write_labels_doc
from orch.triage_labels import LABELS_DOC, TRIAGE_ROLES, TriageLabels, expected_labels

CANONICAL = ["needs-triage", "needs-info", "ready-for-agent", "ready-for-human", "wontfix"]


def mapping(tmp_path, doc):
    if doc is not None:
        write_labels_doc(tmp_path, doc)
    return TriageLabels(lambda: str(tmp_path))


def test_a_role_the_doc_maps_takes_the_repos_label(tmp_path):
    labels = mapping(tmp_path, labels_doc(("ready-for-agent", "agent go")))

    assert labels.label("ready-for-agent") == "agent go"
    assert labels.label("wontfix") == "wontfix"


@pytest.mark.parametrize(
    "doc",
    [None, "", LABELS_TABLE + "| `ready-for-agent` |  | AFK |\n",
     "| Role | Label |\n| --- | --- |\n| ready-for-agent | agent go |\n"],
    ids=["no-doc", "empty-doc", "blank-label", "two-columns"],
)
def test_a_role_with_no_label_read_is_its_own_label(tmp_path, doc):
    assert mapping(tmp_path, doc).label("ready-for-agent") == "ready-for-agent"


def test_no_checkout_leaves_every_role_its_own_label():
    assert TriageLabels(lambda: None).label("ready-for-agent") == "ready-for-agent"


def test_an_escaped_pipe_stays_in_its_cell(tmp_path):
    labels = mapping(tmp_path, LABELS_TABLE + "| `wontfix` | `no\\|way` | Not doing |\n")

    assert labels.label("wontfix") == "no|way"


def test_a_row_without_its_trailing_pipe_is_read(tmp_path):
    labels = mapping(tmp_path, LABELS_TABLE + "| ready-for-agent | agent go | AFK\n")

    assert labels.label("ready-for-agent") == "agent go"


def test_a_table_naming_no_role_ahead_of_the_role_table_is_skipped(tmp_path):
    doc = (
        "| Thing | Other | Note |\n| --- | --- | --- |\n| colour | blue | sky |\n\n"
        + LABELS_TABLE + "| ready-for-agent | agent go | AFK |\n"
    )

    assert mapping(tmp_path, doc).label("ready-for-agent") == "agent go"


def test_nothing_after_the_role_table_is_read(tmp_path):
    doc = (
        LABELS_TABLE + "| needs-triage | triage me | Evaluate |\n\n"
        + LABELS_TABLE + "| ready-for-agent | agent go | AFK |\n"
    )
    labels = mapping(tmp_path, doc)

    assert labels.label("needs-triage") == "triage me"
    assert labels.label("ready-for-agent") == "ready-for-agent"


@pytest.mark.parametrize("second", ["bug", "BUG"], ids=["same-spelling", "other-casing"])
def test_a_label_two_roles_share_is_expected_once_as_the_first_role_spells_it(tmp_path, second):
    write_labels_doc(tmp_path, labels_doc(("wontfix", second), ("needs-info", "bug")))

    assert expected_labels(str(tmp_path)) == (
        ["needs-triage", "bug", "ready-for-agent", "ready-for-human"], 2)


@pytest.mark.parametrize("doc, documented", [
    (None, 5),
    (labels_doc(("ready-for-agent", "agent go")), 1),
    (LABELS_TABLE + "| wontfix |  | Blank |\n| wontfix | no | Not doing |\n", 1),
    (labels_doc(("wontfix", "e"), ("ready-for-human", "d"), ("ready-for-agent", "c"),
                ("needs-info", "b"), ("needs-triage", "a")), 5),
], ids=["no-doc", "partial", "blank-then-labelled", "every-role-out-of-order"])
def test_the_expected_labels_are_the_lookup_s_answers_in_role_order(tmp_path, doc, documented):
    labels = mapping(tmp_path, doc)

    assert expected_labels(str(tmp_path)) == (
        [labels.label(role) for role in TRIAGE_ROLES], documented)


def test_a_role_s_first_labelled_row_is_its_label_and_its_expected_label(tmp_path):
    labels = mapping(tmp_path, labels_doc(("needs-triage", "bug"), ("needs-triage", "triage me")))

    assert labels.label("needs-triage") == "bug"
    assert expected_labels(str(tmp_path)) == (["bug"] + CANONICAL[1:], 1)


def test_no_doc_expects_the_five_canonical_names(tmp_path):
    assert expected_labels(str(tmp_path)) == (CANONICAL, 5)


def test_a_doc_removed_before_it_is_read_expects_the_five_canonical_names(tmp_path, monkeypatch):
    write_labels_doc(tmp_path, labels_doc(("needs-triage", "bug")))

    def removed(path):
        (tmp_path / LABELS_DOC).unlink()

    monkeypatch.setattr("orch.triage_labels.read_raw", removed)

    assert expected_labels(str(tmp_path)) == (CANONICAL, 5)


def test_a_doc_with_no_labelled_role_row_expects_no_labels(tmp_path):
    write_labels_doc(tmp_path, LABELS_TABLE + "| wontfix |  | Not doing |\n")

    assert expected_labels(str(tmp_path)) == ([], 0)


def test_a_doc_that_cannot_be_read_expects_no_labels(tmp_path, monkeypatch):
    write_labels_doc(tmp_path, labels_doc(("needs-triage", "bug")))
    unreadable(monkeypatch, str(tmp_path / LABELS_DOC))

    assert expected_labels(str(tmp_path)) == ([], 0)
