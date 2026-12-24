"""`orch.sh audit report <dir> <out.html>`, in-process: the HTML page it
renders for a full run and a nothing-found run, its refusals of a malformed
run directory, and its output path checks."""
from __future__ import annotations

import os
import shutil

import pytest

from orch.git_fake import FakeGit
from conftest import AUDIT_FIXTURES, CHECKOUT, edit, orch_audit


def test_report_renders_a_full_run_with_escaped_prose_fences_and_overlap_links(tmp_path, capsys):
    out = tmp_path / "report.html"
    assert orch_audit(FakeGit(toplevel=CHECKOUT), "report",
                      os.path.join(AUDIT_FIXTURES, "full"), str(out)) == 0
    assert capsys.readouterr() == (str(out) + "\n", "")
    html = out.read_text()
    for snippet in (
        "<title>Audit report: code</title>",
        "the audit&#39;s <code>s.sh</code> scope &amp; &quot;more&quot;",
        '<pre class="mermaid">graph TD; A--&gt;B</pre>',
        "<code>Note: kept in a fence</code>",
        '<a class="text-blue-700 underline" href="#finding-1">Finding 1:',
        '<article id="finding-1"',
        '<article id="finding-2"',
        '<article id="finding-3"',
        'href="#finding-3">Finding 3: Whole finding with no source</a>',
        "</html>",
    ):
        assert snippet in html
    top = html.split('<section id="top"', 1)[1].split("</section>", 1)[0]
    assert ('href="#finding-1">Finding 1: Latent bug in <code>a.sh</code> &amp; &lt;b.sh&gt;</a>'
            in top)


def test_report_renders_a_nothing_found_run(tmp_path, capsys):
    out = tmp_path / "report.html"
    assert orch_audit(FakeGit(toplevel=CHECKOUT), "report",
                      os.path.join(AUDIT_FIXTURES, "none"), str(out)) == 0
    assert capsys.readouterr() == (str(out) + "\n", "")
    html = out.read_text()
    assert "<title>Audit report: tests</title>" in html
    assert "the whole &lt;repo&gt;" in html
    assert "The audit found nothing: no findings were kept." in html
    assert '<article id="finding-' not in html


def listing(tmp_path):
    """Every path under <tmp_path>, relative to it."""
    return sorted(os.path.relpath(os.path.join(d, name), str(tmp_path))
                  for d, dirs, files in os.walk(str(tmp_path)) for name in dirs + files)


def refused(tmp_path, capsys, run, out, message):
    """`audit report <run> <out>` dies, exit 1, with exactly `orch:
    <message>`, printing nothing and changing no file under <tmp_path>."""
    before = listing(tmp_path)
    contents = out.read_bytes() if out.is_file() else None
    assert orch_audit(FakeGit(toplevel=CHECKOUT), "report", str(run), str(out)) == 1
    assert capsys.readouterr() == ("", "orch: " + message + "\n")
    assert listing(tmp_path) == before
    assert (out.read_bytes() if out.is_file() else None) == contents


ALONE = ("a finding must read alone, so name no other finding by number and never"
         " this report; restate the field in the ranked block")
NOT_SHAPE = "is not <file>:<line> or <file>:<start>-<end>"

# Each malformed run: the file edited, the text replaced and its replacement,
# and the expected refusal of it.
MALFORMED = [
    ("ranked.md", "@@ scope the audit's `s.sh` scope & \"more\"\n", "",
     "ranked.md has no @@ scope line"),
    ("ranked.md", "@@ areas 2\n", "@@ areas two\n",
     "ranked.md line 2: @@ areas takes a count, not 'two'"),
    ("ranked.md", "@@ top 1\nStart here, because `a.sh` is hot.\n", "",
     "ranked.md needs exactly one of @@ top and @@ none"),
    ("ranked.md", "@@ finding 2\n", "@@ finding 3\n",
     "ranked.md line 20: expected @@ finding 2, found '3': findings are numbered from 1 in order"),
    ("ranked.md", "@@ areas 2\n", "@@ areas 2\n@@ bogus\n",
     "ranked.md line 3: unknown line @@ bogus"),
    ("ranked.md", "From: area-2:1\n", "From: area-9:1\n",
     "ranked.md line 21: From: area-9:1 names area-9.md, which is not in the run directory"),
    ("ranked.md", "Title: Deepen d.sh\n", "", "ranked.md line 20: finding 2 has no Title:"),
    ("ranked.md", "Category: bug\n", "Category: cheese\n",
     "ranked.md line 17: finding 1's Category: 'cheese' is not one of bug enhancement"
     " documentation"),
    ("ranked.md", "Location: z.sh:4\n", "Location: z.sh\n",
     "ranked.md line 28: finding 3's location 'z.sh' " + NOT_SHAPE),
    ("ranked.md", "Overlaps: 3\n", "Overlaps: 1\n",
     "ranked.md line 18: finding 1 overlaps '1', which is not another finding of the file"),
    ("ranked.md", "Confidence: sure, restated\n", "Confidence: see\nthe finding\n3 for it\n",
     "ranked.md line 19: finding 1's Confidence: says 'finding 3' (line 2 of the field): "
     + ALONE),
    ("area-1.md", "@@ finding 2\n", "@@ finding 1\n",
     "area-1.md line 9: a second @@ finding 1"),
    ("area-2.md", "Note: kept in a fence\n", "Note: kept in a fence\n@@ -10,2 +10,3 @@\n",
     "area-2.md line 7: not an area-file line: @@ -10,2 +10,3 @@"),
    ("area-1.md", "@@ finding 2\n", "@@ finding 2 - title\n",
     "area-1.md line 9: not an area-file line: @@ finding 2 - title"),
    ("area-2.md", "@@ finding 1\n", "@@ none\n",
     "ranked.md line 21: From: area-2:1 names finding 1, which area-2.md lacks"),
    ("area-1.md", "@@ finding 2\n", "@@finding 2\n",
     "area-1.md line 9: not an area-file line: @@finding 2"),
    ("area-2.md", "@@ finding 1\n", "@@ note\n@@ finding 1\n",
     "area-2.md line 1: not an area-file line: @@ note"),
    ("area-1.md", "Evidence: slow\n", "Evidence: slow\n@@  none \n@@ bogus\n",
     "area-1.md line 14: not an area-file line: @@ bogus"),
    ("ranked.md", "@@ scope the audit's `s.sh` scope & \"more\"\n", "@@ scope  \n",
     "ranked.md line 1: @@ scope names no scope"),
    ("ranked.md", "@@ areas 2\n", "", "ranked.md has no @@ areas line"),
    ("ranked.md", "@@ note Second note\n", "@@ note\n",
     "ranked.md line 8: @@ note names no heading"),
    ("ranked.md", "@@ top 1\n", "@@ top first\n",
     "ranked.md line 12: @@ top takes a finding number, not 'first'"),
    ("ranked.md", "@@ top 1\n", "@@ top 09\n",
     "ranked.md line 12: @@ top names finding 09, which the file lacks"),
    ("ranked.md", "@@ areas 2\n", "@@ areas 2\n@@Bogus\n",
     "ranked.md line 3: not a ranked-file line: @@Bogus"),
    ("ranked.md", "@@ scope", "\n  \nintro\n@@ scope",
     "ranked.md line 3: text before the first @@ line"),
    ("ranked.md", "From: area-2:1\n", "From: area-2:1\nFrom: area-1:2\n",
     "ranked.md line 22: finding 2 has two From: fields"),
    ("ranked.md", "From: area-2:1\n", "From: \n", "ranked.md line 21: From: names no source"),
    ("ranked.md", "From: area-2:1\n", "From: area-2:7\n",
     "ranked.md line 21: From: area-2:7 names finding 7, which area-2.md lacks"),
    ("ranked.md", "From: area-2:1\n", "From: ranked:1\n",
     "ranked.md line 21: From: ranked:1 is not <area file>:<k>, an area-<n> file and a block"
     " number"),
    ("ranked.md", "Title: Deepen d.sh\n", "Title:\n",
     "ranked.md line 22: finding 2's Title: is not one line"),
    ("ranked.md", "Category: bug\n", "", "ranked.md line 14: finding 1 has no Category:"),
    ("ranked.md", "Location: z.sh:4\n", "", "ranked.md line 25: finding 3 has no Location:"),
    ("ranked.md", "Location: z.sh:4\n", "Location: , ,\n",
     "ranked.md line 28: finding 3 has no location"),
]


@pytest.mark.parametrize("name, old, new, message", MALFORMED,
                         ids=[case[3][:60] for case in MALFORMED])
def test_report_refuses_a_malformed_run_writing_nothing(tmp_path, capsys, full_run, name, old,
                                                        new, message):
    out = tmp_path / "report.html"
    out.write_text("earlier report\n")
    edit(full_run / name, old, new)
    refused(tmp_path, capsys, full_run, out, message)


# Each malformed nothing-found run: what follows its ranked file's @@ none
# line, and the expected refusal of it.
MALFORMED_NONE = [
    ("trailing\n", "ranked.md line 5: text after @@ none"),
    ("@@ none\n", "ranked.md line 6: a second @@ none"),
    ("@@ finding 1\nTitle: T\n", "ranked.md has @@ none and findings"),
]


@pytest.mark.parametrize("tail, message", MALFORMED_NONE, ids=[m for _, m in MALFORMED_NONE])
def test_report_refuses_a_malformed_nothing_found_run(tmp_path, capsys, tail, message):
    run = tmp_path / "run"
    shutil.copytree(os.path.join(AUDIT_FIXTURES, "none"), str(run))
    with open(str(run / "ranked.md"), "a") as f:
        f.write(tail)
    refused(tmp_path, capsys, run, tmp_path / "report.html", message)


def test_report_refuses_a_top_with_no_findings(tmp_path, capsys, full_run):
    ranked = full_run / "ranked.md"
    ranked.write_text(ranked.read_text().split("@@ finding 1\n")[0])
    refused(tmp_path, capsys, full_run, tmp_path / "report.html",
            "ranked.md has @@ top and no findings")


def test_report_names_the_area_file_line_of_a_hunters_category(tmp_path, capsys, full_run):
    edit(full_run / "area-2.md", "Evidence: friction\n", "Category: cheese\nEvidence: friction\n")
    edit(full_run / "ranked.md", "Category: enhancement\nFix/Workaround", "Fix/Workaround")
    refused(tmp_path, capsys, full_run, tmp_path / "report.html",
            "area-2.md line 4: finding 2's Category: 'cheese' is not one of bug enhancement"
            " documentation")


def test_report_refuses_a_run_with_no_record(tmp_path, capsys, full_run):
    (full_run / "record").unlink()
    refused(tmp_path, capsys, full_run, tmp_path / "report.html",
            "%s holds no audit run record: make a run with orch.sh audit begin" % full_run)


def test_report_refuses_a_record_naming_no_commit(tmp_path, capsys, full_run):
    (full_run / "record").write_text("kind code\ncommit 0123abc")
    refused(tmp_path, capsys, full_run, tmp_path / "report.html",
            "%s/record names no kind or no commit" % full_run)


def test_report_refuses_a_run_with_no_ranked_file(tmp_path, capsys, full_run):
    (full_run / "ranked.md").unlink()
    refused(tmp_path, capsys, full_run, tmp_path / "report.html",
            "%s holds no ranked.md" % full_run)


@pytest.mark.parametrize("old, new", [
    ("Confidence: sure, restated\n", "Confidence: the finding\n\n3 is apart; `finding\n4`, and"
                                     " the\nreport reads fine\n"),
    ("Title: Deepen d.sh\n", "Title: See the report and `finding 2`\n"),
    ("Evidence: not a field\n", "finding 9 and this report\n"),
])
def test_report_takes_a_reference_split_spanned_or_fenced(tmp_path, capsys, full_run,
                                                         old, new):
    edit(full_run / "ranked.md", old, new)
    assert orch_audit(FakeGit(toplevel=CHECKOUT), "report",
                      str(full_run), str(tmp_path / "report.html")) == 0


def bare_run(tmp_path, ranked):
    """A bare code audit run under <tmp_path>: its record, at a 40-digit
    commit, and its ranked.md holding <ranked>. The run's path."""
    run = tmp_path / "run"
    run.mkdir()
    (run / "record").write_text("kind code\ncommit " + "0123456789" * 4 + "\n")
    (run / "ranked.md").write_text(ranked)
    return run


def test_report_keeps_a_repeated_area_label_and_a_later_sources_locations(tmp_path, capsys):
    # The first source repeats Note: and has no Location:; the ranked block
    # restates Note:, and only the second source has locations.
    run = bare_run(
        tmp_path,
        "@@ scope s\n@@ areas 1\n@@ top 1\nWhy.\n@@ finding 1\nFrom: area-1:1, area-1:2\n"
        "Title: Two notes\nCategory: bug\nNote: restated\n")
    (run / "area-1.md").write_text(
        "@@ finding 1\nKind: drift\nNote: first\nNote: second\n"
        "@@ finding 2\nKind: other\nLocation: e.sh:7, f.sh:1-2\n")
    out = tmp_path / "report.html"
    assert orch_audit(FakeGit(toplevel=CHECKOUT), "report", str(run), str(out)) == 0
    article = out.read_text().split('<article id="finding-1"', 1)[1].split("</article>", 1)[0]
    heading = '<h3 class="mt-3 font-semibold">%s</h3>\n'
    assert article == (
        ' class="mb-8">\n<h2 class="text-xl font-semibold">1. Two notes</h2>\n'
        '<p class="my-1"><span class="inline-block px-2 py-0.5 rounded bg-gray-200'
        ' text-sm">bug</span></p>\n'
        + heading % "Kind" + '<p class="my-2">drift</p>\n'
        + heading % "Note" + '<p class="my-2">restated</p>\n'
        + heading % "Note" + '<p class="my-2">second</p>\n'
        + heading % "Location" + '<ul class="list-disc ml-6">\n'
        '<li><code>e.sh:7</code></li>\n<li><code>f.sh:1-2</code></li>\n</ul>\n')


def test_report_lists_no_empty_location_for_a_blank_line_between_two_locations(tmp_path,
                                                                                capsys):
    run = bare_run(
        tmp_path,
        "@@ scope s\n@@ areas 1\n@@ top 1\nWhy.\n@@ finding 1\n"
        "Title: Two sites\nCategory: bug\nLocation: a.py:1\n\nb.py:2\n")
    out = tmp_path / "report.html"
    assert orch_audit(FakeGit(toplevel=CHECKOUT), "report", str(run), str(out)) == 0
    article = out.read_text().split('<article id="finding-1"', 1)[1].split("</article>", 1)[0]
    assert article.split('<h3 class="mt-3 font-semibold">Location</h3>\n', 1)[1] == (
        '<ul class="list-disc ml-6">\n'
        '<li><code>a.py:1</code></li>\n<li><code>b.py:2</code></li>\n</ul>\n')


CODE = '<pre class="overflow-x-auto bg-gray-100 p-3 rounded text-sm"><code>%s</code></pre>\n'
MERMAID = '<pre class="mermaid">%s</pre>\n'


@pytest.mark.parametrize("note, html", [
    ("````\nouter\n```\ninner\n````\nAfter.\n",
     CODE % "outer\n```\ninner" + '<p class="my-2">After.</p>\n'),
    ("~~~\nx < 1\n~~~\n", CODE % "x &lt; 1"),
    ("~~~mermaid\ngraph LR\n~~~\n", MERMAID % "graph LR"),
], ids=["four-backticks-holding-three", "tildes", "tilde-mermaid"])
def test_report_renders_a_longer_tilde_or_indented_fence_as_one_block(tmp_path, capsys,
                                                                       note, html):
    run = bare_run(
        tmp_path,
        "@@ scope s\n@@ areas 1\n@@ note Fenced\n" + note
        + "@@ top 1\nWhy.\n@@ finding 1\nTitle: T\nCategory: bug\nLocation: z.sh:1\n")
    out = tmp_path / "report.html"
    assert orch_audit(FakeGit(toplevel=CHECKOUT), "report", str(run), str(out)) == 0
    section = out.read_text().split('<h2 class="text-lg font-semibold">Fenced</h2>\n', 1)[1]
    assert section.split("</section>\n", 1)[0] == html


def test_report_refuses_an_out_html_whose_directory_is_missing(tmp_path, capsys):
    out = tmp_path / "nodir" / "r.html"
    refused(tmp_path, capsys, os.path.join(AUDIT_FIXTURES, "full"), out,
            "the directory for the report does not exist: %s" % out.parent)


def test_report_refuses_an_out_html_that_is_a_directory(tmp_path, capsys):
    refused(tmp_path, capsys, os.path.join(AUDIT_FIXTURES, "full"), tmp_path,
            "the report path is a directory: %s" % tmp_path)


def test_report_writes_a_bare_out_html_name_in_the_current_directory(tmp_path, capsys,
                                                                     monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert orch_audit(FakeGit(toplevel=CHECKOUT), "report",
                      os.path.join(AUDIT_FIXTURES, "full"), "report.html") == 0
    assert capsys.readouterr() == ("report.html\n", "")
    assert "<title>Audit report: code</title>" in (tmp_path / "report.html").read_text()
