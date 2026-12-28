"""The breakdown noun run in-process against the gh adapter's fake on a
tmp_path store and a FakeGit checkout under tmp_path - or, for a handed
checkout read from another repository's directory, a real one: breakdown
publish - the
draft's parse and publishing order with bash's messages, the tickets created,
linked, blocked and verified, the save point a resume reads, bash's layout
included, and every death on and off GitHub - and breakdown state, read from
the save point and GitHub, with both verbs' argument refusals and the unknown
op's - each checked by its stdout, its exit code and its `orch:` message, as
the bash breakdown noun answered, but for its departures from bash
(orch/breakdown.py), and by the store and save point it left. The departures
the cases hold: state prints the kind of a breakdown that exists, sub-issues or
collapsed, where bash printed its one word, complete, with or without a save
point; a published marker is checked against GitHub, where bash trusted it; a
position written 01 is position 1, where bash kept it as written; an
unreadable numbers file is refused, where bash read it as empty; a ticket just
created, its final body given at the create, is linked with no listing or
blockers read first and its body neither read nor edited after, and a resumed
one has the listing and, when it is to have any, its blockers read before its
link, where bash, for every ticket, read the listing before the link and, when
it was to have any, the blockers after it, and rewrote the body; a resumed
ticket with a blocker of another repository is refused, where bash took the
blocker's number as one of this repo's; and publish with no Repo that resolves
prints the remedy alone, where bash printed the failed create above it.
A publish that writes adds the git exclude lines first, in the clone's exclude
file under tmp_path, where bash added none."""
from __future__ import annotations

import pytest

from conftest import (FOREIGN_BLOCKER, GH_502, exclude_of, git_repo, labels_doc,
                      move_elsewhere, seed_common_dir, snapshot, unreadable, write_labels_doc)
from orch import breakdown
from orch.cli import run_context
from orch.gh_fake import FakeGh
from orch.git import Git
from orch.git_fake import FakeGit
from orch.repo import REPO_REMEDY, RepoPin

# The git exclude file a publish that found none leaves.
EXCLUDE_LINES = ".orchestrator/\n.scratch/\n"

# The checkout's origin: a GitHub repo, so the Repo resolves.
ORIGIN = {"origin": "https://github.com/o/r.git"}


def orch_breakdown(root, seed, *argv, remotes=ORIGIN, fake_gh=FakeGh):
    """`orch.sh breakdown <argv>` in-process, in a context made at the
    checkout at <root> with
    <remotes> as its remotes and <root>/.git, made when it is not there, as
    its common directory, with the gh fake - a <fake_gh> - on <seed>'s
    store pinned to that checkout's origin: its exit code, a SystemExit's
    included."""
    git = FakeGit(remotes, toplevel=str(root))
    seed_common_dir(git, root)
    pin = RepoPin({}, git)
    gh = fake_gh(seed.store, {}, pin=pin, sleep=lambda _: None)
    try:
        return breakdown.run(list(argv), run_context(git, {}, str(root)), gh=gh, pin=pin)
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


# --- breakdown state ----------------------------------------------------------


def test_a_spec_with_no_saved_draft_and_no_tickets_has_no_breakdown(root, seed, capsys):
    seed.issue(50, "open")

    assert orch_breakdown(root, seed, "state", "50") == 0
    assert capsys.readouterr() == ("none\n", "")


def test_a_spec_with_no_saved_draft_whose_tickets_exist_is_sub_issues(root, seed, capsys):
    seed.issue(50, "open")
    seed.issue(60, "open")
    seed.sub_issue(50, 60)

    assert orch_breakdown(root, seed, "state", "50") == 0
    assert capsys.readouterr() == ("sub-issues\n", "")


COLLAPSED_BODY = "The spec.\n\n## Ticket\n\nBuild it.\n"


def test_a_collapsed_breakdown_with_no_saved_draft_is_collapsed(root, seed, capsys):
    seed.issue(50, "open")
    seed.body(50, COLLAPSED_BODY)

    assert orch_breakdown(root, seed, "state", "50") == 0
    assert capsys.readouterr() == ("collapsed\n", "")


def test_a_saved_draft_not_published_is_partial_with_no_github_read_or_repo(root, seed, capsys):
    # An offline store and no remotes: a GitHub read or a Repo resolution
    # would fail the run.
    save_point(root, 50, "draft.md")
    seed.offline()

    assert orch_breakdown(root, seed, "state", "50", remotes={}) == 0
    assert capsys.readouterr() == ("partial\n", "")
    assert not exclude_of(root).exists()


PUBLISHED_NUMBERS = "1 100 created\n1 100 linked\n2 101 created\n2 101 linked\n"


def planted_save_point(root, text, numbers, *markers):
    """Spec #50's save point under <root>, holding an empty file for each of
    <markers>, its saved draft <text>, line endings untranslated, and its
    numbers file <numbers>: its directory."""
    directory = save_point(root, 50, *markers)
    (directory / "draft.md").write_bytes(text.encode())
    (directory / "numbers").write_text(numbers)
    return directory


def published_save_point(root, numbers=PUBLISHED_NUMBERS, text=""):
    """Spec #50's save point under <root> as a finished publish left it, its
    numbers file holding <numbers> and its saved draft <text>: its directory."""
    return planted_save_point(root, text, numbers, "published")


def seed_tickets(seed, linked, unlinked=(), state="open"):
    """Spec #50, open, and in the store the issues <linked>, its sub-issues,
    and <unlinked>, no sub-issue of it, each in <state>."""
    seed.issue(50, "open")
    for n in (*linked, *unlinked):
        seed.issue(n, state)
    for n in linked:
        seed.sub_issue(50, n)


@pytest.mark.parametrize("state", ["open", "closed"])
def test_a_published_breakdown_with_every_ticket_linked_is_sub_issues_in_one_listing_read(
        root, seed, capsys, state):
    published_save_point(root)
    seed_tickets(seed, (100, 101), state=state)
    seed.fail_after("adapter_sub_issues", 1, GH_502)

    assert orch_breakdown(root, seed, "state", "50") == 0
    assert capsys.readouterr() == ("sub-issues\n", "")


@pytest.mark.parametrize("linked, unlinked, body", [
    ((), (100, 101), "The spec.\n"),
    ((), (100, 101), COLLAPSED_BODY),
    ((101,), (100,), "The spec.\n"),
], ids=["all-unlinked", "all-unlinked-collapsed-body", "one-unlinked"])
def test_a_published_breakdown_with_a_recorded_ticket_unlinked_is_stale(
        root, seed, capsys, linked, unlinked, body):
    published_save_point(root)
    seed_tickets(seed, linked, unlinked)
    seed.body(50, body)

    assert orch_breakdown(root, seed, "state", "50") == 0
    assert capsys.readouterr() == ("stale\n", "")


@pytest.mark.parametrize("linked, body, answer", [
    ((100,), "The spec.\n", "sub-issues\n"),
    ((), COLLAPSED_BODY, "collapsed\n"),
    ((), "The spec.\n", "stale\n"),
], ids=["linked", "collapsed-body", "neither"])
def test_a_published_save_point_recording_no_number_answers_what_the_issue_has(
        root, seed, capsys, linked, body, answer):
    save_point(root, 50, "draft.md", "published")
    seed_tickets(seed, linked)
    seed.body(50, body)

    assert orch_breakdown(root, seed, "state", "50") == 0
    assert capsys.readouterr() == (answer, "")


# Each read of spec #50's breakdown, failing, and the message it dies with;
# the body is read only when the listing is empty.
UNREADABLE_BREAKDOWN = [
    ("adapter_sub_issues", "orch: gh could not list sub-issues of #50: HTTP 502: Bad Gateway\n"),
    ("adapter_issue_body", "orch: gh could not read issue #50's body: HTTP 502: Bad Gateway\n"),
]


@pytest.mark.parametrize("operation, message", UNREADABLE_BREAKDOWN)
def test_a_github_state_cannot_read_exits_2_never_none(root, seed, capsys, operation, message):
    seed.issue(50, "open")
    seed.fail(operation, GH_502)

    assert orch_breakdown(root, seed, "state", "50") == 2
    assert capsys.readouterr() == ("", message)


@pytest.mark.parametrize("operation, message", UNREADABLE_BREAKDOWN)
def test_a_github_state_cannot_read_behind_a_published_marker_exits_2(
        root, seed, capsys, operation, message):
    published_save_point(root)
    seed_tickets(seed, (), (100, 101))
    seed.fail(operation, GH_502)

    assert orch_breakdown(root, seed, "state", "50") == 2
    assert capsys.readouterr() == ("", message)


def test_state_with_no_repo_behind_a_published_marker_exits_2_naming_the_remedy(
        root, seed, capsys):
    published_save_point(root)

    assert orch_breakdown(root, seed, "state", "50", remotes={}) == 2
    assert capsys.readouterr() == ("", "orch: %s\n" % REPO_REMEDY)


def test_state_with_an_unreadable_numbers_file_behind_a_published_marker_exits_2_naming_it(
        root, seed, capsys, monkeypatch):
    numbers = "%s/numbers" % published_save_point(root)
    seed_tickets(seed, (100, 101))
    unreadable(monkeypatch, numbers)

    assert orch_breakdown(root, seed, "state", "50") == 2
    assert capsys.readouterr() == ("", "orch: could not read %s\n" % numbers)


def test_state_with_no_repo_and_an_empty_save_point_exits_2_naming_the_remedy(
        root, seed, capsys):
    seed.issue(50, "open")

    assert orch_breakdown(root, seed, "state", "50", remotes={}) == 2
    assert capsys.readouterr() == ("", "orch: %s\n" % REPO_REMEDY)


def test_state_from_another_directory_reads_the_handed_checkout_s_repo(
        root, seed, capsys, tmp_path, monkeypatch):
    # The process's repository has no origin, so no repo to read the spec on.
    git_repo(root, ORIGIN["origin"])
    seed.issue(50, "open")
    move_elsewhere(tmp_path, monkeypatch)

    context = run_context(Git(), {"ORCH_GH_FAKE_STORE": str(seed.store)}, str(root))
    assert breakdown.run(["state", "50"], context) == 0
    assert capsys.readouterr() == ("none\n", "")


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

# The bodies DRAFT's tickets are created with, as #100, #101 and #102.
FINAL_BODIES = [
    "Body one.\n\n## Blocked by\n\nNone (can start immediately)\n",
    "Body two.\n\n## Blocked by\n\n- #100\n",
    "Body three.\n\n## Blocked by\n\n- #100\n- #101\n",
]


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
    assert [spec.body_of(n) for n in (100, 101, 102)] == FINAL_BODIES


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


def test_an_empty_blocked_by_list_means_no_blockers(root, spec, tmp_path, capsys):
    text = "@@ ticket 1 A\n@@ blocked-by \nx\n@@ end\n"

    assert orch_breakdown(root, spec, "publish", "50", draft_file(tmp_path, text)) == 0

    assert spec.blockers_of(100) == []


def test_blockers_naming_one_position_twice_are_one_blocker(root, spec, tmp_path, capsys):
    # 01 and 1 are one position, however the draft writes it.
    text = "@@ ticket 01 A\nx\n@@ end\n@@ ticket 2 B\n@@ blocked-by 01,1\ny\n@@ end\n"

    assert orch_breakdown(root, spec, "publish", "50", draft_file(tmp_path, text)) == 0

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
    ("@@ ticket 1\nb\n@@ end\n", "line 1: ticket 1 has no title"),
    ("@@ ticket 1 A\n@@ end\n\n@@ ticket 1 B\n@@ end\n", "line 4: ticket 1 appears twice"),
    ("intro\n@@ ticket 1 A\n@@ end\n", "line 1: text outside a ticket block"),
    ("@@ ticket 1 A\nok\n@@ end\n@@ ticket 2 B\n@@ note hi\n@@ end\n",
     "line 5: stray grammar line inside ticket 2: @@ note hi" + HINT),
    ("@@ ticket 1 A\nok\n@@ end\n@@ ticket 2 B\n@@ ticket 3 C\n@@ end\n",
     "line 5: @@ ticket inside an unfinished block" + HINT),
    ("@@ ticket 1 A\n@@ end\n@@ ticket 2 B\nbody\n", "ticket 2 has no @@ end"),
    ("", "no ticket blocks"),
])
def test_a_malformed_draft_dies_naming_its_line_and_saves_nothing(
        root, spec, tmp_path, capsys, text, message):
    assert orch_breakdown(root, spec, "publish", "50", draft_file(tmp_path, text)) == 1

    assert capsys.readouterr() == ("", "orch: the breakdown draft is malformed: %s\n" % message)
    assert not (root / ".orchestrator").exists()
    assert not exclude_of(root).exists()
    assert spec.title_of(100) is None


@pytest.mark.parametrize("text, message", [
    ("@@ ticket 1 A\n@@ blocked-by 1\nx\n@@ end\n", "ticket 1 is blocked by itself"),
    ("@@ ticket 1 A\n@@ blocked-by 7\nx\n@@ end\n",
     "ticket 1 is blocked by 7, which is no ticket of the draft"),
    ("@@ ticket 1 A\n@@ blocked-by 2\nx\n@@ end\n@@ ticket 2 B\n@@ blocked-by 1\ny\n@@ end\n",
     "the breakdown draft's blocked-by edges form a cycle"),
    ("@@ ticket 1 A\nx\n@@ end\n@@ ticket 2 B\n@@ blocked-by 1,,2\n@@ end\n",
     "ticket-2 blocked-by must be plain issue numbers, got: 1,,2"),
])
def test_a_draft_whose_blockers_cannot_be_ordered_creates_and_saves_nothing(
        root, spec, tmp_path, capsys, text, message):
    assert orch_breakdown(root, spec, "publish", "50", draft_file(tmp_path, text)) == 1

    assert capsys.readouterr() == ("", "orch: %s\n" % message)
    assert not (root / ".orchestrator").exists()
    assert not exclude_of(root).exists()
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
    planted_save_point(root, text, numbers)
    for n, title, linked, blockers in created:
        seed.issue(n, "open", "ready-for-agent")
        seed.title(n, title)
        seed.body(n, "Body.\n")
        if linked:
            seed.sub_issue(50, n)
        seed.blocked_by(n, *blockers)
    seed.next_issue(max(n for n, *_ in created) + 1)


@pytest.fixture
def second_unlinked(root, spec):
    """Spec #50's save point as a run that died before linking DRAFT's second
    ticket left it: #100 created and linked, #101 created only. Its numbers
    file's text."""
    numbers = "1 100 created\n1 100 linked\n2 101 created\n"
    seed_save_point(root, spec, DRAFT, numbers,
                    (100, "First", True, ()), (101, "Second", False, ()))
    return numbers


def test_a_saved_draft_wins_over_the_draft_given(root, spec, tmp_path, capsys):
    save_point(root, 50)
    (root / ".orchestrator/breakdown/50/draft.md").write_text(DRAFT)
    other = draft_file(tmp_path, "@@ ticket 1 Other\nx\n@@ end\n", "other.md")

    assert orch_breakdown(root, spec, "publish", "50", other) == 0

    assert capsys.readouterr().out == "100\n101\n102\n"
    assert spec.title_of(100) == "First"
    assert (root / ".orchestrator/breakdown/50/draft.md").read_text() == DRAFT


def test_a_resume_links_a_ticket_recorded_created_and_never_creates_it_again(
        root, spec, second_unlinked, capsys):
    assert orch_breakdown(root, spec, "publish", "50", "/nonexistent") == 0

    assert capsys.readouterr() == ("100\n101\n102\n", "")
    assert spec.sub_issues_of(50) == [100, 101, 102]
    assert [spec.title_of(n) for n in (101, 102, 103)] == ["Second", "Third", None]
    assert spec.blockers_of(101) == [100]
    assert spec.blockers_of(102) == [100, 101]
    assert save_point_left(root) == (
        "1 100 created\n1 100 linked\n2 101 created\n2 101 linked\n3 102 created\n"
        "3 102 linked\n", True)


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


@pytest.mark.parametrize("numbers, printed", [
    (PUBLISHED_NUMBERS + "3 102 created\n3 102 linked\n", "100\n101\n102\n"),
    (PUBLISHED_NUMBERS, "100\n101\n"),
    (PUBLISHED_NUMBERS + "3 102 created\n", "100\n101\n102\n"),
], ids=["whole", "position-3-unrecorded", "position-3-last-created"])
def test_a_rerun_on_a_whole_published_save_point_prints_its_numbers_in_one_listing_read(
        root, spec, capsys, numbers, printed):
    directory = published_save_point(root, numbers, DRAFT)
    seed_tickets(spec, (100, 101, 102))
    before = snapshot(spec.store), snapshot(directory)
    spec.fail_after("adapter_sub_issues", 1, GH_502)

    assert orch_breakdown(root, spec, "publish", "50", "/nonexistent") == 0

    assert capsys.readouterr() == (printed, "")
    spec.unfail()
    assert (snapshot(spec.store), snapshot(directory)) == before
    assert not exclude_of(root).exists()


@pytest.mark.parametrize("linked, unlinked", [((), (100, 101)), ((101,), (100,))],
                         ids=["all-unlinked", "one-unlinked"])
def test_a_rerun_on_a_stale_published_save_point_is_refused_naming_ticket_retire(
        root, spec, capsys, linked, unlinked):
    directory = published_save_point(root, text=DRAFT)
    seed_tickets(spec, linked, unlinked)
    before = snapshot(spec.store), snapshot(directory)

    assert orch_breakdown(root, spec, "publish", "50", "/nonexistent") == 1

    assert capsys.readouterr() == (
        "", "orch: #50's breakdown save point records a published breakdown the issue no longer"
            " has - run orch.sh ticket retire 50 to finish its retire, then break the issue down"
            " again\n")
    assert (snapshot(spec.store), snapshot(directory)) == before


@pytest.mark.parametrize("operation, message", UNREADABLE_BREAKDOWN)
def test_a_rerun_that_cannot_read_the_published_breakdown_exits_1_writing_nothing(
        root, spec, capsys, operation, message):
    directory = published_save_point(root, text=DRAFT)
    seed_tickets(spec, (), (100, 101))
    before = snapshot(spec.store), snapshot(directory)
    spec.fail(operation, GH_502)

    assert orch_breakdown(root, spec, "publish", "50", "/nonexistent") == 1

    assert capsys.readouterr() == ("", message)
    spec.unfail()
    assert (snapshot(spec.store), snapshot(directory)) == before


def test_a_rerun_with_an_unreadable_numbers_file_exits_1_naming_it(
        root, spec, capsys, monkeypatch):
    directory = published_save_point(root, text=DRAFT)
    seed_tickets(spec, (100, 101))
    before = snapshot(spec.store), snapshot(directory)
    unreadable(monkeypatch, "%s/numbers" % directory)

    assert orch_breakdown(root, spec, "publish", "50", "/nonexistent") == 1

    assert capsys.readouterr() == ("", "orch: could not read %s/numbers\n" % directory)
    assert (snapshot(spec.store), snapshot(directory)) == before


def test_a_rerun_with_no_repo_exits_1_naming_the_remedy(root, spec, capsys):
    directory = published_save_point(root, text=DRAFT)
    seed_tickets(spec, (100, 101))
    before = snapshot(spec.store), snapshot(directory)

    assert orch_breakdown(root, spec, "publish", "50", "/nonexistent", remotes={}) == 1

    assert capsys.readouterr() == ("", "orch: %s\n" % REPO_REMEDY)
    assert (snapshot(spec.store), snapshot(directory)) == before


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


def test_a_fresh_publish_reads_and_edits_no_body(root, spec, tmp_path, capsys):
    spec.fail("adapter_issue_body", GH_502)
    spec.fail("adapter_issue_body_edit", GH_502)

    assert orch_breakdown(root, spec, "publish", "50", draft_file(tmp_path, DRAFT)) == 0

    assert capsys.readouterr() == ("100\n101\n102\n", "")
    spec.unfail()
    assert [spec.body_of(n) for n in (100, 101, 102)] == FINAL_BODIES


def test_a_failed_create_dies_naming_its_position(root, spec, tmp_path, capsys):
    spec.fail("adapter_issue_create", GH_502)

    assert orch_breakdown(root, spec, "publish", "50", draft_file(tmp_path, DRAFT)) == 1

    assert capsys.readouterr() == ("", "orch: gh could not create the ticket: HTTP 502: Bad"
                                       " Gateway\norch: ticket 1 of the draft: the create"
                                       " failed\n")
    assert save_point_left(root) == (None, False)


LINK_FAILED = "orch: ticket %s of the draft (#%s): the link failed\n"


@pytest.mark.parametrize("operation, after, message, linked", [
    ("adapter_sub_issue_link", 1, "link ticket #101 as a sub-issue of #50", [100]),
    ("adapter_blocker_add", 0, "add a blocking edge from ticket #101 on #100", [100, 101]),
])
def test_a_failed_link_step_dies_with_its_own_message_then_the_link_failed_line(
        root, spec, tmp_path, capsys, operation, after, message, linked):
    spec.fail_after(operation, after, GH_502)

    assert orch_breakdown(root, spec, "publish", "50", draft_file(tmp_path, DRAFT)) == 1

    assert capsys.readouterr() == ("", "orch: gh could not %s: HTTP 502: Bad Gateway\n%s"
                                       % (message, LINK_FAILED % ("2", 101)))
    assert save_point_left(root) == ("1 100 created\n1 100 linked\n2 101 created\n", False)
    spec.unfail()
    assert spec.body_of(101) == FINAL_BODIES[1]
    assert (spec.sub_issues_of(50), spec.blockers_of(101)) == (linked, [])


@pytest.mark.parametrize("held", [
    "Body two.\n\n## Blocked by\n\n- The ticket \"First\".\n",
    FINAL_BODIES[1],
], ids=["draft-body", "final-body"])
def test_a_resumed_ticket_is_linked_and_blocked_and_ends_with_its_final_body(
        root, spec, second_unlinked, capsys, held):
    spec.body(101, held)

    assert orch_breakdown(root, spec, "publish", "50", "/nonexistent") == 0

    assert capsys.readouterr() == ("100\n101\n102\n", "")
    assert spec.body_of(101) == FINAL_BODIES[1]
    assert (spec.sub_issues_of(50), spec.blockers_of(101)) == ([100, 101, 102], [100])


@pytest.mark.parametrize("operation, message, linked", [
    ("adapter_blockers", "read ticket #101's blockers", [100]),
    ("adapter_issue_body_edit", "rewrite ticket #101's ## Blocked by section", [100, 101]),
], ids=["pre-read", "rewrite"])
def test_a_resumed_ticket_s_failed_step_dies_with_its_own_message_then_the_link_failed_line(
        root, spec, second_unlinked, capsys, operation, message, linked):
    spec.fail(operation, GH_502)

    assert orch_breakdown(root, spec, "publish", "50", "/nonexistent") == 1

    assert capsys.readouterr() == ("", "orch: gh could not %s: HTTP 502: Bad Gateway\n%s"
                                       % (message, LINK_FAILED % ("2", 101)))
    assert save_point_left(root) == (second_unlinked, False)
    spec.unfail()
    assert spec.sub_issues_of(50) == linked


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


# In each, the ticket on the last numbers line is created, unlinked and
# blocked by an issue of another repository. #101, with a blocker to add,
# reads its blockers before its link and so stays unlinked; #100, with none,
# reads them only after it. Either way #100 alone is linked.
@pytest.mark.parametrize("numbers, created, k, read", [
    ("1 100 created\n1 100 linked\n2 101 created\n",
     [(100, "First", True, ()), (101, "Second", False, ())], "2", "blockers"),
    ("1 100 created\n", [(100, "First", False, ())], "1", "links"),
], ids=["blockers-to-add", "none-to-add"])
def test_a_resumed_ticket_with_a_blocker_of_another_repository_dies_and_a_rerun_finishes_it(
        root, spec, tmp_path, capsys, numbers, created, k, read):
    seed_save_point(root, spec, DRAFT, numbers, *created)
    n = created[-1][0]
    spec.issue(12, "open")
    spec.foreign_blocker(n, "other-owner/other-repo", 12)

    assert orch_breakdown(root, spec, "publish", "50", "/nonexistent") == 1

    assert capsys.readouterr() == (
        "", "orch: gh could not read ticket #%d's %s: %s\n%s"
            % (n, read, FOREIGN_BLOCKER % n, LINK_FAILED % (k, n)))
    assert (spec.sub_issues_of(50), spec.blockers_of(n)) == ([100], [])
    assert save_point_left(root) == (numbers, False)

    spec.no_foreign_blocker(n)
    assert orch_breakdown(root, spec, "publish", "50", "/nonexistent") == 0

    assert capsys.readouterr() == ("100\n101\n102\n", "")
    assert spec.sub_issues_of(50) == [100, 101, 102]
    assert [spec.blockers_of(m) for m in (100, 101, 102)] == [[], [100], [100, 101]]
    assert spec.title_of(103) is None
    assert save_point_left(root)[1]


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


def test_publish_with_no_repo_dies_with_the_remedy_after_saving_the_draft(
        root, spec, tmp_path, capsys):
    assert orch_breakdown(root, spec, "publish", "50", draft_file(tmp_path, DRAFT),
                          remotes={}) == 1

    assert capsys.readouterr() == ("", "orch: %s\n" % REPO_REMEDY)
    assert (root / ".orchestrator/breakdown/50/draft.md").read_text() == DRAFT
    assert spec.title_of(100) is None
    assert save_point_left(root) == (None, False)
    assert exclude_of(root).read_text() == EXCLUDE_LINES


# --- publish's git exclude lines ------------------------------------------------


@pytest.mark.parametrize("saved", [False, True], ids=["first-run", "resume"])
def test_publish_excludes_the_plugin_s_directories(root, spec, tmp_path, capsys, saved):
    if saved:
        planted_save_point(root, DRAFT, "")

    assert orch_breakdown(root, spec, "publish", "50", draft_file(tmp_path, DRAFT)) == 0

    assert capsys.readouterr() == ("100\n101\n102\n", "")
    assert exclude_of(root).read_text() == EXCLUDE_LINES


def test_an_exclude_file_that_cannot_be_written_stops_publish_before_any_write(
        root, spec, tmp_path, capsys):
    exclude_of(root).mkdir(parents=True)
    before = snapshot(spec.store)

    assert orch_breakdown(root, spec, "publish", "50", draft_file(tmp_path, DRAFT)) == 1

    assert capsys.readouterr() == (
        "", "orch: cannot add .orchestrator/, .scratch/ to the git exclude file %s\n"
            % exclude_of(root))
    assert not (root / ".orchestrator").exists()
    assert snapshot(spec.store) == before


# --- the refusals -------------------------------------------------------------

STATE_USAGE = "orch: usage: orch.sh breakdown state <parent>\n"
PUBLISH_USAGE = "orch: usage: orch.sh breakdown publish <parent> <draft-file>\n"


@pytest.mark.parametrize("argv, code, message", [
    (("state",), 2, STATE_USAGE),
    (("state", "abc"), 2, "orch: parent must be a plain issue number, got: abc\n"),
    (("publish", "50"), 1, PUBLISH_USAGE),
    (("open", "50"), 1, "orch: unknown breakdown op: open (want publish|state)\n"),
    (("publish", "5a", "d.md"), 1, "orch: parent must be a plain issue number, got: 5a\n"),
])
def test_misuse_is_refused_before_any_read(root, seed, capsys, argv, code, message):
    seed.offline()

    assert orch_breakdown(root, seed, *argv, remotes={}) == code
    assert capsys.readouterr() == ("", message)
