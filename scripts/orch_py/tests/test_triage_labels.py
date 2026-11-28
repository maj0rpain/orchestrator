"""The triage-label mapping: which rows of the repo's triage-labels doc are
read, and what each role's label is."""
from __future__ import annotations

import pytest

from conftest import LABELS_TABLE, labels_doc, write_labels_doc
from orch.triage_labels import TRIAGE_ROLES, TriageLabels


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


# Each doc's labels, role by role in TRIAGE_ROLES order, as the bash parser,
# scripts/triage-labels.sh, read them before it was deleted with the bash
# grilling hook, its last reader.
@pytest.mark.parametrize("doc, labels", [
    (LABELS_TABLE + "| `ready-for-agent` | `agent go` | AFK |\n| wontfix | no\\|pe | x |\n",
     ["needs-triage", "needs-info", "agent go", "ready-for-human", "no|pe"]),
    ("| Role | Label |\n| --- | --- |\n| ready-for-agent | two-col |\n",
     ["needs-triage", "needs-info", "ready-for-agent", "ready-for-human", "wontfix"]),
    ("| a | b | c |\n| :-: | --: | - |\n| needs-info | ask |\r\n| needs-triage | t | x |\n\n"
     + LABELS_TABLE + "| ready-for-human | late | x |\n",
     ["t", "ask", "ready-for-agent", "ready-for-human", "wontfix"]),
], ids=["escaped-pipe", "two-columns", "aligned-separator-and-crlf"])
def test_every_role_reads_as_the_bash_parser_read_it(tmp_path, doc, labels):
    mapping_of = mapping(tmp_path, doc)

    assert [mapping_of.label(role) for role in TRIAGE_ROLES] == labels
