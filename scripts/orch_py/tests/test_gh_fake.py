"""The gh adapter's fake, `orch.gh_fake`, in its own behaviour: what `FakeGh`
answers, or how it fails, on a tmp_path store a test seeded, each case
calling `FakeGh` directly rather than through a noun."""
from __future__ import annotations

import pytest

from conftest import FOREIGN_BLOCKER, blocker_line, fake
from orch.gh import GhFailed, Unparsed
from orch.gh_fake import FakeGh


def test_a_lagged_single_record_read_seeded_no_stale_answer_is_unparsed(seed):
    seed.issue(162, "open", "ready-for-agent")
    seed.lag("adapter_issue_title_labels", 1)

    with pytest.raises(Unparsed) as failed:
        fake(seed).issue_title_labels(162)
    assert failed.value.stderr == "gh answered a listing that does not parse"


def test_the_open_blockers_read_of_an_unstored_issue_fails_as_gh_does(seed):
    seed.issue(162, "open")

    with pytest.raises(GhFailed):
        fake(seed).issue_open_blockers(163)


@pytest.mark.parametrize("cap, limit", [(2, "5"), (None, "2")],
                         ids=["search-cap-cuts", "list-limit-cuts"])
def test_a_labelled_listing_is_cut_at_the_lower_of_the_search_cap_and_the_list_limit(
        seed, monkeypatch, cap, limit):
    if cap is not None:
        monkeypatch.setattr("orch.gh.ISSUE_SEARCH_CAP", cap)
    for n in (162, 163, 164):
        seed.issue(n, "open", "ready-for-agent")

    rows = FakeGh(seed.store, {"ORCH_ISSUE_LIST_LIMIT": limit}).issues_labelled_rows(
        "ready-for-agent")
    assert [row.number for row in rows] == [162, 163]


STALE_PR_COMMENTS = '{"comments": [{"body": "Stale."}]}'


def test_a_lagged_pr_comments_read_answers_the_stale_answer_then_the_stored_comments(seed):
    seed.pr(57, "open", "feature", "main")
    seed.pr_comment(57, "ann", "2026-02-01T00:00:00Z", "Stored.")
    seed.lag("adapter_pr_comments", 1, STALE_PR_COMMENTS)
    gh = fake(seed)

    reads = [[c["body"] for c in gh.pr_comments(57)] for _ in range(2)]
    assert (reads, seed.comment_reads()) == ([["Stale."], ["Stored."]], 0)


def test_a_failed_pr_comments_read_spends_no_lag(seed):
    seed.pr(57, "open", "feature", "main")
    seed.fail_times("adapter_pr_comments", 1, "gh: down")
    seed.lag("adapter_pr_comments", 1, STALE_PR_COMMENTS)
    gh = fake(seed)

    with pytest.raises(GhFailed):
        gh.pr_comments(57)
    assert gh.pr_comments(57) == [{"body": "Stale."}]


def test_a_lagged_blockers_read_refuses_a_stale_blocker_of_another_repository(seed):
    seed.issue(162, "open")
    seed.lag("adapter_blockers", 1, "\n".join((
        blocker_line(11, "OPEN"), blocker_line(12, "OPEN", "other-owner/other-repo"))))

    with pytest.raises(GhFailed) as failed:
        fake(seed).blockers(162)
    assert failed.value.stderr == FOREIGN_BLOCKER % 162


def test_a_pr_create_whose_head_already_has_an_open_pr_into_the_base_fails_as_gh_does(seed):
    seed.pr(50, "open", "feature", "main")

    with pytest.raises(GhFailed) as failed:
        fake(seed).pr_create("main", "feature", "T", "Body.\n")
    assert (failed.value.stderr, seed.pr_numbers()) == (
        'a pull request for branch "feature" into branch "main" already exists:\n'
        "https://github.com/o/r/pull/50\n", [50])


@pytest.mark.parametrize("state, base, cross", [
    ("open", "main", "true"), ("open", "uat", "false"), ("closed", "main", "false"),
], ids=["fork", "other-base", "closed"])
def test_a_pr_create_beside_a_fork_other_base_or_closed_pr_from_the_head_opens(
        seed, state, base, cross):
    seed.pr(50, state, "feature", base)
    seed.pr_cross(50, cross)
    seed.next_pr(51)

    assert fake(seed).pr_create("main", "feature", "T", "Body.\n") == 51


def test_a_pr_create_under_a_failing_open_pr_list_still_opens_and_still_refuses_a_duplicate(
        seed):
    seed.pr(50, "open", "feature", "main")
    seed.fail("adapter_prs_open")
    seed.next_pr(51)
    gh = fake(seed)

    opened = gh.pr_create("main", "topic", "T", "Body.\n")
    with pytest.raises(GhFailed) as failed:
        gh.pr_create("main", "feature", "T", "Body.\n")
    assert (opened, failed.value.stderr) == (
        51, 'a pull request for branch "feature" into branch "main" already exists:\n'
        "https://github.com/o/r/pull/50\n")


TEXT = b"## Body\r\n\ncaf\xe9 ends here".decode("utf-8", "surrogateescape")


@pytest.mark.parametrize("write, stored", [
    (lambda gh: gh.issue_create("T", TEXT, ["bug"]), lambda seed, n: seed.body_of(n)),
    (lambda gh: gh.issue_body_edit(5, TEXT), lambda seed, _: seed.body_of(5)),
    (lambda gh: gh.issue_comment(5, TEXT), lambda seed, _: seed.comments_of(5)[-1]),
    (lambda gh: gh.issue_comment_url(5, TEXT), lambda seed, _: seed.comments_of(5)[-1]),
    (lambda gh: gh.pr_create("main", "topic", "T", TEXT), lambda seed, n: seed.pr_body_of(n)),
    (lambda gh: gh.pr_comment(4, TEXT), lambda seed, _: seed.pr_comments_of(4)[-1]),
    (lambda gh: gh.pr_body_edit(4, TEXT), lambda seed, _: seed.pr_body_of(4)),
], ids=["issue-create", "issue-body-edit", "issue-comment", "issue-comment-url", "pr-create",
        "pr-comment", "pr-body-edit"])
def test_a_body_is_stored_byte_for_byte(seed, write, stored):
    seed.issue(5, "open")
    seed.pr(4, "open", "feature", "main")

    answer = write(fake(seed))

    assert stored(seed, answer).encode("utf-8", "surrogateescape") == (
        b"## Body\r\n\ncaf\xe9 ends here")
