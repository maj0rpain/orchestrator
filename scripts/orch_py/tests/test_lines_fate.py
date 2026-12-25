"""Lines fate, asked of real repositories: what became of a range of filed
lines at a ref since the commit that filed them (seam 2). Git's history
semantics are what the module reads, so a fake would only restate them: each
history shape is built once, by the module-scoped fixture below in one git
fast-import run, and every case asks lines_fate of it through the real git
adapter."""
from __future__ import annotations

import subprocess

import pytest

from orch.git import Git
from orch.git_fake import COULD_NOT
from orch.lines_fate import lines_fate
from conftest import git_argv, git_repo

REF = "main"


def lines(prefix, count):
    """<count> numbered lines, "<prefix> line <n>"."""
    return ["%s line %d" % (prefix, n) for n in range(1, count + 1)]


# The first commit's date, in seconds since the epoch; each later commit is
# dated one second after the one before it.
FIRST_DATE = 1_000_000_000


def data(text):
    """<text> as a git fast-import data command, its length in bytes."""
    return "data %d\n%s\n" % (len(text.encode()), text)


class Author:
    """The author of a history for the repository at <root>: each commit is
    added to a git fast-import stream, and named by its mark there, until
    write hands git the whole stream. The file lines of every commit are kept
    by its mark, so an edit reads its old lines from here, never from git."""

    def __init__(self, root):
        self.root = root
        git_repo(root)
        self.stream = []
        self.files = {}
        self.main = None

    def add(self, branch, parent, files, message):
        """Adds a commit to <branch>: the files of the commit marked <parent>,
        or none when it is None, with <files>, each a path mapped to its
        lines, written over them. The new commit's mark."""
        date = FIRST_DATE + len(self.files)
        mark = ":%d" % (len(self.files) + 1)
        self.stream += ["commit refs/heads/%s\n" % branch, "mark %s\n" % mark,
                        "committer t <t@t> %d +0000\n" % date, data(message)]
        if parent is not None:
            self.stream.append("from %s\n" % parent)
        for path, text in files.items():
            self.stream += ["M 100644 inline %s\n" % path,
                            data("".join(line + "\n" for line in text))]
        kept = {} if parent is None else self.files[parent]
        self.files[mark] = {**kept, **files}
        return mark

    def commit(self, files, message):
        """Commits <files>, each a path mapped to its lines, to main; the new
        commit's mark."""
        self.main = self.add("main", self.main, files, message)
        return self.main

    def edit(self, path, change, message):
        """Commits to main <path>'s lines as <change>, a function of its old
        lines, makes them; the new commit's mark."""
        return self.commit({path: change(self.files[self.main][path])}, message)

    def branch_head(self, name, base, path, change):
        """A PR head off the commit marked <base>, on a branch <name> main
        never merges: <path>'s lines as <change> makes them of its lines at
        <base>, whatever main did to them since. Its mark."""
        return self.add(name, base, {path: change(self.files[base][path])}, "the PR's own edit")

    def orphan_head(self, name, files, message):
        """A head with no parent, on a branch <name>, holding <files> alone;
        its mark."""
        return self.add(name, None, files, message)

    def write(self):
        """Writes every commit added to the repository, in one git process
        that leaves HEAD, the index and the working tree alone: each mark's
        full SHA. A failed import raises, and so does a commit git gave no
        SHA."""
        marks = self.root.with_name("marks")
        subprocess.run(
            git_argv(self.root, "fast-import", "--quiet", "--export-marks=%s" % marks),
            check=True, input="".join(self.stream).encode())
        written = dict(line.split() for line in marks.read_text().splitlines())
        return {mark: written[mark] for mark in self.files}


def replace(n, *text):
    """Line <n> replaced by <text>."""
    return lambda old: old[: n - 1] + list(text) + old[n:]


def reword(n):
    """Line <n> with ", reworded" after it."""
    return lambda old: old[: n - 1] + [old[n - 1] + ", reworded"] + old[n:]


def delete(*spans):
    """Lines <lo>-<hi> of each (lo, hi) span deleted."""
    return lambda old: [
        line for n, line in enumerate(old, 1) if not any(lo <= n <= hi for lo, hi in spans)
    ]


def insert(n, *text):
    """<text> inserted before line <n>."""
    return lambda old: old[: n - 1] + list(text) + old[n - 1 :]


@pytest.fixture(scope="module")
def history(tmp_path_factory):
    """The history every case is asked of: its Git adapter, and a mapping of
    each commit's name to its full SHA. That mapping is made from <marks>,
    which holds each name's mark, once the one import at the end has written
    every commit."""
    author = Author(tmp_path_factory.mktemp("lines-fate") / "repo")
    marks = {}

    # The reviewed code, then a fix of one line and a reword of another.
    marks["head"] = author.commit(
        {"src/app.sh": lines("app", 12), "src/other.sh": lines("other", 4)}, "reviewed")
    marks["fix"] = author.edit("src/app.sh", replace(3, "app line 3, fixed"), "fix line 3")
    marks["reword"] = author.edit("src/app.sh", reword(11), "reword line 11")

    # A PR head that edited a line and never reached main.
    marks["unmerged"] = author.branch_head(
        "pr11", marks["head"], "src/other.sh", replace(2, "other line 2, on the PR only"))

    # A head with no history in common with main.
    marks["unrelated"] = author.orphan_head(
        "unrelated", {"src/other.sh": ["other line 1", "an unrelated line", "other line 2"]},
        "unrelated")

    # Lines shifted down by an insert above them, then fixed, then the file
    # rewritten below them.
    marks["big"] = author.commit({"src/big.sh": lines("big", 300)}, "a big file")
    author.edit("src/big.sh", insert(1, *lines("inserted", 5)), "insert five on top")
    marks["shifted_fix"] = author.edit(
        "src/big.sh", replace(15, "big line 10, fixed"), "fix the shifted line")
    author.edit("src/big.sh", lambda old: old[:199] + [line + ", bulk" for line in old[199:]],
                "rewrite everything below")

    # Lines main later deleted outright, one file per case, each deleted by
    # its own commit.
    names = ("end", "middle", "later", "two", "squashed", "split")
    marks["filed"] = author.commit(
        {"src/del_%s.sh" % name: lines(name, 30) for name in names}, "the deletions' code")
    # This deletion stays the first commit after "filed", so that a reverse
    # blame of the lines names "filed" itself: lines_fate then answers whether
    # that commit reaches main from what it already knows, a path no other
    # case of a commit on main takes.
    marks["end"] = author.edit("src/del_end.sh", delete((18, 25)), "delete the range's end")
    marks["middle"] = author.edit("src/del_middle.sh", delete((14, 16)), "delete its middle")
    marks["later_del"] = author.edit("src/del_later.sh", delete((8, 12)), "delete, then edit")
    marks["later_edit"] = author.edit("src/del_later.sh", reword(1), "a later, unrelated edit")
    author.edit("src/del_two.sh", delete((18, 20)), "delete the range's end first")
    marks["two"] = author.edit("src/del_two.sh", delete((10, 12)), "then delete its start")
    # PR heads off the filed commit, each squash-merged onto main as the same
    # edit, whose lines main then deletes.
    for name in ("squashed", "split"):
        path, pr_line = "src/del_%s.sh" % name, "%s pr line" % name
        marks[name + "_head"] = author.branch_head(
            "pr-" + name, marks["filed"], path, insert(1, pr_line))
        author.edit(path, insert(1, pr_line), "the PR, squash-merged")
    marks["squashed"] = author.edit("src/del_squashed.sh", delete((9, 13)), "delete squashed")
    author.edit("src/del_squashed.sh", reword(26), "a later edit to the squashed file")
    marks["split"] = author.edit("src/del_split.sh", delete((9, 10), (12, 13)), "in two hunks")
    # A PR head adding lines, squash-merged onto main as the same edit; main
    # then deletes the added lines, and a later commit edits the file again.
    marks["added_base"] = author.commit(
        {"src/added.sh": lines("added", 20)}, "the code a PR adds to")
    add = insert(6, "pr added a", "pr added b", "pr added c")
    marks["added_head"] = author.branch_head("pr-added", marks["added_base"], "src/added.sh", add)
    author.edit("src/added.sh", add, "the adding PR, squash-merged")
    marks["added_del"] = author.edit("src/added.sh", delete((6, 8)), "delete the added lines")
    author.edit("src/added.sh", reword(15), "a later edit to the added file")

    # PR heads that never merged, off one base: the filed lines decide, never
    # the file.
    pr_edits = {
        2: insert(6, "pr added a", "pr added b"),
        4: replace(2, "pr replaced"),
        5: lambda old: old[:7] + ["pr above", old[7], old[8], "pr below"] + old[9:],
        12: replace(2, "pr replaced"),
    }
    marks["unm_base"] = author.commit(
        dict({"src/um%d.sh" % n: lines("um%d" % n, 20) for n in pr_edits},
             **{"src/mb.sh": lines("mb", 30)}), "the code the unmerged PRs edit")
    marks["mb_head"] = author.branch_head(
        "mbpr", marks["unm_base"], "src/mb.sh", replace(1, "pr replaced"))
    marks["mb_del"] = author.edit("src/mb.sh", delete((8, 12)), "delete mb's lines")
    for n, change in pr_edits.items():
        marks["um%d" % n] = author.branch_head(
            "unm%d" % n, marks["unm_base"], "src/um%d.sh" % n, change)
    author.edit("src/um2.sh", reword(15), "an unrelated edit to um2")
    marks["um4_del"] = author.edit("src/um4.sh", delete((8, 9)), "delete um4's lines")
    author.edit("src/um4.sh", reword(15), "an unrelated edit to um4")
    author.edit("src/um5.sh", reword(15), "an unrelated edit to um5")
    marks["um12_edit"] = author.edit("src/um12.sh", reword(15), "an edit to um12")

    written = author.write()
    return Git(cwd=str(author.root)), {name: written[mark] for name, mark in marks.items()}


def ask(history, git, filed, path, start, end):
    """lines_fate of lines <start>-<end> of <path> at the commit named
    <filed>, asked of main through <git>: (fate, detail)."""
    sha = history[1]
    return tuple(lines_fate(git, sha[filed], REF, path, start, end))


def fate(result, commit=None):
    """The expected answer: <result>, and the SHA of the commit named
    <commit>, or the empty detail."""
    return result, commit


CASES = {
    # The file is not at the ref.
    "file gone": ("head", "src/none.sh", 1, 1, fate("gone")),
    # The file did not change, or changed only elsewhere.
    "unchanged": ("reword", "src/app.sh", 6, 6, fate("unchanged")),
    "changed elsewhere in the file": ("head", "src/app.sh", 6, 6, fate("unchanged")),
    # The lines a commit since touched.
    "lines changed": ("head", "src/app.sh", 3, 3, fate("changed", "fix")),
    "lines shifted, then changed": ("big", "src/big.sh", 10, 10, fate("changed", "shifted_fix")),
    "reversed range taken as its start": ("head", "src/app.sh", 3, 1, fate("changed", "fix")),
    # A range past the file's end: the newest commit to touch the file.
    "range past the end": ("head", "src/app.sh", 40, 41, fate("changed", "reword")),
    # No merge base: the newest commit to touch the file stands in.
    "no merge base": ("unrelated", "src/other.sh", 2, 2, fate("changed", "head")),
    # Lines main deleted outright, named by the deleting commit.
    "range's end deleted": ("filed", "src/del_end.sh", 10, 20, fate("changed", "end")),
    "range's middle deleted": ("filed", "src/del_middle.sh", 10, 20, fate("changed", "middle")),
    "deleted, then the file edited": (
        "filed", "src/del_later.sh", 10, 10, fate("changed", "later_del")),
    "deleted by two commits": ("filed", "src/del_two.sh", 10, 20, fate("changed", "two")),
    "deleted through a squash merge": (
        "squashed_head", "src/del_squashed.sh", 11, 11, fate("changed", "squashed")),
    "off-ref lines main deleted": ("mb_head", "src/mb.sh", 10, 10, fate("changed", "mb_del")),
    "deleted in two hunks": ("filed", "src/del_split.sh", 9, 13, fate("changed", "split")),
    "off-ref, deleted in two hunks": (
        "split_head", "src/del_split.sh", 10, 14, fate("changed", "split")),
    "off-ref added lines, squash-merged, then deleted": (
        "added_head", "src/added.sh", 6, 8, fate("changed", "added_del")),
    # Off-ref heads: their lines decide, never their file.
    "never-reached": ("unmerged", "src/other.sh", 2, 2, fate("never-reached")),
    "never-reached, added": ("um2", "src/um2.sh", 6, 7, fate("never-reached")),
    "off-ref, held lines deleted": ("um4", "src/um4.sh", 8, 9, fate("changed", "um4_del")),
    "off-ref, inserts around unchanged lines": ("um5", "src/um5.sh", 9, 10, fate("unchanged")),
    "partly never-reached, the rest followed untouched": (
        "um2", "src/um2.sh", 5, 7, fate("never-reached")),
    "past the end, main touched the file": (
        "um12", "src/um12.sh", 25, 25, fate("changed", "um12_edit")),
}


def expected(history, answer):
    result, commit = answer
    return result, history[1][commit] if commit else ""


class Recording:
    """The adapter <git>, each operation asked of it noted, with its
    arguments, in <asked>, in the order asked."""

    def __init__(self, git):
        self._git = git
        self.asked = []

    def __getattr__(self, name):
        operation = getattr(self._git, name)

        def recorded(*args):
            self.asked.append((name, args))
            return operation(*args)

        return recorded


def repeated(asked):
    """The questions of <asked> asked again after their first time."""
    return [question for n, question in enumerate(asked) if question in asked[:n]]


@pytest.mark.parametrize("filed, path, start, end, answer", CASES.values(), ids=list(CASES))
def test_lines_fate_reads_what_became_of_the_filed_lines(history, filed, path, start, end, answer):
    git = Recording(history[0])

    assert ask(history, git, filed, path, start, end) == expected(history, answer)
    assert repeated(git.asked) == []


class Failing:
    """The real adapter <git>, its named operations <names> answering their
    "could not" value, as a git that cannot run them would."""

    def __init__(self, git, *names):
        self._git = git
        self._names = names

    def __getattr__(self, name):
        if name in self._names:
            return lambda *args: COULD_NOT[name]
        return getattr(self._git, name)


FALLBACKS = {
    # A failed diff counts as differing, with no hunks: the lines are followed
    # at their filed numbers.
    "a failed diff": (("file_diff",), "head", "src/app.sh", 3, 3, fate("changed", "fix")),
    # A failed deleting-commit lookup: the newest commit to touch the file
    # stands in.
    "a failed deleting-commit lookup": (
        ("blame_last_seen",), "filed", "src/del_later.sh", 10, 10,
        fate("changed", "later_edit")),
    # ...and when the stand-in fails too, no commit is named: never-reached,
    # never changed with an empty detail.
    "a failed lookup and stand-in": (
        ("blame_last_seen", "newest_file_commit"), "filed", "src/del_later.sh", 10, 10,
        fate("never-reached")),
    # A failed merge-base lookup proves nothing about the lines: they are
    # taken as deleted.
    "a failed merge base": (
        ("merge_base",), "mb_head", "src/mb.sh", 10, 10, fate("changed", "mb_del")),
}


@pytest.mark.parametrize(
    "names, filed, path, start, end, answer", FALLBACKS.values(), ids=list(FALLBACKS))
def test_a_failed_git_operation_takes_its_stand_in(history, names, filed, path, start, end,
                                                    answer):
    git = Recording(Failing(history[0], *names))

    assert ask(history, git, filed, path, start, end) == expected(history, answer)
    assert repeated(git.asked) == []
