"""orch.plugin_manifest's version read, on manifests under tmp_path."""
from __future__ import annotations

import pytest

from orch.plugin_manifest import plugin_version


@pytest.mark.parametrize("manifest, version", [
    (None, ""),
    ('{\n  "version" :  "2.0.0", "x": 1\n}\n', "2.0.0"),
], ids=["no-manifest", "spaced"])
def test_plugin_version_reads_the_manifest_s_version_line(tmp_path, manifest, version):
    if manifest is not None:
        (tmp_path / ".claude-plugin").mkdir()
        (tmp_path / ".claude-plugin" / "plugin.json").write_text(manifest)

    assert plugin_version(str(tmp_path)) == version
