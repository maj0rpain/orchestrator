"""The ASCII whitespace set bash's [:space:] names (orch.common's SPACE) as
one regex character class (SPACE_CLASS), for the modules that build a regex
over it. Derived from SPACE, so the two cannot drift apart.

Loaded only where a regex is built: the hooks' core imports it inside its
entry-pattern builder, beside the `re` it defers there, so a hook call that
builds no pattern loads neither.
"""
from __future__ import annotations

import re

from orch.common import SPACE

# SPACE's characters, each regex-escaped, inside one bracket class.
SPACE_CLASS = "[%s]" % re.escape(SPACE)
