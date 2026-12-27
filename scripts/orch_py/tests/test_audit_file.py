"""`audit file --run <dir> <numbers>`, in-process against the gh fake's
store: the issues it files - title, body and labels, a run's **Related:**
lines - what it prints, the labels written only where one read of the repo's
labels shows them missing, and its refusals, each made before any write or
GitHub call; `audit file` in any other shape is refused with the audit usage
text, as the help's audit block names it. Every case runs with no temporary
directory to make a file in. The form run from another repository's
directory reads the handed checkout - a real repository - for its triage
label."""
from __future__ import annotations

import shutil
import tempfile

import pytest

from orch import audit
from orch.cli import run_context
from orch.git import Git
from orch.git_fake import FakeGit
from orch.help import HELP
from orch.markdown import unfenced_lines
from conftest import (
    AUDIT_FIXTURES, AUDIT_USAGE, GH_502, committed, edit, fake, git_repo, labels_doc, orch_audit,
    snapshot, write_files, write_labels_doc, writes_gh,
)

SHA = "0123456789abcdef0123456789abcdef01234567"


@pytest.fixture(autouse=True)
def no_temp_dir(tmp_path, monkeypatch):
    """Python's temporary directory pointed at one that does not exist, so
    a filing that needed a temporary file would fail."""
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path / "missing"))


def head_at(root):
    """The checkout at <root>, its HEAD SHA."""
    git = FakeGit(toplevel=str(root))
    git.seed("resolve_commit", "HEAD", answer=SHA)
    return git


@pytest.fixture(scope="module")
def labelled(tmp_path_factory):
    """A real checkout, built once for the module and before no_temp_dir
    points the temporary directory at a missing one: its triage-labels doc
    naming needs-triage "triage me", and one commit. Its path and that
    commit."""
    root = tmp_path_factory.mktemp("labelled") / "repo"
    git_repo(root)
    write_labels_doc(root, labels_doc(("needs-triage", "triage me")))
    return root, committed(root, {"a.txt": "a\n"}, "one")


class NoGh:
    """A gh adapter any call of fails the test: a refusal is made before
    any GitHub call."""

    def __getattr__(self, name):
        raise AssertionError("a refusal reached gh: " + name)


def refused(seed, root, capsys, *argv):
    """The exit code and stderr of `audit file <argv>`, which must refuse
    before any GitHub call, printing nothing on stdout."""
    code = orch_audit(head_at(root), "file", *argv, gh=NoGh())
    out, err = capsys.readouterr()
    assert out == ""
    return code, err


# --- a call in any other shape -------------------------------------------------


def test_the_retired_one_finding_form_is_refused_with_the_usage_writing_nothing(
        seed, store, root, tmp_path, capsys):
    finding = tmp_path / "finding.md"
    finding.write_text("A doc says --force is required.\n")

    assert refused(seed, root, capsys, "Docs name a flag that is gone",
                   "--category", "documentation", "--finding-file", str(finding),
                   "--location", "docs/a.md:12") == (1, AUDIT_USAGE)
    assert snapshot(store) == {}


def test_audit_file_with_no_argument_is_refused_with_the_usage(seed, store, root, capsys):
    assert refused(seed, root, capsys) == (1, AUDIT_USAGE)
    assert snapshot(store) == {}


def help_audit_entries():
    """The command lines of the help's audit block, in order."""
    return [line.strip() for line in HELP.split("\n") if line.startswith("  audit ")]


def test_the_help_s_audit_block_names_the_usage_s_three_forms_and_one_audit_file():
    usage_forms = [line.split("orch.sh ", 1)[1] for line in AUDIT_USAGE.splitlines()]

    assert help_audit_entries() == usage_forms == [
        "audit begin <code|docs|tests>",
        "audit report <dir> <out.html>",
        "audit file --run <dir> <numbers>",
    ]


# --- a run's picked findings: file --run ---------------------------------------

# The commit the run's record names: not HEAD, which has moved on since.
RECORDED = "abcdef0123456789abcdef0123456789abcdef01"
RANKED = """@@ scope the audit's scope
@@ areas 2
@@ top 1
Start here, because `a.sh` is hot.
@@ finding 1
From: area-1:1, area-1:2
Title: Latent bug in a.sh
Category: bug
Overlaps: 3
Evidence: restated <b>evidence</b>
@@ finding 2
From: area-2:1
Title: Deepen d.sh
Category: enhancement
@@ finding 3
Title: Whole finding with no source
Category: enhancement
Location: z.sh:4
Kind: inefficiency
Evidence: a `tick` and a fence:
```
Evidence: not a field
```
"""
# Finding 1's issue body once finding 3's issue is #41.
BODY_1 = (
    "**Kind:** latent bug\n\n**Evidence:** restated <b>evidence</b>\n\n"
    "**Confidence:** certain\n\n**Location:** `a.sh:1`\n\n**Location:** `b.sh:2-3`\n\n"
    "**Location:** `c.sh:9`\n\n**Audited at:** %s\n\n**Related:** #41\n\n" % RECORDED)


@pytest.fixture
def batch(tmp_path, seed):
    """An audit run's directory, its record naming RECORDED, holding the
    committed full/ run's two area files and a ranked file of three
    findings, 1 overlapping 3; the
    store holds the repo's own needs-triage label and numbers the next issue
    #40."""
    path = tmp_path / "run"
    path.mkdir()
    for name in ("area-1.md", "area-2.md"):
        shutil.copy(str(AUDIT_FIXTURES / "full" / name), str(path / name))
    write_files(path, {"record": "kind code\ncommit %s\n" % RECORDED, "ranked.md": RANKED})
    seed.label("needs-triage", "000000", "The repo's own")
    seed.next_issue(40)
    return path


def file_run(seed, root, batch, numbers, gh=None):
    """`audit file --run <batch> <numbers>`, with the gh fake on <seed>'s
    store unless <gh> is given: its exit code."""
    return orch_audit(head_at(root), "file", "--run", str(batch), numbers,
                      gh=fake(seed) if gh is None else gh)


def test_a_pick_is_filed_one_line_per_finding_in_number_order(seed, root, batch, capsys):
    code = file_run(seed, root, batch, "3,1")

    assert (code, capsys.readouterr()) == (0, ("1\t40\tfiled\n3\t41\tfiled\n", ""))


def test_the_body_is_the_resolved_fields_each_location_the_recorded_commit_and_related(
        seed, root, batch):
    file_run(seed, root, batch, "3,1")

    assert seed.body_of(40) == BODY_1


def test_a_run_filed_from_another_directory_takes_the_handed_checkout_s_triage_label(
        seed, labelled, batch, elsewhere):
    # The process's repository holds no triage-labels doc.
    checkout, _ = labelled

    assert audit.run(["file", "--run", str(batch), "3"], run_context(Git(), {}, str(checkout)),
                     gh=fake(seed)) == 0
    assert seed.labels_of(40)[0] == "triage me"


def test_a_blank_line_between_two_locations_files_no_empty_location_line(
        seed, root, batch):
    edit(batch / "ranked.md", "Location: z.sh:4\n", "Location: a.py:1\n\nb.py:2\n")

    file_run(seed, root, batch, "3")

    assert [line for line in seed.body_of(40).split("\n")
            if line.startswith("**Location:**")] == [
        "**Location:** `a.py:1`", "**Location:** `b.py:2`"]


# Fences the old column-0 three-backtick toggle misread, each holding a
# field-shaped line.
INNER_FENCES = {
    "four-backticks-holding-three": "````\n```\nHidden: inside the fence\n````",
    "tildes": "~~~\nHidden: inside the fence\n~~~",
}


@pytest.mark.parametrize("fence", list(INNER_FENCES.values()), ids=list(INNER_FENCES))
def test_a_field_s_longer_or_tilde_fence_stays_whole_under_that_field(
        seed, root, batch, fence):
    edit(batch / "ranked.md", "```\nEvidence: not a field\n```\n", fence + "\n")

    assert file_run(seed, root, batch, "3") == 0
    body = seed.body_of(40)
    assert ("**Evidence:** a `tick` and a fence:\n%s\n\n" % fence in body,
            "**Hidden:**" in body) == (True, False)


# Each finding's field paragraphs, as (label, value) pairs, and the body's
# text before its tail.
@pytest.mark.parametrize("fields, paragraphs", [
    pytest.param([("Evidence", "```sh\nmake\n```")], "**Evidence:**\n\n```sh\nmake\n```\n\n",
                 id="begins-with-a-closed-fence"),
    pytest.param([("Evidence", "```sh\nmake")], "**Evidence:**\n\n```sh\nmake\n```\n\n",
                 id="begins-with-a-fence-never-closed"),
    pytest.param([("Evidence", "it runs:\n```sh\nmake")],
                 "**Evidence:** it runs:\n```sh\nmake\n```\n\n",
                 id="text-then-a-fence-never-closed"),
    pytest.param([("Evidence", "~~~\nmake\n~~~")], "**Evidence:**\n\n~~~\nmake\n~~~\n\n",
                 id="begins-with-a-closed-tilde-fence"),
    pytest.param([("Evidence", "```make test``` runs.")], "**Evidence:** ```make test``` runs.\n\n",
                 id="begins-with-backticks-that-are-text"),
    pytest.param([("Evidence", "it runs:\n```\nmake"), ("Fix", "drop it:\n```\nrm a\n```")],
                 "**Evidence:** it runs:\n```\nmake\n```\n\n"
                 "**Fix:** drop it:\n```\nrm a\n```\n\n",
                 id="left-open-before-a-later-fence"),
])
def test_each_field_paragraph_keeps_its_fence_whole_and_closed(fields, paragraphs):
    finding = audit.Finding()
    finding.fields = fields
    finding.locations = ["a.sh:1"]

    assert audit.audit_body(finding, RECORDED) == (
        paragraphs + "**Location:** `a.sh:1`\n\n**Audited at:** %s\n\n" % RECORDED)


def test_a_field_leaving_a_fence_open_hides_no_line_the_filing_writes_after_it(
        seed, root, batch):
    edit(batch / "ranked.md", "Evidence: restated <b>evidence</b>\n",
         "Evidence: restated <b>evidence</b>\nFix: drop it:\n~~~~\nrm a.sh\n")
    edit(batch / "ranked.md", "Evidence: a `tick` and a fence:\n", "Evidence:\n")

    assert file_run(seed, root, batch, "1,3") == 0
    left_open, fenced_block = seed.body_of(40), seed.body_of(41)
    assert "**Fix:** drop it:\n~~~~\nrm a.sh\n~~~~\n\n**Location:** `a.sh:1`\n\n" in left_open
    assert [line for _, line in unfenced_lines(left_open.split("\n"))
            if line.startswith(("**Location:**", "**Audited at:**", "**Related:**"))] == [
        "**Location:** `a.sh:1`", "**Location:** `b.sh:2-3`", "**Location:** `c.sh:9`",
        "**Audited at:** " + RECORDED, "**Related:** #41"]
    assert "**Evidence:**\n\n```\nEvidence: not a field\n```\n\n**Location:**" in fenced_block


def test_the_other_side_of_a_one_sided_overlap_takes_the_related_line_too(
        seed, root, batch):
    file_run(seed, root, batch, "1,3")

    assert seed.body_of(41).endswith("\n\n**Related:** #40\n\n")


def test_a_filed_issue_carries_its_title_needs_triage_and_its_category(seed, root, batch):
    file_run(seed, root, batch, "1,2")

    assert seed.title_of(40) == "Latent bug in a.sh"
    assert (seed.labels_of(40), seed.labels_of(41)) == (
        ["needs-triage", "bug"], ["needs-triage", "enhancement"])


def test_a_rerun_reports_each_finding_open_and_writes_nothing(seed, store, root, batch, capsys):
    file_run(seed, root, batch, "3,1")
    capsys.readouterr()
    for write in ("adapter_issue_create", "adapter_issue_body_edit"):
        seed.fail(write)
    before = snapshot(store)
    gh = writes_gh(seed)

    code = file_run(seed, root, batch, "1,3", gh=gh)

    assert (code, capsys.readouterr()) == (0, ("1\t40\topen\n3\t41\topen\n", ""))
    assert (snapshot(store), gh.writes) == (before, [])


def test_a_run_whose_every_pick_is_open_reads_no_labels(seed, root, batch, capsys):
    file_run(seed, root, batch, "3,1")
    capsys.readouterr()
    seed.fail("adapter_labels_detail", GH_502)

    code = file_run(seed, root, batch, "1,3")

    assert (code, capsys.readouterr()) == (0, ("1\t40\topen\n3\t41\topen\n", ""))


def test_a_run_reads_the_labels_once_for_several_findings_and_categories(
        seed, root, batch, capsys):
    seed.fail_after("adapter_labels_detail", 1, GH_502)

    code = file_run(seed, root, batch, "1,2,3")

    assert (code, capsys.readouterr().out) == (
        0, "1\t40\tfiled\n2\t41\tfiled\n3\t42\tfiled\n")
    assert [name for name, _, _ in seed.repo_labels()] == ["needs-triage", "bug", "enhancement"]


def test_a_run_with_every_label_it_files_under_makes_no_label_write(seed, root, batch, capsys):
    seed.label("Bug", "111111", "The repo's own")
    seed.label("enhancement", "222222", "The repo's own")
    labels = seed.repo_labels()
    gh = writes_gh(seed)

    assert file_run(seed, root, batch, "1,2,3", gh=gh) == 0
    assert seed.repo_labels() == labels
    assert gh.writes == []


def test_a_run_makes_only_the_labels_of_the_picks_it_files(seed, root, batch, capsys):
    seed.issue(50, "open")
    seed.title(50, "Latent bug in a.sh")
    seed.body(50, "mine")

    assert file_run(seed, root, batch, "1,2") == 0
    assert [name for name, _, _ in seed.repo_labels()] == ["needs-triage", "enhancement"]


def test_a_failed_label_read_dies_after_the_earlier_open_lines_writing_nothing(
        seed, root, batch, capsys):
    seed.issue(50, "open")
    seed.title(50, "Latent bug in a.sh")
    seed.body(50, "mine")
    labels = seed.repo_labels()
    seed.fail("adapter_labels_detail", GH_502)

    code = file_run(seed, root, batch, "1,3")

    assert (code, capsys.readouterr()) == (1, (
        "1\t50\topen\n", "orch: gh could not read the repo's labels: HTTP 502: Bad Gateway\n"))
    assert (seed.repo_labels(), seed.title_of(40)) == (labels, None)


def test_an_already_open_title_is_reported_open_and_not_filed_again(
        seed, root, batch, capsys):
    seed.issue(50, "open")
    seed.title(50, "Deepen d.sh")
    seed.body(50, "mine")

    code = file_run(seed, root, batch, "2")

    assert (code, capsys.readouterr().out) == (0, "2\t50\topen\n")
    assert seed.title_of(40) is None


def test_a_finding_whose_category_is_in_the_hunter_s_block_is_labelled_with_it(
        seed, root, batch):
    with open(batch / "area-2.md", "a") as area:
        area.write("Category: bug\n")
    edit(batch / "ranked.md", "Title: Deepen d.sh\nCategory: enhancement\n", "Title: Deepen d.sh\n")

    assert file_run(seed, root, batch, "2") == 0
    assert seed.labels_of(40) == ["needs-triage", "bug"]
    assert "**Related:**" not in seed.body_of(40)


# Finding 2 overlaps 3 too: 1 and 3 are linked, 2 and 3 are, 1 and 2 are not.
TWO_OVERLAPS_THREE = ("From: area-2:1\n", "From: area-2:1\nOverlaps: 3\n")


def test_an_overlap_outside_the_batch_writes_no_related_line(seed, root, batch):
    edit(batch / "ranked.md", *TWO_OVERLAPS_THREE)

    file_run(seed, root, batch, "3")

    assert "**Related:**" not in seed.body_of(40)


def test_an_open_issue_differing_in_crlf_and_trailing_newlines_takes_the_related_line(
        seed, root, batch, capsys):
    edit(batch / "ranked.md", *TWO_OVERLAPS_THREE)
    file_run(seed, root, batch, "3")
    body = seed.body_of(40)
    seed.body(40, body.replace("\n", "\r\n") + "\r\n\r\n\n")
    capsys.readouterr()

    code = file_run(seed, root, batch, "1,3")

    assert (code, capsys.readouterr()) == (0, ("1\t41\tfiled\n3\t40\topen\n", ""))
    assert seed.body_of(40) == body.rstrip("\n") + "\n\n**Related:** #41\n\n"


def test_a_second_batch_keeps_the_first_batch_s_numbers_and_never_chains(
        seed, root, batch):
    edit(batch / "ranked.md", *TWO_OVERLAPS_THREE)
    file_run(seed, root, batch, "3")
    file_run(seed, root, batch, "1,3")

    assert file_run(seed, root, batch, "2,3") == 0
    assert seed.body_of(40).endswith("\n\n**Related:** #41 #42\n\n")
    assert seed.body_of(41).endswith("\n\n**Related:** #40\n\n")
    assert seed.body_of(42).endswith("\n\n**Related:** #40\n\n")


def test_an_issue_edited_since_it_was_filed_gets_no_related_line_and_a_warning(
        seed, root, batch, capsys):
    file_run(seed, root, batch, "3")
    seed.body(40, "my own text")
    capsys.readouterr()

    code = file_run(seed, root, batch, "1,3")

    assert (code, capsys.readouterr()) == (0, (
        "1\t41\tfiled\n3\t40\topen\n",
        "orch: #40 was edited since it was filed; its Related line is not written\n"))
    assert seed.body_of(40) == "my own text"
    assert seed.body_of(41).endswith("\n\n**Related:** #40\n\n")


# Finding 3 takes finding 1's title.
SAME_TITLE = ("Title: Whole finding with no source", "Title: Latent bug in a.sh")


def test_two_picks_with_one_title_file_one_issue(seed, root, batch, capsys):
    # Finding 3 is an enhancement; finding 1, the one filed, a bug.
    edit(batch / "ranked.md", *SAME_TITLE)

    code = file_run(seed, root, batch, "1,3")

    assert (code, capsys.readouterr().out) == (0, "1\t40\tfiled\n3\t40\topen\n")
    assert seed.title_of(41) is None
    assert [name for name, _, _ in seed.repo_labels()] == ["needs-triage", "bug"]


def test_a_shared_issue_and_a_third_pick_overlapping_it_name_each_other(
        seed, root, batch, capsys):
    edit(batch / "ranked.md", *SAME_TITLE)
    edit(batch / "ranked.md", *TWO_OVERLAPS_THREE)

    code = file_run(seed, root, batch, "1,2,3")

    assert (code, capsys.readouterr().err) == (0, "")
    assert seed.body_of(41).endswith("\n\n**Related:** #40\n\n")
    assert seed.body_of(40).endswith("\n\n**Related:** #41\n\n")


def test_a_shared_issue_filed_earlier_from_the_later_pick_still_takes_its_related_line(
        seed, root, batch, capsys):
    edit(batch / "ranked.md", *SAME_TITLE)
    edit(batch / "ranked.md", *TWO_OVERLAPS_THREE)
    file_run(seed, root, batch, "3")
    capsys.readouterr()

    code = file_run(seed, root, batch, "1,2,3")

    assert (code, capsys.readouterr().err) == (0, "")
    assert seed.body_of(40).endswith("\n\n**Related:** #41\n\n")


def test_a_shared_issue_rerun_after_its_related_write_failed_takes_the_line(
        seed, root, batch, capsys):
    edit(batch / "ranked.md", *SAME_TITLE)
    edit(batch / "ranked.md", *TWO_OVERLAPS_THREE)
    seed.fail("adapter_issue_body_edit")
    file_run(seed, root, batch, "1,2,3")
    seed.unfail()

    assert file_run(seed, root, batch, "1,2,3") == 0
    assert seed.body_of(40).endswith("\n\n**Related:** #41\n\n")


# --- file --run: labels and open titles ----------------------------------------


def test_a_missing_category_label_is_created_and_the_repo_s_own_left_as_it_is(
        seed, root, batch):
    gh = writes_gh(seed)

    file_run(seed, root, batch, "1", gh=gh)

    assert seed.repo_labels() == [
        ("needs-triage", "000000", "The repo's own"),
        ("bug", "d73a4a", "Something isn't working"),
    ]
    assert gh.writes == [("create", "bug")]


def test_a_failed_label_create_is_forgiven_and_the_issue_filed_with_both_labels(
        seed, root, batch, capsys):
    seed.fail("adapter_label_create", GH_502)

    code = file_run(seed, root, batch, "1")

    assert (code, capsys.readouterr().out) == (0, "1\t40\tfiled\n")
    assert seed.labels_of(40) == ["needs-triage", "bug"]


def test_the_triage_label_is_the_repo_s_name_for_needs_triage(seed, root, batch):
    write_labels_doc(root, labels_doc(("needs-triage", "triage me")))

    file_run(seed, root, batch, "1")

    assert seed.labels_of(40) == ["triage me", "bug"]
    assert [name for name, _, _ in seed.repo_labels()] == ["needs-triage", "triage me", "bug"]
    assert ("triage me", "e4e669", "Not yet triaged") in seed.repo_labels()


@pytest.mark.parametrize("twin, state", [
    ("latent bug in a.sh", "open"),
    ("Latent bug in a.sh", "closed"),
], ids=["open-differing-in-case", "closed"])
def test_a_title_differing_in_case_or_matching_a_closed_issue_is_filed_anew(
        seed, root, batch, twin, state, capsys):
    seed.issue(5, state)
    seed.title(5, twin)

    code = file_run(seed, root, batch, "1")

    assert (code, capsys.readouterr().out) == (0, "1\t40\tfiled\n")


def test_a_failed_open_issue_listing_writes_no_label(seed, root, batch):
    seed.fail("adapter_issues_open_titles", GH_502)
    gh = writes_gh(seed)

    file_run(seed, root, batch, "1", gh=gh)

    assert seed.repo_labels() == [("needs-triage", "000000", "The repo's own")]
    assert gh.writes == []


# --- file --run: refusals and gh failures --------------------------------------


@pytest.mark.parametrize("numbers, message", [
    ("1,1", "finding 1 is given twice"),
    ("9", "the ranked file has no finding 9"),
    ("x", "'x' is not a finding number"),
    ("", AUDIT_USAGE[len("orch: "):-1]),
])
def test_bad_numbers_are_refused_before_any_github_call(
        seed, store, root, batch, numbers, message, capsys):
    before = snapshot(store)

    assert refused(seed, root, capsys, "--run", str(batch), numbers) == (1, "orch: %s\n" % message)
    assert snapshot(store) == before


def test_a_field_naming_another_finding_is_refused_before_any_github_call(
        seed, root, batch, capsys):
    edit(batch / "ranked.md", "Evidence: a `tick`", "Evidence: see finding 2 and a `tick`")

    code, err = refused(seed, root, capsys, "--run", str(batch), "3")

    assert (code, "says 'finding 2'" in err) == (1, True)


def test_a_run_with_no_ranked_file_is_refused_before_any_github_call(seed, root, batch, capsys):
    (batch / "ranked.md").unlink()

    assert refused(seed, root, capsys, "--run", str(batch), "1") == (
        1, "orch: %s holds no ranked.md\n" % batch)


@pytest.mark.parametrize("operation, message", [
    ("adapter_issues_open_titles", "list the open issues"),
    ("adapter_issue_create", "create the issue"),
])
def test_a_failed_listing_or_first_create_dies_naming_the_step_and_files_nothing(
        seed, root, batch, operation, message, capsys):
    seed.fail(operation, GH_502)

    code = file_run(seed, root, batch, "1,3")

    assert (code, capsys.readouterr()) == (
        1, ("", "orch: gh could not %s: HTTP 502: Bad Gateway\n" % message))
    assert seed.title_of(40) is None


def test_a_failed_create_partway_keeps_the_lines_filed_and_a_rerun_files_each_once(
        seed, root, batch, capsys):
    seed.fail_after("adapter_issue_create", 1, GH_502)

    assert file_run(seed, root, batch, "1,3") == 1
    assert capsys.readouterr() == (
        "1\t40\tfiled\n", "orch: gh could not create the issue: HTTP 502: Bad Gateway\n")
    assert seed.title_of(41) is None
    seed.unfail()

    assert file_run(seed, root, batch, "1,3") == 0
    assert capsys.readouterr().out == "1\t40\topen\n3\t41\tfiled\n"
    assert seed.body_of(40) == BODY_1


def test_a_failed_related_write_dies_and_a_rerun_writes_it_then_nothing_more(
        seed, store, root, batch, capsys):
    seed.fail("adapter_issue_body_edit", GH_502)

    assert file_run(seed, root, batch, "1,3") == 1
    assert capsys.readouterr() == ("1\t40\tfiled\n3\t41\tfiled\n", (
        "orch: gh could not write issue #40's Related line: HTTP 502: Bad Gateway\n"))
    seed.unfail()

    assert file_run(seed, root, batch, "1,3") == 0
    assert seed.body_of(41).endswith("\n\n**Related:** #40\n\n")
    before = snapshot(store)
    file_run(seed, root, batch, "1,3")
    assert snapshot(store) == before


def test_a_failed_read_of_an_open_issue_dies_naming_it(seed, root, batch, capsys):
    file_run(seed, root, batch, "3")
    seed.fail("adapter_issue_body", GH_502)
    capsys.readouterr()

    assert file_run(seed, root, batch, "1,3") == 1
    assert capsys.readouterr() == (
        "1\t41\tfiled\n3\t40\topen\n", "orch: gh could not read issue #40: HTTP 502: Bad Gateway\n")
