"""The version bump, scripts/version-bump.py, at orch.version_bump's
main(root): run in-process on a checkout's root built in tmp_path - the two
plugin manifests, CHANGELOG.md and, under changelog.d/, the fragments - and
asserting only what the run leaves: the files, stdout, stderr and the exit
status. The cases are those of the bash suite it replaces, the deleted
version_bump_test.sh, carried over, with the quirks of the deleted
version-bump.sh the port keeps. The suite also covers the departures
orch.version_bump's docstring names, each asserting the opposite of what that
script did: the refusal of a changelog.d/ that cannot be listed - missing, not
a directory or unreadable - where that script exited 0; a fragment, plugin
manifest or CHANGELOG.md that cannot be read after its check, refused naming
the file and the operating system's reason where that script read it as empty
and refused it as malformed; and a write or delete that fails after the
checks, which stops the run at once with exit 1 where that script carried on
and exited 0."""
from __future__ import annotations

import builtins
import errno
import os
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import has_locale, refuse
from orch import version_bump

MANIFESTS = (".claude-plugin/plugin.json", ".antigravity-plugin/plugin.json")


def manifest(version):
    """A plugin manifest carrying <version> on its one "version" line, among
    other lines: its bytes."""
    return (b'{\n  "name": "orchestrator",\n  "version": "%s",\n  "keywords": [\n'
            b'    "handoff"\n  ]\n}\n' % version.encode())


def changelog(version):
    """A CHANGELOG.md of a preamble and two older entries, the top one
    <version>'s: its bytes."""
    return (b"# Changelog\n\nAll notable changes.\n\n## %s\n\nThe latest change.\n\n"
            b"## 0.0.1\n\nThe first change.\n" % version.encode())


def put(root, relative, data):
    """<data>, bytes, written to <root>/<relative>, its directories made."""
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def checkout(tmp_path, version="4.5.6"):
    """A fresh checkout whose manifests carry <version> and whose
    CHANGELOG.md is changelog's: its root, a Path."""
    root = tmp_path / "checkout"
    for name in MANIFESTS:
        put(root, name, manifest(version))
    put(root, "CHANGELOG.md", changelog(version))
    return root


def fragment(root, name, *lines):
    """Writes changelog.d/<name> under <root>, one line per argument, each
    ending in a newline."""
    put(root, "changelog.d/" + name, b"".join(line.encode() + b"\n" for line in lines))


def tree(root):
    """Every file under <root> with its bytes, so a refusal can be shown to
    change nothing."""
    return {p.relative_to(root).as_posix(): p.read_bytes()
            for p in sorted(root.rglob("*")) if p.is_file()}


def bump(root, capsysbinary):
    """Runs the version bump on <root>: (exit status, stdout, stderr), the
    output bytes."""
    status = version_bump.main(str(root))
    out, err = capsysbinary.readouterr()
    return status, out, err


def version_of(root, name=MANIFESTS[0]):
    """The version <root>'s manifest <name> carries on its "version" line."""
    for line in (root / name).read_text().split("\n"):
        if '"version"' in line:
            return line.split('"')[3]
    return None


def top_heading(root):
    """<root>'s CHANGELOG's first ## heading."""
    return next(line for line in (root / "CHANGELOG.md").read_text().split("\n")
                if line.startswith("## "))


# --- what a bump leaves -----------------------------------------------------------

@pytest.mark.parametrize("level, want", [("patch", "4.5.7"), ("minor", "4.6.0"),
                                         ("major", "5.0.0")])
def test_one_fragment_bumps_both_manifests_and_the_changelog_at_its_level(
        tmp_path, capsysbinary, level, want):
    root = checkout(tmp_path)
    fragment(root, "12.md", "bump: " + level, "", "A %s change." % level)

    assert bump(root, capsysbinary) == (0, want.encode() + b"\n", b"")
    assert [version_of(root, name) for name in MANIFESTS] == [want, want]
    assert top_heading(root) == "## " + want


@pytest.mark.parametrize("version, level, want", [("9.9.9", "patch", "9.9.10"),
                                                  ("1.9.3", "minor", "1.10.0")],
                         ids=["past-nine", "minor-resets-patch"])
def test_a_bump_steps_a_part_numerically_resetting_the_parts_below(
        tmp_path, capsysbinary, version, level, want):
    root = checkout(tmp_path, version)
    fragment(root, "12.md", "bump: " + level, "", "Past nine.")

    assert bump(root, capsysbinary) == (0, want.encode() + b"\n", b"")


def test_a_bump_leaves_the_preamble_the_entry_and_the_older_entries_byte_for_byte(
        tmp_path, capsysbinary):
    # Pins too the facts docs_lint.py's CHANGELOG check reads: the top heading
    # is the printed version, appears once and heads a non-empty entry.
    root = checkout(tmp_path)
    fragment(root, "12.md", "bump: patch", "", "", "First line of the prose.", "Second line.", "")

    assert bump(root, capsysbinary) == (0, b"4.5.7\n", b"")
    assert tree(root) == {
        ".antigravity-plugin/plugin.json": manifest("4.5.7"),
        ".claude-plugin/plugin.json": manifest("4.5.7"),
        "CHANGELOG.md": b"# Changelog\n\nAll notable changes.\n\n## 4.5.7\n\n"
                        b"First line of the prose.\nSecond line.\n\n## 4.5.6\n\n"
                        b"The latest change.\n\n## 0.0.1\n\nThe first change.\n"}


def test_several_fragments_make_one_bump_at_the_highest_level_their_prose_in_issue_order(
        tmp_path, capsysbinary):
    root = checkout(tmp_path)
    fragment(root, "30.md", "bump: minor", "", "The minor change.")
    fragment(root, "20.md", "bump: patch", "", "The patch change.")

    assert bump(root, capsysbinary) == (0, b"4.6.0\n", b"")
    assert (root / "CHANGELOG.md").read_bytes().startswith(
        b"# Changelog\n\nAll notable changes.\n\n## 4.6.0\n\nThe patch change.\n\n"
        b"The minor change.\n\n## 4.5.6\n")
    assert list((root / "changelog.d").iterdir()) == []


def test_issue_number_order_is_numeric_99_before_100(tmp_path, capsysbinary):
    root = checkout(tmp_path)
    fragment(root, "100.md", "bump: patch", "", "Issue one hundred.")
    fragment(root, "99.md", "bump: patch", "", "Issue ninety-nine.")

    bump(root, capsysbinary)

    assert [line for line in (root / "CHANGELOG.md").read_text().split("\n")
            if line.startswith("Issue ")] == ["Issue ninety-nine.", "Issue one hundred."]


def test_a_bump_beside_gitkeep_bumps_and_leaves_changelog_d_and_its_gitkeep(
        tmp_path, capsysbinary):
    root = checkout(tmp_path)
    fragment(root, ".gitkeep")
    fragment(root, "12.md", "bump: patch", "", "Beside the keep file.")

    assert bump(root, capsysbinary) == (0, b"4.5.7\n", b"")
    assert [p.name for p in (root / "changelog.d").iterdir()] == [".gitkeep"]


def test_only_gitkeep_prints_nothing_and_changes_nothing(tmp_path, capsysbinary):
    root = checkout(tmp_path)
    fragment(root, ".gitkeep")
    before = tree(root)

    assert bump(root, capsysbinary) == (0, b"", b"")
    assert tree(root) == before


def test_an_empty_changelog_d_without_gitkeep_prints_nothing_and_changes_nothing(
        tmp_path, capsysbinary):
    root = checkout(tmp_path)
    (root / "changelog.d").mkdir()
    before = tree(root)

    assert bump(root, capsysbinary) == (0, b"", b"")
    assert tree(root) == before
    assert (root / "changelog.d").is_dir()


def test_prose_lines_that_only_look_like_headings_bump_rendered_as_written(
        tmp_path, capsysbinary):
    root = checkout(tmp_path)
    fragment(root, "12.md", "bump: patch", "", "#883, #884 and #885 are fixed.", "  ## x", "End.")

    assert bump(root, capsysbinary) == (0, b"4.5.7\n", b"")
    assert b"## 4.5.7\n\n#883, #884 and #885 are fixed.\n  ## x\nEnd.\n\n## 4.5.6\n" in \
        (root / "CHANGELOG.md").read_bytes()


# --- refusals ---------------------------------------------------------------------
# Each malformed fragment sits beside a well-formed one, so the refusal is shown
# to stop the whole run, not to skip the bad fragment.

NOT_A_FRAGMENT = "not a fragment: changelog.d/ holds only <issue>.md files"
BAD_FIRST_LINE = "its first line is not 'bump: patch', 'bump: minor' or 'bump: major'"
NO_PROSE = "it has no prose after its bump: line"
NO_VERSION_LINE = 'it has no single "version" line'
NO_SEMVER = 'its "version" line holds no MAJOR.MINOR.PATCH version'


def heading_problem(k, line):
    """The refusal of a fragment whose line <k> is the heading <line>."""
    return ("line %d is a heading ('%s'); its prose holds no heading, since the release"
            " adds the entry's one ## heading" % (k, line))


def refused(root, capsysbinary, file, problem):
    """Runs the version bump on <root>, asserting that it exits 1 naming <file>
    and <problem> in its one stderr line, prints no version and changes
    nothing."""
    before = tree(root)

    assert bump(root, capsysbinary) == (
        1, b"", b"version-bump: %s: %s\n" % (file.encode(), problem.encode()))
    assert tree(root) == before


def beside_a_good_one(tmp_path, version="4.5.6"):
    """A checkout holding the well-formed fragment 11.md: its root."""
    root = checkout(tmp_path, version)
    fragment(root, "11.md", "bump: patch", "", "A good one.")
    return root


def failing_open(monkeypatch, path, mode):
    """Makes opening <path> in a mode holding <mode>, "r" for a read or "w"
    for a write, fail, every other open the real one."""
    real_open = builtins.open

    def opened(file, open_mode="r", *args, **kwargs):
        if os.fspath(file) == str(path) and mode in open_mode:
            raise PermissionError(errno.EACCES, "Permission denied", file)
        return real_open(file, open_mode, *args, **kwargs)
    monkeypatch.setattr(builtins, "open", opened)


@pytest.mark.parametrize("lines", [("A change with no bump line.",),
                                   ("bump: huge", "", "An unknown level.")],
                         ids=["no-bump-line", "unknown-level"])
def test_a_fragment_with_a_bad_first_line_is_refused(tmp_path, capsysbinary, lines):
    root = beside_a_good_one(tmp_path)
    fragment(root, "12.md", *lines)

    refused(root, capsysbinary, "changelog.d/12.md", BAD_FIRST_LINE)


def test_a_fragment_with_no_prose_is_refused(tmp_path, capsysbinary):
    root = beside_a_good_one(tmp_path)
    fragment(root, "12.md", "bump: minor", "", "   ")

    refused(root, capsysbinary, "changelog.d/12.md", NO_PROSE)


@pytest.mark.parametrize("k, line, prose", [
    (3, "## Breaking", ("## Breaking", "", "The foo flag is gone.")),
    (3, "# Title", ("# Title", "Text.")),
    (4, "### Sub", ("Text.", "### Sub")),
    (3, "#", ("#", "Text.")),
    (4, "## x", ("```", "## x", "```")),
], ids=["h2", "h1", "h3", "bare-hash", "inside-a-fence"])
def test_a_fragment_whose_prose_holds_a_heading_is_refused_naming_its_line(
        tmp_path, capsysbinary, k, line, prose):
    root = beside_a_good_one(tmp_path)
    fragment(root, "12.md", "bump: patch", "", *prose)

    refused(root, capsysbinary, "changelog.d/12.md", heading_problem(k, line))


@pytest.mark.parametrize("name", ["notes.md", "12.txt", ".notes.md"],
                         ids=["not-digits", "not-md", "dotfile"])
def test_an_entry_under_changelog_d_not_named_digits_md_is_refused(
        tmp_path, capsysbinary, name):
    root = beside_a_good_one(tmp_path)
    fragment(root, name, "bump: patch", "", "Misnamed.")

    refused(root, capsysbinary, "changelog.d/" + name, NOT_A_FRAGMENT)


def test_a_directory_named_like_a_fragment_is_refused(tmp_path, capsysbinary):
    root = beside_a_good_one(tmp_path)
    (root / "changelog.d" / "12.md").mkdir()

    refused(root, capsysbinary, "changelog.d/12.md", NOT_A_FRAGMENT)


def test_a_dotfile_beside_gitkeep_is_refused(tmp_path, capsysbinary):
    root = beside_a_good_one(tmp_path)
    fragment(root, ".gitkeep")
    fragment(root, ".keep")

    refused(root, capsysbinary, "changelog.d/.keep", NOT_A_FRAGMENT)


def test_a_fragment_that_cannot_be_read_is_refused(tmp_path, capsysbinary, monkeypatch):
    root = beside_a_good_one(tmp_path)
    fragment(root, "12.md", "bump: patch", "", "Unreadable.")
    failing_open(monkeypatch, root / "changelog.d" / "12.md", "r")

    refused(root, capsysbinary, "changelog.d/12.md", "Permission denied")


def test_a_malformed_fragment_beside_gitkeep_is_refused(tmp_path, capsysbinary):
    root = checkout(tmp_path)
    fragment(root, ".gitkeep")
    fragment(root, "12.md", "A change with no bump line.")

    refused(root, capsysbinary, "changelog.d/12.md", BAD_FIRST_LINE)


def test_a_missing_changelog_d_is_refused(tmp_path, capsysbinary):
    # The checkout's root is the working directory: run from anywhere else,
    # changelog.d/ is missing there.
    root = checkout(tmp_path)

    refused(root, capsysbinary, "changelog.d", "No such file or directory")


def test_a_changelog_d_that_cannot_be_read_is_refused(tmp_path, capsysbinary, monkeypatch):
    root = beside_a_good_one(tmp_path)
    refuse(monkeypatch, "listdir", os.path.join(str(root), "changelog.d"))

    refused(root, capsysbinary, "changelog.d", "Permission denied")


def test_a_file_at_changelog_d_is_refused(tmp_path, capsysbinary):
    root = checkout(tmp_path)
    put(root, "changelog.d", b"bump: patch\n\nNot a directory.\n")

    refused(root, capsysbinary, "changelog.d", "Not a directory")


@pytest.mark.parametrize("name", MANIFESTS)
def test_a_missing_manifest_is_refused(tmp_path, capsysbinary, name):
    root = beside_a_good_one(tmp_path)
    (root / name).unlink()

    refused(root, capsysbinary, name, "missing")


@pytest.mark.parametrize("name", MANIFESTS + ("CHANGELOG.md",))
def test_a_directory_at_a_manifest_s_or_the_changelog_s_path_is_refused_as_missing(
        tmp_path, capsysbinary, name):
    root = beside_a_good_one(tmp_path)
    (root / name).unlink()
    (root / name).mkdir()

    refused(root, capsysbinary, name, "missing")


@pytest.mark.parametrize("name", MANIFESTS)
def test_a_manifest_that_cannot_be_read_is_refused(tmp_path, capsysbinary, monkeypatch, name):
    root = beside_a_good_one(tmp_path)
    failing_open(monkeypatch, root / name, "r")

    refused(root, capsysbinary, name, "Permission denied")


@pytest.mark.parametrize("name", MANIFESTS)
@pytest.mark.parametrize("data", [b'{\n  "name": "orchestrator"\n}\n',
                                  b'{\n  "version": "4.5.6",\n  "version": "4.5.6"\n}\n'],
                         ids=["no-version-line", "two-version-lines"])
def test_a_manifest_without_a_single_version_line_is_refused(
        tmp_path, capsysbinary, name, data):
    root = beside_a_good_one(tmp_path)
    put(root, name, data)

    refused(root, capsysbinary, name, NO_VERSION_LINE)


@pytest.mark.parametrize("version", ["4.5", "4.5.6-rc1"], ids=["two-parts", "suffix"])
def test_a_version_that_is_not_major_minor_patch_is_refused(tmp_path, capsysbinary, version):
    root = beside_a_good_one(tmp_path, version)

    refused(root, capsysbinary, MANIFESTS[0], NO_SEMVER)


def test_a_drifted_antigravity_manifest_is_refused_naming_both_versions(
        tmp_path, capsysbinary):
    root = beside_a_good_one(tmp_path)
    put(root, MANIFESTS[1], b'{\n  "name": "orchestrator",\n  "version": "4.5.5"\n}\n')

    refused(root, capsysbinary, MANIFESTS[1],
            "version 4.5.5 does not match .claude-plugin/plugin.json (4.5.6)")


def test_a_missing_changelog_is_refused(tmp_path, capsysbinary):
    root = beside_a_good_one(tmp_path)
    (root / "CHANGELOG.md").unlink()

    refused(root, capsysbinary, "CHANGELOG.md", "missing")


def test_a_changelog_that_cannot_be_read_is_refused(tmp_path, capsysbinary, monkeypatch):
    root = beside_a_good_one(tmp_path)
    failing_open(monkeypatch, root / "CHANGELOG.md", "r")

    refused(root, capsysbinary, "CHANGELOG.md", "Permission denied")


def test_a_changelog_with_no_h2_heading_is_refused(tmp_path, capsysbinary):
    root = beside_a_good_one(tmp_path)
    put(root, "CHANGELOG.md", b"# Changelog\n\nNo entries yet.\n")

    refused(root, capsysbinary, "CHANGELOG.md", "it has no ## heading to insert the entry above")


# --- the quirks of version-bump.sh the port keeps -------------------------------

def test_a_leading_zero_version_part_reads_as_base_10(tmp_path, capsysbinary):
    root = checkout(tmp_path, "01.08.09")
    fragment(root, "12.md", "bump: patch", "", "Zeros.")

    assert bump(root, capsysbinary) == (0, b"1.8.10\n", b"")
    assert (root / MANIFESTS[0]).read_bytes() == manifest("1.8.10")


def test_whitespace_only_inner_prose_lines_are_written_as_empty_lines(tmp_path, capsysbinary):
    root = checkout(tmp_path)
    put(root, "changelog.d/12.md",
        b"bump: patch\n \t\nFirst.\n \t\x0b\x0c\r\n\nSecond.\n  \n\t\n")

    bump(root, capsysbinary)

    assert b"## 4.5.7\n\nFirst.\n\n\nSecond.\n\n## 4.5.6\n" in (root / "CHANGELOG.md").read_bytes()


def test_a_fragment_and_a_changelog_with_no_final_newline_end_each_line_in_one(
        tmp_path, capsysbinary):
    root = checkout(tmp_path)
    put(root, "changelog.d/12.md", b"bump: patch\n\nNo newline at the end.")
    put(root, "CHANGELOG.md", b"# Changelog\n\n## 4.5.6\n\nThe last line.")

    assert bump(root, capsysbinary) == (0, b"4.5.7\n", b"")
    assert (root / "CHANGELOG.md").read_bytes() == (
        b"# Changelog\n\n## 4.5.7\n\nNo newline at the end.\n\n## 4.5.6\n\nThe last line.\n")


def test_a_crlf_first_line_is_refused(tmp_path, capsysbinary):
    root = checkout(tmp_path)
    put(root, "changelog.d/12.md", b"bump: patch\r\n\r\nA Windows fragment.\r\n")

    refused(root, capsysbinary, "changelog.d/12.md", BAD_FIRST_LINE)


def test_prose_that_is_not_utf_8_passes_through_byte_for_byte(tmp_path, capsysbinary):
    root = checkout(tmp_path)
    put(root, "changelog.d/12.md", b"bump: patch\n\nCaf\xe9 \xff\xfe.\n")

    assert bump(root, capsysbinary) == (0, b"4.5.7\n", b"")
    assert b"## 4.5.7\n\nCaf\xe9 \xff\xfe.\n\n## 4.5.6\n" in (root / "CHANGELOG.md").read_bytes()


def test_7_md_beside_007_md_takes_007_md_first(tmp_path, capsysbinary):
    root = checkout(tmp_path)
    fragment(root, "7.md", "bump: patch", "", "Seven.")
    fragment(root, "007.md", "bump: patch", "", "Double-oh seven.")

    bump(root, capsysbinary)

    assert b"## 4.5.7\n\nDouble-oh seven.\n\nSeven.\n\n## 4.5.6\n" in \
        (root / "CHANGELOG.md").read_bytes()


def test_a_bad_first_line_is_named_before_a_later_entry_s_bad_name(tmp_path, capsysbinary):
    # Every name is checked before any fragment is read.
    root = checkout(tmp_path)
    fragment(root, "12.md", "No bump line.")
    fragment(root, "notes.txt", "bump: patch", "", "Misnamed.")

    refused(root, capsysbinary, "changelog.d/notes.txt", NOT_A_FRAGMENT)


def test_two_bad_entries_name_the_first_in_collation_order(tmp_path, capsysbinary):
    # The C locale's collation is code-point order: B (0x42) before a.
    root = checkout(tmp_path)
    fragment(root, "a.txt", "bump: patch", "", "Misnamed.")
    fragment(root, "B.txt", "bump: patch", "", "Misnamed.")

    refused(root, capsysbinary, "changelog.d/B.txt", NOT_A_FRAGMENT)


def test_the_first_malformed_fragment_in_issue_order_is_named(tmp_path, capsysbinary):
    root = checkout(tmp_path)
    fragment(root, "9.md", "bump: patch", "", "## A heading.")
    fragment(root, "10.md", "No bump line.")

    refused(root, capsysbinary, "changelog.d/9.md", heading_problem(3, "## A heading."))


def test_only_the_version_line_is_edited_other_lines_with_the_old_version_untouched(
        tmp_path, capsysbinary):
    root = checkout(tmp_path)
    data = (b'{\n  "description": "since \\"4.5.6\\"",\n  "version": "4.5.6",\n'
            b'  "engines": "4.5.6"\n}')
    for name in MANIFESTS:
        put(root, name, data)
    fragment(root, "12.md", "bump: patch", "", "Kept.")

    assert bump(root, capsysbinary) == (0, b"4.5.7\n", b"")
    assert [(root / name).read_bytes() for name in MANIFESTS] == [
        data.replace(b'"version": "4.5.6"', b'"version": "4.5.7"')] * 2


# --- a write or delete that fails after the checks --------------------------------

def test_a_changelog_write_that_fails_stops_at_once_the_manifests_left_written(
        tmp_path, capsysbinary, monkeypatch):
    root = checkout(tmp_path)
    fragment(root, "12.md", "bump: patch", "", "Unwritten.")
    failing_open(monkeypatch, root / "CHANGELOG.md", "w")

    assert bump(root, capsysbinary) == (
        1, b"", b"version-bump: CHANGELOG.md: Permission denied\n")
    assert tree(root) == {
        ".antigravity-plugin/plugin.json": manifest("4.5.7"),
        ".claude-plugin/plugin.json": manifest("4.5.7"),
        "CHANGELOG.md": changelog("4.5.6"),
        "changelog.d/12.md": b"bump: patch\n\nUnwritten.\n"}


def test_a_fragment_delete_that_fails_stops_at_once_naming_it(
        tmp_path, capsysbinary, monkeypatch):
    root = checkout(tmp_path)
    fragment(root, "11.md", "bump: patch", "", "Kept.")
    fragment(root, "12.md", "bump: patch", "", "Deleted.")
    refuse(monkeypatch, "remove", root / "changelog.d" / "11.md")

    assert bump(root, capsysbinary) == (
        1, b"", b"version-bump: changelog.d/11.md: Permission denied\n")
    assert sorted(p.name for p in (root / "changelog.d").iterdir()) == ["11.md", "12.md"]
    assert version_of(root) == "4.5.7"


# --- the entry script -------------------------------------------------------------

ENTRY = Path(__file__).resolve().parents[2] / "version-bump.py"


def run_entry(root, *argv, **env):
    """Runs `python3 scripts/version-bump.py <argv>` from <root>, as the Action
    runs it, with <env> over the environment: the finished process."""
    return subprocess.run(
        [sys.executable, str(ENTRY)] + list(argv), cwd=str(root),
        env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1", **env),
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)


def test_the_entry_bumps_the_checkout_it_runs_from_ignoring_its_arguments(tmp_path):
    root = checkout(tmp_path)
    fragment(root, "12.md", "bump: minor", "", "From the Action.")

    run = run_entry(root, "--ignored", "argument")

    assert (run.stdout, run.stderr, run.returncode) == (b"4.6.0\n", b"", 0)
    assert top_heading(root) == "## 4.6.0"
    assert list((root / "changelog.d").iterdir()) == []


def test_the_entry_refuses_with_its_one_line_and_exit_1(tmp_path):
    root = beside_a_good_one(tmp_path)
    (root / "CHANGELOG.md").unlink()

    run = run_entry(root)

    assert (run.stdout, run.stderr, run.returncode) == (
        b"", b"version-bump: CHANGELOG.md: missing\n", 1)


@pytest.mark.skipif(not has_locale("en_US.UTF-8"), reason="needs the en_US.UTF-8 locale")
def test_the_entry_names_the_first_bad_entry_in_the_locale_s_collation(tmp_path):
    # en_US.UTF-8 puts a before B, where code points put B (0x42) first.
    root = checkout(tmp_path)
    fragment(root, "B.txt", "bump: patch", "", "Misnamed.")
    fragment(root, "a.txt", "bump: patch", "", "Misnamed.")

    run = run_entry(root, LC_ALL="en_US.UTF-8")

    assert (run.stderr, run.returncode) == (
        b"version-bump: changelog.d/a.txt: %s\n" % NOT_A_FRAGMENT.encode(), 1)
