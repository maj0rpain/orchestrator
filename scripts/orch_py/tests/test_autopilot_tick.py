"""`orch.sh autopilot tick`, its first half (its second half, ranking and
Pickup, is test_autopilot_pickup.py's) - the git exclude lines it and
`tick --queue` add before they write, the GitHub limit pause check,
the early-pause quota read, the one read of the claims and the stale claims
released from it, the one read of the done issues, the merged-PR close, the
usage and early pauses, the hourly housekeeping and sync detection, and the
label check at every site but the claim's: none on an idle or paused tick,
with the hourly housekeeping before its stamp, before a stale stop and
before a sync request, and once a tick - run in-process through autopilot.run in a FakeGit main
checkout under tmp_path, against the gh fake on a tmp_path store, at a
fixed clock. Each case asserts what the tick leaves behind: its exit code
and messages, the labels, comments, claims and issue states on the store,
and the pause, stamp and log files under the main checkout. The
github_pause_wait case calls that helper directly on a TickRun, with no tick,
and asserts what it sleeps and prints. Ported from the bash autopilot sections
that held them: autopilot tick and run, the usage limit, limited issues, the
pause store, the label check, sync detection, the merged-PR close backstop, one
read of the done issues, the GitHub limit pause, contained stops, one read of
the claims, the early GitHub pause, housekeeping's log prune and its sweep -
save those with no bash original: the cases of orch.autopilot's departures from
bash, among them the GitHub pause that cannot be read, another clone's claim
under this hostname, the stale stop resumed from its record, the approved PR
given no sync request and the git exclude lines; and cases the Python suite
added, among them the main checkout that cannot be read."""
from __future__ import annotations

import itertools
import json
import os
from pathlib import Path

import pytest

from conftest import (API_LIMIT, PROC_START as START, LabelWritesGh, hold_flow, iso,
                      main_checkout_lookups, marker_of, orch_autopilot, proc_add,
                      seed_full_label_page, unreadable)
from orch import autopilot, liveness, standing
from orch.base_ci import BASE_COMMITS
from orch.breakage_issue import BROKEN_LABEL_ENTRY
from orch.common import file_write, read_raw
from orch.gh_fake import FakeGh
from orch.merge_approval import MERGE_LABEL_ENTRY
from orch.repo import RepoPin
from orch.standing import REDO_PAIRS, host_id, label_entries
from test_side_checkout_add_prune import Clone
from test_standing import LosingGh

NOW = 1780315200
# A live session's pid, its process started at START, as this process's is.
LIVE_PID = 4242
# The pid of the fake starter's first child, and the start time the fake
# /proc gives each child.
CHILD_PID = 60000
CHILD_START = "515151"


class TickCountingGh(FakeGh):
    """The gh fake, counting its claim listings, its listings of the
    orch:done issues, its open-PR mergeability listings and its reads of
    the repo's labels."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.claim_reads = 0
        self.done_reads = 0
        self.open_pr_reads = 0
        self.label_reads = 0

    def labels_detail(self, limit):
        self.label_reads += 1
        return super().labels_detail(limit)

    def claim_list(self):
        self.claim_reads += 1
        return super().claim_list()

    def issues_labelled_rows(self, *labels):
        if labels == ("orch:done",):
            self.done_reads += 1
        return super().issues_labelled_rows(*labels)

    def prs_open_mergeability(self):
        self.open_pr_reads += 1
        return super().prs_open_mergeability()


class Child:
    """A child the fake starter ran to its end, as process <pid>: wait()
    gives its exit, and whether it was waited for is kept, with the text of
    the file at <watched> as wait() found it (None when there was none)."""

    def __init__(self, code, pid, watched=None):
        self.code = code
        self.pid = pid
        self.watched = watched
        self.waited = False
        self.watched_at_wait = None

    def wait(self):
        self.waited = True
        if self.watched is not None:
            self.watched_at_wait = read_raw(self.watched)
        return self.code


# The flow phase `orch.sh redo <phase>` steps a flow back to, for each redo
# the phase-redo rule names.
REDO_TO = {redo: labelled for labelled, _, redo in REDO_PAIRS}


class Children:
    """The fake process starter of the tick's children, each kept in
    <calls> as (argv, how it was started) and each the orch.sh beside the
    package's plugin root: `init <slug> --issue <n>` holds a spec-phase flow
    of that issue on the base main in its side checkout, `base set <branch>
    --flow` records that base on its flow, `redo <phase>` steps its flow back
    (REDO_TO), and `autopilot run <issue>` does nothing. A noun in <notes>
    writes that to its stderr and succeeds; one in <fails> writes its stderr
    there and exits 1 instead; one in <unstartable> cannot be started at
    all. Each child started is a process of its own, CHILD_PID up, added to
    the fake /proc <proc> as started at CHILD_START - but for a noun in
    <timeless>, whose start time cannot be read. An `autopilot run
    <issue>` child watches its issue's tick record, kept as wait() finds
    it."""

    def __init__(self, proc):
        self.proc = proc
        self.calls = []
        self.started = []
        self.notes = {}
        self.fails = {}
        self.unstartable = set()
        self.timeless = set()

    def __call__(self, argv, **how):
        self.calls.append((list(argv), how))
        noun = argv[1]
        if noun in self.unstartable:
            raise FileNotFoundError(2, "No such file or directory", argv[0])
        pid = CHILD_PID + len(self.started)
        if noun not in self.timeless:
            proc_add(self.proc, pid, CHILD_START)
        watched = None
        if noun == "autopilot":
            watched = os.path.join(liveness.run_dir(how["cwd"]), argv[3] + ".tick")
        child = Child(0, pid, watched)
        self.started.append(child)
        if noun in self.fails:
            how["stderr"].write(self.fails[noun].encode())
            child.code = 1
            return child
        if noun in self.notes:
            how["stderr"].write(self.notes[noun].encode())
        if noun == "init":
            hold_flow(Path(how["cwd"]), slug=argv[2], issue=int(argv[4]), phase="spec",
                      base="main")
        elif noun == "base":
            self._flow_update(how["cwd"], base=argv[3])
        elif noun == "redo":
            self._flow_update(how["cwd"], phase=REDO_TO[argv[2]])
        return child

    @staticmethod
    def _flow_update(side, **changes):
        """The flow in the side checkout <side> with <changes> made."""
        state = json.loads((Path(side) / ".orchestrator" / "state.json").read_text())
        hold_flow(Path(side), **dict(state, **changes))

    def of(self, noun):
        """The argv and how of each start of <noun>, in order."""
        return [(argv, how) for argv, how in self.calls if argv[1] == noun]

    def runs(self):
        """The issues an `autopilot run` was started for, in order."""
        return [argv[3] for argv, _ in self.of("autopilot")]


def head_of(pr):
    """The head SHA of PR #pr."""
    return "%040x" % (0xabc000 + pr)


class Ticker:
    """The main checkout at tmp_path with no side checkout, GitHub's
    default branch main, its one commit with no checks, the permission mode
    acceptEdits, claude on PATH,
    a fake /proc holding this process, the housekeeping stamp fresh, so
    housekeeping runs only where a case removes it, and the fake starter of
    its children."""

    def __init__(self, tmp_path, seed, proc, claude_bin):
        self.clone = Clone(tmp_path, seed, local_config={
            "orchestrator.autopilot.permission-mode": "acceptEdits"})
        self.set_up(self.clone.git, self.clone.main, seed, proc, claude_bin)
        self.base("1" * 40)
        # Origin holds no branch of a merge batch.
        self.git.seed("fetch_prune", "origin",
                      "+refs/heads/orch-batch/*:refs/remotes/origin/orch-batch/*", answer=None)
        self.git.seed("refs_commits", "refs/remotes/origin/orch-batch", answer=[])

    def set_up(self, git, main, seed, proc, claude_bin):
        """Everything of the fixture that needs no fake git, on the git
        adapter <git> of the main checkout <main>."""
        self.git = git
        self.main = main
        self.seed = seed
        self.store = seed.store
        self.proc = proc
        self.env = {"ORCHESTRATOR_HOST": "claude", "PATH": str(claude_bin),
                    "ORCH_PROC_DIR": str(self.proc), "ORCH_GH_LIMIT_WAIT": "0",
                    "ORCH_HOST_ID": "this-host"}
        self.clock = lambda: NOW
        self.gh = None
        self.children = Children(proc)
        self.stamp(NOW)

    def set(self, name, value):
        """orchestrator.autopilot.<name> set to <value> in the local
        config."""
        self.git.config_set("local", "orchestrator.autopilot." + name, value)

    def unwatched(self):
        """The tick's watch over the bases' CI off, so that every read and
        message of a base is another step's."""
        self.set("base-breakage", "off")

    def base(self, *shas, name="main"):
        """The base branch <name> on origin, its first-parent chain <shas>,
        newest first: the read of BASE_COMMITS commits answers base_ci_read,
        the read of a base branch's CI, and the read of one commit answers
        base_tip, the read of a base branch's tip."""
        ref = "refs/remotes/origin/" + name
        self.git.seed("fetch_branch", name, answer=None)
        self.git.seed("first_parent_commits", ref, BASE_COMMITS, answer=list(shas))
        self.git.seed("first_parent_commits", ref, 1, answer=list(shas[:1]))

    def open_pr(self, issue, pr, mergeable="MERGEABLE", checks="failing", base="main"):
        """The open PR #pr of issue #<issue> into <base>, at head_of(pr), with
        <mergeable> and its checks answering <checks>."""
        self.seed.pr(pr, "open", "orch/%d-widget" % issue, base)
        self.seed.pr_head(pr, head_of(pr))
        self.seed.pr_mergeable(pr, mergeable)
        self.seed.checks(pr, "all", checks)

    def path(self, *parts):
        return os.path.join(self.main, ".orchestrator", "autopilot", *parts)

    def put(self, name, text):
        file_write(self.path(name), text)

    def text(self, name):
        """The file's text, None when it is missing. Opens the file itself,
        so a test that blocks the tick's reads of a file with conftest's
        unreadable still reads the real file here."""
        try:
            with open(self.path(name), "rb") as f:
                return f.read().decode("utf-8", "surrogateescape")
        except FileNotFoundError:
            return None

    def kept(self, folder):
        """The sorted names of the files in <folder> under the autopilot
        directory, none where it does not exist."""
        path = self.path(folder)
        return sorted(os.listdir(path)) if os.path.isdir(path) else []

    def stamp(self, text):
        """The housekeeping stamp holding <text>; None removes it."""
        if text is None:
            if os.path.isfile(self.path("housekeeping")):
                os.remove(self.path("housekeeping"))
            return
        self.put("housekeeping", "%s\n" % text)

    def after(self, seconds):
        """The clock <seconds> past NOW, no hourly housekeeping due."""
        self.clock = lambda: NOW + seconds
        self.stamp(NOW + seconds)

    def ticking(self):
        """The clock at NOW, moved on a second by each reading of it."""
        moments = itertools.count(NOW)
        self.clock = lambda: next(moments)

    def pause(self, name, epoch):
        self.put(name, iso(epoch) + "\n")

    def claim(self, n, host="this-host", phase="spec", live=False):
        """A claim on issue #n by <host> at <phase>; with <live>, a run
        record naming a process the fake /proc holds (see wrapping)."""
        self.seed.claim(n, host=host, phase=phase)
        if live:
            self.wrapping(n)

    def full(self):
        """No room for a session, so no pickup of a sync request clouds the
        case."""
        self.set("cap", "1")
        self.claim(99, host="other-host")

    def wrapping(self, n):
        """Issue #n's run record, naming a process the fake /proc holds: the
        wrapper an earlier tick of this clone started for it, still alive."""
        proc_add(self.proc, LIVE_PID + n, START)
        self.put("run/%d.pid" % n, "%d %s\n" % (LIVE_PID + n, START))

    def over(self, issue):
        """The tick that took the claim on issue #<issue> gone: its tick
        record names no live process."""
        self.put("run/%d.tick" % issue, "999999 1\n")

    def tick(self, *argv, gh_class=None):
        """`orch.sh autopilot tick <argv>` on a counting gh fake (a
        <gh_class> when given), its repo pin on the checkout's git adapter:
        its exit code."""
        fake_class = gh_class or TickCountingGh
        self.gh = fake_class(self.store, self.env, pin=RepoPin(self.env, self.git),
                             sleep=lambda _: None, now=self.clock)
        return orch_autopilot(self.seed, self.git, self.env, "tick", *argv, gh=self.gh,
                              clock=self.clock, starter=self.children)

    def tick_run_on(self, env, sleep):
        """A TickRun on this checkout as its main checkout, at the fixed
        clock, its sleep <sleep>, its Autopilot on <env>."""
        ap = autopilot.Autopilot(self.main, self.git, env, None, None, self.clock,
                                 self.children, sleep)
        return autopilot.TickRun(ap, self.main, None)

    def github_pause_wait(self, wait=0):
        """autopilot.github_pause_wait, called directly on a TickRun on this
        checkout, its Autopilot on a copy of the env with ORCH_GH_LIMIT_WAIT
        unset: the seconds it slept."""
        env = dict(self.env)
        env.pop("ORCH_GH_LIMIT_WAIT")
        slept = []
        autopilot.github_pause_wait(self.tick_run_on(env, slept.append), wait)
        return slept

    def planned(self, n):
        """Work on issue #n has started: its plan comment is posted."""
        self.seed.comment(n, "fake-gh", "2026-01-01T12:00:00Z",
                          marker_of("handoff", "01-plan") + "\nthe plan\n")

    def labels(self, n):
        return sorted(self.seed.labels_of(n))

    def state(self, n):
        return self.seed.state_of(n) or ""


def unreadable_pause(t, monkeypatch, name, end=NOW + 600):
    """The pause file <name>, ending at <end>, there but not to be read: its
    path."""
    t.pause(name, end)
    unreadable(monkeypatch, t.path(name))
    return t.path(name)


def exclude_of(t):
    """The git exclude file in the common directory of the fixture <t>'s clone: its
    Path."""
    return Path(t.main) / "git-dir" / "info" / "exclude"


def assert_untouched(t, issue=7):
    """Issue #<issue> has no stop and no new label, and no claim is held on
    it."""
    assert (t.labels(issue), t.seed.comments_of(issue),
            t.seed.claim_held(issue)) == (["orch:done"], [], False)


@pytest.fixture
def t(tmp_path, seed, proc, claude_bin, monkeypatch):
    # The tick enters the main checkout: the case's directory is restored
    # after it.
    monkeypatch.chdir(tmp_path)
    return Ticker(tmp_path, seed, proc, claude_bin)


# --- the GitHub limit pause -------------------------------------------------------


def test_a_tick_under_a_github_pause_makes_no_github_call_and_says_why_on_stderr(t, capsys):
    t.seed.issue(7, "open", "ready-for-agent", "orch:spec")
    t.pause("github-limit", NOW + 1800)

    assert t.tick() == 0
    assert capsys.readouterr() == (
        "", "orch: GitHub API rate limit: the tick does nothing but write its status file until"
        " %s\n" % iso(NOW + 1800))
    assert t.gh.claim_reads == 0
    assert t.seed.repo_labels() == []
    assert t.labels(7) == ["orch:spec", "ready-for-agent"]


def test_a_passed_github_pause_is_removed_and_the_tick_goes_on(t):
    t.put("github-limit", "2020-01-01T00:00:00Z\n")

    assert t.tick() == 0
    assert t.text("github-limit") is None
    assert t.gh.claim_reads == 1


def test_a_github_pause_over_an_hour_ahead_is_cut_to_an_hour_warned_and_held(t, capsys):
    t.pause("github-limit", NOW + 7200)

    assert t.tick() == 0
    assert capsys.readouterr().err == (
        "orch: the GitHub pause until %s is more than an hour away, which no GitHub limit"
        " names; it is cut to %s\n"
        "orch: GitHub API rate limit: the tick does nothing but write its status file until %s\n"
        % (iso(NOW + 7200), iso(NOW + 3600), iso(NOW + 3600)))
    assert t.text("github-limit") == iso(NOW + 3600) + "\n"
    assert t.gh.claim_reads == 0

    t.tick()
    assert "more than an hour away" not in capsys.readouterr().err
    assert t.text("github-limit") == iso(NOW + 3600) + "\n"


def test_an_unreadable_github_pause_fails_the_tick_keeps_the_file_and_makes_no_github_call(
        t, capsys, monkeypatch):
    t.seed.issue(7, "open", "ready-for-agent", "orch:spec")
    limit = unreadable_pause(t, monkeypatch, "github-limit", NOW + 7200)

    assert t.tick() == 1
    assert capsys.readouterr() == ("", "orch: could not read %s\n" % limit)
    assert t.text("github-limit") == iso(NOW + 7200) + "\n"
    assert (t.gh.claim_reads, t.labels(7), t.children.calls) == (
        0, ["orch:spec", "ready-for-agent"], [])


def test_github_pause_wait_on_a_pause_within_the_hour_sleeps_until_its_reset(t, capsys):
    t.pause("github-limit", NOW + 1800)

    assert t.github_pause_wait(60) == [1800]
    assert capsys.readouterr() == ("", "")


def test_the_usage_limit_file_is_never_cut_and_its_note_goes_to_stdout(t, capsys):
    t.pause("limit", NOW + 172800)

    assert t.tick() == 0
    out, err = capsys.readouterr()
    assert out == "usage limit: no issue is picked up until %s\n" % iso(NOW + 172800)
    assert "more than an hour away" not in err
    assert t.text("limit") == iso(NOW + 172800) + "\n"


@pytest.mark.parametrize("text", ["2020-01-01T00:00:00Z\n", "garbage\n"])
def test_a_usage_limit_passed_unparsed_or_empty_is_removed_and_pauses_nothing(t, capsys, text):
    t.put("limit", text)

    assert t.tick() == 0
    assert "usage limit" not in capsys.readouterr().out
    assert t.text("limit") is None


@pytest.mark.parametrize("name, value", [("cap", "0"), ("base-breakage", "on"),
                                         ("merge-batch", "0")])
def test_a_bad_setting_dies_before_any_github_call(t, capsys, name, value):
    t.set(name, value)

    assert t.tick() == 1
    assert "orchestrator.autopilot.%s is %s" % (name, value) in capsys.readouterr().err
    assert t.gh.claim_reads == 0
    assert not exclude_of(t).exists()


@pytest.mark.parametrize("host,path", [("junie", None), ("claude", "empty")],
                         ids=["junie", "claude-not-on-path"])
def test_off_claude_code_or_with_no_claude_on_path_the_tick_dies_before_any_github_call(
        t, tmp_path, capsys, host, path):
    t.env["ORCHESTRATOR_HOST"] = host
    if path:
        (tmp_path / path).mkdir()
        t.env["PATH"] = str(tmp_path / path)

    assert t.tick() == 1
    assert capsys.readouterr().err == (
        "orch: autopilot is Claude Code only (no headless-session fallback on this host;"
        " see docs/host-capabilities.md)\n")
    assert t.gh.claim_reads == 0
    assert not exclude_of(t).exists()


# --- the git exclude lines --------------------------------------------------------

# A look record that has `tick --queue` look at PR #12.
PR_WAITED = '{"waited": {"main": [12, "%s", false]}, "settling": [], "done": []}\n' % head_of(12)


@pytest.mark.parametrize("argv, record", [((), None), (("--queue",), None),
                                          (("--queue",), PR_WAITED)],
                         ids=["a tick", "nothing to look at", "a PR to look at"])
def test_a_tick_excludes_the_plugin_s_directories(t, argv, record):
    t.open_pr(7, 12, checks="pending")
    if record is not None:
        t.put("queue-look", record)

    assert t.tick(*argv) == 0

    assert exclude_of(t).read_text() == ".orchestrator/\n.scratch/\n"


@pytest.mark.parametrize("argv", [(), ("--queue",)], ids=["a tick", "a queue tick"])
def test_an_exclude_file_that_cannot_be_written_stops_the_tick_before_any_write(t, capsys, argv):
    exclude_of(t).mkdir()
    t.put("queue-look", PR_WAITED)

    assert t.tick(*argv) == 1

    assert capsys.readouterr() == (
        "", "orch: cannot add .orchestrator/, .scratch/ to the git exclude file %s\n"
            % exclude_of(t))
    assert (t.text("status.json"), t.text("queue-look")) == (None, PR_WAITED)


# --- the label check --------------------------------------------------------------


def seed_labels(seed, skip=None, cased=(), **changed):
    """Every label the label check makes exist, as it writes them, but <skip>,
    each label <cased> names in another casing named in that casing, and
    each label of <changed>'s keys (underscores for colons) with its
    (colour, description) replaced."""
    spelled = {name.lower(): name for name in cased}
    for name, colour, description in label_entries() + [MERGE_LABEL_ENTRY, BROKEN_LABEL_ENTRY]:
        if name != skip:
            seed.label(spelled.get(name, name),
                       *changed.get(name.replace(":", "_"), (colour, description)))


# Each label check operation that can fail, and the message its failure
# stops the tick with.
LABEL_READ_FAILURE = (
    "adapter_labels_detail", "could not read the repo's labels: HTTP 502 - the tick stops")
LABEL_UPSERT_FAILURE = (
    "adapter_label_upsert", "could not upsert the label orch:spec: HTTP 502 - the tick stops")
LABEL_FAILURES = [LABEL_READ_FAILURE, LABEL_UPSERT_FAILURE]
# A usage limit pause and an early GitHub pause, each held.
PAUSED = [
    pytest.param(lambda t: t.pause("limit", NOW + 3600), id="usage"),
    pytest.param(lambda t: t.pause("github-early-core", NOW + 600), id="early"),
]
# No pause, then each held pause.
PAUSES = [pytest.param(lambda t: None, id="unpaused")] + PAUSED


def test_an_idle_tick_with_a_fresh_stamp_reads_no_labels(t, capsys):
    t.seed.fail("adapter_labels_detail", "HTTP 502")

    assert t.tick() == 0
    assert "labels" not in capsys.readouterr().err


@pytest.mark.parametrize("paused", PAUSED)
def test_a_paused_tick_that_stops_no_stale_claim_reads_no_labels(t, paused):
    t.stamp(None)
    paused(t)
    t.seed.fail("adapter_labels_detail", "HTTP 502")

    assert t.tick() == 0


def test_a_tick_with_no_stamp_gives_a_repo_with_no_labels_every_flow_label_and_the_stamp(t):
    t.stamp(None)

    assert t.tick() == 0
    assert sorted(t.seed.repo_labels()) == [
        ("base-broken", "b60205", "The CI of a base branch is broken"),
        ("needs-human", "d93f0b", "Waiting on the human"),
        ("orch:done", "c2e0c6", "Autopilot flow: done"),
        ("orch:implement", "0e8a16", "Autopilot flow: implement phase next"),
        ("orch:limited", "c5def5", "Autopilot session stopped on a usage or GitHub API rate limit;"
         " retried after the reset"),
        ("orch:merge", "1a7f37", "Approved: the watcher merges this PR"),
        ("orch:review", "5319e7", "Autopilot flow: review phase next"),
        ("orch:running", "fbca04", "Autopilot session running"),
        ("orch:spec", "1d76db", "Autopilot flow: spec phase next"),
        ("orch:sync", "0075ca", "Autopilot: base sync requested on a done flow"),
    ]
    assert t.text("housekeeping") == "%d\n" % NOW


def test_an_idle_tick_whose_stamp_is_stale_restores_a_deleted_standing_label(t):
    t.stamp(NOW - 3601)
    seed_labels(t.seed, skip="orch:sync")

    assert t.tick() == 0
    assert ("orch:sync", "0075ca", "Autopilot: base sync requested on a done flow") in (
        t.seed.repo_labels())


def test_a_label_differing_only_in_name_or_colour_casing_is_left_alone(t):
    t.stamp(None)
    seed_labels(t.seed, cased=["ORCH:SPEC"],
                orch_review=("5319E7", "Autopilot flow: review phase next"))
    t.seed.fail("adapter_label_upsert", "HTTP 500 a label write")

    assert t.tick() == 0


def test_a_drifted_colour_or_description_is_updated_and_a_missing_label_created(t):
    t.stamp(None)
    seed_labels(t.seed, skip="orch:sync", orch_review=("000000", "Autopilot flow: review phase next"),
                orch_running=("fbca04", "stale words"))

    assert t.tick() == 0
    assert {("orch:review", "5319e7", "Autopilot flow: review phase next"),
            ("orch:running", "fbca04", "Autopilot session running"),
            ("orch:sync", "0075ca", "Autopilot: base sync requested on a done flow")} <= set(
        t.seed.repo_labels())


def test_a_standing_label_past_the_read_s_page_reads_as_missing_and_is_upserted(t):
    t.stamp(None)
    seed_labels(t.seed, skip="orch:sync")
    seed_full_label_page(t.seed)
    t.seed.label("orch:sync", "0075ca", "Autopilot: base sync requested on a done flow")

    assert t.tick(gh_class=LabelWritesGh) == 0
    assert t.gh.writes == [("upsert", "orch:sync")]


@pytest.mark.parametrize("operation,message", LABEL_FAILURES)
def test_a_failed_label_check_at_due_housekeeping_stops_the_tick_leaving_the_stamp_unwritten(
        t, capsys, operation, message):
    t.stamp(None)
    t.seed.fail(operation, "HTTP 502")

    assert t.tick() == 1
    assert capsys.readouterr().err == "orch: %s\n" % message
    assert t.text("housekeeping") is None


def test_a_tick_whose_stamp_cannot_be_written_checks_the_labels_first_and_again_next_tick(
        t, capsys):
    t.stamp(None)
    os.makedirs(t.path("housekeeping"))
    t.seed.fail_after("adapter_labels_detail", 1, "HTTP 502")

    assert t.tick() == 0
    assert capsys.readouterr().err == (
        "orch: could not write the housekeeping stamp %s: housekeeping is skipped\n"
        % t.path("housekeeping"))
    assert t.seed.repo_labels() != []

    assert t.tick() == 1
    assert capsys.readouterr().err == (
        "orch: could not read the repo's labels: HTTP 502 - the tick stops\n")


# --- the claims and stale cleanup ---------------------------------------------------


def test_a_tick_reads_the_claims_once(t):
    t.claim(5)
    t.seed.issue(5, "open", "ready-for-agent", "orch:spec", "orch:running")
    t.claim(6, live=True)

    assert t.tick() == 0
    assert t.gh.claim_reads == 1


def test_a_failed_claims_read_fails_the_tick_naming_it(t, capsys):
    t.seed.fail("adapter_claim_list", "HTTP 502 claims")

    assert t.tick() == 1
    assert capsys.readouterr().err.endswith(
        "orch: could not list the claims on origin: HTTP 502 claims\n")


def test_a_stale_claim_of_this_clone_is_a_failure_stop_that_releases_it(t):
    t.seed.issue(5, "open", "ready-for-agent", "orch:spec", "orch:running")
    t.claim(5)

    assert t.tick() == 0
    assert t.labels(5) == ["needs-human", "orch:spec", "ready-for-agent"]
    assert t.seed.claim_held(5) is False
    assert ("Autopilot failed in the spec phase: the session's process (pid unknown) is gone and"
            " the claim was never released - no exit code is known; no session log\n"
            ) in t.seed.comments_of(5)[-1]


def test_a_live_claim_and_another_claim_identity_s_claim_are_left_alone(t):
    t.seed.issue(5, "open", "orch:spec", "orch:running")
    t.claim(5, live=True)
    t.seed.issue(6, "open", "orch:spec", "orch:running")
    t.claim(6, host="otherhost")

    assert t.tick() == 0
    assert (t.seed.claim_held(5), t.seed.claim_held(6)) == (True, True)
    assert t.labels(5) == t.labels(6) == ["orch:running", "orch:spec"]


def test_another_clone_s_claim_under_this_hostname_is_left_held_and_this_clone_s_stopped(
        t, tmp_path):
    del t.env["ORCH_HOST_ID"]
    other_clone = tmp_path / "other-clone"
    other_clone.mkdir()
    t.seed.issue(5, "open", "orch:spec", "orch:running")
    t.claim(5, host=host_id({}, str(other_clone)))
    t.seed.issue(6, "open", "orch:spec", "orch:running")
    t.claim(6, host=host_id({}, t.main))

    assert t.tick() == 0
    assert (t.seed.claim_held(5), t.labels(5)) == (True, ["orch:running", "orch:spec"])
    assert t.seed.comments_of(5) == []
    assert (t.seed.claim_held(6), t.labels(6)) == (False, ["needs-human", "orch:spec"])


def test_a_stale_stop_names_the_gone_pid_and_quotes_the_session_log_s_backstop_line(t):
    t.seed.issue(10, "open", "orch:review", "orch:running")
    t.claim(10, phase="review")
    t.put("run/10.pid", "999999 1\n")
    log = t.path("logs", "10-review-20260101-000100.log")
    t.put("logs/10-review-20260101-000100.log",
          "noise\n" + autopilot.AUTOPILOT_BACKSTOP_PREFIX + "failure: older\n"
          + autopilot.AUTOPILOT_BACKSTOP_PREFIX + "failure: Autopilot failed; the session"
          " exited with code 3\n")

    assert t.tick() == 0
    assert ('the session\'s process (pid 999999) is gone and the claim was never released -'
            ' the session log says: "the stop chain failed after 3 attempts - failure: Autopilot'
            ' failed; the session exited with code 3"; log: `%s`\n' % log
            ) in t.seed.comments_of(10)[-1]
    assert t.text("run/10.pid") is None


def test_a_stale_stop_neither_names_nor_quotes_a_session_log_from_before_its_claim(t):
    t.seed.issue(10, "open", "orch:review", "orch:running")
    t.claim(10, phase="review")
    t.put("logs/10-review-20250101-000000.log",
          autopilot.AUTOPILOT_BACKSTOP_PREFIX + "failure: an earlier session's\n")
    no_sessions = '{"format": 1}\n'
    t.put("history.jsonl", no_sessions)

    assert t.tick() == 0
    comment = t.seed.comments_of(10)[-1]
    assert "; no session log\n" in comment
    assert "10-review-20250101-000000.log" not in comment
    assert "an earlier session's" not in comment
    assert t.seed.claim_held(10) is False
    assert t.text("history.jsonl") == no_sessions


def test_a_stale_claim_whose_stop_cannot_land_is_contained_and_the_next_still_stopped(
        t, capsys):
    t.claim(5)
    t.seed.issue(6, "open", "orch:spec", "orch:running")
    t.claim(6)

    assert t.tick() == 0
    err = capsys.readouterr().err
    warning = ("orch: could not stop issue #5 - its claim stays held; the next tick tries again;"
               " if the issue is gone for good, delete the claim ref by hand: git push origin"
               " :refs/orch/claims/5\n")
    assert warning in err
    assert err.index("orch: could not ") < err.index(warning)
    assert t.seed.claim_held(5) is True
    assert (t.labels(6), t.seed.claim_held(6)) == (["needs-human", "orch:spec"], False)

    assert t.tick() == 0
    assert warning in capsys.readouterr().err


def test_a_stale_claim_whose_stop_fails_once_keeps_its_records_for_the_next_tick(t):
    t.seed.issue(10, "open", "orch:spec", "orch:running")
    t.claim(10)
    t.put("run/10.pid", "999999 1\n")
    t.put("logs/10-spec-20260101-000100.log", "")
    t.seed.fail_times("adapter_issue_relabel", 1, "HTTP 500 relabel")

    t.tick()
    assert (t.seed.claim_held(10), t.text("run/10.pid")) == (True, "999999 1\n")

    t.tick()
    assert t.seed.claim_held(10) is False
    assert "pid 999999) is gone" in t.seed.comments_of(10)[-1]
    assert "logs/10-spec-20260101-000100.log" in t.seed.comments_of(10)[-1]


def assert_stopped_once(t, n):
    """Issue #n carries one comment, a spec-phase failure stop's, and the
    labels needs-human and orch:spec; its claim is released."""
    assert len(t.seed.comments_of(n)) == 1
    assert "Autopilot failed in the spec phase" in t.seed.comments_of(n)[0]
    assert (t.labels(n), t.seed.claim_held(n)) == (["needs-human", "orch:spec"], False)


def stop_record_kept(t, n):
    """Whether issue #n's stop record is there."""
    return os.path.isfile(t.path("run/%d.stop" % n))


@pytest.mark.parametrize("fail", [
    lambda seed: seed.fail_times_after("adapter_issue_relabel", 1, 1, "HTTP 500 relabel"),
    lambda seed: seed.fail_times("adapter_claim_delete", 1, "HTTP 500 push"),
], ids=["release-relabel", "claim-ref-delete"])
def test_a_stale_stop_whose_release_fails_once_resumes_posting_one_comment(t, fail):
    t.seed.issue(10, "open", "orch:spec", "orch:running")
    t.claim(10)
    fail(t.seed)

    t.tick()
    assert (t.seed.claim_held(10), len(t.seed.comments_of(10))) == (True, 1)
    assert stop_record_kept(t, 10)

    t.tick()
    assert_stopped_once(t, 10)
    assert not stop_record_kept(t, 10)


def test_a_stale_stop_whose_comment_lands_but_errors_looks_it_up_and_posts_no_second(t):
    LosingGh.lost = False
    t.seed.issue(10, "open", "orch:spec", "orch:running")
    t.claim(10)

    t.tick(gh_class=LosingGh)
    assert (t.seed.claim_held(10), len(t.seed.comments_of(10))) == (True, 1)
    assert stop_record_kept(t, 10)

    t.tick(gh_class=LosingGh)
    assert_stopped_once(t, 10)
    assert not stop_record_kept(t, 10)


@pytest.mark.parametrize("opened", [
    "not json", '["failure", "spec"]', '[1, 2, 3]', '{"kind": "refusal"}',
    "[" * 100_000,
], ids=["not-json", "two-strings", "not-strings", "not-an-array", "nested-too-deep"])
def test_a_stale_stop_whose_opening_stop_is_unreadable_lands_as_its_own_failure(t, opened):
    t.seed.issue(10, "open", "orch:spec", "orch:running")
    t.claim(10)
    t.put("run/10.stop", "opened\t%s\n" % opened)

    assert t.tick() == 0
    assert_stopped_once(t, 10)
    assert "the session's process (pid unknown) is gone" in t.seed.comments_of(10)[0]


def test_a_stale_stop_resuming_an_older_version_s_record_lands_as_its_own_failure(t):
    t.seed.issue(10, "open", "needs-human", "orch:spec", "orch:running")
    t.claim(10)
    t.put("run/10.stop", "landed\tadded needs-human, removed orch:limited\n")

    assert t.tick() == 0
    assert_stopped_once(t, 10)
    assert "the session's process (pid unknown) is gone" in t.seed.comments_of(10)[0]
    assert not stop_record_kept(t, 10)


def test_a_stale_stop_whose_opening_stop_cannot_be_recorded_ends_the_stop_not_the_tick(
        t, capsys, monkeypatch, tmp_path):
    t.seed.issue(10, "open", "orch:spec", "orch:running")
    t.claim(10)
    append = standing.text_file_append
    # The opened line is appended to a directory, which cannot be appended
    # to; every other record line is appended as usual.
    def append_failing_opened(path, text, unappended):
        if text.startswith("opened\t"):
            append(str(tmp_path), text, unappended)
        else:
            append(path, text, unappended)

    monkeypatch.setattr(standing, "text_file_append", append_failing_opened)

    assert t.tick() == 0
    err = capsys.readouterr().err
    assert ("orch: could not write the opened line to the landed record - writes that landed:"
            " none; the claim stays held\n") in err
    assert "orch: could not stop issue #10 - its claim stays held" in err
    assert (t.seed.comments_of(10), t.labels(10)) == ([], ["orch:running", "orch:spec"])
    assert t.seed.claim_held(10) is True


def test_a_stale_stop_whose_stop_record_cannot_be_written_warns_and_still_lands(t, capsys):
    t.seed.issue(10, "open", "orch:spec", "orch:running")
    t.claim(10)
    os.makedirs(t.path("run/10.stop"))

    assert t.tick() == 0
    assert ("orch: could not write the stop record for issue #10 - the stop runs with no landed"
            " record\n") in capsys.readouterr().err
    assert_stopped_once(t, 10)


def test_a_stale_stop_that_meets_a_github_limit_ends_the_tick(t, monkeypatch, capsys):
    t.seed.issue(5, "open", "orch:spec", "orch:running")
    t.claim(5)
    t.seed.issue(6, "open", "orch:spec", "orch:running")
    t.claim(6)
    t.seed.issue(60, "open", "orch:done")
    t.seed.fail_times("adapter_issue_relabel", 1, API_LIMIT)
    # The gh fake's pin shares the tick's git adapter, so the lookups its
    # limit record would make are counted with tick_verb's.
    lookups = main_checkout_lookups(monkeypatch, t.git)

    assert t.tick() == 0
    err = capsys.readouterr().err
    assert "could not stop issue #5 - its claim stays held" in err
    assert "issue #6" not in err
    assert t.text("github-limit") is not None
    assert (t.seed.claim_held(6), t.labels(6)) == (True, ["orch:running", "orch:spec"])
    assert t.gh.done_reads == 0
    assert len(lookups) == 1


def test_a_paused_tick_still_cleans_stale_claims(t):
    t.pause("limit", NOW + 3600)
    t.seed.issue(9, "open", "orch:spec", "orch:running")
    t.claim(9)

    assert t.tick() == 0
    assert t.labels(9) == ["needs-human", "orch:spec"]


@pytest.mark.parametrize("paused", PAUSES)
def test_a_tick_with_a_fresh_stamp_checks_the_labels_before_a_stale_stop(t, paused):
    paused(t)
    t.seed.issue(5, "open", "orch:spec", "orch:running")
    t.claim(5)

    assert t.tick() == 0
    assert ("needs-human", "d93f0b", "Waiting on the human") in t.seed.repo_labels()
    assert_stopped_once(t, 5)


@pytest.mark.parametrize("paused", PAUSES)
@pytest.mark.parametrize("operation,message", [LABEL_READ_FAILURE])
def test_a_failed_label_check_before_a_stale_stop_stops_the_tick_leaving_the_claim_held(
        t, capsys, paused, operation, message):
    paused(t)
    t.seed.issue(5, "open", "orch:spec", "orch:running")
    t.claim(5)
    t.seed.fail(operation, "HTTP 502")

    assert t.tick() == 1
    assert capsys.readouterr().err == "orch: %s\n" % message
    assert (t.seed.claim_held(5), t.labels(5), t.seed.comments_of(5)) == (
        True, ["orch:running", "orch:spec"], [])
    assert not stop_record_kept(t, 5)


# --- the early GitHub pause --------------------------------------------------------


def test_a_pool_under_the_reserve_records_its_capped_early_pause_and_pauses_the_tick(
        t, capsys):
    t.seed.quota("core", 5000, 5000, NOW + 7100)
    t.seed.quota("graphql", 400, 5000, NOW + 7200)
    t.seed.issue(5, "open", "orch:spec", "orch:running")
    t.claim(5)
    t.stamp(None)

    assert t.tick() == 0
    out, err = capsys.readouterr()
    assert err.endswith("orch: GitHub graphql pool is below the github-reserve: no issue is"
                        " picked up until %s\n" % iso(NOW + 3600))
    assert "usage limit" not in out + err
    assert (t.text("github-early-graphql"), t.text("github-early-core"), t.text("limit")) == (
        iso(NOW + 3600) + "\n", None, None)
    # the early pause still cleans this clone's stale claims, from one read
    assert (t.labels(5), t.gh.claim_reads) == (["needs-human", "orch:spec"], 1)
    # and skips housekeeping
    assert t.text("housekeeping") is None


def test_a_github_reserve_of_0_reads_no_pools_and_ignores_a_recorded_early_pause(t, capsys):
    t.set("github-reserve", "0")
    t.seed.quota("graphql", 1, 5000, NOW + 600)
    t.pause("github-early-core", NOW + 600)
    t.stamp(None)

    assert t.tick() == 0
    assert "below the github-reserve" not in capsys.readouterr().err
    assert t.text("github-early-graphql") is None
    assert t.text("housekeeping") == "%d\n" % NOW


def test_a_failed_or_empty_pool_read_pauses_nothing(t, capsys):
    t.seed.fail("adapter_rate_limit", "HTTP 502")

    assert t.tick() == 0
    assert "below the github-reserve" not in capsys.readouterr().err
    assert not [name for name in os.listdir(t.path()) if name.startswith("github-early-")]


def test_an_unwritable_early_pause_is_warned_and_pauses_nothing(t, capsys):
    t.seed.quota("core", 1, 5000, NOW + 600)
    os.makedirs(t.path("github-early-core"))

    assert t.tick() == 0
    assert "orch: could not write the early GitHub pause under %s\n" % t.main in (
        capsys.readouterr().err)


# --- the done issues and the merged-PR close ----------------------------------------


def done_merged(t, n, age, base="main", closing=None, cross=False):
    """Issue #n open at orch:done, its PR #(100+n) from orch/<n>-widget
    merged into <base> <age> seconds before NOW with `Closes #<closing>`
    (#n when None)."""
    t.seed.issue(n, "open", "orch:done")
    t.seed.pr(100 + n, "merged", "orch/%d-widget" % n, base)
    t.seed.pr_merged(100 + n, iso(NOW - age), n if closing is None else closing)
    if cross:
        t.seed.pr_cross(100 + n)


def test_the_close_closes_each_done_issue_whose_pr_github_left_open(t):
    t.seed.default_branch("main\n")
    t.set("auto-sync", "false")
    done_merged(t, 50, 3600)
    done_merged(t, 51, 60)
    done_merged(t, 52, 3600, base="release")
    done_merged(t, 53, 3600, closing=99)
    done_merged(t, 54, 3600)
    t.seed.issue(54, "closed", "orch:done")
    done_merged(t, 55, 3600)
    t.seed.labels(55, "orch:review")
    done_merged(t, 56, 3600)
    t.seed.labels(56, "orch:done", "orch:running")
    done_merged(t, 57, 3600)
    t.seed.labels(57, "orch:done", "orch:sync", "needs-human")
    done_merged(t, 58, 3600, cross=True)

    assert t.tick() == 0
    assert [t.state(n) for n in range(50, 59)] == [
        "CLOSED", "OPEN", "OPEN", "OPEN", "CLOSED", "OPEN", "OPEN", "CLOSED", "OPEN"]
    assert t.seed.reason_of(50) == "completed"
    assert t.seed.comments_of(50) == [
        "Closed by the orchestrator: PR #150 merged into `main` with `Closes #50`, but GitHub"
        " did not close this issue."]
    assert t.labels(50) == ["orch:done"]
    assert t.seed.comments_of(54) == []
    assert t.gh.done_reads == 1


def test_a_failed_close_keeps_its_issue_for_sync_detection_and_a_closed_one_leaves_it(t):
    done_merged(t, 62, 3600)
    t.open_pr(62, 262, "CONFLICTING", "none")
    done_merged(t, 63, 3600)
    t.open_pr(63, 263, "CONFLICTING", "none")
    t.seed.fail_after("adapter_issue_close", 1, "HTTP 500")

    assert t.tick() == 0
    assert (t.state(62), t.labels(62)) == ("CLOSED", ["orch:done"])
    # The sync request it got is picked up the same tick and refused: no
    # side checkout holds the issue.
    assert (t.state(63), t.labels(63)) == ("OPEN", ["needs-human", "orch:done", "orch:sync"])


class DyingMergedRead(TickCountingGh):
    """The gh fake, its merged-PR read dying as a gh that cannot run
    does."""

    def prs_merged_closing(self, base, since):
        from orch.common import die
        die("gh: command not found")


def test_a_death_in_the_close_keeps_the_whole_table_and_the_tick_goes_on(t, capsys):
    done_merged(t, 64, 3600)
    t.open_pr(64, 264, "CONFLICTING", "none")

    assert t.tick(gh_class=DyingMergedRead) == 0
    assert "orch: gh: command not found\n" in capsys.readouterr().err
    assert t.state(64) == "OPEN"
    assert t.labels(64) == ["needs-human", "orch:done", "orch:sync"]


def test_a_usage_limit_pause_stops_sync_detection_never_the_close(t, capsys):
    t.pause("limit", NOW + 3600)
    done_merged(t, 59, 3600)
    done_pr(t, 30, "open", "CONFLICTING")
    t.seed.fail("adapter_prs_open_mergeability", "HTTP 502")

    assert t.tick() == 0
    assert t.state(59) == "CLOSED"
    assert t.labels(30) == ["orch:done"]
    assert "could not read the PR" not in capsys.readouterr().err


def test_a_failed_done_listing_warns_once_naming_both_passes_and_the_tick_goes_on(t, capsys):
    done_pr(t, 60, "open", "CONFLICTING")
    t.seed.fail_times("adapter_issues_labelled_rows", 1, "HTTP 502")

    assert t.tick() == 0
    assert capsys.readouterr().err.count(
        "orch: could not list the issues labelled orch:done: HTTP 502 - no merged-PR close or"
        " sync detection this tick\n") == 1
    assert t.labels(60) == ["orch:done"]


DAY = 86400


def test_with_every_done_issue_running_or_none_no_merged_pr_is_read(t, capsys):
    t.seed.fail("adapter_prs_merged_closing", "HTTP 502")
    t.seed.fail("adapter_issue_created_at", "HTTP 502")
    t.seed.fail("adapter_prs_open_mergeability", "HTTP 502")

    assert t.tick() == 0
    done_merged(t, 88, 3600)
    t.seed.labels(88, "orch:done", "orch:running")
    assert t.tick() == 0
    assert "could not read" not in capsys.readouterr().err


# --- sync detection --------------------------------------------------------------


def done_pr(t, n, state, mergeable, head=None):
    """Issue #n open at orch:done, its PR #(100+n) in <state> from <head>
    (orch/<n>-widget when None) with <mergeable>."""
    t.seed.issue(n, "open", "orch:done")
    t.seed.pr(100 + n, state, head or "orch/%d-widget" % n, "main")
    t.seed.pr_mergeable(100 + n, mergeable)


def done_prs_unsyncable(t):
    """Done issues #35-#37, each with an open CONFLICTING PR, that cannot
    take a sync request: #35 is at orch:sync already, #36 at needs-human and
    #37 at orch:running."""
    for n, label in ((35, "orch:sync"), (36, "needs-human"), (37, "orch:running")):
        done_pr(t, n, "open", "CONFLICTING")
        t.seed.labels(n, "orch:done", label)


def test_a_conflicting_open_pr_of_a_done_issue_gets_a_sync_request_and_nothing_else(t, capsys):
    done_pr(t, 30, "open", "CONFLICTING")
    done_pr(t, 31, "open", "UNKNOWN")
    done_pr(t, 32, "open", "MERGEABLE")
    done_pr(t, 33, "closed", "CONFLICTING")
    done_pr(t, 34, "merged", "CONFLICTING")
    done_prs_unsyncable(t)
    t.seed.issue(38, "open", "orch:done")
    t.seed.pr(138, "open", "orch/380-other", "main")
    t.seed.pr_mergeable(138, "CONFLICTING")
    done_pr(t, 39, "open", "CONFLICTING")
    t.seed.pr_cross(139)

    assert t.tick() == 0
    # Each sync request - the one filed and the one already there - is
    # picked up the same tick and refused, as no side checkout holds it.
    assert [t.labels(n) for n in range(30, 40)] == [
        ["needs-human", "orch:done", "orch:sync"], ["orch:done"], ["orch:done"], ["orch:done"],
        ["orch:done"], ["needs-human", "orch:done", "orch:sync"], ["needs-human", "orch:done"],
        ["orch:done", "orch:running"], ["orch:done"], ["orch:done"]]
    assert t.children.runs() == []
    err = capsys.readouterr().err
    assert "orch: ignored 1 PR(s) from forks for the open PRs\n" in err
    assert "issue #38" not in err


def test_an_approved_pr_gets_no_sync_request_and_the_next_issue_still_does(t):
    done_pr(t, 30, "open", "CONFLICTING")
    t.seed.pr_labelled(130, "Orch:Merge", "ann", iso(NOW - 3600))
    done_pr(t, 31, "open", "CONFLICTING")

    assert t.tick() == 0
    assert "orch:sync" not in t.labels(30)
    assert "orch:sync" in t.labels(31)


@pytest.mark.parametrize("operation,message", [LABEL_READ_FAILURE])
def test_a_failed_label_check_before_a_sync_request_stops_the_tick_adding_no_orch_sync(
        t, capsys, operation, message):
    done_pr(t, 30, "open", "CONFLICTING")
    t.seed.fail(operation, "HTTP 502")

    assert t.tick() == 1
    assert capsys.readouterr().err == "orch: %s\n" % message
    assert t.labels(30) == ["orch:done"]


def test_open_prs_are_listed_only_when_a_done_issue_can_take_a_sync_request(t, capsys):
    t.unwatched()
    done_prs_unsyncable(t)
    t.seed.pr(199, "open", "orch/99-widget", "main")
    t.seed.pr_cross(199)

    assert t.tick() == 0
    assert t.gh.open_pr_reads == 0
    assert "from forks for the open PRs" not in capsys.readouterr().err

    done_pr(t, 30, "open", "CONFLICTING")
    assert t.tick() == 0
    assert t.gh.open_pr_reads == 1
    # The sync request filed is picked up the same tick and refused, as no
    # side checkout holds it.
    assert t.labels(30) == ["needs-human", "orch:done", "orch:sync"]
    assert capsys.readouterr().err.count(
        "orch: ignored 1 PR(s) from forks for the open PRs\n") == 1


def test_an_issue_with_two_open_prs_is_warned_about_and_skipped(t, capsys):
    t.seed.issue(40, "open", "orch:done")
    for n, head in ((140, "orch/40-a"), (240, "orch/40-b")):
        t.seed.pr(n, "open", head, "main")
        t.seed.pr_mergeable(n, "CONFLICTING")

    assert t.tick() == 0
    assert ("orch: issue #40 has 2 open PRs from a branch starting orch/40- - sync detection"
            " skips it\n") in capsys.readouterr().err
    assert t.labels(40) == ["orch:done"]


def test_a_failing_sync_label_write_warns_and_the_next_issue_is_still_tried(t, capsys):
    done_pr(t, 30, "open", "CONFLICTING")
    done_pr(t, 41, "open", "CONFLICTING")
    t.seed.fail("adapter_issue_relabel", "HTTP 500")

    assert t.tick() == 0
    err = capsys.readouterr().err
    assert "orch: could not add orch:sync to issue #30: HTTP 500 - sync detection skips it\n" in err
    assert "orch: could not add orch:sync to issue #41: HTTP 500 - sync detection skips it\n" in err


# Each way the listing of the open PRs fails, PR #130 among them, with the
# reason a warning gives.
@pytest.mark.parametrize("break_read,reason", [
    (lambda t: t.seed.fail("adapter_prs_open_mergeability", "HTTP 502"), "HTTP 502"),
    (lambda t: t.seed.pr_cross(130, "maybe"),
     "the open PRs could not be read: a malformed line"),
], ids=["failed", "malformed"])
def test_a_failed_listing_of_the_open_prs_warns_per_issue_files_nothing_and_is_made_once(
        t, capsys, break_read, reason):
    done_pr(t, 30, "open", "CONFLICTING")
    done_pr(t, 41, "open", "CONFLICTING")
    break_read(t)

    assert t.tick() == 0
    err = capsys.readouterr().err
    for issue in (30, 41):
        assert ("orch: could not read the PR of issue #%d: %s - sync detection skips it\n"
                % (issue, reason)) in err
        assert t.labels(issue) == ["orch:done"]
    assert t.gh.open_pr_reads == 1


def test_with_auto_sync_false_no_sync_request_is_filed_and_no_pr_read(t):
    done_pr(t, 30, "open", "CONFLICTING")
    t.set("auto-sync", "false")
    t.seed.fail("adapter_prs_open_mergeability", "HTTP 502")

    assert t.tick() == 0
    assert t.labels(30) == ["orch:done"]


# --- one label check a tick ------------------------------------------------------


def test_a_tick_reaching_every_label_check_site_reads_the_labels_once(t):
    t.stamp(None)
    t.seed.issue(5, "open", "orch:spec", "orch:running")
    t.claim(5)
    done_pr(t, 30, "open", "CONFLICTING")

    assert t.tick() == 0
    assert_stopped_once(t, 5)
    # The sync request filed is claimed the same tick and refused, as no
    # side checkout holds it.
    assert t.labels(30) == ["needs-human", "orch:done", "orch:sync"]
    assert t.gh.label_reads == 1


# --- housekeeping: the stamp and the log prune -----------------------------------

FORTNIGHT_AND_A_DAY = 15 * DAY


def logs_seed(t):
    """An old session log, a fresh one, and an old file that is no session
    log."""
    for name, age in (("5-spec-20240101-000000.log", FORTNIGHT_AND_A_DAY),
                      ("6-spec-20240101-000000.log", 0),
                      ("notes.txt", FORTNIGHT_AND_A_DAY)):
        t.put("logs/" + name, "")
        os.utime(t.path("logs", name), (NOW - age, NOW - age))


def test_a_tick_with_no_stamp_prunes_old_session_logs_and_writes_the_stamp(t):
    t.stamp(None)
    logs_seed(t)
    for name in ("5-spec-notes.log", "5-spec-copy.log"):
        t.put("logs/" + name, "")
        os.utime(t.path("logs", name), (NOW - FORTNIGHT_AND_A_DAY,) * 2)

    assert t.tick() == 0
    assert t.kept("logs") == ["5-spec-copy.log", "5-spec-notes.log", "6-spec-20240101-000000.log",
                              "notes.txt"]
    assert t.text("housekeeping") == "%d\n" % NOW


def test_a_fresh_stamp_skips_housekeeping(t):
    t.stamp(NOW - 3600)
    logs_seed(t)

    assert t.tick() == 0
    assert "5-spec-20240101-000000.log" in t.kept("logs")
    assert t.text("housekeeping") == "%d\n" % (NOW - 3600)


def test_a_stale_stamp_runs_housekeeping_and_rewrites_it(t):
    t.stamp(NOW - 3601)
    logs_seed(t)

    assert t.tick() == 0
    assert t.kept("logs") == ["6-spec-20240101-000000.log", "notes.txt"]
    assert t.text("housekeeping") == "%d\n" % NOW


def test_a_stamp_that_cannot_be_written_warns_and_skips_housekeeping(t, capsys):
    t.stamp(None)
    os.makedirs(t.path("housekeeping"))
    logs_seed(t)

    assert t.tick() == 0
    assert ("orch: could not write the housekeeping stamp %s: housekeeping is skipped\n"
            % t.path("housekeeping")) in capsys.readouterr().err
    assert "5-spec-20240101-000000.log" in t.kept("logs")


def test_a_logs_path_that_is_no_directory_warns_and_never_fails_the_tick(t, capsys):
    t.stamp(None)
    t.put("logs", "")

    assert t.tick() == 0
    assert ("orch: could not prune the session logs: %s is not a directory\n" % t.path("logs")
            ) in capsys.readouterr().err
    assert t.text("housekeeping") == "%d\n" % NOW


def test_a_holding_usage_or_github_pause_skips_housekeeping(t):
    t.stamp(None)
    logs_seed(t)
    t.pause("limit", NOW + 7200)

    assert t.tick() == 0
    assert "5-spec-20240101-000000.log" in t.kept("logs")
    assert t.text("housekeeping") is None


# --- housekeeping: the finished sweep --------------------------------------------


def test_housekeeping_sweeps_a_finished_side_checkout_its_report_on_stderr(t, capsys):
    t.stamp(None)
    done = t.clone.quick("hs-done", 9, 61)
    kept = t.clone.quick("hs-open", 10, 62, state="open")

    assert t.tick() == 0
    out, err = capsys.readouterr()
    assert out == ""
    assert ("skipped %s: no merged PR from quick/10-hs-open into main\nremoved side checkout %s\n"
            "deleted branch quick/9-hs-done\n" % (kept, done)) in err
    assert list(t.git.branches) == ["quick/10-hs-open"]


def test_a_sweep_that_cannot_read_github_removes_nothing_warns_and_the_tick_goes_on(t, capsys):
    t.stamp(None)
    t.clone.quick("hs-done", 9, 61)
    t.seed.fail("adapter_prs_merged", "HTTP 502")
    done_pr(t, 30, "open", "CONFLICTING")

    assert t.tick() == 0
    err = capsys.readouterr().err
    assert "could not read GitHub: HTTP 502" in err
    assert err.count("orch: the finished sweep failed - carrying on\n") == 1
    assert "quick/9-hs-done" in t.git.branches
    assert t.text("housekeeping") == "%d\n" % NOW
    assert t.labels(30) == ["needs-human", "orch:done", "orch:sync"]


def test_a_sweep_that_meets_a_github_limit_writes_the_pause_and_ends_the_tick(t, capsys):
    t.stamp(None)
    t.clone.quick("hs-done", 9, 61)
    t.seed.fail_times("adapter_prs_merged", 1, API_LIMIT)
    done_pr(t, 40, "open", "CONFLICTING")

    assert t.tick() == 0
    assert t.text("github-limit") is not None
    assert t.labels(40) == ["orch:done"]


# --- the tick's directory ----------------------------------------------------------


def test_a_tick_started_in_a_subdirectory_works_from_the_main_checkout(t, tmp_path):
    sub = tmp_path / "sub" / "dir"
    sub.mkdir(parents=True)
    os.chdir(sub)
    t.stamp(None)
    t.clone.quick("hs-done", 9, 61)

    assert t.tick() == 0
    assert os.getcwd() == t.main
    assert t.text("housekeeping") == "%d\n" % NOW
    assert not (sub / ".orchestrator").exists()
    assert os.path.isabs(autopilot.orch_sh()) and os.path.isfile(autopilot.orch_sh())


def test_a_main_checkout_that_cannot_be_read_dies_before_any_github_call(t, capsys):
    t.git.seed("main_checkout", answer=None)

    assert t.tick() == 1
    assert t.gh.claim_reads == 0
