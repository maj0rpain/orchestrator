"""Tests of adapter_of's maker: lazy and memoised, one gh adapter per
command, a handed-in adapter answered as it is (#5087)."""
from __future__ import annotations

from orch import gh as gh_module
from orch.gh import adapter_of
from orch.gh_fake import FakeGh


def counted_adapters(monkeypatch):
    """The adapters the gh module's constructor makes from now on, each
    appended as it is made."""
    made = []
    real = gh_module.adapter

    def counting(*args, **kwargs):
        made.append(real(*args, **kwargs))
        return made[-1]

    monkeypatch.setattr(gh_module, "adapter", counting)
    return made


def test_every_maker_call_answers_one_adapter_carrying_its_limit_settings(store):
    gh_of = adapter_of(None, {"ORCH_GH_FAKE_STORE": str(store)})

    first = gh_of()
    first.limits.no_wait = True
    second = gh_of()

    assert (second is first, second.limits.no_wait) == (True, True)


def test_a_maker_makes_no_adapter_until_called_and_one_however_often_called(
        store, monkeypatch):
    made = counted_adapters(monkeypatch)
    gh_of = adapter_of(None, {"ORCH_GH_FAKE_STORE": str(store)})
    assert made == []

    gh_of()
    gh_of()

    assert len(made) == 1


def test_a_maker_answers_the_handed_in_adapter_and_makes_none(store, monkeypatch):
    made = counted_adapters(monkeypatch)
    handed = FakeGh(str(store), {}, sleep=lambda _: None)
    gh_of = adapter_of(handed, {"ORCH_GH_FAKE_STORE": str(store)})

    assert (gh_of() is handed, gh_of() is handed, made) == (True, True, [])
