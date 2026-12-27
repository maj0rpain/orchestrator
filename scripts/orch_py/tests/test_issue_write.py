"""The issue noun's write verbs - update, comment, publish, triage, close, block
and unblock - run in-process against the gh fake on a tmp_path store: each
checked by its stdout, its exit code, its `orch:` message and the GitHub state
the store holds afterwards."""
from __future__ import annotations

from pathlib import Path

import pytest

from conftest import (
    ASCII_SPACE,
    GH_502,
    checkout,
    issue_blocker_line,
    labels_doc,
    orch_issue,
    snapshot,
    unreadable,
    write_labels_doc,
)
from orch.gh import label_listed
from orch.gh_fake import FakeGh


class Noun:
    """`orch.sh issue ...` in-process: the fake gh on <seed>'s store, the fake
    checkout <git> - its triage-labels doc written by labels_doc() - and
    <env> for the host the messages name."""

    def __init__(self, seed, git, capsys):
        self.seed = seed
        self.git = git
        self.capsys = capsys
        self.env = {}

    def labels_doc(self, *rows):
        """The repo's triage-labels doc, mapping each (role, label) row."""
        write_labels_doc(Path(self.git.root), labels_doc(*rows))

    def __call__(self, *argv):
        """(exit code, stdout, stderr) of `orch.sh issue <argv>`."""
        code = orch_issue(self.seed, *argv, git=self.git, env=self.env)
        out, err = self.capsys.readouterr()
        return code, out, err


@pytest.fixture
def orch(seed, tmp_path, capsys):
    return Noun(seed, checkout(tmp_path), capsys)


@pytest.fixture
def body(tmp_path):
    path = tmp_path / "body.md"
    path.write_text("## Solution\n\nTracked in #6; see `$HOME` and 'quoted' text.\n")
    return path


# --- update ---------------------------------------------------------------


def test_update_replaces_the_issue_body_with_the_file_exactly(orch, seed, body):
    seed.issue(23, "open")
    seed.body(23, "Body of #23.")

    assert orch("update", "23", str(body)) == (0, "", "")
    assert seed.body_of(23) == body.read_text()


@pytest.mark.parametrize(
    "op, args",
    [("update", ["23"]), ("comment", ["23", "{body}", "--json"])],
    ids=["update-no-file", "comment-unknown-flag"],
)
def test_a_wrong_shape_is_the_ops_flagless_usage_line_writing_nothing(
    orch, seed, store, body, op, args
):
    seed.issue(23, "open")
    before = snapshot(store)

    code, out, err = orch(op, *(a.format(body=body) for a in args))

    assert (code, out, err) == (1, "", "orch: usage: orch.sh issue %s <n> <file>\n" % op)
    assert snapshot(store) == before


@pytest.mark.parametrize("op", ["update", "comment"])
def test_an_issue_that_is_not_a_plain_number_is_refused_naming_it(orch, seed, store, body, op):
    seed.issue(23, "open")
    before = snapshot(store)

    assert orch(op, "abc", str(body)) == (
        1, "",
        "orch: issue must be a plain issue number, got: abc"
        " (usage: orch.sh issue %s <n> <file>)\n" % op,
    )
    assert snapshot(store) == before


@pytest.mark.parametrize("op", ["update", "comment"])
def test_a_body_file_that_does_not_exist_is_refused_naming_it(orch, seed, store, op):
    seed.issue(23, "open")
    before = snapshot(store)

    assert orch(op, "23", "/nonexistent/body.md") == (
        1, "", "orch: body file not found: /nonexistent/body.md\n"
    )
    assert snapshot(store) == before


@pytest.mark.parametrize("argv", [("update", "23"), ("comment", "23"), ("publish", "Title")],
                         ids=["update", "comment", "publish"])
def test_a_body_file_that_cannot_be_read_dies_naming_it_before_any_github_call(
    orch, seed, store, body, monkeypatch, argv
):
    seed.issue(23, "open")
    seed.offline()
    before = snapshot(store)
    unreadable(monkeypatch, str(body))

    assert orch(*argv, str(body)) == (1, "", "orch: could not read %s\n" % body)
    assert snapshot(store) == before


@pytest.mark.parametrize(
    "op, operation, what",
    [("update", "adapter_issue_body_edit", "replace the body of issue #23"),
     ("comment", "adapter_issue_comment", "comment on issue #23")],
)
def test_a_failed_write_dies_with_ghs_first_line(orch, seed, body, op, operation, what):
    seed.issue(23, "open")
    seed.fail(operation, GH_502)

    assert orch(op, "23", str(body)) == (
        1, "", "orch: gh could not %s: HTTP 502: Bad Gateway\n" % what
    )


# --- comment ----------------------------------------------------------------


def test_comment_posts_the_file_on_the_issue_exactly(orch, seed, body):
    seed.issue(23, "open")

    assert orch("comment", "23", str(body)) == (0, "", "")
    assert seed.comments_of(23) == [body.read_text()]


def test_comment_posts_the_files_bytes_unchanged(orch, seed, tmp_path):
    seed.issue(23, "open")
    path = tmp_path / "comment.md"
    path.write_bytes(b"caf\xe9 line\r\nnext\n\n")

    assert orch("comment", "23", str(path)) == (0, "", "")
    assert [c.encode("utf-8", "surrogateescape") for c in seed.comments_of(23)] == [
        b"caf\xe9 line\r\nnext\n\n"]


# --- publish ----------------------------------------------------------------

TITLE = "Widgets need a handle"


def published(seed, out):
    """The issue the printed number names: its state, title, body and labels."""
    n = int(out)
    return seed.state_of(n), seed.title_of(n), seed.body_of(n), seed.labels_of(n)


def test_publish_files_the_issue_under_ready_for_agent_printing_its_number(
    orch, seed, body
):
    seed.next_issue(7)

    assert orch("publish", TITLE, str(body)) == (0, "7\n", "")
    assert published(seed, "7") == ("OPEN", TITLE, body.read_text(), ["ready-for-agent"])


@pytest.mark.parametrize("label", ["agent go", "-agent"])
def test_publish_applies_the_repos_name_for_ready_for_agent(orch, seed, body, label):
    orch.labels_doc(("needs-triage", "needs-triage"), ("ready-for-agent", label))

    code, out, err = orch("publish", TITLE, str(body))

    assert (code, err) == (0, "")
    assert published(seed, out)[3] == [label]


@pytest.mark.parametrize(
    "args, message",
    [([ASCII_SPACE, "{body}"], "the title is empty"),
     ([TITLE, "/nonexistent/body.md"], "body file not found: /nonexistent/body.md")],
    ids=["whitespace-title", "no-body-file"],
)
def test_publish_refuses_bad_input_filing_nothing(orch, store, body, args, message):
    before = snapshot(store)

    assert orch("publish", *(a.format(body=body) for a in args)) == (
        1, "", "orch: " + message + "\n"
    )
    assert snapshot(store) == before


def test_a_failed_create_dies_printing_no_number(orch, seed, body):
    seed.fail("adapter_issue_create", GH_502)

    assert orch("publish", TITLE, str(body)) == (
        1, "", "orch: gh could not create the issue: HTTP 502: Bad Gateway\n"
    )


# A read-back that read an empty record: no title and no labels.
NOTHING_READ = '["",[]]'

UNVERIFIED = (
    "orch: issue #9's title and 'ready-for-agent' label did not verify"
    " - checked twice, both failed\n"
)


def test_a_publish_readback_right_on_its_retry_verifies(orch, seed, body):
    seed.next_issue(9)
    seed.lag("adapter_issue_title_labels", 1, NOTHING_READ)

    assert orch("publish", TITLE, str(body)) == (0, "9\n", "")


@pytest.mark.parametrize(
    "stale",
    [NOTHING_READ, '["Something else",["ready-for-agent"]]',
     '["Widgets need a handle",["needs-triage"]]'],
    ids=["nothing-read", "wrong-title", "no-ready-label"],
)
def test_a_publish_readback_wrong_twice_dies_unverified(orch, seed, body, stale):
    seed.next_issue(9)
    seed.lag("adapter_issue_title_labels", 2, stale)

    assert orch("publish", TITLE, str(body)) == (1, "", UNVERIFIED)


def test_a_publish_readback_that_fails_twice_dies_with_ghs_reason(orch, seed, body):
    seed.next_issue(9)
    seed.fail("adapter_issue_title_labels", GH_502)

    assert orch("publish", TITLE, str(body)) == (
        1, "", "orch: gh could not read issue #9: HTTP 502: Bad Gateway\n"
    )


# --- triage -----------------------------------------------------------------

RENAMED = (
    ("needs-triage", "triage me"), ("needs-info", "more info"),
    ("ready-for-agent", "agent go"), ("ready-for-human", "human go"), ("wontfix", "nope"),
)
TRIAGE_COMMENT = "An orchestrator planning session triaged this issue to `%s`.\n"


@pytest.mark.parametrize(
    "labels, left",
    [(["needs-triage", "bug"], ["bug", "ready-for-agent"]),
     (["Needs-Triage", "bug"], ["bug", "ready-for-agent"]),
     (["needs-info"], ["ready-for-agent"]),
     ([], ["ready-for-agent"])],
    ids=["needs-triage", "mixed-case", "needs-info", "unlabelled"],
)
def test_triage_moves_an_open_issue_to_ready_for_agent_with_one_comment(
    orch, seed, labels, left
):
    seed.issue(40, "open", *labels)

    assert orch("triage", "40") == (0, "", "")
    assert seed.labels_of(40) == left
    assert seed.comments_of(40) == [TRIAGE_COMMENT % "ready-for-agent"]


@pytest.mark.parametrize(
    "labels", [["ready-for-agent", "bug"], ["review:nit", "ready-for-agent"]],
    ids=["issue", "finding"],
)
def test_triage_of_an_issue_already_ready_changes_nothing(orch, seed, store, labels):
    seed.issue(43, "open", *labels)
    before = snapshot(store)

    assert orch("triage", "43") == (0, "", "")
    assert snapshot(store) == before


@pytest.mark.parametrize(
    "labels, held",
    [(["wontfix"], "wontfix"), (["ready-for-human"], "ready-for-human"),
     (["ready-for-human", "wontfix"], "wontfix"),
     (["review:major", "bug", "ready-for-human"], "ready-for-human"),
     (["review:major", "wontfix"], "wontfix")],
    ids=["wontfix", "ready-for-human", "both", "human-finding", "wontfix-finding"],
)
def test_a_held_label_asks_for_a_decision_exit_2_printing_it(orch, seed, store, labels, held):
    seed.issue(44, "open", *labels)
    before = snapshot(store)

    assert orch("triage", "44") == (2, held + "\n", "")
    assert snapshot(store) == before


@pytest.mark.parametrize(
    "labels, left",
    [(["wontfix"], ["ready-for-agent"]), (["ready-for-human"], ["ready-for-agent"]),
     (["review:major", "bug", "ready-for-human"], ["review:major", "bug", "ready-for-agent"])],
    ids=["wontfix", "ready-for-human", "finding"],
)
def test_override_triages_a_held_issue(orch, seed, labels, left):
    seed.issue(44, "open", *labels)

    assert orch("triage", "44", "--override") == (0, "", "")
    assert seed.labels_of(44) == left
    assert seed.comments_of(44) == [TRIAGE_COMMENT % "ready-for-agent"]


@pytest.mark.parametrize(
    "labels, flag, finding",
    [(["needs-triage", "review:major"], None, "review:major"),
     (["review:major", "needs-triage"], "--override", "review:major"),
     (["Review:Nit", "review:major"], None, "Review:Nit")],
    ids=["major", "override", "first-named"],
)
def test_a_filed_finding_not_yet_triaged_is_refused_naming_finding_triage(
    orch, seed, store, labels, flag, finding
):
    seed.issue(45, "open", *labels)
    orch.env = {"CLAUDECODE": "1"}
    before = snapshot(store)

    assert orch("triage", "45", *([flag] if flag else [])) == (
        1, "",
        "orch: issue #45 is a filed finding (%s) not yet triaged - triage it with"
        " /orchestrator:finding-triage\n" % finding,
    )
    assert snapshot(store) == before


def test_off_claude_code_the_finding_gate_names_the_finding_triage_skill(orch, seed):
    seed.issue(45, "open", "needs-triage", "review:major")
    orch.env = {"ORCHESTRATOR_HOST": "junie", "CLAUDECODE": "1"}

    assert orch("triage", "45")[2] == (
        "orch: issue #45 is a filed finding (review:major) not yet triaged - triage it with"
        " /orchestrator:finding-triage (or the orch-finding-triage skill)\n"
    )


def test_a_closed_issue_is_refused(orch, seed, store):
    seed.issue(46, "closed", "needs-triage")
    before = snapshot(store)

    assert orch("triage", "46") == (
        1, "",
        "orch: issue #46 is not open - only an open issue is triaged to 'ready-for-agent'\n",
    )
    assert snapshot(store) == before


def test_a_failed_read_dies_changing_nothing(orch, seed, store):
    seed.issue(47, "open", "needs-triage")
    seed.fail("adapter_issue_state_labels", GH_502)
    before = snapshot(store)

    assert orch("triage", "47") == (
        1, "", "orch: gh could not read issue #47: HTTP 502: Bad Gateway\n"
    )
    assert snapshot(store) == before


def test_a_failed_relabel_dies_posting_no_comment(orch, seed):
    seed.issue(48, "open", "needs-triage")
    seed.fail("adapter_issue_relabel", GH_502)

    assert orch("triage", "48") == (
        1, "", "orch: gh could not relabel issue #48: HTTP 502: Bad Gateway\n"
    )
    assert seed.comments_of(48) == []


def test_a_triage_readback_stale_once_verifies_without_relabelling_again(orch, seed):
    seed.issue(49, "open", "needs-triage")
    seed.lag_after("adapter_issue_state_labels", 1, 1, '["OPEN",["needs-triage"]]')
    # A second relabel would fail, so a re-read that relabelled again cannot
    # pass.
    seed.fail_after("adapter_issue_relabel", 1)

    assert orch("triage", "49") == (0, "", "")
    assert seed.labels_of(49) == ["ready-for-agent"]
    assert seed.comments_of(49) == [TRIAGE_COMMENT % "ready-for-agent"]


TRIAGE_UNVERIFIED = (
    "orch: issue #50's 'ready-for-agent' label did not verify - checked twice, both failed\n"
)


@pytest.mark.parametrize(
    "seeding, message",
    [(lambda s: s.lag_after("adapter_issue_state_labels", 1, 2,
                            '["OPEN",["needs-triage","ready-for-agent"]]'),
      TRIAGE_UNVERIFIED),
     (lambda s: s.fail_after("adapter_issue_state_labels", 1, GH_502),
      "orch: gh could not read issue #50: HTTP 502: Bad Gateway\n")],
    ids=["stale-twice", "fails-twice"],
)
def test_a_relabel_that_does_not_verify_dies_leaving_it_and_posting_no_comment(
    orch, seed, seeding, message
):
    seed.issue(50, "open", "needs-triage")
    seeding(seed)

    assert orch("triage", "50") == (1, "", message)
    assert seed.labels_of(50) == ["ready-for-agent"]
    assert seed.comments_of(50) == []


@pytest.mark.parametrize(
    "stderr, reason", [(GH_502, "HTTP 502: Bad Gateway"), ("", "gh gave no reason")],
    ids=["reason", "silent"],
)
def test_a_failed_triage_comment_only_warns_the_relabel_standing(
    orch, seed, stderr, reason
):
    seed.issue(51, "open", "needs-triage")
    seed.fail("adapter_issue_comment", stderr)

    assert orch("triage", "51") == (
        0, "",
        "orch: warning: issue #51 is labelled ready-for-agent, but gh could not post"
        " the triage comment on it: %s\n" % reason,
    )
    assert seed.labels_of(51) == ["ready-for-agent"]
    assert seed.comments_of(51) == []


def test_triage_under_renamed_labels_moves_to_the_repos_names(orch, seed):
    orch.labels_doc(*RENAMED)
    seed.issue(53, "open", "triage me", "needs-triage")

    assert orch("triage", "53") == (0, "", "")
    assert seed.labels_of(53) == ["needs-triage", "agent go"]
    assert seed.comments_of(53) == [TRIAGE_COMMENT % "agent go"]


@pytest.mark.parametrize(
    "labels, answer",
    [(["nope"], (2, "nope\n", "")), (["human go", "review:major"], (2, "human go\n", "")),
     (["agent go"], (0, "", ""))],
    ids=["wontfix", "human-finding", "ready"],
)
def test_renamed_held_and_ready_labels_are_read_by_the_repos_names(
    orch, seed, store, labels, answer
):
    orch.labels_doc(*RENAMED)
    seed.issue(54, "open", *labels)
    before = snapshot(store)

    assert orch("triage", "54") == answer
    assert snapshot(store) == before


def test_a_finding_under_the_renamed_needs_triage_is_refused(orch, seed):
    orch.labels_doc(*RENAMED)
    seed.issue(67, "open", "triage me", "review:major")

    code, out, err = orch("triage", "67", "--override")

    assert (code, out) == (1, "")
    assert err.startswith("orch: issue #67 is a filed finding (review:major) not yet triaged")


@pytest.mark.parametrize(
    "args",
    [["abc"], ["40", "--check", "--override"]],
    ids=["not-a-number", "check-override"],
)
def test_triage_usage_errors_write_nothing(orch, seed, store, args):
    seed.issue(40, "open", "needs-triage")
    before = snapshot(store)

    assert orch("triage", *args) == (
        1, "", "orch: usage: orch.sh issue triage <n> [--override | --check]\n"
    )
    assert snapshot(store) == before


# --- triage --check ---------------------------------------------------------


@pytest.mark.parametrize(
    "labels, said",
    [(["ready-for-agent", "bug"], "ready"),
     (["needs-triage", "bug"], "movable"),
     ([], "movable"),
     (["wontfix"], "wontfix"),
     (["ready-for-human", "wontfix"], "wontfix"),
     (["Ready-For-Agent", "wontfix"], "ready")],
    ids=["ready", "needs-triage", "unlabelled", "wontfix", "both-held", "mixed-case-ready-beside-held"],
)
def test_check_agrees_with_the_write_and_writes_nothing(orch, seed, store, labels, said):
    seed.issue(70, "open", *labels)
    before = snapshot(store)

    assert orch("triage", "70", "--check") == (0, said + "\n", "")
    assert snapshot(store) == before

    code, out, _ = orch("triage", "70")
    if said == "ready":
        assert (code, snapshot(store)) == (0, before)
    elif said == "movable":
        assert (code, label_listed(seed.labels_of(70), "ready-for-agent")) == (0, True)
    else:
        assert (code, out, snapshot(store)) == (2, said + "\n", before)


@pytest.mark.parametrize(
    "labels, said",
    [(["agent go"], "ready"), (["human go", "nope"], "nope"), (["human go"], "human go"),
     (["triage me", "ready-for-agent"], "movable")],
    ids=["ready", "held-wontfix", "held-human", "upstream-name"],
)
def test_check_reads_the_repos_renamed_labels(orch, seed, labels, said):
    orch.labels_doc(*RENAMED)
    seed.issue(89, "open", *labels)

    assert orch("triage", "89", "--check") == (0, said + "\n", "")


@pytest.mark.parametrize(
    "state, labels, seeding, message",
    [("closed", ["needs-triage"], None,
      "orch: issue #78 is not open - only an open issue is triaged to 'ready-for-agent'"),
     ("open", ["needs-triage", "review:major"], None,
      "orch: issue #78 is a filed finding (review:major) not yet triaged - triage it with"
      " /orchestrator:finding-triage (or the orch-finding-triage skill)"),
     ("open", ["needs-triage"], lambda s: s.fail("adapter_issue_state_labels", GH_502),
      "orch: gh could not read issue #78: HTTP 502: Bad Gateway")],
    ids=["closed", "filed-finding", "failed-read"],
)
def test_check_dies_where_the_write_would_writing_nothing(
    orch, seed, store, state, labels, seeding, message
):
    seed.issue(78, state, *labels)
    if seeding:
        seeding(seed)
    before = snapshot(store)

    assert orch("triage", "78", "--check") == (1, "", message + "\n")
    assert snapshot(store) == before


# --- close ------------------------------------------------------------------

CLOSE_USAGE = (
    "usage: orch.sh issue close <n> (--completed | --duplicate-of <m>) --comment-file <file>"
)


@pytest.fixture
def close_comment(tmp_path):
    path = tmp_path / "close.md"
    path.write_text("Done by #854: all three findings fixed.\n\n")
    return path


def test_close_completed_closes_with_the_file_as_its_comment(orch, seed, close_comment):
    seed.issue(80, "open", "ready-for-agent", "bug")

    assert orch("close", "80", "--completed", "--comment-file", str(close_comment)) == (0, "", "")
    assert (seed.state_of(80), seed.reason_of(80)) == ("CLOSED", "completed")
    assert seed.comments_of(80) == ["Done by #854: all three findings fixed."]
    assert seed.labels_of(80) == ["ready-for-agent", "bug"]


def test_close_duplicate_of_closes_as_a_duplicate_of_the_other(orch, seed, close_comment):
    seed.issue(81, "open")
    seed.issue(82, "open")

    assert orch("close", "81", "--duplicate-of", "82", "--comment-file", str(close_comment)) == (
        0, "", ""
    )
    assert (seed.state_of(81), seed.reason_of(81), seed.duplicate_of(81)) == (
        "CLOSED", "duplicate", 82
    )
    assert seed.comments_of(81) == ["Done by #854: all three findings fixed."]
    assert seed.state_of(82) == "OPEN"


@pytest.mark.parametrize(
    "args, message",
    [(["8x3", "--completed", "--comment-file", "{c}"],
      "issue must be a plain issue number, got: 8x3 (%s)" % CLOSE_USAGE),
     (["83", "--duplicate-of", "83", "--comment-file", "{c}"],
      "issue #83 cannot be a duplicate of itself"),
     (["83", "--completed", "--duplicate-of", "82", "--comment-file", "{c}"],
      "give one of --completed or --duplicate-of, not both (%s)" % CLOSE_USAGE),
     (["83", "--completed", "--comment-file", "/nonexistent/comment.md"],
      "comment file not found: /nonexistent/comment.md"),
     (["83", "--completed", "--comment-file", "{blank}"], "comment file is empty: {blank}")],
    ids=["not-a-number", "duplicate-of-itself", "both", "comment-file-missing",
         "comment-file-blank"],
)
def test_close_refuses_bad_input_closing_nothing(
    orch, seed, store, tmp_path, close_comment, args, message
):
    blank = tmp_path / "blank.md"
    blank.write_text(" \t\n\n")
    paths = {"c": close_comment, "blank": blank}
    seed.issue(82, "open")
    seed.issue(83, "open")
    before = snapshot(store)

    assert orch("close", *(a.format(**paths) for a in args)) == (
        1, "", "orch: " + message.format(**paths) + "\n"
    )
    assert snapshot(store) == before


def test_close_sends_leading_spaces_and_drops_only_the_trailing_newlines(orch, seed, tmp_path):
    comment = tmp_path / "indented.md"
    comment.write_text("  Done by #854.\n\n")
    seed.issue(84, "open")

    assert orch("close", "84", "--completed", "--comment-file", str(comment)) == (0, "", "")
    assert (seed.state_of(84), seed.comments_of(84)) == ("CLOSED", ["  Done by #854."])


@pytest.mark.parametrize(
    "args, message",
    [(["--completed"], "orch: gh could not close issue #83: HTTP 502: Bad Gateway"),
     (["--duplicate-of", "82"],
      "orch: gh could not close issue #83: HTTP 502: Bad Gateway"
      " - --duplicate-of needs gh 2.102 or newer")],
    ids=["completed", "duplicate"],
)
def test_a_failed_close_dies_with_ghs_first_line_leaving_the_issue_open(
    orch, seed, close_comment, args, message
):
    seed.issue(83, "open")
    seed.fail("adapter_issue_close", GH_502)

    assert orch("close", "83", *args, "--comment-file", str(close_comment)) == (
        1, "", message + "\n"
    )
    assert seed.state_of(83) == "OPEN"
    assert seed.comments_of(83) == []


# --- block and unblock ------------------------------------------------------


def issues(seed, *numbers):
    """Open issues, no link between them."""
    for n in numbers:
        seed.issue(n, "open")


class BlockerReads(FakeGh):
    """The gh fake, keeping each issue whose blockers it is asked for, in
    order, in <read>."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.read = []

    def issue_blockers(self, n):
        self.read.append(n)
        return super().issue_blockers(n)


def test_block_marks_the_issue_as_blocked_by_each_issue_named(orch, seed):
    issues(seed, 5, 7, 8)

    assert orch("block", "5", "--by", "8,7,8") == (0, "", "")
    assert seed.blockers_of(5) == [7, 8]


@pytest.mark.parametrize("argv, message", [
    (("5",), "usage: orch.sh issue block <n> --by N,N,..."),
    (("--by", "7"), "usage: orch.sh issue block <n> --by N,N,..."),
    (("5", "--by"), "usage: orch.sh issue block <n> --by N,N,..."),
    (("5", "--by", "7", "--by", "8"), "usage: orch.sh issue block <n> --by N,N,..."),
    (("5", "8", "--by", "7"), "usage: orch.sh issue block <n> --by N,N,..."),
    (("#5", "--by", "7"), "issue must be a plain issue number, got: #5"
                          " (usage: orch.sh issue block <n> --by N,N,...)"),
    (("5", "--by", ""), "--by must be plain issue numbers, got nothing"),
    (("5", "--by", "7,o/r#8"), "--by must be plain issue numbers, got: 7,o/r#8"),
    (("5", "--by", "5,7"), "issue #5 cannot be blocked by itself"),
])
def test_a_block_malformed_or_on_itself_is_refused_before_any_read(orch, seed, argv, message):
    issues(seed, 5, 7, 8)
    seed.fail("adapter_issue_state")

    assert orch("block", *argv) == (1, "", "orch: %s\n" % message)
    assert seed.blockers_of(5) == []


TICKET_REFUSED = ("issue #6 is a ticket of #5's breakdown - use orch.sh ticket block or ticket"
                  " unblock for a blocker in the same breakdown; for any other, #5 is the issue"
                  " to block")


@pytest.mark.parametrize("n, by, message", [
    ("6", "7", TICKET_REFUSED),
    ("9", "7", "issue #9 is closed - its blockers can no longer change anything"),
    ("50", "7", "#50 is a pull request, not an issue"),
    ("5", "7,50", "#50 is a pull request, not an issue"),
    ("5", "7,404", "gh could not read issue #404: GraphQL: Could not resolve to an issue or pull"
                   " request with the number of 404. (repository.issue)"),
])
@pytest.mark.parametrize("op", ["block", "unblock"])
def test_a_ticket_a_closed_issue_and_a_blocker_that_is_no_issue_are_refused_writing_nothing(
        orch, seed, store, op, n, by, message):
    issues(seed, 5, 6, 7)
    seed.issue(9, "closed")
    seed.sub_issue(5, 6)
    seed.pr(50, "open", "topic", "main")
    before = snapshot(store)

    assert orch(op, n, "--by", by) == (1, "", "orch: %s\n" % message)
    assert snapshot(store) == before


def test_a_ticket_and_a_closed_issue_may_be_the_blocker(orch, seed):
    issues(seed, 4, 5, 6)
    seed.sub_issue(4, 6)
    seed.issue(9, "closed")

    assert orch("block", "5", "--by", "6,9") == (0, "", "")
    assert seed.blockers_of(5) == [6, 9]


def test_unblock_removes_each_link_named_and_leaves_the_rest(orch, seed):
    issues(seed, 5, 7, 8, 9)
    seed.blocked_by(5, 7, 8, 9)

    assert orch("unblock", "5", "--by", "9,7") == (0, "", "")
    assert seed.blockers_of(5) == [8]


@pytest.mark.parametrize("links, n, by, chain", [
    ({7: [6]}, "6", "7", "#6 waits for #7, which waits for #6"),
    ({7: [8], 8: [9], 9: [6]}, "6", "7",
     "#6 waits for #7, which waits for #8, which waits for #9, which waits for #6"),
    ({8: [6]}, "6", "7,8", "#6 waits for #8, which waits for #6"),
    # A loop GitHub already holds is still one.
    ({6: [7], 7: [6]}, "6", "7", "#6 waits for #7, which waits for #6"),
], ids=["direct", "chain", "second-of-two", "already-there"])
def test_block_refuses_a_loop_naming_its_chain_and_writing_nothing(
        orch, seed, store, links, n, by, chain):
    issues(seed, 6, 7, 8, 9)
    for blocked, blockers in links.items():
        seed.blocked_by(blocked, *blockers)
    before = snapshot(store)

    assert orch("block", n, "--by", by) == (
        1, "", "orch: these issues would wait for each other: %s\n" % chain)
    assert snapshot(store) == before


@pytest.mark.parametrize("closed", [7, 8], ids=["the-blocker", "further-along"])
def test_a_chain_broken_by_a_closed_issue_is_no_loop(orch, seed, closed):
    issues(seed, 6, 7, 8)
    seed.blocked_by(7, 8)
    seed.blocked_by(8, 6)
    seed.issue(closed, "closed")

    assert orch("block", "6", "--by", "7") == (0, "", "")
    assert seed.blockers_of(6) == [7]


def test_the_loop_walk_reads_each_issue_once_and_no_blocker_of_another_repository(
        seed, tmp_path):
    issues(seed, 6, 7, 8, 9)
    # #9 is reached through both, waits for #7 again, and for a foreign #6.
    seed.blocked_by(7, 9)
    seed.blocked_by(8, 9)
    seed.blocked_by(9, 7)
    seed.foreign_blocker(9, "other-owner/other-repo", 6)
    seed.foreign_blocker(6, "other-owner/other-repo", 12)
    gh = BlockerReads(seed.store, {}, sleep=lambda _: None)

    assert orch_issue(seed, "block", "6", "--by", "7,8", gh=gh, git=checkout(tmp_path)) == 0
    assert seed.blockers_of(6) == [7, 8]
    assert sorted(n for n in gh.read if n != 6) == [7, 8, 9]


@pytest.mark.parametrize("op, before, write, after", [
    ("block", [7, 8], "adapter_blocker_add", [7, 8]),
    ("unblock", [9], "adapter_blocker_remove", [9]),
])
def test_a_link_already_there_or_already_gone_is_a_success_writing_nothing(
        orch, seed, op, before, write, after):
    issues(seed, 5, 7, 8, 9)
    seed.blocked_by(5, *before)
    seed.fail(write)

    assert orch(op, "5", "--by", "7,8") == (0, "", "")
    assert seed.blockers_of(5) == after


@pytest.mark.parametrize("op", ["block", "unblock"])
def test_a_blocker_of_another_repository_on_the_issue_is_left_alone(orch, seed, op):
    issues(seed, 5, 7)
    seed.foreign_blocker(5, "other-owner/other-repo", 7)

    assert orch(op, "5", "--by", "7") == (0, "", "")
    assert seed.blockers_of(5) == ([7] if op == "block" else [])


@pytest.mark.parametrize("op, before, write, link, partway, done", [
    ("block", [], "adapter_blocker_add", "mark issue #5 as blocked by #8", [7], [7, 8, 9]),
    ("unblock", [7, 8, 9], "adapter_blocker_remove", "remove issue #5's blocker #8", [8, 9], []),
])
def test_a_write_failing_partway_names_its_link_and_a_second_run_completes_the_rest(
        orch, seed, op, before, write, link, partway, done):
    issues(seed, 5, 7, 8, 9)
    seed.blocked_by(5, *before)
    seed.fail_after(write, 1, GH_502)

    assert orch(op, "5", "--by", "7,8,9") == (
        1, "", "orch: gh could not %s: HTTP 502: Bad Gateway\n" % link)
    assert seed.blockers_of(5) == partway

    seed.unfail()
    assert orch(op, "5", "--by", "7,8,9") == (0, "", "")
    assert seed.blockers_of(5) == done


@pytest.mark.parametrize("op, operation, reads, what", [
    ("block", "adapter_issue_state", 0, "read issue #5"),
    ("block", "adapter_issue_state_keeping_id", 1, "read issue #8"),
    ("block", "adapter_issue_parent", 0, "read issue #5's parent"),
    ("block", "adapter_issue_blockers", 0, "read the blockers of issue #7"),
    ("block", "adapter_issue_blockers", 1, "read the blockers of issue #8"),
    ("block", "adapter_issue_blockers", 2, "read the blockers of issue #5"),
    ("unblock", "adapter_issue_state", 0, "read issue #5"),
    ("unblock", "adapter_issue_state_keeping_id", 1, "read issue #8"),
    ("unblock", "adapter_issue_parent", 0, "read issue #5's parent"),
    ("unblock", "adapter_issue_blockers", 0, "read the blockers of issue #5"),
])
def test_a_failed_read_before_the_writes_dies_naming_it_with_nothing_written(
        orch, seed, op, operation, reads, what):
    issues(seed, 5, 7, 8)
    before = [] if op == "block" else [7, 8]
    seed.blocked_by(5, *before)
    seed.fail_after(operation, reads, GH_502)

    assert orch(op, "5", "--by", "7,8") == (
        1, "", "orch: gh could not %s: HTTP 502: Bad Gateway\n" % what)
    assert seed.blockers_of(5) == before


@pytest.mark.parametrize("op, before, after", [("block", [], [7, 8]), ("unblock", [7, 8], [])])
def test_each_blocker_named_is_read_once_for_its_state_and_its_id(orch, seed, op, before, after):
    issues(seed, 5, 7, 8)
    seed.blocked_by(5, *before)
    # The issue being blocked takes the one state read, #7 and #8 one read each.
    seed.fail_after("adapter_issue_state", 1)
    seed.fail_after("adapter_issue_state_keeping_id", 2)
    seed.fail("adapter_issue_api_id")

    assert orch(op, "5", "--by", "7,8") == (0, "", "")
    assert seed.blockers_of(5) == after


# An op, #5's blockers before it and after it, how many blocker reads come
# before its read-back, and what a read-back that is behind still answers.
READ_BACKS = pytest.mark.parametrize("op, before, after, reads, stale", [
    ("block", [], [7], 2, None),
    ("unblock", [7], [], 1, issue_blocker_line(7, "OPEN")),
], ids=["block", "unblock"])


@READ_BACKS
def test_links_that_read_back_wrong_once_and_then_right_are_a_success(
        orch, seed, op, before, after, reads, stale):
    issues(seed, 5, 7)
    seed.blocked_by(5, *before)
    seed.lag_after("adapter_issue_blockers", reads, 1, stale)

    assert orch(op, "5", "--by", "7") == (0, "", "")
    assert seed.blockers_of(5) == after


@READ_BACKS
def test_links_that_read_back_wrong_twice_are_an_error_saying_so(
        orch, seed, op, before, after, reads, stale):
    issues(seed, 5, 7)
    seed.blocked_by(5, *before)
    seed.lag_after("adapter_issue_blockers", reads, 2, stale)

    assert orch(op, "5", "--by", "7") == (
        1, "", "orch: issue #5's blockers did not verify - checked twice, both failed\n")
    assert seed.blockers_of(5) == after


@pytest.mark.parametrize("failures, answer", [
    (1, (0, "", "")),
    (2, (1, "", "orch: gh could not read the blockers of issue #5: HTTP 502: Bad Gateway\n")),
])
def test_a_read_back_that_fails_is_retried_once(orch, seed, failures, answer):
    issues(seed, 5, 7)
    seed.fail_times_after("adapter_issue_blockers", 2, failures, GH_502)

    assert orch("block", "5", "--by", "7") == answer
    assert seed.blockers_of(5) == [7]
