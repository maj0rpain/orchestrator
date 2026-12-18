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
    (("echo 'a | grep -q y' x",), ["echo q x"]),
    (("echo $'a \\' | b' x",), ["echo q x"]),
    (("echo ${x:-a|b} x",), ["echo q x"]),
    (('v="$(echo y | grep -q z)"',), ["v=$(echo y | grep -q z)q"]),
    (("x=$((1 | 2)); (( y ))",), ["x=$((1 | 2)); (( y ))"]),
    (("v=`a | b`x",), ["v=`a | b x"]),
    (("echo a\\|b # | grep -q y",), ["echo aqqb "]),
    (("echo a \\", "  | grep -q y"), ["echo a ", "q   | grep -q y"]),
    (("grep -q y <<<\"$x\"",), ["grep -q y <<<q"]),
    (("cat <<'EOF' | head", "a | head", "EOF"), ["cat q | head", "q", "q"]),
    (("cat <<EOF", "$(a | head) \"b\"", "EOF"), ["cat q", "$(a | head)", "q"]),
    (("cat <<EOF", "$(cat <<E2)", "EOF", "x | y"), ["cat q", "$(cat q)", "q", "x | y"]),
    (("v=$( (a) | b)",), ["v=$( (a) | b)"]),
    (('echo "${x}" x',), ["echo q x"]),
    (("cat <<EOF", "`foo \\", "EOF", "y"), ["cat q", "`foo ", "q", "y"]),
    (("cat <<EOF | \\", "  head -1", "body", "EOF", "echo after"),
     ["cat q | ", "q   head -1", "", "q", "echo after"]),
    (('cat <<EOF "a', 'b" | head -1', "body", "EOF", "echo after"),
     ["cat q ", "q | head -1", "", "q", "echo after"]),
    (("cat <<EOF $(", "echo x) | head -1", "body", "EOF", "echo after"),
     ["cat q $(", "echo x) | head -1", "", "q", "echo after"]),
    (("x=$(cat <<EOF", "body", "EOF", ")", "echo after"),
     ["x=$(cat q", "", "q", ")", "echo after"]),
    (("cat <<EOF |", "  head -1", "EOF", "echo after"), ["cat q |", "", "q", "echo after"]),
    (("echo $$'a'",), ["echo $$q"]),
    (('echo "$$"',), ["echo q"]),
], ids=[
    "single-quoted", "ansi-c-quoted", "parameter-expansion", "substitution-in-double-quotes",
    "arithmetic", "backticks", "escaped-and-comment", "continuation", "here-string",
    "quoted-heredoc", "unquoted-heredoc", "heredoc-in-substitution-on-body-line",
    "subshell-in-substitution", "parameter-in-double-quotes",
    "backslash-ending-backticks-on-a-body-line-continues-nothing",
    "continuation-delays-the-heredoc-body", "open-double-quote-delays-the-heredoc-body",
    "open-substitution-delays-the-heredoc-body", "heredoc-inside-a-substitution",
    "trailing-pipe-starts-the-heredoc-body", "pid-kept-before-a-plain-quote",
    "pid-in-double-quotes-adds-nothing",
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
    (("s='one", "# inside", "' x", "y"), "1001"),
    (('s="one', "# inside", '" x', "y"), "1001"),
    (("v=$'a \\' b", "c'", "y"), "101"),
    (("v=${x:-{a}", "}", "y"), "101"),
    (("v=$( $((1))", ")", "y"), "101"),
    (("v=`cmd", "arg`", "y"), "101"),
    (("(( x = 1 +", "2 ))", "y"), "101"),
    (("v=\"$(echo ')')\"", "y"), "11"),
    (("echo hi # don't", "y"), "11"),
    (("cmd a\\", "# a word, so ' opens", "'", "y"), "1101"),
    (("cat <<'EOF'", "$(", "EOF", "y"), "1001"),
    (("cat <<-EOF", "\tbody", "\t\tEOF", "y"), "1001"),
    (("cat <<A <<'B'", "a", "A", "b", "B", "y"), "100001"),
    (("cat <<EOF", "$(cat <<E2)", "EOF", "f() { :; }"), "1001"),
    (("x=$((1<<n))", "f() { :; }"), "11"),
    (('cat <<"a\\"b"', "body", 'a"b', "f() { :; }"), "1001"),
    (("cat <<<word", "f() { :; }"), "11"),
    (("cat <<''", "body", "", "f() { :; }"), "1001"),
    (("cat <<\\EOF", "body", "EOF", "f() { :; }"), "1001"),
    (("v=${x:-'}'", "}", "y"), "101"),
    (("cat << EOF", "body", "EOF", "y"), "1001"),
    (("v=\"${x:-'}\"", "y"), "11"),
    (("v=$( (a) ", ")", "y"), "101"),
    (("cat <<EOF | \\", "  head -1", "body", "EOF", "echo after"), "11001"),
    (('cat <<EOF "a', 'b" | head -1', "body", "EOF", "echo after"), "10001"),
    (("cat <<EOF $(", "echo x) | head -1", "body", "EOF", "echo after"), "10001"),
    (("x=$(cat <<EOF", "body", "EOF", ")", "echo after"), "10001"),
    (("cat <<EOF |", "  head -1", "EOF", "echo after"), "1001"),
    (("echo $$'a\\'", "echo b"), "11"),
    (("echo $$(x", "echo b"), "11"),
    (("echo $${x", "echo b"), "11"),
    (("echo $(echo $$'a\\')", "echo b"), "11"),
    (('echo "$$(x"', "echo b"), "11"),
    (('echo "$${x"', "echo b"), "11"),
    (("echo $$$'a\\'b'", "echo b"), "11"),
    (("echo \\$'a", "echo b"), "10"),
    (("echo \\$$'a\\'b'", "echo b"), "11"),
], ids=[
    "single-quote", "double-quote", "ansi-c-quote-escaped-quote", "braces-in-parameter",
    "arithmetic-in-substitution", "backticks", "arithmetic-command",
    "quote-in-substitution-in-double-quotes", "quote-in-comment", "continuation-after-a-word",
    "quoted-heredoc", "strip-tabs-heredoc", "two-heredocs-on-one-line",
    "heredoc-in-substitution-on-body-line", "shift-in-arithmetic",
    "escaped-quote-in-delimiter", "here-string", "empty-single-quoted-delimiter",
    "backslash-quoted-delimiter", "single-quote-in-unquoted-parameter",
    "blank-before-delimiter", "single-quote-in-double-quoted-parameter",
    "subshell-in-substitution", "continuation-delays-the-heredoc-body",
    "open-double-quote-delays-the-heredoc-body", "open-substitution-delays-the-heredoc-body",
    "heredoc-inside-a-substitution", "trailing-pipe-starts-the-heredoc-body",
    "pid-before-a-quote-opens-a-plain-quote", "pid-before-a-paren-opens-no-substitution",
    "pid-before-a-brace-opens-no-expansion", "pid-before-a-quote-in-a-substitution",
    "pid-before-a-paren-in-double-quotes", "pid-before-a-brace-in-double-quotes",
    "odd-run-of-dollars-opens-an-ansi-c-quote", "escaped-dollar-opens-a-plain-quote",
    "escaped-dollar-then-dollar-opens-an-ansi-c-quote",
])
def test_top_level_flags_each_line_starting_outside_any_open_construct(lines, expected):
    assert flags(*lines) == expected


def test_each_file_starts_at_top_level_whatever_the_last_one_left_open():
    assert flags("s='open", "cat <<EOF", "$(") == "100"
    assert flags("y", "z") == "11"


# bash ends backtick text at its first unescaped backtick, whatever is open
# inside it; these lines leave a frame open in backtick text.
BACKTICK_TEXT_ENDS = [
    ("x=`echo 'a`; grep -q foo file | head", "x=`echo q ; grep -q foo file | head"),
    ('x=`echo "a`; grep -q foo file | head', "x=`echo q ; grep -q foo file | head"),
    ("x=`echo ${a`; grep -q foo file | head", "x=`echo q ; grep -q foo file | head"),
    ('x=`echo "${a`; grep -q foo file | head', "x=`echo q ; grep -q foo file | head"),
    ("x=`echo $(a`; grep -q foo file | head", "x=`echo $(a ; grep -q foo file | head"),
    ("x=`echo $((a`; grep -q foo file | head", "x=`echo $((a ; grep -q foo file | head"),
    ("x=`(( a`; grep -q foo file | head", "x=`(( a ; grep -q foo file | head"),
    ("x=`echo $'a`; grep -q foo file | head", "x=`echo q ; grep -q foo file | head"),
]
BACKTICK_TEXT_ENDS_IDS = [
    "single-quote", "double-quote", "parameter", "parameter-in-double-quotes",
    "substitution", "arithmetic-substitution", "arithmetic-command", "ansi-c-quote",
]


@pytest.mark.parametrize("line, expected", BACKTICK_TEXT_ENDS, ids=BACKTICK_TEXT_ENDS_IDS)
def test_a_backtick_ends_every_frame_left_open_in_backtick_text_in_the_words_view(line, expected):
    assert views(line) == [expected]


@pytest.mark.parametrize(
    "line", [line for line, _ in BACKTICK_TEXT_ENDS], ids=BACKTICK_TEXT_ENDS_IDS)
def test_the_line_after_a_backtick_ending_frames_left_open_in_backtick_text_is_top_level(line):
    assert flags(line, "y") == "11"


@pytest.mark.parametrize("line, expected", [
    ("x=`echo 'a\\`", "10"),
    ("x=`echo 'a\\\\`", "11"),
    ('x=`echo "a\\`', "10"),
    ('x=`echo "a\\\\`', "11"),
    ("x=`echo ${a\\`", "10"),
    ("x=`echo ${a\\\\`", "11"),
    ("x=`echo $(a\\`", "10"),
    ("x=`echo $(a\\\\`", "11"),
], ids=[
    "escaped-backtick-in-single-quote", "escaped-backslash-in-single-quote",
    "escaped-backtick-in-double-quote", "escaped-backslash-in-double-quote",
    "escaped-backtick-in-parameter", "escaped-backslash-in-parameter",
    "escaped-backtick-in-substitution", "escaped-backslash-in-substitution",
])
def test_an_escaped_backtick_or_backslash_in_backtick_text_ends_nothing(line, expected):
    assert flags(line, "y") == expected


def test_a_backslash_before_a_quote_is_text_so_the_quote_still_closes_a_single_quote_in_backtick_text():
    assert views("x=`echo 'a\\' b`") == ["x=`echo q b "]


@pytest.mark.parametrize("lines, expected", [
    (("x=`echo # a`; grep -q foo file | head", "y"), ["x=`echo  ; grep -q foo file | head", "y"]),
    (("x=`echo # a\\\\`; grep -q foo file | head", "y"),
     ["x=`echo  ; grep -q foo file | head", "y"]),
    (("x=`echo # a", "b`; pkill x", "y"), ["x=`echo ", "b ; pkill x", "y"]),
], ids=[
    "comment-ends-at-the-backtick", "escaped-backslash-in-comment-ends-nothing",
    "comment-with-no-backtick-ends-its-line",
])
def test_a_comment_in_backtick_text_ends_at_the_backtick_ending_that_text_in_the_words_view(
        lines, expected):
    assert views(*lines) == expected


@pytest.mark.parametrize("lines, expected", [
    (("x=`echo # a`; b", "y"), "11"),
    (("x=`echo # a\\`; b", "y"), "10"),
    (("x=`echo # a\\\\`; grep -q foo file | head", "y"), "11"),
    (("x=`echo # a", "b`; pkill x", "y"), "101"),
    (("x=`echo $(echo # a`", "y"), "11"),
], ids=[
    "comment-ends-at-the-backtick", "escaped-backtick-in-comment-ends-nothing",
    "escaped-backslash-in-comment-ends-nothing", "comment-with-no-backtick-ends-its-line",
    "comment-in-a-substitution",
])
def test_a_comment_in_backtick_text_ends_at_the_backtick_ending_that_text(lines, expected):
    assert flags(*lines) == expected


@pytest.mark.parametrize("lines, expected", [
    (("x=`cat <<EOF`", "y"), ["x=`cat <<EOF ", "y"]),
    (("x=`echo $(cat <<E`", "y"), ["x=`echo $(cat <<E ", "y"]),
], ids=["heredoc", "heredoc-in-a-substitution"])
def test_a_heredoc_in_backtick_text_is_plain_words_in_the_words_view(lines, expected):
    assert views(*lines) == expected


@pytest.mark.parametrize("lines", [
    ("x=`cat <<EOF`", "y"),
    ("x=`echo $(cat <<E`", "y"),
], ids=["heredoc", "heredoc-in-a-substitution"])
def test_a_heredoc_in_backtick_text_queues_no_body_so_the_next_line_is_top_level(lines):
    assert flags(*lines) == "11"
