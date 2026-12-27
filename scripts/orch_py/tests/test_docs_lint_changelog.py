"""The docs linter's changelog rules, orch.docs_lint.changelog, in process:
scan_changelog on tmp_path roots, and scan_changelog_fragments on git
repositories under pytest's temporary directories - most a private copy per
test of a template built once for this file, the read-only one built once and
shared - its parent lookup faked with FakeGh. Each test asserts only what a
rule returns, or what a --base-rules run prints and exits with, and the
foreign-parent test also asserts the warning on stderr."""
from __future__ import annotations

import shutil

import pytest

from conftest import (FOREIGN_PARENT_NONE, answered, committed, fake, git_repo, lines, run_git,
                      tip, unreadable, write)
from orch import docs_lint
from orch.docs_lint.changelog import scan_changelog, scan_changelog_fragments
from orch.gh_fake import FakeGh
from orch.git import Git, GitFailure
from orch.git_fake import FakeGit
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


def test_an_unreadable_changelog_is_reported_in_place_of_its_entry(tmp_path, monkeypatch):
    root = changelog_root(tmp_path, "3.2.0", "## 3.1.0", "", "Old.")
    unreadable(monkeypatch, str(root / "CHANGELOG.md"))

    assert scan_changelog(str(root)) == [
        "CHANGELOG.md: could not be read, so its ## 3.2.0 entry is unchecked"]


def test_a_changelog_holding_a_nul_byte_draws_the_line_it_draws_without_it(tmp_path):
    root = changelog_root(tmp_path, "3.2.0", "## 3.1.0", "", "Old.", "\0")

    assert scan_changelog(str(root)) == [
        "CHANGELOG.md: top entry is '## 3.1.0', not '## 3.2.0'"]


def test_an_empty_changelog_has_no_top_entry(tmp_path):
    assert scan_changelog(str(changelog_root(tmp_path, "3.2.0"))) == [
        "CHANGELOG.md: top entry is 'none', not '## 3.2.0'"]


def test_a_plugin_json_with_no_version_is_flagged_alone(tmp_path):
    root = changelog_root(tmp_path, "", "# Changelog", "", "## 3.2.0", "", "New.")

    assert scan_changelog(str(root)) == [".claude-plugin/plugin.json: no version"]


def test_a_missing_plugin_json_is_flagged_alone(tmp_path):
    root = changelog_root(tmp_path, "3.2.0", "# Changelog")
    (root / MANIFESTS[0]).unlink()

    assert scan_changelog(str(root)) == [".claude-plugin/plugin.json: missing"]


def test_an_unreadable_plugin_json_is_flagged_alone(tmp_path, monkeypatch):
    root = changelog_root(tmp_path, "3.2.0", "# Changelog")
    unreadable(monkeypatch, str(root / MANIFESTS[0]))

    assert scan_changelog(str(root)) == [
        ".claude-plugin/plugin.json: could not be read, so its version is unchecked"]


def test_an_antigravity_manifest_with_no_version_is_flagged(tmp_path):
    root = changelog_root(tmp_path, "3.2.0", "# Changelog", "", "## 3.2.0", "", "New.")
    write(root, MANIFESTS[1], raw="")

    assert scan_changelog(str(root)) == [".antigravity-plugin/plugin.json: no version"]


def test_a_missing_antigravity_manifest_is_flagged_and_the_changelog_still_judged(tmp_path):
    root = changelog_root(tmp_path, "3.2.0", "# Changelog", "", "## 3.2.0")
    (root / MANIFESTS[1]).unlink()

    assert scan_changelog(str(root)) == [
        ".antigravity-plugin/plugin.json: missing", "CHANGELOG.md: the ## 3.2.0 entry is empty"]


def test_an_unreadable_antigravity_manifest_is_flagged_and_the_changelog_still_judged(
        tmp_path, monkeypatch):
    root = changelog_root(tmp_path, "3.2.0", "# Changelog", "", "## 3.2.0")
    unreadable(monkeypatch, str(root / MANIFESTS[1]))

    assert scan_changelog(str(root)) == [
        ".antigravity-plugin/plugin.json: could not be read, so its version is unchecked",
        "CHANGELOG.md: the ## 3.2.0 entry is empty"]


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
NO_SEMVER = ': its "version" line holds no MAJOR.MINOR.PATCH version'
NO_SINGLE_LINE = ': it has no single "version" line'
# A manifest whose version line carries a second field after the version.
SECOND_FIELD = '{\n  "name": "x",\n  "version": "4.5.6", "license": "MIT"\n}\n'
# A manifest with a second line holding "version", besides its version line.
SECOND_LINE = '{\n  "name": "x",\n  "version": "4.5.6",\n  "keywords": ["version"]\n}\n'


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


def copied(template, directory):
    """A copy of the repository at <template>, made at <directory>/repo: its
    root."""
    root = directory / "repo"
    shutil.copytree(str(template), str(root), symlinks=True)
    return root


@pytest.fixture
def repo(tmp_path, repo_template):
    """A copy of <repo_template> of this test's own, to change: its root."""
    return copied(repo_template, tmp_path)


@pytest.fixture
def gh(seed):
    """The gh fake, issues #12 and #13 in its store with no parent."""
    for n in (12, 13):
        seed.issue(n, "open")
    return fake(seed)


def fragments(repo, gh, base="main", no_bump="", batch=False):
    """The fragment rule's findings for <repo> against <base>."""
    return scan_changelog_fragments(str(repo), base, no_bump, batch, gh)


def commit(repo, files):
    """Commits the files named (None removing one) on <repo>'s branch."""
    committed(repo, files, "change")


def fragment(name, *texts):
    """changelog.d/<name> holding <texts> as its lines, for commit."""
    return {"changelog.d/" + name: lines(*texts)}


def test_a_pr_with_no_new_fragment_is_flagged(repo, gh):
    commit(repo, {"CHANGELOG.md": (repo / "CHANGELOG.md").read_text() + "More.\n"})

    assert fragments(repo, gh) == [
        "changelog.d/: no changelog fragment added; add one, changelog.d/<issue>.md"]


def test_a_pr_adding_two_fragments_is_flagged_naming_both(two_fragments, gh):
    assert fragments(two_fragments, gh) == [
        "changelog.d/: 2 changelog fragments added, not one: changelog.d/12.md changelog.d/13.md"]


@pytest.mark.parametrize("batch", [False, True], ids=["one PR", "a merge batch's PR"])
def test_a_malformed_fragment_is_flagged_with_the_version_bump_script_s_message(
        repo, gh, batch):
    commit(repo, fragment("12.md", "bump: patch", "", "## Breaking", "", "The foo flag is gone."))

    assert fragments(repo, gh, batch=batch) == [
        "changelog.d/12.md: line 3 is a heading ('## Breaking'); its prose holds no heading,"
        " since the release adds the entry's one ## heading"]


def test_a_misnamed_fragment_is_flagged_naming_it(repo, gh):
    commit(repo, fragment("fix-12.md", "bump: patch", "", "A fix."))

    assert fragments(repo, gh) == ["changelog.d/fix-12.md: not named <issue>.md, <issue> all digits"]


@pytest.mark.parametrize("name", MANIFESTS)
def test_a_changed_manifest_version_is_flagged(repo, gh, name):
    commit(repo, dict({name: manifest("4.5.7")}, **fragment("12.md", "bump: patch", "", "A fix.")))

    assert fragments(repo, gh) == [name + ": version changed from 4.5.6 to 4.5.7" + BUMPED_BY_HAND]


def with_main_changed(template, directory, files):
    """A copy of the repository at <template>, made at <directory>/repo, with
    <files> committed on main as commit takes them, back on a fresh pr
    branch: its root."""
    root = copied(template, directory)
    run_git(root, "checkout", "-q", "main")
    commit(root, files)
    run_git(root, "checkout", "-qB", "pr")
    return root


@pytest.fixture(scope="module")
def no_antigravity_template(tmp_path_factory, repo_template):
    """<repo_template> with main holding no .antigravity-plugin/plugin.json,
    on a fresh pr branch. Built once per module, for no_antigravity to copy:
    its root."""
    return with_main_changed(repo_template, tmp_path_factory.mktemp("no-antigravity"),
                             {MANIFESTS[1]: None})


@pytest.fixture
def no_antigravity(tmp_path, no_antigravity_template):
    """A copy of <no_antigravity_template> of this test's own, to change: its
    root."""
    return copied(no_antigravity_template, tmp_path)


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


def test_an_edit_to_an_older_changelog_entry_adding_a_fenced_version_heading_is_spared(repo, gh):
    text = (repo / "CHANGELOG.md").read_text().replace(
        "Older.\n", "Older, reworded.\n\n```markdown\n## 4.5.7\n```\n")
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


def test_with_no_version_bump_a_refused_manifest_and_its_changed_version_are_still_flagged(
        repo, gh):
    commit(repo, {MANIFESTS[0]: SECOND_LINE.replace("4.5.6", "4.5.7")})

    assert fragments(repo, gh, no_bump="1") == [
        MANIFESTS[0] + NO_SINGLE_LINE,
        MANIFESTS[0] + ": version changed from 4.5.6 to 4.5.7" + BUMPED_BY_HAND]


def test_a_base_with_no_merge_base_is_flagged_alone_naming_it(repo, gh):
    # A manifest both refused and changed, neither of which is reported.
    commit(repo, {MANIFESTS[0]: SECOND_FIELD.replace("4.5.6", "4.5.7")})

    assert fragments(repo, gh, base="no-such-ref") == [
        "CHANGELOG_BASE: no merge-base with HEAD for 'no-such-ref'"]
    assert fragments(repo, gh, base="") == ["CHANGELOG_BASE: no merge-base with HEAD for ''"]


@pytest.fixture(scope="module")
def gitkeep_template(tmp_path_factory, repo_template):
    """<repo_template> with changelog.d/.gitkeep on main, on a fresh pr
    branch. Built once per module, for gitkeep to copy: its root."""
    return with_main_changed(repo_template, tmp_path_factory.mktemp("gitkeep"),
                             {"changelog.d/.gitkeep": ""})


@pytest.fixture
def gitkeep(tmp_path, gitkeep_template):
    """A copy of <gitkeep_template> of this test's own, to change: its
    root."""
    return copied(gitkeep_template, tmp_path)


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


@pytest.fixture(scope="module")
def well_named(tmp_path_factory, repo_template):
    """A copy of <repo_template> whose PR adds the one well-formed fragment
    changelog.d/12.md, built once per module and shared in place: its root.
    Never written to: a test that commits on top takes a private copy, as
    test_a_changelog_d_diff_git_cannot_make_skips_only_the_fragment_checks
    does."""
    root = copied(repo_template, tmp_path_factory.mktemp("well-named"))
    commit(root, fragment("12.md", "bump: patch", "", "A fix."))
    return root


def test_a_fragment_named_for_a_sub_issue_is_flagged_naming_its_parent(well_named, gh, seed):
    seed.issue(10, "open")
    seed.sub_issue(10, 12)

    assert fragments(well_named, gh) == [
        "changelog.d/12.md: #12 is a sub-issue of #10; name the fragment for the PR's issue,"
        " never a ticket"]


def test_a_fragment_named_for_an_issue_whose_parent_is_in_another_repository_is_spared(
        well_named, gh, seed, capsys):
    seed.foreign_parent(12, "other-owner/other-repo", 12)

    assert fragments(well_named, gh) == []
    assert capsys.readouterr().err == FOREIGN_PARENT_NONE % 12


def test_a_repo_pin_that_does_not_resolve_is_a_failed_lookup(well_named, store):
    unpinned = FakeGh(str(store), {}, pin=RepoPin({}, FakeGit()), sleep=lambda _: None)

    assert fragments(well_named, unpinned) == [LOOKUP_FAILED]


def test_a_failed_parent_lookup_is_flagged(well_named, gh, seed):
    seed.fail("adapter_issue_parent", "HTTP 502: Bad Gateway")

    assert fragments(well_named, gh) == [LOOKUP_FAILED]


@pytest.fixture(scope="module")
def two_fragments(tmp_path_factory, repo_template):
    """A copy of <repo_template> whose PR adds the well-formed fragments
    changelog.d/12.md and changelog.d/13.md, built once per module and shared
    in place, never written to: its root."""
    root = copied(repo_template, tmp_path_factory.mktemp("two-fragments"))
    commit(root, dict(fragment("12.md", "bump: minor", "", "A feature."),
                      **fragment("13.md", "bump: patch", "", "A fix.")))
    return root


def test_a_merge_batch_s_pr_with_no_new_fragment_is_spared(repo, gh):
    commit(repo, {"notes.md": "Notes.\n"})

    assert fragments(repo, gh, batch=True) == []


def test_each_fragment_of_a_merge_batch_s_pr_is_judged(repo, gh, seed):
    seed.issue(10, "open")
    seed.sub_issue(10, 13)
    commit(repo, dict(fragment("12.md", "bump: big", "", "A feature."),
                      **fragment("13.md", "bump: patch", "", "A fix."),
                      **fragment("notes.md", "Notes.")))

    malformed, *others = fragments(repo, gh, batch=True)

    assert malformed.startswith("changelog.d/12.md: ")
    assert others == [
        "changelog.d/13.md: #13 is a sub-issue of #10; name the fragment for the PR's issue,"
        " never a ticket",
        "changelog.d/notes.md: not named <issue>.md, <issue> all digits"]


def test_a_merge_batch_s_pr_changing_a_fragment_a_version_or_the_changelog_is_flagged(repo, gh):
    commit(repo, {"changelog.d/7.md": "bump: patch\n\nReworded.\n",
                  MANIFESTS[0]: manifest("4.5.7"),
                  "CHANGELOG.md": "## 4.5.7\n\n" + (repo / "CHANGELOG.md").read_text()})

    assert fragments(repo, gh, batch=True) == [
        "changelog.d/7.md: an existing fragment is modified",
        MANIFESTS[0] + ": version changed from 4.5.6 to 4.5.7" + BUMPED_BY_HAND,
        "CHANGELOG.md: ## 4.5.7 added; the version-bump Action adds the entry on merge"]


def adds_no_fragment(path):
    """The fragment rule's finding for <path>, added by a no-version-bump PR."""
    return path + ": a no-version-bump PR adds no fragment; remove the file or the label"


@pytest.mark.parametrize("name, fragment_lines", [
    ("notes.md", ("bump: patch", "", "A fix.")),
    ("12.md", ("bump: big", "", "A fix.")),
], ids=["misnamed", "malformed"])
def test_with_no_version_bump_an_added_file_is_flagged_alone_with_no_other_check(
        repo, gh, name, fragment_lines):
    commit(repo, fragment(name, *fragment_lines))

    assert fragments(repo, gh, no_bump="1") == [adds_no_fragment("changelog.d/" + name)]


def test_with_no_version_bump_a_well_formed_fragment_is_flagged_with_no_parent_lookup(
        well_named, gh, seed):
    seed.fail("adapter_issue_parent", "HTTP 502: Bad Gateway")

    assert fragments(well_named, gh, no_bump="1") == [adds_no_fragment("changelog.d/12.md")]


def test_with_no_version_bump_an_added_gitkeep_is_spared(repo, gh):
    commit(repo, {"changelog.d/.gitkeep": ""})

    assert fragments(repo, gh, no_bump="1") == []


def test_with_no_version_bump_added_files_follow_a_changed_fragment_in_the_diff_s_order(
        repo, gh):
    commit(repo, dict({"changelog.d/7.md": "bump: patch\n\nReworded.\n"},
                      **fragment("12.md", "bump: patch", "", "A fix."),
                      **fragment("notes.md", "Notes.")))

    assert fragments(repo, gh, no_bump="1") == [
        "changelog.d/7.md: an existing fragment is modified",
        adds_no_fragment("changelog.d/12.md"), adds_no_fragment("changelog.d/notes.md")]


def unshowable(monkeypatch, *specs):
    """Git.show failing for the <specs> (<rev>:<path>) alone, every other
    spec shown as git shows it."""
    show = Git.show

    def shown(git, asked):
        if asked in specs:
            return GitFailure(128, "fatal: unreadable\n")
        return show(git, asked)
    monkeypatch.setattr(Git, "show", shown)


def could_not_show(path, where, what):
    """The fragment rule's finding for <path> git could not show at <where>."""
    return "%s: git could not show it at %s, so %s is unchecked" % (path, where, what)


def merge_base(repo):
    """The merge-base of <repo>'s pr branch with main: main's tip."""
    return tip(repo, "main")


@pytest.mark.parametrize("start, files, where, path, what", [
    ("no_antigravity", {MANIFESTS[1]: manifest("4.5.6")}, "the merge-base", MANIFESTS[0],
     "its version"),
    ("repo", {"CHANGELOG.md": lines("# Changelog", "", "## 4.5.7", "", "New.", "", "## 4.5.6",
                                    "", "Old.")},
     "HEAD", "CHANGELOG.md", "its headings"),
], ids=["plugin.json at the merge-base", "CHANGELOG.md at HEAD"])
def test_a_file_git_cannot_show_is_flagged_and_its_check_skipped(
        request, gh, monkeypatch, start, files, where, path, what):
    repo = request.getfixturevalue(start)
    commit(repo, dict(files, **fragment("12.md", "bump: patch", "", "A fix.")))
    unshowable(monkeypatch, "%s:%s" % (merge_base(repo) if where != "HEAD" else "HEAD", path))

    assert fragments(repo, gh) == [could_not_show(path, where, what)]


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


def test_a_changelog_d_diff_git_cannot_make_skips_only_the_fragment_checks(
        well_named, tmp_path, gh, monkeypatch):
    repo = copied(well_named, tmp_path)
    text = (repo / "CHANGELOG.md").read_text().replace("## 4.5.6\n",
                                                       "## 4.5.7\n\nNew.\n\n## 4.5.6\n")
    commit(repo, {MANIFESTS[0]: SECOND_FIELD.replace("4.5.6", "4.5.7"), "CHANGELOG.md": text})
    monkeypatch.setattr(Git, "name_status", lambda git, old, new, path: None)

    assert fragments(repo, gh) == [
        "changelog.d/: git could not diff it against the merge-base, so its fragments are"
        " unchecked",
        MANIFESTS[0] + NO_SEMVER,
        MANIFESTS[0] + ": version changed from 4.5.6 to 4.5.7" + BUMPED_BY_HAND,
        "CHANGELOG.md: ## 4.5.7 added; the version-bump Action adds the entry on merge"]


@pytest.mark.parametrize("name, text, problem", [
    (MANIFESTS[0], SECOND_LINE, NO_SINGLE_LINE),
    (MANIFESTS[1], SECOND_FIELD, NO_SEMVER),
], ids=["claude, a second line", "antigravity, a second field"])
def test_a_manifest_version_bump_py_refuses_is_flagged_in_its_words(repo, gh, name, text,
                                                                    problem):
    commit(repo, dict({name: text}, **fragment("12.md", "bump: patch", "", "A fix.")))

    assert fragments(repo, gh) == [name + problem]


def test_a_refused_manifest_s_finding_comes_before_its_changed_version(repo, gh):
    commit(repo, dict({MANIFESTS[0]: SECOND_FIELD.replace("4.5.6", "4.5.7")},
                      **fragment("12.md", "bump: patch", "", "A fix.")))

    assert fragments(repo, gh) == [
        MANIFESTS[0] + NO_SEMVER,
        MANIFESTS[0] + ": version changed from 4.5.6 to 4.5.7" + BUMPED_BY_HAND]


def test_a_manifest_git_cannot_show_at_head_is_not_judged(repo, gh, monkeypatch):
    commit(repo, dict({MANIFESTS[0]: SECOND_LINE},
                      **fragment("12.md", "bump: patch", "", "A fix.")))
    unshowable(monkeypatch, "HEAD:" + MANIFESTS[0])

    assert fragments(repo, gh) == [could_not_show(MANIFESTS[0], "HEAD", "its version")]


@pytest.mark.parametrize("name", MANIFESTS)
def test_a_manifest_the_pr_deletes_has_no_single_version_line(repo, gh, name):
    commit(repo, dict({name: None}, **fragment("12.md", "bump: patch", "", "A fix.")))

    assert fragments(repo, gh) == [
        name + NO_SINGLE_LINE, name + ": version changed from 4.5.6 to " + BUMPED_BY_HAND]


def test_a_manifest_git_cannot_show_at_the_merge_base_is_still_judged_at_head(
        repo, gh, monkeypatch):
    commit(repo, dict({MANIFESTS[0]: SECOND_FIELD},
                      **fragment("12.md", "bump: patch", "", "A fix.")))
    unshowable(monkeypatch, "%s:%s" % (merge_base(repo), MANIFESTS[0]))

    assert fragments(repo, gh) == [
        MANIFESTS[0] + NO_SEMVER, could_not_show(MANIFESTS[0], "the merge-base", "its version")]


def test_a_changelog_deleted_by_the_pr_reads_as_no_lines(repo, gh):
    commit(repo, dict({"CHANGELOG.md": None}, **fragment("12.md", "bump: patch", "", "A fix.")))

    assert fragments(repo, gh) == []


# --- the registry's changelog checks, through the CLI ---------------------------

FRAGMENT_LABEL = "the PR adds one changelog fragment and bumps nothing by hand"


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


THIS_REPO = "o/r"


def pr_event(monkeypatch, store, head_ref, head_repo=THIS_REPO, base_repo=THIS_REPO):
    """The environment the fragment workflow gives a run on the PR from
    <head_ref> of <head_repo> into <base_repo>, a value of None left unset;
    the adapter's fake reads <store>."""
    monkeypatch.setenv("CHANGELOG_BASE", "main")
    monkeypatch.setenv("ORCH_GH_FAKE_STORE", str(store))
    monkeypatch.setenv("GH_REPO", THIS_REPO)
    for name, value in (("PR_HEAD_REF", head_ref), ("PR_HEAD_REPO", head_repo),
                        ("PR_BASE_REPO", base_repo)):
        if value is not None:
            monkeypatch.setenv(name, value)


def test_base_rules_passes_several_fragments_on_a_batch_branch_of_this_repo(
        two_fragments, gh, lint_env, capsys, store, monkeypatch):
    pr_event(monkeypatch, store, "orch-batch/main")

    assert answered(capsys, docs_lint.main(["--base-rules"], str(two_fragments))) == (
        0, "  ok   %s\n\n1 passed, 0 failed\n" % FRAGMENT_LABEL, "")


@pytest.mark.parametrize("event", [
    {"head_ref": "orch/12-a-feature"},
    {"head_ref": "feature/orch-batch/main"},
    {"head_ref": "orch-batch/main", "head_repo": "someone/r"},
    {"head_ref": "orch-batch/main", "head_repo": "", "base_repo": ""},
    {"head_ref": None},
    {"head_ref": "orch-batch/main", "head_repo": None},
    {"head_ref": "orch-batch/main", "base_repo": None},
    {"head_ref": "orch-batch/main", "head_repo": None, "base_repo": None},
], ids=["another branch", "the name further in", "a fork's branch", "empty repos",
        "no branch given", "no head repo given", "no base repo given", "no repo given"])
def test_base_rules_flags_several_fragments_on_any_other_pr(
        two_fragments, lint_env, capsys, store, monkeypatch, event):
    pr_event(monkeypatch, store, **event)

    assert answered(capsys, docs_lint.main(["--base-rules"], str(two_fragments))) == (
        1, "  FAIL %s\n     changelog.d/: 2 changelog fragments added, not one:"
           " changelog.d/12.md changelog.d/13.md\n\n0 passed, 1 failed\n" % FRAGMENT_LABEL, "")
