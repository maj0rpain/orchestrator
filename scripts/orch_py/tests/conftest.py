"""The pytest suite's shared setup: every test starts from a clean
environment, and no test reaches the real gh.

The real-gh guard: a stub gh first on PATH that logs its arguments and exits
1. It answers nothing, so a test that reaches gh without a fixture gh of its
own (which goes ahead of it) fails, and the guard's teardown fails the test
naming each logged call.

Every test's whole protocol runs under the protocol bound, whose hooks it
imports from protocol_bound, and a fixture teardown stops a process it
started through stop.
"""
from __future__ import annotations

import ast
import atexit
import builtins
import calendar
import contextlib
import errno
import fcntl
import functools
import hashlib
import io
import json
import os
import re
import shlex
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

import pytest

from orch import (audit, autopilot, branch, common, finding_triage, handoff, issue, pr, review,
                  review_pass, spec, spec_review, ticket_worktree, verification)
from orch.archive import ArchiveRefused
from orch.branch_record import branch_record_key
from orch.breakage_issue import MARKER as BREAKAGE_MARKER
from orch.cli import run_context
from orch.common import read_bytes_opt, rm_rf
from orch.gh import (LABEL_READ_LIMIT, ClosingPr, FlowRow, IssueBlocker, ListedBlocker,
                     Unparsed)
from orch.gh_fake import FakeGh, FakeStore
# gh's primary-limit wording, named in the fake, for the tests that import it from here.
from orch.gh_fake import API_LIMIT  # noqa: F401
from orch.git import Git, GitFailure, Worktree
from orch.git_fake import FakeGit
from orch.lines_fate import lines_fate
from orch.marked_comment import marked_comment_write
from orch.repo import RepoPin
from orch.triage_labels import LABELS_DOC
# The protocol bound's hooks, which pytest finds by name here.
from protocol_bound import (pytest_configure, pytest_exception_interact,  # noqa: F401
                            pytest_runtest_protocol, pytest_unconfigure)

# A gh failure's stderr: its first line is the reason a message names.
GH_502 = "HTTP 502: Bad Gateway\nsecond line"
# The ASCII whitespace GitHub trims from an issue title's ends.
ASCII_SPACE = " \t\n\r\v\f"
# The root of the checkout a test runs in when it needs no file there: no
# triage-labels doc, so every role is its own label.
CHECKOUT = "/nonexistent/checkout"
# The line orch.sh dies with outside a checkout: its directory, then its
# remedy, the place to cd into.
NOT_IN_A_REPOSITORY = (
    "orch: not inside a git repository (%s) - cd into %s and run orch.sh there;"
    " a mktemp path is for files, not the working directory\n")
# NOT_IN_A_REPOSITORY's remedy when no checkout is known to send the caller back to.
GENERIC_REMEDY = "the repo's checkout (its root or a worktree)"
# The variables naming a git config file other than $HOME's, unset so a test's
# HOME holds the only global config git reads or writes.
GLOBAL_CONFIG = ("GIT_CONFIG_GLOBAL", "XDG_CONFIG_HOME")

# os.kill and os.killpg as they are when this setup is imported, before any
# test fakes them, for a teardown to stop what a test started whatever the
# test faked.
REAL_KILL = os.kill
REAL_KILLPG = os.killpg
# The most seconds a teardown waits for a process it stopped. The protocol
# bound backs it.
TEARDOWN_WAIT = 5


def stop(*started, group=False):
    """Stops each of <started>, started Popens, or with <group> the process
    group each leads: SIGKILL to every one through the real kill saved above,
    then one wait of at most TEARDOWN_WAIT for them all. A process already
    gone is no error. Those still there when the wait runs out are left as
    they are, and the stop fails naming each."""
    for popen in started:
        try:
            if group:
                REAL_KILLPG(popen.pid, signal.SIGKILL)
            elif popen.poll() is None:
                REAL_KILL(popen.pid, signal.SIGKILL)
        except OSError:
            pass
    deadline = time.monotonic() + TEARDOWN_WAIT
    left = []
    for popen in started:
        try:
            popen.wait(timeout=max(0, deadline - time.monotonic()))
        except subprocess.TimeoutExpired:
            left.append("process %d (%s)" % (popen.pid, popen.args))
    if left:
        pytest.fail("teardown: %s still running %s s after SIGKILL"
                    % (", ".join(left), TEARDOWN_WAIT))


def kill_recorded(*pids, group=False):
    """Sends SIGKILL to each of <pids>, processes a test only recorded, never
    started as a Popen it can wait for, or with <group> the process group each
    leads, through the real kill saved above, and waits for none. A pid
    already gone is no error."""
    kill = REAL_KILLPG if group else REAL_KILL
    for pid in pids:
        try:
            kill(pid, signal.SIGKILL)
        except OSError:
            pass


# The stop signals, INT and TERM, in the order a stop handler's install sets them.
STOPS = (signal.SIGINT, signal.SIGTERM)
# Each stop signal's other one.
OTHER_STOP = {signal.SIGINT: signal.SIGTERM, signal.SIGTERM: signal.SIGINT}
# A test run once for each stop signal, INT then TERM, as signum.
SIGNALS = pytest.mark.parametrize("signum", STOPS, ids=["INT", "TERM"])


class Interrupted(BaseException):
    """What a raising stop handler raises, as Python's default INT handler
    raises KeyboardInterrupt."""


def raise_interrupted(signum, frame):
    raise Interrupted()


def raised_before(monkeypatch, signum, hows, raised):
    """A raising <signum> handler in place, each Interrupted it raises
    appended to <raised>, in order, and <signum> raised for real just before
    each of the next pthread_sigmask calls whose how is <hows>' next, in
    order: one that lands just before a hold starts (SIG_BLOCK) or ends
    (SIG_UNBLOCK). The caller puts <signum>'s own handler back."""
    left = list(hows)
    real = signal.pthread_sigmask

    def record_and_raise(received, frame):
        raised.append(Interrupted())
        raise raised[-1]

    def sigmask(how, mask):
        if left and how == left[0]:
            left.pop(0)
            signal.raise_signal(signum)
        return real(how, mask)

    signal.signal(signum, record_and_raise)
    monkeypatch.setattr(signal, "pthread_sigmask", sigmask)


@contextlib.contextmanager
def stops_set_to(handler):
    """Both stops, INT and TERM, set to <handler> while entered, and the
    saved ones put back on leaving, each through the real signal.signal,
    captured on entering - before a test monkeypatches it - so the restore
    goes through it too."""
    real = signal.signal
    saved = {signum: real(signum, handler) for signum in STOPS}
    try:
        yield
    finally:
        for signum, previous in saved.items():
            real(signum, previous)


@pytest.fixture
def raising_stops():
    """Raising INT and TERM handlers in place before the code under test,
    and the process's own put back after the test."""
    with stops_set_to(raise_interrupted):
        yield


def stop_raised_once_set(monkeypatch, handler, pick):
    """A stop raised for real the first time the code under test sets INT or
    TERM to <handler>: <pick>(the signal just set). It lands right between
    two of its handler steps."""
    real = signal.signal
    raised = []

    def set_handler(signum, new):
        previous = real(signum, new)
        if signum in STOPS and new is handler and not raised:
            raised.append(pick(signum))
            signal.raise_signal(raised[0])
        return previous

    monkeypatch.setattr(signal, "signal", set_handler)


_TMP_SEQ = 0


@pytest.fixture(scope="session")
def _worker_basetemp(tmp_path_factory):
    return tmp_path_factory.getbasetemp()


@pytest.fixture
def tmp_path(_worker_basetemp):
    """O(1) per-test temporary directory under pytest's basetemp, avoiding
    pytest's O(N^2) os.scandir(basetemp) and `current` symlink churn across
    7,336 tests."""
    global _TMP_SEQ
    idx = _TMP_SEQ
    _TMP_SEQ += 1
    path = _worker_basetemp / ("t%d" % idx)
    path.mkdir(mode=0o700)
    return path


@pytest.fixture
def store(tmp_path):
    """The gh fake's store, an empty directory: tmp_path/store."""
    path = tmp_path / "store"
    path.mkdir()
    return path


@pytest.fixture
def seed(store):
    """The store's FakeStore, which seeds the store and reads it back - where
    a test reads or writes a store field, but for the exceptions
    CONTRIBUTING's Develop section names: a held operation's fifo, and
    snapshot. Its readers answer the parsed values the fake itself reads:
    state_of, labels_of, title_of, body_of, comments_of, reason_of
    and duplicate_of for an issue; pr_state_of, pr_body_of, pr_comments_of,
    draft_of, pr_head_of, pr_base_of, pr_title_of and pr_labels_of for a PR;
    pr_numbers, blockers_of, sub_issues_of, repo_labels and comment_reads; and
    evidence_reads, checks_reads, reruns, gh_calls and claim_held.
    repo_labels answers each label as a parsed (name, colour, description)
    tuple, in the store's order. A single value the store lacks reads as
    None, a list as empty. One more reader, settled, answers raw files keyed
    by layout path, as snapshot does: the whole store but its fault
    injection and read-side bookkeeping."""
    return FakeStore(str(store))


@pytest.fixture
def root(tmp_path):
    """The checkout's root, tmp_path/repo resolved, an empty directory - the
    toplevel a test's FakeGit names; no triage-labels doc unless a test
    writes one. A test file whose checkout needs more defines its own."""
    path = tmp_path.resolve() / "repo"
    path.mkdir()
    return path


def move_elsewhere(tmp_path, monkeypatch):
    """The process moved into <tmp_path>/elsewhere, for a verb handed a
    checkout root apart from it: a repository of its own, with no origin and
    an unborn branch recording no base. A test whose setup must run first
    calls it after that setup: the directory."""
    path = tmp_path / "elsewhere"
    git_repo(path)
    monkeypatch.chdir(path)
    return path


@pytest.fixture
def elsewhere(tmp_path, monkeypatch):
    """The process's directory, moved there as move_elsewhere moves it."""
    return move_elsewhere(tmp_path, monkeypatch)


@pytest.fixture
def standards_docs(root):
    """root holding a Standards resolution's empty fixture documents:
    docs/agents/{c,p,q}.md, docs/deep/third.md and CONTRIBUTING.md."""
    for name in ("docs/agents/c.md", "docs/agents/p.md", "docs/agents/q.md",
                 "docs/deep/third.md", "CONTRIBUTING.md"):
        write(root, name, raw="")
    return root


def snapshot(store):
    """Every file the store holds, with its contents - but the comment-read
    counter, which a read bumps."""
    files = {}
    for directory, _, names in os.walk(str(store)):
        for name in names:
            path = os.path.join(directory, name)
            relative = os.path.relpath(path, str(store))
            if relative != "comment_reads":
                with open(path, "rb") as f:
                    files[relative] = f.read()
    return files


def marker_of(kind, phase, tag=""):
    """The hidden marker line a comment of <kind> in <phase> opens with,
    without its newline."""
    return marked_comment_write(kind, phase, tag).rstrip("\n")


def breakage_issue_body(base, commit):
    """The body, in GitHub's CRLF lines, of the issue of a breakage of <base>
    since <commit>, opening with its hidden marker."""
    return BREAKAGE_MARKER % (base, commit) + "\r\n@ann It broke.\r\n"


def iso(epoch):
    """Epoch seconds as the UTC timestamp a pause file or a claim holds."""
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(epoch))


def alive(pid):
    """Whether the process <pid> runs, a zombie counted as gone."""
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    try:
        stat = Path("/proc/%d/stat" % pid).read_text()
    except OSError:
        return False
    # The state is the first word after the command name's closing paren.
    return stat.rsplit(") ", 1)[-1].split()[0] != "Z"


def stat_of(pid, start):
    """A /proc/<pid>/stat line whose field 22, the process start, is
    <start>."""
    fields = ["S"] + [str(n) for n in range(4, 22)] + [start] + ["0"] * 10
    return "%d (python3 x) %s\n" % (pid, " ".join(fields))


# The process start the fake /proc of the proc fixture gives this process.
PROC_START = "424242"


def proc_add(proc, pid, start):
    """Process <pid>, started at <start>, added to the fake /proc <proc>."""
    (proc / str(pid)).mkdir(parents=True)
    (proc / str(pid) / "stat").write_text(stat_of(pid, start))


@pytest.fixture
def proc(tmp_path):
    """A fake /proc, tmp_path/proc, holding this process, started at
    PROC_START: its path, for ORCH_PROC_DIR."""
    path = tmp_path / "proc"
    proc_add(path, os.getpid(), PROC_START)
    return path


@pytest.fixture
def claude_bin(tmp_path):
    """tmp_path/bin, a directory holding an executable `claude` that exits
    0: its path, for PATH."""
    path = tmp_path / "bin"
    path.mkdir()
    (path / "claude").write_text("#!/bin/sh\nexit 0\n")
    (path / "claude").chmod(0o755)
    return path


def file_texts(directory):
    """The text of each file directly in <directory>, by name."""
    return {path.name: path.read_text(encoding="utf-8") for path in directory.iterdir()}


def files_under(path):
    """Every file under <path>, a Path, by its POSIX path relative to it,
    sorted."""
    return sorted(p.relative_to(path).as_posix() for p in path.rglob("*") if p.is_file())


def orch_files(root, folder, *names):
    """Writes each of <names> into <root>'s .orchestrator/<folder>, holding
    its own name: the folder, a Path."""
    directory = root / ".orchestrator" / folder
    directory.mkdir(parents=True, exist_ok=True)
    for name in names:
        (directory / name).write_text(name)
    return directory


def state_json(root):
    """The flow's state.json in the checkout at <root>, a Path."""
    return root / ".orchestrator" / "state.json"


def exclude_of(root):
    """The git exclude file of the repository at <root>, a Path whose .git is a
    directory: a main checkout's, never a linked worktree's, whose .git is a
    file."""
    return root / ".git" / "info" / "exclude"


def flow_state(root, phase, issue, branch=None):
    """<root>'s state.json, written to record a flow at <phase> on <issue>
    and <branch>, each as a JSON value (None for null); its path."""
    return hold_flow(root, slug="x", phase=phase, issue=issue, branch=branch)


def lines(*texts):
    """<texts> as a file's lines, each ending in a newline."""
    return "".join(text + "\n" for text in texts)


def write(root, relative, *texts, raw=None):
    """<texts>, each ending in a newline - or <raw> as it is - written to
    <root>/<relative>, a Path's, its directories made: its path."""
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(lines(*texts) if raw is None else raw)
    return path


def append_nul_line(path):
    """Appends one line holding a NUL byte to the file at <path>."""
    with open(path, "a") as f:
        f.write("\0\n")


def write_files(root, files):
    """Each of <files>, a name-to-text dict, written raw into <root>, a
    Path, made as needed."""
    root.mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        write(root, name, raw=text)


def record(root, i, *texts, raw=None, under="", report=""):
    """Iteration <i>'s review record in <root>, holding <texts> or <raw> as
    write takes them, in the review directory or its <under> folder - or,
    with <report>, its iteration-NN-<report>.md reviewer's report: its
    path."""
    name = "iteration-%02d%s.md" % (i, "-" + report if report else "")
    return write(root, Path(".orchestrator", "review", under, name), *texts, raw=raw)


def write_labels_doc(root, text):
    """Writes <text> as the triage-labels doc of the checkout at <root>, a
    Path, making its directories as needed."""
    write(root, LABELS_DOC, raw=text)


# The triage-labels doc's role table header: its column names, then its
# separator row.
LABELS_TABLE = (
    "| Label in mattpocock/skills | Label in our tracker | Meaning |\n"
    "| --- | --- | --- |\n"
)


def labels_doc(*rows):
    """A triage-labels doc's text, its role table mapping each (role, label)
    row."""
    table = ["| `%s` | `%s` | Meant |\n" % row for row in rows]
    return "# Triage Labels\n\n" + LABELS_TABLE + "".join(table)


def checkout(tmp_path, doc=None):
    """A checkout rooted at tmp_path/repo, holding <doc> as its triage-labels
    doc when one is given: its git adapter, a FakeGit."""
    repo = tmp_path / "repo"
    repo.mkdir()
    if doc is not None:
        write_labels_doc(repo, doc)
    return FakeGit(toplevel=str(repo))


# Skips a test that reads the standard library's module names, which Python
# has only from 3.10; the plugin's floor is 3.9.
needs_stdlib_module_names = pytest.mark.skipif(
    not hasattr(sys, "stdlib_module_names"), reason="needs Python 3.10")

# Skips a test that reads a process's start time from /proc, which not every
# machine has.
needs_proc = pytest.mark.skipif(not os.path.isdir("/proc/self"), reason="needs /proc")


def _imported_roots(path):
    """The top-level name of every module <path> imports, relative imports
    left out."""
    tree = ast.parse(path.read_text())
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            names.add(node.module.split(".")[0])
    return names


def foreign_imports(files):
    """Each of <files>, Paths, that imports a top-level module outside the
    standard library and orch, by its name: the sorted list of those
    modules. A test using it carries needs_stdlib_module_names."""
    native = set(sys.stdlib_module_names) | {"orch"}
    foreign = {path.name: sorted(_imported_roots(path) - native) for path in files}
    return {name: roots for name, roots in foreign.items() if roots}


# The orch package's parent directory, put first on a fresh interpreter's path.
PACKAGE_ROOT = Path(__file__).resolve().parent.parent

# What fresh_loaded runs before its code: the package root, formatted in,
# first on the path.
FRESH_PROLOGUE = "import sys\nsys.path.insert(0, %r)\n"

# The fixed start of fresh_loaded's report line, so a run that never reached
# its report is told apart from one that found nothing loaded.
FRESH_MARKER = "loaded:"

# What fresh_loaded runs after its code: a line on stderr, FRESH_MARKER then
# the watched modules found loaded, the marker and the watched tuple both
# formatted in as literals. Its leading newline keeps it apart from whatever
# the code wrote to stderr.
FRESH_EPILOGUE = """
import sys
sys.stderr.write("\\n" + %r + " " + " ".join(m for m in %r if m in sys.modules))
"""


def fresh_loaded(code, *argv, watched):
    """<code> run with <argv> as its sys.argv[1:] in a fresh interpreter
    started with -I and -B, so it writes no __pycache__ into the checkout
    (-I drops PYTHONDONTWRITEBYTECODE), the orch package first on its path:
    what it printed, and the modules of <watched> it left loaded, in
    <watched> order. A failed run raises, and so does a run that never
    reached its report, its stderr the failure's message."""
    epilogue = FRESH_EPILOGUE % (FRESH_MARKER, tuple(watched))
    script = FRESH_PROLOGUE % str(PACKAGE_ROOT) + code + epilogue
    run = subprocess.run([sys.executable, "-I", "-B", "-c", script, *argv], stdin=subprocess.DEVNULL,
                         capture_output=True, text=True, timeout=30, check=True)
    report = run.stderr.rpartition("\n")[2]
    assert report.startswith(FRESH_MARKER), run.stderr
    return run.stdout, report[len(FRESH_MARKER):].split()


# The start of a script that checks several steps in one fresh interpreter,
# printing one row per step. report_step runs <step> and prints <name> with
# what it returned, or with the type and message of what it raised, so a step
# that raises leaves the later ones to run. import_step is the step that
# imports <module> and returns which of <watched> are loaded then. It imports
# only sys, so what a row says is loaded is the steps' doing.
STEP_ROWS = """
import sys

def loaded_of(watched):
    return [module for module in watched if module in sys.modules]

def import_step(module, watched):
    __import__(module)
    return "loaded %r" % loaded_of(watched)

def report_step(name, step, *args):
    try:
        outcome = step(*args)
    except (Exception, SystemExit) as error:
        outcome = "raised %s: %r" % (type(error).__name__, str(error))
    print("%s: %s" % (name, outcome))
"""


@functools.lru_cache(maxsize=None)
def _template_root():
    """The process's one directory of templates, made on the first call and
    removed at exit: its path."""
    path = tempfile.mkdtemp(prefix="orch-tpl-")
    atexit.register(rm_rf, path)
    return path


def new_template():
    """A new empty directory in _template_root, for one build of one template
    a plain helper copies. Each builder calls it under functools.lru_cache,
    which keeps only a build that returned, so the call after a failed one
    starts afresh."""
    return Path(tempfile.mkdtemp(dir=_template_root()))


@functools.lru_cache(maxsize=None)
def _git_template(bare: bool = False, branch=None) -> str:
    """A fresh git init repository, built once per process for each distinct
    call and never changed after, for shutil.copytree to copy in place of a
    `git init` per test, git's background maintenance off in it so no
    repository built from it is still being written to while a test copies
    it: its root."""
    dest = str(new_template() / "repo")
    args = ["git", "init", "-q", "--template="]
    if bare:
        args.append("--bare")
    if branch:
        args += ["-b", branch]
    args.append(dest)
    subprocess.run(args, check=True, stdin=subprocess.DEVNULL)
    git_root = dest if bare else os.path.join(dest, ".git")
    info_dir = os.path.join(git_root, "info")
    os.makedirs(info_dir, exist_ok=True)
    os.makedirs(os.path.join(git_root, "hooks"), exist_ok=True)
    open(os.path.join(info_dir, "exclude"), "ab").close()
    if not bare:
        append_git_config(Path(dest), "\n[core]\n\ttrustctime = false\n\tcheckStat = minimal\n")
    maintenance_off(dest)
    return dest


def _resolve_git_dir(root: Path) -> Path | None:
    """The git directory of <root> (a checkout, linked worktree or bare repo),
    resolved without spawning git; None when it cannot be resolved cleanly."""
    dotgit = root / ".git"
    if dotgit.is_dir():
        return dotgit
    if dotgit.is_file():
        first = dotgit.read_text(encoding="utf-8", errors="surrogateescape").split("\n", 1)[0]
        if first.startswith("gitdir:"):
            target = first[7:].strip()
            p = Path(target)
            return p if p.is_absolute() else (root / p)
        return None
    if (root / "HEAD").is_file() and (root / "config").is_file():
        return root
    return None


def _required_git_dir(root: Path) -> Path:
    """The git directory of <root>, as _resolve_git_dir finds it: one it
    cannot resolve fails the test, naming <root>."""
    gitdir = _resolve_git_dir(root)
    assert gitdir is not None, "no git dir in %s" % root
    return gitdir


def _resolve_common_dir(gitdir: Path) -> Path:
    commondir = gitdir / "commondir"
    if commondir.is_file():
        rel = commondir.read_text(encoding="utf-8", errors="surrogateescape").strip()
        if rel:
            p = Path(rel)
            return p if p.is_absolute() else (gitdir / p)
    return gitdir


def append_git_config(repository: Path, block: str) -> None:
    """Appends a raw git-config snippet to <repository>'s common config."""
    cfg = _resolve_common_dir(_required_git_dir(repository)) / "config"
    with open(str(cfg), "a", encoding="utf-8", errors="surrogateescape") as fh:
        fh.write(block)


def _loose_ref(root: Path, ref: str) -> str | None:
    """Resolves a loose ref (HEAD or refs/...) in <root> without spawning git;
    None when packed, detached-symbolic or absent."""
    gitdir = _resolve_git_dir(root)
    if gitdir is None:
        return None
    commondir = _resolve_common_dir(gitdir)
    current = ref
    for _ in range(8):
        path = (gitdir / current) if current == "HEAD" or not current.startswith("refs/") else (commondir / current)
        if not path.is_file():
            return None
        val = path.read_text(encoding="utf-8", errors="surrogateescape").strip()
        if val.startswith("ref: "):
            current = val[5:].strip()
            continue
        return val or None
    return None


def add_origin(root, origin):
    """<origin> written as the origin remote, with git's default fetch
    refspec, in the config of the repository at <root>, which has none."""
    append_git_config(
        Path(root),
        '\n[remote "origin"]\n\turl = %s\n\tfetch = +refs/heads/*:refs/remotes/origin/*\n'
        % origin,
    )


def git_repo(path, origin=None):
    """A fresh repository at <path>, with <origin> as its origin remote when
    one is given: its Git adapter."""
    target = Path(path)
    tpl = _git_template(bare=False)
    shutil.copytree(tpl, str(target), symlinks=True, dirs_exist_ok=True)
    if origin is not None:
        add_origin(target, origin)
    return Git(cwd=str(target))


# How wrapped_git's log names a top-level lookup.
TOP_LEVEL_LOOKUP = "rev-parse --show-toplevel"


def wrapped_git(tmp_path, other_runs='exec "$REAL" "$@"', cwd=None):
    """An adapter in <cwd> whose environment puts a `git` wrapper first on
    PATH: it logs each run's subcommand and first argument after any
    leading `-C <dir>` to <tmp_path>/git.log, passes `status` through to the
    real git, and runs the sh line <other_runs> for any other, "$REAL" naming
    the real git, which it hands the run on to by default: the adapter and the
    log's path."""
    wrapper = tmp_path / "wrap" / "git"
    wrapper.parent.mkdir()
    log = tmp_path / "git.log"
    wrapper.write_text(
        "#!/bin/sh\n"
        "REAL='%s'\n"
        'run="$1 $2"; if [ "$1" = -C ]; then run="$3 $4"; fi\n'
        'printf "%%s\\n" "$run" >>"%s"\n'
        'if [ "${run%% *}" = status ]; then exec "$REAL" "$@"; fi\n'
        "%s\n" % (shutil.which("git"), log, other_runs))
    wrapper.chmod(0o755)
    env = dict(os.environ, PATH=str(wrapper.parent) + os.pathsep + os.environ["PATH"])
    return Git(cwd=None if cwd is None else str(cwd), env=env), log


# What a git with no --path-format option, one older than 2.31, prints for
# `rev-parse --path-format=absolute --git-common-dir` at a clone's top: the
# flag it does not know, echoed, then the relative common directory.
FLAG_ECHOED = ("--path-format=absolute", ".git")


def flag_answering_git(tmp_path, flag, printed, cwd=None):
    """wrapped_git's adapter in <cwd>, whose every run with <flag> among its
    arguments prints the lines <printed> and exits 0; every other run is the
    real git's."""
    return wrapped_git(
        tmp_path,
        'case "$*" in *%s*) printf %%s \'%s\'; exit 0;; esac\n'
        'exec "$REAL" "$@"' % (flag, lines(*printed)), cwd)[0]


def common_dir_git(tmp_path, *printed, cwd=None):
    """wrapped_git's adapter in <cwd>, whose common-directory read prints the
    lines <printed> and exits 0; every other run is the real git's."""
    return flag_answering_git(tmp_path, "--git-common-dir", printed, cwd)


def fixture_ssh(tmp_path, monkeypatch, script):
    """A stand-in `ssh`, the shell <script>, planted in tmp_path/bin and put
    first on the process's PATH."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    ssh = bin_dir / "ssh"
    ssh.write_text("#!/bin/sh\n" + script)
    ssh.chmod(0o755)
    monkeypatch.setenv("PATH", "%s:%s" % (bin_dir, os.environ["PATH"]))


def plant_raising_modules(directory):
    """An orch.py and a json.py in <directory>, each raising on import: a run
    from <directory> that imports either from there dies of it."""
    for name in ("orch.py", "json.py"):
        (Path(directory) / name).write_text('raise RuntimeError("shadowed by %s")\n' % name)


@pytest.fixture
def hook_env(tmp_path):
    """An environment to hand a hook's main, in place of the one hook.py
    builds: TMPDIR, where the planning markers live, a directory of its own,
    and PATH."""
    markers = tmp_path / "tmp"
    markers.mkdir()
    return {"TMPDIR": str(markers), "PATH": os.environ["PATH"]}


@pytest.fixture
def agy_env(hook_env):
    """hook_env as hook.py hands it a hook it runs with `--host antigravity`."""
    return dict(hook_env, ORCH_HOOK_HOST="antigravity")


@pytest.fixture
def no_entry_pattern(monkeypatch):
    """core's entry-pattern builder made to raise whenever it is called, so
    a hook call that builds a pattern fails the test."""
    from orch.hooks import core

    def pattern_refused(names, exact=None):
        raise AssertionError("entry pattern built for %r" % (names,))

    monkeypatch.setattr(core, "entry_pattern", pattern_refused)


@contextlib.contextmanager
def chmodded(directory, mode, root_does):
    """<directory>, a str or a Path, at <mode> for the with block, then
    0o700 again, whatever the block raised. Skips the test under root, which
    <root_does>."""
    if os.geteuid() == 0:
        pytest.skip("root " + root_does)
    path = Path(directory)
    path.chmod(mode)
    try:
        yield
    finally:
        path.chmod(0o700)


def read_only(directory):
    """<directory>, any directory the test needs unwritable, read-only
    (0o500) for the with block, so no file in it can be written or
    deleted."""
    return chmodded(directory, 0o500, "writes and deletes in any directory")


def hook_marker(directory, kind, session):
    """The <kind> planning marker of <session> in <directory>, the hook's
    TMPDIR, a Path: written out here, independent of core.marker_path."""
    return Path(directory) / ("orchestrator-%s-%s" % (kind, session))


def both_markers(directory, session):
    """<session>'s grilling and planning markers written empty into
    <directory>, the hook's TMPDIR: their Paths, in that order."""
    markers = [hook_marker(directory, kind, session) for kind in ("grilling", "planning")]
    for marker in markers:
        marker.write_text("")
    return markers


@pytest.fixture
def hook_repo(tmp_path):
    """A fresh git repository at tmp_path/repo, physical, as a hook resolves
    a repo root: its Path."""
    repo = tmp_path / "repo"
    git_repo(repo)
    return repo.resolve()


def skill_event(skill, session, cwd=None):
    """A Claude Code PostToolUse payload of a Skill call loading <skill>: no
    session_id when <session> is None, no cwd when <cwd> is None."""
    fields = {"hook_event_name": "PostToolUse", "tool_name": "Skill",
              "tool_input": {"skill": skill}}
    if session is not None:
        fields["session_id"] = session
    if cwd is not None:
        fields["cwd"] = str(cwd)
    return json.dumps(fields)


def edit_event(path, cwd, session="s1", tool="Edit", key="file_path"):
    """A PreToolUse payload of <tool> naming <path> under tool_input's <key>,
    its cwd <cwd> (none when None), its session_id <session> (none when
    None)."""
    fields = {"hook_event_name": "PreToolUse", "tool_name": tool,
              "tool_input": {key: str(path)}}
    if session is not None:
        fields["session_id"] = session
    if cwd is not None:
        fields["cwd"] = str(cwd)
    return json.dumps(fields)


def ask_payload(transcript, use_id="toolu_now", tool="AskUserQuestion"):
    """A PreToolUse payload of an AskUserQuestion call (or <tool>'s) with no
    questions, its tool_use_id <use_id>, reading <transcript>."""
    return json.dumps({"hook_event_name": "PreToolUse", "session_id": "pg", "cwd": "/tmp",
                       "transcript_path": str(transcript), "tool_use_id": use_id,
                       "tool_name": tool, "tool_input": {"questions": []}})


def stop_payload(transcript, active=False):
    """A Stop payload reading <transcript>, its stop_hook_active <active>."""
    return json.dumps({"hook_event_name": "Stop", "session_id": "sg", "cwd": "/tmp",
                       "transcript_path": str(transcript), "stop_hook_active": active})


def bash_event(command, mode="default", agent="orch-implementer"):
    """A Bash PreToolUse payload running <command> under permission mode
    <mode> (None leaves it out), from agent type <agent> (None leaves it
    out)."""
    fields = {"hook_event_name": "PreToolUse", "tool_name": "Bash",
              "tool_input": {"command": command, "timeout": 5000, "description": "d"}}
    if mode is not None:
        fields["permission_mode"] = mode
    if agent is not None:
        fields["agent_type"] = agent
    return json.dumps(fields)


def start_event(source, session, **more):
    """A SessionStart payload of <source>, its session_id <session> (none
    when None), with <more>'s fields added."""
    fields = {"hook_event_name": "SessionStart", "source": source}
    if session is not None:
        fields["session_id"] = session
    fields.update(more)
    return json.dumps(fields)


# agy's write and edit tools, the CLI's and the IDE's, spelled out here,
# independent of the host table's Antigravity row, so a tool dropped from the
# row is caught.
AGY_WRITE_TOOLS = ("write_file", "edit_file", "replace_file_content",
                   "multi_replace_file_content", "write_to_file")


def agy_event(event, conversation, root_id=None, **more):
    """An Antigravity hook payload of hook event <event> from conversation
    <conversation>, its rootConversationId <root_id> - <conversation> itself
    when None, a root session's - with <more>'s camelCase fields added."""
    fields = {"hookEventName": event, "conversationId": conversation,
              "rootConversationId": conversation if root_id is None else root_id}
    fields.update(more)
    return json.dumps(fields)


def agy_prompt(prompt, conversation, cwd=None, invocation=0, root_id=None):
    """An agy PreInvocation payload of model call <invocation> of a turn
    whose prompt is <prompt>, its cwd <cwd> (none when None)."""
    fields = {"invocationNum": invocation, "lastUserInput": prompt}
    if cwd is not None:
        fields["cwd"] = str(cwd)
    return agy_event("PreInvocation", conversation, root_id, **fields)


def agy_tool_call(event, conversation, tool, args, root_id=None, cwd=None, **more):
    """An agy <event> payload of a <tool> call with arguments <args>, its
    cwd <cwd> (none when None), with <more>'s camelCase fields added."""
    fields = {"toolCall": {"name": tool, "args": args}}
    if cwd is not None:
        fields["cwd"] = str(cwd)
    fields.update(more)
    return agy_event(event, conversation, root_id, **fields)


def agy_read(path, conversation, cwd=None, root_id=None, tool="read_file"):
    """An agy PostToolUse payload of a <tool> call on <path>, its cwd <cwd>
    (none when None)."""
    return agy_tool_call("PostToolUse", conversation, tool, {"Path": str(path)}, root_id, cwd)


def claude_prompt_event(prompt, session, cwd):
    """A Claude Code UserPromptSubmit payload: no project_path."""
    return json.dumps({"hook_event_name": "UserPromptSubmit", "session_id": session,
                       "cwd": str(cwd), "prompt": prompt})


def prompt_event(prompt, session, project):
    """A Junie UserPromptSubmit hook payload: the repo in project_path, its
    cwd ~/.junie, not the project."""
    return json.dumps({"hook_event_name": "UserPromptSubmit", "session_id": session,
                       "cwd": "/home/u/.junie", "project_path": str(project),
                       "prompt": prompt})


def maintenance_off(repository):
    """git's background maintenance - git gc --auto and git maintenance run
    --auto - turned off in the repository at <repository>'s own config, so
    none is still writing in it after a push, commit or fetch returns, while
    a test copies it file by file. A failed set raises."""
    append_git_config(Path(repository), "\n[maintenance]\n\tauto = false\n[gc]\n\tauto = 0\n")


def origin_clone(origin, root, branch=None):
    """A fresh bare repository at <origin>, its initial branch <branch> when
    one is given, else git's default, and a fresh repository at <root> with
    it as origin, git's background maintenance off in both: the Git adapter
    on <root>."""
    origin_path = Path(origin)
    tpl = _git_template(bare=True, branch=branch)
    shutil.copytree(tpl, str(origin_path), symlinks=True, dirs_exist_ok=True)
    return git_repo(root, str(origin_path))


def _push_and_fetch(clone, branch):
    """<clone>'s HEAD pushed to its origin as <branch>, and origin fetched
    with no FETCH_HEAD written, which would name the template's origin in
    every copy."""
    run_git(clone, "push", "-q", "origin", "HEAD:refs/heads/" + branch)
    run_git(clone, "fetch", "-q", "--no-write-fetch-head", "origin")


@functools.lru_cache(maxsize=None)
def _origin_main_template(files):
    """origin_main_clone's template for <files>, a sorted tuple of (name,
    text) pairs, built once per process and never changed after: (the
    directory holding origin.git/ and repo/, repo/'s one commit)."""
    template = new_template()
    clone = template / "repo"
    origin_clone(template / "origin.git", clone, "main")
    run_git(clone, "checkout", "-qb", "main")
    first = committed(clone, dict(files), "one")
    _push_and_fetch(clone, "main")
    run_git(clone, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
    return template, first


def origin_main_clone(tmp_path, files):
    """A clone at <tmp_path>/repo of a bare origin at <tmp_path>/origin.git,
    on main with one commit writing <files>, pushed as origin's main and
    fetched, origin/HEAD naming it - a private copy (copied_origin) of a
    template built once per process for each distinct <files>: (the clone's
    root, that commit)."""
    template, first = _origin_main_template(tuple(sorted(files.items())))
    copied_origin(template, tmp_path, "repo")
    return tmp_path / "repo", first


@functools.lru_cache(maxsize=None)
def _uat_default_template():
    """uat_default_clone's template, built once per process and never changed
    after: the directory holding origin.git/ and repo/."""
    template = new_template()
    clone = template / "repo"
    origin_clone(template / "origin.git", clone)
    run_git(clone, "checkout", "-qb", "uat")
    committed(clone, {"uat.txt": "uat\n"}, "uat")
    _push_and_fetch(clone, "uat")
    run_git(clone, "remote", "set-head", "origin", "uat")
    return template


def uat_default_clone(tmp_path):
    """A clone at <tmp_path>/repo of a bare origin at <tmp_path>/origin.git,
    on uat with one commit, pushed as origin's uat and fetched, origin/HEAD
    naming uat - a default branch other than the main a repository with no
    origin falls back to - a private copy (copied_origin) of a template built
    once per process: the clone's root, resolved."""
    copied_origin(_uat_default_template(), tmp_path, "repo")
    return tmp_path.resolve() / "repo"


def copied_origin(template, tmp_path, *clones):
    """<template>'s bare origin.git and each of its <clones> copied to the
    same relative path under <tmp_path>, each copied clone's origin the
    copied origin: the copied origin's path."""
    origin = tmp_path / "origin.git"
    old_origin = str(template / "origin.git")
    shutil.copytree(old_origin, str(origin), symlinks=True)
    for clone in clones:
        copied = tmp_path / clone
        shutil.copytree(str(template / clone), str(copied), symlinks=True)
        cfg = copied / ".git" / "config"
        text = cfg.read_text(encoding="utf-8", errors="surrogateescape")
        if old_origin in text:
            cfg.write_text(text.replace(old_origin, str(origin)),
                           encoding="utf-8", errors="surrogateescape")
        else:
            run_git(copied, "config", "remote.origin.url", str(origin))
    return origin


def relink_worktrees(copied, template):
    """Every worktree recorded in the checkout at <copied>, which was copied
    from the one at <template> with its git directory and the worktrees
    inside it, made the copy's own: the two absolute paths git keeps for it,
    in its record's gitdir file and in its .git file, rewritten from
    <template>'s root to <copied>'s. It returns nothing and starts no git: it
    reads and writes those files itself. A path outside <template>, a
    relative one and a worktree whose .git file is gone each raise."""
    old_root, new_root = Path(template).resolve(), Path(copied).resolve()

    def moved(path):
        return new_root / Path(path).relative_to(old_root)

    for worktree_record in (new_root / ".git" / "worktrees").glob("*"):
        gitdir_file = worktree_record / "gitdir"
        old_dotgit = gitdir_file.read_text(encoding="utf-8", errors="surrogateescape").rstrip("\n")
        dotgit = moved(old_dotgit)
        old_gitdir = _required_git_dir(dotgit.parent)
        gitdir_file.write_text("%s\n" % dotgit, encoding="utf-8", errors="surrogateescape")
        dotgit.write_text("gitdir: %s\n" % moved(old_gitdir),
                          encoding="utf-8", errors="surrogateescape")


def git_argv(root, *args):
    """The argv of git <args> in the repository at <root>, as a test author
    t with signing off."""
    return ["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@t",
            "-c", "commit.gpgsign=false", *args]


def git_bytes(root, *args, env=None):
    """git <args> in the repository at <root>, as a test author t with
    signing off, in <env> when given, else this process's environment: its
    stdout, as the bytes git wrote. A failure raises."""
    return subprocess.run(
        git_argv(root, *args),
        check=True, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, env=env,
    ).stdout


def run_git(root, *args, env=None):
    """git <args> in the repository at <root>, as git_bytes runs it: its
    stdout, decoded and stripped. A failure raises."""
    return git_bytes(root, *args, env=env).decode().strip()


def run_git_failing(root, *args):
    """git <args> in the repository at <root>, as run_git runs it, where it
    must fail - a conflicting rebase or merge, stopping on its conflict: its
    output dropped. An exit of 0 fails the test."""
    ran = subprocess.run(git_argv(root, *args), stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    assert ran.returncode != 0, "git %s succeeded in %s" % (" ".join(args), root)


def post_checkout(clone, script):
    """A post-checkout hook of the clone that runs <script> in the new worktree
    and then fails, unless <script> exits first, as one that ends in `exit 0`
    does: the hook's Path, for a test that takes it away again."""
    hook = clone / ".git" / "hooks" / "post-checkout"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text("#!/bin/sh\necho 'hook says no' >&2\n%s\nexit 1\n" % script)
    hook.chmod(0o755)
    return hook


def declined_push(ref_line):
    """git's failure for a push origin's hook declined: its ` ! ` <ref_line>
    among git's lines."""
    return GitFailure(1, "To origin\n %s\nerror: failed to push some refs to 'origin'\n"
                      % ref_line)


# git's stderr for a push whose connection to the remote is cut off.
CUT_OFF = "fatal: the remote end hung up unexpectedly"


def unanswered_push(lands, stderr=CUT_OFF + "\n"):
    """An InterceptingGit's push hook for a push the remote never answers:
    git reports it as failed with <stderr>, having landed first where
    <lands>."""
    def unanswered(land):
        if lands:
            assert land() is None
        return GitFailure(128, stderr)
    return unanswered


class InterceptingGit(Git):
    """The real adapter with a case's hooks, held by every adapter bound from
    it too, around what it is asked for. <push_through>(land) is called for
    each push and gives its answer; land() makes the real push and returns
    its answer. <config_set_through>(key) is called for each config write: a
    GitFailure it returns is the write's answer, None lets the real write
    through."""

    def __init__(self, cwd, push_through=None, config_set_through=None):
        super().__init__(cwd=cwd)
        self.push_through = push_through
        self.config_set_through = config_set_through

    def at(self, path):
        return InterceptingGit(super().at(path).cwd, self.push_through, self.config_set_through)

    def push(self, remote, refspec):
        land = functools.partial(super().push, remote, refspec)
        return land() if self.push_through is None else self.push_through(land)

    def config_set(self, scope, key, value):
        if self.config_set_through is not None:
            failure = self.config_set_through(key)
            if failure is not None:
                return failure
        return super().config_set(scope, key, value)


def git_identity(root):
    """The test author t with signing off, set in the repository at <root>'s
    own config, for the commits git makes there outside run_git - a rebase
    the code under test runs."""
    append_git_config(
        Path(root), "\n[user]\n\tname = t\n\temail = t@t\n[commit]\n\tgpgsign = false\n"
    )


# What a command that adds the git exclude lines leaves in an exclude file it
# did not find, and appends to one holding neither line.
EXCLUDE_LINES = ".orchestrator/\n.scratch/\n"


def unwritable_exclude(root):
    """exclude_of(<root>), not there yet, made a directory, which no one, root
    included, can write: the stderr of a command refused over it."""
    exclude_of(root).mkdir(parents=True)
    return ("orch: cannot add .orchestrator/, .scratch/ to the git exclude file %s\n"
            % exclude_of(root))


def seed_common_dir(git, root):
    """<root>/.git, made when it is not there, as the common directory the
    FakeGit <git> answers for the checkout at <root>, whichever directory
    <git> itself is bound at."""
    common = root / ".git"
    common.mkdir(exist_ok=True)
    git.at(str(root)).seed("git_common_dir", answer=str(common))


def exclude_orchestrator(root):
    """.orchestrator/ kept out of git status in the repository at <root>, as
    init's exclude keeps it."""
    with open(str(exclude_of(root)), "a") as exclude:
        exclude.write(".orchestrator/\n")


def worktree_add(main, path, *how):
    """`git worktree add <how> <path>` in the repository at <main>, <path>'s
    parent made first: <path>."""
    path.parent.mkdir(parents=True, exist_ok=True)
    run_git(main, "worktree", "add", "-q", *how, str(path))
    return path


def ticket_t5(main, ticket):
    """The repository at <main> with git's identity set, .orchestrator/
    kept out of git status, as the plugin keeps it, and ticket worktree t5
    added under it on new branch <ticket>: the worktree's path."""
    git_identity(main)
    exclude_orchestrator(main)
    return worktree_add(main, wt_dir(main, 5), "-b", ticket)


def conflict_edits(wt, main, name):
    """<name> committed reading "ticket" with message "ticket edit" in the
    checkout at <wt>, then reading "parent" with message "parent edit" in
    the checkout at <main>, so their two branches conflict on it."""
    committed(wt, {name: "ticket\n"}, "ticket edit")
    committed(main, {name: "parent\n"}, "parent edit")


# Claude Code's plain session, as orch.sh reads the host from its
# environment.
CLAUDE = {"ORCHESTRATOR_HOST": "claude"}
# Claude Code's session found from Claude Code's own signal, not named by
# ORCHESTRATOR_HOST.
CLAUDE_DETECTED = {"CLAUDECODE": "1"}
# Claude Code's session under autopilot, for a case run once more as one.
AUTOPILOT = {"ORCHESTRATOR_HOST": "claude", "ORCH_AUTOPILOT": "1"}
# Autopilot alone, with no host named.
AUTOPILOT_ONLY = {"ORCH_AUTOPILOT": "1"}
# The branch ticket_repo checks out, every ticket branch's forked-from branch.
TICKET_PARENT = "orch/5-feature"
# Ticket #7's branch, forked from TICKET_PARENT.
TICKET7 = TICKET_PARENT + "--t7"
# A flow active in implement on TICKET_PARENT for spec issue #90, as reclaim reads it.
RECLAIM_ACTIVE = {"phase": "implement", "branch": TICKET_PARENT, "issue": 90}
# The same flow at done, no longer active.
RECLAIM_DONE = dict(RECLAIM_ACTIVE, phase="done")
# The warning a sub-issue listing of #%d gives for its foreign sub-issue
# other-owner/other-repo#12.
FOREIGN_LEFT_OUT = ("orch: #%d's sub-issue other-owner/other-repo#12 is an issue of another"
                    " repository - left out\n")
# The reason a read of #%d's blockers gives for its foreign blocker
# other-owner/other-repo#12.
FOREIGN_BLOCKER = ("#%d's blocker other-owner/other-repo#12 is an issue of another repository"
                   " - remove that dependency on GitHub")
# The warning a read of #%d gives for its foreign parent
# other-owner/other-repo#12.
FOREIGN_PARENT_NONE = ("orch: #%d's parent other-owner/other-repo#12 is an issue of another"
                       " repository - read as no parent\n")


@pytest.fixture(scope="session")
def ticket_template(tmp_path_factory):
    """The directory holding ticket_repo's template, built once per session
    (per xdist worker) and never changed after: origin.git/, a bare origin,
    and repo/, its clone with one commit on its default branch pushed, then
    TICKET_PARENT checked out with a feature.txt commit of its own, git's
    identity set. It never gets a worktree, so its clone's one absolute path
    is its origin's URL."""
    base = tmp_path_factory.mktemp("ticket-template")
    clone = base.resolve() / "repo"
    origin_clone(base / "origin.git", clone)
    git_identity(clone)
    committed(clone, {"README.md": "# repo\n"}, "init")
    run_git(clone, "push", "-q", "origin", "HEAD")
    run_git(clone, "checkout", "-qb", TICKET_PARENT)
    committed(clone, {"feature.txt": "work\n"}, "feature")
    return base


@pytest.fixture
def ticket_repo(ticket_template, tmp_path, monkeypatch):
    """A clone of a bare origin at <tmp_path>/origin.git with one commit on
    its default branch pushed, then TICKET_PARENT checked out with a
    feature.txt commit of its own, git's identity set - a private copy of
    ticket_template; the process's working directory: its root, resolved."""
    copied_origin(ticket_template, tmp_path, "repo")
    repo = tmp_path.resolve() / "repo"
    monkeypatch.chdir(repo)
    return repo


@pytest.fixture(scope="session")
def ticket7_template(ticket_template, tmp_path_factory):
    """The directory holding ticket7_repo's template, built once per session
    (per xdist worker) and never changed after: a copy of ticket_template's
    origin.git/ and repo/, on whose clone the real `ticket-worktree add 7`
    ran once, in-process, the path it prints kept from any test's captured
    output."""
    base = tmp_path_factory.mktemp("ticket7-template")
    copied_origin(ticket_template, base, "repo")
    context = run_context(Git(), {}, str(base.resolve() / "repo"))
    with contextlib.redirect_stdout(io.StringIO()):
        exit_code = ticket_worktree.run(["add", "7"], context)
    assert exit_code == 0
    return base


@pytest.fixture
def ticket7_repo(ticket7_template, tmp_path, monkeypatch):
    """ticket_repo's repository with ticket 7's ticket worktree already
    there, at wt_path(<root>, 7) on TICKET7, as the real `ticket-worktree
    add 7` left it - a private copy of ticket7_template, its worktree
    relinked by relink_worktrees with no git process; the process's working
    directory: its root, resolved."""
    copied_origin(ticket7_template, tmp_path, "repo")
    repo = tmp_path.resolve() / "repo"
    relink_worktrees(repo, ticket7_template / "repo")
    monkeypatch.chdir(repo)
    return repo


def conflicting(repo, n):
    """Ticket <n>'s worktree and TICKET_PARENT each with a commit changing
    feature.txt's one line, as conflict_edits makes them."""
    conflict_edits(wt_dir(repo, n), repo, "feature.txt")


def mid_rebase(repo, wt):
    """The ticket worktree at <wt>, ticket #7's, left stopped on a conflict,
    rebasing onto TICKET_PARENT, which gains a conflicting commit of its
    own."""
    conflicting(repo, 7)
    run_git_failing(wt, "rebase", "-q", TICKET_PARENT)
    assert rebasing(wt)


def orch_tw(*argv):
    """`orch.sh ticket-worktree <argv>` in-process, in a context made at the
    working directory's checkout: its exit code."""
    return ticket_worktree.run(list(argv), run_context(Git(), {}))


def wt_dir(root, n):
    """Where ticket <n>'s ticket worktree lives under the checkout at <root>,
    a Path: its Path."""
    return root / ".orchestrator" / "worktrees" / ("t%s" % n)


def wt_path(root, n):
    """wt_dir's path, as a str."""
    return str(wt_dir(root, n))


def report_path(repo, n):
    """Where ticket <n>'s saved report lives under the checkout at <repo>: its
    Path."""
    return repo / ".orchestrator" / "reports" / ("%s.md" % n)


def save_report(repo, n):
    """Ticket <n>'s report saved where `ticket report save` keeps it."""
    write(repo, report_path(repo, n).relative_to(repo), "Ticket: #%s" % n)


def has_report(repo, n):
    """Whether ticket <n> has a saved report under the checkout at <repo>."""
    return report_path(repo, n).exists()


def no_worktrees(root, fake_class=FakeGit):
    """A checkout at <root> on TICKET_PARENT, its worktree list holding no
    worktrees, held by a <fake_class> fake, FakeGit unless another is
    named."""
    git = fake_class(toplevel=str(root))
    git.seed("worktree_list", answer=[])
    git.at(str(root)).seed("current_branch", answer=TICKET_PARENT)
    return git


def added(capsys, n=7):
    """`ticket-worktree add <n>` run in the working directory's checkout and
    its output drained: the path it printed, a str."""
    assert orch_tw("add", str(n)) == 0
    return capsys.readouterr().out.rstrip("\n")


def git_of(root, *args):
    """git <args> in the checkout at <root>, its stdout stripped; a failure
    reads as ""."""
    try:
        return run_git(root, *args)
    except Exception:  # noqa: BLE001 - a git refusal is the answer here
        return ""


def loose_tip(root, branch):
    """The commit local branch <branch> of the repository at <root> is at,
    read from its loose ref file with no process started; None when the ref
    is packed or absent."""
    return _loose_ref(Path(root), "refs/heads/" + branch)


def has_branch(root, branch):
    """Whether local branch <branch> exists in the repository at <root>."""
    if loose_tip(root, branch) is not None:
        return True
    return git_of(root, "rev-parse", "--verify", "--quiet", "refs/heads/" + branch) != ""


def tip(root, branch):
    """The commit local branch <branch> of the repository at <root> is at,
    named in full so a same-named tag is never read."""
    sha = loose_tip(root, branch)
    if sha is not None:
        return sha
    return run_git(root, "rev-parse", "refs/heads/" + branch)


def commit_of(root, rev="HEAD"):
    """The commit <rev> names in the repository at <root>; "" when it names
    none."""
    if rev in ("HEAD", "MERGE_HEAD"):
        sha = _loose_ref(Path(root), rev)
        if sha is not None:
            return sha
        gitdir = _resolve_git_dir(Path(root))
        if rev == "MERGE_HEAD" and gitdir is not None and not (gitdir / "MERGE_HEAD").exists():
            return ""
    return git_of(root, "rev-parse", rev)


def base_sha_of(root, branch):
    """<branch>'s base SHA as its git config records it in the repository at
    <root>; "" when none is."""
    return git_of(root, "config", "--get", "branch.%s.orchestrator-base-sha" % branch)


def record_base(root, branch, base=None, sha=None):
    """<branch>'s base and base SHA, each when given, recorded in the git
    config of the repository at <root>, as branch off and branch create
    record them."""
    if base is not None:
        run_git(root, "config", "branch.%s.orchestrator-base" % branch, base)
    if sha is not None:
        run_git(root, "config", "branch.%s.orchestrator-base-sha" % branch, sha)


def lock_ref(repo, branch):
    """A lock file on local branch <branch>'s ref, as a git run holding it
    leaves one, so no git can delete the branch: its path. Sets <repo>'s
    git config so git fails on the held lock at once, not after its 100 ms
    retry."""
    run_git(repo, "config", "core.filesRefLockTimeout", "0")
    return write(repo, Path(".git", "refs", "heads", branch + ".lock"), raw="")


def git_dir_of(path):
    """The git folder of the checkout at <path>, git asked for it only when
    its own pointer does not name it: a Path."""
    gitdir = _resolve_git_dir(Path(path))
    if gitdir is None:
        gitdir = Path(run_git(path, "rev-parse", "--absolute-git-dir"))
    return gitdir


def rebasing(path):
    """Whether a rebase is in progress in the checkout at <path>."""
    return (git_dir_of(path) / "rebase-merge").is_dir()


def am_stopped(path):
    """Whether a `git am` is in progress in the checkout at <path>, by git's
    own marker."""
    return (git_dir_of(path) / "rebase-apply" / "applying").is_file()


def stopped_am(root, clash, *how, applied=None):
    """A `git am` <how> left stopped in the clean checkout at <root>, on its
    branch or a detached HEAD: of a series of two patches, the first applied
    and committed - <applied>, files as committed takes them, by default
    am.txt added - and the second, an edit of <clash> made on a text <root>
    does not hold, refused. It leaves the tree clean, but under -3 <clash>
    conflicted. The commit HEAD named before the am."""
    before = commit_of(root)
    start = run_git(root, "branch", "--show-current") or before
    run_git(root, "checkout", "-q", "--detach")
    committed(Path(root), {clash: "elsewhere\n"}, "elsewhere")
    committed(Path(root), {"am.txt": "applied\n"} if applied is None else applied, "am applies")
    committed(Path(root), {clash: "elsewhere too\n"}, "am clashes")
    series = git_dir_of(root) / "am-series"
    series.write_bytes(git_bytes(root, "format-patch", "--stdout", "-2"))
    run_git(root, "checkout", "-q", start)
    run_git_failing(root, "am", "-q", *how, str(series))
    assert am_stopped(root) and run_git(root, "rev-parse", "HEAD~1") == before
    return before


def stopped_am_in_rebase(root, clash):
    """A `git am` left stopped as stopped_am leaves one, <clash> its clashing
    file, in the checkout at <root>, already stopped mid-rebase on a conflict,
    which is cleared first. The commit HEAD named before the am."""
    run_git(root, "reset", "-q", "--hard")
    return stopped_am(root, clash)


def interactive_refusal(root, dirty, aborts="", left=""):
    """The flow-branch discard's refusal in an interactive main checkout at
    <root>, naming <dirty> and the abort commands <aborts>, each ended by
    "; ", and closed by <left>, the clause on what its commands leave."""
    return ("orch: uncommitted or in-progress work on the flow's branch in the main checkout -"
            " discard it yourself (%s): %sgit -C \"%s\" reset --hard && git -C \"%s\" clean -fd%s\n"
            % (dirty, aborts, root, root, left))


def mark_side(path, content=""):
    """Writes <content> (empty by default) as the side-checkout ownership
    marker in the git folder of the checkout at <path>: the marker's path."""
    marker = git_dir_of(path) / "orchestrator-side-checkout"
    marker.write_bytes(content.encode())
    return marker


def hold_flow(path, **state):
    """Writes <state> as the state.json of the checkout at <path>: its
    path."""
    state_file = state_json(path)
    return write(state_file.parent, state_file.name, raw=json.dumps(state) + "\n")


@pytest.fixture
def handed_state(monkeypatch):
    """The Review record module's own flow state read
    (orch.review_record.flow_state_get_many) made to fail the test when
    called, so a verb that classifies its review loop is proven to hand over
    the state it read."""
    def read(*_):
        pytest.fail("the Review record module read flow state itself")
    monkeypatch.setattr("orch.review_record.flow_state_get_many", read)


def done_flow(path, slug):
    """A done flow named <slug> in the checkout at <path>, with a spec
    handoff."""
    hold_flow(path, slug=slug, phase="done", issue=None)
    (path / ".orchestrator" / "handoff").mkdir(exist_ok=True)
    (path / ".orchestrator" / "handoff" / "spec.md").write_text("spec\n")


def side_checkout(main, name):
    """A side checkout <name> of the repository at <main>, on a new branch
    <name>, carrying the ownership marker: its path."""
    path = worktree_add(main, main / ".orchestrator" / "checkouts" / name, "-b", name)
    mark_side(path)
    return path


@functools.lru_cache(maxsize=None)
def _archive_template():
    """archive_main's template, built once per process and never changed
    after: its root."""
    repo = new_template() / "main"
    git_repo(repo)
    committed(repo, {"a.txt": "a\n"}, "first")
    exclude_orchestrator(repo)
    return repo


def archive_main(tmp_path):
    """A repository at tmp_path/main with one commit, whose .orchestrator/
    git ignores, as init's exclude makes it - a private copy of a template
    built once per process: its root, resolved."""
    repo = tmp_path.resolve() / "main"
    shutil.copytree(str(_archive_template()), str(repo), symlinks=True)
    return repo


# The pinned clock, 2026-01-02T03:04:05Z: the time a state write, a session
# log or an archive stamps under it.
PINNED_CLOCK = 1767323045.0
# PINNED_CLOCK in ISO 8601, the form a state write puts in updated.
PINNED_STAMP = "2026-01-02T03:04:05Z"
# The stamp of an archive directory made at archive_clock's time,
# PINNED_CLOCK.
ARCHIVE_STAMP = "20260102-030405"


def archive_clock():
    """The clock an archive reads, pinned so an archive directory's name is
    known: <ARCHIVE_STAMP>-<slug>."""
    return PINNED_CLOCK


def archived(main, slug):
    """The directory <slug>'s flow is archived to under the archive of the
    main checkout at <main>, at archive_clock's time."""
    return main / ".orchestrator" / "archive" / ("%s-%s" % (ARCHIVE_STAMP, slug))


def block_archive(main):
    """A file where <main>'s archive directory goes, so none can be made."""
    (main / ".orchestrator").mkdir(exist_ok=True)
    (main / ".orchestrator" / "archive").write_text("")


def archived_clash(main, slug, n):
    """The clash directory suffixed -<n> of <slug>'s flow under the archive
    of the main checkout at <main>: archived's directory with -<n> appended,
    the name an archive takes when that directory, and each lower suffix
    from -2, is already taken."""
    base = archived(main, slug)
    return base.with_name("%s-%d" % (base.name, n))


def refuse(monkeypatch, name, entry):
    """os.<name> made to fail with EACCES for <entry> alone, a str or a Path,
    matched against the call's first argument, every other call the real
    one. A refused rename's EACCES means no cross-device copy runs behind
    it, so that entry cannot move."""
    real = getattr(os, name)

    def refused(path, *args, **kwargs):
        if os.fspath(path) == os.fspath(entry):
            raise PermissionError(errno.EACCES, "Permission denied", path)
        return real(path, *args, **kwargs)

    monkeypatch.setattr(os, name, refused)


def before_first_call(monkeypatch, owner, name, act):
    """<act>, called once, just before the first call of <owner>'s <name> - a
    class's method or a module's function - goes on."""
    real, acts = getattr(owner, name), [act]

    def acting(*args):
        while acts:
            acts.pop()()
        return real(*args)

    monkeypatch.setattr(owner, name, acting)


def fail_every_lock(monkeypatch):
    """Every lock fails from here on, other than by being held."""
    def failing(file, operation):
        raise OSError(errno.ENOLCK, "No locks available")

    monkeypatch.setattr(fcntl, "flock", failing)


def linked_worktree(tmp_path, path, marker=None):
    """A linked worktree of the clone at <path>, a Path: its git pointer
    naming a git folder under tmp_path/git-dir/worktrees that holds a HEAD
    and, where <marker> is given, the side-checkout ownership marker holding
    it, its name the path's below tmp_path. Its path, as a str."""
    gitdir = tmp_path / "git-dir" / "worktrees" / "-".join(path.relative_to(tmp_path).parts)
    gitdir.mkdir(parents=True)
    (gitdir / "HEAD").write_text("ref: refs/heads/x\n")
    if marker is not None:
        (gitdir / "orchestrator-side-checkout").write_text(marker)
    path.mkdir(parents=True)
    (path / ".git").write_text("gitdir: %s\n" % gitdir)
    return str(path)


def opens_tally(monkeypatch):
    """A Counter of the files opened from here on, by path, as open and
    io.open are called."""
    opens = Counter()
    real_open = io.open

    def counted(file, *args, **kwargs):
        if isinstance(file, (str, os.PathLike)):
            opens[os.fspath(file)] += 1
        return real_open(file, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", counted)
    monkeypatch.setattr(io, "open", counted)
    return opens


class SideCheckouts:
    """The checkout at tmp_path and its side checkouts, each added by add:
    <git>, a FakeGit rooted at tmp_path, listing them all, every tree clean,
    and each branch's tip a commit of its own."""

    def __init__(self, tmp_path, git):
        self.tmp_path = tmp_path
        self.git = git
        self.worktrees = [Worktree(str(tmp_path), "main")]
        self.git.seed("worktree_list", answer=self.worktrees)

    def add(self, name, branch, sha=None, marker="7\n"):
        """Side checkout <name> on <branch>, its tip <sha> (a SHA made from
        the name when None), listing every worktree as the clone does, as
        git lists them from any of its checkouts: its path."""
        path = linked_worktree(self.tmp_path, self.tmp_path / ".orchestrator" / "checkouts" / name,
                               marker)
        self.worktrees.append(Worktree(path, branch))
        self.git.at(path).seed("worktree_list", answer=self.worktrees)
        self.git.at(path).seed("status", answer="")
        self.git.at(path).seed("current_branch", answer=branch)
        self.tip(branch, sha or sha_of(name))
        return path

    def tip(self, branch, sha):
        """<branch>'s tip <sha>, a commit the clone holds."""
        self.git.seed("resolve_commit", "refs/heads/" + branch, answer=sha)
        self.git.commits[sha] = {}

    def merged(self, seed, n, branch, head, base="main"):
        """PR #n merged from <branch> into <base>, its head <head>, a commit
        the clone holds."""
        seed.pr(n, "merged", branch, base)
        seed.pr_head(n, head)
        self.git.commits[head] = {}


class ReadCountingGit(FakeGit):
    """FakeGit counting reads at the git adapter's boundary: record_reads,
    the config_regexp reads over the branch records' keys; base_reads, the
    config_value reads of the base setting; and branch_reads, the
    current_branch reads of a checkout bound with at. <records_unreadable>
    answers every record read as an unreadable config does, the base setting
    still read. A side checkout's finished verdict is one user, counting all
    three; any test counting reads of the branch records uses its
    record_reads."""

    def __init__(self, *args, records_unreadable=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.records_unreadable = records_unreadable
        self.record_reads = self.base_reads = self.branch_reads = 0

    def config_regexp(self, scope, pattern):
        if re.search(pattern, branch_record_key("any", "base")):
            self.record_reads += 1
            if self.records_unreadable:
                return None
        return super().config_regexp(scope, pattern)

    def config_value(self, key):
        if key == "orchestrator.base":
            self.base_reads += 1
        return super().config_value(key)

    def at(self, path):
        return _BranchReadCounted(super().at(path), self)

    def reads(self):
        """(record reads, base-setting reads, bound branch reads) so far."""
        return self.record_reads, self.base_reads, self.branch_reads


class _BranchReadCounted:
    """<bound>, what ReadCountingGit's at answered, each of its
    current_branch reads counted in <counting>'s branch_reads."""

    def __init__(self, bound, counting):
        self._bound = bound
        self._counting = counting

    def __getattr__(self, name):
        return getattr(self._bound, name)

    def current_branch(self):
        self._counting.branch_reads += 1
        return self._bound.current_branch()


def sha_of(name):
    """A full SHA made from <name>, the same for the same name."""
    return (name.encode().hex() * 40)[:40]


def write_staged(root, files):
    """Writes the files named, removes those mapped to None, and stages
    every change."""
    for name, text in files.items():
        if text is None:
            (root / name).unlink()
            continue
        write(root, name, raw=text)
    run_git(root, "add", "-A")


def committed(root, files, message):
    """Writes the files named, removes those mapped to None, commits; the
    new commit's SHA."""
    write_staged(root, files)
    run_git(root, "commit", "-qm", message)
    sha = _loose_ref(Path(root), "HEAD")
    return sha if sha is not None else run_git(root, "rev-parse", "HEAD")


def on_remote_tip(clone, branch, remote="origin"):
    """<clone> put on <branch>, at <remote>'s current tip of it."""
    run_git(clone, "fetch", "-q", remote)
    run_git(clone, "checkout", "-q", "-B", branch, "refs/remotes/%s/%s" % (remote, branch))


def advance_remote(pusher, name, text, branch="main", remote="origin"):
    """Commits <text> to <name> on <remote>'s <branch>, from the clone
    <pusher>: its new tip there."""
    on_remote_tip(pusher, branch, remote)
    sha = committed(pusher, {name: text}, "%s: %s" % (branch, name))
    run_git(pusher, "push", "-q", remote, "HEAD:refs/heads/" + branch)
    return sha


# The verification knobs every verification call runs under unless a test
# sets its own: a fast poll, and a grace as long as the product's default. The
# grace is a deadline on a real process group's death, which a loaded machine
# can delay, so a short one makes tests flaky (#7123). A long one costs
# nothing: the wait ends as soon as the groups are gone. A test that waits a
# grace out in full sets its own, or runs on the fake clock.
VERIFICATION_KNOBS = {"ORCH_VERIFICATION_GRACE": "5", "ORCH_VERIFICATION_INTERVAL": "0.005"}


def verification_store(root):
    """The verification store of the main checkout <root>, a Path."""
    return root / ".orchestrator" / "verification"


def verification_records(root):
    """The names of the records in the verification store of the main
    checkout <root>, its temporary directories (and the main checkout's own
    identity token) left out."""
    directory = verification_store(root)
    if not directory.is_dir():
        return []
    return sorted(path.name for path in directory.iterdir()
                  if path.is_dir() and not path.name.startswith("."))


def until(check, bound=5.0):
    """Waits up to <bound> seconds for <check>() to hold: whether it did."""
    deadline = time.monotonic() + bound
    while not check():
        if time.monotonic() > deadline:
            return False
        time.sleep(0.005)
    return True


def gone(group):
    """Whether the process group <group> is gone, the verification module's
    in-process runners reaped first, so an ended one is never counted as a
    zombie."""
    # Not verification.group_there: it is under test (groups_left's KILL escalation).
    verification.reap_runners()
    try:
        os.killpg(group, 0)
    except ProcessLookupError:
        return True
    return False


def path_without(tmp_path, command):
    """The test's PATH with no <command> on it: each directory holding one is
    replaced by a directory of its own linking every other command there."""
    kept = []
    for k, directory in enumerate(os.environ["PATH"].split(os.pathsep)):
        if not os.path.exists(os.path.join(directory, command)):
            kept.append(directory)
            continue
        links = tmp_path / ("no-%s-%d" % (command, k))
        links.mkdir()
        for name in os.listdir(directory):
            if name != command:
                (links / name).symlink_to(os.path.join(directory, name))
        kept.append(str(links))
    return os.pathsep.join(kept)


def main_checkout_lookups(monkeypatch, git):
    """Counts <git>'s main-checkout lookups: the list gains one entry per
    lookup, each still answered by <git>."""
    lookups = []
    main_checkout = git.main_checkout

    def counted():
        lookups.append(1)
        return main_checkout()

    monkeypatch.setattr(git, "main_checkout", counted)
    return lookups


def sub_issue_line(parent, n, state, blockers="", reason="", repo="acme/widgets"):
    """The line gh prints for sub-issue #n of <repo> under #parent of
    acme/widgets, in SUB_ISSUES_JQ's fields: its state, its open-blocker
    count and its close reason."""
    repos = "https://api.github.com/repos/"
    return "\t".join((str(n), state, blockers, reason, repos + repo,
                      "%sacme/widgets/issues/%d" % (repos, parent)))


def blocker_line(n, repo="acme/widgets"):
    """The line gh prints for blocker #n of <repo>, in BLOCKERS_JQ's
    fields."""
    return "%d\thttps://api.github.com/repos/%s" % (n, repo)


def issue_blocker_line(n, state, repo="acme/widgets"):
    """The line gh prints for blocker #n of <repo> on an issue of
    acme/widgets, in ISSUE_BLOCKERS_JQ's fields."""
    return '["acme/widgets",%d,"%s","%s",null,"",[]]' % (n, repo, state)


# The commits BLOCKER_LISTING's PRs merged as.
UAT_MERGE, MAIN_MERGE, FOREIGN_MERGE = "a" * 40, "b" * 40, "c" * 40
# What a read of the blockers of an issue blocked by issues of its own repo and
# then one of another answers, on the real adapter and the fake alike: an open
# one, one of each close reason, one closed for no reason given, and a foreign
# one closed by a PR of its own repository.
BLOCKER_LISTING = [
    IssueBlocker(4, None, "open", "Open", []),
    IssueBlocker(3, None, "completed", "Done", [
        ClosingPr(50, None, "uat", UAT_MERGE), ClosingPr(51, None, "main", MAIN_MERGE)]),
    IssueBlocker(8, None, "not-planned", "Dropped", []),
    IssueBlocker(9, None, "duplicate", "Twice", []),
    IssueBlocker(10, None, "completed", "No reason", []),
    IssueBlocker(12, "other-owner/other-repo#12", "completed", "Elsewhere", [
        ClosingPr(13, "other-owner/other-repo#13", "trunk", FOREIGN_MERGE)]),
]
# What the listing of the open flow issues answers for #5, at spec and blocked by
# issues of its own repo and one of another, and #7, a sync request blocked by
# none: the real adapter's, and the fake's on a store seeded alike.
FLOW_LISTING = [
    FlowRow(5, "OPEN", "Five", ["orch:spec"], [
        ListedBlocker(4, None, "open"), ListedBlocker(3, None, "completed"),
        ListedBlocker(8, None, "not-planned"), ListedBlocker(9, None, "duplicate"),
        ListedBlocker(10, None, "completed"),
        ListedBlocker(12, "other-owner/other-repo#12", "open")]),
    FlowRow(7, "OPEN", "Seven", ["orch:done", "orch:sync"], []),
]


def fake(seed):
    """The gh fake on <seed>'s store, its retries never sleeping."""
    return FakeGh(seed.store, {}, sleep=lambda _: None)


class CloseReasonsRecorded(FakeGh):
    """The gh fake on <seed>'s store, keeping each close it is asked for as
    (issue, reason) in closes - the store alone records completed for a
    close naming no reason too."""

    def __init__(self, seed):
        super().__init__(seed.store, {}, sleep=lambda _: None)
        self.closes = []

    def issue_close(self, n, reason="", comment="", duplicate_of=None):
        self.closes.append((n, reason))
        super().issue_close(n, reason=reason, comment=comment, duplicate_of=duplicate_of)


class LabelWritesGh(FakeGh):
    """The gh fake, keeping each label write it is asked for, in order, in
    <writes> - the list handed in, a fresh one when none is: (operation,
    name), operation create or upsert, kept before the write is made, so a
    failed one is kept too."""

    def __init__(self, *args, writes=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.writes = [] if writes is None else writes

    def label_create(self, name, colour, description):
        self.writes.append(("create", name))
        return super().label_create(name, colour, description)

    def label_upsert(self, name, colour, description):
        self.writes.append(("upsert", name))
        return super().label_upsert(name, colour, description)


def writes_gh(seed):
    """The label-write recording gh fake on <seed>'s store, its retries
    never sleeping."""
    return LabelWritesGh(seed.store, {}, sleep=lambda _: None)


def seed_foreign_12(seed):
    """Around issue #12, which the caller has seeded in its own state: spec
    issue #40's breakdown - open ticket #41 and the foreign sub-issue
    other-owner/other-repo#12 - beside the unrelated local #12, commented on,
    a sub-issue of open #30 and blocked by open #31."""
    for n in (30, 31, 40, 41):
        seed.issue(n, "open")
    seed.comment(12, "ann", "2026-01-01T00:00:00Z", "Unrelated.")
    seed.sub_issue(30, 12)
    seed.blocked_by(12, 31)
    seed.sub_issue(40, 41)
    seed.foreign_sub_issue(40, "other-owner/other-repo", 12)


def seed_full_label_page(seed):
    """Seeds a full page of the repo's labels on <seed>: LABEL_READ_LIMIT
    labels named filler-<i>, colour ffffff, with no description, so a label
    seeded after them falls past the label read's page."""
    for i in range(LABEL_READ_LIMIT):
        seed.label("filler-%d" % i, "ffffff", "")


class RealGit(Git):
    """The real adapter for a test to subclass: bound elsewhere, it stays the
    subclass it is."""

    def at(self, path):
        return type(self)(super().at(path).cwd)


class CountingGit:
    """<git>, an adapter, real or fake, counting every method call made on it
    or on an adapter bound from it: <calls> all of them, <by_method> each
    adapter method's, one tally <by_method> shared with every adapter bound
    from it."""

    def __init__(self, git, by_method=None):
        self._git = git
        self.by_method = Counter() if by_method is None else by_method

    @property
    def calls(self):
        return sum(self.by_method.values())

    def at(self, path):
        self.by_method["at"] += 1
        return CountingGit(self._git.at(path), self.by_method)

    def at_top(self, path):
        self.by_method["at_top"] += 1
        return CountingGit(self._git.at_top(path), self.by_method)

    def __getattr__(self, name):
        attr = getattr(self._git, name)
        if not callable(attr):
            return attr

        def counted(*args, **kwargs):
            self.by_method[name] += 1
            return attr(*args, **kwargs)

        return counted


class CountingGh(FakeGh):
    """The gh fake, keeping each repo it is asked the default branch of, in
    order, in default_asks."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.default_asks = []

    def repo_default_branch(self, repo):
        self.default_asks.append(repo)
        return super().repo_default_branch(repo)


class StateReadsGh(FakeGh):
    """The gh fake, adding each read of state and labels to <reads>: the list
    of numbers a many-issue read is handed, the number a single-issue one is."""

    def __init__(self, *args, reads, **kwargs):
        super().__init__(*args, **kwargs)
        self.reads = reads

    def issues_state_labels(self, numbers):
        self.reads.append(list(numbers))
        return super().issues_state_labels(numbers)

    def issue_state_labels(self, n):
        self.reads.append(n)
        return super().issue_state_labels(n)


class CloseRaising(FakeGh):
    """The gh fake on <seed>'s store, whose close of issue <n> alone raises
    <error>."""

    def __init__(self, seed, n, error):
        super().__init__(seed.store, {}, sleep=lambda _: None)
        self.raising = n
        self.error = error

    def issue_close(self, n, *args, **kwargs):
        if n == self.raising:
            raise self.error
        return super().issue_close(n, *args, **kwargs)


# A comment body left out of gh's answer, for comments_answer.
ABSENT = object()


def comments_answer(*bodies, association="OWNER"):
    """gh's raw `--json comments` answer, one comment by ann per entry of
    <bodies>, each of <association>: a body of ABSENT has no body key, any
    other is given as it is, text or not."""
    raw = []
    for index, body in enumerate(bodies, 1):
        comment = {"author": {"login": "ann"}, "authorAssociation": association,
                   "createdAt": "2026-02-01T00:00:00Z", "url": "u%d" % index}
        if body is not ABSENT:
            comment["body"] = body
        raw.append(comment)
    return json.dumps({"comments": raw})


def answered(capsys, code):
    """(exit code, stdout, stderr) of a call that returned <code>."""
    out, err = capsys.readouterr()
    return code, out, err


# The variables that change what a docs linter run does or prints: quiet, and
# those the fragment workflow gives it.
LINT_VARIABLES = ("ORCH_TEST_QUIET", "CHANGELOG_BASE", "NO_VERSION_BUMP", "PR_HEAD_REF",
                  "PR_HEAD_REPO", "PR_BASE_REPO")


@pytest.fixture
def lint_env(tmp_path, monkeypatch):
    """The environment of a docs linter run: none of LINT_VARIABLES set; and, as plain isolation
    for the run, TMPDIR its own empty directory, tmp_path/tmp, which it
    returns."""
    path = tmp_path / "tmp"
    path.mkdir()
    monkeypatch.setenv("TMPDIR", str(path))
    for name in LINT_VARIABLES:
        monkeypatch.delenv(name, raising=False)
    return path


def wait_dir(root):
    """The wait folder's path under the checkout root <root>."""
    return root / ".orchestrator" / "wait"


def waits(root):
    """The names the wait folder holds, sorted; none where it is absent."""
    return sorted(os.listdir(str(wait_dir(root)))) if wait_dir(root).is_dir() else []


def unmakeable_wait_folder(root):
    """<root>'s wait folder path taken by a file, so it cannot be made."""
    (root / ".orchestrator").mkdir()
    wait_dir(root).write_text("a file\n")


@pytest.fixture
def issue_bound(monkeypatch):
    """The Handoff store's default issue read (orch.handoff.recorded_issue)
    made one that fails: a noun passes under it only when it binds the issue
    it read itself. handoff fetch reads the issue through it too, so no test
    of its carries this fixture."""

    def unread(root, env):
        raise AssertionError("the Handoff store read the flow's issue its caller holds")

    monkeypatch.setattr(handoff, "recorded_issue", unread)


def died_of(capsys, run):
    """(exit code, stdout, stderr) of <run>, which must die."""
    with pytest.raises(SystemExit) as died:
        run()
    out, err = capsys.readouterr()
    return died.value.code, out, err


def refusal_of(call):
    """(reason, detail lines) of the ArchiveRefused <call> must raise."""
    with pytest.raises(ArchiveRefused) as refused:
        call()
    return refused.value.reason, refused.value.details


# The gh adapter's refusal of an answer that is no listing or record it reads.
LISTING_UNPARSED = "gh answered a listing that does not parse"


def assert_listing_unparsed(read):
    """<read> must raise Unparsed, its stderr LISTING_UNPARSED alone."""
    with pytest.raises(Unparsed) as failed:
        read()
    assert failed.value.stderr == LISTING_UNPARSED


# The modules whose bytes read unreadable blocks: orch.common's, the one its
# read_bytes and read_raw look up, and each module that imports
# read_bytes_opt by name for a read a test makes unreadable.
BYTES_READERS = ("orch.common", "orch.docs_lint.skills", "orch.docs_lint.width",
                 "orch.lens_bench")


def unreadable(monkeypatch, *paths):
    """The bytes read of each BYTES_READERS module made to answer no bytes
    for each of <paths>, as for a file that exists but cannot be read, which
    every read made through it, read_raw's among them, then answers as - a
    mode change would not do, as root reads any file: the set of those
    paths, which a test may change mid-run, to block a path or unblock
    one."""
    blocked = set(paths)
    for module in BYTES_READERS:
        monkeypatch.setattr(module + ".read_bytes_opt",
                            lambda path: None if path in blocked else read_bytes_opt(path))
    return blocked


def readable_once(monkeypatch, path):
    """The file at <path> made to answer its content on its first read and
    to be unreadable after it, as for one that changes between two reads."""
    blocked = unreadable(monkeypatch)
    read_unless_blocked = common.read_bytes_opt

    def read_then_block(asked):
        data = read_unless_blocked(asked)
        if asked == path:
            blocked.add(path)
        return data

    for module in BYTES_READERS:
        monkeypatch.setattr(module + ".read_bytes_opt", read_then_block)


def outcome(capsys, call):
    """(exit code, stdout, stderr) of <call>: what it returned (0 for None),
    or the exit it died with."""
    try:
        code = call()
    except SystemExit as died:
        code = died.code
    out, err = capsys.readouterr()
    return (0 if code is None else code), out, err


def orch_branch_from_elsewhere(capsys, seed, root, *argv):
    """`orch.sh branch <argv>` in a context made at the checkout at <root>
    from a git adapter running where the process runs: (exit code, stdout,
    stderr)."""
    return outcome(capsys, lambda: branch.run(
        list(argv), run_context(Git(), {}, str(root)), gh=fake(seed)))


def orch_issue(seed, *argv, gh=None, git=None, env=None, pin=None):
    """`orch.sh issue <argv>` in-process, in a context made at the checkout
    of <git> (a checkout at CHECKOUT when None): its exit code, a
    SystemExit's included. <gh> is the gh fake on <seed>'s store when None,
    <pin> its repo pin (a resolved one when None)."""
    env = {} if env is None else env
    if gh is None:
        gh = FakeGh(seed.store, env, pin=pin, sleep=lambda _: None)
    try:
        return issue.run(list(argv), run_context(git or FakeGit(toplevel=CHECKOUT), env), gh=gh)
    except SystemExit as died:
        return died.code


def orch_finding_triage(seed, git, *argv, env=None, gh_class=FakeGh, fate=lines_fate):
    """`orch.sh finding-triage <argv>` in-process, in a context made at the
    checkout of the git adapter <git>, under <env> (empty when None), with
    the Lines fate <fate>, and a <gh_class> - FakeGh, a subclass, or a
    functools.partial of one - on <seed>'s store pinned to <git>'s origin as
    its gh adapter: its exit code, a SystemExit's included."""
    env = {} if env is None else env
    pin = RepoPin(env, git)
    gh = gh_class(seed.store, env, pin=pin, sleep=lambda _: None)
    try:
        return finding_triage.run(list(argv), run_context(git, env), gh=gh, pin=pin, fate=fate)
    except SystemExit as died:
        return died.code


def orch_pr(seed, git, *argv, env=None, gh=None):
    """`orch.sh pr <argv>` in-process, in a context made at the checkout of
    the git adapter <git>, under <env> (Claude Code's plain session when
    None), with the gh adapter <gh> - the gh fake on <seed>'s store pinned to
    <git>'s origin when None: its exit code, a SystemExit's included."""
    env = CLAUDE if env is None else env
    if gh is None:
        gh = FakeGh(seed.store, env, pin=RepoPin(env, git), sleep=lambda _: None)
    try:
        return pr.run(list(argv), run_context(git, env), gh=gh)
    except SystemExit as died:
        return died.code


def orch_autopilot(seed, git, env, *argv, gh=None, **extra):
    """`orch.sh autopilot <argv>` in-process, in a context made at the
    checkout of the git adapter <git>, under <env>, with the gh adapter <gh>
    - the gh fake on <seed>'s store pinned to <git>'s origin, its retries
    never sleeping, when None - and autopilot.run's clock, starter and sleep
    in <extra> where a case hands them in: its exit code, a SystemExit's
    included."""
    if gh is None:
        gh = FakeGh(seed.store, env, pin=RepoPin(env, git), sleep=lambda _: None)
    try:
        return autopilot.run(list(argv), run_context(git, env), gh=gh, **extra)
    except SystemExit as died:
        return died.code


# The audit noun's usage text, naming its three forms, as a refused audit
# prints it.
AUDIT_USAGE = (
    "orch: usage: orch.sh audit begin <code|docs|tests>\n"
    "   or: orch.sh audit report <dir> <out.html>\n"
    "   or: orch.sh audit file --run <dir> <numbers>\n"
)
# The audit report's run directories.
AUDIT_FIXTURES = Path(__file__).resolve().parent / "audit_report"


@pytest.fixture
def full_run(tmp_path):
    """A copy of the committed full/ run directory, at tmp_path/run."""
    path = tmp_path / "run"
    shutil.copytree(str(AUDIT_FIXTURES / "full"), str(path))
    return path


# The clock an in-process audit reads, pinned so a run directory's name is
# known.
AUDIT_CLOCK = float(calendar.timegm((2030, 1, 2, 3, 4, 5)))


def orch_audit(git, *argv, gh=None):
    """`orch.sh audit <argv>` in-process, in the checkout of the git adapter
    <git>, with the gh adapter <gh>, at AUDIT_CLOCK: its exit code, a
    SystemExit's included."""
    try:
        return audit.run(list(argv), run_context(git, {}), gh=gh,
                         clock=lambda: AUDIT_CLOCK)
    except SystemExit as died:
        return died.code


def orch_review_pass(seed, git, *argv, gh=None, env=None):
    """`orch.sh review-pass <argv>` in-process, in a context made at the
    checkout of the git adapter <git>, under <env> (empty when None), with
    the gh adapter <gh> - the gh fake on <seed>'s store pinned to <git>'s
    origin when None: its exit code, a SystemExit's included."""
    env = {} if env is None else env
    pin = RepoPin(env, git)
    if gh is None:
        gh = FakeGh(seed.store, env, pin=pin, sleep=lambda _: None)
    try:
        return review_pass.run(list(argv), run_context(git, env), gh=gh, pin=pin)
    except SystemExit as died:
        return died.code


# The epoch second a FakeClock starts at unless a test gives another.
NOW = 1_800_000_000.0


class FakeClock:
    """A clock, called for the time, that its sleep advances: the clock and
    the sleep a wait is handed, every sleep recorded in <slept>. <on_sleep>,
    when given, is called after each sleep with the number of sleeps so
    far."""

    def __init__(self, now=NOW, on_sleep=None):
        self.now = now
        self.slept = []
        self.on_sleep = on_sleep

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.slept.append(seconds)
        self.now += seconds
        if self.on_sleep is not None:
            self.on_sleep(len(self.slept))


# A checkout's origin on GitHub, for a gh fake to pin its repo to.
GITHUB_ORIGIN = {"origin": "https://github.com/acme/widgets.git"}


def orch_review(seed, root, *argv, env=None, git=None, clock=None, gh=None, relative=False):
    """`orch.sh review <argv>` in-process, in a context made at the checkout
    at <root>, under <env> (Claude Code's plain session when None), from the
    git adapter <git> - a FakeGit at <root> with its origin on GitHub when
    None - and the gh adapter <gh> - the gh fake on <seed>'s store pinned
    through <git> when None - <clock> (a FakeClock when None) the time and
    sleep of both: its exit code, a SystemExit's included. With <relative>,
    the checkout is handed as the relative root <root>'s name, the default
    FakeGit made at <root>'s parent, so only the adapter resolves it: a
    test moves the process elsewhere to tell the root as given from the
    directory it resolves to. A FakeGit's common directory at <root>, handed
    or not, is <root>/.git, made when it is not there."""
    env = CLAUDE if env is None else env
    if git is None:
        git = FakeGit(GITHUB_ORIGIN, toplevel=str(root.parent if relative else root))
    if isinstance(git, FakeGit):
        seed_common_dir(git, root)
    clock = FakeClock() if clock is None else clock
    if gh is None:
        gh = FakeGh(seed.store, env, pin=RepoPin(env, git), sleep=clock.sleep, now=clock)
    context = run_context(git, env, root.name) if relative else run_context(git, env)
    try:
        return review.run(list(argv), context, gh=gh, clock=clock, sleep=clock.sleep)
    except SystemExit as died:
        return died.code


# The one limit line, `orch: `-prefixed, %s for the reset it names.
GITHUB_LIMIT_LINE = (
    "orch: GitHub API rate limit reached - it resets at %s. An autopilot session ends its"
    " turn now and does not retry; the watcher picks the work up after the reset.")
# The warning that a PR listing reached the issue-list limit: %s for the
# listing's name, %d for the limit.
PR_LIMIT_WARNING = ("orch: %s reached the issue-list limit of %d - the oldest past it are"
                    " missing from this list\n")


@pytest.fixture
def main(tmp_path):
    """The main checkout's root, tmp_path/main."""
    path = tmp_path / "main"
    path.mkdir()
    return path


def pause_of(main):
    """The GitHub limit pause file under the main checkout <main>."""
    return main / ".orchestrator" / "autopilot" / "github-limit"


def orch_spec_review(root, *argv, seed=None, env=None, clock=None, sleep=None):
    """`orch.sh spec-review <argv>` in-process, in a context made at the
    checkout at <root> (a FakeGit's toplevel, its common directory
    <root>/.git, made when it is not there), under <env> (empty when None),
    with the gh fake on <seed>'s store when one is given, and the clock and
    sleep a wait reads when given: its exit code, a SystemExit's included."""
    env = {} if env is None else env
    gh = None if seed is None else FakeGh(seed.store, env, sleep=lambda _: None)
    timing = {name: value for name, value in (("clock", clock), ("sleep", sleep))
              if value is not None}
    git = FakeGit(toplevel=str(root))
    seed_common_dir(git, root)
    try:
        context = run_context(git, env, str(root))
        return spec_review.run(list(argv), context, gh=gh, **timing)
    except SystemExit as died:
        return died.code


def orch_spec(root, seed, *argv, env=None, git=None):
    """`orch.sh spec <argv>` in-process, in a context made at the checkout at
    <root> (a FakeGit's toplevel unless <git> is given), under <env> (empty
    when None), with the gh fake on <seed>'s store: its exit code, a
    SystemExit's included."""
    env = {} if env is None else env
    gh = FakeGh(seed.store, env, sleep=lambda _: None)
    try:
        context = run_context(git or FakeGit(toplevel=str(root)), env, str(root))
        return spec.run(list(argv), context, gh=gh)
    except SystemExit as died:
        return died.code


def reset_round_files(directory):
    """The snapshot of the round directory <directory>, a Path, as a reset
    left it, without its round token - checked to be there and to be 40
    hexadecimal digits and a newline, as its value is random. Every entry of
    <directory> is checked to be in the snapshot, which misses an empty
    subdirectory left behind."""
    files = snapshot(directory)
    assert set(os.listdir(directory)) == {Path(name).parts[0] for name in files}
    assert re.fullmatch(rb"[0-9a-f]{40}\n", files.pop("round-token", b"no round token"))
    return files


# The tail of spec-review check's pass line under --unattended.
UNATTENDED_TAIL = " - unattended: not a turn-final reply; go straight on to apply"


def nudge(d):
    """The tail of spec-review check's pass line on round directory <d>,
    attended: the nudge to end the turn on the view."""
    return (" - end your turn on one plain-text reply, no tool call: the view above word for"
            " word, then the question with its answer words spelled out; it is saved in"
            " %s/view.md" % d)


def _round_files(d):
    """Every file under <d>, by its path under <d>, with its bytes - None
    for one a test made unreadable."""
    files = {}
    for here, _, names in os.walk(str(d)):
        for name in names:
            path = os.path.join(here, name)
            try:
                with open(path, "rb") as f:
                    files[os.path.relpath(path, str(d))] = f.read()
            except PermissionError:
                files[os.path.relpath(path, str(d))] = None
    return files


def _without_view(files):
    return {name: data for name, data in files.items() if name != "view.md"}


def assert_check_passes(root, capsys, d, view, line, *args):
    """`spec-review check <d> <args>` in the checkout at <root> exits 0 with
    exactly <view> on stdout and <line>, the pass line, on stderr, saving
    <view> to view.md and changing nothing else."""
    before = _without_view(_round_files(d))

    assert orch_spec_review(root, "check", *(str(a) for a in (d,) + args)) == 0

    assert capsys.readouterr() == (view, line + "\n")
    assert (d / "view.md").read_text() == view
    assert _without_view(_round_files(d)) == before


def assert_check_refused(root, capsys, d, err, *args):
    """`spec-review check <d> <args>` in the checkout at <root> exits 1 with
    exactly <err> on stderr, nothing on stdout and <d> as it was."""
    before = _round_files(d)

    assert orch_spec_review(root, "check", *(str(a) for a in (d,) + args)) == 1

    assert capsys.readouterr() == ("", err)
    assert _round_files(d) == before


def refused_lines(*messages):
    """A refusal's stderr: each of <messages> as an `orch: ` line."""
    return "".join("orch: %s\n" % message for message in messages)


def lines_rewritten(text, changes):
    """<text>'s lines rewritten as one sed run rewrites them: <changes> maps
    a line number of <text> to the lines that take its place - [] deletes
    it, and ... in the list stands for the line itself."""
    out = []
    for number, line in enumerate(text.split("\n"), 1):
        out += [line if part is ... else part for part in changes.get(number, [line])]
    return "\n".join(out)


def rewrite_lines(path, changes):
    """The file at <path>, a Path, with its lines rewritten by <changes>, as
    lines_rewritten takes them."""
    path.write_text(lines_rewritten(path.read_text(), changes))


def edit(path, old, new):
    """The file at <path>, a Path, with its one <old> replaced by <new>."""
    text = path.read_text(encoding="utf-8")
    assert text.count(old) == 1
    path.write_text(text.replace(old, new), encoding="utf-8")


# /bin/sh fixture gh, POSIX but for one -ef file test: logs GH_REPO, GH_HOST and
# argv as NUL-delimited records to calls.log, numbers the call from the seq
# counter, then sources replies.sh which matches exact argv via shell builtins
# and emits the registered stdout/stderr/exit with zero Python startup overhead.
# A matched reply, unless registered unread, and an unmatched call first copy
# the call's standard input to stdin/<k>, k the call's place in calls.log from
# 0. The copy starts cat only when there may be input: the null device gets an
# empty file and no process. A shell that answers -ef false, or does not know
# it, falls back to cat.
FIXTURE_GH_SH = r'''#!/bin/sh
ROOT=${0%/bin/gh}
_n=0
[ -f "$ROOT/seq" ] && read -r _n <"$ROOT/seq"
echo $((_n + 1)) >"$ROOT/seq"
_in="$ROOT/stdin/$_n"
{
  printf '%s\0%s\0%s\0' "${GH_REPO+S}${GH_REPO-}" "${GH_HOST+S}${GH_HOST-}" "$#"
  for _a in "$@"; do printf '%s\0' "$_a"; done
} >>"$ROOT/calls.log"
_copy_input() {
  if [ /dev/stdin -ef /dev/null ] 2>/dev/null; then : >"$_in"; else cat >"$_in"; fi
}
. "$ROOT/replies.sh"
_copy_input
printf 'fixture gh: no reply for: %s\n' "$*" >&2
exit 127
'''

# The reply step that copies a call's standard input to its stdin/<k> file.
FIXTURE_GH_READ = "_copy_input; "


def _sh_emit(folder: Path, tag: str, text: str, fd_suffix: str) -> str:
    """Shell snippet printing <text> byte-for-byte (with <fd_suffix> like '' or
    '>&2'): uses inline `printf '%s'` for short NUL-free strings (zero forks)
    and falls back to a pre-written file + `cat` otherwise."""
    if not text:
        return ""
    if "\x00" not in text and len(text) <= 8192:
        return "printf '%%s' %s%s; " % (shlex.quote(text), fd_suffix)
    ans_dir = folder / "ans"
    ans_dir.mkdir(exist_ok=True)
    dest = ans_dir / tag
    dest.write_bytes(text.encode("utf-8"))
    return "cat %s%s; " % (shlex.quote(str(dest)), fd_suffix)


class FixtureGh:
    """A fixture `gh` in <folder>/bin, for the real gh adapter's contract tests
    (ADR-0033): it answers by exact argv the replies registered with reply().
    path() is a PATH with it first; calls() is every call made, in order, as
    (GH_REPO, GH_HOST, argv), None for an unset variable; inputs() is every
    call's argv beside the bytes it read from its standard input."""

    def __init__(self, folder):
        self.folder = folder
        (folder / "bin").mkdir()
        (folder / "stdin").mkdir()
        self._replies = []
        self._save()
        (folder / "calls.log").write_bytes(b"")
        gh = folder / "bin" / "gh"
        gh.write_text(FIXTURE_GH_SH)
        gh.chmod(gh.stat().st_mode | stat.S_IXUSR)

    def _save(self):
        script_lines = []
        for idx, reply in enumerate(self._replies):
            argv = reply["argv"]
            cond = ['[ "$#" -eq %d ]' % len(argv)]
            for pos, arg in enumerate(argv, 1):
                cond.append('[ "${%d}" = %s ]' % (pos, shlex.quote(arg)))
            head = ("if " if idx == 0 else "elif ") + " && ".join(cond) + "; then\n"
            answers = reply["answers"]
            read = "" if reply["unread"] else FIXTURE_GH_READ
            if len(answers) == 1:
                ans = answers[0]
                body = (
                    "  "
                    + read
                    + _sh_emit(self.folder, "r%d_0.out" % idx, ans["stdout"], "")
                    + _sh_emit(self.folder, "r%d_0.err" % idx, ans["stderr"], " >&2")
                    + "exit %d\n" % ans["exit"]
                )
            else:
                key = hashlib.sha256("\0".join(argv).encode("utf-8")).hexdigest()[:16]
                cnt = shlex.quote(str(self.folder / ("cnt_" + key)))
                cases = []
                last_k = len(answers) - 1
                for k, ans in enumerate(answers):
                    pat = "*" if k == last_k else str(k)
                    cases.append(
                        "    %s) %s%sexit %d ;;\n"
                        % (
                            pat,
                            _sh_emit(self.folder, "r%d_%d.out" % (idx, k), ans["stdout"], ""),
                            _sh_emit(self.folder, "r%d_%d.err" % (idx, k), ans["stderr"], " >&2"),
                            ans["exit"],
                        )
                    )
                body = (
                    "  " + read + "_c=0\n"
                    "  [ -f %s ] && read -r _c <%s\n"
                    "  echo $((_c + 1)) >%s\n"
                    '  case "$_c" in\n'
                    "%s"
                    "  esac\n" % (cnt, cnt, cnt, "".join(cases))
                )
            script_lines.append(head + body)
        if script_lines:
            script_lines.append("fi\n")
        (self.folder / "replies.sh").write_text("".join(script_lines), encoding="utf-8")

    def reply(self, argv, stdout="", stderr="", exit=0, then=(), unread=False):
        """Registers the answer to <argv>, then each answer in <then>, a
        (stdout, stderr, exit) triple, for its later calls. Each call first
        reads its whole standard input; under <unread> it reads none and
        answers at once. Registering an argv again replaces its reply."""
        answers = [{"stdout": stdout, "stderr": stderr, "exit": exit}]
        answers += [{"stdout": o, "stderr": e, "exit": x} for o, e, x in then]
        self._replies = [r for r in self._replies if r["argv"] != list(argv)]
        self._replies.append({"argv": list(argv), "answers": answers, "unread": unread})
        self._save()

    def calls(self):
        raw = (self.folder / "calls.log").read_bytes()
        if not raw:
            return []
        fields = raw.split(b"\0")
        out = []
        i = 0
        limit = len(fields) - 1
        while i + 2 < limit:
            repo_b, host_b, argc_b = fields[i], fields[i + 1], fields[i + 2]
            argc = int(argc_b)
            argv = [b.decode("utf-8", "surrogateescape") for b in fields[i + 3:i + 3 + argc]]
            repo = None if not repo_b else repo_b[1:].decode("utf-8", "surrogateescape")
            host = None if not host_b else host_b[1:].decode("utf-8", "surrogateescape")
            out.append((repo, host, argv))
            i += 3 + argc
        return out

    def argvs(self):
        return [argv for _, _, argv in self.calls()]

    def inputs(self):
        """Every call made, in order, as (argv, the bytes it read from its
        standard input), None for a call whose reply read none."""
        return [(argv, self._input(k)) for k, argv in enumerate(self.argvs())]

    def _input(self, k):
        """The bytes call <k> read from its standard input, None when it
        read none."""
        path = self.folder / "stdin" / str(k)
        if not path.exists():
            return None
        return path.read_bytes()

    def path(self):
        return "%s%s%s" % (self.folder / "bin", os.pathsep, os.environ["PATH"])


@pytest.fixture
def fixture_gh(tmp_path):
    fixture_dir = tmp_path / "fixture-gh"
    fixture_dir.mkdir()
    return FixtureGh(fixture_dir)

# git's own repository overrides: a test started from a git hook inherits them.
REPOSITORY_OVERRIDES = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_COMMON_DIR",
    "GIT_OBJECT_DIRECTORY",
)

# The variables that would change what a test resolves or runs against: the
# caller's repo and host, the gh fake's knobs, its limit wait, and
# PYTHONSAFEPATH, which changes where a child python finds its modules.
CLEARED = (
    "GH_REPO",
    "GH_HOST",
    "ORCH_GH_FAKE_STORE",
    "ORCH_GH_LIMIT_WAIT",
    "ORCH_ISSUE_LIST_LIMIT",
    "ORCH_AUTOPILOT",
    "ORCHESTRATOR_HOST",
    "CLAUDECODE",
    "CLAUDE_PLUGIN_ROOT",
    "JUNIE_EXTENSION_ROOT",
    "JUNIE_SHIM_PATH",
    "ANTIGRAVITY_AGENT",
    "ANTIGRAVITY_CONVERSATION_ID",
    "PYTHONSAFEPATH",
)


@pytest.fixture(scope="session", autouse=True)
def repository_overrides_unset():
    """git's repository overrides deleted for the whole session. pytest sets
    a session-scoped autouse fixture up before every other fixture, in each
    xdist worker too, so no fixture of any scope builds its repository in the
    caller's."""
    with pytest.MonkeyPatch.context() as patch:
        for name in REPOSITORY_OVERRIDES:
            patch.delenv(name, raising=False)
        yield


@pytest.fixture(scope="session")
def real_gh_guard(tmp_path_factory):
    """The guard's directory: bin/gh, and calls.log, one line per call."""
    guard_dir = tmp_path_factory.mktemp("real-gh-guard")
    (guard_dir / "bin").mkdir()
    log = guard_dir / "calls.log"
    gh = guard_dir / "bin" / "gh"
    gh.write_text(
        "#!/bin/sh\n"
        'printf "gh %%s\\n" "$*" >>"%s"\n'
        'echo "pytest: a test called the real gh: gh $*" >&2\n'
        "exit 1\n" % log
    )
    gh.chmod(gh.stat().st_mode | stat.S_IXUSR)
    return guard_dir


@pytest.fixture(scope="session", autouse=True)
def _base_clean_env(real_gh_guard):
    """Session-level baseline environment so per-test clean_env only touches
    keys that a test actually modified."""
    with pytest.MonkeyPatch.context() as patch:
        for name in CLEARED:
            patch.delenv(name, raising=False)
        patch.setenv("GIT_TERMINAL_PROMPT", "0")
        base_path = "%s%s%s" % (real_gh_guard / "bin", os.pathsep, os.environ["PATH"])
        patch.setenv("PATH", base_path)
        yield base_path, str(real_gh_guard / "calls.log")


@pytest.fixture(autouse=True)
def clean_env(_base_clean_env):
    base_path, log_path = _base_clean_env
    env = os.environ
    saved = None
    for name in CLEARED:
        if name in env:
            if saved is None:
                saved = {}
            saved[name] = env.pop(name)
    if env.get("GIT_TERMINAL_PROMPT") != "0":
        if saved is None:
            saved = {}
        saved["GIT_TERMINAL_PROMPT"] = env.get("GIT_TERMINAL_PROMPT")
        env["GIT_TERMINAL_PROMPT"] = "0"
    if env.get("PATH") != base_path:
        if saved is None:
            saved = {}
        saved["PATH"] = env.get("PATH")
        env["PATH"] = base_path
    if os.path.exists(log_path):
        os.unlink(log_path)
    try:
        yield
    finally:
        if saved is not None:
            for name, old in saved.items():
                if old is None:
                    env.pop(name, None)
                else:
                    env[name] = old
    if os.path.exists(log_path):
        with open(log_path, "r", encoding="utf-8", errors="replace") as f:
            calls = f.read()
        os.unlink(log_path)
        assert calls == "", "the test reached the real gh:\n" + calls
