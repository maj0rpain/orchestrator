"""The Queue look module, a concept module with no noun: the merge queue looked
at between two ticks. A tick leaves behind which PR each base branch's turn
waits for with nothing but its CI, or GitHub's computing of its mergeability,
still missing, and which base branches have yet to settle after a merge;
`autopilot tick --queue` looks at each of those PRs, one GitHub request each,
and at each of those bases, with a git fetch alone (base_settled, in
orch/merge_settle.py), and runs the queue part of a tick once a look finds a
wait over (look_ends_wait) or a base settled.

What there is to look at is kept in the look record, a JSON record of the Clone
record module (orch/clone_record.py) named queue-look: per base branch the PR waited
for, a batch PR or one whose turn it is alone, the base branches yet to settle, and
the PRs that are done with until the next tick, each at the head it was looked at
for. It says what to look at and never whose turn it is. A tick removes it as it
starts and writes it as it ends, but not while a GitHub or early pause holds the
looks (github_or_early_held, in autopilot.py); the child removes it before it looks
and writes it as it ends. So nothing is looked at after either of them died. It is
written only where it names a PR waited for or a base yet to settle, so the file is
there only while there is something to look at, and `autopilot watch` starts the child
only while it is.
autopilot.py's `tick` does both, with the record its queue part returns, in which the
Merge step and Batch step modules (orch/merge_step.py, orch/batch_step.py) filled in
the PRs waited for and the bases yet to settle. While the record holds nothing,
nothing is looked at before the next tick.
"""
from __future__ import annotations

from typing import Any, Dict, List, NamedTuple, Set

from orch.ci import (PENDING_BUCKETS, VERDICT_FAILING, VERDICT_GREEN, checks_in, ci_look_classify,
                     ci_look_counted)
from orch.clone_record import JsonRecord
from orch.gh import PrLook, label_listed
from orch.merge_approval import MERGE_LABEL


class WaitedPr(NamedTuple):
    """One PR the merge queue waits for: its <number>, the <head> SHA it is
    waited for at, and whether it is the PR of a merge <batch>, which carries no
    approval."""

    number: int
    head: str
    batch: bool = False


class LookRecord(NamedTuple):
    """What a tick or a child leaves for the next child: the PR <waited> for on
    each base branch, the base branches yet to settle after a merge, <settling>,
    and the PRs <done> with until the next tick."""

    waited: Dict[str, WaitedPr]
    settling: Set[str]
    done: List[WaitedPr]


def _waited_pr(value: object) -> WaitedPr:
    """One [number, head, batch] entry of the record. Raises ValueError or TypeError on
    a value that is not one."""
    number, head, batch = value
    if type(number) is not int or not isinstance(head, str) or type(batch) is not bool:
        raise ValueError("no PR and head: %r" % (value,))
    return WaitedPr(number, head, batch)


def _base_name(value: object) -> str:
    """One base branch of the record. Raises ValueError on a value that is not
    one."""
    if not isinstance(value, str):
        raise ValueError("no base branch: %r" % (value,))
    return value


def _look_record_in(kept: Any) -> LookRecord:
    """The LookRecord that the JSON value <kept> gives. Raises ValueError, KeyError,
    TypeError or AttributeError where it gives none."""
    return LookRecord({base: _waited_pr(pr) for base, pr in kept["waited"].items()},
                      {_base_name(base) for base in kept["settling"]},
                      [_waited_pr(pr) for pr in kept["done"]])


def _look_record(main: str) -> JsonRecord[LookRecord]:
    """The look record under the main checkout <main>."""
    return JsonRecord(main, "look record", "queue-look", _look_record_in)


def look_record_path(main: str) -> str:
    """Where the look record lives under the main checkout <main>."""
    return _look_record(main).path


def look_record_read(main: str) -> LookRecord:
    """What the look record under <main> says to look at."""
    return _look_record(main).read() or LookRecord({}, set(), [])


def look_record_remove(main: str) -> bool:
    """Removes the look record under <main>. False, warned of, where it is still
    there."""
    return _look_record(main).remove()


def look_record_write(main: str, record: LookRecord) -> None:
    """Writes <record> under <main>, but for one with nothing to look at: no PR
    waited for and no base yet to settle, whatever PRs are done with. One that
    cannot be written is warned of."""
    if not (record.waited or record.settling):
        return
    _look_record(main).keep(
        {"waited": record.waited, "settling": sorted(record.settling), "done": record.done},
        "the merge queue's PRs are not looked at before the next tick")


def look_ends_wait(look: PrLook, waited: WaitedPr) -> bool:
    """Whether <look>, at the PR <waited> for, calls for the queue part: the PR
    is no longer open, at that head or, but for a batch PR, approved, its counted
    checks failed, for a batch PR once none of them is pending, or they passed and
    GitHub has computed whether it can be merged."""
    if look.state != "OPEN" or look.head_oid != waited.head:
        return True
    if not waited.batch and not label_listed(look.labels, MERGE_LABEL):
        return True
    if waited.batch and checks_in(ci_look_counted(look), PENDING_BUCKETS):
        return False
    word = ci_look_classify(look).word
    return word == VERDICT_FAILING or (word == VERDICT_GREEN and look.mergeability.computed)
