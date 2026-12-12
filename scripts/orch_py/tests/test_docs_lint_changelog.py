"""The docs linter's changelog rules, orch.docs_lint.changelog, in process:
scan_changelog on tmp_path roots, and scan_changelog_fragments on tmp_path
git repos, its parent lookup faked with FakeGh. Each test asserts only what a
rule returns."""
from __future__ import annotations

import shutil

import pytest

from conftest import (answered, committed, git_repo, lines, lint_section, run_git, tip, unreadable,
                      write)
from orch import docs_lint
from orch.docs_lint.changelog import scan_changelog, scan_changelog_fragments
from orch.gh_fake import FakeGh
from orch.git import FakeGit, Git, GitFailure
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


def test_a_changelog_that_cannot_be_read_is_reported_and_its_entry_unjudged(tmp_path,
                                                                          monkeypatch):
    root = changelog_root(tmp_path, "3.2.0", "# Changelog", "", "## 3.2.0", "", "New.")
    unreadable(monkeypatch, str(root / "CHANGELOG.md"))

    assert scan_changelog(str(root)) == [
        "CHANGELOG.md: could not be read, so its ## 3.2.0 entry is unchecked"]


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


@pytest.mark.parametrize("changelog", [
    ("# Changelog", "", "```markdown", "## 3.1.0", "```", "", "## 3.2.0", "", "New."),
    ("# Changelog", "", "## 3.2.0", "", "New.", "", "```markdown", "## 3.2.0", "```"),
], ids=["above the top entry", "a second copy of it"])
def test_a_fenced_version_heading_is_no_changelog_entry(tmp_path, changelog):
    assert scan_changelog(str(changelog_root(tmp_path, "3.2.0", *changelog))) == []


# --- the fragment rule ---------------------------------------------------------

BUMPED_BY_HAND = "; the version-bump Action bumps it on merge"


@pytest.fixture(scope="module")
def repo_template(tmp_path_factory):
    """A git repo whose main branch holds both manifests at 4.5.6, a
    CHANGELOG topped by ## 4.5.6, and one fragment not yet bumped,
    changelog.d/7.md; checked out on a pr branch made from main. Built once
    per module, for repo to copy: its root."""
    root = tmp_path_factory.mktemp("changelog") / "repo"
    git_repo(root)
    run_git(root, "symbolic-ref", "HEAD", "refs/heads/main")
    changelog_root(root, "4.5.6", "# Changelog", "", "## 4.5.6", "", "Old.", "", "## 4.5.5",
                   "", "Older.")
    committed(root, {"changelog.d/7.md": "bump: patch\n\nMerged, not yet bumped.\n"}, "main")
    run_git(root, "checkout", "-qb", "pr")
    return root


@pytest.fixture
def repo(tmp_path, repo_template):
    """A copy of <repo_template> of this test's own, to change: its root."""
    root = tmp_path / "repo"
    shutil.copytree(str(repo_template), str(root), symlinks=True)
    return root


@pytest.fixture
def gh(seed, store):
    """The gh fake, issues #12 and #13 in its store with no parent."""
    for n in (12, 13):
        seed.issue(n, "open")
    return FakeGh(str(store), {}, sleep=lambda _: None)


def fragments(repo, gh, base="main", no_bump=""):
    """The fragment rule's findings for <repo> against <base>."""
    return scan_changelog_fragments(str(repo), base, no_bump, gh)


def commit(repo, files):
    """Commits the files named (None removing one) on <repo>'s branch."""
    committed(repo, files, "change")


def fragment(name, *texts):
    """changelog.d/<name> holding <texts> as its lines, for commit."""
    return {"changelog.d/" + name: lines(*texts)}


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


@pytest.mark.parametrize("fragment_lines, found", [
    (("bump: big", "", "A new feature."),
     "its first line is not 'bump: patch', 'bump: minor' or 'bump: major'"),
    (("bump: patch",), "it has no prose after its bump: line"),
    (("bump: patch", "", "## Breaking", "", "The foo flag is gone."),
     "line 3 is a heading ('## Breaking'); its prose holds no heading, since the release adds"
     " the entry's one ## heading"),
], ids=["unknown level", "no prose", "a heading"])
def test_a_malformed_fragment_is_flagged_with_the_version_bump_script_s_message(
        repo, gh, fragment_lines, found):
    commit(repo, fragment("12.md", *fragment_lines))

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


def test_a_fenced_heading_added_to_the_changelog_is_spared(repo, gh):
    text = (repo / "CHANGELOG.md").read_text().replace(
        "Older.\n", "Older.\n\n```markdown\n## 4.5.7\n```\n")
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


def unshowable(monkeypatch, *specs):
    """Git.show_at failing for the <specs> (<rev>:<path>) alone, every other
    spec shown as git shows it."""
    show_at = Git.show_at

    def shown(git, checkout, asked):
        if asked in specs:
            return GitFailure(128, "fatal: unreadable\n")
        return show_at(git, checkout, asked)
    monkeypatch.setattr(Git, "show_at", shown)


def could_not_show(path, where, what):
    """The fragment rule's finding for <path> git could not show at <where>."""
    return "%s: git could not show it at %s, so %s is unchecked" % (path, where, what)


def merge_base(repo):
    """The merge-base of <repo>'s pr branch with main: main's tip."""
    return tip(repo, "main")


@pytest.mark.parametrize("start, files, where, path, what", [
    ("no_antigravity", {MANIFESTS[1]: manifest("4.5.6")}, "the merge-base", MANIFESTS[0],
     "its version"),
    ("repo", {MANIFESTS[1]: manifest("4.6.0")}, "the merge-base", MANIFESTS[1], "its version"),
    ("repo", {}, "HEAD", MANIFESTS[1], "its version"),
    ("repo", {"CHANGELOG.md": lines("# Changelog", "", "## 4.5.7", "", "New.", "", "## 4.5.6",
                                    "", "Old.")},
     "HEAD", "CHANGELOG.md", "its headings"),
    ("repo", {}, "the merge-base", "CHANGELOG.md", "its headings"),
], ids=["plugin.json at the merge-base", "antigravity at the merge-base", "antigravity at HEAD",
        "CHANGELOG.md at HEAD", "CHANGELOG.md at the merge-base"])
def test_a_file_git_cannot_show_is_flagged_and_its_check_skipped(
        request, gh, monkeypatch, start, files, where, path, what):
    repo = request.getfixturevalue(start)
    commit(repo, dict(files, **fragment("12.md", "bump: patch", "", "A fix.")))
    unshowable(monkeypatch, "%s:%s" % (merge_base(repo) if where != "HEAD" else "HEAD", path))

    assert fragments(repo, gh) == [could_not_show(path, where, what)]


def test_a_plugin_json_git_cannot_show_at_head_still_feeds_the_antigravity_initial_version(
        no_antigravity, gh, monkeypatch):
    commit(no_antigravity, dict({MANIFESTS[1]: manifest("4.6.0")},
                                **fragment("12.md", "bump: minor", "", "Add Antigravity.")))
    unshowable(monkeypatch, "HEAD:" + MANIFESTS[0])

    assert fragments(no_antigravity, gh) == [
        could_not_show(MANIFESTS[0], "HEAD", "its version"),
        ".antigravity-plugin/plugin.json: initial version 4.6.0 does not match"
        " .claude-plugin/plugin.json (4.5.6)"]


def test_a_revision_git_cannot_list_is_a_failed_read_never_an_absent_path(
        no_antigravity, gh, monkeypatch):
    commit(no_antigravity, dict({MANIFESTS[1]: manifest("4.5.6")},
                                **fragment("12.md", "bump: minor", "", "Add Antigravity.")))
    base = merge_base(no_antigravity)
    tree_names = Git.tree_names

    def listed(git, rev, path):
        return None if rev == base else tree_names(git, rev, path)
    monkeypatch.setattr(Git, "tree_names", listed)

    assert fragments(no_antigravity, gh) == [
        could_not_show(MANIFESTS[1], "the merge-base", "its version")]


def test_an_unreadable_changelog_beside_a_hand_bumped_version_reports_both(
        repo, gh, monkeypatch):
    commit(repo, dict({MANIFESTS[0]: manifest("4.5.7")},
                      **fragment("12.md", "bump: patch", "", "A fix.")))
    unshowable(monkeypatch, "HEAD:CHANGELOG.md")

    assert fragments(repo, gh) == [
        MANIFESTS[0] + ": version changed from 4.5.6 to 4.5.7" + BUMPED_BY_HAND,
        could_not_show("CHANGELOG.md", "HEAD", "its headings")]


def test_a_changelog_git_cannot_show_at_either_revision_reports_the_merge_base_first(
        well_named, gh, monkeypatch):
    unshowable(monkeypatch, "HEAD:CHANGELOG.md", merge_base(well_named) + ":CHANGELOG.md")

    assert fragments(well_named, gh) == [
        could_not_show("CHANGELOG.md", "the merge-base", "its headings"),
        could_not_show("CHANGELOG.md", "HEAD", "its headings")]


def test_an_unreadable_fragment_named_for_a_sub_issue_reports_both(
        well_named, gh, seed, monkeypatch):
    seed.issue(10, "open")
    seed.sub_issue(10, 12)
    unshowable(monkeypatch, "HEAD:changelog.d/12.md")

    assert fragments(well_named, gh) == [
        could_not_show("changelog.d/12.md", "HEAD", "the fragment"),
        "changelog.d/12.md: #12 is a sub-issue of #10; name the fragment for the PR's issue,"
        " never a ticket"]


@pytest.mark.parametrize("no_bump", ["", "1"], ids=["a fragment required", "no version bump"])
def test_a_changelog_d_diff_git_cannot_make_skips_only_the_fragment_checks(
        well_named, gh, monkeypatch, no_bump):
    text = (well_named / "CHANGELOG.md").read_text().replace("## 4.5.6\n",
                                                             "## 4.5.7\n\nNew.\n\n## 4.5.6\n")
    commit(well_named, {MANIFESTS[0]: manifest("4.5.7"), "CHANGELOG.md": text})
    monkeypatch.setattr(Git, "name_status", lambda git, old, new, path: None)

    assert fragments(well_named, gh, no_bump=no_bump) == [
        "changelog.d/: git could not diff it against the merge-base, so its fragments are"
        " unchecked",
        MANIFESTS[0] + ": version changed from 4.5.6 to 4.5.7" + BUMPED_BY_HAND,
        "CHANGELOG.md: ## 4.5.7 added; the version-bump Action adds the entry on merge"]


def test_a_changelog_deleted_by_the_pr_reads_as_no_lines(repo, gh):
    commit(repo, dict({"CHANGELOG.md": None}, **fragment("12.md", "bump: patch", "", "A fix.")))

    assert fragments(repo, gh) == []


# --- the registry's changelog checks, through the CLI ---------------------------

SKIPPED = "  ok   the changelog fragment rule skipped (CHANGELOG_BASE unset)\n"
FRAGMENT_LABEL = "the PR adds one changelog fragment and bumps nothing by hand"


def test_the_full_run_checks_the_changelog_then_skips_the_fragment_rule_with_no_base(
        repo, lint_env, capsys):
    checks = lint_section("version and CHANGELOG (CLAUDE.md Versioning)")

    assert answered(capsys, docs_lint.main([], str(repo), checks)) == (
        0, "\nversion and CHANGELOG (CLAUDE.md Versioning)\n"
           "  ok   both plugin.json manifests carry CHANGELOG.md's top entry version\n"
           + SKIPPED + "\n2 passed, 0 failed\n", "")


def test_base_rules_judges_the_pr_against_changelog_base_its_lookup_through_the_adapter(
        well_named, lint_env, capsys, seed, store, monkeypatch):
    seed.issue(10, "open")
    seed.issue(12, "open")
    seed.sub_issue(10, 12)
    monkeypatch.setenv("CHANGELOG_BASE", "main")
    monkeypatch.setenv("ORCH_GH_FAKE_STORE", str(store))
    monkeypatch.setenv("GH_REPO", "o/r")

    assert answered(capsys, docs_lint.main(["--base-rules"], str(well_named))) == (
        1, "  FAIL %s\n     changelog.d/12.md: #12 is a sub-issue of #10; name the fragment for"
           " the PR's issue, never a ticket\n\n0 passed, 1 failed\n" % FRAGMENT_LABEL, "")


def test_base_rules_honours_no_version_bump(repo, lint_env, capsys, monkeypatch):
    monkeypatch.setenv("CHANGELOG_BASE", "main")
    monkeypatch.setenv("NO_VERSION_BUMP", "1")

    assert answered(capsys, docs_lint.main(["--base-rules"], str(repo))) == (
        0, "  ok   %s\n\n1 passed, 0 failed\n" % FRAGMENT_LABEL, "")
