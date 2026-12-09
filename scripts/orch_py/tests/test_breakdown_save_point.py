"""The breakdown save point module's BreakdownSavePoint and read_or_die,
against save points under a tmp_path checkout, checked by the files they
leave, what they answer and the `orch:` messages they die with."""
from __future__ import annotations

import pytest

from conftest import died_of
from orch import breakdown_save_point
from orch.breakdown_save_point import BreakdownSavePoint, read_or_die


def directory_of(root, parent=50):
    """Spec issue <parent>'s save point directory under <root>, a Path."""
    return root / ".orchestrator" / "breakdown" / str(parent)


def planted(root, files, parent=50):
    """Spec issue <parent>'s save point under <root>, holding <files>, a
    name-to-text dict: the BreakdownSavePoint over it."""
    directory = directory_of(root, parent)
    directory.mkdir(parents=True)
    for name, text in files.items():
        (directory / name).write_text(text)
    return BreakdownSavePoint(str(root), str(parent))


def unreadable(monkeypatch, *paths):
    """The save point module's raw read made to answer no text for each of
    <paths>, as for a file that exists but cannot be read - a mode change
    would not do, as root reads any file."""
    read = breakdown_save_point.read_raw
    monkeypatch.setattr(breakdown_save_point, "read_raw",
                        lambda path: None if path in paths else read(path))


# --- a missing save point -------------------------------------------------------


def test_a_missing_save_point_says_nothing(root):
    save_point = BreakdownSavePoint(str(root), "50")

    assert (save_point.draft(), save_point.number("1"), save_point.first_numbers(),
            save_point.state()) == (None, ("", ""), [], None)


# --- the saved draft ------------------------------------------------------------


def test_a_saved_draft_reads_back_and_the_save_point_says_partial(root):
    save_point = BreakdownSavePoint(str(root), "50")

    save_point.save_draft("@@ ticket 1 First\nx\n@@ end\n")

    assert (save_point.draft(), save_point.state()) == ("@@ ticket 1 First\nx\n@@ end\n",
                                                        "partial")


def test_a_saved_draft_leaves_no_file_but_draft_md(root):
    BreakdownSavePoint(str(root), "50").save_draft("text\n")

    assert sorted(path.name for path in directory_of(root).iterdir()) == ["draft.md"]


def test_a_save_whose_write_fails_leaves_the_earlier_draft_as_it_was(root, capsys,
                                                                     monkeypatch):
    save_point = planted(root, {"draft.md": "earlier\n"})

    def refused(*_):
        raise OSError("refused")

    monkeypatch.setattr("os.replace", refused)

    assert died_of(capsys, lambda: save_point.save_draft("later\n")) == (
        1, "", "orch: could not save the breakdown draft to %s/draft.md\n" % directory_of(root))
    assert sorted(path.name for path in directory_of(root).iterdir()) == ["draft.md"]
    assert (directory_of(root) / "draft.md").read_text() == "earlier\n"


def test_a_save_point_directory_that_cannot_be_made_dies_naming_it(root, capsys):
    (root / ".orchestrator").mkdir()
    (root / ".orchestrator" / "breakdown").write_text("")
    save_point = BreakdownSavePoint(str(root), "50")

    assert died_of(capsys, lambda: save_point.save_draft("text\n")) == (
        1, "", "orch: could not create %s\n" % directory_of(root))


# --- the numbers records --------------------------------------------------------


def test_a_record_appends_one_line_to_the_numbers_file(root):
    save_point = planted(root, {"numbers": "1 100 created\n"})

    save_point.record("1", "100", "linked")

    assert (directory_of(root) / "numbers").read_text() == "1 100 created\n1 100 linked\n"


def test_the_last_record_for_a_position_wins(root):
    save_point = planted(root, {})

    save_point.record("1", "100", "created")
    save_point.record("2", "101", "created")
    save_point.record("1", "100", "linked")

    assert save_point.number("1") == ("100", "linked")


def test_a_record_written_as_01_is_found_for_position_1(root):
    save_point = planted(root, {"numbers": "01 100 created\n"})

    assert save_point.number("1") == ("100", "created")


def test_a_position_field_that_is_no_plain_number_matches_nothing(root):
    save_point = planted(root, {"numbers": "x1 100 created\n"})

    assert (save_point.number("x1"), save_point.number("1")) == (("100", "created"), ("", ""))


def test_first_numbers_come_in_the_order_their_positions_first_appear(root):
    save_point = planted(root, {"numbers": "2 101 created\n1 100 created\n02 101 linked\n"
                                           "1 100 linked\n3 102 created\n"})

    assert save_point.first_numbers() == ["101", "100", "102"]


def test_a_record_that_cannot_be_written_dies_naming_it(root, capsys):
    save_point = planted(root, {})
    (directory_of(root) / "numbers").mkdir()

    assert died_of(capsys, lambda: save_point.record("1", "100", "created")) == (
        1, "", "orch: could not write ticket #100's created record to %s/numbers\n"
        % directory_of(root))


# --- the published marker -------------------------------------------------------


def test_a_published_save_point_says_complete(root):
    save_point = planted(root, {"draft.md": "text\n"})

    save_point.mark_published()

    assert save_point.state() == "complete"


def test_a_published_marker_that_cannot_be_written_dies_naming_it(root, capsys):
    save_point = planted(root, {})
    (directory_of(root) / "published").mkdir()

    assert died_of(capsys, save_point.mark_published) == (
        1, "", "orch: could not write the published marker %s/published\n" % directory_of(root))


# --- removal --------------------------------------------------------------------


def test_a_removed_save_point_is_gone(root):
    save_point = planted(root, {"draft.md": "text\n", "numbers": "1 100 linked\n",
                                "published": ""})

    save_point.remove()

    assert not directory_of(root).exists()


def test_removing_no_save_point_does_nothing(root):
    BreakdownSavePoint(str(root), "50").remove()

    assert list(root.iterdir()) == []


def test_a_save_point_that_cannot_be_removed_dies_naming_its_parent(root, capsys, monkeypatch):
    save_point = planted(root, {"draft.md": "text\n"})

    def refused(*_, **__):
        raise PermissionError("refused")

    monkeypatch.setattr("shutil.rmtree", refused)

    assert died_of(capsys, save_point.remove) == (
        1, "", "orch: could not remove the breakdown save point of #50\n")


# --- a file that exists but cannot be read ---------------------------------------


def test_an_unreadable_saved_draft_dies_naming_it(root, capsys, monkeypatch):
    save_point = planted(root, {"draft.md": "text\n"})
    unreadable(monkeypatch, "%s/draft.md" % directory_of(root))

    assert died_of(capsys, save_point.draft) == (
        1, "", "orch: could not read %s/draft.md\n" % directory_of(root))


@pytest.mark.parametrize("read", [lambda save_point: save_point.number("1"),
                                  lambda save_point: save_point.first_numbers()],
                         ids=["number", "first_numbers"])
def test_an_unreadable_numbers_file_dies_naming_it(root, capsys, monkeypatch, read):
    save_point = planted(root, {"numbers": "1 100 created\n"})
    unreadable(monkeypatch, "%s/numbers" % directory_of(root))

    assert died_of(capsys, lambda: read(save_point)) == (
        1, "", "orch: could not read %s/numbers\n" % directory_of(root))


def test_read_or_die_dies_naming_a_file_that_exists_but_cannot_be_read(tmp_path, capsys,
                                                                     monkeypatch):
    path = tmp_path / "draft"
    path.write_text("text\n")
    unreadable(monkeypatch, str(path))

    assert died_of(capsys, lambda: read_or_die(str(path))) == (
        1, "", "orch: could not read %s\n" % path)


def test_read_or_die_reads_a_missing_file_as_empty(tmp_path):
    assert read_or_die(str(tmp_path / "nowhere")) == ""
