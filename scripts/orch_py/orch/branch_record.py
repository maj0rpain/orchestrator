"""The Branch record module, a concept module with no noun: a plugin-made
branch's whole record, its git config section branch.<b>.orchestrator-*,
read in one local-scope git config run into a BranchRecord - every branch's
records at once (branch_records), or one branch's (branch_record, built on
it) - which carries the branch kinds, the one spelling of its keys
(branch_record_key), and the issue a flow or quick branch name gives
(branch_issue_of), which the kinds read. A leaf: it imports only the git
adapter's module, the git helpers' module beside it, the common module and
the standard library."""
from __future__ import annotations

from typing import Mapping, NamedTuple, Optional

from orch.common import plain_number, trim
from orch.git import GitFailure
from orch.git_helpers import config_scope_read_or_die

# Every plugin-made branch's record keys, read in one run; BranchRecords.of
# picks a branch's out in Python, so no branch name is escaped into git's regex.
_RECORD_KEYS = r"^branch\..*\.orchestrator-"


class BranchRecord(NamedTuple):
    """What <branch> records: its base and base SHA, the PR opened for it
    and the ticket parent it was forked from, each None when unrecorded,
    whether a redo retired it, and the tips a base sync stored for its last
    push - the remote's tip replaced and the tip pushed - each None when
    unrecorded."""
    branch: str
    base: Optional[str] = None
    base_sha: Optional[str] = None
    pr: Optional[str] = None
    ticket_parent: Optional[str] = None
    retired: bool = False
    replaced_tip: Optional[str] = None
    pushed_tip: Optional[str] = None

    @property
    def kind(self) -> str:
        """What kind of branch this is - the one definition of branch kinds
        - read from the record and the name only. A plugin-made branch is a
        `ticket` (a ticket parent is recorded), a `flow` (a base is recorded
        and the name is orch/<issue>-<slug>, redo form included) or a
        `quick` (a base is recorded and the name is anything else); every
        other branch is `foreign`."""
        if self.ticket_parent is not None:
            return "ticket"
        if self.base is None:
            return "foreign"
        if self.branch.startswith("orch/") and branch_issue_of(self.branch) is not None:
            return "flow"
        return "quick"

    @property
    def records_base(self) -> bool:
        """Whether this is a plugin-made branch that records a base - a
        flow's or a quick implementation's branch, never a ticket branch."""
        return self.kind in ("flow", "quick")


# The fields a record writes, in the order branch_record_set writes them:
# base before base SHA, then a push's tips, the PR, the ticket parent and the
# retired mark. The replaced tip goes before the pushed one, so a write that
# fails between them never leaves a pushed tip that was not pushed.
_FIELDS = ("base", "base_sha", "replaced_tip", "pushed_tip", "pr", "ticket_parent", "retired")


def branch_issue_of(name: str) -> Optional[str]:
    """The issue number of a flow or quick branch name: the digits after
    orch/ or quick/ up to the first `-`.
    None unless that run is non-empty, all digits and followed by a
    non-empty slug."""
    for prefix in ("orch/", "quick/"):
        if name.startswith(prefix):
            issue, dash, slug = name[len(prefix):].partition("-")
            if dash and slug and plain_number(issue):
                return issue
            return None
    return None


def branch_record_key(branch: str, field: str) -> str:
    """The git config key recording <field> of <branch>'s record:
    branch.<branch>.orchestrator-<field>, the field's underscores as
    hyphens. A field the record does not have raises TypeError."""
    if field not in _FIELDS:
        raise TypeError("a branch record has no field %s" % field)
    return "branch.%s.orchestrator-%s" % (branch, field.replace("_", "-"))


class BranchRecords(NamedTuple):
    """Every plugin-made branch's record keys as one config read answered
    them, <entries>; of() gives one branch's BranchRecord from them."""
    entries: Mapping[str, str]

    def of(self, branch: str) -> BranchRecord:
        """<branch>'s record: each value with its ASCII whitespace trimmed -
        any other can be part of a branch name - a blank one read as none,
        retired only for the value true."""
        def recorded(field: str) -> Optional[str]:
            value = trim(self.entries.get(branch_record_key(branch, field), ""))
            return value or None

        return BranchRecord(branch, base=recorded("base"), base_sha=recorded("base_sha"),
                            replaced_tip=recorded("replaced_tip"),
                            pushed_tip=recorded("pushed_tip"), pr=recorded("pr"), ticket_parent=recorded("ticket_parent"),
                            retired=recorded("retired") == "true")


def branch_records(git) -> BranchRecords:
    """Every plugin-made branch's record, read through the git adapter <git>
    in one local-scope config read. Dies with `cannot read local git config`
    where git cannot read the local config (config_scope_read_or_die), so
    it never reads as no records."""
    return BranchRecords(config_scope_read_or_die(git, "local", _RECORD_KEYS))


def branch_record(git, branch: str) -> BranchRecord:
    """<branch>'s record, picked from branch_records' one read through the
    git adapter <git>, dying as it does, so it never reads as an empty
    record."""
    return branch_records(git).of(branch)


def branch_record_set(git, branch: str, **fields) -> Optional[GitFailure]:
    """Writes the given <fields> of <branch>'s record at local scope through
    the git adapter <git>, in the record's field order - base before base
    SHA: None when every field wrote, else the first failed write's git
    status and stderr, the fields before it left written and those after it
    unwritten. With no fields given it writes nothing and returns None.
    retired=True writes true; every other field takes a string. An unknown
    field, retired given anything but True, or another field given None or
    a non-string raises TypeError before any field is written: the record
    has no unset."""
    unknown = sorted(set(fields) - set(_FIELDS))
    if unknown:
        raise TypeError("a branch record has no field %s" % ", ".join(unknown))
    values = [(field, _written(field, fields[field])) for field in _FIELDS if field in fields]
    for field, value in values:
        failure = git.config_set("local", branch_record_key(branch, field), value)
        if failure is not None:
            return failure
    return None


def _written(field: str, value: object) -> str:
    """The config value <field> given <value> is written as, raising
    TypeError for a value the field cannot hold."""
    if field == "retired":
        if value is not True:
            raise TypeError("a branch record's retired is written only as True, not %r"
                            % (value,))
        return "true"
    if not isinstance(value, str):
        raise TypeError("a branch record's %s takes a string, not %r" % (field, value))
    return value
