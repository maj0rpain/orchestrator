"""The spec-review noun's apply --tickets, run in-process against FakeGit and
the gh fake's store: the pause before any GitHub write when an applied edit
meets a ticket breakdown, then the --tickets rerun - ticket text edits, then
edges, one transaction per ticket and kind with the removals first, then the
body, then any retire, then the changelog comment - every ticket-step refusal
before any write, a failure at each GitHub write naming what landed, and
--resume across the ticket writes. One case calls
tickets_follow directly, with no listing handed in, the seam no apply run
reaches: it lists the breakdown once itself and refuses an item naming no
sub-issue of it. The cases and messages
are the ones the bash spec-review apply section's ticket step pinned, save those
with no bash original: the cases of orch.spec_review_apply's departures from
bash, among them the edges grouped per ticket and kind, which bash wrote one at
a time, the edge refused over a blocker of another repository, and the resume of
a retire ended by a lost copy of its ticket reasons; and cases the Python suite
added, among them the direct tickets_follow call. The fixture batch is
test_spec_review_apply.py's."""
from __future__ import annotations

import contextlib
import os

import pytest

from conftest import AUTOPILOT_ONLY, FOREIGN_BLOCKER, edit, fake, snapshot
from orch import spec_round
from orch.breakdown_save_point import BreakdownSavePoint
from orch.common import die, read_raw, text_file_append
from orch.spec_review_batch import Violations
from orch.spec_review_tickets import tickets_answer, tickets_follow, tickets_parse
from orch.spec_round import Round, label_retire
from test_spec_review_apply import (BODY, CLEAN, apply, batch_edit,
                                    on_disk, refused, resume, round_dir)

T20 = "## What to build\n\nBuild alpha.\n\n## Blocked by\n\nNone (can start immediately)\n"
T21 = "## What to build\n\nBuild gamma.\n\n## Blocked by\n\n- #20\n"

# The fixture tickets.md, bash's srt_dir's: item 1 on line 2 (its anchor on
# 4), item 2 on 10, item 3 on 11, item 4 on 12 (its anchor on 14), item 5 on
# 19 and the @@ closed line on 20.
TICKETS = """@@ recommend apply
@@ item 1 ticket 20 apply
@@ summary #20 builds alpha prime
@@ anchor
Build alpha.
@@ replace
Build alpha prime.
@@ end

@@ item 2 unblock 21 by 20 apply
@@ item 3 block 20 by 21 apply
@@ item 4 ticket 21 decline gamma is unchanged
@@ summary #21 builds gamma twice
@@ anchor
Build gamma.
@@ replace
Build gamma twice.
@@ end
@@ item 5 block 21 by 20 decline already there
@@ closed 22 the gamma API
"""

TICKETS_SECTION = """### Tickets
- (1) #20 builds alpha prime
- (2) #21 no longer blocked by #20
- (3) #20 now blocked by #21
- (4) "Build gamma twice." - declined as recommended: gamma is unchanged
- (5) "block #21 by #20" - declined as recommended: already there
- #22 closed, built against the earlier spec: the gamma API
"""

RETIRED_SECTION = """### Tickets
- retired, to be broken down again
- #22 closed, built against the earlier spec: the gamma API
"""

WRITES = """ticket #20's body
unblock #21 by #20
block #20 by #21
the body of issue #14
the changelog comment on issue #14
"""


def tickets_dir(root, seed, name="round", tickets=TICKETS):
    """The fixture round directory, with #14 broken down into open #20 and
    #21 (#21 blocked by #20) and closed #22, and tickets.md drafted."""
    d = round_dir(root, seed, name)
    seed.issue(20, "open")
    seed.body(20, T20)
    seed.issue(21, "open")
    seed.body(21, T21)
    seed.issue(22, "closed")
    for n in (20, 21, 22):
        seed.sub_issue(14, n)
    seed.blocked_by(21, 20)
    (d / "tickets.md").write_text(tickets)
    return d


def fetch(d):
    """The tickets' bodies fetched into ticket-<n>.md, as the session
    fetches them after the pause."""
    (d / "ticket-20.md").write_text(T20)
    (d / "ticket-21.md").write_text(T21)


def unlink_breakdown(seed):
    """#14's ticket breakdown gone: each of its sub-issues unlinked, through
    the gh fake."""
    gh = fake(seed)
    for n in seed.sub_issues_of(14):
        gh.sub_issue_unlink(14, n)


def ticket_files(d):
    return [read_raw(str(d / name)) for name in ("spec.md", "ticket-20.md", "ticket-21.md",
                                       "changelog.md")]


def outcome(d, seed):
    """Everything a ticket run leaves: the round's files and the bodies
    published."""
    return ticket_files(d) + [seed.body_of(n) for n in (14, 20, 21)]


def ticket_refused(capsys, root, seed, store, d, *args, env=None):
    """refused, the ticket files unchanged too: its stderr."""
    before = ticket_files(d)
    err = refused(capsys, root, seed, store, d, "", *args, env=env)
    assert ticket_files(d) == before
    return err


def died_applying(capsys, root, seed, d):
    """The apply of <d> with every recommended edit dies: its stderr."""
    assert apply(root, seed, d, "recommended", "--tickets", "recommended") == 1
    return capsys.readouterr().err


# --- the pause --------------------------------------------------------------------------


def test_an_applied_edit_and_a_breakdown_pause_with_exit_3_before_any_github_write(
        root, seed, store, capsys):
    d = tickets_dir(root, seed)
    before = snapshot(store)

    assert apply(root, seed, d, "recommended") == 3
    assert capsys.readouterr().out == "sub-issues\n"
    assert snapshot(store) == before
    assert read_raw(str(d / "spec.md")) == CLEAN
    assert [on_disk(d / n) for n in ("apply-answer", "changelog.md", "settled.md")] == [
        "absent"] * 3
    assert apply(root, seed, d, "recommended") == 3


def test_with_the_breakdown_gone_the_rerun_applies_from_the_fetched_copy_once(root, seed):
    d = tickets_dir(root, seed)
    apply(root, seed, d, "recommended")
    unlink_breakdown(seed)

    assert apply(root, seed, d, "recommended") == 0
    assert read_raw(str(d / "spec.md")) == CLEAN


def test_a_collapsed_breakdown_pauses_too(root, seed, capsys):
    d = round_dir(root, seed)
    seed.body(14, BODY + "\n## Ticket\n\nThe one ticket.\n")

    assert apply(root, seed, d, "recommended") == 3
    assert capsys.readouterr().out == "collapsed\n"


def test_a_pause_clears_a_resumed_run_s_saved_answer(root, seed):
    d = tickets_dir(root, seed)
    unlink_breakdown(seed)
    seed.fail("adapter_issue_body_edit")
    apply(root, seed, d, "recommended")
    seed.unfail()
    for n in (20, 21, 22):
        seed.sub_issue(14, n)

    assert resume(root, seed, d) == 3
    assert on_disk(d / "apply-answer") == "absent"


@pytest.mark.parametrize("operation, message", [
    ("adapter_sub_issues", "ticket exists #14 exited 2: gh could not list sub-issues of #14: fake"
                           " gh: adapter_sub_issues failed - nothing written"),
    ("adapter_issue_body", "ticket exists #14 exited 2: gh could not read issue #14's body: fake"
                           " gh: adapter_issue_body failed - nothing written"),
])
def test_a_ticket_exists_failure_is_refused_before_any_write(root, seed, store, capsys,
                                                            operation, message):
    d = round_dir(root, seed)
    seed.fail(operation)

    assert refused(capsys, root, seed, store, d, "", "recommended") == "orch: %s\n" % message
    assert on_disk(d / "changelog.md") == "absent"


def test_the_autopilot_hold_run_takes_no_pause_and_the_reply_run_does(root, seed, store):
    d = tickets_dir(root, seed)
    batch_edit(d, "@@ item 3 consistency decision A material",
               "@@ item 3 consistency decision A fundamental")
    assert apply(root, seed, d, "recommended", env=AUTOPILOT_ONLY) == 0
    assert on_disk(d / "fundamental.md") == "present"
    before = snapshot(store)

    assert apply(root, seed, d, "3B", env=AUTOPILOT_ONLY) == 3
    assert snapshot(store) == before
    assert on_disk(d / "fundamental.md") == "present"
    fetch(d)
    assert apply(root, seed, d, "3B", "--tickets", "recommended", env=AUTOPILOT_ONLY) == 0
    assert len(seed.comments_of(14)) == 1


# --- the --tickets rerun -------------------------------------------------------------------


def test_the_tickets_rerun_edits_tickets_then_edges_then_the_body_then_comments(root, seed):
    d = tickets_dir(root, seed)
    apply(root, seed, d, "recommended")
    fetch(d)

    assert apply(root, seed, d, "recommended", "--tickets", "recommended") == 0
    assert read_raw(str(d / "ticket-20.fetched.md")) == T20
    assert read_raw(str(d / "ticket-20.md")) == T20.replace("Build alpha.", "Build alpha prime.")
    assert seed.body_of(20) == T20.replace("Build alpha.", "Build alpha prime.").replace(
        "None (can start immediately)", "- #21")
    assert seed.body_of(21) == T21.replace("- #20", "None (can start immediately)")
    assert (seed.blockers_of(20), seed.blockers_of(21)) == ([21], [])
    assert seed.body_of(14) == CLEAN
    assert read_raw(str(d / "changelog.md")).endswith("\n\n" + TICKETS_SECTION)
    assert seed.comments_of(14) == [read_raw(str(d / "changelog.md"))]
    assert read_raw(str(d / "applied.log")) == WRITES


def test_a_clean_tickets_run_gives_the_pause_and_rerun_s_result(root, seed, tmp_path):
    d = tickets_dir(root, seed)
    apply(root, seed, d, "recommended")
    fetch(d)
    apply(root, seed, d, "recommended", "--tickets", "recommended")
    after = outcome(d, seed)
    unlink_breakdown(seed)
    d = tickets_dir(root, seed, "clean")
    fetch(d)

    assert apply(root, seed, d, "recommended", "--tickets", "recommended") == 0
    assert outcome(d, seed) == after


def test_an_other_ticket_list_edits_before_its_edge_with_its_reasons(root, seed):
    d = tickets_dir(root, seed)
    fetch(d)
    (d / "treasons").write_text("5: the edge stays\n")

    assert apply(root, seed, d, "recommended", "--tickets", "1, 2, 4", "--ticket-reasons",
                 str(d / "treasons")) == 0
    assert seed.body_of(20) == T20.replace("Build alpha.", "Build alpha prime.")
    assert seed.body_of(21) == T21.replace("Build gamma.", "Build gamma twice.").replace(
        "- #20", "None (can start immediately)")
    assert seed.blockers_of(20) == []
    log = read_raw(str(d / "changelog.md"))
    assert "- (4) #21 builds gamma twice\n" in log
    assert '- (3) "block #20 by #21" - declined\n' in log
    assert '- (5) "block #21 by #20" - the edge stays\n' in log
    assert read_raw(str(d / "applied.log")).startswith(
        "ticket #20's body\nticket #21's body\nunblock #21 by #20\n")


def test_none_writes_no_ticket_and_quotes_a_declined_text_edit(root, seed):
    d = tickets_dir(root, seed)
    fetch(d)
    (d / "treasons").write_text("1: alpha is fine\n")

    assert apply(root, seed, d, "recommended", "--tickets", "none", "--ticket-reasons",
                 str(d / "treasons")) == 0
    assert seed.body_of(20) == T20
    assert '- (1) "Build alpha prime." - alpha is fine\n' in read_raw(str(d / "changelog.md"))
    assert read_raw(str(d / "applied.log")) == (
        "the body of issue #14\nthe changelog comment on issue #14\n")


RETIRE_WRITES = ("the body of issue #14\nthe retire of #14's ticket breakdown\n"
                 "the changelog comment on issue #14\n")


def assert_retired(seed):
    """#14's breakdown retired: no ticket linked, #20 and #21 closed as not
    planned."""
    assert seed.sub_issues_of(14) == []
    for n in (20, 21):
        assert (seed.state_of(n), seed.reason_of(n)) == ("CLOSED", "not planned"), f"#{n}"


@pytest.mark.parametrize("how", ["retire", "recommended"])
def test_a_retire_runs_after_the_publish_editing_no_ticket(root, seed, how):
    d = tickets_dir(root, seed)
    fetch(d)
    if how == "recommended":
        edit(d / "tickets.md", "@@ recommend apply", "@@ recommend retire")
    seed.fail_after("adapter_sub_issues", 1)

    assert apply(root, seed, d, "recommended", "--tickets", how) == 0
    assert_retired(seed)
    assert "Build alpha." in seed.body_of(20)
    assert read_raw(str(d / "applied.log")) == RETIRE_WRITES
    assert read_raw(str(d / "changelog.md")).endswith("\n" + RETIRED_SECTION)


def test_a_resume_after_a_landed_retire_keeps_reporting_the_retire(root, seed, capsys):
    d = tickets_dir(root, seed)
    fetch(d)
    seed.fail_after("adapter_issue_comment", 1)
    assert apply(root, seed, d, "recommended", "--tickets", "retire") == 1
    seed.unfail()
    assert "the retire of #14's ticket breakdown\n" in read_raw(str(d / "applied.log"))

    assert resume(root, seed, d) == 0
    assert read_raw(str(d / "changelog.md")).endswith("\n" + RETIRED_SECTION)
    assert len([c for c in seed.comments_of(14) if c.startswith("## Spec review")]) == 1


def test_a_retire_answer_is_not_refused_for_a_ticket_outside_the_breakdown(root, seed):
    d = tickets_dir(root, seed, tickets="@@ recommend retire\n@@ item 1 ticket 99 apply\n"
                                        "@@ summary s\n@@ anchor\nnightly\n@@ replace\nhourly\n"
                                        "@@ end\n")
    seed.issue(99, "open")
    seed.body(99, "Unrelated issue: nightly backup job.")

    assert apply(root, seed, d, "recommended", "--tickets", "retire") == 0
    assert seed.body_of(99) == "Unrelated issue: nightly backup job."


def test_none_affected_is_recorded_and_writes_no_ticket(root, seed):
    d = tickets_dir(root, seed, tickets="@@ none-affected\n")

    assert apply(root, seed, d, "recommended", "--tickets", "recommended") == 0
    assert read_raw(str(d / "changelog.md")).endswith("### Tickets\nNone - no ticket affected\n")
    assert seed.body_of(20) == T20


def test_unattended_pauses_too_and_takes_only_tickets_recommended(root, seed, store, capsys):
    d = tickets_dir(root, seed)
    assert apply(root, seed, d, "recommended", "--unattended") == 3
    fetch(d)
    assert "--unattended takes only --tickets recommended" in ticket_refused(
        capsys, root, seed, store, d, "recommended", "--unattended", "--tickets", "all")

    assert apply(root, seed, d, "recommended", "--unattended", "--tickets", "recommended") == 0
    assert seed.blockers_of(20) == [21]


def test_every_file_option_is_copied_so_a_resume_reads_the_copies(root, seed, tmp_path):
    d = tickets_dir(root, seed)
    fetch(d)
    sources = {}
    for name, text in (("reasons", "2: the plan chose this\n"),
                       ("treasons", "5: the edge stays\n"), ("hosts", "fell back\n")):
        (tmp_path / name).mkdir()
        sources[name] = tmp_path / name / name
        sources[name].write_text(text)
    seed.fail("adapter_issue_comment")
    assert apply(root, seed, d, "recommended", "--reasons", str(sources["reasons"]),
                 "--tickets", "1, 2, 4", "--ticket-reasons", str(sources["treasons"]),
                 "--host-fallbacks", str(sources["hosts"])) == 1
    seed.unfail()
    assert str(tmp_path) not in read_raw(str(d / "apply-answer")).replace(str(d), "")
    assert [on_disk(d / ("apply-%s.copy" % o)) for o in ("reasons", "ticket-reasons",
                                                          "host-fallbacks")] == ["present"] * 3
    for path in sources.values():
        path.unlink()

    assert resume(root, seed, d) == 0
    assert "**Host fallbacks:** fell back" in seed.comments_of(14)[0]


COLLAPSED_TICKETS = ("@@ recommend apply\n@@ item 1 section apply\n@@ summary The ticket builds"
                     " alpha prime first\n@@ anchor\nBuild the spec.\n@@ replace\nBuild the spec,"
                     " alpha prime first.\n@@ end\n")


def collapsed_dir(root, seed):
    """The fixture with #14's breakdown collapsed into its body, and a ##
    Ticket item drafted."""
    d = round_dir(root, seed)
    spec_body = BODY + "\n## Ticket\n\nBuild the spec.\n"
    (d / "spec.md").write_text(spec_body)
    seed.body(14, spec_body)
    (d / "tickets.md").write_text(COLLAPSED_TICKETS)
    return d


def test_a_collapsed_ticket_edit_is_published_with_the_body(root, seed):
    d = collapsed_dir(root, seed)

    assert apply(root, seed, d, "recommended", "--tickets", "recommended") == 0
    assert seed.body_of(14) == CLEAN + "\n## Ticket\n\nBuild the spec, alpha prime first.\n"
    assert read_raw(str(d / "applied.log")) == (
        "the body of issue #14\nthe changelog comment on issue #14\n")
    assert read_raw(str(d / "changelog.md")).endswith("- (1) The ticket builds alpha prime first\n")


# --- refusals before any write ------------------------------------------------------------


def test_tickets_md_missing_is_refused(root, seed, store, capsys):
    d = tickets_dir(root, seed)
    os.remove(str(d / "tickets.md"))

    assert ticket_refused(capsys, root, seed, store, d, "recommended", "--tickets",
                          "recommended") == (
        "orch: tickets.md not found in %s - --tickets answers the ticket items it holds\n" % d)


@pytest.mark.parametrize("tickets, answer, reasons, message", [
    ("@@ item 1 ticket 20 apply\n", "recommended", None,
     "tickets.md line 1: @@ recommend comes first: @@ recommend apply or @@ recommend retire"),
    (TICKETS, "1, 9", None,
     "the --tickets answer names ticket item 9, which tickets.md does not have"),
    (TICKETS, "1, 1", None, "the --tickets answer names ticket item 1 twice"),
    (TICKETS, "none", "one: why\n",
     "--ticket-reasons line 1: want <n>: <reason>, got 'one: why'"),
    (TICKETS, "recommended", "1: why\n",
     "--ticket-reasons line 1 names ticket item 1, which the --tickets answer does not decline"),
    (TICKETS, "1,", None,
     "the --tickets answer '1,' is not recommended, all, none, retire or a list such as 1, 3 -"
     " '' is no ticket item"),
    ("@@ recommend apply\n@@ item 1 ticket 20 apply\n@@ anchor\nx\n@@ replace\ny\n@@ end\n",
     "recommended", None, "tickets.md line 2: item 1 has no @@ summary"),
])
def test_a_ticket_file_answer_or_reason_refused_before_any_write(
        root, seed, store, capsys, tickets, answer, reasons, message):
    d = tickets_dir(root, seed, tickets=tickets)
    fetch(d)
    flags = ["--tickets", answer]
    if reasons is not None:
        (d / "treasons").write_text(reasons)
        flags += ["--ticket-reasons", str(d / "treasons")]

    assert ticket_refused(capsys, root, seed, store, d, "recommended", *flags) == (
        "orch: %s\n" % message)


def test_a_ticket_item_with_no_ticket_file_takes_no_fetched_copy(root, seed, store, capsys):
    d = tickets_dir(root, seed)

    assert ticket_refused(capsys, root, seed, store, d, "recommended", "--tickets",
                          "recommended") == (
        "orch: tickets.md line 2: ticket item 1: ticket-20.md not found in %s - fetch each"
        " ticket a ticket item names into it - nothing written\n" % d)
    fetch(d)
    edit(d / "tickets.md", "Build alpha.\n@@ replace", "Nowhere.\n@@ replace")
    ticket_refused(capsys, root, seed, store, d, "recommended", "--tickets", "recommended")
    assert read_raw(str(d / "ticket-20.fetched.md")) == T20


@pytest.mark.parametrize("old, new, answer, message", [
    ("Build alpha.\n@@ replace", "Nowhere.\n@@ replace", "recommended",
     "tickets.md line 4: ticket item 1 (#20): its anchor matches no text in the body"),
    ("@@ item 1 ticket", "@@ item 1 ticket", "all",
     "tickets.md line 19: ticket item 5: #21 is already blocked by #20"),
    ("@@ item 2 unblock 21 by 20 apply", "@@ item 2 unblock 20 by 21 apply", "recommended",
     "tickets.md line 10: ticket item 2: #20 is not blocked by #21"),
    ("@@ item 1 ticket 20 apply", "@@ item 1 ticket 99 apply", "recommended",
     "tickets.md line 2: ticket item 1: #99 is not a ticket of #14's breakdown"),
    ("@@ item 1 ticket 20 apply", "@@ item 1 ticket 22 apply", "recommended",
     "tickets.md line 2: ticket item 1: #22 is a closed ticket of #14's breakdown"),
    ("@@ closed 22 ", "@@ closed 20 ", "recommended",
     "tickets.md line 20: #20 is an open ticket of #14's breakdown"),
    ("@@ item 1 ticket 20 apply\n@@ summary #20 builds alpha prime\n@@ anchor\nBuild alpha.",
     "@@ item 1 section apply\n@@ summary s\n@@ anchor\nAlpha line.", "recommended",
     "tickets.md line 2: ticket item 1: a ## Ticket item, but #14's breakdown is sub-issues"),
])
def test_every_ticket_step_error_names_its_line_and_writes_nothing(
        root, seed, store, capsys, old, new, answer, message):
    d = tickets_dir(root, seed)
    fetch(d)
    seed.issue(99, "open")
    seed.body(99, "Unrelated issue: nightly backup job.")
    edit(d / "tickets.md", old, new)
    before = ticket_files(d)
    store_before = snapshot(store)

    assert apply(root, seed, d, "recommended", "--tickets", answer) == 1
    assert capsys.readouterr().err == "orch: %s - nothing written\n" % message
    assert ticket_files(d) == before
    assert snapshot(store) == store_before


@pytest.mark.parametrize("old, new, message", [
    ("@@ item 1 section apply", "@@ item 1 section decline not now",
     "tickets.md line 4: ticket item 1 (## Ticket): its anchor matches no text in the body"),
    ("@@ item 1 section apply", "@@ item 1 section apply",
     "tickets.md line 4: ticket item 1 (## Ticket): its anchor matches no text in the body"),
    ("@@ item 1 section apply\n@@ summary The ticket builds alpha prime first\n@@ anchor\n"
     "Nowhere.", "@@ item 1 ticket 20 apply\n@@ summary s\n@@ anchor\nNowhere.",
     "tickets.md line 2: ticket item 1: #20 is not a ticket of #14's breakdown"),
])
def test_a_collapsed_breakdown_s_ticket_step_errors(root, seed, store, capsys, old, new,
                                                    message):
    d = collapsed_dir(root, seed)
    edit(d / "tickets.md", "Build the spec.\n@@ replace", "Nowhere.\n@@ replace")
    edit(d / "tickets.md", old, new)

    err = refused(capsys, root, seed, store, d, "", "recommended", "--tickets", "recommended")
    assert err == "orch: %s - nothing written\n" % message


def test_a_collapsed_ticket_anchor_on_text_the_batch_replaced_is_refused(root, seed, store,
                                                                        capsys):
    d = collapsed_dir(root, seed)
    edit(d / "tickets.md", "Build the spec.\n@@ replace", "Alpha line.\n@@ replace")

    assert "ticket item 1 (## Ticket): its anchor matches no text" in refused(
        capsys, root, seed, store, d, "", "recommended", "--tickets", "recommended")


def test_an_edge_whose_blocker_is_closed_is_added(root, seed):
    d = tickets_dir(root, seed)
    fetch(d)
    edit(d / "tickets.md", "@@ item 3 block 20 by 21 apply", "@@ item 3 block 20 by 22 apply")

    assert apply(root, seed, d, "recommended", "--tickets", "recommended") == 0
    assert 22 in seed.blockers_of(20)


# --- a failed ticket-step write -------------------------------------------------------------


@pytest.mark.parametrize("how, operation, after, message", [
    ("recommended", "adapter_issue_body_edit", 0,
     "could not write ticket #20's body: gh could not replace the body of issue #20: fake gh:"
     " adapter_issue_body_edit failed - already landed: nothing"),
    ("recommended", "adapter_blocker_remove", 0,
     "could not write unblock #21 by #20: gh could not remove a blocking edge from ticket #21 on"
     " #20: fake gh: adapter_blocker_remove failed - already landed: ticket #20's body"),
    ("recommended", "adapter_blocker_add", 0,
     "could not write block #20 by #21: gh could not add a blocking edge from ticket #20 on #21:"
     " fake gh: adapter_blocker_add failed - already landed: ticket #20's body; unblock #21 by"
     " #20"),
    ("retire", "adapter_issue_close", 0,
     "could not write the retire of #14's ticket breakdown: gh could not close ticket #20: fake"
     " gh: adapter_issue_close failed - already landed: the body of issue #14"),
    ("recommended", "adapter_issue_comment", 0,
     "could not write the changelog comment on issue #14: gh could not comment on issue #14:"
     " fake gh: adapter_issue_comment failed - already landed: ticket #20's body; unblock #21"
     " by #20; block #20 by #21; the body of issue #14"),
])
def test_a_failed_ticket_step_write_stops_apply_naming_what_landed(
        root, seed, capsys, how, operation, after, message):
    d = tickets_dir(root, seed)
    fetch(d)
    seed.fail_after(operation, after)

    assert apply(root, seed, d, "recommended", "--tickets", how) == 1
    assert capsys.readouterr().err == (
        "orch: %s; %s/changelog.md is kept, and the review stops here\n" % (message, d))
    assert on_disk(d / "changelog.md") == "present"


def test_a_failed_read_inside_a_ticket_write_stops_apply_too(root, seed, capsys):
    d = tickets_dir(root, seed)
    fetch(d)
    # The ticket text write reads nothing; the blockers read is the edges'.
    seed.fail("adapter_blockers")

    err = died_applying(capsys, root, seed, d)
    assert err.startswith("orch: could not write unblock #21 by #20: gh could not ")
    assert "already landed: ticket #20's body;" in err


def test_a_resume_after_a_failed_edge_skips_the_writes_that_landed_and_lists_the_sub_issues_once(
        root, seed):
    d = tickets_dir(root, seed)
    fetch(d)
    seed.fail("adapter_blocker_add")
    assert apply(root, seed, d, "recommended", "--unattended", "--tickets", "recommended") == 1
    seed.unfail()
    seed.fail("adapter_blocker_remove")
    seed.fail_after("adapter_sub_issues", 1)

    assert resume(root, seed, d) == 0
    assert read_raw(str(d / "applied.log")) == WRITES
    assert (seed.blockers_of(20), seed.blockers_of(21)) == ([21], [])


def test_an_edge_on_a_ticket_with_a_blocker_of_another_repository_stops_apply_till_a_resume(
        root, seed, capsys):
    d = tickets_dir(root, seed)
    fetch(d)
    edit(d / "tickets.md", "@@ item 2 unblock 21 by 20 apply",
         "@@ item 2 unblock 21 by 20 decline it stays")
    edit(d / "tickets.md", "@@ item 3 block 20 by 21 apply", "@@ item 3 block 20 by 22 apply")
    seed.issue(12, "open")
    seed.foreign_blocker(20, "other-owner/other-repo", 12)
    edited = T20.replace("Build alpha.", "Build alpha prime.")

    assert died_applying(capsys, root, seed, d) == (
        "orch: could not write block #20 by #22: gh could not read ticket #20's blockers: %s"
        " - already landed: ticket #20's body; %s/changelog.md is kept, and the review stops"
        " here\n" % (FOREIGN_BLOCKER % 20, d))
    assert (seed.body_of(20), seed.blockers_of(20)) == (edited, [])
    assert (seed.body_of(14), seed.comments_of(14)) == (BODY, [])

    # A second write of the ticket's edit would lose this later line.
    seed.body(20, "A later line.\n\n" + edited)
    seed.no_foreign_blocker(20)
    assert resume(root, seed, d) == 0
    assert seed.body_of(20) == "A later line.\n\n" + edited.replace(
        "None (can start immediately)", "- #22")
    assert seed.blockers_of(20) == [22]
    assert seed.body_of(14) == CLEAN
    assert seed.comments_of(14) == [read_raw(str(d / "changelog.md"))]


# --- one transaction per ticket and kind of edge change --------------------------------------


THREE_BLOCKS = ("@@ recommend apply\n@@ item 1 block 20 by 23 apply\n"
                "@@ item 2 block 20 by 21 apply\n@@ item 3 block 20 by 22 apply\n")
BODY_WRITES = "the body of issue #14\nthe changelog comment on issue #14\n"


def edges_dir(root, seed, tickets, blocked=()):
    """tickets_dir on <tickets>, with open #23 and #24 in #14's breakdown too
    and the tickets fetched. Each (ticket, blockers) of <blocked> gives that
    ticket those blockers, on GitHub and in its ## Blocked by section, in
    place of the fixture's."""
    d = tickets_dir(root, seed, tickets=tickets)
    fetch(d)
    for n in (23, 24):
        seed.issue(n, "open")
        seed.sub_issue(14, n)
    for n, blockers in blocked:
        body = "Build it.\n\n" + blocked_by(*blockers)
        seed.blocked_by(n, *blockers)
        seed.body(n, body)
        (d / ("ticket-%d.md" % n)).write_text(body)
    return d


def blocked_by(*blockers):
    """The ## Blocked by section listing <blockers>, as a ticket body ends."""
    return "## Blocked by\n\n" + "".join("- #%d\n" % b for b in blockers)


def test_several_blockers_on_one_ticket_land_in_one_transaction(root, seed):
    d = edges_dir(root, seed, THREE_BLOCKS)
    # The read before the edges and the one that verifies them; the ticket's
    # body, then the issue's.
    seed.fail_after("adapter_blockers", 2)
    seed.fail_after("adapter_issue_body_edit", 2)

    assert apply(root, seed, d, "recommended", "--tickets", "recommended") == 0
    assert sorted(seed.blockers_of(20)) == [21, 22, 23]
    assert seed.body_of(20).endswith(blocked_by(21, 22, 23))
    assert read_raw(str(d / "applied.log")) == (
        "block #20 by #23\nblock #20 by #21\nblock #20 by #22\n" + BODY_WRITES)


def test_a_swapped_edge_is_removed_before_it_is_added_the_other_way(root, seed):
    d = edges_dir(root, seed, "@@ recommend apply\n@@ item 1 block 20 by 21 apply\n"
                              "@@ item 2 unblock 21 by 20 apply\n")

    assert apply(root, seed, d, "recommended", "--tickets", "recommended") == 0
    assert (seed.blockers_of(20), seed.blockers_of(21)) == ([21], [])
    assert read_raw(str(d / "applied.log")) == (
        "unblock #21 by #20\nblock #20 by #21\n" + BODY_WRITES)


def test_interleaved_edge_items_land_one_transaction_per_ticket_and_kind_removals_first(
        root, seed):
    d = edges_dir(root, seed, "@@ recommend apply\n"
                              "@@ item 1 block 21 by 23 apply\n"
                              "@@ item 2 unblock 20 by 22 apply\n"
                              "@@ item 3 unblock 21 by 20 apply\n"
                              "@@ item 4 block 20 by 24 apply\n"
                              "@@ item 5 block 21 by 24 apply\n"
                              "@@ item 6 unblock 20 by 23 apply\n"
                              "@@ item 7 unblock 21 by 22 apply\n",
                  blocked=[(20, (22, 23)), (21, (20, 22))])
    # Four groups: two blockers reads and one body each, then the issue's body.
    seed.fail_after("adapter_blockers", 8)
    seed.fail_after("adapter_issue_body_edit", 5)

    assert apply(root, seed, d, "recommended", "--tickets", "recommended") == 0
    assert (sorted(seed.blockers_of(20)), sorted(seed.blockers_of(21))) == ([24], [23, 24])
    assert read_raw(str(d / "applied.log")) == (
        "unblock #20 by #22\nunblock #20 by #23\nunblock #21 by #20\nunblock #21 by #22\n"
        "block #21 by #23\nblock #21 by #24\nblock #20 by #24\n" + BODY_WRITES)


def test_an_edge_two_items_name_is_recorded_once_at_its_first_place(root, seed):
    d = edges_dir(root, seed, "@@ recommend apply\n@@ item 1 block 20 by 22 apply\n"
                              "@@ item 2 block 20 by 21 apply\n@@ item 3 block 20 by 22 apply\n")

    assert apply(root, seed, d, "recommended", "--tickets", "recommended") == 0
    assert sorted(seed.blockers_of(20)) == [21, 22]
    assert read_raw(str(d / "applied.log")) == (
        "block #20 by #22\nblock #20 by #21\n" + BODY_WRITES)


# --- a group of edges that dies, and its resume ----------------------------------------------


TWO_BLOCKS = ("@@ recommend apply\n@@ item 1 block 20 by 21 apply\n"
              "@@ item 2 block 20 by 22 apply\n")
TWO_BLOCKS_LABELS = "block #20 by #21\nblock #20 by #22\n"


def fail_edge_writes(seed):
    """Every later edge write fails, an addition or a removal."""
    seed.fail("adapter_blocker_add")
    seed.fail("adapter_blocker_remove")


@pytest.fixture
def unrecorded(monkeypatch):
    """unrecorded(*labels): a context in which the applied.log record of
    exactly those labels, the labels of one write, does not land."""
    @contextlib.contextmanager
    def patched(*labels):
        def append(path, text, unappended):
            if text == "\n".join(labels):
                die(unappended)
            text_file_append(path, text, unappended)

        with monkeypatch.context() as patch:
            patch.setattr(spec_round, "text_file_append", append)
            yield

    return patched


def test_a_group_that_dies_names_every_edge_and_its_resume_finishes_it(root, seed, capsys):
    d = edges_dir(root, seed, TWO_BLOCKS)
    seed.fail_after("adapter_blocker_add", 1)

    assert died_applying(capsys, root, seed, d) == (
        "orch: could not write block #20 by #21; block #20 by #22: gh could not add a blocking"
        " edge from ticket #20 on #22: fake gh: adapter_blocker_add failed - already landed:"
        " nothing; %s/changelog.md is kept, and the review stops here\n" % d)
    assert seed.blockers_of(20) == [21]
    assert on_disk(d / "applied.log") == "absent"
    seed.unfail()

    assert resume(root, seed, d) == 0
    assert seed.blockers_of(20) == [21, 22]
    assert read_raw(str(d / "applied.log")) == TWO_BLOCKS_LABELS + BODY_WRITES


def test_a_resume_never_writes_an_edge_an_older_run_recorded(root, seed, capsys):
    d = edges_dir(root, seed, TWO_BLOCKS)
    seed.fail("adapter_blocker_add")
    died_applying(capsys, root, seed, d)
    seed.unfail()
    # As a run that recorded each edge alone left it, #21's edge since removed
    # by hand.
    (d / "applied.log").write_text("block #20 by #21\n")

    assert resume(root, seed, d) == 0
    assert seed.blockers_of(20) == [22]
    assert read_raw(str(d / "applied.log")) == TWO_BLOCKS_LABELS + BODY_WRITES


def test_a_group_that_dies_after_its_edges_landed_is_resumed_with_no_edge_write(
        root, seed, capsys):
    d = edges_dir(root, seed, TWO_BLOCKS)
    seed.fail("adapter_issue_body_edit")

    assert "could not write block #20 by #21; block #20 by #22: " in died_applying(
        capsys, root, seed, d)
    assert seed.blockers_of(20) == [21, 22]
    assert on_disk(d / "applied.log") == "absent"
    seed.unfail()
    fail_edge_writes(seed)

    assert resume(root, seed, d) == 0
    assert seed.body_of(20).endswith(blocked_by(21, 22))
    assert read_raw(str(d / "applied.log")) == TWO_BLOCKS_LABELS + BODY_WRITES


def test_a_landed_group_applied_log_missed_is_named_whole_and_recorded_by_the_resume(
        root, seed, capsys, unrecorded):
    d = edges_dir(root, seed, TWO_BLOCKS)

    with unrecorded("block #20 by #21", "block #20 by #22"):
        assert died_applying(capsys, root, seed, d) == (
            "orch: block #20 by #21; block #20 by #22 landed, but %s/applied.log could not"
            " record it\n" % d)
    assert seed.blockers_of(20) == [21, 22]
    fail_edge_writes(seed)

    assert resume(root, seed, d) == 0
    assert read_raw(str(d / "applied.log")) == TWO_BLOCKS_LABELS + BODY_WRITES


def test_one_landed_edge_applied_log_missed_is_named_alone(root, seed, capsys, unrecorded):
    d = edges_dir(root, seed, "@@ recommend apply\n@@ item 1 block 20 by 21 apply\n")

    with unrecorded("block #20 by #21"):
        assert died_applying(capsys, root, seed, d) == (
            "orch: block #20 by #21 landed, but %s/applied.log could not record it\n" % d)


@pytest.fixture
def partly_recorded(root, seed, capsys):
    """A dead round of THREE_BLOCKS whose applied.log records the edge by
    #21 alone, which landed: its directory."""
    d = edges_dir(root, seed, THREE_BLOCKS)
    seed.fail("adapter_blocker_add")
    died_applying(capsys, root, seed, d)
    seed.unfail()
    fake(seed).blocker_add(20, 21)
    (d / "applied.log").write_text("block #20 by #21\n")
    return d


def test_a_partly_recorded_group_that_dies_names_only_the_edges_still_to_write(
        root, seed, capsys, partly_recorded):
    d = partly_recorded
    fail_edge_writes(seed)

    assert resume(root, seed, d) == 1
    assert capsys.readouterr().err == (
        "orch: could not write block #20 by #23; block #20 by #22: gh could not add a blocking"
        " edge from ticket #20 on #22: fake gh: adapter_blocker_add failed - already landed:"
        " block #20 by #21; %s/changelog.md is kept, and the review stops here\n" % d)
    assert read_raw(str(d / "applied.log")) == "block #20 by #21\n"


def test_a_partly_recorded_group_applied_log_misses_names_only_the_edges_it_wrote(
        root, seed, capsys, unrecorded, partly_recorded):
    d = partly_recorded

    with unrecorded("block #20 by #23", "block #20 by #22"):
        assert resume(root, seed, d) == 1
    assert capsys.readouterr().err == (
        "orch: block #20 by #23; block #20 by #22 landed, but %s/applied.log could not record"
        " it\n" % d)


def test_an_unblock_group_that_dies_stops_before_any_block_and_its_resume_removes_the_rest(
        root, seed, capsys):
    d = edges_dir(root, seed, "@@ recommend apply\n@@ item 1 block 20 by 23 apply\n"
                              "@@ item 2 unblock 21 by 20 apply\n"
                              "@@ item 3 unblock 21 by 22 apply\n",
                  blocked=[(21, (20, 22))])
    seed.fail_after("adapter_blocker_remove", 1)

    assert "could not write unblock #21 by #20; unblock #21 by #22: " in died_applying(
        capsys, root, seed, d)
    assert (seed.blockers_of(20), seed.blockers_of(21)) == ([], [22])
    assert on_disk(d / "applied.log") == "absent"
    seed.unfail()
    seed.fail_after("adapter_blocker_remove", 1)

    assert resume(root, seed, d) == 0
    assert (seed.blockers_of(20), seed.blockers_of(21)) == ([23], [])
    assert read_raw(str(d / "applied.log")) == (
        "unblock #21 by #20\nunblock #21 by #22\nblock #20 by #23\n" + BODY_WRITES)


# --- one sub-issue listing per run ----------------------------------------------------------


def test_an_edge_run_lists_the_sub_issues_once_and_reads_no_edge_precondition(root, seed):
    d = tickets_dir(root, seed)
    fetch(d)
    seed.fail_after("adapter_sub_issues", 1)
    seed.fail("adapter_issue_state")
    seed.fail("adapter_issue_parent")

    assert apply(root, seed, d, "recommended", "--tickets", "recommended") == 0
    assert (seed.blockers_of(20), seed.blockers_of(21)) == ([21], [])
    assert read_raw(str(d / "applied.log")) == WRITES


def test_a_collapsed_retire_run_lists_once_and_cuts_the_ticket_section(root, seed):
    d = collapsed_dir(root, seed)
    seed.fail_after("adapter_sub_issues", 1)

    assert apply(root, seed, d, "recommended", "--tickets", "retire") == 0
    assert seed.body_of(14) == CLEAN


def test_a_resume_whose_retire_was_pending_lists_the_sub_issues_once(root, seed):
    d = tickets_dir(root, seed)
    fetch(d)
    seed.fail("adapter_issue_body_edit")
    assert apply(root, seed, d, "recommended", "--tickets", "retire") == 1
    seed.unfail()
    seed.fail_after("adapter_sub_issues", 1)

    assert resume(root, seed, d) == 0
    assert_retired(seed)
    assert read_raw(str(d / "applied.log")) == RETIRE_WRITES


def test_a_resume_after_a_retire_died_part_way_lists_once_and_retires_the_rest(root, seed):
    d = tickets_dir(root, seed)
    fetch(d)
    seed.fail_after("adapter_issue_close", 1)
    assert apply(root, seed, d, "recommended", "--tickets", "retire") == 1
    seed.unfail()
    assert seed.sub_issues_of(14) == [21, 22]
    seed.fail_after("adapter_sub_issues", 1)

    assert resume(root, seed, d) == 0
    assert_retired(seed)


def test_tickets_follow_with_no_listing_lists_once_and_refuses_an_item_naming_no_sub_issue(
        root, seed, capsys):
    d = tickets_dir(root, seed, tickets="@@ recommend apply\n@@ item 1 block 20 by 21 apply\n"
                                         "@@ item 2 block 99 by 20 apply\n")
    seed.fail_after("adapter_sub_issues", 1)
    items = tickets_parse(read_raw(str(d / "tickets.md")), Violations(collect=False))

    with pytest.raises(SystemExit):
        tickets_follow(fake(seed), items, tickets_answer(items, "recommended"), Round(str(d)),
                       CLEAN, "sub-issues", "14")
    assert capsys.readouterr().err == ("orch: tickets.md line 3: ticket item 2: #99 is not a"
                                       " ticket of #14's breakdown - nothing written\n")


# --- a resume of a retire that had hidden the breakdown ---------------------------------------


def published_save_point(root):
    """#14's breakdown save point, holding its published marker: its
    directory."""
    save_point = BreakdownSavePoint(str(root), "14")
    save_point.save_draft("the approved draft\n")
    save_point.mark_published()
    return save_point.directory


@pytest.mark.parametrize("how", ["retire", "recommended"])
def test_a_resume_finishes_a_retire_that_died_after_its_last_unlink(root, seed, how):
    d = tickets_dir(root, seed)
    fetch(d)
    if how == "recommended":
        edit(d / "tickets.md", "@@ recommend apply", "@@ recommend retire")
    save_point = published_save_point(root)
    seed.fail("adapter_issue_body")
    assert apply(root, seed, d, "recommended", "--tickets", how) == 1
    seed.unfail()
    assert seed.sub_issues_of(14) == []
    assert read_raw(str(d / "applied.log")) == "the body of issue #14\n"
    # The retire's own reads, and no breakdown check beside them.
    seed.fail_after("adapter_sub_issues", 1)
    seed.fail_after("adapter_issue_body", 1)

    assert resume(root, seed, d) == 0
    assert_retired(seed)
    assert read_raw(str(d / "applied.log")) == RETIRE_WRITES
    assert read_raw(str(d / "changelog.md")).endswith("\n" + RETIRED_SECTION)
    assert seed.comments_of(14) == [read_raw(str(d / "changelog.md"))]
    assert on_disk(save_point) == "absent"


def test_a_resume_finishes_a_collapsed_retire_that_died_after_its_ticket_cut(root, seed,
                                                                            monkeypatch):
    d = collapsed_dir(root, seed)
    save_point = published_save_point(root)
    with monkeypatch.context() as patched:
        patched.setattr(BreakdownSavePoint, "remove", lambda self: die("planted"))
        assert apply(root, seed, d, "recommended", "--tickets", "retire") == 1
    assert seed.body_of(14) == CLEAN

    assert resume(root, seed, d) == 0
    assert read_raw(str(d / "applied.log")) == RETIRE_WRITES
    assert read_raw(str(d / "changelog.md")).endswith(
        "\n### Tickets\n- retired, to be broken down again\n")
    assert on_disk(save_point) == "absent"


def test_a_resume_records_a_landed_retire_applied_log_missed_and_repeats_no_write(
        root, seed, unrecorded):
    d = tickets_dir(root, seed)
    fetch(d)

    with unrecorded(label_retire("14")):
        assert apply(root, seed, d, "recommended", "--tickets", "retire") == 1
    assert_retired(seed)
    assert read_raw(str(d / "applied.log")) == "the body of issue #14\n"

    assert resume(root, seed, d) == 0
    assert read_raw(str(d / "applied.log")) == RETIRE_WRITES
    assert read_raw(str(d / "changelog.md")).endswith("\n" + RETIRED_SECTION)
    assert [len(seed.comments_of(n)) for n in (20, 21, 22)] == [1, 1, 1]


def dead_apply_of_no_breakdown(root, seed, tickets, answer, *flags):
    """A round whose apply --tickets <answer> found #14's breakdown already
    gone and died on the body write; no tickets.md when <tickets> is None."""
    d = tickets_dir(root, seed, tickets=tickets or "")
    if tickets is None:
        os.remove(str(d / "tickets.md"))
    unlink_breakdown(seed)
    seed.fail("adapter_issue_body_edit")
    assert apply(root, seed, d, "recommended", "--tickets", answer, *flags) == 1
    seed.unfail()
    return d


def test_a_resume_of_a_dead_retire_that_found_no_breakdown_takes_the_retire(root, seed):
    save_point = published_save_point(root)
    d = dead_apply_of_no_breakdown(root, seed, TICKETS, "retire")

    assert resume(root, seed, d) == 0
    assert read_raw(str(d / "applied.log")) == RETIRE_WRITES
    assert read_raw(str(d / "changelog.md")).endswith("\n" + RETIRED_SECTION)
    assert on_disk(save_point) == "absent"


@pytest.mark.parametrize("tickets, reasons", [
    (None, None),
    ("no ticket item\n", None),
    (TICKETS, "1: why\n"),
], ids=["missing", "unparsed", "reasons-refused"])
def test_a_resume_whose_tickets_md_is_missing_or_refused_reads_the_live_breakdown(
        root, seed, tmp_path, tickets, reasons):
    flags = []
    if reasons is not None:
        (tmp_path / "treasons").write_text(reasons)
        flags = ["--ticket-reasons", str(tmp_path / "treasons")]
    d = dead_apply_of_no_breakdown(root, seed, tickets, "retire", *flags)

    assert resume(root, seed, d) == 0
    assert read_raw(str(d / "applied.log")) == (
        "the body of issue #14\nthe changelog comment on issue #14\n")
    assert read_raw(str(d / "changelog.md")).endswith(
        "\n### Tickets\nNone - no ticket breakdown\n")


@pytest.mark.parametrize("answer, code", [("retire", 1), ("recommended", 0)])
def test_a_resume_whose_ticket_reasons_copy_is_lost_dies_only_when_its_saved_answer_retires(
        root, seed, store, tmp_path, capsys, answer, code):
    (tmp_path / "treasons").write_text("\n")
    d = dead_apply_of_no_breakdown(root, seed, TICKETS, answer,
                                   "--ticket-reasons", str(tmp_path / "treasons"))
    capsys.readouterr()
    copy = str(d / "apply-ticket-reasons.copy")
    os.remove(copy)
    before = snapshot(store)

    assert resume(root, seed, d) == code
    if answer == "retire":
        assert capsys.readouterr().err == "orch: could not read %s\n" % copy
        assert snapshot(store) == before
    else:
        assert read_raw(str(d / "changelog.md")).endswith(
            "\n### Tickets\nNone - no ticket breakdown\n")


def test_a_resume_whose_retire_is_logged_keeps_it_on_the_label_alone(root, seed, capsys):
    d = tickets_dir(root, seed)
    fetch(d)
    seed.fail_after("adapter_issue_comment", 1)
    assert apply(root, seed, d, "recommended", "--tickets", "retire") == 1
    seed.unfail()
    capsys.readouterr()
    os.remove(str(d / "tickets.md"))
    seed.fail("adapter_sub_issues")

    assert resume(root, seed, d) == 1
    assert "tickets.md not found in" in capsys.readouterr().err
