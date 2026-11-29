"""The docs linter's durations file rule, orch.docs_lint.ledger, in process:
its walk of the test tree, its suites-list read and its states shown equal to
test_tree.sh's ledger_fingerprints_all, suites_read and ledger_states on the
same tmp_path roots, and scan_ledger_fresh's findings on fixture roots whose
fresh ledger test_tree.sh's ledger_fingerprints writes, never the port."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from conftest import write
from orch.docs_lint import ledger

TEST_TREE = Path(__file__).resolve().parents[2] / "test" / "test_tree.sh"
LEDGER = "scripts/test/section-durations.tsv"


def bash(script, *args, cwd):
    """<script> run by bash with test_tree.sh sourced and <args> as $1...:
    its stdout, read through surrogateescape."""
    run = subprocess.run(["bash", "-c", 'source "$0"\n' + script, str(TEST_TREE), *args],
                         cwd=str(cwd), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                         stderr=subprocess.DEVNULL, check=True)
    return run.stdout.decode("utf-8", "surrogateescape")


def recorded(root):
    """<root>'s durations file written fresh by test_tree.sh's
    ledger_fingerprints, as docs_lint.sh's ledger_record wrote it: every
    section and the one other suite at 1.0 s wall and 2.0 s CPU, shellcheck
    at 5.0 and 5.0."""
    bash('td="$1/scripts/test"\n'
         '{ ledger_fingerprints "$td" other_test.sh |'
         " awk -F'\\t' -v OFS='\\t' '{ print 10, 20, $1, $2 }'\n"
         "  printf '50\\t50\\tshellcheck\\n'; } >\"$td/section-durations.tsv\"",
         str(root), cwd=root)
    return root


@pytest.fixture(scope="module")
def template(tmp_path_factory):
    """A fixture plugin root with a test tree of three sections in two files
    and one other suite, and a fresh durations file: its path."""
    root = tmp_path_factory.mktemp("ledger") / "root"
    write(root, "scripts/test/all.sh", "suites=(orch_test.sh other_test.sh)")
    write(root, "scripts/test/orch_test.sh", raw="")
    write(root, "scripts/test/other_test.sh", "# other suite", "echo other")
    write(root, "scripts/test/orch/harness.sh", "# harness preamble", "# --- h one ---", "echo 1",
          "# --- h two ---", "echo 2")
    write(root, "scripts/test/orch/a.sh", "# a preamble", "# --- a one ---", "echo 3")
    return recorded(root)


@pytest.fixture
def fixture(tmp_path, template):
    """A new fixture root, a copy of the template: its path."""
    root = tmp_path / "root"
    shutil.copytree(str(template), str(root))
    return root


def appended(path, *texts):
    """<texts>, each ending in a newline, added to the end of <path>."""
    with open(str(path), "a") as f:
        f.write("".join(text + "\n" for text in texts))


def replaced(path, old, new):
    """<path> with its first <old> made <new>."""
    path.write_text(path.read_text().replace(old, new, 1))


# --- the walk, the suites-list read and the states, equal to test_tree.sh's ---

def bash_walk(root):
    """test_tree.sh's ledger_fingerprints_all of <root>'s test tree: its
    exit, its SUITES_ERR and its lines."""
    out = bash('ledger_fingerprints_all "$1/scripts/test" >"$2"; st=$?\n'
               'printf "%s\\n%s\\n" "$st" "$SUITES_ERR"; cat "$2"',
               str(root), str(root / "fingerprints"), cwd=root)
    status, err, *lines = out.split("\n")
    return int(status), err, lines[:-1]


def port_walk(root):
    """The port's walk of <root>'s test tree, in the same shape."""
    walk = ledger.ledger_fingerprints_all(str(root) + "/scripts/test")
    return walk.status, walk.err, walk.lines


def tricky(root):
    """<root> with section files test_tree.sh reads in its own way: an empty
    title, a title holding a tab, trailing dashes and spaces, a CRLF line, a
    file with no final newline, an empty file, a file of preamble alone,
    setup.sh, upper-case and underscored names that sort by bytes, and a
    suite listed twice."""
    orch = root / "scripts" / "test" / "orch"
    write(orch, "B.sh", "# --- --- ---", "echo empty", "# --- tab\there ---", "echo tab")
    write(orch, "_u.sh", raw="pre\r\n# --- crlf ---\r\necho crlf\r\n# --- no newline - -  ")
    write(orch, "c.sh", raw="")
    write(orch, "d.sh", "# preamble alone")
    write(orch, "setup.sh", "# --- setup is never walked ---")
    write(root, "scripts/test/all.sh", "suites=(orch_test.sh  other_test.sh\tother_test.sh) # x")
    return root


def suites_line(text):
    """A root's all.sh made <text>: the edit, for the parametrize list."""
    return lambda root: write(root, "scripts/test/all.sh", raw=text)


@pytest.mark.parametrize("change", [
    lambda root: None,
    lambda root: replaced(root / "scripts/test/orch/harness.sh", "echo 1", "echo changed"),
    lambda root: replaced(root / "scripts/test/orch/harness.sh", "# harness preamble", "# edited"),
    lambda root: appended(root / "scripts/test/orch/a.sh", "# --- a two ---", "echo 4"),
    lambda root: appended(root / "scripts/test/orch/a.sh", "# --- a one ---", "echo again"),
    tricky,
    suites_line("suites=()\n"),
    suites_line("# no list\n"),
    suites_line("suites=(other_test.sh)\nsuites=(orch_test.sh)\n"),
    suites_line("suites=(orch_test.sh gone_test.sh)\n"),
    lambda root: (root / "scripts/test/all.sh").unlink(),
    lambda root: (root / "scripts/test/orch/harness.sh").unlink(),
    lambda root: shutil.rmtree(str(root / "scripts/test/orch")),
], ids=["fresh", "stale", "preamble", "new section", "duplicated title", "tricky",
        "empty suites list", "no suites line", "two suites lines", "unknown suite",
        "no all.sh", "no harness.sh", "no section dir"])
def test_the_port_walks_the_test_tree_as_test_tree_sh_does(fixture, change):
    change(fixture)

    assert port_walk(fixture) == bash_walk(fixture)


def bash_states(root):
    """test_tree.sh's ledger_states of <root>'s walk and durations file."""
    return bash('ledger_fingerprints_all "$1/scripts/test" >"$2"\n'
                'ledger_states "$2" "$1/%s"' % LEDGER,
                str(root), str(root / "fingerprints"), cwd=root).split("\n")[:-1]


def port_states(root):
    """The port's states of <root>'s walk and durations file."""
    return ledger.ledger_states(ledger.ledger_fingerprints_all(str(root) + "/scripts/test").lines,
                                str(root / LEDGER))


def ledger_edit(*texts, raw=None):
    """A root's durations file given <texts> as further lines, or made <raw>:
    the edit, for the parametrize list."""
    def edit(root):
        if raw is not None:
            write(root, LEDGER, raw=raw)
        else:
            appended(root / LEDGER, *texts)
    return edit


def three_columns(root):
    """<root> with a one's line cut to three columns."""
    path = root / LEDGER
    path.write_text("".join(line.rsplit("\t", 1)[0] + "\n" if "\ta one\t" in line else line
                            for line in path.read_text().splitlines(True)))


@pytest.mark.parametrize("change", [
    lambda root: None,
    lambda root: replaced(root / "scripts/test/orch/harness.sh", "echo 1", "echo changed"),
    lambda root: replaced(root / "scripts/test/other_test.sh", "other\n", "changed\n"),
    lambda root: appended(root / "scripts/test/orch/a.sh", "# --- a two ---", "echo 4"),
    three_columns,
    ledger_edit("10\t20\tgone\tabc"),
    ledger_edit("1\t2\ta one\tdup", "3\t4\tshellcheck"),
    lambda root: replaced(root / LEDGER, "50\t50\tshellcheck\n", ""),
    ledger_edit("x\t2\tbad", "1\t2\t", "1\t2\tfive\tcolumns\there", "", "1\t2\tcr\r", "1 2 sp"),
    lambda root: appended(root / "scripts/test/orch/a.sh", "# --- shellcheck ---", "echo 5"),
    lambda root: (tricky(root), recorded(root),
                  ledger_edit("1\t2\t\tx", "1\t2\ttab\there")(root)),
    ledger_edit(raw=""),
], ids=["fresh", "stale section", "stale suite", "missing", "three columns", "orphaned",
        "duplicated", "no shellcheck", "malformed lines", "shellcheck section", "tricky",
        "empty file"])
def test_the_port_judges_each_title_s_state_as_test_tree_sh_does(fixture, change):
    change(fixture)

    assert port_states(fixture) == bash_states(fixture)


# --- the rule's findings -------------------------------------------------------

STALE = "; run scripts/dev/section-durations.sh --stale"
FULL = "; run the full refresh (scripts/dev/section-durations.sh with no argument)"


def scan(root):
    """scan_ledger_fresh's findings for <root>."""
    return ledger.scan_ledger_fresh(str(root))


def test_a_fresh_ledger_is_not_flagged(fixture):
    assert scan(fixture) == []


@pytest.mark.parametrize("change, found", [
    (lambda root: appended(root / "scripts/test/orch/a.sh", "# --- a two ---", "echo 4"),
     ['section or suite "a two" has no line' + STALE]),
    (ledger_edit("10\t20\tgone\tabc"), ['the line of "gone" has no section or suite' + STALE]),
    (lambda root: replaced(root / "scripts/test/orch/harness.sh", "echo 1", "echo changed"),
     ['the line of "h one" is stale' + STALE]),
    (lambda root: replaced(root / "scripts/test/orch/harness.sh", "# harness preamble",
                           "# harness preamble, edited"),
     ['the line of "h one" is stale' + STALE, 'the line of "h two" is stale' + STALE]),
    (lambda root: replaced(root / "scripts/test/other_test.sh", "other\n", "changed\n"),
     ['the line of "other_test.sh" is stale' + STALE]),
    (three_columns, ['the line of "a one" is stale' + STALE]),
    (ledger_edit("10\t20\ta one\tabc"), ['title "a one" is on 2 lines' + STALE]),
    (lambda root: replaced(root / LEDGER, "50\t50\tshellcheck\n", ""),
     ["no shellcheck line" + FULL]),
], ids=["a section with no line", "a line with no section", "a stale line", "a preamble edit",
        "an edited other suite", "a three-column line", "a title on two lines",
        "no shellcheck line"])
def test_each_unfresh_line_is_flagged_naming_its_fix(fixture, change, found):
    change(fixture)

    assert scan(fixture) == ["%s: %s" % (LEDGER, line) for line in found]


def test_a_missing_durations_file_is_flagged_naming_the_full_refresh(fixture):
    (fixture / LEDGER).unlink()

    assert scan(fixture) == [LEDGER + ": missing" + FULL]


def test_a_failed_suites_list_is_one_all_sh_line_and_no_line_is_judged(fixture):
    write(fixture, "scripts/test/all.sh", "suites=()")
    appended(fixture / LEDGER, "10\t20\tgone\tabc")

    assert scan(fixture) == ["scripts/test/all.sh: %s/scripts/test/all.sh holds an empty suites"
                             " list" % fixture]


def test_a_failed_fingerprinting_is_one_line_and_no_line_is_judged(fixture):
    (fixture / "scripts/test/orch/harness.sh").unlink()

    assert scan(fixture) == [LEDGER + ": could not fingerprint the test text, so no line is"
                                      " judged"]


def test_a_title_bash_s_read_drops_is_not_flagged(fixture):
    appended(fixture / "scripts/test/orch/a.sh", "# --- ---", "echo empty")

    assert scan(fixture) == []
