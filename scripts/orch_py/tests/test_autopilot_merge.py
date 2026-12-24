"""The autopilot noun's merge approval verbs - `merge` and
`merge-candidates` - run in-process through autopilot.run in a FakeGit
checkout under tmp_path, against the gh fake on a tmp_path store: the labels
and comments they leave, what they print, and their exit codes."""
from __future__ import annotations

import pytest

from conftest import CLAUDE, fake, marker_of
from test_autopilot_questions import run_ap

HEAD = "a" * 40
OLD_HEAD = "b" * 40
LABEL = "orch:merge"
# Three moments of one day, in order.
EARLY, NOON, LATE = ("2026-03-01T%s:00:00Z" % hour for hour in ("08", "12", "16"))


def record_text(sha):
    """The approval comment's whole text for the head <sha>."""
    return ("<!-- orch:approval %s -->\nApproved for merging at %s.\n\nThe watcher will merge"
            " this PR once it is up to date with its base branch and its checks are green."
            " Removing the `orch:merge` label withdraws the approval.\n" % (sha, sha))


def flow_pr(seed, issue, pr, *labels, head=HEAD):
    """Issue #issue open at orch:done, carrying <labels> too, and its open PR
    #pr at <head>."""
    seed.issue(issue, "open", "orch:done", *labels)
    seed.pr(pr, "open", "orch/%d-widget" % issue, "main")
    seed.pr_head(pr, head)


@pytest.fixture
def merge(root, seed, capsys):
    """Runs `autopilot merge <args>`: its exit code, stdout and stderr."""
    def run(*args):
        code = run_ap(seed, root, CLAUDE, "merge", *args)
        return (code, *capsys.readouterr())
    return run


@pytest.fixture
def candidates(root, seed, capsys):
    """Runs `autopilot merge-candidates <args>`, checking that it writes
    nothing: its exit code, stdout and stderr."""
    def run(*args):
        before = seed.settled()
        code = run_ap(seed, root, CLAUDE, "merge-candidates", *args)
        assert seed.settled() == before
        return (code, *capsys.readouterr())
    return run


# --- merge: the approval ------------------------------------------------------------


@pytest.mark.parametrize("number", ["7", "12"], ids=["by issue", "by PR"])
def test_merge_labels_the_pr_and_records_its_head(seed, merge, number):
    flow_pr(seed, 7, 12)

    assert merge(number) == (0, "#7 PR #12: approved at %s\n" % HEAD, "")
    assert seed.pr_labels_of(12) == [LABEL]
    assert seed.pr_comments_of(12) == [record_text(HEAD)]
    assert (LABEL, "1a7f37", "Approved: the watcher merges this PR") in seed.repo_labels()


# --- merge: what is refused ---------------------------------------------------------


@pytest.mark.parametrize("change, number, line", [
    (lambda seed: seed.pr_draft(12), "7", "#7 PR #12: refused: the PR is a draft"),
    (lambda seed: seed.issue(7, "closed", "orch:done"), "12",
     "#7 PR #12: refused: the issue is closed"),
    (lambda seed: seed.issue(7, "open", "orch:review"), "7",
     "#7 PR #12: refused: the issue is not at orch:done"),
    (lambda seed: seed.pr(12, "merged", "orch/7-widget", "main"), "12",
     "PR #12: refused: the PR is not open"),
    (lambda seed: seed.pr_cross(12), "12", "PR #12: refused: the PR comes from a fork"),
    (lambda seed: seed.pr(12, "open", "topic", "main"), "12",
     "PR #12: refused: the PR is not an autopilot flow's"),
    (lambda seed: seed.pr(12, "open", "quick/7-widget", "main"), "12",
     "PR #12: refused: the PR is not an autopilot flow's"),
    (lambda seed: seed.pr(12, "closed", "orch/7-widget", "main"), "7",
     "#7: refused: no open PR from a branch starting orch/7-"),
    (lambda seed: seed.pr(13, "open", "orch/7-again", "main"), "7",
     "#7: refused: 2 open PRs from a branch starting orch/7-"),
    (lambda seed: None, "99", "#99: refused: no issue or PR has that number"),
], ids=["a draft", "a closed issue", "an issue not at orch:done", "a merged PR", "a fork's PR",
        "another branch's PR", "a quick implementation's PR", "an issue with no open PR",
        "an issue with two open PRs", "no such number"])
def test_merge_refuses_a_pr_no_approval_can_count_on_with_its_reason(
        seed, merge, change, number, line):
    flow_pr(seed, 7, 12)
    change(seed)

    code, out, _ = merge(number)

    assert (code, out) == (1, line + "\n")
    assert (seed.pr_labels_of(12), seed.pr_comments_of(12)) == ([], [])


def test_a_fork_s_pr_from_a_flow_s_branch_name_is_not_the_issue_s_pr(seed, merge):
    flow_pr(seed, 7, 12)
    seed.pr(13, "open", "orch/7-widget", "main")
    seed.pr_cross(13)

    code, out, _ = merge("7")

    assert (code, out) == (0, "#7 PR #12: approved at %s\n" % HEAD)
    assert seed.pr_labels_of(13) == []


@pytest.mark.parametrize("operation, action", [
    ("adapter_labels_detail", "read the repo's labels"),
    ("adapter_label_upsert", "upsert the label orch:merge"),
])
def test_with_no_label_to_be_had_merge_approves_nothing(seed, merge, operation, action):
    flow_pr(seed, 7, 12)
    seed.fail(operation, "HTTP 403: no label for you")
    before = seed.settled()

    assert merge("7") == (
        1, "", "orch: could not %s: HTTP 403: no label for you - nothing was approved\n" % action)
    assert seed.settled() == before


@pytest.mark.parametrize("args", [(), ("x",), ("0",), ("7", "--all"), ("--all", "7")])
def test_merge_refuses_arguments_that_are_neither_numbers_nor_all(seed, merge, args):
    assert merge(*args) == (1, "", "orch: usage: orch.sh autopilot merge (<n>... | --all)\n")


# --- merge: needs-human ---------------------------------------------------------------

SYNC_FAILURE = marker_of("failure", "sync") + "\nAutopilot failed in the sync: push rejected\n"
MERGE_FAILURE = marker_of("failure", "merge") + "\nAutopilot failed in the merge: checks failed\n"
DROPPED = (marker_of("failure", "sync") + "\nThe sync was pushed, but its resolvers dropped these"
           " intents:\n\n- the old flag\n")
QUESTION = marker_of("question", "review") + "\n@o\n\n1. Keep it?\n"
APPROVED = "#7 PR #12: approved at %s" % HEAD
ACCEPTS = "; removed needs-human, which accepts the intents its sync stop lists as dropped"


def waiting(seed, *bodies):
    """flow_pr's issue #7 and PR #12, the issue waiting on the human, with
    the comments <bodies> on it, a day apart."""
    flow_pr(seed, 7, 12, "needs-human")
    for day, body in enumerate(bodies, 1):
        seed.comment(7, "o", "2026-02-0%dT00:00:00Z" % day, body)


@pytest.mark.parametrize("bodies, ending", [
    ((SYNC_FAILURE,), "; removed needs-human"),
    ((DROPPED,), ACCEPTS),
    ((DROPPED, SYNC_FAILURE), "; removed needs-human"),
    ((QUESTION, "1: A", SYNC_FAILURE), "; removed needs-human"),
    ((MERGE_FAILURE,), "; removed needs-human"),
    ((DROPPED, MERGE_FAILURE), "; removed needs-human"),
], ids=["a failed sync", "dropped intents", "dropped intents, then a failed sync",
        "a sync stop after an answered question", "a merge stop",
        "a merge stop after accepted drops"])
def test_approving_after_a_merge_or_sync_stop_removes_needs_human(seed, merge, bodies, ending):
    waiting(seed, *bodies)

    assert merge("7") == (0, APPROVED + ending + "\n", "")
    assert (seed.labels_of(7), seed.pr_labels_of(12)) == (["orch:done"], [LABEL])


@pytest.mark.parametrize("bodies", [
    (), (QUESTION,), (SYNC_FAILURE, QUESTION),
    (SYNC_FAILURE, marker_of("failure", "review") + "\nAutopilot failed in the review phase\n"),
], ids=["no stop", "a question", "a question after a sync stop", "a later phase's stop"])
def test_a_needs_human_from_anything_but_a_merge_or_sync_stop_is_refused(seed, merge, bodies):
    waiting(seed, *bodies)
    before = seed.labels_of(7)

    assert merge("7") == (
        1, "#7 PR #12: refused: needs-human on the issue is not from a merge or sync stop\n", "")
    assert (seed.labels_of(7), seed.pr_labels_of(12), seed.pr_comments_of(12)) == (before, [], [])


# --- merge: an approval that already counts --------------------------------------------


def labelled(seed, login="ann"):
    """PR #12 given the label by <login> at noon, a record posted from now on
    stamped later the same day."""
    seed.pr_labelled(12, LABEL, login, NOON)
    seed.clock(LATE)


def recorded(seed, at, sha=HEAD, author="ann", association=""):
    seed.pr_comment(12, author, at, record_text(sha), association)


def labelled_at_head(seed, pr):
    """PR #pr approved at its head."""
    seed.pr_labelled(pr, LABEL, "ann", NOON)
    seed.pr_comment(pr, "ann", NOON, record_text(HEAD))


def withdrawn(seed, at):
    seed.pr_comment(12, "ann", at, marker_of("withdrawal", OLD_HEAD) + "\nWithdrawn.\n")


@pytest.mark.parametrize("records", [
    lambda seed: recorded(seed, LATE),
    lambda seed: recorded(seed, NOON),
    lambda seed: (recorded(seed, NOON, OLD_HEAD), recorded(seed, LATE)),
    lambda seed: (withdrawn(seed, NOON), recorded(seed, LATE)),
    lambda seed: (withdrawn(seed, LATE), recorded(seed, LATE)),
    lambda seed: (recorded(seed, NOON), recorded(seed, LATE, OLD_HEAD, "eve")),
], ids=["after the label", "in the label's second", "after one of an older head",
        "after a withdrawal", "after a withdrawal in its second",
        "before one from a reader without write access"])
def test_a_pr_approved_at_its_head_gets_no_new_label_or_record(seed, merge, records):
    flow_pr(seed, 7, 12)
    seed.permission("eve", "read")
    labelled(seed)
    records(seed)
    before = (seed.pr_labels_of(12), seed.pr_comments_of(12))

    assert merge("7") == (0, "#7 PR #12: already approved at %s\n" % HEAD, "")
    assert (seed.pr_labels_of(12), seed.pr_comments_of(12)) == before


@pytest.mark.parametrize("records", [
    lambda seed: None,
    lambda seed: recorded(seed, EARLY),
    lambda seed: recorded(seed, LATE, OLD_HEAD),
    lambda seed: (recorded(seed, NOON), recorded(seed, LATE, OLD_HEAD)),
    lambda seed: recorded(seed, LATE, author="eve"),
    lambda seed: recorded(seed, LATE, author="mallory", association="NONE"),
    lambda seed: (recorded(seed, NOON), withdrawn(seed, LATE)),
    lambda seed: (recorded(seed, LATE), withdrawn(seed, LATE)),
], ids=["no record", "older than the label", "of an older head", "a newer one of an older head",
        "from a trusted author without write access", "from an untrusted author",
        "before a withdrawal", "before a withdrawal in its second"])
def test_a_record_that_does_not_count_is_replaced_by_one_that_does(seed, merge, records):
    flow_pr(seed, 7, 12)
    seed.permission("eve", "read")
    labelled(seed)
    records(seed)
    posted = seed.pr_comments_of(12)

    code, out, _ = merge("7")

    assert (code, out) == (0, APPROVED + "\n")
    assert seed.pr_comments_of(12) == posted + [record_text(HEAD)]
    code, out, _ = merge("7")
    assert (code, out) == (0, "#7 PR #12: already approved at %s\n" % HEAD)


def test_a_label_added_without_write_access_is_put_on_afresh(seed, merge):
    flow_pr(seed, 7, 12)
    seed.permission("eve", "read")
    labelled(seed, "eve")
    recorded(seed, LATE)

    assert merge("7") == (0, APPROVED + "\n", "")
    assert seed.pr_labels_of(12) == [LABEL]
    assert fake(seed).pr_label_added(12, LABEL).login == "fake-gh"


def test_needs_human_goes_by_the_same_rule_on_a_pr_already_approved(seed, merge):
    waiting(seed, DROPPED)
    labelled(seed)
    recorded(seed, LATE)

    assert merge("7") == (0, "#7 PR #12: already approved at %s%s\n" % (HEAD, ACCEPTS), "")
    assert (seed.labels_of(7), seed.pr_comments_of(12)) == (["orch:done"], [record_text(HEAD)])


# --- merge: writes and reads that fail ---------------------------------------------------


def test_a_label_that_cannot_be_added_leaves_no_record(seed, merge):
    flow_pr(seed, 7, 12)
    seed.fail("adapter_pr_label_add", "HTTP 500")

    assert merge("7") == (
        1, "#7 PR #12: not approved: could not add orch:merge: HTTP 500\n", "")
    assert (seed.pr_labels_of(12), seed.pr_comments_of(12)) == ([], [])


@pytest.mark.parametrize("removal_fails, labels, ending", [
    (False, [], "orch:merge was taken off again"),
    (True, [LABEL], "orch:merge is still on: it could not be removed: HTTP 502"),
], ids=["the label taken off", "the label still on"])
def test_a_record_that_cannot_be_posted_takes_the_label_off_again(
        seed, merge, removal_fails, labels, ending):
    flow_pr(seed, 7, 12)
    seed.fail("adapter_pr_comment", "HTTP 500")
    if removal_fails:
        seed.fail("adapter_pr_label_remove", "HTTP 502")

    assert merge("7") == (1, "#7 PR #12: not approved: could not post the approval record:"
                             " HTTP 500; %s\n" % ending, "")
    assert (seed.pr_labels_of(12), seed.pr_comments_of(12)) == (labels, [])


def test_a_needs_human_that_cannot_be_removed_leaves_the_approval_standing(seed, merge):
    waiting(seed, SYNC_FAILURE)
    seed.fail("adapter_issue_relabel", "HTTP 500")

    assert merge("7") == (
        1, APPROVED + "; could not remove needs-human: HTTP 500 - the queue passes this PR over"
                      " until that label is removed\n", "")
    assert (seed.pr_labels_of(12), seed.pr_comments_of(12)) == ([LABEL], [record_text(HEAD)])


@pytest.mark.parametrize("operation", [
    "adapter_issue_state_labels", "adapter_pr_for_approval", "adapter_issue_comments",
    "adapter_pr_label_added", "adapter_user_permission", "adapter_pr_comments",
])
def test_a_failed_read_approves_nothing_and_changes_nothing(seed, merge, operation):
    waiting(seed, SYNC_FAILURE)
    labelled(seed)
    seed.fail(operation, "HTTP 502")

    assert merge("7") == (1, "#7: not approved: could not check it: HTTP 502\n", "")
    assert (seed.labels_of(7), seed.pr_labels_of(12), seed.pr_comments_of(12)) == (
        ["orch:done", "needs-human"], [LABEL], [])


def test_one_pr_that_fails_does_not_stop_the_others(seed, merge):
    flow_pr(seed, 7, 12)
    flow_pr(seed, 8, 13)
    flow_pr(seed, 9, 14)
    seed.pr_draft(12)
    seed.fail_times("adapter_pr_label_add", 1, "HTTP 500")

    assert merge("7", "8", "9") == (1, (
        "#7 PR #12: refused: the PR is a draft\n"
        "#8 PR #13: not approved: could not add orch:merge: HTTP 500\n"
        "#9 PR #14: approved at %s\n" % HEAD), "")
    assert seed.pr_labels_of(14) == [LABEL]


# --- merge --all ----------------------------------------------------------------------


def test_merge_all_approves_each_eligible_pr_and_skips_what_waits_on_the_human(seed, merge):
    flow_pr(seed, 7, 12)
    flow_pr(seed, 8, 13)
    seed.pr_draft(13)
    flow_pr(seed, 9, 14, "needs-human")
    seed.comment(9, "o", EARLY, SYNC_FAILURE)
    seed.issue(10, "open", "orch:done")
    flow_pr(seed, 11, 15)
    seed.issue(11, "open", "orch:review")

    assert merge("--all") == (0, (
        "#7 PR #12: approved at %s\n"
        "#8 PR #13: skipped: the PR is a draft\n"
        "#9 PR #14: skipped: the issue carries needs-human\n" % HEAD), "")
    assert [seed.pr_labels_of(pr) for pr in (12, 13, 14, 15)] == [[LABEL], [], [], []]
    assert seed.labels_of(9) == ["orch:done", "needs-human"]


def test_merge_all_with_no_flow_s_pr_open_says_so(seed, merge):
    seed.issue(10, "open", "orch:done")

    assert merge("--all") == (
        0, "nothing to approve: no open orch:done issue has an open PR\n", "")


# --- merge-candidates -------------------------------------------------------------------


def rows(*fields):
    """The lines merge-candidates prints for the rows of <fields>."""
    return "".join("\t".join(row) + "\n" for row in fields)


@pytest.mark.parametrize("args", [(), ("--all",)], ids=["no argument", "--all"])
def test_merge_candidates_lists_every_done_issue_s_pr_with_its_verdicts(seed, candidates, args):
    flow_pr(seed, 7, 12)
    seed.checks(12, "required", "green")
    flow_pr(seed, 8, 13)
    labelled_at_head(seed, 13)
    seed.checks(13, "all", "pending")
    flow_pr(seed, 9, 14, "needs-human")
    seed.checks(14, "all", "failing")
    flow_pr(seed, 10, 15)
    seed.pr_draft(15)
    flow_pr(seed, 11, 16)
    seed.checks(16, "all", "boom")
    seed.issue(20, "open", "orch:done")

    assert candidates(*args) == (0, rows(
        ("7", "12", "eligible", "green"),
        ("8", "13", "approved", "pending"),
        ("9", "14", "skip the issue carries needs-human", "failing"),
        ("10", "15", "skip the PR is a draft", "none"),
        ("11", "16", "eligible", "unreachable"),
    ), "")


def test_merge_candidates_answers_each_number_as_merge_would_take_it(seed, candidates):
    waiting(seed, SYNC_FAILURE)
    flow_pr(seed, 8, 13, "needs-human")
    seed.pr(14, "merged", "orch/9-widget", "main")
    seed.issue(10, "open", "orch:done")

    assert candidates("12", "8", "14", "10", "99") == (0, rows(
        ("7", "12", "eligible", "none"),
        ("8", "13", "skip needs-human on the issue is not from a merge or sync stop", "none"),
        ("-", "14", "skip the PR is not open", "none"),
        ("10", "-", "skip no open PR from a branch starting orch/10-", "-"),
        ("99", "-", "skip no issue or PR has that number", "-"),
    ), "")


def test_a_failed_read_leaves_no_partial_candidate_list(seed, candidates):
    flow_pr(seed, 7, 12)
    flow_pr(seed, 8, 13)
    seed.fail_after("adapter_pr_for_approval", 1, "HTTP 502")

    code, out, err = candidates("7", "8")

    assert (code, out, err) == (1, "", "orch: gh could not check #8: HTTP 502\n")


def test_merge_candidates_refuses_arguments_that_are_neither_numbers_nor_all(candidates):
    assert candidates("x") == (
        1, "", "orch: usage: orch.sh autopilot merge-candidates [<n>... | --all]\n")
