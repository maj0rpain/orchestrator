"""orch.space_class's SPACE_CLASS, compiled as a regex: the class matches
bash's [:space:] characters and no other ASCII character."""
from __future__ import annotations

import re

from conftest import ASCII_SPACE
from orch.space_class import SPACE_CLASS


def test_space_class_matches_exactly_the_ascii_whitespace_characters():
    matched = {char for char in map(chr, range(128))
               if re.fullmatch(SPACE_CLASS, char)}
    assert matched == set(ASCII_SPACE)
