"""The breakdown save point's one owner: a concept module with no noun, the
record a spec phase keeps of its approved ticket breakdown so a `breakdown
publish` that died mid-publish finishes it on restart. The breakdown noun
(orch/breakdown.py) reads and writes it, and the ticket noun's `ticket
retire` (orch/ticket.py) removes it, both through here alone. It is a leaf:
inside the orch package it imports only orch.common's primitives, never the
breakdown or the ticket module, and it runs no GitHub call.

The save point is .orchestrator/breakdown/<parent>/: draft.md, the approved
draft; numbers, one `<k> <number> created|linked` line per ticket, the last
line for <k> winning; and published, the marker written last - the layout
the bash noun wrote, so a save point it left mid-publish is finished here.
It says only what its files record: published when the published marker
exists, partial when a saved draft exists, and nothing otherwise. Whether the
issue still has the breakdown the marker records is the breakdown noun's to
check on GitHub.

The numbers file's positions are read in canonical form (canonical_number)
when they are plain numbers, so a record an older version wrote as 01 is
found for position 1; a position field that is not a plain number is kept as
written and matches no draft position.

A save point file that exists but cannot be read dies `could not read
<path>`, so a rerun never takes an unreadable record for none and creates a
ticket twice. Bash read an unreadable numbers file as empty, and refused an
unreadable draft as malformed, with awk's error. The numbers file dies through
orch.common's read_or_die; draft.md is read with read_existing_or_die after
its existence check, so one gone after that check is refused as an unreadable
one is, as it was in bash.

Standard library only, Python 3.9+ (ADR-0067).
"""
from __future__ import annotations

import enum
import os
from typing import List, Optional, Tuple

from orch.common import (ORCH_DIR_NAME, canonical_number, die, file_write_atomic, lines_of,
                         mkdir_p_or_die, plain_number, read_existing_or_die, read_or_die,
                         read_words, rm_rf_or_die, text_file_append, text_file_write)

# The save point's files: the approved draft, the numbers records and the
# published marker, written last.
DRAFT = "draft.md"
NUMBERS = "numbers"
PUBLISHED = "published"


class SavePointState(enum.Enum):
    """What a save point says, as BreakdownSavePoint.state answers it: each
    member's value is the word that names the state."""

    PUBLISHED = "published"
    PARTIAL = "partial"


def _position(field: str) -> str:
    """A numbers line's position field: in canonical form when it is a plain
    number, else as written, matching no draft position."""
    return canonical_number(field) if plain_number(field) else field


class BreakdownSavePoint:
    """Spec issue <parent>'s breakdown save point under the checkout at
    <root>: its draft, its numbers records, its published marker, the state
    they say and its removal. Messages name a file as `<directory>/<name>`."""

    def __init__(self, root: str, parent: str) -> None:
        self.parent = parent
        self.directory = "%s/%s/breakdown/%s" % (root, ORCH_DIR_NAME, parent)

    def _path(self, name: str) -> str:
        """The save point file <name>'s path, `<directory>/<name>`."""
        return "%s/%s" % (self.directory, name)

    def draft(self) -> Optional[str]:
        """The saved draft's text, None when draft.md is not a file. After
        that check it is read with read_existing_or_die, which dies `could not
        read <directory>/draft.md` when it cannot be read - one gone after its
        check included, never taken for no saved draft."""
        if not os.path.isfile(self._path(DRAFT)):
            return None
        return read_existing_or_die(self._path(DRAFT))

    def save_draft(self, text: str) -> None:
        """The given draft's <text> saved as draft.md, the directory made
        first, written atomically (file_write_atomic)."""
        mkdir_p_or_die(self.directory, "could not create " + self.directory)
        if not file_write_atomic(self._path(DRAFT), text, make_directory=False):
            die("could not save the breakdown draft to " + self._path(DRAFT))

    def _records(self, code: int = 1) -> List[Tuple[str, str, str]]:
        """Each numbers line's position, number and status, in file order;
        none when the file is missing. Dies with <code> when it exists but
        cannot be read (read_or_die)."""
        records = []
        for line in lines_of(read_or_die(self._path(NUMBERS), code)):
            field, n, status = read_words(line, 3)
            records.append((_position(field), n, status))
        return records

    def number(self, k: str) -> Tuple[str, str]:
        """The number and status of the last numbers line for position <k>,
        both "" when there is none or the file is missing. Read afresh at
        each call: a ticket's publish appends to it mid-loop."""
        found = ("", "")
        for position, n, status in self._records():
            if position == k:
                found = (n, status)
        return found

    def record(self, k: str, n: str, status: str) -> None:
        """One `<k> <n> <status>` line appended to the numbers file; a failed
        write dies."""
        numbers = self._path(NUMBERS)
        text_file_append(numbers, "%s %s %s" % (k, n, status),
                         "could not write ticket #%s's %s record to %s" % (n, status, numbers))

    def first_numbers(self, code: int = 1) -> List[str]:
        """The first number recorded for each position, in the order the
        positions first appear in the numbers file, as bash's
        `awk '!seen[$1]++ { print $2 }'` prints them. A numbers file that
        cannot be read dies with <code>."""
        seen = set()
        out = []
        for position, n, _ in self._records(code):
            if position not in seen:
                seen.add(position)
                out.append(n)
        return out

    def mark_published(self) -> None:
        """The published marker written, the save point's last write; a
        failed write dies."""
        text_file_write(self._path(PUBLISHED), "",
                        "could not write the published marker " + self._path(PUBLISHED))

    def state(self) -> Optional[SavePointState]:
        """What the save point says: SavePointState.PUBLISHED when the
        published marker exists - that it was written, never that the
        breakdown is still there - else SavePointState.PARTIAL when a saved
        draft exists, else None - it says nothing."""
        if os.path.isfile(self._path(PUBLISHED)):
            return SavePointState.PUBLISHED
        if os.path.isfile(self._path(DRAFT)):
            return SavePointState.PARTIAL
        return None

    def remove(self) -> None:
        """The save point removed, nothing done when there is none; dies
        when it cannot be."""
        rm_rf_or_die(self.directory, "could not remove the breakdown save point of #" + self.parent)
