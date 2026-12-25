"""A file locked for a process's life, a concept module with no noun and a
leaf over the standard library: the exclusive flock the watch lock
(orch.liveness) and an add's record (orch.side_checkout) are held by, taken
without waiting and always on the file still at its path. The kernel drops a
dead holder's lock, and Python opens the file non-inheritable, so no process
the holder starts keeps it."""
from __future__ import annotations

import fcntl
import os
from typing import BinaryIO, NamedTuple, Optional


class LockTry(NamedTuple):
    """One try at a file's lock: the <file>, open, for the caller to close -
    which drops the lock where it was taken; whether this try <made> it; and
    <refused>, None where the lock was taken, else the flock's error, a
    BlockingIOError while another holds it."""

    file: BinaryIO
    made: bool
    refused: Optional[OSError]


def file_lock_try(path: str, make: bool) -> Optional[LockTry]:
    """Tries the lock on the file at <path>, made when absent and <make>;
    None when absent and not <make>. A symlink to nothing is no absent file:
    it cannot be opened, whatever <make>. A file removed between the open and the
    lock is closed and the try starts over, so a lock taken is on the file
    still at <path>. The file is opened to append, unbuffered, so a write
    that fails leaves nothing for the close to write again. Raises the
    OSError of a file that cannot be opened or made."""
    while True:
        try:
            made, file = False, _opened(path, 0)
        except FileNotFoundError:
            # The exclusive open below would find the link there each time
            # round, and the open above its target gone.
            if os.path.islink(path):
                raise
            if not make:
                return None
            try:
                made, file = True, _opened(path, os.O_CREAT | os.O_EXCL)
            except FileExistsError:
                continue
        try:
            fcntl.flock(file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as refused:
            return LockTry(file, made, refused)
        if _still_at(file, path):
            return LockTry(file, made, None)
        file.close()


def _opened(path: str, creating: int) -> BinaryIO:
    """The file at <path> open to read and append, made only as the open
    flags <creating> say."""
    return open(path, "a+b", buffering=0,
                opener=lambda name, flags: os.open(name, flags & ~os.O_CREAT | creating, 0o666))


def _still_at(file: BinaryIO, path: str) -> bool:
    """Whether the open <file> is still the file at <path>."""
    try:
        return os.path.samestat(os.fstat(file.fileno()), os.stat(path))
    except OSError:
        return False
