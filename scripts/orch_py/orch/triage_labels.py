"""The triage-label mapping, its one definition: the table in the repo's
docs/agents/triage-labels.md mapping each canonical triage role to the repo's
local label name, read by the nouns and the planning-message hook
(orch.hooks.grilling).

Only the role table is read: the first table of three or more columns that
holds a row whose left cell is a canonical triage role, and only its rows that
name a role. A table of under three columns is never read, a table before the
role table whose left column names no role is skipped, and nothing after the
role table ends is read. A role's first row with a label maps it, and any
later row for that role is ignored. A role the doc gives no label - or every
role, where there is no doc - is its own label (ADR-0028: setup is optional).
The labels doctor expects the repo to carry are those same answers, for the
five roles - but none for a doc that gives no role a label, or cannot be read.
"""
from __future__ import annotations

import os
import re
from typing import Callable, Dict, List, Mapping, NamedTuple, Optional, Sequence, Tuple

from orch.common import read_raw

LABELS_DOC = os.path.join("docs", "agents", "triage-labels.md")

# The five canonical triage roles, in order.
TRIAGE_ROLES = ("needs-triage", "needs-info", "ready-for-agent", "ready-for-human", "wontfix")

SEPARATOR_CELL = re.compile(r"^:?-+:?$")
TABLE_ROW = re.compile(r"^\s*\|")
# The markdown escape for a literal pipe, masked before a row is split.
MASK = "\x01"


def _clean(cell: str) -> str:
    """A cell as the table means it: masked pipes restored, backticks
    dropped, the padding trimmed."""
    return cell.replace(MASK, "|").replace("`", "").strip()


def table_rows(text: str) -> List[Tuple[str, str]]:
    """The (role, label) rows of the doc's role table, in order; a blank
    label kept as "", for the lookup to skip."""
    rows = []
    cols = 0
    in_role = False
    for line in text.split("\n"):
        if not TABLE_ROW.match(line):
            cols = 0
            if in_role:
                break
            continue
        fields = line.replace("\\|", MASK).split("|")
        left = _clean(fields[1]) if len(fields) > 1 else ""
        right = _clean(fields[2]) if len(fields) > 2 else ""
        # The separator row settles the width for the whole table, and only
        # it can: an empty last field there is the trailing pipe's.
        if SEPARATOR_CELL.match(right):
            cols = len(fields) - 1
            if fields[-1].strip() == "":
                cols -= 1
            continue
        if cols < 3 or left not in TRIAGE_ROLES:
            continue
        in_role = True
        rows.append((left, right))
    return rows


def role_labels(rows: Sequence[Tuple[str, str]]) -> Dict[str, str]:
    """The role-to-label mapping the role table's <rows> make: each role's
    first row with a label, a blank label and any later row skipped."""
    mapping: Dict[str, str] = {}
    for role, label in rows:
        if label:
            mapping.setdefault(role, label)
    return mapping


def role_label(mapping: Mapping[str, str], role: str) -> str:
    """<role>'s label by <mapping>, the role name itself where it holds
    none."""
    return mapping.get(role, role)


class ExpectedLabels(NamedTuple):
    """The labels a checkout is expected to carry, and how many of the
    canonical roles its doc gives one - all five where there is no doc."""

    names: List[str]
    documented: int


def expected_labels(root: str) -> ExpectedLabels:
    """The labels the checkout at <root> is expected to carry: the label each
    canonical role resolves to, as TriageLabels resolves it, in role order.
    Labels that differ only in A-Z casing are one, named in its first role's
    spelling. With no doc, or one gone after its existence check, they are
    the five canonical names, all counted (ADR-0028). A doc that gives no
    role a label, or exists but cannot be read, answers no labels, which
    doctor's labels doc check reports."""
    # Imported only here, for doctor, which has loaded it: the planning
    # message's hook looks labels up without the gh module.
    from orch.gh import label_listed

    canonical = ExpectedLabels(list(TRIAGE_ROLES), len(TRIAGE_ROLES))
    path = os.path.join(root, LABELS_DOC)
    if not os.path.isfile(path):
        return canonical
    text = read_raw(path)
    if text is None and not os.path.exists(path):
        return canonical
    mapping = role_labels(table_rows(text or ""))
    if not mapping:
        return ExpectedLabels([], 0)
    labels: List[str] = []
    for role in TRIAGE_ROLES:
        label = role_label(mapping, role)
        if not label_listed(labels, label):
            labels.append(label)
    return ExpectedLabels(labels, len(mapping))


class TriageLabels:
    """The mapping of the checkout whose root <root> answers - None for no
    checkout, where every role is its own label - read on the first lookup
    and kept, so a command that looks no label up reads nothing."""

    def __init__(self, root: Callable[[], Optional[str]]) -> None:
        self.root = root
        self._table: Optional[Dict[str, str]] = None

    def _rows(self) -> Dict[str, str]:
        if self._table is None:
            text = None
            root = self.root()
            if root is not None:
                try:
                    with open(os.path.join(root, LABELS_DOC), encoding="utf-8",
                              errors="surrogateescape") as f:
                        text = f.read()
                except OSError:
                    text = None
            self._table = role_labels(table_rows(text or ""))
        return self._table

    def label(self, role: str) -> str:
        """The repo's label for <role>: the first role-table row naming it
        with a label, else the role name itself."""
        return role_label(self._rows(), role)
