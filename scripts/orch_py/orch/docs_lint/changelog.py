"""The docs linter's changelog rules (CLAUDE.md Versioning): every PR to main
adds one changelog fragment, changelog.d/<issue>.md, and never bumps the
version by hand - the version-bump Action does, on merge - and the manifests
agree with CHANGELOG.md's top entry.

The CHANGELOG rule runs in the full run only; the fragment rule runs against
the real root only when CHANGELOG_BASE holds main's commit, and waives its
one-fragment part when NO_VERSION_BUMP is set; the workflow's "Read main's
commit" step (.github/workflows/fragment.yml) sets both, and its check step
runs the fragment rule (--base-rules) with the GH_TOKEN its parent lookup
reads issues with."""
from __future__ import annotations

import os
import re
import tempfile
from collections import Counter
from typing import List, Optional

from orch import version_bump
from orch.common import SPACE, SPACE_CLASS, file_lines, lines_of
from orch.docs_lint.checks import Check, Run, nothing
from orch.docs_lint.markdown import md_section
from orch.gh import GhFailed, adapter
from orch.git import Git, GitFailure

PLUGIN_JSON = ".claude-plugin/plugin.json"
ANTIGRAVITY_JSON = ".antigravity-plugin/plugin.json"
CHANGELOG = "CHANGELOG.md"
_VERSION = re.compile(SPACE_CLASS + '*"version"' + SPACE_CLASS + '*:' + SPACE_CLASS + '*"([^"]*)"')
_NOT_BLANK = re.compile("[^" + re.escape(SPACE) + "]")
FRAGMENTS = "changelog.d/"
KEEP = FRAGMENTS + ".gitkeep"
_FRAGMENT_NAME = re.compile(r"changelog\.d/[0-9]+\.md")
_BUMP_PREFIX = "version-bump: "


def version_field(lines: List[str]) -> str:
    """The version field of a plugin.json's <lines>, "" when there is none.
    The linter needs no JSON parse: plugin.json keeps it on one line."""
    for line in lines:
        match = _VERSION.match(line)
        if match:
            return match.group(1)
    return ""


def scan_changelog(root: str) -> List[str]:
    """.antigravity-plugin/plugin.json matches .claude-plugin/plugin.json,
    the CHANGELOG's first ## heading is exactly ## <version>, its section is
    non-empty, and no other ## <version> heading for that version exists."""
    version = version_field(file_lines(os.path.join(root, PLUGIN_JSON)))
    if not version:
        return [PLUGIN_JSON + ": no version"]
    found = []
    other = version_field(file_lines(os.path.join(root, ANTIGRAVITY_JSON)))
    if not other:
        found.append(ANTIGRAVITY_JSON + ": no version")
    elif other != version:
        found.append("%s: version is '%s', not '%s' (%s)" % (ANTIGRAVITY_JSON, other, version,
                                                               PLUGIN_JSON))
    path = os.path.join(root, CHANGELOG)
    heading = "## " + version
    if not os.path.isfile(path):
        return found + ["%s: missing, so it has no %s entry" % (CHANGELOG, heading)]
    log = file_lines(path)
    top = next((line.rstrip(SPACE) for line in log if line.startswith("## ")), "")
    if top != heading:
        return found + ["%s: top entry is '%s', not '%s'" % (CHANGELOG, top or "none", heading)]
    if not any(_NOT_BLANK.search(line) for line in md_section(log, heading) or []):
        found.append("%s: the %s entry is empty" % (CHANGELOG, heading))
    if sum(1 for line in log if line.rstrip(SPACE) == heading) > 1:
        found.append("%s: more than one %s entry" % (CHANGELOG, heading))
    return found


def _shown(git: Git, root: str, spec: str) -> List[str]:
    """The lines of <spec> (<rev>:<path>) in the repo at <root>; none when
    git cannot show it."""
    shown = git.show_at(root, spec)
    if isinstance(shown, GitFailure):
        return []
    return lines_of(shown.decode("utf-8", "surrogateescape"))


def _well_formed(git: Git, root: str, added: str, scratch: str) -> List[str]:
    """The version-bump script's refusal of the fragment <added>, at HEAD,
    without its `version-bump: ` prefix: bump run on a scratch checkout made
    under <scratch> holding only this fragment. No line when it bumps."""
    checkout = tempfile.mkdtemp(prefix="fragment.", dir=scratch)
    for name in (PLUGIN_JSON, ANTIGRAVITY_JSON):
        os.makedirs(os.path.join(checkout, os.path.dirname(name)))
        version_bump.written(checkout, name, b'{\n  "version": "0.0.0"\n}\n')
    version_bump.written(checkout, CHANGELOG, b"## 0.0.0\n\nScratch.\n")
    os.makedirs(os.path.join(checkout, FRAGMENTS))
    shown = git.show_at(root, "HEAD:" + added)
    version_bump.written(checkout, added, shown if isinstance(shown, bytes) else b"")
    try:
        version_bump.bump(checkout, version_bump.fragment_entries(checkout))
    except version_bump.Stopped as stopped:
        line = stopped.line.decode("utf-8", "surrogateescape").rstrip("\n")
        return [line[len(_BUMP_PREFIX):] if line.startswith(_BUMP_PREFIX) else line]
    return []


def _parent_named(added: str, gh) -> List[str]:
    """The finding when the fragment <added>'s issue is a sub-issue, or when
    its parent cannot be looked up: no repo pin resolving, or the lookup
    failing."""
    issue = os.path.basename(added)[:-len(".md")]
    failed = ["%s: looking up #%s's parent issue failed (gh api), so the fragment's name is"
              " unchecked" % (added, issue)]
    if not gh.pin():
        return failed
    try:
        parent: Optional[int] = gh.issue_parent(int(issue))
    except GhFailed:
        return failed
    if parent is None:
        return []
    return ["%s: #%s is a sub-issue of #%d; name the fragment for the PR's issue, never a"
            " ticket" % (added, issue, parent)]


def _changed(status: str) -> str:
    """What a diff's name status <status> did to a file: modified, deleted, or
    changed (<status>)."""
    return {"M": "modified", "D": "deleted"}.get(status, "changed (%s)" % status)


def _headings(lines: List[str]) -> Counter:
    """The ## heading lines of a CHANGELOG's <lines>, each with its count."""
    return Counter(line for line in lines if line.startswith("## "))


def scan_changelog_fragments(root: str, base: str, no_bump: str, scratch: str, gh) -> List[str]:
    """The repo at <root>'s HEAD, against its merge-base with <base>. Unless
    <no_bump> is non-empty, it adds exactly one file under changelog.d/, named
    <digits>.md, well-formed as scripts/version-bump.py reads it (checked on a
    scratch checkout under <scratch>), and named for no sub-issue (its parent
    looked up through the gh adapter <gh>): a fragment is named for the PR's
    issue, never a ticket (CLAUDE.md Versioning). Always: plugin.json's
    version is unchanged, CHANGELOG.md gains no ## heading, and no fragment
    the merge-base holds is modified or deleted. changelog.d/.gitkeep is not a
    fragment: adding it counts for nothing, and changing it is flagged on its
    own."""
    git = Git(cwd=root)
    merge_base = git.merge_base(base, "HEAD")
    if merge_base is None:
        return ["CHANGELOG_BASE: no merge-base with HEAD for '%s'" % base]
    found = []
    added = []
    for status, path in git.name_status(merge_base, "HEAD", FRAGMENTS) or []:
        if path == KEEP:
            if status != "A":
                found.append("%s: %s; version-bump.py keeps it" % (path, _changed(status)))
        elif status == "A":
            added.append(path)
        else:
            found.append("%s: an existing fragment is %s" % (path, _changed(status)))
    if not no_bump:
        if not added:
            found.append(FRAGMENTS + ": no changelog fragment added; add one,"
                         " changelog.d/<issue>.md")
        elif len(added) > 1:
            found.append("%s: %d changelog fragments added, not one: %s" % (
                FRAGMENTS, len(added), " ".join(added)))
        elif not _FRAGMENT_NAME.fullmatch(added[0]):
            found.append(added[0] + ": not named <issue>.md, <issue> all digits")
        else:
            found += _well_formed(git, root, added[0], scratch)
            found += _parent_named(added[0], gh)
    old = version_field(_shown(git, root, "%s:%s" % (merge_base, PLUGIN_JSON)))
    new = version_field(_shown(git, root, "HEAD:" + PLUGIN_JSON))
    if old != new:
        found.append("%s: version changed from %s to %s; the version-bump Action bumps it on"
                     " merge" % (PLUGIN_JSON, old, new))
    other_old = version_field(_shown(git, root, "%s:%s" % (merge_base, ANTIGRAVITY_JSON)))
    other_new = version_field(_shown(git, root, "HEAD:" + ANTIGRAVITY_JSON))
    if other_old and other_old != other_new:
        found.append("%s: version changed from %s to %s; the version-bump Action bumps it on"
                     " merge" % (ANTIGRAVITY_JSON, other_old, other_new))
    elif not other_old and other_new and other_new != old:
        found.append("%s: initial version %s does not match %s (%s)" % (
            ANTIGRAVITY_JSON, other_new, PLUGIN_JSON, old))
    gained = _headings(_shown(git, root, "HEAD:" + CHANGELOG)) - _headings(
        _shown(git, root, "%s:%s" % (merge_base, CHANGELOG)))
    for heading in sorted(gained.elements(), key=lambda h: h.encode("utf-8", "surrogateescape")):
        found.append("%s: %s added; the version-bump Action adds the entry on merge" % (
            CHANGELOG, heading))
    return found


def fragment_check(run: Run) -> Check:
    """The fragment rule's check: the PR against CHANGELOG_BASE, honouring
    NO_VERSION_BUMP, its scratch checkout under the run's temp root and its
    parent lookup through the gh adapter of the root's checkout; or, with
    CHANGELOG_BASE unset, a pass naming the skip. The full run and the
    --base-rules run both make it."""
    if "CHANGELOG_BASE" not in run.env:
        return Check("the changelog fragment rule skipped (CHANGELOG_BASE unset)", nothing)
    return Check("the PR adds one changelog fragment and bumps nothing by hand",
                 scan_changelog_fragments,
                 (run.env["CHANGELOG_BASE"], run.env.get("NO_VERSION_BUMP", ""), run.scratch,
                  adapter(run.env, cwd=run.root)))
