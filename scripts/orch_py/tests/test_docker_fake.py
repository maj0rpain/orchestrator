"""The docker adapter's fake on its on-disk store: DockerStore, the seeder,
drops a canned file that is not there without a word, and raises when one
there cannot be removed, as the gh fake's FakeStore does."""
from __future__ import annotations

import os

import pytest

from orch.docker_fake import DockerStore, FakeDocker


@pytest.mark.parametrize("canned, drop", [
    ("info", lambda store: store.info_fails()),
    ("img.example_app_latest", lambda store: store.image("example/app:latest", None)),
    ("img-after.example_app_latest",
     lambda store: store.image_after("example/app:latest", None)),
    ("calls", lambda store: store.calls_clear()),
], ids=["info_fails", "image", "image_after", "calls_clear"])
def test_a_seeder_that_cannot_drop_its_canned_file_raises(tmp_path, canned, drop):
    store = DockerStore(str(tmp_path))
    os.makedirs(os.path.join(str(tmp_path), canned))

    with pytest.raises(IsADirectoryError):
        drop(store)


def test_info_fails_on_a_fresh_store_makes_docker_info_fail(tmp_path):
    DockerStore(str(tmp_path)).info_fails()

    assert FakeDocker(str(tmp_path)).engine({}) is None
