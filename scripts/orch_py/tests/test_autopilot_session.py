"""The Autopilot session module's Limit pause value, one per kind: the
GitHub pause and each early GitHub pool's cut a reset more than an hour ahead
to an hour on, as they record it and as they read it, and the usage pause
does neither. Every kind keeps a later reset already recorded, and notes a
failed extend in the session log and on stderr. Met through each kind's
constructor on a main checkout under tmp_path, the clock handed in."""
from __future__ import annotations

import errno
import os

import pytest

from orch.autopilot_session import early_pause, github_pause, usage_pause

from conftest import NOW, iso, refuse

# Each kind's constructor, by the name of its file under the main checkout's
# autopilot folder.
KINDS = {
    "github-limit": github_pause,
    "github-early-core": lambda main: early_pause(main, "core"),
    "github-early-graphql": lambda main: early_pause(main, "graphql"),
    "limit": usage_pause,
}
CAPPED = ("github-limit", "github-early-core", "github-early-graphql")
EVERY = pytest.mark.parametrize("name", list(KINDS))


def file_of(main, name):
    """The pause file <name> under the main checkout <main>."""
    return main / ".orchestrator" / "autopilot" / name


def recorded(main, name, text):
    """The pause file <name> under <main>, written with <text>."""
    path = file_of(main, name)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def pause(main, name):
    """The Limit pause of kind <name> under <main>."""
    return KINDS[name](str(main))


def refuse_replace_onto(monkeypatch, target):
    """os.replace made to fail with EACCES onto <target> alone, so no
    rewrite of that file lands."""
    real = os.replace

    def refused(source, destination, *args, **kwargs):
        if os.fspath(destination) == os.fspath(target):
            raise PermissionError(errno.EACCES, "Permission denied", destination)
        return real(source, destination, *args, **kwargs)

    monkeypatch.setattr(os, "replace", refused)


# --- put --------------------------------------------------------------------------


@pytest.mark.parametrize("name", CAPPED)
def test_a_github_or_early_pause_records_a_far_off_reset_as_an_hour_on(main, name):
    assert pause(main, name).put(int(NOW) + 7200, NOW) is True

    assert file_of(main, name).read_text() == iso(NOW + 3600) + "\n"


def test_the_usage_pause_records_a_far_off_reset_as_named(main):
    assert pause(main, "limit").put(int(NOW) + 7200, NOW) is True

    assert file_of(main, "limit").read_text() == iso(NOW + 7200) + "\n"


@EVERY
def test_put_keeps_a_later_reset_already_recorded(main, name):
    recorded(main, name, iso(NOW + 3000) + "\n")

    assert pause(main, name).put(int(NOW) + 600, NOW) is True

    assert file_of(main, name).read_text() == iso(NOW + 3000) + "\n"


@EVERY
@pytest.mark.parametrize("text", ["2027-01-15T08:10:00Z\n", "soon\n"],
                         ids=["earlier", "unreadable"])
def test_put_replaces_an_earlier_or_unreadable_reset(main, name, text):
    recorded(main, name, text)

    assert pause(main, name).put(int(NOW) + 600, NOW) is True

    assert file_of(main, name).read_text() == iso(NOW + 600) + "\n"


@EVERY
def test_put_answers_false_on_a_file_it_cannot_write(main, name):
    file_of(main, name).mkdir(parents=True)

    assert pause(main, name).put(int(NOW) + 600, NOW) is False


# --- held -------------------------------------------------------------------------


@pytest.mark.parametrize("name", CAPPED)
def test_a_github_or_early_pause_read_cuts_a_far_off_reset_to_an_hour_warned(
        main, name, capsys):
    recorded(main, name, iso(NOW + 7200) + "\n")

    assert pause(main, name).held(NOW) == iso(NOW + 3600)

    assert file_of(main, name).read_text() == iso(NOW + 3600) + "\n"
    assert capsys.readouterr().err == (
        "orch: the GitHub pause until %s is more than an hour away, which no GitHub limit"
        " names; it is cut to %s\n" % (iso(NOW + 7200), iso(NOW + 3600)))


def test_the_usage_pause_read_holds_a_far_off_reset_as_recorded(main, capsys):
    recorded(main, "limit", iso(NOW + 7200) + "\n")

    assert pause(main, "limit").held(NOW) == iso(NOW + 7200)

    assert file_of(main, "limit").read_text() == iso(NOW + 7200) + "\n"
    assert capsys.readouterr().err == ""


@pytest.mark.parametrize("name", CAPPED)
def test_a_cut_that_cannot_be_rewritten_still_holds_until_the_cut_time(
        main, name, monkeypatch):
    path = recorded(main, name, iso(NOW + 7200) + "\n")
    refuse_replace_onto(monkeypatch, path)

    assert pause(main, name).held(NOW) == iso(NOW + 3600)

    assert path.read_text() == iso(NOW + 7200) + "\n"


@EVERY
def test_a_passed_pause_whose_file_cannot_be_removed_holds_nothing(main, name, monkeypatch):
    path = recorded(main, name, iso(NOW - 60) + "\n")
    refuse(monkeypatch, "remove", path)

    assert pause(main, name).held(NOW) is None


# --- cap --------------------------------------------------------------------------


def test_a_github_pause_names_a_far_off_reset_as_an_hour_on(main):
    assert pause(main, "github-limit").cap(int(NOW) + 7200, NOW) == int(NOW) + 3600


def test_the_usage_pause_names_a_far_off_reset_as_given(main):
    assert pause(main, "limit").cap(int(NOW) + 7200, NOW) == int(NOW) + 7200


# --- extend -----------------------------------------------------------------------


@pytest.mark.parametrize("name, note", [
    ("github-limit", "autopilot run: could not write the GitHub limit file %s"),
    ("limit", "autopilot run: could not write the limit file %s"),
], ids=["github", "usage"])
def test_a_failed_extend_is_noted_in_the_log_and_on_stderr(main, tmp_path, capsys, name, note):
    path = file_of(main, name)
    path.mkdir(parents=True)
    log = tmp_path / "session.log"

    pause(main, name).extend(int(NOW) + 600, NOW, str(log))

    assert (log.read_text(), capsys.readouterr().err) == (
        note % path + "\n", "orch: " + note % path + "\n")
