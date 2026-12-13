"""The docs linter's shell code and width rules, orch.docs_lint.shell, in
process on tmp_path roots: no script pipes into a quiet grep or into head, and
no covered line is past 80 columns. Each test asserts only what a rule returns,
or what a run of their registry checks prints and exits with."""
from __future__ import annotations

from conftest import write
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


def test_pipes_into_quiet_grep_or_head_are_flagged_and_non_pipes_spared(tmp_path):
    assert sorted(scan_early_exit_pipe(str(pipe_root(tmp_path)))) == sorted([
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
    ])


# --- line width (#1524) ---------------------------------------------------------

def test_the_line_width_check_flags_a_covered_line_of_81_columns(tmp_path):
    write(tmp_path, "docs/a.md", "Some prose " + "0" * 70)

    assert scan_line_width(str(tmp_path)) == ["docs/a.md:1: 81 columns, past 80"]
