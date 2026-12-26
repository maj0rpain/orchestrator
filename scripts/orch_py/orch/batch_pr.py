"""The Batch PR module, a concept module with no noun: the temporary PR of a
merge batch, as the watcher writes it and reads it back - its title
(batch_title), its body (batch_body), the batch record that body opens with
(BatchRecord, batch_record), and the comment that gives the batch up for good
(given_up_text). The Batch suspects module (orch/batch_suspects.py) keeps PRs in
the record's form too (batched_prs). The record is all that says what the batch holds
and whose it is, so a restarted watcher goes on with the batch. The Batch step
module (orch/batch_step.py) opens, judges, merges and closes the PR.

The record is a hidden comment on the body's first line. Everything a PR's title
could forge stands after it, as inline code in which no `#` is followed by a
number (_title_code), so that no title closes an issue, here or in the release PR,
or mentions anybody.
"""
from __future__ import annotations

import json
import re
from typing import Any, List, NamedTuple, Optional, Sequence

from orch.markdown import code_span
from orch.marked_comment import marked_comment_write
from orch.merge_approval import FlowPr, QueuedPr

# The kind of the marked comment, naming the batch PR, that gives its batch up.
GIVEN_UP_KIND = "given-up"
# Shows as nothing on GitHub, and is neither a digit nor a blank.
_ZERO_WIDTH_SPACE = "\u200b"
_RECORD = re.compile(r"<!-- orch:merge-batch (?P<record>\{.*\}) -->")


class BatchPr(NamedTuple):
    """The open PR of a merge batch: its <number>, its <base> branch and its
    <head> SHA."""

    number: int
    base: str
    head: str


class BatchedPr(NamedTuple):
    """One PR a merge batch holds: the <issue> of its flow, its <number>, and the
    <head> SHA taken."""

    issue: int
    number: int
    head: str

    def flow_pr(self) -> FlowPr:
        """Which PR of a flow it is. The batch record names no title."""
        return FlowPr(self.issue, self.number, None)


class BatchRecord(NamedTuple):
    """What a batch PR's body says of its batch: the claim identity of the
    <clone> whose watcher opened it, the batch <commit>, and the <prs> it holds,
    in the order they were merged."""

    clone: str
    commit: str
    prs: List[BatchedPr]


def batch_title(base: str, count: int) -> str:
    """The title of the PR of a merge batch of <count> PRs into <base>."""
    return "Merge %d approved PRs into %s together" % (count, base)


def batch_body(clone: str, base: str, commit: str, prs: Sequence[QueuedPr], closes: bool) -> str:
    """The body of the PR of the merge batch <commit>, which holds <prs> on
    <base>, opened by the watcher of <clone>. Each issue is named as its own PR
    names it (ADR-0015): a merge <closes> it, into the default branch, or only
    refers to it."""
    keyword = "Closes" if closes else "Refs"
    lines = [
        _record_line(BatchRecord(clone, commit,
                                 [BatchedPr(pr.issue, pr.number, pr.head) for pr in prs])),
        "The watcher made this merge batch: %d approved PRs into %s, tested together at %s."
        " It merges this PR once its checks are green. Nobody needs to approve it or to act"
        " on it." % (len(prs), code_span(base), commit),
        "",
        *("- #%d at %s: %s" % (pr.number, pr.head, _title_code(pr.title)) for pr in prs),
        "",
        *("%s #%d" % (keyword, issue) for issue in dict.fromkeys(pr.issue for pr in prs)),
    ]
    return "\n".join(lines) + "\n"


def _title_code(title: str) -> str:
    """The PR title <title> as inline code that refers to no issue. `pr release`
    reads the references in the bodies of merged PRs, in inline code too
    (referenced_issues, in orch/pr.py), so each `#` is cut off from its number."""
    return code_span(title.replace("#", "#" + _ZERO_WIDTH_SPACE))


def _record_line(record: BatchRecord) -> str:
    """The hidden comment that holds <record>, which nothing in it can end."""
    text = json.dumps(record._asdict()).replace("<", "\\u003c").replace(">", "\\u003e")
    return "<!-- orch:merge-batch %s -->" % text


def batch_record(body: str) -> Optional[BatchRecord]:
    """The BatchRecord the PR body <body> opens with; None where it opens with
    none that reads."""
    marker = _RECORD.fullmatch(body.partition("\n")[0].rstrip("\r"))
    if marker is None:
        return None
    try:
        kept = json.loads(marker.group("record"))
        clone, commit, prs = kept["clone"], kept["commit"], batched_prs(kept["prs"])
    except (ValueError, RecursionError, KeyError, TypeError):
        return None
    if not (isinstance(clone, str) and isinstance(commit, str)):
        return None
    return BatchRecord(clone, commit, prs)


def batched_prs(kept: Any) -> List[BatchedPr]:
    """The PRs that the JSON value <kept> lists, each as [issue, number, head].
    Raises ValueError or TypeError where it lists none or is no such list."""
    prs = [BatchedPr(issue, number, head) for issue, number, head in kept]
    if not prs or not all(type(pr.issue) is int and type(pr.number) is int
                          and isinstance(pr.head, str) for pr in prs):
        raise ValueError("no list of PRs: %r" % (kept,))
    return prs


def given_up_text(number: int, why: str) -> str:
    """The comment that gives the merge batch of the batch PR #<number> up for
    <why>, its marker line first."""
    return ("%sThe watcher gives this merge batch up: %s.\n\nIt closes this PR without merging it,"
            " and deletes its branch. The PRs in it that are still approved stay in the merge"
            " queue.\n" % (marked_comment_write(GIVEN_UP_KIND, str(number)), why))
