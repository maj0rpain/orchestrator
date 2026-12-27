"""The docs linter's changelog rules (CLAUDE.md Versioning): every PR to main
adds one changelog fragment, changelog.d/<issue>.md, and never bumps the
version by hand - the version-bump Action does, on merge - and the manifests
agree with CHANGELOG.md's top entry.

The CHANGELOG rule runs in the full run only; the fragment rule runs against
the real root only when CHANGELOG_BASE holds main's commit, and waives its
one-fragment part when NO_VERSION_BUMP is set, a labelled PR then adding no
file under changelog.d/ but .gitkeep. A merge batch's PR, from a branch of
this repo named orch-batch/..., adds any number of fragments, none included:
one for each PR it holds that has one. Whatever NO_VERSION_BUMP is, the
fragment rule judges each plugin manifest at HEAD by the version-bump
module's own check of its version line, so the PR refuses what
scripts/version-bump.py would refuse on main. The workflow's "Read main's
commit" step (.github/workflows/fragment.yml) sets both, and its check step
runs the fragment rule (--base-rules) with the GH_TOKEN its parent lookup
reads issues with, and with the event's PR_HEAD_REF, PR_HEAD_REPO and
PR_BASE_REPO, which tell a batch PR here, never in the workflow."""
from __future__ import annotations

import os
import re
from collections import Counter
from typing import List, Mapping, NamedTuple, Optional, Tuple, Union

from orch.branch import BATCH_BRANCH_PREFIX
from orch.common import SPACE, lines_of
from orch.docs_lint.checks import Check, Run, nothing
from orch.docs_lint.markdown import (NotRead, judge_files, md_section, read_file,
                                     unread_finding)
from orch.gh import GhFailed, adapter
from orch.git import Git, GitFailure
from orch.markdown import unfenced_lines
from orch.space_class import SPACE_CLASS
from orch.version_bump import (ANTIGRAVITY_JSON, CHANGELOG, FRAGMENT_NAME, FRAGMENTS, KEEP,
                               PLUGIN_JSON, fragment_problem, manifest_problem)

_VERSION = re.compile(SPACE_CLASS + '*"version"' + SPACE_CLASS + '*:' + SPACE_CLASS + '*"([^"]*)"')
_NOT_BLANK = re.compile("[^" + re.escape(SPACE) + "]")


def version_field(lines: List[str]) -> str:
    """The version field of a plugin.json's <lines>, "" when there is none.
    The linter needs no JSON parse: plugin.json keeps it on one line."""
    for line in lines:
        match = _VERSION.match(line)
        if match:
            return match.group(1)
    return ""


def _antigravity_drift(root: str, version: str) -> List[str]:
    """One line when .antigravity-plugin/plugin.json has no version, or one
    that is not <version>, .claude-plugin/plugin.json's."""
    def judge(path: str, lines: List[str]) -> List[str]:
        other = version_field(lines)
        if not other:
            return [path + ": no version"]
        if other != version:
            return ["%s: version is '%s', not '%s' (%s)" % (path, other, version, PLUGIN_JSON)]
        return []

    return judge_files(root, (ANTIGRAVITY_JSON,), "its version", judge)


def _entry_breaks(root: str, heading: str) -> List[str]:
    """Each way the CHANGELOG's entry for <heading>, `## <version>`, is off
    scan_changelog's rule. A missing CHANGELOG's line names the entry it
    lacks."""
    log = read_file(root, CHANGELOG)
    if log is NotRead.MISSING:
        return ["%s: missing, so it has no %s entry" % (CHANGELOG, heading)]
    if log is NotRead.UNREAD:
        return [unread_finding(CHANGELOG, "its %s entry" % heading)]
    headings = [line.rstrip(SPACE) for _, line in unfenced_lines(log) if line.startswith("## ")]
    top = headings[0] if headings else ""
    if top != heading:
        return ["%s: top entry is '%s', not '%s'" % (CHANGELOG, top or "none", heading)]
    found: List[str] = []
    if not any(_NOT_BLANK.search(line) for line in md_section(log, heading) or []):
        found.append("%s: the %s entry is empty" % (CHANGELOG, heading))
    if headings.count(heading) > 1:
        found.append("%s: more than one %s entry" % (CHANGELOG, heading))
    return found


def scan_changelog(root: str) -> List[str]:
    """.antigravity-plugin/plugin.json matches .claude-plugin/plugin.json,
    the CHANGELOG's first ## heading is exactly ## <version>, its section is
    non-empty, and no other ## <version> heading for that version exists. A
    line inside a fenced code block is no heading (unfenced_lines). A
    .claude-plugin/plugin.json that is not read, or has no version, gives its
    line alone, since both other files are judged by its version."""
    def judge(path: str, lines: List[str]) -> List[str]:
        version = version_field(lines)
        if not version:
            return [path + ": no version"]
        return _antigravity_drift(root, version) + _entry_breaks(root, "## " + version)

    return judge_files(root, (PLUGIN_JSON,), "its version", judge)


class _Unread(NamedTuple):
    """A read git could not make: its failed-read <finding>, the line the
    rule reports in place of the check that read would have fed."""
    finding: str


class _Versions(NamedTuple):
    """A plugin manifest's versions, as _versions reads them: its problem at
    HEAD (<refused>), its failed-read findings (<unread>), and its version at
    the merge-base (<old>) and at HEAD (<new>)."""
    refused: List[str]
    unread: List[str]
    old: Optional[str]
    new: Optional[str]


def _read(git: Git, root: str, rev: str, path: str, what: str) -> Union[bytes, _Unread]:
    """The bytes of <path> at <rev> (HEAD or the merge-base) in the repo at
    <root>; no bytes when `ls-tree` lists no <path> at <rev>. Else, when git
    cannot show it - <rev> names no tree git can read, or <path> is listed but
    not shown - the failed read, its finding saying that <what> is
    unchecked."""
    shown = git.at(root).show("%s:%s" % (rev, path))
    if not isinstance(shown, GitFailure):
        return shown
    if git.tree_names(rev, path) == []:
        return b""
    where = "HEAD" if rev == "HEAD" else "the merge-base"
    return _Unread("%s: git could not show it at %s, so %s is unchecked" % (path, where, what))


def _shown(git: Git, root: str, rev: str, path: str, what: str) -> Union[List[str], _Unread]:
    """The lines of <path> at <rev> in the repo at <root>, none when <path>
    is absent at <rev>; or, when git cannot show it, the failed read, its
    finding saying that <what> is unchecked, so the caller skips its check."""
    shown = _read(git, root, rev, path, what)
    if isinstance(shown, _Unread):
        return shown
    return lines_of(shown.decode("utf-8", "surrogateescape"))


def _refused(path: str, problem: Optional[bytes]) -> List[str]:
    """The finding for the version-bump module's <problem> with <path>,
    `<path>: <problem>`; no line when it has none."""
    if problem is None:
        return []
    return ["%s: %s" % (path, problem.decode("utf-8", "surrogateescape"))]


def _versions(git: Git, root: str, merge_base: str, path: str) -> _Versions:
    """The plugin manifest <path>'s versions: <refused>, its problem at HEAD
    in the version-bump module's words, `<path>: <problem>`, none when it is
    well formed or git cannot show it at HEAD; <unread>, its failed-read
    findings; then <old> and <new>, its version at <merge_base> and at HEAD,
    each "" when it has none and None when git cannot show it."""
    old = _shown(git, root, merge_base, path, "its version")
    new = _read(git, root, "HEAD", path, "its version")
    unread = [read.finding for read in (old, new) if isinstance(read, _Unread)]
    old_version = None if isinstance(old, _Unread) else version_field(old)
    if isinstance(new, _Unread):
        return _Versions(refused=[], unread=unread, old=old_version, new=None)
    new_version = version_field(lines_of(new.decode("utf-8", "surrogateescape")))
    return _Versions(refused=_refused(path, manifest_problem(new)), unread=unread,
                     old=old_version, new=new_version)


def _well_formed(git: Git, root: str, added: str) -> List[str]:
    """The version-bump module's problem with the fragment <added>, as shown
    at HEAD: `<added>: <problem>`, or no line when it is well formed. When git
    cannot show it, the failed-read finding instead, and no judgement."""
    shown = _read(git, root, "HEAD", added, "the fragment")
    if isinstance(shown, _Unread):
        return [shown.finding]
    return _refused(added, fragment_problem(shown))


def _parent_named(added: str, gh) -> List[str]:
    """The finding when the fragment <added>'s issue is a sub-issue of an
    issue of the repo - a parent in another repository is none - or when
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
    """The ## heading lines of a CHANGELOG's <lines>, each with its count; a
    line inside a fenced code block is no heading (unfenced_lines)."""
    return Counter(line for _, line in unfenced_lines(lines) if line.startswith("## "))


def _judged(git: Git, root: str, added: str, gh) -> List[str]:
    """The findings on the one added file <added> itself: its name, then its
    form and its issue's parent, looked up through <gh>."""
    if not (os.path.dirname(added) == FRAGMENTS
            and FRAGMENT_NAME.fullmatch(os.path.basename(added))):
        return [added + ": not named <issue>.md, <issue> all digits"]
    return _well_formed(git, root, added) + _parent_named(added, gh)


def _fragments(git: Git, root: str, changes: List[Tuple[str, str]], no_bump: str,
               batch: bool, gh) -> List[str]:
    """The fragment checks on the diff's <changes> under changelog.d/, as
    (status, path): no fragment the merge-base holds is modified or deleted,
    nor changelog.d/.gitkeep changed; and, unless <no_bump> is non-empty,
    exactly one fragment is added - any number, none included, when <batch> -
    each well named, well formed and named for no sub-issue of the repo's
    (its parent looked up through <gh>). With
    <no_bump> non-empty, no file but changelog.d/.gitkeep is added: each added file is flagged,
    in the diff's order, whatever it holds, with no other check of it, since
    version-bump.py would refuse it or gather it into a bump on main."""
    found = []
    added = []
    for status, path in changes:
        if path == FRAGMENTS + "/" + KEEP:
            if status != "A":
                found.append("%s: %s; version-bump.py keeps it" % (path, _changed(status)))
        elif status == "A":
            added.append(path)
        else:
            found.append("%s: an existing fragment is %s" % (path, _changed(status)))
    if no_bump:
        return found + ["%s: a no-version-bump PR adds no fragment; remove the file or the label"
                        % path for path in added]
    if not added and not batch:
        return found + [FRAGMENTS + "/: no changelog fragment added; add one,"
                        " changelog.d/<issue>.md"]
    if len(added) > 1 and not batch:
        return found + ["%s/: %d changelog fragments added, not one: %s" % (
            FRAGMENTS, len(added), " ".join(added))]
    for path in added:
        found += _judged(git, root, path, gh)
    return found


def scan_changelog_fragments(root: str, base: str, no_bump: str, batch: bool,
                             gh) -> List[str]:
    """The repo at <root>'s HEAD, against its merge-base with <base>. Unless
    <no_bump> is non-empty, it adds exactly one file under changelog.d/ - any
    number, none included, when it is a merge batch's PR, <batch> - each named
    <digits>.md, well-formed as scripts/version-bump.py reads it (judged by
    the version-bump module from its bytes at HEAD), and named for no
    sub-issue of the repo's (its parent looked up through the gh adapter
    <gh>): a fragment is named for the PR's issue, never a ticket (CLAUDE.md Versioning). With
    <no_bump> non-empty, it adds no file under changelog.d/ but .gitkeep, each
    added file flagged with no other check of it. Always: each plugin
    manifest at HEAD passes the version-bump module's check of its version
    line (manifest_problem), a problem reported in the module's words before
    that manifest's other findings; plugin.json's version is unchanged,
    CHANGELOG.md gains no ## heading, and no fragment the merge-base holds is
    modified or deleted. changelog.d/.gitkeep is not a fragment: adding it
    counts for nothing, and changing it is flagged on its own. A path absent
    at a revision reads as empty, so a manifest absent at HEAD has no single
    "version" line; a manifest, CHANGELOG.md or the fragment git cannot show
    at HEAD or the merge-base is flagged as unreadable, and the check that
    reads it is skipped, never run on empty content - the fragment's parent
    lookup still runs, and a manifest unreadable at the merge-base alone is
    still judged at HEAD. A changelog.d/ git cannot diff against the
    merge-base is flagged, and the fragment checks are skipped, never run on
    an empty diff; the manifest and CHANGELOG.md checks still run."""
    git = Git(cwd=root)
    merge_base = git.merge_base(base, "HEAD")
    if merge_base is None:
        return ["CHANGELOG_BASE: no merge-base with HEAD for '%s'" % base]
    changes = git.name_status(merge_base, "HEAD", FRAGMENTS + "/")
    if changes is None:
        found = [FRAGMENTS + "/: git could not diff it against the merge-base, so its fragments"
                 " are unchecked"]
    else:
        found = _fragments(git, root, changes, no_bump, batch, gh)
    plugin = _versions(git, root, merge_base, PLUGIN_JSON)
    found += plugin.refused
    if plugin.unread:
        found += plugin.unread
    elif plugin.old != plugin.new:
        found.append("%s: version changed from %s to %s; the version-bump Action bumps it on"
                     " merge" % (PLUGIN_JSON, plugin.old, plugin.new))
    antigravity = _versions(git, root, merge_base, ANTIGRAVITY_JSON)
    found += antigravity.refused
    if antigravity.unread:
        found += antigravity.unread
    elif antigravity.old and antigravity.old != antigravity.new:
        found.append("%s: version changed from %s to %s; the version-bump Action bumps it on"
                     " merge" % (ANTIGRAVITY_JSON, antigravity.old, antigravity.new))
    # plugin.old is None when plugin.json's merge-base read failed, flagged above.
    elif (not antigravity.old and antigravity.new and plugin.old is not None
          and antigravity.new != plugin.old):
        found.append("%s: initial version %s does not match %s (%s)" % (
            ANTIGRAVITY_JSON, antigravity.new, PLUGIN_JSON, plugin.old))
    old_log = _shown(git, root, merge_base, CHANGELOG, "its headings")
    new_log = _shown(git, root, "HEAD", CHANGELOG, "its headings")
    log_unread = [read.finding for read in (old_log, new_log) if isinstance(read, _Unread)]
    if log_unread:
        found += log_unread
    else:
        gained = _headings(new_log) - _headings(old_log)
        for heading in sorted(gained.elements(),
                              key=lambda h: h.encode("utf-8", "surrogateescape")):
            found.append("%s: %s added; the version-bump Action adds the entry on merge" % (
                CHANGELOG, heading))
    return found


def _batch_pr(env: Mapping[str, str]) -> bool:
    """Whether <env> says the PR is a merge batch's: from an orch-batch/...
    branch (PR_HEAD_REF) that the repo it is into (PR_BASE_REPO) holds itself
    (PR_HEAD_REPO), since anyone can name a fork's branch so. No when a value
    is missing or empty, as the head's repo is once its fork is deleted."""
    head_repo = env.get("PR_HEAD_REPO", "")
    return (env.get("PR_HEAD_REF", "").startswith(BATCH_BRANCH_PREFIX)
            and head_repo != "" and head_repo == env.get("PR_BASE_REPO", ""))


def fragment_check(run: Run) -> Check:
    """The fragment rule's check: the PR against CHANGELOG_BASE, honouring
    NO_VERSION_BUMP and a merge batch's PR (_batch_pr), and its parent lookup
    through the gh adapter of the root's checkout; or, with CHANGELOG_BASE
    unset, a pass naming the skip. The full run and the --base-rules run both make it."""
    if "CHANGELOG_BASE" not in run.env:
        return Check("the changelog fragment rule skipped (CHANGELOG_BASE unset)", nothing)
    return Check("the PR adds one changelog fragment and bumps nothing by hand",
                 scan_changelog_fragments,
                 (run.env["CHANGELOG_BASE"], run.env.get("NO_VERSION_BUMP", ""),
                  _batch_pr(run.env),
                  adapter(run.env, cwd=run.root)))
