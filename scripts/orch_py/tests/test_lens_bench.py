"""The lens benchmark, orch.lens_bench, the port of the bash lens bench:
`measure` run in-process on the hand-built output directories in lens_bench/
(and tmp_path copies of them with a file changed), `run` in-process with a fake
`claude` runner against a tmp_path git checkout, `claude_runner` in-process
on real children with a scripted Wakeup, `_stop` in-process on a real child in
a session of its own with os.killpg made to find the group gone or refuse the
TERM, and `measure` and `run` end to end through scripts/dev/lens-bench.py from
a tmp_path copy of the checkout. Every case of the bash lens bench's suite
carries over, and every golden report in lens_bench/ is the output the deleted
bash lens bench gave on its directory.
Each `measure` and `run` test asserts only what a run leaves: its stdout,
stderr and exit status, the output directory, the worktree list, the
temporary directory, and the INT and TERM handlers left in place after it - or
the stop handler's raise that `run` passes on. The one exception is the probe
at cleanup's start: the test of a stop raised as the leave ignores the first
signal also asserts the INT and TERM handlers and the blocked set as each
scratch cleanup starts, while the run is still in progress. Each `claude_runner` and `_stop`
test asserts only what claude's run or its stop leaves: its exit status or
returncode, its process group's sleep gone, or the refused TERM's raised
message."""
from __future__ import annotations

import errno
import io
import json
import os
import shutil
import signal
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple

import pytest

from conftest import (OTHER_STOP, STOPS, Interrupted, alive, git_repo, gone_after_check,
                      raise_interrupted, run_git, stop, stop_raised_once_set, stops_set_to,
                      unreadable, until)
from orch import lens_bench
from orch.git import Git, GitFailure

FIXTURES = Path(__file__).resolve().parent / "lens_bench"
SCRIPTS = Path(__file__).resolve().parents[2]
ENTRY = SCRIPTS / "dev" / "lens-bench.py"
DIRECTORIES = ("diagnosis", "no-baseline", "tie", "with-baseline")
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


def golden(name):
    """The golden report <name>.report.md: the deleted bash lens bench's
    stdout on it."""
    return (FIXTURES / (name + ".report.md")).read_text()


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


# --- measure: the golden reports -------------------------------------------------------


@pytest.mark.parametrize("name", DIRECTORIES)
def test_measure_prints_each_directory_s_golden_report(name, monkeypatch, capsys):
    monkeypatch.chdir(FIXTURES)

    assert measured(capsys, name) == (0, golden(name), "")


def test_two_directories_report_with_baseline_then_no_baseline_as_the_golden_report(
        monkeypatch, capsys):
    monkeypatch.chdir(FIXTURES)

    assert measured(capsys, "with-baseline", "no-baseline") == (
        0, golden("with-baseline-then-no-baseline"), "")


# --- measure: per-run rows, coverage and the summary -----------------------------------


def test_each_run_gets_a_row_a_split_message_counting_as_one_turn_and_no_row_for_a_missing_run(
        capsys):
    lines = report(capsys, str(FIXTURES / "with-baseline"))

    assert lines[:3] == ["## %s" % (FIXTURES / "with-baseline"), "",
                         "Lens implementability, revision "
                         "0123456789abcdef0123456789abcdef01234567, model claude-opus-5-5"]
    assert [line for line in lines if line.startswith("| run-") and "/5 |" in line] == [
        "| run-1 | 3 | 3468 | 2 2 0 | 3 2 | 11 | 18 2 7 4 11 | 3/5 |",
        "| run-2 | 2 | 300 | 1 0 | - | 3 | 5 5 1 | 2/5 |",
        "| run-3 | 1 | 2000 | 0 | - | - | - | 0/5 |"]


def test_coverage_counts_each_baseline_line_s_first_location_by_the_overlap_rule(capsys):
    # with-baseline/map.md: a.sh:10 (old format), a.sh:20-30, a.sh:40-45,
    # b.sh:5-8, and c.sh:100 followed by an ignored c.sh:200. run-1 merges
    # a.sh:10 and a.sh:20-30, splits a.sh:40-45, has b.sh's range in d.sh and
    # overlaps only c.sh:200; run-2 misses a.sh:10 by a line, meets b.sh:5-8
    # at one line and gives c.sh:100 as c.sh:100-100; run-3 has no map.
    lines = report(capsys, str(FIXTURES / "with-baseline"))

    assert "Baseline map: 5 locations" in lines
    assert [line.rsplit(" | ", 2)[-2:] for line in lines if line.endswith("/5 |")][:3] == [
        ["18 2 7 4 11", "3/5 |"], ["5 5 1", "2/5 |"], ["-", "0/5 |"]]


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


def test_a_cell_s_rounded_whole_prints_as_the_double_jq_floors_to(tmp_path, capsys):
    # run-2's two turns each read 2^60 input tokens: their sum, 2^61, is a
    # double whose shortest digits jq prints, never the int's exact ones.
    path = copied(tmp_path)
    transcript = path / "run-2" / "transcript.jsonl"
    transcript.write_text(transcript.read_text().replace(
        '"input_tokens":500', '"input_tokens":1152921504606846976').replace(
        '"input_tokens":600', '"input_tokens":1152921504606846976'))

    assert diagnosis_row(report(capsys, str(path)), "run-2") == (
        "| run-2 | 0 (0%) | 0 (0%) | 2 (100%) | 0 (0%) | 0 (0%) | 2305843009213694000 (100%) |")


def test_a_directory_whose_runs_use_no_other_tool_has_no_column_for_one(capsys):
    assert ("| Run | Fixed base | The spec | Ranged reads | Whole reads | Grep/Glob "
            "| Assistant output |") in report(capsys, str(FIXTURES / "no-baseline"))


UNNAMED_RUN_2 = "| run-2 | 0 (0%) | 0 (0%) | 2 (100%) | 0 (0%) | 0 (0%) | 1100 (100%) |"
NAMED_RUN_2 = "| run-2 | 1 (50%) | 0 (0%) | 1 (50%) | 500 (45.5%) | 0 (0%) | 600 (54.5%) |"


@pytest.mark.parametrize("copy, text, row", [
    # ``x `gamma` y`` is one name, x `gamma` y, which run-2's Grep for gamma
    # does not hold.
    ("spans", "\nAlso ``x `gamma` y``.\n", UNNAMED_RUN_2),
    ("indented", "\n    `gamma` in an indented code block\n", UNNAMED_RUN_2),
    ("item", "\n- an item\n\n    naming `gamma`\n", NAMED_RUN_2),
    # A line opening with #c is no heading: the span the line before opens
    # closes on it, `b #c`, and the backtick after gamma is literal.
    ("hash", "\na `b\n#c` gamma ` d\n", UNNAMED_RUN_2),
    ("item-fence", "\n- an item\n  - a sub-item\n    ```\n    gamma\n    ```\n", UNNAMED_RUN_2),
], ids=["a double-backtick span is one name", "an indented code block names nothing",
        "a list item's indented paragraph names what it backticks",
        "a line opening with # and no space continues the paragraph",
        "a fenced code block in a list item names nothing"])
def test_code_spans_are_read_as_commonmark_reads_them(tmp_path, capsys, copy, text, row):
    lines = report(capsys, str(spec_plus(tmp_path, copy, text)))

    assert diagnosis_row(lines, "run-2") == row


RUN_1 = ("| run-1 | 1 (20%) | 1 (20%) | 3 (60%) | 1400 (17.3%) | 1000 (12.3%) "
         "| 5700 (70.4%) |")


@pytest.mark.parametrize("copy, spans, run, row", [
    # `d` and `-` are in every path the runs read, /d/repo/other.sh; `j` and
    # `@@` are no code.
    ("short", "`d`, `-`, `j` and `@@`", "run-1", RUN_1),
    # `repo` is a directory of other.sh's path, not a path; `her.sh` ends that
    # path but not after a /.
    ("paths", "`repo` and `her.sh`", "run-1", RUN_1),
    ("part", "`gam`", "run-2", UNNAMED_RUN_2),
    ("whole", "`gamma`", "run-2", NAMED_RUN_2),
], ids=["a name shorter than 3 or with no word character locates nothing",
        "a Read locates a path-like name its path is or ends in after a slash",
        "a Grep locates a name only as a whole token",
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


@pytest.mark.parametrize("name", ["lens", "revision", "model", "spec.md"])
def test_measure_refuses_a_directory_missing_one_of_its_files(tmp_path, capsys, name):
    path = broken(tmp_path, "no-" + name, name)

    refused(capsys, str(path), "%s/%s: missing" % (path, name))


def test_measure_refuses_a_run_with_no_transcript(tmp_path, capsys):
    path = broken(tmp_path, "no-transcript", "run-2/transcript.jsonl")

    refused(capsys, str(path), "%s/run-2/transcript.jsonl: missing" % path)


@pytest.mark.parametrize("slashes", ["/", "//"])
def test_a_directory_given_with_trailing_slashes_is_named_without_them(tmp_path, capsys,
                                                                       slashes):
    path = broken(tmp_path, "no-lens", "lens")

    refused(capsys, str(path) + slashes, "%s/lens: missing" % path)


def test_a_directory_given_with_a_trailing_slash_names_its_missing_transcript_once_slashed(
        tmp_path, capsys):
    path = broken(tmp_path, "no-transcript", "run-2/transcript.jsonl")

    refused(capsys, str(path) + "/", "%s/run-2/transcript.jsonl: missing" % path)


def test_a_transcript_that_does_not_parse_is_refused_naming_it_after_the_rows_before_it(
        tmp_path, capsys):
    path = copied(tmp_path, "no-baseline")
    (path / "run-2" / "transcript.jsonl").write_text('{"type": "assistant"\n')

    status, out, err = measured(capsys, str(path))

    assert (status, err) == (1, "lens-bench.py: %s/run-2/transcript.jsonl: not a transcript\n"
                             % path)
    assert out.split("\n")[-3:] == ["|---|---|---|---|---|---|---|",
                                    "| run-1 | 2 | 300 | 1 0 | - | 3 | 5 5 1 |", ""]


def refused_in_report(capsys, directory, message):
    """measure on <directory>: exit 1 and <message> its one stderr line,
    refused as its report is written."""
    status, _, err = measured(capsys, directory)
    assert (status, err) == (1, "lens-bench.py: %s\n" % message)


@pytest.mark.parametrize("name", ["lens", "revision", "model", "spec.md", "map.md",
                                  "run-1/map.md"])
def test_measure_refuses_a_file_it_cannot_read(tmp_path, capsys, monkeypatch, name):
    path = copied(tmp_path, "with-baseline")
    unreadable(monkeypatch, "%s/%s" % (path, name))

    refused_in_report(capsys, str(path), "could not read %s/%s" % (path, name))


@pytest.mark.parametrize("name", ["lens", "map.md"])
def test_measure_refuses_a_file_gone_after_its_check(tmp_path, capsys, monkeypatch, name):
    path = copied(tmp_path, "with-baseline")
    (path / name).unlink()
    gone_after_check(monkeypatch, "%s/%s" % (path, name))

    refused_in_report(capsys, str(path), "could not read %s/%s" % (path, name))


# --- usage -----------------------------------------------------------------------------


@pytest.mark.parametrize("argv", [
    [], ["bogus"], ["seed", "implementability"], ["measure"], ["measure", "-x"],
    ["measure", str(FIXTURES / "tie"), "-"],
    ["run"], ["run", "implementability"], ["run", "implementability", "--definition", "HEAD"],
    ["run", "implementability", "--out", "x"],
    ["run", "--definition", "HEAD", "--out", "x"],
    ["run", "implementability", "--definition", "HEAD", "--out", "x", "-n"],
    ["run", "implementability", "--definition", "HEAD", "--out", "x", "-n", ""],
    ["run", "implementability", "--definition", "HEAD", "--out", "x", "-n", "0"],
    ["run", "implementability", "--definition", "HEAD", "--out", "x", "-n", "05"],
    ["run", "implementability", "--definition", "HEAD", "--out", "x", "-n", "two"],
    ["run", "implementability", "--definition", "HEAD", "--out", "x", "--model"],
    ["run", "implementability", "--definition", "HEAD", "--out", "x", "--model", ""],
    ["run", "implementability", "--definition", "HEAD", "--out", "x", "--bogus"],
    ["run", "implementability", "extra", "--definition", "HEAD", "--out", "x"],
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
    session id. Its <fail>th call exits 3, its <refused>th raises the
    refusal of a TERM claude's process group did not take (REFUSED_TERM), as
    claude_runner passes it on, its <lost>th leaves no transcript, and with
    <only> it leaves one transcript whose meta names another agent. With <numeric> its session id is the call's number, a JSON
    number, not session-<n>."""

    def __init__(self, config, fail=0, refused=0, lost=0, only=False, numeric=False):
        self.config = config
        self.fail = fail
        self.refused = refused
        self.lost = lost
        self.only = only
        self.numeric = numeric
        self.calls = []

    def __call__(self, argv, cwd, stdout):
        self.calls.append({"argv": argv, "cwd": cwd,
                           "head": run_git(Path(cwd), "rev-parse", "HEAD")})
        n = len(self.calls)
        if n == self.fail:
            return 3
        if n == self.refused:
            raise lens_bench._Failed(REFUSED_TERM % REFUSED_GROUP)
        Path(argv[2].split("\n")[4]).write_text("a.sh:1-3 found\n")
        session = ("%d" if self.numeric else "session-%d") % n
        if n != self.lost:
            sub = self.config / "projects" / "-fake" / session / "subagents"
            sub.mkdir(parents=True)
            (sub / ("agent-a%d.jsonl" % n)).write_text('{"type":"assistant","n":%d}\n' % n)
            (sub / ("agent-a%d.meta.json" % n)).write_text(
                '{"agentType":"%s"}\n' % ("other" if self.only else "lens-new"))
            if not self.only:
                (sub / "agent-other.jsonl").write_text('{"type":"assistant"}\n')
        stdout.write(b'{"session_id":%s}\n' % (session if self.numeric else '"%s"' % session)
                     .encode())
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


def test_run_collects_each_run_s_transcript_and_map_beside_what_it_records(bench, capfd):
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


def test_run_starts_claude_from_the_snapshot_worktree_with_the_definition_as_lens_new(
        bench, capfd):
    claude = FakeClaude(bench.config)

    assert bench_run(bench, capfd, "implementability", "--definition", bench.definition,
                     "--out", str(bench.outs / "runs"), "-n", "1", runner=claude)[0] == 0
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


def test_a_numeric_session_id_finds_its_transcript_under_jq_s_digits(bench, capfd):
    out = bench.outs / "runs"

    assert bench_run(bench, capfd, "implementability", "--definition", bench.definition,
                     "--out", str(out), "-n", "1",
                     runner=FakeClaude(bench.config, numeric=True))[0] == 0
    assert (out / "run-1" / "transcript.jsonl").read_text() == '{"type":"assistant","n":1}\n'


@pytest.mark.parametrize("how, message", [
    ({"fail": 2}, "run-2: claude -p failed"),
    ({"lost": 2}, "run-2: no lens transcript for session session-2"),
    ({"lost": 2, "numeric": True}, "run-2: no lens transcript for session 2"),
    ({"refused": 2}, REFUSED_TERM % REFUSED_GROUP),
], ids=["a failed claude -p", "a missing transcript", "a missing numeric session's transcript",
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


def lens_meta(bench):
    """The meta file FakeClaude's first call leaves beside its lens-new
    transcript."""
    return bench.config / "projects" / "-fake" / "session-1" / "subagents" / "agent-a1.meta.json"


def meta_refused(bench, capfd, claude):
    """`run -n 1` with <claude> exits 1 refusing the lens transcript's meta
    as unreadable, collecting no run."""
    out = bench.outs / "runs"

    assert bench_run(bench, capfd, "implementability", "--definition", bench.definition,
                     "--out", str(out), "-n", "1", runner=claude) == (
        1, "", "run-1 of 1...\nlens-bench.py: could not read %s\n" % lens_meta(bench))
    assert list(out.glob("run-*")) == []


def test_run_refuses_a_transcript_meta_it_cannot_read(bench, capfd, monkeypatch):
    unreadable(monkeypatch, str(lens_meta(bench)))

    meta_refused(bench, capfd, FakeClaude(bench.config))


def test_run_refuses_a_transcript_meta_gone_after_its_check(bench, capfd, monkeypatch):
    claude = FakeClaude(bench.config)
    gone_after_check(monkeypatch, str(lens_meta(bench)))

    def claude_then_meta_gone(argv, cwd, stdout):
        status = claude(argv, cwd, stdout)
        lens_meta(bench).unlink()
        return status

    meta_refused(bench, capfd, claude_then_meta_gone)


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


def test_run_refuses_a_snapshot_it_cannot_read(bench, capfd, monkeypatch):
    unreadable(monkeypatch, str(bench.fixture / "snapshot"))

    run_refused(bench, capfd, "could not read %s/snapshot" % bench.fixture,
                "implementability", "--definition", bench.definition)


def test_run_refuses_a_snapshot_gone_after_its_check(bench, capfd, monkeypatch):
    (bench.fixture / "snapshot").unlink()
    gone_after_check(monkeypatch, str(bench.fixture / "snapshot"))

    run_refused(bench, capfd, "could not read %s/snapshot" % bench.fixture,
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


def test_run_refuses_a_bench_directory_in_no_git_checkout(tmp_path, monkeypatch, capfd,
                                                          claude_bin):
    dev = tmp_path / "plain" / "dev"
    fixture = dev / "lens-bench" / "implementability"
    fixture.mkdir(parents=True)
    (fixture / "spec.md").write_text("The spec.\n")
    (fixture / "snapshot").write_text("HEAD\n")
    monkeypatch.setenv("TMPDIR", str(tmp_path / "plain"))
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    monkeypatch.setenv("PATH", "%s%s%s" % (claude_bin, os.pathsep, os.environ["PATH"]))
    out = tmp_path / "out"

    status = lens_bench.main(["run", "implementability", "--definition", "HEAD", "--out",
                              str(out)], str(dev), FakeClaude(tmp_path / "config"))
    stdout, err = capfd.readouterr()

    # git's own refusal comes first, passed through unchanged.
    assert (status, stdout, err.split("\n")[-2:]) == (
        1, "", ["lens-bench.py: %s: not in a git repo" % dev, ""])
    assert err.startswith("fatal: ")
    assert not out.exists()
    assert sorted(path.name for path in (tmp_path / "plain").iterdir()) == ["dev"]


def test_a_definition_git_cannot_show_stops_run_with_git_s_stderr_and_status(
        bench, capfd, monkeypatch):
    monkeypatch.setattr(Git, "show_at",
                        lambda *_: GitFailure(128, "fatal: bad object\n  hint: kept\n"))

    assert bench_run(bench, capfd, "implementability", "--definition", bench.definition,
                     "--out", str(bench.outs / "runs")) == (
        128, "", "fatal: bad object\n  hint: kept\n")


def test_a_worktree_that_cannot_be_added_stops_run_leaving_no_temp_or_output_directory(
        bench, capfd, monkeypatch):
    monkeypatch.setattr(Git, "worktree_add_detached_at",
                        lambda *_: GitFailure(128, "fatal: refused\n"))
    claude = FakeClaude(bench.config)
    out = bench.outs / "runs"

    assert bench_run(bench, capfd, "implementability", "--definition", bench.definition,
                     "--out", str(out), runner=claude) == (
        1, "", "fatal: refused\nlens-bench.py: %s: cannot check out the snapshot in a"
        " worktree\n" % bench.snapshot)
    assert (claude.calls, out.exists(), bench.worktrees(), bench.leftovers()) == (
        [], False, 1, [])


# --- run's signal state -----------------------------------------------------------------


def bench_run_two(bench, capfd):
    """`run` of two runs into a fresh output directory in-process from the
    bench, as bench_run runs it: (exit status, stdout, stderr)."""
    return bench_run(bench, capfd, "implementability", "--definition", bench.definition,
                     "--out", str(bench.outs / "runs"), "-n", "2")


def test_a_stop_between_installing_the_two_handlers_exits_130_and_both_come_back(
        bench, capfd, raising_stops, monkeypatch):
    stop_raised_once_set(monkeypatch, lens_bench._on_signal, OTHER_STOP.get)

    status = bench_run_two(bench, capfd)[0]

    assert (status, [signal.getsignal(signum) for signum in STOPS]) == (
        130, [raise_interrupted] * 2)


def test_a_stop_between_ignoring_the_two_signals_is_ignored_the_scratch_cleaned_and_both_back(
        bench, capfd, raising_stops, monkeypatch):
    stop_raised_once_set(monkeypatch, signal.SIG_IGN, OTHER_STOP.get)

    status = bench_run_two(bench, capfd)[0]

    assert (status, bench.worktrees(), bench.leftovers()) == (0, 1, [])
    assert [signal.getsignal(signum) for signum in STOPS] == [raise_interrupted] * 2


def test_a_stop_between_restoring_the_two_handlers_raises_only_once_both_are_back(
        bench, capfd, raising_stops, monkeypatch):
    stop_raised_once_set(monkeypatch, raise_interrupted, lambda signum: signum)

    with pytest.raises(Interrupted):
        bench_run_two(bench, capfd)

    assert [signal.getsignal(signum) for signum in STOPS] == [raise_interrupted] * 2
    assert (bench.worktrees(), bench.leftovers()) == (1, [])


def signalled_once_ignored(monkeypatch):
    """_Signalled raised once, as a stop's handler raises it, right after
    the code under test first sets INT or TERM to "ignore" - a real signal
    sent there would be held back, then discarded once ignored."""
    real = signal.signal
    raised = []

    def set_handler(signum, new):
        previous = real(signum, new)
        if signum in STOPS and new is signal.SIG_IGN and not raised:
            raised.append(signum)
            raise lens_bench._Signalled()
        return previous

    monkeypatch.setattr(signal, "signal", set_handler)


def cleanup_watched(monkeypatch):
    """_Scratch.clean wrapped to record, as each cleanup starts, the INT and
    TERM handlers and which of them are blocked: the list of records."""
    clean = lens_bench._Scratch.clean
    seen = []

    def watched(scratch):
        seen.append(([signal.getsignal(signum) for signum in STOPS],
                     set(STOPS) & signal.pthread_sigmask(signal.SIG_BLOCK, ())))
        clean(scratch)

    monkeypatch.setattr(lens_bench._Scratch, "clean", watched)
    return seen


def test_a_stop_raised_as_the_leave_ignores_the_first_signal_exits_130_cleaned_and_both_back(
        bench, capfd, raising_stops, monkeypatch):
    signalled_once_ignored(monkeypatch)
    cleanups = cleanup_watched(monkeypatch)

    status = bench_run_two(bench, capfd)[0]

    assert (status, cleanups) == (130, [([signal.SIG_IGN] * 2, set())])
    assert (bench.worktrees(), bench.leftovers()) == (1, [])
    assert [signal.getsignal(signum) for signum in STOPS] == [raise_interrupted] * 2


# --- claude_runner ---------------------------------------------------------------------

# A claude that starts a long sleep in its process group, writes the sleep's
# pid to the file its first argument names and waits for it.
GROUP_CLAUDE = 'sleep 300 & echo $! >"$1"; wait'
# The same claude, which on TERM sends INT to the run that started it - the
# run's handler then fires inside the stop - and exits 143. That INT lands as
# claude exits, so the handler can raise after the stop's wait has reaped
# claude and before Popen records its status; Popen then reads 0 for it. The
# bench reads no status once a run is stopped, so its tests read none here.
INT_ON_TERM_CLAUDE = "trap 'kill -INT $PPID; exit 143' TERM; " + GROUP_CLAUDE


class StopWakeup:
    """A scripted Wakeup whose wait, once claude's process group is up (its
    sleep's pid written to <pid_file>), reports an INT with claude still
    running, as the real one does when a stop byte is already in its pipe
    before any handler has run. It keeps the child it waited on."""

    def __init__(self, pid_file):
        self.pid_file = pid_file
        self.child = None

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        pass

    def wait(self, child):
        self.child = child
        assert until(lambda: self.pid_file.read_text().endswith("\n"), 20)
        return frozenset({signal.SIGINT}), None


@pytest.fixture
def run_handlers():
    """The run's INT and TERM handler in place, as during `run`; the previous
    handlers put back afterwards."""
    with stops_set_to(lens_bench._on_signal):
        yield


def stopped_claude(tmp_path, script):
    """claude_runner on a claude running <script>, its wait a StopWakeup:
    (the returncode of the claude it started, None when it was not waited
    for, and its sleep's pid) once it raised _Signalled."""
    pid_file = tmp_path / "sleep.pid"
    pid_file.touch()
    wakeup = StopWakeup(pid_file)
    try:
        with pytest.raises(lens_bench._Signalled):
            lens_bench.claude_runner(["sh", "-c", script, "sh", str(pid_file)], str(tmp_path),
                                     subprocess.DEVNULL, wakeup=lambda: wakeup)
        return wakeup.child.returncode, int(pid_file.read_text())
    finally:
        if wakeup.child is not None:
            stop(wakeup.child, group=True)


def test_a_stop_its_wait_reads_raises_signalled_with_claude_s_group_termed_and_waited_for(
        tmp_path, run_handlers):
    returncode, sleep = stopped_claude(tmp_path, GROUP_CLAUDE)

    assert returncode == -signal.SIGTERM
    assert until(lambda: not alive(sleep))


def test_a_signal_inside_the_stop_still_terms_and_waits_for_the_group_passing_one_on(
        tmp_path, run_handlers):
    returncode, sleep = stopped_claude(tmp_path, INT_ON_TERM_CLAUDE)

    assert returncode is not None
    assert until(lambda: not alive(sleep))


def killpg_raising(error_number):
    """An os.killpg that sends nothing and raises the OSError of
    <error_number>, as the kernel's refusal would."""
    def killpg(pid, signum):
        raise OSError(error_number, os.strerror(error_number))
    return killpg


def session_child(*argv):
    """<argv> started in a session of its own, reading nothing."""
    return subprocess.Popen(list(argv), stdin=subprocess.DEVNULL, start_new_session=True)


def test_a_stop_finding_the_group_already_gone_still_waits_for_the_child(monkeypatch):
    child = session_child("sh", "-c", "exit 0")
    monkeypatch.setattr(os, "killpg", killpg_raising(errno.ESRCH))
    try:
        lens_bench._stop(child)

        assert child.returncode == 0
    finally:
        stop(child, group=True)


def test_a_refused_term_raises_the_refusal_naming_the_group_leaving_the_child_unwaited(
        monkeypatch):
    child = session_child("sleep", "300")
    monkeypatch.setattr(os, "killpg", killpg_raising(errno.EPERM))
    try:
        with pytest.raises(lens_bench._Failed) as refusal:
            lens_bench._stop(child)

        assert (str(refusal.value), child.returncode) == (
            REFUSED_TERM % child.pid, None)
    finally:
        stop(child, group=True)


def test_a_refused_term_of_a_stopped_claude_passes_the_refusal_on_not_signalled(
        tmp_path, run_handlers, monkeypatch):
    pid_file = tmp_path / "sleep.pid"
    pid_file.touch()
    wakeup = StopWakeup(pid_file)
    monkeypatch.setattr(os, "killpg", killpg_raising(errno.EPERM))
    try:
        with pytest.raises(lens_bench._Failed) as refusal:
            lens_bench.claude_runner(["sh", "-c", GROUP_CLAUDE, "sh", str(pid_file)],
                                     str(tmp_path), subprocess.DEVNULL, wakeup=lambda: wakeup)

        assert str(refusal.value) == REFUSED_TERM % wakeup.child.pid
    finally:
        if wakeup.child is not None:
            stop(wakeup.child, group=True)


@pytest.mark.parametrize("argv, status", [
    (["sh", "-c", "exit 3"], 3),
    (["sh", "-c", "kill -TERM $$"], 128 + signal.SIGTERM),
    (["no-such-claude-command"], 127),
], ids=["exit", "signal", "cannot-start"])
def test_with_no_stop_claude_runner_returns_claude_s_shell_style_exit_status(
        tmp_path, run_handlers, argv, status):
    assert lens_bench.claude_runner(argv, str(tmp_path), subprocess.DEVNULL) == status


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
    """The Bench, with the entry and the orch package copied into its
    scripts/, a fake claude that hangs on its second call first on PATH:
    (the bench, the environment to run the entry in, the fake's pid file)."""
    made = Bench(tmp_path, template)
    shutil.copy2(str(ENTRY), str(made.dev / "lens-bench.py"))
    shutil.copytree(str(SCRIPTS / "orch_py" / "orch"),
                    str(made.root / "scripts" / "orch_py" / "orch"),
                    ignore=shutil.ignore_patterns("__pycache__"))
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "claude").write_text(HANGING_CLAUDE)
    (bin_dir / "claude").chmod(0o755)
    pid_file = tmp_path / "claude.pid"
    env = dict(os.environ, TMPDIR=str(made.tmp), CLAUDE_CONFIG_DIR=str(made.config),
               FAKE_CLAUDE_CALLS=str(tmp_path / "claude.calls"), FAKE_CLAUDE_PID=str(pid_file),
               PATH="%s%s%s" % (bin_dir, os.pathsep, os.environ["PATH"]))
    return made, env, pid_file


@pytest.mark.parametrize("signum", [signal.SIGTERM, signal.SIGINT], ids=["term", "int"])
def test_a_signal_mid_run_stops_claude_keeps_the_finished_runs_and_exits_130(
        tmp_path, checkout, signum):
    made, env, pid_file = checkout_copy(tmp_path, checkout)
    out = made.outs / "runs"
    process = subprocess.Popen(
        [sys.executable, str(made.dev / "lens-bench.py"), "run", "implementability",
         "--definition", made.definition, "--out", str(out), "-n", "3"],
        env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        assert until(lambda: pid_file.is_file() and pid_file.read_text().endswith("\n"), 20)
        claude = int(pid_file.read_text())

        process.send_signal(signum)

        assert process.wait(20) == 130
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
    assert not alive(claude)
    assert sorted(path.name for path in out.glob("run-*")) == ["run-1"]
    assert (made.worktrees(), made.leftovers()) == (1, [])


def test_the_entry_measures_a_copied_directory_printing_its_golden_report(tmp_path):
    copied(tmp_path, "with-baseline")

    measured_run = subprocess.run([sys.executable, str(ENTRY), "measure", "with-baseline"],
                                  cwd=str(tmp_path), stdin=subprocess.DEVNULL,
                                  capture_output=True)

    assert (measured_run.returncode, measured_run.stdout.decode(), measured_run.stderr) == (
        0, golden("with-baseline"), b"")
