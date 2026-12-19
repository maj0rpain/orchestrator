"""The temporary text file a text is checked from where its check reads a
file (temp_text_file): made, written, and removed on exit. Its one caller is
the autopilot tick's minimal plan comment, validated from the file before it
is posted; a body bound for gh goes to the gh adapter as text, never through
a file."""
from __future__ import annotations

import contextlib
import os
import tempfile

from orch.common import die, text_file_write

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Callable, Iterator, Tuple


@contextlib.contextmanager
def temp_text_file(
    text: str,
    unmade: str,
    unwritten: str,
    mkstemp: Callable[[], Tuple[int, str]] = tempfile.mkstemp,
) -> Iterator[str]:
    """Yields the path of a temporary file, made by <mkstemp>, holding
    <text> as UTF-8 - surrogateescape, so bytes read that way come back as
    they were - and removes it on exit, a death included. Dies with <unmade>
    when the file cannot be made, and with <unwritten> when it cannot be
    written. The removal is unguarded: a file already gone raises its
    OSError."""
    try:
        fd, path = mkstemp()
    except OSError:
        die(unmade)
    try:
        text_file_write(fd, text, unwritten)
        yield path
    finally:
        os.remove(path)
