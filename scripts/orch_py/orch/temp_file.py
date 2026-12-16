"""The temporary text file a body is handed to gh from (temp_text_file): made,
written, and removed on exit."""
from __future__ import annotations

import contextlib
import os
import tempfile

from orch.common import die, text_file_write

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Callable, Iterator, Optional, Tuple


@contextlib.contextmanager
def temp_text_file(
    text: str,
    unmade: str,
    unwritten: str,
    mkstemp: Optional[Callable[[], Tuple[int, str]]] = None,
) -> Iterator[str]:
    """Yields the path of a temporary file, made by <mkstemp>, holding
    <text> as UTF-8 - surrogateescape, so bytes read that way come back as
    they were - and removes it on exit, a death included. Dies with <unmade>
    when the file cannot be made, and with <unwritten> when it cannot be
    written. The removal is unguarded: a file already gone raises its
    OSError."""
    try:
        fd, path = (mkstemp or tempfile.mkstemp)()
    except OSError:
        die(unmade)
    try:
        text_file_write(fd, text, unwritten)
        yield path
    finally:
        os.remove(path)
