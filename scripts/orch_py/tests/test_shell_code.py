"""orch.shell_code's top-level tracking and words view: each line's flag,
True when it starts outside any open quote, substitution, arithmetic or
heredoc, and each line's words view. The direct cases name each construct that
sets or clears the flag, their expected flags read as bash reads the lines,
and each construct the words view collapses or keeps, their expected views
read from the rules orch.shell_code's docstring states."""
from __future__ import annotations

import pytest

from orch import shell_code


def views(*lines):
    """words over <lines>, each a str, as strs."""
    return [view.decode() for view in shell_code.words([s.encode() for s in lines])]


@pytest.mark.parametrize("lines, expected", [
    # quoted strings collapse to a q, whatever they hold
    (("echo 'a | grep -q y' x",), ["echo q x"]),
    (('echo "a | b" x',), ["echo q x"]),
    (("echo $'a \\' | b' x",), ["echo q x"]),
    (("echo ${x:-a|b} x",), ["echo q x"]),
    (('echo "${x}" x',), ["echo q x"]),
    # the code inside $(...) and arithmetic is read, in strings too
    (('v="$(echo y | grep -q z)"',), ["v=$(echo y | grep -q z)q"]),
    (("v=$( (a) | b)",), ["v=$( (a) | b)"]),
    (("x=$((1 | 2)); (( y ))",), ["x=$((1 | 2)); (( y ))"]),
    # a closing backtick is a space, an escaped character two qs
    (("v=`a | b`x",), ["v=`a | b x"]),
    (("echo a\\|b",), ["echo aqqb"]),
    # the comment is dropped
    (("echo a # | grep -q y",), ["echo a "]),
    (("# | head",), [""]),
    # a line continuing one that ends in \ starts with "q "
    (("echo a \\", "  | grep -q y"), ["echo a ", "q   | grep -q y"]),
    # here-strings are kept, heredocs a q, their body lines a q unless unquoted
    (("grep -q y <<<\"$x\"",), ["grep -q y <<<q"]),
    (("cat <<'EOF' | head", "a | head", "EOF"), ["cat q | head", "q", "q"]),
    (("cat <<EOF", "$(a | head) \"b\"", "EOF"), ["cat q", "$(a | head)", "q"]),
    (("cat <<EOF", "$(cat <<E2)", "EOF", "x | y"), ["cat q", "$(cat q)", "q", "x | y"]),
    (("cat <<EOF", "$(foo \\", "EOF", "y"), ["cat q", "$(foo ", "q", "y"]),
    (("cat <<EOF", "`foo \\", "EOF", "y"), ["cat q", "`foo ", "q", "y"]),
], ids=[
    "single-quoted", "double-quoted", "ansi-c-quoted", "parameter-expansion",
    "parameter-in-double-quotes", "substitution-in-double-quotes", "subshell-in-substitution",
    "arithmetic", "backticks", "escaped-character", "trailing-comment", "whole-line-comment",
    "continuation", "here-string", "quoted-heredoc", "unquoted-heredoc",
    "heredoc-in-substitution-on-a-body-line-leaves-the-code-after-read",
    "backslash-ending-a-substitution-on-a-body-line-continues-nothing",
    "backslash-ending-backticks-on-a-body-line-continues-nothing",
])
def test_words_views_collapse_strings_and_comments_and_keep_code(lines, expected):
    assert views(*lines) == expected


def test_each_file_starts_its_words_view_afresh_whatever_the_last_one_left_open():
    assert views("echo 'open", "cat <<EOF") == ["echo ", ""]
    assert views("echo a \\") == ["echo a "]
    assert views("a | b") == ["a | b"]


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
    (("cat <<EOF", "Use `cmd <<EOF2` to feed input.", "EOF", "f() { :; }"), "1001"),
    (("cat <<EOF", "$(cat <<E2)", "EOF", "f() { :; }"), "1001"),
    # shifts and delimiters that open no heredoc, or one, as bash reads them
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
    "terminator-with-a-trailing-blank", "heredoc-in-backticks-on-a-body-line-queues-none",
    "heredoc-in-substitution-on-a-body-line-queues-none",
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
