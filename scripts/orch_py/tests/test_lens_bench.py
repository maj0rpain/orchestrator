"""The lens benchmark, orch.lens_bench, the port of the bash lens bench:
`measure` run in-process on the hand-built output directories in lens_bench/
(and tmp_path copies of them with a file changed), `run` in-process with a fake
`claude` runner against a tmp_path git checkout, `claude_runner` in-process,
with real signals and children and, but for one scripted Wakeup, the real one,
`run` end to end through scripts/dev/lens-bench.py, copied into a tmp_path git
checkout beside a link to this tree's scripts/orch_py, and `measure` end to end
through this tree's own entry on a tmp_path copy of a fixture directory.
The `measure` tests assert its stdout, stderr and exit status. Between them
the `run` tests assert what a run leaves - its stdout, stderr and exit
status, the output directory, the worktree list and the temporary directory -
and how claude was started: its arguments, its working directory and the
commit checked out there. On a real stop in the start of a git of the runs
collection, they assert that git was waited for, and on one as the temporary
directory is made, that it is removed. The `claude_runner` tests
assert claude's exit status when nothing stops it; on a stop at each moment of
claude's start, wait and stop, that `_Signalled` is raised with claude waited
for; on a refused TERM, that the refusal comes out with claude not waited for;
and that the run's handlers are back."""
from __future__ import annotations

import errno
import io
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from typing import NamedTuple

import pytest

from conftest import (OTHER_STOP, REAL_KILLPG, SIGNALS, STOPS, alive, git_repo, run_git, stop,
                      stop_raised_once_set, stops_set_to, until)
from orch import lens_bench
from orch.git import Git, GitFailure
from orch.wakeup import Wakeup, do_nothing

FIXTURES = Path(__file__).resolve().parent / "lens_bench"
SCRIPTS = Path(__file__).resolve().parents[2]
ENTRY = SCRIPTS / "dev" / "lens-bench.py"
USAGE = ("usage: lens-bench.py run <lens> --definition <rev> --out <dir> [-n N] [--model M]\n"
         "usage: lens-bench.py measure <dir>...\n")
PROMPT_HEAD = ("Start the lens-new subagent with exactly this prompt and nothing else, "
               "then reply with its reply:")
DEFINITION = ("---\nname: orch-lens-implementability\ndescription: The test lens.\n"
              "tools: [Read, Grep, Glob, Write]\n---\n\n# Test lens\n\nRead the spec.\n")


def measured(capsys, *dirs):
    """measure on <dirs>, in-process: (exit status, stdout, stderr)."""
    out = io.StringIO()
    status = lens_bench.measure(list(dirs), out)
    return status, out.getvalue(), capsys.readouterr().err


def report(capsys, *dirs):
    """measure's report on <dirs>, which must succeed with nothing on
    stderr: its lines."""
    status, out, err = measured(capsys, *dirs)
    assert (status, err) == (0, "")
    return out.split("\n")


def copied(tmp_path, name="diagnosis", copy=None):
    """A copy of fixture directory <name> in tmp_path, named <copy> (else
    <name>): its path."""
    return Path(shutil.copytree(str(FIXTURES / name), str(tmp_path / (copy or name))))


def spec_plus(tmp_path, copy, text):
    """A copy of the diagnosis fixture, named <copy>, whose spec.md has
    <text> appended: its path."""
    path = copied(tmp_path, copy=copy)
    with open(str(path / "spec.md"), "a") as spec:
        spec.write(text)
    return path


def diagnosis_row(lines, run):
    """<run>'s row of the turn-label table, the first one it heads."""
    return next(line for line in lines if line.startswith("| %s | " % run) and "%)" in line)


# --- measure: per-run rows, coverage and the summary -----------------------------------


def test_each_run_gets_a_row_a_split_message_counting_as_one_turn_and_no_row_for_a_missing_run(
        capsys):
    lines = report(capsys, str(FIXTURES / "with-baseline"))

    assert lines[:3] == ["## %s" % (FIXTURES / "with-baseline"), "",
                         "Lens implementability, revision "
                         "0123456789abcdef0123456789abcdef01234567, model claude-opus-5-5"]
    assert "Baseline map: 5 locations" in lines
    # with-baseline/map.md: a.sh:10 (old format), a.sh:20-30, a.sh:40-45,
    # b.sh:5-8, and c.sh:100 followed by an ignored c.sh:200. run-1 merges
    # a.sh:10 and a.sh:20-30, splits a.sh:40-45, has b.sh's range in d.sh and
    # overlaps only c.sh:200; run-2 misses a.sh:10 by a line, meets b.sh:5-8
    # at one line and gives c.sh:100 as c.sh:100-100; run-3 has no map.
    assert [line for line in lines if line.startswith("| run-") and "/5 |" in line] == [
        "| run-1 | 3 | 3468 | 2 2 0 | 3 2 | 11 | 18 2 7 4 11 | 3/5 |",
        "| run-2 | 2 | 300 | 1 0 | - | 3 | 5 5 1 | 2/5 |",
        "| run-3 | 1 | 2000 | 0 | - | - | - | 0/5 |"]


def test_the_summary_gives_mean_median_min_and_max_a_run_with_no_map_covering_0(capsys):
    lines = report(capsys, str(FIXTURES / "with-baseline"))

    assert "Summary over 3 runs:" in lines
    assert [line for line in lines if line.startswith(("| Turns", "| Input", "| Coverage"))] == [
        "| Turns | 2 | 2 | 1 | 3 |", "| Input | 1922.7 | 2000 | 300 | 3468 |",
        "| Coverage | 1.7/5 | 2/5 | 0/5 | 3/5 |"]


def test_the_summary_rounds_a_mean_tied_at_1_25_half_up(capsys):
    assert "| Turns | 1.3 | 1 | 1 | 2 |" in report(capsys, str(FIXTURES / "tie"))


def test_no_baseline_map_means_no_coverage_column_and_an_even_median_between_the_middle_two(
        capsys):
    lines = report(capsys, str(FIXTURES / "no-baseline") + "/")

    assert lines[0] == "## %s" % (FIXTURES / "no-baseline")
    assert "Baseline map: none, so no coverage" in lines
    assert "| run-1 | 2 | 300 | 1 0 | - | 3 | 5 5 1 |" in lines
    assert "| run-2 | 1 | 100 | 0 | - | - | - |" in lines
    assert not any("Coverage" in line for line in lines)
    assert "| Turns | 1.5 | 1.5 | 1 | 2 |" in lines
    assert "| Input | 200 | 200 | 100 | 300 |" in lines


def test_more_than_one_directory_reports_each_under_its_own_heading_in_order(capsys):
    lines = report(capsys, str(FIXTURES / "with-baseline"), str(FIXTURES / "no-baseline"))

    assert [line for line in lines if line.startswith("## ")] == [
        "## %s" % (FIXTURES / "with-baseline"), "## %s" % (FIXTURES / "no-baseline")]
    assert "Summary over 2 runs:" in lines


def test_runs_are_taken_in_numeric_order_run_10_after_run_2(tmp_path, capsys):
    directory = copied(tmp_path, "tie")
    (directory / "run-3").rename(directory / "run-10")

    lines = report(capsys, str(directory))

    assert [line.split(" | ")[0] for line in lines if line.startswith("| run-")][:4] == [
        "| run-1", "| run-2", "| run-4", "| run-10"]


# --- measure: the diagnosis ------------------------------------------------------------


def test_the_diagnosis_labels_each_turn_and_sums_the_labels_per_directory(capsys):
    # diagnosis/spec.md names `alpha.sh` and `beta`, and a fenced block names
    # nothing. run-1: the spec's Read and a Glob for alpha.sh (mixed); a
    # ranged Read of alpha.sh and a Grep for beta, one message over two lines
    # (named); a whole Read and a Write (unnamed); two turns with no call
    # (unnamed). run-2: a Grep for gamma, then a reply.
    lines = report(capsys, str(FIXTURES / "diagnosis"))

    assert [diagnosis_row(lines, run) for run in ("run-1", "run-2", "All runs")] == [
        "| run-1 | 1 (20%) | 1 (20%) | 3 (60%) | 1400 (17.3%) | 1000 (12.3%) | 5700 (70.4%) |",
        "| run-2 | 0 (0%) | 0 (0%) | 2 (100%) | 0 (0%) | 0 (0%) | 1100 (100%) |",
        "| All runs | 1 (14.3%) | 1 (14.3%) | 5 (71.4%) | 1400 (15.2%) | 1000 (10.9%) "
        "| 6800 (73.9%) |"]


def test_the_carried_cost_splits_growth_by_characters_over_the_turns_left_each_tool_a_kind(
        capsys):
    # run-1: the base is 1000 x 5 turns; turn 2's growth of 400 splits 300:100
    # between the spec and the Glob, times 4; turn 3's 200 splits 150:50
    # between the ranged Read and the Grep, times 3; turn 4's 400 splits 60:20
    # between the whole Read and the Write, times 2; turn 5's 100 follows no
    # result, so it is assistant output.
    lines = report(capsys, str(FIXTURES / "diagnosis"))
    start = lines.index("| Run | Fixed base | The spec | Ranged reads | Whole reads | Grep/Glob "
                        "| Write | Assistant output |")

    assert lines[start + 2:start + 5] == [
        "| run-1 | 5000 (61.7%) | 1200 (14.8%) | 450 (5.6%) | 600 (7.4%) | 550 (6.8%) "
        "| 200 (2.5%) | 100 (1.2%) |",
        "| run-2 | 1000 (90.9%) | 0 (0%) | 0 (0%) | 0 (0%) | 100 (9.1%) | 0 (0%) | 0 (0%) |",
        "| All runs | 6000 (65.2%) | 1200 (13%) | 450 (4.9%) | 600 (6.5%) | 650 (7.1%) "
        "| 200 (2.2%) | 100 (1.1%) |"]


def test_a_directory_whose_runs_use_no_other_tool_has_no_column_for_one(capsys):
    assert ("| Run | Fixed base | The spec | Ranged reads | Whole reads | Grep/Glob "
            "| Assistant output |") in report(capsys, str(FIXTURES / "no-baseline"))


UNNAMED_RUN_2 = "| run-2 | 0 (0%) | 0 (0%) | 2 (100%) | 0 (0%) | 0 (0%) | 1100 (100%) |"
NAMED_RUN_2 = "| run-2 | 1 (50%) | 0 (0%) | 1 (50%) | 500 (45.5%) | 0 (0%) | 600 (54.5%) |"


@pytest.mark.parametrize("copy, text, row", [
    ("indented", "\n    `gamma` in an indented code block\n", UNNAMED_RUN_2),
    ("item", "\n- an item\n\n    naming `gamma`\n", NAMED_RUN_2),
    ("span-line", "\n```gamma``` runs everything.\n", NAMED_RUN_2),
    ("after-span-line", "\n```make test``` runs everything.\n\nsee `gamma` here\n",
     NAMED_RUN_2),
    ("item-span-line", "\n- ```gamma``` runs\n", NAMED_RUN_2),
    ("after-item-span-line", "\n- ```make test``` runs\n\n  see `gamma` here\n", NAMED_RUN_2),
    ("lazy-span-line", "\n- foo\n```make test``` runs\n\n    see `gamma` here\n", NAMED_RUN_2),
], ids=["an indented code block names nothing",
        "a list item's indented paragraph names what it backticks",
        "a line opening with a three-backtick span names what the span backticks",
        "a line opening with a three-backtick span opens no fence over the next paragraph",
        "an item opening with a three-backtick span names what the span backticks",
        "an item opening with a three-backtick span opens no fence over its next paragraph",
        "a lazy line opening with a three-backtick span keeps its list item open"])
def test_code_spans_are_read_as_commonmark_reads_them(tmp_path, capsys, copy, text, row):
    lines = report(capsys, str(spec_plus(tmp_path, copy, text)))

    assert diagnosis_row(lines, "run-2") == row


RUN_1 = ("| run-1 | 1 (20%) | 1 (20%) | 3 (60%) | 1400 (17.3%) | 1000 (12.3%) "
         "| 5700 (70.4%) |")


@pytest.mark.parametrize("copy, spans, run, row", [
    ("paths", "`repo` and `her.sh`", "run-1", RUN_1),
    ("whole", "`gamma`", "run-2", NAMED_RUN_2),
], ids=["a Read locates a path-like name its path is or ends in after a slash",
        "a Grep whose pattern is a name locates it"])
def test_calls_match_the_spec_s_names_by_the_naming_rules(tmp_path, capsys, copy, spans, run,
                                                           row):
    lines = report(capsys, str(spec_plus(tmp_path, copy, "\nAlso %s.\n" % spans)))

    assert diagnosis_row(lines, run) == row


# --- measure: refusals -----------------------------------------------------------------


def refused(capsys, directory, message):
    """measure on the good no-baseline fixture, then <directory>: exit 1,
    <message> its one stderr line, and no report."""
    assert measured(capsys, str(FIXTURES / "no-baseline"), directory) == (
        1, "", "lens-bench.py: %s\n" % message)


def broken(tmp_path, name, gone):
    """A copy of with-baseline, named <name>, with <gone> removed: its path."""
    path = copied(tmp_path, "with-baseline", name)
    target = path / gone
    if target.is_dir():
        shutil.rmtree(str(target))
    else:
        target.unlink()
    return path


def test_measure_refuses_a_directory_that_does_not_exist(tmp_path, capsys):
    refused(capsys, str(tmp_path / "nowhere"), "%s: no such directory" % (tmp_path / "nowhere"))


@pytest.mark.parametrize("name", ["lens", "spec.md"])
def test_measure_refuses_a_directory_missing_one_of_its_files(tmp_path, capsys, name):
    path = broken(tmp_path, "no-" + name, name)

    refused(capsys, str(path), "%s/%s: missing" % (path, name))


def test_measure_refuses_a_run_with_no_transcript(tmp_path, capsys):
    path = broken(tmp_path, "no-transcript", "run-2/transcript.jsonl")

    refused(capsys, str(path), "%s/run-2/transcript.jsonl: missing" % path)


def test_a_transcript_that_does_not_parse_is_refused_naming_it_after_the_rows_before_it(
        tmp_path, capsys):
    path = copied(tmp_path, "no-baseline")
    (path / "run-2" / "transcript.jsonl").write_text('{"type": "assistant"\n')

    status, out, err = measured(capsys, str(path))

    assert (status, err) == (1, "lens-bench.py: %s/run-2/transcript.jsonl: not a transcript\n"
                             % path)
    assert out.split("\n")[-3:] == ["|---|---|---|---|---|---|---|",
                                    "| run-1 | 2 | 300 | 1 0 | - | 3 | 5 5 1 |", ""]


# --- usage -----------------------------------------------------------------------------


@pytest.mark.parametrize("argv", [
    [],
    ["measure"],
    ["run", "implementability", "--definition", "HEAD", "--out", "x", "-n", "0"],
], ids=lambda argv: " ".join(argv) or "no verb")
def test_a_usage_error_prints_both_usage_lines_exits_2_and_creates_nothing(
        tmp_path, monkeypatch, capfd, argv):
    monkeypatch.chdir(tmp_path)

    status = lens_bench.main(argv, str(tmp_path))

    assert (status, *capfd.readouterr()) == (2, "", USAGE)
    assert list(tmp_path.iterdir()) == []


# --- run -------------------------------------------------------------------------------


class Checkout(NamedTuple):
    """The checkout every run test copies: its root, the snapshot commit (no
    lens definition) and the commit adding the definition."""
    root: Path
    snapshot: str
    definition: str


@pytest.fixture(scope="module")
def checkout(tmp_path_factory):
    """The Checkout, built once for the module: the snapshot commit, then the
    lens definition committed, the bench directory's fixture untracked."""
    root = tmp_path_factory.mktemp("lens-bench") / "repo"
    fixture = root / "scripts" / "dev" / "lens-bench" / "implementability"
    fixture.mkdir(parents=True)
    git_repo(root)
    (root / "README").write_text("snapshot\n")
    run_git(root, "add", "README")
    run_git(root, "commit", "-qm", "snapshot")
    snapshot = run_git(root, "rev-parse", "HEAD")
    (root / "agents").mkdir()
    (root / "agents" / "orch-lens-implementability.md").write_text(DEFINITION)
    run_git(root, "add", "agents")
    run_git(root, "commit", "-qm", "definition")
    (fixture / "spec.md").write_text("The `spec` body.\n")
    (fixture / "map.md").write_text("a.sh:1 the baseline\n")
    (fixture / "snapshot").write_text(snapshot[:7] + "\n")
    return Checkout(root, snapshot, run_git(root, "rev-parse", "HEAD"))


class Bench:
    """A tmp_path copy of the Checkout to run in: its root, its bench
    directory (the fixtures' parent), the snapshot and definition commits,
    the temp root TMPDIR names and the claude config directory a run's
    transcripts land under."""

    def __init__(self, tmp_path, template):
        self.root = tmp_path / "repo"
        shutil.copytree(str(template.root), str(self.root), symlinks=True)
        self.dev = self.root / "scripts" / "dev"
        self.fixture = self.dev / "lens-bench" / "implementability"
        self.snapshot, self.definition = template.snapshot, template.definition
        self.tmp = tmp_path / "tmp"
        self.tmp.mkdir()
        self.config = tmp_path / "config"
        self.outs = tmp_path / "outs"
        self.outs.mkdir()

    def worktrees(self):
        """How many worktrees the checkout has, its main one counted."""
        return len(run_git(self.root, "worktree", "list").split("\n"))

    def leftovers(self):
        """The run's temporary directories still under the temp root."""
        return sorted(path.name for path in self.tmp.iterdir())


@pytest.fixture
def bench(tmp_path, checkout, monkeypatch, claude_bin):
    """The Bench, TMPDIR and CLAUDE_CONFIG_DIR set to its own, a `claude`
    first on PATH."""
    made = Bench(tmp_path, checkout)
    monkeypatch.setenv("TMPDIR", str(made.tmp))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(made.config))
    monkeypatch.setenv("PATH", "%s%s%s" % (claude_bin, os.pathsep, os.environ["PATH"]))
    return made


# The refusal claude_runner passes on when the TERM of claude's process group
# is refused, formatted with the group's id.
REFUSED_TERM = "cannot TERM claude's process group %d: Operation not permitted"
# The made-up process group whose TERM the fake claude's refused call names.
REFUSED_GROUP = 4321


class FakeClaude:
    """The `claude -p` runner, standing in for the live one: it records each
    call's arguments, working directory and the commit checked out there,
    writes a map to the prompt's map path, leaves a lens-new transcript (and
    another agent's) under the config directory's projects/ and prints its
    session id. Its <fail>th call exits 3, its <term_refused>th raises the
    refusal of a TERM claude's process group did not take (REFUSED_TERM), as
    claude_runner passes it on, its <lost>th leaves no transcript, and with
    <only> it leaves one transcript whose meta names another agent."""

    def __init__(self, config, fail=0, term_refused=0, lost=0, only=False):
        self.config = config
        self.fail = fail
        self.term_refused = term_refused
        self.lost = lost
        self.only = only
        self.calls = []

    def __call__(self, argv, cwd, stdout):
        self.calls.append({"argv": argv, "cwd": cwd,
                           "head": run_git(Path(cwd), "rev-parse", "HEAD")})
        n = len(self.calls)
        if n == self.fail:
            return 3
        if n == self.term_refused:
            raise lens_bench._Failed(REFUSED_TERM % REFUSED_GROUP)
        Path(argv[2].split("\n")[4]).write_text("a.sh:1-3 found\n")
        session = "session-%d" % n
        if n != self.lost:
            sub = self.config / "projects" / "-fake" / session / "subagents"
            sub.mkdir(parents=True)
            (sub / ("agent-a%d.jsonl" % n)).write_text('{"type":"assistant","n":%d}\n' % n)
            (sub / ("agent-a%d.meta.json" % n)).write_text(
                '{"agentType":"%s"}\n' % ("other" if self.only else "lens-new"))
            if not self.only:
                (sub / "agent-other.jsonl").write_text('{"type":"assistant"}\n')
        stdout.write(b'{"session_id":"%s"}\n' % session.encode())
        return 0

    def arg_after(self, flag, call=0):
        """The argument after <flag> in call <call>."""
        argv = self.calls[call]["argv"]
        return argv[argv.index(flag) + 1]


def bench_run(bench, capfd, *argv, runner=None):
    """`run <argv>` in-process from the bench: (exit status, stdout,
    stderr)."""
    status = lens_bench.main(["run", *argv], str(bench.dev),
                             runner or FakeClaude(bench.config))
    out, err = capfd.readouterr()
    return status, out, err


def test_run_starts_claude_on_the_snapshot_and_collects_each_run_s_transcript_and_map_beside_what_it_records(
        bench, capfd):
    claude = FakeClaude(bench.config)
    out = bench.outs / "runs"

    assert bench_run(bench, capfd, "implementability", "--definition", bench.definition[:7],
                     "--out", str(out), "-n", "2", runner=claude) == (
        0, "", "run-1 of 2...\nrun-2 of 2...\n%s: 2 runs\n" % out)
    assert {name: (out / name).read_text() for name in ("lens", "revision", "model", "spec.md",
                                                         "map.md")} == {
        "lens": "implementability\n", "revision": bench.definition + "\n",
        "model": "claude-opus-5-5\n", "spec.md": "The `spec` body.\n",
        "map.md": "a.sh:1 the baseline\n"}
    assert sorted(path.name for path in out.glob("run-*")) == ["run-1", "run-2"]
    assert (out / "run-2" / "transcript.jsonl").read_text() == '{"type":"assistant","n":2}\n'
    assert (out / "run-1" / "map.md").read_text() == "a.sh:1-3 found\n"
    assert (bench.worktrees(), bench.leftovers()) == (1, [])

    prompt = claude.arg_after("-p").split("\n")
    call = claude.calls[0]
    assert (call["cwd"], call["head"]) == (prompt[3], bench.snapshot)
    assert claude.arg_after("--model") == "claude-opus-5-5"
    assert json.loads(claude.arg_after("--agents")) == {"lens-new": {
        "description": "The test lens.", "tools": ["Read", "Grep", "Glob", "Write"],
        "prompt": "# Test lens\n\nRead the spec.", "model": "claude-opus-5-5"}}
    assert prompt[0] == PROMPT_HEAD
    assert [Path(line).name for line in prompt[1:3] + prompt[4:]] == [
        "spec.md", "comments.md", "map-implementability.md", "settled.md",
        "lens-implementability.md"]
    assert len(prompt) == 7
    assert call["argv"][-6:] == ["--permission-mode", "acceptEdits", "--add-dir",
                                 str(Path(prompt[1]).parent), "--output-format", "json"]


def test_model_pins_another_model(bench, capfd):
    claude = FakeClaude(bench.config)
    out = bench.outs / "runs"

    assert bench_run(bench, capfd, "implementability", "--definition", bench.definition,
                     "--out", str(out), "-n", "1", "--model", "m-1", runner=claude)[0] == 0
    assert ((out / "model").read_text(), claude.arg_after("--model")) == ("m-1\n", "m-1")


def test_a_session_with_one_transcript_whose_meta_names_no_lens_new_takes_it(bench, capfd):
    out = bench.outs / "runs"

    assert bench_run(bench, capfd, "implementability", "--definition", bench.definition,
                     "--out", str(out), "-n", "1",
                     runner=FakeClaude(bench.config, only=True))[0] == 0
    assert (out / "run-1" / "transcript.jsonl").read_text() == '{"type":"assistant","n":1}\n'


@pytest.mark.parametrize("how, message", [
    ({"fail": 2}, "run-2: claude -p failed"),
    ({"lost": 2}, "run-2: no lens transcript for session session-2"),
    ({"term_refused": 2}, REFUSED_TERM % REFUSED_GROUP),
], ids=["a failed claude -p", "a missing transcript",
        "a refused TERM of claude's process group"])
def test_a_failing_run_stops_naming_it_keeping_the_runs_before_it(bench, capfd, how, message):
    claude = FakeClaude(bench.config, **how)
    out = bench.outs / "runs"

    assert bench_run(bench, capfd, "implementability", "--definition", bench.definition,
                     "--out", str(out), "-n", "3", runner=claude) == (
        1, "", "run-1 of 3...\nrun-2 of 3...\nlens-bench.py: %s\n" % message)
    assert sorted(path.name for path in out.glob("run-*")) == ["run-1"]
    assert len(claude.calls) == 2
    assert (bench.worktrees(), bench.leftovers()) == (1, [])


def run_refused(bench, capfd, message, *argv, out=None):
    """`run <argv> --out <out>` (a fresh output path when None) exits 1 with
    <message> its one stderr line, starting no claude, leaving no output
    directory it did not find, no worktree and no temporary directory."""
    existed = out is not None
    out = out or bench.outs / "out"
    claude = FakeClaude(bench.config)

    assert bench_run(bench, capfd, *argv, "--out", str(out), runner=claude) == (
        1, "", "lens-bench.py: %s\n" % message)
    assert claude.calls == []
    assert os.path.lexists(str(out)) == existed
    assert (bench.worktrees(), bench.leftovers()) == (1, [])


@pytest.mark.parametrize("lens", ["nosuch", "..", "a/b"])
def test_run_refuses_an_unknown_lens_or_one_whose_name_climbs_out(bench, capfd, lens):
    run_refused(bench, capfd, "%s: unknown lens, no fixture directory %s/lens-bench/%s"
                % (lens, bench.dev, lens), lens, "--definition", bench.definition)


@pytest.mark.parametrize("name", ["spec.md", "snapshot"])
def test_run_refuses_a_fixture_missing_its_spec_or_its_snapshot(bench, capfd, name):
    (bench.fixture / name).unlink()

    run_refused(bench, capfd, "%s/%s: missing" % (bench.fixture, name),
                "implementability", "--definition", bench.definition)


def test_run_refuses_a_revision_that_is_not_a_commit(bench, capfd):
    run_refused(bench, capfd, "nosuchrev: not a commit",
                "implementability", "--definition", "nosuchrev")


def test_run_refuses_a_revision_without_the_lens_s_definition(bench, capfd):
    run_refused(bench, capfd, "%s: no agents/orch-lens-implementability.md at that revision"
                % bench.snapshot, "implementability", "--definition", bench.snapshot)


def test_run_refuses_a_snapshot_that_is_not_a_commit(bench, capfd):
    (bench.fixture / "snapshot").write_text("nosuchsnap\n")

    run_refused(bench, capfd, "%s/snapshot: nosuchsnap is not a commit" % bench.fixture,
                "implementability", "--definition", bench.definition)


def test_run_refuses_an_output_directory_that_exists_leaving_it_empty(bench, capfd):
    out = bench.outs / "there"
    out.mkdir()

    run_refused(bench, capfd, "%s: already exists" % out,
                "implementability", "--definition", bench.definition, out=out)
    assert list(out.iterdir()) == []


def test_run_refuses_an_output_path_that_is_a_dangling_symlink(bench, capfd):
    out = bench.outs / "dangling"
    out.symlink_to(bench.outs / "nowhere")

    run_refused(bench, capfd, "%s: already exists" % out,
                "implementability", "--definition", bench.definition, out=out)


def test_run_refuses_when_claude_is_not_on_path(bench, capfd, tmp_path, monkeypatch):
    only_git = tmp_path / "only-git"
    only_git.mkdir()
    (only_git / "git").symlink_to(shutil.which("git"))
    monkeypatch.setenv("PATH", str(only_git))

    run_refused(bench, capfd, "claude: not on PATH",
                "implementability", "--definition", bench.definition)


def run_refused_outside_a_checkout(tmp_path, monkeypatch, capfd, path):
    """`run` from a fixture's bench directory under tmp_path/plain, with
    TMPDIR there, PATH <path> and GIT_CEILING_DIRECTORIES <tmp_path>, so no
    git checkout is around it, asserting it leaves no output directory and
    nothing in TMPDIR but the bench directory: (exit status, stdout,
    stderr)."""
    dev = tmp_path / "plain" / "dev"
    fixture = dev / "lens-bench" / "implementability"
    fixture.mkdir(parents=True)
    (fixture / "spec.md").write_text("The spec.\n")
    (fixture / "snapshot").write_text("HEAD\n")
    monkeypatch.setenv("TMPDIR", str(tmp_path / "plain"))
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    monkeypatch.setenv("PATH", path)
    out = tmp_path / "out"

    status = lens_bench.main(["run", "implementability", "--definition", "HEAD", "--out",
                              str(out)], str(dev), FakeClaude(tmp_path / "config"))
    stdout, err = capfd.readouterr()

    assert not out.exists()
    assert sorted(entry.name for entry in (tmp_path / "plain").iterdir()) == ["dev"]
    return status, stdout, err


def test_run_refuses_a_bench_directory_in_no_git_checkout(tmp_path, monkeypatch, capfd,
                                                          claude_bin):
    status, stdout, err = run_refused_outside_a_checkout(
        tmp_path, monkeypatch, capfd, "%s%s%s" % (claude_bin, os.pathsep, os.environ["PATH"]))

    # git's own refusal comes first, passed through unchanged.
    assert (status, stdout, err.split("\n")[-2:]) == (
        1, "", ["lens-bench.py: %s: not in a git repo" % (tmp_path / "plain" / "dev"), ""])
    assert err.startswith("fatal: ")


def test_run_refuses_once_naming_the_reason_when_git_is_not_on_path(
        tmp_path, monkeypatch, capfd, claude_bin):
    assert run_refused_outside_a_checkout(tmp_path, monkeypatch, capfd, str(claude_bin)) == (
        1, "", "lens-bench.py: git could not be started (No such file or directory)"
        " - install git and put it on PATH\n")


def test_run_refuses_once_naming_a_shim_s_first_line_when_its_git_exits_127(
        tmp_path, monkeypatch, capfd, claude_bin):
    (claude_bin / "git").write_text(
        "#!/bin/sh\necho 'shim: broken' >&2\necho 'more detail' >&2\nexit 127\n")
    (claude_bin / "git").chmod(0o755)

    assert run_refused_outside_a_checkout(tmp_path, monkeypatch, capfd, str(claude_bin)) == (
        1, "", "lens-bench.py: git could not be started (shim: broken)"
        " - install git and put it on PATH\n")


def test_a_definition_git_cannot_show_stops_run_with_git_s_stderr_and_status(
        bench, capfd, monkeypatch):
    monkeypatch.setattr(Git, "show",
                        lambda *_: GitFailure(128, "fatal: bad object\n  hint: kept\n"))

    assert bench_run(bench, capfd, "implementability", "--definition", bench.definition,
                     "--out", str(bench.outs / "runs")) == (
        128, "", "fatal: bad object\n  hint: kept\n")


def test_a_worktree_that_cannot_be_added_stops_run_leaving_no_temp_or_output_directory(
        bench, capfd, monkeypatch):
    monkeypatch.setattr(Git, "worktree_add_detached",
                        lambda *_: GitFailure(128, "fatal: refused\n"))
    claude = FakeClaude(bench.config)
    out = bench.outs / "runs"

    assert bench_run(bench, capfd, "implementability", "--definition", bench.definition,
                     "--out", str(out), runner=claude) == (
        1, "", "fatal: refused\nlens-bench.py: %s: cannot check out the snapshot in a"
        " worktree\n" % bench.snapshot)
    assert (claude.calls, out.exists(), bench.worktrees(), bench.leftovers()) == (
        [], False, 1, [])


# The two gits of the runs collection, each by its operation on the git
# adapter and the first arguments git gets.
COLLECTION_GITS = {"worktree_add_detached": ["git", "worktree", "add"], "show": ["git", "show"]}


class GitStarts:
    """The runs collection's gits a run started: <gits>, a (operation, real
    Popen) pair for each in order; <withheld>, the stops blocked or ignored
    as each started; and <stops>, by operation, the signal raised for real as
    that git's start ends, before it returns."""

    def __init__(self):
        self.gits = []
        self.withheld = []
        self.stops = {}

    def ended(self):
        """Each git's operation and returncode, None when it was not waited
        for."""
        return [(operation, git.returncode) for operation, git in self.gits]


@pytest.fixture
def git_starts(monkeypatch):
    """The GitStarts, a stand-in for the process class keeping each of those
    gits in it and starting every other child untouched. A git still running
    after the test is killed: it alone, as its process group is the test's
    own."""
    made = GitStarts()

    class Started(subprocess.Popen):
        def __init__(self, args, **kwargs):
            operation = next((name for name, head in COLLECTION_GITS.items()
                              if args[:len(head)] == head), None)
            if operation is None:
                super().__init__(args, **kwargs)
                return
            blocked = signal.pthread_sigmask(signal.SIG_BLOCK, ())
            made.withheld += [signum for signum in STOPS if signum in blocked
                              or signal.getsignal(signum) == signal.SIG_IGN]
            super().__init__(args, **kwargs)
            made.gits.append((operation, self))
            if operation in made.stops:
                signal.raise_signal(made.stops[operation])

    monkeypatch.setattr(subprocess, "Popen", Started)
    yield made
    stop(*(git for _, git in made.gits))


def assert_stopped_before_claude(bench, capfd):
    """A `run` a stop ends before the runs collection's gits are done: it
    exits 130 printing nothing, claude never started, and leaves no output
    directory, worktree or temporary directory."""
    claude = FakeClaude(bench.config)
    out = bench.outs / "runs"

    assert bench_run(bench, capfd, "implementability", "--definition", bench.definition,
                     "--out", str(out), runner=claude) == (130, "", "")
    assert (claude.calls, out.exists(), bench.worktrees(), bench.leftovers()) == (
        [], False, 1, [])


@SIGNALS
@pytest.mark.parametrize("operation, ended", [
    ("worktree_add_detached", [("worktree_add_detached", 0)]),
    ("show", [("worktree_add_detached", 0), ("show", 0)]),
], ids=list(COLLECTION_GITS))
def test_a_stop_inside_the_start_of_a_git_waits_for_it_and_exits_130_before_the_next_step(
        bench, capfd, git_starts, operation, ended, signum):
    git_starts.stops[operation] = signum

    assert_stopped_before_claude(bench, capfd)

    assert (git_starts.ended(), git_starts.withheld) == (ended, [])


@SIGNALS
@pytest.mark.parametrize("operation", list(COLLECTION_GITS))
def test_a_stop_while_a_git_fails_exits_130_and_prints_no_git_error(
        bench, capfd, monkeypatch, operation, signum):
    def stopped_and_failed(*_):
        signal.raise_signal(signum)
        return GitFailure(128, "fatal: stopped\n")

    monkeypatch.setattr(Git, operation, stopped_and_failed)

    assert_stopped_before_claude(bench, capfd)


@SIGNALS
def test_a_stop_as_the_temporary_directory_is_made_leaves_none_behind(
        bench, capfd, monkeypatch, signum):
    real = tempfile.mkdtemp
    made = []

    def made_then_stopped(*args, **kwargs):
        made.append(real(*args, **kwargs))
        signal.raise_signal(signum)
        return made[-1]

    monkeypatch.setattr(tempfile, "mkdtemp", made_then_stopped)

    assert_stopped_before_claude(bench, capfd)

    assert len(made) == 1


# --- claude_runner ---------------------------------------------------------------------

# A claude that starts a long sleep in its process group, writes the sleep's
# pid to the file its first argument names and waits for it.
GROUP_CLAUDE = 'sleep 300 & echo $! >"$1"; wait'


class StopWakeup:
    """A scripted Wakeup whose first wait, once claude's process group is up
    (its sleep's pid written to <pid_file>), reports an INT with claude still
    running, as the real one does when a stop byte is already in its pipe.
    Each later wait, the runner's as it stops claude, waits for claude and
    reads no stop. It keeps the child it waited on."""

    def __init__(self, pid_file):
        self.pid_file = pid_file
        self.child = None

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        pass

    def wait(self, child):
        if self.child is not None:
            return frozenset(), child.wait()
        self.child = child
        assert until(lambda: self.pid_file.read_text().endswith("\n"), 20)
        return frozenset({signal.SIGINT}), None


@pytest.fixture
def run_handlers():
    """The run's INT and TERM handler in place, as during `run`; the previous
    handlers put back afterwards."""
    with stops_set_to(lens_bench._on_signal):
        yield


def run_claude(tmp_path, *argv, wakeup=Wakeup):
    """claude_runner on <argv> in tmp_path, its stdout dropped."""
    return lens_bench.claude_runner(list(argv), str(tmp_path), subprocess.DEVNULL, wakeup=wakeup)


def stopped_claude(tmp_path, script):
    """claude_runner on a claude running <script>, its wait a StopWakeup:
    (the returncode of the claude it started, None when it was not waited
    for, and its sleep's pid) once it raised _Signalled."""
    pid_file = tmp_path / "sleep.pid"
    pid_file.touch()
    wakeup = StopWakeup(pid_file)
    try:
        with pytest.raises(lens_bench._Signalled):
            run_claude(tmp_path, "sh", "-c", script, "sh", str(pid_file), wakeup=lambda: wakeup)
        return wakeup.child.returncode, int(pid_file.read_text())
    finally:
        if wakeup.child is not None:
            stop(wakeup.child, group=True)


def test_a_stop_its_wait_reads_raises_signalled_with_claude_s_group_termed_and_waited_for(
        tmp_path, run_handlers):
    returncode, sleep = stopped_claude(tmp_path, GROUP_CLAUDE)

    assert returncode == -signal.SIGTERM
    assert until(lambda: not alive(sleep))


@pytest.mark.parametrize("argv, status", [
    (["sh", "-c", "exit 3"], 3),
    (["sh", "-c", "kill -INT $$"], 130),
    (["sh", "-c", "kill -TERM $$"], 143),
    (["no-such-claude-command"], 127),
], ids=["exit", "INT", "TERM", "cannot-start"])
def test_with_no_stop_claude_runner_returns_claude_s_shell_style_exit_status(
        tmp_path, run_handlers, argv, status):
    assert run_claude(tmp_path, *argv) == status


class Starts:
    """The claudes claude_runner started, real Popens in order, and <then>,
    what runs as each start ends, before it returns or raises."""

    def __init__(self):
        self.claudes = []
        self.then = lambda: None


@pytest.fixture
def starts(monkeypatch):
    """The Starts, a stand-in for the process class keeping each claude in
    it. Each one's process group is killed after the test."""
    made = Starts()

    class Started(subprocess.Popen):
        def __init__(self, *args, **kwargs):
            try:
                super().__init__(*args, **kwargs)
                made.claudes.append(self)
            finally:
                made.then()

    monkeypatch.setattr(subprocess, "Popen", Started)
    yield made
    stop(*made.claudes, group=True)


@SIGNALS
def test_a_stop_inside_the_start_of_claude_terms_it_waits_for_it_and_raises_signalled(
        tmp_path, run_handlers, starts, signum):
    starts.then = lambda: signal.raise_signal(signum)

    with pytest.raises(lens_bench._Signalled):
        run_claude(tmp_path, "sleep", "300")

    [claude] = starts.claudes
    assert (claude.returncode, alive(claude.pid)) == (-signal.SIGTERM, False)


@pytest.fixture
def terms(monkeypatch):
    """The TERMs of claude's process group, a stand-in for os.killpg: the
    (group, signal) of each call, in <sent>. Each call runs the next of
    <steps> in place of the real one, and the real one once they run out."""
    made = SimpleNamespace(sent=[], steps=[])

    def killpg(group, signum):
        made.sent.append((group, signum))
        if made.steps:
            made.steps.pop(0)()
        else:
            REAL_KILLPG(group, signum)

    monkeypatch.setattr(os, "killpg", killpg)
    return made


def raise_term():
    signal.raise_signal(signal.SIGTERM)


def refuse():
    raise PermissionError(errno.EPERM, os.strerror(errno.EPERM))


def raise_term_and_refuse():
    raise_term()
    refuse()


class StoppedAfterWait(Wakeup):
    """The real Wakeup, a real TERM raised once a wait has read claude's
    end."""

    def wait(self, child):
        read = super().wait(child)
        raise_term()
        return read


def test_a_stop_once_the_wait_has_read_claude_s_end_raises_signalled_and_sends_no_term(
        tmp_path, run_handlers, starts, terms):
    with pytest.raises(lens_bench._Signalled):
        run_claude(tmp_path, "sh", "-c", "exit 3", wakeup=StoppedAfterWait)

    assert (starts.claudes[0].returncode, terms.sent) == (3, [])


def test_a_stop_during_a_start_that_fails_raises_signalled(tmp_path, run_handlers, starts, terms):
    starts.then = raise_term

    with pytest.raises(lens_bench._Signalled):
        run_claude(tmp_path, "no-such-claude-command")

    assert (starts.claudes, terms.sent) == ([], [])


def test_a_second_stop_while_claude_is_stopped_terms_its_group_again(
        tmp_path, run_handlers, starts, terms):
    # The first TERM never reaches claude, so only the second one ends it.
    starts.then = raise_term
    terms.steps = [raise_term]

    with pytest.raises(lens_bench._Signalled):
        run_claude(tmp_path, "sleep", "300")

    [claude] = starts.claudes
    assert (claude.returncode, terms.sent) == (
        -signal.SIGTERM, [(claude.pid, signal.SIGTERM)] * 2)


@pytest.mark.parametrize("steps", [
    [refuse],
    [raise_term, refuse],
    [raise_term_and_refuse],
], ids=["first", "second", "stop-in-the-pipe"])
def test_a_refused_term_passes_its_refusal_on_with_claude_not_waited_for(
        tmp_path, run_handlers, starts, terms, steps):
    starts.then = raise_term
    terms.steps = list(steps)

    with pytest.raises(lens_bench._Failed) as failure:
        run_claude(tmp_path, "sleep", "300")

    [claude] = starts.claudes
    assert (str(failure.value), claude.returncode) == (REFUSED_TERM % claude.pid, None)
    assert len(terms.sent) == len(steps)


class Broken(Exception):
    """What a test's wait raises that is not a stop."""


class BrokenOnce(Wakeup):
    """The real Wakeup, its first wait raising Broken."""

    broken = False

    def wait(self, child):
        if not self.broken:
            self.broken = True
            raise Broken()
        return super().wait(child)


def test_another_exception_out_of_the_wait_passes_on_once_claude_is_termed_and_waited_for(
        tmp_path, run_handlers, starts, terms):
    with pytest.raises(Broken):
        run_claude(tmp_path, "sleep", "300", wakeup=BrokenOnce)

    [claude] = starts.claudes
    assert (claude.returncode, terms.sent) == (-signal.SIGTERM, [(claude.pid, signal.SIGTERM)])


def test_a_stop_between_installing_the_do_nothing_handlers_stops_claude(
        tmp_path, run_handlers, starts, monkeypatch):
    stop_raised_once_set(monkeypatch, do_nothing, OTHER_STOP.get)

    with pytest.raises(lens_bench._Signalled):
        run_claude(tmp_path, "sleep", "300")

    assert [claude.returncode for claude in starts.claudes] == [-signal.SIGTERM]


def test_a_stop_between_restoring_the_run_s_handlers_raises_signalled_with_claude_ended(
        tmp_path, run_handlers, starts, monkeypatch):
    stop_raised_once_set(monkeypatch, lens_bench._on_signal, lambda signum: signum)

    with pytest.raises(lens_bench._Signalled):
        run_claude(tmp_path, "sh", "-c", "exit 3")

    assert [claude.returncode for claude in starts.claudes] == [3]


def test_the_run_s_handlers_are_back_after_claude_runner_returns(tmp_path, run_handlers):
    run_claude(tmp_path, "true")

    assert [signal.getsignal(signum) for signum in STOPS] == [lens_bench._on_signal] * 2


def test_the_run_s_handlers_are_back_after_claude_runner_raises(tmp_path, run_handlers, starts):
    starts.then = raise_term

    with pytest.raises(lens_bench._Signalled):
        run_claude(tmp_path, "sleep", "300")

    assert [signal.getsignal(signum) for signum in STOPS] == [lens_bench._on_signal] * 2


# --- end to end ------------------------------------------------------------------------

# The fake claude the end-to-end runs put on PATH: its first call leaves a
# lens-new transcript and prints its session id; its second writes its pid
# to $FAKE_CLAUDE_PID and execs a long sleep.
HANGING_CLAUDE = """#!/bin/sh
calls=$(($(cat "$FAKE_CLAUDE_CALLS" 2>/dev/null || echo 0) + 1))
echo "$calls" >"$FAKE_CLAUDE_CALLS"
if [ "$calls" -ge 2 ]; then
  echo "$$" >"$FAKE_CLAUDE_PID"
  exec sleep 300
fi
sub="$CLAUDE_CONFIG_DIR/projects/-fake/session-1/subagents"
mkdir -p "$sub"
echo '{"type":"assistant"}' >"$sub/agent-a1.jsonl"
echo '{"agentType":"lens-new"}' >"$sub/agent-a1.meta.json"
echo '{"session_id":"session-1"}'
"""


def checkout_copy(tmp_path, template):
    """The Bench, with the entry copied into its scripts/dev and its
    scripts/orch_py a link to this tree's, a fake claude that hangs on its
    second call first on PATH: (the bench, the environment to run the entry
    in, which writes no bytecode through the link, the fake's pid file)."""
    made = Bench(tmp_path, template)
    shutil.copy2(str(ENTRY), str(made.dev / "lens-bench.py"))
    (made.root / "scripts" / "orch_py").symlink_to(SCRIPTS / "orch_py")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "claude").write_text(HANGING_CLAUDE)
    (bin_dir / "claude").chmod(0o755)
    pid_file = tmp_path / "claude.pid"
    env = dict(os.environ, TMPDIR=str(made.tmp), CLAUDE_CONFIG_DIR=str(made.config),
               FAKE_CLAUDE_CALLS=str(tmp_path / "claude.calls"), FAKE_CLAUDE_PID=str(pid_file),
               PYTHONDONTWRITEBYTECODE="1",
               PATH="%s%s%s" % (bin_dir, os.pathsep, os.environ["PATH"]))
    return made, env, pid_file


def test_a_signal_mid_run_stops_claude_keeps_the_finished_runs_and_exits_130(
        tmp_path, checkout):
    made, env, pid_file = checkout_copy(tmp_path, checkout)
    out = made.outs / "runs"
    process = subprocess.Popen(
        [sys.executable, str(made.dev / "lens-bench.py"), "run", "implementability",
         "--definition", made.definition, "--out", str(out), "-n", "3"],
        env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        assert until(lambda: pid_file.is_file() and pid_file.read_text().endswith("\n"), 20)
        claude = int(pid_file.read_text())

        process.send_signal(signal.SIGTERM)

        assert process.wait(20) == 130
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
    assert not alive(claude)
    assert sorted(path.name for path in out.glob("run-*")) == ["run-1"]
    assert (made.worktrees(), made.leftovers()) == (1, [])


def test_the_entry_measures_a_copied_directory(tmp_path):
    copied(tmp_path, "with-baseline")

    measured_run = subprocess.run([sys.executable, str(ENTRY), "measure", "with-baseline"],
                                  cwd=str(tmp_path), stdin=subprocess.DEVNULL,
                                  capture_output=True)

    out = measured_run.stdout.decode()
    assert (measured_run.returncode, measured_run.stderr) == (0, b"")
    assert out.startswith("## with-baseline\n")
    assert "| run-1 | 3 | 3468 | 2 2 0 | 3 2 | 11 | 18 2 7 4 11 | 3/5 |" in out
    assert "| Coverage | 1.7/5 | 2/5 | 0/5 | 3/5 |" in out
