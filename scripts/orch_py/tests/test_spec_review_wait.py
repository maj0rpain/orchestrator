"""The spec-review noun's wait verb, run in-process against FakeGit and a
FakeClock - its sleep advancing its clock, so no test sleeps - with the
round directory and the orchestrator directory's wait/ folder under
tmp_path, each call checked by its stdout, its exit code, its `orch:` lines
and the stored total it leaves - as the bash spec-review wait answered, but
for the round token, which bash's wait never read: the total it keys and the
refusal when it cannot be read."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from orch import wait
from conftest import FakeClock, flow_state, orch_spec, orch_spec_review, unreadable

FAST = {"ORCH_SPEC_REVIEW_WAIT_TIMEOUT": "1", "ORCH_SPEC_REVIEW_WAIT_INTERVAL": "0.05"}
USAGE = "orch: usage: orch.sh spec-review wait <dir> <lens>...\n"
UNKNOWN = ("orch: unknown lens 'clarity'"
           " (want one of: fidelity consistency testability implementability)\n")


@pytest.fixture
def lenses(tmp_path):
    """A round directory, outside the checkout, as a mktemp one is."""
    path = tmp_path.resolve() / "round"
    path.mkdir()
    return path


def back(directory, lens, text):
    (directory / ("lens-%s.md" % lens)).write_text(text)


def call(root, *args, env=None, clock=None):
    clock = FakeClock() if clock is None else clock
    return orch_spec_review(root, "wait", *(str(a) for a in args), env=dict(FAST, **(env or {})),
                            clock=clock, sleep=clock.sleep)


def total_of(root, directory, *names):
    """The stored total's file of the wait on <directory>, holding no round
    token, and <names>."""
    key = "spec-review wait %s %s" % (directory, " ".join(names))
    return root / ".orchestrator" / "wait" / wait.blob_hash(key)


def wait_folder(root):
    folder = root / ".orchestrator" / "wait"
    return sorted(os.listdir(str(folder))) if folder.is_dir() else []


# --- the summary ------------------------------------------------------------------


def test_every_named_lens_back_prints_the_summary_in_the_order_named(root, lenses, capsys):
    back(lenses, "testability", "@@ finding 1\nOne.\n@@ finding 2\nTwo.\n")
    back(lenses, "consistency", "@@ none\n")
    back(lenses, "implementability", "neither kind of line\n")

    assert call(root, lenses, "testability", "consistency", "implementability") == 0

    assert capsys.readouterr() == (
        "lenses back: testability 2, consistency 0, implementability 0\n", "")
    assert wait_folder(root) == []


def test_an_empty_findings_file_is_back_counting_0_under_a_trailing_slash(root, lenses, capsys):
    back(lenses, "implementability", "")

    assert call(root, "%s/" % lenses, "implementability") == 0

    assert capsys.readouterr().out == "lenses back: implementability 0\n"


def test_a_file_that_appears_during_the_wait_ends_it_with_its_count(root, lenses, capsys):
    def arrive(sleeps):
        if sleeps == 6:
            back(lenses, "fidelity", "@@ finding 1\nLate.\n")
    clock = FakeClock(on_sleep=arrive)

    assert call(root, lenses, "fidelity", env={"ORCH_SPEC_REVIEW_WAIT_TIMEOUT": "5"},
                clock=clock) == 0

    assert capsys.readouterr() == ("lenses back: fidelity 1\n", "")
    assert len(clock.slept) == 6
    assert wait_folder(root) == []


# --- the timeout ----------------------------------------------------------------------


def test_a_lens_missing_past_the_timeout_fails_naming_only_it(root, lenses, capsys):
    for lens in ("testability", "consistency", "implementability"):
        back(lenses, lens, "@@ none\n")

    assert call(root, lenses, "testability", "fidelity", "consistency", "implementability") == 1

    assert capsys.readouterr() == ("", "orch: lenses not back after 1s: fidelity\n")
    assert wait_folder(root) == []


def test_two_missing_lenses_are_named_in_the_order_named(root, lenses, capsys):
    back(lenses, "testability", "@@ none\n")

    assert call(root, lenses, "consistency", "testability", "fidelity") == 1

    assert capsys.readouterr().err == "orch: lenses not back after 1s: consistency fidelity\n"


# --- the refusals -----------------------------------------------------------------------


def test_an_unknown_lens_is_refused_naming_the_four(root, lenses, capsys):
    assert call(root, lenses, "testability", "clarity") == 1

    assert capsys.readouterr() == ("", UNKNOWN)


def test_a_missing_directory_is_refused_naming_it(root, lenses, capsys):
    assert call(root, lenses / "nowhere", "testability") == 1

    assert capsys.readouterr() == ("", "orch: no such directory: %s/nowhere\n" % lenses)


def test_a_wait_with_no_lens_names_is_refused_with_the_usage(root, lenses, capsys):
    assert call(root, lenses) == 1

    assert capsys.readouterr() == ("", USAGE)


@pytest.mark.parametrize("knob, value, message", [
    ("ORCH_SPEC_REVIEW_WAIT_TIMEOUT", "soon", "ORCH_SPEC_REVIEW_WAIT_TIMEOUT is not a number: soon"),
    ("ORCH_SPEC_REVIEW_WAIT_INTERVAL", "0.0",
     "ORCH_SPEC_REVIEW_WAIT_INTERVAL must be greater than zero: 0.0"),
])
def test_a_bad_knob_is_refused_naming_it_before_any_total_is_stored(
        root, lenses, capsys, knob, value, message):
    assert call(root, lenses, "fidelity", env={knob: value}) == 1

    assert capsys.readouterr() == ("", "orch: %s\n" % message)
    assert wait_folder(root) == []


def test_empty_knobs_take_their_defaults(root, lenses, capsys):
    clock = FakeClock()
    env = {"ORCH_SPEC_REVIEW_WAIT_TIMEOUT": "", "ORCH_SPEC_REVIEW_WAIT_INTERVAL": "",
           "ORCH_WAIT_BLOCK": ""}

    assert call(root, lenses, "fidelity", env=env, clock=clock) == 75

    assert capsys.readouterr().err == "orch: still running after 570s - run the same command again\n"
    assert set(clock.slept) == {5}


# --- the re-callable wait ----------------------------------------------------------------

BLOCKED = {"ORCH_SPEC_REVIEW_WAIT_TIMEOUT": "2", "ORCH_WAIT_BLOCK": "0.2"}
STILL = "orch: still running after 0.2s - run the same command again\n"


def test_a_wait_not_over_within_its_block_exits_75_keeping_its_total(root, lenses, capsys):
    assert call(root, lenses, "fidelity", env=BLOCKED) == 75

    assert capsys.readouterr() == ("", STILL)
    assert total_of(root, lenses, "fidelity").read_text() == "1800000000\n0.200\n"


def test_the_same_line_run_again_goes_on_from_the_stored_total_to_the_timeout(
        root, lenses, capsys):
    clock = FakeClock()
    codes = []
    while not codes or codes[-1] == 75:
        codes.append(call(root, lenses, "fidelity", env=BLOCKED, clock=clock))
        if codes[-1] == 75:
            capsys.readouterr()

    assert codes == [75] * (len(codes) - 1) + [1]
    assert 2 <= len(codes) <= 12
    assert capsys.readouterr() == ("", "orch: lenses not back after 2s: fidelity\n")
    assert wait_folder(root) == []


def test_after_the_timeout_a_new_total_starts(root, lenses):
    total = total_of(root, lenses, "fidelity")
    total.parent.mkdir(parents=True)
    total.write_text("1800000000\n5\n")
    (total.parent / (total.name + ".limited")).write_text("")
    assert call(root, lenses, "fidelity", env=BLOCKED) == 1

    assert wait_folder(root) == []
    assert call(root, lenses, "fidelity", env=BLOCKED) == 75


def test_a_delivered_wait_forgets_its_total_and_its_mark(root, lenses, capsys):
    total = total_of(root, lenses, "fidelity")
    total.parent.mkdir(parents=True)
    total.write_text("1800000000\n1.900\n")
    (total.parent / (total.name + ".limited")).write_text("")
    back(lenses, "fidelity", "@@ none\n")

    assert call(root, lenses, "fidelity", env=BLOCKED) == 0

    assert capsys.readouterr().out == "lenses back: fidelity 0\n"
    assert wait_folder(root) == []


def test_other_lenses_keep_a_total_of_their_own(root, lenses):
    clock = FakeClock()
    for _ in range(3):
        call(root, lenses, "fidelity", "testability", env=BLOCKED, clock=clock)

    assert call(root, lenses, "consistency", env=BLOCKED, clock=clock) == 75
    assert total_of(root, lenses, "consistency").read_text().endswith("\n0.200\n")
    assert total_of(root, lenses, "fidelity", "testability").read_text().endswith("\n0.600\n")


def test_the_key_names_the_directory_resolved(root, lenses, tmp_path):
    link = tmp_path / "link"
    link.symlink_to(lenses)

    assert call(root, link, "fidelity", env=BLOCKED) == 75

    assert total_of(root, lenses, "fidelity").is_file()


# --- a round's total is its own ----------------------------------------------------------


def begun(root, seed, capsys, *argv):
    """The round directory a reset printed: `spec-review begin <argv>`, or
    `spec round-dir <k>/<n>` when <argv> is that round."""
    if "/" in argv[0]:
        assert orch_spec(root, seed, "round-dir", *argv) == 0
    else:
        assert orch_spec_review(root, "begin", *argv) == 0
    return Path(capsys.readouterr().out.rstrip("\n"))


def totals(root):
    """The text of every stored total."""
    folder = root / ".orchestrator" / "wait"
    return sorted((folder / name).read_text() for name in wait_folder(root))


@pytest.mark.parametrize("first, later", [
    (("14",), ("14",)), (("14",), ("14", "--carry")), (("1/2",), ("1/2",)),
], ids=["begin", "begin-carry", "round-dir"])
def test_a_total_an_earlier_round_left_does_not_reach_the_next_round(
        root, seed, capsys, first, later):
    flow_state(root, "spec", 21)
    clock = FakeClock()
    assert call(root, begun(root, seed, capsys, *first), "fidelity", env=BLOCKED, clock=clock) == 75
    clock.now += 3600

    assert call(root, begun(root, seed, capsys, *later), "fidelity", env=BLOCKED, clock=clock) == 75

    assert capsys.readouterr() == ("", STILL)
    assert totals(root) == ["1800000000\n0.200\n", "1800003600\n0.200\n"]


def test_a_round_token_that_cannot_be_read_stops_the_wait_storing_no_total(
        root, lenses, capsys, monkeypatch):
    token = lenses / "round-token"
    token.write_text("0123456789abcdef0123456789abcdef01234567\n")
    unreadable(monkeypatch, str(token))

    assert call(root, lenses, "fidelity", env=BLOCKED) == 1

    assert capsys.readouterr() == ("", "orch: could not read %s\n" % token)
    assert wait_folder(root) == []


def test_within_one_round_the_same_line_goes_on_from_its_total_to_the_timeout(
        root, seed, capsys):
    directory = begun(root, seed, capsys, "14")
    clock = FakeClock()
    assert call(root, directory, "fidelity", env=BLOCKED, clock=clock) == 75
    assert call(root, directory, "fidelity", env=BLOCKED, clock=clock) == 75
    assert totals(root) == ["1800000000\n0.400\n"]
    clock.now += 2
    capsys.readouterr()

    assert call(root, directory, "fidelity", env=BLOCKED, clock=clock) == 1

    assert capsys.readouterr() == ("", "orch: lenses not back after 2s: fidelity\n")
    assert wait_folder(root) == []


@pytest.mark.parametrize("env, code", [
    (BLOCKED, 75), ({"ORCH_SPEC_REVIEW_WAIT_TIMEOUT": "0.15"}, 1),
], ids=["stores-its-total", "forgets-its-total"])
def test_a_wait_still_blocked_at_a_reset_leaves_the_new_round_s_total_alone(
        root, seed, capsys, env, code):
    directory = begun(root, seed, capsys, "14")
    folder = root / ".orchestrator" / "wait"
    new_round = {}

    def reset(sleeps):
        if sleeps == 2:
            old = wait_folder(root)
            begun(root, seed, capsys, "14")
            assert call(root, directory, "fidelity", env=BLOCKED) == 75
            new_round.update({folder / name: (folder / name).read_text()
                              for name in wait_folder(root) if name not in old})

    assert call(root, directory, "fidelity", env=env, clock=FakeClock(on_sleep=reset)) == code

    assert list(new_round.values()) == ["1800000000\n0.200\n"]
    assert {path: path.read_text() for path in new_round} == new_round


def test_an_empty_round_token_keys_the_wait_as_a_directory_with_none(root, lenses):
    (lenses / "round-token").write_text("")

    assert call(root, lenses, "fidelity", env=BLOCKED) == 75

    assert total_of(root, lenses, "fidelity").is_file()
