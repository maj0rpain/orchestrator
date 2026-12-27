"""The docs linter's orch.sh rules, orch.docs_lint.orch_sh, in process on
tmp_path roots: orch.sh resolved the documented way for a file's form, run
through bash, no <plugin root>/ placeholder, and orch-flow's skills-only stop
text copied word for word. Each test asserts only what a rule returns, save
the one that asserts what the helper uses_orch answers."""
from __future__ import annotations

import textwrap

import pytest

from conftest import unreadable, write
from orch.docs_lint.orch_sh import (scan_orch_bash, scan_orch_resolution,
                                    scan_plugin_root_placeholder, scan_stop_text, uses_orch)

ORCH_LINE = 'ORCH="${CLAUDE_PLUGIN_ROOT}/scripts/orch.sh"'
CC_DESC = "Does a thing. Claude Code only."
CC_STOP = ("If `orch.sh` is not there, stop: this is Claude Code only and needs the full"
           " orchestrator plugin (`/plugin install orchestrator@orchestrator`).")
STOP = ("If `orch.sh` is at none of these paths, stop: this is a skills-only install."
        " Install the full plugin (or as a Junie extension, which is unverified).")


RELATIVE = ("If `CLAUDE_PLUGIN_ROOT` is unset and the host gave this skill's directory, `ORCH` is"
            " `scripts/orch.sh` two directories above this skill's own directory (the plugin"
            " root).")
JUNIE = ("Otherwise run `ls \"$HOME\"/.junie/extensions/*/orchestrator/scripts/orch.sh`"
         " (the Junie CLI install).")
JUNIE_ONE = "If it prints one path, `ORCH` is that path."
JUNIE_MANY = "If it prints more than one, stop and show the human the paths."
JUNIE_LOOKUP = ("If `CLAUDE_PLUGIN_ROOT` is unset, run"
                " `ls \"$HOME\"/.junie/extensions/*/orchestrator/scripts/orch.sh`"
                " (the Junie CLI install).")
ROOT_FALLBACK = "If `CLAUDE_PLUGIN_ROOT` is unset, the plugin root is"
ROOT_RELATIVE = "two directories above this skill's own directory"
ROOT_JUNIE = "two directories above the `orch.sh` that `ls` printed"
PLUGIN_ROOT_FENCE = ("```", 'sed -n 1p "${CLAUDE_PLUGIN_ROOT}/agents/orch-fixer.md"', "```")
RUN = 'Run `bash "$ORCH" status`.'
# A CLAUDE_PLUGIN_ROOT outside every documented sentence, and its finding.
STRAY_ROOT = "Read `${CLAUDE_PLUGIN_ROOT}/docs`."
STRAY = ": CLAUDE_PLUGIN_ROOT outside the ORCH= line and its fallback"
UNREAD_RESOLUTION = ": could not be read, so its orch.sh resolution is unchecked"
UNREAD_STOP_TEXT = ": could not be read, so its skills-only stop text is unchecked"
UNREAD_PLACEHOLDERS = ": could not be read, so its <plugin root>/ placeholders is unchecked"


def documented_form(*without):
    """The documented cross-host orch.sh resolution, as lines, less each step
    in <without>."""
    return ["```", ORCH_LINE, "```"] + [step for step in (RELATIVE, JUNIE, JUNIE_ONE, JUNIE_MANY)
                                        if step not in without]


def cc_skill(root, description, *body):
    """The skill orch-cc under <root>, its frontmatter naming <description>,
    then a blank line and <body>."""
    write(root, "skills/orch-cc/SKILL.md", "---", "name: orch-cc", "description: " + description,
          "---", "", *body)


# --- orch.sh resolution (#123) ------------------------------------------------

@pytest.mark.parametrize("lines, finding", [
    (["Run `${CLAUDE_PLUGIN_ROOT}/scripts/orch.sh status`."],
     "CLAUDE_PLUGIN_ROOT outside the ORCH= line and its fallback"),
    (["```", ORCH_LINE, "```", RELATIVE], "uses orch.sh without the Junie step"),
    (documented_form(RELATIVE), "uses orch.sh without the relative step"),
    (documented_form(JUNIE_ONE) + [JUNIE_ONE], "resolves orch.sh out of the documented order"),
    (documented_form()[3:], "uses orch.sh without the ORCH= line"),
    (list(PLUGIN_ROOT_FENCE) + [ROOT_FALLBACK + " " + ROOT_RELATIVE + "."],
     "names the plugin root without the Junie step"),
    (list(PLUGIN_ROOT_FENCE) + [ROOT_FALLBACK + " found as for `ORCH`:",
                                ROOT_JUNIE + ", else " + ROOT_RELATIVE + "."],
     "names the plugin root out of the documented order"),
], ids=["bare variable", "no Junie step", "no relative step", "steps out of order",
        "no ORCH= line", "fallback with no Junie step", "Junie before relative"])
def test_a_command_off_the_cross_host_form_is_flagged(tmp_path, lines, finding):
    write(tmp_path, "commands/orch.md", *lines)

    assert finding.join(["commands/orch.md: ", ""]) in scan_orch_resolution(str(tmp_path))


@pytest.mark.parametrize("lines", [
    documented_form(),
    documented_form() + list(PLUGIN_ROOT_FENCE) + [
        ROOT_FALLBACK + " found as for `ORCH`:",
        ROOT_RELATIVE + " when the host gave it, else " + ROOT_JUNIE + "."],
    ["Does nothing that needs the plugin."],
], ids=["documented form", "plugin-root path with its fallback", "no orch.sh"])
def test_a_command_on_the_cross_host_form_is_spared(tmp_path, lines):
    write(tmp_path, "commands/orch.md", *lines)

    assert scan_orch_resolution(str(tmp_path)) == []


def test_the_documented_form_wrapped_at_80_columns_is_spared(tmp_path):
    flowed = textwrap.fill(" ".join(documented_form()[3:]), 80, break_on_hyphens=False)
    write(tmp_path, "commands/orch.md", *documented_form()[:3], flowed)

    assert scan_orch_resolution(str(tmp_path)) == []


def test_a_reference_file_is_spared_the_orch_block_but_held_to_the_plugin_root_sentence(
        tmp_path):
    write(tmp_path, "skills/orch-x/SKILL.md", *documented_form())
    write(tmp_path, "skills/orch-x/ref.md", RUN)
    write(tmp_path, "skills/orch-x/root-ref.md", *PLUGIN_ROOT_FENCE,
          ROOT_FALLBACK + " " + ROOT_RELATIVE + ".")

    assert scan_orch_resolution(str(tmp_path)) == [
        "skills/orch-x/root-ref.md: names the plugin root without the Junie step"]


def test_a_skill_md_whose_sibling_reference_file_uses_orch_must_carry_the_orch_line(tmp_path):
    write(tmp_path, "skills/orch-sib/SKILL.md", "# Sib", "", "Read ref.md.")
    write(tmp_path, "skills/orch-sib/ref.md", RUN)

    assert "skills/orch-sib/SKILL.md: uses orch.sh without the ORCH= line" in (
        scan_orch_resolution(str(tmp_path)))


def test_a_marked_skill_and_its_reference_file_on_the_claude_code_only_form_are_spared(
        tmp_path):
    cc_skill(tmp_path, CC_DESC, "```", ORCH_LINE, "```", CC_STOP, RUN)
    write(tmp_path, "skills/orch-cc/ref.md", RUN)
    assert scan_orch_resolution(str(tmp_path)) == []

    cc_skill(tmp_path, CC_DESC, "Does nothing that needs the plugin.")
    write(tmp_path, "skills/orch-cc/ref.md", "Nor does this.")
    assert scan_orch_resolution(str(tmp_path)) == []


@pytest.mark.parametrize("body, findings", [
    ([JUNIE_LOOKUP, RUN], ["CLAUDE_PLUGIN_ROOT outside the ORCH= line",
                           "Claude Code only skill carries the Junie lookup",
                           "uses orch.sh without the ORCH= line"]),
    ([RUN], ["uses orch.sh without the ORCH= line"]),
    (["Read `${CLAUDE_PLUGIN_ROOT}/scripts/orch.sh`."],
     ["CLAUDE_PLUGIN_ROOT outside the ORCH= line", "uses orch.sh without the ORCH= line"]),
    ([ROOT_FALLBACK + " two directories above this skill."],
     ["CLAUDE_PLUGIN_ROOT outside the ORCH= line"]),
], ids=["Junie lookup", "no ORCH= line", "variable outside the ORCH= line",
        "plugin-root fallback sentence"])
def test_a_marked_skill_off_the_claude_code_only_form_is_flagged(tmp_path, body, findings):
    cc_skill(tmp_path, CC_DESC, *body)

    assert scan_orch_resolution(str(tmp_path)) == [
        "skills/orch-cc/SKILL.md: " + finding for finding in findings]


def test_a_marked_skills_reference_file_carrying_the_junie_lookup_is_flagged(tmp_path):
    cc_skill(tmp_path, CC_DESC, "```", ORCH_LINE, "```", CC_STOP, RUN)
    write(tmp_path, "skills/orch-cc/ref.md", JUNIE)

    assert scan_orch_resolution(str(tmp_path)) == [
        "skills/orch-cc/ref.md: Claude Code only skill carries the Junie lookup"]


@pytest.mark.parametrize("description, body", [
    ("Claude Code only. Does a thing.", ()),
    ("Does a thing.", ("description: Does a thing. Claude Code only.",)),
], ids=["marker not at the end", "marker in the body"])
def test_a_skill_not_marked_in_its_frontmatter_is_held_to_the_cross_host_form(
        tmp_path, description, body):
    cc_skill(tmp_path, description, *body, "```", ORCH_LINE, "```", RUN)

    assert "skills/orch-cc/SKILL.md: uses orch.sh without the Junie step" in (
        scan_orch_resolution(str(tmp_path)))


def test_a_command_whose_description_ends_in_the_marker_is_held_to_the_cross_host_form(
        tmp_path):
    write(tmp_path, "commands/orch.md", "---", "description: " + CC_DESC, "---", "",
          "```", ORCH_LINE, "```", RUN)

    assert "commands/orch.md: uses orch.sh without the Junie step" in (
        scan_orch_resolution(str(tmp_path)))


def test_an_unreadable_skill_file_or_command_is_reported_in_place_of_its_resolution(
        tmp_path, monkeypatch):
    write(tmp_path, "skills/a/SKILL.md", STRAY_ROOT)
    skill = write(tmp_path, "skills/b/SKILL.md", STRAY_ROOT)
    command = write(tmp_path, "commands/b.md", STRAY_ROOT)
    write(tmp_path, "commands/c.md", STRAY_ROOT, "\0")
    write(tmp_path, "commands/d.md", raw="")
    unreadable(monkeypatch, str(skill), str(command))

    assert scan_orch_resolution(str(tmp_path)) == [
        "skills/a/SKILL.md" + STRAY,
        "skills/b/SKILL.md" + UNREAD_RESOLUTION,
        "commands/b.md" + UNREAD_RESOLUTION,
        "commands/c.md" + STRAY]


def test_an_unreadable_skill_md_is_reported_alone_and_its_sibling_is_not_judged(
        tmp_path, monkeypatch):
    skill = write(tmp_path, "skills/a/SKILL.md", "Read ref.md.")
    write(tmp_path, "skills/a/ref.md", RUN, STRAY_ROOT)
    unreadable(monkeypatch, str(skill))

    assert scan_orch_resolution(str(tmp_path)) == ["skills/a/SKILL.md" + UNREAD_RESOLUTION]


def test_an_unreadable_sibling_counts_as_not_naming_orch_sh(tmp_path, monkeypatch):
    write(tmp_path, "skills/a/SKILL.md", "Read ref.md.")
    sibling = write(tmp_path, "skills/a/ref.md", RUN)
    unreadable(monkeypatch, str(sibling))

    assert scan_orch_resolution(str(tmp_path)) == ["skills/a/ref.md" + UNREAD_RESOLUTION]


def test_a_skill_md_with_an_unreadable_sibling_is_judged_on_its_readable_ones(
        tmp_path, monkeypatch):
    write(tmp_path, "skills/a/SKILL.md", "Read ref.md and run.md.")
    sibling = write(tmp_path, "skills/a/ref.md", "Unread.")
    write(tmp_path, "skills/a/run.md", RUN)
    unreadable(monkeypatch, str(sibling))

    assert scan_orch_resolution(str(tmp_path)) == [
        "skills/a/SKILL.md: uses orch.sh without the ORCH= line",
        "skills/a/SKILL.md: uses orch.sh without the relative step",
        "skills/a/SKILL.md: uses orch.sh without the Junie step",
        "skills/a/SKILL.md: uses orch.sh without the one-install step",
        "skills/a/SKILL.md: uses orch.sh without the stop on several Junie installs",
        "skills/a/SKILL.md: resolves orch.sh out of the documented order",
        "skills/a/ref.md" + UNREAD_RESOLUTION]


def test_a_skill_md_and_its_sibling_that_are_both_unreadable_are_each_reported(
        tmp_path, monkeypatch):
    skill = write(tmp_path, "skills/a/SKILL.md", RUN)
    sibling = write(tmp_path, "skills/a/ref.md", RUN)
    unreadable(monkeypatch, str(skill), str(sibling))

    assert scan_orch_resolution(str(tmp_path)) == [
        "skills/a/SKILL.md" + UNREAD_RESOLUTION, "skills/a/ref.md" + UNREAD_RESOLUTION]


def test_a_reference_file_with_no_skill_md_beside_it_is_held_to_the_cross_host_form(tmp_path):
    write(tmp_path, "skills/a/ref.md", STRAY_ROOT)

    assert scan_orch_resolution(str(tmp_path)) == ["skills/a/ref.md" + STRAY]


def test_a_reference_file_beside_an_empty_skill_md_is_held_to_the_cross_host_form(tmp_path):
    write(tmp_path, "skills/a/SKILL.md", raw="")
    write(tmp_path, "skills/a/ref.md", STRAY_ROOT)

    assert scan_orch_resolution(str(tmp_path)) == ["skills/a/ref.md" + STRAY]


def test_a_reference_file_whose_marked_skill_md_holds_a_nul_byte_keeps_the_claude_code_only_form(
        tmp_path):
    cc_skill(tmp_path, CC_DESC, "```", ORCH_LINE, "```", "\0")
    write(tmp_path, "skills/orch-cc/ref.md", JUNIE)

    assert scan_orch_resolution(str(tmp_path)) == [
        "skills/orch-cc/ref.md: Claude Code only skill carries the Junie lookup"]


@pytest.mark.parametrize("text, uses", [("orch.sh", True), ("$ORCH", True),
                                        ("orch dot sh, or ORCH", False)])
def test_a_file_uses_orch_when_it_holds_either_spelling_alone(tmp_path, text, uses):
    assert uses_orch(str(write(tmp_path, "a.md", text))) is uses


# --- orch.sh run through bash (#142) ------------------------------------------

def test_orch_sh_run_without_bash_is_flagged_in_every_skill_and_doc_scanned(tmp_path):
    write(tmp_path, "skills/orch-x/SKILL.md", 'Run `bash "$ORCH" status`.', 'Run `"$ORCH" doctor`.')
    write(tmp_path, "skills/orch-x/ref.md", 'Run `"$ORCH" doctor`.')
    write(tmp_path, "commands/x.md", 'Run `$ORCH status`.')
    write(tmp_path, "README.md", "Run `${ORCH} status`.")
    write(tmp_path, "CONTRIBUTING.md", "Run `${ORCH} status`.")
    write(tmp_path, "docs/how-it-works.md", "Then `${ORCH} doctor`.")
    write(tmp_path, "docs/junie/README.md", "Run `${ORCH} status`.")
    write(tmp_path, "docs/antigravity/README.md", 'Run `bash "$ORCH" a` then `"$ORCH" b`.')
    write(tmp_path, "docs/host-capabilities.md", "Run `$ORCH`.")

    assert scan_orch_bash(str(tmp_path)) == [
        'skills/orch-x/SKILL.md:2: runs orch.sh without bash: Run `"$ORCH" doctor`.',
        'skills/orch-x/ref.md:1: runs orch.sh without bash: Run `"$ORCH" doctor`.',
        "commands/x.md:1: runs orch.sh without bash: Run `$ORCH status`.",
        "README.md:1: runs orch.sh without bash: Run `${ORCH} status`.",
        "CONTRIBUTING.md:1: runs orch.sh without bash: Run `${ORCH} status`.",
        "docs/how-it-works.md:1: runs orch.sh without bash: Then `${ORCH} doctor`.",
        "docs/junie/README.md:1: runs orch.sh without bash: Run `${ORCH} status`.",
        'docs/antigravity/README.md:1: runs orch.sh without bash: Run ` a` then `"$ORCH" b`.',
        "docs/host-capabilities.md:1: runs orch.sh without bash: Run `$ORCH`.",
    ]


def test_bash_runs_of_orch_other_names_and_unscanned_docs_are_spared(tmp_path):
    write(tmp_path, "skills/orch-x/SKILL.md", 'Run `bash "$ORCH" status`.', "Set $ORCH_SH or $ORCHX.")
    write(tmp_path, "docs/other.md", 'Run `"$ORCH" doctor`.')

    assert scan_orch_bash(str(tmp_path)) == []


# A file of each kind the bash rule judges, in the order it judges them.
BASH_JUDGED = ("skills/orch-x/SKILL.md", "commands/x.md", "README.md")
BASHLESS = ":1: runs orch.sh without bash: Run `$ORCH status`."


@pytest.mark.parametrize("unread", BASH_JUDGED)
def test_an_unreadable_file_draws_its_orch_sh_runs_unread_line_alone_at_its_place(
        tmp_path, monkeypatch, unread):
    for name in BASH_JUDGED:
        write(tmp_path, name, "Run `$ORCH status`.")
    unreadable(monkeypatch, str(tmp_path / unread))

    assert scan_orch_bash(str(tmp_path)) == [
        name + (": could not be read, so its orch.sh runs is unchecked" if name == unread
                else BASHLESS) for name in BASH_JUDGED]


@pytest.mark.parametrize("binary", BASH_JUDGED)
def test_a_file_holding_a_nul_byte_is_flagged_for_its_orch_sh_run_as_it_is_without_it(
        tmp_path, binary):
    write(tmp_path, binary, "Run `$ORCH status`.", "\0")

    assert scan_orch_bash(str(tmp_path)) == [binary + BASHLESS]


def test_an_empty_file_runs_no_orch_sh(tmp_path):
    write(tmp_path, "skills/orch-x/SKILL.md", raw="")
    write(tmp_path, "README.md", "Run `$ORCH status`.")

    assert scan_orch_bash(str(tmp_path)) == ["README.md" + BASHLESS]


# --- <plugin root>/ placeholders (#155) ---------------------------------------

def test_a_plugin_root_placeholder_in_a_skill_a_command_or_a_reference_file_is_flagged(
        tmp_path):
    write(tmp_path, "skills/orch-x/SKILL.md", "Read `<plugin root>/agents/orch-fixer.md`.")
    write(tmp_path, "commands/x.md", "Run `<plugin root>/scripts/orch.sh`.")
    write(tmp_path, "skills/orch-x/ref.md", "Fine.", "Read `<plugin root>/agents/orch-fixer.md`.")

    assert scan_plugin_root_placeholder(str(tmp_path)) == [
        "skills/orch-x/SKILL.md:1: <plugin root>/ placeholder",
        "skills/orch-x/ref.md:2: <plugin root>/ placeholder",
        "commands/x.md:1: <plugin root>/ placeholder",
    ]


def test_an_unreadable_skill_file_or_command_is_reported_in_place_of_its_placeholders(
        tmp_path, monkeypatch):
    placeholder = "Read `<plugin root>/agents/orch-fixer.md`."
    write(tmp_path, "skills/a/SKILL.md", placeholder)
    skill = write(tmp_path, "skills/b/SKILL.md", placeholder)
    command = write(tmp_path, "commands/b.md", placeholder)
    write(tmp_path, "commands/c.md", placeholder, "\0")
    write(tmp_path, "commands/d.md", raw="")
    unreadable(monkeypatch, str(skill), str(command))

    assert scan_plugin_root_placeholder(str(tmp_path)) == [
        "skills/a/SKILL.md:1: <plugin root>/ placeholder",
        "skills/b/SKILL.md" + UNREAD_PLACEHOLDERS,
        "commands/b.md" + UNREAD_PLACEHOLDERS,
        "commands/c.md:1: <plugin root>/ placeholder"]


def test_a_root_naming_the_plugin_root_through_its_variable_is_spared(tmp_path):
    write(tmp_path, "skills/orch-x/SKILL.md", 'Read `"${CLAUDE_PLUGIN_ROOT}/agents/a.md"`.')
    write(tmp_path, "commands/x.md", "Names the <plugin root> without a path.")

    assert scan_plugin_root_placeholder(str(tmp_path)) == []


# --- skills-only stop text (#128, #121) ---------------------------------------

def test_a_skill_whose_stop_text_drifts_or_is_missing_is_flagged_and_a_copy_spared(tmp_path):
    write(tmp_path, "skills/orch-flow/SKILL.md", STOP)
    write(tmp_path, "skills/orch-same/SKILL.md", "Intro.", STOP, "Outro.")
    write(tmp_path, "skills/orch-drift/SKILL.md", STOP.replace("the full plugin", "it all"))
    write(tmp_path, "skills/orch-none/SKILL.md", "No stop text here.")
    write(tmp_path, "skills/orch-flow/ref.md", "No stop text in a reference file.")

    assert scan_stop_text(str(tmp_path)) == [
        "skills/orch-drift/SKILL.md: skills-only stop text differs from orch-flow's",
        "skills/orch-none/SKILL.md: skills-only stop text differs from orch-flow's",
    ]


def test_orch_flow_with_no_stop_text_to_match_is_flagged_alone(tmp_path):
    write(tmp_path, "skills/orch-flow/SKILL.md", "No stop text here.")
    write(tmp_path, "skills/orch-other/SKILL.md", STOP)

    assert scan_stop_text(str(tmp_path)) == [
        "skills/orch-flow/SKILL.md: carries no skills-only stop text"]


def test_any_wording_between_the_anchor_lines_passes_when_copied_word_for_word(tmp_path):
    stop = ("If `orch.sh` is at none of these paths, stop and install it whole",
            "(the Junie route, which is unverified).")
    write(tmp_path, "skills/orch-flow/SKILL.md", *stop)
    write(tmp_path, "skills/orch-same/SKILL.md", "Other text.", *stop)

    assert scan_stop_text(str(tmp_path)) == []


def test_a_claude_code_only_skill_is_skipped_and_flagged_when_it_carries_any_stop_text(
        tmp_path):
    write(tmp_path, "skills/orch-flow/SKILL.md", STOP)
    cc_skill(tmp_path, CC_DESC, "```", ORCH_LINE, "```", CC_STOP)
    assert scan_stop_text(str(tmp_path)) == []

    cc_skill(tmp_path, CC_DESC, STOP)
    assert scan_stop_text(str(tmp_path)) == [
        "skills/orch-cc/SKILL.md: Claude Code only skill carries skills-only stop text"]

    cc_skill(tmp_path, CC_DESC, "If `orch.sh` is at none of these paths, reinstall"
             " (which is unverified).")
    assert scan_stop_text(str(tmp_path)) == [
        "skills/orch-cc/SKILL.md: Claude Code only skill carries skills-only stop text"]


def test_a_missing_orch_flow_skill_is_reported_alone(tmp_path):
    write(tmp_path, "skills/orch-other/SKILL.md", STOP)

    assert scan_stop_text(str(tmp_path)) == ["skills/orch-flow/SKILL.md: missing"]


def test_an_unreadable_orch_flow_skill_is_reported_alone(tmp_path, monkeypatch):
    write(tmp_path, "skills/orch-flow/SKILL.md", STOP)
    write(tmp_path, "skills/orch-none/SKILL.md", "No stop text here.")
    unreadable(monkeypatch, str(tmp_path / "skills/orch-flow/SKILL.md"))

    assert scan_stop_text(str(tmp_path)) == ["skills/orch-flow/SKILL.md" + UNREAD_STOP_TEXT]


def test_an_unreadable_skill_beside_orch_flow_is_reported_in_place_of_its_stop_text(
        tmp_path, monkeypatch):
    write(tmp_path, "skills/orch-flow/SKILL.md", STOP)
    for name in ("orch-a", "orch-b", "orch-c"):
        write(tmp_path, "skills/%s/SKILL.md" % name, "No stop text here.")
    unreadable(monkeypatch, str(tmp_path / "skills/orch-b/SKILL.md"))

    assert scan_stop_text(str(tmp_path)) == [
        "skills/orch-a/SKILL.md: skills-only stop text differs from orch-flow's",
        "skills/orch-b/SKILL.md" + UNREAD_STOP_TEXT,
        "skills/orch-c/SKILL.md: skills-only stop text differs from orch-flow's"]
