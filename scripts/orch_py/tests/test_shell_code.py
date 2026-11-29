"""orch.shell_code, the port of shell_code.awk's top-level tracking: each
line's flag, True when it starts outside any open quote, substitution,
arithmetic or heredoc, as the awk's sc_top decides. A parity test runs the awk
itself over the repo's shell files and harness.sh's planted ones, and the
direct cases name each construct that sets or clears the flag, their expected
flags read as bash reads the lines."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from orch import shell_code
from orch.version_bump import byte_lines

REPO = Path(__file__).resolve().parents[3]
SHELL_CODE_AWK = REPO / "scripts" / "test" / "shell_code.awk"
HARNESS = REPO / "scripts" / "test" / "orch" / "harness.sh"
PLANTED_START = re.compile(rb"plant_file \"[^\"]*\" (\S+) <<'PLANTED'")


def planted_files():
    """The files harness.sh's shell code section plants, as (name, bytes)
    pairs: each plant_file ... <<'PLANTED' body, its two-space indent removed
    as plant_file's sed removes it."""
    lines = byte_lines(HARNESS.read_bytes())
    start = lines.index(next(line for line in lines if line.startswith(b"# --- shell code")))
    planted, body, name = [], None, None
    for line in lines[start + 1:]:
        if line.startswith(b"# --- "):
            break
        if body is not None:
            if line == b"PLANTED":
                planted.append((name.decode(), b"".join(b + b"\n" for b in body)))
                body = None
            else:
                body.append(line[2:] if line.startswith(b"  ") else line)
            continue
        found = PLANTED_START.fullmatch(line)
        if found:
            name, body = found.group(1), []
    return planted


def awk_tops(paths):
    """The (path, line number) of every line shell_code.awk's sc_top marks
    top-level, over <paths> in one awk run under LC_ALL=C."""
    program = SHELL_CODE_AWK.read_text() + '{ shell_code_line($0); if (sc_top) print FILENAME "\\t" FNR }'
    run = subprocess.run(["awk", program] + [str(p) for p in paths], capture_output=True,
                         env=dict(os.environ, LC_ALL="C"), check=True)
    tops = set()
    for line in byte_lines(run.stdout):
        path, number = line.rsplit(b"\t", 1)
        tops.add((path.decode(), int(number)))
    return tops


def python_tops(paths):
    """The same set, from orch.shell_code over each file's lines."""
    tops = set()
    for path in paths:
        flags = shell_code.top_level(byte_lines(Path(path).read_bytes()))
        tops.update((str(path), n) for n, top in enumerate(flags, 1) if top)
    return tops


@pytest.mark.skipif(shutil.which("awk") is None, reason="needs awk")
def test_top_level_lines_match_shell_code_awk_over_the_repo_and_the_planted_files(tmp_path):
    planted = planted_files()
    assert len(planted) >= 10, "harness.sh's shell code section plants its files"
    for name, data in planted:
        (tmp_path / name).write_bytes(data)
    paths = sorted(p for p in (REPO / "scripts").rglob("*.sh") if p.is_file())
    paths += [tmp_path / name for name, _ in planted]
    assert python_tops(paths) == awk_tops(paths)


def flags(*lines):
    """top_level over <lines>, each a str, as a string of 1s and 0s."""
    return "".join("1" if top else "0" for top in shell_code.top_level([s.encode() for s in lines]))


@pytest.mark.parametrize("lines, expected", [
    # quotes and substitutions left open hold the next lines
    (("s='one", "# inside", "' x", "y"), "1001"),
    (('s="one', "# inside", '" x', "y"), "1001"),
    (("v=$'a \\' b", "c'", "y"), "101"),
    (("v=${x:-", "}", "y"), "101"),
    (("v=$(cmd", "  arg)", "y"), "101"),
    (("v=`cmd", "arg`", "y"), "101"),
    (("x=$(( 1 +", "2 ))", "y"), "101"),
    (("(( x = 1 +", "2 ))", "y"), "101"),
    # what closes them, and what does not
    (("v=$( $((1))", ")", "y"), "101"),
    (("v=$( (a) ", ")", "y"), "101"),
    (("v=${x:-{a}", "}", "y"), "101"),
    (("v=\"${x:-'}\"", "y"), "11"),
    (("v=${x:-'}'", "}", "y"), "101"),
    (('v="a \\" b', '"', "y"), "101"),
    (("v=\"$(echo ')')\"", "y"), "11"),
    # what opens nothing
    (("echo \\'", "y"), "11"),
    (("echo hi # don't", "y"), "11"),
    (("echo a#'b", "c'", "y"), "101"),
    (("cmd one \\", "  two", "y"), "111"),
    (("cmd 'a' \\", "# a comment, so ' opens nothing", "y"), "111"),
    (("cmd a\\", "# a word, so ' opens", "'", "y"), "1101"),
    # heredocs
    (("cat <<'EOF'", "$(", "EOF", "y"), "1001"),
    (("cat <<EOF", "$(", "EOF", "y"), "1001"),
    (("cat <<-EOF", "\tbody", "\t\tEOF", "y"), "1001"),
    (("cat <<EOF", "\tEOF", "EOF", "y"), "1001"),
    (("cat <<A <<'B'", "a", "A", "b", "B", "y"), "100001"),
    (("cat << EOF", "body", "EOF", "y"), "1001"),
    (("cat <<EOF", "body", "EOF "), "100"),
    # harness.sh's sc_case cases, their flags as harness.sh asserts them
    (("x=$((1<<n))", "f() { :; }"), "11"),
    (('echo "$((1<<n))"', "f() { :; }"), "11"),
    (("cat <<EOF", "$((1<<n))", "EOF", "f() { :; }"), "1001"),
    (("(( y = 1<<n ))", "f() { :; }"), "11"),
    (("x=$((1)); cat <<EOF", "body", "EOF", "f() { :; }"), "1001"),
    (("cat <<END-NOTES", "body", "END-NOTES", "f() { :; }"), "1001"),
    (("cat <<-END.TXT", "\tbody", "\tEND.TXT", "f() { :; }"), "1001"),
    (("cat <<'END-NOTES'", "body", "END-NOTES", "f() { :; }"), "1001"),
    (('cat <<E"N"D', "body", "END", "f() { :; }"), "1001"),
    (("cat <<\\EOF", "body", "EOF", "f() { :; }"), "1001"),
    (('cat <<"a b"', "body", "a b", "f() { :; }"), "1001"),
    (('cat <<"a\\"b"', "body", 'a"b', "f() { :; }"), "1001"),
    (('cat <<"a\\\\b"', "body", "a\\b", "f() { :; }"), "1001"),
    (("cat <<$X", "body", "$X", "f() { :; }"), "1001"),
    (("( (cat <<EOF", "body", "EOF", ") )", "f() { :; }"), "10011"),
    (("let x=1<<n", "body", "n", "f() { :; }"), "1001"),
    (("cat <<<word", "f() { :; }"), "11"),
    (("cat <<''", "body", "", "f() { :; }"), "1001"),
    (('cat <<""', "body", "", "f() { :; }"), "1001"),
], ids=[
    "single-quote", "double-quote", "ansi-c-quote-escaped-quote", "parameter-expansion",
    "command-substitution", "backticks", "arithmetic-expansion", "arithmetic-command",
    "arithmetic-in-substitution-closes-once", "subshell-in-substitution", "braces-in-parameter",
    "single-quote-in-double-quoted-parameter", "single-quote-in-unquoted-parameter",
    "escaped-double-quote", "quote-in-substitution-in-double-quotes",
    "escaped-single-quote", "quote-in-comment", "hash-inside-a-word",
    "continuation", "continuation-then-comment",
    "continuation-after-a-word",
    "quoted-heredoc-body-not-scanned", "unquoted-heredoc-body-scanned-then-reset",
    "strip-tabs-heredoc", "tab-before-terminator-without-strip",
    "two-heredocs-on-one-line", "blank-before-delimiter", 
    "terminator-with-a-trailing-blank",
    "shift-in-arithmetic-expansion", "shift-in-double-quoted-arithmetic",
    "shift-in-arithmetic-on-a-body-line", "shift-in-arithmetic-command", "heredoc-after-arithmetic",
    "hyphenated-delimiter", "dotted-strip-tabs-delimiter", "single-quoted-hyphenated-delimiter",
    "partly-quoted-delimiter", "backslash-quoted-delimiter", "quoted-delimiter-with-a-space",
    "escaped-quote-in-delimiter", "escaped-backslash-in-delimiter", "variable-delimiter",
    "nested-subshells-open-no-arithmetic", "let-shift-is-a-heredoc", "here-string",
    "empty-single-quoted-delimiter", "empty-double-quoted-delimiter",
])
def test_top_level_flags_each_line_starting_outside_any_open_construct(lines, expected):
    assert flags(*lines) == expected


def test_each_file_starts_at_top_level_whatever_the_last_one_left_open():
    assert flags("s='open", "cat <<EOF", "$(") == "100"
    assert flags("y", "z") == "11"
