"""The Batch PR module, a concept module with no noun: the temporary PR of a
merge batch, as the watcher writes it and reads it back - its title
(batch_title), its body (batch_body) and the batch record that body opens with
(BatchRecord, batch_record). The record is all that says what the batch holds
and whose it is, so a restarted watcher goes on with the batch. The Batch step
module (orch/batch_step.py) opens, judges and merges the PR.

The record is a hidden comment on the body's first line. Everything a PR's title
could forge stands after it, as inline code, so that no title closes an issue or
mentions anybody.
"""
from __future__ import annotations

import json
import re
from typing import List, NamedTuple, Optional, Sequence

from orch.markdown import code_span
from orch.merge_approval import QueuedPr

_RECORD = re.compile(r"<!-- orch:merge-batch (?P<record>\{.*\}) -->")


class BatchPr(NamedTuple):
    """The open PR of a merge batch: its <number>, its <base> branch and its
    <head> SHA."""

    number: int
    base: str
    head: str


class BatchedPr(NamedTuple):
    """One PR a merge batch holds: its <number>, and the <head> SHA taken."""

    number: int
    head: str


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
        _record_line(BatchRecord(clone, commit, [BatchedPr(pr.number, pr.head) for pr in prs])),
        "The watcher made this merge batch: %d approved PRs into %s, tested together at %s."
        " It merges this PR once its checks are green. Nobody needs to approve it or to act"
        " on it." % (len(prs), code_span(base), commit),
        "",
        *("- #%d at %s: %s" % (pr.number, pr.head, code_span(pr.title)) for pr in prs),
        "",
        *("%s #%d" % (keyword, issue) for issue in dict.fromkeys(pr.issue for pr in prs)),
    ]
    return "\n".join(lines) + "\n"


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
        clone, commit = kept["clone"], kept["commit"]
        prs = [BatchedPr(number, head) for number, head in kept["prs"]]
    except (ValueError, RecursionError, KeyError, TypeError):
        return None
    if not all(isinstance(text, str) for text in (clone, commit, *(pr.head for pr in prs))):
        return None
    if not prs or not all(type(pr.number) is int for pr in prs):
        return None
    return BatchRecord(clone, commit, prs)
