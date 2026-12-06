"""The help noun run in-process: `help` prints orch.sh's command list, byte
for byte the text of help/golden.txt - first captured from bash cmd_help's
`orch.sh help` before the bash noun was deleted, and now updated with each
edit to help.py's command list, so it pins the current text - whatever
arguments follow it, as cmd_help ignored them. The entries the deleted bash sections pinned are
checked here by name too, so a regenerated golden file cannot drop one
unnoticed."""
from __future__ import annotations

import itertools
import re
from pathlib import Path

import pytest

from orch import filed_finding
from orch import help as help_noun

GOLDEN = Path(__file__).resolve().parent / "help" / "golden.txt"


def help_text(capsys, *argv):
    """`orch.sh help <argv>` in-process: its stdout, after checking it exits 0
    and prints nothing on stderr."""
    assert help_noun.run(list(argv)) == 0
    out, err = capsys.readouterr()
    assert err == ""
    return out


@pytest.mark.parametrize("argv", [(), ("extra", "words")], ids=["bare", "ignored-arguments"])
def test_help_prints_the_golden_text_byte_for_byte(capsys, argv):
    assert help_text(capsys, *argv).encode("utf-8") == GOLDEN.read_bytes()


@pytest.mark.parametrize("entry", [
    "review begin", "review ci", "review file", "review terminal", "review retire",
    "finding-triage scan [--all] [<issue> | --pr <n>]",
    "--all: every open review:<severity> finding",
    "TAB <detail> TAB <state>",
    "finding-triage apply <issue> <close-fixed|wontfix> --comment-file <file>",
    "--category <bug|enhancement> --comment-file <file>",
    "issue publish", "pr publish", "pr release [--force] <title> <body-file>", "pr open",
    "ticket publish", "ticket next", "ticket close", "ticket reset",
    "branch retire", "branch create", "branch off", "redo review", "redo spec",
    "agent definition <agent>",
])
def test_help_documents_the_entry(capsys, entry):
    assert entry in help_text(capsys)


def test_help_gives_review_file_the_finding_s_parts_as_flags(capsys):
    """The severities and axes come from the Filed finding tables that review
    file reads (orch/filed_finding.py), so help names the ones review file
    takes."""
    severities = "|".join(filed_finding.FILED_SEVERITIES)
    axes = "|".join(filed_finding.FILED_AXES)
    out = help_text(capsys)
    lines = out.splitlines()
    first = next(i for i, line in enumerate(lines) if line.startswith("  review file "))

    assert ("review file <%s> <title> --axis <%s> --finding-file <f> --severity-reason <r>"
            " --location <<file>:<line>> --why <reason> [--spec-question <q>]"
            % (severities, axes)) in " ".join(out.split())
    assert "--body-file" not in "\n".join(lines[first:first + 4])


@pytest.mark.parametrize("synopsis", [
    "agent set <role> [--model <m>] [--effort <e>] [--global] [--host junie|antigravity]",
    "agent clear <role> [--model] [--effort] [--global] [--host junie|antigravity]",
    "agent get <role> [--host junie|antigravity]",
    "agent sync [--host junie|antigravity]",
])
def test_help_gives_the_agent_verbs_every_flag_host(capsys, synopsis):
    assert synopsis in " ".join(help_text(capsys).split())


def test_help_names_none_of_the_retired_loop_machinery(capsys):
    assert "loop-next" not in help_text(capsys)


@pytest.mark.parametrize("entry", ["phase advance", "redo review", "redo spec"])
def test_an_entry_naming_handoffs_names_them_by_role(capsys, entry):
    """#1066: the entry names each handoff by its role and points at handoff
    path for the file, so renaming a handoff file never leaves it stale."""
    lines = help_text(capsys).splitlines()
    first = next(i for i, line in enumerate(lines) if line.startswith("  %s " % entry))
    entry = [lines[first]] + list(itertools.takewhile(
        lambda line: line.startswith(" " * 30), lines[first + 1:]))
    text = " ".join(" ".join(entry).split())

    assert re.findall(r"[0-9]{2}-[a-z-]+\.md", text) == []
    assert "orch.sh handoff path" in text
