"""The Clone record module, a concept module with no noun: how a record the watcher
keeps of its clone, a file in the clone's autopilot directory, is named, read, dated
and written.

A record that is lost or unreadable, or whose epoch is no epoch or still to come, holds
nothing, and one that cannot be written is warned of: none of them ends a tick. The
module that keeps a record says what it holds and what losing it costs.
"""
from __future__ import annotations

import re
from typing import Optional
from urllib.parse import quote

from orch.autopilot_session import autopilot_dir
from orch.common import file_write_atomic, read_text, warn

# An epoch as a record's text spells it. Twelve digits at most: a longer number is no
# epoch, and int may refuse it.
EPOCH_TEXT = re.compile(r"[0-9]{1,12}")


def epoch_holds(epoch: int, at: int) -> bool:
    """Whether <epoch>, one a record gives, holds as read at the epoch <at>: it is
    above zero and not still to come."""
    return 0 < epoch <= at


def epoch_in(text: str, at: int) -> Optional[int]:
    """The epoch that <text> spells, None where it spells none or one that does not
    hold at the epoch <at>."""
    if EPOCH_TEXT.fullmatch(text) is None:
        return None
    epoch = int(text)
    return epoch if epoch_holds(epoch, at) else None


class CloneRecord:
    """A record of the clone of the main checkout <main>, which a message calls
    <words>: the file <name>, percent-encoded, in <folder> of the autopilot
    directory, or in that directory itself where <folder> is ""."""

    def __init__(self, main: str, words: str, name: str, folder: str = "") -> None:
        directory = autopilot_dir(main)
        if folder:
            directory = "%s/%s" % (directory, folder)
        self.words = words
        self.path = "%s/%s" % (directory, quote(name, safe=""))

    def text(self) -> str:
        """The record's text without its trailing newlines, "" where it cannot be
        read."""
        return read_text(self.path) or ""

    def write(self, text: str, follows: str) -> bool:
        """Writes <text> as the record. Whether it succeeded: where it did not, the
        record is as it was, and a warning ends in <follows>, what that costs."""
        if file_write_atomic(self.path, text):
            return True
        warn("could not write the %s %s: %s" % (self.words, self.path, follows))
        return False


class EpochRecord(CloneRecord):
    """A record that holds one epoch."""

    def since(self, at: int) -> Optional[int]:
        """The epoch the record holds, as read at the epoch <at>; None where it holds
        none."""
        return epoch_in(self.text(), at)

    def start(self, at: int, follows: str) -> bool:
        """Records the epoch <at>. Whether it succeeded, warned of as write does."""
        return self.write("%d\n" % at, follows)
