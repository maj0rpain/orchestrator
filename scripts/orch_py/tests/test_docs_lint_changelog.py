"""The docs linter's changelog rules, orch.docs_lint.changelog, in process:
scan_changelog on tmp_path roots, and scan_changelog_fragments on tmp_path
git repos, its parent lookup faked with FakeGh. Every fixture self-test the
bash rules held carries over; each test asserts only what a rule returns."""
from __future__ import annotations

import pytest

from conftest import answered, committed, git_repo, run_git, write
from orch import docs_lint
from orch.docs_lint.changelog import scan_changelog, scan_changelog_fragments
from orch.docs_lint.checks import Header
from orch.docs_lint.registry import CHECKS
from orch.gh_fake import FakeGh
from orch.git import FakeGit
from orch.repo import RepoPin

MANIFESTS = (".claude-plugin/plugin.json", ".antigravity-plugin/plugin.json")


def manifest(version):
    """A plugin.json carrying <version>, or no version when it is empty."""
    if not version:
        return '{\n  "name": "x"\n}\n'
    return '{\n  "name": "x",\n  "version": "%s"\n}\n' % version


def changelog_root(root, version, *changelog):
    """<root> with both manifests carrying <version> (none when empty) and a
    CHANGELOG.md of the <changelog> lines: its path."""
    for name in MANIFESTS:
        write(root, name, raw=manifest(version))
    write(root, "CHANGELOG.md", *changelog)
    return root


@pytest.mark.parametrize("changelog, found", [
    (("# Changelog", "", "## 3.1.0", "", "Old."),
     "CHANGELOG.md: top entry is '## 3.1.0', not '## 3.2.0'"),
    (("# Changelog", "", "## 3.2.0", "", "## 3.1.0", "", "Old."),
     "CHANGELOG.md: the ## 3.2.0 entry is empty"),
    (("# Changelog", "", "## 3.2.0", "", "New.", "", "## 3.2.0", "", "Again."),
     "CHANGELOG.md: more than one ## 3.2.0 entry"),
    (("# Changelog",), "CHANGELOG.md: top entry is 'none', not '## 3.2.0'"),
], ids=["not the version", "empty entry", "duplicate heading", "no heading"])
def test_a_changelog_not_topped_by_one_non_empty_entry_for_the_version_is_flagged(
        tmp_path, changelog, found):
    assert scan_changelog(str(changelog_root(tmp_path, "3.2.0", *changelog))) == [found]


def test_a_missing_changelog_is_flagged(tmp_path):
    root = changelog_root(tmp_path, "3.2.0", "## 3.2.0", "", "New.")
    (root / "CHANGELOG.md").unlink()

    assert scan_changelog(str(root)) == ["CHANGELOG.md: missing, so it has no ## 3.2.0 entry"]


def test_a_plugin_json_with_no_version_is_flagged_alone(tmp_path):
    root = changelog_root(tmp_path, "", "# Changelog", "", "## 3.2.0", "", "New.")

    assert scan_changelog(str(root)) == [".claude-plugin/plugin.json: no version"]


def test_a_missing_antigravity_manifest_is_flagged(tmp_path):
    root = changelog_root(tmp_path, "3.2.0", "# Changelog", "", "## 3.2.0", "", "New.")
    (root / MANIFESTS[1]).unlink()

    assert scan_changelog(str(root)) == [".antigravity-plugin/plugin.json: no version"]


def test_a_drifted_antigravity_version_is_flagged(tmp_path):
    root = changelog_root(tmp_path, "3.2.0", "# Changelog", "", "## 3.2.0", "", "New.")
    write(root, MANIFESTS[1], raw=manifest("3.1.0"))

    assert scan_changelog(str(root)) == [
        ".antigravity-plugin/plugin.json: version is '3.1.0', not '3.2.0'"
        " (.claude-plugin/plugin.json)"]


def test_a_changelog_topped_by_a_non_empty_entry_for_the_version_is_spared(tmp_path):
    root = changelog_root(tmp_path, "3.2.0", "# Changelog", "", "## 3.2.0  ", "", "New.", "",
                          "### Detail", "", "## 3.1.0", "", "Old.")

    assert scan_changelog(str(root)) == []


def test_an_entry_holding_only_a_deeper_heading_is_not_empty(tmp_path):
    root = changelog_root(tmp_path, "3.2.0", "## 3.2.0", "### Detail", "## 3.1.0")

    assert scan_changelog(str(root)) == []


# --- the fragment rule ---------------------------------------------------------

BUMPED_BY_HAND = "; the version-bump Action bumps it on merge"


@pytest.fixture
def repo(tmp_path):
    """A git repo whose main branch holds both manifests at 4.5.6, a
    CHANGELOG topped by ## 4.5.6, and one fragment not yet bumped,
    changelog.d/7.md; checked out on a pr branch made from main."""
    root = tmp_path / "repo"
    git_repo(root)
    run_git(root, "symbolic-ref", "HEAD", "refs/heads/main")
    changelog_root(root, "4.5.6", "# Changelog", "", "## 4.5.6", "", "Old.", "", "## 4.5.5", "",
                   "Older.")
    committed(root, {"changelog.d/7.md": "bump: patch\n\nMerged, not yet bumped.\n"}, "main")
    run_git(root, "checkout", "-qb", "pr")
    return root


@pytest.fixture
def gh(seed, store):
    """The gh fake, issues #12 and #13 in its store with no parent."""
    for n in (12, 13):
        seed.issue(n, "open")
    return FakeGh(str(store), {}, sleep=lambda _: None)


def fragments(repo, gh, base="main", no_bump=""):
    """The fragment rule's findings for <repo> against <base>."""
    scratch = repo.parent / "scratch"
    scratch.mkdir(exist_ok=True)
    return scan_changelog_fragments(str(repo), base, no_bump, str(scratch), gh)


def commit(repo, files):
    """Commits the files named (None removing one) on <repo>'s branch."""
    committed(repo, files, "change")


def fragment(name, *lines):
    """changelog.d/<name> holding <lines>, for commit."""
    return {"changelog.d/" + name: "".join(line + "\n" for line in lines)}


def test_one_well_formed_new_fragment_is_spared(repo, gh):
    commit(repo, fragment("12.md", "bump: minor", "", "A new feature."))

    assert fragments(repo, gh) == []


def test_a_pr_with_no_new_fragment_is_flagged(repo, gh):
    commit(repo, {"CHANGELOG.md": (repo / "CHANGELOG.md").read_text() + "More.\n"})

    assert fragments(repo, gh) == [
        "changelog.d/: no changelog fragment added; add one, changelog.d/<issue>.md"]


def test_a_pr_adding_two_fragments_is_flagged_naming_both(repo, gh):
    commit(repo, dict(fragment("12.md", "bump: minor", "", "A feature."),
                      **fragment("13.md", "bump: patch", "", "A fix.")))

    assert fragments(repo, gh) == [
        "changelog.d/: 2 changelog fragments added, not one: changelog.d/12.md changelog.d/13.md"]


@pytest.mark.parametrize("lines, found", [
    (("bump: big", "", "A new feature."),
     "its first line is not 'bump: patch', 'bump: minor' or 'bump: major'"),
    (("bump: patch",), "it has no prose after its bump: line"),
    (("bump: patch", "", "## Breaking", "", "The foo flag is gone."),
     "line 3 is a heading ('## Breaking'); its prose holds no heading, since the release adds"
     " the entry's one ## heading"),
], ids=["unknown level", "no prose", "a heading"])
def test_a_malformed_fragment_is_flagged_with_the_version_bump_script_s_message(
        repo, gh, lines, found):
    commit(repo, fragment("12.md", *lines))

    assert fragments(repo, gh) == ["changelog.d/12.md: " + found]


def test_a_misnamed_fragment_is_flagged_naming_it(repo, gh):
    commit(repo, fragment("fix-12.md", "bump: patch", "", "A fix."))

    assert fragments(repo, gh) == ["changelog.d/fix-12.md: not named <issue>.md, <issue> all digits"]


@pytest.mark.parametrize("name", MANIFESTS)
def test_a_changed_manifest_version_is_flagged(repo, gh, name):
    commit(repo, dict({name: manifest("4.5.7")}, **fragment("12.md", "bump: patch", "", "A fix.")))

    assert fragments(repo, gh) == [name + ": version changed from 4.5.6 to 4.5.7" + BUMPED_BY_HAND]


@pytest.fixture
def no_antigravity(repo):
    """<repo> with main holding no .antigravity-plugin/plugin.json, back on a
    fresh pr branch."""
    run_git(repo, "checkout", "-q", "main")
    commit(repo, {MANIFESTS[1]: None})
    run_git(repo, "checkout", "-qB", "pr")
    return repo


def test_introducing_the_antigravity_manifest_at_main_s_version_is_spared(no_antigravity, gh):
    commit(no_antigravity, dict({MANIFESTS[1]: manifest("4.5.6")},
                                **fragment("12.md", "bump: minor", "", "Add Antigravity.")))

    assert fragments(no_antigravity, gh) == []


def test_introducing_the_antigravity_manifest_at_another_version_is_flagged(no_antigravity, gh):
    commit(no_antigravity, dict({MANIFESTS[1]: manifest("4.6.0")},
                                **fragment("12.md", "bump: minor", "", "Add Antigravity.")))

    assert fragments(no_antigravity, gh) == [
        ".antigravity-plugin/plugin.json: initial version 4.6.0 does not match"
        " .claude-plugin/plugin.json (4.5.6)"]


@pytest.mark.parametrize("old, new, heading", [
    ("## 4.5.6\n", "## 4.5.7\n\nNew.\n\n## 4.5.6\n", "## 4.5.7"),
    ("Older.\n", "Older.\n\n## 4.5.5\n\nAgain.\n", "## 4.5.5"),
], ids=["a new heading", "a second copy of one"])
def test_an_added_changelog_heading_is_flagged(repo, gh, old, new, heading):
    text = (repo / "CHANGELOG.md").read_text().replace(old, new)
    commit(repo, dict({"CHANGELOG.md": text}, **fragment("12.md", "bump: patch", "", "A fix.")))

    assert fragments(repo, gh) == [
        "CHANGELOG.md: %s added; the version-bump Action adds the entry on merge" % heading]


def test_added_headings_are_flagged_in_byte_order(repo, gh):
    text = (repo / "CHANGELOG.md").read_text().replace(
        "## 4.5.6\n", "## b\n\nB.\n\n## B\n\nB.\n\n## a\n\nA.\n\n## 4.5.6\n")
    commit(repo, dict({"CHANGELOG.md": text}, **fragment("12.md", "bump: patch", "", "A fix.")))

    assert [line.split(" ")[2] for line in fragments(repo, gh)] == ["B", "a", "b"]


def test_an_edit_to_an_older_changelog_entry_is_spared(repo, gh):
    text = (repo / "CHANGELOG.md").read_text().replace("Older.", "Older, reworded.")
    commit(repo, dict({"CHANGELOG.md": text}, **fragment("12.md", "bump: patch", "", "A fix.")))

    assert fragments(repo, gh) == []


@pytest.mark.parametrize("change, found", [
    ("bump: patch\n\nMerged, not yet bumped.\nReworded.\n", "modified"),
    (None, "deleted"),
])
def test_an_existing_fragment_changed_is_flagged(repo, gh, change, found):
    commit(repo, dict({"changelog.d/7.md": change},
                      **fragment("12.md", "bump: patch", "", "A fix.")))

    assert fragments(repo, gh) == ["changelog.d/7.md: an existing fragment is " + found]


def test_with_no_version_bump_a_pr_with_no_fragment_is_spared(repo, gh):
    commit(repo, {"CHANGELOG.md": (repo / "CHANGELOG.md").read_text() + "More.\n"})

    assert fragments(repo, gh, no_bump="1") == []


def test_with_no_version_bump_a_changed_version_is_still_flagged(repo, gh):
    commit(repo, {MANIFESTS[0]: manifest("4.5.7")})

    assert fragments(repo, gh, no_bump="1") == [
        ".claude-plugin/plugin.json: version changed from 4.5.6 to 4.5.7" + BUMPED_BY_HAND]


@pytest.mark.parametrize("base", ["no-such-ref", ""])
def test_a_base_with_no_merge_base_is_flagged_alone_naming_it(repo, gh, base):
    commit(repo, {MANIFESTS[0]: manifest("4.5.7")})

    assert fragments(repo, gh, base=base) == [
        "CHANGELOG_BASE: no merge-base with HEAD for '%s'" % base]


@pytest.fixture
def gitkeep(repo):
    """<repo> with changelog.d/.gitkeep on main, back on a fresh pr branch."""
    run_git(repo, "checkout", "-q", "main")
    commit(repo, {"changelog.d/.gitkeep": ""})
    run_git(repo, "checkout", "-qB", "pr")
    return repo


def test_an_added_gitkeep_beside_one_well_formed_fragment_is_spared(repo, gh):
    commit(repo, dict({"changelog.d/.gitkeep": ""},
                      **fragment("12.md", "bump: patch", "", "A fix.")))

    assert fragments(repo, gh) == []


@pytest.mark.parametrize("change, found", [(None, "deleted"), ("kept\n", "modified")])
def test_a_changed_gitkeep_is_flagged_with_its_own_message(gitkeep, gh, change, found):
    commit(gitkeep, dict({"changelog.d/.gitkeep": change},
                         **fragment("12.md", "bump: patch", "", "A fix.")))

    assert fragments(gitkeep, gh) == ["changelog.d/.gitkeep: %s; version-bump.py keeps it" % found]


LOOKUP_FAILED = ("changelog.d/12.md: looking up #12's parent issue failed (gh api), so the"
                 " fragment's name is unchecked")


@pytest.fixture
def well_named(repo):
    """<repo> whose PR adds the one well-formed fragment changelog.d/12.md."""
    commit(repo, fragment("12.md", "bump: patch", "", "A fix."))
    return repo


def test_a_fragment_named_for_a_sub_issue_is_flagged_naming_its_parent(well_named, gh, seed):
    seed.issue(10, "open")
    seed.sub_issue(10, 12)

    assert fragments(well_named, gh) == [
        "changelog.d/12.md: #12 is a sub-issue of #10; name the fragment for the PR's issue,"
        " never a ticket"]


def test_a_repo_pin_that_does_not_resolve_is_a_failed_lookup(well_named, store):
    unpinned = FakeGh(str(store), {}, pin=RepoPin({}, FakeGit()), sleep=lambda _: None)

    assert fragments(well_named, unpinned) == [LOOKUP_FAILED]


def test_a_failed_parent_lookup_is_flagged(well_named, gh, seed):
    seed.fail("adapter_issue_parent", "HTTP 502: Bad Gateway")

    assert fragments(well_named, gh) == [LOOKUP_FAILED]


def test_with_no_version_bump_no_parent_lookup_runs(well_named, gh, seed):
    seed.fail("adapter_issue_parent", "HTTP 502: Bad Gateway")

    assert fragments(well_named, gh, no_bump="1") == []


# --- the registry's changelog checks, through the CLI ---------------------------

SKIPPED = "  ok   the changelog fragment rule skipped (CHANGELOG_BASE unset)\n"
FRAGMENT_LABEL = "the PR adds one changelog fragment and bumps nothing by hand"


@pytest.fixture
def lint_env(tmp_path, monkeypatch):
    """The environment a registry run reads: TMPDIR its own, quiet off, and
    neither fragment switch set."""
    (tmp_path / "tmp").mkdir()
    monkeypatch.setenv("TMPDIR", str(tmp_path / "tmp"))
    for name in ("ORCH_TEST_QUIET", "CHANGELOG_BASE", "NO_VERSION_BUMP"):
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


def section(header):
    """The registry's section under <header>: the header and the checks up to
    the next one."""
    start = CHECKS.index(Header(header))
    rest = [i for i, item in enumerate(CHECKS) if i > start and isinstance(item, Header)]
    return CHECKS[start:rest[0] if rest else len(CHECKS)]


def test_the_full_run_checks_the_changelog_then_skips_the_fragment_rule_with_no_base(
        repo, lint_env, capsys):
    checks = section("version and CHANGELOG (CLAUDE.md Versioning)")

    assert answered(capsys, docs_lint.main([], str(repo), checks)) == (
        0, "\nversion and CHANGELOG (CLAUDE.md Versioning)\n"
           "  ok   both plugin.json manifests carry CHANGELOG.md's top entry version\n"
           + SKIPPED + "\n2 passed, 0 failed\n", "")


def test_base_rules_with_no_base_prints_the_skip_alone(repo, lint_env, capsys):
    assert answered(capsys, docs_lint.main(["--base-rules"], str(repo))) == (
        0, SKIPPED + "\n1 passed, 0 failed\n", "")


def test_base_rules_judges_the_pr_against_changelog_base_its_lookup_through_the_adapter(
        well_named, lint_env, capsys, seed, store):
    seed.issue(10, "open")
    seed.issue(12, "open")
    seed.sub_issue(10, 12)
    lint_env.setenv("CHANGELOG_BASE", "main")
    lint_env.setenv("ORCH_GH_FAKE_STORE", str(store))
    lint_env.setenv("GH_REPO", "o/r")

    assert answered(capsys, docs_lint.main(["--base-rules"], str(well_named))) == (
        1, "  FAIL %s\n     changelog.d/12.md: #12 is a sub-issue of #10; name the fragment for"
           " the PR's issue, never a ticket\n\n0 passed, 1 failed\n" % FRAGMENT_LABEL, "")


def test_base_rules_honours_no_version_bump(repo, lint_env, capsys):
    lint_env.setenv("CHANGELOG_BASE", "main")
    lint_env.setenv("NO_VERSION_BUMP", "1")

    assert answered(capsys, docs_lint.main(["--base-rules"], str(repo))) == (
        0, "  ok   %s\n\n1 passed, 0 failed\n" % FRAGMENT_LABEL, "")
