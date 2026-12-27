"""The repo pin's reading of an origin URL, and the ssh lookup an SSH form's
host goes through."""
from __future__ import annotations

import pytest

from conftest import CountingGit, fixture_ssh
from orch.git_fake import FakeGit
from orch.repo import RepoPin, repo_from_url, ssh_host


def identity(host):
    return host


@pytest.mark.parametrize("url, name", [
    ("https://github.com/fork/widgets.git", "fork/widgets"),
    ("https://github.com/fork/widgets/", "fork/widgets"),
    ("http://GitHub.com/fork/widgets", "fork/widgets"),
    ("git://github.com/fork/widgets.git", "fork/widgets"),
    ("https://user@ghe.example.com/fork/widgets.git", "ghe.example.com/fork/widgets"),
    ("git@github.com:fork/widgets.git", "fork/widgets"),
    ("ssh://git@ssh.github.com:443/fork/widgets.git", "fork/widgets"),
    ("git@GHE.Example.com:fork/widgets.git", "ghe.example.com/fork/widgets"),
    ("/srv/git/widgets.git", None),
    ("file:///srv/git/fork/widgets.git", None),
    ("https://github.com/a/fork/widgets", None),
    ("-oProxyCommand=x:fork/widgets", None),
    ("git@:fork/widgets", None),
    ("https://github.com", None),
    ("https://github.com/o/r?access_token=XYZ", None),
    ("https://github.com/o/r.git?access_token=XYZ", None),
    ("https://github.com/o/r#readme", None),
    ("https://github.com/o/r%20x", None),
    ("git@github.com:o/r?access_token=XYZ", None),
    ("https://github.com?token=x/o/r", None),
    ("https://github.com:443?token=x/o/r", None),
    ("https://github.com?t=x@github.com/o/r", None),
    ("https://github.com#t=x@github.com/o/r", None),
    ("https://x%y.github.com/o/r", None),
    ("git@my+work:o/r", None),
])
def test_an_origin_url_reads_as_its_repo_name(url, name):
    assert repo_from_url(url, identity) == name


def test_an_ssh_form_s_host_is_translated_and_a_plain_one_is_not():
    asked = []

    def alias(host):
        asked.append(host)
        return "ghe.example.com"

    assert repo_from_url("git@work:fork/widgets.git", alias) == "ghe.example.com/fork/widgets"
    assert repo_from_url("https://work/fork/widgets.git", alias) == "work/fork/widgets"
    assert repo_from_url("https://GitHub.com/fork/widgets", alias) == "fork/widgets"
    for unsafe in ("../mirror:old/repo", "-oProxyCommand=x:fork/widgets",
                   "ssh://git@-oProxyCommand=x/fork/widgets",
                   "git@work:o/r?t=x", "ssh://git@work/o/r#readme",
                   "ssh://git@work?t=x/o/r", "ssh://git@work:22#t=x/o/r"):
        assert repo_from_url(unsafe, alias) is None
    assert asked == ["work"]


def test_an_ssh_alias_may_hold_any_character_but_the_lookup_s_answer_may_not():
    assert repo_from_url("git@my+work:o/r", lambda _: "github.com") == "o/r"
    for answer in ("ghe?t=x", "x%y.github.com"):
        assert repo_from_url("git@work:o/r", lambda _: answer) is None


def test_a_preset_gh_repo_wins_over_origin_and_pins_its_own_host():
    origin = FakeGit({"origin": "https://github.com/fork/widgets.git"})

    assert RepoPin({"GH_REPO": "ghe.example.com/o/r"}, origin).gh_env() == {
        "GH_REPO": "ghe.example.com/o/r", "GH_HOST": "ghe.example.com"}
    assert RepoPin({"GH_REPO": ""}, origin).gh_env() == {
        "GH_REPO": "fork/widgets", "GH_HOST": "github.com"}
    assert RepoPin({}, FakeGit()).gh_env() is None


def test_the_pin_reads_origin_once_across_its_resolve_and_a_later_origin_url_read():
    git = CountingGit(FakeGit({"origin": "https://github.com/fork/widgets.git"}))
    pin = RepoPin({}, git)

    assert (pin.resolve().name, pin.origin_url()) == (
        "fork/widgets", "https://github.com/fork/widgets.git")
    assert git.by_method["origin_url"] == 1


def test_ssh_host_reads_the_hostname_ssh_resolves(tmp_path, monkeypatch):
    fixture_ssh(tmp_path, monkeypatch,
                '[ "$1 $2 $3" = "-G -- work" ] || exit 9\n'
                'printf "user git\\nhostname ghe.example.com\\nhostname other\\n"\n')

    assert ssh_host("work") == "ghe.example.com"


@pytest.mark.parametrize("script", ["exit 255\n", 'echo "user git"\n', 'echo "hostname "\n'],
                         ids=["fails", "no-hostname", "empty-hostname"])
def test_ssh_host_keeps_the_host_as_written_where_ssh_gives_none(tmp_path, monkeypatch, script):
    fixture_ssh(tmp_path, monkeypatch, script)

    assert ssh_host("work") == "work"


def test_ssh_host_keeps_the_host_as_written_without_ssh(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path))

    assert ssh_host("work") == "work"
