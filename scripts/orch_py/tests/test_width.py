"""The 80-column line-width rule, orch.width: run in-process on fixture
trees built in tmp_path, through the module's findings functions and
main(argv), and end to end through scripts/dev/width.py. Every fixture case
of the rule lives here, with the per-file form, open state not leaking
between files, the root scan's order and the usage exits. Each test asserts only what a run prints and the exit it
returns."""
from __future__ import annotations

import os
import runpy
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import (died_of, foreign_imports, git_repo, has_locale, needs_stdlib_module_names,
                      write)
from orch import width
from orch.git import Git

ENTRY = Path(__file__).resolve().parents[2] / "dev" / "width.py"
USAGE = "width.py: usage: width.py [--root <dir>] <file>... | width.py --root <dir>\n"


def wide_line(prefix, n):
    """<prefix> padded with x to <n> characters."""
    return prefix + "x" * (n - len(prefix))


def scan(root):
    """The root scan's findings of <root>, as text lines."""
    return [line.decode() for line in width.root_findings(str(root))]


def run_main(capsysbinary, *argv):
    """main(<argv>) in-process: (exit status, stdout, stderr), the output as
    text."""
    status = width.main(list(argv))
    out, err = capsysbinary.readouterr()
    return status, out.decode(), err.decode()


def past(rel, line, cols):
    """The finding the rule prints for line <line> of <rel> at <cols>."""
    return "%s:%d: %d columns, past 80" % (rel, line, cols)


# --- the column count and the shell rule -------------------------------------------


def test_a_covered_markdown_line_of_81_columns_is_flagged_and_one_of_80_spared(tmp_path):
    write(tmp_path, "skills/orch-a/SKILL.md",
          "# A", "", wide_line("Some prose ", 81), wide_line("Some prose ", 80))

    assert scan(tmp_path) == [past("skills/orch-a/SKILL.md", 3, 81)]


def test_a_whole_line_shell_comment_is_flagged_its_code_trailing_comment_and_shebang_spared(
        tmp_path):
    write(tmp_path, "scripts/orch/a.sh",
          wide_line("#!/usr/bin/env bash # a shebang ", 90),
          wide_line("  # a whole-line comment ", 81),
          wide_line('echo "a code line" ', 81),
          wide_line("echo hi  # a trailing comment ", 90))

    assert scan(tmp_path) == [past("scripts/orch/a.sh", 2, 81)]


def heredoc_case(opener, terminator):
    """A heredoc holding an over-long # line, then an over-long comment after
    its terminator: its four lines."""
    return ["cat " + opener, wide_line("# inside the heredoc body ", 90), terminator,
            wide_line("# after the heredoc ", 90)]


def test_heredoc_bodies_of_each_opener_are_spared_and_comments_after_their_terminators_flagged(
        tmp_path):
    write(tmp_path, "scripts/orch/heredoc.sh",
          *heredoc_case("<<EOF", "EOF"), *heredoc_case("<<'END'", "END"),
          *heredoc_case('<<"X1"', "X1"), *heredoc_case("<<-EOF", "\tEOF"),
          'grep -q y <<<"$v"', wide_line("# after a herestring ", 90))

    assert scan(tmp_path) == [past("scripts/orch/heredoc.sh", n, 90) for n in (4, 8, 12, 16, 18)]


def test_a_comment_after_a_quoted_heredoc_word_is_flagged_one_in_a_multi_line_string_spared(
        tmp_path):
    write(tmp_path, "scripts/orch/quoted.sh",
          "echo \"cat <<'EOF' is quoted, no heredoc\"",
          wide_line("# after a quoted <<EOF ", 90),
          'awk "', wide_line("# inside a multi-line string ", 90), '"')

    assert scan(tmp_path) == [past("scripts/orch/quoted.sh", 2, 90)]


def test_shellcheck_directives_and_a_one_token_shell_comment_are_spared(tmp_path):
    write(tmp_path, "scripts/orch/exempt.sh",
          "#!/usr/bin/env bash",
          wide_line("# shellcheck disable=SC2016 because of a reason ", 90),
          wide_line("#shellcheck source=setup.sh ", 90),
          wide_line("  # ", 90))

    assert scan(tmp_path) == []


# --- the Markdown exemptions ----------------------------------------------------------


def test_markdown_exemptions_spare_their_lines_and_a_mid_document_rule_ends_nothing(tmp_path):
    write(tmp_path, "agents/orch-x.md",
          "---", wide_line("description: a long one ", 90), "---",     # frontmatter, 1-3
          "```", wide_line("some code ", 90), "```",                    # 4-6
          "  ~~~", wide_line("some code ", 90), "  ~~~",                # 7-9
          wide_line("| a | table row ", 90),                            # 10
          wide_line("See http://example.com for ", 90),                 # 11
          wide_line("See https://example.com for ", 90),                # 12
          wide_line("", 90),                                            # 13
          wide_line("  - ", 90),                                        # 14
          wide_line("12. ", 90),                                        # 15
          wide_line("## ", 90),                                         # 16
          "---", wide_line("Some prose ", 81))                          # 17-18

    assert scan(tmp_path) == [past("agents/orch-x.md", 18, 81)]


def test_an_unclosed_frontmatter_spares_the_rest_of_its_file(tmp_path):
    write(tmp_path, "docs/a.md", "---", wide_line("title: ", 90), wide_line("Some prose ", 90))

    assert scan(tmp_path) == []


def test_a_rule_that_is_not_line_one_opens_no_frontmatter(tmp_path):
    write(tmp_path, "docs/a.md", "", "---", wide_line("Some prose ", 90), "---")

    assert scan(tmp_path) == [past("docs/a.md", 3, 90)]


CODE, PROSE = object(), object()


def fence_case(root, name, *lines):
    """docs/<name>.md holding <lines>, CODE and PROSE standing for an
    over-long code line and an over-long prose line."""
    stand_ins = {CODE: wide_line("some code ", 90), PROSE: wide_line("Some prose ", 81)}
    write(root, "docs/%s.md" % name, *(stand_ins.get(line, line) for line in lines))


@pytest.mark.parametrize("name, lines, prose_line", [
    ("nest4", ("````", "```", CODE, "```", "````", PROSE), 6),
    ("nest4odd", ("````", "```", CODE, "````", PROSE), 5),
    ("info3", ("```", "```bash", CODE, "```", PROSE), 5),
    ("tilde4", ("~~~~", "~~~", CODE, "~~~~", PROSE), 5),
    ("trail4", ("````", "```", CODE, "````   ", PROSE), 5),
    ("crclose", ("```", CODE, "```\r", PROSE), 4),
    ("longclose", ("```", CODE, "````", PROSE), 4),
    ("deep", ("   ```", CODE, "   ````", PROSE), 4),
], ids=["a four-backtick fence holding three-backtick lines",
        "a four-backtick fence with an odd number of inner fences",
        "a fence holding a run followed by an info string",
        "a four-tilde fence holding a three-tilde line",
        "a closer with trailing spaces",
        "a closer ending in a CR",
        "a fence closed by a longer run",
        "a fence opened three spaces deep, closed by a longer run"])
def test_a_fence_keeps_its_code_exempt_and_closes_only_on_its_own_closer(
        tmp_path, name, lines, prose_line):
    fence_case(tmp_path, name, *lines)

    assert scan(tmp_path) == [past("docs/%s.md" % name, prose_line, 81)]


@pytest.mark.parametrize("opener", ["    ```", "\t```"],
                         ids=["indented four spaces", "indented by a tab"])
def test_a_fence_like_line_indented_past_three_spaces_opens_no_fence(tmp_path, opener):
    fence_case(tmp_path, "a", opener, PROSE)

    assert scan(tmp_path) == [past("docs/a.md", 2, 81)]


def test_a_closer_like_line_indented_four_spaces_leaves_its_fence_open(tmp_path):
    fence_case(tmp_path, "a", "```", "    ```", CODE, "```", PROSE)

    assert scan(tmp_path) == [past("docs/a.md", 5, 81)]


def test_a_fence_like_line_inside_frontmatter_opens_no_fence(tmp_path):
    fence_case(tmp_path, "a", "---", "```", "---", PROSE)

    assert scan(tmp_path) == [past("docs/a.md", 4, 81)]


def test_a_markdown_file_holding_bytes_invalid_in_utf_8_keeps_its_fence_exemption(tmp_path):
    code = b"some code \xff".ljust(90, b"x")
    prose = b"Some prose \xff".ljust(81, b"x")
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "a.md").write_bytes(b"\n".join([b"```", code, b"```", prose]) + b"\n")

    assert scan(tmp_path) == [past("docs/a.md", 4, 81)]


def test_an_80_character_line_of_multi_byte_characters_is_one_column_each(tmp_path):
    write(tmp_path, "docs/a.md", "Prose " + "→" * 74, "Prose " + "→" * 75)

    assert scan(tmp_path) == [past("docs/a.md", 2, 81)]


# --- coverage --------------------------------------------------------------------------


def coverage_tree(root):
    """An over-long prose line in each of a covered and an uncovered place
    under <root>."""
    for rel in ("README.md", "commands/c.md", "docs/adr/0001-a.md", "CHANGELOG.md",
                "changelog.d/12.md", ".out-of-scope/x.md"):
        write(root, rel, wide_line("Some prose ", 81))


def test_the_root_readme_commands_and_adrs_are_covered_changelog_and_out_of_scope_spared(
        tmp_path):
    coverage_tree(tmp_path)

    assert scan(tmp_path) == [past("README.md", 1, 81), past("commands/c.md", 1, 81),
                              past("docs/adr/0001-a.md", 1, 81)]


def every_fixture_case(root):
    """Every fixture case above, in one tree under <root>."""
    write(root, "skills/orch-a/SKILL.md", "# A", "", wide_line("Some prose ", 81))
    write(root, "scripts/orch/a.sh", wide_line("  # a whole-line comment ", 81),
          wide_line('echo "a code line" ', 81))
    write(root, "scripts/orch/heredoc.sh", *heredoc_case("<<EOF", "EOF"))
    write(root, "agents/orch-x.md", "---", wide_line("description: ", 90), "---",
          "```", wide_line("some code ", 90), "```", wide_line("Some prose ", 81))
    fence_case(root, "nest4", "````", "```", CODE, "```", "````", PROSE)
    coverage_tree(root)


def test_the_per_file_form_given_every_fixture_file_prints_what_a_root_scan_prints(tmp_path):
    every_fixture_case(tmp_path)
    files = sorted(str(path) for path in tmp_path.rglob("*") if path.is_file())

    assert sorted(width.files_findings(files, root=str(tmp_path))) == \
        sorted(width.root_findings(str(tmp_path)))


def test_the_per_file_form_given_an_uncovered_file_prints_nothing(tmp_path, capsysbinary):
    coverage_tree(tmp_path)

    assert run_main(capsysbinary, "--root", str(tmp_path), str(tmp_path / "CHANGELOG.md")) == (
        0, "", "")


def test_the_per_file_form_without_root_takes_coverage_from_the_file_s_own_repo(
        tmp_path, capsysbinary, monkeypatch):
    repo = tmp_path / "repo"
    git_repo(repo)
    write(repo, "docs/a.md", wide_line("Some prose ", 81))
    write(repo, "notes/a.md", wide_line("Some prose ", 81))
    monkeypatch.chdir(repo / "notes")

    assert run_main(capsysbinary, str(repo / "docs/a.md"), "../notes/a.md", "../docs/a.md") == (
        0, past("docs/a.md", 1, 81) + "\n" + past("docs/a.md", 1, 81) + "\n", "")


@pytest.fixture
def looked_up(monkeypatch):
    """Every path Git.toplevel_at is asked about, recorded as each lookup
    passes through to the real method."""
    paths = []
    toplevel_at = Git.toplevel_at

    def recording(self, path):
        paths.append(path)
        return toplevel_at(self, path)

    monkeypatch.setattr(Git, "toplevel_at", recording)
    yield paths


def test_the_per_file_form_without_root_looks_up_each_physical_directory_s_repo_once(
        tmp_path, looked_up):
    repo = tmp_path / "repo"
    git_repo(repo)
    for rel in ("docs/a.md", "docs/b.md", "skills/c.md"):
        write(repo, rel, wide_line("Some prose ", 81))
    for rel in ("loose/docs/d.md", "loose/docs/e.md"):
        write(tmp_path, rel, wide_line("Some prose ", 81))
    (tmp_path / "link").symlink_to(repo / "docs")
    files = [repo / "docs/a.md", repo / "docs/b.md", repo / "skills/c.md",
             tmp_path / "loose/docs/d.md", tmp_path / "link/a.md", tmp_path / "loose/docs/e.md"]

    assert width.files_findings([str(file) for file in files]) == [
        past(rel, 1, 81).encode() for rel in ("docs/a.md", "docs/b.md", "skills/c.md",
                                              "docs/a.md")]
    assert len(looked_up) == 3


def test_the_per_file_form_with_a_root_looks_up_no_repo(tmp_path, looked_up):
    write(tmp_path, "docs/a.md", wide_line("Some prose ", 81))

    assert width.files_findings([str(tmp_path / "docs/a.md")], root=str(tmp_path)) == [
        past("docs/a.md", 1, 81).encode()]
    assert looked_up == []


def test_the_per_file_form_skips_a_file_in_no_repo_a_missing_or_non_regular_file_and_one_outside_root(
        tmp_path, capsysbinary):
    loose = tmp_path / "loose"
    write(loose, "docs/a.md", wide_line("Some prose ", 81))
    root = tmp_path / "root"
    (root / "docs" / "dir.md").mkdir(parents=True)

    assert run_main(capsysbinary, str(loose / "docs/a.md")) == (0, "", "")
    assert run_main(capsysbinary, "--root", str(root), str(root / "docs/missing.md"),
                    str(root / "docs/dir.md"), str(loose / "docs/a.md")) == (0, "", "")


def test_the_per_file_form_names_a_symlinked_file_by_its_own_name_the_root_scan_leaves_it_out(
        tmp_path):
    write(tmp_path, "elsewhere/real.md", wide_line("Some prose ", 81))
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "link.md").symlink_to("../elsewhere/real.md")

    assert width.files_findings([str(tmp_path / "docs/link.md")], root=str(tmp_path)) == [
        past("docs/link.md", 1, 81).encode()]
    assert scan(tmp_path) == []


def test_the_root_scan_leaves_out_a_symlinked_directory_as_find_does(tmp_path):
    write(tmp_path, "elsewhere/a.md", wide_line("Some prose ", 81))
    (tmp_path / "docs").symlink_to("elsewhere")

    assert scan(tmp_path) == []


def test_a_name_invalid_in_utf_8_is_checked_and_named_as_it_is(tmp_path):
    name = b"docs/\xff.md"
    write(tmp_path, "docs/x.md", wide_line("Some prose ", 81))
    os.rename(bytes(tmp_path / "docs/x.md"), os.fsencode(tmp_path) + b"/" + name)

    assert width.root_findings(str(tmp_path)) == [name + b":1: 81 columns, past 80"]


# --- a root scan over several files ----------------------------------------------------


def test_state_left_open_in_one_file_never_leaks_into_the_next_the_output_in_scan_order(
        tmp_path):
    write(tmp_path, "docs/a-fence.md", "```", "code never closed")
    write(tmp_path, "docs/b-after-fence.md", wide_line("Some prose ", 81))
    write(tmp_path, "docs/c-frontmatter.md", "---", "title: never closed")
    write(tmp_path, "docs/d-after-frontmatter.md", "---", "title: x", "---",
          wide_line("Some prose ", 81))
    write(tmp_path, "scripts/a-heredoc.sh", wide_line("# whole-line comment ", 90),
          wide_line("echo code ", 90), "cat <<EOF", "body")
    write(tmp_path, "scripts/b-after-heredoc.sh", wide_line("# after a heredoc file ", 90))
    write(tmp_path, "scripts/c-quote.sh", 'echo "never closed')
    write(tmp_path, "scripts/d-after-quote.sh", wide_line("# after a quote file ", 90))
    write(tmp_path, "scripts/e-empty.sh")
    write(tmp_path, "scripts/f-after-empty.sh", wide_line("# whole-line comment ", 90),
          wide_line("echo code ", 90))
    write(tmp_path, "skills/z.md", wide_line("Some prose ", 81))

    assert scan(tmp_path) == [
        past("docs/b-after-fence.md", 1, 81), past("docs/d-after-frontmatter.md", 4, 81),
        past("scripts/a-heredoc.sh", 1, 90), past("scripts/b-after-heredoc.sh", 1, 90),
        past("scripts/d-after-quote.sh", 1, 90), past("scripts/f-after-empty.sh", 1, 90),
        past("skills/z.md", 1, 81)]


def test_a_root_with_no_covered_file_prints_nothing_and_exits_0(tmp_path, capsysbinary):
    write(tmp_path, "CHANGELOG.md", wide_line("Some prose ", 90))

    assert run_main(capsysbinary, "--root", str(tmp_path)) == (0, "", "")


def test_the_root_scan_resolves_its_root_physically(tmp_path, capsysbinary):
    write(tmp_path, "real/docs/a.md", wide_line("Some prose ", 81))
    (tmp_path / "link").symlink_to("real")

    assert run_main(capsysbinary, "--root", str(tmp_path / "link")) == (
        0, past("docs/a.md", 1, 81) + "\n", "")


# --- the usage exits -------------------------------------------------------------------


@pytest.mark.parametrize("argv", [
    [], ["--root"], ["--root", "missing"], ["--root", "file.md"], ["-x", "file.md"],
    ["--", "file.md"], ["file.md", "-"],
], ids=["no root and no files", "--root with no argument", "--root of no directory",
        "--root of a file", "another option", "--", "a lone -"])
def test_a_bad_argument_prints_the_usage_line_and_exits_2(
        tmp_path, capsysbinary, monkeypatch, argv):
    monkeypatch.chdir(tmp_path)
    write(tmp_path, "file.md", wide_line("Some prose ", 90))

    assert run_main(capsysbinary, *argv) == (2, "", USAGE)


# --- the entry script ------------------------------------------------------------------


def run_entry(*argv, **env):
    """Runs `scripts/dev/width.py <argv>` as a command, with <env> over the
    environment: the finished process."""
    return subprocess.run(
        [str(ENTRY)] + list(argv), env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1", **env),
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)


def test_the_entry_prints_a_root_s_findings_at_exit_0_and_a_bad_argument_s_usage_at_exit_2(
        tmp_path):
    write(tmp_path, "docs/a.md", wide_line("Some prose ", 81))

    run = run_entry("--root", str(tmp_path))
    refused = run_entry("--bad")

    assert (run.returncode, run.stdout, run.stderr) == (
        0, past("docs/a.md", 1, 81).encode() + b"\n", b"")
    assert (refused.returncode, refused.stdout, refused.stderr) == (2, b"", USAGE.encode())


def collation_tree(root):
    """docs/B.md and docs/a.md, each holding an over-long line."""
    for name in ("B", "a"):
        write(root, "docs/%s.md" % name, wide_line("Some prose ", 81))


CODE_POINT_ORDER = (past("docs/B.md", 1, 81) + "\n" + past("docs/a.md", 1, 81) + "\n").encode()


@pytest.mark.parametrize("locale_name", ["C", "xx_NO.SUCH-LOCALE"],
                         ids=["LC_COLLATE=C", "a locale the machine lacks"])
def test_the_root_scan_runs_in_code_point_order_under_c_or_a_missing_locale(
        tmp_path, locale_name):
    # Code points put B (0x42) before a.
    collation_tree(tmp_path)

    run = run_entry("--root", str(tmp_path), LC_ALL="", LC_COLLATE=locale_name)

    assert (run.returncode, run.stdout) == (0, CODE_POINT_ORDER)


@pytest.mark.skipif(not has_locale("en_US.UTF-8"), reason="needs the en_US.UTF-8 locale")
def test_the_root_scan_runs_in_the_locale_s_collation(tmp_path):
    # en_US.UTF-8 puts a before B.
    collation_tree(tmp_path)

    run = run_entry("--root", str(tmp_path), LC_ALL="en_US.UTF-8")

    assert (run.returncode, run.stdout) == (
        0, (past("docs/a.md", 1, 81) + "\n" + past("docs/B.md", 1, 81) + "\n").encode())


def test_the_entry_below_python_3_9_prints_its_one_line_and_exits_1(
        tmp_path, monkeypatch, capsys):
    write(tmp_path, "docs/a.md", wide_line("Some prose ", 81))
    monkeypatch.setattr(sys, "argv", [str(ENTRY), "--root", str(tmp_path)])
    monkeypatch.setattr(sys, "version_info", (3, 8, 10, "final", 0))

    assert died_of(capsys, lambda: runpy.run_path(str(ENTRY), run_name="__main__")) == (
        1, "", "width.py: needs python3 3.9 or newer\n")


@needs_stdlib_module_names
def test_the_entry_and_its_module_import_only_the_standard_library_and_orch():
    files = [ENTRY, Path(width.__file__)]

    assert foreign_imports(files) == {}
