"""orch.space_class's SPACE_CLASS, compiled as a regex: the class matches
bash's [:space:] characters and no other ASCII character."""
from __future__ import annotations

import re

import pytest

from conftest import ASCII_SPACE
from orch.space_class import SPACE_CLASS


# Every ASCII character, each a case named by its code.
ASCII = [pytest.param(chr(code), id="%#04x" % code) for code in range(128)]


@pytest.mark.parametrize("char", ASCII)
def test_space_class_matches_an_ascii_character_only_when_it_is_whitespace(char):
    assert bool(re.fullmatch(SPACE_CLASS, char)) == (char in ASCII_SPACE)
