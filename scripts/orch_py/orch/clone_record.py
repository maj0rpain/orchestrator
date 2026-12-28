"""The Clone record module, a concept module with no noun: how a record the watcher
keeps of its clone, a file in the clone's autopilot directory, is named, read, dated,
written, removed and listed.

A record that is lost or unreadable, whose epoch is no epoch or still to come, or whose
JSON value its module cannot take, holds nothing, and one that cannot be written,
removed or listed is warned of: none of them ends a tick. The module that keeps a record
says what it holds and what losing it costs.
"""
from __future__ import annotations

import json
import os
import re
from typing import Any, Callable, Generic, List, Optional, TypeVar
from urllib.parse import quote, unquote

from orch.autopilot_session import autopilot_dir
from orch.common import file_write_atomic, json_int, read_text, rm_f_or_raise, warn

# What the decoder of a JSON record makes of the value it holds.
T = TypeVar("T")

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


def _folder_path(main: str, folder: str) -> str:
    """Where the records in <folder> of the autopilot directory of the main checkout
    <main> are kept: that directory itself where <folder> is ""."""
    directory = autopilot_dir(main)
    return "%s/%s" % (directory, folder) if folder else directory


def record_names(main: str, words: str, folder: str) -> List[str]:
    """The names of the records in <folder> of the autopilot directory of the main
    checkout <main>, sorted, each of which a message calls <words>: the names that a
    CloneRecord in that folder takes, not the percent-encoded names of the files.
    No name where there is no such folder, or, warned of, where it cannot be listed."""
    directory = _folder_path(main, folder)
    try:
        return sorted(unquote(name) for name in os.listdir(directory))
    except FileNotFoundError:
        return []
    except OSError as failed:
        warn("could not list the %ss in %s: %s - the next tick tries again"
             % (words, directory, failed.strerror))
        return []


class CloneRecord:
    """A record of the clone of the main checkout <main>, which a message calls
    <words>: the file <name>, percent-encoded, in <folder> of the autopilot
    directory, or in that directory itself where <folder> is ""."""

    def __init__(self, main: str, words: str, name: str, folder: str = "") -> None:
        self.words = words
        self.path = "%s/%s" % (_folder_path(main, folder), quote(name, safe=""))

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

    def remove(self, follows: str = "") -> bool:
        """Removes the record. Whether it is gone, one that was not there among them:
        where it is not, a warning gives the reason and ends in <follows>."""
        try:
            rm_f_or_raise(self.path)
        except OSError as failed:
            warn("could not remove the %s %s: %s%s"
                 % (self.words, self.path, failed.strerror, follows))
            return False
        return True


class EpochRecord(CloneRecord):
    """A record that holds one epoch."""

    def since(self, at: int) -> Optional[int]:
        """The epoch the record holds, as read at the epoch <at>; None where it holds
        none."""
        return epoch_in(self.text(), at)

    def start(self, at: int, follows: str) -> bool:
        """Records the epoch <at>. Whether it succeeded, warned of as write does."""
        return self.write("%d\n" % at, follows)


class JsonRecord(CloneRecord, Generic[T]):
    """A record that holds one JSON value on one line, its integers read as json_int
    reads them, which <decode> turns into what its module takes it for. A value that is
    not one, <decode> refuses with a ValueError, TypeError, AttributeError or
    LookupError."""

    def __init__(self, main: str, words: str, name: str, decode: Callable[[Any], T],
                 folder: str = "") -> None:
        super().__init__(main, words, name, folder)
        self.decode = decode

    def read(self) -> Optional[T]:
        """What the record holds; None, silently, where it holds nothing."""
        try:
            return self.decode(json.loads(self.text(), parse_int=json_int))
        except (ValueError, RecursionError, TypeError, AttributeError, LookupError):
            # A text nested too deep is a RecursionError.
            return None

    def keep(self, value: Any, follows: str) -> bool:
        """Records <value>, which JSON can hold. Whether it succeeded, warned of as
        write does."""
        return self.write(json.dumps(value) + "\n", follows)
