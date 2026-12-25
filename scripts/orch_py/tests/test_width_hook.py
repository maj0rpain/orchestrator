"""The repo's dev width hook, orch.width_hook, the bash hook's port:
run in-process on payloads given as text, against a FakeGit whose checkouts
are directories under tmp_path, shellcheck injected as a callable and TMPDIR a
directory of its own. The cases are those of the two deleted bash sections,
the edit width hook's and the bash width hook's, carried over, plus the
nested-repo case, where the port departs from the bash hook, and the two
suffix-filter cases, where a dirty file neither .md nor .sh is left out. Each
asserts what a run leaves - its exit status, its stdout and stderr, and whether
a snapshot is left behind - save the two real-runner tests, which call
shellcheck_runner with no hook run and assert what it answers; the
suffix-filter cases also assert the snapshot's contents and the paths the fake
hashed, and the two cases reporting shellcheck's warnings alone also assert the
calls the shellcheck fake took. The command .claude/settings.json registers,
copied here as COMMAND, is run end to end through the entry script,
scripts/dev/hook-edit-width.py."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from conftest import git_repo, write
from orch import width_hook
from orch.git_fake import FakeGit

PLUGIN_ROOT = Path(__file__).resolve().parents[3]
COMMAND = ('command -v python3 >/dev/null 2>&1 || exit 0; '
           'python3 "$CLAUDE_PROJECT_DIR/scripts/dev/hook-edit-width.py"')

# WIDE is 81 columns, one past the rule; EDGE is 80, the widest a line may be.
EDGE = "word " * 16
WIDE = EDGE + "x"


def doc(line):
    """A covered doc's text whose third line is <line>."""
    return "# T\n\n%s\n" % line


class Checkouts(FakeGit):
    """FakeGit holding checkouts made of real directories under tmp_path: a
    directory inside one of them is in that checkout, and its dirty files are
    those whose bytes differ from what commit() last recorded, each with the
    hash of its bytes - left out, as the adapter leaves them out, when it ends
    in none of the suffixes asked for, is not a regular readable file or its
    name holds a newline. A directory in two checkouts is in the one given
    first. Bound with at(path), as the hook binds the adapter, it answers
    toplevel() and dirty_file_hashes(suffixes) at <path>; it records in
    hashed each path it hashes, and answers None to the latter while
    listing_fails."""

    def __init__(self, *roots):
        super().__init__()
        self.committed = {}
        self.hashed = []
        self.listing_fails = False
        for root in roots:
            self.commit(root)

    def commit(self, root):
        """Records every file under checkout <root> as committed."""
        self.committed[str(root)] = {rel: self._bytes(str(root), rel)
                                     for rel in self._files(str(root))}

    @staticmethod
    def _files(root):
        found = []
        for directory, _, names in os.walk(root):
            found.extend(os.path.relpath(os.path.join(directory, name), root) for name in names)
        return sorted(found)

    @staticmethod
    def _bytes(root, rel):
        try:
            with open(os.path.join(root, rel), "rb") as handle:
                return handle.read()
        except OSError:
            return None

    def at(self, path):
        return Bound(self, path)

    def root_of(self, path):
        """The root of the checkout holding directory <path>, else None:
        what toplevel() of the fake bound at <path> answers."""
        for root in self.committed:
            if os.path.isdir(path) and (path == root or path.startswith(root + "/")):
                return root
        return None

    def listing(self, root, suffixes):
        """The dirty files of checkout <root> ending in one of <suffixes>, as
        (hash, path) pairs: what dirty_file_hashes(suffixes) of the fake bound
        at <root> answers."""
        if self.listing_fails:
            return None
        committed = self.committed[root]
        listing = []
        for rel in self._files(root):
            if not rel.endswith(suffixes):
                continue
            data = self._bytes(root, rel)
            if data is None or "\n" in rel or committed.get(rel) == data:
                continue
            self.hashed.append(rel)
            listing.append((hashlib.sha1(data).hexdigest(), rel))
        return listing


class Bound:
    """Checkouts <checkouts> bound at <path>: its toplevel and dirty files
    read there."""

    def __init__(self, checkouts, path):
        self.checkouts = checkouts
        self.path = path

    def toplevel(self):
        return self.checkouts.root_of(self.path)

    def dirty_file_hashes(self, suffixes):
        return self.checkouts.listing(self.path, suffixes)


def checkout(tmp_path, name="repo"):
    """A checkout's directory under tmp_path holding one committed covered doc,
    docs/ok.md, and one committed script, ok.sh: its path, a str."""
    root = tmp_path / name
    write(root, "docs/ok.md", raw=doc(EDGE))
    write(root, "ok.sh", "#!/usr/bin/env bash", "echo ok")
    return str(root)


class Shellcheck:
    """The shellcheck runner: answers <out> as shellcheck's stdout for every
    file, recording each (root, file) it is run on."""

    def __init__(self, out=""):
        self.out = out
        self.runs = []

    def __call__(self, root, file):
        self.runs.append((root, file))
        return self.out, ""


def no_shellcheck(root, file):
    """The runner of a host with no shellcheck on PATH."""
    return None


def run(git, stdin_text, env, shellcheck=no_shellcheck):
    """The hook on <stdin_text>: (exit status, stderr)."""
    result = width_hook.main(stdin_text, env, git=git, shellcheck=shellcheck)
    assert result.out == ""
    return result.status, result.err


def edit(file):
    """An Edit payload naming <file>."""
    return json.dumps({"tool_input": {"file_path": str(file)}})


def past(rel, line, cols=81):
    """The width finding for line <line> of <rel>, with its newline."""
    return "%s:%d: %d columns, past 80\n" % (rel, line, cols)


# --- the Edit path ---------------------------------------------------------------------


def test_an_edit_leaving_a_covered_doc_wide_reports_its_line_at_exit_2(tmp_path, hook_env):
    root = checkout(tmp_path)
    wide = write(tmp_path / "repo", "docs/wide.md", raw=doc(WIDE))

    assert run(Checkouts(root), edit(wide), hook_env) == (2, past("docs/wide.md", 3))


def test_an_edit_leaving_a_covered_doc_at_80_columns_is_silent(tmp_path, hook_env):
    root = checkout(tmp_path)

    assert run(Checkouts(root), edit(root + "/docs/ok.md"), hook_env) == (0, "")


@pytest.mark.parametrize("rel", ["other/wide.md", "notes.txt", "CHANGELOG.md"],
                         ids=["uncovered md", "neither md nor sh", "spared root md"])
def test_an_edit_of_a_wide_file_the_rule_does_not_cover_is_silent(tmp_path, hook_env, rel):
    root = checkout(tmp_path)
    wide = write(tmp_path / "repo", rel, WIDE)

    assert run(Checkouts(root), edit(wide), hook_env) == (0, "")


def test_an_edit_of_a_script_reports_shellcheck_s_warnings_run_from_its_root(
        tmp_path, hook_env):
    root = checkout(tmp_path)
    script = write(tmp_path / "repo", "scripts/warn.sh", "#!/usr/bin/env bash", "unused=1")
    shellcheck = Shellcheck("In scripts/warn.sh line 2:\nunused=1\n^-- SC2034 (warning)\n\n")

    assert run(Checkouts(root), edit(script), hook_env, shellcheck) == (
        2, "In scripts/warn.sh line 2:\nunused=1\n^-- SC2034 (warning)\n")
    assert shellcheck.runs == [(root, str(script))]


def test_an_edit_of_a_clean_script_is_silent(tmp_path, hook_env):
    root = checkout(tmp_path)

    assert run(Checkouts(root), edit(root + "/ok.sh"), hook_env, Shellcheck()) == (0, "")


def test_an_edit_of_a_script_reports_its_width_findings_before_shellcheck_s(tmp_path, hook_env):
    root = checkout(tmp_path)
    script = write(tmp_path / "repo", "scripts/w.sh", "#!/usr/bin/env bash", "# " + WIDE)

    assert run(Checkouts(root), edit(script), hook_env, Shellcheck("SC2034\n")) == (
        2, past("scripts/w.sh", 2, 83) + "SC2034\n")


def test_with_no_shellcheck_on_path_only_shellcheck_is_skipped(tmp_path, hook_env):
    root = checkout(tmp_path)
    warn = write(tmp_path / "repo", "scripts/warn.sh", "#!/usr/bin/env bash", "unused=1")
    wide = write(tmp_path / "repo", "scripts/w.sh", "#!/usr/bin/env bash", "# " + WIDE)
    git = Checkouts(root)

    assert run(git, edit(warn), hook_env, no_shellcheck) == (0, "")
    assert run(git, edit(wide), hook_env, no_shellcheck) == (2, past("scripts/w.sh", 2, 83))


def test_an_edit_of_a_file_outside_any_repo_is_silent(tmp_path, hook_env):
    root = checkout(tmp_path)
    wide = write(tmp_path / "norepo", "docs/wide.md", raw=doc(WIDE))

    assert run(Checkouts(root), edit(wide), hook_env) == (0, "")


@pytest.mark.parametrize("stdin_text", [
    edit("/no/such/docs/missing.md"), "not json",
    "[1]",
    '{"tool_input":"docs/ok.md"}',
], ids=["a missing file", "malformed stdin", "not an object", "tool_input not an object"])
def test_an_edit_payload_naming_no_checkable_file_is_silent(tmp_path, hook_env, stdin_text):
    assert run(Checkouts(checkout(tmp_path)), stdin_text, hook_env) == (0, "")


def test_a_file_in_a_second_repo_is_judged_by_its_own_root(tmp_path, hook_env, monkeypatch):
    first = checkout(tmp_path, "first")
    second = checkout(tmp_path, "second")
    write(tmp_path / "second", "docs/ok.md", WIDE)
    monkeypatch.chdir(first)

    assert run(Checkouts(first, second), edit(second + "/docs/ok.md"), hook_env) == (
        2, past("docs/ok.md", 1))


def test_the_real_runner_answers_none_with_no_shellcheck_on_path(tmp_path):
    write(tmp_path, "warn.sh", "#!/usr/bin/env bash", "unused=1")

    assert width_hook.shellcheck_runner({"PATH": str(tmp_path)})(str(tmp_path), "warn.sh") is None


@pytest.mark.skipif(shutil.which("shellcheck") is None, reason="needs shellcheck")
def test_the_real_runner_runs_shellcheck_at_warning_severity_from_the_root(tmp_path):
    write(tmp_path, "warn.sh", "#!/usr/bin/env bash", "unused=1", "[ $x = 1 ] || true")

    out, err = width_hook.shellcheck_runner(dict(os.environ))(str(tmp_path), "warn.sh")

    assert ("SC2034" in out, "SC2086" in out, err) == (True, False, "")


# --- the Bash path ---------------------------------------------------------------------


def bash(event, cwd, use_id="t1", session="s1"):
    """A Bash payload of <event> run in <cwd>, None leaving it out, as an
    empty <use_id> leaves out tool_use_id."""
    payload = {"hook_event_name": event, "tool_name": "Bash", "session_id": session,
               "tool_input": {"command": "x"}}
    if cwd is not None:
        payload["cwd"] = str(cwd)
    if use_id:
        payload["tool_use_id"] = use_id
    return json.dumps(payload)


def call(git, cwd, change, env, event="PostToolUse", shellcheck=no_shellcheck, after=None):
    """A Bash call in <cwd>: its Pre, then <change>() as the call's work,
    then its <event> in <after> (default <cwd>) with the same tool_use_id.
    Pre must be silent: the Post's (exit status, stderr)."""
    assert run(git, bash("PreToolUse", cwd), env, shellcheck) == (0, "")
    change()
    return run(git, bash(event, cwd if after is None else after), env, shellcheck)


def snapshots(env):
    """The snapshots left in the hook's TMPDIR."""
    return sorted(os.listdir(env["TMPDIR"]))


def rewrite(root, rel, text):
    """The call's work: <root>/<rel> made to hold <text>."""
    return lambda: write(Path(root), rel, raw=text)


def test_a_bash_call_making_a_committed_doc_wide_reports_it_at_exit_2(tmp_path, hook_env):
    root = checkout(tmp_path)

    assert call(Checkouts(root), root, rewrite(root, "docs/ok.md", doc(WIDE)), hook_env) == (
        2, past("docs/ok.md", 3))
    assert snapshots(hook_env) == []


def test_a_bash_call_changing_no_file_is_silent(tmp_path, hook_env):
    root = checkout(tmp_path)

    assert call(Checkouts(root), root, lambda: None, hook_env) == (0, "")
    assert snapshots(hook_env) == []


def test_an_already_dirty_wide_file_the_call_leaves_alone_is_silent(tmp_path, hook_env):
    root = checkout(tmp_path)
    git = Checkouts(root)
    write(Path(root), "docs/ok.md", raw=doc(WIDE))

    assert call(git, root, lambda: None, hook_env) == (0, "")


def test_an_already_dirty_file_the_call_widens_is_reported(tmp_path, hook_env):
    root = checkout(tmp_path)
    git = Checkouts(root)
    write(Path(root), "docs/ok.md", raw=doc(EDGE) + "extra\n")

    assert call(git, root, rewrite(root, "docs/ok.md", doc(WIDE) + "extra\n"), hook_env) == (
        2, past("docs/ok.md", 3))


@pytest.mark.parametrize("rel", ["README.md", "docs/sub/deep/n.md"],
                         ids=["a new top-level file", "a file in a new directory"])
def test_a_new_untracked_wide_file_is_reported(tmp_path, hook_env, rel):
    root = checkout(tmp_path)

    assert call(Checkouts(root), root, rewrite(root, rel, WIDE + "\n"), hook_env) == (
        2, past(rel, 1))


def test_post_tool_use_failure_checks_a_failed_call_as_post_tool_use_does(tmp_path, hook_env):
    root = checkout(tmp_path)

    assert call(Checkouts(root), root, rewrite(root, "docs/ok.md", doc(WIDE)), hook_env,
                event="PostToolUseFailure") == (2, past("docs/ok.md", 3))
    assert snapshots(hook_env) == []


def test_a_deleted_file_is_silent(tmp_path, hook_env):
    root = checkout(tmp_path)

    assert call(Checkouts(root), root, lambda: os.remove(root + "/docs/ok.md"),
                hook_env) == (0, "")


def test_a_wide_file_neither_md_nor_sh_is_silent(tmp_path, hook_env):
    root = checkout(tmp_path)

    assert call(Checkouts(root), root, rewrite(root, "notes.txt", WIDE + "\n"),
                hook_env) == (0, "")


def test_pre_s_snapshot_holds_its_root_and_the_dirty_md_and_sh_files_only(tmp_path, hook_env):
    root = checkout(tmp_path)
    git = Checkouts(root)
    write(Path(root), "docs/ok.md", raw="doc\n")
    write(Path(root), "ok.sh", raw="script\n")
    write(Path(root), "tool.py", raw="code\n")

    assert run(git, bash("PreToolUse", root), hook_env) == (0, "")
    # Each hash is sha1sum's of the file's text.
    assert Path(width_hook.snapshot_path(hook_env, "s1", "t1")).read_text() == (
        "root\t%s\n"
        "c29269e3eaf0535aaa4ab9c8bb90b87f01a71f00\tdocs/ok.md\n"
        "3833de1724aba85be072244d222595c697c29a87\tok.sh\n" % root)


def test_a_call_beside_a_dirty_file_of_another_suffix_never_hashes_it(tmp_path, hook_env):
    root = checkout(tmp_path)
    git = Checkouts(root)
    write(Path(root), "ok.sh", raw="echo dirty\n")
    write(Path(root), "tool.py", raw="code\n")

    assert call(git, root, rewrite(root, "docs/ok.md", doc(EDGE) + "more\n"), hook_env) == (
        0, "")
    # Pre hashes the dirty script, Post the changed doc and the script.
    assert git.hashed == ["ok.sh", "docs/ok.md", "ok.sh"]


def test_a_call_editing_another_checkout_is_silent(tmp_path, hook_env):
    root = checkout(tmp_path)
    other = checkout(tmp_path, "other")

    assert call(Checkouts(root, other), root, rewrite(other, "docs/ok.md", doc(WIDE)),
                hook_env) == (0, "")


def test_a_bash_call_changing_a_script_reports_shellcheck_s_warnings(tmp_path, hook_env):
    root = checkout(tmp_path)
    shellcheck = Shellcheck("SC2034\n")

    assert call(Checkouts(root), root, rewrite(root, "ok.sh", "echo ok\nunused=1\n"), hook_env,
                shellcheck=shellcheck) == (2, "SC2034\n")
    assert shellcheck.runs == [(root, root + "/ok.sh")]


def test_a_call_moving_its_cwd_out_of_pre_s_checkout_is_silent_and_drops_the_snapshot(
        tmp_path, hook_env):
    root = checkout(tmp_path)
    dirty = checkout(tmp_path, "dirty")
    git = Checkouts(root, dirty)
    write(Path(dirty), "docs/ok.md", raw=doc(WIDE))

    assert call(git, root, rewrite(root, "docs/third.md", doc(WIDE)), hook_env,
                after=tmp_path / "dirty") == (0, "")
    assert snapshots(hook_env) == []


def test_post_with_no_snapshot_is_silent(tmp_path, hook_env):
    root = checkout(tmp_path)

    assert run(Checkouts(root), bash("PostToolUse", root, "never-seen"), hook_env) == (0, "")


@pytest.mark.parametrize("event", ["PreToolUse", "PostToolUse"])
def test_a_payload_with_no_tool_use_id_is_silent_and_leaves_no_snapshot(
        tmp_path, hook_env, event):
    root = checkout(tmp_path)

    assert run(Checkouts(root), bash(event, root, use_id=""), hook_env) == (0, "")
    assert snapshots(hook_env) == []


def test_another_bash_event_is_silent_and_leaves_no_snapshot(tmp_path, hook_env):
    root = checkout(tmp_path)

    assert run(Checkouts(root), bash("Notification", root), hook_env) == (0, "")
    assert snapshots(hook_env) == []


def test_pre_outside_any_repo_writes_no_snapshot(tmp_path, hook_env):
    (tmp_path / "norepo").mkdir()

    assert run(Checkouts(), bash("PreToolUse", tmp_path / "norepo"), hook_env) == (0, "")
    assert snapshots(hook_env) == []


def test_pre_without_a_cwd_writes_no_snapshot_from_a_checkout_s_directory(
        tmp_path, hook_env, monkeypatch):
    root = checkout(tmp_path)
    monkeypatch.chdir(root)

    assert run(Checkouts(root), bash("PreToolUse", None), hook_env) == (0, "")
    assert snapshots(hook_env) == []


@pytest.mark.parametrize("event", ["PostToolUse", "PostToolUseFailure"])
def test_a_post_without_a_cwd_is_silent_and_drops_pre_s_snapshot(tmp_path, hook_env, event):
    root = checkout(tmp_path)
    git = Checkouts(root)

    assert run(git, bash("PreToolUse", root), hook_env) == (0, "")
    assert len(snapshots(hook_env)) == 1
    write(Path(root), "docs/ok.md", raw=doc(WIDE))
    assert run(git, bash(event, None), hook_env) == (0, "")
    assert snapshots(hook_env) == []


def test_an_unwritable_tmpdir_leaves_pre_and_post_silent(tmp_path, hook_env):
    root = checkout(tmp_path)
    git = Checkouts(root)
    hook_env["TMPDIR"] = str(write(tmp_path, "a-file", "not a directory"))

    assert call(git, root, rewrite(root, "docs/ok.md", doc(WIDE)), hook_env) == (0, "")


def test_a_post_on_a_snapshot_it_cannot_use_is_silent_and_drops_it(tmp_path, hook_env):
    root = checkout(tmp_path)
    snap = width_hook.snapshot_path(hook_env, "s1", "t1")
    Path(snap).write_bytes(b"garbage\n")
    write(Path(root), "docs/ok.md", raw=doc(WIDE))

    assert run(Checkouts(root), bash("PostToolUse", root), hook_env) == (0, "")
    assert snapshots(hook_env) == []


def test_a_pre_whose_listing_fails_writes_no_snapshot(tmp_path, hook_env):
    root = checkout(tmp_path)
    git = Checkouts(root)
    git.listing_fails = True

    assert run(git, bash("PreToolUse", root), hook_env) == (0, "")
    assert snapshots(hook_env) == []


def test_a_post_whose_listing_fails_is_silent_and_drops_the_snapshot(tmp_path, hook_env):
    root = checkout(tmp_path)
    git = Checkouts(root)

    def widen_and_fail():
        write(Path(root), "docs/ok.md", raw=doc(WIDE))
        git.listing_fails = True

    assert call(git, root, widen_and_fail, hook_env) == (0, "")
    assert snapshots(hook_env) == []


def test_a_checking_step_that_raises_is_silent_and_leaves_no_snapshot(tmp_path, hook_env):
    root = checkout(tmp_path)
    git = Checkouts(root)

    def raising(root_, file):
        raise OSError("shellcheck could not start")

    assert run(git, bash("PreToolUse", root), hook_env, raising) == (0, "")
    write(Path(root), "ok.sh", "echo changed")
    assert run(git, bash("PostToolUse", root), hook_env, raising) == (0, "")
    assert snapshots(hook_env) == []


def test_a_changed_file_under_a_repo_nested_in_the_checkout_is_judged_by_the_snapshot_s_root(
        tmp_path, hook_env):
    root = checkout(tmp_path)
    inner = os.path.join(root, "docs", "inner")
    os.makedirs(inner)
    git = Checkouts(inner, root)

    assert call(git, root, rewrite(root, "docs/inner/notes.md", doc(WIDE)), hook_env) == (
        2, past("docs/inner/notes.md", 3))


# --- the registered command and the entry script ------------------------------


def run_command(stdin_text, cwd):
    """The settings.json command run as the host runs it: `sh -c`,
    CLAUDE_PROJECT_DIR this checkout's root, the payload on stdin.
    The finished process."""
    command_env = dict(os.environ, CLAUDE_PROJECT_DIR=str(PLUGIN_ROOT),
                       PYTHONDONTWRITEBYTECODE="1")
    return subprocess.run(["sh", "-c", COMMAND], input=stdin_text.encode(), env=command_env,
                          cwd=str(cwd), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          timeout=60)


def test_the_command_reports_an_edit_s_wide_line_in_a_real_repo_at_exit_2(tmp_path):
    git_repo(tmp_path / "repo")
    wide = write(tmp_path / "repo", "docs/wide.md", raw=doc(WIDE))

    ran = run_command(edit(wide), tmp_path)

    assert (ran.returncode, ran.stdout, ran.stderr) == (
        2, b"", past("docs/wide.md", 3).encode())
