"""The Lines fate module: a concept module with no noun of its own, holding
what became of a range of a file's lines at a ref since a commit filed them.
Only finding triage's scan reads it, through lines_fate.

The hunk-header parse, the line mapping, the deleted ranges, the range
segments and the "lines differ" test are plain functions over parsed hunk
rows; every git command runs through the git adapter's named operations,
each answering its "could not" value on a git failure, which the rules below
take a stand-in for.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import cached_property
from typing import Any, Dict, Iterable, List, NamedTuple, Optional, Sequence, Tuple


# A range of lines, (first, last), both included.
Range = Tuple[int, int]

GONE = "gone"
UNCHANGED = "unchanged"
CHANGED = "changed"
NEVER_REACHED = "never-reached"

# A zero-context diff's hunk header: each side's start, and its count when
# not 1.
_HUNK_HEADER = re.compile(r"@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


class Hunk(NamedTuple):
    """One hunk header of a zero-context diff: where it starts and how many
    lines it spans on the old side and on the new."""

    old_start: int
    old_count: int
    new_start: int
    new_count: int


class Fate(NamedTuple):
    """What became of the lines: gone, unchanged, changed or never-reached,
    and the detail, the full SHA of the commit that touched or deleted them,
    empty unless the fate is changed."""

    fate: str
    detail: str


def hunk_rows(diff: str) -> List[Hunk]:
    """The hunk headers of the zero-context diff <diff>, in its order: the
    one parse of them, shared by every reader below."""
    rows = []
    for line in diff.splitlines():
        if not line.startswith("@@ "):
            continue
        header = _HUNK_HEADER.match(line)
        if header is None:
            continue
        a, b, c, d = header.groups()
        rows.append(Hunk(int(a), 1 if b is None else int(b), int(c), 1 if d is None else int(d)))
    return rows


def map_line(rows: Sequence[Hunk], line: int) -> int:
    """Where <line> of the old side of the hunks <rows> sits on the new side.
    A line inside a changed hunk maps to that hunk's start."""
    offset = 0
    for old_start, old_count, new_start, new_count in rows:
        if old_count > 0 and old_start <= line <= old_start + old_count - 1:
            return new_start if new_start > 0 else 1
        if ((old_count > 0 and old_start + old_count - 1 < line)
                or (old_count == 0 and old_start < line)):
            offset += new_count - old_count
        else:
            break
    return line + offset


def deleted_in(rows: Sequence[Hunk], start: int, end: int) -> List[Range]:
    """The parts of lines <start>-<end> the hunks <rows> delete outright -
    inside a hunk whose new count is 0. A line a hunk replaces is not deleted
    by this rule."""
    parts = []
    for old_start, old_count, _, new_count in rows:
        if old_start <= end and old_count > 0 and new_count == 0:
            lo, hi = max(start, old_start), min(old_start + old_count - 1, end)
            if lo <= hi:
                parts.append((lo, hi))
    return parts


def lines_differ(rows: Sequence[Hunk], start: int, end: int) -> bool:
    """Whether lines <start>-<end> differ: a hunk of <rows> removes or
    replaces one of them, or inserts lines between two of them. Lines
    inserted before the first line or after the last do not make the range
    differ."""
    return any(
        old_start <= end
        and ((old_count > 0 and old_start + old_count - 1 >= start)
             or (old_count == 0 and start <= old_start < end))
        for old_start, old_count, _, _ in rows
    )


def range_segments(start: int, end: int, ranges: Iterable[Range]) -> List[Range]:
    """The runs of lines <start>-<end> the <ranges> leave out, in order."""
    if start > end:
        return []
    clipped = sorted(
        (max(start, lo), min(end, hi))
        for lo, hi in ranges
        if lo <= hi and lo <= end and hi >= start
    )
    runs: List[Range] = []
    cur = start
    for lo, hi in clipped:
        if lo > cur:
            runs.append((cur, lo - 1))
        if hi >= cur:
            cur = hi + 1
            if cur > end:
                break
    if cur <= end:
        runs.append((cur, end))
    return runs


@dataclass(frozen=True)
class _FiledLines:
    """The history of a file's filed lines: the git adapter <git> reads
    <path> at <old>, the commit that filed them, against <ref>. It lives for
    one lines_fate call and keeps, for that call, each git answer more than
    one read needs - a "could not" answer too - so no git question is asked
    twice. Each method takes only what varies between its calls: held the
    commit it asks about and the <ranges>, lines of <path> at <old>; rows_to
    and reaches_ref the commit they ask about, and no ranges."""

    git: Any
    old: str
    ref: str
    path: str
    # The hunk rows of the diff from <old> to each commit rows_to was asked
    # about, by commit.
    _rows: Dict[str, List[Hunk]] = field(
        default_factory=dict, init=False, repr=False, compare=False)

    @cached_property
    def off_ref(self) -> bool:
        """Whether <old> is not an ancestor of <ref>, looked up on first read
        and kept: off the ref's history, a difference no commit on it made is
        <old>'s own commits, never on it, so the finding's lines decide, not
        its file."""
        return not self.git.is_ancestor(self.old, self.ref)

    @cached_property
    def base(self) -> Optional[str]:
        """The merge base of <old> and <ref>, looked up on first read and
        kept; None when git names none."""
        return self.git.merge_base(self.old, self.ref)

    @cached_property
    def file_commits(self) -> Optional[List[str]]:
        """The commits of <ref> since <old> that touch <path>, newest first,
        looked up on first read and kept; None when git cannot list them."""
        return self.git.file_commits(self.ref, self.old, self.path)

    def reaches_ref(self, commit: str) -> bool:
        """Whether <commit> is an ancestor of <ref>: read from off_ref when
        it is <old> as given, else asked of git."""
        if commit == self.old:
            return not self.off_ref
        return self.git.is_ancestor(commit, self.ref)

    def rows_to(self, commit: str) -> List[Hunk]:
        """The hunk rows of the zero-context diff of <path> from <old> to
        <commit>, made on first read and kept by commit. A diff that cannot
        be made has none, so it deletes nothing."""
        if commit not in self._rows:
            diff = self.git.file_diff(self.old, commit, self.path)
            self._rows[commit] = hunk_rows(diff.text) if diff is not None else []
        return self._rows[commit]

    def held(self, commit: str, ranges: Sequence[Range]) -> bool:
        """Whether <commit> holds some line of the <ranges>: the diff from
        <old> to <commit> does not delete it outright."""
        deleted = deleted_in(self.rows_to(commit), ranges[0][0], ranges[-1][1])
        return any(range_segments(lo, hi, deleted) for lo, hi in ranges)

    def ever_held(self, ranges: Sequence[Range]) -> bool:
        """Whether some line of the <ranges>, <old> a commit off <ref>, was
        held by the merge base of the two or by a commit on <ref> since it -
        False for lines that never reached <ref>. A lookup that fails proves
        nothing about the lines, so they count as held: the caller takes them
        as deleted."""
        if self.base is None:
            return True
        if self.held(self.base, ranges):
            return True
        if self.file_commits is None:
            return True
        return any(self.held(commit, ranges) for commit in self.file_commits)

    def squash_deleting_commit(self, ranges: Sequence[Range]) -> Optional[str]:
        """The commit on <ref>'s first-parent line that deleted the newest of
        the <ranges> - <old> a commit off <ref>, the lines deleted by <ref> -
        or None. Off <ref>, the lines reached it through a squash commit, so
        the deleting commit is the newest one since which every line stays
        deleted: walking back, the one after the first commit that still
        holds one."""
        commits = self.git.first_parent_file_commits(self.ref, self.old, self.path)
        if commits is None:
            return None
        after = None
        for commit in commits:
            if self.held(commit, ranges):
                return after
            after = commit
        # No commit since the merge base holds any of them: the merge base
        # held them when the oldest commit touching the file deleted them.
        if self.base is not None and self.held(self.base, ranges):
            return after
        return None

    def deleting_commit(self, ranges: Sequence[Range]) -> Optional[str]:
        """The commit that deleted the <ranges>, lines <ref> no longer has -
        the newest such commit when several deleted them - or None when the
        exact lookup fails. A reverse blame names, for each line, the commit
        it last existed in, and its deleting commit is the oldest since that
        one to touch the file. A commit an earlier range already named is
        skipped: it would set the same flag or add the same deleter."""
        ref_sha = self.git.resolve_commit(self.ref)
        if ref_sha is None:
            return None
        deleters = set()
        off_branch = False
        handled = set()
        for lo, hi in ranges:
            last_seen = self.git.blame_last_seen(
                self.old, self.ref, self.path, lo, hi
            )
            if not last_seen:
                return None
            for last in last_seen:
                if last == ref_sha:
                    return None
                if last in handled:
                    continue
                handled.add(last)
                if not self.reaches_ref(last):
                    off_branch = True
                    continue
                since_last = self.git.file_commits_oldest_first(
                    self.ref, last, self.path
                )
                if not since_last:
                    return None
                deleters.add(since_last[0])
        if off_branch:
            deleter = self.squash_deleting_commit(ranges)
            if deleter is None:
                return None
            deleters.add(deleter)
        for commit in self.file_commits or []:
            if commit in deleters:
                return commit
        return None


def _settled(detail: Optional[str]) -> Fate:
    """A detail settled by a stand-in: changed when it names a commit, else
    never-reached, never changed with an empty detail."""
    return Fate(CHANGED, detail) if detail else Fate(NEVER_REACHED, "")


def lines_fate(git, filed_sha: str, ref: str, path: str, start: int, end: int) -> Fate:
    """What became of lines <start>-<end> of <path> (root-relative) at
    <filed_sha>, a commit already in the clone, at <ref>, read through the git
    adapter <git>: gone (the file is not at <ref>), unchanged, changed (the
    detail the full SHA of a commit that touched or deleted the lines, or
    stands in for lines that cannot be followed) or never-reached (the lines
    differ only by commits that never reached <ref>). A reversed range is
    taken as its start line alone. Never raises on a git failure: each takes
    its stand-in, as the comments below say."""
    if end < start:
        end = start
    if not git.path_exists_at(ref, path):
        return Fate(GONE, "")
    # The one diff of the filed SHA against the ref. A diff that fails counts
    # as differing, with no hunks: the lines are followed at their filed
    # numbers.
    diff = git.file_diff(filed_sha, ref, path)
    if diff is not None and not diff.differs:
        return Fate(UNCHANGED, "")
    rows = hunk_rows(diff.text) if diff is not None else []
    # Filed lines deleted outright are changed, whatever the lines around them
    # say - unless an off-ref SHA's deleted lines no commit on the ref ever
    # held: then the rest of the lines are followed.
    deleted = deleted_in(rows, start, end)
    filed = _FiledLines(git, filed_sha, ref, path)
    if deleted and (not filed.off_ref or filed.ever_held(deleted)):
        # The newest commit since the filing that touched the file: the
        # stand-in when the exact lookup fails.
        return _settled(
            filed.deleting_commit(deleted)
            or git.newest_file_commit(ref, filed_sha, path)
        )
    follow = []
    for lo, hi in range_segments(start, end, deleted):
        new_start, new_end = map_line(rows, lo), map_line(rows, hi)
        follow.append((new_start, max(new_start, new_end)))
    if not follow:
        return Fate(NEVER_REACHED, "")
    # The newest commit since the filing that touched the finding's lines.
    touched = git.newest_lines_commit(ref, filed_sha, path, follow)
    if touched is None:
        # A range starting past the file's end cannot be followed: the newest
        # commit touching the file stands in.
        return _settled(git.newest_file_commit(ref, filed_sha, path))
    if touched:
        return Fate(CHANGED, touched[0])
    if lines_differ(rows, start, end) and filed.off_ref:
        # Nothing since the filing touched the lines, but they differ, by
        # commits that never reached the ref.
        return Fate(NEVER_REACHED, "")
    # The file changed only elsewhere.
    return Fate(UNCHANGED, "")
