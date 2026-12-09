"""The breakdown noun run in-process against the gh adapter's fake on a
tmp_path store and a FakeGit checkout under tmp_path: breakdown publish - the
draft's parse and publishing order with bash's messages, the tickets created,
linked, blocked and verified, the save point a resume reads, bash's layout
included, and every death on and off GitHub - and breakdown state, read from
the save point and GitHub, with both verbs' argument refusals and the unknown
op's - each checked by its stdout, its exit code and its `orch:` message, as
the bash breakdown noun answered, and by the store and save point it left."""
from __future__ import annotations

import os

import pytest

from conftest import GH_502, died_of, labels_doc, snapshot, write_labels_doc
from orch import breakdown, cli
from orch.gh_fake import FakeGh
from orch.git import FakeGit
from orch.repo import REPO_REMEDY, RepoPin

# The checkout's origin: a GitHub repo, so the Repo resolves.
ORIGIN = {"origin": "https://github.com/o/r.git"}


def orch_breakdown(root, seed, *argv, remotes=ORIGIN, fake_gh=FakeGh):
    """`orch.sh breakdown <argv>` in-process, in the checkout at <root> with
    <remotes> as its remotes, with the gh fake - a <fake_gh> - on <seed>'s
    store pinned to that checkout's origin: its exit code, a SystemExit's
    included."""
    git = FakeGit(remotes, toplevel=str(root))
    pin = RepoPin({}, git)
    gh = fake_gh(seed.store, {}, pin=pin, sleep=lambda _: None)
    try:
        return breakdown.run(list(argv), str(root), gh=gh, git=git, env={}, pin=pin)
    except SystemExit as died:
        return died.code


def save_point(root, parent, *names):
    """Spec issue <parent>'s save point under <root>, holding an empty file
    for each of <names>."""
    directory = root / ".orchestrator" / "breakdown" / str(parent)
    directory.mkdir(parents=True)
    for name in names:
        (directory / name).write_text("")
    return directory


def unreadable(monkeypatch, *paths):
    """The breakdown module's raw read made to answer no text for each of
    <paths>, as for a file that exists but cannot be read - a mode change
    would not do, as root reads any file: the set of those paths, which a
    test may add to mid-run."""
    blocked = set(paths)
    read = breakdown.read_raw
    monkeypatch.setattr(breakdown, "read_raw",
                        lambda path: None if path in blocked else read(path))
    return blocked


# --- the save point's read ----------------------------------------------------


def test_a_missing_file_reads_as_empty_text(tmp_path):
    assert breakdown._read_or_die(str(tmp_path / "numbers")) == ""


def test_a_readable_file_reads_as_its_text(tmp_path):
    (tmp_path / "numbers").write_text("1 100 created\n")

    assert breakdown._read_or_die(str(tmp_path / "numbers")) == "1 100 created\n"


def test_a_file_that_exists_but_cannot_be_read_dies_naming_it(tmp_path, monkeypatch, capsys):
    numbers = str(tmp_path / "numbers")
    (tmp_path / "numbers").write_text("1 100 created\n")
    unreadable(monkeypatch, numbers)

    assert died_of(capsys, lambda: breakdown._read_or_die(numbers)) == (
        1, "", "orch: could not read %s\n" % numbers)


def test_a_directory_in_place_of_a_file_dies_naming_it(tmp_path, capsys):
    (tmp_path / "numbers").mkdir()
    numbers = str(tmp_path / "numbers")

    assert died_of(capsys, lambda: breakdown._read_or_die(numbers)) == (
        1, "", "orch: could not read %s\n" % numbers)


# --- breakdown state ----------------------------------------------------------


def test_a_spec_with_no_saved_draft_and_no_tickets_has_no_breakdown(root, seed, capsys):
    seed.issue(50, "open")

    assert orch_breakdown(root, seed, "state", "50") == 0
    assert capsys.readouterr() == ("none\n", "")


def test_a_spec_with_no_saved_draft_whose_tickets_exist_is_complete(root, seed, capsys):
    seed.issue(50, "open")
    seed.issue(60, "open")
    seed.sub_issue(50, 60)

    assert orch_breakdown(root, seed, "state", "50") == 0
    assert capsys.readouterr() == ("complete\n", "")


def test_a_collapsed_breakdown_with_no_saved_draft_is_complete(root, seed, capsys):
    seed.issue(50, "open")
    seed.body(50, "The spec.\n\n## Ticket\n\nBuild it.\n")

    assert orch_breakdown(root, seed, "state", "50") == 0
    assert capsys.readouterr() == ("complete\n", "")


@pytest.mark.parametrize("names, answer", [
    (("draft.md",), "partial\n"),
    (("draft.md", "published"), "complete\n"),
])
def test_state_answers_from_the_save_point_before_any_github_read_or_repo(
        root, seed, capsys, names, answer):
    # An offline store and no remotes: a GitHub read or a Repo resolution
    # before the save point is consulted would fail the run.
    save_point(root, 50, *names)
    seed.offline()

    assert orch_breakdown(root, seed, "state", "50", remotes={}) == 0
    assert capsys.readouterr() == (answer, "")


@pytest.mark.parametrize("operation, message", [
    ("adapter_sub_issues", "orch: gh could not list sub-issues of #50: HTTP 502: Bad Gateway\n"),
    ("adapter_issue_body", "orch: gh could not read issue #50's body: HTTP 502: Bad Gateway\n"),
])
def test_a_github_state_cannot_read_exits_2_never_none(root, seed, capsys, operation, message):
    seed.issue(50, "open")
    seed.fail(operation, GH_502)

    assert orch_breakdown(root, seed, "state", "50") == 2
    assert capsys.readouterr() == ("", message)


def test_a_zero_padded_spec_number_reads_the_spec_s_own_save_point(root, seed, capsys):
    # Offline, with no remotes: only spec #50's save point can answer.
    save_point(root, 50, "draft.md")
    seed.offline()

    assert orch_breakdown(root, seed, "state", "050", remotes={}) == 0
    assert capsys.readouterr() == ("partial\n", "")


def test_state_with_no_repo_and_an_empty_save_point_exits_2_naming_the_remedy(
        root, seed, capsys):
    seed.issue(50, "open")

    assert orch_breakdown(root, seed, "state", "50", remotes={}) == 2
    assert capsys.readouterr() == ("", "orch: %s\n" % REPO_REMEDY)


# --- breakdown publish --------------------------------------------------------

# A three-ticket draft: 2 is blocked by 1, 3 by 2 and 1.
DRAFT = """\
@@ ticket 1 First
Body one.
@@ end
@@ ticket 2 Second
@@ blocked-by 1
Body two.
@@ end
@@ ticket 3 Third
@@ blocked-by 2,1
Body three.
@@ end
"""


@pytest.fixture
def spec(seed):
    """Spec issue #50, open, and the store's next issue #100."""
    seed.issue(50, "open")
    seed.next_issue(100)
    return seed


def draft_file(tmp_path, text, name="draft.md"):
    """<text> written as a draft file under tmp_path, byte for byte: its path."""
    path = tmp_path / name
    path.write_bytes(text.encode())
    return str(path)


def test_a_clean_publish_creates_links_and_blocks_every_ticket_in_publishing_order(
        root, spec, tmp_path, capsys):
    assert orch_breakdown(root, spec, "publish", "50", draft_file(tmp_path, DRAFT)) == 0

    assert capsys.readouterr() == ("100\n101\n102\n", "")
    directory = root / ".orchestrator" / "breakdown" / "50"
    assert (directory / "draft.md").read_text() == DRAFT
    assert (directory / "published").read_text() == ""
    assert (directory / "numbers").read_text() == (
        "1 100 created\n1 100 linked\n2 101 created\n2 101 linked\n"
        "3 102 created\n3 102 linked\n")
    assert [spec.title_of(n) for n in (100, 101, 102)] == ["First", "Second", "Third"]
    assert [spec.labels_of(n) for n in (100, 101, 102)] == [["ready-for-agent"]] * 3
    assert spec.sub_issues_of(50) == [100, 101, 102]
    assert [spec.blockers_of(n) for n in (100, 101, 102)] == [[], [100], [100, 101]]
    assert [spec.body_of(n) for n in (100, 101, 102)] == [
        "Body one.\n\n## Blocked by\n\nNone (can start immediately)\n",
        "Body two.\n\n## Blocked by\n\n- #100\n",
        "Body three.\n\n## Blocked by\n\n- #100\n- #101\n",
    ]


def test_a_repo_that_renames_ready_for_agent_creates_every_ticket_under_its_label(
        root, spec, tmp_path, capsys):
    write_labels_doc(root, labels_doc(("ready-for-agent", "agent: go")))

    assert orch_breakdown(root, spec, "publish", "50", draft_file(tmp_path, DRAFT)) == 0

    assert [spec.labels_of(n) for n in (100, 101, 102)] == [["agent: go"]] * 3


def test_a_ticket_s_blocked_by_prose_is_rewritten_from_its_blocking_edges(
        root, spec, tmp_path, capsys):
    text = ("@@ ticket 1 First\nBody one.\n\n## Blocked by\n\nNothing, it is the root.\n@@ end\n"
            "@@ ticket 2 Second\n@@ blocked-by 1\nBody two.\n\n## Blocked by\n\n"
            "- The ticket \"First\" of this breakdown.\n@@ end\n")

    assert orch_breakdown(root, spec, "publish", "50", draft_file(tmp_path, text)) == 0

    assert [spec.body_of(n) for n in (100, 101)] == [
        "Body one.\n\n## Blocked by\n\nNone (can start immediately)\n",
        "Body two.\n\n## Blocked by\n\n- #100\n",
    ]


def test_escaped_grammar_lines_publish_as_body_lines_losing_one_backslash(
        root, spec, tmp_path, capsys):
    text = ("@@ ticket 1 First\n\\@@ blocked-by 1\n\\@@ end\n\\@@ ticket 9 x\n\\\\@@ x\n"
            "\\a @@ y\n@@x\n@@-1\n@@ end\n@@ ticket 2 Second\nTwo.\n@@ end\n")

    assert orch_breakdown(root, spec, "publish", "50", draft_file(tmp_path, text)) == 0

    assert capsys.readouterr().out == "100\n101\n"
    assert spec.sub_issues_of(50) == [100, 101]
    assert spec.blockers_of(100) == []
    assert spec.body_of(100) == (
        "@@ blocked-by 1\n@@ end\n@@ ticket 9 x\n\\@@ x\n\\a @@ y\n@@x\n@@-1\n"
        "\n## Blocked by\n\nNone (can start immediately)\n")


def test_a_crlf_draft_publishes_as_its_lf_form_and_is_saved_byte_for_byte(
        root, spec, tmp_path, capsys):
    text = ("@@ ticket 1 Alpha\r\nBody line.\r\n\\@@ end\r\n@@ end \t\r\n\r\n"
            "@@ ticket 2 Beta\r\n@@ blocked-by 1\r\nBeta body.\r\n@@ end\r\n")
    draft = draft_file(tmp_path, text)

    assert orch_breakdown(root, spec, "publish", "50", draft) == 0

    assert capsys.readouterr().out == "100\n101\n"
    assert [spec.title_of(n) for n in (100, 101)] == ["Alpha", "Beta"]
    assert spec.body_of(100).startswith("Body line.\n@@ end\n\n## Blocked by")
    assert spec.blockers_of(101) == [100]
    assert (root / ".orchestrator/breakdown/50/draft.md").read_bytes() == text.encode()


def test_an_empty_blocked_by_list_means_no_blockers(root, spec, tmp_path, capsys):
    text = "@@ ticket 1 A\n@@ blocked-by \nx\n@@ end\n"

    assert orch_breakdown(root, spec, "publish", "50", draft_file(tmp_path, text)) == 0

    assert spec.blockers_of(100) == []


def test_blockers_naming_one_position_twice_are_one_blocker(root, spec, tmp_path, capsys):
    # 01 and 1 are one position, however the draft writes it.
    text = "@@ ticket 01 A\nx\n@@ end\n@@ ticket 2 B\n@@ blocked-by 01,1\ny\n@@ end\n"

    assert orch_breakdown(root, spec, "publish", "50", draft_file(tmp_path, text)) == 0

    assert spec.blockers_of(101) == [100]


def test_a_zero_padded_blocker_names_the_ticket_at_its_position(root, spec, tmp_path, capsys):
    text = "@@ ticket 1 A\nx\n@@ end\n@@ ticket 2 B\n@@ blocked-by 01\ny\n@@ end\n"

    assert orch_breakdown(root, spec, "publish", "50", draft_file(tmp_path, text)) == 0

    assert capsys.readouterr() == ("100\n101\n", "")
    assert spec.blockers_of(101) == [100]


def test_tickets_publish_blockers_first_and_otherwise_in_draft_order(
        root, spec, tmp_path, capsys):
    # Each pass runs in draft order and emits a ticket whose blockers were
    # emitted earlier, in that pass too: 2, 3 and 4, then 1.
    text = ("@@ ticket 1 One\n@@ blocked-by 3\nx\n@@ end\n@@ ticket 2 Two\nx\n@@ end\n"
            "@@ ticket 3 Three\n@@ blocked-by 2\nx\n@@ end\n@@ ticket 4 Four\nx\n@@ end\n")

    assert orch_breakdown(root, spec, "publish", "50", draft_file(tmp_path, text)) == 0

    assert capsys.readouterr().out == "100\n101\n102\n103\n"
    assert [spec.title_of(n) for n in (100, 101, 102, 103)] == ["Two", "Three", "Four", "One"]
    assert spec.blockers_of(103) == [101]


# Repeats test_spec_review_check_tickets.py's HINT on purpose: the spec keeps
# the spec review tests unchanged.
HINT = " - a body line starting with @@ is written \\@@"


@pytest.mark.parametrize("text, message", [
    ("@@ ticket x A\nb\n@@ end\n", "line 1: ticket position is not a plain number: x"),
    ("@@ ticket  5 A\nb\n@@ end\n", "line 1: ticket position is not a plain number: "),
    ("@@ ticket 1\tA\n@@ end\n", "line 1: ticket position is not a plain number: 1\tA"),
    ("@@ ticket 1\nb\n@@ end\n", "line 1: ticket 1 has no title"),
    ("@@ ticket 1   \nb\n@@ end\n", "line 1: ticket 1 has no title"),
    ("@@ ticket 1 A\n@@ end\n\n@@ ticket 1 B\n@@ end\n", "line 4: ticket 1 appears twice"),
    ("@@ ticket 1 A\n@@ end\n@@ ticket 01 B\n@@ end\n", "line 3: ticket 1 appears twice"),
    ("intro\n@@ ticket 1 A\n@@ end\n", "line 1: text outside a ticket block"),
    ("@@ ticket 1 A\n@@ end\n@@ end\n", "line 3: text outside a ticket block"),
    ("@@ ticket 1 A\nok\n@@ end\n@@ ticket 2 B\n@@ note hi\n@@ end\n",
     "line 5: stray grammar line inside ticket 2: @@ note hi" + HINT),
    ("@@ ticket 1 A\n@@\n@@ end\n", "line 2: stray grammar line inside ticket 1: @@" + HINT),
    ("@@ ticket 1 A\n@@ ticket\n@@ end\n",
     "line 2: stray grammar line inside ticket 1: @@ ticket" + HINT),
    ("@@ ticket 1 A\n@@ blocked-by\n@@ end\n",
     "line 2: stray grammar line inside ticket 1: @@ blocked-by" + HINT),
    ("@@ ticket 1 A\n\n@@ blocked-by 2\n@@ end\n",
     "line 3: stray grammar line inside ticket 1: @@ blocked-by 2" + HINT),
    ("@@ ticket 1 A\n@@ blocked-by 2\n@@ blocked-by 3\n@@ end\n",
     "line 3: stray grammar line inside ticket 1: @@ blocked-by 3" + HINT),
    ("@@ ticket 1 A\nx\n@@ end\r\r\n",
     "line 3: stray grammar line inside ticket 1: @@ end\r" + HINT),
    ("@@ ticket 1 A\r\nok\r\n@@ foo\r\n@@ end\r\n",
     "line 3: stray grammar line inside ticket 1: @@ foo" + HINT),
    ("@@ ticket 1 A\nok\n@@ end\n@@ ticket 2 B\n@@ ticket 3 C\n@@ end\n",
     "line 5: @@ ticket inside an unfinished block" + HINT),
    ("@@ ticket 1 A\n@@ end\n@@ ticket 2 B\nbody\n", "ticket 2 has no @@ end"),
    ("", "no ticket blocks"),
    ("\n \t\n\n", "no ticket blocks"),
])
def test_a_malformed_draft_dies_naming_its_line_and_saves_nothing(
        root, spec, tmp_path, capsys, text, message):
    assert orch_breakdown(root, spec, "publish", "50", draft_file(tmp_path, text)) == 1

    assert capsys.readouterr() == ("", "orch: the breakdown draft is malformed: %s\n" % message)
    assert not (root / ".orchestrator").exists()
    assert spec.title_of(100) is None


@pytest.mark.parametrize("text, message", [
    ("@@ ticket 1 A\n@@ blocked-by 1\nx\n@@ end\n", "ticket 1 is blocked by itself"),
    ("@@ ticket 1 A\n@@ blocked-by 7\nx\n@@ end\n",
     "ticket 1 is blocked by 7, which is no ticket of the draft"),
    # Checked in draft order: ticket 1's unknown blocker before ticket 2's
    # self-block.
    ("@@ ticket 1 A\n@@ blocked-by 9\n@@ end\n@@ ticket 2 B\n@@ blocked-by 2\n@@ end\n",
     "ticket 1 is blocked by 9, which is no ticket of the draft"),
    ("@@ ticket 1 A\n@@ blocked-by 2\nx\n@@ end\n@@ ticket 2 B\n@@ blocked-by 1\ny\n@@ end\n",
     "the breakdown draft's blocked-by edges form a cycle"),
    ("@@ ticket 1 A\nx\n@@ end\n@@ ticket 2 B\n@@ blocked-by 1,,2\n@@ end\n",
     "ticket-2 blocked-by must be plain issue numbers, got: 1,,2"),
    ("@@ ticket 1 A\nx\n@@ end\n@@ ticket 2 B\n@@ blocked-by 1, 2\n@@ end\n",
     "ticket-2 blocked-by must be plain issue numbers, got: 1, 2"),
    ("@@ ticket 1 A\n@@ blocked-by  \n@@ end\n",
     "ticket-1 blocked-by must be plain issue numbers, got:  "),
])
def test_a_draft_whose_blockers_cannot_be_ordered_creates_and_saves_nothing(
        root, spec, tmp_path, capsys, text, message):
    assert orch_breakdown(root, spec, "publish", "50", draft_file(tmp_path, text)) == 1

    assert capsys.readouterr() == ("", "orch: %s\n" % message)
    assert not (root / ".orchestrator").exists()
    assert spec.title_of(100) is None


def save_point_left(root, parent=50):
    """What a run left at spec issue <parent>'s save point under <root>: its
    numbers file's text (None when absent) and whether its published marker
    is there."""
    directory = root / ".orchestrator" / "breakdown" / str(parent)
    numbers = directory / "numbers"
    return (numbers.read_text() if numbers.is_file() else None,
            (directory / "published").is_file())


def seed_save_point(root, seed, text, numbers, *created):
    """Seed a save point as a run of either version left it: <text> saved as
    spec #50's draft.md and <numbers> as its numbers file, and each of
    <created> - (number, title, linked, blockers) - in the store, linked as
    #50's sub-issue when <linked>, blocked by <blockers>."""
    directory = save_point(root, 50)
    (directory / "draft.md").write_bytes(text.encode())
    (directory / "numbers").write_text(numbers)
    for n, title, linked, blockers in created:
        seed.issue(n, "open", "ready-for-agent")
        seed.title(n, title)
        seed.body(n, "Body.\n")
        if linked:
            seed.sub_issue(50, n)
        seed.blocked_by(n, *blockers)
    seed.next_issue(max(n for n, *_ in created) + 1)


def test_a_saved_draft_wins_over_the_draft_given(root, spec, tmp_path, capsys):
    save_point(root, 50)
    (root / ".orchestrator/breakdown/50/draft.md").write_text(DRAFT)
    other = draft_file(tmp_path, "@@ ticket 1 Other\nx\n@@ end\n", "other.md")

    assert orch_breakdown(root, spec, "publish", "50", other) == 0

    assert capsys.readouterr().out == "100\n101\n102\n"
    assert spec.title_of(100) == "First"
    assert (root / ".orchestrator/breakdown/50/draft.md").read_text() == DRAFT


def test_a_resume_links_a_ticket_recorded_created_and_never_creates_it_again(
        root, spec, tmp_path, capsys):
    seed_save_point(root, spec, DRAFT, "1 100 created\n1 100 linked\n2 101 created\n",
                    (100, "First", True, ()), (101, "Second", False, ()))

    assert orch_breakdown(root, spec, "publish", "50", "/nonexistent") == 0

    assert capsys.readouterr() == ("100\n101\n102\n", "")
    assert spec.sub_issues_of(50) == [100, 101, 102]
    assert [spec.title_of(n) for n in (101, 102, 103)] == ["Second", "Third", None]
    assert spec.blockers_of(101) == [100]
    assert spec.blockers_of(102) == [100, 101]
    assert save_point_left(root) == (
        "1 100 created\n1 100 linked\n2 101 created\n2 101 linked\n3 102 created\n"
        "3 102 linked\n", True)


def test_a_zero_padded_spec_number_resumes_from_the_spec_s_own_save_point(
        root, spec, tmp_path, capsys):
    seed_save_point(root, spec, DRAFT, "1 100 created\n1 100 linked\n2 101 created\n",
                    (100, "First", True, ()), (101, "Second", False, ()))

    assert orch_breakdown(root, spec, "publish", "050", "/nonexistent") == 0

    assert capsys.readouterr() == ("100\n101\n102\n", "")
    assert [spec.title_of(n) for n in (102, 103)] == ["Third", None]
    assert save_point_left(root)[1]
    assert not (root / ".orchestrator" / "breakdown" / "050").exists()


# DRAFT as an older version saw it: ticket 1 written `@@ ticket 01`, so its
# save point recorded the position as 01.
PADDED_DRAFT = DRAFT.replace("@@ ticket 1 ", "@@ ticket 01 ")


def test_a_resume_finds_a_zero_padded_record_for_its_position_and_never_creates_it_again(
        root, spec, tmp_path, capsys):
    seed_save_point(root, spec, PADDED_DRAFT, "01 100 created\n", (100, "First", False, ()))

    assert orch_breakdown(root, spec, "publish", "50", "/nonexistent") == 0

    assert capsys.readouterr() == ("100\n101\n102\n", "")
    assert spec.sub_issues_of(50) == [100, 101, 102]
    assert [spec.title_of(n) for n in (101, 102, 103)] == ["Second", "Third", None]
    assert save_point_left(root) == (
        "01 100 created\n1 100 linked\n2 101 created\n2 101 linked\n3 102 created\n"
        "3 102 linked\n", True)


def test_a_numbers_line_whose_position_is_not_a_plain_number_matches_no_draft_ticket(
        root, spec, tmp_path, capsys):
    seed_save_point(root, spec, DRAFT, "1x 100 created\n", (100, "Stray", False, ()))

    assert orch_breakdown(root, spec, "publish", "50", "/nonexistent") == 0

    assert capsys.readouterr() == ("100\n101\n102\n103\n", "")
    assert [spec.title_of(n) for n in (100, 101, 102, 103)] == [
        "Stray", "First", "Second", "Third"]
    assert spec.sub_issues_of(50) == [101, 102, 103]


def test_the_last_numbers_line_for_a_position_wins(root, spec, tmp_path, capsys):
    # Ticket 1's last line says linked, so it is skipped; ticket 2's says
    # created, so it is linked again.
    seed_save_point(root, spec, DRAFT,
                    "1 100 created\n2 101 linked\n1 100 linked\n2 101 created\n",
                    (100, "First", True, ()), (101, "Second", False, ()))
    spec.fail("adapter_issue_body", "body read")

    assert orch_breakdown(root, spec, "publish", "50", "/nonexistent") == 1
    spec.unfail()
    assert capsys.readouterr().err == (
        "orch: gh could not read ticket #101's body: body read\n"
        "orch: ticket 2 of the draft (#101): the link failed\n")
    assert spec.sub_issues_of(50) == [100, 101]


def test_the_numbers_print_in_the_order_their_positions_first_appear_in_the_numbers_file(
        root, spec, tmp_path, capsys):
    # A bash-format save point whose numbers file names ticket 2 before
    # ticket 1: the output follows the file, not the publishing order.
    seed_save_point(root, spec, DRAFT,
                    "2 101 created\n1 100 created\n1 100 linked\n2 101 linked\n",
                    (100, "First", True, ()), (101, "Second", True, (100,)))

    assert orch_breakdown(root, spec, "publish", "50", "/nonexistent") == 0

    assert capsys.readouterr() == ("101\n100\n102\n", "")
    assert save_point_left(root) == (
        "2 101 created\n1 100 created\n1 100 linked\n2 101 linked\n3 102 created\n"
        "3 102 linked\n", True)


def test_a_resume_writes_only_the_links_and_edges_that_never_landed(
        root, spec, tmp_path, capsys):
    seed_save_point(root, spec, DRAFT,
                    "1 100 created\n1 100 linked\n2 101 created\n2 101 linked\n3 102 created\n",
                    (100, "First", True, ()), (101, "Second", True, (100,)),
                    (102, "Third", True, (100,)))
    spec.fail("adapter_sub_issue_link")
    spec.fail_after("adapter_blocker_add", 1)

    assert orch_breakdown(root, spec, "publish", "50", "/nonexistent") == 0

    assert capsys.readouterr() == ("100\n101\n102\n", "")
    assert spec.sub_issues_of(50) == [100, 101, 102]
    assert spec.blockers_of(102) == [100, 101]
    assert save_point_left(root)[1]


def test_a_rerun_of_a_published_breakdown_creates_and_writes_nothing(
        root, spec, tmp_path, capsys):
    draft = draft_file(tmp_path, DRAFT)
    assert orch_breakdown(root, spec, "publish", "50", draft) == 0
    capsys.readouterr()
    before = snapshot(spec.store)

    assert orch_breakdown(root, spec, "publish", "50", draft) == 0

    assert capsys.readouterr() == ("100\n101\n102\n", "")
    assert snapshot(spec.store) == before


def test_a_fresh_publish_reads_no_listing_or_blockers_before_a_link(
        root, spec, tmp_path, capsys):
    # Each of the 3 tickets' read-backs reads the listing and the blockers
    # once: a fourth read of either would fail.
    spec.fail_after("adapter_sub_issues", 3, GH_502)
    spec.fail_after("adapter_blockers", 3, GH_502)

    assert orch_breakdown(root, spec, "publish", "50", draft_file(tmp_path, DRAFT)) == 0

    assert capsys.readouterr() == ("100\n101\n102\n", "")
    spec.unfail()
    assert spec.sub_issues_of(50) == [100, 101, 102]
    assert [spec.blockers_of(n) for n in (100, 101, 102)] == [[], [100], [100, 101]]


def test_a_failed_create_dies_naming_its_position(root, spec, tmp_path, capsys):
    spec.fail("adapter_issue_create", GH_502)

    assert orch_breakdown(root, spec, "publish", "50", draft_file(tmp_path, DRAFT)) == 1

    assert capsys.readouterr() == ("", "orch: gh could not create the ticket: HTTP 502: Bad"
                                       " Gateway\norch: ticket 1 of the draft: the create"
                                       " failed\n")
    assert save_point_left(root) == (None, False)


LINK_FAILED = "orch: ticket %s of the draft (#%s): the link failed\n"


@pytest.mark.parametrize("operation, after, k, n, message, numbers", [
    ("adapter_sub_issue_link", 1, "2", 101,
     "gh could not link ticket #101 as a sub-issue of #50: HTTP 502: Bad Gateway",
     "1 100 created\n1 100 linked\n2 101 created\n"),
    ("adapter_blocker_add", 0, "2", 101,
     "gh could not add a blocking edge from ticket #101 on #100: HTTP 502: Bad Gateway",
     "1 100 created\n1 100 linked\n2 101 created\n"),
    # A fresh ticket reads neither before its link: the read-back's two
    # attempts are the first reads, and both fail.
    ("adapter_sub_issues", 0, "1", 100,
     "gh could not read ticket #100's links: HTTP 502: Bad Gateway", "1 100 created\n"),
    ("adapter_blockers", 0, "1", 100,
     "gh could not read ticket #100's links: HTTP 502: Bad Gateway", "1 100 created\n"),
    ("adapter_issue_body", 0, "1", 100,
     "gh could not read ticket #100's body: HTTP 502: Bad Gateway", "1 100 created\n"),
    ("adapter_issue_body_edit", 0, "1", 100,
     "gh could not rewrite ticket #100's ## Blocked by section: HTTP 502: Bad Gateway",
     "1 100 created\n"),
])
def test_a_failed_link_step_dies_with_its_own_message_then_the_link_failed_line(
        root, spec, tmp_path, capsys, operation, after, k, n, message, numbers):
    spec.fail_after(operation, after, GH_502)

    assert orch_breakdown(root, spec, "publish", "50", draft_file(tmp_path, DRAFT)) == 1

    assert capsys.readouterr() == ("", "orch: %s\n%s" % (message, LINK_FAILED % (k, n)))
    assert save_point_left(root) == (numbers, False)


@pytest.mark.parametrize("operation, message", [
    ("adapter_sub_issues", "gh could not list sub-issues of #50: HTTP 502: Bad Gateway"),
    ("adapter_blockers", "gh could not read ticket #101's blockers: HTTP 502: Bad Gateway"),
])
def test_a_resumed_ticket_s_failed_pre_read_dies_with_its_own_message_then_the_link_failed_line(
        root, spec, tmp_path, capsys, operation, message):
    numbers = "1 100 created\n1 100 linked\n2 101 created\n"
    seed_save_point(root, spec, DRAFT, numbers,
                    (100, "First", True, ()), (101, "Second", False, ()))
    spec.fail(operation, GH_502)

    assert orch_breakdown(root, spec, "publish", "50", "/nonexistent") == 1

    assert capsys.readouterr() == ("", "orch: %s\n%s" % (message, LINK_FAILED % ("2", 101)))
    assert save_point_left(root) == (numbers, False)
    spec.unfail()
    assert spec.sub_issues_of(50) == [100]


def test_a_resumed_ticket_that_wants_no_blockers_is_linked_reading_no_blockers_first(
        root, spec, tmp_path, capsys):
    # Each of the 3 tickets' read-backs reads the blockers once: a fourth
    # read would fail, so resumed ticket 1, wanting none, reads none first.
    seed_save_point(root, spec, DRAFT, "1 100 created\n", (100, "First", False, ()))
    spec.fail_after("adapter_blockers", 3, GH_502)

    assert orch_breakdown(root, spec, "publish", "50", "/nonexistent") == 0

    assert capsys.readouterr() == ("100\n101\n102\n", "")
    spec.unfail()
    assert spec.sub_issues_of(50) == [100, 101, 102]


def test_a_ticket_left_created_by_a_failed_link_is_linked_by_the_rerun(
        root, spec, tmp_path, capsys):
    draft = draft_file(tmp_path, DRAFT)
    spec.fail_after("adapter_sub_issue_link", 1)
    assert orch_breakdown(root, spec, "publish", "50", draft) == 1
    spec.unfail()
    capsys.readouterr()

    assert orch_breakdown(root, spec, "publish", "50", draft) == 0

    assert capsys.readouterr() == ("100\n101\n102\n", "")
    assert spec.sub_issues_of(50) == [100, 101, 102]
    assert spec.blockers_of(101) == [100]


def test_links_that_never_read_back_die_as_unverified(root, spec, tmp_path, capsys):
    # Ticket 1 reads no listing before its link; both read-backs answer stale.
    spec.lag("adapter_sub_issues", 2)

    assert orch_breakdown(root, spec, "publish", "50", draft_file(tmp_path, DRAFT)) == 1

    assert capsys.readouterr() == (
        "", "orch: ticket #100's sub-issue/blocked-by links did not verify - checked twice,"
            " both failed\n" + LINK_FAILED % ("1", 100))
    assert save_point_left(root) == ("1 100 created\n", False)


@pytest.mark.parametrize("operation", ["lag", "fail"])
def test_a_read_back_that_misses_once_then_verifies_publishes(
        root, spec, tmp_path, capsys, operation):
    if operation == "lag":
        spec.lag("adapter_sub_issues", 1)
    else:
        spec.fail_times("adapter_sub_issues", 1, GH_502)

    assert orch_breakdown(root, spec, "publish", "50", draft_file(tmp_path, DRAFT)) == 0

    assert capsys.readouterr() == ("100\n101\n102\n", "")
    assert spec.sub_issues_of(50) == [100, 101, 102]


# --- publish's deaths outside GitHub -------------------------------------------


def test_a_missing_draft_file_dies_naming_it(root, spec, tmp_path, capsys):
    missing = str(tmp_path / "missing.md")

    assert orch_breakdown(root, spec, "publish", "50", missing) == 1

    assert capsys.readouterr() == ("", "orch: draft file not found: %s\n" % missing)
    assert not (root / ".orchestrator").exists()


def test_an_unreadable_given_draft_dies_naming_it_and_saves_nothing(
        root, spec, tmp_path, capsys, monkeypatch):
    draft = draft_file(tmp_path, DRAFT)
    unreadable(monkeypatch, draft)

    assert orch_breakdown(root, spec, "publish", "50", draft) == 1

    assert capsys.readouterr() == ("", "orch: could not read %s\n" % draft)
    assert not (root / ".orchestrator").exists()
    assert spec.title_of(100) is None


def test_an_unreadable_saved_draft_dies_naming_it_and_creates_nothing(
        root, spec, tmp_path, capsys, monkeypatch):
    save_point(root, 50)
    saved = "%s/.orchestrator/breakdown/50/draft.md" % root
    (root / ".orchestrator/breakdown/50/draft.md").write_text(DRAFT)
    unreadable(monkeypatch, saved)

    assert orch_breakdown(root, spec, "publish", "50", draft_file(tmp_path, DRAFT)) == 1

    assert capsys.readouterr() == ("", "orch: could not read %s\n" % saved)
    assert spec.title_of(100) is None
    assert save_point_left(root) == (None, False)


def test_a_save_point_that_cannot_be_made_dies_creating_nothing(root, spec, tmp_path, capsys):
    (root / ".orchestrator").mkdir()
    (root / ".orchestrator" / "breakdown").write_text("")
    directory = "%s/.orchestrator/breakdown/50" % root

    assert orch_breakdown(root, spec, "publish", "50", draft_file(tmp_path, DRAFT)) == 1

    assert capsys.readouterr() == ("", "orch: could not create %s\n" % directory)
    assert spec.title_of(100) is None


def test_a_draft_that_cannot_be_saved_dies_creating_nothing(root, spec, tmp_path, capsys):
    directory = save_point(root, 50)
    (directory / "draft.md").mkdir()

    assert orch_breakdown(root, spec, "publish", "50", draft_file(tmp_path, DRAFT)) == 1

    assert capsys.readouterr() == (
        "", "orch: could not save the breakdown draft to %s/draft.md\n" % directory)
    assert os.listdir(directory) == ["draft.md"]
    assert not (directory / "draft.md").is_file()
    assert spec.title_of(100) is None


def test_an_unreadable_numbers_file_dies_before_any_create(root, spec, tmp_path, capsys):
    directory = save_point(root, 50)
    (directory / "numbers").mkdir()

    assert orch_breakdown(root, spec, "publish", "50", draft_file(tmp_path, DRAFT)) == 1

    assert capsys.readouterr() == ("", "orch: could not read %s/numbers\n" % directory)
    assert spec.title_of(100) is None
    assert spec.sub_issues_of(50) == []


def test_a_rerun_whose_numbers_file_cannot_be_read_creates_and_links_nothing(
        root, spec, tmp_path, capsys, monkeypatch):
    seed_save_point(root, spec, DRAFT, "1 100 created\n", (100, "First", False, ()))
    numbers = "%s/.orchestrator/breakdown/50/numbers" % root
    unreadable(monkeypatch, numbers)
    for operation in ("adapter_issue_create", "adapter_sub_issue_link"):
        spec.fail(operation, "written again")

    assert orch_breakdown(root, spec, "publish", "50", "/nonexistent") == 1

    assert capsys.readouterr() == ("", "orch: could not read %s\n" % numbers)
    spec.unfail()
    assert spec.title_of(101) is None
    assert spec.sub_issues_of(50) == []
    assert save_point_left(root) == ("1 100 created\n", False)


class NumbersLostAtTheCreate(FakeGh):
    """The gh fake, but the create leaves a directory where the numbers file
    - not yet written on a first run - would be, so the created record cannot
    be written."""

    numbers = ""

    def issue_create(self, title, body_file, labels):
        created = super().issue_create(title, body_file, labels)
        os.mkdir(self.numbers)
        return created


def test_an_unwritable_numbers_file_dies_at_the_created_record_before_any_link(
        root, spec, tmp_path, capsys):
    directory = save_point(root, 50)
    NumbersLostAtTheCreate.numbers = str(directory / "numbers")

    assert orch_breakdown(root, spec, "publish", "50", draft_file(tmp_path, DRAFT),
                          fake_gh=NumbersLostAtTheCreate) == 1

    assert capsys.readouterr() == (
        "", "orch: could not write ticket #100's created record to %s/numbers\n" % directory)
    assert spec.title_of(100) == "First"
    assert spec.sub_issues_of(50) == []


class NumbersLostAtTheRewrite(FakeGh):
    """The gh fake, but the `## Blocked by` rewrite - the link's last write -
    leaves the numbers file a directory, so the linked record cannot be
    written."""

    numbers = ""

    def issue_body_edit(self, n, body_file):
        super().issue_body_edit(n, body_file)
        os.remove(self.numbers)
        os.mkdir(self.numbers)


def test_an_unwritable_numbers_file_dies_at_the_linked_record_and_the_rerun_relinks(
        root, spec, tmp_path, capsys):
    directory = save_point(root, 50)
    numbers = str(directory / "numbers")
    NumbersLostAtTheRewrite.numbers = numbers
    draft = draft_file(tmp_path, "@@ ticket 1 Only\nx\n@@ end\n")

    assert orch_breakdown(root, spec, "publish", "50", draft,
                          fake_gh=NumbersLostAtTheRewrite) == 1

    assert capsys.readouterr() == (
        "", "orch: could not write ticket #100's linked record to %s\n" % numbers)
    assert not (directory / "published").exists()
    os.rmdir(numbers)
    (directory / "numbers").write_text("1 100 created\n")
    for operation in ("adapter_issue_create", "adapter_sub_issue_link"):
        spec.fail(operation, "written again")

    assert orch_breakdown(root, spec, "publish", "50", draft) == 0

    assert capsys.readouterr() == ("100\n", "")
    assert save_point_left(root) == ("1 100 created\n1 100 linked\n", True)
    assert spec.sub_issues_of(50) == [100]
    assert spec.body_of(100) == "x\n\n## Blocked by\n\nNone (can start immediately)\n"


def test_a_numbers_file_unreadable_after_the_last_link_dies_with_no_published_marker(
        root, spec, tmp_path, capsys, monkeypatch):
    numbers = "%s/.orchestrator/breakdown/50/numbers" % root
    blocked = unreadable(monkeypatch)
    record = breakdown.breakdown_record

    def record_then_lose_numbers(path, k, n, status):
        record(path, k, n, status)
        if (k, status) == ("3", "linked"):
            blocked.add(numbers)

    monkeypatch.setattr(breakdown, "breakdown_record", record_then_lose_numbers)

    assert orch_breakdown(root, spec, "publish", "50", draft_file(tmp_path, DRAFT)) == 1

    assert capsys.readouterr() == ("", "orch: could not read %s\n" % numbers)
    assert spec.sub_issues_of(50) == [100, 101, 102]
    assert [spec.blockers_of(n) for n in (100, 101, 102)] == [[], [100], [100, 101]]
    assert not save_point_left(root)[1]


def test_a_published_marker_that_cannot_be_written_dies(root, spec, tmp_path, capsys):
    directory = save_point(root, 50)
    (directory / "published").mkdir()

    assert orch_breakdown(root, spec, "publish", "50", draft_file(tmp_path, DRAFT)) == 1

    assert capsys.readouterr() == (
        "", "orch: could not write the published marker %s/published\n" % directory)
    assert spec.sub_issues_of(50) == [100, 101, 102]


def test_publish_with_no_repo_dies_with_the_remedy_after_saving_the_draft(
        root, spec, tmp_path, capsys):
    assert orch_breakdown(root, spec, "publish", "50", draft_file(tmp_path, DRAFT),
                          remotes={}) == 1

    assert capsys.readouterr() == ("", "orch: %s\n" % REPO_REMEDY)
    assert (root / ".orchestrator/breakdown/50/draft.md").read_text() == DRAFT
    assert spec.title_of(100) is None
    assert save_point_left(root) == (None, False)


# --- the refusals -------------------------------------------------------------

STATE_USAGE = "orch: usage: orch.sh breakdown state <parent>\n"
PUBLISH_USAGE = "orch: usage: orch.sh breakdown publish <parent> <draft-file>\n"


@pytest.mark.parametrize("argv, code, message", [
    (("state",), 2, STATE_USAGE),
    (("state", "50", "51"), 2, STATE_USAGE),
    (("state", "abc"), 2, "orch: parent must be a plain issue number, got: abc\n"),
    (("state", ""), 2, "orch: parent must be a plain issue number, got: \n"),
    (("publish",), 1, PUBLISH_USAGE),
    (("publish", "50"), 1, PUBLISH_USAGE),
    (("publish", "50", "d.md", "x"), 1, PUBLISH_USAGE),
    (("publish", "5a", "d.md"), 1, "orch: parent must be a plain issue number, got: 5a\n"),
    (("publish", "", "d.md"), 1, "orch: parent must be a plain issue number, got: \n"),
    ((), 1, "orch: unknown breakdown op: <none> (want publish|state)\n"),
    (("open", "50"), 1, "orch: unknown breakdown op: open (want publish|state)\n"),
])
def test_misuse_is_refused_before_any_read(root, seed, capsys, argv, code, message):
    seed.offline()

    assert orch_breakdown(root, seed, *argv, remotes={}) == code
    assert capsys.readouterr() == ("", message)


def test_the_cli_module_routes_the_breakdown_noun_to_this_module(root, seed, capsys,
                                                                 monkeypatch):
    monkeypatch.setattr(breakdown, "Git", lambda: FakeGit(toplevel=str(root)))

    assert died_of(capsys, lambda: cli.main(
        ["breakdown", "state"], git=FakeGit(toplevel=str(root)))) == (2, "", STATE_USAGE)
