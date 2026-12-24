"""The spec-review noun's apply, run in-process against FakeGit - or, for a
handed checkout read from another repository's directory, a real repository -
and the gh fake's store, with the checkout and its round directory under tmp_path: a
round's answer applied to the body as fetched, the body published when it
changed, the changelog written, posted and appended to settled.md, the
round-complete marker, the autopilot hold and its reply, the saved answer
and --resume, flow mode and standalone mode. Each call is checked by its exit
code, its `orch:` lines, the files it leaves in the round directory and what
reached the store; the cases, messages and changelogs are the ones the bash
spec-review apply sections pinned, save the messages of the complete and
stranded refusals, new since the bash cutover (#4751) - bash refused both
already, through its non-empty applied.log guard - and the missing directory
named without its trailing slash. The ticket step is
test_spec_review_apply_tickets.py's."""
from __future__ import annotations

import os

import pytest

from conftest import (AUTOPILOT_ONLY, GITHUB_ORIGIN, flow_state, git_repo, move_elsewhere,
                      orch_spec_review, rewrite_lines, snapshot)
from orch import spec_review
from orch.cli import run_context
from orch.common import read_raw
from orch.git import Git

BODY = """# Spec

Alpha line.
Beta line.
Gamma line.
Delta line.
Twice.
Twice.
"""

# The fixture batch, bash's sra_dir's: line 6 opens item 1, 18 item 2, 27
# item 3 (its options on 31 and 38), 45 item 4 and 55 item 5; 57 is its last.
BATCH = """@@ lens fidelity ran
@@ lens consistency ran
@@ lens testability ran
@@ lens implementability not-run timed out twice

@@ item 1 consolidation apply material
@@ comment @alice 2026-01-02T00:00:00Z
@@ quote
Alpha should say
alpha prime.
@@ summary Folded in @alice's comment on Alpha
@@ anchor
Alpha line.
@@ replace
Alpha prime line.
@@ end
@@ why The comment asks for alpha prime
@@ item 2 contradicts-the-plan decline material the plan chose this
@@ finding fidelity 1
@@ summary Reverse the plan on Beta
@@ anchor
Beta line.
@@ replace
Beta reversed.
@@ end
@@ why Beta follows the plan's reversal
@@ item 3 consistency decision A material
@@ finding consistency 1
@@ finding testability 1
@@ why Gamma must agree with the summary
@@ option A Keep gamma
@@ summary Gamma kept
@@ anchor
Gamma line.
@@ replace
Gamma line (kept).
@@ end
@@ option B Drop gamma
@@ summary Gamma dropped
@@ anchor
Gamma line.
@@ replace
Gamma dropped.
@@ end
@@ item 4 testability apply minor
@@ finding testability 2
@@ summary Insert a test note after Delta
@@ anchor
Delta line.
@@ replace
Delta line.
Test note.
@@ end

@@ item 5 testability resolved
@@ finding testability 3
@@ resolved-by 4
"""

LENSES = {
    "fidelity": "@@ finding 1\nThe spec reverses the plan's\nchoice of beta.\n",
    "consistency": "@@ finding 1\nGamma contradicts the summary.\n",
    "testability": "@@ finding 1\nGamma is untestable.\n@@ finding 2\nDelta has no test.\n\n"
                   "@@ finding 3\nDelta needs a note.\n",
}

# The body the recommended answer leaves.
CLEAN = """# Spec

Alpha prime line.
Beta line.
Gamma line (kept).
Delta line.
Test note.
Twice.
Twice.
"""

LOG = """## Spec review
Round 1 of 2

### Consolidation
- (1) Folded in @alice's comment on Alpha

### Fidelity
- (2) "The spec reverses the plan's choice of beta." - spec departs from the plan: declined as recommended: the plan chose this

### Consistency
- (3) decision: took A - Keep gamma

### Testability
- (3) decision: took A - Keep gamma
- (4) Insert a test note after Delta
- (5) resolved by (4)

### Implementability
not run - timed out twice

### Tickets
None - no ticket breakdown
"""

FORMS = "is not recommended, all, none or a list of departures such as 3B, -4, +2"
USAGE_HEAD = "(usage: orch.sh spec-review apply <dir>"


def round_dir(root, seed, name="round", batch=BATCH, body=BODY):
    """A fresh round directory holding the fixture spec, batch and lens
    files, with issue #14 reset to the fixture body."""
    d = root / name
    d.mkdir()
    (d / "spec.md").write_text(body)
    (d / "batch.md").write_text(batch)
    for lens, text in LENSES.items():
        (d / ("lens-%s.md" % lens)).write_text(text)
    seed.issue(14, "open")
    seed.body(14, body)
    return d


def batch_edit(d, old, new):
    """<d>/batch.md with its one line <old> made <new>, or dropped when <new>
    is None."""
    lines = (d / "batch.md").read_text().split("\n")
    assert lines.count(old) == 1, old
    i = lines.index(old)
    lines[i:i + 1] = [] if new is None else [new]
    (d / "batch.md").write_text("\n".join(lines))


def batch_line(d, lineno, new):
    """<d>/batch.md with its line <lineno>, numbered from 1, made <new>."""
    rewrite_lines(d / "batch.md", {lineno: [new]})


def batch_drop(d, first, last):
    """<d>/batch.md less its lines <first> to <last>, numbered from 1."""
    rewrite_lines(d / "batch.md", {lineno: [] for lineno in range(first, last + 1)})


def apply(root, seed, d, *args, env=None, issue="14", rnd="1/2"):
    """`spec-review apply <d> <args> --round <rnd> --issue <issue>`, no
    --issue when <issue> is None: its exit code."""
    tail = ["--round", rnd] + ([] if issue is None else ["--issue", issue])
    return orch_spec_review(root, "apply", str(d), *args, *tail, seed=seed, env=env)


def resume(root, seed, d, env=None, rnd="1/2"):
    return orch_spec_review(root, "apply", str(d), "--resume", "--round", rnd, seed=seed,
                            env=env)


def on_disk(path):
    return "present" if os.path.lexists(str(path)) else "absent"


def kept(d):
    """What a refusal must leave as it was: spec.md, changelog.md and
    settled.md."""
    return [read_raw(str(d / name)) for name in ("spec.md", "changelog.md", "settled.md")]


def refused(capsys, root, seed, store, d, want, *args, env=None):
    """apply is refused, naming <want>, with spec.md, changelog.md and
    settled.md as they were and the store untouched: its stderr."""
    before, store_before = kept(d), snapshot(store)
    capsys.readouterr()
    assert apply(root, seed, d, *args, env=env) == 1
    out, err = capsys.readouterr()
    assert want in err
    assert out == ""
    assert kept(d) == before
    assert snapshot(store) == store_before
    return err


# --- the recommended answer ---------------------------------------------------------


def test_recommended_applies_publishes_and_posts_the_changelog(root, seed):
    d = round_dir(root, seed)

    assert apply(root, seed, d, "recommended") == 0
    assert read_raw(str(d / "spec.md")) == CLEAN
    assert seed.body_of(14) == CLEAN
    assert read_raw(str(d / "spec.fetched.md")) == BODY
    assert read_raw(str(d / "changelog.md")) == LOG
    assert seed.comments_of(14) == [LOG]
    assert read_raw(str(d / "applied.log")) == (
        "the body of issue #14\nthe changelog comment on issue #14\n")
    assert read_raw(str(d / "settled.md")) == LOG
    assert read_raw(str(d / "round-complete")) == ""
    assert on_disk(d / "apply-answer") == "absent"


def test_recommended_from_another_directory_publishes_on_the_handed_checkout_s_repo(
        root, seed, tmp_path, monkeypatch):
    # The process's repository has no origin, so no repo to publish on.
    git_repo(root, GITHUB_ORIGIN["origin"])
    d = round_dir(root, seed)
    move_elsewhere(tmp_path, monkeypatch)

    context = run_context(Git(), {"ORCH_GH_FAKE_STORE": str(seed.store)}, str(root))
    assert spec_review.run(["apply", str(d), "recommended", "--round", "1/2", "--issue", "14"],
                           context) == 0
    assert seed.body_of(14) == CLEAN


def stranded_message(d, landed):
    return ("orch: %s/applied.log records writes that already landed: %s, but no saved answer"
            " resumes them and no round-complete closes the round - apply refuses to run again;"
            " start the round over in a fresh round directory\n" % (d, landed))


def test_a_rerun_of_a_complete_round_is_refused_as_complete(root, seed, store, capsys):
    d = round_dir(root, seed)
    apply(root, seed, d, "recommended")
    files_before = snapshot(d)

    err = refused(capsys, root, seed, store, d, "", "recommended")
    assert err == (
        "orch: %s holds round-complete - this round's answer is applied and its changelog"
        " posted; run the next round, if the review has one\n" % d)
    assert snapshot(d) == files_before


def test_a_rerun_once_a_write_landed_is_refused_naming_the_writes(root, seed, store, capsys):
    d = round_dir(root, seed)
    apply(root, seed, d, "recommended")
    os.remove(str(d / "round-complete"))

    err = refused(capsys, root, seed, store, d, "", "recommended")
    assert err == stranded_message(
        d, "the body of issue #14; the changelog comment on issue #14")


def test_a_held_round_whose_writes_landed_without_a_saved_answer_is_refused_as_stranded(
        root, seed, store, capsys):
    d = round_dir(root, seed)
    (d / "fundamental.md").write_text("@@ item 2 fidelity decision A fundamental\n")
    (d / "applied.log").write_text("the body of issue #14\n")
    files_before = snapshot(d)

    err = refused(capsys, root, seed, store, d, "", "recommended")
    assert err == stranded_message(d, "the body of issue #14")
    assert snapshot(d) == files_before


def test_a_second_round_appends_its_changelog_after_the_first(root, seed):
    d = round_dir(root, seed)
    (d / "settled.md").write_text(LOG)

    assert apply(root, seed, d, "recommended", rnd="2/2") == 0
    assert read_raw(str(d / "settled.md")) == LOG + LOG.replace("Round 1 of 2", "Round 2 of 2")


# --- the answer forms ----------------------------------------------------------------


def test_all_applies_the_recommend_decline_item_too(root, seed):
    d = round_dir(root, seed)

    assert apply(root, seed, d, "all") == 0
    assert "Beta reversed." in read_raw(str(d / "spec.md"))
    assert "- (2) Reverse the plan on Beta\n" in read_raw(str(d / "changelog.md"))


def test_none_writes_no_body_and_quotes_each_declined_item(root, seed):
    d = round_dir(root, seed)
    (d / "reasons").write_text("1: the comment is stale\n")
    seed.fail("adapter_issue_body_edit")

    assert apply(root, seed, d, "none", "--reasons", str(d / "reasons")) == 0
    log = read_raw(str(d / "changelog.md"))
    assert read_raw(str(d / "spec.md")) == BODY
    assert seed.body_of(14) == BODY
    assert '- (1) "Alpha should say alpha prime." - the comment is stale\n' in log
    assert ('- (3) "Gamma contradicts the summary." / "Gamma is untestable." - left undecided\n'
            in log)
    assert '- (4) "Delta has no test." - declined\n' in log
    assert log.endswith("### Tickets\nNot checked - no edit applied\n")
    assert seed.comments_of(14) == [log]
    assert read_raw(str(d / "applied.log")) == "the changelog comment on issue #14\n"


def test_an_override_answer_names_only_its_departures(root, seed):
    d = round_dir(root, seed)
    (d / "reasons").write_text("\n1: the comment is stale\n")

    assert apply(root, seed, d, "3B, -1", "--reasons", str(d / "reasons")) == 0
    assert read_raw(str(d / "spec.md")) == BODY.replace("Gamma line.", "Gamma dropped.").replace(
        "Delta line.\n", "Delta line.\nTest note.\n")
    log = read_raw(str(d / "changelog.md"))
    assert "- (3) decision: took B - Drop gamma\n" in log
    assert '- (1) "Alpha should say alpha prime." - the comment is stale\n' in log
    assert ('- (2) "The spec reverses the plan\'s choice of beta." - spec departs from the plan:'
            ' declined as recommended: the plan chose this\n') in log
    assert "- (4) Insert a test note after Delta\n" in log
    assert seed.comments_of(14) == [log]


@pytest.mark.parametrize("answer", ["-3, +2, -4", "  -3 ,+2 ,  -4  "])
def test_plus_applies_a_recommend_decline_and_minus_leaves_a_decision_undecided(
        root, seed, answer):
    d = round_dir(root, seed)

    assert apply(root, seed, d, answer) == 0
    assert read_raw(str(d / "spec.md")) == BODY.replace("Alpha line.", "Alpha prime line.").replace(
        "Beta line.", "Beta reversed.")
    log = read_raw(str(d / "changelog.md"))
    assert "- (2) Reverse the plan on Beta\n" in log
    assert sum(1 for line in log.split("\n")
               if line.startswith("- (3) ") and line.endswith(" - left undecided")) == 2
    assert '- (4) "Delta has no test." - declined\n' in log
    assert "- (5) resolved by (4)\n" in log


def test_a_departure_matching_the_recommendation_is_recorded_as_recommended(root, seed):
    d = round_dir(root, seed)

    assert apply(root, seed, d, "3A, -2") == 0
    assert (read_raw(str(d / "changelog.md")), read_raw(str(d / "spec.md"))) == (LOG, CLEAN)


def test_a_single_dash_answer_after_the_directory_is_the_answer(root, seed):
    d = round_dir(root, seed)

    assert apply(root, seed, d, "-4") == 0
    assert "Test note." not in read_raw(str(d / "spec.md"))


@pytest.mark.parametrize("answer, message", [
    ("2, 3", "the answer '2, 3' %s - '2' is not <n><letter>, -<n> or +<n>" % FORMS),
    ("-1, -9", "the answer names item 9, which batch.md does not have"),
    ("3C", "the answer gives item 3 option C, which it does not have"),
    ("4B", "the answer gives item 4 the letter B, but item 4 is no decision item"),
    ("+3", "the answer names +3, but item 3 is a decision item: name its option, as 3A"),
    ("+4", "the answer names +4, but item 4 is not recommended for decline"),
    ("-5", "the answer names item 5, which is resolved by item 4 and takes no answer"),
    ("3B, -3", "the answer names item 3 twice"),
])
def test_an_answer_refused_before_any_write(root, seed, store, capsys, answer, message):
    d = round_dir(root, seed)
    (d / "changelog.md").write_text("old log\n")

    assert refused(capsys, root, seed, store, d, "", answer) == "orch: %s\n" % message


# --- the arguments -------------------------------------------------------------------


def test_an_unknown_long_option_is_refused_though_the_answer_may_begin_with_a_dash(
        root, seed, store, capsys):
    d = round_dir(root, seed)

    err = refused(capsys, root, seed, store, d, "", "-4", "--bogus")
    assert err.startswith("orch: unknown option: --bogus " + USAGE_HEAD)
    assert orch_spec_review(root, "apply", "-x", str(d), "-4", "--round", "1/2", "--issue", "14",
                            seed=seed) == 1
    assert capsys.readouterr().err.startswith("orch: unknown option: -x " + USAGE_HEAD)


@pytest.mark.parametrize("argv, message", [
    (["apply"], "usage: orch.sh spec-review apply"),
    (["apply", "{d}", "recommended", "--issue", "14"], "--round <k>/<n> is required"),
    (["apply", "{d}", "recommended", "--round", "3/2", "--issue", "14"],
     "round 3 is past the round count 2"),
    (["apply", "{d}", "recommended", "--round"], "--round needs a value"),
    (["apply", "{d}", "recommended", "--round", "1/2", "--issue", "14", "--ticket-reasons", "f"],
     "--ticket-reasons goes with --tickets: it holds the ticket answer's decline reasons"),
    (["apply", "{d}", "recommended", "--round", "1/1", "--unattended"],
     "--unattended needs --issue: an unattended spec review is a standalone one"),
    (["apply", "{d}", "all", "--round", "1/2", "--issue", "14", "--unattended"],
     "--unattended takes only the answer recommended, got: all"),
    (["apply", "{d}", "recommended", "--round", "1/2", "--issue", "14", "--tickets", "1B"],
     "--tickets wants recommended, all, none, retire or a list such as 1, 3, got: 1B"),
    (["apply", "{d}", "recommended", "--round", "1/2", "--issue", "1x"],
     "--issue must be a plain issue number, got: 1x"),
    (["apply", "{d}/nowhere", "recommended", "--round", "1/2", "--issue", "14"],
     "no such directory: {d}/nowhere"),
])
def test_the_arguments_refused_before_any_write(root, seed, store, capsys, argv, message):
    d = round_dir(root, seed)
    before = snapshot(store)

    assert orch_spec_review(root, *[a.replace("{d}", str(d)) for a in argv], seed=seed) == 1
    assert message.replace("{d}", str(d)) in capsys.readouterr().err
    assert snapshot(store) == before
    assert on_disk(d / "spec.fetched.md") == "absent"


@pytest.mark.parametrize("name", ["spec.md", "batch.md"])
def test_a_round_directory_missing_its_spec_or_batch_is_refused(root, seed, capsys, name):
    d = round_dir(root, seed)
    os.remove(str(d / name))

    assert apply(root, seed, d, "recommended") == 1
    assert capsys.readouterr().err == "orch: %s not found in %s\n" % (name, d)


# --- items citing a blocker -----------------------------------------------------------


def blockers_dir(root, seed):
    """The fixture with every item citing a blocker: item 1 in place of its
    comment, item 3, a decision, two of them, one in another repository, and
    item 5 #9 twice."""
    d = round_dir(root, seed)
    batch_edit(d, "@@ comment @alice 2026-01-02T00:00:00Z", "@@ blocker #5")
    for finding, blockers in (
            ("fidelity 1", "@@ blocker #6\n@@ quote\n#6 kept\nbeta."),
            ("testability 1", "@@ blocker #7\n@@ quote\n#7 never built gamma.\n"
                              "@@ blocker acme/widgets#8\n@@ quote\n#8 has gamma."),
            ("testability 2", "@@ blocker #6\n@@ quote\n#6 added delta."),
            ("testability 3", "@@ blocker #9\n@@ quote\n#9 notes delta.\n"
                              "@@ blocker #9\n@@ quote\n#9 tests delta.")):
        batch_edit(d, "@@ finding " + finding, "@@ finding %s\n%s" % (finding, blockers))
    return d


def test_every_changelog_line_of_an_item_citing_a_blocker_ends_naming_it(root, seed):
    d = blockers_dir(root, seed)

    assert apply(root, seed, d, "recommended") == 0
    assert seed.body_of(14) == CLEAN
    assert seed.comments_of(14) == ["""## Spec review
Round 1 of 2

### Consolidation
- (1) Folded in @alice's comment on Alpha (blocker #5)
- (2) "The spec reverses the plan's choice of beta." / "#6 kept beta." - spec departs from the plan: declined as recommended: the plan chose this (blocker #6)
- (3) decision: took A - Keep gamma (blocker #7, acme/widgets#8)
- (4) Insert a test note after Delta (blocker #6)
- (5) resolved by (4) (blocker #9)

### Fidelity
- (2) "The spec reverses the plan's choice of beta." / "#6 kept beta." - spec departs from the plan: declined as recommended: the plan chose this (blocker #6)

### Consistency
- (3) decision: took A - Keep gamma (blocker #7, acme/widgets#8)

### Testability
- (3) decision: took A - Keep gamma (blocker #7, acme/widgets#8)
- (4) Insert a test note after Delta (blocker #6)
- (5) resolved by (4) (blocker #9)

### Implementability
not run - timed out twice

### Tickets
None - no ticket breakdown
"""]


def test_a_declined_and_an_undecided_item_keep_their_blockers_text(root, seed):
    d = blockers_dir(root, seed)

    assert apply(root, seed, d, "none") == 0
    [log] = seed.comments_of(14)
    assert '- (1) "Alpha should say alpha prime." - declined (blocker #5)\n' in log
    assert ('- (3) "Gamma contradicts the summary." / "Gamma is untestable." /'
            ' "#7 never built gamma." / "#8 has gamma." - left undecided'
            ' (blocker #7, acme/widgets#8)\n') in log


def test_an_item_citing_a_comment_and_a_blocker_names_the_blocker(root, seed):
    d = round_dir(root, seed)
    batch_edit(d, "alpha prime.", "alpha prime.\n@@ blocker #5\n@@ quote\n#5 built alpha prime.")

    assert apply(root, seed, d, "-1") == 0
    [log] = seed.comments_of(14)
    assert ('- (1) "Alpha should say alpha prime." / "#5 built alpha prime." - declined'
            ' (blocker #5)\n') in log


@pytest.mark.parametrize("change, message", [
    (lambda d: batch_edit(d, "@@ comment @alice 2026-01-02T00:00:00Z", "@@ blocker"),
     "batch.md line 7: @@ blocker wants #<m> or <owner>/<name>#<m>"),
    (lambda d: batch_edit(d, "@@ comment @alice 2026-01-02T00:00:00Z", "@@ blocker widgets#5"),
     "batch.md line 7: @@ blocker wants #<m> or <owner>/<name>#<m>"),
    (lambda d: batch_edit(d, "@@ summary Insert a test note after Delta",
                          "@@ blocker #5\n@@ summary Insert a test note after Delta"),
     "batch.md line 48: @@ blocker must be followed by @@ quote"),
    (lambda d: batch_drop(d, 7, 10),
     "batch.md line 6: consolidation item 1 cites no @@ comment or @@ blocker"),
], ids=["no-reference", "malformed-reference", "no-quote", "neither-cited"])
def test_a_bad_blocker_citation_is_refused_before_any_write(
        root, seed, store, capsys, change, message):
    d = round_dir(root, seed)
    change(d)

    assert refused(capsys, root, seed, store, d, "", "recommended") == "orch: %s\n" % message


# --- the batch file and the lens files ------------------------------------------------


@pytest.mark.parametrize("change, message", [
    (lambda d: (d / "batch.md").write_text(BATCH + "stray text\n"),
     "batch.md line 58: text outside an @@ anchor, @@ replace or @@ quote block"),
    (lambda d: batch_line(d, 49, "Nowhere line."),
     "batch.md line 48: item 4: its anchor matches no text in the body - nothing applied,"
     " nothing written"),
], ids=["stray-text", "anchor-matching-no-text"])
def test_a_malformed_batch_file_refused_before_any_write(
        root, seed, store, capsys, change, message):
    d = round_dir(root, seed)
    (d / "settled.md").write_text("earlier round\n")
    change(d)

    err = refused(capsys, root, seed, store, d, "", "recommended")
    assert err == "orch: %s\n" % message


def test_a_corrected_batch_rerun_applies_from_the_fetched_copy(root, seed, capsys):
    d = round_dir(root, seed)
    batch_line(d, 49, "Nowhere line.")
    assert apply(root, seed, d, "recommended") == 1
    batch_line(d, 49, "Delta line.")

    assert apply(root, seed, d, "recommended") == 0
    assert read_raw(str(d / "spec.md")) == CLEAN


def test_the_fundamental_mark_is_refused_outside_autopilot(root, seed, store, capsys):
    d = round_dir(root, seed)
    batch_edit(d, "@@ item 3 consistency decision A material",
               "@@ item 3 consistency decision A fundamental")

    assert "got 'fundamental'" in refused(capsys, root, seed, store, d, "", "recommended")


def test_escaped_grammar_lines_publish_unescaped_from_a_crlf_batch(root, seed):
    body = "# Spec\n\nAlpha line.\n@@ note <text>\n\\@@ keep\nOmega.\n"
    batch = ("@@ lens fidelity ran\n@@ lens consistency not-run timed out\n"
             "@@ lens testability not-run timed out\n@@ lens implementability not-run timed"
             " out\n\n@@ item 1 fidelity apply minor\n@@ finding fidelity 1\n@@ summary Reword"
             " the quoted line\n@@ anchor\n\\@@ note <text>\n@@ replace\n\\@@ remark <text>\n"
             "@@ end\n").replace("\n", "\r\n")
    d = round_dir(root, seed, batch=batch, body=body)
    (d / "lens-fidelity.md").write_text("@@ finding 1\nReword.\n")
    for lens in ("consistency", "testability"):
        os.remove(str(d / ("lens-%s.md" % lens)))

    assert apply(root, seed, d, "recommended") == 0
    assert seed.body_of(14) == body.replace("@@ note <text>", "@@ remark <text>")


# --- --reasons and --host-fallbacks ----------------------------------------------------


@pytest.mark.parametrize("answer, reasons, message", [
    ("none", "one: why\n", "--reasons line 1: want <n>: <reason>, got 'one: why'"),
    ("none", "9: why\n", "--reasons line 1 names item 9, which batch.md does not have"),
    ("recommended", "4: why\n", "--reasons line 1 names item 4, which the answer does not decline"),
    ("none", "4: why\r\n4: again\n", "--reasons line 2 names item 4 a second time"),
])
def test_a_reasons_file_refused_before_any_write(root, seed, store, capsys, answer, reasons,
                                                 message):
    d = round_dir(root, seed)
    (d / "reasons").write_text(reasons)

    err = refused(capsys, root, seed, store, d, "", answer, "--reasons", str(d / "reasons"))
    assert err == "orch: %s\n" % message


def test_a_reasons_file_not_found_is_refused(root, seed, store, capsys):
    d = round_dir(root, seed)

    assert refused(capsys, root, seed, store, d, "", "none", "--reasons", str(d / "gone")) == (
        "orch: --reasons file not found: %s/gone\n" % d)


def test_unattended_with_host_fallbacks_writes_its_own_changelog(root, seed):
    d = round_dir(root, seed)
    batch_edit(d, "@@ lens fidelity ran", "@@ lens fidelity standalone")
    batch_drop(d, 18, 26)
    os.remove(str(d / "lens-fidelity.md"))
    (d / "hosts").write_text("AskUserQuestion fell back\n  to a plain question\n\n")

    assert apply(root, seed, d, "recommended", "--unattended", "--host-fallbacks",
                 str(d / "hosts")) == 0
    assert read_raw(str(d / "changelog.md")) == """## Spec review
Round 1 of 2
Unattended spec review, run from a quick implementation: applied as recommended.

### Consolidation
- (1) Folded in @alice's comment on Alpha

### Fidelity
not run - standalone review, no plan to check against

### Consistency
- decision (3): took A - Keep gamma, as recommended

### Testability
- decision (3): took A - Keep gamma, as recommended
- (4) Insert a test note after Delta
- (5) resolved by (4)

### Implementability
not run - timed out twice

### Tickets
None - no ticket breakdown

**Host fallbacks:** AskUserQuestion fell back to a plain question
"""
    assert read_raw(str(d / "settled.md")) == read_raw(str(d / "changelog.md"))


@pytest.mark.parametrize("make, message", [
    (lambda path: None, "--host-fallbacks file not found: {f}"),
    (lambda path: path.mkdir(), "--host-fallbacks file not found: {f}"),
    (lambda path: path.write_text("\n \n\n"), "--host-fallbacks file is empty: {f}"),
])
def test_a_host_fallbacks_file_refused_before_any_write(root, seed, store, capsys, make, message):
    d = round_dir(root, seed)
    make(d / "hosts")

    err = refused(capsys, root, seed, store, d, "", "recommended", "--host-fallbacks",
                  str(d / "hosts"))
    assert err == "orch: %s\n" % message.replace("{f}", str(d / "hosts"))


# --- the GitHub writes, their failures and --resume --------------------------------------


@pytest.mark.parametrize("operation, message", [
    ("adapter_issue_body_edit",
     "could not write the body of issue #14: gh could not replace the body of issue #14: fake"
     " gh: adapter_issue_body_edit failed - already landed: nothing"),
    ("adapter_issue_comment",
     "could not write the changelog comment on issue #14: gh could not comment on issue #14:"
     " fake gh: adapter_issue_comment failed - already landed: the body of issue #14"),
])
def test_a_failed_github_write_stops_apply_naming_what_landed(root, seed, capsys,
                                                              operation, message):
    d = round_dir(root, seed)
    (d / "settled.md").write_text("earlier round\n")
    seed.fail(operation)

    assert apply(root, seed, d, "recommended") == 1
    assert capsys.readouterr().err == (
        "orch: %s; %s/changelog.md is kept, and the review stops here\n" % (message, d))
    assert read_raw(str(d / "changelog.md")) == LOG
    assert read_raw(str(d / "settled.md")) == "earlier round\n"
    assert on_disk(d / "round-complete") == "absent"
    assert on_disk(d / "apply-answer") == "present"


def test_resume_reruns_with_the_saved_answer_skipping_what_landed(root, seed, capsys,
                                                                 tmp_path):
    d = round_dir(root, seed)
    source = tmp_path / "source"
    source.mkdir()
    (source / "reasons.src").write_text("2: the plan chose this\n")
    (d / "settled.md").write_text("earlier round\n")
    seed.fail("adapter_issue_comment")
    assert apply(root, seed, d, "recommended", "--reasons", str(source / "reasons.src")) == 1
    seed.unfail()
    assert str(source) not in read_raw(str(d / "apply-answer"))
    assert read_raw(str(d / "apply-reasons.copy")) == "2: the plan chose this\n"
    (source / "reasons.src").unlink()
    capsys.readouterr()

    assert apply(root, seed, d, "recommended") == 1
    assert capsys.readouterr().err == (
        "orch: %s/apply-answer holds the answer of an apply that died - run spec-review apply"
        " %s --resume --round 1/2 to resume it\n" % (d, d))
    assert resume(root, seed, d, rnd="2/2") == 1
    assert capsys.readouterr().err == (
        "orch: --resume --round 2/2: the saved answer in %s is for round 1/2\n" % d)

    assert resume(root, seed, d) == 0
    log = LOG.replace("declined as recommended: the plan chose this", "the plan chose this")
    assert seed.comments_of(14) == [log]
    assert seed.body_of(14) == CLEAN
    assert read_raw(str(d / "settled.md")) == "earlier round\n" + log
    assert on_disk(d / "round-complete") == "present"
    assert [on_disk(d / name) for name in ("apply-answer", "apply-reasons.copy")] == [
        "absent", "absent"]


def test_a_resume_after_the_changelog_comment_landed_makes_only_the_local_append(
        root, seed, store, capsys):
    d = round_dir(root, seed)
    (d / "settled.md").mkdir()
    assert apply(root, seed, d, "recommended") == 1
    (d / "settled.md").rmdir()
    before = snapshot(store)

    assert resume(root, seed, d) == 0
    assert snapshot(store) == before
    assert read_raw(str(d / "settled.md")) == LOG
    assert [on_disk(d / name) for name in ("apply-answer", "round-complete")] == [
        "absent", "present"]


@pytest.mark.parametrize("argv, message", [
    (["--resume", "--round", "1/2"], "--resume: {d} holds no apply-answer - there is no apply to"
                                     " resume; run apply with its answer"),
    (["--resume", "--round", "1/2", "--issue", "14"],
     "--resume takes only <dir> and --round <k>/<n>, got: --issue"),
    (["--resume"], "usage: orch.sh spec-review apply"),
    (["--resume", "--round"], "--round needs a value"),
])
def test_a_resume_with_no_apply_to_resume_is_refused(root, seed, capsys, argv, message):
    d = round_dir(root, seed)

    assert orch_spec_review(root, "apply", str(d), *argv, seed=seed) == 1
    assert message.replace("{d}", str(d)) in capsys.readouterr().err


@pytest.mark.parametrize("argv", [
    ["recommended", "--round", "1/2", "--issue", "14"],
    ["--resume", "--round", "1/2"],
], ids=["apply", "resume"])
def test_a_missing_directory_is_named_without_its_trailing_slash(root, seed, capsys, argv):
    missing = "%s/nowhere" % root

    assert orch_spec_review(root, "apply", missing + "/", *argv, seed=seed) == 1
    assert capsys.readouterr().err == "orch: no such directory: %s\n" % missing


def test_a_tail_only_resume_with_no_changelog_md_is_refused(root, seed, capsys):
    d = round_dir(root, seed)
    seed.fail("adapter_issue_comment")
    apply(root, seed, d, "recommended")
    (d / "applied.log").write_text("the changelog comment on issue #14\n")
    os.remove(str(d / "changelog.md"))
    capsys.readouterr()

    assert resume(root, seed, d) == 1
    assert capsys.readouterr().err == "orch: changelog.md not found in %s\n" % d


# --- the autopilot hold ------------------------------------------------------------------


def fundamental_dir(root, seed, name="round"):
    """The fixture with item 3, a decision, marked fundamental."""
    d = round_dir(root, seed, name)
    batch_edit(d, "@@ item 3 consistency decision A material",
               "@@ item 3 consistency decision A fundamental")
    return d


def test_the_hold_run_writes_fundamental_md_and_nothing_to_github(root, seed, store):
    d = fundamental_dir(root, seed)
    before = snapshot(store)

    assert apply(root, seed, d, "recommended", env=AUTOPILOT_ONLY) == 0
    assert snapshot(store) == before
    assert (read_raw(str(d / "spec.md")), read_raw(str(d / "spec.fetched.md"))) == (BODY, BODY)
    held = BATCH.split("@@ item 3 ")[1].split("@@ item 4 ")[0]
    assert read_raw(str(d / "fundamental.md")) == "".join(
        line + "\n" for line in BATCH.split("\n")[:4]) + (
        "@@ item 3 " + held).replace("decision A material", "decision A fundamental")
    assert [on_disk(d / n) for n in ("apply-answer", "round-complete", "settled.md")] == [
        "absent"] * 3


def test_a_held_item_followed_by_another_keeps_its_trailing_blank_line(root, seed):
    d = round_dir(root, seed)
    batch_edit(d, "@@ item 4 testability apply minor", "@@ item 4 testability apply fundamental")
    batch_edit(d, "@@ finding testability 2", "@@ finding testability 2\n@@ why held back")

    assert apply(root, seed, d, "recommended", env=AUTOPILOT_ONLY) == 0
    assert read_raw(str(d / "fundamental.md")).endswith("Test note.\n@@ end\n\n")


@pytest.mark.parametrize("answer, message", [
    ("3C", "the answer gives item 3 option C, which it does not have"),
    ("-4", "the answer names item 4, which is not a fundamental item - the resumed answer"
           " names only fundamental items, the rest being taken as recommended"),
])
def test_the_reply_run_refuses_an_answer_the_held_items_cannot_take(
        root, seed, store, capsys, answer, message):
    d = fundamental_dir(root, seed)
    apply(root, seed, d, "recommended", env=AUTOPILOT_ONLY)

    assert refused(capsys, root, seed, store, d, "", answer, env=AUTOPILOT_ONLY) == (
        "orch: %s\n" % message)


def test_the_hold_run_refuses_an_answer_naming_a_held_item(root, seed, store, capsys):
    d = fundamental_dir(root, seed)

    assert refused(capsys, root, seed, store, d, "", "3B", env=AUTOPILOT_ONLY) == (
        "orch: the answer names item 3, a fundamental item held back for the human's reply -"
        " it takes no answer in this run\n")


def test_the_reply_run_applies_the_whole_batch_and_posts_one_changelog(root, seed):
    d = fundamental_dir(root, seed)
    apply(root, seed, d, "recommended", env=AUTOPILOT_ONLY)

    assert apply(root, seed, d, "3B", env=AUTOPILOT_ONLY) == 0
    assert read_raw(str(d / "spec.md")).split("\n")[4] == "Gamma dropped."
    assert seed.body_of(14) == read_raw(str(d / "spec.md"))
    [log] = seed.comments_of(14)
    assert "- (1) Folded in @alice's comment on Alpha\n" in log
    assert "- (3) decision: took B - Drop gamma\n" in log
    assert read_raw(str(d / "settled.md")).count("## Spec review\n") == 1
    assert on_disk(d / "fundamental.md") == "absent"
    assert on_disk(d / "round-complete") == "present"


def test_a_reply_run_whose_changelog_failed_resumes_keeping_fundamental_md(root, seed,
                                                                          capsys):
    d = fundamental_dir(root, seed)
    apply(root, seed, d, "recommended", env=AUTOPILOT_ONLY)
    seed.fail("adapter_issue_comment")
    assert apply(root, seed, d, "3B", env=AUTOPILOT_ONLY) == 1
    seed.unfail()
    assert "already landed: the body of issue #14;" in capsys.readouterr().err
    assert apply(root, seed, d, "3B", env=AUTOPILOT_ONLY) == 1
    assert "--resume" in capsys.readouterr().err
    assert on_disk(d / "fundamental.md") == "present"

    assert resume(root, seed, d, env=AUTOPILOT_ONLY) == 0
    assert len(seed.comments_of(14)) == 1
    assert on_disk(d / "fundamental.md") == "absent"
    assert on_disk(d / "round-complete") == "present"


# The #1915 reproduction: a minor edit rewrites text a fundamental item
# anchors; the reply run applies the batch in batch order.
NIGHTLY = "Exports run nightly and write one file."
NIGHTLY_ITEMS = """@@ item 1 consistency apply fundamental
@@ finding consistency 1
@@ summary Run exports nightly in one place
@@ anchor
Exports run nightly
@@ replace
Exports run nightly (kept)
@@ end
@@ why Keep the schedule
@@ item 2 testability apply minor
@@ finding testability 1
@@ summary Reword nightly
@@ anchor
nightly
@@ replace
each night
@@ end
""" + "".join("""@@ item %d %s decline material not wanted
@@ finding %s %d
@@ summary Leave %s %d be
@@ anchor
write one file
@@ replace
write one file
@@ end
@@ why Out of scope
""" % (n, lens, lens, k, lens, k) for n, lens, k in (
    (3, "fidelity", 1), (4, "testability", 2), (5, "testability", 3)))


@pytest.mark.parametrize("answer, published", [
    ("recommended", "Exports run each night (kept) and write one file."),
    ("-1", "Exports run each night and write one file."),
    ("none", "Exports run each night and write one file."),
])
def test_the_reply_run_applies_the_batch_in_batch_order(root, seed, answer, published):
    batch = "".join(line + "\n" for line in BATCH.split("\n")[:5]) + NIGHTLY_ITEMS
    d = round_dir(root, seed, batch=batch, body=NIGHTLY)
    assert apply(root, seed, d, "recommended", env=AUTOPILOT_ONLY) == 0
    assert (read_raw(str(d / "spec.md")), seed.body_of(14)) == (NIGHTLY, NIGHTLY)

    assert apply(root, seed, d, answer, env=AUTOPILOT_ONLY) == 0
    assert seed.body_of(14) == published
    [log] = seed.comments_of(14)
    if answer != "recommended":
        assert '- (1) "Gamma contradicts the summary." - declined\n' in log


def test_an_attended_apply_of_a_held_round_completes_it(root, seed):
    d = fundamental_dir(root, seed)
    apply(root, seed, d, "recommended", env=AUTOPILOT_ONLY)
    batch_edit(d, "@@ item 3 consistency decision A fundamental",
               "@@ item 3 consistency decision A material")

    assert apply(root, seed, d, "recommended") == 0
    assert on_disk(d / "round-complete") == "present"
    assert on_disk(d / "fundamental.md") == "absent"


# --- flow mode ---------------------------------------------------------------------------


def test_flow_mode_applies_on_the_flow_s_issue(root, seed):
    flow_state(root, "spec", "14")
    d = round_dir(root, seed)

    assert apply(root, seed, d, "recommended", issue=None, rnd="1/1") == 0
    assert seed.body_of(14) == CLEAN
    assert "Round 1 of 1" in seed.comments_of(14)[0]


@pytest.mark.parametrize("state, message", [
    ("", "no issue recorded in state - the spec phase must publish one first"),
    ("done", "the flow on issue #14 is done - spec-review apply acts only on an active flow's"
             " issue; for another issue use --issue <n>"),
])
def test_flow_mode_refuses_before_any_write(root, seed, store, capsys, state, message):
    if state == "":
        flow_state(root, "spec", "")
    elif state == "done":
        flow_state(root, "done", "14")
    d = round_dir(root, seed)
    before = snapshot(store)

    assert apply(root, seed, d, "recommended", issue=None, env={"CLAUDECODE": "1"}) == 1
    assert capsys.readouterr().err == "orch: %s\n" % message
    assert snapshot(store) == before
    assert on_disk(d / "spec.fetched.md") == "absent"


def test_issue_mode_never_reads_state_json(root, seed):
    flow_state(root, "done", "14").write_text('{"phase": "do')
    d = round_dir(root, seed)

    assert apply(root, seed, d, "recommended") == 0
    assert seed.body_of(14) == CLEAN
