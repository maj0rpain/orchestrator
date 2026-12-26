"""The autopilot noun's question, reply and re-entry verbs - `questions`,
`reply`, `resume`, `ask`, `answer` and `reenter` - run in-process through
autopilot.run in a FakeGit checkout under tmp_path - or, for a handed
checkout read from another repository's directory, a real one - against the
gh fake on a tmp_path store: their output, comments, labels, claims, messages and exit
codes. Ported from the bash autopilot sections that held them - autopilot
ask and answer, autopilot reenter, autopilot questions, reply and resume,
the phase argument, answer on a truncated state.json, the label casing,
answer with no repo, and the session ops' issue read - save those with no bash
original: the cases of orch.autopilot's departures from bash, among them no
comments read for an issue its labels rule out, a merge-queue or CI stop listed,
and a reply file of whitespace alone or one that does not decode; and cases the
Python suite added, among them `ask` for a checkout handed from another
repository's directory."""
from __future__ import annotations

import pytest

from conftest import (AUTOPILOT, CLAUDE, GH_502, flow_state, git_repo, hold_flow, marker_of,
                      move_elsewhere, orch_autopilot, read_only, run_git, snapshot)
from orch import autopilot
from orch.cli import run_context
from orch.git import Git
from orch.markdown import unfenced_lines
from orch.repo import REPO_REMEDY
from test_autopilot import ORIGIN, checkout

QUESTION = "1. Keep it? Recommended: yes\n\nReply like `1: A`.\n"
REPLY_FORMAT = ("Reply in one comment like `1: A, 2: recommended, 3: <free text>`"
                " (`all: recommended` accepts everything).\n")


# A text a session wrote that leaves a code fence open.
OPEN_FENCE = "Before it:\n\n~~~~sh\nmake\n"


def text_file(tmp_path, name, text):
    """<text> written to tmp_path/<name>: its path, a str."""
    path = tmp_path / name
    path.write_text(text)
    return str(path)


def bytes_file(tmp_path, name, data):
    """<data> written to tmp_path/<name> as raw bytes: its path, a str."""
    path = tmp_path / name
    path.write_bytes(data)
    return str(path)


def shown_as_text(comment):
    """The lines of <comment> GitHub shows as text, outside every fence, the
    blank ones left out."""
    return [line for _, line in unfenced_lines(comment.split("\n")) if line]


def held(seed, n, *labels):
    """Issue #n open, carrying <labels>, its claim held."""
    seed.issue(n, "open", *labels)
    seed.claim(n)


def run_ap(seed, root, env, *argv):
    return orch_autopilot(seed, checkout(root), env, *argv)


# --- ask ------------------------------------------------------------------------


@pytest.fixture
def asking(root, seed):
    """The flow's issue #7 at orch:spec, its session running under its
    claim; the flow state records it."""
    flow_state(root, "spec", 7)
    held(seed, 7, "ready-for-agent", "orch:spec", "orch:running")


def test_ask_posts_the_marked_question_to_the_handle_adds_needs_human_and_releases(
        root, seed, capsys, tmp_path, asking):
    q = text_file(tmp_path, "q.md", QUESTION)

    assert (run_ap(seed, root, AUTOPILOT, "ask", "spec", q), capsys.readouterr()) == (0, ("", ""))
    assert seed.comments_of(7) == [
        "<!-- orch:question spec -->\n@o\n\n" + QUESTION + "\n" + REPLY_FORMAT]
    assert sorted(seed.labels_of(7)) == ["needs-human", "orch:spec", "ready-for-agent"]
    assert seed.claim_held(7) is False


def test_ask_shows_the_reply_format_as_text_after_a_question_leaving_a_fence_open(
        root, seed, tmp_path, asking):
    assert run_ap(seed, root, AUTOPILOT, "ask", "spec",
                  text_file(tmp_path, "q.md", OPEN_FENCE)) == 0
    [comment] = seed.comments_of(7)
    assert shown_as_text(comment) == [
        marker_of("question", "spec"), "@o", "Before it:", REPLY_FORMAT.rstrip("\n")]


def test_ask_mentions_the_handle_setting_when_one_is_set(root, seed, tmp_path, asking):
    git = checkout(root, local={"orchestrator.autopilot.handle": "maintainer"})

    assert orch_autopilot(seed, git, AUTOPILOT, "ask", "spec",
                          text_file(tmp_path, "q.md", "Q\n")) == 0
    assert seed.comments_of(7)[0].split("\n")[1] == "@maintainer"


def test_ask_from_another_directory_reads_the_handed_checkout_s_handle_and_repo(
        root, seed, tmp_path, monkeypatch, asking):
    # The process's repository has no origin and no handle set, so no repo to
    # post on and no handle to mention.
    git_repo(root, ORIGIN)
    run_git(root, "config", "orchestrator.autopilot.handle", "maintainer")
    q = text_file(tmp_path, "q.md", "Q\n")
    move_elsewhere(tmp_path, monkeypatch)

    env = dict(AUTOPILOT, ORCH_GH_FAKE_STORE=str(seed.store))

    assert autopilot.run(["ask", "spec", q], run_context(Git(), env, str(root))) == 0
    assert seed.comments_of(7)[0].split("\n")[1] == "@maintainer"


def test_ask_failing_partway_dies_naming_the_writes_that_landed_the_claim_held(
        root, seed, capsys, tmp_path, asking):
    seed.fail("adapter_issue_relabel", "HTTP 500")

    assert (run_ap(seed, root, AUTOPILOT, "ask", "spec", text_file(tmp_path, "q.md", "Q\n")),
            capsys.readouterr()) == (1, ("", "orch: could not add needs-human on issue #7:"
                                             " HTTP 500 - writes that landed: posted the spec"
                                             " question comment; the claim stays held\n"))
    assert seed.claim_held(7) is True


@pytest.mark.parametrize("op, phase, refusal", [
    ("ask", "bogus", "not a flow phase: bogus (want spec|implement|review|done)"),
    ("ask", "done", "a done flow asks no question"),
    ("answer", "bogus", "not a flow phase: bogus (want spec|implement|review|done)"),
], ids=["ask-unknown", "ask-done", "answer-unknown"])
def test_a_phase_no_question_is_asked_in_is_refused_before_any_read(
        root, seed, store, capsys, tmp_path, asking, op, phase, refusal):
    before = snapshot(store)

    assert (run_ap(seed, root, CLAUDE, op, phase, text_file(tmp_path, "f.md", "Q\n")),
            capsys.readouterr()) == ({"ask": 1, "answer": 2}[op], ("", "orch: %s\n" % refusal))
    assert snapshot(store) == before


def test_ask_with_a_missing_question_file_is_refused(root, seed, capsys, tmp_path, asking):
    missing = str(tmp_path / "none.md")

    assert (run_ap(seed, root, AUTOPILOT, "ask", "spec", missing), capsys.readouterr()) == (
        1, ("", "orch: question file not found: %s\n" % missing))


def test_reenter_with_a_missing_re_entry_file_is_refused(root, seed, capsys, tmp_path, reviewed):
    missing = str(tmp_path / "none.md")

    assert (run_ap(seed, root, AUTOPILOT, "reenter", "review", missing), capsys.readouterr()) == (
        1, ("", "orch: re-entry file not found: %s\n" % missing))


def test_ask_posts_the_question_file_with_its_nul_bytes_dropped(root, seed, tmp_path, asking):
    q = bytes_file(tmp_path, "q.md", b"Keep\0 it?\0\n")

    assert run_ap(seed, root, AUTOPILOT, "ask", "spec", q) == 0
    assert seed.comments_of(7) == [
        "<!-- orch:question spec -->\n@o\n\nKeep it?\n\n" + REPLY_FORMAT]


# --- answer ---------------------------------------------------------------------


@pytest.fixture
def asked(root, seed, tmp_path, asking):
    """Issue #7 asked the spec question QUESTION: the answer file's path,
    holding `old answer`."""
    assert run_ap(seed, root, AUTOPILOT, "ask", "spec", text_file(tmp_path, "q.md", QUESTION)) == 0
    return text_file(tmp_path, "ans.md", "old answer\n")


def test_answer_with_no_reply_exits_1_leaving_the_answer_file(root, seed, capsys, asked):
    assert (run_ap(seed, root, CLAUDE, "answer", "spec", asked), capsys.readouterr()) == (
        1, ("", "orch: no reply to the spec question on issue #7 yet\n"))
    assert open(asked).read() == "old answer\n"


def test_answer_writes_the_question_then_each_later_comment_after_a_rule(
        root, seed, capsys, asked):
    seed.comment(7, "o", "2026-01-02T00:00:00Z", "1: A")
    seed.comment(7, "o", "2026-01-03T00:00:00Z", "thanks")

    assert (run_ap(seed, root, CLAUDE, "answer", "spec", asked), capsys.readouterr()) == (
        0, ("", ""))
    assert open(asked).read() == (
        "@o\n\n" + QUESTION + "\n" + REPLY_FORMAT + "\n---\n1: A\n---\nthanks\n")


def test_answer_into_a_read_only_directory_exits_2_leaving_the_file(
        root, seed, capsys, tmp_path, asked):
    seed.comment(7, "o", "2026-01-02T00:00:00Z", "1: A")
    directory = tmp_path / "ro"
    directory.mkdir()
    kept = text_file(directory, "ans.md", "keep\n")
    with read_only(directory):
        assert (run_ap(seed, root, CLAUDE, "answer", "spec", kept), capsys.readouterr()) == (
            2, ("", "orch: could not write %s\n" % kept))
        assert open(kept).read() == "keep\n"


def test_answer_for_a_phase_never_asked_exits_2_never_no_reply_s_1(
        root, seed, capsys, asked):
    assert (run_ap(seed, root, CLAUDE, "answer", "implement", asked), capsys.readouterr()) == (
        2, ("", "orch: issue #7 has no implement question comment\n"))
    assert open(asked).read() == "old answer\n"


def test_a_comments_read_that_fails_exits_2_never_no_reply_s_1(root, seed, capsys, asked):
    seed.fail("adapter_issue_comments", "HTTP 500")

    assert (run_ap(seed, root, CLAUDE, "answer", "spec", asked), capsys.readouterr()) == (
        2, ("", "orch: gh could not read the comments of issue #7: HTTP 500\n"))


@pytest.fixture
def reviewed(root, seed):
    """Issue #80 at orch:review under its claim, the flow's issue."""
    flow_state(root, "review", 80)
    held(seed, 80, "orch:review", "orch:running")


@pytest.mark.parametrize("comments, code", [
    ((("question", "q"), ("reentry", "r")), 1),
    ((("reentry", "r"),), 1),
    ((("reentry", "r"), ("question", "q"), (None, "1: A")), 0),
    ((("question", "q"), ("reentry", "r"), (None, "1: A")), 1),
], ids=["re-entry after the question", "re-entry and no question", "question after the re-entry",
        "a reply after the re-entry"])
def test_answer_after_an_automatic_re_entry_exits_1_writing_nothing(
        root, seed, capsys, tmp_path, reviewed, comments, code):
    for day, (kind, text) in enumerate(comments, 1):
        body = marker_of(kind, "review") + "\n" + text if kind else text
        seed.comment(80, "o", "2026-01-0%dT00:00:00Z" % day, body)
    ans = text_file(tmp_path, "ans.md", "keep\n")

    assert run_ap(seed, root, CLAUDE, "answer", "review", ans) == code
    err = capsys.readouterr().err
    if code:
        assert err == ("orch: issue #80 was re-entered automatically in review - no reply to"
                       " read\n")
        assert open(ans).read() == "keep\n"


# --- answer with no repo ------------------------------------------------------------


def no_repo(root):
    return checkout(root, origin=None)


def test_answer_with_no_repo_exits_2_with_the_remedy_alone_calling_no_gh(
        root, seed, capsys, tmp_path):
    flow_state(root, "spec", 7)
    ans = text_file(tmp_path, "ans.md", "old answer\n")

    assert (orch_autopilot(seed, no_repo(root), CLAUDE, "answer", "spec", ans),
            capsys.readouterr()) == (
        2, ("", "orch: %s\n" % REPO_REMEDY))
    assert (seed.comment_reads(), open(ans).read()) == (0, "old answer\n")


# --- the session ops' issue read --------------------------------------------------


@pytest.mark.parametrize("argv, code", [
    (("ask", "spec"), 1),
    (("answer", "spec"), 2),
    (("reenter", "review"), 1),
])
def test_a_session_op_with_no_issue_recorded_refuses_making_no_gh_call(
        root, seed, store, capsys, tmp_path, argv, code):
    hold_flow(root, slug="x", phase="spec", issue=None)
    seed.issue(7, "open", "orch:spec")
    before = snapshot(store)

    assert (run_ap(seed, root, AUTOPILOT, *argv, text_file(tmp_path, "f.md", "text\n")),
            capsys.readouterr()) == (code, ("", "orch: no issue recorded in state - the spec"
                                                " phase must publish one first\n"))
    assert (snapshot(store), seed.comment_reads()) == (before, 0)


def test_answer_and_reenter_each_read_the_issue_s_comments_once(
        root, seed, tmp_path, reviewed):
    seed.comment(80, "o", "2026-01-01T00:00:00Z", marker_of("question", "review") + "\nq")
    seed.comment(80, "o", "2026-01-02T00:00:00Z", "1: A")

    assert run_ap(seed, root, CLAUDE, "answer", "review", text_file(tmp_path, "a.md", "")) == 0
    assert seed.comment_reads() == 1
    assert run_ap(seed, root, AUTOPILOT, "reenter", "review",
                  text_file(tmp_path, "r.md", "again\n")) == 0
    assert seed.comment_reads() == 2


# --- reenter --------------------------------------------------------------------

RE_TEXT = "Stop: final iteration not clean. Filed #99.\n"


def reenter(seed, root, tmp_path, phase="review", text=RE_TEXT):
    return run_ap(seed, root, AUTOPILOT, "reenter", phase, text_file(tmp_path, "re.md", text))


def newest_comment(seed, n):
    return seed.comments_of(n)[-1]


def test_reenter_posts_the_marked_re_entry_comment_and_releases_the_claim(
        root, seed, capsys, tmp_path, reviewed):
    assert (reenter(seed, root, tmp_path), capsys.readouterr()) == (0, ("", ""))
    assert seed.comments_of(80) == [
        "<!-- orch:reentry review -->\n" + RE_TEXT + "\n\nThe watcher starts another review"
        " loop.\n"]
    assert (seed.labels_of(80), seed.claim_held(80)) == (["orch:review"], False)


def test_reenter_shows_its_own_line_as_text_after_a_text_leaving_a_fence_open(
        root, seed, tmp_path, reviewed):
    assert reenter(seed, root, tmp_path, text=OPEN_FENCE) == 0
    assert shown_as_text(newest_comment(seed, 80)) == [
        marker_of("reentry", "review"), "Before it:", "The watcher starts another review loop."]


def test_with_one_earlier_re_entry_it_re_enters_again(root, seed, tmp_path, reviewed):
    seed.comment(80, "o", "2026-01-01T00:00:00Z", marker_of("reentry", "review") + "\nfirst")

    assert reenter(seed, root, tmp_path) == 0
    assert newest_comment(seed, 80).startswith("<!-- orch:reentry review -->\n")
    assert seed.labels_of(80) == ["orch:review"]


def test_with_two_earlier_re_entries_it_asks_instead(root, seed, tmp_path, reviewed):
    seed.comment(80, "o", "2026-01-01T00:00:00Z", marker_of("reentry", "review") + "\nfirst")
    seed.comment(80, "o", "2026-01-02T00:00:00Z", marker_of("limited", "review") + "\nwait")
    seed.comment(80, "o", "2026-01-03T00:00:00Z", marker_of("reentry", "review") + "\nsecond")

    assert reenter(seed, root, tmp_path) == 0
    assert newest_comment(seed, 80) == (
        "<!-- orch:question review -->\n@o\n\n" + RE_TEXT + "\n\nThis follows two automatic"
        " re-entries of the review loop, so it asks instead of starting another.\n\n"
        + REPLY_FORMAT)
    assert (sorted(seed.labels_of(80)), seed.claim_held(80)) == (
        ["needs-human", "orch:review"], False)


def test_the_question_a_re_entry_turns_into_shows_its_own_lines_as_text_after_an_open_fence(
        root, seed, tmp_path, reviewed):
    seed.comment(80, "o", "2026-01-01T00:00:00Z", marker_of("reentry", "review") + "\nfirst")
    seed.comment(80, "o", "2026-01-02T00:00:00Z", marker_of("reentry", "review") + "\nsecond")

    assert reenter(seed, root, tmp_path, text=OPEN_FENCE) == 0
    assert shown_as_text(newest_comment(seed, 80)) == [
        marker_of("question", "review"), "@o", "Before it:",
        "This follows two automatic re-entries of the review loop, so it asks instead of starting"
        " another.", REPLY_FORMAT.rstrip("\n")]


@pytest.mark.parametrize("association, opening", [
    ("OWNER", "<!-- orch:reentry review -->"),
    ("NONE", "<!-- orch:question review -->"),
], ids=["a trusted reply ends the count", "an untrusted reply does not"])
def test_the_re_entry_count_reads_only_trusted_comments(
        root, seed, tmp_path, reviewed, association, opening):
    seed.comment(80, "o", "2026-01-01T00:00:00Z", marker_of("reentry", "review") + "\na")
    seed.comment(80, "o", "2026-01-02T00:00:00Z", marker_of("reentry", "review") + "\nb")
    seed.comment(80, "someone", "2026-01-03T00:00:00Z", "a reply", association)

    assert reenter(seed, root, tmp_path) == 0
    assert newest_comment(seed, 80).split("\n")[0] == opening


def test_reenter_failing_partway_dies_naming_the_writes_that_landed_the_claim_held(
        root, seed, capsys, tmp_path, reviewed):
    seed.fail("adapter_claim_delete", "HTTP 500")

    assert (reenter(seed, root, tmp_path), capsys.readouterr()) == (
        1, ("", "orch: could not delete the claim ref on issue #80: HTTP 500 - writes that"
                " landed: posted the review re-entry comment, removed orch:running; the claim"
                " stays held\n"))
    assert seed.claim_held(80) is True


def test_a_phase_other_than_review_is_refused_before_any_write(
        root, seed, store, capsys, tmp_path, reviewed):
    before = snapshot(store)

    assert (reenter(seed, root, tmp_path, "implement"), capsys.readouterr()) == (
        1, ("", "orch: only the review phase re-enters automatically, got: implement\n"))
    assert snapshot(store) == before


# --- questions ------------------------------------------------------------------


def question_of(phase):
    return marker_of("question", phase) + "\n@o\n\n1. Keep it? Recommended: yes\n"


def url_of(n, k):
    return "https://github.com/o/r/issues/%d#issuecomment-%d" % (n, k)


def test_questions_with_nothing_labelled_needs_human_says_nothing_is_pending(
        root, seed, capsys):
    assert (run_ap(seed, root, CLAUDE, "questions"), capsys.readouterr()) == (
        0, ("nothing pending: no open needs-human issue of an autopilot flow\n", ""))


def test_questions_lists_each_pending_issue_s_kind_phase_and_comment(
        root, seed, capsys):
    seed.issue(11, "open", "needs-human", "orch:spec")
    seed.comment(11, "o", "2026-01-01T00:00:00Z", question_of("spec"))
    # several earlier questions: only the newest counts, across phases
    seed.issue(12, "open", "needs-human", "orch:review")
    for day, phase in enumerate(("spec", "implement", "review"), 1):
        seed.comment(12, "o", "2026-01-0%dT00:00:00Z" % day, question_of(phase))
    seed.issue(13, "open", "needs-human", "orch:implement")
    seed.comment(13, "o", "2026-01-01T00:00:00Z", question_of("implement"))
    seed.comment(13, "h", "2026-01-02T00:00:00Z", "1: A")
    # a stop whose phase differs from the label's
    seed.issue(14, "open", "needs-human", "orch:review")
    seed.comment(14, "o", "2026-01-01T00:00:00Z", marker_of("failure", "implement") + "\nx")
    # neither comment: the earliest labelled phase
    seed.issue(15, "open", "needs-human", "orch:review", "orch:implement")
    seed.issue(16, "open", "needs-human", "orch:spec")
    seed.comment(16, "o", "2026-01-01T00:00:00Z", question_of("spec"))
    seed.comment(16, "o", "2026-01-02T00:00:00Z", marker_of("refusal", "spec") + "\nno plan")
    seed.issue(17, "open", "needs-human", "orch:spec")
    seed.comment(17, "o", "2026-01-01T00:00:00Z", marker_of("refusal", "spec") + "\nno plan")
    seed.comment(17, "o", "2026-01-09T00:00:00Z", question_of("spec"))
    # left out: no phase label, orch:done, closed, and not needs-human
    seed.issue(18, "open", "needs-human", "ready-for-agent")
    seed.issue(19, "open", "needs-human", "orch:done")
    seed.issue(20, "closed", "needs-human", "orch:spec")
    seed.issue(21, "open", "orch:spec")
    seed.comment(21, "o", "2026-01-01T00:00:00Z", question_of("spec"))
    # a question only a re-entry comment follows is still a question
    seed.issue(26, "open", "needs-human", "orch:spec")
    seed.comment(26, "o", "2026-01-01T00:00:00Z", question_of("spec"))
    seed.comment(26, "o", "2026-01-02T00:00:00Z", marker_of("reentry", "spec") + "\nagain")
    # an issue re-entered automatically, not waiting on the human
    seed.issue(83, "open", "orch:review")
    seed.comment(83, "o", "2026-01-01T00:00:00Z", marker_of("reentry", "review") + "\nr")

    assert (run_ap(seed, root, CLAUDE, "questions"), capsys.readouterr()) == (0, ("".join(
        "\t".join(row) + "\n" for row in [
            ("11", "question", "spec", url_of(11, 1)),
            ("12", "question", "review", url_of(12, 3)),
            ("13", "replied", "implement", url_of(13, 1)),
            ("14", "stop", "implement", url_of(14, 1)),
            ("15", "stop", "implement", ""),
            ("16", "stop", "spec", url_of(16, 2)),
            ("17", "question", "spec", url_of(17, 2)),
            ("26", "question", "spec", url_of(26, 1)),
        ]), ""))


@pytest.mark.parametrize("labels, stop_phase, row", [
    (("needs-human", "orch:done", "orch:sync"), "sync", "stop\tsync"),
    (("needs-human", "orch:done"), "sync", "stop\tsync"),
    (("needs-human", "orch:done", "orch:sync"), None, "stop\tsync"),
    (("needs-human", "orch:done", "orch:sync"), "review", "stop\tsync"),
    (("needs-human", "orch:done"), "merge", "stop\tmerge"),
    (("needs-human", "orch:done"), "ci", "stop\tci"),
    (("needs-human", "orch:done"), "review", None),
], ids=["a failed sync", "a sync's dropped intents", "orch:sync, no stop comment",
        "orch:sync over a done flow's old stop", "a PR the merge queue set aside",
        "a PR failing on a green base",
        "a done flow's old stop"])
def test_a_done_issue_is_listed_only_when_a_sync_the_merge_queue_or_ci_stopped_it(
        root, seed, capsys, labels, stop_phase, row):
    seed.issue(40, "open", *labels)
    if stop_phase:
        seed.comment(40, "o", "2026-01-01T00:00:00Z", marker_of("failure", stop_phase) + "\nx")

    assert run_ap(seed, root, CLAUDE, "questions") == 0
    out = capsys.readouterr().out
    if row is None:
        assert out.startswith("nothing pending")
    else:
        assert out.startswith("40\t" + row + "\t")


@pytest.mark.parametrize("break_read, message", [
    (lambda seed: seed.fail("adapter_issue_comments", GH_502),
     "orch: gh could not read the comments of issue #11: HTTP 502: Bad Gateway\n"),
    (lambda seed: seed.fail("adapter_issues_labelled_rows", "HTTP 502"),
     "orch: gh could not list the needs-human issues: HTTP 502\n"),
], ids=["a failed comments read", "a failed listing"])
def test_questions_dies_on_a_failed_read_listing_nothing(root, seed, capsys, break_read, message):
    for n in (11, 12):
        seed.issue(n, "open", "needs-human", "orch:spec")
    break_read(seed)

    assert (run_ap(seed, root, CLAUDE, "questions"), capsys.readouterr()) == (1, ("", message))


def test_questions_reads_no_comments_of_an_issue_its_labels_rule_out(root, seed, capsys):
    seed.issue(18, "open", "needs-human", "ready-for-agent")
    seed.fail("adapter_issue_comments", GH_502)

    assert (run_ap(seed, root, CLAUDE, "questions"), capsys.readouterr()) == (
        0, ("nothing pending: no open needs-human issue of an autopilot flow\n", ""))
    assert seed.comment_reads() == 0


# --- resume ---------------------------------------------------------------------


@pytest.mark.parametrize("phase_label", ["orch:spec", "orch:done"])
def test_resume_removes_only_needs_human_in_any_casing(root, seed, capsys, phase_label):
    seed.issue(30, "open", "Needs-Human", phase_label)

    assert (run_ap(seed, root, CLAUDE, "resume", "30"), capsys.readouterr()) == (0, ("", ""))
    assert seed.labels_of(30) == [phase_label]


@pytest.mark.parametrize("seeding, issue, message", [
    (lambda seed: seed.issue(30, "open", "orch:spec"), "30",
     "orch: issue #30 does not carry needs-human\n"),
    (lambda seed: seed.issue(31, "closed", "needs-human", "orch:spec"), "31",
     "orch: issue #31 is closed\n"),
    (lambda seed: None, "x", "orch: not an issue number: x\n"),
    (lambda seed: (seed.issue(32, "open", "needs-human", "orch:spec"),
                   seed.fail("adapter_issue_relabel", "HTTP 500")), "32",
     "orch: gh could not remove needs-human from issue #32: HTTP 500\n"),
    (lambda seed: (seed.issue(33, "open", "needs-human", "orch:spec"),
                   seed.fail("adapter_issue_state_labels", "HTTP 502")), "33",
     "orch: gh could not read issue #33: HTTP 502\n"),
], ids=["without the label", "closed", "not a number", "a failed write", "a failed read"])
def test_resume_refuses_with_its_message(root, seed, store, capsys, seeding, issue, message):
    seeding(seed)

    assert (run_ap(seed, root, CLAUDE, "resume", issue), capsys.readouterr()) == (
        1, ("", message))


# --- reply ----------------------------------------------------------------------

REPLY = "1: Yes, keep it\n"


@pytest.fixture
def reply_file(tmp_path):
    return text_file(tmp_path, "r.md", REPLY)


def questioned(seed, n, *labels):
    """Issue #n open, carrying <labels>, a spec question comment on it."""
    seed.issue(n, "open", *labels)
    seed.comment(n, "o", "2026-01-01T00:00:00Z", question_of("spec"))


def test_reply_posts_the_file_and_removes_needs_human(root, seed, capsys, reply_file):
    questioned(seed, 40, "Needs-Human", "orch:spec")

    assert (run_ap(seed, root, CLAUDE, "reply", "40", reply_file), capsys.readouterr()) == (
        0, ("", ""))
    assert (seed.comments_of(40)[-1], seed.labels_of(40)) == (REPLY, ["orch:spec"])


def test_reply_posts_when_only_a_re_entry_comment_follows_the_question(
        root, seed, reply_file):
    questioned(seed, 940, "needs-human", "orch:spec")
    seed.comment(940, "o", "2026-01-02T00:00:00Z", marker_of("reentry", "spec") + "\nagain")

    assert run_ap(seed, root, CLAUDE, "reply", "940", reply_file) == 0
    assert (seed.comments_of(940)[-1], seed.labels_of(940)) == (REPLY, ["orch:spec"])


def test_a_reply_whose_label_removal_fails_says_the_comment_landed(
        root, seed, capsys, reply_file):
    questioned(seed, 41, "needs-human", "orch:spec")
    seed.fail("adapter_issue_relabel", "HTTP 500")

    assert (run_ap(seed, root, CLAUDE, "reply", "41", reply_file), capsys.readouterr()) == (
        1, ("", "orch: the reply comment landed on issue #41, but needs-human could not be"
                " removed: HTTP 500\n"))
    assert seed.comments_of(41)[-1] == REPLY


def test_a_failed_reply_post_leaves_the_label(root, seed, capsys, reply_file):
    questioned(seed, 42, "needs-human", "orch:spec")
    seed.fail("adapter_issue_comment", "HTTP 500")

    assert (run_ap(seed, root, CLAUDE, "reply", "42", reply_file), capsys.readouterr()) == (
        1, ("", "orch: gh could not post the reply on issue #42: HTTP 500\n"))
    assert seed.labels_of(42) == ["needs-human", "orch:spec"]


def refusal_seeds(seed):
    seed.issue(43, "open", "orch:spec")
    seed.comment(43, "o", "2026-01-01T00:00:00Z", question_of("spec"))
    questioned(seed, 44, "needs-human", "orch:spec")
    seed.comment(44, "h", "2026-01-02T00:00:00Z", "1: A")
    seed.issue(45, "open", "needs-human", "orch:spec")
    questioned(seed, 46, "needs-human", "orch:spec")
    questioned(seed, 47, "needs-human", "orch:spec")


@pytest.mark.parametrize("issue, file, setup, message", [
    ("43", "r", None, "orch: issue #43 does not carry needs-human\n"),
    ("44", "r", None, "orch: a reply already follows the newest question on issue #44\n"),
    ("45", "r", None, "orch: issue #45 has no question comment to reply to\n"),
    # Offline: a reply-file refusal must die before any GitHub call, which would fail with another message.
    ("46", "missing", lambda seed: seed.offline(), "orch: reply file not found: {file}\n"),
    ("46", "blank", lambda seed: seed.offline(), "orch: reply file is empty: {file}\n"),
    ("46", "undecodable", lambda seed: seed.offline(),
     "orch: could not read reply file: {file}\n"),
    ("47", "r", lambda seed: seed.fail("adapter_issue_comments", "HTTP 500 comments"),
     "orch: gh could not read the comments of issue #47: HTTP 500 comments\n"),
    ("x", "r", None, "orch: not an issue number: x\n"),
], ids=["no needs-human", "already replied", "no question", "a missing file",
        "a whitespace-only file", "an undecodable file", "a failed comments read", "not a number"])
def test_reply_refusals_post_nothing_and_keep_the_label(
        root, seed, capsys, tmp_path, issue, file, setup, message):
    refusal_seeds(seed)
    path = {"r": text_file(tmp_path, "r.md", REPLY), "missing": str(tmp_path / "none.md"),
            "blank": text_file(tmp_path, "b.md", " \t\n\n"),
            "undecodable": bytes_file(tmp_path, "u.md", b"caf\xe9\n")}[file]
    if setup:
        setup(seed)
    before = seed.settled()

    assert (run_ap(seed, root, CLAUDE, "reply", issue, path), capsys.readouterr()) == (
        1, ("", message.format(file=path)))
    assert seed.settled() == before


def test_reply_posts_leading_spaces_and_trailing_newlines_as_written(root, seed, tmp_path):
    questioned(seed, 48, "needs-human", "orch:spec")
    reply = "  1: Yes, keep it\n\n"

    assert run_ap(seed, root, CLAUDE, "reply", "48", text_file(tmp_path, "r.md", reply)) == 0
    assert (seed.comments_of(48)[-1], seed.labels_of(48)) == (reply, ["orch:spec"])
