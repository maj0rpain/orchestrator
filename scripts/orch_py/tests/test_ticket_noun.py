"""The ticket noun's entry, run in-process in a FakeGit checkout under
tmp_path against the gh fake on a tmp_path store - the cases of the bash
ticket sections for the verbs the noun takes: the usage lines of `next`,
`parent`, `retire`, `report`, `publish`, `exists`, `block`, `unblock` and
`close`, `publish` (its argument checks before any write, the second
--blocked-by refusal, the verify-then-die arms and the `## Blocked by`
section), `next` and `list` ordering, `report save` and `report show` in bash's
layout, `parent`, the verbs already in Python - `exists` (the no-repo exit 2,
#3050), `block`, `unblock`, `retire` (the save point and the untrusted
comments, #334) and `reset` - through the entry, where test_ticket.py's
function-level cases do not already reach them, and the landing verbs' cases
that read no real git state: close's flag and number refusals (leaving the
issue open), reclaim's non-number parent, close of a ticket with no worktree,
close's GitHub refusal and merge's no-worktree refusal, on a FakeGit listing no
worktrees, and reclaim's guard (ADR-0054) on a FakeGit
answering the current branch, and its detached-checkout refusal on one
answering none. Under a root given relative to the directory the FakeGit runs
in, `report`, `reset`, `retire` and `publish` read the checkout's files at its
resolved directory, and report save's refusal names the root as given. A
report save that writes adds the git exclude lines first, in the clone's exclude
file under tmp_path, where bash added none. The
landing verbs' other cases, and two of reclaim's guard cases proving a refusal
discards nothing, run in a real repository, in test_ticket_landing.py.
The cases are bash's save those of orch.ticket's departures from bash, which
have no bash original, among them `publish` of a body file that cannot be read.
Nor have those of an issue of another repository, whose bare number bash took as
one of this repo's, and of the reads and the body edit `publish` no longer makes
around its link, which orch.breakdown names, nor cases the Python suite added,
among them those under a relative root."""
from __future__ import annotations

import pytest

from conftest import (AUTOPILOT, CLAUDE, FOREIGN_BLOCKER, FOREIGN_LEFT_OUT, FOREIGN_PARENT_NONE,
                      GH_502, RECLAIM_ACTIVE, RECLAIM_DONE, TICKET_PARENT,
                      CloseReasonsRecorded, died_of, exclude_of, fake, hold_flow, labels_doc,
                      no_worktrees, report_path, save_report, seed_common_dir, seed_foreign_12,
                      snapshot,
                      sub_issue_line, unreadable, write_labels_doc, wt_path)
from orch import ticket
from orch.cli import run_context
from orch.git_fake import FakeGit
from orch.repo import REPO_REMEDY


# The git exclude file a `report save` that found none leaves.
EXCLUDE_LINES = ".orchestrator/\n.scratch/\n"


def orch_ticket(root, seed, *argv, env=None, gh=None, git=None, relative=False):
    """`orch.sh ticket <argv>` in-process, in a context made at the checkout
    at <root>, on <seed>'s store unless <gh> is given, under <env> (Claude
    Code's plain session when None), from the git adapter <git> - a FakeGit
    at <root> when None, its common directory <root>/.git, made when it is not
    there: its exit code. With <relative>, the checkout is
    handed as the relative root <root>'s name, the default FakeGit made at
    <root>'s parent, so the root as given names no checkout from the
    process's directory, and only the handle's resolved directory, <root>,
    does."""
    if git is None:
        git = FakeGit(toplevel=str(root.parent if relative else root))
        seed_common_dir(git, root)
    context = run_context(git, CLAUDE if env is None else env,
                          root.name if relative else str(root))
    return ticket.run(list(argv), context, gh=fake(seed) if gh is None else gh)


# --- ticket next and ticket list -----------------------------------------------------


@pytest.fixture
def published(seed):
    """#90's breakdown in the order GitHub published it: open #452, open
    #450 blocked by open #451, closed #453 and open #454, blocked by closed
    #453 alone."""
    for n in (90, 450, 451, 452, 453, 454):
        seed.issue(n, "open")
    seed.issue(453, "closed")
    for n in (452, 450, 451, 453, 454):
        seed.sub_issue(90, n)
    seed.blocked_by(450, 451)
    seed.blocked_by(454, 453)


def test_next_prints_the_open_unblocked_tickets_in_publish_order(root, seed, capsys, published):
    assert orch_ticket(root, seed, "next", "90", env=CLAUDE) == 0

    assert capsys.readouterr() == ("452\n451\n454\n", "")


def test_list_prints_every_sub_issue_with_its_state_in_publish_order(root, seed, capsys,
                                                                     published):
    seed.issue(91, "open")

    assert orch_ticket(root, seed, "list", "90") == 0
    assert orch_ticket(root, seed, "list", "91") == 0

    assert capsys.readouterr() == ("452 open\n450 open\n451 open\n453 closed\n454 open\n", "")


def test_next_refuses_a_parent_that_is_no_plain_number(root, seed, capsys):
    seed.offline()

    assert died_of(capsys, lambda: orch_ticket(root, seed, "next", "abc")) == (
        1, "", "orch: parent must be a plain issue number, got: abc\n")


def test_next_dies_when_github_cannot_list_the_sub_issues(root, seed, capsys, published):
    seed.fail("adapter_sub_issues", GH_502)

    assert died_of(capsys, lambda: orch_ticket(root, seed, "next", "90")) == (
        1, "", "orch: gh could not list sub-issues of #90: HTTP 502: Bad Gateway\n")


def test_next_and_list_leave_out_a_sub_issue_of_another_repository_naming_it(
        root, seed, capsys, published):
    seed.issue(12, "open")
    seed.foreign_sub_issue(90, "other-owner/other-repo", 12)

    assert orch_ticket(root, seed, "next", "90") == 0
    assert capsys.readouterr() == ("452\n451\n454\n", FOREIGN_LEFT_OUT % 90)

    assert orch_ticket(root, seed, "list", "90") == 0
    assert capsys.readouterr() == (
        "452 open\n450 open\n451 open\n453 closed\n454 open\n", FOREIGN_LEFT_OUT % 90)


def test_list_leaves_a_sub_issue_of_another_repository_out_of_a_lagged_listing_naming_it(
        root, seed, capsys, published):
    seed.lag("adapter_sub_issues", 1, "\n".join((
        sub_issue_line(90, 12, "OPEN", "0", repo="other-owner/other-repo"),
        sub_issue_line(90, 452, "OPEN", "0"))))

    assert orch_ticket(root, seed, "list", "90") == 0

    assert capsys.readouterr() == ("452 open\n", FOREIGN_LEFT_OUT % 90)


def test_next_lists_an_open_ticket_whose_only_blocker_is_of_another_repository(
        root, seed, capsys, published):
    seed.issue(12, "open")
    seed.foreign_blocker(452, "other-owner/other-repo", 12)

    assert orch_ticket(root, seed, "next", "90") == 0

    assert capsys.readouterr() == ("452\n451\n454\n", "")


# --- ticket parent --------------------------------------------------------------------


@pytest.mark.parametrize("n, printed", [("700", "95\n"), ("95", "")])
def test_parent_prints_the_parent_or_nothing_for_no_sub_issue(root, seed, capsys, n, printed):
    seed.issue(95, "open")
    seed.issue(700, "open")
    seed.sub_issue(95, 700)

    assert orch_ticket(root, seed, "parent", n) == 0

    assert capsys.readouterr() == (printed, "")


def test_parent_prints_nothing_for_a_parent_in_another_repository_warning_of_it(
        root, seed, capsys):
    seed.issue(12, "open")
    seed.issue(700, "open")
    seed.foreign_parent(700, "other-owner/other-repo", 12)

    assert orch_ticket(root, seed, "parent", "700") == 0

    assert capsys.readouterr() == ("", FOREIGN_PARENT_NONE % 700)


@pytest.mark.parametrize("stderr, reason", [(None, "fake gh: adapter_issue_parent failed"),
                                            (GH_502, "HTTP 502: Bad Gateway")])
def test_a_parent_github_cannot_read_dies_printing_nothing(root, seed, capsys, stderr, reason):
    seed.issue(700, "open")
    seed.fail("adapter_issue_parent", stderr)

    assert died_of(capsys, lambda: orch_ticket(root, seed, "parent", "700")) == (
        1, "", "orch: gh could not read issue #700's parent: %s\n" % reason)


def test_parent_refuses_a_ticket_that_is_no_plain_number(root, seed, capsys):
    seed.offline()

    assert died_of(capsys, lambda: orch_ticket(root, seed, "parent", "abc")) == (
        1, "", "orch: not a plain issue number: abc\n")


# --- ticket report --------------------------------------------------------------------


def test_a_saved_report_shows_byte_for_byte_and_a_resave_replaces_it(root, seed,
                                                                       capsysbinary, tmp_path):
    seed.offline()
    report = tmp_path / "report.md"
    report.write_bytes(b"Ticket: #1\n")
    assert orch_ticket(root, seed, "report", "save", "700", str(report)) == 0
    report.write_bytes(b"Ticket: #2\ncaf\xc3\xa9 \xff")
    assert orch_ticket(root, seed, "report", "save", "700", str(report)) == 0
    assert capsysbinary.readouterr() == (b"", b"")

    assert orch_ticket(root, seed, "report", "show", "700") == 0

    assert capsysbinary.readouterr() == (b"Ticket: #2\ncaf\xc3\xa9 \xff", b"")
    assert sorted(p.name for p in report_path(root, 700).parent.iterdir()) == ["700.md"]


def test_show_with_no_report_saved_dies(root, seed, capsys):
    seed.offline()

    assert died_of(capsys, lambda: orch_ticket(root, seed, "report", "show", "700")) == (
        1, "", "orch: no saved report for ticket #700\n")
    assert not exclude_of(root).exists()


def empty_file(path):
    path.write_bytes(b"")


def full_directory(path):
    """A directory at <path> holding a file, so its size is not 0 on any
    file system, and it is refused as unreadable, never as empty."""
    path.mkdir()
    (path / "inner").write_text("x\n")


# How each refused report file is put at its path, and the refusal, before the
# path is filled in.
REFUSED_REPORTS = pytest.mark.parametrize("plant, message", [
    (lambda path: None, "report file {} is missing or empty - nothing saved"),
    (empty_file, "report file {} is missing or empty - nothing saved"),
    (full_directory, "could not save ticket #700's report"),
], ids=["missing", "empty", "unreadable"])


@REFUSED_REPORTS
def test_a_refused_report_file_leaves_no_exclude_file_and_no_reports_directory(
        root, seed, capsys, tmp_path, plant, message):
    seed.offline()
    report = tmp_path / "report.md"
    plant(report)

    assert died_of(capsys, lambda: orch_ticket(root, seed, "report", "save", "700",
                                               str(report))) == (
        1, "", "orch: %s\n" % message.format(report))
    assert not exclude_of(root).exists()
    assert not (root / ".orchestrator").exists()


@REFUSED_REPORTS
def test_a_refused_report_file_keeps_the_report_saved_before(root, seed, capsys, tmp_path,
                                                             plant, message):
    seed.offline()
    report_path(root, 700).parent.mkdir(parents=True)
    report_path(root, 700).write_bytes(b"kept\n")
    report = tmp_path / "report.md"
    plant(report)

    assert died_of(capsys, lambda: orch_ticket(root, seed, "report", "save", "700",
                                               str(report))) == (
        1, "", "orch: %s\n" % message.format(report))
    assert report_path(root, 700).read_bytes() == b"kept\n"


@pytest.fixture
def report(tmp_path):
    """A returned ticket report's file: its path."""
    path = tmp_path / "report.md"
    path.write_text("Ticket: #700\n")
    return str(path)


def test_report_save_excludes_the_plugin_s_directories(root, seed, capsys, report):
    seed.offline()

    assert orch_ticket(root, seed, "report", "save", "700", report) == 0

    assert exclude_of(root).read_text() == EXCLUDE_LINES


def test_an_exclude_file_that_cannot_be_written_stops_report_save_before_any_write(
        root, seed, capsys, report):
    seed.offline()
    exclude_of(root).mkdir(parents=True)

    assert died_of(capsys, lambda: orch_ticket(root, seed, "report", "save", "700", report)) == (
        1, "", "orch: cannot add .orchestrator/, .scratch/ to the git exclude file %s\n"
        % exclude_of(root))
    assert not (root / ".orchestrator").exists()


def test_under_a_relative_root_a_report_saves_and_shows_at_the_checkout_s_directory(
        root, seed, capsys, tmp_path, elsewhere):
    seed.offline()
    report = tmp_path / "report.md"
    report.write_text("Ticket: #700\n")

    assert orch_ticket(root, seed, "report", "save", "700", str(report), relative=True) == 0
    assert orch_ticket(root, seed, "report", "show", "700", relative=True) == 0

    assert capsys.readouterr() == ("Ticket: #700\n", "")
    assert report_path(root, 700).read_text() == "Ticket: #700\n"
    assert list(elsewhere.iterdir()) == [elsewhere / ".git"]


def test_under_a_relative_root_a_reports_directory_it_cannot_make_is_named_under_the_root(
        root, seed, capsys, tmp_path, elsewhere):
    seed.offline()
    (root / ".orchestrator").write_text("not a directory\n")
    report = tmp_path / "report.md"
    report.write_text("Ticket: #700\n")

    assert died_of(capsys, lambda: orch_ticket(root, seed, "report", "save", "700",
                                               str(report), relative=True)) == (
        1, "", "orch: could not create repo/.orchestrator/reports\n")
    assert exclude_of(root).read_text() == EXCLUDE_LINES


@pytest.mark.parametrize("argv", [("save", "x1", "f"), ("show", "x1")])
def test_report_refuses_a_ticket_that_is_no_plain_number(root, seed, capsys, argv):
    seed.offline()

    assert died_of(capsys, lambda: orch_ticket(root, seed, "report", *argv)) == (
        1, "", "orch: not a plain issue number: %s\n" % argv[1])


# --- ticket publish -------------------------------------------------------------------

PUBLISH_USAGE = ("usage: orch.sh ticket publish <parent> <title> <body-file>"
                 " [--blocked-by N,N,...]")
UNBLOCKED = "Build the thing.\n\n## Blocked by\n\nNone (can start immediately)\n"
BLOCKED_BY_99 = "Build the thing.\n\n## Blocked by\n\n- #99\n"


@pytest.fixture
def body(tmp_path):
    """A ticket body file reading "Build the thing.": its path, a str."""
    path = tmp_path / "body.md"
    path.write_text("Build the thing.\n")
    return str(path)


@pytest.fixture
def parent(seed):
    """Open #50, the parent the tickets publish under, its next new issue
    #100."""
    seed.issue(50, "open")
    seed.next_issue(100)


def test_publish_creates_labels_links_and_prints_the_new_ticket(root, seed, capsys, body,
                                                               parent):
    assert orch_ticket(root, seed, "publish", "50", "First ticket", body) == 0

    assert capsys.readouterr() == ("100\n", "")
    assert seed.title_of(100) == "First ticket"
    assert seed.body_of(100) == UNBLOCKED
    assert seed.labels_of(100) == ["ready-for-agent"]
    assert seed.sub_issues_of(50) == [100]
    assert not (root / ".orchestrator").exists()


def test_under_a_relative_root_publish_labels_by_the_doc_at_the_checkout_s_directory(
        root, seed, capsys, body, parent, elsewhere):
    write_labels_doc(root, labels_doc(("ready-for-agent", "agent ready")))

    assert orch_ticket(root, seed, "publish", "50", "First ticket", body, relative=True) == 0

    assert capsys.readouterr() == ("100\n", "")
    assert seed.labels_of(100) == ["agent ready"]


def test_publish_adds_each_blocking_edge_once_and_lists_them_ascending(root, seed, capsys,
                                                                       body, parent):
    for title in ("A", "B"):
        orch_ticket(root, seed, "publish", "50", title, body)

    assert orch_ticket(root, seed, "publish", "50", "C", body, "--blocked-by", "101,100,101") == 0

    assert capsys.readouterr() == ("100\n101\n102\n", "")
    assert seed.blockers_of(102) == [100, 101]
    assert seed.body_of(102) == (
        "Build the thing.\n\n## Blocked by\n\n- #100\n- #101\n")


def test_publish_with_an_empty_blocked_by_publishes_unblocked(root, seed, capsys, body,
                                                              parent):
    assert orch_ticket(root, seed, "publish", "50", "Unblocked", body, "--blocked-by", "") == 0

    assert capsys.readouterr() == ("100\n", "")
    assert seed.blockers_of(100) == []


@pytest.mark.parametrize("argv, message", [
    (("50", "", "{body}"), "the title is empty"),
    (("50", "Title", "/nonexistent/body.md"), "body file not found: /nonexistent/body.md"),
    (("abc", "Title", "{body}"), "parent must be a plain issue number, got: abc"),
    (("50", "Title", "{body}", "--blocked-by", "1,,2"),
     "--blocked-by must be plain issue numbers, got: 1,,2"),
    (("50", "Title", "{body}", "--blocked-by", "100", "--blocked-by", ""), PUBLISH_USAGE),
    (("50", "Title", "{body}", "--blocked-by"), PUBLISH_USAGE),
    (("50", "Title", "{body}", "--bogus"), PUBLISH_USAGE),
])
def test_publish_refuses_bad_arguments_before_any_write(root, seed, store, capsys, body, parent,
                                                        argv, message):
    before = snapshot(store)

    assert died_of(capsys, lambda: orch_ticket(
        root, seed, "publish", *(arg.format(body=body) for arg in argv))) == (
        1, "", "orch: %s\n" % message)
    assert snapshot(store) == before


def test_publish_of_a_body_file_that_cannot_be_read_dies_naming_it_before_any_github_call(
        root, seed, store, capsys, body, parent, monkeypatch):
    seed.offline()
    before = snapshot(store)
    unreadable(monkeypatch, body)

    assert died_of(capsys, lambda: orch_ticket(root, seed, "publish", "50", "T", body)) == (
        1, "", "orch: could not read %s\n" % body)
    assert snapshot(store) == before


@pytest.mark.parametrize("blocked", [(), ("--blocked-by", "99")], ids=["unblocked", "blocked"])
def test_publish_reads_no_listing_or_blockers_before_the_link(root, seed, capsys, body, parent,
                                                              blocked):
    blocker(seed)
    # The read-back reads each once: a second read of either would fail.
    seed.fail_after("adapter_sub_issues", 1, GH_502)
    seed.fail_after("adapter_blockers", 1, GH_502)

    assert orch_ticket(root, seed, "publish", "50", "T", body, *blocked) == 0

    assert capsys.readouterr() == ("100\n", "")


@pytest.mark.parametrize("blocked, final_body", [
    ((), UNBLOCKED), (("--blocked-by", "99"), BLOCKED_BY_99)], ids=["unblocked", "blocked"])
def test_publish_reads_and_edits_no_body(root, seed, capsys, body, parent, blocked, final_body):
    blocker(seed)
    seed.fail("adapter_issue_body", GH_502)
    seed.fail("adapter_issue_body_edit", GH_502)

    assert orch_ticket(root, seed, "publish", "50", "T", body, *blocked) == 0

    assert capsys.readouterr() == ("100\n", "")
    seed.unfail()
    assert seed.body_of(100) == final_body


@pytest.mark.parametrize("operation, message", [
    ("adapter_issue_create", "gh could not create the ticket: HTTP 502: Bad Gateway"),
])
def test_a_publish_github_fails_dies_naming_the_step(root, seed, capsys, body, parent, operation,
                                                     message):
    seed.fail(operation, GH_502)

    assert died_of(capsys, lambda: orch_ticket(root, seed, "publish", "50", "T", body)) == (
        1, "", "orch: %s\n" % message)


@pytest.mark.parametrize("operation, message, linked", [
    ("adapter_sub_issue_link", "link ticket #100 as a sub-issue of #50", [99]),
    ("adapter_blocker_add", "add a blocking edge from ticket #100 on #99", [99, 100]),
])
def test_a_failed_link_or_edge_write_dies_leaving_the_final_body_and_no_edge(
        root, seed, capsys, body, parent, operation, message, linked):
    blocker(seed)
    seed.fail(operation, GH_502)

    assert died_of(capsys, lambda: orch_ticket(root, seed, "publish", "50", "T", body,
                                               "--blocked-by", "99")) == (
        1, "", "orch: gh could not %s: HTTP 502: Bad Gateway\n" % message)
    seed.unfail()
    assert seed.body_of(100) == BLOCKED_BY_99
    assert (seed.sub_issues_of(50), seed.blockers_of(100)) == (linked, [])


def test_a_failed_listing_dies_at_the_read_back_leaving_the_ticket_linked_with_its_edge(
        root, seed, capsys, body, parent):
    blocker(seed)
    seed.fail("adapter_sub_issues", GH_502)

    assert died_of(capsys, lambda: orch_ticket(root, seed, "publish", "50", "Third", body,
                                               "--blocked-by", "99")) == (
        1, "", "orch: gh could not read ticket #100's links: HTTP 502: Bad Gateway\n")
    seed.unfail()
    assert seed.title_of(100) == "Third"
    assert (seed.sub_issues_of(50), seed.blockers_of(100)) == ([99, 100], [99])


# --- ticket publish verify-then-die -----------------------------------------------------
# ticket_link reads the links back (ADR-0011): one retry on a mismatch or a
# failed read, the second attempt deciding the death. A lag makes a read-back
# answer stale (empty) for its count.


def blocker(seed):
    """Open #99, a sibling under #50 the tickets publish blocked by."""
    seed.issue(99, "open")
    seed.sub_issue(50, 99)


@pytest.mark.parametrize("arm", [
    lambda seed: seed.lag("adapter_sub_issues", 1),
    lambda seed: seed.fail_times("adapter_sub_issues", 1, GH_502),
    lambda seed: (blocker(seed), seed.fail_times("adapter_blockers", 1, GH_502)),
], ids=["stale-once", "sub-issues-failed-once", "blockers-failed-once"])
def test_a_link_read_back_wrong_once_is_retried_and_publishes(root, seed, capsys, body,
                                                              parent, arm):
    blocked = ("--blocked-by", "99") if arm(seed) else ()

    assert orch_ticket(root, seed, "publish", "50", "T", body, *blocked) == 0

    assert capsys.readouterr() == ("100\n", "")
    assert 100 in seed.sub_issues_of(50)


NOT_VERIFIED = ("ticket #100's sub-issue/blocked-by links did not verify - checked twice, both"
                " failed")


@pytest.mark.parametrize("arm, blocked, final_body, message", [
    (lambda seed: seed.lag("adapter_sub_issues", 2), (), UNBLOCKED, NOT_VERIFIED),
    (lambda seed: seed.lag("adapter_blockers", 2), ("--blocked-by", "99"), BLOCKED_BY_99,
     NOT_VERIFIED),
    (lambda seed: seed.fail("adapter_sub_issues", GH_502), (), UNBLOCKED,
     "gh could not read ticket #100's links: HTTP 502: Bad Gateway"),
    (lambda seed: (seed.lag("adapter_sub_issues", 1),
                   seed.fail_after("adapter_sub_issues", 1, GH_502)), (), UNBLOCKED,
     "gh could not read ticket #100's links: HTTP 502: Bad Gateway"),
], ids=["links-stale", "blockers-stale", "links-failed-502", "stale-then-failed"])
def test_links_that_do_not_read_back_twice_die_leaving_the_final_body(
        root, seed, capsys, body, parent, arm, blocked, final_body, message):
    blocker(seed)
    arm(seed)

    assert died_of(capsys, lambda: orch_ticket(root, seed, "publish", "50", "T", body,
                                               *blocked)) == (1, "", "orch: %s\n" % message)
    seed.unfail()
    assert seed.body_of(100) == final_body
    assert seed.sub_issues_of(50) == [99, 100]


def test_a_read_back_that_meets_a_blocker_of_another_repository_dies_naming_it(
        root, seed, capsys, body, parent):
    blocker(seed)
    seed.issue(12, "open")
    seed.foreign_blocker(100, "other-owner/other-repo", 12)

    assert died_of(capsys, lambda: orch_ticket(root, seed, "publish", "50", "T", body,
                                               "--blocked-by", "99")) == (
        1, "", "orch: gh could not read ticket #100's links: %s\n" % (FOREIGN_BLOCKER % 100))
    assert seed.body_of(100) == BLOCKED_BY_99


# --- ticket publish writes ## Blocked by (#3115) --------------------------------------


def test_publish_writes_the_draft_s_blocked_by_section_from_its_blockers(
        root, seed, capsys, tmp_path, parent):
    draft = tmp_path / "draft.md"
    draft.write_text("Intro.\n\n## Blocked by\n\nNone (can start immediately)")
    for title in ("A", "B"):
        orch_ticket(root, seed, "publish", "50", title, str(draft))

    orch_ticket(root, seed, "publish", "50", "C", str(draft), "--blocked-by", "101,100")

    assert capsys.readouterr() == ("100\n101\n102\n", "")
    # The rewrite ends every line in a newline, so the draft's last line gains one.
    assert seed.body_of(100) == (
        "Intro.\n\n## Blocked by\n\nNone (can start immediately)\n")
    assert seed.body_of(102) == "Intro.\n\n## Blocked by\n\n- #100\n- #101\n"


# --- ticket exists ----------------------------------------------------------------------


@pytest.mark.parametrize("number, code, printed", [
    ("96", 0, "sub-issues\n"), ("98", 0, "collapsed\n"), ("99", 1, "")])
def test_exists_prints_the_breakdown_s_kind_or_exits_1_for_none(root, seed, capsys, number, code,
                                                                printed):
    for n in (96, 98, 99, 800):
        seed.issue(n, "open")
    seed.sub_issue(96, 800)
    seed.body(98, "The spec.\n\n## Ticket\n\nBuild it.\n")
    seed.body(99, "The spec, no breakdown yet.")

    assert orch_ticket(root, seed, "exists", number) == code

    assert capsys.readouterr() == (printed, "")


def test_exists_finds_no_breakdown_in_sub_issues_of_another_repository_alone(root, seed, capsys):
    seed.issue(96, "open")
    seed.issue(12, "open")
    seed.foreign_sub_issue(96, "other-owner/other-repo", 12)

    assert orch_ticket(root, seed, "exists", "96") == 1

    assert capsys.readouterr() == ("", FOREIGN_LEFT_OUT % 96)


@pytest.mark.parametrize("argv", [(), ("1", "2")])
def test_exists_refuses_a_parent_count_but_one_with_2(root, seed, capsys, argv):
    seed.offline()

    assert died_of(capsys, lambda: orch_ticket(root, seed, "exists", *argv)) == (
        2, "", "orch: usage: orch.sh ticket exists <parent>\n")


def no_repo(root, seed, *argv):
    """`orch.sh ticket <argv>` in a checkout with no origin and no GH_REPO,
    the gh fake on <seed>'s store made by the noun itself, which pins it to
    no repo: its exit code."""
    context = run_context(FakeGit(toplevel=str(root)),
                          dict(CLAUDE, ORCH_GH_FAKE_STORE=seed.store), str(root))
    return ticket.run(list(argv), context)


@pytest.mark.parametrize("argv, message", [
    (("50",), REPO_REMEDY),
    ((), "usage: orch.sh ticket exists <parent>"),
    (("abc",), "parent must be a plain issue number, got: abc"),
])
def test_exists_with_no_repo_exits_2_and_a_refusal_wins_over_the_remedy(root, seed, capsys, argv,
                                                                        message):
    # Offline: a gh call would die with another message.
    seed.offline()

    assert died_of(capsys, lambda: no_repo(root, seed, "exists", *argv)) == (
        2, "", "orch: %s\n" % message)


# --- ticket block and ticket unblock ----------------------------------------------------


@pytest.fixture
def siblings(seed):
    """#96's open tickets #801, #802 and #803, #802 blocked by #801, each
    body reading UNBLOCKED's text."""
    seed.issue(96, "open")
    for n in (801, 802, 803):
        seed.issue(n, "open")
        seed.body(n, UNBLOCKED)
        seed.sub_issue(96, n)
    seed.blocked_by(802, 801)


def test_block_and_unblock_change_the_edges_printing_nothing(root, seed, capsys, siblings):
    assert orch_ticket(root, seed, "block", "803", "--by", "802,801") == 0
    assert orch_ticket(root, seed, "unblock", "--by", "801", "803") == 0

    assert capsys.readouterr() == ("", "")
    assert seed.blockers_of(803) == [802]
    assert seed.body_of(803) == "Build the thing.\n\n## Blocked by\n\n- #802\n"


@pytest.mark.parametrize("verb, argv", [
    ("block", ("803",)),
    ("unblock", ("803", "--by", "801", "--by", "802")),
    ("block", ("803", "--by", "801", "-x")),
])
def test_an_edge_change_s_bad_arguments_are_refused_with_its_usage_before_any_write(
        root, seed, store, capsys, siblings, verb, argv):
    before = snapshot(store)

    assert died_of(capsys, lambda: orch_ticket(root, seed, verb, *argv)) == (
        1, "", "orch: usage: orch.sh ticket %s <n> --by N,N,...\n" % verb)
    assert snapshot(store) == before


@pytest.mark.parametrize("verb, n, by", [("block", "803", "801"), ("unblock", "802", "801")])
def test_an_edge_change_on_a_ticket_with_a_blocker_of_another_repository_dies_before_any_write(
        root, seed, store, capsys, siblings, verb, n, by):
    seed.issue(12, "open")
    seed.foreign_blocker(int(n), "other-owner/other-repo", 12)
    before = snapshot(store)

    assert died_of(capsys, lambda: orch_ticket(root, seed, verb, n, "--by", by)) == (
        1, "", "orch: gh could not read ticket #%s's blockers: %s\n"
               % (n, FOREIGN_BLOCKER % int(n)))
    assert snapshot(store) == before


# --- ticket retire ----------------------------------------------------------------------


def test_retire_removes_the_parent_s_save_point_and_report_keeping_another_s(root, seed, capsys):
    seed.issue(50, "open")
    for folder in ("breakdown/50", "breakdown/51"):
        (root / ".orchestrator" / folder).mkdir(parents=True)
    for name in ("breakdown/50/draft.md", "breakdown/51/draft.md"):
        (root / ".orchestrator" / name).write_text("x\n")
    save_report(root, 50)

    assert orch_ticket(root, seed, "retire", "50") == 0

    assert capsys.readouterr() == ("", "")
    assert sorted(p.relative_to(root / ".orchestrator").as_posix()
                  for p in (root / ".orchestrator").rglob("*")) == [
        "breakdown", "breakdown/51", "breakdown/51/draft.md", "reports"]


def test_retire_ignores_a_stranger_s_copy_of_the_retire_comment(root, seed, capsys):
    message = ("This ticket was retired: its spec, #70, changed and will be broken down into"
               " tickets again.")
    seed.issue(70, "open")
    seed.issue(700, "closed")
    seed.sub_issue(70, 700)
    seed.comment(700, "rando", "2026-09-05T09:00:00Z", message, "NONE")

    assert orch_ticket(root, seed, "retire", "70") == 0

    assert capsys.readouterr() == (
        "", "orch: ignored 1 comment(s) from untrusted authors on #700\n")
    assert seed.comments_of(700) == [message, message + "\n"]


# --- ticket reset -----------------------------------------------------------------------


def test_reset_through_the_noun_reopens_the_completed_and_drops_their_reports(root, seed,
                                                                              capsys):
    seed.issue(90, "open")
    for n, state, reason in ((600, "closed", "completed"), (601, "closed", "completed"),
                             (602, "open", ""), (603, "closed", "not planned")):
        seed.issue(n, state, reason=reason)
        seed.sub_issue(90, n)
    for n in (90, 600, 602, 603):
        save_report(root, n)

    assert orch_ticket(root, seed, "reset", "90") == 0

    assert capsys.readouterr() == ("", "")
    assert [seed.state_of(n) for n in (600, 601, 602, 603)] == ["OPEN"] * 3 + ["CLOSED"]
    assert sorted(p.name for p in report_path(root, 90).parent.iterdir()) == [
        "602.md", "603.md"]


@pytest.fixture
def local_12(root, seed):
    """seed_foreign_12's scenario, the local #12 closed as completed. #12 and
    #41 each have a saved report. Answers a call reading all of the local
    #12: its state and close reason, comments, parent's sub-issues, blockers
    and report."""
    seed.issue(12, "closed", reason="completed")
    seed_foreign_12(seed)
    for n in (12, 41):
        save_report(root, n)
    return lambda: (seed.state_of(12), seed.reason_of(12), seed.comments_of(12),
                    seed.sub_issues_of(30), seed.blockers_of(12),
                    report_path(root, 12).read_text())


def test_retire_leaves_the_local_issue_a_foreign_sub_issue_shares_its_number_with(
        root, seed, capsys, local_12):
    before = local_12()

    assert orch_ticket(root, seed, "retire", "40") == 0

    assert capsys.readouterr() == ("", FOREIGN_LEFT_OUT % 40)
    assert local_12() == before
    assert (seed.state_of(41), seed.sub_issues_of(40)) == ("CLOSED", [])


def test_reset_leaves_the_local_issue_a_foreign_sub_issue_shares_its_number_with(
        root, seed, capsys, local_12):
    seed.issue(41, "closed", reason="completed")
    before = local_12()

    assert orch_ticket(root, seed, "reset", "40") == 0

    assert capsys.readouterr() == ("", FOREIGN_LEFT_OUT % 40)
    assert local_12() == before
    assert seed.state_of(41) == "OPEN"


def completed_breakdown(seed):
    """#90's breakdown of #600, closed as completed."""
    seed.issue(90, "open")
    seed.issue(600, "closed", reason="completed")
    seed.sub_issue(90, 600)


def saved_relative(root, seed, tmp_path, n):
    """Ticket <n>'s report saved through `ticket report save` under a
    relative root, its output left unread."""
    report = tmp_path / "report.md"
    report.write_text("Ticket: #%s\n" % n)
    assert orch_ticket(root, seed, "report", "save", str(n), str(report), relative=True) == 0


@pytest.mark.parametrize("verb", ["reset", "retire"])
def test_under_a_relative_root_reset_and_retire_drop_the_report_the_report_verb_saved(
        root, seed, capsys, tmp_path, elsewhere, verb):
    completed_breakdown(seed)
    for n in (90, 600):
        saved_relative(root, seed, tmp_path, n)

    assert orch_ticket(root, seed, verb, "90", relative=True) == 0

    assert list(report_path(root, 90).parent.iterdir()) == []


# --- usage lines ------------------------------------------------------------------------


@pytest.mark.parametrize("argv, usage", [
    (("next",), "usage: orch.sh ticket next <parent>"),
    (("parent", "1", "2"), "usage: orch.sh ticket parent <n>"),
    (("retire",), "usage: orch.sh ticket retire <parent>"),
    (("report", "bogus", "1"), "usage: orch.sh ticket report save <n> <file> | show <n>"),
])
def test_each_verb_refuses_a_wrong_argument_count_with_its_usage_line(root, seed, capsys, argv,
                                                                      usage):
    seed.offline()

    assert died_of(capsys, lambda: orch_ticket(root, seed, *argv)) == (
        1, "", "orch: %s\n" % usage)


@pytest.mark.parametrize("argv, err", [
    (("close", "7", "--bogus"),
     "orch: unknown flag: --bogus (usage: orch.sh ticket close <n> [--unmerged])\n"),
    (("close", "abc"), "orch: not a plain issue number: abc\n"),
    (("merge", "9"), "orch: no ticket worktree for ticket 9 at %s\n"),
    (("reclaim", "abc"), "orch: parent must be a plain issue number, got: abc\n"),
])
def test_landing_verbs_refuse_bad_arguments_or_missing_worktree(root, seed, capsys, argv, err):
    seed.issue(7, "open")
    if "%s" in err:
        err %= wt_path(root, 9)

    assert died_of(capsys, lambda: orch_ticket(root, seed, *argv,
                                               git=no_worktrees(root))) == (1, "", err)
    assert seed.state_of(7) == "OPEN"


def test_close_of_a_ticket_with_no_worktree_closes_it(root, seed, capsys):
    seed.issue(7, "open")
    gh = CloseReasonsRecorded(seed)

    assert orch_ticket(root, seed, "close", "7", gh=gh, git=no_worktrees(root)) == 0

    assert capsys.readouterr() == ("", "")
    assert seed.state_of(7) == "CLOSED"
    assert gh.closes == [(7, "completed")]


def test_a_close_github_refuses_dies_with_gh_s_first_line(root, seed, capsys):
    seed.issue(7, "open")
    seed.fail("adapter_issue_close", GH_502)

    assert died_of(capsys, lambda: orch_ticket(root, seed, "close", "7",
                                               git=no_worktrees(root))) == (
        1, "", "orch: gh could not close ticket #7: HTTP 502: Bad Gateway\n")


def fake_on_branch(root, branch, base=False):
    """A FakeGit checkout at <root> on <branch>, recording a base for it when
    <base>."""
    based = [("branch.%s.orchestrator-base" % branch, "main")] if base else None
    git = FakeGit(toplevel=str(root), local_config=based)
    git.at(str(root)).seed("current_branch", answer=branch)
    return git


NOT_QUICK = ("no active flow, and %s is not a quick implementation's branch for #90"
             " (quick/90-<slug>, made by branch off)")


@pytest.mark.parametrize("state, branch, base, message", [
    (dict(RECLAIM_ACTIVE, issue=91), TICKET_PARENT, False,
     "on %s, #90 is not the flow's issue #91" % TICKET_PARENT),
    ({"phase": "implement", "branch": TICKET_PARENT}, TICKET_PARENT, False,
     "on %s, the active flow records no issue yet" % TICKET_PARENT),
    ({"phase": "implement", "issue": 90}, TICKET_PARENT, False,
     "on %s, the active flow records no branch yet" % TICKET_PARENT),
    (RECLAIM_DONE, "quick/91-other", True, NOT_QUICK % "quick/91-other"),
    (RECLAIM_DONE, "quick/90-thing", False, NOT_QUICK % "quick/90-thing"),
], ids=["another-issue", "no-issue", "no-branch", "quick-for-another", "quick-no-base"])
def test_reclaim_s_guard_refuses_any_branch_but_the_run_s_own(root, seed, capsys, state, branch,
                                                              base, message):
    hold_flow(root, **state)

    assert died_of(capsys, lambda: orch_ticket(root, seed, "reclaim", "90", env=AUTOPILOT,
                                               git=fake_on_branch(root, branch, base))) == (
        1, "", "orch: ticket reclaim: %s - nothing was discarded\n" % message)


def test_reclaim_refuses_a_detached_checkout(root, seed, capsys):
    # An unseeded current_branch answers None, which is a detached checkout.
    assert died_of(capsys, lambda: orch_ticket(root, seed, "reclaim", "90",
                                               git=FakeGit(toplevel=str(root)))) == (
        1, "", "orch: the current checkout is on no branch - nothing to reclaim onto\n")


def test_next_never_reads_a_ticket_with_no_dependency_summary_as_unblocked(root, seed, capsys,
                                                                           published):
    # GitHub's answer for #90, #454 with its open-blocker count left empty.
    seed.lag("adapter_sub_issues", 1, "\n".join((
        sub_issue_line(90, 452, "OPEN", "0"), sub_issue_line(90, 454, "OPEN"))))

    assert orch_ticket(root, seed, "next", "90") == 0

    assert capsys.readouterr() == ("452\n", "")
