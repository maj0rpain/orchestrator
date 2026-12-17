"""The gh adapter's fake, `orch.gh_fake`, in its own behaviour: what `FakeGh`
answers, or how it fails, on a tmp_path store a test seeded, each case
calling `FakeGh` directly rather than through a noun."""
from __future__ import annotations

import pytest

from orch.gh import GhFailed, Unparsed
from orch.gh_fake import FakeGh


def test_a_lagged_single_record_read_seeded_no_stale_answer_is_unparsed(seed):
    seed.issue(162, "open", "ready-for-agent")
    seed.lag("adapter_issue_title_labels", 1)

    with pytest.raises(Unparsed) as failed:
        FakeGh(seed.store, {}).issue_title_labels(162)
    assert failed.value.stderr == "gh answered a listing that does not parse"


def test_the_open_blockers_read_of_an_unstored_issue_fails_as_gh_does(seed):
    seed.issue(162, "open")

    with pytest.raises(GhFailed):
        FakeGh(seed.store, {}).issue_open_blockers(163)


def test_a_labelled_listing_is_cut_at_the_search_cap_below_the_list_limit(seed, monkeypatch):
    monkeypatch.setattr("orch.gh.ISSUE_SEARCH_CAP", 2)
    for n in (162, 163, 164):
        seed.issue(n, "open", "ready-for-agent")

    rows = FakeGh(seed.store, {"ORCH_ISSUE_LIST_LIMIT": "5"}).issues_labelled_rows(
        "ready-for-agent")
    assert [row.number for row in rows] == [162, 163]


def test_a_labelled_listing_is_cut_at_the_list_limit_below_the_search_cap(seed):
    for n in (162, 163, 164):
        seed.issue(n, "open", "ready-for-agent")

    rows = FakeGh(seed.store, {"ORCH_ISSUE_LIST_LIMIT": "2"}).issues_labelled_rows(
        "ready-for-agent")
    assert [row.number for row in rows] == [162, 163]


STALE_PR_COMMENTS = '{"comments": [{"body": "Stale."}]}'


def test_a_lagged_pr_comments_read_answers_the_stale_answer_then_the_stored_comments(seed):
    seed.pr(57, "open", "feature", "main")
    seed.pr_comment(57, "ann", "2026-02-01T00:00:00Z", "Stored.")
    seed.lag("adapter_pr_comments", 1, STALE_PR_COMMENTS)
    gh = FakeGh(seed.store, {})

    reads = [[c["body"] for c in gh.pr_comments(57)] for _ in range(2)]
    assert (reads, seed.comment_reads()) == ([["Stale."], ["Stored."]], 0)


def test_a_failed_pr_comments_read_spends_no_lag(seed):
    seed.pr(57, "open", "feature", "main")
    seed.fail_times("adapter_pr_comments", 1, "gh: down")
    seed.lag("adapter_pr_comments", 1, STALE_PR_COMMENTS)
    gh = FakeGh(seed.store, {}, sleep=lambda _: None)

    with pytest.raises(GhFailed):
        gh.pr_comments(57)
    assert gh.pr_comments(57) == [{"body": "Stale."}]
