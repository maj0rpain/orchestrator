"""orch.sh's slug noun (ADR-0067), a bare global command, and the one
normalisation a slug gets (normalize_slug), which init and side-checkout name
a flow with, exposed so a skill names a branch or flow with it rather than
restating the algorithm as prose.

run(argv, context) takes the arguments after `slug`, as orch.sh hands them
on, and the run's context, which it ignores, and returns the exit code; every error dies through orch.common.die, exit 1. It
keeps the bash noun's usage line, stdout and `orch:` messages: arguments after
the text are ignored, as bash ignored them.
"""
from __future__ import annotations

import re

from orch.common import die

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import List

    from orch.cli import RunContext

# bash's tr '[:upper:]' '[:lower:]', which lowercases ASCII letters alone.
_ASCII_LOWER = str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz")
# A run of anything but a slug's characters, one hyphen in a slug.
_SLUG_SEPARATORS = re.compile(r"[^a-z0-9]+")


def normalize_slug(text: str) -> str:
    """The one normalisation a slug gets, as bash's normalize_slug made it,
    its bash copy gone: ASCII letters lowercased, each run of anything but a-z and 0-9 one
    hyphen, hyphens trimmed. Like bash's sed it reads <text> a line at a time,
    so a newline survives, and trailing newlines go as $(...) drops them. Dies
    when nothing survives."""
    lines = [_SLUG_SEPARATORS.sub("-", line.translate(_ASCII_LOWER)).strip("-")
             for line in text.split("\n")]
    slug = "\n".join(lines).rstrip("\n")
    if not slug:
        die("slug is empty after normalisation")
    return slug


def run(argv: List[str], context: RunContext) -> int:
    """`orch.sh slug <text>`: prints the text's slug, one line, whatever
    <context> holds."""
    text = argv[0] if argv else ""
    if not text:
        die("usage: orch.sh slug <text>")
    print(normalize_slug(text))
    return 0
