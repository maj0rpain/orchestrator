"""The plugin manifest's version, read from .claude-plugin/plugin.json under
a plugin root: the one autopilot-up bakes into an image, and the one a tick
names in its status file."""
from __future__ import annotations

import os
import re

from orch.common import read_raw
from orch.space_class import SPACE_CLASS

# The manifest's version line, and the value autopilot-up.sh's sed took from
# it; a version line not of that shape is read whole, as the sed printed it.
VERSION_LINE = re.compile("^%s*\"version\"" % SPACE_CLASS)
VERSION_VALUE = re.compile("^%s*\"version\"%s*:%s*\"([^\"]*)\".*"
                           % (SPACE_CLASS, SPACE_CLASS, SPACE_CLASS))


def plugin_version(root: str) -> str:
    """The version the plugin manifest under <root> names; "" when it names
    none or cannot be read."""
    text = read_raw(os.path.join(root, ".claude-plugin", "plugin.json")) or ""
    for line in text.split("\n"):
        if VERSION_LINE.match(line):
            return VERSION_VALUE.sub(r"\1", line, count=1)
    return ""
