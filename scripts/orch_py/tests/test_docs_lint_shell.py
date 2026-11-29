"""The docs linter's shell code and width rules, orch.docs_lint.shell, in
process on tmp_path roots: no script pipes into a quiet grep or into head, and
no covered line is past 80 columns. Every fixture self-test the bash rules held
carries over; each test asserts only what a rule returns, or what a run of
their registry checks prints and exits with."""
from __future__ import annotations

import re

import pytest

from conftest import answered, lint_section, write
from orch import docs_lint, width
from orch.docs_lint.shell import scan_early_exit_pipe, scan_line_width


# --- no pipe into a quiet grep or head (#987, #1019) ---------------------------

def pipe_root(root):
    """<root> holding the early-exit-pipe rule's fixture scripts: its path."""
    write(root, "scripts/orch/flagged.sh", "#!/usr/bin/env bash",
          'printf "%s\\n" "$x" | grep -q y',
          '  printf "%s\\n" "$x" | grep -qxF y',
          'echo "$x" | grep -Eq "a|b"',
          'echo "$x" | grep -E -q y',
          'echo "$x" | grep -m1 y',
          'echo "$x" | grep -m 1 y',
          'echo "$x" | grep --quiet y',
          'echo "$x" | grep --silent y',
          'echo "$x" | grep --max-count=1 y',
          'echo "$x" | grep --max-count 1 y')
    write(root, "scripts/test/gh_adapter_fake.sh",
          'fake_label_exists() { cut -f1 "$s" | grep -qxF "$1"; }',
          '  cut -f1 "$f" | head -n "$1"')
    write(root, "scripts/orch/head.sh", "#!/usr/bin/env bash",
          'range_lines "$r" | head -n 1',
          'echo "$x" | head -1',
          'echo "$x" | head',
          'x="$(cmd | head)"')
    write(root, "scripts/orch/words.sh",
          'echo "a | grep -q y"',
          "echo 'b | head'",
          'echo "$x" | grep "#x" f | head',
          'echo "$x" | \\',
          "  grep -q y",
          'echo "$x" |',
          "  head -n 1",
          'v="$(echo y | grep -q z)"')
    write(root, "scripts/orch/header.sh", 'echo "$x" | header')
    write(root, "scripts/orch/herestring.sh", 'grep -q y <<<"$x"')
    write(root, "scripts/orch/oror.sh", "false || grep -q y f")
    write(root, "scripts/orch/comment.sh", '  # never write printf "%s" "$x" | grep -q y')
    write(root, "scripts/test/runner.sh", 'echo "$x" | grep -q y', 'echo "$x" | head -n 1')
    # An open pipe at one script's end is not carried into the next script.
    write(root, "scripts/orch/y-open-pipe.sh", 'echo "$x" |')
    write(root, "scripts/orch/z-starts-grep.sh", "grep -q y f")
    return root


@pytest.fixture(scope="module")
def pipe_findings(tmp_path_factory):
    """scan_early_exit_pipe's findings over the fixture scripts."""
    return scan_early_exit_pipe(str(pipe_root(tmp_path_factory.mktemp("pipe"))))


@pytest.mark.parametrize("finding", [
    'scripts/orch/flagged.sh:2: printf "%s\\n" "$x" | grep -q y',
    'scripts/orch/flagged.sh:3: printf "%s\\n" "$x" | grep -qxF y',
    'scripts/orch/flagged.sh:4: echo "$x" | grep -Eq "a|b"',
    'scripts/orch/flagged.sh:5: echo "$x" | grep -E -q y',
    'scripts/orch/flagged.sh:6: echo "$x" | grep -m1 y',
    'scripts/orch/flagged.sh:7: echo "$x" | grep -m 1 y',
    'scripts/orch/flagged.sh:8: echo "$x" | grep --quiet y',
    'scripts/orch/flagged.sh:9: echo "$x" | grep --silent y',
    'scripts/orch/flagged.sh:10: echo "$x" | grep --max-count=1 y',
    'scripts/orch/flagged.sh:11: echo "$x" | grep --max-count 1 y',
    'scripts/test/gh_adapter_fake.sh:1: fake_label_exists() { cut -f1 "$s" | grep -qxF "$1"; }',
    'scripts/orch/head.sh:2: range_lines "$r" | head -n 1',
    'scripts/orch/head.sh:3: echo "$x" | head -1',
    'scripts/orch/head.sh:4: echo "$x" | head',
    'scripts/orch/head.sh:5: x="$(cmd | head)"',
    'scripts/test/gh_adapter_fake.sh:2: cut -f1 "$f" | head -n "$1"',
    'scripts/orch/words.sh:3: echo "$x" | grep "#x" f | head',
    "scripts/orch/words.sh:5: grep -q y",
    "scripts/orch/words.sh:7: head -n 1",
    'scripts/orch/words.sh:8: v="$(echo y | grep -q z)"',
    'scripts/test/runner.sh:1: echo "$x" | grep -q y',
    'scripts/test/runner.sh:2: echo "$x" | head -n 1',
], ids=[
    "grep-q", "grep-qxF-leading-whitespace-trimmed", "grep-Eq", "grep-E-q", "grep-m1",
    "grep-m-1", "grep-quiet", "grep-silent", "grep-max-count=1", "grep-max-count-1",
    "quiet-grep-in-the-gh-fake", "head-n-1", "head-1", "bare-head",
    "head-closing-a-substitution", "head-in-the-gh-fake",
    "hash-in-a-quoted-pattern-ahead-of-a-real-head", "backslash-continued-into-grep-q",
    "line-end-pipe-into-head", "quiet-grep-inside-a-quoted-substitution",
    "grep-q-in-a-test-runner", "head-in-a-test-runner",
])
def test_a_pipe_into_a_quiet_grep_or_head_is_flagged(pipe_findings, finding):
    assert finding in pipe_findings


@pytest.mark.parametrize("spared", [
    r"^scripts/orch/z-starts-grep\.sh:",
    r"^scripts/orch/header\.sh:",
    r"^scripts/orch/herestring\.sh:",
    r"^scripts/orch/oror\.sh:",
    r"^scripts/orch/comment\.sh:",
    r"^scripts/orch/words\.sh:(1|2):",
], ids=[
    "an-open-pipe-is-not-carried-into-the-next-script", "a-word-starting-with-head",
    "a-herestring-into-grep-q", "grep-q-after-oror", "a-comment-mentioning-grep-q",
    "grep-q-inside-a-quoted-string",
])
def test_what_is_no_pipe_into_a_quiet_grep_or_head_is_spared(pipe_findings, spared):
    assert [finding for finding in pipe_findings if re.search(spared, finding)] == []


def test_the_early_exit_pipe_scan_needs_no_awk(tmp_path, monkeypatch):
    write(tmp_path, "scripts/a.sh", 'echo "$x" | grep -q y')
    monkeypatch.setenv("PATH", "")

    assert scan_early_exit_pipe(str(tmp_path)) == ['scripts/a.sh:1: echo "$x" | grep -q y']


# --- line width (#1524) ---------------------------------------------------------

def test_the_line_width_check_flags_a_covered_line_of_81_columns(tmp_path):
    write(tmp_path, "docs/a.md", "Some prose " + "0" * 70)

    assert scan_line_width(str(tmp_path)) == ["docs/a.md:1: 81 columns, past 80"]


def test_the_line_width_check_reads_orch_width_s_limit_when_it_runs(tmp_path, monkeypatch):
    write(tmp_path, "docs/a.md", "Some prose " + "0" * 64)
    monkeypatch.setattr(width, "LIMIT", 70)

    assert scan_line_width(str(tmp_path)) == ["docs/a.md:1: 75 columns, past 70"]


# --- the registry's run ---------------------------------------------------------

def test_the_full_run_prints_each_shell_code_and_width_check_under_its_header(
        tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("ORCH_TEST_QUIET", raising=False)
    monkeypatch.setenv("TMPDIR", str(tmp_path))
    root = tmp_path / "root"
    write(root, "scripts/a.sh", 'echo "$x" | head')
    write(root, "docs/a.md", "Short prose.")
    checks = lint_section("no pipe into a quiet grep or head (#987, #1019)",
                          "line width (#1524)")

    assert answered(capsys, docs_lint.main([], str(root), checks)) == (
        1, "\nno pipe into a quiet grep or head (#987, #1019)\n"
           "  FAIL no plugin script pipes into a quiet grep or head\n"
           '     scripts/a.sh:1: echo "$x" | head\n'
           "\nline width (#1524)\n"
           "  ok   no covered Markdown or shell comment line is past 80 columns\n"
           "\n1 passed, 1 failed\n", "")
